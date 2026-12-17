# -*- coding: utf-8 -*-
"""
verify_baseline_anchor.py — 개인 기준선을 무엇으로 잡아야 하는지 확인
=====================================================================
[목적] 아침 체크인은 "mild 기준선"(업무 시작 30분 후)으로 설계됐는데 키보드
       경로는 쓰지 않고 전체 창 평균을 씁니다(판단기록 F8). 설계대로 저부하
       앵커를 썼다면 더 좋아졌을지 확인합니다. docs/07_recheck.md 7.10 의 근거 코드.

[비교하는 세 가지 개인 기준선]
   · 전체 평균   : 그 사용자의 모든 활동 창 평균 (현재 kbd_baseline.py 구현)
   · 아침 앵커   : morning 팝업 직전 30분 창 평균 (설계 의도)
   · 저활동 하위 : 그 사용자 활동 하위 25% 창 평균 (앵커의 대조군)

   어느 쪽이든 shrinkage 는 같습니다. mu = w*기준선 + (1-w)*집단평균, w = n/(n+300).

[교란 제거] 앵커는 창 수가 적어 w 가 작아집니다. "기준선을 무엇으로 잡느냐"와
   "개인화를 얼마나 하느냐"가 섞이므로, w 를 1.0 과 0 으로 고정한 조건도 함께 냅니다.

[검정] 신뢰구간만 비교하면 겹쳐서 판단할 수 없습니다. 같은 라벨에 두 점수를 매겨
   사람 단위로 짝지어 부트스트랩합니다.

[결과 요약] 전체 평균 0.649 · 아침 앵커 0.571 · 저활동 0.582. w 를 고정해도
   순서가 같습니다. 짝지은 차이 +0.073 [+0.005 ~ +0.146], p = 0.031 로 현재 구현이 낫습니다.
   판별 정보는 "그 사람의 평소보다 높다"이지 "차분한 상태보다 높다"가 아닙니다.

[데이터] 비공개. 건강 관련 기록이라 레포에 포함하지 않습니다. 경로를 인자로 줍니다.
  --snap  스냅샷 1분 창 CSV (window_id,user_id,session_id,window_start,
                             activity_zero,level,features)
  --sr    자가보고 CSV (user_id,trigger,yesno,status,prompt_time,latency_sec)

[실행]
  python verify_baseline_anchor.py --snap windows_snapshot.csv --sr self_reports.csv

[주의] user_id 는 출력하지 않습니다. 집계값만 찍습니다.
"""
import argparse
import json
import sys

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

# Windows 기본 코드페이지(cp949)에서 ─ ― 같은 문자가 깨지지 않게 합니다.
try:
    sys.stdout.reconfigure(encoding="utf-8")
except AttributeError:
    pass

FEATS = ['SnKeyStrokes', 'SnChars', 'SnSpecialKeys', 'SnDirectionKeys', 'SnErrorKeys',
         'SnShortcutKeys', 'SnSpaces', 'CharactersRatio', 'SnMouseAct', 'SnLeftClicked',
         'SnRightClicked', 'SnDoubleClicked', 'SnWheel', 'SnDragged', 'SnMouseDistance',
         'ErrorKeyRatio']
K = 300          # shrinkage 반반 지점. recheck_local.py 와 같은 값
SEED = 0
B_BOOT = 2000
B_PAIR = 5000
LOW_Q = 0.25     # 저활동 앵커 분위
WIN_MIN = 30     # 라벨 직전 집계 구간(분). 보고서의 30분 집계와 같습니다


def load_windows(path):
    w = pd.read_csv(path)
    w.columns = [c.strip().strip('"') for c in w.columns]
    fe = w["features"].apply(lambda s: json.loads(s) if isinstance(s, str) else {})
    for f in FEATS:
        w[f] = pd.to_numeric(fe.apply(lambda d: d.get(f)), errors="coerce")
    w["act"] = w[["SnKeyStrokes", "SnMouseAct"]].fillna(0).sum(axis=1)
    w["ts"] = pd.to_datetime(w["window_start"], errors="coerce", utc=True)
    w["minute"] = w.ts.dt.strftime("%Y-%m-%d %H:%M")
    return w


