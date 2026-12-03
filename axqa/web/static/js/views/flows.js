// 업무 흐름 — 브라우저에서 흐름도(레인·단계·판단·연계·화면)를 그리면 경로를 찾아 통합테스트 체크리스트를 자동 작성
import { api } from '../lib/api.js';
import { badge, confirmDialog, fmtDate, formModal, fresh, html, modal, mount, on, raw, showError, table, toast } from '../lib/ui.js';
import { designCatalog, progress, riskBadge } from './design.js';

const LANE_H = 150;
const HEAD_W = 110;
const SIZE = { START: [110, 40], END: [110, 40], TASK: [150, 56], SCREEN: [150, 56], SYSTEM: [150, 56], DECISION: [130, 76] };
const COLORS = {
  START: ['#e7f5ec', '#2f8f57'], END: ['#fdecec', '#b42318'], TASK: ['#ffffff', '#3d5a80'], SCREEN: ['#eef4ff', '#2b59c3'],
  SYSTEM: ['#fff6e5', '#b7791f'], DECISION: ['#fffbea', '#8a6d00'],
};
const SVGNS = 'http://www.w3.org/2000/svg';

function flowFields(f = {}) {
  return [
    { name: 'flow_code', label: '흐름 ID', value: f.flow_code, placeholder: '비우면 BF-001 형식 자동' },
    { name: 'name', label: '업무흐름명', value: f.name, required: true, placeholder: '예: 출장 신청·승인' },
    { name: 'importance', label: '업무 중요도(1~5)', type: 'number', value: f.importance ?? 3 },
    { name: 'change_frequency', label: '변경 빈도(1~5)', type: 'number', value: f.change_frequency ?? 3 },
    { name: 'description', label: '설명', type: 'textarea', value: f.description },
  ];
}

