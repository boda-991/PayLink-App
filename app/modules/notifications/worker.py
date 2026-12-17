import logging
import os
import socket
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID

import psycopg2
import redis

from app.core.config import settings
from app.core.database import Database
from app.core.events import PAYMENT_EVENTS_STREAM
from app.modules.notifications.delivery import (
    ReceiptObserver,
    SimulatedProviders,
    attempt,
    configuration,
)

GROUP = "paylink-notifications"
logger = logging.getLogger(__name__)


class NotificationWorker:
    def __init__(
        self, client, database, observer, providers, consumer: str, interval: timedelta
    ):
        self.client = client
        self.database = database
        self.observer = observer
        self.providers = providers
        self.consumer = consumer
        self.interval = interval
        self.claim_cursor = "0-0"

    @contextmanager
    def transaction(self):
        connection = self.database.get_conn()
        try:
            with connection:
                yield connection
        finally:
            self.database.release_conn(connection)

    def ensure_group(self) -> None:
        try:
            self.client.xgroup_create(PAYMENT_EVENTS_STREAM, GROUP, "0", mkstream=True)
        except redis.ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    def consume_once(self, *, block: int | None = None) -> None:
        self.claim_cursor, pending, _ = self.client.xautoclaim(
            PAYMENT_EVENTS_STREAM,
            GROUP,
            self.consumer,
            60_000,
            self.claim_cursor,
            count=10,
        )
        batches = self.client.xreadgroup(
            GROUP,
            self.consumer,
            {PAYMENT_EVENTS_STREAM: ">"},
            count=10,
            block=None if pending else block,
        )
        for message_id, fields in [
            *pending,
            *(event for _, batch in batches for event in batch),
        ]:
            outcome = fields.get("type")
            if outcome in {"PaymentCompleted", "PaymentFailed"}:
                try:
                    payment_id = UUID(fields["payment_id"])
                except (ValueError, KeyError):
                    logger.warning("Ignoring malformed payment event %s", message_id)
                else:
                    with self.transaction() as connection:
                        self.observer.receive(
                            connection, outcome, payment_id, fields.get("reason")
                        )
            self.client.xack(PAYMENT_EVENTS_STREAM, GROUP, message_id)

    def deliver_once(self) -> bool:
        with self.transaction() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT notification_id, channel, destination, message, attempts
                FROM notifications WHERE state = 'pending' AND due_at <= now()
                ORDER BY due_at, notification_id LIMIT 1 FOR UPDATE SKIP LOCKED
                """
            )
            row = cursor.fetchone()
            if row is None:
                return False
            delivery_id, channel, destination, message, attempts = row

            def send():
                self.providers.send(channel, destination, message, delivery_id)

            result = attempt(send, attempts, datetime.now(UTC), self.interval)
            cursor.execute(
                """
                UPDATE notifications SET attempts = %s, state = %s, due_at = %s, last_error = %s
                WHERE notification_id = %s
                """,
                (
                    result.attempts,
                    result.state,
                    result.due_at,
                    result.last_error,
                    delivery_id,
                ),
            )
        return True


def main():
    logging.basicConfig(level=logging.INFO)
    config = configuration()
    client = redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=5,
    )
    worker = NotificationWorker(
        client,
        Database.get_instance(),
        ReceiptObserver(config, email=os.getenv("P4_EMAIL") == "1"),
        SimulatedProviders({"sms"} if os.getenv("P4_SMS_DOWN") == "1" else set()),
        f"{socket.gethostname()}-{os.getpid()}",
        timedelta(
            seconds=int(os.getenv("P4_RETRY_SECONDS") or config["retry_seconds"])
        ),
    )
    if worker.interval <= timedelta(0):
        raise ValueError("P4_RETRY_SECONDS must be positive")
    ready = False
    while True:
        try:
            for _ in range(10):
                if not worker.deliver_once():
                    break
        except psycopg2.Error:
            logger.exception("Could not process due notifications")
        try:
            if not ready:
                worker.ensure_group()
                ready = True
            worker.consume_once(block=1000)
        except (redis.RedisError, psycopg2.Error):
            logger.exception("Notification event processing will retry")
            ready = False
            time.sleep(2)


if __name__ == "__main__":
    main()
