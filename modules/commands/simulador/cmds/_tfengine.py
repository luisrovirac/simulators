"""Motor de Terraform del simulador: carga de configuración, expansión de módulos/count/for_each,
plan (refresh + diff), apply/destroy con estado JSON (formato v4) y «realidad» del proveedor (deriva, import)."""
import copy
import json
import posixpath
import random
import re

from . import _hcl as H
from ..util import Fail, sha, now_iso

TF_VERSION = "1.8.5"
SUB = "0b6f3c2e-5a1d-4c7e-9f21-3d8e7a6b1c90"
TENANT = "72f988bf-86f1-41af-91ab-2d7cd011db47"
ACCOUNT = "123456789012"

PROVIDER_VERSIONS = {
    "hashicorp/azurerm": ["3.99.0", "3.110.0", "3.116.0", "4.0.1", "4.3.0"],
    "hashicorp/aws": ["5.40.0", "5.60.0", "5.70.0"],
    "hashicorp/google": ["5.30.0", "5.40.0", "5.44.0", "6.0.0", "6.4.0"],
    "hashicorp/random": ["3.6.0", "3.6.2"],
    "hashicorp/kubernetes": ["2.30.0", "2.31.0"],
    "hashicorp/helm": ["2.13.0", "2.14.0"],
    "hashicorp/null": ["3.2.2"], "hashicorp/local": ["2.5.1"], "hashicorp/tls": ["4.0.5"],
}

# tipo -> (obligatorios, fuerzan reemplazo, calculados, bloques anidados conocidos, lento)
SCHEMA = {
    "azurerm_resource_group": (["name", "location"], ["name", "location"], ["id"], [], False),
    "azurerm_virtual_network": (["name", "location", "resource_group_name", "address_space"], ["name", "location", "resource_group_name"], ["id", "guid"], ["subnet"], False),
    "azurerm_subnet": (["name", "resource_group_name", "virtual_network_name", "address_prefixes"], ["name", "resource_group_name", "virtual_network_name"], ["id"], ["delegation"], False),
    "azurerm_storage_account": (["name", "resource_group_name", "location", "account_tier", "account_replication_type"], ["name", "resource_group_name", "location", "account_tier"],
                                ["id", "primary_blob_endpoint", "primary_access_key"], ["blob_properties", "network_rules"], False),
    "azurerm_log_analytics_workspace": (["name", "location", "resource_group_name"], ["name", "location", "resource_group_name"], ["id", "workspace_id", "primary_shared_key"], [], False),
    "azurerm_kubernetes_cluster": (["name", "location", "resource_group_name"], ["name", "location", "resource_group_name", "dns_prefix"],
                                   ["id", "fqdn", "kube_config_raw", "node_resource_group", "oidc_issuer_url"], ["default_node_pool", "identity", "network_profile", "oms_agent", "azure_active_directory_role_based_access_control"], True),
    "azurerm_kubernetes_cluster_node_pool": (["name", "kubernetes_cluster_id", "vm_size"], ["name", "kubernetes_cluster_id", "vm_size", "vnet_subnet_id"], ["id"], [], True),
    "random_string": (["length"], ["length", "special", "upper", "lower", "numeric", "keepers"], ["id", "result"], [], False),
    "random_password": (["length"], ["length", "special", "keepers"], ["id", "result"], [], False),
    "random_id": (["byte_length"], ["byte_length", "keepers"], ["id", "hex", "b64_url"], [], False),
    "google_compute_network": (["name"], ["name", "project", "auto_create_subnetworks"], ["id", "self_link"], [], False),
    "google_compute_subnetwork": (["name", "network", "ip_cidr_range"], ["name", "project", "region", "network"], ["id", "self_link", "gateway_address"], ["secondary_ip_range"], False),
    "google_container_cluster": (["name"], ["name", "project", "location", "network", "subnetwork"], ["id", "endpoint", "master_version", "self_link"],
                                 ["private_cluster_config", "node_config", "ip_allocation_policy", "workload_identity_config", "master_authorized_networks_config"], True),
    "google_container_node_pool": (["cluster"], ["name", "project", "location", "cluster"], ["id", "instance_group_urls"], ["node_config", "autoscaling", "management"], True),
    "aws_vpc": (["cidr_block"], ["cidr_block"], ["id", "arn", "default_security_group_id", "main_route_table_id"], [], False),
    "aws_subnet": (["vpc_id", "cidr_block"], ["vpc_id", "cidr_block", "availability_zone"], ["id", "arn"], [], False),
    "aws_internet_gateway": ([], [], ["id", "arn"], [], False),
    "aws_iam_role": (["assume_role_policy"], ["name"], ["id", "arn", "unique_id"], ["inline_policy"], False),
    "aws_eks_cluster": (["name", "role_arn"], ["name"], ["id", "arn", "endpoint", "status", "platform_version", "certificate_authority"], ["vpc_config", "access_config", "kubernetes_network_config"], True),
    "aws_eks_node_group": (["cluster_name", "node_role_arn", "subnet_ids"], ["cluster_name", "node_group_name", "instance_types", "subnet_ids"], ["id", "arn", "status"],
                           ["scaling_config", "update_config", "launch_template", "remote_access"], True),
    "aws_s3_bucket": ([], ["bucket"], ["id", "arn", "bucket_domain_name", "region"], [], False),
    "aws_security_group": ([], ["name", "vpc_id"], ["id", "arn", "owner_id"], ["ingress", "egress"], False),
    "aws_instance": (["ami", "instance_type"], ["ami", "subnet_id", "availability_zone"], ["id", "arn", "private_ip", "public_ip"], ["root_block_device", "ebs_block_device"], False),
    "null_resource": ([], ["triggers"], ["id"], [], False),
    "local_file": (["filename"], ["filename", "content"], ["id"], [], False),
}
DATA = {
    "azurerm_client_config": lambda a: {"id": "Y2xpZW50Q29uZmlncw==", "tenant_id": TENANT, "subscription_id": SUB, "client_id": "04b07795-8ddb-461a-bbee-02f9e1bf7b46", "object_id": "9d5b1e1c-2c3a-4f1e-8d3e-0a7b9c6d5e4f"},
    "azurerm_subscription": lambda a: {"id": f"/subscriptions/{SUB}", "subscription_id": SUB, "display_name": "Tienda - Producción", "tenant_id": TENANT},
    "azurerm_resource_group": lambda a: {"id": f"/subscriptions/{SUB}/resourceGroups/{a.get('name')}", "name": a.get("name"), "location": "westeurope", "tags": {}},
    "aws_caller_identity": lambda a: {"id": ACCOUNT, "account_id": ACCOUNT, "arn": f"arn:aws:iam::{ACCOUNT}:user/terraform", "user_id": "AIDA" + sha("tf", 16).upper()},
    "aws_region": lambda a: {"id": "eu-west-1", "name": "eu-west-1", "description": "Europe (Ireland)"},
    "aws_availability_zones": lambda a: {"id": "eu-west-1", "names": ["eu-west-1a", "eu-west-1b", "eu-west-1c"], "state": a.get("state", "available")},
    "google_client_config": lambda a: {"id": "projects/tienda-dev-412010/regions/europe-west1", "project": "tienda-dev-412010", "region": "europe-west1", "access_token": "ya29." + sha("tok", 40)},
    "google_project": lambda a: {"id": "projects/tienda-dev-412010", "project_id": "tienda-dev-412010", "number": "481516234200"},
}
SENSITIVE_ATTRS = {"kube_config_raw", "primary_access_key", "primary_shared_key", "result_password"}


