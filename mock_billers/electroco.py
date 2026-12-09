import asyncio
from decimal import Decimal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

app = FastAPI(title="Mock ElectroCo")

BILLS = {"123456": Decimal("350.00")}

STATE = {"mode": "normal", "delay_seconds": 12.0}


class PayRequest(BaseModel):
    meter_number: str
    amount: Decimal
    reference: str


class ModeRequest(BaseModel):
    mode: str
    delay_seconds: float = 12.0


@app.post("/admin/mode")
def set_mode(req: ModeRequest):
    if req.mode not in ("normal", "slow", "refuse"):
        raise HTTPException(status_code=400, detail="mode must be normal, slow or refuse")
    STATE["mode"] = req.mode
    STATE["delay_seconds"] = req.delay_seconds
    return STATE


@app.get("/inquiry/{meter_number}")
def inquiry(meter_number: str):
    if meter_number not in BILLS:
        raise HTTPException(status_code=404, detail="meter not found")
    return {"meter_number": meter_number, "amount_due": str(BILLS[meter_number])}


@app.post("/payments")
async def pay(req: PayRequest):
    if STATE["mode"] == "slow":
        await asyncio.sleep(STATE["delay_seconds"])
    if STATE["mode"] == "refuse":
        return {"status": "refused", "reference": req.reference, "error_code": "REFUSED"}
    return {"status": "paid", "reference": req.reference}