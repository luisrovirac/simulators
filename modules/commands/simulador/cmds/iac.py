"""IaC y automatización: terraform (sobre ~/repos/infra-terraform) y ansible/ansible-playbook/ansible-galaxy/
ansible-vault/ansible-lint/ansible-inventory/awx (sobre ~/repos/ansible-ops y los servidores del laboratorio)."""
import base64
import copy
import difflib
import json
import posixpath
import re

from . import command
from . import _platform as P
from . import _hcl as H
from . import _tfengine as E
from .. import gitsim, seed_files
from ..db import Store
from ..util import Fail, Result, parse_flags, table, now_iso, ago_iso, sha
from ..vfs import VFS
from .linux import join

P.install()
A = "IaC y automatización"


# ====================================================================== siembra
@P.world_extra
def _ensure_iac(conn, uid, username):
    store = Store(conn, uid)
    marker = store.get("platform.extras", "iac") or {}
    if marker.get("v", 0) >= 1:
        return
    vfs = VFS(conn, uid)
    home = f"/home/{username}"
    if not vfs.isdir(home):
        return
    from . import _ansible as AN
    vpass = "Ops-" + sha(f"vault{uid}", 10)
    repos = {
        "infra-terraform": (seed_files.INFRA_TF_FILES, ["feat: módulos aks/gke/vpc/eks", "feat: entorno prod en backend remoto", "chore: entorno dev"]),
        "ansible-ops": (dict(seed_files.ANSIBLE_OPS_FILES, **{
            "inventories/lab/group_vars/db/vault.yml": AN.vault_encrypt(f"---\nvault_pg_app_password: Tienda-{sha(f'pg{uid}', 8)}\n", vpass),
            "AAP.md": f"# Ansible Automation Platform (AWX)\n\nURL:        {AN.AAP_HOST}\nUsuario:    {username}\nContraseña: AAP-{sha(f'aap{uid}', 8)}\n\n"
                      "    export CONTROLLER_HOST=" + AN.AAP_HOST + f"\n    export CONTROLLER_USERNAME={username}\n    export CONTROLLER_PASSWORD=AAP-{sha(f'aap{uid}', 8)}\n"
                      "    awx job_templates list -f human\n\nEl proyecto de AAP se sincroniza desde el REMOTO (git push) de ansible-ops:\n"
                      "tras un push ejecuta 'awx projects update 7 --monitor'.\n\n"
                      "    awx job_templates launch 10 --monitor          # Baseline común\n"
                      "    awx jobs stdout <id>                           # salida de un job\n"
                      "    awx job_templates associate 12 --credential vault-ansible\n"
                      "    awx workflow_job_templates launch 20           # Despliegue completo\n\n"
                      "Un job con hosts inalcanzables o tareas fallidas termina en 'failed'.\n"}),
                        ["feat: roles common/nginx/postgresql", "feat: hardening RHEL", "chore: inventario del laboratorio"]),
    }
    for name, (files, msgs) in repos.items():
        path = f"{home}/repos/{name}"
        if vfs.exists(path):
            continue
        for rel, content in files.items():
            vfs.write(f"{path}/{rel}", content, owner=username, make_parents=True)
        gitsim.init_seed_repo(store, vfs, path, msgs, username, f"git@github.com:tienda/{name}.git")
    # contraseña de ansible-vault guardada en Vault (si platops ya sembró el servidor)
    v = store.get("vault.server", "vault")
    if v:
        v["kv"].setdefault("secret/", {})["ansible/vault"] = {"versions": [{"data": {"password": vpass}, "created": ago_iso(86400 * 30), "deleted": None, "destroyed": False}], "cas": 0}
        store.put("vault.server", "vault", v)
    store.put("ansible.meta", "vault", {"password": vpass})
    store.put("awx.user", username, {"password": f"AAP-{sha(f'aap{uid}', 8)}"})
    _seed_prod_state(store, vfs, f"{home}/repos/infra-terraform/envs/prod")
    store.put("platform.extras", "iac", {"v": 1})


PROD_KEY = "sttiendatfstate/tfstate/prod/infra.tfstate"


def _seed_prod_state(store, vfs, root):
    """Estado remoto de prod ya aplicado + deriva manual + RG heredado sin importar + bloqueo huérfano."""
    if store.get("tf.remote", PROD_KEY):
        return
    tree = E.load_tree(vfs, root, check_installed=False)
    ex = E.Expander(tree, {}, {}, "default", root, vfs.read)
    ex.expand_all()
    insts = {}
    for addr, i in ex.instances.items():
        if i["mode"] != "managed" or addr == "azurerm_resource_group.legacy":
            continue
        insts[addr] = i
    applied = {}
    order = _topo(insts)
    for addr in order:
        ex2 = E.Expander(tree, {}, applied, "default", root, vfs.read)
        ex2.expand_all()
        i = ex2.instances[addr]
        attrs = dict(i["config"])
        attrs.update(E.computed_attrs(i["type"], attrs, addr))
        applied[addr] = {"type": i["type"], "name": i["name"], "module": i["module"], "mode": "managed", "index": i["index"], "attrs": attrs,
                         "deps": i["deps"], "x": {"cfg_keys": list(i["cfg_keys"])}}
        store.put("tf.real", attrs["id"], {"type": i["type"], "attrs": copy.deepcopy(attrs)})
    ex3 = E.Expander(tree, {}, applied, "default", root, vfs.read)
    outs = ex3.expand_all()
    st = E.build_state(E.empty_state(), applied, {k: {"value": v, "type": "string", **({"sensitive": True} if s else {})} for k, (v, s, _) in outs.items()})
    st["serial"] = 27
    store.put("tf.remote", PROD_KEY, st)
    # deriva: alguien escaló el pool de usuario y añadió una etiqueta desde el portal
    for addr, i in applied.items():
        if i["type"] == "azurerm_kubernetes_cluster_node_pool":
            r = store.get("tf.real", i["attrs"]["id"])
            r["attrs"]["node_count"] = 5
            r["attrs"]["tags"] = dict(r["attrs"].get("tags") or {}, costcenter="cc-1234")
            store.put("tf.real", i["attrs"]["id"], r)
    legacy = {"name": "rg-tienda-legacy", "location": "westeurope", "tags": {"owner": "sistemas"}}
    legacy["id"] = E.computed_attrs("azurerm_resource_group", legacy, "x")["id"]
    store.put("tf.real", legacy["id"], {"type": "azurerm_resource_group", "attrs": legacy})
    store.put("tf.lock", PROD_KEY, {"ID": "9db590f1-b6fe-c5f2-2678-8804f089deba", "Path": "tfstate/prod/infra.tfstate", "Operation": "OperationTypeApply",
                                   "Who": "jenkins@ci-runner-3", "Version": E.TF_VERSION, "Created": ago_iso(86400 * 2) .replace("Z", ".417823Z"), "Info": ""})


def _topo(insts):
    order, seen = [], set()

    def visit(a, stack=()):
        if a in seen:
            return
        if a in stack:
            raise Fail("Error: Cycle: " + ", ".join(stack))
        for d in insts[a]["deps"]:
            for b in insts:
                if b == d or b.startswith(d + "[") or b.startswith(d + "."):
                    if b != a:
                        visit(b, stack + (a,))
        seen.add(a)
        order.append(a)
    for a in sorted(insts):
        visit(a)
    return order


# ====================================================================== terraform: contexto de directorio
class TfDir:
    def __init__(self, sess, path):
        self.sess, self.vfs, self.path = sess, sess.wvfs(), path
        self.store = sess.store

    def p(self, rel):
        return f"{self.path}/{rel}"

    def read_json(self, rel, default=None):
        if self.vfs.isfile(self.p(rel)):
            try:
                return json.loads(self.vfs.read(self.p(rel)))
            except ValueError:
                return default
        return default

    def write(self, rel, content):
        self.vfs.write(self.p(rel), content, owner=self.sess.username, make_parents=True)

    @property
    def workspace(self):
        ws = self.sess.env.get("TF_WORKSPACE")
        if ws:
            return ws
        if self.vfs.isfile(self.p(".terraform/environment")):
            return self.vfs.read(self.p(".terraform/environment")).strip() or "default"
        return "default"

    def backend_cfg(self):
        return self.read_json(".terraform/terraform.tfstate", {}).get("backend")

    def modules_installed(self):
        mj = self.read_json(".terraform/modules/modules.json")
        if mj is None:
            return None
        return {m["Key"]: m for m in mj.get("Modules", []) if m["Key"]}

    def lock(self):
        if not self.vfs.isfile(self.p(".terraform.lock.hcl")):
            return {}
        out = {}
        try:
            body = H.parse(self.vfs.read(self.p(".terraform.lock.hcl")), ".terraform.lock.hcl")
        except Fail:
            return {}
        for b in body.blocks_of("provider"):
            src = b.labels[0].replace("registry.terraform.io/", "")
            out[src] = {k: H.evaluate(e, H.Scope(lambda p, l: None)) for k, (e, _) in b.body.attrs.items()}
        return out

    # ---------------------------------------------------------------- estado
    def state_key(self, ws=None):
        ws = ws or self.workspace
        be = self.backend_cfg()
        if be and be["type"] == "azurerm":
            c = be["config"]
            key = f"{c.get('storage_account_name')}/{c.get('container_name')}/{c.get('key')}"
            return ("remote", key + ("" if ws == "default" else f"env:{ws}"))
        if be and be["type"] in ("s3", "gcs"):
            c = be["config"]
            key = f"{be['type']}:{c.get('bucket')}/{c.get('key') or c.get('prefix')}"
            return ("remote", key + ("" if ws == "default" else f"env:{ws}"))
        return ("local", "terraform.tfstate" if ws == "default" else f"terraform.tfstate.d/{ws}/terraform.tfstate")

    def load_state(self, ws=None):
        kind, key = self.state_key(ws)
        if kind == "remote":
            return self.store.get("tf.remote", key) or E.empty_state()
        st = self.read_json(key)
        return st or E.empty_state()

    def save_state(self, st, ws=None):
        kind, key = self.state_key(ws)
        st["serial"] = st.get("serial", 0) + 1
        if kind == "remote":
            self.store.put("tf.remote", key, st)
        else:
            if self.vfs.isfile(self.p(key)):
                self.write(key + ".backup", self.vfs.read(self.p(key)))
            self.write(key, json.dumps(st, indent=2) + "\n")

    def workspaces(self):
        kind, key = self.state_key("default")
        names = {"default"}
        if kind == "remote":
            for r in self.store.list("tf.remote"):
                if r["_name"].startswith(key + "env:"):
                    names.add(r["_name"][len(key) + 4:])
            for w in self.store.list("tf.ws"):
                if w["_name"].startswith(key + "env:"):
                    names.add(w["_name"][len(key) + 4:])
        else:
            d = self.p("terraform.tfstate.d")
            if self.vfs.isdir(d):
                names |= set(self.vfs.listdir(d))
        return sorted(names)

    # ---------------------------------------------------------------- bloqueo
    def acquire(self, op, use_lock=True):
        kind, key = self.state_key()
        if kind != "remote" or not use_lock:
            return None
        lk = self.store.get("tf.lock", key)
        if lk:
            raise Fail(f"""╷
│ Error: Error acquiring the state lock
│
│ Error message: state blob is already locked
│ Lock Info:
│   ID:        {lk['ID']}
│   Path:      {lk['Path']}
│   Operation: {lk['Operation']}
│   Who:       {lk['Who']}
│   Version:   {lk['Version']}
│   Created:   {lk['Created']}
│   Info:      {lk.get('Info', '')}
│
│
│ Terraform acquires a state lock to protect the state from being written
│ by multiple users at the same time. Please resolve the issue above and try
│ again. For most commands, you can disable locking with the "-lock=false"
│ flag, but this is not recommended.
╵
""", 1)
        lid = f"{sha(now_iso() + key, 8)}-{sha('a' + key, 4)}-{sha('b', 4)}-{sha('c', 4)}-{sha(now_iso(), 12)}"
        return lid

    def check_init(self, tree):
        be_cfg = tree[""].backend
        cur = self.backend_cfg()
        if be_cfg and not cur:
            raise Fail('╷\n│ Error: Backend initialization required, please run "terraform init"\n│\n│ Reason: Initial configuration of the requested backend "' + be_cfg[0] + '"\n│\n│ The "backend" is the interface that Terraform uses to store state,\n│ perform operations, etc. If this message is showing up, it means that the\n│ Terraform configuration you\'re using is using a custom configuration for\n│ the Terraform backend.\n╵\n', 1)
        if be_cfg and cur and (cur["type"] != be_cfg[0] or cur["config"] != be_cfg[1]):
            raise Fail('╷\n│ Error: Backend initialization required: please run "terraform init"\n│\n│ Reason: Backend configuration block has changed\n│\n│ Changes to backend configurations require reinitialization. This allows\n│ Terraform to set up the new configuration, copy existing state, etc. Please run\n│ "terraform init" with either the "-reconfigure" or "-migrate-state" flags to\n│ use the current configuration.\n╵\n', 1)
        if not be_cfg and cur and cur["type"] != "local":
            raise Fail('╷\n│ Error: Backend initialization required: please run "terraform init"\n│\n│ Reason: Unsetting the previously set backend "' + cur["type"] + '"\n╵\n', 1)
        lock = self.lock()
        missing = []
        for mod, cfg in tree.items():
            for n in cfg.provider_names():
                src = E.provider_source(n, cfg)
                if src not in lock and src not in missing:
                    missing.append(src)
        if missing:
            raise Fail("╷\n│ Error: Inconsistent dependency lock file\n│\n│ The following dependency selections recorded in the lock file are\n│ inconsistent with the current configuration:\n" +
                       "".join(f"│   - provider registry.terraform.io/{m}: required by this configuration but no version is selected\n" for m in missing) +
                       "│\n│ To make the initial dependency selections that will initialize the\n│ dependency lock file, run:\n│   terraform init\n╵\n", 1)
        for mod, cfg in tree.items():
            for n, rp in cfg.required_providers.items():
                src = rp.get("source", f"hashicorp/{n}")
                if src in lock and rp.get("version") and not E.version_ok(lock[src]["version"], rp["version"]):
                    raise Fail(f"╷\n│ Error: Inconsistent dependency lock file\n│\n│   - provider registry.terraform.io/{src}: locked version selection {lock[src]['version']} doesn't match the updated version constraints \"{rp['version']}\"\n│\n│ To update the locked dependency selections to match a changed configuration, run:\n│   terraform init -upgrade\n╵\n", 1)


