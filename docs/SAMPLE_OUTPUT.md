# SAMPLE_OUTPUT — US Supply-Chain Disruption & Hazard Alert API

- Generated: 2026-12-23T00:11:44+00:00
- API version: **1.0.0** · service: `supply-chain-hazard-radar`
- Reference time (`as_of`): **2026-12-23T00:00:00Z** (default: now in UTC)
- pytest result (mock + live): `163 passed in 4.71s`

All responses below were produced live: FastAPI `TestClient` → real USGS Earthquake API and NWS/NOAA Active Alerts API (captured 2026-12-23 UTC, no API keys). Hazards change minute to minute, so counts, alerts and scores will differ when you re-run with the same `as_of`; the scoring formula and response shape do not.

## 1. GET /health

```json
{
  "status": "ok",
  "service": "supply-chain-hazard-radar",
  "version": "1.0.0",
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ]
}
```

## 2. GET / — service index (scoring model, operational actions, endpoint list)

```bash
curl -s "$BASE_URL/"
```

```json
{
  "service": "supply-chain-hazard-radar",
  "name": "US Supply-Chain Disruption & Hazard Alert API",
  "version": "1.0.0",
  "description": "Facility-level supply-chain disruption risk from official keyless USGS earthquakes and NWS/NOAA active alerts: disruption_risk_score (0-100), operational_action (HALT_DISPATCH / REROUTE_AND_PREPARE / MONITOR / NORMAL), and MCP-ready JSON for AI agents, ERP and n8n bots.",
  "docs": "/docs",
  "openapi": "/openapi.json",
  "endpoints": [
    "GET /health",
    "GET /v1/facility-risk",
    "GET /v1/alerts",
    "GET /v1/earthquakes"
  ],
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ],
  "scoring": {
    "version": "1.0",
    "disruption_risk_score": {
      "range": "0-100",
      "formula": "min(100, weather_alert_points + earthquake_points + compound_hazard_points)",
      "weather_alert_points": {
        "max": 50,
        "basis": "max alert_points over active NWS alerts affecting the facility"
      },
      "earthquake_points": {
        "max": 40,
        "basis": "max event_points over USGS earthquakes in radius/state inside window_days"
      },
      "compound_hazard_points": {
        "max": 10,
        "basis": "+5 weather>=20 & earthquake>=10; +5 two or more weather hazard categories (each >=8 pts); +5 two or more Extreme/Severe alerts; capped at 10"
      }
    },
    "alert_points": {
      "formula": "min(50, round_half_up(severity_base * urgency_factor * certainty_factor * hazard_weight * proximity_factor))",
      "severity_base": {
        "Extreme": 50,
        "Severe": 40,
        "Moderate": 28,
        "Minor": 16,
        "Unknown": 10
      },
      "urgency_factor": {
        "Immediate": 1.0,
        "Expected": 0.9,
        "Future": 0.75,
        "Past": 0.4,
        "Unknown": 0.6
      },
      "certainty_factor": {
        "Observed": 1.0,
        "Likely": 0.9,
        "Possible": 0.75,
        "Unlikely": 0.5,
        "Unknown": 0.5
      },
      "hazard_weights": {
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
        "other": 0.5
      },
      "proximity_factor": {
        "point_or_state": 1.0,
        "polygon_within_radius": "1 - 0.5 * distance_km / radius_km (range 1.0 at the point to 0.5 at the radius edge)"
      }
    },
    "earthquake_points": {
      "formula": "min(40, round_half_up(magnitude_base * proximity_factor * recency_factor) + boost)",
      "magnitude_base": {
        "<2.5": 0,
        "2.5-2.9": 6,
        "3.0-3.4": 10,
        "3.5-3.9": 14,
        "4.0-4.4": 20,
        "4.5-4.9": 26,
        "5.0-5.4": 32,
        "5.5-5.9": 36,
        "6.0+": 40
      },
      "recency_factor": {
        "<=24h": 1.0,
        "<=72h": 0.9,
        "<=168h": 0.75,
        "<=336h": 0.6,
        "<=720h": 0.45,
        "older": 0.3
      },
      "proximity_factor": {
        "coordinates": "1.0 inside 10% of radius, decaying linearly to 0.5 at radius_km; events beyond radius are excluded",
        "state": 0.8
      },
      "boost": {
        "tsunami": 5,
        "pager_alert": {
          "green": 0,
          "yellow": 2,
          "orange": 4,
          "red": 5
        },
        "rule": "max(tsunami, pager) boost added once, capped at 40"
      }
    },
    "bands_and_actions": {
      "critical": {
        "min_score": 80,
        "action": "HALT_DISPATCH",
        "priority": "P1"
      },
      "high": {
        "min_score": 55,
        "action": "REROUTE_AND_PREPARE",
        "priority": "P2"
      },
      "moderate": {
        "min_score": 25,
        "action": "MONITOR",
        "priority": "P3"
      },
      "low": {
        "min_score": 0,
        "action": "NORMAL",
        "priority": "P4"
      }
    }
  },
  "operational_actions": {
    "critical": {
      "code": "HALT_DISPATCH",
      "priority": "P1",
      "label": "Halt dispatch",
      "summary": "Severe active hazard is affecting this facility — pause outbound/inbound dispatch and activate the contingency plan.",
      "review_within_hours": 1
    },
    "high": {
      "code": "REROUTE_AND_PREPARE",
      "priority": "P2",
      "label": "Reroute and prepare",
      "summary": "A significant hazard is active near this facility — stage alternate routes/suppliers and prepare for interruption.",
      "review_within_hours": 4
    },
    "moderate": {
      "code": "MONITOR",
      "priority": "P3",
      "label": "Monitor",
      "summary": "Elevated hazard signal near this facility — keep operating with an active watch and re-score on schedule.",
      "review_within_hours": 12
    },
    "low": {
      "code": "NORMAL",
      "priority": "P4",
      "label": "Normal operations",
      "summary": "No hazard signal above threshold — operate normally and keep monitoring on a schedule.",
      "review_within_hours": 24
    }
  },
  "supported_states": [
    "AK",
    "AL",
    "AR",
    "AZ",
    "CA",
    "CO",
    "CT",
    "DC",
    "DE",
    "FL",
    "GA",
    "HI",
    "IA",
    "ID",
    "IL",
    "IN",
    "KS",
    "KY",
    "LA",
    "MA",
    "MD",
    "ME",
    "MI",
    "MN",
    "MO",
    "MS",
    "MT",
    "NC",
    "ND",
    "NE",
    "NH",
    "NJ",
    "NM",
    "NV",
    "NY",
    "OH",
    "OK",
    "OR",
    "PA",
    "PR",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VA",
    "VT",
    "WA",
    "WI",
    "WV",
    "WY"
  ],
  "disclaimer": "Informational risk signals built from official public USGS earthquake data (earthquake.usgs.gov) and NWS/NOAA active weather alerts (api.weather.gov). Not safety, legal or financial advice; always follow local emergency-management instructions and NWS warning text. Data may lag or change without notice. Independent tool, not affiliated with USGS, NOAA or the National Weather Service."
}
```

## 3. GET /v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&limit=5 — San Francisco data center (weather + nearby earthquakes)

```bash
curl -s "$BASE_URL/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&limit=5&name=SF%20DC-01&facility_id=DC-SF-01"
```

