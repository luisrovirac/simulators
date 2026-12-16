#!/usr/bin/env python3
"""Puente entre la plataforma web y el simulador de comandos.

Proceso de larga duración lanzado por server.mjs. Protocolo: una petición JSON por línea en stdin y una
respuesta JSON por línea en stdout (la salida de los comandos se captura, nunca se escribe en stdout).

  {"id": 1, "op": "info", "uid": 3}                      -> prompt, bienvenida e historial
  {"id": 2, "op": "exec", "uid": 3, "text": "kubectl get pods\\n..."}  -> salida (ANSI), rc y prompt nuevo
  {"id": 3, "op": "forget", "uid": 3}                    -> descarta la sesión en memoria (p. ej. cambió el rol)
  {"id": 4, "op": "sync", "uid": 3, "portal": {...}}      -> sólo sincroniza con los portales desplegados

"portal" (opcional en exec y sync): {"az": tenant, "gcp": user_id, "actor": correo} del mundo desplegado del usuario
(core/worlds.mjs). Antes de ejecutar se traen los cambios hechos en los portales y después se llevan los del
terminal (simulador/portal_sync.py); la respuesta incluye "synced": {"azure": n, "gcp": n, "terminal": n}.

Cada usuario de la plataforma tiene su propio mundo (tablas cmd_* con user_id) en la base de datos única.
"""
import contextlib
import io
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PROTO_OUT = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", newline="\n", line_buffering=True)
PROTO_IN = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8")

from simulador import db, portal_sync  # noqa: E402
from simulador.cmds import load_all  # noqa: E402
from simulador.session import Session  # noqa: E402
from simulador.shell import Shell  # noqa: E402
from simulador.util import Fail, c  # noqa: E402
from sim import prompt, split_heredoc  # noqa: E402

MAX_OUTPUT = 400_000  # caracteres por respuesta

conn = db.connect()
load_all()
sessions = {}  # uid -> (Session, Shell)


def get_session(uid):
    user = db.get_user(conn, uid)
    entry = sessions.get(uid)
    if entry is None:
        sess = Session(conn, user)  # la primera vez genera el mundo del usuario
        sess.interactive = False
        sess.input_fn = lambda p="": None  # sin teclado interactivo: EOF inmediato
        entry = (sess, None)
    sess = entry[0]
    sess.user, sess.username, sess.role = user, user["username"], user["role"]
    return sess


def run_text(sess, text):
    buf = io.StringIO()

    def out(s):
        buf.write(str(s) + "\n")

    def err(s):
        buf.write(c(str(s), "red") + "\n")

    sh = Shell(sess, printer=out, eprinter=err)
    lines = iter(text.replace("\r\n", "\n").split("\n"))
    rc = 0
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        for line in lines:
            while line.rstrip().endswith("\\"):
                try:
                    line = line.rstrip()[:-1] + " " + next(lines).strip()
                except StopIteration:
                    break
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s in ("exit", "logout", "quit") and sess.host["type"] == "workstation":
                out(c("Estás en tu estación de trabajo: para salir del terminal usa el menú lateral.", "gray"))
                continue
            try:
                cmd, here = split_heredoc(s, lambda: next(lines))
            except StopIteration:
                cmd, here = s, None
            rc = sh.run_line(cmd, heredoc=here)
    text_out = buf.getvalue()
    if len(text_out) > MAX_OUTPUT:
        text_out = text_out[:MAX_OUTPUT] + c("\n… (salida truncada)", "yellow") + "\n"
    return text_out, rc


def handle(req):
    op = req.get("op")
    uid = int(req["uid"])
    if op == "forget":
        sessions.pop(uid, None)
        return {"ok": True}
    sess = get_session(uid)
    sessions[uid] = (sess, None)
    if op == "info":
        rows = conn.execute("SELECT command FROM cmd_history WHERE user_id=? ORDER BY id DESC LIMIT 300", (uid,)).fetchall()
        welcome = c(f"Bienvenido, {sess.username} (rol: {sess.role}). Escribe 'help' para empezar.", "bold") + "\n" + \
            c("Tu mundo (clústeres, repos, bases de datos) y tu historial se guardan en la base de datos de la plataforma.", "gray") + "\n"
        return {"prompt": prompt(sess), "welcome": welcome, "history": [r[0] for r in reversed(rows)]}
    portal = req.get("portal") or None
    if op == "exec":
        pulled = portal_sync.sync(sess, portal, "pull")
        out, rc = run_text(sess, req.get("text", ""))
        pushed = portal_sync.sync(sess, portal, "push")
        return {"output": out, "rc": rc, "prompt": prompt(sess), "synced": {**pushed, "terminal": pulled}}
    if op == "sync":
        pulled = portal_sync.sync(sess, portal, "pull")
        pushed = portal_sync.sync(sess, portal, "push")
        return {"synced": {**pushed, "terminal": pulled}}
    if op == "complete":
        from simulador.cmds import COMMANDS
        word = req.get("word", "")
        return {"options": sorted(n for n in COMMANDS if n.startswith(word))[:50]}
    raise ValueError(f"op desconocida: {op}")


def main():
    PROTO_OUT.write(json.dumps({"ready": True}) + "\n")
    for raw in PROTO_IN:
        raw = raw.strip()
        if not raw:
            continue
        rid = None
        try:
            req = json.loads(raw)
            rid = req.get("id")
            res = handle(req)
        except Fail as e:
            res = {"error": e.msg}
        except Exception as e:  # nunca tumbar el puente
            res = {"error": f"{type(e).__name__}: {e}"}
            if os.environ.get("SIMPODS_DEBUG"):
                traceback.print_exc(file=sys.stderr)
        res["id"] = rid
        PROTO_OUT.write(json.dumps(res, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
