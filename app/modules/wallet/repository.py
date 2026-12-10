# app/modules/wallet/repository.py
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

import psycopg2.extras

from app.core.database import Database
from app.modules.ledger.dtos import (
    BalanceBucket,
    CreateLedgerEntryDTO,
    EntryType,
)
from app.modules.ledger.repository import LedgerRepository
from app.modules.wallet.dtos import (
    TopUpDTO,
    TopUpStatus,
    WalletDTO,
    WalletTopUpDTO,
)

WALLET_COLUMNS = "wallet_id, user_id, created_at"
TOPUP_COLUMNS = (
    "top_up_id, wallet_id, requester_id, amount, method, "
    "status, created_at, completed_at"
)


class WalletRepository:
    """SQL only for wallets and wallet_top_ups."""

    _instance = None

    def __init__(self):
        self.database = Database.get_instance()
        self.ledger_repository = LedgerRepository.get_instance()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @contextmanager
    def _connection(self):
        conn = self.database.get_conn()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            self.database.release_conn(conn)

    def create_wallet(self, conn, user_id: uuid.UUID) -> WalletDTO:
        """Insert an empty wallet inside the register transaction."""
        query = f"""
            INSERT INTO wallets (user_id)
            VALUES (%s)
            RETURNING {WALLET_COLUMNS}
        """

        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(query, (user_id,))
            row = cur.fetchone()

        return WalletDTO.model_validate(dict(row))

    def get_by_user_id(self, user_id: uuid.UUID) -> WalletDTO | None:
        """Return the wallet belonging to one user, or None."""
        query = f"""
            SELECT {WALLET_COLUMNS}
            FROM wallets
            WHERE user_id = %s
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (user_id,))
            row = cur.fetchone()

        if row is None:
            return None
        return WalletDTO.model_validate(dict(row))

    def top_up(
        self,
        wallet_id: uuid.UUID,
        requester_id: uuid.UUID,
        dto: TopUpDTO,
        reason: str,
        idempotency_key: str,
        request_hash: str,
    ) -> WalletTopUpDTO:
        """Save the top-up and its ledger entry in one transaction.

        The wallet row is locked first. Every money writer for
        this wallet must take the same lock, so a top-up cannot
        interleave with a payment hold or release. The repeat
        check is inside that lock, which also makes two
        concurrent requests with one idempotency key safe.
        """
        query = f"""
            INSERT INTO wallet_top_ups (
                wallet_id,
                requester_id,
                amount,
                method,
                status,
                completed_at,
                idempotency_key,
                request_hash
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {TOPUP_COLUMNS}
        """

        with self._connection() as conn:
            with conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cur:
                cur.execute(
                    "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
                )
                cur.execute(
                    """
                    SELECT wallet_id
                    FROM wallets
                    WHERE wallet_id = %s
                    FOR UPDATE
                    """,
                    (wallet_id,),
                )
                if cur.fetchone() is None:
                    raise LookupError("Wallet not found")

                cur.execute(
                    f"""
                    SELECT {TOPUP_COLUMNS}, request_hash
                    FROM wallet_top_ups
                    WHERE requester_id = %s
                      AND idempotency_key = %s
                    """,
                    (requester_id, idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise ValueError(
                            "Idempotency key reused with "
                            "a different top-up"
                        )
                    existing = dict(existing)
                    existing.pop("request_hash")
                    return WalletTopUpDTO.model_validate(existing)

                cur.execute(
                    query,
                    (
                        wallet_id,
                        requester_id,
                        dto.amount,
                        dto.method.value,
                        TopUpStatus.Completed.value,
                        datetime.now(UTC),
                        idempotency_key,
                        request_hash,
                    ),
                )
                top_up_row = dict(cur.fetchone())

            self.ledger_repository.create_entry(
                conn,
                CreateLedgerEntryDTO(
                    wallet_id=wallet_id,
                    entry_type=EntryType.TopUp,
                    balance_bucket=BalanceBucket.Available,
                    amount=dto.amount,
                    top_up_id=top_up_row["top_up_id"],
                    reason=reason,
                ),
            )

        return WalletTopUpDTO.model_validate(top_up_row)