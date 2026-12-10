# app/modules/biller_catalog/router.py
from fastapi import APIRouter, Depends

from app.core.authmiddleware import get_current_user, require_roles
from app.modules.biller_catalog.controller import BillerCatalogController
from app.modules.biller_catalog.schemas import (
    BillerResponse,
    BillerServiceResponse,
)
from app.modules.user.dtos import Role


class BillerCatalogRouter:
    """Routes for the biller catalogue. URLs only — no logic here."""

    _instance = None

    def __init__(self):
        self.router = APIRouter(
            prefix="/billers",
            tags=["Biller Catalog"],
        )
        self.controller = BillerCatalogController.get_instance()
        self._register_routes()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def _register_routes(self):
        # Admin only: create a biller and its first services (FR-6).
        self.router.add_api_route(
            "",
            self.controller.create_biller,
            methods=["POST"],
            response_model=BillerResponse,
            status_code=201,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # Logged-in users see active billers; admins see all (FR-7).
        self.router.add_api_route(
            "",
            self.controller.list_billers,
            methods=["GET"],
            response_model=list[BillerResponse],
        )

        # Register service routes before /{biller_id}.
        self.router.add_api_route(
            "/services/{service_id}",
            self.controller.get_service,
            methods=["GET"],
            response_model=BillerServiceResponse,
            dependencies=[Depends(get_current_user)],
        )

        # Admin only: edit or disable a service (FR-6).
        self.router.add_api_route(
            "/services/{service_id}",
            self.controller.update_service,
            methods=["PATCH"],
            response_model=BillerServiceResponse,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # Logged-in users see an active biller; admins see all.
        self.router.add_api_route(
            "/{biller_id}",
            self.controller.get_biller,
            methods=["GET"],
            response_model=BillerResponse,
        )

        # Admin only: edit or disable a biller (FR-6).
        self.router.add_api_route(
            "/{biller_id}",
            self.controller.update_biller,
            methods=["PATCH"],
            response_model=BillerResponse,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

        # Admin only: add a service to a biller (FR-6).
        self.router.add_api_route(
            "/{biller_id}/services",
            self.controller.create_service,
            methods=["POST"],
            response_model=BillerServiceResponse,
            status_code=201,
            dependencies=[Depends(require_roles(Role.Admin))],
        )

    def get_router(self):
        return self.router