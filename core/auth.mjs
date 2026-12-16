// Login común de la plataforma: usuarios en la tabla `users` y sesión en una cookie firmada (HMAC).
import crypto from 'node:crypto';
import { getDb, nowIso, getPlatformSetting, setPlatformSetting } from './db.mjs';

export const SESSION_COOKIE = 'sim_session';
const MAX_AGE = 7 * 24 * 60 * 60; // segundos
export const CMD_ROLES = ['sre', 'developer', 'viewer'];
export const USERNAME_RE = /^[a-z][a-z0-9_-]{2,31}$/; // también es el usuario Linux del terminal (/home/<usuario>)

function secret() {
  if (process.env.AUTH_SECRET) return process.env.AUTH_SECRET;
  let s = getPlatformSetting('auth_secret');
  if (!s) { s = crypto.randomBytes(32).toString('hex'); setPlatformSetting('auth_secret', s); }
  return s;
}
const sign = (payload) => crypto.createHmac('sha256', secret()).update(payload).digest('base64url');

// Mismo formato que usa el módulo Python (hashlib.scrypt n=16384 r=8 p=1 dklen=32) para `passwd`.
export function hashPassword(password) {
  const salt = crypto.randomBytes(16).toString('hex');
  return `${salt}:${crypto.scryptSync(String(password), salt, 32).toString('hex')}`;
}
export function verifyPassword(password, stored) {
  if (!stored || !stored.includes(':')) return false;
  const [salt, hash] = stored.split(':');
  const a = crypto.scryptSync(String(password), salt, 32);
  const b = Buffer.from(hash, 'hex');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

export function createToken(userId) {
  const payload = `${userId}|${Date.now() + MAX_AGE * 1000}`;
  return `${Buffer.from(payload).toString('base64url')}.${sign(payload)}`;
}
export function verifyToken(token) {
  if (!token || !token.includes('.')) return null;
  const [enc, sig] = token.split('.');
  let payload;
  try { payload = Buffer.from(enc, 'base64url').toString('utf8'); } catch { return null; }
  const a = Buffer.from(sig || ''), b = Buffer.from(sign(payload));
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;
  const [uid, exp] = payload.split('|');
  if (!uid || Number(exp) < Date.now()) return null;
  return Number(uid);
}

export function parseCookies(header = '') {
  const out = {};
  for (const part of header.split(';')) {
    const i = part.indexOf('=');
    if (i > 0) out[part.slice(0, i).trim()] = decodeURIComponent(part.slice(i + 1).trim());
  }
  return out;
}
export function sessionCookie(token, secure = false) {
  return `${SESSION_COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=${token ? MAX_AGE : 0}${secure ? '; Secure' : ''}`;
}

export function publicUser(u) {
  return u && { id: u.id, username: u.username, displayName: u.display_name, cmdRole: u.cmd_role, createdAt: u.created_at, lastLogin: u.last_login };
}
export function findUser(id) {
  return getDb().prepare('SELECT * FROM users WHERE id=?').get(id) || null;
}
export function userFromRequest(req) {
  const uid = verifyToken(parseCookies(req.headers.cookie)[SESSION_COOKIE]);
  return uid ? findUser(uid) : null;
}

export class AuthError extends Error { constructor(status, code, message) { super(message); this.status = status; this.code = code; } }

export function register({ username, password, displayName, cmdRole }) {
  username = String(username || '').trim().toLowerCase();
  displayName = String(displayName || '').trim().slice(0, 80) || username;
  cmdRole = CMD_ROLES.includes(cmdRole) ? cmdRole : 'sre';
  if (!USERNAME_RE.test(username)) throw new AuthError(400, 'username', 'Usuario inválido: 3-32 caracteres en minúsculas, dígitos, "-" o "_", empezando por letra.');
  if (String(password || '').length < 6) throw new AuthError(400, 'password', 'La contraseña debe tener al menos 6 caracteres.');
  const db = getDb();
  if (db.prepare('SELECT 1 FROM users WHERE username=?').get(username)) throw new AuthError(409, 'exists', `El usuario "${username}" ya existe.`);
  const info = db.prepare('INSERT INTO users(username,display_name,password_hash,cmd_role,created_at,last_login) VALUES(?,?,?,?,?,?)')
    .run(username, displayName, hashPassword(password), cmdRole, nowIso(), nowIso());
  return findUser(Number(info.lastInsertRowid));
}

export function login({ username, password }) {
  const u = getDb().prepare('SELECT * FROM users WHERE username=?').get(String(username || '').trim().toLowerCase());
  if (!u || !verifyPassword(password, u.password_hash)) throw new AuthError(401, 'credentials', 'Usuario o contraseña incorrectos.');
  getDb().prepare('UPDATE users SET last_login=? WHERE id=?').run(nowIso(), u.id);
  return findUser(u.id);
}

export function updateProfile(uid, { displayName, cmdRole, password, currentPassword }) {
  const u = findUser(uid);
  if (!u) throw new AuthError(404, 'notfound', 'Usuario no encontrado.');
  const db = getDb();
  if (displayName !== undefined) {
    const d = String(displayName).trim().slice(0, 80);
    if (d.length < 2) throw new AuthError(400, 'displayName', 'El nombre debe tener al menos 2 caracteres.');
    db.prepare('UPDATE users SET display_name=? WHERE id=?').run(d, uid);
  }
  if (cmdRole !== undefined) {
    if (!CMD_ROLES.includes(cmdRole)) throw new AuthError(400, 'cmdRole', 'Rol no válido.');
    db.prepare('UPDATE users SET cmd_role=? WHERE id=?').run(cmdRole, uid);
  }
  if (password !== undefined) {
    if (!verifyPassword(currentPassword, u.password_hash)) throw new AuthError(400, 'currentPassword', 'La contraseña actual no es correcta.');
    if (String(password).length < 6) throw new AuthError(400, 'password', 'La contraseña debe tener al menos 6 caracteres.');
    db.prepare('UPDATE users SET password_hash=? WHERE id=?').run(hashPassword(password), uid);
  }
  return findUser(uid);
}
