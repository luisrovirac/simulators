"""GitOps, secretos y seguridad de plataforma.

argocd (GitOps real sobre el remoto de ~/repos/platform-k8s), vault (KV v2, políticas, auth kubernetes/userpass,
transit), External Secrets (CRDs ExternalSecret/SecretStore sincronizados desde Vault), kubeseal (SealedSecrets
cifrados por clúster), velero (backup/restore/schedules reales del estado del clúster), istioctl y linkerd
(instalación, inyección de sidecars, analyze/check), trivy (image/fs/config/k8s), cosign y kube-bench.
"""
import base64
import copy
import fnmatch
import hashlib
import json
import posixpath
import random
import re
import shlex

import yaml

from . import command
from . import _platform as P
from .. import k8s, k8s_apply, kustomize as kz, gitsim
from ..db import Store
from ..k8s import meta, container, workload
from ..util import Fail, Result, parse_flags, table, age, ago_iso, now_iso, seconds_since, sha, short_hash, rand_suffix, b64e, b64d, parse_ts
from ..vfs import VFS
from .linux import join

P.install()
A = "GitOps y secretos"
ASEC = "Seguridad de contenedores"

P.add_images({
    "quay.io/argoproj/argocd": ["v2.11.3", "v2.10.9"], "ghcr.io/external-secrets/external-secrets": ["v0.9.19"],
    "docker.io/bitnami/sealed-secrets-controller": ["0.26.3"], "bitnami/sealed-secrets-controller": ["0.26.3"],
    "velero/velero": ["v1.13.2", "v1.14.0"], "docker.io/istio/pilot": ["1.22.1", "1.21.3"], "docker.io/istio/proxyv2": ["1.22.1", "1.21.3"],
    "istio/pilot": ["1.22.1"], "istio/proxyv2": ["1.22.1"],
    "cr.l5d.io/linkerd/controller": ["stable-2.14.10"], "cr.l5d.io/linkerd/proxy": ["stable-2.14.10"], "cr.l5d.io/linkerd/metrics-api": ["stable-2.14.10"],
    "cr.l5d.io/linkerd/web": ["stable-2.14.10"], "cr.l5d.io/linkerd/tap": ["stable-2.14.10"], "prom/prometheus:v2.48.1": [],
    "hashicorp/vault": ["1.16.2"], "aquasec/kube-bench": ["v0.7.3"],
})
ARGO_HOST = "argocd.tienda.example.com"
ARGO_CLUSTER = "aks-dev"
VAULT_ADDR = "https://vault.tienda.internal:8200"


def _wl(store, cluster, name, ns, image, port=None, replicas=1, mem="128Mi"):
    w = workload("Deployment", name, ns, replicas, [container(name, image, port, requests={"cpu": "50m", "memory": mem})],
                 xsim={"lang": "generic", "memory_mi": 60, "idle_cpu_m": 5})
    store.put("Deployment", name, w, ns, cluster)


def _ns(store, cluster, ns, labels=None):
    if not store.get("Namespace", ns, "", cluster):
        store.put("Namespace", ns, {"apiVersion": "v1", "kind": "Namespace", "metadata": meta(ns, None, {"kubernetes.io/metadata.name": ns, **(labels or {})}),
                                    "status": {"phase": "Active"}}, "", cluster)


def _clusters(store):
    return [c_["_name"] for c_ in store.list("Cluster")]


# ====================================================================== kinds
def _app_cols(o, wide):
    st = o.get("status", {})
    return (["NAME", "SYNC STATUS", "HEALTH STATUS"], [o["metadata"]["name"], st.get("sync", {}).get("status", "Unknown"), st.get("health", {}).get("status", "Unknown")])


def _es_cols(o, wide):
    sp = o.get("spec", {})
    return (["NAME", "STORE", "REFRESH INTERVAL", "STATUS", "READY"],
            [o["metadata"]["name"], sp.get("secretStoreRef", {}).get("name", ""), sp.get("refreshInterval", "1h"),
             next((c_.get("reason", "") for c_ in o.get("status", {}).get("conditions", []) if c_["type"] == "Ready"), ""), P.cond(o, "Ready") or "False"])


def _ss_cols(o, wide):
    return (["NAME", "AGE", "STATUS", "CAPABILITIES", "READY"],
            [o["metadata"]["name"], age(o["metadata"].get("creationTimestamp")), next((c_.get("reason", "") for c_ in o.get("status", {}).get("conditions", []) if c_["type"] == "Ready"), ""),
             o.get("status", {}).get("capabilities", "ReadWrite"), P.cond(o, "Ready") or "False"])


def _sealed_cols(o, wide):
    return (["NAME", "STATUS", "SYNCED", "AGE"], [o["metadata"]["name"], next((c_.get("message", "") for c_ in o.get("status", {}).get("conditions", []) if c_["type"] == "Synced" and c_["status"] == "False"), ""),
                                                  P.cond(o, "Synced") or "", age(o["metadata"].get("creationTimestamp"))])


def _backup_cols(o, wide):
    st = o.get("status", {})
    return (["NAME", "AGE"] if False else ["NAME", "STATUS", "ERRORS", "WARNINGS", "CREATED", "EXPIRES", "STORAGE LOCATION", "SELECTOR"],
            [o["metadata"]["name"], st.get("phase", "New"), st.get("errors", 0), st.get("warnings", 0), o["metadata"].get("creationTimestamp", ""),
             _expires(o), o.get("spec", {}).get("storageLocation", "default"), "<none>"])


def _generic_age(o, wide):
    return (["NAME", "AGE"], [o["metadata"]["name"], age(o["metadata"].get("creationTimestamp"))])


R = P.register_kind
R("Application", True, "argoproj.io/v1alpha1", "applications", "application", "app", "apps.argoproj.io", columns=_app_cols)
R("AppProject", True, "argoproj.io/v1alpha1", "appprojects", "appproject", "appproj", columns=_generic_age)
R("ExternalSecret", True, "external-secrets.io/v1beta1", "externalsecrets", "externalsecret", "es", columns=_es_cols)
R("SecretStore", True, "external-secrets.io/v1beta1", "secretstores", "secretstore", "ss", columns=_ss_cols)
R("ClusterSecretStore", False, "external-secrets.io/v1beta1", "clustersecretstores", "clustersecretstore", "css", columns=_ss_cols)
R("SealedSecret", True, "bitnami.com/v1alpha1", "sealedsecrets", "sealedsecret", columns=_sealed_cols)
R("Backup", True, "velero.io/v1", "backups", "backup", columns=_backup_cols)
R("Restore", True, "velero.io/v1", "restores", "restore", columns=_generic_age)
R("Schedule", True, "velero.io/v1", "schedules", "schedule", columns=_generic_age)
R("BackupStorageLocation", True, "velero.io/v1", "backupstoragelocations", "backupstoragelocation", "bsl", columns=_generic_age)
R("VirtualService", True, "networking.istio.io/v1beta1", "virtualservices", "virtualservice", "vs", versions=["networking.istio.io/v1beta1", "networking.istio.io/v1"])
R("DestinationRule", True, "networking.istio.io/v1beta1", "destinationrules", "destinationrule", "dr", versions=["networking.istio.io/v1beta1", "networking.istio.io/v1"])
R("Gateway", True, "networking.istio.io/v1beta1", "gateways", "gateway", "gw", versions=["networking.istio.io/v1beta1", "networking.istio.io/v1"])
R("PeerAuthentication", True, "security.istio.io/v1beta1", "peerauthentications", "peerauthentication", "pa", versions=["security.istio.io/v1beta1", "security.istio.io/v1"])
R("AuthorizationPolicy", True, "security.istio.io/v1beta1", "authorizationpolicies", "authorizationpolicy", versions=["security.istio.io/v1beta1", "security.istio.io/v1"])
R("CustomResourceDefinition", False, "apiextensions.k8s.io/v1", "customresourcedefinitions", "customresourcedefinition", "crd", "crds")
R("ServerAuthorization", True, "policy.linkerd.io/v1beta1", "serverauthorizations", "serverauthorization", "saz")

ISTIO_KINDS = {"VirtualService", "DestinationRule", "Gateway", "PeerAuthentication", "AuthorizationPolicy"}


def _has_deploy(store, cluster, name, ns=None):
    if ns:
        return store.get("Deployment", name, ns, cluster) is not None
    return any(d["_name"] == name for d in store.list("Deployment", None, cluster))


def _gate(store, cluster, kind):
    if kind in ("Application", "AppProject") and cluster != ARGO_CLUSTER:
        return f"Argo CD está instalado en {ARGO_CLUSTER} (namespace argocd)"
    if kind in ("ExternalSecret", "SecretStore", "ClusterSecretStore") and not (_has_deploy(store, cluster, "external-secrets") or _ocp_csv(store, cluster, "external-secrets-operator")):
        return "External Secrets Operator no instalado en este clúster (helm install external-secrets ... o el operador de OLM en OpenShift)"
    if kind == "SealedSecret" and not _has_deploy(store, cluster, "sealed-secrets-controller", "kube-system"):
        return "sealed-secrets-controller no instalado en este clúster"
    if kind in ("Backup", "Restore", "Schedule", "BackupStorageLocation") and not _has_deploy(store, cluster, "velero", "velero"):
        return "Velero no instalado en este clúster"
    if kind in ISTIO_KINDS and not (_has_deploy(store, cluster, "istiod", "istio-system") or (cluster.startswith("ocp") and store.get("ServiceMeshControlPlane", "basic", "istio-system", cluster))):
        return "Istio no instalado (istioctl install)"
    if kind == "ServerAuthorization" and not store.get("CustomResourceDefinition", "serverauthorizations.policy.linkerd.io", "", cluster):
        return "CRDs de Linkerd no instalados (linkerd install --crds | kubectl apply -f -)"
    return None


def _ocp_csv(store, cluster, pkg):
    return cluster.startswith("ocp") and any(c_["_name"].startswith(pkg + ".v") and c_.get("status", {}).get("phase") == "Succeeded"
                                             for c_ in store.list("ClusterServiceVersion", None, cluster))


P.CRD_GATES.append(_gate)


