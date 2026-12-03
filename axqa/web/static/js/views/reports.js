// 보고서·증적·감사 이력(명세 4.9, 4.10)
import { api, qs } from '../lib/api.js';
import { badge, fmtBytes, fmtDate, formModal, fresh, html, mount, on, opts, pager, showError, table, toast } from '../lib/ui.js';

export async function renderReports(view, _parts, ctx) {
  const pid = ctx.project.id;
  const host = fresh(view);
  const [types, envs] = await Promise.all([api.get('/report-types'), api.get(`/projects/${pid}/environments`)]);
  let timer = null;
  async function draw() {
    if (!document.body.contains(host)) return;
    const rows = await api.get(`/projects/${pid}/reports`);
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>보고서</h1><p>모든 보고서에는 산출 기준일, 대상 환경, 데이터 범위, 지표 산식, 미측정 항목, 제한사항이 포함됩니다. 생성 파일은 증적으로 저장되어 SHA-256 으로 검증할 수 있습니다.</p></div>
      <div class="actions">${ctx.can('report.generate') ? html`<button class="btn primary" id="new">+ 보고서 생성</button>` : ''}</div></div>
      <div class="card">${table([
        { label: 'ID', key: 'id' }, { label: '제목', key: 'title' }, { label: '형식', key: 'format' }, { label: '상태', render: (r) => badge(r.status) },
        { label: '요청자', render: (r) => r.created_by_name || '-' }, { label: '요청', render: (r) => fmtDate(r.created_at) }, { label: '크기', cls: 'num', render: (r) => fmtBytes(r.file_size) },
        { label: 'SHA-256', render: (r) => html`<span class="mono small">${(r.sha256 || '').slice(0, 16)}</span>` },
        { label: '', render: (r) => (r.status === 'SUCCEEDED' ? html`<a class="btn sm" href="/api/v1/reports/${r.id}/download">다운로드</a>` : html`<span class="small muted">${r.error_message || ''}</span>`) },
      ], rows, { empty: '생성된 보고서가 없습니다.' })}</div>`);
    box.querySelector('#new')?.addEventListener('click', async () => {
      const r = await formModal({ title: '보고서 생성', fields: [
        { name: 'report_type', label: '보고서 종류', type: 'select', options: opts(types.types, 'code', 'name') },
        { name: 'format', label: '형식', type: 'select', options: opts(types.formats), value: 'PDF' },
        { name: 'period_start', label: '기간 시작(선택)', type: 'date', help: '주간/월간은 비우면 최근 7/30일' }, { name: 'period_end', label: '기간 종료(선택)', type: 'date' },
        { name: 'environment_id', label: '대상 환경', type: 'select', options: opts(envs.map((e) => ({ value: e.id, label: e.name })), 'value', 'label', '전체 환경') }],
      onSubmit: (v) => api.post(`/projects/${pid}/reports`, { ...v, environment_id: v.environment_id ? Number(v.environment_id) : null,
        period_start: v.period_start ? `${v.period_start}T00:00:00Z` : null, period_end: v.period_end ? `${v.period_end}T23:59:59Z` : null }) });
      if (r) { toast('보고서 생성 작업을 등록했습니다.'); draw(); }
    });
    clearTimeout(timer);
    if (rows.some((r) => ['QUEUED', 'RUNNING'].includes(r.status))) timer = setTimeout(() => draw().catch(() => {}), 3000);
  }
  await draw();
}

export async function renderEvidence(view, _parts, ctx) {
  const pid = ctx.project.id;
  const host = fresh(view);
  const filter = { entity_type: '', raw: '' };
  async function draw(page = 1) {
    const data = await api.get(`/projects/${pid}/evidence${qs({ ...filter, page, size: 30 })}`);
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>증적 관리</h1><p>파일 해시(SHA-256), 업로더, 시각, 연결 대상, 보안 등급을 기록합니다. 다운로드는 감사 로그에 남고, SENSITIVE 등급은 별도 권한이 필요합니다.</p></div>
      <div class="actions">${ctx.can('evidence.upload') ? html`<button class="btn primary" id="up">+ 증적 업로드</button>` : ''}</div></div>
      <div class="filters"><select id="fe">${opts(['PROJECT', 'TEST_RUN', 'DEFECT', 'JOB', 'AI_EVALUATION', 'REPORT'], 'value', 'label', '전체 대상').map((o) => html`<option value="${o.value}" ${o.value === filter.entity_type ? 'selected' : ''}>${o.label}</option>`)}</select>
        <select id="fr"><option value="">원본·가공 전체</option><option value="1" ${filter.raw === '1' ? 'selected' : ''}>도구 원본 결과</option><option value="0" ${filter.raw === '0' ? 'selected' : ''}>가공·수동 증적</option></select></div>
      <div class="card">${table([
        { label: 'ID', key: 'id' }, { label: '파일', render: (r) => html`<a href="/api/v1/evidence/${r.id}/download">${r.file_name}</a>${r.description ? html`<br><span class="small muted">${r.description}</span>` : ''}` },
        { label: '대상', render: (r) => `${r.entity_type} ${r.entity_id || ''}` }, { label: '원본', render: (r) => (r.is_raw ? badge('INFO', '원본') : '-') },
        { label: '등급', render: (r) => html`${badge(r.classification)}${r.pii_detected ? html` ${badge('WARN', 'PII')}` : ''}` }, { label: '크기', cls: 'num', render: (r) => fmtBytes(r.file_size) },
        { label: 'SHA-256', render: (r) => html`<span class="mono small">${r.sha256.slice(0, 16)}…</span>` }, { label: '업로더', render: (r) => r.uploaded_by_name || '시스템' },
        { label: '등록', render: (r) => fmtDate(r.created_at) }, { label: '보존', render: (r) => r.retention_until || '-' },
        { label: '', render: (r) => html`<button class="btn sm" data-verify="${r.id}">무결성 확인</button>${ctx.can('evidence.delete') && !r.is_raw ? html` <button class="btn sm danger" data-del="${r.id}">삭제</button>` : ''}` },
      ], data.items, { empty: '증적이 없습니다.' })}${pager(data, draw)}</div>`);
    box.querySelector('#fe').addEventListener('change', (e) => { filter.entity_type = e.target.value; draw(); });
    box.querySelector('#fr').addEventListener('change', (e) => { filter.raw = e.target.value; draw(); });
    on(box, '[data-verify]', 'click', async (_e, b) => { try { const r = await api.get(`/evidence/${b.dataset.verify}/verify`); toast(r.valid ? '해시가 일치합니다(변조 없음).' : '해시 불일치 또는 파일 없음!', r.valid ? 'ok' : 'bad'); } catch (e) { showError(e); } });
    on(box, '[data-del]', 'click', async (_e, b) => { try { await api.del(`/evidence/${b.dataset.del}`); draw(page); } catch (e) { showError(e); } });
    box.querySelector('#up')?.addEventListener('click', async () => {
      const r = await formModal({ title: '증적 업로드', fields: [{ name: 'file', label: '파일', type: 'file', required: true },
        { name: 'classification', label: '보안 등급', type: 'select', options: opts(['INTERNAL', 'CONFIDENTIAL', 'SENSITIVE', 'PUBLIC']) }, { name: 'description', label: '설명' }],
      onSubmit: (v) => { const fd = new FormData(); fd.append('file', v.file[0]); fd.append('classification', v.classification); if (v.description) fd.append('description', v.description); return api.upload(`/projects/${pid}/evidence`, fd); } });
      if (r) { toast(r.pii_detected ? '개인정보 패턴이 감지되어 SENSITIVE 로 저장했습니다.' : '업로드했습니다.', r.pii_detected ? 'warn' : 'ok'); draw(); }
    });
  }
  await draw();
}

