"""kubectl simulado con validaciones tipo API server/RBAC."""
import copy
import json
import posixpath
import random
import re

import yaml

from . import command
from .. import k8s, k8s_apply, kustomize
from ..k8s import resolve_kind, render, pod_display_status, pod_ready_str, pod_restarts
from ..util import Fail, Result, age, parse_flags, table, now_iso, mem_to_mi, cpu_to_m, b64e, b64d, deep_merge, rand_suffix, seconds_since
from .linux import join

A = "Kubernetes / Kustomize"

CV = {"ns": ["-n", "--namespace"], "context": ["--context"], "kubeconfig": ["--kubeconfig"], "output": ["-o", "--output"],
      "selector": ["-l", "--selector"], "field": ["--field-selector"], "sortby": ["--sort-by"], "request-timeout": ["--request-timeout"],
      "cluster": ["--cluster"], "user": ["--user"], "as": ["--as"]}
CB = {"all_ns": ["-A", "--all-namespaces"], "watch": ["-w", "--watch"], "show_labels": ["--show-labels"], "no_headers": ["--no-headers"],
      "v": ["-v"], "insecure": ["--insecure-skip-tls-verify"]}
GLOBAL_VALUE_FLAGS = {"-n", "--namespace", "--context", "--kubeconfig", "--request-timeout", "--cluster", "--user", "--as"}


def kparse(args, values=None, bools=None, multi=None):
    args = ["--dry-run=client" if a == "--dry-run" else a for a in args]
    return parse_flags(args, values={**CV, **(values or {})}, bools={**CB, **(bools or {})}, multi=multi, cmd="kubectl")


def target(sess, o, write=False, verb="patch", resource="resource"):
    cluster = sess.require_context(o.get("context"))
    if write:
        sess.can_write(cluster, verb, resource)
    ns = o.get("ns") or sess.namespace(cluster)
    if o.get("ns") and not sess.store.get("Namespace", ns, "", cluster) and not o.get("_create_ns"):
        pass
    return cluster, ns


def confirm_prod(sess, cluster, action):
    if k8s.cluster_env(cluster) == "prod" and sess.interactive and not sess.ci:
        ans = sess.readline(f"\033[33m⚠ Estás en PRODUCCIÓN ({cluster}): {action}. ¿Continuar? [y/N] \033[0m")
        if ans.strip().lower() not in ("y", "yes", "s", "si", "sí"):
            raise Fail("Operación cancelada por el usuario.")


# ------------------------------------------------------------------ jsonpath
class JP:
    @staticmethod
    def tokens(expr):
        expr = expr.strip()
        if expr.startswith("$"):
            expr = expr[1:]
        toks, i = [], 0
        while i < len(expr):
            ch = expr[i]
            if ch == ".":
                if expr[i:i + 2] == "..":
                    i += 1
                j = i + 1
                buf = []
                while j < len(expr) and expr[j] not in ".[":
                    if expr[j] == "\\" and j + 1 < len(expr):
                        buf.append(expr[j + 1])
                        j += 2
                        continue
                    buf.append(expr[j])
                    j += 1
                if buf:
                    toks.append(("key", "".join(buf)))
                i = j
            elif ch == "[":
                j = expr.index("]", i)
                inner = expr[i + 1:j]
                if inner.startswith("?("):
                    j = expr.index(")]", i) + 1
                    inner = expr[i + 1:j]
                    m = re.match(r"\?\(@\.([\w.\-]+)\s*(==|!=)\s*['\"]?([^'\"]*)['\"]?\)", inner)
                    if not m:
                        raise Fail(f"error: error parsing jsonpath {expr}: unsupported filter")
                    toks.append(("filter", (m.group(1), m.group(2), m.group(3))))
                elif inner == "*":
                    toks.append(("all", None))
                elif re.fullmatch(r"-?\d+", inner):
                    toks.append(("idx", int(inner)))
                elif re.fullmatch(r"-?\d*:-?\d*", inner):
                    a, b = inner.split(":")
                    toks.append(("slice", (int(a) if a else None, int(b) if b else None)))
                else:
                    toks.append(("key", inner.strip("'\"")))
                i = j + 1
            else:
                j = i
                while j < len(expr) and expr[j] not in ".[":
                    j += 1
                toks.append(("key", expr[i:j]))
                i = j
        return toks

    @staticmethod
    def eval(obj, expr):
        cur = [obj]
        for typ, val in JP.tokens(expr):
            nxt = []
            for c_ in cur:
                if typ == "key":
                    if isinstance(c_, dict) and val in c_:
                        nxt.append(c_[val])
                elif typ == "idx":
                    if isinstance(c_, list) and -len(c_) <= val < len(c_):
                        nxt.append(c_[val])
                elif typ == "slice":
                    if isinstance(c_, list):
                        nxt.extend(c_[val[0]:val[1]])
                elif typ == "all":
                    if isinstance(c_, list):
                        nxt.extend(c_)
                    elif isinstance(c_, dict):
                        nxt.extend(c_.values())
                elif typ == "filter":
                    if isinstance(c_, list):
                        for it in c_:
                            v = JP.eval(it, "." + val[0])
                            v = v[0] if v else None
                            if (str(v) == val[2]) == (val[1] == "=="):
                                nxt.append(it)
            cur = nxt
        return cur

    @staticmethod
    def fmt(v):
        if isinstance(v, (dict, list)):
            return json.dumps(v, separators=(",", ":"))
        if isinstance(v, bool):
            return str(v).lower()
        return str(v)

    @staticmethod
    def render_template(obj, template):
        template = template.strip()
        if template.startswith("'") and template.endswith("'"):
            template = template[1:-1]
        if "{" not in template:
            template = "{" + template + "}"
        parts = re.findall(r"\{(?:\"(?:[^\"\\]|\\.)*\"|[^{}])*\}|[^{]+", template)
        out = []

        def run(seq, ctx):
            i = 0
            while i < len(seq):
                p = seq[i]
                if p.startswith("{") and p.endswith("}"):
                    inner = p[1:-1].strip()
                    if inner.startswith("range "):
                        depth, j = 1, i + 1
                        while j < len(seq):
                            q = seq[j][1:-1].strip() if seq[j].startswith("{") else ""
                            if q.startswith("range "):
                                depth += 1
                            elif q == "end":
                                depth -= 1
                                if depth == 0:
                                    break
                            j += 1
                        body = seq[i + 1:j]
                        for item in JP.eval(ctx, inner[6:].strip()):
                            run(body, item)
                        i = j + 1
                        continue
                    if inner.startswith('"') and inner.endswith('"'):
                        out.append(inner[1:-1].encode().decode("unicode_escape"))
                    elif inner == "@":
                        out.append(JP.fmt(ctx))
                    else:
                        vals = JP.eval(ctx, inner if inner.startswith(("$", ".", "[")) else "." + inner)
                        out.append(" ".join(JP.fmt(v) for v in vals))
                else:
                    out.append(p)
                i += 1
        run(parts, obj)
        return "".join(out)


# ------------------------------------------------------------------ obtención de objetos
DERIVED = ("ReplicaSet", "Endpoints")


def list_objs(sess, cluster, kind, ns, all_ns):
    namespaced = resolve_kind(kind)[1]
    q_ns = None if (all_ns or not namespaced) else ns
    if not namespaced:
        q_ns = ""
    if kind == "ReplicaSet":
        out = []
        for d in sess.store.list("Deployment", q_ns, cluster):
            cur_hash = k8s.template_hash(d)
            for r in d["x-sim"].get("revisions", []):
                h = k8s.short_hash(r["template"], 10)
                pods = [p for p in k8s.owned_pods(sess.store, cluster, d["_ns"], "Deployment", d["_name"]) if p["x-sim"]["hash"] == h and not p["x-sim"].get("evicted")]
                desired = d["spec"]["replicas"] if h == cur_hash else len(pods)
                obj = {"apiVersion": "apps/v1", "kind": "ReplicaSet", "metadata": {"name": f"{d['_name']}-{h}", "namespace": d["_ns"],
                       "creationTimestamp": d["metadata"]["creationTimestamp"], "labels": {"app": d["_name"], "pod-template-hash": h},
                       "annotations": {"deployment.kubernetes.io/revision": str(r["revision"])},
                       "ownerReferences": [{"kind": "Deployment", "name": d["_name"]}]},
                       "spec": {"replicas": desired, "template": r["template"]},
                       "status": {"replicas": len(pods), "readyReplicas": sum(1 for p in pods if k8s.pod_is_ready(p))}}
                obj["_name"], obj["_ns"] = obj["metadata"]["name"], d["_ns"]
                out.append(obj)
        return out
    if kind == "Endpoints":
        out = []
        for s in sess.store.list("Service", q_ns, cluster):
            eps = k8s.endpoints_for(sess.store, cluster, s["_ns"], s)
            out.append({"apiVersion": "v1", "kind": "Endpoints", "metadata": {"name": s["_name"], "namespace": s["_ns"],
                        "creationTimestamp": s["metadata"]["creationTimestamp"]},
                        "subsets": [{"addresses": [{"ip": e.split(":")[0]} for e in eps], "ports": [{"port": int(eps[0].split(":")[1])}]}] if eps else [],
                        "_name": s["_name"], "_ns": s["_ns"], "_eps": eps})
        return out
    return sess.store.list(kind, q_ns, cluster)


def get_obj(sess, cluster, kind, name, ns):
    namespaced = resolve_kind(kind)[1]
    if kind in DERIVED:
        for o in list_objs(sess, cluster, kind, ns, False):
            if o["_name"] == name:
                return o
        return None
    o = sess.store.get(kind, name, ns if namespaced else "", cluster)
    if o is not None:
        o["_name"], o["_ns"] = name, ns if namespaced else ""
    return o


def not_found(kind, name):
    _, _, api, plural = resolve_kind(kind)
    group = api.split("/")[0] if "/" in api else ""
    return Fail(f'Error from server (NotFound): {plural}{"." + group if group else ""} "{name}" not found')


def parse_type_names(pos):
    """['deploy','a','b'] | ['deploy/a','svc/b'] | ['pods,svc'] -> [(Kind, name|None)]."""
    if not pos:
        raise Fail("You must specify the type of resource to get. Use \"kubectl api-resources\" for a complete list of supported resources.\n\n"
                   "error: Required resource not specified.")
    if "/" in pos[0]:
        out = []
        for p in pos:
            if "/" not in p:
                raise Fail(f"error: there is no need to specify a resource type as a separate argument when passing arguments in resource/name form (e.g. 'kubectl get resource/<resource_name>' instead of 'kubectl get resource resource/<resource_name>'")
            t, n = p.split("/", 1)
            out.append((resolve_kind(t)[0], n))
        return out
    kinds = []
    for t in pos[0].split(","):
        if t == "all":
            kinds += ["Pod", "Service", "Deployment", "ReplicaSet", "StatefulSet", "HorizontalPodAutoscaler", "CronJob", "Job"]
        else:
            kinds.append(resolve_kind(t)[0])
    names = pos[1:]
    if names and len(kinds) > 1:
        raise Fail("error: arguments in resource/name form must have a single resource and name")
    return [(k, n) for k in kinds for n in (names or [None])]


def field_match(obj, field):
    if not field:
        return True
    for cond in field.split(","):
        neg = "!=" in cond
        k, v = re.split(r"!=|==|=", cond, 1)
        r = render(obj)
        vals = JP.eval(r, "." + k)
        actual = str(vals[0]) if vals else ""
        if (actual == v) == neg:
            return False
    return True


# ------------------------------------------------------------------ impresoras
def _restarts(p):
    n = pod_restarts(p)
    if n and p["x-sim"].get("failing_since"):
        return f"{n} ({age(p['x-sim']['failing_since']) if seconds_since(p['x-sim']['failing_since']) < 60 else str(random.randint(1, 4)) + 'm'} ago)"
    return str(n)


def columns(kind, o, wide, store=None, cluster=None):
    md = o.get("metadata", {})
    a = age(md.get("creationTimestamp"))
    sp, st = o.get("spec", {}), o.get("status", {})
    if kind == "Pod":
        h = ["NAME", "READY", "STATUS", "RESTARTS", "AGE"]
        r = [md["name"], pod_ready_str(o), pod_display_status(o), _restarts(o), a]
        if wide:
            h += ["IP", "NODE", "NOMINATED NODE", "READINESS GATES"]
            r += [st.get("podIP", "<none>") if st.get("phase") != "Pending" or sp.get("nodeName") else "<none>", sp.get("nodeName", "<none>"), "<none>", "<none>"]
        return h, r
    if kind == "Deployment":
        ready = st.get("readyReplicas", 0)
        h = ["NAME", "READY", "UP-TO-DATE", "AVAILABLE", "AGE"]
        r = [md["name"], f"{ready}/{sp.get('replicas', 0)}", st.get("updatedReplicas", 0), st.get("availableReplicas", 0), a]
        if wide:
            ctrs = sp["template"]["spec"]["containers"]
            h += ["CONTAINERS", "IMAGES", "SELECTOR"]
            r += [",".join(c_["name"] for c_ in ctrs), ",".join(c_["image"] for c_ in ctrs), ",".join(f"{k}={v}" for k, v in sp["selector"]["matchLabels"].items())]
        return h, r
    if kind == "StatefulSet":
        h = ["NAME", "READY", "AGE"]
        r = [md["name"], f"{st.get('readyReplicas', 0)}/{sp.get('replicas', 0)}", a]
        if wide:
            h += ["CONTAINERS", "IMAGES"]
            r += [sp["template"]["spec"]["containers"][0]["name"], sp["template"]["spec"]["containers"][0]["image"]]
        return h, r
    if kind == "ReplicaSet":
        return ["NAME", "DESIRED", "CURRENT", "READY", "AGE"], [md["name"], sp.get("replicas", 0), st.get("replicas", 0), st.get("readyReplicas", 0), a]
    if kind == "Service":
        ports = ",".join(f"{p['port']}{':' + str(p['nodePort']) if p.get('nodePort') else ''}/{p.get('protocol', 'TCP')}" for p in sp.get("ports", []))
        ext = "<none>"
        if sp.get("type") == "LoadBalancer":
            ext = ((st.get("loadBalancer") or {}).get("ingress") or [{"ip": "<pending>"}])[0].get("ip")
        h = ["NAME", "TYPE", "CLUSTER-IP", "EXTERNAL-IP", "PORT(S)", "AGE"]
        r = [md["name"], sp.get("type", "ClusterIP"), sp.get("clusterIP", "None"), ext, ports, a]
        if wide:
            h.append("SELECTOR")
            r.append(",".join(f"{k}={v}" for k, v in (sp.get("selector") or {}).items()) or "<none>")
        return h, r
    if kind == "Node":
        ready = k8s.node_ready(o)
        conds = {c_["type"]: c_["status"] for c_ in st.get("conditions", [])}
        status = "Ready" if ready else "NotReady" if conds.get("Ready") in ("False", "Unknown") else "Unknown"
        if sp.get("unschedulable"):
            status += ",SchedulingDisabled"
        h = ["NAME", "STATUS", "ROLES", "AGE", "VERSION"]
        r = [md["name"], status, "<none>" if "aks" in md["name"] else "<none>", a, st["nodeInfo"]["kubeletVersion"]]
        if wide:
            h += ["INTERNAL-IP", "EXTERNAL-IP", "OS-IMAGE", "KERNEL-VERSION", "CONTAINER-RUNTIME"]
            r += [st["addresses"][0]["address"], "<none>", st["nodeInfo"]["osImage"], st["nodeInfo"]["kernelVersion"], st["nodeInfo"]["containerRuntimeVersion"]]
        return h, r
    if kind == "Namespace":
        return ["NAME", "STATUS", "AGE"], [md["name"], st.get("phase", "Active"), a]
    if kind == "ConfigMap":
        return ["NAME", "DATA", "AGE"], [md["name"], len(o.get("data") or {}), a]
    if kind == "Secret":
        return ["NAME", "TYPE", "DATA", "AGE"], [md["name"], o.get("type", "Opaque"), len(o.get("data") or {}), a]
    if kind == "Event":
        return ["LAST SEEN", "TYPE", "REASON", "OBJECT", "MESSAGE"], [age(o.get("lastTimestamp")), o.get("type"), o.get("reason"),
                                                                       f"{o['involvedObject']['kind'].lower()}/{o['involvedObject']['name']}", o.get("message", "")[:200]]
    if kind == "HorizontalPodAutoscaler":
        util = ((st.get("currentMetrics") or [{}])[0].get("resource", {}).get("current", {}).get("averageUtilization"))
        tgt = (sp.get("metrics") or [{}])[0].get("resource", {}).get("target", {}).get("averageUtilization", 80)
        return ["NAME", "REFERENCE", "TARGETS", "MINPODS", "MAXPODS", "REPLICAS", "AGE"], \
            [md["name"], f"{sp['scaleTargetRef']['kind']}/{sp['scaleTargetRef']['name']}", f"cpu: {util if util is not None else '<unknown>'}%/{tgt}%",
             sp.get("minReplicas", 1), sp["maxReplicas"], st.get("currentReplicas", 0), a]
    if kind == "Ingress":
        hosts = ",".join(r_["host"] for r_ in sp.get("rules", []))
        addr = ((st.get("loadBalancer") or {}).get("ingress") or [{}])[0].get("ip", "")
        return ["NAME", "CLASS", "HOSTS", "ADDRESS", "PORTS", "AGE"], [md["name"], sp.get("ingressClassName", "<none>"), hosts, addr, "80, 443", a]
    if kind == "CronJob":
        last = st.get("lastScheduleTime")
        return ["NAME", "SCHEDULE", "TIMEZONE", "SUSPEND", "ACTIVE", "LAST SCHEDULE", "AGE"], \
            [md["name"], sp.get("schedule"), "<none>", str(sp.get("suspend", False)).capitalize(), 0, age(last) if last else "<none>", a]
    if kind == "Job":
        return ["NAME", "STATUS", "COMPLETIONS", "DURATION", "AGE"], [md["name"], "Complete" if st.get("succeeded") else "Running",
                                                                      f"{st.get('succeeded', 0)}/1", "14s", a]
    if kind == "PersistentVolumeClaim":
        return ["NAME", "STATUS", "VOLUME", "CAPACITY", "ACCESS MODES", "STORAGECLASS", "AGE"], \
            [md["name"], st.get("phase", "Bound"), o.get("x-sim", {}).get("volume", "pvc-x"), st.get("capacity", {}).get("storage", ""), "RWO",
             sp.get("storageClassName", ""), a]
    if kind == "Endpoints":
        eps = o.get("_eps", [])
        return ["NAME", "ENDPOINTS", "AGE"], [md["name"], ",".join(eps[:3]) + (f" + {len(eps) - 3} more..." if len(eps) > 3 else "") if eps else "<none>", a]
    return ["NAME", "AGE"], [md.get("name"), a]


