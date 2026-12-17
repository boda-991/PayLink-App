# app/modules/user/router.py

from fastapi import APIRouter, Depends

from app.core.authmiddleware import require_roles
from app.modules.user.controller import UserController
from app.modules.user.dtos import Role
from app.modules.user.schemas import LoginResponse, UserResponse


class UserRouter:
    """Routes for the user module."""

    _instance = None

    def __init__(self):
        self.router = APIRouter(
            prefix="/users",
            tags=["Users"]
        )

        self.controller = UserController.get_instance()

        self._register_routes()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()

        return cls._instance

    def _register_routes(self):

        # Public: Register.
        self.router.add_api_route(
            "",
            self.controller.register,
            methods=["POST"],
            response_model=UserResponse,
            status_code=201,
        )

        self.router.add_api_route(
            "/agents",
            self.controller.register_agent,
            methods=["POST"],
            response_model=UserResponse,
            status_code=201,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # Public: Login.
        self.router.add_api_route(
            "/login",
            self.controller.login,
            methods=["POST"],
            response_model=LoginResponse,
        )

        # Admin only: List users.
        self.router.add_api_route(
            "",
            self.controller.list_users,
            methods=["GET"],
            response_model=list[UserResponse],
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # Admin only: Get user by ID.
        self.router.add_api_route(
            "/{user_id}",
            self.controller.get_user,
            methods=["GET"],
            response_model=UserResponse,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # Admin only: Upgrade verification.
        self.router.add_api_route(
            "/{user_id}/upgrade",
            self.controller.upgrade_to_verified,
            methods=["POST"],
            response_model=UserResponse,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # SupportEmployee only: Block account.
        self.router.add_api_route(
            "/{user_id}/block",
            self.controller.block_user,
            methods=["POST"],
            response_model=UserResponse,
            dependencies=[Depends(require_roles(Role.SupportEmployee))],
        )

        # SupportEmployee only: Unblock account.
        self.router.add_api_route(
            "/{user_id}/unblock",
            self.controller.unblock_user,
            methods=["POST"],
            response_model=UserResponse,
            dependencies=[Depends(require_roles(Role.SupportEmployee))],
        )

    def get_router(self):
        return self.router