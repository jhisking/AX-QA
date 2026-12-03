// 시스템 관리: 사용자·권한, AI(LLM Gateway)·시스템 설정, 전체 감사 로그, 알림(명세 4.1, 11.4, 12.3, 13장)
import { api, qs } from '../lib/api.js';
import { badge, confirmDialog, fmtDate, formModal, fresh, html, modal, mount, on, opts, pager, showError, table, toast } from '../lib/ui.js';
import { auditTable } from './reports.js';

const PLATFORM_ROLES = ['PLATFORM_ADMIN', 'PROJECT_ADMIN', 'QA_MANAGER', 'QA_ENGINEER', 'AI_ENGINEER'];

export async function render(view, parts, ctx) {
  const page = parts[0] || 'users';
  if (page === 'system') return system(view, ctx);
  if (page === 'audit') return auditAll(view);
  return users(view, ctx);
}

async function users(view, ctx) {
  if (!ctx.canPlatform('user.manage')) throw new Error('권한이 없습니다.');
  const rows = await api.get('/users');
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>사용자·권한</h1><p>플랫폼 역할은 프로젝트 생성 등 플랫폼 권한만 부여합니다. 프로젝트 데이터 권한은 프로젝트 참여자 역할로 부여됩니다.</p></div>
    <div class="actions"><button class="btn primary" id="add">+ 사용자 등록</button></div></div>
    <div class="card">${table([
      { label: '아이디', key: 'username' }, { label: '이름', key: 'display_name' }, { label: '이메일', render: (u) => u.email || '-' },
      { label: '플랫폼 역할', render: (u) => u.platform_roles.join(', ') || '-' }, { label: '인증', render: (u) => html`${u.auth_source === 'LDAP' ? 'LDAP' : '로컬'}${u.mfa_enabled ? html` ${badge('ACTIVE', 'OTP')}` : ''}` },
      { label: '상태', render: (u) => html`${badge(u.status)}${u.locked ? html` ${badge('WARN', '잠김')}` : ''}${u.must_change_password ? html` ${badge('INFO', '비번 변경 필요')}` : ''}` },
      { label: '최근 로그인', render: (u) => fmtDate(u.last_login_at) },
      { label: '', render: (u) => html`<div class="actions"><button class="btn sm" data-edit="${u.id}">수정</button>${u.auth_source === 'LDAP' ? '' : html`<button class="btn sm" data-reset="${u.id}">비밀번호 초기화</button>`}${u.email && u.auth_source !== 'LDAP' ? html`<button class="btn sm" data-invite="${u.id}">초대 메일</button>` : ''}${u.mfa_enabled ? html`<button class="btn sm" data-mfa="${u.id}">OTP 초기화</button>` : ''}${u.locked ? html`<button class="btn sm" data-unlock="${u.id}">잠금 해제</button>` : ''}</div>` },
    ], rows)}</div>`);
  const reload = () => users(view, ctx);
  const roleFields = (u = {}) => PLATFORM_ROLES.map((r) => ({ name: `role_${r}`, label: r, type: 'checkbox', checkLabel: '부여', value: (u.platform_roles || []).includes(r) }));
  const rolesOf = (v) => PLATFORM_ROLES.filter((r) => v[`role_${r}`]);
  box.querySelector('#add').addEventListener('click', async () => {
    const r = await formModal({ title: '사용자 등록', fields: [{ name: 'username', label: '아이디', required: true }, { name: 'display_name', label: '이름', required: true },
      { name: 'email', label: '이메일' },
      { name: 'invite', label: '초대 방식', type: 'checkbox', checkLabel: '임시 비밀번호 대신 초대 링크 발송(이메일 필요)', value: false },
      ...roleFields({ platform_roles: ['QA_ENGINEER'] })],
    onSubmit: (v) => api.post('/users', { username: v.username, display_name: v.display_name, email: v.email, invite: v.invite, platform_roles: rolesOf(v) }) });
    if (r) {
      await showCredential(r);
      reload();
    }
  });
  on(box, '[data-edit]', 'click', async (_e, b) => {
    const u = rows.find((x) => x.id === Number(b.dataset.edit));
    const r = await formModal({ title: `${u.username} 수정`, fields: [{ name: 'display_name', label: '이름', required: true, value: u.display_name }, { name: 'email', label: '이메일', value: u.email },
      { name: 'status', label: '상태', type: 'select', options: opts(['ACTIVE', 'DISABLED']), value: u.status }, ...roleFields(u)],
    onSubmit: (v) => api.patch(`/users/${u.id}`, { display_name: v.display_name, email: v.email, status: v.status, platform_roles: rolesOf(v) }) });
    if (r) { toast('저장했습니다.'); reload(); }
  });
  on(box, '[data-reset]', 'click', async (_e, b) => {
    try {
      const r = await api.post(`/users/${b.dataset.reset}/reset-password`);
      await modal({ title: '임시 비밀번호', body: html`<p>이 창을 닫으면 다시 볼 수 없습니다.</p><pre>${r.temporary_password}</pre>`, actions: [{ label: '확인', primary: true }] });
      reload();
    } catch (e) { showError(e); }
  });
  on(box, '[data-invite]', 'click', async (_e, b) => {
    try { await showCredential(await api.post(`/users/${b.dataset.invite}/invite`)); } catch (e) { showError(e); }
  });
  on(box, '[data-mfa]', 'click', async (_e, b) => {
    const u = rows.find((x) => x.id === Number(b.dataset.mfa));
    if (!await confirmDialog('OTP 초기화', `${u.username} 의 2단계 인증을 해제합니다. 휴대폰 분실 등 본인 확인 후 진행하세요.`, true)) return;
    try { await api.post(`/users/${u.id}/reset-mfa`); toast('OTP 를 초기화했습니다.'); reload(); } catch (e) { showError(e); }
  });
  on(box, '[data-unlock]', 'click', async (_e, b) => { await api.post(`/users/${b.dataset.unlock}/unlock`); reload(); });
}

async function showCredential(r) {
  if (r.temporary_password) {
    await modal({ title: '임시 비밀번호', body: html`<p>${r.username || ''} 의 임시 비밀번호입니다. 이 창을 닫으면 다시 볼 수 없습니다. 첫 로그인 시 변경해야 합니다.</p><pre>${r.temporary_password}</pre>`, actions: [{ label: '확인', primary: true }] });
  } else if (r.invite_link) {
    await modal({ title: '초대 링크', body: html`<p>메일 서버(SMTP)가 설정되지 않아 메일을 보내지 못했습니다. 아래 링크를 사용자에게 직접 전달하세요(72시간, 1회용).</p><pre class="wrap">${r.invite_link.startsWith('/') ? location.origin + r.invite_link : r.invite_link}</pre>`, actions: [{ label: '확인', primary: true }] });
  } else if (r.invite_sent) {
    toast('초대 메일을 발송 대기열에 넣었습니다.');
  }
}

async function system(view, ctx) {
  if (!ctx.canPlatform('system.manage')) throw new Error('권한이 없습니다.');
  const [cfg, status, sec, smtp, ldap, usage, outbox] = await Promise.all([api.get('/system/llm'), api.get('/system/status'),
    api.get('/system/security'), api.get('/system/smtp'), api.get('/system/ldap'), api.get('/system/llm/usage'), api.get('/system/outbox')]);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>AI·시스템 설정</h1></div></div>
    <div class="grid-2"><div class="card"><h3>LLM Gateway (AI Copilot) ${badge(cfg.enabled ? 'ACTIVE' : 'DISABLED', cfg.enabled ? '사용' : '사용 안 함')}</h3>
      <p class="sub">폐쇄망: Ollama·vLLM 등 내부 LLM 을 연결합니다. 외부 LLM 은 서버 정책(AXQA_ALLOW_EXTERNAL_LLM)과 프로젝트 승인이 모두 필요하며, 모든 입력은 전송 전 마스킹됩니다.</p>
      <dl class="kv"><dt>공급자</dt><dd>${cfg.provider}</dd><dt>URL</dt><dd>${cfg.base_url}</dd><dt>모델</dt><dd>${cfg.model || '-'}</dd>
        <dt>내부망 모델</dt><dd>${cfg.internal ? '예' : badge('WARN', '아니오(외부 전송)')}</dd><dt>API 키</dt><dd>${cfg.has_api_key ? '저장됨' : '-'}</dd>
        <dt>서버 외부 전송 정책</dt><dd>${status.allow_external_llm ? badge('WARN', '허용') : badge('ACTIVE', '차단')}</dd>
        <dt>대체 모델</dt><dd>${cfg.fallback_model || '-'}</dd><dt>분당 요청 한도</dt><dd>${cfg.max_requests_per_minute || '제한 없음'}</dd>
        <dt>단가(1K 토큰)</dt><dd>입력 ${cfg.cost_per_1k_input} / 출력 ${cfg.cost_per_1k_output}</dd></dl>
      <div class="actions"><button class="btn primary" id="edit">설정</button><button class="btn" id="test">연결 테스트</button></div></div>
    <div class="card"><h3>시스템 상태</h3><dl class="kv">
      <dt>버전</dt><dd>${status.version}</dd><dt>DB</dt><dd class="mono">${status.db_path} (${status.db_size_mb} MB)</dd><dt>디스크 여유</dt><dd>${status.disk_free_gb} GB</dd>
      <dt>워커</dt><dd>${status.worker === 'embedded' ? '서버 내장' : '별도 프로세스'}</dd><dt>작업 상태</dt><dd>${Object.entries(status.jobs).map(([k, v]) => `${k} ${v}`).join(' · ') || '-'}</dd>
      <dt>러너 허용 경로</dt><dd class="mono small">${status.runner_allowed_roots.join('; ')}</dd><dt>러너 허용 실행 파일</dt><dd class="mono small">${status.runner_allowed_executables.join(', ')}</dd>
      <dt>사용자/프로젝트</dt><dd>${status.users} / ${status.projects}</dd></dl>
      <p class="sub">러너 허용 경로·실행 파일은 서버 환경변수(data/axqa.env)로 변경합니다. docs/operations 참고.</p>
      <div class="actions"><button class="btn" id="maint">보존 기간 파기·정리 지금 실행</button></div></div></div>
    <div class="grid-2"><div class="card"><h3>보안 정책</h3><dl class="kv">
      <dt>관리자 2단계 인증 필수</dt><dd>${sec.mfa_required_for_admins ? badge('ACTIVE', '필수') : '선택'}</dd>
      <dt>사용자당 분당 API 요청</dt><dd>${sec.rate_limit_per_min || '제한 없음'}</dd><dt>IP당 분당 로그인 시도</dt><dd>${sec.login_rate_limit_per_min || '제한 없음'}</dd></dl>
      <div class="actions"><button class="btn primary" id="sec">설정</button></div></div>
    <div class="card"><h3>메일(SMTP) ${badge(smtp.enabled ? 'ACTIVE' : 'DISABLED', smtp.enabled ? '사용' : '사용 안 함')}</h3>
      <p class="sub">초대 메일과 알림 이메일을 내부 메일 서버로 보냅니다.</p><dl class="kv">
      <dt>서버</dt><dd>${smtp.host || '-'}:${smtp.port} (${smtp.security})</dd><dt>보내는 주소</dt><dd>${smtp.from_addr || '-'}</dd>
      <dt>화면 주소(링크용)</dt><dd>${smtp.public_base_url || '-'}</dd><dt>계정</dt><dd>${smtp.username || '-'}${smtp.has_password ? ' (비밀번호 저장됨)' : ''}</dd></dl>
      <div class="actions"><button class="btn primary" id="smtp">설정</button><button class="btn" id="smtp-test">테스트 메일</button></div></div></div>
    <div class="grid-2"><div class="card"><h3>디렉터리(LDAP/AD) 로그인 ${badge(ldap.enabled ? 'ACTIVE' : 'DISABLED', ldap.enabled ? '사용' : '사용 안 함')}</h3>
      <p class="sub">로컬 계정이 없는 사용자는 디렉터리 인증 후 자동 생성됩니다(기본 역할 부여, 관리자 역할 제외).</p><dl class="kv">
      <dt>서버</dt><dd class="mono">${ldap.server_url || '-'}${ldap.start_tls ? ' (StartTLS)' : ''}</dd><dt>서비스 계정</dt><dd class="mono small">${ldap.bind_dn || '-'}${ldap.has_bind_password ? ' (비밀번호 저장됨)' : ''}</dd>
      <dt>사용자 검색 기준</dt><dd class="mono small">${ldap.user_base_dn || '-'}</dd><dt>검색 필터</dt><dd class="mono small">${ldap.user_filter}</dd>
      <dt>기본 역할</dt><dd>${(ldap.default_platform_roles || []).join(', ') || '-'}</dd></dl>
      <div class="actions"><button class="btn primary" id="ldap">설정</button><button class="btn" id="ldap-test">연결 테스트</button></div></div>
    <div class="card"><h3>LLM 사용량(월별)</h3>${table([{ label: '월', key: 'month' }, { label: '모델', key: 'model' }, { label: '호출', key: 'calls' },
      { label: '성공', key: 'ok_calls' }, { label: '대체', key: 'fallback_calls' }, { label: '입력 토큰', key: 'tokens_in' }, { label: '출력 토큰', key: 'tokens_out' }, { label: '비용', key: 'cost' }], usage, { empty: '사용 기록이 없습니다.' })}</div></div>
    <div class="card"><h3>메일·Webhook 발송 이력(최근 200건)</h3>${table([{ label: '시각', render: (o) => fmtDate(o.created_at) }, { label: '채널', key: 'channel' },
      { label: '대상', render: (o) => html`<span class="mono small">${o.target}</span>` }, { label: '제목/이벤트', render: (o) => o.subject || o.event_type || '-' },
      { label: '상태', render: (o) => badge(o.status === 'SENT' ? 'PASS' : (o.status === 'FAILED' ? 'FAIL' : 'WARN'), o.status) }, { label: '시도', key: 'attempts' },
      { label: '오류', render: (o) => html`<span class="small muted">${o.last_error || ''}</span>` }], outbox, { empty: '발송 이력이 없습니다.' })}</div>`);
  const again = () => system(view, ctx);
  box.querySelector('#maint').addEventListener('click', async () => {
    try {
      const r = await api.post('/system/maintenance/run');
      toast(`증적 파기 ${r.evidence_purged}건, 법적 보존으로 제외 ${r.legal_hold_skipped}건, 알림 정리 ${r.notifications_deleted ?? 0}건`);
    } catch (e) { showError(e); }
  });
  box.querySelector('#sec').addEventListener('click', async () => {
    const r = await formModal({ title: '보안 정책', fields: [
      { name: 'mfa_required_for_admins', label: '관리자 MFA', type: 'checkbox', checkLabel: '플랫폼 관리자는 2단계 인증 필수(본인 먼저 설정)', value: sec.mfa_required_for_admins },
      { name: 'rate_limit_per_min', label: '사용자당 분당 API 요청(0=제한 없음)', type: 'number', value: sec.rate_limit_per_min },
      { name: 'login_rate_limit_per_min', label: 'IP당 분당 로그인 시도(0=제한 없음)', type: 'number', value: sec.login_rate_limit_per_min }],
    onSubmit: (v) => api.put('/system/security', v) });
    if (r) { toast('저장했습니다.'); again(); }
  });
  box.querySelector('#smtp').addEventListener('click', async () => {
    const r = await formModal({ title: '메일(SMTP) 설정', fields: [
      { name: 'enabled', label: '사용', type: 'checkbox', checkLabel: '메일 발송 사용', value: smtp.enabled },
      { name: 'host', label: '서버', value: smtp.host, required: true }, { name: 'port', label: '포트', type: 'number', value: smtp.port },
      { name: 'security', label: '보안', type: 'select', options: [{ value: 'none', label: '없음(내부망)' }, { value: 'starttls', label: 'STARTTLS' }, { value: 'ssl', label: 'SSL/TLS' }], value: smtp.security },
      { name: 'username', label: '계정(선택)', value: smtp.username }, { name: 'password', label: '비밀번호(바꿀 때만)', type: 'password' },
      { name: 'from_addr', label: '보내는 주소', value: smtp.from_addr, required: true },
      { name: 'public_base_url', label: '화면 주소(메일 링크용)', value: smtp.public_base_url, placeholder: 'http://axqa.intra:8080' }],
    onSubmit: (v) => api.put('/system/smtp', { ...v, password: v.password || undefined }) });
    if (r) { toast('저장했습니다.'); again(); }
  });
  box.querySelector('#smtp-test').addEventListener('click', async () => {
    const r = await formModal({ title: '테스트 메일', fields: [{ name: 'to', label: '받는 주소', required: true, value: ctx.state.me.email }], submitLabel: '발송',
      onSubmit: (v) => api.post('/system/smtp/test', v) });
    if (r) toast(r.message, r.ok ? 'ok' : 'bad');
  });
  box.querySelector('#ldap').addEventListener('click', async () => {
    const roles = ['PROJECT_ADMIN', 'QA_MANAGER', 'QA_ENGINEER', 'AI_ENGINEER'];
    const r = await formModal({ title: '디렉터리(LDAP/AD) 설정', wide: true, fields: [
      { name: 'enabled', label: '사용', type: 'checkbox', checkLabel: 'LDAP 로그인 사용', value: ldap.enabled },
      { name: 'server_url', label: '서버 URL', value: ldap.server_url, required: true, placeholder: 'ldaps://ad.intra:636' },
      { name: 'start_tls', label: 'StartTLS', type: 'checkbox', checkLabel: 'ldap:// 연결 후 StartTLS', value: ldap.start_tls },
      { name: 'bind_dn', label: '서비스 계정 DN', value: ldap.bind_dn }, { name: 'bind_password', label: '서비스 계정 비밀번호(바꿀 때만)', type: 'password' },
      { name: 'user_base_dn', label: '사용자 검색 기준 DN', value: ldap.user_base_dn, required: true },
      { name: 'user_filter', label: '검색 필터', value: ldap.user_filter, help: '{username} 자리표시자 필수. AD 예: (sAMAccountName={username})' },
      { name: 'attr_display', label: '이름 속성', value: ldap.attr_display }, { name: 'attr_email', label: '이메일 속성', value: ldap.attr_email },
      ...roles.map((x) => ({ name: `role_${x}`, label: `기본 역할 ${x}`, type: 'checkbox', checkLabel: '부여', value: (ldap.default_platform_roles || []).includes(x) }))],
    onSubmit: (v) => api.put('/system/ldap', { enabled: v.enabled, server_url: v.server_url, start_tls: v.start_tls, bind_dn: v.bind_dn || '',
      bind_password: v.bind_password || undefined, user_base_dn: v.user_base_dn, user_filter: v.user_filter, attr_display: v.attr_display, attr_email: v.attr_email,
      default_platform_roles: roles.filter((x) => v[`role_${x}`]) }) });
    if (r) { toast('저장했습니다.'); again(); }
  });
  box.querySelector('#ldap-test').addEventListener('click', async (e) => {
    e.target.disabled = true;
    try { const r = await api.post('/system/ldap/test'); toast(r.message, r.ok ? 'ok' : 'bad'); } catch (err) { showError(err); } finally { e.target.disabled = false; }
  });
  box.querySelector('#edit').addEventListener('click', async () => {
    const r = await formModal({ title: 'LLM Gateway 설정', fields: [
      { name: 'enabled', label: '사용', type: 'checkbox', checkLabel: 'AI Copilot 사용', value: cfg.enabled },
      { name: 'provider', label: '공급자', type: 'select', options: [{ value: 'ollama', label: 'Ollama (로컬)' }, { value: 'openai_compatible', label: 'OpenAI 호환 API(vLLM, LM Studio, 사내 게이트웨이)' }], value: cfg.provider },
      { name: 'base_url', label: 'Base URL', value: cfg.base_url, required: true }, { name: 'model', label: '모델 이름', value: cfg.model, required: true, placeholder: 'qwen2.5:7b' },
      { name: 'internal', label: '내부망 모델', type: 'checkbox', checkLabel: '내부망(폐쇄망) 안의 모델입니다', value: cfg.internal },
      { name: 'timeout_sec', label: '시간 제한(초)', type: 'number', value: cfg.timeout_sec }, { name: 'temperature', label: 'temperature', type: 'number', value: cfg.temperature },
      { name: 'api_key', label: 'API 키(선택, 바꿀 때만)', type: 'password' },
      { name: 'fallback_model', label: '대체 모델(선택)', value: cfg.fallback_model, help: '기본 모델 호출이 실패하면 이 모델로 한 번 더 시도합니다.' },
      { name: 'fallback_base_url', label: '대체 모델 URL(선택)', value: cfg.fallback_base_url, help: '비우면 기본 URL 을 사용' },
      { name: 'max_requests_per_minute', label: '분당 최대 요청(0=제한 없음)', type: 'number', value: cfg.max_requests_per_minute },
      { name: 'cost_per_1k_input', label: '입력 1K 토큰 단가', type: 'number', value: cfg.cost_per_1k_input, help: '내부 비용 배분용. 0 이면 비용 0' },
      { name: 'cost_per_1k_output', label: '출력 1K 토큰 단가', type: 'number', value: cfg.cost_per_1k_output }],
    onSubmit: (v) => api.put('/system/llm', { ...v, api_key: v.api_key || undefined, fallback_model: v.fallback_model || '', fallback_base_url: v.fallback_base_url || '' }) });
    if (r) { toast('저장했습니다.'); system(view, ctx); }
  });
  box.querySelector('#test').addEventListener('click', async (e) => {
    e.target.disabled = true;
    try { const r = await api.post('/system/llm/test'); toast(r.message, r.ok ? 'ok' : 'bad'); } catch (err) { showError(err); } finally { e.target.disabled = false; }
  });
}

