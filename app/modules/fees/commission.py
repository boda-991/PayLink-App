from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol
from uuid import UUID

from app.modules.fees.pricing import PENNY
from app.modules.ledger.dtos import BalanceBucket, CreateLedgerEntryDTO, EntryType


class LedgerWriter(Protocol):
    def create_entry(self, conn, dto: CreateLedgerEntryDTO): ...


def commission_value(fee: Decimal, rate: Decimal) -> Decimal:
    if not all(
        isinstance(value, Decimal) and value.is_finite() for value in (fee, rate)
    ):
        raise ValueError("Commission needs finite decimal inputs")
    if fee < 0 or not 0 <= rate <= 1:
        raise ValueError("Invalid commission inputs")
    return (fee * rate).quantize(PENNY, rounding=ROUND_HALF_UP)


def credit_completed_payment(
    connection,
    ledger: LedgerWriter,
    *,
    payment_id: UUID,
    verified_agent_id: UUID,
    rate: Decimal,
) -> Decimal:
    """Call with the verified persisted agent and snapped rate in the completion transaction."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT fee FROM payments WHERE payment_id = %s AND status = 'completed' FOR UPDATE",
            (payment_id,),
        )
        payment = cursor.fetchone()
        if payment is None:
            return Decimal(0)
        amount = commission_value(payment[0], rate)
        if not amount:
            return amount
        cursor.execute(
            """
            SELECT w.wallet_id FROM wallets w JOIN users u ON u.user_id = w.user_id
            WHERE w.user_id = %s AND u.role = 'Agent' FOR UPDATE OF w
            """,
            (verified_agent_id,),
        )
        wallet = cursor.fetchone()
        if wallet is None:
            raise ValueError("Verified agent must have an agent wallet")
        cursor.execute(
            """
            INSERT INTO agent_commissions (payment_id, agent_id, amount)
            VALUES (%s, %s, %s) ON CONFLICT (payment_id) DO NOTHING RETURNING commission_id
            """,
            (payment_id, verified_agent_id, amount),
        )
        credit = cursor.fetchone()
        if credit is None:
            return Decimal(0)

        reason = "Commission on completed agent payment"
        entry = ledger.create_entry(
            connection,
            CreateLedgerEntryDTO(
                wallet_id=wallet[0],
                entry_type=EntryType.Commission,
                balance_bucket=BalanceBucket.Available,
                amount=amount,
                payment_id=payment_id,
                commission_id=credit[0],
                reason=reason,
            ),
        )
        cursor.execute(
            """
            INSERT INTO p4_audit (actor, action, entity, reason)
            VALUES ('system', 'agent_commission_credited', %s, %s)
            """,
            (str(entry.entry_id), reason),
        )
    return amount
