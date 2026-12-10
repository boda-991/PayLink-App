# app/modules/wallet/controller.py
import uuid

from fastapi import Depends, Header

from app.core.authmiddleware import get_current_user
from app.modules.user.dtos import UserDTO
from app.modules.wallet.dtos import WalletTopUpDTO
from app.modules.wallet.schemas import TopUpRequest
from app.modules.wallet.service import WalletService


class WalletController:
    """HTTP layer for wallets: schema in, DTO out."""

    _instance = None

    def __init__(self, service: WalletService):
        self.service = service

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(WalletService.get_instance())
        return cls._instance

    def top_up(
        self,
        user_id: uuid.UUID,
        dto: TopUpRequest,
        current_user: UserDTO = Depends(get_current_user),
        idempotency_key: str = Header(..., alias="Idempotency-Key"),
    ) -> WalletTopUpDTO:
        """POST /wallets/{user_id}/topup — owner only (FR-4).

        Idempotency-Key is required and handled by
        IdempotencyMiddleware, so sending the same request twice
        does not top up twice.
        """
        return self.service.top_up(user_id, dto, current_user)