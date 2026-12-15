import json
import os
from datetime import date
from pathlib import Path

import httpx
import pytest

from aqpipe.config import CITIES, Settings
from aqpipe.db import Database
from aqpipe.extract import Extractor

FIXTURES = Path(__file__).parent / "fixtures"
# Recorded real API responses for 10-12 December 2026.
RECORDED = {"48.8566": "paris", "45.764": "lyon"}
TODAY = date(2026, 12, 13)


class FakeApi:
    """Serves the recorded responses and counts calls."""

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        self.calls.append(params)
        name = RECORDED[params["latitude"]]
        payload = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
        return httpx.Response(200, json=payload)


@pytest.fixture
def api():
    return FakeApi()


TABLES = (
    "mart_city_summary",
    "mart_exceedances",
    "mart_daily",
    "stg_air_quality",
    "load_log",
    "ref_guidelines",
)


@pytest.fixture
def settings(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'w.db').as_posix()}"
    if url.startswith("postgresql"):  # a shared server: start every test from empty tables
        db = Database(url)
        for table in TABLES:
            db.execute(f"DROP TABLE IF EXISTS {table}")
        db.close()
    cities = tuple(c for c in CITIES if c.slug in ("paris", "lyon"))
    return Settings(database_url=url, data_dir=tmp_path, cities=cities)


@pytest.fixture
def extractor(settings, api):
    client = httpx.Client(transport=httpx.MockTransport(api))
    return Extractor(settings.raw_dir, client=client, sleep=lambda s: None)
