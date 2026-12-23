# MCP Tools — US Supply-Chain Disruption & Hazard Alert API

API.market auto-generates a **Streamable HTTP MCP endpoint** from `docs/openapi.json`. Each
operation below becomes one MCP tool with the same name as its `operationId`. The parameter
schemas come straight from the OpenAPI spec, so this page is the copy-paste description layer
(tool description overrides + input reference + agent branching guide).

## Tool list

| MCP tool | HTTP | What it does | Cost weight |
| --- | --- | --- | --- |
| `facility_disruption_risk` | `GET /v1/facility-risk` | One facility (coordinates+radius or state) → `disruption_risk_score` 0–100 + `operational_action` | 1 call |
| `active_hazard_alerts` | `GET /v1/alerts` | Active NWS/NOAA alerts for a state or point, scored `alert_points` 0–50 | 1 call |
| `recent_earthquakes` | `GET /v1/earthquakes` | Recent USGS earthquakes in radius or state, with distance and `earthquake_points` 0–40 | 1 call |
| `health_check` | `GET /health` | Liveness probe | 1 call |

### `facility_disruption_risk` (recommended first call)

> Score the supply-chain disruption risk of ONE facility (warehouse, factory, port, store, data center) from its
> latitude/longitude + search radius, or from a 2-letter US state code. Fuses active NWS/NOAA weather alerts
> (weather_alert component, max 50: max alert_points over alerts affecting the facility) and recent USGS earthquakes
> (earthquake component, max 40: magnitude x proximity x recency + tsunami/PAGER boost) plus a compound-hazard bonus
> (max 10). Returns disruption_risk_score (0-100), risk_band, operational_action {code: HALT_DISPATCH |
> REROUTE_AND_PREPARE | MONITOR | NORMAL, priority, steps[], review_within_hours}, components with full breakdowns,
> reasons[], the affecting weather_alerts[] and earthquakes[], and summary/evidence. Prefer coordinates + radius_km for
> a facility-level answer; use state for state-wide screening. Set as_of (ISO 8601) to pin the reference time.

Input schema (all query parameters, all optional except the location rule):

```json
{
  "type": "object",
  "properties": {
    "lat": {"type": "number", "minimum": -90, "maximum": 90, "description": "Facility latitude (WGS84). With lon unless state is given."},
    "lon": {"type": "number", "minimum": -180, "maximum": 180, "description": "Facility longitude (WGS84). With lat unless state is given."},
    "state": {"type": "string", "minLength": 2, "maxLength": 2, "description": "2-letter state/territory code (TX, CA, FL, DC, PR...). Use instead of lat/lon."},
    "radius_km": {"type": "number", "minimum": 1, "maximum": 500, "default": 100, "description": "Radius around lat/lon for earthquakes and polygonal NWS alerts."},
    "window_days": {"type": "integer", "minimum": 1, "maximum": 30, "default": 7, "description": "USGS look-back window in days."},
    "min_magnitude": {"type": "number", "minimum": 0, "maximum": 9, "default": 3.0, "description": "Minimum USGS magnitude."},
    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20, "description": "Max weather alerts and earthquakes returned per list."},
    "name": {"type": "string", "maxLength": 120, "description": "Optional facility label echoed back."},
    "facility_id": {"type": "string", "maxLength": 120, "description": "Optional facility id echoed back."},
    "as_of": {"type": "string", "description": "Reference time (ISO 8601, e.g. 2026-12-23T00:00:00Z or 2026-12-23). Default now (UTC)."}
  },
  "oneOf": [
    {"required": ["lat", "lon"]},
    {"required": ["state"]}
  ]
}
```

### `active_hazard_alerts`

> List active NWS/NOAA hazard alerts for a US state (comma-separated up to 5 states) or for an exact point
> (lat+lon, NWS point query). Each alert is normalized and scored with alert_points (0-50) using severity, urgency,
> certainty, hazard category weight and proximity. Filter by severity, urgency, certainty, hazard_category
> (hurricane, tornado, flood, wildfire, winter_storm, extreme_wind, extreme_heat, thunderstorm, coastal_flood, dust,
> cold, marine, rip_current, other), event text, min_points. Sort by risk (default) or time.

Input schema:

```json
{
  "type": "object",
  "properties": {
    "state": {"type": "string", "description": "2-letter state code, comma-separated for up to 5 (e.g. CA,NV). Use instead of lat/lon."},
    "lat": {"type": "number", "minimum": -90, "maximum": 90, "description": "Point latitude with lon."},
    "lon": {"type": "number", "minimum": -180, "maximum": 180, "description": "Point longitude with lat."},
    "severity": {"type": "string", "description": "Comma-separated: Extreme, Severe, Moderate, Minor, Unknown."},
    "urgency": {"type": "string", "description": "Comma-separated: Immediate, Expected, Future, Past, Unknown."},
    "certainty": {"type": "string", "description": "Comma-separated: Observed, Likely, Possible, Unlikely, Unknown."},
    "hazard_category": {"type": "string", "description": "Comma-separated hazard categories."},
    "event": {"type": "string", "maxLength": 120, "description": "Case-insensitive substring of the NWS event name."},
    "min_points": {"type": "integer", "minimum": 0, "maximum": 50, "default": 0},
    "include_expired": {"type": "boolean", "default": false},
    "sort": {"type": "string", "enum": ["risk", "time"], "default": "risk"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
    "include_geometry": {"type": "boolean", "default": false},
    "as_of": {"type": "string", "description": "Reference time (ISO 8601). Default now (UTC)."}
  },
  "oneOf": [
    {"required": ["state"]},
    {"required": ["lat", "lon"]}
  ]
}
```

