# app/router.py
from fastapi import APIRouter

from app.modules.biller_catalog.router import BillerCatalogRouter
from app.modules.biller_integration.router import BillerIntegrationRouter
from app.modules.fees.admin import router as fee_admin_router
from app.modules.ledger.router import LedgerRouter
from app.modules.payments.controller import PaymentController
from app.modules.payments.router import PaymentRouter
from app.modules.user.router import UserRouter
from app.modules.wallet.router import WalletRouter


class AppRouter:
    """Collects every module router into one router for the whole app.

    main.py includes only this router. When a new module is ready,
    add one line in _register_routers — nothing else changes.
    """

    _instance = None

    def __init__(self):
        self.router = APIRouter()

        self._register_routers()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()

        return cls._instance

    def _register_routers(self):
        self.router.include_router(fee_admin_router)
        payments = PaymentController.get_instance()
        self.router.add_api_route("/payment-inquiries", payments.inquire, methods=["POST"], tags=["Payments"])
        self.router.add_api_route(
            "/payment-authorizations", payments.authorize_agent_payment, methods=["POST"], tags=["Payments"]
        )
        self.router.include_router(UserRouter.get_instance().get_router())
        self.router.include_router(WalletRouter.get_instance().get_router())
        self.router.include_router(LedgerRouter.get_instance().get_router())
        self.router.include_router(
            BillerCatalogRouter.get_instance().get_router()
        )
        self.router.include_router(
            PaymentRouter.get_instance().get_router()
        )
        self.router.include_router(
            BillerIntegrationRouter.get_instance().get_router()
        )

    def get_router(self):
        return self.router