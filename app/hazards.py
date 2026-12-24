"""Core logic for the US Supply-Chain Disruption & Hazard Alert API.

Two official, keyless U.S. government feeds are normalized and fused into a
facility-level decision layer:

  * NWS / NOAA Active Alerts  (api.weather.gov/alerts/active)  -> alert_points (0-80)
  * USGS Earthquake API       (earthquake.usgs.gov/fdsnws)     -> earthquake_points (0-40)
  * compound hazard bonus                                       -> +0-10

    disruption_risk_score = min(100, weather_alert_points + earthquake_points + compound_hazard_points)

    score 80-100 -> HALT_DISPATCH        (P1, critical)
    score 55-79  -> REROUTE_AND_PREPARE  (P2, high)
    score 25-54  -> MONITOR              (P3, moderate)
    score 0-24   -> NORMAL               (P4, low)

Every number is deterministic and returned with its component breakdown so an AI agent,
supply-chain ERP or n8n bot can audit and branch on it.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

from .sources import NWS_ACTIVE_ALERTS_URL, USGS_QUERY_URL, SourceClient

# --------------------------------------------------------------------------- #
# Scoring model constants (v1.0)
# --------------------------------------------------------------------------- #
SEVERITY_BASE: dict[str, int] = {
    "Extreme": 50,
    "Severe": 40,
    "Moderate": 28,
    "Minor": 16,
    "Unknown": 10,
}

URGENCY_FACTOR: dict[str, float] = {
    "Immediate": 1.0,
    "Expected": 0.9,
    "Future": 0.75,
    "Past": 0.4,
    "Unknown": 0.6,
}

CERTAINTY_FACTOR: dict[str, float] = {
    "Observed": 1.0,
    "Likely": 0.9,
    "Possible": 0.75,
    "Unlikely": 0.5,
    "Unknown": 0.5,
}

# Hazard categories are matched against the NWS event name in this order.
HAZARD_CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("hurricane", ("hurricane", "tropical storm", "tropical depression", "storm surge")),
    ("tornado", ("tornado",)),
    ("coastal_flood", ("coastal flood", "high surf", "beach hazard", "beach hazards", "lakeshore flood")),
    ("rip_current", ("rip current",)),
    ("flood", ("flood", "hydrologic")),
    ("wildfire", ("fire weather", "red flag", "wildfire")),
    (
        "winter_storm",
        ("winter storm", "blizzard", "ice storm", "winter weather", "snow squall", "freezing rain", "heavy snow", "snow advisory"),
    ),
    ("extreme_wind", ("high wind", "extreme wind", "wind advisory", "damaging wind", "wind warning", "gale")),
    ("extreme_heat", ("excessive heat", "heat advisory", "heat warning", "heat watch")),
    ("thunderstorm", ("severe thunderstorm", "thunderstorm")),
    ("dust", ("dust storm", "blowing dust", "dust advisory")),
    ("cold", ("cold weather", "freeze", "frost", "wind chill", "low temperature")),
    ("marine", ("small craft", "marine")),
    ("other", ()),
]

# Supply-chain disruption relevance weight per hazard category (0-1).
HAZARD_WEIGHTS: dict[str, float] = {
    "hurricane": 1.0,
    "tornado": 1.0,
    "flood": 0.95,
    "wildfire": 0.9,
    "winter_storm": 0.85,
    "extreme_wind": 0.85,
    "extreme_heat": 0.75,
    "thunderstorm": 0.75,
    "coastal_flood": 0.7,
    "dust": 0.65,
    "cold": 0.55,
    "marine": 0.5,
    "rip_current": 0.3,
    "other": 0.5,
}

MAX_WEATHER_POINTS = 80
MAX_EARTHQUAKE_POINTS = 40
MAX_COMPOUND_POINTS = 10
# Escalation floor: an active Extreme-severity + Immediate-urgency NWS warning (e.g. Tornado
# Warning, Hurricane Warning, Flash Flood Emergency) is by itself a HALT_DISPATCH signal, so its
# alert_points are floored to the top band (>= 80). Ordinary alerts keep the base 0-50 scale.
EXTREME_IMMEDIATE_MIN_POINTS = 80

PAGER_ALERT_BOOST: dict[str, int] = {"green": 0, "yellow": 2, "orange": 4, "red": 5}
TSUNAMI_BOOST = 5
STATE_PROXIMITY_FACTOR = 0.8  # state-wide quake screening (no distance decay)

# Compound bonus thresholds
CONCURRENT_MIN_WEATHER = 20
CONCURRENT_MIN_QUAKE = 10
MULTI_CATEGORY_MIN_ALERT_POINTS = 8
HIGH_SEVERITY_ALERTS = ("Extreme", "Severe")

# Recency factor for USGS earthquakes (hours since event)
EARTHQUAKE_RECENCY_BANDS: list[tuple[float, float]] = [
    (24.0, 1.0),
    (72.0, 0.9),
    (168.0, 0.75),
    (336.0, 0.6),
    (720.0, 0.45),
]
EARTHQUAKE_RECENCY_FLOOR = 0.3

ALLOWED_SEVERITIES = tuple(SEVERITY_BASE)
ALLOWED_URGENCIES = tuple(URGENCY_FACTOR)
ALLOWED_CERTAINTIES = tuple(CERTAINTY_FACTOR)
ALLOWED_CATEGORIES = tuple(HAZARD_WEIGHTS)

ALERT_SORTS = ("risk", "time")
EARTHQUAKE_SORTS = ("risk", "time", "magnitude")
MAX_CANDIDATE_STATES = 10

DISCLAIMER = (
    "Informational risk signals built from official public USGS earthquake data (earthquake.usgs.gov) and "
    "NWS/NOAA active weather alerts (api.weather.gov). Not safety, legal or financial advice; always follow "
    "local emergency-management instructions and NWS warning text. Data may lag or change without notice. "
    "Independent tool, not affiliated with USGS, NOAA or the National Weather Service."
)

# --------------------------------------------------------------------------- #
# US state / territory approximate bounding boxes (min_lat, max_lat, min_lon, max_lon)
# Used for state-mode USGS queries, candidate-state selection and point->state inference.
# Approximate: coastline islands and minor border bends are not modelled.
# --------------------------------------------------------------------------- #
STATE_INFO: dict[str, dict[str, Any]] = {
    "AL": {"name": "Alabama", "bbox": (30.22, 35.01, -88.47, -84.89)},
    "AK": {"name": "Alaska", "bbox": (51.20, 71.40, -179.90, -129.90)},
    "AZ": {"name": "Arizona", "bbox": (31.33, 37.00, -114.82, -109.04)},
    "AR": {"name": "Arkansas", "bbox": (33.00, 36.50, -94.62, -89.64)},
    "CA": {"name": "California", "bbox": (32.53, 42.01, -124.48, -114.13)},
    "CO": {"name": "Colorado", "bbox": (36.99, 41.00, -109.06, -102.04)},
    "CT": {"name": "Connecticut", "bbox": (40.98, 42.05, -73.73, -71.79)},
    "DE": {"name": "Delaware", "bbox": (38.45, 39.84, -75.79, -75.05)},
    "DC": {"name": "District of Columbia", "bbox": (38.79, 38.995, -77.12, -76.91)},
    "FL": {"name": "Florida", "bbox": (24.40, 31.00, -87.63, -80.03)},
    "GA": {"name": "Georgia", "bbox": (30.36, 35.00, -85.61, -80.84)},
    "HI": {"name": "Hawaii", "bbox": (18.90, 22.24, -160.30, -154.80)},
    "ID": {"name": "Idaho", "bbox": (41.99, 49.00, -117.24, -111.04)},
    "IL": {"name": "Illinois", "bbox": (36.97, 42.51, -91.51, -87.02)},
    "IN": {"name": "Indiana", "bbox": (37.77, 41.76, -88.10, -84.78)},
    "IA": {"name": "Iowa", "bbox": (40.38, 43.50, -96.64, -90.14)},
    "KS": {"name": "Kansas", "bbox": (36.99, 40.00, -102.05, -94.59)},
    "KY": {"name": "Kentucky", "bbox": (36.50, 39.15, -89.57, -81.96)},
    "LA": {"name": "Louisiana", "bbox": (28.93, 33.02, -94.04, -88.82)},
    "ME": {"name": "Maine", "bbox": (43.06, 47.46, -71.08, -66.95)},
    "MD": {"name": "Maryland", "bbox": (37.91, 39.72, -79.49, -75.05)},
    "MA": {"name": "Massachusetts", "bbox": (41.24, 42.89, -73.51, -69.93)},
    "MI": {"name": "Michigan", "bbox": (41.70, 48.31, -90.42, -82.41)},
    "MN": {"name": "Minnesota", "bbox": (43.50, 49.38, -97.24, -89.49)},
    "MS": {"name": "Mississippi", "bbox": (30.17, 35.00, -91.65, -88.10)},
    "MO": {"name": "Missouri", "bbox": (35.99, 40.61, -95.77, -89.10)},
    "MT": {"name": "Montana", "bbox": (44.36, 49.00, -116.05, -104.04)},
    "NE": {"name": "Nebraska", "bbox": (40.00, 43.00, -104.05, -95.31)},
    "NV": {"name": "Nevada", "bbox": (35.00, 42.00, -120.01, -114.04)},
    "NH": {"name": "New Hampshire", "bbox": (42.70, 45.30, -72.56, -70.61)},
    "NJ": {"name": "New Jersey", "bbox": (38.93, 41.36, -75.56, -73.89)},
    "NM": {"name": "New Mexico", "bbox": (31.33, 37.00, -109.05, -103.00)},
    "NY": {"name": "New York", "bbox": (40.50, 45.01, -79.76, -71.86)},
    "NC": {"name": "North Carolina", "bbox": (33.84, 36.59, -84.32, -75.46)},
    "ND": {"name": "North Dakota", "bbox": (45.94, 49.00, -104.05, -96.55)},
    "OH": {"name": "Ohio", "bbox": (38.40, 42.33, -84.82, -80.52)},
    "OK": {"name": "Oklahoma", "bbox": (33.62, 37.00, -103.00, -94.43)},
    "OR": {"name": "Oregon", "bbox": (41.99, 46.29, -124.57, -116.46)},
    "PA": {"name": "Pennsylvania", "bbox": (39.72, 42.27, -80.52, -74.69)},
    "RI": {"name": "Rhode Island", "bbox": (41.15, 42.02, -71.86, -71.12)},
    "SC": {"name": "South Carolina", "bbox": (32.03, 35.22, -83.35, -78.54)},
    "SD": {"name": "South Dakota", "bbox": (42.48, 45.95, -104.06, -96.44)},
    "TN": {"name": "Tennessee", "bbox": (34.98, 36.68, -90.31, -81.65)},
    "TX": {"name": "Texas", "bbox": (25.84, 36.50, -106.65, -93.51)},
    "UT": {"name": "Utah", "bbox": (36.99, 42.00, -114.05, -109.04)},
    "VT": {"name": "Vermont", "bbox": (42.73, 45.02, -73.44, -71.50)},
    "VA": {"name": "Virginia", "bbox": (36.54, 39.47, -83.68, -75.24)},
    "WA": {"name": "Washington", "bbox": (45.54, 49.00, -124.85, -116.92)},
    "WV": {"name": "West Virginia", "bbox": (37.20, 40.64, -82.64, -77.72)},
    "WI": {"name": "Wisconsin", "bbox": (42.49, 47.08, -92.89, -86.25)},
    "WY": {"name": "Wyoming", "bbox": (40.99, 45.00, -111.06, -104.05)},
    "PR": {"name": "Puerto Rico", "bbox": (17.92, 18.52, -67.28, -65.59)},
}

# SAME geocode state FIPS prefix -> USPS code
FIPS_TO_STATE: dict[str, str] = {
    "01": "AL", "02": "AK", "04": "AZ", "05": "AR", "06": "CA", "08": "CO", "09": "CT",
    "10": "DE", "11": "DC", "12": "FL", "13": "GA", "15": "HI", "16": "ID", "17": "IL",
    "18": "IN", "19": "IA", "20": "KS", "21": "KY", "22": "LA", "23": "ME", "24": "MD",
    "25": "MA", "26": "MI", "27": "MN", "28": "MS", "29": "MO", "30": "MT", "31": "NE",
    "32": "NV", "33": "NH", "34": "NJ", "35": "NM", "36": "NY", "37": "NC", "38": "ND",
    "39": "OH", "40": "OK", "41": "OR", "42": "PA", "44": "RI", "45": "SC", "46": "SD",
    "47": "TN", "48": "TX", "49": "UT", "50": "VT", "51": "VA", "53": "WA", "54": "WV",
    "55": "WI", "56": "WY", "72": "PR",
}


class InputError(ValueError):
    """Invalid user input (HTTP 422)."""


# --------------------------------------------------------------------------- #
# Scoring model description (served at `/`)
# --------------------------------------------------------------------------- #
def _magnitude_base_table() -> dict[str, int]:
    return {
        "<2.5": 0,
        "2.5-2.9": 6,
        "3.0-3.4": 10,
        "3.5-3.9": 14,
        "4.0-4.4": 20,
        "4.5-4.9": 26,
        "5.0-5.4": 32,
        "5.5-5.9": 36,
        "6.0+": 40,
    }


SCORING_MODEL: dict[str, Any] = {
    "version": "1.0",
    "disruption_risk_score": {
        "range": "0-100",
        "formula": "min(100, weather_alert_points + earthquake_points + compound_hazard_points)",
        "weather_alert_points": {"max": MAX_WEATHER_POINTS, "basis": "max alert_points over active NWS alerts affecting the facility (Extreme+Immediate floored at 80)"},
        "earthquake_points": {"max": MAX_EARTHQUAKE_POINTS, "basis": "max event_points over USGS earthquakes in radius/state inside window_days"},
        "compound_hazard_points": {
            "max": MAX_COMPOUND_POINTS,
            "basis": (
                "+5 weather>=20 & earthquake>=10; +5 two or more weather hazard categories (each >=8 pts); "
                "+5 two or more Extreme/Severe alerts; capped at 10"
            ),
        },
    },
    "alert_points": {
        "formula": "min(80, round_half_up(severity_base * urgency_factor * certainty_factor * hazard_weight * proximity_factor)); Extreme + Immediate alerts are floored at 80",
        "escalation": {
            "extreme_immediate_min_points": EXTREME_IMMEDIATE_MIN_POINTS,
            "rule": "An active alert with severity=Extreme AND urgency=Immediate is floored to 80 alert_points, which alone reaches the HALT_DISPATCH band (score >= 80). Ordinary alerts cap at 80 but usually score 0-50; Severe/Expected typical warnings stay below 55 without earthquakes or compound bonuses.",
        },
        "severity_base": SEVERITY_BASE,
        "urgency_factor": URGENCY_FACTOR,
        "certainty_factor": CERTAINTY_FACTOR,
        "hazard_weights": HAZARD_WEIGHTS,
        "proximity_factor": {
            "point_or_state": 1.0,
            "polygon_within_radius": "1 - 0.5 * distance_km / radius_km (range 1.0 at the point to 0.5 at the radius edge)",
        },
    },
    "earthquake_points": {
        "formula": "min(40, round_half_up(magnitude_base * proximity_factor * recency_factor) + boost)",
        "magnitude_base": _magnitude_base_table(),
        "recency_factor": {
            "<=24h": 1.0,
            "<=72h": 0.9,
            "<=168h": 0.75,
            "<=336h": 0.6,
            "<=720h": 0.45,
            "older": EARTHQUAKE_RECENCY_FLOOR,
        },
        "proximity_factor": {
            "coordinates": "1.0 inside 10% of radius, decaying linearly to 0.5 at radius_km; events beyond radius are excluded",
            "state": STATE_PROXIMITY_FACTOR,
        },
        "boost": {"tsunami": TSUNAMI_BOOST, "pager_alert": PAGER_ALERT_BOOST, "rule": "max(tsunami, pager) boost added once, capped at 40"},
    },
    "bands_and_actions": {
        "critical": {"min_score": 80, "action": "HALT_DISPATCH", "priority": "P1"},
        "high": {"min_score": 55, "action": "REROUTE_AND_PREPARE", "priority": "P2"},
        "moderate": {"min_score": 25, "action": "MONITOR", "priority": "P3"},
        "low": {"min_score": 0, "action": "NORMAL", "priority": "P4"},
    },
}

ACTION_DEFINITIONS: dict[str, dict[str, Any]] = {
    "critical": {
        "code": "HALT_DISPATCH",
        "priority": "P1",
        "label": "Halt dispatch",
        "summary": "Severe active hazard is affecting this facility — pause outbound/inbound dispatch and activate the contingency plan.",
        "steps": [
            "Pause inbound and outbound dispatch at the affected facility until the warning window passes or authorities lift it.",
            "Notify carriers and 3PL partners of a force-majeure / delay exception and reroute to the designated alternate site.",
            "Move critical inventory and on-site staff to shelter; verify generator fuel and data-center failover to a secondary region.",
            "Re-score every 30-60 minutes with /v1/facility-risk and resume operations when the action drops to MONITOR or lower.",
        ],
        "review_within_hours": 1,
    },
    "high": {
        "code": "REROUTE_AND_PREPARE",
        "priority": "P2",
        "label": "Reroute and prepare",
        "summary": "A significant hazard is active near this facility — stage alternate routes/suppliers and prepare for interruption.",
        "steps": [
            "Pre-stage alternate routes, carriers and backup suppliers; put them on standby for rerouting.",
            "Confirm generator fuel, refrigeration backup and staffing coverage for the next 24-48 hours.",
            "Alert customers to possible delays and add ETA buffers to open orders.",
            "Re-score every 2-4 hours with /v1/facility-risk.",
        ],
        "review_within_hours": 4,
    },
    "moderate": {
        "code": "MONITOR",
        "priority": "P3",
        "label": "Monitor",
        "summary": "Elevated hazard signal near this facility — keep operating with an active watch and re-score on schedule.",
        "steps": [
            "Keep normal operations with an elevated watch; confirm emergency contacts and backup power.",
            "Track the active warnings and re-score every 6-12 hours with /v1/facility-risk.",
            "Pre-identify an alternate site or carrier in case conditions escalate.",
        ],
        "review_within_hours": 12,
    },
    "low": {
        "code": "NORMAL",
        "priority": "P4",
        "label": "Normal operations",
        "summary": "No hazard signal above threshold — operate normally and keep monitoring on a schedule.",
        "steps": [
            "No disruption signal above threshold — operate normally.",
            "Re-score daily (or on a schedule, e.g. an n8n cron) with /v1/facility-risk.",
        ],
        "review_within_hours": 24,
    },
}


# --------------------------------------------------------------------------- #
# Generic helpers
# --------------------------------------------------------------------------- #
def round_half_up(value: float) -> int:
    """Deterministic half-up rounding (avoids Python's banker's rounding)."""
    return int(math.floor(value + 0.5))


def clean_text(value: Any, limit: int | None = None) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split())
    if limit is not None and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_as_of(value: str | None) -> datetime:
    """Parse the ``as_of`` query parameter (YYYY-MM-DD or ISO 8601 datetime) into a UTC datetime."""
    if value is None or str(value).strip() == "":
        return datetime.now(timezone.utc)
    raw = str(value).strip()
    try:
        if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
            dt = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise InputError(
            "as_of must be an ISO 8601 date (YYYY-MM-DD) or datetime (e.g. 2026-12-23T00:00:00Z)."
        ) from exc
    return dt.astimezone(timezone.utc)


def parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_tokens(values: list[str] | None, allowed: Any, label: str) -> list[str]:
    canonical = [str(a) for a in allowed]
    lookup = {c.lower(): c for c in canonical}
    out: list[str] = []
    for raw in values or []:
        tok = str(raw).strip()
        if not tok:
            continue
        match = lookup.get(tok.lower())
        if match is None:
            raise InputError(f"Unknown {label} value '{tok}'. Allowed: {', '.join(canonical)}.")
        if match not in out:
            out.append(match)
    return out


def normalize_state(value: str) -> str:
    st = str(value).strip().upper()
    if st not in STATE_INFO:
        raise InputError(
            f"Unknown state code '{value}'. Use a 2-letter US state/territory code (e.g. TX, CA, FL, DC, PR)."
        )
    return st


def parse_state_list(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for raw in values or []:
        for part in str(raw).replace("\n", ",").split(","):
            tok = part.strip()
            if not tok:
                continue
            st = normalize_state(tok)
            if st not in out:
                out.append(st)
    return out


def band_for(score: int) -> str:
    if score >= 80:
        return "critical"
    if score >= 55:
        return "high"
    if score >= 25:
        return "moderate"
    return "low"


def build_operational_action(score: int) -> dict[str, Any]:
    band = band_for(score)
    definition = ACTION_DEFINITIONS[band]
    return {
        "code": definition["code"],
        "priority": definition["priority"],
        "risk_band": band,
        "label": definition["label"],
        "summary": definition["summary"],
        "steps": list(definition["steps"]),
        "review_within_hours": definition["review_within_hours"],
    }


# --------------------------------------------------------------------------- #
# Geo helpers
# --------------------------------------------------------------------------- #
EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bbox_distance_km(lat: float, lon: float, bbox: tuple[float, float, float, float]) -> float:
    min_lat, max_lat, min_lon, max_lon = bbox
    clat = min(max(lat, min_lat), max_lat)
    clon = min(max(lon, min_lon), max_lon)
    return haversine_km(lat, lon, clat, clon)


def _point_in_ring(lat: float, lon: float, ring: list[Any]) -> bool:
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = float(ring[i][0]), float(ring[i][1])
        xj, yj = float(ring[j][0]), float(ring[j][1])
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def _point_segment_distance_km(lat: float, lon: float, a: list[Any], b: list[Any]) -> float:
    kx = 111.320 * math.cos(math.radians(lat))
    ky = 110.574
    ax = (float(a[0]) - lon) * kx
    ay = (float(a[1]) - lat) * ky
    bx = (float(b[0]) - lon) * kx
    by = (float(b[1]) - lat) * ky
    dx = bx - ax
    dy = by - ay
    denom = dx * dx + dy * dy
    if denom == 0:
        return math.hypot(ax, ay)
    t = -(ax * dx + ay * dy) / denom
    t = max(0.0, min(1.0, t))
    return math.hypot(ax + t * dx, ay + t * dy)


def point_to_polygon_distance_km(lat: float, lon: float, rings: list[Any]) -> float | None:
    if not rings or not rings[0]:
        return None
    if _point_in_ring(lat, lon, rings[0]):
        if not any(_point_in_ring(lat, lon, hole) for hole in rings[1:]):
            return 0.0
    best: float | None = None
    for ring in rings:
        n = len(ring)
        if n == 0:
            continue
        for i in range(n):
            d = _point_segment_distance_km(lat, lon, ring[i], ring[(i + 1) % n])
            if best is None or d < best:
                best = d
    return best


def point_to_geometry_distance_km(lat: float, lon: float, geometry: dict[str, Any] | None) -> float | None:
    """Minimum distance in km from (lat, lon) to a GeoJSON Polygon/MultiPolygon (0.0 if inside)."""
    if not geometry:
        return None
    gtype = geometry.get("type")
    coords = geometry.get("coordinates") or []
    if gtype == "Polygon":
        return point_to_polygon_distance_km(lat, lon, coords)
    if gtype == "MultiPolygon":
        best: float | None = None
        for poly in coords:
            d = point_to_polygon_distance_km(lat, lon, poly)
            if d is not None and (best is None or d < best):
                best = d
        return best
    return None


def infer_state(lat: float, lon: float) -> str | None:
    """Approximate point->state using the state bounding-box table (None if offshore)."""
    hits = [
        st
        for st, info in STATE_INFO.items()
        if info["bbox"][0] <= lat <= info["bbox"][1] and info["bbox"][2] <= lon <= info["bbox"][3]
    ]
    if not hits:
        return None
    if len(hits) == 1:
        return hits[0]

    def _center_distance(st: str) -> float:
        min_lat, max_lat, min_lon, max_lon = STATE_INFO[st]["bbox"]
        return haversine_km(lat, lon, (min_lat + max_lat) / 2, (min_lon + max_lon) / 2)

    return min(hits, key=_center_distance)


def alert_proximity_factor(distance_km: float | None, radius_km: float) -> float:
    if distance_km is None or distance_km <= 0:
        return 1.0
    if radius_km <= 0:
        return 1.0
    ratio = min(distance_km, radius_km) / radius_km
    return round(max(0.5, 1.0 - 0.5 * ratio), 3)


def quake_proximity_factor(distance_km: float, radius_km: float) -> float:
    if distance_km <= 0.1 * radius_km:
        return 1.0
    span = 0.9 * radius_km
    if span <= 0:
        return 0.5
    factor = 1.0 - 0.5 * (distance_km - 0.1 * radius_km) / span
    return round(max(0.5, min(1.0, factor)), 3)


# --------------------------------------------------------------------------- #
# NWS alert normalization & scoring
# --------------------------------------------------------------------------- #
def classify_hazard(event: str | None) -> str:
    text = (event or "").lower()
    for category, needles in HAZARD_CATEGORY_RULES:
        if any(needle in text for needle in needles):
            return category
    return "other"


def _state_codes_from_props(props: dict[str, Any]) -> list[str]:
    codes: list[str] = []

    def _add(code: str) -> None:
        if code and code in STATE_INFO and code not in codes:
            codes.append(code)

    geocode = props.get("geocode") or {}
    for ugc in geocode.get("UGC") or []:
        text = str(ugc).strip().upper()
        if len(text) >= 2 and text[:2].isalpha():
            _add(text[:2])
    for same in geocode.get("SAME") or []:
        # SAME geocode is 6 digits: 0 + 2-digit state FIPS + 3-digit county FIPS (e.g. 048291 -> TX)
        text = str(same).strip()
        if len(text) >= 3:
            fips = text[1:3] if len(text) >= 6 else text[:2]
            if fips in FIPS_TO_STATE:
                _add(FIPS_TO_STATE[fips])
    for zone in props.get("affectedZones") or []:
        tail = str(zone).rstrip("/").split("/")[-1].upper()
        if len(tail) >= 2 and tail[:2].isalpha():
            _add(tail[:2])
    return codes


def normalize_alert(feature: dict[str, Any], *, include_geometry: bool = False) -> dict[str, Any] | None:
    if not isinstance(feature, dict):
        return None
    props = feature.get("properties") or {}
    event = clean_text(props.get("event"))
    alert_id = props.get("id") or feature.get("id")
    if not alert_id and not event:
        return None
    geometry = feature.get("geometry") if isinstance(feature.get("geometry"), dict) else None
    parameters = props.get("parameters") or {}
    rec: dict[str, Any] = {
        "alert_id": alert_id,
        "event": event,
        "hazard_category": classify_hazard(event),
        "severity": props.get("severity") or "Unknown",
        "urgency": props.get("urgency") or "Unknown",
        "certainty": props.get("certainty") or "Unknown",
        "status": props.get("status"),
        "message_type": props.get("messageType"),
        "category": props.get("category"),
        "area_desc": clean_text(props.get("areaDesc")),
        "state_codes": _state_codes_from_props(props),
        "sent": props.get("sent"),
        "effective": props.get("effective"),
        "onset": props.get("onset"),
        "expires": props.get("expires"),
        "ends": props.get("ends"),
        "headline": clean_text(props.get("headline"), 300),
        "instruction": clean_text(props.get("instruction"), 600) or None,
        "response": props.get("response"),
        "sender_name": props.get("senderName"),
        "web": props.get("web"),
        "api_url": props.get("@id"),
        "vtec": list(parameters.get("VTEC") or []),
        "geometry_type": geometry.get("type") if geometry else None,
    }
    if include_geometry:
        rec["geometry"] = geometry
    return rec


def score_alert(rec: dict[str, Any], proximity_factor: float = 1.0) -> dict[str, Any]:
    severity_base = SEVERITY_BASE.get(rec.get("severity") or "Unknown", SEVERITY_BASE["Unknown"])
    urgency_factor = URGENCY_FACTOR.get(rec.get("urgency") or "Unknown", URGENCY_FACTOR["Unknown"])
    certainty_factor = CERTAINTY_FACTOR.get(rec.get("certainty") or "Unknown", CERTAINTY_FACTOR["Unknown"])
    category = rec.get("hazard_category") or "other"
    hazard_weight = HAZARD_WEIGHTS.get(category, HAZARD_WEIGHTS["other"])
    raw = severity_base * urgency_factor * certainty_factor * hazard_weight * proximity_factor
    base_points = round_half_up(raw)
    extreme_immediate = (
        clean_text(rec.get("severity")) == "Extreme" and clean_text(rec.get("urgency")) == "Immediate"
    )
    escalated_points = base_points
    if extreme_immediate:
        escalated_points = max(base_points, EXTREME_IMMEDIATE_MIN_POINTS)
    points = min(MAX_WEATHER_POINTS, escalated_points)
    return {
        "points": points,
        "components": {
            "severity_base": severity_base,
            "urgency_factor": urgency_factor,
            "certainty_factor": certainty_factor,
            "hazard_weight": hazard_weight,
            "proximity_factor": proximity_factor,
            "raw": round(raw, 3),
            "base_points": base_points,
            "extreme_immediate_escalation": extreme_immediate,
            "escalation_floor": EXTREME_IMMEDIATE_MIN_POINTS if extreme_immediate else None,
            "capped": escalated_points > MAX_WEATHER_POINTS,
        },
        "reason": (
            f"{rec.get('event') or 'NWS alert'} ({rec.get('severity')}/{rec.get('urgency')}/{rec.get('certainty')}, "
            f"category {category}) -> {points} pts"
        ),
    }


def annotate_alert(rec: dict[str, Any], now: datetime, proximity_factor: float = 1.0) -> dict[str, Any]:
    """Attach expiry status and alert_points to a normalized alert (returns a new dict).

    NWS ``expires`` is when the message should be refreshed, not when the hazard ends.
    Use ``ends`` when present and fall back to ``expires`` only when ``ends`` is null.
    """
    out = dict(rec)
    ends_dt = parse_dt(out.get("ends"))
    expires_dt = parse_dt(out.get("expires"))
    expiry_dt = ends_dt if ends_dt is not None else expires_dt
    out["is_expired"] = bool(expiry_dt is not None and expiry_dt <= now)
    out["expiry_field"] = "ends" if ends_dt is not None else ("expires" if expires_dt is not None else None)
    out["effective_end"] = iso_utc(expiry_dt) if expiry_dt is not None else None
    out["proximity_factor"] = proximity_factor
    scored = score_alert(out, proximity_factor)
    out["alert_points"] = scored["points"]
    out["alert_score"] = {"points": scored["points"], "components": scored["components"], "reason": scored["reason"]}
    return out


# --------------------------------------------------------------------------- #
# USGS earthquake normalization & scoring
# --------------------------------------------------------------------------- #
def normalize_quake(feature: dict[str, Any]) -> dict[str, Any] | None:
    if not isinstance(feature, dict):
        return None
    props = feature.get("properties") or {}
    geometry = feature.get("geometry") or {}
    coords = geometry.get("coordinates") or []
    if len(coords) < 2:
        return None
    try:
        lon = float(coords[0])
        lat = float(coords[1])
        depth = float(coords[2]) if len(coords) > 2 and coords[2] is not None else None
    except (TypeError, ValueError):
        return None
    time_ms = props.get("time")
    updated_ms = props.get("updated")
    time_dt = None
    updated_dt = None
    if isinstance(time_ms, (int, float)):
        time_dt = datetime.fromtimestamp(time_ms / 1000.0, tz=timezone.utc)
    if isinstance(updated_ms, (int, float)):
        updated_dt = datetime.fromtimestamp(updated_ms / 1000.0, tz=timezone.utc)
    mag = props.get("mag")
    try:
        mag = float(mag) if mag is not None else None
    except (TypeError, ValueError):
        mag = None
    return {
        "event_id": feature.get("id") or props.get("code"),
        "magnitude": mag,
        "magnitude_type": props.get("magType"),
        "place": clean_text(props.get("place")),
        "title": clean_text(props.get("title")),
        "time_utc": iso_utc(time_dt) if time_dt else None,
        "time_ms": int(time_ms) if isinstance(time_ms, (int, float)) else None,
        "updated_utc": iso_utc(updated_dt) if updated_dt else None,
        "latitude": lat,
        "longitude": lon,
        "depth_km": depth,
        "tsunami": bool(props.get("tsunami")),
        "pager_alert": props.get("alert"),
        "significance": props.get("sig"),
        "felt_reports": props.get("felt"),
        "cdi": props.get("cdi"),
        "mmi": props.get("mmi"),
        "status": props.get("status"),
        "url": props.get("url"),
        "event_type": props.get("type") or "earthquake",
    }


def magnitude_base(magnitude: float | None) -> int:
    if magnitude is None:
        return 0
    if magnitude < 2.5:
        return 0
    if magnitude < 3.0:
        return 6
    if magnitude < 3.5:
        return 10
    if magnitude < 4.0:
        return 14
    if magnitude < 4.5:
        return 20
    if magnitude < 5.0:
        return 26
    if magnitude < 5.5:
        return 32
    if magnitude < 6.0:
        return 36
    return 40


def recency_factor(hours_since: float | None) -> float:
    if hours_since is None:
        return 0.5
    for max_hours, factor in EARTHQUAKE_RECENCY_BANDS:
        if hours_since <= max_hours:
            return factor
    return EARTHQUAKE_RECENCY_FLOOR


def _quake_boost(pager_alert: str | None, tsunami: bool) -> tuple[int, list[str]]:
    reasons: list[str] = []
    pager = PAGER_ALERT_BOOST.get(str(pager_alert).lower(), 0) if pager_alert else 0
    if pager:
        reasons.append(f"USGS PAGER alert {str(pager_alert).lower()} +{pager}")
    tsunami_boost = TSUNAMI_BOOST if tsunami else 0
    if tsunami_boost:
        reasons.append(f"tsunami flag +{tsunami_boost}")
    return max(pager, tsunami_boost), reasons


def score_quake(rec: dict[str, Any], now: datetime, proximity_factor: float) -> dict[str, Any]:
    mag = rec.get("magnitude")
    mag_base = magnitude_base(mag)
    time_ms = rec.get("time_ms")
    hours_since: float | None = None
    if time_ms is not None:
        hours_since = round(max(0.0, (now.timestamp() * 1000.0 - time_ms) / 3_600_000.0), 2)
    rec_factor = recency_factor(hours_since)
    boost, boost_reasons = _quake_boost(rec.get("pager_alert"), bool(rec.get("tsunami")))
    raw = mag_base * proximity_factor * rec_factor
    points = min(MAX_EARTHQUAKE_POINTS, round_half_up(raw) + boost)
    distance = rec.get("distance_km")
    where = f"{distance} km away" if distance is not None else "in area"
    return {
        "points": points,
        "components": {
            "magnitude_base": mag_base,
            "proximity_factor": proximity_factor,
            "recency_factor": rec_factor,
            "raw": round(raw, 3),
            "boost": boost,
            "boost_reasons": boost_reasons,
            "capped": raw + boost > MAX_EARTHQUAKE_POINTS,
        },
        "hours_since_event": hours_since,
        "reason": f"M {mag} earthquake {where} ({hours_since if hours_since is not None else '?'}h ago) -> {points} pts",
    }


def annotate_quake(rec: dict[str, Any], now: datetime, proximity_factor: float) -> dict[str, Any]:
    out = dict(rec)
    scored = score_quake(out, now, proximity_factor)
    out["proximity_factor"] = proximity_factor
    out["hours_since_event"] = scored["hours_since_event"]
    out["earthquake_points"] = scored["points"]
    out["earthquake_score"] = {
        "points": scored["points"],
        "components": scored["components"],
        "reason": scored["reason"],
    }
    return out


# --------------------------------------------------------------------------- #
# Upstream query builders
# --------------------------------------------------------------------------- #
def build_usgs_params(
    *,
    now: datetime,
    window_days: int,
    min_magnitude: float,
    limit: int = 200,
    lat: float | None = None,
    lon: float | None = None,
    radius_km: float | None = None,
    state: str | None = None,
) -> list[tuple[str, str]]:
    start = now - timedelta(days=window_days)
    params: list[tuple[str, str]] = [
        ("format", "geojson"),
        ("starttime", start.strftime("%Y-%m-%dT%H:%M:%S")),
        ("endtime", now.strftime("%Y-%m-%dT%H:%M:%S")),
        ("minmagnitude", f"{min_magnitude:g}"),
        ("orderby", "time"),
        ("limit", str(limit)),
        ("eventtype", "earthquake"),
    ]
    if lat is not None and lon is not None:
        params.extend(
            [
                ("latitude", f"{lat:.4f}"),
                ("longitude", f"{lon:.4f}"),
                ("maxradiuskm", f"{radius_km:g}"),
            ]
        )
    elif state is not None:
        min_lat, max_lat, min_lon, max_lon = STATE_INFO[state]["bbox"]
        params.extend(
            [
                ("minlatitude", f"{min_lat:g}"),
                ("maxlatitude", f"{max_lat:g}"),
                ("minlongitude", f"{min_lon:g}"),
                ("maxlongitude", f"{max_lon:g}"),
            ]
        )
    return params


def _query_record(source: str, url: str, params: list[tuple[str, str]]) -> dict[str, Any]:
    return {"source": source, "url": url, "params": {k: v for k, v in params}}


def _state_label(state: str) -> str:
    return f"{STATE_INFO[state]['name']} ({state})"


# --------------------------------------------------------------------------- #
# /v1/facility-risk
# --------------------------------------------------------------------------- #
def _validate_location(lat: float | None, lon: float | None, state: str | None) -> str:
    """Return 'state' or 'coordinates'; raise InputError when ambiguous or incomplete."""
    has_lat = lat is not None
    has_lon = lon is not None
    if has_lat != has_lon:
        raise InputError("Provide both lat and lon (or neither, with state).")
    has_coords = has_lat and has_lon
    if state is not None and has_coords:
        raise InputError("Provide either state or lat+lon, not both.")
    if state is None and not has_coords:
        raise InputError("Provide a facility location: state (e.g. TX) or both lat and lon.")
    if state is not None:
        normalize_state(state)
        return "state"
    return "coordinates"


def _collect_alerts_state_mode(
    sc: SourceClient, now: datetime, state: str, queries: list[dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    params = [("area", state), ("status", "actual")]
    data = sc.nws_alerts(params)
    queries.append(_query_record("nws", NWS_ACTIVE_ALERTS_URL, params))
    found: dict[str, dict[str, Any]] = {}
    for feature in data.get("features") or []:
        rec = normalize_alert(feature)
        if rec is None:
            continue
        key = rec.get("alert_id") or f"anon:{len(found)}"
        if key in found:
            continue
        rec = annotate_alert(rec, now, proximity_factor=1.0)
        rec["match_basis"] = "state"
        rec["distance_km"] = None
        found[key] = rec
    return found


def _collect_alerts_coordinate_mode(
    sc: SourceClient,
    now: datetime,
    lat: float,
    lon: float,
    radius_km: float,
    queries: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """NWS point query (exact) + polygonal alerts inside radius from candidate-state queries."""
    point_params = [("point", f"{lat:.4f},{lon:.4f}"), ("status", "actual")]
    point_data = sc.nws_alerts(point_params)
    queries.append(_query_record("nws", NWS_ACTIVE_ALERTS_URL, point_params))

    found: dict[str, dict[str, Any]] = {}
    for feature in point_data.get("features") or []:
        rec = normalize_alert(feature)
        if rec is None:
            continue
        key = rec.get("alert_id") or f"anon:{len(found)}"
        if key in found:
            continue
        geometry = feature.get("geometry") if isinstance(feature.get("geometry"), dict) else None
        distance: float | None = None
        if geometry:
            d = point_to_geometry_distance_km(lat, lon, geometry)
            if d is not None:
                distance = round(d, 1)
        rec = annotate_alert(rec, now, proximity_factor=1.0)
        rec["match_basis"] = "point"
        rec["distance_km"] = distance
        found[key] = rec

    candidates = [
        st for st, info in STATE_INFO.items() if bbox_distance_km(lat, lon, info["bbox"]) <= radius_km
    ]
    candidates.sort(key=lambda st: bbox_distance_km(lat, lon, STATE_INFO[st]["bbox"]))
    capped = len(candidates) > MAX_CANDIDATE_STATES
    candidates = candidates[:MAX_CANDIDATE_STATES]

    polygon_considered = 0
    for st in candidates:
        params = [("area", st), ("status", "actual")]
        data = sc.nws_alerts(params)
        queries.append(_query_record("nws", NWS_ACTIVE_ALERTS_URL, params))
        for feature in data.get("features") or []:
            geometry = feature.get("geometry") if isinstance(feature.get("geometry"), dict) else None
            if not geometry:
                continue  # zone-based alert for another point of the state: not spatially attributable
            polygon_considered += 1
            rec = normalize_alert(feature)
            if rec is None:
                continue
            key = rec.get("alert_id") or f"anon:{len(found)}"
            if key in found:
                continue
            d = point_to_geometry_distance_km(lat, lon, geometry)
            if d is None or d > radius_km:
                continue
            factor = alert_proximity_factor(d, radius_km)
            rec = annotate_alert(rec, now, proximity_factor=factor)
            rec["match_basis"] = "polygon_within_radius"
            rec["distance_km"] = round(d, 1)
            found[key] = rec

    meta = {
        "candidate_states": candidates,
        "candidate_states_capped": capped,
        "polygon_alerts_spatially_checked": polygon_considered,
        "point_query_alerts": len(point_data.get("features") or []),
    }
    return found, meta


def facility_risk_core(
    sc: SourceClient,
    now: datetime,
    *,
    name: str | None = None,
    facility_id: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    state: str | None = None,
    radius_km: float = 100.0,
    window_days: int = 7,
    min_magnitude: float = 3.0,
    limit: int = 20,
) -> dict[str, Any]:
    mode = _validate_location(lat, lon, state)
    queries: list[dict[str, Any]] = []
    requests_before = sc.requests
    cache_before = sc.cache_hits

    supplied_state = normalize_state(state) if state is not None else None

    # ---------------- NWS active alerts
    if mode == "state":
        assert supplied_state is not None
        alerts_map = _collect_alerts_state_mode(sc, now, supplied_state, queries)
        nws_meta: dict[str, Any] = {"mode": "state", "state": supplied_state}
        facility = {
            "name": clean_text(name, 120) or None,
            "facility_id": clean_text(facility_id, 120) or None,
            "input_mode": "state",
            "state": supplied_state,
            "state_name": STATE_INFO[supplied_state]["name"],
            "bounding_box": {
                "min_latitude": STATE_INFO[supplied_state]["bbox"][0],
                "max_latitude": STATE_INFO[supplied_state]["bbox"][1],
                "min_longitude": STATE_INFO[supplied_state]["bbox"][2],
                "max_longitude": STATE_INFO[supplied_state]["bbox"][3],
            },
            "latitude": None,
            "longitude": None,
            "radius_km": None,
            "inferred_state": supplied_state,
        }
    else:
        assert lat is not None and lon is not None
        alerts_map, nws_meta = _collect_alerts_coordinate_mode(sc, now, lat, lon, radius_km, queries)
        nws_meta["mode"] = "coordinates"
        inferred = infer_state(lat, lon)
        facility = {
            "name": clean_text(name, 120) or None,
            "facility_id": clean_text(facility_id, 120) or None,
            "input_mode": "coordinates",
            "latitude": lat,
            "longitude": lon,
            "radius_km": radius_km,
            "state": inferred,
            "state_name": STATE_INFO[inferred]["name"] if inferred else None,
            "inferred_state": inferred,
        }

    unique_alerts = list(alerts_map.values())
    expired_alerts = [a for a in unique_alerts if a.get("is_expired")]
    affecting_alerts = [a for a in unique_alerts if not a.get("is_expired")]
    affecting_alerts.sort(
        key=lambda a: (-int(a.get("alert_points") or 0), str(a.get("expires") or "9999"), str(a.get("alert_id") or ""))
    )

    # ---------------- USGS earthquakes
    if mode == "state":
        assert supplied_state is not None
        usgs_params = build_usgs_params(
            now=now,
            window_days=window_days,
            min_magnitude=min_magnitude,
            limit=200,
            state=supplied_state,
        )
    else:
        assert lat is not None and lon is not None
        usgs_params = build_usgs_params(
            now=now,
            window_days=window_days,
            min_magnitude=min_magnitude,
            limit=200,
            lat=lat,
            lon=lon,
            radius_km=radius_km,
        )
    quake_data = sc.usgs_earthquakes(usgs_params)
    queries.append(_query_record("usgs", USGS_QUERY_URL, usgs_params))

    quakes: list[dict[str, Any]] = []
    usgs_features = quake_data.get("features") or []
    for feature in usgs_features:
        rec = normalize_quake(feature)
        if rec is None or rec.get("magnitude") is None:
            continue
        if rec["magnitude"] < min_magnitude:
            continue
        if mode == "coordinates":
            assert lat is not None and lon is not None
            d = haversine_km(lat, lon, rec["latitude"], rec["longitude"])
            if d > radius_km:
                continue
            rec["distance_km"] = round(d, 1)
            factor = quake_proximity_factor(d, radius_km)
        else:
            rec["distance_km"] = None
            factor = STATE_PROXIMITY_FACTOR
        rec = annotate_quake(rec, now, factor)
        quakes.append(rec)

    quakes.sort(
        key=lambda q: (-int(q.get("earthquake_points") or 0), -(q.get("time_ms") or 0), str(q.get("event_id") or ""))
    )

    # ---------------- fuse scores
    weather_points = max((int(a.get("alert_points") or 0) for a in affecting_alerts), default=0)
    earthquake_points = max((int(q.get("earthquake_points") or 0) for q in quakes), default=0)
    categories = sorted(
        {a.get("hazard_category") or "other" for a in affecting_alerts if int(a.get("alert_points") or 0) >= 1}
    )
    high_sev_alerts = [
        a
        for a in affecting_alerts
        if a.get("severity") in HIGH_SEVERITY_ALERTS and int(a.get("alert_points") or 0) >= 16
    ]

    compound_reasons: list[str] = []
    compound_raw = 0
    if weather_points >= CONCURRENT_MIN_WEATHER and earthquake_points >= CONCURRENT_MIN_QUAKE:
        compound_raw += 5
        compound_reasons.append(
            f"concurrent weather ({weather_points} pts) and seismic ({earthquake_points} pts) hazard +5"
        )
    category_substantial = sorted(
        {
            a.get("hazard_category") or "other"
            for a in affecting_alerts
            if int(a.get("alert_points") or 0) >= MULTI_CATEGORY_MIN_ALERT_POINTS
        }
    )
    if len(category_substantial) >= 2:
        compound_raw += 5
        compound_reasons.append(f"multiple hazard categories active ({', '.join(category_substantial)}) +5")
    if len(high_sev_alerts) >= 2:
        compound_raw += 5
        compound_reasons.append(f"{len(high_sev_alerts)} Extreme/Severe alerts active +5")
    compound_points = min(MAX_COMPOUND_POINTS, compound_raw)

    raw_total = weather_points + earthquake_points + compound_points
    score = min(100, raw_total)
    band = band_for(score)
    action = build_operational_action(score)

    reasons: list[str] = []
    if affecting_alerts:
        top_alert = affecting_alerts[0]
        reasons.append(top_alert["alert_score"]["reason"])
        if len(affecting_alerts) > 1:
            extra = sorted(
                {a.get("event") or "alert" for a in affecting_alerts[1:6] if a.get("event") != top_alert.get("event")}
            )
            if extra:
                reasons.append(f"other active alerts: {', '.join(extra)}")
    else:
        reasons.append("no active non-expired NWS alerts affect the facility")
    if quakes:
        top_quake = quakes[0]
        reasons.append(top_quake["earthquake_score"]["reason"])
    else:
        reasons.append("no USGS earthquakes above the magnitude threshold inside the area/window")
    reasons.extend(compound_reasons)
    if raw_total > 100:
        reasons.append(f"raw total {raw_total} capped at 100")

    top_alert = affecting_alerts[0] if affecting_alerts else None
    top_quake = quakes[0] if quakes else None
    max_magnitude = max((q["magnitude"] for q in quakes), default=None)
    distances = [q["distance_km"] for q in quakes if q.get("distance_km") is not None]
    nearest_km = min(distances) if distances else None

    returned_alerts = affecting_alerts[:limit]
    returned_quakes = quakes[:limit]

    weather_component: dict[str, Any] = {
        "points": weather_points,
        "max_points": MAX_WEATHER_POINTS,
        "active_alert_count": len(affecting_alerts),
        "expired_alerts_excluded": len(expired_alerts),
        "hazard_categories": categories,
        "controlling_alert": top_alert,
    }
    earthquake_component: dict[str, Any] = {
        "points": earthquake_points,
        "max_points": MAX_EARTHQUAKE_POINTS,
        "event_count": len(quakes),
        "max_magnitude": max_magnitude,
        "nearest_distance_km": nearest_km,
        "proximity_basis": "distance_decay" if mode == "coordinates" else f"state_bbox_factor_{STATE_PROXIMITY_FACTOR}",
        "controlling_event": top_quake,
    }
    compound_component: dict[str, Any] = {
        "points": compound_points,
        "max_points": MAX_COMPOUND_POINTS,
        "raw_points": compound_raw,
        "reasons": compound_reasons,
    }

    summary = {
        "disruption_risk_score": score,
        "risk_band": band,
        "operational_action_code": action["code"],
        "weather_component_points": weather_points,
        "earthquake_component_points": earthquake_points,
        "compound_hazard_points": compound_points,
        "raw_total": raw_total,
        "capped": raw_total > 100,
        "weather_alerts_affecting": len(affecting_alerts),
        "weather_alerts_returned": len(returned_alerts),
        "weather_alerts_expired_excluded": len(expired_alerts),
        "highest_alert_points": weather_points,
        "weather_hazard_categories": categories,
        "earthquakes_in_area": len(quakes),
        "earthquakes_returned": len(returned_quakes),
        "highest_earthquake_points": earthquake_points,
        "max_magnitude": max_magnitude,
        "nearest_earthquake_km": nearest_km,
        "highest_risk_alert_event": top_alert.get("event") if top_alert else None,
        "strongest_earthquake_place": top_quake.get("place") if top_quake else None,
    }

    evidence = {
        "sources": ["api.weather.gov/alerts/active", "earthquake.usgs.gov/fdsnws/event/1/query"],
        "queries": queries,
        "api_requests": sc.requests - requests_before,
        "cache_hits": sc.cache_hits - cache_before,
        "alerts_unique_retrieved": len(unique_alerts),
        "earthquakes_retrieved": len(usgs_features),
        "earthquake_window": {
            "start": iso_utc(now - timedelta(days=window_days)),
            "end": iso_utc(now),
            "window_days": window_days,
            "min_magnitude": min_magnitude,
        },
        "nws_matching": nws_meta,
        "truncated": len(affecting_alerts) > limit or len(quakes) > limit,
        "upstream_earthquakes_metadata": quake_data.get("metadata") or {},
    }

    return {
        "as_of": iso_utc(now),
        "facility": facility,
        "disruption_risk_score": score,
        "risk_band": band,
        "operational_action_code": action["code"],
        "operational_action": action,
        "components": {
            "weather_alert": weather_component,
            "earthquake": earthquake_component,
            "compound_hazard": compound_component,
            "raw_total": raw_total,
            "capped": raw_total > 100,
        },
        "reasons": reasons,
        "weather_alerts": returned_alerts,
        "earthquakes": returned_quakes,
        "summary": summary,
        "evidence": evidence,
        "disclaimer": DISCLAIMER,
    }


# --------------------------------------------------------------------------- #
# /v1/alerts
# --------------------------------------------------------------------------- #
def _alert_sort_time_key(alert: dict[str, Any]) -> float:
    dt = parse_dt(alert.get("sent")) or parse_dt(alert.get("effective"))
    return dt.timestamp() if dt else 0.0


def alerts_core(
    sc: SourceClient,
    now: datetime,
    *,
    states: list[str] | None = None,
    lat: float | None = None,
    lon: float | None = None,
    severities: list[str] | None = None,
    urgencies: list[str] | None = None,
    certainties: list[str] | None = None,
    categories: list[str] | None = None,
    event: str | None = None,
    min_points: int = 0,
    include_expired: bool = False,
    limit: int = 50,
    sort: str = "risk",
    include_geometry: bool = False,
) -> dict[str, Any]:
    has_lat = lat is not None
    has_lon = lon is not None
    if has_lat != has_lon:
        raise InputError("Provide both lat and lon (or neither, with state).")
    has_coords = has_lat and has_lon
    has_state = bool(states)
    if has_state and has_coords:
        raise InputError("Provide either state or lat+lon, not both.")
    if not has_state and not has_coords:
        raise InputError("Provide state (2-letter code, comma-separated for up to 5 states) or both lat and lon.")
    mode = "state" if has_state else "coordinates"
    state_tokens: list[str] = []
    if has_state:
        state_tokens = parse_state_list(states)
        if len(state_tokens) > 5:
            raise InputError("At most 5 states can be queried per request in /v1/alerts.")

    sev_filter = normalize_tokens(severities, ALLOWED_SEVERITIES, "severity")
    urg_filter = normalize_tokens(urgencies, ALLOWED_URGENCIES, "urgency")
    cert_filter = normalize_tokens(certainties, ALLOWED_CERTAINTIES, "certainty")
    cat_filter = normalize_tokens(categories, ALLOWED_CATEGORIES, "hazard_category")
    sort_token = str(sort or "risk").strip().lower()
    if sort_token not in ALERT_SORTS:
        raise InputError(f"Unknown sort value '{sort}'. Allowed: {', '.join(ALERT_SORTS)}.")
    event_needle = (event or "").strip().lower() or None

    queries: list[dict[str, Any]] = []
    requests_before = sc.requests
    cache_before = sc.cache_hits
    matched: dict[str, dict[str, Any]] = {}

    def _add_feature(feature: dict[str, Any], match_basis: str, distance: float | None) -> None:
        rec = normalize_alert(feature, include_geometry=include_geometry)
        if rec is None:
            return
        key = rec.get("alert_id") or f"anon:{len(matched)}"
        if key in matched:
            return
        rec = annotate_alert(rec, now, proximity_factor=1.0)
        rec["match_basis"] = match_basis
        rec["distance_km"] = distance
        matched[key] = rec

    if mode == "state":
        for st in state_tokens:
            params = [("area", st), ("status", "actual")]
            data = sc.nws_alerts(params)
            queries.append(_query_record("nws", NWS_ACTIVE_ALERTS_URL, params))
            for feature in data.get("features") or []:
                _add_feature(feature, "state", None)
    else:
        assert lat is not None and lon is not None
        params = [("point", f"{lat:.4f},{lon:.4f}"), ("status", "actual")]
        data = sc.nws_alerts(params)
        queries.append(_query_record("nws", NWS_ACTIVE_ALERTS_URL, params))
        for feature in data.get("features") or []:
            geometry = feature.get("geometry") if isinstance(feature.get("geometry"), dict) else None
            distance: float | None = None
            if geometry:
                d = point_to_geometry_distance_km(lat, lon, geometry)
                if d is not None:
                    distance = round(d, 1)
            _add_feature(feature, "point", distance)

    all_alerts = list(matched.values())
    expired_excluded = 0
    filtered: list[dict[str, Any]] = []
    for rec in all_alerts:
        if rec.get("is_expired") and not include_expired:
            expired_excluded += 1
            continue
        if sev_filter and rec.get("severity") not in sev_filter:
            continue
        if urg_filter and rec.get("urgency") not in urg_filter:
            continue
        if cert_filter and rec.get("certainty") not in cert_filter:
            continue
        if cat_filter and rec.get("hazard_category") not in cat_filter:
            continue
        if event_needle and event_needle not in (rec.get("event") or "").lower():
            continue
        if int(rec.get("alert_points") or 0) < min_points:
            continue
        filtered.append(rec)

    if sort_token == "risk":
        filtered.sort(
            key=lambda a: (-int(a.get("alert_points") or 0), str(a.get("expires") or "9999"), str(a.get("alert_id") or ""))
        )
    else:
        filtered.sort(key=lambda a: (-_alert_sort_time_key(a), str(a.get("alert_id") or "")))

    returned = filtered[:limit]

    def _counts(records: list[dict[str, Any]], key: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in records:
            val = str(r.get(key) or "Unknown")
            out[val] = out.get(val, 0) + 1
        return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))

    state_union: list[str] = []
    for r in filtered:
        for st in r.get("state_codes") or []:
            if st not in state_union:
                state_union.append(st)
    state_union.sort()

    summary = {
        "alerts_matched": len(filtered),
        "alerts_returned": len(returned),
        "alerts_retrieved": len(all_alerts),
        "alerts_expired_excluded": expired_excluded,
        "highest_alert_points": max((int(a.get("alert_points") or 0) for a in filtered), default=0),
        "severity_counts": _counts(filtered, "severity"),
        "urgency_counts": _counts(filtered, "urgency"),
        "certainty_counts": _counts(filtered, "certainty"),
        "hazard_category_counts": _counts(filtered, "hazard_category"),
        "state_codes": state_union,
    }

    query = {
        "input_mode": mode,
        "states": state_tokens or None,
        "latitude": lat,
        "longitude": lon,
        "severity": sev_filter or None,
        "urgency": urg_filter or None,
        "certainty": cert_filter or None,
        "hazard_category": cat_filter or None,
        "event": event,
        "min_points": min_points,
        "include_expired": include_expired,
        "sort": sort_token,
        "limit": limit,
        "include_geometry": include_geometry,
    }

    evidence = {
        "sources": ["api.weather.gov/alerts/active"],
        "queries": queries,
        "api_requests": sc.requests - requests_before,
        "cache_hits": sc.cache_hits - cache_before,
        "alerts_retrieved": len(all_alerts),
        "truncated": len(filtered) > limit,
    }

    return {
        "as_of": iso_utc(now),
        "query": query,
        "summary": summary,
        "alerts": returned,
        "evidence": evidence,
        "disclaimer": DISCLAIMER,
    }


# --------------------------------------------------------------------------- #
# /v1/earthquakes
# --------------------------------------------------------------------------- #
def earthquakes_core(
    sc: SourceClient,
    now: datetime,
    *,
    lat: float | None = None,
    lon: float | None = None,
    state: str | None = None,
    radius_km: float = 100.0,
    window_days: int = 7,
    min_magnitude: float = 3.0,
    limit: int = 50,
    sort: str = "risk",
    tsunami_only: bool = False,
) -> dict[str, Any]:
    mode = _validate_location(lat, lon, state)
    state_token = normalize_state(state) if state is not None else None
    sort_token = str(sort or "risk").strip().lower()
    if sort_token not in EARTHQUAKE_SORTS:
        raise InputError(f"Unknown sort value '{sort}'. Allowed: {', '.join(EARTHQUAKE_SORTS)}.")

    queries: list[dict[str, Any]] = []
    requests_before = sc.requests
    cache_before = sc.cache_hits

    if mode == "state":
        assert state_token is not None
        params = build_usgs_params(
            now=now, window_days=window_days, min_magnitude=min_magnitude, limit=200, state=state_token
        )
    else:
        assert lat is not None and lon is not None
        params = build_usgs_params(
            now=now,
            window_days=window_days,
            min_magnitude=min_magnitude,
            limit=200,
            lat=lat,
            lon=lon,
            radius_km=radius_km,
        )
    data = sc.usgs_earthquakes(params)
    queries.append(_query_record("usgs", USGS_QUERY_URL, params))

    events: list[dict[str, Any]] = []
    upstream_features = data.get("features") or []
    for feature in upstream_features:
        rec = normalize_quake(feature)
        if rec is None or rec.get("magnitude") is None:
            continue
        if rec["magnitude"] < min_magnitude:
            continue
        if tsunami_only and not rec.get("tsunami"):
            continue
        if mode == "coordinates":
            assert lat is not None and lon is not None
            d = haversine_km(lat, lon, rec["latitude"], rec["longitude"])
            if d > radius_km:
                continue
            rec["distance_km"] = round(d, 1)
            factor = quake_proximity_factor(d, radius_km)
        else:
            rec["distance_km"] = None
            factor = STATE_PROXIMITY_FACTOR
        rec = annotate_quake(rec, now, factor)
        events.append(rec)

    if sort_token == "risk":
        events.sort(key=lambda q: (-int(q.get("earthquake_points") or 0), -(q.get("time_ms") or 0), str(q.get("event_id") or "")))
    elif sort_token == "time":
        events.sort(key=lambda q: (-(q.get("time_ms") or 0), str(q.get("event_id") or "")))
    else:
        events.sort(key=lambda q: (-(q.get("magnitude") or 0), -(q.get("time_ms") or 0), str(q.get("event_id") or "")))

    returned = events[:limit]

    mag_bands = {"<2.5": 0, "2.5-2.9": 0, "3.0-3.4": 0, "3.5-3.9": 0, "4.0-4.4": 0, "4.5-4.9": 0, "5.0-5.4": 0, "5.5-5.9": 0, "6.0+": 0}
    for ev in events:
        m = ev.get("magnitude") or 0
        if m < 2.5:
            mag_bands["<2.5"] += 1
        elif m < 3.0:
            mag_bands["2.5-2.9"] += 1
        elif m < 3.5:
            mag_bands["3.0-3.4"] += 1
        elif m < 4.0:
            mag_bands["3.5-3.9"] += 1
        elif m < 4.5:
            mag_bands["4.0-4.4"] += 1
        elif m < 5.0:
            mag_bands["4.5-4.9"] += 1
        elif m < 5.5:
            mag_bands["5.0-5.4"] += 1
        elif m < 6.0:
            mag_bands["5.5-5.9"] += 1
        else:
            mag_bands["6.0+"] += 1

    mags = [ev["magnitude"] for ev in events if ev.get("magnitude") is not None]
    distances = [ev["distance_km"] for ev in events if ev.get("distance_km") is not None]
    summary = {
        "earthquakes_matched": len(events),
        "earthquakes_returned": len(returned),
        "earthquakes_retrieved": len(upstream_features),
        "max_magnitude": max(mags) if mags else None,
        "mean_magnitude": round(sum(mags) / len(mags), 3) if mags else None,
        "magnitude_band_counts": mag_bands,
        "tsunami_events": sum(1 for ev in events if ev.get("tsunami")),
        "pager_alert_events": sum(1 for ev in events if ev.get("pager_alert")),
        "highest_earthquake_points": max((int(ev.get("earthquake_points") or 0) for ev in events), default=0),
        "nearest_distance_km": min(distances) if distances else None,
        "strongest_event_id": max(events, key=lambda q: (q.get("magnitude") or 0, q.get("time_ms") or 0)).get("event_id")
        if events
        else None,
    }

    query = {
        "input_mode": mode,
        "latitude": lat,
        "longitude": lon,
        "radius_km": radius_km if mode == "coordinates" else None,
        "state": state_token,
        "window_days": window_days,
        "min_magnitude": min_magnitude,
        "sort": sort_token,
        "limit": limit,
        "tsunami_only": tsunami_only,
    }

    evidence = {
        "sources": ["earthquake.usgs.gov/fdsnws/event/1/query"],
        "queries": queries,
        "api_requests": sc.requests - requests_before,
        "cache_hits": sc.cache_hits - cache_before,
        "earthquakes_retrieved": len(upstream_features),
        "truncated": len(events) > limit,
        "window": {
            "start": iso_utc(now - timedelta(days=window_days)),
            "end": iso_utc(now),
            "window_days": window_days,
            "min_magnitude": min_magnitude,
        },
        "upstream_metadata": data.get("metadata") or {},
    }

    return {
        "as_of": iso_utc(now),
        "query": query,
        "summary": summary,
        "earthquakes": returned,
        "evidence": evidence,
        "disclaimer": DISCLAIMER,
    }