def short(kind):
    api = resolve_kind(kind)[2]
    return kind.lower() + ("." + api.split("/")[0] if "/" in api and api.split("/")[0] not in ("v1",) else "")


def print_objs(sess, cluster, items, o, show_kind=False, all_ns=False):
    """items: [(Kind, obj)]."""
    out_fmt = o.get("output") or ""
    if out_fmt in ("yaml", "json") or out_fmt.startswith(("jsonpath", "custom-columns", "go-template")) or out_fmt == "name":
        rendered = [render(ob, k) for k, ob in items]
        single = o.get("_single")
        if out_fmt == "name":
            return join(f"{short(k)}/{ob['metadata']['name']}" for k, ob in items)
        doc = rendered[0] if single and len(rendered) == 1 else {"apiVersion": "v1", "items": rendered, "kind": "List", "metadata": {"resourceVersion": ""}}
        if out_fmt == "yaml":
            return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)
        if out_fmt == "json":
            return json.dumps(doc, indent=4, ensure_ascii=False)
        if out_fmt.startswith("jsonpath"):
            tmpl = out_fmt.split("=", 1)[1] if "=" in out_fmt else ""
            if not tmpl:
                raise Fail("error: template format specified but no template given")
            return JP.render_template(doc, tmpl)
        if out_fmt.startswith("custom-columns"):
            spec = out_fmt.split("=", 1)[1]
            cols = [c_.split(":", 1) for c_ in spec.split(",")]
            rows = []
            for r in rendered:
                rows.append([" ".join(JP.fmt(v) for v in JP.eval(r, path)) or "<none>" for _, path in cols])
            return table([c_[0] for c_ in cols], rows)
        raise Fail(f"error: unable to match a printer suitable for the output format \"{out_fmt}\"")
    if out_fmt not in ("", "wide"):
        raise Fail(f'error: unable to match a printer suitable for the output format "{out_fmt}", allowed formats are: custom-columns,custom-columns-file,go-template,go-template-file,json,jsonpath,jsonpath-as-json,jsonpath-file,name,template,templatefile,wide,yaml')
    wide = out_fmt == "wide"
    blocks = []
    by_kind = {}
    for k, ob in items:
        by_kind.setdefault(k, []).append(ob)
    for k, obs in by_kind.items():
        headers, rows = None, []
        for ob in obs:
            h, r = columns(k, ob, wide)
            if show_kind:
                r[0] = f"{short(k)}/{r[0]}"
            if all_ns and resolve_kind(k)[1]:
                h = ["NAMESPACE"] + h
                r = [ob["metadata"].get("namespace", ob.get("_ns", ""))] + r
            if o.get("show_labels"):
                h = h + ["LABELS"]
                r = r + [",".join(f"{a}={b}" for a, b in (ob["metadata"].get("labels") or {}).items()) or "<none>"]
            headers = h
            rows.append(r)
        if headers:
            blocks.append(table(headers, rows) if not o.get("no_headers") else table(headers, rows).split("\n", 1)[-1])
    return "\n\n".join(blocks)


# ------------------------------------------------------------------ comando principal
@command("kubectl", help="CLI de Kubernetes (get, describe, logs, exec, apply -k, scale, rollout, set, top, port-forward...)",
         usage="kubectl <get|describe|logs|exec|apply|create|delete|scale|rollout|set|edit|patch|label|top|cordon|drain|port-forward|config|...>", area=A)
def kubectl(sess, args, stdin):
    sub, rest, glob = None, [], []
    i = 0
    while i < len(args):
        a = args[i]
        if a in GLOBAL_VALUE_FLAGS and sub is None:
            glob += args[i:i + 2]
            i += 2
            continue
        if a in GLOBAL_VALUE_FLAGS:
            rest += args[i:i + 2]
            i += 2
            continue
        if not a.startswith("-") and sub is None:
            sub = a
        else:
            rest.append(a)
        i += 1
    if sub is None:
        if "--help" in args or "-h" in args or not args:
            return HELP_TEXT
        if "version" in args or "--version" in args:
            sub = "version"
        else:
            raise Fail("error: unknown command; see 'kubectl --help'")
    fn = SUBS.get(sub)
    if not fn:
        from ..util import close_matches
        s = close_matches(sub, SUBS.keys())
        raise Fail(f'error: unknown command "{sub}" for "kubectl"' + (f"\n\nDid you mean this?\n\t{s[0]}" if s else ""))
    if sess.host["type"] == "pod":
        raise Fail("kubectl: not found (estás dentro de un pod)", 127)
    if glob and "--" in rest:
        k = rest.index("--")
        rest = rest[:k] + glob + rest[k:]
    else:
        rest = rest + glob
    return fn(sess, rest, stdin)


HELP_TEXT = """kubectl controls the Kubernetes cluster manager (simulado).

Basic Commands:      create, expose, run, set, get, explain, edit, delete
Deploy Commands:     rollout, scale, autoscale
Cluster Management:  cluster-info, top, cordon, uncordon, drain, taint
Troubleshooting:     describe, logs, exec, port-forward, cp, debug, events, auth
Advanced Commands:   diff, apply (-f / -k), patch, replace, wait, kustomize
Settings:            label, annotate
Other:               api-resources, config, version

Ejemplos:
  kubectl config get-contexts
  kubectl get pods -A -o wide
  kubectl describe pod <pod> -n backend
  kubectl logs deploy/php-api -n backend --tail=50 [--previous]
  kubectl apply -k ~/repos/platform-k8s/overlays/aks-dev
"""

SUBS = {}


def sub(*names):
    def deco(fn):
        for n in names:
            SUBS[n] = fn
        return fn
    return deco


# ------------------------------------------------------------------ get
@sub("get")
def k_get(sess, args, stdin):
    pos, o, _ = kparse(args, values={"chunk-size": ["--chunk-size"], "label-columns": ["-L", "--label-columns"]},
                       bools={"ignore-not-found": ["--ignore-not-found"], "raw": ["--raw"]})
    cluster, ns = target(sess, o)
    if not pos:
        parse_type_names(pos)
    pairs = parse_type_names(pos)
    if o["ns"] and not o["all_ns"] and not sess.store.get("Namespace", ns, "", cluster):
        if any(resolve_kind(k)[1] for k, _ in pairs):
            if all(n is None for _, n in pairs):
                return Result("", f"No resources found in {ns} namespace.", 0)
    items, errors = [], []
    sel = k8s.parse_selector(o["selector"])
    show_kind = len({k for k, _ in pairs}) > 1 or "/" in pos[0]
    for kind, name in pairs:
        if name:
            ob = get_obj(sess, cluster, kind, name, ns)
            if not ob:
                if not o["ignore-not-found"]:
                    errors.append(not_found(kind, name).msg)
                continue
            items.append((kind, ob))
        else:
            obs = list_objs(sess, cluster, kind, ns, o["all_ns"])
            obs = [ob for ob in obs if k8s.selector_match(ob["metadata"].get("labels") or {}, sel) and field_match(ob, o["field"])]
            if kind == "Event":
                obs.sort(key=lambda e: e.get("lastTimestamp", ""))
            items.extend((kind, ob) for ob in obs)
    if o["sortby"]:
        path = o["sortby"].strip("{}")

        def sk(it):
            v = JP.eval(render(it[1], it[0]), path if path.startswith(".") else "." + path)
            v = v[0] if v else ""
            return (0, float(v)) if isinstance(v, (int, float)) else (1, str(v))
        items.sort(key=sk)
    if not items:
        if errors:
            raise Fail("\n".join(errors))
        if o["ignore-not-found"]:
            return ""
        where = "" if o["all_ns"] or not resolve_kind(pairs[0][0])[1] else f" in {ns} namespace"
        return Result("", f"No resources found{where}.", 0)
    o["_single"] = len(pairs) == 1 and pairs[0][1] is not None
    out = print_objs(sess, cluster, items, o, show_kind=show_kind, all_ns=o["all_ns"])
    if o["watch"]:
        out += "\n(simulador: -w muestra una sola instantánea; repite el comando para ver cambios)"
    return Result(out + ("\n" if out and not out.endswith("\n") else ""), "\n".join(errors), 1 if errors else 0)


@sub("events")
def k_events(sess, args, stdin):
    pos, o, _ = kparse(args, values={"for": ["--for"], "types": ["--types"]})
    cluster, ns = target(sess, o)
    evs = list_objs(sess, cluster, "Event", ns, o["all_ns"])
    if o["for"]:
        k, _, n = o["for"].partition("/")
        evs = [e for e in evs if e["involvedObject"]["name"] == n]
    if o["types"]:
        evs = [e for e in evs if e["type"] in o["types"].split(",")]
    evs.sort(key=lambda e: e.get("lastTimestamp", ""))
    if not evs:
        return Result("", f"No events found in {ns} namespace.", 0)
    return print_objs(sess, cluster, [("Event", e) for e in evs], o, all_ns=o["all_ns"])


# ------------------------------------------------------------------ describe
def _fmt_env(store, cluster, ns, ctr):
    lines = []
    for e in ctr.get("env", []) or []:
        if "value" in e:
            lines.append(f"      {e['name']}:  {e['value']}")
        else:
            vf = e.get("valueFrom", {})
            ref = vf.get("secretKeyRef") or vf.get("configMapKeyRef") or {}
            src = "secret" if "secretKeyRef" in vf else "configmap"
            lines.append(f"      {e['name']}:  <set to the key '{ref.get('key')}' in {src} '{ref.get('name')}'>  Optional: false")
    froms = []
    for ref in ctr.get("envFrom", []) or []:
        if "configMapRef" in ref:
            froms.append(f"      {ref['configMapRef']['name']}  ConfigMap  Optional: false")
        if "secretRef" in ref:
            froms.append(f"      {ref['secretRef']['name']}  Secret  Optional: false")
    out = []
    if froms:
        out += ["    Environment Variables from:"] + froms
    out += ["    Environment:" + ("" if lines else "  <none>")] + lines
    return out


def _events_for(sess, cluster, ns, kind, name, prefix=False):
    evs = [e for e in sess.store.list("Event", ns, cluster) if e["involvedObject"]["kind"] == kind and
           (e["involvedObject"]["name"] == name or (prefix and e["involvedObject"]["name"].startswith(name)))]
    evs.sort(key=lambda e: e.get("lastTimestamp", ""))
    if not evs:
        return ["Events:  <none>"]
    rows = [[e["type"], e["reason"], f"{age(e['lastTimestamp'])}" + (f" (x{e['count']} over {age(e['firstTimestamp'])})" if e.get("count", 1) > 1 else ""),
             e.get("source", {}).get("component", "kubelet"), e["message"]] for e in evs[-15:]]
    t = table(["Type", "Reason", "Age", "From", "Message"], rows)
    lines = t.split("\n")
    sep = "  " + "  ".join("-" * len(h) for h in ["Type", "Reason", "Age", "From", "Message"])
    return ["Events:", "  " + lines[0], sep] + ["  " + l for l in lines[1:]]


def describe_pod(sess, cluster, p):
    md, sp, st = p["metadata"], p["spec"], p["status"]
    owner = md.get("ownerReferences", [{}])[0]
    ctrl = f"ReplicaSet/{owner.get('rs')}" if owner.get("kind") == "ReplicaSet" else f"{owner.get('kind')}/{owner.get('name')}" if owner.get("kind") else "<none>"
    lines = [f"Name:             {md['name']}", f"Namespace:        {md['namespace']}", "Priority:         0", "Service Account:  default",
             f"Node:             {sp.get('nodeName', '<none>')}" + (f"/{p['x-sim'].get('hostIP')}" if sp.get("nodeName") else ""),
             f"Start Time:       {md['creationTimestamp']}", "Labels:           " + "\n                  ".join(f"{k}={v}" for k, v in md.get("labels", {}).items()),
             "Annotations:      <none>", f"Status:           {st.get('phase')}" + (f"\nReason:           {st['reason']}\nMessage:          {st.get('message')}" if st.get("reason") else ""),
             f"IP:               {st.get('podIP', '')}", f"Controlled By:    {ctrl}", "Containers:"]
    css = {cs["name"]: cs for cs in st.get("containerStatuses", [])}
    for ctr in sp["containers"]:
        cs = css.get(ctr["name"], {})
        lines += [f"  {ctr['name']}:", f"    Container ID:   containerd://{k8s.short_hash(md['name'] + ctr['name'], 32)}" if cs else "    Container ID:",
                  f"    Image:          {ctr['image']}", f"    Image ID:       " + (f"{ctr['image'].split(':')[0]}@sha256:{k8s.short_hash(ctr['image'], 32)}" if cs.get("state", {}).get("running") or cs.get("lastState") else ""),
                  f"    Port:           {ctr.get('ports', [{}])[0].get('containerPort', '<none>')}/TCP" if ctr.get("ports") else "    Port:           <none>"]
        state = cs.get("state", {})
        if "running" in state:
            lines += ["    State:          Running", f"      Started:      {state['running'].get('startedAt')}"]
        elif "waiting" in state:
            lines += ["    State:          Waiting", f"      Reason:       {state['waiting'].get('reason')}"]
        else:
            lines += ["    State:          Waiting", "      Reason:       ContainerCreating" if sp.get("nodeName") else "      Reason:       Pending"]
        last = cs.get("lastState", {}).get("terminated")
        if last:
            lines += ["    Last State:     Terminated", f"      Reason:       {last['reason']}", f"      Exit Code:    {last['exitCode']}",
                      f"      Started:      {last['startedAt']}", f"      Finished:     {last['finishedAt']}"]
        lines += [f"    Ready:          {str(cs.get('ready', False)).capitalize()}", f"    Restart Count:  {pod_restarts(p) if cs else 0}"]
        res = ctr.get("resources", {})
        if res.get("limits"):
            lines += ["    Limits:"] + [f"      {k}:  {v}" for k, v in res["limits"].items()]
        if res.get("requests"):
            lines += ["    Requests:"] + [f"      {k}:  {v}" for k, v in res["requests"].items()]
        rp = ctr.get("readinessProbe")
        if rp:
            how = f"http-get http://:{rp['httpGet']['port']}{rp['httpGet'].get('path') or '/'}" if "httpGet" in rp else f"tcp-socket :{rp.get('tcpSocket', {}).get('port')}"
            lines.append(f"    Readiness:      {how} delay=0s timeout=1s period={rp.get('periodSeconds', 10)}s #success=1 #failure=3")
        lines += _fmt_env(sess.store, cluster, md["namespace"], ctr)
        lines.append("    Mounts:\n      /var/run/secrets/kubernetes.io/serviceaccount from kube-api-access (ro)")
    lines.append("Conditions:\n  Type              Status")
    for c_ in st.get("conditions", []):
        lines.append(f"  {c_['type']:<17} {c_['status']}")
    lines += ["QoS Class:                   Burstable", "Node-Selectors:              <none>",
              "Tolerations:                 node.kubernetes.io/not-ready:NoExecute op=Exists for 300s\n                             node.kubernetes.io/unreachable:NoExecute op=Exists for 300s"]
    lines += _events_for(sess, cluster, md["namespace"], "Pod", md["name"])
    return join(lines)


