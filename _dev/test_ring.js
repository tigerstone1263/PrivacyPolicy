// Dailick 12키 링(Dailick/assets/js/ring.js)의 계산과 자료(keys.json)를 DOM 없이 확인한다. 실패 시 exit 1.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const ctx = {}; ctx.window = ctx;
vm.runInNewContext(fs.readFileSync(path.join(__dirname, '..', 'Dailick', 'assets', 'js', 'ring.js'), 'utf8'), ctx);
const R = ctx.DailickRing;
const D = JSON.parse(fs.readFileSync(path.join(__dirname, 'apps', 'Dailick', 'keys.json'), 'utf8'));
let bad = 0;
const ok = (c, msg) => { if (!c) { bad++; console.log('ring: ' + msg); } };

ok(R, 'DailickRing 이 노출되지 않음');
// 순서는 앱의 링과 같다: C 부터 4도씩
const order = ['C', 'F', 'Bb', 'Eb', 'Ab', 'Db', 'Gb', 'B', 'E', 'A', 'D', 'G'];
ok(D.keys.map(k => k.k).join() === order.join(), '키 순서가 앱과 다름: ' + D.keys.map(k => k.k));
const pc = { C: 0, F: 5, Bb: 10, Eb: 3, Ab: 8, Db: 1, Gb: 6, B: 11, E: 4, A: 9, D: 2, G: 7 };
const step = m => m.slice(1).map((v, i) => v - m[i]).join();
const c = D.keys[0];
for (const k of D.keys) {
  // 어느 키에서나 같은 릭이다: 음 사이 간격이 같고, C 에서 그 키만큼 옮겨졌다
  ok(k.midi.length === 8 && k.x.length === 8, k.k + ' 음이 8개가 아님');
  ok(step(k.midi) === step(c.midi), k.k + ' 음 간격이 C 와 다름');
  ok(((k.midi[0] - c.midi[0] - pc[k.k]) % 12 + 12) % 12 === 0, k.k + ' 옮긴 높이가 틀림');
  ok(k.s.every(p => D.glyphs[p[0]] && p[3] >= -1 && p[3] < 8), k.k + ' 도형 번호 오류');
  ok(new Set(k.s.filter(p => p[3] >= 0).map(p => p[3])).size === 8, k.k + ' 악보에 없는 음이 있음');
  ok((R.staffPaths(k, D.glyphs).match(/<path/g) || []).length === k.s.length, k.k + ' 악보 도형 수가 다름');
}
ok(Math.abs(R.midiToHz(69) - 440) < 1e-9, 'A4 != 440');
const s = R.schedule(8, 120);
ok(s[0].at === 0 && Math.abs(s[1].at - 1 / 3) < 1e-9 && Math.abs(s[2].at - 0.5) < 1e-9, '스윙 8분음표 시각이 틀림');
ok(s.every((n, i) => i === 7 || Math.abs(n.at + n.dur - s[i + 1].at) < 1e-9), '음 사이가 비거나 겹침');
ok(R.barLength(8, 120) === 2, '한 마디 길이가 2초가 아님');
process.exit(bad ? 1 : 0);
