// 프로젝트 관리: 목록·생성·상세·참여자·환경(명세 4.2, 10.2)
import { api } from '../lib/api.js';
import { badge, confirmDialog, fmtDate, formModal, fresh, html, modal, mount, on, opts, showError, table, toast } from '../lib/ui.js';

const TYPES = [
  { value: 'SI', label: 'SI 구축·고도화' }, { value: 'AX', label: 'AX 전환/생성형 AI' }, { value: 'RAG', label: '지식검색·RAG' },
  { value: 'AGENT', label: 'AI Agent' }, { value: 'DATA', label: '데이터 통합·이관' }, { value: 'CLOUD', label: '클라우드 전환' }, { value: 'OPERATION', label: '운영·유지관리' },
];
const ENV_TYPES = opts(['DEV', 'TEST', 'STAGING', 'PROD']);

export async function renderList(view, _parts, ctx) {
  const rows = await api.get('/projects');
  mount(view, html`
    <div class="page-head"><div><h1>프로젝트 목록</h1><p>참여 중인 프로젝트만 표시됩니다(프로젝트 간 데이터는 격리됩니다).</p></div>
      <div class="actions">${ctx.canPlatform('project.create') ? html`<button class="btn primary" id="new">+ 프로젝트 생성</button>` : ''}</div></div>
    <div class="card">${table([
      { label: '코드', render: (r) => html`<a href="#/project" data-pick="${r.id}">${r.project_key}</a>` },
      { label: '프로젝트명', key: 'name' }, { label: '고객사', render: (r) => r.customer_name || '-' },
      { label: '유형', render: (r) => TYPES.find((t) => t.value === r.project_type)?.label || r.project_type },
      { label: '기간', render: (r) => `${r.start_date || '-'} ~ ${r.end_date || '-'}` },
      { label: '상태', render: (r) => badge(r.status) }, { label: '멤버', cls: 'num', key: 'member_count' },
      { label: '최근 점수', cls: 'num', render: (r) => (r.last_score ?? 'N/A') }, { label: '게이트', render: (r) => badge(r.last_gate || 'NO_DATA') },
    ], rows, { empty: '프로젝트가 없습니다.' })}</div>`);
  on(view, '[data-pick]', 'click', (e, a) => { e.preventDefault(); ctx.setProject(Number(a.dataset.pick)); ctx.go('project'); });
  view.querySelector('#new')?.addEventListener('click', async () => {
    const templates = await api.get('/project-templates');
    const created = await formModal({
      title: '프로젝트 생성',
      intro: html`<p class="notice">템플릿을 고르면 <strong>예시 품질 정책·테스트 스위트·환경</strong>이 함께 만들어집니다. 기존 프로젝트를 고르면 그 프로젝트의 정책·요구사항·테스트 케이스를 복제합니다. 기준값은 반드시 프로젝트에 맞게 검토·승인하세요.</p>`,
      fields: [
        { name: 'project_key', label: '프로젝트 코드', required: true, placeholder: 'PRJ2026-01', help: '영문 대문자·숫자·_- (결함 번호 접두사로 사용)' },
        { name: 'name', label: '프로젝트명', required: true },
        { name: 'customer_name', label: '고객사' },
        { name: 'project_type', label: '사업 유형', type: 'select', options: TYPES, value: 'SI', required: true },
        { name: 'start_date', label: '시작일', type: 'date' }, { name: 'end_date', label: '종료일', type: 'date' },
        { name: 'template_code', label: '템플릿', type: 'select', options: [{ value: '', label: '사업 유형 기본값' }, ...templates.map((t) => ({ value: t.code, label: `${t.name} (${t.suites.join(", ") || "빈 구성"})` }))] },
        { name: 'copy_from_project_id', label: '기존 프로젝트 복제(선택)', type: 'select', options: [{ value: '', label: '복제하지 않음' }, ...ctx.state.me.projects.map((x) => ({ value: x.id, label: `[${x.project_key}] ${x.name}` }))], help: '선택하면 템플릿 대신 복제합니다.' },
        { name: 'description', label: '설명', type: 'textarea' },
      ],
      onSubmit: (v) => api.post('/projects', { ...v, template_code: v.template_code || undefined, copy_from_project_id: v.copy_from_project_id ? Number(v.copy_from_project_id) : undefined }),
    });
    if (created) { toast('프로젝트를 생성했습니다.'); await ctx.refreshMe(); ctx.setProject(created.id); ctx.go('project'); }
  });
}

