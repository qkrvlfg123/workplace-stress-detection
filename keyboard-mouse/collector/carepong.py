# -*- coding: utf-8 -*-
"""
케어퐁 — 실사용 GUI (하루 종일 켜두는 버전)
· 논문 기반 16개 피처로 스트레스 지수 판정 (모델은 그대로, 안 건드림)
· 타이밍 피처(오타 몰림·입력 리듬·Idle 지속)는 '저장만' (2차 활용용, 판정엔 미사용)
· ESM 설계: 컴 켠 후 1h·4h·8h 정기 + 랜덤(총 6회) + 고부하 30분 지속 알람
· 데이터는 1분마다 CSV 저장. 창 최소화해도 백그라운드 기록. VS Code 등과 충돌 없음.

[준비]  pip install pynput pandas numpy pygetwindow  (sklearn/joblib 불필요!)
        같은 폴더에 stress_model.json
[실행]  python carepong.py            # 실사용(1분) ← 하루 종일 이걸로
        python carepong.py 20         # 테스트(20초, 빨리 확인용. 실수집은 쓰지 말 것)
[종료]  창 X. (저장은 1분마다 이미 됨)
[프라이버시] 키 '내용' 저장 안 함. 종류별 개수와 '타이밍'만.
"""
import sys, math, csv, os, random, time
from datetime import datetime
import tkinter as tk
import numpy as np, pandas as pd, json
from pynput import keyboard, mouse

WINDOW_SEC=60; MODEL_PATH="stress_model.json"
if len(sys.argv)>1: WINDOW_SEC=int(sys.argv[1])

# ── 테스터 식별 (사람 단위 검증·누수 방지의 필수 정보) ──
# 같은 사람은 항상 같은 ID 사용(차수가 달라도). 차수만 숫자로 바꿔가며 참여.
print("="*50)
print(" 케어퐁 데이터 수집 — 테스터 정보 입력")
print("="*50)
import re as _re
def _ask_id():
    while True:
        v = input(" 본인 ID = 이니셜 + 숫자4자리 (예: HY1234, 뒤 숫자는 전화번호 뒷자리): ").strip().upper()
        v = "".join(ch for ch in v if ch.isalnum())        # 공백·기호 제거
        if _re.fullmatch(r"[A-Z]{1,4}[0-9]{4}", v): return v
        print("   ⚠ 형식이 안 맞아요. 영문 이니셜 + 숫자 4자리로 입력하세요. 예: HY1234")
try:
    PERSON_ID = _ask_id()
    SESSION   = input(" 차수 (예: 1, 2, 3 …): ").strip() or "1"
except EOFError:
    PERSON_ID="HY0000"; SESSION="1"
PERSON_ID = "".join(ch for ch in PERSON_ID if ch.isalnum() or ch in "_-")  # 파일명 안전
CSV_PATH = f"carepong_{PERSON_ID}_s{SESSION}.csv"   # 사람·차수별 파일 분리
print(f" → ID={PERSON_ID}, 차수={SESSION}, 저장파일={CSV_PATH}")
print("="*50)

# ── PPG 측정 주소 (이 버전은 QR 미사용 / 2차에서 사용) ──
# QR에 서버 주소 + 본인 ID(PERSON_ID)를 실어, 키보드 데이터와 PPG 데이터가 같은 ID로 이어짐.
import urllib.parse
# 측정 웹 주소. 실제 값은 환경변수로 주입합니다.
PPG_PAGE   = os.environ.get("MEASURE_WEB_URL", "").strip()
# 측정 서버 주소. 실제 값은 환경변수로 주입합니다.
PPG_SERVER = os.environ.get("PPG_SERVER_URL", "").strip()
PPG_URL = PPG_PAGE + "?server=" + urllib.parse.quote(PPG_SERVER, safe="") + "&user=" + urllib.parse.quote(PERSON_ID)
QR_IMG_PATH = None
# 자가보고 정답지(O/X·1~5)를 QR에 실어 측정 웹→서버→시트에 함께 저장
self_report = {"ox": None, "lv": None}
def build_ppg_url():
    u = PPG_PAGE + "?server=" + urllib.parse.quote(PPG_SERVER, safe="") + "&user=" + urllib.parse.quote(PERSON_ID)
    if self_report["ox"] is not None: u += "&sr_ox=" + str(self_report["ox"])
    if self_report["lv"] is not None: u += "&sr_lv=" + str(self_report["lv"])
    return u
