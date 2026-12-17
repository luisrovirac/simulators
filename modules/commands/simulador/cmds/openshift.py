"""Red Hat OpenShift: `oc` sobre un clúster OpenShift 4.15 sembrado (ocp-prod).

Incluye: login/whoami/projects, Routes (edge/passthrough/reencrypt), ClusterVersion y upgrades (adm upgrade),
ClusterOperators, MachineConfig/MachineConfigPools (rollout nodo a nodo, ficheros reales en el nodo),
nodos master/infra/worker, CSRs (aprobación en dos pasos de un nodo nuevo), OLM (CatalogSource, PackageManifest,
Subscription, InstallPlan, CSV, OperatorGroup), quotas/limitranges (con enforcement), SCC (restricted-v2 vs anyuid),
ODF (StorageCluster, StorageClasses, PV/PVC), ACM (MultiClusterHub, ManagedCluster, Policy), Quay y Service Mesh.
El clúster se crea perezosamente en el mundo del usuario; el contexto aparece tras `oc login`.
"""
import base64
import copy
import json
import posixpath
import random
import re
import urllib.parse

import yaml

from . import command, COMMANDS
from . import _platform as P
from .. import k8s
from ..db import Store
from ..k8s import meta, container, workload
from ..util import Fail, Result, parse_flags, table, age, ago_iso, now_iso, seconds_since, sha, short_hash, rand_suffix, b64e
from ..vfs import VFS
from .linux import join

P.install()
A = "OpenShift"
OCP = "ocp-prod"
API = "https://api.ocp-prod.tienda.example.com:6443"
CONSOLE = "https://console-openshift-console.apps.ocp-prod.tienda.example.com"
APPS = "apps.ocp-prod.tienda.example.com"
INFRA_ID = "ocp-prod-8xk2p"
KUBE_VERSION = {"4.15": "v1.28.9+2f7b992", "4.16": "v1.29.6+aba1e8d"}
RHCOS = {"4.15": "Red Hat Enterprise Linux CoreOS 415.92.202405201956-0 (Plow)", "4.16": "Red Hat Enterprise Linux CoreOS 416.94.202407081958-0"}
GRAPH = {
    "stable-4.15": ["4.15.12", "4.15.14", "4.15.18"],
    "fast-4.15": ["4.15.12", "4.15.14", "4.15.18", "4.15.20"],
    "candidate-4.15": ["4.15.12", "4.15.14", "4.15.18", "4.15.20", "4.15.21"],
    "stable-4.16": ["4.15.14", "4.15.18", "4.16.3", "4.16.8"],
    "fast-4.16": ["4.15.14", "4.15.18", "4.15.20", "4.16.3", "4.16.8", "4.16.10"],
    "eus-4.16": ["4.15.18", "4.16.8"],
}
UPGRADE_SECS = 90
MCO_NODE_SECS = 25

P.add_images({
    "quay.io/openshift-release-dev/ocp-v4.0-art-dev": ["router", "console", "operator", "mco", "4.15", "4.16"],
    "nginxinc/nginx-unprivileged": ["1.27", "1.25", "latest"],
    "registry.redhat.io/ubi9/ubi": ["9.4", "latest"], "registry.redhat.io/ubi9/ubi-minimal": ["9.4", "latest"],
    "registry.redhat.io/openshift-gitops-1/gitops-rhel8-operator": ["v1.12.3"],
    "registry.redhat.io/odf4/odf-rhel9-operator": ["v4.15.3"],
    "registry.redhat.io/openshift-service-mesh/istio-rhel8-operator": ["2.5.2"],
    "registry.redhat.io/rhacm2/multiclusterhub-rhel9": ["v2.10.3"],
    "registry.redhat.io/quay/quay-operator-rhel8": ["v3.11.2"],
    "registry.redhat.io/web-terminal/web-terminal-rhel9-operator": ["1.10.0"],
    "ghcr.io/external-secrets/external-secrets": ["v0.9.19"],
    "registry.redhat.io/compliance/openshift-compliance-rhel8-operator": ["1.5.0"],
    "registry.redhat.io/openshift-logging/cluster-logging-rhel9-operator": ["v5.9.3"],
})

# imágenes que necesitan root (fallan con la SCC restricted-v2 por defecto)
ROOT_IMAGES = {"nginx", "httpd", "mysql", "redis", "mongo", "rabbitmq", "grafana/grafana", "busybox"}


# ====================================================================== kinds y columnas
def _a(o):
    return age(o.get("metadata", {}).get("creationTimestamp"))


def _ver_of(o):
    return (o.get("status", {}).get("versions") or [{}])[0].get("version", "")


def _route_cols(o, wide):
    sp, md = o.get("spec", {}), o["metadata"]
    ing = (o.get("status", {}).get("ingress") or [{}])[0]
    adm = next((c_ for c_ in ing.get("conditions", []) if c_.get("type") == "Admitted"), {})
    host = sp.get("host", "")
    if adm.get("status") == "False":
        host = adm.get("reason", "HostAlreadyClaimed")
    tls = sp.get("tls") or {}
    term = tls.get("termination", "")
    if term and tls.get("insecureEdgeTerminationPolicy"):
        term += "/" + tls["insecureEdgeTerminationPolicy"]
    port = (sp.get("port") or {}).get("targetPort", "<all>")
    return (["NAME", "HOST/PORT", "PATH", "SERVICES", "PORT", "TERMINATION", "WILDCARD"],
            [md["name"], host, sp.get("path", ""), sp.get("to", {}).get("name", ""), port, term, sp.get("wildcardPolicy", "None")])


def _cv_cols(o, wide):
    st = o.get("status", {})
    hist = st.get("history") or [{}]
    prog = P.cond(o, "Progressing")
    cur = next((h["version"] for h in hist if h.get("state") == "Completed"), hist[0].get("version"))
    msg = next((c_["message"] for c_ in st.get("conditions", []) if c_["type"] == "Progressing"), "")
    since = next((c_.get("lastTransitionTime") for c_ in st.get("conditions", []) if c_["type"] == "Progressing"), None)
    return (["NAME", "VERSION", "AVAILABLE", "PROGRESSING", "SINCE", "STATUS"],
            [o["metadata"]["name"], cur, P.cond(o, "Available") or "True", prog or "False", age(since), msg])


def _co_cols(o, wide):
    st = o.get("status", {})
    since = max((c_.get("lastTransitionTime", "") for c_ in st.get("conditions", [])), default=None)
    msg = next((c_.get("message", "") for c_ in st.get("conditions", []) if c_["type"] == "Degraded" and c_["status"] == "True"), "") or \
        next((c_.get("message", "") for c_ in st.get("conditions", []) if c_["type"] == "Progressing" and c_["status"] == "True"), "")
    return (["NAME", "VERSION", "AVAILABLE", "PROGRESSING", "DEGRADED", "SINCE", "MESSAGE"],
            [o["metadata"]["name"], _ver_of(o), P.cond(o, "Available"), P.cond(o, "Progressing"), P.cond(o, "Degraded"), age(since), msg[:90]])


def _mcp_cols(o, wide):
    st = o.get("status", {})
    return (["NAME", "CONFIG", "UPDATED", "UPDATING", "DEGRADED", "MACHINECOUNT", "READYMACHINECOUNT", "UPDATEDMACHINECOUNT", "DEGRADEDMACHINECOUNT", "AGE"],
            [o["metadata"]["name"], st.get("configuration", {}).get("name", ""), P.cond(o, "Updated"), P.cond(o, "Updating"), P.cond(o, "Degraded"),
             st.get("machineCount", 0), st.get("readyMachineCount", 0), st.get("updatedMachineCount", 0), st.get("degradedMachineCount", 0), _a(o)])


def _mc_cols(o, wide):
    ann = o["metadata"].get("annotations") or {}
    ign = ((o.get("spec") or {}).get("config") or {}).get("ignition", {}).get("version", "")
    return (["NAME", "GENERATEDBYCONTROLLER", "IGNITIONVERSION", "AGE"],
            [o["metadata"]["name"], ann.get("machineconfiguration.openshift.io/generated-by-controller-version", ""), ign, _a(o)])


def _csr_cols(o, wide):
    st = o.get("status", {})
    conds = [c_["type"] for c_ in st.get("conditions", [])]
    cond = ",".join(conds) if conds else "Pending"
    if "Approved" in conds and st.get("certificate"):
        cond = "Approved,Issued"
    sp = o.get("spec", {})
    return (["NAME", "AGE", "SIGNERNAME", "REQUESTOR", "REQUESTEDDURATION", "CONDITION"],
            [o["metadata"]["name"], _a(o), sp.get("signerName", ""), sp.get("username", ""), "<none>", cond])


def _csv_cols(o, wide):
    sp = o.get("spec", {})
    return (["NAME", "DISPLAY", "VERSION", "REPLACES", "PHASE"],
            [o["metadata"]["name"], sp.get("displayName", ""), sp.get("version", ""), sp.get("replaces", ""), o.get("status", {}).get("phase", "")])


def _sub_cols(o, wide):
    sp = o.get("spec", {})
    return (["NAME", "PACKAGE", "SOURCE", "CHANNEL"], [o["metadata"]["name"], sp.get("name", ""), sp.get("source", ""), sp.get("channel", "")])


def _ip_cols(o, wide):
    sp = o.get("spec", {})
    return (["NAME", "CSV", "APPROVAL", "APPROVED"],
            [o["metadata"]["name"], ",".join(sp.get("clusterServiceVersionNames", [])), sp.get("approval", "Automatic"), str(sp.get("approved", True)).lower()])


def _cs_cols(o, wide):
    sp = o.get("spec", {})
    return (["NAME", "DISPLAY", "TYPE", "PUBLISHER", "AGE"], [o["metadata"]["name"], sp.get("displayName", ""), sp.get("sourceType", "grpc"), sp.get("publisher", ""), _a(o)])


def _pm_cols(o, wide):
    return (["NAME", "CATALOG", "AGE"], [o["metadata"]["name"], o.get("status", {}).get("catalogSourceDisplayName", ""), _a(o)])


def _quota_cols(o, wide):
    st = o.get("status", {})
    hard, used = st.get("hard") or o.get("spec", {}).get("hard", {}), st.get("used", {})
    req = ", ".join(f"{k}: {used.get(k, '0')}/{v}" for k, v in hard.items() if not k.startswith("limits."))
    lim = ", ".join(f"{k}: {used.get(k, '0')}/{v}" for k, v in hard.items() if k.startswith("limits."))
    return (["NAME", "AGE", "REQUEST", "LIMIT"], [o["metadata"]["name"], _a(o), req, lim])


def _lr_cols(o, wide):
    return (["NAME", "CREATED AT"], [o["metadata"]["name"], o["metadata"].get("creationTimestamp", "")])


def _pv_cols(o, wide):
    sp, st = o.get("spec", {}), o.get("status", {})
    claim = sp.get("claimRef") or {}
    return (["NAME", "CAPACITY", "ACCESS MODES", "RECLAIM POLICY", "STATUS", "CLAIM", "STORAGECLASS", "VOLUMEATTRIBUTESCLASS", "REASON", "AGE"],
            [o["metadata"]["name"], sp.get("capacity", {}).get("storage", ""), ",".join({"ReadWriteOnce": "RWO", "ReadWriteMany": "RWX", "ReadOnlyMany": "ROX"}.get(m, m) for m in sp.get("accessModes", [])),
             sp.get("persistentVolumeReclaimPolicy", "Delete"), st.get("phase", "Bound"), f"{claim.get('namespace')}/{claim.get('name')}" if claim else "",
             sp.get("storageClassName", ""), "<unset>", "", _a(o)])


def _sc_cols(o, wide):
    ann = o["metadata"].get("annotations") or {}
    name = o["metadata"]["name"] + (" (default)" if ann.get("storageclass.kubernetes.io/is-default-class") == "true" else "")
    return (["NAME", "PROVISIONER", "RECLAIMPOLICY", "VOLUMEBINDINGMODE", "ALLOWVOLUMEEXPANSION", "AGE"],
            [name, o.get("provisioner", ""), o.get("reclaimPolicy", "Delete"), o.get("volumeBindingMode", "Immediate"), str(o.get("allowVolumeExpansion", False)).lower(), _a(o)])


def _scc_cols(o, wide):
    return (["NAME", "PRIV", "CAPS", "SELINUX", "RUNASUSER", "FSGROUP", "SUPGROUP", "PRIORITY", "READONLYROOTFS", "VOLUMES"],
            [o["metadata"]["name"], str(o.get("allowPrivilegedContainer", False)).lower(), json.dumps(o.get("allowedCapabilities") or []),
             o.get("seLinuxContext", {}).get("type", "MustRunAs"), o.get("runAsUser", {}).get("type", "MustRunAsRange"),
             o.get("fsGroup", {}).get("type", "MustRunAs"), o.get("supplementalGroups", {}).get("type", "RunAsAny"),
             str(o.get("priority") or "<no value>"), str(o.get("readOnlyRootFilesystem", False)).lower(), json.dumps(o.get("volumes", []))])


def _stc_cols(o, wide):
    st = o.get("status", {})
    return (["NAME", "AGE", "PHASE", "EXTERNAL", "CREATED AT", "VERSION"], [o["metadata"]["name"], _a(o), st.get("phase", ""), "", o["metadata"].get("creationTimestamp", ""), st.get("version", "")])


def _mcl_cols(o, wide):
    sp = o.get("spec", {})
    urls = ",".join(c_.get("url", "") for c_ in sp.get("managedClusterClientConfigs", []))
    return (["NAME", "HUB ACCEPTED", "MANAGED CLUSTER URLS", "JOINED", "AVAILABLE", "AGE"],
            [o["metadata"]["name"], str(sp.get("hubAcceptsClient", False)).lower(), urls, P.cond(o, "ManagedClusterJoined") or "", P.cond(o, "ManagedClusterConditionAvailable") or "Unknown", _a(o)])


def _mch_cols(o, wide):
    return (["NAME", "STATUS", "AGE", "CURRENTVERSION", "DESIREDVERSION"], [o["metadata"]["name"], o.get("status", {}).get("phase", ""), _a(o), o.get("status", {}).get("currentVersion", ""), o.get("status", {}).get("desiredVersion", "")])


def _pol_cols(o, wide):
    return (["NAME", "REMEDIATION ACTION", "COMPLIANCE STATE", "AGE"], [o["metadata"]["name"], o.get("spec", {}).get("remediationAction", "inform"), o.get("status", {}).get("compliant", ""), _a(o)])


def _quay_cols(o, wide):
    return (["NAME", "AGE"], [o["metadata"]["name"], _a(o)])


def _smcp_cols(o, wide):
    st = o.get("status", {})
    return (["NAME", "READY", "STATUS", "PROFILES", "VERSION", "AGE"], [o["metadata"]["name"], st.get("readiness", {}).get("summary", ""), st.get("phase", ""), json.dumps(o.get("spec", {}).get("profiles", ["default"])), o.get("spec", {}).get("version", ""), _a(o)])


def _smmr_cols(o, wide):
    st = o.get("status", {})
    return (["NAME", "READY", "STATUS", "AGE"], [o["metadata"]["name"], f"{len(st.get('configuredMembers', []))}/{len(o.get('spec', {}).get('members', []))}", "Configured" if st.get("configuredMembers") is not None else "", _a(o)])


def _rb_cols(o, wide):
    rr = o.get("roleRef", {})
    subs = o.get("subjects", [])
    return (["NAME", "ROLE", "AGE", "USERS", "GROUPS", "SERVICEACCOUNTS"],
            [o["metadata"]["name"], f"{rr.get('kind')}/{rr.get('name')}", _a(o), ", ".join(s["name"] for s in subs if s["kind"] == "User"),
             ", ".join(s["name"] for s in subs if s["kind"] == "Group"), ", ".join(f"{s.get('namespace', '')}/{s['name']}" for s in subs if s["kind"] == "ServiceAccount")])


def _sa_cols(o, wide):
    return (["NAME", "SECRETS", "AGE"], [o["metadata"]["name"], len(o.get("secrets", [])), _a(o)])


def _ic_cols(o, wide):
    return (["NAME", "AGE"], [o["metadata"]["name"], _a(o)])


