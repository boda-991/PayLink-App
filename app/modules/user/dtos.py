# app/modules/user/dtos.py
import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Role(str, enum.Enum):
    Customer = "Customer"
    Agent = "Agent"
    Admin = "Admin"
    SupportEmployee = "SupportEmployee"


class VerificationLevel(str, enum.Enum):
    Basic = "Basic"
    Verified = "Verified"


class RegisterUserDTO(BaseModel):
    """Input for registering a new account (FR-1).

    The password is plain here; the service hashes it before storage.
    """

    full_name: str = Field(min_length=1, max_length=150)
    national_id: str = Field(min_length=1)
    email: EmailStr = Field(max_length=254)
    phone_number: str = Field(min_length=7, max_length=20)
    password: str = Field(min_length=8)
    role: Role = Role.Customer


class LoginDTO(BaseModel):
    """Input for logging in (AMB-01)."""

    email: EmailStr
    password: str


class BlockUserDTO(BaseModel):
    """Input for blocking an account (FR-21).

    The reason is required because every block is audit-logged (who, when, why).
    An empty blocked_until means blocked until a support employee unblocks it.
    """

    reason: str = Field(min_length=1)
    blocked_until: datetime | None = None


class UserDTO(BaseModel):
    """A user as returned by the repository and sent by the API.

    Never contains the password or its hash.
    """

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    full_name: str
    email: EmailStr
    phone_number: str
    role: Role
    verification_level: VerificationLevel | None = None
    is_blocked: bool = False
    blocked_until: datetime | None = None
    created_at: datetime
class LoginResult(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserDTO