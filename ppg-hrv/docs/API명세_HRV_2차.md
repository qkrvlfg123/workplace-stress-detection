# 2차 PPG(HRV) 측정 API 명세서

> 손가락 PPG(HRV) 스트레스 측정 서버의 **HTTP API 계약**. 백엔드가 이 문서만 보고 구현·배포 가능.
> 구현 코드: `server/server_rds.py` (FastAPI) · 모델: `model/ppg_stress_base_maus_60s.pkl` (v5, 4피처·60초)
> 폰은 원파형만 보내고 **계산·판정·저장은 전부 서버.**
>
> **경로 접두어:** 백엔드 API 규칙상 모든 엔드포인트에 **`/v1/`** 접두어가 붙습니다 (예: `POST /v1/measure`). 아래 예시는 논리 경로로 쓰되, 실제 배포는 `/v1/…`. (측정웹은 서버 주소 확정 시 경로까지 내가 맞춥니다)
> **배포:** 도메인 구매 불필요 — **Render 등 무료 HTTPS 호스팅**이면 충분. 호스팅이 발급한 주소(`<PPG_SERVER_URL>`)만 공유하면 측정웹에 연결.
>
> 이 문서의 `<S3_BUCKET>`·`<PPG_SERVER_URL>`·`<MEASURE_WEB_URL>`은 자리표시자. **실제 값은 환경변수로 주입합니다**(`PPG_S3_BUCKET`·`ALLOWED_ORIGIN`, 측정웹은 `window.PPG_SERVER_URL`). `CP-0A1B2C3D`은 회원번호 예시.

---

## 1. 엔드포인트 요약

| Method | Path | 설명 |
| --- | --- | --- |
| **POST** | `/v1/measure` | 원파형 → HRV 계산 → 판정(저/관찰/고) → RDS·S3 저장 → 결과 반환 |
| **GET** | `/v1/latest` | 최신 측정 결과 조회 (앱 완료 감지 — **폴링** 방식) |
| **GET** | `/v1/events` | 측정 완료 **실시간 푸시** (SSE — 새로고침 없이, 추천) |
| GET | `/v1/health` | 모델·DB·S3 상태 |
| GET | `/v1/docs` | Swagger UI (자동 생성) |

> **완료 감지는 `/latest`(폴링) 또는 `/events`(SSE) 둘 중 택1.** 간단히 시작은 폴링, 실시간·동시측정 안전은 SSE. 둘 다 `session_id` 기반(아래 2-C).

---

## 2. `POST /v1/measure`

### 요청 — `application/json` (최대 1MB)

```json
{
  "user_id": "CP-0A1B2C3D",   // 필수. 형식 ^CP-[0-9A-F]{8}$ (대문자 16진수 8자리)
  "fps": 30,                   // 필수. 10~120
  "waveform": [102.3, 101.8],  // 필수. 프레임별 평균밝기 시계열, 1~3600개 (60초 ≈ 1800)
  "session_id": "a1b2-...",    // 선택(실시간용). QR이 발급한 세션 토큰. 완료를 이 세션으로 통지
  "trigger": "manual",         // 선택. manual | overload | morning (기본 manual)
  "self_ox": 1,                // 선택. 1=스트레스 받음 / 0=안 받음 / null  (서버가 o/x로 저장)
  "self_level": 3,             // 선택. 1~5 / null
  "attempt": 1                 // 선택. 재측정 회차 (기본 1)
}
```

> 측정웹(`index.html`)이 보내는 그대로. `self_ox`·`self_level`은 QR의 `sr_ox`·`sr_lv`에서, `session_id`는 QR의 `session`에서 옵니다.
> **`session_id`:** 실시간 연동(2-C)을 쓸 때만 필요. 이 값으로 "어느 앱에 결과를 줄지" 매칭 → 여러 사람이 동시에 재도 안 섞입니다. 없으면 저장·판정은 정상 동작(실시간 통지만 생략).

### 응답 — `application/json` (HTTP 200)

**정상:**
```json
{
  "id": "a1b2c3d4e5f6",         // measurement_id (12 hex)
  "status": "ok",               // ok | low_quality | insufficient_beats
  "score": 72,                  // 0~100 (높을수록 스트레스↑)
  "grade": "고",                 // 저 | 관찰 | 고   (경계 38.5 / 65.7)
  "verdict": "confirm",         // deny | observe | confirm
  "used_reference": "personal"  // personal | coldstart
}
```
> `grade`는 서버 내부 등급(저/관찰/고) — **API 값은 그대로.** 측정웹 화면 표시만: **낮음(초록) / 중간(주황) / 높음(빨강)** + 스트레스 점수. (백엔드는 저/관찰/고로 주면 됩니다)

