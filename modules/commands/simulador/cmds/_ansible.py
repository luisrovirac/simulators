"""Motor de Ansible del simulador y comandos ansible, ansible-playbook, ansible-inventory, ansible-galaxy,
ansible-vault, ansible-lint y awx (Ansible Automation Platform / AWX).

Los hosts son los servidores del laboratorio Linux (cmds/rhel.py): los ficheros se escriben en su VFS real
(«ssh rhel9-app01 cat /etc/chrony.conf» ve el resultado) y los paquetes/servicios en su estado.
"""
import configparser
import copy
import difflib
import fnmatch
import hashlib
import json
import posixpath
import re

import yaml

from . import command
from .. import gitsim
from ..util import Fail, Result, parse_flags, table, now_iso, ago_iso, sha
from ..vfs import VFS
from .linux import join

A = "IaC y automatización"
AAP_HOST = "https://aap.tienda.example.com"
ANSIBLE_VERSION = "2.16.6"

try:
    import jinja2
    from jinja2 import StrictUndefined
except ImportError:  # pragma: no cover
    jinja2 = None


# =========================================================================================== vault
HEADER = "$ANSIBLE_VAULT;1.1;AES256"


def _key(password, n):
    out = b""
    i = 0
    while len(out) < n:
        out += hashlib.sha256(f"{password}:{i}".encode()).digest()
        i += 1
    return out[:n]


def vault_encrypt(text, password):
    data = json.dumps({"c": hashlib.sha256(password.encode()).hexdigest()[:16], "t": text}).encode()
    enc = bytes(a ^ b for a, b in zip(data, _key(password, len(data)))).hex()
    salt = hashlib.sha256((password + text).encode()).hexdigest()
    body = salt + "\n" + enc
    hexed = body.encode().hex()
    return HEADER + "\n" + "\n".join(hexed[i:i + 80] for i in range(0, len(hexed), 80)) + "\n"


def is_vault(text):
    return isinstance(text, str) and text.lstrip().startswith("$ANSIBLE_VAULT;")


def vault_decrypt(text, password, src="input"):
    try:
        lines = text.strip().split("\n")
        body = bytes.fromhex("".join(l_.strip() for l_ in lines[1:])).decode()
        enc = bytes.fromhex(body.split("\n", 1)[1])
        data = bytes(a ^ b for a, b in zip(enc, _key(password, len(enc))))
        obj = json.loads(data.decode())
        if obj["c"] != hashlib.sha256(password.encode()).hexdigest()[:16]:
            raise ValueError
        return obj["t"]
    except Exception:  # noqa: BLE001
        raise Fail(f"ERROR! Decryption failed (no vault secrets were found that could decrypt) on {src}", 1)


class VaultStr(str):
    pass


class Loader(yaml.SafeLoader):
    pass


def _vault_tag(loader, node):
    return VaultStr(loader.construct_scalar(node))


Loader.add_constructor("!vault", _vault_tag)
Loader.add_constructor("!unsafe", lambda l, n: l.construct_scalar(n))


def load_yaml(text, path):
    try:
        return yaml.load(text, Loader=Loader)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f"line {mark.line + 1}, column {mark.column + 1}" if mark else "?"
        raise Fail(f"ERROR! We were unable to read either as JSON nor YAML, these are the errors we got from each:\n"
                   f"JSON: Expecting value: line 1 column 1 (char 0)\n\nSyntax Error while loading YAML.\n  {getattr(e, 'problem', e)}\n\n"
                   f"The error appears to be in '{path}': {where}, but may\nbe elsewhere in the file depending on the exact syntax problem.", 4)


# =========================================================================================== plantillas
class Templar:
    def __init__(self):
        if jinja2:
            self.env = jinja2.Environment(undefined=StrictUndefined, keep_trailing_newline=True, trim_blocks=True)
            f = self.env.filters
            f["bool"] = lambda v: v if isinstance(v, bool) else str(v).lower() in ("yes", "true", "1", "on", "y")
            f["to_json"] = lambda v, **k: json.dumps(v)
            f["to_nice_json"] = lambda v, indent=4: json.dumps(v, indent=indent)
            f["to_yaml"] = lambda v, **k: yaml.safe_dump(v, default_flow_style=None)
            f["to_nice_yaml"] = lambda v, indent=2, **k: yaml.safe_dump(v, default_flow_style=False, indent=indent)
            f["regex_replace"] = lambda s, p, r="": re.sub(p, re.sub(r"\\(\d)", r"\\\1", r), str(s))
            f["regex_search"] = lambda s, p: (re.search(p, str(s)).group(0) if re.search(p, str(s)) else None)
            f["mandatory"] = self._mandatory
            f["password_hash"] = lambda s, *a, **k: "$6$" + sha(str(s), 16) + "$" + sha(str(s) + "h", 86)
            f["basename"] = posixpath.basename
            f["dirname"] = posixpath.dirname
            f["quote"] = lambda s: "'" + str(s).replace("'", "'\"'\"'") + "'"
            f["ternary"] = lambda c, a, b: a if c else b
            f["dict2items"] = lambda d: [{"key": k, "value": v} for k, v in d.items()]
            f["items2dict"] = lambda l: {i["key"]: i["value"] for i in l}
            f["flatten"] = lambda l: [x for s in l for x in (s if isinstance(s, list) else [s])]
            f["b64encode"] = lambda s: __import__("base64").b64encode(str(s).encode()).decode()
            f["b64decode"] = lambda s: __import__("base64").b64decode(str(s)).decode()
            f["hash"] = lambda s, a="sha1": hashlib.new(a, str(s).encode()).hexdigest()
            f["ipaddr"] = lambda s, *a: s
            f["combine"] = lambda *ds, **k: {kk: vv for d in ds for kk, vv in d.items()}
            self.env.tests["defined"] = lambda v: not isinstance(v, jinja2.Undefined)

    @staticmethod
    def _mandatory(v, msg=None):
        if jinja2 and isinstance(v, jinja2.Undefined):
            raise Fail(msg or "Mandatory variable not defined.")
        return v

    def _undef_msg(self, e):
        m = re.search(r"'([^']+)' is undefined", str(e))
        return f"'{m.group(1)}' is undefined" if m else str(e)

    def render(self, v, vars_):
        if isinstance(v, VaultStr):
            return v
        if isinstance(v, str):
            if "{{" not in v and "{%" not in v:
                return v
            if not jinja2:
                return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: str(_dig(vars_, m.group(1))), v)
            m = re.fullmatch(r"\s*\{\{\s*(.+?)\s*\}\}\s*", v, re.S)
            try:
                if m and "{{" not in m.group(1) and "}}" not in m.group(1):
                    r = self.env.compile_expression(m.group(1), undefined_to_none=False)(**vars_)
                    if jinja2 and isinstance(r, jinja2.Undefined):
                        r._fail_with_undefined_error()
                    return self.render(r, vars_) if isinstance(r, str) and "{{" in r else r
                out = self.env.from_string(v).render(**vars_)
                return out
            except jinja2.UndefinedError as e:
                raise Undefined(self._undef_msg(e))
            except jinja2.TemplateError as e:
                raise Fail(f"template error while templating string: {e}. String: {v}")
        if isinstance(v, list):
            return [self.render(x, vars_) for x in v]
        if isinstance(v, dict):
            return {k: self.render(x, vars_) for k, x in v.items()}
        return v

    def cond(self, expr, vars_):
        if isinstance(expr, bool):
            return expr
        if isinstance(expr, list):
            return all(self.cond(e, vars_) for e in expr)
        s = str(expr).strip()
        if s.startswith("{{"):
            s = s.strip("{} ")
        if not jinja2:
            return bool(_dig(vars_, s))
        try:
            r = self.env.compile_expression(s, undefined_to_none=False)(**vars_)
            if isinstance(r, jinja2.Undefined):
                r._fail_with_undefined_error()
            return bool(r)
        except jinja2.UndefinedError as e:
            raise Undefined(self._undef_msg(e), cond=s)
        except jinja2.TemplateError as e:
            raise Fail(f"The conditional check '{s}' failed. The error was: {e}")


def _dig(d, path):
    cur = d
    for p in path.split("."):
        cur = cur[p] if isinstance(cur, dict) and p in cur else ""
    return cur


class Undefined(Fail):
    def __init__(self, msg, cond=None):
        super().__init__(msg)
        self.cond = cond


T = Templar()


# =========================================================================================== proyecto / config / inventario
class Project:
    """Vista de ficheros (VFS + raíz) para ejecutar ansible desde la estación de trabajo o desde un EE de AWX."""

    def __init__(self, vfs, cwd, env, home):
        self.vfs, self.cwd, self.env, self.home = vfs, cwd, env, home
        self.cfg_path = None
        self.cfg = configparser.ConfigParser(interpolation=None)
        cand = [env.get("ANSIBLE_CONFIG"), f"{cwd}/ansible.cfg", f"{home}/.ansible.cfg", "/etc/ansible/ansible.cfg"]
        for c in cand:
            if c and vfs.isfile(c):
                self.cfg.read_string(vfs.read(c))
                self.cfg_path = c
                break
        self.base = posixpath.dirname(self.cfg_path) if self.cfg_path else cwd

    def opt(self, key, section="defaults", default=None):
        envk = "ANSIBLE_" + key.upper()
        if envk in self.env:
            return self.env[envk]
        if self.cfg.has_option(section, key):
            return self.cfg.get(section, key)
        return default

    def path(self, p, base=None):
        p = p.replace("~", self.home, 1) if p.startswith("~") else p
        return p if p.startswith("/") else posixpath.normpath(posixpath.join(base or self.cwd, p))

    def collections_paths(self):
        cp = self.opt("collections_path") or self.opt("collections_paths") or f"{self.home}/.ansible/collections"
        return [self.path(x.strip(), self.base) for x in cp.split(":") if x.strip()]

    def roles_paths(self, pb_dir=None):
        rp = self.opt("roles_path") or f"{self.home}/.ansible/roles"
        out = [self.path(x.strip(), self.base) for x in rp.split(":") if x.strip()]
        if pb_dir:
            out = [f"{pb_dir}/roles"] + out + [posixpath.normpath(f"{pb_dir}/../roles")]
        return out

    def collection_installed(self, fqcn):
        ns, name = fqcn.split(".")[:2]
        if ns == "ansible" and name == "builtin":
            return True
        return any(self.vfs.isfile(f"{p}/ansible_collections/{ns}/{name}/MANIFEST.json") for p in self.collections_paths())


class Inventory:
    def __init__(self, proj, sources, vault):
        self.proj, self.vault = proj, vault
        self.hosts = {}           # name -> vars
        self.groups = {"all": {"hosts": [], "children": [], "vars": {}}, "ungrouped": {"hosts": [], "children": [], "vars": {}}}
        self.dirs = []
        for src in sources:
            self._load(src)
        for h in self.hosts:
            if not any(h in g["hosts"] for n, g in self.groups.items() if n not in ("all", "ungrouped")):
                if h not in self.groups["ungrouped"]["hosts"]:
                    self.groups["ungrouped"]["hosts"].append(h)
        for n in self.groups:
            if n != "all" and not any(n in g["children"] for g in self.groups.values()):
                self.groups["all"]["children"].append(n)

    def _g(self, n):
        return self.groups.setdefault(n, {"hosts": [], "children": [], "vars": {}})

    def _load(self, src):
        vfs = self.proj.vfs
        if "," in src and not vfs.exists(src):
            for h in [x.strip() for x in src.split(",") if x.strip()]:
                self.hosts.setdefault(h, {})
            return
        if not vfs.exists(src):
            raise Fail(f"[WARNING]: Unable to parse {src} as an inventory source\n[WARNING]: No inventory was parsed, only implicit localhost is available", 0)
        if vfs.isdir(src):
            for n in sorted(vfs.listdir(src)):
                if vfs.isfile(f"{src}/{n}") and not n.endswith((".md", ".retry")):
                    self._load(f"{src}/{n}")
            self.dirs.append(src)
            return
        self.dirs.append(posixpath.dirname(src))
        text = vfs.read(src)
        if src.endswith((".yml", ".yaml")):
            data = load_yaml(text, src) or {}

            def walk(gname, gd):
                g = self._g(gname)
                for h, hv in ((gd or {}).get("hosts") or {}).items():
                    self.hosts.setdefault(h, {}).update(hv or {})
                    if h not in g["hosts"]:
                        g["hosts"].append(h)
                g["vars"].update((gd or {}).get("vars") or {})
                for cn, cd in ((gd or {}).get("children") or {}).items():
                    if cn not in g["children"]:
                        g["children"].append(cn)
                    walk(cn, cd)
            for gname, gd in data.items():
                walk(gname, gd)
            return
        section, kind = "ungrouped", "hosts"
        for ln, raw in enumerate(text.splitlines(), 1):
            line = raw.split(";")[0].strip() if not raw.strip().startswith("#") else ""
            line = re.sub(r"\s+#.*$", "", line)
            if not line:
                continue
            m = re.fullmatch(r"\[([^\]:]+)(?::(children|vars))?\]", line)
            if m:
                section, kind = m.group(1), m.group(2) or "hosts"
                self._g(section)
                continue
            if kind == "hosts":
                parts = line.split()
                h = parts[0]
                hv = {}
                for p in parts[1:]:
                    if "=" not in p:
                        raise Fail(f"ERROR! {src}:{ln}: Expected key=value host variable assignment, got: {p}")
                    k, v = p.split("=", 1)
                    hv[k] = _ini_val(v)
                rng = re.match(r"^(.*)\[(\d+):(\d+)\](.*)$", h)
                names = [f"{rng.group(1)}{i:0{len(rng.group(2))}d}{rng.group(4)}" for i in range(int(rng.group(2)), int(rng.group(3)) + 1)] if rng else [h]
                for n in names:
                    self.hosts.setdefault(n, {}).update(hv)
                    if n not in self._g(section)["hosts"]:
                        self._g(section)["hosts"].append(n)
            elif kind == "children":
                if line not in self._g(section)["children"]:
                    self._g(section)["children"].append(line)
                self._g(line)
            else:
                k, _, v = line.partition("=")
                self._g(section)["vars"][k.strip()] = _ini_val(v.strip())

    def group_hosts(self, g, seen=None):
        seen = seen or set()
        if g in seen or g not in self.groups:
            return []
        seen.add(g)
        if g == "all":
            return list(self.hosts)
        out = list(self.groups[g]["hosts"])
        for c in self.groups[g]["children"]:
            out += [h for h in self.group_hosts(c, seen) if h not in out]
        return out

    def host_groups(self, h):
        return sorted(g for g in self.groups if g != "all" and h in self.group_hosts(g))

    def match(self, pattern):
        """Patrones de hosts: all, grupo, host, a:b, a:!b, a:&b, comodines."""
        if pattern in ("localhost", "127.0.0.1") and pattern not in self.hosts:
            return ["localhost"]
        parts = [p_.strip() for p_ in re.split(r"[:,]", pattern) if p_.strip()]
        result = list(self.hosts) if parts and parts[0][0] in "!&" else []
        for i, part in enumerate(parts):
            part = part.strip()
            if not part:
                continue
            op = "+"
            if part[0] in "!&":
                op, part = part[0], part[1:]
            sel = []
            if part in self.groups:
                sel = self.group_hosts(part)
            elif part in self.hosts:
                sel = [part]
            elif any(c in part for c in "*?["):
                sel = [h for h in self.hosts if fnmatch.fnmatch(h, part)] + [h for g in self.groups if fnmatch.fnmatch(g, part) for h in self.group_hosts(g)]
            if op == "+":
                result += [h for h in sel if h not in result]
            elif op == "!":
                result = [h for h in result if h not in sel]
            else:
                result = [h for h in result if h in sel]
        return result

    def _vars_files(self, kind, name):
        out = []
        dirs = [posixpath.dirname(self.proj.path(d)) if False else d for d in self.dirs]
        for d in dirs + [self.proj.cwd]:
            for base in (f"{d}/{kind}/{name}", f"{d}/{kind}/{name}.yml", f"{d}/{kind}/{name}.yaml"):
                if self.proj.vfs.isfile(base):
                    out.append(base)
                elif self.proj.vfs.isdir(base):
                    out += [f"{base}/{n}" for n in sorted(self.proj.vfs.listdir(base)) if n.endswith((".yml", ".yaml")) or "." not in n]
        return list(dict.fromkeys(out))

    def load_vars_file(self, path):
        text = self.proj.vfs.read(path)
        if is_vault(text):
            if not self.vault:
                raise Fail(f"ERROR! Attempting to decrypt but no vault secrets found", 1)
            text = vault_decrypt(text, self.vault, path)
        data = load_yaml(text, path) or {}
        return {k: (vault_decrypt(v, self.vault, path) if isinstance(v, VaultStr) and self.vault else v) for k, v in data.items()} if isinstance(data, dict) else {}

    def host_vars(self, h):
        v = {}
        chain = ["all"] + sorted(self.host_groups(h), key=lambda g: (self._depth(g), g))
        for g in chain:
            v.update(self.groups.get(g, {}).get("vars", {}))
            for f in self._vars_files("group_vars", g):
                v.update(self.load_vars_file(f))
        v.update(self.hosts.get(h, {}))
        for f in self._vars_files("host_vars", h):
            v.update(self.load_vars_file(f))
        return v

    def _depth(self, g, seen=None):
        seen = seen or set()
        if g in seen:
            return 0
        seen.add(g)
        parents = [p for p, d in self.groups.items() if g in d["children"]]
        return 1 + max((self._depth(p, seen) for p in parents), default=0)