class Unsupported(Fail):
    pass


def _err(msg, rc=1):
    return Fail(msg.rstrip() + "\n", rc)


# =========================================================================================== configuración
class ModuleConfig:
    def __init__(self, vfs, path):
        self.vfs, self.path = vfs, path
        self.variables, self.locals, self.outputs = {}, {}, {}
        self.resources, self.data, self.modules = {}, {}, {}
        self.providers, self.required_providers, self.backend = [], {}, None
        self.required_version = None
        self.imports = []
        self.files = []
        if not vfs.isdir(path):
            raise _err(f"Error: Unreadable module directory\n\nUnable to evaluate directory symlink: lstat {path}: no such file or directory")
        names = sorted(n for n in vfs.listdir(path) if n.endswith(".tf") and vfs.isfile(f"{path}/{n}"))
        for n in names:
            src = vfs.read(f"{path}/{n}")
            self.files.append(n)
            body = H.parse(src, n)
            if body.attrs:
                nm, (e, ln) = next(iter(body.attrs.items()))
                raise _err(f'Error: Unsupported argument\n\n  on {n} line {ln}:\n  An argument named "{nm}" is not expected here.')
            for b in body.blocks:
                self._add(b, n)

    def _add(self, b, fname):
        t, L = b.type, b.labels
        where = f"{fname} line {b.line}"
        if t == "variable":
            self._uniq(self.variables, L[0], "variable", where)
            self.variables[L[0]] = b
        elif t == "locals":
            for k, (e, ln) in b.body.attrs.items():
                if k in self.locals:
                    raise _err(f'Error: Duplicate local value definition\n\n  on {fname} line {ln}:\n  A local value named "{k}" was already defined.')
                self.locals[k] = (e, fname)
        elif t == "output":
            self._uniq(self.outputs, L[0], "output", where)
            if "value" not in b.body.attrs:
                raise _err(f'Error: Missing required argument\n\n  on {where}, in output "{L[0]}":\n  The argument "value" is required, but no definition was found.')
            self.outputs[L[0]] = b
        elif t == "resource":
            if len(L) != 2:
                raise _err(f'Error: Missing name for resource\n\n  on {where}:\n  All resource blocks must have 2 labels (type, name).')
            self._uniq(self.resources, f"{L[0]}.{L[1]}", "resource", where)
            self.resources[f"{L[0]}.{L[1]}"] = b
        elif t == "data":
            self.data[f"{L[0]}.{L[1]}"] = b
        elif t == "module":
            self._uniq(self.modules, L[0], "module call", where)
            if "source" not in b.body.attrs:
                raise _err(f'Error: Missing required argument\n\n  on {where}, in module "{L[0]}":\n  The argument "source" is required, but no definition was found.')
            self.modules[L[0]] = b
        elif t == "provider":
            self.providers.append(b)
        elif t == "terraform":
            for rp in b.body.blocks_of("required_providers"):
                for name, (e, ln) in rp.body.attrs.items():
                    v = H.evaluate(e, H.Scope(lambda p, l: None))
                    self.required_providers[name] = v if isinstance(v, dict) else {"version": v}
            for be in b.body.blocks_of("backend"):
                self.backend = (be.labels[0], {k: H.evaluate(e, H.Scope(lambda p, l: None)) for k, (e, _) in be.body.attrs.items()})
            if "required_version" in b.body.attrs:
                self.required_version = H.evaluate(b.body.attrs["required_version"][0], H.Scope(lambda p, l: None))
        elif t == "import":
            self.imports.append(b)
        elif t in ("moved", "check", "removed"):
            pass
        else:
            raise _err(f'Error: Unsupported block type\n\n  on {where}:\n  Blocks of type "{t}" are not expected here.')

    @staticmethod
    def _uniq(d, k, what, where):
        if k in d:
            raise _err(f'Error: Duplicate {what} "{k}" configuration\n\n  on {where}:\n  A {what} named "{k}" was already declared. Names must be unique per module.')

    def provider_names(self):
        names = set(self.required_providers)
        for r in list(self.resources) + list(self.data):
            names.add(r.split("_")[0])
        for p in self.providers:
            names.add(p.labels[0])
        return names


