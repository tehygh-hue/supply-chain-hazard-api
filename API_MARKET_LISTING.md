# API.market Listing — US Supply-Chain Disruption & Hazard Alert API

> Status (2026-12-25): submitted to API.market — **In Review** (re-submitted 2026-12-24). Active plans: **Free trial** $0 · 50 calls / 7 days (HARD) · **Pro** $19/mo · 1,000 · **Ultra** $49/mo · 5,000. Live health: https://supply-chain-hazard-api.onrender.com/health · Catalog: https://tehygh-hue.github.io/b2b-api-mcp-hub/#supply-chain-hazard

English listing copy for API.market (20% fee, same-day payout, auto-generated MCP endpoint from OpenAPI).

## Listing fields

| Field | Value |
| --- | --- |
| **Name** | US Supply-Chain Disruption & Hazard Alert API |
| **Tagline** | Live NWS weather alerts + USGS earthquakes → one 0–100 disruption risk score and a HALT/REROUTE/MONITOR/NORMAL action for any facility |
| **Category** | Logistics & Supply Chain (secondary: Weather, Risk, Geospatial, Data) |
| **Tags** | supply chain, logistics, risk score, weather alerts, nws, noaa, usgs, earthquake, hurricane, flood, tornado, winter storm, wildfire, warehouse, data center, factory, disruption, operational risk, mcp, ai-agent, n8n |
| **OpenAPI spec** | `docs/openapi.json` (OpenAPI 3.1, stable operationIds) |
| **Base URL for listing** | `https://supply-chain-hazard-api.onrender.com` |
| **Health check** | `GET /health` |
| **Auth** | API.market managed key (the header API.market shows in your dashboard, e.g. `Authorization: Bearer $API_MARKET_KEY`) |

## Short description (≤ 160 chars)

Score any US facility's supply-chain disruption risk (0–100) from live NWS alerts and USGS earthquakes — MCP-ready.

## Long description

**One call tells an AI agent, ERP workflow or ops team whether a warehouse, factory, port, store or data center is
about to be hit by a US weather or seismic hazard — and exactly what to do about it.**

US Supply-Chain Disruption & Hazard Alert API sits on top of two **official, keyless U.S. government APIs**
and turns them into a **decision layer**:

- **`GET /v1/facility-risk`** — the core endpoint. Give a facility by **coordinates** (`lat`, `lon`, `radius_km`) or
  by **state code** (`state=TX`) and receive:
  - **`disruption_risk_score` (0–100)**: `min(100, weather_alert_points (max 50) + earthquake_points (max 40) +
    compound_hazard_points (max 10))`, with a full auditable `components` breakdown and `reasons[]`
  - **`operational_action`**: `code` = **`HALT_DISPATCH`** (80–100, P1) · **`REROUTE_AND_PREPARE`** (55–79, P2) ·
    **`MONITOR`** (25–54, P3) · **`NORMAL`** (0–24, P4), plus `priority`, `steps[]` and `review_within_hours`
  - `weather_alerts[]`: active NWS alerts affecting the facility (event, severity, urgency, certainty, hazard
    category, `alert_points` 0–50, expiry, `match_basis` = `point` / `polygon_within_radius` / `state`, `distance_km`)
  - `earthquakes[]`: recent USGS earthquakes in the area (magnitude, depth, `distance_km`, `hours_since_event`,
    tsunami flag, USGS PAGER alert, `earthquake_points` 0–40)
  - `summary` and `evidence` (every upstream query, window, truncation flag)
- **`GET /v1/alerts`** — active **NWS / NOAA Active Alerts** for a state (comma-separated up to 5) or an exact point:
  normalized, classified into supply-chain hazard categories and scored with `alert_points` (0–50). Filters:
  `severity`, `urgency`, `certainty`, `hazard_category`, `event`, `min_points`; sort `risk` / `time`.
- **`GET /v1/earthquakes`** — recent **USGS earthquakes** within `radius_km` of a point or inside a state bounding box
  (`window_days` 1–30, default 7; `min_magnitude` default 3.0), with `distance_km`, `hours_since_event` and
  `earthquake_points` (0–40). Sort `risk` / `time` / `magnitude`; `tsunami_only` filter.

### Endpoints