Envelope + facility:

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "request_id": "8bfa626b7ae9",
  "generated_at": "2026-12-23T00:11:43Z",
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
    "steps": [
      "Keep normal operations with an elevated watch; confirm emergency contacts and backup power.",
      "Track the active warnings and re-score every 6-12 hours with /v1/facility-risk.",
      "Pre-identify an alternate site or carrier in case conditions escalate."
    ],
    "review_within_hours": 12
  }
}
```

Components (auditable breakdown) + reasons + summary:

```json
{
  "components": {
    "weather_alert": {
      "points": 23,
      "max_points": 50,
      "active_alert_count": 4,
      "expired_alerts_excluded": 0,
      "hazard_categories": [
        "coastal_flood",
        "flood"
      ],
      "controlling_alert": {
        "alert_id": "urn:oid:2.49.0.1.840.0.436a493cf539c04f328c1eab03562aaa2c012980.001.1",
        "event": "Coastal Flood Warning",
        "hazard_category": "coastal_flood",
        "severity": "Severe",
        "urgency": "Expected",
        "certainty": "Likely",
        "status": "Actual",
        "message_type": "Update",
        "category": "Met",
        "area_desc": "San Francisco",
        "state_codes": [
          "CA"
        ],
        "sent": "2026-12-22T04:35:00-08:00",
        "effective": "2026-12-22T04:35:00-08:00",
        "onset": "2026-12-23T12:00:00-08:00",
        "expires": "2026-12-22T21:00:00-08:00",
        "ends": "2026-12-26T15:00:00-08:00",
        "headline": "Coastal Flood Warning issued December 22 at 4:35AM PST until December 26 at 3:00PM PST by NWS San Francisco CA",
        "instruction": "Take the necessary actions to protect flood-prone property. If travel is required, do not drive around barricades or through water of unknown depth. Stay off of jetties, piers, rocks, and other waterside infrastructure. Remain out of the water to avoid hazardous surf and NEVER turn your back on the ocean. Monitor local weather, surf and tide forecasts at www.weather.gov/mtr.",
        "response": "Avoid",
        "sender_name": "NWS San Francisco CA",
        "web": "http://www.weather.gov",
        "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.436a493cf539c04f328c1eab03562aaa2c012980.001.1",
        "vtec": [
          "/O.CON.KMTR.CF.W.0003.261223T2000Z-261226T2300Z/"
        ],
        "geometry_type": null,
        "is_expired": false,
        "proximity_factor": 1.0,
        "alert_points": 23,
        "alert_score": {
          "points": 23,
          "components": {
            "severity_base": 40,
            "urgency_factor": 0.9,
            "certainty_factor": 0.9,
            "hazard_weight": 0.7,
            "proximity_factor": 1.0,
            "raw": 22.68,
            "capped": false
          },
          "reason": "Coastal Flood Warning (Severe/Expected/Likely, category coastal_flood) -> 23 pts"
        },
        "match_basis": "point",
        "distance_km": null
      }
    },
    "earthquake": {
      "points": 13,
      "max_points": 40,
      "event_count": 5,
      "max_magnitude": 3.76,
      "nearest_distance_km": 41.0,
      "proximity_basis": "distance_decay",
      "controlling_event": {
        "event_id": "nc75482216",
        "magnitude": 3.76,
        "magnitude_type": "mw",
        "place": "3 km NE of San Ramon, CA",
        "title": "M 3.8 - 3 km NE of San Ramon, CA",
        "time_utc": "2026-12-22T23:23:33Z",
        "time_ms": 1797981813440,
        "updated_utc": "2026-12-23T00:09:01Z",
        "latitude": 37.7931671142578,
        "longitude": -121.953330993652,
        "depth_km": 9.14000034332275,
        "tsunami": false,
        "pager_alert": null,
        "significance": 512,
        "felt_reports": 775,
        "cdi": 3.8,
        "mmi": 3.752,
        "status": "reviewed",
        "url": "https://earthquake.usgs.gov/earthquakes/eventpage/nc75482216",
        "event_type": "earthquake",
        "distance_km": 41.0,
        "proximity_factor": 0.942,
        "hours_since_event": 0.61,
        "earthquake_points": 13,
        "earthquake_score": {
          "points": 13,
          "components": {
            "magnitude_base": 14,
            "proximity_factor": 0.942,
            "recency_factor": 1.0,
            "raw": 13.188,
            "boost": 0,
            "boost_reasons": [],
            "capped": false
          },
          "reason": "M 3.76 earthquake 41.0 km away (0.61h ago) -> 13 pts"
        }
      }
    },
    "compound_hazard": {
      "points": 10,
      "max_points": 10,
      "raw_points": 10,
      "reasons": [
        "concurrent weather (23 pts) and seismic (13 pts) hazard +5",
        "multiple hazard categories active (coastal_flood, flood) +5"
      ]
    },
    "raw_total": 46,
    "capped": false
  },
  "reasons": [
    "Coastal Flood Warning (Severe/Expected/Likely, category coastal_flood) -> 23 pts",
    "other active alerts: Beach Hazards Statement, Coastal Flood Advisory, Flood Advisory",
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
    "raw_total": 46,
    "capped": false,
    "weather_alerts_affecting": 4,
    "weather_alerts_returned": 4,
    "weather_alerts_expired_excluded": 0,
    "highest_alert_points": 23,
    "weather_hazard_categories": [
      "coastal_flood",
      "flood"
    ],
    "earthquakes_in_area": 5,
    "earthquakes_returned": 5,
    "highest_earthquake_points": 13,
    "max_magnitude": 3.76,
    "nearest_earthquake_km": 41.0,
    "highest_risk_alert_event": "Coastal Flood Warning",
    "strongest_earthquake_place": "3 km NE of San Ramon, CA"
  }
}
```

Weather alerts (table):

| points | event | severity | urgency | certainty | category | match_basis | distance_km | expires |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 23 | Coastal Flood Warning | Severe | Expected | Likely | coastal_flood | point | — | 2026-12-22T21:00:00-08:00 |
| 16 | Beach Hazards Statement | Moderate | Expected | Likely | coastal_flood | point | — | 2026-12-22T21:00:00-08:00 |
| 11 | Flood Advisory | Minor | Expected | Likely | flood | polygon_within_radius | 38.1 | 2026-12-24T21:30:00-08:00 |
| 9 | Coastal Flood Advisory | Minor | Expected | Likely | coastal_flood | point | — | 2026-12-22T21:00:00-08:00 |

Top weather alert (full record):

```json
{
  "alert_id": "urn:oid:2.49.0.1.840.0.436a493cf539c04f328c1eab03562aaa2c012980.001.1",
  "event": "Coastal Flood Warning",
  "hazard_category": "coastal_flood",
  "severity": "Severe",
  "urgency": "Expected",
  "certainty": "Likely",
  "status": "Actual",
  "message_type": "Update",
  "category": "Met",
  "area_desc": "San Francisco",
  "state_codes": [
    "CA"
  ],
  "sent": "2026-12-22T04:35:00-08:00",
  "effective": "2026-12-22T04:35:00-08:00",
  "onset": "2026-12-23T12:00:00-08:00",
  "expires": "2026-12-22T21:00:00-08:00",
  "ends": "2026-12-26T15:00:00-08:00",
  "headline": "Coastal Flood Warning issued December 22 at 4:35AM PST until December 26 at 3:00PM PST by NWS San Francisco CA",
  "instruction": "Take the necessary actions to protect flood-prone property. If travel is required, do not drive around barricades or through water of unknown depth. Stay off of jetties, piers, rocks, and other waterside infrastructure. Remain out of the water to avoid hazardous surf and NEVER turn your back on the ocean. Monitor local weather, surf and tide forecasts at www.weather.gov/mtr.",
  "response": "Avoid",
  "sender_name": "NWS San Francisco CA",
  "web": "http://www.weather.gov",
  "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.436a493cf539c04f328c1eab03562aaa2c012980.001.1",
  "vtec": [
    "/O.CON.KMTR.CF.W.0003.261223T2000Z-261226T2300Z/"
  ],
  "geometry_type": null,
  "is_expired": false,
  "proximity_factor": 1.0,
  "alert_points": 23,
  "alert_score": {
    "points": 23,
    "components": {
      "severity_base": 40,
      "urgency_factor": 0.9,
      "certainty_factor": 0.9,
      "hazard_weight": 0.7,
      "proximity_factor": 1.0,
      "raw": 22.68,
      "capped": false
    },
    "reason": "Coastal Flood Warning (Severe/Expected/Likely, category coastal_flood) -> 23 pts"
  },
  "match_basis": "point",
  "distance_km": null
}
```

Earthquakes (table):

| points | magnitude | place | time_utc | distance_km | depth_km | tsunami | pager |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 13 | 3.76 | 3 km NE of San Ramon, CA | 2026-12-22T23:23:33Z | 41.0 | 9.14000034332275 | False | — |
| 6 | 2.65 | 3 km NE of San Ramon, CA | 2026-12-22T19:56:35Z | 41.4 | 7.73999977111816 | False | — |
| 3 | 2.9 | 11 km SSW of Tres Pinos, CA | 2026-12-20T15:15:31Z | 151.9 | 5.15999984741211 | False | — |
| 3 | 2.77 | 9 km NE of Gilroy, CA | 2026-12-18T16:36:57Z | 113.9 | 3.59999990463257 | False | — |
| 3 | 2.66 | 7 km NW of The Geysers, CA | 2026-12-17T04:50:37Z | 121.9 | 2.0 | False | — |

Top earthquake (full record):

```json
{
  "event_id": "nc75482216",
  "magnitude": 3.76,
  "magnitude_type": "mw",
  "place": "3 km NE of San Ramon, CA",
  "title": "M 3.8 - 3 km NE of San Ramon, CA",
  "time_utc": "2026-12-22T23:23:33Z",
  "time_ms": 1797981813440,
  "updated_utc": "2026-12-23T00:09:01Z",
  "latitude": 37.7931671142578,
  "longitude": -121.953330993652,
  "depth_km": 9.14000034332275,
  "tsunami": false,
  "pager_alert": null,
  "significance": 512,
  "felt_reports": 775,
  "cdi": 3.8,
  "mmi": 3.752,
  "status": "reviewed",
  "url": "https://earthquake.usgs.gov/earthquakes/eventpage/nc75482216",
  "event_type": "earthquake",
  "distance_km": 41.0,
  "proximity_factor": 0.942,
  "hours_since_event": 0.61,
  "earthquake_points": 13,
  "earthquake_score": {
    "points": 13,
    "components": {
      "magnitude_base": 14,
      "proximity_factor": 0.942,
      "recency_factor": 1.0,
      "raw": 13.188,
      "boost": 0,
      "boost_reasons": [],
      "capped": false
    },
    "reason": "M 3.76 earthquake 41.0 km away (0.61h ago) -> 13 pts"
  }
}
```

Evidence (upstream queries):

```json
{
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ],
  "queries": [
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "point": "37.7749,-122.4194",
        "status": "actual"
      }
    },
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "area": "CA",
        "status": "actual"
      }
    },
    {
      "source": "usgs",
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
      "params": {
        "format": "geojson",
        "starttime": "2026-12-16T00:00:00",
        "endtime": "2026-12-23T00:00:00",
        "minmagnitude": "2.5",
        "orderby": "time",
        "limit": "200",
        "eventtype": "earthquake",
        "latitude": "37.7749",
        "longitude": "-122.4194",
        "maxradiuskm": "200"
      }
    }
  ],
  "api_requests": 3,
  "cache_hits": 0,
  "alerts_unique_retrieved": 4,
  "earthquakes_retrieved": 5,
  "earthquake_window": {
    "start": "2026-12-16T00:00:00Z",
    "end": "2026-12-23T00:00:00Z",
    "window_days": 7,
    "min_magnitude": 2.5
  },
  "nws_matching": {
    "candidate_states": [
      "CA"
    ],
    "candidate_states_capped": false,
    "polygon_alerts_spatially_checked": 1,
    "point_query_alerts": 3,
    "mode": "coordinates"
  },
  "truncated": false,
  "upstream_earthquakes_metadata": {
    "generated": 1797984703000,
    "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=2.5&orderby=time&limit=200&eventtype=earthquake&latitude=37.7749&longitude=-122.4194&maxradiuskm=200",
    "title": "USGS Earthquakes",
    "status": 200,
    "api": "2.8.4",
    "limit": 200,
    "offset": 1
  }
}
```

## 4. GET /v1/facility-risk?lat=29.7604&lon=-95.3698&radius_km=100 — Houston warehouse (active Tornado Watch, no recent quakes)

```bash
curl -s "$BASE_URL/v1/facility-risk?lat=29.7604&lon=-95.3698&radius_km=100"
```

Envelope + facility:

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "request_id": "be80f8e5c414",
  "generated_at": "2026-12-23T00:11:43Z",
  "as_of": "2026-12-23T00:00:00Z",
  "facility": {
    "name": null,
    "facility_id": null,
    "input_mode": "coordinates",
    "latitude": 29.7604,
    "longitude": -95.3698,
    "radius_km": 100.0,
    "state": "TX",
    "state_name": "Texas",
    "inferred_state": "TX"
  },
  "disruption_risk_score": 28,
  "risk_band": "moderate",
  "operational_action_code": "MONITOR",
  "operational_action": {
    "code": "MONITOR",
    "priority": "P3",
    "risk_band": "moderate",
    "label": "Monitor",
    "summary": "Elevated hazard signal near this facility — keep operating with an active watch and re-score on schedule.",
    "steps": [
      "Keep normal operations with an elevated watch; confirm emergency contacts and backup power.",
      "Track the active warnings and re-score every 6-12 hours with /v1/facility-risk.",
      "Pre-identify an alternate site or carrier in case conditions escalate."
    ],
    "review_within_hours": 12
  }
}
```

