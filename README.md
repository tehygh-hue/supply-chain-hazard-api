# US Supply-Chain Disruption & Hazard Alert API

**Track 3 — 해외 마이크로 B2B·개발자용 유료 API (RapidAPI / API.market / Zyla) 9호 실물.**

공식 무인증 **USGS Earthquake API**(`earthquake.usgs.gov/fdsnws/event/1/query`)와 **NWS / NOAA Active Alerts API**
(`api.weather.gov/alerts/active`, 선언적 `User-Agent` 헤더)를 통합해 물류·공장·데이터센터·창고·매장 좌표
(`lat`/`lon` + `radius_km`) 또는 주 코드(`state`) 기준 **`disruption_risk_score`(0~100)** 와
**`operational_action`**(`HALT_DISPATCH` · `REROUTE_AND_PREPARE` · `MONITOR` · `NORMAL`)을 반환하는
공급망 재난 리스크 의사결정 API. AI 에이전트(MCP)·공급망 ERP·n8n 봇이 바로 분기할 수 있는 정형 JSON을 제공한다.

> Informational only — not safety, legal or financial advice. Independent tool, not affiliated with USGS, NOAA or the National Weather Service.

## 라이브 서비스 · 배포 상태 (2026-12-25)

| 항목 | 값 |
| --- | --- |
| Base URL | https://supply-chain-hazard-api.onrender.com |
| 헬스 체크 | https://supply-chain-hazard-api.onrender.com/health — HTTP 200 `{"status":"ok", ...}` (2026-12-25 실측) |
| 문서 / OpenAPI | https://supply-chain-hazard-api.onrender.com/docs · https://supply-chain-hazard-api.onrender.com/openapi.json (저장소 `docs/openapi.json`이 정본 · 2026-12-25 갱신, 다음 Render 배포 후 라이브 `/openapi.json`에 반영) |
| API.market | https://api.market/store/workflowrefugee/supply-chain-hazard — **In Review** (2026-12-24 재제출 · 승인 전에는 404) |
| MCP 엔드포인트 | https://prod.api.market/api/mcp/workflowrefugee/supply-chain-hazard (API.market 승인 후 활성) |
| 카탈로그(허브) | https://tehygh-hue.github.io/b2b-api-mcp-hub/#supply-chain-hazard |

### 빠른 실행 (라이브)

```bash
curl -s "https://supply-chain-hazard-api.onrender.com/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5&name=SF%20DC-01"
```

위 Render URL로 직접 호출하면 인증 헤더 없이 동작한다(2026-12-25 실측). API.market 게이트웨이 경유 시에는 API.market 대시보드가 알려준 인증 헤더를 붙인다.

### 요금제 (API.market, 2026-12-24 기준)

| 플랜 | 가격 | 호출 한도 | 초과 처리 | 대상 |
| --- | --- | --- | --- | --- |
| **Free trial** | $0 | 50 calls / 7일 | HARD — 초과 호출 없음 | 평가용, 엔드포인트 5개 전부 |
| **Pro** | $19 / mo | 1,000 calls / mo | HARD | Ops dashboards, daily facility polling, Slack bots, n8n |
| **Ultra** | $49 / mo | 5,000 calls / mo | HARD | Multi-site monitoring, ERP automation, agent workflows, every 30 min |

RapidAPI 리스팅 초안(`RAPIDAPI_LISTING.md`)의 사다리는 별도다: Free 20/mo · Pro $19/mo 1,000 · Ultra $49/mo 5,000 (아직 미제출).

## 엔드포인트

| Method | Path | operationId (MCP 툴명) | 설명 |
| --- | --- | --- | --- |
| GET | `/health` | `health_check` | 헬스 체크 |
| GET | `/`, `/openapi.json`, `/docs` | `service_index` / — | 서비스 인덱스(+스코어링 모델·52개 주) / OpenAPI 3.1 스키마 / Swagger UI |
| GET | `/v1/facility-risk` | `facility_disruption_risk` | 시설 좌표+반경 또는 주 코드 → `disruption_risk_score`(0~100) + `operational_action` |
| GET | `/v1/alerts` | `active_hazard_alerts` | 주 또는 지점 기준 활성 NWS/NOAA 경보 + `alert_points`(0~50) |
| GET | `/v1/earthquakes` | `recent_earthquakes` | 반경 또는 주 bbox 최근 USGS 지진 + 거리·`earthquake_points`(0~40) |