### `recent_earthquakes`

> List recent USGS earthquakes within radius_km of lat/lon or inside a US state bounding box, from the last
> window_days (default 7, max 30) at or above min_magnitude (default 3.0). Each event carries magnitude, depth_km,
> time_utc, place, tsunami flag, USGS PAGER alert, distance_km, hours_since_event and earthquake_points (0-40) with
> an auditable earthquake_score.components breakdown. Sort by risk (default), time or magnitude.

Input schema:

```json
{
  "type": "object",
  "properties": {
    "lat": {"type": "number", "minimum": -90, "maximum": 90},
    "lon": {"type": "number", "minimum": -180, "maximum": 180},
    "state": {"type": "string", "minLength": 2, "maxLength": 2, "description": "2-letter state code (bounding-box query). Use instead of lat/lon."},
    "radius_km": {"type": "number", "minimum": 1, "maximum": 500, "default": 100},
    "window_days": {"type": "integer", "minimum": 1, "maximum": 30, "default": 7},
    "min_magnitude": {"type": "number", "minimum": 0, "maximum": 9, "default": 3.0},
    "tsunami_only": {"type": "boolean", "default": false},
    "sort": {"type": "string", "enum": ["risk", "time", "magnitude"], "default": "risk"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50},
    "as_of": {"type": "string", "description": "Reference time (ISO 8601). Default now (UTC)."}
  },
  "oneOf": [
    {"required": ["lat", "lon"]},
    {"required": ["state"]}
  ]
}
```

## Agent branching contract

Every `facility_disruption_risk` response has a flat, machine-branchable decision block:

```json
{
  "disruption_risk_score": 62,
  "risk_band": "high",
  "operational_action_code": "REROUTE_AND_PREPARE",
  "operational_action": {
    "code": "REROUTE_AND_PREPARE",
    "priority": "P2",
    "risk_band": "high",
    "label": "Reroute and prepare",
    "summary": "...",
    "steps": ["Pre-stage alternate routes...", "Confirm generator fuel...", "..."],
    "review_within_hours": 4
  },
  "components": {"weather_alert": {"points": 40}, "earthquake": {"points": 14}, "compound_hazard": {"points": 5}, "raw_total": 59, "capped": false},
  "reasons": ["..."]
}
```

| `operational_action_code` | Score | Priority | Recommended branch |
| --- | --- | --- | --- |
| `HALT_DISPATCH` | 80–100 | P1 | Pause dispatch, page on-call ops, reroute to alternate site, re-score in 1h |
| `REROUTE_AND_PREPARE` | 55–79 | P2 | Put alternate carriers/suppliers on standby, alert customers, re-score in 4h |
| `MONITOR` | 25–54 | P3 | Keep operating, watch alerts, re-score in 12h |
| `NORMAL` | 0–24 | P4 | Operate normally, re-score daily |

Unknown/absent fields: never invent a score — if the API returns HTTP 422, fix the parameters (e.g. supply
`lat`+`lon` OR `state`); on HTTP 503 the upstream USGS/NWS source is unavailable, retry with backoff.

## Example agent system prompt (copy-paste)

```
You are a supply-chain risk analyst. Before recommending any dispatch change for a facility, call the
facility_disruption_risk MCP tool with the facility's lat/lon (preferred) or state code. Read
operational_action_code and follow its steps. Quote disruption_risk_score, risk_band, reasons and the
top weather_alerts / earthquakes (event, severity, magnitude, distance_km, expires). If the score is >= 25,
mention review_within_hours. Never claim an official evacuation order — tell the user to follow NWS/USGS
and local emergency-management instructions.
```

## Example n8n / ERP branch (pseudo)

```
HTTP Request: GET /v1/facility-risk?lat={{$json.lat}}&lon={{$json.lon}}&radius_km=150&facility_id={{$json.id}}
Switch on {{$json.operational_action_code}}:
  HALT_DISPATCH       -> MS Teams/Slack #ops-critical + create P1 ticket + SMS on-call
  REROUTE_AND_PREPARE -> Slack #supply-chain + create P2 ticket
  MONITOR             -> log to Google Sheet / Notion risk register
  NORMAL              -> no-op
```

## Notes

- `facility_disruption_risk` uses NWS's authoritative point query for the exact facility location plus a
  radius scan of polygonal alerts from nearby states; `state` mode is a state-wide screening.
- Upstream data is cached in-process for 5 minutes (`CACHE_TTL_SECONDS`), so repeated agent calls over the
  same window are cheap.
- Informational only — not safety, legal or financial advice. Independent tool, not affiliated with USGS,
  NOAA or the National Weather Service.
