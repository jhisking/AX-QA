// 테스트 체크리스트 — 자동 작성된 단위/통합 체크리스트의 수행 결과 기록, 엑셀 산출물 출력·결과 가져오기, 테스트 케이스 등록
import { api } from '../lib/api.js';
import { badge, confirmDialog, fmtDate, formModal, fresh, html, modal, mount, on, showError, table, toast } from '../lib/ui.js';
import { designCatalog } from './design.js';

const RESULT_TONE = { NOT_RUN: 'NOT_RUN', PASS: 'PASS', FAIL: 'FAIL', BLOCKED: 'BLOCKED', NA: 'N/A' };
const PRI = { HIGH: ['FAIL', '상'], MEDIUM: ['WARN', '중'], LOW: ['LOW', '하'] };
const KIND = { UNIT: '단위', INTEGRATION: '통합' };

function statsBar(s) {
  const pct = (n) => (s.total ? (n * 100) / s.total : 0);
  return html`<div class="stack-bar" role="img" aria-label="통과 ${s.PASS}, 실패 ${s.FAIL}, 차단 ${s.BLOCKED}, 해당없음 ${s.NA}, 미수행 ${s.NOT_RUN}">
    ${['PASS', 'FAIL', 'BLOCKED', 'NA', 'NOT_RUN'].map((k) => (s[k] ? html`<span class="seg seg-${k.toLowerCase()}" data-w="${pct(s[k]).toFixed(2)}" title="${k} ${s[k]}"></span>` : ''))}</div>`;
}
function applyBars(root) { root.querySelectorAll('.stack-bar .seg').forEach((x) => { x.style.width = `${x.dataset.w}%`; }); }

