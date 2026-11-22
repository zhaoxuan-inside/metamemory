'use strict';
/* MetaMemory 共享 JS 工具（chg-019 设计系统）：认证/API/DOM/格式化/通知。
   每页面 <script src="/app.js"> 引入后使用 $/el/api/notice/busy/fmt/ago/kpi/pill/table 等。 */
const $ = id => document.getElementById(id);

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function notice(message, error = false) {
  const t = document.querySelector('.toast') || document.body.appendChild(el('div', '', 'toast'));
  t.textContent = message;
  t.className = 'toast show' + (error ? ' error' : '');
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove('show'), 4000);
}

function busy(button, task) {
  if (button) button.disabled = true;
  return Promise.resolve(task()).finally(() => { if (button) button.disabled = false; });
}

function fmt(n) { return n === undefined || n === null ? '—' : Number(n).toLocaleString('zh-CN'); }
function ago(ts) { if (!ts) return '—'; const s = Math.max(0, Date.now() / 1000 - ts); return s < 90 ? `${Math.round(s)}s 前` : s < 5400 ? `${Math.round(s / 60)}m 前` : `${Math.round(s / 3600)}h 前`; }
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }

function pill(text, style) { return Object.assign(el('span', text, 'pill ' + (style || 'default'))); }
function kpi(label, value, cls) { const node = el('div', '', 'kpi' + (cls ? ' ' + cls : '')); node.append(el('b', fmt(value)), el('span', label)); return node; }

function renderTable(container, headers, rows, cellFn) {
  container.replaceChildren();
  if (!rows.length) return container.append(el('p', '暂无数据', 'empty'));
  const table = el('table');
  const head = el('tr');
  headers.forEach(h => head.append(el('th', h)));
  table.append(head);
  rows.forEach(r => {
    const tr = el('tr');
    cellFn(tr, r);
    table.append(tr);
  });
  container.append(table);
}

function authHeaders(token) { return { 'Content-Type': 'application/json', Authorization: 'Bearer ' + token }; }

