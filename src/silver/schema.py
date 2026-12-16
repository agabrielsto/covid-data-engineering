"""Silver source contract and SQL derived from that contract."""

from __future__ import annotations

FIELD_CASTS = (
    ("date", "DATE"),
    ("total_cases", "DOUBLE"),
    ("new_cases", "DOUBLE"),
    ("new_cases_smoothed", "DOUBLE"),
    ("total_cases_per_million", "DOUBLE"),
    ("new_cases_per_million", "DOUBLE"),
    ("new_cases_smoothed_per_million", "DOUBLE"),
    ("total_deaths", "DOUBLE"),
    ("new_deaths", "DOUBLE"),
    ("new_deaths_smoothed", "DOUBLE"),
    ("total_deaths_per_million", "DOUBLE"),
    ("new_deaths_per_million", "DOUBLE"),
    ("new_deaths_smoothed_per_million", "DOUBLE"),
    ("excess_mortality", "DOUBLE"),
    ("excess_mortality_cumulative", "DOUBLE"),
    ("excess_mortality_cumulative_absolute", "DOUBLE"),
    ("excess_mortality_cumulative_per_million", "DOUBLE"),
    ("hosp_patients", "DOUBLE"),
    ("hosp_patients_per_million", "DOUBLE"),
    ("weekly_hosp_admissions", "DOUBLE"),
    ("weekly_hosp_admissions_per_million", "DOUBLE"),
    ("icu_patients", "DOUBLE"),
    ("icu_patients_per_million", "DOUBLE"),
    ("weekly_icu_admissions", "DOUBLE"),
    ("weekly_icu_admissions_per_million", "DOUBLE"),
    ("stringency_index", "DOUBLE"),
    ("reproduction_rate", "DOUBLE"),
    ("total_tests", "DOUBLE"),
    ("new_tests", "DOUBLE"),
    ("total_tests_per_thousand", "DOUBLE"),
    ("new_tests_per_thousand", "DOUBLE"),
    ("new_tests_smoothed", "DOUBLE"),
    ("new_tests_smoothed_per_thousand", "DOUBLE"),
    ("positive_rate", "DOUBLE"),
    ("tests_per_case", "DOUBLE"),
    ("total_vaccinations", "DOUBLE"),
    ("people_vaccinated", "DOUBLE"),
    ("people_fully_vaccinated", "DOUBLE"),
    ("total_boosters", "DOUBLE"),
    ("new_vaccinations", "DOUBLE"),
    ("new_vaccinations_smoothed", "DOUBLE"),
    ("total_vaccinations_per_hundred", "DOUBLE"),
    ("people_vaccinated_per_hundred", "DOUBLE"),
    ("people_fully_vaccinated_per_hundred", "DOUBLE"),
    ("total_boosters_per_hundred", "DOUBLE"),
    ("new_vaccinations_smoothed_per_million", "DOUBLE"),
    ("new_people_vaccinated_smoothed", "DOUBLE"),
    ("new_people_vaccinated_smoothed_per_hundred", "DOUBLE"),
    ("population", "DOUBLE"),
    ("population_density", "DOUBLE"),
    ("median_age", "DOUBLE"),
    ("life_expectancy", "DOUBLE"),
    ("gdp_per_capita", "DOUBLE"),
    ("extreme_poverty", "DOUBLE"),
    ("diabetes_prevalence", "DOUBLE"),
    ("handwashing_facilities", "DOUBLE"),
    ("hospital_beds_per_thousand", "DOUBLE"),
    ("human_development_index", "DOUBLE"),
)

REQUIRED_SOURCE_COLUMNS = frozenset(
    {"country", *(name for name, _ in FIELD_CASTS)}
)


def build_cleaned_ctes(source_path: str) -> str:
    """Build the Silver normalization SQL from the declared field contract."""
    escaped_path = source_path.replace("'", "''")
    casts = ",\n        ".join(
        f"TRY_CAST({name} AS {kind}) AS {name}"
        for name, kind in FIELD_CASTS
    )
    return f"""WITH source AS (
    SELECT *
    FROM read_csv(
        '{escaped_path}', header=true, delim=',', quote='"',
        escape='"', all_varchar=true, sample_size=-1
    )
),
cleaned AS (
    SELECT * REPLACE (
        NULLIF(TRIM(country), '') AS country,
        {casts}
    )
    FROM source
)"""


def inspect_source_schema(connection, source_path: str, logger) -> set[str]:
    """Check consumed columns and report source additions."""
    escaped_path = source_path.replace("'", "''")
    columns = {
        row[0]
        for row in connection.execute(
            f"""DESCRIBE SELECT * FROM read_csv(
                '{escaped_path}', header=true, delim=',', quote='"',
                escape='"', all_varchar=true, sample_size=-1
            )"""
        ).fetchall()
    }
    missing = sorted(REQUIRED_SOURCE_COLUMNS - columns)
    if missing:
        raise ValueError(
            "Silver source schema is missing consumed columns: "
            + ", ".join(missing)
        )

    added = sorted(columns - REQUIRED_SOURCE_COLUMNS)
    if added:
        logger.info(
            "event=silver_schema_drift added_columns=%s", ",".join(added)
        )
    return columns
