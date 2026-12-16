// Base de datos única de la plataforma (SQLite, un solo fichero).
// Cada módulo usa sus propias tablas con prefijo:
//   users, user_prefs              -> núcleo (login común)
//   az_*                           -> simulador de Azure        (modules/azure/lib/db.js)
//   gcp_*                          -> simulador de Google Cloud  (modules/gcp/api.mjs)
//   cmd_*                          -> terminal DevOps/SRE        (modules/commands/simulador/db.py)
//   test_*                         -> tests de entrevista        (este fichero)
// Todas las filas de los módulos llevan el id del usuario (user_id / tenant_id), así cada
// usuario tiene su propio mundo y su actividad queda registrada por separado.
import Database from 'better-sqlite3';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
export const DB_PATH = path.resolve(process.env.SIM_DB || path.join(ROOT, 'data', 'simuladores.db'));
process.env.SIM_DB = DB_PATH; // lo leen el módulo Azure (Next) y el puente Python

const CORE_SCHEMA = `
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  cmd_role TEXT NOT NULL DEFAULT 'sre',
  created_at TEXT NOT NULL,
  last_login TEXT
);
CREATE TABLE IF NOT EXISTS user_prefs (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  value TEXT,
  PRIMARY KEY (user_id, key)
);
CREATE TABLE IF NOT EXISTS platform_settings (key TEXT PRIMARY KEY, value TEXT);

-- Tests de entrevista
CREATE TABLE IF NOT EXISTS test_state (
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  sesiones TEXT NOT NULL DEFAULT '{}',
  ajustes TEXT NOT NULL DEFAULT '{}',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS test_attempts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  test_id TEXT NOT NULL,
  subset TEXT,
  pct INTEGER NOT NULL,
  puntos REAL NOT NULL,
  max INTEGER NOT NULL,
  tiempo INTEGER NOT NULL DEFAULT 0,
  ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_test_attempts_user ON test_attempts(user_id, test_id, id);
`;

let db = null;

export function getDb() {
  if (db) return db;
  fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
  db = new Database(DB_PATH);
  db.pragma('journal_mode = WAL');
  db.pragma('foreign_keys = ON');
  db.pragma('busy_timeout = 5000');
  db.exec(CORE_SCHEMA);
  return db;
}

export const nowIso = () => new Date().toISOString();

export function tableExists(name) {
  return !!getDb().prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?").get(name);
}

export function getPlatformSetting(key, fallback = null) {
  const r = getDb().prepare('SELECT value FROM platform_settings WHERE key=?').get(key);
  return r ? r.value : fallback;
}
export function setPlatformSetting(key, value) {
  getDb().prepare('INSERT INTO platform_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value').run(key, value);
}

export function getPref(uid, key, fallback = null) {
  const r = getDb().prepare('SELECT value FROM user_prefs WHERE user_id=? AND key=?').get(uid, key);
  return r ? JSON.parse(r.value) : fallback;
}
export function setPref(uid, key, value) {
  getDb().prepare('INSERT INTO user_prefs(user_id,key,value) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value')
    .run(uid, key, JSON.stringify(value));
}
