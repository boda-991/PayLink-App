import time

import pytest
from fastapi.testclient import TestClient

from mock_billers.electroco import STATE, app

client = TestClient(app)

PAYMENT = {"meter_number": "123456", "amount": "350.00", "reference": "PAY-1"}


@pytest.fixture(autouse=True)
def reset_mode():
    STATE.update({"mode": "normal", "delay_seconds": 12.0})
    yield
    STATE.update({"mode": "normal", "delay_seconds": 12.0})


def test_inquiry_returns_amount():
    r = client.get("/inquiry/123456")
    assert r.status_code == 200
    assert r.json()["amount_due"] == "350.00"


def test_inquiry_unknown_meter_returns_404():
    assert client.get("/inquiry/000000").status_code == 404


def test_payment_is_paid_in_normal_mode():
    r = client.post("/payments", json=PAYMENT)
    assert r.json() == {"status": "paid", "reference": "PAY-1"}


def test_payment_is_refused_in_refuse_mode():
    client.post("/admin/mode", json={"mode": "refuse"})
    r = client.post("/payments", json=PAYMENT)
    assert r.json()["status"] == "refused"


def test_payment_is_delayed_in_slow_mode():
    client.post("/admin/mode", json={"mode": "slow", "delay_seconds": 0.3})
    start = time.perf_counter()
    r = client.post("/payments", json=PAYMENT)
    assert time.perf_counter() - start >= 0.3
    assert r.json()["status"] == "paid"