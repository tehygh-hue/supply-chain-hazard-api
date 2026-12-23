"""Capture real USGS Earthquake API and NWS Active Alerts API responses into tests/fixtures/.

Usage (from the project root, needs outbound network):

    python3 scripts/capture_fixtures.py

Each fixture is a real upstream response for the exact query the app sends for
``AS_OF = 2026-12-23T00:00:00Z``. Large NWS state responses are sampled (all polygon
alerts kept + evenly spaced zone-based alerts) with the original ``_sampled_from``
count recorded so the offline test suite stays small.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.hazards import build_usgs_params  # noqa: E402
from app.sources import USGS_QUERY_URL, USER_AGENT, SourceClient  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
AS_OF = datetime(2026, 12, 23, 0, 0, 0, tzinfo=timezone.utc)

SF = (37.7749, -122.4194)
HOUSTON = (29.7604, -95.3698)
DENVER = (39.7392, -104.9903)


def _sample_features(features: list[dict], keep: int = 20) -> list[dict]:
    if len(features) <= keep:
        return features
    geo = [f for f in features if f.get("geometry")]
    nongeo = [f for f in features if not f.get("geometry")]
    keep_geo = geo[: max(1, keep // 4)] if geo else []
    remaining = max(0, keep - len(keep_geo))
    if remaining and nongeo:
        step = max(1, len(nongeo) // remaining)
        picked = nongeo[::step][:remaining]
    else:
        picked = []
    chosen = keep_geo + picked
    chosen_ids = {id(f) for f in chosen}
    return [f for f in features if id(f) in chosen_ids]


def main() -> None:
    FIX.mkdir(parents=True, exist_ok=True)
    http = httpx.Client(
        timeout=60.0,
        headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json, application/json"},
    )
    sc = SourceClient(http)

    def save_json(name: str, data: dict) -> None:
        (FIX / name).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {name}: {len(data.get('features', []))} features")

    def save_nws(name: str, params: list[tuple[str, str]], keep: int | None = None) -> None:
        data = sc.nws_alerts(params)
        if keep is not None:
            total = len(data.get("features") or [])
            data = dict(data)
            data["features"] = _sample_features(data.get("features") or [], keep)
            data["_sampled_from"] = total
        save_json(name, data)

    def save_usgs(name: str, params: list[tuple[str, str]]) -> None:
        save_json(name, sc.usgs_earthquakes(params))

    # ---- NWS point queries (full responses — small)
    save_nws("nws_point_sf.json", [("point", f"{SF[0]:.4f},{SF[1]:.4f}"), ("status", "actual")])
    save_nws("nws_point_houston.json", [("point", f"{HOUSTON[0]:.4f},{HOUSTON[1]:.4f}"), ("status", "actual")])
    save_nws("nws_point_denver.json", [("point", f"{DENVER[0]:.4f},{DENVER[1]:.4f}"), ("status", "actual")])

    # ---- NWS state queries (sampled)
    save_nws("nws_area_ca.json", [("area", "CA"), ("status", "actual")], keep=20)
    save_nws("nws_area_tx.json", [("area", "TX"), ("status", "actual")], keep=20)

    # ---- USGS queries (full — small)
    save_usgs(
        "usgs_radius_sf.json",
        build_usgs_params(now=AS_OF, window_days=7, min_magnitude=2.5, limit=200, lat=SF[0], lon=SF[1], radius_km=200.0),
    )
    save_usgs(
        "usgs_radius_houston.json",
        build_usgs_params(now=AS_OF, window_days=7, min_magnitude=3.0, limit=200, lat=HOUSTON[0], lon=HOUSTON[1], radius_km=100.0),
    )
    save_usgs(
        "usgs_radius_denver.json",
        build_usgs_params(now=AS_OF, window_days=7, min_magnitude=3.0, limit=200, lat=DENVER[0], lon=DENVER[1], radius_km=100.0),
    )
    save_usgs(
        "usgs_state_ca.json",
        build_usgs_params(now=AS_OF, window_days=7, min_magnitude=2.5, limit=200, state="CA"),
    )
    save_usgs(
        "usgs_state_tx.json",
        build_usgs_params(now=AS_OF, window_days=7, min_magnitude=3.0, limit=200, state="TX"),
    )

    http.close()
    print("done")


if __name__ == "__main__":
    main()
