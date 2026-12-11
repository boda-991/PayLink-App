from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.modules.biller_integration.aquaco import AquaCoAdapter
from app.modules.biller_integration.base import BillerError, PaymentOutcome
from mock_billers.aquaco import app as mock_app


@pytest.fixture
def adapter():
    with TestClient(mock_app) as client:
        client.post(
            "/admin/mode",
            json={"mode": "normal", "min_delay": 0, "max_delay": 0},
        )
        yield AquaCoAdapter(client=client)
        client.post(
            "/admin/mode",
            json={"mode": "normal", "min_delay": 2.0, "max_delay": 4.0},
        )


def test_inquiry_returns_amount_due(adapter):
    result = adapter.inquiry("ACC-1001")
    assert result.amount_due == Decimal("120.00")


def test_inquiry_unknown_account_raises(adapter):
    with pytest.raises(BillerError, match="Account not found"):
        adapter.inquiry("ACC-9999")


def test_pay_normal_mode_is_paid(adapter):
    result = adapter.pay("ACC-1001", Decimal("120.00"), "TXN-1")
    assert result.outcome == PaymentOutcome.PAID
    assert result.reference == "TXN-1"


def test_pay_amount_exceeds_bill_is_refused(adapter):
    result = adapter.pay("ACC-1001", Decimal("200.00"), "TXN-2")
    assert result.outcome == PaymentOutcome.REFUSED
    assert "E202" in result.reason


def test_pay_refuse_mode_is_refused(adapter):
    with TestClient(mock_app) as client:
        client.post(
            "/admin/mode",
            json={"mode": "refuse", "min_delay": 0, "max_delay": 0},
        )
    result = adapter.pay("ACC-1001", Decimal("120.00"), "TXN-3")
    assert result.outcome == PaymentOutcome.REFUSED
    assert "E900" in result.reason


def test_pay_timeout_maps_to_timeout():
    def _never_answers(request):
        raise httpx.TimeoutException("timed out", request=request)

    client = httpx.Client(transport=httpx.MockTransport(_never_answers))
    adapter = AquaCoAdapter(client=client)
    result = adapter.pay("ACC-1001", Decimal("120.00"), "TXN-4")
    assert result.outcome == PaymentOutcome.TIMEOUT