async function auditAll(view) {
  const host = fresh(view);
  const filter = { action: '', actor: '' };
  async function draw(page = 1) {
    const data = await api.get(`/audit-logs${qs({ ...filter, page, size: 50 })}`);
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>전체 감사 로그</h1><p>로그인·권한 변경·관리자 작업을 포함한 전체 기록입니다.</p></div>
      <div class="actions"><button class="btn" id="verify">무결성(해시 체인) 확인</button></div></div>
      <div class="filters"><input id="fa" placeholder="작업(예: LOGIN)" value="${filter.action}"><input id="fu" placeholder="사용자" value="${filter.actor}"><button class="btn" id="go">검색</button></div>
      <div class="card">${auditTable(data.items)}${pager(data, draw)}</div>`);
    box.querySelector('#go').addEventListener('click', () => { filter.action = box.querySelector('#fa').value.trim().toUpperCase(); filter.actor = box.querySelector('#fu').value.trim(); draw(); });
    box.querySelector('#verify').addEventListener('click', async () => {
      const r = await api.get('/audit-logs/verify');
      toast(r.valid ? `무결성 확인: ${r.checked}건 정상` : `위변조 의심: #${r.broken_at_id} 에서 체인 불일치`, r.valid ? 'ok' : 'bad');
    });
  }
  await draw();
}

