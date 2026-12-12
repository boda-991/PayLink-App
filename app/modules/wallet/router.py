# app/modules/wallet/router.py
from fastapi import APIRouter

from app.modules.wallet.controller import WalletController
from app.modules.wallet.schemas import TopUpResponse


class WalletRouter:
    """Routes for the wallet module. URLs only — no logic here."""

    _instance = None

    def __init__(self):
        self.router = APIRouter(prefix="/wallets", tags=["Wallets"])
        self.controller = WalletController.get_instance()
        self._register_routes()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _register_routes(self):
        self.router.add_api_route(
            "/{user_id}/topup",
            self.controller.top_up,
            methods=["POST"],
            response_model=TopUpResponse,
            status_code=201,
        )

    def get_router(self):
        return self.router