# -*- coding: utf-8 -*-
"""
recheck_local.py — 보고서 수치 로컬 재검증 (DB 접속 없음)
==========================================================
[목적] Athena·RDS 없이, 내려받아 둔 CSV만으로 보고서 §3.1·§3.3·§4.1의
       수치를 다시 계산합니다. 2026-12-01 재검증(docs/07_recheck.md)의 근거 코드.

[확인 항목]
  ① 중복 구조      전체·고유·중복률, 사용자별 중복배수, 날짜별 분포
  ② 중복분 동일성  복사본끼리 값이 같은지 (= 최대값 선택 규칙의 안전성)
  ③ 라벨 단계      필터 단계별 건수·사용자 수·예 비율
  ④ 개인화 달성도  w = n/(n+300) 의 실제 분포
  ⑤ 유의성         부트스트랩(라벨/사람 단위) · 순열검정(전체/사람 내) · 트리거 누수

[데이터] 비공개. 레포에 포함하지 않습니다. 경로를 인자로 줍니다.
  --windows-raw   원본 1분 창 CSV (중복 포함)
  --windows-snap  스냅샷 1분 창 CSV (서빙 prob 포함) — ⑤에 필요
  --self-reports  자가보고 CSV
  --baseline      개인 기준선 CSV (user_id,feature,mean,std,n) — ④에 필요

[실행]
  python recheck_local.py --windows-raw raw.csv --self-reports sr.csv \
                          --windows-snap snap.csv --baseline base.csv

[주의] user_id 는 출력하지 않습니다. 계정 A·B·C 가명으로만 찍습니다.
"""
import argparse, json, time
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import roc_auc_score

FEATS = ['SnKeyStrokes', 'SnChars', 'SnSpecialKeys', 'SnDirectionKeys', 'SnErrorKeys',
         'SnShortcutKeys', 'SnSpaces', 'CharactersRatio', 'SnMouseAct', 'SnLeftClicked',
         'SnRightClicked', 'SnDoubleClicked', 'SnWheel', 'SnDragged', 'SnMouseDistance',
         'ErrorKeyRatio']
K = 300          # 1차 shrinkage 반반 지점
SEED = 0
B_BOOT = 2000
N_PERM = 500


def load_windows(path):
    w = pd.read_csv(path)
    w.columns = [c.strip().strip('"') for c in w.columns]
    fe = w["features"].apply(lambda s: json.loads(s) if isinstance(s, str) else {})
    for f in FEATS:
        w[f] = pd.to_numeric(fe.apply(lambda d: d.get(f)), errors="coerce")
    w["act"] = w[["SnKeyStrokes", "SnMouseAct"]].fillna(0).sum(axis=1)
    w["ts"] = pd.to_datetime(w["window_start"], errors="coerce", utc=True)
    w["minute"] = w.ts.dt.strftime("%Y-%m-%d %H:%M")
    w["date"] = w.ts.dt.strftime("%Y-%m-%d")
    return w


def dedup(w):
    """같은 사용자·같은 분은 활동량 최대 1건만 (F1 규칙)."""
    return w.sort_values("act", ascending=False).drop_duplicates(["user_id", "minute"], keep="first")


