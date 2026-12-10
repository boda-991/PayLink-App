# app/modules/ledger/dtos.py
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EntryType(str, enum.Enum):
    """Kinds of ledger movement (FR-5)."""

    TopUp = "topup"
    Hold = "hold"
    Release = "release"
    Charge = "charge"
    Refund = "refund"
    Fee = "fee"
    Commission = "commission"


class BalanceBucket(str, enum.Enum):
    """The two balances every wallet has (FR-3).

    Available can be spent. Held is reserved by a payment in
    progress. Each balance is the SUM of its bucket (FR-5).
    """

    Available = "available"
    Held = "held"


class CreateLedgerEntryDTO(BaseModel):
    """Internal input for writing one ledger entry.

    Amount is signed: money in is positive and money out is
    negative. There is no separate direction column.
    """

    wallet_id: uuid.UUID
    entry_type: EntryType
    balance_bucket: BalanceBucket
    amount: Decimal = Field(max_digits=19, decimal_places=2)
    payment_id: uuid.UUID | None = None
    top_up_id: uuid.UUID | None = None
    refund_id: uuid.UUID | None = None
    commission_id: uuid.UUID | None = None
    reason: str = Field(min_length=1)

    @field_validator("amount")
    @classmethod
    def amount_must_not_be_zero(cls, value: Decimal) -> Decimal:
        if value == 0:
            raise ValueError("ledger amount cannot be zero")
        return value


class LedgerEntryDTO(BaseModel):
    """One ledger movement as stored and shown in history (FR-3)."""

    model_config = ConfigDict(from_attributes=True)

    entry_id: uuid.UUID
    wallet_id: uuid.UUID
    entry_type: EntryType
    balance_bucket: BalanceBucket
    amount: Decimal
    payment_id: uuid.UUID | None = None
    top_up_id: uuid.UUID | None = None
    refund_id: uuid.UUID | None = None
    commission_id: uuid.UUID | None = None
    reason: str
    created_at: datetime


class BalanceDTO(BaseModel):
    """Available and held balances computed from the ledger."""

    wallet_id: uuid.UUID
    available: Decimal = Decimal("0")
    held: Decimal = Decimal("0")