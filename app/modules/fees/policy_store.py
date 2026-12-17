from uuid import UUID

from psycopg2.extras import Json

from app.modules.fees.pricing import FeePolicy


def read_policy(connection) -> FeePolicy:
    """Load current fee policy in the caller's transaction."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT policy FROM p4_fee_policy WHERE singleton")
        current = cursor.fetchone()
    return FeePolicy.model_validate(current[0]) if current else FeePolicy.defaults()


def replace_policy(
    connection, *, actor_id: UUID, policy: FeePolicy, reason: str
) -> None:
    """Write one full policy using the trusted actor from the existing auth dependency."""
    reason = reason.strip()
    if not reason:
        raise ValueError("A change reason is required")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM users WHERE user_id = %s AND role = 'Admin' AND NOT is_blocked FOR SHARE",
            (actor_id,),
        )
        if cursor.fetchone() is None:
            raise PermissionError("Only an active administrator can change fees")
        if policy.promotion:
            cursor.execute(
                "SELECT 1 FROM billers WHERE biller_id = %s FOR SHARE",
                (policy.promotion.biller_id,),
            )
            if cursor.fetchone() is None:
                raise ValueError("Promotion requires a known biller")
        cursor.execute(
            """
            INSERT INTO p4_fee_policy (singleton, policy) VALUES (true, %s)
            ON CONFLICT (singleton) DO UPDATE SET policy = EXCLUDED.policy
            """,
            (Json(policy.model_dump(mode="json")),),
        )
        cursor.execute(
            """
            INSERT INTO p4_audit (actor, action, entity, reason)
            VALUES (%s, 'fee_policy_updated', 'fee_policy', %s)
            """,
            (str(actor_id), reason),
        )