# ====================================================================== siembra
@P.world_extra
def _ensure_platops(conn, uid, username):
    store = Store(conn, uid)
    marker = store.get("platform.extras", "platops") or {}
    if marker.get("v", 0) >= 1:
        return
    clusters = _clusters(store)
    # Argo CD en aks-dev
    if ARGO_CLUSTER in clusters and not store.get("Namespace", "argocd", "", ARGO_CLUSTER):
        _ns(store, ARGO_CLUSTER, "argocd")
        for n in ("argocd-server", "argocd-repo-server", "argocd-applicationset-controller", "argocd-redis"):
            _wl(store, ARGO_CLUSTER, n, "argocd", "redis:7.2-alpine" if n == "argocd-redis" else "quay.io/argoproj/argocd:v2.11.3", 8080)
        store.put("StatefulSet", "argocd-application-controller", workload("StatefulSet", "argocd-application-controller", "argocd", 1,
                  [container("argocd-application-controller", "quay.io/argoproj/argocd:v2.11.3", 8082, requests={"cpu": "100m", "memory": "256Mi"})],
                  xsim={"lang": "generic", "memory_mi": 200, "idle_cpu_m": 20}), "argocd", ARGO_CLUSTER)
        _r = random.Random(uid * 4049)
        pw = "".join(_r.choice("abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(16))
        store.put("Secret", "argocd-initial-admin-secret", {"apiVersion": "v1", "kind": "Secret", "metadata": meta("argocd-initial-admin-secret", "argocd"),
                                                            "type": "Opaque", "data": {"password": b64e(pw)}}, "argocd", ARGO_CLUSTER)
        store.put("AppProject", "default", {"apiVersion": "argoproj.io/v1alpha1", "kind": "AppProject", "metadata": meta("default", "argocd"),
                                            "spec": {"sourceRepos": ["*"], "destinations": [{"namespace": "*", "server": "*"}], "clusterResourceWhitelist": [{"group": "*", "kind": "*"}]}},
                  "argocd", ARGO_CLUSTER)
    # External Secrets y Sealed Secrets en los clústeres de dev
    for cl in ("aks-dev", "gke-dev"):
        if cl in clusters:
            _ns(store, cl, "external-secrets")
            _wl(store, cl, "external-secrets", "external-secrets", "ghcr.io/external-secrets/external-secrets:v0.9.19", 8080)
            store.put("ServiceAccount", "external-secrets", {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta("external-secrets", "external-secrets")}, "external-secrets", cl)
            _wl(store, cl, "sealed-secrets-controller", "kube-system", "docker.io/bitnami/sealed-secrets-controller:0.26.3", 8080)
            _sealing_key(store, cl)
    # Velero en todos los clústeres gestionados (no OpenShift: allí iría OADP)
    for cl in clusters:
        if cl.startswith(("aks-", "gke-", "eks-")) and not store.get("Namespace", "velero", "", cl):
            _ns(store, cl, "velero")
            _wl(store, cl, "velero", "velero", "velero/velero:v1.13.2", 8085)
            prov = {"aks": "velero.io/azure", "gke": "velero.io/gcp", "eks": "velero.io/aws"}[cl.split("-")[0]]
            store.put("BackupStorageLocation", "default", {"apiVersion": "velero.io/v1", "kind": "BackupStorageLocation", "metadata": meta("default", "velero"),
                                                           "spec": {"provider": prov, "default": True, "objectStorage": {"bucket": f"velero-tienda-{cl}"},
                                                                    "config": {"region": "westeurope" if cl.startswith("aks") else "europe-west1" if cl.startswith("gke") else "eu-west-1"}},
                                                           "status": {"phase": "Available", "lastValidationTime": now_iso()}}, "velero", cl)
    _seed_vault(store, clusters)
    for cl in clusters:
        if cl.startswith(("aks-", "gke-")):
            k8s.reconcile(store, cl)
    store.put("platform.extras", "platops", {"v": 1})
    vfs = VFS(conn, uid)
    home = f"/home/{username}"
    if vfs.isdir(home):
        v = _vault(store)
        vfs.mkdir(f"{home}/platform", parents=True, owner=username)
        vfs.write(f"{home}/platform/README.md", f"""# Herramientas de plataforma (GitOps, secretos, backup, malla, seguridad)

Argo CD    https://{ARGO_HOST}  (corre en {ARGO_CLUSTER}, namespace argocd)
           usuario admin; contraseña inicial en el Secret argocd/argocd-initial-admin-secret
           repo GitOps: git@github.com:tienda/platform-k8s.git (overlays/<clúster>)
Vault      {VAULT_ADDR}   (export VAULT_ADDR=...)
           vault login -method=userpass username={username}
           contraseña userpass: {v['userpass'][username]['password']}
           KV v2 en secret/: secret/tienda/<clúster>/<secreto>
External Secrets  instalado en aks-dev y gke-dev (ns external-secrets)
Sealed Secrets    controlador en kube-system de aks-dev y gke-dev (kubeseal --fetch-cert)
Velero            instalado en todos los AKS/GKE (velero backup-location get)
Istio / Linkerd   no instalados: istioctl x precheck / linkerd check --pre
Escáneres         trivy image|fs|config|k8s, cosign, kube-bench (en un nodo)

Ejemplos en ~/platform/examples
""", owner=username)
        ex = f"{home}/platform/examples"
        vfs.mkdir(ex, parents=True, owner=username)
        vfs.write(f"{ex}/clustersecretstore-vault.yaml", f"""apiVersion: external-secrets.io/v1beta1
kind: ClusterSecretStore
metadata:
  name: vault-backend
spec:
  provider:
    vault:
      server: {VAULT_ADDR}
      path: secret
      version: v2
      auth:
        kubernetes:
          mountPath: kubernetes
          role: external-secrets
          serviceAccountRef:
            name: external-secrets
            namespace: external-secrets
""", owner=username)
        vfs.write(f"{ex}/externalsecret-php-api.yaml", """apiVersion: external-secrets.io/v1beta1
kind: ExternalSecret
metadata:
  name: php-api-vault
  namespace: backend
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: vault-backend
  target:
    name: php-api-vault
    creationPolicy: Owner
  data:
    - secretKey: DB_PASSWORD
      remoteRef:
        key: tienda/aks-dev/php-api-secrets
        property: DB_PASSWORD
""", owner=username)
        vfs.write(f"{ex}/eso-policy.hcl", """# Política de sólo lectura para External Secrets
path "secret/data/tienda/*" {
  capabilities = ["read"]
}
path "secret/metadata/tienda/*" {
  capabilities = ["read", "list"]
}
""", owner=username)
        vfs.write(f"{ex}/argocd-app-webapp.yaml", """apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: aks-dev-platform
  namespace: argocd
spec:
  project: default
  source:
    repoURL: git@github.com:tienda/platform-k8s.git
    targetRevision: main
    path: overlays/aks-dev
  destination:
    name: in-cluster
  syncPolicy:
    automated:
      prune: true
      selfHeal: true
""", owner=username)
        vfs.write(f"{ex}/virtualservice-webapp.yaml", """apiVersion: networking.istio.io/v1beta1
kind: VirtualService
metadata:
  name: webapp
  namespace: web
spec:
  hosts:
    - webapp
  http:
    - route:
        - destination:
            host: webapp
            subset: v1
          weight: 90
        - destination:
            host: webapp-canary
          weight: 10
""", owner=username)


# ====================================================================== Argo CD
def _argo_state(sess):
    return sess.state.setdefault("argocd", {})


def _require_argo(sess):
    st = _argo_state(sess)
    if not st.get("token"):
        raise Fail("FATA[0000] Argo CD server address unspecified\n(primero: argocd login argocd.tienda.example.com --username admin --password <...>)", 20)
    return st


def _apps(store):
    return store.list("Application", "argocd", ARGO_CLUSTER)


def _get_app(store, name):
    a = store.get("Application", name, "argocd", ARGO_CLUSTER)
    if not a:
        raise Fail(f'FATA[0000] rpc error: code = NotFound desc = applications.argoproj.io "{name}" not found', 20)
    a["_name"] = name
    return a


def _save_app(store, a):
    store.put("Application", a["metadata"]["name"], a, "argocd", ARGO_CLUSTER)


def _argo_clusters(store):
    out = {"in-cluster": {"server": "https://kubernetes.default.svc", "context": ARGO_CLUSTER}}
    for c_ in store.list("argocd.cluster"):
        out[c_["_name"]] = c_
    return out


def _dest_cluster(store, app):
    d = app["spec"].get("destination", {})
    cls = _argo_clusters(store)
    if d.get("name"):
        if d["name"] not in cls:
            return None, f'cluster "{d["name"]}" not found (argocd cluster add {d["name"]})'
        return cls[d["name"]]["context"], None
    srv = d.get("server")
    for n, c_ in cls.items():
        if c_["server"] == srv:
            return c_["context"], None
    return None, f"there are no clusters with this URL: {srv}"


def _git_repo_by_url(store, url):
    for r in store.list("git.repo"):
        if r.get("remote") == url:
            return r
    return None


def _repo_registered(store, url):
    return store.get("argocd.repo", url) is not None


def _rev_tree(repo, revision):
    rev = revision or "HEAD"
    if rev in ("HEAD", "main", "master") or rev in repo.get("remote_refs", {}):
        cid = repo["remote_refs"].get("main" if rev in ("HEAD",) else rev)
    else:
        cands = [c_ for c_ in repo["commits"] if c_.startswith(rev)] if len(rev) >= 6 else []
        cid = cands[0] if len(cands) == 1 else repo.get("tags", {}).get(rev)
    if not cid:
        raise Fail(f"unable to resolve '{revision}' to a commit SHA")
    return cid, gitsim.commit_tree(repo, cid)


def _render(store, app, revision=None):
    src = app["spec"].get("source", {})
    url = src.get("repoURL")
    if not _repo_registered(store, url):
        raise Fail(f"rpc error: code = Unknown desc = repository not accessible: repository not found: {url} (argocd repo add {url} --ssh-private-key-path ~/.ssh/id_ed25519)")
    repo = _git_repo_by_url(store, url)
    if not repo:
        raise Fail(f"repository not found: {url}")
    cid, tree = _rev_tree(repo, revision or src.get("targetRevision") or "HEAD")
    vfs = VFS(store.conn, store.uid, "argocd-repo-server")
    base = f"/tmp/{sha(url, 8)}/{cid[:12]}"
    if not vfs.exists(base + "/.done"):
        for rel, content in tree.items():
            vfs.write(f"{base}/{rel}", content, make_parents=True)
        vfs.write(f"{base}/.done", "", make_parents=True)
    path = posixpath.normpath(posixpath.join(base, src.get("path") or "."))
    if not vfs.isdir(path):
        raise Fail(f"rpc error: code = Unknown desc = {src.get('path')}: app path does not exist")
    if kz.find_kfile(vfs, path):
        docs = kz.build(vfs, path)
    else:
        docs = []
        for p in vfs.walk(path):
            if vfs.isfile(p) and p.endswith((".yaml", ".yml")) and posixpath.dirname(p) == path:
                docs += kz.load_yaml_docs(vfs.read(p), p)
    for d in docs:
        d.setdefault("metadata", {}).setdefault("labels", {})["app.kubernetes.io/instance"] = app["metadata"]["name"]
    return cid, docs


def _res_key(d, dest_ns):
    kind = d.get("kind")
    try:
        namespaced = k8s.resolve_kind(kind)[1]
    except Fail:
        namespaced = True
    ns = (d.get("metadata", {}).get("namespace") or dest_ns or "default") if namespaced else ""
    return kind, ns, d["metadata"]["name"]


def _compare(store, app, docs, cluster):
    dest_ns = app["spec"].get("destination", {}).get("namespace")
    res, out_of_sync = [], 0
    for d in docs:
        kind, ns, name = _res_key(d, dest_ns)
        live = store.get(kind, name, ns, cluster)
        if live is None:
            status = "OutOfSync"
        else:
            try:
                want = k8s_apply.comparable(k8s_apply.normalize(d))
            except Exception:
                want = None
            status = "Synced" if want == k8s_apply.comparable(k8s_apply.normalize(k8s_apply._strip(live))) else "OutOfSync"
        out_of_sync += status == "OutOfSync"
        res.append({"kind": kind, "namespace": ns, "name": name, "status": status, "health": _health(store, cluster, kind, ns, name, live)})
    tracked = {(r["kind"], r["namespace"], r["name"]) for r in res}
    for r in app.get("status", {}).get("resources", []):
        if (r["kind"], r["namespace"], r["name"]) not in tracked and store.get(r["kind"], r["name"], r["namespace"], cluster):
            res.append({"kind": r["kind"], "namespace": r["namespace"], "name": r["name"], "status": "OutOfSync", "health": "", "requiresPruning": True})
            out_of_sync += 1
    return ("Synced" if not out_of_sync else "OutOfSync"), res


def _health(store, cluster, kind, ns, name, live):
    if live is None:
        return "Missing"
    if kind in ("Deployment", "StatefulSet"):
        st = live.get("status", {})
        rep = live["spec"].get("replicas", 1)
        if live.get("x-sim", {}).get("rollout_stuck"):
            return "Degraded"
        if st.get("readyReplicas", 0) >= rep:
            return "Healthy"
        pods = k8s.owned_pods(store, cluster, ns, kind, name)
        if any(k8s.pod_display_status(p) in ("CrashLoopBackOff", "ImagePullBackOff", "ErrImagePull", "CreateContainerConfigError") for p in pods):
            return "Degraded"
        return "Progressing"
    if kind == "Service":
        return "Healthy"
    if kind == "PersistentVolumeClaim":
        return "Healthy" if live.get("status", {}).get("phase") == "Bound" else "Progressing"
    return ""


def _app_health(res):
    order = ["Missing", "Degraded", "Progressing", "Healthy"]
    hs = [r["health"] for r in res if r.get("health")]
    for h in order:
        if h in hs:
            return h if h != "Missing" else "Missing"
    return "Healthy"


def refresh_app(store, app):
    cluster, err = _dest_cluster(store, app)
    st = app.setdefault("status", {})
    if err:
        st["conditions"] = [{"type": "InvalidSpecError", "message": err}]
        st["sync"], st["health"] = {"status": "Unknown"}, {"status": "Unknown"}
        return None, None
    try:
        cid, docs = _render(store, app)
    except Fail as e:
        st["conditions"] = [{"type": "ComparisonError", "message": e.msg}]
        st["sync"], st["health"] = {"status": "Unknown", "revision": ""}, {"status": "Unknown"}
        return None, None
    sync, res = _compare(store, app, docs, cluster)
    st.pop("conditions", None)
    st["sync"] = {"status": sync, "revision": cid, "comparedTo": app["spec"].get("source")}
    st["health"] = {"status": _app_health(res)}
    st["resources"] = res
    st["reconciledAt"] = now_iso()
    return cid, docs


def sync_app(store, app, revision=None, prune=False, dry=False, rollback_id=None, sess_user="admin"):
    cluster, err = _dest_cluster(store, app)
    if err:
        raise Fail(f"FATA[0000] rpc error: code = InvalidArgument desc = application destination spec is invalid: {err}", 20)
    cid, docs = _render(store, app, revision)
    dest_ns = app["spec"].get("destination", {}).get("namespace")
    opts = (app["spec"].get("syncPolicy") or {}).get("syncOptions") or []
    lines = []
    ok = True
    sync, res = _compare(store, app, docs, cluster)
    for d in sorted(docs, key=lambda x: 0 if x.get("kind") == "Namespace" else 1):
        kind, ns, name = _res_key(d, dest_ns)
        if ns and not store.get("Namespace", ns, "", cluster):
            if "CreateNamespace=true" in opts and not dry:
                _ns(store, cluster, ns)
                lines.append(("", "Namespace", "", ns, "Synced", "", f"namespace/{ns} created"))
            elif not any(x.get("kind") == "Namespace" and x["metadata"]["name"] == ns for x in docs):
                lines.append(("", kind, ns, name, "SyncFailed", "Missing", f'namespaces "{ns}" not found (añade CreateNamespace=true a syncOptions)'))
                ok = False
                continue
        try:
            msg = k8s_apply.apply_object(store, cluster, copy.deepcopy(d), dest_ns or "default", src=f"argocd/{app['metadata']['name']}", mode="apply",
                                         dry_run="server" if dry else None, record=f"argocd sync {app['metadata']['name']} ({cid[:7]})")
            group = (k8s.resolve_kind(kind)[2].split("/")[0] if "/" in k8s.resolve_kind(kind)[2] else "")
            lines.append((group, kind, ns, name, "Synced", "", msg))
        except Fail as e:
            ok = False
            lines.append(("", kind, ns, name, "SyncFailed", "", e.msg.splitlines()[0]))
    pruned = 0
    for r in res:
        if r.get("requiresPruning"):
            if prune or ((app["spec"].get("syncPolicy") or {}).get("automated") or {}).get("prune"):
                if not dry:
                    store.delete(r["kind"], r["name"], r["namespace"], cluster)
                lines.append(("", r["kind"], r["namespace"], r["name"], "Pruned", "", "pruned"))
                pruned += 1
            else:
                lines.append(("", r["kind"], r["namespace"], r["name"], "OutOfSync", "", "ignored (requires pruning)"))
    if not dry:
        k8s.reconcile(store, cluster)
        st = app.setdefault("status", {})
        hist = st.setdefault("history", [])
        if ok:
            hist.append({"id": (hist[-1]["id"] + 1) if hist else 0, "revision": cid, "deployedAt": now_iso(), "source": copy.deepcopy(app["spec"].get("source")),
                         "initiatedBy": sess_user})
            st["history"] = hist[-10:]
        st["operationState"] = {"phase": "Succeeded" if ok else "Failed", "message": "successfully synced (all tasks run)" if ok else "one or more objects failed to apply",
                                "syncResult": {"revision": cid}, "startedAt": now_iso(), "finishedAt": now_iso(), "operation": {"sync": {"revision": cid, "prune": prune}}}
        refresh_app(store, app)
        if rollback_id is not None or revision:
            st["sync"]["status"] = "OutOfSync" if cid != _rev_tree(_git_repo_by_url(store, app["spec"]["source"]["repoURL"]), app["spec"]["source"].get("targetRevision") or "HEAD")[0] else st["sync"]["status"]
        _save_app(store, app)
    return ok, cid, lines


_argo_busy = {"on": False}


@P.controller
def argo_controller(store, cluster):
    """Auto-sync: nuevas revisiones en git y self-heal de cambios manuales en el clúster destino."""
    if _argo_busy["on"] or not store.get("Namespace", "argocd", "", ARGO_CLUSTER):
        return
    apps = _apps(store)
    if not apps:
        return
    _argo_busy["on"] = True
    try:
        for app in apps:
            auto = (app["spec"].get("syncPolicy") or {}).get("automated")
            dest, err = _dest_cluster(store, app)
            if err or (dest != cluster and cluster != ARGO_CLUSTER):
                continue
            hist = app.get("status", {}).get("history") or []
            prev = hist[-1]["revision"] if hist else None
            cid, docs = refresh_app(store, app)
            if cid and auto and app["status"]["sync"]["status"] == "OutOfSync" and (cid != prev or auto.get("selfHeal")):
                try:
                    sync_app(store, app, prune=bool(auto.get("prune")), sess_user="automated sync policy")
                except Fail:
                    pass
            _save_app(store, app)
    finally:
        _argo_busy["on"] = False


def _argo_poll(store):
    """El application-controller sondea git (~3 min): tras cada comando miramos si el remoto de algún repo registrado ha cambiado."""
    repos = store.list("argocd.repo")
    if not repos or _argo_busy["on"]:
        return
    sig = {}
    for r in repos:
        g = _git_repo_by_url(store, r["_name"])
        if g:
            sig[r["_name"]] = g.get("remote_refs", {})
    seen = store.get("argocd.poll", "sig") or {}
    if seen.get("sig") == sig:
        return
    store.put("argocd.poll", "sig", {"sig": sig})
    argo_controller(store, ARGO_CLUSTER)


def _install_flush_hook():
    from .. import session as _s
    if getattr(_s.Session.flush, "_argo", False):
        return
    orig = _s.Session.flush

    def flush(self):
        orig(self)
        try:
            _argo_poll(self.store)
        except Exception:
            import os
            if os.environ.get("SIMPODS_DEBUG"):
                raise
    flush._argo = True
    _s.Session.flush = flush


_install_flush_hook()


def _app_get_text(store, app):
    st = app.get("status", {})
    sp = app["spec"]
    src = sp.get("source", {})
    dest = sp.get("destination", {})
    auto = (sp.get("syncPolicy") or {}).get("automated")
    lines = [f"Name:               argocd/{app['metadata']['name']}", f"Project:            {sp.get('project', 'default')}",
             f"Server:             {dest.get('server') or dest.get('name')}", f"Namespace:          {dest.get('namespace', '')}",
             f"URL:                https://{ARGO_HOST}/applications/{app['metadata']['name']}", f"Source:", f"- Repo:             {src.get('repoURL')}",
             f"  Target:           {src.get('targetRevision', 'HEAD')}", f"  Path:             {src.get('path')}",
             f"SyncWindow:         Sync Allowed", f"Sync Policy:        {'Automated' + (' (Prune)' if auto.get('prune') else '') if auto else 'Manual'}",
             f"Sync Status:        {st.get('sync', {}).get('status', 'Unknown')} to {src.get('targetRevision', 'HEAD')} ({(st.get('sync', {}).get('revision') or '')[:7]})",
             f"Health Status:      {st.get('health', {}).get('status', 'Unknown')}"]
    for c_ in st.get("conditions", []):
        lines += ["", "CONDITION         MESSAGE", f"{c_['type']:<17} {c_['message']}"]
    op = st.get("operationState")
    if op:
        lines += ["", f"Operation:          Sync", f"Sync Revision:      {op['syncResult']['revision']}", f"Phase:              {op['phase']}",
                  f"Start:              {op['startedAt']}", f"Finished:           {op['finishedAt']}", f"Message:            {op['message']}"]
    if st.get("resources"):
        lines += ["", table(["GROUP", "KIND", "NAMESPACE", "NAME", "STATUS", "HEALTH", "HOOK", "MESSAGE"],
                            [[("apps" if r["kind"] in ("Deployment", "StatefulSet") else ""), r["kind"], r["namespace"], r["name"], r["status"], r.get("health", ""), "",
                              "requires pruning" if r.get("requiresPruning") else ""] for r in st["resources"]])]
    return join(lines)


@command("argocd", help="CLI de Argo CD (login, repo/cluster add, app create/sync/diff/history/rollback) — GitOps sobre platform-k8s",
         usage="argocd login argocd.tienda.example.com --username admin --password X | argocd app create ... | argocd app sync <app>", area=A)
def argocd(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["argocd controls a Argo CD server (simulado, v2.11.3)", "", "Available Commands:",
                     "  login, logout, context, version, account", "  repo add|list|rm", "  cluster add|list|rm", "  proj list",
                     "  app create|list|get|sync|diff|history|rollback|set|delete|wait|manifests|resources", "",
                     "GitOps: Argo CD despliega lo que hay en el REMOTO (git push) del repo, no tu copia local."])
    P.run_world_extras(sess.conn, sess.uid, sess.username) if not sess.store.get("platform.extras", "platops") else None
    sub, rest = args[0], args[1:]
    store = sess.store
    if sub == "version":
        out = "argocd: v2.11.3+3f344d5\n  BuildDate: 2024-06-06T09:27:36Z\n  GoVersion: go1.21.10\n  Platform: linux/amd64"
        if _argo_state(sess).get("token"):
            out += f"\nargocd-server: v2.11.3+3f344d5"
        return out
    if sub == "login":
        pos, o, _ = parse_flags(rest, values={"username": ["--username"], "password": ["--password"], "sso": ["--sso"]},
                                bools={"insecure": ["--insecure"], "grpc-web": ["--grpc-web"], "core": ["--core"], "plaintext": ["--plaintext"]}, cmd="argocd login")
        if not pos:
            raise Fail("FATA[0000] Argo CD server address unspecified")
        host = pos[0].replace("https://", "").rstrip("/")
        if host not in (ARGO_HOST, f"{ARGO_HOST}:443"):
            if host.startswith(("localhost", "127.0.0.1")):
                raise Fail(f"FATA[0000] dial tcp {host}: connect: connection refused (¿has hecho kubectl port-forward svc/argocd-server -n argocd 8080:443?)", 20)
            raise Fail(f"FATA[0000] dial tcp: lookup {host.split(':')[0]}: no such host", 20)
        sec = store.get("Secret", "argocd-initial-admin-secret", "argocd", ARGO_CLUSTER)
        pw_real = store.get("argocd.account", "admin") or ({"password": b64d(sec["data"]["password"])} if sec else None)
        user = o["username"] or (sess.readline("Username: ").strip() if sess.interactive else "")
        pw = o["password"] if o["password"] is not None else (sess.read_secret("Password: ") if sess.interactive else "")
        if user != "admin" or not pw_real or pw != pw_real["password"]:
            raise Fail("FATA[0000] rpc error: code = Unauthenticated desc = Invalid username or password", 20)
        st = _argo_state(sess)
        st.update(server=ARGO_HOST, user="admin", token="eyJ" + sha(f"{sess.uid}argocd{now_iso()}", 30))
        sess.save()
        return f"'admin:login' logged in successfully\nContext '{ARGO_HOST}' updated"
    if sub == "logout":
        st = _argo_state(sess)
        st.pop("token", None)
        sess.save()
        return f"Logged out from '{ARGO_HOST}'"
    if sub == "context":
        st = _argo_state(sess)
        return table(["CURRENT", "NAME", "SERVER"], [["*", ARGO_HOST, ARGO_HOST]]) if st.get("server") else "CURRENT  NAME  SERVER"
    _require_argo(sess)
    if sub == "account":
        if rest[:1] == ["update-password"]:
            pos, o, _ = parse_flags(rest[1:], values={"cur": ["--current-password"], "new": ["--new-password"]}, cmd="argocd account")
            sec = store.get("Secret", "argocd-initial-admin-secret", "argocd", ARGO_CLUSTER)
            cur = (store.get("argocd.account", "admin") or {}).get("password") or b64d(sec["data"]["password"])
            if o["cur"] != cur:
                raise Fail("FATA[0000] rpc error: code = InvalidArgument desc = current password does not match", 20)
            if not o["new"] or len(o["new"]) < 8:
                raise Fail("FATA[0000] rpc error: code = InvalidArgument desc = password must be at least 8 characters", 20)
            store.put("argocd.account", "admin", {"password": o["new"]})
            return "Password updated\nContext 'argocd.tienda.example.com' updated\n(buena práctica: borra el Secret argocd-initial-admin-secret)"
        return table(["NAME", "ENABLED", "CAPABILITIES"], [["admin", "true", "login"]])
    if sub == "proj":
        return table(["NAME", "DESCRIPTION", "DESTINATIONS", "SOURCES", "CLUSTER-RESOURCE-WHITELIST", "NAMESPACE-RESOURCE-BLACKLIST", "SIGNATURE-KEYS", "ORPHANED-RESOURCES"],
                     [["default", "", "*,*", "*", "*/*", "<none>", "<none>", "disabled"]])
    if sub == "repo":
        return _argo_repo(sess, rest)
    if sub == "cluster":
        return _argo_cluster(sess, rest)
    if sub in ("app", "application", "apps"):
        argo_controller(store, ARGO_CLUSTER)
        return _argo_app(sess, rest, stdin)
    raise Fail(f'Error: unknown command "{sub}" for "argocd"')


def _argo_repo(sess, rest):
    store = sess.store
    if not rest or rest[0] == "list":
        return table(["TYPE", "NAME", "REPO", "INSECURE", "OCI", "LFS", "CREDS", "STATUS", "MESSAGE", "PROJECT"],
                     [["git", "", r["_name"], "false", "false", "false", "true", "Successful", "", ""] for r in store.list("argocd.repo")])
    if rest[0] == "add":
        pos, o, _ = parse_flags(rest[1:], values={"key": ["--ssh-private-key-path"], "username": ["--username"], "password": ["--password"], "name": ["--name"], "type": ["--type"]},
                                bools={"insecure": ["--insecure-skip-server-verification", "--insecure-ignore-host-key"], "upsert": ["--upsert"]}, cmd="argocd repo add")
        if not pos:
            raise Fail("FATA[0000] repository URL required")
        url = pos[0]
        repo = _git_repo_by_url(store, url) or _git_repo_by_url(store, url.replace("https://github.com/", "git@github.com:").rstrip("/") + ("" if url.endswith(".git") else ".git"))
        if not repo:
            raise Fail(f"FATA[0000] rpc error: code = Unknown desc = error testing repository connectivity: repository not found", 20)
        if url.startswith("git@"):
            if not o["key"]:
                raise Fail("FATA[0000] rpc error: code = Unknown desc = error testing repository connectivity: ssh: handshake failed: ssh: unable to authenticate, attempted methods [none publickey], no supported methods remain", 20)
            if not sess.wvfs().isfile(sess.path(o["key"])):
                raise Fail(f"FATA[0000] open {o['key']}: no such file or directory (genera la clave con ssh-keygen y regístrala como deploy key)", 20)
        elif not (o["username"] and o["password"]):
            raise Fail("FATA[0000] rpc error: code = Unknown desc = error testing repository connectivity: authentication required (usa --username/--password con un PAT)", 20)
        if store.get("argocd.repo", url) and not o["upsert"]:
            raise Fail(f"FATA[0000] rpc error: code = InvalidArgument desc = existing repository spec is different; use upsert flag to force update", 20)
        store.put("argocd.repo", url, {"type": "git", "auth": "ssh" if url.startswith("git@") else "https", "added": now_iso()})
        return f"Repository '{url}' added"
    if rest[0] in ("rm", "remove"):
        if len(rest) < 2 or not store.delete("argocd.repo", rest[1]):
            raise Fail("FATA[0000] rpc error: code = NotFound desc = repo not found", 20)
        return f"Repository '{rest[1]}' removed"
    raise Fail(f'Error: unknown command "{rest[0]}" for "argocd repo"')


def _ctx_server(ctx):
    return f"https://{ctx}-dns-{sha(ctx, 8)}.hcp.westeurope.azmk8s.io:443" if ctx.startswith("aks") else f"https://{ctx}.k8s.tienda.internal:443"


def _argo_cluster(sess, rest):
    store = sess.store
    if not rest or rest[0] == "list":
        rows = [["https://kubernetes.default.svc", "in-cluster", "1.29", "Successful", ""]]
        for c_ in store.list("argocd.cluster"):
            rows.append([c_["server"], c_["_name"], "1.29", "Successful", ""])
        return table(["SERVER", "NAME", "VERSION", "STATUS", "MESSAGE", "PROJECT"], rows)
    if rest[0] == "add":
        pos, o, _ = parse_flags(rest[1:], values={"name": ["--name"]}, bools={"y": ["-y", "--yes"], "upsert": ["--upsert"], "in-cluster": ["--in-cluster"]}, cmd="argocd cluster add")
        if not pos:
            raise Fail("FATA[0000] Choose a context name from:\n" + join(sess.state.get("contexts", [])), 20)
        ctx = pos[0]
        if ctx not in sess.state.get("contexts", []):
            raise Fail(f'FATA[0000] Context {ctx} does not exist in kubeconfig (descarga credenciales primero)', 20)
        if not o["y"] and sess.interactive:
            ans = sess.readline(f"WARNING: This will create a service account `argocd-manager` on the cluster referenced by context `{ctx}` with full cluster level privileges. Do you want to continue [y/N]? ")
            if ans.strip().lower() not in ("y", "yes"):
                raise Fail("FATA[0000] cancelled", 20)
        sess.can_write(ctx, "create", "serviceaccounts")
        store.put("ServiceAccount", "argocd-manager", {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta("argocd-manager", "kube-system")}, "kube-system", ctx)
        name = o["name"] or ctx
        store.put("argocd.cluster", name, {"server": _ctx_server(ctx), "context": ctx})
        return join([f'INFO[0000] ServiceAccount "argocd-manager" created in namespace "kube-system"',
                     f'INFO[0000] ClusterRole "argocd-manager-role" created', f'INFO[0000] ClusterRoleBinding "argocd-manager-role-binding" created',
                     f"Cluster '{_ctx_server(ctx)}' added"])
    if rest[0] in ("rm", "remove"):
        if len(rest) < 2:
            raise Fail("FATA[0000] cluster name or server required")
        for c_ in store.list("argocd.cluster"):
            if rest[1] in (c_["_name"], c_["server"]):
                store.delete("argocd.cluster", c_["_name"])
                return f"Cluster '{rest[1]}' removed"
        raise Fail(f"FATA[0000] rpc error: code = NotFound desc = cluster {rest[1]} not found", 20)
    raise Fail(f'Error: unknown command "{rest[0]}" for "argocd cluster"')


def _argo_app(sess, rest, stdin):
    store = sess.store
    if not rest:
        raise Fail("Error: requires a subcommand (create|list|get|sync|diff|history|rollback|set|delete|wait|manifests)")
    verb, rest = rest[0], rest[1:]
    if verb == "list":
        pos, o, _ = parse_flags(rest, values={"o": ["-o", "--output"], "l": ["-l", "--selector"], "p": ["-p", "--project"]}, cmd="argocd app list")
        rows = []
        apps = _apps(store)
        for a in apps:
            refresh_app(store, a)
            _save_app(store, a)
        if o["o"] == "name":
            return join(f"argocd/{a['_name']}" for a in apps)
        for a in apps:
            sp, st = a["spec"], a.get("status", {})
            auto = (sp.get("syncPolicy") or {}).get("automated")
            d = sp.get("destination", {})
            rows.append([f"argocd/{a['_name']}", d.get("server") or d.get("name"), d.get("namespace", ""), sp.get("project", "default"), st.get("sync", {}).get("status", "Unknown"),
                         st.get("health", {}).get("status", "Unknown"), "Auto-Prune" if auto and auto.get("prune") else ("Auto" if auto else "Manual"),
                         ",".join(c_["type"] for c_ in st.get("conditions", [])) or "<none>", sp["source"].get("repoURL"), sp["source"].get("path"), sp["source"].get("targetRevision", "HEAD")])
        return table(["NAME", "CLUSTER", "NAMESPACE", "PROJECT", "STATUS", "HEALTH", "SYNCPOLICY", "CONDITIONS", "REPO", "PATH", "TARGET"], rows)
    if verb == "create":
        pos, o, _ = parse_flags(rest, values={"repo": ["--repo"], "path": ["--path"], "rev": ["--revision"], "dest-server": ["--dest-server"], "dest-name": ["--dest-name"],
                                              "dest-ns": ["--dest-namespace"], "project": ["--project"], "sync-policy": ["--sync-policy"], "f": ["-f", "--file"]},
                                bools={"auto-prune": ["--auto-prune"], "self-heal": ["--self-heal"], "upsert": ["--upsert"]}, multi={"sync-option": ["--sync-option"]}, cmd="argocd app create")
        if o["f"]:
            docs = kz.load_yaml_docs(sess.wvfs().read(sess.path(o["f"])) if o["f"] != "-" else stdin, o["f"])
            spec = docs[0]["spec"]
            name = docs[0]["metadata"]["name"]
        else:
            if not pos:
                raise Fail("FATA[0000] app name is required")
            name = pos[0]
            if not o["repo"] or not o["path"]:
                raise Fail("FATA[0000] --repo and --path are required")
            if not (o["dest-server"] or o["dest-name"]):
                raise Fail("FATA[0000] --dest-server or --dest-name is required")
            spec = {"project": o["project"] or "default", "source": {"repoURL": o["repo"], "path": o["path"], "targetRevision": o["rev"] or "HEAD"},
                    "destination": {k: v for k, v in (("server", o["dest-server"]), ("name", o["dest-name"]), ("namespace", o["dest-ns"])) if v}}
            pol = {}
            if o["sync-policy"] in ("automated", "auto", "automatic"):
                pol["automated"] = {"prune": o["auto-prune"], "selfHeal": o["self-heal"]}
            elif o["sync-policy"] not in (None, "none", "manual"):
                raise Fail(f"FATA[0000] Invalid sync policy: {o['sync-policy']}")
            if o["sync-option"]:
                pol["syncOptions"] = o["sync-option"]
            if pol:
                spec["syncPolicy"] = pol
        if store.get("Application", name, "argocd", ARGO_CLUSTER) and not o["upsert"]:
            raise Fail(f"FATA[0000] rpc error: code = InvalidArgument desc = existing application spec is different, use upsert flag to force update", 20)
        app = {"apiVersion": "argoproj.io/v1alpha1", "kind": "Application", "metadata": meta(name, "argocd"), "spec": spec, "status": {}}
        _, err = _dest_cluster(store, app)
        if err:
            raise Fail(f"FATA[0000] rpc error: code = InvalidArgument desc = application destination spec for {name} is invalid: {err}", 20)
        refresh_app(store, app)
        if app["status"].get("conditions") and app["status"]["conditions"][0]["type"] == "ComparisonError":
            raise Fail(f"FATA[0000] rpc error: code = InvalidArgument desc = application spec for {name} is invalid: InvalidSpecError: {app['status']['conditions'][0]['message']}", 20)
        _save_app(store, app)
        sess.touch(ARGO_CLUSTER)
        return f"application '{name}' created"
    if not rest:
        raise Fail(f"FATA[0000] app name is required")
    name = rest[0]
    app = _get_app(store, name)
    if verb == "get":
        pos, o, _ = parse_flags(rest[1:], values={"o": ["-o", "--output"]}, bools={"refresh": ["--refresh"], "hard-refresh": ["--hard-refresh"], "show-params": ["--show-params"]}, cmd="argocd app get")
        refresh_app(store, app)
        _save_app(store, app)
        if o["o"] in ("json", "yaml"):
            r = k8s.render(app)
            return json.dumps(r, indent=2) if o["o"] == "json" else yaml.safe_dump(r, sort_keys=False)
        return _app_get_text(store, app)
    if verb == "sync":
        pos, o, _ = parse_flags(rest[1:], values={"revision": ["--revision"], "timeout": ["--timeout"]}, multi={"resource": ["--resource"]},
                                bools={"prune": ["--prune"], "dry-run": ["--dry-run"], "force": ["--force"], "async": ["--async"], "replace": ["--replace"]}, cmd="argocd app sync")
        cluster, err = _dest_cluster(store, app)
        if cluster:
            sess.can_write(cluster, "patch", "applications.argoproj.io")
        ok, cid, lines = sync_app(store, app, revision=o["revision"], prune=o["prune"], dry=o["dry-run"], sess_user="admin")
        sess.touch(cluster)
        out = table(["TIMESTAMP", "GROUP", "KIND", "NAMESPACE", "NAME", "STATUS", "HEALTH", "HOOK", "MESSAGE"],
                    [[now_iso(), g, k, n, nm, s, h, "", m] for g, k, n, nm, s, h, m in lines])
        if o["dry-run"]:
            return out + "\n\n(dry-run: no se ha aplicado nada)"
        app = _get_app(store, name)
        text = out + "\n\n" + _app_get_text(store, app)
        return text if ok else Result(text + "\n", f"FATA[0000] Operation has completed with phase: Failed", 20)
    if verb == "diff":
        pos, o, _ = parse_flags(rest[1:], values={"revision": ["--revision"]}, bools={"local": ["--local"], "refresh": ["--refresh"]}, cmd="argocd app diff")
        cluster, err = _dest_cluster(store, app)
        if err:
            raise Fail(f"FATA[0000] {err}", 20)
        cid, docs = _render(store, app, o["revision"])
        dest_ns = app["spec"].get("destination", {}).get("namespace")
        import difflib
        chunks = []
        for d in docs:
            kind, ns, nm = _res_key(d, dest_ns)
            live = store.get(kind, nm, ns, cluster)
            want = k8s_apply.normalize(d)
            want.get("metadata", {}).setdefault("namespace", ns) if ns else None
            lv = k8s_apply._strip(live) if live else None
            if lv and k8s_apply.comparable(k8s_apply.normalize(lv)) == k8s_apply.comparable(want):
                continue
            a_txt = yaml.safe_dump({k: v for k, v in (lv or {}).items() if k in ("spec", "data", "metadata")} if lv else {}, sort_keys=True).splitlines() if lv else []
            if lv:
                a_txt = yaml.safe_dump({"metadata": {"labels": lv["metadata"].get("labels", {})}, **{k: lv[k] for k in ("spec", "data", "type") if k in lv}}, sort_keys=True).splitlines()
            b_txt = yaml.safe_dump({"metadata": {"labels": want["metadata"].get("labels", {})}, **{k: want[k] for k in ("spec", "data", "type") if k in want}}, sort_keys=True).splitlines()
            chunks.append(f"===== {(k8s.resolve_kind(kind)[2].split('/')[0] + '/') if '/' in k8s.resolve_kind(kind)[2] else '/'}{kind} {ns}/{nm} ======")
            chunks += [l_ for l_ in difflib.unified_diff(a_txt, b_txt, "live", "desired", lineterm="", n=2)][2:]
        for r in (app.get("status", {}).get("resources") or []):
            if r.get("requiresPruning"):
                chunks.append(f"===== {r['kind']} {r['namespace']}/{r['name']} ======\n(requiere prune: existe en el clúster pero ya no en git)")
        if not chunks:
            return ""
        return Result(join(chunks) + "\n", "", 1)
    if verb == "history":
        hist = app.get("status", {}).get("history", [])
        return table(["SOURCE", "ID", "DATE", "REVISION"], [[h["source"]["repoURL"], h["id"], h["deployedAt"], f"{h['source'].get('targetRevision', 'HEAD')} ({h['revision'][:7]})"] for h in hist]) if hist else "ID  DATE  REVISION"
    if verb == "rollback":
        if ((app["spec"].get("syncPolicy") or {}).get("automated")):
            raise Fail("FATA[0000] rpc error: code = FailedPrecondition desc = rollback cannot be initiated when auto-sync is enabled\n(argocd app set <app> --sync-policy none)", 20)
        hist = app.get("status", {}).get("history", [])
        if len(hist) < 1:
            raise Fail("FATA[0000] Application has no deployment history")
        hid = int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else (hist[-2]["id"] if len(hist) > 1 else hist[-1]["id"])
        h = next((x for x in hist if x["id"] == hid), None)
        if not h:
            raise Fail(f"FATA[0000] Application '{name}' does not have deployment id '{hid}' in history")
        cluster, _ = _dest_cluster(store, app)
        sess.can_write(cluster, "patch", "applications.argoproj.io")
        ok, cid, lines = sync_app(store, app, revision=h["revision"], rollback_id=hid, sess_user="admin")
        sess.touch(cluster)
        return table(["TIMESTAMP", "GROUP", "KIND", "NAMESPACE", "NAME", "STATUS", "HEALTH", "HOOK", "MESSAGE"],
                     [[now_iso(), g, k, n, nm, s, hh, "", m] for g, k, n, nm, s, hh, m in lines]) + \
            f"\n\nRolled back to {h['revision'][:7]} (id {hid}). La app queda OutOfSync respecto a git hasta que reviertas en el repo (git revert) o vuelvas a sincronizar."
    if verb == "set":
        pos, o, _ = parse_flags(rest[1:], values={"sync-policy": ["--sync-policy"], "revision": ["--revision"], "path": ["--path"], "dest-ns": ["--dest-namespace"]},
                                bools={"self-heal": ["--self-heal"], "auto-prune": ["--auto-prune"]}, multi={"sync-option": ["--sync-option"]}, cmd="argocd app set")
        sp = app["spec"]
        pol = sp.setdefault("syncPolicy", {})
        if o["sync-policy"] in ("none", "manual"):
            pol.pop("automated", None)
        elif o["sync-policy"] in ("automated", "auto", "automatic"):
            pol["automated"] = {"prune": o["auto-prune"], "selfHeal": o["self-heal"]}
        elif o["self-heal"] or o["auto-prune"]:
            if "automated" not in pol:
                raise Fail("FATA[0000] --self-heal/--auto-prune requieren --sync-policy automated")
            pol["automated"].update({k: True for k, f in (("selfHeal", o["self-heal"]), ("prune", o["auto-prune"])) if f})
        if o["revision"]:
            sp["source"]["targetRevision"] = o["revision"]
        if o["path"]:
            sp["source"]["path"] = o["path"]
        if o["dest-ns"]:
            sp["destination"]["namespace"] = o["dest-ns"]
        if o["sync-option"]:
            pol["syncOptions"] = sorted(set(pol.get("syncOptions", []) + o["sync-option"]))
        _save_app(store, app)
        sess.touch(ARGO_CLUSTER)
        return ""
    if verb == "delete":
        pos, o, _ = parse_flags(rest[1:], values={"cascade": ["--cascade"]}, bools={"y": ["-y", "--yes"]}, cmd="argocd app delete")
        if not o["y"] and sess.interactive:
            if sess.readline(f"Are you sure you want to delete '{name}' and all its resources? [y/n] ").strip().lower() not in ("y", "yes"):
                return ""
        cluster, _ = _dest_cluster(store, app)
        if o["cascade"] != "false" and cluster:
            sess.can_write(cluster, "delete", "applications.argoproj.io")
            for r in app.get("status", {}).get("resources", []):
                if r["kind"] != "Namespace":
                    store.delete(r["kind"], r["name"], r["namespace"], cluster)
            sess.touch(cluster)
        store.delete("Application", name, "argocd", ARGO_CLUSTER)
        return f"application '{name}' deleted"
    if verb == "wait":
        refresh_app(store, app)
        _save_app(store, app)
        st = app["status"]
        if st.get("health", {}).get("status") != "Healthy" or ("--sync" in rest and st.get("sync", {}).get("status") != "Synced"):
            raise Fail(f"FATA[0300] application '{name}' health state has not reached Healthy (timed out): {st.get('health', {}).get('status')} / {st.get('sync', {}).get('status')}", 20)
        return _app_get_text(store, app)
    if verb == "manifests":
        _, docs = _render(store, app)
        return yaml.safe_dump_all(docs, sort_keys=False)
    if verb == "resources":
        refresh_app(store, app)
        return table(["GROUP", "KIND", "NAMESPACE", "NAME", "ORPHANED"], [["apps" if r["kind"] in ("Deployment", "StatefulSet") else "", r["kind"], r["namespace"], r["name"], "No"]
                                                                      for r in app["status"].get("resources", [])])
    raise Fail(f'Error: unknown command "{verb}" for "argocd app"')


# ====================================================================== Vault
def _vault(store):
    return store.get("vault.server", "vault")


def _seed_vault(store, clusters):
    if _vault(store):
        return
    rnd = random.Random(store.uid * 6007)
    users = {}
    row = store.conn.execute("SELECT username FROM users WHERE id=?", (store.uid,)).fetchone()
    uname = row[0] if row else "admin"
    users[uname] = {"password": "Vault-" + "".join(rnd.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8)), "policies": ["platform-admin"]}
    kv = {}
    for cl in clusters:
        for ns in ("backend", "microservices"):
            for s in store.list("Secret", ns, cl):
                data = {k: b64d(v) for k, v in (s.get("data") or {}).items()}
                kv[f"tienda/{cl}/{s['_name']}"] = {"versions": [{"data": data, "created": ago_iso(86400 * 20), "deleted": None, "destroyed": False}], "cas": 0}
    kv["tienda/shared/payment-provider"] = {"versions": [{"data": {"api_key": "pk_test_" + sha("psp", 20)}, "created": ago_iso(86400 * 90), "deleted": None, "destroyed": False},
                                                         {"data": {"api_key": "pk_live_" + sha("psp2", 20)}, "created": ago_iso(86400 * 9), "deleted": None, "destroyed": False}], "cas": 0}
    store.put("vault.server", "vault", {
        "initialized": True, "sealed": False, "version": "1.16.2", "cluster_name": "vault-cluster-tienda", "unseal_shares": 5, "threshold": 3,
        "unseal_keys": [base64.b64encode(rnd.randbytes(32)).decode() for _ in range(5)], "unseal_progress": [],
        "root_token": "hvs." + sha(f"root{store.uid}", 24),
        "mounts": {"secret/": {"type": "kv", "version": 2, "description": "KV de aplicaciones"}, "sys/": {"type": "system"}, "cubbyhole/": {"type": "cubbyhole"}, "identity/": {"type": "identity"}},
        "auth": {"token/": {"type": "token"}, "userpass/": {"type": "userpass"}},
        "policies": {"default": 'path "auth/token/lookup-self" {\n  capabilities = ["read"]\n}\n',
                     "root": "",
                     "platform-admin": 'path "*" {\n  capabilities = ["create", "read", "update", "delete", "list", "sudo"]\n}\npath "sys/seal" {\n  capabilities = ["deny"]\n}\n'},
        "tokens": {}, "kv": {"secret/": kv}, "userpass": users, "k8s": {}, "transit": {},
    })


def _vsave(store, v):
    store.put("vault.server", "vault", v)


def _vaddr(sess):
    addr = sess.env.get("VAULT_ADDR")
    if not addr:
        raise Fail("Error checking seal status: Get \"https://127.0.0.1:8200/v1/sys/seal-status\": dial tcp 127.0.0.1:8200: connect: connection refused\n"
                   f"(export VAULT_ADDR={VAULT_ADDR})", 2)
    if addr.rstrip("/") != VAULT_ADDR:
        host = addr.split("//")[-1].split(":")[0].split("/")[0]
        if addr.startswith("http://"):
            raise Fail(f'Error making API request.\n\nURL: GET {addr}/v1/sys/seal-status\nCode: 400. Raw Message:\n\nClient sent an HTTP request to an HTTPS server.', 2)
        raise Fail(f'dial tcp: lookup {host} on 127.0.0.53:53: no such host', 2)
    return addr


def _vtoken(sess, v):
    tok = sess.env.get("VAULT_TOKEN")
    if not tok:
        p = f"{sess.home}/.vault-token"
        if sess.wvfs().isfile(p):
            tok = sess.wvfs().read(p).strip()
    if not tok:
        raise Fail("Error: permission denied\n\nCode: 403. Errors:\n\n* missing client token (vault login)", 2)
    if tok == v["root_token"]:
        return tok, {"policies": ["root"], "display_name": "root"}
    info = v["tokens"].get(tok)
    if not info:
        raise Fail("Error making API request.\n\nCode: 403. Errors:\n\n* permission denied (token inválido o expirado: vault login)", 2)
    if info.get("expires") and parse_ts(info["expires"]) < parse_ts(now_iso()):
        raise Fail("Error making API request.\n\nCode: 403. Errors:\n\n* permission denied (token expirado: vault login)", 2)
    return tok, info


def _parse_policy(hcl):
    rules = []
    for m in re.finditer(r'path\s+"([^"]+)"\s*\{(.*?)\}', hcl, re.S):
        caps = re.search(r"capabilities\s*=\s*\[([^\]]*)\]", m.group(2))
        if not caps:
            raise Fail(f'Error uploading policy: Failed to parse policy: path "{m.group(1)}": missing capabilities')
        rules.append((m.group(1), [c_.strip().strip('"') for c_ in caps.group(1).split(",") if c_.strip()]))
    if hcl.strip() and not rules:
        raise Fail("Error uploading policy: Failed to parse policy: failed to parse policy: At 1:1: expected: IDENT | STRING got: (sintaxis HCL inválida)")
    return rules


def _path_match(pattern, path):
    if pattern.endswith("*"):
        pre = pattern[:-1]
        return fnmatch.fnmatchcase(path, pre.replace("+", "*") + "*") if "+" in pre else path.startswith(pre)
    if "+" in pattern:
        pp, xs = pattern.split("/"), path.split("/")
        return len(pp) == len(xs) and all(a == "+" or a == b for a, b in zip(pp, xs))
    return pattern == path


def _allowed(v, info, path, cap):
    pols = info.get("policies", [])
    if "root" in pols:
        return True
    best, caps = -1, []
    for pname in pols:
        for pat, cs in _parse_policy(v["policies"].get(pname, "")):
            if _path_match(pat, path):
                spec = len(pat.rstrip("*"))
                if "deny" in cs:
                    return False
                if spec > best:
                    best, caps = spec, cs
                elif spec == best:
                    caps = caps + cs
    return cap in caps


def _vcheck(v, info, path, cap):
    if not _allowed(v, info, path, cap):
        raise Fail(f"Error making API request.\n\nURL: {'GET' if cap in ('read', 'list') else 'PUT'} {VAULT_ADDR}/v1/{path}\nCode: 403. Errors:\n\n* 1 error occurred:\n\t* permission denied\n", 2)


def _mount_of(v, path):
    best = None
    for m in v["mounts"]:
        if (path + "/").startswith(m) and (best is None or len(m) > len(best)):
            best = m
    return best


def _kv_split(v, p, mount_flag=None):
    if mount_flag:
        m = mount_flag.rstrip("/") + "/"
        if m not in v["mounts"]:
            raise Fail(f'Error making API request.\n\nCode: 403. Errors:\n\n* preflight capability check returned 403, please ensure client\'s policies grant access to path "{m}"', 2)
        return m, p.strip("/")
    m = _mount_of(v, p.strip("/"))
    if not m or v["mounts"][m]["type"] != "kv":
        raise Fail(f'Error making API request.\n\nCode: 403. Errors:\n\n* preflight capability check returned 403, please ensure client\'s policies grant access to path "{p.split("/")[0]}/"', 2)
    return m, p.strip("/")[len(m):]


def _fmt_kv(data, meta_=None, fmt=None, field=None):
    if field:
        if field not in data:
            raise Fail(f'Field "{field}" not present in secret', 1)
        return str(data[field])
    if fmt == "json":
        return json.dumps({"request_id": sha(now_iso(), 8), "data": {"data": data, "metadata": meta_}} if meta_ else {"data": data}, indent=2)
    out = []
    if meta_:
        out += ["====== Metadata ======", table(["Key", "Value"], [[k, v_] for k, v_ in meta_.items()], sep="    "), ""]
        out.append("====== Data ======")
    out.append(table(["Key", "Value"], [[k, v_] for k, v_ in data.items()], sep="    "))
    return join(out)


@command("vault", help="HashiCorp Vault CLI (status, login, kv put/get/list, secrets/auth enable, policy write, token, transit)",
         usage="export VAULT_ADDR=https://vault.tienda.internal:8200 ; vault login -method=userpass username=<tú> ; vault kv get secret/tienda/aks-dev/php-api-secrets", area=A)
def vault(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["Usage: vault <command> [args]", "", "Common commands:", "    read, write, delete, list, login, server(n/a), status, unwrap", "",
                     "Other commands:", "    auth, kv, operator, policy, secrets, token, version"])
    if not sess.store.get("platform.extras", "platops"):
        P.run_world_extras(sess.conn, sess.uid, sess.username)
    sub, rest = args[0], args[1:]
    if sub in ("version", "-v", "--version"):
        return "Vault v1.16.2 (c6e4c2d4dc3b0d57791881b087c026e2f75a87cb), built 2024-04-22T16:25:54Z"
    _vaddr(sess)
    store = sess.store
    v = _vault(store)
    if sub == "status":
        rows = [["Seal Type", "shamir"], ["Initialized", str(v["initialized"]).lower()], ["Sealed", str(v["sealed"]).lower()], ["Total Shares", v["unseal_shares"]],
                ["Threshold", v["threshold"]]]
        if v["sealed"]:
            rows += [["Unseal Progress", f"{len(v['unseal_progress'])}/{v['threshold']}"], ["Unseal Nonce", sha("nonce", 36) if v["unseal_progress"] else "n/a"]]
        rows += [["Version", v["version"]], ["Build Date", "2024-04-22T16:25:54Z"], ["Storage Type", "raft"], ["Cluster Name", v["cluster_name"]],
                 ["HA Enabled", "true"], ["HA Mode", "active" if not v["sealed"] else "n/a"]]
        out = table(["Key", "Value"], rows, sep="             ")
        return Result(out + "\n", "", 2 if v["sealed"] else 0)
    if sub == "operator":
        return _vault_operator(sess, v, rest)
    if v["sealed"]:
        raise Fail("Error making API request.\n\nCode: 503. Errors:\n\n* Vault is sealed (vault operator unseal)", 2)
    if sub == "login":
        return _vault_login(sess, v, rest)
    tok, info = _vtoken(sess, v)
    if sub == "token":
        return _vault_token(sess, v, tok, info, rest)
    if sub == "kv":
        return _vault_kv(sess, v, info, rest, stdin)
    if sub == "secrets":
        return _vault_secrets(sess, v, info, rest)
    if sub == "auth":
        return _vault_auth(sess, v, info, rest)
    if sub == "policy":
        return _vault_policy(sess, v, info, rest, stdin)
    if sub in ("read", "write", "list", "delete"):
        return _vault_rw(sess, v, info, sub, rest, stdin)
    raise Fail(f'Unknown command "{sub}"', 127)


def _vault_operator(sess, v, rest):
    store = sess.store
    if not rest:
        raise Fail("Usage: vault operator <subcommand> (init, unseal, seal, raft, step-down)")
    if rest[0] == "init":
        raise Fail("Error initializing: Error making API request.\n\nCode: 400. Errors:\n\n* Vault is already initialized")
    if rest[0] == "unseal":
        if not v["sealed"]:
            return "Key             Value\n---             -----\nSealed          false"
        if "-reset" in rest:
            v["unseal_progress"] = []
            _vsave(store, v)
            return "Unseal progress reset"
        key = rest[1] if len(rest) > 1 else (sess.read_secret("Unseal Key (will be hidden): ") if sess.interactive else "")
        if key not in v["unseal_keys"]:
            raise Fail("Error unsealing: Error making API request.\n\nCode: 400. Errors:\n\n* invalid key", 2)
        if key in v["unseal_progress"]:
            raise Fail("Error unsealing: Error making API request.\n\nCode: 400. Errors:\n\n* unseal key already provided (usa una clave distinta)", 2)
        v["unseal_progress"].append(key)
        if len(v["unseal_progress"]) >= v["threshold"]:
            v["sealed"], v["unseal_progress"] = False, []
        _vsave(store, v)
        return table(["Key", "Value"], [["Seal Type", "shamir"], ["Initialized", "true"], ["Sealed", str(v["sealed"]).lower()], ["Total Shares", 5], ["Threshold", 3]] +
                     ([["Unseal Progress", f"{len(v['unseal_progress'])}/3"]] if v["sealed"] else [["Version", v["version"]]]), sep="             ")
    if rest[0] == "seal":
        tok, info = _vtoken(sess, v)
        _vcheck(v, info, "sys/seal", "sudo")
        v["sealed"] = True
        _vsave(store, v)
        return "Success! Vault is sealed."
    if rest[0] == "raft" and rest[1:2] == ["list-peers"]:
        return table(["Node", "Address", "State", "Voter"], [[f"vault-{i}", f"vault-{i}.vault-internal:8201", "leader" if i == 0 else "follower", "true"] for i in range(3)])
    raise Fail(f"Unknown operator subcommand {rest[0]}")


def _write_token(sess, tok):
    sess.wvfs().write(f"{sess.home}/.vault-token", tok, owner=sess.username, mode="600")


def _vault_login(sess, v, rest):
    pos, o, _ = parse_flags(rest, values={"method": ["-method"], "path": ["-path"], "format": ["-format"]}, bools={"no-store": ["-no-store"], "no-print": ["-no-print"]}, cmd="vault login")
    method = o["method"] or "token"
    kv = dict(p.split("=", 1) for p in pos if "=" in p)
    if method == "token":
        tok = next((p for p in pos if "=" not in p), None) or kv.get("token") or (sess.read_secret("Token (will be hidden): ") if sess.interactive else "")
        if tok != v["root_token"] and tok not in v["tokens"]:
            raise Fail("Error authenticating: error looking up token: Error making API request.\n\nCode: 403. Errors:\n\n* permission denied", 2)
        info = {"policies": ["root"]} if tok == v["root_token"] else v["tokens"][tok]
    elif method == "userpass":
        user = kv.get("username")
        if not user:
            raise Fail("Error authenticating: Missing username", 2)
        if "userpass/" not in v["auth"]:
            raise Fail("Error authenticating: Error making API request.\n\nCode: 400. Errors:\n\n* missing client token / no handler for route 'auth/userpass/login'", 2)
        pw = kv.get("password") or (sess.read_secret("Password (will be hidden): ") if sess.interactive else "")
        u = v["userpass"].get(user)
        if not u or u["password"] != pw:
            raise Fail("Error authenticating: Error making API request.\n\nCode: 400. Errors:\n\n* invalid username or password", 2)
        tok = "hvs." + sha(f"{user}{now_iso()}{random.random()}", 24)
        info = {"policies": ["default"] + u.get("policies", []), "display_name": f"userpass-{user}", "expires": _exp("768h"), "ttl": "768h"}
        v["tokens"][tok] = info
        _vsave(sess.store, v)
    else:
        raise Fail(f'Error authenticating: unknown auth method "{method}" (el simulador soporta token y userpass en la CLI)', 2)
    if not o["no-store"]:
        _write_token(sess, tok)
    return join(["Success! You are now authenticated. The token information displayed below is already stored in the token helper. You do NOT need to run \"vault login\" again. Future Vault requests will automatically use this token.", "",
                 table(["Key", "Value"], [["token", tok], ["token_accessor", sha(tok, 24)], ["token_duration", info.get("ttl", "∞")], ["token_renewable", str(tok != v["root_token"]).lower()],
                                          ["token_policies", json.dumps(sorted(info["policies"]))], ["policies", json.dumps(sorted(info["policies"]))]], sep="                  ")])


def _exp(ttl):
    import datetime as _dt
    m = re.fullmatch(r"(\d+)([smhd]?)", ttl or "768h")
    if not m:
        raise Fail(f'Error: invalid duration "{ttl}"')
    secs = int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400, "": 1}[m.group(2)]
    return (parse_ts(now_iso()) + _dt.timedelta(seconds=secs)).isoformat().replace("+00:00", "Z")


