# app/modules/payments/router.py
from fastapi import APIRouter

from app.modules.payments.controller import PaymentController
from app.modules.payments.schemas import PaymentResponse


class PaymentRouter:
    """Routes for payments. URLs only — no logic here."""

    _instance = None

    def __init__(self):
        self.router = APIRouter(
            prefix="/payments",
            tags=["Payments"],
        )
        self.controller = PaymentController.get_instance()
        self._register_routes()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _register_routes(self):
        self.router.add_api_route(
            "",
            self.controller.create_payment,
            methods=["POST"],
            response_model=PaymentResponse,
            status_code=201,
        )

        self.router.add_api_route(
            "",
            self.controller.list_payments,
            methods=["GET"],
            response_model=list[PaymentResponse],
        )

        self.router.add_api_route(
            "/{payment_id}",
            self.controller.get_payment,
            methods=["GET"],
            response_model=PaymentResponse,
        )

    def get_router(self):
        return self.router