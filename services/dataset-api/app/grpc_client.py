import os
from typing import Dict, List

os.environ.setdefault("GRPC_DNS_RESOLVER", "native")

import grpc

from app.config import settings
from proto import evaluation_pb2, evaluation_pb2_grpc


class EvalServiceError(Exception):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _make_channel() -> grpc.Channel:
    options = [
        ("grpc.max_send_message_length", 32 * 1024 * 1024),
        ("grpc.max_receive_message_length", 32 * 1024 * 1024),
    ]
    return grpc.insecure_channel(settings.eval_grpc_target, options=options)


def evaluate_model(
    dataset_name: str,
    task_type: str,
    target_column: str,
    algorithm: str,
    test_size: float,
    random_state: int,
    csv_content: bytes,
) -> Dict:
    req = evaluation_pb2.EvalRequest(
        dataset_name=dataset_name,
        task_type=task_type,
        target_column=target_column,
        algorithm=algorithm,
        test_size=test_size,
        random_state=random_state,
        csv_content=csv_content,
    )
    try:
        with _make_channel() as channel:
            stub = evaluation_pb2_grpc.ModelEvaluatorStub(channel)
            resp = stub.EvaluateModel(req, timeout=settings.eval_timeout_sec)
    except grpc.RpcError as exc:
        raise EvalServiceError(
            f"Service d'evaluation gRPC indisponible ({exc.code().name}).",
            status_code=503,
        ) from exc

    if not resp.success:
        raise EvalServiceError(resp.error_message or "Erreur lors de l'evaluation.", status_code=400)

    return {
        "algorithm": resp.algorithm,
        "task_type": resp.task_type,
        "primary_metric": resp.primary_metric,
        "primary_score": float(resp.primary_score),
        "metrics": {k: float(v) for k, v in resp.metrics.items()},
        "confusion_matrix_json": resp.confusion_matrix_json or "[]",
        "labels_json": resp.labels_json or "[]",
        "train_samples": int(resp.train_samples),
        "test_samples": int(resp.test_samples),
        "duration_ms": float(resp.duration_ms),
    }


def list_algorithms() -> List[Dict]:
    try:
        with _make_channel() as channel:
            stub = evaluation_pb2_grpc.ModelEvaluatorStub(channel)
            resp = stub.ListAlgorithms(evaluation_pb2.Empty(), timeout=5.0)
            return [
                {"name": a.name, "task_type": a.task_type, "label": a.label}
                for a in resp.algorithms
            ]
    except grpc.RpcError as exc:
        raise EvalServiceError(
            f"Impossible de recuperer les algorithmes depuis eval-service ({exc.code().name}).",
            status_code=503,
        ) from exc
