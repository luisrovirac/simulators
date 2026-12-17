// =====================================================================
//  Plataforma de simuladores - servidor único
//  - Login común (tabla users) y sesión por cookie firmada.
//  - Menú lateral + área de trabajo (public/app.html).
//  - Módulos: Azure (Next.js en /azure), Google Cloud (/gcp + /api/gcp), AWS (/aws + /api/aws),
//    Terminal DevOps/SRE (Python, /terminal + /api/cmd) y Tests (/tests + /api/tests).
//  - Mundos desplegados (empresa Tienda ya montada, core/worlds.mjs): Azure desplegado (/azure con el mundo
//    "tienda"), Google Cloud desplegado (/gcpd + /api/gcpd) y Multicloud (terminal sincronizado con ambos).
//  - Glosario de términos técnicos (vista propia de public/app.html).
//  - Una sola base de datos SQLite (data/simuladores.db).
// =====================================================================
import http from 'node:http';
import path from 'node:path';
import { readFile, stat } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { getDb, DB_PATH, ROOT, nowIso, tableExists, getPref, setPref } from './core/db.mjs';
import { userFromRequest, publicUser, register, login, createToken, sessionCookie, updateProfile, AuthError, CMD_ROLES } from './core/auth.mjs';
import { initGcp, handleGcpApi } from './modules/gcp/api.mjs';
import { initAws, handleAwsApi, awsSummary } from './modules/aws/api.mjs';
import { tiendaWorldId, existingTiendaWorldId, WORLD_TIENDA } from './core/worlds.mjs';

const PROD = process.argv.includes('--prod') || process.env.NODE_ENV === 'production';
const PORT = Number(process.env.PORT || 3000);
const HOST = process.env.HOST || '0.0.0.0';
const MODULES = ['inicio', 'glosario', 'glosario-interactivo', 'azure', 'azure-tienda', 'gcp', 'gcp-tienda', 'aws', 'multicloud', 'terminal', 'tests'];
const THEMES = ['light', 'dark', 'system']; // preferencia de tema de la plataforma (user_prefs.theme)

function userPrefs(uid) {
  return { module: getPref(uid, 'module', 'inicio'), theme: getPref(uid, 'theme', 'dark'), themeSync: getPref(uid, 'themeSync', true), azWorld: getPref(uid, 'azWorld', 'base') };
}

// Lleva el tema efectivo (claro/oscuro) a las áreas que guardan el suyo en la base de datos, para que al abrirlas
// ya salgan con el tema de la plataforma. Azure lo lee de la cookie "theme", que pone el navegador.
function syncModuleThemes(uid, applied) {
  const db = getDb();
  if (tableExists('gcp_settings')) {
    const shadow = existingTiendaWorldId({ id: uid }); // Google Cloud desplegado
    for (const id of shadow ? [uid, shadow] : [uid]) {
      db.prepare('INSERT INTO gcp_settings(user_id,key,value) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value')
        .run(id, 'dark', JSON.stringify(applied === 'dark'));
    }
  }
  if (tableExists('aws_settings')) {
    db.prepare('INSERT INTO aws_settings(user_id,key,value) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value')
      .run(uid, 'dark', JSON.stringify(applied === 'dark'));
  }
  const row = db.prepare('SELECT ajustes FROM test_state WHERE user_id=?').get(uid);
  let ajustes = {};
  try { ajustes = JSON.parse(row?.ajustes || '{}') || {}; } catch {}
  ajustes.tema = applied;
  if (row) db.prepare('UPDATE test_state SET ajustes=?, updated_at=? WHERE user_id=?').run(JSON.stringify(ajustes), nowIso(), uid);
  else db.prepare('INSERT INTO test_state(user_id,sesiones,ajustes,updated_at) VALUES(?,?,?,?)').run(uid, '{}', JSON.stringify(ajustes), nowIso());
}

const db = getDb();
initGcp(db);
initAws(db);

