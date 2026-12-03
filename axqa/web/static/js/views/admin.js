// 시스템 관리: 사용자·권한, AI(LLM Gateway)·시스템 설정, 전체 감사 로그, 알림(명세 4.1, 11.4, 12.3, 13장)
import { api, qs } from '../lib/api.js';
import { badge, fmtDate, formModal, fresh, html, modal, mount, on, opts, pager, showError, table, toast } from '../lib/ui.js';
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
      { label: '플랫폼 역할', render: (u) => u.platform_roles.join(', ') || '-' }, { label: '상태', render: (u) => html`${badge(u.status)}${u.locked ? html` ${badge('WARN', '잠김')}` : ''}${u.must_change_password ? html` ${badge('INFO', '비번 변경 필요')}` : ''}` },
      { label: '최근 로그인', render: (u) => fmtDate(u.last_login_at) },
      { label: '', render: (u) => html`<div class="actions"><button class="btn sm" data-edit="${u.id}">수정</button><button class="btn sm" data-reset="${u.id}">비밀번호 초기화</button>${u.locked ? html`<button class="btn sm" data-unlock="${u.id}">잠금 해제</button>` : ''}</div>` },
    ], rows)}</div>`);
  const reload = () => users(view, ctx);
  const roleFields = (u = {}) => PLATFORM_ROLES.map((r) => ({ name: `role_${r}`, label: r, type: 'checkbox', checkLabel: '부여', value: (u.platform_roles || []).includes(r) }));
  const rolesOf = (v) => PLATFORM_ROLES.filter((r) => v[`role_${r}`]);
  box.querySelector('#add').addEventListener('click', async () => {
    const r = await formModal({ title: '사용자 등록', fields: [{ name: 'username', label: '아이디', required: true }, { name: 'display_name', label: '이름', required: true },
      { name: 'email', label: '이메일' }, ...roleFields({ platform_roles: ['QA_ENGINEER'] })],
    onSubmit: (v) => api.post('/users', { username: v.username, display_name: v.display_name, email: v.email, platform_roles: rolesOf(v) }) });
    if (r) {
      await modal({ title: '사용자 등록 완료', body: html`<p>${r.username} 의 임시 비밀번호입니다. 이 창을 닫으면 다시 볼 수 없습니다. 사용자는 첫 로그인 시 변경해야 합니다.</p><pre>${r.temporary_password}</pre>`, actions: [{ label: '확인', primary: true }] });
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
  on(box, '[data-unlock]', 'click', async (_e, b) => { await api.post(`/users/${b.dataset.unlock}/unlock`); reload(); });
}

async function system(view, ctx) {
  if (!ctx.canPlatform('system.manage')) throw new Error('권한이 없습니다.');
  const [cfg, status] = await Promise.all([api.get('/system/llm'), api.get('/system/status')]);
  const box = fresh(view);
  mount(box, html`<div class="page-head"><div><h1>AI·시스템 설정</h1></div></div>
    <div class="grid-2"><div class="card"><h3>LLM Gateway (AI Copilot) ${badge(cfg.enabled ? 'ACTIVE' : 'DISABLED', cfg.enabled ? '사용' : '사용 안 함')}</h3>
      <p class="sub">폐쇄망: Ollama·vLLM 등 내부 LLM 을 연결합니다. 외부 LLM 은 서버 정책(AXQA_ALLOW_EXTERNAL_LLM)과 프로젝트 승인이 모두 필요하며, 모든 입력은 전송 전 마스킹됩니다.</p>
      <dl class="kv"><dt>공급자</dt><dd>${cfg.provider}</dd><dt>URL</dt><dd>${cfg.base_url}</dd><dt>모델</dt><dd>${cfg.model || '-'}</dd>
        <dt>내부망 모델</dt><dd>${cfg.internal ? '예' : badge('WARN', '아니오(외부 전송)')}</dd><dt>API 키</dt><dd>${cfg.has_api_key ? '저장됨' : '-'}</dd>
        <dt>서버 외부 전송 정책</dt><dd>${status.allow_external_llm ? badge('WARN', '허용') : badge('ACTIVE', '차단')}</dd></dl>
      <div class="actions"><button class="btn primary" id="edit">설정</button><button class="btn" id="test">연결 테스트</button></div></div>
    <div class="card"><h3>시스템 상태</h3><dl class="kv">
      <dt>버전</dt><dd>${status.version}</dd><dt>DB</dt><dd class="mono">${status.db_path} (${status.db_size_mb} MB)</dd><dt>디스크 여유</dt><dd>${status.disk_free_gb} GB</dd>
      <dt>워커</dt><dd>${status.worker === 'embedded' ? '서버 내장' : '별도 프로세스'}</dd><dt>작업 상태</dt><dd>${Object.entries(status.jobs).map(([k, v]) => `${k} ${v}`).join(' · ') || '-'}</dd>
      <dt>러너 허용 경로</dt><dd class="mono small">${status.runner_allowed_roots.join('; ')}</dd><dt>러너 허용 실행 파일</dt><dd class="mono small">${status.runner_allowed_executables.join(', ')}</dd>
      <dt>사용자/프로젝트</dt><dd>${status.users} / ${status.projects}</dd></dl>
      <p class="sub">러너 허용 경로·실행 파일은 서버 환경변수(data/axqa.env)로 변경합니다. docs/operations 참고.</p></div></div>`);
  box.querySelector('#edit').addEventListener('click', async () => {
    const r = await formModal({ title: 'LLM Gateway 설정', fields: [
      { name: 'enabled', label: '사용', type: 'checkbox', checkLabel: 'AI Copilot 사용', value: cfg.enabled },
      { name: 'provider', label: '공급자', type: 'select', options: [{ value: 'ollama', label: 'Ollama (로컬)' }, { value: 'openai_compatible', label: 'OpenAI 호환 API(vLLM, LM Studio, 사내 게이트웨이)' }], value: cfg.provider },
      { name: 'base_url', label: 'Base URL', value: cfg.base_url, required: true }, { name: 'model', label: '모델 이름', value: cfg.model, required: true, placeholder: 'qwen2.5:7b' },
      { name: 'internal', label: '내부망 모델', type: 'checkbox', checkLabel: '내부망(폐쇄망) 안의 모델입니다', value: cfg.internal },
      { name: 'timeout_sec', label: '시간 제한(초)', type: 'number', value: cfg.timeout_sec }, { name: 'temperature', label: 'temperature', type: 'number', value: cfg.temperature },
      { name: 'api_key', label: 'API 키(선택, 바꿀 때만)', type: 'password' }],
    onSubmit: (v) => api.put('/system/llm', { ...v, api_key: v.api_key || undefined }) });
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