export async function renderChecklists(view, parts, ctx) {
  if (parts[0]) return renderChecklist(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const rows = await api.get(`/projects/${pid}/checklists`);
  const box = fresh(view);
  const sum = (k) => rows.filter((r) => r.kind === k).reduce((a, r) => ({ total: a.total + r.stats.total, done: a.done + r.stats.total - r.stats.NOT_RUN, fail: a.fail + r.stats.FAIL }), { total: 0, done: 0, fail: 0 });
  const u = sum('UNIT');
  const i = sum('INTEGRATION');
  mount(box, html`<div class="page-head"><div><h1>테스트 체크리스트</h1>
      <p>화면 설계에서 만든 <strong>단위테스트</strong>, 업무 흐름에서 만든 <strong>통합테스트</strong> 체크리스트(최신 버전)입니다. 결과를 화면이나 엑셀로 기록하면 품질 지표(체크리스트 통과율·수행률)에 반영됩니다.</p></div>
      <div class="actions"><a class="btn" href="#/design">화면 설계</a><a class="btn" href="#/flows">업무 흐름</a>
        <a class="btn" href="/api/v1/projects/${pid}/checklists/export?kind=UNIT" download>단위 전체 엑셀</a>
        <a class="btn" href="/api/v1/projects/${pid}/checklists/export?kind=INTEGRATION" download>통합 전체 엑셀</a></div></div>
    <div class="kpi-row">
      <div class="kpi"><span>단위테스트 항목</span><strong>${u.total}</strong><small>수행 ${u.done} · 실패 ${u.fail}</small></div>
      <div class="kpi"><span>통합테스트 항목</span><strong>${i.total}</strong><small>수행 ${i.done} · 실패 ${i.fail}</small></div>
      <div class="kpi"><span>전체 수행률</span><strong>${u.total + i.total ? Math.round(((u.done + i.done) * 100) / (u.total + i.total)) : 0}%</strong><small>해당없음 포함</small></div>
    </div>
    <div class="card">${table([
      { label: '구분', render: (r) => KIND[r.kind] },
      { label: '체크리스트', render: (r) => html`<a href="#/checklists/${r.id}">${r.title}</a>${r.source.outdated ? html` ${badge('WARN', '원본 변경됨')}` : ''}` },
      { label: '버전', render: (r) => `v${r.version}` },
      { label: '항목', cls: 'num', render: (r) => r.stats.total },
      { label: '진행', render: (r) => statsBar(r.stats) },
      { label: '수행률', cls: 'num', render: (r) => (r.stats.exec_rate == null ? '-' : `${r.stats.exec_rate}%`) },
      { label: '통과율', cls: 'num', render: (r) => (r.stats.pass_rate == null ? '-' : `${r.stats.pass_rate}%`) },
      { label: '생성', render: (r) => fmtDate(r.created_at) },
      { label: '', render: (r) => html`<a class="btn sm" href="/api/v1/checklists/${r.id}/export" download>엑셀</a>` },
    ], rows, { empty: '체크리스트가 없습니다. 화면 설계 또는 업무 흐름에서 생성하세요.' })}</div>`);
  applyBars(box);
}

async function renderChecklist(view, cid, ctx) {
  const [c, cat] = await Promise.all([api.get(`/checklists/${cid}`), designCatalog()]);
  const canRun = ctx.can('test.execute');
  const canEdit = ctx.can('test.manage');
  const box = fresh(view);
  const filters = { q: '', result: '', category: '', priority: '' };
  const cats = [...new Set(c.items.map((i) => i.category))];
  const srcLink = c.source.type === 'SCREEN' ? `#/design/${c.source.id}` : `#/flows/${c.source.id}`;
  mount(box, html`<div class="page-head"><div><h1>${c.title}</h1>
      <p>${KIND[c.kind]}테스트 · 체크리스트 v${c.version}${c.is_latest ? '' : ' (이전 버전)'} · 원본 <a href="${srcLink}">${c.source.code}</a> 모델 v${c.source_version}
      ${c.source.outdated ? html`${badge('WARN', `원본이 v${c.source.version} 으로 바뀜 — 다시 생성하세요`)}` : ''} · 규칙 ${c.generator_version}</p></div>
      <div class="actions"><a class="btn" href="#/checklists">목록</a>
        <a class="btn primary" href="/api/v1/checklists/${cid}/export" download>엑셀 산출물</a>
        ${canRun ? html`<button class="btn" id="imp">엑셀 결과 가져오기</button>` : ''}
        ${canEdit ? html`<button class="btn" id="add">+ 항목 추가</button><button class="btn" id="totc">테스트 케이스로 등록</button>` : ''}</div></div>
    ${c.notes.length ? html`<div class="notice">${c.notes.map((n) => html`<div>${n}</div>`)}</div>` : ''}
    <div class="kpi-row" id="kpis"></div>
    <div class="filters">
      <input id="q" placeholder="검색(항목ID·대상·내용)" aria-label="검색" size="24">
      <select id="fr" aria-label="결과"><option value="">전체 결과</option>${Object.entries(cat.results).map(([k, l]) => html`<option value="${k}">${l}</option>`)}</select>
      <select id="fc" aria-label="분류"><option value="">전체 분류</option>${cats.map((x) => html`<option value="${x}">${x}</option>`)}</select>
      <select id="fp" aria-label="우선순위"><option value="">전체 우선순위</option><option value="HIGH">상</option><option value="MEDIUM">중</option><option value="LOW">하</option></select>
      ${canRun ? html`<span class="bulk">선택 항목을 <select id="bulk-r" aria-label="일괄 결과">${Object.entries(cat.results).map(([k, l]) => html`<option value="${k}">${l}</option>`)}</select><button class="btn sm" id="bulk">일괄 적용</button></span>` : ''}
    </div>
    <div class="card" id="items"></div>`);

  function drawKpis() {
    const s = c.stats;
    mount(box.querySelector('#kpis'), html`
      <div class="kpi"><span>전체</span><strong>${s.total}</strong><small>미수행 ${s.NOT_RUN}</small></div>
      <div class="kpi"><span>통과</span><strong>${s.PASS}</strong><small>통과율 ${s.pass_rate ?? '-'}%</small></div>
      <div class="kpi"><span>실패/차단</span><strong>${s.FAIL + s.BLOCKED}</strong><small>실패 ${s.FAIL} · 차단 ${s.BLOCKED}</small></div>
      <div class="kpi"><span>수행률</span><strong>${s.exec_rate ?? 0}%</strong><small>해당없음 ${s.NA} 제외</small></div>`);
  }
  function recount() {
    const s = { total: c.items.length, NOT_RUN: 0, PASS: 0, FAIL: 0, BLOCKED: 0, NA: 0 };
    c.items.forEach((i) => { s[i.result] += 1; });
    const executed = s.PASS + s.FAIL + s.BLOCKED;
    s.exec_rate = s.total - s.NA ? Math.round((executed * 1000) / (s.total - s.NA)) / 10 : null;
    s.pass_rate = executed ? Math.round((s.PASS * 1000) / executed) / 10 : null;
    c.stats = s;
    drawKpis();
  }
  function visible() {
    const q = filters.q.toLowerCase();
    return c.items.filter((i) => (!filters.result || i.result === filters.result) && (!filters.category || i.category === filters.category)
      && (!filters.priority || i.priority === filters.priority)
      && (!q || `${i.item_code} ${i.target || ''} ${i.check_item} ${i.test_data || ''}`.toLowerCase().includes(q)));
  }
  function drawItems() {
    const rows = visible();
    mount(box.querySelector('#items'), html`<p class="small muted">${rows.length} / ${c.items.length}개 표시</p>${table([
      ...(canRun ? [{ label: html`<input type="checkbox" id="all" aria-label="모두 선택">`, render: (i) => html`<input type="checkbox" data-pick="${i.id}" aria-label="${i.item_code} 선택">` }] : []),
      { label: '항목ID', render: (i) => html`<span class="mono small nowrap">${i.item_code}</span>${i.origin === 'MANUAL' ? html`<br>${badge('INFO', '수동')}` : ''}` },
      { label: '분류', render: (i) => html`<span class="small">${i.category}</span>` },
      { label: '대상', render: (i) => html`<span class="small">${i.target || '-'}</span>` },
      { label: '확인 내용', render: (i) => html`<div>${i.check_item}</div>${i.steps ? html`<details><summary class="small">절차</summary><pre class="pre-wrap small">${i.precondition ? `사전 조건: ${i.precondition}\n` : ''}${i.steps}</pre></details>` : ''}` },
      { label: '테스트 데이터', render: (i) => html`<span class="small pre-wrap">${i.test_data || '-'}</span>` },
      { label: '기대 결과', render: (i) => html`<span class="small">${i.expected_result || '-'}</span>` },
      { label: '우선', render: (i) => badge(PRI[i.priority]?.[0] || 'LOW', PRI[i.priority]?.[1] || i.priority) },
      { label: '결과', render: (i) => (canRun ? html`<select data-result="${i.id}" aria-label="${i.item_code} 결과" class="result-${i.result.toLowerCase()}">${Object.entries(cat.results).map(([k, l]) => html`<option value="${k}" ${k === i.result ? 'selected' : ''}>${l}</option>`)}</select>`
        : badge(RESULT_TONE[i.result], cat.results[i.result])) },
      { label: '수행', render: (i) => html`<span class="small">${i.tester || ''}<br>${i.tested_at ? fmtDate(i.tested_at).slice(0, 10) : ''}</span>` },
      { label: '결함·비고', render: (i) => html`${i.defect_key ? html`<a href="#/defects/${i.defect_id}">${i.defect_key}</a> ` : ''}<span class="small">${i.note || ''}</span>
        ${canRun ? html`<br><button class="btn xs" data-note="${i.id}">비고</button>${i.result === 'FAIL' && !i.defect_id && ctx.can('defect.create') ? html` <button class="btn xs" data-defect="${i.id}">결함 등록</button>` : ''}` : ''}
        ${canEdit && i.origin === 'MANUAL' ? html` <button class="btn xs danger" data-rm="${i.id}">삭제</button>` : ''}` },
    ], rows, { empty: '조건에 맞는 항목이 없습니다.' })}`);
  }
  const itemsBox = box.querySelector('#items');
  box.querySelector('#q').addEventListener('input', (e) => { filters.q = e.target.value; drawItems(); });
  box.querySelector('#fr').addEventListener('change', (e) => { filters.result = e.target.value; drawItems(); });
  box.querySelector('#fc').addEventListener('change', (e) => { filters.category = e.target.value; drawItems(); });
  box.querySelector('#fp').addEventListener('change', (e) => { filters.priority = e.target.value; drawItems(); });
  itemsBox.addEventListener('change', async (ev) => {
    const t = ev.target;
    if (t.id === 'all') { itemsBox.querySelectorAll('[data-pick]').forEach((x) => { x.checked = t.checked; }); return; }
    if (!t.dataset.result) return;
    const item = c.items.find((i) => i.id === Number(t.dataset.result));
    t.disabled = true;
    try {
      const r = await api.patch(`/checklist-items/${item.id}`, { result: t.value });
      Object.assign(item, r);
      t.className = `result-${r.result.toLowerCase()}`;
      recount();
      drawItems();
    } catch (err) { showError(err); t.value = item.result; } finally { t.disabled = false; }
  });
  on(itemsBox, '[data-note]', 'click', async (_e, b) => {
    const item = c.items.find((i) => i.id === Number(b.dataset.note));
    const r = await formModal({ title: `${item.item_code} 비고`, fields: [{ name: 'note', label: '비고(실제 결과·특이사항)', type: 'textarea', value: item.note }],
      onSubmit: (v) => api.patch(`/checklist-items/${item.id}`, { note: v.note || '' }) });
    if (r) { Object.assign(item, r); drawItems(); }
  });
  on(itemsBox, '[data-defect]', 'click', async (_e, b) => {
    const item = c.items.find((i) => i.id === Number(b.dataset.defect));
    const d = await formModal({ title: '결함 등록', wide: true, fields: [
      { name: 'title', label: '제목', required: true, value: `[${item.item_code}] ${item.check_item}`.slice(0, 300) },
      { name: 'severity', label: '심각도', type: 'select', value: item.priority === 'HIGH' ? 'HIGH' : 'MEDIUM', options: ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((x) => ({ value: x, label: x })) },
      { name: 'reproduction_steps', label: '재현 절차', type: 'textarea', value: `${item.target ? `대상: ${item.target}\n` : ''}${item.steps || ''}\n테스트 데이터: ${item.test_data || '-'}\n기대 결과: ${item.expected_result || '-'}\n실제 결과: ${item.note || ''}` }],
    onSubmit: async (v) => {
      const defect = await api.post(`/projects/${ctx.project.id}/defects`, v);
      return api.patch(`/checklist-items/${item.id}`, { defect_id: defect.id }).then((r) => ({ ...r, defect_key: defect.defect_key }));
    } });
    if (d) { Object.assign(item, d); toast(`결함 ${d.defect_key} 을(를) 등록했습니다.`); drawItems(); }
  });
  on(itemsBox, '[data-rm]', 'click', async (_e, b) => {
    if (!await confirmDialog('항목 삭제', '수동으로 추가한 항목을 삭제합니다.', true)) return;
    await api.del(`/checklist-items/${b.dataset.rm}`);
    c.items = c.items.filter((i) => i.id !== Number(b.dataset.rm));
    recount();
    drawItems();
  });
  box.querySelector('#bulk')?.addEventListener('click', async () => {
    const ids = [...itemsBox.querySelectorAll('[data-pick]:checked')].map((x) => Number(x.dataset.pick));
    if (!ids.length) { toast('항목을 선택하세요.', 'bad'); return; }
    try {
      const r = await api.post(`/checklists/${cid}/bulk-result`, { result: box.querySelector('#bulk-r').value, item_ids: ids });
      toast(`${r.updated}개 항목에 적용했습니다.`);
      renderChecklist(view, cid, ctx);
    } catch (err) { showError(err); }
  });
  box.querySelector('#imp')?.addEventListener('click', async () => {
    const r = await formModal({ title: '엑셀 결과 가져오기', fields: [{ name: 'file', label: '엑셀 파일(.xlsx)', type: 'file', accept: '.xlsx', required: true }],
      intro: html`<p class="sub">[엑셀 산출물]로 받은 파일의 '결과'(통과·실패·차단·해당없음·미수행), '수행자', '수행일', '비고' 열을 채워 올리세요. 항목ID 로 맞춥니다.</p>`,
      submitLabel: '가져오기', onSubmit: (v) => { const fd = new FormData(); fd.append('file', v.file[0]); return api.upload(`/checklists/${cid}/import`, fd); } });
    if (!r) return;
    await modal({ title: '가져오기 결과', body: html`<p>반영 ${r.updated}건 · 변경 없음 ${r.unchanged}건</p>
      ${r.invalid_results.length ? html`<h4>결과 값 오류(반영 안 함)</h4><ul class="small">${r.invalid_results.map((x) => html`<li>${x}</li>`)}</ul>` : ''}
      ${r.unknown_items.length ? html`<h4>이 체크리스트에 없는 항목ID</h4><p class="small">${r.unknown_items.join(', ')}</p>` : ''}`, actions: [{ label: '확인', primary: true }] });
    renderChecklist(view, cid, ctx);
  });
  box.querySelector('#add')?.addEventListener('click', async () => {
    const r = await formModal({ title: '항목 추가', wide: true, fields: [
      { name: 'category', label: '분류', value: '추가 항목' }, { name: 'target', label: '대상' },
      { name: 'check_item', label: '확인 내용', required: true }, { name: 'test_data', label: '테스트 데이터' },
      { name: 'expected_result', label: '기대 결과' },
      { name: 'priority', label: '우선순위', type: 'select', value: 'MEDIUM', options: [{ value: 'HIGH', label: '상' }, { value: 'MEDIUM', label: '중' }, { value: 'LOW', label: '하' }] },
      ...(c.kind === 'INTEGRATION' ? [{ name: 'precondition', label: '사전 조건' }, { name: 'steps', label: '테스트 절차', type: 'textarea' }] : [])],
    onSubmit: (v) => api.post(`/checklists/${cid}/items`, v) });
    if (r) { c.items.push(r); recount(); drawItems(); toast('추가했습니다. 다시 생성해도 유지됩니다.'); }
  });
  box.querySelector('#totc')?.addEventListener('click', async () => {
    if (!await confirmDialog('테스트 케이스로 등록', '체크리스트 항목을 테스트 스위트·케이스로 등록합니다(같은 항목ID 는 갱신). 이후 실행 이력·자동화 결과와 연결할 수 있습니다.')) return;
    try {
      const r = await api.post(`/checklists/${cid}/to-test-cases`);
      toast(`'${r.suite_name}' — 새로 ${r.created}건, 갱신 ${r.updated}건`);
    } catch (err) { showError(err); }
  });
  drawKpis();
  drawItems();
}
