// 결함 및 조치(명세 4.8)
import { api, qs } from '../lib/api.js';
import { badge, fmtDate, formModal, fresh, html, mount, opts, pager, showError, table, toast } from '../lib/ui.js';
import { suggestionView } from './ai.js';

const SEV = opts(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']);
const STATUS_LABEL = { OPEN: '등록', ASSIGNED: '배정', IN_PROGRESS: '조치 중', FIXED: '수정 완료', RE_TEST: '재검증', VERIFIED: '검증 완료', REJECTED: '반려', CLOSED: '종료' };

export async function render(view, parts, ctx) {
  if (parts[0]) return detail(view, Number(parts[0]), ctx);
  const pid = ctx.project.id;
  const [members, envs] = await Promise.all([api.get(`/projects/${pid}/members`), api.get(`/projects/${pid}/environments`)]);
  const filter = { open: '1', severity: '', q: '' };
  const host = fresh(view);
  async function draw(page = 1) {
    const data = await api.get(`/projects/${pid}/defects${qs({ ...filter, page, size: 30 })}`);
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>결함 목록</h1><p>심각도 변경·검증 완료·종료·반려는 승인 권한자만 처리할 수 있습니다.</p></div>
      <div class="actions">${ctx.can('defect.create') ? html`<button class="btn primary" id="add">+ 결함 등록</button>` : ''}</div></div>
      <div class="filters"><select id="fo"><option value="1" ${filter.open === '1' ? 'selected' : ''}>미해결</option><option value="" ${filter.open === '' ? 'selected' : ''}>전체</option></select>
        <select id="fs">${opts(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'], 'value', 'label', '전체 심각도').map((o) => html`<option value="${o.value}" ${o.value === filter.severity ? 'selected' : ''}>${o.label}</option>`)}</select>
        <input id="fq" placeholder="제목·번호 검색" value="${filter.q}"><button class="btn" id="go">검색</button></div>
      <div class="card">${table([
        { label: '번호', render: (r) => html`<a href="#/defects/${r.id}">${r.defect_key}</a>` }, { label: '제목', key: 'title' },
        { label: '심각도', render: (r) => badge(r.severity) }, { label: '우선순위', key: 'priority' }, { label: '상태', render: (r) => badge(r.status, STATUS_LABEL[r.status]) },
        { label: '담당자', render: (r) => r.assignee_name || '-' }, { label: '목표일', render: (r) => r.target_date || '-' },
        { label: '재발', render: (r) => (r.recurrence ? badge('WARN', '재발') : '-') }, { label: '수정', render: (r) => fmtDate(r.updated_at) },
      ], data.items, { empty: '결함이 없습니다.' })}${pager(data, draw)}</div>`);
    box.querySelector('#fo').addEventListener('change', (e) => { filter.open = e.target.value; draw(); });
    box.querySelector('#fs').addEventListener('change', (e) => { filter.severity = e.target.value; draw(); });
    box.querySelector('#go').addEventListener('click', () => { filter.q = box.querySelector('#fq').value; draw(); });
    box.querySelector('#add')?.addEventListener('click', async () => {
      const r = await formModal({ title: '결함 등록', wide: true, fields: defectFields({}, members, envs, true), onSubmit: (v) => api.post(`/projects/${pid}/defects`, clean(v)) });
      if (r) { toast(`${r.defect_key} 등록`); ctx.go(`defects/${r.id}`); }
    });
  }
  await draw();
}

function clean(v) {
  const out = { ...v };
  ['assignee_id', 'environment_id'].forEach((k) => { out[k] = out[k] ? Number(out[k]) : null; });
  return out;
}

function defectFields(d, members, envs, creating) {
  return [
    { name: 'title', label: '제목', required: true, value: d.title, wide: true },
    ...(creating ? [{ name: 'severity', label: '심각도', type: 'select', options: SEV, value: d.severity || 'MEDIUM' }] : []),
    { name: 'priority', label: '우선순위', type: 'select', options: opts(['P1', 'P2', 'P3']), value: d.priority || 'P2' },
    { name: 'assignee_id', label: '담당자', type: 'select', options: opts(members.map((m) => ({ value: m.user_id, label: `${m.display_name} (${m.role})` })), 'value', 'label', '(미배정)'), value: d.assignee_id },
    { name: 'environment_id', label: '발생 환경', type: 'select', options: opts(envs.map((e) => ({ value: e.id, label: e.name })), 'value', 'label', '(지정 안 함)'), value: d.environment_id },
    { name: 'version_found', label: '발생 버전', value: d.version_found }, { name: 'target_date', label: '목표일', type: 'date', value: d.target_date },
    { name: 'description', label: '설명', type: 'textarea', value: d.description }, { name: 'reproduction_steps', label: '재현 절차', type: 'textarea', value: d.reproduction_steps },
  ];
}

async function detail(view, did, ctx) {
  const d = await api.get(`/defects/${did}`);
  const [members, envs] = await Promise.all([api.get(`/projects/${d.project_id}/members`), api.get(`/projects/${d.project_id}/environments`)]);
  const box = fresh(view);
  const canUpdate = ctx.can('defect.update');
  mount(box, html`<div class="page-head"><div><h1>${d.defect_key} ${d.title}</h1><p>${badge(d.severity)} ${badge(d.status, STATUS_LABEL[d.status])} ${d.recurrence ? badge('WARN', '재발') : ''} · 담당 ${d.assignee_name || '미배정'} · 목표일 ${d.target_date || '-'}</p></div>
    <div class="actions"><a class="btn" href="#/defects">목록</a>
      ${canUpdate ? html`<button class="btn" id="edit">수정</button>` : ''}
      ${canUpdate ? d.allowed_transitions.map((t) => html`<button class="btn ${['FIXED', 'VERIFIED', 'CLOSED'].includes(t) ? 'primary' : ''}" data-to="${t}">${STATUS_LABEL[t]}</button>`) : ''}
      ${canUpdate && d.status === 'FIXED' ? html`<button class="btn" id="retest">재검증 요청(재실행)</button>` : ''}
      ${ctx.can('defect.approve') ? html`<button class="btn" id="sev">심각도 확정/변경</button>` : ''}
      ${ctx.can('copilot.use') ? html`<button class="btn" id="ai">AI 분석·유사 결함</button>` : ''}
      ${ctx.can('evidence.upload') ? html`<button class="btn" id="upload">증적 첨부</button>` : ''}</div></div>
    <div class="grid-2"><div class="card"><h3>내용</h3><dl class="kv">
      <dt>설명</dt><dd>${d.description || '-'}</dd><dt>재현 절차</dt><dd>${d.reproduction_steps || '-'}</dd>
      <dt>발생 버전</dt><dd>${d.version_found || '-'}</dd><dt>원인</dt><dd>${d.root_cause || '-'}</dd><dt>조치 내용</dt><dd>${d.resolution || '-'}</dd>
      <dt>관련 테스트</dt><dd>${d.test_result ? html`<a href="#/runs/${d.test_result.test_run_id}">실행 #${d.test_result.test_run_id}</a> ${d.test_result.case_name} ${badge(d.test_result.result_status)}` : '-'}</dd>
      <dt>관련 작업</dt><dd>${d.related_job_id ? html`<a href="#/jobs/${d.related_job_id}">#${d.related_job_id}</a>` : '-'}</dd>
      <dt>등록</dt><dd>${fmtDate(d.created_at)}</dd><dt>종료</dt><dd>${fmtDate(d.closed_at)}</dd></dl></div>
    <div class="card"><h3>처리 이력</h3>${table([{ label: '시각', render: (h) => fmtDate(h.created_at) }, { label: '처리자', render: (h) => h.actor_name || '-' },
      { label: '상태', render: (h) => html`${h.from_status ? badge(h.from_status, STATUS_LABEL[h.from_status]) : ''} → ${badge(h.to_status, STATUS_LABEL[h.to_status])}` },
      { label: '메모', render: (h) => h.note || '-' }], d.history)}
      <h3>증적</h3>${table([{ label: '파일', render: (e) => html`<a href="/api/v1/evidence/${e.id}/download">${e.file_name}</a>` }, { label: '등급', render: (e) => badge(e.classification) },
        { label: 'SHA-256', render: (e) => html`<span class="mono small">${e.sha256.slice(0, 16)}…</span>` }], d.evidence, { empty: '첨부된 증적이 없습니다.' })}</div></div>`);
  const reload = () => detail(view, did, ctx);
  box.querySelector('#edit')?.addEventListener('click', async () => {
    const fields = [...defectFields(d, members, envs, false), { name: 'root_cause', label: '원인', type: 'textarea', value: d.root_cause }, { name: 'resolution', label: '조치 내용', type: 'textarea', value: d.resolution }];
    if (await formModal({ title: '결함 수정', wide: true, fields, onSubmit: (v) => api.patch(`/defects/${did}`, clean(v)) })) reload();
  });
  box.querySelectorAll('[data-to]').forEach((b) => b.addEventListener('click', async () => {
    const to = b.dataset.to;
    const fields = [{ name: 'note', label: '처리 메모', type: 'textarea' }];
    if (to === 'FIXED') fields.unshift({ name: 'resolution', label: '조치 내용', type: 'textarea', required: true, value: d.resolution }, { name: 'root_cause', label: '원인', type: 'textarea', value: d.root_cause });
    if (to === 'ASSIGNED') fields.unshift({ name: 'assignee_id', label: '담당자', type: 'select', options: opts(members.map((m) => ({ value: m.user_id, label: m.display_name }))), required: true });
    const r = await formModal({ title: `${STATUS_LABEL[to]} 처리`, fields, onSubmit: (v) => api.patch(`/defects/${did}`, { ...v, status: to, ...(v.assignee_id ? { assignee_id: Number(v.assignee_id) } : {}) }) });
    if (r) { toast('처리했습니다.'); reload(); }
  }));
  box.querySelector('#retest')?.addEventListener('click', async () => {
    try { const r = await api.post(`/defects/${did}/retest`); toast(r.retest_job ? `재실행 작업 #${r.retest_job.id} 등록` : 'RE_TEST 로 전환했습니다(연계된 자동화 도구 없음 — 수동 재검증)'); reload(); } catch (e) { showError(e); }
  });
  box.querySelector('#sev')?.addEventListener('click', async () => {
    if (await formModal({ title: '심각도 확정/변경', fields: [{ name: 'severity', label: '심각도', type: 'select', options: SEV, value: d.severity }, { name: 'note', label: '사유', type: 'textarea', required: true }],
      onSubmit: (v) => api.patch(`/defects/${did}`, v) })) reload();
  });
  box.querySelector('#ai')?.addEventListener('click', async (e) => {
    e.target.disabled = true;
    try { await suggestionView(await api.post('/copilot/defect-analysis', { defect_id: did }), ctx); } catch (err) { showError(err); } finally { e.target.disabled = false; }
  });
  box.querySelector('#upload')?.addEventListener('click', async () => {
    const r = await formModal({ title: '증적 첨부', fields: [{ name: 'file', label: '파일', type: 'file', required: true },
      { name: 'classification', label: '보안 등급', type: 'select', options: opts(['INTERNAL', 'CONFIDENTIAL', 'SENSITIVE', 'PUBLIC']) }, { name: 'description', label: '설명' }],
    onSubmit: (v) => { const fd = new FormData(); fd.append('file', v.file[0]); fd.append('entity_type', 'DEFECT'); fd.append('entity_id', String(did)); fd.append('classification', v.classification); if (v.description) fd.append('description', v.description); return api.upload(`/projects/${d.project_id}/evidence`, fd); } });
    if (r) { toast(r.pii_detected ? '개인정보 패턴이 감지되어 SENSITIVE 등급으로 저장했습니다.' : '첨부했습니다.', r.pii_detected ? 'warn' : 'ok'); reload(); }
  });
}