def make_qr_image(url):
    try:
        import qrcode
        q = qrcode.QRCode(box_size=5, border=2); q.add_data(url); q.make(fit=True)
        p = f"ppg_qr_{PERSON_ID}.png"
        q.make_image(fill_color="#0e3a4c", back_color="white").save(p)
        return p
    except Exception:
        return None
try:
    import qrcode
    _qr = qrcode.QRCode(box_size=5, border=2)
    _qr.add_data(PPG_URL); _qr.make(fit=True)
    _qr.make_image(fill_color="#0e3a4c", back_color="white").save(f"ppg_qr_{PERSON_ID}.png")
    QR_IMG_PATH = f"ppg_qr_{PERSON_ID}.png"
    print(f" → PPG QR 생성됨 (과부하 시 자동 표시): {PPG_URL}")
except Exception:
    print(f" → (qrcode 미설치: QR 대신 주소 표시)  pip install qrcode 로 설치 권장")
    print(f"   PPG 측정 주소: {PPG_URL}")

# ESM 설정 (근거: 직장 ESM 하루 3~5회가 표준, 1회↑마다 순응률 ~1%p↓ → 하루 3~4회 최적)
MORNING_MIN=30          # 업무 시작 30분 후 mild 기준선(1번, 고정)
DAILY_MIN=3             # 하루 최소 측정 보장 횟수
DAILY_MAX=4             # 하루 최대(5↑면 순응률 급락)
SUSTAIN_WIN=30          # 과부하 판정 창(분)
SUSTAIN_NEED_MIN=20     # 그 30분 중 20분(2/3) 이상 과부하면 알람 — 연속 아닌 누적
RANDOM_GAP_MIN=60       # 랜덤 팝업은 직전 팝업서 60분↑ 지나야
IDLE_RESET_HR=4         # 자리 비움(활동 없음) 4시간↑ → 세션 리셋
STUCK_HR=3.5            # mild 후 이 시간 아무 팝업 없으면 랜덤 강제
ALWAYS_ON_TOP=True

# 논문 기반 16개 (판정용)
FEATURES=["SnKeyStrokes","SnChars","SnSpecialKeys","SnDirectionKeys","SnErrorKeys",
          "SnShortcutKeys","SnSpaces","CharactersRatio","ErrorKeyRatio","SnMouseAct",
          "SnLeftClicked","SnRightClicked","SnDoubleClicked","SnWheel","SnDragged","SnMouseDistance"]
# 타이밍 피처 (저장만, 판정 미사용)
TIMING=["iki_mean","iki_std","iki_cv","pause_2s","pause_5s","pause_total_sec","burst_ratio",
        "err_burst","backspace_rate","idle_max_sec","idle_total_sec","active_ratio",
        "km_switch","window_switch"]

# 버전무관 모델(json) 로드 — sklearn/joblib 불필요, 어떤 파이썬·패키지 버전에서도 동일 작동
with open(MODEL_PATH, "r", encoding="utf-8") as _f:
    M = json.load(_f)
CUT_INT = int(M['cut_intervene']); CUT_REP = int(M['cut_report'])
SPIKE_SCORE = CUT_INT

_med   = np.array(M['impute_median'], dtype=float)
_mean  = np.array(M['scaler_mean'],   dtype=float)
_scale = np.array(M['scaler_scale'],  dtype=float)
_coef  = np.array(M['coef'],          dtype=float)
_intc  = float(M['intercept'])
_isox  = np.array(M['iso_x'], dtype=float)
_isoy  = np.array(M['iso_y'], dtype=float)
_FEATS = M['features']

def predict_index_from_row(row_dict):
    """16개 피처 dict → 스트레스 지수(0~100). 순수 numpy, 버전 무관."""
    x = np.array([row_dict.get(f, 0.0) for f in _FEATS], dtype=float)
    x = np.where(np.isnan(x), _med, x)          # 결측 → median
    x = (x - _mean) / _scale                    # 표준화
    z = float(np.dot(_coef, x)) + _intc         # 로짓
    p = 1.0 / (1.0 + np.exp(-z))                # 확률
    p = float(np.interp(p, _isox, _isoy))       # 보정
    return int(round(p * 100))