async function apiFetch(url, token, method = 'GET', body) {
  const response = await fetch(url, {
    method, headers: authHeaders(token),
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || data;
    throw new Error((typeof detail === 'string' ? detail : detail.reason || detail.error) || '请求未完成');
  }
  return data;
}

function displayTime(value) {
  if (!value) return '—';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? value : new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(d);
}

/* ── SVG 图标系统（lucide 风格：24 viewBox / stroke=currentColor / 1.7 线宽）──
   页面写 <i data-icon="名称"></i>，渲染注入 <svg>；MutationObserver 兜底动态节点。 */
const ICONS = {
  dashboard: '<path d="M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z"/>',
  memory: '<path d="M12 5a3 3 0 1 0-5.99.2 3 3 0 0 0-2.3 4.6A3 3 0 0 0 5 15.5a3 3 0 0 0 3.2 4.3A3 3 0 0 0 12 19.8a3 3 0 0 0 3.8.0A3 3 0 0 0 19 15.5a3 3 0 0 0 1.3-5.7 3 3 0 0 0-2.3-4.6A3 3 0 0 0 12 5z"/><path d="M12 5v15"/>',
  document: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6M9 13h6M9 17h6"/>',
  building: '<path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18"/><path d="M2 22h20M10 6h4M10 10h4M10 14h4M10 18h4"/>',
  network: '<circle cx="12" cy="5" r="2.5"/><circle cx="5" cy="19" r="2.5"/><circle cx="19" cy="19" r="2.5"/><path d="M12 7.5v4M12 11.5 6.5 17M12 11.5l5.5 5.5"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  upload: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/>',
  users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8"/>',
  shield: '<path d="M12 22s8-3.6 8-10V5l-8-3-8 3v7c0 6.4 8 10 8 10z"/>',
  key: '<path d="m21 2-2 2m-7.6 7.6a5.5 5.5 0 1 1-7.8 7.8 5.5 5.5 0 0 1 7.8-7.8zm0 0L19 4m-3.5 3.5L18 10"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  database: '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5M3 12a9 3 0 0 0 18 0"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.1 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.9A2 2 0 0 0 16.7 4H7.3a2 2 0 0 0-1.8 1.1z"/>',
  leaf: '<path d="M11 20A7 7 0 0 1 4 13c0-6 6-9 16-9 0 10-4 13-9 16z"/><path d="M4 21c3-5 7-9 12-11"/>',
  arrow_right: '<path d="M5 12h14m-6-6 6 6-6 6"/>',
  send: '<path d="M22 2 11 13M22 2l-7 20-4-9-9-4z"/>',
};
function iconSvg(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.leaf}</svg>`;
}
function renderOneIcon(node) {
  if (node.dataset.rendered) return;
  node.dataset.rendered = '1';
  node.innerHTML = iconSvg(node.dataset.icon);
}
function renderIcons(root) {
  (root || document).querySelectorAll('i[data-icon]').forEach(renderOneIcon);
}
new MutationObserver(muts => {
  for (const m of muts) for (const n of m.addedNodes) {
    if (n.nodeType !== 1) continue;
    if (n.matches('i[data-icon]')) renderOneIcon(n); else renderIcons(n);
  }
}).observe(document.documentElement, { childList: true, subtree: true });
document.addEventListener('DOMContentLoaded', () => {
  renderIcons();
  // 品牌图标（年轮记忆，chg-020）：替换侧栏 brand-mark 占位叶标
  document.querySelectorAll('.brand-mark').forEach(node => { node.innerHTML = BRAND_MARK_SVG; });
});

/* 品牌主标（暗底反转色）：两圈错位生长弧 + 金色树心；几何/色彩归档见 static/icons/。 */
const BRAND_MARK_SVG = `<svg viewBox="0 0 256 256" fill="none" aria-hidden="true"><path fill="#e9f0e6" d="M158.02 240.04 A116 116 0 1 1 240.04 158.02 L216.86 151.81 A92 92 0 1 0 151.81 216.86 Z"/><path fill="#e9f0e6" d="M111.44 66.18 A64 64 0 1 1 66.18 111.44 L89.36 117.65 A40 40 0 1 0 117.65 89.36 Z"/><circle cx="128" cy="128" r="17" fill="#d4a53c"/></svg>`;

/* 页面共享认证令牌（sessionStorage 统一键；跨页单点连接）。 */
const TOKEN_KEY = 'mm_token';
const getToken = () => sessionStorage.getItem(TOKEN_KEY) || '';
const setToken = t => t ? sessionStorage.setItem(TOKEN_KEY, t) : sessionStorage.removeItem(TOKEN_KEY);

/* /api/protocol 网关（ADR-007 查表动作的统一消费面）。 */
async function protocol(action, body, token) {
  return apiFetch('/api/protocol', token || getToken(), 'POST', { action, body: body || {} });
}

/* 顶部连接条：徽章 + 输入框 + 连接按钮；connectFn 拿到 token 后回调。 */
function wireAuthBar(onReady) {
  const badge = $('auth-badge'), input = $('api-key'), button = $('auth-connect');
  const connect = async () => {
    const token = input.value.trim();
    if (!token) return notice('请输入 API Key', true);
    try {
      await protocol('org_list', {}, token);
      setToken(token);
      badge.textContent = '✓ 已连接'; badge.className = 'pill ok';
      input.style.display = 'none'; button.textContent = '✓';
      onReady(token);
    } catch (e) { notice('连接失败: ' + e.message, true); badge.textContent = '✗ 未连接'; badge.className = 'pill bad'; }
  };
  button.onclick = connect;
  input.addEventListener('keydown', e => { if (e.key === 'Enter') connect(); });
  const saved = getToken();
  if (saved) {
    input.value = saved;
    protocol('org_list', {}, saved)
      .then(() => { badge.textContent = '✓ 已连接'; badge.className = 'pill ok'; input.style.display = 'none'; button.textContent = '✓'; onReady(saved); })
      .catch(() => { badge.textContent = '✗ 凭证失效，请重新连接'; badge.className = 'pill bad'; });
  }
}
