import asyncio
import hashlib
import hmac
import os
from decimal import Decimal

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, ValidationError

app = FastAPI(title="Mock ElectroCo")

BILLS = {"123456": Decimal("350.00")}

STATE = {"mode": "normal", "delay_seconds": 12.0}

TRANSACTIONS: dict[str, str] = {}

SIGNING_SECRET = os.environ.get(
    "ELECTROCO_SIGNING_SECRET", "dev-electroco-secret"
)


class PayRequest(BaseModel):
    meter_number: str
    amount: Decimal
    reference: str


class PayRequestV2(BaseModel):
    meterNo: str
    amountPiasters: int
    txnRef: str


class ModeRequest(BaseModel):
    mode: str
    delay_seconds: float = 12.0


def verify_signature(
    method: str,
    path: str,
    body: bytes,
    signature: str | None,
) -> None:
    payload = f"{method} {path}\n".encode() + body
    expected = hmac.new(
        SIGNING_SECRET.encode(),
        payload,
        hashlib.sha256,
    ).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature):
        raise HTTPException(status_code=401, detail="invalid signature")


@app.post("/admin/mode")
def set_mode(req: ModeRequest):
    if req.mode not in ("normal", "slow", "refuse"):
        raise HTTPException(
            status_code=400,
            detail="mode must be normal, slow or refuse",
        )
    STATE["mode"] = req.mode
    STATE["delay_seconds"] = req.delay_seconds
    return STATE


@app.get("/inquiry/{meter_number}")
def inquiry(meter_number: str):
    if meter_number not in BILLS:
        raise HTTPException(status_code=404, detail="meter not found")
    return {
        "meter_number": meter_number,
        "amount_due": str(BILLS[meter_number]),
    }


@app.post("/payments")
async def pay(req: PayRequest):
    result = "refused" if STATE["mode"] == "refuse" else "paid"
    TRANSACTIONS[req.reference] = result
    if STATE["mode"] == "slow":
        await asyncio.sleep(STATE["delay_seconds"])
    if result == "refused":
        return {
            "status": "refused",
            "reference": req.reference,
            "error_code": "REFUSED",
        }
    return {"status": "paid", "reference": req.reference}


@app.get("/v2/inquiry/{meter_no}")
def inquiry_v2(
    meter_no: str,
    x_electroco_signature: str | None = Header(default=None),
):
    verify_signature(
        "GET",
        f"/v2/inquiry/{meter_no}",
        b"",
        x_electroco_signature,
    )
    if meter_no not in BILLS:
        raise HTTPException(status_code=404, detail="meter not found")
    return {
        "meterNo": meter_no,
        "amountDuePiasters": int(BILLS[meter_no] * 100),
    }


@app.post("/v2/payments")
async def pay_v2(
    request: Request,
    x_electroco_signature: str | None = Header(default=None),
):
    body = await request.body()
    verify_signature("POST", "/v2/payments", body, x_electroco_signature)
    try:
        req = PayRequestV2.model_validate_json(body)
    except ValidationError:
        raise HTTPException(
            status_code=422, detail="invalid v2 payment"
        ) from None
    result = "REFUSED" if STATE["mode"] == "refuse" else "PAID"
    TRANSACTIONS[req.txnRef] = result.lower()
    if STATE["mode"] == "slow":
        await asyncio.sleep(STATE["delay_seconds"])
    if result == "REFUSED":
        return {
            "result": "REFUSED",
            "txnRef": req.txnRef,
            "reasonCode": "REFUSED",
        }
    return {"result": "PAID", "txnRef": req.txnRef}


@app.get("/v2/payments/{txn_ref}")
def payment_status_v2(
    txn_ref: str,
    x_electroco_signature: str | None = Header(default=None),
):
    verify_signature(
        "GET",
        f"/v2/payments/{txn_ref}",
        b"",
        x_electroco_signature,
    )
    result = TRANSACTIONS.get(txn_ref)
    if result is None:
        raise HTTPException(
            status_code=404, detail="transaction not found"
        )
    return {"result": result.upper(), "txnRef": txn_ref}