DIRECTION={keyboard.Key.left,keyboard.Key.right,keyboard.Key.up,keyboard.Key.down}
ERRORKEYS={keyboard.Key.backspace,keyboard.Key.delete}
MODS={keyboard.Key.ctrl,keyboard.Key.ctrl_l,keyboard.Key.ctrl_r,keyboard.Key.alt,keyboard.Key.alt_l,
      keyboard.Key.alt_r,keyboard.Key.cmd,keyboard.Key.cmd_l,keyboard.Key.cmd_r,
      keyboard.Key.shift,keyboard.Key.shift_l,keyboard.Key.shift_r}
def fresh(): return {k:0 for k in ['SnKeyStrokes','SnChars','SnSpecialKeys','SnDirectionKeys',
    'SnErrorKeys','SnShortcutKeys','SnSpaces','SnMouseAct','SnLeftClicked','SnRightClicked',
    'SnDoubleClicked','SnWheel','SnDragged']}
c=fresh(); mouse_dist=0.0; last_pos=None; pressed=set()
# 창 전환 감지 (횟수만, 창 이름은 저장 안 함 — 보안). 라이브러리 없으면 비활성.
try:
    import pygetwindow as gw
    HAS_GW=True
except Exception:
    HAS_GW=False
_win_state={"last":None,"switch":0}
# 타이밍 원자료
key_ts=[]; err_ts=[]; act_ts=[]; last_kind=[None]  # 활동 시각(초 기준), 마지막 입력종류(k/m)
win_start=[time.time()]

def _now(): return time.time()-win_start[0]

def on_press(key):
    global c
    t=_now()
    c['SnKeyStrokes']+=1; key_ts.append(t); act_ts.append(t)
    if last_kind[0]=='m': c.setdefault('_kmsw',0)
    last_kind[0]='k'
    if key in MODS: pressed.add(key); c['SnSpecialKeys']+=1; return
    if key in DIRECTION: c['SnDirectionKeys']+=1; return
    if key in ERRORKEYS: c['SnErrorKeys']+=1; err_ts.append(t); return
    if key==keyboard.Key.space: c['SnSpaces']+=1; return
    if hasattr(key,'char') and key.char is not None:
        if any(mm in pressed for mm in MODS): c['SnShortcutKeys']+=1
        else: c['SnChars']+=1
    else: c['SnSpecialKeys']+=1
def on_release(key): pressed.discard(key)
def on_click(x,y,b,p):
    if not p: return
    if last_kind[0]=='k': c['_kmsw']=c.get('_kmsw',0)+1
    c['SnMouseAct']+=1; act_ts.append(_now()); last_kind[0]='m'
    if b==mouse.Button.left: c['SnLeftClicked']+=1
    if b==mouse.Button.right: c['SnRightClicked']+=1
def on_scroll(x,y,dx,dy): c['SnMouseAct']+=1; c['SnWheel']+=1; act_ts.append(_now())
def on_move(x,y):
    global mouse_dist,last_pos
    if last_pos is not None: mouse_dist+=math.hypot(x-last_pos[0],y-last_pos[1])
    last_pos=(x,y)