def _ini_val(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if v in ("True", "true", "yes"):
        return True if v != "yes" else "yes"
    return v


# =========================================================================================== conexión a hosts
OS_FACTS = {"rhel": ("RedHat", "RedHat"), "suse": ("Suse", "SLES"), "debian": ("Debian", "Debian")}
PKG_SERVICE = {"nginx": "nginx", "httpd": "httpd", "postgresql-server": "postgresql", "firewalld": "firewalld", "redis": "redis", "mariadb-server": "mariadb",
               "docker-ce": "docker", "haproxy": "haproxy", "apache2": "apache2", "keepalived": "keepalived", "node_exporter": "node_exporter"}
RHEL_ONLY = {"httpd", "postgresql-server", "policycoreutils-python-utils", "java-17-openjdk", "dnf-automatic", "vim-enhanced"}
DEB_ONLY = {"apache2", "openjdk-17-jdk", "unattended-upgrades", "apt-transport-https", "postgresql-15"}
PKG_FILES = {
    "nginx": {"/etc/nginx/nginx.conf": "user www-data;\nworker_processes auto;\npid /run/nginx.pid;\ninclude /etc/nginx/modules-enabled/*.conf;\n\nevents {\n\tworker_connections 768;\n}\n\n"
                                     "http {\n\tsendfile on;\n\ttcp_nopush on;\n\tinclude /etc/nginx/mime.types;\n\tdefault_type application/octet-stream;\n"
                                     "\taccess_log /var/log/nginx/access.log;\n\terror_log /var/log/nginx/error.log;\n\tinclude /etc/nginx/conf.d/*.conf;\n\tinclude /etc/nginx/sites-enabled/*;\n}\n",
              "/etc/nginx/sites-available/default": "server {\n\tlisten 80 default_server;\n\troot /var/www/html;\n\tserver_name _;\n}\n",
              "/etc/nginx/sites-enabled/": "", "/etc/nginx/conf.d/": ""},
    "httpd": {"/etc/httpd/conf.d/": ""},
    "postgresql-server": {"/var/lib/pgsql/": ""},
    "chrony": {},
}
TYPOS = {"ngnix", "htppd", "postgres-server", "vim-enhaced", "chronyd"}


class Host:
    def __init__(self, run, name, hvars):
        self.run, self.name, self.vars = run, name, hvars
        self.sess = run.sess
        self.addr = hvars.get("ansible_host", name)
        self.conn = hvars.get("ansible_connection", "local" if name == "localhost" else "ssh")
        self.server = None
        self.facts = {}

    def connect(self):
        if self.conn == "local" or self.name == "localhost":
            self.server = None
            self.facts = self._local_facts()
            return None
        from . import rhel
        name = rhel.lab_lookup(str(self.addr)) or rhel.lab_lookup(self.name)
        if not name:
            if str(self.addr).startswith("10.20.") or str(self.addr).startswith("10."):
                return f"Failed to connect to the host via ssh: ssh: connect to host {self.addr} port 22: No route to host"
            return f"Failed to connect to the host via ssh: ssh: Could not resolve hostname {self.addr}: Name or service not known"
        user = self.vars.get("ansible_user") or self.run.remote_user
        if not self.run.machine_cred:
            w = self.sess.wvfs()
            if not (w.exists(f"{self.sess.home}/.ssh/id_ed25519") or w.exists(f"{self.sess.home}/.ssh/id_rsa") or self.vars.get("ansible_ssh_private_key_file")):
                return f"Failed to connect to the host via ssh: {user}@{self.addr}: Permission denied (publickey,gssapi-keyex,gssapi-with-mic)."
        self.server = name
        self.user = user
        self._prepare()
        self.facts = self._facts()
        return None

    def _prepare(self):
        """Siembra perezosa del servidor (ficheros, paquetes, servicios) reutilizando cmds/rhel.py."""
        from . import rhel
        stack = self.sess.state.setdefault("host_stack", [])
        n = len(stack)
        rhel.enter_server(self.sess, self.server, "root")
        del stack[n:]
        self.sess.save()
        self.key = f"server:{self.server}"
        self.vfs = VFS(self.sess.conn, self.sess.uid, self.key)
        self.os = rhel.OS[rhel.LAB[self.server]["os"]]
        self.family = self.os["family"]
        self._ensure_files()

    def _ensure_files(self):
        """Ficheros de sistema que los módulos esperan encontrar (y los de los paquetes ya instalados)."""
        deb = self.family == "debian"
        admin = "admin" if deb else "cloud-user"
        base = {
            "/etc/passwd": "root:x:0:0:root:/root:/bin/bash\ndaemon:x:1:1:daemon:/usr/sbin:/usr/sbin/nologin\nsshd:x:74:74:Privilege-separated SSH:/usr/share/empty.sshd:/usr/sbin/nologin\n"
                           f"chrony:x:994:991::/var/lib/chrony:/sbin/nologin\n{admin}:x:1000:1000::/home/{admin}:/bin/bash\n",
            "/etc/group": "root:x:0:\n" + ("sudo:x:27:admin\n" if deb else "wheel:x:10:cloud-user\n") + f"chrony:x:991:\n{admin}:x:1000:\n",
            "/etc/ssh/sshd_config": ("Include /etc/ssh/sshd_config.d/*.conf\n" if not deb else "") + "#Port 22\n#PermitRootLogin prohibit-password\nPubkeyAuthentication yes\n"
                                    "PasswordAuthentication yes\nKbdInteractiveAuthentication no\nUsePAM yes\nX11Forwarding " + ("yes" if deb else "no") + "\n"
                                    "Subsystem sftp " + ("/usr/lib/openssh/sftp-server" if deb else "/usr/libexec/openssh/sftp-server") + "\n",
            "/etc/motd": "",
        }
        for path, content in base.items():
            if not self.vfs.exists(path):
                self.vfs.write(path, content, owner="root", mode="600" if "sshd" in path else "644", make_parents=True)
        for pkg in list(self.packages):
            self.install_files(pkg)

    def install_files(self, pkg):
        for path, content in PKG_FILES.get(pkg, {}).items():
            if path.endswith("/"):
                if not self.vfs.exists(path.rstrip("/")):
                    self.vfs.mkdir(path.rstrip("/"), parents=True)
            elif not self.vfs.exists(path):
                self.vfs.write(path, content, owner="root", mode="644", make_parents=True)

    def _local_facts(self):
        self.vfs = self.sess.wvfs()
        self.family = "debian"
        self.key = "workstation"
        return {"ansible_hostname": "sre-workstation", "ansible_os_family": "Debian", "ansible_distribution": "Ubuntu", "ansible_distribution_version": "22.04",
                "ansible_distribution_major_version": "22", "ansible_default_ipv4": {"address": "10.10.0.20"}, "ansible_fqdn": "sre-workstation",
                "ansible_processor_vcpus": 4, "ansible_memtotal_mb": 15995, "ansible_kernel": "5.15.0-105-generic", "ansible_architecture": "x86_64",
                "ansible_python_version": "3.10.12", "ansible_user_id": self.sess.username}

    def _facts(self):
        from . import rhel
        lab = rhel.LAB[self.server]
        o = self.os
        fam, dist = OS_FACTS[o["family"]]
        if o.get("id") == "ol":
            dist = "OracleLinux"
        ver = o.get("version_id", "9.4")
        return {"ansible_hostname": self.server, "ansible_nodename": f"{self.server}.lab.local", "ansible_fqdn": f"{self.server}.lab.local",
                "ansible_os_family": fam, "ansible_distribution": dist, "ansible_distribution_version": ver, "ansible_distribution_major_version": ver.split(".")[0],
                "ansible_kernel": o.get("kernel", ""), "ansible_architecture": "x86_64", "ansible_default_ipv4": {"address": lab["ip"], "interface": "ens192"},
                "ansible_all_ipv4_addresses": [lab["ip"]], "ansible_processor_vcpus": 4, "ansible_memtotal_mb": 15731, "ansible_selinux": {"status": "enabled" if fam == "RedHat" else "disabled"},
                "ansible_pkg_mgr": {"RedHat": "dnf", "Debian": "apt", "Suse": "zypper"}[fam], "ansible_service_mgr": "systemd",
                "ansible_python": {"executable": "/usr/bin/python3"}, "ansible_user_id": self.user, "ansible_lsb": {"codename": "bookworm"} if fam == "Debian" else {}}

    # ---------------------------------------------------------------- estado de paquetes y servicios (compartido con rhel.py)
    @property
    def packages(self):
        return self.sess.state.setdefault("packages", {}).setdefault(self.key, [])

    @property
    def services(self):
        return self.sess.state.setdefault("services", {}).setdefault(self.key, {})

    def hstate(self):
        return self.sess.store.get("ansible.host", self.key) or {"enabled": None, "fw": [], "updated": []}

    def save_hstate(self, st):
        self.sess.store.put("ansible.host", self.key, st)

    def shell(self, cmd, become=True):
        from ..shell import Shell
        stack = self.sess.state.setdefault("host_stack", [])
        n = len(stack)
        if self.server:
            stack.append({"type": "server", "name": self.server, "cwd": "/root" if become else f"/home/{self.user}", "user": "root" if become else self.user})
        try:
            r = Shell(self.sess).capture(cmd)
        finally:
            del stack[n:]
            self.sess.save()
        return r


# =========================================================================================== módulos
TASK_KEYS = {"name", "when", "loop", "with_items", "with_list", "with_dict", "loop_control", "register", "notify", "tags", "become", "become_user", "ignore_errors",
             "changed_when", "failed_when", "vars", "delegate_to", "run_once", "no_log", "check_mode", "diff", "block", "rescue", "always", "args", "until",
             "retries", "delay", "environment", "listen", "any_errors_fatal", "become_method", "throttle", "timeout", "collections", "debugger", "local_action"}
BUILTIN = {"ping", "setup", "gather_facts", "command", "shell", "raw", "script", "copy", "template", "file", "lineinfile", "blockinfile", "replace", "package", "dnf", "yum",
           "apt", "service", "systemd", "systemd_service", "user", "group", "debug", "set_fact", "assert", "fail", "include_tasks", "import_tasks", "include_role",
           "import_role", "include_vars", "stat", "meta", "pause", "wait_for", "uri", "get_url", "reboot", "fetch", "slurp", "unarchive", "cron", "hostname",
           "known_hosts", "git", "pip", "package_facts", "service_facts", "dnf5", "rpm_key", "yum_repository", "apt_repository", "apt_key", "tempfile", "find",
           "async_status", "add_host", "group_by", "set_stats", "validate_argument_spec", "sysvinit", "mount_facts", "iptables", "getent", "debconf"}
COLLECTION_MODULES = {"sysctl": "ansible.posix", "firewalld": "ansible.posix", "seboolean": "ansible.posix", "selinux": "ansible.posix", "mount": "ansible.posix",
                      "authorized_key": "ansible.posix", "synchronize": "ansible.posix", "timezone": "community.general", "ufw": "community.general",
                      "zypper": "community.general", "modprobe": "community.general", "lvg": "community.general", "lvol": "community.general",
                      "filesystem": "community.general", "parted": "community.general", "postgresql_user": "community.postgresql", "postgresql_db": "community.postgresql",
                      "docker_container": "community.docker", "k8s": "kubernetes.core", "helm": "kubernetes.core", "nmcli": "community.general"}


def resolve_module(proj, name):
    """Devuelve (nombre_corto, colección) o lanza el error de ansible-core si no se resuelve."""
    parts = name.split(".")
    if len(parts) == 3:
        coll = ".".join(parts[:2])
        short = parts[2]
        if coll in ("ansible.builtin", "ansible.legacy"):
            if short not in BUILTIN:
                raise _unresolved(name)
            return short, "ansible.builtin"
        if COLLECTION_MODULES.get(short) != coll and coll not in ("community.general", "ansible.posix"):
            raise _unresolved(name)
        if not proj.collection_installed(coll):
            raise _unresolved(name)
        return short, coll
    if name in BUILTIN:
        return name, "ansible.builtin"
    coll = COLLECTION_MODULES.get(name)
    if coll and proj.collection_installed(coll):
        return name, coll
    raise _unresolved(name)


def _unresolved(name):
    return Fail(f"ERROR! couldn't resolve module/action '{name}'. This often indicates a misspelling, missing collection, or incorrect module path.", 4)


def _need_root(ctx, what):
    if not ctx["become"] and ctx["host"].server and ctx["host"].user not in ("root",):
        return {"failed": True, "msg": what}
    return None


def _write_file(ctx, path, content, mode=None, owner=None, group=None, make_parents=False):
    h = ctx["host"]
    before = h.vfs.read(path) if h.vfs.isfile(path) else None
    st = h.vfs.stat(path) if before is not None else None
    changed = before != content or (mode and st and st["mode"] != str(mode).lstrip("0").rjust(3, "0")[-3:]) or (owner and st and st["owner"] != owner)
    res = {"changed": bool(changed), "dest": path}
    if before != content and ctx["diff"]:
        res["diff"] = (before or "", content, path)
    if changed:
        d = posixpath.dirname(path)
        if not h.vfs.isdir(d) and not make_parents:
            return {"failed": True, "msg": f"Destination directory {d} does not exist"}
        if not ctx["become"] and h.server and h.user != "root" and not path.startswith(f"/home/{h.user}") and not path.startswith("/tmp"):
            return {"failed": True, "msg": f"Destination {d} not writable"}
        if not ctx["check"]:
            m = str(mode).lstrip("0").rjust(3, "0")[-3:] if mode else (st["mode"] if st else "644")
            h.vfs.write(path, content, owner=owner or (st["owner"] if st else "root"), mode=m, make_parents=make_parents)
    res.update({"mode": str(mode) if mode else "0644", "owner": owner or "root"})
    return res


def m_ping(ctx, a):
    return {"changed": False, "ping": a.get("data", "pong")}


def m_command(ctx, a, shell=False):
    h = ctx["host"]
    cmd = a.get("cmd") or a.get("_raw_params") or " ".join(a.get("argv") or [])
    if not cmd:
        return {"failed": True, "msg": "no command given"}
    creates, removes = a.get("creates"), a.get("removes")
    if creates and h.vfs.exists(creates):
        return {"changed": False, "skipped_reason": f"{creates} exists", "msg": f"Did not run command since '{creates}' exists", "rc": 0, "stdout": ""}
    if removes and not h.vfs.exists(removes):
        return {"changed": False, "msg": f"Did not run command since '{removes}' does not exist", "rc": 0, "stdout": ""}
    if ctx["check"]:
        return {"skipped": True, "msg": "Command would have run if not in check mode"}
    if not shell and re.search(r"[|;&><]|\$\(", cmd):
        pass  # command no interpreta tuberías: se pasan como argumentos (aquí simplificado)
    if a.get("chdir"):
        cmd = f"cd {a['chdir']} && {cmd}"
    m = re.match(r"^\s*postgresql-setup\s+(--initdb|initdb)", cmd)
    if m and h.server:
        if "postgresql-server" not in h.packages:
            return {"failed": True, "rc": 127, "stdout": "", "stderr": "/bin/sh: postgresql-setup: command not found", "msg": "non-zero return code", "cmd": cmd, "changed": True}
        data = "/var/lib/pgsql/data"
        if h.vfs.exists(f"{data}/PG_VERSION"):
            return {"failed": True, "rc": 1, "stdout": "", "stderr": f"Data directory {data} is not empty!", "msg": "non-zero return code", "cmd": cmd, "changed": True}
        h.vfs.mkdir(data, parents=True, owner="postgres", mode="700")
        h.vfs.write(f"{data}/PG_VERSION", "15\n", owner="postgres", mode="600")
        h.vfs.write(f"{data}/postgresql.conf", "listen_addresses = 'localhost'\nport = 5432\nmax_connections = 100\n", owner="postgres", mode="600")
        h.vfs.write(f"{data}/pg_hba.conf", "local all all peer\nhost all all 127.0.0.1/32 scram-sha-256\n", owner="postgres", mode="600")
        return {"changed": True, "rc": 0, "stdout": " * Initializing database in '/var/lib/pgsql/data'\n * Initialized, logs are in /var/lib/pgsql/initdb_postgresql.log", "stderr": "", "cmd": cmd}
    r = h.shell(cmd, ctx["become"])
    res = {"changed": True, "rc": r.rc, "stdout": r.out.rstrip("\n"), "stderr": r.err.rstrip("\n"), "cmd": cmd, "start": now_iso(), "end": now_iso()}
    res["stdout_lines"] = res["stdout"].split("\n") if res["stdout"] else []
    if r.rc != 0:
        res.update(failed=True, msg="non-zero return code")
    return res


def m_copy(ctx, a, template=False):
    h = ctx["host"]
    dest = a.get("dest") or a.get("path")
    if not dest:
        return {"failed": True, "msg": "missing required arguments: dest"}
    if template or a.get("src"):
        src = a.get("src")
        if not src:
            return {"failed": True, "msg": "missing required arguments: src"}
        p = ctx["run"].find_file(src, "templates" if template else "files", ctx)
        if not p:
            return {"failed": True, "msg": f"Could not find or access '{src}'\nSearched in:\n\t" + "\n\t".join(ctx["run"].search_paths(src, "templates" if template else "files", ctx)) +
                    " on the Ansible Controller.\nIf you are using a module and expect the file to exist on the remote, see the remote_src option"}
        content = ctx["run"].proj.vfs.read(p)
        if template:
            content = T.render(content, ctx["vars"]) if "{{" in content or "{%" in content else content
        if dest.endswith("/") or h.vfs.isdir(dest):
            dest = dest.rstrip("/") + "/" + posixpath.basename(src).replace(".j2", "")
    else:
        if "content" not in a:
            return {"failed": True, "msg": "src (or content) is required"}
        content = a["content"] if isinstance(a["content"], str) else json.dumps(a["content"])
    v = a.get("validate")
    if v and "sshd" in v and re.search(r"^\s*PermitRootLogin\s+(?!yes|no|prohibit-password|without-password|forced-commands-only)\S+", content, re.M):
        return {"failed": True, "msg": f"failed to validate: rc:255 error:{dest} line 1: unsupported option"}
    return _write_file(ctx, dest, content, a.get("mode"), a.get("owner"), a.get("group"))


def m_file(ctx, a):
    h = ctx["host"]
    path = a.get("path") or a.get("dest") or a.get("name")
    state = a.get("state") or ("directory" if a.get("recurse") else "file")
    if not path:
        return {"failed": True, "msg": "missing required arguments: path"}
    exists = h.vfs.exists(path)
    if state == "absent":
        if exists and not ctx["check"]:
            h.vfs.remove(path, recursive=True)
        return {"changed": exists, "path": path, "state": "absent"}
    if state == "directory":
        if exists and not h.vfs.isdir(path):
            return {"failed": True, "msg": f"{path} already exists as a file"}
        ch = not exists
        if a.get("mode") and exists and h.vfs.stat(path)["mode"] != str(a["mode"]).lstrip("0").rjust(3, "0")[-3:]:
            ch = True
        if ch and not ctx["check"]:
            if not exists:
                h.vfs.mkdir(path, parents=True, owner=a.get("owner", "root"), mode=str(a.get("mode", "0755")).lstrip("0").rjust(3, "0")[-3:])
            else:
                h.vfs.set_attr(path, mode=str(a["mode"]).lstrip("0").rjust(3, "0")[-3:])
        return {"changed": ch, "path": path, "state": "directory", **({"diff": ("", "", path + " (directorio)")} if False else {})}
    if state == "touch":
        if not exists and not ctx["check"]:
            h.vfs.write(path, "", owner=a.get("owner", "root"), mode=str(a.get("mode", "0644")).lstrip("0").rjust(3, "0")[-3:], make_parents=False)
        return {"changed": True, "path": path, "state": "file"}
    if state in ("link", "hard"):
        src = a.get("src")
        if not src or not h.vfs.isfile(src):
            return {"failed": True, "msg": f"src file does not exist, use \"force=yes\" if you really want to create the link: {src}"}
        content = h.vfs.read(src)
        same = exists and h.vfs.read(path) == content
        if not same and not ctx["check"]:
            h.vfs.write(path, content, owner="root", make_parents=True)
        return {"changed": not same, "dest": path, "src": src, "state": "link"}
    if not exists:
        return {"failed": True, "msg": f"file ({path}) is absent, cannot continue", "path": path, "state": "absent"}
    ch = False
    if a.get("mode") and h.vfs.stat(path)["mode"] != str(a["mode"]).lstrip("0").rjust(3, "0")[-3:]:
        ch = True
        if not ctx["check"]:
            h.vfs.set_attr(path, mode=str(a["mode"]).lstrip("0").rjust(3, "0")[-3:])
    if a.get("owner") and h.vfs.stat(path)["owner"] != a["owner"]:
        ch = True
        if not ctx["check"]:
            h.vfs.set_attr(path, owner=a["owner"])
    return {"changed": ch, "path": path, "state": "file"}


def m_lineinfile(ctx, a):
    h = ctx["host"]
    path = a.get("path") or a.get("dest") or a.get("name")
    if not h.vfs.isfile(path):
        if not a.get("create"):
            return {"failed": True, "rc": 257, "msg": f"Destination {path} does not exist !"}
        text = ""
    else:
        text = h.vfs.read(path)
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    state = a.get("state", "present")
    rx = re.compile(a["regexp"]) if a.get("regexp") else None
    line = a.get("line")
    new = list(lines)
    if state == "absent":
        new = [l_ for l_ in lines if not ((rx and rx.search(l_)) or (line is not None and l_ == line))]
    else:
        if line is None:
            return {"failed": True, "msg": "line is required with state=present"}
        line = str(line)
        idx = None
        if rx:
            for i in range(len(lines) - 1, -1, -1):
                if rx.search(lines[i]):
                    idx = i
                    break
        if idx is None and line in lines:
            idx = lines.index(line)
        if idx is not None:
            if a.get("backrefs") and rx:
                line = rx.sub(line, lines[idx])
            new[idx] = line
        elif not a.get("backrefs"):
            ia = a.get("insertafter")
            if ia and ia != "EOF":
                pos = next((i for i in range(len(lines) - 1, -1, -1) if re.search(ia, lines[i])), None)
                new.insert(pos + 1 if pos is not None else len(new), line)
            elif a.get("insertbefore") == "BOF":
                new.insert(0, line)
            else:
                new.append(line)
    content = "\n".join(new) + ("\n" if new else "")
    if content == text:
        return {"changed": False, "msg": "", "backup": ""}
    v = a.get("validate")
    if v and "sshd" in v and line and re.match(r"^\s*PermitRootLogin\s+(?!yes\b|no\b|prohibit-password\b|without-password\b|forced-commands-only\b)", line):
        return {"failed": True, "msg": f"failed to validate: rc:255 error:/tmp/tmpx line {len(new)}: unsupported option \"{line.split()[-1]}\"."}
    r = _write_file(ctx, path, content, a.get("mode"), a.get("owner"), make_parents=bool(a.get("create")))
    if r.get("failed"):
        return r
    r["msg"] = "line added" if len(new) > len(lines) else ("line removed" if len(new) < len(lines) else "line replaced")
    return r


def m_blockinfile(ctx, a):
    h = ctx["host"]
    path = a.get("path") or a.get("dest")
    marker = a.get("marker", "# {mark} ANSIBLE MANAGED BLOCK")
    b, e = marker.replace("{mark}", a.get("marker_begin", "BEGIN")), marker.replace("{mark}", a.get("marker_end", "END"))
    if not h.vfs.isfile(path) and not a.get("create"):
        return {"failed": True, "rc": 257, "msg": f"Path {path} does not exist !"}
    text = h.vfs.read(path) if h.vfs.isfile(path) else ""
    block = str(a.get("block", "")).rstrip("\n")
    pat = re.compile(re.escape(b) + r"\n.*?" + re.escape(e) + r"\n?", re.S)
    repl = "" if a.get("state") == "absent" else f"{b}\n{block}\n{e}\n"
    new = pat.sub(repl, text) if pat.search(text) else (text + ("" if text.endswith("\n") or not text else "\n") + repl)
    if new == text:
        return {"changed": False, "msg": ""}
    return _write_file(ctx, path, new, a.get("mode"))


def m_replace(ctx, a):
    h = ctx["host"]
    path = a.get("path")
    if not h.vfs.isfile(path):
        return {"failed": True, "rc": 257, "msg": f"Path {path} does not exist !"}
    text = h.vfs.read(path)
    new = re.sub(a["regexp"], a.get("replace", ""), text, flags=re.M)
    if new == text:
        return {"changed": False, "msg": ""}
    return _write_file(ctx, path, new)


def m_package(ctx, a, mgr=None):
    h = ctx["host"]
    fam = h.family
    mgr = mgr or {"rhel": "dnf", "debian": "apt", "suse": "zypper"}[fam]
    if mgr in ("dnf", "yum") and fam != "rhel":
        return {"failed": True, "msg": "Could not import the dnf python module using /usr/bin/python3 (3.11.2 (main, Mar 13 2023, 12:18:29) [GCC 12.2.0]). Please install `python3-dnf` package or ensure you have specified the correct ansible_python_interpreter. (attempted ['/usr/libexec/platform-python', '/usr/bin/python3', '/usr/bin/python'])"}
    if mgr == "apt" and fam != "debian":
        return {"failed": True, "msg": "Failed to find required executable \"apt-get\" in paths: /root/.local/bin:/root/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"}
    if mgr == "zypper" and fam != "suse":
        return {"failed": True, "msg": "Failed to find required executable \"zypper\""}
    rr = _need_root(ctx, "This command has to be run under the root user." if mgr != "apt" else "'/usr/bin/apt-get -y install' failed: E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)")
    if rr:
        return rr
    names = a.get("name") or a.get("pkg") or []
    if isinstance(names, str):
        names = [n.strip() for n in names.split(",") if n.strip()]
    state = a.get("state", "present")
    if state == "installed":
        state = "present"
    if state == "removed":
        state = "absent"
    pk = h.packages
    hst = h.hstate()
    changed, results = [], []
    for n in names:
        if n == "*" and state == "latest":
            if "kernel" not in hst.get("updated", []):
                changed.append("*")
                if not ctx["check"]:
                    hst.setdefault("updated", []).append("kernel")
            continue
        base = re.split(r"[<>=]", n)[0]
        if base in TYPOS or (fam == "debian" and base in RHEL_ONLY) or (fam == "rhel" and base in DEB_ONLY):
            msg = {"rhel": f"No package {base} available.", "debian": f"No package matching '{base}' is available", "suse": f"No provider of '{base}' found."}[fam]
            return {"failed": True, "msg": msg, "failures": [msg] if fam == "rhel" else [], "rc": 1, "results": []}
        if state in ("present", "latest"):
            if base not in pk:
                changed.append(base)
                if not ctx["check"]:
                    pk.append(base)
                    h.install_files(base)
            elif state == "latest" and base in ("openssl", "kernel", "curl", "nginx") and base not in hst.get("updated", []):
                changed.append(base)
                if not ctx["check"]:
                    hst.setdefault("updated", []).append(base)
        elif state == "absent":
            if base in pk:
                changed.append(base)
                if not ctx["check"]:
                    pk.remove(base)
    if not ctx["check"]:
        h.save_hstate(hst)
        h.sess.save()
    if changed:
        results = [f"Installed: {c}" if state != "absent" else f"Removed: {c}" for c in changed]
    return {"changed": bool(changed), "msg": "" if changed else "Nothing to do", "rc": 0, "results": results}


def _svc_exists(h, name):
    if name in h.services:
        return True
    for p, s in PKG_SERVICE.items():
        if s == name and p in h.packages:
            return True
    if name in ("chronyd", "chrony") and "chrony" in h.packages:
        return (name == "chronyd") == (h.family != "debian")
    if name in ("sshd", "ssh"):
        return True
    return False


def m_service(ctx, a):
    h = ctx["host"]
    name = a.get("name")
    if not name:
        return {"failed": True, "msg": "missing required arguments: name"}
    rr = _need_root(ctx, f"Unable to start service {name}: Failed to start {name}.service: Interactive authentication required.")
    if rr and (a.get("state") or a.get("enabled") is not None):
        return rr
    if a.get("daemon_reload") and not a.get("state") and a.get("enabled") is None:
        return {"changed": True, "name": name}
    if not _svc_exists(h, name):
        return {"failed": True, "msg": f"Could not find the requested service {name}: host"}
    svcs = h.services
    cur = svcs.get(name, "inactive")
    st = a.get("state")
    changed = False
    hst = h.hstate()
    if hst.get("enabled") is None:
        hst["enabled"] = [s for s, v in svcs.items() if v == "active"]
    if st == "started" and cur != "active":
        if name == "postgresql" and h.server and not h.vfs.exists("/var/lib/pgsql/data/PG_VERSION"):
            return {"failed": True, "msg": "Unable to start service postgresql: Job for postgresql.service failed because the control process exited with error code.\nSee \"systemctl status postgresql.service\" and \"journalctl -xeu postgresql.service\" for details."}
        changed = True
        if not ctx["check"]:
            svcs[name] = "active"
    elif st == "stopped" and cur == "active":
        changed = True
        if not ctx["check"]:
            svcs[name] = "inactive"
    elif st in ("restarted", "reloaded"):
        changed = True
        if not ctx["check"]:
            svcs[name] = "active"
    en = a.get("enabled")
    if en is not None:
        en = en if isinstance(en, bool) else str(en).lower() in ("yes", "true", "1")
        if en != (name in hst["enabled"]):
            changed = True
            if not ctx["check"]:
                hst["enabled"] = [s for s in hst["enabled"] if s != name] + ([name] if en else [])
    if not ctx["check"]:
        h.save_hstate(hst)
        h.sess.save()
    return {"changed": changed, "name": name, "state": st or ("started" if svcs.get(name) == "active" else "stopped"), "enabled": name in hst["enabled"]}


def _parse_passwd(text):
    return [l_.split(":") for l_ in text.splitlines() if l_.strip()]


def m_user(ctx, a):
    h = ctx["host"]
    rr = _need_root(ctx, "useradd: Permission denied.\nuseradd: cannot lock /etc/passwd; try again later.")
    if rr:
        return rr
    name = a.get("name")
    pw_path, gr_path = "/etc/passwd", "/etc/group"
    passwd = h.vfs.read(pw_path) if h.vfs.isfile(pw_path) else "root:x:0:0:root:/root:/bin/bash\n"
    group = h.vfs.read(gr_path) if h.vfs.isfile(gr_path) else "root:x:0:\nwheel:x:10:\nsudo:x:27:\n" if True else ""
    if h.family == "debian":
        group = group if "sudo:" in group else group + "sudo:x:27:\n"
        group = "\n".join(l_ for l_ in group.splitlines() if not l_.startswith("wheel:")) + "\n" if "wheel:x:10:\n" in group and "sudo:" in group and h.family == "debian" else group
    else:
        group = group if "wheel:" in group else group + "wheel:x:10:\n"
    users = _parse_passwd(passwd)
    grps = _parse_passwd(group)
    state = a.get("state", "present")
    exists = next((u for u in users if u[0] == name), None)
    changed = False
    if state == "absent":
        if exists:
            changed = True
            users = [u for u in users if u[0] != name]
            grps = [g[:3] + [",".join(m for m in g[3].split(",") if m and m != name)] if len(g) > 3 else g for g in grps if g[0] != name]
    else:
        want_groups = a.get("groups") or []
        if isinstance(want_groups, str):
            want_groups = [g.strip() for g in want_groups.split(",") if g.strip()]
        for g in want_groups:
            if not any(x[0] == g for x in grps):
                return {"failed": True, "msg": f"Group {g} does not exist", "name": name}
        shell = a.get("shell", "/bin/bash")
        if not exists:
            uid = int(a.get("uid") or max([1000] + [int(u[2]) + 1 for u in users if len(u) > 2 and u[2].isdigit() and 1000 <= int(u[2]) < 60000]))
            users.append([name, "x", str(uid), str(uid), a.get("comment", ""), a.get("home", f"/home/{name}"), shell])
            grps.append([name, "x", str(uid), ""])
            changed = True
            if not ctx["check"] and a.get("create_home", True) is not False:
                h.vfs.mkdir(a.get("home", f"/home/{name}"), parents=True, owner=name, mode="700")
        else:
            if len(exists) > 6 and exists[6] != shell and "shell" in a:
                exists[6] = shell
                changed = True
        for g in grps:
            if len(g) < 4:
                g += [""] * (4 - len(g))
            members = [m for m in g[3].split(",") if m]
            if g[0] in want_groups and name not in members:
                members.append(name)
                changed = True
            elif g[0] not in want_groups and name in members and not a.get("append") and "groups" in a:
                members.remove(name)
                changed = True
            g[3] = ",".join(members)
    if changed and not ctx["check"]:
        h.vfs.write(pw_path, "\n".join(":".join(u) for u in users) + "\n", owner="root", mode="644")
        h.vfs.write(gr_path, "\n".join(":".join(g) for g in grps) + "\n", owner="root", mode="644")
    return {"changed": changed, "name": name, "state": state, "shell": a.get("shell", "/bin/bash")}


def m_group(ctx, a):
    h = ctx["host"]
    gr = h.vfs.read("/etc/group") if h.vfs.isfile("/etc/group") else "root:x:0:\n"
    name = a.get("name")
    exists = any(l_.split(":")[0] == name for l_ in gr.splitlines())
    if a.get("state", "present") == "absent":
        if exists and not ctx["check"]:
            h.vfs.write("/etc/group", "\n".join(l_ for l_ in gr.splitlines() if l_.split(":")[0] != name) + "\n")
        return {"changed": exists, "name": name}
    if not exists and not ctx["check"]:
        gid = a.get("gid") or 1000 + len(gr.splitlines())
        h.vfs.write("/etc/group", gr + f"{name}:x:{gid}:\n")
    return {"changed": not exists, "name": name}


def m_sysctl(ctx, a):
    h = ctx["host"]
    rr = _need_root(ctx, f"Failed to reload sysctl: sysctl: permission denied on key \"{a.get('name')}\"")
    if rr:
        return rr
    path = a.get("sysctl_file", "/etc/sysctl.conf")
    name, value = a.get("name"), str(a.get("value", a.get("val", "")))
    text = h.vfs.read(path) if h.vfs.isfile(path) else ""
    lines = text.splitlines()
    rx = re.compile(rf"^\s*{re.escape(name)}\s*=")
    want = f"{name}={value}"
    idx = next((i for i, l_ in enumerate(lines) if rx.match(l_)), None)
    if a.get("state") == "absent":
        new = [l_ for l_ in lines if not rx.match(l_)]
    elif idx is None:
        new = lines + [want]
    else:
        cur = lines[idx].split("=", 1)[1].strip()
        new = list(lines)
        if cur != value:
            new[idx] = want
    content = "\n".join(new) + ("\n" if new else "")
    if content == text:
        return {"changed": False}
    if not h.vfs.isdir(posixpath.dirname(path)) and not ctx["check"]:
        h.vfs.mkdir(posixpath.dirname(path), parents=True)
    return _write_file(ctx, path, content)


def m_firewalld(ctx, a):
    h = ctx["host"]
    if h.family == "debian":
        return {"failed": True, "msg": "Python Module not found: firewalld and its python module are required for this module, version 0.2.11 or newer required (0.3.9 or newer for offline operations)"}
    if h.services.get("firewalld") != "active":
        return {"failed": True, "msg": "firewalld service must be running, or try with offline=true"}
    item = a.get("service") and f"service:{a['service']}" or a.get("port") and f"port:{a['port']}" or a.get("rich_rule") and f"rich:{a['rich_rule']}"
    hst = h.hstate()
    fw = hst.setdefault("fw", [])
    on = a.get("state", "enabled") == "enabled"
    changed = (item in fw) != on
    if changed and not ctx["check"]:
        if on:
            fw.append(item)
        else:
            fw.remove(item)
        h.save_hstate(hst)
    return {"changed": changed, "msg": f"Permanent and Non-Permanent(immediate) operation, Changed {item} to \"{a.get('state', 'enabled')}\""}


def m_stat(ctx, a):
    h = ctx["host"]
    p = a.get("path")
    st = h.vfs.stat(p) if h.vfs.exists(p) else None
    if not st:
        return {"changed": False, "stat": {"exists": False}}
    out = {"exists": True, "path": p, "isdir": st["is_dir"], "isreg": not st["is_dir"], "mode": "0" + st["mode"], "pw_name": st["owner"], "size": st["size"]}
    if not st["is_dir"] and a.get("get_checksum", True):
        out["checksum"] = hashlib.sha1(h.vfs.read(p).encode()).hexdigest()
    return {"changed": False, "stat": out}


def m_wait_for(ctx, a):
    return {"changed": False, "elapsed": 0, "port": a.get("port"), "state": a.get("state", "started")}


def m_uri(ctx, a):
    url = a.get("url", "")
    status = 200 if "tienda" in url or "localhost" in url or "127.0.0.1" in url else -1
    if status < 0:
        return {"failed": True, "msg": f"Status code was -1 and not [200]: Request failed: <urlopen error [Errno -2] Name or service not known>", "status": -1, "url": url}
    return {"changed": False, "status": 200, "url": url, "msg": "OK (unknown bytes)"}


def m_get_url(ctx, a):
    h = ctx["host"]
    dest = a.get("dest")
    if h.vfs.exists(dest):
        return {"changed": False, "dest": dest, "msg": "file already exists"}
    if not ctx["check"]:
        h.vfs.write(dest, f"(descargado de {a.get('url')})\n", mode=str(a.get("mode", "0644")).lstrip("0").rjust(3, "0")[-3:], make_parents=True)
    return {"changed": True, "dest": dest, "status_code": 200, "url": a.get("url")}


def m_reboot(ctx, a):
    if ctx["check"]:
        return {"changed": True, "rebooted": False}
    return {"changed": True, "rebooted": True, "elapsed": 47}


def m_cron(ctx, a):
    h = ctx["host"]
    user = a.get("user", "root")
    path = f"/var/spool/cron/{'crontabs/' if h.family == 'debian' else ''}{user}"
    text = h.vfs.read(path) if h.vfs.isfile(path) else ""
    name = a.get("name", "")
    line = f"{a.get('minute', '*')} {a.get('hour', '*')} {a.get('day', '*')} {a.get('month', '*')} {a.get('weekday', '*')} {a.get('job', '')}"
    block = f"#Ansible: {name}\n{line}\n"
    pat = re.compile(rf"#Ansible: {re.escape(name)}\n.*\n?")
    new = pat.sub("" if a.get("state") == "absent" else block, text) if pat.search(text) else (text + ("" if a.get("state") == "absent" else block))
    if new == text:
        return {"changed": False, "jobs": [name]}
    if not ctx["check"]:
        h.vfs.write(path, new, mode="600", make_parents=True)
    return {"changed": True, "jobs": [name]}


def m_hostname(ctx, a):
    h = ctx["host"]
    cur = h.vfs.read("/etc/hostname").strip() if h.vfs.isfile("/etc/hostname") else ""
    if cur == a.get("name"):
        return {"changed": False, "name": cur}
    return _write_file(ctx, "/etc/hostname", a.get("name", "") + "\n")


MODULES = {"ping": m_ping, "command": m_command, "shell": lambda c, a: m_command(c, a, True), "raw": lambda c, a: m_command(c, a, True),
           "copy": m_copy, "template": lambda c, a: m_copy(c, a, True), "file": m_file, "lineinfile": m_lineinfile, "blockinfile": m_blockinfile,
           "replace": m_replace, "package": m_package, "dnf": lambda c, a: m_package(c, a, "dnf"), "yum": lambda c, a: m_package(c, a, "dnf"),
           "dnf5": lambda c, a: m_package(c, a, "dnf"), "apt": lambda c, a: m_package(c, a, "apt"), "zypper": lambda c, a: m_package(c, a, "zypper"),
           "service": m_service, "systemd": m_service, "systemd_service": m_service, "sysvinit": m_service, "user": m_user, "group": m_group, "sysctl": m_sysctl,
           "firewalld": m_firewalld, "stat": m_stat, "wait_for": m_wait_for, "uri": m_uri, "get_url": m_get_url, "reboot": m_reboot, "cron": m_cron,
           "hostname": m_hostname, "pause": lambda c, a: {"changed": False}, "seboolean": lambda c, a: {"changed": False}, "selinux": lambda c, a: {"changed": False},
           "timezone": lambda c, a: {"changed": False}, "authorized_key": lambda c, a: {"changed": False}, "known_hosts": lambda c, a: {"changed": False},
           "package_facts": lambda c, a: {"changed": False, "ansible_facts": {"packages": {p: [{"name": p}] for p in c["host"].packages}}},
           "service_facts": lambda c, a: {"changed": False, "ansible_facts": {"services": {f"{s}.service": {"name": f"{s}.service", "state": "running" if v == "active" else "stopped"} for s, v in c["host"].services.items()}}},
           "git": lambda c, a: {"changed": False, "after": sha(a.get("repo", ""), 40)}, "pip": lambda c, a: {"changed": False},
           "unarchive": lambda c, a: {"changed": False}, "fetch": lambda c, a: {"changed": False}, "slurp": lambda c, a: {"changed": False, "content": ""},
           "mount": lambda c, a: {"changed": False}, "ufw": lambda c, a: {"changed": False}, "modprobe": lambda c, a: {"changed": False}, "rpm_key": lambda c, a: {"changed": False},
           "yum_repository": lambda c, a: {"changed": False}, "apt_repository": lambda c, a: {"changed": False}, "apt_key": lambda c, a: {"changed": False},
           "find": lambda c, a: {"changed": False, "files": [], "matched": 0}, "tempfile": lambda c, a: {"changed": True, "path": "/tmp/ansible.tmp"},
           "getent": lambda c, a: {"changed": False}, "iptables": lambda c, a: {"changed": False}, "nmcli": lambda c, a: {"changed": False}}


# =========================================================================================== ejecución
STAR = 80


def header(kind, title):
    s = f"{kind} [{title}] "
    return s + "*" * max(3, STAR - len(s))


class Runner:
    def __init__(self, sess, proj, inventory_sources, opts, machine_cred=False, vault=None, out=None):
        self.sess, self.proj, self.o = sess, proj, opts
        self.machine_cred = machine_cred
        self.vault = vault
        self.inv = Inventory(proj, inventory_sources, vault)
        self.lines = out if out is not None else []
        self.stats = {}
        self.facts = {}
        self.hostvars_cache = {}
        self.extra = opts.get("extra_vars", {})
        self.remote_user = opts.get("user") or proj.opt("remote_user") or sess.username
        self.check = opts.get("check", False)
        self.diff = opts.get("diff", False)
        self.hosts = {}
        self.set_facts = {}
        self.registered = {}
        self.dead = set()

    def p(self, s=""):
        self.lines.append(s)

    def stat(self, h, k):
        self.stats.setdefault(h, {"ok": 0, "changed": 0, "unreachable": 0, "failed": 0, "skipped": 0, "rescued": 0, "ignored": 0})[k] += 1

    def search_paths(self, src, sub, ctx):
        out = []
        if ctx.get("role_path"):
            out += [f"{ctx['role_path']}/{sub}/{src}", f"{ctx['role_path']}/{src}"]
        pb = ctx.get("pb_dir", self.proj.cwd)
        out += [f"{pb}/{sub}/{src}", f"{pb}/{src}"]
        return out

    def find_file(self, src, sub, ctx):
        if src.startswith("/"):
            return src if self.proj.vfs.isfile(src) else None
        return next((p for p in self.search_paths(src, sub, ctx) if self.proj.vfs.isfile(p)), None)

    def host(self, name):
        if name not in self.hosts:
            hv = self.inv.host_vars(name) if name in self.inv.hosts else {}
            self.hosts[name] = Host(self, name, hv)
        return self.hosts[name]

    def base_vars(self, h, play_hosts):
        v = {"inventory_hostname": h.name, "inventory_hostname_short": h.name.split(".")[0], "group_names": self.inv.host_groups(h.name),
             "groups": {g: self.inv.group_hosts(g) for g in self.inv.groups}, "ansible_check_mode": self.check, "ansible_diff_mode": self.diff,
             "ansible_play_hosts": play_hosts, "ansible_play_hosts_all": play_hosts, "ansible_version": {"full": ANSIBLE_VERSION, "major": 2, "minor": 16},
             "playbook_dir": self.pb_dir, "ansible_managed": "Ansible managed", "omit": "__omit_place_holder__"}
        v.update(h.vars)
        v.update(self.facts.get(h.name, {}))
        if self.facts.get(h.name):
            v["ansible_facts"] = {k.replace("ansible_", "", 1): x for k, x in self.facts[h.name].items()}
        v["hostvars"] = HostVars(self)
        return v

    # ---------------------------------------------------------------- playbooks
    def run_playbook(self, path):
        text = self.proj.vfs.read(path)
        data = load_yaml(text, path)
        self.pb_dir = posixpath.dirname(path)
        if not isinstance(data, list):
            raise Fail(f"ERROR! A playbook must be a list of plays, got a {type(data).__name__} instead\n\nThe error appears to be in '{path}': line 1, column 1", 4)
        plays = self._expand_imports(data, path)
        # resolución temprana de módulos (como ansible-core al parsear)
        for play, pb in plays:
            for t in self._collect_tasks(play, pb):
                pass
        for play, pb in plays:
            self.pb_dir = posixpath.dirname(pb)
            self.run_play(play)
        return self.recap()

    def _expand_imports(self, data, path):
        out = []
        for item in data:
            if not isinstance(item, dict):
                raise Fail(f"ERROR! playbook entries must be either valid plays or 'import_playbook' statements\n\nThe error appears to be in '{path}'", 4)
            imp = item.get("import_playbook") or item.get("ansible.builtin.import_playbook")
            if imp:
                p = posixpath.normpath(posixpath.join(posixpath.dirname(path), imp))
                if not self.proj.vfs.isfile(p):
                    raise Fail(f"ERROR! Unable to retrieve file contents\nCould not find or access '{p}' on the Ansible Controller.", 1)
                sub = load_yaml(self.proj.vfs.read(p), p)
                out += self._expand_imports(sub, p)
                continue
            if "hosts" not in item:
                raise Fail(f"ERROR! the field 'hosts' is required but was not set\n\nThe error appears to be in '{path}'", 4)
            out.append((item, path))
        return out

    def _collect_tasks(self, play, pb):
        pbd = posixpath.dirname(pb)
        for sec in ("pre_tasks", "tasks", "post_tasks", "handlers"):
            for t in play.get(sec) or []:
                self._check_task(t, pb)
        for r in play.get("roles") or []:
            rname = r if isinstance(r, str) else (r.get("role") or r.get("name"))
            rp = self.role_path(rname, pbd)
            for f in ("tasks/main.yml", "handlers/main.yml"):
                if self.proj.vfs.isfile(f"{rp}/{f}"):
                    for t in load_yaml(self.proj.vfs.read(f"{rp}/{f}"), f"{rp}/{f}") or []:
                        self._check_task(t, f"{rp}/{f}")
        return []

    def _check_task(self, t, where):
        if not isinstance(t, dict):
            return
        for k in ("block", "rescue", "always"):
            for s in t.get(k) or []:
                self._check_task(s, where)
        mod = self.module_of(t)
        if mod is None and not any(k in t for k in ("block",)):
            raise Fail(f"ERROR! no module/action detected in task.\n\nThe error appears to be in '{where}': task {t.get('name', '?')!r}", 4)
        if mod:
            try:
                resolve_module(self.proj, mod)
            except Fail as e:
                raise Fail(e.msg + f"\n\nThe error appears to be in '{where}': task {t.get('name', '?')!r}\n\nThe offending line appears to be:\n\n  - name: {t.get('name', '')}\n    {mod}:\n    ^ here", 4)

    @staticmethod
    def module_of(t):
        for k in t:
            if k not in TASK_KEYS and not k.startswith("with_"):
                return k
        return None

    def role_path(self, name, pb_dir):
        for base in self.proj.roles_paths(pb_dir):
            if self.proj.vfs.isdir(f"{base}/{name}"):
                return f"{base}/{name}"
        raise Fail(f"ERROR! the role '{name}' was not found in " + ":".join(self.proj.roles_paths(pb_dir)) + f"\n\nThe error appears to be in '{pb_dir}'", 1)

    def _load_role(self, rname, pb_dir, params=None):
        rp = self.role_path(rname, pb_dir)
        vfs = self.proj.vfs

        def ld(rel):
            p = f"{rp}/{rel}"
            for c in (p, p.replace(".yml", ".yaml")):
                if vfs.isfile(c):
                    return load_yaml(vfs.read(c), c)
            return None
        role = {"name": rname, "path": rp, "defaults": ld("defaults/main.yml") or {}, "vars": ld("vars/main.yml") or {}, "tasks": ld("tasks/main.yml") or [],
                "handlers": ld("handlers/main.yml") or [], "params": params or {}}
        meta = ld("meta/main.yml") or {}
        role["deps"] = [d if isinstance(d, str) else d.get("role") for d in (meta.get("dependencies") or [])]
        return role

    def run_play(self, play):
        name = play.get("name") or play.get("hosts")
        pattern = str(play.get("hosts"))
        hosts = self.inv.match(T.render(pattern, self.extra))
        limit = self.o.get("limit")
        if limit:
            lim = self.inv.match(limit)
            hosts = [h for h in hosts if h in lim]
        self.p()
        if not hosts and pattern not in self.inv.groups and pattern not in self.inv.hosts and pattern != "all":
            self.p(f"[WARNING]: Could not match supplied host pattern, ignoring: {pattern}")
        self.p(header("PLAY", name))
        if not hosts:
            self.p("skipping: no hosts matched")
            return
        self.play_become = bool(play.get("become", False)) or self.o.get("become", False)
        play_vars = dict(play.get("vars") or {})
        for vf in play.get("vars_files") or []:
            p = self.proj.path(T.render(vf, play_vars), self.pb_dir)
            if not self.proj.vfs.isfile(p):
                raise Fail(f"ERROR! vars file {vf} was not found\nCould be in {p}", 1)
            play_vars.update(self.inv.load_vars_file(p))
        self.play_vars = play_vars
        active = []
        for hn in hosts:
            if hn in self.dead:
                continue
            active.append(hn)
        # carga de variables por host (puede fallar por vault)
        for hn in active:
            self.host(hn)
        self.notified = {}
        handlers = []
        tasks = []
        for t in play.get("pre_tasks") or []:
            tasks.append((t, None))
        roles = []
        for r in play.get("roles") or []:
            rname = r if isinstance(r, str) else (r.get("role") or r.get("name"))
            params = {} if isinstance(r, str) else {k: v for k, v in r.items() if k not in ("role", "name", "tags", "when", "become")}
            role = self._load_role(rname, self.pb_dir, params)
            for dep in role["deps"]:
                if dep and dep not in [x["name"] for x in roles]:
                    roles.append(self._load_role(dep, self.pb_dir))
            roles.append(role)
        for role in roles:
            for t in role["tasks"]:
                tasks.append((t, role))
            handlers += [(hd, role) for hd in role["handlers"]]
        for t in play.get("tasks") or []:
            tasks.append((t, None))
        post = [(t, None) for t in play.get("post_tasks") or []]
        handlers += [(hd, None) for hd in play.get("handlers") or []]
        self.handlers = handlers
        self.roles = roles
        # facts
        gather = play.get("gather_facts", True)
        gather = gather if isinstance(gather, bool) else str(gather).lower() in ("yes", "true")
        reachable = []
        if gather:
            self.p()
            self.p(header("TASK", "Gathering Facts"))
        for hn in active:
            h = self.host(hn)
            err = h.connect()
            if err:
                self.p(f"fatal: [{hn}]: UNREACHABLE! => {{\"changed\": false, \"msg\": \"{err}\", \"unreachable\": true}}")
                self.stat(hn, "unreachable")
                self.dead.add(hn)
                continue
            if gather:
                self.facts[hn] = h.facts
                self.p(f"ok: [{hn}]")
                self.stat(hn, "ok")
            reachable.append(hn)
        self.active = reachable
        for t, role in tasks:
            if not self.active:
                break
            self.run_task(t, role)
        self.flush_handlers()
        for t, role in post:
            self.run_task(t, role)
        self.flush_handlers()

    def flush_handlers(self):
        for hd, role in self.handlers:
            nm = hd.get("name")
            keys = {nm, hd.get("listen")} | ({f"{role['name']} : {nm}"} if role else set())
            hosts = [h for h in self.active if any(k in self.notified.get(h, set()) for k in keys if k)]
            if not hosts:
                continue
            self.run_task(hd, role, only=hosts, handler=True)
            for h in hosts:
                self.notified[h] -= keys
        self.notified = {}

    def task_vars(self, hn, role, task_vars=None, block_vars=None):
        h = self.host(hn)
        v = self.base_vars(h, self.active)
        merged = {}
        for r in self.roles:
            merged.update(r["defaults"])
        merged.update(v)
        merged.update(self.play_vars)
        if role:
            merged.update(role["vars"])
            merged.update(role["params"])
            merged["role_path"] = role["path"]
            merged["role_name"] = role["name"]
        merged.update(block_vars or {})
        merged.update(task_vars or {})
        merged.update(self.set_facts.get(hn, {}))
        merged.update(self.registered.get(hn, {}))
        merged.update(self.extra)
        return merged

    def _tags_ok(self, t, role):
        tags = t.get("tags") or []
        if isinstance(tags, str):
            tags = [x.strip() for x in tags.split(",")]
        want, skip = self.o.get("tags"), self.o.get("skip_tags")
        if "always" in tags and not (skip and "always" in skip):
            return True
        if want and "all" not in want and not (set(want) & set(tags)):
            return False
        if skip and set(skip) & set(tags):
            return False
        return True

    def run_task(self, t, role, only=None, handler=False, block_vars=None, inherited_tags=None):
        if "block" in t:
            bv = dict(block_vars or {})
            bv.update(t.get("vars") or {})
            failed_before = set(self.dead)
            for sub in t["block"]:
                st = dict(sub)
                if "become" in t and "become" not in st:
                    st["become"] = t["become"]
                if "when" in t:
                    st["when"] = ([t["when"]] if not isinstance(t["when"], list) else t["when"]) + ([st["when"]] if "when" in st and not isinstance(st["when"], list) else st.get("when", []))
                if "tags" in t:
                    st.setdefault("tags", t["tags"])
                self.run_task(st, role, only, handler, bv)
            newly = self.block_failed if hasattr(self, "block_failed") else set()
            if t.get("rescue") and newly:
                for h in list(newly):
                    self.dead.discard(h)
                    if h not in self.active:
                        self.active.append(h)
                    self.stats[h]["failed"] -= 1
                    self.stat(h, "rescued")
                self.block_failed = set()
                for sub in t["rescue"]:
                    self.run_task(sub, role, list(newly), handler, bv)
            for sub in t.get("always") or []:
                self.run_task(sub, role, only, handler, bv)
            return
        if not self._tags_ok(t, role) and not handler:
            return
        mod = self.module_of(t)
        short, coll = resolve_module(self.proj, mod)
        raw_args = t.get(mod)
        if mod.endswith(("include_tasks", "import_tasks")):
            f = raw_args if isinstance(raw_args, str) else (raw_args or {}).get("file")
            base = f"{role['path']}/tasks" if role else self.pb_dir
            p = posixpath.normpath(posixpath.join(base, f))
            sub = load_yaml(self.proj.vfs.read(p), p) or []
            for s in sub:
                self.run_task(s, role, only, handler, dict(block_vars or {}, **(t.get("vars") or {})))
            return
        if mod.endswith(("include_role", "import_role")):
            rname = raw_args.get("name") if isinstance(raw_args, dict) else raw_args
            r = self._load_role(rname, self.pb_dir)
            self.roles.append(r)
            self.handlers += [(hd, r) for hd in r["handlers"]]
            for s in r["tasks"]:
                self.run_task(s, r, only, handler, dict(block_vars or {}, **(t.get("vars") or {})))
            return
        if short == "meta":
            if raw_args == "flush_handlers":
                self.flush_handlers()
            return
        name = t.get("name") or (f"{mod}" if not isinstance(raw_args, str) else f"{mod} {raw_args}"[:60])
        hosts = [h for h in (only or self.active) if h not in self.dead]
        if not hosts:
            return
        title = (f"{role['name']} : " if role else "") + str(T.render(name, self.extra) if "{{" not in str(name) else name)
        self.p()
        self.p(header("RUNNING HANDLER" if handler else "TASK", title))
        self.block_failed = set()
        for hn in hosts:
            self._run_on_host(t, mod, short, raw_args, role, hn, block_vars, handler)

    def _run_on_host(self, t, mod, short, raw_args, role, hn, block_vars, handler):
        h = self.host(hn)
        tv = t.get("vars") or {}
        try:
            vars_ = self.task_vars(hn, role, tv, block_vars)
            if "when" in t and not T.cond(t["when"], vars_):
                self.p(f"skipping: [{hn}]")
                self.stat(hn, "skipped")
                return
            loop = t.get("loop", t.get("with_items", t.get("with_list")))
            if "with_dict" in t:
                loop = [{"key": k, "value": v} for k, v in T.render(t["with_dict"], vars_).items()]
            items = None
            if loop is not None:
                items = T.render(loop, vars_)
                if isinstance(items, str):
                    items = [items]
                if "with_items" in t:
                    items = [x for i in items for x in (i if isinstance(i, list) else [i])]
        except Undefined as e:
            self._fatal(hn, {"msg": f"The conditional check '{e.cond}' failed. The error was: error while evaluating conditional ({e.cond}): {e.msg}" if e.cond else
                             f"The task includes an option with an undefined variable. The error was: {e.msg}. {e.msg}\n\nThe error appears to be in '{role['path'] + '/tasks/main.yml' if role else self.pb_dir}': task '{t.get('name', '')}'"}, t)
            return
        lc = t.get("loop_control") or {}
        lvar = lc.get("loop_var", "item")
        results, any_changed, any_failed = [], False, False
        diffs = []
        for it in (items if items is not None else [None]):
            v2 = dict(vars_)
            if items is not None:
                v2[lvar] = it
            ctx = {"host": h, "run": self, "vars": v2, "check": self.check if t.get("check_mode") is None else bool(t.get("check_mode")),
                   "diff": self.diff if t.get("diff") is None else bool(t.get("diff")), "become": bool(t.get("become", self.play_become)),
                   "role_path": role["path"] if role else None, "pb_dir": self.pb_dir}
            try:
                if isinstance(raw_args, str):
                    args = {"_raw_params": T.render(raw_args, v2)}
                    if short in ("command", "shell"):
                        for kv in re.findall(r"\b(creates|removes|chdir)=(\S+)", args["_raw_params"]):
                            args[kv[0]] = kv[1]
                        args["_raw_params"] = re.sub(r"\b(creates|removes|chdir)=\S+\s*", "", args["_raw_params"]).strip()
                    elif short not in ("include_vars",):
                        args = dict(re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|\S+)", args["_raw_params"]))
                        args = {k: v.strip("'\"") for k, v in args.items()} or {"_raw_params": T.render(raw_args, v2), "msg": T.render(raw_args, v2)}
                else:
                    args = T.render(dict(raw_args or {}), v2)
                if t.get("args"):
                    args.update(T.render(t["args"], v2))
                args = {k: v for k, v in args.items() if v != "__omit_place_holder__"}
                res = self._exec(short, args, ctx, hn, v2, t)
            except Undefined as e:
                res = {"failed": True, "msg": f"The task includes an option with an undefined variable. The error was: {e.msg}. {e.msg}"}
            except Fail as e:
                if e.msg.startswith("ERROR!"):
                    raise
                res = {"failed": True, "msg": e.msg}
            if "changed_when" in t and not res.get("failed") and not res.get("skipped"):
                try:
                    res["changed"] = T.cond(t["changed_when"], dict(v2, **{t["register"]: res} if t.get("register") else v2))
                except Fail:
                    pass
            if "failed_when" in t:
                try:
                    res["failed"] = T.cond(t["failed_when"], dict(v2, **{t["register"]: res} if t.get("register") else v2))
                    if not res["failed"]:
                        res.pop("msg", None) if res.get("msg") == "non-zero return code" else None
                except Fail:
                    pass
            if items is not None:
                res["item"] = it
                res["ansible_loop_var"] = lvar
            results.append(res)
            any_changed |= bool(res.get("changed"))
            any_failed |= bool(res.get("failed"))
            if res.get("diff") and ctx["diff"]:
                diffs.append(res["diff"])
            if items is not None:
                self._print_item(hn, res, it, lc, t)
            if res.get("ansible_facts"):
                self.facts.setdefault(hn, {}).update(res["ansible_facts"])
        for dd in diffs:
            before, after, path = dd
            self.p("\n".join(difflib.unified_diff(before.splitlines(), after.splitlines(), f"before: {path}", f"after: {path}", lineterm="")))
        final = results[0] if items is None else {"changed": any_changed, "failed": any_failed, "results": results, "msg": "All items completed" if not any_failed else "One or more items failed"}
        if t.get("register"):
            self.registered.setdefault(hn, {})[t["register"]] = final
        if final.get("skipped") and items is None:
            self.p(f"skipping: [{hn}]")
            self.stat(hn, "skipped")
            return
        if any_failed:
            if t.get("ignore_errors"):
                if items is None:
                    self.p(f"fatal: [{hn}]: FAILED! => {self._fmt(final, t)}")
                self.p("...ignoring")
                self.stat(hn, "ignored")
                self.stat(hn, "ok")
                return
            if items is None:
                self._fatal(hn, final, t)
            else:
                self._fatal(hn, final, t, printed=True)
            return
        if t.get("notify") and any_changed:
            ns = t["notify"] if isinstance(t["notify"], list) else [t["notify"]]
            for n in ns:
                n = T.render(n, self.extra) if isinstance(n, str) else n
                self.notified.setdefault(hn, set()).add(n)
                if role:
                    self.notified[hn].add(f"{role['name']} : {n}")
        if items is None:
            if short == "debug":
                self.p(f"ok: [{hn}] => " + json.dumps({k: v for k, v in final.items() if k not in ("changed",)}, indent=4, ensure_ascii=False, default=str))
            elif any_changed:
                self.p(f"changed: [{hn}]" + (f" => {self._fmt(final, t)}" if self.o.get("verbose") else ""))
            else:
                self.p(f"ok: [{hn}]" + (f" => {self._fmt(final, t)}" if self.o.get("verbose") else ""))
        else:
            if any_changed:
                pass
        self.stat(hn, "changed" if any_changed else "ok")
        if any_changed:
            self.stat(hn, "ok")

    def _print_item(self, hn, res, it, lc, t):
        label = lc.get("label")
        shown = T.render(label, {"item": it}) if label else it
        if isinstance(shown, (dict, list)):
            shown = json.dumps(shown, ensure_ascii=False)
        if res.get("failed"):
            self.p(f"failed: [{hn}] (item={shown}) => {self._fmt(res, t)}")
        elif res.get("skipped"):
            self.p(f"skipping: [{hn}] (item={shown})")
        elif res.get("changed"):
            self.p(f"changed: [{hn}] => (item={shown})")
        else:
            self.p(f"ok: [{hn}] => (item={shown})")

    def _fmt(self, res, t):
        if t.get("no_log"):
            return json.dumps({"censored": "the output has been hidden due to the fact that 'no_log: true' was specified for this result", "changed": bool(res.get("changed"))})
        r = {k: v for k, v in res.items() if k not in ("diff",)}
        r.setdefault("changed", False)
        return json.dumps(r, ensure_ascii=False, default=str)

    def _fatal(self, hn, res, t, printed=False):
        if not printed:
            self.p(f"fatal: [{hn}]: FAILED! => {self._fmt(res, t)}")
        self.stat(hn, "failed")
        self.dead.add(hn)
        self.block_failed.add(hn)
        if hn in self.active:
            self.active.remove(hn)

    def _exec(self, short, args, ctx, hn, v2, t):
        if short == "debug":
            if "var" in args:
                vn = args["var"]
                try:
                    val = T.render("{{ " + vn + " }}", v2)
                except Undefined:
                    val = "VARIABLE IS NOT DEFINED!"
                return {"changed": False, vn: val}
            return {"changed": False, "msg": args.get("msg", args.get("_raw_params", "Hello world!"))}
        if short == "set_fact":
            facts = {k: v for k, v in args.items() if k not in ("cacheable", "_raw_params")}
            self.set_facts.setdefault(hn, {}).update(facts)
            return {"changed": False, "ansible_facts": facts}
        if short == "assert":
            that = args.get("that") or []
            that = that if isinstance(that, list) else [that]
            for c in that:
                if not T.cond(c, v2):
                    return {"failed": True, "assertion": c, "evaluated_to": False, "msg": args.get("fail_msg") or args.get("msg") or "Assertion failed"}
            return {"changed": False, "msg": args.get("success_msg", "All assertions passed")}
        if short == "fail":
            return {"failed": True, "msg": args.get("msg", "Failed as requested from task")}
        if short in ("setup", "gather_facts"):
            self.facts[hn] = ctx["host"].facts
            return {"changed": False, "ansible_facts": ctx["host"].facts}
        if short == "include_vars":
            f = args.get("file") or args.get("_raw_params")
            p = self.find_file(f, "vars", ctx)
            if not p:
                return {"failed": True, "msg": f"Could not find or access '{f}'"}
            data = self.inv.load_vars_file(p)
            self.set_facts.setdefault(hn, {}).update(data)
            return {"changed": False, "ansible_facts": data}
        fn = MODULES.get(short)
        if not fn:
            return {"failed": True, "msg": f"(simulador) el módulo {short} no está implementado"}
        if ctx["host"].server is None and short in ("package", "dnf", "apt", "service", "user", "sysctl", "firewalld"):
            return {"failed": True, "msg": "(simulador) en localhost solo se admiten módulos de ficheros, command/shell y debug"}
        return fn(ctx, args)

    def recap(self):
        self.p()
        self.p(header("PLAY RECAP", "")[: -0] if False else "PLAY RECAP " + "*" * (STAR - 11))
        for hn in sorted(self.stats):
            s = self.stats[hn]
            self.p(f"{hn.ljust(26)} : ok={str(s['ok']).ljust(4)} changed={str(s['changed']).ljust(4)} unreachable={str(s['unreachable']).ljust(4)} "
                   f"failed={str(s['failed']).ljust(4)} skipped={str(s['skipped']).ljust(4)} rescued={str(s['rescued']).ljust(4)} ignored={s['ignored']}")
        self.p()
        if any(s["failed"] for s in self.stats.values()):
            return 2
        if any(s["unreachable"] for s in self.stats.values()):
            return 4
        return 0


class HostVars(dict):
    def __init__(self, run):
        super().__init__()
        self.run = run

    def __contains__(self, k):
        return k in self.run.inv.hosts

    def __getitem__(self, k):
        h = self.run.host(k)
        v = dict(h.vars)
        v.update(self.run.facts.get(k, {}))
        v.update(self.run.set_facts.get(k, {}))
        v["inventory_hostname"] = k
        return v

    def keys(self):
        return list(self.run.inv.hosts)


# =========================================================================================== CLI común
def _proj(sess):
    if sess.host["type"] != "workstation":
        raise Fail("ansible: (simulador) ejecútalo desde tu estación de trabajo (los servidores son los nodos gestionados)")
    return Project(sess.wvfs(), sess.cwd, sess.env, sess.home)


def _vault_password(sess, proj, o, required=False):
    vf = o.get("vault-password-file") or o.get("vault-id") or sess.env.get("ANSIBLE_VAULT_PASSWORD_FILE") or proj.opt("vault_password_file")
    if vf:
        vf = vf.split("@", 1)[-1]
        p = proj.path(vf)
        if not proj.vfs.isfile(p):
            raise Fail(f"ERROR! The vault password file {p} was not found", 1)
        return proj.vfs.read(p).strip()
    if o.get("ask-vault-pass"):
        if not sess.interactive:
            raise Fail("ERROR! A vault password must be specified to decrypt data (modo no interactivo: usa --vault-password-file)", 1)
        return sess.read_secret("Vault password: ")
    if required:
        raise Fail("ERROR! A vault password must be specified to decrypt data", 1)
    return None


def _inv_sources(proj, o):
    srcs = o.get("i") or []
    if not srcs:
        dflt = proj.opt("inventory")
        if dflt:
            srcs = [x.strip() for x in dflt.split(",") if x.strip()]
            srcs = [proj.path(s, proj.base) for s in srcs]
        else:
            srcs = ["/etc/ansible/hosts"]
    else:
        srcs = [proj.path(s) if not ("," in s and not proj.vfs.exists(proj.path(s))) else s for s in srcs]
    return srcs


def _extra_vars(proj, vals):
    out = {}
    for ev in vals or []:
        if ev.startswith("@"):
            p = proj.path(ev[1:])
            out.update(load_yaml(proj.vfs.read(p), p) or {})
        elif ev.strip().startswith("{"):
            try:
                out.update(json.loads(ev))
            except ValueError:
                out.update(yaml.safe_load(ev) or {})
        else:
            for kv in re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|\S+)", ev):
                out[kv[0]] = kv[1].strip("'\"")
    return out


