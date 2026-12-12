# app/modules/wallet/service.py
import hashlib
import json
import uuid

from app.core.errors import AppError
from app.core.logger import logger
from app.modules.user.dtos import UserDTO
from app.modules.wallet.dtos import TopUpDTO, TopUpMethod, WalletDTO, WalletTopUpDTO
from app.modules.wallet.repository import WalletRepository


class WalletNotFoundError(AppError):
    """Raised when a user has no wallet."""

    def __init__(self, user_id: str):
        super().__init__("Wallet not found", status_code=404)
        self.user_id = user_id


class WalletAccessDeniedError(AppError):
    """Raised when a user tries to access another user's wallet."""

    def __init__(self):
        super().__init__(
            "You do not have permission to access this wallet",
            status_code=403,
        )


class WalletConflictError(AppError):
    """Raised when an idempotency key is reused differently."""

    def __init__(self):
        super().__init__(
            "This top-up request already exists",
            status_code=409,
        )


class WalletService:
    """Business rules for wallets. No SQL, no HTTP."""

    _instance = None

    def __init__(self, repository: WalletRepository):
        self.repository = repository

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(WalletRepository.get_instance())
        return cls._instance

    def get_wallet(self, user_id: uuid.UUID) -> WalletDTO:
        """Return one user's wallet, or raise WalletNotFoundError."""
        wallet = self.repository.get_by_user_id(user_id)
        if wallet is None:
            raise WalletNotFoundError(str(user_id))
        return wallet

    def top_up(
        self,
        user_id: uuid.UUID,
        dto: TopUpDTO,
        current_user: UserDTO,
        idempotency_key: str,
    ) -> WalletTopUpDTO:
        """Top up the current user's own wallet (FR-4)."""
        if current_user.user_id != user_id:
            raise WalletAccessDeniedError()

        wallet = self.get_wallet(user_id)

        if dto.method == TopUpMethod.AgentCash:
            reason = "Cash top-up through agent"
        else:
            reason = "Top-up by card"

        request_hash = hashlib.sha256(
            json.dumps(
                {
                    "wallet_id": str(wallet.wallet_id),
                    "amount": str(dto.amount),
                    "method": dto.method.value,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()

        try:
            top_up = self.repository.top_up(
                wallet_id=wallet.wallet_id,
                requester_id=current_user.user_id,
                dto=dto,
                reason=reason,
                idempotency_key=idempotency_key,
                request_hash=request_hash,
            )
        except ValueError:
            raise WalletConflictError() from None

        logger.info(
            "Wallet topped up",
            {
                "walletId": str(wallet.wallet_id),
                "amount": str(dto.amount),
                "method": dto.method.value,
            },
        )

        return top_up