def snapshot():
    """16개 피처 + 타이밍 피처 계산, 카운터/원자료 리셋."""
    global c,mouse_dist,key_ts,err_ts,act_ts
    s=dict(c); md=mouse_dist
    kts=list(key_ts); ets=list(err_ts); ats=sorted(act_ts)
    # 리셋
    c=fresh(); mouse_dist=0.0; key_ts=[]; err_ts=[]; act_ts=[]; win_start[0]=time.time()
    # 16개
    cr=s['SnChars']/s['SnKeyStrokes'] if s['SnKeyStrokes'] else 0
    den=s['SnChars']+s['SnSpaces']; er=s['SnErrorKeys']/den if den else 0
    s['CharactersRatio']=round(cr,4); s['ErrorKeyRatio']=round(er,4); s['SnMouseDistance']=round(md,1)
    # ── 파생변수 대량 계산 (저장만, 판정 미사용) ──
    if len(kts)>=2:
        iki=np.diff(sorted(kts)); iki=iki[iki>0]
    else:
        iki=np.array([])
    iki_mean=float(np.mean(iki)) if len(iki) else 0.0
    iki_std=float(np.std(iki)) if len(iki) else 0.0
    iki_cv=float(iki_std/iki_mean) if iki_mean>0 else 0.0
    # 멈춤(pause): 키 간격이 2s/5s 이상인 횟수, 1s 이상 총 멈춤시간
    pause_2s=int((iki>=2).sum()) if len(iki) else 0
    pause_5s=int((iki>=5).sum()) if len(iki) else 0
    pause_total=float(iki[iki>=1].sum()) if len(iki) else 0.0
    # 연타(burst): 0.15s 이내 연속 입력 비율
    burst_ratio=float((iki<0.15).mean()) if len(iki) else 0.0
    # 오타 몰림 + 백스페이스 비율
    err_burst=sum(1 for i in range(1,len(ets)) if ets[i]-ets[i-1]<0.3)
    total_keys=s['SnKeyStrokes'] if s['SnKeyStrokes'] else 0
    backspace_rate=float(s['SnErrorKeys']/total_keys) if total_keys else 0.0
    # Idle: 활동 간 최장 공백, 총 idle 시간
    if ats:
        gaps=np.diff([0.0]+ats+[WINDOW_SEC]); idle_max=float(gaps.max())
        idle_total=float(gaps[gaps>=1].sum())
        active_ratio=float(len(ats))/WINDOW_SEC
    else:
        idle_max=float(WINDOW_SEC); idle_total=float(WINDOW_SEC); active_ratio=0.0
    # 키-마우스 전환: 활동 종류가 바뀐 횟수
    km_switch=s.get('_kmsw',0)
    # 창 전환: 이번 창 동안 활성 창이 바뀐 횟수(제목 내용 저장 안 함)
    window_switch=_win_state["switch"]; _win_state["switch"]=0
    timing={
        "iki_mean":round(iki_mean,4),"iki_std":round(iki_std,4),"iki_cv":round(iki_cv,4),
        "pause_2s":pause_2s,"pause_5s":pause_5s,"pause_total_sec":round(pause_total,1),
        "burst_ratio":round(burst_ratio,4),
        "err_burst":err_burst,"backspace_rate":round(backspace_rate,4),
        "idle_max_sec":round(idle_max,1),"idle_total_sec":round(idle_total,1),
        "active_ratio":round(active_ratio,4),
        "km_switch":km_switch,"window_switch":window_switch,
    }
    return s, timing

def ensure_header():
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH,"w",newline="",encoding="utf-8-sig") as f:
            csv.writer(f).writerow(["person_id","session","time","minutes_since_start"]+FEATURES+TIMING+["stress_index","overload_label","prompt_type"])

MSG_MORNING="좋은 아침이에요! ☀️  방금 전까지 할 게 많았나요?"
MSG_SPIKE ="방금 꽤 바쁘게 돌아갔나요? 💦"
MSG_RANDOM=["잠깐, 지금 좀 바쁘신가요?",
            "지금 혹시 바쁘신가요?",
            "요즘 페이스 어때요? 지금 좀 바쁜가요?"]

ensure_header()
kb=keyboard.Listener(on_press=on_press,on_release=on_release)
ms=mouse.Listener(on_click=on_click,on_scroll=on_scroll,on_move=on_move)
kb.start(); ms.start()
start=datetime.now()
scale=WINDOW_SEC/60.0           # 테스트(초 단위)와 실측(분)을 같은 코드로
def _w(minutes): return max(1,round(minutes/scale))   # 분 → 창 수
morning_win   = _w(MORNING_MIN)          # 아침 기준선 창
sustain_wins  = _w(SUSTAIN_WIN)          # 과부하 평가 창 길이(30분)
sustain_need  = _w(SUSTAIN_NEED_MIN)     # 그 중 20분 이상
random_gap    = _w(RANDOM_GAP_MIN)       # 랜덤 최소 간격(60분)
stuck_wins    = _w(STUCK_HR*60)          # mild 후 정체 판정
idle_reset    = _w(IDLE_RESET_HR*60)     # 4시간 자리비움

