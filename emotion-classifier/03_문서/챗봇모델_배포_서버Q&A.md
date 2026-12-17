# 공감챗봇 감정 분류기 — 서버 배포 Q&A (딥러닝 모델)

> 서버에 모델 붙이는 담당자가 물어본 것 중심으로 정리.
> 핵심: **모델은 여러 파일(폴더) → zip으로 S3에 올리고 → EC2가 받아와(pull) 압축 풀어 서빙.**
> 작성: 박혜윤 (DA) · 2026-10-23

---

## Q1. 여러 파일로 된 모델의 업로드 방법

**모델은 단일 `.pkl`이 아니라 파일 4개가 든 "폴더".** 트랜스포머 모델이라 그렇습니다.

`emotion_model/` 폴더 구성:
| 파일 | 내용 |
| --- | --- |
| `config.json` | 모델 설정 + 감정 라벨 매핑(id2label) |
| `model.safetensors` | 모델 가중치 |
| `tokenizer.json` | 토크나이저 |
| `tokenizer_config.json` | 토크나이저 설정 |

**올리는 법 — 폴더를 통째로 zip → S3 업로드:**
```bash
# 폴더를 zip 하나로 묶어서
zip -r emotion_model_v1_2026-10-21.zip emotion_model/
# S3의 models/ 폴더에 업로드 (버전은 파일명으로)
aws s3 cp emotion_model_v1_2026-10-21.zip s3://<버킷>/models/
```
→ 파일이 여러 개라 **낱개로 올리지 말고 폴더째 zip 1개**로 올립니다. 버전 바뀌면 `_v2_...zip`으로 올리고 경로만 바꾸면 교체 끝.

---

## Q2. 모델 실행 방법 (서빙)

EC2에서 **zip을 받아 압축 풀고 → 추론 코드로 FastAPI 서빙**합니다.

```bash
# ① S3에서 받아오기
aws s3 cp s3://<버킷>/models/emotion_model_v1_2026-10-21.zip .
# ② 압축 해제 → emotion_model/ 폴더 생김
unzip emotion_model_v1_2026-10-21.zip
# ③ 의존성 설치
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
# ④ 서빙 시작 (FastAPI)
uvicorn serve:app --host 0.0.0.0 --port 8001
```

- `predict.py` = 추론 함수(`classify(text)`), `serve.py` = FastAPI(`POST /classify`).
- **CPU에서 동작** — 별도 GPU 불필요.
- `predict.py`는 환경변수 `MODEL_DIR`을 자동으로 읽습니다(없으면 `./emotion_model`). 배포 스크립트가 지정하므로 **경로 손으로 안 맞춰도 됩니다.**
- `transformers`는 학습과 같은 **5.14.1대**로 맞출 것(`tokenizer.json` 로드 때문).

**요청/응답 규격:**
```http
POST /classify   { "text": "오늘 상사한테 깨져서 너무 속상해" }
```
```json
{ "emotion": "슬픔", "confidence": 0.6274,
  "probs": { "분노": 0.1538, "기쁨": 0.0018, "불안": 0.0396,
             "슬픔": 0.6274, "당황": 0.0358, "상처": 0.1415 } }
```
헬스체크: `GET /health` → `{"status":"ok"}`

---

## Q3. 받아오기 로직의 필요 여부 (S3 자동 전송 여부)

**아닙니다. S3는 자동으로 안 보냅니다.** EC2가 **직접 받아오는(pull) 로직**이 필요합니다.

- S3는 "요청해야 주는" 수동 저장소 → push(자동 전송) 없습니다.
- **받아와야(pull) 압축도 풀 수 있습니다**. S3 안에서는 압축이 안 풀립니다. EC2로 내려받은 **뒤** `unzip`.
- 이 "받아오기 → 압축해제 → 서빙"을 한 번에 하는 스크립트가 **`deploy.sh`** (아래 Q5).

**타이밍:** 받아오기·압축해제·로드는 **배포할 때 딱 1번.** 이후 `/classify` 요청마다는 **S3를 다시 건드리지 않고** 메모리에 올라간 모델로 바로 추론.

---

## Q4. 챗봇의 서버 데이터 적재 여부 (로우 데이터 유무)

**거의 안 쌓습니다. 챗봇 분류기는 stateless** — 문장이 들어오면 감정만 반환하고, 아무것도 기억·저장하지 않습니다.

| 무엇 | 어디에 | 비고 |
| --- | --- | --- |
| 챗 원문(대화 내용) | **서버 미저장** | 서버엔 남기지 않습니다 |
| 최근 대화 몇 턴 | **사용자 기기 로컬** | LLM에 맥락 주기 위한 것 → **하루 뒤 자동 삭제(TTL)** |
| 모델 아티팩트(zip) | **S3 `models/`** | 유일하게 S3에 올리는 것 |

- 즉 **"로우 데이터 → S3" 같은 건 챗봇엔 없습니다.** (그건 스트레스/PPG 서비스 쪽 얘기이고, 챗봇과는 별개.)
- S3에 올리는 건 **오직 모델 zip 하나.** 데이터 저장소(raw 버킷·DB)를 따로 둘 필요 없습니다.
- 최근 대화는 서버가 아니라 **사용자 기기에만** 잠깐 있다가 하루 뒤 사라집니다.

---

## Q5. pull 실행 방법 (한 번에 자동화)

`deploy.sh` 안의 **S3 경로 한 줄만** 바꾸고 실행하면 Q2\~Q3가 자동 진행됩니다.

```bash
# deploy.sh 상단
S3_ZIP="s3://<버킷>/models/emotion_model_v1_2026-10-21.zip"   # ← 여기만 수정
MODEL_DIR="./emotion_model"
PORT=8001
```
```bash
bash deploy.sh    # 다운로드 → 압축해제 → 필수파일 확인 → 의존성 → 서빙
```

**사전 조건:**
1. AWS CLI 설치
2. EC2에 S3 읽기 권한 — IAM 역할에 `s3:GetObject`(권장) 또는 `aws configure`
3. 같은 폴더에 `predict.py`·`serve.py`·`requirements.txt`

---

## 한눈에 — 전체 흐름

```
[DA] emotion_model 폴더(4파일) → zip → S3 models/ 업로드 (버전 올릴 때 1회)
                                         │
[서버] deploy.sh ─ ① aws s3 cp(pull) ──▶ ② unzip ──▶ ③ 로드 ──▶ ④ uvicorn 서빙
                                         └ ①~③은 배포 시 1회, 이후 요청은 S3 안 건드림
[요청] POST /classify ──▶ 메모리의 모델로 즉시 추론 ──▶ {emotion, probs}

[데이터] 챗봇은 서버에 안 쌓는다. 최근 대화만 사용자 기기 로컬(하루 TTL) → 자동 삭제.
         S3에 올리는 건 모델 zip 하나뿐.
```

## 담당 경계
- **DA(박혜윤):** 모델 학습·검증, `emotion_model` 아티팩트 제공, 추론 소스(`predict.py`·`serve.py`).
- **서버/인프라:** S3 버킷·IAM, `deploy.sh` 실행 환경, EC2 운영, 백엔드 연동.
