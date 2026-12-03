// 통합 도구 관리·작업 모니터(명세 4.5, 4.6, 10.2 도구 관리 화면)
import { api, qs } from '../lib/api.js';
import { badge, confirmDialog, fmtBytes, fmtDate, formModal, fresh, html, modal, mount, on, opts, pager, showError, table, toast } from '../lib/ui.js';

const CAP_LABEL = { connection_test: '연결 테스트', run: '실행', collect: 'API 수집', import: '결과 가져오기' };

export async function renderIntegrations(view, parts, ctx) {
  const pid = ctx.project.id;
  const [rows, types, envs, suites, datasets] = await Promise.all([
    api.get(`/projects/${pid}/integrations`), api.get('/integration-types'), api.get(`/projects/${pid}/environments`),
    api.get(`/projects/${pid}/test-suites`), api.get(`/projects/${pid}/ai-datasets`)]);
  const typeOf = Object.fromEntries(types.map((t) => [t.tool_type, t]));
  const canManage = ctx.can('integration.manage');
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>통합 도구 관리</h1><p>외부 도구는 재개발하지 않고 CLI·API·결과 파일로 연계합니다. 미설정·미실행 상태는 성공으로 표시하지 않습니다.</p></div>
    <div class="actions">${canManage ? html`<button class="btn primary" id="add">+ 도구 연결</button>` : ''}</div></div>
    <div class="card">${table([
      { label: '도구', render: (r) => html`<strong>${r.display_name}</strong><br><span class="small muted">${r.tool_display_name}</span>` },
      { label: '연결 상태', render: (r) => html`${badge(r.connection_status)}${r.last_error ? html`<br><span class="small muted clip">${r.last_error}</span>` : ''}` },
      { label: '버전', render: (r) => r.tool_version || '-' }, { label: '지원 기능', render: (r) => html`<span class="small">${r.capabilities.map((c) => CAP_LABEL[c]).join(', ')}</span>` },
      { label: '마지막 확인', render: (r) => fmtDate(r.last_checked_at) }, { label: '마지막 성공 수집', render: (r) => fmtDate(r.last_success_run_at) },
      { label: '최근 작업', render: (r) => (r.last_job ? html`<a href="#/jobs/${r.last_job.id}">#${r.last_job.id}</a> ${badge(r.last_job.status)}` : '-') },
      { label: '', render: (r) => html`<div class="actions">
        ${canManage && r.capabilities.includes('connection_test') ? html`<button class="btn sm" data-test="${r.id}">연결 테스트</button>` : ''}
        ${r.capabilities.includes('run') ? html`<button class="btn sm primary" data-run="${r.id}" ${r.enabled ? '' : 'disabled'}>실행</button>` : ''}
        ${r.capabilities.includes('collect') ? html`<button class="btn sm primary" data-collect="${r.id}" ${r.enabled ? '' : 'disabled'}>수집</button>` : ''}
        ${r.capabilities.includes('import') ? html`<button class="btn sm" data-import="${r.id}" ${r.enabled ? '' : 'disabled'}>결과 가져오기</button>` : ''}
        ${canManage ? html`<button class="btn sm" data-edit="${r.id}">설정</button><button class="btn sm" data-toggle="${r.id}">${r.enabled ? '비활성화' : '활성화'}</button>` : ''}</div>` },
    ], rows, { empty: '연결된 도구가 없습니다. [+ 도구 연결]로 추가하세요.' })}</div>
    <div class="card"><h3>지원 도구와 연계 방식</h3>${table([
      { label: '도구', key: 'display_name' }, { label: '영역', key: 'category' }, { label: '연계 기능', render: (t) => t.capabilities.map((c) => CAP_LABEL[c]).join(', ') },
      { label: '라이선스·비고', render: (t) => html`<span class="small">${t.license_note}</span>` },
      { label: '설명', render: (t) => html`<span class="small">${t.description}</span>${t.docs_url ? html` <a class="small" href="${t.docs_url}" target="_blank" rel="noopener">공식 문서</a>` : ''}` }], types)}</div>`);

  const reload = () => renderIntegrations(view, parts, ctx);
  const configFields = (type, row = {}) => {
    const cfg = row.config || {};
    const f = [{ name: 'display_name', label: '표시 이름', value: row.display_name || type.display_name, required: true }];
    if (type.needs_endpoint) f.push({ name: 'endpoint', label: 'Base URL', type: 'url', value: row.endpoint, required: true, placeholder: 'http://sonarqube.internal:9000' });
    f.push({ name: 'environment_id', label: '대상 환경', type: 'select', options: opts(envs.map((e) => ({ value: e.id, label: `${e.name} (${e.environment_type})` })), 'value', 'label', '(지정 안 함)'), value: row.environment_id });
    type.config_fields.forEach((c) => {
      if (c.type === 'secret') f.push({ name: '__secret', label: `${c.label}${row.has_secret ? ' (저장됨 — 바꿀 때만 입력)' : ''}`, type: 'password', help: '암호화 저장되며 다시 표시되지 않습니다.' });
      else if (c.type === 'select') f.push({ name: `cfg_${c.name}`, label: c.label, type: 'select', options: opts(c.options), value: cfg[c.name] ?? c.default, help: c.help });
      else f.push({ name: `cfg_${c.name}`, label: c.label, type: c.type === 'number' ? 'number' : 'text', value: cfg[c.name] ?? c.default ?? '', required: c.required, help: c.help });
    });
    f.push({ name: 'license_note', label: '버전·라이선스 메모', type: 'textarea', rows: 2, value: row.license_note || type.license_note });
    return f;
  };
  const toBody = (type, v) => {
    const config = {};
    type.config_fields.forEach((c) => { if (c.type !== 'secret' && v[`cfg_${c.name}`] !== null && v[`cfg_${c.name}`] !== undefined) config[c.name] = v[`cfg_${c.name}`]; });
    const body = { display_name: v.display_name, endpoint: v.endpoint || null, environment_id: v.environment_id ? Number(v.environment_id) : null, license_note: v.license_note, config };
    if (v.__secret) body.secret = v.__secret;
    return body;
  };
  box.querySelector('#add')?.addEventListener('click', async () => {
    const chosen = await formModal({ title: '연결할 도구 선택', submitLabel: '다음', fields: [{ name: 'tool_type', label: '도구', type: 'select', options: types.map((t) => ({ value: t.tool_type, label: `${t.display_name} — ${t.category}` })) }], onSubmit: async (v) => v });
    if (!chosen) return;
    const type = typeOf[chosen.tool_type];
    const r = await formModal({ title: `${type.display_name} 연결`, wide: true, intro: html`<p class="notice">${type.description}<br>라이선스: ${type.license_note}</p>`,
      fields: configFields(type), onSubmit: (v) => api.post(`/projects/${pid}/integrations`, { tool_type: type.tool_type, ...toBody(type, v) }) });
    if (r) { toast('연결 정보를 저장했습니다. 연결 테스트를 실행하세요.'); reload(); }
  });
  on(box, '[data-edit]', 'click', async (_e, b) => {
    const row = rows.find((r) => r.id === Number(b.dataset.edit));
    const type = typeOf[row.tool_type];
    const extra = type.tool_type === 'SONARQUBE' ? html`<p class="notice">Webhook URL: <code>${location.origin}/api/v1/webhooks/sonarqube/${row.id}</code> (Webhook 비밀값 설정 필요)</p>` : '';
    if (await formModal({ title: `${row.display_name} 설정`, wide: true, intro: extra, fields: configFields(type, row), onSubmit: (v) => api.put(`/integrations/${row.id}`, toBody(type, v)) })) reload();
  });
  on(box, '[data-toggle]', 'click', async (_e, b) => {
    const row = rows.find((r) => r.id === Number(b.dataset.toggle));
    if (row.enabled && !(await confirmDialog('비활성화', '비활성화하면 실행·수집이 차단됩니다.'))) return;
    await api.post(`/integrations/${row.id}/${row.enabled ? 'disable' : 'enable'}`); reload();
  });
  on(box, '[data-test]', 'click', async (_e, b) => {
    b.disabled = true;
    try { const r = await api.post(`/integrations/${b.dataset.test}/test-connection`); toast(`${r.status}: ${r.message}`, r.status === 'CONNECTED' ? 'ok' : 'bad'); reload(); } catch (e) { showError(e); b.disabled = false; }
  });
  const runOpts = (row) => {
    const f = [{ name: 'environment_id', label: '대상 환경', type: 'select', options: opts(envs.map((e) => ({ value: e.id, label: `${e.name} (${e.environment_type})` })), 'value', 'label', '(연계 기본값)'), value: row.environment_id }];
    if (row.result_kind === 'TEST') f.push({ name: 'suite_id', label: '결과를 넣을 스위트', type: 'select', options: opts(suites.map((s) => ({ value: s.id, label: s.name })), 'value', 'label', '(연계 스위트 자동)') });
    if (row.result_kind === 'AI') f.push({ name: 'dataset_id', label: '평가 데이터셋', type: 'select', options: opts(datasets.map((d) => ({ value: d.id, label: `${d.name} v${d.version}` })), 'value', 'label', '(지정 안 함)') },
      { name: 'model_name', label: '대상 모델명' }, { name: 'prompt_version', label: '프롬프트 버전' });
    f.push({ name: 'commit_sha', label: '빌드/커밋(선택)' }, { name: 'max_retries', label: '실패 시 재시도 횟수', type: 'number', value: 0 });
    return f;
  };
  const numOrNull = (v) => (v ? Number(v) : null);
  const submit = async (row, kind) => {
    const r = await formModal({ title: `${row.display_name} ${kind === 'run' ? '실행' : 'API 수집'}`, fields: runOpts(row), submitLabel: '작업 등록',
      onSubmit: (v) => api.post(`/integrations/${row.id}/${kind}`, { ...v, environment_id: numOrNull(v.environment_id), suite_id: numOrNull(v.suite_id), dataset_id: numOrNull(v.dataset_id), idempotency_key: `${kind}-${row.id}-${Date.now()}` }) });
    if (r) { toast(`작업 #${r.id} ${r.status}${r.error_message ? `: ${r.error_message}` : ''}`, r.status === 'NOT_CONFIGURED' ? 'warn' : 'ok'); ctx.go(`jobs/${r.id}`); }
  };
  on(box, '[data-run]', 'click', (_e, b) => submit(rows.find((r) => r.id === Number(b.dataset.run)), 'run'));
  on(box, '[data-collect]', 'click', (_e, b) => submit(rows.find((r) => r.id === Number(b.dataset.collect)), 'collect'));
  on(box, '[data-import]', 'click', async (_e, b) => {
    const row = rows.find((r) => r.id === Number(b.dataset.import));
    const type = typeOf[row.tool_type];
    const r = await formModal({ title: `${row.display_name} 결과 파일 가져오기`, fields: [...runOpts(row).filter((f) => f.name !== 'max_retries'),
      { name: 'files', label: `결과 파일 (${type.import_extensions.join(', ')})`, type: 'file', multiple: true, accept: type.import_extensions.join(','), required: true }],
    onSubmit: (v) => {
      const fd = new FormData();
      Array.from(v.files).forEach((f) => fd.append('files', f));
      Object.entries(v).forEach(([k, val]) => { if (k !== 'files' && val !== null && val !== '') fd.append(k, val); });
      return api.upload(`/integrations/${row.id}/import`, fd);
    } });
    if (r) { toast(`작업 #${r.id} 등록`); ctx.go(`jobs/${r.id}`); }
  });
}

