from __future__ import annotations

import uuid
from collections.abc import Callable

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