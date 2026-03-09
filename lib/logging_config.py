from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        obj: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in (
            "method",
            "path",
            "status",
            "latency_ms",
            "model",
            "usd_charged",
            "auth_method",
            "upstream_latency_ms",
            "provider",
        ):
            if hasattr(record, key):
                obj[key] = getattr(record, key)
        return json.dumps(obj, separators=(",", ":"))


def setup() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())
    logging.root.handlers = [handler]
    logging.root.setLevel(logging.INFO)
