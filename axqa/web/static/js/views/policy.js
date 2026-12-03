// 품질 계획: 정책 버전·영역 가중치·지표 기준·게이트(명세 4.3, 7장)
import { api } from '../lib/api.js';
import { badge, fmtDate, formModal, fresh, html, modal, mount, on, opts, showError, table, toast } from '../lib/ui.js';

export async function render(view, parts, ctx) {
  const pid = ctx.project.id;
  const [list, cat] = await Promise.all([api.get(`/projects/${pid}/policies`), api.get('/metric-catalog')]);
  const selectedId = Number(parts[0]) || list.find((p) => p.status === 'ACTIVE')?.id || list[0]?.id;
  const policy = selectedId ? await api.get(`/policies/${selectedId}`) : null;
  const areaName = Object.fromEntries(cat.areas.map((a) => [a.code, a.name]));
  const box = fresh(view);
  mount(box, html`
    <div class="page-head"><div><h1>품질 정책·지표·게이트</h1>
      <p>기준값과 가중치는 프로젝트별 설정이며, 기본값은 예시입니다. 변경은 새 버전(DRAFT)으로 만들고 승인 시 적용됩니다.</p></div>
      <div class="actions">
        ${ctx.can('policy.manage') && policy ? html`<button class="btn" id="edit">이 버전을 기준으로 새 버전 작성</button>` : ''}
        ${ctx.can('policy.manage') ? html`<button class="btn" id="tpl">템플릿 적용</button>` : ''}
        ${ctx.can('policy.approve') && policy?.status === 'DRAFT' ? html`<button class="btn primary" id="approve">v${policy.version} 승인·적용</button>` : ''}
      </div></div>
    <div class="grid-2">
      <div class="card"><h3>정책 버전</h3>${table([
        { label: '버전', render: (r) => html`<a href="#/policy/${r.id}">v${r.version}</a>` }, { label: '이름', key: 'policy_name' },
        { label: '상태', render: (r) => badge(r.status) }, { label: '변경 사유', render: (r) => html`<span class="small">${r.change_reason || '-'}</span>` },
        { label: '승인', render: (r) => (r.approved_at ? `${r.approved_by_name || ''} ${fmtDate(r.approved_at)}` : '-') },
      ], list)}</div>
      ${policy ? html`<div class="card"><h3>v${policy.version} 영역 가중치 ${badge(policy.status)}</h3>
        <p class="sub">N/A 처리: ${policy.na_redistribution ? '측정되지 않은 영역의 가중치를 측정된 영역에 재분배' : '재분배하지 않음(미측정 영역은 0점 기여)'}</p>
        ${table([{ label: '영역', render: (a) => areaName[a.area_code] || a.area_code }, { label: '가중치(%)', cls: 'num', key: 'weight' }], policy.areas)}</div>` : html`<div class="card empty">정책이 없습니다.</div>`}
    </div>
    ${policy ? html`<div class="card"><h3>지표 및 게이트 기준</h3>
      <p class="sub">HIGHER: 값 &lt; 차단치 → FAIL, 값 &lt; 경고치 → WARN · LOWER: 값 ≥ 차단치 → FAIL, 값 &gt; 경고치 → WARN · 필수 지표 FAIL 은 게이트 FAIL, 필수 지표 미측정은 HOLD</p>
      ${table([
        { label: '지표', render: (m) => html`<strong>${m.metric_name}</strong><br><span class="mono muted">${m.metric_code}</span>` },
        { label: '영역', render: (m) => areaName[m.category] },
        { label: '방향', render: (m) => (m.direction === 'HIGHER' ? '클수록 좋음' : '작을수록 좋음') },
        { label: '목표', cls: 'num', key: 'target_value' }, { label: '경고', cls: 'num', key: 'warning_value' }, { label: '차단', cls: 'num', key: 'blocking_value' },
        { label: '단위', key: 'unit' }, { label: '가중치', cls: 'num', key: 'weight' },
        { label: '필수', render: (m) => (m.mandatory ? badge('HOLD', '필수') : '-') }, { label: '사용', render: (m) => (m.enabled ? '사용' : badge('DISABLED', '미사용')) },
        { label: '산식', render: (m) => html`<span class="small">${m.formula_definition}</span>` },
      ], policy.metrics)}</div>` : ''}`);

  box.querySelector('#approve')?.addEventListener('click', async () => {
    const ok = await modal({ title: '정책 승인', body: html`<p>v${policy.version} 을 승인하면 현재 활성 정책은 RETIRED 되고 즉시 점수가 재계산됩니다. 이전 점수와는 기준이 달라 직접 비교할 수 없습니다.</p>`,
      actions: [{ label: '취소' }, { label: '승인', primary: true, onClick: () => api.post(`/policies/${policy.id}/approve`) }] });
    if (ok) { toast('승인했습니다.'); render(view, [String(policy.id)], ctx); }
  });
  box.querySelector('#tpl')?.addEventListener('click', async () => {
    const r = await formModal({
      title: '템플릿으로 새 버전 작성',
      fields: [{ name: 'template_code', label: '템플릿', type: 'select', options: opts(cat.templates, 'code', 'name') },
        { name: 'change_reason', label: '변경 사유', required: true, type: 'textarea' }],
      onSubmit: (v) => api.post(`/projects/${pid}/policies`, v),
    });
    if (r) { toast(`v${r.version} 초안을 만들었습니다. 검토 후 승인하세요.`); ctx.go(`policy/${r.id}`); }
  });
  box.querySelector('#edit')?.addEventListener('click', () => editor(view, ctx, policy, cat, areaName));
}

