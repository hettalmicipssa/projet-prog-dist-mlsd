import json
import logging
import threading
import time
from typing import Dict, List

import redis
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import AuditEvent

logger = logging.getLogger("alert-service.consumer")


def format_event_message(event_type: str, payload: Dict) -> str:
    if event_type == "DATASET_UPLOADED":
        return f"Dataset '{payload.get('name', '?')}' ajoute ({payload.get('n_rows', '?')} lignes, {payload.get('task_type', '?')})."
    if event_type == "DATASET_DELETED":
        return f"Dataset '{payload.get('name', '?')}' supprime."
    if event_type == "EVALUATION_STARTED":
        return f"Evaluation lancee sur '{payload.get('dataset_name', '?')}' avec {payload.get('algorithm', '?')}."
    if event_type == "EVALUATION_COMPLETED":
        metric = payload.get("primary_metric", "score")
        score = payload.get("primary_score")
        score_txt = f"{score:.4f}" if isinstance(score, (int, float)) else str(score)
        return (
            f"Evaluation terminee sur '{payload.get('dataset_name', '?')}' "
            f"({payload.get('algorithm', '?')}) : {metric} = {score_txt}."
        )
    if event_type == "LOW_PERFORMANCE_ALERT":
        return payload.get("message") or f"Alerte performance sur '{payload.get('dataset_name', '?')}'."
    return f"Evenement {event_type} recu."


def process_raw_event(raw_data: str, db: Session) -> List[AuditEvent]:
    """Decode un message JSON Redis, l'enregistre et genere une alerte si le score est sous le seuil."""
    try:
        data = json.loads(raw_data)
    except json.JSONDecodeError:
        logger.warning("Message Redis invalide (JSON illisible) ignore.")
        return []

    event_type = str(data.get("event_type", "UNKNOWN")).strip() or "UNKNOWN"
    source = str(data.get("source", "unknown")).strip() or "unknown"
    payload = data.get("payload")
    if not isinstance(payload, dict):
        payload = {"raw": payload}

    severity = "alert" if event_type == "LOW_PERFORMANCE_ALERT" else "info"
    if event_type == "DATASET_DELETED":
        severity = "warning"

    created: List[AuditEvent] = []
    main_ev = AuditEvent(
        event_type=event_type,
        severity=severity,
        source=source,
        message=format_event_message(event_type, payload),
        payload_json=json.dumps(payload, ensure_ascii=False),
    )
    db.add(main_ev)
    created.append(main_ev)

    if event_type == "EVALUATION_COMPLETED":
        score = payload.get("primary_score")
        if isinstance(score, (int, float)) and float(score) < settings.score_threshold:
            metric = payload.get("primary_metric", "score")
            ds_name = payload.get("dataset_name", "?")
            algo = payload.get("algorithm", "?")
            alert_payload = {
                **payload,
                "threshold": settings.score_threshold,
            }
            alert_ev = AuditEvent(
                event_type="LOW_PERFORMANCE_ALERT",
                severity="alert",
                source="alert-service",
                message=(
                    f"Sous-performance detectee sur '{ds_name}' ({algo}) : "
                    f"{metric} = {float(score):.4f} < seuil {settings.score_threshold:.2f}."
                ),
                payload_json=json.dumps(alert_payload, ensure_ascii=False),
            )
            db.add(alert_ev)
            created.append(alert_ev)

    db.commit()
    for ev in created:
        db.refresh(ev)
    return created


class RedisEventWorker:
    def __init__(self):
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False

    def start(self):
        if not settings.redis_url:
            logger.info("REDIS_URL non defini : worker Redis desactive.")
            return
        self._thread = threading.Thread(target=self._run, name="redis-consumer", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4)

    def _run(self):
        logger.info("Demarrage du consumer Redis sur la file '%s'", settings.redis_event_queue)
        client = None
        while not self._stop.is_set():
            try:
                if client is None:
                    client = redis.Redis.from_url(
                        settings.redis_url,
                        decode_responses=True,
                        socket_connect_timeout=3,
                        socket_timeout=5,
                    )
                    client.ping()
                    self.connected = True
                    logger.info("Connecte a Redis.")

                item = client.brpop(settings.redis_event_queue, timeout=2)
                if not item:
                    continue

                _, raw_payload = item
                db = SessionLocal()
                try:
                    events = process_raw_event(raw_payload, db)
                    if events:
                        client.lpush(settings.redis_archive_list, raw_payload)
                        client.ltrim(settings.redis_archive_list, 0, 199)
                finally:
                    db.close()
            except redis.RedisError as exc:
                self.connected = False
                client = None
                logger.warning("Erreur connexion Redis (%s), nouvelle tentative dans 3s...", exc)
                time.sleep(3)
            except Exception:
                logger.exception("Erreur inattendue dans le consumer Redis")
                time.sleep(1)