// ---------------------------------------------------------------- utilidades HTTP
const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.md': 'text/plain; charset=utf-8',
};
function send(res, status, data, headers = {}) {
  res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...headers });
  res.end(JSON.stringify(data));
}
function redirect(res, location) { res.writeHead(302, { Location: location, 'Cache-Control': 'no-store' }); res.end(); }
async function readBody(req, limit = 5 * 1024 * 1024) {
  const chunks = []; let size = 0;
  for await (const c of req) { size += c.length; if (size > limit) throw new AuthError(413, 'too_large', 'Petición demasiado grande'); chunks.push(c); }
  if (!chunks.length) return {};
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { return {}; }
}
async function serveFile(res, baseDir, relPath, { fallback } = {}) {
  let rel;
  try { rel = path.normalize(decodeURIComponent(relPath)).replace(/^([/\\])+/, ''); } catch { res.writeHead(400); return res.end(); }
  let file = path.join(baseDir, rel);
  if (file !== baseDir && !file.startsWith(baseDir + path.sep)) { res.writeHead(403); return res.end(); }
  try {
    const s = await stat(file);
    if (s.isDirectory()) file = path.join(file, 'index.html');
  } catch {
    if (!fallback) { res.writeHead(404, { 'Content-Type': 'text/plain' }); return res.end('No encontrado'); }
    file = path.join(baseDir, fallback);
  }
  try {
    const buf = await readFile(file);
    res.writeHead(200, { 'Content-Type': MIME[path.extname(file)] || 'application/octet-stream', 'Cache-Control': 'no-cache' });
    res.end(buf);
  } catch { res.writeHead(404, { 'Content-Type': 'text/plain' }); res.end('No encontrado'); }
}
const isSecure = (req) => req.headers['x-forwarded-proto'] === 'https';

// ---------------------------------------------------------------- módulo Terminal (puente Python)
const PY_DIR = path.join(ROOT, 'modules', 'commands');
const PYTHON = process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const bridge = { proc: null, seq: 0, pending: new Map(), ready: null, queue: Promise.resolve() };

function startBridge() {
  const proc = spawn(PYTHON, ['-u', 'bridge.py'], {
    cwd: PY_DIR, env: { ...process.env, SIM_DB: DB_PATH, PYTHONIOENCODING: 'utf-8' }, stdio: ['pipe', 'pipe', 'pipe'], windowsHide: true,
  });
  bridge.proc = proc;
  bridge.ready = new Promise((resolve, reject) => {
    const rl = createInterface({ input: proc.stdout });
    rl.on('line', (line) => {
      let msg; try { msg = JSON.parse(line); } catch { return; }
      if (msg.ready) return resolve();
      const p = bridge.pending.get(msg.id);
      if (p) { bridge.pending.delete(msg.id); clearTimeout(p.timer); p.resolve(msg); }
    });
    proc.on('error', (e) => { reject(e); });
  });
  bridge.ready.catch(() => {});
  proc.stderr.on('data', (d) => process.stderr.write(`[terminal] ${d}`));
  proc.on('exit', (code) => {
    console.warn(`[terminal] el proceso Python terminó (código ${code})`);
    for (const p of bridge.pending.values()) { clearTimeout(p.timer); p.reject(new Error('El simulador de comandos se reinició')); }
    bridge.pending.clear();
    if (bridge.proc === proc) bridge.proc = null;
  });
}
// Peticiones en serie: el simulador procesa un comando cada vez.
function callBridge(payload, timeoutMs = 120000) {
  const run = async () => {
    if (!bridge.proc) startBridge();
    await bridge.ready;
    const id = ++bridge.seq;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        bridge.pending.delete(id);
        reject(new Error('El comando tardó demasiado; se reinicia el simulador.'));
        try { bridge.proc?.kill(); } catch {}
      }, timeoutMs);
      bridge.pending.set(id, { resolve, reject, timer });
      bridge.proc.stdin.write(JSON.stringify({ ...payload, id }) + '\n');
    });
  };
  const p = bridge.queue.then(run, run);
  bridge.queue = p.catch(() => {});
  return p;
}

