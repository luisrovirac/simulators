"""Observabilidad: métricas Prometheus derivadas del estado, PromQL (subconjunto), alertas, LogQL (subconjunto),
promtool, amtool, logcli, grafana-cli, jq y yq."""
import json
import re

import yaml

from . import command
from ._ds import locate
from .. import k8s
from ..util import Fail, Result, parse_flags, now_iso, ago_iso, rand_suffix, table, b64e
from .linux import join

A = "Observabilidad"


class PromError(Exception):
    pass


# ------------------------------------------------------------------ catálogo de métricas
def env_clusters(cluster):
    env = k8s.cluster_env(cluster)
    return [f"aks-{env}", f"gke-{env}"]


def series(sess, cluster):
    st = sess.store
    out = []

    def add(name, labels, value):
        out.append(({"__name__": name, **labels}, float(value)))
    for cl in env_clusters(cluster):
        base = {"cluster": cl}
        for n in st.list("Node", "", cl):
            for c_ in n["status"]["conditions"]:
                for s in ("true", "false"):
                    add("kube_node_status_condition", {**base, "node": n["_name"], "condition": c_["type"], "status": s},
                        1 if c_["status"].lower() == s else 0)
            from .system import node_disk
            size, used = node_disk(n)
            add("node_filesystem_size_bytes", {**base, "node": n["_name"], "mountpoint": "/"}, size * 1024 ** 3)
            add("node_filesystem_avail_bytes", {**base, "node": n["_name"], "mountpoint": "/"}, max(0, size - used) * 1024 ** 3)
            add("kube_node_spec_unschedulable", {**base, "node": n["_name"]}, 1 if n["spec"].get("unschedulable") else 0)
        for p in st.list("Pod", None, cl):
            pl = {**base, "namespace": p["_ns"], "pod": p["_name"]}
            phase = p["status"].get("phase", "Pending")
            for ph in ("Running", "Pending", "Failed", "Succeeded"):
                add("kube_pod_status_phase", {**pl, "phase": ph}, 1 if ph == phase else 0)
            ctr = p["spec"]["containers"][0]["name"]
            cl_ = {**pl, "container": ctr}
            r = k8s.pod_restarts(p)
            add("kube_pod_container_status_restarts_total", cl_, r)
            d = p["x-sim"].get("diag") or {}
            if d.get("state") in ("waiting", "crash"):
                add("kube_pod_container_status_waiting_reason", {**cl_, "reason": d.get("reason") or "CrashLoopBackOff"}, 1)
            if d.get("last"):
                add("kube_pod_container_status_last_terminated_reason", {**cl_, "reason": d["last"]}, 1)
            add("kube_pod_container_status_ready", cl_, 1 if k8s.pod_is_ready(p) else 0)
            cpu, mem = k8s.pod_usage(st, cl, p)
            add("container_memory_working_set_bytes", cl_, mem * 1024 * 1024)
            add("container_cpu_usage_seconds_total", cl_, cpu / 1000)
            lim = p["spec"]["containers"][0].get("resources", {}).get("limits", {}).get("memory")
            if lim:
                from ..util import mem_to_mi
                add("kube_pod_container_resource_limits", {**cl_, "resource": "memory", "unit": "byte"}, mem_to_mi(lim) * 1024 * 1024)
        for kind in k8s.WORKLOADS:
            for w in st.list(kind, None, cl):
                key = "deployment" if kind == "Deployment" else "statefulset"
                wl = {**base, "namespace": w["_ns"], key: w["_name"]}
                add(f"kube_{key}_spec_replicas" if kind == "Deployment" else "kube_statefulset_replicas", wl, w["spec"].get("replicas", 0))
                add(f"kube_{key}_status_replicas_available" if kind == "Deployment" else "kube_statefulset_status_replicas_ready", wl,
                    w["status"].get("availableReplicas", w["status"].get("readyReplicas", 0)))
                xs = w.get("x-sim", {})
                if xs.get("rps"):
                    ld = k8s.workload_load(st, cl, w)
                    sl = {**base, "namespace": w["_ns"], "service": w["_name"]}
                    add("http_requests:rate5m", sl, ld["rps"] if ld["ready"] else 0)
                    add("http_requests:error_ratio", sl, ld["error_rate"])
                    add("http_request_duration_seconds:p95", sl, ld["p95"])
                    add("http_requests_total", {**sl, "code": "200"}, int(ld["rps"] * 86400 * (1 - ld["error_rate"])))
                    add("http_requests_total", {**sl, "code": "500"}, int(ld["rps"] * 86400 * ld["error_rate"]))
        for h in st.list("HorizontalPodAutoscaler", None, cl):
            add("kube_horizontalpodautoscaler_status_current_replicas", {**base, "namespace": h["_ns"], "horizontalpodautoscaler": h["_name"]},
                h.get("status", {}).get("currentReplicas", 0))
            add("kube_horizontalpodautoscaler_spec_max_replicas", {**base, "namespace": h["_ns"], "horizontalpodautoscaler": h["_name"]}, h["spec"]["maxReplicas"])
        my = st.get("mysql.server", "mysql", "data", cl)
        mysql_sts = st.get("StatefulSet", "mysql", "data", cl)
        if my:
            ml = {**base, "instance": "mysql-0"}
            up = 1 if mysql_sts and mysql_sts["status"].get("readyReplicas", 0) else 0
            add("mysql_up", ml, up)
            if up:
                add("mysql_global_status_threads_connected", ml, my["threads_connected"])
                add("mysql_global_variables_max_connections", ml, my["variables"]["max_connections"])
                add("mysql_global_status_slow_queries", ml, my["status"]["Slow_queries"])
        rd = st.get("redis.server", "redis", "data", cl)
        if rd:
            rl = {**base, "instance": "redis-0"}
            add("redis_up", rl, 1)
            add("redis_memory_used_bytes", rl, rd["used_memory"])
            add("redis_memory_max_bytes", rl, rd["config"]["maxmemory"])
            add("redis_evicted_keys_total", rl, rd["stats"]["evicted_keys"])
            add("redis_connected_clients", rl, rd["stats"]["connected_clients"])
        rq = st.get("rabbitmq.server", "rabbitmq", "data", cl)
        if rq:
            for vh, v in rq["vhosts"].items():
                for qn, q in v["queues"].items():
                    ql = {**base, "vhost": vh, "queue": qn}
                    add("rabbitmq_queue_messages", ql, q["messages"])
                    add("rabbitmq_queue_messages_unacked", ql, q.get("unacked", 0))
                    add("rabbitmq_queue_consumers", ql, q["consumers"])
        for job in ("kubernetes-pods", "kube-state-metrics", "node-exporter"):
            add("up", {**base, "job": job, "instance": f"{job}-0"}, 1)
    return out


# ------------------------------------------------------------------ PromQL
TOKEN = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?(?:e[+-]?\d+)?)|(?P<str>\"(?:[^\"\\]|\\.)*\"|'[^']*')|(?P<range>\[\d+[smhdw]\])|"
                   r"(?P<op>==|!=|>=|<=|=~|!~|[-+*/%><(){},=])|(?P<id>[A-Za-z_:][\w:]*))")
AGGS = {"sum", "avg", "max", "min", "count", "topk", "bottomk"}
FUNCS = {"rate", "irate", "increase", "delta", "abs", "absent", "histogram_quantile", "avg_over_time", "max_over_time", "min_over_time",
         "sum_over_time", "count_over_time", "clamp_min", "clamp_max", "round", "ceil", "floor", "scalar", "vector", "time", "sort", "sort_desc", "label_replace"}


def tokenize(s):
    pos, out = 0, []
    s = s.strip()
    while pos < len(s):
        m = TOKEN.match(s, pos)
        if not m or m.end() == pos:
            raise PromError(f'1:{pos + 1}: parse error: unexpected character: \'{s[pos]}\'')
        for k, v in m.groupdict().items():
            if v is not None:
                out.append((k, v))
                break
        pos = m.end()
        while pos < len(s) and s[pos].isspace():
            pos += 1
    return out


