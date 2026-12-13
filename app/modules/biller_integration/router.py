# app/modules/biller_integration/router.py
from fastapi import APIRouter

from app.modules.biller_integration.controller import (
    BillerCallbackController,
)


class BillerIntegrationRouter:
    """Routes for biller callbacks. URLs only — no logic here."""

    _instance = None

    def __init__(self):
        self.router = APIRouter(
            prefix="/billers",
            tags=["Billers"],
        )
        self.controller = BillerCallbackController.get_instance()
        self._register_routes()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _register_routes(self):
        self.router.add_api_route(
            "/topupnet/callback",
            self.controller.topupnet_callback,
            methods=["POST"],
        )

    def get_router(self):
        return self.router