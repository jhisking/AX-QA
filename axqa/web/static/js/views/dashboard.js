// 통합 대시보드(명세 4.7, 10.2)
import { api, qs } from '../lib/api.js';
import { badge, fmtDate, fmtNum, html, mount, raw, table, toast, showError, on } from '../lib/ui.js';
import { barList, gauge, lineChart, stackBar } from '../lib/charts.js';

const SEV_TONE = { CRITICAL: 'tone-bad', HIGH: 'tone-bad-soft', MEDIUM: 'tone-warn', LOW: 'tone-muted', INFO: 'tone-muted' };
const GATE_TEXT = {
  PASS: '모든 기준 충족', WARN: '경고 항목 있음', FAIL: '필수 기준 미달(배포 차단 대상)', HOLD: '필수 지표 미측정 — 승인 보류', NO_DATA: '측정 데이터 없음',
};

export async function renderOverview(view, _parts, ctx) {
  const rows = await api.get('/dashboard/overview');
  mount(view, html`
    <div class="page-head"><div><h1>전체 프로젝트 품질 현황</h1><p>프로젝트별 최근 품질 스냅샷(자동 재계산 결과)입니다. 점수는 프로젝트별 정책 기준이므로 프로젝트 간 단순 비교에 쓰지 마세요.</p></div>
      <div class="actions">${ctx.canPlatform('project.create') ? html`<a class="btn primary" href="#/projects">+ 프로젝트 생성</a>` : ''}</div></div>
    <div class="card">${table([
      { label: '프로젝트', render: (r) => html`<a href="#/dashboard" data-pick="${r.id}">[${r.project_key}] ${r.name}</a>` },
      { label: '유형', key: 'project_type' },
      { label: '상태', render: (r) => badge(r.status) },
      { label: '종합 점수', cls: 'num', render: (r) => fmtNum(r.snapshot?.total_score) },
      { label: '품질 게이트', render: (r) => badge(r.snapshot?.gate_status || 'NO_DATA') },
      { label: '미해결 결함', cls: 'num', key: 'open_defects' },
      { label: 'Critical', cls: 'num', render: (r) => (r.open_critical ? badge('CRITICAL', String(r.open_critical)) : '0') },
      { label: '7일 실패 작업', cls: 'num', key: 'failed_jobs_7d' },
      { label: '계산 시각', render: (r) => fmtDate(r.snapshot?.calculated_at) },
    ], rows, { empty: '참여 중인 프로젝트가 없습니다.' })}</div>`);
  on(view, '[data-pick]', 'click', (e, a) => { e.preventDefault(); ctx.setProject(Number(a.dataset.pick)); ctx.go('dashboard'); });
}

const TEST_TYPES = ['FUNCTIONAL', 'API', 'UI', 'INTEGRATION', 'REGRESSION', 'PERFORMANCE', 'SECURITY', 'DATA', 'LLM', 'RAG', 'AGENT'];