Components (auditable breakdown) + reasons + summary:

```json
{
  "components": {
    "weather_alert": {
      "points": 28,
      "max_points": 50,
      "active_alert_count": 2,
      "expired_alerts_excluded": 0,
      "hazard_categories": [
        "other",
        "tornado"
      ],
      "controlling_alert": {
        "alert_id": "urn:oid:2.49.0.1.840.0.0677e5fa7d928c859854b1716cbedbb72669fb58.003.1",
        "event": "Tornado Watch",
        "hazard_category": "tornado",
        "severity": "Extreme",
        "urgency": "Future",
        "certainty": "Possible",
        "status": "Actual",
        "message_type": "Update",
        "category": "Met",
        "area_desc": "Chambers, TX; Grimes, TX; Harris, TX; Liberty, TX; Montgomery, TX; Polk, TX; San Jacinto, TX; Walker, TX",
        "state_codes": [
          "TX"
        ],
        "sent": "2026-12-22T16:55:00-06:00",
        "effective": "2026-12-22T16:55:00-06:00",
        "onset": "2026-12-22T16:55:00-06:00",
        "expires": "2026-12-22T21:00:00-06:00",
        "ends": "2026-12-22T21:00:00-06:00",
        "headline": "Tornado Watch issued December 22 at 4:55PM CST until December 22 at 9:00PM CST by NWS Houston/Galveston TX",
        "instruction": null,
        "response": "Monitor",
        "sender_name": "NWS Houston/Galveston TX",
        "web": "http://www.weather.gov",
        "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.0677e5fa7d928c859854b1716cbedbb72669fb58.003.1",
        "vtec": [
          "/O.CON.KHGX.TO.A.0732.000000T0000Z-261223T0300Z/"
        ],
        "geometry_type": null,
        "is_expired": false,
        "proximity_factor": 1.0,
        "alert_points": 28,
        "alert_score": {
          "points": 28,
          "components": {
            "severity_base": 50,
            "urgency_factor": 0.75,
            "certainty_factor": 0.75,
            "hazard_weight": 1.0,
            "proximity_factor": 1.0,
            "raw": 28.125,
            "capped": false
          },
          "reason": "Tornado Watch (Extreme/Future/Possible, category tornado) -> 28 pts"
        },
        "match_basis": "point",
        "distance_km": null
      }
    },
    "earthquake": {
      "points": 0,
      "max_points": 40,
      "event_count": 0,
      "max_magnitude": null,
      "nearest_distance_km": null,
      "proximity_basis": "distance_decay",
      "controlling_event": null
    },
    "compound_hazard": {
      "points": 0,
      "max_points": 10,
      "raw_points": 0,
      "reasons": []
    },
    "raw_total": 28,
    "capped": false
  },
  "reasons": [
    "Tornado Watch (Extreme/Future/Possible, category tornado) -> 28 pts",
    "other active alerts: Special Weather Statement",
    "no USGS earthquakes above the magnitude threshold inside the area/window"
  ],
  "summary": {
    "disruption_risk_score": 28,
    "risk_band": "moderate",
    "operational_action_code": "MONITOR",
    "weather_component_points": 28,
    "earthquake_component_points": 0,
    "compound_hazard_points": 0,
    "raw_total": 28,
    "capped": false,
    "weather_alerts_affecting": 2,
    "weather_alerts_returned": 2,
    "weather_alerts_expired_excluded": 0,
    "highest_alert_points": 28,
    "weather_hazard_categories": [
      "other",
      "tornado"
    ],
    "earthquakes_in_area": 0,
    "earthquakes_returned": 0,
    "highest_earthquake_points": 0,
    "max_magnitude": null,
    "nearest_earthquake_km": null,
    "highest_risk_alert_event": "Tornado Watch",
    "strongest_earthquake_place": null
  }
}
```

Weather alerts (table):

| points | event | severity | urgency | certainty | category | match_basis | distance_km | expires |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 28 | Tornado Watch | Extreme | Future | Possible | tornado | point | — | 2026-12-22T21:00:00-06:00 |
| 7 | Special Weather Statement | Moderate | Expected | Observed | other | polygon_within_radius | 84.4 | 2026-12-22T18:30:00-06:00 |

Top weather alert (full record):

```json
{
  "alert_id": "urn:oid:2.49.0.1.840.0.0677e5fa7d928c859854b1716cbedbb72669fb58.003.1",
  "event": "Tornado Watch",
  "hazard_category": "tornado",
  "severity": "Extreme",
  "urgency": "Future",
  "certainty": "Possible",
  "status": "Actual",
  "message_type": "Update",
  "category": "Met",
  "area_desc": "Chambers, TX; Grimes, TX; Harris, TX; Liberty, TX; Montgomery, TX; Polk, TX; San Jacinto, TX; Walker, TX",
  "state_codes": [
    "TX"
  ],
  "sent": "2026-12-22T16:55:00-06:00",
  "effective": "2026-12-22T16:55:00-06:00",
  "onset": "2026-12-22T16:55:00-06:00",
  "expires": "2026-12-22T21:00:00-06:00",
  "ends": "2026-12-22T21:00:00-06:00",
  "headline": "Tornado Watch issued December 22 at 4:55PM CST until December 22 at 9:00PM CST by NWS Houston/Galveston TX",
  "instruction": null,
  "response": "Monitor",
  "sender_name": "NWS Houston/Galveston TX",
  "web": "http://www.weather.gov",
  "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.0677e5fa7d928c859854b1716cbedbb72669fb58.003.1",
  "vtec": [
    "/O.CON.KHGX.TO.A.0732.000000T0000Z-261223T0300Z/"
  ],
  "geometry_type": null,
  "is_expired": false,
  "proximity_factor": 1.0,
  "alert_points": 28,
  "alert_score": {
    "points": 28,
    "components": {
      "severity_base": 50,
      "urgency_factor": 0.75,
      "certainty_factor": 0.75,
      "hazard_weight": 1.0,
      "proximity_factor": 1.0,
      "raw": 28.125,
      "capped": false
    },
    "reason": "Tornado Watch (Extreme/Future/Possible, category tornado) -> 28 pts"
  },
  "match_basis": "point",
  "distance_km": null
}
```

Earthquakes: `[]` (none inside the radius/state and window).

Evidence (upstream queries):

```json
{
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ],
  "queries": [
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "point": "29.7604,-95.3698",
        "status": "actual"
      }
    },
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "area": "TX",
        "status": "actual"
      }
    },
    {
      "source": "usgs",
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
      "params": {
        "format": "geojson",
        "starttime": "2026-12-16T00:00:00",
        "endtime": "2026-12-23T00:00:00",
        "minmagnitude": "3",
        "orderby": "time",
        "limit": "200",
        "eventtype": "earthquake",
        "latitude": "29.7604",
        "longitude": "-95.3698",
        "maxradiuskm": "100"
      }
    }
  ],
  "api_requests": 3,
  "cache_hits": 0,
  "alerts_unique_retrieved": 2,
  "earthquakes_retrieved": 0,
  "earthquake_window": {
    "start": "2026-12-16T00:00:00Z",
    "end": "2026-12-23T00:00:00Z",
    "window_days": 7,
    "min_magnitude": 3.0
  },
  "nws_matching": {
    "candidate_states": [
      "TX"
    ],
    "candidate_states_capped": false,
    "polygon_alerts_spatially_checked": 5,
    "point_query_alerts": 1,
    "mode": "coordinates"
  },
  "truncated": false,
  "upstream_earthquakes_metadata": {
    "generated": 1797984703000,
    "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=3&orderby=time&limit=200&eventtype=earthquake&latitude=29.7604&longitude=-95.3698&maxradiuskm=100",
    "title": "USGS Earthquakes",
    "status": 200,
    "api": "2.8.4",
    "limit": 200,
    "offset": 1
  }
}
```

## 5. GET /v1/facility-risk?lat=39.7392&lon=-104.9903&radius_km=100 — Denver (NORMAL baseline)

```bash
curl -s "$BASE_URL/v1/facility-risk?lat=39.7392&lon=-104.9903&radius_km=100"
```