모든 비즈니스 엔드포인트는 **GET + 쿼리 파라미터**(평문 JSON 응답). 모든 응답은 공통 봉투:
`api_version`, `service`, `endpoint`, `request_id`, `generated_at`, `as_of`, 결과 페이로드, `evidence`, `disclaimer`.

### `GET /v1/facility-risk` 주요 파라미터

| 파라미터 | 기본 | 설명 |
| --- | --- | --- |
| `lat` / `lon` | — | 시설 위·경도(WGS84). 둘 다 줘야 함. `state`와 동시 지정 불가(422) |
| `state` | — | 2자리 주/령 코드(`TX`, `CA`, `FL`, `DC`, `PR` …). 좌표 대신 주 단위 스크리닝 |
| `radius_km` | 100 | 좌표 모드 반경(1~500 km). 지진·폴리곤 경보 공간 스캔에 사용 |
| `window_days` | 7 | USGS 지진 조회 기간(1~30일) |
| `min_magnitude` | 3.0 | 최소 규모(0~9) |
| `limit` | 20 | `weather_alerts[]`·`earthquakes[]` 각각 최대 반환 수(1~100) |
| `name` / `facility_id` | — | 선택 라벨·식별자 에코 |
| `as_of` | 지금(UTC) | 기준 시각(ISO 8601, 예: `2026-12-23T00:00:00Z` 또는 `2026-12-23`). 경보 만료·지진 최신성 계산 고정 |

위치 모드:
- **좌표 모드**: NWS 권위 있는 `point` 쿼리(`alerts/active?point=lat,lon`)로 지점에 영향을 주는 모든 경보(폴리곤 없는
  존 기반 경보 포함)를 가져오고, 반경 내 후보 주들의 **폴리곤 경보**(토네이도·뇌우·돌발홍수 등)를 추가로 거리 계산해 포함.
- **주 모드**: 해당 주의 모든 활성 NWS 경보 + 주 bbox 안의 USGS 지진(주 단위 지진 근접 계수 0.8 고정). 스크리닝용.

응답 핵심 필드:
- `disruption_risk_score` (0~100), `risk_band` (`critical`·`high`·`moderate`·`low`), `operational_action_code`
- `operational_action{code, priority, risk_band, label, summary, steps[], review_within_hours}`
- `components.weather_alert{points, active_alert_count, hazard_categories, controlling_alert}`,
  `components.earthquake{points, event_count, max_magnitude, nearest_distance_km, proximity_basis, controlling_event}`,
  `components.compound_hazard{points, reasons[]}`, `raw_total`, `capped`
- `reasons[]`, `weather_alerts[]`(경보 점수순, `match_basis`=`point`/`polygon_within_radius`/`state`, `distance_km`),
  `earthquakes[]`(위험 점수순, `distance_km`, `hours_since_event`), `summary`, `evidence`

### `GET /v1/alerts` 파라미터

| 파라미터 | 기본 | 설명 |
| --- | --- | --- |
| `state` | — | 2자리 주 코드, 쉼표로 최대 5개(`CA,NV`). 또는 `lat`+`lon` 지점 쿼리 |
| `lat` / `lon` | — | NWS point 쿼리 지점 |
| `severity` / `urgency` / `certainty` | — | 쉼표 다중 필터: `Extreme,Severe,Moderate,Minor,Unknown` / `Immediate,Expected,Future,Past,Unknown` / `Observed,Likely,Possible,Unlikely,Unknown` |
| `hazard_category` | — | 쉼표 다중: `hurricane, tornado, flood, wildfire, winter_storm, extreme_wind, extreme_heat, thunderstorm, coastal_flood, dust, cold, marine, rip_current, other` |
| `event` | — | 이벤트명 대소문자 무시 부분 문자열(`Flood`) |
| `min_points` | 0 | `alert_points` 하한(0~50) |
| `include_expired` | false | `expires <= as_of` 만료 경보 포함 여부 |
| `sort` | `risk` | `risk`(점수 내림차순) · `time`(최근 발송순) |
| `limit` | 50 | 반환 수(1~200) |
| `include_geometry` | false | 원본 GeoJSON 폴리곤 포함 여부 |

