"""Persistencia SQLite del terminal: estado de sesión, recursos, ficheros, historial, progreso.

Usa la base de datos única de la plataforma (variable SIM_DB). Las tablas de este módulo llevan el
prefijo cmd_; los usuarios son los de la plataforma (tabla `users`, con login común) y su rol en el
terminal está en users.cmd_role.
"""
import hashlib
import json
import os
import secrets
import sqlite3

from .util import Fail, now_iso

DEFAULT_DB = os.environ.get("SIM_DB") or os.environ.get("SIMPODS_DB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))), "data", "simuladores.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS cmd_user_state(
  user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cmd_resources(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  cluster TEXT NOT NULL,
  kind TEXT NOT NULL,
  namespace TEXT NOT NULL DEFAULT '',
  name TEXT NOT NULL,
  data TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(user_id, cluster, kind, namespace, name)
);
CREATE INDEX IF NOT EXISTS ix_cmd_res_kind ON cmd_resources(user_id, cluster, kind);
CREATE TABLE IF NOT EXISTS cmd_files(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  host TEXT NOT NULL DEFAULT 'workstation',
  path TEXT NOT NULL,
  is_dir INTEGER NOT NULL DEFAULT 0,
  content TEXT NOT NULL DEFAULT '',
  mode TEXT NOT NULL DEFAULT '644',
  owner TEXT NOT NULL DEFAULT '',
  grp TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  PRIMARY KEY(user_id, host, path)
);
CREATE TABLE IF NOT EXISTS cmd_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  context TEXT,
  namespace TEXT,
  host TEXT,
  command TEXT NOT NULL,
  rc INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cmd_history_user ON cmd_history(user_id, id);
CREATE TABLE IF NOT EXISTS cmd_audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  cluster TEXT,
  action TEXT NOT NULL,
  target TEXT,
  detail TEXT
);
CREATE INDEX IF NOT EXISTS ix_cmd_audit_user ON cmd_audit(user_id, id);
CREATE TABLE IF NOT EXISTS cmd_incidents(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  incident_id TEXT NOT NULL,
  status TEXT NOT NULL,
  started_at TEXT,
  resolved_at TEXT,
  hints_used INTEGER NOT NULL DEFAULT 0,
  rca TEXT,
  score INTEGER,
  PRIMARY KEY(user_id, incident_id)
);
CREATE TABLE IF NOT EXISTS cmd_tasks_done(
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  task_id TEXT NOT NULL,
  done_at TEXT NOT NULL,
  PRIMARY KEY(user_id, task_id)
);
CREATE TABLE IF NOT EXISTS cmd_quiz_results(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  ts TEXT NOT NULL,
  area TEXT,
  question_id TEXT NOT NULL,
  correct INTEGER NOT NULL
);
"""


def connect(path=None):
    path = path or DEFAULT_DB
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(CORE_USERS + SCHEMA)
    return conn


# Tabla de usuarios común (la crea normalmente el servidor Node; se repite aquí por si se usa sim.py solo).
CORE_USERS = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT NOT NULL UNIQUE,
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  cmd_role TEXT NOT NULL DEFAULT 'sre',
  created_at TEXT NOT NULL,
  last_login TEXT
);
"""


def _hash(password, salt=None):
    """Mismo formato que la plataforma Node: 'salt_hex:scrypt_hex' (crypto.scryptSync(pw, salt, 32))."""
    salt = salt or secrets.token_hex(16)
    dk = hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)
    return f"{salt}:{dk.hex()}"


def _verify(password, stored):
    if not stored or ":" not in stored:
        return False
    salt, _ = stored.split(":", 1)
    return secrets.compare_digest(_hash(password, salt), stored)


ROLES = {
    "sre": "Acceso completo a todos los entornos (dev, pre, prod).",
    "developer": "Lectura en todo; escritura sólo en dev y pre (prod de sólo lectura).",
    "viewer": "Sólo lectura en todos los entornos.",
}


def validate_username(username):
    import re
    if not re.fullmatch(r"[a-z][a-z0-9_-]{2,31}", username or ""):
        raise Fail("Usuario inválido: 3-32 caracteres, minúsculas, dígitos, '-' o '_', empezando por letra.")


