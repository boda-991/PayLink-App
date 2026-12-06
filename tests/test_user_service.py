
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest

from app.modules.user.dtos import (
    BlockUserDTO,
    LoginDTO,
    LoginResult,
    RegisterUserDTO,
    Role,
    UserDTO,
    VerificationLevel,
)
from app.modules.user.service import (
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    PhoneAlreadyExistsError,
    UserBlockedError,
    UserNotFoundError,
    UserService,
)


# ---------- Test helpers ----------

def make_user(
    is_blocked=False,
    blocked_until=None,
    verification_level=VerificationLevel.Basic,
):
    return UserDTO(
        user_id=uuid.uuid4(),
        full_name="Sara Ahmed",
        email="sara@example.com",
        phone_number="01001234567",
        role=Role.Customer,
        verification_level=verification_level,
        is_blocked=is_blocked,
        blocked_until=blocked_until,
        created_at=datetime.now(timezone.utc),
    )


def make_register_dto():
    return RegisterUserDTO(
        full_name="Sara Ahmed",
        national_id="12345678901234",
        email="sara@example.com",
        phone_number="01001234567",
        password="secret123",
        role=Role.Customer,
    )


@pytest.fixture
def repository():
    return Mock()


@pytest.fixture
def service(repository):
    return UserService(repository)


# ---------- Register tests ----------

def test_register_success(service, repository):
    user = make_user()
    repository.create_user.return_value = user

    result = service.register(make_register_dto())

    assert result == user

    repository.create_user.assert_called_once()

    saved_dto, password_hash = repository.create_user.call_args.args

    assert saved_dto.email == "sara@example.com"
    assert password_hash != "secret123"

    assert service._verify_password("secret123", password_hash)


def test_register_email_already_exists(service, repository):
    import psycopg2.errors

    repository.create_user.side_effect = (
        psycopg2.errors.UniqueViolation("duplicate email")
    )

    with pytest.raises(EmailAlreadyExistsError):
        service.register(make_register_dto())


# ---------- Login tests ----------

def test_login_success(service, repository):
    user = make_user()
    password_hash = service._hash_password("secret123")

    repository.get_credentials.return_value = (user, password_hash)

    with patch(
        "app.modules.user.service.create_access_token",
        return_value="fake-access-token",
    ):
        result = service.login(
            LoginDTO(
                email="sara@example.com",
                password="secret123",
            )
        )

    assert isinstance(result, LoginResult)
    assert result.access_token == "fake-access-token"
    assert result.token_type == "bearer"
    assert result.user == user

    repository.get_credentials.assert_called_once_with(
        "sara@example.com"
    )


def test_login_email_not_found(service, repository):
    repository.get_credentials.return_value = None

    with pytest.raises(InvalidCredentialsError):
        service.login(
            LoginDTO(
                email="unknown@example.com",
                password="secret123",
            )
        )


def test_login_wrong_password(service, repository):
    user = make_user()
    password_hash = service._hash_password("correct-password")

    repository.get_credentials.return_value = (user, password_hash)

    with pytest.raises(InvalidCredentialsError):
        service.login(
            LoginDTO(
                email="sara@example.com",
                password="wrong-password",
            )
        )


def test_login_blocked_user(service, repository):
    user = make_user(is_blocked=True, blocked_until=None)
    password_hash = service._hash_password("secret123")

    repository.get_credentials.return_value = (user, password_hash)

    with pytest.raises(UserBlockedError):
        service.login(
            LoginDTO(
                email="sara@example.com",
                password="secret123",
            )
        )


def test_login_expired_block_is_cleared(service, repository):
    expired_time = datetime.now(timezone.utc) - timedelta(hours=1)

    blocked_user = make_user(
        is_blocked=True,
        blocked_until=expired_time,
    )

    active_user = make_user(is_blocked=False)

    password_hash = service._hash_password("secret123")

    repository.get_credentials.return_value = (
        blocked_user,
        password_hash,
    )
    repository.set_blocked.return_value = active_user

    with patch(
        "app.modules.user.service.create_access_token",
        return_value="fake-access-token",
    ):
        result = service.login(
            LoginDTO(
                email="sara@example.com",
                password="secret123",
            )
        )

    repository.set_blocked.assert_called_once_with(
        blocked_user.user_id,
        False,
        None,
    )

    assert result.user == active_user


# ---------- Get user tests ----------

def test_get_user_success(service, repository):
    user = make_user()
    repository.get_by_id.return_value = user

    result = service.get_user(user.user_id)

    assert result == user

    repository.get_by_id.assert_called_once_with(user.user_id)


def test_get_user_not_found(service, repository):
    user_id = uuid.uuid4()
    repository.get_by_id.return_value = None

    with pytest.raises(UserNotFoundError):
        service.get_user(user_id)


# ---------- List users tests ----------

def test_list_users_success(service, repository):
    users = [make_user(), make_user()]
    repository.list_users.return_value = users

    result = service.list_users(limit=10, offset=0)

    assert result == users

    repository.list_users.assert_called_once_with(10, 0)


# ---------- Verification tests ----------

def test_upgrade_to_verified_success(service, repository):
    user = make_user(
        verification_level=VerificationLevel.Verified
    )

    repository.set_verification_level.return_value = user

    result = service.upgrade_to_verified(user.user_id)

    assert result == user

    repository.set_verification_level.assert_called_once_with(
        user.user_id,
        VerificationLevel.Verified,
    )


def test_upgrade_to_verified_user_not_found(service, repository):
    user_id = uuid.uuid4()
    repository.set_verification_level.return_value = None

    with pytest.raises(UserNotFoundError):
        service.upgrade_to_verified(user_id)


# ---------- Block tests ----------

def test_block_user_success(service, repository):
    user = make_user(is_blocked=True)
    block_dto = BlockUserDTO(reason="Suspicious activity")

    repository.set_blocked.return_value = user

    result = service.block_user(user.user_id, block_dto)

    assert result == user

    repository.set_blocked.assert_called_once_with(
        user.user_id,
        True,
        None,
    )


def test_block_user_not_found(service, repository):
    user_id = uuid.uuid4()
    block_dto = BlockUserDTO(reason="Suspicious activity")

    repository.set_blocked.return_value = None

    with pytest.raises(UserNotFoundError):
        service.block_user(user_id, block_dto)


def test_unblock_user_success(service, repository):
    user = make_user(is_blocked=False)
    repository.set_blocked.return_value = user

    result = service.unblock_user(user.user_id)

    assert result == user

    repository.set_blocked.assert_called_once_with(
        user.user_id,
        False,
        None,
    )


def test_unblock_user_not_found(service, repository):
    user_id = uuid.uuid4()
    repository.set_blocked.return_value = None

    with pytest.raises(UserNotFoundError):
        service.unblock_user(user_id)
