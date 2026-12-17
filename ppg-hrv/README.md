[🇰🇷 한국어](#한국어) ｜ [🇬🇧 English](#english)

![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)

# carepong-ppg-hrv — 손가락 PPG → HRV 스트레스 판정

손가락 PPG → HRV 4피처 → 로지스틱 회귀 스트레스 점수 · Finger PPG → HRV → logistic-regression stress score (Stage 2)

---

<a id="한국어"></a>
# 🇰🇷 한국어

## 개요

손가락 PPG(폰 카메라 30fps)에서 HRV 4피처(mean_hr · rmssd · sdnn · pnn50, 60초 창, 개인 z-score)를 추출해 로지스틱 회귀로 스트레스 점수(0–100)를 산출. 2트랙 스트레스 측정의 **2차(HRV 생체신호) 트랙**으로, 1차(키보드·마우스 행동, [`keyboard-mouse/`](../keyboard-mouse/))를 생리 지표로 보완.

- **성능.** MAUS 22명 **사람 단위 LOSO AUC 0.722**(개인 안정기준이 쌓인 뒤의 상한). 개인 기준선이 없는 **첫 측정은 0.579**.
- **입력·판정.** 원파형 → HRV → 저/관찰/고 판정(경계 38.5·65.7) → RDS·S3 저장.
- **1차 트랙 문서.** 알고리즘 기준과 판단 기록은 [`keyboard-mouse/docs/algorithm_spec.md`](../keyboard-mouse/docs/algorithm_spec.md) · [`keyboard-mouse/docs/decision_log.md`](../keyboard-mouse/docs/decision_log.md). 방법론 전 과정을 담은 최종 보고서는 팀 내부 문서로 공개하지 않습니다.
- **판단 기록.** 설계 선택의 이유·근거 수치·확인 방법은 [`docs/decision_log.md`](docs/decision_log.md).

```mermaid
flowchart LR
    A["📷 손가락 PPG<br/>원파형 (폰 30fps)"] --> B["신호처리<br/>ppg_pipeline"]
    B --> C["HRV 4피처<br/>mean_hr·rmssd·sdnn·pnn50<br/>60초 · 개인 z-score"]
    C --> D["로지스틱 회귀<br/>stress_judge"]
    D --> E["점수 0–100<br/>저/관찰/고"]
    E --> F["RDS ppg_measure<br/>+ S3 원파형"]
```

## 검증 하이라이트

- **사람 단위(LOSO)로만 평가.** 피험자 단위로 끊어 같은 사람의 창이 train/test에 섞이지 않게 합니다(창 단위 평가의 피험자 누수 차단). CI도 창 단위(0.683–0.760)와 사람 단위(0.645–0.797) 구분 보고.
- **피처는 쌍대조 검정으로 정당화.** HR 추가 여부를 사람 단위 부트스트랩 1000회로 검증(4피처−3피처 +0.065, 98.2% 개선) 후 채택.
- **안 되는 가설은 기각으로 명시.** 0/2/3-back 3클래스는 HRV로 분리되지 않습니다(macro-F1 0.36).
- **한계 명시.** 실험실 N-back(MAUS 22명) 기준, 폰 카메라 실측 이전. 운영 컷은 자체 수집 데이터로 재확정 예정.

## 폴더 구조

| 폴더 | 내용 |
|---|---|
| `data/` | MAUS raw → HRV 창 csv (`maus_reprocess.py` → `maus_our_*s.csv`, `maus_merge_nback.py` → `maus_hrv_*s.csv`) |
| `model/` | 신호처리(`ppg_pipeline.py`), 판정(`stress_judge.py`), 번들 생성(`maus_build_v5.py`), 서빙 모델 `ppg_stress_base_maus_60s.pkl` |
| `eval/` | ablation·CI, 쌍대조, 3클래스 검증, 관찰구간 스크립트와 결과 csv(기준값) |
| `server/` | 서버 — 2차 AWS용 `server_rds.py`(FastAPI, RDS+S3)·`deploy.sh`·`package_model.py`·`requirements-serve.txt`·`ppg_measure.sql`·`.env.example`, 1차 Render용 `server_sheet.py`·`Procfile`, 측정 웹(`index.html`). 배포 시 `model/`의 pkl·`ppg_pipeline.py`·`stress_judge.py`를 같은 폴더에 둘 것 |
| `docs/` | v5 보고서, 2차 입출력·저장 규격(`2차_모델입출력규격_HRV.md`), 서버 배포 설명서(`README_서버배포.md`) |

## 환경·기술 스택

- **언어.** Python 3.11 (repo `.python-version` = 3.11.9, 운영 Render/RDS 동일)
- **서빙.** FastAPI · uvicorn (`server_rds.py`, `POST /measure` · `GET /health`)
- **모델·신호처리.** scikit-learn 1.8.0 고정(pkl 저장 버전) · numpy · scipy
- **저장.** PostgreSQL(RDS) · S3(원파형) · psycopg2 · boto3
- **배포.** 1차 Render / 2차 AWS EC2
- 분석·재학습 `pip install -r requirements.txt`, 서빙 `pip install -r server/requirements-serve.txt`.

```bash
pip install -r server/requirements-serve.txt
cd server && cp .env.example .env     # DB_*·PPG_S3_BUCKET·ALLOWED_ORIGIN 입력
uvicorn server_rds:app --host 0.0.0.0 --port 8002
# 확인: curl localhost:8002/health  (model_loaded·db true면 정상)
```

> 🔑 **자기 인스턴스 ↔ 운영 서버.** 이 폴더로 자기 복제본은 띄울 수 있으나, 운영 서버의 비밀(실 DB 비번·AWS 키·인증 토큰)은 레포에 없습니다. 전부 `.env`(= `server/.env.example` 복사)와 배포 대시보드에만 존재, git 미포함. DB_* 미설정 시 저장만 생략되고 `/measure` 판정은 동작.

## 데이터베이스 (서빙 저장소)

PostgreSQL(운영 AWS RDS). 측정 1회 = `ppg_measure` 1행, 1차 키보드 테이블과 `user_id` 조인.

```bash
psql -h <host> -U <user> -d <db> -f server/ppg_measure.sql
```

주요 컬럼 (전체 정의·주석은 [`server/ppg_measure.sql`](server/ppg_measure.sql)):

| 그룹 | 컬럼 |
|---|---|
| 식별 | `id`(PK=measurement_id) · `user_id`(조인 키) · `timestamp` · `trigger` |
| 주관 | `self_ox` · `self_level`(1–5) · `attempt` |
| HRV ★모델 | `mean_hr` · `rmssd` · `sdnn` · `pnn50` (+ `mean_rr` `sd1` `sd2` `lf` `hf` `lf_hf` `lf_reliable` `record_seconds`) |
| 품질(SQI) | `skew_sqi` · `band_power_ratio` · `hr_spectral_est` · `n_beats` · `removed_ratio` |
| 판정 | `score`(0–100) · `verdict`(deny/observe/confirm) · `grade`(저/관찰/고, 경계 38.5·65.7) · `used_reference` · `model_version` |
| 메타·포인터 | `fps` · `n_samples` · `status` · `s3_key`(원파형 S3 키) |

`status=ok`일 때만 HRV·판정이 채워지고, 나머지는 NULL. `idx_ppg_measure_user_id`로 조인 조회.

## 재현 순서

모든 스크립트는 `data/` 폴더에서 실행. 스크립트 간 import가 있어 `model/`·`eval/`을 경로에 포함. 출력은 `data/`에 생성, `eval/`·`model/`의 파일과 비교.

```bash
cd data
export PYTHONPATH="../model:../eval"          # Windows PowerShell: $env:PYTHONPATH="..\model;..\eval"
```

1. **MAUS raw 다운로드 → HRV 창 csv** — 출처 [MAUS (IEEE DataPort)](https://ieee-dataport.org/open-access/maus-dataset-mental-workload-assessment-n-back-task-using-wearable-sensor), DOI 10.21227/q4td-yd35 · 파일 `Data/Raw_data/<피험자>/inf_ppg.csv`, `inf_resting.csv` (22명)
   ```bash
   python maus_reprocess.py  <raw_root>    # → maus_our_{30,60,120}s.csv  (label 0=0-back+rest, 1=2·3-back)
   python maus_merge_nback.py <raw_root>   # → maus_hrv_{30,60,120}s.csv (nback 0/2/3/rest 보존)
   ```
2. **서빙 모델 생성** (기존 pkl과 값 비교 출력)
   ```bash
   python ../model/maus_build_v5.py ppg_stress_base_maus_60s.pkl ../model/ppg_stress_base_maus_60s.pkl
   ```
3. **ablation · CI** (창 단위 / 사람 단위 부트스트랩 1000회, seed 0)
   ```bash
   python ../eval/maus_feature_eval.py 60
   python ../eval/maus_feature_eval.py 30   # 30초 비교 (0.712)
   python ../eval/maus_window_eval.py       # 창 길이 30/60/120초 비교 (3피처)
   ```
4. **3클래스 검증 → 점수 → 관찰구간**
   ```bash
   python ../eval/maus_3class_loso.py
   python ../eval/maus_add_score.py
   python ../eval/hrv_band_cutoff.py       # → hrv_band_assigned.csv
   ```
5. **쌍대조** (4피처 − 3피처, 사람 단위 부트스트랩)
   ```bash
   python ../eval/paired_diff.py 60
   ```

2026-10-24 기준 위 순서를 requirements 환경에서 실행, 모든 출력 csv와 pkl 값이 동봉 파일과 일치함을 확인.

## 재현되는 숫자

| 항목 | 값 |
|---|---|
| LOSO AUC (4피처, 60초, 757창·22명) | **0.722** — 사람 단위 95% CI 0.645–0.797 (창 단위 0.683–0.760) |
| (참고) 30초 창 LOSO AUC (4피처, 1508창·22명) | **0.712** — 사람 단위 95% CI 0.641–0.780 (창 단위 0.684–0.740) |
| HR 추가 효과 (4피처 − 3피처) | **+0.065** — 쌍대조 95% CI +0.005–+0.121, 1000회 중 98.2% 개선 |
| 관찰구간 (SENS/SPEC 0.85) | 저 < **38.5** ≤ 관찰 < **65.7** ≤ 고 |
| 콜드스타트(첫 측정, 인구 기준 z-score) | **0.579** — 95% CI 0.536–0.620. 개인 측정이 쌓이면 shrinkage 로 0.722 까지 상승 |
| Youden 컷 (참고) | 49 |
| 3클래스(0/2/3-back) | **기각** — macro-F1 0.36. 중간 난이도(2-back)가 저·과 어느 쪽과도 잘 갈리지 않습니다(정답 51/220). 저↔과 직접 오분류는 20.6%로 낮아 순서 구조는 유지되고, 이진(저 vs 중+과)으로 합치면 AUC 0.649로 회복된다 |

## 데이터

MAUS 원본과 그로부터 추출한 결과 csv(`data/maus_our_*.csv`, `maus_hrv_*.csv`, `eval/*.csv`) 모두 재배포 제한으로 비포함. 위 출처에서 원본을 받은 뒤 1단계 스크립트(`maus_reprocess.py`, `maus_merge_nback.py`)로 결과 csv를 재생성하면 이후 전 단계가 그대로 재현됩니다.

## 배포·저장 (2차)

측정웹(`server/index.html`) + QR → 서버 `POST /measure`(원파형 → HRV → 판정) → RDS `ppg_measure` 1행 + S3 원파형 저장, 1차와 `user_id` 조인. 공감챗봇과 동일 구조(모델 패키지 S3 `models/` → EC2 수신 → FastAPI 서빙).

> 🔒 **실서비스 전 필수 TODO — 토큰 서명 인증.** `/measure`가 요청의 `user_id`를 그대로 신뢰(내부 테스터 단계). CORS는 브라우저만 차단하고 curl 직접 호출은 차단 불가 → 서버 주소만 알면 타인 ID로 가짜 측정 삽입 가능. 실서비스 전 kit·측정웹·서버 3곳에 서명 토큰(user_id+만료) 검증 추가 필요.

상세 배포 순서·권한·입출력 규격: [`docs/README_서버배포.md`](docs/README_서버배포.md), [`docs/2차_모델입출력규격_HRV.md`](docs/2차_모델입출력규격_HRV.md).

## 한계

- 실험실 N-back 데이터(MAUS 22명) 기준. 폰 카메라 30fps 실측으로의 이전은 보장되지 않습니다.
- 관찰구간·컷은 자체 수집 데이터로 재확정 예정.

## 라이선스

- 코드: [MIT](LICENSE).
- 학습 데이터(MAUS): 출처의 재배포 제한을 따르며 레포에 미포함(직접 수령). 포함된 서빙 모델 `.pkl`은 MAUS로 학습된 파라미터.
- CarePong 사용자 데이터: 비공개, 미포함.

---

<a id="english"></a>
# 🇬🇧 English

## Overview

Extracts 4 HRV features (mean_hr · rmssd · sdnn · pnn50; 60-s window, personal z-score) from finger PPG (phone camera 30fps) and produces a 0–100 stress score via logistic regression. The **Stage 2 (HRV physiological) track** of 2-track stress sensing, complementing Stage 1 (keyboard/mouse behavior, [`keyboard-mouse/`](../keyboard-mouse/)) with a physiological signal.

- **Performance.** MAUS 22 subjects, **person-level LOSO AUC 0.722** (upper bound once a personal baseline exists). The **first measurement is 0.579**.
- **Input & decision.** raw waveform → HRV → low/observe/high verdict (bounds 38.5·65.7) → RDS·S3 storage.

```mermaid
flowchart LR
    A["📷 Finger PPG<br/>raw waveform (phone 30fps)"] --> B["Signal processing<br/>ppg_pipeline"]
    B --> C["HRV 4 features<br/>mean_hr·rmssd·sdnn·pnn50<br/>60s · personal z-score"]
    C --> D["Logistic regression<br/>stress_judge"]
    D --> E["Score 0–100<br/>low/observe/high"]
    E --> F["RDS ppg_measure<br/>+ S3 raw"]
```

## Validation highlights

- **Evaluated only person-level (LOSO).** Split by subject so one person's windows never mix across train/test (eliminating window-level subject leakage). CIs reported separately for window-level (0.683–0.760) and person-level (0.645–0.797).
- **Features justified by a paired test.** Adding HR was validated with 1000 person-level bootstraps (4-feature − 3-feature +0.065, 98.2% improved) before adoption.
- **Failed hypothesis stated as a rejection.** The 0/2/3-back 3-class task does not separate on HRV (macro-F1 0.36).
- **Limits stated.** Lab N-back (MAUS, 22 subjects), before phone-camera field data. Operational cuts to be re-confirmed on self-collected data.

## Project structure

| Folder | Contents |
|---|---|
| `data/` | MAUS raw → HRV-window csv (`maus_reprocess.py`, `maus_merge_nback.py`) |
| `model/` | signal processing (`ppg_pipeline.py`), scoring (`stress_judge.py`), bundle build (`maus_build_v5.py`), serving model `ppg_stress_base_maus_60s.pkl` |
| `eval/` | ablation·CI, paired test, 3-class validation, observation-band scripts + result csv (reference values) |
| `server/` | server — Stage-2 AWS `server_rds.py` (FastAPI, RDS+S3), `deploy.sh`, `package_model.py`, `requirements-serve.txt`, `ppg_measure.sql`, `.env.example`; Stage-1 Render `server_sheet.py`; measurement web (`index.html`). On deploy, copy `model/` files beside the server |
| `docs/` | v5 report, Stage-2 I/O & storage spec, server deploy guide |

## Environment & tech stack

- **Language.** Python 3.11 (repo `.python-version` = 3.11.9; same on Render/RDS)
- **Serving.** FastAPI · uvicorn (`server_rds.py`, `POST /measure` · `GET /health`)
- **Model & signal processing.** scikit-learn pinned 1.8.0 (pkl save version) · numpy · scipy
- **Storage.** PostgreSQL (RDS) · S3 (raw waveforms) · psycopg2 · boto3
- **Deploy.** Stage 1 Render / Stage 2 AWS EC2
- Analysis/retraining `pip install -r requirements.txt`; serving `pip install -r server/requirements-serve.txt`.

```bash
pip install -r server/requirements-serve.txt
cd server && cp .env.example .env     # fill DB_*·PPG_S3_BUCKET·ALLOWED_ORIGIN
uvicorn server_rds:app --host 0.0.0.0 --port 8002
# check: curl localhost:8002/health  (healthy when model_loaded·db are true)
```

> 🔑 **Your instance ↔ production server.** This repo lets you run your own copy, but production secrets (real DB password, AWS keys, auth tokens) are not in it — they live only in `.env` (copy `server/.env.example`) and the deploy dashboard, never in git. Leave `DB_*` empty and storage is skipped while `/measure` still works.

## Database (serving store)

PostgreSQL (AWS RDS in prod). One measurement = one `ppg_measure` row, joined to the Stage-1 keyboard table on `user_id`.

```bash
psql -h <host> -U <user> -d <db> -f server/ppg_measure.sql
```

Key columns (full definitions/comments in [`server/ppg_measure.sql`](server/ppg_measure.sql)):

| Group | Columns |
|---|---|
| Identity | `id` (PK = measurement_id) · `user_id` (join key) · `timestamp` · `trigger` |
| Subjective | `self_ox` · `self_level` (1–5) · `attempt` |
| HRV ★model | `mean_hr` · `rmssd` · `sdnn` · `pnn50` (+ `mean_rr` `sd1` `sd2` `lf` `hf` `lf_hf` `lf_reliable` `record_seconds`) |
| Quality (SQI) | `skew_sqi` · `band_power_ratio` · `hr_spectral_est` · `n_beats` · `removed_ratio` |
| Verdict | `score` (0–100) · `verdict` (deny/observe/confirm) · `grade` (low/observe/high, bounds 38.5·65.7) · `used_reference` · `model_version` |
| Meta/pointer | `fps` · `n_samples` · `status` · `s3_key` (raw-waveform S3 key) |

HRV/verdict are filled only when `status=ok`, otherwise NULL. Join lookups use `idx_ppg_measure_user_id`.

## Reproduction

Run every script from `data/`; scripts import each other, so put `model/`·`eval/` on the path. Outputs land in `data/` and can be compared to the files in `eval/`·`model/`.

```bash
cd data
export PYTHONPATH="../model:../eval"
```

1. **Download MAUS raw → HRV-window csv** — source [MAUS (IEEE DataPort)](https://ieee-dataport.org/open-access/maus-dataset-mental-workload-assessment-n-back-task-using-wearable-sensor), DOI 10.21227/q4td-yd35; files `Data/Raw_data/<subject>/inf_ppg.csv`, `inf_resting.csv` (22 subjects). → `python maus_reprocess.py <raw_root>` and `python maus_merge_nback.py <raw_root>`
2. **Build serving model** (prints value-comparison vs existing pkl) → `python ../model/maus_build_v5.py ...`
3. **Ablation · CI** (window-/person-level bootstrap ×1000, seed 0) → `maus_feature_eval.py 60` / `30` (0.712) / `maus_window_eval.py`
4. **3-class → score → observation band** → `maus_3class_loso.py` → `maus_add_score.py` → `hrv_band_cutoff.py`
5. **Paired test** (4−3 features, person-level bootstrap) → `paired_diff.py 60`

Full Korean steps with per-command detail are in the Korean section above.

## Reproduced numbers

| Item | Value |
|---|---|
| LOSO AUC (4 feat, 60 s, 757 windows · 22 subj) | **0.722** — person-level 95% CI 0.645–0.797 (window-level 0.683–0.760) |
| (ref) 30-s window LOSO AUC (4 feat, 1508 windows) | **0.712** — person-level 95% CI 0.641–0.780 |
| HR-added effect (4 − 3 feat) | **+0.065** — paired 95% CI +0.005–+0.121, improved in 98.2% of 1000 |
| Observation band (SENS/SPEC 0.85) | low < **38.5** ≤ observe < **65.7** ≤ high |
| Youden cut (ref) | 49 |
| 3-class (0/2/3-back) | **rejected** — macro-F1 0.36 |

## Data

Neither the MAUS raw data nor the result csv derived from it (`data/maus_our_*.csv`, `maus_hrv_*.csv`, `eval/*.csv`) are included — both are redistribution-restricted. Get the raw from the source, regenerate the result csv with the step-1 scripts (`maus_reprocess.py`, `maus_merge_nback.py`), and every later step reproduces as-is.

## Deployment & storage (Stage 2)

Measurement web (`server/index.html`) + QR → server `POST /measure` (raw → HRV → verdict) → store the row in RDS `ppg_measure` and the raw waveform in S3, joined to Stage 1 on `user_id`. Deploy mirrors the chatbot (model package in S3 `models/` → EC2 pulls → FastAPI).

> 🔒 **Required TODO before production — signed-token auth.** `/measure` trusts the request `user_id` (internal-tester stage); CORS blocks browsers but not direct curl, so anyone who knows the URL could write fake measurements under another ID. Add signed-token (user_id + expiry) verification across kit · web · server before launch.

Full deploy steps, permissions and I/O spec: [`docs/README_서버배포.md`](docs/README_서버배포.md), [`docs/2차_모델입출력규격_HRV.md`](docs/2차_모델입출력규격_HRV.md).

## Limits

- Based on lab N-back data (MAUS, 22 subjects); no guarantee it transfers directly to phone-camera 30fps field data.
- Observation band / cuts to be re-confirmed on self-collected data.

## License

- Code: [MIT](LICENSE).
- Training data (MAUS): governed by the source's redistribution terms and not included (obtain directly). The bundled serving `.pkl` is parameters learned from MAUS.
- CarePong user data: private, not included.

---

*CarePong team project — Stage 2 modeling & serving (DA): Hyeyoon Park (박혜윤).*
