"""Modelo de Kubernetes simulado.

Los objetos se guardan con forma de manifiesto real (apiVersion/kind/metadata/spec/status)
más una clave oculta "x-sim" con el comportamiento de la aplicación (memoria real usada,
variables obligatorias, dependencias, tráfico...). El estado de los pods se DERIVA de esas
entradas en cada reconciliación, así que los arreglos se hacen como en la vida real:
cambiando límites, imágenes, variables, réplicas, nodos...
"""
import copy
import json
import math
import random
import uuid

from .util import Fail, now_iso, ago_iso, short_hash, rand_suffix, mem_to_mi, cpu_to_m, seconds_since, b64d

# alias -> (Kind, namespaced, apiVersion, plural)
KINDS = {}


def _k(kind, namespaced, api, plural, *aliases):
    for a in (kind.lower(), plural, *aliases):
        KINDS[a] = (kind, namespaced, api, plural)


_k("Pod", True, "v1", "pods", "po", "pod")
_k("Deployment", True, "apps/v1", "deployments", "deploy", "deployments.apps", "deployment.apps")
_k("StatefulSet", True, "apps/v1", "statefulsets", "sts", "statefulsets.apps")
_k("Service", True, "v1", "services", "svc")
_k("Node", False, "v1", "nodes", "no")
_k("Namespace", False, "v1", "namespaces", "ns")
_k("ConfigMap", True, "v1", "configmaps", "cm")
_k("Secret", True, "v1", "secrets")
_k("Event", True, "v1", "events", "ev")
_k("HorizontalPodAutoscaler", True, "autoscaling/v2", "horizontalpodautoscalers", "hpa")
_k("Ingress", True, "networking.k8s.io/v1", "ingresses", "ing")
_k("CronJob", True, "batch/v1", "cronjobs", "cj")
_k("Job", True, "batch/v1", "jobs")
_k("PersistentVolumeClaim", True, "v1", "persistentvolumeclaims", "pvc")
_k("Endpoints", True, "v1", "endpoints", "ep")
_k("ReplicaSet", True, "apps/v1", "replicasets", "rs")
_k("ServiceAccount", True, "v1", "serviceaccounts", "sa")

WORKLOADS = ("Deployment", "StatefulSet")
ENV_ORDER = ["dev", "pre", "prod"]


def resolve_kind(s):
    key = s.lower()
    if key in KINDS:
        return KINDS[key]
    raise Fail(f'error: the server doesn\'t have a resource type "{s}"')


def cluster_env(cluster):
    # aks-prod -> prod; eks-prod-use1 (runtime regional de EKS) -> prod
    return cluster.split("-")[1] if "-" in cluster else "dev"


def cluster_provider(cluster):
    return cluster.split("-", 1)[0]


def sibling(cluster, provider):
    return f"{provider}-{cluster_env(cluster)}"


# ------------------------------------------------------------------ constructores
def meta(name, ns=None, labels=None, created=None, annotations=None):
    m = {"name": name, "uid": str(uuid.uuid4()), "creationTimestamp": created or now_iso(),
         "labels": dict(labels or {}), "annotations": dict(annotations or {})}
    if ns:
        m["namespace"] = ns
    return m


def container(name, image, port=None, env=None, env_from=None, requests=None, limits=None, command=None):
    ctr = {"name": name, "image": image, "imagePullPolicy": "IfNotPresent"}
    if command:
        ctr["command"] = command
    if port:
        ctr["ports"] = [{"containerPort": port, "protocol": "TCP"}]
    ctr["env"] = [{"name": k, "value": str(v)} for k, v in (env or {}).items()]
    if env_from:
        ctr["envFrom"] = env_from
    ctr["resources"] = {"requests": requests or {}, "limits": limits or {}}
    if port:
        ctr["readinessProbe"] = {"httpGet": {"path": "/health" if port != 3306 else None, "port": port},
                                 "periodSeconds": 10} if port not in (3306, 6379, 27017, 5672) else {
            "tcpSocket": {"port": port}, "periodSeconds": 10}
    return ctr