def describe_workload(sess, cluster, d):
    md, sp, st = d["metadata"], d["spec"], d["status"]
    ctr = k8s.main_container(d)
    lines = [f"Name:                   {md['name']}", f"Namespace:              {md['namespace']}", f"CreationTimestamp:      {md['creationTimestamp']}",
             "Labels:                 " + ", ".join(f"{k}={v}" for k, v in md.get("labels", {}).items()),
             "Annotations:            " + ("\n                        ".join(f"{k}: {v}" for k, v in md.get("annotations", {}).items()) or "<none>"),
             f"Selector:               " + ",".join(f"{k}={v}" for k, v in sp["selector"]["matchLabels"].items()),
             f"Replicas:               {sp['replicas']} desired | {st.get('updatedReplicas', 0)} updated | {st.get('replicas', 0)} total | {st.get('availableReplicas', 0)} available | {st.get('unavailableReplicas', 0)} unavailable"]
    if d["kind"] == "Deployment":
        lines += [f"StrategyType:           {sp['strategy']['type']}", "MinReadySeconds:        0",
                  f"RollingUpdateStrategy:  {sp['strategy'].get('rollingUpdate', {}).get('maxUnavailable', '25%')} max unavailable, {sp['strategy'].get('rollingUpdate', {}).get('maxSurge', '25%')} max surge"]
    lines += ["Pod Template:", "  Labels:  " + ", ".join(f"{k}={v}" for k, v in sp["template"]["metadata"].get("labels", {}).items()), "  Containers:",
              f"   {ctr['name']}:", f"    Image:      {ctr['image']}", f"    Port:       {ctr.get('ports', [{}])[0].get('containerPort', '<none>')}/TCP" if ctr.get("ports") else "    Port:       <none>"]
    res = ctr.get("resources", {})
    if res.get("limits"):
        lines += ["    Limits:"] + [f"      {k}:  {v}" for k, v in res["limits"].items()]
    if res.get("requests"):
        lines += ["    Requests:"] + [f"      {k}:  {v}" for k, v in res["requests"].items()]
    lines += _fmt_env(sess.store, cluster, md["namespace"], ctr)
    lines.append("Conditions:\n  Type           Status  Reason\n  ----           ------  ------")
    for c_ in st.get("conditions", []):
        lines.append(f"  {c_['type']:<14} {c_['status']:<7} {c_.get('reason', '')}")
    if d["kind"] == "Deployment":
        cur = f"{md['name']}-{k8s.template_hash(d)}"
        olds = [f"{md['name']}-{k8s.short_hash(r['template'], 10)}" for r in d["x-sim"].get("revisions", []) if k8s.short_hash(r["template"], 10) != k8s.template_hash(d)]
        old_running = [o_ for o_ in olds if any(p["x-sim"]["hash"] == o_.rsplit("-", 1)[1] for p in k8s.owned_pods(sess.store, cluster, md["namespace"], "Deployment", md["name"]))]
        lines += [f"OldReplicaSets:  {', '.join(old_running) if old_running else '<none>'}",
                  f"NewReplicaSet:   {cur} ({st.get('updatedReplicas', 0)}/{sp['replicas']} replicas created)"]
    lines += _events_for(sess, cluster, md["namespace"], d["kind"], md["name"])
    return join(lines)


def describe_node(sess, cluster, n):
    md, sp, st = n["metadata"], n["spec"], n["status"]
    pods = [p for p in sess.store.list("Pod", None, cluster) if p["spec"].get("nodeName") == md["name"] and p["status"].get("phase") in ("Running", "Pending")]
    req_mem = sum(k8s.pod_mem_request(p) for p in pods)
    req_cpu = sum(cpu_to_m(c_.get("resources", {}).get("requests", {}).get("cpu")) or 0 for p in pods for c_ in p["spec"]["containers"])
    lim_mem = sum(mem_to_mi(c_.get("resources", {}).get("limits", {}).get("memory")) or 0 for p in pods for c_ in p["spec"]["containers"])
    alloc_mem = mem_to_mi(st["allocatable"]["memory"])
    alloc_cpu = cpu_to_m(st["allocatable"]["cpu"])
    taints = sp.get("taints", [])
    if sp.get("unschedulable"):
        taints = [{"key": "node.kubernetes.io/unschedulable", "effect": "NoSchedule"}] + taints
    if k8s.node_condition(n, "DiskPressure"):
        taints = [{"key": "node.kubernetes.io/disk-pressure", "effect": "NoSchedule"}] + taints
    if not k8s.node_ready(n):
        taints = [{"key": "node.kubernetes.io/unreachable", "effect": "NoExecute"}, {"key": "node.kubernetes.io/unreachable", "effect": "NoSchedule"}] + taints
    lines = [f"Name:               {md['name']}", "Roles:              <none>", "Labels:             " + "\n                    ".join(f"{k}={v}" for k, v in md["labels"].items()),
             f"CreationTimestamp:  {md['creationTimestamp']}",
             "Taints:             " + ("\n                    ".join(f"{t['key']}{'=' + t['value'] if t.get('value') else ''}:{t['effect']}" for t in taints) or "<none>"),
             f"Unschedulable:      {str(bool(sp.get('unschedulable'))).lower()}", "Conditions:",
             "  Type             Status  LastTransitionTime                Reason                       Message",
             "  ----             ------  ------------------                ------                       -------"]
    for c_ in st["conditions"]:
        lines.append(f"  {c_['type']:<16} {c_['status']:<7} {c_.get('lastTransitionTime', ''):<33} {c_.get('reason', ''):<28} {c_.get('message', '')}")
    lines += ["Addresses:", f"  InternalIP:  {st['addresses'][0]['address']}", f"  Hostname:    {md['name']}", "Capacity:"] + \
             [f"  {k}:{' ' * (18 - len(k))}{v}" for k, v in st["capacity"].items()] + ["Allocatable:"] + \
             [f"  {k}:{' ' * (18 - len(k))}{v}" for k, v in st["allocatable"].items()] + \
             ["System Info:", f"  Kernel Version:             {st['nodeInfo']['kernelVersion']}", f"  OS Image:                   {st['nodeInfo']['osImage']}",
              f"  Container Runtime Version:  {st['nodeInfo']['containerRuntimeVersion']}", f"  Kubelet Version:            {st['nodeInfo']['kubeletVersion']}",
              f"PodCIDR:                      {sp.get('podCIDR')}", f"Non-terminated Pods:          ({len(pods)} in total)",
              "  Namespace                   Name                                   CPU Requests  Memory Requests  Age",
              "  ---------                   ----                                   ------------  ---------------  ---"]
    for p in pods:
        c0 = p["spec"]["containers"][0].get("resources", {}).get("requests", {})
        lines.append(f"  {p['_ns']:<27} {p['_name']:<38} {c0.get('cpu', '0'):<13} {c0.get('memory', '0'):<16} {age(p['metadata']['creationTimestamp'])}")
    lines += ["Allocated resources:", "  (Total limits may be over 100 percent, i.e., overcommitted.)", "  Resource           Requests       Limits",
              "  --------           --------       ------", f"  cpu                {int(req_cpu)}m ({int(req_cpu / alloc_cpu * 100)}%)",
              f"  memory             {int(req_mem)}Mi ({int(req_mem / alloc_mem * 100)}%)   {int(lim_mem)}Mi ({int(lim_mem / alloc_mem * 100)}%)"]
    lines += _events_for(sess, cluster, "default", "Node", md["name"])
    return join(lines)


def describe_generic(sess, cluster, kind, ob):
    r = render(ob, kind)
    md = r.get("metadata", {})
    lines = [f"Name:         {md.get('name')}"]
    if md.get("namespace"):
        lines.append(f"Namespace:    {md['namespace']}")
    lines.append("Labels:       " + (", ".join(f"{k}={v}" for k, v in (md.get("labels") or {}).items()) or "<none>"))
    lines.append("Annotations:  " + (", ".join(f"{k}: {v}" for k, v in (md.get("annotations") or {}).items()) or "<none>"))
    if kind == "Secret":
        lines += ["", f"Type:  {r.get('type')}", "", "Data", "===="] + [f"{k}:  {len(b64d(v))} bytes" for k, v in (r.get("data") or {}).items()]
    elif kind == "ConfigMap":
        lines += ["", "Data", "===="]
        for k, v in (r.get("data") or {}).items():
            lines += [f"{k}:", "----", v, ""]
    elif kind == "Service":
        sp = r["spec"]
        eps = k8s.endpoints_for(sess.store, cluster, md["namespace"], ob)
        lines += [f"Selector:          {','.join(f'{k}={v}' for k, v in (sp.get('selector') or {}).items())}", f"Type:              {sp.get('type')}",
                  f"IP:                {sp.get('clusterIP')}", f"Port:              {sp['ports'][0].get('name', '<unset>')}  {sp['ports'][0]['port']}/TCP",
                  f"TargetPort:        {sp['ports'][0].get('targetPort')}/TCP", f"Endpoints:         {','.join(eps) if eps else '<none>'}",
                  "Session Affinity:  None"]
        lines += _events_for(sess, cluster, md["namespace"], "Service", md["name"])
    elif kind == "HorizontalPodAutoscaler":
        sp, st = r["spec"], r.get("status", {})
        util = ((st.get("currentMetrics") or [{}])[0].get("resource", {}).get("current", {}).get("averageUtilization"))
        lines += [f"Reference:                                             {sp['scaleTargetRef']['kind']}/{sp['scaleTargetRef']['name']}",
                  f"Metrics:                                               ( current / target )",
                  f"  resource cpu on pods  (as a percentage of request):  {util if util is not None else '<unknown>'}% / {(sp.get('metrics') or [{}])[0].get('resource', {}).get('target', {}).get('averageUtilization', 80)}%",
                  f"Min replicas:                                          {sp.get('minReplicas', 1)}", f"Max replicas:                                          {sp['maxReplicas']}",
                  f"Deployment pods:                                       {st.get('currentReplicas', 0)} current / {st.get('desiredReplicas', 0)} desired"]
        lines += _events_for(sess, cluster, md["namespace"], "HorizontalPodAutoscaler", md["name"])
    else:
        body = {k: v for k, v in r.items() if k not in ("apiVersion", "kind", "metadata")}
        lines.append(yaml.safe_dump(body, sort_keys=False, allow_unicode=True).rstrip())
        lines += _events_for(sess, cluster, md.get("namespace", "default"), kind, md.get("name"))
    return join(lines)


@sub("describe")
def k_describe(sess, args, stdin):
    pos, o, _ = kparse(args)
    cluster, ns = target(sess, o)
    pairs = parse_type_names(pos)
    out = []
    sel = k8s.parse_selector(o["selector"])
    for kind, name in pairs:
        if name:
            obs = [get_obj(sess, cluster, kind, name, ns)]
            if obs[0] is None:
                # describe admite prefijos de nombre
                obs = [x for x in list_objs(sess, cluster, kind, ns, False) if x["_name"].startswith(name)]
                if not obs:
                    raise not_found(kind, name)
        else:
            obs = [x for x in list_objs(sess, cluster, kind, ns, o["all_ns"]) if k8s.selector_match(x["metadata"].get("labels") or {}, sel)]
        for ob in obs:
            if kind == "Pod":
                out.append(describe_pod(sess, cluster, ob))
            elif kind in k8s.WORKLOADS:
                out.append(describe_workload(sess, cluster, ob))
            elif kind == "Node":
                out.append(describe_node(sess, cluster, ob))
            else:
                out.append(describe_generic(sess, cluster, kind, ob))
    if not out:
        return Result("", f"No resources found in {ns} namespace.", 0)
    return "\n\n".join(x.rstrip("\n") for x in out)


# ------------------------------------------------------------------ logs
def resolve_pod(sess, cluster, ns, ref, o=None):
    if "/" in ref:
        t, name = ref.split("/", 1)
        kind = resolve_kind(t)[0]
        if kind == "Pod":
            p = sess.store.get("Pod", name, ns, cluster)
            if not p:
                raise Fail(f'Error from server (NotFound): pods "{name}" not found')
            p["_name"], p["_ns"] = name, ns
            return p
        if kind not in k8s.WORKLOADS:
            raise Fail(f"error: cannot attach to {kind}: selector for {kind} not implemented")
        wl = sess.store.get(kind, name, ns, cluster)
        if not wl:
            raise not_found(kind, name)
        pods = [p for p in k8s.owned_pods(sess.store, cluster, ns, kind, name) if not p["x-sim"].get("evicted")]
        if not pods:
            raise Fail(f"error: timed out waiting for the condition (no hay pods para {kind.lower()}/{name})")
        pods.sort(key=lambda p: (not k8s.pod_is_ready(p), p["_name"]))
        if len(pods) > 1 and o is not None:
            o["_picked_from"] = f"Found {len(pods)} pods, using pod/{pods[0]['_name']}"
        return pods[0]
    p = sess.store.get("Pod", ref, ns, cluster)
    if not p:
        raise Fail(f'Error from server (NotFound): pods "{ref}" not found')
    p["_name"], p["_ns"] = ref, ns
    return p


def pod_logs(sess, cluster, p, container=None, previous=False):
    name = p["metadata"]["name"]
    ctrs = [c_["name"] for c_ in p["spec"]["containers"]]
    if container is None and len(ctrs) > 1:
        raise Fail(f'error: a container name must be specified for pod {name}, choose one of: [{" ".join(ctrs)}]')
    cname = container or ctrs[0]
    if cname not in ctrs:
        raise Fail(f'error: container {cname} is not valid for pod {name}')
    d = p["x-sim"].get("diag") or {}
    st = d.get("state")
    if p["status"].get("phase") == "Failed" and p["status"].get("reason") == "Evicted":
        raise Fail(f'Error from server (BadRequest): container "{cname}" in pod "{name}" is not available (pod desalojado: {p["status"].get("message")})')
    if st == "pending":
        raise Fail(f'Error from server (BadRequest): container "{cname}" in pod "{name}" is waiting to start: ContainerCreating')
    if st == "waiting":
        reason = d.get("reason")
        if reason == "ImagePullBackOff":
            raise Fail(f'Error from server (BadRequest): container "{cname}" in pod "{name}" is waiting to start: trying and failing to pull image')
        raise Fail(f'Error from server (BadRequest): container "{cname}" in pod "{name}" is waiting to start: {reason}')
    if previous:
        if pod_restarts(p) == 0:
            raise Fail(f'Error from server (BadRequest): previous terminated container "{cname}" in pod "{name}" not found')
        return d.get("logs") or []
    logs = list(d.get("logs") or [])
    if st == "running" and p["x-sim"].get("workload_kind") in k8s.WORKLOADS:
        wl = sess.store.get(p["x-sim"]["workload_kind"], p["x-sim"]["workload"], p["metadata"]["namespace"], cluster)
        if wl:
            extra = k8s.app_logs(wl.get("x-sim", {}), 4)
            deg = k8s.app_degradation(sess.store, cluster, wl)
            if deg:
                extra += deg["logs"][:2]
            if not d.get("ready") and d.get("dep_down"):
                extra = [l for l in d["logs"] if "ERROR" in l or "error" in l]
            logs += extra
    return logs


@sub("logs")
def k_logs(sess, args, stdin):
    pos, o, _ = kparse(args, values={"c": ["-c", "--container"], "tail": ["--tail"], "since": ["--since"], "since-time": ["--since-time"],
                                     "limit-bytes": ["--limit-bytes"], "max-log-requests": ["--max-log-requests"], "pod-running-timeout": ["--pod-running-timeout"]},
                       bools={"p": ["-p", "--previous"], "f": ["-f", "--follow"], "timestamps": ["--timestamps"], "all-containers": ["--all-containers"],
                              "prefix": ["--prefix"], "ignore-errors": ["--ignore-errors"]})
    cluster, ns = target(sess, o)
    pods = []
    if o["selector"]:
        sel = k8s.parse_selector(o["selector"])
        pods = [p for p in sess.store.list("Pod", None if o["all_ns"] else ns, cluster) if k8s.selector_match(p["metadata"].get("labels", {}), sel)]
        if not pods:
            return Result("", f"No resources found in {ns} namespace.", 0)
    else:
        if not pos:
            raise Fail("error: expected 'logs [-f] [-p] (POD | TYPE/NAME) [-c CONTAINER]'.\nPOD or TYPE/NAME is a required argument for the logs command")
        if len(pos) > 1 and not o["c"]:
            o["c"] = pos[1]
        pods = [resolve_pod(sess, cluster, ns, pos[0], o)]
    out, errs = [], []
    for p in pods:
        try:
            lines = pod_logs(sess, cluster, p, o["c"] if not o["all-containers"] else None, o["p"]) if not o["all-containers"] else \
                pod_logs(sess, cluster, p, p["spec"]["containers"][0]["name"], o["p"])
        except Fail as e:
            if o["selector"]:
                errs.append(e.msg)
                continue
            raise
        if o["tail"] and o["tail"] != "-1":
            lines = lines[-int(o["tail"]):]
        prefix = f"[pod/{p['metadata']['name']}/{p['spec']['containers'][0]['name']}] " if (o["prefix"] or (o["selector"] and len(pods) > 1)) else ""
        out += [prefix + (now_iso() + " " if o["timestamps"] else "") + l for l in lines]
    if o["f"]:
        out.append("(simulador: -f no se queda escuchando)")
    return Result(join(out), "\n".join(([o["_picked_from"]] if o.get("_picked_from") else []) + errs), 0)