def _vault_token(sess, v, tok, info, rest):
    if not rest or rest[0] == "lookup":
        return table(["Key", "Value"], [["display_name", info.get("display_name", "token")], ["expire_time", info.get("expires", "<nil>")], ["id", tok],
                                        ["policies", json.dumps(sorted(info["policies"]))], ["ttl", info.get("ttl", "0s")]], sep="                 ")
    if rest[0] == "create":
        pos, o, _ = parse_flags(rest[1:], values={"ttl": ["-ttl"], "format": ["-format"], "display-name": ["-display-name"]}, multi={"policy": ["-policy"]}, bools={"orphan": ["-orphan"]}, cmd="vault token create")
        _vcheck(v, info, "auth/token/create", "update")
        pols = o["policy"] or [p for p in info["policies"]]
        if "root" not in info["policies"] and not _allowed(v, info, "auth/token/create", "sudo") and not set(pols) <= set(info["policies"]) | {"default"}:
            raise Fail("Error creating token: Error making API request.\n\nCode: 400. Errors:\n\n* child policies must be subset of parent", 2)
        for p in pols:
            if p not in v["policies"]:
                pass
        new = "hvs." + sha(f"child{now_iso()}{random.random()}", 24)
        v["tokens"][new] = {"policies": sorted(set(["default"] + pols)), "display_name": o["display-name"] or "token", "expires": _exp(o["ttl"] or "768h"), "ttl": o["ttl"] or "768h"}
        _vsave(sess.store, v)
        if o["format"] == "json":
            return json.dumps({"auth": {"client_token": new, "policies": v["tokens"][new]["policies"], "lease_duration": 0}}, indent=2)
        return table(["Key", "Value"], [["token", new], ["token_duration", o["ttl"] or "768h"], ["token_renewable", "true"], ["token_policies", json.dumps(v["tokens"][new]["policies"])]], sep="                  ")
    if rest[0] == "revoke":
        t = rest[1] if len(rest) > 1 else tok
        if t in v["tokens"]:
            del v["tokens"][t]
            _vsave(sess.store, v)
        return "Success! Revoked token (if it existed)"
    raise Fail(f"Unknown token subcommand {rest[0]}")


