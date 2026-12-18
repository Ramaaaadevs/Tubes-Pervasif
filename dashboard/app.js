'use strict';
/* Dashboard SmartPlant Care. Semua data lewat REST API backend (lihat docs/api-contract.md). */

const DEVICE = new URLSearchParams(location.search).get('id') || 'plant01';
const API = `/api/devices/${encodeURIComponent(DEVICE)}`;
const POLL_MS = 5000;
const STALE_S = 60;          // data lebih tua dari ini dianggap lama
const MAX_WATER_S = 30;

const $ = (id) => document.getElementById(id);
const S = { latest: null, settings: null, profiles: [], readings: [], range: 60, metric: 'soil', timer: null };

/* ---------- API ---------- */
const getKey = () => sessionStorage.getItem('spc_key') || '';

async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { 'X-API-Key': getKey(), 'Content-Type': 'application/json', ...(opts.headers || {}) },
  });
  if (res.status === 401) { showLogin(); throw new Error('unauthorized'); }
  if (!res.ok) {
    let msg = `Server membalas ${res.status}`;
    try { const j = await res.json(); if (j.detail) msg = typeof j.detail === 'string' ? j.detail : msg; } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}
const post = (path, body) => api(path, { method: 'POST', body: JSON.stringify(body) });

/* ---------- format ---------- */
const nf = new Intl.NumberFormat('id-ID', { maximumFractionDigits: 1 });
const num = (v, d = 1) => (v == null || Number.isNaN(v) ? '--' : v.toLocaleString('id-ID', { maximumFractionDigits: d }));
const clock = (ts) => new Date(ts * 1000).toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' }).replace('.', ':');
const dayClock = (ts) => {
  const d = new Date(ts * 1000);
  const same = d.toDateString() === new Date().toDateString();
  return same ? clock(ts) : `${d.toLocaleDateString('id-ID', { day: 'numeric', month: 'short' })} ${clock(ts)}`;
};
const ago = (ts) => {
  const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
  if (s < 60) return `${s} detik lalu`;
  if (s < 3600) return `${Math.round(s / 60)} menit lalu`;
  return `${Math.round(s / 3600)} jam lalu`;
};
const esc = (t) => String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const TRIGGER = { auto: 'Otomatis', manual: 'Manual', emergency: 'Darurat', telegram: 'Telegram', dashboard: 'Dashboard' };
const ALERT = {
  tank_empty: ['Tandon kosong', 'crit'], sensor_error: ['Sensor bermasalah', 'crit'],
  offline: ['Alat offline', 'warn'], deferred_heat: ['Siram ditunda', 'warn'],
};

function toast(msg, bad = false) {
  const t = $('toast');
  t.textContent = msg; t.className = 'toast' + (bad ? ' bad' : ''); t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 3500);
}

/* ---------- login ---------- */
function showLogin() { clearInterval(S.timer); $('login').hidden = false; $('keyInput').focus(); }
$('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  sessionStorage.setItem('spc_key', $('keyInput').value.trim());
  $('loginErr').hidden = true;
  try { await api(`${API}/latest`); $('login').hidden = true; $('keyInput').value = ''; start(); }
  catch (err) { if (err.message === 'unauthorized') $('loginErr').hidden = false; }
});

/* ---------- gauge (tanah) ---------- */
const GY0 = 340, GH = 320;
const gy = (p) => GY0 - (Math.max(0, Math.min(100, p)) / 100) * GH;

function buildGauge() {
  $('gauge').innerHTML = `
    <defs><clipPath id="tube"><rect x="20" y="20" width="50" height="320" rx="25"/></clipPath></defs>
    <rect x="20" y="20" width="50" height="320" rx="25" fill="#fff" stroke="#15251b" stroke-width="2"/>
    <g clip-path="url(#tube)">
      <rect id="gFill" class="g-fill" x="20" y="${GY0}" width="50" height="0" fill="#2a6fb0"/>
    </g>
    <g id="gTicks"></g>`;
}
function drawTicks() {
  const s = S.settings; if (!s) return;
  const marks = [['kritis', s.soil_critical], ['siram', s.soil_low], ['target', s.soil_target]];
  $('gTicks').innerHTML = marks.map(([n, v]) =>
    `<line class="g-tick" x1="66" x2="82" y1="${gy(v)}" y2="${gy(v)}"/>
     <text class="g-lab" x="88" y="${gy(v) + 4}">${n} ${v}%</text>`).join('');
}
function setGauge(p) {
  const el = $('gFill'); if (!el) return;
  const v = p == null ? 0 : p;
  el.setAttribute('y', gy(v)); el.setAttribute('height', GY0 - gy(v));
  el.setAttribute('fill', S.settings && v < S.settings.soil_critical ? '#b23a2b' : '#2a6fb0');
}

