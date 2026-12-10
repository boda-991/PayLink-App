# app/core/events.py
import redis

from app.core.config import settings
from app.core.logger import logger

PAYMENT_EVENTS_STREAM = "payment-events"


class EventPublisher:
    """Publish domain events to Redis Streams."""

    def __init__(self, client=None):
        self._client = client or redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password,
            decode_responses=True,
            socket_connect_timeout=2,
        )

    def publish(self, event_type: str, data: dict) -> str | None:
        fields = {"type": event_type}
        fields.update({key: str(value) for key, value in data.items()})

        try:
            event_id = self._client.xadd(PAYMENT_EVENTS_STREAM, fields)
            logger.info(
                "Event published",
                {"event_type": event_type, "event_id": event_id},
            )
            return event_id
        except redis.RedisError as exc:
            # The payment is already saved. A Redis problem must not
            # change the payment result returned to the customer.
            logger.error(exc, {"event_type": event_type})
            return None


event_publisher = EventPublisher()