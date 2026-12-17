# app/modules/user/controller.py

import uuid

from app.modules.user.dtos import LoginResult, UserDTO
from app.modules.user.schemas import (
    BlockRequest,
    LoginRequest,
    RegisterAgentRequest,
    RegisterRequest,
)
from app.modules.user.service import UserService


class UserController:
    """HTTP layer for users: schema in, DTO out."""

    _instance = None

    def __init__(self, service: UserService):
        self.service = service

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(UserService.get_instance())

        return cls._instance

    def register(self, dto: RegisterRequest) -> UserDTO:
        """POST /users — register a new account."""
        return self.service.register(dto)

    def register_agent(self, dto: RegisterAgentRequest) -> UserDTO:
        return self.service.register(dto)

    def login(self, dto: LoginRequest) -> LoginResult:
        """POST /users/login — log in and return JWT token."""
        return self.service.login(dto)

    def get_user(self, user_id: uuid.UUID) -> UserDTO:
        """GET /users/{user_id} — one user by id."""
        return self.service.get_user(user_id)

    def list_users(
        self,
        limit: int = 100,
        offset: int = 0
    ) -> list[UserDTO]:
        """GET /users — one page of users."""

        limit = max(1, min(limit, 100))
        offset = max(0, offset)

        return self.service.list_users(limit, offset)

    def upgrade_to_verified(self, user_id: uuid.UUID) -> UserDTO:
        """POST /users/{user_id}/upgrade — admin upgrades an account."""
        return self.service.upgrade_to_verified(user_id)

    def block_user(
        self,
        user_id: uuid.UUID,
        dto: BlockRequest
    ) -> UserDTO:
        """POST /users/{user_id}/block — support blocks an account."""
        return self.service.block_user(user_id, dto)

    def unblock_user(self, user_id: uuid.UUID) -> UserDTO:
        """POST /users/{user_id}/unblock — support unblocks an account."""
        return self.service.unblock_user(user_id)