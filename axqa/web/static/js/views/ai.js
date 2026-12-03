// AX/AI 품질: 평가 데이터셋, LLM·RAG·Agent 평가, 모델·프롬프트 비교, AI Copilot 제안(명세 5장, 11장)
import { api, qs } from '../lib/api.js';
import { badge, confirmDialog, fmtDate, fmtNum, formModal, fresh, html, modal, mount, on, opts, showError, table, toast } from '../lib/ui.js';

// ---------- 데이터셋 ----------
export async function renderDatasets(view, parts, ctx) {
  if (parts[0]) return datasetDetail(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const rows = await api.get(`/projects/${pid}/ai-datasets`);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>AI 평가 데이터셋</h1><p>승인된 기준 답변·근거로 평가합니다. 승인 후에는 수정할 수 없고 새 버전으로 관리합니다. 실제 개인정보를 테스트셋에 넣지 마세요.</p></div>
    <div class="actions">${ctx.can('ai.manage') ? html`<button class="btn primary" id="add">+ 데이터셋</button>` : ''}</div></div>
    <div class="card">${table([
      { label: '이름', render: (r) => html`<a href="#/ai-datasets/${r.id}">${r.name}</a>` }, { label: '버전', render: (r) => `v${r.version}` },
      { label: '분류', key: 'category' }, { label: '단계', key: 'stage' }, { label: '케이스', cls: 'num', key: 'case_count' },
      { label: 'PII 의심', cls: 'num', render: (r) => (r.pii_cases ? badge('WARN', String(r.pii_cases)) : '0') },
      { label: '승인', render: (r) => badge(r.approval_status) }, { label: '담당', render: (r) => r.owner_name || '-' }, { label: '수정', render: (r) => fmtDate(r.updated_at) },
    ], rows, { empty: '데이터셋이 없습니다.' })}</div>`);
  box.querySelector('#add')?.addEventListener('click', async () => {
    const r = await formModal({ title: '데이터셋 생성', fields: [
      { name: 'name', label: '이름', required: true }, { name: 'category', label: '분류', type: 'select', options: opts(['LLM', 'RAG', 'AGENT', 'SECURITY']), value: 'RAG' },
      { name: 'stage', label: '단계', type: 'select', options: [{ value: 'DEV', label: '개발' }, { value: 'VALIDATION', label: '검증' }, { value: 'PROD', label: '운영' }] },
      { name: 'description', label: '설명', type: 'textarea' }], onSubmit: (v) => api.post(`/projects/${pid}/ai-datasets`, v) });
    if (r) ctx.go(`ai-datasets/${r.id}`);
  });
}

async function datasetDetail(view, did, ctx) {
  const d = await api.get(`/ai-datasets/${did}`);
  const draft = d.approval_status === 'DRAFT';
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>${d.name} v${d.version} ${badge(d.approval_status)}</h1><p>${d.category} · ${d.stage} · ${d.description || ''}</p></div>
    <div class="actions"><a class="btn" href="#/ai-datasets">목록</a>
      ${draft && ctx.can('ai.manage') ? html`<button class="btn" id="add">+ 케이스</button><button class="btn" id="import">가져오기(JSON/CSV)</button>` : ''}
      ${draft && ctx.can('ai.approve') ? html`<button class="btn primary" id="approve">승인</button>` : ''}
      ${!draft && ctx.can('ai.manage') ? html`<button class="btn" id="newver">새 버전 만들기</button>` : ''}
      <a class="btn" href="/api/v1/ai-datasets/${did}/export?format=promptfoo" download="dataset-${did}-promptfoo.json">Promptfoo tests 내보내기</a></div></div>
    <div class="card"><h3>버전</h3>${d.versions.map((v) => html`<a class="btn sm ${v.id === did ? 'primary' : ''}" href="#/ai-datasets/${v.id}">v${v.version} ${v.approval_status}</a> `)}</div>
    <div class="card"><h3>케이스 (${d.cases.length})</h3>${table([
      { label: 'ID', key: 'case_key' }, { label: '질문/입력', render: (c) => html`<span class="clip">${typeof c.input === 'string' ? c.input : JSON.stringify(c.input)}</span>` },
      { label: '기준 답변', render: (c) => html`<span class="clip">${c.expected_output || '-'}</span>` },
      { label: '근거 문서', render: (c) => c.expected_sources.join(', ') || '-' }, { label: '위험', render: (c) => badge(c.risk_level) },
      { label: '태그', render: (c) => c.tags.join(', ') || '-' }, { label: 'PII', render: (c) => (c.pii_flag ? badge('WARN', '의심') : '-') },
      { label: '', render: (c) => (draft && ctx.can('ai.manage') ? html`<button class="btn sm danger" data-del="${c.id}">삭제</button>` : '') },
    ], d.cases)}</div>`);
  const reload = () => datasetDetail(view, did, ctx);
  box.querySelector('#add')?.addEventListener('click', async () => {
    const r = await formModal({ title: '평가 케이스 추가', wide: true, fields: [
      { name: 'case_key', label: '케이스 ID', help: '비우면 자동' }, { name: 'risk_level', label: '위험도', type: 'select', options: opts(['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']), value: 'MEDIUM' },
      { name: 'input', label: '질문/입력', type: 'textarea', required: true }, { name: 'expected_output', label: '기준 답변', type: 'textarea' },
      { name: 'reference_context', label: '근거 문맥', type: 'textarea' }, { name: 'expected_sources', label: '기대 출처(쉼표 구분)', wide: true },
      { name: 'tags', label: '태그(쉼표 구분)', wide: true }], onSubmit: (v) => api.post(`/ai-datasets/${did}/cases`, v) });
    if (r) { if (r.pii_flagged) toast('개인정보 패턴이 의심됩니다. 확인 후 수정하세요.', 'warn'); reload(); }
  });
  box.querySelector('#import')?.addEventListener('click', async () => {
    const r = await formModal({ title: '케이스 가져오기', intro: html`<p class="notice">JSON 배열 [{case_key, input, expected_output, reference_context, expected_sources[], risk_level, tags[]}] 또는 같은 열 이름의 CSV</p>`,
      fields: [{ name: 'file', label: '파일', type: 'file', accept: '.json,.csv', required: true }],
      onSubmit: (v) => { const fd = new FormData(); fd.append('file', v.file[0]); return api.upload(`/ai-datasets/${did}/cases/import`, fd); } });
    if (r) { toast(`${r.created}건 등록${r.pii_flagged ? `, PII 의심 ${r.pii_flagged}건` : ''}`, r.pii_flagged ? 'warn' : 'ok'); reload(); }
  });
  box.querySelector('#approve')?.addEventListener('click', async () => {
    const pii = d.cases.filter((c) => c.pii_flag).length;
    const ok = await modal({ title: '데이터셋 승인', body: html`<p>승인 후에는 수정할 수 없습니다.${pii ? html` <strong>PII 의심 케이스 ${pii}건</strong>이 있습니다. 실제 개인정보가 아님을 확인한 경우에만 승인하세요.` : ''}</p>`,
      actions: [{ label: '취소' }, { label: '승인', primary: true, onClick: () => api.post(`/ai-datasets/${did}/approve`, { acknowledge_pii: pii > 0 }) }] });
    if (ok) reload();
  });
  box.querySelector('#newver')?.addEventListener('click', async () => {
    try { const r = await api.post(`/ai-datasets/${did}/new-version`); toast(`v${r.version} 초안을 만들었습니다.`); ctx.go(`ai-datasets/${r.id}`); } catch (e) { showError(e); }
  });
  on(box, '[data-del]', 'click', async (_e, b) => { if (await confirmDialog('케이스 삭제', '삭제할까요?', true)) { await api.del(`/ai-dataset-cases/${b.dataset.del}`); reload(); } });
}