def _box(msg):
    lines = msg.rstrip("\n").split("\n")
    return "╷\n" + "\n".join("│ " + l_ if l_ else "│" for l_ in lines) + "\n╵\n"


def _tferr(e):
    msg = e.msg if isinstance(e, Fail) else str(e)
    if msg.startswith("╷"):
        return Fail(msg, getattr(e, "rc", 1) or 1)
    return Fail(_box(msg), 1)


# ====================================================================== terraform: variables
def _parse_value(s):
    s = s.strip()
    if s[:1] in "[{\"" or s in ("true", "false", "null") or re.fullmatch(r"-?\d+(\.\d+)?", s):
        try:
            body = H.parse(f"x = {s}\n", "<value>")
            return H.evaluate(body.attrs["x"][0], H.Scope(lambda p, l: None))
        except Fail:
            pass
    return s


def _tfvars(vfs, path):
    body = H.parse(vfs.read(path), posixpath.basename(path))
    return {k: H.evaluate(e, H.Scope(lambda p, l: None)) for k, (e, _) in body.attrs.items()}


def collect_vars(sess, d, tree, o, interactive_ok=True):
    vals = {}
    cfg = tree[""]
    for k, v in sess.env.items():
        if k.startswith("TF_VAR_"):
            vals[k[7:]] = _parse_value(v)
    if d.vfs.isfile(d.p("terraform.tfvars")):
        vals.update(_tfvars(d.vfs, d.p("terraform.tfvars")))
    for n in sorted(d.vfs.listdir(d.path)):
        if n.endswith(".auto.tfvars"):
            vals.update(_tfvars(d.vfs, d.p(n)))
    for f in o.get("var-file") or []:
        p = sess.path(f) if f.startswith("/") or f.startswith("~") else d.p(f)
        if not d.vfs.isfile(p):
            raise Fail(_box(f'Error: Failed to read variables file\n\nGiven variables file {f} does not exist.'))
        vals.update(_tfvars(d.vfs, p))
    for kv in o.get("var") or []:
        if "=" not in kv:
            raise Fail(_box(f'Error: Invalid -var option\n\nThe given -var option "{kv}" is not correctly specified. Must be a variable name and value separated by an equals sign, like -var="key=value".'))
        k, v = kv.split("=", 1)
        vals[k] = _parse_value(v)
    for k in list(vals):
        if k not in cfg.variables:
            if k in [kv.split("=", 1)[0] for kv in (o.get("var") or [])]:
                raise Fail(_box(f'Error: Value for undeclared variable\n\nA variable named "{k}" was assigned on the command line, but the root module does not declare a variable of that name. To use this value, add a "variable" block to the configuration.'))
            del vals[k]
    for name, b in cfg.variables.items():
        if name not in vals and "default" not in b.body.attrs:
            if interactive_ok and sess.interactive and not o.get("input-false"):
                desc = H.evaluate(b.body.attrs["description"][0], H.Scope(lambda p, l: None)) if "description" in b.body.attrs else ""
                v = sess.readline(f"var.{name}\n  {desc}\n\n  Enter a value: ")
                if v is None:
                    break
                vals[name] = _parse_value(v)
    return vals


# ====================================================================== terraform: plan
def _addr_match(addr, targets):
    return any(addr == t or addr.startswith(t + "[") or addr.startswith(t + ".") for t in targets)


def make_plan(sess, d, tree, vars_, destroy=False, targets=(), replace=(), refresh=True, refresh_only=False):
    st = d.load_state()
    raw = E.state_instances(st)
    drift, refreshed = [], {}
    for addr, i in raw.items():
        if i["mode"] != "managed":
            continue
        rid = i["attrs"].get("id")
        if not refresh:
            refreshed[addr] = i
            continue
        real = d.store.get("tf.real", rid) if rid else None
        if real is None:
            drift.append((addr, "deleted", i, None))
            continue
        ni = dict(i)
        if json.dumps(real["attrs"], sort_keys=True, default=str) != json.dumps(i["attrs"], sort_keys=True, default=str):
            ni = dict(i, attrs=copy.deepcopy(real["attrs"]))
            drift.append((addr, "changed", i, ni))
        refreshed[addr] = ni
    tainted = {a for a, i in refreshed.items() if i.get("x", {}).get("tainted")}
    ex = E.Expander(tree, vars_, refreshed, d.workspace, d.path, d.vfs.read, replace=set(replace) | tainted, destroy=destroy)
    outs = ex.expand_all()
    changes = []
    if refresh_only:
        return {"changes": [], "drift": drift, "outputs": outs, "state": st, "refreshed": refreshed, "ex": ex, "imports": [], "refresh_only": True}
    desired = {a: i for a, i in ex.instances.items() if i["mode"] == "managed"}
    imports = []
    for ib in tree[""].imports:
        to = ib.body.attrs.get("to")
        idv = ib.body.attrs.get("id")
        if to and idv:
            to_addr = ".".join(H._path(to[0]) or [])
            if to_addr not in refreshed:
                rid = H.evaluate(idv[0], ex.scope("", ib.fname))
                imports.append((to_addr, rid))
    imp_addrs = {a for a, _ in imports}
    if destroy:
        for addr, i in refreshed.items():
            changes.append({"addr": addr, "action": "delete", "before": i["attrs"], "after": None, "type": i["type"], "inst": i, "reason": None})
    else:
        for addr, i in desired.items():
            prev = refreshed.get(addr)
            if addr in imp_addrs:
                rid = dict(imports)[addr]
                real = d.store.get("tf.real", rid)
                if not real:
                    raise Fail(_box(f'Error: Cannot import non-existent remote object\n\nWhile attempting to import an existing object to "{addr}", the provider detected that no object exists with the given id. Only pre-existing objects can be imported.'))
                prev = {"type": i["type"], "attrs": real["attrs"], "x": {"cfg_keys": list(i["cfg_keys"])}}
                act, ch = E.diff_action(prev, i["config"], i["type"], i["lifecycle"], False, i["blocks"])
                changes.append({"addr": addr, "action": "import" if act == "noop" else "import-update", "before": prev["attrs"], "after": i["planned"], "type": i["type"],
                                "inst": i, "changed": ch, "import_id": rid})
                continue
            if not prev:
                changes.append({"addr": addr, "action": "create", "before": None, "after": i["planned"], "type": i["type"], "inst": i})
                continue
            act, ch = E.diff_action(prev, i["config"], i["type"], i["lifecycle"], addr in replace or addr in tainted, i["blocks"])
            if act == "noop":
                continue
            after = dict(prev["attrs"])
            after.update(i["config"])
            if act == "replace":
                sch = E.SCHEMA.get(i["type"]) or ([], [], ["id"], [], False)
                after.update({c: H.UNKNOWN for c in sch[2]})
            changes.append({"addr": addr, "action": act, "before": prev["attrs"], "after": after, "type": i["type"], "inst": i, "changed": ch,
                            "tainted": addr in tainted, "forced": addr in replace})
        for addr, i in refreshed.items():
            if addr not in desired:
                changes.append({"addr": addr, "action": "delete", "before": i["attrs"], "after": None, "type": i["type"], "inst": i, "reason": "not in configuration"})
    if targets:
        keep = set()
        dep_map = {a: set(desired[a]["deps"]) if a in desired else set() for a in set(desired) | set(refreshed)}

        def add(a):
            if a in keep:
                return
            keep.add(a)
            for dd in dep_map.get(a, ()):
                for b in dep_map:
                    if b == dd or b.startswith(dd + "[") or b.startswith(dd + "."):
                        add(b)
        for a in dep_map:
            if _addr_match(a, targets):
                add(a)
        changes = [c for c in changes if c["addr"] in keep]
    for c in changes:
        i = desired.get(c["addr"]) or c["inst"]
        life = (i.get("lifecycle") or {}) if isinstance(i, dict) else {}
        if c["action"] in ("delete", "replace") and life.get("prevent_destroy"):
            raise Fail(_box(f'Error: Instance cannot be destroyed\n\n  on {i.get("fname")} line {i.get("line")}:\n  resource "{i["type"]}" "{i["name"]}" {{\n\nResource {c["addr"]} has lifecycle.prevent_destroy set, but the plan calls for this resource to be destroyed. To avoid this error and continue with the plan, either disable lifecycle.prevent_destroy or reduce the scope of the plan using the -target option.'))
        if c["action"] == "delete" and c.get("reason") and not isinstance(c["inst"].get("lifecycle"), dict):
            pass
    return {"changes": changes, "drift": drift, "outputs": outs, "state": st, "refreshed": refreshed, "ex": ex, "imports": imports, "targets": list(targets)}


