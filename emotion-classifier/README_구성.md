# 케어퐁 공감챗봇 — 전체 최신본 묶음

작성: 박혜윤(DA) · 2026-11-12 · 챗봇(감정분류→LLM) 관련 모델링·프롬프트·문서·그림 최신본 총정리

전체 보고서: [carepong-keyboard-mouse-model/docs/final_report.md](../docs/final_report.md) — 이 폴더는 보고서 **PART Ⅶ(§8.1\~8.5)** 에 해당.

## 폴더 구성

### 01_코드 (분류기 서빙 + 배포)
- `predict.py` — 추론 함수(MODEL_DIR 환경변수 자동인식 최신본)
- `serve.py` — FastAPI 서버(POST /classify, GET /health)
- `requirements.txt` — 의존성(transformers 5.14.1대)
- `gibberish_filter.py` — 무의미 입력 선필터
- `threshold_tuning.py` — 중립/세부 임계값 튜닝(Youden's J)
- `collect_model_files.py` — 학습 폴더에서 서빙용 모델 파일만 정리
- `deploy.sh` — S3에서 모델 받아 압축해제→서빙 자동화
- `emotion_chatbot_v2.py` — 앱 측 LLM 호출 참조 코드(OpenAI 키는 환경변수)

### 02_프롬프트
- `공감챗봇_프롬프트_전체세트` (md·docx) — 공통 프롬프트 + 전략 8개 + 라우팅(2차용)
- `공감챗봇_프롬프트_1차_Bedrock등록용.md` — 분류기 없이 단일 프롬프트(1차용)

### 03_문서
- `공감챗봇_감정분류_종합기술보고서` (md·docx) — 데이터·AUC·검증·논문 근거 종합
- `공감챗봇_모델_핸드오프_설명서` (md·docx) — 서버 배포·실행 가이드
- `챗봇모델_배포_서버Q&A` (md·docx) — S3↔EC2, pull/압축해제 등 서버 담당자 Q&A
- `공감챗봇_감정전략_설계근거_원문인용_확장` (md·docx) — ESC·Woebot·Gable·MI 원문 인용
- `케어퐁_공감챗봇_감정분류_API명세서.xlsx` — /classify·/health API 명세

### 04_그림
- `챗봇_딥러닝_모델_아키텍처.png` — KcELECTRA 구조 + 서빙 구성
- `챗봇_딥러닝_모델_알고리즘.png` — 추론 처리 흐름
- `챗봇_모델_핸드오프_구성도.png` — 넘기는 파일 + 배포 흐름
- `공감챗봇_설계근거_2층구조.png` — 논문+상담이론 근거 2층 구조

## ⚠️ 별도 전달 필요 (용량 때문에 이 zip엔 미포함)
- **`emotion_model.zip`** — 학습된 모델 본체(config·safetensors·tokenizer 4파일). 서버 담당자가 S3 models/에 올려야 분류기가 돌아갑니다.

## 핵심 수치 (참고)
- KcELECTRA 6감정 분류기 · 다중클래스 ROC-AUC **0.93** / 5-fold 세션 CV AUC **0.9311±0.0008** / 정확도 0.71 · F1 0.70
- 시드 2개 재현: 0.9301 / 0.9320 · 모델 비교: KcELECTRA **0.9301** > klue/bert-base **0.9255**
- 감정별 F1: 기쁨 0.86 · 분노 0.74 · 상처 0.69 · 당황 0.66 · 슬픔 0.63 · 불안 0.62
- 데이터: AI허브 공감형 대화 28,638 세션 / 약 221,000 발화, 세션 단위 분리로 누수 방지
- 임계값: 중립 0.42 · 세부 0.55 (Youden's J)
- 2차 라우팅: 확률<0.42→중립 / 기쁨→긍정 / 부정&확률≥0.55→세부감정 / 그 외→통용
- 위기 키워드: 분류를 거치지 않고 즉시 자살예방상담 109 · 정신건강상담 1577-0199 안내