# ------------------------------------------------------------------ exec / debug / run
POD_BASE_TOOLS = {"ls", "cat", "echo", "env", "printenv", "ps", "sh", "bash", "ash", "exit", "logout", "pwd", "cd", "head", "tail", "grep",
                  "hostname", "date", "df", "id", "whoami", "uname", "sleep", "kill", "touch", "mkdir", "rm", "cp", "mv", "wc", "sort",
                  "uniq", "cut", "awk", "sed", "find", "free", "top", "test", "[", "true", "false", "tr", "xargs", "less", "more", "stat",
                  "base64", "tee", "du", "printf", "seq", "export", "unset", "clear", "history", "file", "vi", "dmesg", "uptime"}
TOOLS_BY_IMAGE = {
    "php-api": {"curl", "php", "nslookup", "getent", "openssl", "composer"},
    "go-": {"wget", "nslookup", "nc", "ping"},
    "webapp": {"wget", "curl", "nginx"},
    "mysql": {"mysql", "mysqldump", "mysqladmin", "mysqlcheck", "mysqlimport", "openssl"},
    "redis": {"redis-cli", "redis-benchmark"},
    "rabbitmq": {"rabbitmqctl", "rabbitmq-diagnostics", "rabbitmq-plugins", "rabbitmq-queues", "rabbitmqadmin", "curl"},
    "mongo": {"mongosh", "mongo", "mongodump", "mongorestore", "mongoexport", "mongoimport"},
    "grafana": {"grafana-cli", "curl", "wget"},
    "prometheus": {"promtool", "wget"},
    "alertmanager": {"amtool", "wget"},
    "loki": {"wget"},
    "netshoot": {"curl", "wget", "dig", "nslookup", "host", "nc", "ping", "tcpdump", "ip", "ss", "netstat", "traceroute", "mtr", "nmap",
                 "iptables", "openssl", "ifconfig", "route", "telnet", "jq", "lsof", "strace", "ab"},
    "busybox": {"wget", "nslookup", "nc", "ping", "telnet", "ip", "ifconfig", "route", "traceroute"},
    "alpine": {"wget", "nslookup", "nc", "ping"},
    "curl": {"curl"},
    "nginx": {"curl", "wget"},
}


def pod_allows(sess, host, name):
    if name in POD_BASE_TOOLS:
        if host.get("distroless") and name not in ("exit", "logout"):
            return False
        return True
    image = host.get("image", "")
    for key, tools in TOOLS_BY_IMAGE.items():
        if (key in image or key in host.get("pod", "")) and name in tools:
            return True
    return False


def pod_env(sess, host):
    p = sess.store.get("Pod", host["pod"], host["ns"], host["cluster"])
    if not p:
        return {}
    ctr = p["spec"]["containers"][0]
    env, _ = k8s.effective_env(sess.store, host["cluster"], host["ns"], ctr)
    base = {"HOSTNAME": host["pod"], "KUBERNETES_SERVICE_HOST": "10.0.0.1", "KUBERNETES_SERVICE_PORT": "443",
            "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root"}
    for s in sess.store.list("Service", host["ns"], host["cluster"]):
        key = s["_name"].upper().replace("-", "_")
        base[f"{key}_SERVICE_HOST"] = s["spec"].get("clusterIP", "")
        base[f"{key}_SERVICE_PORT"] = str(s["spec"]["ports"][0]["port"])
    base.update(env)
    return base


def enter_pod(sess, cluster, p, container=None, image=None, rm=False, debug=False):
    vfs_host = {"type": "pod", "cluster": cluster, "ns": p["metadata"]["namespace"], "pod": p["metadata"]["name"],
                "container": container or p["spec"]["containers"][0]["name"], "image": image or p["spec"]["containers"][0]["image"],
                "cwd": "/var/www/html" if "php" in p["metadata"]["name"] and not debug else "/", "rm": rm}
    sess.state.setdefault("host_stack", []).append(vfs_host)
    sess.save()
    vfs = sess.vfs
    if not vfs.exists("/etc"):
        for d in ("/etc", "/tmp", "/var", "/var/log", "/root", "/app", "/data"):
            vfs.mkdir(d, parents=True)
        vfs.write("/etc/hostname", p["metadata"]["name"] + "\n")
        vfs.write("/etc/resolv.conf", f"search {p['metadata']['namespace']}.svc.cluster.local svc.cluster.local cluster.local\nnameserver 10.0.0.10\noptions ndots:5\n")
        if "php" in p["metadata"]["name"]:
            vfs.mkdir("/var/www/html", parents=True)
            vfs.write("/var/www/html/artisan", "#!/usr/bin/env php\n<?php // Laravel artisan\n")
            vfs.write("/var/www/html/.env.example", "APP_ENV=\nDB_HOST=\nDB_DATABASE=\nDB_USERNAME=\nDB_PASSWORD=\nREDIS_HOST=\n")
    return vfs_host


def restart_container(sess, host):
    p = sess.store.get("Pod", host["pod"], host["ns"], host["cluster"])
    if p:
        p["x-sim"]["restarts_base"] = p["x-sim"].get("restarts_base", 0) + 1
        p["x-sim"]["started_at"] = now_iso()
        sess.store.put("Pod", host["pod"], p, host["ns"], host["cluster"])
        k8s.emit_event(sess.store, host["cluster"], host["ns"], "Pod", host["pod"], "Normal", "Started", f"Started container {host['container']}")


@sub("exec")
def k_exec(sess, args, stdin):
    pos, o, rest = kparse(args, values={"c": ["-c", "--container"]}, bools={"i": ["-i", "--stdin"], "t": ["-t", "--tty"], "q": ["-q", "--quiet"]})
    cluster, ns = target(sess, o, write=True, verb="create", resource="pods/exec")
    if not pos:
        raise Fail("error: expected 'exec (POD | TYPE/NAME) [-c CONTAINER] [flags] -- COMMAND [args...]'.\nPOD or TYPE/NAME is a required argument for the exec command")
    if rest is None:
        if len(pos) > 1:
            raise Fail("error: exec [POD] [COMMAND] is not supported anymore. Use exec [POD] -- [COMMAND] instead")
        raise Fail("error: you must specify at least one command for the container")
    if not rest:
        raise Fail("error: you must specify at least one command for the container")
    p = resolve_pod(sess, cluster, ns, pos[0])
    cname = o["c"] or p["spec"]["containers"][0]["name"]
    if cname not in [c_["name"] for c_ in p["spec"]["containers"]]:
        raise Fail(f'error: unable to upgrade connection: container {cname} not found in pod {p["metadata"]["name"]}')
    d = p["x-sim"].get("diag") or {}
    if p["status"].get("phase") != "Running" or d.get("state") in ("waiting", "pending"):
        raise Fail(f"error: unable to upgrade connection: container not found (\"{cname}\")")
    if d.get("state") == "crash":
        raise Fail(f"error: Internal error occurred: error executing command in container: container is in CrashLoopBackOff (reinicia continuamente; usa 'kubectl logs --previous' o 'kubectl debug')")
    host = enter_pod(sess, cluster, p, cname)
    if "go-" in p["metadata"]["name"] and rest[0] in ("bash",):
        sess.state["host_stack"].pop()
        sess.save()
        raise Fail('OCI runtime exec failed: exec failed: unable to start container process: exec: "bash": executable file not found in $PATH: unknown\n'
                   'command terminated with exit code 126 (imagen alpine: usa sh)', 126)
    shells = ("sh", "bash", "ash", "/bin/sh", "/bin/bash")
    if rest[0] in shells and len(rest) == 1:
        if not (o["i"] and o["t"]):
            sess.state["host_stack"].pop()
            sess.save()
            return Result("", "(sin -it la shell termina inmediatamente: usa 'kubectl exec -it ... -- sh')", 0)
        return f"(dentro de {p['metadata']['name']} / contenedor {cname}; 'exit' para salir)"
    from ..shell import Shell
    import shlex
    try:
        if rest[0] in shells and len(rest) >= 3 and rest[1] == "-c":
            line = rest[2]
        else:
            if not pod_allows(sess, host, rest[0].rsplit("/", 1)[-1]):
                raise Fail(f'OCI runtime exec failed: exec failed: unable to start container process: exec: "{rest[0]}": executable file not found in $PATH: unknown\n'
                           f"command terminated with exit code 126", 126)
            line = " ".join(shlex.quote(a) for a in rest)
        r = Shell(sess).capture(line, stdin)
    finally:
        hs = sess.state.get("host_stack") or []
        if hs and hs[-1] is host or (hs and hs[-1].get("pod") == host["pod"]):
            hs.pop()
        sess.save()
    err = r.err
    if r.rc and r.rc not in (0,):
        err = (err + "\n" if err else "") + f"command terminated with exit code {r.rc}"
    return Result(r.out, err, r.rc)


@sub("debug")
def k_debug(sess, args, stdin):
    pos, o, rest = kparse(args, values={"image": ["--image"], "target": ["--target"], "c": ["-c", "--container"], "profile": ["--profile"],
                                        "copy-to": ["--copy-to"]}, bools={"i": ["-i", "--stdin"], "t": ["-t", "--tty"], "q": ["-q", "--quiet"]})
    cluster, ns = target(sess, o, write=True, verb="create", resource="pods/ephemeralcontainers")
    if not pos:
        raise Fail("error: you must specify a resource to debug, e.g. node/<name> or pod/<name>")
    if not o["image"]:
        raise Fail("error: --image is required for node debugging" if pos[0].startswith("node") else "error: --image is required")
    if not k8s.image_exists(sess.store, o["image"]) and "cbl-mariner" not in o["image"] and "mcr.microsoft.com" not in o["image"]:
        raise Fail(f'error: imagen "{o["image"]}" no encontrada (prueba busybox:1.36, nicolaka/netshoot o alpine:3.20)')
    t, _, name = pos[0].partition("/")
    if t in ("node", "nodes", "no"):
        node = sess.store.get("Node", name, "", cluster)
        if not node:
            raise Fail(f'Error from server (NotFound): nodes "{name}" not found')
        if not k8s.node_ready(node):
            raise Fail(f"error: el nodo {name} no está Ready: el pod de debug no puede arrancar allí (usa ssh al nodo)")
        from .system import enter_node
        enter_node(sess, cluster, node)
        pod = f"node-debugger-{name}-{rand_suffix()}"
        return join([f"Creating debugging pod {pod} with container debugger on node {name}.",
                     "If you don't see a command prompt, try pressing enter.",
                     "(simulador: ya estás en el sistema de ficheros del nodo, equivalente a 'chroot /host'; 'exit' para salir)"])
    p = resolve_pod(sess, cluster, ns, pos[0])
    if not (o["i"] and o["t"]):
        return f"Defaulting debug container name to debugger-{rand_suffix()}."
    enter_pod(sess, cluster, p, f"debugger-{rand_suffix()}", image=o["image"], debug=True)
    return join([f"Defaulting debug container name to debugger-{rand_suffix()}.", "If you don't see a command prompt, try pressing enter.",
                 f"(contenedor efímero con {o['image']} compartiendo red con {p['metadata']['name']}; 'exit' para salir)"])


@sub("run")
def k_run(sess, args, stdin):
    pos, o, rest = kparse(args, values={"image": ["--image"], "restart": ["--restart"], "port": ["--port"], "dry-run": ["--dry-run"],
                                        "labels": ["--labels"], "overrides": ["--overrides"]},
                          bools={"i": ["-i", "--stdin"], "t": ["-t", "--tty"], "rm": ["--rm"], "command": ["--command"], "q": ["-q", "--quiet"]},
                          multi={"env": ["--env"]})
    cluster, ns = target(sess, o, write=not o["dry-run"], verb="create", resource="pods")
    if not pos:
        raise Fail("error: NAME is required for run")
    if not o["image"]:
        raise Fail("error: required flag(s) \"image\" not set")
    name = pos[0]
    ctr = {"name": name, "image": o["image"], "resources": {}}
    if rest:
        ctr["command" if o["command"] else "args"] = rest
    if o["env"]:
        ctr["env"] = [{"name": e.split("=", 1)[0], "value": e.split("=", 1)[1]} for e in o["env"]]
    if o["port"]:
        ctr["ports"] = [{"containerPort": int(o["port"])}]
    labels = dict(kv.split("=", 1) for kv in o["labels"].split(",")) if o["labels"] else {"run": name}
    manifest = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "labels": labels}, "spec": {"containers": [ctr], "restartPolicy": o["restart"] or "Always"}}
    if o["dry-run"]:
        manifest["metadata"]["namespace"] = ns
        return yaml.safe_dump(manifest, sort_keys=False) if o["output"] == "yaml" else (json.dumps(manifest, indent=4) if o["output"] == "json" else f"pod/{name} created (dry run)")
    if sess.store.get("Pod", name, ns, cluster):
        raise Fail(f'Error from server (AlreadyExists): pods "{name}" already exists')
    k8s_apply.apply_object(sess.store, cluster, manifest, ns, mode="create")
    p = sess.store.get("Pod", name, ns, cluster)
    if o["i"] and o["t"]:
        if p["status"].get("phase") != "Running":
            raise Fail(f"error: timed out waiting for the condition (pod {name}: {pod_display_status(p)})")
        enter_pod(sess, cluster, p, image=o["image"], rm=o["rm"], debug=True)
        return f"If you don't see a command prompt, try pressing enter.\n(dentro de {name}; 'exit' para salir{' y se borrará el pod' if o['rm'] else ''})"
    if rest and (o["rm"] or o["i"]):
        from ..shell import Shell
        import shlex
        enter_pod(sess, cluster, p, image=o["image"], debug=True)
        try:
            r = Shell(sess).capture(" ".join(shlex.quote(a) for a in rest))
        finally:
            sess.state["host_stack"].pop()
            sess.save()
        if o["rm"]:
            sess.store.delete("Pod", name, ns, cluster)
            return Result(r.out + f'pod "{name}" deleted\n', r.err, r.rc)
        return Result(r.out, r.err, r.rc)
    return f"pod/{name} created"


# ------------------------------------------------------------------ apply / create / replace / delete / diff
def load_manifests(sess, files, kdir, stdin):
    docs = []
    for f in files:
        if f == "-":
            docs += [(d, "STDIN") for d in kustomize.load_yaml_docs(stdin or "", "STDIN")]
            continue
        if f.startswith("http://") or f.startswith("https://"):
            raise Fail(f"error: unable to read URL \"{f}\" (simulador: sin acceso a Internet; descarga el fichero o usa uno local)")
        p = sess.path(f)
        vfs = sess.wvfs() if sess.host["type"] == "workstation" else sess.vfs
        if not vfs.exists(p):
            raise Fail(f'error: the path "{f}" does not exist')
        if vfs.isdir(p):
            found = False
            for q in vfs.walk(p):
                if vfs.isfile(q) and q.endswith((".yaml", ".yml", ".json")) and posixpath.basename(q) not in kustomize.KFILES and posixpath.dirname(q) == p:
                    docs += [(d, q) for d in kustomize.load_yaml_docs(vfs.read(q), q)]
                    found = True
            if not found:
                raise Fail(f'error: no objects passed to apply (directorio {f} sin YAML)')
        else:
            text = vfs.read(p)
            if p.endswith(".json"):
                try:
                    d = json.loads(text)
                except ValueError as e:
                    raise Fail(f'error: error parsing {f}: {e}')
                docs += [(x, p) for x in (d.get("items", []) if d.get("kind") == "List" else [d])]
            else:
                docs += [(d, p) for d in kustomize.load_yaml_docs(text, p)]
    if kdir:
        p = sess.path(kdir)
        docs += [(d, kdir) for d in kustomize.build(sess.vfs, p)]
    return docs


def _overlay_guard(sess, cluster, kdir, docs):
    warns = []
    if kdir:
        base = posixpath.basename(sess.path(kdir).rstrip("/"))
        if re.fullmatch(r"(aks|gke)-(dev|pre|prod)", base) and base != cluster:
            warns.append(f"\033[33mWarning: estás aplicando el overlay '{base}' sobre el contexto '{cluster}'. "
                         f"Comprueba con 'kubectl config current-context' antes de aplicar.\033[0m")
            if k8s.cluster_env(cluster) == "prod":
                confirm_prod(sess, cluster, f"aplicar overlay {base} (NO coincide con el clúster)")
    for d, _ in docs:
        env_label = (d.get("metadata", {}).get("labels") or {}).get("env")
        if env_label and env_label != k8s.cluster_env(cluster) and not warns:
            warns.append(f"\033[33mWarning: los manifiestos tienen label env={env_label} pero el contexto es {cluster}.\033[0m")
    return warns