# ───────────────────────────── ① 중복 구조
def check_duplicates(w):
    print("\n" + "=" * 68)
    print("① 중복 구조")
    print("=" * 68)
    g = w.groupby(["user_id", "minute"])
    uniq, total = len(g), len(w)
    print(f"  전체 {total:,} · 고유(사용자·분) {uniq:,} · 중복행 {total-uniq:,}"
          f" = {(total-uniq)/total*100:.1f}%  (중복배수 {total/uniq:.3f})")
    sizes = g.size()
    print(f"  한 분 최대 복사본 {sizes.max()}건 · 복사본 2건 이상인 분 {(sizes>1).sum():,}")

    pu = w.groupby("user_id").agg(n_rows=("act", "size"), n_min=("minute", "nunique"),
                                  avg_typing=("SnKeyStrokes", "mean"))
    pu["dup_factor"] = (pu.n_rows / pu.n_min).round(2)
    pu["share_pct"] = (pu.n_rows / total * 100).round(1)
    pu = pu.sort_values("n_rows", ascending=False).reset_index(drop=True)
    pu.index = [f"계정 {chr(65+i)}" if i < 5 else f"#{i+1}" for i in range(len(pu))]
    print("\n  사용자별 (상위 5 · 가명)")
    print(pu[["n_rows", "n_min", "dup_factor", "share_pct", "avg_typing"]].head(5)
          .to_string(float_format=lambda x: f"{x:.1f}"))
    rest = pu.iloc[3:]
    print(f"  상위 3 중복배수 {pu.head(3).n_rows.sum()/pu.head(3).n_min.sum():.2f}"
          f"  ·  나머지 {len(rest)}명 {rest.n_rows.sum()/rest.n_min.sum():.2f}")

    by_date = w.groupby("date").apply(
        lambda d: pd.Series({"n_rows": len(d),
                             "n_unique": d.groupby(["user_id", "minute"]).ngroups}),
        include_groups=False)
    by_date["배수"] = (by_date.n_rows / by_date.n_unique).round(2)
    print("\n  날짜별 중복배수 (상위 5)")
    print(by_date.sort_values("배수", ascending=False).head(5).to_string())

    d = dedup(w)
    a = d[(d.activity_zero == False) | (d.act > 0)] if "activity_zero" in d.columns else d[d.act > 0]
    print(f"\n  중복 제거 {len(d):,} · 활동 창 {len(a):,} = {len(a)/len(d)*100:.1f}%")


# ───────────────────────────── ② 중복분 동일성
def check_dup_identity(w):
    print("\n" + "=" * 68)
    print("② 중복분의 값이 같은가 (최대값 선택 규칙의 안전성)")
    print("=" * 68)
    g = w.groupby(["user_id", "minute"])["act"].agg(n="size", nuniq="nunique",
                                                    amin="min", amax="max")
    g = g[g.n > 1]
    same = int((g.nuniq == 1).sum())
    print(f"  복사본 있는 분 {len(g):,} · 값까지 동일 {same:,} ({same/len(g)*100:.1f}%)"
          f" · 값이 다름 {len(g)-same:,} ({(1-same/len(g))*100:.1f}%)")
    diff = g[g.nuniq > 1]
    if len(diff):
        spread = diff.amax - diff.amin
        print(f"  값이 다를 때 활동량 폭  중앙값 {spread.median():.1f}"
              f" · 평균 {spread.mean():.1f} · 최대 {spread.max():.1f}")
        print(f"  최대값 선택 시 평균 대비 상향폭 중앙값 "
              f"{(diff.amax - (diff.amax+diff.amin)/2).median():.1f}")


# ───────────────────────────── ③ 라벨 단계
def check_labels(sr_path):
    print("\n" + "=" * 68)
    print("③ 라벨 필터 단계")
    print("=" * 68)
    sr = pd.read_csv(sr_path)
    sr.columns = [c.strip().strip('"') for c in sr.columns]
    print(f"  파일 전체 {len(sr)}건")
    print(pd.crosstab(sr.trigger, sr.status).to_string())
    steps = [("① random·spike", sr[sr.trigger.isin(["random", "spike"])])]
    steps.append(("② + 응답 완료", steps[-1][1][steps[-1][1].status == "answered"].dropna(subset=["yesno"])))
    steps.append(("③ + 15분 이내", steps[-1][1][steps[-1][1].latency_sec.fillna(9999) <= 900]))
    for nm, d in steps:
        yy = pd.to_numeric(d.yesno, errors="coerce")
        print(f"  {nm:16s} {len(d):4d}건 · {d.user_id.nunique()}명 · 예 {yy.mean()*100:.1f}%")
    last = steps[-1][1]
    print("  ③ 단계 트리거별")
    for t, d in last.groupby("trigger"):
        yy = pd.to_numeric(d.yesno, errors="coerce")
        print(f"     {t:8s} {yy.mean()*100:5.1f}%  ({int(yy.sum())}/{len(d)})")


