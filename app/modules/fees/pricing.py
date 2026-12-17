import tomllib
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Protocol
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    model_validator,
)
from pydantic_core import PydanticCustomError

PENNY = Decimal("0.01")


def exact(value):
    if isinstance(value, (float, bool)):
        raise PydanticCustomError(
            "exact_decimal", "Use a decimal string or integer for an exact value"
        )
    return value


Money = Annotated[
    Decimal, BeforeValidator(exact), Field(ge=0, max_digits=18, decimal_places=2)
]
Rate = Annotated[Decimal, BeforeValidator(exact), Field(ge=0, le=1, decimal_places=6)]


class Service(StrEnum):
    ELECTRICITY = "electricity"
    WATER = "water"
    TOP_UP = "mobile_top_up"
    INTERNET = "internet"


class Promotion(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    biller_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def ordered(self):
        if self.starts_at >= self.ends_at:
            raise ValueError("Promotion must end after it starts")
        return self


class FeePolicy(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    electricity: Money
    water: Money
    mobile_rate: Rate
    mobile_minimum: Money
    internet_threshold: Money
    internet_lower: Money
    internet_upper: Money
    commission_rate: Rate
    promotion: Promotion | None = None

    @model_validator(mode="after")
    def tiers(self):
        if self.internet_threshold <= 0 or self.internet_lower > self.internet_upper:
            raise ValueError("Invalid internet tiers")
        return self

    @classmethod
    def defaults(cls):
        with Path(__file__).with_name("defaults.toml").open("rb") as config:
            return cls.model_validate(tomllib.load(config))


class Strategy(Protocol):
    def fee(self, amount: Decimal) -> Decimal: ...


@dataclass(frozen=True)
class Fixed:
    value: Decimal

    def fee(self, amount: Decimal) -> Decimal:
        return self.value


@dataclass(frozen=True)
class Percentage:
    rate: Decimal
    minimum: Decimal

    def fee(self, amount: Decimal) -> Decimal:
        return max(amount * self.rate, self.minimum)


@dataclass(frozen=True)
class Tiered:
    threshold: Decimal
    lower: Decimal
    upper: Decimal

    def fee(self, amount: Decimal) -> Decimal:
        return self.lower if amount <= self.threshold else self.upper


@dataclass(frozen=True)
class Promotional:
    def fee(self, amount: Decimal) -> Decimal:
        return Decimal(0)


@dataclass(frozen=True)
class FeeQuote:
    amount: Decimal
    fee: Decimal
    commission_rate: Decimal

    @property
    def total(self) -> Decimal:
        return self.amount + self.fee


def quote(
    policy: FeePolicy,
    service: Service,
    biller_id: UUID | None,
    amount: Decimal,
    initiated_at: datetime,
) -> FeeQuote:
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
        raise ValueError("Amount must be a positive Decimal")
    if amount != amount.quantize(PENNY) or initiated_at.utcoffset() is None:
        raise ValueError("Use EGP cents and a timezone-aware initiation time")
    strategies = {
        Service.ELECTRICITY: Fixed(policy.electricity),
        Service.WATER: Fixed(policy.water),
        Service.TOP_UP: Percentage(policy.mobile_rate, policy.mobile_minimum),
        Service.INTERNET: Tiered(
            policy.internet_threshold, policy.internet_lower, policy.internet_upper
        ),
    }
    strategy: Strategy = strategies[service]
    promotion = policy.promotion
    if (
        promotion
        and promotion.biller_id == biller_id
        and promotion.starts_at <= initiated_at < promotion.ends_at
    ):
        strategy = Promotional()
    return FeeQuote(
        amount,
        strategy.fee(amount).quantize(PENNY, rounding=ROUND_HALF_UP),
        policy.commission_rate,
    )