// ---------- 평가 ----------
export async function renderEvaluations(view, parts, ctx) {
  if (parts[0] === 'compare') return compareView(view, ctx);
  if (parts[0]) return evaluationDetail(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const [rows, integrations, datasets] = await Promise.all([api.get(`/projects/${pid}/ai-evaluations`), api.get(`/projects/${pid}/integrations`), api.get(`/projects/${pid}/ai-datasets`)]);
  const runnable = integrations.filter((i) => i.result_kind === 'AI' && i.capabilities.includes('run') && i.enabled);
  const importable = integrations.filter((i) => i.result_kind === 'AI' && i.capabilities.includes('import') && i.enabled);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>LLM·RAG·Agent 평가</h1><p>점수는 평가셋·모델·프롬프트·평가 모델(Judge) 버전과 함께 보존됩니다. LLM-as-a-Judge 결과는 사람 검토 전까지 참고 결과입니다.</p></div>
    <div class="actions">${ctx.can('ai.execute') ? html`<button class="btn primary" id="run" ${runnable.length ? '' : 'disabled'}>평가 실행</button><button class="btn" id="imp" ${importable.length ? '' : 'disabled'}>결과 파일 가져오기</button>` : ''}
      <button class="btn" id="cmp" ${rows.length >= 2 ? '' : 'disabled'}>두 평가 비교</button></div></div>
    ${!runnable.length && !importable.length ? html`<div class="notice">AI 평가 도구(Promptfoo, DeepEval, Phoenix, 표준 JSON)를 <a href="#/integrations">통합 도구 관리</a>에서 먼저 연결하세요.</div>` : ''}
    <div class="card">${table([
      { label: '평가', render: (r) => html`<a href="#/ai-evaluations/${r.id}">#${r.id}</a>` }, { label: '도구', render: (r) => `${r.evaluator || ''} ${r.evaluator_version || ''}` },
      { label: '모델', render: (r) => r.model_name || r.model_provider || '-' }, { label: '프롬프트', render: (r) => r.prompt_version || '-' },
      { label: '데이터셋', render: (r) => (r.dataset_name ? `${r.dataset_name} v${r.dataset_version}` : '-') }, { label: '케이스', cls: 'num', key: 'cases' },
      { label: '주요 지표', render: (r) => html`<span class="small">${r.measurements.map((m) => `${m.metric_code} ${fmtNum(m.value)}`).join(' · ')}</span>` },
      { label: 'Judge', render: (r) => r.judge_model || '-' }, { label: '완료', render: (r) => fmtDate(r.completed_at) },
    ], rows, { empty: '평가 이력이 없습니다.' })}</div>`);
  const dsOpts = opts(datasets.map((d) => ({ value: d.id, label: `${d.name} v${d.version} (${d.approval_status})` })), 'value', 'label', '(지정 안 함)');
  const common = [{ name: 'dataset_id', label: '평가 데이터셋', type: 'select', options: dsOpts }, { name: 'model_name', label: '대상 모델명' }, { name: 'prompt_version', label: '프롬프트 버전' }];
  const toBody = (v) => ({ ...v, dataset_id: v.dataset_id ? Number(v.dataset_id) : null });
  box.querySelector('#run')?.addEventListener('click', async () => {
    const r = await formModal({ title: 'AI 평가 실행', fields: [{ name: 'integration_id', label: '평가 도구', type: 'select', options: runnable.map((i) => ({ value: i.id, label: i.display_name })) }, ...common],
      onSubmit: (v) => api.post('/ai-evaluations', { ...toBody(v), integration_id: Number(v.integration_id) }) });
    if (r) { toast(`작업 #${r.id} 등록 (${r.status})`, r.status === 'NOT_CONFIGURED' ? 'warn' : 'ok'); ctx.go(`jobs/${r.id}`); }
  });
  box.querySelector('#imp')?.addEventListener('click', async () => {
    const r = await formModal({ title: '평가 결과 가져오기', fields: [{ name: 'integration_id', label: '도구', type: 'select', options: importable.map((i) => ({ value: i.id, label: i.display_name })) }, ...common,
      { name: 'files', label: '결과 파일(JSON)', type: 'file', accept: '.json', required: true, multiple: true }],
    onSubmit: (v) => {
      const fd = new FormData();
      Array.from(v.files).forEach((f) => fd.append('files', f));
      ['dataset_id', 'model_name', 'prompt_version'].forEach((k) => { if (v[k]) fd.append(k, v[k]); });
      return api.upload(`/integrations/${v.integration_id}/import`, fd);
    } });
    if (r) { toast(`작업 #${r.id} 등록`); ctx.go(`jobs/${r.id}`); }
  });
  box.querySelector('#cmp')?.addEventListener('click', async () => {
    const o = rows.map((r) => ({ value: r.id, label: `#${r.id} ${r.model_name || ''} ${r.prompt_version || ''} ${r.dataset_name ? r.dataset_name + ' v' + r.dataset_version : ''}` }));
    const r = await formModal({ title: '평가 비교', fields: [{ name: 'a', label: '기준(A)', type: 'select', options: o, value: rows[1]?.id }, { name: 'b', label: '비교(B)', type: 'select', options: o, value: rows[0]?.id }],
      submitLabel: '비교', onSubmit: async (v) => v });
    if (r) { sessionStorage.setItem('axqa.compare', JSON.stringify(r)); ctx.go('ai-evaluations/compare'); }
  });
}