async function editor(view, ctx, policy, cat, areaName) {
  const box = fresh(view);
  const metrics = policy.metrics.map((m) => ({ ...m }));
  const areas = Object.fromEntries(policy.areas.map((a) => [a.area_code, a.weight]));
  const known = new Set(metrics.map((m) => m.metric_code));
  const addable = cat.metrics.filter((m) => !known.has(m.metric_code));
  const num = (name, v) => html`<input type="number" step="any" name="${name}" value="${v}">`;
  mount(box, html`
    <div class="page-head"><div><h1>새 정책 버전 작성 (v${policy.version} 기준)</h1><p>저장하면 DRAFT 버전이 생성됩니다. 승인 권한자가 승인해야 적용됩니다.</p></div>
      <div class="actions"><a class="btn" href="#/policy/${policy.id}">취소</a><button class="btn primary" id="save">초안 저장</button></div></div>
    <div class="card"><h3>기본 정보</h3><div class="form">
      <div class="field"><label>정책 이름</label><input name="policy_name" value="${policy.policy_name}"></div>
      <div class="field"><label>N/A 가중치 재분배</label><select name="na_redistribution"><option value="1" ${policy.na_redistribution ? 'selected' : ''}>재분배</option><option value="0" ${policy.na_redistribution ? '' : 'selected'}>재분배 안 함</option></select></div>
      <div class="field wide"><label>변경 사유 <span class="req">*</span></label><textarea name="change_reason" rows="2"></textarea></div></div></div>
    <div class="card"><h3>영역 가중치 (합계 100) <span id="wsum" class="small"></span></h3><div class="grid-4">
      ${cat.areas.map((a) => html`<div class="field"><label>${a.name}</label><input type="number" step="any" min="0" name="area_${a.code}" value="${areas[a.code] ?? 0}"></div>`)}</div>
      <p class="sub">가중치 0 인 영역은 정책에서 제외됩니다(해당 영역 지표도 함께 제외).</p></div>
    <div class="card"><h3>지표 기준 ${addable.length ? html`<select id="add-metric"><option value="">+ 지표 추가</option>${addable.map((m) => html`<option value="${m.metric_code}">${m.metric_name} (${areaName[m.category]})</option>`)}</select>` : ''}</h3>
      <div class="table-wrap"><table class="grid"><thead><tr><th>지표</th><th>방향</th><th>목표</th><th>경고</th><th>차단</th><th>가중치</th><th>필수</th><th>사용</th></tr></thead>
      <tbody id="mrows">${metrics.map((m, i) => html`<tr>
        <td><strong>${m.metric_name}</strong><br><span class="mono muted">${m.metric_code} · ${areaName[m.category]}</span></td>
        <td>${m.direction === 'HIGHER' ? '↑' : '↓'}</td>
        <td>${num(`t_${i}`, m.target_value)}</td><td>${num(`w_${i}`, m.warning_value)}</td><td>${num(`b_${i}`, m.blocking_value)}</td><td>${num(`g_${i}`, m.weight)}</td>
        <td><input type="checkbox" name="m_${i}" ${m.mandatory ? 'checked' : ''}></td><td><input type="checkbox" name="e_${i}" ${m.enabled ? 'checked' : ''}></td></tr>`)}</tbody></table></div></div>`);
  const sumEl = box.querySelector('#wsum');
  const updateSum = () => {
    const s = cat.areas.reduce((a, ar) => a + Number(box.querySelector(`[name=area_${ar.code}]`).value || 0), 0);
    sumEl.textContent = `현재 합계 ${s}`;
    sumEl.className = `small ${Math.abs(s - 100) < 0.001 ? 'diff-pos' : 'diff-neg'}`;
  };
  on(box, 'input[name^=area_]', 'input', updateSum);
  updateSum();
  box.querySelector('#add-metric')?.addEventListener('change', (e) => {
    const m = cat.metrics.find((x) => x.metric_code === e.target.value);
    if (!m) return;
    policy.metrics = [...readMetrics(box, metrics), { ...m, weight: 1, enabled: true }];
    editor(view, ctx, { ...policy, policy_name: box.querySelector('[name=policy_name]').value, areas: cat.areas.map((a) => ({ area_code: a.code, weight: Number(box.querySelector(`[name=area_${a.code}]`).value || 0) })) }, cat, areaName);
  });
  box.querySelector('#save').addEventListener('click', async () => {
    const areaList = cat.areas.map((a) => ({ area_code: a.code, weight: Number(box.querySelector(`[name=area_${a.code}]`).value || 0) })).filter((a) => a.weight > 0);
    const codes = new Set(areaList.map((a) => a.area_code));
    const definition = {
      policy_name: box.querySelector('[name=policy_name]').value,
      na_redistribution: box.querySelector('[name=na_redistribution]').value === '1',
      areas: areaList, metrics: readMetrics(box, metrics).filter((m) => codes.has(m.category)),
    };
    try {
      const r = await api.post(`/projects/${ctx.project.id}/policies`, { definition, change_reason: box.querySelector('[name=change_reason]').value });
      toast(`v${r.version} 초안을 저장했습니다.`);
      ctx.go(`policy/${r.id}`);
    } catch (e) { showError(e); }
  });
}