class P:
    def __init__(self, s, data):
        self.t = tokenize(s)
        self.i = 0
        self.data = data
        self.src = s

    def peek(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else (None, None)

    def take(self, val=None):
        tok = self.peek()
        if tok[0] is None:
            raise PromError(f"1:{len(self.src)}: parse error: unexpected end of input")
        if val is not None and tok[1] != val:
            raise PromError(f"1:{self.i}: parse error: unexpected \"{tok[1]}\", expected \"{val}\"")
        self.i += 1
        return tok

    def parse(self):
        v = self.cmp()
        if self.peek()[0] is not None:
            raise PromError(f"1:{self.i}: parse error: unexpected \"{self.peek()[1]}\"")
        return v

    def cmp(self):
        left = self.add()
        while self.peek()[1] in ("==", "!=", ">", "<", ">=", "<=") or self.peek()[1] in ("and", "or", "unless"):
            op = self.take()[1]
            is_bool = False
            if self.peek()[1] == "bool":
                self.take()
                is_bool = True
            right = self.add()
            left = binop(op, left, right, is_bool)
        return left

    def add(self):
        left = self.mul()
        while self.peek()[1] in ("+", "-"):
            op = self.take()[1]
            left = binop(op, left, self.mul())
        return left

    def mul(self):
        left = self.unary()
        while self.peek()[1] in ("*", "/", "%"):
            op = self.take()[1]
            left = binop(op, left, self.unary())
        return left

    def unary(self):
        if self.peek()[1] == "-":
            self.take()
            return binop("*", -1.0, self.unary())
        return self.primary()

    def labels_list(self):
        self.take("(")
        out = []
        while self.peek()[1] != ")":
            out.append(self.take()[1])
            if self.peek()[1] == ",":
                self.take()
        self.take(")")
        return out

    def primary(self):
        typ, val = self.peek()
        if typ == "num":
            self.take()
            return float(val)
        if typ == "str":
            self.take()
            return val[1:-1]
        if val == "(":
            self.take()
            v = self.cmp()
            self.take(")")
            return v
        if val == "{":
            return self.selector(None)
        if typ == "id" and val in AGGS:
            self.take()
            grouping, mode = None, "by"
            if self.peek()[1] in ("by", "without"):
                mode = self.take()[1]
                grouping = self.labels_list()
            self.take("(")
            param = None
            if val in ("topk", "bottomk"):
                param = self.cmp()
                self.take(",")
            inner = self.cmp()
            self.take(")")
            if self.peek()[1] in ("by", "without"):
                mode = self.take()[1]
                grouping = self.labels_list()
            return aggregate(val, inner, grouping, mode, param)
        if typ == "id" and val in FUNCS and self.peek(1)[1] == "(":
            self.take()
            self.take("(")
            args = []
            while self.peek()[1] != ")":
                args.append(self.cmp())
                if self.peek()[1] == ",":
                    self.take()
            self.take(")")
            return func(val, args)
        if typ == "id":
            self.take()
            return self.selector(val)
        raise PromError(f"1:{self.i + 1}: parse error: unexpected {val!r}")

    def selector(self, name):
        matchers = []
        if self.peek()[1] == "{":
            self.take("{")
            while self.peek()[1] != "}":
                lab = self.take()[1]
                op = self.take()[1]
                if op not in ("=", "!=", "=~", "!~"):
                    raise PromError(f"unexpected {op} in label matching, expected one of =, !=, =~, !~")
                v = self.take()
                if v[0] != "str":
                    raise PromError(f"unexpected identifier {v[1]!r} in label matching, expected string")
                matchers.append((lab, op, v[1][1:-1]))
                if self.peek()[1] == ",":
                    self.take()
            self.take("}")
        rng = None
        if self.peek()[0] == "range":
            rng = self.take()[1]
        if name is None and not matchers:
            raise PromError("vector selector must contain at least one non-empty matcher")
        res = []
        for labels, value in self.data:
            if name and labels["__name__"] != name:
                continue
            ok = True
            for lab, op, v in matchers:
                actual = labels.get(lab, "")
                if op == "=" and actual != v or op == "!=" and actual == v or op == "=~" and not re.fullmatch(v, actual) or op == "!~" and re.fullmatch(v, actual):
                    ok = False
                    break
            if ok:
                res.append((dict(labels), value))
        return ("range", res) if rng else res


def _sig(labels, on=None):
    return tuple(sorted((k, v) for k, v in labels.items() if k != "__name__" and (on is None or k in on)))


def binop(op, a, b, is_bool=False):
    if isinstance(a, tuple) or isinstance(b, tuple):
        raise PromError("binary expression must contain only scalar and instant vector types (usa rate()/increase() sobre rangos)")
    f = {"+": lambda x, y: x + y, "-": lambda x, y: x - y, "*": lambda x, y: x * y, "/": lambda x, y: x / y if y else float("nan"),
         "%": lambda x, y: x % y if y else float("nan"), "==": lambda x, y: x == y, "!=": lambda x, y: x != y, ">": lambda x, y: x > y,
         "<": lambda x, y: x < y, ">=": lambda x, y: x >= y, "<=": lambda x, y: x <= y}
    cmp = op in ("==", "!=", ">", "<", ">=", "<=")
    if op in ("and", "or", "unless"):
        bs = {_sig(l) for l, _ in b}
        if op == "and":
            return [(l, v) for l, v in a if _sig(l) in bs]
        if op == "unless":
            return [(l, v) for l, v in a if _sig(l) not in bs]
        as_ = {_sig(l) for l, _ in a}
        return a + [(l, v) for l, v in b if _sig(l) not in as_]
    if isinstance(a, float) and isinstance(b, float):
        r = f[op](a, b)
        return float(r)
    if isinstance(a, float):
        out = []
        for l, v in b:
            r = f[op](a, v)
            if cmp:
                if is_bool:
                    out.append(({k: x for k, x in l.items() if k != "__name__"}, float(r)))
                elif r:
                    out.append((l, v))
            else:
                out.append(({k: x for k, x in l.items() if k != "__name__"}, r))
        return out
    if isinstance(b, float):
        out = []
        for l, v in a:
            r = f[op](v, b)
            if cmp:
                if is_bool:
                    out.append(({k: x for k, x in l.items() if k != "__name__"}, float(r)))
                elif r:
                    out.append((l, v))
            else:
                out.append(({k: x for k, x in l.items() if k != "__name__"}, r))
        return out
    idx = {}
    for l, v in b:
        idx[_sig(l)] = v
    out = []
    for l, v in a:
        s = _sig(l)
        if s not in idx:
            continue
        r = f[op](v, idx[s])
        if cmp:
            if r:
                out.append((l, v))
        else:
            out.append(({k: x for k, x in l.items() if k != "__name__"}, r))
    return out


def aggregate(op, inner, grouping, mode, param):
    if isinstance(inner, tuple):
        raise PromError(f"expected type instant vector in aggregation expression, got range vector")
    if isinstance(inner, float):
        raise PromError("expected type instant vector in aggregation expression, got scalar")
    if op in ("topk", "bottomk"):
        k = int(param)
        return sorted(inner, key=lambda x: x[1], reverse=op == "topk")[:k]
    groups = {}
    for l, v in inner:
        if grouping is None:
            key = ()
        elif mode == "by":
            key = tuple((g, l.get(g, "")) for g in grouping)
        else:
            key = tuple(sorted((k, x) for k, x in l.items() if k not in grouping and k != "__name__"))
        groups.setdefault(key, []).append(v)
    out = []
    for key, vals in groups.items():
        r = {"sum": sum(vals), "avg": sum(vals) / len(vals), "max": max(vals), "min": min(vals), "count": float(len(vals))}[op]
        out.append((dict(key), r))
    return out


def func(name, args):
    if name in ("rate", "irate", "increase", "delta", "avg_over_time", "max_over_time", "min_over_time", "sum_over_time", "count_over_time"):
        if not args or not isinstance(args[0], tuple):
            raise PromError(f"expected type range vector in call to function \"{name}\", got instant vector (añade un rango, p.ej. [5m])")
        vec = args[0][1]
        out = []
        for l, v in vec:
            nl = {k: x for k, x in l.items() if k != "__name__"}
            mname = l["__name__"]
            if name in ("rate", "irate"):
                val = v / 86400 if mname.endswith("_total") and not mname.startswith("container_cpu") else v
                if mname == "kube_pod_container_status_restarts_total":
                    val = (1 / 300) if v and l.get("__failing__") != "0" and v > 2 else 0.0
            elif name in ("increase", "delta"):
                val = float(min(v, 6)) if mname == "kube_pod_container_status_restarts_total" and v > 2 else (v / 96 if mname.endswith("_total") else 0.0)
            elif name == "count_over_time":
                val = 5.0
            else:
                val = v
            out.append((nl, round(val, 6)))
        return out
    if name == "histogram_quantile":
        if len(args) != 2:
            raise PromError("expected 2 arguments in call to histogram_quantile")
        return [(l, v) for l, v in args[1]]
    if name == "absent":
        return [] if args[0] else [({}, 1.0)]
    if name in ("abs", "round", "ceil", "floor"):
        import math
        fn = {"abs": abs, "round": round, "ceil": math.ceil, "floor": math.floor}[name]
        if isinstance(args[0], float):
            return float(fn(args[0]))
        return [(l, float(fn(v))) for l, v in args[0]]
    if name in ("clamp_min", "clamp_max"):
        return [(l, max(v, args[1]) if name == "clamp_min" else min(v, args[1])) for l, v in args[0]]
    if name in ("sort", "sort_desc"):
        return sorted(args[0], key=lambda x: x[1], reverse=name == "sort_desc")
    if name == "scalar":
        return args[0][0][1] if len(args[0]) == 1 else float("nan")
    if name == "vector":
        return [({}, args[0])]
    if name == "time":
        import time
        return float(int(time.time()))
    if name == "label_replace":
        return args[0]
    raise PromError(f"unknown function with name \"{name}\"")


def prom_query(sess, cluster, expr):
    if not expr or not expr.strip():
        raise PromError("empty query")
    data = series(sess, cluster)
    for l, v in data:
        pass
    res = P(expr, data).parse()
    if isinstance(res, tuple):
        res = res[1]
    if isinstance(res, float):
        return [({}, res)]
    return [({k: x for k, x in l.items()}, round(v, 6) if isinstance(v, float) else v) for l, v in res]


def fmt_vector(res):
    out = []
    for l, v in res:
        name = l.get("__name__", "")
        lab = ", ".join(f'{k}="{x}"' for k, x in sorted(l.items()) if k != "__name__")
        out.append(f"{name}{{{lab}}} => {v:g}")
    return join(out)


# ------------------------------------------------------------------ alertas
def rules(sess, cluster):
    env = k8s.cluster_env(cluster)
    cm = sess.store.get("ConfigMap", "prometheus-rules", "monitoring", f"aks-{env}")
    if not cm:
        return []
    try:
        doc = yaml.safe_load(cm["data"].get("alerts.yaml", "")) or {}
    except yaml.YAMLError:
        return []
    out = []
    for g in doc.get("groups", []):
        for r in g.get("rules", []):
            if "alert" in r:
                out.append(r)
    return out


def active_alerts(sess, cluster):
    out = []
    for r in rules(sess, cluster):
        try:
            res = prom_query(sess, cluster, str(r["expr"]))
        except PromError:
            continue
        for l, v in res:
            labels = {k: x for k, x in l.items() if k != "__name__"}
            labels.update(r.get("labels", {}))
            labels["alertname"] = r["alert"]
            ann = {k: re.sub(r"\{\{\s*\$labels\.(\w+)\s*\}\}", lambda m: labels.get(m.group(1), ""), str(x)) for k, x in (r.get("annotations") or {}).items()}
            ann = {k: re.sub(r"\{\{\s*\$value\s*\}\}", f"{v:g}", x) for k, x in ann.items()}
            out.append({"labels": labels, "annotations": ann, "since": ago_iso(600), "value": v})
    return out


# ------------------------------------------------------------------ Loki
def loki_streams(sess, cluster):
    from .kubectl import pod_logs
    out = []
    for cl in env_clusters(cluster):
        for p in sess.store.list("Pod", None, cl):
            labels = {"cluster": cl, "namespace": p["_ns"], "pod": p["_name"], "app": p["metadata"].get("labels", {}).get("app", p["_name"]),
                      "container": p["spec"]["containers"][0]["name"]}
            try:
                lines = pod_logs(sess, cl, p, labels["container"])
            except Fail:
                d = p["x-sim"].get("diag") or {}
                lines = d.get("logs") or []
            if lines:
                out.append((labels, lines))
    return out


def loki_query(sess, cluster, q, limit=30):
    q = q.strip()
    m = re.match(r"(count_over_time|rate)\s*\((.*)\[(\d+[smhd])\]\s*\)\s*$", q)
    metric = None
    if m:
        metric, q = m.group(1), m.group(2).strip()
    m = re.match(r"\{([^}]*)\}(.*)$", q, re.S)
    if not m:
        raise Fail('parse error : queries require at least one regexp or equality matcher that does not have an empty-compatible value. For instance, app=~".*" does not meet this requirement, but app=~".+" will')
    matchers = re.findall(r'(\w+)\s*(=~|!~|!=|=)\s*"([^"]*)"', m.group(1))
    if not matchers:
        raise Fail("parse error : syntax error: unexpected }, expecting IDENTIFIER")
    pipeline = re.findall(r'(\|=|!=|\|~|!~)\s*"([^"]*)"', m.group(2))
    res = []
    for labels, lines in loki_streams(sess, cluster):
        ok = True
        for k, op, v in matchers:
            a = labels.get(k, "")
            if op == "=" and a != v or op == "!=" and a == v or op == "=~" and not re.fullmatch(v, a) or op == "!~" and re.fullmatch(v, a):
                ok = False
        if not ok:
            continue
        sel = []
        for l in lines:
            keep = True
            for op, v in pipeline:
                if op == "|=" and v not in l or op == "!=" and v in l or op == "|~" and not re.search(v, l) or op == "!~" and re.search(v, l):
                    keep = False
            if keep:
                sel.append(l)
        if sel:
            res.append((labels, sel[-limit:]))
    if metric:
        return [(l, [str(len(v) * (1 if metric == "count_over_time" else 0.01))]) for l, v in res]
    return res


# ------------------------------------------------------------------ comandos
def _prom_target(sess, url):
    import urllib.parse
    u = urllib.parse.urlparse(url if "://" in url else "http://" + url)
    cluster, via = locate(sess, u.hostname, u.port or 9090, "prometheus", f"Error querying Prometheus: dial tcp {u.hostname}:{u.port or 9090}: connect: connection refused")
    return cluster


@command("promtool", help="Herramienta de Prometheus (check rules/config, query)", usage="promtool check rules alerts.yaml | promtool query instant http://127.0.0.1:9090 'up'", area=A)
def promtool(sess, args, stdin):
    if not args:
        return "usage: promtool [<flags>] <command> [<args> ...]\n\nCommands: check config|rules, query instant|range|series|labels, test rules"
    if args[0] == "--version":
        return "promtool, version 2.51.2 (branch: HEAD)"
    if args[0] == "check":
        if len(args) < 3:
            raise Fail("promtool: error: required argument 'rule-files' not provided")
        what = args[1]
        out, rc = [], 0
        for f in args[2:]:
            p = sess.path(f)
            text = sess.vfs.read(p, "promtool")
            out.append(f"Checking {f}")
            try:
                doc = yaml.safe_load(text) or {}
            except yaml.YAMLError as e:
                out.append(f"  FAILED:\n{f}: yaml: {str(e).splitlines()[0]}")
                rc = 1
                continue
            if what == "rules":
                n, errs = 0, []
                if "groups" not in doc:
                    errs.append("field 'groups' not found (¿es un fichero de reglas?)")
                for g in doc.get("groups", []):
                    for r in g.get("rules", []):
                        n += 1
                        if "expr" not in r:
                            errs.append(f"group \"{g.get('name')}\", rule {n}: field 'expr' must be set in rule")
                            continue
                        if not r.get("alert") and not r.get("record"):
                            errs.append(f"group \"{g.get('name')}\", rule {n}: one of 'record' or 'alert' must be set")
                        if r.get("for") and not re.fullmatch(r"\d+[smhdw]", str(r["for"])):
                            errs.append(f"group \"{g.get('name')}\", rule {n}: not a valid duration string: \"{r['for']}\"")
                        try:
                            P(str(r["expr"]), []).parse()
                        except PromError as e:
                            errs.append(f"group \"{g.get('name')}\", rule {n}, \"{r.get('alert') or r.get('record')}\": could not parse expression: {e}")
                if errs:
                    out.append(f"  FAILED:\n" + "\n".join(errs))
                    rc = 1
                else:
                    out.append(f"  SUCCESS: {n} rules found")
            elif what == "config":
                if "scrape_configs" not in doc and "global" not in doc:
                    out.append("  FAILED: parsing YAML file: no es una configuración de Prometheus")
                    rc = 1
                else:
                    for sc in doc.get("scrape_configs", []):
                        if "job_name" not in sc:
                            out.append("  FAILED: job_name is empty")
                            rc = 1
                    if rc == 0:
                        out.append("  SUCCESS: is a valid prometheus config file syntax")
            else:
                raise Fail(f"promtool: error: expected command but got \"{what}\"")
        return Result(join(out), "", rc)
    if args[0] == "query":
        if len(args) < 4 and not (len(args) >= 3 and args[1] == "labels"):
            raise Fail("promtool: error: required argument 'expr' not provided (uso: promtool query instant URL 'EXPR')")
        cluster = _prom_target(sess, args[2])
        if args[1] in ("instant", "range"):
            try:
                return fmt_vector(prom_query(sess, cluster, args[3]))
            except PromError as e:
                raise Fail(f"query error: bad_data: {e}")
        if args[1] == "labels":
            names = sorted({k for l, _ in series(sess, cluster) for k in l})
            return join(names)
        if args[1] == "series":
            return join(sorted({str(l) for l, _ in prom_query(sess, cluster, args[3])}))
    if args[0] == "test":
        return "Unit Testing: (simulador) sin ficheros de test"
    raise Fail(f"promtool: error: expected command but got \"{args[0]}\"")


@command("amtool", help="CLI de Alertmanager (alertas y silencios)", usage="amtool --alertmanager.url=http://127.0.0.1:9093 alert query | silence add alertname=X --duration=2h --comment='...' | silence query | silence expire ID", area=A)
def amtool(sess, args, stdin):
    url = None
    rest = []
    for i, a in enumerate(args):
        if a.startswith("--alertmanager.url="):
            url = a.split("=", 1)[1]
        else:
            rest.append(a)
    if "--version" in rest:
        return "amtool, version 0.27.0"
    if rest and rest[0] == "check-config":
        out = []
        for f in rest[1:]:
            try:
                doc = yaml.safe_load(sess.vfs.read(sess.path(f), "amtool")) or {}
            except yaml.YAMLError as e:
                raise Fail(f"Checking '{f}'  FAILED: {e}")
            if "route" not in doc:
                raise Fail(f"Checking '{f}'  FAILED: no route provided in config")
            out.append(f"Checking '{f}'  SUCCESS\nFound:\n - global config\n - route\n - {len(doc.get('receivers', []))} receivers")
        return join(out)
    if not url:
        raise Fail("amtool: error: required flag --alertmanager.url not provided (haz port-forward a svc/alertmanager 9093)")
    import urllib.parse
    u = urllib.parse.urlparse(url)
    cluster, _ = locate(sess, u.hostname, u.port or 9093, "alertmanager", f"Get \"{url}/api/v2/status\": dial tcp {u.hostname}:{u.port or 9093}: connect: connection refused")
    sil = sess.store.list("am.silence", None, cluster)
    pos, o, _ = parse_flags(rest, values={"duration": ["-d", "--duration"], "comment": ["-c", "--comment"], "author": ["-a", "--author"], "output": ["-o", "--output"]},
                            bools={"q": ["-q", "--quiet"], "active": ["--active"], "expired": ["--expired"]}, cmd="amtool")
    if not pos:
        raise Fail("usage: amtool [<flags>] <command> [<args> ...]  (alert, silence, check-config)")
    if pos[0] in ("alert", "alerts"):
        alerts = active_alerts(sess, cluster)
        filt = [p.split("=", 1) for p in pos[2 if len(pos) > 1 and pos[1] == "query" else 1:] if "=" in p]
        rows = []
        for a in alerts:
            if all(a["labels"].get(k) == v for k, v in filt):
                silenced = any(s.get("active") and all(a["labels"].get(m["name"]) == m["value"] for m in s["matchers"]) for s in sil)
                if silenced:
                    continue
                rows.append([a["labels"]["alertname"], a["since"][:19].replace("T", " ") + " UTC", a["annotations"].get("summary", "")])
        return table(["Alertname", "Starts At", "Summary"], rows)
    if pos[0] == "silence":
        act = pos[1] if len(pos) > 1 else "query"
        if act == "add":
            matchers = [p for p in pos[2:] if "=" in p]
            if not matchers:
                raise Fail("amtool: error: no matchers specified")
            if not o["comment"]:
                raise Fail("amtool: error: comment required by config (usa --comment)")
            dur = o["duration"] or "1h"
            mm = re.fullmatch(r"(\d+)([mhd])", dur)
            if not mm:
                raise Fail(f"amtool: error: time: invalid duration \"{dur}\"")
            secs = int(mm.group(1)) * {"m": 60, "h": 3600, "d": 86400}[mm.group(2)]
            if secs > 86400 * 7:
                warn = "Warning: silencios largos esconden problemas reales; prefiere arreglar la causa."
            else:
                warn = ""
            sid = f"{rand_suffix(8)}-{rand_suffix(4)}-{rand_suffix(4)}"
            sess.store.put("am.silence", sid, {"matchers": [{"name": m.split("=", 1)[0], "value": m.split("=", 1)[1].strip('"'), "isRegex": False} for m in matchers],
                                               "comment": o["comment"], "createdBy": o["author"] or sess.username, "endsAt": ago_iso(-secs), "active": True}, "monitoring", cluster)
            return Result(sid + "\n", warn, 0)
        if act == "query":
            rows = [[s["_name"], " ".join(f'{m["name"]}="{m["value"]}"' for m in s["matchers"]), s["endsAt"][:19], s["createdBy"], s["comment"]]
                    for s in sil if s.get("active") or o["expired"]]
            if o["q"]:
                return join(r[0] for r in rows)
            return table(["ID", "Matchers", "Ends At", "Created By", "Comment"], rows)
        if act == "expire":
            for sid in pos[2:]:
                s = sess.store.get("am.silence", sid, "monitoring", cluster)
                if not s:
                    raise Fail(f"amtool: error: silence {sid} not found")
                s["active"] = False
                sess.store.put("am.silence", sid, s, "monitoring", cluster)
            return ""
    raise Fail(f"amtool: error: expected command but got \"{pos[0]}\"")


@command("logcli", help="CLI de Loki (LogQL)", usage="logcli --addr=http://127.0.0.1:3100 query '{namespace=\"backend\"} |= \"ERROR\"' --limit 50 | logcli labels [app]", area=A)
def logcli(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"addr": ["--addr"], "limit": ["--limit"], "since": ["--since"], "from": ["--from"], "to": ["--to"], "o": ["-o", "--output"]},
                            bools={"q": ["-q", "--quiet"], "forward": ["--forward"], "tail": ["-t", "--tail"]}, cmd="logcli")
    addr = o["addr"] or sess.env.get("LOKI_ADDR")
    if not pos:
        raise Fail("usage: logcli [<flags>] <command> [<args> ...]  (query, labels, series)")
    if not addr:
        raise Fail("logcli: error: --addr (o LOKI_ADDR) es obligatorio: haz port-forward a svc/loki 3100")
    import urllib.parse
    u = urllib.parse.urlparse(addr)
    cluster, _ = locate(sess, u.hostname, u.port or 3100, "loki", f"Query failed: Get \"{addr}/loki/api/v1/query_range\": dial tcp: connect: connection refused")
    if pos[0] == "labels":
        streams = loki_streams(sess, cluster)
        if len(pos) > 1:
            return join(sorted({l.get(pos[1], "") for l, _ in streams if pos[1] in l}))
        return join(sorted({k for l, _ in streams for k in l}))
    if pos[0] in ("query", "instant-query"):
        if len(pos) < 2:
            raise Fail("logcli: error: required argument 'query' not provided")
        res = loki_query(sess, cluster, pos[1], int(o["limit"] or 30))
        out = []
        for labels, lines in res:
            for l in lines:
                out.append(f"{now_iso()} {json.dumps({k: labels[k] for k in ('app', 'pod')})} {l}" if o["o"] != "raw" else l)
        hdr = "" if o["q"] else f"{addr}/loki/api/v1/query_range?direction=BACKWARD&limit={o['limit'] or 30}&query={pos[1]}\nCommon labels: {{cluster=\"{cluster}\"}}"
        return Result(join(out[-int(o['limit'] or 30):]) if out else "", hdr, 0)
    if pos[0] == "series":
        return join(json.dumps(l) for l, _ in loki_streams(sess, cluster))
    raise Fail(f"logcli: error: expected command but got \"{pos[0]}\"")


