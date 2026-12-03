// 의존성 없는 SVG 차트(폐쇄망에서 CDN 없이 동작). 색은 CSS 변수 클래스(series-0..5)로 지정한다.
import { esc } from './ui.js';

const W = 640;

function scale(v, min, max, a, b) { return max === min ? (a + b) / 2 : a + ((v - min) / (max - min)) * (b - a); }

// series: [{name, points: [{x: label, y: number|null}]}]
export function lineChart(series, { height = 200, yMin, yMax, unit = '' } = {}) {
  const all = series.flatMap((s) => s.points.map((p) => p.y)).filter((v) => v !== null && v !== undefined);
  if (!all.length) return '<div class="empty">추이 데이터가 없습니다.</div>';
  const labels = series[0].points.map((p) => p.x);
  const lo = yMin ?? Math.min(0, ...all);
  const hi = yMax ?? (Math.max(...all) * 1.1 || 1);
  const L = 44; const R = W - 12; const T = 12; const B = height - 26;
  const ticks = [lo, (lo + hi) / 2, hi];
  let out = `<svg viewBox="0 0 ${W} ${height}" class="chart" role="img" aria-label="추이 차트">`;
  ticks.forEach((t) => {
    const y = scale(t, lo, hi, B, T);
    out += `<line x1="${L}" x2="${R}" y1="${y}" y2="${y}" class="grid-line"/><text x="${L - 6}" y="${y + 4}" class="axis" text-anchor="end">${esc(Math.round(t))}${esc(unit)}</text>`;
  });
  const n = labels.length;
  const xAt = (i) => (n === 1 ? (L + R) / 2 : scale(i, 0, n - 1, L, R));
  const step = Math.max(1, Math.ceil(n / 6));
  labels.forEach((lab, i) => { if (i % step === 0 || i === n - 1) out += `<text x="${xAt(i)}" y="${height - 8}" class="axis" text-anchor="middle">${esc(lab)}</text>`; });
  series.forEach((s, si) => {
    let d = '';
    s.points.forEach((p, i) => {
      if (p.y === null || p.y === undefined) return;
      d += `${d ? 'L' : 'M'}${xAt(i).toFixed(1)},${scale(p.y, lo, hi, B, T).toFixed(1)}`;
    });
    out += `<path d="${d}" class="series-line series-${si % 6}"/>`;
    s.points.forEach((p, i) => {
      if (p.y === null || p.y === undefined) return;
      out += `<circle cx="${xAt(i)}" cy="${scale(p.y, lo, hi, B, T)}" r="3" class="series-dot series-${si % 6}"><title>${esc(s.name)} ${esc(p.x)}: ${esc(p.y)}${esc(unit)}</title></circle>`;
    });
  });
  out += '</svg>';
  if (series.length > 1) out += `<div class="legend">${series.map((s, i) => `<span><i class="series-bg-${i % 6}"></i>${esc(s.name)}</span>`).join('')}</div>`;
  return out;
}

// items: [{label, value, tone?}] 가로 막대
export function barList(items, { max = 100, unit = '' } = {}) {
  if (!items.length) return '<div class="empty">데이터가 없습니다.</div>';
  const rowH = 26; const h = items.length * rowH + 4; const LBL = 170; const R = W - 60;
  let out = `<svg viewBox="0 0 ${W} ${h}" class="chart" role="img" aria-label="막대 차트">`;
  items.forEach((it, i) => {
    const y = i * rowH + 4;
    out += `<text x="0" y="${y + 15}" class="axis-label">${esc(it.label)}</text>`;
    out += `<rect x="${LBL}" y="${y + 4}" width="${R - LBL}" height="14" rx="3" class="bar-track"/>`;
    if (it.value === null || it.value === undefined) {
      out += `<text x="${LBL + 6}" y="${y + 15}" class="axis">N/A (미측정)</text>`;
    } else {
      const w = Math.max(2, ((R - LBL) * Math.min(it.value, max)) / max);
      out += `<rect x="${LBL}" y="${y + 4}" width="${w}" height="14" rx="3" class="bar ${it.tone || 'tone-info'}"/>`;
      out += `<text x="${R + 6}" y="${y + 15}" class="axis-value">${esc(Number(it.value).toFixed(1))}${esc(unit)}</text>`;
    }
  });
  return out + '</svg>';
}

// 게이지(종합 점수)
export function gauge(value, label) {
  const v = value === null || value === undefined ? null : Math.max(0, Math.min(100, value));
  const r = 54; const c = Math.PI * r;
  const tone = v === null ? 'tone-muted' : v >= 90 ? 'tone-ok' : v >= 70 ? 'tone-warn' : 'tone-bad';
  const dash = v === null ? 0 : (c * v) / 100;
  return `<svg viewBox="0 0 140 84" class="gauge" role="img" aria-label="${esc(label)} ${v ?? 'N/A'}">
    <path d="M16,76 A54,54 0 0 1 124,76" class="gauge-track"/>
    <path d="M16,76 A54,54 0 0 1 124,76" class="gauge-value ${tone}" stroke-dasharray="${dash} ${c}"/>
    <text x="70" y="66" text-anchor="middle" class="gauge-text">${v === null ? 'N/A' : v.toFixed(1)}</text>
    <text x="70" y="82" text-anchor="middle" class="gauge-label">${esc(label)}</text></svg>`;
}

// 심각도 분포 등 누적 막대
export function stackBar(parts) {
  const total = parts.reduce((a, p) => a + (p.value || 0), 0);
  if (!total) return '<div class="empty">0건</div>';
  let x = 0;
  let out = `<svg viewBox="0 0 ${W} 28" class="chart" role="img" aria-label="분포">`;
  parts.forEach((p) => {
    if (!p.value) return;
    const w = (W * p.value) / total;
    out += `<rect x="${x}" y="2" width="${w}" height="24" class="bar ${p.tone}"><title>${esc(p.label)} ${p.value}</title></rect>`;
    if (w > 40) out += `<text x="${x + w / 2}" y="19" text-anchor="middle" class="bar-text">${esc(p.label)} ${p.value}</text>`;
    x += w;
  });
  return out + '</svg>';
}
