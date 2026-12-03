// 품질 점검: 코드·성능·보안·데이터(명세 6장, 10.1 '품질 점검')
import { api, qs } from '../lib/api.js';
import { badge, fmtDate, fmtNum, formModal, fresh, html, mount, on, opts, raw, table, toast } from '../lib/ui.js';
import { lineChart } from '../lib/charts.js';

const PAGES = {
  code: { title: '코드 품질', prefix: 'CODE_', tools: 'SonarQube', metrics: ['CODE_BUGS', 'CODE_VULNERABILITIES', 'CODE_COVERAGE', 'CODE_DUPLICATION', 'CODE_QUALITY_GATE'] },
  performance: { title: '성능 품질', prefix: 'PERF_', tools: 'k6', metrics: ['PERF_P95_MS', 'PERF_ERROR_RATE', 'PERF_CHECK_PASS_RATE'] },
  security: { title: '보안 품질', prefix: 'SEC_', tools: 'OWASP ZAP', metrics: [] },
  data: { title: '데이터 품질', prefix: 'DATA_', tools: 'Great Expectations', metrics: ['DATA_VALIDATION_PASS_RATE'] },
};

export async function render(view, parts, ctx) {
  const kind = PAGES[parts[0]] ? parts[0] : 'code';
  const page = PAGES[kind];
  const pid = ctx.project.id;
  const box = fresh(view);
  const head = html`<div class="page-head"><div><h1>${page.title}</h1><p>${page.tools} 결과를 수집해 표준 측정값으로 변환한 이력입니다. 실행·수집은 <a href="#/integrations">통합 도구 관리</a>에서 합니다.</p></div></div>`;
  if (kind === 'security') return security(box, head, pid, ctx);
  const rows = await api.get(`/projects/${pid}/measurements${qs({ prefix: page.prefix })}`);
  const series = page.metrics.filter((c) => rows.some((r) => r.metric_code === c));
  mount(box, html`${head}
    <div class="grid-2">${series.length ? series.map((code) => {
      const pts = rows.filter((r) => r.metric_code === code).reverse();
      const last = pts[pts.length - 1];
      return html`<div class="card"><h3>${code} <span class="small">최근 ${fmtNum(last.value, 2)}${last.unit === '%' ? '%' : ` ${last.unit || ''}`}</span></h3>
        ${raw(lineChart([{ name: code, points: pts.map((p) => ({ x: p.measured_at.slice(5, 16).replace('T', ' '), y: p.value })) }]))}</div>`;
    }) : html`<div class="card empty">수집된 ${page.title} 측정값이 없습니다.</div>`}</div>
    <div class="card"><h3>측정 이력</h3>${table([
      { label: '지표', key: 'metric_code' }, { label: '값', cls: 'num', render: (r) => `${fmtNum(r.value, 2)} ${r.unit || ''}` },
      { label: '분자/분모', cls: 'num', render: (r) => (r.denominator ? `${fmtNum(r.numerator, 2)}/${fmtNum(r.denominator, 0)}` : '-') },
      { label: '도구', render: (r) => `${r.integration_name || r.tool_type} ${r.tool_version || ''}` },
      { label: '커밋', render: (r) => html`<span class="mono">${(r.commit_sha || '-').slice(0, 12)}</span>` },
      { label: '출처', render: (r) => (r.source_type === 'JOB' && r.source_id ? html`<a href="#/jobs/${r.source_id}">작업 #${r.source_id}</a>` : r.source_type) },
      { label: '측정 시각', render: (r) => fmtDate(r.measured_at) }, { label: '산식', render: (r) => html`<span class="small">${r.formula || ''}</span>` },
    ], rows.filter((r) => r.metric_code !== 'SEC_SCAN_COMPLETED'))}</div>`);
}

async function security(host, head, pid, ctx) {
  const filter = { status: 'OPEN', severity: '' };
  async function draw() {
    const box = fresh(host);
    const rows = await api.get(`/projects/${pid}/findings${qs(filter)}`);
    mount(box, html`${head}
      <div class="notice warn">운영 서비스 스캔은 명시적 승인과 범위 제한이 필요합니다. ZAP 위험도에는 Critical 단계가 없으므로 High 가 최상위입니다.</div>
      <div class="filters"><select id="st">${opts(['OPEN', 'RESOLVED', 'ACCEPTED_RISK', 'FALSE_POSITIVE'], 'value', 'label', '전체 상태').map((o) => html`<option value="${o.value}" ${o.value === filter.status ? 'selected' : ''}>${o.label}</option>`)}</select>
        <select id="sv">${opts(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'], 'value', 'label', '전체 위험도').map((o) => html`<option value="${o.value}" ${o.value === filter.severity ? 'selected' : ''}>${o.label}</option>`)}</select></div>
      <div class="card">${table([
        { label: '위험도', render: (r) => badge(r.severity) }, { label: '취약점', render: (r) => html`<strong>${r.title}</strong><br><span class="small muted">${r.cwe || ''} ${r.rule_id ? `rule ${r.rule_id}` : ''}</span>` },
        { label: '위치', render: (r) => html`<span class="mono small clip">${r.location || '-'}</span>` }, { label: '도구', render: (r) => r.integration_name || r.tool_type },
        { label: '상태', render: (r) => badge(r.status) }, { label: '최근 발견', render: (r) => fmtDate(r.last_seen_at) },
        { label: '상세', render: (r) => html`<details><summary>보기</summary>${r.evidence_text ? html`<p class="small"><strong>증거</strong></p><pre>${r.evidence_text}</pre>` : ''}<p class="small">${r.solution || ''}</p></details>` },
        { label: '', render: (r) => html`${ctx.can('finding.manage') ? html`<button class="btn sm" data-st="${r.id}">상태 변경</button> ` : ''}${ctx.can('defect.create') ? html`<button class="btn sm" data-defect="${r.id}">결함 등록</button>` : ''}` },
      ], rows, { empty: '해당 보안 점검 결과가 없습니다.' })}</div>`);
    box.querySelector('#st').addEventListener('change', (e) => { filter.status = e.target.value; draw(); });
    box.querySelector('#sv').addEventListener('change', (e) => { filter.severity = e.target.value; draw(); });
    on(box, '[data-st]', 'click', async (_e, b) => {
      const r = await formModal({ title: '보안 점검 결과 상태 변경', fields: [
        { name: 'status', label: '상태', type: 'select', options: [{ value: 'ACCEPTED_RISK', label: '위험 수용' }, { value: 'FALSE_POSITIVE', label: '오탐' }, { value: 'RESOLVED', label: '해결(재점검 전 수동)' }, { value: 'OPEN', label: '다시 열기' }] },
        { name: 'reason', label: '사유(감사 기록)', type: 'textarea', required: true }], onSubmit: (v) => api.patch(`/findings/${b.dataset.st}`, v) });
      if (r) { toast('변경했습니다.'); draw(); }
    });
    on(box, '[data-defect]', 'click', async (_e, b) => {
      const f = rows.find((x) => x.id === Number(b.dataset.defect));
      const sevMap = { CRITICAL: 'CRITICAL', HIGH: 'HIGH', MEDIUM: 'MEDIUM', LOW: 'LOW', INFO: 'LOW' };
      const r = await formModal({ title: '보안 취약점 결함 등록', fields: [
        { name: 'title', label: '제목', required: true, value: `[보안] ${f.title}`, wide: true },
        { name: 'severity', label: '심각도', type: 'select', options: opts(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']), value: sevMap[f.severity] },
        { name: 'description', label: '설명', type: 'textarea', value: `${f.cwe || ''} ${f.location || ''}\n${f.solution || ''}` }],
      onSubmit: (v) => api.post(`/projects/${pid}/defects`, { ...v, related_finding_id: f.id }) });
      if (r) toast(`${r.defect_key} 등록`);
    });
  }
  await draw();
}
