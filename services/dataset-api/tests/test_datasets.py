import os

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi.testclient import TestClient
import pytest

from app.config import settings
from app.database import Base, engine
from app.main import app


@pytest.fixture(autouse=True)
def clean_db(tmp_path):
    settings.data_dir = str(tmp_path)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


def test_health():
    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


def test_upload_preview_and_delete_dataset():
    csv_lines = ["x1,x2,label"] + [f"{i},{i*2},{i%2}" for i in range(15)]
    csv_bytes = "\n".join(csv_lines).encode("utf-8")

    with TestClient(app) as client:
        resp = client.post(
            "/api/datasets",
            data={
                "name": "test_binary",
                "target_column": "label",
                "task_type": "classification",
                "description": "mini jeu de test",
            },
            files={"file": ("sample.csv", csv_bytes, "text/csv")},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["name"] == "test_binary"
        assert body["n_rows"] == 15
        assert body["n_cols"] == 3

        ds_id = body["id"]
        preview = client.get(f"/api/datasets/{ds_id}/preview?limit=5")
        assert preview.status_code == 200
        assert len(preview.json()["rows"]) == 5

        deleted = client.delete(f"/api/datasets/{ds_id}")
        assert deleted.status_code == 204

        missing = client.get(f"/api/datasets/{ds_id}")
        assert missing.status_code == 404


def test_seed_datasets_is_idempotent():
    with TestClient(app) as client:
        r1 = client.post("/api/datasets/seed")
        assert r1.status_code == 200
        assert len(r1.json()) == 3

        r2 = client.post("/api/datasets/seed")
        assert r2.status_code == 200
        assert len(r2.json()) == 3
