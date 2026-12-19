"""Transactional publication of a staged plan and its solver job."""

from __future__ import annotations

from typing import Any

from botocore.exceptions import ClientError

from app.core.config import settings
from app.core.dynamodb import (
    event_meta_sk,
    event_pk,
    job_sk,
    plan_meta_sk,
    transact_write,
)
from app.repositories.dynamodb_common import (
    AttributeDict,
    client_or_default,
    serialize,
    utc_now,
)
from app.repositories.dynamodb_jobs_repository import (
    RUNNING,
    mark_job_stale,
)


class PublicationResult(AttributeDict):
    """Result dict that also compares equal to its status string."""

    def __eq__(self, other: object) -> bool:
        if isinstance(other, str):
            return self.get("status") == other
        return super().__eq__(other)

    def __ne__(self, other: object) -> bool:
        return not self.__eq__(other)

    __hash__ = None

    def __str__(self) -> str:
        return str(self.get("status", ""))

    def __bool__(self) -> bool:
        return self.get("status") == "completed"


def _stale_result(
    client,
    *,
    event_id: str,
    job_id: str,
    plan_id: str,
    reasons: list[dict[str, Any]],
    result: dict[str, Any] | None,
) -> PublicationResult:
    mark_job_stale(client, event_id, job_id, result=result)
    return PublicationResult(
        {
            "job_id": job_id,
            "plan_id": plan_id,
            "status": "stale",
            "stale": True,
            "cancellation_reasons": reasons,
        }
    )


def publish_plan(
    client=None,
    event_id: str | None = None,
    job_id: str | None = None,
    plan_id: str | None = None,
    input_version: int | None = None,
    *,
    result: dict[str, Any] | None = None,
    client_request_token: str | None = None,
    completed_at: str | None = None,
) -> PublicationResult:
    """Atomically publish a staged plan.

    Transaction order is fixed so CancellationReasons index 0 is always the
    event version check:
      0. ConditionCheck event META version == input_version
      1. Update plan PLANMETA WRITING -> READY
      2. Update job running -> completed with plan_id
    """
    client = client_or_default(client)
    if event_id is None or job_id is None or plan_id is None or input_version is None:
        raise ValueError("event_id, job_id, plan_id and input_version are required")
    now = completed_at or utc_now()

    event_check = {
        "ConditionCheck": {
            "TableName": settings.events_table,
            "Key": serialize(
                {"pk": event_pk(event_id), "sk": event_meta_sk()}
            ),
            "ConditionExpression": "#version = :input_version",
            "ExpressionAttributeNames": {"#version": "version"},
            "ExpressionAttributeValues": serialize({":input_version": input_version}),
        }
    }

    plan_update = {
        "Update": {
            "TableName": settings.plans_table,
            "Key": serialize(
                {"pk": event_pk(event_id), "sk": plan_meta_sk(plan_id)}
            ),
            "UpdateExpression": (
                "SET publication_state = :ready, updated_at = :now, ready_at = :now"
            ),
            "ConditionExpression": (
                "attribute_exists(pk) AND publication_state = :writing"
            ),
            "ExpressionAttributeValues": serialize(
                {
                    ":ready": "READY",
                    ":writing": "WRITING",
                    ":now": now,
                }
            ),
        }
    }

    job_updates = {
        "#status": "status",
        "#plan_id": "plan_id",
        "#updated_at": "updated_at",
        "#completed_at": "completed_at",
    }
    job_sets = [
        "#status = :completed",
        "#plan_id = :plan_id",
        "#updated_at = :now",
        "#completed_at = :now",
    ]
    job_values: dict[str, Any] = {
        ":completed": "completed",
        ":running": RUNNING,
        ":plan_id": plan_id,
        ":now": now,
    }
    job_remove: list[str] = []
    if result is not None:
        job_updates["#result"] = "result"
        job_sets.append("#result = :result")
        job_values[":result"] = result
        if "solver_status" in result:
            job_updates["#solver_status"] = "solver_status"
            job_sets.append("#solver_status = :solver_status")
            job_values[":solver_status"] = result["solver_status"]
        if result.get("diagnostics") is not None:
            job_updates["#diagnostics"] = "diagnostics"
            job_sets.append("#diagnostics = :diagnostics")
            job_values[":diagnostics"] = result["diagnostics"]
        if result.get("preference_score") is not None:
            job_updates["#preference_score"] = "preference_score"
            job_sets.append("#preference_score = :preference_score")
            job_values[":preference_score"] = result["preference_score"]
    job_update_expression = "SET " + ", ".join(job_sets)
    job_remove.append("#error")
    job_updates["#error"] = "error"
    job_update_expression += " REMOVE #error"

    job_update = {
        "Update": {
            "TableName": settings.jobs_table,
            "Key": serialize({"pk": event_pk(event_id), "sk": job_sk(job_id)}),
            "UpdateExpression": job_update_expression,
            "ConditionExpression": "#status = :running",
            "ExpressionAttributeNames": job_updates,
            "ExpressionAttributeValues": serialize(job_values),
        }
    }

    operations = [event_check, plan_update, job_update]
    try:
        transact_write(
            client,
            operations,
            client_request_token=client_request_token,
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code != "TransactionCanceledException":
            raise
        reasons = exc.response.get("CancellationReasons") or []
        failed_codes = [
            reason.get("Code")
            for reason in reasons
            if isinstance(reason, dict) and reason.get("Code") not in (None, "None")
        ]
        first_failed = None
        for index, reason in enumerate(reasons):
            if isinstance(reason, dict) and reason.get("Code") not in (None, "None"):
                first_failed = index
                break
        if reasons and isinstance(reasons[0], dict) and reasons[0].get(
            "Code"
        ) in ("ConditionalCheckFailed", "ConditionalCheckFailedException"):
            return _stale_result(
                client,
                event_id=event_id,
                job_id=job_id,
                plan_id=plan_id,
                reasons=list(reasons),
                result=result,
            )
        return PublicationResult(
            {
                "job_id": job_id,
                "plan_id": plan_id,
                "status": "conflict",
                "stale": False,
                "cancellation_reasons": list(reasons),
                "failed_index": first_failed,
                "failed_codes": failed_codes,
            }
        )

    return PublicationResult(
        {
            "job_id": job_id,
            "plan_id": plan_id,
            "status": "completed",
            "stale": False,
            "cancellation_reasons": [],
        }
    )


publish_solver_result = publish_plan
publish_result = publish_plan
