"""트리거 유형이 자가보고 응답에 주는 효과 추정 (준실험 분석).

문제
----
케어퐁은 스트레스 확인 팝업을 세 방식으로 띄웠습니다.
  morning  아침 기준선 수집용
  random   무작위 시점
  spike    과부하 감지 시점

보고서(docs/05_report.md)에서 spike 쪽 "예" 응답 비율이 random 보다 높았는데,
spike 는 활동이 많을 때만 뜨므로 "트리거 방식의 효과"와 "그 순간 바빴다는 사실"이
섞여 있습니다. 무작위 배정 실험이 아니므로 단순 비교로는 전자를 분리할 수 없습니다.

이 스크립트는 관찰데이터에서 교란을 보정해 트리거 방식의 효과를 추정합니다.

설계
----
  분석 단위 : 응답이 완료된 자가보고 1건
  처리      : trigger == "spike" (대조는 "random"). morning 은 성격이 달라 제외
  결과      : yesno (스트레스 "예" = 1)
  교란       : 팝업이 뜬 1분 창의 활동 피처 16개, 사용자별 기준선("예" 성향·평균 활동),
              시간대(업무시간 여부·시각)
  추정 방법 : (1) 보정 전 차이와 카이제곱 검정
              (2) 성향점수(로지스틱 회귀) → 안정화 IPTW 가중 차이
              (3) 활동량 4분위 층화 분석
              (4) 사용자 단위 클러스터 부트스트랩 신뢰구간

출력
----
results/ 폴더에 집계 표만 저장합니다. 개별 레코드는 저장하지 않습니다.
  01_group_summary.csv       트리거별 응답 수와 "예" 비율
  02_balance_smd.csv         보정 전후 공변량 SMD
  03_effect_estimates.csv    보정 전/IPTW/층화 추정치와 신뢰구간
  04_stratified.csv          활동량 4분위별 비율 차이

실행
----
  python analyze_trigger_effect.py \
      --windows path/to/windows_YYYYMMDDHHMM.csv \
      --self-reports path/to/self_reports_YYYYMMDDHHMM.csv \
      [--users path/to/users_YYYYMMDDHHMM.csv] [--out results] [--seed 42]

입력 데이터는 실사용자 기록이라 저장소에 포함하지 않습니다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

SEED = 42
FEATURE_KEYS = [
    "SnKeyStrokes", "SnChars", "SnSpaces", "SnSpecialKeys", "SnErrorKeys",
    "SnShortcutKeys", "SnDirectionKeys", "SnMouseAct", "SnMouseDistance",
    "SnLeftClicked", "SnRightClicked", "SnDoubleClicked", "SnDragged", "SnWheel",
    "CharactersRatio", "ErrorKeyRatio",
]


# ----------------------------------------------------------------------------
# 데이터 적재
# ----------------------------------------------------------------------------
def load_data(windows_path: Path, reports_path: Path) -> pd.DataFrame:
    """자가보고와 그 팝업이 뜬 창의 활동 피처를 window_id 로 결합."""
    reports = pd.read_csv(reports_path, encoding="utf-8-sig")
    reports = reports[reports["status"] == "answered"].copy()
    reports = reports[reports["trigger"].isin(["spike", "random"])].copy()

    usecols = ["window_id", "user_id", "window_start", "activity_zero", "features"]
    windows = pd.read_csv(windows_path, encoding="utf-8-sig", usecols=usecols)

    # 창 중복 제거 — 같은 window_id 가 여러 번 전송된 기록이 있습니다(보고서 4.1)
    windows = windows.drop_duplicates(subset="window_id", keep="first")

    feats = windows["features"].apply(_parse_features)
    windows = pd.concat([windows.drop(columns=["features"]), feats], axis=1)

    df = reports.merge(
        windows.drop(columns=["user_id"]), on="window_id", how="inner", validate="m:1"
    )
    df["prompt_time"] = pd.to_datetime(df["prompt_time"], errors="coerce", utc=True)
    df["hour"] = df["prompt_time"].dt.hour
    df["work_hours"] = df["hour"].between(9, 18).astype(int)
    df["treat"] = (df["trigger"] == "spike").astype(int)
    df["y"] = pd.to_numeric(df["yesno"], errors="coerce")
    return df.dropna(subset=["y", "hour"]).reset_index(drop=True)


def _parse_features(raw: str) -> pd.Series:
    try:
        d = json.loads(raw) if isinstance(raw, str) else {}
    except (TypeError, ValueError):
        d = {}
    return pd.Series({k: pd.to_numeric(d.get(k), errors="coerce") for k in FEATURE_KEYS})


def add_user_baseline(df: pd.DataFrame) -> pd.DataFrame:
    """사용자별 기준선 — 본인을 제외한 평균("예" 성향, 평균 타이핑량).

    자신의 결과값을 교란 변수에 넣으면 결과를 설명 변수로 쓰는 셈이 되므로
    leave-one-out 방식으로 계산합니다.
    """
    g = df.groupby("user_id")["y"]
    df["user_yes_rate_loo"] = (g.transform("sum") - df["y"]) / (g.transform("count") - 1).replace(0, np.nan)
    df["user_yes_rate_loo"] = df["user_yes_rate_loo"].fillna(df["y"].mean())
    df["user_n_reports"] = g.transform("count")
    df["user_mean_keys"] = df.groupby("user_id")["SnKeyStrokes"].transform("mean")
    return df


# ----------------------------------------------------------------------------
# 지표
# ----------------------------------------------------------------------------
def smd(a: np.ndarray, b: np.ndarray, wa=None, wb=None) -> float:
    """표준화 평균차. 가중치를 주면 가중 평균·분산으로 계산."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    wa = np.ones_like(a) if wa is None else np.asarray(wa, float)
    wb = np.ones_like(b) if wb is None else np.asarray(wb, float)
    ma, mb = np.average(a, weights=wa), np.average(b, weights=wb)
    va = np.average((a - ma) ** 2, weights=wa)
    vb = np.average((b - mb) ** 2, weights=wb)
    pooled = np.sqrt((va + vb) / 2)
    return float((ma - mb) / pooled) if pooled > 0 else 0.0


