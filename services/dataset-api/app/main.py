from contextlib import asynccontextmanager
import json
from pathlib import Path
from typing import List

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session, joinedload

from app import events, grpc_client
from app.config import settings
from app.database import Base, engine, get_db, wait_for_db
from app.models import Dataset, Evaluation
from app.sample_data import get_sample_datasets
from app.schemas import AlgorithmOut, DatasetOut, DatasetPreview, EvaluationCreate, EvaluationOut
from app.storage import (
    delete_file_if_exists,
    ensure_dirs,
    parse_and_validate_csv,
    read_dataset_bytes,
    read_dataset_preview,
    save_dataset_file,
    save_report_file,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_dirs(settings.data_dir)
    wait_for_db()
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="MLBench Dataset API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "dataset-api"}


@app.get("/api/algorithms", response_model=List[AlgorithmOut])
def get_algorithms():
    try:
        return grpc_client.list_algorithms()
    except grpc_client.EvalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.get("/api/datasets", response_model=List[DatasetOut])
def list_datasets(db: Session = Depends(get_db)):
    rows = db.query(Dataset).order_by(Dataset.created_at.desc()).all()
    return [DatasetOut.from_orm_row(r) for r in rows]


@app.post("/api/datasets", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    name: str = Form(...),
    target_column: str = Form(...),
    task_type: str = Form(...),
    description: str = Form(""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="Le nom du dataset est obligatoire.")
    if task_type not in ("classification", "regression"):
        raise HTTPException(status_code=400, detail="task_type doit valoir 'classification' ou 'regression'.")

    existing = db.query(Dataset).filter(Dataset.name == clean_name).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"Un dataset nomme '{clean_name}' existe deja.")

    content = await file.read()
    try:
        columns, n_rows = parse_and_validate_csv(content, target_column.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    file_path = save_dataset_file(settings.data_dir, content)
    ds = Dataset(
        name=clean_name,
        description=description.strip(),
        task_type=task_type,
        target_column=target_column.strip(),
        file_path=file_path,
        n_rows=n_rows,
        n_cols=len(columns),
        columns_json=json.dumps(columns),
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    events.publish_event(
        "DATASET_UPLOADED",
        {
            "dataset_id": ds.id,
            "name": ds.name,
            "task_type": ds.task_type,
            "n_rows": ds.n_rows,
            "n_cols": ds.n_cols,
        },
    )
    return DatasetOut.from_orm_row(ds)


@app.post("/api/datasets/seed", response_model=List[DatasetOut])
def seed_sample_datasets(db: Session = Depends(get_db)):
    for item in get_sample_datasets():
        if db.query(Dataset).filter(Dataset.name == item["name"]).first():
            continue
        columns, n_rows = parse_and_validate_csv(item["content"], item["target_column"])
        file_path = save_dataset_file(settings.data_dir, item["content"])
        ds = Dataset(
            name=item["name"],
            description=item["description"],
            task_type=item["task_type"],
            target_column=item["target_column"],
            file_path=file_path,
            n_rows=n_rows,
            n_cols=len(columns),
            columns_json=json.dumps(columns),
        )
        db.add(ds)
        db.commit()
        db.refresh(ds)
        events.publish_event(
            "DATASET_UPLOADED",
            {
                "dataset_id": ds.id,
                "name": ds.name,
                "task_type": ds.task_type,
                "n_rows": ds.n_rows,
                "n_cols": ds.n_cols,
            },
        )

    rows = db.query(Dataset).order_by(Dataset.created_at.desc()).all()
    return [DatasetOut.from_orm_row(r) for r in rows]


@app.get("/api/datasets/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: int, db: Session = Depends(get_db)):
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")
    return DatasetOut.from_orm_row(ds)


@app.get("/api/datasets/{dataset_id}/preview", response_model=DatasetPreview)
def preview_dataset(dataset_id: int, limit: int = 10, db: Session = Depends(get_db)):
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")
    capped_limit = max(1, min(limit, 50))
    columns, rows = read_dataset_preview(ds.file_path, limit=capped_limit)
    return DatasetPreview(dataset_id=ds.id, name=ds.name, columns=columns, rows=rows)


@app.delete("/api/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)):
    ds = db.query(Dataset).options(joinedload(Dataset.evaluations)).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")
    ds_name = ds.name
    for ev in ds.evaluations:
        delete_file_if_exists(ev.report_path)
    delete_file_if_exists(ds.file_path)
    db.delete(ds)
    db.commit()
    events.publish_event("DATASET_DELETED", {"dataset_id": dataset_id, "name": ds_name})
    return None


@app.get("/api/evaluations", response_model=List[EvaluationOut])
def list_evaluations(dataset_id: int | None = None, db: Session = Depends(get_db)):
    query = db.query(Evaluation).options(joinedload(Evaluation.dataset))
    if dataset_id is not None:
        query = query.filter(Evaluation.dataset_id == dataset_id)
    rows = query.order_by(Evaluation.created_at.desc()).all()
    return [EvaluationOut.from_orm_row(r) for r in rows]


@app.post("/api/evaluations", response_model=EvaluationOut, status_code=status.HTTP_201_CREATED)
def run_model_evaluation(payload: EvaluationCreate, db: Session = Depends(get_db)):
    ds = db.query(Dataset).filter(Dataset.id == payload.dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")

    csv_bytes = read_dataset_bytes(ds.file_path)
    events.publish_event(
        "EVALUATION_STARTED",
        {
            "dataset_id": ds.id,
            "dataset_name": ds.name,
            "algorithm": payload.algorithm,
            "test_size": payload.test_size,
        },
    )
    try:
        result = grpc_client.evaluate_model(
            dataset_name=ds.name,
            task_type=ds.task_type,
            target_column=ds.target_column,
            algorithm=payload.algorithm,
            test_size=payload.test_size,
            random_state=payload.random_state,
            csv_content=csv_bytes,
        )
    except grpc_client.EvalServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    ev = Evaluation(
        dataset_id=ds.id,
        algorithm=result["algorithm"],
        task_type=result["task_type"],
        test_size=payload.test_size,
        random_state=payload.random_state,
        primary_metric=result["primary_metric"],
        primary_score=result["primary_score"],
        metrics_json=json.dumps(result["metrics"]),
        confusion_matrix_json=result["confusion_matrix_json"],
        labels_json=result["labels_json"],
        train_samples=result["train_samples"],
        test_samples=result["test_samples"],
        duration_ms=result["duration_ms"],
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)

    report_payload = {
        "evaluation_id": ev.id,
        "dataset": {
            "id": ds.id,
            "name": ds.name,
            "task_type": ds.task_type,
            "target_column": ds.target_column,
            "n_rows": ds.n_rows,
            "n_cols": ds.n_cols,
        },
        "parameters": {
            "algorithm": ev.algorithm,
            "test_size": ev.test_size,
            "random_state": ev.random_state,
        },
        "results": {
            "primary_metric": ev.primary_metric,
            "primary_score": ev.primary_score,
            "metrics": result["metrics"],
            "confusion_matrix": json.loads(result["confusion_matrix_json"]),
            "labels": json.loads(result["labels_json"]),
            "train_samples": ev.train_samples,
            "test_samples": ev.test_samples,
            "duration_ms": ev.duration_ms,
        },
        "created_at": ev.created_at.isoformat(),
    }
    ev.report_path = save_report_file(settings.data_dir, ev.id, report_payload)
    db.commit()
    db.refresh(ev)
    ev.dataset = ds
    events.publish_event(
        "EVALUATION_COMPLETED",
        {
            "evaluation_id": ev.id,
            "dataset_id": ds.id,
            "dataset_name": ds.name,
            "task_type": ev.task_type,
            "algorithm": ev.algorithm,
            "primary_metric": ev.primary_metric,
            "primary_score": ev.primary_score,
            "duration_ms": ev.duration_ms,
        },
    )
    return EvaluationOut.from_orm_row(ev)


@app.get("/api/evaluations/{evaluation_id}", response_model=EvaluationOut)
def get_evaluation(evaluation_id: int, db: Session = Depends(get_db)):
    ev = db.query(Evaluation).options(joinedload(Evaluation.dataset)).filter(Evaluation.id == evaluation_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Evaluation introuvable.")
    return EvaluationOut.from_orm_row(ev)


@app.get("/api/evaluations/{evaluation_id}/report")
def download_evaluation_report(evaluation_id: int, db: Session = Depends(get_db)):
    ev = db.query(Evaluation).filter(Evaluation.id == evaluation_id).first()
    if not ev or not ev.report_path or not Path(ev.report_path).exists():
        raise HTTPException(status_code=404, detail="Rapport d'evaluation introuvable.")
    return FileResponse(
        path=ev.report_path,
        media_type="application/json",
        filename=f"mlbench_report_{evaluation_id}.json",
    )
