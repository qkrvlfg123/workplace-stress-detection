# 브라우저 데모 — 1차 행동 모델

`keyboard-mouse/models/model_v1.json` 의 계수를 그대로 써서, 타이핑·마우스 입력에서
업무 과부하 지수를 산출하는 한 페이지짜리 데모. 서버도 빌드 도구도 없습니다.

배포본: <https://carepong-demo.vercel.app>

## 열어 보기

```bash
python -m http.server 8000        # 저장소 최상위에서
# http://127.0.0.1:8000/demo/
```

`file://` 로 직접 열면 브라우저가 모듈과 JSON 읽기를 막아 검사 패널이 뜨지 않습니다.

## 구성

| 파일 | 내용 |
|---|---|
| `index.html` | 페이지 전체. 그림은 SVG 로 직접 그리고 외부 의존성이 없습니다 |
| `model.js` | 추론 모듈. `model_v1.json` 에서 **자동 생성**한 상수 + `predict()` · shrinkage |
| `selftest.js` | 같은 검사의 Node 판 (`node demo/selftest.js`) |
| `validation_samples.json` | 기대값. `keyboard-mouse/models/` 원본의 사본 |
| `figs/` | 보고서 그림 3장 (`docs/figs/` 에서 복사) |

## 계산 경로

`quickstart/keyboard_model/predict.py` 와 같습니다.

```
16피처 → 결측 중앙값 대체 → [shrinkage 개인화] → 표준화
      → 로지스틱 → isotonic 보정(22점) → 지수 0~100 → 컷 50 / 63
```

피처 분류 규칙(어떤 키를 무엇으로 세는지)은 앱에 동봉된 배포 수집기
(`collector.exe`, 팀 저장소 `backend-service/collector/collector.py`)를 따릅니다.
더블클릭은 연속 좌클릭 0.4초 이내, 드래그는 누른 지점에서 20px 이상 떨어져 떼었을 때로 셉니다.

수집기가 두 가지라 구분이 필요합니다. 이 저장소의 `keyboard-mouse/collector/carepong.py` 는
1차 수집에 쓴 별도 GUI 스크립트이고, 그쪽은 `SnDoubleClicked` · `SnDragged` 를 증가시키는
코드가 없어 두 값이 항상 0 으로 나갑니다. 배포 수집기는 둘 다 집계합니다.

## 검사

```bash
node demo/selftest.js
```

세 가지를 봅니다.

1. **이식 일치** — 검증 샘플 5건에서 파이썬 기대값과 `score` · `prob` · `raw_prob` · `level` · 결측 목록이 같은지 봅니다
2. **역방향 시험** — `SnChars` 계수를 일부러 +0.3 틀리게 넣으면 1번이 FAIL 을 내는지 봅니다.
   FAIL 이 안 나오면 검사가 아무것도 보장하지 않으므로 그때도 실패로 끝낸다
3. **사본 동일성** — `demo/validation_samples.json` 이 `keyboard-mouse/models/` 원본과 같은지 봅니다.
   페이지는 사본을 읽으므로, 사본이 밀리면 검사는 통과하는데 페이지는 다른 값을 쓰게 됩니다

같은 검사가 페이지를 열 때 브라우저에서도 돌고, 결과는 "이식 일치 검사" 칸에 그대로 나옵니다.
CI(`.github/workflows/tests.yml`)에서도 돕니다.

## 데모가 배포본과 다른 점

- **창 길이.** 실제는 1분 창. 30분을 기다릴 수 없어 기본값을 1창 = 5초로 압축했다
  (페이지에서 60초로 바꿀 수 있습니다).
- **마우스 집계 범위.** 데스크톱 전체가 아니라 이 페이지 안에서만 집계합니다.

이 둘을 빼면 계산 경로는 같습니다. 입력도 점수도 전송하지 않고 저장하지 않습니다.

## 색

하늘색 `#2e9bcb` · 연두 `#58a02b` (다크 `#3ba3d1` · `#64af35`).
명도 밴드, 채도 하한, 색각 이상 분리도, 일반 시야 분리도, 배경 대비 다섯 항목을
라이트·다크 양쪽에서 통과하는 값으로 잡았습니다. 상태 표시(낮음·관찰·개입)는 색만으로 두지 않고
기호와 한글 라벨을 함께 붙입니다.