@sub("apply")
def k_apply(sess, args, stdin):
    if args and args[0] in ("view-last-applied", "set-last-applied", "edit-last-applied"):
        raise Fail(f"(simulador) 'kubectl apply {args[0]}' no está soportado")
    pos, o, _ = kparse(args, values={"k": ["-k", "--kustomize"], "dry-run": ["--dry-run"], "field-manager": ["--field-manager"]},
                       multi={"f": ["-f", "--filename"]}, bools={"server-side": ["--server-side"], "force-conflicts": ["--force-conflicts"],
                                                                 "R": ["-R", "--recursive"], "record": ["--record"], "prune": ["--prune"],
                                                                 "validate": ["--validate"], "wait": ["--wait"], "force": ["--force"]})
    if not o["f"] and not o["k"]:
        raise Fail("error: must specify one of -f and -k")
    if o["f"] and o["k"]:
        raise Fail("error: only one of -f or -k can be specified")
    cluster, ns = target(sess, o, write=not o["dry-run"], verb="patch", resource="deployments.apps")
    docs = load_manifests(sess, o["f"], o["k"], stdin)
    if not docs:
        raise Fail("error: no objects passed to apply")
    warns = _overlay_guard(sess, cluster, o["k"], docs)
    if o["dry-run"] and o["dry-run"] not in ("client", "server", "none"):
        raise Fail(f'error: Invalid dry-run value ({o["dry-run"]}). Must be "none", "server", or "client".')
    dry = None if o["dry-run"] in (None, "none") else o["dry-run"]
    if dry and o["output"] in ("yaml", "json"):
        objs = [d for d, _ in docs]
        return yaml.safe_dump_all(objs, sort_keys=False) if o["output"] == "yaml" else json.dumps(objs, indent=2)
    out = []
    # namespaces primero
    docs.sort(key=lambda x: 0 if x[0].get("kind") == "Namespace" else 1)
    for d, src in docs:
        out.append(k8s_apply.apply_object(sess.store, cluster, d, ns, src=src, mode="apply", dry_run=dry,
                                          record=f"kubectl apply {'-k ' + o['k'] if o['k'] else '-f ' + ','.join(o['f'])}" if o["record"] or o["k"] else None))
    if not dry:
        sess.touch(cluster)
    return Result(join(out), "\n".join(warns), 0)


@sub("create")
def k_create(sess, args, stdin):
    pos, o, rest = kparse(args, values={"image": ["--image"], "replicas": ["-r", "--replicas"], "port": ["--port"], "dry-run": ["--dry-run"],
                                        "from": ["--from"], "type": ["--type"], "docker-server": ["--docker-server"], "docker-username": ["--docker-username"],
                                        "docker-password": ["--docker-password"], "docker-email": ["--docker-email"], "cert": ["--cert"], "key": ["--key"],
                                        "schedule": ["--schedule"], "clusterrole": ["--clusterrole"], "serviceaccount": ["--serviceaccount"]},
                          multi={"f": ["-f", "--filename"], "from-literal": ["--from-literal"], "from-file": ["--from-file"],
                                 "from-env-file": ["--from-env-file"], "tcp": ["--tcp"]},
                          bools={"save-config": ["--save-config"], "record": ["--record"]})
    if o["f"]:
        cluster, ns = target(sess, o, write=not o["dry-run"], verb="create")
        docs = load_manifests(sess, o["f"], None, stdin)
        out = [k8s_apply.apply_object(sess.store, cluster, d, ns, src=src, mode="create", dry_run=o["dry-run"]) for d, src in docs]
        sess.touch(cluster)
        return join(out)
    if not pos:
        raise Fail("error: must specify one of -f and -k\n\nCreate a resource from a file or from stdin.\n\nAvailable Commands:\n  configmap, cronjob, deployment, ingress, job, namespace, secret, service, ...")
    what = pos[0]
    cluster, ns = target(sess, o, write=not o["dry-run"], verb="create")
    manifest = None
    if what in ("namespace", "ns"):
        if len(pos) < 2:
            raise Fail("error: exactly one NAME is required, got 0")
        manifest = {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": pos[1]}}
    elif what in ("deployment", "deploy"):
        if len(pos) < 2:
            raise Fail("error: exactly one NAME is required, got 0")
        if not o["image"]:
            raise Fail("error: required flag(s) \"image\" not set")
        name = pos[1]
        ctr = {"name": o["image"].split("/")[-1].split(":")[0], "image": o["image"], "resources": {}}
        if o["port"]:
            ctr["ports"] = [{"containerPort": int(o["port"])}]
        manifest = {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": name, "labels": {"app": name}},
                    "spec": {"replicas": int(o["replicas"] or 1), "selector": {"matchLabels": {"app": name}},
                             "template": {"metadata": {"labels": {"app": name}}, "spec": {"containers": [ctr]}}}}
    elif what in ("configmap", "cm", "secret"):
        kind = "ConfigMap" if what != "secret" else "Secret"
        if kind == "Secret":
            if len(pos) < 3 or pos[1] not in ("generic", "docker-registry", "tls"):
                raise Fail("error: Create a secret with specified type.\n\nAvailable Commands:\n  docker-registry   Create a secret for use with a Docker registry\n  generic           Create a secret from a local file, directory, or literal value\n  tls               Create a TLS secret")
            stype, name = pos[1], pos[2]
        else:
            if len(pos) < 2:
                raise Fail("error: exactly one NAME is required, got 0")
            stype, name = None, pos[1]
        data = {}
        for lit in o["from-literal"]:
            if "=" not in lit:
                raise Fail(f'error: invalid literal source {lit}, expected key=value')
            k_, v = lit.split("=", 1)
            data[k_] = v
        for f in o["from-file"]:
            key, _, path = f.partition("=") if "=" in f else (posixpath.basename(f), "", f)
            p = sess.path(path)
            if sess.vfs.isdir(p):
                for q in sess.vfs.listdir(p):
                    if sess.vfs.isfile(p + "/" + q):
                        data[q] = sess.vfs.read(p + "/" + q)
            else:
                if not sess.vfs.exists(p):
                    raise Fail(f"error: error reading {path}: no such file or directory")
                data[key] = sess.vfs.read(p)
        for f in o["from-env-file"]:
            for line in sess.vfs.read(sess.path(f), "kubectl").splitlines():
                if line.strip() and not line.startswith("#"):
                    if "=" not in line:
                        raise Fail(f'error: "{line}" is not a valid key name: env file lines must be KEY=VALUE')
                    k_, v = line.split("=", 1)
                    data[k_] = v
        if kind == "Secret" and stype == "docker-registry":
            if not (o["docker-server"] and o["docker-username"] and o["docker-password"]):
                raise Fail("error: either --from-file or the combination of --docker-username, --docker-password and --docker-server is required")
            data = {".dockerconfigjson": json.dumps({"auths": {o["docker-server"]: {"username": o["docker-username"], "password": o["docker-password"]}}})}
        if kind == "Secret" and stype == "tls":
            if not (o["cert"] and o["key"]):
                raise Fail("error: required flag(s) \"cert\", \"key\" not set")
            data = {"tls.crt": sess.vfs.read(sess.path(o["cert"]), "kubectl"), "tls.key": sess.vfs.read(sess.path(o["key"]), "kubectl")}
        manifest = {"apiVersion": "v1", "kind": kind, "metadata": {"name": name}}
        if kind == "Secret":
            manifest["type"] = {"generic": "Opaque", "docker-registry": "kubernetes.io/dockerconfigjson", "tls": "kubernetes.io/tls"}[stype]
            manifest["data"] = {k_: b64e(v) for k_, v in data.items()}
        else:
            manifest["data"] = data
    elif what == "job":
        if len(pos) < 2:
            raise Fail("error: exactly one NAME is required, got 0")
        if o["from"]:
            t, _, cj_name = o["from"].partition("/")
            if t not in ("cronjob", "cj", "cronjobs"):
                raise Fail(f"error: from must be an existing cronjob: {o['from']}")
            cj = sess.store.get("CronJob", cj_name, ns, cluster)
            if not cj:
                raise Fail(f'Error from server (NotFound): cronjobs.batch "{cj_name}" not found')
            manifest = {"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": pos[1], "labels": {"job-name": pos[1]},
                        "annotations": {"cronjob.kubernetes.io/instantiate": "manual"}}, "spec": cj["spec"]["jobTemplate"]["spec"]}
        elif o["image"]:
            manifest = {"apiVersion": "batch/v1", "kind": "Job", "metadata": {"name": pos[1]},
                        "spec": {"template": {"spec": {"restartPolicy": "Never", "containers": [{"name": pos[1], "image": o["image"], "command": rest or []}]}}}}
        else:
            raise Fail("error: either --image or --from must be specified")
    elif what in ("service", "svc"):
        if len(pos) < 3 or pos[1] not in ("clusterip", "nodeport", "loadbalancer"):
            raise Fail("error: Create a service using a specified subcommand.\n\nAvailable Commands:\n  clusterip, externalname, loadbalancer, nodeport")
        if not o["tcp"]:
            raise Fail("error: at least one tcp port specifier must be provided (--tcp=80:8080)")
        ports = []
        for t in o["tcp"]:
            a, _, b = t.partition(":")
            ports.append({"name": f"{a}-{b or a}", "port": int(a), "targetPort": int(b or a), "protocol": "TCP"})
        manifest = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": pos[2], "labels": {"app": pos[2]}},
                    "spec": {"type": {"clusterip": "ClusterIP", "nodeport": "NodePort", "loadbalancer": "LoadBalancer"}[pos[1]],
                             "selector": {"app": pos[2]}, "ports": ports}}
    elif what == "cronjob":
        if len(pos) < 2 or not o["image"] or not o["schedule"]:
            raise Fail("error: required flag(s) \"image\", \"schedule\" not set")
        manifest = {"apiVersion": "batch/v1", "kind": "CronJob", "metadata": {"name": pos[1]},
                    "spec": {"schedule": o["schedule"], "jobTemplate": {"spec": {"template": {"spec": {"restartPolicy": "OnFailure",
                                                                                                         "containers": [{"name": pos[1], "image": o["image"], "command": rest or []}]}}}}}}
    else:
        raise Fail(f'error: unknown command "{what}" for "kubectl create"')
    if o["dry-run"]:
        if what not in ("namespace", "ns"):
            manifest["metadata"]["namespace"] = ns
        if o["output"] == "yaml":
            return yaml.safe_dump(manifest, sort_keys=False)
        if o["output"] == "json":
            return json.dumps(manifest, indent=4)
    line = k8s_apply.apply_object(sess.store, cluster, manifest, ns, mode="create", dry_run=o["dry-run"])
    if manifest["kind"] == "Job" and not o["dry-run"]:
        k8s.emit_event(sess.store, cluster, ns, "Job", pos[1], "Normal", "SuccessfulCreate", f"Created pod: {pos[1]}-{rand_suffix()}")
        k8s.emit_event(sess.store, cluster, ns, "Job", pos[1], "Normal", "Completed", "Job completed")
        if "mysql-backup" in (o["from"] or ""):
            from ..vfs import VFS
            line += "\n(simulador: backup generado en el PVC de backups: /backup/tienda-" + now_iso()[:10] + ".sql.gz)"
    sess.touch(cluster)
    return line


@sub("replace")
def k_replace(sess, args, stdin):
    pos, o, _ = kparse(args, multi={"f": ["-f", "--filename"]}, bools={"force": ["--force"]})
    if not o["f"]:
        raise Fail("error: must specify --filename to replace")
    cluster, ns = target(sess, o, write=True, verb="update")
    docs = load_manifests(sess, o["f"], None, stdin)
    out = [k8s_apply.apply_object(sess.store, cluster, d, ns, src=src, mode="replace").replace(" configured", " replaced") for d, src in docs]
    sess.touch(cluster)
    return join(out)


def delete_obj(sess, cluster, kind, name, ns, o):
    namespaced = resolve_kind(kind)[1]
    ob = sess.store.get(kind, name, ns if namespaced else "", cluster)
    if not ob:
        raise not_found(kind, name)
    ref = f'{short(kind)} "{name}" deleted'
    if kind == "Namespace":
        if name in ("kube-system", "default", "kube-public"):
            raise Fail(f'Error from server (Forbidden): namespaces "{name}" is forbidden: this namespace may not be deleted')
        confirm_prod(sess, cluster, f"borrar el namespace {name} y TODO su contenido")
        sess.store.delete_ns(cluster, name)
        sess.store.delete("Namespace", name, "", cluster)
    elif kind in k8s.WORKLOADS:
        confirm_prod(sess, cluster, f"borrar {kind}/{name}")
        for p in k8s.owned_pods(sess.store, cluster, ns, kind, name):
            sess.store.delete("Pod", p["_name"], ns, cluster)
        sess.store.delete(kind, name, ns, cluster)
    elif kind == "Pod":
        if o.get("grace-period") == "0" and not o.get("force"):
            raise Fail("warning: --grace-period=0 sin --force no fuerza el borrado; usa --force --grace-period=0")
        sess.store.delete("Pod", name, ns, cluster)
        k8s.emit_event(sess.store, cluster, ns, "Pod", name, "Normal", "Killing", f"Stopping container {ob['spec']['containers'][0]['name']}")
        if o.get("force"):
            ref = "Warning: Immediate deletion does not wait for confirmation that the running resource has been terminated. " \
                  "The resource may continue to run on the cluster indefinitely.\n" + ref
    elif kind in ("PersistentVolumeClaim",):
        confirm_prod(sess, cluster, f"borrar el PVC {name} (¡pérdida de datos!)")
        sess.store.delete(kind, name, ns, cluster)
    else:
        sess.store.delete(kind, name, ns if namespaced else "", cluster)
    sess.store.audit(cluster, "delete", f"{kind}/{ns}/{name}")
    sess.touch(cluster)
    return ref


@sub("delete")
def k_delete(sess, args, stdin):
    pos, o, _ = kparse(args, values={"k": ["-k", "--kustomize"], "grace-period": ["--grace-period"], "cascade": ["--cascade"], "timeout": ["--timeout"],
                                     "dry-run": ["--dry-run"]},
                       multi={"f": ["-f", "--filename"]}, bools={"force": ["--force"], "all": ["--all"], "ignore-not-found": ["--ignore-not-found"],
                                                                 "now": ["--now"], "wait": ["--wait"]})
    cluster, ns = target(sess, o, write=True, verb="delete")
    out = []
    if o["f"] or o["k"]:
        docs = load_manifests(sess, o["f"], o["k"], stdin)
        for d, _ in docs:
            kind = d["kind"]
            dns = d.get("metadata", {}).get("namespace") or ns
            try:
                out.append(delete_obj(sess, cluster, kind, d["metadata"]["name"], dns, o))
            except Fail as e:
                if not o["ignore-not-found"]:
                    out.append(e.msg)
        return join(out)
    pairs = parse_type_names(pos)
    sel = k8s.parse_selector(o["selector"])
    for kind, name in pairs:
        if name:
            try:
                out.append(delete_obj(sess, cluster, kind, name, ns, o))
            except Fail as e:
                if o["ignore-not-found"]:
                    continue
                raise
        else:
            if not (o["all"] or o["selector"] or o["field"]):
                raise Fail("error: resource(s) were provided, but no name was specified")
            obs = [x for x in list_objs(sess, cluster, kind, ns, o["all_ns"]) if k8s.selector_match(x["metadata"].get("labels") or {}, sel)
                   and field_match(x, o["field"])]
            if kind in ("Namespace",) and o["all"]:
                raise Fail("(simulador) borrar TODOS los namespaces está bloqueado")
            if len(obs) > 3:
                confirm_prod(sess, cluster, f"borrar {len(obs)} objetos {kind}")
            for x in obs:
                out.append(delete_obj(sess, cluster, kind, x["_name"], x["_ns"], o))
            if not obs:
                return Result("", "No resources found", 0)
    return join(out)


