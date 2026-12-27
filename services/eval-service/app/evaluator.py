import io
import json
import math
import time
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression, Ridge
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.svm import SVC


ALGORITHMS = [
    {"name": "logistic_regression", "task_type": "classification", "label": "Logistic Regression"},
    {"name": "random_forest", "task_type": "classification", "label": "Random Forest Classifier"},
    {"name": "svm", "task_type": "classification", "label": "SVM (RBF)"},
    {"name": "knn", "task_type": "classification", "label": "K-Nearest Neighbors (k=5)"},
    {"name": "linear_regression", "task_type": "regression", "label": "Linear Regression"},
    {"name": "ridge", "task_type": "regression", "label": "Ridge Regression"},
    {"name": "random_forest_regressor", "task_type": "regression", "label": "Random Forest Regressor"},
]


def _build_estimator(algorithm: str, task_type: str, random_state: int):
    if task_type == "classification":
        if algorithm == "logistic_regression":
            return LogisticRegression(max_iter=500, random_state=random_state)
        if algorithm == "random_forest":
            return RandomForestClassifier(n_estimators=80, random_state=random_state)
        if algorithm == "svm":
            return SVC(kernel="rbf", random_state=random_state)
        if algorithm == "knn":
            return KNeighborsClassifier(n_neighbors=5)
        raise ValueError(f"Algorithme de classification inconnu : {algorithm}")

    if task_type == "regression":
        if algorithm == "linear_regression":
            return LinearRegression()
        if algorithm == "ridge":
            return Ridge(alpha=1.0, random_state=random_state)
        if algorithm == "random_forest_regressor":
            return RandomForestRegressor(n_estimators=80, random_state=random_state)
        raise ValueError(f"Algorithme de regression inconnu : {algorithm}")

    raise ValueError(f"Type de tache invalide : {task_type}")


def _build_preprocessor(X: pd.DataFrame) -> ColumnTransformer:
    numeric_cols = X.select_dtypes(include=[np.number]).columns.tolist()
    categorical_cols = [c for c in X.columns if c not in numeric_cols]

    transformers = []
    if numeric_cols:
        transformers.append(
            (
                "num",
                Pipeline([
                    ("imputer", SimpleImputer(strategy="median")),
                    ("scaler", StandardScaler()),
                ]),
                numeric_cols,
            )
        )
    if categorical_cols:
        transformers.append(
            (
                "cat",
                Pipeline([
                    ("imputer", SimpleImputer(strategy="most_frequent")),
                    ("encoder", OneHotEncoder(handle_unknown="ignore")),
                ]),
                categorical_cols,
            )
        )
    if not transformers:
        raise ValueError("Aucune colonne explicative exploitable dans le dataset.")
    return ColumnTransformer(transformers=transformers)


def run_evaluation(
    csv_content: bytes,
    target_column: str,
    task_type: str,
    algorithm: str,
    test_size: float = 0.2,
    random_state: int = 42,
) -> Dict:
    start = time.perf_counter()

    if not (0.1 <= test_size <= 0.5):
        raise ValueError("test_size doit etre compris entre 0.1 et 0.5.")

    df = pd.read_csv(io.BytesIO(csv_content))
    if target_column not in df.columns:
        raise ValueError(f"Colonne cible '{target_column}' introuvable.")

    df = df.dropna(subset=[target_column])
    if len(df) < 10:
        raise ValueError("Au moins 10 lignes non nulles sont necessaires.")

    X = df.drop(columns=[target_column])
    y = df[target_column]

    if task_type == "regression":
        y = pd.to_numeric(y, errors="coerce")
        valid = y.notna()
        X = X.loc[valid]
        y = y.loc[valid]
        if len(y) < 10:
            raise ValueError("La cible de regression doit contenir au moins 10 valeurs numeriques.")
        stratify = None
    else:
        class_counts = y.value_counts()
        stratify = y if (len(class_counts) >= 2 and int(class_counts.min()) >= 2) else None

    try:
        X_train, X_test, y_train, y_test = train_test_split(
            X,
            y,
            test_size=test_size,
            random_state=random_state,
            stratify=stratify,
        )
    except ValueError:
        X_train, X_test, y_train, y_test = train_test_split(
            X,
            y,
            test_size=test_size,
            random_state=random_state,
        )

    pipeline = Pipeline([
        ("prep", _build_preprocessor(X_train)),
        ("model", _build_estimator(algorithm, task_type, random_state)),
    ])
    pipeline.fit(X_train, y_train)
    y_pred = pipeline.predict(X_test)

    duration_ms = round((time.perf_counter() - start) * 1000.0, 2)

    if task_type == "classification":
        labels = sorted(y.unique().tolist(), key=lambda v: str(v))
        cm = confusion_matrix(y_test, y_pred, labels=labels)
        metrics: Dict[str, float] = {
            "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
            "precision": round(float(precision_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
            "recall": round(float(recall_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
            "f1_score": round(float(f1_score(y_test, y_pred, average="weighted", zero_division=0)), 4),
        }
        return {
            "algorithm": algorithm,
            "task_type": task_type,
            "primary_metric": "f1_score",
            "primary_score": metrics["f1_score"],
            "metrics": metrics,
            "confusion_matrix_json": json.dumps(cm.tolist()),
            "labels_json": json.dumps([str(lbl) for lbl in labels]),
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "duration_ms": duration_ms,
        }

    mse = float(mean_squared_error(y_test, y_pred))
    metrics = {
        "r2": round(float(r2_score(y_test, y_pred)), 4),
        "mae": round(float(mean_absolute_error(y_test, y_pred)), 4),
        "rmse": round(math.sqrt(mse), 4),
    }
    return {
        "algorithm": algorithm,
        "task_type": task_type,
        "primary_metric": "r2",
        "primary_score": metrics["r2"],
        "metrics": metrics,
        "confusion_matrix_json": "[]",
        "labels_json": "[]",
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "duration_ms": duration_ms,
    }
