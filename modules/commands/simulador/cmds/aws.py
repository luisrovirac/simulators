"""AWS CLI (aws) y eksctl sobre la cuenta simulada de Tienda.

Cuentas: 111122223333 (tienda-nonprod: eks-dev, eks-pre) y 444455556666 (tienda-prod: eks-prod en eu-west-1 y el
runtime de Apigee Hybrid en otras 7 regiones: eks-prod-<región>). Los clústeres EKS viven en cloud.eks (como
cloud.aks / cloud.gke) y tienen objetos de Kubernetes reales; el resto de servicios (VPC, IAM, Route 53, ACM, RDS, S3,
CloudWatch, Step Functions...) están en el documento aws.world del usuario (seed.aws_world).

Credenciales como en la vida real: ~/.aws/config (perfiles default y prod con IAM Identity Center/SSO; requieren
'aws sso login'), ~/.aws/credentials ('aws configure') o variables AWS_PROFILE / AWS_REGION / AWS_ACCESS_KEY_ID.
Los permisos dependen del rol del usuario del simulador (sre: PlatformEngineer; developer: escritura sólo en nonprod;
viewer: ReadOnly). Salida --output json|table|text|yaml y --query (JMESPath).
"""
import base64
import fnmatch
import json
import re

from . import command
from .. import k8s
from ..seed import (AWS_ACCOUNTS, AWS_NONPROD, AWS_PROD, EKS_ADDONS, EKS_CLUSTERS, EKS_KUBELET, det_uuid, eks_cluster_record,
                    eks_node_name, eks_nodegroup, node_obj, seed_eks_kube, short_region, write_kubeconfig)
from ..util import Fail, Result, ago_iso, now, now_iso, parse_ts, sha, table
from .linux import join

A = "Cloud (AWS)"
CLI_VERSION = "aws-cli/2.17.20 Python/3.11.9 Linux/5.15.0-1061 exe/x86_64.ubuntu.22"
REGIONS = ["us-east-1", "us-east-2", "us-west-1", "us-west-2", "eu-west-1", "eu-west-2", "eu-west-3", "eu-central-1", "eu-central-2",
           "eu-north-1", "eu-south-1", "eu-south-2", "ap-southeast-1", "ap-southeast-2", "ap-northeast-1", "ap-northeast-2", "ap-south-1",
           "sa-east-1", "ca-central-1", "me-south-1", "af-south-1"]
EKS_VERSIONS = ["1.27", "1.28", "1.29", "1.30", "1.31"]
ROLE_BY_SIM = {"sre": "PlatformEngineer", "developer": "Developer", "viewer": "ReadOnly"}
OP_NAMES = {"describe-db-instances": "DescribeDBInstances", "describe-db-snapshots": "DescribeDBSnapshots", "create-db-snapshot": "CreateDBSnapshot",
            "delete-db-snapshot": "DeleteDBSnapshot", "modify-db-instance": "ModifyDBInstance", "reboot-db-instance": "RebootDBInstance",
            "delete-db-instance": "DeleteDBInstance", "restore-db-instance-from-db-snapshot": "RestoreDBInstanceFromDBSnapshot",
            "list-objects-v2": "ListObjectsV2", "get-caller-identity": "GetCallerIdentity", "list-open-id-connect-providers": "ListOpenIDConnectProviders",
            "get-open-id-connect-provider": "GetOpenIDConnectProvider", "create-open-id-connect-provider": "CreateOpenIDConnectProvider"}


def op_name(sub):
    return OP_NAMES.get(sub) or "".join(p.capitalize() for p in sub.split("-"))


class AwsError(Fail):
    pass


def aerr(code, op, msg, rc=254):
    return AwsError(f"\nAn error occurred ({code}) when calling the {op} operation: {msg}", rc)


def usage_err(msg):
    return AwsError(f"\nusage: aws [options] <command> <subcommand> [<subcommand> ...] [parameters]\nTo see help text, you can run:\n\n"
                    f"  aws help\n  aws <command> help\n  aws <command> <subcommand> help\n\naws: error: {msg}\n", 252)


# ================================================================== argumentos
BOOL_FLAGS = {"no-cli-pager", "no-paginate", "debug", "no-verify-ssl", "no-sign-request", "approve", "dry-run", "dryrun", "no-dry-run", "recursive",
              "force", "follow", "yes", "human-readable", "summarize", "delete", "with-decryption", "apply-immediately", "no-apply-immediately",
              "skip-final-snapshot", "force-delete-without-recovery", "deletion-protection", "no-deletion-protection", "only-attached",
              "override-existing-serviceaccounts", "with-oidc", "without-nodegroup", "all-regions", "wait", "include-deleted", "managed",
              "multi-az", "no-multi-az", "rotate-immediately", "enable-key-rotation", "cli-auto-prompt", "no-cli-auto-prompt", "quiet",
              "role-only", "plan", "include-all", "no-include-email", "insecure-skip-tls-verify", "exact-timestamps", "only-show-errors", "no-progress"}
SHORT = {"-f": "config-file", "-n": "name", "-c": "cluster", "-r": "region", "-o": "output", "-p": "profile", "-N": "nodes"}


def parse_args(args, short=None):
    pos, opts = [], {}
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and len(a) > 2:
            name, eq, val = a[2:].partition("=")
            if eq:
                opts[name] = val
            elif name in BOOL_FLAGS or i + 1 >= len(args) or (args[i + 1].startswith("--") and len(args[i + 1]) > 2):
                opts[name] = True
            else:
                vals = []
                while i + 1 < len(args) and not (args[i + 1].startswith("--") and len(args[i + 1]) > 2) and not (short and args[i + 1] in short):
                    vals.append(args[i + 1])
                    i += 1
                    if name not in LIST_FLAGS:
                        break
                opts[name] = vals[0] if len(vals) == 1 and name not in LIST_FLAGS else vals
        elif short and a in short and i + 1 < len(args):
            opts[short[a]] = args[i + 1]
            i += 1
        else:
            pos.append(a)
        i += 1
    return pos, opts


LIST_FLAGS = {"filters", "action-names", "resource-arns", "instance-ids", "group-ids", "vpc-ids", "subnet-ids", "alarm-names", "names", "client-id-list",
              "thumbprint-list", "subject-alternative-names", "image-ids", "dimensions", "statistics", "alarm-actions", "repository-names",
              "certificate-statuses", "load-balancer-arns", "target-group-arns", "log-stream-names", "secret-id-list", "attach-policy-arn",
              "kubernetes-groups", "instance-types", "subnets", "addon-names", "metrics", "group-by", "region-names", "zone-names", "tags"}


def shorthand(v):
    """Sintaxis abreviada de la AWS CLI (k=v,k2=[a,b],k3={x=y}) o JSON; file:// se resuelve antes."""
    if isinstance(v, list):
        return [shorthand(x) for x in v]
    if not isinstance(v, str):
        return v
    s = v.strip()
    if s[:1] in "{[":
        try:
            return json.loads(s)
        except ValueError:
            pass
    if "=" not in s:
        return s
    out, key, depth, buf = {}, None, 0, ""
    parts = []
    for ch in s:
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    for p in parts:
        if "=" in p and not (p.startswith("[") or p.startswith("{")):
            k, _, val = p.partition("=")
            key = k.strip()
            out[key] = _sh_val(val)
        elif key is not None:
            prev = out[key]
            out[key] = (prev if isinstance(prev, list) else [prev]) + [_sh_val(p)]
    return out


def _sh_val(v):
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1]
        return [_sh_val(x) for x in inner.split(",")] if inner else []
    if v.startswith("{") and v.endswith("}"):
        return shorthand(v[1:-1])
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    return v.strip('"')


# ================================================================== JMESPath (subconjunto amplio)
class JMES:
    BP = {"eof": 0, "id": 0, "qid": 0, "lit": 0, "rbracket": 0, "rparen": 0, "comma": 0, "rbrace": 0, "num": 0, "current": 0, "colon": 0,
          "pipe": 1, "or": 2, "and": 3, "cmp": 5, "flatten": 9, "star": 20, "filter": 21, "dot": 40, "not": 45, "lbrace": 50, "lbracket": 55, "lparen": 60}
    TOK = re.compile(r"\s*(?:(?P<lit>`(?:[^`\\]|\\.)*`)|(?P<raw>'(?:[^'\\]|\\.)*')|(?P<qid>\"(?:[^\"\\]|\\.)*\")|(?P<num>-?\d+)|(?P<id>[A-Za-z_][A-Za-z0-9_]*)"
                     r"|(?P<op>\[\?|\[\]|==|!=|<=|>=|&&|\|\||[\[\]{}().,:|@*<>!]))")
    OPS = {"[?": "filter", "[]": "flatten", "==": "cmp", "!=": "cmp", "<=": "cmp", ">=": "cmp", "<": "cmp", ">": "cmp", "&&": "and", "||": "or",
           "[": "lbracket", "]": "rbracket", "{": "lbrace", "}": "rbrace", "(": "lparen", ")": "rparen", ".": "dot", ",": "comma", ":": "colon",
           "|": "pipe", "@": "current", "*": "star", "!": "not"}

    def __init__(self, src):
        self.src = src
        self.toks = []
        pos, s = 0, src.strip()
        while pos < len(s):
            m = self.TOK.match(s, pos)
            if not m or m.end() == pos:
                raise self.err(f"Unknown token at column {pos}")
            pos = m.end()
            k = m.lastgroup
            v = m.group(k)
            if k == "lit":
                raw = v[1:-1].replace("\\`", "`")
                try:
                    self.toks.append(("lit", json.loads(raw)))
                except ValueError:
                    self.toks.append(("lit", raw))
            elif k == "raw":
                self.toks.append(("lit", v[1:-1].replace("\\'", "'")))
            elif k == "qid":
                self.toks.append(("qid", json.loads(v)))
            elif k == "num":
                self.toks.append(("num", int(v)))
            elif k == "id":
                self.toks.append(("id", v))
            else:
                self.toks.append((self.OPS[v], v))
        self.toks.append(("eof", None))
        self.i = 0
        self.ast = self.expr(0)
        if self.cur()[0] != "eof":
            raise self.err(f"Unexpected token: {self.cur()[1]}")

    def err(self, msg):
        return Fail(f"\nBad value for --query {self.src}: {msg}", 255)

    def cur(self, k=0):
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def take(self, kind=None):
        t = self.cur()
        if kind and t[0] != kind:
            raise self.err(f"Expected {kind}, got {t[1]}")
        self.i += 1
        return t

    def expr(self, bp):
        t = self.take()
        left = self.nud(t)
        while bp < self.BP[self.cur()[0]]:
            left = self.led(self.take(), left)
        return left

    def nud(self, t):
        k, v = t
        if k == "lit":
            return ("lit", v)
        if k in ("id", "qid"):
            return ("field", v)
        if k == "current":
            return ("cur",)
        if k == "star":
            return ("vproj", ("cur",), self.proj_rhs(self.BP["star"]))
        if k == "not":
            return ("not", self.expr(self.BP["not"]))
        if k == "lparen":
            e = self.expr(0)
            self.take("rparen")
            return e
        if k == "flatten":
            return ("proj", ("flat", ("cur",)), self.proj_rhs(self.BP["flatten"]))
        if k == "filter":
            return self.filter_tail(("cur",))
        if k == "lbrace":
            return self.mhash()
        if k == "lbracket":
            if self.cur()[0] in ("num", "colon"):
                return ("idx", ("cur",), self.index_tail())
            if self.cur()[0] == "star" and self.cur(1)[0] == "rbracket":
                self.i += 2
                return ("proj", ("cur",), self.proj_rhs(self.BP["star"]))
            return self.mlist()
        raise self.err(f"Unexpected token: {v}")

    def led(self, t, left):
        k, v = t
        if k == "dot":
            if self.cur()[0] == "star":
                self.take()
                return ("vproj", left, self.proj_rhs(self.BP["star"]))
            return ("sub", left, self.dot_rhs(self.BP["dot"]))
        if k == "pipe":
            return ("pipe", left, self.expr(self.BP["pipe"]))
        if k == "or":
            return ("or", left, self.expr(self.BP["or"]))
        if k == "and":
            return ("and", left, self.expr(self.BP["and"]))
        if k == "cmp":
            return ("cmp", v, left, self.expr(self.BP["cmp"]))
        if k == "flatten":
            return ("proj", ("flat", left), self.proj_rhs(self.BP["flatten"]))
        if k == "filter":
            return self.filter_tail(left)
        if k == "lparen":
            args = []
            while self.cur()[0] != "rparen":
                args.append(self.expr(0))
                if self.cur()[0] == "comma":
                    self.take()
            self.take("rparen")
            return ("fn", left[1], args)
        if k == "lbracket":
            if self.cur()[0] in ("num", "colon"):
                return ("idx", left, self.index_tail())
            if self.cur()[0] == "star":
                self.take()
                self.take("rbracket")
                return ("proj", left, self.proj_rhs(self.BP["star"]))
        raise self.err(f"Unexpected token: {v}")

    def index_tail(self):
        parts, cur = [None, None, None], 0
        while self.cur()[0] != "rbracket":
            t = self.take()
            if t[0] == "colon":
                cur += 1
            elif t[0] == "num":
                parts[cur] = t[1]
        self.take("rbracket")
        return ("slice", parts) if cur else ("index", parts[0])

    def filter_tail(self, left):
        cond = self.expr(0)
        self.take("rbracket")
        return ("fproj", left, self.proj_rhs(self.BP["filter"]), cond)

    def proj_rhs(self, bp):
        k = self.cur()[0]
        if self.BP[k] < 10:
            return ("cur",)
        if k in ("lbracket", "filter", "flatten"):
            return self.expr(bp)
        if k == "dot":
            self.take()
            return self.dot_rhs(bp)
        raise self.err(f"Unexpected token: {self.cur()[1]}")

    def dot_rhs(self, bp):
        k = self.cur()[0]
        if k in ("id", "qid", "star"):
            return self.expr(bp)
        if k == "lbracket":
            self.take()
            return self.mlist()
        if k == "lbrace":
            self.take()
            return self.mhash()
        raise self.err(f"Unexpected token: {self.cur()[1]}")

    def mlist(self):
        items = []
        while True:
            items.append(self.expr(0))
            if self.cur()[0] == "comma":
                self.take()
                continue
            self.take("rbracket")
            return ("mlist", items)

    def mhash(self):
        pairs = []
        while True:
            key = self.take()[1]
            self.take("colon")
            pairs.append((key, self.expr(0)))
            if self.cur()[0] == "comma":
                self.take()
                continue
            self.take("rbrace")
            return ("mhash", pairs)

    # ---------------------------------------------------------- evaluación
    @staticmethod
    def truthy(v):
        return v not in (None, False, "", [], {})

    def search(self, data):
        return self.ev(self.ast, data)

    def ev(self, n, v):
        k = n[0]
        if k == "lit":
            return n[1]
        if k == "cur":
            return v
        if k == "field":
            return v.get(n[1]) if isinstance(v, dict) else None
        if k == "sub":
            left = self.ev(n[1], v)
            return None if left is None else self.ev(n[2], left)
        if k == "pipe":
            return self.ev(n[2], self.ev(n[1], v))
        if k == "idx":
            base = self.ev(n[1], v)
            if not isinstance(base, list):
                return None
            if n[2][0] == "index":
                i = n[2][1]
                return base[i] if -len(base) <= i < len(base) else None
            a, b, c_ = n[2][1]
            return base[slice(a, b, c_)]
        if k == "flat":
            base = self.ev(n[1], v)
            if not isinstance(base, list):
                return None
            out = []
            for x in base:
                out.extend(x) if isinstance(x, list) else out.append(x)
            return out
        if k in ("proj", "vproj", "fproj"):
            base = self.ev(n[1], v)
            if k == "vproj":
                if not isinstance(base, dict):
                    return None
                base = list(base.values())
            if not isinstance(base, list):
                return None
            if k == "fproj":
                base = [x for x in base if self.truthy(self.ev(n[3], x))]
            out = []
            for x in base:
                r = self.ev(n[2], x)
                if r is not None:
                    out.append(r)
            return out
        if k == "mlist":
            return None if v is None else [self.ev(e, v) for e in n[1]]
        if k == "mhash":
            return None if v is None else {key: self.ev(e, v) for key, e in n[1]}
        if k == "or":
            left = self.ev(n[1], v)
            return left if self.truthy(left) else self.ev(n[2], v)
        if k == "and":
            left = self.ev(n[1], v)
            return self.ev(n[2], v) if self.truthy(left) else left
        if k == "not":
            return not self.truthy(self.ev(n[1], v))
        if k == "cmp":
            a, b = self.ev(n[2], v), self.ev(n[3], v)
            op = n[1]
            if op == "==":
                return a == b
            if op == "!=":
                return a != b
            if not isinstance(a, (int, float)) or not isinstance(b, (int, float)) or isinstance(a, bool):
                if isinstance(a, str) and isinstance(b, str):
                    pass
                else:
                    return None
            return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
        if k == "fn":
            return self.fn(n[1], [self.ev(a, v) for a in n[2]], n[2], v)
        raise self.err(f"nodo {k}")

    def fn(self, name, args, raw, v):
        if name == "length":
            return len(args[0]) if args[0] is not None else None
        if name == "contains":
            return args[1] in args[0] if args[0] is not None else False
        if name == "starts_with":
            return isinstance(args[0], str) and args[0].startswith(args[1])
        if name == "ends_with":
            return isinstance(args[0], str) and args[0].endswith(args[1])
        if name == "join":
            return args[0].join(str(x) for x in (args[1] or []))
        if name == "keys":
            return list(args[0].keys()) if isinstance(args[0], dict) else None
        if name == "values":
            return list(args[0].values()) if isinstance(args[0], dict) else None
        if name == "to_string":
            return args[0] if isinstance(args[0], str) else json.dumps(args[0])
        if name == "to_number":
            try:
                return float(args[0])
            except (TypeError, ValueError):
                return None
        if name == "sort":
            return sorted(args[0]) if isinstance(args[0], list) else None
        if name in ("sum", "max", "min", "avg"):
            xs = [x for x in (args[0] or []) if isinstance(x, (int, float))]
            if not xs:
                return None if name != "sum" else 0
            return {"sum": sum(xs), "max": max(xs), "min": min(xs), "avg": sum(xs) / len(xs)}[name]
        if name in ("sort_by", "max_by", "min_by"):
            items = args[0] or []
            keyf = (lambda x: self.ev(raw[1], x) or "")
            if name == "sort_by":
                return sorted(items, key=keyf)
            return (max if name == "max_by" else min)(items, key=keyf) if items else None
        if name == "not_null":
            return next((a for a in args if a is not None), None)
        if name == "type":
            a = args[0]
            return {dict: "object", list: "array", str: "string", bool: "boolean", type(None): "null"}.get(type(a), "number")
        if name == "reverse":
            return list(reversed(args[0])) if args[0] is not None else None
        raise self.err(f"Unknown function: {name}()")


# ================================================================== salida
def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items() if not (k.startswith("_") or k.startswith("x-"))}
    if isinstance(o, list):
        return [_clean(x) for x in o]
    return o


def _scalar(v):
    if v is None:
        return "None"
    if isinstance(v, bool):
        return "True" if v else "False"
    return str(v)


def fmt_text(data):
    lines = []

    def walk(name, o):
        if isinstance(o, dict):
            scal = [_scalar(v) for v in o.values() if not isinstance(v, (dict, list))]
            if scal:
                lines.append("\t".join(([name.upper()] if name else []) + scal))
            for k, v in o.items():
                if isinstance(v, (dict, list)):
                    walk(k, v)
        elif isinstance(o, list):
            if all(not isinstance(x, (dict, list)) for x in o):
                if o:
                    lines.append("\t".join(([name.upper()] if name else []) + [_scalar(x) for x in o]))
            else:
                for x in o:
                    if isinstance(x, list):
                        lines.append("\t".join(_scalar(y) for y in x))
                    else:
                        walk(name, x)
        else:
            lines.append(_scalar(o))
    walk("", data)
    return "\n".join(lines)


def fmt_table(title, data):
    blocks = []

    def walk(t, o, d):
        if isinstance(o, dict):
            scal = [(k, v) for k, v in o.items() if not isinstance(v, (dict, list))]
            if scal:
                blocks.append((d, t, None, [[k, _scalar(v)] for k, v in scal]))
            for k, v in o.items():
                if isinstance(v, (dict, list)) and v:
                    walk(k, v, d + 1)
        elif isinstance(o, list):
            if all(not isinstance(x, (dict, list)) for x in o):
                blocks.append((d, t, None, [[_scalar(x)] for x in o]))
            elif all(isinstance(x, dict) for x in o):
                cols = []
                for x in o:
                    for k, v in x.items():
                        if not isinstance(v, (dict, list)) and k not in cols:
                            cols.append(k)
                if cols:
                    blocks.append((d, t, cols, [[_scalar(x.get(c, "")) for c in cols] for x in o]))
                for x in o:
                    for k, v in x.items():
                        if isinstance(v, (dict, list)) and v:
                            walk(k, v, d + 1)
            else:
                blocks.append((d, t, None, [[json.dumps(x)] for x in o]))
        else:
            blocks.append((d, t, None, [[_scalar(o)]]))
    walk(title, data, 0)
    if not blocks or blocks[0][0] != 0:
        blocks.insert(0, (0, title, None, []))

    def widths(b):
        rows = ([b[2]] if b[2] else []) + b[3]
        n = max(len(r) for r in rows) if rows else 0
        return [max(len(r[i]) for r in rows if i < len(r)) for i in range(n)]
    W = 0
    for b in blocks:
        w = widths(b)
        L = b[0] + 1
        W = max(W, 2 * L + max(len(b[1]) + 4, sum(x + 2 for x in w) + max(0, len(w) - 1)))
    out = ["-" * W]
    for d, t, cols, rows in blocks:
        L = d + 1
        avail = W - 2 * L
        w = widths((d, t, cols, rows))
        if w:
            w[-1] += avail - (sum(x + 2 for x in w) + len(w) - 1)
        bar = "|" * (L - 1)
        plain = bar + "+" + "-" * avail + "+" + bar
        sep = bar + "+" + "+".join("-" * (x + 2) for x in w) + "+" + bar if w else plain
        out.append("|" * L + t.center(avail) + "|" * L)
        out.append(sep)
        if not rows:
            continue
        if cols:
            out.append("|" * L + "|".join(" " + c.center(w[i]) + " " for i, c in enumerate(cols)) + "|" * L)
            out.append(sep)
        for r in rows:
            r = r + [""] * (len(w) - len(r))
            out.append("|" * L + "|".join(" " + v.ljust(w[i]) + " " for i, v in enumerate(r)) + "|" * L)
        out.append(sep)
    return "\n".join(out)


# ================================================================== contexto de credenciales
def _ini(text):
    secs, cur = {}, None
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line[0] in "#;":
            continue
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            cur = m.group(1).strip()
            secs.setdefault(cur, {})
        elif "=" in line and cur:
            k, _, v = line.partition("=")
            secs[cur][k.strip()] = v.strip()
    return secs


def _ini_dump(secs):
    out = []
    for name, kv in secs.items():
        out.append(f"[{name}]")
        out += [f"{k} = {v}" for k, v in kv.items()]
        out.append("")
    return "\n".join(out)


def _files(sess):
    v = sess.wvfs()
    home = sess.home
    cfg = _ini(v.read(f"{home}/.aws/config")) if v.isfile(f"{home}/.aws/config") else {}
    cred = _ini(v.read(f"{home}/.aws/credentials")) if v.isfile(f"{home}/.aws/credentials") else {}
    return cfg, cred


def _write_ini(sess, name, secs):
    v = sess.wvfs()
    if not v.isdir(f"{sess.home}/.aws"):
        v.mkdir(f"{sess.home}/.aws", parents=True, owner=sess.username)
    v.write(f"{sess.home}/.aws/{name}", _ini_dump(secs), owner=sess.username, mode="600")


class Ctx:
    def __init__(self, sess, opts, svc="", sub="", need_creds=True):
        self.sess, self.o, self.svc, self.sub = sess, opts, svc, sub
        self.op = op_name(sub) if sub else ""
        st = sess.state.setdefault("aws", {"sso": {}})
        st.setdefault("sso", {})
        self.st = st
        cfg, cred = _files(sess)
        env = sess.env
        self.profile = opts.get("profile") or env.get("AWS_PROFILE") or env.get("AWS_DEFAULT_PROFILE") or "default"
        sec = "default" if self.profile == "default" else f"profile {self.profile}"
        self.cfg = cfg.get(sec)
        self.cred = cred.get(self.profile)
        if self.cfg is None and self.cred is None and not env.get("AWS_ACCESS_KEY_ID"):
            if self.profile != "default" or need_creds:
                raise AwsError(f"\nThe config profile ({self.profile}) could not be found", 255)
        self.cfg = self.cfg or {}
        self.region = opts.get("region") or env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION") or self.cfg.get("region")
        self.output = opts.get("output") or env.get("AWS_DEFAULT_OUTPUT") or self.cfg.get("output") or "json"
        if self.output not in ("json", "text", "table", "yaml", "yaml-stream"):
            raise usage_err(f"argument --output: Invalid choice, valid choices are:\n\njson                                     | text\ntable                                    | yaml\nyaml-stream")
        self.query = JMES(opts["query"]) if opts.get("query") and isinstance(opts.get("query"), str) else None
        self.W = None
        self.dirty = False
        self.account = None
        if need_creds:
            self._resolve_creds(cfg)

    def _resolve_creds(self, cfg):
        sess, env = self.sess, self.sess.env
        self.role = ROLE_BY_SIM.get(self.sess.role, "ReadOnly")
        if env.get("AWS_ACCESS_KEY_ID") or (self.cred and self.cred.get("aws_access_key_id")):
            key = env.get("AWS_ACCESS_KEY_ID") or self.cred.get("aws_access_key_id")
            secret = env.get("AWS_SECRET_ACCESS_KEY") or (self.cred or {}).get("aws_secret_access_key")
            if not re.fullmatch(r"(AKIA|ASIA)[A-Z0-9]{16}", key or "") or not secret or len(secret) < 20:
                raise aerr("InvalidClientTokenId", self.op or "GetCallerIdentity", "The security token included in the request is invalid.")
            self.account = self.cfg.get("sso_account_id") or self.st.get("key_accounts", {}).get(key) or AWS_NONPROD
            self.arn = f"arn:aws:iam::{self.account}:user/{sess.username}"
            self.user_id = "AIDA" + sha(sess.username + self.account, 17).upper()
            self.kind = "iam-user"
        elif self.cfg.get("sso_session") or self.cfg.get("sso_start_url"):
            sname = self.cfg.get("sso_session") or "legacy"
            tok = self.st["sso"].get(sname)
            if not tok or parse_ts(tok) < now():
                raise AwsError("\nError when retrieving token from sso: Token has expired and refresh failed" if tok else
                               "\nThe SSO session associated with this profile has expired or is otherwise invalid. To refresh this SSO session run "
                               f"aws sso login with the corresponding profile.", 255)
            self.account = self.cfg.get("sso_account_id") or AWS_NONPROD
            r = f"AWSReservedSSO_{self.role}_{sha(self.account + ('' if self.role == 'PlatformEngineer' else 'ro' if self.role == 'ReadOnly' else 'dev'), 16)}"
            self.role_arn = f"arn:aws:iam::{self.account}:role/aws-reserved/sso.amazonaws.com/eu-west-1/{r}"
            self.arn = f"arn:aws:sts::{self.account}:assumed-role/{r}/{sess.username}@tienda.example.com"
            self.user_id = "AROA" + sha(self.account + r, 17).upper() + f":{sess.username}@tienda.example.com"
            self.kind = "sso"
        else:
            raise AwsError('\nUnable to locate credentials. You can configure credentials by running "aws configure".', 253)
        if not self.region and self.svc not in ("iam", "sts", "route53", "s3", "ce", "budgets", "configure", "sso"):
            raise AwsError('\nYou must specify a region. You can also configure your region by running "aws configure".', 253)
        if self.region and self.region not in REGIONS:
            raise AwsError(f'\nCould not connect to the endpoint URL: "https://{self.svc or "sts"}.{self.region}.amazonaws.com/"', 255)

    # ---------------------------------------------------------- mundo
    def world(self):
        if self.W is None:
            self.W = self.sess.store.get("aws.world", "world")
            if self.W is None:
                raise AwsError("\n(simulador) el mundo AWS no existe todavía; vuelve a entrar en el terminal", 255)
        return self.W

    def items(self, kind, region=None, glob=False):
        reg = region or self.region
        return [x for x in self.world()[kind] if x["_acct"] == self.account and (glob or x["_region"] in (reg, "global"))]

    def save(self):
        if self.W is not None:
            self.sess.store.put("aws.world", "world", self.W)
        self.sess.save()

    def add(self, kind, obj, glob=False):
        obj = {"_acct": self.account, "_region": "global" if glob else self.region, **obj}
        self.world()[kind].append(obj)
        self.dirty = True
        return obj

    # ---------------------------------------------------------- permisos
    def can_write(self, action, resource="*", explicit_deny=False):
        role = self.sess.role
        ok = role == "sre" or (role == "developer" and self.account == AWS_NONPROD and not action.startswith(("iam:", "kms:", "eks:Create", "eks:Delete")))
        if explicit_deny and self.account == AWS_PROD:
            raise self.denied(action, resource, "with an explicit deny in an identity-based policy: "
                              f"arn:aws:iam::{self.account}:policy/DenyProdDataDelete")
        if not ok:
            raise self.denied(action, resource)

    def can_read_secret(self, action, resource):
        if self.sess.role == "viewer" or (self.sess.role == "developer" and self.account == AWS_PROD):
            raise self.denied(action, resource)

    def denied(self, action, resource, why=None):
        why = why or f"because no identity-based policy allows the {action} action"
        svc = action.split(":")[0]
        msg = f"User: {self.arn} is not authorized to perform: {action} on resource: {resource} {why}"
        if svc == "ec2":
            return aerr("UnauthorizedOperation", self.op, f"You are not authorized to perform this operation. {msg}. Encoded authorization failure message: "
                        + base64.b64encode(json.dumps({"action": action, "resource": resource}).encode()).decode()[:60])
        if svc in ("s3",):
            return aerr("AccessDenied", self.op, "Access Denied")
        if svc in ("iam", "sts", "route53", "cloudwatch", "rds", "elasticloadbalancing", "apigateway"):
            return aerr("AccessDenied", self.op, msg)
        return aerr("AccessDeniedException", self.op, msg)

    # ---------------------------------------------------------- salida
    def out(self, data, title=None):
        data = _clean(data)
        if self.query:
            data = self.query.search(data)
        fmt = self.output
        if data is None and self.query:
            return "null" if fmt == "json" else "None"
        if fmt == "json":
            return json.dumps(data, indent=4, ensure_ascii=False)
        if fmt in ("yaml", "yaml-stream"):
            import yaml
            return yaml.safe_dump(data, sort_keys=False, allow_unicode=True).rstrip()
        if fmt == "text":
            return fmt_text(data)
        return fmt_table(title or self.op or "Result", data)


def req(o, key, ctx=None):
    v = o.get(key)
    if v in (None, True, [], ""):
        raise usage_err(f"the following arguments are required: --{key}")
    return v


def read_value(sess, v):
    """file://ruta y fileb://ruta como en la AWS CLI (lee del VFS del puesto)."""
    if isinstance(v, str) and (v.startswith("file://") or v.startswith("fileb://")):
        p = sess.path(v.split("://", 1)[1])
        if not sess.vfs.isfile(p):
            raise AwsError(f"\nError parsing parameter: Unable to load paramfile {v}: [Errno 2] No such file or directory: '{p}'", 252)
        return sess.vfs.read(p)
    return v


def jparam(sess, v, name):
    v = read_value(sess, v)
    if isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        sh = shorthand(v)
        if isinstance(sh, (dict, list)):
            return sh
        raise AwsError(f"\nError parsing parameter '--{name}': Invalid JSON: Expecting value: line 1 column 1 (char 0)\nJSON received: {v}", 252)


def tags_of(x):
    return {t["Key"]: t["Value"] for t in x.get("Tags") or []}


def apply_filters(items, filters, fields):
    """--filters Name=x,Values=a,b (EC2). fields: nombre de filtro -> función(item) -> lista de valores."""
    if not filters:
        return items
    flist = filters if isinstance(filters, list) else [filters]
    parsed = []
    for f in flist:
        f = shorthand(f) if isinstance(f, str) else f
        if isinstance(f, list):
            parsed += f
        else:
            parsed.append(f)
    out = items
    for f in parsed:
        name, vals = f.get("Name"), f.get("Values")
        vals = vals if isinstance(vals, list) else [vals]
        if name and name.startswith("tag:"):
            getter = (lambda k: lambda x: [tags_of(x).get(k)])(name[4:])
        elif name == "tag-key":
            getter = lambda x: list(tags_of(x))
        elif name in fields:
            getter = fields[name]
        else:
            raise aerr("InvalidParameterValue", "Describe", f"The filter '{name}' is invalid")
        out = [x for x in out if any(fnmatch.fnmatchcase(str(v), str(p)) for v in getter(x) if v is not None for p in vals)]
    return out


def ts_now():
    return now().strftime("%Y-%m-%d %H:%M:%S")