@sub("diff")
def k_diff(sess, args, stdin):
    import difflib
    pos, o, _ = kparse(args, values={"k": ["-k", "--kustomize"]}, multi={"f": ["-f", "--filename"]}, bools={"server-side": ["--server-side"]})
    if not o["f"] and not o["k"]:
        raise Fail("error: must specify one of -f and -k")
    cluster, ns = target(sess, o)
    docs = load_manifests(sess, o["f"], o["k"], stdin)
    chunks = []
    for d, src in docs:
        k8s_apply.validate(d, src)
        d = k8s_apply.normalize(d)
        kind = d["kind"]
        namespaced = resolve_kind(kind)[1]
        dns = (d["metadata"].get("namespace") or ns) if namespaced else ""
        live = sess.store.get(kind, d["metadata"]["name"], dns, cluster)
        def strip(x):
            x = {k: v for k, v in (x or {}).items() if k in ("apiVersion", "kind", "spec", "data", "type")}
            x["metadata"] = {"name": d["metadata"]["name"], "labels": (d if live is None else live)["metadata"].get("labels", {})}
            return x
        lv = strip(k8s_apply.normalize({k: v for k, v in live.items() if k not in ("x-sim", "status")})) if live else {}
        if live:
            lv["metadata"]["labels"] = live["metadata"].get("labels", {})
        rv = strip(d)
        rv["metadata"]["labels"] = d["metadata"].get("labels", {})
        a = yaml.safe_dump(lv, sort_keys=True).splitlines() if live else []
        b = yaml.safe_dump(rv, sort_keys=True).splitlines()
        if a != b:
            name = f"{resolve_kind(kind)[2].replace('/', '.')}.{kind}.{dns}.{d['metadata']['name']}"
            chunks += [f"diff -u -N /tmp/LIVE-{name} /tmp/MERGED-{name}"] + list(difflib.unified_diff(a, b, f"/tmp/LIVE-{name}", f"/tmp/MERGED-{name}", lineterm=""))[2:]
    return Result(join(chunks), "", 1 if chunks else 0)


@sub("kustomize")
def k_kustomize(sess, args, stdin):
    pos = [a for a in args if not a.startswith("-")]
    d = sess.path(pos[0] if pos else ".")
    return kustomize.dump(kustomize.build(sess.vfs, d))


# ------------------------------------------------------------------ mutaciones de workloads
def get_workload(sess, cluster, ns, ref, allowed=k8s.WORKLOADS):
    if "/" in ref:
        t, name = ref.split("/", 1)
    else:
        raise Fail(f"error: arguments in resource/name form must have a single resource and name (usa p.ej. deployment/{ref})")
    kind = resolve_kind(t)[0]
    if kind not in allowed:
        raise Fail(f"error: {t} no soporta esta operación")
    wl = sess.store.get(kind, name, ns, cluster)
    if not wl:
        raise not_found(kind, name)
    return kind, name, wl


def _type_name_args(pos):
    if len(pos) >= 2 and "/" not in pos[0]:
        return [f"{pos[0]}/{n}" for n in pos[1:]]
    return pos


@sub("scale")
def k_scale(sess, args, stdin):
    pos, o, _ = kparse(args, values={"replicas": ["--replicas"], "current-replicas": ["--current-replicas"], "timeout": ["--timeout"]}, bools={"all": ["--all"]})
    cluster, ns = target(sess, o, write=True, verb="patch", resource="deployments.apps/scale")
    if o["replicas"] is None:
        raise Fail("error: required flag(s) \"replicas\" not set")
    if not re.fullmatch(r"\d+", o["replicas"]):
        raise Fail(f"error: invalid argument \"{o['replicas']}\" for \"--replicas\" flag: strconv.ParseInt: parsing \"{o['replicas']}\": invalid syntax")
    refs = _type_name_args(pos)
    if not refs:
        raise Fail("error: resource(s) were provided, but no name was specified")
    out = []
    for ref in refs:
        kind, name, wl = get_workload(sess, cluster, ns, ref)
        if o["current-replicas"] is not None and int(o["current-replicas"]) != wl["spec"]["replicas"]:
            raise Fail(f"error: Expected replicas to be {o['current-replicas']}, was {wl['spec']['replicas']}")
        n = int(o["replicas"])
        if n == 0 and k8s.cluster_env(cluster) == "prod":
            confirm_prod(sess, cluster, f"escalar {kind}/{name} a 0 réplicas (caída del servicio)")
        wl["spec"]["replicas"] = n
        sess.store.put(kind, name, wl, ns, cluster)
        sess.store.audit(cluster, "scale", f"{kind}/{ns}/{name}", str(n))
        out.append(f"{short(kind)}/{name} scaled")
        hpa = [h for h in sess.store.list("HorizontalPodAutoscaler", ns, cluster) if h["spec"]["scaleTargetRef"]["name"] == name]
        if hpa:
            out.append(f"Warning: {kind}/{name} está gestionado por el HPA {hpa[0]['_name']}; el HPA volverá a ajustar las réplicas")
    sess.touch(cluster)
    return join(out)


def _update_template(sess, cluster, kind, name, ns, wl, cause, o):
    if kind == "Deployment":
        k8s_apply.bump_revision(wl, cause)
    sess.store.put(kind, name, wl, ns, cluster)
    sess.store.audit(cluster, "update", f"{kind}/{ns}/{name}", cause)
    sess.touch(cluster)


@sub("set")
def k_set(sess, args, stdin):
    if not args:
        raise Fail("error: Configure application resources.\n\nAvailable Commands:\n  env, image, resources, selector, serviceaccount, subject")
    what, args = args[0], args[1:]
    pos, o, _ = kparse(args, values={"c": ["-c", "--containers"], "limits": ["--limits"], "requests": ["--requests"], "from": ["--from"],
                                     "dry-run": ["--dry-run"], "prefix": ["--prefix"]},
                       multi={"env": ["-e", "--env"]}, bools={"record": ["--record"], "list": ["--list"], "overwrite": ["--overwrite"], "all": ["--all"]})
    cluster, ns = target(sess, o, write=not (o["list"] or o["dry-run"]), verb="patch", resource="deployments.apps")
    if what == "image":
        refs, assigns = [], []
        for p in pos:
            (assigns if "=" in p else refs).append(p)
        refs = _type_name_args(refs)
        if not refs or not assigns:
            raise Fail("error: at least one image update is required (uso: kubectl set image deployment/NOMBRE CONTENEDOR=IMAGEN:TAG)")
        out = []
        for ref in refs:
            kind, name, wl = get_workload(sess, cluster, ns, ref)
            for a in assigns:
                cname, img = a.split("=", 1)
                if not img:
                    raise Fail("error: image name is required")
                ctrs = k8s.find_container(wl, cname)
                for c_ in ctrs:
                    c_["image"] = img
            if o["dry-run"]:
                out.append(f"{short(kind)}/{name} image updated (dry run)")
                continue
            _update_template(sess, cluster, kind, name, ns, wl, f"kubectl set image {ref} {' '.join(assigns)}", o)
            out.append(f"{short(kind)}/{name} image updated")
        return join(out)
    if what == "env":
        refs = _type_name_args([p for p in pos if "=" not in p and not p.endswith("-")])
        changes = [p for p in pos if "=" in p or (p.endswith("-") and "/" not in p)] + o["env"]
        if not refs:
            raise Fail("error: one or more resources must be specified as <resource> <name> or <resource>/<name>")
        out = []
        for ref in refs:
            kind, name, wl = get_workload(sess, cluster, ns, ref)
            ctrs = k8s.find_container(wl, o["c"])
            if o["list"]:
                for c_ in ctrs:
                    out.append(f"# {kind.lower()}s/{name}, container {c_['name']}")
                    for e in c_.get("env", []):
                        out.append(f"{e['name']}={e.get('value', '')}" if "value" in e else f"# {e['name']} from {list(e.get('valueFrom', {}).keys())[0]}")
                    for ref_ in c_.get("envFrom", []) or []:
                        out.append(f"# envFrom: {json.dumps(ref_)}")
                continue
            if o["from"]:
                t, _, src = o["from"].partition("/")
                kind_src = resolve_kind(t)[0]
                if not sess.store.get(kind_src, src, ns, cluster):
                    raise not_found(kind_src, src)
                for c_ in ctrs:
                    key = "configMapRef" if kind_src == "ConfigMap" else "secretRef"
                    c_.setdefault("envFrom", []).append({key: {"name": src}})
            for ch in changes:
                for c_ in ctrs:
                    env = c_.setdefault("env", [])
                    if ch.endswith("-") and "=" not in ch:
                        c_["env"] = [e for e in env if e["name"] != ch[:-1]]
                    else:
                        k_, v = ch.split("=", 1)
                        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", k_):
                            raise Fail(f'error: invalid key name "{k_}"')
                        for e in env:
                            if e["name"] == k_:
                                e.clear()
                                e.update({"name": k_, "value": v})
                                break
                        else:
                            env.append({"name": k_, "value": v})
            if not changes and not o["from"]:
                raise Fail("error: at least one environment variable must be provided")
            _update_template(sess, cluster, kind, name, ns, wl, f"kubectl set env {ref} {' '.join(changes)}", o)
            out.append(f"{short(kind)}/{name} env updated")
        return join(out)
    if what == "resources":
        refs = _type_name_args(pos)
        if not refs:
            raise Fail("error: one or more resources must be specified as <resource> <name> or <resource>/<name>")
        if not o["limits"] and not o["requests"]:
            raise Fail("error: you must specify an update to requests or limits or  (in the form of --requests/--limits)")
        out = []
        for ref in refs:
            kind, name, wl = get_workload(sess, cluster, ns, ref)
            for c_ in k8s.find_container(wl, o["c"]):
                res = c_.setdefault("resources", {})
                for flag, sect in (("limits", "limits"), ("requests", "requests")):
                    if o[flag]:
                        for kv in o[flag].split(","):
                            if "=" not in kv:
                                raise Fail(f"error: invalid {flag} format: {kv} (usa cpu=500m,memory=512Mi)")
                            k_, v = kv.split("=", 1)
                            if k_ not in ("cpu", "memory", "ephemeral-storage"):
                                raise Fail(f"error: recurso desconocido '{k_}' (cpu|memory|ephemeral-storage)")
                            (mem_to_mi if k_ == "memory" else cpu_to_m)(v) if k_ != "ephemeral-storage" else None
                            res.setdefault(sect, {})[k_] = v
                k8s_apply._validate_container(kind, name, 0, c_, "spec.template.spec")
            _update_template(sess, cluster, kind, name, ns, wl, f"kubectl set resources {ref} --limits={o['limits'] or ''} --requests={o['requests'] or ''}", o)
            out.append(f"{short(kind)}/{name} resource requirements updated")
        return join(out)
    raise Fail(f'error: unknown command "{what}" for "kubectl set"')


@sub("rollout")
def k_rollout(sess, args, stdin):
    if not args:
        raise Fail("error: Manage the rollout of one or many resources.\n\nAvailable Commands:\n  history, pause, restart, resume, status, undo")
    what, args = args[0], args[1:]
    pos, o, _ = kparse(args, values={"to-revision": ["--to-revision"], "revision": ["--revision"], "timeout": ["--timeout"], "dry-run": ["--dry-run"]},
                       bools={"watch": ["-w", "--watch"]})
    write = what in ("undo", "restart", "pause", "resume")
    cluster, ns = target(sess, o, write=write, verb="patch", resource="deployments.apps")
    refs = _type_name_args(pos)
    if not refs:
        raise Fail("error: required resource not specified")
    out = []
    for ref in refs:
        kind, name, wl = get_workload(sess, cluster, ns, ref)
        if what == "status":
            st, sp = wl["status"], wl["spec"]
            if wl["x-sim"].get("rollout_stuck"):
                d = (k8s.diagnose(sess.store, cluster, wl))
                msg = [f'Waiting for deployment "{name}" rollout to finish: {st.get("updatedReplicas", 0)} out of {sp["replicas"]} new replicas have been updated...']
                raise Fail(f'error: deployment "{name}" exceeded its progress deadline', 1, out=join(msg))
            if st.get("readyReplicas", 0) < sp["replicas"]:
                msg = f'Waiting for {kind.lower()} "{name}" rollout to finish: {st.get("readyReplicas", 0)} of {sp["replicas"]} updated replicas are available...'
                raise Fail(f"error: timed out waiting for the condition", 1, out=msg + "\n")
            out.append(f'{kind.lower()} "{name}" successfully rolled out' if kind == "Deployment" else
                       f"partitioned roll out complete: {sp['replicas']} new pods have been updated...")
        elif what == "history":
            if kind != "Deployment":
                out.append(f"{short(kind)}/{name}\nREVISION  CHANGE-CAUSE\n1         <none>")
                continue
            revs = wl["x-sim"].get("revisions", [])
            if o["revision"]:
                r = next((r for r in revs if str(r["revision"]) == o["revision"]), None)
                if not r:
                    raise Fail(f"error: unable to find the specified revision")
                c0 = r["template"]["spec"]["containers"][0]
                out.append(f"{short(kind)}/{name} with revision #{r['revision']}\nPod Template:\n  Labels:\tapp={name}\n  Containers:\n   {c0['name']}:\n    Image:\t{c0['image']}\n"
                           f"    Limits:\t{c0.get('resources', {}).get('limits', {})}\n    Environment:\t{[e['name'] for e in c0.get('env', [])]}")
                continue
            out.append(f"{short(kind)}/{name} \nREVISION  CHANGE-CAUSE")
            for r in revs:
                out.append(f"{r['revision']:<9} {r['change_cause']}")
        elif what == "undo":
            if kind != "Deployment":
                raise Fail(f"error: no rollbacks found for {kind}")
            revs = wl["x-sim"].get("revisions", [])
            if len(revs) < 2 and not o["to-revision"]:
                raise Fail(f"error: no rollout history found for deployment \"{name}\"")
            if o["to-revision"]:
                r = next((r for r in revs if str(r["revision"]) == o["to-revision"]), None)
                if not r:
                    raise Fail(f"error: unable to find specified revision {o['to-revision']} in history")
            else:
                r = revs[-2]
            if r["template"] == wl["spec"]["template"]:
                out.append(f"{short(kind)}/{name} skipped rollback (current template already matches revision {r['revision']})")
                continue
            wl["spec"]["template"] = copy.deepcopy(r["template"])
            _update_template(sess, cluster, kind, name, ns, wl, r["change_cause"], o)
            out.append(f"{short(kind)}/{name} rolled back")
        elif what == "restart":
            wl["spec"]["template"]["metadata"].setdefault("annotations", {})["kubectl.kubernetes.io/restartedAt"] = now_iso()
            _update_template(sess, cluster, kind, name, ns, wl, "kubectl rollout restart", o)
            out.append(f"{short(kind)}/{name} restarted")
        elif what in ("pause", "resume"):
            wl["spec"]["paused"] = what == "pause"
            sess.store.put(kind, name, wl, ns, cluster)
            out.append(f"{short(kind)}/{name} {what}d")
        else:
            raise Fail(f'error: unknown command "{what}" for "kubectl rollout"')
    return join(out)


@sub("edit")
def k_edit(sess, args, stdin):
    pos, o, _ = kparse(args)
    cluster, ns = target(sess, o, write=True, verb="update")
    pairs = parse_type_names(pos)
    kind, name = pairs[0]
    if not name:
        raise Fail("error: (simulador) indica un único recurso: kubectl edit deployment/php-api")
    ob = get_obj(sess, cluster, kind, name, ns)
    if not ob:
        raise not_found(kind, name)
    r = render(ob, kind)
    r.pop("status", None)
    text = "# Edita el objeto. Las líneas que empiezan por '#' se ignoran.\n" + yaml.safe_dump(r, sort_keys=False, allow_unicode=True)
    from .linux import line_editor
    new = line_editor(sess, f"/tmp/kubectl-edit-{k8s.short_hash(name, 6)}.yaml", text)
    if new is None or new == text:
        return "Edit cancelled, no changes made."
    try:
        doc = yaml.safe_load(new)
    except yaml.YAMLError as e:
        raise Fail(f"error: error parsing edited object: {e}\nA copy of your changes has been stored to \"/tmp/kubectl-edit.yaml\"")
    if doc.get("metadata", {}).get("name") != name or doc.get("kind") != kind:
        raise Fail("error: At least one of apiVersion, kind and name was changed")
    line = k8s_apply.apply_object(sess.store, cluster, doc, ns, mode="replace", record="kubectl edit")
    sess.touch(cluster)
    return line.replace("configured", "edited")


