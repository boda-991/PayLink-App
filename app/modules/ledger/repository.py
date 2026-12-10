# app/modules/ledger/repository.py
import uuid
from contextlib import contextmanager
from decimal import Decimal

import psycopg2.extras

from app.core.database import Database
from app.modules.ledger.dtos import (
    BalanceBucket,
    BalanceDTO,
    CreateLedgerEntryDTO,
    LedgerEntryDTO,
)

LEDGER_COLUMNS = (
    "entry_id, wallet_id, entry_type, balance_bucket, amount, "
    "payment_id, top_up_id, refund_id, commission_id, reason, created_at"
)


class LedgerRepository:
    """SQL only for ledger_entries. No business rules, no HTTP."""

    _instance = None

    def __init__(self):
        self.database = Database.get_instance()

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

    def create_entry(self, conn, dto: CreateLedgerEntryDTO) -> LedgerEntryDTO:
        """Insert an entry inside the caller's transaction.

        The caller owns commit/rollback, so a top-up row and its
        ledger entry are saved together or not at all.
        """
        query = f"""
            INSERT INTO ledger_entries (
                wallet_id,
                entry_type,
                balance_bucket,
                amount,
                payment_id,
                top_up_id,
                refund_id,
                commission_id,
                reason
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING {LEDGER_COLUMNS}
        """

        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                query,
                (
                    dto.wallet_id,
                    dto.entry_type.value,
                    dto.balance_bucket.value,
                    dto.amount,
                    dto.payment_id,
                    dto.top_up_id,
                    dto.refund_id,
                    dto.commission_id,
                    dto.reason,
                ),
            )
            row = cur.fetchone()

        return LedgerEntryDTO.model_validate(dict(row))

    def get_balance(self, wallet_id: uuid.UUID) -> BalanceDTO:
        """Compute available and held balances from ledger entries."""
        query = """
            SELECT balance_bucket, COALESCE(SUM(amount), 0) AS total
            FROM ledger_entries
            WHERE wallet_id = %s
            GROUP BY balance_bucket
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            # One snapshot for the whole read: no dirty read and
            # no unrepeatable read inside this transaction.
            cur.execute(
                "SET TRANSACTION ISOLATION LEVEL "
                "REPEATABLE READ READ ONLY"
            )
            cur.execute(query, (wallet_id,))
            rows = cur.fetchall()

        balance = BalanceDTO(wallet_id=wallet_id)
        for row in rows:
            if row["balance_bucket"] == BalanceBucket.Available.value:
                balance.available = Decimal(row["total"])
            elif row["balance_bucket"] == BalanceBucket.Held.value:
                balance.held = Decimal(row["total"])

        return balance

    def list_entries(
        self,
        wallet_id: uuid.UUID,
        limit: int = 100,
        offset: int = 0,
    ) -> list[LedgerEntryDTO]:
        """Return one page of ledger history, newest first."""
        query = f"""
            SELECT {LEDGER_COLUMNS}
            FROM ledger_entries
            WHERE wallet_id = %s
            ORDER BY created_at DESC, entry_id DESC
            LIMIT %s OFFSET %s
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(
                "SET TRANSACTION ISOLATION LEVEL "
                "REPEATABLE READ READ ONLY"
            )
            cur.execute(query, (wallet_id, limit, offset))
            rows = cur.fetchall()

        return [LedgerEntryDTO.model_validate(dict(row)) for row in rows]