"""Create or promote the first PayLink Admin account.

Run this only from a trusted terminal, for example inside the app
container. Public registration intentionally creates Customer accounts
only, so this script is the official bootstrap path for an Admin.

Required environment variables:
    ADMIN_NATIONAL_ID
    ADMIN_EMAIL
    ADMIN_PHONE_NUMBER
    ADMIN_PASSWORD

Optional environment variables:
    ADMIN_FULL_NAME       Defaults to "PayLink Admin".
    ADMIN_RESET_PASSWORD  Set to "1" to reset an existing user's password.

The password is read from the environment at run time. Never commit a
real Admin password to Git.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import bcrypt
import psycopg2
import psycopg2.extras

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("ADMIN_PASSWORD must be at least 8 characters long.")
    return bcrypt.hashpw(
        password.encode("utf-8")[:72], bcrypt.gensalt()
    ).decode("utf-8")


def main() -> int:
    try:
        full_name = os.getenv("ADMIN_FULL_NAME", "PayLink Admin").strip()
        national_id = required_env("ADMIN_NATIONAL_ID")
        email = required_env("ADMIN_EMAIL").lower()
        phone_number = required_env("ADMIN_PHONE_NUMBER")
        password = required_env("ADMIN_PASSWORD")
        reset_password = os.getenv("ADMIN_RESET_PASSWORD", "").strip() == "1"
        password_hash = hash_password(password)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    conn = psycopg2.connect(settings.database_url)
    try:
        with conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(
                """
                    SELECT user_id, email, role
                    FROM users
                    WHERE email = %s
                    FOR UPDATE
                    """,
                (email,),
            )
            user = cur.fetchone()

            if user is None:
                cur.execute(
                    """
                        INSERT INTO users (
                            national_id,
                            full_name,
                            email,
                            phone_number,
                            password_hash,
                            role,
                            verification_level,
                            is_blocked,
                            blocked_until
                        )
                        VALUES (%s, %s, %s, %s, %s, 'Admin', 'Verified', FALSE, NULL)
                        RETURNING user_id, email, role
                        """,
                    (
                        national_id,
                        full_name,
                        email,
                        phone_number,
                        password_hash,
                    ),
                )
                user = cur.fetchone()
                action = "created"
            else:
                if reset_password:
                    cur.execute(
                        """
                            UPDATE users
                            SET role = 'Admin',
                                verification_level = 'Verified',
                                is_blocked = FALSE,
                                blocked_until = NULL,
                                password_hash = %s
                            WHERE user_id = %s
                            RETURNING user_id, email, role
                            """,
                        (password_hash, user["user_id"]),
                    )
                else:
                    cur.execute(
                        """
                            UPDATE users
                            SET role = 'Admin',
                                verification_level = 'Verified',
                                is_blocked = FALSE,
                                blocked_until = NULL
                            WHERE user_id = %s
                            RETURNING user_id, email, role
                            """,
                        (user["user_id"],),
                    )
                user = cur.fetchone()
                action = "promoted"

            cur.execute(
                "SELECT wallet_id FROM wallets WHERE user_id = %s",
                (user["user_id"],),
            )
            if cur.fetchone() is None:
                cur.execute(
                    "INSERT INTO wallets (user_id) VALUES (%s)",
                    (user["user_id"],),
                )
    except psycopg2.Error as exc:
        print(f"Database error: {exc.pgerror or exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    print(f"Admin account {action}: {user['email']} ({user['user_id']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