// ---------------------------------------------------------------- módulo Tests
function testsState(uid) {
  const st = db.prepare('SELECT sesiones, ajustes FROM test_state WHERE user_id=?').get(uid);
  const historial = {};
  for (const a of db.prepare('SELECT * FROM test_attempts WHERE user_id=? ORDER BY id').all(uid)) {
    (historial[a.test_id] ||= []).push({ id: a.id, fecha: Date.parse(a.ts), pct: a.pct, puntos: a.puntos, max: a.max, tiempo: a.tiempo, subset: a.subset });
  }
  return { sesiones: st ? JSON.parse(st.sesiones) : {}, ajustes: st ? JSON.parse(st.ajustes) : {}, historial };
}
async function handleTestsApi(req, res, url, user) {
  const sub = url.pathname.slice('/api/tests/'.length);
  if (sub === 'state' && req.method === 'GET') return send(res, 200, testsState(user.id));
  if (sub === 'state' && req.method === 'PUT') {
    const b = await readBody(req);
    const sesiones = JSON.stringify(b.sesiones && typeof b.sesiones === 'object' ? b.sesiones : {});
    const ajustes = JSON.stringify(b.ajustes && typeof b.ajustes === 'object' ? b.ajustes : {});
    db.prepare(`INSERT INTO test_state(user_id,sesiones,ajustes,updated_at) VALUES(?,?,?,?)
      ON CONFLICT(user_id) DO UPDATE SET sesiones=excluded.sesiones, ajustes=excluded.ajustes, updated_at=excluded.updated_at`).run(user.id, sesiones, ajustes, nowIso());
    return send(res, 200, { ok: true });
  }
  if (sub === 'attempts' && req.method === 'POST') {
    const b = await readBody(req);
    const testId = String(b.testId || '').slice(0, 40);
    const num = (v, max = 1e9) => Math.max(0, Math.min(max, Number(v) || 0));
    if (!testId) return send(res, 400, { error: 'testId requerido' });
    const info = db.prepare('INSERT INTO test_attempts(user_id,test_id,subset,pct,puntos,max,tiempo,ts) VALUES(?,?,?,?,?,?,?,?)')
      .run(user.id, testId, String(b.subset || 'todas').slice(0, 20), Math.round(num(b.pct, 100)), num(b.puntos), Math.round(num(b.max)), Math.round(num(b.tiempo)), nowIso());
    return send(res, 201, { id: Number(info.lastInsertRowid) });
  }
  if (sub === 'all' && req.method === 'DELETE') {
    db.transaction(() => {
      db.prepare('DELETE FROM test_attempts WHERE user_id=?').run(user.id);
      db.prepare('DELETE FROM test_state WHERE user_id=?').run(user.id);
    })();
    return send(res, 200, { ok: true });
  }
  return send(res, 404, { error: 'No encontrado' });
}

// ---------------------------------------------------------------- Resumen "lo que has hecho" (todos los módulos)
// Cinco formatos con tres versiones cada uno: t1 (1A), t1b (1B), t1c (1C)…
const TEST_NAMES = Object.fromEntries(
  Object.entries({ t1: 'Opción múltiple', t2: 'Verdadero / falso', t3: 'Emparejamiento', t4: 'Casos prácticos', t5: 'Respuesta corta' })
    .flatMap(([id, n]) => ['', 'b', 'c'].map(v => [id + v, `${n} (${id.slice(1)}${(v || 'a').toUpperCase()})`])));
