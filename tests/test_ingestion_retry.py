from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest
import requests


@pytest.fixture
def ingestion(monkeypatch, tmp_path):
    # Avoid credential discovery and network calls during module import.
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("S3_ACCESS_KEY", "test")
    monkeypatch.setenv("S3_SECRET_KEY", "test")
    monkeypatch.setenv("S3_ENDPOINT_URL", "http://localhost:9000")
    from src.ingestion import ingest_owid

    monkeypatch.setattr(ingest_owid, "LOCAL_FILE", tmp_path / "source.csv")
    monkeypatch.setattr(ingest_owid.time, "sleep", MagicMock())
    return ingest_owid


def response(chunks=None, status=200):
    result = MagicMock()
    result.__enter__.return_value = result
    if status != 200:
        http_response = requests.Response()
        http_response.status_code = status
        result.raise_for_status.side_effect = requests.HTTPError(
            response=http_response
        )
    result.iter_content.return_value = iter(
        chunks if chunks is not None else [b"country,date\nBrazil,2020-01-01\n"]
    )
    return result


def test_run_context_assigns_execution_paths(ingestion, tmp_path):
    timestamp = datetime(2026, 12, 14, 12, 30, tzinfo=timezone.utc)
    run = ingestion.create_run_context(timestamp, tmp_path / "bronze")

    assert run.local_file.name == "owid_covid_compact_20261214T123000Z.csv"
    assert run.object_key.endswith(run.local_file.name)
    assert run.local_file.parent.is_dir()


def test_retry_transient_http(ingestion, monkeypatch):
    get = MagicMock(side_effect=[response(status=503), response()])
    monkeypatch.setattr(ingestion.requests, "get", get)
    ingestion.download_data()
    assert get.call_count == 2
    ingestion.time.sleep.assert_called_once_with(1)
    assert ingestion.LOCAL_FILE.read_bytes().startswith(b"country,date")
    assert not ingestion.LOCAL_FILE.with_suffix(".csv.part").exists()


def test_retry_exhaustion(ingestion, monkeypatch):
    get = MagicMock(side_effect=requests.Timeout("timeout"))
    monkeypatch.setattr(ingestion.requests, "get", get)
    with pytest.raises(requests.Timeout):
        ingestion.download_data()
    assert get.call_count == 3
    assert [call.args for call in ingestion.time.sleep.call_args_list] == [(1,), (2,)]
    assert not ingestion.LOCAL_FILE.exists()


def test_permanent_http_failure(ingestion, monkeypatch):
    get = MagicMock(return_value=response(status=404))
    monkeypatch.setattr(ingestion.requests, "get", get)
    with pytest.raises(requests.HTTPError):
        ingestion.download_data()
    assert get.call_count == 1
    ingestion.time.sleep.assert_not_called()


def test_invalid_header_not_retried(ingestion, monkeypatch):
    get = MagicMock(return_value=response([b"wrong,header\n"]))
    monkeypatch.setattr(ingestion.requests, "get", get)
    with pytest.raises(ValueError):
        ingestion.download_data()
    assert get.call_count == 1
    assert not ingestion.LOCAL_FILE.exists()
    assert not ingestion.LOCAL_FILE.with_suffix(".csv.part").exists()


def test_interrupted_stream_restarts_download(ingestion, monkeypatch):
    def broken_stream():
        yield b"country,date\npartial"
        raise requests.exceptions.ChunkedEncodingError("interrupted")

    broken = response()
    broken.iter_content.return_value = broken_stream()
    get = MagicMock(side_effect=[broken, response()])
    monkeypatch.setattr(ingestion.requests, "get", get)
    ingestion.download_data()
    assert get.call_count == 2
    assert ingestion.LOCAL_FILE.read_bytes() == b"country,date\nBrazil,2020-01-01\n"
    assert not ingestion.LOCAL_FILE.with_suffix(".csv.part").exists()
