#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""문서에 적힌 모델 수치가 model_v1.json 과 맞는지 대조.

실행:  python quickstart/tests/check_doc_numbers.py
       python quickstart/tests/check_doc_numbers.py --selftest   반대 방향 시험

왜 따로 있는가에 해당하는 설명
------------------------------
check_reproducible.py 와 demo/selftest.js 는 계수·컷이 파이썬과 자바스크립트 사이에서
같은 값을 내는지를 봅니다. 두 쪽이 같이 틀리면 잡지 못하고, 문서에 적어 둔 수치는
아예 보지 않습니다. 그래서 README 와 model.js 머리글의 숫자를 model_v1.json 에서
직접 꺼내 맞춥니다. 2026-12-06 에 수치를 하나씩 틀리게 바꿔 보니 기존 검사 3개가
피처 수·isotonic 점수·컷 두 개를 모두 놓쳤습니다.

대조하지 않는 수치
------------------
실사용 수집 LOSO AUC(0.48·0.62·0.649), SWELL AUC 0.63, MAUS AUC 0.722, 표본 수
(25·22·31명)는 원자료가 저장소에 없어 재계산할 수 없습니다. 공개 데이터셋은 재배포
제한이 있고, 서비스 테스터 수집분은 건강정보라 넣지 않습니다. 이 값들은 보고서의
기록이며 코드 산출물이 아닙니다.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MODEL = os.path.join(ROOT, "quickstart", "keyboard_model", "model_v1.json")

fails = []
checks = 0


def ok(cond, msg):
    global checks
    checks += 1
    if not cond:
        fails.append(msg)


def pick(text, before, after, label):
    """before 와 after 사이의 숫자를 꺼냅니다. 없거나 여러 번이면 실패로 남깁니다."""
    n = text.count(before)
    if n != 1:
        fails.append(f"{label}: '{before}' 가 {n}번 나옵니다(1번이어야 합니다)")
        return None
    tail = text.split(before, 1)[1]
    if after not in tail:
        fails.append(f"{label}: '{before}' 뒤에서 '{after}' 를 찾지 못했습니다")
        return None
    raw = tail.split(after, 1)[0].strip()
    try:
        return int(raw)
    except ValueError:
        fails.append(f"{label}: '{raw}' 를 정수로 읽지 못했습니다")
        return None


