"""US Supply-Chain Disruption & Hazard Alert API — FastAPI entry point.

API.market / RapidAPI / Zyla ready: every business endpoint is a plain JSON GET with
query parameters, and the OpenAPI 3.1 schema is served at /openapi.json (a static copy
lives in docs/openapi.json with stable operationIds that become MCP tool names).
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any, Iterator

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request

from . import API_NAME, __version__
from .hazards import (
    ACTION_DEFINITIONS,
    DISCLAIMER,
    SCORING_MODEL,
    STATE_INFO,
    InputError,
    alerts_core,
    earthquakes_core,
    facility_risk_core,
    parse_as_of,
)
from .sources import USER_AGENT, SourceClient, SourceError, UpstreamInputError

SOURCES = ["api.weather.gov/alerts/active", "earthquake.usgs.gov/fdsnws/event/1/query"]

DESCRIPTION = """
**One call turns two official US hazard feeds into a supply-chain decision: a 0-100
`disruption_risk_score` and an `operational_action` (`HALT_DISPATCH` · `REROUTE_AND_PREPARE` ·
`MONITOR` · `NORMAL`) for any warehouse, factory, port, store or data center.**

US Supply-Chain Disruption & Hazard Alert API sits on top of two **official, keyless U.S. government APIs** and
turns them into a **decision layer** for supply-chain ERP, n8n / Slack bots and AI agents (MCP):

- **NWS / NOAA Active Alerts API** (`https://api.weather.gov/alerts/active`) — active hurricane, tornado, flood,
  winter storm, wildfire, extreme heat, wind and thunderstorm alerts with severity / urgency / certainty.
- **USGS Earthquake API** (`https://earthquake.usgs.gov/fdsnws/event/1/query`) — recent earthquakes with
  magnitude, depth, distance, tsunami flag and USGS PAGER alert level.

### Decision outputs

- **`disruption_risk_score` (0-100)** — deterministic, auditable fusion:
  `min(100, weather_alert_points (max 80) + earthquake_points (max 40) + compound_hazard_points (max 10))`.
  Every component is returned with its own breakdown (`components` + `reasons`).
- **`operational_action`** — the machine branch for ERP / workflows:
  `HALT_DISPATCH` (80-100, P1) · `REROUTE_AND_PREPARE` (55-79, P2) · `MONITOR` (25-54, P3) · `NORMAL` (0-24, P4),
  each with `steps[]` and `review_within_hours`.
- **Structured JSON for MCP / n8n / ERP** — stable `operationId`s, fixed vocabulary, and an envelope with
  `summary`, `components`, `weather_alerts[]`, `earthquakes[]`, `evidence` and `disclaimer`.

### Endpoints

| Method | Path | operationId (MCP tool name) | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | Liveness probe |
| GET | `/` | `service_index` | Service metadata, scoring model, endpoint list |
| GET | `/v1/facility-risk` | `facility_disruption_risk` | Facility-level `disruption_risk_score` (0-100) + `operational_action` from coordinates+radius or a state code |
| GET | `/v1/alerts` | `active_hazard_alerts` | Active NWS/NOAA hazard alerts by state or point, filterable and scored (`alert_points` 0-80) |
| GET | `/v1/earthquakes` | `recent_earthquakes` | Recent USGS earthquakes by radius or state, with distance and `earthquake_points` (0-40) |

### Location modes (`/v1/facility-risk`, `/v1/earthquakes`, `/v1/alerts`)

- **Coordinates**: `lat` + `lon` + `radius_km` (1-500, default 100).
  - Earthquakes: USGS radius query; proximity decays from 1.0 (inside 10% of radius) to 0.5 at the radius edge.
  - NWS alerts: authoritative NWS **point** query (`alerts/active?point=lat,lon`) for every alert affecting the
    exact point (including zone-based alerts with no polygon), plus polygonal alerts from candidate states whose
    polygon comes within `radius_km` (proximity decays 1.0 to 0.5).