async function evaluationDetail(view, eid, ctx) {
  const [e, results] = await Promise.all([api.get(`/ai-evaluations/${eid}`), api.get(`/ai-evaluations/${eid}/results`)]);
  const box = fresh(view);
  const byCase = {};
  results.forEach((r) => { (byCase[r.case_key] ||= []).push(r); });
  mount(box, html`<div class="page-head"><div><h1>AI 평가 #${e.id}</h1><p>${e.evaluator} ${e.evaluator_version || ''} · 모델 ${e.model_name || e.model_provider || '-'} · 프롬프트 ${e.prompt_version || '-'} · Judge ${e.judge_model || '없음'} · ${fmtDate(e.completed_at)}</p></div>
    <div class="actions"><a class="btn" href="#/ai-evaluations">목록</a>${e.job_id ? html`<a class="btn" href="#/jobs/${e.job_id}">작업 #${e.job_id}</a>` : ''}${e.raw_result_ref ? html`<a class="btn" href="/api/v1/evidence/${e.raw_result_ref}/download">원본 결과</a>` : ''}</div></div>
    <div class="grid-2"><div class="card"><h3>지표 요약</h3>${table([
      { label: '지표', key: 'metric_code' }, { label: '방식', render: (m) => (m.scoring_method === 'LLM_JUDGE' ? badge('INFO', 'LLM Judge') : badge('muted', m.scoring_method || '-')) },
      { label: '표본', cls: 'num', key: 'n' }, { label: '평균 점수', cls: 'num', render: (m) => fmtNum(m.avg_score, 3) },
      { label: '통과/실패', cls: 'num', render: (m) => `${m.passed ?? 0}/${m.failed ?? 0}` }], e.metrics)}
      <p class="sub">표본 수가 적으면 점수 신뢰도가 낮습니다(n &lt; 30 이면 참고용).</p></div>
    <div class="card"><h3>플랫폼 측정값(점수 계산 반영)</h3>${table([{ label: '지표', key: 'metric_code' }, { label: '값', cls: 'num', render: (m) => fmtNum(m.value, 2) },
      { label: '분자/분모', cls: 'num', render: (m) => (m.denominator ? `${fmtNum(m.numerator, 2)}/${fmtNum(m.denominator, 0)}` : '-') }, { label: '산식', render: (m) => html`<span class="small">${m.formula}</span>` }], e.measurements)}</div></div>
    <div class="card"><h3>케이스별 결과 (${Object.keys(byCase).length})</h3>${table([
      { label: '케이스', key: 'case' }, { label: '판정', render: (c) => badge(c.ok ? 'PASS' : 'FAIL') },
      { label: '지표', render: (c) => html`${c.items.map((r) => html`<div class="small">${r.metric_code}: ${fmtNum(r.score, 3)}${r.threshold !== null ? ` / 기준 ${fmtNum(r.threshold, 2)}` : ''} ${r.passed === 0 ? badge('FAIL') : ''}</div>`)}` },
      { label: '상세', render: (c) => html`<details><summary>입력·답변·사유</summary>
        <p><strong>입력</strong></p><pre>${c.items[0].input_text || '-'}</pre><p><strong>실제 답변</strong></p><pre>${c.items[0].actual_output || '-'}</pre>
        ${c.items[0].expected_output ? html`<p><strong>기준 답변</strong></p><pre>${c.items[0].expected_output}</pre>` : ''}
        ${c.items.filter((r) => r.reason).map((r) => html`<p class="small"><strong>${r.metric_code}</strong>: ${r.reason}</p>`)}
        ${c.items[0].trace_ref ? html`<p><a href="${c.items[0].trace_ref}" target="_blank" rel="noopener">Trace 보기</a></p>` : ''}</details>` },
    ], Object.entries(byCase).map(([k, items]) => ({ case: k, items, ok: items.every((r) => r.passed !== 0) })))}</div>`);
}

async function compareView(view, ctx) {
  let sel;
  try { sel = JSON.parse(sessionStorage.getItem('axqa.compare') || 'null'); } catch { sel = null; }
  if (!sel) { ctx.go('ai-evaluations'); return; }
  const c = await api.get(`/ai-evaluations/compare${qs(sel)}`);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>평가 비교 #${c.a.id} → #${c.b.id}</h1></div><div class="actions"><a class="btn" href="#/ai-evaluations">목록</a></div></div>
    ${c.note ? html`<div class="notice warn">${c.note}</div>` : ''}
    <div class="card">${table([{ label: '항목', key: 'k' }, { label: 'A', key: 'a' }, { label: 'B', key: 'b' }],
      ['model_name', 'model_version', 'prompt_version', 'evaluator', 'evaluator_version', 'judge_model', 'dataset_version', 'completed_at'].map((k) => ({ k, a: c.a[k] ?? '-', b: c.b[k] ?? '-' })))}</div>
    <div class="grid-2"><div class="card"><h3>지표 평균 변화</h3>${table([
      { label: '지표', key: 'metric_code' }, { label: 'A', cls: 'num', render: (r) => fmtNum(r.a, 3) }, { label: 'B', cls: 'num', render: (r) => fmtNum(r.b, 3) },
      { label: '변화', cls: 'num', render: (r) => (r.delta === null ? '-' : html`<span class="${r.delta >= 0 ? 'diff-pos' : 'diff-neg'}">${r.delta >= 0 ? '+' : ''}${fmtNum(r.delta, 3)}</span>`) },
      { label: '표본 A/B', cls: 'num', render: (r) => `${r.n_a ?? '-'}/${r.n_b ?? '-'}` }], c.metrics)}
      <p class="sub">점수가 높을수록 좋은 지표와 낮을수록 좋은 지표(환각·유해성)를 구분해 해석하세요.</p></div>
    <div class="card"><h3>판정이 바뀐 케이스 (${c.changed_cases.length})</h3>${table([{ label: '케이스', key: 'case_key' },
      { label: 'A', render: (r) => (r.a === undefined || r.a === null ? '-' : badge(r.a ? 'PASS' : 'FAIL')) }, { label: 'B', render: (r) => (r.b === undefined || r.b === null ? '-' : badge(r.b ? 'PASS' : 'FAIL')) }], c.changed_cases, { empty: '변화 없음' })}</div></div>`);
}

