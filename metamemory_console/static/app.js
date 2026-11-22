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
