# athena/ — 운영 데이터 품질 교차검증

S3에 적재된 운영 처리 테이블(`window_features`, Glue Data Catalog 등록)을 **AWS Athena(Presto SQL)**로 직접 조회해, 중복·품질 문제가 처리 계층까지 전파되는지 독립 검증한 것. (보고서 §3.1.1)

- `queries.sql` — 실제 실행한 3개 쿼리 (①중복 ②품질플래그 ③사용자별 분포)
- `make_athena_figs.py` — 조회 결과를 보고서용 그림으로 (`fig_athena_dup/flags/users.png`)

## 핵심 결과
| 조회 | 결과 | 의미 |
|---|---|---|
| ① 중복 | 전체 140,560 중 76.7% 중복, 분당 최대 421건 | Glue ETL 미dedup → 원본 재처리 불가피 |
| ② 품질 | 전체 `partial_timing`·`unverified_calc_version`, `partial_dynamics` 32.6%, `overlapping_start` 26.8% | 운영 데이터 그대로 사용 불가 |
| ③ 사용자별 | 상위 3명이 창의 93%(평균 타이핑 최저), 활성 유저는 창 46\~107개 | 극단적 편중 + 개인차 → 개인화 필요 |

> 실제 Athena 콘솔 조회 화면은 전체 보고서 §3.1.1 의 그림(`docs/figs/그림_0.png`, `그림_a.png`, `그림_b.png`, `그림_c.png`, `그림_d.png`)으로 들어 있습니다.
>
> 전체 보고서: [`docs/final_report.md`](../../../docs/final_report.md)
