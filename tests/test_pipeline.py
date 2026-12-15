import json

import pytest

from aqpipe.db import Database
from aqpipe.load import parse_raw
from aqpipe.pipeline import run
from aqpipe.quality import run_checks

from .conftest import FIXTURES, TODAY

HOURS, POLLUTANTS, CITIES, DAYS = 72, 4, 2, 3


@pytest.fixture
def first_run(settings, extractor):
    return run(settings, days=3, today=TODAY, extractor=extractor)


def test_end_to_end(first_run, settings, api):
    assert first_run.ok, first_run.checks
    assert first_run.rows_loaded == HOURS * POLLUTANTS * CITIES
    assert first_run.rows_skipped == 0
    assert {c["start_date"] for c in api.calls} == {"2026-12-10"}
    assert {c["end_date"] for c in api.calls} == {"2026-12-12"}  # yesterday, not today
    # Raw files are landed untouched and named after their content.
    raw = settings.raw_dir / "city=paris" / "2026-12-10_2026-12-12.json"
    assert json.loads(raw.read_text())["hourly"]["time"][0] == "2026-12-10T00:00"
    html = first_run.report.read_text(encoding="utf-8")
    assert "Paris" in html and "<svg" in html and "Valeur guide OMS" in html


def test_rerun_is_idempotent_and_incremental(first_run, settings, extractor, api):
    second = run(settings, days=3, today=TODAY, extractor=extractor)
    # Restarts from the watermark (last loaded day), not from the beginning.
    assert {c["start_date"] for c in api.calls[CITIES:]} == {"2026-12-12"}
    db = Database(settings.database_url)
    (count,) = db.query("SELECT COUNT(*) FROM stg_air_quality")[0]
    db.close()
    assert count == HOURS * POLLUTANTS * CITIES  # the overlap was upserted, not duplicated
    assert second.ok


def test_marts(first_run, settings):
    db = Database(settings.database_url)
    try:
        rows = db.query("SELECT COUNT(*) FROM mart_daily")[0][0]
        assert rows == CITIES * DAYS * POLLUTANTS

        # PM2.5: daily mean of the 24 hourly values.
        hourly = json.loads((FIXTURES / "paris.json").read_text())["hourly"]
        day1 = hourly["pm2_5"][:24]
        (mart_value,) = db.query(
            "SELECT daily_value FROM mart_daily "
            "WHERE city = 'paris' AND pollutant = 'pm2_5' AND measured_date = '2026-12-10'"
        )[0]
        assert mart_value == pytest.approx(sum(day1) / 24)

        # Ozone: daily maximum of the 8-hour rolling mean (WHO definition).
        ozone = hourly["ozone"]
        rolling = [
            sum(ozone[max(0, i - 7) : i + 1]) / len(ozone[max(0, i - 7) : i + 1])
            for i in range(len(ozone))
        ]
        (mart_ozone,) = db.query(
            "SELECT daily_value FROM mart_daily "
            "WHERE city = 'paris' AND pollutant = 'ozone' AND measured_date = '2026-12-11'"
        )[0]
        assert mart_ozone == pytest.approx(max(rolling[24:48]))

        ranks = db.query("SELECT city, pm2_5_rank FROM mart_city_summary ORDER BY pm2_5_rank")
        assert sorted(r for _, r in ranks) == [1, 2]
    finally:
        db.close()


def test_invalid_values_are_skipped(tmp_path):
    payload = {
        "hourly": {
            "time": ["2026-12-10T00:00", "2026-12-10T01:00"],
            "pm2_5": [12.5, None],
            "pm10": [-3, 20.0],
            "nitrogen_dioxide": [float("nan"), 9999],
            "ozone": [40.0, 41.0],
        }
    }
    path = tmp_path / "x.json"
    path.write_text(json.dumps(payload))
    parsed = parse_raw(path, "paris")
    assert parsed.skipped == 4  # None, negative, NaN, implausible
    assert len(parsed.rows) == 4


def test_quality_checks_catch_problems(first_run, settings):
    db = Database(settings.database_url)
    try:
        db.execute(
            "INSERT INTO stg_air_quality VALUES ('paris', '2026-12-09T00:00', '2026-12-09', "
            "'pm2_5', 5000, 'manual')"
        )
        checks = {c.name: c for c in run_checks(db, settings.cities, TODAY)}
        assert checks["values_in_range"].status == "fail"
        assert checks["completeness"].status in ("warn", "pass")

        from datetime import date

        late = {c.name: c for c in run_checks(db, settings.cities, date(2027, 1, 31))}
        assert late["freshness"].status == "fail"
    finally:
        db.close()


def test_flat_zero_days_are_treated_as_missing(tmp_path):
    times = [f"2026-12-1{d}T{h:02d}:00" for d in (3, 4) for h in range(24)]
    real_day = [10.0 + h for h in range(24)]
    payload = {
        "hourly": {
            "time": times,
            **{
                code: real_day + [0.0] * 24
                for code in ("pm2_5", "pm10", "nitrogen_dioxide", "ozone")
            },
        }
    }
    path = tmp_path / "z.json"
    path.write_text(json.dumps(payload))
    parsed = parse_raw(path, "paris")
    assert {row[2] for row in parsed.rows} == {"2026-12-13"}  # the all-zero day is dropped
    assert parsed.skipped == 4 * 24


def test_quality_check_flags_zero_days(first_run, settings):
    db = Database(settings.database_url)
    try:
        db.executemany(
            "INSERT INTO stg_air_quality VALUES ('lyon', ?, '2026-12-09', 'pm10', 0, 'manual')",
            [(f"2026-12-09T{h:02d}:00",) for h in range(24)],
        )
        checks = {c.name: c for c in run_checks(db, settings.cities, TODAY)}
        assert checks["no_flat_zero_days"].status == "fail"
    finally:
        db.close()
