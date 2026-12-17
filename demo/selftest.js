// 이식 일치 검사 — 브라우저용 model.js 가 파이썬 경로와 같은 값을 내는지 확인합니다.
//
//   node demo/selftest.js
//
// 입력은 keyboard-mouse/models/validation_samples.json (파이썬 predict.py 의 기대값).
// 역방향 시험도 같이 돕니다. 계수를 일부러 틀리면 이 검사가 FAIL 을 내야 합니다.
// FAIL 을 못 내면 검사 자체가 무의미하므로 그때도 종료코드 1 로 떨어뜨립니다.

import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';
import { MODEL, predict } from './model.js';

const here = dirname(fileURLToPath(import.meta.url));
const originPath = join(here, '..', 'keyboard-mouse', 'models', 'validation_samples.json');
const copyPath = join(here, 'validation_samples.json');
const originRaw = readFileSync(originPath, 'utf-8');
const copyRaw = readFileSync(copyPath, 'utf-8');
const samples = JSON.parse(copyRaw);

// 페이지는 demo/ 안의 사본을 읽습니다(그 폴더만으로도 배포되게). 사본이 원본에서
// 밀리면 검사가 통과하는데 페이지는 다른 값을 쓰는 상태가 되므로 여기서 막습니다.
const copyInSync = originRaw === copyRaw;

const near = (a, b, tol = 0.05) =>
  (a === null || a === undefined) && (b === null || b === undefined)
    ? true
    : a !== null && b !== null && Math.abs(a - b) <= tol;

function run(label) {
  const rows = [];
  for (const s of samples) {
    const got = predict(s.input);
    const exp = s.expected;
    const bad = [];
    if (!near(got.score, exp.score)) bad.push('score');
    if (!near(got.prob, exp.prob, 0.0005)) bad.push('prob');
    if (!near(got.raw_prob, exp.raw_prob, 0.0005)) bad.push('raw_prob');
    if (got.level !== exp.level) bad.push('level');
    if (got.imputed.slice().sort().join(',') !== (exp.imputed || []).slice().sort().join(','))
      bad.push('imputed');
    rows.push({ case: s.case, expected: exp.score, got: got.score, level: got.level,
                ok: bad.length === 0, bad });
  }
  const pass = rows.every((r) => r.ok);
  console.log(`\n[${label}]`);
  for (const r of rows) {
    console.log(
      `  ${r.ok ? 'PASS' : 'FAIL'}  ${r.case}  기대 ${r.expected} / 산출 ${r.got}` +
        (r.level ? ` (${r.level})` : '') +
        (r.ok ? '' : `  어긋난 항목: ${r.bad.join(', ')}`)
    );
  }
  return pass;
}

const forward = run('이식 일치 — 검증 샘플 ' + samples.length + '건');

// 역방향: 계수 하나를 0.3 만큼 틀리게 바꾸면 위 검사가 반드시 깨져야 합니다.
const keep = MODEL.coef[1];
MODEL.coef[1] = keep + 0.3;
const perturbed = run('역방향 시험 — SnChars 계수를 +0.3 틀리게 넣음 (FAIL 이 나와야 정상)');
MODEL.coef[1] = keep;

const restored = run('계수 복원 후 재확인');

console.log('');
console.log(`[사본 동일성] ${copyInSync ? 'PASS' : 'FAIL'}  demo/validation_samples.json ` +
            '= keyboard-mouse/models/validation_samples.json');
if (!copyInSync) {
  console.error('데모 사본이 원본과 다릅니다. demo/validation_samples.json 을 다시 복사할 것.');
  process.exit(1);
}
if (!forward) { console.error('이식 값이 파이썬 기대값과 다릅니다.'); process.exit(1); }
if (perturbed) { console.error('계수를 틀렸는데도 통과했습니다. 검사가 아무것도 잡지 못합니다.'); process.exit(1); }
if (!restored) { console.error('복원 후에도 어긋납니다. 검사가 상태를 오염시킵니다.'); process.exit(1); }
console.log('모두 통과 — 이식 값 일치, 틀린 계수는 걸러짐.');
