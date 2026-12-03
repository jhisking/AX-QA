// AX-QA 웹 화면 진입점: 인증 상태, 레이아웃, 해시 라우터
import { api, setCsrf } from './lib/api.js';
import { $, html, mount, toast, showError, formModal, modal } from './lib/ui.js';

const state = {
  me: null,
  projectId: null,
};

const STORAGE_KEY = 'axqa.project';
function remember(id) { try { localStorage.setItem(STORAGE_KEY, String(id)); } catch { /* 저장소 사용 불가 환경 */ } }
function recall() { try { return Number(localStorage.getItem(STORAGE_KEY)) || null; } catch { return null; } }

// 메뉴(명세 10.1). perm: 현재 프로젝트 권한, platform: 플랫폼 권한
const MENU = [
  { group: '통합 대시보드', items: [{ path: 'overview', label: '전체 프로젝트 현황' }, { path: 'dashboard', label: '프로젝트 대시보드', project: true }] },
  { group: '프로젝트 관리', items: [{ path: 'projects', label: '프로젝트 목록' }, { path: 'project', label: '프로젝트 상세·참여자·환경', project: true }] },
  { group: '품질 계획', items: [{ path: 'policy', label: '품질 정책·지표·게이트', project: true }] },
  { group: '테스트 관리', items: [{ path: 'requirements', label: '요구사항·추적성', project: true }, { path: 'tests', label: '테스트 스위트·케이스', project: true }, { path: 'runs', label: '테스트 실행·결과', project: true }] },
  { group: 'AX/AI 품질', items: [{ path: 'ai-datasets', label: '평가 데이터셋', project: true }, { path: 'ai-evaluations', label: 'LLM·RAG·Agent 평가', project: true }, { path: 'copilot', label: 'AI Copilot 제안', project: true }] },
  { group: '품질 점검', items: [{ path: 'checks/code', label: '코드 품질', project: true }, { path: 'checks/performance', label: '성능 품질', project: true }, { path: 'checks/security', label: '보안 품질', project: true }, { path: 'checks/data', label: '데이터 품질', project: true }] },
  { group: '결함 및 조치', items: [{ path: 'defects', label: '결함 목록', project: true }] },
  { group: '통합 도구 관리', items: [{ path: 'integrations', label: '연결된 도구', project: true }, { path: 'jobs', label: '작업(Job) 모니터', project: true }] },
  { group: '보고서 및 증적', items: [{ path: 'reports', label: '보고서', project: true }, { path: 'evidence', label: '증적 관리', project: true }, { path: 'audit', label: '감사 이력', project: true, perm: 'audit.read' }] },
  { group: '시스템 관리', items: [{ path: 'admin/users', label: '사용자·권한', platform: 'user.manage' }, { path: 'admin/system', label: 'AI·시스템 설정', platform: 'system.manage' }, { path: 'admin/audit', label: '전체 감사 로그', platform: 'audit.read_all' }] },
];

const ROUTES = {
  overview: () => import('./views/dashboard.js').then((m) => m.renderOverview),
  dashboard: () => import('./views/dashboard.js').then((m) => m.renderDashboard),
  projects: () => import('./views/projects.js').then((m) => m.renderList),
  project: () => import('./views/projects.js').then((m) => m.renderDetail),
  policy: () => import('./views/policy.js').then((m) => m.render),
  requirements: () => import('./views/tests.js').then((m) => m.renderRequirements),
  tests: () => import('./views/tests.js').then((m) => m.renderSuites),
  runs: () => import('./views/tests.js').then((m) => m.renderRuns),
  'ai-datasets': () => import('./views/ai.js').then((m) => m.renderDatasets),
  'ai-evaluations': () => import('./views/ai.js').then((m) => m.renderEvaluations),
  copilot: () => import('./views/ai.js').then((m) => m.renderCopilot),
  checks: () => import('./views/checks.js').then((m) => m.render),
  defects: () => import('./views/defects.js').then((m) => m.render),
  integrations: () => import('./views/integrations.js').then((m) => m.renderIntegrations),
  jobs: () => import('./views/integrations.js').then((m) => m.renderJobs),
  reports: () => import('./views/reports.js').then((m) => m.renderReports),
  evidence: () => import('./views/reports.js').then((m) => m.renderEvidence),
  audit: () => import('./views/reports.js').then((m) => m.renderAudit),
  admin: () => import('./views/admin.js').then((m) => m.render),
  notifications: () => import('./views/admin.js').then((m) => m.renderNotifications),
};

function currentProject() { return state.me?.projects.find((p) => p.id === state.projectId) || null; }

