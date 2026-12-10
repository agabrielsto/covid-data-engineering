from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from src.utils.s3 import ensure_bucket_exists, validate_bucket_access


def test_validate_bucket_access_succeeds():
    client = Mock()
    validate_bucket_access(client, "bronze")
    client.head_bucket.assert_called_once_with(Bucket="bronze")


def test_validate_bucket_access_fails_for_missing_bucket():
    client = Mock()
    client.head_bucket.side_effect = RuntimeError("bucket unavailable")

    with pytest.raises(RuntimeError, match="bronze"):
        validate_bucket_access(client, "bronze")


def test_ensure_bucket_exists_creates_missing_bucket():
    client = Mock()
    client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
        "HeadBucket",
    )

    created = ensure_bucket_exists(client, "bronze")

    assert created is True
    client.create_bucket.assert_called_once_with(Bucket="bronze")


def test_ensure_bucket_exists_is_idempotent_for_existing_bucket():
    client = Mock()

    created = ensure_bucket_exists(client, "silver")

    assert created is False
    client.create_bucket.assert_not_called()


def test_ensure_bucket_exists_does_not_create_when_access_is_denied():
    client = Mock()
    client.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "403"}, "ResponseMetadata": {"HTTPStatusCode": 403}},
        "HeadBucket",
    )

    with pytest.raises(RuntimeError, match="inaccessible: bronze"):
        ensure_bucket_exists(client, "bronze")

    client.create_bucket.assert_not_called()