SYM = {"create": "+", "delete": "-", "update": "~", "replace": "-/+", "import": " ", "import-update": "~"}


def _render_attrs(sym, attrs, blocks, indent=6, sens=()):
    lines = []
    keys = [k for k in attrs if k not in blocks]
    w = max((len(H._key(k)) for k in keys), default=0)
    for k in sorted(keys):
        v = attrs[k]
        if v is None:
            continue
        if k in E.SENSITIVE_ATTRS or k in sens:
            lines.append(f"{' ' * indent}{sym} {H._key(k).ljust(w)} = (sensitive value)")
        elif sym in ("+", "-") and isinstance(v, dict) and v and not H.is_unknown(v):
            lines.append(f"{' ' * indent}{sym} {H._key(k).ljust(w)} = {{")
            kw = max(len(json.dumps(str(x))) for x in v)
            for mk in sorted(v):
                lines.append(f"{' ' * (indent + 4)}{sym} {json.dumps(str(mk)).ljust(kw)} = {H.render_value(v[mk], indent + 4)}")
            lines.append(f"{' ' * (indent + 2)}}}")
        elif sym in ("+", "-") and isinstance(v, list) and v and not any(isinstance(x, (dict, list)) for x in v):
            lines.append(f"{' ' * indent}{sym} {H._key(k).ljust(w)} = [")
            for x in v:
                lines.append(f"{' ' * (indent + 4)}{sym} {H.render_value(x, indent + 4)},")
            lines.append(f"{' ' * (indent + 2)}]")
        else:
            lines.append(f"{' ' * indent}{sym} {H._key(k).ljust(w)} = {H.render_value(v, indent)}")
    for k in sorted(blocks):
        for b in attrs.get(k) or []:
            lines.append(f"{' ' * indent}{sym} {k} {{")
            lines += _render_attrs(sym, b, set(), indent + 4)
            lines.append(f"{' ' * (indent + 2)}}}")
    return lines


def _render_update(before, after, blocks, changed, forces, indent=6):
    lines, hidden = [], 0
    keys = sorted(set(before) | set(after))
    w = max((len(H._key(k)) for k in keys if k not in blocks), default=0)
    if "id" in before:
        if after.get("id") is H.UNKNOWN:
            lines.append(f"{' ' * indent}~ {'id'.ljust(w)} = {H.render_value(before['id'])} -> (known after apply)")
        else:
            lines.append(f"{' ' * indent}  {'id'.ljust(w)} = {H.render_value(before['id'])}")
    for k in keys:
        if k == "id" or k in blocks:
            continue
        b, a = before.get(k), after.get(k)
        if json.dumps(b, sort_keys=True, default=str) == json.dumps(a, sort_keys=True, default=str):
            hidden += 1
            continue
        fr = " # forces replacement" if k in forces else ""
        if a is H.UNKNOWN:
            lines.append(f"{' ' * indent}~ {H._key(k).ljust(w)} = {H.render_value(b, indent)} -> (known after apply){fr}")
        elif isinstance(b, dict) and isinstance(a, dict):
            lines.append(f"{' ' * indent}~ {H._key(k).ljust(w)} = {{")
            ks = sorted(set(b) | set(a))
            w2 = max(len(json.dumps(x)) for x in ks)
            uh = 0
            for x in ks:
                if b.get(x) == a.get(x):
                    uh += 1
                elif x not in a:
                    lines.append(f"{' ' * (indent + 4)}- {json.dumps(x).ljust(w2)} = {H.render_value(b[x])} -> null")
                elif x not in b:
                    lines.append(f"{' ' * (indent + 4)}+ {json.dumps(x).ljust(w2)} = {H.render_value(a[x])}")
                else:
                    lines.append(f"{' ' * (indent + 4)}~ {json.dumps(x).ljust(w2)} = {H.render_value(b[x])} -> {H.render_value(a[x])}")
            if uh:
                lines.append(f"{' ' * (indent + 6)}# ({uh} unchanged elements hidden)")
            lines.append(f"{' ' * (indent + 2)}}}{fr}")
        elif a is None:
            lines.append(f"{' ' * indent}- {H._key(k).ljust(w)} = {H.render_value(b, indent)} -> null{fr}")
        elif b is None:
            lines.append(f"{' ' * indent}+ {H._key(k).ljust(w)} = {H.render_value(a, indent)}{fr}")
        else:
            lines.append(f"{' ' * indent}~ {H._key(k).ljust(w)} = {H.render_value(b, indent)} -> {H.render_value(a, indent)}{fr}")
    if hidden:
        lines.append(f"{' ' * (indent + 2)}# ({hidden} unchanged attributes hidden)")
    for k in sorted(blocks):
        bb, aa = before.get(k) or [], after.get(k) or []
        for idx in range(max(len(bb), len(aa))):
            b1 = bb[idx] if idx < len(bb) else {}
            a1 = aa[idx] if idx < len(aa) else {}
            if json.dumps(b1, sort_keys=True, default=str) == json.dumps(a1, sort_keys=True, default=str):
                lines.append(f"{' ' * (indent + 2)}# (1 unchanged block hidden)")
                continue
            lines.append(f"{' ' * indent}~ {k} {{")
            lines += _render_update(b1, a1, set(), [], [], indent + 4)
            lines.append(f"{' ' * (indent + 2)}}}")
    return lines


def render_plan(plan, d, destroy=False, show_drift=True):
    out = []
    ch = plan["changes"]
    if show_drift and plan["drift"]:
        out += ["", "Note: Objects have changed outside of Terraform", "",
                "Terraform detected the following changes made outside of Terraform since the", "last \"terraform apply\" which may have affected this plan:", ""]
        for addr, kind, old, new in plan["drift"]:
            t = old["type"]
            n = addr.split(".")[-1]
            if kind == "deleted":
                out += [f"  # {addr} has been deleted", f"  - resource \"{t}\" \"{n.split('[')[0]}\" {{", f"      - id = {H.render_value(old['attrs'].get('id'))} -> null", "    }", ""]
            else:
                blocks = {k for k, v in new["attrs"].items() if isinstance(v, list) and v and isinstance(v[0], dict)}
                out += [f"  # {addr} has changed", f"  ~ resource \"{t}\" \"{n.split('[')[0]}\" {{"] + _render_update(old["attrs"], new["attrs"], blocks, [], []) + ["    }", ""]
        out += ["", "Unless you have made equivalent changes to your configuration, or ignored the", "relevant attributes using ignore_changes, the following plan may include",
                "actions to undo or respond to these changes.", "", "─" * 77]
    if plan.get("refresh_only"):
        if not plan["drift"]:
            out += ["", "No changes. Your infrastructure still matches the configuration.", ""]
        else:
            out += ["", "This is a refresh-only plan, so Terraform will not take any actions to undo", "these. If you were expecting these changes then you can apply this plan to",
                    "record the updated values in the Terraform state without changing any remote", "objects.", ""]
        return join(out)
    if not ch and not _out_changes(plan):
        out += ["", "No changes. Your infrastructure matches the configuration.", "",
                "Terraform has compared your real infrastructure against your configuration", "and found no differences, so no changes are needed."]
        return join(out)
    acts = {c["action"] for c in ch}
    out += ["", "Terraform used the selected providers to generate the following execution", "plan. Resource actions are indicated with the following symbols:"]
    for a, s in (("create", "  + create"), ("update", "  ~ update in-place"), ("delete", "  - destroy"), ("replace", "-/+ destroy and then create replacement"),
                 ("import", "  ← import")):
        if a in acts or (a == "import" and "import-update" in acts) or (a == "update" and "import-update" in acts):
            out.append(s)
    out += ["", "Terraform will perform the following actions:", ""]
    for c in sorted(ch, key=lambda c: c["addr"]):
        addr, a, i = c["addr"], c["action"], c["inst"]
        t = c["type"]
        n = i["name"]
        blocks = set(i.get("blocks") or {k for k, v in (c["before"] or {}).items() if isinstance(v, list) and v and isinstance(v[0], dict)})
        if a == "create":
            out += [f"  # {addr} will be created", f"  + resource \"{t}\" \"{n}\" {{"] + _render_attrs("+", c["after"], blocks) + ["    }", ""]
        elif a == "delete":
            why = f"  # {addr} will be destroyed" + (f"\n  # (because {addr} is not in configuration)" if c.get("reason") else "")
            out += [why, f"  - resource \"{t}\" \"{n}\" {{"] + [l_.replace("      - ", "      - ", 1) + " -> null" if " = " in l_ and l_.strip().startswith("-") and not l_.rstrip().endswith("{") else l_
                                                               for l_ in _render_attrs("-", c["before"], blocks)] + ["    }", ""]
        elif a in ("update", "import-update"):
            head = f"  # {addr} will be updated in-place" if a == "update" else f"  # {addr} will be updated in-place\n  # (imported from \"{c['import_id']}\")"
            out += [head, f"  ~ resource \"{t}\" \"{n}\" {{"] + _render_update(c["before"], c["after"], blocks, c.get("changed", []), []) + ["    }", ""]
        elif a == "import":
            out += [f"  # {addr} will be imported", f"    resource \"{t}\" \"{n}\" {{", f"        id = {H.render_value(c['import_id'])}", "        # (attributes hidden)", "    }", ""]
        elif a == "replace":
            sch = E.SCHEMA.get(t) or ([], [], ["id"], [], False)
            forces = [k for k in c.get("changed", []) if k in sch[1]]
            head = f"  # {addr} is tainted, so must be replaced" if c.get("tainted") else (f"  # {addr} will be replaced, as requested" if c.get("forced") else f"  # {addr} must be replaced")
            out += [head, f"-/+ resource \"{t}\" \"{n}\" {{"] + _render_update(c["before"], c["after"], blocks, c.get("changed", []), forces) + ["    }", ""]
    cnt = lambda *xs: sum(1 for c in ch if c["action"] in xs)
    n_imp = cnt("import", "import-update")
    summary = f"Plan: {(str(n_imp) + ' to import, ') if n_imp else ''}{cnt('create', 'replace')} to add, {cnt('update', 'import-update')} to change, {cnt('delete', 'replace')} to destroy."
    out.append(summary)
    oc = _out_changes(plan)
    if oc:
        out += ["", "Changes to Outputs:"] + oc
    if plan.get("targets"):
        out += ["╷", "│ Warning: Resource targeting is in effect", "│", "│ You are creating a plan with the -target option, which means that the result",
                "│ of this plan may not represent all of the changes requested by the current", "│ configuration.", "╵"]
    return join(out)


