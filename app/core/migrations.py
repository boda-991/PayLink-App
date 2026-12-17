"""Apply SQL migrations and seed data on startup.

Migrations are plain SQL files in app/core/migrations. Each file is applied
once and recorded in schema_migrations. This keeps `docker compose up` working
without manual psql steps.
"""

from __future__ import annotations

from pathlib import Path

import psycopg2

from app.core.database import Database
from app.core.logger import logger

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"

# Order matters (foreign keys). person4.sql is additive and re-runnable.
MIGRATION_ORDER = [
    "user.sql",
    "wallet_ledger.sql",
    "biller_catalog.sql",
    "payments.sql",
    "payments_rejected_status.sql",
    "concurrency_control.sql",
    "person4.sql",
]

SEED_LOCK_KEY = 814_203_001

# If a DB was migrated manually before schema_migrations existed, detect it and
# mark the baseline as applied so we don't fail on CREATE TABLE.
BASELINE_SENTINEL = ("public", "users")


def _ensure_table(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                filename TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )


def _applied(conn) -> set[str]:
    with conn.cursor() as cur:
        cur.execute("SELECT filename FROM schema_migrations")
        return {row[0] for row in cur.fetchall()}


def _table_exists(conn, schema: str, table: str) -> bool:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = %s AND table_name = %s
            """,
            (schema, table),
        )
        return cur.fetchone() is not None


def _bootstrap_existing_db(conn, already: set[str]) -> set[str]:
    """Mark baseline migrations as applied for pre-existing databases."""
    if already:
        return already
    if not _table_exists(conn, *BASELINE_SENTINEL):
        return already
    # Baseline tables exist but no migration history: assume manual setup.
    baseline = [name for name in MIGRATION_ORDER if name != "person4.sql"]
    with conn.cursor() as cur:
        for name in baseline:
            if (MIGRATIONS_DIR / name).exists():
                cur.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                    (name,),
                )
    logger.info("Existing schema detected; baseline migrations marked as applied")
    return _applied(conn)


def run_migrations() -> list[str]:
    """Apply pending SQL migrations in order. Returns applied filenames."""
    database = Database.get_instance()
    conn = database.get_conn()
    conn.autocommit = True
    applied_now: list[str] = []
    try:
        _ensure_table(conn)
        already = _bootstrap_existing_db(conn, _applied(conn))
        for name in MIGRATION_ORDER:
            path = MIGRATIONS_DIR / name
            if not path.exists():
                logger.warning("Migration file missing, skipping", {"file": name})
                continue
            if name in already:
                continue
            sql = path.read_text(encoding="utf-8")
            try:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cur.execute(
                        "INSERT INTO schema_migrations (filename) VALUES (%s) ON CONFLICT DO NOTHING",
                        (name,),
                    )
            except psycopg2.Error:
                # person4.sql is intended to be re-runnable; other files are not.
                # If a non-idempotent migration fails on an existing DB that we
                # couldn't detect, surface the error.
                logger.exception("Migration failed", {"file": name})
                raise
            applied_now.append(name)
            logger.info("Migration applied", {"file": name})
    finally:
        conn.autocommit = False
        database.release_conn(conn)
    return applied_now


def run_seed() -> None:
    """Insert default mock billers/services if catalog is empty.

    IDs are fixed so the seed is idempotent and safe across restarts.
    """
    database = Database.get_instance()
    conn = database.get_conn()
    try:
        with conn.cursor() as cur:
            # Prevent duplicate seed races on concurrent startup.
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (SEED_LOCK_KEY,))
            cur.execute("SELECT COUNT(*) FROM billers")
            (count,) = cur.fetchone()
            if count:
                conn.commit()
                return

            cur.execute(
                """
                INSERT INTO billers (biller_id, name, is_active) VALUES
                    ('11111111-1111-1111-1111-111111111111', 'ElectroCo', true),
                    ('22222222-2222-2222-2222-222222222222', 'AquaCo', true),
                    ('33333333-3333-3333-3333-333333333333', 'TopUpNet', true)
                ON CONFLICT (name) DO NOTHING
                """
            )

            cur.execute(
                """
                INSERT INTO biller_services (
                    service_id, biller_id, name, is_active, min_amount, max_amount
                ) VALUES
                    ('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
                     '11111111-1111-1111-1111-111111111111',
                     'Electricity Bill', true, 5.00, 10000.00),
                    ('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
                     '22222222-2222-2222-2222-222222222222',
                     'Water Bill', true, 5.00, 10000.00),
                    ('cccccccc-cccc-cccc-cccc-cccccccccccc',
                     '33333333-3333-3333-3333-333333333333',
                     'Mobile Top-up', true, 5.00, 10000.00)
                ON CONFLICT (biller_id, name) DO NOTHING
                """
            )

            cur.execute(
                """
                INSERT INTO service_input_fields (
                    field_id, service_id, field_name, label, is_required, validation_rule
                ) VALUES
                    ('f1111111-1111-1111-1111-111111111111',
                     'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
                     'meter_number', 'Meter Number', true, '^[0-9]{6,16}$'),
                    ('f2222222-2222-2222-2222-222222222222',
                     'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
                     'account_number', 'Account Number', true, '^[A-Z0-9-]{4,20}$'),
                    ('f3333333-3333-3333-3333-333333333333',
                     'cccccccc-cccc-cccc-cccc-cccccccccccc',
                     'phone_number', 'Phone Number', true, '^01[0-9]{9}$')
                ON CONFLICT (service_id, field_name) DO NOTHING
                """
            )

        conn.commit()
        logger.info("Seed data ensured (default billers/services)")
    except Exception:
        conn.rollback()
        raise
    finally:
        database.release_conn(conn)
