"""Aplicar manifiestos (kubectl apply/create/replace) con validaciones tipo API server."""
import copy
import json

from . import k8s
from .k8s import meta, resolve_kind
from .util import Fail, now_iso, mem_to_mi, cpu_to_m, b64e

API_VERSIONS = {
    "Pod": ["v1"], "Service": ["v1"], "ConfigMap": ["v1"], "Secret": ["v1"], "Namespace": ["v1"],
    "PersistentVolumeClaim": ["v1"], "Deployment": ["apps/v1"], "StatefulSet": ["apps/v1"],
    "HorizontalPodAutoscaler": ["autoscaling/v2", "autoscaling/v1"], "Ingress": ["networking.k8s.io/v1"],
    "CronJob": ["batch/v1"], "Job": ["batch/v1"],
}


def default_xsim(name):
    from .seed import APP_PROFILES
    return copy.deepcopy(APP_PROFILES.get(name, {"lang": "generic", "memory_mi": 48, "idle_cpu_m": 5}))


def validate(obj, src="STDIN"):
    kind = obj.get("kind")
    if not kind:
        raise Fail(f'error: error validating "{src}": error validating data: kind not set; if you choose to ignore these errors, turn validation off with --validate=false')
    if not obj.get("apiVersion"):
        raise Fail(f'error: error validating "{src}": error validating data: apiVersion not set')
    if kind not in API_VERSIONS:
        raise Fail(f'error: resource mapping not found for name: "{obj.get("metadata", {}).get("name")}" namespace: "" from "{src}": '
                   f'no matches for kind "{kind}" in version "{obj["apiVersion"]}"\nensure CRDs are installed first')
    if obj["apiVersion"] not in API_VERSIONS[kind]:
        raise Fail(f'error: resource mapping not found for name: "{obj.get("metadata", {}).get("name")}" from "{src}": '
                   f'no matches for kind "{kind}" in version "{obj["apiVersion"]}" (usa {API_VERSIONS[kind][0]})')
    md = obj.get("metadata") or {}
    if not md.get("name"):
        raise Fail(f'error: error when retrieving current configuration of:\nResource: "{kind}", Name: "", from "{src}": resource name may not be empty')
    import re
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9.]*[a-z0-9])?", md["name"]) or len(md["name"]) > 253:
        raise Fail(f'The {kind} "{md["name"]}" is invalid: metadata.name: Invalid value: "{md["name"]}": a lowercase RFC 1123 subdomain must consist of lower case alphanumeric characters, \'-\' or \'.\'')
    spec = obj.get("spec") or {}
    if kind in ("Deployment", "StatefulSet"):
        sel = (spec.get("selector") or {}).get("matchLabels")
        tl = ((spec.get("template") or {}).get("metadata") or {}).get("labels") or {}
        if not sel:
            raise Fail(f'The {kind} "{md["name"]}" is invalid: spec.selector: Required value')
        if not k8s.labels_match(tl, sel):
            raise Fail(f'The {kind} "{md["name"]}" is invalid: spec.template.metadata.labels: Invalid value: {json.dumps(tl)}: `selector` does not match template `labels`')
        ctrs = ((spec.get("template") or {}).get("spec") or {}).get("containers") or []
        if not ctrs:
            raise Fail(f'The {kind} "{md["name"]}" is invalid: spec.template.spec.containers: Required value')
        for i, ctr in enumerate(ctrs):
            _validate_container(kind, md["name"], i, ctr, "spec.template.spec")
        r = spec.get("replicas", 1)
        if not isinstance(r, int) or r < 0:
            raise Fail(f'The {kind} "{md["name"]}" is invalid: spec.replicas: Invalid value: {r}: must be greater than or equal to 0')
    if kind == "Pod":
        ctrs = spec.get("containers") or []
        if not ctrs:
            raise Fail(f'The Pod "{md["name"]}" is invalid: spec.containers: Required value')
        for i, ctr in enumerate(ctrs):
            _validate_container(kind, md["name"], i, ctr, "spec")
    if kind == "Service":
        if not spec.get("ports"):
            raise Fail(f'The Service "{md["name"]}" is invalid: spec.ports: Required value')
        for p in spec["ports"]:
            if not isinstance(p.get("port"), int) or not 0 < p["port"] < 65536:
                raise Fail(f'The Service "{md["name"]}" is invalid: spec.ports[0].port: Invalid value: {p.get("port")}: must be between 1 and 65535, inclusive')
    if kind == "HorizontalPodAutoscaler":
        if not spec.get("scaleTargetRef", {}).get("name"):
            raise Fail(f'The HorizontalPodAutoscaler "{md["name"]}" is invalid: spec.scaleTargetRef.name: Required value')
        if not spec.get("maxReplicas"):
            raise Fail(f'The HorizontalPodAutoscaler "{md["name"]}" is invalid: spec.maxReplicas: Required value')
        if spec.get("minReplicas", 1) > spec["maxReplicas"]:
            raise Fail(f'The HorizontalPodAutoscaler "{md["name"]}" is invalid: spec.minReplicas: Invalid value: must be less than or equal to maxReplicas')
    if kind == "ConfigMap":
        for k_, v in (obj.get("data") or {}).items():
            if not isinstance(v, str):
                raise Fail(f'error: unable to decode "{src}": json: cannot unmarshal {type(v).__name__} into Go struct field ConfigMap.data of type string (clave {k_}: pon el valor entre comillas)')
    if kind == "Secret":
        import base64
        import binascii
        for k_, v in (obj.get("data") or {}).items():
            try:
                base64.b64decode(str(v), validate=True)
            except (binascii.Error, ValueError):
                raise Fail(f'Error from server (BadRequest): error when creating "{src}": Secret in version "v1" cannot be handled as a Secret: illegal base64 data at input byte 0 (clave {k_}; usa stringData para texto plano)')


