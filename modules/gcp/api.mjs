// =====================================================================
//  Simulador de consola Google Cloud - API REST (montada en /api/gcp/*)
//  Base de datos: la única de la plataforma (tablas gcp_*), un mundo por usuario.
//  Adaptado de server.js (proyecto original simuladorGoogleCloude).
// =====================================================================
import { randomUUID } from 'node:crypto';
import { SERVICES, getType, refsTo, fieldVisible, DEFAULT_APIS, helpers as R } from './public/js/registry.js';

const DEFAULT_NAME_RE = '^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$';

const SCHEMA = `
CREATE TABLE IF NOT EXISTS gcp_projects (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  id TEXT NOT NULL, name TEXT NOT NULL, number TEXT NOT NULL, labels TEXT NOT NULL DEFAULT '{}',
  billing_account TEXT, organization TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY (user_id, id)
);
CREATE TABLE IF NOT EXISTS gcp_resources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL,
  project_id TEXT NOT NULL,
  type TEXT NOT NULL, name TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL DEFAULT '{}', status TEXT,
  pending_status TEXT, pending_until INTEGER,
  created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  FOREIGN KEY (user_id, project_id) REFERENCES gcp_projects(user_id, id) ON DELETE CASCADE,
  UNIQUE(user_id, project_id, type, scope, name)
);
CREATE INDEX IF NOT EXISTS ix_gcp_resources_type ON gcp_resources(user_id, project_id, type);
CREATE TABLE IF NOT EXISTS gcp_activity (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  project_id TEXT, ts TEXT NOT NULL, actor TEXT,
  verb TEXT, type TEXT, name TEXT, severity TEXT NOT NULL DEFAULT 'NOTICE', details TEXT
);
CREATE INDEX IF NOT EXISTS ix_gcp_activity ON gcp_activity(user_id, project_id, id);
CREATE TABLE IF NOT EXISTS gcp_settings (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key TEXT NOT NULL, value TEXT,
  PRIMARY KEY (user_id, key)
);
`;

// ---------------------------------------------------------------- Mensajes bilingües
const MSG = {
  notFound: ['Resource not found', 'No se encontró el recurso'],
  projectNotFound: ['Project "{0}" not found', 'No se encontró el proyecto "{0}"'],
  projectExists: ['Project ID "{0}" is already in use', 'El ID de proyecto "{0}" ya está en uso'],
  projectIdInvalid: ['Project ID must be 6 to 30 lowercase letters, digits or hyphens, start with a letter and not end with a hyphen', 'El ID del proyecto debe tener entre 6 y 30 letras minúsculas, dígitos o guiones, comenzar con una letra y no terminar con guion'],
  required: ['"{0}" is required', '"{0}" es obligatorio'],
  nameInvalid: ['Name "{0}" is invalid. It must match {1}', 'El nombre "{0}" no es válido. Debe cumplir {1}'],
  exists: ['A {0} named "{1}" already exists', 'Ya existe un recurso {0} llamado "{1}"'],
  existsGlobal: ['The name "{0}" is not available (names must be globally unique)', 'El nombre "{0}" no está disponible (los nombres deben ser únicos a nivel global)'],
  badOption: ['Invalid value "{1}" for "{0}"', 'Valor no válido "{1}" para "{0}"'],
  badNumber: ['"{0}" must be a number between {1} and {2}', '"{0}" debe ser un número entre {1} y {2}'],
  badPattern: ['"{0}" has an invalid format', '"{0}" tiene un formato no válido'],
  badJson: ['"{0}" must be valid JSON', '"{0}" debe ser un JSON válido'],
  refMissing: ['"{0}": resource "{1}" does not exist', '"{0}": el recurso "{1}" no existe'],
  immutable: ['"{0}" cannot be changed after creation', '"{0}" no se puede cambiar después de la creación'],
  inUse: ['Cannot delete "{0}": it is in use by {1}', 'No se puede eliminar "{0}": está en uso por {1}'],
  protected: ['"{0}" has deletion protection enabled. Disable it first.', '"{0}" tiene habilitada la protección contra eliminación. Deshabilítela primero.'],
  apiDisabled: ['{0} has not been used in project {1} before or it is disabled. Enable it and retry.', '{0} no se ha usado antes en el proyecto {1} o está inhabilitada. Habilítela y vuelva a intentarlo.'],
  badAction: ['Action "{0}" is not valid for status {1}', 'La acción "{0}" no es válida para el estado {1}'],
  unknownType: ['Unknown resource type "{0}"', 'Tipo de recurso desconocido "{0}"'],
};
class ApiError extends Error { constructor(status, key, ...args) { super(key); this.status = status; this.key = key; this.args = args; } }
const fmt = (lang, key, args) => { const m = MSG[key] || [key, key]; let s = m[lang === 'es' ? 1 : 0]; args.forEach((a, i) => { s = s.replaceAll(`{${i}}`, a && typeof a === 'object' ? (a[lang] ?? a.en) : a); }); return s; };

const now = () => new Date().toISOString();
const SERVICE_API = Object.fromEntries(SERVICES.map(s => [s.id, s.api]));
const PROJECT_RE = /^[a-z][a-z0-9-]{4,28}[a-z0-9]$/;

function coerce(f, v) {
  if (v === undefined || v === null) return v;
  switch (f.type) {
    case 'number': return v === '' ? '' : Number(v);
    case 'bool': return v === true || v === 'true' || v === 1 || v === '1' || v === 'on';
    case 'list': case 'multi':
      if (Array.isArray(v)) return v.map(x => String(x).trim()).filter(Boolean);
      return String(v).split(/[\n,]/).map(x => x.trim()).filter(Boolean);
    case 'kv':
      if (typeof v === 'object') return v;
      return Object.fromEntries(String(v).split(/[\n,]/).map(x => x.trim()).filter(Boolean).map(p => { const i = p.indexOf('='); return i < 0 ? [p, ''] : [p.slice(0, i).trim(), p.slice(i + 1).trim()]; }));
    default: return String(v);
  }
}
const isEmpty = (v) => v === undefined || v === null || v === '' || (Array.isArray(v) && v.length === 0);
function computeScope(t, data) {
  if (t.scope) return String(t.scope(data) ?? '');
  if (t.parentField) return String(data[t.parentField] ?? '');
  return '';
}