Envelope + facility:

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "request_id": "82815dc0ece6",
  "generated_at": "2026-12-23T00:11:44Z",
  "as_of": "2026-12-23T00:00:00Z",
  "facility": {
    "name": null,
    "facility_id": null,
    "input_mode": "coordinates",
    "latitude": 39.7392,
    "longitude": -104.9903,
    "radius_km": 100.0,
    "state": "CO",
    "state_name": "Colorado",
    "inferred_state": "CO"
  },
  "disruption_risk_score": 0,
  "risk_band": "low",
  "operational_action_code": "NORMAL",
  "operational_action": {
    "code": "NORMAL",
    "priority": "P4",
    "risk_band": "low",
    "label": "Normal operations",
    "summary": "No hazard signal above threshold — operate normally and keep monitoring on a schedule.",
    "steps": [
      "No disruption signal above threshold — operate normally.",
      "Re-score daily (or on a schedule, e.g. an n8n cron) with /v1/facility-risk."
    ],
    "review_within_hours": 24
  }
}
```

Components (auditable breakdown) + reasons + summary:

```json
{
  "components": {
    "weather_alert": {
      "points": 0,
      "max_points": 50,
      "active_alert_count": 0,
      "expired_alerts_excluded": 0,
      "hazard_categories": [],
      "controlling_alert": null
    },
    "earthquake": {
      "points": 0,
      "max_points": 40,
      "event_count": 0,
      "max_magnitude": null,
      "nearest_distance_km": null,
      "proximity_basis": "distance_decay",
      "controlling_event": null
    },
    "compound_hazard": {
      "points": 0,
      "max_points": 10,
      "raw_points": 0,
      "reasons": []
    },
    "raw_total": 0,
    "capped": false
  },
  "reasons": [
    "no active non-expired NWS alerts affect the facility",
    "no USGS earthquakes above the magnitude threshold inside the area/window"
  ],
  "summary": {
    "disruption_risk_score": 0,
    "risk_band": "low",
    "operational_action_code": "NORMAL",
    "weather_component_points": 0,
    "earthquake_component_points": 0,
    "compound_hazard_points": 0,
    "raw_total": 0,
    "capped": false,
    "weather_alerts_affecting": 0,
    "weather_alerts_returned": 0,
    "weather_alerts_expired_excluded": 0,
    "highest_alert_points": 0,
    "weather_hazard_categories": [],
    "earthquakes_in_area": 0,
    "earthquakes_returned": 0,
    "highest_earthquake_points": 0,
    "max_magnitude": null,
    "nearest_earthquake_km": null,
    "highest_risk_alert_event": null,
    "strongest_earthquake_place": null
  }
}
```

Weather alerts: `[]` (none affect the facility at `as_of`).

Earthquakes: `[]` (none inside the radius/state and window).

Evidence (upstream queries):

```json
{
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ],
  "queries": [
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "point": "39.7392,-104.9903",
        "status": "actual"
      }
    },
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "area": "CO",
        "status": "actual"
      }
    },
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "area": "NE",
        "status": "actual"
      }
    },
    {
      "source": "usgs",
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
      "params": {
        "format": "geojson",
        "starttime": "2026-12-16T00:00:00",
        "endtime": "2026-12-23T00:00:00",
        "minmagnitude": "3",
        "orderby": "time",
        "limit": "200",
        "eventtype": "earthquake",
        "latitude": "39.7392",
        "longitude": "-104.9903",
        "maxradiuskm": "100"
      }
    }
  ],
  "api_requests": 4,
  "cache_hits": 0,
  "alerts_unique_retrieved": 0,
  "earthquakes_retrieved": 0,
  "earthquake_window": {
    "start": "2026-12-16T00:00:00Z",
    "end": "2026-12-23T00:00:00Z",
    "window_days": 7,
    "min_magnitude": 3.0
  },
  "nws_matching": {
    "candidate_states": [
      "CO",
      "NE"
    ],
    "candidate_states_capped": false,
    "polygon_alerts_spatially_checked": 0,
    "point_query_alerts": 0,
    "mode": "coordinates"
  },
  "truncated": false,
  "upstream_earthquakes_metadata": {
    "generated": 1797984704000,
    "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=3&orderby=time&limit=200&eventtype=earthquake&latitude=39.7392&longitude=-104.9903&maxradiuskm=100",
    "title": "USGS Earthquakes",
    "status": 200,
    "api": "2.8.4",
    "limit": 200,
    "offset": 1
  }
}
```

## 6. GET /v1/facility-risk?state=TX&limit=3 — Texas state-wide screening

```bash
curl -s "$BASE_URL/v1/facility-risk?state=TX&limit=3"
```

Envelope + facility:

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "request_id": "77bc68000439",
  "generated_at": "2026-12-23T00:11:44Z",
  "as_of": "2026-12-23T00:00:00Z",
  "facility": {
    "name": null,
    "facility_id": null,
    "input_mode": "state",
    "state": "TX",
    "state_name": "Texas",
    "bounding_box": {
      "min_latitude": 25.84,
      "max_latitude": 36.5,
      "min_longitude": -106.65,
      "max_longitude": -93.51
    },
    "latitude": null,
    "longitude": null,
    "radius_km": null,
    "inferred_state": "TX"
  },
  "disruption_risk_score": 48,
  "risk_band": "moderate",
  "operational_action_code": "MONITOR",
  "operational_action": {
    "code": "MONITOR",
    "priority": "P3",
    "risk_band": "moderate",
    "label": "Monitor",
    "summary": "Elevated hazard signal near this facility — keep operating with an active watch and re-score on schedule.",
    "steps": [
      "Keep normal operations with an elevated watch; confirm emergency contacts and backup power.",
      "Track the active warnings and re-score every 6-12 hours with /v1/facility-risk.",
      "Pre-identify an alternate site or carrier in case conditions escalate."
    ],
    "review_within_hours": 12
  }
}
```

Components (auditable breakdown) + reasons + summary:

```json
{
  "components": {
    "weather_alert": {
      "points": 30,
      "max_points": 50,
      "active_alert_count": 41,
      "expired_alerts_excluded": 0,
      "hazard_categories": [
        "cold",
        "dust",
        "extreme_wind",
        "other",
        "thunderstorm",
        "tornado",
        "wildfire",
        "winter_storm"
      ],
      "controlling_alert": {
        "alert_id": "urn:oid:2.49.0.1.840.0.7154c9b4408349c4c4f0ffa5d10755150c4517e1.002.1",
        "event": "Severe Thunderstorm Warning",
        "hazard_category": "thunderstorm",
        "severity": "Severe",
        "urgency": "Immediate",
        "certainty": "Observed",
        "status": "Actual",
        "message_type": "Update",
        "category": "Met",
        "area_desc": "Comanche, OK; Cotton, OK; Grady, OK; Jefferson, OK; Stephens, OK; Archer, TX; Clay, TX",
        "state_codes": [
          "OK",
          "TX"
        ],
        "sent": "2026-12-22T18:09:00-06:00",
        "effective": "2026-12-22T18:09:00-06:00",
        "onset": "2026-12-22T18:09:00-06:00",
        "expires": "2026-12-22T18:30:00-06:00",
        "ends": "2026-12-22T18:30:00-06:00",
        "headline": "Severe Thunderstorm Warning issued December 22 at 6:09PM CST until December 22 at 6:30PM CST by NWS Norman OK",
        "instruction": "Seek shelter inside a well-built structure and stay away from windows. These storms are capable of producing damaging winds and large hail. A Tornado Watch remains in effect until 900 PM CST for portions of Oklahoma and northern Texas.",
        "response": "Shelter",
        "sender_name": "NWS Norman OK",
        "web": "http://www.weather.gov",
        "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.7154c9b4408349c4c4f0ffa5d10755150c4517e1.002.1",
        "vtec": [
          "/O.CON.KOUN.SV.W.1092.000000T0000Z-261223T0030Z/"
        ],
        "geometry_type": "Polygon",
        "is_expired": false,
        "proximity_factor": 1.0,
        "alert_points": 30,
        "alert_score": {
          "points": 30,
          "components": {
            "severity_base": 40,
            "urgency_factor": 1.0,
            "certainty_factor": 1.0,
            "hazard_weight": 0.75,
            "proximity_factor": 1.0,
            "raw": 30.0,
            "capped": false
          },
          "reason": "Severe Thunderstorm Warning (Severe/Immediate/Observed, category thunderstorm) -> 30 pts"
        },
        "match_basis": "state",
        "distance_km": null
      }
    },
    "earthquake": {
      "points": 8,
      "max_points": 40,
      "event_count": 3,
      "max_magnitude": 3.6,
      "nearest_distance_km": null,
      "proximity_basis": "state_bbox_factor_0.8",
      "controlling_event": {
        "event_id": "us7000u6rn",
        "magnitude": 3.6,
        "magnitude_type": "ml",
        "place": "34 km NW of Whites City, New Mexico",
        "title": "M 3.6 - 34 km NW of Whites City, New Mexico",
        "time_utc": "2026-12-17T08:49:56Z",
        "time_ms": 1797497396694,
        "updated_utc": "2026-12-18T08:52:37Z",
        "latitude": 32.3667,
        "longitude": -104.6628,
        "depth_km": 8.858,
        "tsunami": false,
        "pager_alert": null,
        "significance": 199,
        "felt_reports": null,
        "cdi": null,
        "mmi": 4.35,
        "status": "reviewed",
        "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us7000u6rn",
        "event_type": "earthquake",
        "distance_km": null,
        "proximity_factor": 0.8,
        "hours_since_event": 135.17,
        "earthquake_points": 8,
        "earthquake_score": {
          "points": 8,
          "components": {
            "magnitude_base": 14,
            "proximity_factor": 0.8,
            "recency_factor": 0.75,
            "raw": 8.4,
            "boost": 0,
            "boost_reasons": [],
            "capped": false
          },
          "reason": "M 3.6 earthquake in area (135.17h ago) -> 8 pts"
        }
      }
    },
    "compound_hazard": {
      "points": 10,
      "max_points": 10,
      "raw_points": 10,
      "reasons": [
        "multiple hazard categories active (cold, dust, extreme_wind, other, thunderstorm, tornado, wildfire, winter_storm) +5",
        "13 Extreme/Severe alerts active +5"
      ]
    },
    "raw_total": 48,
    "capped": false
  },
  "reasons": [
    "Severe Thunderstorm Warning (Severe/Immediate/Observed, category thunderstorm) -> 30 pts",
    "other active alerts: High Wind Warning, Red Flag Warning, Tornado Watch",
    "M 3.6 earthquake in area (135.17h ago) -> 8 pts",
    "multiple hazard categories active (cold, dust, extreme_wind, other, thunderstorm, tornado, wildfire, winter_storm) +5",
    "13 Extreme/Severe alerts active +5"
  ],
  "summary": {
    "disruption_risk_score": 48,
    "risk_band": "moderate",
    "operational_action_code": "MONITOR",
    "weather_component_points": 30,
    "earthquake_component_points": 8,
    "compound_hazard_points": 10,
    "raw_total": 48,
    "capped": false,
    "weather_alerts_affecting": 41,
    "weather_alerts_returned": 3,
    "weather_alerts_expired_excluded": 0,
    "highest_alert_points": 30,
    "weather_hazard_categories": [
      "cold",
      "dust",
      "extreme_wind",
      "other",
      "thunderstorm",
      "tornado",
      "wildfire",
      "winter_storm"
    ],
    "earthquakes_in_area": 3,
    "earthquakes_returned": 3,
    "highest_earthquake_points": 8,
    "max_magnitude": 3.6,
    "nearest_earthquake_km": null,
    "highest_risk_alert_event": "Severe Thunderstorm Warning",
    "strongest_earthquake_place": "34 km NW of Whites City, New Mexico"
  }
}
```

Weather alerts (table):

| points | event | severity | urgency | certainty | category | match_basis | distance_km | expires |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | Severe Thunderstorm Warning | Severe | Immediate | Observed | thunderstorm | state | — | 2026-12-22T18:30:00-06:00 |
| 29 | Red Flag Warning | Severe | Expected | Likely | wildfire | state | — | 2026-12-22T21:00:00-06:00 |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | state | — | 2026-12-22T20:00:00-06:00 |

Top weather alert (full record):

