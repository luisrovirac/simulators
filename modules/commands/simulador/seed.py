"""Crea el 'mundo' inicial de un usuario: 6 clústeres (AKS/GKE x dev/pre/prod), datastores,
observabilidad, registry, nube, repos git y overlays Kustomize; además (revisión 2 del mundo) la cuenta AWS:
clústeres EKS (eks-dev/pre/prod en eu-west-1 y el runtime de Apigee Hybrid en otras 7 regiones) y el resto de
recursos AWS (VPC, IAM, Route 53, ACM, RDS, S3...). Los mundos antiguos se migran de forma perezosa (migrate_world)."""
import copy
import random
import secrets
import sqlite3

from . import k8s, k8s_apply, kustomize, seed_files
from .db import Store, save_state
from .k8s import meta, container, workload
from .util import ago_iso, b64e, now_iso, sha
from .vfs import VFS

CLUSTERS = [f"{p}-{e}" for p in ("aks", "gke") for e in ("dev", "pre", "prod")]
ENV_HOST = {"dev": "dev.tienda.example.com", "pre": "pre.tienda.example.com", "prod": "tienda.example.com"}
RPS = {"php-api": {"dev": 5, "pre": 30, "prod": 300}, "webapp": {"dev": 5, "pre": 20, "prod": 220},
       "go-orders": {"dev": 3, "pre": 15, "prod": 140}, "go-payments": {"dev": 2, "pre": 10, "prod": 60}}

APP_PROFILES = {
    "php-api": {"lang": "php", "memory_mi": 210, "idle_cpu_m": 20, "capacity_rps": 150, "cpu_at_capacity_m": 800,
                "base_latency": 0.12, "required_env": ["DB_HOST", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD", "REDIS_HOST"],
                "depends": [{"ns": "data", "svc": "mysql"}, {"ns": "data", "svc": "redis"}]},
    "webapp": {"lang": "web", "memory_mi": 40, "idle_cpu_m": 3, "capacity_rps": 2000, "cpu_at_capacity_m": 150, "base_latency": 0.02},
    "go-orders": {"lang": "go", "memory_mi": 90, "idle_cpu_m": 8, "capacity_rps": 400, "cpu_at_capacity_m": 350,
                  "base_latency": 0.03, "required_env": ["AMQP_URL", "MONGO_URI"],
                  "depends": [{"ns": "data", "svc": "rabbitmq"}, {"ns": "data", "svc": "mongodb"}]},
    "go-payments": {"lang": "go", "memory_mi": 110, "idle_cpu_m": 8, "capacity_rps": 300, "cpu_at_capacity_m": 300,
                    "base_latency": 0.05, "required_env": ["AMQP_URL", "PAYMENT_PROVIDER_KEY"],
                    "depends": [{"ns": "data", "svc": "rabbitmq"}]},
    "mysql": {"lang": "mysql", "memory_mi": 700, "idle_cpu_m": 60},
    "redis": {"lang": "redis", "memory_mi": 120, "idle_cpu_m": 10},
    "rabbitmq": {"lang": "rabbitmq", "memory_mi": 320, "idle_cpu_m": 40},
    "mongodb": {"lang": "mongo", "memory_mi": 600, "idle_cpu_m": 30},
    "grafana": {"lang": "grafana", "memory_mi": 150, "idle_cpu_m": 10},
    "prometheus": {"lang": "generic", "memory_mi": 900, "idle_cpu_m": 120},
    "loki": {"lang": "generic", "memory_mi": 300, "idle_cpu_m": 30},
    "alertmanager": {"lang": "generic", "memory_mi": 40, "idle_cpu_m": 3},
    "coredns": {"lang": "generic", "memory_mi": 30, "idle_cpu_m": 5},
    "metrics-server": {"lang": "generic", "memory_mi": 40, "idle_cpu_m": 5},
}

REGISTRY = {
    "registry.tienda.io/php-api": ["1.7.9", "1.8.0", "1.8.1", "1.8.2", "1.9.0", "1.9.1"],
    "registry.tienda.io/webapp": ["3.1.4", "3.2.0"],
    "registry.tienda.io/go-orders": ["2.2.0", "2.3.0", "2.3.1"],
    "registry.tienda.io/go-payments": ["2.3.4", "2.3.5"],
}

K8S_VERSION = {"aks": "v1.29.4", "gke": "v1.29.6-gke.1038000", "eks": "v1.29.3-eks-ae9a62a"}

# ------------------------------------------------------------------ AWS / EKS
WORLD_REV = 2
AWS_NONPROD, AWS_PROD = "111122223333", "444455556666"
AWS_ACCOUNTS = {AWS_NONPROD: "tienda-nonprod", AWS_PROD: "tienda-prod"}
# nombre: (cuenta, región, versión de Kubernetes, nodos). eks-prod + 7 regiones = Apigee Hybrid en 8 regiones.
EKS_CLUSTERS = {
    "eks-dev": (AWS_NONPROD, "eu-west-1", "1.29", 2),
    "eks-pre": (AWS_NONPROD, "eu-west-1", "1.29", 3),
    "eks-prod": (AWS_PROD, "eu-west-1", "1.29", 4),
    "eks-prod-euc1": (AWS_PROD, "eu-central-1", "1.29", 3),
    "eks-prod-euw3": (AWS_PROD, "eu-west-3", "1.29", 3),
    "eks-prod-use1": (AWS_PROD, "us-east-1", "1.29", 3),
    "eks-prod-usw2": (AWS_PROD, "us-west-2", "1.29", 3),
    "eks-prod-apse1": (AWS_PROD, "ap-southeast-1", "1.29", 3),
    "eks-prod-apne1": (AWS_PROD, "ap-northeast-1", "1.28", 3),
    "eks-prod-sae1": (AWS_PROD, "sa-east-1", "1.28", 3),
}
EKS_KUBELET = {"1.27": "v1.27.15-eks-ae9a62a", "1.28": "v1.28.8-eks-ae9a62a", "1.29": "v1.29.3-eks-ae9a62a",
               "1.30": "v1.30.2-eks-1552ad0", "1.31": "v1.31.0-eks-a737599"}
ALL_CLUSTERS = CLUSTERS + list(EKS_CLUSTERS)


def eks_octet(cluster):
    names = list(EKS_CLUSTERS)
    return 20 + names.index(cluster) if cluster in names else 60 + int(sha(cluster, 2), 16) % 60


def eks_node_name(cluster, idx, region=None):
    region = region or EKS_CLUSTERS.get(cluster, (None, "eu-west-1"))[1]
    a = (16, 48, 80)[idx % 3] + idx // 3
    b = int(sha(cluster + "n" + str(idx), 4), 16) % 250 + 4
    dom = "ec2.internal" if region == "us-east-1" else f"{region}.compute.internal"
    return f"ip-10-{eks_octet(cluster)}-{a}-{b}.{dom}"


def pw(n=16):
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(n))


def secret_obj(name, ns, data, created):
    return {"apiVersion": "v1", "kind": "Secret", "metadata": meta(name, ns, {}, created), "type": "Opaque",
            "data": {k: b64e(v) for k, v in data.items()}}


def cm_obj(name, ns, data, created, labels=None):
    return {"apiVersion": "v1", "kind": "ConfigMap", "metadata": meta(name, ns, labels or {}, created), "data": data}


def svc_obj(name, ns, port, target, created, typ="ClusterIP", selector=None):
    o = {"apiVersion": "v1", "kind": "Service", "metadata": meta(name, ns, {"app": name}, created),
         "spec": {"type": typ, "selector": selector or {"app": name},
                  "ports": [{"name": "tcp", "port": port, "targetPort": target, "protocol": "TCP"}],
                  "clusterIP": f"10.0.{random.randint(0, 255)}.{random.randint(2, 254)}"}}
    if typ == "LoadBalancer":
        o["status"] = {"loadBalancer": {"ingress": [{"ip": f"20.{random.randint(10, 250)}.{random.randint(0, 255)}.{random.randint(1, 254)}"}]}}
    return o


def ingress_obj(name, ns, host, svc, port, created, cls="nginx"):
    return {"apiVersion": "networking.k8s.io/v1", "kind": "Ingress", "metadata": meta(name, ns, {"app": svc}, created,
            {"cert-manager.io/cluster-issuer": "letsencrypt"}),
            "spec": {"ingressClassName": cls, "tls": [{"hosts": [host], "secretName": f"{name}-tls"}],
                     "rules": [{"host": host, "http": {"paths": [{"path": "/", "pathType": "Prefix",
                                                                  "backend": {"service": {"name": svc, "port": {"number": port}}}}]}}]},
            "status": {"loadBalancer": {"ingress": [{"ip": f"20.{random.randint(10, 250)}.{random.randint(0, 255)}.{random.randint(1, 254)}"}]}}}


def pvc_obj(name, ns, size, created, sc):
    return {"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": meta(name, ns, {}, created),
            "spec": {"accessModes": ["ReadWriteOnce"], "resources": {"requests": {"storage": size}}, "storageClassName": sc},
            "status": {"phase": "Bound", "capacity": {"storage": size}},
            "x-sim": {"volume": f"pvc-{sha(name + ns + created, 8)}-{sha(name, 4)}-{sha(ns, 4)}"}}


def node_obj(cluster, name, idx, created, mem_gi, cpu, version=None, region=None, nodegroup="ng-default", itype="m6i.xlarge"):
    prov = k8s.cluster_provider(cluster)
    if prov == "eks":
        return _eks_node_obj(cluster, name, idx, created, mem_gi, cpu, version, region, nodegroup, itype)
    alloc = int(mem_gi * 1024 * 0.8)
    labels = {"kubernetes.io/hostname": name, "kubernetes.io/os": "linux", "node.kubernetes.io/instance-type":
              "Standard_D4s_v5" if prov == "aks" else "e2-standard-4",
              "topology.kubernetes.io/zone": (f"westeurope-{idx % 3 + 1}" if prov == "aks" else f"europe-west1-{'bcd'[idx % 3]}")}
    if prov == "aks":
        labels["agentpool"] = "nodepool1"
        labels["kubernetes.azure.com/mode"] = "system"
    else:
        labels["cloud.google.com/gke-nodepool"] = "default-pool"
    return {"apiVersion": "v1", "kind": "Node", "metadata": meta(name, None, labels, created),
            "spec": {"podCIDR": f"10.244.{idx}.0/24"},
            "status": {"capacity": {"cpu": str(cpu), "memory": f"{mem_gi * 1024 * 1024}Ki", "pods": "110", "ephemeral-storage": "128Gi"},
                       "allocatable": {"cpu": f"{cpu * 1000 - 140}m", "memory": f"{alloc}Mi", "pods": "110"},
                       "addresses": [{"type": "InternalIP", "address": f"10.224.0.{4 + idx}"}, {"type": "Hostname", "address": name}],
                       "nodeInfo": {"kubeletVersion": K8S_VERSION[prov], "osImage": "Ubuntu 22.04.4 LTS" if prov == "aks" else "Container-Optimized OS from Google",
                                    "containerRuntimeVersion": "containerd://1.7.15", "kernelVersion": "5.15.0-1061-azure" if prov == "aks" else "6.1.75+",
                                    "architecture": "amd64", "operatingSystem": "linux"},
                       "conditions": [{"type": t, "status": "False", "reason": f"KubeletHas{'No' if t != 'PIDPressure' else 'Sufficient'}{t.replace('Pressure', '')}Pressure" if t != "Ready" else "",
                                       "message": "", "lastTransitionTime": created}
                                      for t in ("MemoryPressure", "DiskPressure", "PIDPressure")] +
                                     [{"type": "Ready", "status": "True", "reason": "KubeletReady", "message": "kubelet is posting ready status",
                                       "lastTransitionTime": created}]},
            "x-sim": {"disk": {"size_gb": 128, "images_gb": 21.4, "images_unused_gb": 9.8, "journal_gb": 1.6, "logs_gb": 2.1, "other_gb": 14.0},
                      "cpu_pct": random.randint(12, 35), "mem_pct": random.randint(30, 55)}}


def _eks_node_obj(cluster, name, idx, created, mem_gi, cpu, version, region, nodegroup, itype):
    acct, reg, ver, _ = EKS_CLUSTERS.get(cluster, (AWS_NONPROD, "eu-west-1", "1.29", 2))
    region, version = region or reg, version or ver
    alloc = int(mem_gi * 1024 * 0.8)
    ip = name.split(".")[0][3:].replace("-", ".")
    labels = {"kubernetes.io/hostname": name, "kubernetes.io/os": "linux", "kubernetes.io/arch": "amd64",
              "node.kubernetes.io/instance-type": itype, "topology.kubernetes.io/region": region,
              "topology.kubernetes.io/zone": f"{region}{'abc'[idx % 3]}", "eks.amazonaws.com/nodegroup": nodegroup,
              "eks.amazonaws.com/capacityType": "ON_DEMAND", "eks.amazonaws.com/nodegroup-image": f"ami-0{sha(cluster + version, 16)}"}
    o = node_obj("aks-x", name, idx, created, mem_gi, cpu)  # base común
    o["metadata"]["labels"] = labels
    o["spec"] = {"providerID": f"aws:///{region}{'abc'[idx % 3]}/i-0{sha(name, 16)}"}
    st = o["status"]
    st["allocatable"]["memory"] = f"{alloc}Mi"
    st["allocatable"]["pods"] = "58"
    st["capacity"]["pods"] = "58"
    st["addresses"] = [{"type": "InternalIP", "address": ip}, {"type": "InternalDNS", "address": name}, {"type": "Hostname", "address": name}]
    st["nodeInfo"].update(kubeletVersion=EKS_KUBELET.get(version, f"v{version}.0-eks"), osImage="Amazon Linux 2023.5.20240701",
                          kernelVersion="6.1.96-102.177.amzn2023.x86_64", containerRuntimeVersion="containerd://1.7.11")
    o["x-sim"]["nodegroup"] = nodegroup
    return o