// ---------- Copilot ----------
export async function renderCopilot(view, _parts, ctx) {
  const pid = ctx.project.id;
  const rows = await api.get(`/projects/${pid}/suggestions`);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>AI Copilot 제안</h1><p>AI 결과는 사람이 검토하기 전까지 '제안'입니다. 결함 종료·심각도 확정·배포 승인은 AI 가 수행하지 않습니다.</p></div>
    <div class="actions">${ctx.can('copilot.use') ? html`<button class="btn primary" id="report">보고서 요약 초안</button><button class="btn" data-run="metric-change">지표 변화 설명</button><button class="btn" data-run="risk-review">품질 위험·누락 점검</button>` : ''}</div></div>
    <div class="notice">요청 위치: 요구사항(테스트 케이스 초안), 테스트 케이스(테스트 데이터 후보), 테스트 결과(실패 분석), 결함 상세(원인·분류·유사 결함), 이 화면(보고서 요약·지표 변화 설명·위험 점검). 지표 변화 설명은 대시보드 스냅샷 2개 이상이 필요합니다. LLM 설정은 시스템 관리 &gt; AI·시스템 설정, 프로젝트 사용 여부는 프로젝트 상세에서 지정합니다.</div>
    <div class="card">${table([
      { label: 'ID', render: (s) => html`<a href="#" data-open="${s.id}">#${s.id}</a>` }, { label: '유형', key: 'suggestion_type' },
      { label: '대상', render: (s) => `${s.entity_type || '-'} ${s.entity_id || ''}` }, { label: '상태', render: (s) => badge(s.status) },
      { label: '모델', render: (s) => s.model_name || '-' }, { label: '마스킹', cls: 'num', key: 'masked_items' },
    { label: '토큰(입/출)', cls: 'num', render: (s) => (s.tokens_in == null ? '-' : `${s.tokens_in}/${s.tokens_out ?? 0}`) }, { label: '생성', render: (s) => fmtDate(s.created_at) },
    ], rows, { empty: '제안 이력이 없습니다.' })}</div>`);
  on(box, '[data-open]', 'click', async (e, a) => { e.preventDefault(); await suggestionView(rows.find((s) => s.id === Number(a.dataset.open)), ctx); renderCopilot(view, _parts, ctx); });
  on(box, '[data-run]', 'click', async (_e, b) => {
    b.disabled = true;
    try { await suggestionView(await api.post(`/copilot/${b.dataset.run}`, { project_id: pid }), ctx); renderCopilot(view, _parts, ctx); } catch (err) { showError(err); } finally { b.disabled = false; }
  });
  box.querySelector('#report')?.addEventListener('click', async (e) => {
    e.target.disabled = true;
    try { await suggestionView(await api.post('/copilot/report-draft', { project_id: pid }), ctx); renderCopilot(view, _parts, ctx); } catch (err) { showError(err); } finally { e.target.disabled = false; }
  });
}

function listBlock(title, items) {
  if (!items || !items.length) return '';
  return html`<h4>${title}</h4><ul class="list-plain">${(Array.isArray(items) ? items : [items]).map((i) => html`<li>${typeof i === 'object' ? JSON.stringify(i) : i}</li>`)}</ul>`;
}

const RISK_LABELS = {
  mandatory_not_measured: '필수 지표 미측정', failed_metrics: '기준 미달 지표', requirements_without_tests: '테스트 없는 요구사항',
  open_critical_defects: '미해결 Critical 결함', integrations_not_connected: '연결 안 된 도구', unapproved_datasets: '미승인 평가 데이터셋',
};

export async function suggestionView(s, ctx) {
  const c = s.content || {};
  const canReview = ctx.can('copilot.review') && s.status === 'PROPOSED';
  let suites = [];
  if (s.suggestion_type === 'TEST_CASE_DRAFT' && canReview) suites = await api.get(`/projects/${ctx.project.id}/test-suites`);
  const body = html`
    ${s.status === 'ERROR' ? html`<div class="notice bad">${s.error_message}</div>` : html`<div class="notice">AI 제안(검토 전 참고용) · 모델 ${s.model_name || '-'} · 프롬프트 ${s.prompt_version} · 마스킹 ${s.masked_items}건</div>`}
    ${c.summary || c.headline ? html`<p><strong>${c.summary || c.headline}</strong></p>` : ''}
    ${s.tokens_in != null ? html`<p class="small muted">토큰 입력 ${s.tokens_in} · 출력 ${s.tokens_out ?? 0}${s.cost ? ` · 비용 ${s.cost}` : ''}</p>` : ''}
    ${c.defect_type ? html`<p>분류: ${c.defect_type} · 제안 심각도: ${badge(c.suggested_severity)} <span class="small muted">${c.severity_reason || ''}</span></p>` : ''}
    ${listBlock('원인 후보', c.likely_causes || c.root_cause_candidates)}${listBlock('확인할 항목', c.next_checks)}${listBlock('조치 제안', c.fix_suggestions)}
    ${listBlock('주요 내용', c.highlights)}${listBlock('위험', (c.risks || []).filter((x) => typeof x !== 'object'))}${listBlock('권장 조치', c.recommended_actions)}
    ${c.data_sets?.length ? html`<h4>테스트 데이터 후보 (${c.data_sets.length})</h4>${table([{ label: '분류', key: 'category' },
      { label: '값', render: (d) => html`<span class="mono small">${JSON.stringify(d.values ?? {})}</span>` }, { label: '기대 결과', render: (d) => d.expected || '-' }, { label: '이유', render: (d) => d.reason || '-' }], c.data_sets)}
      <p class="small muted">실제 개인정보는 사용하지 마세요. 필요하면 케이스 수정에서 입력 데이터로 옮겨 적습니다.</p>` : ''}
    ${c.changes ? html`<h4>지표 변화 ${c.total_before != null ? `(종합 ${c.total_before} → ${c.total_after})` : ''}</h4>${c.comparable === false ? html`<p class="notice warn">두 스냅샷의 정책 버전이 달라 직접 비교에 주의하세요.</p>` : ''}
      ${table([{ label: '지표', key: 'metric' }, { label: '이전', cls: 'num', render: (x) => x.before ?? 'N/A' }, { label: '현재', cls: 'num', render: (x) => x.after ?? 'N/A' },
        { label: '판정', render: (x) => html`${badge(x.status_before || 'N/A')} → ${badge(x.status_after || 'N/A')}` }, { label: '출처 도구', render: (x) => (x.tools || []).join(', ') || '-' }], c.changes, { empty: '변화 없음' })}` : ''}
    ${c.explanations?.length ? html`<h4>가능한 원인(AI)</h4>${table([{ label: '지표', key: 'metric' }, { label: '원인 후보', render: (x) => (x.possible_causes || []).join(' / ') }, { label: '확인할 것', render: (x) => x.check || '-' }], c.explanations)}` : ''}
    ${c.checks ? html`<h4>규칙 기반 점검</h4><dl class="kv">${Object.entries(RISK_LABELS).map(([k, l]) => html`<dt>${l}</dt><dd>${(c.checks[k] || []).length ? (c.checks[k] || []).join(', ') : '없음'}</dd>`)}</dl>` : ''}
    ${(c.risks || []).some((x) => typeof x === 'object') ? html`<h4>위험 우선순위(AI)</h4>${table([{ label: '항목', key: 'item' }, { label: '우선순위', render: (x) => badge(x.priority === 'HIGH' ? 'FAIL' : x.priority === 'MEDIUM' ? 'WARN' : 'INFO', x.priority) },
      { label: '이유', render: (x) => x.reason || '-' }, { label: '조치', render: (x) => x.action || '-' }], c.risks.filter((x) => typeof x === 'object'))}` : ''}
    ${c.similar_defects?.length ? html`<h4>유사 결함(텍스트 유사도)</h4>${table([{ label: '결함', render: (d) => html`<a href="#/defects/${d.id}">${d.defect_key}</a> ${d.title}` }, { label: '상태', render: (d) => badge(d.status) }, { label: '유사도', cls: 'num', key: 'similarity' }, { label: '원인', render: (d) => d.root_cause || '-' }], c.similar_defects)}` : ''}
    ${c.cases?.length ? html`<h4>테스트 케이스 초안 (${c.cases.length})</h4>${c.cases.map((tc, i) => html`<div class="card"><label class="check"><input type="checkbox" name="pick_${i}" checked> <strong>${tc.title}</strong> ${badge(tc.priority || 'MEDIUM')}</label>
      <p class="small">사전조건: ${tc.precondition || '-'}<br>절차: ${(tc.steps || []).join(' → ')}<br>입력: ${tc.input_data || '-'}<br>기대결과: ${tc.expected_result || '-'}</p></div>`)}
      ${canReview ? html`<div class="field"><label>등록할 스위트</label><select name="suite_id">${suites.map((x) => html`<option value="${x.id}">${x.name}</option>`)}</select></div>` : ''}` : ''}
    ${c.raw_text ? html`<pre>${c.raw_text}</pre>` : ''}
    <p class="small muted">근거: ${(s.sources || []).map((x) => `${x.type}#${x.id ?? ''}`).join(', ')}</p>`;
  const actions = [{ label: '닫기' }];
  if (canReview) {
    actions.push({ label: '반려', danger: true, onClick: () => api.post(`/suggestions/${s.id}/review`, { accept: false }) });
    actions.push({ label: s.suggestion_type === 'TEST_CASE_DRAFT' ? '선택 케이스 등록(승인)' : '검토 완료(승인)', primary: true, onClick: async (root) => {
      const payload = { accept: true };
      if (s.suggestion_type === 'TEST_CASE_DRAFT') {
        payload.suite_id = Number(root.querySelector('[name=suite_id]')?.value) || null;
        payload.indexes = (c.cases || []).map((_, i) => i).filter((i) => root.querySelector(`[name=pick_${i}]`)?.checked);
      }
      const r = await api.post(`/suggestions/${s.id}/review`, payload);
      toast(r.created_test_case_ids?.length ? `테스트 케이스 ${r.created_test_case_ids.length}건을 등록했습니다.` : '검토를 기록했습니다.');
    } });
  }
  return modal({ title: `AI 제안 #${s.id} — ${s.suggestion_type}`, body, actions, wide: true });
}
