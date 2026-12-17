# app/modules/payments/dtos.py
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class PaymentStatus(str, enum.Enum):
    Initiated = "initiated"
    FundsHeld = "funds_held"
    SentToBiller = "sent_to_biller"
    Completed = "completed"
    Failed = "failed"
    Unknown = "unknown"
    Refunded = "refunded"
    Rejected = "rejected"


class CreatePaymentDTO(BaseModel):
    """Input for paying one biller service.

    input_values contains the fields required by the service, for
    example {"meter_number": "1234567890"} for ElectroCo.
    """

    service_id: uuid.UUID
    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    input_values: dict[str, str] = Field(default_factory=dict)


class BillInquiryDTO(BaseModel):
    service_id: uuid.UUID
    input_values: dict[str, str] = Field(default_factory=dict)
    amount: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)


class BillInquiryResult(BaseModel):
    amount: Decimal
    fee: Decimal
    total: Decimal


class AuthorizeAgentPaymentDTO(CreatePaymentDTO):
    agent_id: uuid.UUID


class AgentPaymentAuthorization(BaseModel):
    authorization: str
    idempotency_key: str
    total: Decimal


class PaymentDTO(BaseModel):
    """A payment as stored in the payments table."""

    model_config = ConfigDict(from_attributes=True)

    payment_id: uuid.UUID
    payment_reference: str
    customer_id: uuid.UUID
    wallet_id: uuid.UUID
    service_id: uuid.UUID
    input_values: dict[str, str]
    amount: Decimal
    fee: Decimal
    status: PaymentStatus
    agent_id: uuid.UUID | None = None
    commission_rate: Decimal | None = None
    failure_reason: str | None = None
    biller_reference: str | None = None
    created_at: datetime
    completed_at: datetime | None = None

    @computed_field
    @property
    def total_amount(self) -> Decimal:
        return self.amount + self.fee