export async function renderDetail(view, parts, ctx) {
  const pid = ctx.project.id;
  const tab = parts[0] || 'overview';
  const p = await api.get(`/projects/${pid}`);
  const tabs = [['overview', '개요·설정'], ['members', '참여자 및 권한'], ['environments', '환경 관리'],
    ...(ctx.can('member.manage') ? [['ci', 'CI/CD 연동']] : [])];
  mount(view, html`
    <div class="page-head"><div><h1>[${p.project_key}] ${p.name}</h1><p>내 역할: ${p.my_role} · 상태 ${badge(p.status)}</p></div></div>
    <nav class="tabs">${tabs.map(([k, l]) => html`<a href="#/project/${k}" class="${tab === k ? 'active' : ''}">${l}</a>`)}</nav>
    <div id="tab"></div>`);
  const el = view.querySelector('#tab');
  if (tab === 'members') return members(el, p, ctx);
  if (tab === 'environments') return environments(el, p, ctx);
  if (tab === 'ci') return ciTokens(el, p, ctx);
  return overview(el, p, ctx);
}

function overview(el, p, ctx) {
  const canEdit = ctx.can('project.update');
  mount(el, html`<div class="card"><h3>프로젝트 정보 ${canEdit ? html`<button class="btn sm" id="edit">수정</button>` : ''}</h3>
    <dl class="kv">
      <dt>고객사</dt><dd>${p.customer_name || '-'}</dd><dt>사업 유형</dt><dd>${TYPES.find((t) => t.value === p.project_type)?.label}</dd>
      <dt>기간</dt><dd>${p.start_date || '-'} ~ ${p.end_date || '-'}</dd><dt>설명</dt><dd>${p.description || '-'}</dd>
      <dt>증적 보존기간</dt><dd>${p.evidence_retention_days}일</dd>
      <dt>AI Copilot</dt><dd>${p.settings.copilot_enabled ? badge('ACTIVE', '사용') : badge('DISABLED', '사용 안 함')}</dd>
      <dt>외부 LLM 전송</dt><dd>${p.settings.llm_external_allowed ? badge('WARN', '허용(마스킹 후)') : badge('ACTIVE', '차단')}</dd>
      <dt>생성</dt><dd>${fmtDate(p.created_at)}</dd>
    </dl></div>
    <div class="card"><h3>외부 알림·보존 ${canEdit ? html`<button class="btn sm" id="hook">설정</button>` : ''}</h3>
    <p class="sub">메신저(Mattermost·Rocket.Chat·Teams·Slack 호환) Incoming Webhook 으로 품질 이벤트를 보냅니다. 비밀값을 넣으면 X-AXQA-Signature(HMAC-SHA256) 헤더가 붙습니다.</p>
    <dl class="kv"><dt>Webhook URL</dt><dd class="mono small">${p.settings.webhook_url || '-'}</dd>
      <dt>보낼 이벤트</dt><dd>${(p.settings.webhook_events || []).join(', ') || (p.settings.webhook_url ? '전체' : '-')}</dd>
      <dt>서명 비밀값</dt><dd>${p.settings.has_webhook_secret ? '저장됨' : '-'}</dd>
      <dt>법적 보존(Legal hold)</dt><dd>${p.settings.legal_hold ? badge('WARN', '설정됨 — 보존 기간이 지나도 증적을 파기하지 않음') : '해제'}</dd></dl></div>`);
  el.querySelector('#hook')?.addEventListener('click', async () => {
    const prefs = await api.get('/auth/notification-prefs');
    const canApprove = ctx.can('policy.approve');
    const events = new Set(p.settings.webhook_events || []);
    const r = await formModal({
      title: '외부 알림·보존 설정', wide: true,
      intro: canApprove ? '' : html`<p class="notice">법적 보존 설정은 품질 정책 승인 권한이 필요합니다.</p>`,
      fields: [
        { name: 'webhook_url', label: 'Webhook URL', value: p.settings.webhook_url, placeholder: 'https://chat.intra/hooks/xxxx', help: '비우면 발송하지 않습니다.' },
        { name: 'webhook_secret', label: '서명 비밀값(바꿀 때만)', type: 'password' },
        ...prefs.items.map((i) => ({ name: `ev_${i.event_type}`, label: i.label, type: 'checkbox', checkLabel: '발송', value: events.has(i.event_type) })),
        ...(canApprove ? [{ name: 'legal_hold', label: '법적 보존', type: 'checkbox', checkLabel: '감사·분쟁 대응으로 증적 파기 중지', value: !!p.settings.legal_hold }] : []),
      ],
      onSubmit: (v) => {
        const settings = { webhook_url: v.webhook_url || '', webhook_events: prefs.items.filter((i) => v[`ev_${i.event_type}`]).map((i) => i.event_type) };
        if (v.webhook_secret) settings.webhook_secret = v.webhook_secret;
        if (canApprove && v.legal_hold !== !!p.settings.legal_hold) settings.legal_hold = v.legal_hold;
        return api.put(`/projects/${p.id}`, { settings });
      },
    });
    if (r) { toast('저장했습니다.'); await ctx.refreshMe(); }
  });
  el.querySelector('#edit')?.addEventListener('click', async () => {
    const r = await formModal({
      title: '프로젝트 수정',
      fields: [
        { name: 'name', label: '프로젝트명', required: true, value: p.name }, { name: 'customer_name', label: '고객사', value: p.customer_name },
        { name: 'status', label: '상태', type: 'select', options: opts(['PLANNED', 'ACTIVE', 'CLOSED']), value: p.status },
        { name: 'evidence_retention_days', label: '증적 보존기간(일)', type: 'number', value: p.evidence_retention_days },
        { name: 'start_date', label: '시작일', type: 'date', value: p.start_date }, { name: 'end_date', label: '종료일', type: 'date', value: p.end_date },
        { name: 'copilot_enabled', label: 'AI Copilot', type: 'checkbox', checkLabel: '이 프로젝트에서 사용', value: p.settings.copilot_enabled },
        { name: 'llm_external_allowed', label: '외부 LLM 전송', type: 'checkbox', checkLabel: '승인(마스킹 후 전송, 서버 정책도 허용 필요)', value: p.settings.llm_external_allowed },
        { name: 'description', label: '설명', type: 'textarea', value: p.description },
      ],
      onSubmit: (v) => {
        const { copilot_enabled: ce, llm_external_allowed: le, ...rest } = v;
        return api.put(`/projects/${p.id}`, { ...rest, settings: { copilot_enabled: ce, llm_external_allowed: le } });
      },
    });
    if (r) { toast('저장했습니다.'); await ctx.refreshMe(); }
  });
}

