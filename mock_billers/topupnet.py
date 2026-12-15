import asyncio
from decimal import Decimal

import httpx
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="Mock TopUpNet")

OUTCOMES = ("success", "failed", "duplicate", "never")
STATE = {"outcome": "success", "delay_seconds": 5.0}

TRANSACTIONS: dict[str, str] = {}


class TopUpRequest(BaseModel):
    phone_number: str = Field(min_length=1)
    amount: Decimal = Field(gt=0)
    reference: str = Field(min_length=1)
    callback_url: str


class ModeRequest(BaseModel):
    outcome: str
    delay_seconds: float = 5.0


async def post_callback(url: str, payload: dict) -> None:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            await client.post(url, json=payload)
    except httpx.HTTPError:
        return


async def run_callbacks(callback_url: str, reference: str) -> None:
    outcome = STATE["outcome"]
    if outcome == "never":
        return
    await asyncio.sleep(STATE["delay_seconds"])
    if outcome == "failed":
        TRANSACTIONS[reference] = "failed"
        payload = {"reference": reference, "status": "failed", "reason": "Top-up failed"}
    else:
        TRANSACTIONS[reference] = "success"
        payload = {"reference": reference, "status": "success"}
    await post_callback(callback_url, payload)
    if outcome == "duplicate":
        await post_callback(callback_url, payload)


@app.post("/admin/mode")
def set_mode(req: ModeRequest):
    if req.outcome not in OUTCOMES:
        raise HTTPException(status_code=400, detail=f"outcome must be one of {OUTCOMES}")
    STATE.update({"outcome": req.outcome, "delay_seconds": req.delay_seconds})
    return STATE


@app.post("/topups")
def create_topup(req: TopUpRequest, background: BackgroundTasks):
    TRANSACTIONS[req.reference] = "accepted"
    background.add_task(run_callbacks, req.callback_url, req.reference)
    return {"status": "accepted", "reference": req.reference}


@app.get("/topups/{reference}")
def topup_status(reference: str):
    status = TRANSACTIONS.get(reference)
    if status is None:
        raise HTTPException(status_code=404, detail="transaction not found")
    return {"status": status, "reference": reference}