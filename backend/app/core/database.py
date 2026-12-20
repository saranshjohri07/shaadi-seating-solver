from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    settings.database_url,
    connect_args=(
        {"check_same_thread": False}
        if settings.database_url.startswith("sqlite")
        else {}
    ),
)


# Enable SQLite foreign-key enforcement
if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    if settings.persistence_backend == "dynamodb":
        yield None
        return
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()


def init_db():
    from app.models import wedding as _wedding  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_plan_finalized_at()


def _ensure_plan_finalized_at():
    """Add the nullable finalized_at column to existing SQLite databases."""
    inspector = inspect(engine)
    if "seating_plans" not in inspector.get_table_names():
        return
    columns = {
        column["name"]
        for column in inspector.get_columns("seating_plans")
    }
    if "finalized_at" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE seating_plans "
                    "ADD COLUMN finalized_at DATETIME"
                )
            )
