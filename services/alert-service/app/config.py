import os


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./alerts_local.db")
    redis_url: str = os.getenv("REDIS_URL", "")
    redis_event_queue: str = os.getenv("REDIS_EVENT_QUEUE", "mlbench:events")
    redis_archive_list: str = os.getenv("REDIS_ARCHIVE_LIST", "mlbench:events:processed")
    score_threshold: float = float(os.getenv("SCORE_THRESHOLD", "0.78"))


settings = Settings()
