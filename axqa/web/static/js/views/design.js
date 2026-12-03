// 화면 설계(화면 모델) — UI 설계 지원: 항목 정의 + 와이어프레임 미리보기 → 단위테스트 체크리스트 자동 작성
import { api } from '../lib/api.js';
import { $$, badge, confirmDialog, fmtDate, formModal, fresh, html, modal, mount, on, raw, showError, table, toast } from '../lib/ui.js';

let catalogCache = null;
export async function designCatalog() {
  if (!catalogCache) catalogCache = await api.get('/design/catalog');
  return catalogCache;
}

const RISK_TONE = (n) => (n >= 15 ? 'FAIL' : n >= 9 ? 'WARN' : 'PASS');
export function riskBadge(n) { return badge(RISK_TONE(n), `위험 ${n}`); }
export function progress(c) {
  if (!c) return html`<span class="muted small">미작성</span>`;
  const done = c.total - c.NOT_RUN;
  return html`<span class="nowrap">v${c.version} · ${done}/${c.total}</span> ${c.FAIL ? badge('FAIL', `실패 ${c.FAIL}`) : ''}`;
}

function screenFields(s = {}, cat) {
  return [
    { name: 'screen_code', label: '화면 ID', value: s.screen_code, placeholder: '비우면 SCR-001 형식 자동', help: s.id ? '변경 불가' : '' },
    { name: 'name', label: '화면명', value: s.name, required: true },
    { name: 'screen_type', label: '화면 유형', type: 'select', value: s.screen_type || 'FORM', options: Object.entries(cat.screen_types).map(([value, label]) => ({ value, label })) },
    { name: 'menu_path', label: '메뉴 경로', value: s.menu_path, placeholder: '예: 인사 > 출장 > 신청' },
    { name: 'url', label: '화면 URL', value: s.url, placeholder: '/travel/request', help: 'Playwright 초안의 접속 경로' },
    { name: 'importance', label: '업무 중요도(1~5)', type: 'number', value: s.importance ?? 3 },
    { name: 'change_frequency', label: '변경 빈도(1~5)', type: 'number', value: s.change_frequency ?? 3, help: '중요도 × 변경 빈도 = 위험도(1~25). 15 이상이면 체크 항목 우선순위를 한 단계 올립니다.' },
    { name: 'description', label: '설명', type: 'textarea', value: s.description },
  ];
}

