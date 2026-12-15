from datetime import date

import httpx
import pytest

from aqpipe.config import CITIES
from aqpipe.extract import ExtractError, Extractor

PARIS = CITIES[0]
OK = {"hourly": {"time": ["2026-12-10T00:00"], "pm2_5": [10.0]}}


def extractor_with(responses, tmp_path, delays):
    queue = list(responses)

    def handler(request):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Extractor(tmp_path, client=client, max_retries=3, sleep=delays.append), queue


def test_retries_with_exponential_backoff(tmp_path):
    delays = []
    extractor, queue = extractor_with(
        [httpx.Response(503), httpx.ConnectError("boom"), httpx.Response(200, json=OK)],
        tmp_path,
        delays,
    )
    path = extractor.fetch(PARIS, date(2026, 12, 10), date(2026, 12, 10))
    assert path.exists()
    assert delays == [1.0, 2.0]
    assert queue == []


def test_client_errors_are_not_retried(tmp_path):
    delays = []
    extractor, _ = extractor_with([httpx.Response(400)], tmp_path, delays)
    with pytest.raises(httpx.HTTPStatusError):
        extractor.fetch(PARIS, date(2026, 12, 10), date(2026, 12, 10))
    assert delays == []


def test_gives_up_after_max_retries(tmp_path):
    delays = []
    extractor, _ = extractor_with([httpx.Response(500)] * 4, tmp_path, delays)
    with pytest.raises(ExtractError, match="4 attempts"):
        extractor.fetch(PARIS, date(2026, 12, 10), date(2026, 12, 10))
    assert delays == [1.0, 2.0, 4.0]


def test_rejects_unexpected_payload(tmp_path):
    extractor, _ = extractor_with([httpx.Response(200, json={"error": True})], tmp_path, [])
    with pytest.raises(ExtractError, match="unexpected"):
        extractor.fetch(PARIS, date(2026, 12, 10), date(2026, 12, 10))
