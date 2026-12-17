# -*- coding: utf-8 -*-
"""
server_rds.py — 손가락 PPG 수집·판정 서버 (FastAPI · RDS + S3 저장 · AWS 배포용)
=============================================================================
- POST /measure : 원파형 → HRV → 판정(저/관찰/고) → RDS·S3 저장
- GET  /health  : 모델·DB·S3 설정 상태
- GET  /docs    : Swagger UI (자동 생성)
server_sheet.py와 계산·판정은 같고, 저장만 다릅니다.
  · 원파형 → S3  raw/ppg-waveforms/<user_id>/<measurement_id>.json  (process_ppg 전에 put)
  · 결과 1행 → RDS(PostgreSQL) ppg_measure  (HRV 12종 + 품질지표 + 판정 + s3_key)
규격: docs/2차_모델입출력규격_HRV.md

[필요 파일 — 같은 폴더]
  ppg_pipeline.py, stress_judge.py, ppg_stress_base_maus_60s.pkl  (model/ 에서 복사)
  .env  (.env.example 참고)

[환경변수]
  DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD : RDS(PostgreSQL) 접속
  PPG_S3_BUCKET : 원파형 버킷 이름 (실제 값은 환경변수로 주입. .env.example 참고)
  ALLOWED_ORIGIN: CORS 허용 측정웹 주소 (실제 값은 환경변수로 주입. 미설정이면 브라우저 요청 전부 차단)
  AWS 자격증명  : EC2 IAM 역할 권장. 로컬이면 AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_DEFAULT_REGION
  PORT          : 기본 8002 (python server_rds.py 로 띄울 때만. uvicorn은 --port)

[실행]
  pip install -r requirements-serve.txt
  uvicorn server_rds:app --host 0.0.0.0 --port 8002     (EC2에선 deploy.sh가 자동)
"""
import os, re, json, math, uuid, logging
from datetime import datetime
import numpy as np
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

try:
    from dotenv import load_dotenv; load_dotenv()      # 같은 폴더 .env → 환경변수
except Exception:
    pass

import ppg_pipeline as pp
try:
    from stress_judge import judge_stress
    # v5(60s, mean_hr·rmssd·sdnn·pnn50, 컷 49) 우선 — 없을 때만 v3 폴백(rmssd·sdnn·pnn50, 컷 53)
    MODEL_FILE = "ppg_stress_base_maus_60s.pkl" if os.path.exists("ppg_stress_base_maus_60s.pkl") else "ppg_stress_base_maus.pkl"
    HAVE_MODEL = os.path.exists(MODEL_FILE)
except Exception:
    HAVE_MODEL = False
    MODEL_FILE = "ppg_stress_base_maus_60s.pkl"

# ── RDS·S3 연결 ─────────────────────────────────────────
DB_CONF = {k: os.environ.get(f"DB_{k.upper()}", "").strip()
           for k in ("host", "port", "name", "user", "password")}
S3_BUCKET = os.environ.get("PPG_S3_BUCKET", "").strip()
S3_PREFIX = "raw/ppg-waveforms"
ALLOWED_ORIGIN = os.environ.get("ALLOWED_ORIGIN", "").strip().rstrip("/")   # 측정웹 주소. 하드코딩하지 않습니다

# ── 입력 검증 (측정웹과 같은 ID 규칙 · 메모리 폭주 방지) ──
ID_RE = re.compile(r"CP-[0-9A-F]{8}")        # CarePong 회원번호: CP- + 16진수 대문자 8자리 (앱이 randomBytes(4) 발급, 예: CP-0A1B2C3D)
FPS_MIN, FPS_MAX = 10.0, 120.0
MAX_SAMPLES = 3600                           # 30fps × 120초
MAX_BODY = 1 * 1024 * 1024                   # 요청 1MB 초과 → 413

log = logging.getLogger("server_rds")

COLUMNS = ["id", "user_id", "timestamp", "trigger", "self_ox", "self_level", "attempt",
           "mean_hr", "rmssd", "sdnn", "pnn50", "mean_rr", "sd1", "sd2",
           "lf", "hf", "lf_hf", "lf_reliable", "record_seconds",
           "skew_sqi", "band_power_ratio", "hr_spectral_est", "n_beats", "removed_ratio",
           "score", "verdict", "grade", "used_reference", "model_version",
           "fps", "n_samples", "status", "s3_key"]
HRV_KEYS = ["mean_hr", "rmssd", "sdnn", "pnn50", "mean_rr", "sd1", "sd2",
            "lf", "hf", "lf_hf", "lf_reliable", "record_seconds"]
SQI_KEYS = ["skew_sqi", "band_power_ratio", "hr_spectral_est"]
INSERT_SQL = "INSERT INTO ppg_measure ({}) VALUES ({})".format(
    ", ".join(f'"{c}"' for c in COLUMNS), ", ".join(["%s"] * len(COLUMNS)))

