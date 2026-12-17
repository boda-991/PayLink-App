from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import datetime, timedelta

from app.modules.biller_integration.base import (
    BillerAdapter,
    BillerError,
    PaymentOutcome,
)

# Minutes after the payment became Unknown (section 2.6).
RETRY_DELAYS_MINUTES = (1, 5, 15)


class CheckPaymentStatusCommand:
    """One question to the biller about one Unknown payment.

    execute() returns True when the biller gave a clear answer and
    the payment was settled, and False when it is still unknown.
    Money only moves when the biller gives proof: an error or an
    unclear answer changes nothing.
    """

    def __init__(
        self,
        payment_id: uuid.UUID,
        reference: str,
        adapter: BillerAdapter,
        repository,
        publish: Callable[[str, object], None],
    ):
        self.payment_id = payment_id
        self.reference = reference
        self.adapter = adapter
        self.repository = repository
        self.publish = publish

    def execute(self) -> bool:
        try:
            result = self.adapter.transaction_status(self.reference)
        except BillerError:
            return False

        if result.outcome == PaymentOutcome.PAID:
            payment = self.repository.complete_payment(
                self.payment_id,
                biller_reference=result.reference,
            )
            self.publish("PaymentCompleted", payment)
            return True

        if result.outcome == PaymentOutcome.REFUSED:
            payment = self.repository.fail_payment(self.payment_id, reason=result.reason)
            self.publish("PaymentFailed", payment)
            payment = self.repository.refund_payment(self.payment_id)
            self.publish("PaymentRefunded", payment)
            return True

        return False


class RetryScheduler:
    """Decides which Unknown payments are due for another question.

    Each payment is asked at most three times, at 1, 5 and 15
    minutes after it was created. After that it waits for the
    nightly reconciliation. Attempts are kept in memory.
    """

    def __init__(self, make_command: Callable[[object], object]):
        self._make_command = make_command
        self._attempts: dict[uuid.UUID, int] = {}
        self._settled: set[uuid.UUID] = set()

    def run_due(self, payments, now: datetime) -> None:
        for payment in payments:
            payment_id = payment.payment_id
            if payment_id in self._settled:
                continue

            attempts = self._attempts.get(payment_id, 0)
            if attempts >= len(RETRY_DELAYS_MINUTES):
                continue

            due = payment.created_at + timedelta(
                minutes=RETRY_DELAYS_MINUTES[attempts]
            )
            if now < due:
                continue

            self._attempts[payment_id] = attempts + 1
            if self._make_command(payment).execute():
                self._settled.add(payment_id)