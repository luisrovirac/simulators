"""Infraestructura común de los módulos de plataforma (OpenShift, GitOps/secretos, IaC).

Sin tocar los ficheros de otros módulos, aquí se registran por extensión:
  * kinds/CRDs nuevos en el modelo de k8s (k8s.KINDS) y en la validación de `kubectl apply` (k8s_apply.API_VERSIONS);
  * columnas de `kubectl get` para esos kinds (envolviendo kubectl.columns);
  * "controladores" que se ejecutan en cada reconciliación del clúster (envolviendo k8s.side_effects);
  * imágenes públicas adicionales (k8s.PUBLIC_IMAGES);
  * migración perezosa del mundo del usuario (repos/objetos nuevos) al abrir sesión y tras reset-world.
"""
from .. import k8s, k8s_apply

COLUMNS = {}        # Kind -> fn(obj, wide) -> (headers, row)
CONTROLLERS = []    # fn(store, cluster)
WORLD_EXTRAS = []   # fn(conn, uid, username)
CRD_GATES = []      # fn(store, cluster, kind) -> None | motivo (el CRD no existe en ese clúster)
_installed = {"done": False}


def register_kind(kind, namespaced, api, plural, *aliases, versions=None, columns=None):
    if plural not in k8s.KINDS:
        k8s._k(kind, namespaced, api, plural, *aliases)
    else:
        for a in aliases:
            k8s.KINDS.setdefault(a, k8s.KINDS[plural])
    if kind not in k8s_apply.API_VERSIONS:
        k8s_apply.API_VERSIONS[kind] = list(versions or [api])
    if columns:
        COLUMNS[kind] = columns


def add_images(images):
    for repo, tags in images.items():
        cur = k8s.PUBLIC_IMAGES.setdefault(repo, [])
        for t in tags:
            if t not in cur:
                cur.append(t)


def controller(fn):
    CONTROLLERS.append(fn)
    return fn


def world_extra(fn):
    WORLD_EXTRAS.append(fn)
    return fn


def run_world_extras(conn, uid, username):
    began = False
    if not conn.in_transaction:
        conn.execute("BEGIN")
        began = True
    try:
        for fn in WORLD_EXTRAS:
            fn(conn, uid, username)
        if began:
            conn.execute("COMMIT")
    except Exception:
        if began:
            conn.execute("ROLLBACK")
        raise


def node_roles(node):
    labels = node.get("metadata", {}).get("labels") or {}
    roles = sorted(k.split("/", 1)[1] for k in labels if k.startswith("node-role.kubernetes.io/") and k.split("/", 1)[1])
    return ",".join(roles) or "<none>"


def install():
    if _installed["done"]:
        return
    _installed["done"] = True
    from . import kubectl as kc
    from .. import session as session_mod, seed as seed_mod

    orig_columns = kc.columns

    def columns(kind, o, wide, store=None, cluster=None):
        if kind in COLUMNS:
            return COLUMNS[kind](o, wide)
        h, r = orig_columns(kind, o, wide, store, cluster)
        if kind == "Node" and len(r) > 2 and h[2] == "ROLES":
            r[2] = node_roles(o)
        return h, r
    kc.columns = columns

    def gate(store, cluster, kind):
        for fn in CRD_GATES:
            why = fn(store, cluster, kind)
            if why:
                return why
        return None

    orig_list, orig_get = kc.list_objs, kc.get_obj

    def list_objs(sess, cluster, kind, ns, all_ns):
        if gate(sess.store, cluster, kind):
            from ..util import Fail
            raise Fail(f'error: the server doesn\'t have a resource type "{k8s.resolve_kind(kind)[3]}"')
        return orig_list(sess, cluster, kind, ns, all_ns)

    def get_obj(sess, cluster, kind, name, ns):
        if gate(sess.store, cluster, kind):
            from ..util import Fail
            raise Fail(f'error: the server doesn\'t have a resource type "{k8s.resolve_kind(kind)[3]}"')
        return orig_get(sess, cluster, kind, name, ns)
    kc.list_objs, kc.get_obj = list_objs, get_obj

    orig_apply = k8s_apply.apply_object

    def apply_object(store, cluster, obj, default_ns, src="STDIN", mode="apply", dry_run=None, record=None):
        kind = obj.get("kind")
        why = gate(store, cluster, kind) if kind else None
        if why:
            from ..util import Fail
            raise Fail(f'error: resource mapping not found for name: "{(obj.get("metadata") or {}).get("name")}" namespace: "" from "{src}": '
                       f'no matches for kind "{kind}" in version "{obj.get("apiVersion")}"\nensure CRDs are installed first ({why})')
        return orig_apply(store, cluster, obj, default_ns, src, mode, dry_run, record)
    k8s_apply.apply_object = apply_object

    orig_side = k8s.side_effects

    def side_effects(store, cluster):
        orig_side(store, cluster)
        for fn in CONTROLLERS:
            fn(store, cluster)
    k8s.side_effects = side_effects

    orig_init = session_mod.Session.__init__

    def init(self, conn, user):
        orig_init(self, conn, user)
        try:
            run_world_extras(conn, self.uid, self.username)
        except Exception:  # una migración fallida no debe impedir entrar
            import os
            if os.environ.get("SIMPODS_DEBUG"):
                raise
    session_mod.Session.__init__ = init

    orig_seed = seed_mod.seed_world

    def seed_world(conn, user):
        orig_seed(conn, user)
        run_world_extras(conn, user["id"], user["username"])
    seed_mod.seed_world = seed_world


# ------------------------------------------------------------------ utilidades compartidas
def cond(o, ctype):
    for c_ in (o.get("status") or {}).get("conditions") or []:
        if c_.get("type") == ctype:
            return c_.get("status")
    return None


def set_cond(o, ctype, status, reason="", message=""):
    from ..util import now_iso
    conds = o.setdefault("status", {}).setdefault("conditions", [])
    for c_ in conds:
        if c_["type"] == ctype:
            if c_.get("status") != status:
                c_["lastTransitionTime"] = now_iso()
            c_.update(status=status, reason=reason, message=message)
            return
    conds.append({"type": ctype, "status": status, "reason": reason, "message": message, "lastTransitionTime": now_iso()})
