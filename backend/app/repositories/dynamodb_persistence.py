"""Persistence backend selection helpers.

SQLite stays the default. Setting PERSISTENCE_BACKEND=dynamodb selects the
DynamoDB repositories/factory helpers.
"""

from __future__ import annotations

from types import ModuleType

from app.core.config import settings


def get_persistence_backend() -> str:
    return settings.persistence_backend


def is_dynamodb() -> bool:
    return settings.persistence_backend == "dynamodb"


def use_dynamodb() -> bool:
    return is_dynamodb()


def get_jobs_repository() -> ModuleType:
    if is_dynamodb():
        from app.repositories import dynamodb_jobs_repository

        return dynamodb_jobs_repository
    from app.repositories import seating_repository

    return seating_repository


def get_plans_repository() -> ModuleType:
    if is_dynamodb():
        from app.repositories import dynamodb_plans_repository

        return dynamodb_plans_repository
    from app.repositories import seating_repository

    return seating_repository


def get_constraints_repository() -> ModuleType:
    if is_dynamodb():
        from app.repositories import dynamodb_constraints_repository

        return dynamodb_constraints_repository
    from app.repositories import constraint_repository

    return constraint_repository


get_job_repository = get_jobs_repository
get_plan_repository = get_plans_repository
get_constraint_repository = get_constraints_repository
