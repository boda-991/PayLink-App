from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

BILLER_TIMEOUT_SECONDS = 10


class PaymentOutcome(str, Enum):
    PAID = "paid"
    REFUSED = "refused"
    TIMEOUT = "timeout"
    ACCEPTED = "accepted"


@dataclass(frozen=True)
class InquiryResult:
    amount_due: Decimal


@dataclass(frozen=True)
class PaymentResult:
    outcome: PaymentOutcome
    reference: str | None = None
    reason: str | None = None


class BillerError(Exception):
    pass


class BillerAdapter(ABC):

    @abstractmethod
    def inquiry(self, account: str) -> InquiryResult:
        raise NotImplementedError

    @abstractmethod
    def pay(
        self,
        account: str,
        amount: Decimal,
        reference: str,
    ) -> PaymentResult:
        raise NotImplementedError

    @abstractmethod
    def transaction_status(self, reference: str) -> PaymentResult:
        raise NotImplementedError