# ---------------------------------------------------------------------------------------------
def seed_world(conn, user):
    uid, username = user["id"], user["username"]
    store = Store(conn, uid)
    vfs = VFS(conn, uid)
    random.seed(uid * 7919)
    conn.execute("BEGIN")
    try:
        _seed_registry(store)
        _seed_cloud(store)
        _seed_vfs(store, vfs, username)
        creds = {}
        for cluster in CLUSTERS:
            creds[cluster] = _seed_cluster(store, vfs, cluster, username)
        for cluster in CLUSTERS:
            k8s.reconcile(store, cluster)
        seed_aws(store, vfs, username, uid)
        state = {
            "contexts": ["aks-dev", "gke-dev"], "current_context": "aks-dev",
            "ns_by_ctx": {}, "cwd": f"/home/{username}", "env": {}, "aliases": {},
            "host_stack": [], "port_forwards": [], "docker_logins": [], "next_job": 1,
            "az": {"logged_in": False, "subscription": "tienda-sub-001"},
            "gcloud": {"logged_in": False, "project": None, "account": None},
            "aws": {"sso": {}},
            "active_incident": None, "last_rc": 0, "crontab": "", "world_rev": WORLD_REV,
        }
        save_state(conn, uid, state)
        write_kubeconfig(vfs, username, state)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    random.seed()


def write_kubeconfig(vfs, username, state):
    home = f"/home/{username}"
    if not vfs.isdir(f"{home}/.kube"):
        vfs.mkdir(f"{home}/.kube", parents=True, owner=username)
    lines = ["apiVersion: v1", "kind: Config", "clusters:"]
    regions = (state.get("aws") or {}).get("cluster_regions") or {}
    for c_ in state["contexts"]:
        if c_.startswith("eks"):
            server = eks_endpoint(c_, regions.get(c_) or EKS_CLUSTERS.get(c_, (0, "eu-west-1"))[1])
        else:
            server = f"https://{c_}-dns-{sha(c_, 8)}.hcp.westeurope.azmk8s.io:443" if c_.startswith("aks") else f"https://34.{len(c_) * 7}.{sha(c_, 2).__len__() * 40}.{len(c_) * 9}"
        lines += [f"- cluster:", f"    certificate-authority-data: DATA+OMITTED", f"    server: {server}", f"  name: {c_}"]
    lines.append("contexts:")
    for c_ in state["contexts"]:
        ns = state.get("ns_by_ctx", {}).get(c_)
        lines += ["- context:", f"    cluster: {c_}", f"    user: clusterUser_{c_}"] + ([f"    namespace: {ns}"] if ns else []) + [f"  name: {c_}"]
    lines += [f"current-context: {state['current_context']}", "kind: Config", "preferences: {}", "users:"]
    for c_ in state["contexts"]:
        if c_.startswith("eks"):
            reg = regions.get(c_) or EKS_CLUSTERS.get(c_, (0, "eu-west-1"))[1]
            prof = ((state.get("aws") or {}).get("ctx_profile") or {}).get(c_)
            lines += [f"- name: clusterUser_{c_}", "  user:", "    exec:", "      apiVersion: client.authentication.k8s.io/v1beta1",
                      "      command: aws", "      args:", "      - --region", f"      - {reg}", "      - eks", "      - get-token",
                      "      - --cluster-name", f"      - {c_}", "      - --output", "      - json"]
            if prof:
                lines += ["      env:", "      - name: AWS_PROFILE", f"        value: {prof}"]
            continue
        lines += [f"- name: clusterUser_{c_}", "  user:", "    token: REDACTED"]
    vfs.write(f"{home}/.kube/config", "\n".join(lines) + "\n", owner=username, mode="600")


def _seed_registry(store):
    for repo, tags in REGISTRY.items():
        data = {"tags": {}}
        for i, t in enumerate(tags):
            data["tags"][t] = {"digest": "sha256:" + sha(repo + t, 64), "pushed": ago_iso((len(tags) - i) * 86400 * 6),
                               "size_mb": random.randint(40, 180)}
        store.put("registry.repo", repo, data)


def _seed_cloud(store):
    for env in ("dev", "pre", "prod"):
        n = {"dev": 2, "pre": 3, "prod": 4}[env]
        store.put("cloud.aks", f"aks-{env}", {
            "name": f"aks-{env}", "resourceGroup": f"rg-tienda-{env}", "location": "westeurope",
            "kubernetesVersion": "1.29.4", "provisioningState": "Succeeded", "powerState": "Running",
            "fqdn": f"aks-{env}-dns-{sha('aks-' + env, 8)}.hcp.westeurope.azmk8s.io",
            "nodeResourceGroup": f"MC_rg-tienda-{env}_aks-{env}_westeurope",
            "agentPoolProfiles": [{"name": "nodepool1", "count": n, "vmSize": "Standard_D4s_v5", "mode": "System",
                                   "osType": "Linux", "orchestratorVersion": "1.29.4", "enableAutoScaling": False,
                                   "minCount": None, "maxCount": None}],
            "networkProfile": {"networkPlugin": "azure", "networkPolicy": "calico", "serviceCidr": "10.0.0.0/16"},
            "sku": {"name": "Base", "tier": "Standard" if env == "prod" else "Free"}})
        store.put("cloud.gke", f"gke-{env}", {
            "name": f"gke-{env}", "location": "europe-west1", "project": f"tienda-{env}",
            "currentMasterVersion": "1.29.6-gke.1038000", "currentNodeVersion": "1.29.6-gke.1038000",
            "status": "RUNNING", "endpoint": f"34.{random.randint(10, 250)}.{random.randint(0, 255)}.{random.randint(1, 254)}",
            "releaseChannel": {"channel": "REGULAR"},
            "nodePools": [{"name": "default-pool", "initialNodeCount": 3, "nodeCount": 3, "config": {"machineType": "e2-standard-4", "diskSizeGb": 100},
                           "autoscaling": {"enabled": env == "prod", "minNodeCount": 3, "maxNodeCount": 6}, "status": "RUNNING"}]})
    store.put("cloud.acr", "tiendaregistry", {"loginServer": "registry.tienda.io", "sku": "Premium", "resourceGroup": "rg-tienda-shared"})


def _seed_vfs(store, vfs, username):
    from . import gitsim
    for d in ["/etc", "/tmp", "/var", "/var/log", "/var/backups", "/opt", "/usr", "/usr/bin", "/home", f"/home/{username}",
              f"/home/{username}/repos", f"/home/{username}/.ssh", f"/home/{username}/scripts"]:
        if not vfs.exists(d):
            vfs.mkdir(d, parents=True, owner=username if d.startswith("/home") else "root")
    vfs.set_attr("/tmp", mode="1777")
    vfs.write("/etc/hostname", "sre-workstation\n")
    vfs.write("/etc/os-release", 'PRETTY_NAME="Ubuntu 22.04.4 LTS"\nNAME="Ubuntu"\nVERSION_ID="22.04"\nVERSION="22.04.4 LTS (Jammy Jellyfish)"\nID=ubuntu\n')
    vfs.write("/etc/hosts", "127.0.0.1 localhost\n127.0.1.1 sre-workstation\n10.10.0.5 bastion-prod\n10.10.0.6 bastion-pre\n")
    vfs.write("/etc/resolv.conf", "nameserver 127.0.0.53\noptions edns0 trust-ad\nsearch tienda.internal\n")
    vfs.write("/etc/passwd", f"root:x:0:0:root:/root:/bin/bash\n{username}:x:1000:1000:{username}:/home/{username}:/bin/bash\nwww-data:x:33:33:www-data:/var/www:/usr/sbin/nologin\n")
    vfs.write("/etc/group", f"root:x:0:\nsudo:x:27:{username}\ndocker:x:998:{username}\n{username}:x:1000:\n")
    vfs.write("/var/log/syslog", "\n".join(
        f"Dec 14 0{h}:{m:02d}:01 sre-workstation systemd[1]: Started Session {h * 60 + m} of user {username}." for h in range(1, 4) for m in (5, 35)) + "\n")
    vfs.write("/var/log/auth.log", f"Dec 14 08:01:12 sre-workstation sshd[911]: Accepted publickey for {username} from 10.10.0.20 port 51234 ssh2\n")
    home = f"/home/{username}"
    vfs.write(f"{home}/.bashrc", "# ~/.bashrc\nexport EDITOR=vi\nalias k=kubectl\n", owner=username)
    vfs.write(f"{home}/README.txt",
              "Bienvenido/a al puesto SRE/DevOps de Tienda.\n\n"
              "  ~/repos/php-backend   Backend PHP (Laravel)          -> AKS ns backend\n"
              "  ~/repos/webapp        Webapp (Vue + nginx)           -> AKS ns web\n"
              "  ~/repos/go-orders     Microservicio Go (pedidos)     -> GKE ns microservices\n"
              "  ~/repos/go-payments   Microservicio Go (pagos)       -> GKE ns microservices\n"
              "  ~/repos/platform-k8s  Manifiestos Kustomize (base + overlays por clúster)\n\n"
              "Credenciales de pre/prod: az aks get-credentials / gcloud container clusters get-credentials.\n"
              "Escribe 'help' para ver la guía y 'incident list' para empezar a practicar.\n", owner=username)
    vfs.write(f"{home}/scripts/check_pods.sh",
              "#!/bin/bash\n# Lista pods que no están Running en todos los namespaces\nkubectl get pods -A | grep -v Running\n",
              owner=username, mode="755")
    repos = {
        "php-backend": (seed_files.PHP_FILES, ["feat: endpoint de pedidos", "fix: redondeo de IVA", "chore: phpstan nivel 6"]),
        "webapp": (seed_files.WEBAPP_FILES, ["feat: listado de productos", "build: vite 5"]),
        "go-orders": (seed_files.GO_ORDERS_FILES, ["feat: consumidor orders.created", "fix: total en céntimos"]),
        "go-payments": (seed_files.GO_PAYMENTS_FILES, ["feat: cálculo de comisión", "test: casos de redondeo"]),
        "platform-k8s": (seed_files.platform_files(), ["feat: overlays por clúster", "chore: php-api 1.8.2 en prod"]),
    }
    for name, (files, msgs) in repos.items():
        path = f"{home}/repos/{name}"
        for rel, content in files.items():
            vfs.write(f"{path}/{rel}", content, owner=username, make_parents=True)
        vfs.write(f"{path}/.gitignore", "vendor/\nnode_modules/\ndist/\nbin/\n.env\n", owner=username)
        gitsim.init_seed_repo(store, vfs, path, msgs, username, f"git@github.com:tienda/{name}.git")


