from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict

import redis

from app.config import settings

logger = logging.getLogger("dataset-api.events")


def publish_event(event_type: str, payload: Dict[str, Any]) -> bool:
    """Empile un evenement JSON dans la liste Redis consommee par alert-service."""
    if not settings.redis_url:
        return False

    message = {
        "event_type": event_type,
        "source": "dataset-api",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    }
    try:
        client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
        client.lpush(settings.redis_event_queue, json.dumps(message, ensure_ascii=False))
        client.close()
        return True
    except redis.RedisError as exc:
        logger.warning("Publication Redis ignoree (%s): %s", event_type, exc)
        return False
