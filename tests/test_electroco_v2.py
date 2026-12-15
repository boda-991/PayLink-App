import hashlib
import hmac
import json
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.modules.biller_integration.base import BillerError, PaymentOutcome
from app.modules.biller_integration.electroco import ElectroCoAdapter
from mock_billers.electroco import STATE, app


@pytest.fixture(autouse=True)
def reset_mode():
    STATE["mode"] = "normal"
    yield
    STATE["mode"] = "normal"


def make_adapter(**kwargs):
    return ElectroCoAdapter(client=TestClient(app), **kwargs)


def test_v2_inquiry_returns_pounds():
    result = make_adapter().inquiry("123456")
    assert result.amount_due == Decimal("350.00")


def test_v2_inquiry_unknown_meter():
    with pytest.raises(BillerError, match="Meter not found"):
        make_adapter().inquiry("000000")


def test_v2_pay_paid():
    result = make_adapter().pay("123456", Decimal("350.00"), "PAY-1")
    assert result.outcome == PaymentOutcome.PAID
    assert result.reference == "PAY-1"


def test_v2_pay_refused():
    STATE["mode"] = "refuse"
    result = make_adapter().pay("123456", Decimal("350.00"), "PAY-2")
    assert result.outcome == PaymentOutcome.REFUSED
    assert result.reason == "REFUSED"


def test_v2_pay_wrong_signature_refused():
    adapter = make_adapter(signing_secret="wrong-secret")
    result = adapter.pay("123456", Decimal("350.00"), "PAY-3")
    assert result.outcome == PaymentOutcome.REFUSED
    assert "signature" in result.reason


def test_v2_inquiry_wrong_signature_rejected():
    adapter = make_adapter(signing_secret="wrong-secret")
    with pytest.raises(BillerError):
        adapter.inquiry("123456")


def test_v2_unsigned_request_rejected():
    client = TestClient(app)
    response = client.get("/v2/inquiry/123456")
    assert response.status_code == 401


def test_v2_pay_sends_piasters_and_valid_signature():
    captured = {}

    def handler(request):
        captured["body"] = json.loads(request.content)
        captured["signature"] = request.headers["X-ElectroCo-Signature"]
        captured["raw"] = request.content
        return httpx.Response(200, json={"result": "PAID", "txnRef": "PAY-4"})

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="http://electroco.test",
    )
    adapter = ElectroCoAdapter(client=client, signing_secret="test-secret")
    result = adapter.pay("123456", Decimal("10.005"), "PAY-4")

    assert result.outcome == PaymentOutcome.PAID
    assert captured["body"] == {
        "meterNo": "123456",
        "amountPiasters": 1001,
        "txnRef": "PAY-4",
    }
    payload = b"POST /v2/payments\n" + captured["raw"]
    expected = hmac.new(
        b"test-secret", payload, hashlib.sha256
    ).hexdigest()
    assert captured["signature"] == expected


def test_v2_pay_timeout_is_unknown_outcome():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    client = httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url="http://electroco.test",
    )
    adapter = ElectroCoAdapter(client=client)
    result = adapter.pay("123456", Decimal("350.00"), "PAY-5")
    assert result.outcome == PaymentOutcome.TIMEOUT
