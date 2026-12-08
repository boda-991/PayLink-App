import time
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from mock_billers.aquaco import STATE, app

client = TestClient(app)
XML = {"Content-Type": "text/xml"}


def inquiry_xml(account: str) -> str:
    return f"<InquiryRequest><AccountNo>{account}</AccountNo></InquiryRequest>"


def payment_xml(account: str, amount: str, ref: str = "PAY-1") -> str:
    return (
        "<PaymentRequest>"
        f"<AccountNo>{account}</AccountNo><PayAmount>{amount}</PayAmount><TxnRef>{ref}</TxnRef>"
        "</PaymentRequest>"
    )


def post(path: str, body: str) -> ET.Element:
    r = client.post(path, content=body, headers=XML)
    assert r.headers["content-type"].startswith("text/xml")
    return ET.fromstring(r.text)


@pytest.fixture(autouse=True)
def fast_normal_mode():
    STATE.update({"mode": "normal", "min_delay": 0.0, "max_delay": 0.0})
    yield
    STATE.update({"mode": "normal", "min_delay": 2.0, "max_delay": 4.0})


def test_inquiry_returns_bill_amount():
    root = post("/soap/inquiry", inquiry_xml("ACC-1001"))
    assert root.findtext("ResultCode") == "0"
    assert root.findtext("BillAmount") == "120.00"


def test_inquiry_unknown_account_returns_e101():
    root = post("/soap/inquiry", inquiry_xml("NOPE"))
    assert root.findtext("ResultCode") == "E101"


def test_payment_of_exact_bill_amount_succeeds():
    root = post("/soap/payment", payment_xml("ACC-1001", "120.00"))
    assert root.findtext("ResultCode") == "0"
    assert root.findtext("TxnRef") == "PAY-1"


def test_payment_above_bill_amount_is_rejected_with_e202():
    root = post("/soap/payment", payment_xml("ACC-1001", "120.01"))
    assert root.findtext("ResultCode") == "E202"


def test_payment_is_refused_in_refuse_mode():
    client.post("/admin/mode", json={"mode": "refuse", "min_delay": 0, "max_delay": 0})
    root = post("/soap/payment", payment_xml("ACC-1001", "120.00"))
    assert root.findtext("ResultCode") == "E900"


def test_malformed_xml_returns_e400():
    root = post("/soap/payment", "<not-closed>")
    assert root.findtext("ResultCode") == "E400"


def test_response_is_delayed():
    client.post("/admin/mode", json={"mode": "normal", "min_delay": 0.3, "max_delay": 0.3})
    start = time.perf_counter()
    post("/soap/inquiry", inquiry_xml("ACC-1001"))
    assert time.perf_counter() - start >= 0.3