def _parse_kv_args(sess, items, stdin):
    data = {}
    for it in items:
        if "=" not in it:
            raise Fail(f'Failed to parse K=V data: invalid key/value pair "{it}": format must be key=value')
        k, val = it.split("=", 1)
        if val.startswith("@"):
            val = sess.wvfs().read(sess.path(val[1:]), "vault")
        elif val == "-":
            val = stdin or ""
        data[k] = val
    return data


def _vault_kv(sess, v, info, rest, stdin):
    if not rest:
        raise Fail("Usage: vault kv <subcommand> [options] [args]  (get, put, patch, list, delete, undelete, destroy, metadata, rollback)")
    verb = rest[0]
    pos, o, _ = parse_flags(rest[1:], values={"mount": ["-mount"], "field": ["-field"], "format": ["-format"], "version": ["-version"], "versions": ["-versions"], "cas": ["-cas"]},
                            allow_unknown=False, cmd="vault kv")
    if not pos:
        raise Fail(f"Not enough arguments (expected 1, got 0)")
    if verb == "metadata":
        sub2 = pos[0]
        pos = pos[1:]
        verb = "metadata-" + sub2
        if not pos:
            raise Fail("Not enough arguments")
    mount, rel = _kv_split(v, pos[0], o["mount"])
    store_kv = v["kv"].setdefault(mount, {})
    ver2 = v["mounts"][mount].get("version", 1) == 2
    mname = mount.rstrip("/")
    data_path = f"{mname}/data/{rel}" if ver2 else f"{mname}/{rel}"
    meta_path = f"{mname}/metadata/{rel}" if ver2 else f"{mname}/{rel}"
    ent = store_kv.get(rel)
    if verb in ("put", "patch"):
        _vcheck(v, info, data_path, "update" if ent else "create")
        new = _parse_kv_args(sess, pos[1:], stdin)
        if not new:
            raise Fail("Must supply data")
        if verb == "patch":
            if not ent or ent["versions"][-1]["deleted"]:
                raise Fail(f"Error patching: no existing data found at {data_path}", 2)
            merged = dict(ent["versions"][-1]["data"])
            merged.update(new)
            new = merged
        if o["cas"] is not None and int(o["cas"]) != (len(ent["versions"]) if ent else 0):
            raise Fail(f"Error writing data to {data_path}: Error making API request.\n\nCode: 400. Errors:\n\n* check-and-set parameter did not match the current version", 2)
        ent = ent or {"versions": []}
        if not ver2:
            ent["versions"] = []
        ent["versions"].append({"data": new, "created": now_iso(), "deleted": None, "destroyed": False})
        store_kv[rel] = ent
        _vsave(sess.store, v)
        if not ver2:
            return f"Success! Data written to: {data_path}"
        return join([f"== Secret Path ==", data_path, "", "======= Metadata =======",
                     table(["Key", "Value"], [["created_time", now_iso()], ["custom_metadata", "<nil>"], ["deletion_time", "n/a"], ["destroyed", "false"], ["version", len(ent["versions"])]], sep="              ")])
    if verb == "get":
        _vcheck(v, info, data_path, "read")
        if not ent:
            raise Fail(f"No value found at {data_path}", 2)
        idx = int(o["version"]) - 1 if o["version"] else len(ent["versions"]) - 1
        if idx < 0 or idx >= len(ent["versions"]):
            raise Fail(f"No value found at {data_path}", 2)
        ver = ent["versions"][idx]
        md = {"created_time": ver["created"], "custom_metadata": "<nil>", "deletion_time": ver["deleted"] or "n/a", "destroyed": str(ver["destroyed"]).lower(), "version": idx + 1}
        if ver["deleted"] or ver["destroyed"]:
            return Result(join(["== Secret Path ==", data_path, "", "====== Metadata ======", table(["Key", "Value"], [[k, x] for k, x in md.items()], sep="    "),
                                "", "(versión borrada: vault kv undelete -versions=N o lee una versión anterior con -version)"]) + "\n", "", 2)
        if not ver2:
            return _fmt_kv(ver["data"], None, o["format"], o["field"])
        return _fmt_kv(ver["data"], md, o["format"], o["field"]) if o["field"] or o["format"] == "json" else join(["== Secret Path ==", data_path, "", _fmt_kv(ver["data"], md)])
    if verb == "list":
        _vcheck(v, info, (f"{mname}/metadata/{rel}" if ver2 else f"{mname}/{rel}").rstrip("/") + "/", "list")
        prefix = rel.rstrip("/") + "/" if rel else ""
        keys = sorted({k[len(prefix):].split("/")[0] + ("/" if "/" in k[len(prefix):] else "") for k in store_kv if k.startswith(prefix)})
        if not keys:
            raise Fail(f"No value found at {meta_path}", 2)
        if o["format"] == "json":
            return json.dumps(keys, indent=2)
        return join(["Keys", "----"] + keys)
    if verb in ("delete", "undelete", "destroy"):
        _vcheck(v, info, data_path if verb == "delete" else f"{mname}/{verb}/{rel}", "delete" if verb == "delete" else "update")
        if not ent:
            raise Fail(f"No value found at {data_path}", 2)
        vers = [int(x) for x in (o["versions"] or str(len(ent["versions"]))).split(",")]
        for n in vers:
            if 1 <= n <= len(ent["versions"]):
                x = ent["versions"][n - 1]
                if verb == "delete":
                    x["deleted"] = now_iso()
                elif verb == "undelete":
                    x["deleted"] = None
                else:
                    x["destroyed"], x["data"] = True, {}
        if not ver2 and verb == "delete":
            del store_kv[rel]
        _vsave(sess.store, v)
        return f"Success! Data {'deleted' if verb == 'delete' else verb + 'd'} (if it existed) at: {data_path}" if verb != "destroy" else f"Success! Data written to: {mname}/destroy/{rel}"
    if verb == "rollback":
        _vcheck(v, info, data_path, "update")
        n = int(o["version"] or 0)
        if not ent or not 1 <= n <= len(ent["versions"]):
            raise Fail("Error: invalid version (usa -version=N)")
        ent["versions"].append({"data": dict(ent["versions"][n - 1]["data"]), "created": now_iso(), "deleted": None, "destroyed": False})
        _vsave(sess.store, v)
        return f"Key              Value\n---              -----\nversion          {len(ent['versions'])}"
    if verb == "metadata-get":
        _vcheck(v, info, meta_path, "read")
        if not ent:
            raise Fail(f"No value found at {meta_path}", 2)
        lines = ["== Metadata Path ==", meta_path, "", "========== Metadata ==========",
                 table(["Key", "Value"], [["cas_required", "false"], ["created_time", ent["versions"][0]["created"]], ["current_version", len(ent["versions"])],
                                          ["max_versions", "0"], ["oldest_version", "1"], ["updated_time", ent["versions"][-1]["created"]]], sep="                     ")]
        for i, x in enumerate(ent["versions"], 1):
            lines += ["", f"====== Version {i} ======", table(["Key", "Value"], [["created_time", x["created"]], ["deletion_time", x["deleted"] or "n/a"], ["destroyed", str(x["destroyed"]).lower()]], sep="              ")]
        return join(lines)
    if verb == "metadata-delete":
        _vcheck(v, info, meta_path, "delete")
        store_kv.pop(rel, None)
        _vsave(sess.store, v)
        return f"Success! Data deleted (if it existed) at: {meta_path}"
    raise Fail(f"Unknown kv subcommand {verb}")


def _vault_secrets(sess, v, info, rest):
    if not rest or rest[0] == "list":
        _vcheck(v, info, "sys/mounts", "read")
        rows = [[m, v["mounts"][m]["type"], f"{v['mounts'][m]['type']}_{sha(m, 8)}", v["mounts"][m].get("description", "") + (" (v2)" if v["mounts"][m].get("version") == 2 else "")] for m in sorted(v["mounts"])]
        return table(["Path", "Type", "Accessor", "Description"], rows)
    if rest[0] == "enable":
        pos, o, _ = parse_flags(rest[1:], values={"path": ["-path"], "version": ["-version"], "description": ["-description"]}, cmd="vault secrets enable")
        if not pos:
            raise Fail("Not enough arguments (expected 1, got 0)")
        typ = pos[0]
        if typ not in ("kv", "kv-v2", "database", "pki", "transit", "aws", "azure", "gcp", "ssh", "totp"):
            raise Fail(f'Error enabling: Error making API request.\n\nCode: 400. Errors:\n\n* plugin not found in the catalog: {typ}', 2)
        path = (o["path"] or (typ if typ != "kv-v2" else "kv")).rstrip("/") + "/"
        _vcheck(v, info, f"sys/mounts/{path.rstrip('/')}", "update")
        if path in v["mounts"]:
            raise Fail(f'Error enabling: Error making API request.\n\nCode: 400. Errors:\n\n* path is already in use at {path}', 2)
        v["mounts"][path] = {"type": "kv" if typ.startswith("kv") else typ, "description": o["description"] or ""}
        if typ.startswith("kv"):
            v["mounts"][path]["version"] = 2 if (typ == "kv-v2" or o["version"] == "2") else 1
        _vsave(sess.store, v)
        return f"Success! Enabled the {typ} secrets engine at: {path}"
    if rest[0] == "disable":
        path = rest[1].rstrip("/") + "/" if len(rest) > 1 else None
        if not path or path not in v["mounts"]:
            raise Fail("Error disabling secrets engine: no matching mount", 2)
        _vcheck(v, info, f"sys/mounts/{path.rstrip('/')}", "delete")
        del v["mounts"][path]
        v["kv"].pop(path, None)
        _vsave(sess.store, v)
        return f"Success! Disabled the secrets engine (if it existed) at: {path}"
    raise Fail(f"Unknown secrets subcommand {rest[0]}")


def _vault_auth(sess, v, info, rest):
    if not rest or rest[0] == "list":
        return table(["Path", "Type", "Accessor", "Description", "Version"], [[p, a["type"], f"auth_{a['type']}_{sha(p, 8)}", "", "n/a"] for p, a in sorted(v["auth"].items())])
    if rest[0] == "enable":
        pos, o, _ = parse_flags(rest[1:], values={"path": ["-path"], "description": ["-description"]}, cmd="vault auth enable")
        if not pos:
            raise Fail("Not enough arguments (expected 1, got 0)")
        typ = pos[0]
        if typ not in ("kubernetes", "userpass", "approle", "jwt", "oidc", "ldap", "cert", "aws", "azure", "gcp"):
            raise Fail(f"Error enabling {typ} auth: Error making API request.\n\nCode: 400. Errors:\n\n* plugin not found in the catalog: {typ}", 2)
        path = (o["path"] or typ).rstrip("/") + "/"
        _vcheck(v, info, f"sys/auth/{path.rstrip('/')}", "sudo")
        if path in v["auth"]:
            raise Fail(f"Error enabling {typ} auth: Error making API request.\n\nCode: 400. Errors:\n\n* path is already in use at {path}", 2)
        v["auth"][path] = {"type": typ, "config": {}, "roles": {}}
        _vsave(sess.store, v)
        return f"Success! Enabled {typ} auth method at: {path}"
    if rest[0] == "disable":
        path = rest[1].rstrip("/") + "/" if len(rest) > 1 else ""
        v["auth"].pop(path, None)
        _vsave(sess.store, v)
        return f"Success! Disabled the auth method (if it existed) at: {path}"
    raise Fail(f"Unknown auth subcommand {rest[0]}")


def _vault_policy(sess, v, info, rest, stdin):
    if not rest or rest[0] == "list":
        _vcheck(v, info, "sys/policies/acl", "list")
        return join(sorted(v["policies"]))
    verb = rest[0]
    if verb == "read":
        if len(rest) < 2 or rest[1] not in v["policies"]:
            raise Fail(f"No policy named: {rest[1] if len(rest) > 1 else ''}", 2)
        _vcheck(v, info, f"sys/policies/acl/{rest[1]}", "read")
        return v["policies"][rest[1]] or "(policy root: todos los permisos)"
    if verb == "write":
        if len(rest) < 3:
            raise Fail("Not enough arguments (expected 2, got %d)\nUsage: vault policy write NAME PATH|-" % (len(rest) - 1))
        name, src = rest[1], rest[2]
        _vcheck(v, info, f"sys/policies/acl/{name}", "update")
        text = stdin if src == "-" else sess.wvfs().read(sess.path(src), "vault")
        _parse_policy(text)
        if name == "root":
            raise Fail("Error uploading policy: cannot update \"root\" policy", 2)
        v["policies"][name] = text
        _vsave(sess.store, v)
        return f"Success! Uploaded policy: {name}"
    if verb == "delete":
        name = rest[1] if len(rest) > 1 else ""
        _vcheck(v, info, f"sys/policies/acl/{name}", "delete")
        if name in ("root", "default"):
            raise Fail(f'Error deleting {name}: cannot delete "{name}" policy', 2)
        v["policies"].pop(name, None)
        _vsave(sess.store, v)
        return f"Success! Deleted policy: {name}"
    raise Fail(f"Unknown policy subcommand {verb}")


def _vault_rw(sess, v, info, verb, rest, stdin):
    pos, o, _ = parse_flags(rest, values={"format": ["-format"], "field": ["-field"]}, bools={"f": ["-f", "-force"]}, cmd=f"vault {verb}")
    if not pos:
        raise Fail("Not enough arguments (expected 1, got 0)")
    path = pos[0].strip("/")
    data = _parse_kv_args(sess, pos[1:], stdin)
    m = re.fullmatch(r"auth/([^/]+)/(config|role/([^/]+)|users/([^/]+)|login)", path)
    if m:
        apath = m.group(1) + "/"
        if apath not in v["auth"]:
            raise Fail(f"Error {'writing' if verb == 'write' else 'reading'} {path}: Error making API request.\n\nCode: 404. Errors:\n\n* no handler for route \"{path}\". route entry not found.", 2)
        a = v["auth"][apath]
        cap = {"write": "update", "read": "read", "delete": "delete", "list": "list"}[verb]
        _vcheck(v, info, path, cap)
        if m.group(2) == "config":
            if verb == "write":
                a["config"].update(data)
                _vsave(sess.store, v)
                return f"Success! Data written to: {path}"
            return table(["Key", "Value"], [[k, x] for k, x in a["config"].items()], sep="    ")
        if m.group(3) or m.group(4):
            key = m.group(3) or m.group(4)
            coll = a.setdefault("roles", {}) if m.group(3) else v["userpass"]
            if verb == "write":
                if a["type"] == "kubernetes":
                    for req in ("bound_service_account_names", "bound_service_account_namespaces"):
                        if req not in data and req not in coll.get(key, {}):
                            raise Fail(f"Error writing data to {path}: Error making API request.\n\nCode: 400. Errors:\n\n* \"{req}\" can not be empty", 2)
                cur = coll.get(key, {})
                cur.update(data)
                if "policies" in data or "token_policies" in data:
                    cur["policies"] = [p.strip() for p in (data.get("policies") or data.get("token_policies")).split(",")]
                coll[key] = cur
                _vsave(sess.store, v)
                return f"Success! Data written to: {path}"
            if verb == "delete":
                coll.pop(key, None)
                _vsave(sess.store, v)
                return f"Success! Data deleted (if it existed) at: {path}"
            if key not in coll:
                raise Fail(f"No value found at {path}", 2)
            return table(["Key", "Value"], [[k, x if not isinstance(x, list) else json.dumps(x)] for k, x in coll[key].items() if k != "password"], sep="    ")
    if verb == "list":
        m2 = re.fullmatch(r"auth/([^/]+)/(role|users)", path)
        if m2:
            a = v["auth"].get(m2.group(1) + "/")
            if not a:
                raise Fail(f"No value found at {path}", 2)
            return join(["Keys", "----"] + sorted((a.get("roles") if m2.group(2) == "role" else v["userpass"]) or {}))
    tm = re.fullmatch(r"transit/(keys|encrypt|decrypt)/([^/]+)", path)
    if tm and "transit/" in v["mounts"]:
        _vcheck(v, info, path, "update" if verb == "write" else "read")
        keys = v["transit"]
        kname = tm.group(2)
        if tm.group(1) == "keys":
            if verb == "write":
                keys.setdefault(kname, {"type": data.get("type", "aes256-gcm96"), "latest_version": 1})
                _vsave(sess.store, v)
                return f"Success! Data written to: {path}" if "rotate" not in path else ""
            if kname not in keys:
                raise Fail(f"No value found at {path}", 2)
            return table(["Key", "Value"], [["type", keys[kname]["type"]], ["latest_version", keys[kname]["latest_version"]], ["exportable", "false"]], sep="    ")
        if kname not in keys:
            raise Fail(f"Error writing data to {path}: Error making API request.\n\nCode: 400. Errors:\n\n* encryption key not found", 2)
        if tm.group(1) == "encrypt":
            pt = data.get("plaintext", "")
            try:
                base64.b64decode(pt, validate=True)
            except Exception:
                raise Fail(f"Error writing data to {path}: Error making API request.\n\nCode: 400. Errors:\n\n* failed to base64-decode plaintext (usa plaintext=$(base64 <<< \"texto\"))", 2)
            ct = "vault:v1:" + base64.b64encode(bytes(b ^ 0x5A for b in (kname + "|" + pt).encode())).decode()
            return o["field"] and ct if o["field"] == "ciphertext" else table(["Key", "Value"], [["ciphertext", ct], ["key_version", 1]], sep="            ")
        ct = data.get("ciphertext", "")
        try:
            raw = bytes(b ^ 0x5A for b in base64.b64decode(ct.split(":", 2)[2])).decode()
            k_, pt = raw.split("|", 1)
            assert k_ == kname
        except Exception:
            raise Fail(f"Error writing data to {path}: Error making API request.\n\nCode: 400. Errors:\n\n* cipher: message authentication failed", 2)
        return pt if o["field"] == "plaintext" else table(["Key", "Value"], [["plaintext", pt]], sep="           ")
    # lectura genérica de un KV v1/v2
    mnt = _mount_of(v, path)
    if mnt and v["mounts"][mnt]["type"] == "kv":
        rel = path[len(mnt):]
        if v["mounts"][mnt].get("version") == 2 and rel.startswith("data/"):
            rel = rel[5:]
        ent = v["kv"].get(mnt, {}).get(rel)
        _vcheck(v, info, path, "read")
        if not ent:
            raise Fail(f"No value found at {path}", 2)
        return _fmt_kv(ent["versions"][-1]["data"], None, o["format"], o["field"])
    if path.startswith("sys/"):
        _vcheck(v, info, path, "read")
        return table(["Key", "Value"], [["path", path]], sep="    ")
    raise Fail(f"Error {'writing' if verb == 'write' else 'reading'} {path}: Error making API request.\n\nCode: 404. Errors:\n\n* no handler for route \"{path}\"", 2)


def vault_read_for_k8s(store, role, sa, ns, mount_path, key, prop=None, version=None):
    """Lo que haría el provider vault de ESO: login con el JWT de la SA y lectura KV v2."""
    v = _vault(store)
    if not v:
        return None, "vault no disponible"
    if v["sealed"]:
        return None, "Vault is sealed"
    a = v["auth"].get((mount_path or "kubernetes").rstrip("/") + "/")
    if not a or a["type"] != "kubernetes":
        return None, f'error from Vault: Code: 400. no handler for route "auth/{mount_path or "kubernetes"}/login" (vault auth enable kubernetes)'
    if not a["config"].get("kubernetes_host"):
        return None, "error from Vault: Code: 500. Errors: * could not load backend configuration (vault write auth/kubernetes/config kubernetes_host=https://kubernetes.default.svc)"
    r = a.get("roles", {}).get(role)
    if not r:
        return None, f'error from Vault: Code: 400. Errors: * invalid role name "{role}"'
    names = [x.strip() for x in str(r.get("bound_service_account_names", "")).split(",")]
    nss = [x.strip() for x in str(r.get("bound_service_account_namespaces", "")).split(",")]
    if not ("*" in names or sa in names) or not ("*" in nss or ns in nss):
        return None, f"error from Vault: Code: 403. Errors: * service account name not authorized ({ns}/{sa} no está en bound_service_account_names/namespaces del rol {role})"
    info = {"policies": ["default"] + r.get("policies", [])}
    return _kv_read_with(v, info, key, prop, version)


def _kv_read_with(v, info, key, prop=None, version=None, mount="secret/"):
    mname = mount.rstrip("/")
    if not _allowed(v, info, f"{mname}/data/{key}", "read"):
        return None, f"error from Vault: Code: 403. Errors: * 1 error occurred: * permission denied (política sin read en {mname}/data/{key})"
    ent = v["kv"].get(mount, {}).get(key)
    if not ent:
        return None, f"Secret does not exist (no hay datos en {mname}/data/{key})"
    ver = ent["versions"][int(version) - 1] if version else ent["versions"][-1]
    if ver["deleted"] or ver["destroyed"]:
        return None, "Secret does not exist (versión borrada)"
    if prop:
        if prop not in ver["data"]:
            return None, f'key "{key}" does not have property "{prop}"'
        return ver["data"][prop], None
    return ver["data"], None