root=tk.Tk(); root.title("CAREPONG"); root.geometry("360x510"); root.configure(bg="#0e3a4c")
# 평소엔 topmost 아님(다른 창에 가려짐), 질문 때만 앞으로
root.attributes("-topmost", False)
IDLE_ALPHA=0.4   # 평소 투명도(흐릿)
ACTIVE_ALPHA=1.0  # 질문 시 투명도(선명)
BASE_W, BASE_H = 360, 510
BIG_W, BIG_H   = 430, 560     # QR 없는 팝업(O/X만)
BIG_QR_H       = 700          # QR 포함 팝업
root.attributes("-alpha", IDLE_ALPHA)   # 시작은 흐릿
tk.Label(root,text="CAREPONG",font=("Arial",17,"bold"),fg="#5ee0cf",bg="#0e3a4c").pack(pady=(12,0))
face=tk.Label(root,text="🙂",font=("Arial",52),bg="#0e3a4c"); face.pack()
idx_lbl=tk.Label(root,text="--",font=("Arial",44,"bold"),fg="#fff",bg="#0e3a4c"); idx_lbl.pack()
tk.Label(root,text="스트레스 지수 (0~100)",font=("Arial",9),fg="#9fe6da",bg="#0e3a4c").pack()
state_lbl=tk.Label(root,text="측정 중...",font=("Arial",12,"bold"),fg="#fff",bg="#0e3a4c"); state_lbl.pack(pady=(4,0))
info_lbl=tk.Label(root,text="",font=("Arial",8),fg="#9fe6da",bg="#0e3a4c"); info_lbl.pack()
timer_lbl=tk.Label(root,text="",font=("Arial",8),fg="#64d8c6",bg="#0e3a4c"); timer_lbl.pack(pady=(2,4))
q_frame=tk.Frame(root,bg="#12455a")
q_lbl=tk.Label(q_frame,text="",font=("Arial",11,"bold"),fg="#ffd9a0",bg="#12455a",wraplength=320,justify="center"); q_lbl.pack(pady=(8,6))
btn_row=tk.Frame(q_frame,bg="#12455a"); btn_row.pack(pady=(0,8))
pending={"row":None,"timing":None,"time":None,"idx":None,"mins":None,"ptype":"none","open":False,"qr_type":False}

# ── PPG QR 표시 정책 (근거 기반) ──
# HRV는 일주기 리듬이 있어 시간대 통제가 중요(아침 고정=기준선), 오후=부하 확인.
# → QR은 하루 최대 2번, '네' 눌렀을 때만. 대상: 아침(session_0)·과부하(spike)·오후(session_1).
#   랜덤·퇴근(session_2)은 O/X만.
QR_MAX_PER_DAY = 2
QR_TYPES = ()   # QR 없음(1차: 자가보고만). 팝업은 그대로 하루 3~4번 뜸
qr_state = {"day": None, "count": 0}
def qr_consume():
    today = datetime.now().date()
    if qr_state["day"] != today:            # 날짜 바뀌면 카운트 리셋
        qr_state["day"] = today; qr_state["count"] = 0
    if qr_state["count"] >= QR_MAX_PER_DAY: return False
    qr_state["count"] += 1; return True

def save_line(label):
    r=pending
    with open(CSV_PATH,"a",newline="",encoding="utf-8-sig") as f:
        csv.writer(f).writerow([PERSON_ID,SESSION,r["time"],r["mins"]]+[r["row"][k] for k in FEATURES]+[r["timing"][k] for k in TIMING]+[r["idx"],label,r["ptype"]])

def dim():
    root.attributes("-alpha", IDLE_ALPHA)
    root.geometry(f"{BASE_W}x{BASE_H}")
    root.attributes("-topmost", False)
    try: root.lower()
    except: pass
def highlight(qr=False):
    root.attributes("-alpha", ACTIVE_ALPHA)
    root.geometry(f"{BIG_W}x{BIG_QR_H if qr else BIG_H}")
    root.deiconify()
    root.attributes("-topmost", True)
    root.lift(); root.focus_force()
    def blink(n=4):
        if n<=0: root.attributes("-alpha",ACTIVE_ALPHA); return
        root.attributes("-alpha", ACTIVE_ALPHA if n%2 else 0.6)
        root.after(120, lambda: blink(n-1))
    blink()

def qr_available():                      # 오늘 QR 한도 남았나 (증가 안 함)
    today=datetime.now().date()
    if qr_state["day"]!=today: qr_state["day"]=today; qr_state["count"]=0
    return qr_state["count"] < QR_MAX_PER_DAY

