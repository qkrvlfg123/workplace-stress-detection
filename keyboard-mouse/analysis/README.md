# analysis/ — 1차(키보드·마우스) 모델링 분석 코드

전체 보고서([`docs/final_report.md`](../../docs/final_report.md))의 **1차 모델 통계·검증·구조 분석**을 재현하는 스크립트 모음. 각 스크립트가 만드는 그림이 보고서의 해당 절 근거이며, 보고서에 실린 판본은 [`docs/figs/`](../../docs/figs)에 있습니다.

## 데이터 취급
- 테스터 **수집 원본 데이터(`nb_analysis/windows.csv`, `self_reports.csv` 등)는 커밋하지 않습니다.** 건강 관련 기록이기 때문입니다.
- 스크립트는 로컬에 `nb_analysis/` 폴더(원본 CSV)가 있을 때 실행됩니다. 원본은 팀 비공개 저장소·RDS에서 받습니다.
- 커밋되는 것은 **코드뿐**. 그림은 실행할 때 로컬에 생성되고, 보고서용 판본만 `docs/figs/`에 들어 있습니다.

## 스크립트 → 보고서 섹션 매핑
| 스크립트 | 생성 그림 | 보고서 섹션 |
|---|---|---|
| `01_eda_preprocess.py` | 정규화·스케일러·중복탐지·시간대·사용자별 타이핑·피처선정 AUC | §2.3 전처리 / §3.1 중복 / §3.4 시간대 / §4.1 개인화 |
| `02_group_comparison_rhythm.py` | 상관·집단비교 박스플롯·효과크기(Cliff δ)+FDR·리듬 순열검정 | §2.4 상관·집단비교 / §3.5 리듬 기각 |
| `03_association_structure.py` | 상관 히트맵·상호정보량(MI)·PCA 구조 | §2.4 비선형 연관·다중공선성·구조 분석 |
| `verify_staged_auc.py` | 단계별 AUC **독립 검증**(30분 0.548≈0.55 · 개인화 재현) | §3.3 단계별 성능 재현 |
| `recheck_local.py` | DB 없이 보관 CSV만으로 **재검증** — 중복 구조·중복분 동일성·라벨 단계·개인화 달성도·유의성 | [docs/07_recheck.md](../../docs/07_recheck.md) |
| `verify_baseline_anchor.py` | 개인 기준선을 **전체 평균 / 아침 앵커 / 저활동 하위** 로 바꿔 비교 — shrinkage 가중치 고정, 짝지은 부트스트랩 | [docs/07_recheck.md](../../docs/07_recheck.md) 7.10 |
| `verify_scale_personalization.py` | 개인화가 **타이핑량 의존**을 지웠는지 + 표준화 대안 3종 비교(분산 개인화·피처 백분위·사용자별 컷) | [docs/07_recheck.md](../../docs/07_recheck.md) 7.11 |
| `make_fig13.py` | 그림 13(중복 버그 탐지) 생성 — 좌우 패널 출처를 원본 추출본으로 통일 | [docs/07_recheck.md](../../docs/07_recheck.md) 7.2 |
| `athena/` | Athena 데이터 품질 교차검증(중복·품질플래그·사용자별) | §3.1.1 Athena 검증 |

> `verify_staged_auc.py`는 보고서 fig5/§3.3 수치를 스냅샷(6기·30분 기준)에서 직접 재현해 확인하는 **검증 코드**.
>
> `recheck_local.py`는 Athena·RDS를 내린 뒤 보관 CSV만으로 같은 수치를 다시 계산합니다. 경로를 인자로 줍니다.
>
> `verify_scale_personalization.py`는 영문 학습 모델을 한글 사용자에게 쓸 때 남는 타이핑량 의존을 측정합니다. 개인화가 충분히 쌓인 사용자(w ≥ 0.7)에서도 상관이 +0.33으로, **개인 기준선 보정이 의존의 절반도 지우지 못했습니다**(판단기록 F10). 대안 셋 중 둘은 더 나쁘고, 사용자별 컷만 +0.15로 줄이되 AUC -0.051을 내줍니다. 경로를 인자로 줍니다.
>
> `verify_baseline_anchor.py`는 아침 체크인을 저부하 앵커로 쓰려던 설계(판단기록 F8)가 실제로 나은지 확인합니다. 결과는 전체 평균 0.649 · 아침 앵커 0.571 로 **현재 구현이 낫습니다**(짝지은 차이 +0.073 [+0.005 ~ +0.146], p = 0.031). 경로를 인자로 줍니다.
> ```
> python recheck_local.py --windows-raw raw.csv --self-reports sr.csv \
>                         --windows-snap snap.csv --baseline base.csv
> ```
> 1분 raw 단계는 spike 트리거 커플링(고활동 시 발동 → yes율↑)으로 과대추정되므로 평가에서 제외하며, 그 근거(트리거별 yes율)를 함께 출력합니다.

## 실행
```bash
pip install -r ../requirements.txt   # numpy pandas scipy scikit-learn matplotlib
# 원본 데이터(nb_analysis/)를 이 폴더 기준 상위에 둔 뒤:
python 01_eda_preprocess.py
python 02_group_comparison_rhythm.py
python 03_association_structure.py
```
한글 폰트: Noto Sans CJK (`/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc`) 사용.

## 방법론 요약
- **모델**: 16피처(키보드 9 + 마우스 7) 로지스틱 회귀 + Isotonic 보정, SWELL 학습 AUC 0.63.
- **검증**: 사람 단위 분리 교차검증(LOSO), 집단비교 풀셋(Shapiro·Mann-Whitney·Cohen d·Cliff δ·BH-FDR·카이제곱), 리듬 파생변수 순열검정(p≈0.90 → 기각).
- **구조 분석**: 상관 히트맵(다중공선성), 상호정보량(비선형 연관, 최대 0.13), PCA(저차원 분리 어려움 → 결합 근거).
- **개인화**: shrinkage `μ_eff = w·개인 + (1−w)·전체`, `w=n/(n+k)`, K=300.

## 보고서 값과 재실행 값의 차이

| 단계 | 보고서(기준 스냅샷) | `verify_staged_auc.py` 재실행 기록 |
|---|---|---|
| 30분 집계 | 0.55 | 0.545 |
| 30분 + 개인화 | 0.619 (재계산 0.612) | 약 0.644 |

스냅샷 시점과 전처리 조건 차이에서 옵니다. 개인화 단계 AUC는 스냅샷에 따라 0.585\~0.644 범위로 기록되어 있고, 둘 다 보고서 신뢰구간(0.525\~0.698) 안에 듭니다. 대표값은 기준 스냅샷(2026-11-02\~03 재추출, 31명·라벨 157건)의 **0.619**를 씁니다.

**현재 재현값은 30분 집계 0.521 · 개인화 0.649.** 위 표의 0.545 도 같은 성격의 기록값. 위의 "약 0.644"는 입력이 조금 달랐던 한 번의 기록이고, 보관된 파일로 지금 다시 돌리면 `verify_staged_auc.py` 와 `recheck_local.py` 가 둘 다 **0.649** 를 냅니다. 기록값과 재현값을 섞지 않도록 성격을 구분해 둡니다. 자세한 대조는 [docs/07_recheck.md](../../docs/07_recheck.md) 7.8.
