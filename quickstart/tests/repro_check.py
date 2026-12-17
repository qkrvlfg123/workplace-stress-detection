# -*- coding: utf-8 -*-
"""repro_check.py - 조건을 바꿔 두 번 돌려도 같은 결과가 나오는지 확인

`check_reproducible.py` 의 "두 번 실행" 은 같은 프로세스 안에서 함수를 두 번 부르는 것이라
파이썬 실행 조건이 바뀌었을 때 결과가 흔들리는지는 보지 못합니다. 이 스크립트는 별도 프로세스로
두 번 돌리되 **조건을 하나씩 다르게** 주고 출력 바이트를 그대로 비교합니다.

  실행 A: PYTHONHASHSEED=0      작업 폴더 run_a   바이트코드 생성 함
  실행 B: PYTHONHASHSEED=12345  작업 폴더 run_b   바이트코드 생성 안 함

해시 시드를 바꾸는 이유는 집합·사전 순회 순서에 기대는 코드가 있으면 결과 순서가 달라지기
때문이고, 작업 폴더를 바꾸는 이유는 상대 경로나 현재 폴더에 기대는 코드를 드러내기 위해서입니다.
BLAS 스레드 수는 양쪽 모두 1로 고정합니다 - 스레드 수가 다르면 부동소수점 합산 순서가 달라져
재현성과 무관한 차이가 섞입니다.

확인 항목
  1) 두 실행 모두 정상 종료한다
  2) 실행 A 와 실행 B 의 출력이 바이트 단위로 같습니다
  3) 실행 A 의 출력이 커밋된 tests/expected_demo_output.json 과 같습니다 (허용 오차 1e-6)

2) 를 바이트로 보는 이유는 같은 환경 안에서의 일치라 자릿수 하나까지 같아야 하기 때문이고,
3) 을 허용 오차로 보는 이유는 기대값 파일을 만든 환경(Python 3.14 계열)과 CI 환경(3.12)이
달라 마지막 자리가 어긋날 수 있기 때문입니다. 바이트로 걸면 재현성과 무관한 이유로 미달이 됩니다.

사용:  python tests/repro_check.py                  확인
       python tests/repro_check.py --write-report   확인 + tests/repro_report.md 갱신
       python tests/repro_check.py --selftest       역방향 시험(일부러 깨뜨려 FAIL 이 나는지)
"""
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
QS = os.path.dirname(HERE)                        # quickstart/
DEMO = os.path.join(QS, "demo", "run_demo.py")
EXPECTED = os.path.join(HERE, "expected_demo_output.json")
REPORT = os.path.join(HERE, "repro_report.md")

RUNS = [
    ("A", {"PYTHONHASHSEED": "0"}, "run_a"),
    ("B", {"PYTHONHASHSEED": "12345", "PYTHONDONTWRITEBYTECODE": "1"}, "run_b"),
]
THREADS = {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
           "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1"}


