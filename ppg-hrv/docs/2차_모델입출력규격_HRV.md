# 2차 모델 입출력 규격 (HRV) + 저장 설계

> 손가락 PPG(HRV) 스트레스 판정 모델의 입출력·저장 계약. 1차 `model-io-spec`(키보드 16피처)의 2차 짝.
> 모델 본체: `ppg_stress_base_maus_60s.pkl` (v5, 4피처 로지스틱, 60초). 근거: PPG v5 보고서.
> 파이프라인 반환값은 `ppg_pipeline.process_ppg` 실제 코드 기준(2026-10-24 확인).
> `<S3_BUCKET>`·`<PPG_SERVER_URL>`·`CP-0A1B2C3D`은 자리표시자·예시 값. **실제 값은 환경변수로 주입합니다**(`PPG_S3_BUCKET`, 측정웹의 `window.PPG_SERVER_URL`).

---

## 모델 개요
- 유형: 로지스틱 회귀 + 개인 z-score 정규화 (sklearn pkl).
- 입력 = 폰 측정 **원파형**(프레임별 평균 밝기) → 서버가 HRV 산출 → 4피처로 판정.
- 판정 피처 4개: `mean_hr · rmssd · sdnn · pnn50`. (파이프라인은 HRV 12종을 계산하지만 모델은 4개만 사용)

---

## 1. 입력 — `POST /measure`

폰은 계산하지 않고 원파형만 전송. 계산·판정·저장은 서버.

```json
{
  "user_id": "CP-0A1B2C3D",   // 필수. CarePong 회원번호 = 1차 키보드와 동일 ID (조인 키)
  "fps": 30,                   // 필수. 측정 프레임레이트
  "waveform": [ ... ],         // 필수. 프레임별 평균 밝기 시계열 (60초 ≈ 1800점)
  "trigger": "overload",       // 선택. manual | overload | morning
  "self_ox": "o",              // 선택. 주관 체크인 o/x
  "self_level": 3,             // 선택. 주관 1~5
  "attempt": 1                 // 선택. 재측정 회차
}
```
- 서버 검증(`server_rds.py`): `user_id`=`CP-` + 16진수 대문자 8자리(`^CP-[0-9A-F]{8}$`, CarePong 앱이 무작위 발급·개인정보 아님), `fps` 10\~120, `waveform` 숫자 1\~3600개, 요청 1MB 이하. 안 맞으면 저장 없이 **400** `{status:"invalid", message}` (1MB 초과는 413).

---

## 2. 출력 — 폰 응답 (앱 표시용)

```json
{
  "status": "ok",              // ok | low_quality | insufficient_beats
  "id": "a1b2c3d4e5f6",        // measurement_id (폴링 키)
  "score": 72,                 // 0~100
  "grade": "고",                // 저 | 관찰 | 고   (경계 38.5 / 65.7)
  "verdict": "confirm",        // deny | observe | confirm
  "used_reference": "personal" // personal | coldstart
}
```
- 화면 표시 매핑: 저→여유로워요 / 관찰→살짝 긴장했을 수 있어요 / 고→주의가 필요해요. (API 값은 저/관찰/고 그대로, 표시 문구만)
- `status != ok`이면 `score`·`grade` 없이 `{status, id, action:"재측정 요청"}`.

> ⚠️ 등급 경계 38.5·65.7은 민감도·특이도 0.85로 MAUS 분포에서 산출(저·고 겹침=관찰). 판정 자체는 이진(cutoff_prob), 관찰=개입 보류.

---

## 3. 저장 — 어디에 무엇을 (★ 2차 파생변수 대비해 넉넉히)

**현 서버는 HRV 5개만 저장 → 2차 분석엔 부족. 아래처럼 전체 저장으로 확장합니다.**

### 3-1. RDS 테이블 `ppg_measure` (1분 측정마다 1행)

1차 키보드 테이블과 별개, `user_id`로 조인.

| 그룹 | 컬럼 | 타입 | 비고 |
| --- | --- | --- | --- |
| 식별 | `id` (PK) | varchar(12) | measurement_id (uuid) |
| | `user_id` | varchar(64) | 1차와 동일 ID (조인 키) |
| | `timestamp` | timestamptz | 측정 시각 |
| | `trigger` | varchar(16) | manual/overload/morning |
| 주관 | `self_ox` | varchar(4) | o/x |
| | `self_level` | smallint | 1\~5 |
| | `attempt` | smallint | 재측정 회차 |
| **HRV (전체 저장)** | `mean_hr` | real | bpm ★모델 |
| | `rmssd` | real | ms ★모델 |
| | `sdnn` | real | ms ★모델 |
| | `pnn50` | real | % ★모델 |
| | `mean_rr` | real | ms |
| | `sd1` | real | ms |
| | `sd2` | real | ms |
| | `lf` | real | ⚠️ 비표준 단위(상대 비교만), 60초 참고용 |
| | `hf` | real | ⚠️ 비표준 단위 |
| | `lf_hf` | real | 비율 (hf=0이면 NULL) |
| | `lf_reliable` | boolean | 60초 측정은 항상 false |
| | `record_seconds` | real | 첫\~마지막 박동 길이 |
| 품질(SQI·meta) | `skew_sqi` | real | 왜도(>0 통과) |
| | `band_power_ratio` | real | 심박대역 비율(>0.5 통과) |
| | `hr_spectral_est` | real | 스펙트럼 추정 심박 |
| | `n_beats` | integer | 박동 수 |
| | `removed_ratio` | real | 아티팩트 보간 비율(>0.3이면 reject) |
| 판정 | `score` | smallint | 0\~100 |
| | `verdict` | varchar(8) | deny/observe/confirm |
| | `grade` | varchar(8) | 저/관찰/고 |
| | `used_reference` | varchar(12) | personal/coldstart |
| | `model_version` | varchar(32) | base-v5-maus-hr-60s |
| 메타 | `fps` | real | |
| | `n_samples` | integer | 원파형 길이 |
| | `status` | text | ok/low_quality/insufficient_beats |
| **원파형 포인터** | `s3_key` | text | S3 원파형 위치 (3-2) |