# ====================================================================== External Secrets (controlador)
@P.controller
def eso_controller(store, cluster):
    ess = store.list("ExternalSecret", None, cluster)
    stores_ = store.list("SecretStore", None, cluster) + store.list("ClusterSecretStore", "", cluster)
    if not ess and not stores_:
        return
    if not (_has_deploy(store, cluster, "external-secrets") or _ocp_csv(store, cluster, "external-secrets-operator")):
        return
    eso_ns = next((d["_ns"] for d in store.list("Deployment", None, cluster) if d["_name"] == "external-secrets"), "external-secrets")

    def check_store(ss):
        vp = (ss.get("spec", {}).get("provider") or {}).get("vault")
        if not vp:
            return None, "InvalidProviderConfig", "proveedor no soportado en el simulador (usa provider.vault)"
        if vp.get("server", "").rstrip("/") != VAULT_ADDR:
            return None, "InvalidProviderConfig", f'unable to create client: dial tcp: lookup {vp.get("server", "").split("//")[-1].split(":")[0]}: no such host'
        if vp.get("version", "v2") != "v2":
            return vp, "Valid", "store validated"
        return vp, "Valid", "store validated"

    for ss in stores_:
        vp, reason, msg = check_store(ss)
        st = ss.setdefault("status", {})
        new = {"conditions": [{"type": "Ready", "status": "True" if reason == "Valid" else "False", "reason": reason, "message": msg}], "capabilities": "ReadWrite"}
        if vp and reason == "Valid":
            auth = vp.get("auth", {})
            if "kubernetes" in auth:
                k = auth["kubernetes"]
                sa = (k.get("serviceAccountRef") or {}).get("name", "external-secrets")
                ns = (k.get("serviceAccountRef") or {}).get("namespace") or (ss["_ns"] if ss["kind"] == "SecretStore" else eso_ns)
                _, err = vault_read_for_k8s(store, k.get("role"), sa, ns, k.get("mountPath"), "__probe__")
                if err and "Secret does not exist" not in err and "permission denied" not in err:
                    new["conditions"][0].update(status="False", reason="InvalidProviderConfig", message=f"unable to log in with Kubernetes auth: {err}")
            elif "tokenSecretRef" in auth:
                ref = auth["tokenSecretRef"]
                sec = store.get("Secret", ref.get("name"), ref.get("namespace") or ss["_ns"], cluster)
                v = _vault(store)
                tok = b64d(sec["data"].get(ref.get("key", "token"), "")) if sec else None
                if not tok or (tok != v["root_token"] and tok not in v["tokens"]):
                    new["conditions"][0].update(status="False", reason="InvalidProviderConfig", message="unable to log in to Vault: invalid token (tokenSecretRef)")
            else:
                new["conditions"][0].update(status="False", reason="InvalidProviderConfig", message="no auth method configured")
        if st.get("conditions") != new["conditions"]:
            ss["status"] = new
            store.put(ss["kind"], ss["_name"], ss, ss["_ns"], cluster)

    for es in ess:
        sp = es.get("spec", {})
        ref = sp.get("secretStoreRef", {})
        kind = ref.get("kind", "SecretStore")
        ss = store.get(kind, ref.get("name"), es["_ns"] if kind == "SecretStore" else "", cluster)
        st = es.setdefault("status", {})
        err, data = None, {}
        if not ss:
            err = ("SecretSyncedError", f'could not get store: {kind} "{ref.get("name")}" not found')
        elif P.cond(ss, "Ready") != "True":
            err = ("SecretSyncedError", f"could not get provider client: store {ref.get('name')} not ready")
        else:
            vp = ss["spec"]["provider"]["vault"]
            auth = vp.get("auth", {})
            mount = vp.get("path", "secret").rstrip("/") + "/"

            def fetch(key, prop=None, version=None):
                if "kubernetes" in auth:
                    k = auth["kubernetes"]
                    sa = (k.get("serviceAccountRef") or {}).get("name", "external-secrets")
                    ns = (k.get("serviceAccountRef") or {}).get("namespace") or (ss["_ns"] if kind == "SecretStore" else eso_ns)
                    v = _vault(store)
                    if mount not in v["mounts"]:
                        return None, f"no hay un secrets engine KV en {mount}"
                    val, e = vault_read_for_k8s(store, k.get("role"), sa, ns, k.get("mountPath"), key.replace(mount, "", 1).strip("/"), prop, version)
                    return val, e
                v = _vault(store)
                tok_ref = auth["tokenSecretRef"]
                sec = store.get("Secret", tok_ref.get("name"), tok_ref.get("namespace") or es["_ns"], cluster)
                tok = b64d(sec["data"].get(tok_ref.get("key", "token"), ""))
                info = {"policies": ["root"]} if tok == v["root_token"] else v["tokens"].get(tok, {"policies": []})
                return _kv_read_with(v, info, key.strip("/"), prop, version, mount)
            for item in sp.get("data", []):
                rr = item.get("remoteRef", {})
                val, e = fetch(rr.get("key", ""), rr.get("property"), rr.get("version"))
                if e:
                    err = ("SecretSyncedError", f"error processing spec.data[{sp['data'].index(item)}] (key: {rr.get('key')}), err: {e}")
                    break
                data[item.get("secretKey")] = val if isinstance(val, str) else json.dumps(val)
            if not err:
                for item in sp.get("dataFrom", []):
                    key = (item.get("extract") or {}).get("key")
                    val, e = fetch(key or "")
                    if e:
                        err = ("SecretSyncedError", f"error processing spec.dataFrom (key: {key}), err: {e}")
                        break
                    data.update(val)
        if err:
            new = [{"type": "Ready", "status": "False", "reason": err[0], "message": err[1]}]
        else:
            tgt = (sp.get("target") or {}).get("name") or es["_name"]
            cur = store.get("Secret", tgt, es["_ns"], cluster)
            enc = {k: b64e(x) for k, x in data.items()}
            if (sp.get("target") or {}).get("creationPolicy") == "Merge" and not cur:
                new = [{"type": "Ready", "status": "False", "reason": "SecretSyncedError", "message": f'secret "{tgt}" not found (creationPolicy Merge)'}]
            else:
                if not cur or cur.get("data") != enc:
                    sec = cur or {"apiVersion": "v1", "kind": "Secret", "metadata": meta(tgt, es["_ns"], {"reconcile.external-secrets.io/managed": "true"}), "type": "Opaque"}
                    if (sp.get("target") or {}).get("creationPolicy") == "Merge":
                        sec.setdefault("data", {}).update(enc)
                    else:
                        sec["data"] = enc
                        sec["metadata"]["ownerReferences"] = [{"apiVersion": "external-secrets.io/v1beta1", "kind": "ExternalSecret", "name": es["_name"], "controller": True}]
                    store.put("Secret", tgt, sec, es["_ns"], cluster)
                new = [{"type": "Ready", "status": "True", "reason": "SecretSynced", "message": "Secret was synced"}]
                st["refreshTime"] = now_iso()
                st["syncedResourceVersion"] = "1-" + sha(json.dumps(enc, sort_keys=True), 32)
        if st.get("conditions") != new:
            st["conditions"] = new
            store.put("ExternalSecret", es["_name"], es, es["_ns"], cluster)
            if err:
                k8s.emit_event(store, cluster, es["_ns"], "ExternalSecret", es["_name"], "Warning", "UpdateFailed", err[1])
            else:
                k8s.emit_event(store, cluster, es["_ns"], "ExternalSecret", es["_name"], "Normal", "Updated", "Updated Secret")


# ====================================================================== Sealed Secrets
def _sealing_key(store, cluster):
    k = store.get("sealedsecrets.key", cluster)
    if not k:
        k = {"key": sha(f"sealing{store.uid}{cluster}{random.random()}", 40), "created": now_iso()}
        k["id"] = sha(k["key"], 12)
        store.put("sealedsecrets.key", cluster, k)
    return k


def _xor(data, key):
    kb = key.encode()
    return bytes(b ^ kb[i % len(kb)] for i, b in enumerate(data))


def _seal(key, scope, ns, name, value):
    payload = json.dumps({"s": scope, "ns": ns if scope != "cluster-wide" else "", "n": name if scope == "strict" else "", "v": value}).encode()
    blob = key["id"].encode() + b":" + _xor(payload, key["key"])
    return "AgB" + base64.b64encode(blob).decode()


def _unseal(store, cluster, enc, ns, name):
    try:
        raw = base64.b64decode(enc[3:])
        kid, body = raw.split(b":", 1)
    except Exception:
        return None, "illegal base64 data / formato SealedSecret inválido"
    key = store.get("sealedsecrets.key", cluster)
    if not key or key["id"].encode() != kid:
        return None, "no key could decrypt secret (¿cifrado con el certificado de otro clúster?)"
    try:
        p = json.loads(_xor(body, key["key"]).decode())
    except Exception:
        return None, "no key could decrypt secret"
    if (p["s"] in ("strict", "namespace-wide") and p["ns"] != ns) or (p["s"] == "strict" and p["n"] != name):
        return None, "no key could decrypt secret (scope strict: el nombre/namespace no coincide con los usados al sellar)"
    return p["v"], None


def _cert_pem(key, cluster):
    body = base64.b64encode(f"sealed-secrets {cluster} KEYID:{key['id']} {sha(key['key'], 40)}".encode() * 4).decode()
    return "-----BEGIN CERTIFICATE-----\n" + "\n".join(body[i:i + 64] for i in range(0, len(body), 64)) + "\n-----END CERTIFICATE-----\n"


def _key_from_cert(store, text):
    try:
        b = base64.b64decode("".join(l_ for l_ in text.splitlines() if not l_.startswith("-----")))
        kid = re.search(rb"KEYID:(\w+)", b).group(1).decode()
    except Exception:
        raise Fail("error: failed to parse certificate: no es un PEM de sealed-secrets válido")
    for k in store.list("sealedsecrets.key"):
        if k["id"] == kid:
            return k
    raise Fail("error: cannot fetch certificate: clave desconocida")


@P.controller
def sealed_controller(store, cluster):
    sss = store.list("SealedSecret", None, cluster)
    if not sss or not _has_deploy(store, cluster, "sealed-secrets-controller", "kube-system"):
        return
    for s in sss:
        tpl = (s.get("spec") or {}).get("template") or {}
        data, err = {}, None
        for k, enc in ((s.get("spec") or {}).get("encryptedData") or {}).items():
            val, e = _unseal(store, cluster, enc, s["_ns"], s["_name"])
            if e:
                err = e
                break
            data[k] = val
        if err:
            new = [{"type": "Synced", "status": "False", "reason": "ErrUnsealFailed", "message": err}]
        else:
            name = s["_name"]
            sec = {"apiVersion": "v1", "kind": "Secret", "metadata": meta(name, s["_ns"], (tpl.get("metadata") or {}).get("labels"), None, (tpl.get("metadata") or {}).get("annotations")),
                   "type": tpl.get("type", "Opaque"), "data": {k: b64e(v_) for k, v_ in data.items()}}
            sec["metadata"]["ownerReferences"] = [{"apiVersion": "bitnami.com/v1alpha1", "kind": "SealedSecret", "name": name, "controller": True}]
            cur = store.get("Secret", name, s["_ns"], cluster)
            if cur and not any(o.get("kind") == "SealedSecret" for o in cur["metadata"].get("ownerReferences", [])):
                new = [{"type": "Synced", "status": "False", "reason": "ErrUpdateFailed", "message": f'Resource "{name}" already exists and is not managed by SealedSecret'}]
            else:
                if not cur or cur.get("data") != sec["data"]:
                    store.put("Secret", name, sec, s["_ns"], cluster)
                new = [{"type": "Synced", "status": "True", "reason": "", "message": ""}]
        if (s.get("status") or {}).get("conditions") != new:
            s["status"] = {"conditions": new, "observedGeneration": 1}
            store.put("SealedSecret", s["_name"], s, s["_ns"], cluster)
            if err:
                k8s.emit_event(store, cluster, s["_ns"], "SealedSecret", s["_name"], "Warning", "ErrUnsealFailed", f"Failed to unseal: {err}")
            else:
                k8s.emit_event(store, cluster, s["_ns"], "SealedSecret", s["_name"], "Normal", "Unsealed", "SealedSecret unsealed successfully")


@command("kubeseal", help="Cifra Secrets en SealedSecrets (Bitnami) con la clave pública del clúster", area=A,
         usage="kubectl create secret generic x --from-literal=k=v --dry-run=client -o yaml | kubeseal -o yaml > sealed.yaml | kubeseal --fetch-cert")
def kubeseal(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"o": ["-o", "--format"], "cert": ["--cert"], "scope": ["--scope"], "controller-name": ["--controller-name"],
                                          "controller-namespace": ["--controller-namespace"], "name": ["--name"], "n": ["-n", "--namespace"], "from-file": ["--from-file"],
                                          "context": ["--context"], "merge-into": ["--merge-into"], "w": ["-w", "--sealed-secret-file"], "f": ["-f", "--secret-file"]},
                            bools={"fetch-cert": ["--fetch-cert"], "raw": ["--raw"], "validate": ["--validate"], "allow-empty-data": ["--allow-empty-data"], "version": ["--version"]},
                            cmd="kubeseal")
    if o["version"]:
        return "kubeseal version: 0.26.3"
    store = sess.store
    scope = o["scope"] or "strict"
    if scope not in ("strict", "namespace-wide", "cluster-wide"):
        raise Fail(f'error: unsupported scope "{scope}" (strict, namespace-wide, cluster-wide)')
    ctrl_ns = o["controller-namespace"] or "kube-system"
    ctrl = o["controller-name"] or "sealed-secrets-controller"

    def cluster_key():
        cluster = sess.require_context(o["context"])
        if not store.get("Deployment", ctrl, ctrl_ns, cluster):
            raise Fail(f'error: cannot fetch certificate: services "{ctrl}" not found (¿controlador instalado en {ctrl_ns} de {cluster}? usa --controller-name/--controller-namespace)')
        return _sealing_key(store, cluster), cluster
    if o["fetch-cert"]:
        k, cl = cluster_key()
        return _cert_pem(k, cl)
    if o["cert"]:
        key = _key_from_cert(store, sess.wvfs().read(sess.path(o["cert"]), "kubeseal"))
        cluster = None
    else:
        key, cluster = cluster_key()
    if o["validate"]:
        text = stdin if not o["f"] else sess.wvfs().read(sess.path(o["f"]))
        docs = kz.load_yaml_docs(text or "", "stdin")
        cl = sess.require_context(o["context"])
        for d in docs:
            for k_, enc in (d.get("spec", {}).get("encryptedData") or {}).items():
                _, e = _unseal(store, cl, enc, d["metadata"].get("namespace") or sess.namespace(cl), d["metadata"]["name"])
                if e:
                    raise Fail(f"error: unable to decrypt sealed secret: {e}")
        return ""
    if o["raw"]:
        ns = o["n"] or (sess.namespace(cluster) if cluster else None)
        if scope != "cluster-wide" and not ns:
            raise Fail("error: must provide the --namespace flag with --raw and --scope strict")
        if scope == "strict" and not o["name"]:
            raise Fail("error: must provide the --name flag with --raw and --scope strict")
        if o["from-file"]:
            val = sess.wvfs().read(sess.path(o["from-file"]), "kubeseal")
        else:
            val = (stdin or "").rstrip("\n") if stdin is not None else ""
        return _seal(key, scope, ns, o["name"], val)
    text = stdin if not o["f"] else sess.wvfs().read(sess.path(o["f"]), "kubeseal")
    if not (text or "").strip():
        raise Fail("error: no se ha recibido ningún Secret por stdin (kubectl create secret ... --dry-run=client -o yaml | kubeseal)")
    try:
        docs = kz.load_yaml_docs(text, "stdin")
    except Fail:
        try:
            docs = [json.loads(text)]
        except ValueError:
            raise Fail("error: couldn't get version/kind; json parse error")
    sec = docs[0]
    if sec.get("kind") != "Secret":
        raise Fail(f'error: Secret expected, got "{sec.get("kind")}"')
    name = sec["metadata"].get("name")
    ns = sec["metadata"].get("namespace") or (sess.namespace(cluster) if cluster else "default")
    data = {k: b64d(v_) for k, v_ in (sec.get("data") or {}).items()}
    data.update({k: str(v_) for k, v_ in (sec.get("stringData") or {}).items()})
    if not data and not o["allow-empty-data"]:
        raise Fail("error: Secret.data is empty in input Secret, assuming this is an error and aborting. To work with empty data, --allow-empty-data can be used.")
    ann = {}
    if scope == "namespace-wide":
        ann["sealedsecrets.bitnami.com/namespace-wide"] = "true"
    elif scope == "cluster-wide":
        ann["sealedsecrets.bitnami.com/cluster-wide"] = "true"
    ss = {"apiVersion": "bitnami.com/v1alpha1", "kind": "SealedSecret", "metadata": {"name": name, "namespace": ns, "creationTimestamp": None, **({"annotations": ann} if ann else {})},
          "spec": {"encryptedData": {k: _seal(key, scope, ns, name, v_) for k, v_ in data.items()},
                   "template": {"metadata": {"name": name, "namespace": ns, "creationTimestamp": None, **({"annotations": ann} if ann else {})}, "type": sec.get("type", "Opaque")}}}
    if o["merge-into"]:
        p = sess.path(o["merge-into"])
        cur = yaml.safe_load(sess.wvfs().read(p))
        cur["spec"]["encryptedData"].update(ss["spec"]["encryptedData"])
        sess.wvfs().write(p, yaml.safe_dump(cur, sort_keys=False), owner=sess.username)
        return ""
    out = yaml.safe_dump(ss, sort_keys=False) if (o["o"] or "json") == "yaml" else json.dumps(ss, indent=2)
    if o["w"]:
        sess.wvfs().write(sess.path(o["w"]), out, owner=sess.username)
        return ""
    return out


# ====================================================================== Velero
SKIP_KINDS = {"Pod", "Event", "ReplicaSet", "Endpoints", "Backup", "Restore", "Schedule", "BackupStorageLocation"}


def _expires(b):
    ttl = (b.get("spec") or {}).get("ttl", "720h0m0s")
    m = re.match(r"(\d+)h", ttl)
    hours = int(m.group(1)) if m else 720
    import datetime as _dt
    exp = parse_ts(b["metadata"].get("creationTimestamp")) + _dt.timedelta(hours=hours)
    left = (exp - parse_ts(now_iso())).days
    return f"{left}d" if left >= 0 else "expired"


def _velero_ctx(sess, o):
    cluster = sess.require_context(o.get("kubecontext"))
    if not sess.store.get("Deployment", "velero", "velero", cluster):
        raise Fail(f'An error occurred: namespaces "velero" not found (Velero no está instalado en {cluster})')
    return cluster


def _snapshot(store, cluster, inc_ns, exc_ns, inc_res, selector):
    rows = store.conn.execute("SELECT kind, namespace, name, data FROM cmd_resources WHERE user_id=? AND cluster=?", (store.uid, cluster)).fetchall()
    items = []
    sel = k8s.parse_selector(selector) if selector else None
    for kind, ns, name, data in rows:
        if kind in SKIP_KINDS or "." in kind or kind == "Cluster":
            continue
        d = json.loads(data)
        if kind == "Namespace":
            if (inc_ns == ["*"] and name not in exc_ns) or name in inc_ns:
                items.append({"kind": kind, "ns": "", "name": name, "data": d})
            continue
        try:
            namespaced = k8s.resolve_kind(kind)[1]
        except Fail:
            continue
        if not namespaced:
            if kind in ("PersistentVolume",) and inc_ns != ["*"]:
                claim = (d.get("spec", {}).get("claimRef") or {}).get("namespace")
                if claim not in inc_ns:
                    continue
            elif inc_ns != ["*"]:
                continue
        elif (inc_ns != ["*"] and ns not in inc_ns) or ns in exc_ns:
            continue
        plural = k8s.resolve_kind(kind)[3]
        if inc_res and not any(r in (plural, kind.lower(), k8s.resolve_kind(kind)[0].lower()) or plural.startswith(r) for r in inc_res):
            continue
        if sel and not k8s.selector_match((d.get("metadata") or {}).get("labels") or {}, sel):
            continue
        if kind == "Secret" and name.startswith("default-token"):
            continue
        items.append({"kind": kind, "ns": ns, "name": name, "data": d})
    return items