// ---------- 목록 ----------
export async function renderScreens(view, parts, ctx) {
  if (parts[0]) return renderScreen(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const [rows, cat] = await Promise.all([api.get(`/projects/${pid}/ui-screens`), designCatalog()]);
  const box = fresh(view);
  const can = ctx.can('test.manage');
  mount(box, html`<div class="page-head"><div><h1>화면 설계</h1>
      <p>화면의 입력 항목(필수·길이·형식·범위·버튼 동작)을 정의하면 경계값·동등분할·오류 추측 기법으로 <strong>단위테스트 체크리스트</strong>를 자동 작성합니다.
      저장해 둔 화면 HTML 을 스캔해 항목을 자동으로 뽑을 수도 있습니다.</p></div>
      <div class="actions">${can ? html`<button class="btn primary" id="new">+ 새 화면</button><button class="btn" id="scan">HTML 스캔으로 만들기</button><button class="btn" id="imp">화면정의서 가져오기</button>` : ''}
        <a class="btn" href="/api/v1/projects/${pid}/ui-screens/export" download>화면정의서 엑셀</a>
        <a class="btn" href="/api/v1/projects/${pid}/checklists/export?kind=UNIT" download>단위 체크리스트 전체 엑셀</a></div></div>
    <div class="card">${table([
      { label: '화면 ID', render: (r) => html`<a href="#/design/${r.id}">${r.screen_code}</a>` },
      { label: '화면명', render: (r) => html`<a href="#/design/${r.id}">${r.name}</a>` },
      { label: '유형', render: (r) => cat.screen_types[r.screen_type] || r.screen_type },
      { label: '메뉴', render: (r) => html`<span class="small">${r.menu_path || '-'}</span>` },
      { label: '항목', cls: 'num', key: 'element_count' },
      { label: '위험도', render: (r) => riskBadge(r.risk_score) },
      { label: '모델', render: (r) => `v${r.version}` },
      { label: '단위 체크리스트', render: (r) => html`${r.checklist ? html`<a href="#/checklists/${r.checklist.id}">${progress(r.checklist)}</a>` : progress(null)}${r.checklist && r.checklist.source_version !== r.version ? html` ${badge('WARN', '모델 변경됨')}` : ''}` },
      { label: '수정', render: (r) => fmtDate(r.updated_at) },
    ], rows, { empty: '등록된 화면이 없습니다. [+ 새 화면] 또는 [HTML 스캔으로 만들기]로 시작하세요.' })}</div>`);
  box.querySelector('#new')?.addEventListener('click', async () => {
    const r = await formModal({ title: '새 화면', wide: true, fields: screenFields({}, cat), onSubmit: (v) => api.post(`/projects/${pid}/ui-screens`, v) });
    if (r) ctx.go(`design/${r.id}`);
  });
  box.querySelector('#scan')?.addEventListener('click', () => scanDialog(ctx, cat));
  box.querySelector('#imp')?.addEventListener('click', async () => {
    const r = await formModal({ title: '화면정의서 엑셀 가져오기', fields: [{ name: 'file', label: '엑셀 파일(.xlsx)', type: 'file', accept: '.xlsx', required: true }],
      intro: html`<p class="sub">[화면정의서 엑셀]로 받은 양식('화면 목록'·'화면 항목 정의' 시트)을 채워 올리세요. 같은 화면 ID 는 항목을 교체합니다.</p>`,
      submitLabel: '가져오기', onSubmit: (v) => { const fd = new FormData(); fd.append('file', v.file[0]); return api.upload(`/projects/${pid}/ui-screens/import`, fd); } });
    if (r) {
      toast(`생성 ${r.created}개, 갱신 ${r.updated}개`);
      if (r.warnings.length) await modal({ title: '가져오기 경고', body: html`<ul>${r.warnings.map((w) => html`<li>${w}</li>`)}</ul>`, actions: [{ label: '확인', primary: true }] });
      renderScreens(view, parts, ctx);
    }
  });
}

async function scanDialog(ctx, cat) {
  const pid = ctx.project.id;
  const r = await formModal({
    title: 'HTML 스캔으로 화면 만들기', wide: true,
    intro: html`<p class="sub">브라우저에서 화면을 연 뒤 '페이지 소스 보기' 또는 '다른 이름으로 저장(.html)'한 내용을 붙여넣거나 파일로 올리세요.
      input·select·textarea·button·table 과 required·maxlength·min/max·pattern·accept 속성, label 을 읽어 항목을 만듭니다(Tosca XScan 대체).</p>`,
    fields: [{ name: 'html', label: 'HTML 붙여넣기', type: 'textarea', rows: 10 }, { name: 'file', label: '또는 HTML 파일', type: 'file', accept: '.html,.htm' }],
    submitLabel: '스캔',
    onSubmit: (v) => {
      if (v.file?.length) { const fd = new FormData(); fd.append('file', v.file[0]); return api.upload(`/projects/${pid}/ui-screens/scan`, fd); }
      if (!v.html) throw new Error('HTML 을 붙여넣거나 파일을 선택하세요.');
      return api.post(`/projects/${pid}/ui-screens/scan`, { html: v.html });
    },
  });
  if (!r) return;
  const created = await formModal({
    title: `스캔 결과 — 항목 ${r.elements.length}개`, wide: true,
    intro: html`${table([{ label: '항목명', key: 'label' }, { label: '항목 ID', key: 'element_key' }, { label: '유형', render: (e) => cat.element_types[e.element_type] },
      { label: '필수', render: (e) => (e.required ? '✓' : '') }, { label: '규칙', render: (e) => html`<span class="small">${ruleText(e, cat)}</span>` },
      { label: '위치', render: (e) => html`<span class="mono small">${e.selector || ''}</span>` }], r.elements)}`,
    fields: screenFields({ name: r.title || '' }, cat),
    submitLabel: '화면 만들기',
    onSubmit: (v) => api.post(`/projects/${pid}/ui-screens`, { ...v, elements: r.elements }),
  });
  if (created) { toast(`${created.screen_code} 화면을 만들었습니다.`); ctx.go(`design/${created.id}`); }
}

function ruleText(e, cat) {
  const r = [];
  if (e.min_length != null || e.max_length != null) r.push(`길이 ${e.min_length ?? 0}~${e.max_length ?? ''}`);
  if (e.min_value != null || e.max_value != null) r.push(`값 ${e.min_value ?? ''}~${e.max_value ?? ''}`);
  if (e.format) r.push(cat.formats[e.format] || e.format);
  if (e.options?.length) r.push(`${e.element_type === 'GRID' ? '컬럼' : e.element_type === 'FILE' ? '확장자' : '선택'}: ${e.options.join(', ')}`);
  if (e.action) r.push(`동작: ${cat.actions[e.action] || e.action}`);
  return r.join(' · ');
}

// ---------- 화면 편집기 ----------

async function renderScreen(view, sid, ctx) {
  const [s, cat] = await Promise.all([api.get(`/ui-screens/${sid}`), designCatalog()]);
  const can = ctx.can('test.manage');
  const box = fresh(view);
  let rows = s.elements.map((e) => ({ ...e }));
  let dirty = false;
  const latest = s.checklists[0];
  mount(box, html`<div class="page-head"><div><h1>${s.screen_code} ${s.name}</h1>
      <p>${[s.menu_path, s.url].filter(Boolean).join(' · ')}${s.menu_path || s.url ? ' · ' : ''}${cat.screen_types[s.screen_type] || ''} 화면 · 모델 v${s.version} · ${riskBadge(s.risk_score)}</p></div>
      <div class="actions"><a class="btn" href="#/design">목록</a>
        ${can ? html`<button class="btn" id="edit">화면 정보</button><button class="btn primary" id="gen">단위테스트 체크리스트 생성</button>` : ''}
        ${latest ? html`<a class="btn" href="#/checklists/${latest.id}">체크리스트 v${latest.version}${latest.source_version !== s.version ? ' (이전 모델)' : ''}</a>` : ''}
        <button class="btn" id="pw">Playwright 초안</button>
        ${can ? html`<button class="btn danger" id="del">삭제</button>` : ''}</div></div>
    <div class="design-layout">
      <div class="card"><h3>화면 항목 정의 ${can ? html`<span class="actions inline"><button class="btn sm" id="add">+ 항목</button><button class="btn sm" id="add-btn">+ 버튼</button><button class="btn sm primary" id="save" disabled>저장</button></span>` : ''}</h3>
        <p class="sub">항목을 바꾸고 저장하면 모델 버전이 올라갑니다. 체크리스트를 다시 생성하면 같은 항목의 수행 결과와 수동 추가 항목은 이어받습니다.</p>
        <div class="table-wrap"><table class="grid el-grid" id="els"><thead><tr><th>No</th><th>항목명</th><th>항목 ID</th><th>유형</th><th title="필수">필수</th><th title="읽기 전용">읽기</th>
          <th>최소 길이</th><th>최대 길이</th><th>최솟값</th><th>최댓값</th><th>형식</th><th>정규식</th><th>선택값/컬럼/확장자</th><th>기본값</th><th>버튼 동작</th><th>위치(CSS)</th><th></th></tr></thead><tbody></tbody></table></div></div>
      <div class="card wire-card"><h3>화면 미리보기(와이어프레임)</h3><div id="wire" class="wire" aria-label="화면 미리보기"></div></div>
    </div>`);
  const tbody = box.querySelector('#els tbody');
  const saveBtn = box.querySelector('#save');
  const typeOpts = Object.entries(cat.element_types);
  const sel = (name, value, entries, blank = true) => html`<select data-f="${name}" ${can ? '' : 'disabled'}>${blank ? html`<option value=""></option>` : ''}${entries.map(([k, l]) => html`<option value="${k}" ${k === (value || '') ? 'selected' : ''}>${l}</option>`)}</select>`;
  const inp = (name, value, type = 'text', size = '') => html`<input data-f="${name}" type="${type}" value="${value ?? ''}" ${size ? raw(`class="${size}"`) : ''} ${type === 'number' ? raw('step="any"') : ''} ${can ? '' : 'disabled'}>`;

  function drawRows() {
    mount(tbody, html`${rows.map((e, i) => html`<tr data-i="${i}">
      <td class="num">${i + 1}</td><td>${inp('label', e.label, 'text', 'w-m')}</td><td>${inp('element_key', e.element_key, 'text', 'w-m mono')}</td>
      <td>${sel('element_type', e.element_type, typeOpts, false)}</td>
      <td><input type="checkbox" data-f="required" ${e.required ? 'checked' : ''} ${can ? '' : 'disabled'} aria-label="필수"></td>
      <td><input type="checkbox" data-f="readonly" ${e.readonly ? 'checked' : ''} ${can ? '' : 'disabled'} aria-label="읽기 전용"></td>
      <td>${inp('min_length', e.min_length, 'number', 'w-s')}</td><td>${inp('max_length', e.max_length, 'number', 'w-s')}</td>
      <td>${inp('min_value', e.min_value, 'number', 'w-s')}</td><td>${inp('max_value', e.max_value, 'number', 'w-s')}</td>
      <td>${sel('format', e.format, Object.entries(cat.formats))}</td><td>${inp('pattern', e.pattern, 'text', 'w-m mono')}</td>
      <td>${inp('options', (e.options || []).join(', '), 'text', 'w-l')}</td><td>${inp('default_value', e.default_value, 'text', 'w-s')}</td>
      <td>${e.element_type === 'BUTTON' ? sel('action', e.action, Object.entries(cat.actions)) : ''}</td><td>${inp('selector', e.selector, 'text', 'w-m mono')}</td>
      <td class="nowrap">${can ? html`<button class="icon-btn" data-up="${i}" title="위로" aria-label="위로">↑</button><button class="icon-btn" data-down="${i}" title="아래로" aria-label="아래로">↓</button><button class="icon-btn" data-rm="${i}" title="삭제" aria-label="삭제">✕</button>` : ''}</td></tr>`)}
      ${rows.length ? '' : html`<tr><td colspan="17" class="empty">항목이 없습니다. [+ 항목]으로 추가하세요.</td></tr>`}`);
    drawWire();
  }

  function drawWire() {
    const wire = box.querySelector('#wire');
    const fields = rows.filter((e) => !['BUTTON', 'GRID'].includes(e.element_type));
    const buttons = rows.filter((e) => e.element_type === 'BUTTON');
    const grids = rows.filter((e) => e.element_type === 'GRID');
    const control = (e) => {
      const ro = e.readonly ? 'readonly' : '';
      switch (e.element_type) {
        case 'TEXTAREA': return html`<span class="w-ctl w-area ${ro}">${e.default_value || ''}</span>`;
        case 'SELECT': return html`<span class="w-ctl w-select ${ro}">${e.default_value || (e.options?.[0] ? `${e.options[0]} ▾` : '선택 ▾')}</span>`;
        case 'RADIO': return html`<span class="w-choices">${(e.options?.length ? e.options : ['선택1', '선택2']).map((o) => html`<span>◯ ${o}</span>`)}</span>`;
        case 'CHECKBOX': return html`<span class="w-choices"><span>☐ ${e.options?.[0] || e.label}</span></span>`;
        case 'FILE': return html`<span class="w-ctl w-file">파일 선택 ${e.options?.length ? html`<em>(${e.options.join(', ')})</em>` : ''}</span>`;
        case 'DATE': return html`<span class="w-ctl w-date ${ro}">YYYY-MM-DD 📅</span>`;
        case 'LABEL': return html`<span class="w-text">${e.default_value || '표시 값'}</span>`;
        case 'PASSWORD': return html`<span class="w-ctl ${ro}">●●●●●●</span>`;
        default: return html`<span class="w-ctl ${ro} ${e.element_type === 'NUMBER' ? 'w-num' : ''}">${e.default_value || ''}<em>${e.max_length ? `${e.max_length}자` : e.element_type === 'NUMBER' && (e.min_value != null || e.max_value != null) ? `${e.min_value ?? ''}~${e.max_value ?? ''}` : ''}</em></span>`;
      }
    };
    mount(wire, html`<div class="w-title">${s.name}</div>
      ${fields.length ? html`<div class="w-form">${fields.map((e) => html`<div class="w-row"><span class="w-label">${e.label}${e.required ? html`<b class="req">*</b>` : ''}</span>${control(e)}</div>`)}</div>` : ''}
      ${grids.map((g) => html`<div class="w-grid"><div class="w-grid-head">${(g.options?.length ? g.options : ['컬럼1', '컬럼2', '컬럼3']).map((c) => html`<span>${c}</span>`)}</div>
        <div class="w-grid-row">${(g.options?.length ? g.options : [1, 2, 3]).map(() => html`<span></span>`)}</div><div class="w-grid-row">${(g.options?.length ? g.options : [1, 2, 3]).map(() => html`<span></span>`)}</div></div>`)}
      ${buttons.length ? html`<div class="w-buttons">${buttons.map((b) => html`<span class="w-btn ${b.action === 'SAVE' || b.action === 'SEARCH' ? 'primary' : ''}">${b.label}</span>`)}</div>` : ''}
      ${rows.length ? '' : html`<p class="muted small">항목을 추가하면 미리보기가 그려집니다.</p>`}`);
  }

  function readRow(tr) {
    const i = Number(tr.dataset.i);
    const e = rows[i];
    tr.querySelectorAll('[data-f]').forEach((el) => {
      const f = el.dataset.f;
      if (el.type === 'checkbox') e[f] = el.checked;
      else if (el.type === 'number') e[f] = el.value === '' ? null : Number(el.value);
      else if (f === 'options') e.options = el.value.split(',').map((x) => x.trim()).filter(Boolean);
      else e[f] = el.value.trim() === '' ? null : el.value.trim();
    });
    return e;
  }
  const markDirty = () => { dirty = true; if (saveBtn) saveBtn.disabled = false; };
  tbody.addEventListener('input', (ev) => { const tr = ev.target.closest('tr[data-i]'); if (tr) { readRow(tr); markDirty(); drawWire(); } });
  tbody.addEventListener('change', (ev) => {
    const tr = ev.target.closest('tr[data-i]');
    if (!tr) return;
    readRow(tr);
    markDirty();
    if (ev.target.dataset.f === 'element_type') drawRows(); else drawWire();
  });
  on(tbody, '[data-rm]', 'click', (_e, b) => { rows.splice(Number(b.dataset.rm), 1); markDirty(); drawRows(); });
  on(tbody, '[data-up]', 'click', (_e, b) => { const i = Number(b.dataset.up); if (i > 0) { [rows[i - 1], rows[i]] = [rows[i], rows[i - 1]]; markDirty(); drawRows(); } });
  on(tbody, '[data-down]', 'click', (_e, b) => { const i = Number(b.dataset.down); if (i < rows.length - 1) { [rows[i + 1], rows[i]] = [rows[i], rows[i + 1]]; markDirty(); drawRows(); } });
  const nextKey = (p) => { let n = rows.length + 1; while (rows.some((r) => r.element_key === `${p}_${n}`)) n += 1; return `${p}_${n}`; };
  box.querySelector('#add')?.addEventListener('click', () => { rows.push({ label: `항목${rows.length + 1}`, element_key: nextKey('item'), element_type: 'TEXT', options: [] }); markDirty(); drawRows(); $$('#els tbody tr', box).at(-1)?.querySelector('[data-f=label]')?.select(); });
  box.querySelector('#add-btn')?.addEventListener('click', () => { rows.push({ label: '저장', element_key: nextKey('btn'), element_type: 'BUTTON', action: 'SAVE', options: [] }); markDirty(); drawRows(); });
  saveBtn?.addEventListener('click', async () => {
    saveBtn.disabled = true;
    try {
      const r = await api.put(`/ui-screens/${sid}/elements`, { elements: rows });
      dirty = false;
      toast(`저장했습니다(모델 v${r.version}).`);
      renderScreen(view, sid, ctx);
    } catch (err) {
      saveBtn.disabled = false;
      showError(err);
      if (err.details?.length) toast(err.details.slice(0, 3).map((d) => `${d.field}: ${d.message}`).join(' / '), 'bad');
    }
  });
  box.querySelector('#gen')?.addEventListener('click', async (ev) => {
    if (dirty && !await confirmDialog('저장하지 않은 변경', '항목 변경을 저장하지 않았습니다. 저장된 모델로 체크리스트를 만들까요?')) return;
    ev.target.disabled = true;
    try {
      const c = await api.post(`/ui-screens/${sid}/checklists`);
      toast(`단위테스트 체크리스트 v${c.version} — ${c.stats.total}개 항목을 만들었습니다.`);
      ctx.go(`checklists/${c.id}`);
    } catch (err) { showError(err); ev.target.disabled = false; }
  });
  box.querySelector('#edit')?.addEventListener('click', async () => {
    const fields = screenFields(s, cat).filter((f) => f.name !== 'screen_code');
    const r = await formModal({ title: '화면 정보', wide: true, fields, onSubmit: (v) => api.put(`/ui-screens/${sid}`, v) });
    if (r) renderScreen(view, sid, ctx);
  });
  box.querySelector('#pw').addEventListener('click', async () => {
    const envs = await api.get(`/projects/${ctx.project.id}/environments`);
    const r = await formModal({ title: 'Playwright 테스트 초안', fields: [
      { name: 'base_url', label: '대상 환경 주소', type: 'select', options: [{ value: '', label: '(화면 URL 그대로)' }, ...envs.filter((e) => e.base_url).map((e) => ({ value: e.base_url, label: `${e.name} — ${e.base_url}` }))] }],
    intro: html`<p class="sub">항목의 위치(CSS)로 화면 진입·정상 저장·필수 누락·최대 길이 테스트 초안(.spec.ts)을 만듭니다. 기대 문구는 TODO 로 남으니 실제 화면에 맞게 고친 뒤 Playwright 연계로 실행하세요.</p>`,
    submitLabel: '내려받기', onSubmit: async (v) => { const a = document.createElement('a'); a.href = `/api/v1/ui-screens/${sid}/playwright${v.base_url ? `?base_url=${encodeURIComponent(v.base_url)}` : ''}`; a.download = `${s.screen_code}.spec.ts`; document.body.appendChild(a); a.click(); a.remove(); } });
    if (r) toast('내려받기를 시작했습니다.');
  });
  box.querySelector('#del')?.addEventListener('click', async () => {
    if (!await confirmDialog('화면 삭제', `${s.screen_code} ${s.name} 을(를) 삭제합니다. 만들어진 체크리스트는 남습니다.`, true)) return;
    await api.del(`/ui-screens/${sid}`);
    toast('삭제했습니다.');
    ctx.go('design');
  });
  window.addEventListener('beforeunload', (e) => { if (dirty) e.preventDefault(); }, { once: true });
  drawRows();
}
