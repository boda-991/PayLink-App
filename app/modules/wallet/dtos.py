# app/modules/wallet/dtos.py
import enum
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class TopUpMethod(str, enum.Enum):
    """How money enters a wallet (FR-4)."""

    Card = "card"
    AgentCash = "agent_cash"


class TopUpStatus(str, enum.Enum):
    """Top-up status. Card and agent cash settle immediately."""

    Completed = "completed"


class TopUpDTO(BaseModel):
    """Input for topping up a wallet (FR-4).

    Money is exact DECIMAL, never float. Zero and negative
    amounts are rejected before any SQL runs.
    """

    amount: Decimal = Field(gt=0, max_digits=19, decimal_places=2)
    method: TopUpMethod = TopUpMethod.Card


class WalletDTO(BaseModel):
    """A wallet as stored.

    There is deliberately no balance field: balances come from
    the ledger (FR-5).
    """

    model_config = ConfigDict(from_attributes=True)

    wallet_id: uuid.UUID
    user_id: uuid.UUID
    created_at: datetime


class WalletTopUpDTO(BaseModel):
    """One completed top-up record."""

    model_config = ConfigDict(from_attributes=True)

    top_up_id: uuid.UUID
    wallet_id: uuid.UUID
    requester_id: uuid.UUID
    amount: Decimal
    method: TopUpMethod
    status: TopUpStatus
    created_at: datetime
    completed_at: datetime | None = None