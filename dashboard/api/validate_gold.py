"""Compare published continental totals with national Gold records, read-only."""

from math import isclose

from api.repository import GoldRepository, sum_present


def equal(a, b):
    return (
        a is b if a is None or b is None else isclose(a, b, rel_tol=1e-8, abs_tol=1e-5)
    )


def validate(tables):
    errors = []
    countries = tables["country_indicators"]
    for continent in tables["continent_indicators"]:
        members = [c for c in countries if c["continent"] == continent["continent"]]
        for key in ("total_cases", "total_deaths", "population"):
            if not equal(sum_present(members, key), continent[key]):
                errors.append(continent["continent"] + ": " + key)
        if len(members) != continent["reporting_entities"]:
            errors.append(continent["continent"] + ": reporting_entities")
        # Gold uses separate sums for these rates. Match its definition here.
        for key, numerator, denominator, multiplier in (
            ("cases_per_million", "total_cases", "population", 1000000),
            ("deaths_per_million", "total_deaths", "population", 1000000),
            ("fatality_rate", "total_deaths", "total_cases", 100),
        ):
            top, bottom = (
                sum_present(members, numerator),
                sum_present(members, denominator),
            )
            expected = top / bottom * multiplier if top is not None and bottom else None
            if not equal(expected, continent[key]):
                errors.append(continent["continent"] + ": " + key)
    return errors


def main():
    errors = validate(GoldRepository().snapshot())
    if errors:
        raise SystemExit("Divergências: " + ", ".join(errors))
    print(
        "Gold validada. Totais e taxas continentais correspondem aos registros nacionais."
    )


if __name__ == "__main__":
    main()