def close_popup():
    pending["open"]=False
    q_frame.pack_forget()
    for wgt in ("measure_row","level_row","qr_hint","qr_img_lbl","done_btn"):
        try: globals()[wgt].pack_forget()
        except Exception: pass
    self_report["ox"]=None; self_report["lv"]=None
    btn_row.pack(pady=(0,8))              # 다음 팝업 위해 1단계(O/X) 복원
    dim()

# ── 3단계 흐름: (1) 질문 O/X → (2) 측정할래요? → (3) QR ──
def on_answer(val):                      # (1) O/X 응답 → 라벨 저장
    if not pending["open"]: return
    save_line(1 if val==1 else 0)         # 양쪽 라벨 저장(키보드 정답지)
    self_report["ox"] = 1 if val==1 else 0
    self_report["lv"] = None
    info_lbl.config(text=("바빴어요" if val==1 else "괜찮았어요")+" 저장됨")
    # (2) 어느 정도였는지 1~5 물어보기 (QR 없이도 자가보고는 받음)
    q_lbl.config(text="어느 정도였나요?\n1(여유) ~ 5(매우)")
    btn_row.pack_forget(); level_row.pack(pady=(0,8))
    highlight(qr=False)

def on_level(lv):                        # (1.5) 1~5 점수 받고 바로 종료 (QR 없음)
    if not pending["open"]: return
    self_report["lv"] = int(lv)
    info_lbl.config(text=f"{lv}점 저장됐어요. 고마워요!")
    q_lbl.config(text="기록됐어요. 오늘도 수고 많아요 🙂")
    level_row.pack_forget()
    root.after(1200, close_popup)        # 1.2초 뒤 자동으로 닫힘

def show_qr():                           # (3) 측정하기 → 자가보고 실은 QR 생성·표시
    global qr_photo
    if not qr_consume(): close_popup(); return
    measure_row.pack_forget()
    url = build_ppg_url()                 # sr_ox·sr_lv 포함
    p = make_qr_image(url)
    if p:
        try:
            qr_photo = tk.PhotoImage(file=p)
            qr_img_lbl.config(image=qr_photo, text="")
        except Exception:
            qr_img_lbl.config(image="", text="PPG 측정 주소:\n"+url, font=("Arial",7))
    else:
        qr_img_lbl.config(image="", text="PPG 측정 주소:\n"+url, font=("Arial",7))
    q_lbl.config(text="📱 폰으로 아래 QR을 찍어 1분만 측정해줘요")
    qr_img_lbl.pack(pady=(6,8)); done_btn.pack(pady=(0,10))
    highlight(qr=True)

def skip_measure():                      # 건너뛰기
    info_lbl.config(text="측정은 건너뛰었어요")
    close_popup()

# 1단계 버튼 (O/X)
btn_y=tk.Button(btn_row,text="네, 몰아쳤어요",width=12,bg="#ea580c",fg="white",font=("Arial",11,"bold"),relief="flat",command=lambda:on_answer(1))
btn_n=tk.Button(btn_row,text="아니요, 괜찮았어요",width=14,bg="#0d9488",fg="white",font=("Arial",11,"bold"),relief="flat",command=lambda:on_answer(0))
btn_y.grid(row=0,column=0,padx=4); btn_n.grid(row=0,column=1,padx=4)

# 1.5단계 버튼 (스트레스 정도 1~5)
level_row=tk.Frame(q_frame,bg="#12455a")
for _lv in range(1,6):
    _b=tk.Button(level_row,text=str(_lv),width=3,bg="#2563eb",fg="white",
                 font=("Arial",12,"bold"),relief="flat",command=lambda v=_lv:on_level(v))
    _b.grid(row=0,column=_lv-1,padx=3)
_lvhint=tk.Label(level_row,text="1 여유 · 2 조금 · 3 보통 · 4 꽤 · 5 매우",
                 bg="#12455a",fg="#9fe6da",font=("Arial",8))
_lvhint.grid(row=1,column=0,columnspan=5,pady=(4,0))

# 2단계 버튼 (측정하기 / 건너뛰기)
measure_row=tk.Frame(q_frame,bg="#12455a")
btn_m=tk.Button(measure_row,text="측정하기",width=11,bg="#ea580c",fg="white",font=("Arial",11,"bold"),relief="flat",command=lambda:show_qr())
btn_s=tk.Button(measure_row,text="건너뛰기",width=11,bg="#334155",fg="white",font=("Arial",11,"bold"),relief="flat",command=lambda:skip_measure())
btn_m.grid(row=0,column=0,padx=4); btn_s.grid(row=0,column=1,padx=4)

