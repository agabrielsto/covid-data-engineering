# COVID-19 Global Data Pipeline

![CI](https://github.com/agabrielsto/covid-data-engineering/actions/workflows/ci.yml/badge.svg?branch=feature%2Fpipeline-stability-step-1)

End-to-end data engineering project that ingests, processes, validates and serves global COVID-19 data from [Our World in Data (OWID)](https://ourworldindata.org/coronavirus), using a Medallion architecture and a Power BI reporting layer.

## Analytics Dashboard

The Power BI report connects to PostgreSQL and presents confirmed cases, deaths, case fatality rate, population, geographic coverage, daily global trends, country rankings and continental distribution. A separate Data Quality page has been created. Static review of the PBIP model corrected fatality-rate percentage formatting and changed per-million measures to divide aggregate counts by aggregate population. Power BI Desktop validation remains pending: opening the report raised `System.OutOfMemoryException`; data refresh was not run.

![COVID-19 Global Analytics Dashboard](docs/images/dashboard-overview.png)

## Data Architecture

```mermaid
flowchart TD
    A["OWID CSV"] --> B["Python / Requests"]
    B --> C["Bronze: CSV in SILO / S3"]
    C --> D["DuckDB / SQL"]
    D --> E["Silver: validated Parquet in SILO / S3"]
    E --> F["Gold: local Parquet"]
    F --> G["Country indicators"]
    F --> H["Continent indicators"]
    F --> I["Global daily metrics"]
    G --> J["PostgreSQL"]
    H --> J
    I --> J
    J --> K["Power BI"]
```

Gold reads the latest local Silver artifact; Bronze and Silver are also stored in SILO. Docker Compose runs PostgreSQL and SILO, while the Python pipeline runs in a local virtual environment.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python, Requests | Data ingestion and pipeline execution |
| SQL, DuckDB | Analytical transformations and validation |
| Pandas | Exploratory analysis |
| Apache Parquet | Columnar storage |
| SILO, Boto3 | S3-compatible object storage and access |
| PostgreSQL, Psycopg | Analytical serving and database integration |
| Docker Compose | Local infrastructure |
| Pytest, pytest-cov, Ruff, GitHub Actions | Automated tests, coverage, linting and continuous integration |
| Power BI | Analytical reporting |

## ETL Pipeline

- **Bronze:** stream the OWID CSV, validate required country and date columns, retain a local copy and upload the original dataset to a date-partitioned object key.
- **Silver:** retrieve the latest Bronze object, normalize types with DuckDB SQL, remove invalid country/date records and identical duplicates, reject conflicting country/date records, validate the output and publish Parquet to SILO.
- **Gold:** select the latest local Silver file and build country, continent and global daily Parquet datasets. Calculate rates with division-by-zero protection and retain missing values.
- **Serving:** load the three Gold datasets into PostgreSQL within a transaction. Reject empty inputs and verify row counts.

## Analytical Model

| PostgreSQL table | Grain | Main metrics |
|---|---|---|
| `gold.country_indicators` | One row per country/territory code | Cumulative cases, deaths, population, rates and last observation date |
| `gold.continent_indicators` | One row per continent | Aggregated totals, rates and reporting coverage |
| `gold.global_daily_metrics` | One row per date | New cases, new deaths and reporting coverage |

The daily global aggregation excludes records without country, code or continent. Country indicators use the latest available observation per entity; observation dates can differ. Missing values are not equivalent to zero. Aggregate per-million rates may be affected by incomplete population and case coverage.

## Data Quality and Observability

- Required country/date fields and unique country/date keys in Silver.
- Identical duplicate removal and rejection of conflicting records.
- Empty dataset checks, row-count validation and transactional loading.
- Reporting coverage counts and preservation of missing metrics.
- Stage start, completion, duration, failure and operational metrics in logs.
- S3 bucket access checks before ingestion and transformation.
- Silver S3 metadata links each Parquet object to its Bronze source; Gold writes a per-run `manifest.json` with source and output row counts.

See [data quality rules](docs/data_quality.md), [architecture notes](docs/architecture.md) and the [data dictionary](docs/data_dictionary.md).

## Project Structure

Selected paths:

```text
.github/workflows/ci.yml
docs/
scripts/inspect_silver.py
sql/
src/
  analysis/
  ingestion/ingest_owid.py
  silver/transform_covid.py
  gold/build_country_indicators.py
  gold/load_gold_postgres.py
  utils/observability.py
  utils/s3.py
tests/
.env.example
docker-compose.yml
requirements.txt
README.md
```

## Getting Started

Prerequisites: Git, Python 3.14, Docker with Compose and internet access.

### 1. Set up the environment (Windows PowerShell)

```powershell
git clone https://github.com/agabrielsto/covid-data-engineering.git
cd covid-data-engineering
git switch feature/pipeline-stability-step-1
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Configure local credentials in `.env`. Never commit this file.
`SILVER_INVALID_CONVERSION_RATE_THRESHOLD` sets the per-column invalid cast warning threshold (default: `0.01`, or 1%). The threshold logs a warning and does not stop the transformation.

### 2. Start infrastructure

```powershell
docker compose up -d
docker compose ps
```

The Bronze and Silver pipeline stages create their buckets in SILO when missing. The S3 API uses port 9000; PostgreSQL uses the host port configured in `PG_PORT`. Check PostgreSQL readiness with `docker compose ps`.

### 3. Run the pipeline

```powershell
python -m src.ingestion.ingest_owid
python -m src.silver.transform_covid
python -m src.gold.build_country_indicators
python -m src.gold.load_gold_postgres
```

Run these commands from the repository root, in order. Each stage depends on the previous stage's artifacts.

### 4. Run tests

```powershell
python -m pytest -v --cov=src --cov-report=term-missing
python -m ruff check
```

Integration tests require the configured PostgreSQL and S3 services. GitHub Actions runs the test suite on Ubuntu with both services.

### 5. Connect Power BI

Use the PostgreSQL connector with the host, port and database configured in `.env`. Import the required tables from the `gold` schema. Do not expose database credentials in report documentation.

## Testing and CI

Tests cover type conversion, schema drift, invalid conversion monitoring, duplicate handling, validation, Gold calculations, missing values, PostgreSQL loading, idempotence, rollback, logging and S3 bucket checks. CI runs Ruff and the test suite with a coverage report on pushes and pull requests.

## Results

Historical local run on November 27, 2026 (not a benchmark of the latest commit):

| Metric | Observed result |
|---|---:|
| Source CSV | 178.01 MiB |
| Silver records | 635,097 |
| Duplicate country/date keys after validation | 0 |
| Gold country/territory entities | 239 |
| Latest source observation | 2026-11-08 |
| Local tests at that stage | 21 passed |

Results depend on the source snapshot. The latest expanded test suite and end-to-end performance should be measured separately.

## Roadmap

- Reopen the PBIP report in Power BI Desktop and validate the updated DAX measures and filter interactions after resolving the Desktop memory error.

---

Portfolio project focused on data engineering, reproducibility, data quality and analytical delivery.
