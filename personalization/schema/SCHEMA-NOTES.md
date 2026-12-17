# 실제 DB 스키마 확인 노트 (컬럼명 대조용)

이 코드가 가정하는 컬럼명을 **우리 실제 자료(추출 SQL·baseline SQL·분석 parquet·핸드오프 스펙)** 와 대조한 결과.
라이브 RDS에 직접 쿼리는 못 했으므로(네트워크·보안), 아래 "✅ 확인 완료"는 우리 산출물 기준이고
배포 전 **백엔드가 라이브와 한 번만 대조**하면 됩니다. "⚠ 대조 필요"만 확인하면 끝.

## windows (1차 키보드) — ✅ 확인 완료
- `user_id`, `session_id`, `window_start`(timestamptz), `activity_zero`(bool), `level`, **`features`(jsonb)**
- 16피처는 `features` jsonb 안에 키로 들어갑니다(분석용 parquet은 펼친 버전). → 코드가 jsonb로 읽는 것 맞습니다.
- **자동화 제외 규칙**: `session_id NOT LIKE 'ses_smoke_%'` (baseline SQL의 공식 규칙). kbd_baseline.py 반영 완료.

## ppg_measure (2차 HRV) — ✅ 확인 완료 (handoff 스펙)
- PK `id`(varchar12 measurement_id), `user_id`, **`timestamp`**(measured_at 과 구분), `trigger`, `self_ox/self_level/attempt`
- HRV: `mean_hr,rmssd,sdnn,pnn50`(모델 4) + `mean_rr,sd1,sd2,lf,hf,lf_hf,lf_reliable,record_seconds`
- 품질: `skew_sqi,band_power_ratio,hr_spectral_est,n_beats,removed_ratio`
- 판정: `score,verdict,grade(저/관찰/고),used_reference,model_version`
- 메타: `fps,n_samples,status(ok/low_quality/insufficient_beats)`, **`s3_key`**(raw_s3_key 와 구분)
- **안정(baseline) HRV = status='ok' AND grade='저'**. hrv_baseline.py 가 `ORDER BY timestamp DESC`로 조회(정확).
- ddl.sql 수정 완료(간이판의 measured_at/raw_s3_key → timestamp/s3_key).

## self_reports (자가보고 라벨) — ⚠ 대조 필요
- label_validity.py 가정: `user_id, shown_at, answered_at, status, trigger, answer_bool`
- 트리거 값: 키보드 체크인은 `spike/random/morning`, PPG는 `manual/overload/morning`.
- **확인 포인트**: 표시시각/응답시각 컬럼명(shown_at/answered_at), status 4종 값(answered/pending/dismissed/ignored), 응답 bool/score 컬럼명. 다르면 label_validity.py 상단 COL_* 만 수정.

## 키보드 기준선 테이블 — ⚠ 결정 필요 (회의 안건)
- **기존 설계**(carepong_baseline.sql): `user_baseline(user_id,n,stats jsonb,updated_at)` + `global_baseline(id,n,stats jsonb)` — stats = {피처:{mean,std,sum,sumsq}}.
- **이 패키지**: `kbd_personal_baseline` + `kbd_global_seed` (mean_json/std_json 분리).
- 둘 다 같은 개념입니다. **기존 테이블 재사용을 원하면** kbd_baseline.py(쓰기)·kbd_personalize.py(읽기)의 테이블명·stats 구조만 거기 맞추면 됩니다. 어느 쪽으로 통일할지 회의에서 정하면 반영.

## 하드코딩된 값 — 근거 & 상태 (감사)
배포 전 "근거 없이 박힌 값" 점검 결과. 발표/리뷰 방어용.

| 값 | 위치 | 근거 | 상태 |
|---|---|---|---|
| 집계 30분 (WINDOW_MIN) | preprocess, keyboard | Trejo 2015 + 실측 1\~45분 스윕 | ✅ 탄탄 |
| 응답 유효창 15분 (VALID_WINDOW_MIN) | label_validity | 우리 데이터 실측(응답 95%가 15분 이내) | ✅ 탄탄 |
| HRV 등급 경계 38.5/65.7, cutoff_score | stress_judge, 모델 번들 | MAUS 분포 민감도·특이도 0.85 / **Youden** | ✅ 탄탄(MAUS 기준) |
| 자동화 제외 `ses_smoke_` | kbd_baseline | 실제 세션 규칙 | ✅ 탄탄 |
| 알람 "30분 중 20분"(2/3) | 알람 룰(서빙 외) | 30분=Trejo, 20=관례(순간변동 거름) + 알람빈도 시뮬(1.3회/일) | ⚠️ 부분 근거 |
| 개인화 k=300(키보드)·10(HRV) | kbd_*, stress_judge | "반반 지점" 잠정 사전값 | ⚠️ 잠정(`k=개인내변동÷사람간변동`로 재추정 예정, DB값이라 무중단 조정) |
| **과부하 지수 임계 63** | 과부하 룰(서빙 외) | **문헌 기반 초기값, 데이터 최적화 안 됐습니다.** 활동창 54%가 걸림=느슨 가능 | 🔴 **재조정 대상** — 2차 과부하 라벨+지수 로깅되면 **Youden's J**로 재산출(HRV 등급과 동일 방식) |

## 품질 제외 계정 (하드코딩된 user_id 프리픽스) — 문서화
- 코드: `kbd_baseline.py` → `QUALITY_EXCLUDE_PREFIX` (환경변수로 주입. 쉼표로 여러 개 지정)
- **대상**: 공용 PC 계정. 분단위 중복 전송이 비정상적으로 많았습니다(수집 앱 중복 버그 환경).
- **제외 이유**: raw 44% 중복에서 이 계정 비중이 과도 → 기준선(평균/표준편차) 통계를 왜곡. 자동화(`ses_smoke_`)는 아니지만 **품질 이상**이라 기준선 계산에서만 뺍니다.
- **범위**: `kbd_global_seed`/`kbd_personal_baseline` **계산에서만** 제외. 서빙 판정 자체를 막는 건 아닙니다.
- **재검토**: 수집 앱의 분단위 중복 버그가 고쳐지면 이 하드코딩 제거 가능.

## 공통
- `user_id`(CP-xxxxxxxx)는 windows·ppg_measure·S3 경로에서 동일. 조인·융합의 키.
- S3 원파형: `s3://<S3_BUCKET>/raw/ppg-waveforms/<user_id>/<measurement_id>.json`, 포인터 = `ppg_measure.s3_key`.