# 3단계: QR 이미지 + 닫기
qr_hint=tk.Label(q_frame,text="",bg="#12455a")   # (호환용, 미사용)
qr_photo=None
if QR_IMG_PATH:
    try: qr_photo=tk.PhotoImage(file=QR_IMG_PATH)
    except Exception: qr_photo=None
if qr_photo is not None:
    qr_img_lbl=tk.Label(q_frame,image=qr_photo,bg="#12455a")
else:
    qr_img_lbl=tk.Label(q_frame,text="PPG 측정 주소:\n"+PPG_URL,font=("Arial",7),fg="#9fe6da",bg="#12455a",wraplength=380,justify="center")
done_btn=tk.Button(q_frame,text="측정했어요 · 닫기",width=16,bg="#0d9488",fg="white",font=("Arial",10,"bold"),relief="flat",command=lambda:close_popup())

st={"win":0,"last_prompt":-999,"ov_hist":[],   # ov_hist: 최근 창들의 과부하 여부(1/0)
    "day_count":0,                             # 오늘 측정(팝업) 횟수
    "cur_date":datetime.now().date(),          # 날짜(자정 리셋 감지)
    "idle_wins":0,                             # 연속 무활동 창 수
    "did_morning":False}                       # 오늘 아침 기준선 했나
rem=[WINDOW_SEC]
start_ref=[start]   # 아침 창 기준점(자리비움 복귀 시 갱신)


def poll_window():
    global HAS_GW
    if not HAS_GW: return
    try:
        w=gw.getActiveWindow()
        title=w.title if w else None
        if title is not None and title!=_win_state["last"]:
            if _win_state["last"] is not None: _win_state["switch"]+=1
            _win_state["last"]=title
    except Exception:
        HAS_GW=False   # 문제가 생기면 창 전환 감지를 꺼서 본체는 계속 돌게 함