def _seed_cluster(store, vfs, cluster, username):
    prov, env = k8s.cluster_provider(cluster), k8s.cluster_env(cluster)
    created = ago_iso(86400 * {"dev": 40, "pre": 120, "prod": 300}[env])
    store.put("Cluster", cluster, {"provider": prov, "env": env, "version": K8S_VERSION[prov], "created": created})
    nss = ["default", "kube-system", "kube-public", "kube-node-lease", "data"] + (["backend", "web", "monitoring", "ingress-nginx"] if prov == "aks" else ["microservices"])
    for ns in nss:
        store.put("Namespace", ns, {"apiVersion": "v1", "kind": "Namespace",
                                    "metadata": meta(ns, None, {"kubernetes.io/metadata.name": ns}, created), "status": {"phase": "Active"}}, "", cluster)
    nnodes = {"aks": {"dev": 2, "pre": 3, "prod": 4}, "gke": {"dev": 2, "pre": 3, "prod": 3}}[prov][env]
    suffix = sha(cluster, 8)
    for i in range(nnodes):
        name = f"aks-nodepool1-{int(suffix, 16) % 99999999:08d}-vmss{i:06d}" if prov == "aks" else f"gke-{cluster}-default-pool-{suffix}-{sha(cluster + str(i), 4)}"
        store.put("Node", name, node_obj(cluster, name, i, created, 16, 4), "", cluster)

    def put(o):
        store.put(o["kind"], o["metadata"]["name"], o, o["metadata"].get("namespace", ""), cluster)

    def wl(kind, name, ns, replicas, ctr, extra_x=None):
        x = copy.deepcopy(APP_PROFILES.get(name, {}))
        x.update(extra_x or {})
        o = workload(kind, name, ns, replicas, [ctr], {"app": name}, x, created)
        put(o)
        return o

    # kube-system
    if prov == "aks":
        wl("Deployment", "coredns", "kube-system", 2, container("coredns", "mcr.microsoft.com/oss/kubernetes/coredns:v1.11.1", 53,
                                                                    requests={"cpu": "100m", "memory": "70Mi"}, limits={"memory": "500Mi"}))
    else:
        wl("Deployment", "coredns", "kube-system", 2, container("coredns", "registry.k8s.io/coredns/coredns:v1.11.1", 53,
                                                                    requests={"cpu": "100m", "memory": "70Mi"}, limits={"memory": "170Mi"}))
    wl("Deployment", "metrics-server", "kube-system", 1, container("metrics-server", "registry.k8s.io/metrics-server/metrics-server:v0.7.1", 4443,
                                                                       requests={"cpu": "50m", "memory": "100Mi"}, limits={"memory": "200Mi"}))
    put(svc_obj("kube-dns", "kube-system", 53, 53, created, selector={"app": "coredns"}))
    sc = "managed-csi" if prov == "aks" else "standard-rwo"
    creds = {}
    if prov == "aks":
        root_pw, app_pw, redis_pw, graf_pw = pw(), pw(), pw(), pw(12)
        creds.update(mysql_root=root_pw, mysql_app=app_pw, redis=redis_pw, grafana=graf_pw)
        put(secret_obj("mysql-credentials", "data", {"root-password": root_pw, "app-password": app_pw}, created))
        put(secret_obj("redis-auth", "data", {"password": redis_pw}, created))
        put(secret_obj("php-api-secrets", "backend", {"DB_PASSWORD": app_pw, "REDIS_PASSWORD": redis_pw,
                                                       "APP_KEY": "base64:" + b64e(pw(32))}, created))
        put(secret_obj("grafana-admin", "monitoring", {"admin-user": "admin", "admin-password": graf_pw}, created))
        wl("StatefulSet", "mysql", "data", 1, container("mysql", "mysql:8.0.36", 3306,
                                                         env_from=[], requests={"cpu": "500m", "memory": "1Gi"}, limits={"cpu": "2", "memory": "2Gi"}))
        sts = store.get("StatefulSet", "mysql", "data", cluster)
        sts["spec"]["template"]["spec"]["containers"][0]["env"] = [
            {"name": "MYSQL_ROOT_PASSWORD", "valueFrom": {"secretKeyRef": {"name": "mysql-credentials", "key": "root-password"}}}]
        sts["spec"]["volumeClaimTemplates"] = [{"metadata": {"name": "data"}, "spec": {"resources": {"requests": {"storage": "50Gi" if env == "prod" else "20Gi"}}}}]
        put(sts)
        wl("StatefulSet", "redis", "data", 1, container("redis", "redis:7.2.4", 6379, requests={"cpu": "100m", "memory": "256Mi"},
                                                         limits={"cpu": "500m", "memory": "512Mi"}, command=["redis-server", "--requirepass", "$(REDIS_PASSWORD)"]))
        put(svc_obj("mysql", "data", 3306, 3306, created))
        put(svc_obj("redis", "data", 6379, 6379, created))
        put(pvc_obj("data-mysql-0", "data", "50Gi" if env == "prod" else "20Gi", created, sc))
        put(pvc_obj("data-redis-0", "data", "5Gi", created, sc))
        put({"apiVersion": "batch/v1", "kind": "CronJob", "metadata": meta("mysql-backup", "data", {"app": "mysql-backup"}, created),
             "spec": {"schedule": "0 2 * * *", "suspend": False, "concurrencyPolicy": "Forbid",
                      "jobTemplate": {"spec": {"template": {"spec": {"restartPolicy": "OnFailure", "containers": [
                          {"name": "backup", "image": "mysql:8.0.36",
                           "command": ["sh", "-c", "mysqldump --single-transaction -h mysql -u root -p$MYSQL_ROOT_PASSWORD tienda | gzip > /backup/tienda-$(date +%F).sql.gz"]}]}}}}},
             "status": {"lastScheduleTime": ago_iso(3600 * 7), "lastSuccessfulTime": ago_iso(3600 * 7 - 95)}})
        # monitoring
        wl("Deployment", "grafana", "monitoring", 1, container("grafana", "grafana/grafana:10.4.2", 3000,
                                                                requests={"cpu": "100m", "memory": "256Mi"}, limits={"memory": "512Mi"}))
        wl("StatefulSet", "prometheus", "monitoring", 1, container("prometheus", "prom/prometheus:v2.51.2", 9090,
                                                                    requests={"cpu": "250m", "memory": "1Gi"}, limits={"memory": "2Gi"}))
        wl("StatefulSet", "loki", "monitoring", 1, container("loki", "grafana/loki:2.9.6", 3100,
                                                              requests={"cpu": "100m", "memory": "512Mi"}, limits={"memory": "1Gi"}))
        wl("Deployment", "alertmanager", "monitoring", 1, container("alertmanager", "prom/alertmanager:v0.27.0", 9093,
                                                                     requests={"cpu": "20m", "memory": "64Mi"}, limits={"memory": "128Mi"}))
        for n, p in (("grafana", 3000), ("prometheus", 9090), ("loki", 3100), ("alertmanager", 9093)):
            put(svc_obj(n, "monitoring", p if n != "grafana" else 80, p, created))
        put(cm_obj("prometheus-rules", "monitoring", {"alerts.yaml": PROM_RULES}, created, {"app": "prometheus"}))
        put(svc_obj("ingress-nginx-controller", "ingress-nginx", 443, 443, created, "LoadBalancer", {"app": "ingress-nginx"}))
        host = ENV_HOST[env]
        put(ingress_obj("php-api", "backend", f"api.{host}", "php-api", 80, created))
        put(ingress_obj("webapp", "web", f"www.{host}", "webapp", 80, created))
        put(ingress_obj("grafana", "monitoring", f"grafana.{host}", "grafana", 80, created))
        _seed_mysql(store, cluster, env, root_pw, app_pw)
        _seed_redis(store, cluster, env, redis_pw)
        _seed_grafana(store, cluster, env)
    else:
        rq_pw, orders_pw, pay_pw, mongo_pw, pkey = pw(), pw(), pw(), pw(), "pk_live_" + pw(24)
        creds.update(rabbit=rq_pw, mongo=mongo_pw)
        put(secret_obj("rabbitmq-credentials", "data", {"username": "admin", "password": rq_pw, "erlang-cookie": pw(32)}, created))
        put(secret_obj("mongodb-credentials", "data", {"root-username": "root", "root-password": mongo_pw}, created))
        put(secret_obj("go-orders-secrets", "microservices", {"AMQP_URL": f"amqp://orders-svc:{orders_pw}@rabbitmq.data:5672/"}, created))
        put(secret_obj("go-payments-secrets", "microservices", {"AMQP_URL": f"amqp://payments-svc:{pay_pw}@rabbitmq.data:5672/",
                                                                 "PAYMENT_PROVIDER_KEY": pkey}, created))
        wl("StatefulSet", "rabbitmq", "data", 1, container("rabbitmq", "rabbitmq:3.13-management", 5672,
                                                            requests={"cpu": "250m", "memory": "512Mi"}, limits={"memory": "1Gi"}))
        wl("StatefulSet", "mongodb", "data", 1, container("mongodb", "mongo:7.0.8", 27017,
                                                           requests={"cpu": "250m", "memory": "1Gi"}, limits={"memory": "2Gi"}))
        put(svc_obj("rabbitmq", "data", 5672, 5672, created))
        put(svc_obj("rabbitmq-management", "data", 15672, 15672, created, selector={"app": "rabbitmq"}))
        put(svc_obj("mongodb", "data", 27017, 27017, created))
        put(pvc_obj("data-rabbitmq-0", "data", "10Gi", created, sc))
        put(pvc_obj("data-mongodb-0", "data", "30Gi", created, sc))
        _seed_rabbit(store, cluster, env, rq_pw, orders_pw, pay_pw)
        _seed_mongo(store, cluster, env, mongo_pw)
    # apps desde el overlay Kustomize (garantiza coherencia con 'kubectl apply -k')
    objs = kustomize.build(vfs, f"/home/{username}/repos/platform-k8s/overlays/{cluster}")
    for o in objs:
        k8s_apply.apply_object(store, cluster, o, "default", src=f"overlays/{cluster}", mode="create",
                               record="initial deploy (kustomize)")
        if o["kind"] in k8s.WORKLOADS:
            w = store.get(o["kind"], o["metadata"]["name"], o["metadata"]["namespace"], cluster)
            w["metadata"]["creationTimestamp"] = created
            w["x-sim"]["rps"] = RPS.get(o["metadata"]["name"], {}).get(env, 0)
            store.put(o["kind"], o["metadata"]["name"], w, o["metadata"]["namespace"], cluster)
    for o in objs:
        name, ns = o["metadata"]["name"], o["metadata"].get("namespace")
        if o["kind"] == "Deployment" and not store.exists("Service", name, ns, cluster):
            store.put("Service", name, svc_obj(name, ns, 80, 8080, created), ns, cluster)
    return creds


PROM_RULES = """groups:
  - name: tienda.rules
    rules:
      - alert: PodCrashLooping
        expr: increase(kube_pod_container_status_restarts_total[15m]) > 3
        for: 5m
        labels:
          severity: critical
        annotations:
          summary: "Pod {{ $labels.namespace }}/{{ $labels.pod }} en CrashLoop"
      - alert: HighLatencyP95
        expr: http_request_duration_seconds:p95 > 0.5
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Latencia p95 alta en {{ $labels.service }}"
      - alert: HighErrorRate
        expr: http_requests:error_ratio > 0.05
        for: 5m
        labels:
          severity: critical
        annotations:
          summary: "Tasa de errores 5xx alta en {{ $labels.service }}"
      - alert: RabbitMQQueueBacklog
        expr: rabbitmq_queue_messages > 1000
        for: 10m
        labels:
          severity: warning
        annotations:
          summary: "Cola {{ $labels.queue }} acumulando mensajes"
      - alert: MySQLTooManyConnections
        expr: mysql_global_status_threads_connected / mysql_global_variables_max_connections > 0.9
        for: 5m
        labels:
          severity: critical
      - alert: RedisMemoryHigh
        expr: redis_memory_used_bytes / redis_memory_max_bytes > 0.95
        for: 5m
        labels:
          severity: warning
      - alert: KubeNodeDiskPressure
        expr: kube_node_status_condition{condition="DiskPressure",status="true"} == 1
        for: 2m
        labels:
          severity: critical
      - alert: KubeDeploymentReplicasMismatch
        expr: kube_deployment_spec_replicas != kube_deployment_status_replicas_available
        for: 15m
        labels:
          severity: warning
"""


def _seed_mysql(store, cluster, env, root_pw, app_pw):
    rows_products = [(i, f"SKU-{1000 + i}", n, p, random.randint(0, 300)) for i, (n, p) in enumerate(
        [("Camiseta básica", 12.9), ("Sudadera", 34.5), ("Zapatillas running", 89.0), ("Gorra", 15.0), ("Mochila", 49.9),
         ("Calcetines pack 3", 9.99), ("Chaqueta impermeable", 120.0), ("Pantalón chino", 39.9), ("Bufanda", 19.5), ("Botella", 14.0)], start=1)]
    sql = ["CREATE TABLE products (id INTEGER PRIMARY KEY AUTOINCREMENT, sku VARCHAR(32) NOT NULL UNIQUE, name VARCHAR(120) NOT NULL, price DECIMAL(10,2) NOT NULL, stock INT NOT NULL DEFAULT 0);",
           "CREATE TABLE customers (id INTEGER PRIMARY KEY AUTOINCREMENT, email VARCHAR(190) NOT NULL UNIQUE, name VARCHAR(120), created_at DATETIME DEFAULT CURRENT_TIMESTAMP);",
           "CREATE TABLE orders (id INTEGER PRIMARY KEY AUTOINCREMENT, customer_id INT NOT NULL, total DECIMAL(10,2) NOT NULL, status VARCHAR(20) NOT NULL DEFAULT 'pending', created_at DATETIME DEFAULT CURRENT_TIMESTAMP);",
           "CREATE TABLE order_items (id INTEGER PRIMARY KEY AUTOINCREMENT, order_id INT NOT NULL, product_id INT NOT NULL, qty INT NOT NULL, price DECIMAL(10,2) NOT NULL);",
           "CREATE TABLE migrations (id INTEGER PRIMARY KEY AUTOINCREMENT, migration VARCHAR(190) NOT NULL, batch INT NOT NULL);"]
    for r in rows_products:
        sql.append(f"INSERT INTO products VALUES({r[0]},'{r[1]}','{r[2]}',{r[3]},{r[4]});")
    names = ["ana", "luis", "marta", "jorge", "lucia", "pablo", "sara", "diego", "elena", "raul", "carmen", "ivan"]
    for i, n in enumerate(names, start=1):
        sql.append(f"INSERT INTO customers(id,email,name,created_at) VALUES({i},'{n}@example.com','{n.capitalize()}','2026-0{1 + i % 9}-1{i % 9} 10:00:00');")
    statuses = ["paid", "paid", "shipped", "pending", "cancelled", "paid"]
    for i in range(1, 41):
        sql.append(f"INSERT INTO orders(id,customer_id,total,status,created_at) VALUES({i},{1 + i % 12},{round(random.uniform(10, 300), 2)},'{statuses[i % 6]}','2026-12-{1 + i % 13:02d} 1{i % 10}:2{i % 6}:00');")
        sql.append(f"INSERT INTO order_items(order_id,product_id,qty,price) VALUES({i},{1 + i % 10},{1 + i % 3},{rows_products[i % 10][3]});")
    for i, m in enumerate(["2024_01_01_create_products", "2024_02_10_create_orders", "2025_06_01_add_status_to_orders"], 1):
        sql.append(f"INSERT INTO migrations(migration,batch) VALUES('{m}',{i});")
    store.put("mysql.server", "mysql", {
        "version": "8.0.36",
        "variables": {"max_connections": 151, "innodb_buffer_pool_size": 1073741824, "slow_query_log": "OFF", "long_query_time": 10,
                      "wait_timeout": 28800, "max_allowed_packet": 67108864, "read_only": "OFF", "character_set_server": "utf8mb4",
                      "binlog_format": "ROW", "log_bin": "ON", "sql_mode": "ONLY_FULL_GROUP_BY,STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION",
                      "innodb_flush_log_at_trx_commit": 1, "time_zone": "SYSTEM"},
        "status": {"Uptime": 86400 * 12, "Questions": 48213342, "Slow_queries": 12, "Aborted_connects": 3, "Com_select": 40112233,
                   "Innodb_buffer_pool_read_requests": 912334411, "Innodb_buffer_pool_reads": 120332, "Max_used_connections": 47},
        "threads_connected": 0, "pool_per_pod": 10,
        "users": {"root@%": {"password": root_pw, "grants": ["GRANT ALL PRIVILEGES ON *.* TO `root`@`%` WITH GRANT OPTION"]},
                  "app@%": {"password": app_pw, "grants": ["GRANT USAGE ON *.* TO `app`@`%`", "GRANT SELECT, INSERT, UPDATE, DELETE ON `tienda`.* TO `app`@`%`"]},
                  "exporter@localhost": {"password": pw(), "grants": ["GRANT PROCESS, REPLICATION CLIENT, SELECT ON *.* TO `exporter`@`localhost`"]}},
        "databases": {"tienda": "\n".join(sql)},
        "processlist": [{"id": 8, "user": "event_scheduler", "host": "localhost", "db": None, "command": "Daemon", "time": 86400, "state": "Waiting on empty queue", "info": None}],
        "replica": {"enabled": env == "prod", "source": "mysql-0.mysql.data", "io_running": "Yes", "sql_running": "Yes", "seconds_behind": 0},
    }, "data", cluster)


def _seed_redis(store, cluster, env, redis_pw):
    keys = {}
    for i in range(1, 16):
        keys[f"session:{sha(str(i) + cluster, 12)}"] = {"type": "string", "value": '{"user_id":%d,"cart":[]}' % i, "expire": 1800}
    for i in range(1, 11):
        keys[f"cache:product:{i}"] = {"type": "hash", "value": {"id": str(i), "stock": str(random.randint(0, 300)), "price": "19.90"}, "expire": 600}
    keys["rate:api:10.244.1.17"] = {"type": "string", "value": "42", "expire": 60}
    keys["feature:flags"] = {"type": "set", "value": ["new-checkout", "dark-mode"], "expire": None}
    keys["queue:emails"] = {"type": "list", "value": ["welcome:ana@example.com", "invoice:1032"], "expire": None}
    store.put("redis.server", "redis", {
        "version": "7.2.4",
        "config": {"maxmemory": 268435456, "maxmemory-policy": "allkeys-lru", "appendonly": "no", "save": "3600 1 300 100 60 10000",
                   "requirepass": redis_pw, "timeout": "0", "databases": "16", "slowlog-log-slower-than": "10000", "maxclients": "10000",
                   "bind": "0.0.0.0", "protected-mode": "yes"},
        "used_memory": 61_234_112, "keys": {"0": keys},
        "stats": {"evicted_keys": 0, "keyspace_hits": 982_331, "keyspace_misses": 41_221, "connected_clients": 14,
                  "total_commands_processed": 18_223_991, "rejected_connections": 0, "expired_keys": 23_112},
        "slowlog": [{"id": 3, "ts": ago_iso(3600), "duration_us": 24100, "cmd": "KEYS session:*"},
                    {"id": 2, "ts": ago_iso(7200), "duration_us": 15200, "cmd": "HGETALL cache:product:3"}],
        "last_save": ago_iso(1800), "role": "master",
    }, "data", cluster)


