# app/modules/user/schemas.py

from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.user.dtos import (
    BlockUserDTO,
    LoginDTO,
    RegisterUserDTO,
    Role,
    UserDTO,
)


class RegisterRequest(RegisterUserDTO):
    """POST /users request body (FR-1).

    Public registration only allows Customer accounts.
    """

    role: Literal[Role.Customer] = Role.Customer

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "full_name": "Sara Ahmed",
                "national_id": "12345678901234",
                "email": "sara@mail.com",
                "phone_number": "01001234567",
                "password": "secret123",
                "role": "Customer",
            }
        }
    )


class RegisterAgentRequest(RegisterUserDTO):
    role: Literal[Role.Agent] = Role.Agent


class LoginRequest(LoginDTO):
    """POST /users/login request body (AMB-01)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "sara@mail.com",
                "password": "secret123",
            }
        }
    )


class BlockRequest(BlockUserDTO):
    """POST /users/{user_id}/block request body (FR-21)."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "reason": "Suspicious activity",
            }
        }
    )


class UserResponse(UserDTO):
    """User as returned by the API. Never contains password or hash."""


class LoginResponse(BaseModel):
    """Successful login response containing an access token."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse