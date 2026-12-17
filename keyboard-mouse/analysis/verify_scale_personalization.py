# -*- coding: utf-8 -*-
"""
verify_scale_personalization.py — 개인화가 타이핑량 의존을 지웠는지 확인
=======================================================================
[문제] 모델은 영문 입력 데이터(SWELL)로 학습했습니다. 한글은 조합형이고 된소리·
       거센소리에 조합이 더 들어가므로 같은 내용에도 키 입력 수가 더 찍힙니다.
       타이핑 내용을 수집하지 않는 설계라 한/영 구분 자체가 불가능하고, 한국어
       타이핑 공개 데이터도 없습니다. 그래서 절대값 대신 개인 기준선으로 보정했다
       (판단기록 K10, 02_data_checks §4.1). 그 보정이 실제로 들었는지 확인합니다.

[확인 1] 서빙 판정에 타이핑량 의존이 남았는가.
       사용자별 평균 타자량과 intervene 비율의 순위상관을 봅니다. 개인화가 들면
       0 에 가까워야 합니다. 개인화가 충분히 쌓인 사용자(w >= 0.7)만 따로도 봅니다.

[확인 2] 표준화 방식을 바꾸면 의존이 사라지는가. 세 가지를 비교합니다.
       · 현재   : (x - mu_eff) / sigma_집단      — 중심만 개인화
       · 분산   : (x - mu_eff) / sigma_eff       — 폭도 개인화
       · 백분위 : 그 사용자 분포 안에서의 백분위 — 단위를 아예 없앤다
       각각 LOSO AUC 와 '타이핑량 ~ 예측점수' 상관을 함께 냅니다. 의존만 줄고
       판별력이 같이 떨어지면 교환일 뿐이므로 둘을 같이 봐야 합니다.

[데이터] 비공개. 건강 관련 기록이라 레포에 포함하지 않습니다. 경로를 인자로 줍니다.
[주의] user_id 는 출력하지 않습니다. 집계값만 찍습니다.

[실행]
  python verify_scale_personalization.py --snap windows_snapshot.csv --sr self_reports.csv
"""
import argparse
import pathlib
import sys

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from verify_baseline_anchor import (FEATS, K, WIN_MIN, boot_ci, dedup,  # noqa: E402
                                    load_windows, loso_oof, paired_boot)

try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

MIN_WIN = 60      # 사용자별 최소 창 수. 비율이 흔들리지 않을 만큼
HI_W = 0.7        # "개인화가 충분히 쌓였다"고 볼 w


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snap", required=True)
    ap.add_argument("--sr", required=True)
    a = ap.parse_args()

    w = load_windows(a.snap)
    w = w[~w.session_id.astype(str).str.startswith("ses_smoke")]
    w = dedup(w)
    act = w[(w.activity_zero == False) | (w.act > 0)].copy()   # noqa: E712

    # ── 확인 1. 서빙 판정에 남은 타이핑량 의존 ──
    print("확인 1. 서빙 판정에 타이핑량 의존이 남았는가")
    print(f"  (개인화가 들면 상관이 0 에 가까워야 합니다. 창 {MIN_WIN}개 이상 사용자)\n")
    if "level" in act.columns:
        gr = act.groupby("user_id")
        tab = pd.DataFrame({"n": gr.size(),
                            "chars": gr["SnChars"].mean(),
                            "iv": gr["level"].apply(lambda s: (s == "intervene").mean())})
        tab = tab[tab.n >= MIN_WIN]
        tab["w"] = tab.n / (tab.n + K)
        print(f"  {'대상':<28}{'n':>4}{'타자량 ~ intervene':>22}")
        for lab, sel in [("전체", tab),
                         (f"w < {HI_W} (개인화 덜 됨)", tab[tab.w < HI_W]),
                         (f"w >= {HI_W} (개인화 많이 됨)", tab[tab.w >= HI_W])]:
            if len(sel) < 5:
                continue
            rho = spearmanr(sel.chars, sel.iv).statistic
            print(f"  {lab:<28}{len(sel):>4}{rho:>+20.2f}")
        hi = tab[tab.w >= HI_W].sort_values("chars")
        if len(hi) >= 6:
            k = len(hi) // 2
            print(f"\n  w >= {HI_W} 만 보고 타자량으로 반 가르면")
            for lab, part in [("적게 치는 절반", hi.iloc[:k]), ("많이 치는 절반", hi.iloc[k:])]:
                print(f"    {lab} intervene 중앙값 : {part.iv.median()*100:5.1f}%"
                      f"  (평균 타자 {part.chars.median():.0f}자)")

    # ── 라벨 구성. verify_baseline_anchor 와 같은 규칙 ──
    sr = pd.read_csv(a.sr)
    sr["prompt_time"] = pd.to_datetime(sr.prompt_time, errors="coerce", utc=True)
    sr = (sr[sr.trigger.isin(["random", "spike"]) & (sr.status == "answered")]
          .dropna(subset=["yesno", "prompt_time"]))
    sr = sr[sr.latency_sec.fillna(9999) <= 900]
    sr = sr.assign(y=sr.yesno.astype(float).round().astype(int))

    gmean = act[FEATS].mean()
    gstd = act[FEATS].std().replace(0, 1)
    umean = act.groupby("user_id")[FEATS].mean()
    ustd = act.groupby("user_id")[FEATS].std()
    ucnt = act.groupby("user_id").size()
    # 백분위 변환용: 사용자별로 정렬된 창 값
    usort = {u: {f: np.sort(d[f].dropna().values) for f in FEATS}
             for u, d in act.groupby("user_id")}

    def build(mode):
        X, y, g, trig, vol = [], [], [], [], []
        for _, r in sr.iterrows():
            sub = act[(act.user_id == r.user_id) & (act.ts <= r.prompt_time) &
                      (act.ts >= r.prompt_time - pd.Timedelta(minutes=WIN_MIN))][FEATS]
            if len(sub) == 0:
                continue
            m = sub.mean()
            n = int(ucnt.get(r.user_id, 0))
            sh = n / (n + K)
            known = r.user_id in umean.index
            base = umean.loc[r.user_id] if known else gmean
            mu = sh * base + (1 - sh) * gmean
            if mode == "now":
                v = (m - mu) / gstd
            elif mode == "scale":
                si = ustd.loc[r.user_id] if known else gstd
                si = si.fillna(gstd).replace(0, np.nan).fillna(gstd)
                v = (m - mu) / (sh * si + (1 - sh) * gstd)
            else:   # rank — 그 사용자 분포 안에서의 백분위
                if known:
                    v = pd.Series({f: (np.searchsorted(usort[r.user_id][f], m[f]) /
                                       max(len(usort[r.user_id][f]), 1)) - 0.5
                                   for f in FEATS})
                else:
                    v = (m - gmean) / gstd
            X.append(v.values)
            y.append(int(r.y)); g.append(r.user_id); trig.append(r.trigger)
            vol.append(float(umean.loc[r.user_id, "SnChars"]) if known
                       else float(gmean["SnChars"]))
        return (np.nan_to_num(np.asarray(X, float)), np.array(y), np.array(g),
                np.array(trig), np.array(vol))

    print("\n확인 2. 표준화 방식을 바꾸면 의존이 사라지는가")
    print(f"  {'방식':<34}{'n':>5}{'LOSO AUC':>11}{'95% CI':>20}"
          f"{'random만':>10}{'타자량 의존':>12}")
    print("-" * 92)
    keep = {}
    for mode, name in [("now", "현재 — 중심만 개인화"),
                       ("scale", "분산도 개인화"),
                       ("rank", "사용자 내 백분위")]:
        X, y, g, trig, vol = build(mode)
        s = loso_oof(X, y, g)
        keep[mode] = (y, s, g)
        lo, hi = boot_ci(y, s, g)
        mk = trig == "random"
        ra = roc_auc_score(y[mk], s[mk]) if len(np.unique(y[mk])) > 1 else float("nan")
        # 타자량 의존: 사용자별 평균 예측점수와 사용자 평균 타자량의 순위상관
        du = pd.DataFrame({"g": g, "s": s, "vol": vol}).groupby("g").mean()
        rho = spearmanr(du.vol, du.s).statistic
        print(f"  {name:<34}{len(y):>5}{roc_auc_score(y, s):>11.3f}"
              f"   [{lo:.3f} ~ {hi:.3f}]{ra:>10.3f}{rho:>+12.2f}")

    # ── 네 번째 조건: 점수를 사용자 안 순위로 = 사용자별 컷과 수학적으로 같습니다 ──
    y0, s0, g0 = keep["now"]
    s_cut = pd.DataFrame({"g": g0, "s": s0}).groupby("g")["s"].rank(pct=True).values
    keep["cut"] = (y0, s_cut, g0)
    lo, hi = boot_ci(y0, s_cut, g0)
    mk = trig == "random"
    ra = roc_auc_score(y0[mk], s_cut[mk]) if len(np.unique(y0[mk])) > 1 else float("nan")
    du = pd.DataFrame({"g": g0, "s": s_cut, "vol": vol}).groupby("g").mean()
    print(f"  {'사용자별 컷(점수를 사용자 내 순위로)':<34}{len(y0):>5}"
          f"{roc_auc_score(y0, s_cut):>11.3f}   [{lo:.3f} ~ {hi:.3f}]{ra:>10.3f}"
          f"{spearmanr(du.vol, du.s).statistic:>+12.2f}")
    print(f"\n짝지은 비교 — 같은 라벨, 사람 단위 부트스트랩")
    print(f"  {'비교':<34}{'ΔAUC':>8}{'95% CI':>22}{'p':>8}")
    print("-" * 74)
    y, s_now, g = keep["now"]
    for mode, name in [("scale", "현재  −  분산도 개인화"),
                       ("rank", "현재  −  사용자 내 백분위")]:
        m, lo, hi, p = paired_boot(y, s_now, keep[mode][1], g)
        print(f"  {name:<34}{m:>+8.3f}   [{lo:+.3f} ~ {hi:+.3f}]{p:>8.3f}")
    m, lo, hi, p = paired_boot(y, keep["cut"][1], s_now, g)
    print(f"  {'사용자별 컷  −  현재':<34}{m:>+8.3f}   [{lo:+.3f} ~ {hi:+.3f}]{p:>8.3f}")

    print()
    print("개인화는 타이핑량 의존을 절반도 지우지 못했다. 대안 셋 중 둘은 더 나쁘고,")
    print("사용자별 컷만 의존을 줄이되 판별력을 내준다. 근본 해결은 한국어 부하 라벨 재학습이다.")
    print("\n자세한 해석은 docs/07_recheck.md 7.11.")


if __name__ == "__main__":
    main()