function summary(user) {
  const uid = user.id;
  const one = (sql, ...a) => db.prepare(sql).get(...a);
  const all = (sql, ...a) => db.prepare(sql).all(...a);
  const out = { modules: {}, activity: [] };

  // Azure (tablas az_*, creadas por el módulo Next al primer uso)
  if (tableExists('az_resources') && tableExists('az_activity_log')) {
    const me = `${user.username}@contoso.onmicrosoft.com`;
    const seededRow = one("SELECT value FROM az_settings WHERE tenant_id=? AND key='seeded_v2'", uid);
    const used = !!seededRow;
    const azSince = seededRow ? seededRow.value : '9999'; // sólo acciones posteriores a los datos de ejemplo
    out.modules.azure = used ? {
      used,
      resources: one('SELECT COUNT(*) n FROM az_resources WHERE tenant_id=?', uid).n,
      resourceGroups: one('SELECT COUNT(*) n FROM az_resource_groups WHERE tenant_id=?', uid).n,
      subscriptions: one('SELECT COUNT(*) n FROM az_subscriptions WHERE tenant_id=?', uid).n,
      operations: one('SELECT COUNT(*) n FROM az_activity_log WHERE tenant_id=? AND lower(principal)=? AND ts>?', uid, me, azSince).n,
    } : { used };
    for (const a of all('SELECT ts, operation, status, resource_name FROM az_activity_log WHERE tenant_id=? AND lower(principal)=? AND ts>? ORDER BY ts DESC LIMIT 15', uid, me, azSince)) {
      out.activity.push({ module: 'azure', ts: a.ts, text: a.operation + (a.resource_name ? ` · ${a.resource_name}` : ''), ok: a.status !== 'Failed' });
    }
  } else out.modules.azure = { used: false };

  // Google Cloud
  const seeded = one("SELECT value FROM gcp_settings WHERE user_id=? AND key='seeded'", uid);
  const since = seeded ? JSON.parse(seeded.value) : null;
  out.modules.gcp = seeded ? {
    used: true,
    projects: one('SELECT COUNT(*) n FROM gcp_projects WHERE user_id=?', uid).n,
    resources: one("SELECT COUNT(*) n FROM gcp_resources WHERE user_id=? AND type NOT IN ('apis.enabled','iam.policy')", uid).n,
    operations: one('SELECT COUNT(*) n FROM gcp_activity WHERE user_id=? AND ts>?', uid, since).n,
  } : { used: false };
  if (since) for (const a of all('SELECT ts, verb, type, name, project_id FROM gcp_activity WHERE user_id=? AND ts>? ORDER BY id DESC LIMIT 15', uid, since)) {
    out.activity.push({ module: 'gcp', ts: a.ts, text: `${a.verb} ${a.type} · ${a.name}${a.project_id && a.type !== 'project' ? ` (${a.project_id})` : ''}`, ok: true });
  }

  // AWS
  const aws = awsSummary(db, uid);
  out.modules.aws = { ...aws, activity: undefined };
  out.activity.push(...aws.activity);

  // Terminal
  if (tableExists('cmd_history')) {
    const h = one('SELECT COUNT(*) n, SUM(CASE WHEN rc=0 THEN 1 ELSE 0 END) ok FROM cmd_history WHERE user_id=?', uid);
    out.modules.terminal = {
      used: h.n > 0 || !!one('SELECT 1 FROM cmd_user_state WHERE user_id=?', uid),
      commands: h.n, okCommands: h.ok || 0,
      incidents: one("SELECT COUNT(*) n FROM cmd_incidents WHERE user_id=? AND status='resolved'", uid).n,
      tasks: one('SELECT COUNT(*) n FROM cmd_tasks_done WHERE user_id=?', uid).n,
      role: user.cmd_role,
    };
    for (const a of all('SELECT ts, command, rc, context FROM cmd_history WHERE user_id=? ORDER BY id DESC LIMIT 15', uid)) {
      out.activity.push({ module: 'terminal', ts: a.ts, text: `$ ${a.command}`, ok: a.rc === 0 });
    }
  } else out.modules.terminal = { used: false, role: user.cmd_role };

  // Tests
  const t = one('SELECT COUNT(*) n, MAX(pct) best, AVG(pct) avg FROM test_attempts WHERE user_id=?', uid);
  out.modules.tests = { used: t.n > 0, attempts: t.n, best: t.best ?? null, avg: t.avg == null ? null : Math.round(t.avg),
    byTest: all('SELECT test_id, COUNT(*) n, MAX(pct) best FROM test_attempts WHERE user_id=? GROUP BY test_id', uid) };
  for (const a of all('SELECT ts, test_id, pct, subset FROM test_attempts WHERE user_id=? ORDER BY id DESC LIMIT 15', uid)) {
    out.activity.push({ module: 'tests', ts: a.ts, text: `Test ${TEST_NAMES[a.test_id] || a.test_id}${a.subset === 'falladas' ? ' (falladas)' : ''}: ${a.pct} %`, ok: a.pct >= 50 });
  }

  // Empresa desplegada (mundo del usuario sombra): lo que ha hecho el usuario en los portales y desde el terminal.
  const shadow = existingTiendaWorldId(user);
  out.modules.tienda = {};
  if (shadow) {
    const termActor = `${user.username}@tienda.example.com (terminal)`;
    const azSeed = tableExists('az_settings') && one("SELECT value FROM az_settings WHERE tenant_id=? AND key='seeded_v2'", shadow);
    if (azSeed) {
      const azMe = [`${user.username}@tienda.onmicrosoft.com`, termActor];
      out.modules.tienda.azure = {
        resources: one('SELECT COUNT(*) n FROM az_resources WHERE tenant_id=?', shadow).n,
        clusters: one("SELECT COUNT(*) n FROM az_resources WHERE tenant_id=? AND type='Microsoft.ContainerService/managedClusters'", shadow).n,
        operations: one('SELECT COUNT(*) n FROM az_activity_log WHERE tenant_id=? AND principal IN (?,?) AND ts>?', shadow, ...azMe, azSeed.value).n,
      };
      for (const a of all('SELECT ts, operation, status, resource_name FROM az_activity_log WHERE tenant_id=? AND principal IN (?,?) AND ts>? ORDER BY ts DESC LIMIT 15', shadow, ...azMe, azSeed.value)) {
        out.activity.push({ module: 'tienda', ts: a.ts, text: `Azure · ${a.operation}${a.resource_name ? ` · ${a.resource_name}` : ''}`, ok: a.status !== 'Failed' });
      }
    }
    const gSeed = one("SELECT value FROM gcp_settings WHERE user_id=? AND key='seeded'", shadow);
    if (gSeed) {
      const gSince = JSON.parse(gSeed.value);
      out.modules.tienda.gcp = {
        projects: one('SELECT COUNT(*) n FROM gcp_projects WHERE user_id=?', shadow).n,
        resources: one("SELECT COUNT(*) n FROM gcp_resources WHERE user_id=? AND type NOT IN ('apis.enabled','iam.policy')", shadow).n,
        operations: one('SELECT COUNT(*) n FROM gcp_activity WHERE user_id=? AND ts>?', shadow, gSince).n,
      };
      for (const a of all('SELECT ts, verb, type, name, project_id FROM gcp_activity WHERE user_id=? AND ts>? ORDER BY id DESC LIMIT 15', shadow, gSince)) {
        out.activity.push({ module: 'tienda', ts: a.ts, text: `Google Cloud · ${a.verb} ${a.type} · ${a.name} (${a.project_id})`, ok: true });
      }
    }
  }

  out.activity.sort((a, b) => String(b.ts).localeCompare(String(a.ts)));
  out.activity = out.activity.slice(0, 30);
  return out;
}

