# app/modules/biller_catalog/dtos.py
import uuid
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CreateInputFieldDTO(BaseModel):
    """One input a customer must provide for a biller service (FR-6).

    For example, ElectroCo can require a meter number and TopUpNet
    can require a phone number.
    """

    field_name: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=100)
    is_required: bool = True
    validation_rule: str | None = None


class InputFieldDTO(BaseModel):
    """A service input field as stored (ERD: service_input_fields)."""

    model_config = ConfigDict(from_attributes=True)

    field_id: uuid.UUID
    service_id: uuid.UUID
    field_name: str
    label: str
    is_required: bool
    validation_rule: str | None = None


class CreateBillerServiceDTO(BaseModel):
    """Input for adding a service to a biller (FR-6).

    Money limits are exact DECIMAL values (BR-15), never floats.
    """

    name: str = Field(min_length=1, max_length=100)
    is_active: bool = True
    min_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    max_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    input_fields: list[CreateInputFieldDTO] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_amount_range(self):
        if self.min_amount > self.max_amount:
            raise ValueError("min_amount cannot be greater than max_amount")
        return self


class BillerServiceDTO(BaseModel):
    """A biller service with the input fields it requires."""

    model_config = ConfigDict(from_attributes=True)

    service_id: uuid.UUID
    biller_id: uuid.UUID
    name: str
    is_active: bool
    min_amount: Decimal
    max_amount: Decimal
    input_fields: list[InputFieldDTO] = Field(default_factory=list)


class CreateBillerDTO(BaseModel):
    """Input for adding a biller and, optionally, its first services (FR-6)."""

    name: str = Field(min_length=1, max_length=100)
    is_active: bool = True
    services: list[CreateBillerServiceDTO] = Field(default_factory=list)


class BillerDTO(BaseModel):
    """A biller with its services, as shown in the catalogue (FR-7)."""

    model_config = ConfigDict(from_attributes=True)

    biller_id: uuid.UUID
    name: str
    is_active: bool
    services: list[BillerServiceDTO] = Field(default_factory=list)


class UpdateBillerDTO(BaseModel):
    """Partial edit of a biller (FR-6).

    Setting is_active to False disables the biller without deleting
    its history.
    """

    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None

    @model_validator(mode="after")
    def check_has_a_change(self):
        if self.name is None and self.is_active is None:
            raise ValueError("at least one field must be provided")
        return self


class UpdateBillerServiceDTO(BaseModel):
    """Partial edit of a biller service (FR-6).

    Setting is_active to False disables the service. When only one
    amount limit is sent, the service layer must compare it with the
    limit already stored in the database.
    """

    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None
    min_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=18, decimal_places=2
    )
    max_amount: Decimal | None = Field(
        default=None, gt=0, max_digits=18, decimal_places=2
    )

    @model_validator(mode="after")
    def check_update(self):
        if (
            self.name is None
            and self.is_active is None
            and self.min_amount is None
            and self.max_amount is None
        ):
            raise ValueError("at least one field must be provided")
        if (
            self.min_amount is not None
            and self.max_amount is not None
            and self.min_amount > self.max_amount
        ):
            raise ValueError("min_amount cannot be greater than max_amount")
        return self