async function members(el, p, ctx) {
  const [rows, roles] = await Promise.all([api.get(`/projects/${p.id}/members`), api.get('/roles')]);
  const canManage = ctx.can('member.manage');
  const projectRoles = roles.filter((r) => r.code !== 'PLATFORM_ADMIN');
  const box = fresh(el);
  mount(box, html`<div class="card"><h3>참여자 ${canManage ? html`<button class="btn sm primary" id="add">+ 참여자 추가</button>` : ''}</h3>
    ${table([
      { label: '이름', render: (r) => `${r.display_name} (${r.username})` }, { label: '역할', render: (r) => r.role_name },
      { label: '상태', render: (r) => badge(r.status) }, { label: '참여일', render: (r) => fmtDate(r.joined_at) },
      { label: '', render: (r) => (canManage ? html`<button class="btn sm" data-role="${r.user_id}">역할 변경</button> <button class="btn sm danger" data-remove="${r.user_id}">제외</button>` : '') },
    ], rows)}</div>
    <div class="card"><h3>역할별 권한</h3>${table([{ label: '역할', render: (r) => `${r.name} (${r.code})` }, { label: '설명', key: 'description' }, { label: '권한', render: (r) => html`<span class="small">${r.permissions.join(', ')}</span>` }], projectRoles)}</div>`);
  const pick = async (userId) => formModal({
    title: userId ? '역할 변경' : '참여자 추가',
    fields: [
      ...(userId ? [] : [{ name: 'q', label: '사용자 검색(아이디/이름)', required: true, help: '정확한 아이디 또는 이름 일부' }]),
      { name: 'role', label: '프로젝트 역할', type: 'select', options: projectRoles.map((r) => ({ value: r.code, label: `${r.name} (${r.code})` })), value: 'QA_ENGINEER' },
    ],
    onSubmit: async (v) => {
      let uid = userId;
      if (!uid) {
        const found = await api.get(`/users/lookup?q=${encodeURIComponent(v.q)}`);
        if (found.length !== 1) throw new Error(found.length ? `${found.length}명이 검색되었습니다: ${found.map((u) => u.username).join(', ')} — 아이디를 정확히 입력하세요.` : '사용자를 찾을 수 없습니다.');
        uid = found[0].id;
      }
      return api.post(`/projects/${p.id}/members`, { user_id: uid, role: v.role });
    },
  });
  box.querySelector('#add')?.addEventListener('click', async () => { if (await pick(null)) { toast('추가했습니다.'); members(el, p, ctx); } });
  on(box, '[data-role]', 'click', async (_e, b) => { if (await pick(Number(b.dataset.role))) { toast('변경했습니다.'); members(el, p, ctx); } });
  on(box, '[data-remove]', 'click', async (_e, b) => {
    if (!(await confirmDialog('참여자 제외', '이 사용자를 프로젝트에서 제외할까요?', true))) return;
    try { await api.del(`/projects/${p.id}/members/${b.dataset.remove}`); members(el, p, ctx); } catch (e) { showError(e); }
  });
}

