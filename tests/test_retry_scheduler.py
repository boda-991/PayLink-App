import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

from app.modules.payments.retries import RetryScheduler

START = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def at(minutes):
    return START + timedelta(minutes=minutes)


def make_payment():
    return SimpleNamespace(payment_id=uuid.uuid4(), created_at=START)


def make_scheduler(answer=False):
    command = Mock()
    command.execute.return_value = answer
    make_command = Mock(return_value=command)
    return RetryScheduler(make_command), command, make_command


def test_nothing_is_asked_before_one_minute():
    scheduler, command, _ = make_scheduler()

    scheduler.run_due([make_payment()], at(0.5))

    assert command.execute.call_count == 0


def test_the_command_is_built_for_the_payment_being_asked():
    scheduler, _, make_command = make_scheduler()
    payment = make_payment()

    scheduler.run_due([payment], at(1))

    make_command.assert_called_once_with(payment)


def test_questions_follow_the_1_5_15_minute_schedule():
    scheduler, command, _ = make_scheduler()
    payment = make_payment()

    scheduler.run_due([payment], at(1))
    assert command.execute.call_count == 1
    scheduler.run_due([payment], at(3))
    assert command.execute.call_count == 1
    scheduler.run_due([payment], at(5))
    assert command.execute.call_count == 2
    scheduler.run_due([payment], at(10))
    assert command.execute.call_count == 2
    scheduler.run_due([payment], at(15))
    assert command.execute.call_count == 3


def test_it_stops_after_three_questions():
    scheduler, command, _ = make_scheduler()
    payment = make_payment()

    for _ in range(6):
        scheduler.run_due([payment], at(60))

    assert command.execute.call_count == 3


def test_a_settled_payment_is_never_asked_again():
    scheduler, command, _ = make_scheduler(answer=True)
    payment = make_payment()

    scheduler.run_due([payment], at(1))
    scheduler.run_due([payment], at(5))
    scheduler.run_due([payment], at(15))

    assert command.execute.call_count == 1