**품질 부족(재측정 필요):**
```json
{ "id": "...", "status": "low_quality", "action": "재측정 요청" }
```

### 에러

| 상황 | HTTP | 응답 |
| --- | --- | --- |
| 입력 오류 (ID 형식·fps·waveform·JSON 아님) | **400** | `{ "status": "invalid", "message": "..." }` |
| 본문 1MB 초과 | **413** | `{ "status": "invalid", "message": "요청이 1MB를 넘습니다" }` |
| 처리 중 오류 | 200 | `{ "status": "error", "message": "...", "id": "..." }` |

---

## 2-B. `GET /v1/latest` — 완료 감지 (폴링)

> 폰(측정웹)과 데스크탑 앱은 직접 통신 안 합니다. 앱이 서버에 **최신 결과를 물어봐(폴링)** 완료를 감지 → 명상/호흡 전환.

### 요청
```
GET /v1/latest?session_id=a1b2-...     ← 권장 (동시 측정 안전)
GET /v1/latest?user_id=CP-0A1B2C3D     ← session 없을 때 (최신 1건)
```

### 응답 — `application/json` (HTTP 200)
**결과 있음:**
```json
{ "found": true, "id": "a1b2c3d4e5f6", "timestamp": "2026-10-27T15:30:12+09:00",
  "status": "ok", "score": 52, "grade": "관찰", "verdict": "observe", "used_reference": "coldstart" }
```
**아직 측정 없음:** `{ "found": false }`
- `status != ok`(저품질 등)여도 그대로 반환 → 앱은 "끝났으나 재측정 필요"로 처리.

### 구현 — RDS 조회 1개 (쓰기 없음)
```sql
-- session_id 방식 (권장)
SELECT id, timestamp, status, score, grade, verdict, used_reference
FROM ppg_measure WHERE session_id = :session_id
ORDER BY timestamp DESC LIMIT 1;
-- user_id 방식 (대안): WHERE user_id = :user_id
```
- 저장은 `/measure`가 전담 → 여기선 **읽기 전용 쿼리 하나.**
- 호출 주체가 **일렉트론 앱(네이티브)**이라 `ALLOWED_ORIGIN`(CORS) 무관.

---

## 2-C. `GET /v1/events` — 완료 실시간 푸시 (SSE, 추천)

> 폴링(2-B)은 사실상 "몇 초마다 새로고침". **SSE**는 서버가 측정 끝나는 **그 순간** 앱에 1번 push → 새로고침·지연 없습니다. "완료 알림"만 필요하므로 WebSocket(양방향)까진 불필요.

### 요청
```
GET /v1/events?session_id=a1b2-...     // Accept: text/event-stream
```
- 앱이 QR 띄우면서 이 연결을 열어 둡니다(대기). 서버는 그 `session_id`의 측정이 끝나면 결과를 push하고 연결 종료.

### 응답 — `text/event-stream`
```
event: result
data: {"id":"a1b2c3d4e5f6","status":"ok","score":52,"grade":"관찰","verdict":"observe"}
```
- 측정 전까진 연결 유지(필요시 `: keepalive` 주석 핑). 완료 1건 push 후 close.

### 세션 수명
- `session_id`는 **앱이 QR 만들 때 발급**(uuid) → QR `?session=`에 심습니다 → 폰이 `/measure`에 그대로 전달.
- **만료 5\~10분**: 지나거나 결과를 받으면 세션 종료 → **묵은 QR·중복 매칭 방지.**

---

## 2-D. 실시간 연동 전체 흐름 (session_id)

```
① 앱: QR 생성 시 session_id(uuid) 발급 → QR URL에 ?session=... 추가
② 앱: GET /v1/events?session_id=... 연결 열어둠 (SSE 대기)   [폴링이면 /v1/latest 반복]
③ 폰: QR 스캔 → 1분 측정 → POST /v1/measure (session_id 포함)
④ 서버: 판정·저장 후 → 그 session_id 연결로 결과 push (SSE) / 또는 조회에 응답(폴링)
⑤ 앱: 받는 즉시 명상/호흡 화면 전환 (+점수 표시)
⑥ 타임아웃(2~3분)·세션만료(5~10분): 안내 후 정리
```
- **동시 측정 안전:** QR마다 고유 session → 여러 명이 동시에·같은 사람이 두 번 재도 각 측정이 자기 세션으로 1:1 매칭(안 섞입니다).
- **측정웹 변경:** QR의 `session` 읽어 `/measure`에 전달 1곳(측정웹 담당이 반영).

