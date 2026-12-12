# app/modules/biller_catalog/schemas.py
from pydantic import ConfigDict

from app.modules.biller_catalog.dtos import (
    BillerDTO,
    BillerServiceDTO,
    CreateBillerDTO,
    CreateBillerServiceDTO,
    InputFieldDTO,
    UpdateBillerDTO,
    UpdateBillerServiceDTO,
)


class CreateBillerRequest(CreateBillerDTO):
    """POST /billers request body."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "ElectroCo",
                "is_active": True,
                "services": [
                    {
                        "name": "Electricity Bill",
                        "is_active": True,
                        "min_amount": "5.00",
                        "max_amount": "10000.00",
                        "input_fields": [
                            {
                                "field_name": "meter_number",
                                "label": "Meter Number",
                                "is_required": True,
                                "validation_rule": "^[0-9]{10}$",
                            }
                        ],
                    }
                ],
            }
        }
    )


class CreateBillerServiceRequest(CreateBillerServiceDTO):
    """POST /billers/{biller_id}/services request body."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Electricity Bill",
                "is_active": True,
                "min_amount": "5.00",
                "max_amount": "10000.00",
                "input_fields": [
                    {
                        "field_name": "meter_number",
                        "label": "Meter Number",
                        "is_required": True,
                        "validation_rule": "^[0-9]{10}$",
                    }
                ],
            }
        }
    )


class UpdateBillerRequest(UpdateBillerDTO):
    """PATCH /billers/{biller_id} request body."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "ElectroCo",
                "is_active": True,
            }
        }
    )


class UpdateBillerServiceRequest(UpdateBillerServiceDTO):
    """PATCH /billers/services/{service_id} request body."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Electricity Bill",
                "is_active": True,
                "min_amount": "5.00",
                "max_amount": "10000.00",
            }
        }
    )


class InputFieldResponse(InputFieldDTO):
    """One required input field in an API response."""


class BillerServiceResponse(BillerServiceDTO):
    """One biller service in an API response."""


class BillerResponse(BillerDTO):
    """One biller with its services in an API response."""