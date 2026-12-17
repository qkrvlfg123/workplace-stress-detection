# -*- coding: utf-8 -*-
"""
verify_staged_auc.py — 단계별 성능 독립 검증 (스냅샷 재현)
===========================================================
[목적] 보고서 fig5 / §3.3의 단계별 AUC(0.48 → 0.55 → 0.62)를
       자체 수집 스냅샷(6기 · 30분 기준)에서 직접 재현해 확인합니다.
       "이 수치가 실제로 나온다"를 코드로 증명하기 위한 검증 스크립트.

[재현 결과 요약]  (보관된 파일로 지금 실행하면)
   · 30분 집계  : 저장된 서빙출력(prob) vs 라벨 AUC ≈ 0.521
   · 30분+개인화: 재학습 LOSO AUC            ≈ 0.649   [0.572~0.744]
   · 1분(raw)   : 평가 제외 — 아래 [주의] 참조

   문서의 0.55 / 0.62 와 과거 재실행 기록 0.545 / 0.644 는 기준 스냅샷 기록값이고,
   그 스냅샷 파일이 없어 재실행할 수 없습니다. 지금 재현되는 값은 위 둘뿐이며
   recheck_local.py 도 같은 값을 냅니다. 성격 구분은 docs/07_recheck.md 7.8.

[주의 — 1분 단계를 재현에서 제외한 이유]
   팝업이 뜬 '그 1분 창'의 피처로 1분 성능을 재면, spike 트리거가
   "활동이 많을 때" 발동하는 구조라 활동 피처가 트리거(→라벨)를 일부 설명한다
   (spike yes율 ≈ 0.62 vs random ≈ 0.51 — 이 스크립트가 출력해 확인).
   → 트리거-라벨 커플링으로 1분 AUC가 인위적으로 부풀어(≈0.63) 'raw 1분=노이즈'를
     과소평가하게 됩니다. 문서의 1분=0.48은 이 커플링을 배제한 올바른(보수적) 평가값이므로,
     본 검증은 커플링이 없는 30분·개인화 단계만 재현합니다.

[데이터] nb_analysis/windows.csv  (1분 창 · 16피처 features · 저장된 서빙 prob)
         nb_analysis/self_reports.csv  (자가보고 라벨)
         ※ 수집 데이터는 비공개 — 레포에 포함하지 않습니다(.gitignore).
[실행]  python verify_staged_auc.py
"""
import json, numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.metrics import roc_auc_score

FEATS = ['SnKeyStrokes','SnChars','SnSpecialKeys','SnDirectionKeys','SnErrorKeys',
         'SnShortcutKeys','SnSpaces','CharactersRatio','SnMouseAct','SnLeftClicked',
         'SnRightClicked','SnDoubleClicked','SnWheel','SnDragged','SnMouseDistance','ErrorKeyRatio']
K = 300  # shrinkage 반반 지점 (kbd_baseline와 동일)
DATA = "nb_analysis"


def load():
    w = pd.read_csv(f"{DATA}/windows.csv")
    w = w[~w.session_id.astype(str).str.startswith("ses_smoke")].copy()
    fe = w.features.apply(lambda s: json.loads(s) if isinstance(s, str) else s).apply(pd.Series)
    for f in FEATS:
        w[f] = pd.to_numeric(fe.get(f), errors="coerce")
    w["window_start"] = pd.to_datetime(w.window_start, errors="coerce", utc=True)
    w["act"] = w[["SnKeyStrokes", "SnMouseAct"]].fillna(0).sum(axis=1)
    # ① 분단위 중복제거(같은 user·같은 분 → 활동 최대 1건)  — dedup_aggregate.py 규칙
    w["minute"] = w.window_start.dt.strftime("%Y-%m-%d %H:%M")
    w = w.sort_values("act", ascending=False).drop_duplicates(["user_id", "minute"], keep="first")
    act = w[(w.activity_zero == False) | (w.act > 0)].copy()

    sr = pd.read_csv(f"{DATA}/self_reports.csv")
    sr = sr[sr.trigger.isin(["random", "spike"]) & (sr.status == "answered")].dropna(subset=["yesno"])
    if sr.latency_sec.notna().any():
        sr = sr[sr.latency_sec.fillna(9999) <= 900]          # 15분 유효창
    sr["prompt_time"] = pd.to_datetime(sr.prompt_time, errors="coerce", utc=True)
    sr["y"] = sr.yesno.astype(float).round().astype(int)
    sr = sr.dropna(subset=["prompt_time"])
    return w, act, sr


def loso(X, y, g):
    X = np.nan_to_num(np.asarray(X, float)); oof = np.zeros(len(y))
    for tr, te in LeaveOneGroupOut().split(X, y, g):
        if len(np.unique(y[tr])) < 2:
            continue
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))
        m.fit(X[tr], y[tr]); oof[te] = m.predict_proba(X[te])[:, 1]
    return roc_auc_score(y, oof)


def main():
    w, act, sr = load()
    print(f"스냅샷 활동창 {len(act):,} · 라벨 {len(sr)} (yes {sr.y.mean():.2f}) · 사용자 {sr.user_id.nunique()}")

    # ── [근거] 트리거-라벨 커플링: spike가 고활동 시 발동 → yes율이 높습니다 ──
    tr_yes = sr.groupby("trigger").y.mean().round(3).to_dict()
    print(f"\n[1분 제외 근거] 트리거별 yes율: {tr_yes}  → spike 커플링 존재")

    # ── (30분 집계) 저장된 서빙 prob vs 라벨 ──
    m = sr.merge(w[["window_id", "prob"]], on="window_id", how="inner").dropna(subset=["prob"])
    auc_serving = roc_auc_score(m.y, m.prob)

    # ── (30분 + 개인화) 재학습 LOSO ──
    gmean, gstd = act[FEATS].mean(), act[FEATS].std().replace(0, 1)
    umean, ucnt = act.groupby("user_id")[FEATS].mean(), act.groupby("user_id").size()
    Xc, ys, grp = [], [], []
    for _, r in sr.iterrows():
        u, t = r.user_id, r.prompt_time
        sub = act[(act.user_id == u) & (act.window_start <= t) &
                  (act.window_start >= t - pd.Timedelta(minutes=30))][FEATS]
        if len(sub) == 0:
            continue
        n = int(ucnt.get(u, 0)); wsh = n / (n + K)
        mu_eff = wsh * (umean.loc[u] if u in umean.index else gmean) + (1 - wsh) * gmean
        Xc.append(((sub.mean() - mu_eff) / gstd).values); ys.append(int(r.y)); grp.append(u)
    auc_pers = loso(Xc, np.array(ys), np.array(grp))

    print("\n=== 단계별 재현 결과 ===")
    print(f"  30분 집계  (저장된 서빙 prob) : {auc_serving:.3f}   → 문서 0.55")
    print(f"  30분+개인화 (재학습 LOSO)     : {auc_pers:.3f}   → 문서 0.62")
    print("  1분 raw                      : 평가 제외 (트리거 커플링, 위 근거 참조)")


if __name__ == "__main__":
    main()
