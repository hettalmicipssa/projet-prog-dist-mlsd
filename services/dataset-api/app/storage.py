import csv
import io
import json
from pathlib import Path
from typing import Dict, List, Tuple
import uuid


def ensure_dirs(base_dir: str) -> Tuple[Path, Path]:
    base = Path(base_dir)
    datasets_dir = base / "datasets"
    reports_dir = base / "reports"
    datasets_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    return datasets_dir, reports_dir


def parse_and_validate_csv(content: bytes, target_column: str) -> Tuple[List[str], int]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Le fichier CSV doit etre encode en UTF-8.") from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("Le fichier CSV ne contient pas d'en-tete.")

    columns = [c.strip() for c in reader.fieldnames if c and c.strip()]
    if len(columns) < 2:
        raise ValueError("Le CSV doit contenir au moins une feature et une colonne cible.")
    if target_column not in columns:
        raise ValueError(f"Colonne cible '{target_column}' absente du CSV ({columns}).")

    rows = [row for row in reader if any(v and v.strip() for v in row.values())]
    if len(rows) < 10:
        raise ValueError("Le dataset doit contenir au moins 10 lignes valides.")

    return columns, len(rows)


def save_dataset_file(base_dir: str, content: bytes) -> str:
    datasets_dir, _ = ensure_dirs(base_dir)
    filename = f"{uuid.uuid4().hex}.csv"
    path = datasets_dir / filename
    path.write_bytes(content)
    return str(path)


def save_report_file(base_dir: str, evaluation_id: int, report_data: Dict) -> str:
    _, reports_dir = ensure_dirs(base_dir)
    path = reports_dir / f"evaluation_{evaluation_id}.json"
    path.write_text(json.dumps(report_data, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(path)


def read_dataset_preview(file_path: str, limit: int = 10) -> Tuple[List[str], List[dict]]:
    text = Path(file_path).read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    columns = list(reader.fieldnames or [])
    rows = []
    for idx, row in enumerate(reader):
        if idx >= limit:
            break
        rows.append(row)
    return columns, rows


def read_dataset_bytes(file_path: str) -> bytes:
    return Path(file_path).read_bytes()


def delete_file_if_exists(file_path: str) -> None:
    if not file_path:
        return
    path = Path(file_path)
    if path.exists():
        path.unlink()