def _validate_container(kind, name, i, ctr, path):
    if not ctr.get("name"):
        raise Fail(f'The {kind} "{name}" is invalid: {path}.containers[{i}].name: Required value')
    if not ctr.get("image"):
        raise Fail(f'The {kind} "{name}" is invalid: {path}.containers[{i}].image: Required value')
    res = ctr.get("resources") or {}
    for sect in ("requests", "limits"):
        for rk, rv in (res.get(sect) or {}).items():
            try:
                (mem_to_mi if rk == "memory" else cpu_to_m)(rv)
            except Fail:
                raise Fail(f'The {kind} "{name}" is invalid: {path}.containers[{i}].resources.{sect}[{rk}]: Invalid value: "{rv}": '
                           f"quantities must match the regular expression '^([+-]?[0-9.]+)([eEinumkKMGTP]*[-+]?[0-9]*)$'")
    req, lim = res.get("requests") or {}, res.get("limits") or {}
    if req.get("memory") and lim.get("memory") and mem_to_mi(req["memory"]) > mem_to_mi(lim["memory"]):
        raise Fail(f'The {kind} "{name}" is invalid: {path}.containers[{i}].resources.requests: Invalid value: "{req["memory"]}": must be less than or equal to memory limit of {lim["memory"]}')
    if req.get("cpu") and lim.get("cpu") and cpu_to_m(req["cpu"]) > cpu_to_m(lim["cpu"]):
        raise Fail(f'The {kind} "{name}" is invalid: {path}.containers[{i}].resources.requests: Invalid value: "{req["cpu"]}": must be less than or equal to cpu limit of {lim["cpu"]}')