# ================================================================== aws configure / sso / sts
def aws_configure(sess, pos, o):
    act = pos[0] if pos else None
    profile = o.get("profile") or sess.env.get("AWS_PROFILE") or "default"
    sec = "default" if profile == "default" else f"profile {profile}"
    cfg, cred = _files(sess)
    if act is None:
        cur_c, cur_k = cfg.get(sec, {}), cred.get(profile, {})

        def ask(label, cur, mask=False):
            shown = ("*" * 16 + cur[-4:]) if (mask and cur) else (cur or "None")
            try:
                v = sess.readline(f"{label} [{shown}]: ")
            except EOFError:
                v = ""
            return (v or "").strip() or cur
        k = ask("AWS Access Key ID", cur_k.get("aws_access_key_id"), True)
        s = ask("AWS Secret Access Key", cur_k.get("aws_secret_access_key"), True)
        r = ask("Default region name", cur_c.get("region"))
        f = ask("Default output format", cur_c.get("output"))
        if k:
            cred.setdefault(profile, {})["aws_access_key_id"] = k
        if s:
            cred.setdefault(profile, {})["aws_secret_access_key"] = s
        if r:
            cfg.setdefault(sec, {})["region"] = r
        if f:
            cfg.setdefault(sec, {})["output"] = f
        _write_ini(sess, "config", cfg)
        if cred:
            _write_ini(sess, "credentials", cred)
        warn = ""
        if cfg.get(sec, {}).get("sso_session") and k:
            warn = "(aviso) el perfil tiene SSO configurado y ahora también claves estáticas en ~/.aws/credentials: la CLI usará las claves. Mejor práctica: SSO/roles, no access keys de larga duración."
        return Result("", warn, 0)
    if act == "list-profiles":
        names = [("default" if n == "default" else n.split(" ", 1)[1]) for n in cfg if n == "default" or n.startswith("profile ")]
        names += [n for n in cred if n not in names]
        return join(names)
    if act == "list":
        c_, k_ = cfg.get(sec, {}), cred.get(profile, {})
        env = sess.env
        rows = [["profile", profile if profile != "default" else "<not set>", "None" if profile == "default" else "manual", "--profile"]]
        if env.get("AWS_ACCESS_KEY_ID"):
            rows += [["access_key", "****************" + env["AWS_ACCESS_KEY_ID"][-4:], "env", ""], ["secret_key", "****************" + env.get("AWS_SECRET_ACCESS_KEY", "")[-4:], "env", ""]]
        elif k_.get("aws_access_key_id"):
            rows += [["access_key", "****************" + k_["aws_access_key_id"][-4:], "shared-credentials-file", ""],
                     ["secret_key", "****************" + k_.get("aws_secret_access_key", "")[-4:], "shared-credentials-file", ""]]
        elif c_.get("sso_session"):
            tok = sess.state.get("aws", {}).get("sso", {}).get(c_["sso_session"])
            ok = tok and parse_ts(tok) > now()
            rows += [["access_key", "****************" + sha(sess.username, 4).upper() if ok else "<not set>", "sso" if ok else "None", ""],
                     ["secret_key", "****************" + sha(sess.username + "s", 4) if ok else "<not set>", "sso" if ok else "None", ""]]
        else:
            rows += [["access_key", "<not set>", "None", "None"], ["secret_key", "<not set>", "None", "None"]]
        reg = env.get("AWS_REGION") or env.get("AWS_DEFAULT_REGION")
        rows.append(["region", reg or c_.get("region") or "<not set>", "env" if reg else ("config-file" if c_.get("region") else "None"),
                     "AWS_REGION" if reg else ("~/.aws/config" if c_.get("region") else "None")])
        return table(["      Name", "Value", "Type", "Location"], [["      " + r[0]] + r[1:] for r in rows], "   ")
    if act == "get":
        key = pos[1] if len(pos) > 1 else ""
        if "." in key:
            profile, key = key.split(".", 1)
            sec = "default" if profile == "default" else f"profile {profile}"
        v = cfg.get(sec, {}).get(key) or cred.get(profile, {}).get(key)
        return Result(v + "\n", "", 0) if v else Result("", "", 1)
    if act == "set":
        if len(pos) < 3:
            raise usage_err("the following arguments are required: varname, value")
        key, val = pos[1], pos[2]
        if key.startswith("profile.") or key.count(".") == 1 and key.split(".")[0] not in ("default",) and not key.startswith(("s3.", "default.")):
            if key.count(".") == 1 and not key.startswith("profile."):
                profile, key = key.split(".", 1)
                sec = "default" if profile == "default" else f"profile {profile}"
        if key.startswith("default."):
            sec, profile, key = "default", "default", key.split(".", 1)[1]
        if key in ("aws_access_key_id", "aws_secret_access_key", "aws_session_token"):
            cred.setdefault(profile, {})[key] = val
            _write_ini(sess, "credentials", cred)
        else:
            cfg.setdefault(sec, {})[key] = val
            _write_ini(sess, "config", cfg)
        return ""
    if act == "sso":
        return Result("", "(simulador) los perfiles SSO ya están en ~/.aws/config (default -> tienda-nonprod, prod -> tienda-prod). Usa: aws sso login --profile prod", 0)
    if act == "export-credentials":
        ctx = Ctx(sess, o, "sts", "get-caller-identity")
        return json.dumps({"Version": 1, "AccessKeyId": "ASIA" + sha(ctx.arn, 16).upper(), "SecretAccessKey": sha(ctx.arn + "s", 40),
                           "SessionToken": "IQoJb3JpZ2luX2VjE" + sha(ctx.arn, 40), "Expiration": ago_iso(-3600)}, indent=4)
    raise usage_err(f"argument operation: Invalid choice: '{act}'")


def aws_sso(sess, pos, o):
    act = pos[0] if pos else ""
    profile = o.get("profile") or sess.env.get("AWS_PROFILE") or "default"
    cfg, _ = _files(sess)
    sec = cfg.get("default" if profile == "default" else f"profile {profile}")
    if sec is None:
        raise AwsError(f"\nThe config profile ({profile}) could not be found", 255)
    sname = sec.get("sso_session")
    st = sess.state.setdefault("aws", {"sso": {}}).setdefault("sso", {})
    if act == "login":
        if not sname:
            raise AwsError("\nMissing the following required SSO configuration values: sso_start_url, sso_region. To make sure this profile is properly "
                           "configured to use SSO, please run: aws configure sso", 253)
        url = cfg.get(f"sso-session {sname}", {}).get("sso_start_url", "https://tienda.awsapps.com/start")
        code = f"{sha(now_iso(), 4).upper()}-{sha(now_iso() + 'x', 4).upper()}"
        st[sname] = ago_iso(-8 * 3600)
        sess.save()
        return ("Attempting to automatically open the SSO authorization page in your default browser.\n"
                "If the browser does not open or you wish to use a different device to authorize this request, open the following URL:\n\n"
                "https://device.sso.eu-west-1.amazonaws.com/\n\n"
                f"Then enter the code:\n\n{code}\n"
                f"Successfully logged into Start URL: {url}")
    if act == "logout":
        st.clear()
        sess.save()
        return ""
    raise usage_err(f"argument operation: Invalid choice: '{act}' (login, logout)")


def svc_sts(ctx, sub, o):
    if sub == "get-caller-identity":
        return ctx.out({"UserId": ctx.user_id, "Account": ctx.account, "Arn": ctx.arn})
    if sub == "assume-role":
        arn = req(o, "role-arn")
        req(o, "role-session-name")
        m = re.fullmatch(r"arn:aws:iam::(\d{12}):role/(?:.*/)?([\w+=,.@-]+)", arn)
        if not m:
            raise aerr("ValidationError", ctx.op, f"{arn} is invalid")
        acct, name = m.groups()
        role = next((r for r in ctx.world()["roles"] if r["_acct"] == acct and r["RoleName"] == name), None)
        principals = json.dumps((role or {}).get("AssumeRolePolicyDocument", {}))
        if not role or ('"AWS"' not in principals):
            raise aerr("AccessDenied", ctx.op, f"User: {ctx.arn} is not authorized to perform: sts:AssumeRole on resource: {arn}"
                       + ("" if role else "") + ("\n(pista: la trust policy de ese rol sólo admite " + ("servicios/OIDC (IRSA, GitHub Actions)" if role else "—el rol no existe") + ")"))
        return ctx.out({"Credentials": {"AccessKeyId": "ASIA" + sha(arn + now_iso(), 16).upper(), "SecretAccessKey": sha(arn, 40),
                                        "SessionToken": "FwoGZXIvYXdzE" + sha(arn + "t", 60), "Expiration": ago_iso(-3600)},
                        "AssumedRoleUser": {"AssumedRoleId": role["RoleId"] + ":" + o["role-session-name"], "Arn": f"arn:aws:sts::{acct}:assumed-role/{name}/{o['role-session-name']}"}})
    if sub == "decode-authorization-message":
        msg = req(o, "encoded-message")
        try:
            dec = base64.b64decode(msg + "==").decode(errors="replace")
        except Exception:
            raise aerr("InvalidAuthorizationMessageException", ctx.op, "Message is not valid")
        return ctx.out({"DecodedMessage": json.dumps({"allowed": False, "explicitDeny": False, "matchedStatements": {"items": []}, "context": {"raw": dec}})})
    if sub == "get-session-token":
        return ctx.out({"Credentials": {"AccessKeyId": "ASIA" + sha(ctx.arn, 16).upper(), "SecretAccessKey": sha(ctx.arn, 40), "SessionToken": "FwoG" + sha(ctx.arn, 50),
                                        "Expiration": ago_iso(-43200)}})
    raise usage_err(f"argument operation: Invalid choice, valid choices are:\n\nassume-role | decode-authorization-message | get-caller-identity | get-session-token")


# ================================================================== EKS
def _eks(ctx, name, op=None):
    rec = ctx.sess.store.get("cloud.eks", name or "")
    if not rec or rec["account"] != ctx.account or rec["region"] != ctx.region:
        hint = ""
        if rec:
            prof = "prod" if rec["account"] == AWS_PROD else "default"
            hint = f"\n(pista: {name} está en la cuenta {AWS_ACCOUNTS[rec['account']]} ({rec['account']}), región {rec['region']}: usa --profile {prof} --region {rec['region']})"
        raise aerr("ResourceNotFoundException", op or ctx.op, f"No cluster found for name: {name}.{hint}")
    return rec


def eks_all(ctx, region=None, all_regions=False):
    out = []
    for r in ctx.sess.store.list("cloud.eks"):
        if r["account"] == ctx.account and (all_regions or r["region"] == (region or ctx.region)):
            out.append(r)
    return out


def _put_eks(ctx, rec):
    ctx.sess.store.put("cloud.eks", rec["name"], rec)


def eks_view(rec):
    c_ = {k: v for k, v in rec.items() if k not in ("nodegroups", "addons", "accessEntries", "identityProviderConfigs", "updates", "fargateProfiles",
                                                    "oidcId", "account", "region", "oidcAssociated")}
    c_["identity"] = {"oidc": {"issuer": f"https://oidc.eks.{rec['region']}.amazonaws.com/id/{rec['oidcId']}"}}
    c_["certificateAuthority"] = {"data": "LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSURCVENDQWUyZ0F3SUJBZ0lJ" + sha(rec["name"], 24)}
    c_["health"] = {"issues": []}
    order = ["name", "arn", "createdAt", "version", "endpoint", "roleArn", "resourcesVpcConfig", "kubernetesNetworkConfig", "logging", "identity",
             "status", "certificateAuthority", "platformVersion", "tags", "health", "accessConfig"]
    return {k: c_[k] for k in order if k in c_}


def eks_sync_nodes(sess, rec):
    """Hace que los nodos de Kubernetes coincidan con desiredSize/versión de cada nodegroup."""
    cluster = rec["name"]
    nodes = sess.store.list("Node", "", cluster)
    used = {n["_name"] for n in nodes} | set(sess.state.get("aws", {}).get("gone_nodes", {}).get(cluster, []))
    for ngname, ng in rec["nodegroups"].items():
        mine = sorted([n for n in nodes if n["metadata"]["labels"].get("eks.amazonaws.com/nodegroup") == ngname], key=lambda n: n["metadata"]["creationTimestamp"])
        want = ng["scalingConfig"]["desiredSize"] if ng.get("status") != "DELETING" else 0
        if len(mine) < want:
            idx = 0
            for _ in range(want - len(mine)):
                while eks_node_name(cluster, idx, rec["region"]) in used:
                    idx += 1
                name = eks_node_name(cluster, idx, rec["region"])
                used.add(name)
                sess.store.put("Node", name, node_obj(cluster, name, idx, now_iso(), 16, 4, ng["version"], rec["region"], ngname, ng["instanceTypes"][0]), "", cluster)
        elif len(mine) > want:
            for n in mine[want:]:
                _remove_node(sess, cluster, n["_name"])
        for n in sess.store.list("Node", "", cluster):
            if n["metadata"]["labels"].get("eks.amazonaws.com/nodegroup") == ngname:
                kv = EKS_KUBELET.get(ng["version"], f"v{ng['version']}.0-eks")
                if n["status"]["nodeInfo"]["kubeletVersion"] != kv:
                    n["status"]["nodeInfo"]["kubeletVersion"] = kv
                    sess.store.put("Node", n["_name"], n, "", cluster)
    for n in sess.store.list("Node", "", cluster):
        if n["metadata"]["labels"].get("eks.amazonaws.com/nodegroup") not in rec["nodegroups"]:
            _remove_node(sess, cluster, n["_name"])
    sess.touch(cluster)


def _remove_node(sess, cluster, name):
    for p in sess.store.list("Pod", None, cluster):
        if p["spec"].get("nodeName") == name:
            sess.store.delete("Pod", p["_name"], p["_ns"], cluster)
    sess.store.delete("Node", name, "", cluster)


def _update(rec, typ, params, status="Successful"):
    u = {"id": det_uuid(rec["name"] + typ + now_iso() + str(len(rec["updates"]))), "status": status, "type": typ,
         "params": [{"type": k, "value": str(v)} for k, v in params.items()], "createdAt": now_iso(), "errors": []}
    rec["updates"].append(u)
    return u


def _confirm_prod(ctx, cluster, action):
    if k8s.cluster_env(cluster) == "prod":
        from .kubectl import confirm_prod
        confirm_prod(ctx.sess, cluster, action)


def _minor(v):
    return int(str(v).split(".")[1])


def _ng(ctx, rec, name):
    ng = rec["nodegroups"].get(name or "")
    if not ng:
        raise aerr("ResourceNotFoundException", ctx.op, f"No node group found for name: {name}.")
    return ng


def add_kube_context(ctx, rec, alias=None):
    sess = ctx.sess
    st = sess.state
    name = rec["name"]
    if alias and alias != name:
        raise AwsError(f"\n(simulador) los contextos de kubeconfig se llaman como el clúster: usa --alias {name} o no pongas --alias", 252)
    new = name not in st["contexts"]
    if new:
        st["contexts"].append(name)
    st["current_context"] = name
    aws = st.setdefault("aws", {"sso": {}})
    aws.setdefault("cluster_regions", {})[name] = rec["region"]
    prof = ctx.profile if ctx.profile != "default" else None
    cp = aws.setdefault("ctx_profile", {})
    if prof:
        cp[name] = prof
    else:
        cp.pop(name, None)
    sess.save()
    write_kubeconfig(sess.wvfs(), sess.username, st)
    return new


def svc_eks(ctx, sub, o):
    sess = ctx.sess
    if sub == "list-clusters":
        return ctx.out({"clusters": sorted(r["name"] for r in eks_all(ctx))})
    if sub == "get-token":
        rec = _eks(ctx, req(o, "cluster-name"))
        return json.dumps({"kind": "ExecCredential", "apiVersion": "client.authentication.k8s.io/v1beta1", "spec": {},
                           "status": {"expirationTimestamp": ago_iso(-900), "token": "k8s-aws-v1." + base64.urlsafe_b64encode(
                               f"https://sts.{rec['region']}.amazonaws.com/?Action=GetCallerIdentity&X-Amz-Credential={sha(ctx.arn, 20)}".encode()).decode().rstrip("=")}}, indent=4)
    if sub == "list-access-policies":
        pols = ["AmazonEKSAdminPolicy", "AmazonEKSClusterAdminPolicy", "AmazonEKSEditPolicy", "AmazonEKSViewPolicy", "AmazonEMRJobPolicy"]
        return ctx.out({"accessPolicies": [{"name": p, "arn": f"arn:aws:eks::aws:cluster-access-policy/{p}"} for p in pols]})
    if sub == "describe-addon-versions":
        kv = o.get("kubernetes-version")
        names = [o["addon-name"]] if o.get("addon-name") else list(EKS_ADDONS)
        res = []
        for a in names:
            if a not in EKS_ADDONS:
                continue
            vers = {}
            for minor, lst in EKS_ADDONS[a].items():
                if kv and minor != kv:
                    continue
                for i, v in enumerate(lst):
                    vers.setdefault(v, []).append({"clusterVersion": minor, "platformVersions": ["*"], "defaultVersion": i == 0})
            res.append({"addonName": a, "type": "networking" if a in ("vpc-cni", "coredns", "kube-proxy") else "storage" if "csi" in a or "snapshot" in a else "observability",
                        "addonVersions": [{"addonVersion": v, "architecture": ["amd64", "arm64"], "compatibilities": c_, "requiresConfiguration": False}
                                          for v, c_ in sorted(vers.items(), reverse=True)], "publisher": "eks", "owner": "aws"})
        return ctx.out({"addons": res})
    cname = o.get("name") if sub in ("describe-cluster", "update-kubeconfig", "update-cluster-version", "update-cluster-config", "delete-cluster", "describe-update",
                                     "list-updates") else o.get("cluster-name")
    if sub == "create-cluster":
        raise AwsError("\n(simulador) crea clústeres con eksctl: eksctl create cluster --name eks-sandbox --region eu-west-1 --nodes 2 --version 1.30", 252)
    if not cname:
        flag = "--name" if sub in ("describe-cluster", "update-kubeconfig", "update-cluster-version", "update-cluster-config", "delete-cluster",
                                   "describe-update", "list-updates") else "--cluster-name"
        if sub in ("list-nodegroups", "describe-nodegroup", "update-nodegroup-config", "update-nodegroup-version", "create-nodegroup", "delete-nodegroup",
                   "list-addons", "describe-addon", "create-addon", "update-addon", "delete-addon", "list-access-entries", "describe-access-entry",
                   "create-access-entry", "delete-access-entry", "associate-access-policy", "disassociate-access-policy", "list-associated-access-policies",
                   "associate-identity-provider-config", "list-identity-provider-configs", "describe-identity-provider-config",
                   "disassociate-identity-provider-config", "list-fargate-profiles", "describe-cluster", "update-kubeconfig", "update-cluster-version",
                   "update-cluster-config", "delete-cluster", "describe-update", "list-updates"):
            raise usage_err(f"the following arguments are required: {flag}")
        raise usage_err(f"argument operation: Invalid choice: '{sub}'")
    rec = _eks(ctx, cname)
    if sub == "describe-cluster":
        return ctx.out({"cluster": eks_view(rec)})
    if sub == "update-kubeconfig":
        if rec["status"] != "ACTIVE":
            raise aerr("ResourceNotFoundException" if rec["status"] == "DELETING" else "InvalidRequestException", "DescribeCluster", f"Cluster status is {rec['status']}")
        if o.get("dry-run"):
            return f"apiVersion: v1\nclusters:\n- cluster:\n    certificate-authority-data: DATA+OMITTED\n    server: {rec['endpoint']}\n  name: {rec['arn']}\n..."
        new = add_kube_context(ctx, rec, o.get("alias"))
        verb = "Added new context" if new else "Updated context"
        note = "" if o.get("alias") else f"(simulador: el contexto se llama '{rec['name']}'; con la CLI real sería '{rec['arn']}' salvo que uses --alias)"
        return Result(f"{verb} {rec['name']} to {sess.home}/.kube/config\n", note, 0)
    if sub == "list-nodegroups":
        return ctx.out({"nodegroups": sorted(rec["nodegroups"])})
    if sub == "describe-nodegroup":
        ng = _ng(ctx, rec, req(o, "nodegroup-name"))
        nodes = [n for n in sess.store.list("Node", "", rec["name"]) if n["metadata"]["labels"].get("eks.amazonaws.com/nodegroup") == ng["nodegroupName"]]
        issues = [{"code": "NodeCreationFailure", "message": "Instances failed to join the kubernetes cluster", "resourceIds": [n["_name"]]}
                  for n in nodes if not k8s.node_ready(n)]
        return ctx.out({"nodegroup": {**ng, "health": {"issues": issues},
                                      "resources": {"autoScalingGroups": [{"name": f"eks-{ng['nodegroupName']}-{sha(rec['name'] + ng['nodegroupName'], 8)}"}]}}})
    if sub == "list-addons":
        return ctx.out({"addons": sorted(rec["addons"])})
    if sub == "describe-addon":
        a = rec["addons"].get(req(o, "addon-name"))
        if not a:
            raise aerr("ResourceNotFoundException", ctx.op, f"No addon: {o['addon-name']} found in cluster: {rec['name']}")
        return ctx.out({"addon": a})
    if sub in ("list-access-entries",):
        return ctx.out({"accessEntries": [e["principalArn"] for e in rec["accessEntries"]]})
    if sub in ("describe-access-entry", "list-associated-access-policies", "delete-access-entry", "associate-access-policy", "disassociate-access-policy"):
        arn = req(o, "principal-arn")
        e = next((e for e in rec["accessEntries"] if e["principalArn"] == arn), None)
        if not e:
            raise aerr("ResourceNotFoundException", ctx.op, f"The specified principalArn could not be found. You can view your available access entries with 'list-access-entries'.")
        if sub == "describe-access-entry":
            return ctx.out({"accessEntry": {"clusterName": rec["name"], "principalArn": arn, "kubernetesGroups": e["kubernetesGroups"], "type": e["type"],
                                            "username": e["username"], "createdAt": e.get("createdAt"),
                                            "accessEntryArn": f"arn:aws:eks:{rec['region']}:{rec['account']}:access-entry/{rec['name']}/{sha(arn, 12)}"}})
        if sub == "list-associated-access-policies":
            return ctx.out({"clusterName": rec["name"], "principalArn": arn,
                            "associatedAccessPolicies": [{**p, "associatedAt": e.get("createdAt"), "modifiedAt": e.get("createdAt")} for p in e["policies"]]})
        ctx.can_write(f"eks:{op_name(sub)}", rec["arn"])
        if sub == "delete-access-entry":
            rec["accessEntries"].remove(e)
            _put_eks(ctx, rec)
            return ""
        parn = req(o, "policy-arn")
        if sub == "associate-access-policy":
            if not parn.startswith("arn:aws:eks::aws:cluster-access-policy/"):
                raise aerr("InvalidParameterException", ctx.op, f"The policyArn {parn} is not a valid EKS access policy")
            scope = shorthand(req(o, "access-scope"))
            if isinstance(scope, dict) and isinstance(scope.get("namespaces"), str):
                scope["namespaces"] = [scope["namespaces"]]
            if scope.get("type") == "namespace" and not scope.get("namespaces"):
                raise aerr("InvalidParameterException", ctx.op, "namespaces must be specified for access scope of type namespace")
            e["policies"] = [p for p in e["policies"] if p["policyArn"] != parn] + [{"policyArn": parn, "accessScope": {"type": scope.get("type", "cluster"), "namespaces": scope.get("namespaces", [])}}]
            _put_eks(ctx, rec)
            return ctx.out({"clusterName": rec["name"], "principalArn": arn, "associatedAccessPolicy": e["policies"][-1]})
        e["policies"] = [p for p in e["policies"] if p["policyArn"] != parn]
        _put_eks(ctx, rec)
        return ""
    if sub == "create-access-entry":
        ctx.can_write("eks:CreateAccessEntry", rec["arn"])
        arn = req(o, "principal-arn")
        if any(e["principalArn"] == arn for e in rec["accessEntries"]):
            raise aerr("ResourceInUseException", ctx.op, f"The specified access entry resource is already in use on this cluster.")
        if rec["accessConfig"]["authenticationMode"] == "CONFIG_MAP":
            raise aerr("InvalidRequestException", ctx.op, "The cluster's authentication mode must be set to one of [API, API_AND_CONFIG_MAP] to perform this operation.")
        if not re.fullmatch(r"arn:aws:iam::\d{12}:(role|user)/.+", arn):
            raise aerr("InvalidParameterException", ctx.op, f"The principalArn parameter format is not valid")
        groups = o.get("kubernetes-groups") or []
        e = {"principalArn": arn, "kubernetesGroups": groups if isinstance(groups, list) else [groups], "type": o.get("type", "STANDARD"),
             "username": o.get("username") or arn, "policies": [], "createdAt": now_iso()}
        rec["accessEntries"].append(e)
        _put_eks(ctx, rec)
        return ctx.out({"accessEntry": {"clusterName": rec["name"], **{k: v for k, v in e.items() if k != "policies"}}})
    if sub == "list-identity-provider-configs":
        return ctx.out({"identityProviderConfigs": [{"type": "oidc", "name": c_["identityProviderConfigName"]} for c_ in rec["identityProviderConfigs"]]})
    if sub in ("describe-identity-provider-config", "disassociate-identity-provider-config"):
        ref = shorthand(req(o, "identity-provider-config"))
        c_ = next((c_ for c_ in rec["identityProviderConfigs"] if c_["identityProviderConfigName"] == ref.get("name")), None)
        if not c_:
            raise aerr("ResourceNotFoundException", ctx.op, "No identity provider config found")
        if sub == "describe-identity-provider-config":
            if c_["status"] == "CREATING":
                c_["status"] = "ACTIVE"
                _put_eks(ctx, rec)
            return ctx.out({"identityProviderConfig": {"oidc": c_}})
        ctx.can_write("eks:DisassociateIdentityProviderConfig", rec["arn"])
        rec["identityProviderConfigs"].remove(c_)
        u = _update(rec, "DisassociateIdentityProviderConfig", {"IdentityProviderConfig": c_["identityProviderConfigName"]}, "InProgress")
        _put_eks(ctx, rec)
        return ctx.out({"update": u})
    if sub == "associate-identity-provider-config":
        ctx.can_write("eks:AssociateIdentityProviderConfig", rec["arn"])
        cfg = shorthand(req(o, "oidc"))
        for k in ("identityProviderConfigName", "issuerUrl", "clientId"):
            if not cfg.get(k):
                raise usage_err(f"argument --oidc: missing required key: {k}")
        if not str(cfg["issuerUrl"]).startswith("https://"):
            raise aerr("InvalidParameterException", ctx.op, "issuerUrl must use the https scheme")
        if rec["identityProviderConfigs"]:
            raise aerr("InvalidRequestException", ctx.op, "Only one OIDC identity provider config can be associated with a cluster")
        c_ = {"identityProviderConfigName": cfg["identityProviderConfigName"], "clusterName": rec["name"], "issuerUrl": cfg["issuerUrl"],
              "clientId": cfg["clientId"], "usernameClaim": cfg.get("usernameClaim", "sub"), "usernamePrefix": cfg.get("usernamePrefix", ""),
              "groupsClaim": cfg.get("groupsClaim", ""), "groupsPrefix": cfg.get("groupsPrefix", ""), "requiredClaims": cfg.get("requiredClaims", {}),
              "status": "CREATING", "identityProviderConfigArn": f"arn:aws:eks:{rec['region']}:{rec['account']}:identityproviderconfig/{rec['name']}/oidc/{cfg['identityProviderConfigName']}/{sha(cfg['issuerUrl'], 8)}"}
        rec["identityProviderConfigs"].append(c_)
        u = _update(rec, "AssociateIdentityProviderConfig", {"IdentityProviderConfig": json.dumps([{"type": "oidc", "name": c_["identityProviderConfigName"]}])}, "InProgress")
        _put_eks(ctx, rec)
        return ctx.out({"update": u, "tags": {}})
    if sub == "list-fargate-profiles":
        return ctx.out({"fargateProfileNames": []})
    if sub == "list-updates":
        return ctx.out({"updateIds": [u["id"] for u in rec["updates"]]})
    if sub == "describe-update":
        uid = req(o, "update-id")
        u = next((u for u in rec["updates"] if u["id"] == uid), None)
        if not u:
            raise aerr("ResourceNotFoundException", ctx.op, f"No update found for ID: {uid}")
        if u["status"] == "InProgress":
            u["status"] = "Successful"
            _put_eks(ctx, rec)
        return ctx.out({"update": u})
    # ------------------------------------------------ escrituras
    if sub == "update-nodegroup-config":
        ng = _ng(ctx, rec, req(o, "nodegroup-name"))
        ctx.can_write("eks:UpdateNodegroupConfig", ng["nodegroupArn"])
        sc = dict(ng["scalingConfig"])
        if o.get("scaling-config"):
            new = shorthand(o["scaling-config"])
            sc.update({k: int(v) for k, v in new.items() if k in ("minSize", "maxSize", "desiredSize")})
        if sc["minSize"] > sc["maxSize"]:
            raise aerr("InvalidParameterException", ctx.op, f"Minimum capacity {sc['minSize']} can't be greater than maximum capacity {sc['maxSize']}")
        if not sc["minSize"] <= sc["desiredSize"] <= sc["maxSize"]:
            raise aerr("InvalidParameterException", ctx.op, f"desired capacity {sc['desiredSize']} can't be " +
                       ("greater than max size " + str(sc["maxSize"]) if sc["desiredSize"] > sc["maxSize"] else "lower than min size " + str(sc["minSize"])))
        if sc["desiredSize"] < ng["scalingConfig"]["desiredSize"]:
            _confirm_prod(ctx, rec["name"], f"reducir el nodegroup {ng['nodegroupName']} de {ng['scalingConfig']['desiredSize']} a {sc['desiredSize']} nodos")
        params = {}
        if o.get("labels"):
            lab = shorthand(o["labels"])
            ng["labels"].update(lab.get("addOrUpdateLabels") or {})
            for k in lab.get("removeLabels") or []:
                ng["labels"].pop(k, None)
            params["LabelsToAdd"] = json.dumps(lab.get("addOrUpdateLabels") or {})
        if sc != ng["scalingConfig"]:
            params.update({k: v for k, v in sc.items()})
        ng["scalingConfig"] = sc
        ng["modifiedAt"] = now_iso()
        u = _update(rec, "ConfigUpdate", params, "InProgress")
        _put_eks(ctx, rec)
        eks_sync_nodes(sess, rec)
        sess.store.audit(rec["name"], "aws.eks.update-nodegroup-config", ng["nodegroupName"], json.dumps(sc))
        return ctx.out({"update": u})
    if sub == "update-nodegroup-version":
        ng = _ng(ctx, rec, req(o, "nodegroup-name"))
        ctx.can_write("eks:UpdateNodegroupVersion", ng["nodegroupArn"])
        v = o.get("kubernetes-version") or rec["version"]
        if v not in EKS_VERSIONS:
            raise aerr("InvalidParameterException", ctx.op, f"Requested Nodegroup Kubernetes version {v} is not supported")
        if _minor(v) > _minor(rec["version"]):
            raise aerr("InvalidParameterException", ctx.op, f"Requested Nodegroup Kubernetes version {v} is greater than the cluster's version {rec['version']}. Upgrade the control plane first.")
        if _minor(v) < _minor(ng["version"]):
            raise aerr("InvalidParameterException", ctx.op, f"Requested Nodegroup Kubernetes version {v} is lower than current version {ng['version']}")
        if v == ng["version"] and not o.get("release-version") and not o.get("force"):
            raise aerr("InvalidParameterException", ctx.op, f"Nodegroup {ng['nodegroupName']} is already at version {v}; specify --release-version to roll a newer AMI")
        _confirm_prod(ctx, rec["name"], f"actualizar el nodegroup {ng['nodegroupName']} a {v} (rolling replace de nodos)")
        old = ng["version"]
        ng.update(version=v, releaseVersion=o.get("release-version") or f"{v}.3-20241121", modifiedAt=now_iso())
        # rolling update: los nodos se reemplazan (nombres nuevos)
        for n in [n for n in sess.store.list("Node", "", rec["name"]) if n["metadata"]["labels"].get("eks.amazonaws.com/nodegroup") == ng["nodegroupName"]]:
            _remove_node(sess, rec["name"], n["_name"])
        eks_sync_nodes(sess, rec)
        u = _update(rec, "VersionUpdate", {"Version": v, "ReleaseVersion": ng["releaseVersion"]}, "InProgress")
        _put_eks(ctx, rec)
        sess.store.audit(rec["name"], "aws.eks.update-nodegroup-version", ng["nodegroupName"], f"{old}->{v}")
        return ctx.out({"update": u})
    if sub == "create-nodegroup":
        ctx.can_write("eks:CreateNodegroup", rec["arn"])
        name = req(o, "nodegroup-name")
        if name in rec["nodegroups"]:
            raise aerr("ResourceInUseException", ctx.op, f"NodeGroup already exists with name {name} and cluster name {rec['name']}")
        req(o, "node-role")
        sc = shorthand(o.get("scaling-config") or "minSize=1,maxSize=2,desiredSize=1")
        it = o.get("instance-types") or ["m6i.large"]
        it = it if isinstance(it, list) else [it]
        ng = eks_nodegroup(rec["name"], rec["account"], rec["region"], rec["version"], name, int(sc.get("desiredSize", 1)), int(sc.get("minSize", 1)),
                           int(sc.get("maxSize", 2)), it[0], now_iso(), shorthand(o["labels"]) if o.get("labels") else {})
        ng["status"] = "ACTIVE"
        rec["nodegroups"][name] = ng
        _put_eks(ctx, rec)
        eks_sync_nodes(sess, rec)
        return ctx.out({"nodegroup": {**ng, "status": "CREATING"}})
    if sub == "delete-nodegroup":
        ng = _ng(ctx, rec, req(o, "nodegroup-name"))
        ctx.can_write("eks:DeleteNodegroup", ng["nodegroupArn"])
        if len(rec["nodegroups"]) == 1 and k8s.cluster_env(rec["name"]) == "prod":
            raise AwsError("\n(simulador) borrar el único nodegroup de un clúster de producción dejaría sin nodos a Apigee: bloqueado por política.", 254)
        _confirm_prod(ctx, rec["name"], f"borrar el nodegroup {ng['nodegroupName']}")
        del rec["nodegroups"][ng["nodegroupName"]]
        _put_eks(ctx, rec)
        eks_sync_nodes(sess, rec)
        return ctx.out({"nodegroup": {**ng, "status": "DELETING"}})
    if sub == "update-cluster-version":
        ctx.can_write("eks:UpdateClusterVersion", rec["arn"])
        v = req(o, "kubernetes-version")
        cur = rec["version"]
        if v not in EKS_VERSIONS:
            raise aerr("InvalidParameterException", ctx.op, f"unsupported Kubernetes version {v}")
        if _minor(v) <= _minor(cur):
            raise aerr("InvalidParameterException", ctx.op, f"Unsupported Kubernetes minor version update from {cur} to {v}")
        if _minor(v) - _minor(cur) > 1:
            raise aerr("InvalidParameterException", ctx.op, f"Unsupported Kubernetes minor version update from {cur} to {v}. You can only update one minor version at a time.")
        behind = [n for n, ng in rec["nodegroups"].items() if ng["version"] != cur]
        if behind:
            raise aerr("InvalidRequestException", ctx.op, f"Nodegroup(s) {', '.join(behind)} must be at the cluster's current version {cur} before updating the "
                       f"control plane to {v}. Run update-nodegroup-version first.")
        if k8s.cluster_env(rec["name"]) == "prod":
            pre = sess.store.get("cloud.eks", "eks-pre")
            warn = f"WARNING: actualizas {rec['name']} a {v} sin haberlo validado antes en eks-pre ({pre['version']})." if pre and _minor(pre["version"]) < _minor(v) else ""
        else:
            warn = ""
        _confirm_prod(ctx, rec["name"], f"actualizar el control plane de EKS {cur} -> {v}")
        rec["version"] = v
        rec["platformVersion"] = "eks.1"
        c_ = sess.store.get("Cluster", rec["name"]) or {}
        c_["version"] = EKS_KUBELET.get(v, f"v{v}.0-eks")
        sess.store.put("Cluster", rec["name"], c_)
        u = _update(rec, "VersionUpdate", {"Version": v, "PlatformVersion": "eks.1"}, "InProgress")
        _put_eks(ctx, rec)
        sess.store.audit(rec["name"], "aws.eks.update-cluster-version", rec["name"], f"{cur}->{v}")
        outdated = [a for a, d in rec["addons"].items() if a in ("kube-proxy", "coredns") and d["addonVersion"] not in EKS_ADDONS[a].get(v, [])]
        hint = (f"\nRecuerda: tras el control plane, actualiza los nodegroups (update-nodegroup-version) y los add-ons incompatibles: {', '.join(outdated)}"
                if outdated else "\nRecuerda actualizar después los nodegroups (update-nodegroup-version).")
        return Result(ctx.out({"update": u}), (warn + hint).strip(), 0)
    if sub == "update-cluster-config":
        ctx.can_write("eks:UpdateClusterConfig", rec["arn"])
        params = {}
        if o.get("resources-vpc-config"):
            vc = shorthand(o["resources-vpc-config"])
            for k in ("endpointPublicAccess", "endpointPrivateAccess"):
                if k in vc:
                    rec["resourcesVpcConfig"][k] = bool(vc[k])
                    params[k[0].upper() + k[1:]] = vc[k]
            if "publicAccessCidrs" in vc:
                cidrs = vc["publicAccessCidrs"] if isinstance(vc["publicAccessCidrs"], list) else [vc["publicAccessCidrs"]]
                rec["resourcesVpcConfig"]["publicAccessCidrs"] = cidrs
                params["PublicAccessCidrs"] = json.dumps(cidrs)
            if not rec["resourcesVpcConfig"]["endpointPublicAccess"] and not rec["resourcesVpcConfig"]["endpointPrivateAccess"]:
                raise aerr("InvalidParameterException", ctx.op, "Cluster must have either public or private access enabled")
        if o.get("logging"):
            lg = jparam(sess, o["logging"], "logging")
            for entry in lg.get("clusterLogging", []):
                types = entry.get("types", [])
                for grp in rec["logging"]["clusterLogging"]:
                    grp["types"] = [t for t in grp["types"] if t not in types]
                rec["logging"]["clusterLogging"] = [g for g in rec["logging"]["clusterLogging"] if g["types"]] + [{"types": types, "enabled": bool(entry.get("enabled"))}]
            params["ClusterLogging"] = json.dumps(lg.get("clusterLogging"))
        if o.get("access-config"):
            ac = shorthand(o["access-config"])
            mode = ac.get("authenticationMode")
            order = ["CONFIG_MAP", "API_AND_CONFIG_MAP", "API"]
            if mode and order.index(mode) < order.index(rec["accessConfig"]["authenticationMode"]):
                raise aerr("InvalidParameterException", ctx.op, f"Unsupported authentication mode update from {rec['accessConfig']['authenticationMode']} to {mode}")
            if mode:
                rec["accessConfig"]["authenticationMode"] = mode
                params["AuthenticationMode"] = mode
        if not params:
            raise aerr("InvalidParameterException", ctx.op, "No changes needed for the logging config provided")
        u = _update(rec, "EndpointAccessUpdate" if "EndpointPublicAccess" in params or "PublicAccessCidrs" in params else
                    "LoggingUpdate" if "ClusterLogging" in params else "AccessConfigUpdate", params, "InProgress")
        _put_eks(ctx, rec)
        return ctx.out({"update": u})
    if sub in ("create-addon", "update-addon"):
        name = req(o, "addon-name")
        ctx.can_write(f"eks:{op_name(sub)}", rec["arn"])
        if name not in EKS_ADDONS:
            raise aerr("InvalidParameterException", ctx.op, f"Addon {name} specified is not supported in {rec['version']} kubernetes version")
        compat = EKS_ADDONS[name].get(rec["version"], [])
        ver = o.get("addon-version") or (compat[0] if compat else None)
        if ver not in compat:
            raise aerr("InvalidParameterException", ctx.op, f"Addon version specified is not supported for cluster version {rec['version']} "
                       f"(compatibles: {', '.join(compat)}; mira 'aws eks describe-addon-versions --addon-name {name} --kubernetes-version {rec['version']}')")
        exists = name in rec["addons"]
        if sub == "create-addon" and exists:
            raise aerr("ResourceInUseException", ctx.op, f"Addon already exists.")
        if sub == "update-addon" and not exists:
            raise aerr("ResourceNotFoundException", ctx.op, f"No addon: {name} found in cluster: {rec['name']}")
        a = rec["addons"].get(name) or {"addonName": name, "clusterName": rec["name"], "createdAt": now_iso(), "health": {"issues": []},
                                        "addonArn": f"arn:aws:eks:{rec['region']}:{rec['account']}:addon/{rec['name']}/{name}/{sha(rec['name'] + name, 8)}",
                                        "configurationValues": ""}
        a.update(addonVersion=ver, status="ACTIVE", modifiedAt=now_iso())
        if o.get("service-account-role-arn"):
            a["serviceAccountRoleArn"] = o["service-account-role-arn"]
        if o.get("configuration-values"):
            a["configurationValues"] = read_value(sess, o["configuration-values"])
        rec["addons"][name] = a
        if name == "coredns":
            d = sess.store.get("Deployment", "coredns", "kube-system", rec["name"])
            if d:
                ctr = k8s.main_container(d)
                ctr["image"] = ctr["image"].rsplit(":", 1)[0] + ":" + ver
                sess.store.put("Deployment", "coredns", d, "kube-system", rec["name"])
                sess.touch(rec["name"])
        if sub == "update-addon":
            u = _update(rec, "AddonUpdate", {"AddonVersion": ver, "ResolveConflicts": o.get("resolve-conflicts", "NONE")}, "InProgress")
            _put_eks(ctx, rec)
            return ctx.out({"update": u})
        _put_eks(ctx, rec)
        return ctx.out({"addon": {**a, "status": "CREATING"}})
    if sub == "delete-addon":
        name = req(o, "addon-name")
        ctx.can_write("eks:DeleteAddon", rec["arn"])
        a = rec["addons"].pop(name, None)
        if not a:
            raise aerr("ResourceNotFoundException", ctx.op, f"No addon: {name} found in cluster: {rec['name']}")
        if name in ("vpc-cni", "coredns", "kube-proxy") and not o.get("preserve"):
            warn = f"WARNING: sin --preserve se borran también los recursos de {name} del clúster: la red/DNS de los pods dejaría de funcionar."
        else:
            warn = ""
        _put_eks(ctx, rec)
        return Result(ctx.out({"addon": {**a, "status": "DELETING"}}), warn, 0)
    if sub == "delete-cluster":
        ctx.can_write("eks:DeleteCluster", rec["arn"])
        if rec["name"] in EKS_CLUSTERS:
            raise AwsError(f"\n(simulador) {rec['name']} es un clúster gestionado por Terraform; bórralo desde el repositorio de IaC, no a mano.", 254)
        if rec["nodegroups"]:
            raise aerr("ResourceInUseException", ctx.op, f"Cluster has nodegroups attached")
        delete_cluster_objects(sess, rec["name"])
        return ctx.out({"cluster": {**eks_view(rec), "status": "DELETING"}})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