def _seed_rabbit(store, cluster, env, admin_pw, orders_pw, pay_pw):
    store.put("rabbitmq.server", "rabbitmq", {
        "version": "3.13.1", "erlang": "26.2.4", "node": "rabbit@rabbitmq-0.rabbitmq.data",
        "users": {"admin": {"password": admin_pw, "tags": ["administrator"]}, "orders-svc": {"password": orders_pw, "tags": []},
                  "payments-svc": {"password": pay_pw, "tags": []}, "monitoring": {"password": pw(), "tags": ["monitoring"]}},
        "permissions": {"/": {"admin": [".*", ".*", ".*"], "orders-svc": ["^orders.*", "^orders.*", "^orders.*"],
                              "payments-svc": ["^payments.*", "^payments.*", "^(orders|payments).*"]}},
        "vhosts": {"/": {
            "queues": {"orders.created": {"messages": 4, "consumers": 0, "durable": True, "type": "quorum", "consumer_app": "go-orders", "unacked": 1},
                       "payments.requested": {"messages": 2, "consumers": 0, "durable": True, "type": "quorum", "consumer_app": "go-payments", "unacked": 0},
                       "orders.dlq": {"messages": 17, "consumers": 0, "durable": True, "type": "classic", "unacked": 0},
                       "emails.send": {"messages": 0, "consumers": 0, "durable": True, "type": "classic", "unacked": 0}},
            "exchanges": {"orders": {"type": "topic", "durable": True}, "payments": {"type": "direct", "durable": True},
                          "dlx": {"type": "fanout", "durable": True}},
            "bindings": [{"source": "orders", "destination": "orders.created", "routing_key": "order.created"},
                         {"source": "payments", "destination": "payments.requested", "routing_key": "payment.requested"},
                         {"source": "dlx", "destination": "orders.dlq", "routing_key": ""}]}},
        "policies": [{"vhost": "/", "name": "dlx", "pattern": "^orders\\.", "apply-to": "queues", "definition": {"dead-letter-exchange": "dlx"}, "priority": 0}],
        "plugins": {"rabbitmq_management": True, "rabbitmq_prometheus": True, "rabbitmq_peer_discovery_k8s": True,
                    "rabbitmq_shovel": False, "rabbitmq_federation": False, "rabbitmq_tracing": False},
        "alarms": [], "mem_used_mb": 310, "mem_limit_mb": 819, "disk_free_gb": 8.2, "disk_limit_gb": 0.05,
    }, "data", cluster)


def _seed_mongo(store, cluster, env, root_pw):
    orders = [{"_id": f"6650{sha(str(i) + cluster, 20)}", "orderId": 1000 + i, "customer": f"user{i % 12}@example.com",
               "total": round(random.uniform(10, 300), 2), "status": ["created", "paid", "shipped"][i % 3],
               "items": [{"sku": f"SKU-{1000 + i % 10}", "qty": 1 + i % 3}]} for i in range(1, 31)]
    products = [{"_id": f"6651{sha('p' + str(i), 20)}", "sku": f"SKU-{1000 + i}", "name": f"Producto {i}",
                 "tags": ["ropa" if i % 2 else "accesorios"], "rating": round(random.uniform(3, 5), 1)} for i in range(1, 11)]
    store.put("mongodb.server", "mongodb", {
        "version": "7.0.8",
        "users": {"root": {"password": root_pw, "db": "admin", "roles": ["root"]}},
        "dbs": {"orders": {"orders": orders, "events": [{"_id": f"e{i}", "type": "order.created", "orderId": 1000 + i} for i in range(1, 6)]},
                "catalog": {"products": products}},
        "indexes": {"orders.orders": [{"v": 2, "key": {"_id": 1}, "name": "_id_"}, {"v": 2, "key": {"orderId": 1}, "name": "orderId_1", "unique": True}],
                    "orders.events": [{"v": 2, "key": {"_id": 1}, "name": "_id_"}],
                    "catalog.products": [{"v": 2, "key": {"_id": 1}, "name": "_id_"}]},
        "rs": {"set": "rs0", "members": [{"_id": 0, "name": "mongodb-0.mongodb.data:27017", "stateStr": "PRIMARY", "health": 1}]},
    }, "data", cluster)


def _seed_grafana(store, cluster, env):
    store.put("grafana.datasource", "prometheus", {"id": 1, "uid": "prom", "name": "Prometheus", "type": "prometheus", "url": "http://prometheus.monitoring:9090", "isDefault": True}, "monitoring", cluster)
    store.put("grafana.datasource", "loki", {"id": 2, "uid": "loki", "name": "Loki", "type": "loki", "url": "http://loki.monitoring:3100", "isDefault": False}, "monitoring", cluster)
    store.put("grafana.datasource", "tempo", {"id": 3, "uid": "tempo", "name": "Tempo", "type": "tempo", "url": "http://tempo.monitoring:3200", "isDefault": False}, "monitoring", cluster)
    dashboards = {
        "k8s-overview": ("Kubernetes / Overview", ["sum by (namespace) (kube_pod_status_phase{phase=\"Running\"})",
                                                   "sum by (namespace) (increase(kube_pod_container_status_restarts_total[1h]))",
                                                   "kube_node_status_condition{condition=\"Ready\",status=\"true\"}"]),
        "php-api": ("Backend / php-api (RED)", ["http_requests:rate5m{service=\"php-api\"}", "http_requests:error_ratio{service=\"php-api\"}",
                                                "http_request_duration_seconds:p95{service=\"php-api\"}"]),
        "go-services": ("Microservicios Go", ["http_requests:rate5m{service=~\"go-.*\"}", "http_request_duration_seconds:p95{service=~\"go-.*\"}"]),
        "datastores": ("Datastores", ["mysql_global_status_threads_connected", "redis_memory_used_bytes / redis_memory_max_bytes",
                                      "rabbitmq_queue_messages", "rabbitmq_queue_consumers"]),
    }
    for i, (uid, (title, exprs)) in enumerate(dashboards.items(), 1):
        store.put("grafana.dashboard", uid, {"id": i, "uid": uid, "title": title, "tags": ["tienda", env], "folder": "Tienda",
                                             "version": 3, "panels": [{"id": j, "title": e.split("{")[0][:40], "type": "timeseries", "expr": e}
                                                                      for j, e in enumerate(exprs, 1)]}, "monitoring", cluster)


# ============================================================================================= AWS / EKS
def eks_endpoint(cluster, region):
    return f"https://{sha('eks' + cluster, 32).upper()}.gr7.{region}.eks.amazonaws.com"


def fut_iso(days):
    return ago_iso(-int(days * 86400))


AWS_CONFIG = """[default]
region = eu-west-1
output = json
sso_session = tienda
sso_account_id = 111122223333
sso_role_name = PlatformEngineer

[profile prod]
region = eu-west-1
output = json
sso_session = tienda
sso_account_id = 444455556666
sso_role_name = PlatformEngineer

[sso-session tienda]
sso_start_url = https://tienda.awsapps.com/start
sso_region = eu-west-1
sso_registration_scopes = sso:account:access
"""

EKS_ADDONS = {  # addon -> {minor: [versiones compatibles, la primera es la default]}
    "vpc-cni": {m: ["v1.18.3-eksbuild.1", "v1.18.1-eksbuild.1", "v1.16.0-eksbuild.1"] for m in ("1.27", "1.28", "1.29", "1.30", "1.31")},
    "coredns": {"1.27": ["v1.10.1-eksbuild.11"], "1.28": ["v1.10.1-eksbuild.11", "v1.10.1-eksbuild.7"], "1.29": ["v1.11.1-eksbuild.9", "v1.11.1-eksbuild.4"],
                "1.30": ["v1.11.1-eksbuild.9", "v1.11.3-eksbuild.1"], "1.31": ["v1.11.3-eksbuild.1"]},
    "kube-proxy": {"1.27": ["v1.27.12-eksbuild.5"], "1.28": ["v1.28.8-eksbuild.5", "v1.28.2-eksbuild.2"], "1.29": ["v1.29.3-eksbuild.5", "v1.29.0-eksbuild.1"],
                   "1.30": ["v1.30.0-eksbuild.3"], "1.31": ["v1.31.0-eksbuild.2"]},
    "aws-ebs-csi-driver": {m: ["v1.31.0-eksbuild.1", "v1.30.0-eksbuild.1"] for m in ("1.27", "1.28", "1.29", "1.30", "1.31")},
    "eks-pod-identity-agent": {m: ["v1.3.0-eksbuild.1"] for m in ("1.28", "1.29", "1.30", "1.31")},
    "aws-guardduty-agent": {m: ["v1.6.1-eksbuild.1"] for m in ("1.28", "1.29", "1.30", "1.31")},
    "amazon-cloudwatch-observability": {m: ["v1.7.0-eksbuild.1"] for m in ("1.28", "1.29", "1.30", "1.31")},
    "snapshot-controller": {m: ["v8.0.0-eksbuild.1"] for m in ("1.28", "1.29", "1.30", "1.31")},
}

APIGEE_WL = [  # (kind, nombre, ns, réplicas (no prod, prod), imagen, req mem, lim mem, uso real Mi, cpu idle m)
    ("Deployment", "apigee-controller-manager", "apigee-system", (1, 1), "gcr.io/apigee-release/hybrid/apigee-operators:1.12.1", "128Mi", "512Mi", 110, 10),
    ("Deployment", "apigee-runtime", "apigee", (2, 3), "gcr.io/apigee-release/hybrid/apigee-runtime:1.12.1", "1Gi", "2Gi", 900, 150),
    ("Deployment", "apigee-synchronizer", "apigee", (1, 2), "gcr.io/apigee-release/hybrid/apigee-synchronizer:1.12.1", "512Mi", "1Gi", 330, 40),
    ("Deployment", "apigee-udca", "apigee", (1, 2), "gcr.io/apigee-release/hybrid/apigee-udca:1.12.1", "256Mi", "512Mi", 190, 20),
    ("Deployment", "apigee-mart", "apigee", (1, 2), "gcr.io/apigee-release/hybrid/apigee-mart-server:1.12.1", "512Mi", "1Gi", 420, 30),
    ("Deployment", "apigee-watcher", "apigee", (1, 1), "gcr.io/apigee-release/hybrid/apigee-watcher:1.12.1", "128Mi", "256Mi", 90, 5),
    ("Deployment", "apigee-ingressgateway", "apigee", (2, 2), "gcr.io/apigee-release/hybrid/apigee-asm-ingress:1.18.7-asm.4-distroless", "128Mi", "512Mi", 120, 25),
    ("StatefulSet", "apigee-cassandra-default", "apigee", (1, 3), "gcr.io/apigee-release/hybrid/apigee-hybrid-cassandra:1.12.1", "2Gi", "4Gi", 1800, 200),
]
EKS_SYSTEM_WL = [
    ("Deployment", "coredns", "kube-system", 2, "602401143452.dkr.ecr.eu-west-1.amazonaws.com/eks/coredns:v1.11.1-eksbuild.9", "70Mi", "170Mi", 30, 5),
    ("Deployment", "aws-load-balancer-controller", "kube-system", 2, "public.ecr.aws/eks/aws-load-balancer-controller:v2.8.1", "128Mi", "256Mi", 60, 5),
    ("Deployment", "ebs-csi-controller", "kube-system", 2, "public.ecr.aws/ebs-csi-driver/aws-ebs-csi-driver:v1.31.0", "40Mi", "256Mi", 35, 3),
    ("Deployment", "cluster-autoscaler", "kube-system", 1, "registry.k8s.io/autoscaling/cluster-autoscaler:v1.29.3", "300Mi", "600Mi", 120, 10),
    ("Deployment", "metrics-server", "kube-system", 1, "registry.k8s.io/metrics-server/metrics-server:v0.7.1", "100Mi", "200Mi", 40, 5),
    ("Deployment", "external-dns", "kube-system", 1, "registry.k8s.io/external-dns/external-dns:v0.14.2", "64Mi", "128Mi", 30, 2),
    ("Deployment", "cert-manager", "cert-manager", 1, "quay.io/jetstack/cert-manager-controller:v1.14.5", "64Mi", "256Mi", 50, 3),
]


def eks_nlb_dns(cluster, region):
    return f"k8s-apigee-apigeein-{sha(cluster + 'nlb', 10)}-{int(sha(cluster, 6), 16) % 10**10:010d}.elb.{region}.amazonaws.com"


def eks_nodegroup(name, acct, region, version, ngname, desired, mn, mx, itype, created, labels=None, taints=None):
    subnets = [f"subnet-0{sha(name + 'priv' + z, 16)}" for z in "abc"]
    return {"nodegroupName": ngname, "nodegroupArn": f"arn:aws:eks:{region}:{acct}:nodegroup/{name}/{ngname}/{sha(name + ngname, 8)}",
            "clusterName": name, "version": version, "releaseVersion": f"{version}.3-20240625", "status": "ACTIVE", "capacityType": "ON_DEMAND",
            "scalingConfig": {"minSize": mn, "maxSize": mx, "desiredSize": desired},
            "instanceTypes": [itype], "subnets": subnets, "amiType": "AL2023_x86_64_STANDARD", "diskSize": 50,
            "nodeRole": f"arn:aws:iam::{acct}:role/eks-node-role", "labels": labels or {}, "taints": taints or [],
            "health": {"issues": []}, "updateConfig": {"maxUnavailable": 1}, "createdAt": created, "modifiedAt": created,
            "tags": {"k8s.io/cluster-autoscaler/enabled": "true", f"k8s.io/cluster-autoscaler/{name}": "owned"}}


