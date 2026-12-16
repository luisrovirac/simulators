// =====================================================================
//  Simulador de consola Google Cloud - Aplicación cliente (SPA)
// =====================================================================
import { SERVICES, CATEGORIES, TYPES, getType, getService, API_LIST, fieldVisible, refsTo } from './registry.js';
import { t, L, setLang, getLang } from './i18n.js';
import { Shell, buildCommand } from './shell.js';
import { startIcons } from './iconify.js';

// ---------------------------------------------------------------- Estado
const state = {
  settings: {}, projects: [], project: null, summary: null,
  listUi: {}, timer: null, seq: 0, shellOpen: false, shellH: 0, drawerOpen: false,
};

// ---------------------------------------------------------------- API
async function api(method, url, body) {
  const res = await fetch('/api/gcp' + url, { method, headers: { 'Content-Type': 'application/json', 'X-Lang': getLang() }, body: body ? JSON.stringify(body) : undefined });
  const j = await res.json().catch(() => ({}));
  if (!res.ok) { const e = new Error(j.error?.message || res.statusText); e.status = res.status; e.key = j.error?.key; throw e; }
  return j;
}
export const API = {
  get: (u) => api('GET', u), post: (u, b) => api('POST', u, b || {}), put: (u, b) => api('PUT', u, b || {}), del: (u) => api('DELETE', u),
};
const P = (pid = state.project) => `/projects/${encodeURIComponent(pid)}`;

// ---------------------------------------------------------------- Utilidades
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ms = (name, cls = '') => `<span class="ms ${cls}">${name}</span>`;
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const locale = () => (getLang() === 'es' ? 'es-ES' : 'en-US');
const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString(locale(), { dateStyle: 'medium', timeStyle: 'short' }) : '');
const money = (n, cur = 'USD') => new Intl.NumberFormat(locale(), { style: 'currency', currency: cur, maximumFractionDigits: 2 }).format(n || 0);
const typeHref = (tp) => `#/s/${tp.service}/${tp.id}`;
const resHref = (tp, r) => `${typeHref(tp)}/${r.id}`;
const curProject = () => state.projects.find((p) => p.id === state.project);
function hashStr(s) { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; }

const OK_ST = ['RUNNING', 'READY', 'RUNNABLE', 'ACTIVE', 'ENABLED', 'SERVING', 'SUCCESS', 'SUCCEEDED', 'OK', 'DONE', 'RESERVED', 'ESTABLISHED', 'VERIFIED', 'PASSING', 'APPROVED', 'SUCCESSFUL', 'SAVED', 'DRAINED'];
const STOP_ST = ['TERMINATED', 'STOPPED', 'PAUSED', 'DISABLED', 'SUSPENDED', 'CANCELLED', 'INACTIVE', 'MUTED'];
const ERR_ST = ['FAILED', 'FAILURE', 'DESTROYED', 'ERROR'];
function statusHtml(r) {
  if (!r.status) return '';
  if (r.transitioning) return `<span class="st"><span class="spinner"></span>${esc(r.status)}</span>`;
  const u = r.status.toUpperCase();
  const [cls, icon] = OK_ST.includes(u) ? ['ok', 'check_circle'] : STOP_ST.includes(u) ? ['stop', 'stop_circle'] : ERR_ST.includes(u) ? ['err', 'error'] : ['info', 'info'];
  return `<span class="st ${cls}" title="${esc(r.status)}">${ms(icon, 'fill')}${esc(r.status)}</span>`;
}

function fmtVal(f, v, { full = false } = {}) {
  if (v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length)) return '<span class="muted">—</span>';
  if (f.type === 'bool') return v ? `${ms('check', 'sm')} ${t('on')}` : `<span class="muted">${t('off')}</span>`;
  if (f.type === 'password' || f.secret) return `<span class="secret-val" data-secret="${esc(v)}">••••••••</span> <button class="btn plain" data-act="reveal">${t('show')}</button>`;
  if (Array.isArray(v)) return (full ? v : v.slice(0, 4)).map((x) => `<span class="chip">${esc(x)}</span>`).join('') + (!full && v.length > 4 ? `<span class="chip">+${v.length - 4}</span>` : '');
  if (typeof v === 'object') { const e = Object.entries(v); if (!e.length) return '<span class="muted">—</span>'; return e.map(([k, x]) => `<span class="chip">${esc(k)}: ${esc(x)}</span>`).join(''); }
  if (f.type === 'ref') { const tp = getType(f.ref); return `<a href="${typeHref(tp)}/@${encodeURIComponent(v)}">${esc(v)}</a>`; }
  if (f.link && /^https?:/.test(v)) return `<a href="${esc(v)}" target="_blank" rel="noopener" data-act="fake-link">${esc(v)}</a>`;
  if (f.type === 'code' || f.type === 'textarea') return full ? `<pre class="json" style="max-height:240px">${esc(v)}</pre>` : esc(String(v).split('\n')[0]);
  return esc(v);
}

// ---------------------------------------------------------------- Notificaciones / diálogos
function toast(msg, { err = false, action = null } = {}) {
  const el = document.createElement('div');
  el.className = 'toast' + (err ? ' err' : '');
  el.innerHTML = `${ms(err ? 'error' : 'check_circle')}<div style="flex:1">${esc(msg)}</div>${action ? `<a class="btn" style="color:#8ab4f8" href="${action.href || '#'}" data-act="${action.act || ''}" data-arg="${esc(action.arg || '')}">${esc(action.text)}</a>` : ''}`;
  $('#toasts').appendChild(el);
  setTimeout(() => el.remove(), err ? 8000 : 5000);
}
function openDialog({ title, html, buttons, wide = false, cls = '', onOpen }) {
  return new Promise((resolve) => {
    const scrim = document.createElement('div');
    scrim.className = 'dialog-scrim';
    scrim.innerHTML = `<div class="dialog ${wide ? 'wide' : ''} ${cls}" role="dialog"><h2>${title}</h2><div class="dbody">${html}</div><div class="dfoot">${buttons.map((b, i) => `<button class="btn ${b.cls || ''}" data-i="${i}" ${b.disabled ? 'disabled' : ''}>${esc(b.text)}</button>`).join('')}</div></div>`;
    document.body.appendChild(scrim);
    const close = (v) => { scrim.remove(); document.removeEventListener('keydown', onKey); resolve(v); };
    const onKey = (e) => { if (e.key === 'Escape') close(null); };
    document.addEventListener('keydown', onKey);
    scrim.addEventListener('mousedown', (e) => { if (e.target === scrim) close(null); });
    scrim.querySelectorAll('.dfoot button').forEach((b) => b.addEventListener('click', () => { const btn = buttons[+b.dataset.i]; close(btn.value !== undefined ? btn.value : btn.text); }));
    if (onOpen) onOpen(scrim, close);
  });
}
async function confirmDialog({ title, msg, okText, requireText }) {
  const html = `<p>${msg}</p>${requireText ? `<div class="field"><input type="text" id="confirm-input" autocomplete="off" placeholder="${esc(requireText)}"></div>` : ''}`;
  const v = await openDialog({
    title: esc(title), html,
    buttons: [{ text: t('cancel'), value: false }, { text: okText || t('delete'), cls: 'danger primary', value: true, disabled: !!requireText }],
    onOpen: (el) => {
      const inp = $('#confirm-input', el);
      if (inp) { inp.focus(); inp.addEventListener('input', () => { $('.dfoot button[data-i="1"]', el).disabled = inp.value !== requireText; }); }
      else setTimeout(() => $('.dfoot button[data-i="1"]', el).focus(), 0);
    },
  });
  return v === true;
}
function closeMenus() { $$('.menu, .popover, .flyout').forEach((m) => m.remove()); }
function showMenu(anchor, items) {
  closeMenus();
  const m = document.createElement('div');
  m.className = 'menu';
  m.innerHTML = items.map((it, i) => it === '-' ? '<div class="sep"></div>' : it.href ? `<a href="${it.href}">${it.icon ? ms(it.icon) : ''}${esc(it.text)}</a>` : `<button data-mi="${i}" ${it.disabled ? 'disabled' : ''}>${it.icon ? ms(it.icon) : ''}${esc(it.text)}</button>`).join('');
  document.body.appendChild(m);
  const r = anchor.getBoundingClientRect();
  const w = m.offsetWidth, h = m.offsetHeight;
  m.style.left = Math.max(8, Math.min(r.right - w, innerWidth - w - 8)) + 'px';
  m.style.top = (r.bottom + h > innerHeight - 8 ? Math.max(8, r.top - h) : r.bottom) + 'px';
  m.addEventListener('click', (e) => {
    const b = e.target.closest('button[data-mi]');
    if (b) { e.stopPropagation(); closeMenus(); items[+b.dataset.mi].onClick?.(); }
  });
}

// ---------------------------------------------------------------- Estructura base
function renderFrame() {
  document.getElementById('app').innerHTML = `
    <header class="topbar" id="topbar"></header>
    <div class="scrim hidden" id="scrim"></div>
    <nav class="drawer" id="drawer"></nav>
    <div class="layout"><aside class="sidenav hidden" id="sidenav"></aside><main class="main" id="main"></main></div>
    <section class="shell hidden" id="shell"></section>
    <div class="toasts" id="toasts"></div>`;
}
function renderTopbar() {
  const p = curProject();
  const user = state.settings.user_email || 'student@example.com';
  $('#topbar').innerHTML = `
    <button class="icon-btn" data-act="drawer" title="${esc(t('nav_menu'))}">${ms('menu', 'lg')}</button>
    <a class="logo" href="#/" title="Google Cloud"><img src="favicon.svg" alt=""><span class="g"><b class="b1">G</b><b class="r">o</b><b class="y">o</b><b class="b1">g</b><b class="gr">l</b><b class="r">e</b></span> <span class="c">Cloud</span></a>
    <button class="project-btn" data-act="pick-project" title="${esc(t('select_project'))}">${ms('account_tree', 'sm')}<span class="pname">${esc(p ? p.name : t('select_project'))}</span>${ms('arrow_drop_down')}</button>
    <div class="search-wrap">
      <div class="search-box">${ms('search')}<input id="search" type="text" autocomplete="off" placeholder="${esc(t('search_ph'))}"><button class="search-go" data-act="search-go">${esc(t('search'))}</button></div>
      <div class="search-results hidden" id="search-results"></div>
    </div>
    <span class="sim-chip" title="${esc(t('simulator_note'))}">${esc(getLang() === 'es' ? 'SIMULADOR' : 'SIMULATOR')}</span>
    <button class="icon-btn ${state.shellOpen ? 'active' : ''}" data-act="shell" title="${esc(t('activate_shell'))}">${ms('terminal')}</button>
    <button class="icon-btn" data-act="notifications" title="${esc(t('notifications'))}">${ms('notifications')}</button>
    <button class="icon-btn" data-act="help" title="${esc(t('help'))}">${ms('help')}</button>
    <button class="icon-btn" data-act="settings-menu" title="${esc(t('settings'))}">${ms('more_vert')}</button>
    <button class="avatar" data-act="account" title="${esc(user)}">${esc(user[0].toUpperCase())}</button>`;
  bindSearch();
}