def _velero_schedules(store, cluster):
    for s in store.list("Schedule", "velero", cluster):
        cron = s["spec"]["schedule"]
        last = s.get("status", {}).get("lastBackup") or s["metadata"]["creationTimestamp"]
        el = seconds_since(last)
        period = 3600 if cron.split()[1] == "*" else 86400 if cron.split()[4] == "*" else 7 * 86400
        if s["spec"].get("paused"):
            continue
        n = min(3, el // period)
        for i in range(n, 0, -1):
            ts = ago_iso(int(el - (n - i + 1) * period) if el > period else 0)
            bname = f"{s['_name']}-{ts.replace('-', '').replace(':', '').replace('T', '')[:14]}"
            _create_backup(store, cluster, bname, s["spec"]["template"], schedule=s["_name"])
        if n:
            s.setdefault("status", {})["lastBackup"] = now_iso()
            s["status"]["phase"] = "Enabled"
            store.put("Schedule", s["_name"], s, "velero", cluster)


def _create_backup(store, cluster, name, tpl, schedule=None):
    inc = tpl.get("includedNamespaces") or ["*"]
    exc = tpl.get("excludedNamespaces") or []
    items = _snapshot(store, cluster, inc, exc + (["velero"] if inc == ["*"] else []), tpl.get("includedResources") or [], tpl.get("labelSelector"))
    missing = [n for n in inc if n != "*" and not store.get("Namespace", n, "", cluster)]
    vols = [it for it in items if it["kind"] == "PersistentVolumeClaim"] if tpl.get("snapshotVolumes", True) else []
    b = {"apiVersion": "velero.io/v1", "kind": "Backup", "metadata": meta(name, "velero", {"velero.io/schedule-name": schedule} if schedule else {}),
         "spec": {**tpl, "storageLocation": tpl.get("storageLocation", "default"), "ttl": tpl.get("ttl", "720h0m0s")},
         "status": {"phase": "Completed" if items else ("PartiallyFailed" if missing else "Completed"), "startTimestamp": now_iso(), "completionTimestamp": now_iso(),
                    "progress": {"itemsBackedUp": len(items), "totalItems": len(items)}, "volumeSnapshotsAttempted": len(vols), "volumeSnapshotsCompleted": len(vols),
                    "errors": 0, "warnings": len(missing), "expiration": None, "version": 1, "formatVersion": "1.1.0"},
         "x-sim": {"items": items, "missing_ns": missing}}
    store.put("Backup", name, b, "velero", cluster)
    return b


@command("velero", help="Backup y restauración de recursos de Kubernetes (backup, restore, schedule, backup-location)", area=A,
         usage="velero backup create web-bk --include-namespaces web | velero restore create --from-backup web-bk | velero schedule create diario --schedule='0 3 * * *'")
def velero(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["Velero is a tool for managing disaster recovery, specifically for Kubernetes cluster resources (simulado v1.13.2).", "",
                     "Available Commands:", "  backup          Work with backups", "  backup-location Work with backup storage locations",
                     "  restore         Work with restores", "  schedule        Work with schedules", "  version         Print the velero version and associated image"])
    if not sess.store.get("platform.extras", "platops"):
        P.run_world_extras(sess.conn, sess.uid, sess.username)
    sub, rest = args[0], args[1:]
    store = sess.store
    if sub == "version":
        return "Client:\n\tVersion: v1.13.2\n\tGit commit: 4d961fb6fec384ed7f3c1b7c65c818106107f5a6\nServer:\n\tVersion: v1.13.2"
    if sub in ("get", "describe", "create", "delete", "logs") and rest:
        sub, rest = rest[0], [sub] + rest[1:]
    gl, go, _ = parse_flags(rest, values={"kubecontext": ["--kubecontext"], "n": ["-n", "--namespace"]}, allow_unknown=True, cmd="velero")
    cluster = _velero_ctx(sess, go)
    rest = [a for a in rest]
    _velero_schedules(store, cluster)
    if sub == "backup-location":
        bsls = store.list("BackupStorageLocation", "velero", cluster)
        return table(["NAME", "PROVIDER", "BUCKET/PREFIX", "PHASE", "LAST VALIDATED", "ACCESS MODE", "DEFAULT"],
                     [[b["_name"], b["spec"]["provider"], b["spec"]["objectStorage"]["bucket"], b["status"]["phase"], b["status"]["lastValidationTime"], "ReadWrite", str(b["spec"].get("default", False)).lower()] for b in bsls])
    if sub in ("backup", "backups"):
        return _velero_backup(sess, cluster, rest)
    if sub in ("restore", "restores"):
        return _velero_restore(sess, cluster, rest)
    if sub in ("schedule", "schedules"):
        return _velero_schedule(sess, cluster, rest)
    raise Fail(f'Error: unknown command "{sub}" for "velero"')


def _split_list(x):
    return [i.strip() for i in (x or "").split(",") if i.strip()]


def _velero_backup(sess, cluster, rest):
    store = sess.store
    verb = rest[0] if rest else "get"
    pos, o, _ = parse_flags(rest[1:], values={"inc-ns": ["--include-namespaces"], "exc-ns": ["--exclude-namespaces"], "inc-res": ["--include-resources"], "ttl": ["--ttl"],
                                               "l": ["-l", "--selector"], "from-schedule": ["--from-schedule"], "o": ["-o", "--output"], "kubecontext": ["--kubecontext"],
                                               "storage-location": ["--storage-location"], "snapshot-volumes": ["--snapshot-volumes"]},
                            bools={"details": ["--details"], "wait": ["--wait"], "confirm": ["--confirm"], "all": ["--all"], "default-volumes-to-fs-backup": ["--default-volumes-to-fs-backup"]},
                            cmd="velero backup")
    if verb == "create":
        if not pos:
            raise Fail("An error occurred: backup name is required")
        name = pos[0]
        if store.get("Backup", name, "velero", cluster):
            raise Fail(f'An error occurred: backups.velero.io "{name}" already exists')
        sess.can_write(cluster, "create", "backups.velero.io")
        if o["from-schedule"]:
            s = store.get("Schedule", o["from-schedule"], "velero", cluster)
            if not s:
                raise Fail(f'An error occurred: schedules.velero.io "{o["from-schedule"]}" not found')
            tpl = dict(s["spec"]["template"])
        else:
            tpl = {"includedNamespaces": _split_list(o["inc-ns"]) or ["*"], "excludedNamespaces": _split_list(o["exc-ns"]), "includedResources": _split_list(o["inc-res"]),
                   "ttl": o["ttl"] or "720h0m0s", "snapshotVolumes": o["snapshot-volumes"] != "false"}
            if o["l"]:
                tpl["labelSelector"] = o["l"]
        b = _create_backup(store, cluster, name, tpl)
        out = [f'Backup request "{name}" submitted successfully.']
        if o["wait"]:
            out += ["Waiting for backup to complete. You may safely press ctrl-c to stop waiting - your backup will continue in the background.", ".",
                    f'Backup completed with status: {b["status"]["phase"]}. You may check for more information using the commands `velero backup describe {name}` and `velero backup logs {name}`.']
        else:
            out.append(f"Run `velero backup describe {name}` or `velero backup logs {name}` for more details.")
        if b["status"]["warnings"]:
            out.append(f"(aviso: namespaces inexistentes: {', '.join(b['x-sim']['missing_ns'])})")
        return join(out)
    bks = store.list("Backup", "velero", cluster)
    if verb == "get":
        if pos:
            bks = [b for b in bks if b["_name"] in pos]
        if o["o"] in ("yaml", "json"):
            docs = [k8s.render(b) for b in bks]
            return yaml.safe_dump_all(docs, sort_keys=False) if o["o"] == "yaml" else json.dumps(docs, indent=2)
        return table(["NAME", "STATUS", "ERRORS", "WARNINGS", "CREATED", "EXPIRES", "STORAGE LOCATION", "SELECTOR"],
                     [[b["_name"], b["status"]["phase"], b["status"]["errors"], b["status"]["warnings"], b["metadata"]["creationTimestamp"], _expires(b), b["spec"]["storageLocation"],
                       b["spec"].get("labelSelector", "<none>")] for b in sorted(bks, key=lambda b: b["metadata"]["creationTimestamp"], reverse=True)])
    if not pos and verb != "delete":
        raise Fail("An error occurred: backup name is required")
    if verb == "describe":
        b = store.get("Backup", pos[0], "velero", cluster)
        if not b:
            raise Fail(f'An error occurred: backups.velero.io "{pos[0]}" not found')
        sp, st = b["spec"], b["status"]
        lines = [f"Name:         {pos[0]}", "Namespace:    velero", f"Labels:       {', '.join(f'{k}={v}' for k, v in b['metadata']['labels'].items()) or '<none>'}",
                 "Annotations:  velero.io/source-cluster-k8s-gitversion=v1.29.4", "", f"Phase:  {st['phase']}", "", f"Warnings:  {st['warnings'] or '<none>'}", "", "Errors:    <none>", "",
                 "Namespaces:", f"  Included:  {', '.join(sp.get('includedNamespaces') or ['*'])}", f"  Excluded:  {', '.join(sp.get('excludedNamespaces') or []) or '<none>'}", "",
                 "Resources:", f"  Included:        {', '.join(sp.get('includedResources') or ['*'])}", "  Excluded:        <none>", "  Cluster-scoped:  auto", "",
                 f"Label selector:  {sp.get('labelSelector', '<none>')}", "", f"Storage Location:  {sp['storageLocation']}", "",
                 f"Velero-Native Snapshot PVs:  {'auto' if sp.get('snapshotVolumes', True) else 'false'}", "", f"TTL:  {sp['ttl']}", "",
                 f"Started:    {st['startTimestamp']}", f"Completed:  {st['completionTimestamp']}", "", f"Expiration:  {_expires(b)}", "",
                 f"Total items to be backed up:  {st['progress']['totalItems']}", f"Items backed up:              {st['progress']['itemsBackedUp']}", "",
                 f"Velero-Native Snapshots: {st['volumeSnapshotsCompleted']} of {st['volumeSnapshotsAttempted']} snapshots completed successfully" + (" (specify --details for more information)" if not o["details"] else "")]
        if o["details"]:
            by = {}
            for it in b["x-sim"]["items"]:
                key = f"{(k8s.resolve_kind(it['kind'])[2])}/{it['kind']}"
                by.setdefault(key, []).append(f"{it['ns']}/{it['name']}" if it["ns"] else it["name"])
            lines += ["", "Resource List:"] + [f"  {k}:\n" + "\n".join(f"    - {n}" for n in v) for k, v in sorted(by.items())]
        return join(lines)
    if verb == "logs":
        b = store.get("Backup", pos[0], "velero", cluster)
        if not b:
            raise Fail(f'An error occurred: backups.velero.io "{pos[0]}" not found')
        lines = [f'time="{b["status"]["startTimestamp"]}" level=info msg="Setting up backup log" backup=velero/{pos[0]}',
                 f'time="{b["status"]["startTimestamp"]}" level=info msg="Backing up items" backup=velero/{pos[0]}']
        for it in b["x-sim"]["items"][:40]:
            lines.append(f'time="{b["status"]["startTimestamp"]}" level=info msg="Backed up 1 items out of an estimated total of {len(b["x-sim"]["items"])}" backup=velero/{pos[0]} name={it["name"]} namespace={it["ns"]} resource={k8s.resolve_kind(it["kind"])[3]}')
        for n in b["x-sim"].get("missing_ns", []):
            lines.append(f'time="{b["status"]["startTimestamp"]}" level=warning msg="namespace {n} not found" backup=velero/{pos[0]}')
        lines.append(f'time="{b["status"]["completionTimestamp"]}" level=info msg="Backup completed" backup=velero/{pos[0]}')
        return join(lines)
    if verb == "delete":
        names = pos if not o["all"] else [b["_name"] for b in bks]
        if not o["confirm"] and sess.interactive:
            if sess.readline(f"Are you sure you want to continue (Y/N)? ").strip().lower() not in ("y", "yes"):
                return ""
        out = []
        for n in names:
            if store.delete("Backup", n, "velero", cluster):
                out.append(f'Request to delete backup "{n}" submitted successfully.\nThe backup will be fully deleted after all associated data (disk snapshots, backup files, restores) are removed.')
            else:
                out.append(f'An error occurred: backups.velero.io "{n}" not found')
        return join(out)
    raise Fail(f'Error: unknown command "{verb}" for "velero backup"')


def _velero_restore(sess, cluster, rest):
    store = sess.store
    verb = rest[0] if rest else "get"
    pos, o, _ = parse_flags(rest[1:], values={"from-backup": ["--from-backup"], "from-schedule": ["--from-schedule"], "inc-ns": ["--include-namespaces"], "exc-ns": ["--exclude-namespaces"],
                                               "inc-res": ["--include-resources"], "ns-map": ["--namespace-mappings"], "l": ["-l", "--selector"], "kubecontext": ["--kubecontext"],
                                               "existing": ["--existing-resource-policy"]},
                            bools={"wait": ["--wait"], "details": ["--details"], "restore-volumes": ["--restore-volumes"]}, cmd="velero restore")
    if verb == "create":
        src = o["from-backup"]
        if o["from-schedule"]:
            cands = sorted([b for b in store.list("Backup", "velero", cluster) if b["metadata"]["labels"].get("velero.io/schedule-name") == o["from-schedule"]],
                           key=lambda b: b["metadata"]["creationTimestamp"])
            if not cands:
                raise Fail(f"An error occurred: no backups found for schedule {o['from-schedule']}")
            src = cands[-1]["_name"]
        if not src:
            raise Fail("An error occurred: either a 'selector' or a 'from-backup'/'from-schedule' must be specified")
        b = store.get("Backup", src, "velero", cluster)
        if not b:
            raise Fail(f'An error occurred: backups.velero.io "{src}" not found')
        sess.can_write(cluster, "create", "restores.velero.io")
        name = pos[0] if pos else f"{src}-{now_iso().replace('-', '').replace(':', '').replace('T', '')[:14]}"
        mapping = dict(x.split(":", 1) for x in _split_list(o["ns-map"]))
        inc = _split_list(o["inc-ns"])
        exc = _split_list(o["exc-ns"])
        restored, skipped, warns = 0, 0, []
        items = sorted(b["x-sim"]["items"], key=lambda it: 0 if it["kind"] == "Namespace" else 1 if it["kind"] in ("ConfigMap", "Secret", "ServiceAccount", "PersistentVolume", "PersistentVolumeClaim") else 2)
        for it in items:
            ns = it["ns"]
            if it["kind"] == "Namespace":
                ns_name = it["name"]
                if (inc and ns_name not in inc) or ns_name in exc:
                    continue
            elif ns and ((inc and ns not in inc) or ns in exc):
                continue
            if o["inc-res"] and k8s.resolve_kind(it["kind"])[3] not in _split_list(o["inc-res"]) and it["kind"].lower() not in _split_list(o["inc-res"]):
                continue
            d = copy.deepcopy(it["data"])
            tname = it["name"]
            tns = mapping.get(ns, ns)
            if it["kind"] == "Namespace":
                tname = mapping.get(it["name"], it["name"])
                d["metadata"]["name"] = tname
            if tns:
                d["metadata"]["namespace"] = tns
            if store.get(it["kind"], tname, tns, cluster):
                if o["existing"] == "update" and it["kind"] not in ("Namespace",):
                    store.put(it["kind"], tname, d, tns, cluster)
                    restored += 1
                else:
                    skipped += 1
                    warns.append(f"could not restore, {it['kind']} \"{tname}\" already exists. Warning: the in-cluster version is different than the backed-up version.")
                continue
            d["metadata"]["uid"] = __import__("uuid").uuid4().hex
            d["metadata"]["creationTimestamp"] = now_iso()
            d.setdefault("metadata", {}).setdefault("labels", {}).update({"velero.io/backup-name": src, "velero.io/restore-name": name})
            if it["kind"] in ("Deployment", "StatefulSet"):
                d["status"] = {}
            store.put(it["kind"], tname, d, tns, cluster)
            restored += 1
        r = {"apiVersion": "velero.io/v1", "kind": "Restore", "metadata": meta(name, "velero"),
             "spec": {"backupName": src, "includedNamespaces": inc or ["*"], "namespaceMapping": mapping},
             "status": {"phase": "Completed" if not warns else "PartiallyFailed" if False else "Completed", "itemsRestored": restored, "warnings": len(warns), "errors": 0,
                        "startTimestamp": now_iso(), "completionTimestamp": now_iso()},
             "x-sim": {"warnings": warns, "skipped": skipped}}
        store.put("Restore", name, r, "velero", cluster)
        store.audit(cluster, "velero-restore", name, f"from {src}")
        sess.touch(cluster)
        out = [f'Restore request "{name}" submitted successfully.']
        if o["wait"]:
            out += ["Waiting for restore to complete. You may safely press ctrl-c to stop waiting - your restore will continue in the background.", ".",
                    f"Restore completed with status: Completed. You may check for more information using the commands `velero restore describe {name}` and `velero restore logs {name}`."]
        else:
            out.append(f"Run `velero restore describe {name}` or `velero restore logs {name}` for more details.")
        return join(out)
    rs = store.list("Restore", "velero", cluster)
    if verb == "get":
        return table(["NAME", "BACKUP", "STATUS", "STARTED", "COMPLETED", "ERRORS", "WARNINGS", "CREATED", "SELECTOR"],
                     [[r["_name"], r["spec"]["backupName"], r["status"]["phase"], r["status"]["startTimestamp"], r["status"]["completionTimestamp"], r["status"]["errors"],
                       r["status"]["warnings"], r["metadata"]["creationTimestamp"], "<none>"] for r in rs])
    if verb in ("describe", "logs"):
        if not pos:
            raise Fail("An error occurred: restore name is required")
        r = store.get("Restore", pos[0], "velero", cluster)
        if not r:
            raise Fail(f'An error occurred: restores.velero.io "{pos[0]}" not found')
        if verb == "logs":
            return join([f'time="{r["status"]["startTimestamp"]}" level=info msg="starting restore" restore=velero/{pos[0]}'] +
                        [f'time="{r["status"]["startTimestamp"]}" level=warning msg="{w}" restore=velero/{pos[0]}' for w in r["x-sim"]["warnings"][:30]] +
                        [f'time="{r["status"]["completionTimestamp"]}" level=info msg="restore completed" restore=velero/{pos[0]}'])
        return join([f"Name:         {pos[0]}", "Namespace:    velero", "", f"Phase:                       {r['status']['phase']}",
                     f"Total items to be restored:  {r['status']['itemsRestored'] + r['x-sim']['skipped']}", f"Items restored:              {r['status']['itemsRestored']}", "",
                     f"Started:    {r['status']['startTimestamp']}", f"Completed:  {r['status']['completionTimestamp']}", "",
                     "Warnings:" + ("  <none>" if not r["x-sim"]["warnings"] else "\n  Velero:     <none>\n  Cluster:    <none>\n  Namespaces:\n    " + "\n    ".join(r["x-sim"]["warnings"][:20])),
                     "", f"Backup:  {r['spec']['backupName']}", "", "Namespaces:", f"  Included:  {', '.join(r['spec']['includedNamespaces'])}", "  Excluded:  <none>", "",
                     f"Namespace mappings:  {', '.join(f'{a}={b}' for a, b in r['spec']['namespaceMapping'].items()) or '<none>'}"])
    raise Fail(f'Error: unknown command "{verb}" for "velero restore"')


def _velero_schedule(sess, cluster, rest):
    store = sess.store
    verb = rest[0] if rest else "get"
    pos, o, _ = parse_flags(rest[1:], values={"schedule": ["--schedule"], "inc-ns": ["--include-namespaces"], "exc-ns": ["--exclude-namespaces"], "ttl": ["--ttl"], "kubecontext": ["--kubecontext"],
                                               "l": ["-l", "--selector"]}, bools={"confirm": ["--confirm"], "paused": ["--paused"]}, cmd="velero schedule")
    if verb == "create":
        if not pos or not o["schedule"]:
            raise Fail("An error occurred: name and --schedule are required (p. ej. --schedule=\"0 3 * * *\" o @every 24h)")
        cron = o["schedule"].replace("@daily", "0 0 * * *").replace("@hourly", "0 * * * *")
        if not cron.startswith("@every") and len(cron.split()) != 5:
            raise Fail(f'An error occurred: invalid schedule: Expected exactly 5 fields, found {len(cron.split())}: {cron}')
        sess.can_write(cluster, "create", "schedules.velero.io")
        if cron.startswith("@every"):
            cron = "0 0 * * *"
        tpl = {"includedNamespaces": _split_list(o["inc-ns"]) or ["*"], "excludedNamespaces": _split_list(o["exc-ns"]), "ttl": o["ttl"] or "720h0m0s"}
        store.put("Schedule", pos[0], {"apiVersion": "velero.io/v1", "kind": "Schedule", "metadata": meta(pos[0], "velero"),
                                       "spec": {"schedule": cron, "template": tpl, "paused": o["paused"]}, "status": {"phase": "Enabled"}}, "velero", cluster)
        return f'Schedule "{pos[0]}" created successfully.'
    if verb == "get":
        return table(["NAME", "STATUS", "CREATED", "SCHEDULE", "BACKUP TTL", "LAST BACKUP", "SELECTOR", "PAUSED"],
                     [[s["_name"], s.get("status", {}).get("phase", "Enabled"), s["metadata"]["creationTimestamp"], s["spec"]["schedule"], s["spec"]["template"].get("ttl", "720h0m0s"),
                       age(s["status"]["lastBackup"]) + " ago" if s.get("status", {}).get("lastBackup") else "n/a", "<none>", str(s["spec"].get("paused", False)).lower()]
                      for s in store.list("Schedule", "velero", cluster)])
    if verb in ("pause", "unpause"):
        for n in pos:
            s = store.get("Schedule", n, "velero", cluster)
            if s:
                s["spec"]["paused"] = verb == "pause"
                store.put("Schedule", n, s, "velero", cluster)
        return f"Schedule {', '.join(pos)} {verb}d successfully."
    if verb == "delete":
        for n in pos:
            store.delete("Schedule", n, "velero", cluster)
        return join(f'Schedule deleted: {n}' for n in pos)
    raise Fail(f'Error: unknown command "{verb}" for "velero schedule"')


# ====================================================================== Istio
def _istio_installed(store, cluster):
    return store.get("Deployment", "istiod", "istio-system", cluster) is not None


@P.controller
def mesh_controller(store, cluster):
    istio = _istio_installed(store, cluster)
    l5d = store.get("Deployment", "linkerd-proxy-injector", "linkerd", cluster) is not None
    if not istio and not l5d:
        return
    nss = {n["_name"]: n for n in store.list("Namespace", "", cluster)}
    for p in store.list("Pod", None, cluster):
        xs = p.get("x-sim") or {}
        if xs.get("mesh_seen"):
            continue
        xs["mesh_seen"] = True
        nsl = (nss.get(p["_ns"], {}).get("metadata", {}).get("labels") or {})
        nsa = (nss.get(p["_ns"], {}).get("metadata", {}).get("annotations") or {})
        pa = dict(p["metadata"].get("annotations") or {})
        wl = store.get(xs.get("workload_kind") or "-", xs.get("workload") or "-", p["_ns"], cluster) if xs.get("workload_kind") else None
        if wl:
            pa.update(((wl.get("spec", {}).get("template") or {}).get("metadata") or {}).get("annotations") or {})
        names = [c_["name"] for c_ in p["spec"]["containers"]]
        before = len(names)
        if istio and (nsl.get("istio-injection") == "enabled" or nsl.get("istio.io/rev")) and pa.get("sidecar.istio.io/inject") != "false" and "istio-proxy" not in names:
            p["spec"]["containers"].append({"name": "istio-proxy", "image": "docker.io/istio/proxyv2:1.22.1", "ports": [{"containerPort": 15090, "name": "http-envoy-prom"}],
                                            "resources": {"requests": {"cpu": "100m", "memory": "128Mi"}, "limits": {"cpu": "2", "memory": "1Gi"}}})
            p["spec"].setdefault("initContainers", []).append({"name": "istio-init", "image": "docker.io/istio/proxyv2:1.22.1"})
            p["metadata"].setdefault("annotations", {})["sidecar.istio.io/status"] = '{"initContainers":["istio-init"],"containers":["istio-proxy"]}'
        tpl_ann = {}
        if l5d and (nsa.get("linkerd.io/inject") == "enabled" or pa.get("linkerd.io/inject") == "enabled") and "linkerd-proxy" not in names:
            p["spec"]["containers"].append({"name": "linkerd-proxy", "image": "cr.l5d.io/linkerd/proxy:stable-2.14.10", "resources": {"requests": {"cpu": "100m", "memory": "20Mi"}}})
            p["metadata"].setdefault("annotations", {})["linkerd.io/proxy-version"] = "stable-2.14.10"
        p["x-sim"] = xs
        st = p.get("status") or {}
        if st.get("containerStatuses"):
            for c_ in p["spec"]["containers"][before:]:
                st["containerStatuses"].append({"name": c_["name"], "image": c_["image"], "ready": True, "restartCount": 0, "started": True,
                                                "state": {"running": {"startedAt": now_iso()}}})
        store.put("Pod", p["_name"], p, p["_ns"], cluster)


def _analyze(store, cluster, nss):
    msgs = []
    svcs = {(s["_ns"], s["_name"]) for s in store.list("Service", None, cluster)}
    for ns in nss:
        n = store.get("Namespace", ns, "", cluster)
        if not n:
            continue
        labels = n["metadata"].get("labels") or {}
        injected = labels.get("istio-injection") == "enabled" or labels.get("istio.io/rev")
        if not injected and ns not in ("kube-system", "istio-system", "kube-public", "kube-node-lease"):
            msgs.append(("Info", "IST0102", f"Namespace {ns}", f"The namespace is not enabled for Istio injection. Run 'kubectl label namespace {ns} istio-injection=enabled' to enable it, or 'kubectl label namespace {ns} istio-injection=disabled' to explicitly mark it as not needing injection."))
        if injected:
            for p in store.list("Pod", ns, cluster):
                if p["x-sim"].get("workload_kind") and "istio-proxy" not in [c_["name"] for c_ in p["spec"]["containers"]]:
                    msgs.append(("Warning", "IST0103", f"Pod {p['_name']}.{ns}", "The pod is missing the Istio proxy. This can often be resolved by restarting or redeploying the workload."))
        for vs in store.list("VirtualService", ns, cluster):
            for http in vs.get("spec", {}).get("http", []):
                for rt in http.get("route", []):
                    host = rt.get("destination", {}).get("host", "")
                    short = host.split(".")[0]
                    hns = host.split(".")[1] if host.count(".") >= 1 and not host.endswith(".com") else ns
                    if (hns, short) not in svcs:
                        msgs.append(("Error", "IST0101", f"VirtualService {vs['_name']}.{ns}", f'Referenced host not found: "{host}"'))
                    sub = rt.get("destination", {}).get("subset")
                    if sub and not any(any(s_.get("name") == sub for s_ in dr.get("spec", {}).get("subsets", [])) for dr in store.list("DestinationRule", None, cluster)
                                       if dr.get("spec", {}).get("host", "").split(".")[0] == short):
                        msgs.append(("Error", "IST0101", f"VirtualService {vs['_name']}.{ns}", f'Referenced host+subset in destinationrule not found: "{host}+{sub}"'))
            for gw in vs.get("spec", {}).get("gateways", []):
                if gw != "mesh" and not store.get("Gateway", gw.split("/")[-1], gw.split("/")[0] if "/" in gw else ns, cluster):
                    msgs.append(("Error", "IST0101", f"VirtualService {vs['_name']}.{ns}", f'Referenced gateway not found: "{gw}"'))
    return msgs


@command("istioctl", help="CLI de Istio (x precheck, install, verify-install, analyze, proxy-status, kube-inject, uninstall)", area=A,
         usage="istioctl x precheck | istioctl install --set profile=default -y | istioctl analyze -n web | istioctl proxy-status")
def istioctl(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["Istio configuration command line utility (simulado 1.22.1).", "", "Available Commands:",
                     "  analyze, dashboard, install, kube-inject, proxy-config, proxy-status, uninstall, verify-install, version, x precheck"])
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--namespace"], "context": ["--context"], "set": ["--set"], "f": ["-f", "--filename"], "revision": ["-r", "--revision"],
                                          "profile": ["--profile"]},
                            bools={"y": ["-y", "--skip-confirmation"], "A": ["-A", "--all-namespaces"], "purge": ["--purge"], "remote": ["--remote"], "short": ["--short"]},
                            allow_unknown=True, cmd="istioctl")
    store = sess.store
    sub = pos[0] if pos else ""
    if sub == "version":
        cl = sess.context
        inst = cl and _istio_installed(store, cl)
        cp = "1.22.1" if inst else 'no running Istio pods in "istio-system"'
        return f"client version: 1.22.1\ncontrol plane version: {cp}\ndata plane version: " + \
            (f"1.22.1 ({sum(1 for p in store.list('Pod', None, cl) if 'istio-proxy' in [c_['name'] for c_ in p['spec']['containers']])} proxies)" if inst else "none")
    cluster = sess.require_context(o["context"])
    if sub == "x" and pos[1:2] == ["precheck"] or sub == "precheck":
        if _istio_installed(store, cluster):
            return Result("", "Error [IST0139] (Pod istiod in istio-system) Istio ya está instalado en este clúster (usa istioctl upgrade / revisiones canary).\n", 1)
        return join(["✔ No issues found when checking the cluster. Istio is safe to install or upgrade!",
                     "  To get started, check out https://istio.io/latest/docs/setup/getting-started/"])
    if sub == "install" or sub == "upgrade":
        sess.can_write(cluster, "create", "deployments.apps")
        prof = (o["set"] or "").replace("profile=", "") if o["set"] and "profile=" in o["set"] else (pos[1] if len(pos) > 1 and sub == "install" else "default")
        if prof not in ("default", "demo", "minimal", "ambient", "empty", "remote"):
            raise Fail(f'Error: could not load profile "{prof}" (default, demo, minimal, ambient, empty)')
        if not o["y"] and sess.interactive:
            if sess.readline(f"This will install the Istio 1.22.1 \"{prof}\" profile (with components: Istio core, Istiod, and Ingress gateways) into the cluster. Proceed? (y/N) ").strip().lower() not in ("y", "yes"):
                return "Cancelled."
        _ns(store, cluster, "istio-system")
        _wl(store, cluster, "istiod", "istio-system", "docker.io/istio/pilot:1.22.1", 15010, mem="2Gi" if prof == "default" else "512Mi")
        comps = ["✔ Istio core installed ⛵️", "✔ Istiod installed 🧠"]
        if prof in ("default", "demo"):
            _wl(store, cluster, "istio-ingressgateway", "istio-system", "docker.io/istio/proxyv2:1.22.1", 8080)
            from ..seed import svc_obj
            store.put("Service", "istio-ingressgateway", svc_obj("istio-ingressgateway", "istio-system", 80, 8080, now_iso(), typ="LoadBalancer"), "istio-system", cluster)
            comps.append("✔ Ingress gateways installed 🛬")
        if prof == "demo":
            _wl(store, cluster, "istio-egressgateway", "istio-system", "docker.io/istio/proxyv2:1.22.1", 8080)
            comps.append("✔ Egress gateways installed 🛫")
        sess.touch(cluster)
        store.audit(cluster, "istioctl-install", prof)
        return join(comps + ["✔ Installation complete", "Made this installation the default for cluster-wide operations.",
                             "(los pods existentes NO tienen sidecar: etiqueta el namespace con istio-injection=enabled y reinicia los workloads)"])
    if not _istio_installed(store, cluster) and sub not in ("kube-inject",):
        raise Fail('Error: no running Istio pods in "istio-system" (istioctl install)')
    if sub == "verify-install":
        return join(["1 Istio control planes detected, checking --revision \"default\" only", "✔ ClusterRole: istiod-istio-system.istio-system checked successfully",
                     "✔ Deployment: istiod.istio-system checked successfully"] +
                    (["✔ Deployment: istio-ingressgateway.istio-system checked successfully"] if store.get("Deployment", "istio-ingressgateway", "istio-system", cluster) else []) +
                    ["Checked 15 custom resource definitions", "Checked 2 Istio Deployments", "✔ Istio is installed and verified successfully"])
    if sub == "analyze":
        nss = [n["_name"] for n in store.list("Namespace", "", cluster)] if o["A"] else [o["n"] or sess.namespace(cluster)]
        msgs = _analyze(store, cluster, nss)
        if not msgs:
            return f"✔ No validation issues found when analyzing namespace: {nss[0]}." if len(nss) == 1 else "✔ No validation issues found when analyzing all namespaces."
        out = join(f"{lvl} [{code}] ({res}) {m}" for lvl, code, res, m in msgs)
        rc = 79 if any(m[0] == "Error" for m in msgs) else 0
        return Result(out + "\n", "Error: Analyzers found issues when analyzing namespace" + ("s" if len(nss) > 1 else f": {nss[0]}") + ".\nSee https://istio.io/v1.22/docs/reference/config/analysis for more information about causes and resolutions.\n" if rc else "", rc)
    if sub in ("proxy-status", "ps"):
        rows = []
        for p in store.list("Pod", None, cluster):
            if "istio-proxy" in [c_["name"] for c_ in p["spec"]["containers"]] or p["_name"].startswith("istio-ingressgateway"):
                rows.append([f"{p['_name']}.{p['_ns']}", "Kubernetes", "SYNCED", "SYNCED", "SYNCED", "SYNCED", "IGNORED", f"istiod-{sha(cluster, 10)}-{rand_suffix(5)}", "1.22.1"])
        return table(["NAME", "CLUSTER", "CDS", "LDS", "EDS", "RDS", "ECDS", "ISTIOD", "VERSION"], rows) if rows else "NAME   CLUSTER   CDS   LDS   EDS   RDS   ECDS   ISTIOD   VERSION"
    if sub == "kube-inject":
        if not o["f"]:
            raise Fail("Error: filename not specified (-f)")
        text = stdin if o["f"] == "-" else sess.wvfs().read(sess.path(o["f"]), "istioctl")
        docs = kz.load_yaml_docs(text, o["f"])
        for d in docs:
            if d.get("kind") in ("Deployment", "StatefulSet"):
                tpl = d["spec"]["template"]
                tpl["spec"]["containers"].append({"name": "istio-proxy", "image": "docker.io/istio/proxyv2:1.22.1", "args": ["proxy", "sidecar"]})
                tpl.setdefault("metadata", {}).setdefault("annotations", {})["sidecar.istio.io/status"] = '{"containers":["istio-proxy"]}'
        return yaml.safe_dump_all(docs, sort_keys=False)
    if sub == "proxy-config":
        return table(["SERVICE FQDN", "PORT", "SUBSET", "DIRECTION", "TYPE", "DESTINATION RULE"],
                     [[f"{s['_name']}.{s['_ns']}.svc.cluster.local", s["spec"]["ports"][0]["port"], "-", "outbound", "EDS", ""] for s in store.list("Service", None, cluster)][:25])
    if sub == "dashboard":
        comp = pos[1] if len(pos) > 1 else "kiali"
        port = {"kiali": 20001, "grafana": 3000, "prometheus": 9090, "jaeger": 16686}.get(comp, 15014)
        return f"http://localhost:{port}{'/kiali' if comp == 'kiali' else ''}\n(simulador: no se abre navegador)"
    if sub == "uninstall":
        if not o["purge"] and not o["revision"]:
            raise Fail("Error: at least one of the --revision (or --set revision=<revision>), --filename or --purge flags must be set")
        sess.can_write(cluster, "delete", "deployments.apps")
        for d in store.list("Deployment", "istio-system", cluster):
            store.delete("Deployment", d["_name"], "istio-system", cluster)
        store.delete("Service", "istio-ingressgateway", "istio-system", cluster)
        sess.touch(cluster)
        return join(["  Removed Deployment:istio-system:istiod.", "  Removed Deployment:istio-system:istio-ingressgateway.", "✔ Uninstall complete",
                     "(los sidecars existentes siguen en los pods hasta que reinicies los workloads)"])
    raise Fail(f'Error: unknown command "{sub}" for "istioctl"')


