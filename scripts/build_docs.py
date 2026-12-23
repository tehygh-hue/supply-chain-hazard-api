"""Regenerate docs/openapi.json and docs/SAMPLE_OUTPUT.md from the live app.

Usage (from the project root):
    python3 scripts/build_docs.py

1. Dumps the FastAPI OpenAPI 3.1 schema to docs/openapi.json (static copy shared by
   API.market / RapidAPI / Zyla; operationIds become MCP tool names).
2. Runs the full pytest suite (mocked + live smoke) and records the summary line.
3. Captures real request/response pairs for every endpoint (live USGS + NWS calls)
   into docs/SAMPLE_OUTPUT.md.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.sources import clear_cache  # noqa: E402

DOCS = ROOT / "docs"
AS_OF = "2026-12-23T00:00:00Z"
SF = (37.7749, -122.4194)
HOUSTON = (29.7604, -95.3698)
DENVER = (39.7392, -104.9903)


def _j(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)


def _run_pytest() -> str:
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--no-header"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    summary = lines[-1] if lines else "(no pytest output)"
    if proc.returncode != 0:
        print(out)
        raise SystemExit(f"pytest failed with exit code {proc.returncode}")
    return summary


def _get(client: TestClient, path: str, params: dict | None = None) -> dict[str, Any]:
    r = client.get(path, params=params or {})
    if r.status_code != 200:
        raise SystemExit(f"live call failed: GET {path} -> {r.status_code} {r.text[:300]}")
    return r.json()


def _cell(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, list):
        value = ", ".join(str(x) for x in value)
    elif isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False)
    return str(value).replace("|", "\\|").replace("\n", " ")[:140]


def _table(rows: list[dict[str, Any]], header: list[str], keys: list[str]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    for r in rows:
        out.append("| " + " | ".join(_cell(r.get(k)) for k in keys) + " |")
    return out


def _facility_sections(md: list[str], n: int, title: str, curl: str, body: dict[str, Any]) -> None:
    md.append(f"## {n}. {title}")
    md.append("")
    md.append("```bash")
    md.append(curl)
    md.append("```")
    md.append("")
    md.append("Envelope + facility:")
    md.append("")
    md.append("```json")
    md.append(
        _j(
            {
                "api_version": body["api_version"],
                "service": body["service"],
                "endpoint": body["endpoint"],
                "request_id": body["request_id"],
                "generated_at": body["generated_at"],
                "as_of": body["as_of"],
                "facility": body["facility"],
                "disruption_risk_score": body["disruption_risk_score"],
                "risk_band": body["risk_band"],
                "operational_action_code": body["operational_action_code"],
                "operational_action": body["operational_action"],
            }
        )
    )
    md.append("```")
    md.append("")
    md.append("Components (auditable breakdown) + reasons + summary:")
    md.append("")
    md.append("```json")
    md.append(_j({"components": body["components"], "reasons": body["reasons"], "summary": body["summary"]}))
    md.append("```")
    md.append("")
    if body["weather_alerts"]:
        md.append("Weather alerts (table):")
        md.append("")
        md.extend(
            _table(
                body["weather_alerts"],
                ["points", "event", "severity", "urgency", "certainty", "category", "match_basis", "distance_km", "expires"],
                ["alert_points", "event", "severity", "urgency", "certainty", "hazard_category", "match_basis", "distance_km", "expires"],
            )
        )
        md.append("")
        md.append("Top weather alert (full record):")
        md.append("")
        md.append("```json")
        md.append(_j(body["weather_alerts"][0]))
        md.append("```")
        md.append("")
    else:
        md.append("Weather alerts: `[]` (none affect the facility at `as_of`).")
        md.append("")
    if body["earthquakes"]:
        md.append("Earthquakes (table):")
        md.append("")
        md.extend(
            _table(
                body["earthquakes"],
                ["points", "magnitude", "place", "time_utc", "distance_km", "depth_km", "tsunami", "pager"],
                ["earthquake_points", "magnitude", "place", "time_utc", "distance_km", "depth_km", "tsunami", "pager_alert"],
            )
        )
        md.append("")
        md.append("Top earthquake (full record):")
        md.append("")
        md.append("```json")
        md.append(_j(body["earthquakes"][0]))
        md.append("```")
        md.append("")
    else:
        md.append("Earthquakes: `[]` (none inside the radius/state and window).")
        md.append("")
    md.append("Evidence (upstream queries):")
    md.append("")
    md.append("```json")
    md.append(_j(body["evidence"]))
    md.append("```")
    md.append("")


def main() -> None:
    DOCS.mkdir(parents=True, exist_ok=True)
    clear_cache()
    client = TestClient(app)

    # ---- static OpenAPI (for API.market / RapidAPI / Zyla import)
    spec = client.get("/openapi.json").json()
    (DOCS / "openapi.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ---- full pytest (mocked + live)
    pytest_summary = _run_pytest()

    # ---- live request/response pairs
    health = client.get("/health").json()
    index = client.get("/").json()

    sf = _get(
        client,
        "/v1/facility-risk",
        {"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "window_days": 7,
         "limit": 5, "name": "SF DC-01", "facility_id": "DC-SF-01", "as_of": AS_OF},
    )
    houston = _get(
        client,
        "/v1/facility-risk",
        {"lat": HOUSTON[0], "lon": HOUSTON[1], "radius_km": 100, "limit": 5, "as_of": AS_OF},
    )
    denver = _get(
        client,
        "/v1/facility-risk",
        {"lat": DENVER[0], "lon": DENVER[1], "radius_km": 100, "limit": 5, "as_of": AS_OF},
    )
    tx = _get(client, "/v1/facility-risk", {"state": "TX", "limit": 3, "as_of": AS_OF})
    ca = _get(client, "/v1/facility-risk", {"state": "CA", "min_magnitude": 2.5, "limit": 3, "as_of": AS_OF})

    alerts_tx = _get(client, "/v1/alerts", {"state": "TX", "limit": 5, "as_of": AS_OF})
    alerts_sf = _get(client, "/v1/alerts", {"lat": SF[0], "lon": SF[1], "as_of": AS_OF})
    alerts_sev = _get(
        client, "/v1/alerts", {"state": "TX", "severity": "Extreme,Severe", "hazard_category": "tornado,thunderstorm,extreme_wind", "limit": 3, "as_of": AS_OF}
    )
    eq_ca = _get(client, "/v1/earthquakes", {"state": "CA", "min_magnitude": 2.5, "window_days": 7, "limit": 5, "as_of": AS_OF})
    eq_sf = _get(
        client,
        "/v1/earthquakes",
        {"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "window_days": 7, "limit": 5, "as_of": AS_OF},
    )

    err_missing = client.get("/v1/facility-risk", params={"as_of": AS_OF}).json()
    err_both = client.get("/v1/facility-risk", params={"lat": 29.7, "lon": -95.3, "state": "TX"}).json()
    err_state = client.get("/v1/facility-risk", params={"state": "ZZ"}).json()
    err_radius = client.get("/v1/facility-risk", params={"state": "TX", "radius_km": 1000}).json()
    err_alert_sev = client.get("/v1/alerts", params={"state": "TX", "severity": "NOPE"}).json()
    err_eq_sort = client.get("/v1/earthquakes", params={"state": "CA", "sort": "nope"}).json()

    md: list[str] = []
    md.append("# SAMPLE_OUTPUT — US Supply-Chain Disruption & Hazard Alert API")
    md.append("")
    md.append(f"- Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    md.append(f"- API version: **{health['version']}** · service: `{health['service']}`")
    md.append(f"- Reference time (`as_of`): **{AS_OF}** (default: now in UTC)")
    md.append(f"- pytest result (mock + live): `{pytest_summary}`")
    md.append("")
    md.append(
        "All responses below were produced live: FastAPI `TestClient` → real USGS Earthquake API and NWS/NOAA "
        "Active Alerts API (captured 2026-12-23 UTC, no API keys). Hazards change minute to minute, so counts, alerts "
        "and scores will differ when you re-run with the same `as_of`; the scoring formula and response shape do not."
    )
    md.append("")

    md.append("## 1. GET /health")
    md.append("")
    md.append("```json")
    md.append(_j(health))
    md.append("```")
    md.append("")

    md.append("## 2. GET / — service index (scoring model, operational actions, endpoint list)")
    md.append("")
    md.append("```bash")
    md.append('curl -s "$BASE_URL/"')
    md.append("```")
    md.append("")
    md.append("```json")
    md.append(_j(index))
    md.append("```")
    md.append("")

    _facility_sections(
        md, 3,
        'GET /v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&limit=5 — San Francisco data center (weather + nearby earthquakes)',
        'curl -s "$BASE_URL/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&limit=5&name=SF%20DC-01&facility_id=DC-SF-01"',
        sf,
    )
    _facility_sections(
        md, 4,
        'GET /v1/facility-risk?lat=29.7604&lon=-95.3698&radius_km=100 — Houston warehouse (active Tornado Watch, no recent quakes)',
        'curl -s "$BASE_URL/v1/facility-risk?lat=29.7604&lon=-95.3698&radius_km=100"',
        houston,
    )
    _facility_sections(
        md, 5,
        'GET /v1/facility-risk?lat=39.7392&lon=-104.9903&radius_km=100 — Denver (NORMAL baseline)',
        'curl -s "$BASE_URL/v1/facility-risk?lat=39.7392&lon=-104.9903&radius_km=100"',
        denver,
    )
    _facility_sections(
        md, 6,
        'GET /v1/facility-risk?state=TX&limit=3 — Texas state-wide screening',
        'curl -s "$BASE_URL/v1/facility-risk?state=TX&limit=3"',
        tx,
    )
    _facility_sections(
        md, 7,
        'GET /v1/facility-risk?state=CA&min_magnitude=2.5&limit=3 — California state-wide screening',
        'curl -s "$BASE_URL/v1/facility-risk?state=CA&min_magnitude=2.5&limit=3"',
        ca,
    )

    md.append("## 8. GET /v1/alerts?state=TX&limit=5 — active NWS alerts for Texas")
    md.append("")
    md.append("```bash")
    md.append('curl -s "$BASE_URL/v1/alerts?state=TX&limit=5"')
    md.append("```")
    md.append("")
    md.append("```json")
    md.append(_j({"query": alerts_tx["query"], "summary": alerts_tx["summary"], "evidence": alerts_tx["evidence"]}))
    md.append("```")
    md.append("")
    md.extend(
        _table(
            alerts_tx["alerts"],
            ["points", "event", "severity", "urgency", "certainty", "category", "area", "expires"],
            ["alert_points", "event", "severity", "urgency", "certainty", "hazard_category", "area_desc", "expires"],
        )
    )
    md.append("")
    md.append("Top alert (full record):")
    md.append("")
    md.append("```json")
    md.append(_j(alerts_tx["alerts"][0]))
    md.append("```")
    md.append("")

    md.append("## 9. GET /v1/alerts?lat=37.7749&lon=-122.4194 — NWS point query")
    md.append("")
    md.append("```bash")
    md.append('curl -s "$BASE_URL/v1/alerts?lat=37.7749&lon=-122.4194"')
    md.append("```")
    md.append("")
    md.append("```json")
    md.append(_j({"query": alerts_sf["query"], "summary": alerts_sf["summary"], "evidence": alerts_sf["evidence"]}))
    md.append("```")
    md.append("")
    if alerts_sf["alerts"]:
        md.append("```json")
        md.append(_j(alerts_sf["alerts"][0]))
        md.append("```")
        md.append("")

    md.append('## 10. GET /v1/alerts?state=TX&severity=Extreme,Severe&hazard_category=tornado,thunderstorm,extreme_wind&limit=3 — filtered')
    md.append("")
    md.append("```json")
    md.append(_j({"query": alerts_sev["query"], "summary": alerts_sev["summary"]}))
    md.append("```")
    md.append("")
    md.extend(
        _table(
            alerts_sev["alerts"],
            ["points", "event", "severity", "urgency", "certainty", "category", "area"],
            ["alert_points", "event", "severity", "urgency", "certainty", "hazard_category", "area_desc"],
        )
    )
    md.append("")

    md.append("## 11. GET /v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7&limit=5 — California earthquakes")
    md.append("")
    md.append("```bash")
    md.append('curl -s "$BASE_URL/v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7&limit=5"')
    md.append("```")
    md.append("")
    md.append("```json")
    md.append(_j({"query": eq_ca["query"], "summary": eq_ca["summary"], "evidence": eq_ca["evidence"]}))
    md.append("```")
    md.append("")
    md.extend(
        _table(
            eq_ca["earthquakes"],
            ["points", "magnitude", "place", "time_utc", "depth_km", "tsunami", "pager"],
            ["earthquake_points", "magnitude", "place", "time_utc", "depth_km", "tsunami", "pager_alert"],
        )
    )
    md.append("")
    md.append("Top earthquake (full record):")
    md.append("")
    md.append("```json")
    md.append(_j(eq_ca["earthquakes"][0]))
    md.append("```")
    md.append("")

    md.append("## 12. GET /v1/earthquakes?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5 — earthquakes near San Francisco")
    md.append("")
    md.append("```bash")
    md.append('curl -s "$BASE_URL/v1/earthquakes?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5"')
    md.append("```")
    md.append("")
    md.append("```json")
    md.append(_j({"query": eq_sf["query"], "summary": eq_sf["summary"], "evidence": eq_sf["evidence"]}))
    md.append("```")
    md.append("")
    md.extend(
        _table(
            eq_sf["earthquakes"],
            ["points", "magnitude", "place", "distance_km", "depth_km", "time_utc"],
            ["earthquake_points", "magnitude", "place", "distance_km", "depth_km", "time_utc"],
        )
    )
    md.append("")
    if eq_sf["earthquakes"]:
        md.append("Full record of the top event:")
        md.append("")
        md.append("```json")
        md.append(_j(eq_sf["earthquakes"][0]))
        md.append("```")
        md.append("")

    md.append("## 13. Error responses")
    md.append("")
    md.append("`GET /v1/facility-risk` with no location → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_missing))
    md.append("```")
    md.append("")
    md.append("`GET /v1/facility-risk?lat=29.7&lon=-95.3&state=TX` (both modes) → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_both))
    md.append("```")
    md.append("")
    md.append("`GET /v1/facility-risk?state=ZZ` (unknown state code) → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_state))
    md.append("```")
    md.append("")
    md.append("`GET /v1/facility-risk?state=TX&radius_km=1000` (out of range) → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_radius))
    md.append("```")
    md.append("")
    md.append("`GET /v1/alerts?state=TX&severity=NOPE` → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_alert_sev))
    md.append("```")
    md.append("")
    md.append("`GET /v1/earthquakes?state=CA&sort=nope` → HTTP 422:")
    md.append("")
    md.append("```json")
    md.append(_j(err_eq_sort))
    md.append("```")
    md.append("")
    md.append(
        "Validation failures return HTTP **422** (`detail` string or Pydantic error list); when `RAPIDAPI_PROXY_SECRET` is "
        "configured, a missing/invalid `X-RapidAPI-Proxy-Secret` returns **401**; if USGS or NWS is unavailable "
        "(HTTP 5xx/429 after retries) the API returns **503**; a query the upstream rejects (HTTP 400) is surfaced as **422**."
    )
    md.append("")

    md.append("## 14. Reproduce")
    md.append("")
    md.append("```bash")
    md.append("cd monetization_2500/rapidapi-09-supply-chain-hazards")
    md.append("python3 -m pytest -q                  # mocked + live tests")
    md.append("python3 -m pytest -q -m 'not live'    # mocked only (offline)")
    md.append("uvicorn app.main:app --reload --port 8000")
    md.append("curl -s http://127.0.0.1:8000/health")
    md.append('curl -s "http://127.0.0.1:8000/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5"')
    md.append('curl -s "http://127.0.0.1:8000/v1/facility-risk?state=TX"')
    md.append('curl -s "http://127.0.0.1:8000/v1/alerts?state=TX&limit=5"')
    md.append('curl -s "http://127.0.0.1:8000/v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7"')
    md.append("python3 scripts/build_docs.py        # docs/openapi.json + docs/SAMPLE_OUTPUT.md 재생성")
    md.append("python3 scripts/capture_fixtures.py  # tests/fixtures 재캡처 (선택)")
    md.append("```")
    md.append("")

    (DOCS / "SAMPLE_OUTPUT.md").write_text("\n".join(md), encoding="utf-8")

    print("wrote docs/openapi.json and docs/SAMPLE_OUTPUT.md")
    print("pytest:", pytest_summary)
    print("SF facility:", sf["disruption_risk_score"], sf["risk_band"], sf["operational_action_code"])
    print("Houston facility:", houston["disruption_risk_score"], houston["risk_band"], houston["operational_action_code"])
    print("Denver facility:", denver["disruption_risk_score"], denver["risk_band"], denver["operational_action_code"])
    print("TX state facility:", tx["disruption_risk_score"], tx["risk_band"], tx["operational_action_code"])
    print("CA state facility:", ca["disruption_risk_score"], ca["risk_band"], ca["operational_action_code"])


if __name__ == "__main__":
    main()