// ---------------------------------------------------------------- mundo de Azure activo
// La app Next de Azure vive en un único basePath (/azure), así que "Azure" y "Azure desplegado" no se distinguen por
// la URL: la plataforma fija antes de abrir cada área qué mundo sirve /azure a ese usuario (user_prefs.azWorld) y
// recarga el iframe que tuviera el otro mundo.
const AZ_WORLDS = ['base', WORLD_TIENDA];
const azWorldCache = new Map();
function azWorld(uid) {
  if (!azWorldCache.has(uid)) azWorldCache.set(uid, getPref(uid, 'azWorld', 'base'));
  return azWorldCache.get(uid);
}
function setAzWorld(uid, w) { azWorldCache.set(uid, w); setPref(uid, 'azWorld', w); }

// Datos para el terminal: con qué mundos desplegados se sincroniza (sólo si ya existen).
function portalSyncCfg(user) {
  const shadow = existingTiendaWorldId(user);
  return shadow ? { az: shadow, gcp: shadow, actor: `${user.username}@tienda.example.com (terminal)` } : null;
}

// ---------------------------------------------------------------- módulo Azure (Next.js en /azure)
let nextHandle = null, nextUpgrade = null, nextError = null;
async function startNext() {
  try {
    const { default: next } = await import('next');
    const app = next({ dev: !PROD, dir: path.join(ROOT, 'modules', 'azure'), hostname: 'localhost', port: PORT });
    await app.prepare();
    nextHandle = app.getRequestHandler();
    nextUpgrade = app.getUpgradeHandler?.() || null;
    console.log('  Módulo Azure listo (Next.js' + (PROD ? '' : ' en modo desarrollo') + ').');
  } catch (e) {
    nextError = e;
    console.error('[azure] No se pudo iniciar el módulo Azure:', e.message);
    if (PROD) console.error('        ¿Ejecutaste "npm run build" antes de "npm start"?');
  }
}
const nextReady = startNext();

