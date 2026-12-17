// Restablece datos de la base de datos única.
//   node scripts/reset-db.mjs --all            borra el fichero completo (usuarios incluidos)
//   node scripts/reset-db.mjs --user ana       borra el mundo de "ana" en todos los módulos (conserva la cuenta),
//                                              incluido su mundo desplegado (usuario sombra ~tienda~<id>)
// Con el servidor parado.
import fs from 'node:fs';
import { DB_PATH, getDb, tableExists } from '../core/db.mjs';

const args = process.argv.slice(2);
if (args.includes('--all')) {
  for (const f of [DB_PATH, `${DB_PATH}-wal`, `${DB_PATH}-shm`]) fs.rmSync(f, { force: true });
  console.log('Base de datos eliminada:', DB_PATH, '(se recrea al iniciar el servidor)');
  process.exit(0);
}
const i = args.indexOf('--user');
if (i < 0 || !args[i + 1]) {
  console.log('Uso: node scripts/reset-db.mjs --all | --user <usuario>');
  process.exit(1);
}
const db = getDb();
const u = db.prepare('SELECT id FROM users WHERE username=?').get(args[i + 1]);
if (!u) { console.error('Usuario no encontrado'); process.exit(1); }
const shadow = db.prepare('SELECT id FROM users WHERE username=?').get(`~tienda~${u.id}`);
const ids = shadow ? [u.id, shadow.id] : [u.id];
const tables = db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'az\\_%' ESCAPE '\\' OR name LIKE 'gcp\\_%' ESCAPE '\\' OR name LIKE 'aws\\_%' ESCAPE '\\' OR name LIKE 'cmd\\_%' ESCAPE '\\' OR name LIKE 'test\\_%' ESCAPE '\\')").all().map((r) => r.name);
db.pragma('foreign_keys = OFF');
db.transaction(() => {
  for (const t of tables) {
    const cols = db.prepare(`PRAGMA table_info(${t})`).all().map((c) => c.name);
    const col = cols.includes('user_id') ? 'user_id' : cols.includes('tenant_id') ? 'tenant_id' : null;
    if (col) for (const id of ids) db.prepare(`DELETE FROM ${t} WHERE ${col}=?`).run(id);
  }
  if (tableExists('user_prefs')) for (const id of ids) db.prepare('DELETE FROM user_prefs WHERE user_id=?').run(id);
  if (shadow) db.prepare('DELETE FROM users WHERE id=?').run(shadow.id);
})();
db.pragma('foreign_keys = ON');
console.log(`Datos de "${args[i + 1]}" eliminados en ${tables.length} tablas. Se regenerarán al volver a entrar en cada módulo.`);