def create_user(conn, username, password, role="sre"):
    validate_username(username)
    if len(password or "") < 6:
        raise Fail("La contraseña debe tener al menos 6 caracteres.")
    if role not in ROLES:
        raise Fail(f"Rol inválido '{role}'. Opciones: {', '.join(ROLES)}")
    if conn.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
        raise Fail(f"El usuario '{username}' ya existe.")
    cur = conn.execute("INSERT INTO users(username,display_name,password_hash,cmd_role,created_at) VALUES(?,?,?,?,?)",
                       (username, username, _hash(password), role, now_iso()))
    return cur.lastrowid


def authenticate(conn, username, password):
    row = conn.execute("SELECT id,password_hash,cmd_role FROM users WHERE username=?", (username,)).fetchone()
    if not row or not _verify(password, row[1]):
        raise Fail("Usuario o contraseña incorrectos.")
    conn.execute("UPDATE users SET last_login=? WHERE id=?", (now_iso(), row[0]))
    return {"id": row[0], "username": username, "role": row[2]}


def get_user(conn, uid):
    row = conn.execute("SELECT id,username,cmd_role FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        raise Fail(f"Usuario {uid} no encontrado.")
    return {"id": row[0], "username": row[1], "role": row[2]}


def change_password(conn, uid, new_password):
    if len(new_password) < 6:
        raise Fail("passwd: la contraseña debe tener al menos 6 caracteres")
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (_hash(new_password), uid))


def list_users(conn):
    return conn.execute("SELECT id,username,cmd_role,created_at,last_login FROM users ORDER BY id").fetchall()


def load_state(conn, uid):
    row = conn.execute("SELECT state FROM cmd_user_state WHERE user_id=?", (uid,)).fetchone()
    return json.loads(row[0]) if row else None


def save_state(conn, uid, state):
    conn.execute("INSERT INTO cmd_user_state(user_id,state) VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET state=excluded.state",
                 (uid, json.dumps(state)))


def wipe_world(conn, uid):
    for t in ("cmd_resources", "cmd_files", "cmd_user_state", "cmd_incidents"):
        conn.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))


class Store:
    """Acceso a recursos (JSON) de un usuario, por cluster/kind/namespace/name."""

    GLOBAL = "_"

    def __init__(self, conn, uid):
        self.conn = conn
        self.uid = uid

    def get(self, kind, name, ns="", cluster=GLOBAL):
        row = self.conn.execute(
            "SELECT data FROM cmd_resources WHERE user_id=? AND cluster=? AND kind=? AND namespace=? AND name=?",
            (self.uid, cluster, kind, ns or "", name)).fetchone()
        return json.loads(row[0]) if row else None

    def exists(self, kind, name, ns="", cluster=GLOBAL):
        return self.conn.execute(
            "SELECT 1 FROM cmd_resources WHERE user_id=? AND cluster=? AND kind=? AND namespace=? AND name=?",
            (self.uid, cluster, kind, ns or "", name)).fetchone() is not None

    def list(self, kind, ns=None, cluster=GLOBAL):
        q = "SELECT name, namespace, data FROM cmd_resources WHERE user_id=? AND cluster=? AND kind=?"
        params = [self.uid, cluster, kind]
        if ns is not None:
            q += " AND namespace=?"
            params.append(ns)
        q += " ORDER BY namespace, name"
        out = []
        for name, nsv, data in self.conn.execute(q, params).fetchall():
            d = json.loads(data)
            d["_name"], d["_ns"] = name, nsv
            out.append(d)
        return out

    def put(self, kind, name, data, ns="", cluster=GLOBAL):
        data = {k: v for k, v in data.items() if k not in ("_name", "_ns")}
        ts = now_iso()
        self.conn.execute(
            """INSERT INTO cmd_resources(user_id,cluster,kind,namespace,name,data,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?)
               ON CONFLICT(user_id,cluster,kind,namespace,name) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at""",
            (self.uid, cluster, kind, ns or "", name, json.dumps(data), ts, ts))

    def delete(self, kind, name, ns="", cluster=GLOBAL):
        cur = self.conn.execute("DELETE FROM cmd_resources WHERE user_id=? AND cluster=? AND kind=? AND namespace=? AND name=?",
                                (self.uid, cluster, kind, ns or "", name))
        return cur.rowcount > 0

    def delete_ns(self, cluster, ns):
        self.conn.execute("DELETE FROM cmd_resources WHERE user_id=? AND cluster=? AND namespace=?", (self.uid, cluster, ns))

    def audit(self, cluster, action, target, detail=""):
        self.conn.execute("INSERT INTO cmd_audit(user_id,ts,cluster,action,target,detail) VALUES(?,?,?,?,?,?)",
                          (self.uid, now_iso(), cluster, action, target, detail[:500]))