def workload(kind, name, ns, replicas, containers, labels=None, xsim=None, created=None):
    labels = dict(labels or {})
    labels.setdefault("app", name)
    obj = {
        "apiVersion": "apps/v1", "kind": kind,
        "metadata": meta(name, ns, labels, created, {"deployment.kubernetes.io/revision": "1"} if kind == "Deployment" else {}),
        "spec": {"replicas": replicas, "selector": {"matchLabels": {"app": labels["app"]}},
                 "template": {"metadata": {"labels": {"app": labels["app"]}}, "spec": {"containers": containers}}},
        "status": {},
        "x-sim": xsim or {},
    }
    if kind == "Deployment":
        obj["spec"]["strategy"] = {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": "25%", "maxUnavailable": "25%"}}
        obj["x-sim"]["revisions"] = [{"revision": 1, "template": copy.deepcopy(obj["spec"]["template"]),
                                      "change_cause": "<none>"}]
    else:
        obj["spec"]["serviceName"] = name
    return obj


def main_container(obj):
    try:
        return obj["spec"]["template"]["spec"]["containers"][0]
    except (KeyError, IndexError):
        raise Fail("error: el workload no tiene contenedores definidos")


def find_container(obj, name=None):
    ctrs = obj["spec"]["template"]["spec"]["containers"]
    if name in (None, "*"):
        return ctrs
    for ctr in ctrs:
        if ctr["name"] == name:
            return [ctr]
    raise Fail(f'error: unable to find container named "{name}"')


def template_hash(obj):
    return short_hash(obj["spec"]["template"], 10)


# ------------------------------------------------------------------ eventos
def emit_event(store, cluster, ns, kind, name, etype, reason, message):
    evname = f"{name}.{short_hash([kind, name, reason], 16)}"
    ev = store.get("Event", evname, ns, cluster)
    ts = now_iso()
    if ev:
        ev["count"] = ev.get("count", 1) + 1
        ev["lastTimestamp"] = ts
        ev["message"] = message
        ev["type"] = etype
    else:
        ev = {"apiVersion": "v1", "kind": "Event", "metadata": meta(evname, ns),
              "involvedObject": {"kind": kind, "name": name, "namespace": ns},
              "type": etype, "reason": reason, "message": message, "count": 1,
              "firstTimestamp": ts, "lastTimestamp": ts, "source": {"component": "kubelet" if kind == "Pod" else f"{kind.lower()}-controller"}}
    store.put("Event", evname, ev, ns, cluster)


def prune_events(store, cluster, keep=250):
    rows = store.conn.execute("SELECT id FROM cmd_resources WHERE user_id=? AND cluster=? AND kind='Event' ORDER BY updated_at DESC",
                              (store.uid, cluster)).fetchall()
    for (rid,) in rows[keep:]:
        store.conn.execute("DELETE FROM cmd_resources WHERE id=?", (rid,))


# ------------------------------------------------------------------ helpers de estado
def node_ready(node):
    conds = {c_["type"]: c_["status"] for c_ in node.get("status", {}).get("conditions", [])}
    return conds.get("Ready") == "True"


def node_condition(node, ctype):
    for c_ in node.get("status", {}).get("conditions", []):
        if c_["type"] == ctype:
            return c_["status"] == "True"
    return False


def set_node_condition(node, ctype, status, reason="", message=""):
    for c_ in node["status"]["conditions"]:
        if c_["type"] == ctype:
            if c_["status"] != status:
                c_["lastTransitionTime"] = now_iso()
            c_["status"], c_["reason"], c_["message"] = status, reason, message
            return
    node["status"]["conditions"].append({"type": ctype, "status": status, "reason": reason, "message": message,
                                         "lastTransitionTime": now_iso()})


def node_schedulable(node):
    return node_ready(node) and not node.get("spec", {}).get("unschedulable") and not node_condition(node, "DiskPressure") \
        and not node_condition(node, "MemoryPressure")


def owned_pods(store, cluster, ns, kind, name):
    return [p for p in store.list("Pod", ns, cluster)
            if p["metadata"].get("ownerReferences", [{}])[0].get("name") == name
            and p["metadata"]["ownerReferences"][0].get("kind") in (kind, "ReplicaSet")
            and p["x-sim"].get("workload_kind") == kind]


def pod_is_ready(p):
    st = p.get("status", {})
    if st.get("phase") != "Running":
        return False
    return all(cs.get("ready") for cs in st.get("containerStatuses", [])) if st.get("containerStatuses") else False


def service_ready(store, cluster, ns, svc_name):
    svc = store.get("Service", svc_name, ns, cluster)
    if not svc:
        return False, "no existe el Service"
    sel = svc["spec"].get("selector") or {}
    if not sel:
        return False, "Service sin selector"
    pods = [p for p in store.list("Pod", ns, cluster) if labels_match(p["metadata"].get("labels", {}), sel)]
    if not pods:
        return False, "sin endpoints"
    if not any(pod_is_ready(p) for p in pods):
        return False, "ningún endpoint listo"
    return True, ""


def endpoints_for(store, cluster, ns, svc):
    sel = svc["spec"].get("selector") or {}
    port = (svc["spec"].get("ports") or [{}])[0].get("targetPort") or (svc["spec"].get("ports") or [{}])[0].get("port")
    eps = []
    for p in store.list("Pod", ns, cluster):
        if sel and labels_match(p["metadata"].get("labels", {}), sel) and pod_is_ready(p):
            eps.append(f"{p['status'].get('podIP')}:{port}")
    return eps


def labels_match(labels, selector):
    for k, v in selector.items():
        if labels.get(k) != v:
            return False
    return True


def parse_selector(sel):
    """'app=php-api,tier!=web' -> lista de (k, op, v)."""
    if not sel:
        return []
    out = []
    for part in sel.split(","):
        part = part.strip()
        if "!=" in part:
            k, v = part.split("!=", 1)
            out.append((k.strip(), "!=", v.strip()))
        elif "==" in part:
            k, v = part.split("==", 1)
            out.append((k.strip(), "=", v.strip()))
        elif "=" in part:
            k, v = part.split("=", 1)
            out.append((k.strip(), "=", v.strip()))
        elif part.startswith("!"):
            out.append((part[1:], "!exists", None))
        elif part:
            out.append((part, "exists", None))
    return out


def selector_match(labels, parsed):
    for k, op, v in parsed:
        if op == "=" and labels.get(k) != v:
            return False
        if op == "!=" and labels.get(k) == v:
            return False
        if op == "exists" and k not in labels:
            return False
        if op == "!exists" and k in labels:
            return False
    return True


def effective_env(store, cluster, ns, ctr):
    """Devuelve (env_dict, error) resolviendo envFrom y valueFrom."""
    env = {}
    for ref in ctr.get("envFrom", []) or []:
        if "configMapRef" in ref:
            cm = store.get("ConfigMap", ref["configMapRef"]["name"], ns, cluster)
            if not cm:
                if ref["configMapRef"].get("optional"):
                    continue
                return env, f'configmap "{ref["configMapRef"]["name"]}" not found'
            env.update(cm.get("data", {}))
        if "secretRef" in ref:
            sec = store.get("Secret", ref["secretRef"]["name"], ns, cluster)
            if not sec:
                if ref["secretRef"].get("optional"):
                    continue
                return env, f'secret "{ref["secretRef"]["name"]}" not found'
            env.update({k: b64d(v) for k, v in sec.get("data", {}).items()})
    for e in ctr.get("env", []) or []:
        if "value" in e:
            env[e["name"]] = e["value"]
        elif "valueFrom" in e:
            vf = e["valueFrom"]
            if "secretKeyRef" in vf:
                ref = vf["secretKeyRef"]
                sec = store.get("Secret", ref["name"], ns, cluster)
                if not sec:
                    return env, f'secret "{ref["name"]}" not found'
                if ref["key"] not in sec.get("data", {}):
                    return env, f"couldn't find key {ref['key']} in Secret {ns}/{ref['name']}"
                env[e["name"]] = b64d(sec["data"][ref["key"]])
            elif "configMapKeyRef" in vf:
                ref = vf["configMapKeyRef"]
                cm = store.get("ConfigMap", ref["name"], ns, cluster)
                if not cm:
                    return env, f'configmap "{ref["name"]}" not found'
                if ref["key"] not in cm.get("data", {}):
                    return env, f"couldn't find key {ref['key']} in ConfigMap {ns}/{ref['name']}"
                env[e["name"]] = cm["data"][ref["key"]]
    return env, None


PUBLIC_IMAGES = {
    "mysql": ["8.0", "8.0.36", "8.0.37", "8.4"], "redis": ["7.2", "7.2.4", "7.2-alpine", "7.4"],
    "mongo": ["7.0", "7.0.8", "6.0"], "rabbitmq": ["3.13-management", "3.12-management", "3.13"],
    "grafana/grafana": ["10.4.2", "11.0.0", "latest"], "prom/prometheus": ["v2.51.2", "latest"],
    "grafana/loki": ["2.9.6", "latest"], "prom/alertmanager": ["v0.27.0", "latest"],
    "nginx": ["1.25", "1.25-alpine", "1.27", "latest", "alpine"], "busybox": ["1.36", "latest"],
    "alpine": ["3.19", "3.20", "latest"], "curlimages/curl": ["8.7.1", "latest"],
    "nicolaka/netshoot": ["latest"], "php": ["8.3-fpm", "8.2-fpm", "8.3-cli"], "golang": ["1.22", "1.21", "1.22-alpine"],
    "node": ["20-alpine", "20", "18-alpine"], "mysql/mysql-server": ["8.0"],
    "mcr.microsoft.com/oss/kubernetes/coredns": ["v1.11.1"], "registry.k8s.io/coredns/coredns": ["v1.11.1"],
    "registry.k8s.io/metrics-server/metrics-server": ["v0.7.1"], "prom/mysqld-exporter": ["v0.15.1"],
    "oliver006/redis_exporter": ["v1.58.0"],
    # EKS (imágenes de add-ons de AWS y de Apigee Hybrid)
    "602401143452.dkr.ecr.eu-west-1.amazonaws.com/eks/coredns": ["v1.11.1-eksbuild.9", "v1.11.1-eksbuild.4", "v1.11.3-eksbuild.1",
                                                              "v1.10.1-eksbuild.11", "v1.10.1-eksbuild.7"],
    "public.ecr.aws/eks/aws-load-balancer-controller": ["v2.8.1"],
    "public.ecr.aws/ebs-csi-driver/aws-ebs-csi-driver": ["v1.31.0"],
    "registry.k8s.io/autoscaling/cluster-autoscaler": ["v1.29.3"],
    "registry.k8s.io/external-dns/external-dns": ["v0.14.2"],
    "quay.io/jetstack/cert-manager-controller": ["v1.14.5"],
    "gcr.io/apigee-release/hybrid/apigee-operators": ["1.12.1"],
    "gcr.io/apigee-release/hybrid/apigee-runtime": ["1.12.1", "1.12.0", "1.13.0"],
    "gcr.io/apigee-release/hybrid/apigee-synchronizer": ["1.12.1", "1.13.0"],
    "gcr.io/apigee-release/hybrid/apigee-udca": ["1.12.1", "1.13.0"],
    "gcr.io/apigee-release/hybrid/apigee-mart-server": ["1.12.1", "1.13.0"],
    "gcr.io/apigee-release/hybrid/apigee-watcher": ["1.12.1", "1.13.0"],
    "gcr.io/apigee-release/hybrid/apigee-hybrid-cassandra": ["1.12.1", "1.13.0"],
    "gcr.io/apigee-release/hybrid/apigee-asm-ingress": ["1.18.7-asm.4-distroless"],
}


def image_exists(store, image):
    repo, tag = split_image(image)
    import re as _re
    m = _re.match(r"^(\d{12})\.dkr\.ecr\.[a-z0-9-]+\.amazonaws\.com/(.+)$", repo)
    if m:  # ECR: las imágenes de add-ons de EKS existen en todas las regiones; tienda/* es espejo de registry.tienda.io
        if m.group(1) == "602401143452":
            repo = "602401143452.dkr.ecr.eu-west-1.amazonaws.com/" + m.group(2)
        elif m.group(2).startswith("tienda/"):
            repo = "registry.tienda.io/" + m.group(2).split("/", 1)[1]
    if repo.startswith("registry.tienda.io/"):
        reg = store.get("registry.repo", repo)
        return bool(reg and tag in reg.get("tags", {}))
    short = repo.replace("docker.io/library/", "").replace("docker.io/", "")
    return short in PUBLIC_IMAGES and tag in PUBLIC_IMAGES[short]


def split_image(image):
    if "@" in image:
        repo, digest = image.split("@", 1)
        return repo, digest
    last = image.rsplit("/", 1)[-1]
    if ":" in last:
        repo, tag = image.rsplit(":", 1)
        return repo, tag
    return image, "latest"


# ------------------------------------------------------------------ diagnóstico
def diagnose(store, cluster, wl):
    """Estado que tendría un pod nuevo de este workload (sin contar planificación)."""
    ns = wl["metadata"]["namespace"]
    xs = wl.get("x-sim", {})
    ctr = main_container(wl)
    image = ctr.get("image", "")
    d = {"state": "running", "ready": True, "reason": "", "message": "", "exit_code": None, "last": None,
         "logs": [], "degraded": None, "events": []}
    if not image_exists(store, image):
        d.update(state="waiting", ready=False, reason="ImagePullBackOff",
                 message=f'Back-off pulling image "{image}"')
        d["events"] = [("Normal", "Pulling", f'Pulling image "{image}"'),
                       ("Warning", "Failed", f'Failed to pull image "{image}": rpc error: code = NotFound desc = failed to pull and unpack image "{image}": {image}: not found'),
                       ("Warning", "Failed", "Error: ErrImagePull"),
                       ("Normal", "BackOff", f'Back-off pulling image "{image}"'),
                       ("Warning", "Failed", "Error: ImagePullBackOff")]
        return d
    env, err = effective_env(store, cluster, ns, ctr)
    if err:
        d.update(state="waiting", ready=False, reason="CreateContainerConfigError", message=err)
        d["events"] = [("Normal", "Pulled", f'Container image "{image}" already present on machine'),
                       ("Warning", "Failed", f"Error: {err}")]
        return d
    missing = [v for v in xs.get("required_env", []) if not env.get(v)]
    if missing:
        d.update(state="crash", ready=False, reason="CrashLoopBackOff", exit_code=1, last="Error",
                 message=f"back-off 5m0s restarting failed container={ctr['name']}")
        d["logs"] = boot_logs(xs, ctr) + [fatal_missing_env(xs.get("lang"), missing[0])]
        d["events"] = [("Normal", "Pulled", f'Container image "{image}" already present on machine'),
                       ("Normal", "Created", f"Created container {ctr['name']}"),
                       ("Normal", "Started", f"Started container {ctr['name']}"),
                       ("Warning", "BackOff", "Back-off restarting failed container")]
        return d
    limit = mem_to_mi(ctr.get("resources", {}).get("limits", {}).get("memory"))
    usage = xs.get("memory_mi", 64)
    if limit and usage > limit:
        d.update(state="crash", ready=False, reason="CrashLoopBackOff", exit_code=137, last="OOMKilled",
                 message=f"back-off 2m40s restarting failed container={ctr['name']}")
        d["logs"] = boot_logs(xs, ctr) + app_logs(xs, 4) + oom_tail(xs.get("lang"))
        d["events"] = [("Normal", "Pulled", f'Container image "{image}" already present on machine'),
                       ("Normal", "Created", f"Created container {ctr['name']}"),
                       ("Normal", "Started", f"Started container {ctr['name']}"),
                       ("Warning", "BackOff", "Back-off restarting failed container")]
        d["oom"] = {"limit": limit, "usage": usage}
        return d
    # dependencias
    for dep in xs.get("depends", []):
        dcluster = sibling(cluster, dep["provider"]) if dep.get("provider") else cluster
        ok, why = service_ready(store, dcluster, dep["ns"], dep["svc"])
        if not ok:
            d.update(ready=False, reason="", message=f"Readiness probe failed")
            d["logs"] = boot_logs(xs, ctr) + [dep_error(xs.get("lang"), dep)]
            d["events"] = [("Warning", "Unhealthy", f"Readiness probe failed: HTTP probe failed with statuscode: 503")]
            d["dep_down"] = f"{dep['svc']}.{dep['ns']} ({dcluster}): {why}"
            return d
    # problemas "de aplicación" (pods sanos pero servicio degradado)
    degraded = app_degradation(store, cluster, wl)
    d["logs"] = boot_logs(xs, ctr) + app_logs(xs, 6)
    if degraded:
        d["degraded"] = degraded["msg"]
        d["logs"] += degraded["logs"]
    return d


def boot_logs(xs, ctr):
    lang = xs.get("lang")
    ts = now_iso()
    v = ctr.get("image", "").rsplit(":", 1)[-1]
    if lang == "php":
        return [f"[{ts}] NOTICE: fpm is running, pid 1", f"[{ts}] NOTICE: ready to handle connections",
                f"[{ts}] production.INFO: php-api {v} booted (Laravel 11, PHP 8.3)"]
    if lang == "go":
        return [f'time={ts} level=INFO msg="starting service" version={v}',
                f'time={ts} level=INFO msg="listening" addr=:8080']
    if lang == "web":
        return [f"{ts} [notice] 1#1: nginx/1.25.4", f"{ts} [notice] 1#1: start worker processes"]
    if lang == "mysql":
        return [f"{ts} 0 [System] [MY-010116] [Server] /usr/sbin/mysqld (mysqld 8.0.36) starting as process 1",
                f"{ts} 0 [System] [MY-010931] [Server] /usr/sbin/mysqld: ready for connections. Version: '8.0.36'  socket: '/var/run/mysqld/mysqld.sock'  port: 3306"]
    if lang == "redis":
        return ["1:C * Redis version=7.2.4, bits=64, commit=00000000, modified=0, pid=1, just started",
                "1:M * Ready to accept connections tcp"]
    if lang == "rabbitmq":
        return [f"{ts} [info] <0.230.0> Starting RabbitMQ 3.13.1 on Erlang 26.2",
                f"{ts} [info] <0.600.0> Server startup complete; 5 plugins started."]
    if lang == "mongo":
        return ['{"t":{"$date":"%s"},"s":"I","c":"NETWORK","msg":"Waiting for connections","attr":{"port":27017}}' % ts]
    if lang == "grafana":
        return [f'logger=server t={ts} level=info msg="HTTP Server Listen" address=[::]:3000']
    if lang == "apigee":
        v = ctr.get("image", "").rsplit(":", 1)[-1]
        return [f"{ts} INFO  {ctr.get('name')} {v} starting (Apigee hybrid)", f"{ts} INFO  connected to control plane apigee.googleapis.com (org tienda-apis)",
                f"{ts} INFO  {ctr.get('name')} ready"]
    return [f"{ts} starting {ctr.get('name')}"]


def app_logs(xs, n):
    lang = xs.get("lang")
    ts = now_iso()
    out = []
    for i in range(n):
        if lang == "php":
            out.append(random.choice([f"[{ts}] production.INFO: GET /api/products 200 {random.randint(20, 90)}ms",
                                      f"[{ts}] production.INFO: POST /api/cart 201 {random.randint(30, 120)}ms",
                                      f"[{ts}] production.INFO: GET /api/orders/{random.randint(1000, 9999)} 200 {random.randint(20, 80)}ms"]))
        elif lang == "go":
            out.append(random.choice([f'time={ts} level=INFO msg="order processed" order_id={random.randint(10000, 99999)} duration_ms={random.randint(5, 40)}',
                                      f'time={ts} level=INFO msg="message consumed" queue=orders.created',
                                      f'time={ts} level=INFO msg="http request" method=GET path=/healthz status=200']))
        elif lang == "apigee":
            out.append(random.choice([f"{ts} INFO  MessageProcessor proxy=orders-v1 env=prod GET /v1/orders 200 {random.randint(8, 60)}ms",
                                      f"{ts} INFO  MessageProcessor proxy=payments-v1 env=prod POST /v1/payments 201 {random.randint(20, 90)}ms",
                                      f"{ts} INFO  synchronizer: contract download OK (revision {random.randint(300, 420)})"]))
        elif lang == "web":
            out.append(f'10.244.{random.randint(0, 3)}.{random.randint(2, 250)} - - [{ts}] "GET /assets/app.{random.randint(100, 999)}.js HTTP/1.1" 200 {random.randint(1000, 90000)}')
    return out


def oom_tail(lang):
    if lang == "go":
        return [f'time={now_iso()} level=INFO msg="loading payment providers cache" entries=850000']
    if lang == "php":
        return [f"[{now_iso()}] production.INFO: building product export (rows=1200000)"]
    return []


def fatal_missing_env(lang, var):
    if lang == "php":
        return (f"[{now_iso()}] production.ERROR: Environment variable \"{var}\" is not set. "
                f"{{\"exception\":\"[object] (RuntimeException(code: 0): Missing required configuration {var} at /var/www/html/bootstrap/app.php:31)\"}}")
    if lang == "go":
        return f'time={now_iso()} level=ERROR msg="config error" err="required key {var} missing value"\nexit status 1'
    return f"FATAL: missing environment variable {var}"


def dep_error(lang, dep):
    svc = dep["svc"]
    if lang == "php" and svc == "mysql":
        return f"[{now_iso()}] production.ERROR: SQLSTATE[HY000] [2002] Connection refused (SQL: select * from `products`)"
    if lang == "php" and svc == "redis":
        return f"[{now_iso()}] production.ERROR: Connection refused [tcp://redis.data:6379]"
    if lang == "go" and svc == "rabbitmq":
        return f'time={now_iso()} level=ERROR msg="amqp dial failed" err="dial tcp rabbitmq.data:5672: connect: connection refused"'
    if lang == "go" and svc == "mongodb":
        return f'time={now_iso()} level=ERROR msg="mongo ping failed" err="server selection error: context deadline exceeded"'
    return f"{now_iso()} ERROR dependency {svc}.{dep['ns']} unavailable"


def app_degradation(store, cluster, wl):
    """Degradaciones de la app por estado de datastores (pods Running pero con errores)."""
    xs = wl.get("x-sim", {})
    name = wl["metadata"]["name"]
    if name == "php-api":
        my = store.get("mysql.server", "mysql", "data", cluster)
        if my and my["threads_connected"] >= my["variables"]["max_connections"]:
            return {"msg": "mysql: Too many connections",
                    "logs": [f"[{now_iso()}] production.ERROR: SQLSTATE[HY000] [1040] Too many connections"] * 3}
        rd = store.get("redis.server", "redis", "data", cluster)
        if rd and rd["config"]["maxmemory-policy"] == "noeviction" and rd["used_memory"] >= rd["config"]["maxmemory"] > 0:
            return {"msg": "redis: OOM command not allowed",
                    "logs": [f"[{now_iso()}] production.ERROR: OOM command not allowed when used memory > 'maxmemory'. (Predis\\Response\\ServerException)"] * 3}
    if xs.get("lang") == "go" and name == "go-payments":
        if xs.get("bug"):
            return {"msg": xs["bug"], "logs": [f'time={now_iso()} level=ERROR msg="{xs["bug"]}"'] * 2}
    return None


# ------------------------------------------------------------------ reconciliación
def schedule(store, cluster, pod_mem_mi, nodes, extra_alloc):
    """Elige nodo (el más libre) o devuelve (None, motivo)."""
    if not nodes:
        return None, "0/0 nodes are available: no nodes available to schedule pods."
    cands, reasons = [], {}
    for n in nodes:
        name = n["metadata"]["name"]
        if not node_ready(n):
            reasons["node(s) had untolerated taint {node.kubernetes.io/not-ready: }"] = reasons.get("node(s) had untolerated taint {node.kubernetes.io/not-ready: }", 0) + 1
            continue
        if n["spec"].get("unschedulable"):
            reasons["node(s) were unschedulable"] = reasons.get("node(s) were unschedulable", 0) + 1
            continue
        if node_condition(n, "DiskPressure"):
            reasons["node(s) had untolerated taint {node.kubernetes.io/disk-pressure: }"] = reasons.get("node(s) had untolerated taint {node.kubernetes.io/disk-pressure: }", 0) + 1
            continue
        hard = [t for t in n["spec"].get("taints", []) if t.get("effect") in ("NoSchedule", "NoExecute")]
        if hard:
            key = f"node(s) had untolerated taint {{{hard[0]['key']}: {hard[0].get('value', '')}}}"
            reasons[key] = reasons.get(key, 0) + 1
            continue
        alloc = mem_to_mi(n["status"]["allocatable"]["memory"])
        used = extra_alloc.get(name, 0)
        if used + pod_mem_mi > alloc:
            reasons["Insufficient memory"] = reasons.get("Insufficient memory", 0) + 1
            continue
        cands.append((alloc - used, name))
    if not cands:
        detail = ", ".join(f"{v} {k}" for k, v in reasons.items())
        return None, f"0/{len(nodes)} nodes are available: {detail}. preemption: 0/{len(nodes)} nodes are available."
    cands.sort(reverse=True)
    return cands[0][1], ""


def node_requests(store, cluster):
    alloc = {}
    for p in store.list("Pod", None, cluster):
        node = p["spec"].get("nodeName")
        if node and p["status"].get("phase") in ("Running", "Pending"):
            alloc[node] = alloc.get(node, 0) + pod_mem_request(p)
    return alloc


def pod_mem_request(p):
    total = 0
    for ctr in p["spec"].get("containers", []):
        total += mem_to_mi(ctr.get("resources", {}).get("requests", {}).get("memory")) or 0
    return total


def make_pod(wl, name, ns, thash, cluster):
    kind = wl["kind"]
    labels = dict(wl["spec"]["template"]["metadata"].get("labels", {}))
    if kind == "Deployment":
        labels["pod-template-hash"] = thash
    owner = {"apiVersion": "apps/v1", "kind": "ReplicaSet" if kind == "Deployment" else "StatefulSet",
             "name": f"{wl['metadata']['name']}-{thash}" if kind == "Deployment" else wl["metadata"]["name"],
             "controller": True}
    pod = {"apiVersion": "v1", "kind": "Pod", "metadata": meta(name, ns, labels),
           "spec": copy.deepcopy(wl["spec"]["template"]["spec"]),
           "status": {"phase": "Pending", "conditions": [], "containerStatuses": []},
           "x-sim": {"workload_kind": kind, "workload": wl["metadata"]["name"], "hash": thash, "restarts_base": 0}}
    pod["metadata"]["ownerReferences"] = [owner]
    # ownerReferences.name debe permitir buscar por workload
    pod["metadata"]["ownerReferences"][0]["name"] = wl["metadata"]["name"] if kind == "StatefulSet" else wl["metadata"]["name"]
    pod["metadata"]["ownerReferences"][0]["rs"] = f"{wl['metadata']['name']}-{thash}"
    pod["status"]["podIP"] = f"10.244.{random.randint(0, 3)}.{random.randint(2, 250)}"
    return pod


def apply_diag(pod, d, node_name, sched_msg=""):
    st = pod["status"]
    ctrs = pod["spec"]["containers"]
    xs = pod["x-sim"]
    prev_state = xs.get("diag_state")
    if node_name is None:
        st.update(phase="Pending", conditions=[{"type": "PodScheduled", "status": "False", "reason": "Unschedulable",
                                                "message": sched_msg}])
        st["containerStatuses"] = []
        xs["diag"] = {"state": "pending", "message": sched_msg, "logs": []}
        xs["diag_state"] = "pending"
        pod["spec"].pop("nodeName", None)
        return
    pod["spec"]["nodeName"] = node_name
    st["hostIP"] = xs.get("hostIP", st.get("hostIP"))
    css = []
    for i, ctr in enumerate(ctrs):
        cs = {"name": ctr["name"], "image": ctr["image"], "ready": False, "restartCount": 0, "started": False}
        if i == 0:
            if d["state"] == "waiting":
                cs["state"] = {"waiting": {"reason": d["reason"], "message": d["message"]}}
            elif d["state"] == "crash":
                cs["state"] = {"waiting": {"reason": "CrashLoopBackOff", "message": d["message"]}}
                cs["lastState"] = {"terminated": {"exitCode": d["exit_code"], "reason": d["last"],
                                                  "startedAt": now_iso(), "finishedAt": now_iso()}}
            else:
                cs["state"] = {"running": {"startedAt": xs.get("started_at") or now_iso()}}
                cs["ready"] = d["ready"]
                cs["started"] = True
        else:
            cs["state"] = {"running": {"startedAt": now_iso()}}
            cs["ready"] = True
            cs["started"] = True
        css.append(cs)
    st["containerStatuses"] = css
    st["phase"] = "Running" if d["state"] in ("running", "crash") else "Pending"
    ready = all(cs["ready"] for cs in css)
    st["conditions"] = [{"type": "PodScheduled", "status": "True"},
                        {"type": "Initialized", "status": "True"},
                        {"type": "ContainersReady", "status": str(ready)},
                        {"type": "Ready", "status": str(ready)}]
    if d["state"] == "crash" and prev_state != "crash":
        xs["failing_since"] = now_iso()
    if d["state"] != "crash" and prev_state == "crash":
        xs["restarts_base"] = pod_restarts(pod)
        xs.pop("failing_since", None)
    if d["state"] == "running" and prev_state != "running":
        xs["started_at"] = now_iso()
    xs["diag_state"] = d["state"]
    xs["diag"] = {k: v for k, v in d.items() if k != "events"}


def pod_restarts(pod):
    xs = pod.get("x-sim", {})
    base = xs.get("restarts_base", 0)
    if xs.get("failing_since"):
        return base + 1 + seconds_since(xs["failing_since"]) // 50
    return base


def hpa_desired(store, cluster, wl):
    ns, name = wl["metadata"]["namespace"], wl["metadata"]["name"]
    for h in store.list("HorizontalPodAutoscaler", ns, cluster):
        ref = h["spec"]["scaleTargetRef"]
        if ref.get("name") == name and ref.get("kind") == wl["kind"]:
            xs = wl.get("x-sim", {})
            req = cpu_to_m(main_container(wl).get("resources", {}).get("requests", {}).get("cpu")) or 100
            target = 80
            for m in h["spec"].get("metrics", []):
                target = m.get("resource", {}).get("target", {}).get("averageUtilization", target)
            rps, cap, cpu_cap = xs.get("rps", 0), xs.get("capacity_rps", 100), xs.get("cpu_at_capacity_m", 400)
            need = math.ceil(cpu_cap * rps / (cap * req * target / 100)) if rps else h["spec"]["minReplicas"]
            desired = max(h["spec"].get("minReplicas", 1), min(h["spec"]["maxReplicas"], need))
            util = int(cpu_cap * rps / (max(desired, 1) * cap) / req * 100) if rps else 5
            h["status"] = {"currentReplicas": wl["spec"]["replicas"], "desiredReplicas": desired,
                           "currentMetrics": [{"type": "Resource", "resource": {"name": "cpu", "current": {"averageUtilization": util}}}]}
            h["_util"] = util
            store.put("HorizontalPodAutoscaler", h["_name"], h, ns, cluster)
            return desired
    return None


def reconcile(store, cluster, passes=2):
    """Lleva el clúster al estado deseado: pods, estados, endpoints, efectos colaterales."""
    for _ in range(passes):
        nodes = store.list("Node", "", cluster)
        node_by_name = {n["metadata"]["name"]: n for n in nodes}
        # 1) pods en nodos caídos o con disk-pressure -> desalojo / Unknown
        for p in store.list("Pod", None, cluster):
            nname = p["spec"].get("nodeName")
            if not nname:
                continue
            node = node_by_name.get(nname)
            if node is None:
                store.delete("Pod", p["_name"], p["_ns"], cluster)
                continue
            if node_condition(node, "DiskPressure") and p["status"].get("phase") == "Running" \
                    and p["x-sim"].get("workload_kind") == "Deployment" and p["x-sim"].get("evictable", True):
                p["status"] = {"phase": "Failed", "reason": "Evicted",
                               "message": f"The node was low on resource: ephemeral-storage. Threshold quantity: 10%, available: 4%.",
                               "podIP": p["status"].get("podIP")}
                p["x-sim"]["evicted"] = True
                store.put("Pod", p["_name"], p, p["_ns"], cluster)
                emit_event(store, cluster, p["_ns"], "Pod", p["_name"], "Warning", "Evicted",
                           "The node was low on resource: ephemeral-storage.")
        alloc = node_requests(store, cluster)
        for kind in WORKLOADS:
            for wl in store.list(kind, None, cluster):
                _reconcile_workload(store, cluster, wl, nodes, alloc)
        side_effects(store, cluster)
    prune_events(store, cluster)


def _reconcile_workload(store, cluster, wl, nodes, alloc):
    ns, name, kind = wl["_ns"], wl["_name"], wl["kind"]
    desired_hpa = hpa_desired(store, cluster, wl)
    if desired_hpa is not None and desired_hpa != wl["spec"]["replicas"]:
        emit_event(store, cluster, ns, "HorizontalPodAutoscaler", name, "Normal", "SuccessfulRescale",
                   f"New size: {desired_hpa}; reason: cpu resource utilization (percentage of request) above target")
        wl["spec"]["replicas"] = desired_hpa
    replicas = int(wl["spec"].get("replicas", 1))
    thash = template_hash(wl)
    d = diagnose(store, cluster, wl)
    pods = [p for p in owned_pods(store, cluster, ns, kind, name) if not p["x-sim"].get("evicted")]
    current = [p for p in pods if p["x-sim"]["hash"] == thash]
    old = [p for p in pods if p["x-sim"]["hash"] != thash]
    healthy_new = d["state"] == "running" and d["ready"]
    mem_req = mem_to_mi(main_container(wl).get("resources", {}).get("requests", {}).get("memory")) or 0
    paused = wl["spec"].get("paused")

    def create(pname):
        pod = make_pod(wl, pname, ns, thash, cluster)
        node, why = schedule(store, cluster, mem_req, nodes, alloc)
        if node:
            alloc[node] = alloc.get(node, 0) + mem_req
            nd = next(n for n in nodes if n["metadata"]["name"] == node)
            pod["x-sim"]["hostIP"] = nd["status"]["addresses"][0]["address"]
            emit_event(store, cluster, ns, "Pod", pname, "Normal", "Scheduled", f"Successfully assigned {ns}/{pname} to {node}")
            for et, reason, msg in d.get("events", []) or [("Normal", "Pulled", f'Container image "{main_container(wl)["image"]}" already present on machine'),
                                                           ("Normal", "Created", f"Created container {main_container(wl)['name']}"),
                                                           ("Normal", "Started", f"Started container {main_container(wl)['name']}")]:
                emit_event(store, cluster, ns, "Pod", pname, et, reason, msg)
            if d.get("last") == "OOMKilled":
                emit_event(store, cluster, ns, "Pod", pname, "Warning", "OOMKilling",
                           f"Memory cgroup out of memory: Killed process (container {main_container(wl)['name']}) total-vm, limit {int(d['oom']['limit'])}Mi")
        else:
            emit_event(store, cluster, ns, "Pod", pname, "Warning", "FailedScheduling", why)
        apply_diag(pod, d, node, why)
        if node and not d["ready"] and d["state"] == "running":
            for et, reason, msg in d.get("events", []):
                emit_event(store, cluster, ns, "Pod", pname, et, reason, msg)
        store.put("Pod", pname, pod, ns, cluster)
        return pod

    if kind == "Deployment":
        if paused:
            current, old = pods, []
        rollout_stuck = bool(old) and not healthy_new and any(pod_is_ready(p) for p in old)
        if rollout_stuck:
            # RollingUpdate: se mantienen los pods viejos y se crea 1 pod nuevo (surge) que falla
            keep_old = old[:replicas]
            for p in old[replicas:]:
                store.delete("Pod", p["_name"], ns, cluster)
            while len(current) > 1:
                store.delete("Pod", current.pop()["_name"], ns, cluster)
            if not current:
                create(f"{name}-{thash}-{rand_suffix()}")
            wl["x-sim"]["rollout_stuck"] = True
        else:
            for p in old:
                store.delete("Pod", p["_name"], ns, cluster)
                emit_event(store, cluster, ns, "Pod", p["_name"], "Normal", "Killing", f"Stopping container {main_container(wl)['name']}")
            while len(current) > replicas:
                p = current.pop()
                store.delete("Pod", p["_name"], ns, cluster)
                emit_event(store, cluster, ns, "Deployment", name, "Normal", "ScalingReplicaSet",
                           f"Scaled down replica set {name}-{thash} to {replicas}")
            created = 0
            while len(current) < replicas:
                current.append(create(f"{name}-{thash}-{rand_suffix()}"))
                created += 1
            if created:
                emit_event(store, cluster, ns, "Deployment", name, "Normal", "ScalingReplicaSet",
                           f"Scaled up replica set {name}-{thash} to {replicas}")
            wl["x-sim"]["rollout_stuck"] = False
    else:  # StatefulSet: nombres ordinales, actualización in-place
        by_name = {p["_name"]: p for p in pods}
        for i in range(replicas):
            pname = f"{name}-{i}"
            p = by_name.pop(pname, None)
            if p is None or p["x-sim"]["hash"] != thash:
                if p:
                    store.delete("Pod", pname, ns, cluster)
                create(pname)
        for pname in by_name:
            store.delete("Pod", pname, ns, cluster)

    # refrescar estado de pods actuales (dependencias pueden haber cambiado)
    for p in owned_pods(store, cluster, ns, kind, name):
        if p["x-sim"].get("evicted"):
            continue
        if p["x-sim"]["hash"] == thash:
            node = p["spec"].get("nodeName")
            if not node:
                node, why = schedule(store, cluster, mem_req, nodes, alloc)
                if node:
                    alloc[node] = alloc.get(node, 0) + mem_req
                    emit_event(store, cluster, ns, "Pod", p["_name"], "Normal", "Scheduled", f"Successfully assigned {ns}/{p['_name']} to {node}")
                apply_diag(p, d, node, why)
            else:
                apply_diag(p, d, node)
        else:
            # pod viejo durante rollout atascado: sigue sano salvo dependencias
            pass
        store.put("Pod", p["_name"], p, ns, cluster)

    # status del workload
    pods = [p for p in owned_pods(store, cluster, ns, kind, name) if not p["x-sim"].get("evicted")]
    ready = sum(1 for p in pods if pod_is_ready(p))
    updated = sum(1 for p in pods if p["x-sim"]["hash"] == thash)
    st = {"observedGeneration": 1, "replicas": len(pods), "readyReplicas": ready, "updatedReplicas": updated,
          "availableReplicas": ready, "unavailableReplicas": max(0, replicas - ready)}
    if kind == "StatefulSet":
        st["currentReplicas"] = updated
    conds = [{"type": "Available", "status": "True" if ready >= max(1, replicas - max(1, replicas // 4)) or replicas == 0 else "False",
              "reason": "MinimumReplicasAvailable" if ready else "MinimumReplicasUnavailable"}]
    if kind == "Deployment":
        conds.append({"type": "Progressing", "status": "True" if not wl["x-sim"].get("rollout_stuck") else "False",
                      "reason": "NewReplicaSetAvailable" if not wl["x-sim"].get("rollout_stuck") else "ProgressDeadlineExceeded",
                      "message": f'ReplicaSet "{name}-{thash}" has successfully progressed.' if not wl["x-sim"].get("rollout_stuck")
                      else f'ReplicaSet "{name}-{thash}" has timed out progressing.'})
    st["conditions"] = conds
    wl["status"] = st
    store.put(kind, name, wl, ns, cluster)


def side_effects(store, cluster):
    """Efectos sobre datastores derivados del estado de los pods."""
    prov, env = cluster_provider(cluster), cluster_env(cluster)
    if prov == "aks":
        my = store.get("mysql.server", "mysql", "data", cluster)
        if my:
            php = store.get("Deployment", "php-api", "backend", cluster)
            ready = php["status"].get("readyReplicas", 0) if php else 0
            pool = my.get("pool_per_pod", 10)
            my["threads_connected"] = min(my["variables"]["max_connections"],
                                          2 + ready * pool + len([p for p in my["processlist"] if p.get("leaked")]))
            store.put("mysql.server", "mysql", my, "data", cluster)
        rd = store.get("redis.server", "redis", "data", cluster)
        if rd:
            if rd["config"]["maxmemory-policy"] != "noeviction" and rd["config"]["maxmemory"] and rd["used_memory"] > rd["config"]["maxmemory"]:
                excess = rd["used_memory"] - int(rd["config"]["maxmemory"] * 0.9)
                rd["stats"]["evicted_keys"] += max(1, excess // 2048)
                rd["used_memory"] = int(rd["config"]["maxmemory"] * 0.9)
                store.put("redis.server", "redis", rd, "data", cluster)
    if prov == "gke":
        rq = store.get("rabbitmq.server", "rabbitmq", "data", cluster)
        if rq:
            orders = store.get("Deployment", "go-orders", "microservices", cluster)
            ready = orders["status"].get("readyReplicas", 0) if orders else 0
            pay = store.get("Deployment", "go-payments", "microservices", cluster)
            pready = pay["status"].get("readyReplicas", 0) if pay else 0
            for q in rq["vhosts"]["/"]["queues"].values():
                consumer = q.get("consumer_app")
                if consumer == "go-orders":
                    q["consumers"] = ready * 2
                elif consumer == "go-payments":
                    q["consumers"] = pready * 2
                if q.get("consumer_app"):
                    if q["consumers"] == 0:
                        q["messages"] = q.get("messages", 0) + random.randint(800, 1600)
                    else:
                        q["messages"] = random.randint(0, 12)
            store.put("rabbitmq.server", "rabbitmq", rq, "data", cluster)


# ------------------------------------------------------------------ render
def render(obj, kind=None):
    """Objeto tal y como lo devolvería la API (sin x-sim, con contadores dinámicos)."""
    o = copy.deepcopy({k: v for k, v in obj.items() if k not in ("x-sim", "_name", "_ns", "_util")})
    k = obj.get("kind", kind)
    if k == "Pod":
        for i, cs in enumerate(o.get("status", {}).get("containerStatuses", [])):
            if i == 0:
                cs["restartCount"] = pod_restarts(obj)
        if obj.get("x-sim", {}).get("hostIP"):
            o["status"]["hostIP"] = obj["x-sim"]["hostIP"]
    return o


def pod_display_status(p):
    st = p.get("status", {})
    if p.get("metadata", {}).get("deletionTimestamp"):
        return "Terminating"
    if st.get("phase") == "Failed":
        return st.get("reason", "Failed")
    if st.get("phase") == "Succeeded":
        return "Completed"
    css = st.get("containerStatuses", [])
    for cs in css:
        w = cs.get("state", {}).get("waiting")
        if w:
            return w.get("reason", "Waiting")
    if st.get("phase") == "Pending":
        return "Pending"
    return st.get("phase", "Unknown")


def pod_ready_str(p):
    css = p.get("status", {}).get("containerStatuses", [])
    total = len(p["spec"].get("containers", []))
    return f"{sum(1 for cs in css if cs.get('ready'))}/{total}"


# ------------------------------------------------------------------ métricas de carga
def workload_load(store, cluster, wl):
    xs = wl.get("x-sim", {})
    ready = wl.get("status", {}).get("readyReplicas", 0)
    rps = xs.get("rps", 0)
    cap = xs.get("capacity_rps", 100)
    if rps == 0:
        return {"rps": 0, "p95": 0.05, "error_rate": 0.0, "load": 0.0, "ready": ready}
    if ready == 0:
        return {"rps": rps, "p95": 30.0, "error_rate": 1.0, "load": 99, "ready": 0}
    load = rps / (ready * cap)
    base = xs.get("base_latency", 0.12)
    p95 = base * (1 if load < 0.8 else 1 + (load - 0.8) * 12)
    err = 0.002 + (max(0, load - 1.2) * 0.2)
    d = (wl.get("x-sim") or {}).get("diag") or {}
    deg = app_degradation(store, cluster, wl)
    if deg:
        err = max(err, 0.35)
    return {"rps": rps, "p95": round(p95, 3), "error_rate": round(min(err, 1.0), 4), "load": round(load, 2), "ready": ready}


def pod_usage(store, cluster, pod):
    """(cpu_m, mem_mi) instantáneos de un pod."""
    if pod["status"].get("phase") != "Running":
        return 0, 0
    wl = store.get(pod["x-sim"]["workload_kind"], pod["x-sim"]["workload"], pod["metadata"]["namespace"], cluster)
    if not wl:
        return 5, 20
    xs = wl.get("x-sim", {})
    ready = max(1, wl.get("status", {}).get("readyReplicas", 1))
    cpu = xs.get("idle_cpu_m", 15)
    if xs.get("rps"):
        cpu += xs.get("cpu_at_capacity_m", 400) * xs["rps"] / (ready * xs.get("capacity_rps", 100))
    mem = xs.get("memory_mi", 64)
    lim = mem_to_mi(main_container(wl).get("resources", {}).get("limits", {}).get("memory"))
    if lim and mem > lim:
        mem = lim * 0.97
    jitter = random.uniform(0.95, 1.05)
    return int(cpu * jitter), int(mem * jitter)


def to_json(obj):
    return json.dumps(obj, indent=4, ensure_ascii=False)
