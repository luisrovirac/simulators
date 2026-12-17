"""Sesión de usuario: estado persistente (contexto, namespace, cwd, variables, hosts...)."""
import getpass

from . import k8s
from .db import Store, load_state, save_state
from .util import Fail
from .vfs import VFS

WRITE_VERBS = {"create", "apply", "delete", "edit", "patch", "replace", "scale", "set", "rollout", "label", "annotate",
               "cordon", "uncordon", "drain", "taint", "autoscale", "expose", "run", "exec", "port-forward", "debug", "cp"}


class Session:
    def __init__(self, conn, user):
        self.conn = conn
        self.user = user
        self.uid = user["id"]
        self.username = user["username"]
        self.role = user["role"]
        self.store = Store(conn, self.uid)
        self.state = load_state(conn, self.uid)
        if self.state is None:
            from .seed import seed_world
            seed_world(conn, user)
            self.state = load_state(conn, self.uid)
        else:
            from .seed import migrate_world
            migrate_world(conn, user, self.state)  # mundos antiguos: añade AWS/EKS (perezoso, una sola vez)
        self.input_fn = input
        self.secret_input_fn = getpass.getpass
        self.dirty = set()
        self.ci = None          # dict con variables cuando se ejecuta dentro de un pipeline CI
        self.interactive = True
        self.override_context = None

    # ------------------------------------------------------------ estado
    def save(self):
        save_state(self.conn, self.uid, self.state)

    @property
    def home(self):
        return f"/home/{self.username}"

    @property
    def host(self):
        hs = self.state.get("host_stack") or []
        return hs[-1] if hs else {"type": "workstation"}

    @property
    def cwd(self):
        h = self.host
        if h["type"] == "workstation":
            return self.state.get("cwd", self.home)
        return h.get("cwd", "/")

    @cwd.setter
    def cwd(self, value):
        h = self.host
        if h["type"] == "workstation":
            self.state["cwd"] = value
        else:
            h["cwd"] = value
        self.save()

    def host_key(self):
        h = self.host
        if h["type"] == "workstation":
            return "workstation"
        if h["type"] == "node":
            return f"node:{h['cluster']}/{h['node']}"
        if h["type"] == "server":  # servidores del laboratorio Linux (cmds/rhel.py)
            return f"server:{h['name']}"
        return f"pod:{h['cluster']}/{h['ns']}/{h['pod']}"

    @property
    def vfs(self):
        return VFS(self.conn, self.uid, self.host_key())

    def wvfs(self):
        return VFS(self.conn, self.uid, "workstation")

    def path(self, p):
        home = self.home if self.host["type"] == "workstation" else "/root"
        return VFS.norm(p, self.cwd, home)

    @property
    def env(self):
        return self.state.setdefault("env", {})

    def file_owner(self):
        return self.username if self.host["type"] == "workstation" else "root"

    # ------------------------------------------------------------ kube
    @property
    def context(self):
        if self.override_context:
            return self.override_context
        return self.state.get("current_context")

    def require_context(self, ctx=None):
        ctx = ctx or self.context
        if not ctx:
            raise Fail("error: current-context is not set\nerror: no context exists with the name: \"\"")
        if ctx not in self.state.get("contexts", []):
            raise Fail(f'error: context "{ctx}" does not exist (credenciales no descargadas: usa az aks get-credentials / '
                       f'gcloud container clusters get-credentials / aws eks update-kubeconfig)')
        return ctx

    def namespace(self, ctx=None):
        ctx = ctx or self.context
        return self.state.get("ns_by_ctx", {}).get(ctx) or "default"

    def can_write(self, cluster, verb="patch", resource="resource"):
        env = k8s.cluster_env(cluster)
        if self.role == "viewer" or (self.role == "developer" and env == "prod"):
            raise Fail(f'Error from server (Forbidden): {resource} is forbidden: User "{self.username}" cannot {verb} '
                       f'resource in cluster "{cluster}" (rol {self.role}: '
                       f'{"sólo lectura" if self.role == "viewer" else "prod es de sólo lectura para developers"})')

    def touch(self, cluster):
        self.dirty.add(cluster)

    def flush(self):
        for cluster in list(self.dirty):
            k8s.reconcile(self.store, cluster)
        self.dirty.clear()

    # ------------------------------------------------------------ IO
    def readline(self, prompt=""):
        line = self.input_fn(prompt)
        if line is None:
            raise EOFError
        return line

    def read_secret(self, prompt="Password: "):
        if not self.interactive:
            v = self.input_fn(prompt)
            return "" if v is None else v
        return self.secret_input_fn(prompt)
