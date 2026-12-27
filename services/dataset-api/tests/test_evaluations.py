import json
import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi.testclient import TestClient
import pytest

from app import events, grpc_client
from app.config import settings
from app.database import Base, engine
from app.main import app


@pytest.fixture(autouse=True)
def clean_db(tmp_path):
    settings.data_dir = str(tmp_path)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def test_run_evaluation_and_download_report(monkeypatch):
    published = []

    def fake_publish(event_type, payload):
        published.append((event_type, payload))
        return True

    def fake_evaluate_model(**kwargs):
        assert kwargs["algorithm"] == "random_forest"
        return {
            "algorithm": "random_forest",
            "task_type": "classification",
            "primary_metric": "f1_score",
            "primary_score": 0.96,
            "metrics": {"accuracy": 0.96, "precision": 0.96, "recall": 0.96, "f1_score": 0.96},
            "confusion_matrix_json": json.dumps([[10, 0], [1, 9]]),
            "labels_json": json.dumps(["A", "B"]),
            "train_samples": 120,
            "test_samples": 30,
            "duration_ms": 42.5,
        }

    monkeypatch.setattr(events, "publish_event", fake_publish)
    monkeypatch.setattr(grpc_client, "evaluate_model", fake_evaluate_model)

    with TestClient(app) as client:
        seeded = client.post("/api/datasets/seed").json()
        iris = next(d for d in seeded if d["name"] == "iris_benchmark")

        resp = client.post(
            "/api/evaluations",
            json={
                "dataset_id": iris["id"],
                "algorithm": "random_forest",
                "test_size": 0.2,
                "random_state": 42,
            },
        )
        assert resp.status_code == 201
        ev = resp.json()
        assert ev["primary_score"] == 0.96
        assert ev["has_report"] is True

        event_types = [t for t, _ in published]
        assert "DATASET_UPLOADED" in event_types
        assert "EVALUATION_STARTED" in event_types
        assert "EVALUATION_COMPLETED" in event_types

        report_resp = client.get(f"/api/evaluations/{ev['id']}/report")
        assert report_resp.status_code == 200
        report = report_resp.json()
        assert report["results"]["primary_score"] == 0.96
        assert report["dataset"]["name"] == "iris_benchmark"