| Method | Path | operationId (MCP tool name) | What it does |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | Liveness probe |
| GET | `/v1/facility-risk` | `facility_disruption_risk` | Facility risk score (0–100) + operational action |
| GET | `/v1/alerts` | `active_hazard_alerts` | Active NWS/NOAA hazard alerts by state or point |
| GET | `/v1/earthquakes` | `recent_earthquakes` | Recent USGS earthquakes by radius or state |

### MCP-ready (AI agents can call and pay per call)

The OpenAPI spec uses stable `operationId`s, complete parameter schemas and rich descriptions, so API.market can
auto-generate an MCP endpoint (Streamable HTTP). The operations become these MCP tools:

| MCP tool | Input (query parameters) |
| --- | --- |
| `facility_disruption_risk` | `{lat?, lon?, state?, radius_km?, window_days?, min_magnitude?, limit?, name?, facility_id?, as_of?}` — supply `lat`+`lon` OR `state` |
| `active_hazard_alerts` | `{state?, lat?, lon?, severity?, urgency?, certainty?, hazard_category?, event?, min_points?, include_expired?, sort?, limit?, include_geometry?, as_of?}` |
| `recent_earthquakes` | `{lat?, lon?, state?, radius_km?, window_days?, min_magnitude?, tsunami_only?, sort?, limit?, as_of?}` |
| `health_check` | none |

Suggested MCP tool description overrides (if API.market lets you edit them):

> **facility_disruption_risk** — Score one facility's supply-chain disruption risk (0–100) from live NWS/NOAA alerts
> and USGS earthquakes using lat+lon+radius_km or a 2-letter state code. Returns disruption_risk_score, risk_band,
> operational_action {code: HALT_DISPATCH | REROUTE_AND_PREPARE | MONITOR | NORMAL, priority, steps,
> review_within_hours}, components breakdown, reasons, weather_alerts[] and earthquakes[].

> **active_hazard_alerts** — Active NWS/NOAA hazard alerts for a US state (up to 5 comma-separated) or exact point,
> normalized and scored alert_points (0–50). Filter by severity, urgency, certainty, hazard_category, event,
> min_points; sort by risk or time.

> **recent_earthquakes** — Recent USGS earthquakes within radius_km of lat/lon or inside a state bounding box from
> the last window_days, with distance_km and earthquake_points (0–40). Sort by risk, time or magnitude.

Every response is a self-describing JSON envelope: `api_version`, `service`, `endpoint`, `request_id`, `generated_at`,
`as_of`, the endpoint payload (`facility`, `disruption_risk_score`, `operational_action`, `components`, `reasons`,
`weather_alerts[]` / `earthquakes[]` / `alerts[]`, `summary`, `evidence`) and `disclaimer`. No state is stored between
calls and no login is needed. `as_of=YYYY-MM-DD` or an ISO 8601 datetime pins the reference time (default: now UTC).

## Pricing plans (API.market)

| Plan | Price | Quota | Notes |
| --- | --- | --- | --- |
| **Free trial** | $0 | 50 calls / 7 days (HARD) | Evaluation, single facility lookup |
| **Pro** | $19 / mo | 1,000 requests / month | Ops dashboards, daily facility polling, Slack bots, n8n |
| **Ultra** | $49 / mo | 5,000 requests / month | Multi-site monitoring, ERP automation, agent workflows, every 30 min |

Suggested rate limit: Free 1 req/s, Pro/Ultra 5 req/s. Upstream responses are cached in-process for 5 minutes
(`CACHE_TTL_SECONDS`), so repeated agent calls over the same area are cheap.

## Example requests

### Facility-level risk for a San Francisco data center

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&name=SF%20DC-01" \
  -H "Authorization: Bearer $API_MARKET_KEY"
```

### Houston warehouse with default radius and quake threshold

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?lat=29.7604&lon=-95.3698&radius_km=100" \
  -H "Authorization: Bearer $API_MARKET_KEY"
```

### State-wide screening for Texas

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?state=TX&limit=5" \
  -H "Authorization: Bearer $API_MARKET_KEY"
```

### Active alerts: only Extreme/Severe tornado / thunderstorm / wind alerts in Texas

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/alerts?state=TX&severity=Extreme,Severe&hazard_category=tornado,thunderstorm,extreme_wind&limit=10" \
  -H "Authorization: Bearer $API_MARKET_KEY"
```

### Earthquakes within 200 km of San Francisco in the last 7 days

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/earthquakes?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&window_days=7" \
  -H "Authorization: Bearer $API_MARKET_KEY"
