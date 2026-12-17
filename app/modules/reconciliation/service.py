from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum

from app.modules.payments.dtos import PaymentStatus


class DifferenceType(str, Enum):
    PAID_AT_BILLER_BUT_FAILED_HERE = "paid_at_biller_but_failed_here"
    COMPLETED_HERE_BUT_MISSING_AT_BILLER = (
        "completed_here_but_missing_at_biller"
    )
    AMOUNT_MISMATCH = "amount_mismatch"
    UNKNOWN_TO_PAYLINK = "unknown_to_paylink"


@dataclass(frozen=True)
class SettlementEntry:
    """One payment the biller says it received."""

    reference: str
    amount: Decimal


@dataclass(frozen=True)
class Difference:
    type: DifferenceType
    reference: str
    detail: str


@dataclass
class ReconciliationReport:
    matched: int = 0
    completed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    differences: list[Difference] = field(default_factory=list)


class ReconciliationService:
    """Compares a biller's settlement file with our payments.

    Unknown payments are settled only when the file gives proof.
    Any contradiction (hard case 7) is reported for support to
    review and never changed automatically. The file must be the
    final one for the day, because a payment missing from it is
    treated as not received.
    """

    def __init__(self, repository, publish: Callable[[str, object], None]):
        self.repository = repository
        self.publish = publish

    def reconcile(self, entries, payments) -> ReconciliationReport:
        report = ReconciliationReport()
        by_reference = {entry.reference: entry for entry in entries}
        ours = set()

        for payment in payments:
            reference = payment.payment_reference
            ours.add(reference)
            entry = by_reference.get(reference)
            status = payment.status

            if status == PaymentStatus.Unknown:
                self._settle_unknown(payment, entry, report)
            elif status in (PaymentStatus.Failed, PaymentStatus.Refunded):
                if entry is not None:
                    report.differences.append(
                        Difference(
                            DifferenceType.PAID_AT_BILLER_BUT_FAILED_HERE,
                            reference,
                            f"Biller received it but we have {status.value}",
                        )
                    )
            elif status == PaymentStatus.Completed:
                if entry is None:
                    report.differences.append(
                        Difference(
                            DifferenceType.COMPLETED_HERE_BUT_MISSING_AT_BILLER,
                            reference,
                            "Completed here but not in the biller file",
                        )
                    )
                elif entry.amount != payment.amount:
                    report.differences.append(self._amount_difference(payment, entry))
                else:
                    report.matched += 1

        for reference in by_reference:
            if reference not in ours:
                report.differences.append(
                    Difference(
                        DifferenceType.UNKNOWN_TO_PAYLINK,
                        reference,
                        "In the biller file but not in our records",
                    )
                )

        return report

    def _settle_unknown(self, payment, entry, report) -> None:
        reference = payment.payment_reference

        if entry is None:
            failed = self.repository.fail_payment(payment.payment_id)
            self.publish("PaymentFailed", failed)
            refunded = self.repository.refund_payment(payment.payment_id)
            self.publish("PaymentRefunded", refunded)
            report.failed.append(reference)
        elif entry.amount != payment.amount:
            report.differences.append(self._amount_difference(payment, entry))
        else:
            completed = self.repository.complete_payment(
                payment.payment_id, biller_reference=reference
            )
            self.publish("PaymentCompleted", completed)
            report.completed.append(reference)

    @staticmethod
    def _amount_difference(payment, entry) -> Difference:
        return Difference(
            DifferenceType.AMOUNT_MISMATCH,
            payment.payment_reference,
            f"We have {payment.amount}, biller has {entry.amount}",
        )