from datetime import datetime
import json
from typing import List

from pydantic import BaseModel, ConfigDict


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
