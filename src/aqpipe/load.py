"""Load: parse raw files into the staging table with an idempotent upsert."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from aqpipe.config import POLLUTANT_CODES, POLLUTANTS
from aqpipe.db import Database

UPSERT = """
INSERT INTO stg_air_quality (city, measured_at, measured_date, pollutant, value, source_file)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT (city, measured_at, pollutant) DO UPDATE SET
    value = excluded.value,
    measured_date = excluded.measured_date,
    source_file = excluded.source_file
"""

MAX_PLAUSIBLE = 2000.0  # µg/m³; anything above is a sensor or model error


@dataclass(frozen=True)
class Parsed:
    rows: list[tuple]
    skipped: int


def parse_raw(path: Path, city: str) -> Parsed:
    """Wide API format (one list per pollutant) -> long rows. Invalid values are skipped.

    Two kinds of invalid data:
    - single bad values: missing, NaN, negative or implausibly high;
    - "flat zero" days: every hour of a pollutant is exactly 0. The API returns this
      for days not computed yet. Skipping them keeps the watermark before that day,
      so the next run fetches it again once the real values exist.
    """
    hourly = json.loads(path.read_text(encoding="utf-8"))["hourly"]
    times: list[str] = hourly["time"]
    rows, skipped = [], 0
    for code in POLLUTANT_CODES:
        values = hourly.get(code) or [None] * len(times)
        by_day: dict[str, list[tuple[str, float]]] = {}
        for measured_at, value in zip(times, values, strict=True):
            if value is None or not math.isfinite(value) or not 0 <= value <= MAX_PLAUSIBLE:
                skipped += 1
                continue
            by_day.setdefault(measured_at[:10], []).append((measured_at, float(value)))
        for day, points in by_day.items():
            if all(value == 0 for _, value in points):
                skipped += len(points)
                continue
            rows.extend((city, at, day, code, value, path.name) for at, value in points)
    return Parsed(rows, skipped)


def init_schema(db: Database) -> None:
    db.run_script("schema.sql")
    db.execute("DELETE FROM ref_guidelines")
    db.executemany(
        "INSERT INTO ref_guidelines (pollutant, label, guideline) VALUES (?, ?, ?)",
        [(p.code, p.label, p.guideline) for p in POLLUTANTS],
    )


def load_file(db: Database, path: Path, city: str) -> Parsed:
    parsed = parse_raw(path, city)
    db.executemany(UPSERT, parsed.rows)
    db.execute(
        "INSERT INTO load_log (source_file, city, loaded_at, rows_loaded, rows_skipped) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            path.as_posix(),
            city,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            len(parsed.rows),
            parsed.skipped,
        ),
    )
    return parsed


def watermark(db: Database, city: str) -> str | None:
    """Last day already loaded for a city (the incremental load restarts from it)."""
    (value,) = db.query("SELECT MAX(measured_date) FROM stg_air_quality WHERE city = ?", (city,))[0]
    return value