```json
{
  "alert_id": "urn:oid:2.49.0.1.840.0.7154c9b4408349c4c4f0ffa5d10755150c4517e1.002.1",
  "event": "Severe Thunderstorm Warning",
  "hazard_category": "thunderstorm",
  "severity": "Severe",
  "urgency": "Immediate",
  "certainty": "Observed",
  "status": "Actual",
  "message_type": "Update",
  "category": "Met",
  "area_desc": "Comanche, OK; Cotton, OK; Grady, OK; Jefferson, OK; Stephens, OK; Archer, TX; Clay, TX",
  "state_codes": [
    "OK",
    "TX"
  ],
  "sent": "2026-12-22T18:09:00-06:00",
  "effective": "2026-12-22T18:09:00-06:00",
  "onset": "2026-12-22T18:09:00-06:00",
  "expires": "2026-12-22T18:30:00-06:00",
  "ends": "2026-12-22T18:30:00-06:00",
  "headline": "Severe Thunderstorm Warning issued December 22 at 6:09PM CST until December 22 at 6:30PM CST by NWS Norman OK",
  "instruction": "Seek shelter inside a well-built structure and stay away from windows. These storms are capable of producing damaging winds and large hail. A Tornado Watch remains in effect until 900 PM CST for portions of Oklahoma and northern Texas.",
  "response": "Shelter",
  "sender_name": "NWS Norman OK",
  "web": "http://www.weather.gov",
  "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.7154c9b4408349c4c4f0ffa5d10755150c4517e1.002.1",
  "vtec": [
    "/O.CON.KOUN.SV.W.1092.000000T0000Z-261223T0030Z/"
  ],
  "geometry_type": "Polygon",
  "is_expired": false,
  "proximity_factor": 1.0,
  "alert_points": 30,
  "alert_score": {
    "points": 30,
    "components": {
      "severity_base": 40,
      "urgency_factor": 1.0,
      "certainty_factor": 1.0,
      "hazard_weight": 0.75,
      "proximity_factor": 1.0,
      "raw": 30.0,
      "capped": false
    },
    "reason": "Severe Thunderstorm Warning (Severe/Immediate/Observed, category thunderstorm) -> 30 pts"
  },
  "match_basis": "state",
  "distance_km": null
}
```

Earthquakes (table):

| points | magnitude | place | time_utc | distance_km | depth_km | tsunami | pager |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 8 | 3.6 | 34 km NW of Whites City, New Mexico | 2026-12-17T08:49:56Z | — | 8.858 | False | — |
| 6 | 3.0 | 57 km S of Whites City, New Mexico | 2026-12-19T20:08:45Z | — | 6.8689 | False | — |
| 6 | 3.0 | 6 km WNW of Loving, New Mexico | 2026-12-18T13:33:35Z | — | 8.386 | False | — |

Top earthquake (full record):

```json
{
  "event_id": "us7000u6rn",
  "magnitude": 3.6,
  "magnitude_type": "ml",
  "place": "34 km NW of Whites City, New Mexico",
  "title": "M 3.6 - 34 km NW of Whites City, New Mexico",
  "time_utc": "2026-12-17T08:49:56Z",
  "time_ms": 1797497396694,
  "updated_utc": "2026-12-18T08:52:37Z",
  "latitude": 32.3667,
  "longitude": -104.6628,
  "depth_km": 8.858,
  "tsunami": false,
  "pager_alert": null,
  "significance": 199,
  "felt_reports": null,
  "cdi": null,
  "mmi": 4.35,
  "status": "reviewed",
  "url": "https://earthquake.usgs.gov/earthquakes/eventpage/us7000u6rn",
  "event_type": "earthquake",
  "distance_km": null,
  "proximity_factor": 0.8,
  "hours_since_event": 135.17,
  "earthquake_points": 8,
  "earthquake_score": {
    "points": 8,
    "components": {
      "magnitude_base": 14,
      "proximity_factor": 0.8,
      "recency_factor": 0.75,
      "raw": 8.4,
      "boost": 0,
      "boost_reasons": [],
      "capped": false
    },
    "reason": "M 3.6 earthquake in area (135.17h ago) -> 8 pts"
  }
}
```

Evidence (upstream queries):

```json
{
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ],
  "queries": [
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "area": "TX",
        "status": "actual"
      }
    },
    {
      "source": "usgs",
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
      "params": {
        "format": "geojson",
        "starttime": "2026-12-16T00:00:00",
        "endtime": "2026-12-23T00:00:00",
        "minmagnitude": "3",
        "orderby": "time",
        "limit": "200",
        "eventtype": "earthquake",
        "minlatitude": "25.84",
        "maxlatitude": "36.5",
        "minlongitude": "-106.65",
        "maxlongitude": "-93.51"
      }
    }
  ],
  "api_requests": 1,
  "cache_hits": 1,
  "alerts_unique_retrieved": 41,
  "earthquakes_retrieved": 3,
  "earthquake_window": {
    "start": "2026-12-16T00:00:00Z",
    "end": "2026-12-23T00:00:00Z",
    "window_days": 7,
    "min_magnitude": 3.0
  },
  "nws_matching": {
    "mode": "state",
    "state": "TX"
  },
  "truncated": true,
  "upstream_earthquakes_metadata": {
    "generated": 1797984704000,
    "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=3&orderby=time&limit=200&eventtype=earthquake&minlatitude=25.84&maxlatitude=36.5&minlongitude=-106.65&maxlongitude=-93.51",
    "title": "USGS Earthquakes",
    "status": 200,
    "api": "2.8.4",
    "limit": 200,
    "offset": 1
  }
}
```

## 7. GET /v1/facility-risk?state=CA&min_magnitude=2.5&limit=3 — California state-wide screening

```bash
curl -s "$BASE_URL/v1/facility-risk?state=CA&min_magnitude=2.5&limit=3"
```

Envelope + facility:

```json
{
  "api_version": "1.0.0",
  "service": "supply-chain-hazard-radar",
  "endpoint": "facility_disruption_risk",
  "request_id": "e4891340f263",
  "generated_at": "2026-12-23T00:11:44Z",
  "as_of": "2026-12-23T00:00:00Z",
  "facility": {
    "name": null,
    "facility_id": null,
    "input_mode": "state",
    "state": "CA",
    "state_name": "California",
    "bounding_box": {
      "min_latitude": 32.53,
      "max_latitude": 42.01,
      "min_longitude": -124.48,
      "max_longitude": -114.13
    },
    "latitude": null,
    "longitude": null,
    "radius_km": null,
    "inferred_state": "CA"
  },
  "disruption_risk_score": 51,
  "risk_band": "moderate",
  "operational_action_code": "MONITOR",
  "operational_action": {
    "code": "MONITOR",
    "priority": "P3",
    "risk_band": "moderate",
    "label": "Monitor",
    "summary": "Elevated hazard signal near this facility — keep operating with an active watch and re-score on schedule.",
    "steps": [
      "Keep normal operations with an elevated watch; confirm emergency contacts and backup power.",
      "Track the active warnings and re-score every 6-12 hours with /v1/facility-risk.",
      "Pre-identify an alternate site or carrier in case conditions escalate."
    ],
    "review_within_hours": 12
  }
}
```

Components (auditable breakdown) + reasons + summary:

```json
{
  "components": {
    "weather_alert": {
      "points": 28,
      "max_points": 50,
      "active_alert_count": 65,
      "expired_alerts_excluded": 2,
      "hazard_categories": [
        "coastal_flood",
        "cold",
        "extreme_wind",
        "flood",
        "other",
        "winter_storm"
      ],
      "controlling_alert": {
        "alert_id": "urn:oid:2.49.0.1.840.0.01abf8eed76a314040fd8855113ef51e70ac2ee5.005.1",
        "event": "High Wind Warning",
        "hazard_category": "extreme_wind",
        "severity": "Severe",
        "urgency": "Expected",
        "certainty": "Likely",
        "status": "Actual",
        "message_type": "Update",
        "category": "Met",
        "area_desc": "Santa Ynez Mountains Eastern Range; Santa Barbara County Interior Mountains; Southern Ventura County Mountains; Western San Gabriel Mountains and Highway 14 Corridor; Eastern San Gabriel Mountains",
        "state_codes": [
          "CA"
        ],
        "sent": "2026-12-22T10:37:00-08:00",
        "effective": "2026-12-22T10:37:00-08:00",
        "onset": "2026-12-22T10:37:00-08:00",
        "expires": "2026-12-22T18:00:00-08:00",
        "ends": "2026-12-22T18:00:00-08:00",
        "headline": "High Wind Warning issued December 22 at 10:37AM PST until December 22 at 6:00PM PST by NWS Los Angeles/Oxnard CA",
        "instruction": "People are urged to secure loose objects that could be blown around or damaged by the wind.",
        "response": "Prepare",
        "sender_name": "NWS Los Angeles/Oxnard CA",
        "web": "http://www.weather.gov",
        "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.01abf8eed76a314040fd8855113ef51e70ac2ee5.005.1",
        "vtec": [
          "/O.CON.KLOX.HW.W.0014.000000T0000Z-261223T0200Z/"
        ],
        "geometry_type": null,
        "is_expired": false,
        "proximity_factor": 1.0,
        "alert_points": 28,
        "alert_score": {
          "points": 28,
          "components": {
            "severity_base": 40,
            "urgency_factor": 0.9,
            "certainty_factor": 0.9,
            "hazard_weight": 0.85,
            "proximity_factor": 1.0,
            "raw": 27.54,
            "capped": false
          },
          "reason": "High Wind Warning (Severe/Expected/Likely, category extreme_wind) -> 28 pts"
        },
        "match_basis": "state",
        "distance_km": null
      }
    },
    "earthquake": {
      "points": 13,
      "max_points": 40,
      "event_count": 16,
      "max_magnitude": 3.92,
      "nearest_distance_km": null,
      "proximity_basis": "state_bbox_factor_0.8",
      "controlling_event": {
        "event_id": "nc75480136",
        "magnitude": 3.92,
        "magnitude_type": "mw",
        "place": "8 km ESE of Lopez Point, CA",
        "title": "M 3.9 - 8 km ESE of Lopez Point, CA",
        "time_utc": "2026-12-18T12:49:37Z",
        "time_ms": 1797598177430,
        "updated_utc": "2026-12-19T23:24:20Z",
        "latitude": 35.9955,
        "longitude": -121.478666666667,
        "depth_km": 8.14,
        "tsunami": true,
        "pager_alert": "green",
        "significance": 275,
        "felt_reports": 113,
        "cdi": 3.4,
        "mmi": 4.034,
        "status": "reviewed",
        "url": "https://earthquake.usgs.gov/earthquakes/eventpage/nc75480136",
        "event_type": "earthquake",
        "distance_km": null,
        "proximity_factor": 0.8,
        "hours_since_event": 107.17,
        "earthquake_points": 13,
        "earthquake_score": {
          "points": 13,
          "components": {
            "magnitude_base": 14,
            "proximity_factor": 0.8,
            "recency_factor": 0.75,
            "raw": 8.4,
            "boost": 5,
            "boost_reasons": [
              "tsunami flag +5"
            ],
            "capped": false
          },
          "reason": "M 3.92 earthquake in area (107.17h ago) -> 13 pts"
        }
      }
    },
    "compound_hazard": {
      "points": 10,
      "max_points": 10,
      "raw_points": 15,
      "reasons": [
        "concurrent weather (28 pts) and seismic (13 pts) hazard +5",
        "multiple hazard categories active (coastal_flood, cold, extreme_wind, flood, other, winter_storm) +5",
        "26 Extreme/Severe alerts active +5"
      ]
    },
    "raw_total": 51,
    "capped": false
  },
  "reasons": [
    "High Wind Warning (Severe/Expected/Likely, category extreme_wind) -> 28 pts",
    "other active alerts: Coastal Flood Warning",
    "M 3.92 earthquake in area (107.17h ago) -> 13 pts",
    "concurrent weather (28 pts) and seismic (13 pts) hazard +5",
    "multiple hazard categories active (coastal_flood, cold, extreme_wind, flood, other, winter_storm) +5",
    "26 Extreme/Severe alerts active +5"
  ],
  "summary": {
    "disruption_risk_score": 51,
    "risk_band": "moderate",
    "operational_action_code": "MONITOR",
    "weather_component_points": 28,
    "earthquake_component_points": 13,
    "compound_hazard_points": 10,
    "raw_total": 51,
    "capped": false,
    "weather_alerts_affecting": 65,
    "weather_alerts_returned": 3,
    "weather_alerts_expired_excluded": 2,
    "highest_alert_points": 28,
    "weather_hazard_categories": [
      "coastal_flood",
      "cold",
      "extreme_wind",
      "flood",
      "other",
      "winter_storm"
    ],
    "earthquakes_in_area": 16,
    "earthquakes_returned": 3,
    "highest_earthquake_points": 13,
    "max_magnitude": 3.92,
    "nearest_earthquake_km": null,
    "highest_risk_alert_event": "High Wind Warning",
    "strongest_earthquake_place": "8 km ESE of Lopez Point, CA"
  }
}
```

