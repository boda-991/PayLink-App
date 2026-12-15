from __future__ import annotations

import xml.etree.ElementTree as ET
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


def _build_xml(root_tag: str, fields: dict[str, str]) -> bytes:
    root = ET.Element(root_tag)
    for name, value in fields.items():
        ET.SubElement(root, name).text = value
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _parse_xml(body: bytes) -> ET.Element:
    try:
        return ET.fromstring(body)
    except ET.ParseError as exc:
        raise BillerError("AquaCo returned invalid XML") from exc


class AquaCoAdapter(BillerAdapter):

    def __init__(
        self,
        base_url: str = "http://localhost:8002",
        client: httpx.Client | None = None,
    ):
        self.base_url = base_url
        self._client = client or httpx.Client(
            base_url=base_url,
            timeout=BILLER_TIMEOUT_SECONDS,
        )

    def _post_xml(self, path: str, root_tag: str, fields: dict[str, str]) -> ET.Element:
        try:
            response = self._client.post(
                path,
                content=_build_xml(root_tag, fields),
                headers={"Content-Type": "text/xml"},
            )
        except httpx.ConnectError as exc:
            raise BillerError(f"Cannot reach AquaCo: {exc}") from exc
        except httpx.TimeoutException as exc:
            raise BillerError("AquaCo did not answer in 10 seconds") from exc

        if response.status_code >= 500:
            raise BillerError(f"AquaCo error: HTTP {response.status_code}")

        return _parse_xml(response.content)

    def inquiry(self, account: str) -> InquiryResult:
        root = self._post_xml(
            "/soap/inquiry",
            "InquiryRequest",
            {"AccountNo": account},
        )
        code = root.findtext("ResultCode")
        message = root.findtext("ResultMessage") or ""

        if code == "0":
            try:
                amount_due = Decimal(str(root.findtext("BillAmount")))
            except (TypeError, InvalidOperation) as exc:
                raise BillerError("AquaCo returned an invalid BillAmount") from exc
            return InquiryResult(amount_due=amount_due)

        if code == "E101":
            raise BillerError("Account not found")

        raise BillerError(f"AquaCo inquiry failed: {code} {message}".strip())

    def pay(
        self,
        account: str,
        amount: Decimal,
        reference: str,
    ) -> PaymentResult:
        try:
            root = self._post_xml(
                "/soap/payment",
                "PaymentRequest",
                {
                    "AccountNo": account,
                    "TxnRef": reference,
                    "PayAmount": str(amount),
                },
            )
        except httpx.TimeoutException:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="AquaCo did not answer in 10 seconds",
            )
        except BillerError as exc:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=str(exc),
            )

        code = root.findtext("ResultCode")
        message = (root.findtext("ResultMessage") or "").strip()
        txn_ref = root.findtext("TxnRef") or reference

        if code == "0":
            return PaymentResult(
                outcome=PaymentOutcome.PAID,
                reference=txn_ref,
            )

        return PaymentResult(
            outcome=PaymentOutcome.REFUSED,
            reference=txn_ref,
            reason=f"{code}: {message}" if message else code,
        )

    def transaction_status(self, reference: str) -> PaymentResult:
        try:
            root = self._post_xml(
                "/soap/payment-status",
                "PaymentStatusRequest",
                {"TxnRef": reference},
            )
        except BillerError as exc:
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason=str(exc),
            )

        code = root.findtext("ResultCode")
        message = (root.findtext("ResultMessage") or "").strip()

        if code == "0":
            return PaymentResult(
                outcome=PaymentOutcome.PAID,
                reference=reference,
            )

        if code == "E404":
            return PaymentResult(
                outcome=PaymentOutcome.TIMEOUT,
                reference=reference,
                reason="AquaCo has no record of this transaction",
            )

        return PaymentResult(
            outcome=PaymentOutcome.REFUSED,
            reference=reference,
            reason=f"{code}: {message}" if message else code,
        )