def _db_connect():
    if not DB_CONF["host"]:
        return None
    import psycopg2
    return psycopg2.connect(host=DB_CONF["host"], port=int(DB_CONF["port"] or 5432),
                            dbname=DB_CONF["name"], user=DB_CONF["user"],
                            password=DB_CONF["password"], connect_timeout=5)

def _insert_row(row: dict):
    conn = _db_connect()
    if conn is None:
        log.warning("DB_HOST 미설정 — RDS 저장 건너뜀"); return False
    try:
        with conn, conn.cursor() as cur:                 # with conn → 성공 시 commit, 예외 시 rollback
            cur.execute(INSERT_SQL, [row.get(c) for c in COLUMNS])
    finally:
        conn.close()
    return True

_s3 = None
def _put_waveform(key: str, body: dict):
    global _s3
    if not S3_BUCKET:
        log.warning("PPG_S3_BUCKET 미설정 — 원파형 저장 건너뜀"); return False
    if _s3 is None:
        import boto3
        _s3 = boto3.client("s3")
    _s3.put_object(Bucket=S3_BUCKET, Key=key, Body=json.dumps(body).encode("utf-8"),
                   ContentType="application/json")
    return True

def _num(v):
    """NaN·inf·numpy 값 → DB에 넣을 수 있는 파이썬 값(None/float/bool)."""
    if v is None: return None
    if isinstance(v, (bool, np.bool_)): return bool(v)
    v = float(v)
    return v if math.isfinite(v) else None

def _ox(v):
    """자가보고 O/X: 측정웹은 1(받음)/0(안받음), 규격은 'o'/'x'."""
    if v in (1, "1", "o", "O", True): return "o"
    if v in (0, "0", "x", "X", False): return "x"
    return None


