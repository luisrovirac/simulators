// =====================================================================
//  Consola de AWS simulada — SPA (rutas con #)
//   #/                      Console Home            #/services            Todos los servicios
//   #/s/<svc>/<type>        lista                   #/s/<svc>/<type>/create   crear
//   #/s/<svc>/<type>/<id>   detalle (id numérico o r:<nombre|id>)   …/<id>/edit   editar
//   #/billing · #/costexplorer · #/pricing · #/cloudtrail · #/cloudwatch/metrics · #/cloudwatch/insights · #/settings
// =====================================================================
import {
  SERVICES, CATEGORIES, TYPES, getType, getService, REGIONS, REGION_CODES, regionLabel, fieldVisible, EKS_EXTENDED,
  nextEksVersion, addonVersion, formatAccount, EKS_ADDONS,
} from './registry.js';
import { t, L, setLang, getLang } from './i18n.js';
import { startIcons } from './iconify.js';
import { Shell } from './shell.js';
import { buildCommand, AwsCli, logLines } from './cli.js';

const state = {
  settings: {}, accounts: [], identity: {}, account: '123456789012', region: 'eu-west-1',
  listUi: {}, timer: null, seq: 0, shellOpen: false, summary: null, notifications: [],
};

// ---------------------------------------------------------------- API
async function api(method, url, body) {
  const res = await fetch('/api/aws' + url, { method, headers: { 'Content-Type': 'application/json', 'X-Lang': getLang() }, body: body ? JSON.stringify(body) : undefined });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) { const e = new Error(j.error?.message || res.statusText); e.status = res.status; throw e; }
  return j;
}
const API = { get: (u) => api('GET', u), post: (u, b) => api('POST', u, b || {}), put: (u, b) => api('PUT', u, b || {}), del: (u) => api('DELETE', u) };
const A = () => `/accounts/${encodeURIComponent(state.account)}`;
const listOf = (type, region) => API.get(`${A()}/resources?type=${type}&region=${encodeURIComponent(region || state.region)}`);

// ---------------------------------------------------------------- Utilidades
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ms = (name, cls = '') => `<span class="ms ${cls}">${name}</span>`;
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const money = (n, d = 2) => `$${Number(n || 0).toLocaleString(getLang() === 'es' ? 'es-ES' : 'en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`;
const fmtDate = (s) => { if (!s) return '—'; const d = new Date(s); return isNaN(d) ? esc(s) : d.toLocaleString(getLang() === 'es' ? 'es-ES' : 'en-US', { dateStyle: 'medium', timeStyle: 'short' }); };
const hash = (s) => { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };
const svcOfType = (tp) => getService(tp.service);
const isGlobal = (tp) => !!tp.global;
const typeRoute = (tp) => `#/s/${tp.service}/${tp.id}`;
const resRoute = (tp, r) => `${typeRoute(tp)}/${r.id}`;
const refRoute = (typeKey, v) => { const tp = getType(typeKey); return tp ? `${typeRoute(tp)}/r:${encodeURIComponent(v)}` : '#/'; };
const singular = (tp) => L(tp.singular);
const nameLabel = (tp) => (tp.nameLabel ? L(tp.nameLabel) : t('name'));
function statusClass(s) {
  const v = String(s || '');
  if (/IN_PROGRESS|^pending|ing$|ING$|^PENDING|Pending|^Creating|^Updating|^Deleting|^Starting|RUNNING$|^PENDING_VALIDATION/.test(v) && !/^(Logging|running|Running)$/.test(v)) return 'prog';
  if (/^(ALARM|failed|FAILED|Failed|Unhealthy|error|ERROR|CRITICAL|HIGH|DEGRADED|Inactive|INACTIVE|expired|EXPIRED|REVOKED|ROLLBACK_COMPLETE|.*_FAILED|Rejected|rejected|TIMED_OUT|ABORTED)$/.test(v)) return 'err';
  if (/^(stopped|Disabled|DISABLED|terminated|INSUFFICIENT_DATA|deleted|Closed|SUSPENDED|Stopped|Suspended|PendingDeletion|PendingConfirmation|PENDING_ACCEPTANCE|Archived|Draft)$/.test(v)) return v === 'PendingDeletion' ? 'warn' : 'off';
  if (/^(MEDIUM|Medium|WARNING|warning|NOTIFIED|DRIFTED|Low|LOW)$/.test(v)) return 'warn';
  return 'ok';
}
const statusHtml = (r) => (r.status ? `<span class="st ${r.transitioning ? 'prog' : statusClass(r.status)}">${esc(r.status)}${r.transitioning && r.target_status ? ` → ${esc(r.target_status)}` : ''}</span>` : '—');
function flash(kind, text, ttl = 6000) {
  const bar = $('#flashbar');
  const el = document.createElement('div');
  el.className = `flash ${kind}`;
  el.innerHTML = `${ms(kind === 'ok' ? 'check_circle' : kind === 'err' ? 'error' : 'info')}<div class="txt">${esc(text)}</div><button type="button">${ms('close', 'sm')}</button>`;
  el.querySelector('button').onclick = () => el.remove();
  bar.appendChild(el);
  if (ttl) setTimeout(() => el.remove(), kind === 'err' ? ttl * 2 : ttl);
}
async function copyText(s) { try { await navigator.clipboard.writeText(s); flash('info', t('copied'), 2000); } catch { /* sin portapapeles */ } }
window.__copy = (s) => copyText(decodeURIComponent(s));
const copyBtn = (v) => `<span class="copy" title="${esc(t('copy'))}" onclick="__copy('${encodeURIComponent(String(v))}')">${ms('content_copy', 'sm')}</span>`;
function fmtValue(f, v, r) {
  if (v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length)) return '—';
  if (f.type === 'password' || f.secret) return '••••••••';
  if (f.type === 'bool') return v ? t('on') : t('off');
  if (f.type === 'ref') return `<a href="${refRoute(f.ref, v)}">${esc(v)}</a>`;
  if (f.refList) return v.map((x) => `<a href="${refRoute(f.refList, x)}">${esc(x)}</a>`).join(', ');
  if (f.type === 'kv') return Object.entries(v).map(([k, x]) => `<span class="chip">${esc(k)}${x !== '' ? ` = ${esc(x)}` : ''}</span>`).join('') || '—';
  if (Array.isArray(v)) return v.map((x) => `<span class="chip">${esc(x)}</span>`).join('');
  if (f.type === 'code' || f.json) return `<div class="json-view">${esc(f.json ? prettyJson(v) : v)}</div>`;
  if (f.link) return `<a href="${esc(String(v).startsWith('http') ? v : 'https://' + v)}" target="_blank" rel="noopener">${esc(v)}</a>`;
  if (f.mono) return `<span class="mono">${esc(v)}</span>${copyBtn(v)}`;
  void r;
  return esc(v);
}
const prettyJson = (s) => { try { return JSON.stringify(JSON.parse(s), null, 2); } catch { return s; } };

// ---------------------------------------------------------------- Ajustes
let saveTimer = null;
function saveSettings(patch) {
  Object.assign(state.settings, patch);
  clearTimeout(saveTimer);
  const p = { ...patch };
  saveTimer = setTimeout(() => API.put('/settings', p).catch(() => {}), 150);
}
function visitService(id) {
  const rec = [id, ...(state.settings.recent || []).filter((x) => x !== id)].slice(0, 8);
  if (JSON.stringify(rec) !== JSON.stringify(state.settings.recent)) { saveSettings({ recent: rec }); renderFavbar(); }
}
function toggleFav(id) {
  const f = state.settings.favorites || [];
  saveSettings({ favorites: f.includes(id) ? f.filter((x) => x !== id) : [...f, id] });
  renderFavbar();
}

