"""Compatibility alias for persistence backend selection."""

from app.repositories.dynamodb_persistence import (
    get_constraint_repository,
    get_constraints_repository,
    get_job_repository,
    get_jobs_repository,
    get_persistence_backend,
    get_plan_repository,
    get_plans_repository,
    is_dynamodb,
    use_dynamodb,
)

__all__ = [
    "get_constraint_repository",
    "get_constraints_repository",
    "get_job_repository",
    "get_jobs_repository",
    "get_persistence_backend",
    "get_plan_repository",
    "get_plans_repository",
    "is_dynamodb",
    "use_dynamodb",
]
