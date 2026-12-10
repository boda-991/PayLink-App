# app/modules/biller_catalog/service.py
import uuid

import psycopg2.errors

from app.core.errors import AppError
from app.core.logger import logger
from app.modules.biller_catalog.dtos import (
    BillerDTO,
    BillerServiceDTO,
    CreateBillerDTO,
    CreateBillerServiceDTO,
    UpdateBillerDTO,
    UpdateBillerServiceDTO,
)
from app.modules.biller_catalog.repository import BillerCatalogRepository


class BillerNotFoundError(AppError):
    """Raised when the requested biller does not exist."""

    def __init__(self):
        super().__init__("Biller not found", status_code=404)


class BillerServiceNotFoundError(AppError):
    """Raised when the requested biller service does not exist."""

    def __init__(self):
        super().__init__("Biller service not found", status_code=404)


class CatalogConflictError(AppError):
    """Raised when a biller, service, or input field already exists."""

    def __init__(self, message: str):
        super().__init__(message, status_code=409)


class InvalidCatalogDataError(AppError):
    """Raised when catalog data breaks a business rule."""

    def __init__(self, message: str):
        super().__init__(message, status_code=422)


class BillerCatalogService:
    """Business rules for the biller catalogue. No SQL, no HTTP."""

    _instance = None

    def __init__(self, repository: BillerCatalogRepository):
        self.repository = repository

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls(BillerCatalogRepository.get_instance())
        return cls._instance

    def _check_input_fields(self, dto: CreateBillerServiceDTO) -> None:
        """Reject repeated input field names inside one service."""
        field_names = [field.field_name for field in dto.input_fields]
        if len(field_names) != len(set(field_names)):
            raise InvalidCatalogDataError(
                "Input field names must be unique inside a service"
            )

    def create_biller(self, dto: CreateBillerDTO) -> BillerDTO:
        """Create a biller and its first services (FR-6)."""
        service_names = [service.name for service in dto.services]
        if len(service_names) != len(set(service_names)):
            raise InvalidCatalogDataError(
                "Service names must be unique inside a biller"
            )

        for service in dto.services:
            self._check_input_fields(service)

        try:
            biller = self.repository.create_biller(dto)
        except psycopg2.errors.UniqueViolation:
            raise CatalogConflictError(
                "A biller, service, or input field with this name already exists"
            ) from None

        logger.info("Biller created", {"billerId": str(biller.biller_id)})
        return biller

    def list_billers(self, active_only: bool = False) -> list[BillerDTO]:
        """Return the catalogue (FR-7 uses active_only=True)."""
        return self.repository.list_billers(active_only=active_only)

    def get_biller(
        self,
        biller_id: uuid.UUID,
        active_only: bool = False,
    ) -> BillerDTO:
        """Return one biller, or raise BillerNotFoundError."""
        biller = self.repository.get_biller(
            biller_id,
            active_only=active_only,
        )
        if biller is None:
            raise BillerNotFoundError()
        return biller

    def update_biller(
        self,
        biller_id: uuid.UUID,
        dto: UpdateBillerDTO,
    ) -> BillerDTO:
        """Edit or disable a biller (FR-6)."""
        try:
            biller = self.repository.update_biller(biller_id, dto)
        except psycopg2.errors.UniqueViolation:
            raise CatalogConflictError(
                "A biller with this name already exists"
            ) from None

        if biller is None:
            raise BillerNotFoundError()

        logger.info("Biller updated", {"billerId": str(biller_id)})
        return biller

    def create_service(
        self,
        biller_id: uuid.UUID,
        dto: CreateBillerServiceDTO,
    ) -> BillerServiceDTO:
        """Add a service to an existing biller (FR-6)."""
        self.get_biller(biller_id)
        self._check_input_fields(dto)

        try:
            service = self.repository.create_service(biller_id, dto)
        except psycopg2.errors.UniqueViolation:
            raise CatalogConflictError(
                "A service or input field with this name already exists"
            ) from None

        logger.info(
            "Biller service created",
            {
                "billerId": str(biller_id),
                "serviceId": str(service.service_id),
            },
        )
        return service

    def get_service(self, service_id: uuid.UUID) -> BillerServiceDTO:
        """Return one service, or raise BillerServiceNotFoundError."""
        service = self.repository.get_service(service_id)
        if service is None:
            raise BillerServiceNotFoundError()
        return service

    def update_service(
        self,
        service_id: uuid.UUID,
        dto: UpdateBillerServiceDTO,
    ) -> BillerServiceDTO:
        """Edit or disable a service and keep its amount range valid (FR-6)."""
        current = self.get_service(service_id)

        min_amount = (
            dto.min_amount if dto.min_amount is not None else current.min_amount
        )
        max_amount = (
            dto.max_amount if dto.max_amount is not None else current.max_amount
        )
        if min_amount > max_amount:
            raise InvalidCatalogDataError(
                "min_amount cannot be greater than max_amount"
            )

        try:
            service = self.repository.update_service(service_id, dto)
        except psycopg2.errors.UniqueViolation:
            raise CatalogConflictError(
                "A service with this name already exists for this biller"
            ) from None

        if service is None:
            raise BillerServiceNotFoundError()

        logger.info(
            "Biller service updated",
            {"serviceId": str(service_id)},
        )
        return service