from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Shaadi Seating Solver"
    app_env: str = "development"
    log_level: str = "INFO"

    database_url: str = "sqlite:////app/data/shaadi.db"

    solver_time_limit_seconds: int = 30
    solver_num_workers: int = 4

    cors_origins: str = "http://localhost:5173"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