@command("grafana-cli", help="CLI de Grafana (dentro del pod de grafana)", usage="grafana-cli plugins ls | plugins install ID | admin reset-admin-password NEWPASS", area=A)
def grafana_cli(sess, args, stdin):
    if "-v" in args or "--version" in args:
        return "grafana cli version 10.4.2"
    h = sess.host
    if h["type"] != "pod" or not h["pod"].startswith("grafana"):
        raise Fail("grafana-cli: (simulador) ejecútalo dentro del pod: kubectl -n monitoring exec -it deploy/grafana -- grafana-cli ...", 127)
    cluster = h["cluster"]
    pos = [a for a in args if not a.startswith("--homepath") and not a.startswith("--config")]
    plugins = sess.state.setdefault("grafana_plugins", {}).setdefault(cluster, ["grafana-piechart-panel", "redis-datasource"])
    if pos[:2] in (["plugins", "ls"], ["plugins", "list"]):
        return "installed plugins:\n" + join(f"{p} @ 1.0.0" for p in plugins)
    if pos[:2] == ["plugins", "install"]:
        if len(pos) < 3:
            raise Fail("Error: ✗ please specify plugin to install")
        if pos[2] not in plugins:
            plugins.append(pos[2])
            sess.save()
        return f"✔ Downloaded and extracted {pos[2]} v1.0.0 zip successfully to /var/lib/grafana/plugins/{pos[2]}\n\nPlease restart Grafana after installing or removing plugins. Refer to Grafana documentation for instructions if necessary."
    if pos[:2] in (["plugins", "remove"], ["plugins", "uninstall"]):
        if len(pos) < 3 or pos[2] not in plugins:
            raise Fail("Error: ✗ plugin not installed")
        plugins.remove(pos[2])
        sess.save()
        return f"✔ Removed {pos[2]}"
    if pos[:2] == ["admin", "reset-admin-password"]:
        if len(pos) < 3:
            raise Fail("Error: ✗ new password is too short")
        if len(pos[2]) < 8:
            raise Fail("Error: ✗ new password is too short (mínimo 8)")
        sec = sess.store.get("Secret", "grafana-admin", "monitoring", cluster)
        if sec:
            sec["data"]["admin-password"] = b64e(pos[2])
            sess.store.put("Secret", "grafana-admin", sec, "monitoring", cluster)
        return "Admin password changed successfully ✔\n(aviso: el Secret grafana-admin se ha actualizado para que el login siga funcionando)"
    raise Fail("grafana-cli: comando no soportado. Usa: plugins ls|install|remove, admin reset-admin-password")