def delete_cluster_objects(sess, name):
    sess.store.delete("cloud.eks", name)
    sess.conn.execute("DELETE FROM cmd_resources WHERE user_id=? AND cluster=?", (sess.uid, name))
    st = sess.state
    if name in st.get("contexts", []):
        st["contexts"].remove(name)
        if st.get("current_context") == name:
            st["current_context"] = st["contexts"][0] if st["contexts"] else None
        write_kubeconfig(sess.wvfs(), sess.username, st)
    sess.save()


# ================================================================== eksctl
def _log(lines):
    t = ts_now()
    return "\n".join(f"{t} {ln}" for ln in lines)


@command("eksctl", help="CLI oficial para EKS: clústeres, nodegroups, upgrades, add-ons, OIDC e IRSA", area=A,
         usage="eksctl get clusters --region eu-west-1 | eksctl get nodegroup --cluster eks-dev | eksctl scale nodegroup --cluster eks-dev --name ng-default --nodes 3 | "
               "eksctl utils associate-iam-oidc-provider --cluster eks-pre --approve | eksctl create iamserviceaccount --cluster eks-dev --namespace apigee --name mi-sa --attach-policy-arn ARN --approve")
def eksctl(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("eksctl: command not found", 127)
    if not args or args[0] in ("-h", "--help", "help"):
        return ("The official CLI for Amazon EKS\n\nUsage: eksctl [command] [flags]\n\nCommands:\n"
                "  eksctl create          Create resource(s)  (cluster, nodegroup, iamserviceaccount, addon)\n"
                "  eksctl get             Get resource(s)     (clusters, nodegroup, iamserviceaccount, addon, iamidentitymapping)\n"
                "  eksctl scale           Scale resources(s)  (nodegroup)\n"
                "  eksctl upgrade         Upgrade resource(s) (cluster, nodegroup, addon)\n"
                "  eksctl delete          Delete resource(s)  (cluster, nodegroup, iamserviceaccount, addon)\n"
                "  eksctl utils           Various utils       (associate-iam-oidc-provider, describe-addon-versions, write-kubeconfig)\n"
                "  eksctl version         Output the version of eksctl")
    if args[0] == "version":
        return "0.187.0"
    pos, o = parse_args(args, SHORT)
    verb = pos[0]
    what = pos[1] if len(pos) > 1 else ""
    what = {"clusters": "cluster", "nodegroups": "nodegroup", "ng": "nodegroup", "addons": "addon", "iamserviceaccounts": "iamserviceaccount"}.get(what, what)
    ctx = Ctx(sess, o, "eks", "eksctl")
    ctx.op = "eksctl"
    cfgfile = None
    if o.get("config-file"):
        import yaml
        p = sess.path(o["config-file"])
        if not sess.vfs.isfile(p):
            raise Fail(f"Error: reading config file \"{o['config-file']}\": open {o['config-file']}: no such file or directory")
        try:
            cfgfile = yaml.safe_load(sess.vfs.read(p)) or {}
        except yaml.YAMLError as e:
            raise Fail(f"Error: loading config file \"{o['config-file']}\": {e}")
        if cfgfile.get("kind") != "ClusterConfig":
            raise Fail('Error: loading config file: kind must be "ClusterConfig"')
        md = cfgfile.get("metadata") or {}
        o.setdefault("name", md.get("name"))
        o.setdefault("cluster", md.get("name"))
        if md.get("region"):
            ctx.region = md["region"]
        o.setdefault("version", str(md.get("version", "")) or None)
    if o.get("region"):
        ctx.region = o["region"]
    fmt = o.get("output", "table")

    def emit(rows_hdr, rows, data):
        if fmt == "json":
            return json.dumps(data, indent=4)
        if fmt == "yaml":
            import yaml
            return yaml.safe_dump(data, sort_keys=False).rstrip()
        return table(rows_hdr, rows, "\t")

    def cluster_arg():
        n = o.get("cluster") or o.get("name") if verb in ("upgrade", "delete", "create") and what == "cluster" else o.get("cluster")
        if not n:
            raise Fail("Error: --cluster must be set")
        return _eks(ctx, n, "DescribeCluster")

    if verb == "get":
        if what == "cluster":
            regs = REGIONS if o.get("all-regions") else [ctx.region]
            data = [r for reg in regs for r in eks_all(ctx, reg)]
            if o.get("name"):
                data = [_eks(ctx, o["name"], "DescribeCluster")]
            if not data:
                return Result("", f"No clusters found", 0)
            return emit(["NAME", "REGION", "EKSCTL CREATED"], [[r["name"], r["region"], "False" if r["name"] in EKS_CLUSTERS else "True"] for r in data],
                        [{"Name": r["name"], "Region": r["region"], "Owned": "False" if r["name"] in EKS_CLUSTERS else "True"} for r in data])
        if what == "nodegroup":
            rec = cluster_arg()
            ngs = [ng for n, ng in rec["nodegroups"].items() if not o.get("name") or n == o["name"]]
            return emit(["CLUSTER", "NODEGROUP", "STATUS", "CREATED", "MIN SIZE", "MAX SIZE", "DESIRED CAPACITY", "INSTANCE TYPE", "IMAGE ID", "ASG NAME", "TYPE"],
                        [[rec["name"], ng["nodegroupName"], ng["status"], ng["createdAt"], ng["scalingConfig"]["minSize"], ng["scalingConfig"]["maxSize"],
                          ng["scalingConfig"]["desiredSize"], ng["instanceTypes"][0], ng["amiType"], f"eks-{ng['nodegroupName']}-{sha(rec['name'] + ng['nodegroupName'], 8)}",
                          "managed"] for ng in ngs],
                        [{"StackName": "", "Cluster": rec["name"], "Name": ng["nodegroupName"], "Status": ng["status"], "MaxSize": ng["scalingConfig"]["maxSize"],
                          "MinSize": ng["scalingConfig"]["minSize"], "DesiredCapacity": ng["scalingConfig"]["desiredSize"], "InstanceType": ng["instanceTypes"][0],
                          "Version": ng["version"], "NodeGroupType": "managed"} for ng in ngs])
        if what == "addon":
            rec = cluster_arg()
            rows = []
            for n, a in sorted(rec["addons"].items()):
                compat = EKS_ADDONS.get(n, {}).get(rec["version"], [])
                upd = compat[0] if compat and compat[0] != a["addonVersion"] else ""
                rows.append([n, a["addonVersion"], a["status"], 0, upd, a.get("serviceAccountRoleArn") or "", ""])
            return Result(emit(["NAME", "VERSION", "STATUS", "ISSUES", "UPDATE AVAILABLE", "IAMROLE", "CONFIGURATION VALUES"], rows,
                               [{"Name": r[0], "Version": r[1], "Status": r[2], "NewerVersion": r[4]} for r in rows]),
                          _log([f"[ℹ]  Kubernetes version \"{rec['version']}\" in use by cluster \"{rec['name']}\"", "[ℹ]  getting all addons"]), 0)
        if what == "iamserviceaccount":
            rec = cluster_arg()
            sas = [s for s in sess.store.list("ServiceAccount", None, rec["name"]) if s["metadata"].get("annotations", {}).get("eks.amazonaws.com/role-arn")]
            if o.get("namespace"):
                sas = [s for s in sas if s["_ns"] == o["namespace"]]
            return emit(["NAMESPACE", "NAME", "ROLE ARN"], [[s["_ns"], s["_name"], s["metadata"]["annotations"]["eks.amazonaws.com/role-arn"]] for s in sas],
                        [{"metadata": {"name": s["_name"], "namespace": s["_ns"]}, "status": {"roleARN": s["metadata"]["annotations"]["eks.amazonaws.com/role-arn"]}} for s in sas])
        if what == "iamidentitymapping":
            rec = cluster_arg()
            return emit(["ARN", "USERNAME", "GROUPS", "ACCOUNT"], [[e["principalArn"], e["username"], ",".join(e["kubernetesGroups"]), ""] for e in rec["accessEntries"]],
                        rec["accessEntries"])
        raise Fail(f"Error: unknown command \"{what}\" for \"eksctl get\"")
    if verb == "scale" and what == "nodegroup":
        rec = cluster_arg()
        name = o.get("name") or (pos[2] if len(pos) > 2 else None)
        if not name:
            raise Fail("Error: --name must be set")
        ng = rec["nodegroups"].get(name)
        if not ng:
            raise Fail(f"Error: failed to scale nodegroup for cluster \"{rec['name']}\", error: nodegroup {name} not found")
        if o.get("nodes") in (None, True):
            raise Fail("Error: at least one of minimum, maximum and desired nodes must be set")
        sc = dict(ng["scalingConfig"])
        sc["desiredSize"] = int(o["nodes"])
        if o.get("nodes-min"):
            sc["minSize"] = int(o["nodes-min"])
        if o.get("nodes-max"):
            sc["maxSize"] = int(o["nodes-max"])
        if not sc["minSize"] <= sc["desiredSize"] <= sc["maxSize"]:
            raise Fail(f"Error: failed to scale nodegroup for cluster \"{rec['name']}\", error: the desired nodes {sc['desiredSize']} is "
                       + (f"greater than current nodes-max {sc['maxSize']}" if sc["desiredSize"] > sc["maxSize"] else f"less than current nodes-min {sc['minSize']}"))
        ctx.op = "UpdateNodegroupConfig"
        ctx.can_write("eks:UpdateNodegroupConfig", ng["nodegroupArn"])
        if sc["desiredSize"] < ng["scalingConfig"]["desiredSize"]:
            _confirm_prod(ctx, rec["name"], f"reducir {name} a {sc['desiredSize']} nodos")
        ng["scalingConfig"] = sc
        _put_eks(ctx, rec)
        eks_sync_nodes(sess, rec)
        sess.store.audit(rec["name"], "eksctl.scale", name, str(sc["desiredSize"]))
        return _log([f"[ℹ]  scaling nodegroup \"{name}\" in cluster {rec['name']}", f"[ℹ]  initiated scaling of nodegroup",
                     f"[ℹ]  to see the status of the scaling run `eksctl get nodegroup --cluster {rec['name']} --region {rec['region']} --name {name}`"])
    if verb == "utils" and what == "associate-iam-oidc-provider":
        rec = cluster_arg()
        iss = f"oidc.eks.{rec['region']}.amazonaws.com/id/{rec['oidcId']}"
        if rec["oidcAssociated"]:
            return _log([f"[ℹ]  IAM Open ID Connect provider is already associated with cluster \"{rec['name']}\" in \"{rec['region']}\""])
        if not o.get("approve"):
            return _log([f"[ℹ]  (plan) would create IAM Open ID Connect provider for cluster \"{rec['name']}\" in \"{rec['region']}\"",
                         "[!]  no changes were applied, run again with '--approve' to apply the changes"])
        ctx.op = "CreateOpenIDConnectProvider"
        ctx.can_write("iam:CreateOpenIDConnectProvider", f"arn:aws:iam::{rec['account']}:oidc-provider/{iss}")
        ctx.add("oidc", {"Url": iss, "ClientIDList": ["sts.amazonaws.com"], "ThumbprintList": ["9e99a48a9960b14926bb7f3b02e22da2b0ab7280"], "CreateDate": now_iso()}, glob=True)
        rec["oidcAssociated"] = True
        _put_eks(ctx, rec)
        ctx.save()
        return _log([f"[ℹ]  will create IAM Open ID Connect provider for cluster \"{rec['name']}\" in \"{rec['region']}\"",
                     f"[✔]  created IAM Open ID Connect provider for cluster \"{rec['name']}\" in \"{rec['region']}\""])
    if verb == "utils" and what == "describe-addon-versions":
        rec = _eks(ctx, o["cluster"], "DescribeCluster") if o.get("cluster") else None
        kv = o.get("kubernetes-version") or (rec["version"] if rec else None)
        return svc_eks(ctx, "describe-addon-versions", {"kubernetes-version": kv, "addon-name": o.get("name")})
    if verb == "utils" and what == "write-kubeconfig":
        rec = cluster_arg()
        add_kube_context(ctx, rec)
        return _log([f"[✔]  saved kubeconfig as \"{sess.home}/.kube/config\""])
    if verb == "create" and what == "iamserviceaccount":
        rec = cluster_arg()
        ns, name = o.get("namespace", "default"), o.get("name")
        if not name:
            raise Fail("Error: --name must be set")
        pols = o.get("attach-policy-arn") or []
        pols = pols if isinstance(pols, list) else [pols]
        if not pols and not o.get("attach-role-arn"):
            raise Fail("Error: --attach-policy-arn or --attach-role-arn must be set")
        if not rec["oidcAssociated"]:
            raise Fail("Error: unable to create iamserviceaccount(s) without IAM OIDC provider enabled\n"
                       f"(pista: eksctl utils associate-iam-oidc-provider --cluster {rec['name']} --region {rec['region']} --approve)")
        existing = sess.store.get("ServiceAccount", name, ns, rec["name"])
        lines = [f"[ℹ]  1 iamserviceaccount ({ns}/{name}) was included (based on the include/exclude rules)"]
        if existing and not o.get("override-existing-serviceaccounts"):
            lines.append("[!]  serviceaccounts that exist in Kubernetes will be excluded, use --override-existing-serviceaccounts to override")
        if not o.get("approve"):
            return _log(lines + [f"[ℹ]  (plan) would create IAM role and service account \"{ns}/{name}\"",
                                 "[!]  no tasks were executed, run again with '--approve' to apply the changes"])
        ctx.op = "CreateRole"
        ctx.can_write("iam:CreateRole", f"arn:aws:iam::{rec['account']}:role/*")
        if not sess.store.get("Namespace", ns, "", rec["name"]):
            raise Fail(f"Error: namespaces \"{ns}\" not found")
        role_name = o.get("role-name") or f"eksctl-{rec['name']}-addon-iamserviceaccount-{ns}-{name}"[:64]
        iss = f"oidc.eks.{rec['region']}.amazonaws.com/id/{rec['oidcId']}"
        arn = f"arn:aws:iam::{rec['account']}:role/{role_name}"
        W = ctx.world()
        if not any(r["_acct"] == rec["account"] and r["RoleName"] == role_name for r in W["roles"]):
            ctx.add("roles", {"RoleName": role_name, "RoleId": "AROA" + sha(role_name, 17).upper(), "Path": "/", "Arn": arn, "CreateDate": now_iso(),
                              "MaxSessionDuration": 3600, "Description": f"IRSA {ns}/{name} ({rec['name']})", "InlinePolicies": {}, "AttachedPolicies": list(pols),
                              "AssumeRolePolicyDocument": {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Federated": f"arn:aws:iam::{rec['account']}:oidc-provider/{iss}"},
                                                                                                  "Action": "sts:AssumeRoleWithWebIdentity",
                                                                                                  "Condition": {"StringEquals": {f"{iss}:sub": f"system:serviceaccount:{ns}:{name}", f"{iss}:aud": "sts.amazonaws.com"}}}]}},
                    glob=True)
        if existing and not o.get("override-existing-serviceaccounts") and not o.get("role-only"):
            ctx.save()
            return _log(lines + [f"[ℹ]  created IAM role {role_name}", f"[!]  serviceaccount \"{ns}/{name}\" already exists: NOT annotated (usa --override-existing-serviceaccounts)"])
        if not o.get("role-only"):
            from ..k8s import meta
            sa = existing or {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta(name, ns, {"app.kubernetes.io/managed-by": "eksctl"})}
            sa["metadata"].setdefault("annotations", {})["eks.amazonaws.com/role-arn"] = arn
            sess.store.put("ServiceAccount", name, sa, ns, rec["name"])
        ctx.save()
        sess.store.audit(rec["name"], "eksctl.create.iamserviceaccount", f"{ns}/{name}", arn)
        return _log(lines + ["[ℹ]  1 task: { 2 sequential sub-tasks: { create IAM role for serviceaccount \"%s/%s\", create serviceaccount \"%s/%s\" } }" % (ns, name, ns, name),
                             f"[ℹ]  building iamserviceaccount stack \"eksctl-{rec['name']}-addon-iamserviceaccount-{ns}-{name}\"",
                             f"[ℹ]  deploying stack \"eksctl-{rec['name']}-addon-iamserviceaccount-{ns}-{name}\"",
                             f"[ℹ]  created serviceaccount \"{ns}/{name}\""])
    if verb == "delete" and what == "iamserviceaccount":
        rec = cluster_arg()
        ns, name = o.get("namespace", "default"), o.get("name")
        sa = sess.store.get("ServiceAccount", name or "", ns, rec["name"])
        if not sa:
            raise Fail(f"Error: no iamserviceaccount {ns}/{name} found")
        ctx.op = "DeleteRole"
        ctx.can_write("iam:DeleteRole", "*")
        arn = sa["metadata"].get("annotations", {}).get("eks.amazonaws.com/role-arn", "")
        W = ctx.world()
        W["roles"] = [r for r in W["roles"] if r["Arn"] != arn]
        ctx.dirty = True
        sess.store.delete("ServiceAccount", name, ns, rec["name"])
        ctx.save()
        return _log([f"[ℹ]  1 iamserviceaccount ({ns}/{name}) was included", f"[ℹ]  deleted serviceaccount \"{ns}/{name}\""])
    if verb == "create" and what == "nodegroup":
        rec = cluster_arg()
        name = o.get("name") or f"ng-{sha(now_iso(), 8)}"
        sub = {"nodegroup-name": name, "node-role": f"arn:aws:iam::{rec['account']}:role/eks-node-role",
               "scaling-config": f"minSize={o.get('nodes-min', o.get('nodes', 2))},maxSize={o.get('nodes-max', max(int(o.get('nodes', 2)), 2))},desiredSize={o.get('nodes', 2)}",
               "instance-types": [o.get("node-type", "m6i.large")], "cluster-name": rec["name"]}
        if cfgfile:
            for mng in cfgfile.get("managedNodeGroups") or []:
                if mng.get("name") and mng["name"] not in rec["nodegroups"]:
                    sub.update({"nodegroup-name": mng["name"], "instance-types": [mng.get("instanceType", "m6i.large")],
                                "scaling-config": f"minSize={mng.get('minSize', 1)},maxSize={mng.get('maxSize', 3)},desiredSize={mng.get('desiredCapacity', 2)}",
                                "labels": mng.get("labels")})
                    name = mng["name"]
                    break
        ctx.op = "CreateNodegroup"
        svc_eks(ctx, "create-nodegroup", sub)
        return _log([f"[ℹ]  nodegroup \"{name}\" will use \"\" [AmazonLinux2023/{rec['version']}]", f"[ℹ]  1 nodegroup ({name}) was included",
                     f"[ℹ]  building managed nodegroup stack \"eksctl-{rec['name']}-nodegroup-{name}\"", f"[ℹ]  waiting for the control plane to become ready",
                     f"[✔]  created 1 managed nodegroup(s) in cluster \"{rec['name']}\""])
    if verb == "delete" and what == "nodegroup":
        rec = cluster_arg()
        ctx.op = "DeleteNodegroup"
        name = o.get("name")
        if not name:
            raise Fail("Error: --name must be set")
        if name not in rec["nodegroups"]:
            raise Fail(f"Error: nodegroup {name} not found")
        svc_eks(ctx, "delete-nodegroup", {"cluster-name": rec["name"], "nodegroup-name": name})
        return _log([f"[ℹ]  1 nodegroup ({name}) was included", f"[ℹ]  will drain 1 nodegroup(s) in cluster \"{rec['name']}\"",
                     f"[✔]  drained all nodes: [{name}]", f"[✔]  deleted 1 nodegroup(s) from cluster \"{rec['name']}\""])
    if verb == "upgrade" and what == "cluster":
        rec = cluster_arg()
        cur = rec["version"]
        v = o.get("version") or f"1.{_minor(cur) + 1}"
        if v == cur:
            return _log([f"[ℹ]  no upgrade needed: cluster \"{rec['name']}\" control plane is already at version {cur}"])
        if not o.get("approve"):
            return _log([f"[ℹ]  (plan) would upgrade cluster \"{rec['name']}\" control plane from current version \"{cur}\" to \"{v}\"",
                         "[!]  no changes were applied, run again with '--approve' to apply the changes"])
        ctx.op = "UpdateClusterVersion"
        try:
            r = svc_eks(ctx, "update-cluster-version", {"name": rec["name"], "kubernetes-version": v})
        except AwsError as e:
            raise Fail("Error: " + e.msg.strip())
        return Result(_log([f"[ℹ]  will upgrade cluster \"{rec['name']}\" control plane from current version \"{cur}\" to \"{v}\"",
                            f"[✔]  cluster \"{rec['name']}\" control plane has been upgraded to version \"{v}\"",
                            "[ℹ]  you will need to follow the upgrade procedure for all of nodegroups and add-ons"]), r.err, 0)
    if verb == "upgrade" and what == "nodegroup":
        rec = cluster_arg()
        name = o.get("name")
        if not name:
            raise Fail("Error: --name must be set")
        ctx.op = "UpdateNodegroupVersion"
        try:
            svc_eks(ctx, "update-nodegroup-version", {"cluster-name": rec["name"], "nodegroup-name": name, "kubernetes-version": o.get("kubernetes-version")})
        except AwsError as e:
            raise Fail("Error: " + e.msg.strip())
        return _log([f"[ℹ]  setting ForceUpdateEnabled value to false", f"[ℹ]  updating nodegroup stack", f"[ℹ]  waiting for CloudFormation changeset",
                     f"[✔]  nodegroup \"{name}\" successfully upgraded to Kubernetes {o.get('kubernetes-version') or rec['version']}"])
    if verb in ("create", "update", "upgrade", "delete") and what == "addon":
        rec = cluster_arg()
        name = o.get("name")
        if not name:
            raise Fail("Error: --name must be set")
        ctx.op = {"create": "CreateAddon", "delete": "DeleteAddon"}.get(verb, "UpdateAddon")
        sub = {"create": "create-addon", "delete": "delete-addon"}.get(verb, "update-addon")
        ver = o.get("version")
        if ver == "latest":
            ver = None
        try:
            svc_eks(ctx, sub, {"cluster-name": rec["name"], "addon-name": name, "addon-version": ver, "service-account-role-arn": o.get("service-account-role-arn"),
                               "resolve-conflicts": "OVERWRITE" if o.get("force") else "NONE"})
        except AwsError as e:
            raise Fail("Error: " + e.msg.strip())
        return _log([f"[ℹ]  Kubernetes version \"{rec['version']}\" in use by cluster \"{rec['name']}\"",
                     f"[ℹ]  {'creating' if verb == 'create' else 'deleting' if verb == 'delete' else 'updating'} addon {name}",
                     f"[ℹ]  addon \"{name}\" {'active' if verb != 'delete' else 'deleted'}"])
    if verb == "create" and what == "cluster":
        name = o.get("name") or (pos[2] if len(pos) > 2 else None)
        if not name:
            raise Fail("Error: --name must be set")
        if not re.fullmatch(r"eks-[a-z0-9-]{2,30}", name):
            raise Fail("Error: (simulador) usa nombres eks-<algo> en minúsculas (p. ej. eks-sandbox)")
        if ctx.sess.store.get("cloud.eks", name):
            raise Fail(f"Error: creating CloudFormation stack \"eksctl-{name}-cluster\": AlreadyExistsException: Stack [eksctl-{name}-cluster] already exists")
        ctx.op = "CreateCluster"
        ctx.can_write("eks:CreateCluster", f"arn:aws:eks:{ctx.region}:{ctx.account}:cluster/{name}")
        v = str(o.get("version") or "1.30")
        if v not in EKS_VERSIONS:
            raise Fail(f"Error: invalid version, supported values: {', '.join(EKS_VERSIONS)}")
        nodes = int(o.get("nodes", 2))
        itype = o.get("node-type", "m6i.large")
        ngname = o.get("nodegroup-name", "ng-1")
        with_oidc = bool(o.get("with-oidc"))
        if cfgfile:
            mngs = cfgfile.get("managedNodeGroups") or []
            if mngs:
                ngname, nodes, itype = mngs[0].get("name", ngname), int(mngs[0].get("desiredCapacity", nodes)), mngs[0].get("instanceType", itype)
            with_oidc = with_oidc or bool((cfgfile.get("iam") or {}).get("withOIDC"))
        created = now_iso()
        rec = eks_cluster_record(name, ctx.account, ctx.region, v, nodes, created, oidc_associated=with_oidc)
        rec["tags"] = {"alpha.eksctl.io/cluster-name": name, "eksctl.cluster.k8s.io/v1alpha1/cluster-name": name, "managed-by": "eksctl"}
        ng = rec["nodegroups"].pop("ng-default")
        if not o.get("without-nodegroup"):
            rec["nodegroups"][ngname] = eks_nodegroup(name, ctx.account, ctx.region, v, ngname, nodes, max(1, nodes - 1), max(nodes, 4), itype, created)
        del ng
        sess.store.put("cloud.eks", name, rec)
        seed_eks_kube(sess.store, name, rec, created, apigee=False)
        k8s.reconcile(sess.store, name)
        if with_oidc:
            ctx.add("oidc", {"Url": f"oidc.eks.{ctx.region}.amazonaws.com/id/{rec['oidcId']}", "ClientIDList": ["sts.amazonaws.com"],
                             "ThumbprintList": ["9e99a48a9960b14926bb7f3b02e22da2b0ab7280"], "CreateDate": created}, glob=True)
        oc = rec["x-vpc-octet"]
        ctx.add("vpcs", {"VpcId": rec["resourcesVpcConfig"]["vpcId"], "CidrBlock": f"192.168.0.0/16", "State": "available", "IsDefault": False, "OwnerId": ctx.account,
                         "Tags": [{"Key": "Name", "Value": f"eksctl-{name}-cluster/VPC"}, {"Key": "alpha.eksctl.io/cluster-name", "Value": name}]})
        del oc
        add_kube_context(ctx, rec)
        ctx.save()
        sess.store.audit(name, "eksctl.create.cluster", name, v)
        return _log([f"[ℹ]  eksctl version 0.187.0", f"[ℹ]  using region {ctx.region}",
                     f"[ℹ]  setting availability zones to [{ctx.region}a {ctx.region}b {ctx.region}c]",
                     f"[ℹ]  nodegroup \"{ngname}\" will use \"\" [AmazonLinux2023/{v}]", f"[ℹ]  using Kubernetes version {v}",
                     f"[ℹ]  creating EKS cluster \"{name}\" in \"{ctx.region}\" region with managed nodes",
                     f"[ℹ]  building cluster stack \"eksctl-{name}-cluster\"", "[ℹ]  waiting for the control plane to become ready",
                     f"[✔]  saved kubeconfig as \"{sess.home}/.kube/config\"", f"[ℹ]  nodegroup \"{ngname}\" has {nodes} node(s)",
                     f"[✔]  EKS cluster \"{name}\" in \"{ctx.region}\" region is ready"])
    if verb == "delete" and what == "cluster":
        rec = cluster_arg()
        ctx.op = "DeleteCluster"
        ctx.can_write("eks:DeleteCluster", rec["arn"])
        if rec["name"] in EKS_CLUSTERS:
            raise Fail(f"Error: (simulador) {rec['name']} lo gestiona Terraform (no fue creado por eksctl); no se borra a mano.")
        delete_cluster_objects(sess, rec["name"])
        return _log([f"[ℹ]  deleting EKS cluster \"{rec['name']}\"", f"[ℹ]  will drain 0 unmanaged nodegroup(s) in cluster \"{rec['name']}\"",
                     f"[✔]  kubeconfig has been updated", f"[✔]  all cluster resources were deleted"])
    raise Fail(f"Error: unknown command \"{' '.join(pos[:2])}\" for \"eksctl\"\nRun 'eksctl --help' for usage.")