export const ctx = {
  state,
  get project() { return currentProject(); },
  can(perm) { return !!currentProject()?.permissions.includes(perm); },
  canPlatform(perm) { return !!state.me?.platform_permissions.includes(perm); },
  go(path) { location.hash = `#/${path}`; },
  async refreshMe() { await loadMe(); renderShell(); },
  setProject(id) { state.projectId = id; remember(id); renderShell(); },
};

async function loadMe() {
  state.me = await api.get('/auth/me');
  setCsrf(state.me.csrf_token);
  const ids = state.me.projects.map((p) => p.id);
  if (!ids.includes(state.projectId)) state.projectId = ids.includes(recall()) ? recall() : (ids[0] || null);
}

// ---------- 로그인 ----------
function renderLogin(message = '') {
  document.body.className = 'login-page';
  mount($('#app'), html`<main class="login-card">
    <div class="brand-lg"><span class="logo">AX</span><div><strong>AX-QA Platform</strong><small>SI·AX 통합 품질관리</small></div></div>
    <form id="login-form" autocomplete="on">
      <label for="username">아이디</label><input id="username" name="username" autocomplete="username" required>
      <label for="password">비밀번호</label><input id="password" name="password" type="password" autocomplete="current-password" required>
      <p class="form-error" id="login-error">${message}</p>
      <button class="btn primary block" type="submit">로그인</button>
    </form>
    <p class="hint">계정이 없으면 플랫폼 관리자에게 요청하세요.</p></main>`);
  $('#login-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const btn = e.target.querySelector('button');
    btn.disabled = true;
    try {
      const me = await api.post('/auth/login', { username: $('#username').value.trim(), password: $('#password').value });
      setCsrf(me.csrf_token);
      await start();
    } catch (err) {
      $('#login-error').textContent = err.message;
    } finally { btn.disabled = false; }
  });
}

async function forcePasswordChange() {
  document.body.className = 'login-page';
  mount($('#app'), html`<main class="login-card"><h2>비밀번호 변경</h2>
    <p class="hint">첫 로그인이거나 관리자가 비밀번호를 초기화했습니다. 새 비밀번호를 설정하세요(10자 이상, 3종류 이상 문자).</p>
    <form id="pw-form">
      <label for="cur">현재 비밀번호</label><input id="cur" type="password" autocomplete="current-password" required>
      <label for="new1">새 비밀번호</label><input id="new1" type="password" autocomplete="new-password" required>
      <label for="new2">새 비밀번호 확인</label><input id="new2" type="password" autocomplete="new-password" required>
      <p class="form-error" id="pw-error"></p>
      <button class="btn primary block" type="submit">변경</button>
    </form></main>`);
  $('#pw-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    if ($('#new1').value !== $('#new2').value) { $('#pw-error').textContent = '새 비밀번호가 일치하지 않습니다.'; return; }
    try {
      await api.post('/auth/change-password', { current_password: $('#cur').value, new_password: $('#new1').value });
      toast('비밀번호가 변경되었습니다.');
      await start();
    } catch (err) { $('#pw-error').textContent = err.message; }
  });
}