```

## Sample response excerpt (`GET /v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&limit=5`, live capture 2026-12-23)

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "as_of": "2026-12-23T00:00:00Z",
  "facility": {
    "name": "SF DC-01",
    "facility_id": "DC-SF-01",
    "input_mode": "coordinates",
    "latitude": 37.7749,
    "longitude": -122.4194,
    "radius_km": 200.0,
    "state": "CA",
    "state_name": "California",
    "inferred_state": "CA"
  },
  "disruption_risk_score": 46,
  "risk_band": "moderate",
  "operational_action_code": "MONITOR",
  "operational_action": {
    "code": "MONITOR",
    "priority": "P3",
    "risk_band": "moderate",
    "label": "Monitor",
    "summary": "Elevated hazard signal near this facility — keep operating with an active watch and re-score on schedule.",
    "steps": ["Keep normal operations with an elevated watch; confirm emergency contacts and backup power.", "..."],
    "review_within_hours": 12
  },
  "components": {
    "weather_alert": {
      "points": 23,
      "max_points": 50,
      "active_alert_count": 4,
      "hazard_categories": ["coastal_flood", "flood"],
      "controlling_alert": {
        "event": "Coastal Flood Warning",
        "severity": "Severe",
        "urgency": "Expected",
        "certainty": "Likely",
        "hazard_category": "coastal_flood",
        "match_basis": "point",
        "alert_points": 23,
        "alert_score": {"points": 23, "components": {"severity_base": 40, "urgency_factor": 0.9, "certainty_factor": 0.9, "hazard_weight": 0.7, "proximity_factor": 1.0, "raw": 22.68, "capped": false}}
      }
    },
    "earthquake": {
      "points": 13,
      "max_points": 40,
      "event_count": 5,
      "max_magnitude": 3.76,
      "nearest_distance_km": 41.0,
      "proximity_basis": "distance_decay",
      "controlling_event": {"event_id": "nc75482216", "magnitude": 3.76, "place": "3 km NE of San Ramon, CA", "distance_km": 41.0, "earthquake_points": 13}
    },
    "compound_hazard": {"points": 10, "max_points": 10, "reasons": ["concurrent weather (23 pts) and seismic (13 pts) hazard +5", "multiple hazard categories active (coastal_flood, flood) +5"]},
    "raw_total": 46,
    "capped": false
  },
  "reasons": [
    "Coastal Flood Warning (Severe/Expected/Likely, category coastal_flood) -> 23 pts",
    "M 3.76 earthquake 41.0 km away (0.61h ago) -> 13 pts",
    "concurrent weather (23 pts) and seismic (13 pts) hazard +5",
    "multiple hazard categories active (coastal_flood, flood) +5"
  ],
  "summary": {
    "disruption_risk_score": 46,
    "risk_band": "moderate",
    "operational_action_code": "MONITOR",
    "weather_component_points": 23,
    "earthquake_component_points": 13,
    "compound_hazard_points": 10,
    "weather_alerts_affecting": 4,
    "earthquakes_in_area": 5,
    "max_magnitude": 3.76,
    "nearest_earthquake_km": 41.0
  }
}
```

A quiet facility returns the NORMAL branch (live capture, Denver):

```json
{
  "disruption_risk_score": 0,
  "risk_band": "low",
  "operational_action_code": "NORMAL",
  "operational_action": {"code": "NORMAL", "priority": "P4", "review_within_hours": 24},
  "components": {"weather_alert": {"points": 0}, "earthquake": {"points": 0}, "compound_hazard": {"points": 0}, "raw_total": 0},
  "reasons": ["no active non-expired NWS alerts affect the facility", "no USGS earthquakes above the magnitude threshold inside the area/window"]
}
```

Full live request/response pairs for every endpoint are in `docs/SAMPLE_OUTPUT.md`.

## Scoring model (v1.0, auditable)