# ================================================================== IAM
def _policy_doc(ctx, arn):
    p = next((p for p in ctx.items("policies", glob=True) if p["Arn"] == arn), None)
    return p


def _principal(ctx, arn):
    for r in ctx.items("roles", glob=True):
        if r["Arn"] == arn or arn.endswith(":role/" + r["RoleName"]):
            return r
    for u in ctx.items("users", glob=True):
        if u["Arn"] == arn:
            return u
    if getattr(ctx, "role_arn", None) and arn in (ctx.arn, ctx.role_arn):
        return _principal(ctx, next(r["Arn"] for r in ctx.items("roles", glob=True) if r["RoleName"].startswith(f"AWSReservedSSO_{ctx.role}_")))
    return None


def _act_match(pattern, action):
    return fnmatch.fnmatchcase(action.lower(), pattern.lower())


def simulate(ctx, principal, action, resource="*"):
    allowed, denied, matched = False, False, []
    docs = [(_policy_doc(ctx, a) or {}).get("Document") and (a.split("/")[-1], _policy_doc(ctx, a)["Document"]) for a in principal.get("AttachedPolicies", [])]
    docs = [d for d in docs if d] + [(k, v) for k, v in (principal.get("InlinePolicies") or {}).items()]
    for name, doc in docs:
        for stt in doc.get("Statement", []):
            acts = stt.get("Action", [])
            acts = acts if isinstance(acts, list) else [acts]
            ress = stt.get("Resource", "*")
            ress = ress if isinstance(ress, list) else [ress]
            if any(_act_match(a, action) for a in acts) and any(fnmatch.fnmatchcase(resource, r) or r == "*" for r in ress):
                if stt.get("Effect") == "Deny":
                    denied = True
                else:
                    allowed = True
                matched.append({"SourcePolicyId": name, "SourcePolicyType": "IAM Policy", "StartPosition": {"Line": 1, "Column": 1}})
    return ("explicitDeny" if denied else "allowed" if allowed else "implicitDeny"), matched


def svc_iam(ctx, sub, o):
    W = ctx.world()
    roles = ctx.items("roles", glob=True)
    if sub == "list-roles":
        data = [r for r in roles if r["Path"].startswith(o.get("path-prefix") or "/")]
        return ctx.out({"Roles": [{k: v for k, v in r.items() if k not in ("AttachedPolicies", "InlinePolicies")} for r in data]})

    def role():
        n = req(o, "role-name")
        r = next((r for r in roles if r["RoleName"] == n), None)
        if not r:
            raise aerr("NoSuchEntity", ctx.op, f"The role with name {n} cannot be found.")
        return r
    if sub == "get-role":
        r = role()
        return ctx.out({"Role": {k: v for k, v in r.items() if k not in ("AttachedPolicies", "InlinePolicies")} | {"RoleLastUsed": {"LastUsedDate": ago_iso(3600), "Region": "eu-west-1"}}})
    if sub == "list-attached-role-policies":
        r = role()
        return ctx.out({"AttachedPolicies": [{"PolicyName": a.split("/")[-1], "PolicyArn": a} for a in r["AttachedPolicies"]]})
    if sub == "list-role-policies":
        return ctx.out({"PolicyNames": list(role()["InlinePolicies"])})
    if sub == "get-role-policy":
        r = role()
        n = req(o, "policy-name")
        if n not in r["InlinePolicies"]:
            raise aerr("NoSuchEntity", ctx.op, f"The role policy with name {n} cannot be found.")
        return ctx.out({"RoleName": r["RoleName"], "PolicyName": n, "PolicyDocument": r["InlinePolicies"][n]})
    if sub in ("attach-role-policy", "detach-role-policy"):
        r = role()
        arn = req(o, "policy-arn")
        ctx.can_write(f"iam:{op_name(sub)}", r["Arn"])
        if not _policy_doc(ctx, arn):
            raise aerr("NoSuchEntity", ctx.op, f"Policy {arn} does not exist or is not attachable.")
        if sub == "attach-role-policy":
            if arn not in r["AttachedPolicies"]:
                if len(r["AttachedPolicies"]) >= 10:
                    raise aerr("LimitExceeded", ctx.op, "Cannot exceed quota for PoliciesPerRole: 10")
                r["AttachedPolicies"].append(arn)
        else:
            if arn not in r["AttachedPolicies"]:
                raise aerr("NoSuchEntity", ctx.op, f"Policy {arn} was not found.")
            r["AttachedPolicies"].remove(arn)
        ctx.dirty = True
        return ""
    if sub == "put-role-policy":
        r = role()
        ctx.can_write("iam:PutRolePolicy", r["Arn"])
        r["InlinePolicies"][req(o, "policy-name")] = jparam(ctx.sess, req(o, "policy-document"), "policy-document")
        ctx.dirty = True
        return ""
    if sub == "create-role":
        n = req(o, "role-name")
        ctx.can_write("iam:CreateRole", f"arn:aws:iam::{ctx.account}:role/{n}")
        if any(r["RoleName"] == n for r in roles):
            raise aerr("EntityAlreadyExists", ctx.op, f"Role with name {n} already exists.")
        trust = jparam(ctx.sess, req(o, "assume-role-policy-document"), "assume-role-policy-document")
        if not isinstance(trust, dict) or not trust.get("Statement"):
            raise aerr("MalformedPolicyDocument", ctx.op, "Has prohibited field Resource" if "Resource" in json.dumps(trust) else "Syntax errors in policy.")
        path = o.get("path") or "/"
        r = ctx.add("roles", {"RoleName": n, "RoleId": "AROA" + sha(ctx.account + n, 17).upper(), "Path": path, "Arn": f"arn:aws:iam::{ctx.account}:role{path}{n}",
                              "CreateDate": now_iso(), "MaxSessionDuration": 3600, "Description": o.get("description") or "", "AssumeRolePolicyDocument": trust,
                              "AttachedPolicies": [], "InlinePolicies": {}}, glob=True)
        return ctx.out({"Role": {k: v for k, v in r.items() if k not in ("AttachedPolicies", "InlinePolicies")}})
    if sub == "update-assume-role-policy":
        r = role()
        ctx.can_write("iam:UpdateAssumeRolePolicy", r["Arn"])
        r["AssumeRolePolicyDocument"] = jparam(ctx.sess, req(o, "policy-document"), "policy-document")
        ctx.dirty = True
        return ""
    if sub == "delete-role":
        r = role()
        ctx.can_write("iam:DeleteRole", r["Arn"])
        if r["AttachedPolicies"]:
            raise aerr("DeleteConflict", ctx.op, "Cannot delete entity, must detach all policies first.")
        if r["RoleName"].startswith("AWSReservedSSO_"):
            raise aerr("UnmodifiableEntity", ctx.op, f"Cannot perform the operation on the protected role '{r['RoleName']}' - this role is only modifiable by AWS")
        W["roles"].remove(r)
        ctx.dirty = True
        return ""
    if sub == "list-policies":
        scope = o.get("scope", "All")
        data = [p for p in ctx.items("policies", glob=True) if scope == "All" or p["Scope"] == scope]
        if o.get("only-attached"):
            att = {a for r in roles for a in r["AttachedPolicies"]}
            data = [p for p in data if p["Arn"] in att]
        att_count = {}
        for r in roles:
            for a in r["AttachedPolicies"]:
                att_count[a] = att_count.get(a, 0) + 1
        return ctx.out({"Policies": [{k: v for k, v in p.items() if k not in ("Document", "Scope")} | {"AttachmentCount": att_count.get(p["Arn"], 0)} for p in data]})
    if sub in ("get-policy", "get-policy-version", "delete-policy", "list-entities-for-policy"):
        arn = req(o, "policy-arn")
        p = _policy_doc(ctx, arn)
        if not p:
            raise aerr("NoSuchEntity", ctx.op, f"Policy {arn} does not exist or is not attachable.")
        if sub == "get-policy":
            return ctx.out({"Policy": {k: v for k, v in p.items() if k not in ("Document", "Scope")}})
        if sub == "list-entities-for-policy":
            return ctx.out({"PolicyGroups": [], "PolicyUsers": [{"UserName": u["UserName"]} for u in ctx.items("users", glob=True) if arn in u["AttachedPolicies"]],
                            "PolicyRoles": [{"RoleName": r["RoleName"], "RoleId": r["RoleId"]} for r in roles if arn in r["AttachedPolicies"]]})
        if sub == "delete-policy":
            ctx.can_write("iam:DeletePolicy", arn)
            if p["Scope"] == "AWS":
                raise aerr("AccessDenied", ctx.op, "Cannot delete an AWS managed policy")
            if any(arn in r["AttachedPolicies"] for r in roles):
                raise aerr("DeleteConflict", ctx.op, "Cannot delete a policy attached to entities.")
            W["policies"].remove(p)
            ctx.dirty = True
            return ""
        vid = req(o, "version-id")
        if vid != p["DefaultVersionId"]:
            raise aerr("NoSuchEntity", ctx.op, f"Policy {arn} version {vid} does not exist or is not attachable.")
        return ctx.out({"PolicyVersion": {"Document": p["Document"], "VersionId": vid, "IsDefaultVersion": True, "CreateDate": p["CreateDate"]}})
    if sub == "create-policy":
        n = req(o, "policy-name")
        ctx.can_write("iam:CreatePolicy", f"arn:aws:iam::{ctx.account}:policy/{n}")
        doc = jparam(ctx.sess, req(o, "policy-document"), "policy-document")
        if not isinstance(doc, dict) or "Statement" not in doc:
            raise aerr("MalformedPolicyDocument", ctx.op, "Syntax errors in policy.")
        for stt in doc["Statement"]:
            if stt.get("Effect") not in ("Allow", "Deny"):
                raise aerr("MalformedPolicyDocument", ctx.op, "Policy statement must contain a valid Effect (Allow|Deny)")
        arn = f"arn:aws:iam::{ctx.account}:policy/{n}"
        if _policy_doc(ctx, arn):
            raise aerr("EntityAlreadyExists", ctx.op, f"A policy called {n} already exists. Duplicate names are not allowed.")
        p = ctx.add("policies", {"PolicyName": n, "Arn": arn, "Path": "/", "Scope": "Local", "DefaultVersionId": "v1", "CreateDate": now_iso(), "IsAttachable": True,
                                 "Document": doc}, glob=True)
        warn = "WARNING: la política concede Action \"*\" sobre Resource \"*\" (privilegio mínimo: acota acciones y recursos)." if '"*"' in json.dumps(doc.get("Statement")) else ""
        return Result(ctx.out({"Policy": {k: v for k, v in p.items() if k not in ("Document", "Scope")} | {"AttachmentCount": 0}}), warn, 0)
    if sub == "list-open-id-connect-providers":
        return ctx.out({"OpenIDConnectProviderList": [{"Arn": f"arn:aws:iam::{ctx.account}:oidc-provider/{p['Url']}"} for p in ctx.items("oidc", glob=True)]})
    if sub in ("get-open-id-connect-provider", "delete-open-id-connect-provider"):
        arn = req(o, "open-id-connect-provider-arn")
        p = next((p for p in ctx.items("oidc", glob=True) if arn.endswith("oidc-provider/" + p["Url"])), None)
        if not p:
            raise aerr("NoSuchEntity", ctx.op, f"OpenIDConnect Provider not found for arn {arn}")
        if sub == "get-open-id-connect-provider":
            return ctx.out({"Url": p["Url"], "ClientIDList": p["ClientIDList"], "ThumbprintList": p["ThumbprintList"], "CreateDate": p["CreateDate"], "Tags": []})
        ctx.can_write("iam:DeleteOpenIDConnectProvider", arn)
        W["oidc"].remove(p)
        for rec in ctx.sess.store.list("cloud.eks"):
            if rec["account"] == ctx.account and p["Url"].endswith(rec["oidcId"]):
                rec["oidcAssociated"] = False
                ctx.sess.store.put("cloud.eks", rec["name"], {k: v for k, v in rec.items() if k not in ("_name", "_ns")})
        ctx.dirty = True
        return Result("", "WARNING: los roles IRSA que confiaban en este proveedor dejarán de poder asumirse (AssumeRoleWithWebIdentity -> InvalidIdentityToken).", 0)
    if sub == "create-open-id-connect-provider":
        url = req(o, "url")
        if not url.startswith("https://"):
            raise aerr("InvalidInput", ctx.op, "Url must begin with https://")
        host = url[8:].rstrip("/")
        ctx.can_write("iam:CreateOpenIDConnectProvider", f"arn:aws:iam::{ctx.account}:oidc-provider/{host}")
        if any(p["Url"] == host for p in ctx.items("oidc", glob=True)):
            raise aerr("EntityAlreadyExists", ctx.op, f"Provider with url {url} already exists.")
        cl = o.get("client-id-list") or ["sts.amazonaws.com"]
        ctx.add("oidc", {"Url": host, "ClientIDList": cl if isinstance(cl, list) else [cl], "ThumbprintList": o.get("thumbprint-list") or ["9e99a48a9960b14926bb7f3b02e22da2b0ab7280"],
                         "CreateDate": now_iso()}, glob=True)
        for rec in ctx.sess.store.list("cloud.eks"):
            if rec["account"] == ctx.account and host.endswith(rec["oidcId"]):
                rec["oidcAssociated"] = True
                ctx.sess.store.put("cloud.eks", rec["name"], {k: v for k, v in rec.items() if k not in ("_name", "_ns")})
        return ctx.out({"OpenIDConnectProviderArn": f"arn:aws:iam::{ctx.account}:oidc-provider/{host}"})
    if sub == "list-users":
        return ctx.out({"Users": [{k: v for k, v in u.items() if k not in ("AttachedPolicies", "AccessKeys")} for u in ctx.items("users", glob=True)]})
    if sub in ("list-access-keys", "update-access-key", "delete-access-key", "list-attached-user-policies"):
        un = req(o, "user-name")
        u = next((u for u in ctx.items("users", glob=True) if u["UserName"] == un), None)
        if not u:
            raise aerr("NoSuchEntity", ctx.op, f"The user with name {un} cannot be found.")
        if sub == "list-access-keys":
            return ctx.out({"AccessKeyMetadata": u["AccessKeys"]})
        if sub == "list-attached-user-policies":
            return ctx.out({"AttachedPolicies": [{"PolicyName": a.split("/")[-1], "PolicyArn": a} for a in u["AttachedPolicies"]]})
        kid = req(o, "access-key-id")
        k = next((k for k in u["AccessKeys"] if k["AccessKeyId"] == kid), None)
        if not k:
            raise aerr("NoSuchEntity", ctx.op, f"The Access Key with id {kid} cannot be found.")
        ctx.can_write(f"iam:{op_name(sub)}", u["Arn"])
        if sub == "update-access-key":
            k["Status"] = req(o, "status")
        else:
            u["AccessKeys"].remove(k)
        ctx.dirty = True
        return ""
    if sub == "get-access-key-last-used":
        kid = req(o, "access-key-id")
        for u in ctx.items("users", glob=True):
            for k in u["AccessKeys"]:
                if k["AccessKeyId"] == kid:
                    return ctx.out({"UserName": u["UserName"], "AccessKeyLastUsed": {"LastUsedDate": ago_iso(86400 * 3), "ServiceName": "s3", "Region": "eu-west-1"}})
        raise aerr("NoSuchEntity", ctx.op, f"The Access Key with id {kid} cannot be found.")
    if sub == "list-account-aliases":
        return ctx.out({"AccountAliases": [AWS_ACCOUNTS[ctx.account]]})
    if sub == "generate-credential-report":
        return ctx.out({"State": "COMPLETE", "Description": "No report exists. Starting a new report generation task"})
    if sub == "get-credential-report":
        rows = ["user,arn,user_creation_time,password_enabled,mfa_active,access_key_1_active,access_key_1_last_rotated"]
        for u in ctx.items("users", glob=True):
            k = (u["AccessKeys"] or [{}])[0]
            rows.append(f"{u['UserName']},{u['Arn']},{u['CreateDate']},false,false,{str(k.get('Status') == 'Active').lower()},{k.get('CreateDate', 'N/A')}")
        return ctx.out({"Content": base64.b64encode("\n".join(rows).encode()).decode(), "ReportFormat": "text/csv", "GeneratedTime": now_iso()})
    if sub == "simulate-principal-policy":
        src = req(o, "policy-source-arn")
        p = _principal(ctx, src)
        if not p:
            raise aerr("NoSuchEntity", ctx.op, f"Could not find entity {src}")
        acts = req(o, "action-names")
        acts = acts if isinstance(acts, list) else [acts]
        ress = o.get("resource-arns") or ["*"]
        ress = ress if isinstance(ress, list) else [ress]
        res = []
        for a in acts:
            for r in ress:
                dec, m = simulate(ctx, p, a, r)
                res.append({"EvalActionName": a, "EvalResourceName": r, "EvalDecision": dec, "MatchedStatements": m, "MissingContextValues": []})
        return ctx.out({"EvaluationResults": res, "IsTruncated": False})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== EC2 / VPC
def _node_instances(ctx):
    out = []
    for rec in eks_all(ctx):
        for n in ctx.sess.store.list("Node", "", rec["name"]):
            lab = n["metadata"]["labels"]
            ng = lab.get("eks.amazonaws.com/nodegroup", "")
            ip = n["status"]["addresses"][0]["address"]
            out.append({"_acct": ctx.account, "_region": rec["region"], "InstanceId": f"i-0{sha(n['_name'], 16)}", "InstanceType": lab.get("node.kubernetes.io/instance-type"),
                        "State": {"Code": 16, "Name": "running"}, "PrivateIpAddress": ip, "PrivateDnsName": n["_name"], "PublicIpAddress": None,
                        "ImageId": lab.get("eks.amazonaws.com/nodegroup-image"), "LaunchTime": n["metadata"]["creationTimestamp"],
                        "Placement": {"AvailabilityZone": lab.get("topology.kubernetes.io/zone")}, "VpcId": rec["resourcesVpcConfig"]["vpcId"],
                        "SubnetId": rec["resourcesVpcConfig"]["subnetIds"]["abc".index(lab.get("topology.kubernetes.io/zone", "a")[-1])],
                        "SecurityGroups": [{"GroupName": "eks-cluster-sg-" + rec["name"], "GroupId": rec["resourcesVpcConfig"]["clusterSecurityGroupId"]}],
                        "MetadataOptions": {"HttpTokens": "required", "HttpPutResponseHopLimit": 2, "HttpEndpoint": "enabled"},
                        "IamInstanceProfile": {"Arn": f"arn:aws:iam::{ctx.account}:instance-profile/eks-{sha(rec['name'] + ng, 8)}"},
                        "Tags": [{"Key": "Name", "Value": f"{rec['name']}-{ng}-Node"}, {"Key": "eks:cluster-name", "Value": rec["name"]},
                                 {"Key": "eks:nodegroup-name", "Value": ng}, {"Key": "aws:autoscaling:groupName", "Value": f"eks-{ng}-{sha(rec['name'] + ng, 8)}"}],
                        "x-node": n["_name"], "x-cluster": rec["name"]})
    return out


def _ids(v):
    return v if isinstance(v, list) else [v] if v else []


def svc_ec2(ctx, sub, o):
    W = ctx.world()
    if sub == "describe-regions":
        return ctx.out({"Regions": [{"RegionName": r, "Endpoint": f"ec2.{r}.amazonaws.com", "OptInStatus": "opt-in-not-required"} for r in REGIONS]})
    if sub == "describe-availability-zones":
        return ctx.out({"AvailabilityZones": [{"ZoneName": f"{ctx.region}{z}", "State": "available", "RegionName": ctx.region, "ZoneId": f"{short_region(ctx.region)}-az{i + 1}",
                                               "ZoneType": "availability-zone"} for i, z in enumerate("abc")]})
    if sub == "describe-vpcs":
        data = ctx.items("vpcs")
        if o.get("vpc-ids"):
            ids = _ids(o["vpc-ids"])
            data = [v for v in data if v["VpcId"] in ids]
            missing = [i for i in ids if i not in {v["VpcId"] for v in data}]
            if missing:
                raise aerr("InvalidVpcID.NotFound", ctx.op, f"The vpc ID '{missing[0]}' does not exist")
        data = apply_filters(data, o.get("filters"), {"vpc-id": lambda x: [x["VpcId"]], "cidr": lambda x: [x["CidrBlock"]], "is-default": lambda x: [str(x["IsDefault"]).lower()]})
        return ctx.out({"Vpcs": data})
    if sub == "describe-subnets":
        data = ctx.items("subnets")
        if o.get("subnet-ids"):
            data = [s for s in data if s["SubnetId"] in _ids(o["subnet-ids"])]
        data = apply_filters(data, o.get("filters"), {"vpc-id": lambda x: [x["VpcId"]], "subnet-id": lambda x: [x["SubnetId"]],
                                                      "availability-zone": lambda x: [x["AvailabilityZone"]], "map-public-ip-on-launch": lambda x: [str(x["MapPublicIpOnLaunch"]).lower()]})
        return ctx.out({"Subnets": data})
    if sub == "describe-security-groups":
        data = ctx.items("sgs")
        if o.get("group-ids"):
            ids = _ids(o["group-ids"])
            data = [s for s in data if s["GroupId"] in ids]
            if not data:
                raise aerr("InvalidGroup.NotFound", ctx.op, f"The security group '{ids[0]}' does not exist")
        data = apply_filters(data, o.get("filters"), {"vpc-id": lambda x: [x["VpcId"]], "group-name": lambda x: [x["GroupName"]], "group-id": lambda x: [x["GroupId"]],
                                                      "ip-permission.cidr": lambda x: [r["CidrIp"] for p in x["IpPermissions"] for r in p.get("IpRanges", [])],
                                                      "ip-permission.from-port": lambda x: [str(p.get("FromPort")) for p in x["IpPermissions"]]})
        return ctx.out({"SecurityGroups": data})
    if sub in ("authorize-security-group-ingress", "revoke-security-group-ingress"):
        gid = req(o, "group-id")
        sg = next((s for s in ctx.items("sgs") if s["GroupId"] == gid), None)
        if not sg:
            raise aerr("InvalidGroup.NotFound", ctx.op, f"The security group '{gid}' does not exist")
        ctx.can_write(f"ec2:{op_name(sub)}", f"arn:aws:ec2:{ctx.region}:{ctx.account}:security-group/{gid}")
        if o.get("ip-permissions"):
            perms = jparam(ctx.sess, o["ip-permissions"], "ip-permissions")
            perms = perms if isinstance(perms, list) else [perms]
        else:
            port = str(req(o, "port"))
            a, _, b = port.partition("-")
            perms = [{"IpProtocol": o.get("protocol", "tcp"), "FromPort": int(a), "ToPort": int(b or a), "IpRanges": [{"CidrIp": req(o, "cidr")}]}]
        for p in perms:
            for rng in p.get("IpRanges", []):
                match = next((x for x in sg["IpPermissions"] if x.get("IpProtocol") == p.get("IpProtocol") and x.get("FromPort") == p.get("FromPort")
                              and x.get("ToPort") == p.get("ToPort")), None)
                exists = match and any(r["CidrIp"] == rng["CidrIp"] for r in match.get("IpRanges", []))
                if sub == "authorize-security-group-ingress":
                    if exists:
                        raise aerr("InvalidPermission.Duplicate", ctx.op, f"the specified rule \"peer: {rng['CidrIp']}, {p['IpProtocol'].upper()}, from port: {p['FromPort']}, to port: {p['ToPort']}, ALLOW\" already exists")
                    if match:
                        match["IpRanges"].append(rng)
                    else:
                        sg["IpPermissions"].append({"IpProtocol": p["IpProtocol"], "FromPort": p["FromPort"], "ToPort": p["ToPort"], "IpRanges": [rng], "UserIdGroupPairs": []})
                else:
                    if not exists:
                        raise aerr("InvalidPermission.NotFound", ctx.op, "The specified rule does not exist in this security group.")
                    match["IpRanges"] = [r for r in match["IpRanges"] if r["CidrIp"] != rng["CidrIp"]]
                    if not match["IpRanges"] and not match.get("UserIdGroupPairs"):
                        sg["IpPermissions"].remove(match)
        ctx.dirty = True
        warn = ""
        if sub == "authorize-security-group-ingress" and any(r["CidrIp"] == "0.0.0.0/0" and p.get("FromPort") in (22, 3389, 5432, 3306) for p in perms for r in p.get("IpRanges", [])):
            warn = "WARNING: estás abriendo un puerto de administración/BD a 0.0.0.0/0 (hardening: restringe a la VPN/oficina o usa SSM Session Manager)."
        return Result(ctx.out({"Return": True}) if sub.startswith("authorize") else ctx.out({"Return": True}), warn, 0)
    if sub in ("describe-instances", "terminate-instances", "stop-instances", "start-instances", "modify-instance-metadata-options", "reboot-instances"):
        data = ctx.items("instances") + _node_instances(ctx)
        ids = _ids(o.get("instance-ids") or o.get("instance-id"))
        if ids:
            sel = [i for i in data if i["InstanceId"] in ids]
            if len(sel) < len(ids):
                bad = next(i for i in ids if i not in {x["InstanceId"] for x in sel})
                raise aerr("InvalidInstanceID.NotFound" if bad.startswith("i-") else "InvalidInstanceID.Malformed", ctx.op, f"The instance ID '{bad}' does not exist")
            data = sel
        if sub == "describe-instances":
            data = apply_filters(data, o.get("filters"), {"instance-state-name": lambda x: [x["State"]["Name"]], "instance-id": lambda x: [x["InstanceId"]],
                                                          "private-dns-name": lambda x: [x["PrivateDnsName"]], "vpc-id": lambda x: [x.get("VpcId")],
                                                          "instance-type": lambda x: [x["InstanceType"]], "private-ip-address": lambda x: [x["PrivateIpAddress"]],
                                                          "availability-zone": lambda x: [x["Placement"]["AvailabilityZone"]]})
            return ctx.out({"Reservations": [{"ReservationId": "r-0" + sha(i["InstanceId"], 16), "OwnerId": ctx.account, "Instances": [i]} for i in data]})
        if not ids:
            raise usage_err("the following arguments are required: --instance-ids")
        ctx.can_write(f"ec2:{op_name(sub).replace('Instances', 'Instances')}", f"arn:aws:ec2:{ctx.region}:{ctx.account}:instance/{ids[0]}")
        res = []
        for i in data:
            prev = dict(i["State"])
            if i.get("x-node"):
                if sub == "modify-instance-metadata-options":
                    res.append({"InstanceId": i["InstanceId"], "InstanceMetadataOptions": i["MetadataOptions"]})
                    continue
                if sub in ("stop-instances",):
                    raise aerr("UnsupportedOperation", ctx.op, f"(simulador) {i['InstanceId']} pertenece al Auto Scaling group del nodegroup; no se para: "
                               "haz kubectl drain y escala el nodegroup, o termínala para que el ASG la reemplace")
                rec = ctx.sess.store.get("cloud.eks", i["x-cluster"])
                _confirm_prod(ctx, rec["name"], f"{sub} {i['InstanceId']} ({i['x-node']})")
                if sub == "terminate-instances":
                    _remove_node(ctx.sess, rec["name"], i["x-node"])
                    ctx.st.setdefault("gone_nodes", {}).setdefault(rec["name"], []).append(i["x-node"])  # la instancia nueva tendrá otra IP
                    eks_sync_nodes(ctx.sess, rec)  # el ASG lanza una instancia de reemplazo
                    res.append({"InstanceId": i["InstanceId"], "CurrentState": {"Code": 32, "Name": "shutting-down"}, "PreviousState": prev})
                else:
                    res.append({"InstanceId": i["InstanceId"], "CurrentState": prev, "PreviousState": prev})
                continue
            if sub == "modify-instance-metadata-options":
                if o.get("http-tokens"):
                    i["MetadataOptions"]["HttpTokens"] = o["http-tokens"]
                if o.get("http-endpoint"):
                    i["MetadataOptions"]["HttpEndpoint"] = o["http-endpoint"]
                res.append({"InstanceId": i["InstanceId"], "InstanceMetadataOptions": {**i["MetadataOptions"], "State": "pending"}})
                continue
            new = {"stop-instances": {"Code": 80, "Name": "stopped"}, "start-instances": {"Code": 16, "Name": "running"},
                   "terminate-instances": {"Code": 48, "Name": "terminated"}, "reboot-instances": prev}[sub]
            i["State"] = new
            res.append({"InstanceId": i["InstanceId"], "CurrentState": {"stop-instances": {"Code": 64, "Name": "stopping"}, "start-instances": {"Code": 0, "Name": "pending"}}.get(sub, new),
                        "PreviousState": prev})
        ctx.dirty = True
        key = {"stop-instances": "StoppingInstances", "start-instances": "StartingInstances", "terminate-instances": "TerminatingInstances",
               "modify-instance-metadata-options": None, "reboot-instances": None}[sub]
        if sub == "modify-instance-metadata-options":
            return ctx.out(res[0])
        return ctx.out({key: res}) if key else ""
    if sub == "describe-nat-gateways":
        return ctx.out({"NatGateways": apply_filters(ctx.items("natgws"), o.get("filters"), {"vpc-id": lambda x: [x["VpcId"]], "state": lambda x: [x["State"]]})})
    if sub == "describe-route-tables":
        rts = []
        for v in ctx.items("vpcs"):
            vid = v["VpcId"]
            nat = next((n for n in ctx.items("natgws") if n["VpcId"] == vid), None)
            rts.append({"RouteTableId": "rtb-0" + sha(vid + "pub", 16), "VpcId": vid, "Tags": [{"Key": "Name", "Value": tags_of(v).get("Name", vid) + "-public"}],
                        "Routes": [{"DestinationCidrBlock": v["CidrBlock"], "GatewayId": "local", "State": "active"},
                                   {"DestinationCidrBlock": "0.0.0.0/0", "GatewayId": "igw-0" + sha(vid, 16), "State": "active"}],
                        "Associations": [{"SubnetId": s["SubnetId"], "Main": False} for s in ctx.items("subnets") if s["VpcId"] == vid and s["MapPublicIpOnLaunch"]]})
            rts.append({"RouteTableId": "rtb-0" + sha(vid + "priv", 16), "VpcId": vid, "Tags": [{"Key": "Name", "Value": tags_of(v).get("Name", vid) + "-private"}],
                        "Routes": [{"DestinationCidrBlock": v["CidrBlock"], "GatewayId": "local", "State": "active"}] +
                                  ([{"DestinationCidrBlock": "0.0.0.0/0", "NatGatewayId": nat["NatGatewayId"], "State": "active"}] if nat else []) +
                                  [{"DestinationPrefixListId": "pl-6da54004", "GatewayId": "vpce-0" + sha(vid + "s3", 16), "State": "active"}],
                        "Associations": [{"SubnetId": s["SubnetId"], "Main": False} for s in ctx.items("subnets") if s["VpcId"] == vid and not s["MapPublicIpOnLaunch"]]})
        return ctx.out({"RouteTables": apply_filters(rts, o.get("filters"), {"vpc-id": lambda x: [x["VpcId"]],
                                                                             "association.subnet-id": lambda x: [a["SubnetId"] for a in x["Associations"]]})})
    if sub == "describe-internet-gateways":
        return ctx.out({"InternetGateways": [{"InternetGatewayId": "igw-0" + sha(v["VpcId"], 16), "Attachments": [{"State": "available", "VpcId": v["VpcId"]}], "OwnerId": ctx.account}
                                             for v in ctx.items("vpcs")]})
    if sub == "describe-vpc-endpoints":
        return ctx.out({"VpcEndpoints": [{"VpcEndpointId": "vpce-0" + sha(v["VpcId"] + s, 16), "VpcEndpointType": "Gateway" if s == "s3" else "Interface",
                                          "VpcId": v["VpcId"], "ServiceName": f"com.amazonaws.{ctx.region}.{s}", "State": "available"}
                                         for v in ctx.items("vpcs") for s in ("s3", "ecr.api", "ecr.dkr", "sts")]})
    if sub == "describe-network-interfaces":
        return ctx.out({"NetworkInterfaces": [{"NetworkInterfaceId": "eni-0" + sha(i["InstanceId"], 16), "PrivateIpAddress": i["PrivateIpAddress"], "Status": "in-use",
                                               "Attachment": {"InstanceId": i["InstanceId"]}, "VpcId": i.get("VpcId"), "SubnetId": i.get("SubnetId")}
                                              for i in _node_instances(ctx)]})
    if sub == "describe-volumes":
        return ctx.out({"Volumes": [{"VolumeId": "vol-0" + sha(i["InstanceId"], 16), "Size": 50, "VolumeType": "gp3", "State": "in-use", "Encrypted": True,
                                     "Attachments": [{"InstanceId": i["InstanceId"], "Device": "/dev/xvda", "State": "attached"}],
                                     "AvailabilityZone": i["Placement"]["AvailabilityZone"]} for i in _node_instances(ctx)]})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== ELBv2
