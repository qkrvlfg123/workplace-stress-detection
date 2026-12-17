# 2차 PPG(HRV) 스트레스 판정 서버 — 서버 배포 설명서

2026-10-24

백엔드/서버 담당자가 PPG 판정 서버를 받아 배포·연결할 때 보는 설명서.

> 이 문서의 `<S3_BUCKET>`·`<PPG_SERVER_URL>`·`<MEASURE_WEB_URL>`은 자리표시자. **실제 값은 환경변수로 주입합니다** (`S3_BUCKET`/`PPG_S3_BUCKET`, `ALLOWED_ORIGIN`) — 레포에는 넣지 않습니다.

---

## 0. 배포 방식 — 백엔드 흡수 (확정)

이 PPG 서버는 **별도로 두지 않고 기존 백엔드 서비스로 흡수**합니다 (팀 원칙 "ML은 Backend 경유"). 백엔드의 PPG 라우터(`ppg.py`)가 `POST /measure`를 맡고, 아래 로직·저장을 그대로 가져다 씁니다.

**① 모델 서빙 (흡수) — 그대로 재사용 (수정 없이):**
- `ppg_pipeline.py` — 원파형 → HRV (파형 처리·피크검출)
- `stress_judge.py` — HRV → 점수·판정 (저/관찰/고)
- `ppg_stress_base_maus_60s.pkl` — 모델 (v5)
- `server_rds.py` = 엔드포인트 흐름(입력검증 → S3 put → 모델 판정 → RDS insert → 응답)의 **참고 구현**. 백엔드 프레임워크(`ppg.py`)에 이 흐름 그대로 옮기면 됩니다.

**② RDS — 피처들(HRV 지표·판정):**
- `ppg_measure.sql` 그대로 실행 → 테이블 하나 생성. 1측정 = 1행.

**③ S3 — 원파형(raw):**
- `s3://<S3_BUCKET>/raw/ppg-waveforms/<user_id>/<measurement_id>.json` (기존 버킷에 폴더만).

> 즉 **모델 서빙은 백엔드 흡수 · 피처는 RDS · raw는 S3.** 아래 2\~7장은 상세(입출력·권한·저장 구조)이고, `deploy.sh`로 "따로 띄워 보는" 부분(2\~3장)은 테스트·참고용.

## 1. 서버 개요

- 폰 측정웹이 보낸 **손가락 PPG 원파형(60초)**을 받아 HRV를 계산하고, **스트레스 고부하 점수(0\~100)와 등급(저/관찰/고)**을 돌려줍니다.
- 모델: 로지스틱 회귀 (`ppg_stress_base_maus_60s.pkl`, v5) — 4피처 `mean_hr·rmssd·sdnn·pnn50`, 개인 z-score. MAUS 22명 LOSO AUC 0.722.
- **CPU만, 가볍습니다** (pkl 2KB, 측정 1건 계산 1초 미만). GPU 불필요.
- **챗봇과 다른 점: 데이터를 쌓습니다.** 측정마다 원파형은 S3, 결과 1행은 RDS에 저장(아래 4).

## 2. 넘기는 것 — 서빙 패키지 zip

`python server/package_model.py` → `dist/carepong_ppg_hrv_v5_<날짜>.zip`

| 파일 | 역할 |
|---|---|
| `ppg_stress_base_maus_60s.pkl` | 모델 (scikit-learn 1.8.0으로 저장) |
| `ppg_pipeline.py` | 원파형 → 필터·피크검출 → HRV 12종 |
| `stress_judge.py` | HRV → 점수·판정 |
| `server_rds.py` | FastAPI 서버 (`POST /measure`, `GET /health`) |
| `requirements-serve.txt` | 서빙 라이브러리 (버전 고정) |
| `ppg_measure.sql` | RDS 테이블 생성 SQL |
| `.env.example` | 환경변수 템플릿 |

## 3. 배포 (S3 + EC2)

**(1) 모델 올리기** — 패키지를 S3 `models/`에 업로드 (파일명에 버전·날짜):

```bash
python server/package_model.py
export S3_BUCKET=<버킷 이름>
aws s3 cp dist/carepong_ppg_hrv_v5_2026-10-24.zip "s3://$S3_BUCKET/models/"
```

**(2) RDS 테이블 만들기** (처음 한 번):

```bash
psql -h <DB_HOST> -U <DB_USER> -d <DB_NAME> -f ppg_measure.sql
```

**(3) 돌리기** — EC2에 `deploy.sh`만 복사해서 실행. 버킷·패키지 키·포트는 모두 환경변수로 넣습니다:

```bash
S3_BUCKET=<버킷 이름> bash deploy.sh
# 패키지 키·포트를 바꿀 때: S3_MODEL_KEY=models/<zip 이름> PORT=8002
```

`deploy.sh`가 하는 일: S3에서 zip 받기 → `\~/carepong-ppg/`에 풀기 → venv에 `requirements-serve.txt` 설치 → `uvicorn server_rds:app --host 0.0.0.0 --port 8002`.
`S3_BUCKET`이 없으면 스크립트가 바로 멈춥니다(실제 버킷 이름을 레포에 두지 않는 구조).
처음 실행이면 `\~/carepong-ppg/.env`를 만들고 멈춥니다 → `DB_*`·`PPG_S3_BUCKET`·`ALLOWED_ORIGIN` 채우고 다시 실행.
새 모델 버전은 zip을 새 이름으로 올리고 `S3_MODEL_KEY`만 바꿔 다시 실행(`.env`·venv는 유지).

