import pytest

from app.modules.payments.dtos import PaymentStatus
from app.modules.payments.states import (
    InvalidPaymentTransitionError,
    can_transition,
    ensure_transition,
)

NOT_REFUNDABLE = [
    PaymentStatus.Initiated,
    PaymentStatus.FundsHeld,
    PaymentStatus.SentToBiller,
    PaymentStatus.Completed,
    PaymentStatus.Unknown,
    PaymentStatus.Rejected,
]


def test_failed_payment_can_be_refunded():
    assert can_transition(PaymentStatus.Failed, PaymentStatus.Refunded)


def test_unknown_payment_can_become_failed_after_reconciliation():
    assert can_transition(PaymentStatus.Unknown, PaymentStatus.Failed)


@pytest.mark.parametrize("status", NOT_REFUNDABLE)
def test_only_failed_payments_can_be_refunded(status):
    assert not can_transition(status, PaymentStatus.Refunded)


def test_unknown_payment_is_never_refunded_directly():
    with pytest.raises(InvalidPaymentTransitionError):
        ensure_transition(PaymentStatus.Unknown, PaymentStatus.Refunded)


def test_refunded_is_a_final_state():
    for status in PaymentStatus:
        assert not can_transition(PaymentStatus.Refunded, status)