def _target_health(ctx, tg):
    sess = ctx.sess
    out = []
    pods = [p for p in sess.store.list("Pod", tg.get("x-ns"), tg.get("x-cluster", "")) if p["metadata"]["labels"].get("app") == tg.get("x-app")]
    for p in pods:
        ready = k8s.pod_is_ready(p)
        node = sess.store.get("Node", p["spec"].get("nodeName") or "", "", tg["x-cluster"])
        zone = (node or {}).get("metadata", {}).get("labels", {}).get("topology.kubernetes.io/zone", ctx.region + "a")
        h = {"State": "healthy"} if ready else {"State": "unhealthy", "Reason": "Target.FailedHealthChecks", "Description": "Health checks failed"}
        out.append({"Target": {"Id": p["status"].get("podIP") or "10.0.0.1", "Port": tg["Port"], "AvailabilityZone": zone}, "HealthCheckPort": str(tg["Port"]),
                    "TargetHealth": h})
    return out


def svc_elbv2(ctx, sub, o):
    if sub == "describe-load-balancers":
        data = ctx.items("lbs")
        if o.get("names"):
            names = _ids(o["names"])
            data = [lb for lb in data if lb["LoadBalancerName"] in names]
            if not data:
                raise aerr("LoadBalancerNotFound", ctx.op, f"Load balancers '[{', '.join(names)}]' not found")
        if o.get("load-balancer-arns"):
            data = [lb for lb in data if lb["LoadBalancerArn"] in _ids(o["load-balancer-arns"])]
        return ctx.out({"LoadBalancers": data})
    if sub == "describe-target-groups":
        data = ctx.items("tgs")
        if o.get("load-balancer-arn"):
            data = [t for t in data if o["load-balancer-arn"] in t["LoadBalancerArns"]]
        if o.get("names"):
            data = [t for t in data if t["TargetGroupName"] in _ids(o["names"])]
        if o.get("target-group-arns"):
            data = [t for t in data if t["TargetGroupArn"] in _ids(o["target-group-arns"])]
        return ctx.out({"TargetGroups": data})
    if sub == "describe-target-health":
        arn = req(o, "target-group-arn")
        tg = next((t for t in ctx.items("tgs") if t["TargetGroupArn"] == arn), None)
        if not tg:
            raise aerr("TargetGroupNotFound", ctx.op, f"Target groups '{arn}' not found")
        return ctx.out({"TargetHealthDescriptions": _target_health(ctx, tg)})
    if sub == "describe-listeners":
        arn = o.get("load-balancer-arn")
        data = [li for li in ctx.items("listeners") if not arn or li["LoadBalancerArn"] == arn]
        return ctx.out({"Listeners": data})
    if sub == "modify-listener":
        arn = req(o, "listener-arn")
        li = next((x for x in ctx.items("listeners") if x["ListenerArn"] == arn), None)
        if not li:
            raise aerr("ListenerNotFound", ctx.op, "One or more listeners not found")
        ctx.can_write("elasticloadbalancing:ModifyListener", arn)
        if o.get("certificates"):
            cert = shorthand(o["certificates"])
            cert = cert[0] if isinstance(cert, list) else cert
            carn = cert.get("CertificateArn")
            c_ = next((c_ for c_ in ctx.items("certs") if c_["CertificateArn"] == carn), None)
            if not c_ or c_["Status"] != "ISSUED":
                raise aerr("CertificateNotFound", ctx.op, f"Certificate '{carn}' not found" if not c_ else f"Certificate '{carn}' is not ISSUED")
            for old in ctx.items("certs"):
                if li["LoadBalancerArn"] in old["InUseBy"]:
                    old["InUseBy"].remove(li["LoadBalancerArn"])
            c_["InUseBy"].append(li["LoadBalancerArn"])
            li["Certificates"] = [{"CertificateArn": carn}]
        if o.get("ssl-policy"):
            li["SslPolicy"] = o["ssl-policy"]
        ctx.dirty = True
        return ctx.out({"Listeners": [li]})
    if sub == "describe-tags":
        return ctx.out({"TagDescriptions": [{"ResourceArn": a, "Tags": [{"Key": "elbv2.k8s.aws/cluster", "Value": next((lb["x-cluster"] for lb in ctx.items("lbs") if lb["LoadBalancerArn"] == a), "")},
                                                                       {"Key": "service.k8s.aws/stack", "Value": "apigee/apigee-ingressgateway"}]}
                                            for a in _ids(o.get("resource-arns"))]})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== Route 53
def _fqdn(n):
    n = n.strip()
    return n if n.endswith(".") else n + "."


def _zone(ctx, zid):
    zid = zid if zid.startswith("/hostedzone/") else "/hostedzone/" + zid
    z = next((z for z in ctx.items("zones", glob=True) if z["Id"] == zid), None)
    if not z:
        raise aerr("NoSuchHostedZone", ctx.op, f"No hosted zone found with ID: {zid.split('/')[-1]}")
    return z


def svc_route53(ctx, sub, o):
    W = ctx.world()
    if sub in ("list-hosted-zones", "list-hosted-zones-by-name"):
        zones = ctx.items("zones", glob=True)
        if o.get("dns-name"):
            zones = [z for z in zones if z["Name"] >= _fqdn(o["dns-name"])]
        res = [{**z, "ResourceRecordSetCount": sum(1 for r in W["records"] if r["x-zone"] == z["Id"])} for z in zones]
        return ctx.out({"HostedZones": res, "IsTruncated": False, "MaxItems": "100"})
    if sub == "get-hosted-zone":
        z = _zone(ctx, req(o, "id"))
        ns = next((r for r in W["records"] if r["x-zone"] == z["Id"] and r["Type"] == "NS" and r["Name"] == z["Name"]), None)
        return ctx.out({"HostedZone": z, "DelegationSet": {"NameServers": [v["Value"].rstrip(".") for v in (ns or {}).get("ResourceRecords", [])]}})
    if sub == "list-resource-record-sets":
        z = _zone(ctx, req(o, "hosted-zone-id"))
        recs = sorted([r for r in W["records"] if r["x-zone"] == z["Id"]], key=lambda r: (r["Name"][::-1], r["Type"]))
        if o.get("start-record-name"):
            recs = [r for r in recs if r["Name"] == _fqdn(o["start-record-name"])] or recs
        return ctx.out({"ResourceRecordSets": recs, "IsTruncated": False, "MaxItems": "300"})
    if sub == "change-resource-record-sets":
        z = _zone(ctx, req(o, "hosted-zone-id"))
        batch = jparam(ctx.sess, req(o, "change-batch"), "change-batch")
        ctx.can_write("route53:ChangeResourceRecordSets", f"arn:aws:route53:::hostedzone/{z['Id'].split('/')[-1]}")
        errors = []
        changes = batch.get("Changes") or []
        if not changes:
            raise aerr("InvalidInput", ctx.op, "1 validation error detected: Value null at 'changeBatch.changes' failed to satisfy constraint: Member must not be null")
        work = [dict(r) for r in W["records"]]
        for ch in changes:
            act, rr = ch.get("Action"), dict(ch.get("ResourceRecordSet") or {})
            if act not in ("CREATE", "DELETE", "UPSERT"):
                raise aerr("InvalidInput", ctx.op, f"Invalid request: Expected Action CREATE, DELETE or UPSERT, got {act}")
            rr["Name"] = _fqdn(rr.get("Name", ""))
            typ = rr.get("Type")
            if not (rr["Name"] == z["Name"] or rr["Name"].endswith("." + z["Name"])):
                errors.append(f"RRSet with DNS name {rr['Name']} is not permitted in zone {z['Name']}")
                continue
            if typ == "CNAME" and rr["Name"] == z["Name"]:
                errors.append(f"RRSet of type CNAME with DNS name {rr['Name']} is not permitted at apex in zone {z['Name']}")
                continue
            if "AliasTarget" not in rr and act != "DELETE" and not rr.get("ResourceRecords"):
                errors.append(f"Invalid Resource Record: FATAL problem: ResourceRecords must not be empty for {rr['Name']}")
                continue
            same = [r for r in work if r["x-zone"] == z["Id"] and r["Name"] == rr["Name"] and r["Type"] == typ and r.get("SetIdentifier") == rr.get("SetIdentifier")]
            cname_clash = [r for r in work if r["x-zone"] == z["Id"] and r["Name"] == rr["Name"] and (r["Type"] == "CNAME") != (typ == "CNAME")]
            if act == "CREATE" and same:
                errors.append(f"Tried to create resource record set [name='{rr['Name']}', type='{typ}'] but it already exists")
                continue
            if act in ("CREATE", "UPSERT") and cname_clash:
                errors.append(f"RRSet of type {typ} with DNS name {rr['Name']} is not permitted because a conflicting RRSet of type "
                              f"{'CNAME' if typ != 'CNAME' else cname_clash[0]['Type']} with the same DNS name already exists in zone {z['Name']}.")
                continue
            if act == "DELETE":
                if not same:
                    errors.append(f"Tried to delete resource record set [name='{rr['Name']}', type='{typ}'] but it was not found")
                    continue
                cur = {k: v for k, v in same[0].items() if k != "x-zone"}
                if rr.get("ResourceRecords") and cur.get("ResourceRecords") != rr.get("ResourceRecords") or rr.get("TTL") and rr.get("TTL") != cur.get("TTL"):
                    errors.append(f"Tried to delete resource record set [name='{rr['Name']}', type='{typ}'] but the values provided do not match the current values")
                    continue
                work.remove(same[0])
            else:
                for s_ in same:
                    work.remove(s_)
                work.append({"x-zone": z["Id"], **rr})
        if errors:
            raise aerr("InvalidChangeBatch", ctx.op, "[" + ", ".join(errors) + "]")
        W["records"] = work
        ctx.dirty = True
        cid = "C0" + sha(now_iso() + json.dumps(changes), 12).upper()
        ctx.st.setdefault("r53_changes", {})[cid] = now_iso()
        return ctx.out({"ChangeInfo": {"Id": f"/change/{cid}", "Status": "PENDING", "SubmittedAt": now_iso(), "Comment": batch.get("Comment", "")}})
    if sub == "get-change":
        cid = req(o, "id").split("/")[-1]
        if cid not in ctx.st.get("r53_changes", {}):
            raise aerr("NoSuchChange", ctx.op, f"Could not find resource with ID: {cid}")
        return ctx.out({"ChangeInfo": {"Id": f"/change/{cid}", "Status": "INSYNC", "SubmittedAt": ctx.st["r53_changes"][cid]}})
    if sub == "test-dns-answer":
        z = _zone(ctx, req(o, "hosted-zone-id"))
        name, typ = _fqdn(req(o, "record-name")), req(o, "record-type")
        recs = [r for r in W["records"] if r["x-zone"] == z["Id"] and r["Name"] == name and r["Type"] == typ]
        data = []
        for r in recs:
            if "AliasTarget" in r:
                data.append(f"{20 + len(name) % 200}.{len(z['Name'])}.{int(sha(name, 2), 16)}.{10 + len(data)}")
            else:
                data += [v["Value"] for v in r["ResourceRecords"]]
        return ctx.out({"Nameserver": "ns-1536.awsdns-00.co.uk", "RecordName": name, "RecordType": typ, "RecordData": data[:1] if recs and recs[0].get("Region") else data,
                        "ResponseCode": "NOERROR" if recs else "NXDOMAIN", "Protocol": "UDP"})
    if sub == "list-health-checks":
        return ctx.out({"HealthChecks": [{"Id": det_uuid("hc" + r), "HealthCheckConfig": {"Type": "HTTPS", "FullyQualifiedDomainName": f"api-{short_region(r)}.tienda.example.com",
                                                                                          "ResourcePath": "/v1/health", "Port": 443, "RequestInterval": 30, "FailureThreshold": 3}}
                                         for r in sorted({x[1] for x in EKS_CLUSTERS.values() if x[0] == AWS_PROD})] if ctx.account == AWS_PROD else [], "IsTruncated": False})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== ACM
def _cert_refresh(ctx, c_):
    """Un certificado PENDING_VALIDATION pasa a ISSUED cuando existe el CNAME de validación en Route 53."""
    if c_["Status"] != "PENDING_VALIDATION":
        return
    names = {r["Name"] for r in ctx.world()["records"] if r["Type"] == "CNAME"}
    if all(d.get("ResourceRecord", {}).get("Name") in names for d in c_["DomainValidationOptions"]):
        c_["Status"] = "ISSUED"
        c_["NotBefore"] = now_iso()
        c_["NotAfter"] = ago_iso(-395 * 86400)
        for d in c_["DomainValidationOptions"]:
            d["ValidationStatus"] = "SUCCESS"
        ctx.dirty = True


def _days_left(c_):
    return int((parse_ts(c_["NotAfter"]) - now()).total_seconds() // 86400) if c_.get("NotAfter") else None


def svc_acm(ctx, sub, o):
    W = ctx.world()
    certs = ctx.items("certs")
    for c_ in certs:
        _cert_refresh(ctx, c_)
    if sub == "list-certificates":
        st = _ids(o.get("certificate-statuses"))
        data = [c_ for c_ in certs if not st or c_["Status"] in st]
        return ctx.out({"CertificateSummaryList": [{"CertificateArn": c_["CertificateArn"], "DomainName": c_["DomainName"], "SubjectAlternativeNameSummaries": c_["SubjectAlternativeNames"],
                                                    "Status": c_["Status"], "Type": c_["Type"], "InUse": bool(c_["InUseBy"]), "NotAfter": c_.get("NotAfter"),
                                                    "RenewalEligibility": c_["RenewalEligibility"]} for c_ in data]})

    def cert():
        arn = req(o, "certificate-arn")
        c_ = next((c_ for c_ in certs if c_["CertificateArn"] == arn), None)
        if not c_:
            raise aerr("ResourceNotFoundException", ctx.op, f"Could not find certificate {arn}.")
        return c_
    if sub == "describe-certificate":
        c_ = cert()
        d = dict(c_)
        if c_["Type"] == "IMPORTED":
            d["ImportedAt"] = c_.get("NotBefore")
        res = Result(ctx.out({"Certificate": d}), "", 0)
        days = _days_left(c_)
        if days is not None and days < 30:
            res.err = f"WARNING: el certificado caduca en {days} días" + (" y es IMPORTED: ACM no lo renueva solo (reimporta o pide uno AMAZON_ISSUED con validación DNS)." if c_["Type"] == "IMPORTED" else ".")
        return res
    if sub == "get-certificate":
        c_ = cert()
        if c_["Status"] != "ISSUED":
            raise aerr("RequestInProgressException", ctx.op, f"Certificate arn {c_['CertificateArn']} is still pending validation")
        return ctx.out({"Certificate": "-----BEGIN CERTIFICATE-----\nMIIF" + sha(c_["CertificateArn"], 40) + "\n...\n-----END CERTIFICATE-----",
                        "CertificateChain": "-----BEGIN CERTIFICATE-----\nMIIE" + sha("chain", 40) + "\n...\n-----END CERTIFICATE-----"})
    if sub == "request-certificate":
        dom = req(o, "domain-name")
        ctx.can_write("acm:RequestCertificate", "*")
        sans = [dom] + [s for s in _ids(o.get("subject-alternative-names")) if s != dom]
        if (o.get("validation-method") or "EMAIL") != "DNS":
            warn = "WARNING: validación por EMAIL: nadie la aprobará en el simulador. Usa --validation-method DNS."
        else:
            warn = ""
        arn = f"arn:aws:acm:{ctx.region}:{ctx.account}:certificate/{det_uuid(dom + now_iso())}"
        ctx.add("certs", {"CertificateArn": arn, "DomainName": dom, "SubjectAlternativeNames": sans, "Status": "PENDING_VALIDATION", "Type": "AMAZON_ISSUED",
                          "KeyAlgorithm": o.get("key-algorithm", "RSA_2048").replace("_", "-"), "RenewalEligibility": "INELIGIBLE", "CreatedAt": now_iso(),
                          "InUseBy": [], "Issuer": "Amazon",
                          "DomainValidationOptions": [{"DomainName": s, "ValidationMethod": o.get("validation-method") or "EMAIL", "ValidationStatus": "PENDING_VALIDATION",
                                                       "ResourceRecord": {"Name": f"_{sha(s + arn, 32)}.{s.lstrip('*.')}.", "Type": "CNAME",
                                                                          "Value": f"_{sha(s + arn + 'v', 32)}.mhbtsbpdnt.acm-validations.aws."}} for s in sans]})
        return Result(ctx.out({"CertificateArn": arn}), warn, 0)
    if sub == "delete-certificate":
        c_ = cert()
        ctx.can_write("acm:DeleteCertificate", c_["CertificateArn"])
        if c_["InUseBy"]:
            raise aerr("ResourceInUseException", ctx.op, f"Certificate {c_['CertificateArn']} in use by {', '.join(c_['InUseBy'])}")
        W["certs"].remove(c_)
        ctx.dirty = True
        return ""
    if sub == "import-certificate":
        ctx.can_write("acm:ImportCertificate", "*")
        body = read_value(ctx.sess, req(o, "certificate"))
        read_value(ctx.sess, req(o, "private-key"))
        if "BEGIN CERTIFICATE" not in str(body):
            raise aerr("ValidationException", ctx.op, "The certificate field contains more than one certificate or is not a valid PEM.")
        if o.get("certificate-arn"):
            c_ = cert()
            c_.update(NotBefore=now_iso(), NotAfter=ago_iso(-365 * 86400), Status="ISSUED")
            ctx.dirty = True
            return ctx.out({"CertificateArn": c_["CertificateArn"]})
        arn = f"arn:aws:acm:{ctx.region}:{ctx.account}:certificate/{det_uuid('imp' + now_iso())}"
        ctx.add("certs", {"CertificateArn": arn, "DomainName": "*.tienda.example.com", "SubjectAlternativeNames": ["*.tienda.example.com"], "Status": "ISSUED",
                          "Type": "IMPORTED", "KeyAlgorithm": "RSA-2048", "RenewalEligibility": "INELIGIBLE", "NotBefore": now_iso(), "NotAfter": ago_iso(-365 * 86400),
                          "InUseBy": [], "DomainValidationOptions": [], "Issuer": "Sectigo RSA Domain Validation Secure Server CA"})
        return ctx.out({"CertificateArn": arn})
    if sub == "renew-certificate":
        c_ = cert()
        if c_["Type"] == "IMPORTED":
            raise aerr("ValidationException", ctx.op, "Certificate is not eligible for renewal (IMPORTED).")
        return ""
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== CloudWatch / Logs / Synthetics
def _canary_eval(ctx, can):
    """Resultado del canario: depende del clúster (pods del ingress listos) y del certificado TLS de su región."""
    rec = ctx.sess.store.get("cloud.eks", can.get("x-cluster", ""))
    if can["Status"]["State"] == "STOPPED":
        return "STOPPED", "Canary stopped"
    ready = 0
    if rec:
        ready = sum(1 for p in ctx.sess.store.list("Pod", "apigee", rec["name"]) if p["metadata"]["labels"].get("app") == "apigee-ingressgateway" and k8s.pod_is_ready(p))
        rt = sum(1 for p in ctx.sess.store.list("Pod", "apigee", rec["name"]) if p["metadata"]["labels"].get("app") == "apigee-runtime" and k8s.pod_is_ready(p))
    else:
        rt = 0
    cert = next((c_ for c_ in ctx.world()["certs"] if c_["_acct"] == can["_acct"] and c_["_region"] == can["_region"] and c_["InUseBy"]), None)
    if ready == 0:
        return "FAILED", f"Navigation failed: net::ERR_CONNECTION_REFUSED at {can['x-url']} (el NLB no tiene targets sanos)"
    if rt == 0:
        return "FAILED", f"Request failed with status 503 for {can['x-url']} (apigee-runtime sin réplicas listas)"
    if cert and (_days_left(cert) or 999) < 14:
        return "FAILED", f"Certificate check failed: certificate for {can['x-url'].split('/')[2]} expires in {_days_left(cert)} days (< 14)"
    return "PASSED", "Run succeeded"


def _alarm_eval(ctx, al):
    """Algunas alarmas se recalculan a partir del estado real del mundo."""
    name = al["AlarmName"]
    if name.startswith("canary-"):
        can = next((c_ for c_ in ctx.world()["canaries"] if c_["Name"] == name[len("canary-"):] and c_["_acct"] == al["_acct"]), None)
        if can:
            st, why = _canary_eval(ctx, can)
            al["StateValue"] = "ALARM" if st == "FAILED" else "OK"
            al["StateReason"] = f"Threshold Crossed: 1 datapoint [0.0] was less than the threshold (90.0). {why}" if st == "FAILED" else "Threshold Crossed: 1 datapoint [100.0] was not less than the threshold (90.0)."
    elif name.endswith("unhealthy-targets"):
        tg = next((t for t in ctx.world()["tgs"] if t.get("x-cluster") == "eks-prod"), None)
        if tg:
            bad = sum(1 for t in _target_health(ctx, tg) if t["TargetHealth"]["State"] != "healthy")
            total = len(_target_health(ctx, tg))
            bad = bad if total else 1
            al["StateValue"] = "ALARM" if bad else "OK"
            al["StateReason"] = f"Threshold Crossed: 3 datapoints [{float(bad)}, {float(bad)}, {float(bad)}] were {'' if bad else 'not '}greater than the threshold (0.0)."
    elif name == "rds-tienda-prod-free-storage-low":
        db = next((d for d in ctx.world()["rds"] if d["DBInstanceIdentifier"] == "tienda-prod"), None)
        if db:
            free = db.get("x-free-gb", 50) * 1024 ** 3
            al["StateValue"] = "ALARM" if free < al["Threshold"] else "OK"
            al["StateReason"] = f"Threshold Crossed: 1 datapoint [{free:.3E}] was {'' if free < al['Threshold'] else 'not '}less than the threshold ({al['Threshold']:.3E})."
    al.setdefault("StateUpdatedTimestamp", ago_iso(1800))
    al.setdefault("AlarmArn", f"arn:aws:cloudwatch:{al['_region']}:{al['_acct']}:alarm:{name}")
    return al


def _metric_value(ctx, ns, metric, dims, t):
    seed_ = int(sha(f"{ns}{metric}{json.dumps(dims)}{t}", 6), 16)
    d = {x["Name"]: x["Value"] for x in dims}
    if metric == "FreeStorageSpace":
        db = next((x for x in ctx.items("rds") if x["DBInstanceIdentifier"] == d.get("DBInstanceIdentifier")), None)
        return (db or {}).get("x-free-gb", 50) * 1024 ** 3 + seed_ % 100_000_000, "Bytes"
    if metric == "CPUUtilization":
        return 18 + seed_ % 2000 / 100, "Percent"
    if metric == "DatabaseConnections":
        return 40 + seed_ % 30, "Count"
    if metric in ("UnHealthyHostCount", "HealthyHostCount"):
        tg = next((x for x in ctx.items("tgs") if d.get("TargetGroup", "") in x["TargetGroupArn"] or x.get("x-cluster") == d.get("Cluster")), None) or \
            next((x for x in ctx.items("tgs")), None)
        th = _target_health(ctx, tg) if tg else []
        bad = sum(1 for x in th if x["TargetHealth"]["State"] != "healthy")
        return (bad if metric == "UnHealthyHostCount" else len(th) - bad), "Count"
    if metric == "SuccessPercent":
        can = next((c_ for c_ in ctx.items("canaries") if c_["Name"] == d.get("CanaryName")), None)
        return (0.0 if can and _canary_eval(ctx, can)[0] == "FAILED" else 100.0), "Percent"
    if metric in ("ExecutionsFailed",):
        return float(seed_ % 2), "Count"
    if metric in ("Latency", "TargetResponseTime", "IntegrationLatency"):
        return 40 + seed_ % 120, "Milliseconds"
    if metric in ("4XXError", "5XXError", "HTTPCode_Target_5XX_Count"):
        return float(seed_ % 5), "Count"
    if metric in ("node_cpu_utilization", "pod_cpu_utilization"):
        return 25 + seed_ % 3000 / 100, "Percent"
    return float(seed_ % 100), "None"


def _parse_time(v, default):
    if not v:
        return default
    v = str(v)
    m = re.fullmatch(r"(\d+)([smhdw])", v)
    if m:
        return now().timestamp() - int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[m.group(2)]
    if re.fullmatch(r"\d{10,13}", v):
        return int(v) / (1000 if len(v) == 13 else 1)
    try:
        return parse_ts(v if "T" in v or len(v) > 10 else v + "T00:00:00Z").timestamp()
    except ValueError:
        raise AwsError(f"\nInvalid timestamp value: {v}", 252)


def _iso(ts):
    import datetime as _dt
    return _dt.datetime.fromtimestamp(ts, _dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def svc_cloudwatch(ctx, sub, o):
    W = ctx.world()
    if sub == "describe-alarms":
        data = [_alarm_eval(ctx, a) for a in ctx.items("alarms")]
        ctx.dirty = True
        if o.get("alarm-names"):
            data = [a for a in data if a["AlarmName"] in _ids(o["alarm-names"])]
        if o.get("alarm-name-prefix"):
            data = [a for a in data if a["AlarmName"].startswith(o["alarm-name-prefix"])]
        if o.get("state-value"):
            data = [a for a in data if a["StateValue"] == o["state-value"]]
        return ctx.out({"MetricAlarms": data, "CompositeAlarms": []})
    if sub == "put-metric-alarm":
        name = req(o, "alarm-name")
        ctx.can_write("cloudwatch:PutMetricAlarm", f"arn:aws:cloudwatch:{ctx.region}:{ctx.account}:alarm:{name}")
        for k in ("metric-name", "namespace", "evaluation-periods", "comparison-operator"):
            req(o, k)
        if o["comparison-operator"] not in ("GreaterThanOrEqualToThreshold", "GreaterThanThreshold", "LessThanThreshold", "LessThanOrEqualToThreshold",
                                            "LessThanLowerOrGreaterThanUpperThreshold", "LessThanLowerThreshold", "GreaterThanUpperThreshold"):
            raise usage_err(f"argument --comparison-operator: Invalid choice: '{o['comparison-operator']}'")
        if o.get("threshold") is None:
            raise aerr("ValidationError", ctx.op, "Threshold must be specified")
        dims = [shorthand(d) for d in _ids(o.get("dimensions"))]
        dims = [x for d in dims for x in (d if isinstance(d, list) else [d])]
        al = {"AlarmName": name, "MetricName": o["metric-name"], "Namespace": o["namespace"], "Statistic": o.get("statistic", "Average"), "Period": int(o.get("period", 300)),
              "EvaluationPeriods": int(o["evaluation-periods"]), "Threshold": float(o["threshold"]), "ComparisonOperator": o["comparison-operator"],
              "StateValue": "INSUFFICIENT_DATA", "StateReason": "Unchecked: Initial alarm creation", "AlarmActions": _ids(o.get("alarm-actions")),
              "Dimensions": dims, "ActionsEnabled": True, "TreatMissingData": o.get("treat-missing-data", "missing"), "AlarmDescription": o.get("alarm-description", "")}
        W["alarms"] = [a for a in W["alarms"] if not (a["_acct"] == ctx.account and a["_region"] == ctx.region and a["AlarmName"] == name)]
        ctx.add("alarms", al)
        warn = "" if al["AlarmActions"] else "WARNING: la alarma no tiene --alarm-actions: nadie recibirá el aviso (SNS/PagerDuty)."
        return Result("", warn, 0)
    if sub == "delete-alarms":
        names = _ids(req(o, "alarm-names"))
        ctx.can_write("cloudwatch:DeleteAlarms", "*")
        W["alarms"] = [a for a in W["alarms"] if not (a["_acct"] == ctx.account and a["_region"] == ctx.region and a["AlarmName"] in names)]
        ctx.dirty = True
        return ""
    if sub == "set-alarm-state":
        name = req(o, "alarm-name")
        a = next((a for a in ctx.items("alarms") if a["AlarmName"] == name), None)
        if not a:
            raise aerr("ResourceNotFound", ctx.op, f"Alarm {name} not found")
        ctx.can_write("cloudwatch:SetAlarmState", "*")
        a["StateValue"], a["StateReason"] = req(o, "state-value"), req(o, "state-reason")
        ctx.dirty = True
        return ""
    if sub == "describe-alarm-history":
        name = o.get("alarm-name")
        hist = [{"AlarmName": a["AlarmName"], "Timestamp": ago_iso(3600 * (i + 1)), "HistoryItemType": "StateUpdate",
                 "HistorySummary": f"Alarm updated from OK to {a['StateValue']}" if a["StateValue"] != "OK" else "Alarm updated from ALARM to OK"}
                for i, a in enumerate(ctx.items("alarms")) if not name or a["AlarmName"] == name]
        return ctx.out({"AlarmHistoryItems": hist})
    if sub == "list-metrics":
        ns = o.get("namespace")
        mets = []
        for d in ctx.items("rds"):
            mets += [{"Namespace": "AWS/RDS", "MetricName": m, "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": d["DBInstanceIdentifier"]}]}
                     for m in ("CPUUtilization", "FreeStorageSpace", "DatabaseConnections")]
        for tg in ctx.items("tgs"):
            mets += [{"Namespace": "AWS/NetworkELB", "MetricName": m, "Dimensions": [{"Name": "TargetGroup", "Value": "targetgroup/" + tg["TargetGroupArn"].split("targetgroup/")[1]},
                                                                                      {"Name": "LoadBalancer", "Value": "net/" + tg["LoadBalancerArns"][0].split("/net/")[1]}]}
                     for m in ("HealthyHostCount", "UnHealthyHostCount")]
        for rec in eks_all(ctx):
            mets += [{"Namespace": "ContainerInsights", "MetricName": m, "Dimensions": [{"Name": "ClusterName", "Value": rec["name"]}]}
                     for m in ("node_cpu_utilization", "pod_cpu_utilization")]
        for c_ in ctx.items("canaries"):
            mets.append({"Namespace": "CloudWatchSynthetics", "MetricName": "SuccessPercent", "Dimensions": [{"Name": "CanaryName", "Value": c_["Name"]}]})
        if ns:
            mets = [m for m in mets if m["Namespace"] == ns]
        if o.get("metric-name"):
            mets = [m for m in mets if m["MetricName"] == o["metric-name"]]
        return ctx.out({"Metrics": mets})
    if sub == "get-metric-statistics":
        ns, metric = req(o, "namespace"), req(o, "metric-name")
        end = _parse_time(o.get("end-time"), now().timestamp())
        start = _parse_time(req(o, "start-time"), end - 3600)
        period = int(req(o, "period"))
        stats = _ids(o.get("statistics")) or ["Average"]
        dims = [shorthand(d) for d in _ids(o.get("dimensions"))]
        dims = [x for d in dims for x in (d if isinstance(d, list) else [d])]
        if (end - start) / period > 1440:
            raise aerr("InvalidParameterCombination", ctx.op, "You have requested up to 1,440 datapoints, which exceeds the limit of 1,440.")
        pts = []
        t = start - start % period
        while t < end:
            v, unit = _metric_value(ctx, ns, metric, dims, int(t))
            pts.append({"Timestamp": _iso(t), **{s: round(v * {"Maximum": 1.1, "Minimum": 0.9}.get(s, 1), 2) for s in stats}, "Unit": unit})
            t += period
        return ctx.out({"Label": metric, "Datapoints": pts})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