R = P.register_kind
R("Route", True, "route.openshift.io/v1", "routes", "route", columns=_route_cols)
R("ClusterVersion", False, "config.openshift.io/v1", "clusterversions", "clusterversion", columns=_cv_cols)
R("ClusterOperator", False, "config.openshift.io/v1", "clusteroperators", "clusteroperator", "co", columns=_co_cols)
R("MachineConfigPool", False, "machineconfiguration.openshift.io/v1", "machineconfigpools", "machineconfigpool", "mcp", columns=_mcp_cols)
R("MachineConfig", False, "machineconfiguration.openshift.io/v1", "machineconfigs", "machineconfig", "mc", columns=_mc_cols)
R("CertificateSigningRequest", False, "certificates.k8s.io/v1", "certificatesigningrequests", "certificatesigningrequest", "csr", columns=_csr_cols)
R("ClusterServiceVersion", True, "operators.coreos.com/v1alpha1", "clusterserviceversions", "clusterserviceversion", "csv", "csvs", columns=_csv_cols)
R("Subscription", True, "operators.coreos.com/v1alpha1", "subscriptions", "subscription", "sub", "subs", "subscriptions.operators.coreos.com", columns=_sub_cols)
R("InstallPlan", True, "operators.coreos.com/v1alpha1", "installplans", "installplan", "ip", columns=_ip_cols)
R("CatalogSource", True, "operators.coreos.com/v1alpha1", "catalogsources", "catalogsource", "catsrc", columns=_cs_cols)
R("OperatorGroup", True, "operators.coreos.com/v1", "operatorgroups", "operatorgroup", "og", versions=["operators.coreos.com/v1", "operators.coreos.com/v1alpha2"])
R("PackageManifest", True, "packages.operators.coreos.com/v1", "packagemanifests", "packagemanifest", columns=_pm_cols)
R("ResourceQuota", True, "v1", "resourcequotas", "resourcequota", "quota", columns=_quota_cols)
R("LimitRange", True, "v1", "limitranges", "limitrange", "limits", columns=_lr_cols)
R("PersistentVolume", False, "v1", "persistentvolumes", "persistentvolume", "pv", columns=_pv_cols)
R("StorageClass", False, "storage.k8s.io/v1", "storageclasses", "storageclass", "sc", columns=_sc_cols)
R("StorageCluster", True, "ocs.openshift.io/v1", "storageclusters", "storagecluster", columns=_stc_cols)
R("SecurityContextConstraints", False, "security.openshift.io/v1", "securitycontextconstraints", "securitycontextconstraint", "scc", columns=_scc_cols)
R("ManagedCluster", False, "cluster.open-cluster-management.io/v1", "managedclusters", "managedcluster", columns=_mcl_cols)
R("MultiClusterHub", True, "operator.open-cluster-management.io/v1", "multiclusterhubs", "multiclusterhub", "mch", columns=_mch_cols)
R("Policy", True, "policy.open-cluster-management.io/v1", "policies", "policy", columns=_pol_cols)
R("QuayRegistry", True, "quay.redhat.com/v1", "quayregistries", "quayregistry", columns=_quay_cols)
R("ServiceMeshControlPlane", True, "maistra.io/v2", "servicemeshcontrolplanes", "servicemeshcontrolplane", "smcp", columns=_smcp_cols)
R("ServiceMeshMemberRoll", True, "maistra.io/v1", "servicemeshmemberrolls", "servicemeshmemberroll", "smmr", columns=_smmr_cols)
R("RoleBinding", True, "rbac.authorization.k8s.io/v1", "rolebindings", "rolebinding", columns=_rb_cols)
R("ServiceAccount", True, "v1", "serviceaccounts", "serviceaccount", "sa", columns=_sa_cols)
R("IngressController", True, "operator.openshift.io/v1", "ingresscontrollers", "ingresscontroller", columns=_ic_cols)

OCP_ONLY = {"Route", "ClusterVersion", "ClusterOperator", "MachineConfigPool", "MachineConfig", "ClusterServiceVersion", "Subscription",
            "InstallPlan", "CatalogSource", "OperatorGroup", "PackageManifest", "StorageCluster", "SecurityContextConstraints",
            "ManagedCluster", "MultiClusterHub", "Policy", "QuayRegistry", "ServiceMeshControlPlane", "ServiceMeshMemberRoll", "IngressController"}


def is_ocp(cluster):
    return bool(cluster) and cluster.startswith("ocp-")


def _gate(store, cluster, kind):
    if kind in OCP_ONLY and not is_ocp(cluster):
        return "no está instalado (CRD de OpenShift)"
    if kind == "QuayRegistry" and not _csv_ok(store, cluster, "quay-operator"):
        return "instala antes el operador de Quay (Subscription quay-operator)"
    return None


P.CRD_GATES.append(_gate)


# ====================================================================== siembra del clúster
def _node(name, role, idx, created, ver="4.15", ready=True):
    labels = {"kubernetes.io/hostname": name, "kubernetes.io/os": "linux", "kubernetes.io/arch": "amd64",
              "node.kubernetes.io/instance-type": "m6i.2xlarge" if role != "master" else "m6i.xlarge",
              "topology.kubernetes.io/zone": f"eu-west-1{'abc'[idx % 3]}", "node.openshift.io/os_id": "rhcos",
              f"node-role.kubernetes.io/{role}": ""}
    if role == "master":
        labels["node-role.kubernetes.io/control-plane"] = ""
    if role == "infra":
        labels["node-role.kubernetes.io/worker"] = ""
        labels["cluster.ocs.openshift.io/openshift-storage"] = ""
    mem = 16 if role == "master" else 32
    cpu = 4 if role == "master" else 8
    pool = "master" if role == "master" else ("infra" if role == "infra" else "worker")
    n = {"apiVersion": "v1", "kind": "Node",
         "metadata": meta(name, None, labels, created, {"machineconfiguration.openshift.io/currentConfig": "",
                                                        "machineconfiguration.openshift.io/desiredConfig": "",
                                                        "machineconfiguration.openshift.io/state": "Done",
                                                        "machine.openshift.io/machine": f"openshift-machine-api/{name}"}),
         "spec": {"podCIDR": f"10.128.{idx * 2}.0/23", "providerID": f"aws:///eu-west-1{'abc'[idx % 3]}/i-0{sha(name, 16)}"},
         "status": {"capacity": {"cpu": str(cpu), "memory": f"{mem * 1024 * 1024}Ki", "pods": "250", "ephemeral-storage": "125293548Ki"},
                    "allocatable": {"cpu": f"{cpu * 1000 - 500}m", "memory": f"{int(mem * 1024 * 0.85)}Mi", "pods": "250"},
                    "addresses": [{"type": "InternalIP", "address": f"10.0.{16 * (idx % 3) + 1}.{20 + idx}"}, {"type": "Hostname", "address": name}],
                    "nodeInfo": {"kubeletVersion": KUBE_VERSION[ver], "osImage": RHCOS[ver], "containerRuntimeVersion": "cri-o://1.28.6-3.rhaos4.15.git8e9ffdd.el9",
                                 "kernelVersion": "5.14.0-284.66.1.el9_2.x86_64", "architecture": "amd64", "operatingSystem": "linux"},
                    "conditions": [{"type": t, "status": "False", "reason": f"KubeletHasNo{t.replace('Pressure', '')}Pressure" if t != "PIDPressure" else "KubeletHasSufficientPID",
                                    "message": "", "lastTransitionTime": created} for t in ("MemoryPressure", "DiskPressure", "PIDPressure")] +
                                   [{"type": "Ready", "status": "True" if ready else "Unknown", "reason": "KubeletReady" if ready else "NodeStatusNeverUpdated",
                                     "message": "kubelet is posting ready status" if ready else "Kubelet never posted node status.", "lastTransitionTime": created}]},
         "x-sim": {"pool": pool, "disk": {"size_gb": 120, "images_gb": 18.2, "images_unused_gb": 6.1, "journal_gb": 1.1, "logs_gb": 1.4, "other_gb": 12.0},
                   "cpu_pct": random.randint(10, 30), "mem_pct": random.randint(30, 50)}}
    if role == "master":
        n["spec"]["taints"] = [{"key": "node-role.kubernetes.io/master", "effect": "NoSchedule"}]
    return n


COS = ["authentication", "baremetal", "cloud-controller-manager", "cloud-credential", "cluster-autoscaler", "config-operator", "console",
       "control-plane-machine-set", "csi-snapshot-controller", "dns", "etcd", "image-registry", "ingress", "insights", "kube-apiserver",
       "kube-controller-manager", "kube-scheduler", "kube-storage-version-migrator", "machine-api", "machine-approver", "machine-config",
       "marketplace", "monitoring", "network", "node-tuning", "openshift-apiserver", "openshift-controller-manager", "openshift-samples",
       "operator-lifecycle-manager", "operator-lifecycle-manager-catalog", "operator-lifecycle-manager-packageserver", "service-ca", "storage"]

PACKAGES = {
    # paquete: (catálogo, display, {canal: versión}, canal por defecto, namespace sugerido, imagen del operador)
    "openshift-gitops-operator": ("redhat-operators", "Red Hat OpenShift GitOps", {"latest": "1.12.3", "gitops-1.12": "1.12.3", "gitops-1.11": "1.11.6"}, "latest", "openshift-gitops-operator", "registry.redhat.io/openshift-gitops-1/gitops-rhel8-operator:v1.12.3"),
    "odf-operator": ("redhat-operators", "OpenShift Data Foundation", {"stable-4.15": "4.15.3"}, "stable-4.15", "openshift-storage", "registry.redhat.io/odf4/odf-rhel9-operator:v4.15.3"),
    "servicemeshoperator": ("redhat-operators", "Red Hat OpenShift Service Mesh", {"stable": "2.5.2"}, "stable", "openshift-operators", "registry.redhat.io/openshift-service-mesh/istio-rhel8-operator:2.5.2"),
    "advanced-cluster-management": ("redhat-operators", "Advanced Cluster Management for Kubernetes", {"release-2.10": "2.10.3", "release-2.9": "2.9.4"}, "release-2.10", "open-cluster-management", "registry.redhat.io/rhacm2/multiclusterhub-rhel9:v2.10.3"),
    "quay-operator": ("redhat-operators", "Red Hat Quay", {"stable-3.11": "3.11.2", "stable-3.10": "3.10.6"}, "stable-3.11", "openshift-operators", "registry.redhat.io/quay/quay-operator-rhel8:v3.11.2"),
    "web-terminal": ("redhat-operators", "Web Terminal", {"fast": "1.10.0"}, "fast", "openshift-operators", "registry.redhat.io/web-terminal/web-terminal-rhel9-operator:1.10.0"),
    "compliance-operator": ("redhat-operators", "Compliance Operator", {"stable": "1.5.0"}, "stable", "openshift-compliance", "registry.redhat.io/compliance/openshift-compliance-rhel8-operator:1.5.0"),
    "cluster-logging": ("redhat-operators", "Red Hat OpenShift Logging", {"stable-5.9": "5.9.3"}, "stable-5.9", "openshift-logging", "registry.redhat.io/openshift-logging/cluster-logging-rhel9-operator:v5.9.3"),
    "external-secrets-operator": ("community-operators", "External Secrets Operator", {"stable": "0.9.19", "alpha": "0.9.20"}, "stable", "openshift-operators", "ghcr.io/external-secrets/external-secrets:v0.9.19"),
}


def _csv_name(pkg, ver):
    return f"{pkg}.v{ver}"


def _put(store, o, cluster=OCP):
    md = o["metadata"]
    store.put(o["kind"], md["name"], o, md.get("namespace", ""), cluster)


def _obj(api, kind, name, ns=None, spec=None, status=None, created=None, labels=None, annotations=None, **extra):
    o = {"apiVersion": api, "kind": kind, "metadata": meta(name, ns, labels or {}, created, annotations or {})}
    if spec is not None:
        o["spec"] = spec
    if status is not None:
        o["status"] = status
    o.update(extra)
    return o


def _ignition(files=None, units=None):
    cfg = {"ignition": {"version": "3.4.0"}}
    if files:
        cfg["storage"] = {"files": [{"path": p, "mode": 420, "overwrite": True, "contents": {"source": "data:," + urllib.parse.quote(c_)}} for p, c_ in files.items()]}
    if units:
        cfg["systemd"] = {"units": [{"name": u, "enabled": True} for u in units]}
    return {"config": cfg}


