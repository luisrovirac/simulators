"""Crea el 'mundo' inicial de un usuario: 6 clústeres (AKS/GKE x dev/pre/prod), datastores,
observabilidad, registry, nube, repos git y overlays Kustomize."""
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

K8S_VERSION = {"aks": "v1.29.4", "gke": "v1.29.6-gke.1038000"}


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


def node_obj(cluster, name, idx, created, mem_gi, cpu):
    prov = k8s.cluster_provider(cluster)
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
        state = {
            "contexts": ["aks-dev", "gke-dev"], "current_context": "aks-dev",
            "ns_by_ctx": {}, "cwd": f"/home/{username}", "env": {}, "aliases": {},
            "host_stack": [], "port_forwards": [], "docker_logins": [], "next_job": 1,
            "az": {"logged_in": False, "subscription": "tienda-sub-001"},
            "gcloud": {"logged_in": False, "project": None, "account": None},
            "active_incident": None, "last_rc": 0, "crontab": "",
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
    for c_ in state["contexts"]:
        server = f"https://{c_}-dns-{sha(c_, 8)}.hcp.westeurope.azmk8s.io:443" if c_.startswith("aks") else f"https://34.{len(c_) * 7}.{sha(c_, 2).__len__() * 40}.{len(c_) * 9}"
        lines += [f"- cluster:", f"    certificate-authority-data: DATA+OMITTED", f"    server: {server}", f"  name: {c_}"]
    lines.append("contexts:")
    for c_ in state["contexts"]:
        ns = state.get("ns_by_ctx", {}).get(c_)
        lines += ["- context:", f"    cluster: {c_}", f"    user: clusterUser_{c_}"] + ([f"    namespace: {ns}"] if ns else []) + [f"  name: {c_}"]
    lines += [f"current-context: {state['current_context']}", "kind: Config", "preferences: {}", "users:"]
    for c_ in state["contexts"]:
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