def cluster_bootstrap_ci(df: pd.DataFrame, estimator, n_boot: int = 2000, seed: int = SEED):
    """사용자 단위 재표집 신뢰구간. 같은 사용자의 응답은 서로 독립이 아닙니다."""
    rng = np.random.default_rng(seed)
    users = df["user_id"].unique()
    vals = []
    for _ in range(n_boot):
        pick = rng.choice(users, size=len(users), replace=True)
        boot = pd.concat([df[df["user_id"] == u] for u in pick], ignore_index=True)
        if boot["treat"].nunique() < 2:
            continue
        try:
            v = estimator(boot)
        except Exception:
            continue
        if v is not None and np.isfinite(v):
            vals.append(v)
    if not vals:
        return (np.nan, np.nan)
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5)))


# ----------------------------------------------------------------------------
# 추정
# ----------------------------------------------------------------------------
def naive_diff(df: pd.DataFrame) -> float:
    return df.loc[df.treat == 1, "y"].mean() - df.loc[df.treat == 0, "y"].mean()


def fit_propensity(df: pd.DataFrame, covars: list[str]) -> np.ndarray:
    X = StandardScaler().fit_transform(df[covars].fillna(0.0).to_numpy(float))
    model = LogisticRegression(max_iter=2000, C=1.0, random_state=SEED)
    model.fit(X, df["treat"].to_numpy())
    return model.predict_proba(X)[:, 1]


def stabilized_weights(df: pd.DataFrame, ps: np.ndarray) -> np.ndarray:
    """안정화 IPTW. 극단 가중치는 1~99 백분위로 절단."""
    p_treat = df["treat"].mean()
    ps = np.clip(ps, 0.02, 0.98)
    w = np.where(df["treat"] == 1, p_treat / ps, (1 - p_treat) / (1 - ps))
    lo, hi = np.percentile(w, [1, 99])
    return np.clip(w, lo, hi)


def iptw_diff(df: pd.DataFrame, covars: list[str]) -> float:
    ps = fit_propensity(df, covars)
    w = stabilized_weights(df, ps)
    t, c = df["treat"] == 1, df["treat"] == 0
    return float(
        np.average(df.loc[t, "y"], weights=w[t.to_numpy()])
        - np.average(df.loc[c, "y"], weights=w[c.to_numpy()])
    )


