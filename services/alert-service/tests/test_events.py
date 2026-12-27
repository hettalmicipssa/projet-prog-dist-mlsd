import json
import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["REDIS_URL"] = ""

from fastapi.testclient import TestClient
import pytest

from app.consumer import process_raw_event
from app.database import Base, SessionLocal, engine
from app.main import app


@pytest.fixture(autouse=True)
def clean_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def test_process_events_and_trigger_low_score_alert():
    db = SessionLocal()
    try:
        ev_upload = json.dumps({
            "event_type": "DATASET_UPLOADED",
            "source": "dataset-api",
            "payload": {"dataset_id": 1, "name": "iris_benchmark", "task_type": "classification", "n_rows": 150},
        })
        created_1 = process_raw_event(ev_upload, db)
        assert len(created_1) == 1
        assert created_1[0].severity == "info"

        ev_good = json.dumps({
            "event_type": "EVALUATION_COMPLETED",
            "source": "dataset-api",
            "payload": {"dataset_name": "iris_benchmark", "algorithm": "random_forest", "primary_metric": "f1_score", "primary_score": 0.95},
        })
        created_2 = process_raw_event(ev_good, db)
        assert len(created_2) == 1

        ev_low = json.dumps({
            "event_type": "EVALUATION_COMPLETED",
            "source": "dataset-api",
            "payload": {"dataset_name": "telecom_churn_noisy", "algorithm": "knn", "primary_metric": "f1_score", "primary_score": 0.61},
        })
        created_3 = process_raw_event(ev_low, db)
        assert len(created_3) == 2
        assert created_3[1].event_type == "LOW_PERFORMANCE_ALERT"
        assert created_3[1].severity == "alert"
    finally:
        db.close()

    with TestClient(app) as client:
        all_events = client.get("/events").json()
        assert len(all_events) == 4

        alerts = client.get("/events/alerts").json()
        assert len(alerts) == 1
        assert alerts[0]["event_type"] == "LOW_PERFORMANCE_ALERT"

        stats = client.get("/events/stats").json()
        assert stats["total"] == 4
        assert stats["by_severity"]["alert"] == 1
