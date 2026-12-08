import pytest
from fastapi.testclient import TestClient

from mock_billers import topupnet
from mock_billers.topupnet import STATE, app

client = TestClient(app)

CALLBACK_URL = "http://paylink.test/callbacks/topupnet"
BODY = {
    "phone_number": "01012345678",
    "amount": "50.00",
    "reference": "PAY-1",
    "callback_url": CALLBACK_URL,
}


@pytest.fixture(autouse=True)
def recorded_callbacks(monkeypatch):
    """بنستبدل الـ callback الحقيقي بدالة بتسجّل اللي اتبعت، وبنلغي التأخير."""
    STATE.update({"outcome": "success", "delay_seconds": 0.0})
    calls = []

    async def fake_post_callback(url, payload):
        calls.append((url, payload))

    monkeypatch.setattr(topupnet, "post_callback", fake_post_callback)
    yield calls
    STATE.update({"outcome": "success", "delay_seconds": 5.0})


def test_topup_is_accepted_immediately():
    r = client.post("/topups", json=BODY)
    assert r.status_code == 200
    assert r.json() == {"status": "accepted", "reference": "PAY-1"}


def test_success_callback_is_sent_after_accept(recorded_callbacks):
    client.post("/topups", json=BODY)
    assert recorded_callbacks == [(CALLBACK_URL, {"reference": "PAY-1", "status": "success"})]


def test_failed_callback_carries_a_reason(recorded_callbacks):
    client.post("/admin/mode", json={"outcome": "failed", "delay_seconds": 0})
    client.post("/topups", json=BODY)
    assert len(recorded_callbacks) == 1
    payload = recorded_callbacks[0][1]
    assert payload["status"] == "failed"
    assert payload["reason"]


def test_duplicate_mode_sends_the_same_success_twice(recorded_callbacks):
    client.post("/admin/mode", json={"outcome": "duplicate", "delay_seconds": 0})
    client.post("/topups", json=BODY)
    assert len(recorded_callbacks) == 2
    assert recorded_callbacks[0] == recorded_callbacks[1]


def test_never_mode_sends_no_callback(recorded_callbacks):
    client.post("/admin/mode", json={"outcome": "never", "delay_seconds": 0})
    r = client.post("/topups", json=BODY)
    assert r.json()["status"] == "accepted"
    assert recorded_callbacks == []


def test_non_positive_amount_is_rejected():
    r = client.post("/topups", json={**BODY, "amount": "0"})
    assert r.status_code == 422


def test_unknown_outcome_is_rejected():
    r = client.post("/admin/mode", json={"outcome": "explode"})
    assert r.status_code == 400