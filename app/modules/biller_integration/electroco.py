from __future__ import annotations

import hashlib
import hmac
import json
import os
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

import httpx

from app.modules.biller_integration.base import (
    BILLER_TIMEOUT_SECONDS,
    BillerAdapter,
    BillerError,
    InquiryResult,
    PaymentOutcome,
    PaymentResult,
)


class ElectroCoAdapter(BillerAdapter):

    def __init__(
        self,
        base_url: str = "http://localhost:8001",
        client: httpx.Client | None = None,
        signing_secret: str | None = None,
    ):
        self.base_url = base_url
        self._signing_secret = signing_secret or os.environ.get(
            "ELECTROCO_SIGNING_SECRET", "dev-electroco-secret"
        )
        self._client = client or httpx.Client(
            base_url=base_url,
            timeout=BILLER_TIMEOUT_SECONDS,
        )

    def _signature(self, method: str, path: str, body: bytes) -> str:
        payload = f"{method} {path}\n".encode() + body
        return hmac.new(
            self._signing_secret.encode(),
            payload,
            hashlib.sha256,
        ).hexdigest()

    def inquiry(self, account: str) -> InquiryResult:
        path = f"/v2/inquiry/{account}"
        try:
            response = self._client.get(
                path,
                headers={
                    "X-ElectroCo-Signature": self._signature(
                        "GET", path, b""
                    )
                },
            )
        except httpx.ConnectError as exc:
            raise BillerError(f"Cannot reach ElectroCo: {exc}") from exc

        if response.status_code == 404:
            raise BillerError("Meter not found")

        if response.status_code != 200:
            raise BillerError(
                f"ElectroCo inquiry failed: HTTP {response.status_code}"
            )

        try:
            piasters = Decimal(
                str(response.json()["amountDuePiasters"])
            )
            amount_due = (piasters / 100).quantize(Decimal("0.01"))
        except (KeyError, InvalidOperation, ValueError) as exc:
            raise BillerError(
                "ElectroCo returned an invalid inquiry"
            ) from exc
        return InquiryResult(amount_due=amount_due)

    def pay(
        self,
        account: str,
        amount: Decimal,
        reference: str,
    ) -> PaymentResult:
        amount_piasters = int(
            (amount * 100).to_integral_value(rounding=ROUND_HALF_UP)
        )
        body = json.dumps(
            {
                "meterNo": account,
                "amountPiasters": amount_piasters,
                "txnRef": reference,
            },
            separators=(",", ":"),
            sort_keys=True,
        ).encode()
        try:
            response = self._client.post(
                "/v2/payments",
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-ElectroCo-Signature": self._signature(
                        "POST", "/v2/payments", body
                    ),
                },
            )
        except httpx.ConnectError:
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=reference,
                reason="Could not reach ElectroCo",
            )
        except httpx.TimeoutException:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="ElectroCo did not answer in 10 seconds",
            )

        if response.status_code in (401, 403):
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=reference,
                reason="ElectroCo rejected the request signature",
            )

        if response.status_code >= 500:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=f"ElectroCo error: HTTP {response.status_code}",
            )

        try:
            response_body = response.json()
            result = response_body["result"]
        except (KeyError, ValueError):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="ElectroCo returned an invalid response",
            )

        if result == "PAID":
            return PaymentResult(
                outcome=PaymentOutcome.PAID,
                reference=response_body.get("txnRef", reference),
            )

        if result == "REFUSED":
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=response_body.get("txnRef", reference),
                reason=response_body.get("reasonCode", "refused"),
            )

        return PaymentResult(
            outcome=PaymentOutcome.TIMEOUT,
            reference=reference,
            reason=f"Unknown ElectroCo result: {result}",
        )

    def transaction_status(self, reference: str) -> PaymentResult:
        path = f"/v2/payments/{reference}"
        try:
            response = self._client.get(
                path,
                headers={
                    "X-ElectroCo-Signature": self._signature(
                        "GET", path, b""
                    )
                },
            )
        except (httpx.ConnectError, httpx.TimeoutException):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="Could not reach ElectroCo",
            )

        if response.status_code == 404:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="ElectroCo has no record of this transaction",
            )

        if response.status_code != 200:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=f"ElectroCo error: HTTP {response.status_code}",
            )

        try:
            result = response.json()["result"]
        except (KeyError, ValueError):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="ElectroCo returned an invalid response",
            )

        if result == "PAID":
            return PaymentResult(
                outcome=PaymentOutcome.PAID,
                reference=reference,
            )

        if result == "REFUSED":
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=reference,
                reason="REFUSED",
            )

        return PaymentResult(
            outcome=PaymentOutcome.TIMEOUT,
            reference=reference,
            reason=f"Unknown ElectroCo result: {result}",
        )