from datetime import timedelta
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
import redis

from app.core.events import PAYMENT_EVENTS_STREAM
from app.modules.notifications.delivery import (
    ReceiptObserver,
    SimulatedProviders,
    configuration,
)
from app.modules.notifications.worker import GROUP, NotificationWorker


def make_worker():
    client = Mock()
    database = Mock()
    connection = MagicMock()
    database.get_conn.return_value = connection
    worker = NotificationWorker(
        client, database, Mock(), SimulatedProviders(), "p4-test", timedelta(seconds=5)
    )
    return worker, client, database, connection


def test_pending_reclaim_acknowledges_only_after_durable_receipt():
    worker, client, database, connection = make_worker()
    payment_id = uuid4()
    fields = {"type": "PaymentCompleted", "payment_id": str(payment_id)}
    client.xautoclaim.return_value = ("2-0", [("1-0", fields)], [])
    client.xreadgroup.return_value = []

    worker.observer.receive.side_effect = RuntimeError("database failure")
    with pytest.raises(RuntimeError):
        worker.consume_once()
    client.xack.assert_not_called()

    worker.observer.receive.side_effect = None

    def ack(*args):
        assert connection.__exit__.call_count == 2
        assert database.release_conn.call_count == 2

    client.xack.side_effect = ack
    worker.consume_once()
    worker.observer.receive.assert_called_with(
        connection, "PaymentCompleted", payment_id, None
    )
    client.xack.assert_called_once_with(PAYMENT_EVENTS_STREAM, GROUP, "1-0")
    assert worker.claim_cursor == "2-0"


def test_duplicates_and_malformed_messages_can_share_the_stream():
    worker, client, _, _ = make_worker()
    client.xgroup_create.side_effect = redis.ResponseError("BUSYGROUP duplicate")
    worker.ensure_group()
    client.xautoclaim.return_value = ("0-0", [], [])
    client.xreadgroup.return_value = [
        (
            PAYMENT_EVENTS_STREAM,
            [
                ("1-0", {"type": "PaymentCompleted", "payment_id": "invalid"}),
                ("2-0", {"type": "PaymentRefunded"}),
            ],
        )
    ]
    worker.consume_once()
    worker.observer.receive.assert_not_called()
    assert client.xack.call_count == 2


def test_failed_receipt_template_preserves_the_biller_reason():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (
        "PAY-REF",
        352.50,
        "refunded",
        "sms",
        uuid4(),
        "p4@example.com",
    )
    observer = ReceiptObserver(configuration(), email=True)
    observer.receive(connection, "PaymentFailed", uuid4(), "Service unavailable.")
    receipts = cursor.executemany.call_args.args[1]
    assert [row[2] for row in receipts] == ["sms", "push", "email"]
    assert all(
        "PAY-REF" in row[-1] and "Service unavailable." in row[-1] for row in receipts
    )


def test_worker_persists_a_delivery_outcome_and_stops_when_queue_is_empty():
    worker, _, _, connection = make_worker()
    cursor = connection.cursor.return_value.__enter__.return_value
    delivery = uuid4()
    cursor.fetchone.side_effect = [(delivery, "sms", "number", "message", 0), None]
    assert worker.deliver_once()
    params = cursor.execute.call_args.args[1]
    assert params[:2] == (1, "delivered")
    assert params[-1] == delivery
    assert not worker.deliver_once()
