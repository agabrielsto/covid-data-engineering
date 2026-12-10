CREATE SCHEMA IF NOT EXISTS gold;

CREATE TABLE IF NOT EXISTS gold.country_indicators (
    country VARCHAR NOT NULL,
    code VARCHAR PRIMARY KEY,
    continent VARCHAR NOT NULL,
    last_updated DATE,
    total_cases DOUBLE PRECISION,
    total_deaths DOUBLE PRECISION,
    population DOUBLE PRECISION,
    cases_per_million DOUBLE PRECISION,
    deaths_per_million DOUBLE PRECISION,
    fatality_rate DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS gold.continent_indicators (
    continent VARCHAR PRIMARY KEY,
    last_updated DATE,
    total_cases DOUBLE PRECISION,
    total_deaths DOUBLE PRECISION,
    population DOUBLE PRECISION,
    cases_per_million DOUBLE PRECISION,
    deaths_per_million DOUBLE PRECISION,
    fatality_rate DOUBLE PRECISION,
    reporting_entities BIGINT,
    entities_with_cases BIGINT,
    entities_with_deaths BIGINT
);

CREATE TABLE IF NOT EXISTS gold.global_daily_metrics (
    date DATE PRIMARY KEY,
    new_cases DOUBLE PRECISION,
    new_deaths DOUBLE PRECISION,
    reporting_entities BIGINT,
    entities_with_cases BIGINT,
    entities_with_deaths BIGINT
);
