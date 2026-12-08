import csv
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import boto3
import requests
from botocore.config import Config
from dotenv import load_dotenv

from src.utils.observability import get_logger, log_stage
from src.utils.s3 import validate_bucket_access

load_dotenv()

SOURCE_URL = "https://catalog.ourworldindata.org/garden/covid/latest/compact/compact.csv"
BUCKET_NAME = "bronze"

EXTRACTED_AT = datetime.now(timezone.utc)
INGESTION_DATE = EXTRACTED_AT.strftime("%Y-%m-%d")
TIMESTAMP = EXTRACTED_AT.strftime("%Y%m%dT%H%M%SZ")

LOCAL_DIR = Path("data/bronze")
LOCAL_DIR.mkdir(parents=True, exist_ok=True)

FILE_NAME = f"owid_covid_compact_{TIMESTAMP}.csv"
LOCAL_FILE = LOCAL_DIR / FILE_NAME

OBJECT_KEY = (
    f"owid/covid/ingestion_date={INGESTION_DATE}/{FILE_NAME}"
)

logger = get_logger(__name__)

s3 = boto3.client(
    "s3",
    endpoint_url=os.getenv("S3_ENDPOINT_URL"),
    aws_access_key_id=os.getenv("S3_ACCESS_KEY"),
    aws_secret_access_key=os.getenv("S3_SECRET_KEY"),
    region_name=os.getenv("AWS_DEFAULT_REGION"),
    config=Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"}
    )
)


def download_data():
    logger.info("event=download_started source=owid")

    partial_file = LOCAL_FILE.with_suffix(LOCAL_FILE.suffix + ".part")
    max_attempts = 3
    retryable_statuses = {408, 429, 500, 502, 503, 504}

    for attempt in range(1, max_attempts + 1):
        try:
            with requests.get(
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

            partial_file.replace(LOCAL_FILE)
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
            time.sleep(delay)
        finally:
            partial_file.unlink(missing_ok=True)

    size_mb = LOCAL_FILE.stat().st_size / (1024 * 1024)

    logger.info(
        "event=download_completed file=%s size_megabytes=%.2f",
        LOCAL_FILE,
        size_mb,
    )


def upload_to_bronze():
    logger.info("event=bronze_upload_started bucket=%s", BUCKET_NAME)

    s3.upload_file(
        str(LOCAL_FILE),
        BUCKET_NAME,
        OBJECT_KEY,
        ExtraArgs={
            "ContentType": "text/csv",
            "Metadata": {
                "source": "our-world-in-data",
                "extracted_at": EXTRACTED_AT.isoformat()
            }
        }
    )

    logger.info(
        "event=bronze_upload_completed bucket=%s object_key=%s",
        BUCKET_NAME,
        OBJECT_KEY,
    )


def main():
    try:
        with log_stage(logger, "bronze_ingestion"):
            with log_stage(logger, "validate_bronze_bucket"):
                validate_bucket_access(s3, BUCKET_NAME)
            with log_stage(logger, "download_owid_csv"):
                download_data()
            with log_stage(logger, "upload_bronze_object"):
                upload_to_bronze()

            logger.info(
                "event=ingestion_metrics file=%s size_bytes=%d",
                LOCAL_FILE.name,
                LOCAL_FILE.stat().st_size,
            )
        logger.info("event=pipeline_completed pipeline=bronze_ingestion")

    except Exception:
        logger.exception("event=pipeline_failed pipeline=bronze_ingestion")
        raise


if __name__ == "__main__":
    main()