def provider_source(name, cfg):
    rp = cfg.required_providers.get(name) or {}
    return rp.get("source", f"hashicorp/{name}")


def resolve_module_source(parent_path, src):
    if src.startswith(("./", "../")):
        return posixpath.normpath(posixpath.join(parent_path, src)), "local"
    return src, "registry"


def load_tree(vfs, root, installed=None, check_installed=True):
    """Carga el módulo raíz y sus hijos. installed: modules.json de .terraform (None = no inicializado)."""
    cfg = ModuleConfig(vfs, root)
    tree = {"": cfg}

    def walk(c, prefix):
        for name, b in c.modules.items():
            src = H.evaluate(b.body.attrs["source"][0], H.Scope(lambda p, l: None))
            key = (prefix + "." if prefix else "") + name
            path, kind = resolve_module_source(c.path, src)
            if check_installed and (installed is None or key not in installed):
                raise _err(f'Error: Module not installed\n\n  on {b.fname} line {b.line}:\n  This module is not yet installed. Run "terraform init" to install all modules required by this configuration.')
            if kind == "registry":
                path = installed[key]["Dir"] if installed and key in installed else path
            sub = ModuleConfig(vfs, path)
            tree[key] = sub
            walk(sub, key)
    walk(cfg, "")
    return tree


# =========================================================================================== versiones
def _vt(v):
    return tuple(int(x) for x in v.split("."))


def version_ok(v, constraint):
    if not constraint:
        return True
    for c in constraint.split(","):
        c = c.strip()
        m = re.match(r"(~>|>=|<=|!=|>|<|=)?\s*([\d.]+)", c)
        if not m:
            continue
        op, want = m.group(1) or "=", m.group(2)
        a, w = _vt(v), _vt(want)
        w3 = w + (0,) * (3 - len(w))
        if op == "~>":
            if a < w3:
                return False
            parts = list(w)
            upper = (parts[0] + 1,) if len(parts) <= 2 else (parts[0], parts[1] + 1)
            if len(parts) <= 2:
                if a[0] >= upper[0]:
                    return False
            elif (a[0], a[1]) >= upper:
                return False
        elif op == ">=" and a < w3 or op == ">" and a <= w3 or op == "<=" and a > w3 or op == "<" and a >= w3 or op == "=" and a != w3 or op == "!=" and a == w3:
            return False
    return True


def pick_version(source, constraint):
    avail = PROVIDER_VERSIONS.get(source)
    if avail is None:
        return None
    ok = [v for v in avail if version_ok(v, constraint)]
    return ok[-1] if ok else False


# =========================================================================================== estado
def empty_state():
    return {"version": 4, "terraform_version": TF_VERSION, "serial": 0, "lineage": sha(now_iso() + str(random.random()), 8) + "-" + sha(now_iso(), 4) + "-4" + sha("l", 3) + "-a" + sha("m", 3) + "-" + sha("n", 12),
            "outputs": {}, "resources": []}


def state_instances(st):
    """dict addr -> registro plano."""
    out = {}
    for r in st.get("resources", []):
        base = (r["module"] + "." if r.get("module") else "") + ("data." if r["mode"] == "data" else "") + f"{r['type']}.{r['name']}"
        for inst in r.get("instances", []):
            ik = inst.get("index_key")
            addr = base + ("" if ik is None else (f"[{ik}]" if isinstance(ik, int) else f'["{ik}"]'))
            out[addr] = {"type": r["type"], "name": r["name"], "module": r.get("module", ""), "mode": r["mode"], "index": ik,
                         "attrs": inst.get("attributes", {}), "deps": inst.get("dependencies", []), "x": inst.get("x-sim", {}),
                         "provider": r.get("provider")}
    return out


def build_state(st, insts, outputs):
    groups = {}
    for addr, i in insts.items():
        key = (i["module"], i["mode"], i["type"], i["name"])
        g = groups.setdefault(key, {"mode": i["mode"], "type": i["type"], "name": i["name"],
                                    "provider": i.get("provider") or f'provider["registry.terraform.io/hashicorp/{i["type"].split("_")[0]}"]', "instances": []})
        if i["module"]:
            g["module"] = i["module"]
        inst = {"schema_version": 0, "attributes": i["attrs"], "sensitive_attributes": [], "dependencies": sorted(i.get("deps", []))}
        if i["index"] is not None:
            inst["index_key"] = i["index"]
        if i.get("x"):
            inst["x-sim"] = i["x"]
        g["instances"].append(inst)
    res = []
    for k in sorted(groups, key=lambda k: (k[0], k[1] != "data", k[2], k[3])):
        g = groups[k]
        if "module" in g:
            g = {"module": g["module"], **{x: y for x, y in g.items() if x != "module"}}
        res.append(g)
    st = dict(st)
    st["resources"] = res
    st["outputs"] = outputs
    st["terraform_version"] = TF_VERSION
    return st


