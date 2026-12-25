[🇰🇷 한국어](#한국어) ｜ [🇬🇧 English](#english)

![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white) ![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white) ![Transformers](https://img.shields.io/badge/%F0%9F%A4%97%20Transformers-FFD21E)

# 케어퐁 공감챗봇 — 감정분류 모델 (KcELECTRA)

한국어 문장 → 6감정 분류 → 감정별 전략 프롬프트로 LLM이 공감 답변 · Korean emotion classification (6 classes) → strategy routing → empathetic LLM reply

---

<a id="한국어"></a>
# 🇰🇷 한국어

## 개요

한국어 문장을 6감정(기쁨·당황·분노·불안·상처·슬픔)으로 분류하고, 그 감정에 맞춘 전략 프롬프트로 LLM(Bedrock)이 공감 답변을 생성하는 공감챗봇의 **감정분류 파트**. CarePong 팀 프로젝트 중 **감정분류 모델·서빙·프롬프트 설계** 담당(박혜윤, DA).

- **모델.** `beomi/KcELECTRA-base-v2022` 파인튜닝 6감정 분류기.
- **성능.** 다중클래스 **ROC-AUC ≈ 0.93**(세션 홀드아웃 0.9301 / 5-fold 세션 CV 0.9311 ± 0.0008), 정확도 0.71.
- **설계 핵심.** "분류는 분류 모델, 생성은 LLM" 2단 구조 — LLM 단독 감정분류의 한계에 근거해 전용 분류기를 앞단에 배치.
- **전체 보고서.** [carepong-keyboard-mouse-model/docs/final_report.md](../docs/final_report.md) — 이 폴더는 보고서 **PART Ⅶ(§8.1\~8.5) 감정분류 딥러닝 모델(공감챗봇)** 의 모델·검증 파트.
- **판단 기록.** [03_문서/공감챗봇_감정분류_판단기록.md](03_문서/공감챗봇_감정분류_판단기록.md) — 모델·데이터·임계값 선택을 결정 / 이유 / 근거 수치 / 확인한 방법으로 분리해 정리.

```mermaid
flowchart LR
    A["사용자 메시지"] --> B["감정분류기<br/>KcELECTRA<br/>6감정 + 확률"]
    B --> C{"라우팅<br/>중립컷 0.42 · 세부컷 0.55"}
    C --> D["전략 프롬프트 선택"]
    D --> E["LLM (Bedrock)<br/>공감 답변"]
```

## 검증 하이라이트

- **세션 단위 분리로 누수 차단.** 발화를 섞어 나누면 같은 대화가 학습·평가 양쪽에 들어가므로, 세션 식별자(`info.id`)를 그룹 키로 분리했습니다. 기록된 측정값은 세션 단위 홀드아웃 **0.9301**, 5-fold 세션 CV **0.9311 ± 0.0008**(`empathy-chatbot/results/`).
- **재현성·안정성.** 2시드(s42 0.9301 / s123 0.9320, 차이 0.002) + 5-fold 세션 CV std 0.0008.
- **모델 근거 선택.** KcELECTRA 0.9301 vs klue/bert-base 0.9255 (구어체·오타에 강한 베이스).
- **ablation으로 기각.** 감성대화말뭉치 병합은 AUC 0.88로 하락 → 공감형 단독 채택.
- **임계값은 튜닝값(논문값 아님).** 중립컷 0.42 · 세부컷 0.55(Youden's J / F1).
- **감정별 F1.** 기쁨 0.86 · 분노 0.74 · 상처 0.69 · 당황 0.66 · 슬픔 0.63 · 불안 0.62 — 부정 세부감정이 0.6대로 낮아 2단계 라우팅으로 완화.
- **한계 명시.** 완전 nested CV 미수행(세션분리+2시드+5fold로 대체), 부정 세부감정 F1 0.6대.

## 2단계 라우팅

분류기의 top감정·확률을 받아 위에서부터 처음 맞는 규칙의 전략 프롬프트를 고릅니다.

| # | 조건 | 전략 |
|---|---|---|
| 1 | 확률 < **0.42** | 중립 |
| 2 | 감정 = 기쁨 | 긍정 |
| 3 | (부정) 확률 ≥ **0.55** | 그 감정(분노·불안·상처·슬픔·당황) |
| 4 | 그 외(부정·애매) | 통용 |

확신도에 따라 단계적으로 좁히는 구조 — 신호가 약하면 섣불리 부정 전략을 쓰지 않고 중립으로 두고, 부정이 확실할 때만 세부감정 전략으로 들어갑니다. 위기 키워드는 분류를 거치지 않고 즉시 전문기관 안내로 분기하며, 이때 안내 문구는 자살예방상담 109 · 정신건강상담 1577-0199. 전략 문구 8개와 프롬프트 뼈대는 [`02_프롬프트/`](02_프롬프트/) 참조.

## 한계

- 대화 내용을 **서버에 저장하지 않습니다**(세션 내 일시 기억만, 최근 대화만 기기 로컬 참조). 장기 사용자 맥락 축적은 하지 않습니다.
- 공감챗봇 자체는 성능 지표로 평가하는 모델이 아니라, 감지 후 케어의 대화 품질을 위한 구성요소. 분류기만 지표로 검증합니다.

## 폴더 구성

| 폴더 | 내용 |
|---|---|
| `01_코드/` | 추론(`predict.py`) · 서빙(`serve.py`) · 선필터(`gibberish_filter.py`) · 임계값 튜닝(`threshold_tuning.py`) · 배포(`deploy.sh`) |
| `02_프롬프트/` | 공통 프롬프트 + 전략 8종 + 라우팅, 1차 Bedrock 등록용 단일 프롬프트 |
| `03_문서/` | 종합 기술보고서 · 핸드오프 설명서 · 서버 배포 Q&A · 감정전략 설계근거(논문 인용) · API 명세 |
| `04_그림/` | 아키텍처·알고리즘·핸드오프·설계근거 다이어그램 |

파일별 상세: [`README_구성.md`](README_구성.md)

## 환경·기술 스택

- **언어.** Python
- **모델.** KcELECTRA (`beomi/KcELECTRA-base-v2022`) · PyTorch · HuggingFace Transformers
- **서빙.** FastAPI (`POST /classify`, `GET /health`, port 8001) · 무의미입력 선필터
- **생성 LLM.** AWS Bedrock (전략 프롬프트 기반)
- **개발 환경.** 학습·임계값 튜닝 스크립트(`01_코드/`), 배포는 S3→EC2(`deploy.sh`)
- **실행 환경.** `MODEL_DIR`로 모델 폴더 지정 → uvicorn 서빙

```bash
pip install -r 01_코드/requirements.txt
export MODEL_DIR=<감정모델 폴더>          # config · model.safetensors · tokenizer 4파일
uvicorn serve:app --host 0.0.0.0 --port 8001   # 01_코드/ 에서
```

> 🔒 **모델 가중치는 이 폴더에 없음**(용량·공개 보류). `MODEL_DIR` 4파일은 S3 등으로 별도 전달. 코드는 모든 자격증명을 환경변수로 읽으며 하드코딩 키·`.env`·원시데이터는 비커밋.

## 데이터

AI허브 '공감형 대화' 말뭉치(dataSetSn=71305) — 28,638 세션 / 약 221,000 발화, 6감정. **재배포 제한으로 레포에 비포함**(출처에서 직접 수령).

학습·평가는 **세션 단위로 분리**해 같은 대화가 양쪽에 섞이지 않게 누수를 막았습니다. 감성대화말뭉치 병합은 라벨 체계 불일치로 성능이 떨어져 공감형 단독 사용.

## 설계 근거 (요약)

"분류는 분류 모델, 생성은 LLM" 2단 구조 + 감정조건부 전략 프롬프팅은 선행연구에 근거 — LLM 단독 감정분류의 한계, 감정 레이블 주입 시 공감 향상(RE-LLM 2026), 상담 전략 프레임(ESC Framework, ACL 2021). 원문 인용: [`03_문서/`](03_문서/).

## 라이선스

- 코드: [MIT](LICENSE).
- 학습 데이터(AI허브 '공감형 대화'): 출처의 재배포 제한을 따르며 레포에 미포함.
- 모델 가중치: 비공개, 레포에 미포함(별도 전달).

---

<a id="english"></a>
# 🇬🇧 English

## Overview

The **emotion-classification part** of an empathetic chatbot: it classifies a Korean sentence into 6 emotions (joy, embarrassment, anger, anxiety, hurt, sadness), and a strategy prompt tailored to that emotion drives an LLM (Bedrock) to generate an empathetic reply. CarePong team project — **emotion model, serving & prompt design** by Hyeyoon Park (DA).

- **Model.** Fine-tuned `beomi/KcELECTRA-base-v2022`, 6-class.
- **Performance.** Multiclass **ROC-AUC ≈ 0.93** (session holdout 0.9301 / 5-fold session CV 0.9311 ± 0.0008), accuracy 0.71.
- **Design core.** "Classify with a classifier, generate with an LLM" two-stage structure — a dedicated classifier up front, grounded in the limits of LLM-only emotion classification.

```mermaid
flowchart LR
    A["User message"] --> B["Emotion classifier<br/>KcELECTRA<br/>6 emotions + prob"]
    B --> C{"Routing<br/>neutral cut 0.42 · detail cut 0.55"}
    C --> D["Strategy prompt"]
    D --> E["LLM (Bedrock)<br/>empathetic reply"]
```

## Validation highlights

- **Leakage blocked by session-level split.** Shuffling utterances would put the same conversation on both sides, so the split is grouped by session id (`info.id`). Recorded measurements: session holdout **0.9301**, 5-fold session CV **0.9311 ± 0.0008** (`empathy-chatbot/results/`).
- **Reproducibility & stability.** 2 seeds (s42 0.9301 / s123 0.9320, Δ 0.002) + 5-fold session CV std 0.0008.
- **Model chosen on evidence.** KcELECTRA 0.9301 vs klue/bert-base 0.9255 (base robust to colloquial text/typos).
- **Rejected by ablation.** Merging an extra corpus dropped AUC to 0.88 → the empathy corpus alone was kept.
- **Thresholds are tuned (not paper values).** neutral cut 0.42 · detail cut 0.55 (Youden's J / F1).
- **Limits stated.** No full nested CV (session split + 2 seeds + 5-fold CV instead); negative sub-emotion F1 in the 0.6s.

## Repository layout

| Folder | Contents |
|---|---|
| `01_코드/` | inference (`predict.py`) · serving (`serve.py`) · pre-filter (`gibberish_filter.py`) · threshold tuning · deploy |
| `02_프롬프트/` | common prompt + 8 strategies + routing; single Bedrock-registration prompt |
| `03_문서/` | technical report · handoff guide · deploy Q&A · strategy design rationale (paper citations) · API spec |
| `04_그림/` | architecture · algorithm · handoff · design-rationale diagrams |

Per-file detail: [`README_구성.md`](README_구성.md)

## Environment & tech stack

- **Language.** Python
- **Model.** KcELECTRA (`beomi/KcELECTRA-base-v2022`) · PyTorch · HuggingFace Transformers
- **Serving.** FastAPI (`POST /classify`, `GET /health`, port 8001) · gibberish pre-filter
- **Generation LLM.** AWS Bedrock (strategy-prompt based)
- **Development.** training/threshold-tuning scripts (`01_코드/`); deploy S3→EC2 (`deploy.sh`)
- **Runtime.** point `MODEL_DIR` to the model folder → serve with uvicorn

```bash
pip install -r 01_코드/requirements.txt
export MODEL_DIR=<emotion model folder>   # config · model.safetensors · tokenizer (4 files)
uvicorn serve:app --host 0.0.0.0 --port 8001   # from 01_코드/
```

> 🔒 **Model weights are not in this repo** (size / not-yet-public). The 4 `MODEL_DIR` files are delivered separately (e.g. S3). All credentials are read from env vars; no hardcoded keys, `.env`, or raw data are committed.

## Data

AI-Hub "Empathetic Dialogue" corpus (dataSetSn=71305) — 28,638 sessions / \~221,000 speaker utterances, 6 emotions. **Not included due to redistribution restrictions** (obtain from the source).

## Design rationale (summary)

The two-stage "classify with a classifier, generate with an LLM" structure + emotion-conditioned strategy prompting is grounded in prior work — limits of LLM-only emotion classification, empathy gains from injecting emotion labels (RE-LLM 2026), counseling strategy frameworks (ESC Framework, ACL 2021). Citations: [`03_문서/`](03_문서/).

## License

- Code: [MIT](LICENSE).
- Training data (AI-Hub "Empathetic Dialogue"): governed by the source's redistribution terms, not included.
- Model weights: private, not included (delivered separately).

---

*CarePong team project — emotion model, serving & prompt design (DA): Hyeyoon Park (박혜윤). 2-track stress sensing Stage 1 (behavioral): [keyboard-mouse/](../keyboard-mouse).*
