from concurrent import futures
import csv
import io
import random

import grpc
import pytest

from app.server import ModelEvaluatorServicer
from proto import evaluation_pb2, evaluation_pb2_grpc


@pytest.fixture
def grpc_stub():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    evaluation_pb2_grpc.add_ModelEvaluatorServicer_to_server(ModelEvaluatorServicer(), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()

    channel = grpc.insecure_channel(f"127.0.0.1:{port}")
    stub = evaluation_pb2_grpc.ModelEvaluatorStub(channel)
    yield stub
    channel.close()
    server.stop(0)


def test_grpc_health_and_algorithms(grpc_stub):
    health = grpc_stub.HealthCheck(evaluation_pb2.Empty())
    assert health.status == "ok"
    assert health.service == "eval-service"

    algos = grpc_stub.ListAlgorithms(evaluation_pb2.Empty())
    names = [a.name for a in algos.algorithms]
    assert "random_forest" in names
    assert "ridge" in names


def test_grpc_evaluate_model(grpc_stub):
    rng = random.Random(5)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["a", "b", "cls"])
    for c, offset in [("pos", 4.0), ("neg", -4.0)]:
        for _ in range(30):
            w.writerow([round(offset + rng.gauss(0, 0.5), 2), round(offset + rng.gauss(0, 0.5), 2), c])

    req = evaluation_pb2.EvalRequest(
        dataset_name="unit_grpc",
        task_type="classification",
        target_column="cls",
        algorithm="logistic_regression",
        test_size=0.2,
        random_state=42,
        csv_content=buf.getvalue().encode("utf-8"),
    )
    resp = grpc_stub.EvaluateModel(req)
    assert resp.success is True
    assert resp.primary_metric == "f1_score"
    assert resp.primary_score > 0.9
    assert resp.train_samples == 48
    assert resp.test_samples == 12