# ------------------------------------------------------------------ jq / yq
class JQ:
    """Intérprete jq reducido (filtros más habituales con kubectl -o json)."""

    def __init__(self, prog):
        self.src = prog
        self.toks = self.lex(prog)
        self.i = 0

    @staticmethod
    def lex(s):
        spec = r"\s*(?:(\"(?:[^\"\\]|\\.)*\")|(\d+(?:\.\d+)?)|(\.\.|\.\[|\.[A-Za-z_][\w-]*|\.\"[^\"]*\"|\.)|(@\w+)|(\$\w+)|(==|!=|>=|<=|\|=|//|and\b|or\b|not\b|[|,()\[\]{}:<>+\-*/=?;])|([A-Za-z_][\w]*))"
        out, pos = [], 0
        s = s.strip()
        while pos < len(s):
            m = re.compile(spec).match(s, pos)
            if not m or m.end() == pos:
                raise Fail(f"jq: error: syntax error, unexpected INVALID_CHARACTER at <top-level>, line 1:\n{s}\njq: 1 compile error", 3)
            kinds = ["str", "num", "path", "fmt", "var", "op", "id"]
            for k, v in zip(kinds, m.groups()):
                if v is not None:
                    out.append((k, v))
                    break
            pos = m.end()
        return out

    def peek(self, k=0):
        return self.toks[self.i + k] if self.i + k < len(self.toks) else (None, None)

    def take(self, v=None):
        t = self.peek()
        if t[0] is None or (v and t[1] != v):
            raise Fail(f"jq: error: syntax error, unexpected {t[1] or 'end of file'} (expected {v})\njq: 1 compile error", 3)
        self.i += 1
        return t

    def compile(self):
        f = self.pipe()
        if self.peek()[0] is not None:
            raise Fail(f"jq: error: syntax error, unexpected '{self.peek()[1]}'\njq: 1 compile error", 3)
        return f

    def pipe(self):
        left = self.comma()
        while self.peek()[1] == "|":
            self.take()
            right = self.comma()
            left = (lambda l, r: lambda x: (z for y in l(x) for z in r(y)))(left, right)
        return left

    def comma(self):
        left = self.alt()
        while self.peek()[1] == ",":
            self.take()
            right = self.alt()
            left = (lambda l, r: lambda x: (z for f in (l, r) for z in f(x)))(left, right)
        return left

    def alt(self):
        left = self.orx()
        while self.peek()[1] == "//":
            self.take()
            right = self.orx()

            def f(x, l=left, r=right):
                vals = [v for v in l(x) if v not in (None, False)]
                return iter(vals) if vals else r(x)
            left = f
        return left

    def orx(self):
        left = self.andx()
        while self.peek()[1] == "or":
            self.take()
            right = self.andx()
            left = (lambda l, r: lambda x: (bool(a) or bool(b) for a in l(x) for b in r(x)))(left, right)
        return left

    def andx(self):
        left = self.cmp()
        while self.peek()[1] == "and":
            self.take()
            right = self.cmp()
            left = (lambda l, r: lambda x: (bool(a) and bool(b) for a in l(x) for b in r(x)))(left, right)
        return left

    def cmp(self):
        left = self.arith()
        if self.peek()[1] in ("==", "!=", ">", "<", ">=", "<="):
            op = self.take()[1]
            right = self.arith()
            fn = {"==": lambda a, b: a == b, "!=": lambda a, b: a != b, ">": lambda a, b: a > b, "<": lambda a, b: a < b,
                  ">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b}[op]
            left = (lambda l, r, fn: lambda x: (fn(a, b) for a in l(x) for b in r(x)))(left, right, fn)
        return left

    def arith(self):
        left = self.post()
        while self.peek()[1] in ("+", "-", "*", "/"):
            op = self.take()[1]
            right = self.post()

            def fn(a, b, op=op):
                if op == "+":
                    if a is None:
                        return b
                    if isinstance(a, dict):
                        return {**a, **b}
                    return a + b
                if op == "-":
                    return [x for x in a if x not in b] if isinstance(a, list) else a - b
                if op == "*":
                    return a * b
                return a / b if not isinstance(a, str) else a.split(b)
            left = (lambda l, r, fn: lambda x: (fn(a, b) for a in l(x) for b in r(x)))(left, right, fn)
        return left

    def post(self):
        f = self.term()
        while True:
            t = self.peek()
            if t[0] == "path" and t[1] != "." and t[1] != "..":
                f = self.path_step(f)
            elif t[1] == "[":
                f = self.index(f)
            elif t[1] == "?":
                self.take()
                f = (lambda g: lambda x: self._try(g, x))(f)
            else:
                return f

    def _try(self, g, x):
        try:
            return list(g(x))
        except Fail:
            return []

    def path_step(self, f):
        t = self.take()
        if t[1] == ".[":
            self.i -= 1
            self.toks[self.i] = ("op", "[")
            return self.index(f)
        key = t[1][1:].strip('"')

        def g(x, f=f, key=key):
            for v in f(x):
                if v is None:
                    yield None
                elif isinstance(v, dict):
                    yield v.get(key)
                else:
                    raise Fail(f"jq: error (at <stdin>:0): Cannot index {type_name(v)} with \"{key}\"", 5)
        return g

    def index(self, f):
        self.take("[")
        if self.peek()[1] == "]":
            self.take("]")

            def g(x, f=f):
                for v in f(x):
                    if isinstance(v, list):
                        yield from v
                    elif isinstance(v, dict):
                        yield from v.values()
                    elif v is None:
                        raise Fail("jq: error (at <stdin>:0): Cannot iterate over null", 5)
                    else:
                        raise Fail(f"jq: error (at <stdin>:0): Cannot iterate over {type_name(v)}", 5)
            return g
        if self.peek()[0] == "num" and self.peek(1)[1] == ":" or self.peek()[1] == ":":
            a = int(self.take()[1]) if self.peek()[0] == "num" else None
            self.take(":")
            b = int(self.take()[1]) if self.peek()[0] == "num" else None
            self.take("]")
            return lambda x, f=f: (v[a:b] for v in f(x))
        inner = self.pipe()
        self.take("]")

        def g(x, f=f, inner=inner):
            for v in f(x):
                for k in inner(x):
                    if isinstance(v, list) and isinstance(k, (int, float)):
                        k = int(k)
                        yield v[k] if -len(v) <= k < len(v) else None
                    elif isinstance(v, dict) and isinstance(k, str):
                        yield v.get(k)
                    elif v is None:
                        yield None
                    else:
                        raise Fail(f"jq: error (at <stdin>:0): Cannot index {type_name(v)} with {type_name(k)}", 5)
        return g

    def term(self):
        typ, val = self.peek()
        if typ == "path":
            self.take()
            if val == ".":
                if self.peek()[0] == "str":
                    k = json.loads(self.take()[1])
                    return lambda x, k=k: iter([x.get(k) if isinstance(x, dict) else None])
                return lambda x: iter([x])
            if val == "..":
                def rec(x):
                    yield x
                    if isinstance(x, dict):
                        for v in x.values():
                            yield from rec(v)
                    elif isinstance(x, list):
                        for v in x:
                            yield from rec(v)
                return rec
            self.i -= 0
            return self.path_step(lambda x: iter([x]))
        if typ == "str":
            self.take()
            s = json.loads(val)
            if "\\(" in val:
                parts = re.split(r"\\\((.*?)\)", val[1:-1])

                def interp(x, parts=parts):
                    out = ""
                    for i, p in enumerate(parts):
                        if i % 2:
                            out += "".join(fmt_raw(v) for v in JQ(p).compile()(x))
                        else:
                            out += p
                    yield out
                return interp
            return lambda x, s=s: iter([s])
        if typ == "num":
            self.take()
            n = float(val) if "." in val else int(val)
            return lambda x, n=n: iter([n])
        if typ == "fmt":
            self.take()
            return lambda x, v=val: iter([jq_format(v, x)])
        if typ == "var":
            self.take()
            return lambda x, v=val: iter([JQ_VARS.get(v)])
        if val == "(":
            self.take()
            f = self.pipe()
            self.take(")")
            return f
        if val == "[":
            self.take()
            if self.peek()[1] == "]":
                self.take()
                return lambda x: iter([[]])
            f = self.pipe()
            self.take("]")
            return lambda x, f=f: iter([list(f(x))])
        if val == "{":
            self.take()
            entries = []
            while self.peek()[1] != "}":
                kt = self.take()
                if kt[0] == "str":
                    key = (lambda k: lambda x: iter([k]))(json.loads(kt[1]))
                elif kt[1] == "(":
                    key = self.pipe()
                    self.take(")")
                elif kt[0] == "var":
                    key = (lambda k: lambda x: iter([k]))(kt[1][1:])
                else:
                    key = (lambda k: lambda x: iter([k]))(kt[1])
                if self.peek()[1] == ":":
                    self.take()
                    vf = self.alt()
                else:
                    k0 = kt[1]
                    vf = (lambda k: lambda x: iter([x.get(k) if isinstance(x, dict) else None]))(k0)
                entries.append((key, vf))
                if self.peek()[1] == ",":
                    self.take()
            self.take("}")

            def build(x, entries=entries):
                results = [{}]
                for kf, vf in entries:
                    new = []
                    for r in results:
                        for k in kf(x):
                            for v in vf(x):
                                new.append({**r, k: v})
                    results = new
                return iter(results)
            return build
        if val == "-":
            self.take()
            f = self.post()
            return lambda x, f=f: (-v for v in f(x))
        if typ == "id":
            self.take()
            return self.builtin(val)
        raise Fail(f"jq: error: syntax error, unexpected {val or 'end of file'}\njq: 1 compile error", 3)

    def args(self):
        self.take("(")
        out = [self.pipe()]
        while self.peek()[1] == ";":
            self.take()
            out.append(self.pipe())
        self.take(")")
        return out

    def builtin(self, name):
        simple = {
            "length": lambda x: len(x) if isinstance(x, (list, dict, str)) else (0 if x is None else abs(x)),
            "keys": lambda x: sorted(x.keys()) if isinstance(x, dict) else list(range(len(x))),
            "keys_unsorted": lambda x: list(x.keys()),
            "values": None, "to_entries": lambda x: [{"key": k, "value": v} for k, v in x.items()],
            "from_entries": lambda x: {e.get("key", e.get("name")): e.get("value") for e in x},
            "add": lambda x: (sum(x) if all(isinstance(i, (int, float)) for i in x) else ("".join(x) if all(isinstance(i, str) for i in x) else
                                                                                          [j for i in x for j in i] if all(isinstance(i, list) for i in x) else
                                                                                          {k: v for i in x for k, v in i.items()})) if x else None,
            "first": lambda x: x[0] if x else None, "last": lambda x: x[-1] if x else None, "reverse": lambda x: x[::-1],
            "sort": lambda x: sorted(x, key=lambda v: (str(type(v)), v)), "unique": lambda x: sorted(set(x), key=str) if all(not isinstance(i, (dict, list)) for i in x) else x,
            "tostring": lambda x: x if isinstance(x, str) else json.dumps(x), "tonumber": lambda x: float(x) if "." in str(x) else int(x),
            "type": type_name, "not": lambda x: x in (None, False), "ascii_downcase": lambda x: x.lower(), "ascii_upcase": lambda x: x.upper(),
            "empty": None, "flatten": lambda x: [j for i in x for j in (i if isinstance(i, list) else [i])], "min": lambda x: min(x) if x else None,
            "max": lambda x: max(x) if x else None, "tojson": lambda x: json.dumps(x, separators=(",", ":")), "fromjson": lambda x: json.loads(x),
            "floor": lambda x: int(x // 1), "env": lambda x: {}, "null": lambda x: None, "true": lambda x: True, "false": lambda x: False,
            "length_utf8": len, "splits": None, "any": lambda x: any(x), "all": lambda x: all(x), "ltrimstr": None, "base64d": lambda x: __import__("base64").b64decode(x).decode(errors="replace"),
        }
        if name in ("values", "empty", "select", "map", "has", "contains", "test", "startswith", "endswith", "sort_by", "group_by", "unique_by", "min_by", "max_by",
                    "split", "join", "ltrimstr", "rtrimstr", "with_entries", "map_values", "to_entries", "del", "limit", "range", "ascii", "index", "if", "sub", "gsub",
                    "capture", "match", "paths", "getpath", "tostream", "recurse", "length", "input", "inputs", "debug", "error", "not", "splits", "any", "all", "first", "last") and self.peek()[1] == "(":
            a = self.args()
            return self.call(name, a)
        if name == "if":
            cond = self.pipe()
            self.take("then")
            then = self.pipe()
            els = lambda x: iter([x])
            while self.peek()[1] == "elif":
                self.take()
                c2 = self.pipe()
                self.take("then")
                t2 = self.pipe()
                prev = els
                els = None
                raise Fail("jq: (simulador) elif no soportado; anida if/else", 3)
            if self.peek()[1] == "else":
                self.take()
                els = self.pipe()
            self.take("end")
            return lambda x, c=cond, t=then, e=els: (y for cv in c(x) for y in (t(x) if cv not in (None, False) else e(x)))
        if name == "values":
            return lambda x: iter([x] if x is not None else [])
        if name == "empty":
            return lambda x: iter([])
        if name == "recurse":
            return self.builtin("..") if False else JQ("..").compile()
        if name == "paths":
            def paths(x, pre=()):
                if isinstance(x, dict):
                    for k, v in x.items():
                        yield list(pre + (k,))
                        yield from paths(v, pre + (k,))
                elif isinstance(x, list):
                    for i, v in enumerate(x):
                        yield list(pre + (i,))
                        yield from paths(v, pre + (i,))
            return paths
        if name in simple and simple[name]:
            fn = simple[name]

            def g(x, fn=fn, name=name):
                try:
                    yield fn(x)
                except (TypeError, AttributeError, ValueError, KeyError):
                    raise Fail(f"jq: error (at <stdin>:0): {type_name(x)} ({json.dumps(x)[:40]}) has no {name}", 5)
            return g
        raise Fail(f"jq: error: {name}/0 is not defined at <top-level>, line 1:\n{self.src}\njq: 1 compile error", 3)

    def call(self, name, a):
        f = a[0]
        if name == "select":
            return lambda x: (x for c in f(x) if c not in (None, False))
        if name == "map":
            return lambda x: iter([[y for v in (x if isinstance(x, list) else list(x.values())) for y in f(v)]])
        if name == "map_values":
            return lambda x: iter([{k: next(f(v), None) for k, v in x.items()} if isinstance(x, dict) else [next(f(v), None) for v in x]])
        if name == "with_entries":
            return lambda x: iter([{e.get("key", e.get("name")): e.get("value") for kv in x.items() for e in f({"key": kv[0], "value": kv[1]})}])
        if name == "has":
            return lambda x: ((k in x) if isinstance(x, dict) else (isinstance(k, int) and 0 <= k < len(x)) for k in f(x))
        if name == "contains":
            def cont(a, b):
                if isinstance(a, str):
                    return b in a
                if isinstance(a, list):
                    return all(any(cont(i, j) for i in a) for j in b)
                if isinstance(a, dict):
                    return all(k in a and cont(a[k], v) for k, v in b.items())
                return a == b
            return lambda x: (cont(x, b) for b in f(x))
        if name in ("test", "match", "capture"):
            return lambda x: (bool(re.search(p, x or "")) if name == "test" else (re.search(p, x or "").groupdict() if name == "capture" and re.search(p, x or "") else None) for p in f(x))
        if name in ("startswith", "endswith", "ltrimstr", "rtrimstr", "split", "join", "index"):
            def g(x, name=name):
                for s in f(x):
                    if name == "startswith":
                        yield isinstance(x, str) and x.startswith(s)
                    elif name == "endswith":
                        yield isinstance(x, str) and x.endswith(s)
                    elif name == "ltrimstr":
                        yield x[len(s):] if isinstance(x, str) and x.startswith(s) else x
                    elif name == "rtrimstr":
                        yield x[:-len(s)] if isinstance(x, str) and s and x.endswith(s) else x
                    elif name == "split":
                        yield x.split(s)
                    elif name == "join":
                        yield s.join("" if v is None else fmt_raw(v) for v in x)
                    else:
                        yield x.find(s) if isinstance(x, str) else None
            return g
        if name in ("sub", "gsub"):
            repl_f = a[1]
            return lambda x: (re.sub(p, next(repl_f(x)), x, count=0 if name == "gsub" else 1) for p in f(x))
        if name in ("sort_by", "group_by", "unique_by", "min_by", "max_by"):
            def g(x, name=name):
                key = lambda v: [(str(type(k)), k) for k in f(v)]
                if name == "sort_by":
                    yield sorted(x, key=key)
                elif name in ("min_by", "max_by"):
                    yield (min if name == "min_by" else max)(x, key=key) if x else None
                else:
                    groups = {}
                    for v in sorted(x, key=key):
                        groups.setdefault(json.dumps(list(f(v))), []).append(v)
                    yield list(groups.values()) if name == "group_by" else [vs[0] for vs in groups.values()]
            return g
        if name == "del":
            def g(x):
                import copy as _c
                y = _c.deepcopy(x)
                src = self.src
                m = re.search(r"del\(\s*\.([\w.\-\[\]\"]+)\s*\)", src)
                if m:
                    parts = [p for p in re.split(r"\.|\[\"?|\"?\]", m.group(1)) if p]
                    cur = y
                    for p in parts[:-1]:
                        cur = cur.get(p, {}) if isinstance(cur, dict) else {}
                    if isinstance(cur, dict):
                        cur.pop(parts[-1], None)
                yield y
            return g
        if name == "limit":
            n_f, g_f = a[0], a[1]
            return lambda x: (v for n in n_f(x) for i, v in zip(range(int(n)), g_f(x)))
        if name == "range":
            if len(a) == 1:
                return lambda x: (i for n in a[0](x) for i in range(int(n)))
            return lambda x: (i for s in a[0](x) for e in a[1](x) for i in range(int(s), int(e)))
        if name in ("first", "last"):
            def g(x, name=name):
                vals = list(f(x))
                if vals:
                    yield vals[0] if name == "first" else vals[-1]
            return g
        if name in ("any", "all"):
            return lambda x: iter([(any if name == "any" else all)(bool(next(f(v), False)) for v in x)])
        if name == "error":
            def g(x):
                raise Fail(f"jq: error (at <stdin>:0): {next(f(x), 'null')}", 5)
            return g
        if name in ("debug", "input", "inputs"):
            return lambda x: iter([x])
        if name == "getpath":
            def g(x):
                for path in f(x):
                    cur = x
                    for p in path:
                        cur = cur[p] if isinstance(cur, (dict, list)) and (p in cur if isinstance(cur, dict) else p < len(cur)) else None
                    yield cur
            return g
        raise Fail(f"jq: error: {name}/{len(a)} is not defined", 3)


JQ_VARS = {"$ENV": {}, "$__loc__": {}}


def type_name(v):
    return "null" if v is None else "boolean" if isinstance(v, bool) else "number" if isinstance(v, (int, float)) else "string" if isinstance(v, str) else "array" if isinstance(v, list) else "object"


def fmt_raw(v):
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return str(v).lower()
    if v is None:
        return "null"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return json.dumps(v, separators=(",", ":"))


def jq_format(fmt, x):
    import base64
    import shlex
    if fmt == "@base64":
        return base64.b64encode(fmt_raw(x).encode()).decode()
    if fmt == "@base64d":
        try:
            return base64.b64decode(x).decode()
        except Exception:
            raise Fail(f"jq: error (at <stdin>:0): {json.dumps(x)} is not valid base64 data", 5)
    if fmt == "@csv":
        return ",".join(json.dumps(v) if isinstance(v, str) else fmt_raw(v) for v in x)
    if fmt == "@tsv":
        return "\t".join(fmt_raw(v) for v in x)
    if fmt == "@json":
        return json.dumps(x, separators=(",", ":"))
    if fmt == "@text":
        return fmt_raw(x)
    if fmt == "@sh":
        return " ".join(shlex.quote(fmt_raw(v)) for v in (x if isinstance(x, list) else [x]))
    if fmt == "@uri":
        import urllib.parse
        return urllib.parse.quote(fmt_raw(x))
    raise Fail(f"jq: error: {fmt} is not a valid format", 3)


def jq_dump(v, compact=False, raw=False, sort=False):
    if raw and isinstance(v, str):
        return v
    if compact:
        return json.dumps(v, separators=(",", ":"), ensure_ascii=False, sort_keys=sort)
    return json.dumps(v, indent=2, ensure_ascii=False, sort_keys=sort)


def _load_json_stream(text):
    dec = json.JSONDecoder()
    i, out = 0, []
    text = text.strip()
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        try:
            v, j = dec.raw_decode(text, i)
        except ValueError as e:
            raise Fail(f"jq: error (at <stdin>:{text[:i].count(chr(10)) + 1}): Cannot parse input: {e.msg} (¿es YAML? usa yq)", 2)
        out.append(v)
        i = j
    return out


@command("jq", help="Procesador de JSON", usage="kubectl get pods -o json | jq -r '.items[] | select(.status.phase!=\"Running\") | .metadata.name'", area=A)
def jq(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"arg": ["--arg"]}, bools={"r": ["-r", "--raw-output"], "c": ["-c", "--compact-output"], "s": ["-s", "--slurp"],
                                                                     "n": ["-n", "--null-input"], "e": ["-e", "--exit-status"], "S": ["-S", "--sort-keys"],
                                                                     "j": ["-j", "--join-output"], "version": ["--version"]}, allow_unknown=True, cmd="jq")
    if o["version"]:
        return "jq-1.7.1"
    if not pos:
        return Result("", "Usage:\tjq [OPTIONS] FILTER [FILES...]", 2)
    prog = pos[0]
    files = pos[1:]
    if files:
        text = "\n".join(sess.vfs.read(sess.path(f), "jq") for f in files)
    else:
        text = stdin or ""
    inputs = [None] if o["n"] else _load_json_stream(text)
    if o["s"]:
        inputs = [inputs]
    f = JQ(prog).compile()
    out, last = [], None
    for x in inputs:
        for v in f(x):
            last = v
            out.append(jq_dump(v, o["c"], o["r"] or o["j"], o["S"]))
    rc = 1 if o["e"] and last in (None, False) else 0
    return Result(("" if o["j"] else "\n").join(out) + ("" if o["j"] or not out else "\n"), "", rc)


def _yaml_set(doc, path, value):
    parts = re.findall(r"\.([\w\-/]+)|\[(\d+)\]|\[\"([^\"]+)\"\]", path)
    cur = doc
    keys = [p[0] or (int(p[1]) if p[1] else p[2]) for p in parts]
    if not keys:
        raise Fail(f"Error: (simulador) sólo se admiten asignaciones a rutas simples como .spec.replicas")
    for k in keys[:-1]:
        if isinstance(k, int):
            cur = cur[k]
        else:
            cur = cur.setdefault(k, {})
    if isinstance(keys[-1], int):
        cur[keys[-1]] = value
    else:
        cur[keys[-1]] = value


@command("yq", help="Procesador de YAML (sintaxis tipo jq)", usage="yq '.spec.replicas' deploy.yaml | yq -i '.spec.replicas = 3' deploy.yaml | yq -o json file.yaml", area=A)
def yq(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"o": ["-o", "--output-format"]}, bools={"i": ["-i", "--inplace"], "r": ["-r"], "e": ["-e"], "P": ["-P", "--prettyPrint"],
                                                                                 "version": ["-V", "--version"]}, cmd="yq")
    if o["version"]:
        return "yq (https://github.com/mikefarah/yq/) version v4.44.1"
    if pos and pos[0] in ("e", "eval"):
        pos = pos[1:]
    if not pos:
        raise Fail("Error: no expression given (uso: yq '.a.b' fichero.yaml)")
    prog, files = pos[0], pos[1:]
    if files:
        path = sess.path(files[0])
        text = sess.vfs.read(path, "yq")
    else:
        path, text = None, stdin or ""
    try:
        docs = [d for d in yaml.safe_load_all(text)]
    except yaml.YAMLError as e:
        raise Fail(f"Error: bad file '{files[0] if files else '-'}': yaml: {str(e).splitlines()[0]}")
    m = re.fullmatch(r"\s*(\.[\w.\-/\[\]\"]+)\s*(\|?=)\s*(.+?)\s*", prog)
    if m:
        lhs, op, rhs = m.groups()
        try:
            val = json.loads(rhs)
        except ValueError:
            val = rhs.strip("\"'")
        for d in docs:
            if op == "|=":
                cur = list(JQ(lhs).compile()(d))[0]
                val2 = next(JQ(rhs).compile()(cur))
                _yaml_set(d, lhs, val2)
            else:
                _yaml_set(d, lhs, val)
        out = yaml.safe_dump_all(docs, sort_keys=False, allow_unicode=True) if len(docs) > 1 else yaml.safe_dump(docs[0], sort_keys=False, allow_unicode=True)
        if o["i"]:
            if not path:
                raise Fail("Error: write in place flag only applicable when giving an expression and at least one file")
            sess.vfs.write(path, out, owner=sess.file_owner())
            return ""
        return out
    if o["i"]:
        raise Fail("Error: -i requiere una asignación, p.ej. '.spec.replicas = 3'")
    f = JQ(prog).compile()
    res = []
    for d in docs:
        res += list(f(d))
    fmt = o["o"] or "yaml"
    if fmt in ("json", "j"):
        return join(json.dumps(v, indent=2, ensure_ascii=False) for v in res)
    outs = []
    for v in res:
        if isinstance(v, (dict, list)):
            outs.append(yaml.safe_dump(v, sort_keys=False, allow_unicode=True).rstrip())
        else:
            outs.append(fmt_raw(v))
    return join(outs)
