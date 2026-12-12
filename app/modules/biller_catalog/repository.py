# app/modules/biller_catalog/repository.py
import uuid
from contextlib import contextmanager

import psycopg2.extras

from app.core.database import Database
from app.modules.biller_catalog.dtos import (
    BillerDTO,
    BillerServiceDTO,
    CreateBillerDTO,
    CreateBillerServiceDTO,
    InputFieldDTO,
    UpdateBillerDTO,
    UpdateBillerServiceDTO,
)

BILLER_COLUMNS = "biller_id, name, is_active"
SERVICE_COLUMNS = (
    "service_id, biller_id, name, is_active, min_amount, max_amount"
)
FIELD_COLUMNS = (
    "field_id, service_id, field_name, label, is_required, validation_rule"
)


class BillerCatalogRepository:
    """SQL only for billers, their services, and service input fields."""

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

    def _fetch_billers(
        self,
        conn,
        biller_id: uuid.UUID | None = None,
        active_only: bool = False,
    ) -> list[BillerDTO]:
        """Fetch billers with their services and input fields."""
        query = f"SELECT {BILLER_COLUMNS} FROM billers"
        conditions = []
        params = []

        if biller_id is not None:
            conditions.append("biller_id = %s")
            params.append(biller_id)
        if active_only:
            conditions.append("is_active = true")
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY name"

        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(query, params)
            biller_rows = [dict(row) for row in cur.fetchall()]

            if not biller_rows:
                return []

            biller_ids = tuple(row["biller_id"] for row in biller_rows)
            service_query = f"""
                SELECT {SERVICE_COLUMNS}
                FROM biller_services
                WHERE biller_id IN %s
            """
            if active_only:
                service_query += " AND is_active = true"
            service_query += " ORDER BY name"

            cur.execute(service_query, (biller_ids,))
            service_rows = [dict(row) for row in cur.fetchall()]

            field_rows = []
            if service_rows:
                service_ids = tuple(row["service_id"] for row in service_rows)
                cur.execute(
                    f"""
                    SELECT {FIELD_COLUMNS}
                    FROM service_input_fields
                    WHERE service_id IN %s
                    ORDER BY field_name
                    """,
                    (service_ids,),
                )
                field_rows = [dict(row) for row in cur.fetchall()]

        fields_by_service = {}
        for row in field_rows:
            field = InputFieldDTO.model_validate(row)
            fields_by_service.setdefault(field.service_id, []).append(field)

        services_by_biller = {}
        for row in service_rows:
            service = BillerServiceDTO.model_validate(
                {
                    **row,
                    "input_fields": fields_by_service.get(row["service_id"], []),
                }
            )
            services_by_biller.setdefault(service.biller_id, []).append(service)

        return [
            BillerDTO.model_validate(
                {
                    **row,
                    "services": services_by_biller.get(row["biller_id"], []),
                }
            )
            for row in biller_rows
        ]

    def _fetch_service(self, conn, service_id: uuid.UUID) -> BillerServiceDTO | None:
        """Fetch one service with its input fields."""
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT {SERVICE_COLUMNS}
                FROM biller_services
                WHERE service_id = %s
                """,
                (service_id,),
            )
            service_row = cur.fetchone()
            if service_row is None:
                return None

            cur.execute(
                f"""
                SELECT {FIELD_COLUMNS}
                FROM service_input_fields
                WHERE service_id = %s
                ORDER BY field_name
                """,
                (service_id,),
            )
            field_rows = [dict(row) for row in cur.fetchall()]

        return BillerServiceDTO.model_validate(
            {
                **dict(service_row),
                "input_fields": [
                    InputFieldDTO.model_validate(row) for row in field_rows
                ],
            }
        )

    def _insert_service(
        self,
        conn,
        biller_id: uuid.UUID,
        dto: CreateBillerServiceDTO,
    ) -> uuid.UUID:
        """Insert one service and its input fields in the caller's transaction."""
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO biller_services (
                    biller_id,
                    name,
                    is_active,
                    min_amount,
                    max_amount
                )
                VALUES (%s, %s, %s, %s, %s)
                RETURNING service_id
                """,
                (
                    biller_id,
                    dto.name,
                    dto.is_active,
                    dto.min_amount,
                    dto.max_amount,
                ),
            )
            service_id = cur.fetchone()["service_id"]

            for field in dto.input_fields:
                cur.execute(
                    """
                    INSERT INTO service_input_fields (
                        service_id,
                        field_name,
                        label,
                        is_required,
                        validation_rule
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        service_id,
                        field.field_name,
                        field.label,
                        field.is_required,
                        field.validation_rule,
                    ),
                )

        return service_id

    def create_biller(self, dto: CreateBillerDTO) -> BillerDTO:
        """Create a biller, its services, and their fields in one transaction."""
        with self._connection() as conn:
            with conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cur:
                cur.execute(
                    """
                    INSERT INTO billers (name, is_active)
                    VALUES (%s, %s)
                    RETURNING biller_id
                    """,
                    (dto.name, dto.is_active),
                )
                biller_id = cur.fetchone()["biller_id"]

            for service in dto.services:
                self._insert_service(conn, biller_id, service)

            billers = self._fetch_billers(conn, biller_id=biller_id)

        return billers[0]

    def list_billers(self, active_only: bool = False) -> list[BillerDTO]:
        """Return the catalogue, optionally with active records only."""
        with self._connection() as conn:
            return self._fetch_billers(conn, active_only=active_only)

    def get_biller(
        self,
        biller_id: uuid.UUID,
        active_only: bool = False,
    ) -> BillerDTO | None:
        """Return one biller with its services, or None."""
        with self._connection() as conn:
            billers = self._fetch_billers(
                conn,
                biller_id=biller_id,
                active_only=active_only,
            )
        return billers[0] if billers else None

    def update_biller(
        self,
        biller_id: uuid.UUID,
        dto: UpdateBillerDTO,
    ) -> BillerDTO | None:
        """Update only the biller fields that were provided."""
        changes = dto.model_dump(exclude_unset=True)
        assignments = ", ".join(f"{column} = %s" for column in changes)
        params = [*changes.values(), biller_id]

        with self._connection() as conn:
            with conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cur:
                cur.execute(
                    f"""
                    UPDATE billers
                    SET {assignments}
                    WHERE biller_id = %s
                    RETURNING biller_id
                    """,
                    params,
                )
                if cur.fetchone() is None:
                    return None

            billers = self._fetch_billers(conn, biller_id=biller_id)

        return billers[0]

    def create_service(
        self,
        biller_id: uuid.UUID,
        dto: CreateBillerServiceDTO,
    ) -> BillerServiceDTO:
        """Add one service and its input fields to an existing biller."""
        with self._connection() as conn:
            service_id = self._insert_service(conn, biller_id, dto)
            service = self._fetch_service(conn, service_id)

        return service

    def get_service(self, service_id: uuid.UUID) -> BillerServiceDTO | None:
        """Return one service with its input fields, or None."""
        with self._connection() as conn:
            return self._fetch_service(conn, service_id)

    def update_service(
        self,
        service_id: uuid.UUID,
        dto: UpdateBillerServiceDTO,
    ) -> BillerServiceDTO | None:
        """Update only the service fields that were provided."""
        changes = dto.model_dump(exclude_unset=True)
        assignments = ", ".join(f"{column} = %s" for column in changes)
        params = [*changes.values(), service_id]

        with self._connection() as conn:
            with conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor
            ) as cur:
                cur.execute(
                    f"""
                    UPDATE biller_services
                    SET {assignments}
                    WHERE service_id = %s
                    RETURNING service_id
                    """,
                    params,
                )
                if cur.fetchone() is None:
                    return None

            return self._fetch_service(conn, service_id)