# =========================================================================================== evaluación
class Expander:
    """Evalúa la configuración contra un estado: produce instancias deseadas y valores planificados."""

    def __init__(self, tree, var_values, state_insts, workspace, root_path, read_file, replace=(), destroy=False):
        self.tree, self.vars, self.state = tree, var_values, state_insts
        self.workspace, self.root_path, self.read_file = workspace, root_path, read_file
        self.replace = set(replace)
        self.memo, self.stack = {}, []
        self.instances = {}          # addr -> deseado
        self.module_inputs = {"": var_values}
        self.destroy = destroy

    # ---------------------------------------------------------------- utilidades
    def scope(self, mod, fname, extra=None):
        return H.Scope(lambda path, line: self.resolve(mod, path, line, fname, extra), fname, dict(extra or {}), lambda p: self._file(mod, p))

    def _file(self, mod, p):
        base = self.tree[mod].path
        full = p if p.startswith("/") else posixpath.normpath(posixpath.join(base, p.replace("${path.module}", base)))
        try:
            return self.read_file(full)
        except Fail:
            raise _err(f'Error: Invalid function argument\n\n  Invalid value for "path" parameter: no file exists at "{p}"; this function works only with files that are distributed as part of the configuration source code.')

    def _guard(self, key):
        if key in self.stack:
            cyc = self.stack[self.stack.index(key):] + [key]
            raise _err("Error: Cycle: " + ", ".join(c.split("|", 1)[1] for c in cyc))
        self.stack.append(key)

    def resolve(self, mod, path, line, fname, extra):
        root = path[0]
        cfg = self.tree[mod]
        if extra and root in extra:
            return extra[root]
        if root == "var":
            return VarProxy(self, mod, fname)
        if root == "local":
            return LocalProxy(self, mod, fname)
        if root == "module":
            return ModuleProxy(self, mod, fname)
        if root == "data":
            return DataProxy(self, mod, fname)
        if root == "path":
            return {"module": cfg.path, "root": self.root_path, "cwd": self.root_path}
        if root == "terraform":
            return {"workspace": self.workspace}
        if root in ("count", "each", "self"):
            raise _err(f'Error: Reference to "{root}" in non-{"counted" if root == "count" else "for_each"} context\n\n  on {fname} line {line}:\n  The "{root}" object can be used only in "resource" and "data" blocks, and only when the "{"count" if root == "count" else "for_each"}" argument is set.')
        # tipo de recurso
        return ResourceTypeProxy(self, mod, root, fname, line)

    # ---------------------------------------------------------------- variables / locals / outputs
    def var(self, mod, name, fname):
        cfg = self.tree[mod]
        if name not in cfg.variables:
            raise _err(f'Error: Reference to undeclared input variable\n\n  on {fname}:\n  An input variable with the name "{name}" has not been declared. This variable can be declared with a variable "{name}" {{}} block.')
        key = f"{mod}|var.{name}"
        if key in self.memo:
            return self.memo[key]
        b = cfg.variables[name]
        inputs = self.module_inputs.get(mod, {})
        if name in inputs:
            v = inputs[name]
            if isinstance(v, tuple) and v and v[0] == "__expr__":
                v = H.evaluate(v[1], v[2])
        elif "default" in b.body.attrs:
            v = H.evaluate(b.body.attrs["default"][0], H.Scope(lambda p, l: None))
        else:
            if mod:
                raise _err(f'Error: Missing required argument\n\n  on {b.fname} line {b.line}:\n  The argument "{name}" is required, but no definition was found. (module.{mod})')
            raise _err(f'Error: No value for required variable\n\n  on {b.fname} line {b.line}:\n  The root module input variable "{name}" is not set, and has no default value. Use a -var or -var-file command line argument to provide a value for this variable.')
        v = self._typed(b, v, name)
        for vb in b.body.blocks_of("validation"):
            ok = H.evaluate(vb.body.attrs["condition"][0], H.Scope(lambda p, l: {"var": {name: v}}.get(p[0]) if p[0] == "var" else None, b.fname))
            if ok is False:
                msg = H.evaluate(vb.body.attrs["error_message"][0], H.Scope(lambda p, l: None)) if "error_message" in vb.body.attrs else "Invalid value"
                raise _err(f"Error: Invalid value for variable\n\n  on {b.fname} line {vb.line}:\n  {msg}\n\nThis was checked by the validation rule at {b.fname}:{vb.line}.")
        self.memo[key] = v
        return v

    def _typed(self, b, v, name):
        if "type" not in b.body.attrs or v is None or v is H.UNKNOWN:
            return v
        t = b.body.attrs["type"][0]
        tname = t[1] if t[0] == "ref" else (t[1] if t[0] == "call" else "")
        try:
            if tname == "number" and not isinstance(v, (int, float)):
                return int(v) if re.fullmatch(r"-?\d+", str(v)) else float(v)
            if tname == "string" and isinstance(v, (list, dict)):
                raise ValueError
            if tname == "bool" and isinstance(v, str):
                if v not in ("true", "false"):
                    raise ValueError
                return v == "true"
            if tname in ("list", "set") and not isinstance(v, list):
                raise ValueError
            if tname == "map" and not isinstance(v, dict):
                raise ValueError
        except (ValueError, TypeError):
            raise _err(f'Error: Invalid value for input variable\n\n  on {b.fname} line {b.line}:\n  The given value is not suitable for var.{name} declared at {b.fname}:{b.line}: {tname} required.')
        return v

    def local(self, mod, name, fname):
        cfg = self.tree[mod]
        if name not in cfg.locals:
            raise _err(f'Error: Reference to undeclared local value\n\n  on {fname}:\n  A local value with the name "{name}" has not been declared.')
        key = f"{mod}|local.{name}"
        if key in self.memo:
            return self.memo[key]
        self._guard(key)
        e, fn = cfg.locals[name]
        v = H.evaluate(e, self.scope(mod, fn))
        self.stack.pop()
        self.memo[key] = v
        return v

    def module_outputs(self, mod, name, fname):
        cfg = self.tree[mod]
        child = (mod + "." if mod else "") + name
        if name not in cfg.modules:
            raise _err(f'Error: Reference to undeclared module\n\n  on {fname}:\n  No module call named "{name}" is declared in {"the root module" if not mod else "module." + mod}.')
        key = f"{mod}|module.{name}"
        if key in self.memo:
            return self.memo[key]
        self._guard(key)
        self._setup_module(mod, name)
        out = {}
        ccfg = self.tree[child]
        for oname, ob in ccfg.outputs.items():
            out[oname] = H.evaluate(ob.body.attrs["value"][0], self.scope(child, ob.fname))
        self.stack.pop()
        self.memo[key] = out
        return out

    def _setup_module(self, mod, name):
        child = (mod + "." if mod else "") + name
        if child in self.module_inputs:
            return
        cfg = self.tree[mod]
        b = cfg.modules[name]
        ccfg = self.tree[child]
        inputs = {}
        for k, (e, ln) in b.body.attrs.items():
            if k in ("source", "version", "providers", "depends_on", "count", "for_each"):
                continue
            if k not in ccfg.variables:
                raise _err(f'Error: Unsupported argument\n\n  on {b.fname} line {ln}, in module "{name}":\n  An argument named "{k}" is not expected here.')
            inputs[k] = ("__expr__", e, self.scope(mod, b.fname))
        self.module_inputs[child] = inputs

    # ---------------------------------------------------------------- recursos
    def resource(self, mod, rtype, rname, fname, line, data=False):
        cfg = self.tree[mod]
        key_cfg = f"{rtype}.{rname}"
        coll = cfg.data if data else cfg.resources
        if key_cfg not in coll:
            raise _err(f'Error: Reference to undeclared resource\n\n  on {fname} line {line}:\n  A {"data" if data else "managed"} resource "{rtype}" "{rname}" has not been declared in {"the root module" if not mod else "module." + mod}.')
        key = f"{mod}|{'data.' if data else ''}{key_cfg}"
        if key in self.memo:
            return self.memo[key]
        self._guard(key)
        b = coll[key_cfg]
        base = (mod and "module." + mod.replace(".", ".module.") + ".") + ("data." if data else "") + key_cfg
        sc = self.scope(mod, b.fname)
        if "count" in b.body.attrs and "for_each" in b.body.attrs:
            raise _err(f'Error: Invalid combination of "count" and "for_each"\n\n  on {b.fname} line {b.line}')
        if "count" in b.body.attrs:
            n = H.evaluate(b.body.attrs["count"][0], sc)
            if n is H.UNKNOWN and getattr(self, "validate", False):
                n = 1
            if n is H.UNKNOWN:
                raise _err(f'Error: Invalid count argument\n\n  on {b.fname} line {b.body.attrs["count"][1]}:\n  The "count" value depends on resource attributes that cannot be determined until apply, so Terraform cannot predict how many instances will be created. To work around this, use the -target argument to first apply only the resources that the count depends on.')
            keys = [(i, {"count": {"index": i}}) for i in range(int(n))]
            result = []
        elif "for_each" in b.body.attrs:
            fe = H.evaluate(b.body.attrs["for_each"][0], sc)
            if fe is H.UNKNOWN and getattr(self, "validate", False):
                fe = {"k": H.UNKNOWN}
            if fe is H.UNKNOWN or H.is_unknown(list(fe) if isinstance(fe, list) else list((fe or {}).keys())):
                raise _err(f'Error: Invalid for_each argument\n\n  on {b.fname} line {b.body.attrs["for_each"][1]}:\n  The "for_each" set includes values derived from resource attributes that cannot be determined until apply.')
            if isinstance(fe, list):
                fe = {str(x): x for x in fe}
            keys = [(k, {"each": {"key": k, "value": v}}) for k, v in fe.items()]
            result = {}
        else:
            keys = [(None, {})]
            result = None
        for idx, extra in keys:
            addr = base + ("" if idx is None else (f"[{idx}]" if isinstance(idx, int) else f'["{idx}"]'))
            sc2 = self.scope(mod, b.fname, extra)
            val, blocks, cfg_keys = self.eval_body(b.body, sc2, rtype, skip=("count", "for_each", "depends_on", "provider", "lifecycle"))
            deps = self._deps(mod, b)
            life = {}
            for lb in b.body.blocks_of("lifecycle"):
                for k, (e, _) in lb.body.attrs.items():
                    if k == "ignore_changes":
                        life[k] = "all" if (e[0] == "ref" and e[1] == "all") else [".".join(H._path(x) or []) for x in e[1]] if e[0] == "list" else []
                    else:
                        life[k] = H.evaluate(e, H.Scope(lambda p, l: None))
            if data:
                planned = dict(val)
                if H.is_unknown(val):
                    planned.update({k: H.UNKNOWN for k in ("id",)})
                else:
                    fn = DATA.get(rtype)
                    if not fn:
                        planned.setdefault("id", sha(addr, 12))
                    else:
                        planned.update(fn(val))
            else:
                schema = SCHEMA.get(rtype)
                for req in (schema[0] if schema else []):
                    if req not in val and req not in blocks:
                        raise _err(f'Error: Missing required argument\n\n  on {b.fname} line {b.line}, in resource "{rtype}" "{rname}":\n  The argument "{req}" is required, but no definition was found.')
                planned = self.planned(addr, rtype, val, blocks, life)
            self.instances[addr] = {"type": rtype, "name": rname, "module": (mod and "module." + mod.replace(".", ".module.")) or "", "index": idx,
                                    "mode": "data" if data else "managed", "config": val, "blocks": blocks, "cfg_keys": cfg_keys, "deps": deps,
                                    "lifecycle": life, "planned": planned, "fname": b.fname, "line": b.line}
            if result is None:
                result = planned
            elif isinstance(result, list):
                result.append(planned)
            else:
                result[idx] = planned
        self.stack.pop()
        self.memo[key] = result
        return result

    def _deps(self, mod, b):
        out = set()
        prefix = (mod and "module." + mod.replace(".", ".module.") + ".") or ""
        cfg = self.tree[mod]
        for p in H.refs_of(("obj", [(("lit", k), e) for k, (e, _) in self._all_attrs(b.body)])):
            if p[0] == "data" and len(p) >= 3:
                out.add(prefix + f"data.{p[1]}.{p[2]}")
            elif p[0] == "module" and len(p) >= 2:
                out.add(prefix + "module." + p[1])
            elif p[0] not in ("var", "local", "count", "each", "path", "terraform", "self") and len(p) >= 2 and f"{p[0]}.{p[1]}" in cfg.resources:
                out.add(prefix + f"{p[0]}.{p[1]}")
            elif p[0] == "local" and len(p) >= 2 and p[1] in cfg.locals:
                for q in H.refs_of(cfg.locals[p[1]][0]):
                    if len(q) >= 2 and f"{q[0]}.{q[1]}" in cfg.resources:
                        out.add(prefix + f"{q[0]}.{q[1]}")
            elif p[0] == "var" and mod:
                # dependencias heredadas a través de los argumentos del módulo
                parent = mod.rsplit(".", 1)[0] if "." in mod else ""
                mname = mod.rsplit(".", 1)[-1]
                mb = self.tree[parent].modules[mname]
                if len(p) >= 2 and p[1] in mb.body.attrs:
                    pp = (parent and "module." + parent.replace(".", ".module.") + ".") or ""
                    for q in H.refs_of(mb.body.attrs[p[1]][0]):
                        if q[0] == "module" and len(q) >= 2:
                            out.add(pp + "module." + q[1])
                        elif len(q) >= 2 and f"{q[0]}.{q[1]}" in self.tree[parent].resources:
                            out.add(pp + f"{q[0]}.{q[1]}")
        return sorted(out)

    def _all_attrs(self, body):
        out = list(body.attrs.items())
        for b in body.blocks:
            out += self._all_attrs(b.body)
        return out

    def eval_body(self, body, sc, rtype, skip=()):
        val, blocks, keys = {}, set(), []
        for k, (e, ln) in body.attrs.items():
            if k in skip:
                continue
            if k == "depends_on":
                continue
            val[k] = H.evaluate(e, sc)
            keys.append(k)
        for b in body.blocks:
            if b.type in skip:
                continue
            if b.type == "dynamic":
                raise _err(f'Error: (simulador) los bloques "dynamic" no están soportados ({b.fname} line {b.line})')
            sub, _, _ = self.eval_body(b.body, sc, rtype)
            val.setdefault(b.type, []).append(sub)
            blocks.add(b.type)
            keys.append(b.type)
        return val, blocks, keys

    def planned(self, addr, rtype, val, blocks, life):
        schema = SCHEMA.get(rtype) or ([], [], ["id"], [], False)
        prev = self.state.get(addr)
        computed = {c: H.UNKNOWN for c in schema[2]}
        if prev and not self.destroy:
            action, _ = diff_action(prev, val, rtype, life, addr in self.replace, blocks)
            if action not in ("create", "replace"):
                out = dict(prev["attrs"])
                for k, v in val.items():
                    if k in (life.get("ignore_changes") or []) or life.get("ignore_changes") == "all":
                        continue
                    out[k] = v
                return out
        out = dict(val)
        out.update(computed)
        return out

    # ---------------------------------------------------------------- todo
    def expand_all(self):
        def walk(mod):
            cfg = self.tree[mod]
            for k in cfg.data:
                t, n = k.split(".", 1)
                self.resource(mod, t, n, cfg.data[k].fname, cfg.data[k].line, data=True)
            for k in cfg.resources:
                t, n = k.split(".", 1)
                self.resource(mod, t, n, cfg.resources[k].fname, cfg.resources[k].line)
            for name in cfg.modules:
                self._setup_module(mod, name)
                walk((mod + "." if mod else "") + name)
            for v in cfg.variables:
                self.var(mod, v, cfg.variables[v].fname)
        walk("")
        outs = {}
        for oname, ob in self.tree[""].outputs.items():
            v = H.evaluate(ob.body.attrs["value"][0], self.scope("", ob.fname))
            sens = "sensitive" in ob.body.attrs and H.evaluate(ob.body.attrs["sensitive"][0], H.Scope(lambda p, l: None))
            outs[oname] = (v, bool(sens), ob)
        # salidas sensibles de módulos usadas sin sensitive=true
        for oname, (v, sens, ob) in outs.items():
            if not sens:
                for p in H.refs_of(ob.body.attrs["value"][0]):
                    if p[0] == "module" and len(p) >= 3:
                        child = p[1]
                        cob = self.tree.get(child, None) and self.tree[child].outputs.get(p[2])
                        if cob and "sensitive" in cob.body.attrs and H.evaluate(cob.body.attrs["sensitive"][0], H.Scope(lambda p_, l: None)):
                            raise _err(f'Error: Output refers to sensitive values\n\n  on {ob.fname} line {ob.line}:\n  output "{oname}" {{\n\nTo reduce the risk of accidentally exporting sensitive data that was intended to be only internal, Terraform requires that any root module output containing sensitive data be explicitly marked as sensitive, to confirm your intent.\n\nIf you do intend to export this data, annotate the output value as sensitive by adding the following argument:\n    sensitive = true')
        return outs