async function environments(el, p, ctx) {
  const rows = await api.get(`/projects/${p.id}/environments`);
  const canEdit = ctx.can('project.update');
  const fields = (e = {}) => [
    { name: 'name', label: '환경 이름', required: true, value: e.name }, { name: 'environment_type', label: '유형', type: 'select', options: ENV_TYPES, value: e.environment_type || 'TEST' },
    { name: 'base_url', label: '기본 URL', type: 'url', value: e.base_url, help: '테스트 도구에 BASE_URL 로 전달됩니다', wide: true },
  ];
  const box = fresh(el);
  mount(box, html`<div class="card"><h3>환경(개발/검증/스테이징/운영) ${canEdit ? html`<button class="btn sm primary" id="add">+ 환경 추가</button>` : ''}</h3>
    <p class="sub">운영(PROD) 환경 대상 부하·보안 테스트는 도구 연계 설정에서 별도 승인이 필요합니다.</p>
    ${table([{ label: '이름', key: 'name' }, { label: '유형', render: (r) => badge(r.environment_type === 'PROD' ? 'WARN' : 'INFO', r.environment_type) },
      { label: 'URL', render: (r) => r.base_url || '-' }, { label: '상태', render: (r) => badge(r.status) },
      { label: '', render: (r) => (canEdit ? html`<button class="btn sm" data-edit="${r.id}">수정</button> <button class="btn sm danger" data-del="${r.id}">삭제</button>` : '') }], rows)}</div>`);
  box.querySelector('#add')?.addEventListener('click', async () => {
    if (await formModal({ title: '환경 추가', fields: fields(), onSubmit: (v) => api.post(`/projects/${p.id}/environments`, v) })) environments(el, p, ctx);
  });
  on(box, '[data-edit]', 'click', async (_e, b) => {
    const env = rows.find((r) => r.id === Number(b.dataset.edit));
    if (await formModal({ title: '환경 수정', fields: fields(env), onSubmit: (v) => api.put(`/environments/${env.id}`, v) })) environments(el, p, ctx);
  });
  on(box, '[data-del]', 'click', async (_e, b) => {
    if (!(await confirmDialog('환경 삭제', '삭제(논리 삭제)할까요? 기존 실행 이력은 보존됩니다.', true))) return;
    await api.del(`/environments/${b.dataset.del}`); environments(el, p, ctx);
  });
}

