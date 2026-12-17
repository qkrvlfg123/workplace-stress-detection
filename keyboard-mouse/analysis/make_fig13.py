# -*- coding: utf-8 -*-
"""
make_fig13.py — 그림 13(중복 버그 탐지) 생성
=============================================
[배경] 이전 판본은 좌우 패널의 출처가 달랐습니다. 왼쪽(194,484 → 108,566)은 원본
       추출본인데 오른쪽 분포는 11-02 스냅샷(53,300행·최대 355건)이었습니다.
       §3.1 본문이 44.2%(원본)와 355건(스냅샷)을 한 문장에 담고 있어 출처를
       원본 추출본 하나로 통일했습니다. 자세한 내용은 docs/07_recheck.md 7.2.

[출력] 좌 — raw 대 분단위 중복제거 행 수
       우 — 같은 사용자·같은 분에 들어온 전송 수 분포 (1~8, 9+)

[데이터] 비공개. 레포에 포함하지 않습니다. 경로를 인자로 줍니다.
[실행]  python make_fig13.py <windows_raw.csv> <out.png>
"""
import sys
import pathlib
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams["font.family"] = "Malgun Gothic"   # 한글 폰트. 환경에 맞게 바꿉니다
plt.rcParams["axes.unicode_minus"] = False

BLUE, GRAY, TEXT, GRID = "#1f6fe0", "#6b7280", "#191919", "#e5e7eb"


def main(src, out):
    w = pd.read_csv(src, usecols=["user_id", "window_start"])
    w["ts"] = pd.to_datetime(w.window_start, errors="coerce", utc=True)
    sizes = w.groupby([w.user_id, w.ts.dt.floor("min")]).size()

    total, uniq, mx = len(w), len(sizes), int(sizes.max())
    vc = sizes.value_counts().sort_index()
    bins = [int(vc.get(k, 0)) for k in range(1, 9)] + [int(vc[vc.index >= 9].sum())]
    labels = [str(k) for k in range(1, 9)] + ["9+"]
    print(f"raw {total:,} · 고유 {uniq:,} · 최대 {mx} · 9건 이상 {bins[-1]:,}")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.7, 5.11), dpi=100)
    fig.suptitle("중복 버그 탐지 — 같은 사람·같은 분에 여러 번 전송된 걸 묶어 발견",
                 fontsize=11, color=TEXT, y=0.975)

    vals = [total, uniq]
    bars = ax1.bar(["raw\n(전체 전송)", "분단위\n중복제거"], vals,
                   color=[GRAY, BLUE], width=0.62)
    for b, v in zip(bars, vals):
        ax1.text(b.get_x() + b.get_width() / 2, v + total * 0.012, f"{v:,}",
                 ha="center", fontsize=10.5, color=TEXT)
    ax1.set_title(f"중복 {100*(total-uniq)/total:.1f}% 제거", fontsize=11.5,
                  color=TEXT, pad=10)
    ax1.set_ylabel("행 수", fontsize=10, labelpad=10)
    ax1.set_ylim(0, total * 1.1)

    bars2 = ax2.bar(labels, bins, color=BLUE, width=0.66)
    ax2.set_title(f"탐지법: (user,분)으로 묶어 count>1 = 중복 (최대 {mx}건/분)",
                  fontsize=11.5, color=TEXT, pad=10)
    ax2.set_xlabel("같은 사용자·같은 '분'에 들어온 전송 수", fontsize=10)
    ax2.set_ylabel("해당 분 개수", fontsize=10, labelpad=10)
    ax2.set_ylim(0, max(bins) * 1.12)
    for b, v in zip(bars2, bins):
        if v >= max(bins) * 0.02:
            ax2.text(b.get_x() + b.get_width() / 2, v + max(bins) * 0.015, f"{v:,}",
                     ha="center", fontsize=8.5, color=TEXT)
    ax2.annotate(f"9건 이상이 {bins[-1]:,}개 분\n(최대 {mx}건)",
                 xy=(8, bins[-1]), xytext=(6.1, max(bins) * 0.42),
                 fontsize=9, color=TEXT,
                 arrowprops=dict(arrowstyle="->", color=GRAY, linewidth=1.2))

    for ax in (ax1, ax2):
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.set_axisbelow(True)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        ax.spines["left"].set_color("#c2c2c2")
        ax.spines["bottom"].set_color("#c2c2c2")
        ax.tick_params(colors=TEXT, labelsize=9.5)

    fig.tight_layout(rect=(0, 0, 1, 0.95))
    out = pathlib.Path(out)
    fig.savefig(out, dpi=100, facecolor="white")
    print("저장:", out, f"{out.stat().st_size:,} bytes")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])
