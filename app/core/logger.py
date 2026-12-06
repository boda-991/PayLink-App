# app/core/logger.py
import json
import traceback
from contextvars import ContextVar
from datetime import datetime, timezone

# Set by CorrelationIdMiddleware for the duration of each request;
# every log line then carries it automatically.
correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)


class Logger:
    """Singleton JSON logger — one JSON object per line to stdout.

    Same shape as the TypeScript logger, so logs from both stacks
    look identical: {level, message, timestamp, ...metadata}.
    Errors also carry their name and stack trace.
    """

    _instance = None

    def __init__(self):
        if Logger._instance is not None:
            raise RuntimeError("Use Logger.get_instance()")
        Logger._instance = self

    @classmethod
    def get_instance(cls) -> "Logger":
        if cls._instance is None:
            cls()
        return cls._instance

    def log(self, level: str, message, metadata: dict | None = None) -> None:
        payload = {
            "level": level,
            "message": str(message),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        correlation_id = correlation_id_var.get()
        if correlation_id:
            payload["correlationId"] = correlation_id
        if isinstance(message, BaseException):
            payload["name"] = type(message).__name__
            payload["stack"] = "".join(traceback.format_exception(message))
        if metadata:
            payload.update(metadata)
        print(json.dumps(payload), flush=True)

    def error(self, message, metadata: dict | None = None) -> None:
        self.log("error", message, metadata)

    def debug(self, message, metadata: dict | None = None) -> None:
        self.log("debug", message, metadata)

    def info(self, message, metadata: dict | None = None) -> None:
        self.log("info", message, metadata)


logger = Logger.get_instance()