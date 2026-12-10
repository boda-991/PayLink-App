# app/modules/biller_catalog/controller.py
import uuid

from fastapi import Depends

from app.core.authmiddleware import get_current_user
from app.modules.biller_catalog.dtos import BillerDTO, BillerServiceDTO
from app.modules.biller_catalog.schemas import (
    CreateBillerRequest,
    CreateBillerServiceRequest,
    UpdateBillerRequest,
    UpdateBillerServiceRequest,
)
from app.modules.biller_catalog.service import BillerCatalogService
from app.modules.user.dtos import Role, UserDTO


class BillerCatalogController:
    """HTTP layer for the biller catalogue: schema in, DTO out."""

    _instance = None

    def __init__(self, service: BillerCatalogService):
        self.service = service

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(BillerCatalogService.get_instance())
        return cls._instance

    def create_biller(self, dto: CreateBillerRequest) -> BillerDTO:
        """POST /billers — admin adds a biller and its services (FR-6)."""
        return self.service.create_biller(dto)

    def list_billers(
        self,
        current_user: UserDTO = Depends(get_current_user),
    ) -> list[BillerDTO]:
        """GET /billers — users see active billers and services (FR-7).

        Admins also see disabled billers and services so they can
        manage the full catalogue.
        """
        return self.service.list_billers(
            active_only=current_user.role != Role.Admin
        )

    def get_biller(
        self,
        biller_id: uuid.UUID,
        current_user: UserDTO = Depends(get_current_user),
    ) -> BillerDTO:
        """GET /billers/{biller_id} — one biller and its services."""
        return self.service.get_biller(
            biller_id,
            active_only=current_user.role != Role.Admin,
        )

    def update_biller(
        self,
        biller_id: uuid.UUID,
        dto: UpdateBillerRequest,
    ) -> BillerDTO:
        """PATCH /billers/{biller_id} — admin edits or disables it (FR-6)."""
        return self.service.update_biller(biller_id, dto)

    def create_service(
        self,
        biller_id: uuid.UUID,
        dto: CreateBillerServiceRequest,
    ) -> BillerServiceDTO:
        """POST /billers/{biller_id}/services — admin adds a service (FR-6)."""
        return self.service.create_service(biller_id, dto)

    def get_service(self, service_id: uuid.UUID) -> BillerServiceDTO:
        """GET /billers/services/{service_id} — one service and its fields."""
        return self.service.get_service(service_id)

    def update_service(
        self,
        service_id: uuid.UUID,
        dto: UpdateBillerServiceRequest,
    ) -> BillerServiceDTO:
        """PATCH /billers/services/{service_id} — admin edits it (FR-6)."""
        return self.service.update_service(service_id, dto)