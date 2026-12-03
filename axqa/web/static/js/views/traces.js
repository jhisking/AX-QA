// 내장 LLM 트레이스 (LangSmith 대체) — 실행 트리·입출력·토큰/지연, 사람 피드백, 평가 데이터셋 추가, 기간 요약 → 품질 지표
import { api, qs } from '../lib/api.js';
import { badge, fmtDate, fmtNum, formModal, fresh, html, modal, mount, showError, table, toast } from '../lib/ui.js';

const SDK_SAMPLE = `from axqa_trace import Tracer   # 저장소 tools/axqa_trace.py 를 앱에 복사(표준 라이브러리만 사용)
tracer = Tracer("${location.origin}", token="axqa_...", project_id=PROJECT_ID)   # 프로젝트 > CI/CD 토큰

@tracer.traceable(run_type="retriever")
def search(q): ...

@tracer.traceable(run_type="llm")
def answer(q, docs):
    out = llm(q, docs)
    tracer.set_usage(prompt_tokens=..., completion_tokens=..., model="exaone-3.5")
    return out

@tracer.traceable(name="rag-pipeline")
def pipeline(q):
    return answer(q, search(q))`;

export async function renderTraces(view, parts, ctx) {
  if (parts[0]) return renderTrace(view, decodeURIComponent(parts[0]), ctx);
  const pid = ctx.project.id;
  const f = { status: '', name: '', hours: '24' };
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>LLM 트레이스</h1>
      <p>LLM 애플리케이션의 실행 기록(검색·프롬프트·LLM 호출·도구)을 트리로 보고, 답변에 사람 평가를 남기고, 좋은/나쁜 사례를 평가 데이터셋에 추가합니다.
      입력·출력은 기본으로 개인정보를 가린 뒤 저장되고 보존기간(기본 30일)이 지나면 지워집니다.</p></div>
      <div class="actions"><button class="btn" id="sdk">연동 방법</button>${ctx.can('ai.execute') ? html`<button class="btn primary" id="sum">기간 요약 → 품질 지표</button>` : ''}</div></div>
    <div class="filters">
      <select id="f-status" aria-label="상태"><option value="">전체 상태</option><option value="SUCCESS">성공</option><option value="ERROR">오류</option></select>
      <input id="f-name" placeholder="이름 검색" aria-label="이름">
      <select id="f-hours" aria-label="기간"><option value="1">최근 1시간</option><option value="24" selected>최근 24시간</option><option value="168">최근 7일</option><option value="720">최근 30일</option><option value="">전체</option></select>
      <button class="btn" id="f-apply">조회</button></div>
    <div class="card" id="list"></div>`);
  async function load() {
    const rows = await api.get(`/projects/${pid}/traces${qs(f)}`);
    const lat = rows.map((r) => r.latency_ms).filter((x) => x != null).sort((a, b) => a - b);
    const p95 = lat.length ? lat[Math.max(0, Math.ceil(lat.length * 0.95) - 1)] : null;
    mount(box.querySelector('#list'), html`<div class="kpi-row">
        <div class="kpi"><span>트레이스</span><strong>${rows.length}</strong><small>최대 100건 표시</small></div>
        <div class="kpi"><span>오류</span><strong>${rows.filter((r) => r.status === 'ERROR').length}</strong><small>오류 run 포함 트레이스</small></div>
        <div class="kpi"><span>P95 지연</span><strong>${p95 == null ? '-' : `${fmtNum(p95, 0)}ms`}</strong><small>최상위 실행 기준</small></div>
        <div class="kpi"><span>평균 토큰</span><strong>${rows.length ? fmtNum(rows.reduce((a, r) => a + (r.tokens || 0), 0) / rows.length, 0) : '-'}</strong><small>트레이스당</small></div></div>
      ${table([
        { label: '시각', render: (r) => fmtDate(r.start_time) },
        { label: '이름', render: (r) => html`<a href="#/traces/${encodeURIComponent(r.trace_id)}">${r.name}</a>` },
        { label: '상태', render: (r) => badge(r.status === 'ERROR' ? 'FAIL' : 'PASS', r.status === 'ERROR' ? `오류 ${r.error_count}` : '성공') },
        { label: '실행 수', cls: 'num', key: 'run_count' },
        { label: '지연', cls: 'num', render: (r) => (r.latency_ms == null ? '-' : `${fmtNum(r.latency_ms, 0)}ms`) },
        { label: '토큰', cls: 'num', render: (r) => fmtNum(r.tokens || 0, 0) },
        { label: '비용', cls: 'num', render: (r) => (r.cost ? fmtNum(r.cost, 4) : '-') },
        { label: '평가', render: (r) => (r.feedback_count ? `${fmtNum(r.feedback_avg, 2)} (${r.feedback_count})` : '-') },
        { label: '세션', render: (r) => html`<span class="mono small">${r.session_id || ''}</span>` },
      ], rows, { empty: '트레이스가 없습니다. [연동 방법]을 참고해 애플리케이션에서 보내세요.' })}`);
  }
  box.querySelector('#f-apply').addEventListener('click', () => {
    f.status = box.querySelector('#f-status').value;
    f.name = box.querySelector('#f-name').value.trim();
    f.hours = box.querySelector('#f-hours').value;
    load().catch(showError);
  });
  box.querySelector('#sdk').addEventListener('click', () => modal({ title: '애플리케이션 연동(Python SDK)', wide: true,
    body: html`<p>저장소의 <span class="mono">tools/axqa_trace.py</span> 파일 하나를 앱에 복사해 사용합니다(외부 패키지 불필요, 폐쇄망 가능). 전송 실패 시에도 앱은 멈추지 않습니다.</p>
      <pre class="mono small wrap">${SDK_SAMPLE.replace('PROJECT_ID', String(pid))}</pre>
      <p class="small">REST 로 직접 보낼 때: <span class="mono">POST /api/v1/projects/${pid}/traces</span> 본문 <span class="mono">{"runs": [{id, trace_id, parent_run_id, name, run_type, start_time, end_time, inputs, outputs, error, usage, model, cost}]}</span></p>`,
    actions: [{ label: '닫기', primary: true }] }));
  box.querySelector('#sum')?.addEventListener('click', async () => {
    const r = await formModal({ title: '기간 요약 → 품질 지표', fields: [{ name: 'hours', label: '기간(시간)', type: 'number', value: 24 }],
      intro: html`<p class="sub">기간 내 실행 기록으로 AI 호출 오류율·P95 응답시간·질문당 토큰/비용을 계산해 대시보드 지표로 저장합니다.</p>`,
      submitLabel: '계산', onSubmit: (v) => api.post(`/projects/${pid}/traces/summarize`, { hours: v.hours || 24 }) });
    if (r) toast(r.runs ? `실행 ${r.runs}건 → 지표 ${r.measurements.length}개 저장` : '기간 내 실행 기록이 없습니다.', r.runs ? 'ok' : 'bad');
  });
  await load();
}

function pretty(text) {
  if (!text) return '';
  try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; }
}

async function renderTrace(view, traceId, ctx) {
  const pid = ctx.project.id;
  const t = await api.get(`/projects/${pid}/traces/${encodeURIComponent(traceId)}`);
  const box = fresh(view);
  let current = t.runs[0];
  const maxEnd = Math.max(...t.runs.map((r) => new Date(r.end_time || r.start_time).getTime()));
  const t0 = new Date(t.runs[0].start_time).getTime();
  const span = Math.max(1, maxEnd - t0);
  mount(box, html`<div class="page-head"><div><h1>${t.root.name}</h1><p class="mono small">${t.trace_id} · ${fmtDate(t.root.start_time)}${t.root.session_id ? ` · 세션 ${t.root.session_id}` : ''}</p></div>
      <div class="actions"><a class="btn" href="#/traces">목록</a>${ctx.can('ai.execute') ? html`<button class="btn" id="fb">평가 남기기</button>` : ''}
        ${ctx.can('ai.manage') ? html`<button class="btn primary" id="ds">평가 데이터셋에 추가</button>` : ''}</div></div>
    <div class="kpi-row"><div class="kpi"><span>실행 수</span><strong>${t.summary.runs}</strong><small>오류 ${t.summary.errors}</small></div>
      <div class="kpi"><span>전체 지연</span><strong>${t.summary.latency_ms == null ? '-' : `${fmtNum(t.summary.latency_ms, 0)}ms`}</strong></div>
      <div class="kpi"><span>토큰</span><strong>${fmtNum(t.summary.tokens, 0)}</strong></div><div class="kpi"><span>비용</span><strong>${t.summary.cost ? fmtNum(t.summary.cost, 4) : '-'}</strong></div></div>
    <div class="trace-layout"><div class="card"><h3>실행 트리</h3><ul class="run-tree" id="tree">${t.runs.map((r) => {
      const left = ((new Date(r.start_time).getTime() - t0) * 100) / span;
      const width = Math.max(0.5, (((new Date(r.end_time || r.start_time).getTime()) - new Date(r.start_time).getTime()) * 100) / span);
      return html`<li><button class="run-item ${r.status === 'ERROR' ? 'bad' : ''}" data-run="${r.run_id}" data-depth="${r.depth}">
        <span class="run-type">${r.run_type}</span> ${r.name} <span class="muted small">${r.latency_ms == null ? '' : `${fmtNum(r.latency_ms, 0)}ms`}</span>
        <span class="run-bar"><span class="run-fill" data-l="${left.toFixed(2)}" data-w="${width.toFixed(2)}"></span></span></button></li>`;
    })}</ul></div>
      <div class="card" id="run"></div></div>
    <div class="card"><h3>평가(피드백)</h3>${table([{ label: '시각', render: (x) => fmtDate(x.created_at) }, { label: '항목', key: 'key' },
      { label: '점수', render: (x) => (x.score == null ? '-' : fmtNum(x.score, 2)) }, { label: '의견', render: (x) => x.comment || '' }, { label: '평가자', render: (x) => x.user_name || '' }],
      t.feedback, { empty: '아직 평가가 없습니다.' })}</div>`);
  box.querySelectorAll('.run-item').forEach((b) => { b.style.paddingLeft = `${8 + Number(b.dataset.depth) * 18}px`; });
  box.querySelectorAll('.run-fill').forEach((x) => { x.style.marginLeft = `${x.dataset.l}%`; x.style.width = `${x.dataset.w}%`; });
  function drawRun() {
    const r = current;
    box.querySelectorAll('.run-item').forEach((b) => b.classList.toggle('active', b.dataset.run === r.run_id));
    mount(box.querySelector('#run'), html`<h3>${r.name} ${badge(r.status === 'ERROR' ? 'FAIL' : 'PASS', r.status === 'ERROR' ? '오류' : '성공')}</h3>
      <dl class="kv"><dt>유형</dt><dd>${r.run_type}</dd><dt>시작</dt><dd>${r.start_time}</dd><dt>지연</dt><dd>${r.latency_ms == null ? '-' : `${fmtNum(r.latency_ms, 1)}ms`}</dd>
        ${r.model ? html`<dt>모델</dt><dd>${r.model}</dd>` : ''}${r.tokens_in != null ? html`<dt>토큰</dt><dd>입력 ${r.tokens_in} · 출력 ${r.tokens_out ?? 0}</dd>` : ''}
        ${r.cost ? html`<dt>비용</dt><dd>${r.cost}</dd>` : ''}${r.masked_items ? html`<dt>마스킹</dt><dd>${r.masked_items}건</dd>` : ''}
        ${r.tags.length ? html`<dt>태그</dt><dd>${r.tags.join(', ')}</dd>` : ''}</dl>
      ${r.error ? html`<h4>오류</h4><pre class="pre-wrap small bad-text">${r.error}</pre>` : ''}
      <h4>입력</h4><pre class="pre-wrap small code-box">${pretty(r.inputs_json) || '-'}</pre>
      <h4>출력</h4><pre class="pre-wrap small code-box">${pretty(r.outputs_json) || '-'}</pre>`);
  }
  box.querySelector('#tree').addEventListener('click', (e) => {
    const b = e.target.closest('[data-run]');
    if (!b) return;
    current = t.runs.find((r) => r.run_id === b.dataset.run);
    drawRun();
  });
  box.querySelector('#fb')?.addEventListener('click', async () => {
    const r = await formModal({ title: '평가 남기기', fields: [
      { name: 'key', label: '평가 항목', type: 'select', options: [{ value: 'correctness', label: '정확성' }, { value: 'groundedness', label: '근거 충실' }, { value: 'helpfulness', label: '유용성' }, { value: 'safety', label: '안전성' }] },
      { name: 'score', label: '점수(0~1)', type: 'number', value: 1, help: '0 = 나쁨, 1 = 좋음' }, { name: 'comment', label: '의견', type: 'textarea' }],
    onSubmit: (v) => api.post(`/projects/${pid}/traces/${encodeURIComponent(traceId)}/feedback`, v) });
    if (r) { toast('평가를 남겼습니다.'); renderTrace(view, traceId, ctx); }
  });
  box.querySelector('#ds')?.addEventListener('click', async () => {
    const sets = (await api.get(`/projects/${pid}/ai-datasets`)).filter((x) => x.approval_status === 'DRAFT');
    if (!sets.length) { toast('작성 중(DRAFT)인 평가 데이터셋이 없습니다. 평가 데이터셋에서 먼저 만드세요.', 'bad'); return; }
    let out = '';
    try { const o = JSON.parse(t.root.outputs_json || 'null'); out = typeof o === 'string' ? o : (o?.output ?? JSON.stringify(o ?? '')); } catch { out = t.root.outputs_json || ''; }
    const r = await formModal({ title: '평가 데이터셋에 추가', wide: true, fields: [
      { name: 'dataset_id', label: '데이터셋(DRAFT)', type: 'select', options: sets.map((x) => ({ value: x.id, label: `${x.name} v${x.version}` })) },
      { name: 'expected_output', label: '기대 답변', type: 'textarea', value: out, help: '실제 출력이 틀렸다면 올바른 답으로 고쳐 넣으세요.' }],
    onSubmit: (v) => api.post(`/projects/${pid}/traces/${encodeURIComponent(traceId)}/to-dataset`, { dataset_id: Number(v.dataset_id), expected_output: v.expected_output }) });
    if (r) toast(`케이스 ${r.case_key} 을(를) 추가했습니다${r.pii_flag ? ' (개인정보 의심 표시)' : ''}.`);
  });
  drawRun();
}
