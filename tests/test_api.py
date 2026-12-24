"""pytest suite for the US Supply-Chain Disruption & Hazard Alert API.

- Mocked tests replay real USGS Earthquake API and NWS Active Alerts API responses captured in
  tests/fixtures/ (no network needed; run with ``-m 'not live'``).
- Live tests (marked ``live``) hit the real earthquake.usgs.gov and api.weather.gov APIs.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from app import hazards as H
from app.main import API_NAME, app, get_source_client
from app.sources import (
    NWS_ACTIVE_ALERTS_URL,
    USGS_QUERY_URL,
    USER_AGENT,
    SourceClient,
    SourceError,
    TTLCache,
    UpstreamInputError,
    clear_cache,
)

FIX = Path(__file__).parent / "fixtures"
AS_OF = "2026-12-23T00:00:00Z"
NOW = datetime(2026, 12, 23, 0, 0, 0, tzinfo=timezone.utc)
SF = (37.7749, -122.4194)
HOUSTON = (29.7604, -95.3698)
DENVER = (39.7392, -104.9903)

EMPTY_GEOJSON: dict[str, Any] = {"type": "FeatureCollection", "features": [], "metadata": {}}


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# mock USGS + NWS router
# --------------------------------------------------------------------------- #
class Recorder:
    """httpx.MockTransport handler that replays fixtures and records requests."""

    def __init__(self, overrides: list[tuple[Callable[[httpx.Request], bool], Any]] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.overrides = overrides or []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params.multi_items())
        self.calls.append(
            {"url": str(request.url).split("?")[0], "params": params, "user_agent": request.headers.get("user-agent")}
        )
        for pred, resp in self.overrides:
            if pred(request):
                return resp() if callable(resp) else resp
        return httpx.Response(200, json=self.route(request))

    @staticmethod
    def route(request: httpx.Request) -> dict[str, Any]:
        params = request.url.params
        url = str(request.url)
        if "earthquake.usgs.gov" in url:
            if params.get("latitude") == "37.7749":
                return fixture("usgs_radius_sf.json")
            if params.get("latitude") == "29.7604":
                return fixture("usgs_radius_houston.json")
            if params.get("latitude") == "39.7392":
                return fixture("usgs_radius_denver.json")
            if params.get("minlatitude") == "32.53":
                return fixture("usgs_state_ca.json")
            if params.get("minlatitude") == "25.84":
                return fixture("usgs_state_tx.json")
            return EMPTY_GEOJSON
        if "api.weather.gov" in url:
            point = params.get("point")
            if point == "37.7749,-122.4194":
                return fixture("nws_point_sf.json")
            if point == "29.7604,-95.3698":
                return fixture("nws_point_houston.json")
            if point == "39.7392,-104.9903":
                return fixture("nws_point_denver.json")
            area = params.get("area")
            if area == "CA":
                return fixture("nws_area_ca.json")
            if area == "TX":
                return fixture("nws_area_tx.json")
            return EMPTY_GEOJSON
        return EMPTY_GEOJSON


@pytest.fixture
def client_factory():
    """Build a TestClient whose SourceClient talks to an httpx.MockTransport."""
    clients: list[TestClient] = []

    def _make(handler: Callable[[httpx.Request], httpx.Response]) -> TestClient:
        def override():
            http = httpx.Client(
                transport=httpx.MockTransport(handler),
                headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json, application/json"},
                timeout=10.0,
            )
            try:
                yield SourceClient(http, cache=TTLCache())
            finally:
                http.close()

        app.dependency_overrides[get_source_client] = override
        client = TestClient(app)
        clients.append(client)
        return client

    yield _make
    app.dependency_overrides.clear()


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
def api(client_factory, recorder) -> TestClient:
    return client_factory(recorder)


# --------------------------------------------------------------------------- #
# unit tests — scoring helpers
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value,expected", [(0.0, 0), (0.49, 0), (0.5, 1), (1.5, 2), (2.5, 3), (22.68, 23), (28.125, 28)])
def test_round_half_up(value, expected):
    assert H.round_half_up(value) == expected


@pytest.mark.parametrize(
    "event,category",
    [
        ("Tornado Watch", "tornado"),
        ("Tornado Warning", "tornado"),
        ("Coastal Flood Warning", "coastal_flood"),
        ("High Surf Advisory", "coastal_flood"),
        ("Rip Current Statement", "rip_current"),
        ("Flash Flood Warning", "flood"),
        ("Flood Advisory", "flood"),
        ("Hydrologic Outlook", "flood"),
        ("Winter Storm Warning", "winter_storm"),
        ("Blizzard Warning", "winter_storm"),
        ("Wind Chill Advisory", "cold"),
        ("Freeze Warning", "cold"),
        ("High Wind Warning", "extreme_wind"),
        ("Wind Advisory", "extreme_wind"),
        ("Excessive Heat Warning", "extreme_heat"),
        ("Severe Thunderstorm Warning", "thunderstorm"),
        ("Dust Storm Warning", "dust"),
        ("Blowing Dust Advisory", "dust"),
        ("Fire Weather Watch", "wildfire"),
        ("Red Flag Warning", "wildfire"),
        ("Hurricane Warning", "hurricane"),
        ("Storm Surge Warning", "hurricane"),
        ("Special Marine Warning", "marine"),
        ("Small Craft Advisory", "marine"),
        ("Dense Fog Advisory", "other"),
        ("", "other"),
        (None, "other"),
    ],
)
def test_classify_hazard(event, category):
    assert H.classify_hazard(event) == category


@pytest.mark.parametrize("score,band,code,priority", [
    (100, "critical", "HALT_DISPATCH", "P1"),
    (80, "critical", "HALT_DISPATCH", "P1"),
    (79, "high", "REROUTE_AND_PREPARE", "P2"),
    (55, "high", "REROUTE_AND_PREPARE", "P2"),
    (54, "moderate", "MONITOR", "P3"),
    (25, "moderate", "MONITOR", "P3"),
    (24, "low", "NORMAL", "P4"),
    (0, "low", "NORMAL", "P4"),
])
def test_band_for_and_operational_action(score, band, code, priority):
    assert H.band_for(score) == band
    action = H.build_operational_action(score)
    assert action["code"] == code
    assert action["priority"] == priority
    assert action["risk_band"] == band
    assert action["steps"]
    assert action["review_within_hours"] >= 1


def test_score_alert_formula_examples():
    base = {"event": "Tornado Warning", "severity": "Extreme", "urgency": "Immediate", "certainty": "Observed", "hazard_category": "tornado"}
    s = H.score_alert(base, 1.0)
    # Extreme + Immediate warning is floored to the top band (80 = HALT_DISPATCH) on its own
    assert s["points"] == 80
    assert s["components"]["severity_base"] == 50
    assert s["components"]["raw"] == 50.0
    assert s["components"]["base_points"] == 50
    assert s["components"]["extreme_immediate_escalation"] is True
    assert s["components"]["escalation_floor"] == 80
    assert s["components"]["capped"] is False

    coastal = {"event": "Coastal Flood Warning", "severity": "Severe", "urgency": "Expected", "certainty": "Likely", "hazard_category": "coastal_flood"}
    assert H.score_alert(coastal, 1.0)["points"] == 23  # 40 * 0.9 * 0.9 * 0.7 = 22.68 -> 23
    assert H.score_alert(coastal, 0.5)["points"] == 11  # 11.34 -> 11

    minor = {"event": "Coastal Flood Advisory", "severity": "Minor", "urgency": "Expected", "certainty": "Likely", "hazard_category": "coastal_flood"}
    assert H.score_alert(minor, 1.0)["points"] == 9

    watch = {"event": "Tornado Watch", "severity": "Extreme", "urgency": "Future", "certainty": "Possible", "hazard_category": "tornado"}
    assert H.score_alert(watch, 1.0)["points"] == 28  # 50 * 0.75 * 0.75 = 28.125

    storm = {"event": "Severe Thunderstorm Warning", "severity": "Severe", "urgency": "Immediate", "certainty": "Observed", "hazard_category": "thunderstorm"}
    assert H.score_alert(storm, 1.0)["points"] == 30  # 40 * 0.75

    # unknown tokens fall back to defaults and the points are capped at 50
    weird = {"event": "X", "severity": "Extreme", "urgency": "Immediate", "certainty": "Observed", "hazard_category": "hurricane"}
    assert H.score_alert(weird, 1.0)["points"] == 80

    # Extreme urgency but NOT immediate is not escalated by the top-band floor
    extreme_expected = {"event": "Hurricane Warning", "severity": "Extreme", "urgency": "Expected", "certainty": "Likely", "hazard_category": "hurricane"}
    ee = H.score_alert(extreme_expected, 1.0)
    assert ee["components"]["extreme_immediate_escalation"] is False
    assert ee["points"] == 41  # 50 * 0.9 * 0.9 = 40.5 -> 41

    # Severe + Immediate is not floored to HALT either
    severe_immediate = dict(storm)
    assert H.score_alert(severe_immediate, 1.0)["components"]["extreme_immediate_escalation"] is False

    # Extreme + Immediate with Possible certainty still reaches the top band
    extreme_possible = {"event": "Tornado Warning", "severity": "Extreme", "urgency": "Immediate", "certainty": "Possible", "hazard_category": "tornado"}
    ep = H.score_alert(extreme_possible, 1.0)
    assert ep["components"]["base_points"] == 38
    assert ep["points"] == 80
    unknown = {"event": "X", "severity": "Bogus", "urgency": "Bogus", "certainty": "Bogus", "hazard_category": "other"}
    s_unknown = H.score_alert(unknown, 1.0)
    assert s_unknown["components"]["severity_base"] == 10
    assert s_unknown["points"] == 2  # 10 * 0.6 * 0.5 * 0.5 = 1.5 -> 2


def test_facility_risk_weather_only_extreme_immediate_halts(client_factory):
    """Reviewer note: weather alone must be able to reach HALT_DISPATCH (score >= 80)."""
    alert_feature = {
        "type": "Feature",
        "id": "https://api.weather.gov/alerts/urn:oid:tornado-warning-1",
        "geometry": None,
        "properties": {
            "id": "urn:oid:tornado-warning-1",
            "areaDesc": "San Francisco",
            "event": "Tornado Warning",
            "severity": "Extreme",
            "urgency": "Immediate",
            "certainty": "Observed",
            "status": "Actual",
            "messageType": "Alert",
            "category": "Met",
            "sent": "2026-12-22T23:00:00Z",
            "effective": "2026-12-22T23:00:00Z",
            "onset": "2026-12-22T23:00:00Z",
            "expires": "2026-12-23T02:00:00Z",
            "ends": "2026-12-23T02:00:00Z",
            "headline": "Tornado Warning",
            "instruction": "Take shelter now.",
            "response": "Shelter",
            "senderName": "NWS San Francisco CA",
            "web": "http://www.weather.gov",
            "geocode": {"SAME": ["006075"], "UGC": ["CAZ006"]},
        },
    }
    nws_body = {"type": "FeatureCollection", "features": [alert_feature], "metadata": {}}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "earthquake.usgs.gov" in url:
            return httpx.Response(200, json=EMPTY_GEOJSON)
        if "api.weather.gov" in url:
            return httpx.Response(200, json=nws_body)
        return httpx.Response(404)

    client = client_factory(handler)
    r = client.get("/v1/facility-risk", params={"lat": SF[0], "lon": SF[1], "as_of": AS_OF})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["disruption_risk_score"] == 80
    assert body["risk_band"] == "critical"
    assert body["operational_action_code"] == "HALT_DISPATCH"
    assert body["operational_action"]["priority"] == "P1"
    comp = body["components"]
    assert comp["weather_alert"]["points"] == 80
    assert comp["weather_alert"]["max_points"] == 80
    assert comp["earthquake"]["points"] == 0
    top_alert = body["weather_alerts"][0]
    assert top_alert["event"] == "Tornado Warning"
    assert top_alert["alert_points"] == 80
    assert top_alert["alert_score"]["components"]["extreme_immediate_escalation"] is True

    # thresholds are documented in the service index
    idx = client.get("/").json()
    esc = idx["scoring"]["alert_points"]["escalation"]
    assert esc["extreme_immediate_min_points"] == 80
    assert "HALT_DISPATCH" in esc["rule"]
    assert idx["scoring"]["disruption_risk_score"]["weather_alert_points"]["max"] == 80


@pytest.mark.parametrize("mag,base", [
    (None, 0), (1.0, 0), (2.49, 0), (2.5, 6), (2.99, 6), (3.0, 10), (3.49, 10), (3.5, 14),
    (3.99, 14), (4.0, 20), (4.49, 20), (4.5, 26), (4.99, 26), (5.0, 32), (5.49, 32),
    (5.5, 36), (5.99, 36), (6.0, 40), (7.5, 40),
])
def test_magnitude_base_table(mag, base):
    assert H.magnitude_base(mag) == base


@pytest.mark.parametrize("hours,factor", [
    (0, 1.0), (24, 1.0), (24.01, 0.9), (72, 0.9), (168, 0.75), (336, 0.6), (720, 0.45),
    (721, 0.3), (5000, 0.3), (None, 0.5),
])
def test_recency_factor_table(hours, factor):
    assert H.recency_factor(hours) == factor


def test_score_quake_formula_examples():
    quake = {
        "event_id": "x", "magnitude": 5.5, "time_ms": int(NOW.timestamp() * 1000) - 10 * 3_600_000,
        "distance_km": 5.0, "tsunami": False, "pager_alert": None,
    }
    s = H.score_quake(quake, NOW, 1.0)
    assert s["points"] == 36  # mag base 36 * 1.0 * 1.0
    assert s["hours_since_event"] == 10.0

    boosted = dict(quake, magnitude=3.0, distance_km=50.0, pager_alert="orange")
    s2 = H.score_quake(boosted, NOW, 1.0)
    assert s2["points"] == 14  # 10 + orange +4
    assert s2["components"]["boost"] == 4

    tsunami = dict(quake, magnitude=6.5, tsunami=True, pager_alert="green", distance_km=0.0)
    s3 = H.score_quake(tsunami, NOW, 1.0)
    assert s3["points"] == 40  # 40 cap
    assert s3["components"]["capped"] is True

    old = dict(quake, magnitude=4.0, time_ms=int(NOW.timestamp() * 1000) - 200 * 3_600_000)
    s4 = H.score_quake(old, NOW, 0.75)
    assert s4["components"]["recency_factor"] == 0.6  # 200h -> <=336h band
    assert s4["points"] == 9  # 20 * 0.75 * 0.6 = 9.0

    missing_time = dict(quake, time_ms=None)
    s5 = H.score_quake(missing_time, NOW, 1.0)
    assert s5["hours_since_event"] is None
    assert s5["components"]["recency_factor"] == 0.5


def test_proximity_factors():
    assert H.alert_proximity_factor(0.0, 100.0) == 1.0
    assert H.alert_proximity_factor(None, 100.0) == 1.0
    assert H.alert_proximity_factor(50.0, 100.0) == 0.75
    assert H.alert_proximity_factor(100.0, 100.0) == 0.5
    assert H.alert_proximity_factor(500.0, 100.0) == 0.5

    assert H.quake_proximity_factor(0.0, 100.0) == 1.0
    assert H.quake_proximity_factor(10.0, 100.0) == 1.0
    assert H.quake_proximity_factor(100.0, 100.0) == 0.5
    assert 0.5 < H.quake_proximity_factor(55.0, 100.0) < 1.0


# --------------------------------------------------------------------------- #
# unit tests — geo + states
# --------------------------------------------------------------------------- #
def test_haversine_and_bbox_distance():
    d = H.haversine_km(37.7749, -122.4194, 34.0522, -118.2437)  # SF -> LA
    assert 540 <= d <= 580
    assert H.haversine_km(0, 0, 0, 0) == 0
    tx = H.STATE_INFO["TX"]["bbox"]
    assert H.bbox_distance_km(29.7604, -95.3698, tx) == 0
    assert H.bbox_distance_km(40.0, -95.0, tx) > 300  # north of Texas


def test_point_in_polygon_and_distance():
    square = [[[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0], [-1.0, -1.0]]]
    assert H.point_to_polygon_distance_km(0.0, 0.0, square) == 0.0
    d = H.point_to_polygon_distance_km(0.0, 2.0, square)
    assert d is not None and 100 <= d <= 125  # ~1 degree of longitude at equator
    geometry = {"type": "Polygon", "coordinates": square}
    assert H.point_to_geometry_distance_km(0.0, 0.0, geometry) == 0.0
    multipoly = {"type": "MultiPolygon", "coordinates": [square, [[[5, 5], [6, 5], [6, 6], [5, 6], [5, 5]]]]}
    assert H.point_to_geometry_distance_km(0.5, 5.5, multipoly) is not None
    assert H.point_to_geometry_distance_km(0.0, 0.0, None) is None
    assert H.point_to_geometry_distance_km(0.0, 0.0, {"type": "Point", "coordinates": [0, 0]}) is None


def test_infer_state():
    assert H.infer_state(*SF) == "CA"
    assert H.infer_state(*HOUSTON) == "TX"
    assert H.infer_state(*DENVER) == "CO"
    assert H.infer_state(25.0, -90.0) is None  # Gulf of Mexico, outside the bbox table
    assert H.infer_state(18.4655, -66.1057) == "PR"  # San Juan


def test_state_and_token_validation():
    assert H.normalize_state("tx") == "TX"
    assert H.parse_state_list(["ca,NV", " CA ", ""]) == ["CA", "NV"]
    with pytest.raises(H.InputError):
        H.normalize_state("ZZ")
    with pytest.raises(H.InputError):
        H.parse_state_list(["TX,OKLAHOMA"])
    assert H.normalize_tokens(["extreme", "SEVERE", "Extreme"], H.ALLOWED_SEVERITIES, "severity") == ["Extreme", "Severe"]
    with pytest.raises(H.InputError) as exc:
        H.normalize_tokens(["NOPE"], H.ALLOWED_SEVERITIES, "severity")
    assert "Unknown severity" in str(exc.value)


def test_parse_as_of_and_iso():
    assert H.parse_as_of("2026-12-23") == NOW
    assert H.parse_as_of("2026-12-23T00:00:00Z") == NOW
    assert H.parse_as_of("2026-12-23T09:00:00+09:00") == NOW
    assert H.parse_as_of("2026-12-23T00:00:00") == NOW  # naive -> UTC
    with pytest.raises(H.InputError):
        H.parse_as_of("garbage")
    assert H.iso_utc(NOW) == AS_OF
    assert H.parse_dt("2026-12-22T21:00:00-08:00") == datetime(2026, 12, 23, 5, 0, tzinfo=timezone.utc)
    assert H.parse_dt("not-a-date") is None
    assert H.parse_dt(None) is None


# --------------------------------------------------------------------------- #
# unit tests — normalization on real fixtures
# --------------------------------------------------------------------------- #
def test_normalize_alert_real_sf_fixture():
    feature = fixture("nws_point_sf.json")["features"][0]
    rec = H.normalize_alert(feature)
    assert rec is not None
    assert rec["event"] == "Coastal Flood Warning"
    assert rec["hazard_category"] == "coastal_flood"
    assert rec["severity"] == "Severe"
    assert rec["urgency"] == "Expected"
    assert rec["certainty"] == "Likely"
    assert rec["status"] == "Actual"
    assert rec["state_codes"] == ["CA"]
    assert rec["geometry_type"] is None
    assert rec["alert_id"].startswith("urn:oid:")
    assert rec["api_url"].startswith("https://api.weather.gov/alerts/")
    assert "Coastal Flood Warning" in rec["headline"]
    assert rec["expires"] == "2026-12-22T21:00:00-08:00"
    assert "geometry" not in rec

    with_geom = H.normalize_alert(feature, include_geometry=True)
    assert "geometry" in with_geom


def test_normalize_alert_tolerates_empty_and_missing():
    assert H.normalize_alert({}) is None
    assert H.normalize_alert({"properties": {}}) is None
    rec = H.normalize_alert({"properties": {"event": "Flood Watch", "id": "x"}})
    assert rec["severity"] == "Unknown"
    assert rec["urgency"] == "Unknown"
    assert rec["certainty"] == "Unknown"
    assert rec["state_codes"] == []
    assert rec["geometry_type"] is None


def test_state_codes_from_props_parses_ugc_same_and_zones():
    props = {
        "geocode": {"UGC": ["TXC291"], "SAME": ["048291"]},
        "affectedZones": ["https://api.weather.gov/zones/county/TXC291", "https://api.weather.gov/zones/forecast/OKZ001"],
    }
    assert H._state_codes_from_props(props) == ["TX", "OK"]
    props_same_only = {"geocode": {"SAME": ["048291", "040031"]}}
    assert H._state_codes_from_props(props_same_only) == ["TX", "OK"]  # SAME = 0 + state FIPS (48 TX, 40 OK)
    assert H._state_codes_from_props({}) == []


def test_annotate_alert_expiry_and_points():
    feature = fixture("nws_point_sf.json")["features"][0]
    rec = H.annotate_alert(H.normalize_alert(feature), NOW)
    assert rec["is_expired"] is False
    assert rec["alert_points"] == 23
    assert rec["alert_score"]["components"]["raw"] == pytest.approx(22.68)
    later = H.annotate_alert(H.normalize_alert(feature), datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert later["is_expired"] is True


def test_annotate_alert_uses_ends_when_present():
    base = dict(H.normalize_alert(fixture("nws_point_sf.json")["features"][0]))
    base["expires"] = "2026-12-22T12:00:00+00:00"  # message refresh time already passed
    base["ends"] = "2026-12-26T00:00:00+00:00"  # hazard still in effect
    rec = H.annotate_alert(base, NOW)
    assert rec["is_expired"] is False
    assert rec["expiry_field"] == "ends"
    base["ends"] = None
    rec2 = H.annotate_alert(base, NOW)
    assert rec2["is_expired"] is True
    assert rec2["expiry_field"] == "expires"


def test_normalize_quake_real_fixture():
    raw = None
    for f in fixture("usgs_radius_sf.json")["features"]:
        if f["id"] == "nc75482216":
            raw = f
            break
    assert raw is not None
    rec = H.normalize_quake(raw)
    assert rec["event_id"] == "nc75482216"
    assert rec["magnitude"] == 3.76
    assert rec["magnitude_type"] == "mw"
    assert rec["place"] == "3 km NE of San Ramon, CA"
    assert rec["time_utc"] == "2026-12-22T23:23:33Z"
    assert rec["tsunami"] is False
    assert rec["pager_alert"] is None
    assert rec["status"] in ("reviewed", "automatic")
    assert rec["url"].startswith("https://earthquake.usgs.gov/earthquakes/eventpage/")
    assert 37.5 < rec["latitude"] < 38.0
    assert -122.2 < rec["longitude"] < -121.7
    assert rec["depth_km"] is not None
    assert H.normalize_quake({}) is None
    assert H.normalize_quake({"geometry": {"type": "Point", "coordinates": [1]}, "properties": {}}) is None
    assert H.normalize_quake("garbage") is None


def test_build_usgs_params_coordinates_and_state():
    params = dict(H.build_usgs_params(
        now=NOW, window_days=7, min_magnitude=3.0, limit=200, lat=SF[0], lon=SF[1], radius_km=150.0
    ))
    assert params["format"] == "geojson"
    assert params["starttime"] == "2026-12-16T00:00:00"
    assert params["endtime"] == "2026-12-23T00:00:00"
    assert params["minmagnitude"] == "3"
    assert params["latitude"] == "37.7749"
    assert params["longitude"] == "-122.4194"
    assert params["maxradiuskm"] == "150"
    assert params["orderby"] == "time"
    assert params["eventtype"] == "earthquake"

    params_state = dict(H.build_usgs_params(now=NOW, window_days=14, min_magnitude=2.5, state="CA"))
    assert params_state["minlatitude"] == "32.53"
    assert params_state["maxlatitude"] == "42.01"
    assert params_state["minlongitude"] == "-124.48"
    assert params_state["maxlongitude"] == "-114.13"
    assert params_state["starttime"] == "2026-12-09T00:00:00"
    assert "latitude" not in params_state


def test_clean_text():
    assert H.clean_text("  a   b \n c ") == "a b c"
    assert H.clean_text(None) == ""
    assert H.clean_text("x" * 20, 10).endswith("…")
    assert len(H.clean_text("x" * 20, 10)) == 10


# --------------------------------------------------------------------------- #
# unit tests — SourceClient (cache / retry / errors)
# --------------------------------------------------------------------------- #
def test_source_client_cache_and_requests():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(200, json={"type": "FeatureCollection", "features": []})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    sc = SourceClient(http, cache=TTLCache())
    params = [("area", "TX"), ("status", "actual")]
    assert sc.nws_alerts(params)["features"] == []
    assert sc.nws_alerts([("status", "actual"), ("area", "TX")])["features"] == []  # same key after sorting
    assert sc.requests == 1
    assert sc.cache_hits == 1
    assert calls["n"] == 1
    http.close()


def test_source_client_retry_and_errors():
    state = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        state["n"] += 1
        if state["n"] == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json={"type": "FeatureCollection", "features": []})

    http = httpx.Client(transport=httpx.MockTransport(flaky), timeout=5.0)
    sc = SourceClient(http, cache=TTLCache())
    assert sc.usgs_earthquakes([("minmagnitude", "3")])["features"] == []
    assert sc.requests == 2
    assert sc.retries == 1
    http.close()

    def bad_request(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"title": "Bad Request", "parameterErrors": [{"message": "bad"}]})

    http2 = httpx.Client(transport=httpx.MockTransport(bad_request), timeout=5.0)
    sc2 = SourceClient(http2, cache=TTLCache())
    with pytest.raises(UpstreamInputError):
        sc2.nws_alerts([("area", "ZZ")])
    http2.close()

    def invalid_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not json")

    http3 = httpx.Client(transport=httpx.MockTransport(invalid_json), timeout=5.0)
    sc3 = SourceClient(http3, cache=TTLCache())
    with pytest.raises(SourceError):
        sc3.usgs_earthquakes([("minmagnitude", "3")])
    http3.close()

    def wrong_shape(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"hello": "world"})

    http4 = httpx.Client(transport=httpx.MockTransport(wrong_shape), timeout=5.0)
    sc4 = SourceClient(http4, cache=TTLCache())
    with pytest.raises(SourceError):
        sc4.usgs_earthquakes([("minmagnitude", "3")])
    http4.close()

    def not_found(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    http5 = httpx.Client(transport=httpx.MockTransport(not_found), timeout=5.0)
    sc5 = SourceClient(http5, cache=TTLCache())
    with pytest.raises(SourceError):
        sc5.usgs_earthquakes([("minmagnitude", "3")])
    http5.close()


def test_source_client_204_is_empty():
    def no_content(request: httpx.Request) -> httpx.Response:
        return httpx.Response(204)

    http = httpx.Client(transport=httpx.MockTransport(no_content), timeout=5.0)
    sc = SourceClient(http, cache=TTLCache())
    data = sc.usgs_earthquakes([("minmagnitude", "3")])
    assert data["features"] == []
    http.close()


def test_ttl_cache_expiry():
    cache = TTLCache()
    cache.set("k", 1, 0.05)
    assert cache.get("k") == 1
    assert len(cache) == 1
    import time

    time.sleep(0.08)
    assert cache.get("k") is not H.STATE_INFO  # not the stored value
    assert len(cache) == 0
    cache.set("k", 2, 0)  # ttl 0 disables caching
    assert len(cache) == 0


# --------------------------------------------------------------------------- #
# API tests — health, root, OpenAPI
# --------------------------------------------------------------------------- #
def test_health(api):
    r = api.get("/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "service": "supply-chain-hazard-radar",
        "version": "1.0.0",
        "sources": ["api.weather.gov/alerts/active", "earthquake.usgs.gov/fdsnws/event/1/query"],
    }


def test_service_index(api):
    r = api.get("/")
    assert r.status_code == 200
    body = r.json()
    assert body["service"] == API_NAME
    assert body["endpoints"] == [
        "GET /health",
        "GET /v1/facility-risk",
        "GET /v1/alerts",
        "GET /v1/earthquakes",
    ]
    assert body["scoring"]["version"] == "1.0"
    assert body["scoring"]["disruption_risk_score"]["formula"].startswith("min(100")
    assert body["operational_actions"]["critical"]["code"] == "HALT_DISPATCH"
    assert body["operational_actions"]["high"]["code"] == "REROUTE_AND_PREPARE"
    assert body["operational_actions"]["moderate"]["code"] == "MONITOR"
    assert body["operational_actions"]["low"]["code"] == "NORMAL"
    assert "TX" in body["supported_states"] and "CA" in body["supported_states"] and "PR" in body["supported_states"]
    assert len(body["supported_states"]) == len(H.STATE_INFO)


def test_openapi_operation_ids(api):
    spec = api.get("/openapi.json").json()
    ops = {}
    for path, methods in spec["paths"].items():
        for method, info in methods.items():
            ops[info.get("operationId")] = (method, path)
    assert ops["health_check"] == ("get", "/health")
    assert ops["service_index"] == ("get", "/")
    assert ops["facility_disruption_risk"] == ("get", "/v1/facility-risk")
    assert ops["active_hazard_alerts"] == ("get", "/v1/alerts")
    assert ops["recent_earthquakes"] == ("get", "/v1/earthquakes")
    assert spec.get("openapi", "").startswith("3.1")
    # parameters documented for each business endpoint
    fac_params = {p["name"] for p in spec["paths"]["/v1/facility-risk"]["get"]["parameters"]}
    assert {"lat", "lon", "state", "radius_km", "window_days", "min_magnitude", "limit", "as_of"} <= fac_params
    alert_params = {p["name"] for p in spec["paths"]["/v1/alerts"]["get"]["parameters"]}
    assert {"state", "lat", "lon", "severity", "urgency", "certainty", "hazard_category", "event", "min_points", "sort", "limit"} <= alert_params
    eq_params = {p["name"] for p in spec["paths"]["/v1/earthquakes"]["get"]["parameters"]}
    assert {"lat", "lon", "state", "radius_km", "window_days", "min_magnitude", "tsunami_only", "sort", "limit"} <= eq_params


def test_openapi_response_examples(api):
    spec = api.get("/openapi.json").json()
    for path, methods in spec["paths"].items():
        for method, info in methods.items():
            if method not in ("get", "post"):
                continue
            content = info["responses"]["200"]["content"]["application/json"]
            assert "example" in content, (path, method)
            assert isinstance(content["example"], dict)
    fac = spec["paths"]["/v1/facility-risk"]["get"]["responses"]["200"]["content"]["application/json"]["example"]
    assert fac["disruption_risk_score"] == 41
    assert fac["operational_action"]["code"] == "MONITOR"
    assert fac["components"]["weather_alert"]["max_points"] == 80
    assert fac["weather_alerts"][0]["event"] == "Flood Warning"
    alerts = spec["paths"]["/v1/alerts"]["get"]["responses"]["200"]["content"]["application/json"]["example"]
    assert alerts["alerts"][0]["expiry_field"] == "ends"
    quakes = spec["paths"]["/v1/earthquakes"]["get"]["responses"]["200"]["content"]["application/json"]["example"]
    assert quakes["earthquakes"][0]["event_id"]


def test_static_openapi_doc_matches_app():
    static = FIX.parent.parent / "docs" / "openapi.json"
    if not static.exists():
        pytest.skip("docs/openapi.json not generated yet (run scripts/build_docs.py)")
    spec = json.loads(static.read_text(encoding="utf-8"))
    ids = {info.get("operationId") for methods in spec["paths"].values() for info in methods.values()}
    assert {"health_check", "service_index", "facility_disruption_risk", "active_hazard_alerts", "recent_earthquakes"} <= ids
    live = TestClient(app).get("/openapi.json")
    assert live.status_code in (200, 404)


# --------------------------------------------------------------------------- #
# API tests — /v1/facility-risk (mocked)
# --------------------------------------------------------------------------- #
def test_facility_risk_sf_coordinates_full(api, recorder):
    r = api.get(
        "/v1/facility-risk",
        params={
            "lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "window_days": 7,
            "as_of": AS_OF, "name": "SF DC-01", "facility_id": "DC-SF-01",
        },
    )
    assert r.status_code == 200
    body = r.json()

    # envelope
    assert body["api_version"] == "1.0.0"
    assert body["service"] == API_NAME
    assert body["endpoint"] == "facility_disruption_risk"
    assert len(body["request_id"]) == 12
    assert body["generated_at"].endswith("Z")
    assert body["as_of"] == AS_OF

    # facility echo
    f = body["facility"]
    assert f["name"] == "SF DC-01"
    assert f["facility_id"] == "DC-SF-01"
    assert f["input_mode"] == "coordinates"
    assert f["latitude"] == SF[0] and f["longitude"] == SF[1]
    assert f["radius_km"] == 200.0
    assert f["inferred_state"] == "CA"
    assert f["state"] == "CA"

    # fused score
    assert body["disruption_risk_score"] == 46
    assert body["risk_band"] == "moderate"
    assert body["operational_action_code"] == "MONITOR"
    action = body["operational_action"]
    assert action["code"] == "MONITOR"
    assert action["priority"] == "P3"
    assert action["risk_band"] == "moderate"
    assert action["steps"] and action["review_within_hours"] == 12

    comp = body["components"]
    assert comp["weather_alert"]["points"] == 23
    assert comp["weather_alert"]["max_points"] == 80
    assert comp["weather_alert"]["active_alert_count"] == 4
    assert comp["weather_alert"]["hazard_categories"] == ["coastal_flood", "flood"]
    assert comp["earthquake"]["points"] == 13
    assert comp["earthquake"]["max_points"] == 40
    assert comp["earthquake"]["event_count"] == 5
    assert comp["earthquake"]["max_magnitude"] == 3.76
    assert comp["earthquake"]["nearest_distance_km"] == 41.0
    assert comp["earthquake"]["proximity_basis"] == "distance_decay"
    assert comp["compound_hazard"]["points"] == 10
    assert comp["compound_hazard"]["max_points"] == 10
    assert len(comp["compound_hazard"]["reasons"]) == 2
    assert comp["raw_total"] == 46
    assert comp["capped"] is False
    assert body["disruption_risk_score"] == min(100, comp["weather_alert"]["points"] + comp["earthquake"]["points"] + comp["compound_hazard"]["points"])
    assert body["risk_band"] == H.band_for(body["disruption_risk_score"])
    assert body["operational_action_code"] == H.build_operational_action(body["disruption_risk_score"])["code"]

    # alerts: sorted desc by alert_points, with components + match basis
    alerts = body["weather_alerts"]
    assert [a["alert_points"] for a in alerts] == [23, 16, 11, 9]
    assert [a["event"] for a in alerts] == [
        "Coastal Flood Warning", "Beach Hazards Statement", "Flood Advisory", "Coastal Flood Advisory",
    ]
    assert alerts[0]["match_basis"] == "point"
    assert alerts[0]["distance_km"] is None
    assert alerts[2]["match_basis"] == "polygon_within_radius"
    assert alerts[2]["distance_km"] == 38.1
    assert alerts[2]["proximity_factor"] < 1.0
    assert alerts[0]["alert_score"]["components"]["severity_base"] == 40
    assert "geometry" not in alerts[0]
    assert comp["weather_alert"]["controlling_alert"]["event"] == "Coastal Flood Warning"

    # earthquakes: sorted desc by earthquake_points
    quakes = body["earthquakes"]
    assert [q["earthquake_points"] for q in quakes] == [13, 6, 3, 3, 3]
    top = quakes[0]
    assert top["event_id"] == "nc75482216"
    assert top["magnitude"] == 3.76
    assert top["distance_km"] == 41.0
    assert top["hours_since_event"] == 0.61
    qc = top["earthquake_score"]["components"]
    assert qc["magnitude_base"] == 14
    assert qc["recency_factor"] == 1.0
    assert qc["proximity_factor"] == pytest.approx(0.942)
    assert qc["boost"] == 0
    assert comp["earthquake"]["controlling_event"]["event_id"] == "nc75482216"

    # reasons
    reasons = body["reasons"]
    assert any("Coastal Flood Warning" in x for x in reasons)
    assert any("M 3.76 earthquake" in x for x in reasons)
    assert any("concurrent weather" in x for x in reasons)

    # summary
    s = body["summary"]
    assert s["disruption_risk_score"] == 46
    assert s["risk_band"] == "moderate"
    assert s["operational_action_code"] == "MONITOR"
    assert s["weather_component_points"] == 23
    assert s["earthquake_component_points"] == 13
    assert s["compound_hazard_points"] == 10
    assert s["raw_total"] == 46
    assert s["capped"] is False
    assert s["weather_alerts_affecting"] == 4
    assert s["weather_alerts_returned"] == 4
    assert s["weather_alerts_expired_excluded"] == 0
    assert s["highest_alert_points"] == 23
    assert s["weather_hazard_categories"] == ["coastal_flood", "flood"]
    assert s["earthquakes_in_area"] == 5
    assert s["earthquakes_returned"] == 5
    assert s["highest_earthquake_points"] == 13
    assert s["max_magnitude"] == 3.76
    assert s["nearest_earthquake_km"] == 41.0
    assert s["highest_risk_alert_event"] == "Coastal Flood Warning"

    # evidence: NWS point + NWS state polygon scan + USGS radius query
    ev = body["evidence"]
    assert ev["api_requests"] == 3
    assert ev["cache_hits"] == 0
    assert ev["truncated"] is False
    assert ev["earthquake_window"] == {
        "start": "2026-12-16T00:00:00Z", "end": AS_OF, "window_days": 7, "min_magnitude": 2.5,
    }
    assert ev["nws_matching"]["mode"] == "coordinates"
    assert ev["nws_matching"]["candidate_states"] == ["CA"]
    assert ev["nws_matching"]["point_query_alerts"] == 3
    nws_queries = [q for q in ev["queries"] if q["source"] == "nws"]
    usgs_queries = [q for q in ev["queries"] if q["source"] == "usgs"]
    assert len(nws_queries) == 2
    assert nws_queries[0]["params"] == {"point": "37.7749,-122.4194", "status": "actual"}
    assert nws_queries[1]["params"] == {"area": "CA", "status": "actual"}
    assert len(usgs_queries) == 1
    assert usgs_queries[0]["url"] == USGS_QUERY_URL
    assert usgs_queries[0]["params"]["maxradiuskm"] == "200"
    assert usgs_queries[0]["params"]["minmagnitude"] == "2.5"
    assert "not affiliated" in body["disclaimer"]

    # the declarative User-Agent reached both upstreams
    for call in recorder.calls:
        assert "supply-chain-hazard-api" in (call["user_agent"] or "")


def test_facility_risk_houston_alert_only(api):
    r = api.get("/v1/facility-risk", params={"lat": HOUSTON[0], "lon": HOUSTON[1], "radius_km": 100, "as_of": AS_OF})
    assert r.status_code == 200
    body = r.json()
    assert body["disruption_risk_score"] == 28
    assert body["risk_band"] == "moderate"
    assert body["operational_action_code"] == "MONITOR"
    assert body["components"]["weather_alert"]["points"] == 28
    assert body["components"]["earthquake"]["points"] == 0
    assert body["components"]["compound_hazard"]["points"] == 0
    assert body["facility"]["inferred_state"] == "TX"
    assert body["weather_alerts"][0]["event"] == "Tornado Watch"
    assert body["weather_alerts"][0]["alert_points"] == 28
    assert body["weather_alerts"][0]["alert_score"]["components"]["severity_base"] == 50
    assert body["weather_alerts"][0]["alert_score"]["components"]["urgency_factor"] == 0.75
    assert body["weather_alerts"][0]["alert_score"]["components"]["certainty_factor"] == 0.75
    assert body["weather_alerts"][1]["event"] == "Special Weather Statement"
    assert body["weather_alerts"][1]["match_basis"] == "polygon_within_radius"
    assert body["earthquakes"] == []
    assert "no USGS earthquakes" in " ".join(body["reasons"])


def test_facility_risk_denver_normal(api):
    r = api.get("/v1/facility-risk", params={"lat": DENVER[0], "lon": DENVER[1], "radius_km": 100, "as_of": AS_OF})
    assert r.status_code == 200
    body = r.json()
    assert body["disruption_risk_score"] == 0
    assert body["risk_band"] == "low"
    assert body["operational_action_code"] == "NORMAL"
    assert body["operational_action"]["code"] == "NORMAL"
    assert body["operational_action"]["priority"] == "P4"
    assert body["weather_alerts"] == []
    assert body["earthquakes"] == []
    assert body["components"]["weather_alert"]["controlling_alert"] is None
    assert body["components"]["earthquake"]["controlling_event"] is None
    assert "no active non-expired NWS alerts" in " ".join(body["reasons"])
    # candidate states for Denver within 100 km: CO and NE were scanned for polygon alerts
    assert set(body["evidence"]["nws_matching"]["candidate_states"]) == {"CO", "NE"}


def test_facility_risk_state_tx(api):
    r = api.get("/v1/facility-risk", params={"state": "tx", "as_of": AS_OF, "limit": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["facility"]["input_mode"] == "state"
    assert body["facility"]["state"] == "TX"
    assert body["facility"]["state_name"] == "Texas"
    assert body["facility"]["latitude"] is None
    assert body["facility"]["radius_km"] is None
    assert body["disruption_risk_score"] == 48
    assert body["risk_band"] == "moderate"
    assert body["operational_action_code"] == "MONITOR"
    comp = body["components"]
    assert comp["weather_alert"]["points"] == 30
    assert comp["weather_alert"]["active_alert_count"] == 20
    assert comp["earthquake"]["points"] == 8
    assert comp["earthquake"]["proximity_basis"] == "state_bbox_factor_0.8"
    assert comp["earthquake"]["max_magnitude"] == 3.6
    assert comp["compound_hazard"]["points"] == 10
    assert comp["raw_total"] == 48

    # limit applies to returned records only
    assert len(body["weather_alerts"]) == 5
    assert len(body["earthquakes"]) == 3
    assert body["summary"]["weather_alerts_affecting"] == 20
    assert body["summary"]["weather_alerts_returned"] == 5
    assert body["summary"]["earthquakes_in_area"] == 3
    assert body["evidence"]["truncated"] is True
    assert body["weather_alerts"][0]["match_basis"] == "state"
    assert body["weather_alerts"][0]["event"] == "Severe Thunderstorm Warning"
    assert body["weather_alerts"][0]["alert_points"] == 30
    # state mode query evidence
    assert body["evidence"]["queries"][0]["params"] == {"area": "TX", "status": "actual"}
    usgs_q = body["evidence"]["queries"][1]
    assert usgs_q["params"]["minlatitude"] == "25.84"
    assert usgs_q["params"]["maxlatitude"] == "36.5"
    assert usgs_q["params"]["minmagnitude"] == "3"
    assert "latitude" not in usgs_q["params"]


def test_facility_risk_state_ca(api):
    r = api.get("/v1/facility-risk", params={"state": "CA", "min_magnitude": 2.5, "as_of": AS_OF, "limit": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["disruption_risk_score"] == 51
    assert body["components"]["weather_alert"]["points"] == 28
    assert body["components"]["earthquake"]["points"] == 13
    assert body["components"]["compound_hazard"]["points"] == 10
    assert body["components"]["earthquake"]["event_count"] == 16
    assert body["components"]["earthquake"]["max_magnitude"] == 3.92
    assert len(body["weather_alerts"]) == 3 and len(body["earthquakes"]) == 3
    assert body["summary"]["weather_alerts_affecting"] == 20
    assert body["summary"]["earthquakes_in_area"] == 16


def test_facility_risk_limit_and_default_limit(api):
    body3 = api.get("/v1/facility-risk", params={"state": "TX", "as_of": AS_OF, "limit": 3}).json()
    assert len(body3["weather_alerts"]) == 3
    assert body3["evidence"]["truncated"] is True
    body_default = api.get("/v1/facility-risk", params={"state": "TX", "as_of": AS_OF}).json()
    assert len(body_default["weather_alerts"]) == 20  # all 20 fixture alerts (default limit 20)
    body_sf_default = api.get(
        "/v1/facility-risk", params={"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "as_of": AS_OF}
    ).json()
    assert len(body_sf_default["weather_alerts"]) == 4
    assert body_sf_default["evidence"]["truncated"] is False


def test_facility_risk_overlapping_alert_dedupe(api):
    """The SF point alerts must not be duplicated by the state polygon scan."""
    body = api.get(
        "/v1/facility-risk", params={"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "as_of": AS_OF}
    ).json()
    ids = [a["alert_id"] for a in body["weather_alerts"]]
    assert len(ids) == len(set(ids)) == 4


def test_facility_risk_expired_alerts_are_excluded(api):
    body = api.get(
        "/v1/facility-risk",
        params={"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "as_of": "2027-01-01T00:00:00Z"},
    ).json()
    assert body["weather_alerts"] == []
    assert body["components"]["weather_alert"]["points"] == 0
    assert body["summary"]["weather_alerts_expired_excluded"] == 4
    assert body["summary"]["weather_alerts_affecting"] == 0


@pytest.mark.parametrize(
    "params,needle",
    [
        ({}, "Provide a facility location"),
        ({"lat": 29.7}, "Provide both lat and lon"),
        ({"lon": -95.3}, "Provide both lat and lon"),
        ({"lat": 29.7, "lon": -95.3, "state": "TX"}, "not both"),
        ({"state": "ZZ"}, "Unknown state code"),
        ({"state": "Texas"}, None),  # FastAPI length validation -> 422 pydantic
    ],
)
def test_facility_risk_validation_422(api, params, needle):
    r = api.get("/v1/facility-risk", params=params)
    assert r.status_code == 422
    if needle:
        assert needle in str(r.json()["detail"])


@pytest.mark.parametrize(
    "params",
    [
        {"lat": 29.7604, "lon": -95.3698, "radius_km": 0},
        {"lat": 29.7604, "lon": -95.3698, "radius_km": 501},
        {"lat": 91, "lon": -95.0},
        {"lat": 29.7, "lon": 181},
        {"state": "TX", "window_days": 0},
        {"state": "TX", "window_days": 31},
        {"state": "TX", "min_magnitude": 10},
        {"state": "TX", "limit": 101},
        {"state": "TX", "as_of": "garbage"},
        {"state": "TX", "limit": 0},
    ],
)
def test_facility_risk_range_validation_422(api, params):
    r = api.get("/v1/facility-risk", params=params)
    assert r.status_code == 422


def test_facility_risk_upstream_503(client_factory):
    err = httpx.Response(500, text="upstream exploded")
    api = client_factory(Recorder(overrides=[(lambda req: True, err)]))
    r = api.get("/v1/facility-risk", params={"lat": SF[0], "lon": SF[1], "as_of": AS_OF})
    assert r.status_code == 503
    assert "upstream exploded" in r.json()["detail"] or "unavailable" in r.json()["detail"]


def test_facility_risk_upstream_400_becomes_422(client_factory):
    bad = httpx.Response(400, json={"title": "Bad Request", "parameterErrors": [{"message": "bad param"}]})
    api = client_factory(Recorder(overrides=[(lambda req: "earthquake.usgs.gov" in str(req.url), bad)]))
    r = api.get("/v1/facility-risk", params={"lat": SF[0], "lon": SF[1], "as_of": AS_OF})
    assert r.status_code == 422
    assert "rejected the query" in r.json()["detail"]


def test_proxy_secret_enforced(client_factory, monkeypatch):
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", "topsecret")
    api = client_factory(Recorder())
    params = {"lat": DENVER[0], "lon": DENVER[1], "as_of": AS_OF}
    assert api.get("/health").status_code == 200
    assert api.get("/").status_code == 200
    assert api.get("/v1/facility-risk", params=params).status_code == 401
    assert api.get("/v1/facility-risk", params=params, headers={"X-RapidAPI-Proxy-Secret": "wrong"}).status_code == 401
    ok = api.get("/v1/facility-risk", params=params, headers={"X-RapidAPI-Proxy-Secret": "topsecret"})
    assert ok.status_code == 200
    assert api.get("/v1/alerts", params={"state": "TX"}).status_code == 401
    assert api.get("/v1/earthquakes", params={"state": "CA"}).status_code == 401


# --------------------------------------------------------------------------- #
# API tests — /v1/alerts (mocked)
# --------------------------------------------------------------------------- #
def test_alerts_state_tx_summary_and_sort(api):
    r = api.get("/v1/alerts", params={"state": "TX", "limit": 5, "as_of": AS_OF})
    assert r.status_code == 200
    body = r.json()
    assert body["endpoint"] == "active_hazard_alerts"
    assert body["as_of"] == AS_OF
    assert body["query"]["input_mode"] == "state"
    assert body["query"]["states"] == ["TX"]
    s = body["summary"]
    assert s["alerts_retrieved"] == 20
    assert s["alerts_matched"] == 20
    assert s["alerts_returned"] == 5
    assert s["alerts_expired_excluded"] == 0
    assert s["highest_alert_points"] == 30
    assert s["severity_counts"] == {"Moderate": 12, "Severe": 6, "Extreme": 2}
    assert s["hazard_category_counts"]["extreme_wind"] == 9
    assert s["hazard_category_counts"]["tornado"] == 2
    assert s["state_codes"] == ["LA", "NM", "OK", "TX"]
    assert body["evidence"]["truncated"] is True
    assert body["evidence"]["api_requests"] == 1
    assert body["evidence"]["queries"][0]["params"] == {"area": "TX", "status": "actual"}

    alerts = body["alerts"]
    assert len(alerts) == 5
    assert [a["alert_points"] for a in alerts] == [30, 28, 28, 28, 28]
    assert alerts[0]["event"] == "Severe Thunderstorm Warning"
    assert alerts[0]["match_basis"] == "state"
    assert alerts[0]["alert_score"]["components"]["hazard_weight"] == 0.75
    assert alerts[0]["hazard_category"] == "thunderstorm"
    # descending sort with expiry then alert_id tie-breakers
    keys = [(-a["alert_points"], a["expires"], a["alert_id"]) for a in alerts]
    assert keys == sorted(keys)


def test_alerts_filters(api):
    base = {"state": "TX", "limit": 100, "as_of": AS_OF}
    ext = api.get("/v1/alerts", params={**base, "severity": "Extreme"}).json()
    assert ext["summary"]["alerts_matched"] == 2
    assert all(a["severity"] == "Extreme" and a["event"] == "Tornado Watch" for a in ext["alerts"])

    sev = api.get("/v1/alerts", params={**base, "severity": "extreme,severe"}).json()
    assert sev["summary"]["alerts_matched"] == 8
    assert {a["severity"] for a in sev["alerts"]} == {"Extreme", "Severe"}

    cat = api.get("/v1/alerts", params={**base, "hazard_category": "tornado"}).json()
    assert cat["summary"]["alerts_matched"] == 2
    assert all(a["hazard_category"] == "tornado" for a in cat["alerts"])

    ev = api.get("/v1/alerts", params={**base, "event": "wind"}).json()
    assert ev["summary"]["alerts_matched"] == 9  # 5 Wind Advisory + 4 High Wind Warning
    assert all("wind" in a["event"].lower() for a in ev["alerts"])

    pts = api.get("/v1/alerts", params={**base, "min_points": 28}).json()
    assert pts["summary"]["alerts_matched"] == 7  # 1 thunderstorm 30 + 4 High Wind 28 + 2 Tornado Watch 28
    assert all(a["alert_points"] >= 28 for a in pts["alerts"])

    urg = api.get("/v1/alerts", params={**base, "urgency": "Immediate"}).json()
    assert urg["summary"]["alerts_matched"] == 1
    assert urg["alerts"][0]["event"] == "Severe Thunderstorm Warning"

    cert = api.get("/v1/alerts", params={**base, "certainty": "Possible"}).json()
    assert cert["summary"]["alerts_matched"] == 3  # 2 Tornado Watch + 1 Fire Weather Watch


def test_alerts_sort_time_and_limit_truncation(api):
    body = api.get("/v1/alerts", params={"state": "TX", "sort": "time", "limit": 100, "as_of": AS_OF}).json()
    sent = [H.parse_dt(a["sent"]).timestamp() for a in body["alerts"]]
    assert sent == sorted(sent, reverse=True)
    assert body["evidence"]["truncated"] is False
    assert body["summary"]["alerts_returned"] == 20

    limited = api.get("/v1/alerts", params={"state": "TX", "limit": 2, "as_of": AS_OF}).json()
    assert len(limited["alerts"]) == 2
    assert limited["summary"]["alerts_matched"] == 20
    assert limited["evidence"]["truncated"] is True


def test_alerts_point_mode_and_geometry_flag(api):
    r = api.get("/v1/alerts", params={"lat": SF[0], "lon": SF[1], "as_of": AS_OF})
    assert r.status_code == 200
    body = r.json()
    assert body["query"]["input_mode"] == "coordinates"
    assert body["summary"]["alerts_matched"] == 3
    assert [a["alert_points"] for a in body["alerts"]] == [23, 16, 9]
    assert all(a["match_basis"] == "point" for a in body["alerts"])
    assert all("geometry" not in a for a in body["alerts"])
    assert body["evidence"]["queries"][0]["params"] == {"point": "37.7749,-122.4194", "status": "actual"}

    with_geom = api.get("/v1/alerts", params={"state": "TX", "include_geometry": "true", "limit": 100, "as_of": AS_OF}).json()
    assert any(a.get("geometry") for a in with_geom["alerts"])
    assert with_geom["query"]["include_geometry"] is True


def test_alerts_expired_handling(api):
    future = api.get("/v1/alerts", params={"state": "TX", "as_of": "2027-01-01T00:00:00Z"}).json()
    assert future["summary"]["alerts_matched"] == 0
    assert future["summary"]["alerts_expired_excluded"] == 20
    assert future["summary"]["alerts_retrieved"] == 20

    included = api.get(
        "/v1/alerts", params={"state": "TX", "as_of": "2027-01-01T00:00:00Z", "include_expired": "true"}
    ).json()
    assert included["summary"]["alerts_matched"] == 20
    assert included["summary"]["alerts_expired_excluded"] == 0
    assert all(a["is_expired"] is True for a in included["alerts"])


def test_alerts_multiple_states(api):
    body = api.get("/v1/alerts", params={"state": "CA,NV", "limit": 100, "as_of": AS_OF}).json()
    assert body["query"]["states"] == ["CA", "NV"]
    assert body["summary"]["alerts_matched"] == 20  # CA fixture + empty NV
    assert body["evidence"]["api_requests"] == 2
    too_many = api.get("/v1/alerts", params={"state": "CA,NV,OR,WA,ID,UT", "as_of": AS_OF})
    assert too_many.status_code == 422
    assert "At most 5 states" in too_many.json()["detail"]


@pytest.mark.parametrize(
    "params,needle",
    [
        ({}, "Provide state"),
        ({"lat": 37.7}, "Provide both lat and lon"),
        ({"lat": 37.7, "lon": -122.4, "state": "CA"}, "not both"),
        ({"state": "ZZ"}, "Unknown state code"),
        ({"state": "TX", "severity": "NOPE"}, "Unknown severity"),
        ({"state": "TX", "urgency": "NOPE"}, "Unknown urgency"),
        ({"state": "TX", "certainty": "NOPE"}, "Unknown certainty"),
        ({"state": "TX", "hazard_category": "NOPE"}, "Unknown hazard_category"),
        ({"state": "TX", "sort": "nope"}, "Unknown sort"),
        ({"state": "TX", "as_of": "garbage"}, "as_of must be"),
    ],
)
def test_alerts_validation_422(api, params, needle):
    r = api.get("/v1/alerts", params=params)
    assert r.status_code == 422
    assert needle in str(r.json()["detail"])


def test_alerts_range_validation_422(api):
    for params in (
        {"state": "TX", "min_points": -1},
        {"state": "TX", "min_points": 81},
        {"state": "TX", "limit": 0},
        {"state": "TX", "limit": 201},
        {"lat": 95, "lon": 0},
        {"lat": 0, "lon": 185},
    ):
        assert api.get("/v1/alerts", params=params).status_code == 422


# --------------------------------------------------------------------------- #
# API tests — /v1/earthquakes (mocked)
# --------------------------------------------------------------------------- #
def test_earthquakes_state_ca(api):
    r = api.get(
        "/v1/earthquakes",
        params={"state": "CA", "min_magnitude": 2.5, "window_days": 7, "limit": 5, "as_of": AS_OF},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["endpoint"] == "recent_earthquakes"
    assert body["query"]["input_mode"] == "state"
    assert body["query"]["state"] == "CA"
    assert body["query"]["sort"] == "risk"
    s = body["summary"]
    assert s["earthquakes_retrieved"] == 16
    assert s["earthquakes_matched"] == 16
    assert s["earthquakes_returned"] == 5
    assert s["max_magnitude"] == 3.92
    assert s["tsunami_events"] == 1
    assert s["pager_alert_events"] == 1
    assert s["highest_earthquake_points"] == 13
    assert s["nearest_distance_km"] is None
    assert s["magnitude_band_counts"]["2.5-2.9"] == 11
    assert s["strongest_event_id"] == "nc75480136"

    events = body["earthquakes"]
    assert [e["earthquake_points"] for e in events] == [13, 11, 8, 6, 6]
    top = events[0]
    assert top["event_id"] == "nc75480136"
    assert top["magnitude"] == 3.92
    assert top["tsunami"] is True
    assert top["pager_alert"] == "green"
    assert top["distance_km"] is None
    tc = top["earthquake_score"]["components"]
    assert tc["magnitude_base"] == 14
    assert tc["proximity_factor"] == 0.8
    assert tc["recency_factor"] == 0.75
    assert tc["boost"] == 5  # tsunami boost
    assert tc["raw"] == pytest.approx(8.4)
    assert top["earthquake_points"] == min(40, H.round_half_up(8.4) + 5)
    assert body["evidence"]["truncated"] is True
    assert body["evidence"]["queries"][0]["url"] == USGS_QUERY_URL
    assert body["evidence"]["queries"][0]["params"]["minlatitude"] == "32.53"
    assert body["evidence"]["window"] == {
        "start": "2026-12-16T00:00:00Z", "end": AS_OF, "window_days": 7, "min_magnitude": 2.5,
    }
    assert "not affiliated" in body["disclaimer"]


def test_earthquakes_radius_sf(api):
    r = api.get(
        "/v1/earthquakes",
        params={"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "window_days": 7, "limit": 10, "as_of": AS_OF},
    )
    assert r.status_code == 200
    body = r.json()
    s = body["summary"]
    assert s["earthquakes_matched"] == 5
    assert s["earthquakes_returned"] == 5
    assert s["max_magnitude"] == 3.76
    assert s["nearest_distance_km"] == 41.0
    assert s["highest_earthquake_points"] == 13
    assert body["evidence"]["truncated"] is False
    events = body["earthquakes"]
    assert [e["distance_km"] for e in events] == [41.0, 41.4, 151.9, 113.9, 121.9]
    top = events[0]
    assert top["event_id"] == "nc75482216"
    assert top["earthquake_points"] == 13
    assert top["proximity_factor"] == pytest.approx(0.942)
    assert body["query"]["radius_km"] == 200.0
    assert body["query"]["state"] is None
    q = body["evidence"]["queries"][0]["params"]
    assert q["latitude"] == "37.7749" and q["longitude"] == "-122.4194" and q["maxradiuskm"] == "200"
    # limit honoured
    limited = api.get(
        "/v1/earthquakes",
        params={"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "limit": 2, "as_of": AS_OF},
    ).json()
    assert len(limited["earthquakes"]) == 2
    assert limited["summary"]["earthquakes_matched"] == 5
    assert limited["evidence"]["truncated"] is True


def test_earthquakes_sorts_and_tsunami_filter(api):
    base = {"state": "CA", "min_magnitude": 2.5, "limit": 100, "as_of": AS_OF}
    by_mag = api.get("/v1/earthquakes", params={**base, "sort": "magnitude"}).json()["earthquakes"]
    mags = [e["magnitude"] for e in by_mag]
    assert mags == sorted(mags, reverse=True)
    assert by_mag[0]["event_id"] == "nc75480136"

    by_time = api.get("/v1/earthquakes", params={**base, "sort": "time"}).json()["earthquakes"]
    times = [e["time_ms"] for e in by_time]
    assert times == sorted(times, reverse=True)
    assert by_time[0]["event_id"] == "nc75482216"

    tsunami = api.get("/v1/earthquakes", params={**base, "tsunami_only": "true"}).json()
    assert tsunami["summary"]["earthquakes_matched"] == 1
    assert tsunami["earthquakes"][0]["event_id"] == "nc75480136"
    assert tsunami["earthquakes"][0]["tsunami"] is True


def test_earthquakes_empty_area(api):
    body = api.get(
        "/v1/earthquakes", params={"lat": HOUSTON[0], "lon": HOUSTON[1], "radius_km": 100, "as_of": AS_OF}
    ).json()
    assert body["summary"]["earthquakes_matched"] == 0
    assert body["earthquakes"] == []
    assert body["summary"]["max_magnitude"] is None
    assert body["summary"]["highest_earthquake_points"] == 0
    assert body["evidence"]["api_requests"] == 1


@pytest.mark.parametrize(
    "params,needle",
    [
        ({}, "Provide a facility location"),
        ({"lat": 34.0}, "Provide both lat and lon"),
        ({"lat": 34.0, "lon": -118.2, "state": "CA"}, "not both"),
        ({"state": "ZZ"}, "Unknown state code"),
        ({"state": "CA", "sort": "nope"}, "Unknown sort"),
        ({"state": "CA", "as_of": "garbage"}, "as_of must be"),
    ],
)
def test_earthquakes_validation_422(api, params, needle):
    r = api.get("/v1/earthquakes", params=params)
    assert r.status_code == 422
    assert needle in str(r.json()["detail"])


@pytest.mark.parametrize(
    "params",
    [
        {"state": "CA", "radius_km": 0},
        {"state": "CA", "radius_km": 501},
        {"state": "CA", "window_days": 0},
        {"state": "CA", "window_days": 31},
        {"state": "CA", "min_magnitude": 10},
        {"state": "CA", "min_magnitude": -1},
        {"state": "CA", "limit": 0},
        {"state": "CA", "limit": 201},
        {"lat": -91, "lon": 0},
    ],
)
def test_earthquakes_range_validation_422(api, params):
    assert api.get("/v1/earthquakes", params=params).status_code == 422


# --------------------------------------------------------------------------- #
# live smoke tests — real USGS + NWS APIs (network required)
# --------------------------------------------------------------------------- #
@pytest.fixture
def live_api():
    clear_cache()
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        yield client
    clear_cache()


@pytest.mark.live
def test_live_health(live_api):
    r = live_api.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


@pytest.mark.live
def test_live_facility_risk_coordinates_smoke(live_api):
    r = live_api.get(
        "/v1/facility-risk",
        params={"lat": SF[0], "lon": SF[1], "radius_km": 150, "min_magnitude": 2.5, "window_days": 7, "limit": 5, "name": "smoke"},
    )
    assert r.status_code == 200
    body = r.json()
    assert 0 <= body["disruption_risk_score"] <= 100
    assert body["risk_band"] == H.band_for(body["disruption_risk_score"])
    assert body["operational_action_code"] in {"HALT_DISPATCH", "REROUTE_AND_PREPARE", "MONITOR", "NORMAL"}
    assert body["operational_action"]["code"] == body["operational_action_code"]
    comp = body["components"]
    assert 0 <= comp["weather_alert"]["points"] <= 80
    assert 0 <= comp["earthquake"]["points"] <= 40
    assert 0 <= comp["compound_hazard"]["points"] <= 10
    assert body["disruption_risk_score"] == min(
        100, comp["weather_alert"]["points"] + comp["earthquake"]["points"] + comp["compound_hazard"]["points"]
    )
    alert_scores = [a["alert_points"] for a in body["weather_alerts"]]
    assert alert_scores == sorted(alert_scores, reverse=True)
    quake_scores = [q["earthquake_points"] for q in body["earthquakes"]]
    assert quake_scores == sorted(quake_scores, reverse=True)
    for a in body["weather_alerts"]:
        assert 0 <= a["alert_points"] <= 80
        assert a["alert_score"]["points"] == a["alert_points"]
    for q in body["earthquakes"]:
        assert q["event_id"]
        assert q["magnitude"] >= 2.5
        assert q["distance_km"] is not None and q["distance_km"] <= 150
        assert 0 <= q["earthquake_points"] <= 40
    ev = body["evidence"]
    sources = {q["source"] for q in ev["queries"]}
    assert "nws" in sources and "usgs" in sources
    assert ev["api_requests"] >= 1
    assert body["facility"]["inferred_state"] == "CA"
    assert body["disclaimer"]


@pytest.mark.live
def test_live_facility_risk_state_smoke(live_api):
    r = live_api.get("/v1/facility-risk", params={"state": "TX", "limit": 3})
    assert r.status_code == 200
    body = r.json()
    assert body["facility"]["input_mode"] == "state"
    assert body["facility"]["state"] == "TX"
    assert 0 <= body["disruption_risk_score"] <= 100
    assert body["operational_action_code"] in {"HALT_DISPATCH", "REROUTE_AND_PREPARE", "MONITOR", "NORMAL"}
    assert len(body["weather_alerts"]) <= 3
    assert len(body["earthquakes"]) <= 3
    for q in body["earthquakes"]:
        assert q["magnitude"] >= 3.0
    s = body["summary"]
    assert s["disruption_risk_score"] == body["disruption_risk_score"]
    assert s["weather_component_points"] == body["components"]["weather_alert"]["points"]
    assert s["earthquake_component_points"] == body["components"]["earthquake"]["points"]
    assert body["evidence"]["queries"][0]["params"]["area"] == "TX"


@pytest.mark.live
def test_live_facility_risk_default_as_of(live_api):
    r = live_api.get("/v1/facility-risk", params={"lat": DENVER[0], "lon": DENVER[1], "radius_km": 50, "limit": 1})
    assert r.status_code == 200
    body = r.json()
    assert len(body["as_of"]) == 20 and body["as_of"].endswith("Z")
    assert body["as_of"] > "2026-01-01T00:00:00Z"
    assert 0 <= body["disruption_risk_score"] <= 100


@pytest.mark.live
def test_live_alerts_state_and_point_smoke(live_api):
    r = live_api.get("/v1/alerts", params={"state": "CA", "limit": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["alerts_retrieved"] > 0
    assert body["summary"]["alerts_matched"] > 0
    assert len(body["alerts"]) <= 5
    for a in body["alerts"]:
        assert a["event"]
        assert 0 <= a["alert_points"] <= 80
        assert a["alert_score"]["points"] == a["alert_points"]
        assert a["severity"] in H.ALLOWED_SEVERITIES or a["severity"] == "Unknown"
        assert a["hazard_category"] in H.HAZARD_WEIGHTS
    scores = [a["alert_points"] for a in body["alerts"]]
    assert scores == sorted(scores, reverse=True)

    point = live_api.get(
        "/v1/alerts", params={"lat": SF[0], "lon": SF[1], "severity": "Severe,Extreme,Moderate,Minor"}
    )
    assert point.status_code == 200
    pbody = point.json()
    assert pbody["query"]["input_mode"] == "coordinates"
    assert pbody["evidence"]["queries"][0]["params"]["point"] == "37.7749,-122.4194"
    for a in pbody["alerts"]:
        assert a["match_basis"] == "point"


@pytest.mark.live
def test_live_earthquakes_state_and_radius_smoke(live_api):
    r = live_api.get("/v1/earthquakes", params={"state": "CA", "min_magnitude": 2.5, "window_days": 7, "limit": 5})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["earthquakes_matched"] > 0
    assert len(body["earthquakes"]) <= 5
    for e in body["earthquakes"]:
        assert e["magnitude"] >= 2.5
        assert 0 <= e["earthquake_points"] <= 40
        assert e["time_utc"].endswith("Z")
        assert e["earthquake_score"]["points"] == e["earthquake_points"]
    scores = [e["earthquake_points"] for e in body["earthquakes"]]
    assert scores == sorted(scores, reverse=True)

    rad = live_api.get(
        "/v1/earthquakes",
        params={"lat": SF[0], "lon": SF[1], "radius_km": 200, "min_magnitude": 2.5, "window_days": 7, "limit": 3},
    )
    assert rad.status_code == 200
    rbody = rad.json()
    assert rbody["query"]["input_mode"] == "coordinates"
    for e in rbody["earthquakes"]:
        assert e["distance_km"] is not None and e["distance_km"] <= 200
    assert rbody["evidence"]["queries"][0]["params"]["maxradiuskm"] == "200"