export async function renderDashboard(view, _parts, ctx) {
  const pid = ctx.project.id;
  const [envs, tools] = await Promise.all([api.get(`/projects/${pid}/environments`), api.get(`/projects/${pid}/integrations`)]);
  const filters = { period_start: '', environment_id: '', integration_id: '', commit_sha: '', test_type: '', severity: '' };

  async function draw() {
    const params = { period_start: filters.period_start, environment_id: filters.environment_id, integration_id: filters.integration_id,
      commit_sha: filters.commit_sha, test_type: filters.test_type, severity: filters.severity };
    const d = await api.get(`/projects/${pid}/dashboard${qs(params)}`);
    const s = d.score;
    mount(view, html`
      <div class="page-head">
        <div><h1>${ctx.project.name} 품질 대시보드</h1><p>${s ? html`정책 ${s.policy_name} v${s.policy_version} · 계산 ${fmtDate(s.calculated_at)} · 측정 지표 ${s.counts.measured}/${s.counts.metrics}` : '활성 품질 정책이 없습니다.'}</p></div>
        <div class="actions">
          <select id="f-period" aria-label="기간"><option value="">전체 기간(최신 결과)</option><option value="7">최근 7일</option><option value="30">최근 30일</option><option value="90">최근 90일</option></select>
          <select id="f-env" aria-label="환경"><option value="">전체 환경</option>${envs.map((e) => html`<option value="${e.id}">${e.name} (${e.environment_type})</option>`)}</select>
          ${ctx.can('report.generate') ? html`<button class="btn" id="snap">스냅샷 저장</button>` : ''}
        </div>
      </div>
      <div class="filters" aria-label="상세 필터">
        <select id="f-tool" aria-label="도구"><option value="">전체 도구</option>${tools.map((t) => html`<option value="${t.id}">${t.display_name} (${t.tool_type})</option>`)}</select>
        <input id="f-commit" placeholder="커밋 SHA(앞부분)" value="${filters.commit_sha}" aria-label="커밋" size="14">
        <select id="f-type" aria-label="테스트 유형"><option value="">전체 테스트 유형</option>${TEST_TYPES.map((t) => html`<option value="${t}">${t}</option>`)}</select>
        <select id="f-sev" aria-label="결함 심각도"><option value="">전체 심각도</option>${['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((t) => html`<option value="${t}">${t}</option>`)}</select>
        <button class="btn" id="f-apply">적용</button>
        ${filters.integration_id || filters.commit_sha || filters.test_type || filters.severity ? html`<button class="btn ghost" id="f-clear">필터 해제</button>` : ''}
      </div>
      ${filters.integration_id || filters.commit_sha ? html`<p class="notice">도구·커밋 필터가 적용된 점수입니다. 해당 측정값만으로 계산하며 저장된 공식 점수와 다를 수 있습니다.</p>` : ''}
      ${s ? scoreSection(s) : html`<div class="notice warn">품질 정책을 먼저 승인하세요. <a href="#/policy">품질 정책</a></div>`}
      <div class="card"><h3>AX 핵심 지표 <span class="small muted">최신 측정값 · 미측정은 N/A</span></h3>
        <div class="grid-4 ax-kpis">${d.ax_kpis.map((k) => html`<div class="kpi"><span class="label">${k.metric_name}</span>
          <span class="value">${k.value === null ? 'N/A' : `${fmtNum(k.value, k.unit === 'USD' ? 4 : 1)}${k.unit === '%' ? '%' : ` ${k.unit}`}`}</span>
          <span class="note">${k.denominator ? `표본 ${fmtNum(k.denominator, 0)}` : (k.value === null ? '측정 데이터 없음' : '')}</span></div>`)}</div></div>
      <div class="grid-3">
        ${kpiCard('테스트 진척률', d.progress.test_progress === null ? 'N/A' : `${d.progress.test_progress}%`,
          d.progress.total_cases ? `${d.progress.executed_cases}/${d.progress.total_cases} 케이스 실행` : '등록된 케이스 없음')}
        ${kpiCard('결함률', d.progress.defect_rate === null ? 'N/A' : `${d.progress.defect_rate}%`,
          `결함 ${d.progress.defect_count}건 ÷ 실행 케이스 ${d.progress.executed_cases}건`)}
        ${kpiCard('테스트 통과율(최근 실행)', d.latest_tests?.executed ? `${fmtNum((d.latest_tests.passed * 100) / d.latest_tests.executed)}%` : 'N/A',
          d.latest_tests?.total ? `${d.latest_tests.passed ?? 0}/${d.latest_tests.executed ?? 0} 통과` : '실행 이력 없음')}
        ${kpiCard('미해결 결함', d.open_defects_by_severity.reduce((a, r) => a + r.n, 0), d.open_defects_by_severity.map((r) => `${r.severity} ${r.n}`).join(' · ') || '없음')}
        ${kpiCard('미해결 보안 취약점', d.open_findings_by_severity.reduce((a, r) => a + r.n, 0), d.open_findings_by_severity.map((r) => `${r.severity} ${r.n}`).join(' · ') || '점검 결과 없음')}
        ${kpiCard('연계 도구', d.integrations.length, `${d.integrations.filter((i) => i.connection_status === 'CONNECTED').length}개 연결 확인됨`)}
      </div>
      <div class="grid-2">
        <div class="card"><h3>종합 점수 추이</h3>${raw(lineChart([{ name: '종합 점수', points: d.trend.map((t) => ({ x: (t.calculated_at || '').slice(5, 10), y: t.total_score })) }], { yMin: 0, yMax: 100 }))}</div>
        <div class="card"><h3>테스트 실행 추이 <a class="small" href="#/runs">전체 보기</a></h3>${raw(lineChart([
          { name: '통과', points: d.test_trend.map((t) => ({ x: `#${t.id}`, y: t.passed })) },
          { name: '실패', points: d.test_trend.map((t) => ({ x: `#${t.id}`, y: t.failed })) }]))}</div>
        <div class="card"><h3>AI 평가 추이 <a class="small" href="#/ai-evaluations">평가 보기</a></h3>${raw(aiChart(d.ai_trend))}</div>
        <div class="card"><h3>성능 추이(P95 ms) <a class="small" href="#/checks/performance">성능 보기</a></h3>${raw(lineChart([{ name: 'P95', points: d.perf_trend.filter((m) => m.metric_code === 'PERF_P95_MS').map((m) => ({ x: m.measured_at.slice(5, 10), y: m.value })) }], { unit: '' }))}</div>
        <div class="card"><h3>미해결 결함 심각도 <a class="small" href="#/defects">결함 목록</a></h3>${raw(stackBar(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((sv) => ({ label: sv, value: d.open_defects_by_severity.find((r) => r.severity === sv)?.n || 0, tone: SEV_TONE[sv] }))))}</div>
        <div class="card"><h3>보안 취약점 분포 <a class="small" href="#/checks/security">보안 보기</a></h3>${raw(stackBar(['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO'].map((sv) => ({ label: sv, value: d.open_findings_by_severity.find((r) => r.severity === sv)?.n || 0, tone: SEV_TONE[sv] }))))}</div>
      </div>
      <div class="grid-2">
        <div class="card"><h3>조치 필요 항목</h3>${d.actions.length ? html`<ul class="reasons">${d.actions.map((a) => html`<li>${badge(a.level)} ${a.link ? html`<a href="${a.link}">${a.message}</a>` : a.message}</li>`)}</ul>` : html`<div class="empty">조치 필요 항목이 없습니다.</div>`}</div>
        <div class="card"><h3>최근 작업 <a class="small" href="#/jobs">작업 모니터</a></h3>${table([
          { label: 'ID', render: (r) => html`<a href="#/jobs/${r.id}">#${r.id}</a>` },
          { label: '유형', key: 'job_type' }, { label: '도구', render: (r) => r.integration_name || '-' },
          { label: '상태', render: (r) => badge(r.status) }, { label: '완료', render: (r) => fmtDate(r.completed_at) },
        ], d.recent_jobs, { empty: '실행된 작업이 없습니다.' })}</div>
      </div>`);
    const fp = view.querySelector('#f-period');
    const fe = view.querySelector('#f-env');
    fp.value = filters._days || '';
    fe.value = filters.environment_id || '';
    fp.addEventListener('change', () => {
      filters._days = fp.value;
      filters.period_start = fp.value ? new Date(Date.now() - Number(fp.value) * 86400000).toISOString().slice(0, 19) + 'Z' : '';
      draw().catch(showError);
    });
    fe.addEventListener('change', () => { filters.environment_id = fe.value; draw().catch(showError); });
    view.querySelector('#f-tool').value = filters.integration_id;
    view.querySelector('#f-type').value = filters.test_type;
    view.querySelector('#f-sev').value = filters.severity;
    view.querySelector('#f-apply').addEventListener('click', () => {
      filters.integration_id = view.querySelector('#f-tool').value;
      filters.commit_sha = view.querySelector('#f-commit').value.trim();
      filters.test_type = view.querySelector('#f-type').value;
      filters.severity = view.querySelector('#f-sev').value;
      draw().catch(showError);
    });
    view.querySelector('#f-clear')?.addEventListener('click', () => {
      Object.assign(filters, { integration_id: '', commit_sha: '', test_type: '', severity: '' });
      draw().catch(showError);
    });
    view.querySelector('#snap')?.addEventListener('click', async () => {
      try { await api.post(`/projects/${pid}/quality-snapshots${qs(params)}`); toast('스냅샷을 저장했습니다.'); draw(); } catch (e) { showError(e); }
    });
  }
  await draw();
}

function kpiCard(label, value, note) {
  return html`<div class="card kpi"><span class="label">${label}</span><span class="value">${value}</span><span class="note">${note}</span></div>`;
}

function aiChart(rows) {
  const codes = ['AI_PASS_RATE', 'FAITHFULNESS', 'ANSWER_RELEVANCY', 'HALLUCINATION_RATE'];
  const present = codes.filter((c) => rows.some((r) => r.metric_code === c));
  if (!present.length) return '<div class="empty">AI 평가 결과가 없습니다.</div>';
  const xs = [...new Set(rows.map((r) => r.measured_at))];
  return lineChart(present.map((c) => ({ name: c, points: xs.map((x) => ({ x: x.slice(5, 10), y: rows.find((r) => r.metric_code === c && r.measured_at === x)?.value ?? null })) })), { yMin: 0, yMax: 100 });
}

export function scoreSection(s) {
  const areaItems = s.areas.map((a) => ({ label: `${a.area_name} (${a.weight}%)`, value: a.score, tone: a.score === null ? 'tone-muted' : a.score >= 90 ? 'tone-ok' : a.score >= 70 ? 'tone-warn' : 'tone-bad' }));
  return html`<div class="card"><div class="score-head">
      <div>${raw(gauge(s.total_score, '종합 품질 점수'))}
        <p class="small muted">${s.na_redistribution ? 'N/A 영역 가중치는 측정 영역에 재분배' : 'N/A 영역은 점수 0 반영 없이 제외(재분배 안 함)'}</p>
        <div>${badge(s.gate_status)} <span class="small">${GATE_TEXT[s.gate_status] || ''}</span></div></div>
      <div><h3>영역별 점수</h3>${raw(barList(areaItems))}</div></div>
    ${s.gate_reasons.length ? html`<details ${s.gate_status === 'FAIL' || s.gate_status === 'HOLD' ? 'open' : ''}><summary>게이트 판정 사유 ${s.gate_reasons.length}건</summary><ul class="reasons">${s.gate_reasons.map((r) => html`<li>${badge(r.level)} ${r.message}</li>`)}</ul></details>` : ''}
    <details><summary>지표 상세(값·분자/분모·산식·출처)</summary>${metricTable(s.metrics)}</details></div>`;
}

export function metricTable(metrics) {
  return table([
    { label: '지표', render: (m) => html`<strong>${m.metric_name}</strong><br><span class="mono muted">${m.metric_code}</span>${m.mandatory ? html` ${badge('HOLD', '필수')}` : ''}` },
    { label: '값', cls: 'num', render: (m) => (m.value === null ? badge('N/A') : `${fmtNum(m.value, 2)} ${m.unit || ''}`) },
    { label: '분자/분모', cls: 'num', render: (m) => (m.denominator ? `${fmtNum(m.numerator, 2)} / ${fmtNum(m.denominator, 2)}` : '-') },
    { label: '95% 신뢰구간', cls: 'nowrap', render: (m) => (m.ci95 ? html`${fmtNum(m.ci95[0], 1)} ~ ${fmtNum(m.ci95[1], 1)}${m.small_sample ? html` ${badge('WARN', `표본 ${m.sample_size}`)}` : ''}` : '-') },
    { label: '목표/경고/차단', cls: 'nowrap', render: (m) => `${m.target} / ${m.warning} / ${m.blocking} (${m.direction === 'HIGHER' ? '↑' : '↓'})` },
    { label: '판정', render: (m) => badge(m.status) },
    { label: '점수', cls: 'num', render: (m) => fmtNum(m.score) },
    { label: '산식·출처', render: (m) => html`<span class="small">${m.formula}</span>${m.source ? html`<br><span class="small muted">${sourceText(m.source)}</span>` : ''}` },
  ], metrics);
}

function sourceText(src) {
  if (src.type === 'PLATFORM') return `플랫폼 계산(${src.table})`;
  return `${src.aggregation} · ${src.measurements.map((m) => `${m.tool_type}${m.tool_version ? ' ' + m.tool_version : ''} @${(m.measured_at || '').slice(0, 16)}${m.dataset_version ? ' ds v' + m.dataset_version : ''}`).join(', ')}`;
}