// ---------------------------------------------------------------- Menú de navegación
function renderDrawer() {
  const pinned = state.settings.pinned || [];
  const cur = (state.route?.parts || [])[1];
  const item = (s) => `<a class="item ${cur === s.id && state.route.parts[0] === 's' ? 'active' : ''}" href="#/s/${s.id}" data-svc="${s.id}">${ms(s.icon)}<span class="lbl">${esc(L(s.label))}</span><span class="ms sm pin ${pinned.includes(s.id) ? 'on fill' : ''}" data-act="pin" data-arg="${s.id}" title="${esc(pinned.includes(s.id) ? t('unpin') : t('pin'))}">keep</span><span class="ms sm chev">chevron_right</span></a>`;
  $('#drawer').innerHTML = `
    <a class="item" href="#/">${ms('home')}<span class="lbl">${esc(t('cloud_overview'))}</span></a>
    <a class="item" href="#/products">${ms('apps')}<span class="lbl">${esc(t('view_all_products'))}</span></a>
    <div class="divider"></div>
    <h3>${esc(t('pinned'))}</h3>
    ${pinned.map((id) => getService(id)).filter(Boolean).map(item).join('') || `<div class="muted small" style="padding:4px 24px">—</div>`}
    <div class="divider"></div>
    ${CATEGORIES.map((c) => `<h3>${esc(L(c.label))}</h3>${SERVICES.filter((s) => s.cat === c.id).map(item).join('')}`).join('')}
    <div class="divider"></div>
    <a class="item" href="#/projects">${ms('folder_managed')}<span class="lbl">${esc(t('manage_resources'))}</span></a>
    <a class="item" href="#/activity">${ms('history')}<span class="lbl">${esc(t('activity_log'))}</span></a>
    <a class="item" href="#/settings">${ms('settings')}<span class="lbl">${esc(t('settings'))}</span></a>`;
  $$('#drawer .item[data-svc]').forEach((a) => {
    a.addEventListener('mouseenter', () => showFlyout(a, getService(a.dataset.svc)));
  });
  $('#drawer').addEventListener('mouseleave', (e) => { if (!e.relatedTarget?.closest?.('.flyout')) $$('.flyout').forEach((f) => f.remove()); });
}
function showFlyout(anchor, s) {
  $$('.flyout').forEach((f) => f.remove());
  const f = document.createElement('div');
  f.className = 'flyout';
  f.innerHTML = `<div class="fh">${esc(L(s.label))}</div>${(s.extraNav || []).map((n) => `<a href="${n.route}">${esc(L(n.label))}</a>`).join('')}${s.types.map((tp) => `<a href="${typeHref(tp)}">${esc(L(tp.label))}</a>`).join('')}`;
  document.body.appendChild(f);
  const r = anchor.getBoundingClientRect();
  f.style.top = Math.min(r.top, innerHeight - f.offsetHeight - 8) + 'px';
  f.addEventListener('mouseleave', (e) => { if (!e.relatedTarget?.closest?.('.drawer')) f.remove(); });
  f.addEventListener('click', () => toggleDrawer(false));
}
function toggleDrawer(open = !state.drawerOpen) {
  state.drawerOpen = open;
  $('#drawer').classList.toggle('open', open);
  $('#scrim').classList.toggle('hidden', !open);
  if (!open) $$('.flyout').forEach((f) => f.remove());
}

// ---------------------------------------------------------------- Barra lateral del producto
function setSidenav(svc, activeKey) {
  const el = $('#sidenav');
  if (!svc) { el.classList.add('hidden'); el.innerHTML = ''; return; }
  el.classList.remove('hidden');
  el.innerHTML = `<div class="svc-title">${ms(svc.icon)}<span>${esc(L(svc.label))}</span></div>
    ${(svc.extraNav || []).map((n) => `<a href="${n.route}" class="${activeKey === n.route ? 'active' : ''}">${ms(n.icon || 'chevron_right')}<span>${esc(L(n.label))}</span></a>`).join('')}
    ${svc.types.map((tp) => `<a href="${typeHref(tp)}" class="${activeKey === tp.key ? 'active' : ''}">${ms(typeIcon(tp))}<span>${esc(L(tp.label))}</span></a>`).join('')}`;
}
const TYPE_ICONS = { instances: 'dns', templates: 'content_copy', groups: 'workspaces', disks: 'storage', snapshots: 'photo_camera', images: 'album', clusters: 'hub', workloads: 'widgets', services: 'lan', jobs: 'work_history', functions: 'function', buckets: 'inventory_2', objects: 'description', databases: 'database', users: 'person', backups: 'backup', documents: 'article', indexes: 'format_list_numbered', tables: 'table', queries: 'manage_search', topics: 'campaign', subscriptions: 'inbox', schemas: 'data_object', environments: 'forest', datasets: 'dataset', models: 'model_training', endpoints: 'cloud_sync', workbench: 'code_blocks', pipelines: 'linear_scale', networks: 'lan', subnets: 'device_hub', firewall: 'local_fire_department', routes: 'alt_route', addresses: 'pin_drop', peerings: 'sync_alt', loadbalancers: 'balance', dnszones: 'dns', dnsrecords: 'list_alt', nat: 'swap_horiz', armor: 'security', vpn: 'vpn_lock', policy: 'person_add', serviceaccounts: 'manage_accounts', keys: 'key', roles: 'badge', wif: 'fingerprint', orgpolicies: 'policy', secrets: 'password', versions: 'history', keyrings: 'key_visualizer', findings: 'bug_report', repositories: 'deployed_code', triggers: 'bolt', builds: 'history', queues: 'queue', workflows: 'linear_scale', sinks: 'call_split', metrics: 'insights', alerts: 'notifications_active', channels: 'campaign', uptime: 'timer', dashboards: 'dashboard', slos: 'speed', enabled: 'check_circle', apikeys: 'vpn_key', oauth: 'verified_user', consent: 'fact_check', quotas: 'data_usage', budgets: 'savings', commitments: 'handshake' };
const typeIcon = (tp) => TYPE_ICONS[tp.id] || 'chevron_right';

// ---------------------------------------------------------------- Búsqueda
function bindSearch() {
  const inp = $('#search'), box = $('#search-results');
  let timer = null, sel = -1;
  const run = async () => {
    const q = inp.value.trim().toLowerCase();
    if (!q) { box.classList.add('hidden'); return; }
    const prods = [];
    for (const s of SERVICES) {
      if ((s.label.en + ' ' + s.label.es + ' ' + s.desc.en + ' ' + s.desc.es).toLowerCase().includes(q)) prods.push({ href: `#/s/${s.id}`, icon: s.icon, title: L(s.label), sub: L(s.desc) });
      for (const tp of s.types) if ((tp.label.en + ' ' + tp.label.es).toLowerCase().includes(q)) prods.push({ href: typeHref(tp), icon: typeIcon(tp), title: L(tp.label), sub: L(s.label) });
    }
    for (const a of API_LIST) if (a.title.toLowerCase().includes(q)) prods.push({ href: `#/apis/api/${a.api}`, icon: 'api', title: a.title, sub: 'API' });
    let res = [];
    try { res = state.project ? await API.get(`/search?project=${encodeURIComponent(state.project)}&q=${encodeURIComponent(q)}`) : []; } catch { res = []; }
    const items = [
      ...res.map((r) => { const tp = getType(r.type); return tp ? { href: resHref(tp, r), icon: typeIcon(tp), title: r.name, sub: `${L(tp.singular)} · ${L(getService(tp.service).label)}` } : null; }).filter(Boolean),
    ];
    box.innerHTML = (prods.length ? `<h4>${esc(t('products_results'))}</h4>` + prods.slice(0, 8).map((p) => `<a href="${p.href}">${ms(p.icon)}<div><div>${esc(p.title)}</div><div class="sub">${esc(p.sub)}</div></div></a>`).join('') : '')
      + (items.length ? `<h4>${esc(t('resources_results'))}</h4>` + items.map((p) => `<a href="${p.href}">${ms(p.icon)}<div><div>${esc(p.title)}</div><div class="sub">${esc(p.sub)}</div></div></a>`).join('') : '')
      + (!prods.length && !items.length ? `<div class="muted" style="padding:12px 16px">${esc(t('no_results'))}</div>` : '');
    box.classList.remove('hidden');
    sel = -1;
  };
  inp.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(run, 150); });
  inp.addEventListener('focus', () => { if (inp.value) run(); });
  inp.addEventListener('keydown', (e) => {
    const links = $$('a', box);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, Math.min(links.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1))); links.forEach((l, i) => l.classList.toggle('kb', i === sel)); }
    if (e.key === 'Enter') { const l = links[sel >= 0 ? sel : 0]; if (l) { location.hash = l.getAttribute('href'); box.classList.add('hidden'); inp.blur(); } }
    if (e.key === 'Escape') { box.classList.add('hidden'); inp.blur(); }
  });
  box.addEventListener('click', (e) => { if (e.target.closest('a')) { box.classList.add('hidden'); inp.value = ''; } });
  document.addEventListener('mousedown', (e) => { if (!e.target.closest('.search-wrap')) box.classList.add('hidden'); });
}

// ---------------------------------------------------------------- Ruteo
function parseRoute() {
  const h = decodeURI(location.hash.slice(1) || '/');
  const [path, qs] = h.split('?');
  return { parts: path.split('/').filter(Boolean), query: new URLSearchParams(qs || '') };
}
async function loadSummary() {
  if (!state.project) { state.summary = { counts: {}, cost: {}, enabledApis: [] }; return; }
  state.summary = await API.get(P() + '/summary');
}
async function render() {
  clearTimeout(state.timer);
  closeMenus();
  const seq = ++state.seq;
  state.route = parseRoute();
  toggleDrawer(false);
  renderDrawer();
  const main = $('#main');
  try {
    await loadSummary();
    if (seq !== state.seq) return;
    const html = await route(state.route.parts, state.route.query, seq);
    if (seq !== state.seq || html === undefined) return;
    const scroll = main.scrollTop;
    main.innerHTML = html;
    if (state.keepScroll) main.scrollTop = scroll;
    state.keepScroll = false;
    afterRender();
  } catch (e) {
    if (seq !== state.seq) return;
    setSidenav(null);
    main.innerHTML = `<div class="page"><div class="page-head"><h1>${esc(t('error'))}</h1></div><div class="alert error">${ms('error')}<div>${esc(e.message)}</div></div><a class="btn" href="#/">${ms('home')} ${esc(t('cloud_overview'))}</a></div>`;
  }
}
function rerender() { state.keepScroll = true; render(); }

async function route(parts, query, seq) {
  const [a, b, c, d, e] = parts;
  if (!state.project && !['projects', 'settings'].includes(a)) {
    setSidenav(null);
    return viewNoProject();
  }
  switch (a) {
    case undefined: setSidenav(null); return viewHome();
    case 'products': setSidenav(null); return viewProducts();
    case 'projects': setSidenav(null); return b === 'create' ? viewProjectForm() : b ? viewProjectForm(b) : viewProjects();
    case 'activity': setSidenav(null); return viewActivity(query);
    case 'settings': setSidenav(null); return viewSettings();
    case 'logs': setSidenav(getService('logging'), '#/logs'); return viewLogs(query);
    case 'billing': setSidenav(getService('billing'), '#/billing'); return viewBilling();
    case 'apis':
      setSidenav(getService('apis'), '#/apis/library');
      return b === 'api' ? viewApiDetail(c) : viewLibrary(query);
    case 's': {
      const svc = getService(b);
      if (!svc) break;
      const tp = svc.types.find((x) => x.id === c);
      if (!tp) { location.replace(`#/s/${svc.id}/${svc.types[0].id}`); return undefined; }
      setSidenav(svc, tp.key);
      if (svc.api && !state.summary.enabledApis.includes(svc.api)) return viewApiGate(svc);
      if (!d) return viewList(svc, tp, query, seq);
      if (d === 'create') return viewForm(svc, tp, null, query);
      if (e === 'edit') return viewForm(svc, tp, d, query);
      return viewDetail(svc, tp, d, query, seq);
    }
  }
  setSidenav(null);
  return `<div class="page"><div class="empty-state" style="margin-top:48px">${ms('travel_explore')}<h2>${esc(t('page_not_found'))}</h2><a class="btn primary" href="#/">${esc(t('cloud_overview'))}</a></div></div>`;
}
function schedulePoll(rows) {
  if (rows.some((r) => r.transitioning)) state.timer = setTimeout(() => { if (!document.querySelector('.dialog-scrim')) rerender(); }, 1500);
}