# ====================================================================== Linkerd
L5D_CRDS = ["authorizationpolicies.policy.linkerd.io", "httproutes.policy.linkerd.io", "meshtlsauthentications.policy.linkerd.io",
            "networkauthentications.policy.linkerd.io", "serverauthorizations.policy.linkerd.io", "servers.policy.linkerd.io", "serviceprofiles.linkerd.io"]


def _l5d_yaml(kind):
    docs = []
    if kind == "crds":
        for c_ in L5D_CRDS:
            docs.append({"apiVersion": "apiextensions.k8s.io/v1", "kind": "CustomResourceDefinition", "metadata": {"name": c_, "labels": {"linkerd.io/control-plane-ns": "linkerd"}},
                         "spec": {"group": c_.split(".", 1)[1], "names": {"plural": c_.split(".")[0]}, "scope": "Namespaced"}})
        return docs
    ns = "linkerd" if kind == "core" else "linkerd-viz"
    docs.append({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": ns, "labels": {"linkerd.io/is-control-plane": "true" if kind == "core" else "false",
                                                                                              "linkerd.io/extension": "viz"} if kind != "core" else {"linkerd.io/is-control-plane": "true"}}})
    comps = [("linkerd-identity", "controller"), ("linkerd-destination", "controller"), ("linkerd-proxy-injector", "controller")] if kind == "core" else \
        [("metrics-api", "metrics-api"), ("tap", "tap"), ("web", "web"), ("prometheus", None)]
    for name, img in comps:
        image = f"cr.l5d.io/linkerd/{img}:stable-2.14.10" if img else "prom/prometheus:v2.51.2"
        docs.append({"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": name, "namespace": ns, "labels": {"app.kubernetes.io/part-of": "Linkerd"}},
                     "spec": {"replicas": 1, "selector": {"matchLabels": {"app": name}}, "template": {"metadata": {"labels": {"app": name}},
                                                                                                    "spec": {"containers": [{"name": name.replace("linkerd-", ""), "image": image,
                                                                                                                             "resources": {"requests": {"cpu": "100m", "memory": "50Mi"}}}]}}}})
    return docs


@command("linkerd", help="CLI de Linkerd (check --pre, install --crds, install, check, viz install/stat, inject)", area=A,
         usage="linkerd check --pre | linkerd install --crds | kubectl apply -f - | linkerd install | kubectl apply -f - | linkerd check | linkerd viz stat deploy -n web")
def linkerd(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["linkerd manages the Linkerd service mesh (simulado stable-2.14.10).", "", "Available Commands:", "  check, inject, install, uninstall, upgrade, version, viz"])
    store = sess.store
    sub, rest = args[0], args[1:]
    cluster = sess.require_context()
    crds = all(store.get("CustomResourceDefinition", c_, "", cluster) for c_ in L5D_CRDS)
    core = store.get("Deployment", "linkerd-destination", "linkerd", cluster)
    if sub == "version":
        return f"Client version: stable-2.14.10\nServer version: {'stable-2.14.10' if core else 'unavailable'}"
    if sub == "install":
        if "--crds" in rest:
            return yaml.safe_dump_all(_l5d_yaml("crds"), sort_keys=False)
        if not crds:
            raise Fail("Linkerd CRDs must be installed first. Run linkerd install with the --crds flag.")
        return yaml.safe_dump_all(_l5d_yaml("core"), sort_keys=False)
    if sub == "uninstall":
        return yaml.safe_dump_all(_l5d_yaml("core") + _l5d_yaml("crds"), sort_keys=False)
    if sub == "check":
        pre = "--pre" in rest
        lines = ["kubernetes-api", "--------------", "√ can initialize the client", "√ can query the Kubernetes API", "", "kubernetes-version", "------------------",
                 "√ is running the minimum Kubernetes API version", ""]
        if pre:
            lines += ["pre-kubernetes-setup", "--------------------", "√ control plane namespace does not already exist" if not store.get("Namespace", "linkerd", "", cluster)
                      else "× control plane namespace does not already exist\n    The \"linkerd\" namespace already exists", "√ can create non-namespaced resources",
                      "√ can create ServiceAccounts", "√ can create Services", "√ can create Deployments", "√ can create CronJobs", "√ can create ConfigMaps",
                      "√ can create Secrets", "√ can read Secrets", "√ can read extension-apiserver-authentication configmap", "√ no clock skew detected", "",
                      "Status check results are √" if not store.get("Namespace", "linkerd", "", cluster) else "Status check results are ×"]
            return join(lines) if not store.get("Namespace", "linkerd", "", cluster) else Result(join(lines) + "\n", "", 1)
        ok = True
        lines += ["linkerd-existence", "-----------------"]
        if not crds:
            lines.append("× 'linkerd-config' config map exists\n    configmaps \"linkerd-config\" not found\n    see https://linkerd.io/2.14/checks/#l5d-existence-linkerd-config for hints")
            ok = False
        else:
            for d in ("linkerd-identity", "linkerd-destination", "linkerd-proxy-injector"):
                dd = store.get("Deployment", d, "linkerd", cluster)
                ready = dd and dd.get("status", {}).get("readyReplicas", 0) >= 1
                lines.append(("√ " if ready else "× ") + f"control plane pods are ready ({d})")
                ok = ok and bool(ready)
        if store.get("Namespace", "linkerd-viz", "", cluster):
            lines += ["", "linkerd-viz", "-----------", "√ linkerd-viz Namespace exists", "√ viz extension pods are running"]
        lines += ["", "Status check results are " + ("√" if ok else "×")]
        return join(lines) if ok else Result(join(lines) + "\n", "", 1)
    if sub == "inject":
        files = [a for a in rest if not a.startswith("-")]
        text = stdin if (not files or files[0] == "-") else sess.wvfs().read(sess.path(files[0]), "linkerd")
        docs = kz.load_yaml_docs(text or "", "stdin")
        flat = []
        for d in docs:
            flat += d.get("items", []) if d.get("kind") == "List" else [d]
        docs = flat
        err = []
        for d in docs:
            if d.get("kind") in ("Deployment", "StatefulSet", "DaemonSet"):
                d["spec"]["template"].setdefault("metadata", {}).setdefault("annotations", {})["linkerd.io/inject"] = "enabled"
                err.append(f'\n{d["kind"].lower()} "{d["metadata"]["name"]}" injected')
            elif d.get("kind") == "Namespace":
                d["metadata"].setdefault("annotations", {})["linkerd.io/inject"] = "enabled"
                err.append(f'\nnamespace "{d["metadata"]["name"]}" annotated')
        return Result(yaml.safe_dump_all(docs, sort_keys=False), "".join(err) + "\n", 0)
    if sub == "viz":
        v = rest[0] if rest else ""
        if v == "install":
            if not core:
                raise Fail("Error: Linkerd control plane not found (instala primero linkerd)")
            return yaml.safe_dump_all(_l5d_yaml("viz"), sort_keys=False)
        if v == "check":
            ok = all(store.get("Deployment", d, "linkerd-viz", cluster) for d in ("metrics-api", "tap", "web"))
            return ("√ linkerd-viz Namespace exists\n√ can initialize the client\n√ viz extension pods are running\n\nStatus check results are √" if ok
                    else Result("× linkerd-viz Namespace exists\n    could not find the linkerd-viz extension (linkerd viz install | kubectl apply -f -)\n\nStatus check results are ×\n", "", 1))
        if v in ("stat", "top", "tap", "edges", "routes"):
            if not store.get("Deployment", "metrics-api", "linkerd-viz", cluster):
                raise Fail("Error: could not find the linkerd-viz extension. It can be installed by running `linkerd viz install | kubectl apply -f -`")
            pos2, o2, _ = parse_flags(rest[1:], values={"n": ["-n", "--namespace"]}, bools={"A": ["-A", "--all-namespaces"]}, allow_unknown=True, cmd="linkerd viz")
            ns = None if o2["A"] else (o2["n"] or sess.namespace(cluster))
            rows = []
            for d in store.list("Deployment", ns, cluster):
                pods = k8s.owned_pods(store, cluster, d["_ns"], "Deployment", d["_name"])
                meshed = sum(1 for p in pods if "linkerd-proxy" in [c_["name"] for c_ in p["spec"]["containers"]])
                load = k8s.workload_load(store, cluster, d)
                if meshed:
                    rows.append(([d["_ns"]] if o2["A"] else []) + [d["_name"], f"{meshed}/{len(pods)}", f"{(1 - load['error_rate']) * 100:.2f}%", f"{load['rps'] or 0.1:.1f}rps",
                                                                   f"{int(load['p95'] * 400)}ms", f"{int(load['p95'] * 1000)}ms", f"{int(load['p95'] * 1600)}ms", len(pods) * 3])
                else:
                    rows.append(([d["_ns"]] if o2["A"] else []) + [d["_name"], f"0/{len(pods)}", "-", "-", "-", "-", "-", "-"])
            return table((["NAMESPACE"] if o2["A"] else []) + ["NAME", "MESHED", "SUCCESS", "RPS", "LATENCY_P50", "LATENCY_P95", "LATENCY_P99", "TCP_CONN"], rows)
        if v == "dashboard":
            return "Linkerd dashboard available at:\nhttp://localhost:50750\n(simulador: no se abre navegador)"
        raise Fail(f'Error: unknown command "{v}" for "linkerd viz"')
    raise Fail(f'Error: unknown command "{sub}" for "linkerd"')


# ====================================================================== Trivy
BASE_VULNS = {
    "debian": [("libssl3", "CVE-2024-5535", "LOW", "3.0.11-1~deb12u2", "3.0.13-1~deb12u1", "openssl: SSL_select_next_proto buffer overread"),
               ("libc6", "CVE-2024-2961", "HIGH", "2.36-9+deb12u4", "2.36-9+deb12u7", "glibc: Out of bounds write in iconv may lead to remote code execution"),
               ("zlib1g", "CVE-2023-45853", "CRITICAL", "1:1.2.13.dfsg-1", "", "zlib: integer overflow and resultant heap-based buffer overflow in zipOpenNewFileInZip4_6"),
               ("libexpat1", "CVE-2024-45491", "MEDIUM", "2.5.0-1", "2.5.0-1+deb12u1", "libexpat: Integer Overflow or Wraparound"),
               ("curl", "CVE-2024-2398", "MEDIUM", "7.88.1-10+deb12u5", "7.88.1-10+deb12u6", "curl: HTTP/2 push headers memory-leak"),
               ("libsqlite3-0", "CVE-2023-7104", "MEDIUM", "3.40.1-2", "3.40.1-2+deb12u1", "sqlite: heap-buffer overflow at sessionfuzz"),
               ("perl-base", "CVE-2023-31484", "HIGH", "5.36.0-7+deb12u1", "", "perl: CPAN.pm does not verify TLS certificates when downloading distributions over HTTPS")],
    "alpine": [("busybox", "CVE-2023-42366", "MEDIUM", "1.36.1-r15", "1.36.1-r16", "busybox: A heap-buffer-overflow was discovered in BusyBox"),
               ("libcrypto3", "CVE-2024-6119", "HIGH", "3.1.4-r5", "3.1.7-r0", "openssl: Possible denial of service in X.509 name checks"),
               ("libssl3", "CVE-2024-6119", "HIGH", "3.1.4-r5", "3.1.7-r0", "openssl: Possible denial of service in X.509 name checks")],
    "nginx": [("libxml2", "CVE-2024-25062", "HIGH", "2.11.6-r0", "2.11.7-r0", "libxml2: use-after-free in XMLReader"),
              ("nghttp2-libs", "CVE-2024-28182", "MEDIUM", "1.58.0-r0", "1.61.0-r0", "nghttp2: CONTINUATION frames DoS")],
}
APP_VULNS = {
    "guzzlehttp/guzzle": [("7.4.0", "CVE-2022-31090", "HIGH", "7.4.5", "guzzle: Failure to strip the Cookie header on change in host or HTTP downgrade")],
    "laravel/framework": [("10.0.0", "CVE-2024-52301", "HIGH", "11.31.0", "laravel: environment manipulation via query string")],
    "axios": [("1.6.0", "CVE-2024-39338", "HIGH", "1.7.4", "axios: Server-Side Request Forgery"), ("1.5.0", "CVE-2023-45857", "MEDIUM", "1.6.0", "axios: exposure of confidential data stored in cookies")],
    "vite": [("5.0.0", "CVE-2024-31207", "MEDIUM", "5.0.13", "vite: server.fs.deny not enforced with ?import")],
    "golang.org/x/net": [("0.22.0", "CVE-2023-45288", "MEDIUM", "0.23.0", "golang: net/http, x/net/http2: unlimited number of CONTINUATION frames causes DoS")],
    "stdlib": [("1.22.1", "CVE-2024-24790", "CRITICAL", "1.22.4", "golang: net/netip: Unexpected behavior from Is methods for IPv4-mapped IPv6 addresses")],
}


def _vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3]) or (0,)


def _image_report(store, image):
    repo, tag = k8s.split_image(image)
    findings, os_name, base = [], "debian 12.5", "debian"
    short = repo.split("/")[-1]
    if short in ("go-orders", "go-payments") or repo.startswith(("alpine", "golang")):
        os_name, base = "alpine 3.20.0", "alpine"
    elif short == "webapp" or repo.startswith("nginx") or "unprivileged" in repo:
        os_name, base = "alpine 3.19.1", "alpine"
    for pkg, cve, sev, inst, fix, title in BASE_VULNS[base] + (BASE_VULNS["nginx"] if short == "webapp" or "nginx" in repo else []):
        findings.append({"target": f"{image} ({os_name})", "type": base, "pkg": pkg, "cve": cve, "sev": sev, "inst": inst, "fix": fix, "title": title})
    old = False
    if repo.startswith("registry.tienda.io/"):
        reg = store.get("registry.repo", repo) or {}
        tags = list(reg.get("tags", {}))
        old = tag in tags and tags.index(tag) < len(tags) - 1
    app = {"php-api": ("composer", {"guzzlehttp/guzzle": "7.4.0" if old else "7.8.1", "laravel/framework": "11.9.2"}),
           "webapp": ("node-pkg", {"axios": "1.6.7", "vite": "5.2.11"}),
           "go-orders": ("gobinary", {"stdlib": "1.22.1" if old else "1.22.4", "golang.org/x/net": "0.22.0"}),
           "go-payments": ("gobinary", {"stdlib": "1.22.1" if old else "1.22.4", "golang.org/x/net": "0.22.0"})}.get(short)
    if app:
        typ, pkgs = app
        target = {"composer": "var/www/composer.lock", "node-pkg": "usr/share/nginx/html/package.json", "gobinary": f"app/{short}"}[typ]
        for pkg, ver in pkgs.items():
            for minv, cve, sev, fix, title in APP_VULNS.get(pkg, []):
                if _vt(ver) < _vt(fix):
                    findings.append({"target": target, "type": typ, "pkg": pkg, "cve": cve, "sev": sev, "inst": ver, "fix": fix, "title": title})
    return findings


def _lock_findings(sess, path):
    vfs = sess.wvfs()
    findings, secrets = [], []
    for p in vfs.walk(path):
        if not vfs.isfile(p) or "/.git/" in p or "/node_modules/" in p or "/vendor/" in p:
            continue
        rel = p[len(path) + 1:] if p != path else posixpath.basename(p)
        name = posixpath.basename(p)
        text = vfs.read(p)
        if name == "go.mod":
            gm = re.search(r"^go\s+([\d.]+)", text, re.M)
            if gm:
                gv = gm.group(1) + (".0" if gm.group(1).count(".") == 1 else "")
                for minv, cve, sev, fix, title in APP_VULNS["stdlib"]:
                    if _vt(gv) < _vt(fix):
                        findings.append({"target": rel, "type": "gomod", "pkg": "stdlib", "cve": cve, "sev": sev, "inst": gv, "fix": fix, "title": title})
            for m in re.finditer(r"([\w./\-]+)\s+v([\d.]+)", text):
                for minv, cve, sev, fix, title in APP_VULNS.get(m.group(1), []):
                    if _vt(m.group(2)) < _vt(fix):
                        findings.append({"target": rel, "type": "gomod", "pkg": m.group(1), "cve": cve, "sev": sev, "inst": m.group(2), "fix": fix, "title": title})
        if name in ("composer.json", "package.json"):
            try:
                js = json.loads(text)
            except ValueError:
                continue
            deps = {**(js.get("require") or {}), **(js.get("dependencies") or {})}
            for pkg, ver in deps.items():
                vv = re.sub(r"[^\d.]", "", ver.split("|")[0]) or "0"
                for minv, cve, sev, fix, title in APP_VULNS.get(pkg, []):
                    if _vt(vv) < _vt(fix):
                        findings.append({"target": rel, "type": "composer" if name.startswith("composer") else "npm", "pkg": pkg, "cve": cve, "sev": sev, "inst": vv, "fix": fix, "title": title})
        for rx, rule, sev in ((r"AKIA[0-9A-Z]{16}", "aws-access-key-id", "CRITICAL"), (r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----", "private-key", "HIGH"),
                              (r"(?i)(password|passwd|secret|api_key)\s*[=:]\s*['\"]?[A-Za-z0-9!@#$%^&*_\-]{8,}", "generic-secret", "HIGH"), (r"ghp_[A-Za-z0-9]{36}", "github-pat", "CRITICAL"),
                              (r"hvs\.[A-Za-z0-9]{20,}", "vault-token", "CRITICAL")):
            for i, line in enumerate(text.splitlines(), 1):
                if re.search(rx, line) and not name.endswith((".md", ".lock")):
                    secrets.append({"target": rel, "rule": rule, "sev": sev, "line": i, "text": re.sub(r"([=:]\s*['\"]?)(\S{3})\S+", r"\1\2*****", line.strip())[:80]})
    return findings, secrets


def _misconfigs(sess, path):
    vfs = sess.wvfs()
    out = []
    for p in vfs.walk(path):
        if not vfs.isfile(p) or "/.git/" in p:
            continue
        rel = p[len(path) + 1:] if p != path else posixpath.basename(p)
        name = posixpath.basename(p)
        text = vfs.read(p)
        if name.startswith("Dockerfile"):
            stages = text.split("FROM ")[1:]
            last = stages[-1] if stages else ""
            if "\nUSER " not in "\n" + last:
                out.append((rel, "DS002", "HIGH", "Image user should not be 'root'", "Specify at least 1 USER command in Dockerfile with non-root user as argument"))
            if "HEALTHCHECK" not in text:
                out.append((rel, "DS026", "LOW", "No HEALTHCHECK defined", "Add HEALTHCHECK instruction in your Dockerfile"))
            if re.search(r"^FROM\s+\S+:latest", text, re.M) or re.search(r"^FROM\s+[^:\s]+\s*$", text, re.M):
                out.append((rel, "DS001", "MEDIUM", "':latest' tag used", "Specify a tag in the 'FROM' statement"))
            if re.search(r"apt-get install(?!.*--no-install-recommends)", text):
                out.append((rel, "DS029", "HIGH", "'apt-get' missing '--no-install-recommends'", "Use '--no-install-recommends' flag to install a minimal set of packages"))
        elif name.endswith((".yaml", ".yml")):
            try:
                docs = [d for d in yaml.safe_load_all(text) if isinstance(d, dict)]
            except yaml.YAMLError:
                continue
            for d in docs:
                if d.get("kind") not in ("Deployment", "StatefulSet", "DaemonSet", "Pod", "CronJob", "Job"):
                    continue
                spec = d.get("spec", {})
                pspec = spec.get("template", {}).get("spec", spec) if d["kind"] != "Pod" else spec
                for c_ in pspec.get("containers", []):
                    sc = c_.get("securityContext") or {}
                    res = c_.get("resources") or {}
                    nm = f"{d['kind']} '{d.get('metadata', {}).get('name')}' container '{c_.get('name')}'"
                    if sc.get("allowPrivilegeEscalation") is not False:
                        out.append((rel, "KSV001", "MEDIUM", "Process can elevate its own privileges", f"{nm} should set 'securityContext.allowPrivilegeEscalation' to false"))
                    if "ALL" not in ((sc.get("capabilities") or {}).get("drop") or []):
                        out.append((rel, "KSV003", "LOW", "Default capabilities not dropped", f"{nm} should add 'ALL' to 'securityContext.capabilities.drop'"))
                    if not sc.get("runAsNonRoot") and not (pspec.get("securityContext") or {}).get("runAsNonRoot"):
                        out.append((rel, "KSV012", "MEDIUM", "Runs as root user", f"{nm} should set 'securityContext.runAsNonRoot' to true"))
                    if not sc.get("readOnlyRootFilesystem"):
                        out.append((rel, "KSV014", "HIGH", "Root file system is not read-only", f"{nm} should set 'securityContext.readOnlyRootFilesystem' to true"))
                    if not (res.get("limits") or {}).get("memory"):
                        out.append((rel, "KSV018", "LOW", "Memory not limited", f"{nm} should set 'resources.limits.memory'"))
                    if not (res.get("limits") or {}).get("cpu"):
                        out.append((rel, "KSV011", "LOW", "CPU not limited", f"{nm} should set 'resources.limits.cpu'"))
                    if (c_.get("image") or "").endswith(":latest") or ":" not in (c_.get("image") or ":"):
                        out.append((rel, "KSV013", "MEDIUM", "Image tag ':latest' used", f"{nm} should specify an image tag"))
        elif name.endswith(".tf"):
            if re.search(r'cidr_blocks\s*=\s*\[\s*"0\.0\.0\.0/0"\s*\]', text) and "ingress" in text:
                out.append((rel, "AVD-AWS-0107", "CRITICAL", "An ingress security group rule allows traffic from /0", "Set a more restrictive cidr range"))
            if "aws_s3_bucket\"" in text.replace(" ", "") and "server_side_encryption" not in text:
                out.append((rel, "AVD-AWS-0088", "HIGH", "Unencrypted S3 bucket", "Configure bucket encryption"))
            if "azurerm_kubernetes_cluster" in text and "network_policy" not in text:
                out.append((rel, "AVD-AZU-0043", "HIGH", "Kubernetes cluster does not have a network policy set", "Set network_profile.network_policy"))
            if "google_container_cluster" in text and "private_cluster_config" not in text:
                out.append((rel, "AVD-GCP-0059", "MEDIUM", "Cluster does not have private nodes", "Enable private nodes"))
            if "aws_eks_cluster" in text and re.search(r"endpoint_public_access\s*=\s*true", text):
                out.append((rel, "AVD-AWS-0040", "CRITICAL", "EKS Clusters should have the public access disabled", "Don't enable public access to EKS Clusters"))
    return out


SEV_ORDER = ["UNKNOWN", "LOW", "MEDIUM", "HIGH", "CRITICAL"]


def _box(headers, rows):
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(h) for i, h in enumerate(headers)]
    top = "┌" + "┬".join("─" * (w + 2) for w in widths) + "┐"
    mid = "├" + "┼".join("─" * (w + 2) for w in widths) + "┤"
    bot = "└" + "┴".join("─" * (w + 2) for w in widths) + "┘"
    line = lambda r: "│" + "│".join(f" {str(v).ljust(widths[i])} " for i, v in enumerate(r)) + "│"
    out = [top, line(headers), mid]
    for i, r in enumerate(rows):
        out.append(line(r))
        if i < len(rows) - 1:
            out.append(mid)
    out.append(bot)
    return "\n".join(out)