응답: `summary`(건수·최고 점수·severity/urgency/certainty/hazard_category별 카운트·`state_codes`), `alerts[]`
(`alert_id`, `event`, `hazard_category`, `severity`, `urgency`, `certainty`, `area_desc`, `state_codes`, `expires`,
`headline`, `instruction`, `api_url`, `alert_points`, `alert_score.components`), `evidence`.

### `GET /v1/earthquakes` 파라미터

| 파라미터 | 기본 | 설명 |
| --- | --- | --- |
| `lat` / `lon` / `radius_km` | — / — / 100 | 좌표 반경 쿼리(1~500 km) |
| `state` | — | 2자리 주 코드 bbox 쿼리(좌표 대신) |
| `window_days` | 7 | 조회 기간(1~30일) |
| `min_magnitude` | 3.0 | 최소 규모(0~9) |
| `tsunami_only` | false | 쓰나미 플래그 이벤트만 |
| `sort` | `risk` | `risk` · `time` · `magnitude` |
| `limit` | 50 | 반환 수(1~200) |
| `as_of` | 지금(UTC) | 기준 시각 |

응답: `summary`(규모 밴드·쓰나미/PAGER 건수·최고 점수·최근접 거리), `earthquakes[]`(`event_id`, `magnitude`,
`magnitude_type`, `place`, `time_utc`, `depth_km`, `latitude`, `longitude`, `tsunami`, `pager_alert`, `url`,
`distance_km`, `hours_since_event`, `earthquake_points`, `earthquake_score.components`), `evidence`.

## `disruption_risk_score` 산출 로직 (v1.0, 결정적·감사 가능)

```
disruption_risk_score = min(100, weather_alert_points + earthquake_points + compound_hazard_points)

weather_alert_points (0-50) = 시설에 영향 주는 활성 NWS 경보 alert_points의 최댓값
  alert_points = min(50, round_half_up(severity_base × urgency_factor × certainty_factor × hazard_weight × proximity_factor))
  severity_base     Extreme 50 · Severe 40 · Moderate 28 · Minor 16 · Unknown 10
  urgency_factor    Immediate 1.0 · Expected 0.9 · Future 0.75 · Past 0.4 · Unknown 0.6
  certainty_factor  Observed 1.0 · Likely 0.9 · Possible 0.75 · Unlikely 0.5 · Unknown 0.5
  hazard_weight     hurricane/tornado 1.0 · flood 0.95 · wildfire 0.9 · winter_storm/extreme_wind 0.85 ·
                    extreme_heat/thunderstorm 0.75 · coastal_flood 0.7 · dust 0.65 · cold 0.55 ·
                    marine 0.5 · other 0.5 · rip_current 0.3
  proximity_factor  point/state 1.0 · polygon_within_radius: 1 - 0.5 × distance_km / radius_km (지점 1.0 → 반경 경계 0.5)

earthquake_points (0-40) = 반경/주 bbox 안·기간 내 USGS 지진 event_points의 최댓값
  event_points = min(40, round_half_up(magnitude_base × proximity_factor × recency_factor) + boost)
  magnitude_base    <2.5 0 · 2.5–2.9 6 · 3.0–3.4 10 · 3.5–3.9 14 · 4.0–4.4 20 · 4.5–4.9 26 ·
                    5.0–5.4 32 · 5.5–5.9 36 · 6.0+ 40
  proximity_factor  좌표: 반경의 10% 안 1.0 → 반경 경계 0.5로 선형 감쇠 · 주 모드: 0.8 고정
  recency_factor    ≤24h 1.0 · ≤72h 0.9 · ≤168h 0.75 · ≤336h 0.6 · ≤720h 0.45 · 그 이상 0.3
  boost             max(쓰나미 5, USGS PAGER yellow 2 / orange 4 / red 5)

compound_hazard_points (0-10)
  +5 기상(≥20)과 지진(≥10) 동시
  +5 alert_points ≥8인 기상 위험 범주 2개 이상
  +5 Extreme/Severe 경보(≥16점) 2개 이상
  합계 10점 상한

밴드/조치:
  80-100 critical  HALT_DISPATCH        P1  review 1h
  55-79  high      REROUTE_AND_PREPARE  P2  review 4h
  25-54  moderate  MONITOR              P3  review 12h
  0-24   low       NORMAL               P4  review 24h
```