// ---------- 작업 모니터 ----------
export async function renderJobs(view, parts, ctx) {
  if (parts[0]) return jobDetail(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const host = fresh(view);
  const filter = { status: '' };
  async function draw(page = 1) {
    const data = await api.get(`/jobs${qs({ project_id: pid, page, size: 30, ...filter })}`);
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>작업(Job) 모니터</h1><p>모든 실행은 상관 ID·재시도·시간 제한과 함께 기록됩니다.</p></div>
      <div class="actions"><select id="fs">${opts(['QUEUED', 'SCHEDULED', 'RUNNING', 'COLLECTING', 'SUCCEEDED', 'PARTIAL', 'FAILED', 'TIMEOUT', 'CANCELLED', 'NOT_CONFIGURED'], 'value', 'label', '전체 상태').map((o) => html`<option value="${o.value}" ${o.value === filter.status ? 'selected' : ''}>${o.label}</option>`)}</select>
      <button class="btn" id="refresh">새로고침</button></div></div>
      <div class="card">${table([
        { label: 'ID', render: (r) => html`<a href="#/jobs/${r.id}">#${r.id}</a>` }, { label: '유형', key: 'job_type' }, { label: '도구', render: (r) => r.integration_name || '-' },
        { label: '상태', render: (r) => badge(r.status) }, { label: '요청자', render: (r) => r.created_by_name || '시스템' }, { label: '등록', render: (r) => fmtDate(r.created_at) },
        { label: '완료', render: (r) => fmtDate(r.completed_at) }, { label: '재시도', cls: 'num', render: (r) => `${r.retry_count}/${r.max_retries}` },
        { label: '오류', render: (r) => html`<span class="small clip">${r.error_message || ''}</span>` },
      ], data.items, { empty: '작업이 없습니다.' })}${pager(data, draw)}</div>`);
    box.querySelector('#fs').addEventListener('change', (e) => { filter.status = e.target.value; draw(); });
    box.querySelector('#refresh').addEventListener('click', () => draw(page));
  }
  await draw();
}

async function jobDetail(view, jid, ctx) {
  const host = fresh(view);
  let timer = null;
  async function draw() {
    if (!document.body.contains(host)) return;
    const j = await api.get(`/jobs/${jid}`);
    const box = fresh(host);
    const running = ['QUEUED', 'SCHEDULED', 'RUNNING', 'COLLECTING'].includes(j.status);
    const r = j.result || {};
    mount(box, html`<div class="page-head"><div><h1>작업 #${j.id} ${badge(j.status)}</h1><p>${j.job_type} · ${j.integration ? `${j.integration.display_name}` : ''} · 상관 ID <span class="mono">${j.correlation_id}</span></p></div>
      <div class="actions"><a class="btn" href="#/jobs">목록</a>
        ${ctx.can('job.manage') && running ? html`<button class="btn danger" id="cancel">취소</button>` : ''}
        ${ctx.can('job.manage') && ['FAILED', 'TIMEOUT', 'CANCELLED', 'NOT_CONFIGURED', 'PARTIAL'].includes(j.status) ? html`<button class="btn" id="retry">재실행</button>` : ''}</div></div>
      ${j.error_message ? html`<div class="notice ${j.status === 'NOT_CONFIGURED' ? 'warn' : 'bad'}">${j.error_message}</div>` : ''}
      ${running ? html`<div class="notice">진행 중… 5초마다 자동 갱신됩니다.</div>` : ''}
      <div class="grid-2"><div class="card"><h3>실행 정보</h3><dl class="kv">
        <dt>등록</dt><dd>${fmtDate(j.created_at)}</dd><dt>시작</dt><dd>${fmtDate(j.started_at)}</dd><dt>완료</dt><dd>${fmtDate(j.completed_at)}</dd>
        <dt>재시도</dt><dd>${j.retry_count}/${j.max_retries}</dd><dt>시간 제한</dt><dd>${j.timeout_sec}초</dd>
        <dt>종료 코드</dt><dd>${r.exit_code ?? '-'}</dd><dt>소요</dt><dd>${r.duration_sec ? `${r.duration_sec}초` : '-'}</dd>
        <dt>결과 연결</dt><dd>${r.test_run_id ? html`<a href="#/runs/${r.test_run_id}">테스트 실행 #${r.test_run_id}</a>` : ''}${r.evaluation_id ? html`<a href="#/ai-evaluations/${r.evaluation_id}">AI 평가 #${r.evaluation_id}</a>` : ''}${r.findings !== undefined ? html`보안 점검 ${r.findings}건(신규 High↑ ${r.new_high_or_critical}, 자동 해결 ${r.auto_resolved})` : ''}${r.report_id ? html`<a href="#/reports">보고서 #${r.report_id}</a>` : ''}${!r.test_run_id && !r.evaluation_id && r.findings === undefined && !r.report_id ? '-' : ''}</dd>
        <dt>측정값</dt><dd>${r.measurements ?? '-'}건</dd></dl>
        ${r.warnings?.length ? html`<div class="notice warn">${r.warnings.join(' / ')}</div>` : ''}
        ${r.summary ? html`<details><summary>도구 요약</summary><pre>${JSON.stringify(r.summary, null, 2)}</pre></details>` : ''}</div>
      <div class="card"><h3>원본 결과·로그(증적)</h3>${table([
        { label: '파일', render: (e) => html`<a href="/api/v1/evidence/${e.id}/download">${e.file_name}</a>` }, { label: '원본', render: (e) => (e.is_raw ? '원본' : '가공') },
        { label: '크기', cls: 'num', render: (e) => fmtBytes(e.file_size) }, { label: 'SHA-256', render: (e) => html`<span class="mono small">${e.sha256.slice(0, 20)}…</span>` }], j.evidence)}
        ${j.log_evidence_id ? html`<button class="btn sm" id="log">실행 로그 보기</button>` : ''}</div></div>`);
    box.querySelector('#cancel')?.addEventListener('click', async () => { try { await api.post(`/jobs/${jid}/cancel`); draw(); } catch (e) { showError(e); } });
    box.querySelector('#retry')?.addEventListener('click', async () => { try { const n = await api.post(`/jobs/${jid}/retry`); toast(`작업 #${n.id} 등록`); ctx.go(`jobs/${n.id}`); } catch (e) { showError(e); } });
    box.querySelector('#log')?.addEventListener('click', async () => { const l = await api.get(`/jobs/${jid}/log`); modal({ title: `작업 #${jid} 실행 로그`, wide: true, body: html`<pre>${l.log || '(없음)'}</pre>`, actions: [{ label: '닫기' }] }); });
    clearTimeout(timer);
    if (running) timer = setTimeout(() => draw().catch(() => {}), 5000);
  }
  await draw();
}
