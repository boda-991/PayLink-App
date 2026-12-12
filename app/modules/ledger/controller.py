# app/modules/ledger/controller.py
import uuid

from fastapi import Depends

from app.core.authmiddleware import get_current_user
from app.modules.ledger.dtos import BalanceDTO, LedgerEntryDTO
from app.modules.ledger.service import LedgerService
from app.modules.user.dtos import UserDTO


class LedgerController:
    """HTTP layer for balance and ledger history."""

    _instance = None

    def __init__(self, service: LedgerService):
        self.service = service

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(LedgerService.get_instance())
        return cls._instance

    def get_balance(
        self,
        user_id: uuid.UUID,
        current_user: UserDTO = Depends(get_current_user),
    ) -> BalanceDTO:
        """GET /wallets/{user_id}/balance — owner or admin."""
        return self.service.get_balance(user_id, current_user)

    def get_history(
        self,
        user_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
        current_user: UserDTO = Depends(get_current_user),
    ) -> list[LedgerEntryDTO]:
        """GET /wallets/{user_id}/history — owner or admin."""
        limit = max(1, min(limit, 100))
        offset = max(0, offset)
        return self.service.get_history(
            user_id,
            current_user,
            limit,
            offset,
        )