Weather alerts (table):

| points | event | severity | urgency | certainty | category | match_basis | distance_km | expires |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | state | — | 2026-12-22T18:00:00-08:00 |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | state | — | 2026-12-22T18:00:00-08:00 |
| 23 | Coastal Flood Warning | Severe | Expected | Likely | coastal_flood | state | — | 2026-12-22T21:00:00-08:00 |

Top weather alert (full record):

```json
{
  "alert_id": "urn:oid:2.49.0.1.840.0.01abf8eed76a314040fd8855113ef51e70ac2ee5.005.1",
  "event": "High Wind Warning",
  "hazard_category": "extreme_wind",
  "severity": "Severe",
  "urgency": "Expected",
  "certainty": "Likely",
  "status": "Actual",
  "message_type": "Update",
  "category": "Met",
  "area_desc": "Santa Ynez Mountains Eastern Range; Santa Barbara County Interior Mountains; Southern Ventura County Mountains; Western San Gabriel Mountains and Highway 14 Corridor; Eastern San Gabriel Mountains",
  "state_codes": [
    "CA"
  ],
  "sent": "2026-12-22T10:37:00-08:00",
  "effective": "2026-12-22T10:37:00-08:00",
  "onset": "2026-12-22T10:37:00-08:00",
  "expires": "2026-12-22T18:00:00-08:00",
  "ends": "2026-12-22T18:00:00-08:00",
  "headline": "High Wind Warning issued December 22 at 10:37AM PST until December 22 at 6:00PM PST by NWS Los Angeles/Oxnard CA",
  "instruction": "People are urged to secure loose objects that could be blown around or damaged by the wind.",
  "response": "Prepare",
  "sender_name": "NWS Los Angeles/Oxnard CA",
  "web": "http://www.weather.gov",
  "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.01abf8eed76a314040fd8855113ef51e70ac2ee5.005.1",
  "vtec": [
    "/O.CON.KLOX.HW.W.0014.000000T0000Z-261223T0200Z/"
  ],
  "geometry_type": null,
  "is_expired": false,
  "proximity_factor": 1.0,
  "alert_points": 28,
  "alert_score": {
    "points": 28,
    "components": {
      "severity_base": 40,
      "urgency_factor": 0.9,
      "certainty_factor": 0.9,
      "hazard_weight": 0.85,
      "proximity_factor": 1.0,
      "raw": 27.54,
      "capped": false
    },
    "reason": "High Wind Warning (Severe/Expected/Likely, category extreme_wind) -> 28 pts"
  },
  "match_basis": "state",
  "distance_km": null
}
```

Earthquakes (table):

| points | magnitude | place | time_utc | distance_km | depth_km | tsunami | pager |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 13 | 3.92 | 8 km ESE of Lopez Point, CA | 2026-12-18T12:49:37Z | — | 8.14 | True | green |
| 11 | 3.76 | 3 km NE of San Ramon, CA | 2026-12-22T23:23:33Z | — | 9.14000034332275 | False | — |
| 8 | 3.82 | 7 km SSE of Parkfield, CA | 2026-12-19T16:23:17Z | — | 6.64 | False | — |

Top earthquake (full record):

```json
{
  "event_id": "nc75480136",
  "magnitude": 3.92,
  "magnitude_type": "mw",
  "place": "8 km ESE of Lopez Point, CA",
  "title": "M 3.9 - 8 km ESE of Lopez Point, CA",
  "time_utc": "2026-12-18T12:49:37Z",
  "time_ms": 1797598177430,
  "updated_utc": "2026-12-19T23:24:20Z",
  "latitude": 35.9955,
  "longitude": -121.478666666667,
  "depth_km": 8.14,
  "tsunami": true,
  "pager_alert": "green",
  "significance": 275,
  "felt_reports": 113,
  "cdi": 3.4,
  "mmi": 4.034,
  "status": "reviewed",
  "url": "https://earthquake.usgs.gov/earthquakes/eventpage/nc75480136",
  "event_type": "earthquake",
  "distance_km": null,
  "proximity_factor": 0.8,
  "hours_since_event": 107.17,
  "earthquake_points": 13,
  "earthquake_score": {
    "points": 13,
    "components": {
      "magnitude_base": 14,
      "proximity_factor": 0.8,
      "recency_factor": 0.75,
      "raw": 8.4,
      "boost": 5,
      "boost_reasons": [
        "tsunami flag +5"
      ],
      "capped": false
    },
    "reason": "M 3.92 earthquake in area (107.17h ago) -> 13 pts"
  }
}
```

Evidence (upstream queries):

```json
{
  "sources": [
    "api.weather.gov/alerts/active",
    "earthquake.usgs.gov/fdsnws/event/1/query"
  ],
  "queries": [
    {
      "source": "nws",
      "url": "https://api.weather.gov/alerts/active",
      "params": {
        "area": "CA",
        "status": "actual"
      }
    },
    {
      "source": "usgs",
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
      "params": {
        "format": "geojson",
        "starttime": "2026-12-16T00:00:00",
        "endtime": "2026-12-23T00:00:00",
        "minmagnitude": "2.5",
        "orderby": "time",
        "limit": "200",
        "eventtype": "earthquake",
        "minlatitude": "32.53",
        "maxlatitude": "42.01",
        "minlongitude": "-124.48",
        "maxlongitude": "-114.13"
      }
    }
  ],
  "api_requests": 1,
  "cache_hits": 1,
  "alerts_unique_retrieved": 67,
  "earthquakes_retrieved": 16,
  "earthquake_window": {
    "start": "2026-12-16T00:00:00Z",
    "end": "2026-12-23T00:00:00Z",
    "window_days": 7,
    "min_magnitude": 2.5
  },
  "nws_matching": {
    "mode": "state",
    "state": "CA"
  },
  "truncated": true,
  "upstream_earthquakes_metadata": {
    "generated": 1797984704000,
    "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=2.5&orderby=time&limit=200&eventtype=earthquake&minlatitude=32.53&maxlatitude=42.01&minlongitude=-124.48&maxlongitude=-114.13",
    "title": "USGS Earthquakes",
    "status": 200,
    "api": "2.8.4",
    "limit": 200,
    "offset": 1
  }
}
```

## 8. GET /v1/alerts?state=TX&limit=5 — active NWS alerts for Texas

```bash
curl -s "$BASE_URL/v1/alerts?state=TX&limit=5"
```

```json
{
  "query": {
    "input_mode": "state",
    "states": [
      "TX"
    ],
    "latitude": null,
    "longitude": null,
    "severity": null,
    "urgency": null,
    "certainty": null,
    "hazard_category": null,
    "event": null,
    "min_points": 0,
    "include_expired": false,
    "sort": "risk",
    "limit": 5,
    "include_geometry": false
  },
  "summary": {
    "alerts_matched": 41,
    "alerts_returned": 5,
    "alerts_retrieved": 41,
    "alerts_expired_excluded": 0,
    "highest_alert_points": 30,
    "severity_counts": {
      "Moderate": 28,
      "Severe": 9,
      "Extreme": 4
    },
    "urgency_counts": {
      "Expected": 35,
      "Future": 5,
      "Immediate": 1
    },
    "certainty_counts": {
      "Likely": 30,
      "Observed": 6,
      "Possible": 5
    },
    "hazard_category_counts": {
      "extreme_wind": 21,
      "dust": 6,
      "other": 5,
      "tornado": 4,
      "wildfire": 2,
      "cold": 1,
      "thunderstorm": 1,
      "winter_storm": 1
    },
    "state_codes": [
      "LA",
      "NM",
      "OK",
      "TX"
    ]
  },
  "evidence": {
    "sources": [
      "api.weather.gov/alerts/active"
    ],
    "queries": [
      {
        "source": "nws",
        "url": "https://api.weather.gov/alerts/active",
        "params": {
          "area": "TX",
          "status": "actual"
        }
      }
    ],
    "api_requests": 0,
    "cache_hits": 1,
    "alerts_retrieved": 41,
    "truncated": true
  }
}
```

