# app/modules/ledger/schemas.py
from app.modules.ledger.dtos import BalanceDTO, LedgerEntryDTO


class BalanceResponse(BalanceDTO):
    """Available and held balances computed from the ledger."""


class LedgerEntryResponse(LedgerEntryDTO):
    """One ledger movement in the wallet history."""