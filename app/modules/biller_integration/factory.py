from __future__ import annotations

import os

from app.modules.biller_integration.aquaco import AquaCoAdapter
from app.modules.biller_integration.base import BillerAdapter, BillerError
from app.modules.biller_integration.electroco import ElectroCoAdapter
from app.modules.biller_integration.topupnet import TopUpNetAdapter


class BillerAdapterFactory:
    def __init__(
        self,
        electroco_url: str | None = None,
        aquaco_url: str | None = None,
        topupnet_url: str | None = None,
        topupnet_callback_url: str | None = None,
    ):
        self._electroco_url = electroco_url or os.environ.get(
            "ELECTROCO_URL", "http://localhost:8001"
        )
        self._aquaco_url = aquaco_url or os.environ.get(
            "AQUACO_URL", "http://localhost:8002"
        )
        self._topupnet_url = topupnet_url or os.environ.get(
            "TOPUPNET_URL", "http://localhost:8003"
        )
        self._topupnet_callback_url = (
            topupnet_callback_url
            or os.environ.get(
                "TOPUPNET_CALLBACK_URL",
                "http://localhost:8000/billers/topupnet/callback",
            )
        )

    def get_adapter(self, biller_name: str) -> BillerAdapter:
        name = biller_name.strip().lower()

        if "electro" in name:
            return ElectroCoAdapter(base_url=self._electroco_url)

        if "aqua" in name:
            return AquaCoAdapter(base_url=self._aquaco_url)

        if "topup" in name or "top-up" in name or "mobile" in name:
            return TopUpNetAdapter(
                base_url=self._topupnet_url,
                callback_url=self._topupnet_callback_url,
            )

        raise BillerError(f"No adapter for biller: {biller_name}")