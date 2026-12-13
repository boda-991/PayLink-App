import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.modules.biller_integration.base import PaymentOutcome
from app.modules.payments.dtos import PaymentStatus
from app.modules.payments.service import PaymentService


def make_payment(status):
    return SimpleNamespace(
        payment_id=uuid.uuid4(),
        payment_reference="PAY-TEST123",
        customer_id=uuid.uuid4(),
        amount=Decimal("100.00"),
        fee=Decimal("2.50"),
        status=status,
    )


def make_service(payment):
    repository = Mock()
    repository.get_payment_by_reference.return_value = payment
    repository.complete_payment.return_value = make_payment(
        PaymentStatus.Completed
    )
    repository.fail_payment.return_value = make_payment(
        PaymentStatus.Failed
    )
    repository.refund_payment.return_value = make_payment(
        PaymentStatus.Refunded
    )
    service = PaymentService(repository, Mock(), Mock())
    return service, repository


@patch("app.modules.payments.service.event_publisher")
def test_callback_success_completes_payment(_publisher):
    payment = make_payment(PaymentStatus.SentToBiller)
    service, repository = make_service(payment)

    result = service.settle_biller_callback(
        "PAY-TEST123", PaymentOutcome.PAID
    )

    repository.complete_payment.assert_called_once()
    repository.fail_payment.assert_not_called()
    assert result.status == PaymentStatus.Completed


@patch("app.modules.payments.service.event_publisher")
def test_callback_failure_refunds_payment(_publisher):
    payment = make_payment(PaymentStatus.SentToBiller)
    service, repository = make_service(payment)

    result = service.settle_biller_callback(
        "PAY-TEST123", PaymentOutcome.REFUSED, "declined"
    )

    repository.fail_payment.assert_called_once()
    repository.refund_payment.assert_called_once()
    repository.complete_payment.assert_not_called()
    assert result.status == PaymentStatus.Refunded


@patch("app.modules.payments.service.event_publisher")
def test_duplicate_callback_is_ignored(_publisher):
    payment = make_payment(PaymentStatus.Completed)
    service, repository = make_service(payment)

    result = service.settle_biller_callback(
        "PAY-TEST123", PaymentOutcome.PAID
    )

    repository.complete_payment.assert_not_called()
    repository.fail_payment.assert_not_called()
    repository.refund_payment.assert_not_called()
    assert result.status == PaymentStatus.Completed


@patch("app.modules.payments.service.event_publisher")
def test_unknown_reference_returns_none(_publisher):
    service, _repository = make_service(None)

    result = service.settle_biller_callback(
        "PAY-UNKNOWN", PaymentOutcome.PAID
    )

    assert result is None