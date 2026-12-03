// 테스트 관리: 요구사항·추적성, 스위트·케이스, 실행·결과(명세 4.3, 4.4)
import { api, qs } from '../lib/api.js';
import { badge, confirmDialog, fmtDate, formModal, fresh, html, modal, mount, on, opts, pager, showError, table, toast } from '../lib/ui.js';
import { suggestionView } from './ai.js';

const PRIORITIES = opts(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']);
const TEST_TYPES = opts(['FUNCTIONAL', 'API', 'UI', 'INTEGRATION', 'REGRESSION', 'PERFORMANCE', 'SECURITY', 'DATA', 'LLM', 'RAG', 'AGENT']);
const STATUSES = ['PASS', 'FAIL', 'BLOCKED', 'SKIPPED', 'NOT_RUN', 'ERROR'];

// ---------- 요구사항 ----------
export async function renderRequirements(view, parts, ctx) {
  const pid = ctx.project.id;
  const tab = parts[0] || 'list';
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>요구사항·추적성</h1><p>요구사항 → 테스트 케이스 → 최근 결과 → 결함을 추적합니다.</p></div>
    <div class="actions">${ctx.can('test.manage') ? html`<button class="btn primary" id="add">+ 요구사항</button>` : ''}</div></div>
    <nav class="tabs"><a href="#/requirements/list" class="${tab === 'list' ? 'active' : ''}">요구사항 목록</a><a href="#/requirements/trace" class="${tab === 'trace' ? 'active' : ''}">추적표</a></nav><div id="body"></div>`);
  const body = box.querySelector('#body');
  const fields = (r = {}) => [
    { name: 'requirement_key', label: '요구사항 ID', required: true, value: r.requirement_key }, { name: 'priority', label: '우선순위', type: 'select', options: PRIORITIES, value: r.priority || 'MEDIUM' },
    { name: 'title', label: '제목', required: true, value: r.title, wide: true }, { name: 'description', label: '설명', type: 'textarea', value: r.description },
    { name: 'source_reference', label: '출처(문서·조항)', value: r.source_reference, wide: true },
  ];
  box.querySelector('#add')?.addEventListener('click', async () => {
    if (await formModal({ title: '요구사항 등록', fields: fields(), onSubmit: (v) => api.post(`/projects/${pid}/requirements`, v) })) renderRequirements(view, parts, ctx);
  });
  if (tab === 'trace') {
    const rows = await api.get(`/projects/${pid}/traceability`);
    mount(body, html`<div class="card">${table([
      { label: '요구사항', render: (r) => html`<strong>${r.requirement_key}</strong> ${r.requirement_title}` }, { label: '우선순위', render: (r) => badge(r.priority) },
      { label: '테스트 케이스', render: (r) => (r.test_case_id ? html`${r.case_key} ${r.case_title}` : badge('FAIL', '미연결')) },
      { label: '최근 결과', render: (r) => (r.test_case_id ? badge(r.last_result || 'NOT_RUN') : '-') }, { label: '실행', render: (r) => fmtDate(r.last_executed_at) },
      { label: '결함', render: (r) => (r.defects.length ? r.defects.map((d) => html`<a href="#/defects/${d.id}">${d.defect_key}</a> ${badge(d.status)} `) : '-') },
    ], rows, { empty: '요구사항이 없습니다.' })}</div>`);
    return;
  }
  const rows = await api.get(`/projects/${pid}/requirements`);
  mount(body, html`<div class="card">${table([
    { label: 'ID', key: 'requirement_key' }, { label: '제목', key: 'title' }, { label: '우선순위', render: (r) => badge(r.priority) },
    { label: '케이스', cls: 'num', render: (r) => (r.case_count ? r.case_count : badge('FAIL', '0')) }, { label: '결함', cls: 'num', key: 'defect_count' },
    { label: '', render: (r) => html`${ctx.can('test.manage') ? html`<button class="btn sm" data-edit="${r.id}">수정</button> ` : ''}${ctx.can('copilot.use') ? html`<button class="btn sm" data-ai="${r.id}">AI 케이스 초안</button>` : ''}` },
  ], rows, { empty: '요구사항이 없습니다.' })}</div>`);
  on(body, '[data-edit]', 'click', async (_e, b) => {
    const r = rows.find((x) => x.id === Number(b.dataset.edit));
    if (await formModal({ title: '요구사항 수정', fields: fields(r), onSubmit: (v) => api.put(`/requirements/${r.id}`, v) })) renderRequirements(view, parts, ctx);
  });
  on(body, '[data-ai]', 'click', async (_e, b) => {
    b.disabled = true;
    try { const s = await api.post('/copilot/test-case-draft', { requirement_id: Number(b.dataset.ai) }); await suggestionView(s, ctx); } catch (e) { showError(e); } finally { b.disabled = false; }
  });
}

// ---------- 스위트·케이스 ----------
export async function renderSuites(view, parts, ctx) {
  const pid = ctx.project.id;
  const [suites, reqs, integrations] = await Promise.all([api.get(`/projects/${pid}/test-suites`), api.get(`/projects/${pid}/requirements`),
    api.get(`/projects/${pid}/integrations`).catch(() => [])]);
  const selected = Number(parts[0]) || suites[0]?.id;
  const suite = suites.find((s) => s.id === selected);
  const cases = suite ? await api.get(`/test-suites/${suite.id}/cases`) : [];
  const canManage = ctx.can('test.manage');
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>테스트 스위트·케이스</h1><p>필수(mandatory) 케이스는 '필수 테스트 실행률' 지표 계산에 포함됩니다. 자동화 결과는 외부 키(external_key)로 케이스에 연결됩니다.</p></div>
    <div class="actions">${canManage ? html`<button class="btn" id="add-suite">+ 스위트</button>` : ''}</div></div>
    <div class="grid-2"><div class="card"><h3>스위트</h3>${table([
      { label: '이름', render: (s) => html`<a href="#/tests/${s.id}" class="${s.id === selected ? 'strong' : ''}">${s.name}</a>` }, { label: '유형', key: 'test_type' },
      { label: '케이스', cls: 'num', key: 'case_count' }, { label: '연계 도구', render: (s) => s.integration_name || '수동' }, { label: '최근 실행', render: (s) => fmtDate(s.last_run_at) },
    ], suites, { empty: '스위트가 없습니다.' })}</div>
    <div class="card">${suite ? html`<h3>${suite.name} <span class="actions">
      ${ctx.can('test.execute') ? html`<button class="btn sm primary" id="manual-run">수동 실행 결과 등록</button>` : ''}
      ${canManage ? html`<button class="btn sm" id="add-case">+ 케이스</button><button class="btn sm" id="import">가져오기(CSV/XLSX)</button>` : ''}</span></h3>
      <p class="sub">${suite.description || ''} 버전 ${suite.version}</p>` : html`<div class="empty">스위트를 선택하거나 만드세요.</div>`}</div></div>
    ${suite ? html`<div class="card"><h3>케이스 (${cases.length})</h3>${table([
      { label: 'ID', key: 'case_key' }, { label: '제목', key: 'title' }, { label: '요구사항', render: (c) => c.requirement_key || '-' },
      { label: '중요도', render: (c) => badge(c.priority) }, { label: '필수', render: (c) => (c.mandatory ? '필수' : '-') },
      { label: '방식', key: 'automation_type' }, { label: '외부 키', render: (c) => html`<span class="mono small clip">${c.external_key || '-'}</span>` },
      { label: '최근 결과', render: (c) => badge(c.last_result || 'NOT_RUN') },
      { label: '', render: (c) => html`${canManage ? html`<button class="btn sm" data-edit="${c.id}">수정</button> <button class="btn sm danger" data-del="${c.id}">삭제</button> ` : ''}${ctx.can('copilot.use') ? html`<button class="btn sm" data-tdata="${c.id}">AI 테스트 데이터</button>` : ''}` },
    ], cases)}</div>` : ''}`);

  const caseFields = (c = {}) => [
    { name: 'case_key', label: '케이스 ID', value: c.case_key, help: '비우면 자동 생성' }, { name: 'priority', label: '중요도', type: 'select', options: PRIORITIES, value: c.priority || 'MEDIUM' },
    { name: 'title', label: '제목', required: true, value: c.title, wide: true },
    { name: 'requirement_id', label: '요구사항', type: 'select', options: opts(reqs.map((r) => ({ value: r.id, label: `${r.requirement_key} ${r.title}` })), 'value', 'label', '(연결 안 함)'), value: c.requirement_id },
    { name: 'automation_type', label: '실행 방식', type: 'select', options: opts(['MANUAL', 'AUTOMATED']), value: c.automation_type || 'MANUAL' },
    { name: 'precondition', label: '사전조건', type: 'textarea', rows: 2, value: c.precondition },
    { name: 'steps', label: '절차(한 줄에 한 단계)', type: 'textarea', value: (c.steps || []).join('\n') },
    { name: 'input_data', label: '입력값', type: 'textarea', rows: 2, value: c.input_data }, { name: 'expected_result', label: '기대결과', type: 'textarea', rows: 2, value: c.expected_result },
    { name: 'external_key', label: '외부 키(자동화 테스트 이름/ID)', value: c.external_key, wide: true },
    { name: 'mandatory', label: '필수 테스트', type: 'checkbox', checkLabel: '필수(실행률 지표 포함)', value: c.mandatory ?? true },
  ];
  const toBody = (v) => ({ ...v, steps: (v.steps || '').split('\n').map((s) => s.trim()).filter(Boolean), requirement_id: v.requirement_id ? Number(v.requirement_id) : null });
  box.querySelector('#add-suite')?.addEventListener('click', async () => {
    const r = await formModal({ title: '스위트 생성', fields: [
      { name: 'name', label: '이름', required: true }, { name: 'test_type', label: '테스트 유형', type: 'select', options: TEST_TYPES, value: 'FUNCTIONAL' },
      { name: 'integration_id', label: '연계 도구(선택)', type: 'select', options: opts(integrations.map((i) => ({ value: i.id, label: i.display_name })), 'value', 'label', '(수동)') },
      { name: 'description', label: '설명', type: 'textarea' }],
    onSubmit: (v) => api.post(`/projects/${pid}/test-suites`, { ...v, integration_id: v.integration_id ? Number(v.integration_id) : null }) });
    if (r) ctx.go(`tests/${r.id}`);
  });
  box.querySelector('#add-case')?.addEventListener('click', async () => {
    if (await formModal({ title: '케이스 등록', wide: true, fields: caseFields(), onSubmit: (v) => api.post(`/test-suites/${suite.id}/cases`, toBody(v)) })) renderSuites(view, parts, ctx);
  });
  on(box, '[data-edit]', 'click', async (_e, b) => {
    const c = cases.find((x) => x.id === Number(b.dataset.edit));
    if (await formModal({ title: '케이스 수정', wide: true, fields: caseFields(c), onSubmit: (v) => api.put(`/test-cases/${c.id}`, toBody(v)) })) renderSuites(view, parts, ctx);
  });
  on(box, '[data-del]', 'click', async (_e, b) => {
    if (await confirmDialog('케이스 삭제', '논리 삭제합니다. 실행 이력은 보존됩니다.', true)) { await api.del(`/test-cases/${b.dataset.del}`); renderSuites(view, parts, ctx); }
  });
  box.querySelector('#import')?.addEventListener('click', async () => {
    const r = await formModal({ title: '케이스 가져오기', intro: html`<p class="notice">열 이름: case_key, title, precondition, steps(줄바꿈 구분), input_data, expected_result, priority, requirement_key, external_key, mandatory</p>`,
      fields: [{ name: 'file', label: 'CSV 또는 XLSX', type: 'file', accept: '.csv,.xlsx', required: true }],
      onSubmit: (v) => { const fd = new FormData(); fd.append('file', v.file[0]); return api.upload(`/test-suites/${suite.id}/cases/import`, fd); } });
    if (r) { toast(`${r.created}건 등록${r.errors.length ? `, 오류 ${r.errors.length}건: ${r.errors.slice(0, 3).map((e) => `${e.row}행 ${e.message}`).join('; ')}` : ''}`, r.errors.length ? 'warn' : 'ok'); renderSuites(view, parts, ctx); }
  });
  box.querySelector('#manual-run')?.addEventListener('click', () => manualRun(suite, cases, ctx));
  on(box, '[data-tdata]', 'click', async (_e, b) => {
    b.disabled = true;
    try { await suggestionView(await api.post('/copilot/test-data', { test_case_id: Number(b.dataset.tdata) }), ctx); } catch (e) { showError(e); } finally { b.disabled = false; }
  });
}

