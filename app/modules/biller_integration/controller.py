# app/modules/biller_integration/controller.py
from app.modules.biller_integration.topupnet_callback import (
    TopUpNetCallbackHandler,
)
from app.modules.payments.service import PaymentService


class BillerCallbackController:
    """HTTP layer for biller callbacks: payload in, status out."""

    _instance = None

    def __init__(self, payment_service: PaymentService):
        self.handler = TopUpNetCallbackHandler(
            settle=payment_service.settle_biller_callback
        )

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(PaymentService.get_instance())
        return cls._instance

    def topupnet_callback(self, payload: dict) -> dict:
        """POST /billers/topupnet/callback — settle a top-up."""
        return {"status": self.handler.handle(payload)}