def _out_changes(plan):
    prev = plan["state"].get("outputs", {})
    lines = []
    if plan.get("destroy_mode"):
        return [f"  - {k} = {'(sensitive value)' if v.get('sensitive') else H.render_value(v['value'])} -> null" for k, v in prev.items()]
    for k, (v, sens, _) in sorted(plan["outputs"].items()):
        shown = "(sensitive value)" if sens else H.render_value(v)
        if k not in prev:
            lines.append(f"  + {k} = {shown}")
        elif json.dumps(prev[k]["value"], sort_keys=True, default=str) != json.dumps(v, sort_keys=True, default=str):
            lines.append(f"  ~ {k} = {'(sensitive value)' if sens else H.render_value(prev[k]['value'])} -> {shown}")
    for k in prev:
        if k not in plan["outputs"]:
            lines.append(f"  - {k} = {H.render_value(prev[k]['value'])} -> null")
    return lines


# ====================================================================== terraform: apply
SLOW_TIME = {"azurerm_kubernetes_cluster": "5m42s", "azurerm_kubernetes_cluster_node_pool": "3m18s", "google_container_cluster": "7m55s", "google_container_node_pool": "2m31s",
             "aws_eks_cluster": "9m47s", "aws_eks_node_group": "2m44s"}


def apply_plan(sess, d, tree, vars_, plan, destroy=False):
    out = []
    st = plan["state"]
    insts = dict(plan["refreshed"])
    # registra en el estado lo leído en el refresh
    changes = plan["changes"]
    deletes = [c for c in changes if c["action"] in ("delete", "replace")]
    creates = [c for c in changes if c["action"] in ("create", "update", "replace", "import", "import-update")]
    del_order = list(reversed(_topo({c["addr"]: {"deps": insts.get(c["addr"], {}).get("deps", [])} for c in deletes}))) if deletes else []
    cre_map = {c["addr"]: c for c in creates}
    cre_order = _topo({a: {"deps": c["inst"]["deps"]} for a, c in cre_map.items()}) if creates else []
    added = changed = destroyed = imported = 0
    err = None
    for addr in del_order:
        c = next(x for x in deletes if x["addr"] == addr)
        if c["action"] == "replace":
            continue
        i = insts.get(addr)
        rid = (i or {}).get("attrs", {}).get("id")
        out.append(f"{addr}: Destroying... [id={rid}]")
        d.store.delete("tf.real", rid) if rid else None
        insts.pop(addr, None)
        t = SLOW_TIME.get(c["type"])
        out.append(f"{addr}: Destruction complete after {t or str(1 + len(addr) % 5) + 's'}")
        destroyed += 1
    for addr in cre_order:
        c = cre_map[addr]
        ex = E.Expander(tree, vars_, insts, d.workspace, d.path, d.vfs.read)
        try:
            ex.expand_all()
        except Fail as e:
            err = e.msg
            break
        i = ex.instances.get(addr)
        if not i:
            continue
        cfg = i["config"]
        if H.is_unknown(cfg):
            err = _box(f"Error: Provider produced inconsistent final plan\n\nWhen expanding the plan for {addr} to include new values learned so far during apply, some values are still unknown.")
            break
        perr = E.provider_validate(i["type"], cfg)
        if perr and c["action"] in ("create", "replace", "update"):
            err = _box(f"{perr}\n\n  with {addr},\n  on {i['fname']} line {i['line']}, in resource \"{i['type']}\" \"{i['name']}\":")
            break
        prev = insts.get(addr)
        if c["action"] in ("import", "import-update"):
            real = d.store.get("tf.real", c["import_id"])
            out.append(f"{addr}: Importing... [id={c['import_id']}]")
            out.append(f"{addr}: Import complete [id={c['import_id']}]")
            prev = {"type": i["type"], "name": i["name"], "module": i["module"], "mode": "managed", "index": i["index"], "attrs": copy.deepcopy(real["attrs"]),
                    "deps": i["deps"], "x": {"cfg_keys": list(i["cfg_keys"])}}
            insts[addr] = prev
            imported += 1
            if c["action"] == "import":
                continue
        if c["action"] == "replace" and prev:
            rid = prev["attrs"].get("id")
            out.append(f"{addr}: Destroying... [id={rid}]")
            d.store.delete("tf.real", rid) if rid else None
            out.append(f"{addr}: Destruction complete after {SLOW_TIME.get(i['type']) or '2s'}")
            destroyed += 1
            prev = None
        if prev is None:
            pid = E.predictable_id(i["type"], cfg)
            if pid and d.store.get("tf.real", pid):
                err = _box(f'Error: A resource with the ID "{pid}" already exists - to be managed via Terraform this resource needs to be imported into the State. Please see the resource documentation for "{i["type"]}" for more information.\n\n  with {addr},\n  on {i["fname"]} line {i["line"]}, in resource "{i["type"]}" "{i["name"]}":')
                out.append(f"{addr}: Creating...")
                break
            out.append(f"{addr}: Creating...")
            attrs = dict(cfg)
            attrs.update(E.computed_attrs(i["type"], cfg, addr + now_iso()))
            t = SLOW_TIME.get(i["type"])
            if t:
                mins = int(t.split("m")[0])
                for s in range(10, min(mins * 60, 60) + 1, 10):
                    out.append(f"{addr}: Still creating... [{s}s elapsed]")
            out.append(f"{addr}: Creation complete after {t or str(1 + len(addr) % 7) + 's'} [id={attrs['id']}]")
            added += 1
        else:
            rid = prev["attrs"].get("id")
            out.append(f"{addr}: Modifying... [id={rid}]")
            attrs = dict(prev["attrs"])
            ign = i["lifecycle"].get("ignore_changes") or []
            for k, v in cfg.items():
                if ign == "all" or k in ign:
                    continue
                attrs[k] = v
            for k in prev.get("x", {}).get("cfg_keys", []):
                if k not in cfg and k not in (E.SCHEMA.get(i["type"]) or ([], [], ["id"]))[2]:
                    attrs.pop(k, None)
            out.append(f"{addr}: Modifications complete after {SLOW_TIME.get(i['type'], '3s').split('m')[0] + 'm0s' if i['type'] in SLOW_TIME else '3s'} [id={rid}]")
            changed += 1
        insts[addr] = {"type": i["type"], "name": i["name"], "module": i["module"], "mode": "managed", "index": i["index"], "attrs": attrs,
                       "deps": i["deps"], "x": {"cfg_keys": list(i["cfg_keys"])}}
        d.store.put("tf.real", attrs["id"], {"type": i["type"], "attrs": copy.deepcopy(attrs)})
    outs = {}
    if not err:
        try:
            ex = E.Expander(tree, vars_, insts, d.workspace, d.path, d.vfs.read)
            for k, (v, s, _) in ex.expand_all().items():
                outs[k] = {"value": v, "type": "string" if isinstance(v, str) else ("number" if isinstance(v, (int, float)) else "dynamic"), **({"sensitive": True} if s else {})}
        except Fail as e:
            err = e.msg
    else:
        outs = st.get("outputs", {})
    if destroy:
        outs = {}
    new_state = E.build_state(st, {a: i for a, i in insts.items() if i["mode"] == "managed"}, outs)
    d.save_state(new_state)
    verb = "Destroy" if destroy else "Apply"
    if err:
        return Result(join(out) + "\n", err if err.startswith("╷") else _box(err), 1)
    parts = []
    if imported:
        parts.append(f"{imported} imported")
    tail = f"\n{verb} complete! Resources: " + (", ".join(parts) + ", " if parts else "") + (f"{destroyed} destroyed." if destroy else f"{added} added, {changed} changed, {destroyed} destroyed.")
    if outs and not destroy:
        tail += "\n\nOutputs:\n\n" + join(f"{k} = {'<sensitive>' if v.get('sensitive') else H.render_value(v['value'])}" for k, v in sorted(outs.items()))
    return join(out) + "\n" + tail


# ====================================================================== terraform: CLI
def _tfroot(sess, chdir):
    p = sess.path(chdir) if chdir else sess.cwd
    if sess.host["type"] != "workstation":
        raise Fail("terraform: (simulador) ejecútalo desde tu estación de trabajo")
    return p


def _load(sess, d, check_init=True):
    if not d.vfs.isdir(d.path) or not any(n.endswith(".tf") for n in d.vfs.listdir(d.path)):
        raise Fail(_box("Error: No configuration files\n\nPlan requires configuration to be present. Planning without a configuration would mark everything for destruction, which is normally not what is desired. If you would like to destroy everything, run plan with the -destroy option. Otherwise, create a Terraform configuration file (.tf file) and try again."))
    try:
        tree = E.load_tree(d.vfs, d.path, d.modules_installed(), check_installed=check_init)
        if check_init:
            d.check_init(tree)
    except Fail as e:
        raise _tferr(e)
    return tree


TF_FLAGS = dict(values={"var": ["-var"], "var-file": ["-var-file"], "out": ["-out"], "target": ["-target"], "replace": ["-replace"], "lock-timeout": ["-lock-timeout"],
                        "lock": ["-lock"], "input": ["-input"], "parallelism": ["-parallelism"], "state": ["-state"], "backend-config": ["-backend-config"], "chdir": ["-chdir"],
                        "refresh": ["-refresh"], "json": []},
                multi={"var": ["-var"], "var-file": ["-var-file"], "target": ["-target"], "replace": ["-replace"], "backend-config": ["-backend-config"]},
                bools={"auto-approve": ["-auto-approve"], "destroy": ["-destroy"], "detailed-exitcode": ["-detailed-exitcode"], "upgrade": ["-upgrade"],
                       "reconfigure": ["-reconfigure"], "migrate-state": ["-migrate-state"], "force-copy": ["-force-copy"], "check": ["-check"], "diff": ["-diff"],
                       "recursive": ["-recursive"], "json": ["-json"], "raw": ["-raw"], "no-color": ["-no-color"], "force": ["-force"], "refresh-only": ["-refresh-only"],
                       "backend-false": [], "compact-warnings": ["-compact-warnings"], "list": [], "write": []})


@command("terraform", help="Terraform (init, fmt, validate, plan, apply, destroy, state, output, workspace, import, force-unlock...) sobre ~/repos/infra-terraform", area=A,
         usage="cd ~/repos/infra-terraform/envs/dev && terraform init && terraform plan -out=tfplan && terraform apply tfplan")