```
disruption_risk_score = min(100, weather_alert_points + earthquake_points + compound_hazard_points)

weather_alert_points (0-50) = max over active NWS alerts affecting the facility of alert_points
  alert_points = min(50, round_half_up(severity_base * urgency_factor * certainty_factor * hazard_weight * proximity_factor))
  severity_base     Extreme 50 · Severe 40 · Moderate 28 · Minor 16 · Unknown 10
  urgency_factor    Immediate 1.0 · Expected 0.9 · Future 0.75 · Past 0.4 · Unknown 0.6
  certainty_factor  Observed 1.0 · Likely 0.9 · Possible 0.75 · Unlikely 0.5 · Unknown 0.5
  hazard_weight     hurricane/tornado 1.0 · flood 0.95 · wildfire 0.9 · winter_storm/extreme_wind 0.85 ·
                    extreme_heat/thunderstorm 0.75 · coastal_flood 0.7 · dust 0.65 · cold 0.55 ·
                    marine 0.5 · other 0.5 · rip_current 0.3
  proximity_factor  point/state 1.0 · polygon within radius: 1 - 0.5 * distance_km / radius_km (1.0 → 0.5 at the edge)

earthquake_points (0-40) = max over USGS earthquakes in the area/window of event_points
  event_points = min(40, round_half_up(magnitude_base * proximity_factor * recency_factor) + boost)
  magnitude_base    <2.5 0 · 2.5–2.9 6 · 3.0–3.4 10 · 3.5–3.9 14 · 4.0–4.4 20 · 4.5–4.9 26 ·
                    5.0–5.4 32 · 5.5–5.9 36 · 6.0+ 40
  proximity_factor  coordinates: 1.0 inside 10% of radius, linear to 0.5 at radius_km; state: 0.8
  recency_factor    <=24h 1.0 · <=72h 0.9 · <=168h 0.75 · <=336h 0.6 · <=720h 0.45 · older 0.3
  boost             max(tsunami 5, USGS PAGER yellow 2 / orange 4 / red 5)

compound_hazard_points (0-10)
  +5 concurrent weather (>=20 pts) and seismic (>=10 pts)
  +5 two or more weather hazard categories with >=8 alert_points each
  +5 two or more Extreme/Severe alerts with >=16 alert_points each
  capped at 10

bands:    critical 80-100 · high 55-79 · moderate 25-54 · low 0-24
actions:  critical HALT_DISPATCH (P1, re-score 1h) · high REROUTE_AND_PREPARE (P2, 4h) ·
          moderate MONITOR (P3, 12h) · low NORMAL (P4, 24h)
```

## What it can and cannot do (be honest with buyers)

- **Informational only — not safety, legal or financial advice.** Always follow local emergency-management
  instructions and the original NWS warning text (`api_url`, `headline`, `instruction`) or USGS event page (`url`).
- NWS zone-based alerts (no GeoJSON polygon) are matched spatially only for the exact `point` query; the radius
  extension covers polygonal warnings (severe thunderstorm, tornado, flash flood, etc.).
- State-mode queries use approximate state bounding boxes and a constant 0.8 quake proximity factor — coordinates
  give a sharper facility-level answer. Point→state inference is approximate near borders/coastlines.
- Earthquakes are filtered by `window_days` (default 7, max 30) and `min_magnitude` (default 3.0); the score uses the
  highest-scoring event, not a sum. The latest 200 USGS events for the query are retrieved.
- No API key or login is needed upstream (public USGS and NWS data). Independent tool, not affiliated with USGS,
  NOAA or the National Weather Service.

## Error codes

| HTTP | When |
| --- | --- |
| 200 | Success |
| 401 | `RAPIDAPI_PROXY_SECRET` set on the server and `X-RapidAPI-Proxy-Secret` missing/wrong |
| 422 | Invalid parameter (missing location, both state and lat/lon, unknown state / severity / urgency / certainty / hazard_category / sort, bad `as_of`, out-of-range numbers) or the upstream rejected the query (HTTP 400) |
| 503 | USGS or NWS unavailable (5xx / 429 after retries) or unusable response |

## API.market publish checklist

1. Import `docs/openapi.json` → confirm 5 operations with the operationIds above.
2. Set pricing (Free / Pro / Ultra) and rate limits.
3. Paste the short/long description from this file.
4. Confirm the base URL is the Render URL of `supply-chain-hazard-api`.
5. Optionally set `RAPIDAPI_PROXY_SECRET` on Render (not required for API.market's own key handling).
6. Publish and run the five example requests from the dashboard.

## Notes

- `as_of` pins the reference time used for alert expiry and earthquake recency (default: now UTC). Results are
  reproducible with a fixed `as_of`.
- Upstream cache: 5 minutes per identical query (`CACHE_TTL_SECONDS`); a cold Render free instance takes ~30–60 s to wake.
- `limit` caps the returned records (default 20 for facility-risk, 50 for alerts/earthquakes); `evidence.truncated`
  reports whether more were matched.
