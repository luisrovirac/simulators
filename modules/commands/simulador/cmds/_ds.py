"""Utilidades comunes para clientes de datastores: localizar el servidor y leer línea a línea."""
from .. import k8s
from ..util import Fail


def locate(sess, host, port, server, err_prefix):
    """Devuelve (cluster, via) donde vive el servidor 'server' (mysql/redis/mongodb/rabbitmq).

    via: 'local' (dentro del pod del servidor), 'svc', 'pod'.
    """
    from .net import connect
    h = sess.host
    if host in (None, "", "localhost", "127.0.0.1", "::1"):
        if h["type"] == "pod":
            if h["pod"].startswith(server):
                p = sess.store.get("Pod", h["pod"], h["ns"], h["cluster"])
                if not p or not k8s.pod_is_ready(p):
                    raise Fail(f"{err_prefix}: el servidor no está listo dentro de este pod")
                return h["cluster"], "local"
            raise Fail(f"{err_prefix}: Connection refused (no hay {server} escuchando en este pod)")
    try:
        t = connect(sess, host or "127.0.0.1", port)
    except Fail as e:
        raise Fail(f"{err_prefix}: {e.msg}", e.rc if e.rc else 1)
    if t["kind"] == "svc":
        name = t["svc"]["metadata"]["name"]
        if not name.startswith(server):
            raise Fail(f"{err_prefix}: protocol mismatch (el Service {name} no es {server})")
        return t["cluster"], "svc"
    if t["kind"] == "pod":
        if not t["pod"]["metadata"]["name"].startswith(server):
            raise Fail(f"{err_prefix}: protocol mismatch (el pod {t['pod']['metadata']['name']} no es {server})")
        return t["cluster"], "pod"
    raise Fail(f"{err_prefix}: Connection refused")


def repl(sess, prompt, handler, cont_prompt=None, terminator=None):
    """Bucle interactivo: handler(stmt) -> str|None; devuelve salida acumulada (vacía en modo interactivo)."""
    buf = []
    while True:
        try:
            line = sess.readline(cont_prompt if buf and cont_prompt else (prompt() if callable(prompt) else prompt))
        except EOFError:
            break
        s = line.strip()
        if not buf and s.lower() in ("exit", "quit", "\\q", "exit;", "quit;", ".exit"):
            break
        if not s and not buf:
            continue
        buf.append(line)
        if terminator and not s.endswith(terminator) and not s.startswith("\\") and s.split()[0].lower() not in ("use", "show", "help"):
            continue
        stmt = "\n".join(buf)
        buf = []
        try:
            out = handler(stmt)
        except Fail as e:
            out = e.msg
        if out:
            print(out.rstrip("\n"))
    return "Bye" if terminator else ""
