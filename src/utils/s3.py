"""S3-compatible storage preflight checks."""

from botocore.exceptions import ClientError

from src.utils.observability import get_logger

logger = get_logger(__name__)


def ensure_bucket_exists(s3_client, bucket_name: str) -> bool:
    """Create a missing bucket and return whether this call created it."""
    try:
        s3_client.head_bucket(Bucket=bucket_name)
    except ClientError as error:
        error_code = error.response.get("Error", {}).get("Code")
        status_code = error.response.get("ResponseMetadata", {}).get(
            "HTTPStatusCode"
        )
        if error_code not in {"404", "NoSuchBucket", "NotFound"} and status_code != 404:
            logger.exception(
                "event=s3_bucket_check_failed bucket=%s",
                bucket_name,
            )
            raise RuntimeError(
                f"S3 bucket is inaccessible: {bucket_name}"
            ) from error

        try:
            s3_client.create_bucket(Bucket=bucket_name)
        except ClientError as create_error:
            create_code = create_error.response.get("Error", {}).get("Code")
            if create_code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                logger.exception(
                    "event=s3_bucket_create_failed bucket=%s",
                    bucket_name,
                )
                raise RuntimeError(
                    f"Unable to create S3 bucket: {bucket_name}"
                ) from create_error

            # Another pipeline instance may have created it after head_bucket.
            validate_bucket_access(s3_client, bucket_name)
            logger.info(
                "event=s3_bucket_create_race bucket=%s",
                bucket_name,
            )
            return False

        logger.info("event=s3_bucket_created bucket=%s", bucket_name)
        return True

    logger.info("event=s3_bucket_already_exists bucket=%s", bucket_name)
    return False


def validate_bucket_access(s3_client, bucket_name: str) -> None:
    """Fail fast when a required bucket is missing or inaccessible."""
    try:
        s3_client.head_bucket(Bucket=bucket_name)
    except Exception as error:
        logger.exception(
            "event=s3_bucket_check_failed bucket=%s",
            bucket_name,
        )
        raise RuntimeError(
            f"Required S3 bucket is missing or inaccessible: {bucket_name}"
        ) from error

    logger.info("event=s3_bucket_check_succeeded bucket=%s", bucket_name)
