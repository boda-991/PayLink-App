# app/modules/payments/repository.py
import uuid
from contextlib import contextmanager
from decimal import Decimal

import psycopg2.extras

from app.core.database import Database
from app.modules.ledger.dtos import (
    BalanceBucket,
    CreateLedgerEntryDTO,
    EntryType,
)
from app.modules.ledger.repository import LedgerRepository
from app.modules.payments.dtos import (
    CreatePaymentDTO,
    PaymentDTO,
    PaymentStatus,
)

PAYMENT_COLUMNS = (
    "payment_id, payment_reference, customer_id, wallet_id, "
    "service_id, input_values, amount, fee, status, "
    "biller_reference, created_at, completed_at"
)


class PaymentRepository:
    """SQL only for payments and their ledger movements."""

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

    def _fetch_payment(self, conn, payment_id, for_update=False):
        query = f"""
            SELECT {PAYMENT_COLUMNS}
            FROM payments
            WHERE payment_id = %s
        """
        if for_update:
            query += " FOR UPDATE"

        with conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (payment_id,))
            row = cur.fetchone()

        if row is None:
            return None
        return PaymentDTO.model_validate(dict(row))

    def _update_status(
        self,
        conn,
        payment_id,
        status,
        biller_reference=None,
        completed=False,
    ):
        query = f"""
            UPDATE payments
            SET status = %s,
                biller_reference = COALESCE(%s, biller_reference),
                completed_at = CASE
                    WHEN %s THEN now()
                    ELSE completed_at
                END
            WHERE payment_id = %s
            RETURNING {PAYMENT_COLUMNS}
        """

        with conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(
                query,
                (
                    status.value,
                    biller_reference,
                    completed,
                    payment_id,
                ),
            )
            row = cur.fetchone()

        return PaymentDTO.model_validate(dict(row))

    def _add_entry(
        self,
        conn,
        payment,
        entry_type,
        bucket,
        amount,
        reason,
    ):
        if amount == 0:
            return

        self.ledger_repository.create_entry(
            conn,
            CreateLedgerEntryDTO(
                wallet_id=payment.wallet_id,
                entry_type=entry_type,
                balance_bucket=bucket,
                amount=amount,
                payment_id=payment.payment_id,
                reason=reason,
            ),
        )

    def create_and_hold(
        self,
        customer_id: uuid.UUID,
        wallet_id: uuid.UUID,
        dto: CreatePaymentDTO,
        fee: Decimal,
        payment_reference: str,
        customer_reference: str,
        idempotency_key: str,
        request_hash: str,
    ) -> PaymentDTO | None:
        """Create a payment and hold its total in one transaction.

        Returns None when the available balance is not enough.
        The wallet row lock prevents two payments from spending
        the same available money at the same time.
        """
        total = dto.amount + fee

        with self._connection() as conn:
            with conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cur:
                cur.execute(
                    """
                    SELECT wallet_id
                    FROM wallets
                    WHERE wallet_id = %s AND user_id = %s
                    FOR UPDATE
                    """,
                    (wallet_id, customer_id),
                )
                if cur.fetchone() is None:
                    return None

                cur.execute(
                    """
                    SELECT COALESCE(SUM(amount), 0) AS available
                    FROM ledger_entries
                    WHERE wallet_id = %s
                      AND balance_bucket = 'available'
                    """,
                    (wallet_id,),
                )
                available = Decimal(cur.fetchone()["available"])
                if available < total:
                    return None

                cur.execute(
                    f"""
                    INSERT INTO payments (
                        payment_reference,
                        customer_id,
                        wallet_id,
                        service_id,
                        customer_reference,
                        input_values,
                        amount,
                        fee,
                        status,
                        idempotency_key,
                        request_hash
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s
                    )
                    RETURNING {PAYMENT_COLUMNS}
                    """,
                    (
                        payment_reference,
                        customer_id,
                        wallet_id,
                        dto.service_id,
                        customer_reference,
                        psycopg2.extras.Json(dto.input_values),
                        dto.amount,
                        fee,
                        PaymentStatus.FundsHeld.value,
                        idempotency_key,
                        request_hash,
                    ),
                )
                payment = PaymentDTO.model_validate(
                    dict(cur.fetchone())
                )

            self._add_entry(
                conn,
                payment,
                EntryType.Hold,
                BalanceBucket.Available,
                -total,
                "Payment funds held",
            )
            self._add_entry(
                conn,
                payment,
                EntryType.Hold,
                BalanceBucket.Held,
                total,
                "Payment funds held",
            )

        return payment

    def get_payment(self, payment_id: uuid.UUID):
        with self._connection() as conn:
            return self._fetch_payment(conn, payment_id)

    def list_payments(
        self,
        customer_id: uuid.UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[PaymentDTO]:
        query = f"""
            SELECT {PAYMENT_COLUMNS}
            FROM payments
        """
        params = []

        if customer_id is not None:
            query += " WHERE customer_id = %s"
            params.append(customer_id)

        query += """
            ORDER BY created_at DESC, payment_id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, params)
            rows = cur.fetchall()

        return [
            PaymentDTO.model_validate(dict(row)) for row in rows
        ]

    def mark_sent_to_biller(self, payment_id: uuid.UUID):
        with self._connection() as conn:
            payment = self._fetch_payment(
                conn, payment_id, for_update=True
            )
            if payment is None:
                return None
            if payment.status != PaymentStatus.FundsHeld:
                return payment

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.SentToBiller,
            )

    def complete_payment(
        self,
        payment_id: uuid.UUID,
        biller_reference: str,
    ):
        """Charge the held amount and fee exactly once."""
        with self._connection() as conn:
            payment = self._fetch_payment(
                conn, payment_id, for_update=True
            )
            if payment is None:
                return None
            if payment.status == PaymentStatus.Completed:
                return payment
            if payment.status not in (
                PaymentStatus.FundsHeld,
                PaymentStatus.SentToBiller,
                PaymentStatus.Unknown,
            ):
                return payment

            self._add_entry(
                conn,
                payment,
                EntryType.Charge,
                BalanceBucket.Held,
                -payment.amount,
                "Biller payment completed",
            )
            self._add_entry(
                conn,
                payment,
                EntryType.Fee,
                BalanceBucket.Held,
                -payment.fee,
                "Payment fee",
            )

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.Completed,
                biller_reference=biller_reference,
                completed=True,
            )

    def fail_payment(self, payment_id: uuid.UUID):
        """Release the held total back to available exactly once."""
        with self._connection() as conn:
            payment = self._fetch_payment(
                conn, payment_id, for_update=True
            )
            if payment is None:
                return None
            if payment.status == PaymentStatus.Failed:
                return payment
            if payment.status not in (
                PaymentStatus.FundsHeld,
                PaymentStatus.SentToBiller,
            ):
                return payment

            total = payment.amount + payment.fee
            self._add_entry(
                conn,
                payment,
                EntryType.Release,
                BalanceBucket.Held,
                -total,
                "Payment failed; hold released",
            )
            self._add_entry(
                conn,
                payment,
                EntryType.Release,
                BalanceBucket.Available,
                total,
                "Payment failed; hold released",
            )

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.Failed,
            )

    def mark_unknown(self, payment_id: uuid.UUID):
        """Keep the money held when the biller does not answer."""
        with self._connection() as conn:
            payment = self._fetch_payment(
                conn, payment_id, for_update=True
            )
            if payment is None:
                return None
            if payment.status not in (
                PaymentStatus.FundsHeld,
                PaymentStatus.SentToBiller,
            ):
                return payment

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.Unknown,
            )