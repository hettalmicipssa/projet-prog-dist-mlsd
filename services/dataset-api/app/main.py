from contextlib import asynccontextmanager
import json
from typing import List

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.config import settings
from app.database import Base, engine, get_db
from app.models import Dataset
from app.sample_data import get_sample_datasets
from app.schemas import DatasetOut, DatasetPreview
from app.storage import (
    delete_file_if_exists,
    ensure_dirs,
    parse_and_validate_csv,
    read_dataset_preview,
    save_dataset_file,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_dirs(settings.data_dir)
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="MLBench Dataset API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "dataset-api"}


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
    return DatasetOut.from_orm_row(ds)


@app.post("/api/datasets/seed", response_model=List[DatasetOut])
def seed_sample_datasets(db: Session = Depends(get_db)):
    created: List[Dataset] = []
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
        created.append(ds)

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
    ds = db.query(Dataset).filter(Dataset.id == dataset_id).first()
    if not ds:
        raise HTTPException(status_code=404, detail="Dataset introuvable.")
    delete_file_if_exists(ds.file_path)
    db.delete(ds)
    db.commit()
    return None
