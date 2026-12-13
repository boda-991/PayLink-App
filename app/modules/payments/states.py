# app/modules/payments/states.py
from abc import ABC

from app.modules.payments.dtos import PaymentStatus


class InvalidPaymentTransitionError(ValueError):
    """Raised when a payment cannot move to the requested state."""


class PaymentState(ABC):
    """Base class for one payment state.

    Each state class owns the transitions allowed from that
    state. This is the State pattern: the payment behaviour
    changes through its current state object instead of large
    if/elif checks spread across the repository.
    """

    status: PaymentStatus
    allowed_transitions: frozenset[PaymentStatus] = frozenset()

    def can_transition_to(self, next_status: PaymentStatus) -> bool:
        return next_status in self.allowed_transitions

    def ensure_transition_to(self, next_status: PaymentStatus) -> None:
        if not self.can_transition_to(next_status):
            raise InvalidPaymentTransitionError(
                f"Payment cannot move from {self.status.value} "
                f"to {next_status.value}"
            )


class InitiatedState(PaymentState):
    status = PaymentStatus.Initiated
    allowed_transitions = frozenset(
        {
            PaymentStatus.FundsHeld,
            PaymentStatus.Rejected,
        }
    )


class FundsHeldState(PaymentState):
    status = PaymentStatus.FundsHeld
    allowed_transitions = frozenset(
        {
            PaymentStatus.SentToBiller,
            PaymentStatus.Completed,
            PaymentStatus.Failed,
            PaymentStatus.Unknown,
        }
    )


class SentToBillerState(PaymentState):
    status = PaymentStatus.SentToBiller
    allowed_transitions = frozenset(
        {
            PaymentStatus.Completed,
            PaymentStatus.Failed,
            PaymentStatus.Unknown,
        }
    )


class CompletedState(PaymentState):
    status = PaymentStatus.Completed


class FailedState(PaymentState):
    status = PaymentStatus.Failed
    allowed_transitions = frozenset(
        {
            PaymentStatus.Refunded,
        }
    )


class UnknownState(PaymentState):
    status = PaymentStatus.Unknown
    allowed_transitions = frozenset(
        {
            PaymentStatus.Completed,
            PaymentStatus.Failed,
        }
    )


class RefundedState(PaymentState):
    status = PaymentStatus.Refunded


class RejectedState(PaymentState):
    status = PaymentStatus.Rejected


PAYMENT_STATES: dict[PaymentStatus, PaymentState] = {
    state.status: state
    for state in (
        InitiatedState(),
        FundsHeldState(),
        SentToBillerState(),
        CompletedState(),
        FailedState(),
        UnknownState(),
        RefundedState(),
        RejectedState(),
    )
}


def get_payment_state(status: PaymentStatus) -> PaymentState:
    """Return the state object for a stored payment status."""
    return PAYMENT_STATES[status]


def can_transition(
    current_status: PaymentStatus,
    next_status: PaymentStatus,
) -> bool:
    """Return True when the current state allows the transition."""
    return get_payment_state(current_status).can_transition_to(
        next_status
    )


def ensure_transition(
    current_status: PaymentStatus,
    next_status: PaymentStatus,
) -> None:
    """Raise InvalidPaymentTransitionError for a forbidden move."""
    get_payment_state(current_status).ensure_transition_to(
        next_status
    )