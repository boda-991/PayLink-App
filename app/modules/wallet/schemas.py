# app/modules/wallet/schemas.py
from pydantic import ConfigDict

from app.modules.wallet.dtos import TopUpDTO, WalletTopUpDTO


class TopUpRequest(TopUpDTO):
    """POST /wallets/{user_id}/topup request body (FR-4)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "amount": "500.00",
                "method": "card",
            }
        }
    )


class TopUpResponse(WalletTopUpDTO):
    """A completed top-up record (FR-4)."""