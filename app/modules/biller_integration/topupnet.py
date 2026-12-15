from __future__ import annotations

from decimal import Decimal

import httpx

from app.modules.biller_integration.base import (
    BILLER_TIMEOUT_SECONDS,
    BillerAdapter,
    BillerError,
    InquiryResult,
    PaymentOutcome,
    PaymentResult,
)


class TopUpNetAdapter(BillerAdapter):
    def __init__(
        self,
        base_url: str = "http://localhost:8003",
        callback_url: str = "http://localhost:8000/billers/topupnet/callback",
        client: httpx.Client | None = None,
    ):
        self.base_url = base_url
        self.callback_url = callback_url
        self._client = client or httpx.Client(
            base_url=base_url,
            timeout=BILLER_TIMEOUT_SECONDS,
        )

    def inquiry(self, account: str) -> InquiryResult:
        raise BillerError("TopUpNet does not support inquiry")

    def pay(
        self,
        account: str,
        amount: Decimal,
        reference: str,
    ) -> PaymentResult:
        try:
            response = self._client.post(
                "/topups",
                json={
                    "phone_number": account,
                    "amount": str(amount),
                    "reference": reference,
                    "callback_url": self.callback_url,
                },
            )
        except httpx.ConnectError:
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=reference,
                reason="Could not reach TopUpNet",
            )
        except httpx.TimeoutException:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="TopUpNet did not answer in 10 seconds",
            )

        if response.status_code >= 500:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=f"TopUpNet error: HTTP {response.status_code}",
            )

        try:
            body = response.json()
            status = body["status"]
        except (KeyError, ValueError):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="TopUpNet returned an invalid response",
            )

        if status == "accepted":
            return PaymentResult(
                outcome=PaymentOutcome.ACCEPTED,
                reference=body.get("reference", reference),
            )

        return PaymentResult(
            outcome=PaymentOutcome.TIMEOUT,
            reference=reference,
            reason=f"Unknown TopUpNet status: {status}",
        )

    def transaction_status(self, reference: str) -> PaymentResult:
        try:
            response = self._client.get(f"/topups/{reference}")
        except (httpx.ConnectError, httpx.TimeoutException):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="Could not reach TopUpNet",
            )

        if response.status_code == 404:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="TopUpNet has no record of this transaction",
            )

        if response.status_code != 200:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=f"TopUpNet error: HTTP {response.status_code}",
            )

        try:
            status = response.json()["status"]
        except (KeyError, ValueError):
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="TopUpNet returned an invalid response",
            )

        if status == "success":
            return PaymentResult(
                outcome=PaymentOutcome.PAID,
                reference=reference,
            )

        if status == "failed":
            return PaymentResult(
                outcome=PaymentOutcome.REFUSED,
                reference=reference,
                reason="Top-up failed",
            )

        return PaymentResult(
            outcome=PaymentOutcome.TIMEOUT,
            reference=reference,
            reason=f"TopUpNet transaction still pending: {status}",
        )