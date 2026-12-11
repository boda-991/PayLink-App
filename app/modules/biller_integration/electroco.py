from __future__ import annotations

from decimal import Decimal, InvalidOperation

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
    ):
        self.base_url = base_url
        self._client = client or httpx.Client(
            base_url=base_url,
            timeout=BILLER_TIMEOUT_SECONDS,
        )

    def inquiry(self, account: str) -> InquiryResult:
        try:
            response = self._client.get(f"/inquiry/{account}")
        except httpx.ConnectError as exc:
            raise BillerError(f"Cannot reach ElectroCo: {exc}") from exc

        if response.status_code == 404:
            raise BillerError("Meter not found")

        if response.status_code != 200:
            raise BillerError(
                f"ElectroCo inquiry failed: HTTP {response.status_code}"
            )

        try:
            amount_due = Decimal(str(response.json()["amount_due"]))
        except (KeyError, InvalidOperation, ValueError) as exc:
            raise BillerError("ElectroCo returned an invalid inquiry") from exc

        return InquiryResult(amount_due=amount_due)

    def pay(
        self,
        account: str,
        amount: Decimal,
        reference: str,
    ) -> PaymentResult:
        try:
            response = self._client.post(
                "/payments",
                json={
                    "meter_number": account,
                    "amount": str(amount),
                    "reference": reference,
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

        if response.status_code >= 500:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=f"ElectroCo error: HTTP {response.status_code}",
            )

        try:
            body = response.json()
            status = body["status"]
        except (KeyError, ValueError):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="ElectroCo returned an invalid response",
            )

        if status == "paid":
            return PaymentResult(
                outcome=PaymentOutcome.PAID,
                reference=body.get("reference", reference),
            )

        if status == "refused":
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=body.get("reference", reference),
                reason=body.get("error_code", "refused"),
            )

        return PaymentResult(
            outcome=PaymentOutcome.TIMEOUT,
            reference=reference,
            reason=f"Unknown ElectroCo status: {status}",
        )