/* ---------- render ---------- */
const STATUS_MSG = {
  deferred_heat: ['Siram ditunda: siang terik, menunggu lebih sejuk.', 'warn'],
  tank_empty: ['Tandon kosong. Pompa terkunci, isi air dulu.', 'crit'],
  sensor_error: ['Sensor bermasalah. Pompa dikunci demi keamanan.', 'crit'],
  watering: ['Sedang menyiram…', 'ok'],
};
function verdict(l) {
  if (l.status && STATUS_MSG[l.status]) return STATUS_MSG[l.status];
  const s = S.settings;
  if (l.soil == null) return ['Data tanah belum valid.', 'warn'];
  if (!s) return ['', 'ok'];
  if (l.soil < s.soil_critical) return ['Sangat kering. Perlu air segera.', 'crit'];
  if (l.soil < s.soil_low) return ['Mulai kering, akan disiram.', 'warn'];
  return ['Lembap, tanaman aman.', 'ok'];
}
const isStale = (l) => l && Date.now() / 1000 - l.ts > STALE_S;

function renderLatest() {
  const l = S.latest; if (!l) return;
  $('plantName').textContent = l.id || DEVICE;

  const conn = $('conn');
  if (l.online === false) { conn.className = 'conn off'; $('connText').textContent = `Alat offline, terakhir ${ago(l.ts)}`; }
  else if (isStale(l)) { conn.className = 'conn stale'; $('connText').textContent = `Data lama (${ago(l.ts)})`; }
  else { conn.className = 'conn on'; $('connText').textContent = 'Alat online'; }

  $('soilVal').textContent = num(l.soil);
  setGauge(l.soil);
  const [text, cls] = verdict(l);
  const v = $('verdict'); v.textContent = text; v.className = 'verdict ' + cls;
  $('updated').textContent = `Diperbarui ${clock(l.ts)}`;

  $('tempVal').textContent = num(l.temp);
  $('humVal').textContent = num(l.hum, 0);
  $('lightVal').textContent = num(l.light, 0);
  $('lightNote').textContent = l.light > 30000 ? 'Sangat terang' : '';

  const tankMin = S.settings ? S.settings.tank_min : 15;
  const tb = $('tankBar');
  if (typeof l.tank === 'boolean') {           // simulate.py lama mengirim true/false
    $('tankVal').textContent = l.tank ? 'Ada air' : 'Kosong';
    tb.style.width = l.tank ? '100%' : '0%'; tb.className = l.tank ? '' : 'low';
  } else {
    $('tankVal').textContent = l.tank == null ? '--' : `${num(l.tank, 0)} %`;
    tb.style.width = `${l.tank || 0}%`; tb.className = l.tank != null && l.tank < tankMin ? 'low' : '';
  }
  $('pumpVal').textContent = l.pump ? 'Menyala' : 'Mati';

  $('modeAuto').classList.toggle('on', l.mode === 'auto');
  $('modeManual').classList.toggle('on', l.mode === 'manual');
  $('modeAuto').setAttribute('aria-pressed', l.mode === 'auto');
  $('modeManual').setAttribute('aria-pressed', l.mode === 'manual');

  const tankEmpty = l.status === 'tank_empty' || (typeof l.tank === 'boolean' ? !l.tank : l.tank != null && l.tank < tankMin);
  const offline = l.online === false;
  const hint = $('waterHint');
  $('btnWater').disabled = tankEmpty || offline;
  hint.hidden = !(tankEmpty || offline);
  hint.textContent = offline ? 'Alat offline, perintah tidak bisa dikirim.' : 'Tandon kosong, isi air dulu.';
}

function renderHistory(list) {
  $('histBody').innerHTML = list.length ? list.map((e) => `
    <tr><td>${dayClock(e.ts)}</td><td>${esc(TRIGGER[e.trigger] || e.trigger)}</td>
    <td>${num(e.duration, 0)} dtk</td><td>${num(e.soil_before)} → ${num(e.soil_after)}%</td></tr>`).join('')
    : '<tr><td colspan="4" class="empty">Belum ada penyiraman.</td></tr>';
}
function renderAlerts(list) {
  $('alertList').innerHTML = list.length ? list.map((a) => {
    const [label, cls] = ALERT[a.type] || [a.type, 'warn'];
    return `<li><span class="tag ${cls}">${esc(label)}</span><span>${esc(a.message || '')}</span><span class="t">${dayClock(a.ts)}</span></li>`;
  }).join('') : '<li class="empty">Belum ada peringatan.</li>';
}