# ───────────────────────────── ④ 개인화 달성도
def check_personalization(path):
    print("\n" + "=" * 68)
    print("④ 실제 달성 개인화 비율  w = n/(n+300)")
    print("=" * 68)
    b = pd.read_csv(path)
    b.columns = [c.strip().lstrip("﻿") for c in b.columns]
    n = b.groupby("user_id")["n"].max()
    w = n / (n + K)
    print(f"  사용자 {len(n)}명 · 피처 {b.feature.nunique()}종")
    print(f"  n  중앙값 {n.median():.0f} · 평균 {n.mean():.0f} · 범위 {n.min()}–{n.max()}")
    print(f"  w  중앙값 {w.median():.3f} · 평균 {w.mean():.3f}")
    for t in (0.5, 0.7, 0.86):
        print(f"     w >= {t:.2f} : {int((w>=t).sum())}명 ({(w>=t).mean()*100:.0f}%)")


# ───────────────────────────── ⑤ 유의성
def build_eval(snap_path, sr_path):
    w = load_windows(snap_path)
    w = w[~w.session_id.astype(str).str.startswith("ses_smoke")]
    w = dedup(w)
    act = w[(w.activity_zero == False) | (w.act > 0)].copy()

    sr = pd.read_csv(sr_path)
    sr = sr[sr.trigger.isin(["random", "spike"]) & (sr.status == "answered")].dropna(subset=["yesno"])
    sr = sr[sr.latency_sec.fillna(9999) <= 900]
    sr["prompt_time"] = pd.to_datetime(sr.prompt_time, errors="coerce", utc=True)
    sr["y"] = sr.yesno.astype(float).round().astype(int)
    sr = sr.dropna(subset=["prompt_time"])

    gmean, gstd = act[FEATS].mean(), act[FEATS].std().replace(0, 1)
    umean, ucnt = act.groupby("user_id")[FEATS].mean(), act.groupby("user_id").size()
    X, y, g, trig = [], [], [], []
    for _, r in sr.iterrows():
        sub = act[(act.user_id == r.user_id) & (act.ts <= r.prompt_time) &
                  (act.ts >= r.prompt_time - pd.Timedelta(minutes=30))][FEATS]
        if len(sub) == 0:
            continue
        n = int(ucnt.get(r.user_id, 0)); sh = n / (n + K)
        mu = sh * (umean.loc[r.user_id] if r.user_id in umean.index else gmean) + (1 - sh) * gmean
        X.append(((sub.mean() - mu) / gstd).values); y.append(int(r.y))
        g.append(r.user_id); trig.append(r.trigger)
    return (np.nan_to_num(np.asarray(X, float)), np.array(y),
            np.array(g), np.array(trig))


def loso_oof(X, y, g):
    oof = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        if len(np.unique(y[tr])) < 2:
            continue
        m = make_pipeline(StandardScaler(),
                          LogisticRegression(max_iter=1000, class_weight="balanced"))
        m.fit(X[tr], y[tr]); oof[te] = m.predict_proba(X[te])[:, 1]
    return oof