def eks_cluster_record(name, acct, region, version, nnodes, created, oidc_associated=True):
    env = k8s.cluster_env(name)
    vpc = f"vpc-0{sha('vpc' + name, 16)}"
    subnets = [f"subnet-0{sha(name + 'priv' + z, 16)}" for z in "abc"]
    mx = {"dev": 4, "pre": 6}.get(env, 8)
    mn = nnodes if env == "prod" else max(1, nnodes - 1)
    return {
        "name": name, "account": acct, "region": region, "version": version, "platformVersion": "eks.7", "status": "ACTIVE",
        "arn": f"arn:aws:eks:{region}:{acct}:cluster/{name}", "createdAt": created, "endpoint": eks_endpoint(name, region),
        "roleArn": f"arn:aws:iam::{acct}:role/eks-cluster-role", "oidcId": sha("oidc" + name, 32).upper(),
        "resourcesVpcConfig": {"subnetIds": subnets, "securityGroupIds": [f"sg-0{sha(name + 'cp', 16)}"],
                               "clusterSecurityGroupId": f"sg-0{sha(name + 'cluster', 16)}", "vpcId": vpc,
                               "endpointPublicAccess": True, "endpointPrivateAccess": True,
                               "publicAccessCidrs": ["0.0.0.0/0"] if env != "prod" else ["195.53.120.0/24", "81.44.10.0/24"]},
        "kubernetesNetworkConfig": {"serviceIpv4Cidr": "172.20.0.0/16", "ipFamily": "ipv4"},
        "logging": {"clusterLogging": [{"types": ["api", "audit", "authenticator"], "enabled": env != "dev"},
                                       {"types": ["controllerManager", "scheduler"], "enabled": False}]},
        "accessConfig": {"authenticationMode": "API_AND_CONFIG_MAP", "bootstrapClusterCreatorAdminPermissions": True},
        "tags": {"env": env, "owner": "platform", "app": "apigee-hybrid", "managed-by": "terraform"},
        "x-vpc-octet": eks_octet(name), "oidcAssociated": oidc_associated,
        "nodegroups": {"ng-default": eks_nodegroup(name, acct, region, version, "ng-default", nnodes, mn, mx, "m6i.xlarge", created, {"role": "apigee"})},
        "addons": {a: {"addonName": a, "clusterName": name, "status": "ACTIVE",
                       "addonVersion": EKS_ADDONS[a][version][-1 if (a == "coredns" and env == "pre") else 0],
                       "addonArn": f"arn:aws:eks:{region}:{acct}:addon/{name}/{a}/{sha(name + a, 8)}", "createdAt": created, "modifiedAt": created,
                       "health": {"issues": []}, "serviceAccountRoleArn": (f"arn:aws:iam::{acct}:role/ebs-csi-irsa-{name}" if a == "aws-ebs-csi-driver" else None),
                       "configurationValues": ""}
                   for a in ("vpc-cni", "coredns", "kube-proxy", "aws-ebs-csi-driver")},
        "accessEntries": [
            {"principalArn": f"arn:aws:iam::{acct}:role/aws-reserved/sso.amazonaws.com/eu-west-1/AWSReservedSSO_PlatformEngineer_{sha(acct, 16)}",
             "kubernetesGroups": [], "type": "STANDARD", "username": "platform:{{SessionName}}", "createdAt": created,
             "policies": [{"policyArn": "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy", "accessScope": {"type": "cluster", "namespaces": []}}]},
            {"principalArn": f"arn:aws:iam::{acct}:role/aws-reserved/sso.amazonaws.com/eu-west-1/AWSReservedSSO_ReadOnly_{sha(acct + 'ro', 16)}",
             "kubernetesGroups": [], "type": "STANDARD", "username": "readonly:{{SessionName}}", "createdAt": created,
             "policies": [{"policyArn": "arn:aws:eks::aws:cluster-access-policy/AmazonEKSViewPolicy", "accessScope": {"type": "cluster", "namespaces": []}}]},
            {"principalArn": f"arn:aws:iam::{acct}:role/eks-node-role", "kubernetesGroups": ["system:nodes"], "type": "EC2_LINUX", "createdAt": created,
             "username": "system:node:{{EC2PrivateDNSName}}", "policies": []},
        ],
        "identityProviderConfigs": [], "updates": [], "fargateProfiles": [],
    }


def seed_eks_kube(store, cluster, rec, created, apigee=True):
    """Objetos de Kubernetes de un clúster EKS (nodos por nodegroup, add-ons y Apigee Hybrid)."""
    env = k8s.cluster_env(cluster)
    store.put("Cluster", cluster, {"provider": "eks", "env": env, "version": EKS_KUBELET.get(rec["version"], "v" + rec["version"]),
                                   "created": created, "region": rec["region"]})
    nss = ["default", "kube-system", "kube-public", "kube-node-lease"] + (["cert-manager", "apigee-system", "apigee"] if apigee else [])
    for ns in nss:
        store.put("Namespace", ns, {"apiVersion": "v1", "kind": "Namespace",
                                    "metadata": meta(ns, None, {"kubernetes.io/metadata.name": ns}, created), "status": {"phase": "Active"}}, "", cluster)
    i = 0
    for ngname, ng in rec["nodegroups"].items():
        for _ in range(ng["scalingConfig"]["desiredSize"]):
            name = eks_node_name(cluster, i, rec["region"])
            store.put("Node", name, node_obj(cluster, name, i, created, 16, 4, ng["version"], rec["region"], ngname, ng["instanceTypes"][0]), "", cluster)
            i += 1

    def put(o):
        store.put(o["kind"], o["metadata"]["name"], o, o["metadata"].get("namespace", ""), cluster)

    big = env == "prod"
    wls = list(EKS_SYSTEM_WL) if apigee else [w for w in EKS_SYSTEM_WL if w[1] in ("coredns", "metrics-server")]
    if apigee:
        wls += [(k, n, s_, r[1] if big else r[0], im, a, b, u, c_) for k, n, s_, r, im, a, b, u, c_ in APIGEE_WL]
    for kind, name, ns, reps, image, req, lim, used, idle in wls:
        if name == "coredns" and rec["region"] != "eu-west-1":
            image = image.replace("eu-west-1", rec["region"])
        port = {"apigee-runtime": 8443, "apigee-ingressgateway": 8443, "apigee-cassandra-default": 9042, "coredns": 53}.get(name, 8080)
        ctr = container(name.replace("-default", ""), image, port, requests={"cpu": "100m" if idle < 100 else "500m", "memory": req}, limits={"memory": lim})
        o = workload(kind, name, ns, reps, [ctr], {"app": name}, {"lang": "apigee" if name.startswith("apigee") else "generic", "memory_mi": used, "idle_cpu_m": idle}, created)
        if ns == "apigee":
            o["spec"]["template"]["spec"]["serviceAccountName"] = name
        put(o)
        if name in ("apigee-runtime", "apigee-cassandra-default", "apigee-ingressgateway", "apigee-mart"):
            put(svc_obj(name, ns, port, port, created, "LoadBalancer" if name == "apigee-ingressgateway" else "ClusterIP"))
    put(svc_obj("kube-dns", "kube-system", 53, 53, created, selector={"app": "coredns"}))
    acct = rec["account"]
    sas = [("default", "default", None)]
    if apigee:
        lb = store.get("Service", "apigee-ingressgateway", "apigee", cluster)
        lb["metadata"]["annotations"] = {"service.beta.kubernetes.io/aws-load-balancer-type": "external",
                                         "service.beta.kubernetes.io/aws-load-balancer-nlb-target-type": "ip",
                                         "service.beta.kubernetes.io/aws-load-balancer-scheme": "internet-facing"}
        lb["status"] = {"loadBalancer": {"ingress": [{"hostname": eks_nlb_dns(cluster, rec["region"])}]}}
        put(lb)
        sas += [("apigee", "apigee-runtime", f"apigee-runtime-irsa-{cluster}"), ("apigee", "apigee-synchronizer", f"apigee-synchronizer-irsa-{cluster}"),
                ("apigee", "apigee-udca", None), ("apigee", "apigee-mart", None), ("apigee", "apigee-watcher", None), ("apigee", "default", None),
                ("kube-system", "aws-load-balancer-controller", f"aws-lbc-irsa-{cluster}"), ("kube-system", "external-dns", f"external-dns-irsa-{cluster}"),
                ("kube-system", "ebs-csi-controller-sa", f"ebs-csi-irsa-{cluster}")]
        put(secret_obj("apigee-datastore-default-creds", "apigee", {"jmx.user": "jmxuser", "jmx.password": pw()}, created))
        put(pvc_obj("cassandra-data-apigee-cassandra-default-0", "apigee", "100Gi" if big else "20Gi", created, "gp3"))
    for ns, sa, role in sas:
        ann = {"eks.amazonaws.com/role-arn": f"arn:aws:iam::{acct}:role/{role}"} if role else {}
        put({"apiVersion": "v1", "kind": "ServiceAccount", "metadata": meta(sa, ns, {}, created, ann)})


def seed_aws(store, vfs, username, uid):
    """Cuenta AWS de Tienda: EKS (con objetos de Kubernetes) y el resto de servicios (documento 'aws.world')."""
    rnd_state = random.getstate()
    random.seed(uid * 104729 + 2)
    created = ago_iso(86400 * 200)
    no_oidc = {"eks-pre", "eks-prod-sae1"}  # IRSA sin proveedor OIDC de IAM asociado: para practicar
    for name, (acct, region, version, nnodes) in EKS_CLUSTERS.items():
        rec = eks_cluster_record(name, acct, region, version, nnodes, created, oidc_associated=name not in no_oidc)
        store.put("cloud.eks", name, rec)
        seed_eks_kube(store, name, rec, created)
    for name in EKS_CLUSTERS:
        k8s.reconcile(store, name)
    store.put("aws.world", "world", aws_world(store))
    home = f"/home/{username}"
    if not vfs.isdir(f"{home}/.aws"):
        vfs.mkdir(f"{home}/.aws", parents=True, owner=username)
    if not vfs.exists(f"{home}/.aws/config"):
        vfs.write(f"{home}/.aws/config", AWS_CONFIG, owner=username, mode="600")
    random.setstate(rnd_state)


def migrate_world(conn, user, state):
    """Migración perezosa de mundos creados antes de AWS/EKS (revisión < 2). Devuelve True si cambió algo."""
    if (state.get("world_rev") or 1) >= WORLD_REV:
        return False
    store, vfs = Store(conn, user["id"]), VFS(conn, user["id"])
    conn.execute("BEGIN")
    try:
        if not store.get("cloud.eks", "eks-dev"):
            seed_aws(store, vfs, user["username"], user["id"])
        state.setdefault("aws", {"sso": {}})
        state["world_rev"] = WORLD_REV
        save_state(conn, user["id"], state)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return True


def _pol(*stmts):
    return {"Version": "2012-10-17", "Statement": [dict(Effect=e, Action=a, Resource=r) for e, a, r in stmts]}


def short_region(region):
    a, b, n = region.split("-")
    return f"{a}{b[0]}{n}"


def det_uuid(seed_text):
    h = sha(seed_text, 32)
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _jd(o, indent=None):
    import json
    return json.dumps(o, indent=indent)


