# 실행용 최소 묶음

외부 데이터나 키 없이 바로 돌려 볼 수 있는 것만 모아 둔 폴더. 원본 코드와 문서는 파트 폴더([`keyboard-mouse/`](../keyboard-mouse), [`ppg-hrv/`](../ppg-hrv), [`personalization/`](../personalization))에 있고, 여기에는 그중 실행에 필요한 최소 구성만 둡니다.

| 폴더 | 내용 |
| --- | --- |
| `demo/` | 합성 입력으로 두 모델을 한 번에 실행하는 데모 |
| `keyboard_model/` | 키보드·마우스 모델 추론과 평가. 계수를 내장해 표준 라이브러리만으로 동작합니다 |
| `ppg_hrv/` | PPG 원파형에서 HRV 지표를 뽑아 판정하는 경로 |
| `tests/` | 재실행 결과가 기대값과 같은지 확인하는 검사와 그 검사의 역방향 시험 |

## 실행

```bash
python quickstart/demo/run_demo.py               # 합성 입력으로 두 모델 실행
python quickstart/tests/check_reproducible.py    # 재실행 결과가 기대값과 같은지 확인
python quickstart/tests/selftest_mutations.py    # 위 확인의 역방향 시험 (21가지)
```

두 명령 모두 저장소 최상위에서 실행합니다. 학습과 전체 평가를 다시 돌리려면 SWELL-KW와 MAUS를 각 배포처에서 받아야 합니다. 순서는 [`docs/04_reproducibility.md`](../docs/04_reproducibility.md)에 있습니다.

실측 수집 데이터와 PPG 원파형은 저장소에 없습니다. 데모 입력은 합성 파형.

`selftest_mutations.py`는 이 폴더를 임시 폴더로 복사해 21가지로 일부러 바꾸고 `check_reproducible.py`가 FAIL 을 내는지 확인합니다(19가지 잡힘). 잡히지 않는 2가지는 실측 데이터가 있어야 돌아가는 학습·현장검증 스크립트이며 근거를 스크립트 안에 적어 뒀습니다. 즉 이 검사로 보장되는 범위는 "저장된 모델과 계산 경로가 바뀌지 않았다"까지이고, "그 모델이 데이터에서 다시 나온다"는 별개.
