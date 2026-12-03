// 화면 공통 도우미: 안전한 HTML 템플릿, 표, 배지, 모달, 폼, 토스트
// 모든 동적 값은 html`` 템플릿에서 자동으로 이스케이프된다(XSS 방지). 신뢰된 조각만 raw()로 감싼다.

class Raw { constructor(s) { this.s = s; } toString() { return this.s; } }
export const raw = (s) => new Raw(s);

export function esc(v) {
  if (v === null || v === undefined) return '';
  if (v instanceof Raw) return v.s;
  if (Array.isArray(v)) return v.map(esc).join('');
  return String(v).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

export function html(strings, ...values) {
  let out = '';
  strings.forEach((s, i) => { out += s + (i < values.length ? esc(values[i]) : ''); });
  return raw(out);
}

export function mount(el, content) { el.innerHTML = String(content); return el; }
// 이벤트 위임 리스너가 누적되지 않도록 새 컨테이너를 만들어 돌려준다(재렌더링 시 사용).
export function fresh(el) { const d = document.createElement('div'); el.replaceChildren(d); return d; }
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

export function on(root, selector, event, handler) {
  root.addEventListener(event, (e) => {
    const target = e.target.closest(selector);
    if (target && root.contains(target)) handler(e, target);
  });
}

// ---------- 포맷 ----------
export function fmtDate(iso) {
  if (!iso) return '-';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
export function fmtNum(v, digits = 1) {
  if (v === null || v === undefined || v === '') return 'N/A';
  const n = Number(v);
  if (Number.isNaN(n)) return String(v);
  return Number.isInteger(n) ? n.toLocaleString() : n.toFixed(digits);
}
export function fmtBytes(n) {
  if (!n && n !== 0) return '-';
  if (n < 1024) return `${n} B`;
  if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1048576).toFixed(1)} MB`;
}

// ---------- 배지 ----------
const TONES = {
  PASS: 'ok', SUCCEEDED: 'ok', CONNECTED: 'ok', COMPLETED: 'ok', ACTIVE: 'ok', APPROVED: 'ok', VERIFIED: 'ok', CLOSED: 'muted', RESOLVED: 'ok', ACCEPTED: 'ok',
  WARN: 'warn', PARTIAL: 'warn', HOLD: 'warn', RE_TEST: 'warn', FIXED: 'info', IN_PROGRESS: 'info', ASSIGNED: 'info', RUNNING: 'info', COLLECTING: 'info', QUEUED: 'muted', SCHEDULED: 'muted', DRAFT: 'muted', UNKNOWN: 'muted', IMPORT_ONLY: 'muted', PROPOSED: 'info',
  FAIL: 'bad', FAILED: 'bad', ERROR: 'bad', TIMEOUT: 'bad', CRITICAL: 'bad', HIGH: 'bad-soft', MEDIUM: 'warn', LOW: 'muted', INFO: 'muted', OPEN: 'bad-soft', REJECTED: 'muted',
  'N/A': 'muted', NO_DATA: 'muted', NOT_CONFIGURED: 'muted', NOT_RUN: 'muted', SKIPPED: 'muted', BLOCKED: 'warn', CANCELLED: 'muted', DISABLED: 'muted', RETIRED: 'muted',
  ACCEPTED_RISK: 'warn', FALSE_POSITIVE: 'muted', SENSITIVE: 'bad-soft', CONFIDENTIAL: 'warn', INTERNAL: 'muted', PUBLIC: 'muted',
};
const LABELS = {
  NOT_CONFIGURED: '미설정', NOT_RUN: '미실행', NO_DATA: '데이터 없음', IMPORT_ONLY: '가져오기 전용', 'N/A': 'N/A', HOLD: '보류(HOLD)',
};
export function badge(value, label) {
  if (value === null || value === undefined || value === '') return html`<span class="badge muted">-</span>`;
  return html`<span class="badge ${TONES[value] || 'muted'}">${label || LABELS[value] || value}</span>`;
}

// ---------- 표 ----------
// columns: [{key, label, render?(row), cls?}]
export function table(columns, rows, { empty = '데이터가 없습니다.', rowAttr } = {}) {
  if (!rows || rows.length === 0) return html`<div class="empty">${empty}</div>`;
  return html`<div class="table-wrap"><table class="grid">
    <thead><tr>${columns.map((c) => html`<th class="${c.cls || ''}">${c.label}</th>`)}</tr></thead>
    <tbody>${rows.map((r) => html`<tr ${rowAttr ? raw(rowAttr(r)) : ''}>${columns.map((c) => html`<td class="${c.cls || ''}">${c.render ? c.render(r) : (r[c.key] ?? '-')}</td>`)}</tr>`)}</tbody>
  </table></div>`;
}

// ---------- 토스트 ----------
export function toast(message, tone = 'ok') {
  let box = $('#toasts');
  if (!box) { box = document.createElement('div'); box.id = 'toasts'; document.body.appendChild(box); }
  const el = document.createElement('div');
  el.className = `toast ${tone}`;
  el.textContent = message;
  box.appendChild(el);
  setTimeout(() => el.remove(), tone === 'bad' ? 7000 : 3500);
}

export function errorText(err) {
  if (!err) return '';
  let msg = err.message || String(err);
  if (err.details?.length) msg += ` (${err.details.map((d) => `${d.field ? d.field + ': ' : ''}${d.message}`).join(', ')})`;
  if (err.correlationId && err.status >= 500) msg += ` [상관ID ${err.correlationId}]`;
  return msg;
}
export function showError(err) { toast(errorText(err), 'bad'); }

// ---------- 모달 ----------
export function modal({ title, body, actions = [], wide = false }) {
  return new Promise((resolve) => {
    const wrap = document.createElement('div');
    wrap.className = 'modal-backdrop';
    wrap.innerHTML = String(html`<div class="modal ${wide ? 'wide' : ''}" role="dialog" aria-modal="true" aria-label="${title}">
      <header><h3>${title}</h3><button class="icon-btn" data-close aria-label="닫기">✕</button></header>
      <div class="modal-body">${body}</div>
      <footer>${actions.map((a, i) => html`<button class="btn ${a.primary ? 'primary' : ''} ${a.danger ? 'danger' : ''}" data-action="${i}">${a.label}</button>`)}</footer>
    </div>`);
    document.body.appendChild(wrap);
    const close = (v) => { wrap.remove(); resolve(v); };
    wrap.addEventListener('click', async (e) => {
      if (e.target === wrap || e.target.closest('[data-close]')) return close(null);
      const btn = e.target.closest('[data-action]');
      if (!btn) return;
      const action = actions[Number(btn.dataset.action)];
      if (!action.onClick) return close(action.value ?? null);
      btn.disabled = true;
      try {
        const result = await action.onClick(wrap);
        if (result !== false) close(result ?? true);
      } catch (err) { showError(err); } finally { btn.disabled = false; }
    });
    const first = wrap.querySelector('input,select,textarea');
    if (first) first.focus();
  });
}

export async function confirmDialog(title, message, danger = false) {
  return modal({ title, body: html`<p>${message}</p>`, actions: [{ label: '취소', value: false }, { label: '확인', primary: !danger, danger, value: true }] });
}

// ---------- 폼 ----------
// fields: [{name, label, type: text|textarea|select|number|date|password|checkbox|file|url, options:[{value,label}], required, value, help, placeholder}]
export function formFields(fields) {
  return html`<div class="form">${fields.map((f) => {
    const id = `f_${f.name}`;
    const req = f.required ? raw(' <span class="req">*</span>') : '';
    let input;
    if (f.type === 'textarea') input = html`<textarea id="${id}" name="${f.name}" rows="${f.rows || 4}" placeholder="${f.placeholder || ''}">${f.value ?? ''}</textarea>`;
    else if (f.type === 'select') input = html`<select id="${id}" name="${f.name}">${(f.options || []).map((o) => html`<option value="${o.value}" ${String(o.value) === String(f.value ?? '') ? 'selected' : ''}>${o.label}</option>`)}</select>`;
    else if (f.type === 'checkbox') input = html`<label class="check"><input type="checkbox" id="${id}" name="${f.name}" ${f.value ? 'checked' : ''}> ${f.checkLabel || ''}</label>`;
    else if (f.type === 'file') input = html`<input type="file" id="${id}" name="${f.name}" ${f.multiple ? 'multiple' : ''} accept="${f.accept || ''}">`;
    else input = html`<input type="${f.type || 'text'}" id="${id}" name="${f.name}" value="${f.value ?? ''}" placeholder="${f.placeholder || ''}" ${f.type === 'number' ? raw('step="any"') : ''} autocomplete="${f.type === 'password' ? 'new-password' : 'off'}">`;
    return html`<div class="field ${f.type === 'textarea' || f.wide ? 'wide' : ''}"><label for="${id}">${f.label}${req}</label>${input}${f.help ? html`<small>${f.help}</small>` : ''}</div>`;
  })}</div>`;
}

export function readForm(root, fields) {
  const out = {};
  for (const f of fields) {
    const el = root.querySelector(`[name="${f.name}"]`);
    if (!el) continue;
    if (f.type === 'checkbox') out[f.name] = el.checked;
    else if (f.type === 'file') out[f.name] = el.files;
    else if (f.type === 'number') out[f.name] = el.value === '' ? null : Number(el.value);
    else out[f.name] = el.value.trim() === '' ? null : el.value.trim();
    if (f.required && (out[f.name] === null || out[f.name] === '' || (f.type === 'file' && !out[f.name]?.length))) {
      throw new Error(`${f.label} 항목은 필수입니다.`);
    }
  }
  return out;
}

export function formModal({ title, fields, submitLabel = '저장', onSubmit, wide = false, intro }) {
  return modal({
    title, wide,
    body: html`${intro || ''}${formFields(fields)}`,
    actions: [{ label: '취소', value: null }, { label: submitLabel, primary: true, onClick: async (root) => onSubmit(readForm(root, fields), root) }],
  });
}

export function opts(list, valueKey = 'value', labelKey = 'label', blank) {
  const out = (list || []).map((x) => (typeof x === 'string' ? { value: x, label: x } : { value: x[valueKey], label: x[labelKey] }));
  return blank !== undefined ? [{ value: '', label: blank }, ...out] : out;
}

export function loading() { return html`<div class="loading">불러오는 중…</div>`; }

export function pager(page, onPage) {
  if (!page || page.total <= page.size) return html``;
  const pages = Math.ceil(page.total / page.size);
  const id = `pg${Math.random().toString(36).slice(2, 8)}`;
  setTimeout(() => {
    const el = document.getElementById(id);
    if (el) on(el, 'button[data-page]', 'click', (e, b) => onPage(Number(b.dataset.page)));
  });
  return html`<div class="pager" id="${id}"><button class="btn sm" data-page="${page.page - 1}" ${page.page <= 1 ? 'disabled' : ''}>이전</button>
    <span>${page.page} / ${pages} (총 ${page.total}건)</span>
    <button class="btn sm" data-page="${page.page + 1}" ${page.page >= pages ? 'disabled' : ''}>다음</button></div>`;
}