async function manualRun(suite, cases, ctx) {
  if (!cases.length) { toast('케이스가 없습니다.', 'warn'); return; }
  const envs = await api.get(`/projects/${ctx.project.id}/environments`);
  const r = await modal({
    title: `수동 실행 결과 등록 — ${suite.name}`, wide: true,
    body: html`<div class="form"><div class="field"><label>환경</label><select name="environment_id"><option value="">(지정 안 함)</option>${envs.map((e) => html`<option value="${e.id}">${e.name}</option>`)}</select></div>
      <div class="field"><label>빌드/커밋</label><input name="commit_sha"></div></div>
      <div class="table-wrap"><table class="grid"><thead><tr><th>케이스</th><th>결과</th><th>실제 결과/비고</th></tr></thead><tbody>
      ${cases.map((c) => html`<tr><td>${c.case_key} ${c.title}</td><td><select name="st_${c.id}">${STATUSES.map((s) => html`<option value="${s}" ${s === 'NOT_RUN' ? 'selected' : ''}>${s}</option>`)}</select></td>
        <td><input name="ar_${c.id}"></td></tr>`)}</tbody></table></div>`,
    actions: [{ label: '취소' }, { label: '등록', primary: true, onClick: (root) => api.post('/test-runs', {
      suite_id: suite.id, environment_id: Number(root.querySelector('[name=environment_id]').value) || null,
      commit_sha: root.querySelector('[name=commit_sha]').value || null,
      results: cases.map((c) => ({ test_case_id: c.id, status: root.querySelector(`[name=st_${c.id}]`).value, actual_result: root.querySelector(`[name=ar_${c.id}]`).value })),
    }) }],
  });
  if (r) { toast(`실행 #${r.id} 결과를 등록했습니다.`); ctx.go(`runs/${r.id}`); }
}