- **State**: a 2-letter state code (`TX`, `CA`, `FL`, `DC`, `PR`, ...). Screening-level: all active NWS alerts in the
  state and all USGS earthquakes inside the state bounding box in the window (state quake proximity factor 0.8).
  Coordinates give a sharper facility-level answer.

### Honest limits

- **Informational only — not safety, legal or financial advice.** Always follow local emergency-management
  instructions and the original NWS warning text / USGS event page (`url`, `api_url`).
- NWS zone-based alerts (no GeoJSON polygon) are matched spatially only for the exact `point` query; the
  radius extension covers polygonal warnings (severe thunderstorm, tornado, flash flood, etc.).
- State bounding boxes and point->state inference are approximate (coastlines/islands simplified).
- Earthquakes are filtered by `window_days` (default 7, max 30) and `min_magnitude` (default 3.0); the score uses
  the highest-scoring event, not a sum. Upstream responses are cached in-process for 5 minutes.
- Independent tool, not affiliated with USGS, NOAA or the National Weather Service.
"""


# OpenAPI media-type level response examples (reviewer note 2026-12-24)
ROOT_RESPONSE_EXAMPLE = {
    "service": "supply-chain-hazard",
    "name": "US Supply-Chain Disruption & Hazard Alert API",
    "version": "1.0.0",
    "endpoints": ["GET /health", "GET /v1/facility-risk", "GET /v1/alerts", "GET /v1/earthquakes"],
    "sources": SOURCES,
}
HEALTH_RESPONSE_EXAMPLE = {
    "status": "ok",
    "service": "supply-chain-hazard",
    "version": "1.0.0",
    "sources": SOURCES,
}
FACILITY_RISK_RESPONSE_EXAMPLE = {
    "api_version": "1.0.0",
    "service": "supply-chain-hazard",
    "endpoint": "facility_disruption_risk",
    "request_id": "4f2a1c9b7e10",
    "generated_at": "2026-12-23T00:00:00Z",
    "as_of": "2026-12-23T00:00:00Z",
    "disruption_risk_score": 41,
    "risk_band": "moderate",
    "operational_action_code": "MONITOR",
    "operational_action": {
        "code": "MONITOR",
        "priority": "P3",
        "risk_band": "moderate",
        "review_within_hours": 12,
    },
    "components": {
        "weather_alert": {"points": 31, "max_points": 80},
        "earthquake": {"points": 0, "max_points": 40},
        "compound_hazard": {"points": 10, "max_points": 10},
        "raw_total": 41,
        "capped": False,
    },
    "weather_alerts": [
        {
            "alert_id": "urn:oid:flood-warning-1",
            "event": "Flood Warning",
            "severity": "Severe",
            "urgency": "Immediate",
            "certainty": "Observed",
            "hazard_category": "flood",
            "alert_points": 31,
            "match_basis": "point",
        }
    ],
    "earthquakes": [],
}
ALERTS_RESPONSE_EXAMPLE = {
    "api_version": "1.0.0",
    "service": "supply-chain-hazard",
    "endpoint": "active_hazard_alerts",
    "request_id": "8b1d3e5f6a70",
    "generated_at": "2026-12-23T00:00:00Z",
    "summary": {"alerts_retrieved": 47, "alerts_matched": 42, "alerts_returned": 2},
    "alerts": [
        {
            "alert_id": "urn:oid:flood-warning-1",
            "event": "Flood Warning",
            "hazard_category": "flood",
            "severity": "Severe",
            "urgency": "Immediate",
            "certainty": "Observed",
            "expires": "2026-12-24T12:00:00Z",
            "ends": "2026-12-25T00:00:00Z",
            "expiry_field": "ends",
            "alert_points": 36,
        }
    ],
}
EARTHQUAKES_RESPONSE_EXAMPLE = {
    "api_version": "1.0.0",
    "service": "supply-chain-hazard",
    "endpoint": "recent_earthquakes",
    "request_id": "9c2e4f6a8b01",
    "generated_at": "2026-12-23T00:00:00Z",
    "summary": {"earthquakes_returned": 1, "max_magnitude": 4.2},
    "earthquakes": [
        {
            "event_id": "nc75482216",
            "magnitude": 4.2,
            "place": "3 km NE of San Ramon, CA",
            "time_utc": "2026-12-22T23:20:00Z",
            "depth_km": 8.1,
            "tsunami": False,
            "pager_alert": None,
            "distance_km": 41.0,
            "hours_since_event": 0.61,
            "earthquake_points": 22,
        }
    ],
}

app = FastAPI(
    title="US Supply-Chain Disruption & Hazard Alert API",
    version=__version__,
    description=DESCRIPTION,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    contact={"name": "US Supply-Chain Disruption & Hazard Alert API"},
    license_info={"name": "Commercial API - API.market listing"},
    servers=[{"url": "/", "description": "Current host (API.market gateway or direct deployment)"}],
    openapi_tags=[
        {"name": "health", "description": "Liveness and service info"},
        {"name": "facility-risk", "description": "Facility-level disruption_risk_score (0-100) and operational_action"},
        {"name": "alerts", "description": "Active NWS/NOAA weather, flood, fire, heat, wind and winter alerts"},
        {"name": "earthquakes", "description": "Recent USGS earthquakes with distance and risk points"},
    ],
)


def verify_proxy_secret(request: Request) -> None:
    """Optional RapidAPI gateway check.

    When ``RAPIDAPI_PROXY_SECRET`` is set in the environment, business endpoints require the
    matching ``X-RapidAPI-Proxy-Secret`` header (RapidAPI sends it automatically).
    When the variable is unset the check is disabled. The header is read from the raw
    request so it does not appear as an input parameter in the public OpenAPI schema.
    """
    expected = os.environ.get("RAPIDAPI_PROXY_SECRET")
    if not expected:
        return
    supplied = request.headers.get("X-RapidAPI-Proxy-Secret")
    if not supplied or supplied != expected:
        raise HTTPException(status_code=401, detail="Invalid or missing X-RapidAPI-Proxy-Secret header.")


def get_source_client() -> Iterator[SourceClient]:
    """FastAPI dependency: an httpx-backed USGS + NWS client scoped to one request.

    Tests override this dependency with an ``httpx.MockTransport`` client.
    """
    timeout = httpx.Timeout(30.0, connect=10.0)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/geo+json, application/json",
    }
    with httpx.Client(timeout=timeout, headers=headers, follow_redirects=True) as http:
        yield SourceClient(http)


def _envelope(endpoint: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "api_version": __version__,
        "service": API_NAME,
        "endpoint": endpoint,
        "request_id": uuid.uuid4().hex[:12],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        **payload,
    }


def _handle_errors(fn, *args, **kwargs) -> dict[str, Any]:
    try:
        return fn(*args, **kwargs)
    except (InputError, UpstreamInputError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SourceError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [part.strip() for part in value.replace("\n", ",").split(",") if part.strip()]


@app.get(
    "/",
    tags=["health"],
    summary="Service index",
    operation_id="service_index",
    description="Service metadata, version, endpoint list, scoring model and usage notes.",
    responses={
        200: {"description": "Service index", "content": {"application/json": {"example": ROOT_RESPONSE_EXAMPLE}}}
    },
)
def root() -> dict[str, Any]:
    return {
        "service": API_NAME,
        "name": "US Supply-Chain Disruption & Hazard Alert API",
        "version": __version__,
        "description": (
            "Facility-level supply-chain disruption risk from official keyless USGS earthquakes and NWS/NOAA active "
            "alerts: disruption_risk_score (0-100), operational_action (HALT_DISPATCH / REROUTE_AND_PREPARE / MONITOR / "
            "NORMAL), and MCP-ready JSON for AI agents, ERP and n8n bots."
        ),
        "docs": "/docs",
        "openapi": "/openapi.json",
        "endpoints": [
            "GET /health",
            "GET /v1/facility-risk",
            "GET /v1/alerts",
            "GET /v1/earthquakes",
        ],
        "sources": SOURCES,
        "scoring": SCORING_MODEL,
        "operational_actions": {
            band: {
                "code": d["code"],
                "priority": d["priority"],
                "label": d["label"],
                "summary": d["summary"],
                "review_within_hours": d["review_within_hours"],
            }
            for band, d in ACTION_DEFINITIONS.items()
        },
        "supported_states": sorted(STATE_INFO),
        "disclaimer": DISCLAIMER,
    }


@app.get(
    "/health",
    tags=["health"],
    summary="Health check",
    operation_id="health_check",
    description="Liveness probe. Returns status, service name, version and the live source list.",
    responses={
        200: {"description": "Liveness probe", "content": {"application/json": {"example": HEALTH_RESPONSE_EXAMPLE}}}
    },
)
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": API_NAME,
        "version": __version__,
        "sources": SOURCES,
    }


@app.get(
    "/v1/facility-risk",
    tags=["facility-risk"],
    summary="Facility disruption_risk_score (0-100) and operational_action",
    operation_id="facility_disruption_risk",
    description=(
        "Score one warehouse / factory / port / store / data center from its **coordinates + radius** (`lat`, `lon`, "
        "`radius_km`) or **state code** (`state`). Fuses active NWS/NOAA alerts affecting the facility "
        "(`weather_alert` component, 0-80: max `alert_points` over active alerts, where alert_points = severity base x "
        "urgency factor x certainty factor x hazard category weight x proximity factor, and an Extreme + Immediate alert is floored at 80 = HALT_DISPATCH) and recent USGS earthquakes in "
        "the area (`earthquake` component, 0-40: magnitude base x proximity factor x recency factor + tsunami/PAGER "
        "boost), plus a `compound_hazard` bonus (0-10). Returns `disruption_risk_score` (0-100), `risk_band`, "
        "`operational_action` (`code`: HALT_DISPATCH | REROUTE_AND_PREPARE | MONITOR | NORMAL, `priority`, `steps[]`, "
        "`review_within_hours`), `components` with full breakdowns, `reasons[]`, the affecting `weather_alerts[]` and "
        "`earthquakes[]`, `summary` and `evidence`. Use for MCP agents, ERP workflows and n8n/Slack alerts."
    ),
    dependencies=[Depends(verify_proxy_secret)],
    response_description=(
        "disruption_risk_score, operational_action with steps, auditable components, affecting weather alerts and "
        "earthquakes, summary counts and evidence (upstream queries and window)."
    ),
    responses={
        200: {
            "description": "disruption_risk_score, operational_action with steps, auditable components, weather alerts, earthquakes, summary and evidence.",
            "content": {"application/json": {"example": FACILITY_RISK_RESPONSE_EXAMPLE}},
        }
    },
)
def facility_risk(
    lat: float | None = Query(
        None,
        ge=-90,
        le=90,
        description="Facility latitude in decimal degrees (WGS84). Required together with `lon` unless `state` is given.",
        examples=[29.7604],
    ),
    lon: float | None = Query(
        None,
        ge=-180,
        le=180,
        description="Facility longitude in decimal degrees (WGS84). Required together with `lat` unless `state` is given.",
        examples=[-95.3698],
    ),
    state: str | None = Query(
        None,
        min_length=2,
        max_length=2,
        description="2-letter US state/territory code for state-wide screening (e.g. `TX`, `CA`, `FL`, `DC`, `PR`). Use instead of lat/lon.",
        examples=["TX"],
    ),
    radius_km: float = Query(
        100.0,
        ge=1,
        le=500,
        description="Search radius around the facility in kilometers for earthquakes and polygonal NWS alerts (coordinates mode, default 100).",
    ),
    window_days: int = Query(
        7, ge=1, le=30, description="USGS earthquake look-back window in days (default 7, max 30)."
    ),
    min_magnitude: float = Query(
        3.0, ge=0, le=9, description="Minimum USGS earthquake magnitude to consider (default 3.0)."
    ),
    limit: int = Query(
        20, ge=1, le=100, description="Maximum weather alerts and earthquakes returned in each list (default 20)."
    ),
    name: str | None = Query(
        None, max_length=120, description="Optional facility label echoed back (e.g. `Dallas DC-01`)."
    ),
    facility_id: str | None = Query(
        None, max_length=120, description="Optional facility identifier echoed back (e.g. `DC-DAL-01`)."
    ),
    as_of: str | None = Query(
        None,
        description="Reference time (ISO 8601, e.g. `2026-12-23T00:00:00Z` or date `2026-12-23`). Default: now (UTC).",
    ),
    sc: SourceClient = Depends(get_source_client),
) -> dict[str, Any]:
    now = _parse_as_of(as_of)
    payload = _handle_errors(
        facility_risk_core,
        sc,
        now,
        name=name,
        facility_id=facility_id,
        lat=lat,
        lon=lon,
        state=state,
        radius_km=radius_km,
        window_days=window_days,
        min_magnitude=min_magnitude,
        limit=limit,
    )
    return _envelope("facility_disruption_risk", payload)


@app.get(
    "/v1/alerts",
    tags=["alerts"],
    summary="Active NWS/NOAA hazard alerts (scored, filterable)",
    operation_id="active_hazard_alerts",
    description=(
        "List active NWS/NOAA alerts for a **state** (`state=CA` or comma-separated `state=CA,NV`, up to 5) or for an "
        "exact **point** (`lat` + `lon`, NWS point query). Each alert is normalized (`alert_id`, `event`, "
        "`hazard_category`, `severity`, `urgency`, `certainty`, `area_desc`, `state_codes`, `expires`, `headline`, "
        "`instruction`, `api_url`) and scored with `alert_points` (0-80, same formula as /v1/facility-risk) plus an "
        "auditable `alert_score.components` breakdown. Filter by `severity`, `urgency`, `certainty`, `hazard_category`, "
        "`event` text and `min_points`; sort by `risk` (default) or `time`."
    ),
    dependencies=[Depends(verify_proxy_secret)],
    response_description=(
        "Summary counts (severity/urgency/certainty/hazard category), scored alert records and evidence (upstream queries)."
    ),
    responses={
        200: {
            "description": "Summary counts, scored alert records and evidence.",
            "content": {"application/json": {"example": ALERTS_RESPONSE_EXAMPLE}},
        }
    },
)
def active_alerts(
    state: str | None = Query(
        None,
        description="2-letter US state/territory code; comma-separated for up to 5 states (e.g. `CA,NV`). Use instead of lat/lon.",
        examples=["TX"],
    ),
    lat: float | None = Query(
        None, ge=-90, le=90, description="Point latitude for the NWS point query. Required together with `lon` unless `state` is given."
    ),
    lon: float | None = Query(
        None, ge=-180, le=180, description="Point longitude for the NWS point query. Required together with `lat` unless `state` is given."
    ),
    severity: str | None = Query(
        None, description="Comma-separated severities: Extreme, Severe, Moderate, Minor, Unknown.", examples=["Extreme,Severe"]
    ),
    urgency: str | None = Query(
        None, description="Comma-separated urgencies: Immediate, Expected, Future, Past, Unknown."
    ),
    certainty: str | None = Query(
        None, description="Comma-separated certainties: Observed, Likely, Possible, Unlikely, Unknown."
    ),
    hazard_category: str | None = Query(
        None,
        description=(
            "Comma-separated supply-chain hazard categories: hurricane, tornado, flood, wildfire, winter_storm, "
            "extreme_wind, extreme_heat, thunderstorm, coastal_flood, dust, cold, marine, rip_current, other."
        ),
        examples=["tornado,flood,winter_storm"],
    ),
    event: str | None = Query(
        None, max_length=120, description="Case-insensitive substring filter on the NWS event name (e.g. `Flood`)."
    ),
    min_points: int = Query(0, ge=0, le=80, description="Only return alerts with at least this many alert_points (0-80; Extreme+Immediate alerts score at least 80)."),
    include_expired: bool = Query(False, description="Include alerts whose `expires` time is at or before `as_of` (default false)."),
    sort: str = Query("risk", description="Sort order: `risk` (highest alert_points first, default) or `time` (most recently sent first)."),
    limit: int = Query(50, ge=1, le=200, description="Maximum alert records returned (default 50)."),
    include_geometry: bool = Query(
        False, description="Include the raw GeoJSON geometry polygon of each alert (default false to keep payloads small)."
    ),
    as_of: str | None = Query(
        None, description="Reference time (ISO 8601, e.g. `2026-12-23T00:00:00Z`). Default: now (UTC)."
    ),
    sc: SourceClient = Depends(get_source_client),
) -> dict[str, Any]:
    now = _parse_as_of(as_of)
    payload = _handle_errors(
        alerts_core,
        sc,
        now,
        states=_split_csv(state),
        lat=lat,
        lon=lon,
        severities=_split_csv(severity),
        urgencies=_split_csv(urgency),
        certainties=_split_csv(certainty),
        categories=_split_csv(hazard_category),
        event=event,
        min_points=min_points,
        include_expired=include_expired,
        limit=limit,
        sort=sort,
        include_geometry=include_geometry,
    )
    return _envelope("active_hazard_alerts", payload)


@app.get(
    "/v1/earthquakes",
    tags=["earthquakes"],
    summary="Recent USGS earthquakes (radius or state) with distance and risk points",
    operation_id="recent_earthquakes",
    description=(
        "List USGS earthquakes within `radius_km` of `lat`/`lon` (default 100 km) or inside a state bounding box "
        "(`state=CA`), from the last `window_days` (default 7) at or above `min_magnitude` (default 3.0). Each event "
        "carries `magnitude`, `depth_km`, `time_utc`, `place`, `tsunami`, `pager_alert`, `url`, `distance_km` (coordinates "
        "mode), `hours_since_event` and `earthquake_points` (0-40, auditable `earthquake_score.components`). Sort by "
        "`risk` (default), `time` or `magnitude`."
    ),
    dependencies=[Depends(verify_proxy_secret)],
    response_description=(
        "Summary (max/mean magnitude, magnitude bands, tsunami and PAGER counts), earthquake records and evidence."
    ),
    responses={
        200: {
            "description": "Summary, earthquake records and evidence.",
            "content": {"application/json": {"example": EARTHQUAKES_RESPONSE_EXAMPLE}},
        }
    },
)
def recent_earthquakes(
    lat: float | None = Query(
        None, ge=-90, le=90, description="Center latitude in decimal degrees. Required together with `lon` unless `state` is given."
    ),
    lon: float | None = Query(
        None, ge=-180, le=180, description="Center longitude in decimal degrees. Required together with `lat` unless `state` is given."
    ),
    state: str | None = Query(
        None,
        min_length=2,
        max_length=2,
        description="2-letter US state/territory code for a bounding-box query (e.g. `CA`, `AK`, `OK`). Use instead of lat/lon.",
        examples=["CA"],
    ),
    radius_km: float = Query(100.0, ge=1, le=500, description="Search radius around lat/lon in kilometers (coordinates mode, default 100)."),
    window_days: int = Query(7, ge=1, le=30, description="Look-back window in days (default 7, max 30)."),
    min_magnitude: float = Query(3.0, ge=0, le=9, description="Minimum magnitude (default 3.0)."),
    tsunami_only: bool = Query(False, description="Only return events carrying the USGS tsunami flag."),
    sort: str = Query("risk", description="Sort order: `risk` (highest earthquake_points first, default), `time` or `magnitude`."),
    limit: int = Query(50, ge=1, le=200, description="Maximum earthquake records returned (default 50)."),
    as_of: str | None = Query(
        None, description="Reference time (ISO 8601, e.g. `2026-12-23T00:00:00Z`). Default: now (UTC)."
    ),
    sc: SourceClient = Depends(get_source_client),
) -> dict[str, Any]:
    now = _parse_as_of(as_of)
    payload = _handle_errors(
        earthquakes_core,
        sc,
        now,
        lat=lat,
        lon=lon,
        state=state,
        radius_km=radius_km,
        window_days=window_days,
        min_magnitude=min_magnitude,
        limit=limit,
        sort=sort,
        tsunami_only=tsunami_only,
    )
    return _envelope("recent_earthquakes", payload)


def _parse_as_of(value: str | None) -> datetime:
    try:
        return parse_as_of(value)
    except InputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