def _log_events(ctx, g, start, end, limit=200):
    """Eventos sintéticos (deterministas) de un log group, con el contexto real del mundo."""
    kind = g.get("x-kind")
    out = []
    step = 37
    t = end
    i = 0
    sess = ctx.sess
    audit = []
    if kind == "eks":
        audit = sess.conn.execute("SELECT ts, action, target, detail FROM cmd_audit WHERE user_id=? AND cluster=? ORDER BY id DESC LIMIT 50",
                                  (sess.uid, g.get("x-cluster"))).fetchall()
    while t > start and len(out) < limit:
        h = int(sha(f"{g['logGroupName']}{int(t) // step}", 6), 16)
        ts = _iso(t)
        if kind == "eks":
            stream = ["kube-apiserver-audit-" + sha(g["logGroupName"], 32), "authenticator-" + sha(g["logGroupName"], 32), "kube-apiserver-" + sha(g["logGroupName"], 32)][h % 3]
            if h % 3 == 0:
                verb, res = [("get", "pods"), ("list", "deployments"), ("patch", "deployments"), ("get", "secrets"), ("delete", "pods"), ("watch", "endpoints")][h % 6]
                user = ["system:serviceaccount:kube-system:cluster-autoscaler", "platform:ana@tienda.example.com", "system:serviceaccount:apigee:apigee-watcher",
                        "readonly:dev@tienda.example.com"][h % 4]
                msg = json.dumps({"kind": "Event", "apiVersion": "audit.k8s.io/v1", "level": "Metadata", "verb": verb, "user": {"username": user},
                                  "objectRef": {"resource": res, "namespace": "apigee"}, "responseStatus": {"code": 403 if (verb == "get" and res == "secrets" and "readonly" in user) else 200},
                                  "requestReceivedTimestamp": ts})
            elif h % 3 == 1:
                msg = (f'time="{ts}" level=warning msg="access denied" arn="arn:aws:iam::{g["_acct"]}:role/github-actions-deploy" client="127.0.0.1:41020" '
                       f'error="ARN is not mapped" method=POST path=/authenticate') if h % 7 == 0 else \
                      (f'time="{ts}" level=info msg="access granted" arn="arn:aws:iam::{g["_acct"]}:role/aws-reserved/sso.amazonaws.com/eu-west-1/AWSReservedSSO_PlatformEngineer_x" '
                       f'client="127.0.0.1:41020" groups="[]" method=POST path=/authenticate uid="aws-iam-authenticator:{g["_acct"]}:AROA" username="platform:{sess.username}@tienda.example.com"')
            else:
                msg = f"I{ts[5:7]}{ts[8:10]} {ts[11:19]}.000000      11 trace.go:236] Trace[{h % 99999}]: \"List\" url:/api/v1/namespaces/apigee/pods,verb:LIST (total time: {h % 900}ms)"
        elif kind == "rds":
            stream = "tienda-prod.0"
            msg = [f"{ts[:19].replace('T', ' ')} UTC::@:[{h % 9000}]:LOG:  checkpoint complete: wrote {h % 3000} buffers",
                   f"{ts[:19].replace('T', ' ')} UTC:10.20.48.{h % 250}(5432):tienda_app@tienda:[{h % 9000}]:ERROR:  duplicate key value violates unique constraint \"orders_pkey\"",
                   f"{ts[:19].replace('T', ' ')} UTC:10.20.16.{h % 250}(51234):tienda_ro@tienda:[{h % 9000}]:FATAL:  password authentication failed for user \"tienda_ro\"",
                   f"{ts[:19].replace('T', ' ')} UTC::@:[{h % 9000}]:LOG:  automatic vacuum of table \"tienda.public.orders\": index scans: 1",
                   f"{ts[:19].replace('T', ' ')} UTC:10.20.48.{h % 250}(5432):tienda_app@tienda:[{h % 9000}]:LOG:  duration: {1000 + h % 4000}.122 ms  statement: SELECT * FROM orders WHERE customer_email = $1"][h % 5]
        elif kind == "apigw":
            stream = sha(str(int(t) // 600), 32)
            route, status = [("GET /v2/orders", 200), ("POST /v2/payments", 201), ("GET /v2/orders", 401), ("GET /v2/health", 200), ("POST /v2/payments", 503)][h % 5]
            msg = json.dumps({"requestId": sha(str(t), 16), "ip": f"81.44.{h % 250}.{h % 199}", "requestTime": ts, "routeKey": route, "status": status,
                              "responseLatency": 20 + h % 300, "integrationErrorMessage": "-" if status < 500 else "The connection timed out.",
                              "authorizerError": "-" if status != 401 else "JWT token is expired"})
        elif kind == "sfn":
            stream = "states/order-fulfillment/" + sha(str(int(t) // 3600), 32)
            msg = json.dumps({"id": str(h % 20), "type": ["ExecutionStarted", "TaskStateEntered", "TaskSucceeded", "TaskFailed", "ExecutionSucceeded"][h % 5],
                              "details": {"name": ["ValidateOrder", "ChargePayment", "ShipOrder"][h % 3]}, "event_timestamp": str(int(t * 1000))})
        elif kind == "lambda":
            stream = f"2026/12/17/[$LATEST]{sha(str(int(t) // 900), 32)}"
            msg = [f"START RequestId: {det_uuid(str(t))} Version: $LATEST", f"END RequestId: {det_uuid(str(t))}",
                   f"REPORT RequestId: {det_uuid(str(t))}\tDuration: {h % 3000}.12 ms\tBilled Duration: {h % 3000 + 1} ms\tMemory Size: 512 MB\tMax Memory Used: {200 + h % 300} MB",
                   f"{ts} {det_uuid(str(t))} Task timed out after 30.03 seconds"][h % 4]
        else:
            stream = "apigee-runtime-" + sha(str(int(t) // 1800), 8)
            msg = [f"{ts} INFO  MessageProcessor proxy=orders-v1 env=prod GET /v1/orders 200 {h % 60}ms",
                   f"{ts} INFO  MessageProcessor proxy=payments-v1 env=prod POST /v1/payments 201 {h % 90}ms",
                   f"{ts} WARN  MessageProcessor proxy=payments-v1 policy=VerifyJWT error=\"JWT expired\" status=401",
                   f"{ts} ERROR MessageProcessor proxy=orders-v1 target=https://api-euw1.tienda.example.com error=\"Connection timed out\" status=504"][h % 4]
        out.append({"logStreamName": stream, "timestamp": int(t * 1000), "message": msg, "ingestionTime": int(t * 1000) + 300, "eventId": sha(f"{t}{i}", 56)})
        t -= step + h % 23
        i += 1
    for ts_, action, target, detail in audit:
        tt = parse_ts(ts_).timestamp()
        if start <= tt <= end:
            out.append({"logStreamName": "kube-apiserver-audit-" + sha(g["logGroupName"], 32), "timestamp": int(tt * 1000), "ingestionTime": int(tt * 1000) + 300,
                        "eventId": sha(ts_ + action, 56), "message": json.dumps({"kind": "Event", "level": "RequestResponse", "verb": action.split(".")[-1],
                                                                                 "user": {"username": f"platform:{sess.username}@tienda.example.com"},
                                                                                 "objectRef": {"name": target}, "requestObject": detail, "requestReceivedTimestamp": ts_})})
    return sorted(out, key=lambda e: e["timestamp"])


def _match_pattern(pat, msg):
    if not pat:
        return True
    pat = pat.strip()
    if pat.startswith("{") and pat.endswith("}"):
        m = re.match(r"\{\s*\$\.([\w.]+)\s*(=|!=|>=|<=|>|<)\s*\"?([^\"}]*)\"?\s*\}", pat)
        if not m:
            return False
        try:
            d = json.loads(msg)
        except ValueError:
            return False
        v = d
        for p in m.group(1).split("."):
            v = v.get(p) if isinstance(v, dict) else None
        want = m.group(3).strip()
        op = m.group(2)
        try:
            a, b = float(v), float(want)
        except (TypeError, ValueError):
            a, b = str(v), want.replace("*", "")
            if op == "=":
                return fnmatch.fnmatch(str(v), want)
        return {"=": a == b, "!=": a != b, ">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]
    terms = re.findall(r'"[^"]*"|\S+', pat)
    for tm in terms:
        neg = tm.startswith("-")
        tm = tm.lstrip("-+").strip('"')
        hit = tm.lower() in msg.lower() if tm.isupper() is False else tm in msg
        if hit == neg:
            return False
    return True


def svc_logs(ctx, sub, o, pos):
    W = ctx.world()
    groups = ctx.items("loggroups")
    if sub == "describe-log-groups":
        pre = o.get("log-group-name-prefix") or ""
        data = [{**g, "arn": f"arn:aws:logs:{g['_region']}:{g['_acct']}:log-group:{g['logGroupName']}:*", "metricFilterCount": 0}
                for g in groups if g["logGroupName"].startswith(pre)]
        for g in data:
            if g.get("retentionInDays") is None:
                g.pop("retentionInDays")
        return ctx.out({"logGroups": data})

    def group(name):
        g = next((g for g in groups if g["logGroupName"] == name), None)
        if not g:
            raise aerr("ResourceNotFoundException", ctx.op, "The specified log group does not exist.")
        if g.get("x-kind") == "eks":
            rec = ctx.sess.store.get("cloud.eks", g.get("x-cluster", "")) or {}
            enabled = [t for grp in rec.get("logging", {}).get("clusterLogging", []) if grp.get("enabled") for t in grp["types"]]
            if not enabled:
                g = dict(g)
                g["x-disabled"] = True
        return g
    if sub == "tail":
        name = pos[0] if pos else o.get("log-group-name")
        if not name:
            raise usage_err("the following arguments are required: group_name")
        g = group(name)
        if g.get("x-disabled"):
            return Result("", f"(el clúster {g['x-cluster']} no tiene activado el logging del control plane: aws eks update-cluster-config --name {g['x-cluster']} "
                              "--logging '{\"clusterLogging\":[{\"types\":[\"api\",\"audit\",\"authenticator\"],\"enabled\":true}]}')", 0)
        end = now().timestamp()
        start = _parse_time(o.get("since") or "10m", end - 600)
        evs = [e for e in _log_events(ctx, g, start, end) if _match_pattern(o.get("filter-pattern"), e["message"])]
        short = o.get("format") == "short"
        lines = [(_iso(e["timestamp"] / 1000) + " " + e["message"]) if short else f"{_iso(e['timestamp'] / 1000).replace('Z', '.000000+00:00')} {e['logStreamName']} {e['message']}"
                 for e in evs]
        note = "(simulador: --follow no se queda esperando; muestra lo último)" if o.get("follow") else ""
        return Result(join(lines), note, 0)
    if sub == "filter-log-events":
        g = group(req(o, "log-group-name"))
        if g.get("x-disabled"):
            return ctx.out({"events": [], "searchedLogStreams": []})
        end = _parse_time(o.get("end-time"), now().timestamp())
        start = _parse_time(o.get("start-time"), end - 3600)
        evs = [e for e in _log_events(ctx, g, start, end, 500) if _match_pattern(o.get("filter-pattern"), e["message"])]
        if o.get("log-stream-names"):
            evs = [e for e in evs if e["logStreamName"] in _ids(o["log-stream-names"])]
        lim = int(o.get("limit") or 10000)
        return ctx.out({"events": evs[:lim], "searchedLogStreams": []})
    if sub == "describe-log-streams":
        g = group(req(o, "log-group-name"))
        end = now().timestamp()
        streams = {}
        for e in _log_events(ctx, g, end - 3600, end):
            streams.setdefault(e["logStreamName"], e)
        return ctx.out({"logStreams": [{"logStreamName": s, "creationTime": e["timestamp"] - 3600000, "lastEventTimestamp": e["timestamp"], "storedBytes": 0}
                                       for s, e in streams.items()]})
    if sub == "get-log-events":
        g = group(req(o, "log-group-name"))
        s = req(o, "log-stream-name")
        end = now().timestamp()
        evs = [e for e in _log_events(ctx, g, end - 3600, end) if e["logStreamName"] == s]
        return ctx.out({"events": [{"timestamp": e["timestamp"], "message": e["message"], "ingestionTime": e["ingestionTime"]} for e in evs]})
    if sub == "put-retention-policy":
        g = group(req(o, "log-group-name"))
        days = int(req(o, "retention-in-days"))
        if days not in (1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653):
            raise aerr("InvalidParameterException", ctx.op, "1 validation error detected: Value at 'retentionInDays' failed to satisfy constraint: Member must satisfy enum value set")
        ctx.can_write("logs:PutRetentionPolicy", g["logGroupName"])
        next(x for x in W["loggroups"] if x["logGroupName"] == g["logGroupName"] and x["_acct"] == ctx.account)["retentionInDays"] = days
        ctx.dirty = True
        return ""
    if sub == "create-log-group":
        n = req(o, "log-group-name")
        ctx.can_write("logs:CreateLogGroup", n)
        if any(g["logGroupName"] == n for g in groups):
            raise aerr("ResourceAlreadyExistsException", ctx.op, "The specified log group already exists")
        ctx.add("loggroups", {"logGroupName": n, "creationTime": now_iso(), "retentionInDays": None, "storedBytes": 0, "x-kind": "app"})
        return ""
    if sub == "delete-log-group":
        g = group(req(o, "log-group-name"))
        ctx.can_write("logs:DeleteLogGroup", g["logGroupName"])
        W["loggroups"] = [x for x in W["loggroups"] if not (x["logGroupName"] == g["logGroupName"] and x["_acct"] == ctx.account and x["_region"] == ctx.region)]
        ctx.dirty = True
        return ""
    if sub == "start-query":
        names = _ids(o.get("log-group-name") or o.get("log-group-names"))
        q = req(o, "query-string")
        qid = det_uuid(q + now_iso())
        for n in names:
            group(n)
        ctx.st.setdefault("logs_queries", {})[qid] = {"groups": names, "q": q, "start": o.get("start-time"), "end": o.get("end-time")}
        ctx.sess.save()
        return ctx.out({"queryId": qid})
    if sub == "get-query-results":
        qid = req(o, "query-id")
        qd = ctx.st.get("logs_queries", {}).get(qid)
        if not qd:
            raise aerr("ResourceNotFoundException", ctx.op, "Query does not exist")
        end = _parse_time(qd.get("end"), now().timestamp())
        start = _parse_time(qd.get("start"), end - 3600)
        m = re.search(r"filter\s+@message\s+like\s+/([^/]+)/", qd["q"])
        lim = re.search(r"limit\s+(\d+)", qd["q"])
        rows = []
        for n in qd["groups"]:
            for e in _log_events(ctx, group(n), start, end, 500):
                if not m or re.search(m.group(1), e["message"]):
                    rows.append([{"field": "@timestamp", "value": _iso(e["timestamp"] / 1000).replace("T", " ").replace("Z", ".000")},
                                 {"field": "@message", "value": e["message"]}, {"field": "@ptr", "value": sha(e["eventId"], 40)}])
        rows = rows[::-1][: int(lim.group(1)) if lim else 1000]
        return ctx.out({"results": rows, "statistics": {"recordsMatched": float(len(rows)), "recordsScanned": 1234.0, "bytesScanned": 412331.0}, "status": "Complete"})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


def svc_synthetics(ctx, sub, o):
    cans = ctx.items("canaries")

    def view(c_):
        st, why = _canary_eval(ctx, c_)
        return {**c_, "Status": {**c_["Status"]}, "x-last": (st, why)}
    if sub == "describe-canaries":
        names = _ids(o.get("names"))
        return ctx.out({"Canaries": [c_ for c_ in cans if not names or c_["Name"] in names]})
    if sub == "describe-canaries-last-run":
        res = []
        for c_ in cans:
            st, why = _canary_eval(ctx, c_)
            res.append({"CanaryName": c_["Name"], "LastRun": {"Id": det_uuid(c_["Name"] + now_iso()[:15]), "Name": c_["Name"],
                                                               "Status": {"State": st, "StateReason": why, "StateReasonCode": "" if st == "PASSED" else "CANARY_FAILURE"},
                                                               "Timeline": {"Started": ago_iso(120), "Completed": ago_iso(110)},
                                                               "ArtifactS3Location": c_["ArtifactS3Location"] + "/" + now_iso()[:10].replace("-", "/")}})
        return ctx.out({"CanariesLastRun": res})
    name = req(o, "name")
    c_ = next((c_ for c_ in cans if c_["Name"] == name), None)
    if not c_:
        raise aerr("ResourceNotFoundException", ctx.op, f"Canary not found: {name}")
    if sub == "get-canary":
        return ctx.out({"Canary": c_})
    if sub == "get-canary-runs":
        st, why = _canary_eval(ctx, c_)
        runs = []
        for i in range(int(o.get("max-results") or 5)):
            s_, w_ = (st, why) if i < 3 else ("PASSED", "Run succeeded")
            runs.append({"Id": det_uuid(name + str(i)), "Name": name, "Status": {"State": s_, "StateReason": w_},
                         "Timeline": {"Started": ago_iso(300 * i + 120), "Completed": ago_iso(300 * i + 110)}})
        return ctx.out({"CanaryRuns": runs})
    if sub in ("start-canary", "stop-canary"):
        ctx.can_write(f"synthetics:{op_name(sub)}", name)
        c_["Status"]["State"] = "RUNNING" if sub == "start-canary" else "STOPPED"
        ctx.dirty = True
        return ""
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== API Gateway
def svc_apigateway(ctx, sub, o):
    apis = ctx.items("restapis")
    if sub == "get-rest-apis":
        return ctx.out({"items": apis})
    if sub == "get-account":
        return ctx.out({"cloudwatchRoleArn": f"arn:aws:iam::{ctx.account}:role/apigw-cloudwatch", "throttleSettings": {"burstLimit": 5000, "rateLimit": 10000.0}})
    aid = req(o, "rest-api-id")
    api = next((a for a in apis if a["id"] == aid), None)
    if not api:
        raise aerr("NotFoundException", ctx.op, "Invalid API identifier specified " + f"{ctx.account}:{aid}")
    if sub == "get-rest-api":
        return ctx.out(api)
    if sub == "get-resources":
        return ctx.out({"items": api["x-resources"]})
    if sub == "get-stages":
        return ctx.out({"item": api["x-stages"]})
    if sub == "get-stage":
        sn = req(o, "stage-name")
        s_ = next((s_ for s_ in api["x-stages"] if s_["stageName"] == sn), None)
        if not s_:
            raise aerr("NotFoundException", ctx.op, "Invalid Stage identifier specified")
        return ctx.out(s_)
    if sub == "get-deployments":
        return ctx.out({"items": [{"id": s_["deploymentId"], "createdDate": api["createdDate"], "description": "terraform apply"} for s_ in api["x-stages"]]})
    if sub == "create-deployment":
        ctx.can_write("apigateway:POST", f"arn:aws:apigateway:{ctx.region}::/restapis/{aid}/deployments")
        sn = req(o, "stage-name")
        did = sha(now_iso(), 6)
        s_ = next((s_ for s_ in api["x-stages"] if s_["stageName"] == sn), None)
        if s_:
            s_["deploymentId"] = did
        else:
            api["x-stages"].append({"stageName": sn, "deploymentId": did, "createdDate": now_iso(), "tracingEnabled": False, "methodSettings": {}})
        ctx.dirty = True
        return ctx.out({"id": did, "createdDate": now_iso()})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


def svc_apigatewayv2(ctx, sub, o):
    apis = ctx.items("httpapis")
    if sub == "get-apis":
        return ctx.out({"Items": apis})
    aid = req(o, "api-id")
    api = next((a for a in apis if a["ApiId"] == aid), None)
    if not api:
        raise aerr("NotFoundException", ctx.op, f"Invalid API identifier specified {aid}")
    if sub == "get-api":
        return ctx.out(api)
    if sub == "get-routes":
        return ctx.out({"Items": api["x-routes"]})
    if sub == "get-route":
        rid = req(o, "route-id")
        r = next((r for r in api["x-routes"] if r["RouteId"] == rid), None)
        if not r:
            raise aerr("NotFoundException", ctx.op, "Invalid Route identifier specified")
        return ctx.out(r)
    if sub == "get-authorizers":
        return ctx.out({"Items": api["x-authorizers"]})
    if sub == "get-authorizer":
        a = next((a for a in api["x-authorizers"] if a["AuthorizerId"] == req(o, "authorizer-id")), None)
        if not a:
            raise aerr("NotFoundException", ctx.op, "Invalid Authorizer identifier specified")
        return ctx.out(a)
    if sub == "get-stages":
        return ctx.out({"Items": api["x-stages"]})
    if sub == "get-integrations":
        return ctx.out({"Items": api["x-integrations"]})
    if sub == "update-authorizer":
        a = next((a for a in api["x-authorizers"] if a["AuthorizerId"] == req(o, "authorizer-id")), None)
        if not a:
            raise aerr("NotFoundException", ctx.op, "Invalid Authorizer identifier specified")
        ctx.can_write("apigateway:PATCH", f"arn:aws:apigateway:{ctx.region}::/apis/{aid}/authorizers/{a['AuthorizerId']}")
        if o.get("jwt-configuration"):
            jc = shorthand(o["jwt-configuration"])
            if "Audience" in jc:
                jc["Audience"] = _ids(jc["Audience"])
            if jc.get("Issuer") and not str(jc["Issuer"]).startswith("https://"):
                raise aerr("BadRequestException", ctx.op, "Issuer must be an https URL")
            a["JwtConfiguration"].update(jc)
        if o.get("identity-source"):
            a["IdentitySource"] = _ids(o["identity-source"])
        ctx.dirty = True
        return ctx.out(a)
    if sub == "create-route":
        ctx.can_write("apigateway:POST", f"arn:aws:apigateway:{ctx.region}::/apis/{aid}/routes")
        rk = req(o, "route-key")
        if not re.fullmatch(r"(\$default|(ANY|GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) /\S*)", rk):
            raise aerr("BadRequestException", ctx.op, f"Unable to create route: invalid route key {rk}")
        if any(r["RouteKey"] == rk for r in api["x-routes"]):
            raise aerr("ConflictException", ctx.op, f"Unable to complete operation due to concurrent modification. Route {rk} already exists")
        auth = o.get("authorization-type", "NONE")
        if auth == "JWT" and not o.get("authorizer-id"):
            raise aerr("BadRequestException", ctx.op, "Unable to create route: JWT authorization requires an authorizerId")
        r = {"RouteId": sha(rk + now_iso(), 7), "RouteKey": rk, "AuthorizationType": auth, "Target": o.get("target", "")}
        if o.get("authorizer-id"):
            r["AuthorizerId"] = o["authorizer-id"]
        api["x-routes"].append(r)
        ctx.dirty = True
        warn = "" if auth != "NONE" else "WARNING: ruta pública sin autorizador (AuthorizationType NONE)."
        return Result(ctx.out(r), warn, 0)
    if sub == "delete-route":
        rid = req(o, "route-id")
        ctx.can_write("apigateway:DELETE", rid)
        api["x-routes"] = [r for r in api["x-routes"] if r["RouteId"] != rid]
        ctx.dirty = True
        return ""
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== RDS
def svc_rds(ctx, sub, o):
    W = ctx.world()
    dbs = ctx.items("rds")

    def db(key="db-instance-identifier"):
        n = req(o, key)
        d = next((d for d in dbs if d["DBInstanceIdentifier"] == n), None)
        if not d:
            raise aerr("DBInstanceNotFound", ctx.op, f"DBInstance {n} not found.")
        return d
    for d in dbs:
        if d["DBInstanceStatus"] in ("creating", "modifying", "rebooting", "backing-up") and parse_ts(d.get("x-busy-until", now_iso())) <= now():
            d["DBInstanceStatus"] = "available"
            ctx.dirty = True
    if sub == "describe-db-instances":
        if o.get("db-instance-identifier"):
            return ctx.out({"DBInstances": [db()]})
        return ctx.out({"DBInstances": dbs})
    if sub == "describe-db-snapshots":
        snaps = ctx.items("dbsnapshots")
        for s_ in snaps:
            if s_["Status"] == "creating":
                s_.update(Status="available", PercentProgress=100)
                ctx.dirty = True
        if o.get("db-instance-identifier"):
            snaps = [s_ for s_ in snaps if s_["DBInstanceIdentifier"] == o["db-instance-identifier"]]
        if o.get("db-snapshot-identifier"):
            snaps = [s_ for s_ in snaps if s_["DBSnapshotIdentifier"] == o["db-snapshot-identifier"]]
            if not snaps:
                raise aerr("DBSnapshotNotFound", ctx.op, f"DBSnapshot {o['db-snapshot-identifier']} not found.")
        if o.get("snapshot-type"):
            snaps = [s_ for s_ in snaps if s_["SnapshotType"] == o["snapshot-type"]]
        return ctx.out({"DBSnapshots": sorted(snaps, key=lambda s_: s_["SnapshotCreateTime"])})
    if sub == "create-db-snapshot":
        d = db()
        sid = req(o, "db-snapshot-identifier")
        ctx.can_write("rds:CreateDBSnapshot", f"arn:aws:rds:{ctx.region}:{ctx.account}:snapshot:{sid}")
        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9-]{0,254}", sid) or "--" in sid or sid.endswith("-"):
            raise aerr("InvalidParameterValue", ctx.op, "The parameter DBSnapshotIdentifier is not a valid identifier. Identifiers must begin with a letter; must contain only ASCII "
                       "letters, digits, and hyphens; and must not end with a hyphen or contain two consecutive hyphens.")
        if any(s_["DBSnapshotIdentifier"] == sid for s_ in ctx.items("dbsnapshots")):
            raise aerr("DBSnapshotAlreadyExists", ctx.op, f"Cannot create the snapshot because a snapshot with the identifier {sid} already exists.")
        s_ = ctx.add("dbsnapshots", {"DBSnapshotIdentifier": sid, "DBInstanceIdentifier": d["DBInstanceIdentifier"], "SnapshotCreateTime": now_iso(), "Engine": d["Engine"],
                                     "AllocatedStorage": d["AllocatedStorage"], "Status": "creating", "SnapshotType": "manual", "Encrypted": d["StorageEncrypted"],
                                     "PercentProgress": 0, "DBSnapshotArn": f"arn:aws:rds:{ctx.region}:{ctx.account}:snapshot:{sid}"})
        return ctx.out({"DBSnapshot": s_})
    if sub == "delete-db-snapshot":
        sid = req(o, "db-snapshot-identifier")
        s_ = next((s_ for s_ in ctx.items("dbsnapshots") if s_["DBSnapshotIdentifier"] == sid), None)
        if not s_:
            raise aerr("DBSnapshotNotFound", ctx.op, f"DBSnapshot {sid} not found.")
        if s_["SnapshotType"] == "automated":
            raise aerr("InvalidDBSnapshotState", ctx.op, "Cannot delete automated snapshots (se borran al vencer la retención).")
        ctx.can_write("rds:DeleteDBSnapshot", sid)
        W["dbsnapshots"].remove(s_)
        ctx.dirty = True
        return ctx.out({"DBSnapshot": {**s_, "Status": "deleted"}})
    if sub == "restore-db-instance-from-db-snapshot":
        nid, sid = req(o, "db-instance-identifier"), req(o, "db-snapshot-identifier")
        ctx.can_write("rds:RestoreDBInstanceFromDBSnapshot", nid)
        s_ = next((s_ for s_ in ctx.items("dbsnapshots") if s_["DBSnapshotIdentifier"] == sid), None)
        if not s_:
            raise aerr("DBSnapshotNotFound", ctx.op, f"DBSnapshot {sid} not found.")
        if any(d["DBInstanceIdentifier"] == nid for d in dbs):
            raise aerr("DBInstanceAlreadyExists", ctx.op, "DB instance already exists")
        src = next((d for d in dbs if d["DBInstanceIdentifier"] == s_["DBInstanceIdentifier"]), dbs[0])
        nd = json.loads(json.dumps({k: v for k, v in src.items() if not k.startswith("_")}))
        nd.update(DBInstanceIdentifier=nid, DBInstanceStatus="creating", InstanceCreateTime=now_iso(), MultiAZ=False, DeletionProtection=False,
                  Endpoint={"Address": f"{nid}.c9akciq32.{ctx.region}.rds.amazonaws.com", "Port": src["Endpoint"]["Port"]}, DBInstanceArn=f"arn:aws:rds:{ctx.region}:{ctx.account}:db:{nid}")
        nd["DBInstanceClass"] = o.get("db-instance-class") or nd["DBInstanceClass"]
        nd["x-busy-until"] = ago_iso(-20)
        ctx.add("rds", nd)
        return ctx.out({"DBInstance": nd})
    if sub == "modify-db-instance":
        d = db()
        ctx.can_write("rds:ModifyDBInstance", d.get("DBInstanceArn", d["DBInstanceIdentifier"]))
        pend = {}
        if o.get("allocated-storage"):
            new = int(o["allocated-storage"])
            if new < d["AllocatedStorage"]:
                raise aerr("InvalidParameterCombination", ctx.op, "Invalid storage size for engine name postgres and storage type gp3: you can't decrease allocated storage")
            if new < d["AllocatedStorage"] * 1.1:
                raise aerr("InvalidParameterCombination", ctx.op, "Allocated storage size can be increased by at least 10 percent")
            d["x-free-gb"] = d.get("x-free-gb", 0) + (new - d["AllocatedStorage"])
            pend["AllocatedStorage"] = new
            d["AllocatedStorage"] = new
        if o.get("db-instance-class"):
            pend["DBInstanceClass"] = o["db-instance-class"]
            if o.get("apply-immediately"):
                d["DBInstanceClass"] = o["db-instance-class"]
        if o.get("backup-retention-period") is not None:
            d["BackupRetentionPeriod"] = int(o["backup-retention-period"])
        if o.get("deletion-protection"):
            d["DeletionProtection"] = True
        if o.get("no-deletion-protection"):
            if d["_acct"] == AWS_PROD:
                ctx.can_write("rds:ModifyDBInstance", d["DBInstanceIdentifier"], explicit_deny=False)
            d["DeletionProtection"] = False
        if o.get("multi-az"):
            d["MultiAZ"] = True
        if o.get("engine-version"):
            if not o.get("allow-major-version-upgrade") and o["engine-version"].split(".")[0] != d["EngineVersion"].split(".")[0]:
                raise aerr("InvalidParameterCombination", ctx.op, "The AllowMajorVersionUpgrade flag must be present when upgrading to a new major version.")
            pend["EngineVersion"] = o["engine-version"]
            if o.get("apply-immediately"):
                d["EngineVersion"] = o["engine-version"]
        d["DBInstanceStatus"] = "modifying"
        d["x-busy-until"] = ago_iso(-15)
        ctx.dirty = True
        warn = "" if o.get("apply-immediately") or not (set(pend) - {"AllocatedStorage"}) else \
            "Nota: sin --apply-immediately los cambios de clase/versión se aplican en la próxima ventana de mantenimiento (PendingModifiedValues)."
        return Result(ctx.out({"DBInstance": {**d, "PendingModifiedValues": {} if o.get("apply-immediately") else pend}}), warn, 0)
    if sub == "reboot-db-instance":
        d = db()
        ctx.can_write("rds:RebootDBInstance", d["DBInstanceIdentifier"])
        if d["_acct"] == AWS_PROD:
            _confirm_prod(ctx, "eks-prod", f"reiniciar la BD {d['DBInstanceIdentifier']}" + (" (failover a la standby Multi-AZ)" if o.get("force-failover") else ""))
        d["DBInstanceStatus"] = "rebooting"
        d["x-busy-until"] = ago_iso(-10)
        ctx.dirty = True
        return ctx.out({"DBInstance": d})
    if sub == "delete-db-instance":
        d = db()
        ctx.can_write("rds:DeleteDBInstance", d["DBInstanceIdentifier"], explicit_deny=True)
        if d["DeletionProtection"]:
            raise aerr("InvalidParameterCombination", ctx.op, "Cannot delete protected DB Instance, please disable deletion protection and try again.")
        if not o.get("skip-final-snapshot") and not o.get("final-db-snapshot-identifier"):
            raise aerr("InvalidParameterCombination", ctx.op, "FinalDBSnapshotIdentifier is required unless SkipFinalSnapshot is specified.")
        W["rds"].remove(d)
        ctx.dirty = True
        return ctx.out({"DBInstance": {**d, "DBInstanceStatus": "deleting"}})
    if sub == "describe-events":
        return ctx.out({"Events": [{"SourceIdentifier": "tienda-prod", "SourceType": "db-instance", "Message": m, "Date": ago_iso(3600 * i)}
                                   for i, m in enumerate(["Finished DB Instance backup", "Backing up DB instance", "Storage size is running low (free < 10%)"], 1)]
                       if ctx.account == AWS_PROD else []})
    if sub == "describe-db-clusters":
        return ctx.out({"DBClusters": []})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== S3
def _bucket(ctx, name, op=None, write=False):
    b = next((b for b in ctx.world()["buckets"] if b["Name"] == name), None)
    if not b:
        raise aerr("NoSuchBucket", op or ctx.op, "The specified bucket does not exist")
    if b["_acct"] != ctx.account:
        raise aerr("AccessDenied", op or ctx.op, "Access Denied")
    if write:
        ctx.can_write("s3:PutObject", f"arn:aws:s3:::{name}")
    return b


def _s3url(u):
    if not u.startswith("s3://"):
        return None, None
    b, _, k = u[5:].partition("/")
    return b, k


def _hsize(n):
    for u in ("Bytes", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or u == "TiB":
            return f"{n:.1f} {u}" if u != "Bytes" else f"{n} Bytes"
        n /= 1024


def svc_s3(ctx, sub, o, pos):
    sess = ctx.sess
    ctx.op = {"ls": "ListObjectsV2", "cp": "PutObject", "mv": "PutObject", "sync": "PutObject", "rm": "DeleteObject", "mb": "CreateBucket",
              "rb": "DeleteBucket", "presign": "GetObject"}.get(sub, ctx.op)
    W = ctx.world()
    if sub == "ls":
        if not pos:
            return join(f"{b['CreationDate'][:19].replace('T', ' ')} {b['Name']}" for b in W["buckets"] if b["_acct"] == ctx.account)
        bn, prefix = _s3url(pos[0])
        b = _bucket(ctx, bn, "ListObjectsV2")
        keys = sorted(k for k in b["Objects"] if k.startswith(prefix))
        lines, total = [], 0
        if o.get("recursive"):
            for k in keys:
                ob = b["Objects"][k]
                total += ob["Size"]
                lines.append(f"{ob['LastModified'][:19].replace('T', ' ')} {(_hsize(ob['Size']) if o.get('human-readable') else str(ob['Size'])).rjust(10)} {k}")
        else:
            seen = set()
            for k in keys:
                rest = k[len(prefix):]
                if "/" in rest:
                    d = rest.split("/", 1)[0] + "/"
                    if d not in seen:
                        seen.add(d)
                        lines.append(f"{'PRE'.rjust(30)} {d}")
                else:
                    ob = b["Objects"][k]
                    total += ob["Size"]
                    lines.append(f"{ob['LastModified'][:19].replace('T', ' ')} {(_hsize(ob['Size']) if o.get('human-readable') else str(ob['Size'])).rjust(10)} {rest}")
        if o.get("summarize"):
            lines += ["", f"Total Objects: {len(keys)}", f"   Total Size: {_hsize(total) if o.get('human-readable') else total}"]
        return join(lines)
    if sub == "mb":
        bn, _ = _s3url(pos[0] if pos else "")
        if not bn:
            raise usage_err("the following arguments are required: path")
        ctx.can_write("s3:CreateBucket", f"arn:aws:s3:::{bn}")
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bn):
            raise AwsError(f"make_bucket failed: s3://{bn} An error occurred (InvalidBucketName) when calling the CreateBucket operation: The specified bucket is not valid.", 1)
        if any(b["Name"] == bn for b in W["buckets"]):
            mine = next(b for b in W["buckets"] if b["Name"] == bn)["_acct"] == ctx.account
            raise AwsError(f"make_bucket failed: s3://{bn} An error occurred ({'BucketAlreadyOwnedByYou' if mine else 'BucketAlreadyExists'}) when calling the CreateBucket operation: "
                           + ("Your previous request to create the named bucket succeeded and you already own it." if mine else
                              "The requested bucket name is not available. The bucket namespace is shared by all users of the system."), 1)
        ctx.add("buckets", {"Name": bn, "CreationDate": now_iso(), "Versioning": None, "Encryption": "AES256", "PublicAccessBlock": True, "Policy": None, "Objects": {}})
        return f"make_bucket: {bn}"
    if sub == "rb":
        bn, _ = _s3url(pos[0] if pos else "")
        b = _bucket(ctx, bn, "DeleteBucket")
        ctx.can_write("s3:DeleteBucket", f"arn:aws:s3:::{bn}", explicit_deny=True)
        if b["Objects"] and not o.get("force"):
            raise AwsError(f"remove_bucket failed: s3://{bn} An error occurred (BucketNotEmpty) when calling the DeleteBucket operation: The bucket you tried to delete is not empty", 1)
        W["buckets"].remove(b)
        ctx.dirty = True
        return (join(f"delete: s3://{bn}/{k}" for k in b["Objects"]) + "\n" if b["Objects"] else "") + f"remove_bucket: {bn}"
    if sub == "presign":
        bn, k = _s3url(pos[0] if pos else "")
        b = _bucket(ctx, bn, "GetObject")
        exp = int(o.get("expires-in") or 3600)
        if exp > 604800:
            raise AwsError("\nPresigned URLs cannot be valid for more than 7 days (604800 seconds)", 252)
        return f"https://{bn}.s3.{b['_region']}.amazonaws.com/{k}?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential={sha(ctx.arn, 20).upper()}%2F{now_iso()[:10].replace('-', '')}%2F{b['_region']}%2Fs3%2Faws4_request&X-Amz-Date={now_iso().replace('-', '').replace(':', '')}&X-Amz-Expires={exp}&X-Amz-SignedHeaders=host&X-Amz-Signature={sha(k + bn, 64)}"
    if sub in ("cp", "mv", "sync", "rm"):
        if sub == "rm":
            bn, k = _s3url(pos[0] if pos else "")
            b = _bucket(ctx, bn, "DeleteObject", write=True)
            keys = [x for x in b["Objects"] if (x.startswith(k) if o.get("recursive") else x == k)]
            if not keys and not o.get("recursive"):
                return f"delete: s3://{bn}/{k}"
            for x in keys:
                del b["Objects"][x]
            ctx.dirty = True
            return join(f"delete: s3://{bn}/{x}" for x in keys)
        if len(pos) < 2:
            raise usage_err("the following arguments are required: paths")
        src, dst = pos[0], pos[1]
        sb, sk = _s3url(src)
        db_, dk = _s3url(dst)
        vfs = sess.vfs
        lines = []
        if sb is None and db_ is None:
            raise AwsError("\nusage: aws s3 cp <LocalPath> <S3Uri> or <S3Uri> <LocalPath> or <S3Uri> <S3Uri>\nError: Invalid argument type", 252)
        if sb is None:  # local -> s3
            b = _bucket(ctx, db_, "PutObject", write=True)
            lp = sess.path(src)
            if vfs.isdir(lp):
                if not (o.get("recursive") or sub == "sync"):
                    raise AwsError(f"upload failed: {src} to {dst} [Errno 21] Is a directory: '{src}' (usa --recursive)", 1)
                files = [p for p in _walk(vfs, lp)]
                for p in files:
                    rel = p[len(lp):].lstrip("/")
                    key = (dk.rstrip("/") + "/" if dk else "") + rel
                    body = vfs.read(p)
                    if sub == "sync" and key in b["Objects"] and b["Objects"][key].get("Body") == body:
                        continue
                    b["Objects"][key] = {"Size": len(body.encode()), "LastModified": now_iso(), "ETag": '"' + sha(body, 32) + '"', "StorageClass": o.get("storage-class") or "STANDARD", "Body": body[:200000]}
                    lines.append(f"upload: {src.rstrip('/')}/{rel} to s3://{db_}/{key}")
                if sub == "sync" and o.get("delete"):
                    want = {(dk.rstrip("/") + "/" if dk else "") + p[len(lp):].lstrip("/") for p in files}
                    for key in [x for x in b["Objects"] if x.startswith(dk) and x not in want]:
                        del b["Objects"][key]
                        lines.append(f"delete: s3://{db_}/{key}")
            else:
                if not vfs.isfile(lp):
                    raise AwsError(f"\nThe user-provided path {src} does not exist.", 255)
                key = dk + lp.rsplit("/", 1)[-1] if (not dk or dk.endswith("/")) else dk
                body = vfs.read(lp)
                b["Objects"][key] = {"Size": len(body.encode()), "LastModified": now_iso(), "ETag": '"' + sha(body, 32) + '"', "StorageClass": o.get("storage-class") or "STANDARD", "Body": body[:200000]}
                lines.append(f"upload: {src} to s3://{db_}/{key}")
                if sub == "mv":
                    vfs.remove(lp)
            ctx.dirty = True
            return join(lines)
        b = _bucket(ctx, sb, "GetObject")
        keys = [x for x in b["Objects"] if (x.startswith(sk) if (o.get("recursive") or sub == "sync") else x == sk)]
        if not keys:
            raise AwsError(f"fatal error: An error occurred (404) when calling the HeadObject operation: Key \"{sk}\" does not exist", 1)
        for key in keys:
            ob = b["Objects"][key]
            rel = key[len(sk):].lstrip("/") if (o.get("recursive") or sub == "sync") else key.rsplit("/", 1)[-1]
            if db_ is None:  # s3 -> local
                lp = sess.path(dst)
                target = (lp.rstrip("/") + "/" + rel) if (vfs.isdir(lp) or o.get("recursive") or dst.endswith("/") or sub == "sync") else lp
                body = ob.get("Body") or f"(simulador) contenido binario de s3://{sb}/{key} ({ob['Size']} bytes)\n"
                vfs.write(target, body, owner=sess.file_owner(), make_parents=True)
                lines.append(f"download: s3://{sb}/{key} to {dst.rstrip('/') + '/' + rel if target != lp else dst}")
            else:
                b2 = _bucket(ctx, db_, "CopyObject", write=True)
                nk = (dk.rstrip("/") + "/" + rel) if (o.get("recursive") or dk.endswith("/") or not dk) else dk
                b2["Objects"][nk] = dict(ob, LastModified=now_iso())
                lines.append(f"copy: s3://{sb}/{key} to s3://{db_}/{nk}")
            if sub == "mv":
                ctx.can_write("s3:DeleteObject", f"arn:aws:s3:::{sb}")
                del b["Objects"][key]
        ctx.dirty = True
        return join(lines)
    raise usage_err(f"argument subcommand: Invalid choice, valid choices are:\n\nls | website | cp | mv | rm | sync | mb | rb | presign")


def _walk(vfs, d):
    out = []
    for name in vfs.listdir(d):
        p = d.rstrip("/") + "/" + name
        if vfs.isdir(p):
            out += _walk(vfs, p)
        else:
            out.append(p)
    return out


def svc_s3api(ctx, sub, o):
    W = ctx.world()
    if sub == "list-buckets":
        return ctx.out({"Buckets": [{"Name": b["Name"], "CreationDate": b["CreationDate"]} for b in W["buckets"] if b["_acct"] == ctx.account],
                        "Owner": {"DisplayName": AWS_ACCOUNTS[ctx.account], "ID": sha(ctx.account, 64)}})
    if sub == "create-bucket":
        return svc_s3(ctx, "mb", o, ["s3://" + req(o, "bucket")])
    b = _bucket(ctx, req(o, "bucket"))
    if sub in ("list-objects-v2", "list-objects"):
        pre = o.get("prefix") or ""
        keys = sorted(k for k in b["Objects"] if k.startswith(pre))[: int(o.get("max-keys") or 1000)]
        res = {"Contents": [{"Key": k, **{x: y for x, y in b["Objects"][k].items() if x != "Body"}} for k in keys], "Name": b["Name"], "Prefix": pre, "KeyCount": len(keys), "MaxKeys": 1000}
        return ctx.out(res if keys else {k: v for k, v in res.items() if k != "Contents"})
    if sub in ("head-object", "get-object", "delete-object"):
        k = req(o, "key")
        ob = b["Objects"].get(k)
        if not ob:
            raise aerr("NoSuchKey" if sub != "head-object" else "404", ctx.op, "The specified key does not exist." if sub != "head-object" else "Not Found")
        meta = {"AcceptRanges": "bytes", "LastModified": ob["LastModified"], "ContentLength": ob["Size"], "ETag": ob["ETag"], "ContentType": "binary/octet-stream",
                "ServerSideEncryption": b.get("Encryption") or None, "Metadata": {}}
        if sub == "head-object":
            return ctx.out(meta)
        if sub == "delete-object":
            ctx.can_write("s3:DeleteObject", f"arn:aws:s3:::{b['Name']}/{k}")
            del b["Objects"][k]
            ctx.dirty = True
            return ctx.out({"DeleteMarker": b.get("Versioning") == "Enabled"} if b.get("Versioning") == "Enabled" else {})
        outfile = o.get("outfile") or (o.get("_pos") or [None])[0]
        if not outfile:
            raise usage_err("the following arguments are required: outfile")
        ctx.sess.vfs.write(ctx.sess.path(outfile), ob.get("Body") or f"(simulador) {ob['Size']} bytes\n", owner=ctx.sess.file_owner(), make_parents=True)
        return ctx.out(meta)
    if sub == "put-object":
        k = req(o, "key")
        ctx.can_write("s3:PutObject", f"arn:aws:s3:::{b['Name']}/{k}")
        body = read_value(ctx.sess, "file://" + o["body"]) if o.get("body") else ""
        b["Objects"][k] = {"Size": len(body.encode()), "LastModified": now_iso(), "ETag": '"' + sha(body, 32) + '"', "StorageClass": "STANDARD", "Body": body[:200000]}
        ctx.dirty = True
        return ctx.out({"ETag": b["Objects"][k]["ETag"], **({"VersionId": sha(now_iso(), 32)} if b.get("Versioning") == "Enabled" else {})})
    if sub == "get-bucket-location":
        return ctx.out({"LocationConstraint": b["_region"]})
    if sub == "get-bucket-versioning":
        return ctx.out({"Status": b["Versioning"]} if b.get("Versioning") else {})
    if sub == "put-bucket-versioning":
        ctx.can_write("s3:PutBucketVersioning", f"arn:aws:s3:::{b['Name']}")
        vc = shorthand(req(o, "versioning-configuration"))
        b["Versioning"] = vc.get("Status")
        ctx.dirty = True
        return ""
    if sub == "get-bucket-encryption":
        if not b.get("Encryption"):
            raise aerr("ServerSideEncryptionConfigurationNotFoundError", ctx.op, "The server side encryption configuration was not found")
        rule = {"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": b["Encryption"]}, "BucketKeyEnabled": b["Encryption"] == "aws:kms"}
        if b["Encryption"] == "aws:kms":
            rule["ApplyServerSideEncryptionByDefault"]["KMSMasterKeyID"] = f"arn:aws:kms:eu-west-1:{ctx.account}:alias/tienda-{'prod' if ctx.account == AWS_PROD else 'nonprod'}"
        return ctx.out({"ServerSideEncryptionConfiguration": {"Rules": [rule]}})
    if sub == "put-bucket-encryption":
        ctx.can_write("s3:PutEncryptionConfiguration", f"arn:aws:s3:::{b['Name']}")
        cfg = jparam(ctx.sess, req(o, "server-side-encryption-configuration"), "server-side-encryption-configuration")
        b["Encryption"] = cfg["Rules"][0]["ApplyServerSideEncryptionByDefault"]["SSEAlgorithm"]
        ctx.dirty = True
        return ""
    if sub == "get-public-access-block":
        if not b.get("PublicAccessBlock"):
            raise aerr("NoSuchPublicAccessBlockConfiguration", ctx.op, "The public access block configuration was not found")
        return ctx.out({"PublicAccessBlockConfiguration": {"BlockPublicAcls": True, "IgnorePublicAcls": True, "BlockPublicPolicy": True, "RestrictPublicBuckets": True}})
    if sub == "put-public-access-block":
        ctx.can_write("s3:PutBucketPublicAccessBlock", f"arn:aws:s3:::{b['Name']}")
        cfg = shorthand(req(o, "public-access-block-configuration"))
        b["PublicAccessBlock"] = all(bool(cfg.get(k)) for k in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"))
        ctx.dirty = True
        return ""
    if sub == "get-bucket-policy":
        if not b.get("Policy"):
            raise aerr("NoSuchBucketPolicy", ctx.op, "The bucket policy does not exist")
        return ctx.out({"Policy": b["Policy"]})
    if sub == "get-bucket-policy-status":
        pub = bool(b.get("Policy") and '"Principal": "*"' in b["Policy"] and not b.get("PublicAccessBlock"))
        return ctx.out({"PolicyStatus": {"IsPublic": pub}})
    if sub == "put-bucket-policy":
        ctx.can_write("s3:PutBucketPolicy", f"arn:aws:s3:::{b['Name']}")
        pol = read_value(ctx.sess, req(o, "policy"))
        try:
            doc = json.loads(pol)
        except ValueError:
            raise aerr("MalformedPolicy", ctx.op, "Policies must be valid JSON and the first byte must be '{'")
        if '"Principal": "*"' in json.dumps(doc) and b.get("PublicAccessBlock"):
            raise aerr("AccessDenied", ctx.op, "Access Denied (Block Public Access impide políticas públicas en este bucket)")
        b["Policy"] = json.dumps(doc)
        ctx.dirty = True
        return ""
    if sub == "delete-bucket-policy":
        ctx.can_write("s3:DeleteBucketPolicy", f"arn:aws:s3:::{b['Name']}")
        b["Policy"] = None
        ctx.dirty = True
        return ""
    if sub == "get-bucket-lifecycle-configuration":
        if not b.get("Lifecycle"):
            raise aerr("NoSuchLifecycleConfiguration", ctx.op, "The lifecycle configuration does not exist")
        return ctx.out({"Rules": b["Lifecycle"]})
    if sub == "put-bucket-lifecycle-configuration":
        ctx.can_write("s3:PutLifecycleConfiguration", f"arn:aws:s3:::{b['Name']}")
        cfg = jparam(ctx.sess, req(o, "lifecycle-configuration"), "lifecycle-configuration")
        b["Lifecycle"] = cfg.get("Rules", [])
        ctx.dirty = True
        return ""
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== Secrets Manager / KMS
def svc_secretsmanager(ctx, sub, o):
    W = ctx.world()
    secs = ctx.items("secrets")
    if sub == "list-secrets":
        data = [{k: v for k, v in s_.items() if k != "Versions"} | {"SecretVersionsToStages": {v["VersionId"]: v["Stages"] for v in s_["Versions"]}}
                for s_ in secs if not s_.get("DeletedDate") or o.get("include-planned-deletion")]
        return ctx.out({"SecretList": data})
    if sub == "create-secret":
        n = req(o, "name")
        ctx.can_write("secretsmanager:CreateSecret", f"arn:aws:secretsmanager:{ctx.region}:{ctx.account}:secret:{n}")
        if any(s_["Name"] == n for s_ in secs):
            raise aerr("ResourceExistsException", ctx.op, f"The operation failed because the secret {n} already exists.")
        val = read_value(ctx.sess, o.get("secret-string") or "")
        arn = f"arn:aws:secretsmanager:{ctx.region}:{ctx.account}:secret:{n}-{sha(n, 6)}"
        vid = det_uuid(n + now_iso())
        ctx.add("secrets", {"ARN": arn, "Name": n, "Description": o.get("description", ""), "RotationEnabled": False, "RotationRules": None, "LastChangedDate": now_iso(),
                            "LastRotatedDate": None, "KmsKeyId": o.get("kms-key-id") or "alias/aws/secretsmanager", "CreatedDate": now_iso(),
                            "Versions": [{"VersionId": vid, "Stages": ["AWSCURRENT"], "Value": val, "CreatedDate": now_iso()}]})
        warn = "WARNING: el valor del secreto queda en el historial de la shell; mejor --secret-string file://secreto.json" if o.get("secret-string") and not str(o["secret-string"]).startswith("file://") else ""
        return Result(ctx.out({"ARN": arn, "Name": n, "VersionId": vid}), warn, 0)
    sid = req(o, "secret-id")
    s_ = next((s_ for s_ in secs if sid in (s_["Name"], s_["ARN"]) or s_["ARN"].startswith(sid + "-")), None)
    if not s_:
        raise aerr("ResourceNotFoundException", ctx.op, "Secrets Manager can't find the specified secret.")
    if s_.get("DeletedDate") and sub not in ("restore-secret", "describe-secret"):
        raise aerr("InvalidRequestException", ctx.op, "You can't perform this operation on the secret because it was marked for deletion.")
    if sub == "describe-secret":
        return ctx.out({k: v for k, v in s_.items() if k != "Versions"} | {"VersionIdsToStages": {v["VersionId"]: v["Stages"] for v in s_["Versions"]}})
    if sub == "get-secret-value":
        ctx.can_read_secret("secretsmanager:GetSecretValue", s_["ARN"])
        stage = o.get("version-stage") or "AWSCURRENT"
        v = next((v for v in s_["Versions"] if (o.get("version-id") and v["VersionId"] == o["version-id"]) or (not o.get("version-id") and stage in v["Stages"])), None)
        if not v:
            raise aerr("ResourceNotFoundException", ctx.op, f"Secrets Manager can't find the specified secret value for staging label: {stage}")
        return ctx.out({"ARN": s_["ARN"], "Name": s_["Name"], "VersionId": v["VersionId"], "SecretString": v["Value"], "VersionStages": v["Stages"], "CreatedDate": v["CreatedDate"]})
    if sub == "list-secret-version-ids":
        return ctx.out({"Versions": [{"VersionId": v["VersionId"], "VersionStages": v["Stages"], "CreatedDate": v["CreatedDate"]} for v in s_["Versions"]], "ARN": s_["ARN"], "Name": s_["Name"]})
    ctx.can_write(f"secretsmanager:{op_name(sub)}", s_["ARN"])

    def new_version(val):
        for v in s_["Versions"]:
            if "AWSPREVIOUS" in v["Stages"]:
                v["Stages"].remove("AWSPREVIOUS")
            if "AWSCURRENT" in v["Stages"]:
                v["Stages"] = ["AWSPREVIOUS"]
        s_["Versions"] = [v for v in s_["Versions"] if v["Stages"]][-1:]
        vid = det_uuid(s_["Name"] + now_iso() + str(len(s_["Versions"])))
        s_["Versions"].append({"VersionId": vid, "Stages": ["AWSCURRENT"], "Value": val, "CreatedDate": now_iso()})
        s_["LastChangedDate"] = now_iso()
        ctx.dirty = True
        return vid
    if sub in ("put-secret-value", "update-secret"):
        val = read_value(ctx.sess, o.get("secret-string")) if o.get("secret-string") else None
        if sub == "update-secret" and o.get("description"):
            s_["Description"] = o["description"]
            ctx.dirty = True
        if val is None:
            if sub == "put-secret-value":
                raise usage_err("the following arguments are required: --secret-string")
            return ctx.out({"ARN": s_["ARN"], "Name": s_["Name"]})
        vid = new_version(val)
        return ctx.out({"ARN": s_["ARN"], "Name": s_["Name"], "VersionId": vid, "VersionStages": ["AWSCURRENT"]})
    if sub == "rotate-secret":
        cur = next(v for v in s_["Versions"] if "AWSCURRENT" in v["Stages"])
        try:
            d = json.loads(cur["Value"])
            if "password" in d:
                d["password"] = sha(now_iso() + s_["Name"], 24)
            val = json.dumps(d)
        except ValueError:
            val = cur["Value"][:4] + sha(now_iso(), 32)
        vid = new_version(val)
        s_["RotationEnabled"] = True
        s_["RotationRules"] = s_.get("RotationRules") or {"AutomaticallyAfterDays": 30}
        s_["LastRotatedDate"] = now_iso()
        note = "Nota: si una app guarda la contraseña en caché (p. ej. un Secret de Kubernetes sin External Secrets), seguirá usando la anterior hasta reiniciarse."
        return Result(ctx.out({"ARN": s_["ARN"], "Name": s_["Name"], "VersionId": vid}), note, 0)
    if sub == "delete-secret":
        if o.get("force-delete-without-recovery"):
            W["secrets"].remove(s_)
            ctx.dirty = True
            return ctx.out({"ARN": s_["ARN"], "Name": s_["Name"], "DeletionDate": now_iso()})
        days = int(o.get("recovery-window-in-days") or 30)
        s_["DeletedDate"] = ago_iso(-days * 86400)
        ctx.dirty = True
        return ctx.out({"ARN": s_["ARN"], "Name": s_["Name"], "DeletionDate": s_["DeletedDate"]})
    if sub == "restore-secret":
        s_.pop("DeletedDate", None)
        ctx.dirty = True
        return ctx.out({"ARN": s_["ARN"], "Name": s_["Name"]})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


def _kms_key(ctx, kid):
    keys = ctx.items("kms")
    k = next((k for k in keys if kid in (k["KeyId"], k["Arn"], k["Alias"]) or kid == f"arn:aws:kms:{ctx.region}:{ctx.account}:{k['Alias']}"), None)
    if not k:
        raise aerr("NotFoundException", ctx.op, f"Alias arn:aws:kms:{ctx.region}:{ctx.account}:{kid} is not found." if kid.startswith("alias/") else f"Key '{kid}' does not exist")
    return k


def svc_kms(ctx, sub, o):
    keys = ctx.items("kms")
    if sub == "list-keys":
        return ctx.out({"Keys": [{"KeyId": k["KeyId"], "KeyArn": k["Arn"]} for k in keys]})
    if sub == "list-aliases":
        al = [{"AliasName": k["Alias"], "AliasArn": f"arn:aws:kms:{ctx.region}:{ctx.account}:{k['Alias']}", "TargetKeyId": k["KeyId"]} for k in keys]
        al += [{"AliasName": f"alias/aws/{s}", "AliasArn": f"arn:aws:kms:{ctx.region}:{ctx.account}:alias/aws/{s}", "TargetKeyId": det_uuid("aws" + s + ctx.account)}
               for s in ("ebs", "rds", "s3", "secretsmanager")]
        return ctx.out({"Aliases": al})
    if sub == "create-key":
        ctx.can_write("kms:CreateKey", "*")
        kid = det_uuid("new" + now_iso())
        k = ctx.add("kms", {"KeyId": kid, "Arn": f"arn:aws:kms:{ctx.region}:{ctx.account}:key/{kid}", "Alias": "", "KeyState": "Enabled", "KeyUsage": o.get("key-usage", "ENCRYPT_DECRYPT"),
                            "KeySpec": o.get("key-spec", "SYMMETRIC_DEFAULT"), "KeyManager": "CUSTOMER", "Description": o.get("description", ""), "CreationDate": now_iso(),
                            "RotationEnabled": False, "Enabled": True, "Origin": "AWS_KMS", "MultiRegion": False})
        return ctx.out({"KeyMetadata": {**k, "AWSAccountId": ctx.account}})
    if sub == "create-alias":
        name = req(o, "alias-name")
        if not name.startswith("alias/") or name.startswith("alias/aws/"):
            raise aerr("ValidationException", ctx.op, "Alias must start with the prefix \"alias/\" and cannot begin with \"alias/aws/\"")
        k = _kms_key(ctx, req(o, "target-key-id"))
        ctx.can_write("kms:CreateAlias", k["Arn"])
        if any(x["Alias"] == name for x in keys):
            raise aerr("AlreadyExistsException", ctx.op, f"An alias with the name {name} already exists")
        k["Alias"] = name
        ctx.dirty = True
        return ""
    k = None if sub == "decrypt" else _kms_key(ctx, req(o, "key-id"))
    if sub == "describe-key":
        return ctx.out({"KeyMetadata": {"AWSAccountId": ctx.account, **{x: y for x, y in k.items() if x not in ("Alias", "RotationEnabled")}}})
    if sub == "get-key-rotation-status":
        return ctx.out({"KeyRotationEnabled": k["RotationEnabled"], "KeyId": k["Arn"], **({"RotationPeriodInDays": 365} if k["RotationEnabled"] else {})})
    if sub == "encrypt":
        if k["KeyState"] != "Enabled":
            raise aerr("DisabledException", ctx.op, f"{k['Arn']} is disabled.")
        pt = read_value(ctx.sess, req(o, "plaintext"))
        blob = base64.b64encode(f"kms1:{k['KeyId']}:".encode() + str(pt).encode()).decode()
        return ctx.out({"CiphertextBlob": blob, "KeyId": k["Arn"], "EncryptionAlgorithm": "SYMMETRIC_DEFAULT"})
    if sub == "decrypt":
        raw = read_value(ctx.sess, req(o, "ciphertext-blob")).strip()
        try:
            dec = base64.b64decode(raw).decode()
            if not dec.startswith("kms1:"):
                dec = raw if raw.startswith("kms1:") else None
        except Exception:
            dec = raw if raw.startswith("kms1:") else None
        if not dec:
            raise aerr("InvalidCiphertextException", ctx.op, "")
        _, kid, pt = dec.split(":", 2)
        kk = next((x for x in ctx.world()["kms"] if x["KeyId"] == kid), None)
        if not kk or kk["_acct"] != ctx.account:
            raise ctx.denied("kms:Decrypt", f"arn:aws:kms:{ctx.region}:{kk['_acct'] if kk else '?'}:key/{kid}")
        if kk["KeyState"] != "Enabled":
            raise aerr("DisabledException" if kk["KeyState"] == "Disabled" else "KMSInvalidStateException", ctx.op, f"{kk['Arn']} is {kk['KeyState'].lower()}.")
        return ctx.out({"KeyId": kk["Arn"], "Plaintext": base64.b64encode(pt.encode()).decode(), "EncryptionAlgorithm": "SYMMETRIC_DEFAULT"})
    ctx.can_write(f"kms:{op_name(sub)}", k["Arn"], explicit_deny=(sub == "schedule-key-deletion"))
    if sub == "enable-key-rotation":
        k["RotationEnabled"] = True
    elif sub == "disable-key-rotation":
        k["RotationEnabled"] = False
    elif sub == "disable-key":
        k.update(KeyState="Disabled", Enabled=False)
    elif sub == "enable-key":
        k.update(KeyState="Enabled", Enabled=True)
    elif sub == "schedule-key-deletion":
        days = int(o.get("pending-window-in-days") or 30)
        if not 7 <= days <= 30:
            raise aerr("ValidationException", ctx.op, "PendingWindowInDays must be between 7 and 30")
        k.update(KeyState="PendingDeletion", Enabled=False, DeletionDate=ago_iso(-days * 86400))
        ctx.dirty = True
        return Result(ctx.out({"KeyId": k["Arn"], "DeletionDate": k["DeletionDate"], "KeyState": "PendingDeletion", "PendingWindowInDays": days}),
                      "WARNING: todo lo cifrado con esta clave (RDS, S3, secretos) será irrecuperable cuando se borre. Puedes cancelar con cancel-key-deletion.", 0)
    elif sub == "cancel-key-deletion":
        k.update(KeyState="Disabled", Enabled=False)
        k.pop("DeletionDate", None)
        ctx.dirty = True
        return ctx.out({"KeyId": k["Arn"]})
    else:
        raise usage_err(f"argument operation: Invalid choice: '{sub}'")
    ctx.dirty = True
    return ""


# ================================================================== ECR
def svc_ecr(ctx, sub, o):
    W = ctx.world()
    repos = ctx.items("ecr")
    if sub in ("get-login-password", "get-authorization-token"):
        tok = base64.b64encode(f"AWS:eyJwYXlsb2FkIjoi{sha(ctx.arn + now_iso()[:13], 120)}".encode()).decode()
        if sub == "get-login-password":
            return tok[:400]
        return ctx.out({"authorizationData": [{"authorizationToken": tok, "expiresAt": ago_iso(-43200), "proxyEndpoint": f"https://{ctx.account}.dkr.ecr.{ctx.region}.amazonaws.com"}]})
    if sub == "describe-repositories":
        names = _ids(o.get("repository-names"))
        data = [r for r in repos if not names or r["repositoryName"] in names]
        if names and len(data) < len(names):
            raise aerr("RepositoryNotFoundException", ctx.op, f"The repository with name '{names[0]}' does not exist in the registry with id '{ctx.account}'")
        return ctx.out({"repositories": [{k: v for k, v in r.items() if k != "images"} for r in data]})
    if sub == "create-repository":
        n = req(o, "repository-name")
        ctx.can_write("ecr:CreateRepository", f"arn:aws:ecr:{ctx.region}:{ctx.account}:repository/{n}")
        if any(r["repositoryName"] == n for r in repos):
            raise aerr("RepositoryAlreadyExistsException", ctx.op, f"The repository with name '{n}' already exists in the registry with id '{ctx.account}'")
        scan = shorthand(o["image-scanning-configuration"]) if o.get("image-scanning-configuration") else {"scanOnPush": False}
        r = ctx.add("ecr", {"repositoryName": n, "registryId": ctx.account, "repositoryArn": f"arn:aws:ecr:{ctx.region}:{ctx.account}:repository/{n}",
                            "repositoryUri": f"{ctx.account}.dkr.ecr.{ctx.region}.amazonaws.com/{n}", "createdAt": now_iso(),
                            "imageTagMutability": o.get("image-tag-mutability", "MUTABLE"), "imageScanningConfiguration": scan,
                            "encryptionConfiguration": {"encryptionType": "AES256"}, "images": []})
        return ctx.out({"repository": {k: v for k, v in r.items() if k != "images"}})
    n = req(o, "repository-name")
    r = next((r for r in repos if r["repositoryName"] == n), None)
    if not r:
        raise aerr("RepositoryNotFoundException", ctx.op, f"The repository with name '{n}' does not exist in the registry with id '{ctx.account}'")

    def image():
        ref = shorthand(req(o, "image-id"))
        ref = ref[0] if isinstance(ref, list) else ref
        im = next((i for i in r["images"] if ref.get("imageTag") in i["imageTags"] or ref.get("imageDigest") == i["imageDigest"]), None)
        if not im:
            raise aerr("ImageNotFoundException", ctx.op, f"The image with imageId {{imageDigest:'null', imageTag:'{ref.get('imageTag')}'}} does not exist within the repository with name '{n}' in the registry with id '{ctx.account}'")
        return im
    if sub == "list-images":
        return ctx.out({"imageIds": [{"imageDigest": i["imageDigest"], "imageTag": t} for i in r["images"] for t in i["imageTags"]]})
    if sub == "describe-images":
        imgs = r["images"]
        if o.get("image-ids"):
            ids = [shorthand(x) for x in _ids(o["image-ids"])]
            ids = [y for x in ids for y in (x if isinstance(x, list) else [x])]
            imgs = [i for i in imgs if any(x.get("imageTag") in i["imageTags"] or x.get("imageDigest") == i["imageDigest"] for x in ids)]
        return ctx.out({"imageDetails": [{"registryId": ctx.account, "repositoryName": n, **{k: v for k, v in i.items() if k != "x-findings"},
                                          **({"imageScanStatus": {"status": "COMPLETE", "description": "The scan was completed successfully."},
                                              "imageScanFindingsSummary": {"findingSeverityCounts": {k: v for k, v in i["x-findings"].items() if v}}} if i.get("x-scanned", r["imageScanningConfiguration"].get("scanOnPush")) else {})}
                                         for i in imgs]})
    if sub == "start-image-scan":
        im = image()
        ctx.can_write("ecr:StartImageScan", r["repositoryArn"])
        im["x-scanned"] = True
        ctx.dirty = True
        return ctx.out({"registryId": ctx.account, "repositoryName": n, "imageId": {"imageDigest": im["imageDigest"], "imageTag": im["imageTags"][0]},
                        "imageScanStatus": {"status": "IN_PROGRESS"}})
    if sub == "describe-image-scan-findings":
        im = image()
        if not im.get("x-scanned") and not r["imageScanningConfiguration"].get("scanOnPush"):
            raise aerr("ScanNotFoundException", ctx.op, f"Image scan does not exist for the image with '{{imageDigest:'{im['imageDigest']}', imageTag:'{im['imageTags'][0]}'}}'")
        cves = []
        pk = [("openssl", "3.0.2-0ubuntu1.10"), ("libcurl4", "7.81.0-1ubuntu1.13"), ("zlib1g", "1:1.2.11"), ("glibc", "2.35-0ubuntu3.4"), ("libxml2", "2.9.13"),
              ("php8.3-common", "8.3.0"), ("golang.org/x/net", "0.17.0"), ("busybox", "1.36.1")]
        for sev, cnt in im["x-findings"].items():
            for j in range(cnt):
                p_ = pk[(j + len(sev)) % len(pk)]
                cves.append({"name": f"CVE-2024-{int(sha(sev + str(j) + n, 4), 16) % 9000 + 1000}", "severity": sev, "uri": "https://security-tracker.debian.org/tracker/",
                             "attributes": [{"key": "package_name", "value": p_[0]}, {"key": "package_version", "value": p_[1]}]})
        return ctx.out({"imageScanFindings": {"findings": cves, "findingSeverityCounts": {k: v for k, v in im["x-findings"].items() if v},
                                              "imageScanCompletedAt": now_iso(), "vulnerabilitySourceUpdatedAt": ago_iso(86400)},
                        "registryId": ctx.account, "repositoryName": n, "imageId": {"imageDigest": im["imageDigest"], "imageTag": im["imageTags"][0]},
                        "imageScanStatus": {"status": "COMPLETE", "description": "The scan was completed successfully."}})
    if sub == "batch-delete-image":
        ctx.can_write("ecr:BatchDeleteImage", r["repositoryArn"])
        ids = [shorthand(x) for x in _ids(req(o, "image-ids"))]
        ids = [y for x in ids for y in (x if isinstance(x, list) else [x])]
        deleted, failures = [], []
        for x in ids:
            im = next((i for i in r["images"] if x.get("imageTag") in i["imageTags"] or x.get("imageDigest") == i["imageDigest"]), None)
            if im:
                r["images"].remove(im)
                deleted.append({"imageDigest": im["imageDigest"], "imageTag": im["imageTags"][0]})
            else:
                failures.append({"imageId": x, "failureCode": "ImageNotFound", "failureReason": "Requested image not found"})
        ctx.dirty = True
        return ctx.out({"imageIds": deleted, "failures": failures})
    if sub == "put-image-tag-mutability":
        ctx.can_write("ecr:PutImageTagMutability", r["repositoryArn"])
        r["imageTagMutability"] = req(o, "image-tag-mutability")
        ctx.dirty = True
        return ctx.out({"registryId": ctx.account, "repositoryName": n, "imageTagMutability": r["imageTagMutability"]})
    if sub == "put-image-scanning-configuration":
        ctx.can_write("ecr:PutImageScanningConfiguration", r["repositoryArn"])
        r["imageScanningConfiguration"] = shorthand(req(o, "image-scanning-configuration"))
        ctx.dirty = True
        return ctx.out({"registryId": ctx.account, "repositoryName": n, "imageScanningConfiguration": r["imageScanningConfiguration"]})
    if sub == "delete-repository":
        ctx.can_write("ecr:DeleteRepository", r["repositoryArn"])
        if r["images"] and not o.get("force"):
            raise aerr("RepositoryNotEmptyException", ctx.op, f"The repository with name '{n}' in registry with id '{ctx.account}' cannot be deleted because it still contains images")
        W["ecr"].remove(r)
        ctx.dirty = True
        return ctx.out({"repository": {k: v for k, v in r.items() if k != "images"}})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== Step Functions
def _run_execution(ctx, sm, inp):
    """Ejecuta la máquina de estados contra el estado real: el pago va a la API de Apigee en eks-prod."""
    try:
        data = json.loads(inp or "{}")
    except ValueError:
        raise aerr("InvalidExecutionInput", ctx.op, "Invalid State Machine Execution Input: 'Unexpected character'")
    if sm["name"] == "order-fulfillment":
        if "orderId" not in data:
            return "FAILED", "ValidateOrder", "OrderRejected", "Pedido no válido", None
        rec = ctx.sess.store.get("cloud.eks", "eks-prod")
        rt = sum(1 for p in ctx.sess.store.list("Pod", "apigee", "eks-prod") if p["metadata"]["labels"].get("app") == "apigee-runtime" and k8s.pod_is_ready(p)) if rec else 0
        if rt == 0:
            return "FAILED", "ChargePayment", "States.TaskFailed", "HTTP 503 from https://api.tienda.example.com/v1/payments (3 reintentos agotados)", None
        return "SUCCEEDED", None, None, None, json.dumps({**data, "paid": True, "shipped": True})
    if sm["name"] == "nightly-db-snapshot":
        name = data.get("name")
        if not name:
            return "FAILED", "CreateSnapshot", "States.Runtime", "The JSONPath '$.name' specified for the field 'DbSnapshotIdentifier.$' could not be found in the input", None
        ctx.add("dbsnapshots", {"DBSnapshotIdentifier": name, "DBInstanceIdentifier": "tienda-prod", "SnapshotCreateTime": now_iso(), "Engine": "postgres",
                                "AllocatedStorage": 200, "Status": "creating", "SnapshotType": "manual", "Encrypted": True, "PercentProgress": 0})
        return "SUCCEEDED", None, None, None, json.dumps({"DbSnapshot": {"DbSnapshotIdentifier": name, "Status": "creating"}})
    try:
        d = json.loads(sm["definition"])
        if d.get("StartAt") not in d.get("States", {}):
            raise ValueError
    except ValueError:
        return "FAILED", None, "States.Runtime", "Invalid definition", None
    return "SUCCEEDED", None, None, None, inp


def svc_stepfunctions(ctx, sub, o):
    W = ctx.world()
    sms = ctx.items("sfn")
    if sub == "list-state-machines":
        return ctx.out({"stateMachines": [{"stateMachineArn": s_["stateMachineArn"], "name": s_["name"], "type": s_["type"], "creationDate": s_["creationDate"]} for s_ in sms]})
    if sub == "validate-state-machine-definition":
        try:
            d = json.loads(read_value(ctx.sess, req(o, "definition")))
        except ValueError as e:
            return ctx.out({"result": "FAIL", "diagnostics": [{"severity": "ERROR", "code": "INVALID_JSON_DESCRIPTION", "message": str(e), "location": "/"}]})
        diags = []
        if "StartAt" not in d:
            diags.append({"severity": "ERROR", "code": "SCHEMA_VALIDATION_FAILED", "message": "The field 'StartAt' is required but was missing", "location": "/"})
        elif d["StartAt"] not in d.get("States", {}):
            diags.append({"severity": "ERROR", "code": "MISSING_TRANSITION_TARGET", "message": f"Missing 'Next' target: {d['StartAt']}", "location": "/StartAt"})
        for n, s_ in (d.get("States") or {}).items():
            if s_.get("Next") and s_["Next"] not in d["States"]:
                diags.append({"severity": "ERROR", "code": "MISSING_TRANSITION_TARGET", "message": f"Missing 'Next' target: {s_['Next']}", "location": f"/States/{n}/Next"})
            if s_.get("Type") in ("Task", "Pass", "Wait", "Parallel", "Map") and not s_.get("Next") and not s_.get("End"):
                diags.append({"severity": "ERROR", "code": "SCHEMA_VALIDATION_FAILED", "message": f"State '{n}' must have 'Next' or 'End': true", "location": f"/States/{n}"})
        return ctx.out({"result": "FAIL" if diags else "OK", "diagnostics": diags})
    if sub == "create-state-machine":
        n = req(o, "name")
        ctx.can_write("states:CreateStateMachine", n)
        dfn = read_value(ctx.sess, req(o, "definition"))
        try:
            d = json.loads(dfn)
        except ValueError:
            raise aerr("InvalidDefinition", ctx.op, "Invalid State Machine Definition: 'SCHEMA_VALIDATION_FAILED'")
        if d.get("StartAt") not in d.get("States", {}):
            raise aerr("InvalidDefinition", ctx.op, f"Invalid State Machine Definition: 'MISSING_TRANSITION_TARGET: Missing 'Next' target: {d.get('StartAt')} at /StartAt'")
        arn = f"arn:aws:states:{ctx.region}:{ctx.account}:stateMachine:{n}"
        if any(s_["stateMachineArn"] == arn for s_ in sms):
            raise aerr("StateMachineAlreadyExists", ctx.op, f"State Machine Already Exists: '{arn}'")
        ctx.add("sfn", {"stateMachineArn": arn, "name": n, "type": o.get("type", "STANDARD"), "creationDate": now_iso(), "status": "ACTIVE", "roleArn": req(o, "role-arn"),
                        "definition": dfn, "loggingConfiguration": {"level": "OFF"}})
        return ctx.out({"stateMachineArn": arn, "creationDate": now_iso()})
    if sub in ("describe-execution", "get-execution-history", "stop-execution"):
        ea = req(o, "execution-arn")
        ex = next((e for e in ctx.items("executions") if e["executionArn"] == ea), None)
        if not ex:
            raise aerr("ExecutionDoesNotExist", ctx.op, f"Execution Does Not Exist: '{ea}'")
        if sub == "describe-execution":
            return ctx.out({k: v for k, v in ex.items() if v is not None})
        if sub == "stop-execution":
            ctx.can_write("states:StopExecution", ea)
            if ex["status"] != "RUNNING":
                raise aerr("ExecutionDoesNotExist", ctx.op, "Execution is not running")
            ex["status"] = "ABORTED"
            ctx.dirty = True
            return ctx.out({"stopDate": now_iso()})
        evs = [{"timestamp": ex["startDate"], "type": "ExecutionStarted", "id": 1, "previousEventId": 0, "executionStartedEventDetails": {"input": ex["input"]}}]
        order = ["ValidateOrder", "ChargePayment", "ShipOrder"]
        i = 2
        for stn in order:
            evs.append({"timestamp": ex["startDate"], "type": "TaskStateEntered", "id": i, "previousEventId": i - 1, "stateEnteredEventDetails": {"name": stn}})
            i += 1
            if ex.get("x-failed-state") == stn:
                if stn == "ChargePayment":
                    for r_ in range(3):
                        evs.append({"timestamp": ex["startDate"], "type": "TaskFailed", "id": i, "previousEventId": i - 1,
                                    "taskFailedEventDetails": {"error": "States.TaskFailed", "cause": ex.get("cause"), "resourceType": "http", "resource": "invoke"}})
                        i += 1
                evs.append({"timestamp": ex["stopDate"], "type": "ExecutionFailed", "id": i, "previousEventId": i - 1, "executionFailedEventDetails": {"error": ex.get("error"), "cause": ex.get("cause")}})
                break
            evs.append({"timestamp": ex["startDate"], "type": "TaskSucceeded", "id": i, "previousEventId": i - 1})
            i += 1
        else:
            evs.append({"timestamp": ex["stopDate"], "type": "ExecutionSucceeded", "id": i, "previousEventId": i - 1, "executionSucceededEventDetails": {"output": ex.get("output")}})
        return ctx.out({"events": evs[::-1] if o.get("reverse-order") else evs})
    sa = req(o, "state-machine-arn")
    sm = next((s_ for s_ in sms if s_["stateMachineArn"] == sa), None)
    if not sm:
        raise aerr("StateMachineDoesNotExist", ctx.op, f"State Machine Does Not Exist: '{sa}'")
    if sub == "describe-state-machine":
        return ctx.out(sm)
    if sub == "list-executions":
        exs = [e for e in ctx.items("executions") if e["stateMachineArn"] == sa and (not o.get("status-filter") or e["status"] == o["status-filter"])]
        return ctx.out({"executions": [{k: e[k] for k in ("executionArn", "stateMachineArn", "name", "status", "startDate", "stopDate")} for e in sorted(exs, key=lambda e: e["startDate"], reverse=True)]})
    if sub == "start-execution":
        ctx.can_write("states:StartExecution", sa)
        name = o.get("name") or det_uuid(sa + now_iso() + str(len(W["executions"])))
        inp = read_value(ctx.sess, o.get("input") or "{}")
        ea = f"arn:aws:states:{ctx.region}:{ctx.account}:execution:{sm['name']}:{name}"
        if any(e["executionArn"] == ea for e in W["executions"]):
            raise aerr("ExecutionAlreadyExists", ctx.op, f"Execution Already Exists: '{ea}'")
        st, failed, err, cause, out = _run_execution(ctx, sm, inp)
        ctx.add("executions", {"executionArn": ea, "stateMachineArn": sa, "name": name, "status": st, "startDate": now_iso(), "stopDate": now_iso(), "input": inp,
                               "output": out, "x-failed-state": failed, "error": err, "cause": cause})
        return ctx.out({"executionArn": ea, "startDate": now_iso()})
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== Costes (Cost Explorer / Budgets)
PRICE = {"m6i.xlarge": 0.214, "m6i.large": 0.107, "t3.micro": 0.0114, "db.r6g.large": 0.258, "db.t4g.medium": 0.072, "db.t4g.small": 0.036}


def _daily_costs(ctx, acct):
    """Coste diario aproximado por servicio, calculado a partir de los recursos reales del mundo."""
    sess = ctx.sess
    W = ctx.world()
    eks = [r for r in sess.store.list("cloud.eks") if r["account"] == acct]
    nodes = [(n, r) for r in eks for n in sess.store.list("Node", "", r["name"])]
    c_ = {}
    c_["Amazon Elastic Kubernetes Service"] = 0.10 * 24 * len(eks) + sum(0.60 * 24 for r in eks if _minor(r["version"]) < 29)
    c_["Amazon Elastic Compute Cloud - Compute"] = sum(PRICE.get(n["metadata"]["labels"].get("node.kubernetes.io/instance-type"), 0.2) * 24 for n, _ in nodes) + \
        sum(PRICE["t3.micro"] * 24 for i in W["instances"] if i["_acct"] == acct and i["State"]["Name"] == "running")
    c_["EC2 - Other"] = sum(0.045 * 24 + 6.2 for x in W["natgws"] if x["_acct"] == acct) + len(nodes) * 50 * 0.088 / 30
    c_["Amazon Elastic Load Balancing"] = sum(0.0252 * 24 + 1.1 for x in W["lbs"] if x["_acct"] == acct)
    c_["Amazon Relational Database Service"] = sum(PRICE.get(d["DBInstanceClass"], 0.1) * 24 * (2 if d["MultiAZ"] else 1) + d["AllocatedStorage"] * 0.133 / 30
                                                   for d in W["rds"] if d["_acct"] == acct)
    c_["Amazon Simple Storage Service"] = sum(sum(o_["Size"] for o_ in b["Objects"].values()) / 1024 ** 3 * 0.023 / 30 + 0.4 for b in W["buckets"] if b["_acct"] == acct)
    c_["AmazonCloudWatch"] = sum(g["storedBytes"] / 1024 ** 3 * 0.03 / 30 + 1.5 for g in W["loggroups"] if g["_acct"] == acct) + \
        sum(0.1 / 30 for a in W["alarms"] if a["_acct"] == acct) + sum(0.0012 * 288 for x in W["canaries"] if x["_acct"] == acct and x["Status"]["State"] == "RUNNING")
    c_["AWS Secrets Manager"] = sum(0.40 / 30 for s_ in W["secrets"] if s_["_acct"] == acct)
    c_["AWS Key Management Service"] = sum(1.0 / 30 for k in W["kms"] if k["_acct"] == acct)
    c_["Amazon Route 53"] = sum(0.50 / 30 for z in W["zones"] if z["_acct"] == acct) + (0.8 if acct == AWS_PROD else 0.1)
    c_["Amazon API Gateway"] = 14.2 if acct == AWS_PROD else 0.3
    c_["AWS Step Functions"] = 0.9 if acct == AWS_PROD else 0.0
    c_["Amazon EC2 Container Registry (ECR)"] = sum(sum(i["imageSizeInBytes"] for i in r["images"]) / 1024 ** 3 * 0.10 / 30 for r in W["ecr"] if r["_acct"] == acct)
    return {k: round(v, 4) for k, v in c_.items() if v > 0}


def svc_ce(ctx, sub, o):
    if sub not in ("get-cost-and-usage", "get-cost-forecast", "get-dimension-values"):
        raise usage_err(f"argument operation: Invalid choice: '{sub}'")
    daily = _daily_costs(ctx, ctx.account)
    if sub == "get-dimension-values":
        return ctx.out({"DimensionValues": [{"Value": k, "Attributes": {}} for k in daily], "ReturnSize": len(daily), "TotalSize": len(daily)})
    tp = shorthand(req(o, "time-period"))
    try:
        import datetime as _dt
        start, end = _dt.date.fromisoformat(str(tp["Start"])), _dt.date.fromisoformat(str(tp["End"]))
    except (KeyError, ValueError, TypeError):
        raise aerr("ValidationException", ctx.op, "Start date (and hour) should be before end date (and hour)")
    if end <= start:
        raise aerr("ValidationException", ctx.op, "Start date (and hour) should be before end date (and hour)")
    if sub == "get-cost-forecast":
        total = sum(daily.values()) * (end - start).days
        return ctx.out({"Total": {"Amount": f"{total:.2f}", "Unit": "USD"}, "ForecastResultsByTime": [{"TimePeriod": {"Start": str(start), "End": str(end)}, "MeanValue": f"{total:.2f}"}]})
    gran = o.get("granularity") or "MONTHLY"
    metrics = _ids(o.get("metrics")) or ["UnblendedCost"]
    gb = [shorthand(g) for g in _ids(o.get("group-by"))]
    by_service = any((g or {}).get("Key") == "SERVICE" for g in gb if isinstance(g, dict))
    flt = jparam(ctx.sess, o["filter"], "filter") if o.get("filter") else None
    services = list(daily)
    if flt and flt.get("Dimensions", {}).get("Key") == "SERVICE":
        services = [s_ for s_ in services if s_ in flt["Dimensions"].get("Values", [])]
    import datetime as _dt
    periods = []
    cur = start
    while cur < end:
        if gran == "DAILY":
            nxt = cur + _dt.timedelta(days=1)
        else:
            nxt = (cur.replace(day=1) + _dt.timedelta(days=32)).replace(day=1)
        nxt = min(nxt, end)
        periods.append((cur, nxt))
        cur = nxt
    res = []
    for a, b in periods:
        days = (b - a).days
        if by_service:
            groups = [{"Keys": [s_], "Metrics": {m: {"Amount": f"{daily[s_] * days:.10f}", "Unit": "USD"} for m in metrics}} for s_ in services]
            res.append({"TimePeriod": {"Start": str(a), "End": str(b)}, "Total": {}, "Groups": groups, "Estimated": b >= now().date()})
        else:
            tot = sum(daily[s_] for s_ in services) * days
            res.append({"TimePeriod": {"Start": str(a), "End": str(b)}, "Total": {m: {"Amount": f"{tot:.10f}", "Unit": "USD"} for m in metrics}, "Groups": [],
                        "Estimated": b >= now().date()})
    return ctx.out({"GroupDefinitions": [g for g in gb if isinstance(g, dict)], "ResultsByTime": res, "DimensionValueAttributes": []})


def svc_budgets(ctx, sub, o):
    acct = req(o, "account-id")
    if acct != ctx.account:
        raise aerr("AccessDeniedException", ctx.op, f"User: {ctx.arn} is not authorized to perform: budgets:ViewBudget on resource: arn:aws:budgets::{acct}:budget/*")
    W = ctx.world()
    buds = [b for b in W["budgets"] if b["_acct"] == acct]
    daily = sum(_daily_costs(ctx, acct).values())
    day = now().day
    for b in buds:
        b["CalculatedSpend"] = {"ActualSpend": {"Amount": f"{daily * day:.2f}", "Unit": "USD"}, "ForecastedSpend": {"Amount": f"{daily * 31:.2f}", "Unit": "USD"}}
        b["TimePeriod"] = {"Start": now().strftime("%Y-%m-01T00:00:00Z"), "End": "2087-06-15T00:00:00Z"}
    if sub == "describe-budgets":
        return ctx.out({"Budgets": buds})
    if sub == "describe-budget":
        n = req(o, "budget-name")
        b = next((b for b in buds if b["BudgetName"] == n), None)
        if not b:
            raise aerr("NotFoundException", ctx.op, f"Unable to get budget: {n} - the budget doesn't exist.")
        return ctx.out({"Budget": b})
    if sub == "create-budget":
        ctx.can_write("budgets:ModifyBudget", "*")
        b = jparam(ctx.sess, req(o, "budget"), "budget")
        if any(x["BudgetName"] == b.get("BudgetName") for x in buds):
            raise aerr("DuplicateRecordException", ctx.op, f"Error creating budget: {b.get('BudgetName')} - the budget already exists.")
        ctx.add("budgets", {"BudgetName": b.get("BudgetName"), "BudgetType": b.get("BudgetType", "COST"), "TimeUnit": b.get("TimeUnit", "MONTHLY"),
                            "BudgetLimit": b.get("BudgetLimit", {"Amount": "100", "Unit": "USD"})}, glob=True)
        return ""
    raise usage_err(f"argument operation: Invalid choice: '{sub}'")


# ================================================================== comando aws
SERVICES = {
    "sts": (svc_sts, ["get-caller-identity", "assume-role", "decode-authorization-message", "get-session-token"]),
    "eks": (svc_eks, ["list-clusters", "describe-cluster", "update-kubeconfig", "get-token", "list-nodegroups", "describe-nodegroup", "create-nodegroup",
                      "update-nodegroup-config", "update-nodegroup-version", "delete-nodegroup", "update-cluster-version", "update-cluster-config",
                      "list-updates", "describe-update", "list-addons", "describe-addon", "create-addon", "update-addon", "delete-addon",
                      "describe-addon-versions", "list-access-entries", "describe-access-entry", "create-access-entry", "delete-access-entry",
                      "associate-access-policy", "disassociate-access-policy", "list-associated-access-policies", "list-access-policies",
                      "associate-identity-provider-config", "list-identity-provider-configs", "describe-identity-provider-config",
                      "disassociate-identity-provider-config", "list-fargate-profiles", "delete-cluster"]),
    "iam": (svc_iam, ["list-roles", "get-role", "create-role", "delete-role", "update-assume-role-policy", "list-attached-role-policies", "attach-role-policy",
                      "detach-role-policy", "list-role-policies", "get-role-policy", "put-role-policy", "list-policies", "get-policy", "get-policy-version",
                      "create-policy", "delete-policy", "list-entities-for-policy", "list-open-id-connect-providers", "get-open-id-connect-provider",
                      "create-open-id-connect-provider", "delete-open-id-connect-provider", "list-users", "list-access-keys", "update-access-key",
                      "delete-access-key", "get-access-key-last-used", "list-attached-user-policies", "list-account-aliases", "generate-credential-report",
                      "get-credential-report", "simulate-principal-policy"]),
    "ec2": (svc_ec2, ["describe-vpcs", "describe-subnets", "describe-security-groups", "authorize-security-group-ingress", "revoke-security-group-ingress",
                      "describe-instances", "start-instances", "stop-instances", "reboot-instances", "terminate-instances", "modify-instance-metadata-options",
                      "describe-nat-gateways", "describe-route-tables", "describe-internet-gateways", "describe-vpc-endpoints", "describe-network-interfaces",
                      "describe-volumes", "describe-availability-zones", "describe-regions"]),
    "elbv2": (svc_elbv2, ["describe-load-balancers", "describe-target-groups", "describe-target-health", "describe-listeners", "modify-listener", "describe-tags"]),
    "route53": (svc_route53, ["list-hosted-zones", "list-hosted-zones-by-name", "get-hosted-zone", "list-resource-record-sets", "change-resource-record-sets",
                              "get-change", "test-dns-answer", "list-health-checks"]),
    "acm": (svc_acm, ["list-certificates", "describe-certificate", "get-certificate", "request-certificate", "import-certificate", "renew-certificate", "delete-certificate"]),
    "cloudwatch": (svc_cloudwatch, ["describe-alarms", "put-metric-alarm", "delete-alarms", "set-alarm-state", "describe-alarm-history", "list-metrics", "get-metric-statistics"]),
    "logs": (None, ["describe-log-groups", "describe-log-streams", "tail", "filter-log-events", "get-log-events", "put-retention-policy", "create-log-group",
                    "delete-log-group", "start-query", "get-query-results"]),
    "synthetics": (svc_synthetics, ["describe-canaries", "describe-canaries-last-run", "get-canary", "get-canary-runs", "start-canary", "stop-canary"]),
    "apigateway": (svc_apigateway, ["get-rest-apis", "get-rest-api", "get-resources", "get-stages", "get-stage", "get-deployments", "create-deployment", "get-account"]),
    "apigatewayv2": (svc_apigatewayv2, ["get-apis", "get-api", "get-routes", "get-route", "create-route", "delete-route", "get-authorizers", "get-authorizer",
                                        "update-authorizer", "get-stages", "get-integrations"]),
    "rds": (svc_rds, ["describe-db-instances", "describe-db-snapshots", "create-db-snapshot", "delete-db-snapshot", "restore-db-instance-from-db-snapshot",
                      "modify-db-instance", "reboot-db-instance", "delete-db-instance", "describe-events", "describe-db-clusters"]),
    "s3": (None, ["ls", "cp", "mv", "rm", "sync", "mb", "rb", "presign"]),
    "s3api": (svc_s3api, ["list-buckets", "create-bucket", "list-objects-v2", "list-objects", "head-object", "get-object", "put-object", "delete-object",
                          "get-bucket-location", "get-bucket-versioning", "put-bucket-versioning", "get-bucket-encryption", "put-bucket-encryption",
                          "get-public-access-block", "put-public-access-block", "get-bucket-policy", "get-bucket-policy-status", "put-bucket-policy",
                          "delete-bucket-policy", "get-bucket-lifecycle-configuration", "put-bucket-lifecycle-configuration"]),
    "secretsmanager": (svc_secretsmanager, ["list-secrets", "describe-secret", "get-secret-value", "create-secret", "put-secret-value", "update-secret",
                                            "rotate-secret", "list-secret-version-ids", "delete-secret", "restore-secret"]),
    "kms": (svc_kms, ["list-keys", "list-aliases", "describe-key", "create-key", "create-alias", "encrypt", "decrypt", "get-key-rotation-status",
                      "enable-key-rotation", "disable-key-rotation", "enable-key", "disable-key", "schedule-key-deletion", "cancel-key-deletion"]),
    "ecr": (svc_ecr, ["get-login-password", "get-authorization-token", "describe-repositories", "create-repository", "delete-repository", "list-images",
                      "describe-images", "start-image-scan", "describe-image-scan-findings", "batch-delete-image", "put-image-tag-mutability",
                      "put-image-scanning-configuration"]),
    "stepfunctions": (svc_stepfunctions, ["list-state-machines", "describe-state-machine", "create-state-machine", "validate-state-machine-definition",
                                          "start-execution", "list-executions", "describe-execution", "get-execution-history", "stop-execution"]),
    "ce": (svc_ce, ["get-cost-and-usage", "get-cost-forecast", "get-dimension-values"]),
    "budgets": (svc_budgets, ["describe-budgets", "describe-budget", "create-budget"]),
}
ALIASES = {"states": "stepfunctions", "sfn": "stepfunctions", "elb": "elbv2"}


@command("aws", help="AWS CLI v2: sts, eks, iam, ec2, elbv2, route53, acm, cloudwatch, logs, synthetics, apigateway(v2), rds, s3/s3api, secretsmanager, kms, ecr, stepfunctions, ce, budgets",
         area=A, usage="aws sso login | aws sts get-caller-identity | aws eks list-clusters --profile prod --region us-east-1 | "
                       "aws eks update-kubeconfig --name eks-dev | aws ec2 describe-instances --query 'Reservations[].Instances[].PrivateDnsName' --output text")
def aws(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("aws: command not found", 127)
    if not args or args[0] in ("help", "-h", "--help"):
        return ("AWS()\n\nNAME\n       aws -\n\nDESCRIPTION\n       The  AWS  Command  Line  Interface is a unified tool to manage your AWS services.\n\n"
                "SYNOPSIS\n          aws [options] <command> <subcommand> [parameters]\n\nOPTIONS\n       --profile, --region, --output (json|text|table|yaml), --query (JMESPath), --no-cli-pager\n\n"
                "AVAILABLE SERVICES\n       o " + "\n\n       o ".join(sorted(list(SERVICES) + ["configure", "sso"])) +
                "\n\n(simulador) Perfiles: default -> tienda-nonprod (111122223333), prod -> tienda-prod (444455556666). Empieza por 'aws sso login' o 'aws configure'.")
    if args[0] == "--version":
        return CLI_VERSION
    pos, o = parse_args(args)
    if not pos:
        raise usage_err("the following arguments are required: command")
    svc = ALIASES.get(pos[0], pos[0])
    sub = pos[1] if len(pos) > 1 else None
    rest = pos[2:]
    if svc == "configure":
        return aws_configure(sess, pos[1:], o)
    if svc == "sso":
        return aws_sso(sess, pos[1:], o)
    if svc not in SERVICES:
        from ..util import close_matches
        sug = close_matches(svc, list(SERVICES) + ["configure", "sso"])
        raise usage_err(f"argument command: Invalid choice, valid choices are:\n\n" + " | ".join(sorted(SERVICES)) +
                        (f"\n\nInvalid choice: '{svc}', maybe you meant:\n\n  * {sug[0]}" if sug else ""))
    fn, subs = SERVICES[svc]
    if sub in (None, "help"):
        return f"{svc.upper()}()\n\nAVAILABLE COMMANDS\n       o " + "\n\n       o ".join(subs)
    if sub not in subs:
        from ..util import close_matches
        sug = close_matches(sub, subs)
        raise usage_err(f"argument operation: Invalid choice, valid choices are:\n\n" + " | ".join(subs) +
                        (f"\n\nInvalid choice: '{sub}', maybe you meant:\n\n  * {sug[0]}" if sug else ""))
    if "help" in rest:
        return f"{sub}()\n\n(simulador) consulta 'aws {svc} {sub}' con sus parámetros habituales; usa --query y --output para filtrar."
    ctx = Ctx(sess, o, svc, sub)
    if svc == "s3":
        res = svc_s3(ctx, sub, o, rest)
    elif svc == "logs":
        res = svc_logs(ctx, sub, o, rest)
    else:
        if svc == "s3api" and sub == "get-object" and rest:
            o["_pos"] = rest
        res = fn(ctx, sub, o)
    if ctx.dirty:
        ctx.save()
    return res