def check_significance(snap_path, sr_path):
    print("\n" + "=" * 68)
    print("⑤ 유의성 — 부트스트랩 2종 · 순열검정 2종")
    print("=" * 68)
    rng = np.random.default_rng(SEED)
    X, y, g, trig = build_eval(snap_path, sr_path)
    users = np.unique(g)
    print(f"  평가셋 {len(y)}라벨 · {len(users)}명 · 예 {y.mean():.3f}"
          f" · 1인당 {len(y)/len(users):.2f}건")
    oof = loso_oof(X, y, g)
    auc = roc_auc_score(y, oof)
    print(f"  LOSO AUC = {auc:.3f}")

    idx = np.arange(len(y))
    a_lab = np.array([roc_auc_score(y[s], oof[s]) for s in
                      (rng.choice(idx, len(idx), replace=True) for _ in range(B_BOOT))
                      if len(np.unique(y[s])) > 1])
    by_u = {u: np.where(g == u)[0] for u in users}
    a_usr = []
    for _ in range(B_BOOT):
        s = np.concatenate([by_u[u] for u in rng.choice(users, len(users), replace=True)])
        if len(np.unique(y[s])) > 1:
            a_usr.append(roc_auc_score(y[s], oof[s]))
    a_usr = np.array(a_usr)
    for nm, a in [("라벨 단위", a_lab), ("사람 단위", a_usr)]:
        lo, hi = np.percentile(a, [2.5, 97.5])
        print(f"    부트스트랩 {nm}  CI [{lo:.3f}, {hi:.3f}] · SD {a.std():.4f}")
    deff = (a_usr.std() / a_lab.std()) ** 2
    mbar = len(y) / len(users)
    print(f"    설계효과 {deff:.2f} → 함의 ICC {(deff-1)/(mbar-1):+.3f}"
          f"  (군집 보정 필요 없음)")

    for nm, within in [("전체 섞기", False), ("사람 내 섞기", True)]:
        t0, null = time.time(), []
        for _ in range(N_PERM):
            if within:
                yp = y.copy()
                for u in users:
                    yp[by_u[u]] = rng.permutation(y[by_u[u]])
            else:
                yp = rng.permutation(y)
            if len(np.unique(yp)) > 1:
                null.append(roc_auc_score(yp, loso_oof(X, yp, g)))
        null = np.array(null)
        p = (np.sum(null >= auc) + 1) / (len(null) + 1)
        print(f"    순열 {nm:10s} 귀무 평균 {null.mean():.3f} · SD {null.std():.4f}"
              f" · p = {p:.3f}   ({time.time()-t0:.0f}s)")

    # ── 트리거 누수: 커플링 없는 random 라벨만으로 재평가
    def boot_ci(yy, pp, gg):
        us = np.unique(gg); by = {u: np.where(gg == u)[0] for u in us}
        a = []
        for _ in range(B_BOOT):
            s_ = np.concatenate([by[u] for u in rng.choice(us, len(us), replace=True)])
            if len(np.unique(yy[s_])) > 1:
                a.append(roc_auc_score(yy[s_], pp[s_]))
        return np.percentile(a, [2.5, 97.5])

    print("\n  트리거 누수 — 커플링 없는 random 라벨만으로 재평가")
    for t in ("random", "spike"):
        m = trig == t
        if m.sum() < 10:
            continue
        lo, hi = boot_ci(y[m], oof[m], g[m])
        o2 = loso_oof(X[m], y[m], g[m])
        lo2, hi2 = boot_ci(y[m], o2, g[m])
        print(f"    {t:7s} 전체학습→부분평가 {roc_auc_score(y[m], oof[m]):.3f}"
              f" [{lo:.3f}, {hi:.3f}]  ·  해당 트리거만 학습 {roc_auc_score(y[m], o2):.3f}"
              f" [{lo2:.3f}, {hi2:.3f}]  (n={int(m.sum())})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--windows-raw")
    ap.add_argument("--windows-snap")
    ap.add_argument("--self-reports")
    ap.add_argument("--baseline")
    a = ap.parse_args()
    if a.windows_raw:
        w = load_windows(a.windows_raw)
        print(f"원본 {len(w):,}행 · {w.user_id.nunique()}명")
        check_duplicates(w)
        check_dup_identity(w)
    if a.self_reports:
        check_labels(a.self_reports)
    if a.baseline:
        check_personalization(a.baseline)
    if a.windows_snap and a.self_reports:
        check_significance(a.windows_snap, a.self_reports)


if __name__ == "__main__":
    main()