export async function renderFlows(view, parts, ctx) {
  if (parts[0]) return renderEditor(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const rows = await api.get(`/projects/${pid}/business-flows`);
  const box = fresh(view);
  const can = ctx.can('test.manage');
  mount(box, html`<div class="page-head"><div><h1>업무 흐름</h1>
      <p>담당자(레인)별로 업무 단계·판단·시스템 연계·화면을 그리면 시작→종료의 모든 경로(정상·대체·예외)와 분기 조건, 연계 실패, 업무 이관 지점을 찾아
      <strong>통합테스트 체크리스트(시나리오)</strong>를 자동 작성합니다.</p></div>
      <div class="actions">${can ? html`<button class="btn primary" id="new">+ 새 업무 흐름</button>` : ''}
        <a class="btn" href="/api/v1/projects/${pid}/business-flows/export" download>업무흐름 정의서 엑셀</a>
        <a class="btn" href="/api/v1/projects/${pid}/checklists/export?kind=INTEGRATION" download>통합 체크리스트 전체 엑셀</a></div></div>
    <div class="card">${table([
      { label: '흐름 ID', render: (r) => html`<a href="#/flows/${r.id}">${r.flow_code}</a>` },
      { label: '업무흐름명', render: (r) => html`<a href="#/flows/${r.id}">${r.name}</a>` },
      { label: '단계/연결', render: (r) => `${r.node_count} / ${r.edge_count}` },
      { label: '검증', render: (r) => (r.errors ? badge('FAIL', `오류 ${r.errors}`) : r.warnings ? badge('WARN', `경고 ${r.warnings}`) : badge('PASS', '정상')) },
      { label: '위험도', render: (r) => riskBadge(r.risk_score) },
      { label: '모델', render: (r) => `v${r.version}` },
      { label: '통합 체크리스트', render: (r) => html`${r.checklist ? html`<a href="#/checklists/${r.checklist.id}">${progress(r.checklist)}</a>` : progress(null)}${r.checklist && r.checklist.source_version !== r.version ? html` ${badge('WARN', '흐름 변경됨')}` : ''}` },
      { label: '수정', render: (r) => fmtDate(r.updated_at) },
    ], rows, { empty: '업무 흐름이 없습니다. [+ 새 업무 흐름]으로 그려 보세요.' })}</div>`);
  box.querySelector('#new')?.addEventListener('click', async () => {
    const r = await formModal({ title: '새 업무 흐름', fields: flowFields(), onSubmit: (v) => api.post(`/projects/${pid}/business-flows`, v) });
    if (r) ctx.go(`flows/${r.id}`);
  });
}

function uid(p) { return `${p}${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`; }
function el(name, attrs = {}, text) {
  const e = document.createElementNS(SVGNS, name);
  Object.entries(attrs).forEach(([k, v]) => { if (v !== undefined && v !== null) e.setAttribute(k, v); });
  if (text !== undefined) e.textContent = text;
  return e;
}

async function renderEditor(view, fid, ctx) {
  const pid = ctx.project.id;
  const [f, cat, screens] = await Promise.all([api.get(`/business-flows/${fid}`), designCatalog(), api.get(`/projects/${pid}/ui-screens`)]);
  const can = ctx.can('test.manage');
  const d = JSON.parse(JSON.stringify(f.diagram));
  if (!d.lanes.length) d.lanes.push({ id: 'L1', name: '담당자' });
  let selected = null; // {kind:'node'|'edge', id}
  let connectFrom = null;
  let connectMode = false;
  let dirty = false;
  let issues = f.issues;
  const box = fresh(view);
  const latest = f.checklists[0];
  mount(box, html`<div class="page-head"><div><h1>${f.flow_code} ${f.name}</h1><p>모델 v${f.version} · ${riskBadge(f.risk_score)} ${f.description ? html`· ${f.description}` : ''}</p></div>
      <div class="actions"><a class="btn" href="#/flows">목록</a>${can ? html`<button class="btn" id="info">흐름 정보</button>` : ''}
        ${latest ? html`<a class="btn" href="#/checklists/${latest.id}">체크리스트 v${latest.version}${latest.source_version !== f.version ? ' (이전 흐름)' : ''}</a>` : ''}
        ${can ? html`<button class="btn danger" id="del">삭제</button>` : ''}</div></div>
    <div class="flow-toolbar card">
      ${can ? html`<span class="tb-group" aria-label="단계 추가">${['START', 'TASK', 'DECISION', 'SYSTEM', 'SCREEN', 'END'].map((t) => html`<button class="btn sm tb-add" data-add="${t}">+ ${cat.node_types[t]}</button>`)}</span>
        <span class="tb-group"><button class="btn sm" id="connect" aria-pressed="false">↗ 연결하기</button><button class="btn sm" id="lanes">레인(담당자)</button><button class="btn sm danger" id="remove" disabled>선택 삭제</button></span>` : ''}
      <span class="tb-group"><button class="btn sm" id="validate">검증·경로 보기</button><button class="btn sm" id="png">그림(PNG) 저장</button>
        ${can ? html`<button class="btn sm primary" id="save" disabled>저장</button><button class="btn sm primary" id="gen">통합테스트 체크리스트 생성</button>` : ''}</span>
      <span class="tb-status" id="status" role="status"></span>
    </div>
    <div class="flow-layout">
      <div class="card flow-canvas-wrap"><div class="flow-scroll" id="scroll"></div></div>
      <div class="card flow-side"><h3>속성</h3><div id="props"><p class="muted small">단계나 연결선을 선택하세요.</p></div><h3>검증</h3><div id="issues"></div></div>
    </div>`);
  const status = box.querySelector('#status');
  const saveBtn = box.querySelector('#save');
  const svg = el('svg', { class: 'flow-svg', role: 'img', 'aria-label': `${f.name} 업무 흐름도` });
  box.querySelector('#scroll').appendChild(svg);

  const markDirty = () => { dirty = true; if (saveBtn) saveBtn.disabled = false; };
  const setStatus = (t) => { status.textContent = t || ''; };
  const nodeById = (id) => d.nodes.find((n) => n.id === id);
  const laneIndex = (id) => Math.max(0, d.lanes.findIndex((l) => l.id === id));
  const laneOfY = (cy) => d.lanes[Math.min(d.lanes.length - 1, Math.max(0, Math.floor(cy / LANE_H)))]?.id;
  const errorNodes = () => new Set(issues.filter((i) => i.node && i.level === 'ERROR').map((i) => i.node));

  function size(n) { return SIZE[n.type] || SIZE.TASK; }
  function center(n) { const [w, h] = size(n); return [n.x + w / 2, n.y + h / 2]; }
  function anchor(n, toward) {
    const [cx, cy] = center(n);
    const [w, h] = size(n);
    const dx = toward[0] - cx;
    const dy = toward[1] - cy;
    if (Math.abs(dx) * h > Math.abs(dy) * w) return [cx + Math.sign(dx) * w / 2, cy, dx > 0 ? 'r' : 'l'];
    return [cx, cy + Math.sign(dy || 1) * h / 2, dy > 0 ? 'b' : 't'];
  }

  function wrapText(g, text, x, y, maxChars) {
    const words = String(text || '');
    const lines = [];
    for (let i = 0; i < words.length && lines.length < 3; i += maxChars) lines.push(words.slice(i, i + maxChars));
    const t = el('text', { x, y: y - (lines.length - 1) * 7, 'text-anchor': 'middle', 'dominant-baseline': 'middle', 'font-size': 12, fill: '#1d2939', 'font-family': 'sans-serif' });
    lines.forEach((ln, i) => t.appendChild(el('tspan', { x, dy: i ? 14 : 0 }, ln)));
    g.appendChild(t);
  }

  function draw(opts = {}) {
    const width = Math.max(1100, ...d.nodes.map((n) => n.x + size(n)[0] + 160));
    const height = Math.max(d.lanes.length * LANE_H, ...d.nodes.map((n) => n.y + size(n)[1] + 40));
    svg.setAttribute('width', width);
    svg.setAttribute('height', height);
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.replaceChildren();
    const defs = el('defs');
    [['arrow', '#475467'], ['arrow-exc', '#b42318'], ['arrow-sel', '#2b59c3']].forEach(([id, color]) => {
      const m = el('marker', { id, viewBox: '0 0 10 10', refX: 9, refY: 5, markerWidth: 8, markerHeight: 8, orient: 'auto-start-reverse' });
      m.appendChild(el('path', { d: 'M0,0 L10,5 L0,10 z', fill: color }));
      defs.appendChild(m);
    });
    svg.appendChild(el('rect', { x: 0, y: 0, width, height, fill: '#ffffff' }));
    svg.appendChild(defs);
    d.lanes.forEach((ln, i) => {
      const y = i * LANE_H;
      svg.appendChild(el('rect', { x: 0, y, width, height: LANE_H, fill: i % 2 ? '#f8fafc' : '#ffffff', stroke: '#d0d5dd', 'stroke-width': 1 }));
      svg.appendChild(el('rect', { x: 0, y, width: HEAD_W, height: LANE_H, fill: '#eef2f6', stroke: '#d0d5dd' }));
      const g = el('g');
      wrapText(g, ln.name, HEAD_W / 2, y + LANE_H / 2, 7);
      svg.appendChild(g);
    });
    // 연결선
    d.edges.forEach((e) => {
      const a = nodeById(e.from);
      const b = nodeById(e.to);
      if (!a || !b) return;
      const [x1, y1, s1] = anchor(a, center(b));
      const [x2, y2, s2] = anchor(b, center(a));
      const off = (s, k) => ({ r: [k, 0], l: [-k, 0], b: [0, k], t: [0, -k] }[s]);
      const k = Math.max(40, Math.min(120, Math.hypot(x2 - x1, y2 - y1) / 3));
      const [c1x, c1y] = off(s1, k);
      const [c2x, c2y] = off(s2, k);
      const isSel = selected?.kind === 'edge' && selected.id === e.id;
      const color = isSel ? '#2b59c3' : e.exception ? '#b42318' : '#475467';
      const path = `M${x1},${y1} C${x1 + c1x},${y1 + c1y} ${x2 + c2x},${y2 + c2y} ${x2},${y2}`;
      const g = el('g', { class: 'edge', 'data-edge': e.id, tabindex: 0, role: 'button', 'aria-label': `연결 ${a.label} → ${b.label} ${e.label || ''}` });
      g.appendChild(el('path', { d: path, fill: 'none', stroke: 'transparent', 'stroke-width': 14 }));
      g.appendChild(el('path', { d: path, fill: 'none', stroke: color, 'stroke-width': isSel ? 2.5 : 1.6, 'stroke-dasharray': e.exception ? '6 4' : null,
        'marker-end': `url(#${isSel ? 'arrow-sel' : e.exception ? 'arrow-exc' : 'arrow'})` }));
      if (e.label) {
        const mx = (x1 + x2) / 2 + (c1x + c2x) / 8;
        const my = (y1 + y2) / 2 + (c1y + c2y) / 8;
        const w = Math.min(120, 14 + e.label.length * 12);
        g.appendChild(el('rect', { x: mx - w / 2, y: my - 10, width: w, height: 20, rx: 4, fill: '#ffffff', stroke: color, 'stroke-width': 1 }));
        g.appendChild(el('text', { x: mx, y: my + 1, 'text-anchor': 'middle', 'dominant-baseline': 'middle', 'font-size': 11, fill: color, 'font-family': 'sans-serif' }, e.label));
      }
      svg.appendChild(g);
    });
    // 단계
    const errs = errorNodes();
    d.nodes.forEach((n) => {
      const [w, h] = size(n);
      const [fill, stroke] = COLORS[n.type] || COLORS.TASK;
      const isSel = selected?.kind === 'node' && selected.id === n.id;
      const isFrom = connectFrom === n.id;
      const g = el('g', { class: 'node', 'data-node': n.id, transform: `translate(${n.x},${n.y})`, tabindex: 0, role: 'button',
        'aria-label': `${cat.node_types[n.type]} ${n.label}` });
      const sw = isSel || isFrom ? 3 : 1.5;
      const st = errs.has(n.id) ? '#d92d20' : isSel || isFrom ? '#2b59c3' : stroke;
      if (n.type === 'DECISION') g.appendChild(el('polygon', { points: `${w / 2},0 ${w},${h / 2} ${w / 2},${h} 0,${h / 2}`, fill, stroke: st, 'stroke-width': sw }));
      else if (n.type === 'START' || n.type === 'END') {
        g.appendChild(el('rect', { width: w, height: h, rx: h / 2, fill, stroke: st, 'stroke-width': sw }));
        if (n.type === 'END') g.appendChild(el('rect', { x: 3, y: 3, width: w - 6, height: h - 6, rx: (h - 6) / 2, fill: 'none', stroke: st, 'stroke-width': 1 }));
      } else {
        g.appendChild(el('rect', { width: w, height: h, rx: n.type === 'SYSTEM' ? 2 : 8, fill, stroke: st, 'stroke-width': sw }));
        if (n.type === 'SYSTEM') g.appendChild(el('line', { x1: 0, y1: 10, x2: w, y2: 10, stroke: st, 'stroke-width': 1 }));
        if (n.type === 'SCREEN' || n.type === 'SYSTEM') {
          g.appendChild(el('text', { x: 6, y: h - 6, 'font-size': 9, fill: stroke, 'font-family': 'sans-serif' }, n.type === 'SCREEN' ? (screens.find((s) => s.id === n.screen_id)?.screen_code || '화면') : '연계'));
        }
      }
      wrapText(g, n.label, w / 2, h / 2, n.type === 'DECISION' ? 8 : 11);
      svg.appendChild(g);
    });
    if (opts.props !== false) drawProps();
    drawIssues();
  }

  function drawIssues() {
    const host = box.querySelector('#issues');
    mount(host, issues.length ? html`<ul class="issue-list">${issues.map((i) => html`<li class="${i.level === 'ERROR' ? 'bad' : 'warn'}">${i.level === 'ERROR' ? '오류' : '경고'}: ${i.message}</li>`)}</ul>`
      : html`<p class="small">${badge('PASS', '정상')} 저장된 흐름 기준</p>`);
  }

  function drawProps() {
    const host = box.querySelector('#props');
    const dis = can ? '' : 'disabled';
    if (selected?.kind === 'node') {
      const n = nodeById(selected.id);
      if (!n) { selected = null; return drawProps(); }
      mount(host, html`<div class="form one">
        <div class="field"><label for="p-label">단계명</label><input id="p-label" data-p="label" value="${n.label}" ${dis}></div>
        <div class="field"><label for="p-type">유형</label><select id="p-type" data-p="type" ${dis}>${Object.entries(cat.node_types).map(([k, l]) => html`<option value="${k}" ${k === n.type ? 'selected' : ''}>${l}</option>`)}</select></div>
        <div class="field"><label for="p-lane">담당(레인)</label><select id="p-lane" data-p="lane" ${dis}>${d.lanes.map((l) => html`<option value="${l.id}" ${l.id === n.lane ? 'selected' : ''}>${l.name}</option>`)}</select></div>
        ${n.type === 'SCREEN' ? html`<div class="field"><label for="p-screen">연결 화면</label><select id="p-screen" data-p="screen_id" ${dis}><option value="">(없음)</option>${screens.map((s) => html`<option value="${s.id}" ${s.id === n.screen_id ? 'selected' : ''}>${s.screen_code} ${s.name}</option>`)}</select><small>화면 설계와 연결하면 체크리스트에 화면 ID 가 표시됩니다.</small></div>` : ''}
        <div class="field"><label for="p-desc">설명</label><textarea id="p-desc" data-p="description" rows="3" ${dis}>${n.description || ''}</textarea></div></div>`);
    } else if (selected?.kind === 'edge') {
      const e = d.edges.find((x) => x.id === selected.id);
      if (!e) { selected = null; return drawProps(); }
      const fromDecision = nodeById(e.from)?.type === 'DECISION';
      mount(host, html`<div class="form one"><p class="small">${nodeById(e.from)?.label} → ${nodeById(e.to)?.label}</p>
        <div class="field"><label for="p-elabel">조건${fromDecision ? raw(' <span class="req">*</span>') : ''}</label><input id="p-elabel" data-e="label" value="${e.label || ''}" placeholder="예: 승인 / 반려 / 예 / 아니오" ${dis}></div>
        <div class="field"><label class="check"><input type="checkbox" data-e="exception" ${e.exception ? 'checked' : ''} ${dis}> 예외 흐름(오류·취소 등)</label></div></div>`);
    } else {
      mount(host, html`<p class="muted small">단계나 연결선을 클릭해 선택하세요.<br>단계는 끌어서 옮기고, 다른 레인으로 옮기면 담당이 바뀝니다.<br>[↗ 연결하기] → 출발 단계 → 도착 단계 순서로 클릭하면 연결됩니다.</p>`);
    }
    const rm = box.querySelector('#remove');
    if (rm) rm.disabled = !selected;
  }

  box.querySelector('#props').addEventListener('input', (ev) => {
    const t = ev.target;
    if (t.dataset.p && selected?.kind === 'node') {
      const n = nodeById(selected.id);
      if (t.dataset.p === 'screen_id') n.screen_id = t.value ? Number(t.value) : null;
      else n[t.dataset.p] = t.value;
      if (t.dataset.p === 'lane') { const i = laneIndex(t.value); n.y = i * LANE_H + (LANE_H - size(n)[1]) / 2; }
      markDirty();
      if (t.tagName === 'SELECT') draw(); else drawWithoutProps();
    } else if (t.dataset.e && selected?.kind === 'edge') {
      const e = d.edges.find((x) => x.id === selected.id);
      if (t.dataset.e === 'exception') e.exception = t.checked; else e.label = t.value;
      markDirty();
      drawWithoutProps();
    }
  });
  box.querySelector('#props').addEventListener('change', (ev) => { if (ev.target.type === 'checkbox' || ev.target.tagName === 'SELECT') ev.target.dispatchEvent(new Event('input', { bubbles: true })); });
  function drawWithoutProps() { draw({ props: false }); }

  // ---- 끌기·선택·연결 ----
  const toSvg = (ev) => { const p = svg.createSVGPoint(); p.x = ev.clientX; p.y = ev.clientY; return p.matrixTransform(svg.getScreenCTM().inverse()); };
  let drag = null;
  svg.addEventListener('pointerdown', (ev) => {
    const g = ev.target.closest('[data-node]');
    const eg = ev.target.closest('[data-edge]');
    if (g || eg) ev.preventDefault(); // 클릭 시 포커스 이동으로 캔버스가 스크롤되지 않게
    if (g) {
      const n = nodeById(g.dataset.node);
      if (connectMode) {
        if (!connectFrom) { connectFrom = n.id; setStatus(`출발: ${n.label} → 도착 단계를 클릭하세요(Esc 취소).`); draw(); return; }
        if (connectFrom === n.id) return;
        if (d.edges.some((x) => x.from === connectFrom && x.to === n.id)) { toast('이미 연결되어 있습니다.', 'bad'); return; }
        const e = { id: uid('e'), from: connectFrom, to: n.id, label: '', exception: false };
        d.edges.push(e);
        connectFrom = null;
        selected = { kind: 'edge', id: e.id };
        setStatus(nodeById(e.from).type === 'DECISION' ? '판단에서 나가는 연결입니다. 오른쪽 속성에서 조건(예: 승인)을 입력하세요.' : '연결했습니다. 다음 출발 단계를 클릭하거나 [↗ 연결하기]를 눌러 끝내세요.');
        markDirty();
        draw();
        return;
      }
      selected = { kind: 'node', id: n.id };
      if (can) {
        const p = toSvg(ev);
        drag = { n, dx: p.x - n.x, dy: p.y - n.y, moved: false };
        svg.setPointerCapture(ev.pointerId);
      }
      draw();
    } else if (eg) {
      selected = { kind: 'edge', id: eg.dataset.edge };
      draw();
    } else {
      selected = null;
      draw();
    }
  });
  svg.addEventListener('pointermove', (ev) => {
    if (!drag) return;
    const p = toSvg(ev);
    drag.n.x = Math.max(HEAD_W + 10, Math.round((p.x - drag.dx) / 10) * 10);
    drag.n.y = Math.max(0, Math.round((p.y - drag.dy) / 10) * 10);
    drag.moved = true;
    drawWithoutProps();
  });
  svg.addEventListener('pointerup', () => {
    if (drag?.moved) {
      const lane = laneOfY(center(drag.n)[1]);
      if (lane && lane !== drag.n.lane) drag.n.lane = lane;
      markDirty();
      draw();
    }
    drag = null;
  });
  svg.addEventListener('keydown', (ev) => {
    const g = ev.target.closest('[data-node],[data-edge]');
    if (g && (ev.key === 'Enter' || ev.key === ' ')) {
      selected = g.dataset.node ? { kind: 'node', id: g.dataset.node } : { kind: 'edge', id: g.dataset.edge };
      draw();
    }
  });
  const removeSelected = () => {
    if (!selected || !can) return;
    if (selected.kind === 'node') { d.nodes = d.nodes.filter((n) => n.id !== selected.id); d.edges = d.edges.filter((e) => e.from !== selected.id && e.to !== selected.id); }
    else d.edges = d.edges.filter((e) => e.id !== selected.id);
    selected = null;
    markDirty();
    draw();
  };
  box.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') { connectFrom = null; connectMode = false; box.querySelector('#connect')?.setAttribute('aria-pressed', 'false'); setStatus(''); draw(); }
    if (ev.key === 'Delete' && selected && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) removeSelected();
  });
  box.querySelector('#remove')?.addEventListener('click', removeSelected);
  on(box, '[data-add]', 'click', (_e, b) => {
    const t = b.dataset.add;
    const sel = selected?.kind === 'node' ? nodeById(selected.id) : null;
    const laneId = sel?.lane || d.lanes[0].id;
    const li = laneIndex(laneId);
    // 선택한 단계 오른쪽(없으면 레인의 종료 단계를 제외한 마지막 단계 오른쪽)에 놓는다
    const base = sel ? [sel] : d.nodes.filter((n) => n.lane === laneId && n.type !== 'END');
    const x = Math.max(HEAD_W + 30, ...base.map((n) => n.x + size(n)[0] + 50));
    const n = { id: uid('n'), type: t, label: { START: '시작', END: '종료', TASK: '업무', DECISION: '판단', SYSTEM: '시스템 연계', SCREEN: '화면' }[t], lane: laneId, x, y: li * LANE_H + (LANE_H - (SIZE[t] || SIZE.TASK)[1]) / 2, screen_id: null, description: '' };
    d.nodes.push(n);
    selected = { kind: 'node', id: n.id };
    markDirty();
    draw();
    box.querySelector('#p-label')?.select();
  });
  box.querySelector('#connect')?.addEventListener('click', (ev) => {
    connectMode = !connectMode;
    connectFrom = null;
    ev.target.setAttribute('aria-pressed', String(connectMode));
    ev.target.classList.toggle('primary', connectMode);
    setStatus(connectMode ? '연결 모드: 출발 단계를 클릭하세요.' : '');
    draw();
  });
  box.querySelector('#lanes')?.addEventListener('click', async () => {
    const r = await formModal({
      title: '레인(담당자) 편집',
      intro: html`<p class="sub">한 줄에 하나씩 위에서 아래 순서로 적습니다. 이름을 바꾸면 기존 단계의 담당도 따라갑니다. 지운 레인에 있던 단계는 첫 레인으로 옮겨집니다.</p>`,
      fields: [{ name: 'lanes', label: '레인 목록', type: 'textarea', rows: 6, value: d.lanes.map((l) => l.name).join('\n'), required: true }],
      onSubmit: (v) => v.lanes.split('\n').map((x) => x.trim()).filter(Boolean),
    });
    if (!r) return;
    const old = d.lanes;
    d.lanes = r.map((name, i) => ({ id: old[i]?.id || uid('L'), name }));
    const ids = new Set(d.lanes.map((l) => l.id));
    d.nodes.forEach((n) => {
      if (!ids.has(n.lane)) n.lane = d.lanes[0].id;
      const li = laneIndex(n.lane);
      if (n.y < li * LANE_H || n.y > (li + 1) * LANE_H - 20) n.y = li * LANE_H + (LANE_H - size(n)[1]) / 2;
    });
    markDirty();
    draw();
  });

  async function save() {
    const r = await api.put(`/business-flows/${fid}`, { diagram: d });
    issues = r.issues;
    dirty = false;
    if (saveBtn) saveBtn.disabled = true;
    f.version = r.version;
    box.querySelector('.page-head p').firstChild.textContent = `모델 v${r.version} · `;
    return r;
  }
  saveBtn?.addEventListener('click', async () => {
    try { const r = await save(); toast(`저장했습니다(v${r.version}). ${r.issues.some((i) => i.level === 'ERROR') ? '검증 오류를 확인하세요.' : ''}`); draw(); } catch (err) { showError(err); }
  });
  box.querySelector('#validate').addEventListener('click', async () => {
    try {
      const v = await api.post(`/business-flows/${fid}/validate`, { diagram: d });
      issues = v.issues;
      draw();
      await modal({ title: `검증 결과 — 경로 ${v.path_count}개${v.truncated ? '(상한 적용)' : ''}`, wide: true,
        body: html`${v.issues.length ? html`<ul class="issue-list">${v.issues.map((i) => html`<li class="${i.level === 'ERROR' ? 'bad' : 'warn'}">${i.message}</li>`)}</ul>` : html`<p>${badge('PASS', '오류 없음')}</p>`}
          ${v.paths.length ? html`<h4>테스트 시나리오가 될 경로</h4><ol class="small">${v.paths.map((p) => html`<li>${p}</li>`)}</ol>` : ''}`,
        actions: [{ label: '닫기', primary: true }] });
    } catch (err) { showError(err); }
  });
  box.querySelector('#gen')?.addEventListener('click', async (ev) => {
    ev.target.disabled = true;
    try {
      if (dirty) await save();
      const c = await api.post(`/business-flows/${fid}/checklists`);
      toast(`통합테스트 체크리스트 v${c.version} — ${c.stats.total}개 항목을 만들었습니다.`);
      ctx.go(`checklists/${c.id}`);
    } catch (err) {
      ev.target.disabled = false;
      if (err.code === 'FLOW_INVALID') {
        issues = err.details;
        draw();
        toast('흐름 오류를 먼저 고치세요(오른쪽 검증 목록).', 'bad');
      } else showError(err);
    }
  });
  box.querySelector('#png').addEventListener('click', () => {
    const prevSel = selected;
    selected = null;
    draw();
    const src = new XMLSerializer().serializeToString(svg);
    selected = prevSel;
    draw();
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement('canvas');
      canvas.width = svg.width.baseVal.value * 2;
      canvas.height = svg.height.baseVal.value * 2;
      const g = canvas.getContext('2d');
      g.scale(2, 2);
      g.drawImage(img, 0, 0);
      const a = document.createElement('a');
      a.href = canvas.toDataURL('image/png');
      a.download = `${f.flow_code}_${f.name}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    };
    img.onerror = () => toast('그림을 만들지 못했습니다.', 'bad');
    img.src = `data:image/svg+xml;base64,${btoa(unescape(encodeURIComponent(src)))}`;
  });
  box.querySelector('#info')?.addEventListener('click', async () => {
    const r = await formModal({ title: '흐름 정보', fields: flowFields(f).filter((x) => x.name !== 'flow_code'), onSubmit: (v) => api.put(`/business-flows/${fid}`, v) });
    if (r) { if (dirty) toast('그림 변경은 아직 저장되지 않았습니다.', 'bad'); else renderEditor(view, fid, ctx); }
  });
  box.querySelector('#del')?.addEventListener('click', async () => {
    if (!await confirmDialog('업무 흐름 삭제', `${f.flow_code} ${f.name} 을(를) 삭제합니다. 만들어진 체크리스트는 남습니다.`, true)) return;
    await api.del(`/business-flows/${fid}`);
    ctx.go('flows');
  });
  draw();
}
