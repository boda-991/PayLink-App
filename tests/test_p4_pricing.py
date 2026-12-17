from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.fees.pricing import FeePolicy, Promotion, Service, quote


@pytest.mark.parametrize(
    ("service", "amount", "fee"),
    [
        (Service.ELECTRICITY, "350", "2.50"),
        (Service.WATER, "350", "2.50"),
        (Service.TOP_UP, "100", "1.50"),
        (Service.TOP_UP, "40", "1.00"),
        (Service.TOP_UP, "67", "1.01"),
        (Service.INTERNET, "200", "2.00"),
        (Service.INTERNET, "200.01", "4.00"),
    ],
)
def test_assigned_rates(service, amount, fee):
    price = quote(
        FeePolicy.defaults(), service, uuid4(), Decimal(amount), datetime.now(UTC)
    )
    assert price.fee == Decimal(fee)
    assert price.total == Decimal(amount) + Decimal(fee)


def test_promotion_window_and_selected_biller():
    start = datetime(2026, 12, 15, tzinfo=UTC)
    end = start + timedelta(days=1)
    biller = uuid4()
    policy = FeePolicy.defaults().model_copy(
        update={"promotion": Promotion(biller_id=biller, starts_at=start, ends_at=end)}
    )
    for biller_id, time, fee in [
        (biller, start - timedelta(seconds=1), "2.50"),
        (biller, start, "0.00"),
        (uuid4(), start, "2.50"),
        (biller, end, "2.50"),
    ]:
        assert quote(
            policy, Service.WATER, biller_id, Decimal(350), time
        ).fee == Decimal(fee)


def test_fee_updates_keep_an_existing_quote_unchanged():
    current = FeePolicy.defaults()
    biller = uuid4()
    at = datetime.now(UTC)
    existing = quote(current, Service.ELECTRICITY, biller, Decimal(350), at)
    changed = FeePolicy.model_validate({**current.model_dump(), "electricity": "3.25"})
    assert quote(changed, Service.ELECTRICITY, biller, Decimal(350), at).fee == Decimal(
        "3.25"
    )
    assert existing.total == Decimal("352.50")


def test_invalid_fee_and_time_are_rejected():
    policy = FeePolicy.defaults()
    with pytest.raises(ValueError):
        FeePolicy.model_validate({**policy.model_dump(), "electricity": "-0.01"})
    with pytest.raises(ValueError):
        quote(policy, Service.WATER, uuid4(), Decimal(350), datetime(2026, 12, 15))
