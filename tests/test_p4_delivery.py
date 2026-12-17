from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.fees.commission import commission_value
from app.modules.notifications.delivery import SimulatedProviders, attempt


def test_sms_fails_four_times_and_push_can_deliver():
    providers = SimulatedProviders({"sms"})
    now = datetime.now(UTC)
    delivery = uuid4()

    def sms():
        providers.send("sms", "number", "receipt", delivery)

    for count in range(4):
        result = attempt(sms, count, now, timedelta(seconds=2))
        assert result.attempts == count + 1
        assert result.last_error == "Simulated sms outage"
        if count < 3:
            assert result.state == "pending"
            assert result.due_at == now + timedelta(seconds=2)
        else:
            assert result.state == "undelivered"
        if count == 0:
            push = attempt(
                lambda: providers.send("push", "customer", "receipt", uuid4()),
                0,
                now,
                timedelta(seconds=2),
            )
            assert push.state == "delivered"
        now = result.due_at


def test_success_after_initial_failure_is_final():
    result = attempt(lambda: None, 1, datetime.now(UTC), timedelta(seconds=1))
    assert (result.state, result.attempts, result.last_error) == ("delivered", 2, None)


@pytest.mark.parametrize(
    ("fee", "commission"), [("2.50", "1.00"), ("0.00", "0.00"), ("1.01", "0.40")]
)
def test_agent_commission_value(fee, commission):
    assert commission_value(Decimal(fee), Decimal("0.40")) == Decimal(commission)
