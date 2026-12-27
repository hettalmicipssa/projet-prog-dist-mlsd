import os


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./mlbench_local.db")
    data_dir: str = os.getenv("DATA_DIR", "./data")
    eval_grpc_target: str = os.getenv("EVAL_GRPC_TARGET", "eval-service:50051")
    eval_timeout_sec: float = float(os.getenv("EVAL_TIMEOUT_SEC", "30"))
    redis_url: str = os.getenv("REDIS_URL", "")
    redis_event_queue: str = os.getenv("REDIS_EVENT_QUEUE", "mlbench:events")
    app_env: str = os.getenv("APP_ENV", "dev")


settings = Settings()
