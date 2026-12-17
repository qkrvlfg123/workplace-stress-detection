# -*- coding: utf-8 -*-
"""
package_model.py — 서빙 패키지 zip 만들기 (S3 models/ 에 올릴 것)
================================================================
공감챗봇 emotion_model.zip 과 같은 방식: 서빙에 필요한 파일만 zip 하나로 묶습니다.
EC2의 deploy.sh가 이 zip을 S3에서 받아 풀고 uvicorn으로 띄웁니다.

사용 (저장소 루트 또는 server/ 어디서든):
  python server/package_model.py            → dist/carepong_ppg_hrv_v5_<날짜>.zip
  aws s3 cp dist/carepong_ppg_hrv_v5_<날짜>.zip "s3://$S3_BUCKET/models/"

버킷 이름은 레포에 두지 않고 `S3_BUCKET` 환경변수로 주입합니다.
"""
import os, sys, zipfile
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = {                                           # zip 안 이름 → 저장소 경로
    "ppg_stress_base_maus_60s.pkl": "model/ppg_stress_base_maus_60s.pkl",
    "ppg_pipeline.py":              "model/ppg_pipeline.py",
    "stress_judge.py":              "model/stress_judge.py",
    "server_rds.py":                "server/server_rds.py",
    "requirements-serve.txt":       "server/requirements-serve.txt",
    "ppg_measure.sql":              "server/ppg_measure.sql",
    ".env.example":                 "server/.env.example",
}

def main():
    out_dir = os.path.join(ROOT, "dist"); os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"carepong_ppg_hrv_v5_{date.today():%Y-%m-%d}.zip")
    missing = [p for p in FILES.values() if not os.path.exists(os.path.join(ROOT, p))]
    if missing:
        sys.exit(f"[오류] 파일 없음: {missing}")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in FILES.items():
            z.write(os.path.join(ROOT, p), name)
    print(f"생성: {out}")
    for name in FILES: print(f"  · {name}")
    bucket = os.environ.get("S3_BUCKET") or os.environ.get("PPG_S3_BUCKET") or "$S3_BUCKET"
    print(f"\n업로드:  aws s3 cp \"{out}\" \"s3://{bucket}/models/\"")

if __name__ == "__main__":
    main()
