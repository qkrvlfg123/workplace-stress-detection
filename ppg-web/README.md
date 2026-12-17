[🇰🇷 한국어](#한국어) ｜ [🇬🇧 English](#english)

![HTML5](https://img.shields.io/badge/HTML5-E34F26?logo=html5&logoColor=white) ![JavaScript](https://img.shields.io/badge/JavaScript-F7DF1E?logo=javascript&logoColor=black) ![no framework](https://img.shields.io/badge/no%20framework-vanilla-success)

# carepong-ppg-web — 손가락 PPG 측정 웹

폰 카메라로 손가락 PPG를 60초 측정하는 모바일 웹 · Mobile web that captures 60-s finger PPG with a phone camera (CarePong Stage 2 front)

---

<a id="한국어"></a>
# 🇰🇷 한국어

## 개요

CarePong 2차 **손가락 PPG 측정 프론트**. 사용자가 QR로 이 페이지를 열어 폰 카메라에 손가락을 올리면 \~60초 PPG 원파형을 수집해 PPG 서버(`POST /measure`)로 전송하고, 반환된 스트레스 점수·판정(저/관찰/고)을 표시. 모델·판정은 서버([ppg-hrv/](../ppg-hrv))가 담당하며, 이 폴더는 **측정 UI만** 포함.

전체 보고서: [`docs/final_report.md`](../docs/final_report.md) — 이 폴더는 보고서 **§6.3 측정웹(Vercel) + 서버 배포** 에 해당.

**담당.** 측정 설계와 수집·전송 로직(워밍업·카운트다운·품질 점검·전송 규격)은 DA가 만들어 넘겼고, 화면 디자인은 팀에서 받았습니다. `index.html`의 로직은 판정 서버 쪽 원본(`server/index.html`)을 그대로 옮긴 것이고 화면 전환·링·카운트다운 표시만 새 디자인에 맞췄습니다(코드 주석).

```mermaid
flowchart LR
    A["QR 스캔"] --> B["측정 웹 열림<br/>index.html"]
    B --> C["손가락 카메라에<br/>60초 측정"]
    C --> D["원파형 수집<br/>(프레임 → 밝기 시계열)"]
    D --> E["POST /measure<br/>(PPG 서버)"]
    E --> F["점수·판정 표시<br/>저/관찰/고"]
```

## 측정 흐름 · 서버 역할 분담

폰은 원파형 수집·전송만 하고 계산하지 않습니다. 산출·판정·저장은 전부 서버(Render) 몫.

- `POST /measure` — 원파형 수신 → HRV 파생변수 산출 → 판정.
- 저장 — RDS `ppg_measure`에 결과 저장 + S3에 원파형 보관(`ppg-waveforms/<user_id>/<id>.json`). 원파형을 남기는 이유는 2차 분석 시 재계산 가능성 확보.
- `/health` — 모델·S3·DB 연결 상태 점검(배포 시 전부 true 확인).

## 측정 창 1분

- 사용자 순응(가만히 손끝을 대고 있기) 기준으로 1분이 현실적 상한.
- 동시에 시간영역 HRV(RMSSD·SDNN·pNN50)가 유의해지는 최소 시간이기도 합니다.
- 주파수영역(LF·HF)은 1분 창에서 불안정해 쓰지 않습니다.

## 성능 (모델 레포 소관)

판정 모델의 성능 수치는 이 폴더가 아니라 `ppg-hrv/` 소관 — LOSO AUC **0.722**(개인 안정기준이 쌓인 개인화 상한) · **0.579**(신규 사용자의 첫 측정, 콜드스타트). 산출·검증 내역은 [ppg-hrv/](../ppg-hrv) 참조.

## 판단 기록

측정 프런트에서 내린 선택과 그 이유. `(기록)`은 방법론·검증 보고서(§5\~6)에 있는 값, `(코드: index.html)`은 이 폴더 코드에서 직접 읽은 값.

**측정 시간 60초.** 손끝을 가만히 대고 있는 순응 기준으로 1분이 현실적 상한이고, 동시에 시간영역 HRV가 유의해지는 최소 시간대. 창 길이 비교에서 30초 0.641 · 60초 0.657 · 120초 0.679로 짧은 쪽이 낮지만 95% CI가 크게 겹쳐 손실이 뚜렷하지 않습니다 (기록). 코드는 워밍업 3초 + 측정 60초이고, 접촉·맥박이 확인된 뒤에야 카운트다운이 시작됩니다 (코드: `index.html` `WARMUP`·`DURATION`).

**폰에서 계산하지 않고 원파형 전송.** 폰은 프레임 밝기 시계열만 모아 서버로 보냅니다. 같은 신호처리 코드(`ppg_pipeline`) 하나가 학습 재처리와 배포 판정을 모두 담당해야 학습 피처 = 배포 출력이 유지되는 구조이고, 기기·브라우저마다 다른 계산 결과가 섞이지 않습니다 (기록). 원파형은 S3에 남겨 2차 분석 때 다시 계산할 수 있게 둡니다 (기록). 폰에서 계산하는 것은 화면에 띄우는 심박수와 전송 전 1차 품질 점검뿐 (코드: `index.html`).

**QR 진입.** 측정 ID와 서버 주소를 쿼리 파라미터(`user`·`server`)로 넘겨, 사용자가 회원번호를 직접 치는 단계를 생략합니다. 수기 입력은 QR 없이 들어온 경우의 대체 경로로 남기고, 형식은 `CP-` + 16진수 8자리만 통과시킵니다. `server` 파라미터는 페이지 내 기본 주소와 일치할 때만 받아들여 임의 주소 주입을 막습니다 (코드: `index.html`).

**측정 전 워밍업과 호흡 안내.** 접촉 직후 구간은 밝기가 아직 안정되지 않아, 워밍업 3초 동안 접촉 여부와 맥동을 확인한 뒤 본 측정으로 넘어갑니다. 맥동 확인은 최근 3초 구간의 자기상관이 0.35 이상일 때 통과 (코드: `index.html`). 호흡 안내 문구는 측정 내내 "평소대로 호흡"으로 고정하고 호흡 속도를 유도하지 않습니다. 판정이 그 사람의 평소(안정) 측정과 비교하는 개인 기준선 구조라, 측정마다 호흡 조건을 같게 두어야 비교가 성립 (기록).

**신호 품질 미달 시 재측정.** 품질이 나쁜 창에서 나온 HRV는 아티팩트 때문에 RR이 흔들려 점수가 실제 상태와 무관하게 움직입니다. 더해서 `status='ok'`이고 등급이 '저'인 측정은 그 사용자의 안정 기준선으로 쌓이므로 (기록), 불량 창을 통과시키면 이후 판정까지 함께 오염됩니다. 그래서 중간에 신호가 끊기면 측정을 처음부터 다시 시작하고, 끝까지 간 뒤에도 기준 미달이면 서버로 보내지 않고 재측정을 안내합니다 (코드: `index.html`).

## 신호 품질 기준

측정 중 게이트(이 폴더)와 서버 판정 게이트(모델 레포)가 따로 있습니다.

측정 중·전송 전 (코드: `index.html`)

| 항목 | 값 |
|---|---|
| 접촉 판정 | 적색 채널 평균 > 70 이고 적색 > 녹색 × 1.05 |
| 맥동 확인(워밍업·측정) | 최근 3초 구간 자기상관 ≥ 0.35, 탐색 범위 40\~180 bpm |
| 신호 불량 지속 | 1.5초 이상 지속되거나 접촉 끊김 누적 3초 초과 시 처음부터 재시작 |
| 재시작 한도 | 2회, 세션 전체 150초 초과 시 중단 |
| 전송 직전 점검 | 보정 RR ≥ 4개 이고 로컬 추정 심박 40\~180 bpm, 미달이면 전송하지 않음 |

피크 검출 임계는 폰 카메라 약신호에 맞춰 낮춰 둔 값(1차 0.08, 정제 0.06)이며 코드 주석에 원래 값(0.15·0.12)이 함께 적혀 있습니다 (코드: `index.html`).

서버 판정 게이트 — 보고서 기준값과 폰 입력용 완화값이 다르므로 둘을 함께 적습니다.

| 항목 | 보고서 기준 (기록) | 배포 코드 값 (코드: `ppg-hrv/model/ppg_pipeline.py`) |
|---|---|---|
| 왜도 SQI | > 0 | > −1.5 |
| 심박대역 파워 비율 | > 0.5 | > 0.2 (대역 0.7\~3.5Hz) |
| 추정 심박 | 40\~180 bpm | 40\~180 bpm |
| RR 제거 비율 창 폐기 | > 30% | > 50% |

완화 이유는 코드 주석에 적힌 대로 임상 접촉식 기준을 폰 카메라 신호에 그대로 적용하면 과하게 거절되는 점입니다. 서버가 `low_quality` 또는 `insufficient_beats`를 반환하면 이 페이지는 점수를 표시하지 않고 재측정을 안내합니다 (코드: `index.html`).

## 확인한 것 / 확인하지 못한 것

확인한 것 (전부 MAUS 접촉식 손끝 PPG·실험실 기준, 기록)

- 사람 단위 LOSO AUC 0.722(개인 안정기준이 쌓인 개인화 상한) · 0.579(첫 측정, 콜드스타트).
- 평균심박 추가 효과 +0.065, 사람 단위 쌍대조 95% CI +0.005\~+0.121.
- 라벨을 섞으면 0.452로 내려가 구조적 누수가 없습니다.
- 저/중/과 3클래스 분류는 기각(macro-F1 0.36), 2클래스 + 회색지대로 확정.

확인하지 못한 것

- **폰 카메라로 직접 측정한 데이터로는 성능을 검증하지 못했습니다. 가장 큰 한계.** 위 수치는 접촉식 PPG·실험실 조건이고, 이 페이지가 쓰는 자유환경·30fps 카메라 신호에서 같은 성능이 난다는 보장이 없습니다 (기록).
- 점수 구간 경계 38.5·65.7과 이진 컷은 MAUS 분포에서 산출한 값이라, 자체 측정이 쌓이면 재확정 대상 (기록).
- 자유환경에서의 측정 성공률과 반복 측정 재현성(같은 상태를 연속 측정했을 때 구간 일관성)은 미점검 항목 (기록).
- 행동(1차)과 HRV(2차)를 합친 2층 융합은 같은 사람에게서 동시 수집한 데이터로 평가한 적이 없어, 현재는 설계 가설 (기록).

## 서버와의 관계

측정 프런트는 이 폴더, 원파형을 받아 판정하는 서버는 [ppg-hrv/](../ppg-hrv)의 `server/server_rds.py`(FastAPI, Render 배포). 역할 경계는 아래와 같습니다.

| 구분 | 이 폴더 (`index.html`) | 서버 레포 (`server/server_rds.py`) |
|---|---|---|
| 하는 일 | 카메라 프레임 → 밝기 시계열 수집, 품질 1차 점검, 전송, 결과 표시 | 원파형 → HRV 산출 → 개인 기준선 적용 → 점수·등급 → RDS·S3 저장 |
| 전송 내용 | `user_id` · `fps` · `trigger` · 자가보고(`self_ox`·`self_level`) · `attempt` · `waveform` (코드: `index.html`) | — |
| 받는 내용 | `status` · `score` · `grade` (코드: `index.html`) | — |
| 모델·임계값 | 없음 | `model/ppg_stress_base_maus_60s.pkl` · `model/stress_judge.py` |

판정 근거와 설계 선택은 서버 레포의 `docs/decision_log.md`에 정리돼 있습니다.

## 폴더 구조

```
carepong-ppg-web/
└── index.html     # 측정 웹 단일 페이지 (측정 UI + 카메라 PPG 수집 + 서버 전송)
```

## 환경·기술 스택

- **언어.** HTML · CSS · JavaScript (프레임워크 없음, 단일 `index.html`)
- **측정.** `getUserMedia` 카메라 API → 프레임 밝기 시계열로 PPG 원파형 추출
- **폰트·아이콘.** Pretendard(CDN) · 아이콘 base64 인라인(외부 의존 최소화)
- **배포.** 정적 호스팅(Vercel). 측정 서버 주소(`<PPG_SERVER_URL>`)는 레포에 두지 않고 배포 때 주입합니다: `window.PPG_SERVER_URL` → 페이지의 `DEFAULT_SERVER`(QR `server=` 파라미터는 주입된 그 주소만 허용). 비워 두면 서버 전송 없이 심박수만 로컬 계산
- **서버 연동.** `POST /measure`로 원파형·`user_id`·자가보고 전송 → 점수·판정 수신

## 실행

```bash
# 로컬 미리보기 (아무 정적 서버)
python -m http.server 5500      # → http://localhost:5500
```
- 실제 측정은 **HTTPS + 카메라 권한** 필요(브라우저 정책). 배포는 Vercel 등 정적 호스팅에 `index.html` 하나 업로드.

## 직접 열어 보는 방법

빌드 과정이 없는 단일 정적 페이지라, 위 정적 서버로 열면 그대로 뜹니다. 카메라 API는 보안 컨텍스트에서만 동작하므로 `localhost` 또는 HTTPS로 열어야 하고, `file://`로 직접 열면 카메라를 잡지 못합니다.

서버 없이 열었을 때 동작하는 범위 (코드: `index.html`)

| 동작 | 서버 없이 |
|---|---|
| 시작 화면 · 사용방법 · 회원번호 검증 | 동작. `CP-` + 16진수 8자리 형식이어야 측정 시작 |
| 연결 상태 표시 | "오프라인 — 심박수만 측정돼요"로 표시 |
| 카메라 미리보기 · 플래시 · 워밍업 · 60초 카운트다운 · 파형 그리기 | 동작 |
| 측정 종료 후 심박수 | 표시. 페이지가 자체 계산한 로컬 추정값 |
| 스트레스 점수 · 저/관찰/고 등급 | 미표시. 서버 응답이 없으면 점수 영역 자체가 숨겨진다 |

손끝 PPG는 폰 후면 카메라와 플래시를 함께 덮는 조건을 전제하므로, 데스크톱 웹캠으로는 접촉 판정을 통과하기 어렵습니다. 전체 흐름을 보려면 폰 브라우저로 여는 쪽이 맞습니다.

서버를 직접 띄워 붙이려면 페이지 내 기본 서버 주소를 자기 주소로 바꿔야 합니다: `server` 쿼리 파라미터는 기본 주소와 일치하는 값만 받도록 돼 있어, 쿼리로는 다른 주소를 넣을 수 없습니다 (코드: `index.html`). 서버 실행 절차는 [ppg-hrv/](../ppg-hrv)의 README 참조.

> 🔒 측정값·`user_id`는 서버로 전송. 서버 측 토큰 서명 인증은 [ppg-hrv/](../ppg-hrv)의 실서비스 TODO 참조. 이 폴더엔 키·비밀값 없음.

## 라이선스

- 코드: [MIT](LICENSE).
- 폰트: 각 CDN에서 로드(해당 폰트 라이선스). 키·비밀값·사용자 데이터 비포함.

---

<a id="english"></a>
# 🇬🇧 English

## Overview

The **finger-PPG measurement front-end** for CarePong Stage 2. The user opens this page via QR, places a finger on the phone camera, and \~60 s of raw PPG waveform is captured and sent to the PPG server (`POST /measure`); the returned stress score and verdict (low/observe/high) are shown. The model and scoring live on the server ([ppg-hrv/](../ppg-hrv)); this repo contains **only the measurement UI**.

```mermaid
flowchart LR
    A["Scan QR"] --> B["Measurement web opens<br/>index.html"]
    B --> C["Finger on camera<br/>~60 s"]
    C --> D["Capture raw waveform<br/>(frames → brightness series)"]
    D --> E["POST /measure<br/>(PPG server)"]
    E --> F["Show score & verdict<br/>low/observe/high"]
```

## Project structure

```
carepong-ppg-web/
└── index.html     # single-page measurement web (UI + camera PPG capture + server call)
```

## Environment & tech stack

- **Language.** HTML · CSS · JavaScript (no framework, single `index.html`)
- **Capture.** `getUserMedia` camera API → PPG raw waveform from per-frame brightness
- **Font/icons.** Pretendard (CDN) · icons inlined as base64 (minimal external deps)
- **Deploy.** static hosting (Vercel). The server address (`<PPG_SERVER_URL>`) is not stored in the repo but injected at deploy time — `window.PPG_SERVER_URL` feeds the page's `DEFAULT_SERVER` (the QR `server=` parameter only accepts that injected address). Left empty, the page computes heart rate locally and sends nothing
- **Server link.** `POST /measure` sends raw waveform · `user_id` · self-report, receives score & verdict

## Run

```bash
# local preview (any static server)
python -m http.server 5500      # → http://localhost:5500
```
- Real measurement needs **HTTPS + camera permission** (browser policy). To deploy, drop the single `index.html` on Vercel or any static host.

> 🔒 Measurements and `user_id` are sent to the server. For server-side signed-token auth, see the production TODO in [ppg-hrv/](../ppg-hrv). No keys or secrets live in this repo.

## License

- Code: [MIT](LICENSE).
- Fonts: loaded from CDNs (under their own licenses). No keys, secrets, or user data included.

---

*CarePong team project — PPG measurement web (DA): Hyeyoon Park (박혜윤).*