// ---------------------------------------------------------------- Marco: barra superior, favoritos, CloudShell
const AWS_LOGO = '<svg viewBox="0 0 60 36" xmlns="http://www.w3.org/2000/svg"><text x="2" y="20" font-family="Arial,Helvetica,sans-serif" font-weight="700" font-size="21" fill="#fff">aws</text><path d="M5 25c13 8 34 8 46 0" stroke="#ff9900" stroke-width="3.5" fill="none" stroke-linecap="round"/><path d="M47 22l5 3-4 4" stroke="#ff9900" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function renderFrame() {
  document.getElementById('app').innerHTML = `
    <header class="topbar">
      <a class="logo" href="#/" title="${esc(t('console_home'))}">${AWS_LOGO}</a>
      <button class="tb-btn" id="tb-services" type="button">${ms('apps')}${esc(t('services'))}</button>
      <div class="tb-search">${ms('search')}<input id="tb-search" type="search" autocomplete="off" placeholder="${esc(t('search_ph'))}"></div>
      <span class="tb-spacer"></span>
      <button class="tb-btn" id="tb-shell" type="button" title="CloudShell">${ms('terminal')}</button>
      <button class="tb-btn" id="tb-notif" type="button" title="${esc(t('notifications'))}">${ms('notifications')}</button>
      <button class="tb-btn" id="tb-help" type="button" title="${esc(t('help'))}">${ms('help')}</button>
      <a class="tb-btn" href="#/settings" title="${esc(t('settings'))}">${ms('settings')}</a>
      <span class="tb-sep"></span>
      <button class="tb-btn" id="tb-region" type="button"></button>
      <button class="tb-btn" id="tb-account" type="button"></button>
    </header>
    <nav class="favbar" id="favbar"></nav>
    <div class="sim-banner">${ms('info', 'sm')}<span id="sim-note"></span></div>
    <div class="layout"><aside class="sidenav closed" id="sidenav"></aside><main class="content" id="content"></main></div>
    <section class="shell" id="shell"></section>
    <div class="flashbar" id="flashbar"></div>`;
  $('#tb-services').onclick = (e) => { e.stopPropagation(); toggleServicesMenu(); };
  $('#tb-region').onclick = (e) => { e.stopPropagation(); regionMenu(e.currentTarget); };
  $('#tb-account').onclick = (e) => { e.stopPropagation(); accountMenu(e.currentTarget); };
  $('#tb-notif').onclick = (e) => { e.stopPropagation(); notifMenu(e.currentTarget); };
  $('#tb-help').onclick = (e) => { e.stopPropagation(); helpMenu(e.currentTarget); };
  $('#tb-shell').onclick = () => toggleShell();
  setupSearch();
  document.addEventListener('click', closeMenus);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeMenus();
    if (e.altKey && (e.key === 's' || e.key === 'S')) { e.preventDefault(); $('#tb-search').focus(); }
  });
}
function renderTopbar() {
  const tp = currentType();
  const global = tp ? isGlobal(tp) : currentService()?.global;
  $('#tb-region').innerHTML = global ? `${ms('language')}${esc(t('global'))}${ms('arrow_drop_down', 'sm')}` : `${esc((/\(([^)]+)\)/.exec(L(regionLabel(state.region))) || [])[1] || L(regionLabel(state.region)))} <span style="color:#aab7b8">${esc(state.region)}</span> ${ms('arrow_drop_down', 'sm')}`;
  $('#tb-region').title = global ? t('global_note') : state.region;
  const acc = state.accounts.find((a) => a.id === state.account);
  $('#tb-account').innerHTML = `${esc(state.settings.iam_user || 'user')} @ ${esc(acc?.alias || formatAccount(state.account))} ${ms('arrow_drop_down', 'sm')}`;
  $('#sim-note').textContent = t('simulator_note');
  renderFavbar();
}
function renderFavbar() {
  const fav = (state.settings.favorites || []).map(getService).filter(Boolean);
  $('#favbar').innerHTML = fav.length
    ? fav.map((s) => `<a href="#/s/${s.id}">${ms(s.icon)}${esc(L(s.short ? { en: s.short, es: s.short } : s.label))}</a>`).join('')
    : `<span class="muted small" style="color:#8d99a8">${ms('star_rate', 'sm')} ${esc(t('add_favorite'))}</span>`;
}
function closeMenus() { $$('.dropdown, .svc-menu').forEach((x) => x.remove()); }
function dropdown(anchor, html, cls = '') {
  closeMenus();
  const d = document.createElement('div');
  d.className = `dropdown ${cls}`;
  d.innerHTML = html;
  document.body.appendChild(d);
  const r = anchor.getBoundingClientRect();
  d.style.top = `${r.bottom + 4}px`;
  const left = Math.min(r.left, window.innerWidth - d.offsetWidth - 8);
  d.style.left = `${Math.max(8, left)}px`;
  d.addEventListener('click', (e) => e.stopPropagation());
  return d;
}
function regionMenu(anchor) {
  const groups = {};
  for (const r of REGIONS) { const g = r.code.split('-')[0]; (groups[g] ||= []).push(r); }
  const name = { us: 'United States', eu: 'Europe', ap: 'Asia Pacific', sa: 'South America', ca: 'Canada', me: 'Middle East', af: 'Africa', il: 'Israel', mx: 'Mexico' };
  const d = dropdown(anchor, `<div class="dd-title">${esc(t('select_region'))}</div>${Object.entries(groups).map(([g, rs]) => `<div class="dd-title" style="padding-top:8px">${esc(name[g] || g)}</div>${rs.map((r) => `<a class="dd-item ${r.code === state.region ? 'cur' : ''}" data-r="${r.code}">${r.code === state.region ? ms('check', 'sm') : '<span style="width:16px"></span>'}${esc(L(r.label))}<span class="sub">${r.code}</span></a>`).join('')}`).join('')}`, 'regions');
  d.addEventListener('click', (e) => {
    const a = e.target.closest('[data-r]'); if (!a) return;
    setRegion(a.dataset.r); closeMenus();
  });
}
function setRegion(r) {
  if (!REGION_CODES.includes(r) || r === state.region) return;
  state.region = r; saveSettings({ region: r });
  shell?.refreshPrompt();
  renderTopbar(); render();
}
function accountMenu(anchor) {
  const cur = state.accounts.find((a) => a.id === state.account);
  const d = dropdown(anchor, `
    <div class="dd-title">${esc(t('account_id'))}</div>
    <div class="dd-item">${ms('badge', 'sm')}<span class="mono">${esc(formatAccount(state.account))}</span>${copyBtn(state.account)}</div>
    <div class="dd-item">${ms('person', 'sm')}${esc(state.settings.iam_user)} <span class="sub">IAM user</span></div>
    <div class="dd-item">${ms('account_tree', 'sm')}${esc(cur?.name || '')} <span class="sub">${cur?.is_management ? 'Management account' : 'Member account'}</span></div>
    <hr><div class="dd-title">${esc(t('switch_account'))}</div>
    ${state.accounts.map((a) => `<a class="dd-item ${a.id === state.account ? 'cur' : ''}" data-acc="${a.id}">${a.id === state.account ? ms('check', 'sm') : '<span style="width:16px"></span>'}${esc(a.name)}<span class="sub mono">${formatAccount(a.id)}</span></a>`).join('')}
    <hr><a class="dd-item" href="#/s/organizations/accounts">${ms('account_tree', 'sm')}AWS Organizations</a>
    <a class="dd-item" href="#/billing">${ms('payments', 'sm')}Billing and Cost Management</a>
    <a class="dd-item" href="#/settings">${ms('settings', 'sm')}${esc(t('settings'))}</a>`);
  d.addEventListener('click', (e) => {
    const a = e.target.closest('[data-acc]');
    if (a) { state.account = a.dataset.acc; saveSettings({ account: a.dataset.acc }); closeMenus(); renderTopbar(); location.hash = '#/'; render(); flash('info', `${t('switch_account')}: ${formatAccount(a.dataset.acc)}`); return; }
    if (e.target.closest('a[href]')) closeMenus();
  });
}
async function notifMenu(anchor) {
  const ev = await API.get(`${A()}/activity?limit=10`).catch(() => []);
  dropdown(anchor, `<div class="dd-title">${esc(t('notifications'))}</div>${ev.length ? ev.map((e) => `<a class="dd-item" href="#/cloudtrail">${ms(e.error ? 'error' : 'check_circle', 'sm')}<span>${esc(e.event_name)} <span class="muted">${esc(e.name)}</span><br><span class="small muted">${esc(e.region)} · ${fmtDate(e.ts)}</span></span></a>`).join('') : `<div class="dd-item muted">${esc(t('no_notifications'))}</div>`}`);
}
function helpMenu(anchor) {
  dropdown(anchor, `<div class="dd-title">${esc(t('help'))}</div>
    <div class="dd-item" style="display:block;max-width:360px;white-space:normal">${esc(t('tip_text'))}</div><hr>
    <a class="dd-item" data-cmd="aws eks list-clusters">${ms('terminal', 'sm')}aws eks list-clusters</a>
    <a class="dd-item" data-cmd="eksctl get clusters --all-regions">${ms('terminal', 'sm')}eksctl get clusters --all-regions</a>
    <a class="dd-item" data-cmd="aws help">${ms('terminal', 'sm')}aws help</a>`).addEventListener('click', (e) => {
    const a = e.target.closest('[data-cmd]'); if (a) { closeMenus(); runInShell(a.dataset.cmd); }
  });
}
function toggleServicesMenu(cat = null) {
  if ($('.svc-menu') && !cat) { closeMenus(); return; }
  closeMenus();
  const m = document.createElement('div');
  m.className = 'svc-menu';
  const draw = (c) => {
    const svcs = c === 'recent' ? (state.settings.recent || []).map(getService).filter(Boolean) : c === 'fav' ? (state.settings.favorites || []).map(getService).filter(Boolean) : c === 'all' ? [...SERVICES].sort((a, b) => L(a.label).localeCompare(L(b.label))) : SERVICES.filter((s) => s.cat === c);
    m.innerHTML = `
      <div class="cats">
        <a data-c="recent" class="${c === 'recent' ? 'active' : ''}">${esc(t('recently_visited'))}</a>
        <a data-c="fav" class="${c === 'fav' ? 'active' : ''}">${esc(t('favorites'))}</a>
        <a data-c="all" class="${c === 'all' ? 'active' : ''}">${esc(t('all_services'))}</a>
        <hr style="border:0;border-top:1px solid var(--border)">
        ${CATEGORIES.map((x) => `<a data-c="${x.id}" class="${c === x.id ? 'active' : ''}">${esc(L(x.label))}</a>`).join('')}
      </div>
      <div class="list"><h3>${esc(c === 'recent' ? t('recently_visited') : c === 'fav' ? t('favorites') : c === 'all' ? t('all_services') : L(CATEGORIES.find((x) => x.id === c).label))}</h3>
        ${svcs.map(svcRow).join('') || `<p class="muted">${esc(t('no_results'))}</p>`}</div>`;
  };
  draw(cat || ((state.settings.recent || []).length ? 'recent' : 'all'));
  m.addEventListener('click', (e) => {
    e.stopPropagation();
    const c = e.target.closest('[data-c]'); if (c) { draw(c.dataset.c); return; }
    const st = e.target.closest('.star'); if (st) { toggleFav(st.dataset.s); draw(m.querySelector('.cats a.active')?.dataset.c || 'all'); return; }
    const row = e.target.closest('.svc-row'); if (row) { closeMenus(); location.hash = `#/s/${row.dataset.s}`; }
  });
  document.body.appendChild(m);
}
const svcIco = (s) => `<span class="svc-ico c-${s.cat}">${ms(s.icon)}</span>`;
function svcRow(s) {
  const fav = (state.settings.favorites || []).includes(s.id);
  return `<div class="svc-row" data-s="${s.id}">${svcIco(s)}<div><b>${esc(L(s.label))}</b><span class="muted small">${esc(L(s.desc))}</span></div><span class="star ${fav ? 'on' : ''}" data-s="${s.id}" title="${esc(t(fav ? 'remove_favorite' : 'add_favorite'))}">${ms('star_rate', fav ? 'fill' : '')}</span></div>`;
}
function setupSearch() {
  const inp = $('#tb-search');
  let tm = null;
  const run = async () => {
    const q = inp.value.trim().toLowerCase();
    if (!q) { closeMenus(); return; }
    const svcs = SERVICES.filter((s) => `${L(s.label)} ${s.label.en} ${L(s.desc)} ${s.id} ${s.cli}`.toLowerCase().includes(q)).slice(0, 8);
    const feats = Object.values(TYPES).filter((x) => `${L(x.label)} ${x.label.en}`.toLowerCase().includes(q)).slice(0, 8);
    const res = q.length >= 2 ? await API.get(`/search?q=${encodeURIComponent(q)}&account=${state.account}&region=${state.region}`).catch(() => []) : [];
    const d = dropdown(inp, `
      <div class="dd-title">${esc(t('services_results'))}</div>${svcs.map((s) => `<a class="dd-item" href="#/s/${s.id}">${svcIco(s)}<span>${esc(L(s.label))}<br><span class="small muted">${esc(L(s.desc))}</span></span></a>`).join('') || `<div class="dd-item muted">${esc(t('no_results'))}</div>`}
      ${feats.length ? `<hr><div class="dd-title">${esc(t('features_results'))}</div>${feats.map((x) => `<a class="dd-item" href="${typeRoute(x)}">${ms('chevron_right', 'sm')}${esc(L(x.label))}<span class="sub">${esc(L(svcOfType(x).label))}</span></a>`).join('')}` : ''}
      ${res.length ? `<hr><div class="dd-title">${esc(t('resources_results'))}</div>${res.map((r) => { const x = getType(r.type); return x ? `<a class="dd-item" href="${resRoute(x, r)}">${ms(svcOfType(x).icon, 'sm')}<span>${esc(r.name)}${r.rid !== r.name ? ` <span class="muted mono small">${esc(r.rid)}</span>` : ''}</span><span class="sub">${esc(L(x.label))}</span></a>` : ''; }).join('')}` : ''}`);
    d.style.width = `${Math.max(420, inp.offsetWidth)}px`;
    d.addEventListener('click', (e) => { if (e.target.closest('a')) { inp.value = ''; closeMenus(); } });
  };
  inp.addEventListener('input', () => { clearTimeout(tm); tm = setTimeout(run, 160); });
  inp.addEventListener('keydown', (e) => { if (e.key === 'Enter') { const a = $('.dropdown a.dd-item'); if (a) { location.hash = a.getAttribute('href'); inp.value = ''; closeMenus(); } } });
}

// CloudShell
let shell = null;
function toggleShell(open = !state.shellOpen) {
  state.shellOpen = open;
  document.body.classList.toggle('shell-open', open);
  if (open && !shell) {
    shell = new Shell($('#shell'), {
      api: API, account: () => state.account, region: () => state.region, identity: () => state.identity,
      onChange: () => { clearTimeout(state.chg); state.chg = setTimeout(() => softRefresh(), 400); },
      close: () => toggleShell(false),
    });
    setupShellResize();
  }
  if (open) shell.focus();
}
async function runInShell(cmd) { toggleShell(true); await shell.run(cmd); }
function setupShellResize() {
  const head = $('#shell-drag');
  head.addEventListener('mousedown', (e) => {
    if (e.target.closest('button')) return;
    const startY = e.clientY; const startH = $('#shell').offsetHeight;
    const mv = (ev) => { const h = Math.min(window.innerHeight - 160, Math.max(140, startH + (startY - ev.clientY))); document.documentElement.style.setProperty('--shell-h', `${h}px`); };
    const up = () => { document.removeEventListener('mousemove', mv); document.removeEventListener('mouseup', up); };
    document.addEventListener('mousemove', mv); document.addEventListener('mouseup', up);
  });
}