// ---------------------------------------------------------------- Vistas: inicio
function viewNoProject() {
  return `<div class="page"><div class="empty-state" style="margin-top:48px">${ms('account_tree')}<h2>${esc(t('select_project'))}</h2>
    <p>${esc(t('no_resources'))}</p><a class="btn primary" href="#/projects/create">${esc(t('new_project'))}</a></div></div>`;
}
async function viewHome() {
  const p = curProject();
  const [activity] = await Promise.all([API.get(P() + '/activity?limit=6')]);
  const s = state.summary;
  const counts = Object.entries(s.counts).filter(([k]) => !['apis.enabled', 'iam.policy'].includes(k)).sort((x, y) => y[1] - x[1]);
  const totalCost = Object.values(s.cost).reduce((x, y) => x + y, 0);
  const pinned = (state.settings.pinned || []).map(getService).filter(Boolean);
  const quick = [['computer', t('create_vm'), '#/s/compute/instances/create'], ['query_stats', t('run_bq'), '#/s/bigquery/queries/create'], ['view_in_ar', t('create_gke'), '#/s/gke/clusters/create'], ['inventory_2', t('create_bucket'), '#/s/storage/buckets/create'], ['rocket_launch', t('deploy_run'), '#/s/run/services/create'], ['database', t('create_sql'), '#/s/sql/instances/create']];
  return `<div class="page narrow">
    <div class="welcome">
      <h1>${esc(t('welcome'))}</h1>
      <div class="muted">${esc(t('working_in'))} <b style="color:var(--text)">${esc(p.name)}</b></div>
      <div class="meta"><span>${esc(t('project_number'))}:<b>${esc(p.number)}</b></span><span>${esc(t('project_id'))}:<b>${esc(p.id)}</b></span><a href="#/projects/${encodeURIComponent(p.id)}">${esc(t('dashboard'))} · ${esc(t('settings'))}</a></div>
      <div class="quick-btns">${quick.map(([i, l, h]) => `<a href="${h}">${ms(i)}${esc(l)}</a>`).join('')}</div>
    </div>
    <div class="section-title"><span>${esc(t('quick_access'))}</span><a class="btn" href="#/products">${esc(t('view_all_products'))}</a></div>
    <div class="tiles">${(pinned.length ? pinned : SERVICES.slice(0, 6)).map((sv) => `<a class="tile" href="#/s/${sv.id}">${ms(sv.icon)}<div><div class="t">${esc(L(sv.label))}</div><div class="d">${esc(L(sv.desc)).slice(0, 60)}</div></div></a>`).join('')}</div>
    <div class="grid-cards">
      <div class="dcard"><div class="dh">${ms('info')}${esc(t('summary'))}</div><div class="db">
        <div class="row"><span class="muted">${esc(t('project_name'))}</span><span>${esc(p.name)}</span></div>
        <div class="row"><span class="muted">${esc(t('project_id'))}</span><span class="mono">${esc(p.id)}</span></div>
        <div class="row"><span class="muted">${esc(t('project_number'))}</span><span class="mono">${esc(p.number)}</span></div>
        <div class="row"><span class="muted">${esc(t('organization'))}</span><span>${esc(p.organization)}</span></div>
        <div class="row"><span class="muted">${esc(t('billing_account'))}</span><span class="mono">${esc(p.billing_account)}</span></div>
      </div><div class="df"><a class="btn" href="#/projects/${encodeURIComponent(p.id)}">${ms('arrow_forward')}${esc(t('settings'))}</a></div></div>
      <div class="dcard"><div class="dh">${ms('inventory')}${esc(t('resources'))}</div><div class="db">
        ${counts.slice(0, 7).map(([k, n]) => { const tp = getType(k); return tp ? `<div class="row"><a href="${typeHref(tp)}">${ms(typeIcon(tp), 'sm')} ${esc(L(getService(tp.service).label))} · ${esc(L(tp.label))}</a><b>${n}</b></div>` : ''; }).join('') || `<p class="muted">${esc(t('no_resources'))}</p>`}
      </div><div class="df"><a class="btn" href="#/products">${ms('arrow_forward')}${esc(t('view_all_products'))}</a></div></div>
      <div class="dcard"><div class="dh">${ms('payments')}${esc(t('billing'))}</div><div class="db">
        <div class="muted">${esc(t('estimated_charges'))}</div><div class="big-num">${money(totalCost)}</div>
        <div class="small muted">${esc(t('simulated'))}</div>
      </div><div class="df"><a class="btn" href="#/billing">${ms('arrow_forward')}${esc(t('go_billing'))}</a></div></div>
      <div class="dcard"><div class="dh">${ms('api')}${esc(t('apis'))}</div><div class="db">
        <div class="big-num">${s.enabledApis.length}</div><div class="muted">${esc(t('enabled_apis_n'))}</div>
        ${miniChart(hashStr(state.project), 'var(--blue)')}
      </div><div class="df"><a class="btn" href="#/s/apis/enabled">${ms('arrow_forward')}${esc(t('go_apis'))}</a></div></div>
      <div class="dcard"><div class="dh">${ms('history')}${esc(t('activity'))}</div><div class="db">
        ${activity.map((a) => `<div class="row"><span>${activityText(a)}</span><span class="small muted">${esc(fmtDate(a.ts))}</span></div>`).join('') || `<p class="muted">${esc(t('no_activity'))}</p>`}
      </div><div class="df"><a class="btn" href="#/activity">${ms('arrow_forward')}${esc(t('go_activity'))}</a></div></div>
      <div class="dcard"><div class="dh">${ms('school')}${esc(t('training_tip'))}</div><div class="db">
        <p>${esc(t('tip_text'))}</p><p class="muted">${esc(t('try_shell'))}</p>
        <pre class="json">gcloud compute instances list
gcloud storage buckets create gs://${esc(state.project)}-data
gcloud run deploy hello --image=nginx --region=us-central1
gcloud services enable sqladmin.googleapis.com</pre>
      </div><div class="df"><button class="btn" data-act="shell">${ms('terminal')}${esc(t('activate_shell'))}</button></div></div>
    </div></div>`;
}
function miniChart(seed, color, n = 40, h = 60) {
  let v = 50, pts = [];
  for (let i = 0; i < n; i++) { seed = (seed * 1103515245 + 12345) >>> 0; v = Math.max(5, Math.min(95, v + ((seed % 21) - 10))); pts.push(`${(i / (n - 1)) * 300},${h - (v / 100) * h}`); }
  return `<svg viewBox="0 0 300 ${h}" preserveAspectRatio="none" style="width:100%;height:${h}px;margin-top:8px"><polyline fill="none" stroke="${color}" stroke-width="2" points="${pts.join(' ')}"/></svg>`;
}
function activityText(a) {
  const tp = getType(a.type);
  const what = tp ? L(tp.singular) : a.type === 'project' ? (getLang() === 'es' ? 'proyecto' : 'project') : a.type;
  const verbs = { create: ['Created', 'Se creó'], update: ['Updated', 'Se actualizó'], delete: ['Deleted', 'Se borró'] };
  const v = verbs[a.verb] ? verbs[a.verb][getLang() === 'es' ? 1 : 0] : (tp?.actions.find((x) => x.id === a.verb) ? L(tp.actions.find((x) => x.id === a.verb).label) : a.verb);
  return `${esc(v)} ${esc(what)} <b>${esc(a.name)}</b>`;
}

function viewProducts() {
  const pinned = state.settings.pinned || [];
  return `<div class="page narrow"><div class="page-head"><h1>${esc(t('all_products'))}</h1></div>
    ${CATEGORIES.map((c) => `<div class="prod-cat"><div class="section-title">${esc(L(c.label))}</div><div class="tiles">
      ${SERVICES.filter((s) => s.cat === c.id).map((s) => `<a class="tile" href="#/s/${s.id}">${ms(s.icon)}<div style="flex:1"><div class="t">${esc(L(s.label))}</div><div class="d">${esc(L(s.desc))}</div></div><span class="ms sm ${pinned.includes(s.id) ? 'fill' : ''}" style="color:${pinned.includes(s.id) ? 'var(--blue)' : 'var(--text-3)'};font-size:18px" data-act="pin" data-arg="${s.id}" title="${esc(t('pin'))}">keep</span></a>`).join('')}
    </div></div>`).join('')}</div>`;
}

