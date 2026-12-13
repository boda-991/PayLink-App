import uuid
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.modules.biller_integration.base import (
    PaymentOutcome,
    PaymentResult,
)
from app.modules.payments.dtos import (
    CreatePaymentDTO,
    PaymentDTO,
    PaymentStatus,
)
from app.modules.payments.service import PaymentService
from app.modules.user.dtos import Role, UserDTO, VerificationLevel

PAYMENT_ID = uuid.uuid4()
CUSTOMER_ID = uuid.uuid4()
WALLET_ID = uuid.uuid4()
SERVICE_ID = uuid.uuid4()

OUTCOMES = {
    "completed": PaymentOutcome.PAID,
    "failed": PaymentOutcome.REFUSED,
    "unknown": PaymentOutcome.TIMEOUT,
}


class FakeBillerAdapter:
    def __init__(self, factory):
        self.factory = factory

    def pay(self, account, amount, reference):
        return PaymentResult(
            outcome=self.factory.outcome,
            reference=reference,
            reason="fake",
        )


class FakeAdapterFactory:
    def __init__(self):
        self.outcome = PaymentOutcome.PAID

    def get_adapter(self, biller_name):
        return FakeBillerAdapter(self)


def make_user():
    return UserDTO(
        user_id=CUSTOMER_ID,
        full_name="Sara Ahmed",
        email="sara@example.com",
        phone_number="01001234567",
        role=Role.Customer,
        verification_level=VerificationLevel.Basic,
        is_blocked=False,
        blocked_until=None,
        created_at=datetime.now(UTC),
    )


def make_payment(status):
    return PaymentDTO(
        payment_id=PAYMENT_ID,
        payment_reference="PAY-TEST",
        customer_id=CUSTOMER_ID,
        wallet_id=WALLET_ID,
        service_id=SERVICE_ID,
        input_values={},
        amount=Decimal("200.00"),
        fee=Decimal("2.50"),
        status=status,
        created_at=datetime.now(UTC),
    )


def make_service():
    repository = Mock()
    repository.create_and_hold.return_value = (
        make_payment(PaymentStatus.FundsHeld),
        True,
    )
    repository.mark_sent_to_biller.return_value = make_payment(
        PaymentStatus.SentToBiller
    )

    catalog = Mock()
    catalog.get_service.return_value = SimpleNamespace(
        biller_id=uuid.uuid4(),
        name="Electricity",
        is_active=True,
        min_amount=Decimal("5.00"),
        max_amount=Decimal("10000.00"),
        input_fields=[],
    )
    catalog.get_biller.return_value = SimpleNamespace(
        name="ElectroCo",
        is_active=True,
    )

    wallets = Mock()
    wallets.get_by_user_id.return_value = SimpleNamespace(
        wallet_id=WALLET_ID
    )

    service = PaymentService(
        repository,
        catalog,
        wallets,
        adapter_factory=FakeAdapterFactory(),
    )
    return service, repository


def make_failing_service():
    service, repository = make_service()
    repository.fail_payment.return_value = make_payment(
        PaymentStatus.Failed
    )
    repository.refund_payment.return_value = make_payment(
        PaymentStatus.Refunded
    )
    return service, repository


def pay(service, biller_result):
    dto = CreatePaymentDTO(service_id=SERVICE_ID, amount=Decimal("200.00"))
    service.adapter_factory.outcome = OUTCOMES[biller_result]
    with patch("app.modules.payments.service.event_publisher") as events:
        result = service.create_payment(make_user(), dto, "key-1")
    published = [call.args[0] for call in events.publish.call_args_list]
    return result, published


def test_biller_refusal_ends_with_a_refund():
    service, repository = make_failing_service()

    result, _ = pay(service, "failed")

    repository.fail_payment.assert_called_once_with(PAYMENT_ID)
    repository.refund_payment.assert_called_once_with(PAYMENT_ID)
    assert result.status == PaymentStatus.Refunded


def test_customer_is_still_told_the_payment_failed():
    service, _ = make_failing_service()

    _, published = pay(service, "failed")

    assert "PaymentFailed" in published


def test_a_refund_event_is_published():
    service, _ = make_failing_service()

    _, published = pay(service, "failed")

    assert "PaymentRefunded" in published


def test_unknown_payment_is_not_refunded():
    service, repository = make_service()
    repository.mark_unknown.return_value = make_payment(
        PaymentStatus.Unknown
    )

    result, _ = pay(service, "unknown")

    repository.refund_payment.assert_not_called()
    assert result.status == PaymentStatus.Unknown


def test_completed_payment_is_not_refunded():
    service, repository = make_service()
    repository.complete_payment.return_value = make_payment(
        PaymentStatus.Completed
    )

    result, _ = pay(service, "completed")

    repository.refund_payment.assert_not_called()
    assert result.status == PaymentStatus.Completed