export async function renderNotifications(view, _parts, ctx) {
  const host = fresh(view);
  async function draw() {
    const data = await api.get('/notifications');
    const box = fresh(host);
    mount(box, html`<div class="page-head"><div><h1>알림</h1><p>읽지 않은 알림 ${data.unread}건</p></div><div class="actions"><button class="btn" id="all">모두 읽음</button></div></div>
      <div class="card">${table([
        { label: '', render: (n) => (n.read_at ? '' : badge('INFO', '새 알림')) }, { label: '시각', render: (n) => fmtDate(n.created_at) },
        { label: '프로젝트', render: (n) => n.project_name || '-' }, { label: '알림', render: (n) => html`<a href="${n.link || '#/notifications'}" data-read="${n.id}" data-project="${n.project_id || ''}">${n.title}</a><br><span class="small muted">${n.body || ''}</span>` },
      ], data.items, { empty: '알림이 없습니다.' })}</div>`);
    box.querySelector('#all').addEventListener('click', async () => { await api.post('/notifications/read-all'); draw(); });
    on(box, '[data-read]', 'click', async (e, a) => {
      e.preventDefault();
      await api.post(`/notifications/${a.dataset.read}/read`);
      if (a.dataset.project) ctx.setProject(Number(a.dataset.project));
      location.hash = a.getAttribute('href');
    });
  }
  await draw();
}
