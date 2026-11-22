'use strict';
/* 运维监控页（chg-014）：operator 凭证 + /api/ops/* 代理。Key 仅内存；面板数据全部来自持久面。 */
let token = '', timer = null;
const $ = id => document.getElementById(id);
function el(tag, text, className) { const node = document.createElement(tag); if (text !== undefined) node.textContent = text; if (className) node.className = className; return node; }
function fmt(n) { if (n === undefined || n === null) return '—'; const v = Number(n); return Number.isInteger(v) ? v.toLocaleString('zh-CN') : v.toFixed(2); }
function ago(ts) { if (!ts) return '—'; const s = Math.max(0, Date.now() / 1000 - ts); return s < 90 ? `${Math.round(s)}s 前` : `${Math.round(s / 60)}m 前`; }
function heartState(ts, stale = 120) { return ts && Date.now() / 1000 - ts < stale ? 'ok' : 'bad'; }

async function api(path, method = 'GET', body) {
  const response = await fetch(path, { method, headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token }, cache: 'no-store', body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) { const detail = data.detail || data; throw new Error((typeof detail === 'string' ? detail : detail.reason || detail.error) || '请求未完成'); }
  return data;
}

function kpi(label, value, cls) { const node = el('div', undefined, 'kpi'); const b = el('b', fmt(value)); if (cls) b.className = cls; node.append(b, el('span', label)); return node; }

async function loadOverview() {
  const data = await api('/api/ops/overview');
  const kpis = $('kpis'); kpis.replaceChildren();
  const status = data.tasks_by_status || {};
  kpis.append(kpi('pending 任务', status.pending || 0), kpi('running 任务', status.running || 0),
    kpi('failed 任务', status.failed || 0, (status.failed || 0) > 0 ? 'bad' : undefined),
    kpi('episodes 原文', (data.store || {}).episodes), kpi('entries 原子', (data.store || {}).entries),
    kpi('图边', (data.store || {}).edges), kpi('复核挂起', (data.store || {}).review_pending, (data.store || {}).review_pending > 0 ? 'warn' : undefined));
  const counters = (data.process_metrics || {}).counters || {};
  const err = counters['fw_errors_total'] || 0, abstain = counters['fw_abstain_total'] || 0;
  kpis.append(kpi('错误计数', err, err > 0 ? 'warn' : undefined), kpi('弃权计数', abstain));
  const cell = data.cell || {};
  $('cell-meta').textContent = `cell_id=${cell.cell_id || 'local'} mode=${cell.mode || 'single'}（单 cell 验收档；多 cell 聚合依赖指标推送开启）`;
}

async function loadCells() {
  const data = await api('/api/ops/cells');
  const root = $('cells'); root.replaceChildren();
  const cells = data.cells || [];
  if (!cells.length) return root.append(el('p', '尚无 cell 状态上报（POST /v1/ops/ingest）。单 cell 部署可在 ingest 后可见。', 'empty'));
  const table = el('table'); const head = el('tr');
  ['cell', 'role', '上报', '租户', 'episodes', 'entries', '存储', 'worker'].forEach(h => head.append(el('th', h)));
  table.append(head);
  for (const c of cells) {
    const tr = el('tr');
    const fresh = heartState(c.reported_at, 300);
    const seenCell = el('td'); seenCell.append(el('span', ago(c.reported_at), 'pill ' + fresh));
    tr.append(el('td', c.cell_id), el('td', c.role || '-'), seenCell,
      el('td', fmt(c.tenants)), el('td', fmt(c.episodes)), el('td', fmt(c.entries)), el('td', fmt(c.storage_bytes)), el('td', fmt(c.workers_alive)));
    table.append(tr);
  }
  root.append(table);
}

