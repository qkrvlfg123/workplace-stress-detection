# -*- coding: utf-8 -*-
"""selftest_mutations.py - check_reproducible.py 의 역방향 시험

재현성 점검이 "OK" 를 출력한다는 사실만으로는 그 점검이 무엇을 막고 있는지 알 수 없습니다.
이 스크립트는 quickstart 폴더를 임시 폴더로 복사해 한 곳씩 일부러 바꾸고,
`tests/check_reproducible.py` 를 그대로 돌려 FAIL 이 나오는지 확인합니다.

보고되지 않는 변경은 점검이 덮지 못하는 범위이므로 근거와 함께 아래에 남깁니다.
원본 파일은 바꾸지 않습니다.

사용:  python tests/selftest_mutations.py
실측 데이터는 쓰지 않습니다. 합성 입력만 쓰는 점검을 대상으로 합니다.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
QS = os.path.dirname(HERE)                       # quickstart/
SKIP_DIRS = {"__pycache__", ".pytest_cache"}


def patch(tmp, rel, old, new, count=1):
    path = os.path.join(tmp, rel)
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    assert src.count(old) == count, f"{rel}: 바꿀 대상이 {count}개가 아닙니다 ({src.count(old)}개)"
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(src.replace(old, new))


# ── 모델과 계수 ─────────────────────────────────────────────────────

def m_model_json(tmp):
    """model_v1.json 의 intercept 를 바꿉니다(predict.py 내장 계수와 어긋남)."""
    patch(tmp, "keyboard_model/model_v1.json",
          '"intercept": 0.47458343189488444', '"intercept": 0.6')


def m_predict_coef(tmp):
    """predict.py 에 내장한 계수 하나를 바꿉니다."""
    patch(tmp, "keyboard_model/predict.py",
          '"intercept": 0.47458343189488444', '"intercept": 0.6')


def m_both_coef(tmp):
    """model_v1.json 과 predict.py 의 intercept 를 같이 바꿉니다(둘은 일치, 결과는 달라짐)."""
    for rel in ("keyboard_model/model_v1.json", "keyboard_model/predict.py"):
        patch(tmp, rel, '"intercept": 0.47458343189488444', '"intercept": 0.6')


def m_cut_intervene(tmp):
    """개입 컷 63 → 70. 지수 65.4 인 예시의 단계가 intervene → observe 로 바뀝니다."""
    for rel in ("keyboard_model/model_v1.json", "keyboard_model/predict.py"):
        patch(tmp, rel, '"cut_intervene": 63', '"cut_intervene": 70')


def m_impute(tmp):
    """결측 대체 중앙값의 첫 값(SnKeyStrokes)을 바꿉니다.

    처음 돌렸을 때 이 변경이 잡히지 않았습니다. 예시 5건 가운데 SnKeyStrokes 가 빠진 입력이
    없어 그 중앙값이 한 번도 쓰이지 않았기 때문입니다. 마우스 활동만 보고된 예시를
    validation_samples.json 에 추가해 16개 중앙값이 모두 쓰이도록 했습니다.
    """
    for rel in ("keyboard_model/model_v1.json", "keyboard_model/predict.py"):
        patch(tmp, rel, '"impute_median": [69.0, 40.0', '"impute_median": [120.0, 40.0')


def m_impute_last(tmp):
    """결측 대체 중앙값의 마지막 값(SnMouseDistance)을 바꿉니다."""
    for rel in ("keyboard_model/model_v1.json", "keyboard_model/predict.py"):
        patch(tmp, rel, ", 7161.1602995]", ", 20000.0]")


def m_impute_mouse_act(tmp):
    """결측 대체 중앙값 중 SnMouseAct(10번째) 값을 바꿉니다."""
    for rel in ("keyboard_model/model_v1.json", "keyboard_model/predict.py"):
        patch(tmp, rel, "0.079042, 12.0, 6.0", "0.079042, 30.0, 6.0")


def m_isotonic_off(tmp):
    """보정(isotonic) 을 건너뛰고 원 확률을 그대로 씁니다."""
    patch(tmp, "keyboard_model/predict.py", "prob = _isotonic(raw_prob)                 # isotonic",
          "prob = raw_prob                            # isotonic")


def m_activity_guard(tmp):
    """활동0 입력을 None 으로 돌려보내는 가드를 없앱니다."""
    patch(tmp, "keyboard_model/predict.py",
          "    if float(ks) + float(ma) == 0:",
          "    if False:")


# ── 기대값 파일 ─────────────────────────────────────────────────────

def m_expected_demo(tmp):
    """tests/expected_demo_output.json 의 값 하나를 바꿉니다."""
    patch(tmp, "tests/expected_demo_output.json", '"stress_score": 62.6', '"stress_score": 60.0')


def m_validation_sample(tmp):
    """validation_samples.json 의 기대 지수를 바꿉니다."""
    patch(tmp, "keyboard_model/validation_samples.json", '"score": 62.6', '"score": 60.0')


# ── PPG·HRV ────────────────────────────────────────────────────────

def m_rmssd(tmp):
    """RMSSD 계산을 제곱평균제곱근에서 표준편차로 바꿉니다."""
    patch(tmp, "ppg_hrv/ppg_pipeline.py",
          '"rmssd": float(np.sqrt(np.mean(diff**2))),',
          '"rmssd": float(np.std(diff, ddof=1)),')


def m_pnn50(tmp):
    """pNN50 기준을 50ms 에서 30ms 로 바꿉니다."""
    patch(tmp, "ppg_hrv/ppg_pipeline.py",
          '"pnn50": float(np.mean(np.abs(diff) > 50) * 100.0),',
          '"pnn50": float(np.mean(np.abs(diff) > 30) * 100.0),')


def m_peak_distance(tmp):
    """피크 최소 간격 기준(최대 심박)을 180 에서 300 으로 올립니다(이중 검출 허용)."""
    patch(tmp, "ppg_hrv/ppg_pipeline.py",
          "def detect_peaks(sig: np.ndarray, fs: float, max_hr: float = 180.0)",
          "def detect_peaks(sig: np.ndarray, fs: float, max_hr: float = 300.0)")


def m_rr_correction(tmp):
    """RR 보정의 허용 오차를 25% 에서 100% 로 늘린다(이상 간격을 그대로 씁니다)."""
    patch(tmp, "ppg_hrv/ppg_pipeline.py",
          "def correct_rr(rr_ms: np.ndarray, tol: float = 0.25",
          "def correct_rr(rr_ms: np.ndarray, tol: float = 1.00")


def m_band_high(tmp):
    """판정 상단 밴드 65.7 → 80. 점수 78 인 예시가 confirm → observe 로 바뀝니다."""
    patch(tmp, "ppg_hrv/stress_judge.py", "BAND_LOW, BAND_HIGH = 38.5, 65.7",
          "BAND_LOW, BAND_HIGH = 38.5, 80.0")


def m_synthetic_seed(tmp):
    """합성 파형의 seed 를 바꿉니다(같은 입력에서 다른 파형)."""
    patch(tmp, "demo/run_demo.py",
          "raw, fps, _truth = pp._make_synthetic_ppg(mean_hr=hr, rmssd_ms=rmssd, seconds=60.0, seed=0)",
          "raw, fps, _truth = pp._make_synthetic_ppg(mean_hr=hr, rmssd_ms=rmssd, seconds=60.0, seed=7)")


# ── 전처리·개인화 ───────────────────────────────────────────────────

def m_shrink_k(tmp):
    """개인화 축소 상수 K 를 300 에서 100 으로 바꿉니다."""
    patch(tmp, "keyboard_model/personalize.py", "DEFAULT_K = 300", "DEFAULT_K = 100")


def m_dedup(tmp):
    """분 단위 중복 제거를 끈다(같은 분 중복 행이 평균에 섞입니다)."""
    patch(tmp, "keyboard_model/preprocess.py",
          "    for _uid, _ts, fd in dedup_minute(rows):",
          "    for _uid, _ts, fd in [(u, t, expand_features(f)) for u, t, f in rows]:")


# ── 덮이지 않는 범위 ───────────────────────────────────────────────

def m_train_script(tmp):
    """학습 스크립트의 하이퍼파라미터를 바꿉니다(실측 데이터가 있어야 돌아갑니다)."""
    import glob
    cands = glob.glob(os.path.join(tmp, "keyboard_model", "train", "*.py"))
    assert cands, "학습 스크립트를 찾지 못했다"
    with open(cands[0], encoding="utf-8") as fh:
        src = fh.read()
    with open(cands[0], "w", encoding="utf-8", newline="") as fh:
        fh.write("# 바꿈: 역방향 시험용\n" + src.replace("random_state=42", "random_state=1"))


def m_field_validation(tmp):
    """현장 검증 스크립트의 단계 구분을 바꿉니다(실측 데이터가 있어야 돌아갑니다)."""
    import glob
    cands = glob.glob(os.path.join(tmp, "keyboard_model", "field_validation", "*.py"))
    assert cands, "현장 검증 스크립트를 찾지 못했다"
    with open(cands[0], encoding="utf-8") as fh:
        src = fh.read()
    with open(cands[0], "w", encoding="utf-8", newline="") as fh:
        fh.write("# 바꿈: 역방향 시험용\n" + src)


# (ID, 바꾼 내용, 적용 함수, 기대)
CASES = [
    ("C01", "model_v1.json 의 intercept", m_model_json, "잡힘"),
    ("C02", "predict.py 내장 intercept", m_predict_coef, "잡힘"),
    ("C03", "두 파일의 intercept 를 같이", m_both_coef, "잡힘"),
    ("C04", "개입 컷 63 → 70", m_cut_intervene, "잡힘"),
    ("C05", "결측 대체 중앙값 첫 값(SnKeyStrokes)", m_impute, "잡힘"),
    ("C05b", "결측 대체 중앙값 마지막 값", m_impute_last, "잡힘"),
    ("C05c", "결측 대체 중앙값 중 SnMouseAct", m_impute_mouse_act, "잡힘"),
    ("C06", "확률 보정(isotonic) 끔", m_isotonic_off, "잡힘"),
    ("C07", "활동0 가드 제거", m_activity_guard, "잡힘"),
    ("C08", "기대값 파일의 지수", m_expected_demo, "잡힘"),
    ("C09", "예시 파일의 기대 지수", m_validation_sample, "잡힘"),
    ("C10", "RMSSD 를 표준편차로", m_rmssd, "잡힘"),
    ("C11", "pNN50 기준 50 → 30ms", m_pnn50, "잡힘"),
    ("C12", "피크 최소 간격 기준", m_peak_distance, "잡힘"),
    ("C13", "RR 보정 허용 오차", m_rr_correction, "잡힘"),
    ("C14", "판정 상단 밴드 65.7 → 80", m_band_high, "잡힘"),
    ("C15", "합성 파형 seed", m_synthetic_seed, "잡힘"),
    ("C16", "개인화 축소 상수 K", m_shrink_k, "잡힘"),
    ("C17", "분 단위 중복 제거 끔", m_dedup, "잡힘"),
    ("C18", "학습 스크립트", m_train_script, "덮이지 않음"),
    ("C19", "현장 검증 스크립트", m_field_validation, "덮이지 않음"),
]

# 기대를 "덮이지 않음" 으로 둔 두 사례의 근거.
#
# C18 (학습 스크립트) - 실측 데이터가 있어야 돌아갑니다.
#   학습 코드는 원본 로그를 읽어 모델을 다시 만드는 경로이고, 그 데이터는 저장소에 없습니다
#   (서버에서 내려와 로컬에만 있습니다). 재현성 점검은 이미 만들어진 model_v1.json 과 그
#   계수가 predict.py 에 같은 값으로 들어갔는지까지만 확인합니다. 즉 "저장된 모델이 바뀌지
#   않았습니다"는 보장은 되지만 "그 모델이 데이터에서 다시 나옵니다"는 보장은 아닙니다.
#
# C19 (현장 검증 스크립트) - 같은 이유로 데이터가 필요합니다.
#   단계별 AUC 를 다시 계산하는 경로이며, 입력이 실측 로그입니다. 문서의 AUC 값은 로컬에서
#   다시 돌려 확인했고 그 기록은 README 에 적어 뒀습니다. 합성 입력만으로는 대조할 상대가 없습니다.


def quickstart_files():
    out = []
    for base, dirs, files in os.walk(QS):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.endswith(".pyc"):
                continue
            out.append(os.path.relpath(os.path.join(base, f), QS).replace("\\", "/"))
    return out


def make_copy(files):
    tmp = tempfile.mkdtemp(prefix="qs_selftest_")
    for rel in files:
        src = os.path.join(QS, rel)
        if not os.path.isfile(src):
            continue
        dst = os.path.join(tmp, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
    return tmp


def run_check(tmp):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([sys.executable, os.path.join(tmp, "tests", "check_reproducible.py")],
                       cwd=tmp, env=env, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=900)
    return r.returncode, r.stdout + r.stderr


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    files = quickstart_files()
    base = make_copy(files)
    try:
        rc, out = run_check(base)
        if rc != 0:
            print("바꾸지 않은 상태에서 이미 FAIL 이 나온다:")
            print(out[-1500:])
            return 1
    finally:
        shutil.rmtree(base, ignore_errors=True)

    rows = []
    for cid, desc, mutate, expect in CASES:
        tmp = make_copy(files)
        try:
            mutate(tmp)
            rc, out = run_check(tmp)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        first = next((ln.strip() for ln in out.splitlines() if ln.startswith("FAIL")), "")
        if not first and rc != 0:
            first = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")[:52]
        rows.append((cid, desc, expect, "잡힘" if rc else "덮이지 않음", first[:52] or "-"))

    width = max(len(d) for _, d, *_ in rows)
    print("재현성 점검 역방향 시험: 일부러 바꿨을 때의 결과\n")
    print(f"{'ID':4s} {'바꾼 내용':{width}s} {'기대':10s} {'관측':10s} 첫 보고 내용")
    for cid, desc, expect, got, first in rows:
        print(f"{cid:4s} {desc:{width}s} {expect:10s} {got:10s} {first}")

    wrong = [r for r in rows if r[2] != r[3]]
    caught = sum(1 for r in rows if r[3] == "잡힘")
    print(f"\n{len(rows)}개 중 {caught}개를 점검이 잡아냈습니다. 기대와 다른 사례 {len(wrong)}개.")
    for cid, desc, expect, got, _ in wrong:
        print(f"  - {cid} {desc}: 기대 {expect}, 관측 {got}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