def terraform(sess, args, stdin):
    if not sess.store.get("platform.extras", "iac"):
        P.run_world_extras(sess.conn, sess.uid, sess.username)
    chdir = None
    while args and args[0].startswith("-chdir="):
        chdir = args[0].split("=", 1)[1]
        args = args[1:]
    if not args or args[0] in ("-h", "-help", "--help", "help"):
        return join(["Usage: terraform [global options] <subcommand> [args]", "", "Main commands:", "  init          Prepare your working directory for other commands",
                     "  validate      Check whether the configuration is valid", "  plan          Show changes required by the current configuration",
                     "  apply         Create or update infrastructure", "  destroy       Destroy previously-created infrastructure", "", "All other commands:",
                     "  fmt, force-unlock, graph, import, output, providers, refresh, show, state, taint, untaint, version, workspace"])
    sub, rest = args[0], args[1:]
    if sub in ("version", "-version", "-v", "--version"):
        d = TfDir(sess, _tfroot(sess, chdir))
        lines = [f"Terraform v{E.TF_VERSION}", "on linux_amd64"] + [f"+ provider registry.terraform.io/{s} v{v['version']}" for s, v in sorted(d.lock().items())]
        return join(lines)
    root = _tfroot(sess, chdir)
    d = TfDir(sess, root)
    fl = dict(TF_FLAGS)
    pos, o, _ = parse_flags(rest, values={k: v for k, v in fl["values"].items() if v}, multi=fl["multi"], bools={k: v for k, v in fl["bools"].items() if v}, cmd=f"terraform {sub}")
    o["input-false"] = o.get("input") == "false"
    use_lock = o.get("lock") != "false"
    try:
        if sub == "init":
            return tf_init(sess, d, o, rest)
        if sub == "fmt":
            return tf_fmt(sess, d, pos, o)
        if sub == "validate":
            return tf_validate(sess, d, o)
        if sub in ("plan", "apply", "destroy", "refresh"):
            return tf_plan_apply(sess, d, sub, pos, o, use_lock)
        if sub == "output":
            return tf_output(sess, d, pos, o)
        if sub == "state":
            return tf_state(sess, d, pos, o, use_lock)
        if sub == "show":
            return tf_show(sess, d, pos, o)
        if sub == "workspace":
            return tf_workspace(sess, d, pos, o)
        if sub == "import":
            return tf_import(sess, d, pos, o, use_lock)
        if sub == "force-unlock":
            return tf_force_unlock(sess, d, pos, o)
        if sub in ("taint", "untaint"):
            return tf_taint(sess, d, sub, pos)
        if sub == "providers":
            return tf_providers(sess, d)
        if sub == "graph":
            return tf_graph(sess, d)
        if sub == "console":
            raise Fail("terraform console: (simulador) no interactivo; usa terraform output / terraform show")
        if sub == "login":
            return "Terraform must now open a web browser to the login page for app.terraform.io.\n(simulador: no se usa HCP Terraform; el estado remoto de prod está en Azure Storage)"
    except Fail as e:
        raise _tferr(e) if not e.msg.startswith(("╷", "Success", "\n")) else e
    raise Fail(f'Terraform has no command named "{sub}".\n\nTo see all of Terraform\'s top-level commands, run:\n  terraform -help', 1)


def tf_init(sess, d, o, rest):
    tree = _load(sess, d, check_init=False)
    cfg = tree[""]
    out = []
    be = cfg.backend
    cur = d.backend_cfg()
    if "-backend=false" in rest:
        be = None
        out.append("")
    else:
        out += ["", "Initializing the backend..."]
        if be:
            for kv in o.get("backend-config") or []:
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    be[1][k] = v
            if be[0] not in ("azurerm", "s3", "gcs", "local", "remote", "http"):
                raise Fail(_box(f'Error: Unsupported backend type\n\nThere is no explicit backend type named "{be[0]}".'))
            if be[0] == "azurerm" and be[1].get("storage_account_name") != "sttiendatfstate":
                raise Fail(_box(f'Error: Failed to get existing workspaces: containers.Client#ListBlobs: Failure sending request: StatusCode=0 -- Original Error: dial tcp: lookup {be[1].get("storage_account_name")}.blob.core.windows.net: no such host'))
            if cur and (cur["type"] != be[0] or cur["config"] != be[1]) and not (o["reconfigure"] or o["migrate-state"]):
                raise Fail(_box('Error: Backend configuration changed\n\nA change in the backend configuration has been detected, which may require migrating existing state.\n\nIf you wish to attempt automatic migration of the state, use "terraform init -migrate-state".\nIf you wish to store the current configuration with no changes to the state, use "terraform init -reconfigure".'))
            local_state = d.read_json("terraform.tfstate")
            migrated = False
            if (not cur or cur["type"] == "local") and local_state and local_state.get("resources") and be[0] != "local":
                if not (o["migrate-state"] or o["force-copy"]):
                    if sess.interactive:
                        ans = sess.readline(f'Do you want to copy existing state to the new backend?\n  Pre-existing state was found while migrating the previous "local" backend to the\n  newly configured "{be[0]}" backend. No existing state was found in the newly\n  configured "{be[0]}" backend. Do you want to copy this state to the new "{be[0]}"\n  backend? Enter "yes" to copy and "no" to start with an empty state.\n\n  Enter a value: ')
                        migrated = (ans or "").strip() == "yes"
                    else:
                        raise Fail(_box('Error: Migration of existing state required\n\nUse -migrate-state -force-copy en modo no interactivo para copiar el estado local al backend remoto.'))
                else:
                    migrated = True
            d.write(".terraform/terraform.tfstate", json.dumps({"version": 3, "terraform_version": E.TF_VERSION,
                                                                "backend": {"type": be[0], "config": be[1], "hash": int(sha(json.dumps(be[1], sort_keys=True), 8), 16)}}, indent=2))
            if migrated:
                d.save_state(local_state)
                d.vfs.remove(d.p("terraform.tfstate"))
                out.append('Successfully configured the backend "' + be[0] + '"! Terraform will automatically\nuse this backend unless the backend configuration changes.\n(estado local migrado al backend remoto)')
            else:
                out.append(f'\nSuccessfully configured the backend "{be[0]}"! Terraform will automatically\nuse this backend unless the backend configuration changes.')
        else:
            if cur and cur["type"] != "local" and not (o["reconfigure"] or o["migrate-state"]):
                raise Fail(_box('Error: Backend configuration changed\n\nUnsetting the previously set backend: use -migrate-state o -reconfigure.'))
            d.write(".terraform/terraform.tfstate", json.dumps({"version": 3, "terraform_version": E.TF_VERSION, "backend": {"type": "local", "config": {}, "hash": 0}}, indent=2))
    # módulos
    if any(c.modules for c in tree.values()):
        out += ["Initializing modules..."]
        mods = [{"Key": "", "Source": "", "Dir": "."}]

        def walk(c, prefix):
            for name, b in c.modules.items():
                src = H.evaluate(b.body.attrs["source"][0], H.Scope(lambda p, l: None))
                key = (prefix + "." if prefix else "") + name
                path, kind = E.resolve_module_source(c.path, src)
                if kind == "registry":
                    ver = H.evaluate(b.body.attrs["version"][0], H.Scope(lambda p, l: None)) if "version" in b.body.attrs else "latest"
                    raise Fail(_box(f'Error: Failed to download module\n\nCould not download module "{name}" ({b.fname}:{b.line}) source code from "registry.terraform.io/{src}" ({ver}): (simulador sin acceso a internet: usa los módulos locales de ../../modules)'))
                if not d.vfs.isdir(path):
                    raise Fail(_box(f'Error: Unreadable module directory\n\nUnable to evaluate directory symlink: lstat {src}: no such file or directory'))
                out.append(f"- {key} in {src}")
                mods.append({"Key": key, "Source": src, "Dir": posixpath.relpath(path, d.path)})
                walk(E.ModuleConfig(d.vfs, path), key)
        walk(cfg, "")
        d.write(".terraform/modules/modules.json", json.dumps({"Modules": mods}))
    # proveedores
    out += ["", "Initializing provider plugins..."]
    lock = d.lock()
    needed = {}
    for c in tree.values():
        for n in c.provider_names():
            src = E.provider_source(n, c)
            cons = (c.required_providers.get(n) or {}).get("version")
            needed.setdefault(src, [])
            if cons:
                needed[src].append(cons)
    new_lock = {}
    for src in sorted(needed):
        cons = ", ".join(needed[src])
        if src in lock and not o["upgrade"] and all(E.version_ok(lock[src]["version"], c_) for c_ in needed[src]):
            ver = lock[src]["version"]
            out.append(f"- Reusing previous version of {src} from the dependency lock file")
        else:
            if E.PROVIDER_VERSIONS.get(src) is None:
                raise Fail(_box(f'Error: Failed to query available provider packages\n\nCould not retrieve the list of available versions for provider {src}: provider registry registry.terraform.io does not have a provider named registry.terraform.io/{src}'))
            ok = [v for v in E.PROVIDER_VERSIONS[src] if all(E.version_ok(v, c_) for c_ in needed[src])]
            if not ok:
                raise Fail(_box(f'Error: Failed to query available provider packages\n\nCould not retrieve the list of available versions for provider {src}: no available releases match the given constraints {cons}'))
            ver = ok[-1]
            out.append(f'- Finding {src} versions matching "{cons}"...' if cons else f"- Finding latest version of {src}...")
        out.append(f"- Installing {src} v{ver}...")
        out.append(f"- Installed {src} v{ver} (signed by HashiCorp)")
        new_lock[src] = (ver, cons)
        d.write(f".terraform/providers/registry.terraform.io/{src}/{ver}/linux_amd64/terraform-provider-{src.split('/')[1]}_v{ver}_x5", "(binario simulado)\n")
    lk = ["# This file is maintained automatically by \"terraform init\".", "# Manual edits may be lost in future updates.", ""]
    for src, (ver, cons) in new_lock.items():
        lk += [f'provider "registry.terraform.io/{src}" {{', f'  version     = "{ver}"'] + ([f'  constraints = "{cons}"'] if cons else []) + \
              ["  hashes = [", f'    "h1:{sha(src + ver, 43)}=",', f'    "zh:{sha(src + ver + "zh", 64)}",', "  ]", "}", ""]
    created = not d.vfs.isfile(d.p(".terraform.lock.hcl"))
    d.write(".terraform.lock.hcl", "\n".join(lk))
    if created:
        out += ["", "Terraform has created a lock file .terraform.lock.hcl to record the provider", "selections it made above. Include this file in your version control repository",
                "so that Terraform can guarantee to make the same selections by default when", 'you run "terraform init" in the future.']
    out += ["", "\033[32mTerraform has been successfully initialized!\033[0m", "", "You may now begin working with Terraform. Try running \"terraform plan\" to see",
            "any changes that are required for your infrastructure. All Terraform commands", "should now work."]
    return join(out)


