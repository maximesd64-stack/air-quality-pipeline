"""Data quality checks, run after every load. A failed check fails the pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from aqpipe.config import POLLUTANT_CODES, City
from aqpipe.db import Database


@dataclass(frozen=True)
class Check:
    name: str
    status: str  # "pass" | "warn" | "fail"
    detail: str


def run_checks(db: Database, cities: tuple[City, ...], today: date) -> list[Check]:
    checks: list[Check] = []

    (rows,) = db.query("SELECT COUNT(*) FROM stg_air_quality")[0]
    checks.append(Check("not_empty", "pass" if rows else "fail", f"{rows} rows in staging"))

    present = {c for (c,) in db.query("SELECT DISTINCT city FROM stg_air_quality")}
    missing = sorted({c.slug for c in cities} - present)
    checks.append(
        Check(
            "all_cities_present",
            "fail" if missing else "pass",
            f"missing: {', '.join(missing)}" if missing else f"{len(present)} cities",
        )
    )

    unknown = [p for (p,) in db.query("SELECT DISTINCT pollutant FROM stg_air_quality")]
    unknown = sorted(set(unknown) - set(POLLUTANT_CODES))
    checks.append(
        Check("known_pollutants", "fail" if unknown else "pass", ", ".join(unknown) or "ok")
    )

    (out_of_range,) = db.query(
        "SELECT COUNT(*) FROM stg_air_quality WHERE value < 0 OR value > 2000"
    )[0]
    checks.append(
        Check(
            "values_in_range",
            "fail" if out_of_range else "pass",
            f"{out_of_range} values outside [0, 2000] µg/m³",
        )
    )

    # A whole day at exactly zero means "not computed yet", not clean air.
    zero_days = db.query(
        "SELECT city, pollutant, measured_date FROM stg_air_quality "
        "GROUP BY city, pollutant, measured_date HAVING MAX(value) = 0"
    )
    checks.append(
        Check(
            "no_flat_zero_days",
            "fail" if zero_days else "pass",
            f"{len(zero_days)} city-days entirely at 0" if zero_days else "ok",
        )
    )

    # Completeness: share of past days with all 24 hours, per city and pollutant.
    day_rows = db.query(
        "SELECT COUNT(*) FROM stg_air_quality WHERE measured_date < ? "
        "GROUP BY city, pollutant, measured_date",
        (today.isoformat(),),
    )
    if day_rows:
        complete = sum(1 for (hours,) in day_rows if hours == 24) / len(day_rows)
        status = "pass" if complete >= 0.95 else "warn" if complete >= 0.8 else "fail"
        checks.append(Check("completeness", status, f"{complete:.1%} of days have 24 hours"))

    # Freshness: every city must have data from the last 3 days.
    limit = (today - timedelta(days=3)).isoformat()
    stale = [
        f"{city} ({last})"
        for city, last in db.query(
            "SELECT city, MAX(measured_date) FROM stg_air_quality GROUP BY city"
        )
        if last < limit
    ]
    checks.append(
        Check(
            "freshness",
            "fail" if stale else "pass",
            f"stale: {', '.join(stale)}" if stale else f"all cities have data after {limit}",
        )
    )
    return checks


def failed(checks: list[Check]) -> list[Check]:
    return [c for c in checks if c.status == "fail"]