// ---------------------------------------------------------------- rutas
const PUBLIC = path.join(ROOT, 'public');
const GCP_PUBLIC = path.join(ROOT, 'modules', 'gcp', 'public');
const AWS_PUBLIC = path.join(ROOT, 'modules', 'aws', 'public');
const TESTS_DIR = path.join(ROOT, 'modules', 'tests');
const SIM_HEADERS = ['x-sim-user-id', 'x-sim-username', 'x-sim-display-name', 'x-sim-world'];

async function route(req, res) {
  const url = new URL(req.url, `http://${req.headers.host || 'localhost'}`);
  const p = url.pathname;
  for (const h of SIM_HEADERS) delete req.headers[h]; // nunca confiar en cabeceras enviadas por el cliente

  // ---- públicas
  if (p.startsWith('/assets/')) return serveFile(res, path.join(PUBLIC, 'assets'), p.slice('/assets/'.length));
  if (p === '/favicon.ico' || p === '/favicon.svg') return serveFile(res, path.join(PUBLIC, 'assets'), 'favicon.svg');
  if (p === '/api/health') return send(res, 200, { ok: true, db: path.basename(DB_PATH), azure: nextHandle ? 'ok' : (nextError ? 'error' : 'starting') });

  if (p.startsWith('/api/auth/')) {
    try {
      if (p === '/api/auth/register' && req.method === 'POST') {
        const u = register(await readBody(req));
        return send(res, 201, { user: publicUser(u) }, { 'Set-Cookie': sessionCookie(createToken(u.id), isSecure(req)) });
      }
      if (p === '/api/auth/login' && req.method === 'POST') {
        const u = login(await readBody(req));
        return send(res, 200, { user: publicUser(u) }, { 'Set-Cookie': sessionCookie(createToken(u.id), isSecure(req)) });
      }
      if (p === '/api/auth/logout' && req.method === 'POST') return send(res, 200, { ok: true }, { 'Set-Cookie': sessionCookie('', isSecure(req)) });
    } catch (e) {
      if (e instanceof AuthError) return send(res, e.status, { error: e.code, message: e.message });
      throw e;
    }
  }

  const user = userFromRequest(req);
  if (p === '/login') {
    if (user) return redirect(res, '/');
    return serveFile(res, PUBLIC, 'login.html');
  }
  if (!user) {
    if (p.startsWith('/api/') || p.startsWith('/azure/api/')) return send(res, 401, { error: 'unauthorized', message: 'Inicia sesión' });
    if (p.startsWith('/azure/_next/')) { res.writeHead(401); return res.end(); }
    return redirect(res, '/login' + (p === '/' ? '' : `?next=${encodeURIComponent(p + url.search)}`));
  }

  // ---- privadas (usuario autenticado)
  if (p === '/' || p === '/index.html') return serveFile(res, PUBLIC, 'app.html');
  if (p === '/api/auth/me' && req.method === 'GET') {
    return send(res, 200, { user: publicUser(user), prefs: userPrefs(user.id), roles: CMD_ROLES });
  }
  if (p === '/api/auth/profile' && req.method === 'PUT') {
    try {
      const u = updateProfile(user.id, await readBody(req));
      if (u.cmd_role !== user.cmd_role) callBridge({ op: 'forget', uid: user.id }).catch(() => {});
      return send(res, 200, { user: publicUser(u) });
    } catch (e) {
      if (e instanceof AuthError) return send(res, e.status, { error: e.code, message: e.message });
      throw e;
    }
  }
  if (p === '/api/me/prefs' && req.method === 'PUT') {
    const b = await readBody(req);
    if (MODULES.includes(b.module)) setPref(user.id, 'module', b.module);
    if (THEMES.includes(b.theme)) setPref(user.id, 'theme', b.theme);
    if (typeof b.themeSync === 'boolean') setPref(user.id, 'themeSync', b.themeSync);
    if (AZ_WORLDS.includes(b.azWorld)) {
      if (b.azWorld === WORLD_TIENDA) tiendaWorldId(user); // crea el mundo desplegado la primera vez
      setAzWorld(user.id, b.azWorld);
    }
    // appliedTheme: tema que se ve realmente (con "system" depende del sistema operativo del navegador)
    if (['light', 'dark'].includes(b.appliedTheme) && getPref(user.id, 'themeSync', true)) syncModuleThemes(user.id, b.appliedTheme);
    return send(res, 200, { ok: true, prefs: userPrefs(user.id), azWorld: azWorld(user.id) });
  }
  if (p === '/api/me/summary' && req.method === 'GET') return send(res, 200, summary(user));

  // Google Cloud
  if (p.startsWith('/api/gcp/')) {
    const body = ['POST', 'PUT', 'PATCH'].includes(req.method) ? await readBody(req) : {};
    return handleGcpApi(db, req, res, url, user, body);
  }
  if (p === '/gcp') return redirect(res, '/gcp/');
  // AWS
  if (p.startsWith('/api/aws/')) {
    const body = ['POST', 'PUT', 'PATCH'].includes(req.method) ? await readBody(req) : {};
    return handleAwsApi(db, req, res, url, user, body);
  }
  if (p === '/aws') return redirect(res, '/aws/');
  if (p.startsWith('/aws/')) return serveFile(res, AWS_PUBLIC, p.slice('/aws/'.length) || 'index.html');
  if (p.startsWith('/gcp/')) return serveFile(res, GCP_PUBLIC, p.slice('/gcp/'.length) || 'index.html');

  // Google Cloud desplegado: la misma consola, con su API en /api/gcpd y el mundo del usuario sombra.
  if (p.startsWith('/api/gcpd/')) {
    const body = ['POST', 'PUT', 'PATCH'].includes(req.method) ? await readBody(req) : {};
    const shadow = { id: tiendaWorldId(user), username: user.username };
    return handleGcpApi(db, req, res, url, shadow, body, { variant: WORLD_TIENDA });
  }
  if (p === '/gcpd') return redirect(res, '/gcpd/');
  if (p === '/gcpd/js/app.js') {
    const src = await readFile(path.join(GCP_PUBLIC, 'js', 'app.js'), 'utf8');
    res.writeHead(200, { 'Content-Type': MIME['.js'], 'Cache-Control': 'no-cache' });
    return res.end(src.replaceAll("'/api/gcp", "'/api/gcpd").replaceAll('"/api/gcp/', '"/api/gcpd/'));
  }
  if (p.startsWith('/gcpd/')) return serveFile(res, GCP_PUBLIC, p.slice('/gcpd/'.length) || 'index.html');

  // Tests
  if (p.startsWith('/api/tests/')) return handleTestsApi(req, res, url, user);
  if (p === '/tests') return redirect(res, '/tests/');
  if (p === '/tests/' || p === '/tests/index.html') return serveFile(res, TESTS_DIR, 'index.html');
  if (p.startsWith('/tests/assets/')) return serveFile(res, TESTS_DIR, p.slice('/tests/'.length));

  // Terminal
  if (p === '/terminal' || p === '/terminal/') return serveFile(res, PUBLIC, 'terminal.html');
  if (p.startsWith('/api/cmd/')) {
    try {
      const op = p.slice('/api/cmd/'.length);
      if (op === 'info' && req.method === 'GET') return send(res, 200, await callBridge({ op: 'info', uid: user.id }));
      if (op === 'exec' && req.method === 'POST') {
        const b = await readBody(req, 1024 * 1024);
        const text = String(b.text ?? '');
        if (!text.trim()) return send(res, 200, { output: '', rc: 0, prompt: b.prompt || '' });
        return send(res, 200, await callBridge({ op: 'exec', uid: user.id, text, portal: portalSyncCfg(user) }));
      }
      if (op === 'sync' && req.method === 'POST') {
        tiendaWorldId(user);
        return send(res, 200, await callBridge({ op: 'sync', uid: user.id, portal: portalSyncCfg(user) }));
      }
      if (op === 'complete' && req.method === 'POST') {
        const b = await readBody(req);
        return send(res, 200, await callBridge({ op: 'complete', uid: user.id, word: String(b.word || '') }, 10000));
      }
      return send(res, 404, { error: 'No encontrado' });
    } catch (e) {
      return send(res, 503, { error: 'terminal', message: `${e.message}. ¿Está instalado Python 3 con PyYAML? (pip install -r modules/commands/requirements.txt)` });
    }
  }

  // Azure
  if (p === '/azure' || p.startsWith('/azure/')) {
    await nextReady;
    if (!nextHandle) {
      res.writeHead(503, { 'Content-Type': 'text/html; charset=utf-8' });
      return res.end(`<p style="font-family:sans-serif;padding:24px">El módulo Azure no pudo iniciarse: ${String(nextError?.message || '').replace(/</g, '&lt;')}</p>`);
    }
    const tienda = azWorld(user.id) === WORLD_TIENDA;
    req.headers['x-sim-user-id'] = String(tienda ? tiendaWorldId(user) : user.id);
    if (tienda) req.headers['x-sim-world'] = WORLD_TIENDA;
    req.headers['x-sim-username'] = user.username;
    req.headers['x-sim-display-name'] = encodeURIComponent(user.display_name);
    return nextHandle(req, res);
  }

  res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
  res.end('No encontrado');
}

const server = http.createServer((req, res) => {
  route(req, res).catch((e) => {
    console.error(e);
    if (!res.headersSent) send(res, 500, { error: 'internal', message: e.message });
    else res.end();
  });
});
server.on('upgrade', async (req, socket, head) => {
  // WebSocket de recarga en caliente de Next (sólo desarrollo)
  if (req.url.startsWith('/azure/') && userFromRequest(req)) {
    await nextReady;
    if (nextUpgrade) return nextUpgrade(req, socket, head);
  }
  socket.destroy();
});
server.listen(PORT, HOST, () => {
  console.log(`\n  Plataforma de simuladores en  http://localhost:${PORT}`);
  console.log(`  Base de datos única: ${DB_PATH}\n`);
});
for (const sig of ['SIGINT', 'SIGTERM']) process.on(sig, () => { try { bridge.proc?.kill(); } catch {} process.exit(0); });