def tf_fmt(sess, d, pos, o):
    target = sess.path(pos[0]) if pos else d.path
    vfs = d.vfs
    files = []
    if vfs.isfile(target):
        files = [target]
    else:
        for p in vfs.walk(target):
            if vfs.isfile(p) and p.endswith((".tf", ".tfvars")) and "/.terraform/" not in p and (o["recursive"] or posixpath.dirname(p) == target):
                files.append(p)
    changed, diffs = [], []
    for p in sorted(files):
        src = vfs.read(p)
        try:
            new = H.fmt(src)
            H.parse(src, posixpath.basename(p))
        except Fail as e:
            raise _tferr(e)
        if new != src:
            rel = posixpath.relpath(p, sess.cwd) if p.startswith(sess.cwd) else p
            changed.append(rel)
            if o["diff"]:
                diffs.append("\n".join(difflib.unified_diff(src.splitlines(), new.splitlines(), f"old/{rel}", f"new/{rel}", lineterm="")))
            if not o["check"]:
                vfs.write(p, new, owner=sess.username)
    text = join(changed + diffs)
    if o["check"] and changed:
        return Result(text + "\n", "", 3)
    return text


def tf_validate(sess, d, o):
    tree = _load(sess, d)
    try:
        for mod, cfg in tree.items():
            pn = cfg.provider_names()
            pblocks = {b.labels[0]: b for b in cfg.providers}
            if "azurerm" in pn and not mod:
                b = pblocks.get("azurerm")
                if not b or not b.body.blocks_of("features"):
                    where = f'\n\n  on {b.fname} line {b.line}, in provider "azurerm":' if b else ""
                    raise Fail(_box(f'Error: Insufficient features blocks{where}\n\nAt least 1 "features" blocks are required.'))
        vals = {}
        for name, b in tree[""].variables.items():
            if "default" not in b.body.attrs:
                vals[name] = H.UNKNOWN
        ex = E.Expander(tree, vals, {}, d.workspace, d.path, d.vfs.read)
        ex.validate = True
        _orig = E.Expander.var

        def var(self, mod, name, fname):
            cfg = self.tree[mod]
            if not mod and name in cfg.variables and self.vars.get(name) is H.UNKNOWN:
                return H.UNKNOWN
            return _orig(self, mod, name, fname)
        ex.var = var.__get__(ex)
        try:
            ex.expand_all()
        except Fail as e:
            if "Invalid count argument" in e.msg or "Invalid for_each argument" in e.msg:
                pass
            else:
                raise
    except Fail as e:
        raise _tferr(e)
    if o.get("json"):
        return json.dumps({"format_version": "1.0", "valid": True, "error_count": 0, "warning_count": 0, "diagnostics": []}, indent=2)
    return "\033[32mSuccess!\033[0m The configuration is valid.\n"


def _plan_file_write(sess, d, path, plan, vars_, o, destroy):
    data = {"lineage": plan["state"].get("lineage"), "serial": plan["state"].get("serial"), "workspace": d.workspace, "vars": vars_, "destroy": destroy,
            "targets": o.get("target") or [], "replace": o.get("replace") or [], "refresh_only": o.get("refresh-only"), "root": d.path,
            "n": len(plan["changes"]), "created": now_iso()}
    d.vfs.write(sess.path(path) if path.startswith(("/", "~")) else f"{sess.cwd}/{path}" if not path.startswith(d.path) else path,
                "PK\x03\x04 tfplan (simulado: binario de Terraform, usa 'terraform show tfplan')\n" + base64.b64encode(json.dumps(data, default=str).encode()).decode() + "\n",
                owner=sess.username)


def _plan_file_read(sess, path):
    p = sess.path(path)
    vfs = sess.wvfs()
    if not vfs.isfile(p):
        return None
    txt = vfs.read(p)
    if not txt.startswith("PK"):
        raise Fail(_box(f'Error: Failed to load "{path}" as a plan file\n\nThe given file is not a valid plan file (zip: not a valid zip file).'))
    try:
        return json.loads(base64.b64decode(txt.split("\n", 1)[1].strip()))
    except Exception:  # noqa: BLE001
        raise Fail(_box(f'Error: Failed to load "{path}" as a plan file'))


def tf_plan_apply(sess, d, sub, pos, o, use_lock):
    planfile = None
    if sub == "apply" and pos:
        planfile = _plan_file_read(sess, pos[0])
        if planfile is None:
            if d.vfs.isdir(sess.path(pos[0])):
                raise Fail(_box("Error: Failed to load plan\n\n(desde Terraform 0.15 no se pasa un directorio a apply: usa -chdir=DIR)"))
            raise Fail(_box(f'Error: Failed to load "{pos[0]}" as a plan file\n\nstat {pos[0]}: no such file or directory'))
    tree = _load(sess, d)
    destroy = sub == "destroy" or o["destroy"] or bool(planfile and planfile["destroy"])
    refresh_only = o["refresh-only"] or sub == "refresh" or bool(planfile and planfile.get("refresh_only"))
    if planfile:
        st = d.load_state()
        if (planfile["lineage"] != st.get("lineage") and (planfile["serial"] or st.get("serial"))) or planfile["serial"] != st.get("serial") or planfile["workspace"] != d.workspace:
            raise Fail(_box("Error: Saved plan is stale\n\nThe given plan file can no longer be applied because the state was changed by another operation after the plan was created."))
        vars_ = planfile["vars"]
        targets, replace = planfile["targets"], planfile["replace"]
    else:
        try:
            vars_ = collect_vars(sess, d, tree, o)
        except Fail as e:
            raise _tferr(e)
        targets, replace = o.get("target") or [], o.get("replace") or []
    lid = d.acquire("OperationTypePlan" if sub == "plan" else "OperationTypeApply", use_lock)
    try:
        plan = make_plan(sess, d, tree, vars_, destroy=destroy, targets=targets, replace=replace, refresh=o.get("refresh") != "false", refresh_only=refresh_only)
    except Fail as e:
        raise _tferr(e)
    plan["destroy_mode"] = destroy
    refreshing = [f"{a}: Refreshing state... [id={i['attrs'].get('id')}]" for a, i in sorted(E.state_instances(plan["state"]).items()) if i["mode"] == "managed"]
    if planfile:
        refreshing = []
    if sub == "refresh":
        st = plan["state"]
        insts = dict(plan["refreshed"])
        d.save_state(E.build_state(st, insts, st.get("outputs", {})))
        return join(refreshing)
    text = render_plan(plan, d, destroy) if not planfile else ""
    has_changes = bool(plan["changes"]) or bool(_out_changes(plan)) or (refresh_only and plan["drift"])
    if sub == "plan":
        if o.get("out"):
            _plan_file_write(sess, d, o["out"], plan, vars_, o, destroy)
            text += f"\n\n{'─' * 77}\n\nSaved the plan to: {o['out']}\n\nTo perform exactly these actions, run the following command to apply:\n    terraform apply \"{o['out']}\""
        elif has_changes:
            text += f"\n\n{'─' * 77}\n\nNote: You didn't use the -out option to save this plan, so Terraform can't\nguarantee to take exactly these actions if you run \"terraform apply\" now."
        out = join(refreshing + [text])
        if o["detailed-exitcode"] and has_changes:
            return Result(out + "\n", "", 2)
        return out
    # apply / destroy
    if not has_changes:
        return join(refreshing + [text, "", ("Destroy" if destroy else "Apply") + " complete! Resources: 0 added, 0 changed, 0 destroyed." if not destroy else "Destroy complete! Resources: 0 destroyed."])
    if not planfile and not o["auto-approve"]:
        prompt = ("\nDo you really want to destroy all resources?\n  Terraform will destroy all your managed infrastructure, as shown above.\n  There is no undo. Only 'yes' will be accepted to confirm.\n\n  Enter a value: "
                  if destroy else "\nDo you want to perform these actions" + (f' in workspace "{d.workspace}"' if d.workspace != "default" else "") +
                  "?\n  Terraform will perform the actions described above.\n  Only 'yes' will be accepted to approve.\n\n  Enter a value: ")
        if not sess.interactive:
            return Result(join(refreshing + [text]) + "\n", _box(f"Error: No value for required approval\n\n(modo no interactivo: usa -auto-approve o aplica un plan guardado: terraform plan -out=tfplan && terraform apply tfplan)"), 1)
        ans = sess.readline(join(refreshing + [text]) + "\n" + prompt)
        if (ans or "").strip() != "yes":
            return Result("", f"\n{'Destroy' if destroy else 'Apply'} cancelled.\n", 1)
        refreshing, text = [], ""
    if refresh_only:
        st = plan["state"]
        d.save_state(E.build_state(st, dict(plan["refreshed"]), st.get("outputs", {})))
        return join(refreshing + [text, "", "Apply complete! Resources: 0 added, 0 changed, 0 destroyed."])
    r = apply_plan(sess, d, tree, vars_, plan, destroy)
    pre = join(refreshing + [text]) + "\n\n" if (refreshing or text) else ""
    if isinstance(r, Result):
        return Result(pre + r.out, r.err, r.rc)
    return pre + r


def tf_output(sess, d, pos, o):
    _load(sess, d)
    st = d.load_state()
    outs = st.get("outputs", {})
    if pos:
        n = pos[0]
        if n not in outs:
            raise Fail(_box(f'Error: Output "{n}" not found\n\nThe output variable requested could not be found in the state file. If you recently added this to your configuration, be sure to run `terraform apply`, since the state won\'t be updated with new output variables until that command is run.'))
        v = outs[n]["value"]
        if o["json"]:
            return json.dumps(v)
        if o["raw"]:
            if isinstance(v, (list, dict)):
                raise Fail(_box("Error: Unsupported value for raw output\n\nThe -raw option only supports strings, numbers, and boolean values, but output value \"" + n + "\" is a list or object."))
            return Result(H._tostr(v), "", 0)
        return _fix_close(H.render_value(v))
    if not outs:
        return Result("", _box("Warning: No outputs found\n\nThe state file either has no outputs defined, or all the defined outputs are empty. Please define an output in your configuration with the `output` keyword and run `terraform refresh` for it to become available. If you are using interpolation, please verify the interpolated value is not empty. You can use the `terraform console` command to assist."), 0)
    if o["json"]:
        return json.dumps({k: {"sensitive": bool(v.get("sensitive")), "type": v.get("type", "string"), "value": v["value"]} for k, v in outs.items()}, indent=2)
    return _fix_close(join(f"{k} = {'<sensitive>' if v.get('sensitive') else H.render_value(v['value'])}" for k, v in sorted(outs.items())))


def _render_state_inst(addr, i):
    t, n = i["type"], i["name"]
    head = f"# {addr}:\n" + ("data " if i["mode"] == "data" else "resource ") + f"\"{t}\" \"{n}\" {{"
    blocks = {k for k, v in i["attrs"].items() if isinstance(v, list) and v and isinstance(v[0], dict)}
    body = [l_.replace("      ~ ", "    ", 1) for l_ in _render_attrs("~", i["attrs"], blocks, 4)]
    body = [re.sub(r"^(\s*)~ ", r"\1", l_) for l_ in body]
    return head + "\n" + _fix_close("\n".join(body)) + "\n}"


