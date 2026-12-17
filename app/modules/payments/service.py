# app/modules/payments/service.py
import hashlib
import json
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import psycopg2.errors

from app.core.errors import AppError
from app.core.events import event_publisher
from app.core.logger import logger
from app.modules.biller_catalog.service import BillerCatalogService
from app.modules.biller_integration.base import BillerError, PaymentOutcome
from app.modules.biller_integration.factory import BillerAdapterFactory
from app.modules.biller_integration.topupnet import TopUpNetAdapter
from app.modules.fees import FeePolicy, Service, quote
from app.modules.payments import agent_authorization
from app.modules.payments.dtos import (
    AgentPaymentAuthorization,
    AuthorizeAgentPaymentDTO,
    BillInquiryDTO,
    BillInquiryResult,
    CreatePaymentDTO,
    PaymentDTO,
    PaymentStatus,
)
from app.modules.payments.repository import PaymentRepository
from app.modules.user.dtos import Role, UserDTO
from app.modules.wallet.repository import WalletRepository


class PaymentNotFoundError(AppError):
    def __init__(self):
        super().__init__("Payment not found", status_code=404)


class PaymentForbiddenError(AppError):
    def __init__(self):
        super().__init__(
            "You cannot access this payment",
            status_code=403,
        )


class InvalidPaymentError(AppError):
    def __init__(self, message: str):
        super().__init__(message, status_code=422)


class InsufficientBalanceError(AppError):
    def __init__(self):
        super().__init__(
            "Insufficient available balance",
            status_code=422,
        )


class PaymentConflictError(AppError):
    def __init__(self):
        super().__init__(
            "This payment request already exists",
            status_code=409,
        )


