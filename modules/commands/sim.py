#!/usr/bin/env python3
"""Simulador DevOps/SRE en línea de comandos (AKS/GKE, Kustomize, CI/CD, MySQL, MongoDB, Redis, RabbitMQ, Grafana).

Uso:
  python sim.py                         menú de login / registro
  python sim.py --user ana              login directo (pide contraseña)
  python sim.py --user ana -c "kubectl get pods -A"
  python sim.py --user ana --script ejercicios.sh
  python sim.py --register ana --role sre
Variables: SIMPODS_DB (ruta de la BD), SIMPODS_PASSWORD (contraseña no interactiva).
"""
import argparse
import getpass
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from simulador import db
from simulador.cmds import load_all
from simulador.session import Session
from simulador.shell import Shell
from simulador.util import Fail, c

HEREDOC = re.compile(r"<<(-?)\s*(['\"]?)(\w+)\2")


def prompt(sess):
    h = sess.host
    user = "root" if h["type"] != "workstation" else sess.username
    host = {"workstation": "workstation", "node": h.get("node", "node"), "pod": h.get("pod", "pod"),
            "server": h.get("name", "server")}.get(h["type"], "host")
    cwd = sess.cwd
    if h["type"] == "workstation" and cwd.startswith(sess.home):
        cwd = "~" + cwd[len(sess.home):]
    ctx = sess.state.get("current_context") or "-"
    ns = sess.namespace() if ctx != "-" else "-"
    env_col = "red" if "prod" in ctx else "yellow" if "pre" in ctx else "green"
    inc = sess.state.get("active_incident")
    tag = c(f"[{ctx}:{ns}]", env_col) + (c(f" 🚨{inc}", "red") if inc else "")
    sym = "#" if user == "root" else "$"
    return f"{tag} {c(f'{user}@{host}', 'green')}:{c(cwd, 'blue')}{sym} "


def split_heredoc(line, reader):
    """Detecta <<EOF; devuelve (línea_sin_heredoc, texto) leyendo con reader()."""
    m = HEREDOC.search(line)
    if not m:
        return line, None
    strip_tabs, _, tag = m.groups()
    body = []
    while True:
        try:
            l = reader()
        except EOFError:
            break
        if l is None:
            break
        if (l.lstrip("\t") if strip_tabs else l) == tag:
            break
        body.append(l.lstrip("\t") if strip_tabs else l)
    return (line[:m.start()] + line[m.end():]).strip(), "\n".join(body) + "\n"


def run_lines(sh, lines, echo=False):
    it = iter(lines)
    rc = 0

    def reader():
        return next(it)
    for line in it:
        while line.rstrip().endswith("\\"):
            try:
                line = line.rstrip()[:-1] + " " + next(it).strip()
            except StopIteration:
                break
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        cmd, here = split_heredoc(s, reader)
        if echo:
            print(c(f"$ {s}", "gray"))
        if cmd in ("exit", "logout") and sh.sess.host["type"] == "workstation":
            break
        rc = sh.run_line(cmd, heredoc=here)
    return rc


def setup_readline(sess):
    try:
        import readline
    except ImportError:
        return
    from simulador.cmds import COMMANDS
    rows = sess.conn.execute("SELECT command FROM cmd_history WHERE user_id=? ORDER BY id DESC LIMIT 500", (sess.uid,)).fetchall()
    for (cmd,) in reversed(rows):
        readline.add_history(cmd)
    names = sorted(COMMANDS)

    def complete(text, state):
        buf = readline.get_line_buffer()
        opts = [n for n in names if n.startswith(text)] if " " not in buf.lstrip() else []
        return opts[state] if state < len(opts) else None
    readline.set_completer(complete)
    readline.parse_and_bind("tab: complete")


