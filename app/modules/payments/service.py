# app/modules/payments/service.py
import hashlib
import json
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP

import psycopg2.errors

from app.core.errors import AppError
from app.core.events import event_publisher
from app.core.logger import logger
from app.modules.biller_catalog.service import BillerCatalogService
from app.modules.payments.dtos import CreatePaymentDTO, PaymentDTO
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
    ):
        self.repository = repository
        self.catalog_service = catalog_service
        self.wallet_repository = wallet_repository

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(
                PaymentRepository.get_instance(),
                BillerCatalogService.get_instance(),
                WalletRepository.get_instance(),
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

    def _calculate_fee(
        self,
        biller_name: str,
        service_name: str,
        amount: Decimal,
    ) -> Decimal:
        """Temporary fee rules until the Fees module is built."""
        text = f"{biller_name} {service_name}".lower()

        if "electric" in text or "water" in text:
            return Decimal("2.50")

        if "internet" in text:
            if amount <= Decimal("200"):
                return Decimal("2.00")
            return Decimal("4.00")

        if "topup" in text or "top-up" in text or "mobile" in text:
            fee = (amount * Decimal("0.015")).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP,
            )
            return max(fee, Decimal("1.00"))

        return Decimal("2.50")

    def _simulate_biller(self, payment: PaymentDTO) -> str:
        """Temporary biller simulation for local testing.

        A meter number ending in 0000 fails, one ending in 9999
        gives no answer, and every other value succeeds. This
        will be replaced by the real biller integrations.
        """
        values = list(payment.input_values.values())
        reference = values[0] if values else ""

        if reference.endswith("0000"):
            return "failed"
        if reference.endswith("9999"):
            return "unknown"
        return "completed"

    def create_payment(
        self,
        current_user: UserDTO,
        dto: CreatePaymentDTO,
        idempotency_key: str,
    ) -> PaymentDTO:
        if current_user.role not in (Role.Customer, Role.Agent):
            raise PaymentForbiddenError()

        service = self.catalog_service.get_service(dto.service_id)
        biller = self.catalog_service.get_biller(service.biller_id)

        if not biller.is_active or not service.is_active:
            raise InvalidPaymentError(
                "This biller service is not active"
            )

        if dto.amount < Decimal("5") or dto.amount > Decimal("10000"):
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

        self._validate_inputs(service, dto.input_values)

        wallet = self.wallet_repository.get_by_user_id(
            current_user.user_id
        )
        if wallet is None:
            raise InvalidPaymentError("Wallet not found")

        fee = self._calculate_fee(
            biller.name,
            service.name,
            dto.amount,
        )
        payment_reference = "PAY-" + uuid.uuid4().hex[:16].upper()
        customer_reference = next(
            iter(dto.input_values.values()),
            payment_reference,
        )
        request_hash = hashlib.sha256(
            json.dumps(
                dto.model_dump(mode="json"),
                sort_keys=True,
            ).encode()
        ).hexdigest()

        try:
            payment, created = self.repository.create_and_hold(
                customer_id=current_user.user_id,
                wallet_id=wallet.wallet_id,
                dto=dto,
                fee=fee,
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
        result = self._simulate_biller(payment)

        if result == "completed":
            payment = self.repository.complete_payment(
                payment.payment_id,
                biller_reference="SIM-" + payment.payment_reference,
            )
        elif result == "failed":
            payment = self.repository.fail_payment(
                payment.payment_id
            )
        else:
            payment = self.repository.mark_unknown(
                payment.payment_id
            )

        if payment.status.value == "completed":
            event_publisher.publish(
                "PaymentCompleted",
                {
                    "payment_id": payment.payment_id,
                    "customer_id": payment.customer_id,
                    "amount": payment.amount,
                    "fee": payment.fee,
                    "status": payment.status.value,
                },
            )
        elif payment.status.value == "failed":
            event_publisher.publish(
                "PaymentFailed",
                {
                    "payment_id": payment.payment_id,
                    "customer_id": payment.customer_id,
                    "amount": payment.amount,
                    "fee": payment.fee,
                    "status": payment.status.value,
                },
            )

        logger.info(
            "Payment processed",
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