app = FastAPI(title="CarePong PPG(HRV) Stress Server", version="v5")
# CORS: 측정웹 주소만 허용 (브라우저 요청만 막음 — 직접 호출 차단은 토큰 인증 TODO, README 참고)
# ALLOWED_ORIGIN 미설정이면 허용 목록이 비어 브라우저 요청이 전부 차단됩니다 → 배포 시 환경변수로 넣습니다
app.add_middleware(CORSMiddleware, allow_origins=[ALLOWED_ORIGIN] if ALLOWED_ORIGIN else [],
                   allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type", "ngrok-skip-browser-warning"])


BAND_LOW, BAND_HIGH = 38.5, 65.7   # v5, SENS/SPEC 0.85, 데이터 산출
def _grade(score):
    if score >= BAND_HIGH: return "고"      # 확실한 고 (개입)
    if score >= BAND_LOW:  return "관찰"     # 회색지대 (개입 보류·관찰만)
    return "저"                              # 확실한 저


def _bad(msg):
    return JSONResponse({"status": "invalid", "message": msg}, status_code=400)


@app.get("/", response_class=PlainTextResponse)
def home():
    return "PPG 수집 서버 작동 중 (RDS·S3 저장). POST /measure 로 파형을 보내세요."


@app.get("/health")
def health():
    out = {"ok": True, "model_loaded": HAVE_MODEL, "s3_bucket": bool(S3_BUCKET), "db": False}
    try:
        conn = _db_connect()
        if conn is not None:
            conn.close(); out["db"] = True
    except Exception:
        log.exception("health: DB 연결 실패")          # 원문은 로그에만
    return out


async def _read_body(request: Request):
    """본문을 1MB까지만 읽음. 넘으면 None."""
    if int(request.headers.get("content-length") or 0) > MAX_BODY:
        return None
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > MAX_BODY:
            return None
    return bytes(buf)


@app.post("/measure")
async def measure(request: Request):
    body = await _read_body(request)
    if body is None:
        return JSONResponse({"status": "invalid", "message": "요청이 1MB를 넘습니다"}, status_code=413)
    try:
        data = json.loads(body)
    except Exception:
        data = None
    # 계산(필터·피크검출)과 RDS·S3 저장은 블로킹이라 스레드풀에서
    return await run_in_threadpool(_measure, data)


def _measure(data):
    if not isinstance(data, dict):
        return _bad("JSON 본문이 필요합니다")
    # ID: 고쳐 쓰지 않고 검증만 (DB·S3 키가 항상 같은 값)
    user_id = data.get("user_id")
    if not isinstance(user_id, str) or not ID_RE.fullmatch(user_id):
        return _bad("user_id 형식: CP- + 16진수 대문자 8자리 (예: CP-0A1B2C3D)")
    fps = data.get("fps", 30)
    if isinstance(fps, bool) or not isinstance(fps, (int, float)) or not (FPS_MIN <= fps <= FPS_MAX):
        return _bad(f"fps는 {FPS_MIN:g}~{FPS_MAX:g} 사이 숫자")
    fps = float(fps)
    wv = data.get("waveform")
    if (not isinstance(wv, list) or not (1 <= len(wv) <= MAX_SAMPLES)
            or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in wv)):
        return _bad(f"waveform은 숫자 1~{MAX_SAMPLES}개 배열")
    wave = np.asarray(wv, dtype=float)
    trigger = str(data.get("trigger", "manual"))[:16]
    calm = data.get("personal_calm_hrv")
    if not calm:                                   # ★ 추가: 요청에 없으면 DB에서 개인 안정 기준선 조회
        try:
            from hrv_baseline import get_personal_calm_hrv
            calm = get_personal_calm_hrv(user_id)  # calm 측정 5개↑ 쌓이면 judge_stress가 자동 personal 승격
        except Exception:
            log.exception("개인 기준선 조회 실패 id=%s", user_id); calm = None
    # 자가보고(측정 전 O/X·1~5)·재측정 횟수
    self_ox = data.get("self_ox")        # 1=받음 / 0=안받음 / None
    self_level = data.get("self_level")  # 1~5 (5=매우 많이) / None
    attempt = data.get("attempt", 1)     # 몇 번째 시도(재측정 카운트)

    mid = uuid.uuid4().hex[:12]
    ts = datetime.now().astimezone()
    row = {"id": mid, "user_id": user_id, "timestamp": ts, "trigger": trigger,
           "self_ox": _ox(self_ox), "self_level": self_level, "attempt": attempt,
           "fps": fps, "n_samples": int(wave.size)}
    out = {"id": mid}

    # 원파형 → S3 (계산 전에 먼저 보관. 실패해도 측정은 계속)
    key = f"{S3_PREFIX}/{user_id}/{mid}.json"
    try:
        if _put_waveform(key, {"waveform": wave.tolist(), "fps": fps, "user_id": user_id,
                               "measurement_id": mid, "timestamp": ts.isoformat(timespec="seconds")}):
            row["s3_key"] = key
    except Exception:
        log.exception("S3 put 실패 id=%s", mid)
        out["s3_error"] = True

    try:
        res = pp.process_ppg(wave, fps)
    except Exception as e:
        row["status"] = f"error:{e}"                    # DB status 컬럼엔 원문 유지
        log.exception("process_ppg 실패 id=%s", mid)
        try:
            _insert_row(row)
        except Exception:
            log.exception("RDS insert 실패 id=%s", mid)
            out["db_error"] = True
        return {"status": "error", "message": "측정 처리 중 오류 — 다시 측정해 주세요", **out}

    row["status"] = res["status"]
    out["status"] = res["status"]
    sqi, meta = res.get("sqi") or {}, res.get("meta") or {}
    for k in SQI_KEYS:
        row[k] = _num(sqi.get(k))
    if "n_beats" in meta:
        row["n_beats"] = int(meta["n_beats"])
    if "rr_correction" in meta:
        row["removed_ratio"] = _num(meta["rr_correction"].get("removed_ratio"))

    if res["status"] == "ok":
        h = res["hrv"]
        for k in HRV_KEYS:
            row[k] = _num(h.get(k))
        if HAVE_MODEL:
            try:
                j = judge_stress(h, MODEL_FILE, personal_calm_hrv=calm)
                row.update(score=j["score"], verdict=j["verdict"], grade=_grade(j["score"]),
                           used_reference=j["used_reference"], model_version=j["model_version"])
                out.update(score=j["score"], verdict=j["verdict"], grade=_grade(j["score"]),
                           used_reference=j["used_reference"])
            except Exception:
                log.exception("judge_stress 실패 id=%s", mid)
                out["model_error"] = True
    else:
        out["action"] = "재측정 요청"

    try:
        _insert_row(row)
    except Exception:
        log.exception("RDS insert 실패 id=%s", mid)
        out["db_error"] = True
    return out


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8002))
    print("=" * 56)
    print(" 손가락 PPG 수집·판정 서버 (RDS·S3 저장)")
    print(f"  · 모델 로드: {'O' if HAVE_MODEL else 'X'}")
    print(f"  · RDS: {DB_CONF['host'] or 'X (DB_HOST 환경변수 없음)'}")
    print(f"  · S3 : {S3_BUCKET or 'X (PPG_S3_BUCKET 환경변수 없음)'}")
    print(f"  · CORS 허용: {ALLOWED_ORIGIN or 'X (ALLOWED_ORIGIN 환경변수 없음 — 브라우저 요청 차단)'}")
    print(f"  · 포트: {port}")
    print("=" * 56)
    uvicorn.run(app, host="0.0.0.0", port=port)