def seed_ocp(store, username):
    random.seed(store.uid * 31337)
    created = ago_iso(86400 * 210)
    store.put("Cluster", OCP, {"provider": "ocp", "env": "prod", "version": KUBE_VERSION["4.15"], "created": created, "ocp_version": "4.15.12",
                               "api": API, "console": CONSOLE, "kubeadmin_password": _pw(store.uid), "dev_password": "Tienda-" + sha(str(store.uid), 6)})
    nss = {"default": {}, "kube-system": {}, "kube-public": {}, "openshift": {}, "openshift-apiserver": {}, "openshift-authentication": {},
           "openshift-config": {}, "openshift-console": {}, "openshift-dns": {}, "openshift-etcd": {}, "openshift-image-registry": {},
           "openshift-ingress": {}, "openshift-ingress-operator": {}, "openshift-machine-api": {}, "openshift-machine-config-operator": {},
           "openshift-marketplace": {}, "openshift-monitoring": {}, "openshift-operators": {}, "openshift-operator-lifecycle-manager": {},
           "openshift-storage": {}, "open-cluster-management": {}, "istio-system": {},
           "tienda": {"openshift.io/display-name": "Tienda (producción)", "openshift.io/requester": "kube:admin"}}
    for ns, ann in nss.items():
        store.put("Namespace", ns, {"apiVersion": "v1", "kind": "Namespace", "metadata": meta(ns, None, {"kubernetes.io/metadata.name": ns}, created, ann),
                                    "status": {"phase": "Active"}}, "", OCP)
    nodes = [(f"{INFRA_ID}-master-{i}", "master", i) for i in range(3)] + \
            [(f"{INFRA_ID}-infra-{'abc'[i]}-{sha('infra' + str(i), 5)}", "infra", i) for i in range(3)] + \
            [(f"{INFRA_ID}-worker-{'abc'[i]}-{sha('worker' + str(i), 5)}", "worker", i) for i in range(3)]
    for name, role, i in nodes:
        store.put("Node", name, _node(name, role, i, created), "", OCP)
    # nodo nuevo esperando la aprobación de sus CSRs
    newnode = f"{INFRA_ID}-worker-c-{sha('worker-new', 5)}"
    store.put("Node", newnode, _node(newnode, "worker", 5, ago_iso(900), ready=False), "", OCP)
    store.put("CertificateSigningRequest", f"csr-{sha('csr1', 5)}", _obj("certificates.k8s.io/v1", "CertificateSigningRequest", f"csr-{sha('csr1', 5)}",
              spec={"signerName": "kubernetes.io/kube-apiserver-client-kubelet", "username": "system:serviceaccount:openshift-machine-config-operator:node-bootstrapper",
                    "groups": ["system:serviceaccounts", "system:authenticated"], "usages": ["digital signature", "client auth"],
                    "request": b64e(f"-----BEGIN CERTIFICATE REQUEST-----\nCN=system:node:{newnode}\n-----END CERTIFICATE REQUEST-----\n")},
              status={}, created=ago_iso(840)) | {"x-sim": {"node": newnode, "step": "client"}}, "", OCP)
    # ClusterVersion
    cv = _obj("config.openshift.io/v1", "ClusterVersion", "version",
              spec={"channel": "stable-4.15", "clusterID": f"{sha('cid' + str(store.uid), 8)}-{sha('a', 4)}-{sha('b', 4)}-{sha('c', 4)}-{sha('d', 12)}"},
              status={"desired": {"version": "4.15.12", "image": _rel_image("4.15.12")},
                      "history": [{"state": "Completed", "version": "4.15.12", "startedTime": ago_iso(86400 * 21), "completionTime": ago_iso(86400 * 21 - 3600), "image": _rel_image("4.15.12")},
                                  {"state": "Completed", "version": "4.15.6", "startedTime": ago_iso(86400 * 80), "completionTime": ago_iso(86400 * 80 - 3500), "image": _rel_image("4.15.6")}],
                      "conditions": [{"type": "Available", "status": "True", "lastTransitionTime": ago_iso(86400 * 21), "message": "Done applying 4.15.12"},
                                     {"type": "Failing", "status": "False", "lastTransitionTime": ago_iso(86400 * 21)},
                                     {"type": "Progressing", "status": "False", "lastTransitionTime": ago_iso(86400 * 21), "message": "Cluster version is 4.15.12"},
                                     {"type": "Upgradeable", "status": "True", "lastTransitionTime": ago_iso(86400 * 21)},
                                     {"type": "RetrievedUpdates", "status": "True", "lastTransitionTime": ago_iso(86400 * 21)}]},
              created=created)
    _put(store, cv)
    for co in COS:
        _put(store, _obj("config.openshift.io/v1", "ClusterOperator", co, spec={},
                         status={"versions": [{"name": "operator", "version": "4.15.12"}],
                                 "conditions": [{"type": "Available", "status": "True", "lastTransitionTime": ago_iso(86400 * 21 - random.randint(0, 9000)), "reason": "AsExpected", "message": ""},
                                                {"type": "Progressing", "status": "False", "lastTransitionTime": ago_iso(86400 * 21 - random.randint(0, 9000)), "reason": "AsExpected", "message": ""},
                                                {"type": "Degraded", "status": "False", "lastTransitionTime": ago_iso(86400 * 21 - random.randint(0, 9000)), "reason": "AsExpected", "message": ""}]},
                         created=created))
    # MachineConfigs
    gen = {"machineconfiguration.openshift.io/generated-by-controller-version": "a3f1a4bd2e39c3e6ba93e2a0b4f0e0de5f3cd8c5"}
    for role in ("master", "worker"):
        lab = {"machineconfiguration.openshift.io/role": role}
        _put(store, _obj("machineconfiguration.openshift.io/v1", "MachineConfig", f"00-{role}", spec=_ignition({"/etc/kubernetes/kubelet-ca.crt": "-----BEGIN CERTIFICATE-----\n(ca)\n-----END CERTIFICATE-----\n"}), created=created, labels=lab, annotations=gen))
        _put(store, _obj("machineconfiguration.openshift.io/v1", "MachineConfig", f"01-{role}-container-runtime", spec=_ignition({"/etc/crio/crio.conf.d/00-default": "[crio.runtime]\nlog_level = \"info\"\npids_limit = 4096\n"}), created=created, labels=lab, annotations=gen))
        _put(store, _obj("machineconfiguration.openshift.io/v1", "MachineConfig", f"01-{role}-kubelet", spec=_ignition({"/etc/kubernetes/kubelet.conf": "kind: KubeletConfiguration\napiVersion: kubelet.config.k8s.io/v1beta1\nmaxPods: 250\nsystemReserved:\n  cpu: 500m\n  memory: 1Gi\n"}, ["kubelet.service"]), created=created, labels=lab, annotations=gen))
        _put(store, _obj("machineconfiguration.openshift.io/v1", "MachineConfig", f"99-{role}-ssh", spec={"config": {"ignition": {"version": "3.2.0"}, "passwd": {"users": [{"name": "core", "sshAuthorizedKeys": ["ssh-ed25519 AAAAC3Nz... plataforma@tienda"]}]}}}, created=created, labels=lab))
    for pool, sel in (("master", {"matchLabels": {"machineconfiguration.openshift.io/role": "master"}}),
                      ("worker", {"matchLabels": {"machineconfiguration.openshift.io/role": "worker"}}),
                      ("infra", {"matchExpressions": [{"key": "machineconfiguration.openshift.io/role", "operator": "In", "values": ["worker", "infra"]}]})):
        _put(store, _obj("machineconfiguration.openshift.io/v1", "MachineConfigPool", pool,
                         spec={"machineConfigSelector": sel, "nodeSelector": {"matchLabels": {f"node-role.kubernetes.io/{pool}": ""}}, "paused": False,
                               "maxUnavailable": 1, "configuration": {"name": ""}},
                         status={}, created=created, labels={"pools.operator.machineconfiguration.openshift.io/" + pool: ""}) | {"x-sim": {}})
    # el nodo nuevo todavía no tiene config; el resto converge con la config renderizada inicial
    _mco_render(store, initial=True)
    # SCCs
    for name, prio, ruser, priv in (("restricted-v2", None, "MustRunAsRange", False), ("restricted", None, "MustRunAsRange", False),
                                    ("nonroot-v2", None, "MustRunAsNonRoot", False), ("anyuid", 10, "RunAsAny", False),
                                    ("hostnetwork-v2", None, "MustRunAsRange", False), ("privileged", None, "RunAsAny", True)):
        _put(store, {"apiVersion": "security.openshift.io/v1", "kind": "SecurityContextConstraints", "metadata": meta(name, None, {}, created),
                     "allowPrivilegedContainer": priv, "allowedCapabilities": ["NET_BIND_SERVICE"] if name.endswith("-v2") else None, "priority": prio,
                     "runAsUser": {"type": ruser}, "seLinuxContext": {"type": "RunAsAny" if priv else "MustRunAs"}, "fsGroup": {"type": "RunAsAny" if ruser == "RunAsAny" else "MustRunAs"},
                     "supplementalGroups": {"type": "RunAsAny"}, "readOnlyRootFilesystem": False, "users": ["system:admin"] if priv else [],
                     "groups": ["system:authenticated"] if name == "restricted-v2" else (["system:cluster-admins"] if name in ("anyuid", "privileged") else []),
                     "volumes": ["*"] if priv or name == "anyuid" else ["configMap", "csi", "downwardAPI", "emptyDir", "ephemeral", "persistentVolumeClaim", "projected", "secret"]})
    # almacenamiento (ODF)
    for name, prov, default in (("ocs-storagecluster-ceph-rbd", "openshift-storage.rbd.csi.ceph.com", True),
                                ("ocs-storagecluster-cephfs", "openshift-storage.cephfs.csi.ceph.com", False),
                                ("openshift-storage.noobaa.io", "openshift-storage.noobaa.io/obc", False),
                                ("gp3-csi", "ebs.csi.aws.com", False)):
        _put(store, {"apiVersion": "storage.k8s.io/v1", "kind": "StorageClass", "metadata": meta(name, None, {}, created, {"storageclass.kubernetes.io/is-default-class": "true"} if default else {}),
                     "provisioner": prov, "reclaimPolicy": "Delete", "volumeBindingMode": "WaitForFirstConsumer" if prov.startswith("ebs") else "Immediate",
                     "allowVolumeExpansion": True, "parameters": {"clusterID": "openshift-storage"} if "ceph" in prov else {}})
    _put(store, _obj("ocs.openshift.io/v1", "StorageCluster", "ocs-storagecluster", "openshift-storage",
                     spec={"storageDeviceSets": [{"name": "ocs-deviceset-gp3-csi", "count": 1, "replica": 3, "dataPVCTemplate": {"spec": {"resources": {"requests": {"storage": "2Ti"}}, "storageClassName": "gp3-csi"}}}]},
                     status={"phase": "Ready", "version": "4.15.3", "conditions": [{"type": "Available", "status": "True"}]}, created=created))
    # OLM
    for cs, disp, pub in (("redhat-operators", "Red Hat Operators", "Red Hat"), ("certified-operators", "Certified Operators", "Red Hat"),
                          ("community-operators", "Community Operators", "Red Hat"), ("redhat-marketplace", "Red Hat Marketplace", "Red Hat")):
        _put(store, _obj("operators.coreos.com/v1alpha1", "CatalogSource", cs, "openshift-marketplace",
                         spec={"displayName": disp, "publisher": pub, "sourceType": "grpc", "image": f"registry.redhat.io/redhat/{cs}-index:v4.15", "updateStrategy": {"registryPoll": {"interval": "10m"}}},
                         status={"connectionState": {"lastObservedState": "READY"}}, created=created))
    for pkg, (cat, disp, chans, dch, _, _) in PACKAGES.items():
        _put(store, _obj("packages.operators.coreos.com/v1", "PackageManifest", pkg, "openshift-marketplace",
                         status={"catalogSource": cat, "catalogSourceDisplayName": dict(redhat_operators="Red Hat Operators").get(cat.replace("-", "_"), cat.replace("-", " ").title()),
                                 "catalogSourceNamespace": "openshift-marketplace", "packageName": pkg, "defaultChannel": dch,
                                 "channels": [{"name": ch, "currentCSV": _csv_name(pkg, v), "currentCSVDesc": {"displayName": disp, "version": v}} for ch, v in chans.items()]},
                         created=created, labels={"catalog": cat}))
    _put(store, _obj("operators.coreos.com/v1", "OperatorGroup", "global-operators", "openshift-operators", spec={}, created=created))
    for ns_, og in (("openshift-storage", "openshift-storage-operatorgroup"), ("open-cluster-management", "acm-operatorgroup")):
        _put(store, _obj("operators.coreos.com/v1", "OperatorGroup", og, ns_, spec={"targetNamespaces": [ns_]}, created=created))
    for pkg, ns_ in (("odf-operator", "openshift-storage"), ("servicemeshoperator", "openshift-operators"), ("advanced-cluster-management", "open-cluster-management")):
        cat, disp, chans, dch, _, img = PACKAGES[pkg]
        _put(store, _obj("operators.coreos.com/v1alpha1", "Subscription", pkg, ns_, spec={"channel": dch, "name": pkg, "source": cat, "sourceNamespace": "openshift-marketplace", "installPlanApproval": "Automatic"},
                         status={}, created=created))
    _olm(store, OCP)
    # ACM / Service Mesh
    _put(store, _obj("operator.open-cluster-management.io/v1", "MultiClusterHub", "multiclusterhub", "open-cluster-management", spec={"availabilityConfig": "High"},
                     status={"phase": "Running", "currentVersion": "2.10.3", "desiredVersion": "2.10.3"}, created=created))
    for mc, url in (("local-cluster", API), ("aks-prod", "https://aks-prod-dns.hcp.westeurope.azmk8s.io:443"), ("gke-prod", "https://34.76.12.90")):
        _put(store, _obj("cluster.open-cluster-management.io/v1", "ManagedCluster", mc, spec={"hubAcceptsClient": True, "managedClusterClientConfigs": [{"url": url}]},
                         status={"conditions": [{"type": "HubAcceptedManagedCluster", "status": "True"}, {"type": "ManagedClusterJoined", "status": "True"},
                                                {"type": "ManagedClusterConditionAvailable", "status": "True"}]},
                         created=created, labels={"cloud": {"local-cluster": "Amazon", "aks-prod": "Azure", "gke-prod": "Google"}[mc], "env": "prod"}))
    _put(store, _obj("policy.open-cluster-management.io/v1", "Policy", "policy-etcd-encryption", "open-cluster-management", spec={"remediationAction": "inform", "disabled": False},
                     status={"compliant": "Compliant"}, created=created))
    _put(store, _obj("policy.open-cluster-management.io/v1", "Policy", "policy-certificate-expiration", "open-cluster-management", spec={"remediationAction": "inform", "disabled": False},
                     status={"compliant": "NonCompliant", "details": [{"cluster": "gke-prod", "message": "certificado tienda-tls expira en 12 días (< 30d)"}]}, created=created))
    _put(store, _obj("maistra.io/v2", "ServiceMeshControlPlane", "basic", "istio-system", spec={"version": "v2.5", "profiles": ["default"], "tracing": {"type": "None"}},
                     status={"phase": "ComponentsReady", "readiness": {"summary": "9/9"}}, created=created))
    _put(store, _obj("maistra.io/v1", "ServiceMeshMemberRoll", "default", "istio-system", spec={"members": []}, status={"configuredMembers": []}, created=created))
    _put(store, _obj("operator.openshift.io/v1", "IngressController", "default", "openshift-ingress-operator",
                     spec={"replicas": 2, "domain": APPS, "nodePlacement": {"nodeSelector": {"matchLabels": {"node-role.kubernetes.io/infra": ""}}},
                           "defaultCertificate": {"name": "apps-wildcard-tls"}}, created=created))
    # workloads
    def put(o):
        _put(store, o)

    def wl(name, ns, replicas, ctr, extra=None, kind="Deployment", sa=None, node_sel=None):
        from ..seed import APP_PROFILES
        xs = copy.deepcopy(APP_PROFILES.get(name, {"lang": "generic", "memory_mi": 60, "idle_cpu_m": 5}))
        xs.update(extra or {})
        w = workload(kind, name, ns, replicas, [ctr], xsim=xs, created=created)
        if sa:
            w["spec"]["template"]["spec"]["serviceAccountName"] = sa
        if node_sel:
            w["spec"]["template"]["spec"]["nodeSelector"] = node_sel
        put(w)
    img = "quay.io/openshift-release-dev/ocp-v4.0-art-dev"
    wl("router-default", "openshift-ingress", 2, container("router", f"{img}:router", 1936, requests={"cpu": "100m", "memory": "256Mi"}), sa="router", node_sel={"node-role.kubernetes.io/infra": ""})
    wl("console", "openshift-console", 2, container("console", f"{img}:console", 8443, requests={"cpu": "10m", "memory": "100Mi"}))
    wl("machine-config-operator", "openshift-machine-config-operator", 1, container("machine-config-operator", f"{img}:mco", None, requests={"cpu": "20m", "memory": "50Mi"}))
    wl("metrics-server", "kube-system", 1, container("metrics-server", "registry.k8s.io/metrics-server/metrics-server:v0.7.1", 4443, requests={"cpu": "100m", "memory": "200Mi"}))
    wl("webapp", "tienda", 2, container("webapp", "registry.tienda.io/webapp:3.2.0", 8080, requests={"cpu": "50m", "memory": "64Mi"}, limits={"cpu": "200m", "memory": "128Mi"}))
    wl("catalog", "tienda", 2, container("catalog", "nginxinc/nginx-unprivileged:1.27", 8080, requests={"cpu": "50m", "memory": "64Mi"}, limits={"cpu": "200m", "memory": "128Mi"}), {"lang": "web", "memory_mi": 30})
    from ..seed import svc_obj
    for s, port, tgt in (("webapp", 8080, 8080), ("catalog", 8080, 8080)):
        o = svc_obj(s, "tienda", port, tgt, created)
        o["spec"]["clusterIP"] = f"172.30.{random.randint(0, 255)}.{random.randint(2, 254)}"
        put(o)
    put(_route("webapp", "tienda", "webapp", f"tienda.{APPS}", "edge", created=created, insecure="Redirect", port="tcp"))
    put(_route("catalog", "tienda", "catalog", f"catalog-tienda.{APPS}", None, created=created, port="tcp"))
    put(_route("console", "openshift-console", "console", f"console-openshift-console.{APPS}", "reencrypt", created=created, insecure="Redirect", port="https"))
    put(_obj("v1", "ResourceQuota", "tienda-quota", "tienda", spec={"hard": {"pods": "8", "requests.cpu": "2", "requests.memory": "2Gi", "limits.cpu": "4", "limits.memory": "4Gi"}}, created=created))
    put(_obj("v1", "LimitRange", "tienda-limits", "tienda", spec={"limits": [{"type": "Container", "default": {"cpu": "200m", "memory": "256Mi"},
                                                                            "defaultRequest": {"cpu": "50m", "memory": "128Mi"}, "max": {"memory": "1Gi"}}]}, created=created))
    for ns_, sas in (("tienda", ["default", "builder", "deployer", "pipeline"]), ("openshift-ingress", ["router", "default"]), ("default", ["default"])):
        for sa in sas:
            put({"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta(sa, ns_, {}, created), "secrets": [{"name": f"{sa}-dockercfg-{sha(sa + ns_, 5)}"}]})
    put({"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": meta("admin", "tienda", {}, created),
         "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "admin"}, "subjects": [{"kind": "User", "name": username, "apiGroup": "rbac.authorization.k8s.io"}]})
    # PVC/PV
    from ..seed import pvc_obj
    for name, ns_, size, sc in (("catalog-data", "tienda", "10Gi", "ocs-storagecluster-ceph-rbd"), ("image-registry-storage", "openshift-image-registry", "100Gi", "ocs-storagecluster-cephfs")):
        pvc = pvc_obj(name, ns_, size, created, sc)
        put(pvc)
        _bind_pv(store, OCP, pvc)
    k8s.reconcile(store, OCP)
    random.seed()


def _pw(uid):
    rnd = random.Random(uid * 977)
    alpha = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "-".join("".join(rnd.choice(alpha) for _ in range(5)) for _ in range(4))


def _rel_image(v):
    import hashlib
    return f"quay.io/openshift-release-dev/ocp-release@sha256:{hashlib.sha256(('release' + v).encode()).hexdigest()}"


def _route(name, ns, svc, host, termination=None, created=None, insecure=None, port=None, cert=None, key=None, ca=None, dest_ca=None, path=None):
    sp = {"host": host, "to": {"kind": "Service", "name": svc, "weight": 100}, "wildcardPolicy": "None"}
    if port:
        sp["port"] = {"targetPort": port}
    if path:
        sp["path"] = path
    if termination:
        tls = {"termination": termination}
        if insecure:
            tls["insecureEdgeTerminationPolicy"] = insecure
        for k, v in (("certificate", cert), ("key", key), ("caCertificate", ca), ("destinationCACertificate", dest_ca)):
            if v:
                tls[k] = v
        sp["tls"] = tls
    return {"apiVersion": "route.openshift.io/v1", "kind": "Route", "metadata": meta(name, ns, {"app": svc}, created), "spec": sp, "status": {}}


def _bind_pv(store, cluster, pvc):
    ns, name = pvc["metadata"]["namespace"], pvc["metadata"]["name"]
    vol = (pvc.get("x-sim") or {}).get("volume") or f"pvc-{sha(name + ns, 8)}-{sha(name, 4)}-{sha(ns, 4)}-{sha(cluster, 12)}"
    pvc.setdefault("x-sim", {})["volume"] = vol
    sc = pvc["spec"].get("storageClassName")
    size = pvc["spec"].get("resources", {}).get("requests", {}).get("storage", "1Gi")
    scobj = store.get("StorageClass", sc, "", cluster) if sc else None
    if not scobj:
        pvc["status"] = {"phase": "Pending"}
        store.put("PersistentVolumeClaim", name, pvc, ns, cluster)
        k8s.emit_event(store, cluster, ns, "PersistentVolumeClaim", name, "Warning", "ProvisioningFailed", f'storageclass.storage.k8s.io "{sc}" not found')
        return
    pvc["spec"]["volumeName"] = vol
    pvc["status"] = {"phase": "Bound", "capacity": {"storage": size}, "accessModes": pvc["spec"].get("accessModes", ["ReadWriteOnce"])}
    store.put("PersistentVolumeClaim", name, pvc, ns, cluster)
    store.put("PersistentVolume", vol, {"apiVersion": "v1", "kind": "PersistentVolume", "metadata": meta(vol, None, {}, pvc["metadata"].get("creationTimestamp"),
                                                                                                            {"pv.kubernetes.io/provisioned-by": scobj.get("provisioner", "")}),
                                        "spec": {"capacity": {"storage": size}, "accessModes": pvc["spec"].get("accessModes", ["ReadWriteOnce"]),
                                                 "persistentVolumeReclaimPolicy": scobj.get("reclaimPolicy", "Delete"), "storageClassName": sc,
                                                 "claimRef": {"kind": "PersistentVolumeClaim", "namespace": ns, "name": name},
                                                 "csi": {"driver": scobj.get("provisioner", ""), "volumeHandle": f"0001-0011-openshift-storage-{sha(vol, 16)}"}},
                                        "status": {"phase": "Bound"}}, "", cluster)
    k8s.emit_event(store, cluster, ns, "PersistentVolumeClaim", name, "Normal", "ProvisioningSucceeded", f"Successfully provisioned volume {vol}")


@P.world_extra
def _ensure_ocp(conn, uid, username):
    store = Store(conn, uid)
    if store.get("Cluster", OCP):
        return
    seed_ocp(store, username)
    vfs = VFS(conn, uid)
    home = f"/home/{username}"
    if not vfs.isdir(home):
        return
    cl = store.get("Cluster", OCP)
    d = f"{home}/ocp-prod"
    vfs.mkdir(f"{d}/auth", parents=True, owner=username)
    vfs.write(f"{d}/auth/kubeadmin-password", cl["kubeadmin_password"], owner=username, mode="600")
    vfs.write(f"{d}/README.md", f"""# OpenShift 4.15 - ocp-prod (IPI en AWS eu-west-1)

API:      {API}
Consola:  {CONSOLE}
Apps:     *.{APPS}

Acceso:
  oc login -u kubeadmin -p "$(cat ~/ocp-prod/auth/kubeadmin-password)" {API}
  oc login -u {username} -p {cl['dev_password']} {API}      # usuario htpasswd (admin del proyecto 'tienda')

Nodos: 3 masters (control plane), 3 infra (router, registry, ODF), workers.
Hay un worker nuevo pendiente de unirse (revisa 'oc get csr').
Certificados de ejemplo para Routes en ~/ocp-prod/certs.
""", owner=username)
    vfs.mkdir(f"{d}/certs", parents=True, owner=username)
    for f, body in (("tls.crt", _pem("CERTIFICATE", f"CN=*.{APPS}")), ("tls.key", _pem("PRIVATE KEY", "rsa2048")),
                    ("ca.crt", _pem("CERTIFICATE", "CN=Tienda Internal CA")), ("backend-ca.crt", _pem("CERTIFICATE", "CN=service-ca"))):
        vfs.write(f"{d}/certs/{f}", body, owner=username, mode="600" if f.endswith(".key") else "644")
    vfs.write(f"{d}/99-worker-chrony.yaml", """apiVersion: machineconfiguration.openshift.io/v1
kind: MachineConfig
metadata:
  name: 99-worker-chrony
  labels:
    machineconfiguration.openshift.io/role: worker
spec:
  config:
    ignition:
      version: 3.4.0
    storage:
      files:
        - path: /etc/chrony.conf
          mode: 420
          overwrite: true
          contents:
            source: data:,server%20ntp1.tienda.internal%20iburst%0Aserver%20ntp2.tienda.internal%20iburst%0Adriftfile%20%2Fvar%2Flib%2Fchrony%2Fdrift%0Amakestep%201.0%203%0Artcsync%0A
""", owner=username)
    vfs.write(f"{d}/subscription-gitops.yaml", """apiVersion: operators.coreos.com/v1alpha1
kind: Subscription
metadata:
  name: openshift-gitops-operator
  namespace: openshift-operators
spec:
  channel: latest
  installPlanApproval: Manual
  name: openshift-gitops-operator
  source: redhat-operators
  sourceNamespace: openshift-marketplace
""", owner=username)


def _pem(kind, subject):
    body = base64.b64encode((subject + " " + sha(subject, 40)).encode() * 6).decode()
    lines = [body[i:i + 64] for i in range(0, len(body), 64)]
    return f"-----BEGIN {kind}-----\n" + "\n".join(lines) + f"\n-----END {kind}-----\n"


# ====================================================================== controladores
def _csv_ok(store, cluster, pkg):
    for c_ in store.list("ClusterServiceVersion", None, cluster):
        if c_["metadata"]["name"].startswith(pkg + ".v") and c_.get("status", {}).get("phase") == "Succeeded":
            return True
    return False


def _olm(store, cluster):
    for sub in store.list("Subscription", None, cluster):
        ns, sp = sub["_ns"], sub.get("spec", {})
        st = sub.setdefault("status", {})
        pkg = PACKAGES.get(sp.get("name"))
        changed = False
        if not pkg or pkg[0] != sp.get("source"):
            msg = f'constraints not satisfiable: no operators found in package {sp.get("name")} in the catalog referenced by subscription {sub["_name"]}'
            if st.get("state") != "ResolutionFailed":
                st.update(state="ResolutionFailed", conditions=[{"type": "ResolutionFailed", "status": "True", "reason": "ConstraintsNotSatisfiable", "message": msg}])
                store.put("Subscription", sub["_name"], sub, ns, cluster)
            continue
        cat, disp, chans, dch, _, img = pkg
        ch = sp.get("channel") or dch
        if ch not in chans:
            msg = f'constraints not satisfiable: no operators found in channel {ch} of package {sp.get("name")} in the catalog referenced by subscription {sub["_name"]}'
            if st.get("state") != "ResolutionFailed":
                st.update(state="ResolutionFailed", conditions=[{"type": "ResolutionFailed", "status": "True", "reason": "ConstraintsNotSatisfiable", "message": msg}])
                store.put("Subscription", sub["_name"], sub, ns, cluster)
            continue
        csvname = _csv_name(sp["name"], chans[ch])
        ipname = st.get("installPlanRef", {}).get("name")
        if not ipname or st.get("currentCSV") != csvname:
            ipname = f"install-{short_hash([sub['_name'], ns, csvname], 5)}"
            manual = sp.get("installPlanApproval") == "Manual"
            store.put("InstallPlan", ipname, _obj("operators.coreos.com/v1alpha1", "InstallPlan", ipname, ns,
                                                  spec={"approval": "Manual" if manual else "Automatic", "approved": not manual, "clusterServiceVersionNames": [csvname], "generation": 1},
                                                  status={"phase": "RequiresApproval" if manual else "Installing"}), ns, cluster)
            st.update(installPlanRef={"name": ipname, "namespace": ns}, currentCSV=csvname, state="UpgradePending", conditions=[])
            changed = True
        ip = store.get("InstallPlan", ipname, ns, cluster)
        if ip and ip["spec"].get("approved") and ip["status"].get("phase") != "Complete":
            ip["status"]["phase"] = "Complete"
            store.put("InstallPlan", ipname, ip, ns, cluster)
            ver = chans[ch]
            csv = _obj("operators.coreos.com/v1alpha1", "ClusterServiceVersion", csvname, ns,
                       spec={"displayName": disp, "version": ver, "replaces": "", "install": {"strategy": "deployment"}}, status={"phase": "Pending"})
            store.put("ClusterServiceVersion", csvname, csv, ns, cluster)
            dname = {"advanced-cluster-management": "multiclusterhub-operator", "servicemeshoperator": "istio-operator"}.get(sp["name"]) or \
                (sp["name"] if sp["name"].endswith("operator") else sp["name"] + "-operator")
            from ..seed import APP_PROFILES  # noqa
            w = workload("Deployment", dname, ns, 1, [container("manager", img, 8443, requests={"cpu": "10m", "memory": "64Mi"})],
                         xsim={"lang": "generic", "memory_mi": 50, "idle_cpu_m": 5})
            store.put("Deployment", dname, w, ns, cluster)
            st.update(installedCSV=csvname, state="AtLatestKnown")
            changed = True
        if changed:
            store.put("Subscription", sub["_name"], sub, ns, cluster)
    # CSVs: necesitan OperatorGroup en su namespace
    for csv in store.list("ClusterServiceVersion", None, cluster):
        ns = csv["_ns"]
        ogs = store.list("OperatorGroup", ns, cluster)
        st = csv.setdefault("status", {})
        if not ogs:
            phase, reason, msg = "Failed", "NoOperatorGroup", "csv in namespace with no operatorgroups"
        elif len(ogs) > 1:
            phase, reason, msg = "Failed", "TooManyOperatorGroups", f"csv created in namespace with multiple operatorgroups, can't pick one automatically"
        else:
            phase, reason, msg = "Succeeded", "InstallSucceeded", "install strategy completed with no errors"
        if st.get("phase") != phase:
            st.update(phase=phase, reason=reason, message=msg)
            store.put("ClusterServiceVersion", csv["_name"], csv, ns, cluster)


def _mc_matches(pool, mc):
    role = (mc["metadata"].get("labels") or {}).get("machineconfiguration.openshift.io/role")
    sel = pool["spec"].get("machineConfigSelector", {})
    if "matchLabels" in sel:
        return role == sel["matchLabels"].get("machineconfiguration.openshift.io/role")
    for ex in sel.get("matchExpressions", []):
        if ex.get("operator") == "In" and role in ex.get("values", []):
            return True
    return False


def _pool_nodes(store, pool_name, nodes):
    out = []
    for n in nodes:
        labels = n["metadata"].get("labels") or {}
        if not k8s.node_ready(n) and not n["metadata"].get("annotations", {}).get("machineconfiguration.openshift.io/currentConfig"):
            continue  # nodo que aún no se ha unido (CSRs pendientes)
        if pool_name == "master" and "node-role.kubernetes.io/master" in labels:
            out.append(n)
        elif pool_name == "infra" and "node-role.kubernetes.io/infra" in labels:
            out.append(n)
        elif pool_name == "worker" and "node-role.kubernetes.io/worker" in labels and "node-role.kubernetes.io/infra" not in labels and "node-role.kubernetes.io/master" not in labels:
            out.append(n)
        elif pool_name not in ("master", "infra", "worker") and f"node-role.kubernetes.io/{pool_name}" in labels:
            out.append(n)
    return sorted(out, key=lambda n: n["metadata"]["name"])


def _mco_render(store, initial=False):
    cluster = OCP
    mcs = [m for m in store.list("MachineConfig", "", cluster) if not m["_name"].startswith("rendered-")]
    nodes = store.list("Node", "", cluster)
    for pool in store.list("MachineConfigPool", "", cluster):
        pname = pool["_name"]
        xs = pool.setdefault("x-sim", {})
        src = sorted([m for m in mcs if _mc_matches(pool, m)], key=lambda m: m["_name"])
        bad = next((m for m in src if not str(((m.get("spec") or {}).get("config") or {}).get("ignition", {}).get("version", "")).startswith("3.")), None)
        rendered = f"rendered-{pname}-{short_hash([[m['_name'], m.get('spec')] for m in src], 32)}"
        pnodes = _pool_nodes(store, pname, nodes)
        if bad:
            P.set_cond(pool, "RenderDegraded", "True", "", f'Failed to render configuration for pool {pname}: parsing Ignition config failed: unknown version. Supported spec versions: 2.2, 3.0, 3.1, 3.2, 3.3, 3.4 (MachineConfig {bad["_name"]})')
            P.set_cond(pool, "Degraded", "True", "RenderDegraded", "")
            _mcp_status(pool, pnodes)
            store.put("MachineConfigPool", pname, pool, "", cluster)
            continue
        if P.cond(pool, "RenderDegraded") == "True":
            P.set_cond(pool, "RenderDegraded", "False")
            P.set_cond(pool, "Degraded", "False")
        if xs.get("rendered") != rendered:
            merged = {"ignition": {"version": "3.4.0"}, "storage": {"files": []}, "systemd": {"units": []}, "passwd": {"users": []}}
            for m in src:
                cfg = ((m.get("spec") or {}).get("config") or {})
                for f in (cfg.get("storage") or {}).get("files", []):
                    merged["storage"]["files"] = [x for x in merged["storage"]["files"] if x["path"] != f["path"]] + [f]
                merged["systemd"]["units"] += (cfg.get("systemd") or {}).get("units", [])
                merged["passwd"]["users"] += (cfg.get("passwd") or {}).get("users", [])
            rmc = _obj("machineconfiguration.openshift.io/v1", "MachineConfig", rendered, spec={"config": merged},
                       annotations={"machineconfiguration.openshift.io/generated-by-controller-version": "a3f1a4bd2e39c3e6ba93e2a0b4f0e0de5f3cd8c5",
                                    "machineconfiguration.openshift.io/release-image-version": "4.15.12"})
            rmc["metadata"]["ownerReferences"] = [{"apiVersion": "machineconfiguration.openshift.io/v1", "kind": "MachineConfigPool", "name": pname}]
            store.put("MachineConfig", rendered, rmc, "", cluster)
            xs["rendered"] = rendered
            pool["spec"]["configuration"] = {"name": rendered, "source": [{"kind": "MachineConfig", "name": m["_name"]} for m in src]}
            if initial:
                for n in pnodes:
                    if k8s.node_ready(n):
                        ann = n["metadata"]["annotations"]
                        ann["machineconfiguration.openshift.io/currentConfig"] = rendered
                        ann["machineconfiguration.openshift.io/desiredConfig"] = rendered
                        store.put("Node", n["metadata"]["name"], n, "", cluster)
                pool.setdefault("status", {})["configuration"] = {"name": rendered}
            else:
                xs["rollout"] = {"started": now_iso(), "target": rendered}
        _mcp_status(pool, _pool_nodes(store, pname, store.list("Node", "", cluster)))
        store.put("MachineConfigPool", pname, pool, "", cluster)


def _mcp_status(pool, pnodes):
    st = pool.setdefault("status", {})
    target = pool["spec"].get("configuration", {}).get("name")
    updated = [n for n in pnodes if n["metadata"]["annotations"].get("machineconfiguration.openshift.io/currentConfig") == target]
    ready = [n for n in pnodes if k8s.node_ready(n) and not n["spec"].get("unschedulable")]
    st.update(machineCount=len(pnodes), updatedMachineCount=len(updated), readyMachineCount=len([n for n in ready if n in updated]),
              degradedMachineCount=0, unavailableMachineCount=len(pnodes) - len(ready))
    done = len(updated) == len(pnodes)
    if done:
        st["configuration"] = {"name": target}
    degraded = P.cond(pool, "RenderDegraded") == "True"
    P.set_cond(pool, "Updated", "True" if done and not degraded else "False", "", f"All nodes are updated with {target}" if done else "")
    P.set_cond(pool, "Updating", "False" if done or pool["spec"].get("paused") or degraded else "True", "",
               "" if done else f"All nodes are updating to {target}")
    if not degraded:
        P.set_cond(pool, "Degraded", "False")


def _mco_progress(store, sess=None):
    """Avanza (por tiempo) el rollout de MachineConfigs: cordon → drain → reboot → uncordon, un nodo cada vez."""
    cluster = OCP
    for pool in store.list("MachineConfigPool", "", cluster):
        xs = pool.get("x-sim") or {}
        ro = xs.get("rollout")
        if not ro:
            continue
        pnodes = _pool_nodes(store, pool["_name"], store.list("Node", "", cluster))
        target = ro["target"]
        pending = [n for n in pnodes if n["metadata"]["annotations"].get("machineconfiguration.openshift.io/currentConfig") != target and k8s.node_ready(n)]
        if pool["spec"].get("paused"):
            _mcp_status(pool, pnodes)
            store.put("MachineConfigPool", pool["_name"], pool, "", cluster)
            continue
        elapsed = seconds_since(ro.get("resumed") or ro["started"])
        done_count = elapsed // MCO_NODE_SECS
        rendered = store.get("MachineConfig", target, "", cluster)
        for i, n in enumerate(pending):
            ann = n["metadata"]["annotations"]
            ann["machineconfiguration.openshift.io/desiredConfig"] = target
            if i < done_count:
                ann["machineconfiguration.openshift.io/currentConfig"] = target
                ann["machineconfiguration.openshift.io/state"] = "Done"
                if (n.get("x-sim") or {}).get("mco_cordoned"):
                    n["spec"].pop("unschedulable", None)
                    n["x-sim"].pop("mco_cordoned", None)
                _write_node_files(store, n["metadata"]["name"], rendered)
                k8s.emit_event(store, cluster, "default", "Node", n["metadata"]["name"], "Normal", "NodeDone", f"Setting node {n['metadata']['name']}, currentConfig {target} to Done")
            elif i == done_count:
                ann["machineconfiguration.openshift.io/state"] = "Working"
                if not n["spec"].get("unschedulable"):
                    n["spec"]["unschedulable"] = True
                    n.setdefault("x-sim", {})["mco_cordoned"] = True
                    k8s.emit_event(store, cluster, "default", "Node", n["metadata"]["name"], "Normal", "Drain", f"Draining node to update config.")
            store.put("Node", n["metadata"]["name"], n, "", cluster)
        pnodes = _pool_nodes(store, pool["_name"], store.list("Node", "", cluster))
        _mcp_status(pool, pnodes)
        if P.cond(pool, "Updated") == "True":
            xs.pop("rollout", None)
        store.put("MachineConfigPool", pool["_name"], pool, "", cluster)


def _write_node_files(store, node, rendered):
    if not rendered:
        return
    vfs = VFS(store.conn, store.uid, f"node:{OCP}/{node}")
    for f in ((rendered.get("spec") or {}).get("config") or {}).get("storage", {}).get("files", []):
        src = (f.get("contents") or {}).get("source", "")
        if src.startswith("data:,"):
            content = urllib.parse.unquote(src[6:])
        elif ";base64," in src:
            content = base64.b64decode(src.split(";base64,", 1)[1]).decode(errors="replace")
        else:
            content = src
        try:
            vfs.write(f["path"], content, make_parents=True)
        except Fail:
            pass


def _upgrade_progress(store):
    cluster = OCP
    cv = store.get("ClusterVersion", "version", "", cluster)
    if not cv:
        return
    up = (cv.get("x-sim") or {}).get("upgrade")
    if not up:
        return
    target, el = up["target"], seconds_since(up["started"])
    frac = min(1.0, el / UPGRADE_SECS)
    total = 873
    minor = ".".join(target.split(".")[:2])
    hist = cv["status"]["history"]
    if frac < 1.0:
        done = int(total * frac)
        P.set_cond(cv, "Progressing", "True", "", f"Working towards {target}: {done} of {total} done ({int(frac * 100)}% complete)")
        n_cos = int(len(COS) * min(1.0, frac * 1.6))
        for i, co in enumerate(sorted(COS)):
            o = store.get("ClusterOperator", co, "", cluster)
            if not o:
                continue
            if i < n_cos and _ver_of(o) != target:
                o["status"]["versions"] = [{"name": "operator", "version": target}]
                P.set_cond(o, "Progressing", "False", "AsExpected", "")
            elif i == n_cos:
                P.set_cond(o, "Progressing", "True", "Upgrading", f"Progressing towards {target}")
            store.put("ClusterOperator", co, o, "", cluster)
    else:
        for co in COS:
            o = store.get("ClusterOperator", co, "", cluster)
            if o:
                o["status"]["versions"] = [{"name": "operator", "version": target}]
                P.set_cond(o, "Progressing", "False", "AsExpected", "")
                store.put("ClusterOperator", co, o, "", cluster)
        for n in store.list("Node", "", cluster):
            if k8s.node_ready(n):
                n["status"]["nodeInfo"]["kubeletVersion"] = KUBE_VERSION.get(minor, n["status"]["nodeInfo"]["kubeletVersion"])
                n["status"]["nodeInfo"]["osImage"] = RHCOS.get(minor, n["status"]["nodeInfo"]["osImage"])
                store.put("Node", n["_name"], n, "", cluster)
        hist[0].update(state="Completed", completionTime=now_iso())
        P.set_cond(cv, "Progressing", "False", "", f"Cluster version is {target}")
        P.set_cond(cv, "Available", "True", "", f"Done applying {target}")
        cv["x-sim"].pop("upgrade", None)
        cl = store.get("Cluster", OCP)
        cl["ocp_version"] = target
        cl["version"] = KUBE_VERSION.get(minor, cl["version"])
        store.put("Cluster", OCP, cl)
    store.put("ClusterVersion", "version", cv, "", cluster)


def _quota_enforce(store, cluster):
    from ..util import mem_to_mi, cpu_to_m
    quotas = store.list("ResourceQuota", None, cluster)
    lrs = store.list("LimitRange", None, cluster)
    if not quotas and not lrs:
        return
    by_ns = {}
    for q in quotas:
        by_ns.setdefault(q["_ns"], []).append(q)
    lr_ns = {lr["_ns"]: lr for lr in lrs}
    touched = set()
    for ns in set(by_ns) | set(lr_ns):
        pods = [p for p in store.list("Pod", ns, cluster) if p["status"].get("phase") in ("Running", "Pending") and not p["x-sim"].get("evicted")]
        # LimitRange: valores por defecto
        lr = lr_ns.get(ns)
        if lr:
            lim = next((l_ for l_ in lr["spec"].get("limits", []) if l_.get("type") == "Container"), {})
            for p in pods:
                if p["x-sim"].get("lr_applied"):
                    continue
                for ctr in p["spec"]["containers"]:
                    res = ctr.setdefault("resources", {})
                    for k, v in (lim.get("defaultRequest") or {}).items():
                        res.setdefault("requests", {}).setdefault(k, v)
                    for k, v in (lim.get("default") or {}).items():
                        res.setdefault("limits", {}).setdefault(k, v)
                p["x-sim"]["lr_applied"] = True
                store.put("Pod", p["_name"], p, ns, cluster)
        for q in by_ns.get(ns, []):
            hard = q["spec"].get("hard", {})
            pods.sort(key=lambda p: p["metadata"].get("creationTimestamp", ""))
            used = {"pods": 0, "requests.cpu": 0, "requests.memory": 0, "limits.cpu": 0, "limits.memory": 0}
            keep = []
            for p in pods:
                rc = sum(cpu_to_m(c_.get("resources", {}).get("requests", {}).get("cpu")) or 0 for c_ in p["spec"]["containers"])
                rm = sum(mem_to_mi(c_.get("resources", {}).get("requests", {}).get("memory")) or 0 for c_ in p["spec"]["containers"])
                lc = sum(cpu_to_m(c_.get("resources", {}).get("limits", {}).get("cpu")) or 0 for c_ in p["spec"]["containers"])
                lm = sum(mem_to_mi(c_.get("resources", {}).get("limits", {}).get("memory")) or 0 for c_ in p["spec"]["containers"])
                new = {"pods": used["pods"] + 1, "requests.cpu": used["requests.cpu"] + rc, "requests.memory": used["requests.memory"] + rm,
                       "limits.cpu": used["limits.cpu"] + lc, "limits.memory": used["limits.memory"] + lm}
                over = []
                for k, v in hard.items():
                    if k not in new:
                        continue
                    lim_v = int(v) if k == "pods" else (cpu_to_m(v) if "cpu" in k else mem_to_mi(v))
                    if new[k] > lim_v:
                        over.append((k, v))
                missing = [k for k in hard if k.startswith(("requests.", "limits.")) and k in new and
                           not all((c_.get("resources", {}).get(k.split(".")[0]) or {}).get(k.split(".")[1]) for c_ in p["spec"]["containers"])]
                if (over or missing) and p["x-sim"].get("workload_kind") in ("Deployment", "StatefulSet"):
                    store.delete("Pod", p["_name"], ns, cluster)
                    owner = p["x-sim"].get("workload")
                    if missing:
                        msg = f'Error creating: pods "{p["_name"]}" is forbidden: failed quota: {q["_name"]}: must specify {",".join(missing)}'
                    else:
                        k, v = over[0]
                        msg = (f'Error creating: pods "{p["_name"]}" is forbidden: exceeded quota: {q["_name"]}, requested: {k}={"1" if k == "pods" else "…"}, '
                               f'used: {k}={_fmt_q(k, used[k])}, limited: {k}={v}')
                    k8s.emit_event(store, cluster, ns, "ReplicaSet", f"{owner}-{p['x-sim'].get('hash')}", "Warning", "FailedCreate", msg)
                    touched.add((p["x-sim"].get("workload_kind"), owner, ns))
                    continue
                used = new
                keep.append(p)
            q["status"] = {"hard": dict(hard), "used": {k: _fmt_q(k, used[k]) for k in hard if k in used}}
            store.put("ResourceQuota", q["_name"], q, ns, cluster)
    for kind, name, ns in touched:
        w = store.get(kind, name, ns, cluster)
        if not w:
            continue
        pods = [p for p in k8s.owned_pods(store, cluster, ns, kind, name) if not p["x-sim"].get("evicted")]
        ready = sum(1 for p in pods if k8s.pod_is_ready(p))
        w["status"].update(replicas=len(pods), readyReplicas=ready, availableReplicas=ready, updatedReplicas=len(pods),
                           unavailableReplicas=max(0, w["spec"].get("replicas", 1) - ready))
        store.put(kind, name, w, ns, cluster)


def _fmt_q(k, v):
    if k == "pods":
        return str(int(v))
    if "cpu" in k:
        return f"{int(v)}m" if v % 1000 else str(int(v // 1000))
    return f"{int(v)}Mi" if v % 1024 else f"{int(v // 1024)}Gi"


def _routes(store, cluster):
    claimed = {}
    for r in sorted(store.list("Route", None, cluster), key=lambda r: r["metadata"].get("creationTimestamp", "")):
        host = r["spec"].get("host")
        st = r.setdefault("status", {})
        if not host:
            host = f"{r['_name']}-{r['_ns']}.{APPS}"
            r["spec"]["host"] = host
        key = (host, r["spec"].get("path", ""))
        owner = claimed.get(key)
        other_ns = next((ns_ for (h, _), (ns_, _) in claimed.items() if h == host and ns_ != r["_ns"]), None)
        if owner or other_ns:
            o_ns, o_name = owner or (other_ns, "?")
            cond_ = {"type": "Admitted", "status": "False", "reason": "HostAlreadyClaimed",
                     "message": f"route {o_name} already exposes {host} and is older (namespace {o_ns})"}
        else:
            claimed[key] = (r["_ns"], r["_name"])
            cond_ = {"type": "Admitted", "status": "True", "lastTransitionTime": r["metadata"].get("creationTimestamp")}
        new = [{"host": host, "routerName": "default", "routerCanonicalHostname": f"router-default.{APPS}", "wildcardPolicy": "None", "conditions": [cond_]}]
        if st.get("ingress") != new:
            st["ingress"] = new
            store.put("Route", r["_name"], r, r["_ns"], cluster)


def _pvcs(store, cluster):
    for pvc in store.list("PersistentVolumeClaim", None, cluster):
        if not (pvc.get("x-sim") or {}).get("volume") or pvc.get("status", {}).get("phase") == "Pending":
            _bind_pv(store, cluster, pvc)


def _csr_nodes(store):
    for c_ in store.list("CertificateSigningRequest", "", OCP):
        xs = c_.get("x-sim") or {}
        approved = any(x["type"] == "Approved" for x in c_.get("status", {}).get("conditions", []))
        if not approved or xs.get("processed"):
            continue
        xs["processed"] = True
        c_["status"]["certificate"] = b64e(_pem("CERTIFICATE", c_["spec"]["username"]))
        c_["x-sim"] = xs
        _put(store, c_)
        node = xs.get("node")
        if xs.get("step") == "client" and node:
            name = f"csr-{rand_suffix(5)}"
            store.put("CertificateSigningRequest", name, _obj("certificates.k8s.io/v1", "CertificateSigningRequest", name,
                      spec={"signerName": "kubernetes.io/kubelet-serving", "username": f"system:node:{node}", "groups": ["system:nodes", "system:authenticated"],
                            "usages": ["digital signature", "server auth"], "request": b64e(f"CN=system:node:{node}")},
                      status={}) | {"x-sim": {"node": node, "step": "serving"}}, "", OCP)
        elif xs.get("step") == "serving" and node:
            n = store.get("Node", node, "", OCP)
            if n:
                k8s.set_node_condition(n, "Ready", "True", "KubeletReady", "kubelet is posting ready status")
                n["metadata"]["creationTimestamp"] = now_iso()
                store.put("Node", node, n, "", OCP)
                k8s.emit_event(store, OCP, "default", "Node", node, "Normal", "NodeReady", f"Node {node} status is now: NodeReady")
                cv = store.get("ClusterVersion", "version", "", OCP) or {}
                pool = store.get("MachineConfigPool", "worker", "", OCP)
                if pool:
                    pool.setdefault("x-sim", {})["rollout"] = {"started": now_iso(), "target": pool["spec"]["configuration"]["name"]}
                    store.put("MachineConfigPool", "worker", pool, "", OCP)


def _acm(store, cluster):
    for mc in store.list("ManagedCluster", "", cluster):
        if P.cond(mc, "ManagedClusterJoined") is None:
            known = mc["_name"] == "local-cluster" or store.get("Cluster", mc["_name"])
            accepted = mc.get("spec", {}).get("hubAcceptsClient")
            P.set_cond(mc, "HubAcceptedManagedCluster", "True" if accepted else "False")
            P.set_cond(mc, "ManagedClusterJoined", "True" if (known and accepted) else "False", "", "" if known else "Registration agent no desplegado: aplica el import.yaml en el clúster gestionado")
            P.set_cond(mc, "ManagedClusterConditionAvailable", "True" if (known and accepted) else "Unknown")
            store.put("ManagedCluster", mc["_name"], mc, "", cluster)
    for q in store.list("QuayRegistry", None, cluster):
        if not q.get("status", {}).get("registryEndpoint"):
            q["status"] = {"registryEndpoint": f"https://{q['_name']}-quay-{q['_ns']}.{APPS}", "currentVersion": "3.11.2",
                           "conditions": [{"type": "Available", "status": "True", "reason": "HealthChecksPassing"}]}
            store.put("QuayRegistry", q["_name"], q, q["_ns"], cluster)
    for r in store.list("ServiceMeshMemberRoll", None, cluster):
        mem = [m for m in r.get("spec", {}).get("members", []) if store.get("Namespace", m, "", cluster)]
        if r.get("status", {}).get("configuredMembers") != mem:
            r["status"] = {"configuredMembers": mem}
            store.put("ServiceMeshMemberRoll", r["_name"], r, r["_ns"], cluster)
            for m in mem:
                ns = store.get("Namespace", m, "", cluster)
                ns["metadata"].setdefault("labels", {})["maistra.io/member-of"] = r["_ns"]
                store.put("Namespace", m, ns, "", cluster)


@P.controller
def ocp_controller(store, cluster):
    if not is_ocp(cluster) or not store.get("Cluster", cluster):
        return
    _routes(store, cluster)
    _pvcs(store, cluster)
    _olm(store, cluster)
    _csr_nodes(store)
    _mco_render(store)
    _mco_progress(store)
    _upgrade_progress(store)
    _acm(store, cluster)


@P.controller
def quota_controller(store, cluster):
    _quota_enforce(store, cluster)


# SCC: imágenes que necesitan root fallan con restricted-v2
_orig_diag = k8s.diagnose


def _scc_allows_root(store, cluster, ns, sa):
    who = f"system:serviceaccount:{ns}:{sa}"
    for name in ("anyuid", "privileged"):
        scc = store.get("SecurityContextConstraints", name, "", cluster) or {}
        if who in (scc.get("users") or []) or f"system:serviceaccounts:{ns}" in (scc.get("groups") or []):
            return True
    return False


def diagnose(store, cluster, wl):
    d = _orig_diag(store, cluster, wl)
    if not is_ocp(cluster) or d.get("state") != "running":
        return d
    ctr = k8s.main_container(wl)
    repo, _ = k8s.split_image(ctr.get("image", ""))
    short = repo.replace("docker.io/library/", "").replace("docker.io/", "")
    tpl = wl["spec"]["template"]["spec"]
    run_as = ((tpl.get("securityContext") or {}).get("runAsUser"))
    if short in ROOT_IMAGES and run_as in (None, 0) and not _scc_allows_root(store, cluster, wl["metadata"]["namespace"], tpl.get("serviceAccountName", "default")):
        name = ctr["name"]
        logs = {"nginx": ['nginx: [warn] the "user" directive makes sense only if the master process runs with super-user privileges, ignored in /etc/nginx/nginx.conf:2',
                          'nginx: [emerg] mkdir() "/var/cache/nginx/client_temp" failed (13: Permission denied)'],
                "httpd": ["(13)Permission denied: AH00072: make_sock: could not bind to address [::]:80", "no listening sockets available, shutting down"]}
        d.update(state="crash", ready=False, reason="CrashLoopBackOff", exit_code=1, last="Error", message=f"back-off 5m0s restarting failed container={name}")
        d["logs"] = logs.get(short, [f"{short}: Permission denied (el contenedor se ejecuta con un UID aleatorio sin privilegios por la SCC restricted-v2)"])
        d["events"] = [("Normal", "Pulled", f'Container image "{ctr["image"]}" already present on machine'), ("Normal", "Created", f"Created container {name}"),
                       ("Normal", "Started", f"Started container {name}"), ("Warning", "BackOff", "Back-off restarting failed container")]
    return d


k8s.diagnose = diagnose


# ====================================================================== oc
def _st(sess):
    return sess.state.setdefault("ocp", {})


def _store_cluster(sess):
    if not sess.store.get("Cluster", OCP):
        P.run_world_extras(sess.conn, sess.uid, sess.username)
    return sess.store.get("Cluster", OCP)


def _user(sess):
    return _st(sess).get("user")


def _require_login(sess):
    ctx = sess.context
    if is_ocp(ctx) and not _user(sess):
        raise Fail(f"error: You must be logged in to the server (Unauthorized)\n(oc login {API})")


def _is_admin(sess):
    return _user(sess) == "kube:admin"


def _deny(sess, what, ns=None):
    u = _user(sess)
    raise Fail(f'Error from server (Forbidden): {what} is forbidden: User "{u}" cannot list resource "{what.split(".")[0]}" in API group "" '
               + (f'in the namespace "{ns}"' if ns else "at the cluster scope"))


def _ctx_args(sess):
    return ["--context", sess.context] if sess.context else []


def _kubectl(sess, sub, args, stdin):
    from .kubectl import SUBS
    if sub not in SUBS:
        raise Fail(f'error: unknown command "{sub}" for "oc"')
    return SUBS[sub](sess, list(args), stdin)


def _translate(args):
    out = []
    for a in args:
        if a in ("project", "projects", "project.project.openshift.io"):
            out.append("namespaces")
        elif a.startswith(("project/", "projects/")):
            out.append("namespace/" + a.split("/", 1)[1])
        elif a in ("dc", "deploymentconfig", "deploymentconfigs"):
            out.append("deployments")
        else:
            out.append(a)
    return out


def _rbac_check(sess, args):
    """Usuario no administrador: sólo sus proyectos y nada a nivel de clúster."""
    if _is_admin(sess) or not is_ocp(sess.context):
        return
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--namespace"], "o": ["-o", "--output"], "l": ["-l", "--selector"], "context": ["--context"]},
                            bools={"A": ["-A", "--all-namespaces"]}, allow_unknown=True)
    ns = o["n"] or sess.namespace()
    allowed = _projects_of(sess)
    for p in pos:
        t = p.split("/")[0].split(",")[0]
        try:
            kind, namespaced, _, plural = k8s.resolve_kind(t)
        except Fail:
            continue
        if not namespaced and kind != "Namespace":
            _deny(sess, plural)
        if o["A"]:
            _deny(sess, plural)
        if namespaced and ns not in allowed:
            _deny(sess, plural, ns)
        break


def _projects_of(sess):
    u = _user(sess)
    out = []
    for rb in sess.store.list("RoleBinding", None, OCP):
        if any(s.get("kind") == "User" and s.get("name") == u for s in rb.get("subjects", [])):
            out.append(rb["_ns"])
    return sorted(set(out))


OC_HELP = """OpenShift Client (simulado, oc 4.15)

Basic Commands:          login, logout, whoami, new-project, project, projects, new-app, status, explain
Build and Deploy:        rollout, scale, set, expose, create route edge|passthrough|reencrypt
Application Management:  get, describe, edit, delete, label, annotate, apply, patch, logs, rsh, exec, port-forward, debug
Advanced / Admin:        adm (upgrade, top, cordon, uncordon, drain, taint, certificate, policy, must-gather, inspect, node-logs)
Otros:                   api-resources, version, extract

Ejemplos:
  oc login -u kubeadmin -p "$(cat ~/ocp-prod/auth/kubeadmin-password)" """ + API + """
  oc get nodes ; oc get co ; oc get mcp ; oc get clusterversion
  oc adm upgrade ; oc adm upgrade channel stable-4.16 ; oc adm upgrade --to=4.15.18
  oc get csr ; oc adm certificate approve <csr>
  oc create route edge tienda --service=webapp --hostname=www.tienda.example.com --cert=tls.crt --key=tls.key
  oc get sub,csv,ip -n openshift-operators ; oc get packagemanifests -n openshift-marketplace
  oc debug node/<nodo>   (después: chroot /host)
  oc adm must-gather --dest-dir=./mg
"""


@command("oc", help="CLI de OpenShift (login, projects, routes, adm upgrade, co, mcp, csr, OLM, debug node, must-gather...)",
         usage="oc login | oc get co | oc adm upgrade | oc create route edge ... | oc debug node/<n>", area=A)
def oc(sess, args, stdin):
    if not args or args[0] in ("-h", "--help", "help"):
        return OC_HELP
    if sess.host["type"] != "workstation":
        raise Fail("bash: oc: command not found (estás dentro de un nodo/pod; 'exit' para volver)", 127)
    _store_cluster(sess)
    if is_ocp(sess.context) or args[0] in ("login",):
        _ocp_tick(sess)
    sub, rest = args[0], args[1:]
    if sub in ("version", "--version"):
        cl = sess.store.get("Cluster", OCP)
        out = "Client Version: 4.15.12\nKustomize Version: v5.0.4-0.20230601165947-6ce0bf390ce3"
        if is_ocp(sess.context) and _user(sess):
            out += f"\nServer Version: {cl['ocp_version']}\nKubernetes Version: {cl['version']}"
        return out
    handler = OC_SUBS.get(sub)
    if handler:
        return handler(sess, rest, stdin)
    from .kubectl import SUBS
    if sub in SUBS:
        if is_ocp(sess.context):
            _require_login(sess)
            if sub in ("get", "describe", "delete", "edit", "patch", "label", "annotate"):
                _rbac_check(sess, rest)
        return _kubectl(sess, sub, _translate(rest), stdin)
    from ..util import close_matches
    s = close_matches(sub, list(OC_SUBS) + list(SUBS))
    raise Fail(f'error: unknown command "{sub}" for "oc"' + (f"\n\nDid you mean this?\n\t{s[0]}" if s else ""))


def _ocp_tick(sess):
    """Avanza procesos por tiempo (upgrade, rollout de MachineConfigs) al usar oc."""
    store = sess.store
    cv = store.get("ClusterVersion", "version", "", OCP) or {}
    busy = (cv.get("x-sim") or {}).get("upgrade") or any((p.get("x-sim") or {}).get("rollout") for p in store.list("MachineConfigPool", "", OCP))
    if busy:
        _mco_progress(store)
        _upgrade_progress(store)
        sess.touch(OCP)


OC_SUBS = {}


def ocsub(*names):
    def deco(fn):
        for n in names:
            OC_SUBS[n] = fn
        return fn
    return deco


# ------------------------------------------------------------------ login / identidad / proyectos
@ocsub("login")
def oc_login(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"u": ["-u", "--username"], "p": ["-p", "--password"], "token": ["--token"], "server": ["-s", "--server"],
                                          "ca": ["--certificate-authority"]}, bools={"insecure": ["--insecure-skip-tls-verify"], "web": ["-w", "--web"]}, cmd="oc login")
    cl = _store_cluster(sess)
    server = (pos[0] if pos else o["server"]) or (API if _st(sess).get("server") else None)
    if not server:
        if sess.interactive:
            server = sess.readline(f"Server [https://localhost:8443]: ").strip() or "https://localhost:8443"
        else:
            raise Fail(f"error: Missing or incomplete configuration info.  Please point to an existing, complete config file:\n\n"
                       f"  1. Via the command-line flag --server\n(pista: oc login {API})")
    norm = server.rstrip("/")
    if not norm.startswith("http"):
        norm = "https://" + norm
    if ":" not in norm.split("//", 1)[1]:
        norm += ":443"
    if norm != API:
        host = norm.split("//", 1)[1].split(":")[0]
        if host.startswith("console-openshift-console"):
            raise Fail(f"error: {server} es la URL de la consola web, no la API. Usa {API}")
        raise Fail(f'error: dial tcp: lookup {host}: no such host')
    if o["token"]:
        tok = o["token"]
        good = {_token(sess, "kube:admin"): "kube:admin", _token(sess, sess.username): sess.username}
        if tok not in good:
            raise Fail("error: The token provided is invalid or expired.")
        user = good[tok]
    else:
        u = o["u"]
        if not u:
            if not sess.interactive:
                raise Fail("error: You must obtain an API token by visiting https://oauth-openshift.apps.ocp-prod.tienda.example.com/oauth/token/request\n(o usa -u/-p)")
            u = sess.readline("Username: ").strip()
        p = o["p"] if o["p"] is not None else (sess.read_secret("Password: ") if sess.interactive else "")
        if u == "kubeadmin" and p == cl["kubeadmin_password"]:
            user = "kube:admin"
        elif u == sess.username and p == cl["dev_password"]:
            user = sess.username
        else:
            raise Fail("Login failed (401 Unauthorized)\nVerify you have provided the correct credentials.")
    st = _st(sess)
    st.update(user=user, server=API, token=_token(sess, user))
    if OCP not in sess.state["contexts"]:
        sess.state["contexts"].append(OCP)
    sess.state["current_context"] = OCP
    ns = sess.state.setdefault("ns_by_ctx", {}).get(OCP) or ("default" if user == "kube:admin" else "tienda")
    sess.state["ns_by_ctx"][OCP] = ns
    sess.save()
    from ..seed import write_kubeconfig
    write_kubeconfig(sess.wvfs(), sess.username, sess.state)
    nss = [n["_name"] for n in sess.store.list("Namespace", "", OCP)] if user == "kube:admin" else _projects_of(sess)
    out = ["WARNING: Using insecure TLS client config. Setting this option is not supported!" if o["insecure"] else None,
           "Login successful.", "",
           f"You have access to {len(nss)} projects, the list has been suppressed. You can list all projects with 'oc projects'" if len(nss) > 10
           else "You have access to the following projects and can switch between them with 'oc project <projectname>':\n\n" + "\n".join(("  * " if n == ns else "    ") + n for n in nss),
           "", f'Using project "{ns}".']
    return join([l_ for l_ in out if l_ is not None])


def _token(sess, user):
    return "sha256~" + sha(f"{sess.uid}:{user}:ocp", 43)


@ocsub("logout")
def oc_logout(sess, args, stdin):
    st = _st(sess)
    if not st.get("user"):
        raise Fail("error: You must be logged in to the server (Unauthorized)")
    u = st.pop("user")
    st.pop("token", None)
    if OCP in sess.state["contexts"]:
        sess.state["contexts"].remove(OCP)
    if sess.state.get("current_context") == OCP:
        sess.state["current_context"] = sess.state["contexts"][0] if sess.state["contexts"] else None
    sess.save()
    from ..seed import write_kubeconfig
    write_kubeconfig(sess.wvfs(), sess.username, sess.state)
    return f'Logged "{u}" out on "{API}"'


@ocsub("whoami")
def oc_whoami(sess, args, stdin):
    if "--show-server" in args:
        return API if is_ocp(sess.context) else f"https://{sess.context}.kube.local:443"
    if "--show-console" in args:
        return CONSOLE
    if "--show-context" in args:
        return f"{sess.namespace()}/api-ocp-prod-tienda-example-com:6443/{_user(sess) or ''}"
    _require_login(sess)
    if not is_ocp(sess.context):
        return f"clusterUser_{sess.context}"
    if "-t" in args or "--show-token" in args:
        return _st(sess)["token"]
    return _user(sess)


@ocsub("projects")
def oc_projects(sess, args, stdin):
    _require_login(sess)
    cur = sess.namespace()
    nss = [n["_name"] for n in sess.store.list("Namespace", "", sess.context)] if (_is_admin(sess) or not is_ocp(sess.context)) else _projects_of(sess)
    if "-q" in args:
        return join(nss)
    return join(["You have access to the following projects and can switch between them with ' project <projectname>':", ""] +
                [("  * " if n == cur else "    ") + n for n in nss] + ["", f'Using project "{cur}" on server "{API if is_ocp(sess.context) else sess.context}".'])


@ocsub("project")
def oc_project(sess, args, stdin):
    _require_login(sess)
    ctx = sess.require_context()
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        if "-q" in args:
            return sess.namespace()
        return f'Using project "{sess.namespace()}" on server "{API if is_ocp(ctx) else ctx}".'
    ns = pos[0]
    if not sess.store.get("Namespace", ns, "", ctx):
        raise Fail(f'error: A project named "{ns}" does not exist on "{API if is_ocp(ctx) else ctx}".\nYour projects are:\n' +
                   "\n".join(f"* {n}" for n in (_projects_of(sess) if is_ocp(ctx) and not _is_admin(sess) else [n["_name"] for n in sess.store.list("Namespace", "", ctx)])))
    if is_ocp(ctx) and not _is_admin(sess) and ns not in _projects_of(sess):
        raise Fail(f'error: You are not a member of project "{ns}".')
    sess.state.setdefault("ns_by_ctx", {})[ctx] = ns
    sess.save()
    return f'Now using project "{ns}" on server "{API if is_ocp(ctx) else ctx}".'


@ocsub("new-project")
def oc_new_project(sess, args, stdin):
    _require_login(sess)
    pos, o, _ = parse_flags(args, values={"display": ["--display-name"], "desc": ["--description"]}, bools={"skip": ["--skip-config-write"]}, cmd="oc new-project")
    if not pos:
        raise Fail("error: must have exactly one argument\nSee 'oc new-project -h' for help and examples")
    ctx = sess.require_context()
    sess.can_write(ctx, "create", "projectrequests")
    name = pos[0]
    if not re.fullmatch(r"[a-z0-9]([-a-z0-9]*[a-z0-9])?", name) or len(name) > 63:
        raise Fail(f'The ProjectRequest "{name}" is invalid: metadata.name: Invalid value: "{name}": a lowercase RFC 1123 label must consist of lower case alphanumeric characters or \'-\'')
    if name.startswith(("openshift-", "kube-")) or name in ("openshift", "default"):
        raise Fail(f'Error from server (Forbidden): project.project.openshift.io "{name}" is forbidden: cannot request a project starting with "openshift-"' if name.startswith("openshift") else
                   f'Error from server (Forbidden): cannot request a project with name "{name}"')
    if sess.store.get("Namespace", name, "", ctx):
        raise Fail(f'Error from server (AlreadyExists): project.project.openshift.io "{name}" already exists')
    ann = {"openshift.io/requester": _user(sess) or sess.username}
    if o["display"]:
        ann["openshift.io/display-name"] = o["display"]
    if o["desc"]:
        ann["openshift.io/description"] = o["desc"]
    sess.store.put("Namespace", name, {"apiVersion": "v1", "kind": "Namespace", "metadata": meta(name, None, {"kubernetes.io/metadata.name": name}, None, ann),
                                       "status": {"phase": "Active"}}, "", ctx)
    if is_ocp(ctx):
        u = _user(sess)
        sess.store.put("RoleBinding", "admin", {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": meta("admin", name),
                                                "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": "admin"},
                                                "subjects": [{"kind": "User", "name": u, "apiGroup": "rbac.authorization.k8s.io"}]}, name, ctx)
        for sa in ("default", "builder", "deployer"):
            sess.store.put("ServiceAccount", sa, {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta(sa, name), "secrets": [{"name": f"{sa}-dockercfg-{rand_suffix(5)}"}]}, name, ctx)
    sess.store.audit(ctx, "new-project", name)
    if not o["skip"]:
        sess.state.setdefault("ns_by_ctx", {})[ctx] = name
        sess.save()
    return join([f'Now using project "{name}" on server "{API if is_ocp(ctx) else ctx}".', "",
                 "You can add applications to this project with the 'new-app' command. For example, try:", "",
                 "    oc new-app rails-postgresql-example", "", "to build a new example application in Ruby. Or use kubectl to deploy a simple Kubernetes application:", "",
                 "    kubectl create deployment hello-node --image=registry.k8s.io/e2e-test-images/agnhost:2.43 -- /agnhost serve-hostname"])


@ocsub("status")
def oc_status(sess, args, stdin):
    _require_login(sess)
    ctx = sess.require_context()
    ns = sess.namespace()
    lines = [f"In project {ns} on server {API if is_ocp(ctx) else ctx}", ""]
    routes = sess.store.list("Route", ns, ctx) if is_ocp(ctx) else []
    for s in sess.store.list("Service", ns, ctx):
        rts = [r for r in routes if r["spec"].get("to", {}).get("name") == s["_name"]]
        for r in rts:
            scheme = "https" if r["spec"].get("tls") else "http"
            lines.append(f"{scheme}://{r['spec']['host']}" + (f" (redirects)" if (r["spec"].get("tls") or {}).get("insecureEdgeTerminationPolicy") == "Redirect" else "")
                         + f" to pod port {s['spec']['ports'][0].get('targetPort')} (svc/{s['_name']})")
        if not rts:
            lines.append(f"svc/{s['_name']} - {s['spec'].get('clusterIP')}:{s['spec']['ports'][0]['port']}")
        for d in sess.store.list("Deployment", ns, ctx):
            if k8s.labels_match(d["spec"]["template"]["metadata"].get("labels", {}), s["spec"].get("selector") or {"x": "y"}):
                st = d.get("status", {})
                lines.append(f"  deployment/{d['_name']} deploys {k8s.main_container(d)['image']}")
                lines.append(f"    deployment #{d['metadata']['annotations'].get('deployment.kubernetes.io/revision', '1')} running for {age(d['metadata']['creationTimestamp'])} - "
                             f"{st.get('readyReplicas', 0)}/{d['spec']['replicas']} pods" + (" (warning: pods failing)" if st.get("readyReplicas", 0) < d["spec"]["replicas"] else ""))
        lines.append("")
    bad = [p for p in sess.store.list("Pod", ns, ctx) if k8s.pod_display_status(p) in ("CrashLoopBackOff", "ImagePullBackOff", "Error", "CreateContainerConfigError")]
    errs = [f"pod/{p['_name']} is crash-looping" if k8s.pod_display_status(p) == "CrashLoopBackOff" else f"pod/{p['_name']}: {k8s.pod_display_status(p)}" for p in bad]
    lines.append(f"{len(errs)} error{'s' if len(errs) != 1 else ''}, 0 warnings, 0 infos identified, use 'oc status --suggest' to see details." if errs
                 else "View details with 'oc describe <resource>/<name>' or list resources with 'oc get all'.")
    if errs and "--suggest" in args:
        lines += [""] + [f"Errors:\n  {e}\n    Revisa 'oc logs {e.split()[0]}' y las SCC ('oc get pod -o yaml | grep scc')" for e in errs]
    return join(lines)


# ------------------------------------------------------------------ routes / expose / new-app
def _read_pem(sess, f, flag):
    if not f:
        return None
    p = sess.path(f)
    vfs = sess.wvfs()
    if not vfs.isfile(p):
        raise Fail(f"error: open {f}: no such file or directory")
    text = vfs.read(p)
    want = "PRIVATE KEY" if flag == "--key" else "CERTIFICATE"
    if f"-----BEGIN" not in text or want not in text:
        raise Fail(f"error: {flag} {f}: el fichero no contiene un bloque PEM {want} válido")
    return text


@ocsub("create")
def oc_create(sess, args, stdin):
    if args and args[0] == "route":
        return _create_route(sess, args[1:])
    _require_login(sess)
    return _kubectl(sess, "create", _translate(args), stdin)


def _create_route(sess, args):
    _require_login(sess)
    if not args or args[0] not in ("edge", "passthrough", "reencrypt"):
        raise Fail("error: Expose containers externally via secured routes\n\nAvailable Commands:\n  edge         Create a route that uses edge TLS termination\n"
                   "  passthrough  Create a route that uses passthrough TLS termination\n  reencrypt    Create a route that uses reencrypt TLS termination")
    term = args[0]
    values = {"service": ["--service"], "hostname": ["--hostname"], "port": ["--port"], "insecure": ["--insecure-policy"], "path": ["--path"],
              "n": ["-n", "--namespace"], "context": ["--context"], "wildcard": ["--wildcard-policy"], "o": ["-o", "--output"], "dry": ["--dry-run"]}
    if term != "passthrough":
        values.update({"cert": ["--cert"], "key": ["--key"], "ca": ["--ca-cert"]})
    if term == "reencrypt":
        values["destca"] = ["--dest-ca-cert"]
    pos, o, _ = parse_flags(args[1:], values=values, cmd="oc create route")
    ctx = sess.require_context(o["context"])
    if not is_ocp(ctx):
        raise Fail('error: the server doesn\'t have a resource type "routes" (Routes sólo existen en OpenShift; en AKS/GKE usa Ingress)')
    ns = o["n"] or sess.namespace(ctx)
    sess.can_write(ctx, "create", "routes.route.openshift.io")
    if not o["service"]:
        raise Fail("error: --service is required")
    name = pos[0] if pos else o["service"]
    if sess.store.get("Route", name, ns, ctx):
        raise Fail(f'Error from server (AlreadyExists): routes.route.openshift.io "{name}" already exists')
    svc = sess.store.get("Service", o["service"], ns, ctx)
    if not svc:
        raise Fail(f'Error from server (NotFound): services "{o["service"]}" not found')
    if o["insecure"] and o["insecure"] not in ("Allow", "Redirect", "None"):
        raise Fail(f'error: invalid insecure policy "{o["insecure"]}": must be one of Allow, Redirect, None')
    if term == "passthrough" and o["insecure"] == "Allow":
        raise Fail('The Route "%s" is invalid: spec.tls.insecureEdgeTerminationPolicy: Invalid value: "Allow": InsecureEdgeTerminationPolicy is only allowed for edge-terminated routes' % name)
    cert = _read_pem(sess, o.get("cert"), "--cert")
    key = _read_pem(sess, o.get("key"), "--key")
    if bool(cert) != bool(key):
        raise Fail(f'The Route "{name}" is invalid: spec.tls.key: Invalid value: "redacted key data": a key must be provided together with the certificate')
    ca = _read_pem(sess, o.get("ca"), "--ca-cert")
    destca = _read_pem(sess, o.get("destca"), "--dest-ca-cert")
    host = o["hostname"] or f"{name}-{ns}.{APPS}"
    port = o["port"] or (svc["spec"]["ports"][0].get("name") or str(svc["spec"]["ports"][0]["port"]))
    r = _route(name, ns, o["service"], host, term, insecure=o["insecure"], port=port, cert=cert, key=key, ca=ca, dest_ca=destca, path=o["path"])
    if o["o"] == "yaml" or o["dry"]:
        return yaml.safe_dump(k8s.render(r), sort_keys=False)
    sess.store.put("Route", name, r, ns, ctx)
    sess.store.audit(ctx, "create", f"Route/{ns}/{name}", term)
    sess.touch(ctx)
    note = ""
    if term == "edge" and not cert:
        note = "\n(sin --cert/--key: el router usa el certificado wildcard *.%s del IngressController)" % APPS
    if term == "reencrypt" and not destca:
        note = "\n(sin --dest-ca-cert: el router confía en la CA de service-ca; el Service debe servir TLS con un certificado de service-ca)"
    return f"route.route.openshift.io/{name} created{note}"


@ocsub("expose")
def oc_expose(sess, args, stdin):
    _require_login(sess)
    pos, o, _ = parse_flags(args, values={"hostname": ["--hostname"], "port": ["--port"], "name": ["--name"], "n": ["-n", "--namespace"], "path": ["--path"],
                                          "context": ["--context"], "target-port": ["--target-port"], "type": ["--type"], "l": ["-l", "--labels"], "selector": ["--selector"]},
                            allow_unknown=True, cmd="oc expose")
    ctx = sess.require_context(o["context"])
    if not pos:
        raise Fail("error: You must provide one or more resources by argument or filename.")
    t, _, n = pos[0].partition("/")
    if not n and len(pos) > 1:
        t, n = pos[0], pos[1]
    if t in ("svc", "service", "services") and is_ocp(ctx):
        ns = o["n"] or sess.namespace(ctx)
        sess.can_write(ctx, "create", "routes.route.openshift.io")
        svc = sess.store.get("Service", n, ns, ctx)
        if not svc:
            raise Fail(f'Error from server (NotFound): services "{n}" not found')
        name = o["name"] or n
        if sess.store.get("Route", name, ns, ctx):
            raise Fail(f'Error from server (AlreadyExists): routes.route.openshift.io "{name}" already exists')
        r = _route(name, ns, n, o["hostname"] or f"{name}-{ns}.{APPS}", None, port=o["port"], path=o["path"])
        sess.store.put("Route", name, r, ns, ctx)
        sess.touch(ctx)
        return f"route.route.openshift.io/{name} exposed"
    return _kubectl(sess, "expose", args, stdin)


@ocsub("new-app")
def oc_new_app(sess, args, stdin):
    _require_login(sess)
    pos, o, _ = parse_flags(args, values={"image": ["--image", "--docker-image"], "name": ["--name"], "n": ["-n", "--namespace"], "context": ["--context"]},
                            multi={"env": ["-e", "--env"]}, allow_unknown=True, cmd="oc new-app")
    image = o["image"] or (pos[0] if pos else None)
    if not image:
        raise Fail("error: You must specify one or more images, image streams, templates, or source code locations to create an application.")
    if "~" in image or image.startswith(("http", "git@")):
        raise Fail("error: (simulador) S2I/BuildConfig no soportado: usa una imagen ya construida (oc new-app --image=registry.tienda.io/webapp:3.2.0)")
    ctx = sess.require_context(o["context"])
    ns = o["n"] or sess.namespace(ctx)
    sess.can_write(ctx, "create", "deployments.apps")
    repo, tag = k8s.split_image(image)
    name = o["name"] or repo.rsplit("/", 1)[-1]
    if sess.store.get("Deployment", name, ns, ctx):
        raise Fail(f'error: deployments.apps "{name}" already exists')
    if not k8s.image_exists(sess.store, image):
        raise Fail(f'error: unable to locate any images in image streams, templates loaded in accessible projects, template files, local docker images with name "{image}"')
    port = 8080
    from .. import k8s_apply
    env = dict(e.split("=", 1) for e in o["env"] if "=" in e)
    w = workload("Deployment", name, ns, 1, [container(name, image, port, env=env)], xsim=k8s_apply.default_xsim(name))
    w["metadata"]["labels"].update({"app.kubernetes.io/component": name, "app.kubernetes.io/instance": name})
    w["metadata"]["annotations"]["openshift.io/generated-by"] = "OpenShiftNewApp"
    sess.store.put("Deployment", name, w, ns, ctx)
    from ..seed import svc_obj
    sess.store.put("Service", name, svc_obj(name, ns, port, port, now_iso()), ns, ctx)
    sess.touch(ctx)
    return join([f'--> Found container image {sha(image, 7)} (3 weeks old) for "{image}"', "",
                 f"--> Creating resources ...", f'    deployment.apps "{name}" created', f'    service "{name}" created', "--> Success",
                 f"    Application is not exposed. You can expose services to the outside world by executing one or more of the commands below:",
                 f"     'oc expose service/{name}' ", f"    Run 'oc status' to view your app."])


@ocsub("rsh")
def oc_rsh(sess, args, stdin):
    _require_login(sess)
    pos, o, rest = parse_flags(args, values={"c": ["-c", "--container"], "n": ["-n", "--namespace"], "shell": ["--shell"]}, bools={"T": ["-T"], "t": ["-t"]},
                               allow_unknown=True, cmd="oc rsh")
    if not pos:
        raise Fail("error: rsh requires a single Pod to connect to")
    kargs = ["-it", pos[0]] + (["-c", o["c"]] if o["c"] else []) + (["-n", o["n"]] if o["n"] else []) + ["--"] + (pos[1:] or ["sh"])
    return _kubectl(sess, "exec", kargs, stdin)


# ------------------------------------------------------------------ debug node + chroot
def _prepare_ocp_node(sess, node):
    vfs = VFS(sess.conn, sess.uid, f"node:{OCP}/{node['metadata']['name']}")
    if vfs.exists("/var"):
        return
    name = node["metadata"]["name"]
    for d in ["/root", "/etc", "/etc/kubernetes", "/etc/crio", "/etc/crio/crio.conf.d", "/var", "/var/log", "/var/log/pods", "/var/lib", "/var/lib/kubelet",
              "/var/lib/containers", "/tmp", "/proc", "/host", "/etc/machine-config-daemon", "/etc/systemd/system"]:
        vfs.mkdir(d, parents=True)
    ver = node["status"]["nodeInfo"]["osImage"]
    vfs.write("/etc/hostname", name + "\n")
    vfs.write("/etc/os-release", f'NAME="Red Hat Enterprise Linux CoreOS"\nVERSION="415.92.202405201956-0"\nID="rhcos"\nID_LIKE="rhel fedora"\nVERSION_ID="4.15"\nPRETTY_NAME="{ver}"\nRHEL_VERSION="9.2"\nOSTREE_VERSION="415.92.202405201956-0"\n')
    vfs.write("/etc/redhat-release", "Red Hat Enterprise Linux CoreOS release 4.15\n")
    vfs.write("/var/lib/kubelet/config.json", "{}\n")
    vfs.write("/etc/kubernetes/kubelet.conf", "kind: KubeletConfiguration\napiVersion: kubelet.config.k8s.io/v1beta1\nmaxPods: 250\nfailSwapOn: true\nevictionHard:\n  memory.available: 100Mi\n  nodefs.available: 10%\n")
    vfs.write("/var/lib/kubelet/config.yaml", "apiVersion: kubelet.config.k8s.io/v1beta1\nkind: KubeletConfiguration\nauthentication:\n  anonymous:\n    enabled: false\n  webhook:\n    enabled: true\nauthorization:\n  mode: Webhook\nreadOnlyPort: 0\nprotectKernelDefaults: true\nrotateCertificates: true\nserverTLSBootstrap: true\nfailSwapOn: true\n")
    vfs.write("/etc/crio/crio.conf.d/00-default", "[crio.runtime]\nlog_level = \"info\"\npids_limit = 4096\n")
    vfs.write("/etc/chrony.conf", "pool 2.rhel.pool.ntp.org iburst\ndriftfile /var/lib/chrony/drift\nmakestep 1.0 3\nrtcsync\n")
    vfs.write("/var/log/messages", "\n".join(f"Dec 14 0{h}:1{h}:02 {name} kubelet[2211]: I1214 kubelet_node_status.go:73] \"Successfully registered node\"" for h in range(1, 5)) + "\n")
    vfs.write("/etc/machine-config-daemon/currentconfig", node["metadata"]["annotations"].get("machineconfiguration.openshift.io/currentConfig", "") + "\n")
    pool = sess.store.get("MachineConfigPool", (node.get("x-sim") or {}).get("pool", "worker"), "", OCP)
    cur = node["metadata"]["annotations"].get("machineconfiguration.openshift.io/currentConfig")
    if cur:
        _write_node_files(sess.store, name, sess.store.get("MachineConfig", cur, "", OCP))


@ocsub("debug")
def oc_debug(sess, args, stdin):
    _require_login(sess)
    pos, o, rest = parse_flags(args, values={"n": ["-n", "--namespace"], "image": ["--image"], "context": ["--context"]},
                               bools={"q": ["-q", "--quiet"], "t": ["-t", "--tty"], "i": ["-i", "--stdin"]}, allow_unknown=True, cmd="oc debug")
    ctx = sess.require_context(o["context"])
    if pos and pos[0].startswith(("node/", "nodes/", "no/")) and is_ocp(ctx):
        if not _is_admin(sess):
            raise Fail(f'Error from server (Forbidden): nodes "{pos[0].split("/", 1)[1]}" is forbidden: User "{_user(sess)}" cannot get resource "nodes" in API group "" at the cluster scope')
        sess.can_write(ctx, "create", "pods")
        name = pos[0].split("/", 1)[1]
        node = sess.store.get("Node", name, "", ctx)
        if not node:
            raise Fail(f'Error from server (NotFound): nodes "{name}" not found')
        if not k8s.node_ready(node):
            raise Fail(f"Starting pod/{name}-debug-{rand_suffix(5)} ...\nerror: el pod de debug no puede arrancar: el nodo {name} no está Ready "
                       "(¿CSR pendientes? revisa 'oc get csr')")
        _prepare_ocp_node(sess, node)
        from .system import enter_node
        enter_node(sess, ctx, node)
        podname = f"{name.replace('.', '-')}-debug-{rand_suffix(5)}"
        head = [f"Starting pod/{podname} ...", "To use host binaries, run `chroot /host`"]
        if rest:
            cmd = rest[2:] if rest[:2] == ["chroot", "/host"] else rest
            from ..shell import Shell
            import shlex
            r = Shell(sess).capture(" ".join(shlex.quote(x) for x in cmd))
            sess.state["host_stack"].pop()
            sess.save()
            return Result(join(head) + "\n" + r.out + "\nRemoving debug pod ...\n", r.err, r.rc)
        return join(head + [f"Pod IP: {node['status']['addresses'][0]['address']}", "If you don't see a command prompt, try pressing enter.",
                            "(simulador: sh-5.1# dentro del pod de debug del nodo; 'chroot /host' y después 'exit' para salir)"])
    kargs = list(args)
    if not o["image"] and pos and pos[0].startswith("node"):
        kargs += ["--image", "registry.redhat.io/ubi9/ubi:9.4"]
    return _kubectl(sess, "debug", kargs, stdin)


if "chroot" not in COMMANDS:
    @command("chroot", help="Cambia el directorio raíz (en un pod 'oc debug node': chroot /host)", usage="chroot /host [comando]")
    def chroot(sess, args, stdin):
        h = sess.host
        if not args:
            raise Fail("chroot: missing operand\nTry 'chroot --help' for more information.")
        if h["type"] != "node" or args[0] not in ("/host", "/host/"):
            raise Fail(f"chroot: cannot change root directory to '{args[0]}': No such file or directory" if args[0] != "/" else
                       "chroot: cannot chroot to '/': Operation not permitted")
        if len(args) > 1:
            from ..shell import Shell
            import shlex
            r = Shell(sess).capture(" ".join(shlex.quote(x) for x in args[1:]))
            return Result(r.out, r.err, r.rc)
        h["chroot"] = True
        sess.save()
        return "(simulador: ahora estás en el sistema de ficheros del host; prueba 'systemctl status kubelet', 'crictl ps', 'cat /etc/chrony.conf')"


# ------------------------------------------------------------------ adm
@ocsub("adm")
def oc_adm(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return join(["Administrative Commands:", "  upgrade       Upgrade a cluster or adjust the upgrade channel", "  top           Show usage statistics of resources",
                     "  cordon/uncordon/drain/taint  Node management", "  certificate   Approve or reject certificate requests",
                     "  policy        Manage cluster authorization and security policy", "  must-gather   Launch a new instance of a pod for gathering debug information",
                     "  inspect       Collect debugging data for a given resource", "  node-logs     Display and filter node logs", "  release info  Display information about a release"])
    _require_login(sess)
    sub, rest = args[0], args[1:]
    ctx = sess.require_context()
    if sub in ("top", "cordon", "uncordon", "drain", "taint"):
        if is_ocp(ctx) and not _is_admin(sess):
            _deny(sess, "nodes")
        return _kubectl(sess, sub, rest, stdin)
    if sub in ADM:
        if is_ocp(ctx) and not _is_admin(sess) and sub not in ("policy",):
            raise Fail(f'Error from server (Forbidden): User "{_user(sess)}" cannot use "oc adm {sub}" (requiere cluster-admin)')
        if not is_ocp(ctx) and sub in ("upgrade", "must-gather", "certificate", "release"):
            raise Fail(f'error: the server doesn\'t have a resource type "clusterversions" (oc adm {sub} requiere OpenShift; contexto actual {ctx})')
        return ADM[sub](sess, rest, stdin)
    raise Fail(f'error: unknown command "{sub}" for "oc adm"')


ADM = {}


def admsub(name):
    def deco(fn):
        ADM[name] = fn
        return fn
    return deco


def _available(cv, cur):
    ch = cv["spec"].get("channel")
    vers = GRAPH.get(ch, [])
    if cur not in vers:
        # canal de la siguiente minor: sólo desde versiones con arista
        return [] if not vers else [v for v in vers if _vt(v) > _vt(cur) and v.startswith(cur.rsplit(".", 1)[0])] or []
    return [v for v in vers if _vt(v) > _vt(cur)]


def _vt(v):
    return tuple(int(x) for x in v.split("."))


def _cur_version(cv):
    return next((h["version"] for h in cv["status"]["history"] if h.get("state") == "Completed"), "4.15.12")


@admsub("upgrade")
def adm_upgrade(sess, args, stdin):
    store = sess.store
    cv = store.get("ClusterVersion", "version", "", OCP)
    cur = _cur_version(cv)
    if args and args[0] == "channel":
        if len(args) < 2:
            raise Fail("error: you must specify a channel (o --allow-explicit-channel para vaciarlo)")
        ch = args[1]
        sess.can_write(OCP, "patch", "clusterversions")
        if ch not in GRAPH and ch not in ("candidate-4.16",):
            out = f"warning: No channels known to be compatible with the current version \"{cur}\"; unable to validate \"{ch}\"."
        else:
            out = ""
        cv["spec"]["channel"] = ch
        store.put("ClusterVersion", "version", cv, "", OCP)
        return out
    pos, o, _ = parse_flags(args, values={"to": ["--to"], "to-image": ["--to-image"]}, bools={"to-latest": ["--to-latest"], "force": ["--force"],
                                                                                               "allow-explicit": ["--allow-explicit-upgrade"], "clear": ["--clear"],
                                                                                               "allow-not-recommended": ["--allow-not-recommended"], "allow-upgrade-with-warnings": ["--allow-upgrade-with-warnings"],
                                                                                               "include-not-recommended": ["--include-not-recommended"]}, cmd="oc adm upgrade")
    up = (cv.get("x-sim") or {}).get("upgrade")
    avail = _available(cv, cur)
    if o["clear"]:
        if not up:
            return "info: No update in progress"
        if seconds_since(up["started"]) > 10:
            raise Fail("error: el update ya ha empezado a aplicarse y no puede cancelarse (sólo antes de que el CVO empiece)")
        cv["x-sim"].pop("upgrade")
        cv["status"]["history"].pop(0)
        store.put("ClusterVersion", "version", cv, "", OCP)
        return "Cleared the update field, still at " + cur
    if o["to"] or o["to-latest"] or o["to-image"]:
        sess.can_write(OCP, "patch", "clusterversions")
        if up:
            raise Fail(f"error: Already upgrading, cannot upgrade to a different version until the current upgrade to {up['target']} completes (o usa --clear al principio).")
        if o["to-image"]:
            if not o["allow-explicit"]:
                raise Fail("error: The --to-image flag requires --allow-explicit-upgrade (estás saltándote la validación del grafo de updates)")
            target = next((v for vs in GRAPH.values() for v in vs if _rel_image(v) == o["to-image"]), None)
            if not target:
                raise Fail(f"error: imagen de release desconocida: {o['to-image']}")
        elif o["to-latest"]:
            if not avail:
                return f"info: Cluster is already at the latest available version {cur}"
            target = avail[-1]
        else:
            target = o["to"]
            if target == cur:
                return f"info: Cluster is already at version {cur}"
            if target not in avail:
                raise Fail(f"error: The update {target} is not one of the available updates: {', '.join(avail) or '(ninguna en el canal ' + cv['spec']['channel'] + ')'}\n"
                           f"(revisa el canal: oc adm upgrade channel <canal>)")
        if target.split(".")[1] != cur.split(".")[1]:
            blockers = []
            for pool in store.list("MachineConfigPool", "", OCP):
                if pool["spec"].get("paused"):
                    blockers.append(f"MachineConfigPool {pool['_name']} está pausado")
                if P.cond(pool, "Degraded") == "True":
                    blockers.append(f"MachineConfigPool {pool['_name']} está Degraded")
            notready = [n["_name"] for n in store.list("Node", "", OCP) if not k8s.node_ready(n)]
            if notready:
                blockers.append(f"nodos NotReady: {', '.join(notready)}")
            if blockers and not o["force"]:
                P.set_cond(cv, "Upgradeable", "False", "PoolUpdating", "; ".join(blockers))
                store.put("ClusterVersion", "version", cv, "", OCP)
                raise Fail(f"error: Upgradeable=False\n\n  Reason: ClusterOperatorsNotUpgradeable\n  Message: Cluster should not be upgraded between minor versions: {'; '.join(blockers)}\n\n"
                           "(resuelve los bloqueos; --force existe pero NO es una práctica soportada)")
        degraded = [c_["_name"] for c_ in store.list("ClusterOperator", "", OCP) if P.cond(c_, "Degraded") == "True"]
        if degraded and not o["allow-upgrade-with-warnings"] and not o["force"]:
            raise Fail(f"error: the cluster is experiencing an upgrade-blocking error: ClusterOperators degraded: {', '.join(degraded)}")
        cv.setdefault("x-sim", {})["upgrade"] = {"target": target, "started": now_iso(), "from": cur}
        cv["spec"]["desiredUpdate"] = {"version": target, "image": _rel_image(target)}
        cv["status"]["desired"] = {"version": target, "image": _rel_image(target)}
        cv["status"]["history"].insert(0, {"state": "Partial", "version": target, "startedTime": now_iso(), "completionTime": None, "image": _rel_image(target)})
        P.set_cond(cv, "Progressing", "True", "", f"Working towards {target}: 0 of 873 done (0% complete)")
        store.put("ClusterVersion", "version", cv, "", OCP)
        store.audit(OCP, "upgrade", "ClusterVersion/version", f"{cur} -> {target}")
        sess.touch(OCP)
        return f"Requested update to {target}" + ("\nwarning: --force salta las comprobaciones de seguridad del upgrade" if o["force"] else "")
    lines = []
    if up:
        prog = next((c_["message"] for c_ in cv["status"]["conditions"] if c_["type"] == "Progressing"), "")
        lines += [f"info: An upgrade is in progress. {prog}", ""]
    else:
        lines += [f"Cluster version is {cur}", ""]
    up_c = next((c_ for c_ in cv["status"]["conditions"] if c_["type"] == "Upgradeable"), None)
    if up_c and up_c["status"] == "False":
        lines += ["Upgradeable=False", "", f"  Reason: {up_c.get('reason')}", f"  Message: {up_c.get('message')}", ""]
    lines += ["Upstream is unset, so the cluster will use an appropriate default.",
              f"Channel: {cv['spec'].get('channel')} (available channels: {', '.join(sorted(GRAPH))})", ""]
    if avail and not up:
        lines += ["Recommended updates:", "", table(["  VERSION", "IMAGE"], [[f"  {v}", _rel_image(v)] for v in reversed(avail)])]
    elif not up:
        lines.append("No updates available. You may still upgrade to a specific release image with --to-image or wait for new updates to be available.")
    return join(lines)


@admsub("certificate")
def adm_certificate(sess, args, stdin):
    if not args or args[0] not in ("approve", "deny"):
        raise Fail("error: Modify certificate resources.\n\nAvailable Commands:\n  approve     Approve a certificate signing request\n  deny        Deny a certificate signing request")
    verb = args[0]
    names = [a for a in args[1:] if not a.startswith("-")] + [l_ for l_ in (stdin or "").split() if l_.startswith("csr-")]
    if not names:
        raise Fail("error: one or more CSRs must be specified as <name> or -f <filename>")
    sess.can_write(OCP, "update", "certificatesigningrequests/approval")
    out = []
    for n in names:
        n = n.split("/", 1)[-1]
        c_ = sess.store.get("CertificateSigningRequest", n, "", OCP)
        if not c_:
            raise Fail(f'Error from server (NotFound): certificatesigningrequests.certificates.k8s.io "{n}" not found')
        conds = c_.setdefault("status", {}).setdefault("conditions", [])
        if any(x["type"] in ("Approved", "Denied") for x in conds):
            out.append(f"certificatesigningrequest.certificates.k8s.io/{n} {'approved' if verb == 'approve' else 'denied'} (sin cambios: ya estaba resuelta)")
            continue
        conds.append({"type": "Approved" if verb == "approve" else "Denied", "status": "True", "reason": "KubectlApprove" if verb == "approve" else "KubectlDeny",
                      "message": "This CSR was approved by kubectl certificate approve." if verb == "approve" else "Denied", "lastUpdateTime": now_iso()})
        sess.store.put("CertificateSigningRequest", n, c_, "", OCP)
        out.append(f"certificatesigningrequest.certificates.k8s.io/{n} {'approved' if verb == 'approve' else 'denied'}")
    sess.touch(OCP)
    return join(out)


@admsub("policy")
def adm_policy(sess, args, stdin):
    if not args:
        raise Fail("error: Manage policy on the cluster\n\nAvailable Commands:\n  add-role-to-user, remove-role-from-user, add-role-to-group, add-cluster-role-to-user,\n  add-scc-to-user, remove-scc-from-user, add-scc-to-group, who-can")
    verb, rest = args[0], args[1:]
    pos, o, _ = parse_flags(rest, values={"n": ["-n", "--namespace"], "z": ["-z", "--serviceaccount"], "rolebinding-name": ["--rolebinding-name"]}, cmd="oc adm policy")
    ctx = sess.require_context()
    ns = o["n"] or sess.namespace(ctx)
    store = sess.store
    if verb == "who-can":
        if len(pos) < 2:
            raise Fail("error: you must specify two arguments: verb resource")
        users = ["kube:admin", "system:admin"] + sorted({s["name"] for rb in store.list("RoleBinding", ns, ctx) for s in rb.get("subjects", []) if s["kind"] == "User"})
        return join([f"resourceaccessreviewresponse.authorization.openshift.io/<unknown>", "", f"Namespace: {ns}", f"Verb:      {pos[0]}", f"Resource:  {pos[1]}", "",
                     "Users:  " + "\n        ".join(users), "", "Groups: system:cluster-admins\n        system:masters"])
    if verb in ("add-scc-to-user", "remove-scc-from-user", "add-scc-to-group"):
        if not _is_admin(sess):
            raise Fail(f'Error from server (Forbidden): securitycontextconstraints.security.openshift.io is forbidden: User "{_user(sess)}" cannot patch resource')
        sess.can_write(ctx, "patch", "securitycontextconstraints")
        if not pos:
            raise Fail("error: you must specify a scc")
        scc = store.get("SecurityContextConstraints", pos[0], "", ctx)
        if not scc:
            raise Fail(f'Error from server (NotFound): securitycontextconstraints.security.openshift.io "{pos[0]}" not found')
        if o["z"]:
            who = [f"system:serviceaccount:{ns}:{o['z']}"]
            disp = o["z"]
        else:
            who = pos[1:]
            disp = ", ".join(who)
        if not who:
            raise Fail("error: you must specify at least one user or service account")
        field = "groups" if verb == "add-scc-to-group" else "users"
        lst = scc.setdefault(field, []) or []
        for w in who:
            if verb.startswith("add") and w not in lst:
                lst.append(w)
            if verb.startswith("remove") and w in lst:
                lst.remove(w)
        scc[field] = lst
        store.put("SecurityContextConstraints", pos[0], scc, "", ctx)
        sess.touch(ctx)
        return f'clusterrole.rbac.authorization.k8s.io/system:openshift:scc:{pos[0]} {"added" if verb.startswith("add") else "removed"}: "{disp}"'
    if verb in ("add-role-to-user", "remove-role-from-user", "add-role-to-group", "add-cluster-role-to-user"):
        if len(pos) < 2 and not o["z"]:
            raise Fail(f"error: you must specify a role and at least one user")
        sess.can_write(ctx, "create", "rolebindings")
        if not _is_admin(sess) and ns not in _projects_of(sess):
            _deny(sess, "rolebindings", ns)
        role = pos[0]
        if o["z"]:
            subj = [{"kind": "ServiceAccount", "name": o["z"], "namespace": ns}]
        else:
            subj = [{"kind": "Group" if "group" in verb else "User", "name": u, "apiGroup": "rbac.authorization.k8s.io"} for u in pos[1:]]
        rbname = o["rolebinding-name"] or role
        rb = store.get("RoleBinding", rbname, ns, ctx) or {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": meta(rbname, ns),
                                                           "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "ClusterRole", "name": role}, "subjects": []}
        for s in subj:
            if verb.startswith("remove"):
                rb["subjects"] = [x for x in rb["subjects"] if x["name"] != s["name"]]
            elif s not in rb["subjects"]:
                rb["subjects"].append(s)
        store.put("RoleBinding", rbname, rb, ns, ctx)
        names = ", ".join(s["name"] for s in subj)
        return f'clusterrole.rbac.authorization.k8s.io/{role} {"removed" if verb.startswith("remove") else "added"}: "{names}"'
    raise Fail(f'error: unknown command "{verb}" for "oc adm policy"')


@admsub("must-gather")
def adm_must_gather(sess, args, stdin):
    pos, o, rest = parse_flags(args, values={"dest": ["--dest-dir"], "image": ["--image"], "since": ["--since"]}, allow_unknown=True, cmd="oc adm must-gather")
    store = sess.store
    dest = sess.path(o["dest"] or f"must-gather.local.{random.randint(10 ** 17, 10 ** 18)}")
    vfs = sess.wvfs()
    img = o["image"] or "quay.io/openshift-release-dev/ocp-v4.0-art-dev@sha256:" + sha("must-gather", 64)
    root = f"{dest}/" + re.sub(r"[^a-z0-9]+", "-", img.lower())[:80]
    owner = sess.username
    cv = store.get("ClusterVersion", "version", "", OCP)

    def w(rel, obj):
        vfs.write(f"{root}/{rel}", obj if isinstance(obj, str) else yaml.safe_dump(obj, sort_keys=False), owner=owner, make_parents=True)
    w("version", f"oc 4.15.12\n{_cur_version(cv)}\n")
    w("timestamp", f"{now_iso()} must-gather start\n{now_iso()} must-gather end\n")
    w("cluster-scoped-resources/config.openshift.io/clusterversions/version.yaml", k8s.render(cv))
    for kind, path in (("ClusterOperator", "config.openshift.io/clusteroperators"), ("Node", "core/nodes"),
                       ("MachineConfigPool", "machineconfiguration.openshift.io/machineconfigpools"),
                       ("CertificateSigningRequest", "certificates.k8s.io/certificatesigningrequests"),
                       ("PersistentVolume", "core/persistentvolumes"), ("StorageClass", "storage.k8s.io/storageclasses")):
        for ob in store.list(kind, "", OCP):
            w(f"cluster-scoped-resources/{path}/{ob['_name']}.yaml", k8s.render(ob))
    nss = [n["_name"] for n in store.list("Namespace", "", OCP) if n["_name"].startswith("openshift-") or n["_name"] in ("tienda", "kube-system")]
    for ns in nss:
        evs = [k8s.render(e) for e in store.list("Event", ns, OCP)]
        w(f"namespaces/{ns}/core/events.yaml", {"apiVersion": "v1", "kind": "EventList", "items": evs})
        pods = store.list("Pod", ns, OCP)
        w(f"namespaces/{ns}/core/pods.yaml", {"apiVersion": "v1", "kind": "PodList", "items": [k8s.render(p) for p in pods]})
        for p in pods:
            ctr = p["spec"]["containers"][0]["name"]
            logs = (p.get("x-sim") or {}).get("diag", {}).get("logs") or ["(sin logs)"]
            w(f"namespaces/{ns}/pods/{p['_name']}/{ctr}/{ctr}/logs/current.log", "\n".join(logs) + "\n")
    w("event-filter.html", "<html><body>(simulador) filtro de eventos</body></html>\n")
    sess.store.audit(OCP, "must-gather", dest)
    pod = f"must-gather-{rand_suffix(5)}"
    return join([f"[must-gather      ] OUT Using must-gather plug-in image: {img}",
                 "When opening a support case, bugzilla, or issue please include the following summary data along with any other requested information:",
                 f"ClusterID: {cv['spec']['clusterID']}", f"ClientVersion: 4.15.12", f"ClusterVersion: Stable at \"{_cur_version(cv)}\"",
                 "ClusterOperators:", "\tAll healthy and stable" if not any(P.cond(c_, "Degraded") == "True" for c_ in store.list("ClusterOperator", "", OCP)) else "\tAlgunos degradados",
                 "", f"[must-gather      ] OUT namespace/openshift-must-gather-{rand_suffix(5)} created",
                 f"[must-gather-{pod[-5:]}] POD gather: collecting cluster-scoped resources, {len(nss)} namespaces, pod logs",
                 f"[must-gather-{pod[-5:]}] OUT waiting for gather to complete", f"[must-gather-{pod[-5:]}] OUT downloading gather output",
                 f"[must-gather      ] OUT namespace/openshift-must-gather-{rand_suffix(5)} deleted", "", "Reprinting Cluster State:",
                 f"When opening a support case... Output in: {dest}", f"(comprime y adjunta: tar czf must-gather.tar.gz -C {posixpath.dirname(dest)} {posixpath.basename(dest)})"])


@admsub("inspect")
def adm_inspect(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"dest": ["--dest-dir"], "n": ["-n", "--namespace"]}, bools={"all": ["--all-namespaces", "-A"]}, cmd="oc adm inspect")
    if not pos:
        raise Fail("error: one or more resources must be specified as <resource> <name> or <resource>/<name>")
    ctx = sess.require_context()
    dest = sess.path(o["dest"] or f"inspect.local.{random.randint(10 ** 17, 10 ** 18)}")
    vfs = sess.wvfs()
    out = []
    for p in pos:
        t, _, name = p.partition("/")
        kind, namespaced, api, plural = k8s.resolve_kind(t)
        if kind == "Namespace":
            for k in ("Pod", "Deployment", "Service", "Event", "ConfigMap", "Route", "ResourceQuota", "PersistentVolumeClaim"):
                for ob in sess.store.list(k, name, ctx):
                    vfs.write(f"{dest}/namespaces/{name}/{k.lower()}s/{ob['_name']}.yaml", yaml.safe_dump(k8s.render(ob), sort_keys=False), owner=sess.username, make_parents=True)
            out.append(f"Gathering data for ns/{name}...")
        else:
            ob = sess.store.get(kind, name, (o["n"] or sess.namespace(ctx)) if namespaced else "", ctx)
            if not ob:
                raise Fail(f'Error from server (NotFound): {plural} "{name}" not found')
            vfs.write(f"{dest}/cluster-scoped-resources/{api.split('/')[0]}/{plural}/{name}.yaml", yaml.safe_dump(k8s.render(ob), sort_keys=False), owner=sess.username, make_parents=True)
            out.append(f"Gathering data for {plural}/{name}...")
    out.append(f"Wrote inspect data to {dest}.")
    return join(out)


@admsub("node-logs")
def adm_node_logs(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"u": ["-u", "--unit"], "tail": ["--tail"], "role": ["--role"]}, cmd="oc adm node-logs")
    nodes = sess.store.list("Node", "", OCP)
    if o["role"]:
        nodes = [n for n in nodes if f"node-role.kubernetes.io/{o['role']}" in (n["metadata"].get("labels") or {})]
    elif pos:
        nodes = [n for n in nodes if n["_name"] in pos]
        if not nodes:
            raise Fail(f'Error from server (NotFound): nodes "{pos[0]}" not found')
    else:
        raise Fail("error: either --role or one or more node names must be specified")
    unit = o["u"] or "kubelet"
    lines = []
    for n in nodes:
        ready = k8s.node_ready(n)
        for i in range(int(o["tail"] or 3)):
            msg = ('E1214 kubelet.go:2873] "Error getting node" err="node \\"%s\\" not found" (certificado de cliente pendiente de aprobación: revisa oc get csr)' % n["_name"]) \
                if not ready and unit == "kubelet" else ('I1214 kubelet_node_status.go:497] "Fast updating node status as it just became ready"' if unit == "kubelet" else f"{unit}: running")
            lines.append(f"{n['_name']} Dec 14 10:0{i}:1{i} {n['_name']} {unit}[2211]: {msg}")
    return join(lines)


@admsub("release")
def adm_release(sess, args, stdin):
    if not args or args[0] != "info":
        raise Fail("error: usage: oc adm release info [VERSION|IMAGE]")
    cv = sess.store.get("ClusterVersion", "version", "", OCP)
    v = args[1] if len(args) > 1 else _cur_version(cv)
    minor = ".".join(v.split(".")[:2])
    return join([f"Name:           {v}", f"Digest:         sha256:{sha('release' + v, 64)}", f"Created:        2024-06-01T10:00:00Z", "OS/Arch:        linux/amd64",
                 f"Manifests:      732", "", f"Pull From: {_rel_image(v)}", "", "Release Metadata:", f"  Version:  {v}", f"  Upgrades: {', '.join(x for vs in GRAPH.values() for x in vs if _vt(x) < _vt(v))[:80]}",
                 "", "Component Versions:", f"  kubernetes {KUBE_VERSION.get(minor, '1.28.9')[1:].split('+')[0]}", f"  machine-os {RHCOS.get(minor, RHCOS['4.15']).split()[5]} {RHCOS.get(minor, '').split(' (')[0]}"])


@ocsub("extract")
def oc_extract(sess, args, stdin):
    _require_login(sess)
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--namespace"], "to": ["--to"], "keys": ["--keys"]}, bools={"confirm": ["--confirm"]}, cmd="oc extract")
    if not pos:
        raise Fail("error: you must specify a secret or configmap (secret/NAME)")
    ctx = sess.require_context()
    ns = o["n"] or sess.namespace(ctx)
    t, _, name = pos[0].partition("/")
    kind = k8s.resolve_kind(t)[0]
    ob = sess.store.get(kind, name, ns, ctx)
    if not ob:
        raise Fail(f'Error from server (NotFound): {kind.lower()}s "{name}" not found')
    data = ob.get("data") or {}
    keys = o["keys"].split(",") if o["keys"] else list(data)
    from ..util import b64d
    vals = {k: (b64d(data[k]) if kind == "Secret" else data[k]) for k in keys if k in data}
    if o["to"] == "-":
        return join(f"# {k}\n{v}" for k, v in vals.items())
    d = sess.path(o["to"] or ".")
    vfs = sess.wvfs()
    out = []
    for k, v in vals.items():
        p = f"{d}/{k}"
        if vfs.exists(p) and not o["confirm"]:
            raise Fail(f"error: {p}: file exists, pass --confirm to overwrite")
        vfs.write(p, v, owner=sess.username)
        out.append(p)
    return join(out)