// ---------------------------------------------------------------- Enrutado
function parseRoute() {
  const h = location.hash.replace(/^#\/?/, '').split('?')[0];
  return h.split('/').filter(Boolean).map((x) => { try { return decodeURIComponent(x); } catch { return x; } });
}
function currentService() { const p = parseRoute(); return p[0] === 's' ? getService(p[1]) : null; }
function currentType() { const p = parseRoute(); return p[0] === 's' && p[2] ? getType(`${p[1]}.${p[2]}`) : null; }
function softRefresh() { const p = parseRoute(); if (!p.includes('create') && !p.includes('edit')) render(true); }
async function render(soft = false) {
  const seq = ++state.seq;
  clearTimeout(state.timer);
  if (!soft) closeMenus();
  const p = parseRoute();
  const content = $('#content');
  renderTopbar();
  const keepScroll = soft ? content.scrollTop : 0;
  try {
    let html;
    if (!p.length) html = await pageHome();
    else if (p[0] === 'services') html = pageServices();
    else if (p[0] === 'settings') html = pageSettings();
    else if (p[0] === 'billing') html = await pageBilling();
    else if (p[0] === 'costexplorer') html = await pageCostExplorer();
    else if (p[0] === 'pricing') html = pagePricing();
    else if (p[0] === 'cloudtrail') html = await pageCloudTrail();
    else if (p[0] === 'cloudwatch' && p[1] === 'metrics') html = await pageMetrics();
    else if (p[0] === 'cloudwatch' && p[1] === 'insights') html = await pageInsights();
    else if (p[0] === 's') {
      const svc = getService(p[1]);
      if (!svc) throw new Error(t('page_not_found'));
      visitService(svc.id);
      if (!p[2]) { location.replace(svc.home || typeRoute(svc.types[0])); return; }
      const tp = getType(`${p[1]}.${p[2]}`);
      if (!tp) throw new Error(t('page_not_found'));
      if (!p[3]) html = await pageList(tp);
      else if (p[3] === 'create') html = await pageForm(tp, null);
      else if (p[4] === 'edit') html = await pageForm(tp, await loadRes(tp, p[3]));
      else html = await pageDetail(tp, await loadRes(tp, p[3]), p[4] || 'details');
    } else throw new Error(t('page_not_found'));
    if (seq !== state.seq) return;
    renderSidenav();
    content.innerHTML = html;
    content.scrollTop = keepScroll;
    bindPage();
  } catch (e) {
    if (seq !== state.seq) return;
    renderSidenav();
    content.innerHTML = `<div class="alert err">${ms('error')}<div class="txt"><b>${esc(t('error'))}</b><br>${esc(e.message)}</div></div><a class="btn" href="#/">${esc(t('console_home'))}</a>`;
  }
}
async function loadRes(tp, idp) {
  if (String(idp).startsWith('r:')) {
    const v = idp.slice(2);
    const rows = await listOf(tp.key, isGlobal(tp) ? 'global' : 'all');
    const r = rows.find((x) => (x.name === v || x.rid === v || x.arn === v) && (isGlobal(tp) || x.region === state.region)) || rows.find((x) => x.name === v || x.rid === v || x.arn === v);
    if (!r) throw new Error(`${L(tp.singular)} "${v}": ${t('page_not_found')}`);
    if (r.region !== 'global' && r.region !== state.region) { state.region = r.region; saveSettings({ region: r.region }); }
    history.replaceState(null, '', resRoute(tp, r));
    return r;
  }
  const r = await API.get(`${A()}/resources/${idp}`);
  if (r.region !== 'global' && r.region !== state.region) { state.region = r.region; saveSettings({ region: r.region }); renderTopbar(); }
  return r;
}
function renderSidenav() {
  const nav = $('#sidenav');
  const svc = currentService();
  const p = parseRoute();
  const billing = ['billing', 'costexplorer', 'pricing'].includes(p[0]) ? getService('billing') : null;
  const cw = p[0] === 'cloudwatch' ? getService('cloudwatch') : p[0] === 'cloudtrail' ? getService('cloudtrail') : null;
  const s = svc || billing || cw;
  if (!s) { nav.classList.add('closed'); return; }
  nav.classList.remove('closed');
  const here = location.hash;
  const typesHtml = s.types.map((x) => `<a class="sn-link ${here.startsWith(typeRoute(x)) ? 'active' : ''}" href="${typeRoute(x)}">${esc(L(x.label))}</a>`).join('');
  const extra = (s.extraNav || []).map((x) => `<a class="sn-link ${here === x.route ? 'active' : ''}" href="${x.route}">${esc(L(x.label))}</a>`).join('');
  nav.innerHTML = `<div class="sn-title"><a href="#/s/${s.id}">${esc(L(s.label))}</a></div>
    ${s.navTitle ? `<div class="sn-sec">${esc(L(s.navTitle))}</div>` : ''}${typesHtml}${extra ? `<hr>${extra}` : ''}
    <hr><a class="sn-link" href="#/services">${esc(t('all_services'))}</a>`;
}

// ---------------------------------------------------------------- Comportamiento común tras pintar
function bindPage() {
  const c = $('#content');
  c.querySelectorAll('[data-shell]').forEach((b) => { b.onclick = () => runInShell(b.dataset.shell); });
  c.querySelectorAll('[data-copy]').forEach((b) => { b.onclick = () => copyText(b.dataset.copy); });
  if (state.bind) { const fn = state.bind; state.bind = null; fn(c); }
}
const crumbs = (items) => `<div class="crumbs">${items.map((x, i) => (i < items.length - 1 ? `<a href="${x[1]}">${esc(x[0])}</a>${ms('chevron_right', 'sm')}` : `<span>${esc(x[0])}</span>`)).join('')}</div>`;

// ================================================================ Console Home
async function pageHome() {
  const [s, clusters, alarms, findings, budgets] = await Promise.all([
    API.get(`${A()}/summary?region=${state.region}`),
    listOf('eks.clusters', 'all'), listOf('cloudwatch.alarms', 'all'), listOf('securityhub.findings', 'all'), listOf('billing.budgets', 'global'),
  ]);
  state.summary = s;
  const recent = (state.settings.recent || []).map(getService).filter(Boolean);
  const top = Object.entries(s.cost).sort((a, b) => b[1] - a[1]).slice(0, 6);
  const maxTop = Math.max(1, ...top.map((x) => x[1]));
  const inAlarm = alarms.filter((a) => a.status === 'ALARM');
  const ext = clusters.filter((c) => EKS_EXTENDED.includes(c.data.version));
  const acc = state.accounts.find((a) => a.id === state.account);
  return `
    <div class="page-head"><h1>${esc(t('console_home'))} <span class="info-link">${esc(t('info'))}</span></h1>
      <div class="actions"><button class="btn" data-shell="aws sts get-caller-identity">${ms('terminal')}${esc(t('try_cli'))}</button><a class="btn" href="#/services">${esc(t('view_all_services'))}</a></div></div>
    <div class="home-grid">
      <div class="panel"><div class="panel-head"><h2>${esc(t('recently_visited'))}</h2></div><div class="panel-body recent-list">
        ${recent.length ? recent.map((x) => `<a href="#/s/${x.id}">${svcIco(x)}${esc(L(x.label))}</a>`).join('') : `<p class="muted">—</p>`}
        <hr style="border:0;border-top:1px solid var(--border)"><a href="#/services">${esc(t('view_all_services'))}</a></div></div>
      <div class="panel span2"><div class="panel-head"><h2>${esc(t('welcome_aws'))} · ${esc(acc?.name || '')}</h2><span class="muted mono">${formatAccount(state.account)}</span></div><div class="panel-body">
        <div class="grid g4" style="margin-bottom:14px">
          <div class="kpi"><span class="v">${s.total}</span><span class="k">${esc(t('resources'))}</span></div>
          <div class="kpi"><span class="v">${clusters.length}</span><span class="k">EKS clusters</span></div>
          <div class="kpi"><span class="v">${new Set(clusters.map((c) => c.region)).size}</span><span class="k">${esc(getLang() === 'es' ? 'Regiones con EKS' : 'Regions with EKS')}</span></div>
          <div class="kpi"><span class="v">${Object.values(s.countsRegion).reduce((a, b) => a + b, 0)}</span><span class="k">${esc(t('resources_in_region', state.region))}</span></div>
        </div>
        ${clusters.length ? `<table class="tbl"><thead><tr><th>EKS cluster</th><th>${esc(t('region'))}</th><th>Kubernetes</th><th>${esc(t('status'))}</th><th>${esc(t('insights'))}</th></tr></thead><tbody>
          ${clusters.map((c) => `<tr><td><a href="#/s/eks/clusters/${c.id}">${esc(c.name)}</a></td><td>${esc(c.region)}</td><td>${esc(c.data.version)} ${EKS_EXTENDED.includes(c.data.version) ? '<span class="badge orange">Extended</span>' : '<span class="badge green">Standard</span>'}</td><td>${statusHtml(c)}</td><td>${nextEksVersion(c.data.version) ? `<span class="muted">→ ${nextEksVersion(c.data.version)}</span>` : '—'}</td></tr>`).join('')}</tbody></table>` : `<p class="muted">—</p>`}
      </div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(t('cost_usage'))}</h2><a href="#/billing">${esc(t('open'))}</a></div><div class="panel-body">
        <div class="grid g2"><div class="kpi"><span class="v">${money(s.mtd, 0)}</span><span class="k">${esc(t('mtd'))}</span></div><div class="kpi"><span class="v">${money(s.forecast, 0)}</span><span class="k">${esc(t('forecast'))}</span></div></div>
        <div style="margin-top:12px">${top.map(([k, v]) => `<div class="hbar" style="grid-template-columns:110px 1fr 80px"><span class="small">${esc(L(getService(k)?.label || { en: k }))}</span><div class="track"><div class="fillb" style="width:${(v / maxTop) * 100}%;background:#0972d3"></div></div><span class="val small">${money(v, 0)}</span></div>`).join('')}</div>
        ${budgets.length ? `<p class="small muted" style="margin-top:8px">${esc(t('budgets'))}: ${budgets.map((b) => `${esc(b.name)} ${Math.round((s.forecast / b.data.amount) * 100)}%`).join(' · ')}</p>` : ''}
      </div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(t('aws_health'))}</h2></div><div class="panel-body">
        ${ext.length ? `<div class="alert warn">${ms('error')}<div class="txt">${ext.map((c) => `EKS <a href="#/s/eks/clusters/${c.id}">${esc(c.name)}</a> (${esc(c.region)}) v${esc(c.data.version)}: ${esc(t('extended_cost'))}`).join('<br>')}</div></div>` : `<p>${ms('check_circle')} ${esc(t('health_ok'))}</p>`}
        <p class="small muted">${esc(t('alarms_in_alarm'))}: <b>${inAlarm.length}</b> ${inAlarm.slice(0, 3).map((a) => `<a href="#/s/cloudwatch/alarms/${a.id}">${esc(a.name)}</a>`).join(', ')}</p>
      </div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(t('security'))}</h2><a href="#/s/securityhub/findings">${esc(t('open'))}</a></div><div class="panel-body">
        ${['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((sev) => { const n = findings.filter((f) => f.data.severity === sev).length; return `<div class="hbar" style="grid-template-columns:90px 1fr 40px"><span class="small">${sev}</span><div class="track"><div class="fillb" style="width:${Math.min(100, n * 25)}%;background:${sev === 'CRITICAL' ? '#d91515' : sev === 'HIGH' ? '#e07f00' : '#8d99a8'}"></div></div><span class="val small">${n}</span></div>`; }).join('')}
        <p class="small"><a href="#/s/guardduty/findings">GuardDuty</a> · <a href="#/s/iam/roles">IAM</a> · <a href="#/s/waf/webacls">WAF</a> · <a href="#/s/kms/keys">KMS</a></p>
      </div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(t('build_solution'))}</h2></div><div class="panel-body recent-list">
        <a href="#/s/ec2/instances/create">${svcIco(getService('ec2'))}${esc(L(getType('ec2.instances').createLabel))}</a>
        <a href="#/s/eks/clusters/create">${svcIco(getService('eks'))}${esc(getLang() === 'es' ? 'Crear un clúster de EKS' : 'Create an EKS cluster')}</a>
        <a href="#/s/s3/buckets/create">${svcIco(getService('s3'))}${esc(getLang() === 'es' ? 'Crear un bucket de S3' : 'Create an S3 bucket')}</a>
        <a href="#/s/rds/instances/create">${svcIco(getService('rds'))}${esc(getLang() === 'es' ? 'Crear una base de datos' : 'Create a database')}</a>
        <a href="#/pricing">${svcIco(getService('billing'))}${esc(t('pricing_calc'))}</a>
      </div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(t('dashboard_tip'))}</h2></div><div class="panel-body"><p>${esc(t('tip_text'))}</p>
        <button class="btn small" data-shell="aws eks update-kubeconfig --name apigee-hybrid --region ${esc(state.region)}">${ms('terminal', 'sm')}update-kubeconfig</button></div></div>
    </div>`;
}
function pageServices() {
  return `${crumbs([[t('console_home'), '#/'], [t('all_services'), '']])}
    <div class="page-head"><h1>${esc(t('all_services'))}</h1></div>
    <div class="panel"><div class="panel-body services-grid">${CATEGORIES.map((c) => `<div class="cat"><h3>${esc(L(c.label))}</h3>${SERVICES.filter((s) => s.cat === c.id).map((s) => `<a href="#/s/${s.id}">${svcIco(s)}${esc(L(s.label))}</a>`).join('')}</div>`).join('')}</div></div>`;
}

// ================================================================ Lista
async function pageList(tp) {
  const svc = svcOfType(tp);
  const rows = await listOf(tp.key, isGlobal(tp) ? 'global' : state.region);
  const ui = (state.listUi[tp.key] ||= { q: '', sort: null, dir: 1, sel: new Set() });
  ui.sel = new Set([...ui.sel].filter((id) => rows.some((r) => r.id === id)));
  const cols = [
    ...tp.outputs.filter((o) => o.col).map((o) => ({ ...o, out: true })),
    ...tp.fields.filter((f) => f.col),
  ];
  const showRegion = false;
  const text = (r) => `${r.name} ${r.rid} ${r.status} ${cols.map((c) => JSON.stringify(r.data[c.id] ?? '')).join(' ')} ${JSON.stringify(r.data.tags || {})}`.toLowerCase();
  let view = rows.filter((r) => !ui.q || ui.q.toLowerCase().split(/\s+/).every((w) => text(r).includes(w)));
  if (ui.sort) view.sort((a, b) => { const va = ui.sort === 'name' ? a.name : ui.sort === 'status' ? a.status : a.data[ui.sort]; const vb = ui.sort === 'name' ? b.name : ui.sort === 'status' ? b.status : b.data[ui.sort]; return String(va ?? '').localeCompare(String(vb ?? ''), undefined, { numeric: true }) * ui.dir; });
  if (rows.some((r) => r.transitioning)) state.timer = setTimeout(() => softRefresh(), 2000);
  const sel = rows.filter((r) => ui.sel.has(r.id));
  const one = sel.length === 1 ? sel[0] : null;
  const actions = tp.actions.filter((a) => !a.noList);
  const sortIco = (k) => (ui.sort === k ? ms(ui.dir > 0 ? 'arrow_upward' : 'arrow_downward', 'sm') : '');
  state.bind = (c) => {
    const f = $('#list-filter', c);
    f.oninput = () => { ui.q = f.value; clearTimeout(state.ft); state.ft = setTimeout(() => render(true).then(() => { const g = $('#list-filter'); if (g) { g.focus(); g.setSelectionRange(g.value.length, g.value.length); } }), 200); };
    c.querySelectorAll('th[data-sort]').forEach((th) => { th.onclick = () => { const k = th.dataset.sort; ui.dir = ui.sort === k ? -ui.dir : 1; ui.sort = k; render(true); }; });
    c.querySelectorAll('input[data-sel]').forEach((cb) => { cb.onchange = () => { const id = Number(cb.dataset.sel); if (cb.checked) ui.sel.add(id); else ui.sel.delete(id); render(true); }; });
    const all = $('#sel-all', c); if (all) all.onchange = () => { ui.sel = all.checked ? new Set(view.map((r) => r.id)) : new Set(); render(true); };
    $('#btn-refresh', c).onclick = () => render(true);
    const ab = $('#btn-actions', c);
    if (ab) ab.onclick = (e) => { e.stopPropagation(); actionsMenu(ab, tp, sel); };
    const del = $('#btn-delete', c); if (del) del.onclick = () => confirmDelete(tp, sel);
  };
  const hasCreate = !tp.noCreateForm;
  return `${crumbs([[L(svc.label), `#/s/${svc.id}`], [L(tp.label), '']])}
    ${svc.global ? '' : ''}
    <div class="panel">
      <div class="panel-head"><h2>${esc(L(tp.label))} <span class="count">(${rows.length})</span> <span class="info-link small" style="color:var(--link)">${esc(t('info'))}</span></h2>
        <div class="actions">
          <button class="btn icon" id="btn-refresh" title="${esc(t('refresh'))}">${ms('refresh')}</button>
          <button class="btn" data-shell="aws ${esc(tp.cliSvc || svc.cli)} ${esc(tp.cliList || 'help')}${isGlobal(tp) ? '' : ` --region ${esc(state.region)}`}">${ms('terminal', 'sm')}CLI</button>
          ${actions.length ? `<button class="btn" id="btn-actions" ${sel.length ? '' : 'disabled'}>${esc(t('actions'))} ${ms('arrow_drop_down', 'sm')}</button>` : `<a class="btn ${one ? '' : 'hidden'}" href="${one ? resRoute(tp, one) + '/edit' : '#'}">${esc(t('edit'))}</a>`}
          <button class="btn" id="btn-delete" ${sel.length ? '' : 'disabled'}>${esc(t('delete'))}</button>
          ${hasCreate ? `<a class="btn primary" href="${typeRoute(tp)}/create">${esc(tp.createLabel ? L(tp.createLabel) : t('create_x', singular(tp)))}</a>` : ''}
        </div>
        ${tp.desc ? `<div class="sub">${esc(L(tp.desc))}</div>` : ''}
      </div>
      <div class="tbar"><div class="filter">${ms('search', 'sm')}<input id="list-filter" type="search" value="${esc(ui.q)}" placeholder="${esc(t('filter_ph'))}"></div>
        <div class="pager">${sel.length ? `<span>${esc(t('rows_selected', sel.length))}</span>` : ''}<span>${view.length} / ${rows.length}</span></div></div>
      <div style="overflow:auto"><table class="tbl"><thead><tr>
        <th class="chk"><input type="checkbox" id="sel-all" ${view.length && view.every((r) => ui.sel.has(r.id)) ? 'checked' : ''}></th>
        <th data-sort="name">${esc(nameLabel(tp))} ${sortIco('name')}</th>
        ${tp.idPrefix || tp.genId ? `<th>${esc(t('id'))}</th>` : ''}
        ${cols.filter((c) => c.id !== 'id').map((c) => `<th data-sort="${c.id}">${esc(L(c.label))} ${sortIco(c.id)}</th>`).join('')}
        ${tp.status || rows.some((r) => r.status) ? `<th data-sort="status">${esc(t('status'))} ${sortIco('status')}</th>` : ''}
        ${showRegion ? `<th>${esc(t('region'))}</th>` : ''}
      </tr></thead><tbody>
        ${view.map((r) => `<tr class="${ui.sel.has(r.id) ? 'sel' : ''}">
          <td class="chk"><input type="checkbox" data-sel="${r.id}" ${ui.sel.has(r.id) ? 'checked' : ''}></td>
          <td><a href="${resRoute(tp, r)}">${esc(r.name)}</a></td>
          ${tp.idPrefix || tp.genId ? `<td class="mono"><a href="${resRoute(tp, r)}">${esc(r.rid)}</a></td>` : ''}
          ${cols.filter((c) => c.id !== 'id').map((c) => `<td>${fmtValue(c, r.data[c.id], r)}</td>`).join('')}
          ${tp.status || rows.some((x) => x.status) ? `<td>${statusHtml(r)}</td>` : ''}
        </tr>`).join('')}
      </tbody></table>
      ${view.length ? '' : `<div class="empty"><b>${esc(t('no_rows'))}</b>${esc(t('no_resources', L(tp.label), isGlobal(tp) ? t('global') : state.region))}<br><br>${hasCreate ? `<a class="btn" href="${typeRoute(tp)}/create">${esc(tp.createLabel ? L(tp.createLabel) : t('create_x', singular(tp)))}</a>` : ''}</div>`}
      </div>
    </div>`;
}
function actionsMenu(anchor, tp, sel) {
  const one = sel.length === 1 ? sel[0] : null;
  const items = tp.actions.map((a) => {
    const ok = sel.length && sel.every((r) => !r.transitioning && (!a.from || a.from.includes(r.status))) && (!a.params || one);
    return `<a class="dd-item ${ok ? '' : 'muted'}" data-a="${a.id}" ${ok ? '' : 'data-disabled="1"'}>${ms(a.icon || 'chevron_right', 'sm')}${esc(L(a.label))}</a>`;
  }).join('');
  const d = dropdown(anchor, `${items}<hr>${one ? `<a class="dd-item" href="${resRoute(tp, one)}/edit">${ms('edit', 'sm')}${esc(t('edit'))}</a>` : ''}<a class="dd-item" data-del="1">${ms('delete', 'sm')}${esc(t('delete'))}</a>`);
  d.addEventListener('click', async (e) => {
    const it = e.target.closest('[data-a]');
    if (it && !it.dataset.disabled) { closeMenus(); const a = tp.actions.find((x) => x.id === it.dataset.a); for (const r of sel) { if (!(await runAction(tp, r, a))) break; } render(true); }
    if (e.target.closest('[data-del]')) { closeMenus(); confirmDelete(tp, sel); }
    if (e.target.closest('a[href]')) closeMenus();
  });
}

// ---------------------------------------------------------------- Diálogos
function modal({ title, body, okText = t('confirm'), danger = false, wide = false, onOk, cancel = true }) {
  return new Promise((resolve) => {
    const bg = document.createElement('div');
    bg.className = 'modal-bg';
    bg.innerHTML = `<div class="modal ${wide ? 'wide' : ''}" role="dialog"><div class="modal-head"><h2>${esc(title)}</h2><button type="button" data-x>${ms('close')}</button></div>
      <div class="modal-body">${body}</div><div class="modal-foot">${cancel ? `<button class="btn link" data-x>${esc(t('cancel'))}</button>` : ''}${okText ? `<button class="btn ${danger ? 'danger' : 'primary'}" data-ok>${esc(okText)}</button>` : ''}</div></div>`;
    document.body.appendChild(bg);
    const close = (v) => { bg.remove(); resolve(v); };
    bg.querySelectorAll('[data-x]').forEach((b) => { b.onclick = () => close(false); });
    bg.addEventListener('mousedown', (e) => { if (e.target === bg) close(false); });
    const ok = bg.querySelector('[data-ok]');
    if (ok) ok.onclick = async () => { try { const v = onOk ? await onOk(bg) : true; if (v !== false) close(v); } catch (e) { const er = bg.querySelector('.modal-err'); if (er) er.remove(); bg.querySelector('.modal-body').insertAdjacentHTML('afterbegin', `<div class="alert err modal-err">${ms('error')}<div class="txt">${esc(e.message)}</div></div>`); } };
    const first = bg.querySelector('input, select, textarea'); if (first) first.focus();
  });
}
async function confirmDelete(tp, sel) {
  if (!sel.length) return;
  const name = sel.length === 1 ? (sel[0].rid !== sel[0].name && tp.idPrefix ? sel[0].rid : sel[0].name) : '';
  const word = getLang() === 'es' ? 'eliminar' : 'delete';
  const canForce = ['s3.buckets', 'ecr.repositories', 'eks.clusters', 'route53.zones', 'cloudformation.stacks'].includes(tp.key);
  const body = `${sel.length === 1 ? `<p>${esc(t('confirm_delete_msg', singular(tp), name))}</p>` : `<p>${esc(t('confirm_delete_many', sel.length))}</p>`}
    ${tp.key === 'vpc.vpcs' ? `<div class="alert info">${ms('info')}<div class="txt">${esc(getLang() === 'es' ? 'La tabla de enrutamiento principal, la ACL de red predeterminada y el grupo de seguridad "default" se eliminan con la VPC. Subredes, puertas de enlace y otros recursos deben eliminarse antes.' : 'The main route table, default network ACL and "default" security group are deleted with the VPC. Subnets, gateways and other resources must be deleted first.')}</div></div>` : ''}
    ${canForce ? `<div class="field"><label class="chk"><input type="checkbox" id="del-force"> ${esc(getLang() === 'es' ? 'Eliminar también su contenido (objetos, imágenes, grupos de nodos, registros…)' : 'Also delete its contents (objects, images, node groups, records…)')}</label></div>` : ''}
    <div class="field"><label>${esc(t('type_to_confirm', word))}</label><input type="text" id="del-confirm" autocomplete="off"></div>`;
  await modal({
    title: t('confirm_delete_title', sel.length === 1 ? name : `${sel.length} ${L(tp.label)}`), body, okText: t('delete'), danger: true,
    onOk: async (bg) => {
      if ($('#del-confirm', bg).value.trim().toLowerCase() !== word) throw new Error(t('type_to_confirm', word));
      const force = $('#del-force', bg)?.checked;
      for (const r of sel) { await API.del(`${A()}/resources/${r.id}${force ? '?force=1' : ''}`); state.listUi[tp.key]?.sel.delete(r.id); }
      flash('ok', t('deleted_ok', sel.map((r) => r.name).join(', ')));
      if (parseRoute()[3]) location.hash = typeRoute(tp); else render(true);
      return true;
    },
  });
}
async function runAction(tp, r, a) {
  let params = {};
  if (a.params?.length || a.danger) {
    const optsFor = async (f) => {
      if (f.id === 'version' && tp.key === 'eks.clusters') return [nextEksVersion(r.data.version)].filter(Boolean);
      return f.options || [];
    };
    const fieldsHtml = [];
    for (const f of a.params || []) {
      const def = f.id === 'version' && tp.key === 'eks.clusters' ? nextEksVersion(r.data.version) : (r.data[f.id] ?? f.def);
      fieldsHtml.push(fieldHtml({ ...f, options: await optsFor(f) }, def, { refOpts: {}, editing: false }));
    }
    let extra = '';
    if (tp.key === 'eks.clusters' && a.id === 'upgrade') extra = await upgradeInsightsHtml(r);
    const ok = await modal({
      title: `${L(a.label)}: ${r.name}`, body: `${a.danger ? `<div class="alert warn">${ms('error')}<div class="txt">${esc(L(a.help || { en: 'This action may be disruptive.', es: 'Esta acción puede ser disruptiva.' }))}</div></div>` : ''}${extra}${fieldsHtml.join('')}`,
      okText: L(a.label), danger: !!a.danger,
      onOk: async (bg) => { params = readForm(bg, a.params || []); return true; },
    });
    if (!ok) return false;
  }
  try {
    const res = await API.post(`${A()}/resources/${r.id}/actions/${a.id}`, { params });
    flash('ok', t('action_ok', L(a.label), r.name));
    if (res.result) await modal({ title: `${L(a.label)}: ${r.name}`, body: `<div class="json-view">${esc(JSON.stringify(res.result, null, 2))}</div>`, okText: t('close'), cancel: false });
    if (res.spawned) { const st = getType(res.spawned.type); flash('info', `${L(st.singular)}: ${res.spawned.name}`); }
    return true;
  } catch (e) { flash('err', e.message); return false; }
}

// ================================================================ Formularios
function fieldHtml(f, value, ctx) {
  const id = `f-${f.id}`;
  const lock = ctx.editing && f.imm;
  const dis = lock ? 'disabled' : '';
  const label = `<label for="${id}">${esc(L(f.label))}${!f.req && f.type !== 'bool' ? ` <span class="opt">- ${esc(t('optional'))}</span>` : ''}</label>${f.help ? `<div class="help">${esc(L(f.help))}</div>` : ''}`;
  const lockHtml = lock ? `<div class="lock">${ms('lock', 'sm')}${esc(t('locked'))}</div>` : '';
  let input;
  const v = value ?? f.def;
  switch (f.type) {
    case 'bool': return `<div class="field" data-f="${f.id}"><label class="chk"><input type="checkbox" id="${id}" name="${f.id}" ${v ? 'checked' : ''} ${dis}> ${esc(L(f.label))}</label>${f.help ? `<div class="help">${esc(L(f.help))}</div>` : ''}${lockHtml}</div>`;
    case 'number': input = `<input type="number" id="${id}" name="${f.id}" value="${esc(v ?? '')}" ${f.min !== undefined ? `min="${f.min}"` : ''} ${f.max !== undefined ? `max="${f.max}"` : ''} ${dis}>`; break;
    case 'select': {
      let opts = f.options || [];
      if (f.regional && !isGlobal(ctx.tp || {})) opts = opts.filter((o) => o.startsWith(state.region));
      const cur = opts.includes(v) ? v : (f.regional ? opts[0] : v);
      input = `<select id="${id}" name="${f.id}" ${dis}>${opts.map((o) => `<option ${o === cur ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select>`;
      break;
    }
    case 'multi': input = `<div class="multi">${(f.options || []).map((o) => `<label class="chk"><input type="checkbox" name="${f.id}" value="${esc(o)}" ${(v || []).includes(o) ? 'checked' : ''} ${dis}> ${esc(o)}</label>`).join('')}</div>`; break;
    case 'ref': {
      const opts = ctx.refOpts[f.id] || [];
      const tgt = getType(f.ref);
      const key = (r) => (tgt.idPrefix ? r.rid : r.name);
      const curKey = (opts.find((r) => key(r) === v || r.name === v || r.rid === v) || (f.req && !v ? opts[0] : null));
      input = `<select id="${id}" name="${f.id}" ${dis}>${f.allowNone || !f.req ? `<option value="">${esc(t('none'))}</option>` : ''}${opts.map((r) => `<option value="${esc(key(r))}" ${curKey && key(curKey) === key(r) ? 'selected' : ''}>${esc(r.name)}${tgt.idPrefix && r.name !== r.rid ? ` (${esc(r.rid)})` : ''}${f.anyRegion && r.region !== 'global' ? ` · ${esc(r.region)}` : ''}</option>`).join('')}</select>
        ${!opts.length ? `<div class="help">${esc(getLang() === 'es' ? 'No hay recursos disponibles: ' : 'No resources available: ')}<a href="${typeRoute(tgt)}/create">${esc(t('create_x', L(tgt.singular)))}</a></div>` : ''}`;
      break;
    }
    case 'list':
      if (f.refList) {
        const opts = (ctx.refOpts[f.id] || []);
        const vv = Array.isArray(v) ? v : [];
        input = `<div class="multi" id="${id}" data-reflist="${f.refList}">${opts.map((r) => `<label class="chk" data-vpc="${esc(r.data.vpc || '')}"><input type="checkbox" name="${f.id}" value="${esc(r.rid)}" ${vv.includes(r.rid) || vv.includes(r.name) ? 'checked' : ''} ${dis}> ${esc(r.name)} <span class="muted mono small">${esc(r.rid)}${r.data.availability_zone ? ` · ${esc(r.data.availability_zone)}` : ''}${r.data.cidr ? ` · ${esc(r.data.cidr)}` : ''}</span></label>`).join('') || `<span class="muted small">—</span>`}</div>`;
      } else input = `<textarea id="${id}" name="${f.id}" rows="3" ${dis}>${esc((Array.isArray(v) ? v : []).join('\n'))}</textarea>`;
      break;
    case 'kv': input = `<textarea id="${id}" name="${f.id}" rows="3" placeholder="key=value" ${dis}>${esc(Object.entries(v || {}).map(([k, x]) => `${k}=${x}`).join('\n'))}</textarea>`; break;
    case 'textarea': input = `<textarea id="${id}" name="${f.id}" rows="3" ${dis}>${esc(v ?? '')}</textarea>`; break;
    case 'code': input = `<textarea class="code" id="${id}" name="${f.id}" rows="10" spellcheck="false" ${dis}>${esc(f.json ? prettyJson(v ?? '') : (v ?? ''))}</textarea>`; break;
    case 'password': input = `<input type="password" id="${id}" name="${f.id}" value="" autocomplete="new-password" placeholder="${ctx.editing ? '••••••••' : ''}" ${dis}>`; break;
    default: input = `<input type="text" id="${id}" name="${f.id}" value="${esc(v ?? '')}" ${f.pattern ? `pattern="${esc(f.pattern)}"` : ''} ${dis}>`;
  }
  return `<div class="field" data-f="${f.id}">${label}${input}${lockHtml}</div>`;
}
function readForm(root, fields) {
  const d = {};
  for (const f of fields) {
    const els = $$(`[name="${f.id}"]`, root);
    if (!els.length) continue;
    if (f.type === 'bool') d[f.id] = els[0].checked;
    else if (f.type === 'multi' || (f.type === 'list' && f.refList)) d[f.id] = els.filter((e) => e.checked && !e.closest('.hidden')).map((e) => e.value);
    else if (f.type === 'number') d[f.id] = els[0].value === '' ? '' : Number(els[0].value);
    else if (f.type === 'password' && !els[0].value) continue;
    else d[f.id] = els[0].value;
    if (els[0].disabled) delete d[f.id];
  }
  return d;
}
const SECTIONS = ['main', 'ami', 'compute', 'net', 'scaling', 'storage', 'access', 'config', 'perm', 'obs', 'adv', 'tags'];
async function pageForm(tp, existing) {
  const svc = svcOfType(tp);
  const editing = !!existing;
  // opciones de referencias
  const refFields = tp.fields.filter((f) => f.type === 'ref' || f.refList);
  const refOpts = {};
  await Promise.all(refFields.map(async (f) => {
    const target = getType(f.ref || f.refList);
    const region = target.global ? 'global' : f.anyRegion || isGlobal(tp) ? 'all' : (existing?.region || state.region);
    let rows = await listOf(target.key, region);
    if (!target.global && !f.anyRegion && !isGlobal(tp)) rows = rows.filter((r) => r.region === (existing?.region || state.region));
    refOpts[f.id] = rows;
  }));
  const data = existing ? { ...existing.data } : {};
  const ctx = { refOpts, editing, tp };
  const groups = {};
  for (const f of tp.fields) (groups[f.sec || 'main'] ||= []).push(f);
  const nameField = () => {
    if (editing) return `<div class="field"><label>${esc(nameLabel(tp))}</label><input type="text" value="${esc(existing.name)}" disabled><div class="lock">${ms('lock', 'sm')}${esc(t('locked'))}</div></div>`;
    if (tp.autoName) return '';
    if (tp.nameOptions) return `<div class="field"><label for="f-__name">${esc(nameLabel(tp))}</label><select id="f-__name" name="__name">${tp.nameOptions.map((o) => `<option>${esc(o)}</option>`).join('')}</select>${tp.nameHelp ? `<div class="help">${esc(L(tp.nameHelp))}</div>` : ''}</div>`;
    return `<div class="field"><label for="f-__name">${esc(nameLabel(tp))}${tp.freeName ? ` <span class="opt">- ${esc(t('optional'))}</span>` : ''}</label>${tp.nameHelp ? `<div class="help">${esc(L(tp.nameHelp))}</div>` : `<div class="help">${esc(t('name_help'))}</div>`}<input type="text" id="f-__name" name="__name" autocomplete="off" ${tp.namePattern ? `pattern="${esc(tp.namePattern)}"` : ''}></div>`;
  };
  const secTitle = (s) => (s === 'main' ? t('sec_main') : t(`sec_${s}`));
  const secHtml = SECTIONS.filter((s) => groups[s] || s === 'main').map((s, i) => {
    const inner = `${s === 'main' ? nameField() : ''}${(groups[s] || []).map((f) => fieldHtml(f, data[f.id], ctx)).join('')}`;
    return i === 0 ? `<div class="panel"><div class="panel-head"><h2>${esc(secTitle(s))}</h2></div><div class="panel-body">${inner}</div></div>`
      : `<div class="panel"><details class="fsec" ${['net', 'scaling', 'compute', 'perm', 'access'].includes(s) ? 'open' : ''}><summary>${ms('chevron_right', 'sm')}${esc(secTitle(s))}</summary><div class="panel-body">${inner}</div></details></div>`;
  }).join('');
  state.bind = (c) => {
    const form = $('#res-form', c);
    const update = () => {
      const d = readForm(form, tp.fields);
      for (const f of tp.fields) { const el = $(`[data-f="${f.id}"]`, form); if (el) el.classList.toggle('hidden', !fieldVisible(f, { ...data, ...d })); }
      // subredes / grupos de seguridad filtrados por la VPC elegida
      const vpc = d.vpc;
      $$('[data-reflist] label[data-vpc]', form).forEach((l) => l.classList.toggle('hidden', !!vpc && l.dataset.vpc !== vpc && !!l.dataset.vpc));
      const merged = { ...data, ...d };
      const nm = $('[name="__name"]', form)?.value || existing?.name || 'my-resource';
      if (tp.estimate) { let cost = 0; try { cost = Number(tp.estimate(merged, { region: existing?.region || state.region })) || 0; } catch { cost = 0; } $('#est', c).innerHTML = `<div class="cost-big">${money(cost)}</div><div class="muted small">${esc(t('hourly', money(cost / 730, 4)))}</div>`; }
      let cmd = '';
      try { cmd = buildCommand(tp, nm, merged, existing?.region || state.region); } catch { cmd = ''; }
      $('#cmd', c).textContent = cmd;
    };
    form.addEventListener('input', update); form.addEventListener('change', update);
    update();
    $('#btn-cmd-shell', c).onclick = () => runInShell($('#cmd', c).textContent.replace(/\\\n\s*/g, ''));
    form.onsubmit = async (e) => {
      e.preventDefault();
      const d = readForm(form, tp.fields);
      for (const f of tp.fields) if (!fieldVisible(f, { ...data, ...d })) delete d[f.id];
      const btn = $('#btn-submit', c); btn.disabled = true;
      try {
        let r;
        if (editing) r = await API.put(`${A()}/resources/${existing.id}`, { data: d });
        else r = await API.post(`${A()}/resources`, { type: tp.key, name: $('[name="__name"]', form)?.value || '', data: d, region: isGlobal(tp) ? 'global' : state.region });
        flash('ok', t(editing ? 'updated_ok' : 'created_ok', r.name));
        location.hash = resRoute(tp, r);
      } catch (err) {
        $('#form-err', c).innerHTML = `<div class="alert err">${ms('error')}<div class="txt">${esc(err.message)}</div></div>`;
        $('#content').scrollTop = 0;
        btn.disabled = false;
      }
    };
  };
  return `${crumbs([[L(svc.label), `#/s/${svc.id}`], [L(tp.label), typeRoute(tp)], ...(editing ? [[existing.name, resRoute(tp, existing)], [t('edit'), '']] : [[tp.createLabel ? L(tp.createLabel) : t('create_x', singular(tp)), '']])])}
    <div class="page-head"><h1>${esc(editing ? t('edit_x', existing.name) : tp.createLabel ? L(tp.createLabel) : t('create_x', singular(tp)))} <span class="info-link">${esc(t('info'))}</span></h1>
      ${tp.desc ? `<div class="desc">${esc(L(tp.desc))}</div>` : ''}</div>
    ${isGlobal(tp) ? `<div class="alert info">${ms('language')}<div class="txt">${esc(t('global_note'))}</div></div>` : ''}
    <div id="form-err"></div>
    <div class="form-wrap"><form id="res-form" novalidate>${secHtml}
      <div class="form-foot"><a class="btn link" href="${editing ? resRoute(tp, existing) : typeRoute(tp)}">${esc(t('cancel'))}</a><button class="btn primary" id="btn-submit" type="submit">${esc(editing ? t('save') : tp.createLabel ? L(tp.createLabel) : t('create_x', singular(tp)))}</button></div></form>
      <div class="side-card">
        <div class="panel"><div class="panel-head"><h2>${esc(t('summary'))}</h2></div><div class="panel-body">
          <div class="kv" style="grid-template-columns:1fr;gap:10px"><div><div class="k">${esc(t('region'))}</div><div class="v">${isGlobal(tp) ? esc(t('global')) : esc(`${L(regionLabel(existing?.region || state.region))}`)}</div></div>
          ${tp.estimate ? `<div><div class="k">${esc(t('monthly_estimate'))}</div><div class="v" id="est"></div><div class="small muted">${esc(t('pay_for_use'))}</div></div>` : ''}</div></div></div>
        <div class="panel"><div class="panel-head"><h2>${esc(t('equivalent'))}</h2></div><div class="panel-body"><div class="small muted" style="margin-bottom:6px">${esc(t('equivalent_desc'))}</div><div class="cmdbox" id="cmd"></div>
          <div style="margin-top:10px"><button class="btn small" type="button" id="btn-cmd-shell">${ms('terminal', 'sm')}${esc(t('run_in_shell'))}</button></div></div></div>
      </div></div>`;
}

// ================================================================ Detalle
async function pageDetail(tp, r, tab) {
  const svc = svcOfType(tp);
  if (r.transitioning) state.timer = setTimeout(() => softRefresh(), 2000);
  const tabs = [['details', t('details')]];
  const childTypes = Object.values(TYPES).filter((x) => x.fields.some((f) => f.parent && f.ref === tp.key));
  for (const ct of childTypes) tabs.push([`c-${ct.key}`, L(ct.label)]);
  if (tp.key === 'eks.clusters') tabs.push(['insights', t('insights')]);
  if (hasMonitoring(tp)) tabs.push(['monitoring', t('monitoring')]);
  tabs.push(['related', t('related')], ['events', t('cloudtrail_events')], ['json', t('json')]);
  const base = resRoute(tp, r);
  const ui = (state.listUi[tp.key] ||= { q: '', sort: null, dir: 1, sel: new Set() });
  let body = '';
  if (tab === 'details') body = await detailsTab(tp, r);
  else if (tab.startsWith('c-')) body = await childTab(tp, r, getType(tab.slice(2)));
  else if (tab === 'insights') body = `<div class="panel"><div class="panel-head"><h2>${esc(t('insights'))}</h2></div><div class="panel-body">${await upgradeInsightsHtml(r)}</div></div>`;
  else if (tab === 'monitoring') body = monitoringTab(tp, r);
  else if (tab === 'related') body = await relatedTab(r);
  else if (tab === 'events') body = await eventsTab(r);
  else if (tab === 'json') body = jsonTab(tp, r);
  state.bind = (c) => {
    const ab = $('#d-actions', c);
    if (ab) ab.onclick = (e) => { e.stopPropagation(); actionsMenu(ab, tp, [r]); };
    const del = $('#d-delete', c); if (del) del.onclick = () => { ui.sel = new Set([r.id]); confirmDelete(tp, [r]); };
    $$('[data-action]', c).forEach((b) => { b.onclick = async () => { const a = tp.actions.find((x) => x.id === b.dataset.action); if (await runAction(tp, r, a)) render(true); }; });
    if (state.bind2) { const f = state.bind2; state.bind2 = null; f(c); }
  };
  const quick = tp.actions.filter((a) => a.quick || (tp.key === 'eks.clusters' && a.id === 'upgrade'));
  return `${crumbs([[L(svc.label), `#/s/${svc.id}`], [L(tp.label), typeRoute(tp)], [r.name, '']])}
    <div class="page-head"><h1>${esc(r.name)} ${r.rid !== r.name ? `<span class="muted mono" style="font-size:16px;font-weight:400">${esc(r.rid)}</span>` : ''}</h1>
      <div class="actions">
        <button class="btn icon" onclick="location.reload()" title="${esc(t('refresh'))}">${ms('refresh')}</button>
        ${quick.map((a) => `<button class="btn" data-action="${a.id}" ${(!a.from || a.from.includes(r.status)) && !r.transitioning ? '' : 'disabled'}>${esc(L(a.label))}</button>`).join('')}
        ${tp.actions.length ? `<button class="btn" id="d-actions">${esc(t('actions'))} ${ms('arrow_drop_down', 'sm')}</button>` : ''}
        ${tp.fields.some((f) => !f.imm) ? `<a class="btn" href="${base}/edit">${esc(t('edit'))}</a>` : ''}
        <button class="btn" id="d-delete">${esc(t('delete'))}</button>
      </div></div>
    <div class="tabs">${tabs.map(([id, label]) => `<a href="${base}${id === 'details' ? '' : '/' + id}" class="${tab === id ? 'active' : ''}">${esc(label)}</a>`).join('')}</div>
    ${body}`;
}
async function detailsTab(tp, r) {
  const general = [
    [nameLabel(tp), esc(r.name)],
    ...(r.rid !== r.name ? [[t('id'), `<span class="mono">${esc(r.rid)}</span>${copyBtn(r.rid)}`]] : []),
    ...(r.arn ? [['ARN', `<span class="mono">${esc(r.arn)}</span>${copyBtn(r.arn)}`]] : []),
    ...(r.status ? [[t('status'), statusHtml(r)]] : []),
    [t('region'), r.region === 'global' ? esc(t('global')) : esc(`${r.region} · ${L(regionLabel(r.region))}`)],
    [t('created'), fmtDate(r.created_at)], [t('updated'), fmtDate(r.updated_at)], [t('created_by'), `<span class="small">${esc(r.created_by)}</span>`],
  ];
  let est = '';
  if (tp.estimate) { let c = 0; try { c = Number(tp.estimate(r.data, { region: r.region })) || 0; } catch { c = 0; } if (tp.stoppedStates?.includes(r.status)) c *= tp.stoppedFactor ?? 0.08; general.push([t('monthly_estimate'), `${money(c)} <span class="muted small">${esc(t('hourly', money(c / 730, 4)))}</span>`]); void est; }
  const outs = tp.outputs.filter((o) => o.id !== 'id' && r.data[o.id] !== undefined && r.data[o.id] !== '');
  const groups = {};
  for (const f of tp.fields) if (fieldVisible(f, r.data) && !(f.type === 'code' || f.json)) (groups[f.sec || 'main'] ||= []).push(f);
  const codeFields = tp.fields.filter((f) => (f.type === 'code' || f.json) && r.data[f.id]);
  const kv = (items) => `<div class="kv">${items.map(([k, v]) => `<div><div class="k">${esc(k)}</div><div class="v">${v}</div></div>`).join('')}</div>`;
  let extra = '';
  if (tp.key === 'eks.clusters') extra = await eksExtra(r);
  if (tp.key === 'iam.roles') extra = `<div class="panel"><div class="panel-head"><h2>${esc(getLang() === 'es' ? 'Política de confianza' : 'Trust policy')}</h2><span class="muted">${esc(r.data.trusted || '')}</span></div><div class="panel-body"><div class="json-view">${esc(prettyJson(r.data.assume_role_policy || '{}'))}</div></div></div>
    <div class="panel"><div class="panel-head"><h2>${esc(getLang() === 'es' ? 'Políticas de permisos' : 'Permissions policies')} <span class="count">(${(r.data.policies || []).length + (r.data.customer_policies || []).length})</span></h2></div><div class="panel-body flush"><table class="tbl"><thead><tr><th>${esc(t('name'))}</th><th>${esc(t('type'))}</th></tr></thead><tbody>
      ${(r.data.policies || []).map((p) => `<tr><td>${esc(p)}</td><td>AWS managed</td></tr>`).join('')}${(r.data.customer_policies || []).map((p) => `<tr><td><a href="${refRoute('iam.policies', p)}">${esc(p)}</a></td><td>Customer managed</td></tr>`).join('')}</tbody></table></div></div>`;
  if (tp.key === 'cloudwatch.alarms') extra = `<div class="panel"><div class="panel-head"><h2>${esc(r.data.namespace)} · ${esc(r.data.metric)}</h2></div><div class="panel-body">${spark(r.name + r.data.metric, { th: r.data.threshold, alarm: r.status === 'ALARM' })}</div></div>`;
  if (tp.key === 'cloudwatch.loggroups') extra = `<div class="panel"><div class="panel-head"><h2>${esc(t('log_events'))}</h2><button class="btn small" data-shell="aws logs tail ${esc(r.name)} --region ${esc(r.region)}">${ms('terminal', 'sm')}aws logs tail</button></div><div class="panel-body"><div class="json-view">${esc(logLines(r.name, 20).map((l) => `${l.ts}  ${l.msg}`).join('\n'))}</div></div></div>`;
  return `<div class="panel"><div class="panel-head"><h2>${esc(t('summary'))}</h2></div><div class="panel-body">${kv([...general, ...outs.map((o) => [L(o.label), fmtValue(o, r.data[o.id], r)])])}</div></div>
    ${extra}
    ${SECTIONS.filter((s) => groups[s]?.length).map((s) => `<div class="panel"><div class="panel-head"><h2>${esc(s === 'main' ? t('sec_config') : t(`sec_${s}`))}</h2>${s === 'main' && tp.fields.some((f) => !f.imm) ? `<a class="btn small" href="${resRoute(tp, r)}/edit">${esc(t('edit'))}</a>` : ''}</div><div class="panel-body">${kv(groups[s].map((f) => [L(f.label), fmtValue(f, r.data[f.id], r)]))}</div></div>`).join('')}
    ${codeFields.map((f) => `<div class="panel"><div class="panel-head"><h2>${esc(L(f.label))}</h2></div><div class="panel-body"><div class="json-view">${esc(f.json ? prettyJson(r.data[f.id]) : r.data[f.id])}</div></div></div>`).join('')}`;
}
async function eksExtra(r) {
  const issuer = String(r.data.oidc_issuer || '').replace('https://', '');
  const [roles, oidc] = await Promise.all([listOf('iam.roles', 'global'), listOf('iam.oidc', 'global')]);
  const irsa = roles.filter((x) => x.data.oidc_provider === issuer);
  const has = oidc.some((o) => o.name === issuer);
  return `<div class="panel"><div class="panel-head"><h2>${esc(t('kubeconfig'))}</h2></div><div class="panel-body">
      <div class="cmdbox">aws eks update-kubeconfig --region ${esc(r.region)} --name ${esc(r.name)}\nkubectl get nodes</div>
      <div style="margin-top:10px" class="actions"><button class="btn small" data-shell="aws eks update-kubeconfig --region ${esc(r.region)} --name ${esc(r.name)}">${ms('terminal', 'sm')}${esc(t('run_in_shell'))}</button></div></div></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('irsa_roles'))} <span class="count">(${irsa.length})</span></h2>
      ${has ? '<span class="badge green">OIDC provider</span>' : `<span class="badge red">OIDC</span><button class="btn small" data-action="associate-oidc">${esc(getLang() === 'es' ? 'Asociar proveedor OIDC' : 'Associate OIDC provider')}</button>`}</div>
      <div class="panel-body flush">${has ? '' : `<div class="alert warn" style="margin:12px 20px">${ms('error')}<div class="txt">${esc(t('no_oidc'))}</div></div>`}
      <table class="tbl"><thead><tr><th>Role</th><th>ServiceAccount (sub)</th><th>${esc(getLang() === 'es' ? 'Políticas' : 'Policies')}</th></tr></thead><tbody>
      ${irsa.map((x) => `<tr><td><a href="#/s/iam/roles/${x.id}">${esc(x.name)}</a></td><td class="mono">${esc(x.data.oidc_sub)}</td><td>${[...(x.data.policies || []), ...(x.data.customer_policies || [])].map((p) => `<span class="chip">${esc(p)}</span>`).join('')}</td></tr>`).join('') || `<tr><td colspan="3" class="muted">—</td></tr>`}
      </tbody></table></div></div>`;
}
async function upgradeInsightsHtml(r) {
  const [ngs, addons, pods] = await Promise.all([listOf('eks.nodegroups', r.region), listOf('eks.addons', r.region), listOf('eks.podidentity', r.region)]);
  const mine = (x) => x.data.cluster === r.name && x.region === r.region;
  const next = nextEksVersion(r.data.version);
  const items = [];
  if (EKS_EXTENDED.includes(r.data.version)) items.push(['warn', t('extended_cost')]);
  for (const n of ngs.filter(mine)) if (n.data.version !== r.data.version) items.push(['err', t('ng_skew', n.name, n.data.version, r.data.version)]);
  for (const a of addons.filter(mine)) { const def = addonVersion(a.name, r.data.version); if (EKS_ADDONS[a.name] && a.data.addon_version !== def) items.push(['warn', t('addon_old', a.name, a.data.addon_version, r.data.version, def)]); }
  if (pods.some(mine) && !addons.some((a) => mine(a) && a.name === 'eks-pod-identity-agent')) items.push(['warn', t('pod_identity_agent')]);
  const ok = !items.some((x) => x[0] === 'err');
  return `<p><b>Kubernetes ${esc(r.data.version)}</b> · ${esc(r.data.platform_version || '')} — ${next ? esc(t('next_version', next)) : esc(t('latest_version'))}</p>
    ${items.map(([k, m]) => `<div class="insight">${ms(k === 'err' ? 'error' : 'info')}<div>${esc(m)}</div></div>`).join('')}
    ${ok && next ? `<div class="alert ok">${ms('check_circle')}<div class="txt">${esc(t('upgrade_ok', next))}</div></div>` : ''}
    <p class="small muted">${esc(getLang() === 'es' ? 'Orden recomendado: plano de control → complementos (vpc-cni, coredns, kube-proxy) → grupos de nodos. EKS sólo sube una versión menor cada vez.' : 'Recommended order: control plane → add-ons (vpc-cni, coredns, kube-proxy) → node groups. EKS upgrades one minor version at a time.')}</p>`;
}
async function childTab(tp, r, ct) {
  const pf = ct.fields.find((f) => f.parent && f.ref === tp.key);
  const key = tp.idPrefix ? r.rid : r.name;
  const rows = (await listOf(ct.key, isGlobal(ct) ? 'global' : r.region)).filter((x) => x.data[pf.id] === key);
  const cols = [...ct.outputs.filter((o) => o.col && o.id !== 'id'), ...ct.fields.filter((f) => f.col && f.id !== pf.id)];
  if (rows.some((x) => x.transitioning)) state.timer = setTimeout(() => softRefresh(), 2000);
  return `<div class="panel"><div class="panel-head"><h2>${esc(L(ct.label))} <span class="count">(${rows.length})</span></h2>
    <div class="actions"><a class="btn primary" href="${typeRoute(ct)}/create">${esc(ct.createLabel ? L(ct.createLabel) : t('create_x', L(ct.singular)))}</a></div></div>
    <div class="panel-body flush"><table class="tbl"><thead><tr><th>${esc(nameLabel(ct))}</th>${cols.map((c) => `<th>${esc(L(c.label))}</th>`).join('')}${ct.status ? `<th>${esc(t('status'))}</th>` : ''}<th></th></tr></thead><tbody>
    ${rows.map((x) => `<tr><td><a href="${resRoute(ct, x)}">${esc(x.name)}</a></td>${cols.map((c) => `<td>${fmtValue(c, x.data[c.id], x)}</td>`).join('')}${ct.status ? `<td>${statusHtml(x)}</td>` : ''}<td>${ct.actions.filter((a) => (!a.from || a.from.includes(x.status)) && !x.transitioning).slice(0, 2).map((a) => `<button class="btn small" data-child-act="${x.id}:${a.id}">${esc(L(a.label))}</button>`).join(' ')}</td></tr>`).join('') || `<tr><td colspan="${cols.length + 3}"><div class="empty"><b>${esc(t('no_rows'))}</b></div></td></tr>`}
    </tbody></table></div></div>${(() => { state.bind2 = (c) => { $$('[data-child-act]', c).forEach((b) => { b.onclick = async () => { const [id, aid] = b.dataset.childAct.split(':'); const x = rows.find((y) => String(y.id) === id); if (await runAction(ct, x, ct.actions.find((a) => a.id === aid))) render(true); }; }); }; return ''; })()}`;
}
async function relatedTab(r) {
  const rel = await API.get(`${A()}/resources/${r.id}/related`);
  return `<div class="panel"><div class="panel-head"><h2>${esc(t('related'))} <span class="count">(${rel.length})</span></h2><div class="sub">${esc(getLang() === 'es' ? 'Recursos que hacen referencia a este (dependencias). Para eliminarlo, normalmente hay que eliminarlos antes.' : 'Resources that reference this one (dependencies). They usually must be deleted first.')}</div></div>
    <div class="panel-body flush"><table class="tbl"><thead><tr><th>${esc(t('type'))}</th><th>${esc(t('name'))}</th><th>${esc(t('id'))}</th><th>${esc(t('region'))}</th><th>${esc(t('status'))}</th></tr></thead><tbody>
    ${rel.map((x) => { const ct = getType(x.type); return `<tr><td>${esc(L(svcOfType(ct).label))} · ${esc(L(ct.singular))}</td><td><a href="${resRoute(ct, x.resource)}">${esc(x.resource.name)}</a></td><td class="mono">${esc(x.resource.rid)}</td><td>${esc(x.resource.region)}</td><td>${statusHtml(x.resource)}</td></tr>`; }).join('') || `<tr><td colspan="5" class="muted">—</td></tr>`}
    </tbody></table></div></div>`;
}
async function eventsTab(r) {
  const ev = await API.get(`${A()}/activity?name=${encodeURIComponent(r.name)}&limit=100`);
  return `<div class="panel"><div class="panel-head"><h2>${esc(t('cloudtrail_events'))} <span class="count">(${ev.length})</span></h2></div><div class="panel-body flush">${eventsTable(ev)}</div></div>`;
}
function eventsTable(ev) {
  return `<table class="tbl"><thead><tr><th>${esc(t('event_name'))}</th><th>${esc(t('event_time'))}</th><th>${esc(t('user_name'))}</th><th>${esc(t('event_source'))}</th><th>${esc(t('resource_name'))}</th><th>${esc(t('region'))}</th><th>User agent</th></tr></thead><tbody>
    ${ev.map((e) => `<tr><td>${e.error ? `<span class="st err">${esc(e.event_name)}</span>` : esc(e.event_name)}</td><td>${fmtDate(e.ts)}</td><td>${esc(String(e.actor).split('/').pop())}</td><td class="mono small">${esc(e.event_source)}</td><td>${esc(e.name)}</td><td>${esc(e.region)}</td><td class="small muted">${esc(/cli/i.test(e.user_agent) ? 'aws-cli (CloudShell)' : /console|Internal/.test(e.user_agent) ? 'Console' : e.user_agent)}</td></tr>`).join('') || `<tr><td colspan="7" class="muted">—</td></tr>`}</tbody></table>`;
}
function jsonTab(tp, r) {
  const cli = new AwsCli({ account: () => state.account, region: () => state.region, identity: () => state.identity, lang: getLang, print() {}, fs: { get() {}, set() {}, del() {} }, api: API, onChange() {} });
  const obj = cli.genericRepr(tp, r);
  const svc = svcOfType(tp);
  return `<div class="panel"><div class="panel-head"><h2>JSON</h2><button class="btn small" data-copy="${esc(JSON.stringify(obj, null, 2))}">${ms('content_copy', 'sm')}${esc(t('copy'))}</button>
    <button class="btn small" data-shell="aws ${esc(tp.cliSvc || svc.cli)} ${esc(tp.cliList || 'help')}${isGlobal(tp) ? '' : ` --region ${esc(r.region)}`}">${ms('terminal', 'sm')}aws ${esc(tp.cliSvc || svc.cli)} ${esc(tp.cliList || '')}</button></div>
    <div class="panel-body"><div class="json-view">${esc(JSON.stringify(obj, null, 2))}</div></div></div>`;
}
// ---------- Monitorización (métricas sintéticas deterministas)
const MONITOR = {
  'ec2.instances': [['AWS/EC2', 'CPUUtilization', '%'], ['AWS/EC2', 'NetworkIn', 'bytes'], ['AWS/EC2', 'NetworkOut', 'bytes'], ['AWS/EC2', 'StatusCheckFailed', 'count']],
  'eks.clusters': [['ContainerInsights', 'node_cpu_utilization', '%'], ['ContainerInsights', 'node_memory_utilization', '%'], ['AWS/EKS', 'apiserver_request_total', 'count'], ['ContainerInsights', 'pod_number_of_container_restarts', 'count']],
  'eks.nodegroups': [['ContainerInsights', 'node_cpu_utilization', '%'], ['ContainerInsights', 'node_memory_utilization', '%']],
  'rds.instances': [['AWS/RDS', 'CPUUtilization', '%'], ['AWS/RDS', 'DatabaseConnections', 'count'], ['AWS/RDS', 'FreeStorageSpace', 'bytes'], ['AWS/RDS', 'ReadLatency', 's']],
  'lambda.functions': [['AWS/Lambda', 'Invocations', 'count'], ['AWS/Lambda', 'Errors', 'count'], ['AWS/Lambda', 'Duration', 'ms'], ['AWS/Lambda', 'Throttles', 'count']],
  'elb.loadbalancers': [['AWS/ELB', 'ActiveFlowCount', 'count'], ['AWS/ELB', 'ProcessedBytes', 'bytes'], ['AWS/ELB', 'TargetResponseTime', 's'], ['AWS/ELB', 'UnHealthyHostCount', 'count']],
  'sqs.queues': [['AWS/SQS', 'ApproximateNumberOfMessagesVisible', 'count'], ['AWS/SQS', 'NumberOfMessagesSent', 'count']],
  'apigateway.apis': [['AWS/ApiGateway', 'Count', 'count'], ['AWS/ApiGateway', '4xx', 'count'], ['AWS/ApiGateway', '5xx', 'count'], ['AWS/ApiGateway', 'Latency', 'ms']],
  'cloudwatch.canaries': [['CloudWatchSynthetics', 'SuccessPercent', '%'], ['CloudWatchSynthetics', 'Duration', 'ms']],
  'elasticache.clusters': [['AWS/ElastiCache', 'CPUUtilization', '%'], ['AWS/ElastiCache', 'CurrConnections', 'count']],
  'msk.clusters': [['AWS/Kafka', 'BytesInPerSec', 'bytes'], ['AWS/Kafka', 'CpuUser', '%']],
  'opensearch.domains': [['AWS/ES', 'CPUUtilization', '%'], ['AWS/ES', 'SearchRate', 'count']],
  'cloudfront.distributions': [['AWS/CloudFront', 'Requests', 'count'], ['AWS/CloudFront', '5xxErrorRate', '%']],
};
const hasMonitoring = (tp) => !!MONITOR[tp.key];
function series(seed, n = 48, unit = '%') {
  let s = hash(seed);
  const rnd = () => { s = (s * 1103515245 + 12345) >>> 0; return (s % 10000) / 10000; };
  const base = unit === '%' ? 20 + rnd() * 40 : unit === 'bytes' ? 1e6 + rnd() * 5e7 : unit === 'ms' || unit === 's' ? 20 + rnd() * 200 : 10 + rnd() * 400;
  return Array.from({ length: n }, (_, k) => Math.max(0, base * (0.75 + 0.35 * Math.sin(k / 6 + rnd()) + rnd() * 0.3)));
}
function spark(seed, { unit = '%', th = null, alarm = false } = {}) {
  const v = series(seed, 48, unit);
  if (alarm && th !== null) for (let k = 40; k < 48; k++) v[k] = Math.max(v[k], th * 1.2);
  const max = Math.max(...v, th ?? 0) * 1.1 || 1;
  const W = 600, H = 120;
  const pts = v.map((x, k) => `${(k / (v.length - 1)) * W},${H - (x / max) * H}`);
  const fmt = (x) => (unit === 'bytes' ? `${(x / 1e6).toFixed(1)} MB` : unit === '%' ? `${x.toFixed(1)} %` : `${x.toFixed(1)}${unit === 'count' ? '' : ' ' + unit}`);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path class="area" d="M0,${H} L${pts.join(' L')} L${W},${H} Z"/><path class="line" d="M${pts.join(' L')}"/>${th !== null ? `<line class="th" x1="0" x2="${W}" y1="${H - (th / max) * H}" y2="${H - (th / max) * H}"/>` : ''}</svg>
    <div class="legend"><span><i style="background:#0972d3"></i>avg ${fmt(v.reduce((a, b) => a + b, 0) / v.length)} · max ${fmt(Math.max(...v))}</span>${th !== null ? `<span><i style="background:#d91515"></i>threshold ${esc(th)}</span>` : ''}<span>${esc(t('last_hour'))}</span></div>`;
}
function monitoringTab(tp, r) {
  return `<div class="grid g2">${MONITOR[tp.key].map(([ns, m, unit]) => `<div class="panel"><div class="panel-head"><h2 style="font-size:15px">${esc(m)} <span class="muted small">${esc(ns)}</span></h2></div><div class="panel-body">${spark(r.rid + m, { unit })}</div></div>`).join('')}</div>`;
}