// ---------- 레이아웃 ----------
function renderShell() {
  document.body.className = '';
  const me = state.me;
  const project = currentProject();
  const route = (location.hash.replace(/^#\//, '') || 'overview').split('/');
  const active = route[0] === 'checks' || route[0] === 'admin' ? `${route[0]}/${route[1] || ''}` : route[0];
  mount($('#app'), html`
  <aside class="sidebar">
    <a class="brand" href="#/overview"><span class="logo">AX</span><span>AX-QA<small>v${me.version}</small></span></a>
    <nav aria-label="주 메뉴">${MENU.map((g) => {
      const items = g.items.filter((it) => (it.platform ? me.platform_permissions.includes(it.platform) : true)
        && (it.perm ? project?.permissions.includes(it.perm) : true));
      if (!items.length) return '';
      return html`<div class="nav-group"><div class="nav-title">${g.group}</div>${items.map((it) => html`
        <a href="#/${it.path}" class="nav-item ${active === it.path ? 'active' : ''} ${it.project && !project ? 'disabled' : ''}">${it.label}</a>`)}</div>`;
    })}</nav>
  </aside>
  <div class="main">
    <header class="topbar">
      <div class="project-select">
        <label for="project-picker">프로젝트</label>
        <select id="project-picker">${me.projects.length ? me.projects.map((p) => html`<option value="${p.id}" ${p.id === state.projectId ? 'selected' : ''}>[${p.project_key}] ${p.name}</option>`) : html`<option value="">참여 중인 프로젝트 없음</option>`}</select>
        ${project ? html`<span class="role-chip">${project.role}</span>` : ''}
      </div>
      <div class="top-actions">
        <a href="#/notifications" class="icon-btn" id="bell" aria-label="알림">🔔<span class="count" id="notif-count" hidden></span></a>
        <button class="btn ghost" id="user-menu">${me.display_name} ▾</button>
      </div>
    </header>
    <section id="view" class="view" tabindex="-1"></section>
  </div>`);
  $('#project-picker').addEventListener('change', (e) => { ctx.setProject(Number(e.target.value)); });
  $('#user-menu').addEventListener('click', userMenu);
  refreshNotifications();
  renderRoute();
}

async function userMenu() {
  const me = state.me;
  await modal({
    title: `${me.display_name} (${me.username})`,
    body: html`<p>플랫폼 역할: ${me.platform_roles.join(', ') || '없음'}</p><p>최근 로그인: ${me.last_login_at || '-'}</p>`,
    actions: [
      { label: '비밀번호 변경', onClick: async () => { setTimeout(changePasswordDialog); return true; } },
      { label: '로그아웃', danger: true, onClick: async () => { await api.post('/auth/logout'); state.me = null; renderLogin('로그아웃되었습니다.'); return true; } },
    ],
  });
}

async function changePasswordDialog() {
  await formModal({
    title: '비밀번호 변경',
    fields: [
      { name: 'current_password', label: '현재 비밀번호', type: 'password', required: true },
      { name: 'new_password', label: '새 비밀번호', type: 'password', required: true, help: '10자 이상, 대·소문자/숫자/특수문자 중 3종류 이상' },
    ],
    onSubmit: async (v) => { await api.post('/auth/change-password', v); toast('비밀번호가 변경되었습니다.'); },
  });
}

let notifTimer = null;
async function refreshNotifications() {
  clearTimeout(notifTimer);
  try {
    const n = await api.get('/notifications');
    const el = $('#notif-count');
    if (el) { el.textContent = n.unread; el.hidden = !n.unread; }
  } catch { /* 무시 */ }
  notifTimer = setTimeout(refreshNotifications, 30000);
}

let renderSeq = 0;
async function renderRoute() {
  const host = $('#view');
  if (!host) return;
  const view = document.createElement('div');
  host.replaceChildren(view);
  const parts = (location.hash.replace(/^#\//, '') || 'overview').split('/');
  const name = parts[0];
  const loader = ROUTES[name];
  const seq = ++renderSeq;
  $$nav(parts);
  if (!loader) { mount(view, html`<div class="empty">페이지를 찾을 수 없습니다.</div>`); return; }
  const needsProject = !['overview', 'projects', 'admin', 'notifications'].includes(name);
  if (needsProject && !currentProject()) {
    mount(view, html`<div class="empty-state"><h2>프로젝트를 선택하세요</h2><p>참여 중인 프로젝트가 없으면 프로젝트 목록에서 새로 만들거나 관리자에게 참여를 요청하세요.</p><a class="btn primary" href="#/projects">프로젝트 목록</a></div>`);
    return;
  }
  mount(view, html`<div class="loading">불러오는 중…</div>`);
  try {
    const render = await loader();
    if (seq !== renderSeq) return;
    await render(view, parts.slice(1), ctx);
  } catch (err) {
    if (seq !== renderSeq) return;
    if (err.status === 401) return;
    mount(view, html`<div class="error-box"><strong>화면을 표시하지 못했습니다.</strong><p>${err.message}</p></div>`);
    if (!err.status) console.error(err);
  }
}

function $$nav(parts) {
  const key = parts[0] === 'checks' || parts[0] === 'admin' ? `${parts[0]}/${parts[1] || ''}` : parts[0];
  document.querySelectorAll('.nav-item').forEach((a) => a.classList.toggle('active', a.getAttribute('href') === `#/${key}`));
}

async function start() {
  try {
    const s = await api.get('/auth/session');
    if (!s.authenticated) return renderLogin();
    if (s.must_change_password) return forcePasswordChange();
    await loadMe();
  } catch (err) {
    if (err.status === 401) return renderLogin();
    if (err.code === 'PASSWORD_CHANGE_REQUIRED') return forcePasswordChange();
    mount($('#app'), html`<div class="error-box">서버에 연결할 수 없습니다: ${err.message}</div>`);
    return;
  }
  if (state.me.must_change_password) return forcePasswordChange();
  if (!location.hash) location.hash = state.projectId ? '#/dashboard' : '#/overview';
  renderShell();
}

window.addEventListener('hashchange', () => { if (state.me && !state.me.must_change_password) renderRoute(); });
window.addEventListener('axqa:unauthenticated', () => { state.me = null; renderLogin('세션이 만료되었습니다. 다시 로그인하세요.'); });
window.addEventListener('axqa:password-change', () => forcePasswordChange());
window.addEventListener('unhandledrejection', (e) => { if (e.reason?.status) showError(e.reason); });

start();
