"""Official keyless US hazard sources — fetch + TTL cache.

Two public, free, keyless U.S. government APIs (no login, no API key, no scraping):

  * USGS Earthquake API      GET https://earthquake.usgs.gov/fdsnws/event/1/query
                             FDSN event query, GeoJSON output. Supports latitude/longitude/maxradiuskm,
                             bounding box, starttime/endtime, minmagnitude, orderby, limit.
  * NWS / NOAA Active Alerts GET https://api.weather.gov/alerts/active
                             Active weather, flood, fire, heat, wind and winter alerts as GeoJSON.
                             NWS asks clients to send a declarative identifying User-Agent header
                             (and no API key is needed).

Nothing is stored; identical upstream queries are cached in-process for a short TTL.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

import httpx

USER_AGENT = os.environ.get(
    "API_USER_AGENT", "supply-chain-hazard-api/1.0 (https://api.market)"
)
USGS_QUERY_URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
NWS_ACTIVE_ALERTS_URL = "https://api.weather.gov/alerts/active"

_MISSING = object()


class SourceError(Exception):
    """An upstream (USGS / NWS) API failed or returned an unusable response."""


class UpstreamInputError(ValueError):
    """The upstream API explicitly rejected a query parameter (HTTP 400)."""


class TTLCache:
    """Tiny thread-safe in-process cache with per-entry expiry."""

    def __init__(self) -> None:
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: Any) -> Any:
        with self._lock:
            item = self._data.get(key)
            if item is None:
                return _MISSING
            expires_at, value = item
            if expires_at <= time.monotonic():
                self._data.pop(key, None)
                return _MISSING
            return value

    def set(self, key: Any, value: Any, ttl: float) -> None:
        if ttl <= 0:
            return
        with self._lock:
            self._data[key] = (time.monotonic() + ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


_CACHE = TTLCache()


def clear_cache() -> None:
    _CACHE.clear()


def _short_error(resp: httpx.Response) -> str:
    try:
        body = resp.json()
        if isinstance(body, dict):
            if body.get("parameterErrors"):
                return str(body["parameterErrors"])[:300]
            for key in ("correlationId", "detail", "title", "message", "error"):
                if body.get(key):
                    return f"{body.get(key)}"[:300]
            return str(body)[:300]
        return str(body)[:300]
    except ValueError:
        return (resp.text or "").strip()[:300]


class SourceClient:
    """httpx-backed client for the USGS Earthquake API and NWS Active Alerts API."""

    def __init__(self, http: httpx.Client, cache: TTLCache | None = None) -> None:
        self.http = http
        self.cache = cache if cache is not None else _CACHE
        self._lock = threading.Lock()
        self.requests = 0  # upstream HTTP calls actually sent
        self.cache_hits = 0
        self.errors = 0
        self.retries = 0

    # ---------------------------------------------------------------- internals
    def _get(self, source: str, url: str, params: list[tuple[str, str]]) -> dict[str, Any]:
        key = (source, tuple(sorted(params)))
        cached = self.cache.get(key)
        if cached is not _MISSING:
            with self._lock:
                self.cache_hits += 1
            return cached

        attempts = 3
        last_error = ""
        for attempt in range(1, attempts + 1):
            try:
                resp = self.http.get(url, params=params)
            except httpx.HTTPError as exc:
                with self._lock:
                    self.errors += 1
                last_error = f"{exc.__class__.__name__}: {exc}"
                if attempt < attempts:
                    with self._lock:
                        self.retries += 1
                    time.sleep(0.2 * attempt)
                    continue
                raise SourceError(f"{source} API request failed: {last_error}") from exc

            with self._lock:
                self.requests += 1
            status = resp.status_code

            if status == 200:
                try:
                    data = resp.json()
                except ValueError as exc:
                    with self._lock:
                        self.errors += 1
                    raise SourceError(f"{source} API returned invalid JSON.") from exc
                if not isinstance(data, dict) or not isinstance(data.get("features"), list):
                    with self._lock:
                        self.errors += 1
                    raise SourceError(f"{source} API returned an unexpected response shape.")
                self.cache.set(key, data, _env_float("CACHE_TTL_SECONDS", 300.0))
                return data

            if status == 204:  # USGS returns 204 for an empty query in some clients
                data = {"type": "FeatureCollection", "features": [], "metadata": {}}
                self.cache.set(key, data, _env_float("CACHE_TTL_SECONDS", 300.0))
                return data

            if status == 400:
                with self._lock:
                    self.errors += 1
                raise UpstreamInputError(f"{source} API rejected the query: {_short_error(resp)}")

            if status == 429 or status >= 500:
                with self._lock:
                    self.errors += 1
                last_error = f"HTTP {status}: {_short_error(resp)}"
                if attempt < attempts:
                    with self._lock:
                        self.retries += 1
                    retry_after = resp.headers.get("Retry-After")
                    wait = 0.3 * attempt
                    if retry_after:
                        try:
                            wait = min(2.0, float(retry_after))
                        except ValueError:
                            pass
                    time.sleep(max(0.1, wait))
                    continue
                raise SourceError(f"{source} API is unavailable (HTTP {status}): {_short_error(resp)}")

            with self._lock:
                self.errors += 1
            raise SourceError(f"{source} API returned HTTP {status}: {_short_error(resp)}")

        raise SourceError(f"{source} API request failed: {last_error}")

    # ------------------------------------------------------------------ public
    def usgs_earthquakes(self, params: list[tuple[str, str]]) -> dict[str, Any]:
        """GET USGS FDSN event query (GeoJSON). Always sends ``format=geojson``."""
        full = list(params)
        if not any(k == "format" for k, _ in full):
            full.append(("format", "geojson"))
        return self._get("usgs", USGS_QUERY_URL, full)

    def nws_alerts(self, params: list[tuple[str, str]]) -> dict[str, Any]:
        """GET NWS active alerts (GeoJSON FeatureCollection)."""
        return self._get("nws", NWS_ACTIVE_ALERTS_URL, list(params))
