from datetime import datetime
import json
from typing import Any, Dict, List

from pydantic import BaseModel, ConfigDict, Field


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    task_type: str
    target_column: str
    n_rows: int
    n_cols: int
    columns: List[str]
    created_at: datetime

    @classmethod
    def from_orm_row(cls, row) -> "DatasetOut":
        return cls(
            id=row.id,
            name=row.name,
            description=row.description,
            task_type=row.task_type,
            target_column=row.target_column,
            n_rows=row.n_rows,
            n_cols=row.n_cols,
            columns=json.loads(row.columns_json),
            created_at=row.created_at,
        )


class DatasetPreview(BaseModel):
    dataset_id: int
    name: str
    columns: List[str]
    rows: List[dict]


class EvaluationCreate(BaseModel):
    dataset_id: int
    algorithm: str = Field(..., min_length=2, max_length=64)
    test_size: float = Field(0.2, ge=0.1, le=0.5)
    random_state: int = Field(42, ge=0, le=100000)


class EvaluationOut(BaseModel):
    id: int
    dataset_id: int
    dataset_name: str
    algorithm: str
    task_type: str
    test_size: float
    random_state: int
    primary_metric: str
    primary_score: float
    metrics: Dict[str, float]
    confusion_matrix: List[List[int]]
    labels: List[str]
    train_samples: int
    test_samples: int
    duration_ms: float
    has_report: bool
    created_at: datetime

    @classmethod
    def from_orm_row(cls, row) -> "EvaluationOut":
        return cls(
            id=row.id,
            dataset_id=row.dataset_id,
            dataset_name=row.dataset.name if row.dataset else f"dataset-{row.dataset_id}",
            algorithm=row.algorithm,
            task_type=row.task_type,
            test_size=row.test_size,
            random_state=row.random_state,
            primary_metric=row.primary_metric,
            primary_score=row.primary_score,
            metrics=json.loads(row.metrics_json),
            confusion_matrix=json.loads(row.confusion_matrix_json or "[]"),
            labels=json.loads(row.labels_json or "[]"),
            train_samples=row.train_samples,
            test_samples=row.test_samples,
            duration_ms=row.duration_ms,
            has_report=bool(row.report_path),
            created_at=row.created_at,
        )


class AlgorithmOut(BaseModel):
    name: str
    task_type: str
    label: str
