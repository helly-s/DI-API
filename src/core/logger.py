import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from src.core.context import request_id_var


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Inject request_id from context var; explicit extra fields override it below.
        rid = request_id_var.get("")
        if rid:
            payload["request_id"] = rid
        for key, value in record.__dict__.items():
            if key not in logging.LogRecord.__dict__ and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


class AppLogger:

    _configured: bool = False

    @classmethod
    def configure(cls, level: str = "INFO") -> None:
        if cls._configured:
            return
        root = logging.getLogger()
        root.setLevel(getattr(logging, level.upper(), logging.INFO))
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(_JsonFormatter())
        root.handlers.clear()
        root.addHandler(handler)
        cls._configured = True

    @staticmethod
    def get(name: str) -> logging.Logger:
        return logging.getLogger(name)
