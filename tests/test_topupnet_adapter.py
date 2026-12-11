from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.modules.biller_integration.base import (
    BillerError,
    PaymentOutcome,
)
from app.modules.biller_integration.topupnet import TopUpNetAdapter
from app.modules.biller_integration.topupnet_callback import (
    TopUpNetCallbackHandler,
)
from mock_billers.topupnet import app as mock_app


@pytest.fixture
def adapter():
    with TestClient(mock_app) as client:
        client.post(
            "/admin/mode",
            json={"outcome": "success", "delay_seconds": 0},
        )
        yield TopUpNetAdapter(
            client=client,
            callback_url="http://test/callback",
        )
        client.post(
            "/admin/mode",
            json={"outcome": "success", "delay_seconds": 5.0},
        )


def test_inquiry_raises(adapter):
    with pytest.raises(BillerError, match="does not support inquiry"):
        adapter.inquiry("01012345678")


def test_pay_success_mode_is_accepted(adapter):
    result = adapter.pay("01012345678", Decimal("50.00"), "TOP-1")
    assert result.outcome == PaymentOutcome.ACCEPTED
    assert result.reference == "TOP-1"


def test_pay_connect_error_is_refused():
    def _unreachable(request):
        raise httpx.ConnectError("unreachable", request=request)

    client = httpx.Client(transport=httpx.MockTransport(_unreachable))
    adapter = TopUpNetAdapter(client=client)
    result = adapter.pay("01012345678", Decimal("50.00"), "TOP-2")
    assert result.outcome == PaymentOutcome.REFUSED


def test_pay_timeout_maps_to_timeout():
    def _never_answers(request):
        raise httpx.TimeoutException("timed out", request=request)

    client = httpx.Client(transport=httpx.MockTransport(_never_answers))
    adapter = TopUpNetAdapter(client=client)
    result = adapter.pay("01012345678", Decimal("50.00"), "TOP-3")
    assert result.outcome == PaymentOutcome.TIMEOUT


def test_callback_success_settles_once():
    settled = []
    handler = TopUpNetCallbackHandler(settle=lambda ref, out, reason: settled.append((ref, out)))

    assert handler.handle({"reference": "TOP-1", "status": "success"}) == "settled"
    assert settled == [("TOP-1", PaymentOutcome.PAID)]


def test_callback_duplicate_is_ignored():
    settled = []
    handler = TopUpNetCallbackHandler(settle=lambda ref, out, reason: settled.append((ref, out)))

    handler.handle({"reference": "TOP-1", "status": "success"})
    assert handler.handle({"reference": "TOP-1", "status": "success"}) == "duplicate"
    assert len(settled) == 1


def test_callback_failed_settles_refused():
    settled = []
    handler = TopUpNetCallbackHandler(settle=lambda ref, out, reason: settled.append((ref, out, reason)))

    assert handler.handle({"reference": "TOP-2", "status": "failed", "reason": "Top-up failed"}) == "settled"
    assert settled == [("TOP-2", PaymentOutcome.REFUSED, "Top-up failed")]


def test_callback_invalid_payload_is_ignored():
    settled = []
    handler = TopUpNetCallbackHandler(settle=lambda ref, out, reason: settled.append(ref))

    assert handler.handle({"status": "success"}) == "ignored"
    assert handler.handle({"reference": "TOP-3", "status": "weird"}) == "ignored"
    assert settled == []