def approx_equal(a, b, tol=1e-6):
    """숫자는 허용 오차 안에서, 나머지는 그대로 비교합니다.

    `check_reproducible.py` 에도 같은 뜻의 함수가 있지만 그 모듈은 불러오는 순간 모델 코드를
    같은 프로세스에 올립니다. 이 스크립트는 별도 프로세스 실행만으로 비교하는 것이 목적이라
    모델 코드를 끌어오지 않으려고 따로 둡니다.
    """
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(approx_equal(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(approx_equal(x, y, tol) for x, y in zip(a, b))
    return a == b


def run_once(demo, extra_env, workdir):
    """run_demo.py --json 을 별도 프로세스로 돌려 stdout 을 바이트로 돌려줍니다."""
    env = dict(os.environ)
    env.update(THREADS)
    env.update(extra_env)
    env["PYTHONIOENCODING"] = "utf-8"
    os.makedirs(workdir, exist_ok=True)
    p = subprocess.run([sys.executable, demo, "--json"], cwd=workdir, env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return (p.returncode == 0,
            p.stdout.replace(b"\r\n", b"\n"),
            p.stderr.decode("utf-8", "replace").strip())


def compare(demo=DEMO, expected=EXPECTED):
    """반환: (항목 목록, 실행별 바이트). 항목은 (이름, 통과 여부)."""
    outs, errs = {}, {}
    with tempfile.TemporaryDirectory(prefix="carepong_repro_") as tmp:
        for name, env, sub in RUNS:
            ok, out, err = run_once(demo, env, os.path.join(tmp, sub))
            outs[name], errs[name] = (out if ok else None), err
    ran = all(outs[n] is not None for n in outs)
    checks = [("두 실행 모두 정상 종료", ran)]
    if ran:
        want = json.load(open(expected, encoding="utf-8"))
        got = json.loads(outs["A"].decode("utf-8"))
        checks += [
            ("실행 A 와 실행 B 의 출력이 바이트 단위로 일치", outs["A"] == outs["B"]),
            ("실행 A 의 출력이 커밋된 기대값 파일과 일치(오차 1e-6)", approx_equal(got, want)),
        ]
    else:
        checks += [("실행 A 와 실행 B 의 출력이 바이트 단위로 일치", False),
                   ("실행 A 의 출력이 커밋된 기대값 파일과 일치(오차 1e-6)", False)]
    return checks, (outs, errs)


def write_report(checks, payload):
    outs, _errs = payload
    digest = hashlib.sha256(outs["A"]).hexdigest()
    import datetime
    lines = [
        "# 재실행 일치 기록",
        "",
        f"작성 {datetime.date.today().isoformat()}.",
        "",
        "`tests/repro_check.py` 의 실행 결과를 남긴 것. 분석을 끝낸 뒤 정리한 문서이고,",
        "작성 시점의 한 번 실행을 기록한 것이지 매 실행마다 갱신되지는 않는다.",
        "",
        "## 비교 방법",
        "",
        "`demo/run_demo.py --json` 을 별도 프로세스로 두 번 돌려 stdout 을 바이트로 비교했다.",
        "두 번째 실행은 조건을 바꿨다.",
        "",
        "| 실행 | PYTHONHASHSEED | 작업 폴더 | 바이트코드 |",
        "| --- | --- | --- | --- |",
        "| A | 0 | 임시 폴더 run_a | 생성 |",
        "| B | 12345 | 임시 폴더 run_b | 생성 안 함 |",
        "",
        "BLAS 스레드 수는 양쪽 다 1로 고정했다. 스레드 수가 다르면 합산 순서가 달라져",
        "재현성과 무관한 차이가 생긴다.",
        "",
        "실행 A 와 실행 B 사이는 바이트로 비교하고, 커밋된 기대값 파일과는 허용 오차 1e-6 으로",
        "비교한다. 기대값 파일을 만든 환경과 CI 환경의 파이썬 버전이 달라 마지막 자리가",
        "어긋날 수 있어서다. 같은 환경 안의 일치만 바이트로 건다.",
        "",
        "## 결과",
        "",
    ]
    for name, ok in checks:
        lines.append(("- 통과 - " if ok else "- 미달 - ") + name)
    lines += [
        "",
        f"실행 A 출력의 sha256: `{digest}`",
        "",
        "## 실행 환경",
        "",
        f"- Python {platform.python_version()} / {platform.system()} {platform.release()}",
    ]
    for mod in ("numpy", "scipy", "sklearn"):
        try:
            m = __import__(mod)
            lines.append(f"- {mod} {getattr(m, '__version__', '?')}")
        except Exception:
            lines.append(f"- {mod} 없음")
    lines += [
        "",
        "## 이 검사가 덮지 못하는 것",
        "",
        "- 실측 데이터로 하는 학습·평가는 여기서 돌리지 않는다. 합성 입력 경로만 본다.",
        "- 다른 파이썬 버전이나 다른 numpy/scipy 버전 사이의 일치는 보지 않는다.",
        "  `requirements.txt` 의 고정 버전을 설치한 같은 기계 안에서의 일치.",
        "- 검사 자체가 무엇을 잡는지는 `python tests/repro_check.py --selftest` 로 확인한다.",
        "",
    ]
    with open(REPORT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))
    return REPORT


# 역방향 시험 - 일부러 깨뜨렸을 때 미달로 바뀌는지 확인

def copy_tree(dst):
    shutil.copytree(QS, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))


def patch(root, rel, old, new):
    path = os.path.join(root, rel)
    src = open(path, encoding="utf-8").read()
    assert src.count(old) == 1, f"{rel}: 바꿀 대상이 1개가 아닙니다 ({src.count(old)}개)"
    open(path, "w", encoding="utf-8", newline="").write(src.replace(old, new))


def r01_random_seed(root):
    """합성 파형 seed 를 매 실행 달라지게 합니다 - 두 실행이 어긋나야 합니다."""
    patch(root, "demo/run_demo.py",
          "seconds=60.0, seed=0)",
          "seconds=60.0, seed=__import__('random').randrange(10**6))")


def r02_expected_file(root):
    """커밋된 기대값 파일의 값 하나를 바꿉니다 - 기대값 대조가 어긋나야 합니다."""
    data = json.load(open(os.path.join(root, "tests", "expected_demo_output.json"), encoding="utf-8"))
    data["keyboard"][0]["stress_score"] = data["keyboard"][0]["stress_score"] + 1
    with open(os.path.join(root, "tests", "expected_demo_output.json"), "w",
              encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def r03_hash_order(root):
    """집합 순회 결과를 출력에 넣습니다 - 해시 시드를 바꾸지 않으면 잡히지 않는 변경입니다."""
    patch(root, "demo/run_demo.py",
          'return {"keyboard": run_keyboard(), "ppg": run_ppg(), "personalize": run_personalize()}',
          'return {"keyboard": run_keyboard(), "ppg": run_ppg(), "personalize": run_personalize(),\n'
          '            "probe": list({"alpha", "beta", "gamma", "delta", "epsilon", "zeta"})}')


def r04_relative_path(root):
    """예시 파일 경로를 현재 폴더 기준 상대 경로로 바꿉니다.

    저장소 폴더에서 돌리면 멀쩡히 통과하고, 다른 폴더에서 돌릴 때만 깨집니다.
    검사를 임시 작업 폴더에서 돌리는 이유가 이것입니다.
    """
    patch(root, "demo/run_demo.py",
          'SAMPLES = os.path.join(ROOT, "keyboard_model", "validation_samples.json")',
          'SAMPLES = os.path.join("keyboard_model", "validation_samples.json")')


def r05_cwd_in_output(root):
    """현재 폴더 이름을 출력에 넣습니다 - 두 실행의 작업 폴더를 같게 두면 잡히지 않습니다."""
    patch(root, "demo/run_demo.py",
          'return {"keyboard": run_keyboard(), "ppg": run_ppg(), "personalize": run_personalize()}',
          'return {"keyboard": run_keyboard(), "ppg": run_ppg(), "personalize": run_personalize(),\n'
          '            "cwd_probe": os.path.basename(os.getcwd())}')


MUTATIONS = [
    ("R01", "합성 파형 seed 를 매 실행 난수로", r01_random_seed, "실행 A 와 실행 B 의 출력이 바이트 단위로 일치"),
    ("R02", "커밋된 기대값 파일의 지수 +1", r02_expected_file, "실행 A 의 출력이 커밋된 기대값 파일과 일치(오차 1e-6)"),
    ("R03", "집합 순회 순서를 출력에 넣음", r03_hash_order, "실행 A 와 실행 B 의 출력이 바이트 단위로 일치"),
    ("R04", "예시 파일을 현재 폴더 기준 상대 경로로", r04_relative_path, "두 실행 모두 정상 종료"),
    ("R05", "현재 폴더 이름을 출력에 넣음", r05_cwd_in_output, "실행 A 와 실행 B 의 출력이 바이트 단위로 일치"),
]


def selftest():
    print("재실행 일치 검사의 역방향 시험: 일부러 깨뜨렸을 때의 결과\n")
    base_checks, _ = compare()
    if not all(ok for _, ok in base_checks):
        print("바꾸지 않은 상태에서 이미 미달이 나온다. 먼저 그것부터 확인할 것.")
        for name, ok in base_checks:
            print(("  통과 " if ok else "  미달 ") + name)
        return 1
    print(f"  (바꾸지 않은 상태: {len(base_checks)}개 항목 모두 통과)\n")
    rows, all_ok = [], True
    for code, desc, fn, want_fail in MUTATIONS:
        with tempfile.TemporaryDirectory(prefix="carepong_rev_") as tmp:
            root = os.path.join(tmp, "quickstart")
            copy_tree(root)
            fn(root)
            checks, _ = compare(demo=os.path.join(root, "demo", "run_demo.py"),
                                expected=os.path.join(root, "tests", "expected_demo_output.json"))
        failed = [n for n, ok in checks if not ok]
        caught = want_fail in failed
        all_ok &= caught
        rows.append((code, desc, want_fail, caught, failed))
    width = max(len(d) for _, d, _, _, _ in rows)
    for code, desc, want_fail, caught, failed in rows:
        mark = "잡힘  " if caught else "놓침  "
        print(f"  {code}  {desc:<{width}}  {mark}")
        if not caught:
            print(f"        어긋나야 할 항목: {want_fail}")
            print(f"        실제 미달 항목: {failed or '없음'}")
    print("\n" + (f"역방향 시험 통과: {len(rows)}가지 변경이 모두 미달로 잡힙니다."
                  if all_ok else "역방향 시험 실패: 잡히지 않은 변경이 있다."))
    return 0 if all_ok else 1


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if "--selftest" in sys.argv:
        return selftest()
    checks, outs = compare()
    for name, ok in checks:
        print(("OK   " if ok else "FAIL ") + name)
    if "--write-report" in sys.argv:
        print("기록을 다시 썼음:", os.path.relpath(write_report(checks, outs), QS))
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