function renderSettings() {
  const s = S.settings; if (!s) return;
  const form = $('setForm');
  if (!form.contains(document.activeElement)) {        // jangan timpa saat sedang diketik
    $('sLow').value = s.soil_low; $('sCrit').value = s.soil_critical; $('sTarget').value = s.soil_target;
  }
  const sel = $('sProfile');
  if (S.profiles.length && sel.options.length !== S.profiles.length) {
    sel.innerHTML = S.profiles.map((p) => `<option value="${esc(p.name)}">${esc(p.name)}</option>`).join('');
  }
  if (s.profile && document.activeElement !== sel) sel.value = s.profile;
  drawTicks();
}

/* ---------- chart ---------- */
const METRIC = {
  soil: { label: 'Kelembapan tanah (%)', min: 0, max: 100, color: '#2a6fb0' },
  temp: { label: 'Suhu udara (°C)', color: '#b97a0b' },
  hum: { label: 'Kelembapan udara (%)', min: 0, max: 100, color: '#2d7a4d' },
  light: { label: 'Cahaya (lux)', min: 0, color: '#8a6d00' },
};
function drawChart() {
  const m = METRIC[S.metric];
  const pts = S.readings.filter((r) => r[S.metric] != null);
  const box = $('chart');
  if (pts.length < 2) { box.innerHTML = '<p class="sub">Belum cukup data untuk grafik.</p>'; return; }

  const W = Math.max(300, Math.round(box.clientWidth || 800)), H = W < 520 ? 240 : 280, R = 12, T = 14, B = 30;
  let L = 40;
  const t0 = pts[0].ts, t1 = pts[pts.length - 1].ts;
  let lo = m.min ?? Math.min(...pts.map((p) => p[S.metric]));
  let hi = m.max ?? Math.max(...pts.map((p) => p[S.metric]));
  if (m.min == null) { const pad = (hi - lo || 1) * 0.15; lo -= pad; hi += pad; }
  if (hi === lo) hi = lo + 1;
  const X = (t) => L + ((t - t0) / (t1 - t0 || 1)) * (W - L - R);
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);

  // putus garis jika ada jeda data > 3x interval rata-rata (alat offline)
  const gap = ((t1 - t0) / pts.length) * 3;
  const fs = W < 520 ? 11 : 12;
  let d = '';
  pts.forEach((p, i) => { d += `${i === 0 || p.ts - pts[i - 1].ts > gap ? 'M' : 'L'}${X(p.ts).toFixed(1)},${Y(p[S.metric]).toFixed(1)}`; });

  const yt = [0, 1, 2, 3, 4].map((i) => lo + ((hi - lo) * i) / 4);
  L = Math.max(40, Math.max(...yt.map((v) => num(v, 0).length)) * 7 + 16);
  const xt = (W < 520 ? [0, 1, 2] : [0, 1, 2, 3, 4]).map((i) => t0 + ((t1 - t0) * i) / (W < 520 ? 2 : 4));
  let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${m.label}">`;
  yt.forEach((v) => { svg += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#cdd6c9"/><text x="${L - 8}" y="${Y(v) + 4}" text-anchor="end" font-size="${fs}" fill="#5b6b60">${num(v, 0)}</text>`; });
  xt.forEach((t, i) => { svg += `<text x="${X(t)}" y="${H - 8}" text-anchor="${i === 0 ? 'start' : i === xt.length - 1 ? 'end' : 'middle'}" font-size="${fs}" fill="#5b6b60">${clock(t)}</text>`; });
  if (S.metric === 'soil' && S.settings) {
    [['kritis', S.settings.soil_critical, '#b23a2b'], ['siram', S.settings.soil_low, '#b97a0b']].forEach(([n, v, c]) => {
      svg += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="${c}" stroke-dasharray="6 5"/><text x="${W - R - 4}" y="${Y(v) - 5}" text-anchor="end" font-size="${fs}" fill="${c}">${n} ${v}%</text>`;
    });
  }
  // penanda penyiraman
  (S.watering || []).filter((e) => e.ts >= t0 && e.ts <= t1).forEach((e) => {
    svg += `<line x1="${X(e.ts)}" x2="${X(e.ts)}" y1="${T}" y2="${H - B}" stroke="#2a6fb0" stroke-opacity=".35" stroke-width="3"/>`;
  });
  svg += `<path d="${d}" fill="none" stroke="${m.color}" stroke-width="2.5" stroke-linejoin="round"/>`;
  svg += `<g id="cur" hidden><line id="curL" y1="${T}" y2="${H - B}" stroke="#15251b"/><circle id="curC" r="5" fill="${m.color}" stroke="#fff" stroke-width="2"/><text id="curT" font-size="13" font-weight="600" fill="#15251b"></text></g></svg>`;
  box.innerHTML = svg;

  const el = box.querySelector('svg');
  el.addEventListener('pointermove', (ev) => {
    const r = el.getBoundingClientRect();
    const x = ((ev.clientX - r.left) / r.width) * W;
    let best = pts[0];
    for (const p of pts) if (Math.abs(X(p.ts) - x) < Math.abs(X(best.ts) - x)) best = p;
    const cur = el.querySelector('#cur'); cur.removeAttribute('hidden');
    el.querySelector('#curL').setAttribute('x1', X(best.ts)); el.querySelector('#curL').setAttribute('x2', X(best.ts));
    el.querySelector('#curC').setAttribute('cx', X(best.ts)); el.querySelector('#curC').setAttribute('cy', Y(best[S.metric]));
    const tx = el.querySelector('#curT');
    tx.textContent = `${num(best[S.metric])} · ${clock(best.ts)}`;
    const right = X(best.ts) > W * 0.7;
    tx.setAttribute('x', X(best.ts) + (right ? -10 : 10)); tx.setAttribute('text-anchor', right ? 'end' : 'start');
    tx.setAttribute('y', Math.max(T + 14, Y(best[S.metric]) - 10));
  });
  el.addEventListener('pointerleave', () => el.querySelector('#cur').setAttribute('hidden', ''));
}

/* ---------- ambil data ---------- */
async function refresh() {
  try {
    const [latest, readings, watering, alerts] = await Promise.all([
      api(`${API}/latest`), api(`${API}/readings?minutes=${S.range}`),
      api(`${API}/watering?limit=8`), api(`${API}/alerts?limit=8`),
    ]);
    S.latest = latest; S.readings = readings; S.watering = watering;
    renderLatest(); renderHistory(watering); renderAlerts(alerts); drawChart();
  } catch (e) {
    if (e.message === 'unauthorized') return;
    $('conn').className = 'conn off'; $('connText').textContent = 'Server tidak terjangkau';
  }
}
async function loadSettings() {
  try {
    const [settings, profiles] = await Promise.all([api(`${API}/settings`), api('/api/profiles')]);
    S.settings = settings; S.profiles = profiles; renderSettings(); setGauge(S.latest ? S.latest.soil : null);
  } catch (_) { /* dicoba lagi di polling berikutnya */ }
}

/* ---------- aksi ---------- */
async function sendCmd(body, okMsg) {
  try { await post(`${API}/cmd`, body); toast(okMsg); setTimeout(refresh, 1500); return true; }
  catch (e) { if (e.message !== 'unauthorized') toast(e.message || 'Perintah gagal dikirim', true); return false; }
}
$('btnWater').addEventListener('click', () => {
  const d = Math.round(Number($('dur').value));
  if (!(d >= 1 && d <= MAX_WATER_S)) { toast(`Lama siram harus 1 sampai ${MAX_WATER_S} detik`, true); return; }
  sendCmd({ cmd: 'water', duration: d, source: 'dashboard' }, `Perintah siram ${d} detik dikirim`);
});
document.querySelectorAll('[data-mode]').forEach((b) => b.addEventListener('click', () => {
  const m = b.dataset.mode;
  if (S.latest && S.latest.mode === m) return;
  sendCmd({ cmd: 'mode', value: m, source: 'dashboard' }, `Mode diubah ke ${m === 'auto' ? 'otomatis' : 'manual'}`);
}));
$('setForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const low = Number($('sLow').value), crit = Number($('sCrit').value), target = Number($('sTarget').value);
  const err = $('setErr');
  if (!(crit < low && low < target)) { err.textContent = 'Urutan harus: batas kritis < mulai siram < berhenti siram.'; err.hidden = false; return; }
  err.hidden = true;
  const ok = await sendCmd({ cmd: 'set', soil_low: low, soil_critical: crit, soil_target: target, source: 'dashboard' }, 'Pengaturan disimpan');
  if (ok) {
    const prof = $('sProfile').value;
    if (prof && prof !== S.settings.profile) { try { await post(`${API}/profile`, { name: prof }); } catch (_) {} }
    setTimeout(loadSettings, 1500);
  }
});
$('metricSeg').addEventListener('click', (e) => {
  const b = e.target.closest('[data-metric]'); if (!b) return;
  S.metric = b.dataset.metric;
  $('metricSeg').querySelectorAll('.seg-btn').forEach((x) => x.classList.toggle('on', x === b));
  drawChart();
});
$('rangeSeg').addEventListener('click', async (e) => {
  const b = e.target.closest('[data-range]'); if (!b) return;
  S.range = Number(b.dataset.range);
  $('rangeSeg').querySelectorAll('.seg-btn').forEach((x) => x.classList.toggle('on', x === b));
  try { S.readings = await api(`${API}/readings?minutes=${S.range}`); drawChart(); } catch (_) {}
});

/* ---------- mulai ---------- */
function start() {
  clearInterval(S.timer);
  loadSettings().then(refresh);
  S.timer = setInterval(() => { refresh(); if (!S.settings) loadSettings(); }, POLL_MS);
}
buildGauge();
if (getKey()) start(); else showLogin();