def aws_world(store):
    """Recursos AWS (salvo EKS, que vive en cloud.eks). Cada recurso lleva _acct y _region ('global' para IAM/Route 53)."""
    P, N = AWS_PROD, AWS_NONPROD
    t0 = ago_iso(86400 * 200)
    W = {k: [] for k in ("vpcs", "subnets", "sgs", "natgws", "instances", "lbs", "tgs", "listeners", "zones", "records", "certs", "alarms",
                         "loggroups", "canaries", "restapis", "httpapis", "rds", "dbsnapshots", "buckets", "secrets", "kms", "ecr", "sfn",
                         "executions", "roles", "policies", "oidc", "users", "budgets")}
    regions = sorted({(acct, reg) for acct, reg, _, _ in EKS_CLUSTERS.values()})
    for name, (acct, region, version, _) in EKS_CLUSTERS.items():
        rec = store.get("cloud.eks", name)
        oc = rec["x-vpc-octet"]
        vpc = rec["resourcesVpcConfig"]["vpcId"]
        env = k8s.cluster_env(name)
        W["vpcs"].append({"_acct": acct, "_region": region, "VpcId": vpc, "CidrBlock": f"10.{oc}.0.0/16", "State": "available", "IsDefault": False,
                          "DhcpOptionsId": f"dopt-0{sha(vpc, 16)}", "InstanceTenancy": "default", "OwnerId": acct,
                          "Tags": [{"Key": "Name", "Value": f"vpc-{name}"}, {"Key": "env", "Value": env}]})
        for i, z in enumerate("abc"):
            avail = 12 if (name == "eks-prod" and z == "c") else 3900 + i * 17
            W["subnets"].append({"_acct": acct, "_region": region, "SubnetId": rec["resourcesVpcConfig"]["subnetIds"][i], "VpcId": vpc,
                                 "CidrBlock": f"10.{oc}.{i * 32 + 16 - 16}.0/19", "AvailabilityZone": f"{region}{z}",
                                 "AvailableIpAddressCount": avail, "MapPublicIpOnLaunch": False, "State": "available",
                                 "Tags": [{"Key": "Name", "Value": f"{name}-private-{region}{z}"}, {"Key": "kubernetes.io/role/internal-elb", "Value": "1"},
                                          {"Key": f"kubernetes.io/cluster/{name}", "Value": "shared"}]})
            W["subnets"].append({"_acct": acct, "_region": region, "SubnetId": f"subnet-0{sha(name + 'pub' + z, 16)}", "VpcId": vpc,
                                 "CidrBlock": f"10.{oc}.{200 + i}.0/24", "AvailabilityZone": f"{region}{z}", "AvailableIpAddressCount": 245,
                                 "MapPublicIpOnLaunch": True, "State": "available",
                                 "Tags": [{"Key": "Name", "Value": f"{name}-public-{region}{z}"}, {"Key": "kubernetes.io/role/elb", "Value": "1"}]})
        W["natgws"].append({"_acct": acct, "_region": region, "NatGatewayId": f"nat-0{sha(name + 'nat', 16)}", "VpcId": vpc, "State": "available",
                            "SubnetId": f"subnet-0{sha(name + 'puba', 16)}", "ConnectivityType": "public",
                            "NatGatewayAddresses": [{"PublicIp": f"52.{oc}.{int(sha(name, 2), 16)}.10", "PrivateIp": f"10.{oc}.200.10"}]})
        csg = rec["resourcesVpcConfig"]["clusterSecurityGroupId"]
        W["sgs"].append({"_acct": acct, "_region": region, "GroupId": csg, "GroupName": f"eks-cluster-sg-{name}-{sha(name, 8)}", "VpcId": vpc, "OwnerId": acct,
                         "Description": "EKS created security group applied to ENI that is attached to EKS Control Plane master nodes, as well as any managed workloads.",
                         "IpPermissions": [{"IpProtocol": "-1", "UserIdGroupPairs": [{"GroupId": csg}], "IpRanges": []}],
                         "IpPermissionsEgress": [{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}], "Tags": [{"Key": "Name", "Value": f"eks-cluster-sg-{name}"}]})
        W["sgs"].append({"_acct": acct, "_region": region, "GroupId": f"sg-0{sha(name + 'nlb', 16)}", "GroupName": f"k8s-apigee-ingress-{name}", "VpcId": vpc, "OwnerId": acct,
                         "Description": "[k8s] Managed SecurityGroup for apigee-ingressgateway",
                         "IpPermissions": [{"IpProtocol": "tcp", "FromPort": 443, "ToPort": 443, "IpRanges": [{"CidrIp": "0.0.0.0/0", "Description": "HTTPS"}]}],
                         "IpPermissionsEgress": [{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}], "Tags": []})
        # NLB del ingress de Apigee; los targets son los pods de apigee-ingressgateway (salud derivada del clúster)
        lbn = f"k8s-apigee-apigeein-{sha(name + 'nlb', 10)}"
        lb_arn = f"arn:aws:elasticloadbalancing:{region}:{acct}:loadbalancer/net/{lbn}/{sha(name + 'lbid', 16)}"
        W["lbs"].append({"_acct": acct, "_region": region, "LoadBalancerArn": lb_arn, "DNSName": eks_nlb_dns(name, region),
                         "CanonicalHostedZoneId": "Z2IFOLAFXWLO4F", "LoadBalancerName": lbn, "Scheme": "internet-facing", "VpcId": vpc,
                         "State": {"Code": "active"}, "Type": "network", "IpAddressType": "ipv4", "CreatedTime": t0,
                         "AvailabilityZones": [{"ZoneName": f"{region}{z}", "SubnetId": f"subnet-0{sha(name + 'pub' + z, 16)}"} for z in "abc"],
                         "x-cluster": name})
        tgn = f"k8s-apigee-ingress-{sha(name + 'tg', 10)}"
        tg_arn = f"arn:aws:elasticloadbalancing:{region}:{acct}:targetgroup/{tgn}/{sha(name + 'tgid', 16)}"
        W["tgs"].append({"_acct": acct, "_region": region, "TargetGroupArn": tg_arn, "TargetGroupName": tgn,
                         "Protocol": "TCP", "Port": 8443, "VpcId": vpc, "TargetType": "ip", "HealthCheckProtocol": "TCP", "HealthCheckPort": "traffic-port",
                         "HealthCheckIntervalSeconds": 10, "HealthyThresholdCount": 3, "UnhealthyThresholdCount": 3,
                         "LoadBalancerArns": [lb_arn], "x-cluster": name, "x-ns": "apigee", "x-app": "apigee-ingressgateway"})
        W["listeners"].append({"_acct": acct, "_region": region, "ListenerArn": lb_arn.replace(":loadbalancer/", ":listener/") + f"/{sha(name + 'lis', 16)}",
                               "LoadBalancerArn": lb_arn, "Port": 443, "Protocol": "TCP", "DefaultActions": [{"Type": "forward", "TargetGroupArn": tg_arn}]})
        W["loggroups"].append({"_acct": acct, "_region": region, "logGroupName": f"/aws/eks/{name}/cluster", "creationTime": t0,
                               "retentionInDays": 90 if env == "prod" else 7, "storedBytes": 812_334_112 if env == "prod" else 12_331_110, "x-kind": "eks", "x-cluster": name})
    for acct, region in regions:
        env_name = "prod" if acct == P else "nonprod"
        sr = short_region(region)
        W["instances"].append({"_acct": acct, "_region": region, "InstanceId": f"i-0{sha(acct + region + 'bastion', 16)}", "InstanceType": "t3.micro",
                               "State": {"Code": 16, "Name": "running"} if region == "eu-west-1" else {"Code": 80, "Name": "stopped"},
                               "PrivateIpAddress": f"10.9.{len(region)}.10", "PrivateDnsName": f"ip-10-9-{len(region)}-10.{region}.compute.internal",
                               "PublicIpAddress": f"54.{len(region) * 7}.{int(sha(acct, 2), 16)}.20" if region == "eu-west-1" else None,
                               "ImageId": "ami-0a2202cf4c36161a1", "LaunchTime": t0, "Placement": {"AvailabilityZone": f"{region}a"},
                               "SecurityGroups": [{"GroupName": "bastion-ssh", "GroupId": f"sg-0{sha(acct + region + 'bastion', 16)}"}],
                               "MetadataOptions": {"HttpTokens": "optional" if acct == N else "required", "HttpEndpoint": "enabled"},
                               "IamInstanceProfile": {"Arn": f"arn:aws:iam::{acct}:instance-profile/bastion"},
                               "Tags": [{"Key": "Name", "Value": f"bastion-{env_name}-{sr}"}, {"Key": "env", "Value": env_name}]})
        if region == "eu-west-1":
            W["sgs"].append({"_acct": acct, "_region": region, "GroupId": f"sg-0{sha(acct + region + 'bastion', 16)}", "GroupName": "bastion-ssh", "OwnerId": acct,
                             "VpcId": f"vpc-0{sha('vpc' + ('eks-prod' if acct == P else 'eks-dev'), 16)}", "Description": "SSH al bastion",
                             "IpPermissions": [{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22,
                                                "IpRanges": [{"CidrIp": "0.0.0.0/0", "Description": "temporal - quitar"} if acct == N else
                                                             {"CidrIp": "195.53.120.0/24", "Description": "oficina"}]}],
                             "IpPermissionsEgress": [{"IpProtocol": "-1", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}], "Tags": []})
        dom = "*.tienda.example.com" if acct == P else "*.nonprod.tienda.example.com"
        W["certs"].append({"_acct": acct, "_region": region, "CertificateArn": f"arn:aws:acm:{region}:{acct}:certificate/{det_uuid('cert' + acct + region)}",
                           "DomainName": dom, "SubjectAlternativeNames": [dom, dom[2:]],
                           "Status": "ISSUED", "Type": "AMAZON_ISSUED", "KeyAlgorithm": "RSA-2048", "RenewalEligibility": "ELIGIBLE", "Issuer": "Amazon",
                           "NotBefore": ago_iso(86400 * 120), "NotAfter": fut_iso(245), "CreatedAt": ago_iso(86400 * 120), "InUseBy": [],
                           "DomainValidationOptions": [{"DomainName": dom, "ValidationMethod": "DNS", "ValidationStatus": "SUCCESS",
                                                        "ResourceRecord": {"Name": f"_{sha(dom, 32)}.{dom[2:]}.", "Type": "CNAME", "Value": f"_{sha(dom + 'v', 32)}.acm-validations.aws."}}]})
        if region == "us-east-1":  # certificado importado a mano que caduca pronto (no se renueva solo)
            W["certs"][-1].update(Type="IMPORTED", RenewalEligibility="INELIGIBLE", Issuer="Sectigo RSA Domain Validation Secure Server CA", NotAfter=fut_iso(12),
                                  DomainValidationOptions=[])
        W["canaries"].append({"_acct": acct, "_region": region, "Name": f"api-health-{sr}"[:21], "Id": det_uuid("can" + acct + region),
                              "RuntimeVersion": "syn-nodejs-puppeteer-9.0", "Schedule": {"Expression": "rate(5 minutes)", "DurationInSeconds": 0},
                              "Status": {"State": "RUNNING"}, "SuccessRetentionPeriodInDays": 31, "FailureRetentionPeriodInDays": 31,
                              "ArtifactS3Location": f"cw-syn-results-{acct}-{region}/canary/{region}",
                              "x-url": f"https://api-{sr}.{dom[2:]}/v1/health", "x-cluster": next(n for n, v in EKS_CLUSTERS.items() if v[0] == acct and v[1] == region)})
    # listeners TLS de los NLB con el certificado ACM de su región
    for li in W["listeners"]:
        cert = next(c_ for c_ in W["certs"] if c_["_acct"] == li["_acct"] and c_["_region"] == li["_region"])
        li.update(Protocol="TLS", SslPolicy="ELBSecurityPolicy-TLS13-1-2-2021-06", Certificates=[{"CertificateArn": cert["CertificateArn"]}])
        cert["InUseBy"].append(li["LoadBalancerArn"])
    # Route 53
    W["zones"] = [{"_acct": P, "_region": "global", "Id": "/hostedzone/Z0" + sha("zpub", 12).upper(), "Name": "tienda.example.com.", "CallerReference": "tf-1",
                   "Config": {"Comment": "Zona pública", "PrivateZone": False}},
                  {"_acct": P, "_region": "global", "Id": "/hostedzone/Z0" + sha("zpriv", 12).upper(), "Name": "tienda.internal.", "CallerReference": "tf-2",
                   "Config": {"Comment": "Zona privada (VPC eks-prod)", "PrivateZone": True}},
                  {"_acct": N, "_region": "global", "Id": "/hostedzone/Z0" + sha("znp", 12).upper(), "Name": "nonprod.tienda.example.com.", "CallerReference": "tf-3",
                   "Config": {"Comment": "Delegada desde tienda.example.com", "PrivateZone": False}}]
    zp, zi, zn = (z["Id"] for z in W["zones"])

    def rr(zone, name, typ, value=None, alias=None, ttl=300, policy=None):
        r = {"x-zone": zone, "Name": name, "Type": typ}
        if policy:
            r.update(policy)
        if alias:
            r["AliasTarget"] = {"HostedZoneId": "Z2IFOLAFXWLO4F", "DNSName": alias + ".", "EvaluateTargetHealth": True}
        else:
            r["TTL"] = ttl
            r["ResourceRecords"] = [{"Value": v} for v in (value if isinstance(value, list) else [value])]
        return r
    W["records"] += [rr(zp, "tienda.example.com.", "NS", ["ns-1536.awsdns-00.co.uk.", "ns-0.awsdns-00.com.", "ns-1024.awsdns-00.org.", "ns-512.awsdns-00.net."], ttl=172800),
                     rr(zp, "tienda.example.com.", "SOA", "ns-1536.awsdns-00.co.uk. awsdns-hostmaster.amazon.com. 1 7200 900 1209600 86400", ttl=900),
                     rr(zp, "nonprod.tienda.example.com.", "NS", ["ns-1111.awsdns-11.org.", "ns-222.awsdns-27.com."], ttl=172800),
                     rr(zn, "nonprod.tienda.example.com.", "NS", ["ns-1111.awsdns-11.org.", "ns-222.awsdns-27.com."], ttl=172800),
                     rr(zi, "tienda.internal.", "NS", ["ns-0.awsdns-00.com."], ttl=172800)]
    for name, (acct, region, _, _) in EKS_CLUSTERS.items():
        if acct == P:
            sr = short_region(region)
            W["records"].append(rr(zp, f"api-{sr}.tienda.example.com.", "A", alias=eks_nlb_dns(name, region)))
            W["records"].append(rr(zp, "api.tienda.example.com.", "A", alias=eks_nlb_dns(name, region), policy={"SetIdentifier": sr, "Region": region}))
    W["records"] += [rr(zn, "api-euw1.nonprod.tienda.example.com.", "A", alias=eks_nlb_dns("eks-dev", "eu-west-1")),
                     rr(zn, "api-pre.nonprod.tienda.example.com.", "CNAME", eks_nlb_dns("eks-pre", "eu-west-1"), ttl=60),
                     rr(zi, "rds-tienda.tienda.internal.", "CNAME", "tienda-prod.c9akciq32.eu-west-1.rds.amazonaws.com", ttl=60),
                     rr(zp, "_acme-challenge.tienda.example.com.", "TXT", '"q8x2-0a1b"', ttl=60)]
    # CloudWatch
    pager = "arn:aws:sns:{r}:" + P + ":oncall-pager"
    W["alarms"] = [
        {"_acct": P, "_region": "eu-west-1", "AlarmName": "eks-prod-apigee-unhealthy-targets", "MetricName": "UnHealthyHostCount", "Namespace": "AWS/NetworkELB",
         "Statistic": "Maximum", "Period": 60, "EvaluationPeriods": 3, "Threshold": 0.0, "ComparisonOperator": "GreaterThanThreshold", "StateValue": "OK",
         "StateReason": "Threshold Crossed: 3 datapoints [0.0, 0.0, 0.0] were not greater than the threshold (0.0).", "AlarmActions": [pager.format(r="eu-west-1")],
         "Dimensions": [{"Name": "LoadBalancer", "Value": "net/k8s-apigee-apigeein-" + sha("eks-prodnlb", 10)}], "ActionsEnabled": True},
        {"_acct": P, "_region": "eu-west-1", "AlarmName": "rds-tienda-prod-cpu-high", "MetricName": "CPUUtilization", "Namespace": "AWS/RDS", "Statistic": "Average",
         "Period": 300, "EvaluationPeriods": 3, "Threshold": 80.0, "ComparisonOperator": "GreaterThanThreshold", "StateValue": "OK", "StateReason": "",
         "AlarmActions": [pager.format(r="eu-west-1")], "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": "tienda-prod"}], "ActionsEnabled": True},
        {"_acct": P, "_region": "eu-west-1", "AlarmName": "rds-tienda-prod-free-storage-low", "MetricName": "FreeStorageSpace", "Namespace": "AWS/RDS", "Statistic": "Minimum",
         "Period": 300, "EvaluationPeriods": 1, "Threshold": 21474836480.0, "ComparisonOperator": "LessThanThreshold", "StateValue": "ALARM",
         "StateReason": "Threshold Crossed: 1 datapoint [1.89E10 (17/12/26 06:00:00)] was less than the threshold (2.147483648E10).",
         "AlarmActions": [pager.format(r="eu-west-1")], "Dimensions": [{"Name": "DBInstanceIdentifier", "Value": "tienda-prod"}], "ActionsEnabled": True},
        {"_acct": P, "_region": "us-east-1", "AlarmName": "canary-api-health-use1", "MetricName": "SuccessPercent", "Namespace": "CloudWatchSynthetics",
         "Statistic": "Average", "Period": 300, "EvaluationPeriods": 1, "Threshold": 90.0, "ComparisonOperator": "LessThanThreshold", "StateValue": "OK", "StateReason": "",
         "AlarmActions": [pager.format(r="us-east-1")], "Dimensions": [{"Name": "CanaryName", "Value": "api-health-use1"}], "ActionsEnabled": True},
        {"_acct": P, "_region": "eu-west-1", "AlarmName": "sfn-order-fulfillment-failed", "MetricName": "ExecutionsFailed", "Namespace": "AWS/States", "Statistic": "Sum",
         "Period": 300, "EvaluationPeriods": 1, "Threshold": 0.0, "ComparisonOperator": "GreaterThanThreshold", "StateValue": "INSUFFICIENT_DATA", "StateReason": "Insufficient Data",
         "AlarmActions": [], "ActionsEnabled": False,
         "Dimensions": [{"Name": "StateMachineArn", "Value": f"arn:aws:states:eu-west-1:{P}:stateMachine:order-fulfillment"}]},
    ]
    W["loggroups"] += [
        {"_acct": P, "_region": "eu-west-1", "logGroupName": "/aws/rds/instance/tienda-prod/postgresql", "creationTime": t0, "retentionInDays": 30, "storedBytes": 41_223_112, "x-kind": "rds"},
        {"_acct": P, "_region": "eu-west-1", "logGroupName": "/aws/apigateway/tienda-http-api", "creationTime": t0, "retentionInDays": 14, "storedBytes": 91_223_311, "x-kind": "apigw"},
        {"_acct": P, "_region": "eu-west-1", "logGroupName": "/aws/vendedlogs/states/order-fulfillment", "creationTime": t0, "retentionInDays": 30, "storedBytes": 2_223_311, "x-kind": "sfn"},
        {"_acct": P, "_region": "eu-west-1", "logGroupName": "/apigee/hybrid/runtime", "creationTime": t0, "retentionInDays": None, "storedBytes": 3_912_334_112, "x-kind": "apigee"},
        {"_acct": N, "_region": "eu-west-1", "logGroupName": "/aws/lambda/tienda-thumbnailer", "creationTime": t0, "retentionInDays": None, "storedBytes": 1_120_334, "x-kind": "lambda"},
    ]
    # API Gateway (REST legacy + HTTP API con autorizador JWT de Keycloak)
    W["restapis"] = [{"_acct": P, "_region": "eu-west-1", "id": sha("rest", 10), "name": "tienda-legacy-api", "createdDate": t0, "apiKeySource": "HEADER",
                      "endpointConfiguration": {"types": ["REGIONAL"]}, "description": "API REST v1 (legacy, migrando a Apigee)",
                      "x-resources": [{"id": sha("r0", 10), "path": "/"}, {"id": sha("r1", 10), "parentId": sha("r0", 10), "pathPart": "orders", "path": "/orders",
                                                                           "resourceMethods": {"GET": {}, "POST": {}}},
                                      {"id": sha("r2", 10), "parentId": sha("r1", 10), "pathPart": "{id}", "path": "/orders/{id}", "resourceMethods": {"GET": {}}}],
                      "x-stages": [{"stageName": "prod", "deploymentId": sha("dep", 6), "tracingEnabled": False, "createdDate": t0,
                                    "methodSettings": {"*/*": {"throttlingRateLimit": 100.0, "throttlingBurstLimit": 200, "loggingLevel": "ERROR", "metricsEnabled": True}}}]}]
    W["httpapis"] = [{"_acct": P, "_region": "eu-west-1", "ApiId": sha("http", 10), "Name": "tienda-http-api", "ProtocolType": "HTTP",
                      "ApiEndpoint": f"https://{sha('http', 10)}.execute-api.eu-west-1.amazonaws.com", "CreatedDate": t0, "RouteSelectionExpression": "$request.method $request.path",
                      "x-routes": [{"RouteId": sha("rt1", 7), "RouteKey": "GET /v2/orders", "AuthorizationType": "JWT", "AuthorizerId": sha("auth", 6),
                                    "AuthorizationScopes": ["orders:read"], "Target": "integrations/" + sha("int1", 7)},
                                   {"RouteId": sha("rt2", 7), "RouteKey": "POST /v2/payments", "AuthorizationType": "JWT", "AuthorizerId": sha("auth", 6),
                                    "AuthorizationScopes": ["payments:write"], "Target": "integrations/" + sha("int1", 7)},
                                   {"RouteId": sha("rt3", 7), "RouteKey": "GET /v2/health", "AuthorizationType": "NONE", "Target": "integrations/" + sha("int1", 7)}],
                      "x-integrations": [{"IntegrationId": sha("int1", 7), "IntegrationType": "HTTP_PROXY", "IntegrationMethod": "ANY",
                                          "IntegrationUri": "https://api-euw1.tienda.example.com/{proxy}", "PayloadFormatVersion": "1.0", "TimeoutInMillis": 29000}],
                      "x-authorizers": [{"AuthorizerId": sha("auth", 6), "AuthorizerType": "JWT", "Name": "keycloak-jwt", "IdentitySource": ["$request.header.Authorization"],
                                         "JwtConfiguration": {"Audience": ["tienda-api"], "Issuer": "https://sso.tienda.example.com/realms/tienda"}}],
                      "x-stages": [{"StageName": "$default", "AutoDeploy": True, "CreatedDate": t0, "DefaultRouteSettings": {"ThrottlingBurstLimit": 500, "ThrottlingRateLimit": 1000.0},
                                    "AccessLogSettings": {"DestinationArn": f"arn:aws:logs:eu-west-1:{P}:log-group:/aws/apigateway/tienda-http-api"}}]}]
    # RDS
    for acct, ident, eng, ver, cls, multi, stor in ((P, "tienda-prod", "postgres", "15.5", "db.r6g.large", True, 200), (N, "tienda-pre", "postgres", "15.5", "db.t4g.medium", False, 50),
                                                    (P, "keycloak-prod", "postgres", "14.11", "db.t4g.medium", True, 50), (N, "tienda-dev", "mysql", "8.0.36", "db.t4g.small", False, 20)):
        W["rds"].append({"_acct": acct, "_region": "eu-west-1", "DBInstanceIdentifier": ident, "DBInstanceClass": cls, "Engine": eng, "EngineVersion": ver,
                         "DBInstanceStatus": "available", "MasterUsername": "tienda_admin", "DBName": "tienda",
                         "Endpoint": {"Address": f"{ident}.c9akciq32.eu-west-1.rds.amazonaws.com", "Port": 5432 if eng == "postgres" else 3306},
                         "AllocatedStorage": stor, "StorageType": "gp3", "MultiAZ": multi, "AvailabilityZone": "eu-west-1a", "SecondaryAvailabilityZone": "eu-west-1b" if multi else None,
                         "BackupRetentionPeriod": 7 if acct == P else 1, "PreferredBackupWindow": "02:00-02:30", "PreferredMaintenanceWindow": "sun:03:00-sun:04:00",
                         "StorageEncrypted": acct == P, "KmsKeyId": f"arn:aws:kms:eu-west-1:{acct}:key/{det_uuid('kms' + acct + 'tienda-prod')}" if acct == P else None,
                         "PubliclyAccessible": ident == "tienda-dev", "DeletionProtection": acct == P, "AutoMinorVersionUpgrade": True,
                         "PerformanceInsightsEnabled": acct == P, "InstanceCreateTime": t0, "DBInstanceArn": f"arn:aws:rds:eu-west-1:{acct}:db:{ident}",
                         "VpcSecurityGroups": [{"VpcSecurityGroupId": f"sg-0{sha(ident + 'rds', 16)}", "Status": "active"}], "x-free-gb": 17.6 if ident == "tienda-prod" else stor * 0.6})
        for d in (1, 2, 3):
            W["dbsnapshots"].append({"_acct": acct, "_region": "eu-west-1", "DBSnapshotIdentifier": f"rds:{ident}-{ago_iso(86400 * d)[:10]}-02-05",
                                     "DBInstanceIdentifier": ident, "SnapshotCreateTime": ago_iso(86400 * d - 7500), "Engine": eng, "AllocatedStorage": stor,
                                     "Status": "available", "SnapshotType": "automated", "Encrypted": acct == P, "PercentProgress": 100})
    W["dbsnapshots"].append({"_acct": P, "_region": "eu-west-1", "DBSnapshotIdentifier": "tienda-prod-pre-upgrade-15", "DBInstanceIdentifier": "tienda-prod",
                             "SnapshotCreateTime": ago_iso(86400 * 60), "Engine": "postgres", "AllocatedStorage": 200, "Status": "available", "SnapshotType": "manual",
                             "Encrypted": True, "PercentProgress": 100})
    # S3
    for acct, b, ver, enc, pub in ((P, "tienda-prod-backups", "Enabled", "aws:kms", False), (P, "tienda-prod-logs", "Suspended", "AES256", False),
                                   (P, "tienda-velero-backups", "Enabled", "aws:kms", False), (N, "tienda-terraform-state", "Enabled", "AES256", False),
                                   (N, "tienda-nonprod-artifacts", None, "AES256", False), (N, "tienda-static-assets-dev", None, None, True)):
        objs = {}
        if b == "tienda-prod-backups":
            objs = {f"rds/tienda-prod/{ago_iso(86400 * d)[:10]}.dump.gz": 1_831_224_000 + d * 1000 for d in range(1, 6)}
            objs.update({f"mysql/aks-prod/tienda-{ago_iso(86400 * d)[:10]}.sql.gz": 41_220_000 + d for d in range(1, 4)})
        elif b == "tienda-velero-backups":
            objs = {f"backups/daily-{ago_iso(86400 * d)[:10].replace('-', '')}020000/velero-backup.json": 4_122 for d in range(1, 4)}
        elif b == "tienda-terraform-state":
            objs = {"platform/eks/terraform.tfstate": 381_223, "platform/network/terraform.tfstate": 120_445, "apigee/terraform.tfstate": 98_112}
        elif b == "tienda-prod-logs":
            objs = {f"alb/AWSLogs/{P}/elasticloadbalancing/eu-west-1/2026/12/1{d}/log.gz": 3_123_000 for d in range(0, 6)}
        elif b == "tienda-static-assets-dev":
            objs = {"index.html": 2_312, "assets/app.js": 812_331}
        W["buckets"].append({"_acct": acct, "_region": "eu-west-1", "Name": b, "CreationDate": t0, "Versioning": ver, "Encryption": enc,
                             "PublicAccessBlock": not pub,
                             "Policy": _jd({"Version": "2012-10-17", "Statement": [{"Sid": "PublicRead", "Effect": "Allow", "Principal": "*", "Action": "s3:GetObject",
                                                                                     "Resource": f"arn:aws:s3:::{b}/*"}]}) if pub else None,
                             "Objects": {k: {"Size": v, "LastModified": ago_iso(86400), "ETag": '"' + sha(k, 32) + '"', "StorageClass": "STANDARD"} for k, v in objs.items()}})
    # Secrets Manager / KMS
    for acct, nm, val, rot in ((P, "prod/tienda/rds-master", {"username": "tienda_admin", "password": pw(24), "host": "tienda-prod.c9akciq32.eu-west-1.rds.amazonaws.com", "port": 5432}, True),
                               (P, "prod/apigee/synchronizer-sa", {"type": "service_account", "project_id": "tienda-apigee", "private_key_id": sha("pk", 40)}, False),
                               (P, "prod/keycloak/admin", {"username": "admin", "password": pw(20)}, False),
                               (N, "nonprod/tienda/rds-master", {"username": "tienda_admin", "password": pw(24)}, False),
                               (N, "nonprod/github/deploy-token", "ghp_" + pw(36), False)):
        W["secrets"].append({"_acct": acct, "_region": "eu-west-1", "ARN": f"arn:aws:secretsmanager:eu-west-1:{acct}:secret:{nm}-{pw(6)}", "Name": nm,
                             "RotationEnabled": rot, "RotationRules": {"AutomaticallyAfterDays": 30} if rot else None, "LastChangedDate": ago_iso(86400 * (20 if rot else 400)),
                             "LastRotatedDate": ago_iso(86400 * 20) if rot else None, "KmsKeyId": f"alias/tienda-{'prod' if acct == P else 'nonprod'}",
                             "CreatedDate": t0, "Description": "",
                             "Versions": [{"VersionId": det_uuid(nm), "Stages": ["AWSCURRENT"], "Value": val if isinstance(val, str) else _jd(val), "CreatedDate": ago_iso(86400 * 20)}]})
    for acct in (P, N):
        for alias, rot in ((f"tienda-{'prod' if acct == P else 'nonprod'}", acct == P), ("eks-secrets", False)):
            kid = det_uuid("kms" + acct + alias)
            W["kms"].append({"_acct": acct, "_region": "eu-west-1", "KeyId": kid, "Arn": f"arn:aws:kms:eu-west-1:{acct}:key/{kid}",
                             "Alias": f"alias/{alias}", "KeyState": "Enabled", "KeyUsage": "ENCRYPT_DECRYPT", "KeySpec": "SYMMETRIC_DEFAULT", "KeyManager": "CUSTOMER",
                             "Description": f"CMK {alias}", "CreationDate": t0, "RotationEnabled": rot, "Enabled": True, "Origin": "AWS_KMS", "MultiRegion": False})
    # ECR (espejo de registry.tienda.io + Apigee)
    for acct in (P, N):
        for repo in ("tienda/php-api", "tienda/webapp", "tienda/go-orders", "tienda/go-payments", "apigee/apigee-runtime"):
            src = store.get("registry.repo", "registry.tienda.io/" + repo.split("/")[1]) or {"tags": {"1.12.1": {"digest": "sha256:" + sha(repo, 64), "pushed": t0, "size_mb": 410}}}
            W["ecr"].append({"_acct": acct, "_region": "eu-west-1", "repositoryName": repo, "registryId": acct,
                             "repositoryArn": f"arn:aws:ecr:eu-west-1:{acct}:repository/{repo}", "repositoryUri": f"{acct}.dkr.ecr.eu-west-1.amazonaws.com/{repo}",
                             "createdAt": t0, "imageTagMutability": "IMMUTABLE" if acct == P else "MUTABLE", "imageScanningConfiguration": {"scanOnPush": acct == P},
                             "encryptionConfiguration": {"encryptionType": "AES256"},
                             "images": [{"imageTags": [t], "imageDigest": v["digest"], "imagePushedAt": v["pushed"], "imageSizeInBytes": v.get("size_mb", 100) * 1048576,
                                         "x-findings": {"CRITICAL": 1 if (repo.endswith("php-api") and t.startswith("1.7")) else 0,
                                                        "HIGH": int(sha(repo + t, 2), 16) % 4, "MEDIUM": int(sha(t, 2), 16) % 9}}
                                        for t, v in src["tags"].items()]})
    # Step Functions
    W["sfn"] = [{"_acct": P, "_region": "eu-west-1", "stateMachineArn": f"arn:aws:states:eu-west-1:{P}:stateMachine:order-fulfillment", "name": "order-fulfillment",
                 "type": "STANDARD", "creationDate": t0, "status": "ACTIVE", "roleArn": f"arn:aws:iam::{P}:role/sfn-order-fulfillment",
                 "loggingConfiguration": {"level": "ERROR", "includeExecutionData": False},
                 "definition": _jd({"Comment": "Pedido -> pago -> envío", "StartAt": "ValidateOrder", "States": {
                     "ValidateOrder": {"Type": "Task", "Resource": "arn:aws:states:::lambda:invoke", "Parameters": {"FunctionName": "validate-order", "Payload.$": "$"}, "Next": "ChargePayment",
                                       "Catch": [{"ErrorEquals": ["ValidationError"], "Next": "OrderRejected"}]},
                     "ChargePayment": {"Type": "Task", "Resource": "arn:aws:states:::http:invoke", "Parameters": {"ApiEndpoint": "https://api.tienda.example.com/v1/payments", "Method": "POST"},
                                       "Retry": [{"ErrorEquals": ["States.Timeout", "States.TaskFailed"], "IntervalSeconds": 2, "MaxAttempts": 3, "BackoffRate": 2.0}], "Next": "ShipOrder"},
                     "ShipOrder": {"Type": "Task", "Resource": "arn:aws:states:::sqs:sendMessage",
                                   "Parameters": {"QueueUrl": f"https://sqs.eu-west-1.amazonaws.com/{P}/shipping", "MessageBody.$": "$"}, "End": True},
                     "OrderRejected": {"Type": "Fail", "Error": "OrderRejected", "Cause": "Pedido no válido"}}}, indent=2)},
                {"_acct": P, "_region": "eu-west-1", "stateMachineArn": f"arn:aws:states:eu-west-1:{P}:stateMachine:nightly-db-snapshot", "name": "nightly-db-snapshot",
                 "type": "STANDARD", "creationDate": t0, "status": "ACTIVE", "roleArn": f"arn:aws:iam::{P}:role/sfn-db-snapshot",
                 "loggingConfiguration": {"level": "OFF", "includeExecutionData": False},
                 "definition": _jd({"StartAt": "CreateSnapshot", "States": {"CreateSnapshot": {"Type": "Task", "Resource": "arn:aws:states:::aws-sdk:rds:createDBSnapshot",
                                                                                               "Parameters": {"DbInstanceIdentifier": "tienda-prod", "DbSnapshotIdentifier.$": "$.name"},
                                                                                               "End": True}}}, indent=2)}]
    for i in range(1, 6):
        st = "FAILED" if i == 2 else "SUCCEEDED"
        W["executions"].append({"_acct": P, "_region": "eu-west-1", "executionArn": f"arn:aws:states:eu-west-1:{P}:execution:order-fulfillment:{det_uuid('ex' + str(i))}",
                                "stateMachineArn": f"arn:aws:states:eu-west-1:{P}:stateMachine:order-fulfillment", "name": det_uuid("ex" + str(i)), "status": st,
                                "startDate": ago_iso(3600 * i), "stopDate": ago_iso(3600 * i - 4), "input": _jd({"orderId": 1000 + i, "total": 49.9}),
                                "output": None if st == "FAILED" else _jd({"orderId": 1000 + i, "shipped": True}),
                                "x-failed-state": "ChargePayment" if st == "FAILED" else None,
                                "error": "States.TaskFailed" if st == "FAILED" else None, "cause": "HTTP 503 from https://api.tienda.example.com/v1/payments" if st == "FAILED" else None})
    # IAM
    aws_managed = {
        "AdministratorAccess": _pol(("Allow", "*", "*")), "ReadOnlyAccess": _pol(("Allow", ["*:Describe*", "*:Get*", "*:List*"], "*")),
        "AmazonEKSClusterPolicy": _pol(("Allow", ["ec2:*", "elasticloadbalancing:*", "kms:DescribeKey"], "*")),
        "AmazonEKSWorkerNodePolicy": _pol(("Allow", ["ec2:Describe*", "eks:DescribeCluster"], "*")),
        "AmazonEKS_CNI_Policy": _pol(("Allow", ["ec2:AssignPrivateIpAddresses", "ec2:AttachNetworkInterface", "ec2:CreateNetworkInterface", "ec2:Describe*"], "*")),
        "AmazonEC2ContainerRegistryReadOnly": _pol(("Allow", ["ecr:GetAuthorizationToken", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:Describe*", "ecr:List*"], "*")),
        "service-role/AmazonEBSCSIDriverPolicy": _pol(("Allow", ["ec2:CreateVolume", "ec2:AttachVolume", "ec2:DetachVolume", "ec2:DeleteVolume", "ec2:CreateSnapshot", "ec2:Describe*"], "*")),
        "AmazonS3ReadOnlyAccess": _pol(("Allow", ["s3:Get*", "s3:List*"], "*")), "AmazonS3FullAccess": _pol(("Allow", "s3:*", "*")),
        "SecretsManagerReadWrite": _pol(("Allow", "secretsmanager:*", "*")), "CloudWatchAgentServerPolicy": _pol(("Allow", ["cloudwatch:PutMetricData", "logs:*"], "*")),
        "AmazonRoute53FullAccess": _pol(("Allow", "route53:*", "*")), "AWSStepFunctionsFullAccess": _pol(("Allow", "states:*", "*")),
    }
    for acct in (P, N):
        for n_, doc in aws_managed.items():
            W["policies"].append({"_acct": acct, "_region": "global", "PolicyName": n_.split("/")[-1], "Arn": f"arn:aws:iam::aws:policy/{n_}",
                                  "Path": "/service-role/" if "/" in n_ else "/", "Scope": "AWS", "DefaultVersionId": "v1", "CreateDate": "2015-02-06T18:39:46Z",
                                  "IsAttachable": True, "Document": doc})
        local = {
            "ExternalDNSRoute53": _pol(("Allow", ["route53:ChangeResourceRecordSets"], "arn:aws:route53:::hostedzone/*"), ("Allow", ["route53:ListHostedZones", "route53:ListResourceRecordSets"], "*")),
            "ApigeeSecretsRead": _pol(("Allow", ["secretsmanager:GetSecretValue", "secretsmanager:DescribeSecret"], f"arn:aws:secretsmanager:*:{acct}:secret:*/apigee/*"), ("Allow", "kms:Decrypt", "*")),
            "VeleroBackup": _pol(("Allow", ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket"], ["arn:aws:s3:::tienda-velero-backups", "arn:aws:s3:::tienda-velero-backups/*"]),
                                 ("Allow", ["ec2:CreateSnapshot", "ec2:DescribeSnapshots", "ec2:DescribeVolumes"], "*")),
            "AWSLoadBalancerControllerIAMPolicy": _pol(("Allow", ["elasticloadbalancing:*", "ec2:Describe*", "ec2:AuthorizeSecurityGroupIngress", "acm:ListCertificates", "acm:DescribeCertificate"], "*")),
            "DenyProdDataDelete": _pol(("Deny", ["rds:DeleteDBInstance", "s3:DeleteBucket", "kms:ScheduleKeyDeletion"], "*")),
            "GitHubActionsDeploy": _pol(("Allow", ["ecr:*", "eks:DescribeCluster"], "*")),
        }
        for n_, doc in local.items():
            W["policies"].append({"_acct": acct, "_region": "global", "PolicyName": n_, "Arn": f"arn:aws:iam::{acct}:policy/{n_}", "Path": "/", "Scope": "Local",
                                  "DefaultVersionId": "v1", "CreateDate": t0, "IsAttachable": True, "Document": doc})

        def role(name, trust, attached, path="/", desc=""):
            W["roles"].append({"_acct": acct, "_region": "global", "RoleName": name, "RoleId": "AROA" + sha(acct + name, 17).upper(), "Path": path,
                               "Arn": f"arn:aws:iam::{acct}:role{path}{name}", "CreateDate": t0, "MaxSessionDuration": 3600, "Description": desc,
                               "AssumeRolePolicyDocument": trust, "AttachedPolicies": attached, "InlinePolicies": {}})

        def svc_trust(svc):
            return {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Service": svc}, "Action": "sts:AssumeRole"}]}

        def irsa_trust(cluster, ns, sa):
            rec = store.get("cloud.eks", cluster)
            iss = f"oidc.eks.{rec['region']}.amazonaws.com/id/{rec['oidcId']}"
            return {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Federated": f"arn:aws:iam::{acct}:oidc-provider/{iss}"},
                                                            "Action": "sts:AssumeRoleWithWebIdentity",
                                                            "Condition": {"StringEquals": {f"{iss}:sub": f"system:serviceaccount:{ns}:{sa}", f"{iss}:aud": "sts.amazonaws.com"}}}]}
        saml = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Federated": f"arn:aws:iam::{acct}:saml-provider/AWSSSO_{sha(acct, 16)}_DO_NOT_DELETE"},
                                                        "Action": ["sts:AssumeRoleWithSAML", "sts:TagSession"]}]}
        sso = "/aws-reserved/sso.amazonaws.com/eu-west-1/"
        role(f"AWSReservedSSO_PlatformEngineer_{sha(acct, 16)}", saml,
             ["arn:aws:iam::aws:policy/AdministratorAccess"] + ([f"arn:aws:iam::{acct}:policy/DenyProdDataDelete"] if acct == P else []), sso, "IAM Identity Center: PlatformEngineer")
        role(f"AWSReservedSSO_ReadOnly_{sha(acct + 'ro', 16)}", saml, ["arn:aws:iam::aws:policy/ReadOnlyAccess"], sso, "IAM Identity Center: ReadOnly")
        role(f"AWSReservedSSO_Developer_{sha(acct + 'dev', 16)}", saml,
             ["arn:aws:iam::aws:policy/ReadOnlyAccess"] + (["arn:aws:iam::aws:policy/AmazonS3FullAccess"] if acct == N else []), sso, "IAM Identity Center: Developer")
        role("eks-cluster-role", svc_trust("eks.amazonaws.com"), ["arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"])
        role("eks-node-role", svc_trust("ec2.amazonaws.com"), ["arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy", "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",
                                                               "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"])
        gh = {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Principal": {"Federated": f"arn:aws:iam::{acct}:oidc-provider/token.actions.githubusercontent.com"},
                                                      "Action": "sts:AssumeRoleWithWebIdentity",
                                                      "Condition": {"StringEquals": {"token.actions.githubusercontent.com:aud": "sts.amazonaws.com"},
                                                                    "StringLike": {"token.actions.githubusercontent.com:sub": "repo:tienda/*:ref:refs/heads/main"}}}]}
        role("github-actions-deploy", gh, [f"arn:aws:iam::{acct}:policy/GitHubActionsDeploy"], desc="OIDC de GitHub Actions (sin access keys)")
        if acct == P:
            role("sfn-order-fulfillment", svc_trust("states.amazonaws.com"), ["arn:aws:iam::aws:policy/AWSStepFunctionsFullAccess"])
            role("sfn-db-snapshot", svc_trust("states.amazonaws.com"), [])
        for cl, (cacct, _, _, _) in EKS_CLUSTERS.items():
            if cacct != acct:
                continue
            role(f"apigee-runtime-irsa-{cl}", irsa_trust(cl, "apigee", "apigee-runtime"), [f"arn:aws:iam::{acct}:policy/ApigeeSecretsRead"])
            role(f"apigee-synchronizer-irsa-{cl}", irsa_trust(cl, "apigee", "apigee-synchronizer"), [f"arn:aws:iam::{acct}:policy/ApigeeSecretsRead"])
            role(f"aws-lbc-irsa-{cl}", irsa_trust(cl, "kube-system", "aws-load-balancer-controller"), [f"arn:aws:iam::{acct}:policy/AWSLoadBalancerControllerIAMPolicy"])
            role(f"external-dns-irsa-{cl}", irsa_trust(cl, "kube-system", "external-dns"), [f"arn:aws:iam::{acct}:policy/ExternalDNSRoute53"])
            role(f"ebs-csi-irsa-{cl}", irsa_trust(cl, "kube-system", "ebs-csi-controller-sa"), ["arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"])
        W["oidc"].append({"_acct": acct, "_region": "global", "Url": "token.actions.githubusercontent.com", "ClientIDList": ["sts.amazonaws.com"],
                          "ThumbprintList": ["6938fd4d98bab03faadb97b34396831e3780aea1"], "CreateDate": t0})
        for cl, (cacct, reg, _, _) in EKS_CLUSTERS.items():
            rec = store.get("cloud.eks", cl)
            if cacct == acct and rec["oidcAssociated"]:
                W["oidc"].append({"_acct": acct, "_region": "global", "Url": f"oidc.eks.{reg}.amazonaws.com/id/{rec['oidcId']}", "ClientIDList": ["sts.amazonaws.com"],
                                  "ThumbprintList": ["9e99a48a9960b14926bb7f3b02e22da2b0ab7280"], "CreateDate": t0})
        uname = "terraform-ci" if acct == N else "breakglass-admin"
        W["users"].append({"_acct": acct, "_region": "global", "UserName": uname, "UserId": "AIDA" + sha(acct + "u", 17).upper(), "Path": "/",
                           "Arn": f"arn:aws:iam::{acct}:user/{uname}", "CreateDate": ago_iso(86400 * 700),
                           "AttachedPolicies": ["arn:aws:iam::aws:policy/AdministratorAccess"],
                           "AccessKeys": [{"UserName": uname, "AccessKeyId": "AKIA" + sha(acct + "k", 16).upper(), "Status": "Active",
                                           "CreateDate": ago_iso(86400 * (612 if acct == N else 30))}]})
        W["budgets"].append({"_acct": acct, "_region": "global", "BudgetName": f"tienda-{'prod' if acct == P else 'nonprod'}-monthly", "BudgetType": "COST", "TimeUnit": "MONTHLY",
                             "BudgetLimit": {"Amount": "18000.0" if acct == P else "4000.0", "Unit": "USD"}})
    return W
