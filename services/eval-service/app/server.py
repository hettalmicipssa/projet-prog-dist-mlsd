from concurrent import futures
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import signal
import sys
import threading

import grpc

from app.evaluator import ALGORITHMS, run_evaluation
from proto import evaluation_pb2, evaluation_pb2_grpc

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("eval-service")


class ModelEvaluatorServicer(evaluation_pb2_grpc.ModelEvaluatorServicer):
    def EvaluateModel(self, request, context):
        try:
            res = run_evaluation(
                csv_content=request.csv_content,
                target_column=request.target_column,
                task_type=request.task_type,
                algorithm=request.algorithm,
                test_size=request.test_size or 0.2,
                random_state=request.random_state or 42,
            )
            logger.info(
                "Evaluation OK dataset=%s algo=%s %s=%.4f (%.1fms)",
                request.dataset_name,
                request.algorithm,
                res["primary_metric"],
                res["primary_score"],
                res["duration_ms"],
            )
            return evaluation_pb2.EvalResponse(
                success=True,
                algorithm=res["algorithm"],
                task_type=res["task_type"],
                primary_score=res["primary_score"],
                primary_metric=res["primary_metric"],
                metrics=res["metrics"],
                confusion_matrix_json=res["confusion_matrix_json"],
                labels_json=res["labels_json"],
                train_samples=res["train_samples"],
                test_samples=res["test_samples"],
                duration_ms=res["duration_ms"],
            )
        except ValueError as exc:
            logger.warning("Erreur validation evaluation: %s", exc)
            return evaluation_pb2.EvalResponse(success=False, error_message=str(exc))
        except Exception as exc:
            logger.exception("Erreur interne evaluation")
            return evaluation_pb2.EvalResponse(success=False, error_message=f"Erreur interne: {exc}")

    def ListAlgorithms(self, request, context):
        items = [
            evaluation_pb2.AlgorithmInfo(
                name=a["name"],
                task_type=a["task_type"],
                label=a["label"],
            )
            for a in ALGORITHMS
        ]
        return evaluation_pb2.AlgorithmList(algorithms=items)

    def HealthCheck(self, request, context):
        return evaluation_pb2.HealthResponse(status="ok", service="eval-service")


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            payload = json.dumps({"status": "ok", "service": "eval-service"}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):
        return


def _start_health_http(port: int) -> ThreadingHTTPServer:
    # Endpoint HTTP leger pour les probes kubelet (compatible Istio mTLS STRICT)
    httpd = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def serve():
    grpc_port = int(os.getenv("GRPC_PORT", "50051"))
    health_port = int(os.getenv("HEALTH_PORT", "8081"))

    options = [
        ("grpc.max_send_message_length", 32 * 1024 * 1024),
        ("grpc.max_receive_message_length", 32 * 1024 * 1024),
    ]
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=8), options=options)
    evaluation_pb2_grpc.add_ModelEvaluatorServicer_to_server(ModelEvaluatorServicer(), server)
    server.add_insecure_port(f"[::]:{grpc_port}")

    httpd = _start_health_http(health_port)
    server.start()
    logger.info("eval-service gRPC demarre sur :%d (health HTTP :%d)", grpc_port, health_port)

    def _shutdown(_signum, _frame):
        logger.info("Arret propre de eval-service...")
        httpd.shutdown()
        server.stop(5)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
