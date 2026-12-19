import os
import tempfile

_TMP_DIR = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP_DIR}/test.db"

import pytest

from app.core.database import Base, engine, init_db
from app.models import wedding as _wedding  # noqa: F401


@pytest.fixture(autouse=True)
def _reset_database():
    Base.metadata.drop_all(bind=engine)
    init_db()
    yield


@pytest.fixture
def dynamo_client(monkeypatch):
    import boto3
    from moto import mock_aws

    from app.core.config import settings
    from app.core.dynamodb import get_dynamodb_client

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setattr(settings, "aws_region", "us-east-1")
    get_dynamodb_client.cache_clear()

    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        for table_name in (
            settings.events_table,
            settings.constraints_table,
            settings.jobs_table,
            settings.plans_table,
            settings.snapshots_table,
        ):
            client.create_table(
                TableName=table_name,
                KeySchema=[
                    {"AttributeName": "pk", "KeyType": "HASH"},
                    {"AttributeName": "sk", "KeyType": "RANGE"},
                ],
                AttributeDefinitions=[
                    {"AttributeName": "pk", "AttributeType": "S"},
                    {"AttributeName": "sk", "AttributeType": "S"},
                ],
                BillingMode="PAY_PER_REQUEST",
            )
        yield client

    get_dynamodb_client.cache_clear()