@sub("patch")
def k_patch(sess, args, stdin):
    pos, o, _ = kparse(args, values={"p": ["-p", "--patch"], "type": ["--type"], "patch-file": ["--patch-file"], "dry-run": ["--dry-run"],
                                     "subresource": ["--subresource"]}, multi={"f": ["-f", "--filename"]})
    cluster, ns = target(sess, o, write=not o["dry-run"], verb="patch")
    if not o["p"] and not o["patch-file"]:
        raise Fail("error: must specify -p to patch")
    raw = o["p"] if o["p"] else sess.vfs.read(sess.path(o["patch-file"]))
    pairs = parse_type_names(pos)
    kind, name = pairs[0]
    if not name:
        raise Fail("error: resource(s) were provided, but no name was specified")
    ob = sess.store.get(kind, name, ns if resolve_kind(kind)[1] else "", cluster)
    if not ob:
        raise not_found(kind, name)
    try:
        patch = json.loads(raw)
    except ValueError:
        try:
            patch = yaml.safe_load(raw)
        except yaml.YAMLError:
            raise Fail(f"error: unable to parse \"{raw}\": yaml: did not find expected node content")
    ptype = o["type"] or "strategic"
    if ptype not in ("strategic", "merge", "json"):
        raise Fail(f'error: --type must be one of [json merge strategic], not "{ptype}"')
    before = json.dumps(ob, sort_keys=True)
    old_tpl = copy.deepcopy(ob.get("spec", {}).get("template"))
    if ptype == "json":
        if not isinstance(patch, list):
            raise Fail("error: unable to parse json patch: debe ser una lista de operaciones [{\"op\":...}]")
        ob = kustomize._apply_json6902([ob], patch, {})[0]
    else:
        if not isinstance(patch, dict):
            raise Fail("error: el patch debe ser un objeto JSON/YAML")
        ob = deep_merge(ob, patch) if ptype == "strategic" else _merge_patch(ob, patch)
    test = {k: v for k, v in ob.items() if k not in ("x-sim", "status")}
    k8s_apply.validate(test, "patch")
    if json.dumps(ob, sort_keys=True) == before:
        return f"{short(kind)}/{name} patched (no change)"
    if o["dry-run"]:
        return f"{short(kind)}/{name} patched (dry run)"
    if kind == "Deployment" and ob["spec"]["template"] != old_tpl:
        k8s_apply.bump_revision(ob, f"kubectl patch {kind.lower()}/{name}")
    sess.store.put(kind, name, ob, ns if resolve_kind(kind)[1] else "", cluster)
    sess.store.audit(cluster, "patch", f"{kind}/{ns}/{name}", raw)
    sess.touch(cluster)
    return f"{short(kind)}/{name} patched"


def _merge_patch(base, patch):
    out = dict(base)
    for k, v in patch.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge_patch(out[k], v)
        else:
            out[k] = v
    return out


@sub("label", "annotate")
def k_label(sess, args, stdin):
    is_label = True
    pos, o, _ = kparse(args, bools={"overwrite": ["--overwrite"], "all": ["--all"], "list": ["--list"]}, values={"dry-run": ["--dry-run"]})
    cluster, ns = target(sess, o, write=True, verb="patch")
    changes = [p for p in pos if "=" in p or (p.endswith("-") and "/" not in p and len(pos) > 1)]
    refs = [p for p in pos if p not in changes]
    pairs = parse_type_names(refs)
    out = []
    field = sess.__dict__.pop("_kfield", "labels")
    for kind, name in pairs:
        obs = [get_obj(sess, cluster, kind, name, ns)] if name else [x for x in list_objs(sess, cluster, kind, ns, False)
                                                                     if k8s.selector_match(x["metadata"].get("labels") or {}, k8s.parse_selector(o["selector"]))]
        if name and obs[0] is None:
            raise not_found(kind, name)
        for ob in obs:
            md = ob["metadata"].setdefault(field, {})
            if o["list"]:
                out += [f"{k}={v}" for k, v in md.items()]
                continue
            for ch in changes:
                if ch.endswith("-") and "=" not in ch:
                    md.pop(ch[:-1], None)
                else:
                    k_, v = ch.split("=", 1)
                    if field == "labels" and not re.fullmatch(r"([a-z0-9.-]+/)?[A-Za-z0-9]([-A-Za-z0-9_.]*[A-Za-z0-9])?", k_):
                        raise Fail(f'error: invalid label spec: {ch}')
                    if k_ in md and md[k_] != v and not o["overwrite"]:
                        raise Fail(f"error: '{k_}' already has a value ({md[k_]}), and --overwrite is false")
                    md[k_] = v
            nsx = ob["metadata"].get("namespace", "")
            sess.store.put(kind, ob["metadata"]["name"], {k: v for k, v in ob.items()}, nsx if resolve_kind(kind)[1] else "", cluster)
            out.append(f"{short(kind)}/{ob['metadata']['name']} {'labeled' if field == 'labels' else 'annotated'}")
    sess.touch(cluster)
    return join(out)


def _annotate(sess, args, stdin):
    sess.__dict__["_kfield"] = "annotations"
    return k_label(sess, args, stdin)


SUBS["annotate"] = _annotate


# ------------------------------------------------------------------ nodos
def _cordon(verb):
    def fn(sess, args, stdin):
        pos, o, _ = kparse(args, values={"dry-run": ["--dry-run"]})
        cluster, ns = target(sess, o, write=True, verb="patch", resource="nodes")
        if not pos:
            raise Fail(f"error: USAGE: {verb} NODE [flags]")
        out = []
        for n in pos:
            node = sess.store.get("Node", n, "", cluster)
            if not node:
                raise Fail(f'Error from server (NotFound): nodes "{n}" not found')
            want = verb == "cordon"
            if bool(node["spec"].get("unschedulable")) == want:
                out.append(f"node/{n} already {verb}ed")
                continue
            node["spec"]["unschedulable"] = want
            if not want:
                node["spec"].pop("unschedulable", None)
            sess.store.put("Node", n, node, "", cluster)
            k8s.emit_event(sess.store, cluster, "default", "Node", n, "Normal", "NodeNotSchedulable" if want else "NodeSchedulable",
                           f"Node {n} status is now: {'NodeNotSchedulable' if want else 'NodeSchedulable'}")
            out.append(f"node/{n} {verb}ed")
        sess.touch(cluster)
        return join(out)
    return fn


SUBS["cordon"] = _cordon("cordon")
SUBS["uncordon"] = _cordon("uncordon")


@sub("drain")
def k_drain(sess, args, stdin):
    pos, o, _ = kparse(args, values={"grace-period": ["--grace-period"], "timeout": ["--timeout"], "pod-selector": ["--pod-selector"]},
                       bools={"ignore-daemonsets": ["--ignore-daemonsets"], "delete-emptydir-data": ["--delete-emptydir-data", "--delete-local-data"],
                              "force": ["--force"], "disable-eviction": ["--disable-eviction"]})
    cluster, ns = target(sess, o, write=True, verb="patch", resource="nodes")
    if not pos:
        raise Fail("error: USAGE: drain NODE [flags]")
    n = pos[0]
    node = sess.store.get("Node", n, "", cluster)
    if not node:
        raise Fail(f'Error from server (NotFound): nodes "{n}" not found')
    pods = [p for p in sess.store.list("Pod", None, cluster) if p["spec"].get("nodeName") == n]
    if not o["ignore-daemonsets"]:
        prov = k8s.cluster_provider(cluster)
        ds = [f"kube-system/{x}-{k8s.short_hash(n + x, 5)}" for x in (("kube-proxy", "azure-ip-masq-agent", "csi-azuredisk-node") if prov == "aks" else ("aws-node", "kube-proxy", "ebs-csi-node") if prov == "eks" else ("kube-proxy", "fluentbit-gke", "pdcsi-node"))]
        raise Fail(f"node/{n} cordoned\nerror: unable to drain node \"{n}\" due to error: cannot delete DaemonSet-managed Pods (use --ignore-daemonsets to ignore): "
                   f"{', '.join(ds)}, continuing command...\nThere are pending nodes to be drained:\n {n}")
    standalone = [p for p in pods if p["x-sim"].get("workload_kind") == "Pod"]
    if standalone and not o["force"]:
        raise Fail(f"error: unable to drain node \"{n}\" due to error: cannot delete Pods declare no controller (use --force to override): "
                   + ", ".join(f"{p['_ns']}/{p['_name']}" for p in standalone))
    with_data = [p for p in pods if p["x-sim"].get("workload_kind") == "StatefulSet"]
    if k8s.cluster_env(cluster) == "prod" and with_data:
        confirm_prod(sess, cluster, f"drenar {n}: incluye {', '.join(p['_name'] for p in with_data)} (StatefulSets con datos)")
    node["spec"]["unschedulable"] = True
    sess.store.put("Node", n, node, "", cluster)
    out = [f"node/{n} cordoned", f"Warning: ignoring DaemonSet-managed Pods: kube-system/kube-proxy-{k8s.short_hash(n, 5)}"]
    for p in pods:
        out.append(f"evicting pod {p['_ns']}/{p['_name']}")
        sess.store.delete("Pod", p["_name"], p["_ns"], cluster)
    for p in pods:
        out.append(f"pod/{p['_name']} evicted")
    out.append(f"node/{n} drained")
    sess.store.audit(cluster, "drain", f"Node/{n}")
    sess.touch(cluster)
    return join(out)


@sub("taint")
def k_taint(sess, args, stdin):
    pos, o, _ = kparse(args, bools={"overwrite": ["--overwrite"], "all": ["--all"]})
    cluster, ns = target(sess, o, write=True, verb="patch", resource="nodes")
    if len(pos) < 3 or pos[0] not in ("nodes", "node", "no"):
        raise Fail("error: at least one taint update is required (uso: kubectl taint nodes NODO clave=valor:NoSchedule)")
    node = sess.store.get("Node", pos[1], "", cluster)
    if not node:
        raise Fail(f'Error from server (NotFound): nodes "{pos[1]}" not found')
    taints = node["spec"].setdefault("taints", [])
    for spec in pos[2:]:
        if spec.endswith("-"):
            key = spec[:-1].split(":")[0].split("=")[0]
            before = len(taints)
            node["spec"]["taints"] = taints = [t for t in taints if t["key"] != key]
            if len(taints) == before:
                raise Fail(f"error: taint \"{spec[:-1]}\" not found")
            continue
        m = re.fullmatch(r"([\w./-]+)(?:=([\w.-]*))?:(NoSchedule|PreferNoSchedule|NoExecute)", spec)
        if not m:
            raise Fail(f"error: invalid taint spec: {spec}, unknown taint effect (debe ser clave[=valor]:NoSchedule|PreferNoSchedule|NoExecute)")
        if any(t["key"] == m.group(1) and t["effect"] == m.group(3) for t in taints) and not o["overwrite"]:
            raise Fail(f"error: node {pos[1]} already has {m.group(1)} taint(s) with same effect(s) and --overwrite is false")
        taints.append({"key": m.group(1), "value": m.group(2) or "", "effect": m.group(3)})
    sess.store.put("Node", pos[1], node, "", cluster)
    sess.touch(cluster)
    return f"node/{pos[1]} {'untainted' if pos[-1].endswith('-') else 'tainted'}"


@sub("top")
def k_top(sess, args, stdin):
    if not args:
        raise Fail("error: Display resource (CPU/memory) usage.\n\nAvailable Commands:\n  node, pod")
    what, args = args[0], args[1:]
    pos, o, _ = kparse(args, values={"sort-by": ["--sort-by"], "c": ["--containers"]}, bools={"containers": ["--containers"], "no-headers": ["--no-headers"]})
    cluster, ns = target(sess, o)
    ms = sess.store.get("Deployment", "metrics-server", "kube-system", cluster)
    if not ms or ms["status"].get("readyReplicas", 0) == 0:
        raise Fail("error: Metrics API not available")
    if what in ("node", "nodes", "no"):
        rows = []
        for n in sess.store.list("Node", "", cluster):
            if pos and n["_name"] not in pos:
                continue
            pods = [p for p in sess.store.list("Pod", None, cluster) if p["spec"].get("nodeName") == n["_name"]]
            cpu = sum(k8s.pod_usage(sess.store, cluster, p)[0] for p in pods) + 180
            mem = sum(k8s.pod_usage(sess.store, cluster, p)[1] for p in pods) + 1400
            if not k8s.node_ready(n):
                rows.append([n["_name"], "<unknown>", "<unknown>", "<unknown>", "<unknown>"])
                continue
            ac, am = cpu_to_m(n["status"]["allocatable"]["cpu"]), mem_to_mi(n["status"]["allocatable"]["memory"])
            rows.append([n["_name"], f"{cpu}m", f"{int(cpu / ac * 100)}%", f"{mem}Mi", f"{int(mem / am * 100)}%"])
        return table(["NAME", "CPU(cores)", "CPU(%)", "MEMORY(bytes)", "MEMORY(%)"], rows)
    if what in ("pod", "pods", "po"):
        sel = k8s.parse_selector(o["selector"])
        pods = [p for p in sess.store.list("Pod", None if o["all_ns"] else ns, cluster)
                if k8s.selector_match(p["metadata"].get("labels", {}), sel) and (not pos or p["_name"] in pos) and p["status"].get("phase") == "Running"]
        if not pods:
            return Result("", f"No resources found in {ns} namespace.", 0)
        rows = []
        for p in pods:
            cpu, mem = k8s.pod_usage(sess.store, cluster, p)
            rows.append(([p["_ns"]] if o["all_ns"] else []) + [p["_name"]] + ([p["spec"]["containers"][0]["name"]] if o["containers"] else []) + [f"{cpu}m", f"{mem}Mi"])
        if o["sort-by"] == "memory":
            rows.sort(key=lambda r: -int(r[-1][:-2]))
        elif o["sort-by"] == "cpu":
            rows.sort(key=lambda r: -int(r[-2][:-1]))
        return table((["NAMESPACE"] if o["all_ns"] else []) + ["NAME"] + (["CONTAINER"] if o["containers"] else []) + ["CPU(cores)", "MEMORY(bytes)"], rows)
    raise Fail(f'error: unknown command "{what}" for "kubectl top"')


# ------------------------------------------------------------------ autoscale / expose / port-forward / cp / wait
@sub("autoscale")
def k_autoscale(sess, args, stdin):
    pos, o, _ = kparse(args, values={"min": ["--min"], "max": ["--max"], "cpu-percent": ["--cpu-percent"], "name": ["--name"], "dry-run": ["--dry-run"]})
    cluster, ns = target(sess, o, write=True, verb="create", resource="horizontalpodautoscalers.autoscaling")
    refs = _type_name_args(pos)
    if not refs:
        raise Fail("error: required resource not specified")
    if not o["max"]:
        raise Fail("error: --max=MAXPODS is required and must be at least 1, max replicas must be >= min replicas")
    kind, name, wl = get_workload(sess, cluster, ns, refs[0])
    mn, mx = int(o["min"] or 1), int(o["max"])
    if mx < mn or mx < 1:
        raise Fail("error: --max=MAXPODS is required and must be at least 1, max replicas must be >= min replicas")
    if not k8s.main_container(wl).get("resources", {}).get("requests", {}).get("cpu"):
        warn = "Warning: el contenedor no tiene requests.cpu: el HPA no podrá calcular la utilización (<unknown>)"
    else:
        warn = ""
    hname = o["name"] or name
    if sess.store.get("HorizontalPodAutoscaler", hname, ns, cluster):
        raise Fail(f'Error from server (AlreadyExists): horizontalpodautoscalers.autoscaling "{hname}" already exists')
    hpa = {"apiVersion": "autoscaling/v2", "kind": "HorizontalPodAutoscaler", "metadata": {"name": hname},
           "spec": {"scaleTargetRef": {"apiVersion": "apps/v1", "kind": kind, "name": name}, "minReplicas": mn, "maxReplicas": mx,
                    "metrics": [{"type": "Resource", "resource": {"name": "cpu", "target": {"type": "Utilization", "averageUtilization": int(o["cpu-percent"] or 80)}}}]}}
    line = k8s_apply.apply_object(sess.store, cluster, hpa, ns, mode="create", dry_run=o["dry-run"])
    sess.touch(cluster)
    return Result(f"horizontalpodautoscaler.autoscaling/{hname} autoscaled\n", warn, 0)


@sub("expose")
def k_expose(sess, args, stdin):
    pos, o, _ = kparse(args, values={"port": ["--port"], "target-port": ["--target-port"], "type": ["--type"], "name": ["--name"], "protocol": ["--protocol"],
                                     "dry-run": ["--dry-run"]})
    cluster, ns = target(sess, o, write=not o["dry-run"], verb="create", resource="services")
    refs = _type_name_args(pos)
    if not refs:
        raise Fail("error: You must provide one or more resources by argument or filename.")
    kind, name, wl = get_workload(sess, cluster, ns, refs[0])
    port = o["port"] or str((k8s.main_container(wl).get("ports") or [{}])[0].get("containerPort", ""))
    if not port:
        raise Fail(f"error: couldn't find port via --port flag or introspection")
    svc = {"apiVersion": "v1", "kind": "Service", "metadata": {"name": o["name"] or name, "labels": {"app": name}},
           "spec": {"type": o["type"] or "ClusterIP", "selector": dict(wl["spec"]["selector"]["matchLabels"]),
                    "ports": [{"port": int(port), "targetPort": int(o["target-port"] or port), "protocol": "TCP"}]}}
    if o["dry-run"] and o["output"] == "yaml":
        return yaml.safe_dump(svc, sort_keys=False)
    s = k8s_apply.apply_object(sess.store, cluster, svc, ns, mode="create", dry_run=o["dry-run"])
    stored = sess.store.get("Service", o["name"] or name, ns, cluster)
    if stored and not stored["spec"].get("clusterIP"):
        stored["spec"]["clusterIP"] = f"10.0.{random.randint(0, 255)}.{random.randint(2, 254)}"
        sess.store.put("Service", o["name"] or name, stored, ns, cluster)
    return s.replace("created", "exposed")