def _fix_close(text):
    """En «state show»/«output» los cierres van alineados con la clave (no con el +/~ del plan)."""
    return re.sub(r"(?m)^( *)  ([}\]]|EOT)$", r"\1\2", text)


def tf_state(sess, d, pos, o, use_lock):
    if not pos:
        return "Usage: terraform [global options] state <subcommand> [options] [args]\n\nSubcommands:\n    list, mv, pull, push, replace-provider, rm, show"
    verb, args = pos[0], pos[1:]
    _load(sess, d)
    st = d.load_state()
    insts = E.state_instances(st)
    if verb == "list":
        addrs = sorted(insts)
        if args:
            addrs = [a for a in addrs if _addr_match(a, args)]
        return join(addrs)
    if verb == "show":
        if not args:
            raise Fail(_box("Error: Exactly one argument expected.\n\nUsage: terraform state show [options] ADDRESS"))
        a = args[0]
        if a not in insts:
            raise Fail(_box(f'Error: No instance found for the given address!\n\nThis command requires that the address references one specific instance.\nTo view the available instances, use "terraform state list". Please modify\nthe address to reference a specific instance.'))
        return _render_state_inst(a, insts[a])
    if verb == "pull":
        return json.dumps(st, indent=2)
    if verb in ("rm", "mv"):
        d.acquire("OperationTypeInvalid", use_lock)
        if verb == "rm":
            if not args:
                raise Fail(_box("Error: Invalid target address\n\nAt least one address is required."))
            gone = [a for a in insts if _addr_match(a, args)]
            if not gone:
                raise Fail(_box(f"Error: Invalid target address\n\nNo matching objects found. To view the available instances, use \"terraform state list\"."))
            for a in gone:
                insts.pop(a)
            d.save_state(E.build_state(st, insts, st.get("outputs", {})))
            return join([f"Removed {a}" for a in gone] + [f"Successfully removed {len(gone)} resource instance(s)."])
        if len(args) != 2:
            raise Fail(_box("Error: Exactly two arguments expected.\n\nUsage: terraform state mv [options] SOURCE DESTINATION"))
        src, dst = args
        moved = {a: i for a, i in insts.items() if a == src or a.startswith(src + "[") or a.startswith(src + ".")}
        if not moved:
            raise Fail(_box(f'Error: Invalid source address\n\nCannot move {src}: does not match anything in the current state.'))
        for a, i in moved.items():
            na = dst + a[len(src):]
            if na in insts:
                raise Fail(_box(f"Error: Invalid target address\n\nCannot move to {na}: there is already a resource instance at that address in the current state."))
            insts.pop(a)
            m = re.match(r"^((?:module\.[\w-]+\.)*)(data\.)?([\w-]+)\.([\w-]+)(\[.*\])?$", na)
            i = dict(i)
            if m:
                i["module"] = m.group(1).rstrip(".")
                i["type"], i["name"] = m.group(3), m.group(4)
            insts[na] = i
        d.save_state(E.build_state(st, insts, st.get("outputs", {})))
        return f'Move "{src}" to "{dst}"\nSuccessfully moved {len(moved)} object(s).'
    if verb == "push":
        raise Fail(_box("Error: (simulador) state push deshabilitado: es peligroso; usa terraform import / state mv / state rm"))
    raise Fail(f'Terraform has no command named "state {verb}".')


def tf_show(sess, d, pos, o):
    if pos:
        pf = _plan_file_read(sess, pos[0])
        if pf is None:
            raise Fail(_box(f"Error: Failed to read the given file as a state or plan file\n\nstat {pos[0]}: no such file or directory"))
        tree = _load(sess, d)
        plan = make_plan(sess, d, tree, pf["vars"], destroy=pf["destroy"], targets=pf["targets"], replace=pf["replace"])
        plan["destroy_mode"] = pf["destroy"]
        if o["json"]:
            return json.dumps({"format_version": "1.2", "terraform_version": E.TF_VERSION,
                               "resource_changes": [{"address": c["addr"], "type": c["type"], "change": {"actions": [c["action"]] if c["action"] != "replace" else ["delete", "create"]}}
                                                    for c in plan["changes"]]}, indent=2)
        return render_plan(plan, d, pf["destroy"], show_drift=False)
    _load(sess, d)
    st = d.load_state()
    insts = E.state_instances(st)
    if o["json"]:
        return json.dumps(st, indent=2)
    if not insts:
        return "No state."
    parts = [_render_state_inst(a, i) for a, i in sorted(insts.items())]
    if st.get("outputs"):
        parts.append("\n\nOutputs:\n\n" + join(f"{k} = {'(sensitive value)' if v.get('sensitive') else H.render_value(v['value'])}" for k, v in sorted(st["outputs"].items())))
    return "\n\n".join(parts)


def tf_workspace(sess, d, pos, o):
    if not pos:
        return "Usage: terraform [global options] workspace\n\n  new, list, show, select and delete Terraform workspaces."
    verb, args = pos[0], pos[1:]
    cur = d.workspace
    if verb == "show":
        return cur
    tree = _load(sess, d)
    names = d.workspaces()
    if verb == "list":
        return join(("* " if n == cur else "  ") + n for n in names)
    if not args:
        raise Fail(_box(f"Error: Expected a single argument: NAME."))
    name = args[0]
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", name):
        raise Fail(_box(f'Error: Invalid workspace name "{name}"'))
    if verb == "new":
        if name in names:
            raise Fail(_box(f'Error: Workspace "{name}" already exists'))
        kind, key = d.state_key(name)
        if kind == "remote":
            d.store.put("tf.ws", key, {"created": now_iso()})
        else:
            d.write(key, json.dumps(E.empty_state(), indent=2))
        d.write(".terraform/environment", name)
        return f'Created and switched to workspace "{name}"!\n\nYou\'re now on a new, empty workspace. Workspaces isolate their state,\nso if you run "terraform plan" Terraform will not see any existing state\nfor this configuration.'
    if verb == "select":
        if name not in names:
            if "-or-create" in args:
                return tf_workspace(sess, d, ["new", name], o)
            raise Fail(_box(f'Error: Workspace "{name}" doesn\'t exist.\n\nYou can create this workspace with the "new" subcommand\nor include the "-or-create" flag with the "select" subcommand.'))
        d.write(".terraform/environment", name)
        return f'Switched to workspace "{name}".'
    if verb == "delete":
        if name == "default":
            raise Fail(_box('Error: Can\'t delete default state\n\nThe "default" workspace is not allowed to be deleted.'))
        if name == cur:
            raise Fail(_box(f'Error: Workspace "{name}" is your active workspace\n\nYou cannot delete the currently active workspace. Please switch\nto another workspace and try again.'))
        if name not in names:
            raise Fail(_box(f'Error: Workspace "{name}" doesn\'t exist.'))
        st = d.load_state(name)
        if st.get("resources") and not o["force"]:
            raise Fail(_box(f'Error: Workspace is not empty\n\nWorkspace "{name}" is currently tracking the following resource instances:\n' +
                            "\n".join(f"  - {a}" for a in E.state_instances(st)) + "\n\nDeleting this workspace would cause Terraform to lose track of any associated\nremote objects. Use -force to delete it anyway."))
        kind, key = d.state_key(name)
        if kind == "remote":
            d.store.delete("tf.remote", key)
            d.store.delete("tf.ws", key)
        else:
            try:
                d.vfs.remove(d.p(f"terraform.tfstate.d/{name}"), recursive=True)
            except Fail:
                pass
        return f'Deleted workspace "{name}"!'
    raise Fail(f'Terraform has no command named "workspace {verb}".')


def tf_import(sess, d, pos, o, use_lock):
    if len(pos) != 2:
        raise Fail(_box("Error: Invalid number of arguments\n\nThe import command expects two arguments: ADDR ID."))
    addr, rid = pos
    tree = _load(sess, d)
    vars_ = collect_vars(sess, d, tree, o)
    d.acquire("OperationTypeImport", use_lock)
    st = d.load_state()
    insts = E.state_instances(st)
    m = re.match(r"^((?:module\.[\w-]+\.)*)([\w-]+)\.([\w-]+)(\[.*\])?$", addr)
    if not m:
        raise Fail(_box(f'Error: Invalid address\n\n"{addr}" is not a valid resource address.'))
    if addr in insts:
        raise Fail(_box(f'Error: Resource already managed by Terraform\n\nTerraform is already managing a remote object for {addr}. To import to this\naddress you must first remove the existing object from the state.'))
    modpath = m.group(1).replace("module.", "").rstrip(".")
    cfg = tree.get(modpath)
    if cfg is None or f"{m.group(2)}.{m.group(3)}" not in cfg.resources:
        raise Fail(_box(f'Error: resource address "{addr}" does not exist in the configuration.\n\nBefore importing this resource, please create its configuration in the root module. For example:\n\nresource "{m.group(2)}" "{m.group(3)}" {{\n  # (resource arguments)\n}}'))
    real = d.store.get("tf.real", rid)
    if not real or real["type"] != m.group(2):
        raise Fail(_box(f'Error: Cannot import non-existent remote object\n\nWhile attempting to import an existing object to "{addr}", the provider\ndetected that no object exists with the given id. Only pre-existing objects\ncan be imported; check that the id is correct and that it is associated\nwith the provider\'s configured region or endpoint, or use\n"terraform apply" to create a new remote object for this resource.'))
    ex = E.Expander(tree, vars_, insts, d.workspace, d.path, d.vfs.read)
    ex.expand_all()
    i = ex.instances.get(addr) or {}
    insts[addr] = {"type": m.group(2), "name": m.group(3), "module": m.group(1).rstrip("."), "mode": "managed", "index": None, "attrs": copy.deepcopy(real["attrs"]),
                   "deps": i.get("deps", []), "x": {"cfg_keys": list(i.get("cfg_keys", []))}}
    d.save_state(E.build_state(st, insts, st.get("outputs", {})))
    return join([f"{addr}: Importing from ID \"{rid}\"...", f"{addr}: Import prepared!", f"  Prepared {m.group(2)} for import",
                 f"{addr}: Refreshing state... [id={rid}]", "", "\033[32mImport successful!\033[0m", "",
                 "The resources that were imported are shown above. These resources are now in", "your Terraform state and will henceforth be managed by Terraform."])


def tf_force_unlock(sess, d, pos, o):
    if not pos:
        raise Fail(_box("Error: Expected a single argument: LOCK_ID"))
    _load(sess, d)
    kind, key = d.state_key()
    lk = d.store.get("tf.lock", key) if kind == "remote" else None
    if not lk or lk["ID"] != pos[0]:
        raise Fail(_box(f"Error: Failed to unlock state: failed to retrieve lock info for lock ID \"{pos[0]}\": lock ID does not match existing lock" if lk else
                        "Error: Failed to unlock state: no lock found (el estado no está bloqueado)"))
    if not o["force"]:
        if not sess.interactive:
            raise Fail(_box("Error: Failed to unlock state: confirmation required (usa -force en modo no interactivo)"))
        ans = sess.readline("Do you really want to force-unlock?\n  Terraform will remove the lock on the remote state.\n  This will allow local Terraform commands to modify this state, even though it\n  may still be in use. Only 'yes' will be accepted to confirm.\n\n  Enter a value: ")
        if (ans or "").strip() != "yes":
            return "force-unlock cancelled."
    d.store.delete("tf.lock", key)
    return "\033[32mTerraform state has been successfully unlocked!\033[0m\n\nThe state has been unlocked, and Terraform commands should now be able to\nobtain a new lock on the remote state."