// ---------- 실행·결과 ----------
export async function renderRuns(view, parts, ctx) {
  if (parts[0]) return runDetail(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const box = fresh(view);
  async function draw(page = 1) {
    const data = await api.get(`/projects/${pid}/test-runs${qs({ page, size: 20 })}`);
    mount(box, html`<div class="page-head"><div><h1>테스트 실행·결과</h1><p>자동 실행은 '연결된 도구'에서, 수동 실행은 '테스트 스위트'에서 등록합니다.</p></div></div>
      <div class="card">${table([
        { label: '실행', render: (r) => html`<a href="#/runs/${r.id}">#${r.id}</a>` }, { label: '스위트', render: (r) => r.suite_name || '-' },
        { label: '방식', key: 'run_type' }, { label: '도구', render: (r) => (r.tool_type ? `${r.tool_type} ${r.tool_version || ''}` : '수동') },
        { label: '환경', render: (r) => r.environment_name || '-' }, { label: '통과/전체', cls: 'num', render: (r) => `${r.passed}/${r.total}` },
        { label: '실패', cls: 'num', render: (r) => (r.failed ? badge('FAIL', String(r.failed)) : '0') }, { label: '커밋', render: (r) => html`<span class="mono">${(r.commit_sha || '-').slice(0, 10)}</span>` },
        { label: '완료', render: (r) => fmtDate(r.completed_at) },
      ], data.items, { empty: '실행 이력이 없습니다.' })}${pager(data, draw)}</div>`);
  }
  await draw();
}

async function runDetail(view, rid, ctx) {
  const [run, results] = await Promise.all([api.get(`/test-runs/${rid}`), api.get(`/test-runs/${rid}/results`)]);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>테스트 실행 #${run.id}</h1><p>${run.suite?.name || ''} · ${run.run_type} · ${run.tool_type || '수동'} ${run.tool_version || ''} · ${fmtDate(run.completed_at)}</p></div>
    <div class="actions"><a class="btn" href="#/runs">목록</a>${run.job_id ? html`<a class="btn" href="#/jobs/${run.job_id}">작업 #${run.job_id}</a>` : ''}
    ${run.raw_result_ref ? html`<a class="btn" href="/api/v1/evidence/${run.raw_result_ref}/download">원본 결과</a>` : ''}</div></div>
    <div class="grid-4">${['PASS', 'FAIL', 'ERROR', 'SKIPPED'].map((s) => html`<div class="card kpi"><span class="label">${s}</span><span class="value">${run.counts[s] || 0}</span></div>`)}</div>
    <div class="card"><h3>결과 (${results.length})</h3>${table([
      { label: '케이스', render: (r) => html`${r.case_key ? html`<span class="mono small">${r.case_key}</span><br>` : ''}${r.case_name}` },
      { label: '결과', render: (r) => badge(r.result_status) }, { label: '브라우저', render: (r) => r.browser || '-' },
      { label: '시간(ms)', cls: 'num', render: (r) => r.duration_ms ?? '-' },
      { label: '오류 요약', render: (r) => (r.error_summary ? html`<details><summary>보기</summary><pre>${r.error_summary}</pre></details>` : '-') },
      { label: '', render: (r) => (['FAIL', 'ERROR', 'BLOCKED'].includes(r.result_status) ? html`
        ${r.defect_id ? html`<a class="btn sm" href="#/defects/${r.defect_id}">결함 보기</a>` : (ctx.can('defect.create') ? html`<button class="btn sm" data-defect="${r.id}">결함 등록</button>` : '')}
        ${ctx.can('copilot.use') ? html`<button class="btn sm" data-ai="${r.id}">AI 실패 분석</button>` : ''}` : '') },
    ], results)}</div>`);
  on(box, '[data-defect]', 'click', async (_e, b) => {
    const res = results.find((x) => x.id === Number(b.dataset.defect));
    const d = await formModal({ title: '실패 테스트에서 결함 등록', wide: true, fields: [
      { name: 'title', label: '제목', required: true, value: `[테스트 실패] ${res.case_name}`.slice(0, 300), wide: true },
      { name: 'severity', label: '심각도', type: 'select', options: opts(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']), value: 'MEDIUM' },
      { name: 'priority', label: '우선순위', type: 'select', options: opts(['P1', 'P2', 'P3']), value: 'P2' },
      { name: 'description', label: '설명', type: 'textarea', value: res.error_summary || '' },
      { name: 'reproduction_steps', label: '재현 절차', type: 'textarea', value: `실행 #${run.id} (${run.tool_type || '수동'}) 케이스: ${res.case_name}` }],
    onSubmit: (v) => api.post(`/projects/${ctx.project.id}/defects`, { ...v, related_test_result_id: res.id, environment_id: run.environment_id, related_job_id: run.job_id }) });
    if (d) { toast(`${d.defect_key} 등록`); runDetail(view, rid, ctx); }
  });
  on(box, '[data-ai]', 'click', async (_e, b) => {
    b.disabled = true;
    try { await suggestionView(await api.post('/copilot/failure-summary', { test_result_id: Number(b.dataset.ai) }), ctx); } catch (e) { showError(e); } finally { b.disabled = false; }
  });
}