export async function renderAudit(view, _parts, ctx) {
  const pid = ctx.project.id;
  const host = fresh(view);
  async function draw(page = 1) {
    const data = await api.get(`/projects/${pid}/audit-logs${qs({ page, size: 50 })}`);
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>감사 이력</h1><p>프로젝트의 주요 작업 기록입니다. 각 기록은 해시 체인으로 연결되어 위변조를 탐지할 수 있습니다.</p></div></div>
      <div class="card">${auditTable(data.items)}${pager(data, draw)}</div>`);
  }
  await draw();
}

export function auditTable(items) {
  return table([
    { label: 'ID', key: 'id' }, { label: '시각', render: (r) => fmtDate(r.created_at) }, { label: '사용자', render: (r) => r.actor_name || '-' },
    { label: '작업', render: (r) => html`<span class="mono small">${r.action}</span>` }, { label: '대상', render: (r) => `${r.resource_type || ''} ${r.resource_id || ''}` },
    { label: '결과', render: (r) => badge(r.result === 'SUCCESS' ? 'SUCCEEDED' : 'FAILED', r.result) },
    { label: '상세', render: (r) => (r.detail_json && r.detail_json !== '{}' ? html`<details><summary>보기</summary><pre>${r.detail_json}</pre></details>` : '-') },
  ], items);
}