def pick_before(text, after, label):
    """after 표식 바로 앞에 붙은 숫자를 꺼냅니다. 앞쪽에 쓸 고유한 표식이 없을 때 씁니다."""
    n = text.count(after)
    if n != 1:
        fails.append(f"{label}: '{after}' 가 {n}번 나옵니다(1번이어야 합니다)")
        return None
    digits = ""
    for ch in reversed(text.split(after, 1)[0]):
        if ch.isdigit():
            digits = ch + digits
        else:
            break
    if not digits:
        fails.append(f"{label}: '{after}' 앞에 숫자가 없습니다")
        return None
    return int(digits)


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def main(selftest=False):
    with open(MODEL, encoding="utf-8") as fh:
        m = json.load(fh)

    n_feat = len(m["features"])
    n_iso = len(m["iso_x"])
    cut_r = m["cut_report"]
    cut_i = m["cut_intervene"]

    # 모델 파일 안의 길이가 서로 맞는지. 문서를 맞추기 전에 기준 자체를 확인합니다.
    for key in ("impute_median", "scaler_mean", "scaler_scale", "coef"):
        ok(len(m[key]) == n_feat,
           f"model_v1.json: {key} 길이 {len(m[key])} != 피처 수 {n_feat}")
    ok(len(m["iso_y"]) == n_iso,
       f"model_v1.json: iso_y 길이 {len(m['iso_y'])} != iso_x 길이 {n_iso}")
    ok(cut_r < cut_i, f"model_v1.json: 관찰 컷 {cut_r} 이 개입 컷 {cut_i} 보다 큽니다")

    demo = read("demo/README.md")
    v = pick_before(demo, "피처 → 결측 중앙값 대체", "데모 README 피처 수")
    ok(v == n_feat, f"데모 README 피처 수 {v} != model_v1.json {n_feat}")
    v = pick(demo, "isotonic 보정(", "점)", "데모 README isotonic 점수")
    ok(v == n_iso, f"데모 README isotonic 점수 {v} != model_v1.json {n_iso}")
    v = pick(demo, "지수 0~100 → 컷 ", " /", "데모 README 관찰 컷")
    ok(v == cut_r, f"데모 README 관찰 컷 {v} != model_v1.json {cut_r}")
    v = pick(demo, "지수 0~100 → 컷 50 / ", "\n", "데모 README 개입 컷")
    ok(v == cut_i, f"데모 README 개입 컷 {v} != model_v1.json {cut_i}")

    mjs = read("demo/model.js")
    v = pick_before(mjs, "피처 → 결측 중앙값 대체", "model.js 머리글 피처 수")
    ok(v == n_feat, f"model.js 머리글 피처 수 {v} != model_v1.json {n_feat}")

    root = read("README.md")
    v = pick_before(root, " 이상 관찰, ", "루트 README 관찰 컷")
    ok(v == cut_r, f"루트 README 관찰 컷 {v} != model_v1.json {cut_r}")
    v = pick(root, " 이상 관찰, ", " 이상 개입", "루트 README 개입 컷")
    ok(v == cut_i, f"루트 README 개입 컷 {v} != model_v1.json {cut_i}")

    if fails:
        print(f"문서 수치 대조 실패 {len(fails)}건 / 검사 {checks}개")
        for f in fails:
            print("  -", f)
        return 1
    print(f"문서 수치 {checks}개 전부 model_v1.json 과 일치 "
          "(데모 README·model.js 머리글·루트 README)")
    return 0


def selftest():
    """문서 숫자를 하나씩 틀리게 바꿔 이 검사가 실패로 끝나는지 봅니다."""
    import subprocess
    import tempfile
    import shutil
    cases = [
        ("demo/README.md", "16피처", "17피처", "데모 피처 수"),
        ("demo/README.md", "isotonic 보정(22점)", "isotonic 보정(23점)", "isotonic 점수"),
        ("demo/README.md", "컷 50 / 63", "컷 51 / 63", "데모 관찰 컷"),
        ("demo/README.md", "컷 50 / 63", "컷 50 / 64", "데모 개입 컷"),
        ("demo/model.js", "//   16피처", "//   17피처", "model.js 머리글"),
        ("README.md", "50 이상 관찰", "51 이상 관찰", "루트 관찰 컷"),
        ("README.md", "63 이상 개입", "64 이상 개입", "루트 개입 컷"),
    ]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    base = subprocess.run([sys.executable, os.path.abspath(__file__)],
                          capture_output=True, env=env, cwd=ROOT)
    if base.returncode != 0:
        print("기준 상태에서 이미 실패한다 — 시험이 뜻을 갖지 못한다")
        print(base.stdout.decode("utf-8", "replace"))
        return 1
    caught = 0
    with tempfile.TemporaryDirectory() as td:
        for rel, a, b, label in cases:
            src = os.path.join(ROOT, rel)
            bak = os.path.join(td, rel.replace("/", "_"))
            shutil.copy2(src, bak)
            try:
                with open(src, encoding="utf-8") as fh:
                    text = fh.read()
                if text.count(a) != 1:
                    print(f"  건너뜀  {label} ('{a}' 가 {text.count(a)}번)")
                    continue
                with open(src, "w", encoding="utf-8") as fh:
                    fh.write(text.replace(a, b, 1))
                r = subprocess.run([sys.executable, os.path.abspath(__file__)],
                                   capture_output=True, env=env, cwd=ROOT)
                hit = r.returncode != 0
                caught += hit
                print(f"  {'잡음  ' if hit else '못 잡음'}  {label}")
            finally:
                shutil.copy2(bak, src)
    print(f"반대 방향 시험 {caught} / {len(cases)}")
    return 0 if caught == len(cases) else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    sys.exit(main())
