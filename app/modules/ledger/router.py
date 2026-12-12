# app/modules/ledger/router.py
from fastapi import APIRouter

from app.modules.ledger.controller import LedgerController
from app.modules.ledger.schemas import BalanceResponse, LedgerEntryResponse


class LedgerRouter:
    """Balance and history routes under /wallets/{user_id}."""

    _instance = None

    def __init__(self):
        self.router = APIRouter(prefix="/wallets", tags=["Ledger"])
        self.controller = LedgerController.get_instance()
        self._register_routes()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _register_routes(self):
        self.router.add_api_route(
            "/{user_id}/balance",
            self.controller.get_balance,
            methods=["GET"],
            response_model=BalanceResponse,
        )
        self.router.add_api_route(
            "/{user_id}/history",
            self.controller.get_history,
            methods=["GET"],
            response_model=list[LedgerEntryResponse],
        )

    def get_router(self):
        return self.router