| points | event | severity | urgency | certainty | category | area | expires |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | Severe Thunderstorm Warning | Severe | Immediate | Observed | thunderstorm | Comanche, OK; Cotton, OK; Grady, OK; Jefferson, OK; Stephens, OK; Archer, TX; Clay, TX | 2026-12-22T18:30:00-06:00 |
| 29 | Red Flag Warning | Severe | Expected | Likely | wildfire | La Salle; Webb | 2026-12-22T21:00:00-06:00 |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | Borden; Scurry; Howard; Mitchell | 2026-12-22T20:00:00-06:00 |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | Gaines; Dawson; Andrews; Martin; Loving; Winkler; Ector; Midland; Ward; Crane; Upton | 2026-12-22T20:00:00-06:00 |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | Yoakum; Terry; Lynn; Garza | 2026-12-22T20:00:00-06:00 |

Top alert (full record):

```json
{
  "alert_id": "urn:oid:2.49.0.1.840.0.7154c9b4408349c4c4f0ffa5d10755150c4517e1.002.1",
  "event": "Severe Thunderstorm Warning",
  "hazard_category": "thunderstorm",
  "severity": "Severe",
  "urgency": "Immediate",
  "certainty": "Observed",
  "status": "Actual",
  "message_type": "Update",
  "category": "Met",
  "area_desc": "Comanche, OK; Cotton, OK; Grady, OK; Jefferson, OK; Stephens, OK; Archer, TX; Clay, TX",
  "state_codes": [
    "OK",
    "TX"
  ],
  "sent": "2026-12-22T18:09:00-06:00",
  "effective": "2026-12-22T18:09:00-06:00",
  "onset": "2026-12-22T18:09:00-06:00",
  "expires": "2026-12-22T18:30:00-06:00",
  "ends": "2026-12-22T18:30:00-06:00",
  "headline": "Severe Thunderstorm Warning issued December 22 at 6:09PM CST until December 22 at 6:30PM CST by NWS Norman OK",
  "instruction": "Seek shelter inside a well-built structure and stay away from windows. These storms are capable of producing damaging winds and large hail. A Tornado Watch remains in effect until 900 PM CST for portions of Oklahoma and northern Texas.",
  "response": "Shelter",
  "sender_name": "NWS Norman OK",
  "web": "http://www.weather.gov",
  "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.7154c9b4408349c4c4f0ffa5d10755150c4517e1.002.1",
  "vtec": [
    "/O.CON.KOUN.SV.W.1092.000000T0000Z-261223T0030Z/"
  ],
  "geometry_type": "Polygon",
  "is_expired": false,
  "proximity_factor": 1.0,
  "alert_points": 30,
  "alert_score": {
    "points": 30,
    "components": {
      "severity_base": 40,
      "urgency_factor": 1.0,
      "certainty_factor": 1.0,
      "hazard_weight": 0.75,
      "proximity_factor": 1.0,
      "raw": 30.0,
      "capped": false
    },
    "reason": "Severe Thunderstorm Warning (Severe/Immediate/Observed, category thunderstorm) -> 30 pts"
  },
  "match_basis": "state",
  "distance_km": null
}
```

## 9. GET /v1/alerts?lat=37.7749&lon=-122.4194 — NWS point query

```bash
curl -s "$BASE_URL/v1/alerts?lat=37.7749&lon=-122.4194"
```

```json
{
  "query": {
    "input_mode": "coordinates",
    "states": null,
    "latitude": 37.7749,
    "longitude": -122.4194,
    "severity": null,
    "urgency": null,
    "certainty": null,
    "hazard_category": null,
    "event": null,
    "min_points": 0,
    "include_expired": false,
    "sort": "risk",
    "limit": 50,
    "include_geometry": false
  },
  "summary": {
    "alerts_matched": 3,
    "alerts_returned": 3,
    "alerts_retrieved": 3,
    "alerts_expired_excluded": 0,
    "highest_alert_points": 23,
    "severity_counts": {
      "Minor": 1,
      "Moderate": 1,
      "Severe": 1
    },
    "urgency_counts": {
      "Expected": 3
    },
    "certainty_counts": {
      "Likely": 3
    },
    "hazard_category_counts": {
      "coastal_flood": 3
    },
    "state_codes": [
      "CA"
    ]
  },
  "evidence": {
    "sources": [
      "api.weather.gov/alerts/active"
    ],
    "queries": [
      {
        "source": "nws",
        "url": "https://api.weather.gov/alerts/active",
        "params": {
          "point": "37.7749,-122.4194",
          "status": "actual"
        }
      }
    ],
    "api_requests": 0,
    "cache_hits": 1,
    "alerts_retrieved": 3,
    "truncated": false
  }
}
```

```json
{
  "alert_id": "urn:oid:2.49.0.1.840.0.436a493cf539c04f328c1eab03562aaa2c012980.001.1",
  "event": "Coastal Flood Warning",
  "hazard_category": "coastal_flood",
  "severity": "Severe",
  "urgency": "Expected",
  "certainty": "Likely",
  "status": "Actual",
  "message_type": "Update",
  "category": "Met",
  "area_desc": "San Francisco",
  "state_codes": [
    "CA"
  ],
  "sent": "2026-12-22T04:35:00-08:00",
  "effective": "2026-12-22T04:35:00-08:00",
  "onset": "2026-12-23T12:00:00-08:00",
  "expires": "2026-12-22T21:00:00-08:00",
  "ends": "2026-12-26T15:00:00-08:00",
  "headline": "Coastal Flood Warning issued December 22 at 4:35AM PST until December 26 at 3:00PM PST by NWS San Francisco CA",
  "instruction": "Take the necessary actions to protect flood-prone property. If travel is required, do not drive around barricades or through water of unknown depth. Stay off of jetties, piers, rocks, and other waterside infrastructure. Remain out of the water to avoid hazardous surf and NEVER turn your back on the ocean. Monitor local weather, surf and tide forecasts at www.weather.gov/mtr.",
  "response": "Avoid",
  "sender_name": "NWS San Francisco CA",
  "web": "http://www.weather.gov",
  "api_url": "https://api.weather.gov/alerts/urn:oid:2.49.0.1.840.0.436a493cf539c04f328c1eab03562aaa2c012980.001.1",
  "vtec": [
    "/O.CON.KMTR.CF.W.0003.261223T2000Z-261226T2300Z/"
  ],
  "geometry_type": null,
  "is_expired": false,
  "proximity_factor": 1.0,
  "alert_points": 23,
  "alert_score": {
    "points": 23,
    "components": {
      "severity_base": 40,
      "urgency_factor": 0.9,
      "certainty_factor": 0.9,
      "hazard_weight": 0.7,
      "proximity_factor": 1.0,
      "raw": 22.68,
      "capped": false
    },
    "reason": "Coastal Flood Warning (Severe/Expected/Likely, category coastal_flood) -> 23 pts"
  },
  "match_basis": "point",
  "distance_km": null
}
```

## 10. GET /v1/alerts?state=TX&severity=Extreme,Severe&hazard_category=tornado,thunderstorm,extreme_wind&limit=3 — filtered

```json
{
  "query": {
    "input_mode": "state",
    "states": [
      "TX"
    ],
    "latitude": null,
    "longitude": null,
    "severity": [
      "Extreme",
      "Severe"
    ],
    "urgency": null,
    "certainty": null,
    "hazard_category": [
      "tornado",
      "thunderstorm",
      "extreme_wind"
    ],
    "event": null,
    "min_points": 0,
    "include_expired": false,
    "sort": "risk",
    "limit": 3,
    "include_geometry": false
  },
  "summary": {
    "alerts_matched": 11,
    "alerts_returned": 3,
    "alerts_retrieved": 41,
    "alerts_expired_excluded": 0,
    "highest_alert_points": 30,
    "severity_counts": {
      "Severe": 7,
      "Extreme": 4
    },
    "urgency_counts": {
      "Expected": 6,
      "Future": 4,
      "Immediate": 1
    },
    "certainty_counts": {
      "Likely": 6,
      "Possible": 4,
      "Observed": 1
    },
    "hazard_category_counts": {
      "extreme_wind": 6,
      "tornado": 4,
      "thunderstorm": 1
    },
    "state_codes": [
      "LA",
      "NM",
      "OK",
      "TX"
    ]
  }
}
```

| points | event | severity | urgency | certainty | category | area |
| --- | --- | --- | --- | --- | --- | --- |
| 30 | Severe Thunderstorm Warning | Severe | Immediate | Observed | thunderstorm | Comanche, OK; Cotton, OK; Grady, OK; Jefferson, OK; Stephens, OK; Archer, TX; Clay, TX |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | Borden; Scurry; Howard; Mitchell |
| 28 | High Wind Warning | Severe | Expected | Likely | extreme_wind | Gaines; Dawson; Andrews; Martin; Loving; Winkler; Ector; Midland; Ward; Crane; Upton |

## 11. GET /v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7&limit=5 — California earthquakes

```bash
curl -s "$BASE_URL/v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7&limit=5"
```

```json
{
  "query": {
    "input_mode": "state",
    "latitude": null,
    "longitude": null,
    "radius_km": null,
    "state": "CA",
    "window_days": 7,
    "min_magnitude": 2.5,
    "sort": "risk",
    "limit": 5,
    "tsunami_only": false
  },
  "summary": {
    "earthquakes_matched": 16,
    "earthquakes_returned": 5,
    "earthquakes_retrieved": 16,
    "max_magnitude": 3.92,
    "mean_magnitude": 2.994,
    "magnitude_band_counts": {
      "<2.5": 0,
      "2.5-2.9": 11,
      "3.0-3.4": 2,
      "3.5-3.9": 3,
      "4.0-4.4": 0,
      "4.5-4.9": 0,
      "5.0-5.4": 0,
      "5.5-5.9": 0,
      "6.0+": 0
    },
    "tsunami_events": 1,
    "pager_alert_events": 1,
    "highest_earthquake_points": 13,
    "nearest_distance_km": null,
    "strongest_event_id": "nc75480136"
  },
  "evidence": {
    "sources": [
      "earthquake.usgs.gov/fdsnws/event/1/query"
    ],
    "queries": [
      {
        "source": "usgs",
        "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
        "params": {
          "format": "geojson",
          "starttime": "2026-12-16T00:00:00",
          "endtime": "2026-12-23T00:00:00",
          "minmagnitude": "2.5",
          "orderby": "time",
          "limit": "200",
          "eventtype": "earthquake",
          "minlatitude": "32.53",
          "maxlatitude": "42.01",
          "minlongitude": "-124.48",
          "maxlongitude": "-114.13"
        }
      }
    ],
    "api_requests": 0,
    "cache_hits": 1,
    "earthquakes_retrieved": 16,
    "truncated": true,
    "window": {
      "start": "2026-12-16T00:00:00Z",
      "end": "2026-12-23T00:00:00Z",
      "window_days": 7,
      "min_magnitude": 2.5
    },
    "upstream_metadata": {
      "generated": 1797984704000,
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=2.5&orderby=time&limit=200&eventtype=earthquake&minlatitude=32.53&maxlatitude=42.01&minlongitude=-124.48&maxlongitude=-114.13",
      "title": "USGS Earthquakes",
      "status": 200,
      "api": "2.8.4",
      "limit": 200,
      "offset": 1
    }
  }
}
```