// ================================================================ Facturación
async function pageBilling() {
  const [s, budgets] = await Promise.all([API.get(`${A()}/summary?region=${state.region}`), listOf('billing.budgets', 'global')]);
  const top = Object.entries(s.cost).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...top.map((x) => x[1]));
  return `${crumbs([['Billing and Cost Management', '#/billing'], [t('billing_home'), '']])}
    <div class="page-head"><h1>${esc(t('billing_home'))}</h1><div class="actions"><a class="btn" href="#/costexplorer">${esc(t('cost_explorer'))}</a><a class="btn" href="#/pricing">${esc(t('pricing_calc'))}</a></div></div>
    <div class="alert info">${ms('info')}<div class="txt">${esc(t('pay_for_use'))}</div></div>
    <div class="grid g3"><div class="panel"><div class="panel-body kpi"><span class="v">${money(s.mtd)}</span><span class="k">${esc(t('mtd'))} (${s.day}/${s.daysInMonth})</span></div></div>
      <div class="panel"><div class="panel-body kpi"><span class="v">${money(s.forecast)}</span><span class="k">${esc(t('forecast'))}</span></div></div>
      <div class="panel"><div class="panel-body kpi"><span class="v">${money(s.runRate)}</span><span class="k">${esc(t('run_rate'))}</span></div></div></div>
    <div class="grid g2">
      <div class="panel"><div class="panel-head"><h2>${esc(t('cost_by_service'))}</h2><span class="muted small">${esc(t('monthly'))}</span></div><div class="panel-body">${top.slice(0, 14).map(([k, v]) => `<div class="hbar"><span>${esc(L(getService(k)?.label || { en: k }))}</span><div class="track"><div class="fillb" style="width:${(v / max) * 100}%;background:#0972d3"></div></div><span class="val">${money(v)}</span></div>`).join('')}</div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(t('budget_health'))}</h2><a class="btn small" href="#/s/billing/budgets/create">${esc(t('create'))}</a></div><div class="panel-body">
        ${budgets.map((b) => { const pct = Math.round((s.forecast / b.data.amount) * 100); const act = Math.round((s.mtd / b.data.amount) * 100); return `<div style="margin-bottom:14px"><div style="display:flex;justify-content:space-between"><a href="#/s/billing/budgets/${b.id}">${esc(b.name)}</a><span>${money(b.data.amount, 0)}</span></div><div class="meter ${pct >= 100 ? 'err' : pct >= 80 ? 'warn' : ''}"><div style="width:${Math.min(100, act)}%"></div></div><div class="small muted">${esc(getLang() === 'es' ? 'Real' : 'Actual')} ${act}% · ${esc(getLang() === 'es' ? 'Previsto' : 'Forecasted')} ${pct}%${pct >= 100 ? ` · <span class="st err">${esc(getLang() === 'es' ? 'superará el presupuesto' : 'will exceed budget')}</span>` : ''}</div></div>`; }).join('') || '<p class="muted">—</p>'}
      </div></div></div>`;
}
async function pageCostExplorer() {
  const s = await API.get(`${A()}/summary?region=${state.region}`);
  const p = new URLSearchParams(location.hash.split('?')[1] || '');
  const by = p.get('by') || 'service';
  const src = by === 'region' ? s.costRegion : by === 'type' ? s.costType : s.cost;
  const lbl = (k) => (by === 'service' ? L(getService(k)?.label || { en: k }) : by === 'type' ? `${L(svcOfType(getType(k)).label)} · ${L(getType(k).label)}` : k);
  const rows = Object.entries(src).sort((a, b) => b[1] - a[1]);
  const total = rows.reduce((a, [, v]) => a + v, 0);
  const max = Math.max(...s.daily, s.runRate / s.daysInMonth) || 1;
  const growth = Number(p.get('g') || 5), months = Math.min(24, Number(p.get('m') || 12));
  const nodes = await listOf('eks.nodegroups', 'all');
  const nodeCount = nodes.reduce((a, n) => a + (n.data.desired || 0), 0);
  const proj = Array.from({ length: months }, (_, k) => ({ m: k + 1, cost: s.runRate * (1 + growth / 100) ** (k + 1), nodes: Math.ceil(nodeCount * (1 + growth / 100) ** (k + 1)) }));
  state.bind2 = null;
  state.bind = (c) => {
    $$('[data-by]', c).forEach((b) => { b.onclick = () => { location.hash = `#/costexplorer?by=${b.dataset.by}&g=${growth}&m=${months}`; }; });
    $('#cap-form', c).onsubmit = (e) => { e.preventDefault(); location.hash = `#/costexplorer?by=${by}&g=${$('#cap-g', c).value}&m=${$('#cap-m', c).value}`; };
  };
  return `${crumbs([['Billing and Cost Management', '#/billing'], [t('cost_explorer'), '']])}
    <div class="page-head"><h1>${esc(t('cost_explorer'))}</h1><div class="actions"><button class="btn" data-shell="aws ce get-cost-and-usage --time-period Start=${new Date().toISOString().slice(0, 8)}01,End=${new Date().toISOString().slice(0, 10)} --granularity MONTHLY --metrics UnblendedCost --group-by Type=DIMENSION,Key=SERVICE">${ms('terminal', 'sm')}aws ce get-cost-and-usage</button></div></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('daily_costs'))}</h2><div class="legend"><span><i style="background:#0972d3"></i>${esc(getLang() === 'es' ? 'Real' : 'Actual')}</span><span><i style="background:#539fe5"></i>${esc(getLang() === 'es' ? 'Previsión' : 'Forecast')}</span></div></div><div class="panel-body">
      <div class="bars">${s.daily.map((v, k) => (k < s.day ? `<div class="b" style="height:${(v / max) * 100}%" title="${k + 1}: ${money(v)}"></div>` : `<div class="b fc" style="height:${(s.runRate / s.daysInMonth / max) * 100}%" title="${k + 1}: ~${money(s.runRate / s.daysInMonth)}"></div>`)).join('')}</div>
      <div class="grid g3" style="margin-top:14px"><div class="kpi"><span class="v">${money(s.mtd)}</span><span class="k">${esc(t('mtd'))}</span></div><div class="kpi"><span class="v">${money(s.forecast)}</span><span class="k">${esc(t('forecast'))}</span></div><div class="kpi"><span class="v">${money(s.runRate)}</span><span class="k">${esc(t('run_rate'))}</span></div></div></div></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('group_by'))}</h2><div class="actions">${[['service', t('service')], ['region', t('region')], ['type', t('resource_type')]].map(([k, v]) => `<button class="btn small ${by === k ? 'primary' : ''}" data-by="${k}">${esc(v)}</button>`).join('')}</div></div>
      <div class="panel-body flush"><table class="tbl"><thead><tr><th>${esc(by === 'service' ? t('service') : by === 'region' ? t('region') : t('resource_type'))}</th><th>${esc(t('monthly'))}</th><th>%</th><th>${esc(t('mtd'))}</th></tr></thead><tbody>
      ${rows.map(([k, v]) => `<tr><td>${esc(lbl(k))}</td><td>${money(v)}</td><td>${((v / total) * 100).toFixed(1)} %</td><td>${money((v * s.day) / s.daysInMonth)}</td></tr>`).join('')}
      <tr><td><b>${esc(t('total'))}</b></td><td><b>${money(total)}</b></td><td>100 %</td><td><b>${money(s.mtd)}</b></td></tr></tbody></table></div></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('capacity_forecast'))}</h2><div class="sub">${esc(getLang() === 'es' ? 'Proyección del ritmo mensual actual y de los nodos de EKS con un crecimiento compuesto (planificación de capacidad).' : 'Projection of the current monthly run rate and EKS nodes with compound growth (capacity planning).')}</div></div>
      <div class="panel-body"><form id="cap-form" class="actions" style="margin-bottom:14px"><label>${esc(t('growth'))} <input class="inp" id="cap-g" type="number" value="${growth}" style="width:90px"></label><label>${esc(t('months'))} <input class="inp" id="cap-m" type="number" value="${months}" min="1" max="24" style="width:80px"></label><button class="btn small" type="submit">${esc(t('refresh'))}</button></form>
      <table class="tbl"><thead><tr><th>${esc(getLang() === 'es' ? 'Mes' : 'Month')}</th><th>${esc(t('monthly'))}</th><th>${esc(t('nodes'))}</th><th>${esc(getLang() === 'es' ? 'Acumulado' : 'Cumulative')}</th></tr></thead><tbody>
      ${proj.map((x, k) => `<tr><td>+${x.m}</td><td>${money(x.cost, 0)}</td><td>${x.nodes}</td><td>${money(proj.slice(0, k + 1).reduce((a, y) => a + y.cost, 0), 0)}</td></tr>`).join('')}</tbody></table></div></div>`;
}
function pagePricing() {
  const items = state.settings.calc || [];
  const priced = Object.values(TYPES).filter((x) => x.estimate);
  const costOf = (it) => { const tp = getType(it.type); try { return (Number(tp.estimate(it.data || {}, { region: it.region })) || 0) * (it.qty || 1); } catch { return 0; } };
  const total = items.reduce((a, it) => a + costOf(it), 0);
  state.bind = (c) => {
    $('#calc-add', c).onclick = () => addCalcItem();
    $('#calc-clear', c).onclick = () => { saveSettings({ calc: [] }); render(true); };
    $('#calc-import', c).onclick = async () => {
      const all = [];
      for (const tp of priced) { const rows = await listOf(tp.key, isGlobal(tp) ? 'global' : state.region); for (const r of rows.filter((x) => isGlobal(tp) || x.region === state.region)) all.push({ type: tp.key, name: r.name, data: r.data, region: r.region === 'global' ? state.region : r.region, qty: 1 }); }
      saveSettings({ calc: all.slice(0, 200) }); render(true);
    };
    $$('[data-rm]', c).forEach((b) => { b.onclick = () => { const n = [...items]; n.splice(Number(b.dataset.rm), 1); saveSettings({ calc: n }); render(true); }; });
    $$('[data-qty]', c).forEach((b) => { b.onchange = () => { const n = [...items]; n[Number(b.dataset.qty)].qty = Math.max(1, Number(b.value) || 1); saveSettings({ calc: n }); render(true); }; });
  };
  return `${crumbs([['Billing and Cost Management', '#/billing'], [t('pricing_calc'), '']])}
    <div class="page-head"><h1>${esc(t('pricing_calc'))}</h1><div class="desc">${esc(t('pricing_desc'))}</div>
      <div class="actions"><button class="btn" id="calc-import">${esc(t('import_current'))}</button><button class="btn" id="calc-clear">${esc(t('clear_estimate'))}</button><button class="btn primary" id="calc-add">${esc(t('add_service'))}</button></div></div>
    <div class="grid g3"><div class="panel"><div class="panel-body kpi"><span class="v">${money(0)}</span><span class="k">${esc(t('upfront'))}</span></div></div>
      <div class="panel"><div class="panel-body kpi"><span class="v">${money(total)}</span><span class="k">${esc(t('monthly'))}</span></div></div>
      <div class="panel"><div class="panel-body kpi"><span class="v">${money(total * 12)}</span><span class="k">${esc(t('twelve_months'))}</span></div></div></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('my_estimate'))} <span class="count">(${items.length})</span></h2><span class="muted small">${esc(t('simulated'))}</span></div><div class="panel-body flush">
      <div class="calc-line muted small"><b>${esc(t('service'))}</b><b>${esc(t('quantity'))}</b><b>${esc(t('monthly'))}</b><span></span></div>
      ${items.map((it, i) => { const tp = getType(it.type); return `<div class="calc-line"><div><b>${esc(L(svcOfType(tp).label))}</b> · ${esc(L(tp.singular))} <span class="muted">${esc(it.name || '')}</span><br><span class="small muted">${esc(it.region)} · ${esc(Object.entries(it.data || {}).filter(([k, v]) => tp.fields.find((f) => f.id === k && (f.type === 'select' || f.type === 'number')) && v !== '').slice(0, 4).map(([k, v]) => `${k}=${v}`).join(', '))}</span></div><input class="inp" type="number" min="1" value="${it.qty || 1}" data-qty="${i}"><span>${money(costOf(it))}</span><button class="btn icon small" data-rm="${i}">${ms('delete', 'sm')}</button></div>`; }).join('') || `<div class="empty">${esc(t('no_rows'))}</div>`}
    </div></div>`;
}
async function addCalcItem() {
  const priced = Object.values(TYPES).filter((x) => x.estimate);
  let tp = priced[0];
  const draw = (bg) => {
    const flds = tp.fields.filter((f) => ['select', 'number', 'bool'].includes(f.type) && !f.regional);
    $('#calc-fields', bg).innerHTML = `<div class="field"><label>${esc(t('region'))}</label><select name="__region">${REGIONS.map((r) => `<option value="${r.code}" ${r.code === state.region ? 'selected' : ''}>${esc(L(r.label))}</option>`).join('')}</select></div>${flds.map((f) => fieldHtml(f, f.def, { refOpts: {}, editing: false, tp })).join('')}<div class="field"><label>${esc(t('quantity'))}</label><input type="number" name="__qty" value="1" min="1"></div><div class="kpi"><span class="v" id="calc-est"></span><span class="k">${esc(t('monthly'))}</span></div>`;
    const upd = () => { const d = readForm(bg, flds); let c = 0; try { c = (Number(tp.estimate(d, { region: $('[name=__region]', bg).value })) || 0) * (Number($('[name=__qty]', bg).value) || 1); } catch { c = 0; } $('#calc-est', bg).textContent = money(c); };
    $('#calc-fields', bg).oninput = upd; $('#calc-fields', bg).onchange = upd; upd();
    return flds;
  };
  const body = `<div class="field"><label>${esc(t('service'))}</label><select id="calc-type">${priced.map((x) => `<option value="${x.key}">${esc(L(svcOfType(x).label))} · ${esc(L(x.label))}</option>`).join('')}</select></div><div id="calc-fields"></div>`;
  let flds = [];
  setTimeout(() => { const bg = $('.modal-bg'); flds = draw(bg); $('#calc-type', bg).onchange = (e) => { tp = getType(e.target.value); flds = draw(bg); }; }, 0);
  await modal({
    title: t('add_service'), body, okText: t('add_to_estimate'),
    onOk: (bg) => { const d = readForm(bg, flds); saveSettings({ calc: [...(state.settings.calc || []), { type: tp.key, data: d, region: $('[name=__region]', bg).value, qty: Number($('[name=__qty]', bg).value) || 1 }] }); render(true); return true; },
  });
}

