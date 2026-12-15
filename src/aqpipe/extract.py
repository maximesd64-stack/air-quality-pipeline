"""Extract: call the Open-Meteo API and land the raw JSON, untouched.

Raw files are immutable and named after what they contain, so any later stage can
be replayed from them without calling the API again.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx

from aqpipe.config import API_URL, POLLUTANT_CODES, City

log = logging.getLogger(__name__)


class ExtractError(RuntimeError):
    pass


class _Retryable(Exception):
    pass


class Extractor:
    def __init__(
        self,
        raw_dir: Path,
        client: httpx.Client | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.raw_dir = raw_dir
        self.client = client or httpx.Client(timeout=30)
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds
        self.sleep = sleep

    def _get(self, params: dict[str, str]) -> dict:
        for attempt in range(self.max_retries + 1):
            try:
                response = self.client.get(API_URL, params=params)
                if response.status_code == 429 or response.status_code >= 500:
                    raise _Retryable(f"HTTP {response.status_code}")
                response.raise_for_status()  # other 4xx: our request is wrong, do not retry
                return response.json()
            except (httpx.TransportError, _Retryable) as exc:
                if attempt == self.max_retries:
                    raise ExtractError(f"giving up after {attempt + 1} attempts: {exc}") from exc
                delay = self.backoff_seconds * 2**attempt  # exponential backoff
                log.warning("attempt %d failed (%s), retrying in %.1fs", attempt + 1, exc, delay)
                self.sleep(delay)
        raise AssertionError("unreachable")

    def fetch(self, city: City, start: date, end: date) -> Path:
        payload = self._get(
            {
                "latitude": str(city.latitude),
                "longitude": str(city.longitude),
                "hourly": ",".join(POLLUTANT_CODES),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "timezone": "UTC",
            }
        )
        if "hourly" not in payload or "time" not in payload["hourly"]:
            raise ExtractError(f"{city.slug}: unexpected response shape {sorted(payload)}")

        path = self.raw_dir / f"city={city.slug}" / f"{start.isoformat()}_{end.isoformat()}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)  # atomic: a crash never leaves a half-written raw file
        return path