def dedup(w):
    """같은 사용자·같은 분은 활동량 최대 1건만 (판단기록 F1)."""
    return (w.sort_values("act", ascending=False)
             .drop_duplicates(subset=["user_id", "minute"], keep="first"))


def loso_oof(X, y, g):
    oof = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        if len(np.unique(y[tr])) < 2:
            continue
        m = make_pipeline(StandardScaler(),
                          LogisticRegression(max_iter=1000, class_weight="balanced"))
        m.fit(X[tr], y[tr])
        oof[te] = m.predict_proba(X[te])[:, 1]
    return oof


def boot_ci(y, s, g, B=B_BOOT, seed=SEED):
    """사람 단위 부트스트랩 95% 구간."""
    rng = np.random.default_rng(seed)
    users = np.unique(g)
    out = []
    for _ in range(B):
        pick = rng.choice(users, len(users), replace=True)
        idx = np.concatenate([np.where(g == u)[0] for u in pick])
        if len(np.unique(y[idx])) < 2:
            continue
        out.append(roc_auc_score(y[idx], s[idx]))
    return np.percentile(out, [2.5, 97.5])


def paired_boot(y, a, b, g, B=B_PAIR, seed=SEED):
    """같은 라벨에 두 점수 — AUC 차이의 사람 단위 부트스트랩 분포."""
    rng = np.random.default_rng(seed)
    users = np.unique(g)
    d = []
    for _ in range(B):
        pick = rng.choice(users, len(users), replace=True)
        idx = np.concatenate([np.where(g == u)[0] for u in pick])
        if len(np.unique(y[idx])) < 2:
            continue
        d.append(roc_auc_score(y[idx], a[idx]) - roc_auc_score(y[idx], b[idx]))
    d = np.asarray(d)
    lo, hi = np.percentile(d, [2.5, 97.5])
    p = 2 * min((d <= 0).mean(), (d >= 0).mean())
    return d.mean(), lo, hi, p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snap", required=True, help="스냅샷 1분 창 CSV")
    ap.add_argument("--sr", required=True, help="자가보고 CSV")
    a = ap.parse_args()

    w = load_windows(a.snap)
    w = w[~w.session_id.astype(str).str.startswith("ses_smoke")]
    w = dedup(w)
    act = w[(w.activity_zero == False) | (w.act > 0)].copy()   # noqa: E712

    sr_all = pd.read_csv(a.sr)
    sr_all["prompt_time"] = pd.to_datetime(sr_all.prompt_time, errors="coerce", utc=True)

    # ── 아침 앵커: morning 팝업 직전 30분 = 업무 시작 30분 구간 ──
    mor = (sr_all[(sr_all.trigger == "morning") & (sr_all.status == "answered")]
           .dropna(subset=["prompt_time"]))
    parts = []
    for _, r in mor.iterrows():
        sub = act[(act.user_id == r.user_id) & (act.ts <= r.prompt_time) &
                  (act.ts >= r.prompt_time - pd.Timedelta(minutes=WIN_MIN))]
        if len(sub):
            parts.append(sub)
    anchor = pd.concat(parts) if parts else act.iloc[0:0]
    amean = anchor.groupby("user_id")[FEATS].mean()
    acnt = anchor.groupby("user_id").size()

    # ── 저활동 앵커(대조): 사용자별 활동 하위 25% ──
    q = act.groupby("user_id")["act"].transform(lambda s: s.quantile(LOW_Q))
    low = act[act.act <= q]
    lmean = low.groupby("user_id")[FEATS].mean()
    lcnt = low.groupby("user_id").size()

    print(f"아침 앵커 창 {len(anchor):,}개 · 사용자 {amean.shape[0]}명")
    print(f"저활동 하위{int(LOW_Q*100)}% 앵커 창 {len(low):,}개 · 사용자 {lmean.shape[0]}명")

    sr = (sr_all[sr_all.trigger.isin(["random", "spike"]) & (sr_all.status == "answered")]
          .dropna(subset=["yesno", "prompt_time"]))
    sr = sr[sr.latency_sec.fillna(9999) <= 900]
    sr = sr.assign(y=sr.yesno.astype(float).round().astype(int))

    gmean, gstd = act[FEATS].mean(), act[FEATS].std().replace(0, 1)
    umean, ucnt = act.groupby("user_id")[FEATS].mean(), act.groupby("user_id").size()
    TABLE = {"all": (umean, ucnt), "morning": (amean, acnt), "low": (lmean, lcnt)}

    def build(mode, fix_w=None):
        base_tbl, cnt_tbl = TABLE[mode]
        X, y, g, trig = [], [], [], []
        for _, r in sr.iterrows():
            sub = act[(act.user_id == r.user_id) & (act.ts <= r.prompt_time) &
                      (act.ts >= r.prompt_time - pd.Timedelta(minutes=WIN_MIN))][FEATS]
            if len(sub) == 0:
                continue
            n = int(cnt_tbl.get(r.user_id, 0))
            base = base_tbl.loc[r.user_id] if r.user_id in base_tbl.index else gmean
            sh = n / (n + K) if fix_w is None else fix_w
            mu = sh * base + (1 - sh) * gmean
            X.append(((sub.mean() - mu) / gstd).values)
            y.append(int(r.y)); g.append(r.user_id); trig.append(r.trigger)
        return (np.nan_to_num(np.asarray(X, float)), np.array(y),
                np.array(g), np.array(trig))

    MODES = [("all", "전체 평균 (현재 구현)"),
             ("morning", "아침 앵커 (설계 의도)"),
             ("low", f"저활동 하위{int(LOW_Q*100)}% (대조)")]

    scores = {}
    for fix, head in [(None, "① shrinkage 그대로 — 앵커는 창 수가 적어 w 가 작다"),
                      (1.0, "② w = 1.0 고정 — 개인 기준선 100%, 교란 제거"),
                      (0.0, "③ w = 0 — 집단 기준선만, 개인화 없음")]:
        print(f"\n{head}")
        print(f"{'기준선':<26}{'n':>5}{'LOSO AUC':>11}{'95% CI':>20}{'random만':>11}")
        print("-" * 74)
        for mode, name in MODES:
            X, y, g, trig = build(mode, fix)
            s = loso_oof(X, y, g)
            if fix is None:
                scores[mode] = (y, s, g)
            auc = roc_auc_score(y, s)
            lo, hi = boot_ci(y, s, g)
            m = trig == "random"
            ra = roc_auc_score(y[m], s[m]) if len(np.unique(y[m])) > 1 else float("nan")
            print(f"{name:<26}{len(y):>5}{auc:>11.3f}   [{lo:.3f} ~ {hi:.3f}]{ra:>11.3f}")
            if fix == 0.0:
                break   # w = 0 이면 세 조건이 같습니다

    y, s_all, g = scores["all"]
    print(f"\n짝지은 비교 — 같은 {len(y)}라벨, 사람 단위 부트스트랩 {B_PAIR:,}회")
    print(f"{'비교':<38}{'ΔAUC':>8}{'95% CI':>22}{'p':>8}")
    print("-" * 76)
    for mode, name in [("morning", "전체 평균  −  아침 앵커"),
                       ("low", f"전체 평균  −  저활동 하위{int(LOW_Q*100)}%")]:
        m, lo, hi, p = paired_boot(y, s_all, scores[mode][1], g)
        print(f"{name:<38}{m:>+8.3f}   [{lo:+.3f} ~ {hi:+.3f}]{p:>8.3f}")

    print("\n판별 정보는 '그 사람의 평소보다 높다'이지 '차분한 상태보다 높다'가 아니다.")
    print("현재 구현(전체 평균)이 맞다. 자세한 해석은 docs/07_recheck.md 7.10.")


if __name__ == "__main__":
    main()
