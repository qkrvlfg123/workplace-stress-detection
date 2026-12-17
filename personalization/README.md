[🇰🇷 한국어](#한국어) ｜ [🇬🇧 English](#english)

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white) ![personalization](https://img.shields.io/badge/personalization-shrinkage-success)

# carepong-personalization — 개인화 파이프라인 자동화

shrinkage 개인화 배치·실시간 코드 · shrinkage personalization batch & realtime pipeline (CarePong)

---

<a id="한국어"></a>
# 🇰🇷 한국어

## 개요

1차 재분석 결과를 반영한 2차 서빙·개인화 자동화 코드 모음. 핵심 원리는 하나: **데이터가 쌓일수록(n↑) 기준이 전체 평균에서 본인 기준으로 자동 이동**(`w = n/(n+k)`, shrinkage). 재배포·버전업 없이 자동 정교화.

- **대상.** 1차(키·마우스 과부하) + 2차(손가락 PPG 스트레스) 공통.
- **구성.** 공용 전처리 + 키보드/HRV 각각의 기준선(배치)·개인화(실시간) + DB 스키마 + cron.
- **전체 보고서.** [carepong-keyboard-mouse-model/docs/final_report.md](../docs/final_report.md) — 이 폴더는 보고서 **PART Ⅲ(§4.1\~4.3) 자동화 파이프라인 — 개인화(shrinkage)** 와 **§9.2 자동화 실측 점검** 에 해당.
- **판단 기록.** [docs/decision_log.md](docs/decision_log.md) — 설계 선택을 결정 / 이유 / 근거 수치 / 확인한 방법으로 분리해 정리.

```mermaid
flowchart LR
    N["n = 유저 데이터량"] --> W["w = n / (n+k)"]
    W --> M["μ_eff = w·개인 + (1−w)·전체"]
    M --> Z["z = (x − μ_eff) / 전체 std"]
    Z --> O["모델 입력<br/>(개인 기준)"]
    N -. "n=0 신규" .-> C["전체 평균<br/>(콜드스타트)"]
```

## 폴더 구조

```
personalization/
├─ preprocess/                 # 공용 전처리(재설계 반영)
│  ├─ dedup_aggregate.py       #  · 분단위 중복제거 + 직전 30분 집계
│  └─ label_validity.py        #  · 15분 유효창 플래그 + status 4종 순응률
├─ keyboard/                   # 1차 과부하(키·마우스)
│  ├─ kbd_baseline.py          #  · [배치/새벽] 개인·전체 기준선 → RDS 저장
│  ├─ kbd_personalize.py       #  · [실시간] 직전 30분 → shrinkage 변환 → 모델 입력
│  └─ run_kbd_baseline.sh      #  · cron 래퍼
├─ hrv/                        # 2차 스트레스(손가락 PPG)
│  ├─ hrv_baseline.py          #  · [실시간] 그 유저 안정 HRV 조회
│  ├─ stress_judge.py          #  · [실시간] shrinkage 판정(confirm/observe/deny)
│  ├─ build_hrv_baselines.py   #  · [선택/배치] 개인 기준선 모니터링
│  └─ run_hrv_baseline.sh
├─ schema/ddl.sql              # RDS 테이블(kbd_*, ppg_measure) 생성
├─ deploy/crontab.txt          # cron 등록 예시
├─ .env.example                # DB 접속 환경변수 템플릿
└─ .gitignore                  # .env / *.pem / *.pkl 제외
```

## 환경·기술 스택

- **언어.** Python · Bash(cron 래퍼)
- **DB.** PostgreSQL(RDS) — `schema/ddl.sql`로 테이블 생성
- **실행.** 배치(새벽 cron, `deploy/crontab.txt`) + 실시간(서빙 시 함수 호출)
- **환경변수.** `.env`(= `.env.example` 복사) — git 미포함(`.gitignore`로 `.env`·`*.pem`·`*.pkl` 제외)

## 공통 공식 (키보드·HRV 동일)

```
w = n / (n + k)                        # 개인 비중 (0~1)
μ_eff = w·개인평균 + (1−w)·전체평균       # 중심은 서서히 개인 쪽으로
z = (x − μ_eff) / 전체공통표준편차         # 스케일은 전체 공통 (개인 std로 나누면 역효과)
```
- 중심(평균)은 개인, 스케일(나누는 표준편차)은 전체 공통. 개인 표준편차는 측정이 적을 때 들쭉날쭉해 그걸로 나누면 z가 폭발·불안정해지기 때문입니다.
- 키보드 `K=300` — 하루 활동창 약 135개 기준 약 2일이면 50:50, 2주면 약 86% 개인화. 평가 AUC를 보고 고른 값이 아니라 "안정화에 필요한 관측 수"라는 사전 기준. 실제 달성치는 w 중앙값 0.494(30명 기준)이고, 86%에 이른 사용자는 3명.
- HRV `k=10` — 안정 측정 10회에서 50:50. 안정 측정이 최소 **5회** 미만이면 콜드스타트(인구 기준).
- `n=0`(신규 유저) → `w=0` → 전체 평균(콜드스타트). 신규 ID 발급돼도 자동 적용.
- HRV 쪽 차이: 키보드는 나누는 표준편차로 전체 공통값만 쓰고, HRV는 측정이 희소해 표준편차도 블렌드합니다(`sd = w·개인std + (1−w)·인구std`). 원리는 같고 상수·세부만 데이터 특성에 맞춘 조정.

## 배치 · 서빙 분리

평소값은 수천 창의 집계라 매 판정마다 재계산하면 무겁습니다. 그래서 배치(하루 1회)로 캐시를 갱신하고, 서빙은 그 캐시를 읽어 변환만 합니다.

- **야간 배치 — `keyboard/kbd_baseline.py`.** RDS `windows`(16피처·1분 창)를 훑어 유저별 평균·표준편차·n을 `kbd_personal_baseline`에, 전체 공통 평균·표준편차를 `kbd_global_seed`에 upsert.
- **전처리 일치.** 활동 창만 사용(무활동 제외) + 자동화 세션(`ses_smoke_`) 제외 + 품질이상 계정(중복 과다) 제외.
- **글로벌 기준선은 "1인 1표".** 사람별 평균을 먼저 낸 뒤 그것을 평균해 heavy 유저 쏠림을 막습니다. 단 스케일(표준편차)은 전체 창 기준 유지.
- **실시간 서빙 — `keyboard/kbd_personalize.py`.** 점수 계산 직전 `get_personalized_features(user_id)`가 직전 30분 활동 창 평균 + `kbd_global_seed` + `kbd_personal_baseline`을 읽어 shrinkage 변환만 하고 모델 입력 16-벡터를 반환. 활동·기준선이 전혀 없으면 `None` → 기존 콜드 로직.
- **HRV 기준선은 live 조회.** 별도 기준선 테이블 없이 `hrv/hrv_baseline.py`가 `ppg_measure`에서 그 유저의 안정 측정(`status='ok' AND grade='저'`)을 조회합니다(키보드는 배치 테이블, HRV는 live — 데이터 희소성 차이에 맞춘 설계).

## 검증 · 실측

운영 DB를 직접 조회해, 위 배치·서빙이 코드로만 존재하는 것이 아니라 실제로 돌고 있는지 확인한 결과. 접속 정보·사용자 식별자는 적지 않고 건수·시각만 남깁니다.

| 확인 항목 | 결과 |
|---|---|
| 배치 스케줄 | EC2 cron 매일 KST 04:00 실행 |
| 전체 공통 시드 | 1건 생성(`K=300`) |
| 개인 기준선 | **38명** 생성 |
| 수집 누적 | `windows` **414,771건** |
| 최신 수집 창 | **2026-11-09 18:29** |
| 2차 HRV 적재 | `ppg_measure` **0건** |

- **수집은 끊기지 않았습니다.** 누적 414,771건은 선행 교차검증 시점의 약 14만 건 대비 약 **3배**이며, 최신 창이 조회한 날 당일분까지 들어와 있습니다. 수집 자동화가 가동 중임을 뜻합니다.
- **배치가 실제로 실행됐습니다.** 개인 기준선 38명 **전원의 갱신 시각이 직전 새벽 배치 시각으로 동일**합니다. 코드 배포일이 아니라 바로 전 새벽 배치가 돌아 기준선을 다시 쓴 흔적. 한 번 넣어둔 값이 남아 있는 상태와 구분되는 근거.
- **shrinkage 입력이 실제로 쌓이고 있습니다.** 각 행의 `n`은 `w = n/(n+k)`의 입력이므로, `n`이 큰 사용자일수록 개인 기준 쪽으로 더 당겨집니다. 전체 공통 시드도 1행 있어 신규 사용자의 콜드스타트 기준이 준비된 상태.
- **개인화 효과(1차 실측).** 글로벌 0.570 → 개인화 **0.619** (+0.049).
- **2차 HRV 적재는 대기.** `ppg_measure`는 테이블·판정 코드·S3 설계까지 끝났으나 현재 **0건** — 측정값의 RDS insert·S3 put 연결이 백엔드 작업으로 남아 있어, 실측 적재는 그 연결 이후 시작됩니다.

정한 근거와 확인 절차는 [docs/decision_log.md](docs/decision_log.md)에 결정 단위로 정리.

## 한계

- **개인화 이득의 통계적 유의는 미달.** +0.049는 자체데이터 기준이고, 표본 31명에서 순열검정 **p = 0.10**으로 0.05를 넘지 못합니다. 점추정이 글로벌보다 높고 방향이 공개데이터와 일치한다는 수준으로 읽어야 하며, "통계적으로 입증됐다"고는 말할 수 없습니다.
- **`K`·`k`는 재조정 전제의 사전값.** 평가 지표를 보고 고른 값이 아니라 "안정화에 필요한 관측 수"라는 사전 기준으로 정했습니다. 성능 부풀림을 피하는 선택이지만, 그만큼 현재 데이터 분포에 맞춰 최적화되지도 않았습니다. 데이터가 쌓이면 재조정합니다.
- **2차 HRV 개인화는 실사용 검증 전.** 적재가 0건이라 콜드스타트 경로까지만 확인된 상태. 안정측정이 쌓인 뒤 personal 승격과 개인화 이득이 실제로 재현되는지는 아직 확인하지 못했습니다.

## 재현 범위

레포에는 코드와 스키마만 있고 수집 데이터는 없습니다. 따라서 **외부에서 위 수치를 다시 계산할 수는 없습니다.** 다시 돌릴 수 있는 것과 못 돌리는 것을 구분해 적습니다.

| 대상 | 재현 가능 여부 | 필요 조건 |
|---|---|---|
| `schema/ddl.sql` | 가능 | PostgreSQL 인스턴스만 있으면 테이블 생성까지 그대로 재현 |
| `keyboard/kbd_baseline.py` | 데이터 필요 | `windows` 테이블에 1분 창·16피처가 있어야 기준선 산출 |
| `keyboard/kbd_personalize.py` | 데이터 필요 | 기준선 테이블 + 직전 30분 활동 창 |
| `preprocess/dedup_aggregate.py` | 데이터 필요 | 입력 테이블 필요. 중복제거·30분 집계 규칙 자체는 코드로 확인 가능 |
| `preprocess/label_validity.py` | 데이터 필요 | `self_reports` 테이블 |
| `hrv/hrv_baseline.py` · `hrv/build_hrv_baselines.py` | 데이터 필요 | `ppg_measure`에 안정측정이 있어야 하며, 현재 운영에서도 0건 |
| `hrv/stress_judge.py` | 모델 번들 필요 | 학습 번들(`*.pkl`)이 `.gitignore`로 제외돼 레포에 비포함 |
| 개인화 효과 0.570 → 0.619 | 재현 불가 | 라벨·행동이 모두 있는 자체 수집 데이터 필요. 레포·공개 경로에 비포함 |
| 실측 건수(414,771 등) | 재현 불가 | 운영 DB 조회 결과. 접속 정보는 비공개 |

변환식·상수·제외 규칙은 데이터 없이도 코드에서 그대로 읽을 수 있고, 같은 입력을 넣으면 같은 출력이 나오도록 배치와 서빙이 전처리 모듈 하나를 공유합니다. 재현 가능한 범위는 "규칙의 검증"까지이며, "수치의 재산출"은 수집 데이터를 가진 환경에서만 가능.

## 적용 순서

1. **스키마.** `psql ... -f schema/ddl.sql` — 테이블 생성
2. **환경변수.** `cp .env.example .env` 후 RDS 접속 정보 입력
3. **키보드 서빙.** 모델 점수 직전에 `kbd_personalize.get_personalized_features(user_id)` 1줄 연결
4. **키보드 배치.** `deploy/crontab.txt` 등록(새벽 1회) — 전체 공통 시드 먼저 1회 수동 실행
5. **HRV 서빙.** PPG 서버에서 `hrv_baseline.get_personal_calm_hrv` + `stress_judge.judge_stress` 호출(이미 PPG repo main 반영)
6. 데이터가 쌓이면 끝. 이후는 자동.

> 자세한 배포 위치·방법(S3/EC2/RDS 어디에 무엇을 두는지)은 [DEPLOY.md](DEPLOY.md) 참조.
> 운영 주의: `.env`·`*.pem` 비커밋(.gitignore 처리). DB 접근은 보안그룹에서 서버 IP만 허용.

## 라이선스

- 코드: [MIT](LICENSE).
- 런타임에 CarePong RDS 데이터를 사용하나 레포에 데이터는 비포함. `.env`·비밀값 비커밋.

---

<a id="english"></a>
# 🇬🇧 English

## Overview

Serving/personalization automation for Stage 2, reflecting the Stage-1 re-analysis. One core idea: **as data accumulates (n↑), the reference automatically shifts from the global mean toward the user's own** (`w = n/(n+k)`, shrinkage) — refined automatically, with no redeploy or version bump.

- **Scope.** Shared across Stage 1 (keyboard/mouse overload) + Stage 2 (finger-PPG stress).
- **Components.** shared preprocessing + keyboard/HRV baselines (batch) & personalization (realtime) + DB schema + cron.

```mermaid
flowchart LR
    N["n = user's data volume"] --> W["w = n / (n+k)"]
    W --> M["μ_eff = w·personal + (1−w)·global"]
    M --> Z["z = (x − μ_eff) / global std"]
    Z --> O["model input<br/>(personal baseline)"]
    N -. "n=0 new user" .-> C["global mean<br/>(cold start)"]
```

## Project structure

```
personalization/
├─ preprocess/                 # shared preprocessing
│  ├─ dedup_aggregate.py       #  · per-minute de-dup + last-30-min aggregation
│  └─ label_validity.py        #  · 15-min valid-window flag + 4-status compliance
├─ keyboard/                   # Stage 1 overload (keyboard/mouse)
│  ├─ kbd_baseline.py          #  · [batch/nightly] personal & global baselines → RDS
│  ├─ kbd_personalize.py       #  · [realtime] last 30 min → shrinkage → model input
│  └─ run_kbd_baseline.sh      #  · cron wrapper
├─ hrv/                        # Stage 2 stress (finger PPG)
│  ├─ hrv_baseline.py          #  · [realtime] that user's resting HRV lookup
│  ├─ stress_judge.py          #  · [realtime] shrinkage verdict (confirm/observe/deny)
│  ├─ build_hrv_baselines.py   #  · [optional/batch] personal-baseline monitoring
│  └─ run_hrv_baseline.sh
├─ schema/ddl.sql              # RDS tables (kbd_*, ppg_measure)
├─ deploy/crontab.txt          # cron registration example
├─ .env.example                # DB connection env template
└─ .gitignore                  # excludes .env / *.pem / *.pkl
```

## Environment & tech stack

- **Language.** Python · Bash (cron wrappers)
- **DB.** PostgreSQL (RDS) — create tables with `schema/ddl.sql`
- **Execution.** batch (nightly cron, `deploy/crontab.txt`) + realtime (function calls at serving time)
- **Env vars.** `.env` (copy `.env.example`) — not committed (`.gitignore` excludes `.env`·`*.pem`·`*.pkl`)

## Common formula (same for keyboard & HRV)

```
w = n / (n + k)                        # personal weight (0–1)
μ_eff = w·personal_mean + (1−w)·global_mean   # center drifts gradually toward the person
z = (x − μ_eff) / global_std           # scale stays global (dividing by personal std backfires)
```
- keyboard `k=300` (\~2 active days to half-weight), HRV `k=10` (\~10 resting measurements to half-weight).
- `n=0` (new user) → `w=0` → global mean (cold start). Applies automatically even when a new ID is issued.

## Apply order

1. **Schema.** `psql ... -f schema/ddl.sql`
2. **Env.** `cp .env.example .env`, fill RDS connection
3. **Keyboard serving.** wire `kbd_personalize.get_personalized_features(user_id)` right before scoring
4. **Keyboard batch.** register `deploy/crontab.txt` (nightly) — seed the global baseline once manually first
5. **HRV serving.** call `hrv_baseline.get_personal_calm_hrv` + `stress_judge.judge_stress` from the PPG server (already on the PPG repo main)
6. Done once data accumulates — automatic thereafter.

> Full deploy locations/steps (what goes where on S3/EC2/RDS): see [DEPLOY.md](DEPLOY.md).
> Ops note: never commit `.env` or `*.pem` (handled by .gitignore). Restrict DB access to the server IP via the security group.

## License

- Code: [MIT](LICENSE).
- Uses CarePong RDS data at runtime; no data is included in the repo. `.env`/secrets are not committed.

---

*CarePong team project — personalization pipeline (DA): Hyeyoon Park (박혜윤).*