class VarProxy(dict):
    def __init__(self, ex, mod, fname):
        super().__init__()
        self.ex, self.mod, self.fname = ex, mod, fname

    def __contains__(self, k):
        return True

    def __getitem__(self, k):
        return self.ex.var(self.mod, k, self.fname)


class LocalProxy(VarProxy):
    def __getitem__(self, k):
        return self.ex.local(self.mod, k, self.fname)


class ModuleProxy(VarProxy):
    def __getitem__(self, k):
        return self.ex.module_outputs(self.mod, k, self.fname)


class DataProxy(VarProxy):
    def __getitem__(self, k):
        return DataTypeProxy(self.ex, self.mod, k, self.fname)


class DataTypeProxy(VarProxy):
    def __init__(self, ex, mod, t, fname):
        super().__init__(ex, mod, fname)
        self.t = t

    def __getitem__(self, k):
        return self.ex.resource(self.mod, self.t, k, self.fname, 0, data=True)


class ResourceTypeProxy(VarProxy):
    def __init__(self, ex, mod, t, fname, line):
        super().__init__(ex, mod, fname)
        self.t, self.line = t, line

    def __getitem__(self, k):
        return self.ex.resource(self.mod, self.t, k, self.fname, self.line)


# =========================================================================================== diff
def _strip_unknown_eq(a, b):
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def diff_action(prev, val, rtype, life, force_replace=False, blocks=()):
    """Devuelve (acción, [claves cambiadas]) comparando el estado (refrescado) con la configuración."""
    schema = SCHEMA.get(rtype) or ([], [], ["id"], [], False)
    ign = life.get("ignore_changes") or []
    if ign == "all":
        return ("replace" if force_replace else "noop"), []
    old = prev["attrs"]
    keys = set(val) | set(prev.get("x", {}).get("cfg_keys", []))
    changed, forces = [], []
    for k in sorted(keys):
        if k in schema[2] or k in ign:
            continue
        nv = val.get(k)
        ov = old.get(k)
        if k in blocks and isinstance(nv, list) and isinstance(ov, list) and ign:
            pass
        if H.is_unknown(nv):
            if not (k in schema[1]):
                changed.append(k)
                continue
            changed.append(k)
            forces.append(k)
            continue
        if not _strip_unknown_eq(nv, ov):
            # bloques anidados: ignore_changes con ruta (p. ej. default_node_pool[0].node_count)
            if isinstance(nv, list) and isinstance(ov, list) and any(x.startswith(k) for x in ign):
                nv2 = copy.deepcopy(nv)
                for x in ign:
                    m = re.match(rf"{k}(?:\[0\])?\.(\w+)$", x)
                    if m and nv2 and ov:
                        nv2[0][m.group(1)] = ov[0].get(m.group(1))
                if _strip_unknown_eq(nv2, ov):
                    continue
            changed.append(k)
            if k in schema[1]:
                forces.append(k)
    if force_replace:
        return "replace", changed
    if forces:
        return "replace", changed
    return ("update" if changed else "noop"), changed


