from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.modules.biller_integration.aquaco import AquaCoAdapter
from app.modules.biller_integration.base import PaymentOutcome
from app.modules.biller_integration.electroco import ElectroCoAdapter
from app.modules.biller_integration.topupnet import TopUpNetAdapter
from mock_billers import aquaco as aquaco_mock
from mock_billers import electroco as electroco_mock
from mock_billers import topupnet as topupnet_mock


@pytest.fixture(autouse=True)
def reset_mocks():
    electroco_mock.STATE["mode"] = "normal"
    electroco_mock.TRANSACTIONS.clear()
    aquaco_mock.STATE.update(
        {"mode": "normal", "min_delay": 0, "max_delay": 0}
    )
    aquaco_mock.TRANSACTIONS.clear()
    topupnet_mock.STATE.update(
        {"outcome": "success", "delay_seconds": 0}
    )
    topupnet_mock.TRANSACTIONS.clear()
    yield
    electroco_mock.STATE["mode"] = "normal"
    aquaco_mock.STATE.update(
        {"mode": "normal", "min_delay": 2.0, "max_delay": 4.0}
    )
    topupnet_mock.STATE.update(
        {"outcome": "success", "delay_seconds": 5.0}
    )


def test_electroco_status_after_paid():
    adapter = ElectroCoAdapter(client=TestClient(electroco_mock.app))
    adapter.pay("123456", Decimal("350.00"), "PAY-S1")
    result = adapter.transaction_status("PAY-S1")
    assert result.outcome == PaymentOutcome.PAID


def test_electroco_status_after_refused():
    electroco_mock.STATE["mode"] = "refuse"
    adapter = ElectroCoAdapter(client=TestClient(electroco_mock.app))
    adapter.pay("123456", Decimal("350.00"), "PAY-S2")
    result = adapter.transaction_status("PAY-S2")
    assert result.outcome == PaymentOutcome.REFUSED


def test_electroco_status_unknown_reference():
    adapter = ElectroCoAdapter(client=TestClient(electroco_mock.app))
    result = adapter.transaction_status("PAY-NOPE")
    assert result.outcome == PaymentOutcome.TIMEOUT


def test_aquaco_status_after_paid():
    adapter = AquaCoAdapter(client=TestClient(aquaco_mock.app))
    adapter.pay("ACC-1001", Decimal("120.00"), "PAY-S3")
    result = adapter.transaction_status("PAY-S3")
    assert result.outcome == PaymentOutcome.PAID


def test_aquaco_status_after_refused():
    aquaco_mock.STATE["mode"] = "refuse"
    adapter = AquaCoAdapter(client=TestClient(aquaco_mock.app))
    adapter.pay("ACC-1001", Decimal("120.00"), "PAY-S4")
    result = adapter.transaction_status("PAY-S4")
    assert result.outcome == PaymentOutcome.REFUSED


def test_aquaco_status_unknown_reference():
    adapter = AquaCoAdapter(client=TestClient(aquaco_mock.app))
    result = adapter.transaction_status("PAY-NOPE")
    assert result.outcome == PaymentOutcome.TIMEOUT


def test_topupnet_status_after_success():
    adapter = TopUpNetAdapter(client=TestClient(topupnet_mock.app))
    adapter.pay("01000000000", Decimal("50.00"), "PAY-S5")
    result = adapter.transaction_status("PAY-S5")
    assert result.outcome == PaymentOutcome.PAID


def test_topupnet_status_after_failed():
    topupnet_mock.STATE["outcome"] = "failed"
    adapter = TopUpNetAdapter(client=TestClient(topupnet_mock.app))
    adapter.pay("01000000000", Decimal("50.00"), "PAY-S6")
    result = adapter.transaction_status("PAY-S6")
    assert result.outcome == PaymentOutcome.REFUSED


def test_topupnet_status_still_pending():
    topupnet_mock.STATE["outcome"] = "never"
    adapter = TopUpNetAdapter(client=TestClient(topupnet_mock.app))
    adapter.pay("01000000000", Decimal("50.00"), "PAY-S7")
    result = adapter.transaction_status("PAY-S7")
    assert result.outcome == PaymentOutcome.TIMEOUT


def test_topupnet_status_unknown_reference():
    adapter = TopUpNetAdapter(client=TestClient(topupnet_mock.app))
    result = adapter.transaction_status("PAY-NOPE")
    assert result.outcome == PaymentOutcome.TIMEOUT