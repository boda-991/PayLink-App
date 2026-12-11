from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.modules.biller_integration.base import (
    BILLER_TIMEOUT_SECONDS,
    BillerError,
    PaymentOutcome,
)
from app.modules.biller_integration.electroco import ElectroCoAdapter
from mock_billers.electroco import app as mock_app


@pytest.fixture
def adapter():
    with TestClient(mock_app) as client:
        client.post("/admin/mode", json={"mode": "normal"})
        yield ElectroCoAdapter(client=client)
        client.post("/admin/mode", json={"mode": "normal"})


def test_inquiry_returns_amount_due(adapter):
    result = adapter.inquiry("123456")
    assert result.amount_due == Decimal("350.00")


def test_inquiry_unknown_meter_raises(adapter):
    with pytest.raises(BillerError, match="Meter not found"):
        adapter.inquiry("000000")


def test_pay_normal_mode_is_paid(adapter):
    result = adapter.pay("123456", Decimal("350.00"), "REF-1")
    assert result.outcome == PaymentOutcome.PAID
    assert result.reference == "REF-1"


def test_pay_refuse_mode_is_refused(adapter):
    with TestClient(mock_app) as client:
        client.post("/admin/mode", json={"mode": "refuse"})

    result = adapter.pay("123456", Decimal("350.00"), "REF-2")
    assert result.outcome == PaymentOutcome.REFUSED
    assert result.reason == "REFUSED"


def test_pay_timeout_maps_to_timeout():
    def _never_answers(request):
        raise httpx.TimeoutException("timed out", request=request)

    client = httpx.Client(transport=httpx.MockTransport(_never_answers))
    adapter = ElectroCoAdapter(client=client)
    result = adapter.pay("123456", Decimal("350.00"), "REF-3")
    assert result.outcome == PaymentOutcome.TIMEOUT


def test_default_client_timeout_is_10_seconds():
    adapter = ElectroCoAdapter(base_url="http://localhost:8001")
    assert adapter._client.timeout.read == BILLER_TIMEOUT_SECONDS