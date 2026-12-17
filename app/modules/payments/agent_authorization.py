from decimal import Decimal
from uuid import UUID

from psycopg2.extras import Json

from app.core.database import Database
from app.modules.payments.dtos import AgentPaymentAuthorization, CreatePaymentDTO


def issue(customer_id: UUID, agent_id: UUID, dto: CreatePaymentDTO, total: Decimal):
    database = Database.get_instance()
    conn = database.get_conn()
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO p4_payment_authorizations
                    (customer_id, agent_id, service_id, amount, input_values, approved_total)
                VALUES (%s, %s, %s, %s, %s, %s) RETURNING authorization_id
                """,
                (
                    customer_id,
                    agent_id,
                    dto.service_id,
                    dto.amount,
                    Json(dto.input_values),
                    total,
                ),
            )
            key = str(cursor.fetchone()[0])
            return AgentPaymentAuthorization(
                authorization=key, idempotency_key=key, total=total
            )
    finally:
        database.release_conn(conn)


def matching_approval(conn, grant_id: UUID, agent_id: UUID, dto: CreatePaymentDTO):
    """Return the customer and ceiling only for the exact, current approval."""
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT customer_id, approved_total FROM p4_payment_authorizations
            WHERE authorization_id = %s AND agent_id = %s AND service_id = %s
              AND amount = %s AND input_values = %s AND expires_at > now()
            """,
            (grant_id, agent_id, dto.service_id, dto.amount, Json(dto.input_values)),
        )
        return cursor.fetchone()


def customer_for(
    authorization: str, key: str, agent_id: UUID, dto: CreatePaymentDTO
) -> UUID | None:
    try:
        grant_id = UUID(authorization)
    except ValueError:
        return None
    if str(grant_id) != key:
        return None
    database = Database.get_instance()
    conn = database.get_conn()
    try:
        with conn:
            row = matching_approval(conn, grant_id, agent_id, dto)
            return row[0] if row else None
    finally:
        database.release_conn(conn)