def tf_taint(sess, d, verb, pos):
    if not pos:
        raise Fail(_box("Error: Invalid address: the address is required."))
    _load(sess, d)
    st = d.load_state()
    insts = E.state_instances(st)
    a = pos[0]
    if a not in insts:
        raise Fail(_box(f'Error: No such resource instance\n\nThere is no resource instance in the state with the address {a}. If the resource configuration has just been added, you must run "terraform apply" once to create the corresponding instance(s) before they can be tainted.'))
    x = dict(insts[a].get("x") or {})
    if verb == "taint":
        x["tainted"] = True
    else:
        if not x.get("tainted"):
            raise Fail(_box(f"Error: Resource instance is not tainted\n\nResource instance {a} is not currently tainted, and so it cannot be untainted."))
        x.pop("tainted", None)
    insts[a] = dict(insts[a], x=x)
    d.save_state(E.build_state(st, insts, st.get("outputs", {})))
    return f"Resource instance {a} has been marked as {'tainted' if verb == 'taint' else 'untainted'}."


def tf_providers(sess, d):
    tree = _load(sess, d, check_init=False)
    lines = ["", "Providers required by configuration:", "."]

    def prov_lines(cfg, pre):
        out = []
        for n in sorted(cfg.provider_names()):
            c_ = (cfg.required_providers.get(n) or {}).get("version", "")
            out.append(f"provider[registry.terraform.io/{E.provider_source(n, cfg)}]" + (f" {c_}" if c_ else ""))
        return out
    items = prov_lines(tree[""], "")
    mods = [k for k in tree if k and "." not in k]
    allitems = [(x, None) for x in items] + [(f"module.{m}", m) for m in mods]
    for idx, (x, m) in enumerate(allitems):
        last = idx == len(allitems) - 1
        lines.append(("└── " if last else "├── ") + x)
        if m:
            sub = prov_lines(tree[m], "")
            for j, y in enumerate(sub):
                lines.append(("    " if last else "│   ") + ("└── " if j == len(sub) - 1 else "├── ") + y)
    st = d.load_state() if d.backend_cfg() or d.vfs.isfile(d.p("terraform.tfstate")) else {"resources": []}
    used = sorted({r.get("provider", "") for r in st.get("resources", [])})
    if used:
        lines += ["", "Providers required by state:", ""] + [f"    {u}" for u in used]
    return join(lines)


def tf_graph(sess, d):
    tree = _load(sess, d)
    ex = E.Expander(tree, {k: H.UNKNOWN for k, b in tree[""].variables.items() if "default" not in b.body.attrs}, {}, d.workspace, d.path, d.vfs.read)
    try:
        ex.expand_all()
    except Fail:
        pass
    lines = ["digraph G {", "  rankdir = \"RL\";", "  node [shape = rect, fontname = \"sans-serif\"];"]
    for a, i in sorted(ex.instances.items()):
        lines.append(f'  "{a}" [label="{a}"];')
    for a, i in sorted(ex.instances.items()):
        for dd in i["deps"]:
            for b in ex.instances:
                if b == dd or b.startswith(dd + "[") or b.startswith(dd + "."):
                    lines.append(f'  "{a}" -> "{b}";')
    lines.append("}")
    return join(lines)


# ====================================================================== Ansible (comandos en _ansible.py)
from . import _ansible  # noqa: E402,F401  (registra ansible, ansible-playbook, ansible-galaxy, ansible-vault, ansible-lint, ansible-inventory, awx)


# =========================================================================================== tareas y quiz (OpenShift, GitOps y secretos, IaC)
def _register_training():
    """Añade tareas/preguntas a cmds/training.py sin editarlo (se extienden sus listas al importar)."""
    from . import training as TR
    from . import _platform as P2

    def route_edge(s):
        r = s.store.get("Route", "catalog", "tienda", "ocp-prod") or {}
        return (r.get("spec", {}).get("tls") or {}).get("termination") == "edge"

    def argo_synced(s):
        a = s.store.get("Application", "webapp", "argocd", "aks-dev") or {}
        st = a.get("status") or {}
        return (st.get("sync") or {}).get("status") == "Synced" and (st.get("health") or {}).get("status") == "Healthy"

    def es_ready(s):
        return any(P2.cond(x, "Ready") == "True" for x in s.store.list("ExternalSecret", None, "aks-dev"))

    def velero_web(s):
        return any((b.get("status") or {}).get("phase") == "Completed" and "web" in (b.get("spec") or {}).get("includedNamespaces", [])
                   for b in s.store.list("Backup", None, "aks-dev"))

    def tf_dev(s):
        p = f"{s.home}/repos/infra-terraform/envs/dev/terraform.tfstate"
        return s.wvfs().isfile(p) and "azurerm_kubernetes_cluster" in s.wvfs().read(p)

    def tf_prod(s):
        st = s.store.get("tf.remote", PROD_KEY) or {}
        return not s.store.get("tf.lock", PROD_KEY) and any(r.get("type") == "azurerm_resource_group" and r.get("name") == "legacy" for r in st.get("resources", []))

    def an_common(s):
        v = VFS(s.conn, s.uid, "server:rhel9-app01")
        return v.isfile("/etc/chrony.conf") and "Ansible managed" in v.read("/etc/chrony.conf") and v.isfile("/etc/motd") and "Responsable" in v.read("/etc/motd")

    def awx_db(s):
        return any(j.get("job_template") == 12 and j.get("status") == "successful" for j in s.store.list("awx.job"))

    tasks = [
        ("T19", "OpenShift", "Protege la Route 'catalog' del proyecto tienda en ocp-prod con terminación TLS edge (oc create route edge / oc patch)", route_edge),
        ("T20", "GitOps y secretos", "Crea en Argo CD (aks-dev) la Application 'webapp' y déjala Synced y Healthy (argocd app create/sync)", argo_synced),
        ("T21", "GitOps y secretos", "Sincroniza un secreto de Vault en aks-dev con un ExternalSecret en estado Ready (ver ~/platform/examples)", es_ready),
        ("T22", "GitOps y secretos", "Haz un backup de Velero completado del namespace web en aks-dev (velero backup create --include-namespaces web)", velero_web),
        ("T23", "IaC y automatización", "Aplica ~/repos/infra-terraform/envs/dev (init, plan -out, apply) hasta tener el AKS en el estado", tf_dev),
        ("T24", "IaC y automatización", "En envs/prod: libera el bloqueo huérfano e importa rg-tienda-legacy al estado remoto (force-unlock, import)", tf_prod),
        ("T25", "IaC y automatización", "Aplica el baseline de Ansible (playbooks/common.yml) en rhel9-app01: chrony y motd gestionados", an_common),
        ("T26", "IaC y automatización", "Lanza con éxito el job template 'Base de datos' en AAP (awx job_templates launch 12 --monitor)", awx_db),
    ]
    have = {t[0] for t in TR.TASKS}
    TR.TASKS.extend(t for t in tasks if t[0] not in have)
    quiz = [
        ("ocp-1", "OpenShift", "¿Qué aporta una Route de OpenShift frente a un Service ClusterIP?",
         ["Balanceo interno entre pods", "Exposición HTTP/HTTPS externa por el router (HAProxy) con hostname y terminación TLS edge/passthrough/reencrypt", "Almacenamiento persistente", "Escalado automático"], 1),
        ("ocp-2", "OpenShift", "Un pod en OpenShift falla con 'unable to validate against any security context constraint' al ejecutarse como root. Solución preferible:",
         ["Dar la SCC anyuid/privileged a todo el proyecto", "Adaptar la imagen para ejecutarse con UID arbitrario (restricted-v2) y, sólo si es imprescindible, una SCC a un ServiceAccount dedicado", "Desactivar SELinux en los nodos", "Usar un Deployment en lugar de un DeploymentConfig"], 1),
        ("gitops-1", "GitOps y secretos", "Una Application de Argo CD con syncPolicy automated + selfHeal. Alguien escala a mano el Deployment. ¿Qué ocurre?",
         ["El cambio se queda", "Argo CD detecta la deriva y revierte al estado declarado en Git", "Argo CD borra la Application", "Se crea un PR automático"], 1),
        ("gitops-2", "GitOps y secretos", "¿Por qué no guardar Secrets de Kubernetes en claro en Git aunque el repo sea privado?",
         ["Porque Git no admite YAML", "Base64 no es cifrado: cualquiera con acceso al repo (o a su historial) ve el secreto; usa Sealed Secrets, ESO+Vault o SOPS", "Porque Argo CD no los aplica", "Por tamaño"], 1),
        ("gitops-3", "GitOps y secretos", "Un ExternalSecret no crea el Secret y su condición dice 'could not get provider client'. ¿Qué revisas primero?",
         ["El tamaño del Secret", "El (Cluster)SecretStore: servidor de Vault, método de auth (rol kubernetes y ServiceAccount) y su condición Ready", "El HPA", "La versión de kubectl"], 1),
        ("iac-1", "IaC y automatización", "'terraform plan' falla con 'Error acquiring the state lock' y el ID corresponde a un job de CI que murió. Qué haces:",
         ["Borrar el fichero de estado", "Confirmar que no hay ningún apply en curso y ejecutar terraform force-unlock <ID>", "Usar siempre -lock=false", "terraform init -reconfigure"], 1),
        ("iac-2", "IaC y automatización", "El plan quiere CREAR un recurso que ya existe en la nube (creado a mano). Lo correcto es:",
         ["Borrarlo a mano y dejar que Terraform lo cree", "Importarlo al estado (terraform import o bloque import) y ajustar el código hasta que el plan no tenga cambios", "Renombrarlo en el código", "terraform taint"], 1),
        ("iac-3", "IaC y automatización", "Ejecutas el mismo playbook de Ansible dos veces seguidas. ¿Qué esperas en la segunda?",
         ["changed igual que en la primera", "changed=0: los módulos son idempotentes y sólo cambian lo que difiere del estado deseado", "Que falle", "Que reinstale todos los paquetes"], 1),
        ("iac-4", "IaC y automatización", "¿Para qué sirve 'ansible-playbook --check --diff'?",
         ["Para ejecutar más rápido", "Para simular la ejecución (dry-run) mostrando las diferencias que se aplicarían, sin cambiar nada", "Para comprobar la sintaxis YAML únicamente", "Para cifrar variables"], 1),
    ]
    haveq = {q[0] for q in TR.QUIZ}
    TR.QUIZ.extend(q for q in quiz if q[0] not in haveq)


_register_training()
