import asyncio
import random
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from fastapi import FastAPI, Request
from fastapi.responses import Response
from pydantic import BaseModel

app = FastAPI(title="Mock AquaCo")

BILLS = {"ACC-1001": Decimal("120.00")}

STATE = {"mode": "normal", "min_delay": 2.0, "max_delay": 4.0}

TRANSACTIONS: dict[str, tuple[str, str]] = {}

OK = "0"
ACCOUNT_NOT_FOUND = "E101"
AMOUNT_EXCEEDS_BILL = "E202"
BAD_REQUEST = "E400"
TRANSACTION_NOT_FOUND = "E404"
REFUSED = "E900"


class ModeRequest(BaseModel):
    mode: str
    min_delay: float = 2.0
    max_delay: float = 4.0


def xml_response(root: ET.Element) -> Response:
    body = '<?xml version="1.0" encoding="UTF-8"?>' + ET.tostring(root, encoding="unicode")
    return Response(content=body, media_type="text/xml")


def result(tag: str, code: str, message: str = "", **fields: str) -> Response:
    root = ET.Element(tag)
    ET.SubElement(root, "ResultCode").text = code
    ET.SubElement(root, "ResultMessage").text = message
    for name, value in fields.items():
        ET.SubElement(root, name).text = value
    return xml_response(root)


async def read_xml(request: Request) -> ET.Element | None:
    try:
        return ET.fromstring(await request.body())
    except ET.ParseError:
        return None


async def slow_down() -> None:
    await asyncio.sleep(random.uniform(STATE["min_delay"], STATE["max_delay"]))


@app.post("/admin/mode")
def set_mode(req: ModeRequest):
    STATE.update({"mode": req.mode, "min_delay": req.min_delay, "max_delay": req.max_delay})
    return STATE


@app.post("/soap/inquiry")
async def inquiry(request: Request):
    await slow_down()
    root = await read_xml(request)
    if root is None:
        return result("InquiryResponse", BAD_REQUEST, "Malformed XML")
    account = (root.findtext("AccountNo") or "").strip()
    if account not in BILLS:
        return result("InquiryResponse", ACCOUNT_NOT_FOUND, "Account not found")
    return result("InquiryResponse", OK, "Success", AccountNo=account, BillAmount=str(BILLS[account]))


@app.post("/soap/payment")
async def payment(request: Request):
    await slow_down()
    root = await read_xml(request)
    if root is None:
        return result("PaymentResponse", BAD_REQUEST, "Malformed XML")
    account = (root.findtext("AccountNo") or "").strip()
    reference = (root.findtext("TxnRef") or "").strip()
    try:
        amount = Decimal((root.findtext("PayAmount") or "").strip())
    except InvalidOperation:
        TRANSACTIONS[reference] = (BAD_REQUEST, "Invalid PayAmount")
        return result("PaymentResponse", BAD_REQUEST, "Invalid PayAmount", TxnRef=reference)
    if STATE["mode"] == "refuse":
        TRANSACTIONS[reference] = (REFUSED, "Payment refused by AquaCo")
        return result("PaymentResponse", REFUSED, "Payment refused by AquaCo", TxnRef=reference)
    if account not in BILLS:
        TRANSACTIONS[reference] = (ACCOUNT_NOT_FOUND, "Account not found")
        return result("PaymentResponse", ACCOUNT_NOT_FOUND, "Account not found", TxnRef=reference)
    if amount > BILLS[account]:
        TRANSACTIONS[reference] = (AMOUNT_EXCEEDS_BILL, "Amount exceeds bill")
        return result("PaymentResponse", AMOUNT_EXCEEDS_BILL, "Amount exceeds bill", TxnRef=reference)
    TRANSACTIONS[reference] = (OK, "Success")
    return result("PaymentResponse", OK, "Success", TxnRef=reference)


@app.post("/soap/payment-status")
async def payment_status(request: Request):
    root = await read_xml(request)
    if root is None:
        return result("PaymentResponse", BAD_REQUEST, "Malformed XML")
    reference = (root.findtext("TxnRef") or "").strip()
    stored = TRANSACTIONS.get(reference)
    if stored is None:
        return result("PaymentResponse", TRANSACTION_NOT_FOUND, "Transaction not found", TxnRef=reference)
    code, message = stored
    return result("PaymentResponse", code, message, TxnRef=reference)