# =========================================================================================== cálculo de atributos
def computed_attrs(rtype, a, addr):
    """Valores reales de los atributos calculados al crear el recurso."""
    rnd = random.Random(sha(addr + json.dumps(a, sort_keys=True, default=str), 16))
    hx = lambda n: "".join(rnd.choice("0123456789abcdef") for _ in range(n))
    name = a.get("name", addr.split(".")[-1])
    rgid = f"/subscriptions/{SUB}/resourceGroups/{a.get('resource_group_name', '')}"
    out = {}
    if rtype == "azurerm_resource_group":
        out["id"] = f"/subscriptions/{SUB}/resourceGroups/{name}"
    elif rtype == "azurerm_virtual_network":
        out.update(id=f"{rgid}/providers/Microsoft.Network/virtualNetworks/{name}", guid=f"{hx(8)}-{hx(4)}-{hx(4)}-{hx(4)}-{hx(12)}")
    elif rtype == "azurerm_subnet":
        out["id"] = f"{rgid}/providers/Microsoft.Network/virtualNetworks/{a.get('virtual_network_name')}/subnets/{name}"
    elif rtype == "azurerm_storage_account":
        out.update(id=f"{rgid}/providers/Microsoft.Storage/storageAccounts/{name}", primary_blob_endpoint=f"https://{name}.blob.core.windows.net/",
                   primary_access_key=hx(40) + "==")
    elif rtype == "azurerm_log_analytics_workspace":
        out.update(id=f"{rgid}/providers/Microsoft.OperationalInsights/workspaces/{name}", workspace_id=f"{hx(8)}-{hx(4)}-{hx(4)}-{hx(4)}-{hx(12)}", primary_shared_key=hx(60))
    elif rtype == "azurerm_kubernetes_cluster":
        loc = a.get("location", "westeurope")
        fq = f"{a.get('dns_prefix', name)}-{hx(8)}.hcp.{loc}.azmk8s.io"
        out.update(id=f"{rgid}/providers/Microsoft.ContainerService/managedClusters/{name}", fqdn=fq, node_resource_group=f"MC_{a.get('resource_group_name')}_{name}_{loc}",
                   oidc_issuer_url=f"https://{loc}.oic.prod-aks.azure.com/{TENANT}/{hx(8)}-{hx(4)}/",
                   kube_config_raw=f"apiVersion: v1\nclusters:\n- cluster:\n    server: https://{fq}:443\n  name: {name}\nkind: Config\nusers:\n- name: clusterUser_{a.get('resource_group_name')}_{name}\n  user:\n    token: {hx(64)}\n")
    elif rtype == "azurerm_kubernetes_cluster_node_pool":
        out["id"] = f"{a.get('kubernetes_cluster_id')}/agentPools/{name}"
    elif rtype in ("random_string", "random_password"):
        n = int(a.get("length", 16))
        chars = "abcdefghijklmnopqrstuvwxyz"
        if a.get("numeric", True) is not False and a.get("number", True) is not False:
            chars += "0123456789"
        if a.get("upper", True) is not False:
            chars += "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        if a.get("special", True) is not False:
            chars += "!@#%&*()-_=+[]{}<>:?"
        res = "".join(rnd.choice(chars) for _ in range(n))
        out.update(result=res, id=res if rtype == "random_string" else "none")
    elif rtype == "random_id":
        h = hx(int(a.get("byte_length", 4)) * 2)
        out.update(hex=h, id=h, b64_url=h)
    elif rtype == "google_compute_network":
        out.update(id=f"projects/{a.get('project', 'tienda-dev-412010')}/global/networks/{name}")
        out["self_link"] = "https://www.googleapis.com/compute/v1/" + out["id"]
    elif rtype == "google_compute_subnetwork":
        out.update(id=f"projects/{a.get('project', 'tienda-dev-412010')}/regions/{a.get('region', 'europe-west1')}/subnetworks/{name}", gateway_address="10.30.0.1")
        out["self_link"] = "https://www.googleapis.com/compute/v1/" + out["id"]
    elif rtype == "google_container_cluster":
        out.update(id=f"projects/{a.get('project', 'tienda-dev-412010')}/locations/{a.get('location')}/clusters/{name}", endpoint=f"34.{rnd.randint(10, 250)}.{rnd.randint(1, 250)}.{rnd.randint(1, 250)}",
                   master_version="1.29.6-gke.1038000")
        out["self_link"] = "https://container.googleapis.com/v1/" + out["id"]
    elif rtype == "google_container_node_pool":
        out.update(id=f"projects/{a.get('project', 'tienda-dev-412010')}/locations/{a.get('location')}/clusters/{a.get('cluster')}/nodePools/{a.get('name', 'default-pool')}",
                   instance_group_urls=[f"https://www.googleapis.com/compute/v1/projects/x/zones/europe-west1-b/instanceGroupManagers/gke-{a.get('cluster')}-{hx(8)}-grp"])
    elif rtype == "aws_vpc":
        out.update(id=f"vpc-{hx(17)}", default_security_group_id=f"sg-{hx(17)}", main_route_table_id=f"rtb-{hx(17)}")
        out["arn"] = f"arn:aws:ec2:eu-west-1:{ACCOUNT}:vpc/{out['id']}"
    elif rtype == "aws_subnet":
        out["id"] = f"subnet-{hx(17)}"
        out["arn"] = f"arn:aws:ec2:eu-west-1:{ACCOUNT}:subnet/{out['id']}"
    elif rtype == "aws_internet_gateway":
        out["id"] = f"igw-{hx(17)}"
        out["arn"] = f"arn:aws:ec2:eu-west-1:{ACCOUNT}:internet-gateway/{out['id']}"
    elif rtype == "aws_iam_role":
        out.update(id=name, arn=f"arn:aws:iam::{ACCOUNT}:role/{name}", unique_id="AROA" + hx(17).upper())
    elif rtype == "aws_eks_cluster":
        out.update(id=name, arn=f"arn:aws:eks:eu-west-1:{ACCOUNT}:cluster/{name}", endpoint=f"https://{hx(32).upper()}.gr7.eu-west-1.eks.amazonaws.com",
                   status="ACTIVE", platform_version="eks.8", certificate_authority=[{"data": "LS0tLS1CRUdJTi" + hx(40)}])
    elif rtype == "aws_eks_node_group":
        out.update(id=f"{a.get('cluster_name')}:{a.get('node_group_name')}", arn=f"arn:aws:eks:eu-west-1:{ACCOUNT}:nodegroup/{a.get('cluster_name')}/{a.get('node_group_name')}/{hx(8)}", status="ACTIVE")
    elif rtype == "aws_s3_bucket":
        b = a.get("bucket") or f"terraform-{hx(26)}"
        out.update(id=b, arn=f"arn:aws:s3:::{b}", bucket_domain_name=f"{b}.s3.amazonaws.com", region="eu-west-1")
    elif rtype == "aws_security_group":
        out.update(id=f"sg-{hx(17)}", owner_id=ACCOUNT)
        out["arn"] = f"arn:aws:ec2:eu-west-1:{ACCOUNT}:security-group/{out['id']}"
    elif rtype == "aws_instance":
        out.update(id=f"i-{hx(17)}", private_ip=f"10.40.{rnd.randint(0, 15)}.{rnd.randint(4, 250)}", public_ip="")
        out["arn"] = f"arn:aws:ec2:eu-west-1:{ACCOUNT}:instance/{out['id']}"
    else:
        out["id"] = str(rnd.randint(10 ** 17, 10 ** 18))
    return out


