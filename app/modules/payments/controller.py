# app/modules/payments/controller.py
import uuid

from fastapi import Depends, Header

from app.core.authmiddleware import get_current_user
from app.modules.payments.dtos import (
    AgentPaymentAuthorization,
    AuthorizeAgentPaymentDTO,
    BillInquiryDTO,
    BillInquiryResult,
    PaymentDTO,
)
from app.modules.payments.schemas import CreatePaymentRequest
from app.modules.payments.service import PaymentService
from app.modules.user.dtos import UserDTO
from app.modules.user.repository import UserRepository


class PaymentController:
    """HTTP layer for payments: schema in, DTO out."""

    _instance = None

    def __init__(self, service: PaymentService):
        self.service = service

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(PaymentService.get_instance())
        return cls._instance

    def create_payment(
        self,
        dto: CreatePaymentRequest,
        current_user: UserDTO = Depends(get_current_user),
        idempotency_key: str = Header(
            ...,
            alias="Idempotency-Key",
            min_length=1,
            max_length=128,
        ),
        authorization: str | None = Header(default=None, alias="Payment-Authorization"),
    ) -> PaymentDTO:
        """POST /payments — pay one biller service."""
        return self.service.create_payment(
            current_user,
            dto,
            idempotency_key,
            authorization=authorization,
        )

    def inquire(
        self, dto: BillInquiryDTO, current_user: UserDTO = Depends(get_current_user)
    ) -> BillInquiryResult:
        return self.service.inquire(current_user, dto)

    def authorize_agent_payment(
        self, dto: AuthorizeAgentPaymentDTO, current_user: UserDTO = Depends(get_current_user)
    ) -> AgentPaymentAuthorization:
        agent = UserRepository.get_instance().get_by_id(dto.agent_id)
        return self.service.authorize_agent_payment(current_user, dto, agent)

    def list_payments(
        self,
        limit: int = 100,
        offset: int = 0,
        current_user: UserDTO = Depends(get_current_user),
    ) -> list[PaymentDTO]:
        """GET /payments — own payments, or all for Admin."""
        return self.service.list_payments(
            current_user,
            limit=limit,
            offset=offset,
        )

    def get_payment(
        self,
        payment_id: uuid.UUID,
        current_user: UserDTO = Depends(get_current_user),
    ) -> PaymentDTO:
        """GET /payments/{payment_id} — one payment."""
        return self.service.get_payment(
            current_user,
            payment_id,
        )