COMMON = dict(values={"i": ["-i", "--inventory", "--inventory-file"], "l": ["-l", "--limit"], "e": ["-e", "--extra-vars"], "u": ["-u", "--user"],
                      "vault-password-file": ["--vault-password-file", "--vault-pass-file"], "vault-id": ["--vault-id"], "t": ["-t", "--tags"],
                      "skip-tags": ["--skip-tags"], "f": ["-f", "--forks"], "m": ["-m", "--module-name"], "a": ["-a", "--args"], "become-user": ["--become-user"],
                      "start-at-task": ["--start-at-task"], "c": ["-c", "--connection"], "private-key": ["--private-key", "--key-file"]},
              multi={"i": ["-i", "--inventory", "--inventory-file"], "e": ["-e", "--extra-vars"]},
              bools={"b": ["-b", "--become"], "C": ["-C", "--check"], "D": ["-D", "--diff"], "ask-vault-pass": ["-J", "--ask-vault-pass", "--ask-vault-password"],
                     "list-hosts": ["--list-hosts"], "list-tasks": ["--list-tasks"], "list-tags": ["--list-tags"], "syntax-check": ["--syntax-check"],
                     "v": ["-v"], "vv": ["-vv"], "vvv": ["-vvv"], "o": ["-o", "--one-line"], "K": ["-K", "--ask-become-pass"], "k": ["-k", "--ask-pass"],
                     "flush-cache": ["--flush-cache"], "force-handlers": ["--force-handlers"], "step": ["--step"]})


