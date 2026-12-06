# app/modules/user/service.py

import uuid
from datetime import datetime, timezone

import bcrypt
import psycopg2.errors

from app.core.errors import AppError
from app.core.jwt import create_access_token
from app.core.logger import logger

from app.modules.user.dtos import (
    BlockUserDTO,
    LoginDTO,
    LoginResult,
    RegisterUserDTO,
    UserDTO,
    VerificationLevel,
)

from app.modules.user.repository import UserRepository


class UserNotFoundError(AppError):
    """Raised when no user exists for the given id."""

    def __init__(self, user_id: str):
        super().__init__("User not found", status_code=404)
        self.user_id = user_id


class EmailAlreadyExistsError(AppError):
    """Raised when registering with an email that is already taken."""

    def __init__(self, email: str):
        super().__init__("Email already registered", status_code=409)
        self.email = email


class PhoneAlreadyExistsError(AppError):
    """Raised when registering with a phone number that is already taken."""

    def __init__(self, phone_number: str):
        super().__init__("Phone number already registered", status_code=409)
        self.phone_number = phone_number


class InvalidCredentialsError(AppError):
    """Raised when login email/password do not match."""

    def __init__(self):
        super().__init__("Invalid email or password", status_code=401)


class UserBlockedError(AppError):
    """Raised when a blocked account tries to log in."""

    def __init__(self):
        super().__init__("Account is blocked", status_code=403)


class UserService:
    """Business rules for users. No SQL, no HTTP."""

    _instance = None

    def __init__(self, repository: UserRepository):
        self.repository = repository

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(UserRepository.get_instance())

        return cls._instance

    # ---------- password hashing ----------

    @staticmethod
    def _hash_password(password: str) -> str:
        """Hash a password with bcrypt."""
        return bcrypt.hashpw(
            password.encode()[:72],
            bcrypt.gensalt()
        ).decode()

    @staticmethod
    def _verify_password(password: str, stored: str) -> bool:
        """Check a password against a stored bcrypt hash."""
        try:
            return bcrypt.checkpw(
                password.encode()[:72],
                stored.encode()
            )
        except ValueError:
            return False

    # ---------- use cases ----------

    def register(self, dto: RegisterUserDTO) -> UserDTO:
        """Register a new account."""

        password_hash = self._hash_password(dto.password)

        try:
            user = self.repository.create_user(dto, password_hash)

        except psycopg2.errors.UniqueViolation as exc:
            constraint = (
                getattr(getattr(exc, "diag", None), "constraint_name", "")
                or ""
            )

            if "phone" in constraint:
                raise PhoneAlreadyExistsError(dto.phone_number) from exc

            raise EmailAlreadyExistsError(dto.email) from exc

        # TODO: Create the user's wallet in the same transaction.

        logger.info(
            "User registered",
            {"userId": str(user.user_id)}
        )

        return user

    def login(self, dto: LoginDTO) -> LoginResult:
        """Log in and return an access token with user information."""

        credentials = self.repository.get_credentials(dto.email)

        if credentials is None:
            raise InvalidCredentialsError()

        user, password_hash = credentials

        if not self._verify_password(dto.password, password_hash):
            raise InvalidCredentialsError()

        if user.is_blocked:
            if (
                user.blocked_until is None
                or user.blocked_until > datetime.now(timezone.utc)
            ):
                raise UserBlockedError()

            # Temporary block expired: clear it.
            user = self.repository.set_blocked(
                user.user_id,
                False,
                None
            )

        logger.info(
            "User logged in",
            {"userId": str(user.user_id)}
        )

        return LoginResult(
            access_token=create_access_token(user.user_id),
            user=user,
        )

    def get_user(self, user_id: uuid.UUID) -> UserDTO:
        """Return one user, or raise UserNotFoundError."""

        user = self.repository.get_by_id(user_id)

        if user is None:
            raise UserNotFoundError(str(user_id))

        return user

    def list_users(
        self,
        limit: int = 100,
        offset: int = 0
    ) -> list[UserDTO]:
        """Return one page of users."""

        return self.repository.list_users(limit, offset)

    def upgrade_to_verified(self, user_id: uuid.UUID) -> UserDTO:
        """Upgrade an account to Verified."""

        user = self.repository.set_verification_level(
            user_id,
            VerificationLevel.Verified
        )

        if user is None:
            raise UserNotFoundError(str(user_id))

        logger.info(
            "User upgraded to Verified",
            {"userId": str(user_id)}
        )

        return user

    def block_user(
        self,
        user_id: uuid.UUID,
        dto: BlockUserDTO
    ) -> UserDTO:
        """Block an account."""

        user = self.repository.set_blocked(
            user_id,
            True,
            dto.blocked_until
        )

        if user is None:
            raise UserNotFoundError(str(user_id))

        logger.info(
            "User blocked",
            {"userId": str(user_id)}
        )

        return user

    def unblock_user(self, user_id: uuid.UUID) -> UserDTO:
        """Unblock an account."""

        user = self.repository.set_blocked(
            user_id,
            False,
            None
        )

        if user is None:
            raise UserNotFoundError(str(user_id))

        logger.info(
            "User unblocked",
            {"userId": str(user_id)}
        )

        return user