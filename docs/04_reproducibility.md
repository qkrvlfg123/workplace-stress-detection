# 재실행

## 1. 데이터 없이 확인할 수 있는 것

```bash
pip install -r requirements.txt
python quickstart/tests/check_reproducible.py
python quickstart/tests/repro_check.py
```

`check_reproducible.py` 의 확인 항목 4개.

1. 키보드·마우스 추론 결과가 `validation_samples.json`의 기대값과 같습니다
2. `predict.py`에 내장한 계수와 `model_v1.json`이 같은 값
3. 합성 입력 실행 결과가 `quickstart/tests/expected_demo_output.json`과 같습니다
4. 같은 프로세스에서 두 번 실행한 결과가 서로 같습니다

4번은 같은 프로세스 안에서 함수를 두 번 부르는 것이라 실행 조건이 바뀌었을 때 결과가
흔들리는지는 보지 못합니다. 그 부분은 `repro_check.py` 가 맡습니다: `demo/run_demo.py --json`
을 **별도 프로세스로 두 번** 돌리되 조건을 다르게 줍니다.

| 실행 | PYTHONHASHSEED | 작업 폴더 | 바이트코드 |
| --- | --- | --- | --- |
| A | 0 | 임시 폴더 run_a | 생성 |
| B | 12345 | 임시 폴더 run_b | 생성 안 함 |

해시 시드를 바꾸는 것은 집합·사전 순회 순서에 기대는 코드를 드러내기 위해서고, 작업 폴더를
바꾸는 것은 상대 경로나 현재 폴더에 기대는 코드를 드러내기 위해서입니다. BLAS 스레드 수는 양쪽
모두 1로 고정했습니다. 스레드 수가 다르면 합산 순서가 달라져 재현성과 무관한 차이가 섞입니다.

확인 항목은 셋 — 두 실행 모두 정상 종료, A 와 B 의 출력이 바이트 단위로 일치, 실행 A 와
커밋된 기대값 파일이 허용 오차 1e-6 안에서 일치. 기대값 파일과의 대조만 오차를 두는 이유는
그 파일을 만든 환경(Python 3.14 계열)과 CI 환경(3.12)이 달라 마지막 자리가 어긋날 수
있어서입니다. 실행 기록은 [`quickstart/tests/repro_report.md`](../quickstart/tests/repro_report.md).

**이 검사가 무엇을 잡는지**는 `python quickstart/tests/repro_check.py --selftest` 로 확인합니다.
quickstart 를 임시 폴더로 복사해 다섯 곳을 일부러 깨뜨리고 미달이 뜨는지 봅니다. 다섯 가지
모두 잡힙니다.

| ID | 바꾼 내용 | 어긋나는 항목 |
| --- | --- | --- |
| R01 | 합성 파형 seed 를 매 실행 난수로 | A 와 B 가 불일치 |
| R02 | 커밋된 기대값 파일의 지수 +1 | 기대값 대조 |
| R03 | 집합 순회 순서를 출력에 넣음 | A 와 B 가 불일치 |
| R04 | 예시 파일을 현재 폴더 기준 상대 경로로 | 실행 자체가 실패 |
| R05 | 현재 폴더 이름을 출력에 넣음 | A 와 B 가 불일치 |

R03·R04·R05 는 **조건을 바꾸지 않으면 잡히지 않는 변경**. 조건을 되돌려 놓고 돌려 확인한
결과를 적어 둡니다.

- R03 은 두 실행의 해시 시드를 같게(둘 다 0) 두면 A 와 B 가 일치해 통과합니다.
- R05 는 두 실행의 작업 폴더를 같게 두면 통과합니다.
- R04 는 작업 폴더를 `quickstart/` 로 두면 정상 종료합니다(임시 폴더에서만 `FileNotFoundError`).

즉 해시 시드를 바꾸는 것과 임시 작업 폴더에서 돌리는 것이 각각 실제로 잡아내는 것이 있습니다.
조건을 바꾸지 않았다면 이 세 가지는 통과로 지나갔을 변경.

`check_reproducible.py` 쪽 역방향 시험은 `selftest_mutations.py`(21가지 중 19가지 잡힘)가
따로 있습니다.

- 숫자는 허용 오차 1e-6 안에서 비교합니다.
- 합성 PPG는 `seed=0`으로 고정했습니다.
- 기대값 파일은 2026-11-23에 Python 3.14.5, numpy 2.5.0, scipy 1.18.0, scikit-learn 1.9.0에서 만들었고 4개 항목 모두 통과했습니다.
- `requirements.txt`는 모델 번들을 저장한 버전(scikit-learn 1.8.0)에 맞춰 뒀습니다. 다른 버전에서는 번들을 읽을 때 버전 경고가 나옵니다.

## 2. 데이터를 받아야 다시 계산할 수 있는 것

### 키보드·마우스 (SWELL-KW)