// ---------- CI/CD 연동(Jenkins·GitLab CI) ----------
async function ciTokens(el, p, ctx) {
  const rows = await api.get(`/projects/${p.id}/api-tokens`);
  const box = fresh(el);
  const base = location.origin;
  mount(box, html`<div class="card"><h3>CI/CD 연동 토큰 <button class="btn sm primary" id="add">+ 토큰 발급</button></h3>
    <p class="sub">Jenkins·GitLab CI 가 테스트 결과를 업로드하고, 도구를 실행하고, 배포 전 품질 게이트를 확인할 때 사용합니다. 토큰 권한은 결과 업로드·실행·조회로 제한되며 발급자 권한을 넘지 않습니다.</p>
    ${table([{ label: '이름', key: 'name' }, { label: '토큰', render: (t) => html`<span class="mono">${t.token_prefix}…</span>` },
      { label: '상태', render: (t) => badge(t.active ? 'ACTIVE' : 'DISABLED', t.active ? '사용 중' : (t.revoked_at ? '폐기' : '만료')) },
      { label: '발급자', key: 'created_by_name' }, { label: '만료', render: (t) => fmtDate(t.expires_at) }, { label: '최근 사용', render: (t) => fmtDate(t.last_used_at) },
      { label: '', render: (t) => (t.active ? html`<button class="btn sm danger" data-revoke="${t.id}">폐기</button>` : '') }], rows, { empty: '발급된 토큰이 없습니다.' })}</div>
    <div class="card"><h3>파이프라인 예시</h3>
      <p class="sub">저장소의 <span class="mono">tools/axqa_ci.py</span>(Python 표준 라이브러리만 사용)를 CI 에이전트에 두고 실행합니다. 토큰은 CI 의 비밀 변수(AXQA_TOKEN)로 등록하세요.</p>
      <pre>export AXQA_URL=${base}
export AXQA_TOKEN=***            # CI 비밀 변수
# 1) 테스트 결과 업로드(연계 ID 는 '통합 도구 관리'에서 확인) 후 완료 대기
python tools/axqa_ci.py upload --integration &lt;연계ID&gt; --file results.xml --commit $GIT_COMMIT --wait
# 2) 도구 실행(러너) 후 완료 대기
python tools/axqa_ci.py run --integration &lt;연계ID&gt; --wait
# 3) 배포 전 품질 게이트 확인(기준 미달이면 종료 코드 1 → 파이프라인 중단)
python tools/axqa_ci.py gate --project ${p.id} --allow PASS,WARN</pre>
      <p class="small muted">Jenkinsfile·.gitlab-ci.yml 예시: runners/examples/ci/ · 게이트 확인은 규칙 기반 판정이며 최종 배포 승인은 담당자가 합니다.</p></div>`);
  box.querySelector('#add').addEventListener('click', async () => {
    const r = await formModal({ title: 'CI/CD 토큰 발급', fields: [{ name: 'name', label: '이름', required: true, placeholder: 'jenkins-main' },
      { name: 'expires_days', label: '유효기간(일)', type: 'number', value: 365 }], onSubmit: (v) => api.post(`/projects/${p.id}/api-tokens`, v) });
    if (r) {
      await modal({ title: '토큰 발급 완료', body: html`<p>이 창을 닫으면 토큰을 다시 볼 수 없습니다. CI 비밀 변수에 저장하세요.</p><pre>${r.token}</pre>`, actions: [{ label: '확인', primary: true }] });
      ciTokens(el, p, ctx);
    }
  });
  on(box, '[data-revoke]', 'click', async (_e, b) => {
    if (await confirmDialog('토큰 폐기', '폐기하면 이 토큰을 쓰는 파이프라인이 즉시 실패합니다.', true)) { await api.del(`/api-tokens/${b.dataset.revoke}`); ciTokens(el, p, ctx); }
  });
}
