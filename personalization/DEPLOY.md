# 배포·배치 가이드 (인프라/백엔드/모델 담당용)

케어퐁 2차 파이프라인 자동화를 **어디에(S3/EC2/RDS) 넣고 어떻게 연결**하는지 정리한 문서.
코드 자체는 완성이고, 아래는 "환경에 꽂는" 단계만 남은 것. 바로 붙이면 됩니다.

---

## 0. 전체 그림 (무엇이 어디에)

```
[사용자 PC 앱] ──(1분 행동)──▶ RDS.windows
       │                         ▲
       └──(PPG 측정)──▶ RDS.ppg_measure ──원파형──▶ S3
                                 │
              ┌──────────────────┴───────────────────┐
     [EC2: 키보드 모델 서버]              [EC2: PPG 모델 서버]
   kbd_personalize(실시간)              hrv_baseline + stress_judge(실시간)
   kbd_baseline(cron 새벽)              (모델 번들 .pkl 로드)
```

| 레이어 | 무엇 | 자동화 코드가 쓰는 것 |
|---|---|---|
| **RDS** (PostgreSQL) | windows / self_reports / users / **ppg_measure** / kbd_personal_baseline / kbd_global_seed | 전 모듈이 읽고 씁니다 |
| **EC2** | 키보드 모델 서버, PPG 모델 서버 | 서빙·배치 코드가 여기서 돕니다 |
| **S3** | PPG 원파형, 모델 번들(.pkl) | ppg_measure.raw_s3_key, 모델 로드 경로 |

> 버킷·엔드포인트·경로는 팀 실제 값으로 치환(아래 `<...>`). 공개 IP는 민감도 낮습니다. **접속키(.pem)·.env·.pkl 은 절대 커밋 금지**(.gitignore 처리돼 있습니다).

---

## 1. RDS — 테이블 생성 (인프라, 1회)

```bash
psql "postgresql://<user>:<pw>@<rds-endpoint>:5432/carepong" -f schema/ddl.sql
```
생성: `kbd_personal_baseline`, `kbd_global_seed`, `ppg_measure`, `hrv_personal_baseline`.

- **컬럼명은 `schema/SCHEMA-NOTES.md`에 실제 자료와 대조해 정리했습니다.** windows·ppg_measure는 ✅ 확인됐습니다(ppg_measure는 `timestamp`·`s3_key`), self_reports만 라이브 대조 필요. 키보드 기준선 테이블명은 회의 결정사항.
- `ppg_measure`에서 **status='ok' AND grade='저' = 안정(baseline) HRV**.

## 2. EC2 — 키보드 모델 서버 (키보드 모델 담당 + 인프라)

**(a) 코드 배치**
```
/home/ec2-user/carepong-automation/
  ├─ keyboard/   (kbd_personalize.py, kbd_baseline.py, run_kbd_baseline.sh)
  └─ preprocess/ (dedup_aggregate.py, label_validity.py)   ← keyboard가 import
```
`.env` 생성(`cp .env.example .env` 후 RDS 접속정보). `pip install psycopg2-binary numpy`.

**(b) 서빙 훅 (실시간, 점수 직전 1줄)**
```python
from kbd_personalize import get_personalized_features
x = get_personalized_features(user_id)      # 개인화된 16-벡터, 없으면 None
score = model.predict_proba([x])[0,1] if x is not None else <기존 로직>
```

**(c) 기준선 배치 (cron)**
```bash
# 최초 1회 수동(전체 공통 시드 먼저 만들어야 서빙이 콜드값을 읽음)
cd /home/ec2-user/carepong-automation/keyboard && python3 kbd_baseline.py
# 이후 cron (deploy/crontab.txt)
0 4 * * *  /home/ec2-user/carepong-automation/keyboard/run_kbd_baseline.sh
```

## 3. EC2 — PPG 모델 서버 (PPG 모델 담당)

- `hrv/hrv_baseline.py` + `stress_judge.py` 는 **이미 PPG repo main 반영 완료**. (server_rds.py에서 호출)
- 호출부:
```python
from hrv_baseline import get_personal_calm_hrv
from stress_judge import judge_stress
calm = get_personal_calm_hrv(user_id)
result = judge_stress(hrv, "<모델 번들 경로>/ppg_stress_base_maus_60s.pkl", personal_calm_hrv=calm)
```
- **모델 번들 위치**: `ppg_stress_base_maus_60s.pkl`(v5, base-v5-maus-hr-60s). 서버 로컬 또는 S3에서 로드. 콜드값(pop_stats)은 번들 내장(mean_hr 78.31 / rmssd 39.42 / sdnn 57.45 / pnn50 17.09 — 실제 번들과 일치 확인됐습니다).
- `ppg_measure` 테이블만 생기면 측정 쌓이는 순간 자동 발동(콜드→개인 자동 전환).

## 4. S3 — 원파형·모델 번들

| 용도 | 경로(예시) | 쓰는 곳 |
|---|---|---|
| PPG 원파형 | `s3://<carepong-bucket>/ppg-raw/<user_id>/<measured_at>.json` | `ppg_measure.raw_s3_key`에 이 키 저장 |
| 모델 번들 | `s3://<carepong-bucket>/models/ppg_stress_base_maus_60s.pkl` | PPG 서버가 기동 시 내려받아 로드 |

- 원파형은 용량이 크므로 RDS엔 수치(HRV 4지표)만, 원파형은 S3. `ppg_measure.raw_s3_key`로 연결.
- `user_id`(CP-xxxxxxxx)는 windows·ppg_measure·S3 경로에서 **동일하게** 써야 조인·결합됩니다.

## 5. 담당별 체크리스트

| 담당 | 할 일 |
|---|---|
| 인프라 | ddl 실행 · 키보드 기준선 1회 수동 · cron 등록 · DB 보안그룹(서버 IP만) · S3 버킷/경로 |
| 백엔드 | 컬럼명 확인 · status 4종 저장 · 15분 유효창 · 트리거 규칙 · ppg_measure 저장 시 user_id/raw_s3_key |
| 프론트 | 과부하 팝업 문구 · HRV 유도 팝업 · status 전송 |
| 키보드 모델 | 서빙 훅 1줄 · keyboard+preprocess 배치 |
| PPG 모델 | 번들 S3 배치 · 호출부(이미 main) 확인 |

## 6. 동작 확인
```bash
# 기준선 생성 확인
psql ... -c "SELECT count(*) FROM kbd_personal_baseline; SELECT * FROM kbd_global_seed;"
# 서빙 개인화 확인
python3 keyboard/kbd_personalize.py <user_id>     # 벡터 출력이면 OK
# 순응률
python3 preprocess/label_validity.py
# HRV 콜드→개인 전환: judge_stress 반환의 used_reference 확인
```