확인: `curl localhost:8002/health` → `model_loaded`·`db`·`s3_bucket`이 모두 `true`. Swagger: `http://<EC2>:8002/docs`

> ⚠ **Python 3.11 이상 필요** (numpy 2.5·scikit-learn 1.8). Amazon Linux 2023 기본 python3는 3.9 → `sudo dnf install -y python3.11`. 다른 버전이면 `PYTHON=python3.12 bash deploy.sh`.
> ⚠ **scikit-learn 1.8.0 고정** — pkl 저장 버전과 다르면 로드 경고·오동작 가능.
> 상시 운영은 systemd나 `nohup bash deploy.sh &`로 띄울 것(deploy.sh는 포그라운드 실행).

## 4. 저장 — 챗봇과 달리 데이터 적재

| 어디 | 무엇 | 언제 |
|---|---|---|
| S3 `s3://<S3_BUCKET>/raw/ppg-waveforms/<user_id>/<measurement_id>.json` | 원파형 `{waveform[], fps, user_id, measurement_id, timestamp}` | 계산 **전**에 먼저 |
| RDS `ppg_measure` (1측정 = 1행) | HRV 12종 + 품질지표 5종 + 판정 + `s3_key` | 계산 후 (실패·저품질도 1행) |

1차 키보드 테이블과 `user_id`(CarePong 회원번호 `CP-XXXXXXXX`)로 조인. 컬럼 전체는 `docs/2차_모델입출력규격_HRV.md` 3장.

## 5. 필요 권한 (EC2 IAM 역할)

| 권한 | 대상 | 용도 |
|---|---|---|
| `s3:GetObject` | `<S3_BUCKET>/models/*` | deploy.sh가 패키지 받기 |
| `s3:PutObject` | `<S3_BUCKET>/raw/ppg-waveforms/*` | 원파형 저장 |
| RDS 접근 | 보안그룹: EC2 → RDS 5432 인바운드 허용, DB 계정에 `ppg_measure` INSERT 권한 | 결과 저장 |
| 인바운드 | EC2 보안그룹 8002 (또는 앞단 ALB/Nginx 443) | 측정웹 → `/measure` |

## 6. 입출력 규격

**입력**

```
POST /measure
{ "user_id": "CP-0A1B2C3D", "fps": 30, "waveform": [ ...약 1800개... ],
  "trigger": "manual", "self_ox": 1, "self_level": 3, "attempt": 1 }
```

**출력**

```json
{ "status": "ok", "id": "a1b2c3d4e5f6", "score": 72, "grade": "고",
  "verdict": "confirm", "used_reference": "coldstart" }
```

- `grade`: 저(<38.5) / 관찰(38.5\~65.7) / 고(≥65.7) → 화면 표시: 여유로워요 / 살짝 긴장했을 수 있어요 / 주의가 필요해요 (API 값은 저/관찰/고 그대로)
- 품질 미달: `{"status": "low_quality" | "insufficient_beats", "id", "action": "재측정 요청"}`
- 처리 오류: `{"status": "error", "id", "message": "측정 처리 중 오류 — 다시 측정해 주세요"}`
- 입력 검증 실패(미저장): **400** `{"status": "invalid", "message"}` — `user_id`는 `^CP-[0-9A-F]{8}$`, `fps` 10\~120, `waveform` 숫자 1\~3600개. 1MB 초과는 **413**.
- 저장 실패 시 응답에 `s3_error: true` / `db_error: true`만 붙습니다(원문은 서버 로그).

## 7. 주의사항

- **서버 주소 주입:** `index.html`은 서버 주소를 하드코딩하지 않습니다. 배포 산출물에서 `window.PPG_SERVER_URL`에 판정 서버 주소(`<PPG_SERVER_URL>`)를 넣으면 `DEFAULT_SERVER`·`okServer`가 그 값을 따라갑니다. 비워 두면 서버 전송 없이 심박수만 로컬 계산합니다(판정 없음).
- **CORS:** `.env`의 `ALLOWED_ORIGIN`(측정웹 주소 `<MEASURE_WEB_URL>`)만 허용. 미설정이면 허용 목록이 비어 브라우저 요청이 전부 차단됩니다.
- **🔒 실서비스 전 필수 TODO — 토큰 인증:** 지금은 요청의 `user_id`를 그대로 믿습니다(내부 테스터 단계). kit(QR에 서명 토큰)·측정웹(토큰 전달)·서버(서명 검증) 3곳 동시 변경 필요.
- **HTTPS:** 측정웹(Vercel, https)에서 호출하려면 서버도 https여야 합니다(브라우저 혼합 콘텐츠 차단) → ALB+ACM 또는 Nginx+인증서를 앞단에.
- **검증:** 가짜 DB·S3로 정상/잡음/에러 3케이스와 입력 검증·CORS·오류 숨김 확인. 실제 AWS 연결은 배포 때 `/health`로 확인.
