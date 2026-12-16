import csv
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import boto3
import requests
from botocore.config import Config
from dotenv import load_dotenv

from src.utils.observability import get_logger, log_stage
from src.utils.s3 import ensure_bucket_exists

SOURCE_URL = "https://catalog.ourworldindata.org/garden/covid/latest/compact/compact.csv"
BUCKET_NAME = "bronze"
LOCAL_DIR = Path("data/bronze")
LOCAL_FILE = LOCAL_DIR / "owid_covid_compact.csv"

logger = get_logger(__name__)


@dataclass(frozen=True)
class IngestionRunContext:
    extracted_at: datetime
    local_file: Path
    object_key: str


def create_s3_client():
    """Create the S3 adapter after run-time configuration is loaded."""
    return boto3.client(
        "s3",
        endpoint_url=os.getenv("S3_ENDPOINT_URL"),
        aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
        aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
        region_name=os.getenv("AWS_DEFAULT_REGION"),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
        ),
    )


def create_run_context(
    now: datetime | None = None,
    local_dir: Path | None = None,
) -> IngestionRunContext:
    """Create the paths and object key for a single Bronze execution."""
    extracted_at = now or datetime.now(timezone.utc)
    timestamp = extracted_at.strftime("%Y%m%dT%H%M%SZ")
    file_name = f"owid_covid_compact_{timestamp}.csv"
    local_dir = Path(local_dir or LOCAL_DIR)
    local_dir.mkdir(parents=True, exist_ok=True)
    return IngestionRunContext(
        extracted_at=extracted_at,
        local_file=local_dir / file_name,
        object_key=(
            "owid/covid/ingestion_date="
            f"{extracted_at:%Y-%m-%d}/{file_name}"
        ),
    )


def download_data(
    local_file: Path | None = None,
    *,
    http_client=None,
    sleeper=None,
):
    local_file = Path(local_file or LOCAL_FILE)
    local_file.parent.mkdir(parents=True, exist_ok=True)
    http_client = http_client or requests
    sleeper = sleeper or time.sleep
    logger.info("event=download_started source=owid")

    partial_file = local_file.with_suffix(local_file.suffix + ".part")
    max_attempts = 3
    retryable_statuses = {408, 429, 500, 502, 503, 504}

    for attempt in range(1, max_attempts + 1):
        try:
            with http_client.get(
                SOURCE_URL,
                stream=True,
                timeout=(15, 180),
            ) as response:
                response.raise_for_status()
                with partial_file.open("wb") as file:
                    for chunk in response.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            file.write(chunk)

            with partial_file.open(
                "r", encoding="utf-8-sig", newline=""
            ) as file:
                columns = next(csv.reader(file), [])

            if not {"country", "date"}.issubset(columns):
                raise ValueError(
                    f"Invalid dataset structure. Columns found: {columns}"
                )

            partial_file.replace(local_file)
            break

        except requests.exceptions.RequestException as exc:
            if isinstance(exc, requests.exceptions.HTTPError):
                retryable = (
                    exc.response is not None
                    and exc.response.status_code in retryable_statuses
                )
            else:
                retryable = isinstance(
                    exc,
                    (
                        requests.exceptions.Timeout,
                        requests.exceptions.ConnectionError,
                        requests.exceptions.ChunkedEncodingError,
                    ),
                ) and not isinstance(exc, requests.exceptions.SSLError)

            if not retryable or attempt == max_attempts:
                raise

            delay = 2 ** (attempt - 1)
            logger.warning(
                "event=download_retry attempt=%d max_attempts=%d "
                "delay_seconds=%d error_type=%s",
                attempt, max_attempts, delay, type(exc).__name__,
            )
            sleeper(delay)
        finally:
            partial_file.unlink(missing_ok=True)

    size_mb = local_file.stat().st_size / (1024 * 1024)

    logger.info(
        "event=download_completed file=%s size_megabytes=%.2f",
        local_file,
        size_mb,
    )
    return local_file


def upload_to_bronze(
    s3_client=None,
    *,
    local_file: Path | None = None,
    object_key: str | None = None,
    extracted_at: datetime | None = None,
):
    s3_client = s3_client or create_s3_client()
    local_file = Path(local_file or LOCAL_FILE)
    extracted_at = extracted_at or datetime.now(timezone.utc)
    if object_key is None:
        context = create_run_context(extracted_at, local_file.parent)
        object_key = context.object_key
    logger.info("event=bronze_upload_started bucket=%s", BUCKET_NAME)

    s3_client.upload_file(
        str(local_file),
        BUCKET_NAME,
        object_key,
        ExtraArgs={
            "ContentType": "text/csv",
            "Metadata": {
                "source": "our-world-in-data",
                "extracted_at": extracted_at.isoformat()
            }
        }
    )

    logger.info(
        "event=bronze_upload_completed bucket=%s object_key=%s",
        BUCKET_NAME,
        object_key,
    )


def main():
    try:
        load_dotenv()
        run = create_run_context()
        s3_client = create_s3_client()
        with log_stage(logger, "bronze_ingestion"):
            with log_stage(logger, "initialize_bronze_bucket"):
                ensure_bucket_exists(s3_client, BUCKET_NAME)
            with log_stage(logger, "download_owid_csv"):
                download_data(run.local_file)
            with log_stage(logger, "upload_bronze_object"):
                upload_to_bronze(
                    s3_client,
                    local_file=run.local_file,
                    object_key=run.object_key,
                    extracted_at=run.extracted_at,
                )

            logger.info(
                "event=ingestion_metrics file=%s size_bytes=%d",
                run.local_file.name,
                run.local_file.stat().st_size,
            )
        logger.info("event=pipeline_completed pipeline=bronze_ingestion")

    except Exception:
        logger.exception("event=pipeline_failed pipeline=bronze_ingestion")
        raise


if __name__ == "__main__":
    main()
