// 1차 행동 모델(키보드·마우스) — 브라우저·Node 공용 추론 모듈
//
// keyboard-mouse/models/model_v1.json 에서 자동 생성한 상수를 그대로 씁니다.
// 계산 경로는 quickstart/keyboard_model/predict.py 와 같습니다.
//   16피처 → 결측 중앙값 대체 → 표준화 → 로지스틱 → isotonic 보정 → 지수 0~100
// 손으로 옮긴 값이 아니라 생성값이므로 모델 파일과 어긋날 수 없습니다.

export const MODEL = {
  "features": [
    "SnKeyStrokes",
    "SnChars",
    "SnSpecialKeys",
    "SnDirectionKeys",
    "SnErrorKeys",
    "SnShortcutKeys",
    "SnSpaces",
    "CharactersRatio",
    "ErrorKeyRatio",
    "SnMouseAct",
    "SnLeftClicked",
    "SnRightClicked",
    "SnDoubleClicked",
    "SnWheel",
    "SnDragged",
    "SnMouseDistance"
  ],
  "impute_median": [
    69.0,
    40.0,
    27.0,
    0.0,
    5.0,
    0.0,
    8.0,
    0.6117075000000001,
    0.079042,
    12.0,
    6.0,
    0.0,
    0.0,
    1.0,
    1.0,
    7161.1602995
  ],
  "scaler_mean": [
    85.08752817430504,
    53.443651389932384,
    31.64387678437265,
    3.3636363636363638,
    9.262208865514651,
    0.772351615326822,
    11.138993238166792,
    0.5037164552967693,
    0.20990849586776858,
    15.77648384673178,
    7.062734785875282,
    0.236664162283997,
    0.43163035311795644,
    3.9819684447783623,
    2.0127723516153266,
    10580.556444015401
  ],
  "scaler_scale": [
    73.72970975055169,
    51.17237500671023,
    27.467831025474535,
    11.331823237294705,
    12.444331007907243,
    1.877147663463453,
    11.33630717844137,
    0.2760002226521795,
    1.3638620602079798,
    14.579144969007954,
    6.5271933997676985,
    0.7123736203472145,
    1.3557702494510526,
    6.4410035595395,
    2.906091282800465,
    11754.269504461641
  ],
  "coef": [
    0.41330800800601125,
    0.47123795670619717,
    0.23149676521598153,
    -0.2790637553034542,
    -0.12347349713071117,
    0.11336488878428778,
    -0.46656602969994365,
    -0.12992916165816898,
    -0.04086794317034989,
    0.08275945749089168,
    0.708727825040094,
    0.10693734332634665,
    -0.12386657399989003,
    0.027974373650152973,
    -0.4382945412918213,
    -0.00045554089898870633
  ],
  "intercept": 0.47458343189488444,
  "iso_x": [
    0.07790780337274933,
    0.29583964350810854,
    0.29707090172377176,
    0.48285853289645,
    0.4829047576458077,
    0.5015088070589385,
    0.5015661487847682,
    0.5373681874051028,
    0.5373779612543723,
    0.5439783074558893,
    0.5441511686136602,
    0.6041364040354612,
    0.6044248677370071,
    0.6626771862066758,
    0.6628659269263554,
    0.692131306558462,
    0.6921313785948714,
    0.707728708461962,
    0.7078529767558708,
    0.7092115731656119,
    0.7093908972878981,
    0.9947400929034115
  ],
  "iso_y": [
    0.3548387096774194,
    0.3548387096774194,
    0.42448979591836733,
    0.42448979591836733,
    0.52,
    0.52,
    0.5588235294117648,
    0.5588235294117648,
    0.5769230769230769,
    0.5769230769230769,
    0.5979643765903305,
    0.5979643765903305,
    0.6256281407035175,
    0.6256281407035175,
    0.6544502617801048,
    0.6544502617801048,
    0.6964285714285714,
    0.6964285714285714,
    0.7142857142857143,
    0.7142857142857143,
    0.7412280701754385,
    0.7412280701754385
  ],
  "cut_report": 50,
  "cut_intervene": 63
};

export const FEATURES = MODEL.features;
export const CUT_OBSERVE = MODEL.cut_report;      // 50
export const CUT_INTERVENE = MODEL.cut_intervene; // 63

/** isotonic 단조 보간 — predict.py _isotonic 과 같습니다. */
export function isotonic(p) {
  const X = MODEL.iso_x, Y = MODEL.iso_y;
  if (p <= X[0]) return Y[0];
  if (p >= X[X.length - 1]) return Y[Y.length - 1];
  for (let i = 1; i < X.length; i++) {
    if (p <= X[i]) {
      const x0 = X[i - 1], x1 = X[i], y0 = Y[i - 1], y1 = Y[i];
      return x1 === x0 ? y1 : y0 + ((y1 - y0) * (p - x0)) / (x1 - x0);
    }
  }
  return Y[Y.length - 1];
}

/**
 * shrinkage 개인화 — quickstart/keyboard_model/personalize.py 와 같습니다.
 * mu_eff = w * 개인평균 + (1 - w) * 전체평균,  w = n / (n + k)
 * 중심만 개인 쪽으로 옮기고 스케일은 전체 공통 표준편차를 씁니다.
 */
export const DEFAULT_K = 300;
export function shrinkWeight(n, k = DEFAULT_K) {
  return n ? n / (n + k) : 0;
}

/**
 * 지수 산출. features 는 {피처명: 값} 이고 빠진 값은 학습 중앙값으로 대체합니다.
 * personal 을 주면 그 사용자의 평소 평균 쪽으로 중심을 옮긴 뒤 판정합니다.
 * 활동이 0인 창(키+마우스 합 0)은 판정하지 않고 null 을 돌려줍니다.
 */
export function predict(features, personal = null, n = 0, k = DEFAULT_K) {
  const thresholds = { report: CUT_OBSERVE, intervene: CUT_INTERVENE };
  const ks = Number(features.SnKeyStrokes) || 0;
  const ma = Number(features.SnMouseAct) || 0;
  if (ks + ma === 0) {
    return { score: null, prob: null, raw_prob: null, level: null, imputed: [],
             contrib: [], thresholds, note: 'activity-zero window' };
  }

  const w = personal ? shrinkWeight(n, k) : 0;
  const imputed = [], contrib = [];
  let z = MODEL.intercept;

  FEATURES.forEach((name, i) => {
    let v = features[name];
    if (v === undefined || v === null || Number.isNaN(Number(v))) {
      v = MODEL.impute_median[i];
      imputed.push(name);
    } else {
      v = Number(v);
    }
    const scale = MODEL.scaler_scale[i];
    if (!scale) { contrib.push({ name, z: 0, contrib: 0 }); return; }
    // 개인화를 끄면 mu 는 전체 평균이므로 predict.py 와 완전히 같은 경로가 됩니다.
    const pm = personal && personal[name] !== undefined ? personal[name] : MODEL.scaler_mean[i];
    const mu = w * pm + (1 - w) * MODEL.scaler_mean[i];
    const zi = (v - mu) / scale;
    const ci = MODEL.coef[i] * zi;
    z += ci;
    contrib.push({ name, z: zi, contrib: ci });
  });

  const raw = 1 / (1 + Math.exp(-z));
  const prob = isotonic(raw);
  const score = Math.round(prob * 1000) / 10;
  const level = score < CUT_OBSERVE ? 'normal' : score < CUT_INTERVENE ? 'observe' : 'intervene';
  return { score, prob: Math.round(prob * 1e4) / 1e4, raw_prob: Math.round(raw * 1e4) / 1e4,
           level, imputed, contrib, w, thresholds };
}