def predictable_id(rtype, a):
    """Para azurerm el ID se deduce del nombre: sirve para detectar «already exists - needs to be imported»."""
    if not rtype.startswith("azurerm_") or H.is_unknown(a):
        return None
    try:
        return computed_attrs(rtype, a, "x")["id"]
    except Exception:  # noqa: BLE001
        return None


def provider_validate(rtype, a):
    """Errores que devolvería la API del proveedor al crear."""
    name = a.get("name")
    if rtype == "azurerm_storage_account" and isinstance(name, str) and not re.fullmatch(r"[a-z0-9]{3,24}", name):
        return f'Error: name ("{name}") can only consist of lowercase letters and numbers, and must be between 3 and 24 characters long'
    if rtype == "azurerm_kubernetes_cluster":
        for p in a.get("default_node_pool") or []:
            if not re.fullmatch(r"[a-z][a-z0-9]{0,11}", str(p.get("name", ""))):
                return f'Error: expected "default_node_pool.0.name" to be lowercase alphanumeric, max 12 characters, got "{p.get("name")}"'
    if rtype == "azurerm_kubernetes_cluster_node_pool" and isinstance(name, str) and not re.fullmatch(r"[a-z][a-z0-9]{0,11}", name):
        return f'Error: expected "name" to be lowercase alphanumeric, max 12 characters, got "{name}"'
    if rtype == "aws_s3_bucket" and isinstance(a.get("bucket"), str) and not re.fullmatch(r"[a-z0-9][a-z0-9.\-]{1,61}[a-z0-9]", a["bucket"]):
        return f'Error: validating S3 Bucket ({a["bucket"]}) name: only lowercase alphanumeric characters and hyphens allowed'
    return None