// ---------------------------------------------------------------- Mundo de un usuario
// Todas las operaciones quedan limitadas al usuario `uid`: sus proyectos, recursos, actividad y ajustes.
// variant: 'demo' (proyectos de ejemplo) o 'tienda' (la empresa de la oferta ya desplegada, área "Google Cloud
// desplegado"; uid es entonces el del usuario sombra, ver core/worlds.mjs).
function world(db, uid, defaultEmail, variant = 'demo') {
  const tx = (fn) => db.transaction(fn)();
  const getSetting = (k, def = null) => { const r = db.prepare('SELECT value FROM gcp_settings WHERE user_id=? AND key=?').get(uid, k); return r ? JSON.parse(r.value) : def; };
  const setSetting = (k, v) => db.prepare('INSERT INTO gcp_settings(user_id,key,value) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value').run(uid, k, JSON.stringify(v));
  const actor = () => getSetting('user_email', defaultEmail);

  function settle() {
    db.prepare('UPDATE gcp_resources SET status = pending_status, pending_status = NULL, pending_until = NULL WHERE user_id=? AND pending_until IS NOT NULL AND pending_until <= ?').run(uid, Date.now());
  }
  function rowToRes(r) {
    if (!r) return null;
    return { id: r.id, project_id: r.project_id, type: r.type, name: r.name, scope: r.scope, data: JSON.parse(r.data), status: r.status, transitioning: !!r.pending_status, target_status: r.pending_status, created_by: r.created_by, created_at: r.created_at, updated_at: r.updated_at };
  }
  const projectRow = (p) => ({ ...p, labels: JSON.parse(p.labels || '{}'), user_id: undefined });
  function listProjects() { return db.prepare('SELECT * FROM gcp_projects WHERE user_id=? ORDER BY name').all(uid).map(projectRow); }
  function getProject(pid) {
    const p = db.prepare('SELECT * FROM gcp_projects WHERE user_id=? AND id=?').get(uid, pid);
    if (!p) throw new ApiError(404, 'projectNotFound', pid);
    return projectRow(p);
  }
  function log(pid, verb, type, name, details = {}, severity = 'NOTICE') {
    db.prepare('INSERT INTO gcp_activity(user_id, project_id, ts, actor, verb, type, name, severity, details) VALUES(?,?,?,?,?,?,?,?,?)')
      .run(uid, pid, now(), actor(), verb, type, name, severity, JSON.stringify(details));
  }
  function listResources(pid, type) {
    settle();
    const rows = type
      ? db.prepare('SELECT * FROM gcp_resources WHERE user_id=? AND project_id=? AND type=? ORDER BY name').all(uid, pid, type)
      : db.prepare('SELECT * FROM gcp_resources WHERE user_id=? AND project_id=? ORDER BY type, name').all(uid, pid);
    return rows.map(rowToRes);
  }
  function getResource(pid, id) {
    settle();
    const r = rowToRes(db.prepare('SELECT * FROM gcp_resources WHERE user_id=? AND project_id=? AND id=?').get(uid, pid, Number(id)));
    if (!r) throw new ApiError(404, 'notFound');
    return r;
  }
  function apiEnabled(pid, api) {
    if (!api) return true;
    return !!db.prepare("SELECT 1 FROM gcp_resources WHERE user_id=? AND project_id=? AND type='apis.enabled' AND name=?").get(uid, pid, api);
  }

  function validate(pid, t, name, input, existing) {
    const data = {};
    const src = input || {};
    for (const f of t.fields) {
      let v = coerce(f, src[f.id]);
      if (isEmpty(v) && !existing && f.def !== undefined && f.type !== 'bool' && !(f.type === 'ref' && f.allowNone)) v = Array.isArray(f.def) ? [...f.def] : (typeof f.def === 'object' ? { ...f.def } : f.def);
      if (f.type === 'bool' && v === undefined) v = existing ? !!existing.data[f.id] : !!f.def;
      data[f.id] = v;
    }
    for (const f of t.fields) {
      const label = f.label; // {en, es}: se traduce en fmt()
      let v = data[f.id];
      if (!fieldVisible(f, data)) { if (f.type !== 'bool') data[f.id] = isEmpty(v) ? (f.type === 'list' || f.type === 'multi' ? [] : '') : v; continue; }
      // reqUnless: obligatorio salvo que otro campo tenga valor (p. ej. contraseña root de una réplica de Cloud SQL)
      if (f.req && isEmpty(v) && !(f.reqUnless && !isEmpty(data[f.reqUnless]))) throw new ApiError(400, 'required', label);
      if (isEmpty(v)) { data[f.id] = f.type === 'list' || f.type === 'multi' ? [] : f.type === 'kv' ? {} : ''; continue; }
      if (f.type === 'number') {
        if (Number.isNaN(v) || (f.min !== undefined && v < f.min) || (f.max !== undefined && v > f.max)) throw new ApiError(400, 'badNumber', label, f.min ?? '-∞', f.max ?? '∞');
      }
      if (f.type === 'select' && f.options.length && !f.dynamicOptions && !f.options.includes(v)) throw new ApiError(400, 'badOption', label, v);
      if (f.type === 'multi' && f.options.length && !f.dynamicOptions) for (const x of v) if (!f.options.includes(x)) throw new ApiError(400, 'badOption', label, x);
      if (f.pattern && !new RegExp(f.pattern).test(String(v))) throw new ApiError(400, 'badPattern', label);
      if (f.json) { try { JSON.parse(v); } catch { throw new ApiError(400, 'badJson', label); } }
      if (f.type === 'ref') {
        const exists = db.prepare('SELECT 1 FROM gcp_resources WHERE user_id=? AND project_id=? AND type=? AND name=?').get(uid, pid, f.ref, v);
        if (!exists) throw new ApiError(400, 'refMissing', label, v);
      }
      if (existing && f.imm && JSON.stringify(existing.data[f.id] ?? '') !== JSON.stringify(v ?? '')) throw new ApiError(400, 'immutable', label);
    }
    return data;
  }

  function genName(pid, t, data) {
    if (t.autoName === 'num') {
      const scope = computeScope(t, data);
      const rows = db.prepare('SELECT name FROM gcp_resources WHERE user_id=? AND project_id=? AND type=? AND scope=?').all(uid, pid, t.key, scope);
      return String(rows.reduce((m, r) => Math.max(m, Number(r.name) || 0), 0) + 1);
    }
    if (t.autoName === 'uuid') return randomUUID();
    return R.hex(20);
  }

  // Contexto que reciben los ganchos del registro (analyze, statusFor, apply, spawn): leen otros recursos del proyecto.
  function hookCtx(pid) {
    return {
      project: pid,
      list: (type) => listResources(pid, type),
      get: (type, name) => listResources(pid, type).find((x) => x.name === name) || null,
    };
  }

  function createResource(pid, typeKey, name, input, opts = {}) {
    const t = getType(typeKey);
    if (!t) throw new ApiError(400, 'unknownType', typeKey);
    const project = getProject(pid);
    const svcApi = SERVICE_API[t.service];
    if (!opts.skipApiCheck && svcApi && typeKey !== 'apis.enabled' && !apiEnabled(pid, svcApi)) throw new ApiError(403, 'apiDisabled', svcApi, pid);
    const data = validate(pid, t, name, input, null);
    name = (name ?? '').toString().trim();
    let generated = false;
    if (!name && t.autoName) { name = genName(pid, t, data); generated = true; }
    if (!name) throw new ApiError(400, 'required', t.nameLabel || { en: 'Name', es: 'Nombre' });
    const re = t.namePattern || (t.autoName ? '^[A-Za-z0-9._-]{1,128}$' : DEFAULT_NAME_RE);
    if (!generated && !new RegExp(re).test(name)) throw new ApiError(400, 'nameInvalid', name, re);
    const scope = computeScope(t, data);
    if (t.globalName) {
      // "Global" dentro del mundo del usuario: cada usuario tiene su propia nube simulada.
      if (db.prepare('SELECT 1 FROM gcp_resources WHERE user_id=? AND type=? AND name=?').get(uid, typeKey, name)) throw new ApiError(409, 'existsGlobal', name);
    } else if (db.prepare('SELECT 1 FROM gcp_resources WHERE user_id=? AND project_id=? AND type=? AND scope=? AND name=?').get(uid, pid, typeKey, scope, name)) {
      throw new ApiError(409, 'exists', t.singular, name);
    }
    if (t.auto) { const extra = t.auto({ ...data, __name: name }, { project: pid, projectNumber: project.number }) || {}; Object.assign(data, extra); }
    // analyze: cálculo que necesita leer otros recursos (p. ej. pruebas de conectividad contra las reglas de firewall)
    if (t.analyze) Object.assign(data, t.analyze({ ...data, __name: name }, hookCtx(pid)) || {});
    if (t.actions.some(a => a.inc)) for (const a of t.actions) if (a.inc) data[a.inc] = data[a.inc] ?? (a.inc === 'version' ? 1 : 0);
    const st = t.status;
    const ts = now();
    // statusFor: estado final dinámico (p. ej. un rollout a un destino con aprobación queda PENDING_APPROVAL)
    const dyn = st && t.statusFor ? t.statusFor({ ...data, __name: name }, hookCtx(pid)) : null;
    const finalSt = dyn || (st ? st.initial : null);
    const status = st ? (st.via ? st.via : finalSt) : null;
    const pending = st && st.via ? finalSt : null;
    const until = pending ? Date.now() + (st.delay || 3500) : null;
    const info = db.prepare('INSERT INTO gcp_resources(user_id,project_id,type,name,scope,data,status,pending_status,pending_until,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)')
      .run(uid, pid, typeKey, name, scope, JSON.stringify(data), status, pending, until, actor(), ts, ts);
    log(pid, 'create', typeKey, name, { scope });
    const id = Number(info.lastInsertRowid);
    if (t.spawnOnCreate) for (const s of t.spawnOnCreate({ ...data, __name: name }, hookCtx(pid))) {
      try { createResource(pid, s.type, s.name, s.data, { skipApiCheck: true }); } catch { /* ignorar duplicados */ }
    }
    return getResource(pid, id);
  }

  function updateResource(pid, id, input) {
    const existing = getResource(pid, id);
    const t = getType(existing.type);
    const merged = { ...existing.data, ...(input || {}) };
    const data = validate(pid, t, existing.name, merged, existing);
    for (const o of t.outputs) if (existing.data[o.id] !== undefined) data[o.id] = existing.data[o.id];
    for (const a of t.actions) if (a.inc && existing.data[a.inc] !== undefined) data[a.inc] = existing.data[a.inc];
    db.prepare('UPDATE gcp_resources SET data=?, scope=?, updated_at=? WHERE user_id=? AND id=?').run(JSON.stringify(data), computeScope(t, data), now(), uid, existing.id);
    log(pid, 'update', existing.type, existing.name, { changed: Object.keys(input || {}).filter(k => JSON.stringify(input[k]) !== JSON.stringify(existing.data[k])) });
    return getResource(pid, id);
  }

  function deleteResource(pid, id, depth = 0) {
    const r = getResource(pid, id);
    const t = getType(r.type);
    if (t.protect && r.data[t.protect] && depth === 0) throw new ApiError(400, 'protected', r.name);
    const deps = [];
    for (const { type: ct, field } of refsTo(r.type)) {
      const children = listResources(pid, ct.key).filter(c => {
        const v = c.data[field.id];
        return Array.isArray(v) ? v.includes(r.name) : v === r.name;
      });
      for (const c of children) deps.push({ c, ct, field });
    }
    const blocking = deps.filter(d => (d.field.onDelete || 'restrict') === 'restrict');
    if (blocking.length) {
      const desc = (l) => blocking.slice(0, 5).map(d => `${d.ct.singular[l]} "${d.c.name}"`).join(', ');
      throw new ApiError(409, 'inUse', r.name, { en: desc('en'), es: desc('es') });
    }
    for (const d of deps) {
      if (d.field.onDelete === 'cascade') deleteResource(pid, d.c.id, depth + 1);
      else if (d.field.onDelete === 'null') {
        const nd = { ...d.c.data, [d.field.id]: Array.isArray(d.c.data[d.field.id]) ? d.c.data[d.field.id].filter(x => x !== r.name) : '' };
        db.prepare('UPDATE gcp_resources SET data=?, updated_at=? WHERE user_id=? AND id=?').run(JSON.stringify(nd), now(), uid, d.c.id);
      }
    }
    db.prepare('DELETE FROM gcp_resources WHERE user_id=? AND id=?').run(uid, r.id);
    log(pid, 'delete', r.type, r.name, { cascade: depth > 0 });
    return { deleted: true, id: r.id, name: r.name };
  }

  function runAction(pid, id, actionId) {
    const r = getResource(pid, id);
    const t = getType(r.type);
    const a = t.actions.find(x => x.id === actionId);
    if (!a) throw new ApiError(400, 'badAction', actionId, r.status);
    if (a.from && !a.from.includes(r.status)) throw new ApiError(400, 'badAction', actionId, r.status || '-');
    const ctx = hookCtx(pid);
    const data = { ...r.data, ...(a.set || {}) };
    if (a.inc) data[a.inc] = (Number(data[a.inc]) || 0) + 1;
    // apply: cambios calculados (p. ej. subir a la siguiente versión de GKE); reanalyze: repetir el análisis del tipo
    if (a.apply) Object.assign(data, a.apply({ ...data, __name: r.name }, ctx) || {});
    if (a.reanalyze && t.analyze) Object.assign(data, t.analyze({ ...data, __name: r.name }, ctx) || {});
    let to = a.to;
    if (a.reanalyze && t.statusFor) to = t.statusFor({ ...data, __name: r.name }, ctx) || to;
    let status = r.status, pending = null, until = null;
    if (to) {
      if (a.via) { status = a.via; pending = to; until = Date.now() + (a.delay || 3000); } else status = to;
    }
    db.prepare('UPDATE gcp_resources SET data=?, status=?, pending_status=?, pending_until=?, updated_at=? WHERE user_id=? AND id=?').run(JSON.stringify(data), status, pending, until, now(), uid, r.id);
    log(pid, actionId, r.type, r.name, {});
    let spawned = null;
    if (a.spawn) { const s = a.spawn({ ...r, data }, ctx); if (s) spawned = createResource(pid, s.type, s.name, s.data, { skipApiCheck: true }); }
    return { resource: getResource(pid, id), spawned };
  }

  // ---------------------------------------------------------------- Proyectos
  function createProject({ id, name, labels, organization }) {
    id = (id || '').trim();
    if (!PROJECT_RE.test(id)) throw new ApiError(400, 'projectIdInvalid');
    if (db.prepare('SELECT 1 FROM gcp_projects WHERE user_id=? AND id=?').get(uid, id)) throw new ApiError(409, 'projectExists', id);
    const ts = now();
    const number = String(R.int(100000000000, 999999999999));
    tx(() => {
      db.prepare('INSERT INTO gcp_projects(user_id,id,name,number,labels,billing_account,organization,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?)')
        .run(uid, id, (name || id).trim(), number, JSON.stringify(labels || {}), '01A2B3-C4D5E6-F7G8H9', organization || 'No organization', ts, ts);
      log(id, 'create', 'project', id, {});
      for (const api of DEFAULT_APIS) createResource(id, 'apis.enabled', api, {}, { skipApiCheck: true });
      db.prepare("UPDATE gcp_resources SET status='ENABLED', pending_status=NULL, pending_until=NULL WHERE user_id=? AND project_id=?").run(uid, id);
      createResource(id, 'iam.policy', actor(), { principal_type: 'user', roles: ['roles/owner'] }, { skipApiCheck: true });
    });
    return getProject(id);
  }
  function seedDefaultNetwork(pid) {
    createResource(pid, 'vpc.networks', 'default', { subnet_mode: 'auto', routing_mode: 'REGIONAL', mtu: '1460', description: 'Default network for the project' }, { skipApiCheck: true });
    const rules = [
      ['default-allow-icmp', { protocols_ports: ['icmp'], source_ranges: ['0.0.0.0/0'], priority: 65534 }],
      ['default-allow-internal', { protocols_ports: ['tcp:0-65535', 'udp:0-65535', 'icmp'], source_ranges: ['10.128.0.0/9'], priority: 65534 }],
      ['default-allow-rdp', { protocols_ports: ['tcp:3389'], source_ranges: ['0.0.0.0/0'], priority: 65534 }],
      ['default-allow-ssh', { protocols_ports: ['tcp:22'], source_ranges: ['0.0.0.0/0'], priority: 65534 }],
    ];
    for (const [n, d] of rules) createResource(pid, 'vpc.firewall', n, { network: 'default', direction: 'INGRESS', action: 'allow', ...d, description: `Allow ${n.replace('default-allow-', '')} from anywhere` }, { skipApiCheck: true });
  }

  // Datos iniciales del usuario (la primera vez que entra al módulo o tras "restablecer").
  function seed() {
    if (getSetting('seeded')) return;
    if (variant === 'tienda') return seedTienda();
    tx(() => {
      setSetting('lang', 'es');
      setSetting('user_email', defaultEmail);
      setSetting('pinned', ['compute', 'storage', 'sql', 'run', 'bigquery', 'iam']);
      const p = createProject({ id: 'my-first-project-42', name: 'My First Project' });
      setSetting('current_project', p.id);
      for (const api of ['compute.googleapis.com']) createResource(p.id, 'apis.enabled', api, {}, { skipApiCheck: true });
      seedDefaultNetwork(p.id);
      createResource(p.id, 'storage.buckets', `${p.id}-assets`, { location_type: 'Multi-region', location: 'US', storage_class: 'STANDARD' });
      createResource(p.id, 'storage.objects', 'welcome.txt', { bucket: `${p.id}-assets`, content_type: 'text/plain', size_kb: 1, content: 'Bienvenido al simulador de Google Cloud / Welcome to the Google Cloud simulator' });
      createResource(p.id, 'compute.instances', 'instance-1', { zone: 'us-central1-a', machine_type: 'e2-medium', image: 'debian-12-bookworm' });
      createResource(p.id, 'bigquery.datasets', 'analytics', { location: 'US', description: 'Sample dataset' });
      db.prepare('UPDATE gcp_resources SET status=pending_status, pending_status=NULL, pending_until=NULL WHERE user_id=? AND pending_status IS NOT NULL').run(uid);
      createProject({ id: 'sandbox-project-2026', name: 'Sandbox' });
      setSetting('seeded', now());
    });
  }
  // La empresa Tienda ya desplegada en Google Cloud, con los mismos nombres que el terminal de Comandos:
  // proyectos tienda-<entorno> y clústeres gke-<entorno> (europe-west1) con microservicios Go, RabbitMQ y MongoDB.
  // El terminal se sincroniza con este mundo (nodos, versión y cargas de trabajo de cada GKE).
  function seedTienda() {
    const ENVS = ['dev', 'pre', 'prod'];
    const local = String(defaultEmail).split('@')[0];
    const team = { lucia: 'lucia@tienda.example.com', pablo: 'pablo@tienda.example.com', sara: 'sara@tienda.example.com' };
    tx(() => {
      setSetting('lang', 'es');
      setSetting('user_email', `${local}@tienda.example.com`);
      setSetting('pinned', ['gke', 'artifacts', 'secrets', 'monitoring', 'vpc', 'iam']);
      const C = (pid, type, name, data) => createResource(pid, type, name, data, { skipApiCheck: true });
      ENVS.forEach((e, i) => {
        const pid = `tienda-${e}`;
        createProject({ id: pid, name: `Tienda ${e}`, labels: { proyecto: 'tienda', entorno: e } });
        for (const api of ['compute.googleapis.com', 'container.googleapis.com', 'artifactregistry.googleapis.com', 'cloudbuild.googleapis.com', 'secretmanager.googleapis.com', 'pubsub.googleapis.com', 'gkebackup.googleapis.com', 'cloudkms.googleapis.com', 'networkmanagement.googleapis.com'])
          C(pid, 'apis.enabled', api, {});
        if (e === 'prod') for (const api of ['clouddeploy.googleapis.com', 'backupdr.googleapis.com', 'certificatemanager.googleapis.com']) C(pid, 'apis.enabled', api, {});
        // Red
        const net = `vpc-tienda-${e}`;
        C(pid, 'vpc.networks', net, { subnet_mode: 'custom', routing_mode: 'REGIONAL', mtu: '1460', description: `Red de la plataforma Tienda (${e})` });
        C(pid, 'vpc.subnets', `snet-gke-${e}`, { network: net, region: 'europe-west1', ip_range: `10.${50 + i * 10}.0.0/20`, private_google_access: true, flow_logs: e === 'prod' });
        C(pid, 'vpc.firewall', `${net}-allow-internal`, { network: net, direction: 'INGRESS', action: 'allow', priority: 1000, source_ranges: [`10.${50 + i * 10}.0.0/16`], protocols_ports: ['tcp:0-65535', 'udp:0-65535', 'icmp'], description: 'Tráfico interno de la VPC' });
        C(pid, 'vpc.firewall', `${net}-allow-health-checks`, { network: net, direction: 'INGRESS', action: 'allow', priority: 1000, source_ranges: ['130.211.0.0/22', '35.191.0.0/16'], protocols_ports: ['tcp:80', 'tcp:443', 'tcp:10256'], description: 'Comprobaciones de estado del balanceador' });
        C(pid, 'vpc.firewall', `${net}-allow-ssh-iap`, { network: net, direction: 'INGRESS', action: 'allow', priority: 1000, source_ranges: ['35.235.240.0/20'], protocols_ports: ['tcp:22'], description: 'SSH solo a través de IAP' });
        // Clúster GKE y lo que corre dentro (lo mismo que ve kubectl en el terminal)
        const cl = `gke-${e}`;
        C(pid, 'gke.clusters', cl, { mode: 'Standard', location: 'europe-west1', release_channel: 'regular', version: '1.29.6-gke.1038000', num_nodes: 3, machine_type: 'e2-standard-4', network: net, private_cluster: e === 'prod', workload_identity: true, labels: { proyecto: 'tienda', entorno: e } });
        // Grupo de nodos que respalda al clúster (el terminal sincroniza el total de nodos en el propio clúster)
        C(pid, 'gke.nodepools', 'default-pool', { cluster: cl, machine_type: 'e2-standard-4', num_nodes: 3, node_version: '1.29.6-gke.1038000', autoscaling: e === 'prod', min_nodes: 3, max_nodes: 6, upgrade_strategy: 'SURGE', max_surge: 1 });
        C(pid, 'gke.storageclasses', 'standard-rwo', { cluster: cl, provisioner: 'pd.csi.storage.gke.io', disk_type: 'pd-balanced', reclaim_policy: 'Delete', default_class: true });
        C(pid, 'gke.pvcs', 'data-mongodb-0', { cluster: cl, namespace: 'data', storage_class: 'standard-rwo', access_mode: 'ReadWriteOnce', size_gi: e === 'prod' ? 50 : 20, used_by: 'StatefulSet/mongodb' });
        C(pid, 'gke.pvcs', 'data-rabbitmq-0', { cluster: cl, namespace: 'data', storage_class: 'standard-rwo', access_mode: 'ReadWriteOnce', size_gi: 10, used_by: 'StatefulSet/rabbitmq' });
        C(pid, 'gke.netpolicies', 'data-allow-microservices', { cluster: cl, namespace: 'data', pod_selector: '', policy_types: ['Ingress'], ingress_from: ['namespaceSelector: kubernetes.io/metadata.name=microservices'], ports: ['TCP:27017', 'TCP:5672'] });
        C(pid, 'gke.podmonitorings', 'go-services', { cluster: cl, namespace: 'microservices', kind: 'PodMonitoring', selector: 'tier=backend', port: 'metrics', path: '/metrics', interval: '30s' });
        C(pid, 'kms.keyrings', `kr-tienda-${e}`, { location: 'europe-west1' });
        C(pid, 'kms.keys', `cmek-tienda-${e}`, { keyring: `kr-tienda-${e}`, location: 'europe-west1', protection_level: e === 'prod' ? 'HSM' : 'SOFTWARE', purpose: 'ENCRYPT_DECRYPT', algorithm: 'GOOGLE_SYMMETRIC_ENCRYPTION', rotation_period: '90 days' });
        C(pid, 'gkebackup.plans', `bp-${cl}-diario`, { cluster: cl, region: 'europe-west1', scope: 'Selected namespaces', namespaces: ['microservices', 'data'], include_volume_data: true, include_secrets: true, cron_schedule: '0 3 * * *', retain_days: e === 'prod' ? 30 : 7 });
        if (e === 'prod') C(pid, 'gkebackup.backups', 'nightly-latest', { backup_plan: `bp-${cl}-diario`, manual: false });
        C(pid, 'compute.resourcepolicies', `snap-diario-${e}`, { region: 'europe-west1', policy_type: 'Snapshot schedule', frequency: 'daily', start_time: '02:00', max_retention_days: e === 'prod' ? 14 : 7 });
        const wl = (name, ns, kind, image, replicas) => C(pid, 'gke.workloads', name, { cluster: cl, namespace: ns, kind, image, replicas, env: {}, manifest: '# Sincronizado con el terminal de Comandos (kubectl)' });
        wl('go-orders', 'microservices', 'Deployment', 'registry.tienda.io/go-orders:2.3.1', e === 'prod' ? 3 : 2);
        wl('go-payments', 'microservices', 'Deployment', 'registry.tienda.io/go-payments:2.3.5', e === 'prod' ? 3 : 2);
        wl('rabbitmq', 'data', 'StatefulSet', 'rabbitmq:3.13-management', 1);
        wl('mongodb', 'data', 'StatefulSet', 'mongo:7.0.8', 1);
        const svc = (name, ns, type, sel, port, target) => C(pid, 'gke.services', name, { cluster: cl, namespace: ns, service_type: type, selector: sel, port, target_port: target });
        svc('go-orders', 'microservices', 'ClusterIP', 'app=go-orders', 80, 8080);
        svc('go-payments', 'microservices', 'ClusterIP', 'app=go-payments', 80, 8080);
        svc('rabbitmq', 'data', 'ClusterIP', 'app=rabbitmq', 5672, 5672);
        svc('mongodb', 'data', 'ClusterIP', 'app=mongodb', 27017, 27017);
        svc('orders-gateway', 'microservices', 'Ingress', 'app=go-orders', 443, 8080);
        // Imágenes, secretos e identidades
        C(pid, 'artifacts.repositories', 'tienda', { format: 'Docker', mode: e === 'prod' ? 'Standard' : 'Remote', location: 'europe-west1', immutable_tags: e === 'prod', vulnerability_scanning: true, description: 'Imágenes de los microservicios Go (réplica de registry.tienda.io)' });
        C(pid, 'artifacts.images', 'go-orders', { repository: 'tienda', tags: ['2.3.1', '2.3.0', '2.2.0'], size_mb: 28 });
        C(pid, 'artifacts.images', 'go-payments', { repository: 'tienda', tags: ['2.3.5', '2.3.4'], size_mb: 31 });
        C(pid, 'secrets.secrets', 'rabbitmq-admin-password', { secret_value: '(oculto)', replication: 'automatic', rotation: e === 'prod', rotation_period: '90 days', labels: { entorno: e } });
        C(pid, 'secrets.secrets', 'mongodb-root-password', { secret_value: '(oculto)', replication: 'automatic', rotation: e === 'prod', rotation_period: '90 days', labels: { entorno: e } });
        C(pid, 'secrets.secrets', 'payment-provider-key', { secret_value: '(oculto)', replication: 'user-managed', locations: ['europe-west1'], labels: { entorno: e, pci: 'si' } });
        C(pid, 'iam.serviceaccounts', 'gke-nodes', { display_name: 'Nodos de GKE', description: 'Cuenta mínima para los nodos (logging, monitoring, lectura de imágenes)' });
        C(pid, 'iam.serviceaccounts', 'github-deployer', { display_name: 'Despliegue desde GitHub Actions', description: 'Usada por el workflow ci.yml vía Workload Identity Federation' });
        C(pid, 'iam.wif', 'github-pool', { display_name: 'GitHub Actions', provider: 'GitHub Actions (OIDC)', issuer_uri: 'https://token.actions.githubusercontent.com', attribute_mapping: 'google.subject=assertion.sub,attribute.repository=assertion.repository' });
        C(pid, 'iam.policy', team.lucia, { principal_type: 'user', roles: ['roles/owner'] });
        C(pid, 'iam.policy', team.pablo, { principal_type: 'user', roles: e === 'prod' ? ['roles/viewer', 'roles/container.developer'] : ['roles/editor'] });
        C(pid, 'iam.policy', team.sara, { principal_type: 'user', roles: ['roles/viewer'] });
        C(pid, 'iam.policy', `github-deployer@${pid}.iam.gserviceaccount.com`, { principal_type: 'serviceAccount', roles: ['roles/container.developer', 'roles/artifactregistry.writer'] });
        // Observabilidad y copias
        C(pid, 'monitoring.channels', 'sre-email', { channel_type: 'Email', address: 'sre@tienda.io', enabled: true });
        if (e === 'prod') C(pid, 'monitoring.channels', 'slack-alertas-prod', { channel_type: 'Slack', address: '#alertas-prod', enabled: true });
        C(pid, 'monitoring.alerts', `gke-${e}-nodos-cpu-alta`, { metric: 'VM Instance - CPU utilization', condition: 'Threshold - above', threshold: 80, duration: '10 min', channel: 'sre-email', severity: e === 'prod' ? 'Critical' : 'Warning', documentation: 'Revisa kubectl top nodes y el HPA de go-orders.' });
        C(pid, 'monitoring.alerts', `gke-${e}-nodos-memoria-alta`, { metric: 'VM Instance - Memory utilization', condition: 'Threshold - above', threshold: 85, duration: '5 min', channel: 'sre-email', severity: 'Warning', documentation: 'Posibles OOMKilled: kubectl describe pod / kubectl top pods -A.' });
        C(pid, 'monitoring.dashboards', `tienda-${e}-overview`, { layout: 'Mosaic', widgets: ['CPU utilization', 'Memory utilization', 'Request count', 'Latency p95', 'Error rate'] });
        if (e === 'prod') {
          C(pid, 'monitoring.uptime', 'orders-api-https', { protocol: 'HTTPS', resource_type: 'URL', host: 'orders.tienda.io', path: '/healthz', frequency: '1 minute' });
          C(pid, 'monitoring.slos', 'orders-disponibilidad', { service: 'go-orders', sli: 'Availability', goal: 99.9, period: 'Rolling 28 days' });
          C(pid, 'cloudbuild.triggers', 'go-orders-release', { region: 'global', description: 'Release por tag: build, test, push a Artifact Registry', event: 'Push new tag', repository: 'github.com/tienda/go-orders', branch: '^v.*$', config_path: '/cloudbuild.yaml', service_account: `github-deployer@${pid}.iam.gserviceaccount.com` });
          C(pid, 'logging.sinks', 'auditoria-a-storage', { description: 'Logs de auditoría a largo plazo', destination_type: 'Cloud Storage bucket', destination: `storage.googleapis.com/tienda-${e}-backups`, filter: 'logName:"cloudaudit.googleapis.com"' });
          // Entrega continua: release -> dev -> pre -> prod (prod con aprobación)
          C(pid, 'clouddeploy.pipelines', 'tienda-go', { region: 'europe-west1', stages: ['dev', 'pre', 'prod'], strategy: 'Canary 25% / 50% / 100%', description: 'Microservicios Go de Tienda (skaffold + kustomize)' });
          for (const t of ENVS) C(pid, 'clouddeploy.targets', t, { region: 'europe-west1', runtime: 'GKE', gke_cluster: `projects/tienda-${t}/locations/europe-west1/clusters/gke-${t}`, require_approval: t === 'prod', execution_sa: `github-deployer@${pid}.iam.gserviceaccount.com` });
          C(pid, 'clouddeploy.releases', 'rel-2-3-5', { pipeline: 'tienda-go', region: 'europe-west1', images: { 'go-orders': 'europe-west1-docker.pkg.dev/tienda-prod/tienda/go-orders:2.3.1', 'go-payments': 'europe-west1-docker.pkg.dev/tienda-prod/tienda/go-payments:2.3.5' } });
          // Conectividad híbrida con la oficina / CPD (HA VPN con 2 túneles y BGP)
          C(pid, 'hybrid.routers', 'cr-tienda-prod', { network: net, region: 'europe-west1', asn: 64514, advertise_mode: 'CUSTOM', advertised_groups: ['ALL_SUBNETS'], advertised_ranges: ['199.36.153.4/30'] });
          C(pid, 'netservices.vpn', 'havpn-tienda-prod', { vpn_type: 'High-availability (HA) VPN', network: net, region: 'europe-west1' });
          C(pid, 'hybrid.peergateways', 'cpd-madrid', { redundancy: 'TWO_IPS_REDUNDANCY', interfaces: ['0=203.0.113.10', '1=203.0.113.11'], description: 'Firewalls del CPD de Madrid' });
          for (const i of [0, 1]) {
            C(pid, 'hybrid.vpntunnels', `tunnel-cpd-${i}`, { vpn_gateway: 'havpn-tienda-prod', interface: String(i), peer_external_gateway: 'cpd-madrid', peer_external_gateway_interface: String(i), router: 'cr-tienda-prod', region: 'europe-west1', ike_version: '2', shared_secret: '(oculto)' });
            C(pid, 'hybrid.bgppeers', `bgp-cpd-${i}`, { router: 'cr-tienda-prod', interface: `if-tunnel-${i}`, linked_to: `tunnel-cpd-${i}`, ip_address: `169.254.${i}.1`, peer_ip: `169.254.${i}.2`, peer_asn: 65010 });
          }
          C(pid, 'netservices.dnszones', 'cpd-interno', { dns_name: 'cpd.tienda.local.', visibility: 'private', private_kind: 'Forwarding', private_network: net, forwarding_targets: ['192.168.10.53', '192.168.20.53'], description: 'Reenvío de DNS al CPD' });
          C(pid, 'backupdr.drplans', 'dr-tienda-prod', { strategy: 'Warm standby', primary_region: 'europe-west1', dr_region: 'europe-southwest1', rpo_minutes: 15, rto_minutes: 60, components: ['GKE (Backup for GKE)', 'Cloud Storage (dual/multi-region)', 'Compute Engine (Backup and DR / snapshot schedules)', 'Hybrid connectivity redundancy (2+ tunnels/attachments)'] });
        }
        C(pid, 'storage.buckets', `tienda-${e}-backups`, { location_type: 'Region', location: 'EUROPE-WEST1', storage_class: e === 'prod' ? 'NEARLINE' : 'STANDARD', versioning: true, retention_days: e === 'prod' ? 30 : 0, labels: { entorno: e, datos: 'backups' } });
        C(pid, 'storage.objects', `mongodb/tienda-${e}-latest.archive.gz`, { bucket: `tienda-${e}-backups`, content_type: 'application/json', size_kb: 48213, content: 'mongodump --archive --gzip (CronJob mongodb-backup)' });
        C(pid, 'pubsub.topics', 'order-events', { default_subscription: false, message_retention: '7 days' });
        C(pid, 'pubsub.subscriptions', 'order-events-analytics', { topic: 'order-events', delivery_type: 'Pull', ack_deadline: 30, dead_lettering: false });
      });
      // Todo arranca ya desplegado (sin estados intermedios) y las cargas aparecen como gestionadas por el terminal.
      db.prepare('UPDATE gcp_resources SET status=pending_status, pending_status=NULL, pending_until=NULL WHERE user_id=? AND pending_status IS NOT NULL').run(uid);
      db.prepare("UPDATE gcp_resources SET created_by='kubectl (terminal)' WHERE user_id=? AND type='gke.workloads'").run(uid);
      setSetting('current_project', 'tienda-prod');
      setSetting('variant', 'tienda');
      setSetting('seeded', now());
    });
  }
  function wipe() {
    tx(() => {
      for (const t of ['gcp_activity', 'gcp_resources', 'gcp_projects', 'gcp_settings']) db.prepare(`DELETE FROM ${t} WHERE user_id=?`).run(uid);
    });
  }

  function summary(pid) {
    const all = listResources(pid);
    const counts = {}, cost = {};
    for (const r of all) {
      counts[r.type] = (counts[r.type] || 0) + 1;
      const t = getType(r.type);
      if (t && t.estimate) {
        let c = 0; try { c = Number(t.estimate(r.data)) || 0; } catch { c = 0; }
        if (['TERMINATED', 'STOPPED', 'SUSPENDED'].includes(r.status)) c = c * 0.08; // sólo disco al estar detenido
        cost[t.service] = (cost[t.service] || 0) + c;
      }
    }
    return { counts, cost, enabledApis: all.filter(r => r.type === 'apis.enabled').map(r => r.name), total: all.length };
  }

  return { tx, getSetting, setSetting, actor, settle, rowToRes, listProjects, getProject, log, listResources, getResource, createResource, updateResource, deleteResource, runAction, createProject, seedDefaultNetwork, seed, wipe, summary };
}

