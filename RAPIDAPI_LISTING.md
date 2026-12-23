# RapidAPI Listing — US Supply-Chain Disruption & Hazard Alert API

Copy-paste copy for the RapidAPI Hub listing form. Everything below is English (buyer-facing).

## Listing fields

| Field | Value |
| --- | --- |
| **API Name** | US Supply-Chain Disruption & Hazard Alert API |
| **Title (≤ 50 chars)** | US Supply-Chain Hazard & Disruption Risk API |
| **One-line summary** | Live NWS alerts + USGS quakes → one 0–100 disruption risk score and HALT/REROUTE/MONITOR/NORMAL action |
| **Category** | Logistics & Supply Chain (secondary: Weather, Risk, Geospatial) |
| **Tags / keywords** | supply chain, logistics, risk score, weather alerts, nws, noaa, usgs, earthquake, hurricane, flood, tornado, winter storm, wildfire, warehouse, data center, factory, disruption, operational risk, mcp, n8n |
| **Base URL** | `https://supply-chain-hazard-api.onrender.com` (replace with your Render URL) |
| **OpenAPI import** | Upload `docs/openapi.json` (RapidAPI → Add API → Import OpenAPI) |
| **Auth** | API Key (RapidAPI managed: `X-RapidAPI-Key` + `X-RapidAPI-Host`) |
| **Proxy secret** | Optional `X-RapidAPI-Proxy-Secret` (set `RAPIDAPI_PROXY_SECRET` on the server and the same value in RapidAPI's Secret Headers) |
| **Health check** | `GET /health` → `{"status":"ok"}` |

## Short description (≤ 160 chars)

Score any US facility's supply-chain disruption risk (0–100) from live NWS alerts and USGS earthquakes — MCP-ready.

## Long description (Markdown for the listing page)

**Know in one call whether a US warehouse, factory, port, store or data center is about to be hit by a weather or
seismic hazard — and what action to take.**

US Supply-Chain Disruption & Hazard Alert API uses two **official, keyless U.S. government feeds** — the
**NWS / NOAA Active Alerts API** (`api.weather.gov`) and the **USGS Earthquake API** (`earthquake.usgs.gov`) — and
turns them into a **decision layer**: a deterministic **`disruption_risk_score` (0–100)** and an
**`operational_action`** (`HALT_DISPATCH` · `REROUTE_AND_PREPARE` · `MONITOR` · `NORMAL`). Built for supply-chain ERP,
n8n / Slack bots, ops dashboards and AI agents.

- **`GET /v1/facility-risk`** — one facility, one decision:
  - input: **coordinates** (`lat`, `lon`, `radius_km` 1–500) or **state** (`state=TX`) + optional `name`/`facility_id`
  - `disruption_risk_score` = `min(100, weather_alert_points (50) + earthquake_points (40) + compound_hazard_points (10))`
  - `operational_action{code, priority, risk_band, summary, steps[], review_within_hours}`:
    - **`HALT_DISPATCH`** 80–100 (P1) · **`REROUTE_AND_PREPARE`** 55–79 (P2) · **`MONITOR`** 25–54 (P3) · **`NORMAL`** 0–24 (P4)
  - `components.weather_alert`: max `alert_points` over active NWS alerts affecting the facility, with the controlling
    alert + its full scoring breakdown (`severity_base`, `urgency_factor`, `certainty_factor`, `hazard_weight`,
    `proximity_factor`)
  - `components.earthquake`: max `earthquake_points` over USGS quakes in radius/state and `window_days`, with the
    controlling event + `magnitude_base`, `proximity_factor`, `recency_factor`, tsunami/PAGER boost
  - `reasons[]`, `weather_alerts[]` (sorted, scored, `match_basis` = `point` / `polygon_within_radius` / `state`),
    `earthquakes[]` (with `distance_km`, `hours_since_event`), `summary`, `evidence`
- **`GET /v1/alerts`** — active NWS/NOAA alerts for a state (comma-separated up to 5) or exact point. Normalized
  (`severity`, `urgency`, `certainty`, `hazard_category`, `area_desc`, `expires`, `headline`, `instruction`,
  `api_url`) and scored `alert_points` (0–50). Filters: `severity`, `urgency`, `certainty`, `hazard_category`,
  `event`, `min_points`, `include_expired`; sort `risk` / `time`.
- **`GET /v1/earthquakes`** — USGS earthquakes within `radius_km` of a point or inside a state bbox, last
  `window_days` (1–30, default 7), `min_magnitude` (default 3.0). Each event has `magnitude`, `depth_km`,
  `time_utc`, `place`, `tsunami`, `pager_alert`, `distance_km`, `hours_since_event`, `earthquake_points` (0–40).
  Sort `risk` / `time` / `magnitude`; `tsunami_only`.
- **`as_of`** (YYYY-MM-DD or ISO 8601 datetime) pins the reference time used for alert expiry and quake recency
  (default: now UTC).

### Requests

| Endpoint | operationId | Key query parameters |
| --- | --- | --- |
| `GET /health` | `health_check` | — |
| `GET /v1/facility-risk` | `facility_disruption_risk` | `lat`, `lon`, `state`, `radius_km` (100), `window_days` (7), `min_magnitude` (3.0), `limit` (20), `name`, `facility_id`, `as_of` — supply `lat`+`lon` OR `state` |
| `GET /v1/alerts` | `active_hazard_alerts` | `state` (up to 5, comma-separated), `lat`, `lon`, `severity`, `urgency`, `certainty`, `hazard_category`, `event`, `min_points` (0), `include_expired` (false), `sort` (risk), `limit` (50), `include_geometry` (false), `as_of` |
| `GET /v1/earthquakes` | `recent_earthquakes` | `lat`, `lon`, `state`, `radius_km` (100), `window_days` (7), `min_magnitude` (3.0), `tsunami_only` (false), `sort` (risk), `limit` (50), `as_of` |

### Scoring model (v1.0, auditable)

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
  proximity_factor  point/state 1.0 · polygon within radius: 1 - 0.5 * distance_km / radius_km

earthquake_points (0-40) = max over USGS earthquakes in the area/window of event_points
  event_points = min(40, round_half_up(magnitude_base * proximity_factor * recency_factor) + boost)
  magnitude_base    <2.5 0 · 2.5–2.9 6 · 3.0–3.4 10 · 3.5–3.9 14 · 4.0–4.4 20 · 4.5–4.9 26 ·
                    5.0–5.4 32 · 5.5–5.9 36 · 6.0+ 40
  proximity_factor  coordinates: 1.0 inside 10% of radius, linear to 0.5 at radius_km; state: 0.8
  recency_factor    <=24h 1.0 · <=72h 0.9 · <=168h 0.75 · <=336h 0.6 · <=720h 0.45 · older 0.3
  boost             max(tsunami 5, USGS PAGER yellow 2 / orange 4 / red 5)

compound_hazard_points (0-10)
  +5 concurrent weather (>=20) and seismic (>=10) · +5 two or more hazard categories (each >=8 pts) ·
  +5 two or more Extreme/Severe alerts (each >=16 pts); capped at 10

bands:    critical 80-100 · high 55-79 · moderate 25-54 · low 0-24
actions:  HALT_DISPATCH · REROUTE_AND_PREPARE · MONITOR · NORMAL
```

### What it can and cannot do (be honest with buyers)

- **Informational only — not safety, legal or financial advice.** Follow local emergency-management instructions and
  the original NWS warning text / USGS event page.
- NWS zone-based alerts (no GeoJSON polygon) are matched spatially only for the exact point query; the radius
  extension covers polygonal warnings (severe thunderstorm, tornado, flash flood, etc.).
- State-mode queries use approximate state bounding boxes and a constant 0.8 quake proximity factor; coordinates give
  a sharper facility-level answer.
- Earthquakes: `window_days` default 7 (max 30), `min_magnitude` default 3.0, latest 200 events retrieved; the score
  uses the highest-scoring event, not a sum.
- No login or API key needed upstream. Independent tool, not affiliated with USGS, NOAA or the National Weather Service.

## Endpoints

| Method | Path | operationId | Purpose |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | Liveness probe |
| GET | `/` | `service_index` | Service metadata + scoring model |
| GET | `/v1/facility-risk` | `facility_disruption_risk` | Facility risk score (0–100) + operational action |
| GET | `/v1/alerts` | `active_hazard_alerts` | Active NWS/NOAA alerts by state or point |
| GET | `/v1/earthquakes` | `recent_earthquakes` | Recent USGS earthquakes by radius or state |

## Pricing plans (RapidAPI)

| Plan | Price | Quota | Notes |
| --- | --- | --- | --- |
| **Basic (Free)** | $0 / mo | 20 requests / month | Evaluation |
| **Pro** | $19 / mo | 1,000 requests / month | Ops dashboards, daily facility polling, bots |
| **Ultra** | $49 / mo | 5,000 requests / month | Multi-site monitoring, ERP automation, agent workflows |

Suggested rate limit: Free 1 req/s, Pro/Ultra 5 req/s.

## Example requests

### 1) San Francisco data center risk (coordinates + radius)

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&name=SF%20DC-01" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" -H "X-RapidAPI-Host: supply-chain-hazard-api.p.rapidapi.com"
```

### 2) Houston warehouse risk

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?lat=29.7604&lon=-95.3698&radius_km=100" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" -H "X-RapidAPI-Host: supply-chain-hazard-api.p.rapidapi.com"
```

### 3) Texas state-wide screening

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?state=TX&limit=5" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" -H "X-RapidAPI-Host: supply-chain-hazard-api.p.rapidapi.com"
```

### 4) Extreme/Severe alerts in Texas (tornado / thunderstorm / wind)

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/alerts?state=TX&severity=Extreme,Severe&hazard_category=tornado,thunderstorm,extreme_wind&limit=10" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" -H "X-RapidAPI-Host: supply-chain-hazard-api.p.rapidapi.com"
```

### 5) Earthquakes within 200 km of San Francisco (last 7 days)

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/earthquakes?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&window_days=7" \
  -H "X-RapidAPI-Key: $RAPIDAPI_KEY" -H "X-RapidAPI-Host: supply-chain-hazard-api.p.rapidapi.com"
```

## Sample response excerpt (`GET /v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5`, live capture 2026-12-23, truncated)

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "as_of": "2026-12-23T00:00:00Z",
  "facility": {"input_mode": "coordinates", "latitude": 37.7749, "longitude": -122.4194, "radius_km": 200.0, "state": "CA", "inferred_state": "CA"},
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
    "weather_alert": {"points": 23, "max_points": 50, "active_alert_count": 4, "hazard_categories": ["coastal_flood", "flood"]},
    "earthquake": {"points": 13, "max_points": 40, "event_count": 5, "max_magnitude": 3.76, "nearest_distance_km": 41.0, "proximity_basis": "distance_decay"},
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

Alerts and earthquakes excerpt (`GET /v1/alerts?state=TX&limit=2`, `GET /v1/earthquakes?state=CA&min_magnitude=2.5&limit=2`, live capture 2026-12-23):

```json
{
  "alerts": [
    {"event": "Severe Thunderstorm Warning", "severity": "Severe", "urgency": "Immediate", "certainty": "Observed", "hazard_category": "thunderstorm", "alert_points": 30, "match_basis": "state"},
    {"event": "High Wind Warning", "severity": "Severe", "urgency": "Expected", "certainty": "Likely", "hazard_category": "extreme_wind", "alert_points": 28, "match_basis": "state"}
  ],
  "earthquakes": [
    {"event_id": "nc75480136", "magnitude": 3.92, "place": "8 km ESE of Lopez Point, CA", "tsunami": true, "pager_alert": "green", "earthquake_points": 13},
    {"event_id": "nc75482216", "magnitude": 3.76, "place": "3 km NE of San Ramon, CA", "tsunami": false, "earthquake_points": 11}
  ]
}
```

Full live request/response pairs for every endpoint are in `docs/SAMPLE_OUTPUT.md`.

## Error codes

| HTTP | When |
| --- | --- |
| 200 | Success |
| 401 | `RAPIDAPI_PROXY_SECRET` set on the server and `X-RapidAPI-Proxy-Secret` missing/wrong |
| 422 | Invalid parameter (missing location, both state and lat/lon, unknown state / severity / urgency / certainty / hazard_category / sort, bad `as_of`, out-of-range numbers) or the upstream rejected the query (HTTP 400) |
| 503 | USGS or NWS unavailable (5xx / 429 after retries) or unusable response |

## RapidAPI publish checklist

1. Upload `docs/openapi.json` → confirm 5 operations and the operationIds above.
2. Set the Base URL to your Render service (`supply-chain-hazard-api`).
3. Paste the short and long descriptions from this file.
4. Create plans Free / Pro / Ultra with the quotas above.
5. (Optional) Set `RAPIDAPI_PROXY_SECRET` on Render and the same value in RapidAPI Secret Headers.
6. Test `GET /health` and the five example requests in the RapidAPI console.

## Notes / FAQ

- **Where does the data come from?** Two official, keyless U.S. government APIs: USGS Earthquake API
  (`https://earthquake.usgs.gov/fdsnws/event/1/query`) and NWS/NOAA Active Alerts (`https://api.weather.gov/alerts/active`).
  NWS requires a declarative `User-Agent` header, which the server sends automatically.
- **Why coordinates vs state?** Coordinates + radius give an exact facility-level answer (NWS point query +
  polygonal alert radius scan + USGS radius decay); state mode is a fast screening level over the whole state.
- **How does the action map to the score?** 80–100 `HALT_DISPATCH` · 55–79 `REROUTE_AND_PREPARE` · 25–54 `MONITOR` ·
  0–24 `NORMAL`, each with `steps[]` and `review_within_hours`.
- **Is it reproducible?** Yes — pin `as_of` (e.g. `2026-12-23T00:00:00Z`) to freeze alert expiry and quake recency.
- **Is it fast?** Typical cold call ~0.5–2 s (1–4 cached upstream queries, 5-minute TTL). Cold Render free instance
  wakes in ~30–60 s.