# ----------------------------------------------------------------------------
# 실행
# ----------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="트리거 유형 효과 준실험 분석")
    ap.add_argument("--windows", required=True, type=Path)
    ap.add_argument("--self-reports", required=True, type=Path)
    ap.add_argument("--users", type=Path)
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "results")
    ap.add_argument("--n-boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()

    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    df = add_user_baseline(load_data(args.windows, args.self_reports))
    covars = FEATURE_KEYS + ["activity_zero", "hour", "work_hours",
                             "user_yes_rate_loo", "user_n_reports", "user_mean_keys"]

    # 1) 집단 요약
    summary = (
        df.groupby("trigger")
        .agg(n=("y", "size"), yes=("y", "sum"), yes_rate=("y", "mean"),
             n_users=("user_id", "nunique"), mean_keys=("SnKeyStrokes", "mean"))
        .reset_index()
    )
    summary["yes_rate"] = (summary["yes_rate"] * 100).round(1)
    summary["mean_keys"] = summary["mean_keys"].round(1)
    summary.to_csv(out / "01_group_summary.csv", index=False, encoding="utf-8-sig")

    print("\n[1] 트리거별 응답")
    print(summary.to_string(index=False))

    # 2) 보정 전 검정
    tab = pd.crosstab(df["treat"], df["y"])
    chi2, p_chi, _, _ = stats.chi2_contingency(tab)
    d_naive = naive_diff(df)
    ci_naive = cluster_bootstrap_ci(df, naive_diff, args.n_boot, args.seed)

    # 3) 성향점수와 균형
    ps = fit_propensity(df, covars)
    w = stabilized_weights(df, ps)
    t, c = (df["treat"] == 1).to_numpy(), (df["treat"] == 0).to_numpy()
    rows = []
    for v in covars:
        rows.append({
            "covariate": v,
            "smd_before": round(smd(df.loc[t, v], df.loc[c, v]), 3),
            "smd_after": round(smd(df.loc[t, v], df.loc[c, v], w[t], w[c]), 3),
        })
    balance = pd.DataFrame(rows)
    balance["improved"] = balance["smd_after"].abs() < balance["smd_before"].abs()
    balance.to_csv(out / "02_balance_smd.csv", index=False, encoding="utf-8-sig")

    print("\n[2] 공변량 균형 (|SMD| > 0.1 이면 불균형)")
    print(balance.reindex(balance["smd_before"].abs().sort_values(ascending=False).index)
          .head(8).to_string(index=False))
    print(f"  보정 전 |SMD| > 0.1 개수: {(balance['smd_before'].abs() > 0.1).sum()} / {len(balance)}")
    print(f"  보정 후 |SMD| > 0.1 개수: {(balance['smd_after'].abs() > 0.1).sum()} / {len(balance)}")

    # 4) IPTW 추정
    d_iptw = iptw_diff(df, covars)
    ci_iptw = cluster_bootstrap_ci(df, lambda b: iptw_diff(b, covars), args.n_boot, args.seed)

    est = pd.DataFrame([
        {"method": "보정 전 차이", "estimate_pp": round(d_naive * 100, 1),
         "ci_low_pp": round(ci_naive[0] * 100, 1), "ci_high_pp": round(ci_naive[1] * 100, 1),
         "note": f"chi2={chi2:.2f}, p={p_chi:.3f}"},
        {"method": "IPTW 보정 차이", "estimate_pp": round(d_iptw * 100, 1),
         "ci_low_pp": round(ci_iptw[0] * 100, 1), "ci_high_pp": round(ci_iptw[1] * 100, 1),
         "note": f"공변량 {len(covars)}개, 안정화 가중"},
    ])
    est.to_csv(out / "03_effect_estimates.csv", index=False, encoding="utf-8-sig")

    print("\n[3] 효과 추정 (spike - random, 퍼센트포인트)")
    print(est.to_string(index=False))

    # 5) 활동량 층화
    df["act_q"] = pd.qcut(df["SnKeyStrokes"].rank(method="first"), 4,
                          labels=["Q1(최소)", "Q2", "Q3", "Q4(최대)"])
    strat = (
        df.groupby(["act_q", "trigger"], observed=True)["y"]
        .agg(n="size", yes_rate="mean").reset_index()
        .pivot(index="act_q", columns="trigger", values=["n", "yes_rate"])
    )
    strat.columns = [f"{a}_{b}" for a, b in strat.columns]
    if {"yes_rate_spike", "yes_rate_random"} <= set(strat.columns):
        strat["diff_pp"] = ((strat["yes_rate_spike"] - strat["yes_rate_random"]) * 100).round(1)
    for col in [c for c in strat.columns if c.startswith("yes_rate")]:
        strat[col] = (strat[col] * 100).round(1)
    strat.reset_index().to_csv(out / "04_stratified.csv", index=False, encoding="utf-8-sig")

    print("\n[4] 활동량(타이핑 수) 4분위 층화")
    print(strat.reset_index().to_string(index=False))

    print(f"\n집계 결과 저장: {out}")
    print("개별 레코드는 저장하지 않음")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