@sub("port-forward")
def k_port_forward(sess, args, stdin):
    pos, o, _ = kparse(args, values={"address": ["--address"], "pod-running-timeout": ["--pod-running-timeout"]})
    cluster, ns = target(sess, o, write=True, verb="create", resource="pods/portforward")
    if len(pos) < 2:
        raise Fail("error: TYPE/NAME and list of ports are required for port-forward")
    ref = pos[0] if "/" in pos[0] else f"pod/{pos[0]}"
    t, name = ref.split("/", 1)
    kind = resolve_kind(t)[0]
    mappings = []
    for spec in pos[1:]:
        local, _, remote = spec.partition(":")
        remote = remote or local
        if not local:
            local = str(random.randint(40000, 60000))
        if not local.isdigit() or not remote.isdigit():
            raise Fail(f"error: Error parsing local port '{spec}': strconv.ParseUint: parsing \"{spec}\": invalid syntax")
        mappings.append((int(local), int(remote)))
    if kind == "Service":
        svc = sess.store.get("Service", name, ns, cluster)
        if not svc:
            raise Fail(f'Error from server (NotFound): services "{name}" not found')
        ports = [p["port"] for p in svc["spec"]["ports"]]
        for _, r in mappings:
            if r not in ports:
                raise Fail(f"error: Service {name} does not have a service port {r}")
        ok, why = k8s.service_ready(sess.store, cluster, ns, name)
        if not ok:
            raise Fail(f"error: unable to forward port because pod is not running. Current status=Pending ({why})")
        tgt = f"svc/{name}"
    elif kind in k8s.WORKLOADS or kind == "Pod":
        p = resolve_pod(sess, cluster, ns, ref)
        if p["status"].get("phase") != "Running":
            raise Fail(f"error: unable to forward port because pod is not running. Current status={p['status'].get('phase')}")
        tgt = f"pod/{p['metadata']['name']}"
    else:
        raise Fail(f"error: cannot port-forward to {kind}")
    pfs = sess.state.setdefault("port_forwards", [])
    out = []
    for l, r in mappings:
        if any(int(p["local"]) == l for p in pfs):
            raise Fail(f"Unable to listen on port {l}: Listeners failed to create with the following errors: [unable to create listener: Error listen tcp4 127.0.0.1:{l}: bind: address already in use]\n"
                       f"error: unable to listen on any of the requested ports: [{{{l} {r}}}]\n(pista: 'jobs' muestra los port-forward activos; 'kill %N' para pararlos)")
        if l < 1024 and sess.env.get("__SUDO") != "1":
            raise Fail(f"Unable to listen on port {l}: bind: permission denied (puertos <1024 requieren root)")
        jid = sess.state.get("next_job", 1)
        sess.state["next_job"] = jid + 1
        pfs.append({"id": jid, "pid": random.randint(20000, 30000), "ctx": cluster, "ns": ns, "target": tgt, "local": l, "remote": r})
        out += [f"Forwarding from 127.0.0.1:{l} -> {r}", f"Forwarding from [::1]:{l} -> {r}"]
    sess.save()
    out.append(f"[{jid}] (simulador: el port-forward queda en segundo plano; 'jobs' para verlo, 'kill %{jid}' para pararlo)")
    return join(out)


@sub("cp")
def k_cp(sess, args, stdin):
    pos, o, _ = kparse(args, values={"c": ["-c", "--container"]}, bools={"no-preserve": ["--no-preserve"]})
    cluster, ns = target(sess, o, write=True, verb="create", resource="pods/exec")
    if len(pos) != 2:
        raise Fail("error: source and destination are required")
    from ..vfs import VFS
    src, dst = pos

    def split(x):
        if ":" in x and not x.startswith("/"):
            pod_part, path = x.split(":", 1)
            pns, _, pname = pod_part.rpartition("/")
            return pns or ns, pname, path
        return None, None, x
    sns, spod, spath = split(src)
    dns, dpod, dpath = split(dst)
    if spod:
        p = sess.store.get("Pod", spod, sns, cluster)
        if not p:
            raise Fail(f'Error from server (NotFound): pods "{spod}" not found')
        pv = VFS(sess.conn, sess.uid, f"pod:{cluster}/{sns}/{spod}")
        if not pv.exists(spath):
            raise Fail(f"tar: removing leading '/' from member names\ntar: {spath.lstrip('/')}: Cannot stat: No such file or directory\nerror: {spath} no such file or directory")
        data = pv.read(spath)
        sess.vfs.write(sess.path(dpath), data, owner=sess.file_owner())
        return Result("", "tar: Removing leading `/' from member names", 0)
    if dpod:
        p = sess.store.get("Pod", dpod, dns, cluster)
        if not p:
            raise Fail(f'Error from server (NotFound): pods "{dpod}" not found')
        pv = VFS(sess.conn, sess.uid, f"pod:{cluster}/{dns}/{dpod}")
        data = sess.vfs.read(sess.path(spath), "kubectl cp")
        pv.write(dpath, data, make_parents=True)
        return ""
    raise Fail("error: one of src or dest must be a remote file specification (pod:path)")


@sub("wait")
def k_wait(sess, args, stdin):
    pos, o, _ = kparse(args, values={"for": ["--for"], "timeout": ["--timeout"]}, bools={"all": ["--all"]})
    cluster, ns = target(sess, o)
    if not o["for"]:
        raise Fail("error: --for must be specified (p.ej. --for=condition=available)")
    pairs = parse_type_names(pos)
    out = []
    for kind, name in pairs:
        obs = [get_obj(sess, cluster, kind, name, ns)] if name else list_objs(sess, cluster, kind, ns, False)
        if name and obs[0] is None:
            raise not_found(kind, name)
        for ob in obs:
            cond = o["for"]
            if cond == "delete":
                raise Fail(f"error: timed out waiting for the condition on {kind.lower()}s/{ob['_name']}")
            m = re.fullmatch(r"condition=(\w+)(?:=(\w+))?", cond, re.I)
            if m:
                want = (m.group(2) or "True").lower()
                conds = {c_["type"].lower(): c_["status"].lower() for c_ in ob.get("status", {}).get("conditions", [])}
                if conds.get(m.group(1).lower()) != want:
                    raise Fail(f"error: timed out waiting for the condition on {short(kind)}s/{ob['_name']}")
                out.append(f"{short(kind)}/{ob['_name']} condition met")
            elif cond.startswith("jsonpath="):
                expr, _, want = cond[9:].partition("=")
                vals = JP.eval(render(ob, kind), expr.strip("{}'"))
                if not vals or str(vals[0]) != want:
                    raise Fail(f"error: timed out waiting for the condition on {short(kind)}s/{ob['_name']}")
                out.append(f"{short(kind)}/{ob['_name']} condition met")
            else:
                raise Fail(f"error: unrecognized condition: \"{cond}\"")
    return join(out)


# ------------------------------------------------------------------ config / info
@sub("config")
def k_config(sess, args, stdin):
    if not args:
        raise Fail("error: Modify kubeconfig files.\n\nAvailable Commands:\n  current-context, delete-context, get-contexts, rename-context, set-context, use-context, view")
    what, args = args[0], args[1:]
    st = sess.state
    if what == "get-contexts":
        pos, o, _ = parse_flags(args, values={"output": ["-o", "--output"]}, bools={"no_headers": ["--no-headers"]}, cmd="kubectl")
        if o["output"] == "name":
            return join(st["contexts"])
        rows = [["*" if c_ == st["current_context"] else "", c_, c_, f"clusterUser_{c_}", st.get("ns_by_ctx", {}).get(c_, "")]
                for c_ in st["contexts"] if not args or c_ in args]
        return table(["CURRENT", "NAME", "CLUSTER", "AUTHINFO", "NAMESPACE"], rows)
    if what == "current-context":
        if not st.get("current_context"):
            raise Fail("error: current-context is not set")
        return st["current_context"]
    if what == "use-context":
        if not args:
            raise Fail("error: Unexpected args: []")
        if args[0] not in st["contexts"]:
            raise Fail(f'error: no context exists with the name: "{args[0]}"\n(pista: az aks get-credentials / gcloud container clusters get-credentials)')
        st["current_context"] = args[0]
        sess.save()
        from ..seed import write_kubeconfig
        write_kubeconfig(sess.wvfs(), sess.username, st)
        return f'Switched to context "{args[0]}".'
    if what == "set-context":
        pos, o, _ = parse_flags(args, values={"namespace": ["--namespace", "-n"], "cluster": ["--cluster"], "user": ["--user"]}, bools={"current": ["--current"]}, cmd="kubectl")
        ctx = st["current_context"] if o["current"] else (pos[0] if pos else None)
        if not ctx:
            raise Fail("error: you must specify a non-empty context name or --current")
        if ctx not in st["contexts"]:
            raise Fail(f'error: no context exists with the name: "{ctx}" (en el simulador no se crean contextos a mano)')
        if o["namespace"] is not None:
            if o["namespace"] and not sess.store.get("Namespace", o["namespace"], "", ctx):
                warn = f"Warning: el namespace '{o['namespace']}' no existe en {ctx} (kubectl no lo valida, pero tus comandos fallarán)"
            else:
                warn = ""
            st.setdefault("ns_by_ctx", {})[ctx] = o["namespace"]
            sess.save()
            from ..seed import write_kubeconfig
            write_kubeconfig(sess.wvfs(), sess.username, st)
            return Result(f'Context "{ctx}" modified.\n', warn, 0)
        return f'Context "{ctx}" modified.'
    if what == "view":
        text = sess.wvfs().read(f"{sess.home}/.kube/config")
        if "--minify" in args:
            cur = st["current_context"]
            text = "\n".join(l for l in text.splitlines() if not re.search(r"(aks|gke)-(dev|pre|prod)", l) or cur in l)
        return text
    if what == "delete-context":
        if not args or args[0] not in st["contexts"]:
            raise Fail(f"error: cannot delete context {args[0] if args else ''}, not in kubeconfig")
        st["contexts"].remove(args[0])
        if st["current_context"] == args[0]:
            st["current_context"] = None
        sess.save()
        from ..seed import write_kubeconfig
        write_kubeconfig(sess.wvfs(), sess.username, st)
        return f"deleted context {args[0]} from {sess.home}/.kube/config"
    if what == "rename-context":
        raise Fail("(simulador) rename-context no soportado: los nombres de contexto coinciden con los clústeres")
    raise Fail(f'error: unknown command "{what}" for "kubectl config"')


@sub("cluster-info")
def k_cluster_info(sess, args, stdin):
    pos, o, _ = kparse(args)
    cluster, _ = target(sess, o)
    srv = f"https://{cluster}-dns-{k8s.short_hash(cluster, 8)}.hcp.westeurope.azmk8s.io:443" if cluster.startswith("aks") else f"https://34.{len(cluster) * 7}.12.{len(cluster) * 9}"
    if cluster.startswith("eks"):
        srv = (sess.store.get("cloud.eks", cluster) or {}).get("endpoint", srv)
    if pos and pos[0] == "dump":
        return "(simulador) cluster-info dump es demasiado grande; usa get/describe/logs"
    return f"\033[32mKubernetes control plane\033[0m is running at {srv}\n\033[32mCoreDNS\033[0m is running at {srv}/api/v1/namespaces/kube-system/services/kube-dns:dns/proxy\n\n" \
           f"To further debug and diagnose cluster problems, use 'kubectl cluster-info dump'."


@sub("version")
def k_version(sess, args, stdin):
    cluster = sess.context
    sv = sess.store.get("Cluster", cluster)["version"] if cluster and sess.store.get("Cluster", cluster) else "v1.29.4"
    if "--client" in args:
        return "Client Version: v1.30.2\nKustomize Version: v5.0.4-0.20230601165947-6ce0bf390ce3"
    return f"Client Version: v1.30.2\nKustomize Version: v5.0.4-0.20230601165947-6ce0bf390ce3\nServer Version: {sv}"


@sub("api-resources")
def k_api_resources(sess, args, stdin):
    seen, rows = set(), []
    shorts = {"Pod": "po", "Service": "svc", "Node": "no", "Namespace": "ns", "ConfigMap": "cm", "Event": "ev", "Deployment": "deploy",
              "StatefulSet": "sts", "HorizontalPodAutoscaler": "hpa", "Ingress": "ing", "CronJob": "cj", "PersistentVolumeClaim": "pvc",
              "Endpoints": "ep", "ReplicaSet": "rs"}
    for alias, (kind, namespaced, api, plural) in KINDS_SORTED():
        if kind in seen:
            continue
        seen.add(kind)
        rows.append([plural, shorts.get(kind, ""), api, str(namespaced).lower(), kind])
    return table(["NAME", "SHORTNAMES", "APIVERSION", "NAMESPACED", "KIND"], sorted(rows))


def KINDS_SORTED():
    return sorted(k8s.KINDS.items(), key=lambda kv: kv[1][3])


EXPLAIN = {
    "pod.spec.containers.resources": "Compute Resources required by this container.\n  limits: Maximum amount of compute resources allowed (si la memoria se excede -> OOMKilled, exit code 137).\n  requests: Minimum amount of compute resources required (lo usa el scheduler para elegir nodo).",
    "deployment.spec.strategy": "The deployment strategy to use to replace existing pods with new ones.\n  type: Recreate | RollingUpdate (default)\n  rollingUpdate.maxSurge / maxUnavailable",
    "deployment.spec.replicas": "Number of desired pods. Defaults to 1.",
    "pod.spec.containers.readinessprobe": "Periodic probe of container service readiness. Container will be removed from service endpoints if the probe fails.",
    "pod.spec.containers.livenessprobe": "Periodic probe of container liveness. Container will be restarted if the probe fails.",
    "pod.spec.containers.envfrom": "List of sources to populate environment variables in the container (configMapRef / secretRef).",
    "horizontalpodautoscaler.spec": "scaleTargetRef, minReplicas, maxReplicas, metrics (p.ej. resource cpu averageUtilization). Requiere requests.cpu y metrics-server.",
    "pod.spec.tolerations": "If specified, the pod's tolerations (permiten planificar en nodos con taints que coincidan).",
}


@sub("explain")
def k_explain(sess, args, stdin):
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        raise Fail("error: You must specify the type of resource to explain.")
    parts = pos[0].lower().split(".")
    kind = resolve_kind(parts[0])[0].lower()
    key = ".".join([kind] + parts[1:])
    for k_, v in EXPLAIN.items():
        if key.replace("deployment.spec.template.spec", "pod.spec") == k_ or key == k_:
            return f"KIND:     {resolve_kind(parts[0])[0]}\nFIELD:    {parts[-1]}\n\nDESCRIPTION:\n  {v}"
    return f"KIND:     {resolve_kind(parts[0])[0]}\nVERSION:  {resolve_kind(parts[0])[2]}\n\nDESCRIPTION:\n  (simulador) documentación resumida no disponible para '{pos[0]}'. Campos típicos: metadata, spec, status."


@sub("auth")
def k_auth(sess, args, stdin):
    if not args:
        raise Fail("error: Inspect authorization.\n\nAvailable Commands:\n  can-i, whoami")
    if args[0] == "whoami":
        return table(["ATTRIBUTE", "VALUE"], [["Username", sess.username], ["Groups", f"[{sess.role} system:authenticated]"]])
    if args[0] != "can-i":
        raise Fail(f'error: unknown command "{args[0]}" for "kubectl auth"')
    pos, o, _ = kparse(args[1:], bools={"list": ["--list"]})
    cluster, ns = target(sess, o)
    env = k8s.cluster_env(cluster)
    write_ok = sess.role == "sre" or (sess.role == "developer" and env != "prod")
    if o["list"]:
        rows = [["*.*", "[]", "[]", "[get list watch]" if not write_ok else "[*]"]]
        return table(["Resources", "Non-Resource URLs", "Resource Names", "Verbs"], rows)
    if len(pos) < 2:
        raise Fail("error: you must specify two arguments: verb resource or a non-resource URL")
    verb = pos[0]
    if verb in ("get", "list", "watch"):
        return "yes"
    if pos[1].startswith("secret") and sess.role == "developer" and env == "prod":
        return Result("no\n", "", 1)
    return ("yes\n", 0) if write_ok else Result("no\n", "", 1)


@sub("proxy")
def k_proxy(sess, args, stdin):
    return "Starting to serve on 127.0.0.1:8001\n(simulador: el proxy no se mantiene; usa 'kubectl port-forward' + curl)"


@sub("attach")
def k_attach(sess, args, stdin):
    raise Fail("(simulador) 'kubectl attach' no soportado: usa 'kubectl logs' o 'kubectl exec -it'")


@sub("certificate", "plugin", "completion", "alpha")
def k_misc(sess, args, stdin):
    return "(simulador) subcomando no soportado en este entorno"