def repl(sess):
    sh = Shell(sess)
    setup_readline(sess)
    print(c(f"\nBienvenido, {sess.username} (rol: {sess.role}). Escribe 'help' para empezar o 'exit' para salir.\n", "bold"))
    while True:
        try:
            line = input(prompt(sess))
        except EOFError:
            print()
            break
        except KeyboardInterrupt:
            print("^C")
            continue
        while line.rstrip().endswith("\\"):
            line = line.rstrip()[:-1] + " " + input("> ")
        s = line.strip()
        if not s:
            continue
        if s in ("exit", "logout", "quit") and sess.host["type"] == "workstation":
            break
        cmd, here = split_heredoc(s, lambda: input("> "))
        sh.run_line(cmd, heredoc=here)
    print("Sesión guardada. ¡Hasta luego!")


def get_password(prompt_txt="Contraseña: "):
    pw = os.environ.get("SIMPODS_PASSWORD")
    if pw is not None:
        return pw
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    return getpass.getpass(prompt_txt)


def menu(conn):
    print(c("=== Simulador DevOps/SRE: AKS · GKE · Kustomize · CI/CD · Datos · Observabilidad ===", "bold"))
    while True:
        users = db.list_users(conn)
        print("\n1) Iniciar sesión\n2) Registrar usuario\n3) Ver usuarios\n4) Salir")
        try:
            op = input("Opción: ").strip()
        except EOFError:
            return None
        if op == "1":
            u = input("Usuario: ").strip()
            try:
                return db.authenticate(conn, u, get_password())
            except Fail as e:
                print(c(e.msg, "red"))
        elif op == "2":
            u = input("Nuevo usuario: ").strip()
            print("Roles: " + "; ".join(f"{k} = {v}" for k, v in db.ROLES.items()))
            role = input("Rol [sre]: ").strip() or "sre"
            pw = get_password("Contraseña (mín. 6): ")
            try:
                db.create_user(conn, u, pw, role)
                print(c(f"Usuario {u} creado. Su mundo se genera en el primer login.", "green"))
            except Fail as e:
                print(c(e.msg, "red"))
        elif op == "3":
            for row in users:
                print(f"  {row[1]:<16} {row[2]:<10} último login: {row[4] or '-'}")
        elif op in ("4", "q", "exit"):
            return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Simulador DevOps/SRE en línea de comandos")
    ap.add_argument("--user", "-u")
    ap.add_argument("--register", metavar="USUARIO")
    ap.add_argument("--role", default="sre", choices=list(db.ROLES))
    ap.add_argument("--script", "-s", help="ejecuta un fichero de comandos (local) línea a línea")
    ap.add_argument("-c", dest="command", help="ejecuta un comando y sale")
    ap.add_argument("--echo", action="store_true", help="muestra cada comando del script")
    ap.add_argument("--db", help="ruta de la base de datos SQLite")
    a = ap.parse_args(argv)
    conn = db.connect(a.db)
    load_all()
    if a.register:
        try:
            db.create_user(conn, a.register, get_password("Contraseña (mín. 6): "), a.role)
        except Fail as e:
            print(c(e.msg, "red"), file=sys.stderr)
            return 1
        print(f"Usuario {a.register} creado.")
        if not a.user:
            return 0
    if a.user:
        try:
            user = db.authenticate(conn, a.user, get_password())
        except Fail as e:
            print(c(e.msg, "red"), file=sys.stderr)
            return 1
    else:
        user = menu(conn)
        if not user:
            return 0
    if not db.load_state(conn, user["id"]):
        print("Generando tu mundo (clústeres, repos, bases de datos)… unos segundos.")
    sess = Session(conn, user)
    if a.command or a.script:
        sess.interactive = False
        sess.input_fn = lambda p="": None  # sin terminal: EOF inmediato
        sh = Shell(sess)
        if a.command:
            return run_lines(sh, a.command.splitlines(), echo=a.echo)
        with open(a.script, encoding="utf-8") as f:
            return run_lines(sh, f.read().splitlines(), echo=a.echo)
    repl(sess)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
