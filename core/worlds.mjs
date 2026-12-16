// Mundos "desplegados" (entorno de la empresa Tienda ya montado) de cada usuario.
//
// Azure, Google Cloud y el terminal guardan sus datos con el id del usuario (tenant_id / user_id), y Google Cloud
// y el terminal tienen claves foráneas a users(id). Para que cada usuario tenga, además de su mundo normal, un
// segundo mundo con la empresa ya desplegada, se crea un usuario "sombra" por usuario real:
//   - username '~tienda~<id>' (no cumple USERNAME_RE: nadie puede registrarlo) y password_hash '!' (no se puede
//     iniciar sesión con él);
//   - su id es el tenant de "Azure desplegado" y el user_id de "Google Cloud desplegado".
// El terminal de Comandos ya simula la empresa Tienda (aks-dev/pre/prod, gke-dev/pre/prod) en el mundo del usuario
// real; tras cada comando se sincroniza con estos dos mundos (modules/commands/simulador/portal_sync.py).
import { getDb, nowIso, getPref, setPref } from './db.mjs';

export const WORLD_TIENDA = 'tienda';
const shadowName = (uid) => `~tienda~${uid}`;

// Id del usuario sombra del mundo desplegado (lo crea la primera vez).
export function tiendaWorldId(user) {
  const db = getDb();
  const cached = getPref(user.id, 'world.tienda', null);
  if (cached && db.prepare('SELECT 1 FROM users WHERE id=? AND username=?').get(cached, shadowName(user.id))) return cached;
  let row = db.prepare('SELECT id FROM users WHERE username=?').get(shadowName(user.id));
  if (!row) {
    const info = db.prepare('INSERT INTO users(username,display_name,password_hash,cmd_role,created_at,last_login) VALUES(?,?,?,?,?,NULL)')
      .run(shadowName(user.id), user.display_name, '!', user.cmd_role || 'sre', nowIso());
    row = { id: Number(info.lastInsertRowid) };
  }
  setPref(user.id, 'world.tienda', row.id);
  return row.id;
}

// Id del usuario sombra si ya existe (sin crearlo).
export function existingTiendaWorldId(user) {
  const row = getDb().prepare('SELECT id FROM users WHERE username=?').get(shadowName(user.id));
  return row ? row.id : null;
}

export function isShadowUsername(username) {
  return String(username || '').startsWith('~');
}
