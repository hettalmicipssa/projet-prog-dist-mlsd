from contextlib import asynccontextmanager
from datetime import datetime
import json
import logging
from typing import Any, Dict, List

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.consumer import RedisEventWorker
from app.database import Base, engine, get_db, wait_for_db
from app.models import AuditEvent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

worker = RedisEventWorker()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    wait_for_db()
    Base.metadata.create_all(bind=engine)
    worker.start()
    yield
    worker.stop()


app = FastAPI(title="MLBench Alert Service", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class EventOut(BaseModel):
    id: int
    event_type: str
    severity: str
    source: str
    message: str
    payload: Dict[str, Any]
    created_at: datetime

    @classmethod
    def from_orm_row(cls, row: AuditEvent) -> "EventOut":
        return cls(
            id=row.id,
            event_type=row.event_type,
            severity=row.severity,
            source=row.source,
            message=row.message,
            payload=json.loads(row.payload_json or "{}"),
            created_at=row.created_at,
        )


@app.get("/events/health")
def health():
    return {
        "status": "ok",
        "service": "alert-service",
        "redis_connected": worker.connected,
        "queue": settings.redis_event_queue,
    }


@app.get("/events", response_model=List[EventOut])
def list_events(severity: str | None = None, limit: int = 50, db: Session = Depends(get_db)):
    capped = max(1, min(limit, 200))
    query = db.query(AuditEvent)
    if severity:
        query = query.filter(AuditEvent.severity == severity)
    rows = query.order_by(AuditEvent.id.desc()).limit(capped).all()
    return [EventOut.from_orm_row(r) for r in rows]


@app.get("/events/alerts", response_model=List[EventOut])
def list_alerts(limit: int = 50, db: Session = Depends(get_db)):
    capped = max(1, min(limit, 200))
    rows = (
        db.query(AuditEvent)
        .filter(AuditEvent.severity == "alert")
        .order_by(AuditEvent.id.desc())
        .limit(capped)
        .all()
    )
    return [EventOut.from_orm_row(r) for r in rows]


@app.get("/events/stats")
def event_stats(db: Session = Depends(get_db)):
    by_type = dict(
        db.query(AuditEvent.event_type, func.count(AuditEvent.id))
        .group_by(AuditEvent.event_type)
        .all()
    )
    by_severity = dict(
        db.query(AuditEvent.severity, func.count(AuditEvent.id))
        .group_by(AuditEvent.severity)
        .all()
    )
    total = sum(by_type.values())
    return {
        "total": total,
        "by_type": by_type,
        "by_severity": by_severity,
        "score_threshold": settings.score_threshold,
        "redis_connected": worker.connected,
    }