// ================================================================ CloudTrail / CloudWatch
async function pageCloudTrail() {
  const p = new URLSearchParams(location.hash.split('?')[1] || '');
  const q = p.get('event') || '', n = p.get('name') || '';
  const ev = await API.get(`${A()}/activity?limit=300${q ? `&event=${encodeURIComponent(q)}` : ''}${n ? `&name=${encodeURIComponent(n)}` : ''}`);
  state.bind = (c) => { $('#ct-form', c).onsubmit = (e) => { e.preventDefault(); location.hash = `#/cloudtrail?event=${encodeURIComponent($('#ct-ev', c).value)}&name=${encodeURIComponent($('#ct-name', c).value)}`; }; };
  return `${crumbs([['CloudTrail', '#/s/cloudtrail'], [t('event_history'), '']])}
    <div class="page-head"><h1>${esc(t('event_history'))} <span class="muted" style="font-weight:400">(${ev.length})</span></h1><div class="actions"><button class="btn" data-shell="aws cloudtrail lookup-events --max-results 10 --query &quot;Events[].[EventTime,EventName,Username]&quot; --output table">${ms('terminal', 'sm')}lookup-events</button></div>
      <div class="desc">${esc(getLang() === 'es' ? 'Cada operación de la consola y de la AWS CLI de CloudShell queda registrada (90 días de eventos de administración).' : 'Every console and CloudShell AWS CLI operation is recorded (90 days of management events).')}</div></div>
    <div class="panel"><form class="tbar" id="ct-form"><div class="filter">${ms('search', 'sm')}<input id="ct-ev" value="${esc(q)}" placeholder="${esc(t('event_name'))}"></div><div class="filter">${ms('search', 'sm')}<input id="ct-name" value="${esc(n)}" placeholder="${esc(t('resource_name'))}"></div><button class="btn small" type="submit">${esc(t('search'))}</button></form>
      <div class="panel-body flush" style="overflow:auto">${eventsTable(ev)}</div></div>`;
}
async function pageMetrics() {
  const cli = new AwsCli({ account: () => state.account, region: () => state.region, identity: () => state.identity, lang: getLang, print() {}, fs: { get() {}, set() {}, del() {} }, api: API, onChange() {} });
  const metrics = await cli.metricsCatalog(state.region);
  const p = new URLSearchParams(location.hash.split('?')[1] || '');
  const ns = p.get('ns') || '';
  const pick = Number(p.get('i') ?? -1);
  const byNs = {};
  metrics.forEach((m, i) => (byNs[m.Namespace] ||= []).push({ ...m, i }));
  const sel = metrics[pick];
  return `${crumbs([['CloudWatch', '#/s/cloudwatch'], [t('all_metrics'), '']])}
    <div class="page-head"><h1>${esc(t('all_metrics'))}</h1><div class="actions"><button class="btn" data-shell="aws cloudwatch list-metrics --namespace ${esc(ns || 'AWS/EC2')} --output table">${ms('terminal', 'sm')}list-metrics</button></div></div>
    ${sel ? `<div class="panel"><div class="panel-head"><h2>${esc(sel.Namespace)} · ${esc(sel.MetricName)}</h2><span class="muted small">${esc(sel.Dimensions.map((d) => `${d.Name}=${d.Value}`).join(', '))}</span></div><div class="panel-body">${spark(JSON.stringify(sel), { unit: /CPU|Percent|utilization/i.test(sel.MetricName) ? '%' : /Bytes|Storage/i.test(sel.MetricName) ? 'bytes' : 'count' })}</div></div>` : ''}
    <div class="grid g2"><div class="panel"><div class="panel-head"><h2>${esc(t('browse'))}</h2><span class="muted">${esc(state.region)}</span></div><div class="panel-body flush"><table class="tbl"><tbody>${Object.entries(byNs).map(([k, v]) => `<tr class="${k === ns ? 'sel' : ''}"><td><a href="#/cloudwatch/metrics?ns=${encodeURIComponent(k)}">${esc(k)}</a></td><td class="muted">${v.length}</td></tr>`).join('')}</tbody></table></div></div>
      <div class="panel"><div class="panel-head"><h2>${esc(ns || '—')}</h2></div><div class="panel-body flush" style="max-height:520px;overflow:auto"><table class="tbl"><tbody>${(byNs[ns] || []).map((m) => `<tr class="${m.i === pick ? 'sel' : ''}"><td><a href="#/cloudwatch/metrics?ns=${encodeURIComponent(ns)}&i=${m.i}">${esc(m.MetricName)}</a></td><td class="small muted">${esc(m.Dimensions.map((d) => `${d.Name}=${d.Value}`).join(', '))}</td></tr>`).join('')}</tbody></table></div></div></div>`;
}
async function pageInsights() {
  const groups = await listOf('cloudwatch.loggroups', state.region);
  const p = new URLSearchParams(location.hash.split('?')[1] || '');
  const g = p.get('g') || groups[0]?.name || '';
  const q = p.get('q') || 'fields @timestamp, @message\n| sort @timestamp desc\n| limit 20';
  const filt = (/filter\s+@message\s+like\s+\/(.+?)\//i.exec(q) || [])[1];
  const lim = Number((/limit\s+(\d+)/i.exec(q) || [])[1] || 20);
  const ran = p.has('g');
  const rows = ran ? logLines(g, 80).filter((l) => !filt || new RegExp(filt, 'i').test(l.msg)).reverse().slice(0, lim) : [];
  state.bind = (c) => { $('#li-form', c).onsubmit = (e) => { e.preventDefault(); location.hash = `#/cloudwatch/insights?g=${encodeURIComponent($('#li-g', c).value)}&q=${encodeURIComponent($('#li-q', c).value)}`; }; };
  return `${crumbs([['CloudWatch', '#/s/cloudwatch'], [t('logs_insights'), '']])}
    <div class="page-head"><h1>${esc(t('logs_insights'))}</h1></div>
    <div class="panel"><form class="panel-body" id="li-form"><div class="field"><label>${esc(t('select_log_group'))}</label><select id="li-g">${groups.map((x) => `<option ${x.name === g ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select></div>
      <div class="field" style="max-width:none"><textarea class="code inp" id="li-q" rows="5">${esc(q)}</textarea><div class="help">filter @message like /ERROR/ · limit N</div></div><button class="btn primary" type="submit">${esc(t('run_query'))}</button></form></div>
    ${ran ? `<div class="panel"><div class="panel-head"><h2>${esc(getLang() === 'es' ? 'Registros' : 'Logs')} <span class="count">(${rows.length})</span></h2><span class="muted small">${esc(getLang() === 'es' ? 'Registros coincidentes' : 'Records matched')}: ${rows.length} · ${esc(getLang() === 'es' ? 'escaneados' : 'scanned')}: 80</span></div><div class="panel-body flush"><table class="tbl"><thead><tr><th>@timestamp</th><th>@message</th></tr></thead><tbody>${rows.map((l) => `<tr><td class="mono small" style="white-space:nowrap">${esc(l.ts.slice(0, 23).replace('T', ' '))}</td><td class="mono small">${esc(l.msg)}</td></tr>`).join('')}</tbody></table></div></div>` : ''}`;
}

// ================================================================ Ajustes
function pageSettings() {
  state.bind = (c) => {
    const f = $('#settings-form', c);
    f.onchange = () => {
      const lang = $('[name=lang]', f).value, dark = $('[name=dark]', f).checked, region = $('[name=region]', f).value, user = $('[name=iam_user]', f).value.trim();
      const langChanged = lang !== getLang();
      saveSettings({ lang, dark, region, iam_user: user || state.settings.iam_user });
      state.region = region;
      document.body.classList.toggle('dark', dark);
      if (langChanged) { setLang(lang); renderFrame(); renderTopbar(); render(); if (shell) { shell = null; state.shellOpen = false; document.body.classList.remove('shell-open'); } }
      else renderTopbar();
    };
    $('#btn-reset', c).onclick = () => modal({
      title: t('reset_db'), body: `<p>${esc(t('reset_db_desc'))}</p>`, okText: t('reset_db'), danger: true,
      onOk: async () => { await API.post('/reset'); await loadMeta(); flash('ok', t('reset_db')); location.hash = '#/'; render(); return true; },
    });
  };
  return `${crumbs([[t('console_home'), '#/'], [t('settings'), '']])}
    <div class="page-head"><h1>${esc(t('settings'))}</h1></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('preferences'))}</h2></div><form class="panel-body" id="settings-form">
      <div class="field"><label>${esc(t('language'))}</label><select name="lang"><option value="es" ${getLang() === 'es' ? 'selected' : ''}>Español</option><option value="en" ${getLang() === 'en' ? 'selected' : ''}>English (US)</option></select></div>
      <div class="field"><label class="chk"><input type="checkbox" name="dark" ${state.settings.dark ? 'checked' : ''}> ${esc(t('visual_mode'))}: ${esc(t('dark'))}</label></div>
      <div class="field"><label>${esc(t('default_region'))}</label><select name="region">${REGIONS.map((r) => `<option value="${r.code}" ${r.code === state.region ? 'selected' : ''}>${esc(L(r.label))} (${r.code})</option>`).join('')}</select></div>
      <div class="field"><label>${esc(t('iam_user'))}</label><input type="text" name="iam_user" value="${esc(state.settings.iam_user || '')}"></div>
    </form></div>
    <div class="panel"><div class="panel-head"><h2>${esc(t('reset_db'))}</h2></div><div class="panel-body"><p class="muted">${esc(t('reset_db_desc'))}</p>
      <div class="actions"><a class="btn" href="/api/aws/export" download="aws-simulator-export.json">${ms('download', 'sm')}${esc(t('export_db'))}</a><button class="btn danger" id="btn-reset">${ms('delete_forever', 'sm')}${esc(t('reset_db'))}</button></div></div></div>`;
}

// ================================================================ Arranque
async function loadMeta() {
  const m = await API.get('/meta');
  state.settings = m.settings; state.accounts = m.accounts; state.identity = m.identity;
  state.account = m.accounts.some((a) => a.id === m.settings.account) ? m.settings.account : m.accounts[0]?.id;
  state.region = m.settings.region || 'eu-west-1';
}
// La plataforma envía { type: 'sim-theme', theme } cuando el usuario cambia su tema con "aplicar en las áreas"
window.addEventListener('message', (e) => {
  if (e.origin !== location.origin || e.data?.type !== 'sim-theme') return;
  state.settings.dark = e.data.theme === 'dark';
  document.body.classList.toggle('dark', state.settings.dark);
  const cb = document.querySelector('#settings-form [name="dark"]');
  if (cb) cb.checked = state.settings.dark;
});
async function start() {
  startIcons();
  try { await loadMeta(); } catch (e) {
    document.getElementById('app').innerHTML = `<div style="padding:40px"><div class="alert err"><span class="ms">error</span><div class="txt"><b>AWS console (simulator)</b><br>${esc(e.status === 401 ? 'Inicia sesión en la plataforma para usar el simulador de AWS.' : e.message)}<br><a href="/">/</a></div></div></div>`;
    return;
  }
  setLang(state.settings.lang || 'es');
  document.body.classList.toggle('dark', state.settings.dark !== false);
  renderFrame();
  window.addEventListener('hashchange', () => render());
  await render();
}
start();