예 (2026-12-23 라이브, `as_of=2026-12-23T00:00:00Z`):
- San Francisco(37.7749, -122.4194, r=200km, min M2.5): Coastal Flood Warning 23 + M3.76 San Ramon 41km 13 +
  복합 10(기상+지진 5, 범주 2개 5) = **46 (moderate, MONITOR)**
- Houston(29.7604, -95.3698, r=100km): Tornado Watch(Extreme/Future/Possible) 28 + 지진 0 + 복합 0 = **28 (moderate, MONITOR)**
- Denver(39.7392, -104.9903, r=100km): 경보 0 · 지진 0 = **0 (low, NORMAL)**
- Texas 주 스크리닝: Severe Thunderstorm Warning 30 + M3.6 8 + 복합 10 = **48 (moderate, MONITOR)**
- California 주 스크리닝(min M2.5): High Wind Warning 28 + M3.92 tsunami 13 + 복합 10 = **51 (moderate, MONITOR)**

## 업스트림 쿼리

```
GET https://api.weather.gov/alerts/active?point=37.7749,-122.4194&status=actual     # 좌표 모드 지점
GET https://api.weather.gov/alerts/active?area=CA&status=actual                      # 좌표 모드 반경 스캔(후보 주) · 주 모드
GET https://api.weather.gov/alerts/active?area=CA,NV? (주는 각각 별도 호출)            # /v1/alerts 다중 주
GET https://earthquake.usgs.gov/fdsnws/event/1/query
  ?format=geojson&starttime=2026-12-16T00:00:00&endtime=2026-12-23T00:00:00
  &minmagnitude=2.5&orderby=time&limit=200&eventtype=earthquake
  &latitude=37.7749&longitude=-122.4194&maxradiuskm=200          # 좌표 모드
  (또는 minlatitude/maxlatitude/minlongitude/maxlongitude)         # 주 모드 bbox
```

- NWS에는 선언적 `User-Agent`(`supply-chain-hazard-api/1.0 (https://api.market)`, `API_USER_AGENT`로 변경 가능)를
  모든 요청에 전송한다. USGS·NWS 모두 무인증·무료.
- 업스트림 응답은 5분 인프로세스 캐시(`CACHE_TTL_SECONDS`). 재시도 3회(429/5xx/네트워크), 400은 422로 변환.

## 로컬 실행

```bash
cd monetization_2500/rapidapi-09-supply-chain-hazards
pip install -r requirements-dev.txt
python3 -m pytest -q                 # 163건 (모의 157 + 라이브 6)
python3 -m pytest -q -m "not live"   # 오프라인 (실제 USGS/NWS 응답 픽스처 재생)
uvicorn app.main:app --reload --port 8000
# http://127.0.0.1:8000/docs
curl -s "http://127.0.0.1:8000/v1/facility-risk?lat=37.7749&lon=-122.4194&radius_km=200&min_magnitude=2.5"
curl -s "http://127.0.0.1:8000/v1/facility-risk?state=TX"
curl -s "http://127.0.0.1:8000/v1/alerts?state=TX&limit=5"
curl -s "http://127.0.0.1:8000/v1/earthquakes?state=CA&min_magnitude=2.5&window_days=7"
python3 scripts/build_docs.py        # docs/openapi.json + docs/SAMPLE_OUTPUT.md 재생성 (전체 pytest + 라이브 캡처)
python3 scripts/capture_fixtures.py  # tests/fixtures 재캡처 (선택)
```

## 배포 (무료)

### Render

저장소 루트에 `render.yaml` 포함 (service name `supply-chain-hazard-api`, free, singapore).
Render → New → Blueprint → 이 저장소 선택:

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Health: `/health`
- 무료 플랜: 15분 유휴 후 슬립, 첫 요청 ~30–60초 콜드스타트.

### Docker

```bash
docker build -t supply-chain-hazard-api .
docker run -p 8000:8000 -e PORT=8000 supply-chain-hazard-api
```

### 환경변수