def _summary(fs, key="sev"):
    c_ = {s: 0 for s in SEV_ORDER}
    for f in fs:
        c_[f[key]] += 1
    return f"Total: {len(fs)} (" + ", ".join(f"{s}: {c_[s]}" for s in SEV_ORDER) + ")"


@command("trivy", help="Escáner de vulnerabilidades, secretos y misconfiguraciones (image, fs, config, k8s)", area=ASEC,
         usage="trivy image registry.tienda.io/php-api:1.9.1 --severity HIGH,CRITICAL | trivy fs ~/repos/webapp | trivy config ~/repos/platform-k8s | trivy k8s --report summary")
def trivy(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["Scanner for vulnerabilities in container images, file systems, and Git repositories, as well as for configuration issues and hard-coded secrets",
                     "", "Scanning Commands:", "  config, filesystem (fs), image (i), kubernetes (k8s), repository (repo), sbom", "", "Flags: --severity, --exit-code, --ignore-unfixed, -f table|json, -o file, --scanners"])
    if args[0] in ("--version", "-v", "version"):
        return "Version: 0.52.2\nVulnerability DB:\n  Version: 2\n  UpdatedAt: 2024-07-01 06:12:41 +0000 UTC"
    sub = {"i": "image", "filesystem": "fs", "kubernetes": "k8s", "repository": "repo"}.get(args[0], args[0])
    pos, o, _ = parse_flags(args[1:], values={"severity": ["-s", "--severity"], "exit-code": ["--exit-code"], "format": ["-f", "--format"], "output": ["-o", "--output"],
                                              "scanners": ["--scanners", "--security-checks"], "report": ["--report"], "n": ["-n", "--namespace"], "context": ["--context"],
                                              "skip-dirs": ["--skip-dirs"], "ignorefile": ["--ignorefile"], "timeout": ["--timeout"], "include-namespaces": ["--include-namespaces"]},
                            bools={"ignore-unfixed": ["--ignore-unfixed"], "quiet": ["-q", "--quiet"], "no-progress": ["--no-progress"], "list-all-pkgs": ["--list-all-pkgs"],
                                   "skip-db-update": ["--skip-db-update"], "all-namespaces": ["-A", "--all-namespaces"]}, cmd="trivy")
    sevs = (o["severity"] or ",".join(SEV_ORDER)).upper().split(",")
    for s in sevs:
        if s not in SEV_ORDER:
            raise Fail(f"FATAL\tunable to parse severity: {s}")
    ign = set()
    igf = sess.path(o["ignorefile"] or ".trivyignore")
    if sess.wvfs().isfile(igf):
        ign = {l_.strip() for l_ in sess.wvfs().read(igf).splitlines() if l_.strip() and not l_.startswith("#")}
    flt = lambda fs: [f for f in fs if f["sev"] in sevs and f.get("cve", f.get("id")) not in ign and (not o["ignore-unfixed"] or f.get("fix", "x"))]
    out, found = [], 0
    store = sess.store
    log = [] if o["quiet"] else [f"{now_iso()}\tINFO\tVulnerability scanning is enabled", f"{now_iso()}\tINFO\tSecret scanning is enabled"]
    if sub == "image":
        if not pos:
            raise Fail("FATAL\timage name is required (trivy image <imagen>)")
        image = pos[0]
        if not k8s.image_exists(store, image):
            raise Fail(f"FATAL\tFatal error\timage scan error: scan error: unable to initialize a scan service: unable to initialize an image scan service: failed to parse the image name: "
                       f"could not find image {image}: unable to inspect the image ({image}): Error response from daemon: manifest unknown")
        fs = flt(_image_report(store, image))
        found = len(fs)
        if (o["format"] or "table") == "json":
            out.append(json.dumps({"SchemaVersion": 2, "ArtifactName": image, "ArtifactType": "container_image",
                                   "Results": [{"Target": t, "Vulnerabilities": [{"VulnerabilityID": f["cve"], "PkgName": f["pkg"], "InstalledVersion": f["inst"], "FixedVersion": f["fix"],
                                                                                  "Severity": f["sev"], "Title": f["title"]} for f in fs if f["target"] == t]}
                                               for t in dict.fromkeys(f["target"] for f in fs)]}, indent=2))
        else:
            targets = dict.fromkeys(f["target"] for f in _image_report(store, image))
            for t in targets:
                tf = [f for f in fs if f["target"] == t]
                out += ["", t, "=" * len(t), _summary(tf), ""]
                if tf:
                    tf.sort(key=lambda f: -SEV_ORDER.index(f["sev"]))
                    out.append(_box(["Library", "Vulnerability", "Severity", "Status", "Installed Version", "Fixed Version", "Title"],
                                    [[f["pkg"], f["cve"], f["sev"], "fixed" if f["fix"] else "affected", f["inst"], f["fix"], f["title"][:60]] for f in tf]))
    elif sub in ("fs", "repo"):
        path = sess.path(pos[0] if pos else ".")
        if not sess.wvfs().exists(path):
            raise Fail(f"FATAL\tFatal error\tfs scan error: scan error: scan failed: failed analysis: walk error: lstat {path}: no such file or directory")
        scanners = (o["scanners"] or "vuln,secret").split(",")
        vulns, secrets = _lock_findings(sess, path)
        vulns = flt(vulns) if "vuln" in scanners else []
        secrets = [s for s in secrets if s["sev"] in sevs] if "secret" in scanners else []
        mis = [m for m in _misconfigs(sess, path) if m[2] in sevs and m[1] not in ign] if ("misconfig" in scanners or "config" in scanners) else []
        found = len(vulns) + len(secrets) + len(mis)
        for t in dict.fromkeys(f["target"] for f in vulns):
            tf = [f for f in vulns if f["target"] == t]
            out += ["", f"{t} ({tf[0]['type']})", "=" * (len(t) + len(tf[0]['type']) + 3), _summary(tf), "",
                    _box(["Library", "Vulnerability", "Severity", "Status", "Installed Version", "Fixed Version", "Title"],
                         [[f["pkg"], f["cve"], f["sev"], "fixed", f["inst"], f["fix"], f["title"][:60]] for f in tf])]
        for t in dict.fromkeys(s["target"] for s in secrets):
            ts = [s for s in secrets if s["target"] == t]
            out += ["", f"{t} (secrets)", "=" * (len(t) + 10), _summary(ts), ""] + [f"{s['sev']}: {s['rule']}\n" + "═" * 40 + f"\n{s['line']} [ {s['text']}\n" + "─" * 40 for s in ts]
        if mis:
            out += _fmt_mis(mis)
        if not found:
            out.append("" if o["quiet"] else f"{now_iso()}\tINFO\tNumber of language-specific files\tnum={sum(1 for p in sess.wvfs().walk(path) if posixpath.basename(p) in ('go.mod', 'composer.json', 'package.json'))}")
    elif sub == "config":
        path = sess.path(pos[0] if pos else ".")
        mis = [m for m in _misconfigs(sess, path) if m[2] in sevs and m[1] not in ign]
        found = len(mis)
        out += _fmt_mis(mis) if mis else ["", "(sin misconfiguraciones con esa severidad)"]
    elif sub == "k8s":
        cluster = sess.require_context(o["context"])
        target = pos[0] if pos else "cluster"
        ns = o["n"] if target != "cluster" or o["n"] else None
        rows = []
        seen = {}
        for kind in ("Deployment", "StatefulSet"):
            for w in store.list(kind, ns, cluster):
                img = k8s.main_container(w)["image"]
                if img not in seen:
                    seen[img] = flt(_image_report(store, img)) if k8s.image_exists(store, img) else []
                c_ = {s: sum(1 for f in seen[img] if f["sev"] == s) for s in SEV_ORDER}
                ctr = k8s.main_container(w)
                sc = ctr.get("securityContext") or {}
                mis = sum([sc.get("allowPrivilegeEscalation") is not False, not sc.get("runAsNonRoot"), not sc.get("readOnlyRootFilesystem"),
                           not (ctr.get("resources", {}).get("limits") or {}).get("memory")])
                rows.append([w["_ns"], f"{kind}/{w['_name']}", c_["CRITICAL"] or "", c_["HIGH"] or "", c_["MEDIUM"] or "", c_["LOW"] or "", "", mis or "", "", "", ""])
                found += sum(c_.values())
        if (o["report"] or "summary") == "summary":
            out += ["", f"Summary Report for {cluster}", "=" * (19 + len(cluster)), "", "Workload Assessment",
                    _box(["Namespace", "Resource", "Vulns C", "H", "M", "L", "U", "Misconfig H", "M", "L", "Secrets"], rows),
                    "Severities: C=CRITICAL H=HIGH M=MEDIUM L=LOW U=UNKNOWN"]
        else:
            out.append(join(f"{r[0]}/{r[1]}: CRITICAL={r[2] or 0} HIGH={r[3] or 0}" for r in rows))
    elif sub == "sbom" or (sub == "image" and o["format"] in ("cyclonedx", "spdx-json")):
        raise Fail("(simulador) usa 'trivy image <img> -f json' para el inventario de paquetes")
    else:
        raise Fail(f'Error: unknown command "{sub}" for "trivy"')
    text = join(log + out)
    if o["output"]:
        sess.wvfs().write(sess.path(o["output"]), text + "\n", owner=sess.username)
        text = ""
    rc = int(o["exit-code"]) if o["exit-code"] and found else 0
    return Result(text + ("\n" if text else ""), "", rc)


def _fmt_mis(mis):
    out = []
    for t in dict.fromkeys(m[0] for m in mis):
        tm = [m for m in mis if m[0] == t]
        c_ = {s: sum(1 for m in tm if m[2] == s) for s in SEV_ORDER}
        out += ["", f"{t} ({'dockerfile' if 'Dockerfile' in t else 'terraform' if t.endswith('.tf') else 'kubernetes'})", "=" * (len(t) + 13),
                f"Tests: {len(tm) + 12} (SUCCESSES: 12, FAILURES: {len(tm)})", f"Failures: {len(tm)} (" + ", ".join(f"{s}: {c_[s]}" for s in SEV_ORDER) + ")", ""]
        for _, code, sev, title, msg in tm:
            out += [f"{code} ({sev}): {msg}", "═" * 60, title, "", f"See https://avd.aquasec.com/misconfig/{code.lower()}", "─" * 60]
    return out


# ====================================================================== cosign
@command("cosign", help="Firma y verificación de imágenes (Sigstore): generate-key-pair, sign, verify, tree", area=ASEC,
         usage="cosign generate-key-pair | cosign sign --key cosign.key registry.tienda.io/webapp:3.2.0 | cosign verify --key cosign.pub <imagen>")
def cosign(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return "Usage: cosign [command]\n\nAvailable Commands:\n  generate-key-pair, sign, verify, tree, version, triangulate"
    sub, rest = args[0], args[1:]
    pos, o, _ = parse_flags(rest, values={"key": ["--key"], "cert-identity": ["--certificate-identity"], "oidc-issuer": ["--certificate-oidc-issuer"], "output-file": ["--output-file"],
                                          "a": ["-a", "--annotations"]}, bools={"y": ["-y", "--yes"], "tlog-upload": ["--tlog-upload"]}, allow_unknown=True, cmd="cosign")
    store = sess.store
    vfs = sess.wvfs()
    if sub == "version":
        return "  ______   ______        _______. __    _______ .__   __.\nGitVersion:    v2.2.4"
    if sub == "generate-key-pair":
        pw = sess.env.get("COSIGN_PASSWORD")
        if pw is None:
            if not sess.interactive:
                raise Fail("Error: password required (export COSIGN_PASSWORD=... para uso no interactivo)")
            pw = sess.read_secret("Enter password for private key: ")
        kid = sha(f"{sess.uid}{now_iso()}{random.random()}", 16)
        vfs.write(sess.path("cosign.key"), f"-----BEGIN ENCRYPTED SIGSTORE PRIVATE KEY-----\n{base64.b64encode(json.dumps({'kid': kid, 'pw': sha(pw, 20)}).encode()).decode()}\n-----END ENCRYPTED SIGSTORE PRIVATE KEY-----\n",
                  owner=sess.username, mode="600")
        vfs.write(sess.path("cosign.pub"), f"-----BEGIN PUBLIC KEY-----\n{base64.b64encode(('cosign-pub:' + kid).encode()).decode()}\n-----END PUBLIC KEY-----\n", owner=sess.username)
        return "Private key written to cosign.key\nPublic key written to cosign.pub"

    def read_key(path, private):
        p = sess.path(path)
        if not vfs.isfile(p):
            raise Fail(f"Error: loading key: open {path}: no such file or directory")
        body = "".join(l_ for l_ in vfs.read(p).splitlines() if not l_.startswith("-----"))
        try:
            raw = base64.b64decode(body).decode()
        except Exception:
            raise Fail("Error: invalid key format")
        if private:
            return json.loads(raw)
        if not raw.startswith("cosign-pub:"):
            raise Fail("Error: loading public key: unsupported key type")
        return raw.split(":", 1)[1]
    if sub in ("sign", "verify", "tree"):
        if not pos:
            raise Fail("Error: image reference required")
        image = pos[0]
        repo, tag = k8s.split_image(image)
        reg = store.get("registry.repo", repo)
        if not repo.startswith("registry.tienda.io/") or not reg or tag not in reg.get("tags", {}):
            raise Fail(f"Error: accessing entity: GET https://{repo.split('/')[0]}/v2/{'/'.join(repo.split('/')[1:])}/manifests/{tag}: MANIFEST_UNKNOWN: manifest unknown")
        digest = reg["tags"][tag]["digest"]
        sigs = reg["tags"][tag].setdefault("signatures", [])
        if sub == "sign":
            if not o["key"]:
                if not o["y"]:
                    raise Fail("Error: keyless signing requiere un navegador para OIDC (simulador: usa --key cosign.key)")
            k = read_key(o["key"], True)
            pw = sess.env.get("COSIGN_PASSWORD")
            if pw is None:
                pw = sess.read_secret("Enter password for private key: ") if sess.interactive else ""
            if sha(pw, 20) != k["pw"]:
                raise Fail("Error: signing [" + image + "]: getting signer: reading key: decrypt: encrypted: decryption failed")
            if not any(s["kid"] == k["kid"] for s in sigs):
                sigs.append({"kid": k["kid"], "ts": now_iso(), "annotations": o["a"]})
            store.put("registry.repo", repo, reg)
            warn = "" if "@sha256" in image else f"WARNING: Image reference {image} uses a tag, not a digest, to identify the image to sign.\n    This can lead you to sign a different image than the intended one. Please use a\n    digest ({repo}@{digest}) rather than tag to identify the image to sign.\n\n"
            return Result(f"Pushing signature to: {repo}\n", warn, 0)
        if sub == "tree":
            return join([f"📦 Supply Chain Security Related artifacts for an image: {image}"] + ([f"└── 🔐 Signatures for an image tag: {repo}:{digest.replace(':', '-')}.sig",
                                                                                                   f"   └── 🍒 sha256:{sha(digest, 64)}"] if sigs else ["No Supply Chain Security Related Artifacts artifacts found for image " + image]))
        if o["cert-identity"] or not o["key"]:
            raise Fail(f"Error: no matching signatures: none of the expected identities matched what was in the certificate (no hay firmas keyless para {image})")
        kid = read_key(o["key"], False)
        if not any(s["kid"] == kid for s in sigs):
            raise Fail(f"Error: no matching signatures:\n\nmain.go:69: error during command execution: no matching signatures:", 1)
        return Result(json.dumps([{"critical": {"identity": {"docker-reference": repo}, "image": {"docker-manifest-digest": digest}, "type": "cosign container image signature"},
                                   "optional": None}]) + "\n",
                      f"\nVerification for {image} --\nThe following checks were performed on each of these signatures:\n  - The cosign claims were validated\n  - Existence of the claims in the transparency log was verified offline\n  - The signatures were verified against the specified public key\n", 0)
    raise Fail(f'Error: unknown command "{sub}" for "cosign"')


# ====================================================================== kube-bench
@command("kube-bench", help="CIS Kubernetes Benchmark sobre un nodo (ejecútalo dentro del nodo: ssh / kubectl debug node / oc debug node)", area=ASEC,
         usage="kube-bench run --targets node | kube-bench --benchmark aks-1.0")
def kube_bench(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"targets": ["--targets"], "benchmark": ["--benchmark"], "check": ["-c", "--check"], "json": ["--outputfile"]},
                            bools={"jsonfmt": ["--json"], "nototals": ["--nototals"]}, allow_unknown=True, cmd="kube-bench")
    h = sess.host
    if h["type"] != "node":
        raise Fail("kube-bench: debe ejecutarse en el nodo (accede con ssh <nodo>, kubectl debug node/<nodo> u oc debug node/<nodo> + chroot /host), "
                   "o desplegarse como Job: kubectl apply -f job-node.yaml")
    targets = (o["targets"] or "node").split(",")
    vfs = sess.vfs
    cfg_p = "/var/lib/kubelet/config.yaml"
    cfg = {}
    if vfs.isfile(cfg_p):
        try:
            cfg = yaml.safe_load(vfs.read(cfg_p)) or {}
        except yaml.YAMLError:
            cfg = {}
    prov = h["cluster"].split("-")[0]
    bench = o["benchmark"] or {"aks": "aks-1.0", "gke": "gke-1.4.0", "eks": "eks-1.2.0", "ocp": "rh-1.0"}.get(prov, "cis-1.8")
    out = [f"[INFO] 4 Worker Node Security Configuration ({bench})", "[INFO] 4.1 Worker Node Configuration Files"]
    res = []
    st = vfs.stat(cfg_p)
    res.append(("4.1.9", "If the kubelet config.yaml configuration file is being used validate permissions set to 600 or more restrictive", st and st["mode"] in ("600", "400")))
    res.append(("4.1.10", "If the kubelet config.yaml configuration file is being used validate file ownership is set to root:root", st and st["owner"] == "root"))
    auth = cfg.get("authentication") or {}
    res.append(("4.2.1", "Ensure that the --anonymous-auth argument is set to false", (auth.get("anonymous") or {}).get("enabled") is False))
    res.append(("4.2.2", "Ensure that the --authorization-mode argument is not set to AlwaysAllow", (cfg.get("authorization") or {}).get("mode", "AlwaysAllow") != "AlwaysAllow"))
    res.append(("4.2.3", "Ensure that the --client-ca-file argument is set as appropriate", bool((auth.get("x509") or {}).get("clientCAFile")) or prov == "ocp"))
    res.append(("4.2.4", "Verify that the --read-only-port argument is set to 0", cfg.get("readOnlyPort", 10255) == 0))
    res.append(("4.2.6", "Ensure that the --protect-kernel-defaults argument is set to true", cfg.get("protectKernelDefaults") is True))
    res.append(("4.2.10", "Ensure that the --rotate-certificates argument is not set to false", cfg.get("rotateCertificates", True) is not False))
    res.append(("4.2.11", "Verify that the RotateKubeletServerCertificate argument is set to true", cfg.get("serverTLSBootstrap") is True))
    out.append("[INFO] 4.2 Kubelet")
    for cid, txt, ok in res:
        out.append(f"[{'PASS' if ok else 'FAIL'}] {cid} {txt}")
    fails = [r for r in res if not r[2]]
    if "master" in targets or "controlplane" in targets:
        out.insert(0, "[INFO] 1 Control Plane Security Configuration\n[WARN] Plano de control gestionado por el proveedor (" + prov.upper() + "): checks no aplicables desde el nodo" if prov != "ocp" else "[INFO] 1 Control Plane: usa el Compliance Operator (oc get compliancecheckresults)")
    if fails:
        out += ["", "== Remediations node =="]
        for cid, txt, _ in fails:
            fix = {"4.2.1": "Edit the kubelet config file /var/lib/kubelet/config.yaml and set authentication: anonymous: enabled to false",
                   "4.2.4": "Set readOnlyPort to 0 in /var/lib/kubelet/config.yaml", "4.2.6": "Set protectKernelDefaults: true in the kubelet config file",
                   "4.1.9": f"Run: chmod 600 {cfg_p}", "4.2.2": "Set authorization.mode to Webhook in the kubelet config file",
                   "4.2.11": "Set serverTLSBootstrap: true in the kubelet config file", "4.2.3": "Set authentication.x509.clientCAFile in the kubelet config file"}.get(cid, "See the CIS benchmark")
            out.append(f"{cid} {fix}\nThen restart the kubelet: systemctl daemon-reload && systemctl restart kubelet.service")
    n_pass = len(res) - len(fails)
    if not o["nototals"]:
        out += ["", "== Summary node ==", f"{n_pass} checks PASS", f"{len(fails)} checks FAIL", "0 checks WARN", "0 checks INFO", "", "== Summary total ==",
                f"{n_pass} checks PASS", f"{len(fails)} checks FAIL", "0 checks WARN", "0 checks INFO"]
    if o["jsonfmt"]:
        return json.dumps({"Controls": [{"id": "4", "text": "Worker Node Security Configuration", "tests": [{"results": [{"test_number": c_, "test_desc": t, "status": "PASS" if ok else "FAIL"} for c_, t, ok in res]}]}],
                           "Totals": {"total_pass": n_pass, "total_fail": len(fails)}}, indent=2)
    return join(out)
