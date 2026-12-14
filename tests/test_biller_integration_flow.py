import uuid
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from app.modules.biller_integration.aquaco import AquaCoAdapter
from app.modules.biller_integration.base import BillerError
from app.modules.biller_integration.electroco import ElectroCoAdapter
from app.modules.biller_integration.factory import BillerAdapterFactory
from app.modules.biller_integration.topupnet import TopUpNetAdapter
from app.modules.biller_integration.topupnet_callback import (
    TopUpNetCallbackHandler,
)
from app.modules.payments.dtos import PaymentStatus
from app.modules.payments.service import (
    InvalidPaymentError,
    PaymentService,
)
from app.modules.user.dtos import Role
from mock_billers.aquaco import app as aquaco_app
from mock_billers.electroco import app as electroco_app
from mock_billers.topupnet import app as topupnet_app


class FakePaymentRepository:
    def __init__(self):
        self.payment = SimpleNamespace(
            payment_id=uuid.uuid4(),
            payment_reference="PAY-INT1",
            customer_id=uuid.uuid4(),
            amount=Decimal("100.00"),
            fee=Decimal("2.50"),
            status=PaymentStatus.SentToBiller,
        )
        self.calls = []

    def create_and_hold(self, **kwargs):
        self.calls.append("create_and_hold")
        return self.payment, True

    def mark_sent_to_biller(self, payment_id):
        self.calls.append("mark_sent_to_biller")
        self.payment.status = PaymentStatus.SentToBiller
        return self.payment

    def complete_payment(self, payment_id, biller_reference=None):
        self.calls.append("complete_payment")
        self.payment.status = PaymentStatus.Completed
        return self.payment

    def fail_payment(self, payment_id):
        self.calls.append("fail_payment")
        self.payment.status = PaymentStatus.Failed
        return self.payment

    def refund_payment(self, payment_id):
        self.calls.append("refund_payment")
        self.payment.status = PaymentStatus.Refunded
        return self.payment

    def mark_unknown(self, payment_id):
        self.calls.append("mark_unknown")
        self.payment.status = PaymentStatus.Unknown
        return self.payment

    def get_payment_by_reference(self, payment_reference):
        if payment_reference == self.payment.payment_reference:
            return self.payment
        return None


class FakeCatalog:
    def __init__(self, biller_name, service_name, field_name):
        self.biller_name = biller_name
        self.service_name = service_name
        self.field_name = field_name

    def get_service(self, service_id):
        return SimpleNamespace(
            biller_id=uuid.uuid4(),
            name=self.service_name,
            is_active=True,
            min_amount=Decimal(5),
            max_amount=Decimal(10000),
            input_fields=[
                SimpleNamespace(
                    field_name=self.field_name,
                    is_required=True,
                    validation_rule=None,
                )
            ],
        )

    def get_biller(self, biller_id):
        return SimpleNamespace(name=self.biller_name, is_active=True)


class StubFactory:
    def __init__(self, adapter):
        self.adapter = adapter

    def get_adapter(self, biller_name):
        return self.adapter


def make_service(factory, biller_name, service_name, field_name):
    repository = FakePaymentRepository()
    catalog = FakeCatalog(biller_name, service_name, field_name)
    wallet_repository = Mock()
    wallet_repository.get_by_user_id.return_value = SimpleNamespace(
        wallet_id=uuid.uuid4()
    )
    service = PaymentService(
        repository,
        catalog,
        wallet_repository,
        adapter_factory=factory,
    )
    return service, repository


def make_dto(amount, field_name, value):
    return SimpleNamespace(
        service_id=uuid.uuid4(),
        amount=amount,
        input_values={field_name: value},
        model_dump=lambda mode="json": {
            "amount": str(amount),
            "input_values": {field_name: value},
        },
    )


def make_user():
    return SimpleNamespace(role=Role.Customer, user_id=uuid.uuid4())


@patch("app.modules.payments.service.event_publisher")
def test_electroco_payment_completes(_publisher):
    client = TestClient(electroco_app)
    client.post("/admin/mode", json={"mode": "normal"})
    adapter = ElectroCoAdapter(client=client)
    service, repository = make_service(
        StubFactory(adapter),
        "ElectroCo",
        "Electricity Bill",
        "meter_number",
    )

    result = service.create_payment(
        make_user(),
        make_dto(Decimal("350.00"), "meter_number", "123456"),
        "key-electroco-ok",
    )

    assert result.status == PaymentStatus.Completed
    assert "complete_payment" in repository.calls


