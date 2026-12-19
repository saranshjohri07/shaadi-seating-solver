from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Shaadi Seating Solver"
    app_env: str = "development"
    log_level: str = "INFO"

    persistence_backend: Literal["sqlite", "dynamodb"] = "sqlite"

    aws_region: str | None = None
    events_table: str = "shaadi-events"
    constraints_table: str = "shaadi-constraints"
    jobs_table: str = "shaadi-jobs"
    plans_table: str = "shaadi-plans"
    snapshots_table: str = "shaadi-snapshots"
    state_machine_arn: str | None = None

    database_url: str = "sqlite:////app/data/shaadi.db"

    solver_time_limit_seconds: int = 30
    solver_num_workers: int = 4

    cors_origins: str = "http://localhost:5173"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
