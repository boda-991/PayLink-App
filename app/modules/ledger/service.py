# app/modules/ledger/service.py
import uuid

from app.modules.ledger.dtos import BalanceDTO, LedgerEntryDTO
from app.modules.ledger.repository import LedgerRepository
from app.modules.user.dtos import Role, UserDTO
from app.modules.wallet.repository import WalletRepository
from app.modules.wallet.service import WalletAccessDeniedError, WalletNotFoundError


class LedgerService:
    """Business rules for reading balances and ledger history."""

    _instance = None

    def __init__(
        self,
        repository: LedgerRepository,
        wallet_repository: WalletRepository,
    ):
        self.repository = repository
        self.wallet_repository = wallet_repository

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(
                LedgerRepository.get_instance(),
                WalletRepository.get_instance(),
            )
        return cls._instance

    def _wallet_for_reader(self, user_id: uuid.UUID, current_user: UserDTO):
        """Return the wallet if the reader is its owner or an admin."""
        if current_user.user_id != user_id and current_user.role != Role.Admin:
            raise WalletAccessDeniedError()

        wallet = self.wallet_repository.get_by_user_id(user_id)
        if wallet is None:
            raise WalletNotFoundError(str(user_id))
        return wallet

    def get_balance(
        self,
        user_id: uuid.UUID,
        current_user: UserDTO,
    ) -> BalanceDTO:
        """Return available and held balances (FR-3/FR-5)."""
        wallet = self._wallet_for_reader(user_id, current_user)
        return self.repository.get_balance(wallet.wallet_id)

    def get_history(
        self,
        user_id: uuid.UUID,
        current_user: UserDTO,
        limit: int = 100,
        offset: int = 0,
    ) -> list[LedgerEntryDTO]:
        """Return one page of ledger history, newest first (FR-3)."""
        wallet = self._wallet_for_reader(user_id, current_user)
        return self.repository.list_entries(wallet.wallet_id, limit, offset)