function readMetrics(box, metrics) {
  return metrics.map((m, i) => ({
    ...m,
    target_value: Number(box.querySelector(`[name=t_${i}]`).value), warning_value: Number(box.querySelector(`[name=w_${i}]`).value),
    blocking_value: Number(box.querySelector(`[name=b_${i}]`).value), weight: Number(box.querySelector(`[name=g_${i}]`).value),
    mandatory: box.querySelector(`[name=m_${i}]`).checked, enabled: box.querySelector(`[name=e_${i}]`).checked,
  }));
}

// 품질 계획서(품질보증계획서) 버전 관리: 문서 원본은 증적으로 보관되고 SHA-256 으로 무결성을 확인한다
export async function renderPlans(view, _parts, ctx) {
  const pid = ctx.project.id;
  const rows = await api.get(`/projects/${pid}/quality-plans`);
  const box = fresh(view);
  const current = rows.find((r) => r.status === 'APPROVED');
  mount(box, html`<div class="page-head"><div><h1>품질 계획서</h1>
      <p>품질보증계획서·시험계획서 등 문서를 버전으로 관리합니다. 새 버전은 DRAFT 로 등록되고, 승인하면 이전 승인본은 RETIRED 로 바뀝니다.</p></div>
      <div class="actions">${ctx.can('policy.manage') ? html`<button class="btn primary" id="add">+ 새 버전 등록</button>` : ''}</div></div>
    ${current ? html`<div class="card"><h3>현재 승인본: v${current.version} ${current.title}</h3>
      <p class="sub">승인 ${current.approved_by_name || ''} ${fmtDate(current.approved_at)}${current.file_name ? html` · 문서 <a href="/api/v1/evidence/${current.evidence_id}/download">${current.file_name}</a>` : ''}</p>
      ${current.summary ? html`<p class="pre-wrap">${current.summary}</p>` : ''}</div>` : html`<div class="card empty">승인된 품질 계획서가 없습니다.</div>`}
    <div class="card"><h3>버전 이력</h3>${table([
      { label: '버전', render: (r) => `v${r.version}` }, { label: '제목', key: 'title' }, { label: '상태', render: (r) => badge(r.status) },
      { label: '변경 사유', render: (r) => html`<span class="small">${r.change_reason}</span>` },
      { label: '문서', render: (r) => (r.file_name ? html`<a href="/api/v1/evidence/${r.evidence_id}/download">${r.file_name}</a><br><span class="mono small muted" title="SHA-256">${(r.sha256 || '').slice(0, 16)}…</span>` : '-') },
      { label: '등록', render: (r) => `${r.created_by_name || ''} ${fmtDate(r.created_at)}` },
      { label: '승인', render: (r) => (r.approved_at ? `${r.approved_by_name || ''} ${fmtDate(r.approved_at)}` : '-') },
      { label: '', render: (r) => (r.status === 'DRAFT' && ctx.can('policy.approve') ? html`<button class="btn sm primary" data-approve="${r.id}">승인</button>` : '') },
    ], rows, { empty: '등록된 계획서가 없습니다.' })}</div>`);
  const reload = () => renderPlans(view, _parts, ctx);
  box.querySelector('#add')?.addEventListener('click', async () => {
    const fields = [
      { name: 'title', label: '제목', required: true, value: current?.title || '품질보증계획서' },
      { name: 'change_reason', label: '변경 사유', required: true, placeholder: rows.length ? '예: 2차 범위 변경 반영' : '최초 작성' },
      { name: 'summary', label: '요약(선택)', type: 'textarea' },
      { name: 'file', label: '문서 파일(선택)', type: 'file', accept: '.docx,.hwp,.hwpx,.pdf,.xlsx,.pptx,.md' },
    ];
    const r = await formModal({ title: '품질 계획서 새 버전', fields, submitLabel: '등록', onSubmit: (v) => {
      const fd = new FormData();
      fd.append('title', v.title); fd.append('change_reason', v.change_reason);
      if (v.summary) fd.append('summary', v.summary);
      if (v.file?.length) fd.append('file', v.file[0]);
      return api.upload(`/projects/${pid}/quality-plans`, fd);
    } });
    if (r) { toast(`v${r.version} 을 등록했습니다.`); reload(); }
  });
  on(box, '[data-approve]', 'click', async (_e, b) => {
    try { await api.post(`/quality-plans/${b.dataset.approve}/approve`); toast('승인했습니다.'); reload(); } catch (e) { showError(e); }
  });
}
