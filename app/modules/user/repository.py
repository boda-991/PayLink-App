# app/modules/user/repository.py

import uuid
from contextlib import contextmanager

import psycopg2
import psycopg2.extras

from app.core.database import Database
from app.modules.user.dtos import (
    RegisterUserDTO,
    UserDTO,
    VerificationLevel,
)
from app.modules.wallet.repository import WalletRepository


class UserRepository:
    """Database operations for the User module."""

    _instance = None

    def __init__(self):
        self.database = Database.get_instance()
        self.wallet_repository = WalletRepository.get_instance()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()

        return cls._instance

    @contextmanager
    def _connection(self):
        """Get a database connection and safely return it to the pool."""

        conn = self.database.get_conn()

        try:
            yield conn
            conn.commit()

        except Exception:
            conn.rollback()
            raise

        finally:
            self.database.release_conn(conn)

    @staticmethod
    def _to_user(row) -> UserDTO | None:
        """Convert a database row into a UserDTO."""

        if row is None:
            return None

        return UserDTO.model_validate(dict(row))

    def create_user(
        self,
        dto: RegisterUserDTO,
        password_hash: str,
    ) -> UserDTO:
        """Insert a new user and empty wallet in one transaction (FR-1)."""

        query = """
            INSERT INTO users (
                national_id,
                full_name,
                email,
                phone_number,
                password_hash,
                role,
                verification_level
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING
                user_id,
                full_name,
                email,
                phone_number,
                role,
                verification_level,
                is_blocked,
                blocked_until,
                created_at
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(
                query,
                (
                    dto.national_id,
                    dto.full_name,
                    str(dto.email),
                    dto.phone_number,
                    password_hash,
                    dto.role.value,
                    VerificationLevel.Basic.value,
                ),
            )

            row = cur.fetchone()

            # Same connection = same transaction. If wallet creation
            # fails, the user insert is rolled back too.
            self.wallet_repository.create_wallet(conn, row["user_id"])

        return self._to_user(row)

    def get_credentials(
        self,
        email: str,
    ) -> tuple[UserDTO, str] | None:
        """Get a user and password hash for login."""

        query = """
            SELECT
                user_id,
                full_name,
                email,
                phone_number,
                role,
                verification_level,
                is_blocked,
                blocked_until,
                created_at,
                password_hash
            FROM users
            WHERE email = %s
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (str(email),))
            row = cur.fetchone()

        if row is None:
            return None

        password_hash = row["password_hash"]

        user_data = dict(row)
        user_data.pop("password_hash")

        return self._to_user(user_data), password_hash

    def get_by_id(self, user_id: uuid.UUID) -> UserDTO | None:
        """Find a user by ID."""

        query = """
            SELECT
                user_id,
                full_name,
                email,
                phone_number,
                role,
                verification_level,
                is_blocked,
                blocked_until,
                created_at
            FROM users
            WHERE user_id = %s
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (user_id,))
            row = cur.fetchone()

        return self._to_user(row)

    def list_users(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[UserDTO]:
        """Return a paginated list of users."""

        query = """
            SELECT
                user_id,
                full_name,
                email,
                phone_number,
                role,
                verification_level,
                is_blocked,
                blocked_until,
                created_at
            FROM users
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(query, (limit, offset))
            rows = cur.fetchall()

        return [self._to_user(row) for row in rows]

    def set_verification_level(
        self,
        user_id: uuid.UUID,
        verification_level: VerificationLevel,
    ) -> UserDTO | None:
        """Update a user's verification level."""

        query = """
            UPDATE users
            SET verification_level = %s
            WHERE user_id = %s
            RETURNING
                user_id,
                full_name,
                email,
                phone_number,
                role,
                verification_level,
                is_blocked,
                blocked_until,
                created_at
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(
                query,
                (verification_level.value, user_id),
            )
            row = cur.fetchone()

        return self._to_user(row)

    def set_blocked(
        self,
        user_id: uuid.UUID,
        is_blocked: bool,
        blocked_until=None,
    ) -> UserDTO | None:
        """Block or unblock a user."""

        query = """
            UPDATE users
            SET
                is_blocked = %s,
                blocked_until = %s
            WHERE user_id = %s
            RETURNING
                user_id,
                full_name,
                email,
                phone_number,
                role,
                verification_level,
                is_blocked,
                blocked_until,
                created_at
        """

        with self._connection() as conn, conn.cursor(
            cursor_factory=psycopg2.extras.RealDictCursor
        ) as cur:
            cur.execute(
                query,
                (is_blocked, blocked_until, user_id),
            )
            row = cur.fetchone()

        return self._to_user(row)