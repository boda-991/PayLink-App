# app/modules/payments/repository.py
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from decimal import Decimal

import psycopg2.extras

from app.core.database import Database
from app.modules.fees.commission import credit_completed_payment
from app.modules.fees.policy_store import read_policy
from app.modules.ledger.dtos import (
    BalanceBucket,
    CreateLedgerEntryDTO,
    EntryType,
)
from app.modules.ledger.repository import LedgerRepository
from app.modules.payments.agent_authorization import matching_approval
from app.modules.payments.dtos import (
    CreatePaymentDTO,
    PaymentDTO,
    PaymentStatus,
)
from app.modules.payments.states import can_transition, ensure_transition

PAYMENT_COLUMNS = (
    "payment_id, payment_reference, customer_id, wallet_id, "
    "service_id, input_values, amount, fee, status, "
    "biller_reference, created_at, completed_at, agent_id, commission_rate, failure_reason"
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

    def fee_policy(self):
        with self._connection() as conn:
            return read_policy(conn)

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

    def _lock_wallet_and_payment(self, conn, payment_id):
        """Lock in the global order: wallet first, payment second.

        create_and_hold locks the wallet first too. Using one
        lock order everywhere prevents deadlocks between a new
        hold and a complete/fail transition on the same wallet.
        """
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
                WHERE wallet_id = (
                    SELECT wallet_id
                    FROM payments
                    WHERE payment_id = %s
                )
                FOR UPDATE
                """,
                (payment_id,),
            )
            if cur.fetchone() is None:
                return None

        return self._fetch_payment(conn, payment_id, for_update=True)

    def _update_status(
        self,
        conn,
        payment_id,
        status,
        biller_reference=None,
        completed=False,
        failure_reason=None,
    ):
        query = f"""
            UPDATE payments
            SET status = %s,
                biller_reference = COALESCE(%s, biller_reference),
                failure_reason = COALESCE(%s, failure_reason),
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
                    failure_reason,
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
        refund_id=None,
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
                refund_id=refund_id,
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
        agent_id: uuid.UUID | None = None,
        commission_rate: Decimal | None = None,
    ) -> tuple[PaymentDTO | None, bool]:
        """Create a payment and hold its total in one transaction.

        Returns (payment, True) for a new hold,
        (existing_payment, False) for an idempotent repeat, and
        (None, False) when the available balance is not enough.

        Lock order: wallet, then user/service/biller FOR SHARE.
        The wallet lock prevents two payments from spending the
        same available money. The FOR SHARE locks stop the user
        being blocked or the service being disabled/changed
        between the final check and the hold.
        """
        total = dto.amount + fee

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
                    WHERE wallet_id = %s AND user_id = %s
                    FOR UPDATE
                    """,
                    (wallet_id, customer_id),
                )
                if cur.fetchone() is None:
                    return None, False

                # A concurrent repeat waits on the wallet lock,
                # then finds the first payment here and returns
                # it instead of holding the money again.
                cur.execute(
                    f"""
                    SELECT {PAYMENT_COLUMNS}, request_hash
                    FROM payments
                    WHERE customer_id = %s
                      AND idempotency_key = %s
                    """,
                    (customer_id, idempotency_key),
                )
                existing = cur.fetchone()
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise ValueError(
                            "Idempotency key reused with "
                            "a different payment"
                        )
                    existing = dict(existing)
                    existing.pop("request_hash")
                    return (
                        PaymentDTO.model_validate(existing),
                        False,
                    )

                cur.execute(
                    """
                    SELECT role, is_blocked, blocked_until
                    FROM users
                    WHERE user_id = %s
                    FOR SHARE
                    """,
                    (customer_id,),
                )
                user = cur.fetchone()
                if user is None:
                    raise ValueError("Customer not found")
                if user["is_blocked"] and (
                    user["blocked_until"] is None
                    or user["blocked_until"] > datetime.now(UTC)
                ):
                    raise ValueError("Customer account is blocked")

                if agent_id is not None:
                    if user["role"] != "Customer":
                        raise ValueError("Agent payments require a customer wallet")
                    cur.execute(
                        """
                        SELECT 1 FROM users u JOIN wallets w ON w.user_id = u.user_id
                        WHERE u.user_id = %s AND u.role = 'Agent' AND NOT u.is_blocked
                        FOR SHARE OF u
                        """,
                        (agent_id,),
                    )
                    if cur.fetchone() is None:
                        raise ValueError("Agent must have an active agent account and wallet")
                    approval = matching_approval(conn, uuid.UUID(idempotency_key), agent_id, dto)
                    if approval is None or approval[0] != customer_id or total > approval[1]:
                        raise ValueError("A current customer authorization covering the total is required")

                cur.execute(
                    """
                    SELECT
                        s.is_active AS service_active,
                        s.min_amount,
                        s.max_amount,
                        b.is_active AS biller_active
                    FROM biller_services s
                    JOIN billers b ON b.biller_id = s.biller_id
                    WHERE s.service_id = %s
                    FOR SHARE OF s, b
                    """,
                    (dto.service_id,),
                )
                service = cur.fetchone()
                if service is None:
                    raise ValueError("Biller service not found")
                if not service["service_active"] or not service[
                    "biller_active"
                ]:
                    raise ValueError(
                        "This biller service is not active"
                    )
                if dto.amount < service["min_amount"]:
                    raise ValueError(
                        "Amount is below the service minimum"
                    )
                if dto.amount > service["max_amount"]:
                    raise ValueError(
                        "Amount is above the service maximum"
                    )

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
                    return None, False

                ensure_transition(
                    PaymentStatus.Initiated,
                    PaymentStatus.FundsHeld,
                )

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
                        request_hash, agent_id, commission_rate
                    )
                    VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s, %s, %s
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
                        agent_id,
                        commission_rate,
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

        return payment, True

    def get_payment(self, payment_id: uuid.UUID):
        with self._connection() as conn:
            return self._fetch_payment(conn, payment_id)

    def get_payment_by_reference(self, payment_reference: str):
        query = f"""
            SELECT {PAYMENT_COLUMNS}
            FROM payments
            WHERE payment_reference = %s
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (payment_reference,))
            row = cur.fetchone()

        if row is None:
            return None
        return PaymentDTO.model_validate(dict(row))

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

    def list_payments_by_status(
        self,
        status: str,
        limit: int = 200,
    ) -> list[PaymentDTO]:
        """Return payments with the given status (used by retry worker)."""
        query = f"""
            SELECT {PAYMENT_COLUMNS}
            FROM payments
            WHERE status = %s
            ORDER BY created_at ASC, payment_id ASC
            LIMIT %s
        """
        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (status, limit))
            rows = cur.fetchall()

        return [PaymentDTO.model_validate(dict(row)) for row in rows]

    def mark_sent_to_biller(self, payment_id: uuid.UUID):
        with self._connection() as conn:
            payment = self._lock_wallet_and_payment(
                conn, payment_id
            )
            if payment is None:
                return None
            if not can_transition(
                payment.status,
                PaymentStatus.SentToBiller,
            ):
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
            payment = self._lock_wallet_and_payment(
                conn, payment_id
            )
            if payment is None:
                return None
            if payment.status == PaymentStatus.Completed:
                return payment
            if not can_transition(
                payment.status,
                PaymentStatus.Completed,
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

            completed = self._update_status(
                conn,
                payment_id,
                PaymentStatus.Completed,
                biller_reference=biller_reference,
                completed=True,
            )
            if completed.agent_id is not None and completed.commission_rate is not None:
                credit_completed_payment(
                    conn,
                    self.ledger_repository,
                    payment_id=completed.payment_id,
                    verified_agent_id=completed.agent_id,
                    rate=completed.commission_rate,
                )
            return completed

    def fail_payment(self, payment_id: uuid.UUID, *, reason: str | None = None):
        """Mark the payment Failed. The hold stays until refund_payment."""
        with self._connection() as conn:
            payment = self._lock_wallet_and_payment(
                conn, payment_id
            )
            if payment is None:
                return None
            if payment.status == PaymentStatus.Failed:
                return payment
            if not can_transition(
                payment.status,
                PaymentStatus.Failed,
            ):
                return payment

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.Failed,
                failure_reason=reason,
            )

    def refund_payment(self, payment_id: uuid.UUID):
        """Release what is still held for a Failed payment, once.

        Only the amount still held for this payment moves back to
        available. A second call finds the payment already Refunded
        and does nothing, so money can never return twice.
        """
        with self._connection() as conn:
            payment = self._lock_wallet_and_payment(
                conn, payment_id
            )
            if payment is None:
                return None
            if payment.status == PaymentStatus.Refunded:
                return payment
            if not can_transition(
                payment.status,
                PaymentStatus.Refunded,
            ):
                return payment

            with conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cur:
                cur.execute(
                    """
                    SELECT COALESCE(SUM(amount), 0) AS held
                    FROM ledger_entries
                    WHERE payment_id = %s
                      AND balance_bucket = 'held'
                    """,
                    (payment_id,),
                )
                held = Decimal(cur.fetchone()["held"])

            if held > 0:
                refund_id = uuid.uuid4()
                self._add_entry(
                    conn,
                    payment,
                    EntryType.Refund,
                    BalanceBucket.Held,
                    -held,
                    "Failed payment refunded",
                    refund_id=refund_id,
                )
                self._add_entry(
                    conn,
                    payment,
                    EntryType.Refund,
                    BalanceBucket.Available,
                    held,
                    "Failed payment refunded",
                    refund_id=refund_id,
                )

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.Refunded,
            )

    def mark_unknown(self, payment_id: uuid.UUID):
        """Keep the money held when the biller does not answer."""
        with self._connection() as conn:
            payment = self._lock_wallet_and_payment(
                conn, payment_id
            )
            if payment is None:
                return None
            if not can_transition(
                payment.status,
                PaymentStatus.Unknown,
            ):
                return payment

            return self._update_status(
                conn,
                payment_id,
                PaymentStatus.Unknown,
            )