> HRV·품질 지표는 숫자라 용량 부담이 없습니다. 지금 다 저장해두면 2차 분석에서 재계산 없이 바로 쿼리.

### 3-2. S3 — 원파형 (기존 버킷에 신규 prefix)

```
s3://<S3_BUCKET>/
├── raw/
│   ├── raw-events/                 # 기존: 1차 키보드 raw
│   ├── ppg-waveforms/              # ★ 신규: 2차 HRV 원파형
│   │   └── <user_id>/<measurement_id>.json
│   └── public_data/ …
└── processed/
```
- 파일 내용: `{ waveform[], fps, user_id, measurement_id, timestamp }`
- `ppg_measure.s3_key` = `raw/ppg-waveforms/<user_id>/<measurement_id>.json` (버킷 안 전체 경로, 위 트리와 동일)
- ⚠️ AWS 전환 시: 측정웹 `index.html`은 서버 주소를 하드코딩하지 않고 배포 시 주입받습니다(`window.PPG_SERVER_URL` → `DEFAULT_SERVER`). 주입된 주소만 허용하므로(`okServer`), AWS 서버 주소가 정해지면 주입 값 1곳만 `<PPG_SERVER_URL>`로 바꾸면 QR(`server=`)이 동작합니다. 전체 교체는 kit 2곳(`PPG_PAGE`·`PPG_SERVER`) + 측정웹 주입 값 1곳 = 총 3곳.
- **재계산용**: pNN20·CVNN·SampEn·HR표준편차·정규화 LFnu/HFnu 등은 지금 계산 안 함 → 원파형에서 RR 복원해 2차에 재계산.

---

## 4. 2차 파생변수 대비 (분석 확장)

현재 파이프라인이 **계산하지 않는** 지표(2차 후보): pNN20, CVNN(=sdnn/mean_rr), SampEn, HR 표준편차, 정규화 단위(LFnu/HFnu), VLF, total power.
- 이들은 **RR 배열**만 있으면 계산 가능.
- 두 가지 경로:
  - (권장) **원파형 S3 저장** → 나중에 `ppg_pipeline` 재실행해 RR 복원 후 계산. (추가 코드 불필요, raw만 있으면 됨)
  - (선택) `process_ppg`가 `meta["rr_ms"] = rr.tolist()` 한 줄 추가해 **RR 배열도 RDS/S3에 저장** → 재처리 없이 바로.
- → **1차에선 원파형 저장으로 충분.** RR 배열 저장은 분석 편의 옵션.

---

## 5. 백엔드 작업 (현 서버 → 2차)

- [ ] `ppg_measure` 테이블 생성 (위 컬럼 전체) — 코드 준비됨: `server/ppg_measure.sql`
- [ ] S3 `raw/ppg-waveforms/` prefix에 원파형 put → `s3_key` 기록 — 코드 준비됨: `server/server_rds.py`
- [ ] `server_sheet.py` 저장부: 구글시트(HRV 5개) → **RDS insert(HRV 전체+품질) + S3 put** — 코드 준비됨: `server/server_rds.py` (실제 AWS 미연결, 가짜 DB·S3로만 검증)
- [ ] 환경변수: `DB_*`, `PPG_S3_BUCKET=<S3_BUCKET>`
- [ ] **(실서비스 전 필수) 토큰 서명 인증** — 현재 `user_id`를 요청 본문에서 그대로 받음(내부 테스터 단계라 보류, CORS만 측정웹 주소로 제한). kit(QR에 서명 토큰 추가)·측정웹(토큰 전달)·서버(서명·만료 검증 후 토큰의 `user_id` 사용) **3곳 동시 변경** 필요
- [ ] (2차) 개인 기준선 RDS 조회 → `judge_stress` 주입 (현재 콜드스타트만)

> 1차(16피처 키보드)·2차(HRV)가 `user_id`로 묶여 사후 융합 분석 가능. 등급은 저/관찰/고로 통일.