async function loadQueues() {
  const data = await api('/api/ops/queues');
  const root = $('queues'); root.replaceChildren();
  const rows = data.by_priority || [];
  if (!rows.length) return root.append(el('p', '队列空（无 pending/running/waiting 任务）。', 'empty'));
  const table = el('table'); const head = el('tr'); ['priority', 'status', '深度'].forEach(h => head.append(el('th', h))); table.append(head);
  for (const r of rows) { const tr = el('tr'); tr.append(el('td', String(r.priority)), el('td', r.status), el('td', fmt(r.count))); table.append(tr); }
  root.append(table);
  const hb = data.heartbeats || {};
  const hbRoot = el('div');
  const workerKeys = Object.keys(hb).filter(k => k.startsWith('worker.heartbeat.'));
  hbRoot.append(el('p', workerKeys.length ? `worker 存活: ${workerKeys.length}` : '无 worker 心跳（worker 未运行或未配置）', 'meta'));
  const schedKeys = Object.keys(hb).filter(k => k.startsWith('schedule.'));
  if (schedKeys.length) schedKeys.forEach(k => hbRoot.append(el('p', `${k} → ${ago(hb[k])}`, 'meta')));
  root.append(hbRoot, el('p', `死信步骤: ${fmt(data.dead_letter_steps)}`, 'meta'));
  const review = $('review'); review.replaceChildren();
  const pending = data.review_queue || [];
  if (!pending.length) return review.append(el('p', '复核队列无挂起项。', 'empty'));
  const reviewTable = el('table'); const reviewHead = el('tr'); ['reason', 'task', 'node', '时间'].forEach(h => reviewHead.append(el('th', h))); reviewTable.append(reviewHead);
  for (const r of pending.slice(0, 20)) { const tr = el('tr'); tr.append(el('td', r.reason_code), el('td', (r.task_id || '').slice(0, 15) + '…'), el('td', r.node_id || ''), el('td', r.created_at || '')); reviewTable.append(tr); }
  review.append(reviewTable, el('p', `共 ${pending.length} 条挂起（展示前 20）。`, 'meta'));
}

async function loadMetering() {
  const data = await api('/api/ops/metering');
  const root = $('metering'); root.replaceChildren();
  const dims = data.by_dimension || {};
  const keys = Object.keys(dims);
  if (!keys.length) return root.append(el('p', '尚无计量事件（add/search/模型调用产生）。', 'empty'));
  const table = el('table'); const head = el('tr'); ['维度', '总量', '事件数'].forEach(h => head.append(el('th', h))); table.append(head);
  for (const k of keys.sort()) { const tr = el('tr'); tr.append(el('td', k), el('td', fmt(dims[k].total)), el('td', fmt(dims[k].events))); table.append(tr); }
  root.append(table);
  const top = data.top_llm_tenants || [];
  if (top.length) { const p = el('p', 'llm.tokens 头部: ' + top.slice(0, 3).map(t => `${(t.tenant_id || '').slice(0, 10)}…=${fmt(t.quantity)}`).join(' / '), 'meta'); root.append(p); }
}

async function loadAudit() {
  const data = await api('/api/ops/audit');
  const root = $('audit'); root.replaceChildren();
  const head = data.chain_head;
  root.append(el('p', `记录总数: ${fmt(data.records)}`));
  if (head) { const chainLine = el('p', undefined, 'meta'); chainLine.append(el('code', `链头 ${head.record_hash.slice(0, 24)}… @ ${head.logged_at}`)); root.append(chainLine); }
  else root.append(el('p', '审计链为空。', 'meta'));
}

async function refresh() {
  try {
    await Promise.all([loadOverview(), loadCells(), loadQueues(), loadMetering(), loadAudit()]);
    $('stamp').textContent = '更新于 ' + new Date().toLocaleTimeString('zh-CN');
  } catch (error) {
    $('stamp').textContent = '刷新失败: ' + error.message;
    if (/凭证|operator|403|401/.test(error.message)) { logout(); }
  }
}

function logout() {
  token = ''; if (timer) clearInterval(timer); timer = null;
  $('workspace').hidden = true; $('auth').hidden = false; $('key').value = '';
}

$('key-form').addEventListener('submit', event => {
  event.preventDefault();
  token = $('key').value.trim();
  if (!token) return;
  $('auth').hidden = true; $('workspace').hidden = false;
  refresh();
  if (timer) clearInterval(timer);
  timer = setInterval(() => { if ($('auto').checked) refresh(); }, 5000);
});
$('refresh').addEventListener('click', refresh);
$('verify').addEventListener('click', async () => {
  $('verify').disabled = true;
  try { const out = await api('/api/audit/verify'); $('verify-out').textContent = '验证结果: ' + JSON.stringify(out); }
  catch (error) { $('verify-out').textContent = '验证失败: ' + error.message; }
  finally { $('verify').disabled = false; }
});