| points | magnitude | place | time_utc | depth_km | tsunami | pager |
| --- | --- | --- | --- | --- | --- | --- |
| 13 | 3.92 | 8 km ESE of Lopez Point, CA | 2026-12-18T12:49:37Z | 8.14 | True | green |
| 11 | 3.76 | 3 km NE of San Ramon, CA | 2026-12-22T23:23:33Z | 9.14000034332275 | False | — |
| 8 | 3.82 | 7 km SSE of Parkfield, CA | 2026-12-19T16:23:17Z | 6.64 | False | — |
| 6 | 3.44 | 6 km ENE of Simi Valley, CA | 2026-12-19T10:34:09Z | 9.45 | False | — |
| 6 | 3.19 | 34 km SE of Mina, Nevada | 2026-12-18T20:57:35Z | 8.0479 | False | — |

Top earthquake (full record):

```json
{
  "event_id": "nc75480136",
  "magnitude": 3.92,
  "magnitude_type": "mw",
  "place": "8 km ESE of Lopez Point, CA",
  "title": "M 3.9 - 8 km ESE of Lopez Point, CA",
  "time_utc": "2026-12-18T12:49:37Z",
  "time_ms": 1797598177430,
  "updated_utc": "2026-12-19T23:24:20Z",
  "latitude": 35.9955,
  "longitude": -121.478666666667,
  "depth_km": 8.14,
  "tsunami": true,
  "pager_alert": "green",
  "significance": 275,
  "felt_reports": 113,
  "cdi": 3.4,
  "mmi": 4.034,
  "status": "reviewed",
  "url": "https://earthquake.usgs.gov/earthquakes/eventpage/nc75480136",
  "event_type": "earthquake",
  "distance_km": null,
  "proximity_factor": 0.8,
  "hours_since_event": 107.17,
  "earthquake_points": 13,
  "earthquake_score": {
    "points": 13,
    "components": {
      "magnitude_base": 14,
      "proximity_factor": 0.8,
      "recency_factor": 0.75,
      "raw": 8.4,
      "boost": 5,
      "boost_reasons": [
        "tsunami flag +5"
      ],
      "capped": false
    },
    "reason": "M 3.92 earthquake in area (107.17h ago) -> 13 pts"
  }
}
```

## 12. GET /v1/earthquakes?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5 — earthquakes near San Francisco

```bash
curl -s "$BASE_URL/v1/earthquakes?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5"
```

```json
{
  "query": {
    "input_mode": "coordinates",
    "latitude": 37.7749,
    "longitude": -122.4194,
    "radius_km": 200.0,
    "state": null,
    "window_days": 7,
    "min_magnitude": 2.5,
    "sort": "risk",
    "limit": 5,
    "tsunami_only": false
  },
  "summary": {
    "earthquakes_matched": 5,
    "earthquakes_returned": 5,
    "earthquakes_retrieved": 5,
    "max_magnitude": 3.76,
    "mean_magnitude": 2.948,
    "magnitude_band_counts": {
      "<2.5": 0,
      "2.5-2.9": 4,
      "3.0-3.4": 0,
      "3.5-3.9": 1,
      "4.0-4.4": 0,
      "4.5-4.9": 0,
      "5.0-5.4": 0,
      "5.5-5.9": 0,
      "6.0+": 0
    },
    "tsunami_events": 0,
    "pager_alert_events": 0,
    "highest_earthquake_points": 13,
    "nearest_distance_km": 41.0,
    "strongest_event_id": "nc75482216"
  },
  "evidence": {
    "sources": [
      "earthquake.usgs.gov/fdsnws/event/1/query"
    ],
    "queries": [
      {
        "source": "usgs",
        "url": "https://earthquake.usgs.gov/fdsnws/event/1/query",
        "params": {
          "format": "geojson",
          "starttime": "2026-12-16T00:00:00",
          "endtime": "2026-12-23T00:00:00",
          "minmagnitude": "2.5",
          "orderby": "time",
          "limit": "200",
          "eventtype": "earthquake",
          "latitude": "37.7749",
          "longitude": "-122.4194",
          "maxradiuskm": "200"
        }
      }
    ],
    "api_requests": 0,
    "cache_hits": 1,
    "earthquakes_retrieved": 5,
    "truncated": false,
    "window": {
      "start": "2026-12-16T00:00:00Z",
      "end": "2026-12-23T00:00:00Z",
      "window_days": 7,
      "min_magnitude": 2.5
    },
    "upstream_metadata": {
      "generated": 1797984703000,
      "url": "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime=2026-12-16T00%3A00%3A00&endtime=2026-12-23T00%3A00%3A00&minmagnitude=2.5&orderby=time&limit=200&eventtype=earthquake&latitude=37.7749&longitude=-122.4194&maxradiuskm=200",
      "title": "USGS Earthquakes",
      "status": 200,
      "api": "2.8.4",
      "limit": 200,
      "offset": 1
    }
  }
}
```

| points | magnitude | place | distance_km | depth_km | time_utc |
| --- | --- | --- | --- | --- | --- |
| 13 | 3.76 | 3 km NE of San Ramon, CA | 41.0 | 9.14000034332275 | 2026-12-22T23:23:33Z |
| 6 | 2.65 | 3 km NE of San Ramon, CA | 41.4 | 7.73999977111816 | 2026-12-22T19:56:35Z |
| 3 | 2.9 | 11 km SSW of Tres Pinos, CA | 151.9 | 5.15999984741211 | 2026-12-20T15:15:31Z |
| 3 | 2.77 | 9 km NE of Gilroy, CA | 113.9 | 3.59999990463257 | 2026-12-18T16:36:57Z |
| 3 | 2.66 | 7 km NW of The Geysers, CA | 121.9 | 2.0 | 2026-12-17T04:50:37Z |

Full record of the top event:

```json
{
  "event_id": "nc75482216",
  "magnitude": 3.76,
  "magnitude_type": "mw",
  "place": "3 km NE of San Ramon, CA",
  "title": "M 3.8 - 3 km NE of San Ramon, CA",
  "time_utc": "2026-12-22T23:23:33Z",
  "time_ms": 1797981813440,
  "updated_utc": "2026-12-23T00:09:01Z",
  "latitude": 37.7931671142578,
  "longitude": -121.953330993652,
  "depth_km": 9.14000034332275,
  "tsunami": false,
  "pager_alert": null,
  "significance": 512,
  "felt_reports": 775,
  "cdi": 3.8,
  "mmi": 3.752,
  "status": "reviewed",
  "url": "https://earthquake.usgs.gov/earthquakes/eventpage/nc75482216",
  "event_type": "earthquake",
  "distance_km": 41.0,
  "proximity_factor": 0.942,
  "hours_since_event": 0.61,
  "earthquake_points": 13,
  "earthquake_score": {
    "points": 13,
    "components": {
      "magnitude_base": 14,
      "proximity_factor": 0.942,
      "recency_factor": 1.0,
      "raw": 13.188,
      "boost": 0,
      "boost_reasons": [],
      "capped": false
    },
    "reason": "M 3.76 earthquake 41.0 km away (0.61h ago) -> 13 pts"
  }
}
```

## 13. Error responses

`GET /v1/facility-risk` with no location → HTTP 422:

```json
{
  "detail": "Provide a facility location: state (e.g. TX) or both lat and lon."
}
```

`GET /v1/facility-risk?lat=29.7&lon=-95.3&state=TX` (both modes) → HTTP 422:

```json
{
  "detail": "Provide either state or lat+lon, not both."
}
```

`GET /v1/facility-risk?state=ZZ` (unknown state code) → HTTP 422:

```json
{
  "detail": "Unknown state code 'ZZ'. Use a 2-letter US state/territory code (e.g. TX, CA, FL, DC, PR)."
}
```

`GET /v1/facility-risk?state=TX&radius_km=1000` (out of range) → HTTP 422:

```json
{
  "detail": [
    {
      "type": "less_than_equal",
      "loc": [
        "query",
        "radius_km"
      ],
      "msg": "Input should be less than or equal to 500",
      "input": "1000",
      "ctx": {
        "le": 500.0
      }
    }
  ]
}
```

`GET /v1/alerts?state=TX&severity=NOPE` → HTTP 422:

```json
{
  "detail": "Unknown severity value 'NOPE'. Allowed: Extreme, Severe, Moderate, Minor, Unknown."
}
```

`GET /v1/earthquakes?state=CA&sort=nope` → HTTP 422:

```json
{
  "detail": "Unknown sort value 'nope'. Allowed: risk, time, magnitude."
}
```

Validation failures return HTTP **422** (`detail` string or Pydantic error list); when `RAPIDAPI_PROXY_SECRET` is configured, a missing/invalid `X-RapidAPI-Proxy-Secret` returns **401**; if USGS or NWS is unavailable (HTTP 5xx/429 after retries) the API returns **503**; a query the upstream rejects (HTTP 400) is surfaced as **422**.

## 14. Reproduce

```bash
cd monetization_2500/rapidapi-09-supply-chain-hazards
python3 -m pytest -q                  # mocked + live tests
python3 -m pytest -q -m 'not live'    # mocked only (offline)
uvicorn app.main:app --reload --port 8000
curl -s http://127.0.0.1:8000/health
curl -s "http://127.0.0.1:8000/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5"
curl -s "http://127.0.0.1:8000/v1/facility-risk?state=TX"
curl -s "http://127.0.0.1:8000/v1/alerts?state=TX&limit=5"
curl -s "http://127.0.0.1:8000/v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7"
python3 scripts/build_docs.py        # docs/openapi.json + docs/SAMPLE_OUTPUT.md 재생성
python3 scripts/capture_fixtures.py  # tests/fixtures 재캡처 (선택)
```