```bash
python quickstart/keyboard_model/train/train_v1_model.py "<경로>/Behavioral-features - per minute.xlsx" model_v1_new.json
python quickstart/keyboard_model/eval/methodology_validation.py "<경로>/Behavioral-features - per minute.xlsx"
```

- `train_v1_model.py`: 사람 단위 교차검증 AUC를 출력하고 계수 JSON을 저장합니다. 저장소의 `model_v1.json`과 같은 키를 씁니다.
- `methodology_validation.py` 출력: 보정 전후 Brier, Nested CV AUC, 사람 단위와 무작위 분할의 AUC 및 DeLong 검정.
- 난수는 `random_state=42`로 고정했습니다.
- 분석 당시 기록한 값: Brier 0.217 / 0.220, Nested CV 0.628, 사람 단위 0.621, 무작위 0.657, z = -9.50.

### PPG/HRV (MAUS)

```bash
mkdir work && cd work
export PYTHONPATH="../ppg_hrv:../ppg_hrv/train:../ppg_hrv/eval"

python ../ppg_hrv/train/maus_reprocess.py   <MAUS Raw_data 경로>   # maus_our_{30,60,120}s.csv
python ../ppg_hrv/train/maus_merge_nback.py <MAUS Raw_data 경로>   # maus_hrv_{30,60,120}s.csv
python ../ppg_hrv/train/maus_build_v5.py out.pkl ../ppg_hrv/ppg_stress_base_maus_60s.pkl
python ../ppg_hrv/eval/maus_feature_eval.py 60
python ../ppg_hrv/eval/maus_feature_eval.py 30
python ../ppg_hrv/eval/maus_window_eval.py
python ../ppg_hrv/eval/maus_3class_loso.py
python ../ppg_hrv/eval/maus_add_score.py
python ../ppg_hrv/eval/hrv_band_cutoff.py
python ../ppg_hrv/eval/paired_diff.py 60
```

- Windows PowerShell에서는 `$env:PYTHONPATH="..\ppg_hrv;..\ppg_hrv\train;..\ppg_hrv\eval"`.
- `maus_build_v5.py`는 새로 만든 번들과 저장소의 번들을 계수, 집단 통계, 컷, LOSO AUC 단위로 비교해 출력합니다.
- 부트스트랩은 1000회, seed 0.
- 2026-10-24에 위 순서로 실행해 출력 csv와 번들 값이 일치함을 확인한 기록이 있습니다. 저장소를 정리한 2026-11-23에는 데이터가 없어 다시 돌리지 않았습니다.

## 3. 다시 계산할 수 없는 것

- `train_v1_model.py`는 학습 노트북을 스크립트로 옮긴 것. 저장소를 정리하면서 다시 돌려 보지 못했으므로, 출력 JSON이 `model_v1.json`과 소수점까지 같은지는 확인하지 못했습니다.
- 활동 하한선 비교, 모델 8종 비교, 개인 편차 결합(0.693), 자가보고 라벨 대조(0.482)는 보고서에 기록한 값이며 계산 코드가 이 저장소에 없습니다.
- 서비스 수집 데이터 분석(`quickstart/keyboard_model/field_validation/`)은 코드만 있습니다. 데이터를 공개하지 않으므로 외부에서 다시 계산할 수 없습니다.
  - `verify_staged_auc.py`: 30분 집계와 개인화 단계의 AUC.
  - `02_group_comparison_rhythm.py`: 리듬 파생변수 순열검정(300회, seed 0).
  - 그림을 그리는 스크립트는 Noto Sans CJK 글꼴 경로가 리눅스 기준으로 적혀 있습니다.
  - 개인화 단계 AUC는 스냅샷 시점에 따라 0.585\~0.62 범위로 기록되어 있습니다. README에는 기준 스냅샷(2026-11-02\~03 재추출, 31명, 라벨 157건)의 0.619를 적었습니다.
  - `verify_staged_auc.py`와 `recheck_local.py`를 **보관된 파일**로 돌리면 30분 집계 0.521, 개인화 단계 **0.649**가 나옵니다(두 스크립트 동일). 기록값 0.612 [0.525\~0.698]의 구간 안.
  - 기록값 0.612·0.619는 2026-11-02 라벨 스냅샷 기준인데 그 파일이 남아 있지 않아 재실행할 수 없습니다. 그래서 **지금 재현되는 대표값은 0.649**로 둡니다. 경위는 [07_recheck.md](07_recheck.md).

## 4. 고정한 것

| 항목 | 값 |
|---|---|
| 분할 난수 (키보드) | `random_state=42` |
| 부트스트랩 (PPG) | 1000회, seed 0 |
| 합성 PPG | seed 0, 60초, 30fps |
| 모델 번들 | `base-v5-maus-hr-60s`, scikit-learn 1.8.0 |
| 패키지 버전 | `requirements.txt` |
