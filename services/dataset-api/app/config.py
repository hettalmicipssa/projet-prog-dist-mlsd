import os


class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./mlbench_local.db")
    data_dir: str = os.getenv("DATA_DIR", "./data")
    app_env: str = os.getenv("APP_ENV", "dev")


settings = Settings()
