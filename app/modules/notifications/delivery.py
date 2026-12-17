import logging
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID

logger = logging.getLogger(__name__)
CHANNELS = ("sms", "push", "email")


def configuration() -> dict:
    with Path(__file__).with_name("templates.toml").open("rb") as source:
        return tomllib.load(source)


class Unavailable(Exception):
    """A simulated delivery provider could not send the notification."""


@dataclass(frozen=True)
class Result:
    attempts: int
    state: str
    due_at: datetime
    last_error: str | None = None


def attempt(
    send: Callable[[], None], attempts: int, now: datetime, delay: timedelta
) -> Result:
    if delay <= timedelta(0) or not 0 <= attempts < 4:
        raise ValueError("Invalid notification retry state")
    attempts += 1
    try:
        send()
    except Unavailable as exc:
        if attempts == 4:
            return Result(attempts, "undelivered", now, str(exc))
        return Result(attempts, "pending", now + delay, str(exc))
    return Result(attempts, "delivered", now)


class SimulatedProviders:
    def __init__(self, unavailable: set[str] | None = None):
        self.unavailable = unavailable or set()

    def send(
        self, channel: str, destination: str, message: str, delivery_id: UUID
    ) -> None:
        if channel in self.unavailable:
            raise Unavailable(f"Simulated {channel} outage")
        logger.info("Simulated %s delivery %s", channel, delivery_id)


class ReceiptObserver:
    """Look up the committed payment and persist one delivery per selected channel."""

    def __init__(self, templates: Mapping, *, email: bool = False):
        self.templates = templates
        self.channels = CHANNELS if email else CHANNELS[:2]

    def receive(
        self, connection, outcome: str, payment_id: UUID, reason: str | None
    ) -> None:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT p.payment_reference, p.amount + p.fee, p.status,
                       u.phone_number, u.user_id, u.email
                FROM payments p JOIN users u ON p.customer_id = u.user_id
                WHERE p.payment_id = %s
                """,
                (payment_id,),
            )
            payment = cursor.fetchone()
            if payment is None:
                return
            reference, total, status, sms, push, email = payment
            if outcome == "PaymentCompleted" and status == "completed":
                message = self.templates["completed"].format(
                    reference=reference, total=total
                )
            elif outcome == "PaymentFailed" and status in {"failed", "refunded"}:
                message = self.templates["failed"].format(
                    reference=reference,
                    total=total,
                    reason=reason or self.templates["default_failure"],
                )
            else:
                return
            destinations = {"sms": sms, "push": str(push), "email": email}
            cursor.executemany(
                """
                INSERT INTO notifications (payment_id, outcome, channel, destination, message)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (payment_id, outcome, channel) DO NOTHING
                """,
                [
                    (payment_id, outcome, channel, destinations[channel], message)
                    for channel in self.channels
                ],
            )