| 변수 | 설명 |
| --- | --- |
| `RAPIDAPI_PROXY_SECRET` | (선택) 설정하면 비즈니스 엔드포인트에 `X-RapidAPI-Proxy-Secret` 헤더 필수. RapidAPI Secret Headers와 동일 값. 미설정 시 비활성. `/health`·`/`는 항상 공개. |
| `CACHE_TTL_SECONDS` | (선택) USGS/NWS 응답 인프로세스 캐시 TTL(초), 기본 300. 0이면 비활성. |
| `API_USER_AGENT` | (선택) api.weather.gov에 보내는 선언적 User-Agent, 기본 `supply-chain-hazard-api/1.0 (https://api.market)` |

## 마켓플레이스 등록

- **RapidAPI** (제출 전 초안): `RAPIDAPI_LISTING.md` + `docs/openapi.json` 업로드 (Free 20/mo · Pro $19/mo 1,000 · Ultra $49/mo 5,000)
- **API.market** (**In Review**, 2026-12-24 재제출): `API_MARKET_LISTING.md` + `docs/openapi.json` (operationId 고정 → MCP 툴 자동 생성, 20% 수수료·당일 정산)
- **Zyla**: 같은 `docs/openapi.json` 사용
- **MCP 툴 설명·에이전트 분기 가이드**: `docs/MCP_TOOLS.md`

## 소스·한계 (정직 고지)

- 소스: USGS Earthquake API(`earthquake.usgs.gov`) + NWS/NOAA Active Alerts API(`api.weather.gov`) — 둘 다 공식·무인증·무료.
  로그인·쿠키·HTML 스크레이핑 없음. 상태 저장 없음(무상태), 업스트림 응답만 5분 인프로세스 캐시.
- **안전·법률·재무 자문이 아니다.** 현지 재난 당국 지침과 NWS 원문 경보(`api_url`, `headline`, `instruction`),
  USGS 이벤트 페이지(`url`)를 따를 것.
- **NWS 존 기반 경보(GeoJSON 폴리곤 없음)** 는 좌표 모드의 정확한 `point` 쿼리에서만 공간 매칭된다. 반경 확장은
  폴리곤이 있는 경보(뇌우·토네이도·돌발홍수 등)를 후보 주별로 거리 계산해 포함한다. 즉 반경 안이라도 타 지점의
  존 경보는 포함되지 않을 수 있다.
- **주 모드** = 주 bbox 근사 + 지진 근접 계수 0.8 고정(스크리닝). 시설 단위 정밀도는 좌표 모드를 쓸 것.
  국경·해안 인근의 `inferred_state`는 근사치.
- 지진은 `window_days`(기본 7, 최대 30)·`min_magnitude`(기본 3.0) 필터, 쿼리당 최신 200건 조회. 점수는 합계가
  아니라 최고 점수 이벤트 기준. `as_of`를 고정하면 결과를 재현할 수 있다.
- 경보 만료(`expires <= as_of`)는 점수·목록에서 제외하고 `summary.weather_alerts_expired_excluded`로 센다.
  `/v1/alerts`는 `include_expired=true`로 포함 가능.

## 구조

```
app/main.py             FastAPI 앱, 쿼리 파라미터 정의, 봉투, 선택적 프록시 시크릿 가드
app/hazards.py          NWS 경보·USGS 지진 정규화, alert_points·earthquake_points·복합 위험·disruption_risk_score,
                        operational_action 매핑, 주 bbox·지오 유틸, 3개 엔드포인트 오케스트레이션
app/sources.py          USGS/NWS 클라이언트(캐시·재시도) + TTL 캐시
tests/test_api.py       pytest 163건 (모의 157 + 라이브 6)
tests/fixtures/         실제 USGS/NWS 응답 캡처 (NWS point SF/Houston/Denver, area CA/TX 샘플 20,
                        USGS radius SF/Houston/Denver, state CA/TX)
docs/openapi.json       정적 OpenAPI 3.1 스키마 (3곳 마켓 공용)
docs/SAMPLE_OUTPUT.md   실제 라이브 요청/응답 JSON + pytest 결과
docs/MCP_TOOLS.md       MCP 툴 설명 오버라이드·입력 스키마·에이전트 분기 계약
scripts/build_docs.py   docs 재생성 스크립트
scripts/capture_fixtures.py  테스트 픽스처 재캡처 스크립트
render.yaml / Dockerfile / requirements.txt / pytest.ini
```
