"""Orchestration: extract -> load -> transform -> check -> report, with timings."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from aqpipe.config import Settings
from aqpipe.db import Database
from aqpipe.extract import Extractor
from aqpipe.load import init_schema, load_file, watermark
from aqpipe.quality import Check, failed, run_checks
from aqpipe.report import build_report

log = logging.getLogger(__name__)


@dataclass
class RunSummary:
    files: list[Path] = field(default_factory=list)
    rows_loaded: int = 0
    rows_skipped: int = 0
    checks: list[Check] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    report: Path | None = None

    @property
    def ok(self) -> bool:
        return not failed(self.checks)


@contextmanager
def _step(summary: RunSummary, name: str) -> Iterator[None]:
    started = time.perf_counter()
    yield
    summary.timings[name] = round(time.perf_counter() - started, 3)
    log.info("%-10s %.2fs", name, summary.timings[name])


def run(
    settings: Settings,
    days: int = 30,
    today: date | None = None,
    extractor: Extractor | None = None,
) -> RunSummary:
    today = today or date.today()
    end = today - timedelta(days=1)  # today is still incomplete
    extractor = extractor or Extractor(settings.raw_dir)
    db = Database(settings.database_url)
    summary = RunSummary()
    try:
        init_schema(db)

        with _step(summary, "extract"):
            for city in settings.cities:
                # Incremental: restart from the last loaded day (it may have been partial).
                last = watermark(db, city.slug)
                earliest = today - timedelta(days=days)
                start = max(earliest, date.fromisoformat(last)) if last else earliest
                if start > end:
                    log.info("%s: up to date", city.slug)
                    continue
                summary.files.append(extractor.fetch(city, start, end))

        with _step(summary, "load"):
            for path in summary.files:
                city = path.parent.name.removeprefix("city=")
                parsed = load_file(db, path, city)
                summary.rows_loaded += len(parsed.rows)
                summary.rows_skipped += parsed.skipped

        with _step(summary, "transform"):
            db.run_script("marts.sql")

        with _step(summary, "check"):
            summary.checks = run_checks(db, settings.cities, today)

        with _step(summary, "report"):
            report_dir = settings.data_dir / "report"
            report_dir.mkdir(parents=True, exist_ok=True)
            summary.report = report_dir / "index.html"
            summary.report.write_text(build_report(db, summary.checks), encoding="utf-8")
    finally:
        db.close()
    return summary