class PaymentService:
    """Business rules for creating and reading payments."""

    _instance = None

    def __init__(
        self,
        repository: PaymentRepository,
        catalog_service: BillerCatalogService,
        wallet_repository: WalletRepository,
        adapter_factory: BillerAdapterFactory | None = None,
        fee_policy=FeePolicy.defaults,
    ):
        self.repository = repository
        self.catalog_service = catalog_service
        self.wallet_repository = wallet_repository
        self.adapter_factory = adapter_factory or BillerAdapterFactory()
        self.fee_policy = fee_policy

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            repository = PaymentRepository.get_instance()
            cls._instance = cls(
                repository,
                BillerCatalogService.get_instance(),
                WalletRepository.get_instance(),
                fee_policy=repository.fee_policy,
            )
        return cls._instance

    def _validate_inputs(self, service, input_values) -> None:
        expected = {
            field.field_name: field for field in service.input_fields
        }

        unknown = set(input_values) - set(expected)
        if unknown:
            raise InvalidPaymentError(
                "Unknown input field: " + ", ".join(sorted(unknown))
            )

        for field in service.input_fields:
            value = input_values.get(field.field_name, "").strip()

            if field.is_required and not value:
                raise InvalidPaymentError(
                    f"{field.field_name} is required"
                )

            if value and field.validation_rule:
                try:
                    matched = re.fullmatch(
                        field.validation_rule,
                        value,
                    )
                except re.error:
                    matched = None

                if matched is None:
                    raise InvalidPaymentError(
                        f"{field.field_name} has an invalid format"
                    )

    @staticmethod
    def _fee_service(biller_name: str, service_name: str) -> Service:
        text = f"{biller_name} {service_name}".lower()
        if "electric" in text:
            return Service.ELECTRICITY
        if "water" in text or "aqua" in text:
            return Service.WATER
        if "internet" in text or "netco" in text:
            return Service.INTERNET
        if any(label in text for label in ("topup", "top-up", "mobile")):
            return Service.TOP_UP
        return Service.ELECTRICITY

    def _calculate_fee(self, biller_name, service_name, amount):
        return self._quote(biller_name, service_name, None, amount).fee

    def _quote(self, biller_name, service_name, biller_id, amount):
        return quote(
            self.fee_policy(), self._fee_service(biller_name, service_name),
            biller_id, amount, datetime.now(UTC),
        )

    def _bill_context(self, service_id, input_values):
        service = self.catalog_service.get_service(service_id)
        biller = self.catalog_service.get_biller(service.biller_id)
        if not biller.is_active or not service.is_active:
            raise InvalidPaymentError("This biller service is not active")
        self._validate_inputs(service, input_values)
        return service, biller

    def _adapter(self, biller):
        try:
            return self.adapter_factory.get_adapter(biller.name)
        except BillerError as exc:
            raise InvalidPaymentError(str(exc)) from None

    def inquire(self, user: UserDTO, dto: BillInquiryDTO) -> BillInquiryResult:
        if user.role not in (Role.Customer, Role.Agent):
            raise PaymentForbiddenError()
        service, biller = self._bill_context(dto.service_id, dto.input_values)
        category = self._fee_service(biller.name, service.name)
        if category in (Service.TOP_UP, Service.INTERNET) and dto.amount is not None:
            amount = dto.amount
        else:
            account = next(iter(dto.input_values.values()), "")
            try:
                amount = self._adapter(biller).inquiry(account).amount_due
            except BillerError as exc:
                raise InvalidPaymentError(str(exc)) from None
        try:
            price = self._quote(biller.name, service.name, service.biller_id, amount)
        except ValueError as exc:
            raise InvalidPaymentError(str(exc)) from None
        return BillInquiryResult(amount=price.amount, fee=price.fee, total=price.total)

    def authorize_agent_payment(
        self, customer: UserDTO, dto: AuthorizeAgentPaymentDTO, agent: UserDTO | None
    ) -> AgentPaymentAuthorization:
        if customer.role != Role.Customer or agent is None or agent.role != Role.Agent or agent.is_blocked:
            raise PaymentForbiddenError()
        service, biller = self._bill_context(dto.service_id, dto.input_values)
        price = self._quote(biller.name, service.name, service.biller_id, dto.amount)
        return agent_authorization.issue(customer.user_id, agent.user_id, dto, price.total)

    def _publish(self, event_name: str, payment: PaymentDTO | None, reason: str | None = None) -> None:
        if payment is None:
            return
        if event_name == "PaymentCompleted" and payment.status != PaymentStatus.Completed:
            return
        if event_name == "PaymentFailed" and payment.status != PaymentStatus.Failed:
            return
        payload = {
            "payment_id": payment.payment_id,
            "customer_id": payment.customer_id,
            "amount": payment.amount,
            "fee": payment.fee,
            "status": payment.status.value,
        }
        detail = reason or getattr(payment, "failure_reason", None)
        if event_name == "PaymentFailed" and isinstance(detail, str):
            payload["reason"] = detail
        event_publisher.publish(event_name, payload)

    def create_payment(
        self,
        current_user: UserDTO,
        dto: CreatePaymentDTO,
        idempotency_key: str,
        *,
        authorization: str | None = None,
    ) -> PaymentDTO:
        if current_user.role not in (Role.Customer, Role.Agent):
            raise PaymentForbiddenError()

        customer_id = current_user.user_id
        agent_id = None
        if authorization is not None:
            if current_user.role != Role.Agent:
                raise PaymentForbiddenError()
            owner = agent_authorization.customer_for(
                authorization, idempotency_key, current_user.user_id, dto
            )
            if owner is None:
                raise PaymentForbiddenError()
            customer_id, agent_id = owner, current_user.user_id

        service, biller = self._bill_context(dto.service_id, dto.input_values)
        adapter = self._adapter(biller)

        if dto.amount < Decimal(5) or dto.amount > Decimal(10000):
            raise InvalidPaymentError(
                "Payment amount must be between 5 and 10000"
            )

        if dto.amount < service.min_amount:
            raise InvalidPaymentError(
                "Amount is below the service minimum"
            )

        if dto.amount > service.max_amount:
            raise InvalidPaymentError(
                "Amount is above the service maximum"
            )

        wallet = self.wallet_repository.get_by_user_id(customer_id)
        if wallet is None:
            raise InvalidPaymentError("Wallet not found")

        price = self._quote(biller.name, service.name, service.biller_id, dto.amount)
        payment_reference = "PAY-" + uuid.uuid4().hex[:16].upper()
        customer_reference = next(
            iter(dto.input_values.values()),
            payment_reference,
        )
        fields = dto.model_dump(mode="json")
        if agent_id is not None:
            fields["agent_id"] = str(agent_id)
        request_hash = hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()

        try:
            payment, created = self.repository.create_and_hold(
                customer_id=customer_id,
                agent_id=agent_id,
                wallet_id=wallet.wallet_id,
                dto=dto,
                fee=price.fee,
                commission_rate=price.commission_rate,
                payment_reference=payment_reference,
                customer_reference=customer_reference,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
        except psycopg2.errors.UniqueViolation:
            raise PaymentConflictError() from None
        except ValueError as exc:
            if "Idempotency key reused" in str(exc):
                raise PaymentConflictError() from None
            raise InvalidPaymentError(str(exc)) from None

        if payment is None:
            raise InsufficientBalanceError()

        if not created:
            # Idempotent repeat: return the original payment.
            # Do not call the biller or move money again.
            return payment

        payment = self.repository.mark_sent_to_biller(
            payment.payment_id
        )
        account = next(iter(dto.input_values.values()), "")
        result = adapter.pay(
            account,
            dto.amount,
            payment.payment_reference,
        )

        if result.outcome == PaymentOutcome.PAID:
            payment = self.repository.complete_payment(
                payment.payment_id,
                biller_reference=result.reference
                or payment.payment_reference,
            )
            self._publish("PaymentCompleted", payment)
        elif result.outcome == PaymentOutcome.REFUSED:
            payment = self.repository.fail_payment(
                payment.payment_id
            )
            self._publish("PaymentFailed", payment, result.reason)
            payment = self.repository.refund_payment(
                payment.payment_id
            )
            self._publish("PaymentRefunded", payment)
        elif result.outcome == PaymentOutcome.ACCEPTED:
            pass
        else:
            payment = self.repository.mark_unknown(
                payment.payment_id
            )

        logger.info(
            "Payment processed",
            {
                "paymentId": str(payment.payment_id),
                "status": payment.status.value,
            },
        )
        return payment

    def settle_biller_callback(
        self,
        payment_reference: str,
        outcome: PaymentOutcome,
        reason: str | None = None,
    ) -> PaymentDTO | None:
        payment = self.repository.get_payment_by_reference(
            payment_reference
        )
        if payment is None:
            return None
        if payment.status != PaymentStatus.SentToBiller:
            return payment
        if getattr(payment, "agent_id", None) is not None:
            service = self.catalog_service.get_service(payment.service_id)
            adapter = self._adapter(self.catalog_service.get_biller(service.biller_id))
            if not isinstance(adapter, TopUpNetAdapter):
                raise InvalidPaymentError("Callback does not belong to this biller")
            verification = adapter.transaction_status(payment_reference)
            if verification.outcome != outcome:
                raise InvalidPaymentError("Biller status does not confirm the callback")
            reason = verification.reason or reason

        if outcome == PaymentOutcome.PAID:
            payment = self.repository.complete_payment(
                payment.payment_id,
                biller_reference=payment.payment_reference,
            )
            self._publish("PaymentCompleted", payment)
        elif outcome == PaymentOutcome.REFUSED:
            payment = self.repository.fail_payment(
                payment.payment_id
            )
            self._publish("PaymentFailed", payment, reason)
            payment = self.repository.refund_payment(
                payment.payment_id
            )
            self._publish("PaymentRefunded", payment)

        logger.info(
            "Payment callback settled",
            {
                "paymentId": str(payment.payment_id),
                "status": payment.status.value,
            },
        )
        return payment

    def get_payment(
        self,
        current_user: UserDTO,
        payment_id: uuid.UUID,
    ) -> PaymentDTO:
        payment = self.repository.get_payment(payment_id)
        if payment is None:
            raise PaymentNotFoundError()

        if (
            current_user.role != Role.Admin
            and payment.customer_id != current_user.user_id
        ):
            raise PaymentForbiddenError()

        return payment

    def list_payments(
        self,
        current_user: UserDTO,
        limit: int = 100,
        offset: int = 0,
    ) -> list[PaymentDTO]:
        limit = max(1, min(limit, 100))
        offset = max(0, offset)

        customer_id = None
        if current_user.role != Role.Admin:
            customer_id = current_user.user_id

        return self.repository.list_payments(
            customer_id=customer_id,
            limit=limit,
            offset=offset,
        )