@patch("app.modules.payments.service.event_publisher")
def test_electroco_timeout_becomes_unknown(_publisher):
    def timeout_handler(request):
        raise httpx.ReadTimeout("slow biller", request=request)

    client = httpx.Client(
        transport=httpx.MockTransport(timeout_handler),
        base_url="http://localhost:8001",
    )
    adapter = ElectroCoAdapter(client=client)
    service, repository = make_service(
        StubFactory(adapter),
        "ElectroCo",
        "Electricity Bill",
        "meter_number",
    )

    result = service.create_payment(
        make_user(),
        make_dto(Decimal("350.00"), "meter_number", "123456"),
        "key-electroco-slow",
    )

    assert result.status == PaymentStatus.Unknown
    assert "mark_unknown" in repository.calls
    assert "complete_payment" not in repository.calls
    assert "refund_payment" not in repository.calls


@patch("app.modules.payments.service.event_publisher")
def test_aquaco_refusal_refunds(_publisher):
    client = TestClient(aquaco_app)
    client.post(
        "/admin/mode",
        json={"mode": "refuse", "min_delay": 0, "max_delay": 0},
    )
    try:
        adapter = AquaCoAdapter(client=client)
        service, repository = make_service(
            StubFactory(adapter),
            "AquaCo",
            "Water Bill",
            "account_number",
        )

        result = service.create_payment(
            make_user(),
            make_dto(Decimal("120.00"), "account_number", "ACC-1001"),
            "key-aquaco-refuse",
        )
    finally:
        client.post(
            "/admin/mode",
            json={"mode": "normal", "min_delay": 2, "max_delay": 4},
        )

    assert result.status == PaymentStatus.Refunded
    assert "fail_payment" in repository.calls
    assert "refund_payment" in repository.calls
    assert "complete_payment" not in repository.calls


@patch("app.modules.payments.service.event_publisher")
def test_topupnet_accepted_stays_sent_to_biller(_publisher):
    client = TestClient(topupnet_app)
    client.post(
        "/admin/mode",
        json={"outcome": "never", "delay_seconds": 0},
    )
    try:
        adapter = TopUpNetAdapter(client=client)
        service, repository = make_service(
            StubFactory(adapter),
            "TopUpNet",
            "Mobile Top-Up",
            "phone_number",
        )

        result = service.create_payment(
            make_user(),
            make_dto(Decimal("50.00"), "phone_number", "01001234567"),
            "key-topupnet-accepted",
        )
    finally:
        client.post(
            "/admin/mode",
            json={"outcome": "success", "delay_seconds": 5},
        )

    assert result.status == PaymentStatus.SentToBiller
    assert "complete_payment" not in repository.calls
    assert "fail_payment" not in repository.calls
    assert "mark_unknown" not in repository.calls


@patch("app.modules.payments.service.event_publisher")
def test_duplicate_callback_settles_once(_publisher):
    service, repository = make_service(
        StubFactory(Mock()),
        "TopUpNet",
        "Mobile Top-Up",
        "phone_number",
    )
    handler = TopUpNetCallbackHandler(
        settle=service.settle_biller_callback
    )
    payload = {"reference": "PAY-INT1", "status": "success"}

    first = handler.handle(payload)
    second = handler.handle(payload)

    assert first == "settled"
    assert second == "duplicate"
    assert repository.calls.count("complete_payment") == 1


@patch("app.modules.payments.service.event_publisher")
def test_unknown_biller_rejected_before_hold(_publisher):
    service, repository = make_service(
        BillerAdapterFactory(),
        "NewCo",
        "New Service",
        "account_number",
    )

    with pytest.raises(InvalidPaymentError):
        service.create_payment(
            make_user(),
            make_dto(Decimal("50.00"), "account_number", "ACC-1"),
            "key-unknown-biller",
        )

    assert repository.calls == []


def test_factory_resolves_known_billers():
    factory = BillerAdapterFactory()

    assert isinstance(factory.get_adapter("ElectroCo"), ElectroCoAdapter)
    assert isinstance(factory.get_adapter("AquaCo"), AquaCoAdapter)
    assert isinstance(factory.get_adapter("TopUpNet"), TopUpNetAdapter)

    with pytest.raises(BillerError):
        factory.get_adapter("NewCo")