// ---------------------------------------------------------------- HTTP
export function initGcp(db) { db.exec(SCHEMA); }

// opts.variant: 'tienda' en el área "Google Cloud desplegado" (/api/gcpd/*, user = usuario sombra).
export async function handleGcpApi(db, req, res, url, user, body, opts = {}) {
  const send = (status, data) => { res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(data)); };
  const lang = req.headers['x-lang'] === 'en' ? 'en' : 'es';
  const parts = url.pathname.split('/').filter(Boolean).slice(2).map(decodeURIComponent); // tras "api/gcp"
  const m = req.method;
  const W = world(db, user.id, `${user.username}@example.com`, opts.variant === 'tienda' ? 'tienda' : 'demo');
  try {
    W.seed();
    if (parts[0] === 'meta' && m === 'GET') {
      return send(200, { settings: { lang: W.getSetting('lang', 'es'), user_email: W.actor(), current_project: W.getSetting('current_project'), pinned: W.getSetting('pinned', []), recent: W.getSetting('recent', []), dark: W.getSetting('dark', true), dismissed_recs: W.getSetting('dismissed_recs', []), calc: W.getSetting('calc', null) }, projects: W.listProjects() });
    }
    if (parts[0] === 'settings' && m === 'PUT') {
      for (const [k, v] of Object.entries(body)) if (['lang', 'user_email', 'current_project', 'pinned', 'recent', 'dark', 'dismissed_recs', 'calc'].includes(k)) W.setSetting(k, v);
      return send(200, { ok: true });
    }
    if (parts[0] === 'reset' && m === 'POST') {
      W.wipe();
      W.seed();
      return send(200, { ok: true });
    }
    if (parts[0] === 'export' && m === 'GET') {
      res.setHeader('Content-Disposition', `attachment; filename="gcp-simulator${opts.variant === 'tienda' ? '-tienda' : ''}-export.json"`);
      return send(200, {
        exported_at: now(), user: user.username,
        projects: W.listProjects(),
        resources: db.prepare('SELECT * FROM gcp_resources WHERE user_id=?').all(user.id),
        activity: db.prepare('SELECT * FROM gcp_activity WHERE user_id=?').all(user.id),
        settings: db.prepare('SELECT key, value FROM gcp_settings WHERE user_id=?').all(user.id),
      });
    }
    if (parts[0] === 'search' && m === 'GET') {
      const q = `%${(url.searchParams.get('q') || '').toLowerCase()}%`;
      const pid = url.searchParams.get('project');
      const rows = db.prepare('SELECT * FROM gcp_resources WHERE user_id=? AND project_id=? AND lower(name) LIKE ? ORDER BY updated_at DESC LIMIT 15').all(user.id, pid, q).map(W.rowToRes);
      return send(200, rows);
    }
    if (parts[0] !== 'projects') throw new ApiError(404, 'notFound');

    if (parts.length === 1) {
      if (m === 'GET') return send(200, W.listProjects());
      if (m === 'POST') {
        const p = W.tx(() => {
          const p = W.createProject(body);
          if (body.default_network !== false) { W.createResource(p.id, 'apis.enabled', 'compute.googleapis.com', {}, { skipApiCheck: true }); W.seedDefaultNetwork(p.id); }
          return p;
        });
        return send(201, p);
      }
    }
    const pid = parts[1];
    if (parts.length === 2) {
      if (m === 'GET') return send(200, W.getProject(pid));
      if (m === 'PUT') {
        W.getProject(pid);
        db.prepare('UPDATE gcp_projects SET name=COALESCE(?,name), labels=COALESCE(?,labels), billing_account=COALESCE(?,billing_account), updated_at=? WHERE user_id=? AND id=?')
          .run(body.name ?? null, body.labels ? JSON.stringify(body.labels) : null, body.billing_account ?? null, now(), user.id, pid);
        W.log(pid, 'update', 'project', pid, {});
        return send(200, W.getProject(pid));
      }
      if (m === 'DELETE') {
        W.getProject(pid);
        W.tx(() => {
          db.prepare('DELETE FROM gcp_resources WHERE user_id=? AND project_id=?').run(user.id, pid);
          db.prepare('DELETE FROM gcp_projects WHERE user_id=? AND id=?').run(user.id, pid);
          // La actividad del proyecto se conserva (historial del usuario) y se registra el cierre.
          W.log(pid, 'delete', 'project', pid, {});
        });
        if (W.getSetting('current_project') === pid) { const other = W.listProjects()[0]; W.setSetting('current_project', other ? other.id : null); }
        return send(200, { deleted: true });
      }
    }
    W.getProject(pid);
    const sub = parts[2];
    if (sub === 'summary' && m === 'GET') return send(200, W.summary(pid));
    if (sub === 'activity' && m === 'GET') {
      const limit = Math.min(Number(url.searchParams.get('limit') || 200), 2000);
      const type = url.searchParams.get('type'), name = url.searchParams.get('name');
      let sql = 'SELECT * FROM gcp_activity WHERE user_id=? AND project_id=?'; const args = [user.id, pid];
      if (type) { sql += ' AND type=?'; args.push(type); }
      if (name) { sql += ' AND name=?'; args.push(name); }
      sql += ' ORDER BY id DESC LIMIT ?'; args.push(limit);
      return send(200, db.prepare(sql).all(...args).map(a => ({ ...a, user_id: undefined, details: JSON.parse(a.details || '{}') })));
    }
    if (sub === 'resources') {
      const rid = parts[3];
      if (!rid) {
        if (m === 'GET') return send(200, W.listResources(pid, url.searchParams.get('type')));
        if (m === 'POST') return send(201, W.tx(() => W.createResource(pid, body.type, body.name, body.data || {})));
      } else if (parts[4] === 'actions' && m === 'POST') {
        return send(200, W.tx(() => W.runAction(pid, rid, parts[5])));
      } else {
        if (m === 'GET') return send(200, W.getResource(pid, rid));
        if (m === 'PUT') return send(200, W.tx(() => W.updateResource(pid, rid, body.data || {})));
        if (m === 'DELETE') return send(200, W.tx(() => W.deleteResource(pid, rid)));
      }
    }
    throw new ApiError(404, 'notFound');
  } catch (e) {
    if (e instanceof ApiError) return send(e.status, { error: { code: e.status, key: e.key, message: fmt(lang, e.key, e.args) } });
    if (String(e.message).includes('UNIQUE')) return send(409, { error: { code: 409, message: lang === 'es' ? 'Ya existe un recurso con ese nombre' : 'A resource with that name already exists' } });
    console.error('[gcp]', e);
    return send(500, { error: { code: 500, message: e.message } });
  }
}