---

## 3. `GET /v1/health`

```json
{ "ok": true, "model_loaded": true, "s3_bucket": true, "db": true }
```

---

## 4. 저장 — 2곳 (RDS · S3)

### 4-1. RDS `ppg_measure` (지표·판정, 1측정 = 1행)
- **SQL `server/ppg_measure.sql` 그대로 실행.** `user_id`로 1차 키보드 테이블과 조인.
- 컬럼: HRV 12종(mean_hr·rmssd·sdnn·pnn50·…) + 품질(SQI) + 판정(score/grade/verdict/used_reference) + `s3_key` + 메타.
- **(실시간 쓰면) `session_id` 컬럼 추가** — `/latest`·`/events` 매칭용.

### 4-2. S3 원파형 (기존 버킷에 신규 prefix)
```
s3://<S3_BUCKET>/raw/ppg-waveforms/<user_id>/<measurement_id>.json
```
- 내용 `{ waveform[], fps, user_id, measurement_id, timestamp }`. `process_ppg` **전에 먼저 put**(실패해도 원파형 보존).
- 파일 1개 = 측정 1회(≈7\~15KB). 새 버킷 X, 기존 버킷(`<S3_BUCKET>`)에 폴더만.

---

## 5. 환경변수 (`server/.env.example`)

| 변수 | 값 |
| --- | --- |
| `DB_HOST / DB_PORT / DB_NAME / DB_USER / DB_PASSWORD` | RDS(PostgreSQL) 접속 (PORT 기본 5432) |
| `PPG_S3_BUCKET` | `<S3_BUCKET>` ← 원파형 버킷 이름 |
| **`ALLOWED_ORIGIN`** | **`<MEASURE_WEB_URL>`** ← 측정웹 주소 (CORS, 반드시) |
| AWS 자격증명 | IAM 역할 권장 (로컬이면 `AWS_ACCESS_KEY_ID`/`SECRET`/`DEFAULT_REGION`) |
| `PORT` | 공감챗봇(8001)과 겹치지 않게 (예: 8002) |

---

## 6. 필요 권한 (IAM)
- **S3**: `GetObject` + `PutObject` on `<S3_BUCKET>/raw/ppg-waveforms/*`
- **RDS**: `ppg_measure` INSERT (+ 개인기준선·`/latest` 조회용 SELECT)

---

## 7. ⚠️ 배포 시 주의

1. **HTTPS 필수** — 측정웹이 https라 서버가 http면 브라우저가 차단(혼합콘텐츠). → **Render 등 무료 https 호스팅이면 자동 충족(도메인 구매 불필요).** AWS EC2 직접이면 ALB/Nginx+인증서 또는 Cloudflare Tunnel.
2. **CORS 주소** — `ALLOWED_ORIGIN`을 **측정웹 주소**(`<MEASURE_WEB_URL>`)로 반드시 설정. 비었거나 안 맞으면 브라우저가 POST 차단(저장 안 됩니다).
3. **서버 분리** — PPG(가벼움, numpy/scipy/sklearn \~300MB·RAM \~250MB)와 공감챗봇(`/classify`, torch+모델 RAM 1.2\~1.4GB)은 **다른 인스턴스에.** 같은 박스(1GB)에 몰면 OOM.
4. **Python 3.11+** — pkl이 scikit-learn 1.8.0 저장(버전 고정). 핀: `scikit-learn==1.8.0`, `numpy==2.5.4`, `scipy==1.18.1`.
5. **토큰 인증은 TODO** — 현재 보호는 CORS뿐. `/measure`·`/latest`는 아이디/세션만 알면 호출 가능 → 추후 토큰 인증.
6. **개인 기준선** — 서버가 RDS에서 그 user의 안정 측정값 조회해 주입(콜드→personal). 현재는 콜드스타트.

---

## 8. 측정 정책 (`/config` 참고값)
- **HRV 하루 횟수: 3회** (`daily_max=3`) · **알람 텀: 90분** (`min_interval_min=90`). 초기값 — 실제 o/x 빈도 보고 60\~120 재조정.
- 선택 규칙: 아침 첫 o/x 우선 + 과부하 o/x 하루 1번 + 90분 텀·상한 3번.

---

> 공감챗봇 API 명세는 별도 문서 (프롬프트 세트 docx 참고).