def _opts(o, proj):
    tags = [x.strip() for x in (o.get("t") or "").split(",") if x.strip()] or None
    skip = [x.strip() for x in (o.get("skip-tags") or "").split(",") if x.strip()] or None
    return {"check": o.get("C"), "diff": o.get("D"), "limit": o.get("l"), "tags": tags, "skip_tags": skip, "extra_vars": _extra_vars(proj, o.get("e")),
            "become": o.get("b"), "user": o.get("u"), "verbose": o.get("v") or o.get("vv") or o.get("vvv")}


# =========================================================================================== ansible-playbook
@command("ansible-playbook", help="Ejecuta playbooks (--check, --diff, -i, -l/--limit, -t/--tags, -e, --vault-password-file) contra los servidores del laboratorio", area=A,
         usage="cd ~/repos/ansible-ops && ansible-playbook playbooks/common.yml --check --diff")
def ansible_playbook(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return "usage: ansible-playbook [-h] [--version] [-v] [--private-key PRIVATE_KEY_FILE] [-u REMOTE_USER] [-i INVENTORY] [-l SUBSET] [-e EXTRA_VARS] [--vault-password-file]\n                        [-t TAGS] [--skip-tags SKIP_TAGS] [-C] [-D] [-b] [--list-hosts] [--list-tasks] [--syntax-check] playbook [playbook ...]"
    if args[0] == "--version":
        return f"ansible-playbook [core {ANSIBLE_VERSION}]\n  config file = {_proj(sess).cfg_path or 'None'}\n  python version = 3.11.7\n  jinja version = 3.1.4"
    proj = _proj(sess)
    pos, o, _ = parse_flags(args, **COMMON, cmd="ansible-playbook")
    if not pos:
        raise Fail("ERROR! You must specify a playbook file to run", 5)
    vault = _vault_password(sess, proj, o)
    opts = _opts(o, proj)
    out = []
    if proj.cfg_path:
        pass
    else:
        out.append("[WARNING]: No inventory was parsed, only implicit localhost is available") if not o.get("i") else None
    run = Runner(sess, proj, _inv_sources(proj, o), opts, vault=vault, out=out)
    rc = 0
    for pb in pos:
        path = proj.path(pb)
        if not proj.vfs.isfile(path):
            raise Fail(f"ERROR! the playbook: {pb} could not be found", 1)
        if o.get("syntax-check"):
            data = load_yaml(proj.vfs.read(path), path)
            run.pb_dir = posixpath.dirname(path)
            for play, p2 in run._expand_imports(data, path):
                run._collect_tasks(play, p2)
            out.append(f"\nplaybook: {pb}")
            continue
        if o.get("list-hosts") or o.get("list-tasks") or o.get("list-tags"):
            data = load_yaml(proj.vfs.read(path), path)
            run.pb_dir = posixpath.dirname(path)
            out.append(f"\nplaybook: {pb}")
            for i, (play, p2) in enumerate(run._expand_imports(data, path), 1):
                hosts = run.inv.match(str(play["hosts"]))
                if opts["limit"]:
                    hosts = [h for h in hosts if h in run.inv.match(opts["limit"])]
                out.append(f"\n  play #{i} ({play['hosts']}): {play.get('name', play['hosts'])}\tTAGS: []")
                if o.get("list-hosts"):
                    out.append(f"    pattern: ['{play['hosts']}']\n    hosts ({len(hosts)}):")
                    out += [f"      {h}" for h in hosts]
                if o.get("list-tasks") or o.get("list-tags"):
                    out.append("    tasks:")
                    pbd = posixpath.dirname(p2)
                    for r in play.get("roles") or []:
                        rn = r if isinstance(r, str) else r.get("role")
                        role = run._load_role(rn, pbd)
                        for t in role["tasks"]:
                            out.append(f"      {rn} : {t.get('name', run.module_of(t))}\tTAGS: {t.get('tags', [])}")
                    for t in (play.get("pre_tasks") or []) + (play.get("tasks") or []) + (play.get("post_tasks") or []):
                        out.append(f"      {t.get('name', run.module_of(t))}\tTAGS: {t.get('tags', [])}")
            continue
        try:
            rc = max(rc, run.run_playbook(path))
        except Fail as e:
            text = join(out)
            return Result((text + "\n") if text else "", e.msg + "\n", e.rc or 1)
    text = join(out)
    return Result(text + "\n", "", rc) if rc else text


# =========================================================================================== ansible (ad hoc)
@command("ansible", help="Comandos ad hoc de Ansible (ansible <patrón> -m <módulo> -a <args>)", area=A,
         usage="ansible all -m ping | ansible web -m ansible.builtin.shell -a 'uptime' | ansible rhel -b -m dnf -a 'name=tmux state=present'")
def ansible_cmd(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return "usage: ansible [-h] [--version] [-v] [-b] [-i INVENTORY] [-l SUBSET] [-m MODULE_NAME] [-a MODULE_ARGS] [-C] [-D] [-o] pattern"
    if args[0] == "--version":
        proj = _proj(sess)
        return (f"ansible [core {ANSIBLE_VERSION}]\n  config file = {proj.cfg_path or 'None'}\n  configured module search path = ['{sess.home}/.ansible/plugins/modules']\n"
                f"  ansible python module location = /usr/lib/python3/dist-packages/ansible\n  ansible collection location = {':'.join(proj.collections_paths())}\n"
                f"  executable location = /usr/bin/ansible\n  python version = 3.11.7 (main, Dec  8 2023, 18:56:58) [GCC 11.4.0] (/usr/bin/python3)\n  jinja version = 3.1.4\n  libyaml = True")
    proj = _proj(sess)
    pos, o, _ = parse_flags(args, **COMMON, cmd="ansible")
    if not pos:
        raise Fail("ERROR! Missing target hosts", 5)
    pattern = pos[0]
    mod = o.get("m") or "command"
    marg = o.get("a") or ""
    if mod in ("command", "shell", "ansible.builtin.command", "ansible.builtin.shell") and not marg:
        raise Fail(f"ERROR! No argument passed to {mod} module", 5)
    vault = _vault_password(sess, proj, o)
    opts = _opts(o, proj)
    run = Runner(sess, proj, _inv_sources(proj, o), opts, vault=vault, out=[])
    run.pb_dir = sess.cwd
    hosts = run.inv.match(pattern)
    if o.get("l"):
        hosts = [h for h in hosts if h in run.inv.match(o["l"])]
    if not hosts:
        return Result("", f"[WARNING]: No hosts matched, nothing to do\n", 0)
    if o.get("list-hosts"):
        return join([f"  hosts ({len(hosts)}):"] + [f"    {h}" for h in hosts])
    try:
        short, _c = resolve_module(proj, mod)
    except Fail as e:
        return Result("", e.msg + "\n", 4)
    run.play_vars, run.roles, run.active, run.notified, run.handlers = {}, [], hosts, {}, []
    run.play_become = bool(o.get("b"))
    out, rc = [], 0
    for hn in hosts:
        try:
            h = run.host(hn)
        except Fail as e:
            return Result("", e.msg + "\n", 1)
        err = h.connect()
        if err:
            out.append(f"{hn} | UNREACHABLE! => {{\n    \"changed\": false,\n    \"msg\": \"{err}\",\n    \"unreachable\": true\n}}")
            rc = max(rc, 4)
            continue
        run.facts[hn] = h.facts
        vars_ = run.task_vars(hn, None)
        ctx = {"host": h, "run": run, "vars": vars_, "check": bool(o.get("C")), "diff": bool(o.get("D")), "become": bool(o.get("b")), "role_path": None, "pb_dir": sess.cwd}
        try:
            if short in ("command", "shell", "raw"):
                args_ = {"_raw_params": T.render(marg, vars_)}
            else:
                args_ = {k: v.strip("'\"") for k, v in re.findall(r"(\w+)=(\"[^\"]*\"|'[^']*'|\S+)", T.render(marg, vars_))}
                if not args_ and marg:
                    try:
                        args_ = json.loads(marg)
                    except ValueError:
                        args_ = {"_raw_params": marg, "msg": marg}
            if short == "setup":
                res = {"ansible_facts": h.facts, "changed": False}
            else:
                res = run._exec(short, args_, ctx, hn, vars_, {})
        except Fail as e:
            res = {"failed": True, "msg": e.msg}
        if res.get("diff") and ctx["diff"]:
            b, a, p = res["diff"]
            out.append("\n".join(difflib.unified_diff(b.splitlines(), a.splitlines(), f"before: {p}", f"after: {p}", lineterm="")))
        if short in ("command", "shell", "raw") and not res.get("skipped"):
            status = "FAILED" if res.get("failed") else ("CHANGED" if res.get("changed") else "SUCCESS")
            body = (res.get("stdout", "") + ("\n" + res["stderr"] if res.get("stderr") else "")).strip("\n")
            if o.get("o"):
                out.append(f"{hn} | {status} | rc={res.get('rc', 0)} | (stdout) {body.replace(chr(10), chr(92) + 'n')}")
            else:
                out.append(f"{hn} | {status} | rc={res.get('rc', 0)} >>\n{body}" + ("\nnon-zero return code" if res.get("failed") else ""))
        else:
            status = "FAILED!" if res.get("failed") else ("CHANGED" if res.get("changed") else "SUCCESS")
            res2 = {k: v for k, v in res.items() if k not in ("diff",)}
            if short != "setup":
                res2 = {"ansible_facts": {"discovered_interpreter_python": "/usr/bin/python3"}, **res2}
            res2.setdefault("changed", False)
            out.append(f"{hn} | {status} => " + (json.dumps(res2, ensure_ascii=False, default=str) if o.get("o") else json.dumps(res2, indent=4, ensure_ascii=False, default=str)))
        if res.get("failed"):
            rc = max(rc, 2)
    text = join(out)
    return Result(text + "\n", "", rc) if rc else text


# =========================================================================================== ansible-inventory
@command("ansible-inventory", help="Muestra el inventario (--list, --graph, --host)", area=A, usage="ansible-inventory --graph | ansible-inventory --host rhel9-app01")
def ansible_inventory(sess, args, stdin):
    proj = _proj(sess)
    pos, o, _ = parse_flags(args, values={"i": ["-i", "--inventory"], "host": ["--host"], "vault-password-file": ["--vault-password-file"]}, multi={"i": ["-i", "--inventory"]},
                            bools={"list": ["--list"], "graph": ["--graph"], "vars": ["--vars"], "yaml": ["-y", "--yaml"], "toml": ["--toml"], "ask-vault-pass": ["--ask-vault-pass", "-J"],
                                   "export": ["--export"]}, cmd="ansible-inventory")
    vault = _vault_password(sess, proj, o)
    inv = Inventory(proj, _inv_sources(proj, o), vault)

    def hv(h):
        try:
            return inv.host_vars(h)
        except Fail as e:
            if "vault" in e.msg:
                v = {}
                for g in ["all"] + inv.host_groups(h):
                    v.update(inv.groups[g]["vars"])
                v.update(inv.hosts[h])
                return v
            raise
    if o["host"]:
        if o["host"] not in inv.hosts:
            raise Fail(f"ERROR! You must pass a single valid host to --host parameter", 1)
        return json.dumps(inv.host_vars(o["host"]), indent=4, ensure_ascii=False, default=str)
    if o["graph"]:
        lines = []

        def walk(g, ind):
            lines.append("  " * ind + ("|--" if ind else "") + f"@{g}:")
            for c in inv.groups[g]["children"]:
                walk(c, ind + 1)
            for h in inv.groups[g]["hosts"]:
                lines.append("  " * (ind + 1) + f"|--{h}")
                if o["vars"]:
                    for k, v in inv.hosts[h].items():
                        lines.append("  " * (ind + 2) + f"|--{{{k} = {v}}}")
        walk(pos[0] if pos else "all", 0)
        return join(lines)
    data = {"_meta": {"hostvars": {h: hv(h) for h in inv.hosts}}}
    for g, d in inv.groups.items():
        e = {}
        if d["hosts"]:
            e["hosts"] = d["hosts"]
        if d["children"]:
            e["children"] = d["children"]
        if e:
            data[g] = e
    if o["yaml"]:
        def tree(g):
            d = inv.groups[g]
            e = {}
            if d["hosts"]:
                e["hosts"] = {h: (hv(h) if not o["export"] else inv.hosts[h]) or None for h in d["hosts"]}
            if d["children"]:
                e["children"] = {c: tree(c) for c in d["children"]}
            return e
        return yaml.safe_dump({"all": tree("all")}, sort_keys=False, allow_unicode=True, default_flow_style=False)
    return json.dumps(data, indent=4, ensure_ascii=False, default=str)


# =========================================================================================== ansible-galaxy
COLLECTION_VERSIONS = {"ansible.posix": "1.5.4", "community.general": "8.6.1", "community.postgresql": "3.4.1", "kubernetes.core": "3.2.0", "community.docker": "3.10.3",
                       "amazon.aws": "8.0.0", "azure.azcollection": "2.4.0", "google.cloud": "1.3.0", "redhat.rhel_system_roles": "1.23.0", "community.crypto": "2.20.0"}
ROLE_VERSIONS = {"geerlingguy.java": "2.4.0", "geerlingguy.docker": "7.1.0", "geerlingguy.postgresql": "3.5.2", "geerlingguy.nginx": "3.2.0", "geerlingguy.node_exporter": "2.1.0"}


@command("ansible-galaxy", help="Instala colecciones/roles (collection install -r, role init/install, list)", area=A,
         usage="ansible-galaxy collection install -r collections/requirements.yml | ansible-galaxy role init roles/redis | ansible-galaxy collection list")
def ansible_galaxy(sess, args, stdin):
    proj = _proj(sess)
    if not args or args[0] in ("-h", "--help"):
        return "usage: ansible-galaxy [-h] [--version] [-v] TYPE ...\n\npositional arguments:\n  TYPE\n    collection  Manage an Ansible Galaxy collection.\n    role        Manage an Ansible Galaxy role."
    kind = args[0] if args[0] in ("collection", "role") else "role"
    rest = args[1:] if args[0] in ("collection", "role") else args
    if not rest:
        raise Fail(f"usage: ansible-galaxy {kind} [-h] ACTION ...", 2)
    action, rest = rest[0], rest[1:]
    pos, o, _ = parse_flags(rest, values={"r": ["-r", "--requirements-file", "--role-file"], "p": ["-p", "--collections-path", "--roles-path"], "init-path": ["--init-path"]},
                            bools={"force": ["-f", "--force"], "upgrade": ["-U", "--upgrade"], "offline": ["--offline"]}, cmd="ansible-galaxy")
    vfs = proj.vfs
    if kind == "collection":
        base = proj.path(o["p"]) if o["p"] else proj.collections_paths()[0]
        if action == "install":
            reqs = []
            if o["r"]:
                rp = proj.path(o["r"])
                if not vfs.isfile(rp):
                    raise Fail(f"ERROR! The requirements file '{rp}' does not exist.", 1)
                data = load_yaml(vfs.read(rp), rp) or {}
                for c in data.get("collections") or []:
                    reqs.append((c if isinstance(c, str) else c["name"], None if isinstance(c, str) else c.get("version")))
            reqs += [(n.split(":")[0], None) for n in pos]
            if not reqs:
                raise Fail("ERROR! You must specify a collection name or a requirements file.", 1)
            out = ["Starting galaxy collection install process", "Process install dependency map"]
            to_install = []
            for n, ver in reqs:
                if n not in COLLECTION_VERSIONS:
                    raise Fail(f"ERROR! Failed to resolve the requested dependencies map. Could not satisfy the following requirements:\n* {n}:* (direct request)", 1)
                path = f"{base}/ansible_collections/{n.replace('.', '/')}"
                if vfs.isfile(f"{path}/MANIFEST.json") and not (o["force"] or o["upgrade"]):
                    out.append(f"Nothing to do. All requested collections are already installed. If you want to reinstall them, consider using `--force`.")
                    continue
                to_install.append((n, path))
            if to_install:
                out.append("Starting collection install process")
            for n, path in to_install:
                v = COLLECTION_VERSIONS[n]
                out += [f"Downloading https://galaxy.ansible.com/api/v3/plugin/ansible/content/published/collections/artifacts/{n.replace('.', '-')}-{v}.tar.gz to {sess.home}/.ansible/tmp/ansible-local-{sha(n, 6)}/tmp{sha(n, 6)}/{n.replace('.', '-')}-{v}-{sha(n, 6)}",
                        f"Installing '{n}:{v}' to '{path}'", f"{n}:{v} was installed successfully"]
                vfs.write(f"{path}/MANIFEST.json", json.dumps({"collection_info": {"namespace": n.split(".")[0], "name": n.split(".")[1], "version": v}}, indent=2), owner=sess.username, make_parents=True)
                vfs.write(f"{path}/plugins/modules/README.md", f"Módulos de {n} (simulados)\n", owner=sess.username, make_parents=True)
            return join(out)
        if action == "list":
            out = []
            for p in proj.collections_paths() + ["/usr/lib/python3/dist-packages/ansible_collections"]:
                found = []
                root = f"{p}/ansible_collections"
                if vfs.isdir(root):
                    for ns in sorted(vfs.listdir(root)):
                        for nm in sorted(vfs.listdir(f"{root}/{ns}")) if vfs.isdir(f"{root}/{ns}") else []:
                            mf = f"{root}/{ns}/{nm}/MANIFEST.json"
                            if vfs.isfile(mf):
                                found.append((f"{ns}.{nm}", json.loads(vfs.read(mf))["collection_info"]["version"]))
                if found:
                    out += ["", f"# {root}", table(["Collection", "Version"], found)]
            return join(out) if out else "(no hay colecciones instaladas fuera de ansible.builtin)"
        if action == "init":
            if not pos or pos[0].count(".") != 1:
                raise Fail("ERROR! Invalid collection name '...', name must be in the format <namespace>.<collection>.", 1)
            ns, nm = pos[0].split(".")
            d = proj.path(f"{o['init-path'] or '.'}/{ns}/{nm}")
            for rel, c in {"galaxy.yml": f"namespace: {ns}\nname: {nm}\nversion: 1.0.0\nreadme: README.md\nauthors:\n  - {sess.username}\n", "README.md": f"# {pos[0]}\n",
                           "plugins/README.md": "", "roles/.keep": "", "meta/runtime.yml": "---\nrequires_ansible: '>=2.15.0'\n"}.items():
                vfs.write(f"{d}/{rel}", c, owner=sess.username, make_parents=True)
            return f"- Collection {pos[0]} was created successfully"
        raise Fail(f"ERROR! (simulador) acción no soportada: collection {action}", 1)
    # roles
    rbase = proj.path(o["p"]) if o["p"] else proj.roles_paths()[0]
    if action == "init":
        if not pos:
            raise Fail("ERROR! - you must specify a user/role name or a roles file", 1)
        name = pos[0]
        d = proj.path(f"{o['init-path']}/{name}") if o["init-path"] else proj.path(name)
        if vfs.exists(d) and not o["force"]:
            raise Fail(f"ERROR! - the directory {d} already exists. You can use --force to re-initialize this directory,\nhowever it will reset any main.yml files that may have\nbeen modified there already.", 1)
        rn = posixpath.basename(d)
        files = {"README.md": f"Role Name\n=========\n\n{rn}\n", "defaults/main.yml": f"---\n# defaults file for {rn}\n", "handlers/main.yml": f"---\n# handlers file for {rn}\n",
                 "meta/main.yml": f"galaxy_info:\n  author: {sess.username}\n  description: your role description\n  license: MIT\n  min_ansible_version: 2.1\n  galaxy_tags: []\ndependencies: []\n",
                 "tasks/main.yml": f"---\n# tasks file for {rn}\n", "tests/inventory": "localhost\n", "tests/test.yml": f"---\n- hosts: localhost\n  remote_user: root\n  roles:\n    - {rn}\n",
                 "vars/main.yml": f"---\n# vars file for {rn}\n", "templates/.gitkeep": "", "files/.gitkeep": ""}
        for rel, c in files.items():
            vfs.write(f"{d}/{rel}", c, owner=sess.username, make_parents=True)
        return f"- Role {rn} was created successfully"
    if action == "install":
        reqs = list(pos)
        if o["r"]:
            rp = proj.path(o["r"])
            data = load_yaml(vfs.read(rp), rp) or []
            if isinstance(data, dict):
                data = data.get("roles") or []
            reqs += [r if isinstance(r, str) else (r.get("src") or r.get("name")) for r in data]
        out = ["Starting galaxy role install process"]
        for r in reqs:
            if r not in ROLE_VERSIONS:
                raise Fail(f"[WARNING]: - {r} was NOT installed successfully: - sorry, {r} was not found on https://galaxy.ansible.com/api/.\nERROR! - you can use --ignore-errors to skip failed roles and finish processing the list.", 1)
            v = ROLE_VERSIONS[r]
            d = f"{rbase}/{r}"
            if vfs.isdir(d) and not o["force"]:
                out.append(f"- {r} ({v}) is already installed, skipping.")
                continue
            out += [f"- downloading role '{r.split('.')[1]}', owned by {r.split('.')[0]}", f"- downloading role from https://github.com/{r.split('.')[0]}/ansible-role-{r.split('.')[1]}/archive/{v}.tar.gz",
                    f"- extracting {r} to {d}", f"- {r} ({v}) was installed successfully"]
            vfs.write(f"{d}/tasks/main.yml", f"---\n- name: {r} (rol de Galaxy simulado)\n  ansible.builtin.debug:\n    msg: \"{r} {v}\"\n", owner=sess.username, make_parents=True)
            vfs.write(f"{d}/meta/.galaxy_install_info", f"install_date: '{now_iso()}'\nversion: {v}\n", owner=sess.username, make_parents=True)
        return join(out)
    if action == "list":
        out = []
        for p in proj.roles_paths():
            if vfs.isdir(p):
                out.append(f"# {p}")
                for n in sorted(vfs.listdir(p)):
                    if vfs.isdir(f"{p}/{n}"):
                        info = f"{p}/{n}/meta/.galaxy_install_info"
                        ver = re.search(r"version: (\S+)", vfs.read(info)).group(1) if vfs.isfile(info) else "(unknown version)"
                        out.append(f"- {n}, {ver}")
        return join(out)
    raise Fail(f"ERROR! (simulador) acción no soportada: role {action}", 1)


# =========================================================================================== ansible-vault
@command("ansible-vault", help="Cifra/descifra ficheros y cadenas (encrypt, decrypt, view, encrypt_string, rekey)", area=A,
         usage="ansible-vault view inventories/lab/group_vars/db/vault.yml --vault-password-file ~/.vault_pass.txt")
def ansible_vault(sess, args, stdin):
    proj = _proj(sess)
    if not args or args[0] in ("-h", "--help"):
        return "usage: ansible-vault [-h] [--version] [-v] {create,decrypt,edit,view,encrypt,encrypt_string,rekey} ..."
    action, rest = args[0], args[1:]
    pos, o, _ = parse_flags(rest, values={"vault-password-file": ["--vault-password-file", "--vault-pass-file"], "vault-id": ["--vault-id"], "name": ["-n", "--name"],
                                          "output": ["--output"], "new-vault-password-file": ["--new-vault-password-file"], "encrypt-vault-id": ["--encrypt-vault-id"], "stdin-name": ["--stdin-name"]},
                            bools={"ask-vault-pass": ["--ask-vault-pass", "-J", "--ask-vault-password"], "p": ["-p", "--prompt"]}, cmd="ansible-vault")
    vfs = proj.vfs

    def get_pw(new=False):
        pw = _vault_password(sess, proj, o)
        if pw:
            return pw
        if not sess.interactive:
            raise Fail("ERROR! A vault password is required to use Ansible's Vault (modo no interactivo: usa --vault-password-file)", 1)
        if new:
            p1 = sess.read_secret("New Vault password: ")
            p2 = sess.read_secret("Confirm New Vault password: ")
            if p1 != p2:
                raise Fail("ERROR! Passwords do not match", 1)
            return p1
        return sess.read_secret("Vault password: ")
    if action == "encrypt_string":
        pw = get_pw(True)
        val = pos[0] if pos else (stdin or "").rstrip("\n")
        if not val:
            raise Fail("ERROR! The plaintext provided from the prompt was empty, not encrypting", 1)
        enc = vault_encrypt(val, pw)
        name = o["stdin-name"] or o["name"] or "secret"
        return f"{name}: !vault |\n" + "\n".join("          " + l_ for l_ in enc.strip().split("\n")) + "\nEncryption successful"
    if not pos:
        raise Fail(f"ERROR! ansible-vault {action} requires at least one filename argument (or - for stdin)", 1)
    out = []
    for f in pos:
        p = proj.path(f)
        if action != "create" and not vfs.isfile(p):
            raise Fail(f"ERROR! input is not vault encrypted data. {f} is not a vault encrypted file for {f}" if False else f"ERROR! The vault file {p} does not exist (o la ruta es incorrecta)", 1)
        if action == "encrypt":
            text = vfs.read(p)
            if is_vault(text):
                raise Fail(f"ERROR! input is already encrypted", 1)
            pw = get_pw(True)
            vfs.write(o["output"] and proj.path(o["output"]) or p, vault_encrypt(text, pw), owner=sess.username, mode="600")
            out.append("Encryption successful")
        elif action in ("decrypt", "view", "edit"):
            text = vfs.read(p)
            if not is_vault(text):
                raise Fail(f"ERROR! input is not vault encrypted data. {f} is not a vault encrypted file for {f}", 1)
            pw = get_pw()
            plain = vault_decrypt(text, pw, p)
            if action == "view":
                out.append(plain.rstrip("\n"))
            elif action == "decrypt":
                if o["output"] == "-":
                    out.append(plain.rstrip("\n"))
                else:
                    vfs.write(o["output"] and proj.path(o["output"]) or p, plain, owner=sess.username)
                    out.append("Decryption successful")
            else:
                out.append(f"(simulador) 'edit' no abre un editor: descifra con 'ansible-vault decrypt', edita y vuelve a cifrar con 'ansible-vault encrypt'.\n--- contenido actual ---\n{plain}")
        elif action == "rekey":
            text = vfs.read(p)
            pw = get_pw()
            plain = vault_decrypt(text, pw, p)
            if o["new-vault-password-file"]:
                np = vfs.read(proj.path(o["new-vault-password-file"])).strip()
            elif sess.interactive:
                np = sess.read_secret("New Vault password: ")
            else:
                raise Fail("ERROR! --new-vault-password-file es obligatorio en modo no interactivo", 1)
            vfs.write(p, vault_encrypt(plain, np), owner=sess.username, mode="600")
            out.append("Rekey successful")
        elif action == "create":
            if vfs.exists(p):
                raise Fail(f"ERROR! {p} exists, please use 'edit' instead", 1)
            pw = get_pw(True)
            vfs.write(p, vault_encrypt(stdin or "---\n", pw), owner=sess.username, mode="600", make_parents=True)
            out.append(f"(simulador) creado {f} cifrado con el contenido recibido por stdin")
        else:
            raise Fail(f"ERROR! (simulador) acción no soportada: {action}", 1)
    return join(out)


# =========================================================================================== ansible-lint
def _lint_tasks(tasks, path, text, findings, handler=False):
    lines = text.split("\n")

    def line_of(t):
        n = t.get("name")
        if n:
            for i, l_ in enumerate(lines, 1):
                if re.match(rf"^\s*-\s*name:\s*['\"]?{re.escape(str(n))}", l_):
                    return i
        return 1
    for t in tasks or []:
        if not isinstance(t, dict):
            continue
        for k in ("block", "rescue", "always"):
            if k in t:
                _lint_tasks(t[k], path, text, findings, handler)
        if "block" in t:
            continue
        mod = Runner.module_of(t)
        ln = line_of(t)
        label = f"Task/Handler: {t.get('name', mod)}"
        if not t.get("name"):
            findings.append(("name[missing]", "All tasks should be named.", path, ln, label, "idiom"))
        elif str(t["name"])[:1].islower():
            findings.append(("name[casing]", "All names should start with an uppercase letter.", path, ln, label, "idiom"))
        if mod and "." not in mod and mod in BUILTIN:
            findings.append(("fqcn[action-core]", f"Use FQCN for builtin module actions ({mod}).", path, ln, label, "formatting"))
        elif mod and "." not in mod:
            findings.append(("fqcn[action]", f"Use FQCN for module actions, such `{COLLECTION_MODULES.get(mod, 'ansible.builtin')}.{mod}`.", path, ln, label, "formatting"))
        short = (mod or "").split(".")[-1]
        a = t.get(mod) if isinstance(t.get(mod), dict) else {}
        if short in ("command", "shell") and "changed_when" not in t and not (a.get("creates") or a.get("removes") or (t.get("args") or {}).get("creates")):
            findings.append(("no-changed-when", "Commands should not change things if nothing needs doing.", path, ln, label, "command-shell idempotency"))
        if short == "shell" and isinstance(t.get(mod), str) and "|" in t[mod] and "pipefail" not in t[mod]:
            findings.append(("risky-shell-pipe", "Shells that use pipes should set the pipefail option.", path, ln, label, "command-shell"))
        if short in ("copy", "template", "file") and "mode" not in a and a.get("state") not in ("absent", "link"):
            findings.append(("risky-file-permissions", "File permissions unset or incorrect.", path, ln, label, "unpredictability"))
        if short in ("package", "dnf", "yum", "apt") and a.get("state") == "latest" and not a.get("update_only"):
            findings.append(("package-latest", "Package installs should not use latest.", path, ln, label, "idempotency"))
        for k, v in t.items():
            if isinstance(v, str) and re.search(r"\{\{[^ ]|[^ ]\}\}", v):
                findings.append(("jinja[spacing]", "Jinja2 spacing could be improved: " + v[:40], path, ln, label, "formatting"))
                break
    for i, l_ in enumerate(lines, 1):
        if re.search(r":\s+(yes|no|True|False)\s*$", l_):
            findings.append(("yaml[truthy]", f"Truthy value should be one of [false, true]", path, i, "", "formatting yaml"))
        if len(l_) > 160:
            findings.append(("yaml[line-length]", f"Line too long ({len(l_)} > 160 characters)", path, i, "", "formatting yaml"))
        if l_.rstrip() != l_:
            findings.append(("yaml[trailing-spaces]", "Trailing spaces", path, i, "", "formatting yaml"))


@command("ansible-lint", help="Analiza playbooks y roles (fqcn, no-changed-when, risky-file-permissions, yaml...)", area=A,
         usage="cd ~/repos/ansible-ops && ansible-lint | ansible-lint playbooks/hardening.yml")
def ansible_lint(sess, args, stdin):
    proj = _proj(sess)
    pos, o, _ = parse_flags(args, values={"p": ["--profile"], "f": ["-f", "--format"], "x": ["-x", "--skip-list"], "w": ["-w", "--warn-list"], "c": ["-c", "--config-file"]},
                            bools={"q": ["-q"], "fix": ["--fix", "--write"], "version": ["--version"], "L": ["-L", "--list-rules"], "offline": ["--offline"]}, cmd="ansible-lint")
    if o["version"]:
        return f"ansible-lint 24.6.1 using ansible-core:{ANSIBLE_VERSION} ansible-compat:24.6.1 ruamel-yaml:0.18.6 ruamel-yaml-clib:0.2.8"
    if o["L"]:
        return join(["fqcn[action-core]", "fqcn[action]", "name[missing]", "name[casing]", "no-changed-when", "risky-file-permissions", "risky-shell-pipe",
                     "package-latest", "jinja[spacing]", "yaml[truthy]", "yaml[line-length]", "yaml[trailing-spaces]", "syntax-check"])
    vfs = proj.vfs
    targets = [proj.path(p) for p in pos] or [sess.cwd]
    skip = set((o["x"] or "").split(",")) - {""}
    cfg_p = proj.path(o["c"]) if o["c"] else f"{sess.cwd}/.ansible-lint"
    warn = set((o["w"] or "").split(",")) - {""}
    if vfs.isfile(cfg_p):
        cfg = yaml.safe_load(vfs.read(cfg_p)) or {}
        skip |= set(cfg.get("skip_list") or [])
        warn |= set(cfg.get("warn_list") or [])
    files = []
    for t in targets:
        if vfs.isfile(t):
            files.append(t)
        elif vfs.isdir(t):
            files += [p for p in vfs.walk(t) if vfs.isfile(p) and p.endswith((".yml", ".yaml")) and "/.git/" not in p and "/collections/" not in p and "/.github/" not in p]
        else:
            raise Fail(f"WARNING  Unable to find {t}", 2)
    findings = []
    for p in files:
        text = vfs.read(p)
        rel = posixpath.relpath(p, sess.cwd) if p.startswith(sess.cwd) else p
        if is_vault(text):
            continue
        try:
            data = yaml.load(text, Loader=Loader)
        except yaml.YAMLError as e:
            findings.append(("load-failure", f"Failed to load YAML file: {e}", rel, 1, "", "core"))
            continue
        if "/tasks/" in p or "/handlers/" in p:
            _lint_tasks(data if isinstance(data, list) else [], rel, text, findings)
        elif isinstance(data, list) and data and isinstance(data[0], dict) and ("hosts" in data[0] or "import_playbook" in data[0]):
            for play in data:
                for sec in ("tasks", "pre_tasks", "post_tasks", "handlers"):
                    _lint_tasks(play.get(sec), rel, text, findings)
                if "hosts" in play and not play.get("name"):
                    findings.append(("name[play]", "All plays should be named.", rel, 1, "", "idiom"))
        else:
            for i, l_ in enumerate(text.split("\n"), 1):
                if re.search(r":\s+(yes|no|True|False)\s*$", l_):
                    findings.append(("yaml[truthy]", "Truthy value should be one of [false, true]", rel, i, "", "formatting yaml"))
    findings = [f for f in findings if f[0] not in skip and f[0].split("[")[0] not in skip]
    fatal = [f for f in findings if f[0] not in warn and f[0].split("[")[0] not in warn]
    if o["f"] in ("pep8", "parseable"):
        return Result(join(f"{f[2]}:{f[3]}: {f[0]}: {f[1]}" for f in findings) + "\n", "", 2 if fatal else 0)
    if not findings:
        return Result("", f"\nPassed: 0 failure(s), 0 warning(s) on {len(files)} files. Last profile that met the validation criteria was 'production'.\n", 0)
    out = []
    for rule, msg, path, ln, label, tags in findings:
        out += [f"\033[31m{rule}\033[0m: {msg}", f"{path}:{ln}" + (f" {label}" if label else ""), ""]
    out += ["Read documentation for instructions on how to ignore specific rule violations.", "", "                  Rule Violation Summary"]
    counts = {}
    for f in findings:
        counts[(f[0], f[5])] = counts.get((f[0], f[5]), 0) + 1
    rows = [[c, r, "min" if r.startswith(("syntax", "load")) else ("basic" if r.startswith(("name", "yaml", "jinja", "risky-shell")) else ("shared" if r.startswith(("no-changed", "package")) else "production")), t]
            for (r, t), c in sorted(counts.items(), key=lambda x: -x[1])]
    out.append(table(["count", "tag", "profile", "rule associated tags"], rows))
    msg = f"Failed: {len(fatal)} failure(s), {len(findings) - len(fatal)} warning(s) on {len(files)} files. Last profile that met the validation criteria was '{'min' if fatal else 'production'}'."
    return Result(join(out) + "\n", msg + "\n", 2 if fatal else 0)


# =========================================================================================== AWX / AAP
def _awx_seed(store, username):
    if store.get("awx.meta", "seed"):
        return
    repo = None
    for r in store.list("git.repo"):
        if r.get("remote") == "git@github.com:tienda/ansible-ops.git":
            repo = r
    rev = repo["remote_refs"].get("main") if repo else None
    vpass = (store.get("ansible.meta", "vault") or {}).get("password", "")
    objs = {
        "organizations": [{"id": 1, "name": "Default", "description": ""}, {"id": 2, "name": "Tienda", "description": "Equipo Plataforma"}],
        "projects": [{"id": 7, "name": "ansible-ops", "scm_type": "git", "scm_url": "git@github.com:tienda/ansible-ops.git", "scm_branch": "main", "scm_revision": rev,
                      "status": "successful", "organization": 2, "credential": 5, "last_updated": ago_iso(86400 * 2)}],
        "inventories": [{"id": 2, "name": "Laboratorio Linux", "organization": 2, "kind": "", "source_project": 7, "source_path": "inventories/lab/hosts.ini", "total_hosts": 6}],
        "credentials": [{"id": 3, "name": "lab-ssh", "credential_type": "Machine", "kind": "ssh", "inputs": {"username": "cloud-user", "ssh_key_data": "$encrypted$", "become_method": "sudo"}},
                        {"id": 4, "name": "vault-ansible", "credential_type": "Vault", "kind": "vault", "inputs": {"vault_password": "$encrypted$", "vault_id": ""}, "_secret": vpass},
                        {"id": 5, "name": "github-deploy", "credential_type": "Source Control", "kind": "scm", "inputs": {"ssh_key_data": "$encrypted$"}}],
        "execution_environments": [{"id": 1, "name": "AWX EE (latest)", "image": "quay.io/ansible/awx-ee:24.6.1", "pull": "missing"},
                                   {"id": 2, "name": "Control Plane Execution Environment", "image": "quay.io/ansible/awx-ee:24.6.1", "pull": ""},
                                   {"id": 3, "name": "ee-tienda", "image": "registry.tienda.io/ee-tienda:1.2", "pull": "always"}],
        "job_templates": [{"id": 10, "name": "Baseline común", "playbook": "playbooks/common.yml", "project": 7, "inventory": 2, "credentials": [3, 4], "execution_environment": 3, "limit": "", "job_type": "run"},
                          {"id": 11, "name": "Frontales web", "playbook": "playbooks/web.yml", "project": 7, "inventory": 2, "credentials": [3], "execution_environment": 3, "limit": "", "job_type": "run"},
                          {"id": 12, "name": "Base de datos", "playbook": "playbooks/db.yml", "project": 7, "inventory": 2, "credentials": [3], "execution_environment": 3, "limit": "", "job_type": "run"},
                          {"id": 13, "name": "Hardening RHEL", "playbook": "playbooks/hardening.yml", "project": 7, "inventory": 2, "credentials": [3, 4], "execution_environment": 3,
                           "limit": "rhel9-app01", "job_type": "check"}],
        "workflow_job_templates": [{"id": 20, "name": "Despliegue completo", "organization": 2,
                                    "nodes": [{"id": 1, "jt": 10, "success": [2, 3]}, {"id": 2, "jt": 11, "success": []}, {"id": 3, "jt": 12, "success": []}]}],
    }
    for k, v in objs.items():
        store.put("awx.obj", k, {"items": v})
    store.put("awx.meta", "seed", {"next_job": 101})


def _awx_get(store, kind):
    return (store.get("awx.obj", kind) or {"items": []})["items"]


def _awx_put(store, kind, items):
    store.put("awx.obj", kind, {"items": items})


def _awx_find(store, kind, ref):
    for o in _awx_get(store, kind):
        if str(o["id"]) == str(ref) or o["name"] == ref:
            return o
    raise Fail(json.dumps({"detail": "Not found."}) if False else f"Error: Not Found\n{kind[:-1]} {ref!r} no existe (usa 'awx {kind} list -f human')", 1)


def _awx_run_job(sess, jt, limit=None, extra=None, job_type=None, wf=None):
    store = sess.store
    meta = store.get("awx.meta", "seed")
    jid = meta["next_job"]
    meta["next_job"] = jid + 1
    store.put("awx.meta", "seed", meta)
    proj = _awx_find(store, "projects", jt["project"])
    repo = next((r for r in store.list("git.repo") if r.get("remote") == proj["scm_url"]), None)
    rev = proj["scm_revision"]
    lines = [f"Identity added: /runner/artifacts/{jid}/ssh_key_data (cloud-user@lab)", ""]
    status = "successful"
    rc = 0
    if not repo or not rev:
        status, lines = "failed", lines + ["ERROR! el proyecto no tiene revisión sincronizada (awx projects update)"]
    else:
        tree = gitsim.commit_tree(repo, rev)
        vfs = VFS(sess.conn, sess.uid, "awx-ee")
        base = f"/runner/project-{rev[:12]}"
        if not vfs.exists(f"{base}/.synced"):
            for rel, content in tree.items():
                vfs.write(f"{base}/{rel}", content, make_parents=True)
            req = f"{base}/collections/requirements.yml"
            if vfs.isfile(req):
                for c in (load_yaml(vfs.read(req), req) or {}).get("collections") or []:
                    n = c if isinstance(c, str) else c["name"]
                    if n in COLLECTION_VERSIONS:
                        vfs.write(f"/runner/requirements_collections/ansible_collections/{n.replace('.', '/')}/MANIFEST.json",
                                  json.dumps({"collection_info": {"version": COLLECTION_VERSIONS[n]}}), make_parents=True)
            vfs.write(f"{base}/.synced", rev, make_parents=True)
        env = {"ANSIBLE_COLLECTIONS_PATH": "/runner/requirements_collections"}
        prj = Project(vfs, base, env, "/runner")
        prj.base = base
        creds = [_awx_find(store, "credentials", c) for c in jt.get("credentials", [])]
        vault = next((c.get("_secret") for c in creds if c["kind"] == "vault"), None)
        jtype = job_type or jt.get("job_type", "run")
        opts = {"check": jtype == "check", "diff": False, "limit": limit or jt.get("limit") or None, "extra_vars": extra or {}, "become": False}
        if not any(c["kind"] == "ssh" for c in creds):
            status = "failed"
            lines.append("ERROR! no Machine credential: los hosts serían inalcanzables (asocia la credencial lab-ssh)")
        else:
            run = Runner(sess, prj, [f"{base}/inventories/lab/hosts.ini"], opts, machine_cred=True, vault=vault, out=lines)
            try:
                rc = run.run_playbook(f"{base}/{jt['playbook']}")
            except Fail as e:
                lines.append(e.msg)
                rc = e.rc or 1
            status = "successful" if rc == 0 else "failed"
    job = {"id": jid, "name": jt["name"], "type": "job", "job_template": jt["id"], "status": status, "failed": status != "successful", "started": now_iso(),
           "finished": now_iso(), "elapsed": round(3 + len(lines) * 0.2, 2), "launch_type": "workflow" if wf else "manual", "job_type": job_type or jt.get("job_type", "run"),
           "limit": limit or jt.get("limit") or "", "scm_revision": rev, "playbook": jt["playbook"], "stdout": join(lines)}
    store.put("awx.job", str(jid), job)
    return job


def _awx_out(o, data, human_cols=None):
    fmt = o.get("f") or "json"
    if fmt == "human" and human_cols:
        items = data.get("results", [data]) if isinstance(data, dict) else data
        return table([c.upper() if c != "id" else "id" for c in human_cols], [[str(i.get(c, "")) for c in human_cols] for i in items])
    if fmt == "yaml":
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    return json.dumps(data, indent=4, ensure_ascii=False, default=str)


@command("awx", help="CLI de AWX / Ansible Automation Platform (job_templates list/launch --monitor, jobs, projects update, workflows, inventory, credentials, execution_environments)",
         area=A, usage="export CONTROLLER_HOST=https://aap.tienda.example.com CONTROLLER_USERNAME=... CONTROLLER_PASSWORD=... ; awx job_templates list -f human")
def awx(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"host": ["--conf.host"], "username": ["--conf.username"], "password": ["--conf.password"], "token": ["--conf.token"],
                                          "f": ["-f", "--conf.format"], "limit": ["--limit"], "extra_vars": ["--extra_vars"], "job_type": ["--job_type"],
                                          "credential": ["--credential"], "name": ["--name"], "filter": ["--filter"], "inventory": ["--inventory"]},
                            bools={"monitor": ["--monitor"], "wait": ["--wait"], "insecure": ["-k", "--conf.insecure"], "all": ["--all"], "version": ["--version"]}, cmd="awx")
    if o["version"]:
        return "24.6.1"
    if not pos or pos[0] in ("-h", "--help"):
        return "usage: awx [--conf.host https://example.awx.org] [--conf.token TEXT] [--conf.username TEXT] [--conf.password TEXT] [-f {json,yaml,jq,human}] resource action ...\n\nresources: login, me, ping, job_templates, workflow_job_templates, jobs, projects, inventory, hosts, credentials, execution_environments, organizations"
    host = o["host"] or sess.env.get("CONTROLLER_HOST") or sess.env.get("TOWER_HOST")
    user = o["username"] or sess.env.get("CONTROLLER_USERNAME") or sess.env.get("TOWER_USERNAME")
    pw = o["password"] or sess.env.get("CONTROLLER_PASSWORD") or sess.env.get("TOWER_PASSWORD")
    token = o["token"] or sess.env.get("CONTROLLER_OAUTH_TOKEN") or sess.env.get("TOWER_OAUTH_TOKEN")
    if not host:
        raise Fail("There was a network error of some kind trying to connect to Tower.\n\nThe most common  reason for this is a settings issue; is your \"host\" value in `tower-cli config` correct?\nRight now it is: \"https://127.0.0.1\".\n(export CONTROLLER_HOST=" + AAP_HOST + ")", 1)
    if host.rstrip("/").replace("http://", "https://") != AAP_HOST:
        raise Fail(f"Error: HTTPSConnectionPool(host='{host.split('//')[-1].split('/')[0]}', port=443): Max retries exceeded (Caused by NameResolutionError)", 1)
    store = sess.store
    if not store.get("platform.extras", "iac"):
        from . import _platform as P
        P.run_world_extras(sess.conn, sess.uid, sess.username)
    _awx_seed(store, sess.username)
    accounts = {u["_name"]: u for u in store.list("awx.user")}
    tok_ok = token and token == (store.get("awx.meta", "token") or {}).get("token")
    if not tok_ok:
        if not user or not pw:
            raise Fail(json.dumps({"detail": "Authentication credentials were not provided. To establish a login session, visit /api/login/."}), 1)
        if user not in accounts or accounts[user]["password"] != pw:
            raise Fail(json.dumps({"detail": "Invalid username/password."}), 1)
    res = pos[0]
    act = pos[1] if len(pos) > 1 else "list"
    ref = pos[2] if len(pos) > 2 else None
    if res == "login":
        t = sha(f"{user}{now_iso()}", 30)
        store.put("awx.meta", "token", {"token": t})
        return json.dumps({"token": t}, indent=4)
    if res == "me":
        return _awx_out(o, {"count": 1, "results": [{"id": 1, "username": user or "token-user", "is_superuser": True}]}, ["id", "username", "is_superuser"])
    if res == "ping":
        return json.dumps({"ha": False, "version": "24.6.1", "active_node": "awx-task-7c9d8b6f4-x2kqz", "instances": [{"node": "awx-task-7c9d8b6f4-x2kqz", "capacity": 59, "version": "24.6.1"}]}, indent=4)
    kinds = {"job_templates": ["id", "name", "playbook", "job_type", "limit"], "workflow_job_templates": ["id", "name"], "projects": ["id", "name", "scm_branch", "status", "scm_revision"],
             "inventory": ["id", "name", "total_hosts"], "inventories": ["id", "name", "total_hosts"], "credentials": ["id", "name", "credential_type"],
             "execution_environments": ["id", "name", "image"], "organizations": ["id", "name"], "hosts": ["id", "name", "inventory"], "jobs": ["id", "name", "status", "started", "finished"]}
    if res not in kinds:
        raise Fail(f"awx: error: argument resource: invalid choice: '{res}'", 2)
    if res == "jobs":
        jobs = sorted((j for j in store.list("awx.job")), key=lambda j: j["id"], reverse=True)
        if act == "list":
            return _awx_out(o, {"count": len(jobs), "results": [{k: v for k, v in j.items() if k not in ("stdout", "_name", "_ns")} for j in jobs]}, kinds["jobs"])
        j = store.get("awx.job", str(ref))
        if not j:
            raise Fail(json.dumps({"detail": "Not found."}), 1)
        if act == "stdout":
            return j["stdout"]
        if act == "get":
            return _awx_out(o, {k: v for k, v in j.items() if k not in ("stdout", "_name", "_ns")}, kinds["jobs"])
        if act == "relaunch":
            jt = _awx_find(store, "job_templates", j["job_template"])
            nj = _awx_run_job(sess, jt, j["limit"] or None)
            return _awx_out(o, {k: v for k, v in nj.items() if k != "stdout"}, kinds["jobs"])
        raise Fail(f"awx: error: invalid choice: '{act}'", 2)
    if res == "hosts":
        from . import rhel
        inv_hosts = [{"id": 30 + i, "name": n, "inventory": 2, "variables": json.dumps({"ansible_host": h["ip"]})} for i, (n, h) in enumerate(rhel.LAB.items())]
        inv_hosts.append({"id": 39, "name": "rhel9-app02", "inventory": 2, "variables": json.dumps({"ansible_host": "10.20.0.31"})})
        return _awx_out(o, {"count": len(inv_hosts), "results": inv_hosts}, kinds["hosts"])
    kind = "inventories" if res in ("inventory", "inventories") else res
    items = _awx_get(store, kind)
    if act == "list":
        shown = [{k: v for k, v in i.items() if not k.startswith("_")} for i in items]
        return _awx_out(o, {"count": len(shown), "next": None, "previous": None, "results": shown}, kinds[res])
    if not ref:
        raise Fail(f"awx: error: the following arguments are required: id", 2)
    obj = _awx_find(store, kind, ref)
    if act == "get":
        return _awx_out(o, {k: v for k, v in obj.items() if not k.startswith("_")}, kinds[res])
    if kind == "projects" and act == "update":
        repo = next((r for r in store.list("git.repo") if r.get("remote") == obj["scm_url"]), None)
        obj["scm_revision"] = repo["remote_refs"].get(obj["scm_branch"]) if repo else obj["scm_revision"]
        obj["last_updated"] = now_iso()
        _awx_put(store, kind, [obj if i["id"] == obj["id"] else i for i in items])
        txt = {"id": 200 + len(store.list("awx.job")), "name": obj["name"], "status": "successful", "scm_revision": obj["scm_revision"]}
        if o["monitor"]:
            return join([f"PLAY [Update source tree if necessary] *****************************************", "", "TASK [update project using git] ************************************************",
                         "ok: [localhost]", "", "TASK [Install content with ansible-galaxy command if necessary] ****************", "changed: [localhost]", "",
                         "PLAY RECAP *********************************************************************", "localhost                  : ok=3    changed=1    unreachable=0    failed=0",
                         "", f"(revisión sincronizada: {obj['scm_revision'][:12] if obj['scm_revision'] else '-'}; recuerda que AAP usa el REMOTO: haz git push)"])
        return _awx_out(o, txt, ["id", "name", "status", "scm_revision"])
    if kind == "job_templates" and act in ("associate", "disassociate"):
        if not o["credential"]:
            raise Fail("awx: error: --credential es obligatorio", 2)
        cred = _awx_find(store, "credentials", o["credential"])
        cs = obj.setdefault("credentials", [])
        if act == "associate":
            if any(_awx_find(store, "credentials", c)["kind"] == cred["kind"] and cred["kind"] != "vault" for c in cs):
                raise Fail(json.dumps({"error": f"Cannot assign multiple {cred['credential_type']} credentials."}), 1)
            if cred["id"] not in cs:
                cs.append(cred["id"])
        elif cred["id"] in cs:
            cs.remove(cred["id"])
        _awx_put(store, kind, [obj if i["id"] == obj["id"] else i for i in items])
        return _awx_out(o, {"id": obj["id"], "credentials": cs}, ["id", "credentials"])
    if kind == "job_templates" and act == "launch":
        extra = {}
        if o["extra_vars"]:
            try:
                extra = json.loads(o["extra_vars"])
            except ValueError:
                extra = yaml.safe_load(o["extra_vars"]) or {}
        job = _awx_run_job(sess, obj, o["limit"], extra, o["job_type"])
        if o["monitor"]:
            text = f"------Starting Standard Out Stream------\n{job['stdout']}\n------End of Standard Out Stream------\n"
            return Result(text, "" if job["status"] == "successful" else f"Error: job {job['id']} failed\n", 0 if job["status"] == "successful" else 1)
        if o["wait"]:
            return Result(_awx_out(o, {k: v for k, v in job.items() if k != "stdout"}, kinds["jobs"]) + "\n", "", 0 if job["status"] == "successful" else 1)
        return _awx_out(o, {"job": job["id"], "id": job["id"], "status": "pending", "url": f"/api/v2/jobs/{job['id']}/"}, ["id", "status"])
    if kind == "workflow_job_templates" and act == "launch":
        nodes = {n["id"]: n for n in obj["nodes"]}
        child = {c for n in obj["nodes"] for c in n["success"]}
        queue = [n for n in nodes if n not in child]
        out, ok = [], True
        while queue:
            nid = queue.pop(0)
            jt = _awx_find(store, "job_templates", nodes[nid]["jt"])
            job = _awx_run_job(sess, jt, wf=obj["id"])
            out.append(f"  nodo {nid}: {jt['name']} -> job {job['id']} {job['status']}")
            if job["status"] == "successful":
                queue += nodes[nid]["success"]
            else:
                ok = False
        text = join([f"Workflow «{obj['name']}» ({'successful' if ok else 'failed'})"] + out + ["(awx jobs stdout <id> para ver la salida de cada job)"])
        return Result(text + "\n", "", 0 if ok else 1)
    raise Fail(f"awx: error: argument action: invalid choice: '{act}'", 2)