def normalize(obj):
    """Completa campos por defecto para comparar/almacenar."""
    o = copy.deepcopy(obj)
    o.setdefault("metadata", {})
    o["metadata"].setdefault("labels", {})
    o["metadata"].setdefault("annotations", {})
    kind = o["kind"]
    if kind in ("Deployment", "StatefulSet"):
        o["spec"].setdefault("replicas", 1)
        for ctr in o["spec"]["template"]["spec"]["containers"]:
            ctr.setdefault("env", [])
            ctr.setdefault("resources", {})
            ctr["resources"].setdefault("requests", {})
            ctr["resources"].setdefault("limits", {})
        if kind == "Deployment":
            o["spec"].setdefault("strategy", {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": "25%", "maxUnavailable": "25%"}})
    if kind == "Secret":
        o.setdefault("type", "Opaque")
        data = dict(o.get("data") or {})
        for k_, v in (o.pop("stringData", None) or {}).items():
            data[k_] = b64e(str(v))
        o["data"] = data
    if kind == "ConfigMap":
        o["data"] = {k_: str(v) for k_, v in (o.get("data") or {}).items()}
    if kind == "Service":
        o["spec"].setdefault("type", "ClusterIP")
        for p in o["spec"]["ports"]:
            p.setdefault("protocol", "TCP")
            p.setdefault("targetPort", p["port"])
    return o


def comparable(o):
    keys = ("spec", "data", "type")
    return json.dumps({"labels": o.get("metadata", {}).get("labels", {}),
                       **{k: o.get(k) for k in keys}}, sort_keys=True)


def apply_object(store, cluster, obj, default_ns, src="STDIN", mode="apply", dry_run=None, record=None):
    """mode: apply | create | replace. Devuelve la línea de salida de kubectl."""
    validate(obj, src)
    obj = normalize(obj)
    kind = obj["kind"]
    _, namespaced, api, plural = resolve_kind(kind)
    name = obj["metadata"]["name"]
    ns = (obj["metadata"].get("namespace") or default_ns) if namespaced else ""
    group = api.split("/")[0] if "/" in api else ""
    ref = f"{kind.lower()}{'.' + group if group else ''}/{name}"
    if namespaced:
        if not store.get("Namespace", ns, "", cluster):
            raise Fail(f'Error from server (NotFound): error when creating "{src}": namespaces "{ns}" not found')
        obj["metadata"]["namespace"] = ns
    existing = store.get(kind, name, ns, cluster)
    if mode == "create" and existing:
        raise Fail(f'Error from server (AlreadyExists): error when creating "{src}": {plural}{"." + group if group else ""} "{name}" already exists')
    if mode == "replace" and not existing:
        raise Fail(f'Error from server (NotFound): error when replacing "{src}": {plural} "{name}" not found')
    suffix = " (dry run)" if dry_run == "client" else " (server dry run)" if dry_run == "server" else ""
    if existing:
        if comparable(normalize(_strip(existing))) == comparable(obj):
            return f"{ref} unchanged{suffix}"
        if dry_run:
            return f"{ref} configured{suffix}"
        new = copy.deepcopy(existing)
        new["metadata"]["labels"] = obj["metadata"].get("labels", {})
        ann = dict(existing["metadata"].get("annotations", {}))
        ann.update(obj["metadata"].get("annotations", {}))
        new["metadata"]["annotations"] = ann
        for key in ("spec", "data", "type"):
            if key in obj:
                new[key] = obj[key]
        if kind == "Deployment" and existing["spec"].get("template") != obj["spec"].get("template"):
            bump_revision(new, record or f"kubectl apply ({src})")
        store.put(kind, name, new, ns, cluster)
        store.audit(cluster, "apply", f"{kind}/{ns}/{name}", src)
        return f"{ref} configured"
    if dry_run:
        return f"{ref} created{suffix}"
    new = copy.deepcopy(obj)
    md = meta(name, ns or None, obj["metadata"].get("labels"), annotations=obj["metadata"].get("annotations"))
    new["metadata"] = md
    if kind in k8s.WORKLOADS:
        new["status"] = {}
        new["x-sim"] = default_xsim(name)
        if kind == "Deployment":
            new["metadata"]["annotations"]["deployment.kubernetes.io/revision"] = "1"
            new["x-sim"]["revisions"] = [{"revision": 1, "template": copy.deepcopy(new["spec"]["template"]),
                                          "change_cause": record or "<none>"}]
    if kind == "Pod":
        new["status"] = {"phase": "Pending"}
        new["x-sim"] = {"workload_kind": "Pod", "workload": name, "hash": "standalone", "restarts_base": 0}
    if kind == "Namespace":
        new["status"] = {"phase": "Active"}
    if kind == "Job":
        new["status"] = {"succeeded": 1, "startTime": now_iso(), "completionTime": now_iso()}
    store.put(kind, name, new, ns, cluster)
    if kind == "Pod":
        run_standalone_pod(store, cluster, ns, name)
    store.audit(cluster, "create", f"{kind}/{ns}/{name}", src)
    return f"{ref} created"


def _strip(o):
    return {k: v for k, v in o.items() if k not in ("x-sim", "status", "_name", "_ns")}


def bump_revision(wl, cause):
    xs = wl.setdefault("x-sim", {})
    revs = xs.setdefault("revisions", [])
    # si la plantilla coincide con una revisión anterior, esa revisión "se reutiliza"
    for r in revs:
        if r["template"] == wl["spec"]["template"]:
            revs.remove(r)
            break
    nrev = (max([r["revision"] for r in revs]) if revs else 0) + 1
    revs.append({"revision": nrev, "template": copy.deepcopy(wl["spec"]["template"]), "change_cause": cause})
    xs["revisions"] = revs[-10:]
    wl["metadata"].setdefault("annotations", {})["deployment.kubernetes.io/revision"] = str(nrev)


def run_standalone_pod(store, cluster, ns, name):
    """Pods sueltos (kubectl run / apply Pod): se planifican y arrancan si la imagen existe."""
    pod = store.get("Pod", name, ns, cluster)
    nodes = store.list("Node", "", cluster)
    ctr = pod["spec"]["containers"][0]
    mem_req = mem_to_mi(ctr.get("resources", {}).get("requests", {}).get("memory")) or 0
    node, why = k8s.schedule(store, cluster, mem_req, nodes, k8s.node_requests(store, cluster))
    import random
    pod["status"]["podIP"] = f"10.244.{random.randint(0, 3)}.{random.randint(2, 250)}"
    pod["metadata"].setdefault("labels", {}).setdefault("run", name)
    if not k8s.image_exists(store, ctr["image"]):
        d = {"state": "waiting", "ready": False, "reason": "ImagePullBackOff", "message": f'Back-off pulling image "{ctr["image"]}"',
             "logs": [], "exit_code": None, "last": None}
    else:
        d = {"state": "running", "ready": True, "reason": "", "message": "", "logs": [], "exit_code": None, "last": None}
    if node:
        nd = next(n for n in nodes if n["metadata"]["name"] == node)
        pod["x-sim"]["hostIP"] = nd["status"]["addresses"][0]["address"]
        k8s.emit_event(store, cluster, ns, "Pod", name, "Normal", "Scheduled", f"Successfully assigned {ns}/{name} to {node}")
    k8s.apply_diag(pod, d, node, why)
    store.put("Pod", name, pod, ns, cluster)
