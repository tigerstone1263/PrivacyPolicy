// 12키 링: 키를 누르면 같은 릭이 그 키의 악보와 소리로 바뀐다. 앱의 '익히기' 화면을 짧게 맛보는 용도.
// 악보 외곽선과 음 높이는 앱이 그린 것 그대로다(_dev/apps/Dailick/keys.json). 계산은 순수 함수 — _dev/test_ring.js 가 node 로 확인한다.
(function (root) {
  var BPM = 120;            // 앱의 기본 템포
  var SWING = 2 / 3;        // 스윙 8분음표: 앞 음이 박의 3분의 2

  function midiToHz(m) { return 440 * Math.pow(2, (m - 69) / 12); }

  // 8분음표마다 시작 시각과 길이(초)
  function schedule(count, bpm) {
    var beat = 60 / bpm, out = [];
    for (var i = 0; i < count; i++) {
      var off = i % 2 === 1;
      out.push({ at: (Math.floor(i / 2) + (off ? SWING : 0)) * beat, dur: (off ? 1 - SWING : SWING) * beat });
    }
    return out;
  }
  // 한 키가 차지하는 길이(초): 다음 키는 다음 마디 첫 박에서 시작한다
  function barLength(count, bpm) { return Math.ceil(count / 8) * 4 * 60 / bpm; }

  // [도형 번호, x, y, 음 번호(-1 이면 음이 아님)] 목록을 <path> 로
  function staffPaths(key, glyphs) {
    return key.s.map(function (p) {
      return '<path' + (p[3] >= 0 ? ' data-n="' + p[3] + '"' : '') + ' d="M' + p[1] + ' ' + p[2] + glyphs[p[0]] + '"/>';
    }).join('');
  }

  root.DailickRing = { BPM: BPM, SWING: SWING, midiToHz: midiToHz, schedule: schedule, barLength: barLength, staffPaths: staffPaths };
  if (typeof document === 'undefined' || !document.getElementById) return;

  var sec = document.getElementById('ring');
  var AC = root.AudioContext || root.webkitAudioContext;
  if (!sec || !AC) return;   // 소리를 못 내면 악보와 안내 문구만 남는다

  var data = JSON.parse(document.getElementById('ring-data').textContent);
  var ink = sec.querySelector('.ring-ink');
  var words = [].slice.call(sec.querySelectorAll('.ring-staff text'));
  var cells = [].slice.call(sec.querySelectorAll('.rk'));
  var mid = sec.querySelector('.ring-key'), count = sec.querySelector('.ring-count');
  var btn = sec.querySelector('.ring-play'), ico = btn.querySelector('.ico'), lbl = btn.querySelector('.lbl');
  var staff = sec.querySelector('.ring-staff');
  var d = sec.dataset;
  var ua = navigator.userAgent || '';
  var ios = /iPhone|iPad|iPod/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1);
  var audio = null, unlocked = false, out = null, timers = [], heard = {}, touring = false;
  sec.classList.add('ring-ready');

  // iPhone 은 Web Audio 를 벨소리 채널로 내서 무음 모드면 안 들린다 — 미디어 채널로 바꾼다 (eartest.js 와 같은 방법)
  var SILENT_WAV = 'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQQAAACAgICA';
  function unlock() {
    if (unlocked) return;
    unlocked = true;
    if (navigator.audioSession) { try { navigator.audioSession.type = 'playback'; } catch (e) {} return; }
    if (ios) {
      var el = document.createElement('audio');
      el.setAttribute('playsinline', ''); el.src = SILENT_WAV;
      var p = el.play(); if (p && p.catch) p.catch(function () {});
    }
  }

  function tone(hz, t0, dur) {
    var g = audio.createGain();
    g.gain.setValueAtTime(0.0001, t0);
    g.gain.exponentialRampToValueAtTime(0.24, t0 + 0.01);
    g.gain.setTargetAtTime(0.0001, t0 + dur * 0.8, 0.07);
    g.connect(out);
    [[1, 1], [2, 0.42], [3, 0.2], [4, 0.1], [5, 0.05]].forEach(function (p) {
      var o = audio.createOscillator(), h = audio.createGain();
      o.type = 'sine'; o.frequency.value = hz * p[0];
      h.gain.setValueAtTime(p[1], t0);
      if (p[0] > 1) h.gain.setTargetAtTime(0.0001, t0, 0.5 / p[0]);
      o.connect(h); h.connect(g); o.start(t0); o.stop(t0 + dur + 0.6);
    });
  }

  function later(ms, f) { timers.push(root.setTimeout(f, ms)); }
  function light(n) {
    [].forEach.call(ink.querySelectorAll('[data-n]'), function (p) { p.classList.toggle('now', +p.getAttribute('data-n') === n); });
    words.forEach(function (w, i) { w.classList.toggle('now', i === n); });
  }
  function label() { ico.textContent = touring ? '■' : '▶'; lbl.textContent = touring ? d.stop : d.play; }

  function show(i) {
    var k = data.keys[i];
    ink.innerHTML = staffPaths(k, data.glyphs);
    words.forEach(function (w, n) { w.setAttribute('x', k.x[n]); });
    staff.setAttribute('aria-label', k.ko);
    mid.textContent = k.name;
    cells.forEach(function (c, n) { c.classList.toggle('now', n === i); c.setAttribute('aria-pressed', n === i ? 'true' : 'false'); });
  }

  function hush() {
    timers.forEach(root.clearTimeout.bind(root)); timers = [];
    if (out) { try { out.disconnect(); } catch (e) {} out = null; }
    light(-1);
  }

  function stop() { touring = false; hush(); label(); }

  function play(i, then) {
    try {
      unlock();
      audio = audio || new AC();
      if (audio.resume) { var r = audio.resume(); if (r && r.catch) r.catch(function () {}); }
    } catch (e) { sec.classList.remove('ring-ready'); return; }
    hush();
    show(i);
    out = audio.createGain(); out.connect(audio.destination);
    var midi = data.keys[i].midi, times = schedule(midi.length, BPM), t = audio.currentTime + 0.06;
    times.forEach(function (s, n) {
      tone(midiToHz(midi[n]), t + s.at, s.dur);
      later(60 + s.at * 1000, function () { light(n); });
    });
    var bar = barLength(midi.length, BPM) * 1000;
    later(60 + bar - 40, function () {
      light(-1);
      heard[i] = true; cells[i].classList.add('heard');
      var n = Object.keys(heard).length;
      count.textContent = n === data.keys.length ? d.all : d.heard.replace('{n}', n);
      if (then) then();
    });
  }

  function tour(i, left) {
    play(i, function () {
      if (left > 1) tour((i + 1) % data.keys.length, left - 1); else stop();
    });
  }

  cells.forEach(function (c, i) {
    c.addEventListener('click', function () { touring = false; label(); play(i); });
    c.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); touring = false; label(); play(i); }
    });
  });
  btn.addEventListener('click', function () {
    if (touring) { stop(); return; }
    var from = Math.max(0, cells.findIndex(function (c) { return c.classList.contains('now'); }));
    touring = true; label(); tour(from, data.keys.length);
  });
  document.addEventListener('visibilitychange', function () { if (document.hidden) stop(); });
})(typeof window !== 'undefined' ? window : this);