def _tick_body():
    rem[0]-=1
    poll_window()   # 1초마다 활성 창 바뀌었나(제목 내용은 저장 안 함, 횟수만)
    timer_lbl.config(text=f"다음 저장까지 {rem[0]}초 · 최소화해도 계속 기록")
    if not pending["open"]:
        info_lbl.config(text=f"이번 창 · 키 {c['SnKeyStrokes']} 클릭 {c['SnLeftClicked']+c['SnRightClicked']}")
    if rem[0]<=0:
        row,timing=snapshot()
        idx=predict_index_from_row(row)
        now=datetime.now(); mins=round((now-start).total_seconds()/60,1); st["win"]+=1; w=st["win"]
        idx_lbl.config(text=str(idx))
        if idx>=CUT_INT: face.config(text="😮‍💨"); state_lbl.config(text="쉬었습니다 갈까요?",fg="#ffb37a")
        elif idx>=CUT_REP: face.config(text="😐"); state_lbl.config(text="좀 몰리는 편",fg="#9ec5ff")
        else: face.config(text="🙂"); state_lbl.config(text="여유로운 편",fg="#8ff0dd")
        # 자정 리셋: 날짜 바뀌면 하루 카운트·아침·누적 초기화
        if now.date()!=st["cur_date"]:
            st["cur_date"]=now.date(); st["day_count"]=0; st["did_morning"]=False
            st["ov_hist"]=[]; st["last_prompt"]=-999
        # 자리비움 리셋: 무활동 창 누적
        act_cnt = row.get("SnKeyStrokes",0)+row.get("SnMouseAct",0)
        st["idle_wins"] = st["idle_wins"]+1 if act_cnt==0 else 0
        if st["idle_wins"]>=idle_reset:
            st["did_morning"]=False; st["ov_hist"]=[]; st["last_prompt"]=-999
            start_ref[0]=now   # 복귀 시점을 새 기준(아침 창 다시 셈)
        # 과부하 이력: 최근 30분(창) 중 과부하(개입컷 이상) 비율
        st["ov_hist"].append(1 if idx>=SPIKE_SCORE else 0)
        if len(st["ov_hist"])>sustain_wins: st["ov_hist"]=st["ov_hist"][-sustain_wins:]
        ov_recent = sum(st["ov_hist"])
        # 데이터 행은 매 창 저장 (라벨은 아직 대기중인 질문이 있으면 그 질문용으로 따로 관리)
        # 질문이 열려 있으면: 그 질문은 그대로 유지(닫지 않음). 이번 창 데이터는 라벨 없이 저장.
        q_open_now = pending["open"]
        # 이번 창 데이터 저장 (질문 대기중이면 라벨 빈칸으로, 아니면 아래 로직대로)
        row_saved=False
        if not q_open_now:
            pending.update({"row":row,"timing":timing,"time":now.strftime("%Y-%m-%d %H:%M:%S"),"idx":idx,"mins":mins,"ptype":"none","open":False})
        else:
            # 질문 열려있음 → 그 질문은 유지, 이번 창 데이터만 즉시 저장(라벨 없음)
            with open(CSV_PATH,"a",newline="",encoding="utf-8-sig") as f:
                import csv as _csv
                _csv.writer(f).writerow([PERSON_ID,SESSION,now.strftime("%Y-%m-%d %H:%M:%S"),mins]+[row[k] for k in FEATURES]+[timing[k] for k in TIMING]+[idx,"","none"])
            row_saved=True
        if q_open_now:
            rem[0]=WINDOW_SEC; return   # 질문 떠있으면 새 질문 안 띄움
        ptype=None; msg=None
        # 복귀/시작 기준으로 아침 창 계산
        gap_from_last = (w - st["last_prompt"])
        under_max = st["day_count"] < DAILY_MAX
        # ① 아침 기준선 (오늘 아직 안 했고, 업무 30분 후 지점)
        if under_max and (not st["did_morning"]) and w>=morning_win:
            ptype="morning"; msg=MSG_MORNING; st["did_morning"]=True
        # ② 과부하: 최근 30분 중 20분↑ 과부하 (직전 팝업과 겹치지 않게 약간 간격)
        elif under_max and ov_recent>=sustain_need and gap_from_last>=sustain_need:
            ptype="spike"; msg=MSG_SPIKE; st["ov_hist"]=[]   # 뜬 뒤 이력 초기화
        # ③ 랜덤 강제: mild 후 정체(STUCK) 시 or 하루 목표 미달 보충. 단 직전 팝업서 60분↑
        elif under_max and st["did_morning"] and gap_from_last>=random_gap and (
                (w - morning_win)>=stuck_wins or st["day_count"]<DAILY_MIN):
            ptype="random"; msg=random.choice(MSG_RANDOM)
        if ptype:
            pending["ptype"]=ptype; pending["open"]=True; st["last_prompt"]=w; st["day_count"]+=1
            pending["qr_type"]=(ptype in QR_TYPES)   # QR 대상 알람인가
            for wgt in (measure_row, qr_img_lbl, done_btn):
                try: wgt.pack_forget()
                except Exception: pass
            btn_row.pack(pady=(0,8))                  # 1단계: O/X 버튼
            q_lbl.config(text=msg); q_frame.pack(fill="x",padx=10,pady=8)
            highlight(qr=False)                       # 처음엔 작은 팝업(질문)
        else:
            save_line("")
        rem[0]=WINDOW_SEC

def tick():
    # 안전 래퍼: 본문에서 어떤 에러가 나도 다음 tick은 반드시 예약됩니다(멈춤 방지)
    try:
        _tick_body()
    except Exception as _e:
        try: info_lbl.config(text=f"(일시 오류 무시: {type(_e).__name__})")
        except Exception: pass
    finally:
        root.after(1000, tick)

def on_close():
    if pending["open"]: save_line("")
    kb.stop(); ms.stop(); root.destroy()
root.protocol("WM_DELETE_WINDOW",on_close)
tk.Label(root,text=f"판정=논문16개 · 타이밍6개는 저장만(2차용) · {WINDOW_SEC}s마다 저장",
         font=("Arial",8),fg="#5a8a99",bg="#0e3a4c").pack(side="bottom",pady=6)
# 창에 마우스 올리면 잠깐 선명(질문 없을 때 확인용)
def on_enter(e):
    if not pending["open"]: root.attributes("-alpha", 0.85)
def on_leave(e):
    if not pending["open"]: root.attributes("-alpha", IDLE_ALPHA)
root.bind("<Enter>", on_enter); root.bind("<Leave>", on_leave)

root.after(500, lambda: root.lower())  # 시작도 뒤로
root.after(1000,tick); root.mainloop()
