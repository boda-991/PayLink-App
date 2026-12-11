from __future__ import annotations

from collections.abc import Callable

from app.modules.biller_integration.base import PaymentOutcome


class TopUpNetCallbackHandler:
    def __init__(
        self,
        settle: Callable[[str, PaymentOutcome, str | None], None] | None = None,
    ):
        self._settle = settle
        self._seen: set[str] = set()

    def handle(self, payload: dict) -> str:
        reference = payload.get("reference")
        status = payload.get("status")

        if not reference or status not in ("success", "failed"):
            return "ignored"

        if reference in self._seen:
            return "duplicate"

        self._seen.add(reference)

        outcome = (
            PaymentOutcome.PAID
            if status == "success"
            else PaymentOutcome.REFUSED
        )
        reason = payload.get("reason")

        if self._settle is not None:
            self._settle(reference, outcome, reason)

        return "settled"