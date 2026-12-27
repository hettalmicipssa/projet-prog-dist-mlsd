import csv
import io
import json
import random

import pytest

from app.evaluator import run_evaluation


def _classification_csv() -> bytes:
    rng = random.Random(10)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["f1", "f2", "target"])
    for label, center in [("A", 1.0), ("B", 5.0)]:
        for _ in range(40):
            w.writerow([round(center + rng.gauss(0, 0.4), 2), round(center + rng.gauss(0, 0.4), 2), label])
    return buf.getvalue().encode("utf-8")


def _regression_csv() -> bytes:
    rng = random.Random(11)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["x1", "x2", "y"])
    for _ in range(80):
        x1 = rng.uniform(0, 10)
        x2 = rng.uniform(0, 5)
        y = 3.0 * x1 - 1.5 * x2 + 2.0 + rng.gauss(0, 0.3)
        w.writerow([round(x1, 2), round(x2, 2), round(y, 2)])
    return buf.getvalue().encode("utf-8")


def test_classification_random_forest():
    res = run_evaluation(
        csv_content=_classification_csv(),
        target_column="target",
        task_type="classification",
        algorithm="random_forest",
        test_size=0.25,
    )
    assert res["primary_metric"] == "f1_score"
    assert res["primary_score"] > 0.9
    cm = json.loads(res["confusion_matrix_json"])
    assert len(cm) == 2
    assert res["train_samples"] == 60
    assert res["test_samples"] == 20


def test_regression_ridge():
    res = run_evaluation(
        csv_content=_regression_csv(),
        target_column="y",
        task_type="regression",
        algorithm="ridge",
        test_size=0.2,
    )
    assert res["primary_metric"] == "r2"
    assert res["primary_score"] > 0.95
    assert "mae" in res["metrics"]
    assert "rmse" in res["metrics"]


def test_unknown_algorithm_raises():
    with pytest.raises(ValueError, match="Algorithme"):
        run_evaluation(
            csv_content=_classification_csv(),
            target_column="target",
            task_type="classification",
            algorithm="xgboost_inexistant",
        )
