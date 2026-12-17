import uuid
from unittest.mock import Mock

import pytest

from app.modules.biller_integration.base import (
    BillerError,
    PaymentOutcome,
    PaymentResult,
)
from app.modules.payments.retries import CheckPaymentStatusCommand

PAYMENT_ID = uuid.uuid4()
REFERENCE = "PAY-TEST123"


def make_command(adapter_result=None, adapter_error=None):
    adapter = Mock()
    if adapter_error is not None:
        adapter.transaction_status.side_effect = adapter_error
    else:
        adapter.transaction_status.return_value = adapter_result
    repository = Mock()
    published = []
    command = CheckPaymentStatusCommand(
        payment_id=PAYMENT_ID,
        reference=REFERENCE,
        adapter=adapter,
        repository=repository,
        publish=lambda name, payment: published.append(name),
    )
    return command, adapter, repository, published


def called(repository):
    return [call[0] for call in repository.method_calls]


def test_paid_answer_completes_the_payment():
    result = PaymentResult(outcome=PaymentOutcome.PAID, reference="B-1")
    command, adapter, repository, published = make_command(result)

    resolved = command.execute()

    adapter.transaction_status.assert_called_once_with(REFERENCE)
    repository.complete_payment.assert_called_once_with(
        PAYMENT_ID, biller_reference="B-1"
    )
    assert resolved is True
    assert published == ["PaymentCompleted"]


def test_refused_answer_fails_then_refunds_in_that_order():
    result = PaymentResult(outcome=PaymentOutcome.REFUSED, reason="E101")
    command, _, repository, published = make_command(result)

    resolved = command.execute()

    assert called(repository) == ["fail_payment", "refund_payment"]
    assert resolved is True
    assert published == ["PaymentFailed", "PaymentRefunded"]


@pytest.mark.parametrize(
    "outcome", [PaymentOutcome.TIMEOUT, PaymentOutcome.ACCEPTED]
)
def test_unclear_answer_changes_nothing(outcome):
    result = PaymentResult(outcome=outcome)
    command, _, repository, published = make_command(result)

    resolved = command.execute()

    assert called(repository) == []
    assert resolved is False
    assert published == []


def test_biller_error_never_refunds_and_never_fails():
    command, _, repository, published = make_command(
        adapter_error=BillerError("Cannot reach ElectroCo")
    )

    resolved = command.execute()

    assert called(repository) == []
    assert resolved is False
    assert published == []