// ---------------------------------------------------------------- Habilitar API
function viewApiGate(svc) {
  const a = API_LIST.find((x) => x.api === svc.api);
  return `<div class="page narrow"><div class="page-head"><h1>${esc(L(svc.label))}</h1></div>
    <div class="hero">${ms(svc.icon)}<div><h2>${esc(a ? a.title : svc.api)}</h2><p class="muted">${esc(L(svc.desc))}</p>
    <p class="small muted">${esc(t('api_needed'))} <span class="mono">${esc(svc.api)}</span></p>
    <button class="btn primary" data-act="enable-api" data-arg="${esc(svc.api)}">${esc(t('enable'))}</button></div></div></div>`;
}
async function enableApi(api, btn) {
  if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${esc(t('enabling'))}`; }
  try {
    await API.post(P() + '/resources', { type: 'apis.enabled', name: api, data: {} });
    await new Promise((r) => setTimeout(r, 1200));
    toast(`${t('api_enabled')}: ${api}`);
  } catch (e) { toast(e.message, { err: true }); }
  rerender();
}
async function disableApi(api) {
  const rows = await API.get(P() + '/resources?type=apis.enabled');
  const r = rows.find((x) => x.name === api);
  if (!r) return;
  if (!(await confirmDialog({ title: `${t('disable')} ${api}?`, msg: esc(api), okText: t('disable') }))) return;
  try { await API.del(`${P()}/resources/${r.id}`); toast(`${t('disable')}: ${api}`); } catch (e) { toast(e.message, { err: true }); }
  rerender();
}

// ---------------------------------------------------------------- Vista: lista de recursos
function columnsFor(tp) {
  const cols = [];
  for (const f of tp.fields) if (f.col) cols.push({ ...f, kind: 'field' });
  for (const o of tp.outputs) if (o.col) cols.push({ ...o, kind: 'out' });
  return cols;
}
async function viewList(svc, tp, query, seq) {
  const rows = await API.get(`${P()}/resources?type=${tp.key}`);
  if (seq !== state.seq) return undefined;
  const ui = state.listUi[tp.key] || (state.listUi[tp.key] = { filter: query.get('filter') || '', sort: 'name', dir: 1, selected: new Set() });
  if (query.get('filter') !== null) ui.filter = query.get('filter');
  ui.selected = new Set([...ui.selected].filter((id) => rows.some((r) => r.id === id)));
  const cols = columnsFor(tp);
  const q = ui.filter.toLowerCase();
  let view = rows.filter((r) => !q || (r.name + ' ' + (r.status || '') + ' ' + JSON.stringify(r.data)).toLowerCase().includes(q));
  const sv = (r) => ui.sort === 'name' ? r.name : ui.sort === 'status' ? r.status || '' : ui.sort === 'created' ? r.created_at : JSON.stringify(r.data[ui.sort] ?? '');
  view.sort((x, y) => (sv(x) > sv(y) ? 1 : sv(x) < sv(y) ? -1 : 0) * ui.dir);
  schedulePoll(rows);
  const sel = rows.filter((r) => ui.selected.has(r.id));
  const sortIcon = (k) => (ui.sort === k ? ms(ui.dir > 0 ? 'arrow_upward' : 'arrow_downward', 'xs') : '');
  const canCreate = !tp.noCreateForm;
  const createHref = tp.key === 'apis.enabled' ? '#/apis/library' : `${typeHref(tp)}/create`;
  const actionBtns = tp.actions.map((a) => `<button class="btn" data-act="bulk-action" data-arg="${a.id}" ${sel.length && sel.every((r) => !a.from || a.from.includes(r.status)) ? '' : 'disabled'}>${ms(a.icon || 'bolt')}${esc(L(a.label))}</button>`).join('');
  const createLabel = tp.key === 'iam.policy' ? t('grant_access') : tp.key === 'apis.enabled' ? `${t('enable')} APIs` : t('create_x', L(tp.singular));
  const empty = !rows.length;
  const head = `<div class="page-head"><h1>${esc(L(tp.label))}</h1>
      ${canCreate || tp.key === 'apis.enabled' ? `<a class="btn" href="${createHref}">${ms('add')}${esc(createLabel)}</a>` : ''}
      <button class="btn" data-act="refresh">${ms('refresh')}${esc(t('refresh'))}</button>
      ${actionBtns ? `<span class="vsep"></span>${actionBtns}` : ''}
      <button class="btn" data-act="bulk-delete" ${sel.length ? '' : 'disabled'}>${ms('delete')}${esc(tp.deleteVerb === 'disable' ? t('disable') : t('delete'))}</button>
      ${sel.length ? `<span class="muted small">${esc(t('rows_selected', sel.length))}</span>` : ''}
    </div>`;
  if (empty && !ui.filter) {
    return `<div class="page">${head}<div class="empty-state">${ms(typeIcon(tp))}<h2>${esc(L(tp.label))}</h2><p>${esc(L(svc.desc))}. ${esc(t('no_resources'))}</p>
      ${canCreate ? `<a class="btn primary" href="${createHref}">${esc(createLabel)}</a>` : ''}</div></div>`;
  }
  return `<div class="page">${head}
    <div class="filter-bar">${ms('filter_list')}<input id="list-filter" type="text" value="${esc(ui.filter)}" placeholder="${esc(t('filter_ph'))}" data-key="${tp.key}">${ui.filter ? `<button class="icon-btn" data-act="clear-filter" data-arg="${tp.key}">${ms('close', 'sm')}</button>` : ''}</div>
    <div class="table-wrap"><table class="data" data-type="${tp.key}"><thead><tr>
      <th class="cb nosort"><input type="checkbox" class="chk" data-act="sel-all" ${view.length && view.every((r) => ui.selected.has(r.id)) ? 'checked' : ''} title="${esc(t('select_all'))}"></th>
      ${tp.status ? `<th data-sort="status">${esc(t('status'))} ${sortIcon('status')}</th>` : ''}
      <th data-sort="name">${esc(L(tp.nameLabel) || t('name'))} ${sortIcon('name')}</th>
      ${cols.map((c) => `<th data-sort="${c.id}">${esc(L(c.label))} ${sortIcon(c.id)}</th>`).join('')}
      <th data-sort="created">${esc(t('created'))} ${sortIcon('created')}</th>
      <th class="nosort"></th></tr></thead><tbody>
      ${view.map((r) => `<tr class="${ui.selected.has(r.id) ? 'sel' : ''}">
        <td class="cb"><input type="checkbox" class="chk" data-act="sel" data-arg="${r.id}" ${ui.selected.has(r.id) ? 'checked' : ''}></td>
        ${tp.status ? `<td>${statusHtml(r)}</td>` : ''}
        <td><a href="${resHref(tp, r)}">${esc(r.name)}</a></td>
        ${cols.map((c) => `<td>${fmtVal(c, r.data[c.id])}</td>`).join('')}
        <td class="muted">${esc(fmtDate(r.created_at))}</td>
        <td style="width:48px"><button class="icon-btn kebab" data-act="row-menu" data-arg="${r.id}">${ms('more_vert')}</button></td></tr>`).join('')}
      ${!view.length ? `<tr><td class="empty" colspan="${cols.length + 5}">${esc(t('no_rows'))}</td></tr>` : ''}
    </tbody></table></div></div>`;
}
async function deleteResources(tp, rows, { goList = false } = {}) {
  if (!rows.length) return;
  const isApi = tp.key === 'apis.enabled';
  const ok = await confirmDialog({
    title: t('confirm_delete_title', rows.length === 1 ? L(tp.singular) : L(tp.label)),
    msg: rows.length === 1 ? esc(t('confirm_delete_msg', L(tp.singular), rows[0].name)) : esc(t('confirm_delete_many', rows.length)),
    okText: isApi ? t('disable') : t('delete'),
  });
  if (!ok) return;
  for (const r of rows) {
    try { await API.del(`${P()}/resources/${r.id}`); toast(t('deleted_ok', r.name)); state.listUi[tp.key]?.selected.delete(r.id); } catch (e) { toast(e.message, { err: true }); }
  }
  shell?.refreshPrompt();
  if (goList) location.hash = typeHref(tp); else rerender();
}
async function runAction(tp, r, actionId) {
  const a = tp.actions.find((x) => x.id === actionId);
  try {
    const out = await API.post(`${P()}/resources/${r.id}/actions/${actionId}`);
    toast(t('action_ok', L(a.label), r.name), out.spawned ? { action: { text: t('view'), href: resHref(getType(out.spawned.type), out.spawned) } } : {});
  } catch (e) { toast(e.message, { err: true }); }
}

// ---------------------------------------------------------------- Vista: detalle
async function findResource(tp, idOrName) {
  if (String(idOrName).startsWith('@')) {
    const name = decodeURIComponent(idOrName.slice(1));
    const rows = await API.get(`${P()}/resources?type=${tp.key}`);
    const r = rows.find((x) => x.name === name);
    if (!r) throw new Error(`${L(tp.singular)} "${name}" ${getLang() === 'es' ? 'no existe' : 'not found'}`);
    return r;
  }
  return API.get(`${P()}/resources/${idOrName}`);
}
async function viewDetail(svc, tp, id, query, seq) {
  const r = await findResource(tp, id);
  if (String(id).startsWith('@')) { location.replace(`${resHref(tp, r)}`); return undefined; }
  if (seq !== state.seq) return undefined;
  schedulePoll([r]);
  const tab = query.get('tab') || 'details';
  const actions = tp.actions.map((a) => `<button class="btn" data-act="action" data-arg="${a.id}" data-id="${r.id}" ${!a.from || a.from.includes(r.status) ? '' : 'disabled'}>${ms(a.icon || 'bolt')}${esc(L(a.label))}</button>`).join('');
  const tabs = [['details', t('details')], ['monitoring', t('monitoring')], ['logs', t('logs')], ['json', t('json')]];
  let body = '';
  if (tab === 'details') {
    const visible = tp.fields.filter((f) => fieldVisible(f, r.data));
    const groups = {};
    for (const f of visible) (groups[f.sec || 'main'] = groups[f.sec || 'main'] || []).push(f);
    const children = [];
    for (const { type: ct, field } of refsTo(tp.key)) {
      const rows = await API.get(`${P()}/resources?type=${ct.key}`);
      const mine = rows.filter((c) => (Array.isArray(c.data[field.id]) ? c.data[field.id].includes(r.name) : c.data[field.id] === r.name));
      children.push({ ct, field, rows: mine });
    }
    body = `<table class="kv-table">
      <tr><td>${esc(L(tp.nameLabel) || t('name'))}</td><td><b>${esc(r.name)}</b></td></tr>
      ${r.status ? `<tr><td>${esc(t('status'))}</td><td>${statusHtml(r)}</td></tr>` : ''}
      ${Object.entries(groups).map(([g, fs]) => `${g !== 'main' ? `<tr><td colspan="2"><h3>${esc(t('sec_' + g))}</h3></td></tr>` : ''}${fs.map((f) => `<tr><td>${esc(L(f.label))}</td><td>${fmtVal(f, r.data[f.id], { full: true })}</td></tr>`).join('')}`).join('')}
      ${tp.outputs.length ? tp.outputs.map((o) => `<tr><td>${esc(L(o.label))}</td><td>${fmtVal(o, r.data[o.id], { full: true })}</td></tr>`).join('') : ''}
      ${tp.actions.filter((a) => a.inc).map((a) => `<tr><td>${esc(a.inc)}</td><td>${esc(r.data[a.inc] ?? 0)}</td></tr>`).join('')}
      <tr><td colspan="2"><h3>${esc(t('details'))}</h3></td></tr>
      <tr><td>${esc(t('created'))}</td><td>${esc(fmtDate(r.created_at))}</td></tr>
      <tr><td>${esc(t('created_by'))}</td><td>${esc(r.created_by || '')}</td></tr>
      <tr><td>${esc(t('updated'))}</td><td>${esc(fmtDate(r.updated_at))}</td></tr>
      <tr><td>Resource ID</td><td class="mono">${esc(String(1000000000000 + r.id * 7919))}</td></tr>
    </table>
    ${children.map(({ ct, field, rows }) => `<div class="section-title" style="margin-top:28px"><span>${esc(L(ct.label))} (${rows.length})</span>
      ${ct.noCreateForm ? '' : `<a class="btn" href="${typeHref(ct)}/create?${field.id}=${encodeURIComponent(r.name)}">${ms('add')}${esc(t('add'))}</a>`}</div>
      ${rows.length ? `<div class="table-wrap"><table class="data"><thead><tr>${ct.status ? `<th class="nosort">${esc(t('status'))}</th>` : ''}<th class="nosort">${esc(t('name'))}</th>${columnsFor(ct).filter((c) => c.id !== field.id).slice(0, 4).map((c) => `<th class="nosort">${esc(L(c.label))}</th>`).join('')}</tr></thead><tbody>
      ${rows.map((c) => `<tr>${ct.status ? `<td>${statusHtml(c)}</td>` : ''}<td><a href="${resHref(ct, c)}">${esc(c.name)}</a></td>${columnsFor(ct).filter((x) => x.id !== field.id).slice(0, 4).map((x) => `<td>${fmtVal(x, c.data[x.id])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>` : `<p class="muted">${esc(t('no_rows'))}</p>`}`).join('')}`;
  } else if (tab === 'monitoring') {
    const seed = hashStr(r.name);
    const off = STOP_ST.includes((r.status || '').toUpperCase());
    body = `<p class="muted small">${ms('info', 'sm')} ${esc(t('monitoring_note'))} · ${esc(t('last_hour'))}</p><div class="charts">
      ${[[t('cpu'), '#1a73e8', seed], [t('network_bytes'), '#e37400', seed + 7], [t('requests'), '#188038', seed + 13]].map(([title, c, sd]) => `<div class="card chart"><div class="ct">${esc(title)}</div>${off ? `<div class="muted" style="height:160px;display:flex;align-items:center;justify-content:center">${esc(t('no_rows'))}</div>` : miniChart(sd, c, 60, 160)}</div>`).join('')}</div>`;
  } else if (tab === 'logs') {
    const logs = await API.get(`${P()}/activity?type=${encodeURIComponent(tp.key)}&name=${encodeURIComponent(r.name)}`);
    body = logs.length ? logs.map((a) => logRow(a)).join('') : `<p class="muted">${esc(t('no_activity'))}</p>`;
  } else {
    body = `<p class="muted">GET https://${svc.api || 'cloudresourcemanager.googleapis.com'}/v1/projects/${esc(state.project)}/${esc(tp.id)}/${esc(r.name)}</p><pre class="json">${esc(JSON.stringify(restRepr(tp, r), null, 2))}</pre>
      <div class="section-title" style="margin-top:20px">${esc(t('gcloud_cmd'))}</div><pre class="json">${esc(buildCommand(tp, r.name, r.data, state.project))}</pre>`;
  }
  return `<div class="page"><div class="page-head">
      <a class="icon-btn back" href="${typeHref(tp)}" title="${esc(t('back'))}">${ms('arrow_back')}</a>
      <h1>${esc(r.name)}</h1>
      ${tp.fields.length ? `<a class="btn" href="${resHref(tp, r)}/edit">${ms('edit')}${esc(t('edit'))}</a>` : ''}
      ${actions}
      <button class="btn" data-act="delete-one" data-id="${r.id}">${ms('delete')}${esc(tp.deleteVerb === 'disable' ? t('disable') : t('delete'))}</button>
    </div>
    <div class="tabs">${tabs.map(([k, l]) => `<a class="${tab === k ? 'active' : ''}" href="${resHref(tp, r)}?tab=${k}">${esc(l)}</a>`).join('')}</div>
    ${body}</div>`;
}
function restRepr(tp, r) {
  const data = {};
  for (const f of tp.fields) data[f.id.replace(/_([a-z])/g, (m, c) => c.toUpperCase())] = f.type === 'password' ? '********' : r.data[f.id];
  for (const o of tp.outputs) data[o.id.replace(/_([a-z])/g, (m, c) => c.toUpperCase())] = r.data[o.id];
  return { kind: `${tp.service}#${tp.id.replace(/s$/, '')}`, id: String(1000000000000 + r.id * 7919), name: r.name, ...(r.status ? { status: r.status } : {}), ...data, creationTimestamp: r.created_at, selfLink: `https://www.googleapis.com/${tp.service}/v1/projects/${state.project}/${tp.id}/${r.name}` };
}

// ---------------------------------------------------------------- Vista: formulario crear / editar
async function viewForm(svc, tp, id, query) {
  if (tp.noCreateForm) { location.replace('#/apis/library'); return undefined; }
  const existing = id ? await findResource(tp, id) : null;
  const refTypes = [...new Set(tp.fields.filter((f) => f.type === 'ref').map((f) => f.ref))];
  const refOpts = {};
  await Promise.all(refTypes.map(async (k) => { refOpts[k] = (await API.get(`${P()}/resources?type=${k}`)).map((r) => r.name); }));
  const values = {};
  for (const f of tp.fields) {
    if (existing) values[f.id] = existing.data[f.id];
    else if (query.get(f.id) !== null) values[f.id] = f.type === 'bool' ? query.get(f.id) === 'true' : query.get(f.id);
    else if (f.type === 'ref' && f.allowNone) values[f.id] = '';
    else if (f.type === 'ref' && f.def === undefined) values[f.id] = refOpts[f.ref][0] || '';
    else values[f.id] = f.def;
  }
  const groups = { main: [] };
  for (const f of tp.fields) (groups[f.sec || 'main'] = groups[f.sec || 'main'] || []).push(f);
  const nameReq = !tp.autoName;
  const nameField = `<div class="field" data-fid="__name"><label class="fl">${esc(L(tp.nameLabel) || t('name'))} ${nameReq ? '<span class="req">*</span>' : `(${esc(t('optional'))})`}</label>
    <input type="text" name="__name" value="${esc(existing ? existing.name : query.get('name') || suggestName(tp))}" ${existing ? 'disabled' : ''} autocomplete="off">
    ${tp.nameHelp ? `<div class="help">${esc(L(tp.nameHelp))}</div>` : !tp.namePattern ? `<div class="help">${esc(getLang() === 'es' ? 'Minúsculas, números y guiones; debe comenzar con una letra.' : 'Lowercase letters, numbers and hyphens; must start with a letter.')}</div>` : ''}</div>`;
  const title = existing ? t('edit_x', L(tp.singular)) : tp.key === 'iam.policy' ? t('grant_access') : t('create_x', L(tp.singular));
  const html = `<div class="page"><div class="page-head">
      <a class="icon-btn back" href="${existing ? resHref(tp, existing) : typeHref(tp)}" title="${esc(t('back'))}">${ms('arrow_back')}</a>
      <h1>${esc(title)}</h1></div>
    <div class="form-layout"><form class="form-col" id="res-form" data-type="${tp.key}" data-id="${existing ? existing.id : ''}" autocomplete="off" novalidate>
      <div id="form-error"></div>
      ${nameField}
      ${groups.main.map((f) => fieldHtml(f, values[f.id], existing, refOpts)).join('')}
      ${Object.entries(groups).filter(([g]) => g !== 'main').map(([g, fs]) => `<details class="fsec" ${['machine', 'disk', 'net', 'access', 'container', 'connections'].includes(g) ? 'open' : ''}><summary>${esc(t('sec_' + g))}<span class="ms chev" style="margin-left:auto">expand_more</span></summary><div class="fbody">${fs.map((f) => fieldHtml(f, values[f.id], existing, refOpts)).join('')}</div></details>`).join('')}
      <div class="form-actions">
        <button type="submit" class="btn primary">${esc(existing ? t('save') : t('create'))}</button>
        <a class="btn" href="${existing ? resHref(tp, existing) : typeHref(tp)}">${esc(t('cancel'))}</a>
        <span style="flex:1"></span>
        <button type="button" class="btn" data-act="equivalent">${ms('code')}${esc(t('equivalent'))}</button>
      </div>
    </form>
    <div class="side-col">
      ${tp.estimate ? `<div class="card estimate"><h3>${esc(t('monthly_estimate'))}</h3><div class="price" id="est-price">$0</div><div class="muted small" id="est-hour"></div><p class="small muted">${esc(t('pay_for_use'))}</p></div>` : ''}
      <div class="card" style="margin-top:16px"><h3>${ms('school')}${esc(t('training_tip'))}</h3><p class="small muted">${esc(t('tip_text'))}</p></div>
    </div></div></div>`;
  return html;
}
function suggestName(tp) {
  if (tp.autoName) return '';
  const base = { 'iam.policy': '', 'firestore.databases': '(default)', 'storage.buckets': `${state.project}-bucket-${Math.floor(Math.random() * 9000 + 1000)}`, 'appengine.services': 'default', 'dnsrecords': '' }[tp.key];
  if (base !== undefined) return base;
  if (tp.key === 'netservices.dnsrecords') return 'www.example.com.';
  if (tp.key === 'storage.objects') return 'folder/file.txt';
  const single = (tp.singular.en || 'resource').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const s = `${single}-${Math.floor(Math.random() * 90 + 10)}`.replace(/^[^a-z]+/, 'r-');
  if (!tp.namePattern) return s;
  const re = new RegExp(tp.namePattern);
  return [s, s.replace(/-/g, '_'), s.replace(/-/g, '.')].find((x) => re.test(x)) || '';
}
function fieldHtml(f, v, existing, refOpts) {
  const dis = existing && f.imm ? 'disabled' : '';
  const label = `<label class="fl">${esc(L(f.label))}${f.req ? ' <span class="req">*</span>' : ''}</label>`;
  let input = '';
  const opts = f.dynamicOptions === 'apis' ? API_LIST.map((a) => a.api) : f.options || [];
  switch (f.type) {
    case 'number': input = `<input type="number" name="${f.id}" value="${esc(v ?? '')}" ${f.min !== undefined ? `min="${f.min}"` : ''} ${f.max !== undefined ? `max="${f.max}"` : ''} step="any" ${dis}>`; break;
    case 'password': input = `<input type="password" name="${f.id}" value="${esc(v ?? '')}" ${dis} autocomplete="new-password">`; break;
    case 'select': input = `<select name="${f.id}" ${dis}>${opts.map((o) => `<option ${o === v ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select>`; break;
    case 'ref': {
      const list = refOpts[f.ref] || [];
      const tp = getType(f.ref);
      input = `<select name="${f.id}" ${dis}>${f.allowNone || !list.length ? `<option value="">${esc(list.length ? t('none') : `— ${getLang() === 'es' ? 'No hay' : 'No'} ${L(tp.label)} —`)}</option>` : ''}${list.map((o) => `<option ${o === v ? 'selected' : ''}>${esc(o)}</option>`).join('')}</select>
        ${!list.length && !existing ? `<div class="help"><a href="${typeHref(tp)}/create">${esc(t('create_x', L(tp.singular)))}</a></div>` : ''}`;
      break;
    }
    case 'bool': return `<div class="field" data-fid="${f.id}"><label class="switch-row"><input type="checkbox" name="${f.id}" ${v ? 'checked' : ''} ${dis}><span>${esc(L(f.label))}</span></label>${f.help ? `<div class="help">${esc(L(f.help))}</div>` : ''}</div>`;
    case 'multi': input = `<div class="multi-box">${opts.map((o) => `<label><input type="checkbox" name="${f.id}" value="${esc(o)}" ${(v || []).includes(o) ? 'checked' : ''} ${dis}>${esc(o)}</label>`).join('')}</div>`; break;
    case 'list': input = `<input type="text" name="${f.id}" value="${esc((v || []).join(', '))}" ${dis} placeholder="${esc(getLang() === 'es' ? 'Separados por comas' : 'Comma separated')}">`; break;
    case 'kv': input = `<input type="text" name="${f.id}" value="${esc(Object.entries(v || {}).map(([k, x]) => `${k}=${x}`).join(', '))}" ${dis} placeholder="env=dev, team=data">`; break;
    case 'textarea': input = `<textarea name="${f.id}" rows="3" ${dis}>${esc(v ?? '')}</textarea>`; break;
    case 'code': input = `<textarea class="code" name="${f.id}" spellcheck="false" ${dis}>${esc(v ?? '')}</textarea>`; break;
    default: input = `<input type="text" name="${f.id}" value="${esc(v ?? '')}" ${dis}>`;
  }
  return `<div class="field" data-fid="${f.id}">${label}${input}${f.help ? `<div class="help">${esc(L(f.help))}</div>` : ''}${dis ? `<div class="help">${ms('lock', 'xs')} ${esc(getLang() === 'es' ? 'No se puede cambiar después de la creación' : 'Cannot be changed after creation')}</div>` : ''}</div>`;
}
function collectForm(form, tp) {
  const data = {};
  for (const f of tp.fields) {
    if (f.type === 'multi') data[f.id] = $$(`input[name="${f.id}"]:checked`, form).map((i) => i.value);
    else if (f.type === 'bool') data[f.id] = !!$(`input[name="${f.id}"]`, form)?.checked;
    else { const el = form.elements[f.id]; data[f.id] = el ? el.value : undefined; if (f.type === 'number' && data[f.id] !== '' && data[f.id] !== undefined) data[f.id] = Number(data[f.id]); }
    if (f.type === 'list' && typeof data[f.id] === 'string') data[f.id] = data[f.id].split(',').map((x) => x.trim()).filter(Boolean);
    if (f.type === 'kv' && typeof data[f.id] === 'string') data[f.id] = Object.fromEntries(data[f.id].split(',').map((x) => x.trim()).filter(Boolean).map((p) => { const i = p.indexOf('='); return i < 0 ? [p, ''] : [p.slice(0, i).trim(), p.slice(i + 1).trim()]; }));
  }
  return { name: form.elements.__name?.value.trim() || '', data };
}
function updateFormState(form, tp) {
  const { data } = collectForm(form, tp);
  for (const f of tp.fields) { const w = $(`.field[data-fid="${f.id}"]`, form); if (w) w.classList.toggle('hidden', !fieldVisible(f, data)); }
  if (tp.estimate && $('#est-price')) {
    let m = 0; try { m = Number(tp.estimate(data)) || 0; } catch { m = 0; }
    $('#est-price').textContent = money(m);
    $('#est-hour').textContent = t('hourly', money(m / 730));
  }
}
async function submitForm(form) {
  const tp = getType(form.getAttribute('data-type'));
  const id = form.getAttribute('data-id');
  const { name, data } = collectForm(form, tp);
  for (const f of tp.fields) if (!fieldVisible(f, data)) delete data[f.id];
  const btn = $('button[type=submit]', form);
  btn.disabled = true;
  $('#form-error').innerHTML = '';
  try {
    if (id) {
      for (const f of tp.fields) if (f.imm) delete data[f.id];
      const r = await API.put(`${P()}/resources/${id}`, { data });
      toast(t('updated_ok', r.name));
      location.hash = resHref(tp, r);
    } else {
      const r = await API.post(`${P()}/resources`, { type: tp.key, name, data });
      toast(t('created_ok', r.name), { action: { text: t('view'), href: resHref(tp, r) } });
      location.hash = typeHref(tp);
    }
    shell?.refreshPrompt();
  } catch (e) {
    btn.disabled = false;
    $('#form-error').innerHTML = `<div class="alert error">${ms('error')}<div>${esc(e.message)}</div></div>`;
    if (e.key === 'apiDisabled') $('#form-error .alert').insertAdjacentHTML('beforeend', `<button type="button" class="btn" data-act="enable-api" data-arg="${esc(getService(tp.service).api)}">${esc(t('enable'))}</button>`);
    $('#main').scrollTop = 0;
  }
}
async function showEquivalent(form) {
  const tp = getType(form.getAttribute('data-type'));
  const { name, data } = collectForm(form, tp);
  for (const f of tp.fields) if (!fieldVisible(f, data)) delete data[f.id];
  const cmd = buildCommand(tp, name || '<NAME>', data, state.project);
  const rest = { ...Object.fromEntries(Object.entries(data).map(([k, v]) => [k.replace(/_([a-z])/g, (m, c) => c.toUpperCase()), v])), name };
  await openDialog({
    title: esc(t('equivalent')), wide: true,
    html: `<p>${esc(t('equivalent_desc'))}</p><pre class="json" id="eq-cmd">${esc(cmd)}</pre>
      <p style="margin-top:16px">REST: <span class="mono">POST https://${esc(getService(tp.service).api || 'cloudresourcemanager.googleapis.com')}/v1/projects/${esc(state.project)}/${esc(tp.id)}</span></p><pre class="json">${esc(JSON.stringify(rest, null, 2))}</pre>`,
    buttons: [{ text: t('copy'), value: 'copy' }, { text: t('activate_shell'), value: 'shell' }, { text: t('close'), cls: 'primary', value: null }],
  }).then((v) => {
    if (v === 'copy') { navigator.clipboard?.writeText(cmd); toast(t('copied')); }
    if (v === 'shell') { openShell(true); shell.typeCommand(cmd.split('\n')[0].startsWith('#') ? '' : cmd.replace(/\\\n\s*/g, '')); }
  });
}

// ---------------------------------------------------------------- Vista: biblioteca de APIs
function viewLibrary(query) {
  const q = (query.get('q') || '').toLowerCase();
  const enabled = state.summary.enabledApis;
  const list = API_LIST.filter((a) => !q || (a.title + a.api).toLowerCase().includes(q));
  return `<div class="page narrow"><div class="page-head"><h1>${esc(t('api_library'))}</h1></div>
    <div class="hero" style="padding:16px 0">${ms('local_library')}<div><h2>${esc(t('welcome_api_lib'))}</h2><p class="muted">${esc(t('api_lib_desc'))}</p>
    <div class="proj-search" style="max-width:520px">${ms('search')}<input id="api-search" value="${esc(query.get('q') || '')}" placeholder="${esc(t('search_apis'))}"></div></div></div>
    <div class="api-grid">${list.map((a) => `<a class="api-card" href="#/apis/api/${a.api}">${ms(a.icon)}<div><div class="t">${esc(a.title)}</div><div class="d">${esc(L(a.desc))}</div>${enabled.includes(a.api) ? `<div class="en">${ms('check_circle', 'xs fill')} ${esc(t('api_enabled'))}</div>` : ''}</div></a>`).join('')}</div></div>`;
}
function viewApiDetail(api) {
  const a = API_LIST.find((x) => x.api === api) || { api, title: api, icon: 'api', desc: { en: '', es: '' } };
  const on = state.summary.enabledApis.includes(api);
  return `<div class="page narrow"><div class="page-head"><a class="icon-btn back" href="#/apis/library">${ms('arrow_back')}</a><h1>${esc(t('api_library'))}</h1></div>
    <div class="hero">${ms(a.icon)}<div><h2>${esc(a.title)}</h2><p class="muted">${esc(L(a.desc))}</p><p class="mono small muted">${esc(api)}</p>
    ${on ? `<a class="btn primary" href="${a.service && getService(a.service)?.types ? `#/s/${a.service}` : '#/s/apis/enabled'}">${esc(t('manage'))}</a> <button class="btn" data-act="disable-api" data-arg="${esc(api)}">${esc(t('disable'))}</button> <span class="st ok">${ms('check_circle', 'fill')} ${esc(t('api_enabled'))}</span>`
      : `<button class="btn primary" data-act="enable-api" data-arg="${esc(api)}">${esc(t('enable'))}</button>`}</div></div>
    <div class="card"><h3>${esc(t('details'))}</h3><table class="kv-table"><tr><td>${esc(t('type'))}</td><td>SaaS & APIs</td></tr><tr><td>${esc(t('service'))}</td><td class="mono">${esc(api)}</td></tr><tr><td>${esc(t('status'))}</td><td>${on ? t('api_enabled') : '—'}</td></tr></table></div></div>`;
}

// ---------------------------------------------------------------- Vista: proyectos
function viewProjects() {
  return `<div class="page"><div class="page-head"><h1>${esc(t('manage_resources'))}</h1>
    <a class="btn" href="#/projects/create">${ms('create_new_folder')}${esc(t('new_project').toUpperCase())}</a></div>
    <div class="table-wrap"><table class="data"><thead><tr><th class="nosort">${esc(t('name'))}</th><th class="nosort">${esc(t('project_id'))}</th><th class="nosort">${esc(t('project_number'))}</th><th class="nosort">${esc(t('labels'))}</th><th class="nosort">${esc(t('created'))}</th><th class="nosort"></th></tr></thead><tbody>
    ${state.projects.map((p) => `<tr><td>${ms('account_tree', 'sm')} <a href="#" data-act="switch-project" data-arg="${esc(p.id)}">${esc(p.name)}</a> ${p.id === state.project ? `<span class="chip">${getLang() === 'es' ? 'actual' : 'current'}</span>` : ''}</td><td class="mono">${esc(p.id)}</td><td class="mono">${esc(p.number)}</td><td>${fmtVal({ type: 'kv' }, p.labels)}</td><td class="muted">${esc(fmtDate(p.created_at))}</td>
      <td><a class="btn" href="#/projects/${encodeURIComponent(p.id)}">${ms('settings')}${esc(t('settings'))}</a><button class="btn danger" data-act="delete-project" data-arg="${esc(p.id)}">${ms('delete')}${esc(t('delete_project'))}</button></td></tr>`).join('')}
    ${!state.projects.length ? `<tr><td class="empty" colspan="6">${esc(t('no_rows'))}</td></tr>` : ''}
    </tbody></table></div></div>`;
}
function viewProjectForm(pid) {
  const p = pid ? state.projects.find((x) => x.id === pid) : null;
  if (pid && !p) throw new Error(`Project ${pid} not found`);
  const sugg = `my-project-${Math.floor(Math.random() * 900000 + 100000)}`;
  return `<div class="page"><div class="page-head"><a class="icon-btn back" href="#/projects">${ms('arrow_back')}</a><h1>${esc(p ? `${t('settings')}: ${p.name}` : t('new_project'))}</h1></div>
    <form class="form-col" id="project-form" data-id="${p ? esc(p.id) : ''}" novalidate>
      <div id="form-error"></div>
      <div class="field"><label class="fl">${esc(t('project_name'))} <span class="req">*</span></label><input type="text" name="name" value="${esc(p ? p.name : 'My Project ' + sugg.slice(-5))}"></div>
      <div class="field"><label class="fl">${esc(t('project_id'))} <span class="req">*</span></label><input type="text" name="id" value="${esc(p ? p.id : sugg)}" ${p ? 'disabled' : ''}><div class="help">${esc(t('project_id_help'))}</div></div>
      ${p ? `<div class="field"><label class="fl">${esc(t('project_number'))}</label><input type="text" value="${esc(p.number)}" disabled></div>` : ''}
      <div class="field"><label class="fl">${esc(t('organization'))} / ${esc(t('location'))}</label><select name="organization" ${p ? 'disabled' : ''}><option>No organization</option><option>example.com</option></select></div>
      <div class="field"><label class="fl">${esc(t('labels'))}</label><input type="text" name="labels" value="${esc(p ? Object.entries(p.labels || {}).map(([k, v]) => `${k}=${v}`).join(', ') : '')}" placeholder="env=dev, team=data"></div>
      <div class="form-actions"><button class="btn primary" type="submit">${esc(p ? t('save') : t('create'))}</button><a class="btn" href="#/projects">${esc(t('cancel'))}</a></div>
    </form></div>`;
}
async function submitProject(form) {
  const id = form.getAttribute('data-id');
  const labels = Object.fromEntries(form.elements.labels.value.split(',').map((x) => x.trim()).filter(Boolean).map((p) => p.split('=').map((s) => s.trim())));
  try {
    if (id) { await API.put(`/projects/${encodeURIComponent(id)}`, { name: form.elements.name.value, labels }); toast(t('updated_ok', id)); }
    else {
      const p = await API.post('/projects', { id: form.elements.id.value.trim(), name: form.elements.name.value, organization: form.elements.organization.value, labels });
      toast(t('created_ok', p.id), { action: { text: getLang() === 'es' ? 'Seleccionar proyecto' : 'Select project', act: 'switch-project', arg: p.id } });
    }
    await loadMeta();
    location.hash = '#/projects';
  } catch (e) { $('#form-error').innerHTML = `<div class="alert error">${ms('error')}<div>${esc(e.message)}</div></div>`; }
}
async function switchProject(id) {
  state.project = id;
  const recent = [id, ...(state.settings.recent || []).filter((x) => x !== id)].slice(0, 8);
  state.settings.recent = recent;
  await API.put('/settings', { current_project: id, recent });
  renderTopbar();
  shell?.refreshPrompt();
  if (location.hash.startsWith('#/s/') && /\/\d+/.test(location.hash)) location.hash = location.hash.replace(/\/\d+.*$/, '');
  else rerender();
}
async function pickProject() {
  let tab = 'all', q = '';
  const rowsHtml = () => {
    const list = (tab === 'recent' ? (state.settings.recent || []).map((id) => state.projects.find((p) => p.id === id)).filter(Boolean) : state.projects)
      .filter((p) => !q || (p.name + p.id).toLowerCase().includes(q.toLowerCase()));
    return list.map((p) => `<tr data-pid="${esc(p.id)}"><td>${p.id === state.project ? ms('check', 'sm') : ''}</td><td>${ms('account_tree', 'sm')} ${esc(p.name)}</td><td class="mono">${esc(p.id)}</td></tr>`).join('') || `<tr><td class="empty" colspan="3">${esc(t('no_rows'))}</td></tr>`;
  };
  const v = await openDialog({
    title: esc(t('select_project')), wide: true, cls: 'proj-dialog',
    html: `<div style="display:flex;justify-content:flex-end"><a class="btn" href="#/projects/create" data-close="1">${ms('create_new_folder')}${esc(t('new_project'))}</a></div>
      <div class="proj-search">${ms('search')}<input id="proj-q" placeholder="${esc(t('search'))}"></div>
      <div class="ptabs"><a data-tab="recent">${esc(t('recent'))}</a><a data-tab="all" class="active">${esc(t('all'))}</a></div>
      <div class="table-wrap"><table class="data"><thead><tr><th class="nosort" style="width:32px"></th><th class="nosort">${esc(t('name'))}</th><th class="nosort">${esc(t('id'))}</th></tr></thead><tbody id="proj-rows">${rowsHtml()}</tbody></table></div>`,
    buttons: [{ text: t('cancel'), value: null }],
    onOpen: (el, close) => {
      const qi = $('#proj-q', el); qi.focus();
      qi.addEventListener('input', () => { q = qi.value; $('#proj-rows', el).innerHTML = rowsHtml(); });
      $$('.ptabs a', el).forEach((a) => a.addEventListener('click', () => { tab = a.dataset.tab; $$('.ptabs a', el).forEach((x) => x.classList.toggle('active', x === a)); $('#proj-rows', el).innerHTML = rowsHtml(); }));
      el.addEventListener('click', (e) => { const tr = e.target.closest('tr[data-pid]'); if (tr) close(tr.dataset.pid); if (e.target.closest('[data-close]')) close(null); });
    },
  });
  if (v) switchProject(v);
}

// ---------------------------------------------------------------- Vista: actividad y registros
async function viewActivity(query) {
  const type = query.get('type') || '';
  const rows = await API.get(`${P()}/activity?limit=300${type ? `&type=${encodeURIComponent(type)}` : ''}`);
  const types = [...new Set(Object.keys(state.summary.counts))].sort();
  return `<div class="page"><div class="page-head"><h1>${esc(t('activity'))}</h1><span class="muted">${esc(curProject().name)}</span>
    <span style="flex:1"></span><select id="activity-type" class="btn outline plain" style="color:var(--text)"><option value="">${esc(t('all'))}</option>${types.map((k) => `<option value="${k}" ${k === type ? 'selected' : ''}>${esc(getType(k) ? L(getType(k).label) : k)}</option>`).join('')}</select></div>
    <div class="table-wrap"><table class="data"><thead><tr><th class="nosort">${esc(t('timestamp'))}</th><th class="nosort">${esc(t('summary'))}</th><th class="nosort">${esc(t('type'))}</th><th class="nosort">${esc(t('account'))}</th></tr></thead><tbody>
    ${rows.map((a) => `<tr><td class="muted">${esc(fmtDate(a.ts))}</td><td>${activityText(a)}</td><td>${esc(getType(a.type) ? `${L(getService(getType(a.type).service).label)} · ${L(getType(a.type).label)}` : a.type)}</td><td>${esc(a.actor)}</td></tr>`).join('') || `<tr><td class="empty" colspan="4">${esc(t('no_activity'))}</td></tr>`}
    </tbody></table></div></div>`;
}
const VERB_METHOD = { create: 'insert', update: 'patch', delete: 'delete' };
function logEntry(a) {
  const tp = getType(a.type);
  const svc = tp ? getService(tp.service) : null;
  return {
    protoPayload: { '@type': 'type.googleapis.com/google.cloud.audit.AuditLog', status: {}, authenticationInfo: { principalEmail: a.actor }, serviceName: svc?.api || 'cloudresourcemanager.googleapis.com', methodName: `v1.${a.type}.${VERB_METHOD[a.verb] || a.verb}`, resourceName: `projects/${a.project_id}/${tp ? tp.id : 'projects'}/${a.name}`, request: a.details },
    insertId: `${a.id.toString(36)}${hashStr(a.ts).toString(36)}`, resource: { type: tp ? `${tp.service}_${tp.id.replace(/s$/, '')}` : 'project', labels: { project_id: a.project_id } },
    timestamp: a.ts, severity: a.severity, logName: `projects/${a.project_id}/logs/cloudaudit.googleapis.com%2Factivity`, receiveTimestamp: a.ts,
  };
}
function logRow(a) {
  const e = logEntry(a);
  return `<div class="log-row" data-act="toggle-log">${ms('chevron_right', 'sm')}<span class="ms sm sev-${a.severity}">${a.severity === 'ERROR' ? 'error' : 'star_rate'}</span><span>${esc(new Date(a.ts).toLocaleString(locale()))}</span><span>${esc(e.protoPayload.serviceName)} ${esc(e.protoPayload.methodName)} ${esc(e.protoPayload.resourceName)}</span></div><div class="log-detail hidden"><pre class="json">${esc(JSON.stringify(e, null, 2))}</pre></div>`;
}
async function viewLogs(query) {
  const q = query.get('q') || '';
  const rows = await API.get(`${P()}/activity?limit=1000`);
  const terms = q.split(/\n|\s+AND\s+/).map((x) => x.trim()).filter(Boolean);
  const match = (a) => terms.every((term) => {
    const m = term.match(/^([\w.]+)\s*(=|:|>=)\s*"?([^"]*)"?$/);
    const e = logEntry(a);
    if (m) {
      const [, k, op, val] = m;
      if (k === 'severity' && op === '>=') { const ord = ['DEFAULT', 'DEBUG', 'INFO', 'NOTICE', 'WARNING', 'ERROR', 'CRITICAL']; return ord.indexOf(a.severity) >= ord.indexOf(val.toUpperCase()); }
      const got = k.split('.').reduce((o, p) => (o ? o[p] : undefined), e);
      return got !== undefined && (op === ':' ? String(got).includes(val) : String(got) === val);
    }
    return JSON.stringify(e).toLowerCase().includes(term.toLowerCase().replace(/"/g, ''));
  });
  const view = rows.filter(match);
  const buckets = new Array(48).fill(0);
  const nowTs = Date.now();
  for (const a of view) { const i = 47 - Math.floor((nowTs - new Date(a.ts)) / (30 * 60000)); if (i >= 0 && i < 48) buckets[i]++; }
  const max = Math.max(1, ...buckets);
  return `<div class="page"><div class="page-head"><h1>${esc(t('logs_explorer'))}</h1><span class="muted">${esc(state.project)}</span></div>
    <div class="log-query"><textarea id="log-q" spellcheck="false" placeholder='resource.type="compute_instance"\nseverity>=NOTICE\nprotoPayload.methodName:"insert"'>${esc(q)}</textarea>
    <button class="btn primary" data-act="run-logs" style="height:auto">${ms('play_arrow')}${esc(t('run_query'))}</button></div>
    <div class="small muted" style="margin-bottom:4px">${esc(t('histogram'))} (24h)</div>
    <div class="histo">${buckets.map((b) => `<div style="height:${(b / max) * 100}%" title="${b}"></div>`).join('')}</div>
    <div class="section-title" style="font-size:14px"><span>${esc(t('query_results'))}: ${view.length}</span></div>
    <div style="border:1px solid var(--border)">${view.slice(0, 300).map(logRow).join('') || `<p class="muted" style="padding:12px">${esc(t('no_results'))}</p>`}</div></div>`;
}

// ---------------------------------------------------------------- Vista: facturación
async function viewBilling() {
  const cost = state.summary.cost;
  const total = Object.values(cost).reduce((x, y) => x + y, 0);
  const budgets = await API.get(`${P()}/resources?type=billing.budgets`);
  const p = curProject();
  return `<div class="page narrow"><div class="page-head"><h1>${esc(t('billing_overview'))}</h1><span class="muted mono">${esc(p.billing_account)}</span></div>
    <div class="grid-cards" style="margin-bottom:24px">
      <div class="dcard"><div class="dh">${ms('payments')}${esc(t('current_month'))}</div><div class="db"><div class="big-num">${money(total)}</div><div class="small muted">${esc(t('simulated'))} ${esc(t('stopped_cost'))}</div></div></div>
      <div class="dcard"><div class="dh">${ms('savings')}${esc(t('budgets'))}</div><div class="db">
        ${budgets.map((b) => { const pct = b.data.amount ? Math.min(100, (total / b.data.amount) * 100) : 0; return `<div class="row" style="display:block"><div style="display:flex;justify-content:space-between"><a href="${resHref(getType('billing.budgets'), b)}">${esc(b.name)}</a><span>${money(total, 'USD')} / ${esc(b.data.amount)} ${esc(b.data.currency)}</span></div><div class="bar" style="margin-top:6px"><div style="width:${pct}%;background:${pct >= 90 ? 'var(--red)' : pct >= 50 ? 'var(--orange)' : 'var(--blue)'}"></div></div></div>`; }).join('') || `<p class="muted">${esc(t('no_rows'))}</p>`}
      </div><div class="df"><a class="btn" href="#/s/billing/budgets/create">${ms('add')}${esc(t('create_x', getLang() === 'es' ? 'presupuesto' : 'budget'))}</a></div></div>
    </div>
    <div class="section-title">${esc(t('cost_by_service'))}</div>
    <div class="table-wrap"><table class="data"><thead><tr><th class="nosort">${esc(t('service'))}</th><th class="nosort">${esc(t('cost'))}</th><th class="nosort" style="width:40%"></th></tr></thead><tbody>
      ${Object.entries(cost).sort((a, b) => b[1] - a[1]).map(([s, c]) => `<tr><td>${ms(getService(s).icon, 'sm')} <a href="#/s/${s}">${esc(L(getService(s).label))}</a></td><td>${money(c)}</td><td><div class="bar"><div style="width:${total ? (c / total) * 100 : 0}%"></div></div></td></tr>`).join('') || `<tr><td class="empty" colspan="3">${esc(t('no_rows'))}</td></tr>`}
      <tr><td><b>${esc(t('total'))}</b></td><td><b>${money(total)}</b></td><td></td></tr>
    </tbody></table></div></div>`;
}

// ---------------------------------------------------------------- Vista: configuración
function viewSettings() {
  const s = state.settings;
  return `<div class="page narrow"><div class="page-head"><h1>${esc(t('preferences'))}</h1></div>
    <form class="form-col" id="settings-form">
      <div class="field"><label class="fl">${esc(t('language'))}</label><select name="lang"><option value="es" ${getLang() === 'es' ? 'selected' : ''}>Español</option><option value="en" ${getLang() === 'en' ? 'selected' : ''}>English</option></select></div>
      <div class="field"><label class="switch-row"><input type="checkbox" name="dark" ${s.dark ? 'checked' : ''}><span>${esc(t('dark_mode'))}</span></label></div>
      <div class="field"><label class="fl">${esc(t('user_email'))}</label><input type="text" name="user_email" value="${esc(s.user_email || '')}"></div>
      <div class="form-actions"><button class="btn primary" type="submit">${esc(t('save'))}</button></div>
    </form>
    <div class="card" style="max-width:680px;margin-top:32px"><h3>${ms('database')} SQLite</h3>
      <p class="muted">${esc(t('reset_db_desc'))}</p>
      <a class="btn outline" href="/api/gcp/export" download="gcp-simulator-export.json">${ms('download')}${esc(t('export_db'))}</a>
      <button class="btn danger outline" data-act="reset-db">${ms('restart_alt')}${esc(t('reset_db'))}</button></div></div>`;
}

// ---------------------------------------------------------------- Ventanas emergentes de la barra superior
function popover(html) {
  closeMenus();
  const p = document.createElement('div');
  p.className = 'popover';
  p.innerHTML = html;
  document.body.appendChild(p);
}
async function showNotifications() {
  const rows = state.project ? await API.get(`${P()}/activity?limit=12`) : [];
  popover(`<h3>${esc(t('notifications'))}</h3>${rows.map((a) => `<div class="pi">${ms(a.verb === 'delete' ? 'delete' : 'check_circle', 'fill')}<div><div>${activityText(a)}</div><div class="small muted">${esc(fmtDate(a.ts))}</div></div></div>`).join('') || `<div class="pi muted">${esc(t('no_notifications'))}</div>`}`);
}
function showHelp() {
  popover(`<h3>${esc(t('help'))}</h3><div class="pi">${ms('school')}<div>${esc(t('simulator_note'))}. ${esc(t('tip_text'))}</div></div>
    <div class="pi">${ms('keyboard')}<div>${esc(t('shortcuts'))}</div></div>
    <div class="pi">${ms('terminal')}<div><b>Cloud Shell:</b> <span class="mono">help</span>, <span class="mono">gcloud ... list</span>, <span class="mono">gsutil</span>, <span class="mono">bq</span>, <span class="mono">kubectl</span></div></div>`);
}
function showAccount() {
  const u = state.settings.user_email;
  popover(`<h3>${esc(t('account'))}</h3><div class="pi" style="align-items:center"><span class="avatar" style="margin:0">${esc(u[0].toUpperCase())}</span><div><b>${esc(u)}</b><div class="small muted">${esc(t('simulator_note'))}</div></div></div>
    <div class="pi"><a class="btn" href="#/settings">${ms('settings')}${esc(t('preferences'))}</a></div>`);
}

// ---------------------------------------------------------------- Cloud Shell
let shell = null;
function openShell(force) {
  state.shellOpen = force ?? !state.shellOpen;
  const el = $('#shell');
  if (!shell) shell = new Shell(el, { api: API, getProject: () => state.project, getUser: () => state.settings.user_email, setProject: (id) => switchProject(id), getProjects: () => state.projects, reloadProjects: loadMeta, onChange: () => { if (!document.querySelector('#res-form, #project-form, .dialog-scrim')) rerender(); }, onClose: () => openShell(false), lang: getLang });
  el.classList.toggle('hidden', !state.shellOpen);
  document.documentElement.style.setProperty('--shell-h', state.shellOpen ? `${state.shellH || Math.round(innerHeight * 0.38)}px` : '0px');
  renderTopbar();
  if (state.shellOpen) shell.focus();
}

// ---------------------------------------------------------------- Eventos globales
function afterRender() {
  const form = $('#res-form');
  if (form) {
    const tp = getType(form.getAttribute('data-type'));
    updateFormState(form, tp);
    form.addEventListener('input', () => updateFormState(form, tp));
    form.addEventListener('change', () => updateFormState(form, tp));
    form.addEventListener('submit', (e) => { e.preventDefault(); submitForm(form); });
    const first = $('input[name="__name"]:not(:disabled)', form);
    if (first) first.focus();
  }
  const pf = $('#project-form');
  if (pf) pf.addEventListener('submit', (e) => { e.preventDefault(); submitProject(pf); });
  const sf = $('#settings-form');
  if (sf) sf.addEventListener('submit', async (e) => {
    e.preventDefault();
    const lang = sf.elements.lang.value, dark = sf.elements.dark.checked, user_email = sf.elements.user_email.value.trim() || 'student@example.com';
    await API.put('/settings', { lang, dark, user_email });
    Object.assign(state.settings, { lang, dark, user_email });
    applyPrefs();
    toast(t('updated_ok', t('preferences')));
  });
  const lf = $('#list-filter');
  if (lf) {
    lf.addEventListener('input', () => {
      const ui = state.listUi[lf.dataset.key]; ui.filter = lf.value;
      const q = lf.value.toLowerCase();
      $$('table.data tbody tr').forEach((tr) => { tr.classList.toggle('hidden', !!q && !tr.textContent.toLowerCase().includes(q)); });
    });
    if (state.listUi[lf.dataset.key].filter) lf.dispatchEvent(new Event('input'));
  }
  const as = $('#api-search');
  if (as) as.addEventListener('keydown', (e) => { if (e.key === 'Enter') location.hash = `#/apis/library?q=${encodeURIComponent(as.value)}`; });
  const at = $('#activity-type');
  if (at) at.addEventListener('change', () => { location.hash = `#/activity${at.value ? `?type=${at.value}` : ''}`; });
}

function currentTypeFromRoute() {
  const [a, b, c] = state.route.parts;
  return a === 's' ? getService(b)?.types.find((x) => x.id === c) : null;
}

document.addEventListener('click', async (e) => {
  const el = e.target.closest('[data-act]');
  if (!e.target.closest('.menu, .popover, [data-act="row-menu"], [data-act="notifications"], [data-act="help"], [data-act="settings-menu"], [data-act="account"]')) closeMenus();
  const th = e.target.closest('th[data-sort]');
  if (th) {
    const tp = currentTypeFromRoute(); const ui = state.listUi[tp.key];
    if (ui.sort === th.dataset.sort) ui.dir *= -1; else { ui.sort = th.dataset.sort; ui.dir = 1; }
    return rerender();
  }
  if (!el) return;
  const act = el.dataset.act, arg = el.dataset.arg;
  const tp = currentTypeFromRoute();
  switch (act) {
    case 'drawer': return toggleDrawer();
    case 'pin': {
      e.preventDefault(); e.stopPropagation();
      const pinned = new Set(state.settings.pinned || []);
      pinned.has(arg) ? pinned.delete(arg) : pinned.add(arg);
      state.settings.pinned = [...pinned];
      await API.put('/settings', { pinned: state.settings.pinned });
      renderDrawer();
      if (!state.route.parts.length || state.route.parts[0] === 'products') rerender();
      return;
    }
    case 'pick-project': return pickProject();
    case 'switch-project': e.preventDefault(); $$('.toast').forEach((x) => x.remove()); return switchProject(arg);
    case 'shell': return openShell();
    case 'notifications': return showNotifications();
    case 'help': return showHelp();
    case 'account': return showAccount();
    case 'settings-menu':
      return showMenu(el, [
        { text: t('preferences'), icon: 'settings', href: '#/settings' },
        { text: getLang() === 'es' ? 'English' : 'Español', icon: 'translate', onClick: async () => { const lang = getLang() === 'es' ? 'en' : 'es'; await API.put('/settings', { lang }); state.settings.lang = lang; applyPrefs(); } },
        { text: t('dark_mode'), icon: state.settings.dark ? 'light_mode' : 'dark_mode', onClick: async () => { state.settings.dark = !state.settings.dark; await API.put('/settings', { dark: state.settings.dark }); applyPrefs(); } },
        '-',
        { text: t('manage_resources'), icon: 'folder_managed', href: '#/projects' },
        { text: t('activity_log'), icon: 'history', href: '#/activity' },
      ]);
    case 'search-go': { const l = $('#search-results a'); if (l) location.hash = l.getAttribute('href'); return; }
    case 'refresh': return rerender();
    case 'clear-filter': state.listUi[arg].filter = ''; return rerender();
    case 'sel': { const ui = state.listUi[tp.key]; const id = +arg; el.checked ? ui.selected.add(id) : ui.selected.delete(id); return rerender(); }
    case 'sel-all': {
      const ui = state.listUi[tp.key];
      const ids = $$('table.data tbody tr:not(.hidden) input[data-act="sel"]').map((i) => +i.dataset.arg);
      if (el.checked) ids.forEach((id) => ui.selected.add(id)); else ui.selected.clear();
      return rerender();
    }
    case 'bulk-delete': { const rows = await API.get(`${P()}/resources?type=${tp.key}`); return deleteResources(tp, rows.filter((r) => state.listUi[tp.key].selected.has(r.id))); }
    case 'bulk-action': {
      const rows = (await API.get(`${P()}/resources?type=${tp.key}`)).filter((r) => state.listUi[tp.key].selected.has(r.id));
      for (const r of rows) await runAction(tp, r, arg);
      shell?.refreshPrompt();
      return rerender();
    }
    case 'row-menu': {
      const r = await API.get(`${P()}/resources/${arg}`);
      return showMenu(el, [
        ...tp.actions.map((a) => ({ text: L(a.label), icon: a.icon, disabled: a.from && !a.from.includes(r.status), onClick: async () => { await runAction(tp, r, a.id); rerender(); } })),
        ...(tp.actions.length ? ['-'] : []),
        ...(tp.fields.length ? [{ text: t('edit'), icon: 'edit', href: `${resHref(tp, r)}/edit` }] : []),
        { text: t('view'), icon: 'visibility', href: resHref(tp, r) },
        { text: tp.deleteVerb === 'disable' ? t('disable') : t('delete'), icon: 'delete', onClick: () => deleteResources(tp, [r]) },
      ]);
    }
    case 'action': { const r = await API.get(`${P()}/resources/${el.dataset.id}`); await runAction(tp, r, arg); return rerender(); }
    case 'delete-one': { const r = await API.get(`${P()}/resources/${el.dataset.id}`); return deleteResources(tp, [r], { goList: true }); }
    case 'reveal': { const s = el.previousElementSibling; const shown = s.textContent !== '••••••••'; s.textContent = shown ? '••••••••' : s.dataset.secret; el.textContent = shown ? t('show') : t('hide'); return; }
    case 'equivalent': return showEquivalent($('#res-form'));
    case 'enable-api': return enableApi(arg, el);
    case 'disable-api': return disableApi(arg);
    case 'delete-project': {
      const ok = await confirmDialog({ title: t('shutdown_project_title', arg), msg: esc(t('shutdown_project_msg')), okText: t('delete_project'), requireText: arg });
      if (!ok) return;
      try { await API.del(`/projects/${encodeURIComponent(arg)}`); toast(t('deleted_ok', arg)); } catch (err) { return toast(err.message, { err: true }); }
      await loadMeta(); renderTopbar(); shell?.refreshPrompt(); return rerender();
    }
    case 'reset-db': {
      const ok = await confirmDialog({ title: t('reset_db'), msg: esc(t('reset_db_desc')), okText: t('reset_db'), requireText: 'RESET' });
      if (!ok) return;
      await API.post('/reset');
      await loadMeta(); applyPrefs(); location.hash = '#/';
      return;
    }
    case 'run-logs': location.hash = `#/logs?q=${encodeURIComponent($('#log-q').value)}`; return;
    case 'toggle-log': { const d = el.nextElementSibling; d.classList.toggle('hidden'); el.querySelector('.ms').textContent = d.classList.contains('hidden') ? 'chevron_right' : 'expand_more'; return; }
    case 'fake-link': e.preventDefault(); toast(getLang() === 'es' ? 'Simulador: este extremo no existe realmente' : 'Simulator: this endpoint does not really exist'); return;
  }
});
document.addEventListener('keydown', (e) => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if (e.key === '/' && !typing) { e.preventDefault(); $('#search')?.focus(); }
  if (e.key === '`' && e.ctrlKey) { e.preventDefault(); openShell(); }
  if (e.key === 'Escape') { closeMenus(); if (state.drawerOpen) toggleDrawer(false); }
});

// ---------------------------------------------------------------- Arranque
async function loadMeta() {
  const meta = await API.get('/meta');
  state.settings = meta.settings;
  state.projects = meta.projects;
  state.project = meta.settings.current_project && meta.projects.some((p) => p.id === meta.settings.current_project) ? meta.settings.current_project : meta.projects[0]?.id || null;
}
function applyPrefs() {
  setLang(state.settings.lang || 'es');
  document.body.classList.toggle('dark', !!state.settings.dark);
  renderTopbar();
  renderDrawer();
  shell?.refreshPrompt();
  rerender();
}
// La plataforma envía { type: 'sim-theme', theme } cuando el usuario cambia su tema con "aplicar en las áreas"
// (el servidor ya ha guardado el ajuste "dark" de este usuario).
window.addEventListener('message', (e) => {
  if (e.origin !== location.origin || e.data?.type !== 'sim-theme') return;
  state.settings.dark = e.data.theme === 'dark';
  document.body.classList.toggle('dark', state.settings.dark);
  const cb = document.querySelector('#settings-form [name="dark"]');
  if (cb) cb.checked = state.settings.dark;
});
async function start() {
  startIcons();
  renderFrame();
  await loadMeta();
  setLang(state.settings.lang || 'es');
  document.body.classList.toggle('dark', !!state.settings.dark);
  renderTopbar();
  $('#scrim').addEventListener('click', () => toggleDrawer(false));
  window.addEventListener('hashchange', render);
  // redimensionar Cloud Shell arrastrando la barra
  document.addEventListener('mousedown', (e) => {
    const bar = e.target.closest('.sh-bar');
    if (!bar || e.target.closest('button')) return;
    const startY = e.clientY, startH = $('#shell').offsetHeight;
    const move = (ev) => { state.shellH = Math.max(120, Math.min(innerHeight - 160, startH + (startY - ev.clientY))); document.documentElement.style.setProperty('--shell-h', state.shellH + 'px'); };
    const up = () => { document.removeEventListener('mousemove', move); document.removeEventListener('mouseup', up); };
    document.addEventListener('mousemove', move); document.addEventListener('mouseup', up);
  });
  render();
}
start();
