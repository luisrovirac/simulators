"""Clouds: az (AKS/ACR y el resto de la suscripción) y gcloud/gsutil (GKE, Artifact Registry, compute, IAM, datos...)."""
import fnmatch
import json

from . import command
from .. import k8s
from ..util import Fail, Result, ago_iso, parse_flags, table, sha, now_iso
from .linux import join

A = "Cloud (Azure / GCP)"


def _add_context(sess, ctx):
    st = sess.state
    new = ctx not in st["contexts"]
    if new:
        st["contexts"].append(ctx)
    st["current_context"] = ctx
    sess.save()
    from ..seed import write_kubeconfig
    write_kubeconfig(sess.wvfs(), sess.username, st)
    return new


def _resize_nodes(sess, cluster, count):
    from ..seed import node_obj
    prov = k8s.cluster_provider(cluster)
    # clústeres con varios pools (az aks nodepool add / gcloud container node-pools create): count es el total (AKS, como en
    # portal_sync) o el del primer pool (GKE); el resto de pools se mantiene según su registro
    if prov == "aks":
        a = sess.store.get("cloud.aks", cluster)
        if a and len(a.get("agentPoolProfiles") or []) > 1:
            pools = a["agentPoolProfiles"]
            pools[0]["count"] = max(1, count - sum(int(p.get("count") or 0) for p in pools[1:]))
            sess.store.put("cloud.aks", cluster, a)
            for p in pools:
                _aks_pool_nodes(sess, a, p)
            return
    if prov == "gke":
        g = sess.store.get("cloud.gke", cluster)
        if g and len(g.get("nodePools") or []) > 1:
            _gke_ensure(sess, g)
            g["nodePools"][0]["nodeCount"] = count
            sess.store.put("cloud.gke", cluster, g)
            for p in g["nodePools"]:
                _gke_pool_nodes(sess, g, p)
            return
    nodes = sess.store.list("Node", "", cluster)
    created = now_iso()
    if count > len(nodes):
        base = nodes[0]["_name"].rsplit("-", 1)[0] if prov == "gke" else nodes[0]["_name"].rsplit("vmss", 1)[0] + "vmss"
        for i in range(len(nodes), count):
            name = f"{base}{i:06d}" if prov == "aks" else f"{base}-{sha(cluster + 'n' + str(i), 4)}"
            sess.store.put("Node", name, node_obj(cluster, name, i, created, 16, 4), "", cluster)
    elif count < len(nodes):
        for n in sorted(nodes, key=lambda x: x["_name"])[count:]:
            for p in sess.store.list("Pod", None, cluster):
                if p["spec"].get("nodeName") == n["_name"]:
                    sess.store.delete("Pod", p["_name"], p["_ns"], cluster)
            sess.store.delete("Node", n["_name"], "", cluster)
    sess.touch(cluster)


# ------------------------------------------------------------------ az
def _az_login(sess):
    if not sess.state.get("az", {}).get("logged_in"):
        raise Fail("ERROR: Please run 'az login' to setup account.")


def _out(o, data, tbl=None):
    fmt = o.get("output") or "json"
    if fmt in ("table",) and tbl:
        return table(*tbl)
    if fmt == "tsv":
        if isinstance(data, list):
            return join("\t".join(str(v) for v in (d.values() if isinstance(d, dict) else [d])) for d in data)
        if isinstance(data, dict):
            return "\t".join(str(v) for v in data.values())
        return str(data)
    if fmt == "yaml":
        import yaml
        return yaml.safe_dump(data, sort_keys=False)
    if fmt == "none":
        return ""
    return json.dumps(data, indent=2)


def _query(o, data):
    """--query de az: JMESPath (el mismo motor que la AWS CLI del simulador)."""
    return _jm(o, data)


def _aks(sess, name, rg=None):
    a = sess.store.get("cloud.aks", name or "")
    if not a or (rg and a["resourceGroup"] != rg):
        raise Fail(f"(ResourceNotFound) The Resource 'Microsoft.ContainerService/managedClusters/{name}' under resource group '{rg}' was not found.\nCode: ResourceNotFound")
    return a


AZ_V = {"g": ["-g", "--resource-group"], "n": ["-n", "--name"], "output": ["-o", "--output"], "query": ["--query"], "subscription": ["--subscription"],
        "node-count": ["-c", "--node-count"], "nodepool-name": ["--nodepool-name"], "kubernetes-version": ["-k", "--kubernetes-version"],
        "cluster-name": ["--cluster-name"], "repository": ["--repository"], "min-count": ["--min-count"], "max-count": ["--max-count"],
        "file": ["-f", "--file"], "acr": ["--acr"], "image": ["--image"], "use-device-code": ["--use-device-code"], "tenant": ["-t", "--tenant"],
        "context": ["--context"], "username": ["-u", "--username"], "password": ["-p", "--password"], "scope": ["--scope"]}
AZ_B = {"overwrite": ["--overwrite-existing"], "admin": ["-a", "--admin"], "yes": ["-y", "--yes"], "no-wait": ["--no-wait"], "control-plane-only": ["--control-plane-only"],
        "enable-cluster-autoscaler": ["--enable-cluster-autoscaler", "-e"], "disable-cluster-autoscaler": ["--disable-cluster-autoscaler", "-d"],
        "update-cluster-autoscaler": ["--update-cluster-autoscaler", "-u"], "expose-token": ["--expose-token"], "all": ["--all"], "use-device-code-b": ["--use-device-code"],
        "identity": ["--identity"], "service-principal": ["--service-principal"]}


@command("az", help="Azure CLI: login, account, group, resource, aks (nodepools, upgrades, add-ons, workload identity), acr, keyvault, appconfig, ad, identity, role, "
                   "monitor, eventhubs, sql, storage (ADLS Gen2), databricks, functionapp, network (vnet, nsg, VPN), aro, devops/pipelines, security",
         usage="az login | az aks list -o table | az aks get-credentials -g rg-tienda-pre -n aks-pre | az keyvault secret list --vault-name kv-tienda-dev -o table | "
               "az monitor log-analytics query -w <customerId> --analytics-query 'KubePodInventory | where PodStatus != \"Running\"'", area=A)
def az(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("az: command not found", 127)
    if not args or args[0] in ("-h", "--help"):
        return ("Group\n    az\n\nSubgroups:\n    account, acr, ad, aks, appconfig, aro, databricks, devops, eventhubs, extension, functionapp, group, identity, keyvault,\n"
                "    monitor, network, pipelines, repos, resource, role, security, sql, storage\n\nCommands:\n    login, logout, version")
    if args[0] == "version" or args[0] == "--version":
        return json.dumps({"azure-cli": "2.61.0", "azure-cli-core": "2.61.0", "extensions": {"aks-preview": "5.0.0b1"}}, indent=2)
    ext = az_ext(sess, args, stdin)
    if ext is not NotImplemented:
        return ext
    pos, o, _ = parse_flags(args, values=AZ_V, bools=AZ_B, cmd="az")
    st = sess.state.setdefault("az", {"logged_in": False, "subscription": "tienda-sub-001"})
    subs = [{"name": "tienda-sub-001", "id": "8f3c2b1a-0000-4c1d-9e7a-1234567890ab", "isDefault": True, "state": "Enabled", "tenantId": "72f988bf-0000-41af-91ab-2d7cd011db47"},
            {"name": "tienda-sandbox", "id": "1a2b3c4d-0000-4e5f-8a9b-0c1d2e3f4a5b", "isDefault": False, "state": "Enabled", "tenantId": "72f988bf-0000-41af-91ab-2d7cd011db47"}]
    g = pos[0]
    if g == "login":
        if o["identity"] or o["service-principal"]:
            if o["service-principal"] and not (o["username"] and o["password"] and o["tenant"]):
                raise Fail("ERROR: usage error: --service-principal --username APP_ID --password SECRET --tenant TENANT")
        else:
            print("To sign in, use a web browser to open the page https://microsoft.com/devicelogin and enter the code " + sha(now_iso(), 9).upper() + " to authenticate.") if sess.interactive else None
        st["logged_in"] = True
        sess.save()
        for s in subs:
            s["isDefault"] = s["name"] == st["subscription"]
        return json.dumps([{**s, "user": {"name": f"{sess.username}@tienda.example.com", "type": "user"}} for s in subs], indent=2)
    if g == "logout":
        st["logged_in"] = False
        sess.save()
        return ""
    _az_login(sess)
    sub = pos[1] if len(pos) > 1 else None
    if g == "account":
        if sub == "show":
            s = next(s for s in subs if s["name"] == st["subscription"])
            return _out(o, _query(o, {**s, "isDefault": True, "user": {"name": f"{sess.username}@tienda.example.com"}}))
        if sub == "list":
            for s in subs:
                s["isDefault"] = s["name"] == st["subscription"]
            return _out(o, _query(o, subs), (["Name", "CloudName", "SubscriptionId", "State", "IsDefault"],
                                             [[s["name"], "AzureCloud", s["id"], s["state"], s["isDefault"]] for s in subs]))
        if sub == "set":
            want = o["subscription"] or (pos[2] if len(pos) > 2 else None)
            s = next((s for s in subs if want in (s["name"], s["id"])), None)
            if not s:
                raise Fail(f"ERROR: The subscription of '{want}' doesn't exist in cloud 'AzureCloud'.")
            st["subscription"] = s["name"]
            sess.save()
            return ""
        if sub == "get-access-token":
            return json.dumps({"accessToken": "eyJ0eXAiOi...REDACTED", "expiresOn": now_iso(), "subscription": subs[0]["id"], "tokenType": "Bearer"}, indent=2)
    if st["subscription"] != "tienda-sub-001" and g in ("aks", "acr", "group"):
        if g == "aks" and sub in ("list",):
            return "[]"
        raise Fail(f"(ResourceGroupNotFound) Resource group '{o['g']}' could not be found.\n(pista: estás en la suscripción '{st['subscription']}'; az account set --subscription tienda-sub-001)")
    if g == "group" and sub == "list":
        rgs = [{"name": f"rg-tienda-{e}", "location": "westeurope", "properties": {"provisioningState": "Succeeded"}} for e in ("dev", "pre", "prod")] + \
              [{"name": "rg-tienda-shared", "location": "westeurope", "properties": {"provisioningState": "Succeeded"}}]
        return _out(o, _query(o, rgs), (["Name", "Location", "Status"], [[r["name"], r["location"], "Succeeded"] for r in rgs]))
    if g == "aks":
        clusters = [sess.store.get("cloud.aks", f"aks-{e}") for e in ("dev", "pre", "prod")]
        if sub == "list":
            data = [c_ for c_ in clusters if not o["g"] or c_["resourceGroup"] == o["g"]]
            return _out(o, _query(o, data), (["Name", "Location", "ResourceGroup", "KubernetesVersion", "CurrentKubernetesVersion", "ProvisioningState", "Fqdn"],
                                             [[c_["name"], c_["location"], c_["resourceGroup"], c_["kubernetesVersion"], c_["kubernetesVersion"], c_["provisioningState"], c_["fqdn"]] for c_ in data]))
        if sub in ("show", "get-credentials", "scale", "upgrade", "get-upgrades", "stop", "start", "update", "check-acr", "nodepool", "command"):
            if sub != "nodepool" and (not o["g"] or not o["n"]):
                raise Fail("ERROR: the following arguments are required: --resource-group/-g, --name/-n")
        if sub == "show":
            a = _aks(sess, o["n"], o["g"])
            return _out(o, _query(o, a), (["Name", "Location", "ResourceGroup", "KubernetesVersion", "ProvisioningState"],
                                          [[a["name"], a["location"], a["resourceGroup"], a["kubernetesVersion"], a["provisioningState"]]]))
        if sub == "get-credentials":
            a = _aks(sess, o["n"], o["g"])
            if a["powerState"] != "Running":
                raise Fail(f"ERROR: (BadRequest) Managed cluster {a['name']} is in stopped state.")
            if o["n"] in sess.state["contexts"] and not o["overwrite"]:
                sess.state["current_context"] = o["n"]
                sess.save()
                return Result(f'Merged "{o["n"]}" as current context in {sess.home}/.kube/config\n', "", 0)
            _add_context(sess, o["n"])
            warn = "" if not o["admin"] else "WARNING: --admin da credenciales cluster-admin locales que saltan Azure AD/RBAC; evita usarlas en el día a día."
            return Result(f'Merged "{o["n"]}{"-admin" if o["admin"] else ""}" as current context in {sess.home}/.kube/config\n', warn, 0)
        if sub == "scale":
            a = _aks(sess, o["n"], o["g"])
            sess.can_write(a["name"], "scale", "managedClusters")
            if not o["node-count"] or not o["node-count"].isdigit():
                raise Fail("ERROR: the following arguments are required: --node-count/-c")
            n = int(o["node-count"])
            pool = a["agentPoolProfiles"][0]
            if pool["enableAutoScaling"]:
                raise Fail("ERROR: (BadRequest) Cannot scale cluster autoscaler enabled node pool.")
            if n < 1 or n > 20:
                raise Fail("ERROR: (InvalidParameter) node count must be between 1 and 20 for System pools")
            if k8s.cluster_env(a["name"]) == "prod" and n < pool["count"]:
                from .kubectl import confirm_prod
                confirm_prod(sess, a["name"], f"reducir nodos de {pool['count']} a {n}")
            pool["count"] = n
            sess.store.put("cloud.aks", a["name"], a)
            _resize_nodes(sess, a["name"], n)
            sess.store.audit(a["name"], "az.aks.scale", a["name"], str(n))
            return _out(o, {"name": a["name"], "agentPoolProfiles": a["agentPoolProfiles"], "provisioningState": "Succeeded"})
        if sub == "nodepool":
            act = pos[2] if len(pos) > 2 else "list"
            a = _aks(sess, o["cluster-name"], o["g"])
            pools = a["agentPoolProfiles"]
            if act == "list":
                return _out(o, _query(o, pools), (["Name", "OsType", "VmSize", "Count", "MaxPods", "ProvisioningState", "Mode"],
                                                  [[p["name"], p["osType"], p["vmSize"], p["count"], 110, "Succeeded", p["mode"]] for p in pools]))
            p = next((p for p in pools if p["name"] == o["n"]), None)
            if not p:
                raise Fail(f"ERROR: (NotFound) Agent pool '{o['n']}' not found.")
            if act == "show":
                return _out(o, _query(o, p))
            sess.can_write(a["name"], "update", "agentPools")
            if act == "scale":
                if not o["node-count"]:
                    raise Fail("ERROR: the following arguments are required: --node-count/-c")
                return az(sess, ["aks", "scale", "-g", o["g"], "-n", a["name"], "--node-count", o["node-count"]], stdin)
            if act == "update":
                if o["enable-cluster-autoscaler"] or o["update-cluster-autoscaler"]:
                    if not (o["min-count"] and o["max-count"]):
                        raise Fail("ERROR: Please specify both min-count and max-count when enabling/updating cluster autoscaler")
                    if int(o["min-count"]) > int(o["max-count"]):
                        raise Fail("ERROR: value of min-count should be less than or equal to value of max-count")
                    p.update(enableAutoScaling=True, minCount=int(o["min-count"]), maxCount=int(o["max-count"]))
                    if p["count"] < p["minCount"]:
                        p["count"] = p["minCount"]
                        _resize_nodes(sess, a["name"], p["count"])
                elif o["disable-cluster-autoscaler"]:
                    p.update(enableAutoScaling=False, minCount=None, maxCount=None)
                sess.store.put("cloud.aks", a["name"], a)
                return _out(o, p)
            raise Fail(f"ERROR: 'nodepool {act}' is misspelled or not recognized by the system.")
        if sub == "get-upgrades":
            a = _aks(sess, o["n"], o["g"])
            ups = [v for v in ("1.29.7", "1.30.3") if v > a["kubernetesVersion"]]
            data = {"controlPlaneProfile": {"kubernetesVersion": a["kubernetesVersion"], "upgrades": [{"kubernetesVersion": v, "isPreview": None} for v in ups]}}
            return _out(o, _query(o, data), (["Name", "ResourceGroup", "MasterVersion", "Upgrades"], [["default", a["resourceGroup"], a["kubernetesVersion"], ", ".join(ups) or "None available"]]))
        if sub == "upgrade":
            a = _aks(sess, o["n"], o["g"])
            sess.can_write(a["name"], "upgrade", "managedClusters")
            v = o["kubernetes-version"]
            if not v:
                raise Fail("ERROR: the following arguments are required: --kubernetes-version/-k")
            cur = a["kubernetesVersion"]
            if v <= cur:
                raise Fail(f"ERROR: (InvalidParameter) Upgrading to an older/equal version {v} is not allowed (actual {cur}).")
            if int(v.split(".")[1]) - int(cur.split(".")[1]) > 1:
                raise Fail(f"ERROR: (UpgradeFailed) Upgrading from {cur} to {v} skips a minor version. Upgrade one minor version at a time.")
            if k8s.cluster_env(a["name"]) == "prod":
                pre = sess.store.get("cloud.aks", "aks-pre")
                if pre["kubernetesVersion"] < v:
                    warn = f"WARNING: estás actualizando prod a {v} sin haberlo hecho antes en pre ({pre['kubernetesVersion']})."
                else:
                    warn = ""
                from .kubectl import confirm_prod
                confirm_prod(sess, a["name"], f"actualizar Kubernetes {cur} -> {v}")
            else:
                warn = ""
            if not o["yes"] and sess.interactive:
                if sess.readline(f"Kubernetes may be unavailable during cluster upgrades.\n Are you sure you want to perform this operation? (y/N): ").strip().lower() != "y":
                    return ""
            a["kubernetesVersion"] = v
            if not o["control-plane-only"]:
                for p in a["agentPoolProfiles"]:
                    p["orchestratorVersion"] = v
                for n in sess.store.list("Node", "", a["name"]):
                    n["status"]["nodeInfo"]["kubeletVersion"] = "v" + v
                    sess.store.put("Node", n["_name"], n, "", a["name"])
            c_ = sess.store.get("Cluster", a["name"])
            c_["version"] = "v" + v
            sess.store.put("Cluster", a["name"], c_)
            sess.store.put("cloud.aks", a["name"], a)
            sess.store.audit(a["name"], "az.aks.upgrade", a["name"], v)
            return Result(_out(o, {"name": a["name"], "kubernetesVersion": v, "provisioningState": "Succeeded"}), warn, 0)
        if sub in ("stop", "start"):
            a = _aks(sess, o["n"], o["g"])
            sess.can_write(a["name"], sub, "managedClusters")
            if k8s.cluster_env(a["name"]) == "prod" and sub == "stop":
                raise Fail("ERROR: (simulador) parar el clúster de producción está bloqueado por política.")
            a["powerState"] = "Stopped" if sub == "stop" else "Running"
            sess.store.put("cloud.aks", a["name"], a)
            return ""
        if sub == "check-acr":
            _aks(sess, o["n"], o["g"])
            if not o["acr"]:
                raise Fail("ERROR: the following arguments are required: --acr")
            return "[2026-12-14T10:00:00Z] Validating image pull permission: SUCCEEDED\n[2026-12-14T10:00:00Z]\nYour cluster can pull images from tiendaregistry.azurecr.io!"
        if sub == "command":
            raise Fail("ERROR: (simulador) usa 'az aks get-credentials' y kubectl directamente")
        if sub == "update":
            a = _aks(sess, o["n"], o["g"])
            sess.can_write(a["name"], "update", "managedClusters")
            return _out(o, a)
        raise Fail(f"ERROR: 'aks {sub}' is misspelled or not recognized by the system.")
    if g == "acr":
        reg = sess.store.get("cloud.acr", "tiendaregistry")
        if sub == "list":
            return _out(o, _query(o, [{"name": "tiendaregistry", **reg}]), (["NAME", "RESOURCE GROUP", "LOCATION", "SKU", "LOGIN SERVER"],
                                                                             [["tiendaregistry", reg["resourceGroup"], "westeurope", reg["sku"], reg["loginServer"]]]))
        if sub == "login":
            if o["n"] != "tiendaregistry":
                raise Fail(f"ERROR: The resource with name '{o['n']}' and type 'Microsoft.ContainerRegistry/registries' could not be found in subscription.")
            if o["expose-token"]:
                return json.dumps({"accessToken": "eyJhbGciOiJSUzI1NiIs...REDACTED", "loginServer": reg["loginServer"]}, indent=2)
            logins = sess.state.setdefault("docker_logins", [])
            if reg["loginServer"] not in logins:
                logins.append(reg["loginServer"])
            sess.save()
            return "Login Succeeded"
        if sub == "repository":
            act = pos[2] if len(pos) > 2 else "list"
            if act == "list":
                repos = [r["_name"].split("/", 1)[1] for r in sess.store.list("registry.repo") if r["_name"].startswith("registry.tienda.io/")]
                return _out(o, _query(o, repos), (["Result"], [[r] for r in repos]))
            if act == "show-tags":
                repo = sess.store.get("registry.repo", f"registry.tienda.io/{o['repository']}")
                if not repo:
                    raise Fail(f"ERROR: The requested data does not exist. Correlation ID: {sha(now_iso(), 32)}.")
                tags = sorted(repo["tags"], key=lambda t: repo["tags"][t]["pushed"])
                return _out(o, _query(o, tags), (["Result"], [[t] for t in tags]))
            if act == "show-manifests":
                repo = sess.store.get("registry.repo", f"registry.tienda.io/{o['repository']}")
                if not repo:
                    raise Fail("ERROR: The requested data does not exist.")
                data = [{"digest": v["digest"], "tags": [t], "timestamp": v["pushed"]} for t, v in repo["tags"].items()]
                return _out(o, _query(o, data), (["Digest", "Tags", "Timestamp"], [[d["digest"][:19] + "…", d["tags"][0], d["timestamp"]] for d in data]))
            if act == "delete":
                sess.can_write("aks-prod", "delete", "registry images")
                img = o["image"] or ""
                rname, _, tag = img.partition(":")
                repo = sess.store.get("registry.repo", f"registry.tienda.io/{rname}")
                if not repo or tag not in repo["tags"]:
                    raise Fail("ERROR: The requested data does not exist.")
                used = [c_ for c_ in ("aks-dev", "aks-pre", "aks-prod", "gke-dev", "gke-pre", "gke-prod")
                        for d in sess.store.list("Deployment", None, c_) if k8s.main_container(d)["image"] == f"registry.tienda.io/{img}"]
                if used and not o["yes"]:
                    raise Fail(f"ERROR: (simulador) la imagen {img} está desplegada en {', '.join(sorted(set(used)))}; borrarla rompería nuevos pods. Usa --yes si estás seguro.")
                del repo["tags"][tag]
                sess.store.put("registry.repo", f"registry.tienda.io/{rname}", repo)
                return ""
        raise Fail(f"ERROR: 'acr {sub}' is misspelled or not recognized by the system.")
    if g == "monitor":
        return "(simulador) Azure Monitor: usa Grafana/Prometheus/Loki del clúster (curl/promtool/logcli)"
    raise Fail(f"ERROR: '{g}' is misspelled or not recognized by the system.\nExamples from AI knowledge base:\naz aks list -o table")


# ------------------------------------------------------------------ gcloud
GC_V = {"project": ["--project"], "region": ["--region"], "zone": ["--zone"], "format": ["--format"], "num-nodes": ["--num-nodes"], "node-pool": ["--node-pool"],
        "cluster": ["--cluster"], "location": ["--location"], "repository": ["--repository"], "min-nodes": ["--min-nodes"], "max-nodes": ["--max-nodes"],
        "cluster-version": ["--cluster-version"], "filter": ["--filter"], "limit": ["--limit"], "sort-by": ["--sort-by"], "flatten": ["--flatten"]}
GC_B = {"quiet": ["-q", "--quiet"], "internal-ip": ["--internal-ip"], "enable-autoscaling": ["--enable-autoscaling"], "no-enable-autoscaling": ["--no-enable-autoscaling"],
        "master": ["--master"], "no-launch-browser": ["--no-launch-browser"], "include-tags": ["--include-tags"]}


def _gke(sess, name):
    g = sess.store.get("cloud.gke", name or "")
    if not g:
        raise Fail(f"ERROR: (gcloud.container.clusters) ResponseError: code=404, message=Not found: projects/.../clusters/{name}.\nNo cluster named '{name}' in project.")
    return g


def _gfmt(o, data, tbl):
    fmt = o.get("format") or ""
    if fmt.startswith("json"):
        return json.dumps(data, indent=2)
    if fmt.startswith("yaml"):
        import yaml
        return yaml.safe_dump(data, sort_keys=False)
    if fmt or o.get("filter") or o.get("sort-by") or o.get("limit"):
        if not fmt:
            # --filter/--limit/--sort-by con la tabla por defecto: filtra los datos y vuelve a pintar las filas que quedan
            rows = data if isinstance(data, list) else [data]
            keep = _gf({k: v for k, v in o.items() if k != "format"} | {"format": "json"}, rows, None)
            kept = json.loads(keep)
            idx = [i for i, r in enumerate(rows) if r in kept]
            return table(tbl[0], [tbl[1][i] for i in idx]) if idx else Result("", "Listed 0 items.", 0)
        return _gf(o, data, None)
    return table(*tbl)


@command("gcloud", help="Google Cloud CLI: auth, config, projects, container (clusters, node-pools, upgrades), artifacts, compute (VMs, VPC, firewall, routers, "
                       "VPN, interconnect), iam (service accounts, WIF), storage, sql, kms, secrets, logging, monitoring, billing, services", usage="gcloud auth login | gcloud config set project tienda-pre | gcloud container clusters get-credentials gke-pre --region europe-west1", area=A)
def gcloud(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("gcloud: command not found", 127)
    if not args or args[0] in ("-h", "--help", "help"):
        return ("Usage: gcloud [optional flags] <group | command>\n  group may be: alpha | artifacts | auth | beta | billing | compute | config | container | iam | kms |\n"
                "                logging | monitoring | projects | secrets | services | sql | storage\n  command may be: version | info")
    if args[0] in ("version", "--version"):
        return "Google Cloud SDK 480.0.0\nbq 2.1.5\ncore 2024.06.14\ngke-gcloud-auth-plugin 0.5.8\nkubectl 1.29.5"
    ext = gc_ext(sess, args, stdin)
    if ext is not NotImplemented:
        return ext
    pos, o, _ = parse_flags(args, values=GC_V, bools=GC_B, cmd="gcloud")
    st = sess.state.setdefault("gcloud", {"logged_in": False, "project": None, "account": None})
    g = pos[0]
    sub = pos[1] if len(pos) > 1 else None
    if g == "auth":
        if sub == "login":
            st["logged_in"] = True
            st["account"] = f"{sess.username}@tienda.example.com"
            sess.save()
            return Result(f"\nYou are now logged in as [{st['account']}].\nYour current project is [{st['project'] or 'None'}].  You can change this setting by running:\n  $ gcloud config set project PROJECT_ID\n",
                          "Go to the following link in your browser, and complete the sign-in prompts:\n\n    https://accounts.google.com/o/oauth2/auth?... (simulado)\n", 0)
        if sub == "list":
            if not st["logged_in"]:
                return Result("", "No credentialed accounts.\n\nTo login, run:\n  $ gcloud auth login `ACCOUNT`", 0)
            return f"Credentialed Accounts\nACTIVE  ACCOUNT\n*       {st['account']}\n\nTo set the active account, run:\n    $ gcloud config set account `ACCOUNT`"
        if sub == "revoke":
            st["logged_in"] = False
            sess.save()
            return f"Revoked credentials:\n - {st['account']}"
        if sub == "configure-docker":
            regs = pos[2] if len(pos) > 2 else "gcr.io"
            return f"Adding credentials for: {regs}\nDocker configuration file updated."
        if sub == "print-access-token":
            if not st["logged_in"]:
                raise Fail("ERROR: (gcloud.auth.print-access-token) You do not currently have an active account selected.")
            return "ya29.a0AfB_byREDACTED"
        if sub == "application-default":
            return "Credentials saved to file: [/home/" + sess.username + "/.config/gcloud/application_default_credentials.json]"
        raise Fail(f"ERROR: (gcloud.auth) Invalid choice: '{sub}'.")
    if g == "config":
        if sub == "set":
            if len(pos) < 4:
                raise Fail("ERROR: (gcloud.config.set) argument SECTION/PROPERTY VALUE: Must be specified.")
            prop, val = pos[2], pos[3]
            if prop in ("project", "core/project"):
                if val not in ("tienda-dev", "tienda-pre", "tienda-prod"):
                    warn = f"WARNING: You do not appear to have access to project [{val}] or it does not exist."
                else:
                    warn = ""
                st["project"] = val
                sess.save()
                return Result("", (warn + "\n" if warn else "") + "Updated property [core/project].", 0)
            st.setdefault("props", {})[prop] = val
            sess.save()
            return Result("", f"Updated property [{prop}].", 0)
        if sub == "get-value" or sub == "get":
            prop = pos[2] if len(pos) > 2 else ""
            if prop in ("project", "core/project"):
                return st["project"] or ""
            if prop in ("account", "core/account"):
                return st["account"] or ""
            return st.get("props", {}).get(prop, "")
        if sub == "list":
            return f"[compute]\nregion = {st.get('props', {}).get('compute/region', 'europe-west1')}\n[core]\naccount = {st['account']}\nproject = {st['project']}\n\nYour active configuration is: [default]"
        raise Fail(f"ERROR: (gcloud.config) Invalid choice: '{sub}'.")
    if not st["logged_in"]:
        raise Fail("ERROR: (gcloud) You do not currently have an active account selected.\nPlease run:\n\n  $ gcloud auth login\n\nto obtain new credentials.")
    project = o["project"] or st["project"]
    if g == "projects" and sub == "list":
        return table(["PROJECT_ID", "NAME", "PROJECT_NUMBER"], [[f"tienda-{e}", f"Tienda {e}", 100000 + i] for i, e in enumerate(("dev", "pre", "prod"))])
    if g == "container":
        if not project:
            raise Fail("ERROR: (gcloud.container) The required property [project] is not currently set.\nIt can be set on a per-command basis by re-running your command with the [--project] flag.")
        env = project.replace("tienda-", "")
        if sub == "clusters":
            act = pos[2] if len(pos) > 2 else "list"
            if act == "list":
                data = [x for x in [sess.store.get("cloud.gke", f"gke-{env}")] if x]
                return _gfmt(o, data, (["NAME", "LOCATION", "MASTER_VERSION", "MASTER_IP", "MACHINE_TYPE", "NODE_VERSION", "NUM_NODES", "STATUS"],
                                       [[c_["name"], c_["location"], c_["currentMasterVersion"], c_["endpoint"], "e2-standard-4", c_["currentNodeVersion"],
                                         c_["nodePools"][0]["nodeCount"], c_["status"]] for c_ in data]))
            name = pos[3] if len(pos) > 3 else None
            if not name:
                raise Fail(f"ERROR: (gcloud.container.clusters.{act}) argument NAME: Must be specified.")
            gk = _gke(sess, name)
            if gk["project"] != project:
                raise Fail(f"ERROR: (gcloud.container.clusters.{act}) ResponseError: code=404, message=Not found: projects/{project}/locations/{o['region'] or o['zone'] or '-'}/clusters/{name}.\n"
                           f"(pista: el clúster {name} está en el proyecto {gk['project']})")
            loc = o["region"] or o["zone"] or o["location"]
            if act in ("get-credentials", "describe", "resize", "upgrade") and not loc:
                raise Fail(f"ERROR: (gcloud.container.clusters.{act}) One of [--location, --zone, --region] must be supplied.")
            if loc and loc != gk["location"]:
                raise Fail(f"ERROR: (gcloud.container.clusters.{act}) ResponseError: code=404, message=Not found: projects/{project}/locations/{loc}/clusters/{name}.\n(el clúster es regional en {gk['location']})")
            if act == "describe":
                return _gfmt({**o, "format": o["format"] or "yaml"}, gk, ([], []))
            if act == "get-credentials":
                _add_context(sess, name)
                return Result("", f"Fetching cluster endpoint and auth data.\nkubeconfig entry generated for {name}.", 0)
            if act == "resize":
                sess.can_write(name, "resize", "clusters")
                if not o["num-nodes"] or not o["num-nodes"].isdigit():
                    raise Fail("ERROR: (gcloud.container.clusters.resize) argument --num-nodes: Must be specified.")
                pool = next((p for p in gk["nodePools"] if p["name"] == (o["node-pool"] or "default-pool")), None)
                if not pool:
                    raise Fail(f"ERROR: (gcloud.container.clusters.resize) No node pool named '{o['node-pool']}' in {name}.")
                n = int(o["num-nodes"])
                if pool["autoscaling"]["enabled"] and not (pool["autoscaling"]["minNodeCount"] <= n <= pool["autoscaling"]["maxNodeCount"]):
                    warn = f"WARNING: el autoscaler ({pool['autoscaling']['minNodeCount']}-{pool['autoscaling']['maxNodeCount']}) volverá a ajustar el tamaño."
                else:
                    warn = ""
                if not o["quiet"] and sess.interactive:
                    if sess.readline(f"Pool [{pool['name']}] for [{name}] will be resized to {n} node(s) in each zone it spans.\n\nDo you want to continue (Y/n)?  ").strip().lower() == "n":
                        return ""
                pool["nodeCount"] = n
                sess.store.put("cloud.gke", name, gk)
                _resize_nodes(sess, name, n)
                return Result(f"Resizing {name}...done.\nUpdated [https://container.googleapis.com/v1/projects/{project}/locations/{gk['location']}/clusters/{name}].\n", warn, 0)
            if act == "upgrade":
                sess.can_write(name, "upgrade", "clusters")
                v = o["cluster-version"]
                if not v:
                    raise Fail("ERROR: (gcloud.container.clusters.upgrade) --cluster-version es obligatorio en el simulador")
                gk["currentMasterVersion" if o["master"] else "currentNodeVersion"] = v
                sess.store.put("cloud.gke", name, gk)
                return Result("", f"Upgrading {name}...done.", 0)
            raise Fail(f"ERROR: (gcloud.container.clusters) Invalid choice: '{act}'.")
        if sub == "node-pools":
            act = pos[2] if len(pos) > 2 else "list"
            gk = _gke(sess, o["cluster"])
            if act == "list":
                return _gfmt(o, gk["nodePools"], (["NAME", "MACHINE_TYPE", "DISK_SIZE_GB", "NODE_VERSION"],
                                                  [[p["name"], p["config"]["machineType"], p["config"]["diskSizeGb"], gk["currentNodeVersion"]] for p in gk["nodePools"]]))
            if act == "update":
                sess.can_write(gk["name"], "update", "nodePools")
                pool = next((p for p in gk["nodePools"] if p["name"] == (pos[3] if len(pos) > 3 else "")), None)
                if not pool:
                    raise Fail("ERROR: (gcloud.container.node-pools.update) node pool not found")
                if o["enable-autoscaling"]:
                    if not (o["min-nodes"] and o["max-nodes"]):
                        raise Fail("ERROR: (gcloud.container.node-pools.update) Must specify --min-nodes and --max-nodes with --enable-autoscaling")
                    pool["autoscaling"] = {"enabled": True, "minNodeCount": int(o["min-nodes"]), "maxNodeCount": int(o["max-nodes"])}
                elif o["no-enable-autoscaling"]:
                    pool["autoscaling"]["enabled"] = False
                sess.store.put("cloud.gke", gk["name"], gk)
                return Result("", f"Updating node pool {pool['name']}...done.", 0)
        raise Fail(f"ERROR: (gcloud.container) Invalid choice: '{sub}'.")
    if g == "artifacts":
        if sub == "docker" and len(pos) > 3 and pos[2] == "images" and pos[3] == "list":
            rows = [[r["_name"], t, v["pushed"][:19]] for r in sess.store.list("registry.repo") for t, v in r["tags"].items()
                    if "go-" in r["_name"]]
            return table(["IMAGE", "TAGS", "CREATE_TIME"], rows)
        if sub == "repositories" and len(pos) > 2 and pos[2] == "list":
            return table(["REPOSITORY", "FORMAT", "LOCATION"], [["tienda", "DOCKER", "europe-west1"]])
        raise Fail("ERROR: (gcloud.artifacts) (simulador) soportado: artifacts docker images list, artifacts repositories list")
    raise Fail(f"ERROR: (gcloud) Invalid choice: '{g}'.\nMaybe you meant:\n  gcloud container clusters list")


# ====================================================================================================
# Ampliación de az: recursos de la suscripción (Key Vault, App Configuration, Entra ID, identidades,
# Monitor/Log Analytics, Event Hubs, SQL, Storage/ADLS, Databricks, Functions, redes/VPN, ARO, DevOps,
# Defender) y operaciones de AKS (nodepools, add-ons, OIDC/Workload Identity). El estado vive en el
# documento az.world (se crea perezosamente la primera vez: sirve también de migración).
# ====================================================================================================
import re as _re

AZ_SUB = "8f3c2b1a-0000-4c1d-9e7a-1234567890ab"
AZ_TENANT = "72f988bf-0000-41af-91ab-2d7cd011db47"
AZ_WORLD_REV = 1
AZ_BOOLS = {"yes", "no-wait", "enable-oidc-issuer", "enable-workload-identity", "disable-workload-identity", "overwrite-existing", "admin",
            "expose-token", "show-details", "detail", "all", "include-deleted", "enable-cluster-autoscaler", "disable-cluster-autoscaler",
            "update-cluster-autoscaler", "control-plane-only", "node-image-only", "hierarchical-namespace", "enable-hierarchical-namespace",
            "allow-blob-public-access", "https-only", "open", "skip-assignment", "disable-secret-rotation", "enable-secret-rotation",
            "show-secrets", "follow", "only-show-errors", "debug", "verbose", "enable-managed-identity", "enable-azure-rbac", "no-prompt",
            "auth-mode-login", "overwrite", "recursive", "dry-run", "include-subscriptions", "enable-kube-proxy-replacement", "preview"}
AZ_LIST = {"settings", "setting-names", "source-address-prefixes", "destination-port-ranges", "destination-address-prefixes", "tags", "addons",
           "metric", "metrics", "scopes", "ids", "zones", "variables", "audiences", "ip-addresses", "nodepool-labels", "node-taints"}
AZ_SHORT = {"-g": "resource-group", "-n": "name", "-o": "output", "-l": "location", "-w": "workspace", "-s": "server", "-k": "kubernetes-version",
            "-y": "yes", "-a": "addons", "-p": "path", "-q": "query-text", "-d": "database", "-t": "tenant", "-u": "username", "-v": "version"}
CTX_SHORT = {("storage", "-c"): "container-name", ("storage", "-f"): "file-system", ("storage", "-b"): "blob-name", ("aks", "-c"): "node-count",
             ("monitor", "-c"): "count", ("acr", "-r"): "registry"}


def _az_parse(args, group):
    pos, o = [], {}
    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and len(a) > 2:
            name, eq, val = a[2:].partition("=")
            if name == "resource-group":
                pass
            if eq:
                o[name] = val
            elif name in AZ_BOOLS:
                if i + 1 < len(args) and args[i + 1].lower() in ("true", "false"):
                    o[name] = args[i + 1].lower() == "true"
                    i += 1
                else:
                    o[name] = True
            elif i + 1 >= len(args):
                raise Fail(f"ERROR: argument --{name}: expected one argument")
            else:
                vals = []
                while i + 1 < len(args) and not (args[i + 1].startswith("-") and len(args[i + 1]) > 1 and not _re.fullmatch(r"-\d+", args[i + 1])):
                    vals.append(args[i + 1])
                    i += 1
                    if name not in AZ_LIST:
                        break
                if not vals:
                    raise Fail(f"ERROR: argument --{name}: expected one argument")
                o[name] = vals if name in AZ_LIST else vals[0]
        elif a.startswith("-") and len(a) == 2:
            key = CTX_SHORT.get((group, a)) or AZ_SHORT.get(a)
            if not key:
                raise Fail(f"ERROR: unrecognized arguments: {a}")
            if key in AZ_BOOLS:
                o[key] = True
            elif i + 1 < len(args):
                o[key] = args[i + 1]
                i += 1
            else:
                raise Fail(f"ERROR: argument {a}: expected one argument")
        else:
            pos.append(a)
        i += 1
    if "resource-group" in o:
        o["g"] = o["resource-group"]
    return pos, o


def _az_env(rg):
    rg = rg or ""
    for e in ("dev", "pre", "prod"):
        if rg.endswith("-" + e) or f"-{e}-" in rg or rg.endswith(e):
            return e
    return "prod"   # shared / data / network / aro: tratados como producción


def _az_deny(sess, action, scope, env="prod"):
    if sess.role == "viewer" or (sess.role == "developer" and env == "prod"):
        raise Fail(f"ERROR: (AuthorizationFailed) The client '{sess.username}@tienda.example.com' with object id '{_az_oid(sess.username)}' does not have "
                   f"authorization to perform action '{action}' over scope '{scope}' or the scope is invalid. If access was recently granted, "
                   f"please refresh your credentials.\nCode: AuthorizationFailed")


def _az_oid(s):
    h = sha("oid" + s, 32)
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _rid(rg, prov, name):
    return f"/subscriptions/{AZ_SUB}/resourceGroups/{rg}/providers/{prov}/{name}"


def _jm(o, data):
    q = o.get("query")
    if not q:
        return data
    from .aws import JMES
    try:
        return JMES(q).search(data)
    except Exception as e:  # noqa: BLE001
        raise Fail(f"ERROR: argument --query: invalid jmespath_type value: '{q}' ({getattr(e, 'msg', e)})".replace("\n", " "))


def _az_table(rows, cols):
    cols = list(cols)
    widths = [max([len(c)] + [len(str(r[i])) for r in rows]) for i, c in enumerate(cols)]
    out = ["  ".join(c.ljust(widths[i]) for i, c in enumerate(cols)).rstrip(), "  ".join("-" * w for w in widths)]
    out += ["  ".join(str(v).ljust(widths[i]) for i, v in enumerate(r)).rstrip() for r in rows]
    return "\n".join(out)


def _scal(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    return str(v)


def _azo(o, data, cols=None):
    """Salida de az: json (por defecto) | jsonc | tsv | table | yaml | none, tras --query (JMESPath)."""
    queried = bool(o.get("query"))
    data = _jm(o, data)
    fmt = o.get("output") or "json"
    if fmt == "none":
        return ""
    if fmt in ("json", "jsonc"):
        return json.dumps(data, indent=2, ensure_ascii=False)
    if fmt in ("yaml", "yamlc"):
        import yaml
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True).rstrip()
    rows = data if isinstance(data, list) else [data]
    if fmt == "tsv":
        out = []
        for r in rows:
            if isinstance(r, dict):
                out.append("\t".join(_scal(v) for v in r.values() if not isinstance(v, (dict, list))))
            elif isinstance(r, list):
                out.append("\t".join(_scal(v) for v in r))
            else:
                out.append(_scal(r))
        return "\n".join(out)
    if fmt == "table":
        if cols and not queried:
            return _az_table([[_scal(g(r) if callable(g) else _dig(r, g)) for _, g in cols] for r in rows], [h for h, _ in cols])
        if rows and all(isinstance(r, dict) for r in rows):
            keys = []
            for r in rows:
                for k, v in r.items():
                    if not isinstance(v, (dict, list)) and k not in keys:
                        keys.append(k)
            return _az_table([[_scal(r.get(k)) for k in keys] for r in rows], [k[:1].upper() + k[1:] for k in keys])
        return _az_table([[_scal(r)] for r in rows], ["Result"])
    raise Fail(f"ERROR: argument --output/-o: invalid choice: '{fmt}' (choose from 'json', 'jsonc', 'none', 'table', 'tsv', 'yaml', 'yamlc')")


def _dig(d, path):
    cur = d
    for p in str(path).split("."):
        m = _re.fullmatch(r"(\w[\w-]*)?((?:\[\d+\])*)", p)
        if not m:
            return None
        if m.group(1):
            cur = cur.get(m.group(1)) if isinstance(cur, dict) else None
        for idx in _re.findall(r"\[(\d+)\]", m.group(2) or ""):
            cur = cur[int(idx)] if isinstance(cur, list) and int(idx) < len(cur) else None
    return cur


def _guid(seed):
    h = sha(seed, 32)
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _az_world(sess):
    W = sess.store.get("az.world", "world")
    if W and W.get("rev") == AZ_WORLD_REV:
        return W
    W = _az_seed(sess)
    sess.store.put("az.world", "world", W)
    return W


def _az_save(sess, W):
    sess.store.put("az.world", "world", W)


def _az_seed(sess):
    """Mundo Azure de Tienda (determinista). Incluye problemas para practicar: secreto a punto de caducar,
    regla de firewall SQL abierta a todo Internet, NSG con SSH abierto, túnel VPN a AWS caído, credencial de SP caducando,
    credencial federada mal escrita en pre..."""
    envs = ("dev", "pre", "prod")
    W = {"rev": AZ_WORLD_REV}
    W["groups"] = [{"name": f"rg-tienda-{e}", "location": "westeurope", "tags": {"env": e, "owner": "platform"}} for e in envs] + \
        [{"name": n, "location": "westeurope", "tags": {"env": "shared", "owner": o}} for n, o in
         (("rg-tienda-shared", "platform"), ("rg-tienda-data", "data"), ("rg-tienda-network", "network"), ("rg-tienda-aro", "legacy"),
          ("rg-tienda-monitoring", "platform"))]
    # Key Vault
    kvs = []
    for e in envs:
        rg = f"rg-tienda-{e}"
        secrets = []
        for i, (n, ctype, days) in enumerate((("db-password", "password", None), ("redis-password", "password", None),
                                               ("jwt-signing-key", "pem", 200), ("apigee-sa-key", "json", 5 if e == "prod" else 120),
                                               ("stripe-api-key", "apikey", None))):
            secrets.append({"name": n, "contentType": ctype, "enabled": True, "expires": ago_iso(-days * 86400) if days else None,
                            "updated": ago_iso(86400 * (30 + i * 11)), "created": ago_iso(86400 * 200),
                            "versions": [{"id": sha(e + n + "v1", 32), "value": f"{n}-{sha(e + n, 20)}", "created": ago_iso(86400 * (30 + i * 11))}]})
        kvs.append({"name": f"kv-tienda-{e}", "resourceGroup": rg, "location": "westeurope", "sku": "standard",
                    "enableRbacAuthorization": True, "enableSoftDelete": True, "softDeleteRetentionInDays": 90, "enablePurgeProtection": e == "prod",
                    "publicNetworkAccess": "Disabled" if e == "prod" else "Enabled", "vaultUri": f"https://kv-tienda-{e}.vault.azure.net/",
                    "secrets": secrets, "deleted": []})
    W["keyvaults"] = kvs
    # App Configuration
    kv = []
    for e in envs:
        kv += [{"key": "tienda:feature:checkout-v2", "label": e, "value": "true" if e != "prod" else "false", "contentType": "application/vnd.microsoft.appconfig.ff+json;charset=utf-8"},
               {"key": "tienda:api:timeout-ms", "label": e, "value": "3000" if e == "prod" else "5000", "contentType": None},
               {"key": "tienda:db:password", "label": e, "value": f'{{"uri":"https://kv-tienda-{e}.vault.azure.net/secrets/db-password"}}',
                "contentType": "application/vnd.microsoft.appconfig.keyvaultref+json;charset=utf-8"}]
    W["appconfig"] = [{"name": "appcs-tienda", "resourceGroup": "rg-tienda-shared", "location": "westeurope", "sku": {"name": "standard"},
                       "endpoint": "https://appcs-tienda.azconfig.io", "kv": [dict(x, lastModified=ago_iso(86400 * 9), locked=False) for x in kv]}]
    # Entra ID: aplicaciones, service principals y credenciales federadas
    W["apps"] = [
        {"displayName": "github-actions-tienda", "appId": _guid("app-gh"), "id": _guid("obj-gh"), "signInAudience": "AzureADMyOrg",
         "passwordCredentials": [], "federatedCredentials": [
             {"name": "infra-main", "issuer": "https://token.actions.githubusercontent.com", "subject": "repo:tienda/infra:ref:refs/heads/main", "audiences": ["api://AzureADTokenExchange"]},
             {"name": "infra-pr", "issuer": "https://token.actions.githubusercontent.com", "subject": "repo:tienda/infra:pull_request", "audiences": ["api://AzureADTokenExchange"]}]},
        {"displayName": "sp-tienda-terraform", "appId": _guid("app-tf"), "id": _guid("obj-tf"), "signInAudience": "AzureADMyOrg",
         "passwordCredentials": [{"displayName": "terraform-ci", "keyId": _guid("kid-tf"), "startDateTime": ago_iso(86400 * 356), "endDateTime": ago_iso(-86400 * 9), "hint": "Xq8"}],
         "federatedCredentials": []},
        {"displayName": "keycloak-broker", "appId": _guid("app-kc"), "id": _guid("obj-kc"), "signInAudience": "AzureADMyOrg",
         "passwordCredentials": [{"displayName": "keycloak", "keyId": _guid("kid-kc"), "startDateTime": ago_iso(86400 * 40), "endDateTime": ago_iso(-86400 * 325), "hint": "p3Z"}],
         "federatedCredentials": []},
        {"displayName": "azure-devops-tienda", "appId": _guid("app-ado"), "id": _guid("obj-ado"), "signInAudience": "AzureADMyOrg", "passwordCredentials": [],
         "federatedCredentials": [{"name": "ado-plataforma", "issuer": f"https://vstoken.dev.azure.com/{_guid('ado-org')}",
                                   "subject": "sc://tienda/plataforma/arm-tienda-prod", "audiences": ["api://AzureADTokenExchange"]}]}]
    # Identidades administradas (Workload Identity de AKS)
    ids = []
    for e in envs:
        issuer = f"https://westeurope.oic.prod-aks.azure.com/{AZ_TENANT}/{_guid('oidc' + e)}/"
        fcs = [] if e == "dev" else [{"name": "php-api", "issuer": issuer, "subject": "system:serviceaccount:backend:php-api" if e == "prod" else "system:serviceaccount:backend:php-apl",
                                      "audiences": ["api://AzureADTokenExchange"]}]
        ids.append({"name": f"id-tienda-workload-{e}", "resourceGroup": f"rg-tienda-{e}", "location": "westeurope", "clientId": _guid("mi-c" + e),
                    "principalId": _guid("mi-p" + e), "tenantId": AZ_TENANT, "federatedCredentials": fcs})
    W["identities"] = ids
    W["roleassignments"] = [
        {"principalName": "github-actions-tienda", "principalType": "ServicePrincipal", "roleDefinitionName": "Contributor", "scope": f"/subscriptions/{AZ_SUB}"},
        {"principalName": "sp-tienda-terraform", "principalType": "ServicePrincipal", "roleDefinitionName": "Owner", "scope": f"/subscriptions/{AZ_SUB}"},
        {"principalName": "id-tienda-workload-prod", "principalType": "ServicePrincipal", "roleDefinitionName": "Key Vault Secrets User",
         "scope": _rid("rg-tienda-prod", "Microsoft.KeyVault/vaults", "kv-tienda-prod")},
        {"principalName": "id-tienda-workload-pre", "principalType": "ServicePrincipal", "roleDefinitionName": "Key Vault Secrets User",
         "scope": _rid("rg-tienda-pre", "Microsoft.KeyVault/vaults", "kv-tienda-pre")},
        {"principalName": "platform-team", "principalType": "Group", "roleDefinitionName": "Azure Kubernetes Service RBAC Cluster Admin", "scope": f"/subscriptions/{AZ_SUB}"},
        {"principalName": "developers", "principalType": "Group", "roleDefinitionName": "Reader", "scope": f"/subscriptions/{AZ_SUB}"}]
    # Monitor
    W["workspaces"] = [{"name": f"log-tienda-{e}", "resourceGroup": "rg-tienda-monitoring", "location": "westeurope", "customerId": _guid("law" + e),
                        "sku": {"name": "PerGB2018"}, "retentionInDays": 90 if e == "prod" else 30} for e in envs]
    W["appinsights"] = [{"name": f"appi-tienda-{e}", "resourceGroup": "rg-tienda-monitoring", "location": "westeurope", "appId": _guid("ai" + e),
                         "instrumentationKey": _guid("ik" + e), "kind": "web", "applicationType": "web",
                         "connectionString": f"InstrumentationKey={_guid('ik' + e)};IngestionEndpoint=https://westeurope-5.in.applicationinsights.azure.com/",
                         "workspaceResourceId": _rid("rg-tienda-monitoring", "Microsoft.OperationalInsights/workspaces", f"log-tienda-{e}")} for e in envs]
    W["alerts"] = [{"name": "aks-prod-node-cpu-high", "resourceGroup": "rg-tienda-monitoring", "severity": 2, "enabled": True,
                    "scopes": [_rid("rg-tienda-prod", "Microsoft.ContainerService/managedClusters", "aks-prod")], "description": "CPU de nodo > 80% 15 min",
                    "criteria": {"metricName": "node_cpu_usage_percentage", "operator": "GreaterThan", "threshold": 80}},
                   {"name": "sql-tienda-prod-storage", "resourceGroup": "rg-tienda-monitoring", "severity": 1, "enabled": True,
                    "scopes": [_rid("rg-tienda-data", "Microsoft.Sql/servers", "sql-tienda-prod/databases/tienda")], "description": "Espacio de BD > 90%",
                    "criteria": {"metricName": "storage_percent", "operator": "GreaterThan", "threshold": 90}},
                   {"name": "evh-orders-consumer-lag", "resourceGroup": "rg-tienda-monitoring", "severity": 2, "enabled": False,
                    "scopes": [_rid("rg-tienda-data", "Microsoft.EventHub/namespaces", "evhns-tienda-prod")], "description": "Lag del consumer group analytics",
                    "criteria": {"metricName": "IncomingMessages", "operator": "GreaterThan", "threshold": 50000}}]
    # Event Hubs
    W["eventhubs"] = [{"name": "evhns-tienda-prod", "resourceGroup": "rg-tienda-data", "location": "westeurope", "sku": {"name": "Standard", "capacity": 2},
                       "isAutoInflateEnabled": False, "kafkaEnabled": True, "serviceBusEndpoint": "https://evhns-tienda-prod.servicebus.windows.net:443/",
                       "hubs": [{"name": "orders", "partitionCount": 8, "messageRetentionInDays": 3, "status": "Active", "consumerGroups": ["$Default", "analytics", "databricks"]},
                                {"name": "payments", "partitionCount": 4, "messageRetentionInDays": 7, "status": "Active", "consumerGroups": ["$Default", "fraud"]},
                                {"name": "audit", "partitionCount": 2, "messageRetentionInDays": 1, "status": "Active", "consumerGroups": ["$Default"]}],
                       "rules": [{"name": "RootManageSharedAccessKey", "rights": ["Listen", "Manage", "Send"]}, {"name": "databricks-listen", "rights": ["Listen"]}]},
                      {"name": "evhns-tienda-nonprod", "resourceGroup": "rg-tienda-data", "location": "westeurope", "sku": {"name": "Basic", "capacity": 1},
                       "isAutoInflateEnabled": False, "kafkaEnabled": False, "serviceBusEndpoint": "https://evhns-tienda-nonprod.servicebus.windows.net:443/",
                       "hubs": [{"name": "orders", "partitionCount": 2, "messageRetentionInDays": 1, "status": "Active", "consumerGroups": ["$Default"]}],
                       "rules": [{"name": "RootManageSharedAccessKey", "rights": ["Listen", "Manage", "Send"]}]}]
    # Azure SQL
    W["sql"] = [{"name": "sql-tienda-prod", "resourceGroup": "rg-tienda-data", "location": "westeurope", "fullyQualifiedDomainName": "sql-tienda-prod.database.windows.net",
                 "administratorLogin": "tiendaadmin", "version": "12.0", "publicNetworkAccess": "Enabled", "minimalTlsVersion": "1.2",
                 "firewall": [{"name": "AllowAllWindowsAzureIps", "startIpAddress": "0.0.0.0", "endIpAddress": "0.0.0.0"},
                              {"name": "office-madrid", "startIpAddress": "81.44.12.0", "endIpAddress": "81.44.12.255"},
                              {"name": "temp-debug-luis", "startIpAddress": "0.0.0.0", "endIpAddress": "255.255.255.255"}],
                 "dbs": [{"name": "tienda", "sku": {"name": "S3", "tier": "Standard", "capacity": 100}, "maxSizeBytes": 250 * 1024 ** 3, "usedGb": 231.4,
                          "status": "Online", "zoneRedundant": False, "backupStorageRedundancy": "Geo"},
                         {"name": "reporting", "sku": {"name": "GP_S_Gen5_2", "tier": "GeneralPurpose", "capacity": 2}, "maxSizeBytes": 32 * 1024 ** 3, "usedGb": 6.2,
                          "status": "Paused", "zoneRedundant": False, "backupStorageRedundancy": "Local"},
                         {"name": "master", "sku": {"name": "System", "tier": "System", "capacity": 0}, "maxSizeBytes": 32 * 1024 ** 3, "usedGb": 0.1,
                          "status": "Online", "zoneRedundant": False, "backupStorageRedundancy": "Local"}]},
                {"name": "sql-tienda-nonprod", "resourceGroup": "rg-tienda-data", "location": "westeurope", "fullyQualifiedDomainName": "sql-tienda-nonprod.database.windows.net",
                 "administratorLogin": "tiendaadmin", "version": "12.0", "publicNetworkAccess": "Enabled", "minimalTlsVersion": "1.2",
                 "firewall": [{"name": "AllowAllWindowsAzureIps", "startIpAddress": "0.0.0.0", "endIpAddress": "0.0.0.0"}],
                 "dbs": [{"name": "tienda-dev", "sku": {"name": "Basic", "tier": "Basic", "capacity": 5}, "maxSizeBytes": 2 * 1024 ** 3, "usedGb": 0.8,
                          "status": "Online", "zoneRedundant": False, "backupStorageRedundancy": "Local"},
                         {"name": "tienda-pre", "sku": {"name": "S1", "tier": "Standard", "capacity": 20}, "maxSizeBytes": 250 * 1024 ** 3, "usedGb": 41.0,
                          "status": "Online", "zoneRedundant": False, "backupStorageRedundancy": "Local"}]}]
    # Storage / ADLS Gen2
    W["storage"] = [
        {"name": "sttiendaprod", "resourceGroup": "rg-tienda-prod", "location": "westeurope", "kind": "StorageV2", "sku": {"name": "Standard_ZRS"},
         "isHnsEnabled": False, "allowBlobPublicAccess": True, "minimumTlsVersion": "TLS1_2", "enableHttpsTrafficOnly": True,
         "containers": {"uploads": {"publicAccess": "blob", "blobs": {"img/logo.png": 48211, "img/banner.jpg": 381022}},
                        "backups": {"publicAccess": None, "blobs": {"mysql/tienda-2026-12-15.sql.gz": 182_331_221, "mysql/tienda-2026-12-16.sql.gz": 183_002_118}}}, "fs": {}},
        {"name": "sttiendadev", "resourceGroup": "rg-tienda-dev", "location": "westeurope", "kind": "StorageV2", "sku": {"name": "Standard_LRS"},
         "isHnsEnabled": False, "allowBlobPublicAccess": False, "minimumTlsVersion": "TLS1_2", "enableHttpsTrafficOnly": True,
         "containers": {"uploads": {"publicAccess": None, "blobs": {"img/test.png": 1022}}}, "fs": {}},
        {"name": "sttiendadatalake", "resourceGroup": "rg-tienda-data", "location": "westeurope", "kind": "StorageV2", "sku": {"name": "Standard_GRS"},
         "isHnsEnabled": True, "allowBlobPublicAccess": False, "minimumTlsVersion": "TLS1_2", "enableHttpsTrafficOnly": True, "containers": {},
         "fs": {"raw": {"orders/2026/12/16/part-0000.parquet": 41_221_002, "orders/2026/12/17/part-0000.parquet": 12_002_331, "payments/2026/12/16/part-0000.parquet": 9_221_008},
                "curated": {"sales/daily/2026-12-16.delta": 2_210_331, "sales/_delta_log/00000000000000000042.json": 4_112},
                "sandbox": {}}},
    ]
    W["databricks"] = [{"name": "dbw-tienda-analytics", "resourceGroup": "rg-tienda-data", "location": "westeurope", "sku": {"name": "premium"},
                        "workspaceUrl": f"adb-{int(sha('dbw', 8), 16) % 10 ** 16}.7.azuredatabricks.net", "managedResourceGroupId": f"/subscriptions/{AZ_SUB}/resourceGroups/databricks-rg-tienda-analytics",
                        "provisioningState": "Succeeded", "parameters": {"enableNoPublicIp": {"value": True}, "customVirtualNetworkId": {"value": _rid("rg-tienda-network", "Microsoft.Network/virtualNetworks", "vnet-tienda-data")}}}]
    W["functionapps"] = [
        {"name": "func-tienda-webhooks-prod", "resourceGroup": "rg-tienda-prod", "location": "westeurope", "state": "Running", "kind": "functionapp,linux",
         "defaultHostName": "func-tienda-webhooks-prod.azurewebsites.net", "runtime": "PYTHON|3.11", "httpsOnly": True,
         "settings": {"FUNCTIONS_WORKER_RUNTIME": "python", "FUNCTIONS_EXTENSION_VERSION": "~4", "APPLICATIONINSIGHTS_CONNECTION_STRING": "InstrumentationKey=" + _guid("ikprod"),
                      "STRIPE_KEY": "@Microsoft.KeyVault(SecretUri=https://kv-tienda-prod.vault.azure.net/secrets/stripe-api-key/)",
                      "EVENTHUB_CONN": "Endpoint=sb://evhns-tienda-prod.servicebus.windows.net/;SharedAccessKeyName=RootManageSharedAccessKey;SharedAccessKey=" + sha("evhkey", 44)},
         "functions": ["stripe_webhook", "order_events", "nightly_report"]},
        {"name": "func-tienda-thumbs-dev", "resourceGroup": "rg-tienda-dev", "location": "westeurope", "state": "Stopped", "kind": "functionapp,linux",
         "defaultHostName": "func-tienda-thumbs-dev.azurewebsites.net", "runtime": "NODE|18", "httpsOnly": False,
         "settings": {"FUNCTIONS_WORKER_RUNTIME": "node", "FUNCTIONS_EXTENSION_VERSION": "~4", "WEBSITE_NODE_DEFAULT_VERSION": "~18"},
         "functions": ["make_thumbnail"]}]
    # Red
    W["vnets"] = [
        {"name": "vnet-tienda-hub", "resourceGroup": "rg-tienda-network", "location": "westeurope", "addressSpace": {"addressPrefixes": ["10.100.0.0/16"]},
         "subnets": [{"name": "GatewaySubnet", "addressPrefix": "10.100.0.0/27"}, {"name": "AzureFirewallSubnet", "addressPrefix": "10.100.1.0/26"},
                     {"name": "snet-bastion", "addressPrefix": "10.100.2.0/27", "networkSecurityGroup": "nsg-bastion"}],
         "peerings": [{"name": "hub-to-prod", "remote": "vnet-tienda-prod", "peeringState": "Connected", "allowGatewayTransit": True},
                      {"name": "hub-to-nonprod", "remote": "vnet-tienda-nonprod", "peeringState": "Connected", "allowGatewayTransit": True}]},
        {"name": "vnet-tienda-prod", "resourceGroup": "rg-tienda-network", "location": "westeurope", "addressSpace": {"addressPrefixes": ["10.10.0.0/16"]},
         "subnets": [{"name": "snet-aks-nodes", "addressPrefix": "10.10.0.0/22", "networkSecurityGroup": "nsg-aks-prod"}, {"name": "snet-private-endpoints", "addressPrefix": "10.10.8.0/24"}],
         "peerings": [{"name": "prod-to-hub", "remote": "vnet-tienda-hub", "peeringState": "Connected", "useRemoteGateways": True}]},
        {"name": "vnet-tienda-nonprod", "resourceGroup": "rg-tienda-network", "location": "westeurope", "addressSpace": {"addressPrefixes": ["10.20.0.0/16"]},
         "subnets": [{"name": "snet-aks-dev", "addressPrefix": "10.20.0.0/22"}, {"name": "snet-aks-pre", "addressPrefix": "10.20.4.0/22"}],
         "peerings": [{"name": "nonprod-to-hub", "remote": "vnet-tienda-hub", "peeringState": "Disconnected", "useRemoteGateways": True}]},
        {"name": "vnet-tienda-data", "resourceGroup": "rg-tienda-network", "location": "westeurope", "addressSpace": {"addressPrefixes": ["10.30.0.0/16"]},
         "subnets": [{"name": "snet-dbw-public", "addressPrefix": "10.30.0.0/24"}, {"name": "snet-dbw-private", "addressPrefix": "10.30.1.0/24"}], "peerings": []}]
    W["nsgs"] = [
        {"name": "nsg-aks-prod", "resourceGroup": "rg-tienda-network", "location": "westeurope", "rules": [
            {"name": "allow-https-in", "priority": 100, "direction": "Inbound", "access": "Allow", "protocol": "Tcp", "sourceAddressPrefix": "Internet", "destinationPortRange": "443"},
            {"name": "allow-lb-probe", "priority": 110, "direction": "Inbound", "access": "Allow", "protocol": "*", "sourceAddressPrefix": "AzureLoadBalancer", "destinationPortRange": "*"},
            {"name": "deny-all-in", "priority": 4000, "direction": "Inbound", "access": "Deny", "protocol": "*", "sourceAddressPrefix": "*", "destinationPortRange": "*"}]},
        {"name": "nsg-bastion", "resourceGroup": "rg-tienda-network", "location": "westeurope", "rules": [
            {"name": "allow-ssh-any", "priority": 100, "direction": "Inbound", "access": "Allow", "protocol": "Tcp", "sourceAddressPrefix": "*", "destinationPortRange": "22"},
            {"name": "allow-rdp-office", "priority": 110, "direction": "Inbound", "access": "Allow", "protocol": "Tcp", "sourceAddressPrefix": "81.44.12.0/24", "destinationPortRange": "3389"}]}]
    W["vgws"] = [{"name": "vgw-tienda-hub", "resourceGroup": "rg-tienda-network", "location": "westeurope", "gatewayType": "Vpn", "vpnType": "RouteBased",
                  "sku": {"name": "VpnGw2AZ", "tier": "VpnGw2AZ"}, "enableBgp": True, "activeActive": True,
                  "bgpSettings": {"asn": 65515, "bgpPeeringAddress": "10.100.0.4,10.100.0.5"}, "provisioningState": "Succeeded"}]
    W["vpnconns"] = [
        {"name": "cn-onprem-madrid", "resourceGroup": "rg-tienda-network", "connectionType": "IPsec", "connectionStatus": "Connected", "enableBgp": True,
         "localNetworkGateway": "lgw-madrid-dc", "remoteAddress": "81.44.12.1", "ingressBytesTransferred": 9_221_331_002, "egressBytesTransferred": 4_120_021_771,
         "sharedKeyHash": sha("psk-mad", 12), "ipsecPolicies": []},
        {"name": "cn-aws-tienda-tgw", "resourceGroup": "rg-tienda-network", "connectionType": "IPsec", "connectionStatus": "NotConnected", "enableBgp": True,
         "localNetworkGateway": "lgw-aws-tgw", "remoteAddress": "52.18.44.21", "ingressBytesTransferred": 0, "egressBytesTransferred": 18_221,
         "sharedKeyHash": sha("psk-aws-old", 12), "x-expected": sha("psk-aws", 12),
         "ipsecPolicies": [{"ikeEncryption": "AES256", "ikeIntegrity": "SHA256", "dhGroup": "DHGroup14", "ipsecEncryption": "AES256", "ipsecIntegrity": "SHA256", "pfsGroup": "PFS2048", "saLifeTimeSeconds": 3600}]}]
    W["lgws"] = [{"name": "lgw-madrid-dc", "gatewayIpAddress": "81.44.12.1", "bgpSettings": {"asn": 65010, "bgpPeeringAddress": "192.168.255.1"}},
                 {"name": "lgw-aws-tgw", "gatewayIpAddress": "52.18.44.21", "bgpSettings": {"asn": 64512, "bgpPeeringAddress": "169.254.21.1"}}]
    W["pips"] = [{"name": "pip-vgw-hub-1", "resourceGroup": "rg-tienda-network", "ipAddress": "20.86.14.201", "publicIPAllocationMethod": "Static", "sku": {"name": "Standard"}},
                 {"name": "pip-vgw-hub-2", "resourceGroup": "rg-tienda-network", "ipAddress": "20.86.14.202", "publicIPAllocationMethod": "Static", "sku": {"name": "Standard"}},
                 {"name": "pip-bastion", "resourceGroup": "rg-tienda-network", "ipAddress": "20.86.15.10", "publicIPAllocationMethod": "Static", "sku": {"name": "Standard"}},
                 {"name": "pip-old-lb", "resourceGroup": "rg-tienda-prod", "ipAddress": "20.86.99.4", "publicIPAllocationMethod": "Static", "sku": {"name": "Basic"},
                  "ipConfiguration": None}]
    W["pes"] = [{"name": f"pe-{n}", "resourceGroup": "rg-tienda-network", "subnet": "snet-private-endpoints", "target": t, "groupIds": [g_],
                 "privateIp": f"10.10.8.{4 + i}", "connectionState": "Approved"}
                for i, (n, t, g_) in enumerate((("kv-tienda-prod", "kv-tienda-prod", "vault"), ("sql-tienda-prod", "sql-tienda-prod", "sqlServer"),
                                                 ("sttiendadatalake", "sttiendadatalake", "dfs")))]
    W["dnszones"] = [{"name": z, "resourceGroup": "rg-tienda-network", "numberOfRecordSets": n} for z, n in
                     (("privatelink.vaultcore.azure.net", 2), ("privatelink.database.windows.net", 2), ("privatelink.dfs.core.windows.net", 2),
                      ("privatelink.westeurope.azmk8s.io", 4))]
    W["aro"] = [{"name": "aro-tienda-legacy", "resourceGroup": "rg-tienda-aro", "location": "westeurope", "provisioningState": "Succeeded",
                 "clusterProfile": {"version": "4.14.16", "domain": "tiendalegacy", "fipsValidatedModules": "Disabled"},
                 "apiserverProfile": {"url": "https://api.tiendalegacy.westeurope.aroapp.io:6443/", "visibility": "Private", "ip": "10.40.0.10"},
                 "consoleProfile": {"url": "https://console-openshift-console.apps.tiendalegacy.westeurope.aroapp.io/"},
                 "masterProfile": {"vmSize": "Standard_D8s_v3"}, "workerProfiles": [{"name": "worker", "vmSize": "Standard_D4s_v3", "count": 3}],
                 "kubeadminPassword": sha("aro-kubeadmin", 5) + "-" + sha("aro2", 5) + "-" + sha("aro3", 5) + "-" + sha("aro4", 5)}]
    W["devops"] = {"org": "https://dev.azure.com/tienda", "projects": [{"name": "plataforma", "id": _guid("adop1"), "state": "wellFormed", "visibility": "private"},
                                                                       {"name": "tienda-apps", "id": _guid("adop2"), "state": "wellFormed", "visibility": "private"}],
                   "pipelines": [{"id": 12, "name": "infra-aks", "project": "plataforma", "folder": "\\infra", "repo": "infra-azure", "path": "/pipelines/aks.yml"},
                                 {"id": 14, "name": "infra-network", "project": "plataforma", "folder": "\\infra", "repo": "infra-azure", "path": "/pipelines/network.yml"},
                                 {"id": 21, "name": "php-api-ci", "project": "tienda-apps", "folder": "\\", "repo": "php-api", "path": "/azure-pipelines.yml"},
                                 {"id": 22, "name": "webapp-ci", "project": "tienda-apps", "folder": "\\", "repo": "webapp", "path": "/azure-pipelines.yml"}],
                   "runs": [{"id": 1800 + i, "pipeline": p, "result": r, "status": "completed", "sourceBranch": "refs/heads/main",
                             "queueTime": ago_iso(3600 * (30 - i * 4)), "finishTime": ago_iso(3600 * (30 - i * 4) - 600), "requestedFor": u,
                             "x-log": lg}
                            for i, (p, r, u, lg) in enumerate(((12, "succeeded", "ana", ""), (21, "succeeded", "dev1", ""),
                                                               (14, "failed", "pablo", "##[error]Error: creating Virtual Network Gateway Connection \"cn-aws-tienda-tgw\": "
                                                                                       "IPsec shared key does not match the remote peer (IKE_SA_INIT failed)"),
                                                               (22, "succeeded", "ana", ""), (12, "canceled", "ana", ""), (21, "failed", "dev1",
                                                                                                                         "##[error]PHPUnit: 2 tests failed (OrderTotalsTest)")))],
                   "variablegroups": [{"id": 3, "name": "tienda-prod-secrets", "type": "AzureKeyVault", "project": "tienda-apps",
                                       "providerData": {"vault": "kv-tienda-prod", "serviceEndpointId": _guid("se1")}, "variables": {"db-password": {"isSecret": True}}}]}
    W["defender"] = {}
    return W


def _az_find(W, kind, name, rg=None, label=None):
    for x in W.get(kind, []):
        if x["name"] == name and (not rg or x.get("resourceGroup") in (None, rg)):
            return x
    if label:
        raise Fail(f"ERROR: (ResourceNotFound) The Resource '{label}/{name}' under resource group '{rg or '?'}' was not found. For more details please go to https://aka.ms/ARMResourceNotFoundFix\nCode: ResourceNotFound")
    return None


def _need(o, *keys):
    miss = [k for k in keys if not o.get(k)]
    if miss:
        raise Fail("ERROR: the following arguments are required: " + ", ".join("--" + (k if k != "g" else "resource-group/-g") for k in miss))


# ------------------------------------------------------------------ KQL mínimo para Log Analytics / App Insights
def _kql_tables(sess, env):
    """Tablas sintéticas coherentes con el estado de los clústeres AKS."""
    store = sess.store
    cl = f"aks-{env}"
    now_ = __import__("time").time()
    import datetime as _dt

    def ts(sec_ago):
        return _dt.datetime.fromtimestamp(now_ - sec_ago, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    pods = store.list("Pod", None, cl)
    nodes = store.list("Node", "", cl)
    T = {"KubePodInventory": [], "ContainerLogV2": [], "KubeNodeInventory": [], "Heartbeat": [], "AppRequests": [], "AppExceptions": [],
         "AzureActivity": [], "KubeEvents": []}
    for p in pods:
        ready = k8s.pod_is_ready(p)
        cs = (p.get("status") or {}).get("containerStatuses") or [{}]
        restarts = sum(int(c.get("restartCount") or 0) for c in cs)
        phase = (p.get("status") or {}).get("phase", "Running")
        T["KubePodInventory"].append({"TimeGenerated": ts(60), "ClusterName": cl, "Namespace": p["_ns"], "Name": p["_name"], "PodStatus": phase,
                                      "ContainerRestartCount": restarts, "Computer": p["spec"].get("nodeName") or "", "ControllerName": p["_name"].rsplit("-", 2)[0]})
        app = p["metadata"].get("labels", {}).get("app", p["_name"].rsplit("-", 2)[0])
        for i in range(6):
            h = int(sha(p["_name"] + str(i), 4), 16)
            lvl = "error" if (not ready and i % 2 == 0) or h % 17 == 0 else "info"
            msg = (f"{app}: upstream connect error or disconnect/reset before headers (503)" if lvl == "error" and not ready else
                   f"{app}: request failed: SQLSTATE[HY000] [2002] Connection timed out" if lvl == "error" else
                   f"{app}: GET /health 200 {h % 40}ms")
            T["ContainerLogV2"].append({"TimeGenerated": ts(30 + i * 90 + h % 60), "Computer": p["spec"].get("nodeName") or "", "PodNamespace": p["_ns"],
                                        "PodName": p["_name"], "ContainerName": app, "LogLevel": lvl, "LogMessage": msg})
        if restarts or not ready:
            T["KubeEvents"].append({"TimeGenerated": ts(120), "ClusterName": cl, "Namespace": p["_ns"], "Name": p["_name"], "Reason": "BackOff" if restarts else "Unhealthy",
                                    "Message": "Back-off restarting failed container" if restarts else "Readiness probe failed: HTTP probe failed with statuscode: 503",
                                    "KubeEventType": "Warning"})
    for n in nodes:
        ready = all(c.get("status") == "True" for c in n["status"].get("conditions", []) if c.get("type") == "Ready")
        T["KubeNodeInventory"].append({"TimeGenerated": ts(60), "ClusterName": cl, "Computer": n["_name"], "Status": "Ready" if ready else "NotReady",
                                       "KubeletVersion": n["status"]["nodeInfo"]["kubeletVersion"], "Labels": json.dumps(n["metadata"]["labels"])})
        for i in range(3):
            T["Heartbeat"].append({"TimeGenerated": ts(60 * i + 5), "Computer": n["_name"], "OSType": "Linux", "Category": "Direct Agent"})
    for i in range(40):
        h = int(sha(env + "req" + str(i), 6), 16)
        name, code = [("GET /api/orders", 200), ("POST /api/payments", 201), ("GET /api/products", 200), ("POST /api/payments", 502), ("GET /api/orders", 500)][h % 5]
        if env != "prod" and code >= 500:
            code = 200
        T["AppRequests"].append({"TimeGenerated": ts(i * 75 + h % 60), "Name": name, "ResultCode": str(code), "DurationMs": float(20 + h % 900),
                                 "Success": code < 400, "AppRoleName": "php-api" if "orders" in name or "products" in name else "go-payments", "OperationId": sha(str(i) + env, 32)})
        if code >= 500:
            T["AppExceptions"].append({"TimeGenerated": ts(i * 75 + h % 60), "ProblemId": "GuzzleHttp\\Exception\\ServerException at PaymentsClient.php:88" if code == 502 else
                                       "PDOException at OrderRepository.php:142", "OuterMessage": "Server error: `POST https://payments.tienda.internal/charge` resulted in a `502 Bad Gateway`"
                                       if code == 502 else "SQLSTATE[08006] could not connect to server", "AppRoleName": "php-api", "OperationId": sha(str(i) + env, 32)})
    for ts_, action, target, detail in sess.conn.execute("SELECT ts, action, target, detail FROM cmd_audit WHERE user_id=? AND cluster=? ORDER BY id DESC LIMIT 40",
                                                         (sess.uid, cl)).fetchall():
        T["AzureActivity"].append({"TimeGenerated": ts_, "OperationNameValue": action.upper().replace(".", "/"), "Caller": f"{sess.username}@tienda.example.com",
                                   "ResourceGroup": f"rg-tienda-{env}", "_ResourceId": target, "ActivityStatusValue": "Success", "Properties": detail})
    T["AppRequests"].sort(key=lambda r: r["TimeGenerated"], reverse=True)
    # alias de App Insights clásico
    T["requests"] = [{"timestamp": r["TimeGenerated"], "name": r["Name"], "resultCode": r["ResultCode"], "duration": r["DurationMs"], "success": r["Success"],
                      "cloud_RoleName": r["AppRoleName"], "operation_Id": r["OperationId"]} for r in T["AppRequests"]]
    T["exceptions"] = [{"timestamp": r["TimeGenerated"], "problemId": r["ProblemId"], "outerMessage": r["OuterMessage"], "cloud_RoleName": r["AppRoleName"]}
                       for r in T["AppExceptions"]]
    return T


def _kql_val(tok):
    tok = tok.strip()
    if (tok.startswith('"') and tok.endswith('"')) or (tok.startswith("'") and tok.endswith("'")):
        return tok[1:-1]
    m = _re.fullmatch(r"ago\((\d+)([smhd])\)", tok)
    if m:
        import datetime as _dt
        sec = int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]
        return (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    if tok in ("true", "false"):
        return tok == "true"
    try:
        return float(tok) if "." in tok else int(tok)
    except ValueError:
        return tok


def _kql_cond(cond):
    m = _re.fullmatch(r"\s*(\w+)\s*(==|!=|>=|<=|>|<|=~|!contains|contains_cs|contains|!has|has|startswith|endswith|in)\s*(.+?)\s*", cond)
    if not m:
        raise Fail(f"ERROR: (BadArgumentError) The request had some invalid properties\nCode: BadArgumentError\nMessage: Query could not be parsed at '{cond.strip()}' (simulador: KQL básico)")
    col, op, raw = m.groups()
    if op == "in":
        vals = [_kql_val(x) for x in raw.strip("()").split(",")]
    else:
        val = _kql_val(raw)

    def f(r):
        v = r.get(col)
        if v is None:
            return False
        if op == "in":
            return v in vals
        sv, sval = str(v).lower(), str(val).lower()
        if op == "==":
            return v == val if not isinstance(val, str) else str(v) == val
        if op == "=~":
            return sv == sval
        if op == "!=":
            return str(v) != str(val)
        if op in ("contains", "has"):
            return sval in sv
        if op == "contains_cs":
            return str(val) in str(v)
        if op in ("!contains", "!has"):
            return sval not in sv
        if op == "startswith":
            return sv.startswith(sval)
        if op == "endswith":
            return sv.endswith(sval)
        try:
            a, b = (float(v), float(val)) if not isinstance(val, str) else (str(v), val)
        except (TypeError, ValueError):
            a, b = str(v), str(val)
        return {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]
    return f


def _kql(tables, q):
    parts = [p.strip() for p in _re.split(r"\|(?=(?:[^\"']|\"[^\"]*\"|'[^']*')*$)", q.strip()) if p.strip()]
    if not parts:
        raise Fail("ERROR: (BadArgumentError) Query is empty")
    tname = parts[0].split()[0]
    if tname not in tables:
        raise Fail(f"ERROR: (BadArgumentError) The request had some invalid properties\nCode: BadArgumentError\nMessage: 'where' operator: Failed to resolve table or column expression named '{tname}'")
    rows = [dict(r) for r in tables[tname]]
    for p in parts[1:]:
        op, _, rest = p.partition(" ")
        op = op.lower()
        if op == "where":
            for c_ in _re.split(r"\s+and\s+", rest, flags=_re.I):
                alts = [_kql_cond(x) for x in _re.split(r"\s+or\s+", c_, flags=_re.I)]
                rows = [r for r in rows if any(a(r) for a in alts)]
        elif op in ("take", "limit"):
            rows = rows[:int(rest)]
        elif op in ("sort", "order"):
            m = _re.fullmatch(r"by\s+(\w+)(?:\s+(asc|desc))?", rest.strip())
            if m:
                rows.sort(key=lambda r: (r.get(m.group(1)) is None, r.get(m.group(1))), reverse=(m.group(2) or "desc") == "desc")
        elif op == "top":
            m = _re.fullmatch(r"(\d+)\s+by\s+(\w+)(?:\s+(asc|desc))?", rest.strip())
            if m:
                rows.sort(key=lambda r: (r.get(m.group(2)) is None, r.get(m.group(2))), reverse=(m.group(3) or "desc") == "desc")
                rows = rows[:int(m.group(1))]
        elif op in ("project", "project-away"):
            cols = [c_.strip() for c_ in rest.split(",") if c_.strip()]
            if op == "project":
                rows = [{c_: r.get(c_) for c_ in cols} for r in rows]
            else:
                rows = [{k: v for k, v in r.items() if k not in cols} for r in rows]
        elif op == "count":
            rows = [{"Count": len(rows)}]
        elif op == "distinct":
            cols = [c_.strip() for c_ in rest.split(",")]
            seen, out = set(), []
            for r in rows:
                k = tuple(r.get(c_) for c_ in cols)
                if k not in seen:
                    seen.add(k)
                    out.append({c_: r.get(c_) for c_ in cols})
            rows = out
        elif op == "summarize":
            m = _re.fullmatch(r"(?:(\w+)\s*=\s*)?(count|dcount|avg|max|min|sum)\((\w*)\)(?:\s+by\s+(.+))?", rest.strip())
            if not m:
                raise Fail("ERROR: (BadArgumentError) (simulador) summarize soporta: count(), dcount(col), avg/max/min/sum(col) [by col1, col2]")
            alias, fn, arg, by = m.groups()
            keys = [b.strip() for b in (by or "").split(",") if b.strip()]
            groups = {}
            for r in rows:
                groups.setdefault(tuple(r.get(k) for k in keys), []).append(r)
            out = []
            for k, rs in groups.items():
                vals = [r.get(arg) for r in rs if r.get(arg) is not None] if arg else []
                nums = [float(v) for v in vals if isinstance(v, (int, float))]
                agg = {"count": len(rs), "dcount": len(set(map(str, vals))), "avg": round(sum(nums) / len(nums), 2) if nums else None,
                       "max": max(vals) if vals else None, "min": min(vals) if vals else None, "sum": sum(nums)}[fn]
                out.append({**dict(zip(keys, k)), (alias or f"{fn}_{arg}" if arg else alias or f"{fn}_"): agg})
            rows = sorted(out, key=lambda r: -(r.get(alias or "count_") or 0) if fn == "count" else 0)
        elif op == "extend":
            pass
        else:
            raise Fail(f"ERROR: (BadArgumentError) (simulador) operador KQL no soportado: '{op}'. Soportados: where, take/limit, project, project-away, sort/order by, top, summarize, count, distinct")
    return [{**r, "TableName": "PrimaryResult"} for r in rows]


# ------------------------------------------------------------------ AKS: nodepools, add-ons, OIDC / Workload Identity
def _aks_ensure(sess, a):
    """Completa los registros cloud.aks antiguos con los campos nuevos (migración perezosa)."""
    env = k8s.cluster_env(a["name"])
    changed = False
    defaults = {"oidcIssuerProfile": {"enabled": env != "dev", "issuerUrl": f"https://westeurope.oic.prod-aks.azure.com/{AZ_TENANT}/{_guid('oidc' + env)}/" if env != "dev" else None},
                "securityProfile": {"workloadIdentity": {"enabled": env == "prod"}, "defender": {"securityMonitoring": {"enabled": env == "prod"}}},
                "addonProfiles": {"azureKeyvaultSecretsProvider": {"enabled": env != "dev", "config": {"enableSecretRotation": "true" if env == "prod" else "false"}},
                                  "omsagent": {"enabled": True, "config": {"logAnalyticsWorkspaceResourceID": _rid("rg-tienda-monitoring", "Microsoft.OperationalInsights/workspaces", f"log-tienda-{env}")}},
                                  "azurepolicy": {"enabled": env == "prod"}, "ingressApplicationGateway": {"enabled": False}},
                "autoUpgradeProfile": {"upgradeChannel": "patch" if env == "prod" else "stable", "nodeOSUpgradeChannel": "NodeImage"},
                "id": _rid(a["resourceGroup"], "Microsoft.ContainerService/managedClusters", a["name"])}
    for k, v in defaults.items():
        if k not in a:
            a[k] = v
            changed = True
    for p in a["agentPoolProfiles"]:
        for k, v in (("orchestratorVersion", a["kubernetesVersion"]), ("nodeImageVersion", "AKSUbuntu-2204gen2containerd-202411.12.0"),
                     ("osSKU", "Ubuntu"), ("maxPods", 110), ("nodeLabels", {}), ("nodeTaints", []), ("provisioningState", "Succeeded")):
            if k not in p:
                p[k] = v
                changed = True
    if changed:
        sess.store.put("cloud.aks", a["name"], a)
    return a


def _aks_pool_nodes(sess, a, pool):
    """Ajusta los Node de Kubernetes de un nodepool concreto (nombre aks-<pool>-<hash>-vmss00000N)."""
    from ..seed import node_obj
    cluster = a["name"]
    nodes = [n for n in sess.store.list("Node", "", cluster) if n["metadata"]["labels"].get("agentpool", "nodepool1") == pool["name"]]
    want = int(pool["count"]) if a.get("powerState", "Running") == "Running" else 0
    base = (nodes[0]["_name"].rsplit("vmss", 1)[0] + "vmss") if nodes else f"aks-{pool['name']}-{int(sha(cluster + pool['name'], 8), 16) % 10 ** 8:08d}-vmss"
    used = {n["_name"] for n in nodes}
    i = 0
    created = now_iso()
    while len(nodes) < want:
        name = f"{base}{i:06d}"
        i += 1
        if name in used:
            continue
        o_ = node_obj(cluster, name, i, created, 16 if pool.get("vmSize", "").endswith("D4s_v5") else 32, 4 if pool.get("vmSize", "").endswith("D4s_v5") else 8)
        o_["metadata"]["labels"].update({"agentpool": pool["name"], "kubernetes.azure.com/mode": pool.get("mode", "User").lower(),
                                         "node.kubernetes.io/instance-type": pool.get("vmSize", "Standard_D4s_v5"), **(pool.get("nodeLabels") or {})})
        if pool.get("nodeTaints"):
            o_["spec"]["taints"] = [dict(zip(("key", "value"), t.split(":")[0].split("=", 1)), effect=t.split(":")[1] if ":" in t else "NoSchedule") for t in pool["nodeTaints"]]
        o_["status"]["nodeInfo"]["kubeletVersion"] = "v" + pool.get("orchestratorVersion", a["kubernetesVersion"])
        sess.store.put("Node", name, o_, "", cluster)
        o_["_name"] = name
        nodes.append(o_)
        used.add(name)
    for n in sorted(nodes, key=lambda x: x["_name"])[want:]:
        for p in sess.store.list("Pod", None, cluster):
            if p["spec"].get("nodeName") == n["_name"]:
                sess.store.delete("Pod", p["_name"], p["_ns"], cluster)
        sess.store.delete("Node", n["_name"], "", cluster)
    for n in sess.store.list("Node", "", cluster):
        if n["metadata"]["labels"].get("agentpool", "nodepool1") == pool["name"]:
            kv = "v" + pool.get("orchestratorVersion", a["kubernetesVersion"])
            if n["status"]["nodeInfo"]["kubeletVersion"] != kv:
                n["status"]["nodeInfo"]["kubeletVersion"] = kv
                sess.store.put("Node", n["_name"], n, "", cluster)
    sess.touch(cluster)


AKS_VERSIONS = ["1.28.13", "1.29.4", "1.29.7", "1.29.9", "1.30.3", "1.30.5", "1.31.1"]


def _vkey(v):
    return tuple(int(x) for x in _re.findall(r"\d+", v)[:3])


def az_aks_ext(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    for e in ("dev", "pre", "prod"):
        x = sess.store.get("cloud.aks", f"aks-{e}")
        if x:
            _aks_ensure(sess, x)
    if sub == "nodepool":
        act = pos[2] if len(pos) > 2 else None
        if act not in ("add", "delete", "upgrade", "get-upgrades", "show", "list", "scale", "update"):
            return NotImplemented
        _need(o, "g", "cluster-name")
        a = _aks(sess, o["cluster-name"], o["g"])
        pools = a["agentPoolProfiles"]
        if act in ("list", "show") or (act == "update" and len(pools) == 1 and not (o.get("nodepool-labels") or o.get("node-taints") is not None or o.get("max-surge") or o.get("mode"))):
            return NotImplemented   # lo resuelve la implementación original
        name = o.get("name") or o.get("nodepool-name")
        if not name:
            raise Fail("ERROR: the following arguments are required: --name/-n")
        p = next((x for x in pools if x["name"] == name), None)
        if act == "add":
            sess.can_write(a["name"], "create", "agentPools")
            if p:
                raise Fail(f"ERROR: (AgentPoolAlreadyExists) Agent pool '{name}' already exists.")
            if not _re.fullmatch(r"[a-z][a-z0-9]{0,11}", name):
                raise Fail(f"ERROR: (InvalidParameter) The value of parameter agentPoolProfile.name is invalid: '{name}'. Linux agent pool name must start with a lowercase letter, "
                           "have max length of 12, and only have characters a-z0-9.")
            ver = o.get("kubernetes-version") or a["kubernetesVersion"]
            if _vkey(ver) > _vkey(a["kubernetesVersion"]):
                raise Fail(f"ERROR: (NodePoolMcVersionIncompatible) Node pool version {ver} and control plane version {a['kubernetesVersion']} are incompatible. "
                           "Node pool version cannot be greater than control plane version.")
            cnt = int(o.get("node-count") or 3)
            p = {"name": name, "count": cnt, "vmSize": o.get("node-vm-size") or "Standard_D4s_v5", "mode": (o.get("mode") or "User").capitalize(),
                 "osType": o.get("os-type") or "Linux", "orchestratorVersion": ver, "enableAutoScaling": bool(o.get("enable-cluster-autoscaler")),
                 "minCount": int(o["min-count"]) if o.get("min-count") else None, "maxCount": int(o["max-count"]) if o.get("max-count") else None,
                 "nodeLabels": dict(x.split("=", 1) for x in (o.get("nodepool-labels") or []) if "=" in x) if isinstance(o.get("nodepool-labels"), list) else {},
                 "nodeTaints": o.get("node-taints") or [], "maxPods": int(o.get("max-pods") or 110), "osSKU": "Ubuntu", "provisioningState": "Succeeded",
                 "nodeImageVersion": "AKSUbuntu-2204gen2containerd-202411.12.0"}
            pools.append(p)
            sess.store.put("cloud.aks", a["name"], a)
            _aks_pool_nodes(sess, a, p)
            sess.store.audit(a["name"], "az.aks.nodepool.add", name, str(cnt))
            warn = "" if p["nodeTaints"] or p["mode"] == "System" else \
                "Nota: el pool no tiene taints; cualquier pod puede programarse en él (usa --node-taints si es para cargas dedicadas)."
            return Result(_azo(o, p), warn, 0)
        if not p:
            raise Fail(f"ERROR: (NotFound) Agent pool '{name}' not found.\nCode: NotFound")
        if act == "get-upgrades":
            ups = [v for v in AKS_VERSIONS if _vkey(p["orchestratorVersion"]) < _vkey(v) <= _vkey(a["kubernetesVersion"])]
            return _azo(o, {"kubernetesVersion": p["orchestratorVersion"], "latestNodeImageVersion": "AKSUbuntu-2204gen2containerd-202412.04.0",
                            "upgrades": [{"kubernetesVersion": v, "isPreview": None} for v in ups], "name": "default", "osType": "Linux"})
        if act == "scale":
            sess.can_write(a["name"], "scale", "agentPools")
            if not str(o.get("node-count") or "").isdigit():
                raise Fail("ERROR: the following arguments are required: --node-count/-c")
            n = int(o["node-count"])
            if p.get("enableAutoScaling"):
                raise Fail("ERROR: (BadRequest) Cannot scale cluster autoscaler enabled node pool.")
            if n < (1 if p["mode"] == "System" else 0) or n > 100:
                raise Fail(f"ERROR: (InvalidParameter) node count must be between {1 if p['mode'] == 'System' else 0} and 100 for {p['mode']} pools")
            if k8s.cluster_env(a["name"]) == "prod" and n < p["count"]:
                from .kubectl import confirm_prod
                confirm_prod(sess, a["name"], f"reducir el nodepool {name} de {p['count']} a {n} nodos")
            p["count"] = n
            sess.store.put("cloud.aks", a["name"], a)
            _aks_pool_nodes(sess, a, p)
            sess.store.audit(a["name"], "az.aks.nodepool.scale", name, str(n))
            return _azo(o, p)
        if act in ("update",):
            sess.can_write(a["name"], "update", "agentPools")
            if isinstance(o.get("nodepool-labels"), list):
                p["nodeLabels"] = dict(x.split("=", 1) for x in o["nodepool-labels"] if "=" in x)
            if o.get("node-taints") is not None:
                p["nodeTaints"] = [t for t in (o["node-taints"] if isinstance(o["node-taints"], list) else [o["node-taints"]]) if t]
            if o.get("max-surge"):
                p["upgradeSettings"] = {"maxSurge": o["max-surge"]}
            if o.get("mode"):
                p["mode"] = o["mode"].capitalize()
            if o.get("enable-cluster-autoscaler") or o.get("update-cluster-autoscaler"):
                if not (o.get("min-count") and o.get("max-count")):
                    raise Fail("ERROR: Please specify both min-count and max-count when enabling/updating cluster autoscaler")
                if int(o["min-count"]) > int(o["max-count"]):
                    raise Fail("ERROR: value of min-count should be less than or equal to value of max-count")
                p.update(enableAutoScaling=True, minCount=int(o["min-count"]), maxCount=int(o["max-count"]))
                p["count"] = max(p["minCount"], min(p["maxCount"], p["count"]))
            elif o.get("disable-cluster-autoscaler"):
                p.update(enableAutoScaling=False, minCount=None, maxCount=None)
            sess.store.put("cloud.aks", a["name"], a)
            _aks_pool_nodes(sess, a, p)
            for n in sess.store.list("Node", "", a["name"]):
                if n["metadata"]["labels"].get("agentpool", "nodepool1") == p["name"]:
                    n["metadata"]["labels"].update(p.get("nodeLabels") or {})
                    if p.get("nodeTaints"):
                        n["spec"]["taints"] = [dict(zip(("key", "value"), t.split(":")[0].split("=", 1)), effect=t.split(":")[1] if ":" in t else "NoSchedule") for t in p["nodeTaints"]]
                    else:
                        n["spec"].pop("taints", None)
                    sess.store.put("Node", n["_name"], n, "", a["name"])
            sess.touch(a["name"])
            return _azo(o, p)
        if act == "delete":
            sess.can_write(a["name"], "delete", "agentPools")
            if p["mode"] == "System" and sum(1 for x in pools if x["mode"] == "System") == 1:
                raise Fail(f"ERROR: (OperationNotAllowed) Cannot delete the last system node pool '{name}'. A cluster must have at least one system node pool.")
            if k8s.cluster_env(a["name"]) == "prod":
                from .kubectl import confirm_prod
                confirm_prod(sess, a["name"], f"borrar el nodepool {name} ({p['count']} nodos)")
            p["count"] = 0
            _aks_pool_nodes(sess, a, p)
            pools.remove(p)
            sess.store.put("cloud.aks", a["name"], a)
            sess.store.audit(a["name"], "az.aks.nodepool.delete", name, "")
            return ""
        if act == "upgrade":
            sess.can_write(a["name"], "upgrade", "agentPools")
            if o.get("node-image-only"):
                p["nodeImageVersion"] = "AKSUbuntu-2204gen2containerd-202412.04.0"
                sess.store.put("cloud.aks", a["name"], a)
                return _azo(o, p)
            ver = o.get("kubernetes-version")
            if not ver:
                raise Fail("ERROR: usage error: specify --kubernetes-version or --node-image-only")
            if _vkey(ver) > _vkey(a["kubernetesVersion"]):
                raise Fail(f"ERROR: (NodePoolMcVersionIncompatible) Node pool version {ver} and control plane version {a['kubernetesVersion']} are incompatible. "
                           "Upgrade the control plane first: az aks upgrade --control-plane-only")
            if _vkey(ver) <= _vkey(p["orchestratorVersion"]):
                raise Fail(f"ERROR: (InvalidParameter) Upgrading to an older/equal version {ver} is not allowed (actual {p['orchestratorVersion']}).")
            if k8s.cluster_env(a["name"]) == "prod":
                from .kubectl import confirm_prod
                confirm_prod(sess, a["name"], f"actualizar el nodepool {name} a {ver}")
            if not o.get("yes") and sess.interactive:
                if sess.readline("Kubernetes may be unavailable during cluster upgrades.\n Are you sure you want to perform this operation? (y/N): ").strip().lower() != "y":
                    return ""
            p["orchestratorVersion"] = ver
            sess.store.put("cloud.aks", a["name"], a)
            _aks_pool_nodes(sess, a, p)
            sess.store.audit(a["name"], "az.aks.nodepool.upgrade", name, ver)
            return _azo(o, p)
    if sub == "scale":
        _need(o, "g", "name")
        a = _aks(sess, o["name"], o["g"])
        if len(a["agentPoolProfiles"]) == 1:
            return NotImplemented
        if not o.get("nodepool-name"):
            raise Fail("ERROR: There are more than one node pool in the cluster. Please specify nodepool name or use az aks nodepool command to scale node pool")
        return az_aks_ext(sess, ["aks", "nodepool", "scale"], {**o, "cluster-name": a["name"], "name": o["nodepool-name"]}, W)
    if sub in ("enable-addons", "disable-addons", "addon"):
        if sub == "addon":
            act = pos[2] if len(pos) > 2 else None
            _need(o, "g", "name")
            a = _aks(sess, o["name"], o["g"])
            if act == "list":
                names = {"azureKeyvaultSecretsProvider": "azure-keyvault-secrets-provider", "omsagent": "monitoring", "azurepolicy": "azure-policy",
                         "ingressApplicationGateway": "ingress-appgw"}
                return _azo(o, [{"name": names.get(k, k), "api_key": k, "enabled": v.get("enabled", False)} for k, v in a["addonProfiles"].items()],
                            [("Name", "name"), ("Enabled", "enabled")])
            return NotImplemented
        _need(o, "g", "name", "addons")
        a = _aks(sess, o["name"], o["g"])
        sess.can_write(a["name"], "update", "managedClusters")
        m = {"azure-keyvault-secrets-provider": "azureKeyvaultSecretsProvider", "monitoring": "omsagent", "azure-policy": "azurepolicy",
             "ingress-appgw": "ingressApplicationGateway", "open-service-mesh": "openServiceMesh", "virtual-node": "aciConnectorLinux"}
        names = o["addons"] if isinstance(o["addons"], list) else [o["addons"]]
        names = [y for x in names for y in x.split(",")]
        for n in names:
            if n not in m:
                raise Fail(f"ERROR: The addon \"{n}\" is not a recognized addon option. Possible options: " + ", ".join(m))
            key = m[n]
            cur = a["addonProfiles"].get(key, {})
            if sub == "enable-addons" and cur.get("enabled"):
                raise Fail(f"ERROR: The {n} addon is already enabled for this managed cluster.\nTo change {n} configuration, run \"az aks disable-addons -a {n}\" before enabling it again.")
            if sub == "enable-addons":
                cfg = {}
                if key == "azureKeyvaultSecretsProvider":
                    cfg = {"enableSecretRotation": "true" if o.get("enable-secret-rotation") else "false", "rotationPollInterval": "2m"}
                if key == "omsagent":
                    cfg = {"logAnalyticsWorkspaceResourceID": o.get("workspace-resource-id") or _rid("rg-tienda-monitoring", "Microsoft.OperationalInsights/workspaces",
                                                                                                         f"log-tienda-{k8s.cluster_env(a['name'])}")}
                a["addonProfiles"][key] = {"enabled": True, "config": cfg}
            else:
                a["addonProfiles"][key] = {"enabled": False, "config": None}
        sess.store.put("cloud.aks", a["name"], a)
        sess.store.audit(a["name"], f"az.aks.{sub}", a["name"], ",".join(names))
        return _azo(o, a)
    if sub == "update" and any(o.get(k) for k in ("enable-oidc-issuer", "enable-workload-identity", "disable-workload-identity", "enable-azure-rbac",
                                                    "auto-upgrade-channel", "api-server-authorized-ip-ranges", "tier", "attach-acr", "node-os-upgrade-channel")):
        _need(o, "g", "name")
        a = _aks(sess, o["name"], o["g"])
        sess.can_write(a["name"], "update", "managedClusters")
        env = k8s.cluster_env(a["name"])
        notes = []
        if o.get("enable-oidc-issuer"):
            a["oidcIssuerProfile"] = {"enabled": True, "issuerUrl": f"https://westeurope.oic.prod-aks.azure.com/{AZ_TENANT}/{_guid('oidc' + env)}/"}
        if o.get("enable-workload-identity"):
            if not a["oidcIssuerProfile"].get("enabled"):
                raise Fail("ERROR: (InvalidParameter) Enabling workload identity requires enabling OIDC issuer (--enable-oidc-issuer).")
            a["securityProfile"]["workloadIdentity"] = {"enabled": True}
            notes.append("Nota: ahora crea la credencial federada en la identidad (az identity federated-credential create) con el issuer del clúster "
                         "y anota el ServiceAccount con azure.workload.identity/client-id.")
        if o.get("disable-workload-identity"):
            a["securityProfile"]["workloadIdentity"] = {"enabled": False}
        if o.get("auto-upgrade-channel"):
            if o["auto-upgrade-channel"] not in ("none", "patch", "stable", "rapid", "node-image"):
                raise Fail(f"ERROR: argument --auto-upgrade-channel: invalid choice: '{o['auto-upgrade-channel']}' (choose from 'none', 'patch', 'stable', 'rapid', 'node-image')")
            a["autoUpgradeProfile"]["upgradeChannel"] = o["auto-upgrade-channel"]
            if env == "prod" and o["auto-upgrade-channel"] in ("rapid", "stable"):
                notes.append(f"WARNING: auto-upgrade '{o['auto-upgrade-channel']}' en prod sube versiones menores sin pasar antes por pre.")
        if o.get("node-os-upgrade-channel"):
            a["autoUpgradeProfile"]["nodeOSUpgradeChannel"] = o["node-os-upgrade-channel"]
        if o.get("enable-azure-rbac"):
            a["aadProfile"] = {"managed": True, "enableAzureRbac": True, "tenantID": AZ_TENANT}
        if o.get("api-server-authorized-ip-ranges") is not None:
            rng = [x for x in str(o["api-server-authorized-ip-ranges"]).split(",") if x]
            a["apiServerAccessProfile"] = {"authorizedIpRanges": rng}
            if "0.0.0.0/0" in rng:
                notes.append("WARNING: 0.0.0.0/0 equivale a no restringir el acceso al API server.")
        if o.get("tier"):
            a["sku"] = {"name": "Base", "tier": o["tier"].capitalize()}
        if o.get("attach-acr"):
            notes.append(f"AAD role propagation done[############################################]  100.0000% (AcrPull sobre {o['attach-acr']})")
        sess.store.put("cloud.aks", a["name"], a)
        sess.store.audit(a["name"], "az.aks.update", a["name"], " ".join(k for k in o if o[k] is True))
        return Result(_azo(o, a), "\n".join(notes), 0)
    if sub == "get-upgrades":
        _need(o, "g", "name")
        a = _aks(sess, o["name"], o["g"])
        ups = [v for v in AKS_VERSIONS if _vkey(v) > _vkey(a["kubernetesVersion"]) and _vkey(v)[1] - _vkey(a["kubernetesVersion"])[1] <= 1]
        data = {"controlPlaneProfile": {"kubernetesVersion": a["kubernetesVersion"], "name": None, "osType": "Linux",
                                        "upgrades": [{"isPreview": None, "kubernetesVersion": v} for v in ups]},
                "agentPoolProfiles": None, "id": a["id"] + "/upgradeProfiles/default", "name": "default", "resourceGroup": a["resourceGroup"]}
        return _azo(o, data, [("Name", lambda r: "default"), ("ResourceGroup", "resourceGroup"), ("MasterVersion", "controlPlaneProfile.kubernetesVersion"),
                              ("Upgrades", lambda r: ", ".join(u["kubernetesVersion"] for u in r["controlPlaneProfile"]["upgrades"]) or "None available")])
    if sub == "upgrade" and o.get("kubernetes-version"):
        _need(o, "g", "name")
        a = _aks(sess, o["name"], o["g"])
        v = o["kubernetes-version"]
        if v not in AKS_VERSIONS:
            raise Fail(f"ERROR: (K8sVersionNotSupported) Managed cluster {a['name']} is on version {a['kubernetesVersion']}. Version {v} is not supported in this region. "
                       f"Please use [az aks get-versions] command to get the supported version list in this region.")
        return NotImplemented
    if sub == "get-versions":
        return _azo(o, {"values": [{"version": ".".join(v.split(".")[:2]), "patchVersions": {p: {"upgrades": []} for p in AKS_VERSIONS if p.startswith(".".join(v.split(".")[:2]) + ".")},
                                    "isDefault": v.startswith("1.29")} for v in ("1.28.0", "1.29.0", "1.30.0", "1.31.0")]})
    if sub == "oidc-issuer":
        return NotImplemented
    return NotImplemented


# ------------------------------------------------------------------ resto de grupos
def _kv_secret_view(kv, s, show_value=False):
    v = s["versions"][-1]
    d = {"attributes": {"created": s["created"], "enabled": s["enabled"], "expires": s["expires"], "notBefore": None, "recoveryLevel": "Recoverable+Purgeable",
                        "updated": s["updated"]}, "contentType": s["contentType"], "id": f"{kv['vaultUri']}secrets/{s['name']}/{v['id']}", "kid": None,
         "managed": None, "name": s["name"], "tags": {}}
    if show_value:
        d["value"] = v["value"]
    return d


def az_ext(sess, args, stdin):
    """Punto de entrada de la ampliación. Devuelve NotImplemented si el comando lo resuelve la implementación original."""
    g = args[0]
    if g not in ("aks", "resource", "keyvault", "appconfig", "ad", "identity", "role", "monitor", "eventhubs", "sql", "storage", "databricks",
                 "functionapp", "network", "aro", "devops", "pipelines", "repos", "security", "group", "acr", "extension", "configure"):
        return NotImplemented
    try:
        pos, o = _az_parse(args, g)
    except Fail:
        if g in ("aks", "acr", "group"):
            return NotImplemented   # que lo resuelva (o rechace) la implementación original
        raise
    if o.get("name") is None and o.get("n"):
        o["name"] = o["n"]
    st = sess.state.setdefault("az", {"logged_in": False, "subscription": "tienda-sub-001"})
    if g == "acr" and (len(pos) < 2 or pos[1] not in ("show", "task", "check-health", "repository") or
                       (pos[1] == "repository" and (len(pos) < 3 or pos[2] not in ("show", "untag")))):
        return NotImplemented
    if g == "group" and (len(pos) < 2 or pos[1] not in ("show", "exists", "list")):
        return NotImplemented
    if g == "extension":
        sub = pos[1] if len(pos) > 1 else "list"
        if sub == "list":
            return _azo(o, [{"name": n, "version": v, "extensionType": "whl", "preview": n == "aks-preview"} for n, v in
                            (("aks-preview", "5.0.0b1"), ("azure-devops", "1.0.1"), ("databricks", "1.0.1"), ("application-insights", "1.2.1"))])
        if sub in ("add", "update"):
            return Result("", f"Extension '{o.get('name')}' {('installed' if sub == 'add' else 'updated')} (simulado).", 0)
        return NotImplemented
    if not st.get("logged_in"):
        raise Fail("ERROR: Please run 'az login' to setup account.")
    sandbox = st.get("subscription") != "tienda-sub-001"
    W = _az_world(sess)
    sub = pos[1] if len(pos) > 1 else None
    if g == "aks":
        return az_aks_ext(sess, pos, o, W)
    if sandbox and g not in ("ad", "devops", "pipelines", "repos", "configure"):
        if sub == "list" or (len(pos) > 2 and pos[2] == "list" and not o.get("g")):
            return "[]"
        raise Fail(f"(ResourceGroupNotFound) Resource group '{o.get('g')}' could not be found.\n(pista: estás en la suscripción '{st['subscription']}'; "
                   "az account set --subscription tienda-sub-001)")
    fn = globals().get("_az_" + g.replace("-", "_"))
    return fn(sess, pos, o, W)


def _az_group(sess, pos, o, W):
    sub = pos[1]
    if sub == "list":
        data = [{"id": f"/subscriptions/{AZ_SUB}/resourceGroups/{x['name']}", "location": x["location"], "managedBy": None, "name": x["name"],
                 "properties": {"provisioningState": "Succeeded"}, "tags": x["tags"], "type": "Microsoft.Resources/resourceGroups"} for x in W["groups"]]
        if o.get("tag"):
            k, _, v = o["tag"].partition("=")
            data = [d for d in data if d["tags"].get(k) == v or (not v and k in d["tags"])]
        return _azo(o, data, [("Name", "name"), ("Location", "location"), ("Status", "properties.provisioningState")])
    _need(o, "name") if not o.get("g") else None
    n = o.get("name") or o.get("g")
    x = next((x for x in W["groups"] if x["name"] == n), None)
    if sub == "exists":
        return "true" if x else "false"
    if not x:
        raise Fail(f"ERROR: (ResourceGroupNotFound) Resource group '{n}' could not be found.\nCode: ResourceGroupNotFound")
    return _azo(o, {"id": f"/subscriptions/{AZ_SUB}/resourceGroups/{n}", "location": x["location"], "name": n, "properties": {"provisioningState": "Succeeded"}, "tags": x["tags"]})


def _all_resources(sess, W):
    out = []

    def add(name, rg, typ, loc="westeurope", **kw):
        out.append({"id": _rid(rg, typ, name), "name": name, "resourceGroup": rg, "type": typ, "location": loc, **kw})
    for e in ("dev", "pre", "prod"):
        a = sess.store.get("cloud.aks", f"aks-{e}")
        if a:
            add(a["name"], a["resourceGroup"], "Microsoft.ContainerService/managedClusters")
    add("tiendaregistry", "rg-tienda-shared", "Microsoft.ContainerRegistry/registries")
    for k, t in (("keyvaults", "Microsoft.KeyVault/vaults"), ("appconfig", "Microsoft.AppConfiguration/configurationStores"), ("identities", "Microsoft.ManagedIdentity/userAssignedIdentities"),
                 ("workspaces", "Microsoft.OperationalInsights/workspaces"), ("appinsights", "Microsoft.Insights/components"), ("eventhubs", "Microsoft.EventHub/namespaces"),
                 ("sql", "Microsoft.Sql/servers"), ("storage", "Microsoft.Storage/storageAccounts"), ("databricks", "Microsoft.Databricks/workspaces"),
                 ("functionapps", "Microsoft.Web/sites"), ("vnets", "Microsoft.Network/virtualNetworks"), ("nsgs", "Microsoft.Network/networkSecurityGroups"),
                 ("vgws", "Microsoft.Network/virtualNetworkGateways"), ("vpnconns", "Microsoft.Network/connections"), ("pips", "Microsoft.Network/publicIPAddresses"),
                 ("pes", "Microsoft.Network/privateEndpoints"), ("aro", "Microsoft.RedHatOpenShift/openShiftClusters")):
        for x in W.get(k, []):
            add(x["name"], x.get("resourceGroup", "rg-tienda-network"), t)
        if k == "sql":
            for s_ in W["sql"]:
                for d in s_["dbs"]:
                    add(f"{s_['name']}/{d['name']}", s_["resourceGroup"], "Microsoft.Sql/servers/databases")
    for z in W["dnszones"]:
        add(z["name"], z["resourceGroup"], "Microsoft.Network/privateDnsZones", "global")
    return out


def _az_resource(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    res = _all_resources(sess, W)
    if sub == "list":
        if o.get("g"):
            res = [r for r in res if r["resourceGroup"] == o["g"]]
        if o.get("resource-type"):
            res = [r for r in res if r["type"].lower() == o["resource-type"].lower()]
        if o.get("name"):
            res = [r for r in res if r["name"] == o["name"]]
        return _azo(o, res, [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Location", "location"), ("Type", "type"), ("Status", lambda r: "")])
    if sub == "show":
        rid = o.get("ids") or o.get("id")
        rid = rid[0] if isinstance(rid, list) else rid
        r = next((r for r in res if r["id"].lower() == (rid or "").lower() or (r["name"] == o.get("name") and r["resourceGroup"] == o.get("g"))), None)
        if not r:
            raise Fail("ERROR: (ResourceNotFound) The Resource was not found.\nCode: ResourceNotFound")
        return _azo(o, r)
    raise Fail(f"ERROR: 'resource {sub}' is misspelled or not recognized by the system.")


def _kv(W, name):
    kv = next((k for k in W["keyvaults"] if k["name"] == name), None)
    if not kv:
        raise Fail(f"ERROR: The Vault '{name}' not found within subscription.")
    return kv


def _kv_data_denied(sess, kv, action):
    env = _az_env(kv["resourceGroup"])
    if sess.role == "viewer" or (sess.role == "developer" and env == "prod"):
        raise Fail(f"ERROR: (Forbidden) Caller is not authorized to perform action on resource.\nIf role assignments, deny assignments or role definitions were changed recently, "
                   f"please observe propagation time.\nCaller: appid=04b07795-8ddb-461a-bbee-02f9e1bf7b46;oid={_az_oid(sess.username)};iss=https://sts.windows.net/{AZ_TENANT}/\n"
                   f"Action: 'Microsoft.KeyVault/vaults/secrets/{action}'\nResource: '{_rid(kv['resourceGroup'], 'microsoft.keyvault/vaults', kv['name']).lower()}/secrets/'\n"
                   f"Assignment: (not found)\nDecisionReason: 'DeniedWithNoValidRBAC'\nVault: {kv['name']};location=westeurope\nCode: Forbidden\nInner error: {{\"code\": \"ForbiddenByRbac\"}}")


def _az_keyvault(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    if sub == "list":
        data = [{"id": _rid(k["resourceGroup"], "Microsoft.KeyVault/vaults", k["name"]), "location": k["location"], "name": k["name"], "resourceGroup": k["resourceGroup"],
                 "tags": {}, "type": "Microsoft.KeyVault/vaults"} for k in W["keyvaults"] if not o.get("g") or k["resourceGroup"] == o["g"]]
        return _azo(o, data, [("Location", "location"), ("Name", "name"), ("ResourceGroup", "resourceGroup")])
    if sub == "show":
        kv = _kv(W, o.get("name"))
        return _azo(o, {"id": _rid(kv["resourceGroup"], "Microsoft.KeyVault/vaults", kv["name"]), "name": kv["name"], "location": kv["location"], "resourceGroup": kv["resourceGroup"],
                        "properties": {k: kv[k] for k in ("enableRbacAuthorization", "enableSoftDelete", "softDeleteRetentionInDays", "enablePurgeProtection",
                                                          "publicNetworkAccess", "vaultUri")} | {"sku": {"family": "A", "name": kv["sku"]}, "tenantId": AZ_TENANT}})
    if sub == "update":
        kv = _kv(W, o.get("name"))
        _az_deny(sess, "Microsoft.KeyVault/vaults/write", _rid(kv["resourceGroup"], "Microsoft.KeyVault/vaults", kv["name"]), _az_env(kv["resourceGroup"]))
        if o.get("enable-purge-protection") in ("true", True):
            kv["enablePurgeProtection"] = True
        if o.get("public-network-access"):
            kv["publicNetworkAccess"] = o["public-network-access"]
        _az_save(sess, W)
        return _azo(o, {"name": kv["name"], "properties": {k: kv[k] for k in ("enablePurgeProtection", "publicNetworkAccess")}})
    if sub != "secret":
        raise Fail(f"ERROR: 'keyvault {sub}' is misspelled or not recognized by the system.")
    act = pos[2] if len(pos) > 2 else None
    kv = _kv(W, o.get("vault-name"))
    if act == "list":
        _kv_data_denied(sess, kv, "readMetadata/action") if sess.role == "viewer" else None
        data = [_kv_secret_view(kv, s) for s in kv["secrets"]]
        for d in data:
            d["id"] = d["id"].rsplit("/", 1)[0]
        return _azo(o, data, [("Name", "name"), ("ContentType", "contentType"), ("Enabled", "attributes.enabled"), ("Expires", "attributes.expires")])
    if act == "list-deleted":
        return _azo(o, [{"name": s["name"], "deletedDate": s["deleted"], "scheduledPurgeDate": ago_iso(-86400 * 90)} for s in kv["deleted"]])
    name = o.get("name")
    if act in ("show", "delete", "list-versions", "set-attributes", "download") and not name:
        raise Fail("ERROR: the following arguments are required: --name/-n")
    s = next((s for s in kv["secrets"] if s["name"] == name), None)
    if act == "set":
        _need(o, "name")
        _kv_data_denied(sess, kv, "setSecret/action")
        val = o.get("value")
        if val is None and o.get("file"):
            val = sess.vfs.read(sess.path(o["file"]))
        if val is None:
            raise Fail("ERROR: usage error: --value VALUE | --file PATH")
        if not _re.fullmatch(r"[0-9a-zA-Z-]{1,127}", name):
            raise Fail(f"ERROR: (BadParameter) The request URI contains an invalid name: {name}")
        if any(d["name"] == name for d in kv["deleted"]):
            raise Fail(f"ERROR: (Conflict) Secret {name} is currently in a deleted but recoverable state, and its name cannot be reused; in this state, the secret can only be "
                       f"recovered or purged.\nCode: Conflict\nInner error: {{\"code\": \"ObjectIsDeletedButRecoverable\"}}")
        if not s:
            s = {"name": name, "contentType": o.get("content-type"), "enabled": True, "expires": o.get("expires"), "created": now_iso(), "updated": now_iso(), "versions": []}
            kv["secrets"].append(s)
        s["versions"].append({"id": sha(name + now_iso() + str(len(s["versions"])), 32), "value": val, "created": now_iso()})
        s["updated"] = now_iso()
        if o.get("expires"):
            s["expires"] = o["expires"]
        _az_save(sess, W)
        warn = "WARNING: el valor queda en el historial de la shell; mejor --file o leerlo de stdin." if o.get("value") else ""
        return Result(_azo(o, _kv_secret_view(kv, s, True)), warn, 0)
    if act == "recover":
        d = next((d for d in kv["deleted"] if d["name"] == name), None)
        if not d:
            raise Fail(f"ERROR: (SecretNotFound) Deleted Secret not found: {name}")
        kv["deleted"].remove(d)
        kv["secrets"].append(d["secret"])
        _az_save(sess, W)
        return _azo(o, _kv_secret_view(kv, d["secret"]))
    if act == "purge":
        _kv_data_denied(sess, kv, "purge/action")
        if kv["enablePurgeProtection"]:
            raise Fail(f"ERROR: (Forbidden) Operation \"purge\" is not allowed because purge protection is enabled for this vault. Key Vault service will automatically purge it after the retention period has passed.")
        kv["deleted"] = [d for d in kv["deleted"] if d["name"] != name]
        _az_save(sess, W)
        return ""
    if not s:
        raise Fail(f"ERROR: (SecretNotFound) A secret with (name/id) {name} was not found in this key vault. If you recently deleted this secret you may be able to recover it "
                   "using the correct recovery command. For help resolving this issue, please see https://go.microsoft.com/fwlink/?linkid=2125182")
    if act == "show":
        _kv_data_denied(sess, kv, "getSecret/action")
        res = Result(_azo(o, _kv_secret_view(kv, s, True)), "", 0)
        if s["expires"] and _days_to(s["expires"]) < 30:
            res.err = f"WARNING: el secreto {name} caduca en {_days_to(s['expires'])} días ({s['expires']})."
        return res
    if act == "download":
        _kv_data_denied(sess, kv, "getSecret/action")
        _need(o, "file")
        sess.vfs.write(sess.path(o["file"]), s["versions"][-1]["value"], owner=sess.file_owner(), mode="600")
        return ""
    if act == "list-versions":
        return _azo(o, [{"id": f"{kv['vaultUri']}secrets/{name}/{v['id']}", "attributes": {"created": v["created"], "enabled": True}} for v in s["versions"]])
    if act == "set-attributes":
        _kv_data_denied(sess, kv, "setSecret/action")
        if o.get("expires"):
            s["expires"] = o["expires"]
        if o.get("enabled") is not None:
            s["enabled"] = str(o["enabled"]).lower() == "true"
        _az_save(sess, W)
        return _azo(o, _kv_secret_view(kv, s))
    if act == "delete":
        _kv_data_denied(sess, kv, "delete")
        kv["secrets"].remove(s)
        kv["deleted"].append({"name": name, "deleted": now_iso(), "secret": s})
        _az_save(sess, W)
        return Result(_azo(o, {"name": name, "deletedDate": now_iso(), "recoveryId": f"{kv['vaultUri']}deletedsecrets/{name}",
                               "scheduledPurgeDate": ago_iso(-86400 * kv["softDeleteRetentionInDays"])}),
                      "Nota: soft-delete activo; el nombre queda reservado hasta purge o recover.", 0)
    raise Fail(f"ERROR: 'keyvault secret {act}' is misspelled or not recognized by the system.")


def _days_to(iso):
    from ..util import parse_ts, now as _now
    return int((parse_ts(iso) - _now()).total_seconds() // 86400)


def _az_appconfig(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    if sub == "list":
        return _azo(o, [{k: v for k, v in s.items() if k != "kv"} for s in W["appconfig"]], [("Name", "name"), ("Location", "location"), ("ResourceGroup", "resourceGroup")])
    if sub != "kv":
        raise Fail(f"ERROR: 'appconfig {sub}' is misspelled or not recognized by the system.")
    act = pos[2] if len(pos) > 2 else None
    s = next((s for s in W["appconfig"] if s["name"] == o.get("name")), None) if o.get("name") else None
    if not s and o.get("connection-string"):
        s = W["appconfig"][0]
    if not s:
        raise Fail("ERROR: Please specify config store name or connection string(suggested).")
    label = o.get("label")
    if act == "list":
        data = [x for x in s["kv"] if (not o.get("key") or fnmatch.fnmatchcase(x["key"], o["key"])) and (label is None or label in ("*", x["label"]) or (label == "\\0" and not x["label"]))]
        return _azo(o, [{"contentType": x["contentType"], "etag": sha(x["key"] + str(x["label"]) + x["value"], 32), "key": x["key"], "label": x["label"],
                         "lastModified": x["lastModified"], "locked": x["locked"], "tags": {}, "value": x["value"]} for x in data])
    key = o.get("key")
    if not key:
        raise Fail("ERROR: the following arguments are required: --key")
    x = next((x for x in s["kv"] if x["key"] == key and x["label"] == label), None)
    if act == "show":
        if not x:
            raise Fail(f"ERROR: Key '{key}' with label '{label}' does not exist.")
        return _azo(o, x)
    _az_deny(sess, "Microsoft.AppConfiguration/configurationStores/keyValues/write", _rid(s["resourceGroup"], "Microsoft.AppConfiguration/configurationStores", s["name"]),
             label if label in ("dev", "pre") else "prod")
    if act == "set":
        if x and x["locked"]:
            raise Fail(f"ERROR: Failed to update key '{key}' with label '{label}'. The key is read only. To modify it, first unlock it.")
        if x:
            x.update(value=o.get("value", ""), lastModified=now_iso())
        else:
            x = {"key": key, "label": label, "value": o.get("value", ""), "contentType": o.get("content-type"), "lastModified": now_iso(), "locked": False}
            s["kv"].append(x)
        _az_save(sess, W)
        return _azo(o, x)
    if act in ("lock", "unlock"):
        if not x:
            raise Fail(f"ERROR: Key '{key}' with label '{label}' does not exist.")
        x["locked"] = act == "lock"
        _az_save(sess, W)
        return _azo(o, x)
    if act == "delete":
        if not x:
            return "[]"
        s["kv"].remove(x)
        _az_save(sess, W)
        return _azo(o, [x])
    raise Fail(f"ERROR: 'appconfig kv {act}' is misspelled or not recognized by the system.")


def _app(W, ident):
    a = next((a for a in W["apps"] if ident in (a["appId"], a["id"], a["displayName"])), None)
    if not a:
        raise Fail(f"ERROR: Resource '{ident}' does not exist or one of its queried reference-property objects are not present.")
    return a


def _az_ad(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "signed-in-user":
        return _azo(o, {"displayName": sess.username, "id": _az_oid(sess.username), "mail": f"{sess.username}@tienda.example.com",
                        "userPrincipalName": f"{sess.username}@tienda.example.com", "jobTitle": {"sre": "SRE", "developer": "Developer", "viewer": "Auditor"}.get(sess.role)})
    if sub == "group" and act == "list":
        return _azo(o, [{"displayName": n, "id": _guid("grp" + n), "securityEnabled": True} for n in ("platform-team", "developers", "data-team", "auditors")],
                    [("DisplayName", "displayName"), ("Id", "id")])
    if sub in ("app", "sp"):
        if act == "list":
            data = W["apps"]
            if o.get("display-name"):
                data = [a for a in data if a["displayName"].startswith(o["display-name"])]
            if sub == "app":
                return _azo(o, [{k: v for k, v in a.items() if k != "federatedCredentials"} for a in data], [("DisplayName", "displayName"), ("AppId", "appId"), ("CreatedDateTime", lambda r: "")])
            return _azo(o, [{"appDisplayName": a["displayName"], "appId": a["appId"], "displayName": a["displayName"], "id": _guid("sp" + a["appId"]),
                             "servicePrincipalType": "Application", "accountEnabled": True} for a in data],
                        [("DisplayName", "displayName"), ("Id", "id"), ("AppId", "appId")])
        if act == "create-for-rbac":
            if sess.role != "sre":
                raise Fail("ERROR: Insufficient privileges to complete the operation.")
            name = o.get("name") or f"azure-cli-{now_iso()[:19].replace(':', '-')}"
            if o.get("role") and not o.get("scopes"):
                raise Fail("ERROR: usage error: --role requires --scopes")
            a = {"displayName": name, "appId": _guid("app" + name), "id": _guid("obj" + name), "signInAudience": "AzureADMyOrg",
                 "passwordCredentials": [{"displayName": "rbac", "keyId": _guid("k" + name), "startDateTime": now_iso(), "endDateTime": ago_iso(-365 * 86400), "hint": "Zz9"}],
                 "federatedCredentials": []}
            W["apps"].append(a)
            if o.get("role"):
                W["roleassignments"].append({"principalName": name, "principalType": "ServicePrincipal", "roleDefinitionName": o["role"],
                                             "scope": o["scopes"][0] if isinstance(o["scopes"], list) else o["scopes"]})
            _az_save(sess, W)
            warn = ("WARNING: The output includes credentials that you must protect. Be sure that you do not include these credentials in your code or check the credentials into "
                    "your source control. For more information, see https://aka.ms/azadsp-cli\n(simulador) Para CI/CD es preferible una credencial federada (OIDC) sin secretos: "
                    "az ad app federated-credential create")
            return Result(_azo(o, {"appId": a["appId"], "displayName": name, "password": sha("pw" + name, 34), "tenant": AZ_TENANT}), warn, 0)
        ident = o.get("id")
        if not ident:
            raise Fail("ERROR: the following arguments are required: --id")
        a = _app(W, ident)
        if act == "show":
            if sub == "sp":
                return _azo(o, {"appDisplayName": a["displayName"], "appId": a["appId"], "id": _guid("sp" + a["appId"]), "servicePrincipalType": "Application", "accountEnabled": True})
            return _azo(o, {k: v for k, v in a.items() if k != "federatedCredentials"})
        if act == "credential":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                res = _azo(o, a["passwordCredentials"], [("DisplayName", "displayName"), ("KeyId", "keyId"), ("EndDateTime", "endDateTime")])
                soon = [c_ for c_ in a["passwordCredentials"] if _days_to(c_["endDateTime"]) < 30]
                return Result(res, "\n".join(f"WARNING: el secreto '{c_['displayName']}' caduca en {_days_to(c_['endDateTime'])} días." for c_ in soon), 0)
            if act2 == "reset":
                if sess.role != "sre":
                    raise Fail("ERROR: Insufficient privileges to complete the operation.")
                years = int(o.get("years") or 1)
                cred = {"displayName": o.get("display-name") or "rbac", "keyId": _guid("k" + now_iso()), "startDateTime": now_iso(), "endDateTime": ago_iso(-365 * 86400 * years), "hint": "Nw4"}
                a["passwordCredentials"] = ([c_ for c_ in a["passwordCredentials"]] if o.get("append") else []) + [cred]
                _az_save(sess, W)
                return Result(_azo(o, {"appId": a["appId"], "password": sha("pw2" + now_iso(), 34), "tenant": AZ_TENANT}),
                              "WARNING: The output includes credentials that you must protect. Actualiza el secreto en el sistema que lo usa (p. ej. la variable del pipeline).", 0)
        if act == "federated-credential" and sub == "app":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _azo(o, a["federatedCredentials"], [("Name", "name"), ("Issuer", "issuer"), ("Subject", "subject")])
            if sess.role != "sre":
                raise Fail("ERROR: Insufficient privileges to complete the operation.")
            if act2 == "create":
                p = o.get("parameters")
                if not p:
                    raise Fail("ERROR: the following arguments are required: --parameters")
                try:
                    p = json.loads(sess.vfs.read(sess.path(p[1:])) if p.startswith("@") else (sess.vfs.read(sess.path(p)) if not p.lstrip().startswith("{") else p))
                except ValueError:
                    raise Fail("ERROR: Failed to parse JSON for --parameters")
                if not all(k in p for k in ("name", "issuer", "subject")):
                    raise Fail("ERROR: (Request_BadRequest) Invalid value specified for property 'name/issuer/subject' of resource 'FederatedIdentityCredential'.")
                if any(f["name"] == p["name"] for f in a["federatedCredentials"]):
                    raise Fail(f"ERROR: (Request_BadRequest) FederatedIdentityCredential with name {p['name']} already exists.")
                if len(a["federatedCredentials"]) >= 20:
                    raise Fail("ERROR: (Request_BadRequest) Maximum number of federated identity credentials (20) reached.")
                fc = {"name": p["name"], "issuer": p["issuer"], "subject": p["subject"], "audiences": p.get("audiences") or ["api://AzureADTokenExchange"],
                      "description": p.get("description")}
                a["federatedCredentials"].append(fc)
                _az_save(sess, W)
                return _azo(o, fc)
            if act2 == "delete":
                fid = o.get("federated-credential-id")
                a["federatedCredentials"] = [f for f in a["federatedCredentials"] if f["name"] != fid]
                _az_save(sess, W)
                return ""
    raise Fail(f"ERROR: 'ad {sub} {act or ''}' is misspelled or not recognized by the system.")


def _az_identity(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    if sub == "list":
        data = [{k: v for k, v in i.items() if k != "federatedCredentials"} for i in W["identities"] if not o.get("g") or i["resourceGroup"] == o["g"]]
        return _azo(o, data, [("ClientId", "clientId"), ("Location", "location"), ("Name", "name"), ("PrincipalId", "principalId"), ("ResourceGroup", "resourceGroup")])
    if sub == "create":
        _need(o, "g", "name")
        _az_deny(sess, "Microsoft.ManagedIdentity/userAssignedIdentities/write", f"/subscriptions/{AZ_SUB}/resourceGroups/{o['g']}", _az_env(o["g"]))
        if any(i["name"] == o["name"] and i["resourceGroup"] == o["g"] for i in W["identities"]):
            i = next(i for i in W["identities"] if i["name"] == o["name"])
        else:
            i = {"name": o["name"], "resourceGroup": o["g"], "location": o.get("location", "westeurope"), "clientId": _guid("mi-c" + o["name"]),
                 "principalId": _guid("mi-p" + o["name"]), "tenantId": AZ_TENANT, "federatedCredentials": []}
            W["identities"].append(i)
            _az_save(sess, W)
        return _azo(o, {k: v for k, v in i.items() if k != "federatedCredentials"} | {"id": _rid(i["resourceGroup"], "Microsoft.ManagedIdentity/userAssignedIdentities", i["name"])})
    if sub == "show":
        _need(o, "g", "name")
        i = _az_find(W, "identities", o["name"], o["g"], "Microsoft.ManagedIdentity/userAssignedIdentities")
        return _azo(o, {k: v for k, v in i.items() if k != "federatedCredentials"} | {"id": _rid(i["resourceGroup"], "Microsoft.ManagedIdentity/userAssignedIdentities", i["name"])})
    if sub == "federated-credential":
        act = pos[2] if len(pos) > 2 else "list"
        _need(o, "g", "identity-name")
        i = _az_find(W, "identities", o["identity-name"], o["g"], "Microsoft.ManagedIdentity/userAssignedIdentities")
        if act == "list":
            return _azo(o, [dict(f, id=_rid(i["resourceGroup"], "Microsoft.ManagedIdentity/userAssignedIdentities", i["name"]) + "/federatedIdentityCredentials/" + f["name"])
                            for f in i["federatedCredentials"]], [("Name", "name"), ("Issuer", "issuer"), ("Subject", "subject")])
        _az_deny(sess, "Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials/write",
                 _rid(i["resourceGroup"], "Microsoft.ManagedIdentity/userAssignedIdentities", i["name"]), _az_env(i["resourceGroup"]))
        if act in ("create", "update"):
            _need(o, "name", "issuer", "subject")
            if not o["subject"].startswith("system:serviceaccount:") and "aks" in o["issuer"]:
                raise Fail("ERROR: (BadRequest) The subject for an AKS issuer must have the form system:serviceaccount:<namespace>:<serviceaccount>")
            f = next((f for f in i["federatedCredentials"] if f["name"] == o["name"]), None)
            if f and act == "create":
                f.update(issuer=o["issuer"], subject=o["subject"])
            elif not f:
                if act == "update":
                    raise Fail(f"ERROR: (NotFound) Federated identity credential '{o['name']}' not found.")
                f = {"name": o["name"], "issuer": o["issuer"], "subject": o["subject"], "audiences": o.get("audiences") or ["api://AzureADTokenExchange"]}
                i["federatedCredentials"].append(f)
            else:
                f.update(issuer=o["issuer"], subject=o["subject"])
            _az_save(sess, W)
            notes = []
            env = _az_env(i["resourceGroup"])
            a = sess.store.get("cloud.aks", f"aks-{env}")
            if a and a.get("oidcIssuerProfile", {}).get("issuerUrl") and o["issuer"].rstrip("/") != a["oidcIssuerProfile"]["issuerUrl"].rstrip("/"):
                notes.append(f"WARNING: el issuer no coincide con el de aks-{env} ({a['oidcIssuerProfile']['issuerUrl']}); el intercambio de token fallará (AADSTS70021).")
            return Result(_azo(o, f), "\n".join(notes), 0)
        if act == "delete":
            i["federatedCredentials"] = [f for f in i["federatedCredentials"] if f["name"] != o.get("name")]
            _az_save(sess, W)
            return ""
    raise Fail(f"ERROR: 'identity {sub}' is misspelled or not recognized by the system.")


def _az_role(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "assignment":
        if act == "list":
            data = W["roleassignments"]
            if o.get("assignee"):
                data = [r for r in data if o["assignee"] in (r["principalName"], _guid("mi-c" + r["principalName"]))]
            if o.get("scope"):
                data = [r for r in data if r["scope"].lower() == o["scope"].lower()]
            elif not o.get("all"):
                data = [r for r in data if r["scope"] == f"/subscriptions/{AZ_SUB}" or o.get("assignee")]
            return _azo(o, data, [("Principal", "principalName"), ("Role", "roleDefinitionName"), ("Scope", "scope")])
        if act in ("create", "delete"):
            if sess.role != "sre":
                _az_deny(sess, "Microsoft.Authorization/roleAssignments/write", o.get("scope") or f"/subscriptions/{AZ_SUB}")
            _need(o, "assignee", "role") if act == "create" else None
            if act == "create":
                scope = o.get("scope") or f"/subscriptions/{AZ_SUB}"
                ra = {"principalName": o["assignee"], "principalType": o.get("assignee-principal-type") or "ServicePrincipal", "roleDefinitionName": o["role"], "scope": scope}
                if ra in W["roleassignments"]:
                    raise Fail("ERROR: (RoleAssignmentExists) The role assignment already exists.")
                W["roleassignments"].append(ra)
                _az_save(sess, W)
                warn = "WARNING: rol amplio a nivel de suscripción; aplica mínimo privilegio (acota --scope al recurso)." if o["role"] in ("Owner", "Contributor") and scope.count("/") <= 2 else ""
                return Result(_azo(o, dict(ra, id=scope + "/providers/Microsoft.Authorization/roleAssignments/" + _guid(json.dumps(ra)))), warn, 0)
            W["roleassignments"] = [r for r in W["roleassignments"] if not (r["principalName"] == o.get("assignee") and (not o.get("role") or r["roleDefinitionName"] == o["role"]))]
            _az_save(sess, W)
            return ""
    if sub == "definition" and act == "list":
        roles = ["Owner", "Contributor", "Reader", "Key Vault Secrets User", "Key Vault Secrets Officer", "AcrPull", "AcrPush", "Azure Kubernetes Service RBAC Cluster Admin",
                 "Azure Kubernetes Service RBAC Reader", "Storage Blob Data Contributor", "Storage Blob Data Reader", "Azure Event Hubs Data Receiver", "Monitoring Reader"]
        if o.get("name"):
            roles = [r for r in roles if r == o["name"]]
        return _azo(o, [{"roleName": r, "roleType": "BuiltInRole", "name": _guid("role" + r)} for r in roles], [("Name", "roleName"), ("Type", "roleType")])
    raise Fail(f"ERROR: 'role {sub} {act or ''}' is misspelled or not recognized by the system.")


def _az_monitor(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "log-analytics":
        if act == "workspace":
            act2 = pos[3] if len(pos) > 3 else "list"
            data = [dict(w, id=_rid(w["resourceGroup"], "Microsoft.OperationalInsights/workspaces", w["name"])) for w in W["workspaces"]]
            if act2 == "list":
                return _azo(o, data, [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("CustomerId", "customerId"), ("RetentionInDays", "retentionInDays")])
            w = next((w for w in data if w["name"] == (o.get("workspace-name") or o.get("name"))), None)
            if not w:
                raise Fail("ERROR: (ResourceNotFound) The Resource 'Microsoft.OperationalInsights/workspaces' was not found.")
            return _azo(o, w)
        if act == "query":
            ws = o.get("workspace")
            w = next((w for w in W["workspaces"] if ws in (w["customerId"], w["name"])), None)
            if not w:
                raise Fail(f"ERROR: (PathNotFoundError) The requested path does not exist\nCode: PathNotFoundError\nMessage: Workspace '{ws}' not found (usa el customerId: "
                           "az monitor log-analytics workspace list --query '[].{n:name,id:customerId}' -o table)")
            q = o.get("analytics-query") or o.get("query-text")
            if not q:
                raise Fail("ERROR: the following arguments are required: --analytics-query")
            env = w["name"].rsplit("-", 1)[1]
            return _azo(o, _kql(_kql_tables(sess, env), q))
    if sub == "app-insights":
        if act == "component":
            act2 = pos[3] if len(pos) > 3 else "show"
            data = [dict(a, id=_rid(a["resourceGroup"], "Microsoft.Insights/components", a["name"])) for a in W["appinsights"]]
            if o.get("app"):
                data = [a for a in data if o["app"] in (a["name"], a["appId"])]
                if not data:
                    raise Fail(f"ERROR: (ResourceNotFound) The Resource 'Microsoft.Insights/components/{o['app']}' was not found.")
            return _azo(o, data if act2 != "show" or not o.get("app") else data[0], [("Name", "name"), ("AppId", "appId"), ("ResourceGroup", "resourceGroup")])
        if act == "query":
            a = next((a for a in W["appinsights"] if o.get("app") in (a["name"], a["appId"])), None)
            if not a:
                raise Fail(f"ERROR: (PathNotFoundError) The requested path does not exist (app '{o.get('app')}')")
            q = o.get("analytics-query") or o.get("query-text")
            if not q:
                raise Fail("ERROR: the following arguments are required: --analytics-query")
            rows = _kql(_kql_tables(sess, a["name"].rsplit("-", 1)[1]), q)
            cols = list(rows[0].keys()) if rows else []
            cols = [c_ for c_ in cols if c_ != "TableName"]
            return _azo(o, {"tables": [{"name": "PrimaryResult", "columns": [{"name": c_, "type": "string"} for c_ in cols],
                                        "rows": [[r.get(c_) for c_ in cols] for r in rows]}]})
    if sub == "metrics":
        if act == "alert":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _azo(o, W["alerts"], [("Name", "name"), ("Severity", "severity"), ("Enabled", "enabled"), ("Description", "description")])
            a = next((a for a in W["alerts"] if a["name"] == o.get("name")), None)
            if act2 == "show":
                if not a:
                    raise Fail(f"ERROR: (ResourceNotFound) The Resource 'microsoft.insights/metricalerts/{o.get('name')}' was not found.")
                return _azo(o, a)
            if act2 == "update":
                if not a:
                    raise Fail(f"ERROR: (ResourceNotFound) The Resource 'microsoft.insights/metricalerts/{o.get('name')}' was not found.")
                _az_deny(sess, "Microsoft.Insights/metricAlerts/write", _rid("rg-tienda-monitoring", "microsoft.insights/metricalerts", a["name"]))
                if o.get("enabled") is not None:
                    a["enabled"] = str(o["enabled"]).lower() == "true"
                _az_save(sess, W)
                return _azo(o, a)
            if act2 == "create":
                _need(o, "name", "g", "scopes", "condition")
                _az_deny(sess, "Microsoft.Insights/metricAlerts/write", f"/subscriptions/{AZ_SUB}/resourceGroups/{o['g']}")
                m = _re.fullmatch(r"\s*(avg|max|min|total|count)\s+(\S+)\s*([<>]=?)\s*([\d.]+)\s*", o["condition"])
                if not m:
                    raise Fail("ERROR: usage error: --condition {avg,min,max,total,count} METRIC {=,!=,>,>=,<,<=} THRESHOLD")
                a = {"name": o["name"], "resourceGroup": o["g"], "severity": int(o.get("severity", 3)), "enabled": True, "scopes": o["scopes"],
                     "description": o.get("description", ""), "criteria": {"metricName": m.group(2), "operator": {">": "GreaterThan", "<": "LessThan", ">=": "GreaterThanOrEqual",
                                                                                                                   "<=": "LessThanOrEqual"}[m.group(3)], "threshold": float(m.group(4))},
                     "actions": o.get("action")}
                W["alerts"].append(a)
                _az_save(sess, W)
                return Result(_azo(o, a), "" if o.get("action") else "WARNING: alerta sin --action (action group): nadie recibirá la notificación.", 0)
        if act == "list":
            res = o.get("resource") or ""
            metric = o.get("metric") or o.get("metrics")
            metric = metric[0] if isinstance(metric, list) else metric
            if not res or not metric:
                raise Fail("ERROR: the following arguments are required: --resource, --metrics")
            interval = o.get("interval", "PT5M")
            step = {"PT1M": 60, "PT5M": 300, "PT15M": 900, "PT30M": 1800, "PT1H": 3600}.get(interval, 300)
            import time as _t
            import datetime as _dt
            now_ = int(_t.time()) // step * step
            pts = []
            env = _az_env(res.split("/resourceGroups/")[-1].split("/")[0] if "/resourceGroups/" in res else "prod")
            for i in range(12):
                t = now_ - (11 - i) * step
                h = int(sha(f"{res}{metric}{t}", 4), 16)
                base = {"node_cpu_usage_percentage": 35 + (25 if env == "prod" else 0), "storage_percent": 92.5, "dtu_consumption_percent": 61, "cpu_percent": 48,
                        "IncomingMessages": 41000, "OutgoingMessages": 29000, "ThrottledRequests": 0, "TunnelAverageBandwidth": 0}.get(metric, 50)
                v = base + (h % 1000) / 100 if base not in (0,) else 0.0
                if metric == "storage_percent":
                    db = next((d for s_ in W["sql"] for d in s_["dbs"] if res.endswith(f"/databases/{d['name']}")), None)
                    v = round(db["usedGb"] / (db["maxSizeBytes"] / 1024 ** 3) * 100, 2) if db else v
                if metric == "TunnelAverageBandwidth":
                    v = 0.0 if "aws" in res else 1.8e6 + h % 100000
                pts.append({"timeStamp": _dt.datetime.fromtimestamp(t, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
                            o.get("aggregation", "Average").lower(): round(v, 2)})
            return _azo(o, {"cost": 0, "interval": interval, "namespace": "", "resourceregion": "westeurope",
                            "value": [{"name": {"value": metric, "localizedValue": metric}, "unit": "Percent" if "percent" in metric else "Count",
                                       "timeseries": [{"data": pts, "metadatavalues": []}], "type": "Microsoft.Insights/metrics"}]})
    if sub == "activity-log" and act == "list":
        rows = sess.conn.execute("SELECT ts, cluster, action, target FROM cmd_audit WHERE user_id=? AND (action LIKE 'az.%' OR action LIKE 'portal.%') ORDER BY id DESC LIMIT 30",
                                 (sess.uid,)).fetchall()
        data = [{"eventTimestamp": ts_, "caller": f"{sess.username}@tienda.example.com", "operationName": {"value": "Microsoft.ContainerService/" + action.split(".", 1)[1].replace(".", "/")},
                 "resourceGroupName": f"rg-tienda-{k8s.cluster_env(cl)}", "resourceId": _rid(f"rg-tienda-{k8s.cluster_env(cl)}", "Microsoft.ContainerService/managedClusters", cl),
                 "status": {"value": "Succeeded"}, "level": "Informational"} for ts_, cl, action, target in rows]
        if o.get("g"):
            data = [d for d in data if d["resourceGroupName"] == o["g"]]
        return _azo(o, data)
    raise Fail(f"ERROR: 'monitor {sub} {act or ''}' is misspelled or not recognized by the system.\n(simulador) soportado: monitor log-analytics query|workspace, "
               "monitor app-insights component|query, monitor metrics list|alert, monitor activity-log list")


def _az_eventhubs(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "namespace":
        if act == "list":
            return _azo(o, [{k: v for k, v in n.items() if k not in ("hubs", "rules")} for n in W["eventhubs"] if not o.get("g") or n["resourceGroup"] == o["g"]],
                        [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Sku", "sku.name"), ("Kafka", "kafkaEnabled")])
        n = _az_find(W, "eventhubs", o.get("name") or o.get("namespace-name"), o.get("g"), "Microsoft.EventHub/namespaces")
        if act == "show":
            return _azo(o, {k: v for k, v in n.items() if k not in ("hubs", "rules")})
        if act == "update":
            _az_deny(sess, "Microsoft.EventHub/namespaces/write", _rid(n["resourceGroup"], "Microsoft.EventHub/namespaces", n["name"]))
            if o.get("capacity"):
                n["sku"]["capacity"] = int(o["capacity"])
            if o.get("enable-auto-inflate") is not None:
                n["isAutoInflateEnabled"] = str(o["enable-auto-inflate"]).lower() == "true"
            _az_save(sess, W)
            return _azo(o, {k: v for k, v in n.items() if k not in ("hubs", "rules")})
        if act == "authorization-rule":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _azo(o, n["rules"])
            if act2 == "keys" and (pos[4] if len(pos) > 4 else "") == "list":
                _az_deny(sess, "Microsoft.EventHub/namespaces/authorizationRules/listKeys/action", _rid(n["resourceGroup"], "Microsoft.EventHub/namespaces", n["name"]))
                r = o.get("name")
                return Result(_azo(o, {"keyName": r, "primaryKey": sha("evh1" + str(r), 44), "secondaryKey": sha("evh2" + str(r), 44),
                                       "primaryConnectionString": f"Endpoint=sb://{n['name']}.servicebus.windows.net/;SharedAccessKeyName={r};SharedAccessKey={sha('evh1' + str(r), 44)}"}),
                              "WARNING: las claves SAS de RootManageSharedAccessKey dan control total; usa Entra ID (Azure Event Hubs Data Sender/Receiver) en las apps.", 0)
    if sub in ("eventhub",):
        n = _az_find(W, "eventhubs", o.get("namespace-name"), o.get("g"), "Microsoft.EventHub/namespaces")
        if act == "list":
            return _azo(o, [{k: v for k, v in h.items() if k != "consumerGroups"} for h in n["hubs"]],
                        [("Name", "name"), ("PartitionCount", "partitionCount"), ("MessageRetentionInDays", "messageRetentionInDays"), ("Status", "status")])
        if act == "consumer-group":
            act2 = pos[3] if len(pos) > 3 else "list"
            h = next((h for h in n["hubs"] if h["name"] == o.get("eventhub-name")), None)
            if not h:
                raise Fail(f"ERROR: (EntityNotFound) The messaging entity '{o.get('eventhub-name')}' could not be found.")
            if act2 == "list":
                return _azo(o, [{"name": c_} for c_ in h["consumerGroups"]], [("Name", "name")])
            _az_deny(sess, "Microsoft.EventHub/namespaces/eventhubs/consumergroups/write", _rid(n["resourceGroup"], "Microsoft.EventHub/namespaces", n["name"]))
            if act2 == "create":
                if n["sku"]["name"] == "Basic" and len(h["consumerGroups"]) >= 1:
                    raise Fail("ERROR: (BadRequest) The Basic tier only supports the $Default consumer group.")
                if len(h["consumerGroups"]) >= 20:
                    raise Fail("ERROR: (QuotaExceeded) Maximum number of consumer groups (20) reached.")
                h["consumerGroups"].append(o["name"])
                _az_save(sess, W)
                return _azo(o, {"name": o["name"]})
            if act2 == "delete":
                h["consumerGroups"] = [c_ for c_ in h["consumerGroups"] if c_ != o.get("name")]
                _az_save(sess, W)
                return ""
        h = next((h for h in n["hubs"] if h["name"] == o.get("name")), None)
        if not h and act != "create":
            raise Fail(f"ERROR: (EntityNotFound) The messaging entity '{o.get('name')}' could not be found.")
        if act == "show":
            return _azo(o, dict(h, partitionIds=[str(i) for i in range(h["partitionCount"])]))
        _az_deny(sess, "Microsoft.EventHub/namespaces/eventhubs/write", _rid(n["resourceGroup"], "Microsoft.EventHub/namespaces", n["name"]))
        if act == "create":
            pc = int(o.get("partition-count") or 2)
            if n["sku"]["name"] in ("Basic", "Standard") and pc > 32:
                raise Fail("ERROR: (BadRequest) The specified partition count is outside the allowed range (1-32) for this tier.")
            h = {"name": o["name"], "partitionCount": pc, "messageRetentionInDays": int(o.get("retention-time") or 1), "status": "Active", "consumerGroups": ["$Default"]}
            n["hubs"].append(h)
            _az_save(sess, W)
            return _azo(o, h)
        if act == "update":
            if o.get("partition-count") and int(o["partition-count"]) != h["partitionCount"] and n["sku"]["name"] != "Premium":
                raise Fail("ERROR: (BadRequest) Partition count can't be changed for an existing event hub in Basic/Standard tiers.")
            if o.get("retention-time") or o.get("message-retention"):
                h["messageRetentionInDays"] = int(o.get("retention-time") or o.get("message-retention"))
            _az_save(sess, W)
            return _azo(o, h)
    raise Fail(f"ERROR: 'eventhubs {sub} {act or ''}' is misspelled or not recognized by the system.")


def _az_sql(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "server":
        if act == "list":
            return _azo(o, [{k: v for k, v in s_.items() if k not in ("dbs", "firewall")} for s_ in W["sql"] if not o.get("g") or s_["resourceGroup"] == o["g"]],
                        [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Location", "location"), ("FullyQualifiedDomainName", "fullyQualifiedDomainName")])
        s_ = _az_find(W, "sql", o.get("server") or o.get("name"), o.get("g"), "Microsoft.Sql/servers")
        if act == "show":
            return _azo(o, {k: v for k, v in s_.items() if k not in ("dbs", "firewall")})
        if act == "update":
            _az_deny(sess, "Microsoft.Sql/servers/write", _rid(s_["resourceGroup"], "Microsoft.Sql/servers", s_["name"]), "prod" if "prod" in s_["name"] else "pre")
            if o.get("enable-public-network") is not None:
                s_["publicNetworkAccess"] = "Enabled" if str(o["enable-public-network"]).lower() == "true" else "Disabled"
            if o.get("minimal-tls-version"):
                s_["minimalTlsVersion"] = o["minimal-tls-version"]
            _az_save(sess, W)
            return _azo(o, {k: v for k, v in s_.items() if k not in ("dbs", "firewall")})
        if act == "firewall-rule":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _azo(o, s_["firewall"], [("Name", "name"), ("StartIpAddress", "startIpAddress"), ("EndIpAddress", "endIpAddress")])
            _az_deny(sess, "Microsoft.Sql/servers/firewallRules/write", _rid(s_["resourceGroup"], "Microsoft.Sql/servers", s_["name"]), "prod" if "prod" in s_["name"] else "pre")
            if act2 == "create":
                _need(o, "name", "start-ip-address", "end-ip-address")
                if any(r["name"] == o["name"] for r in s_["firewall"]):
                    s_["firewall"] = [r for r in s_["firewall"] if r["name"] != o["name"]]
                r = {"name": o["name"], "startIpAddress": o["start-ip-address"], "endIpAddress": o["end-ip-address"]}
                s_["firewall"].append(r)
                _az_save(sess, W)
                warn = "WARNING: la regla abre el servidor a todo Internet." if (r["startIpAddress"], r["endIpAddress"]) == ("0.0.0.0", "255.255.255.255") else ""
                return Result(_azo(o, r), warn, 0)
            if act2 == "delete":
                if not any(r["name"] == o.get("name") for r in s_["firewall"]):
                    raise Fail(f"ERROR: (ResourceNotFound) The requested resource of type 'Microsoft.Sql/servers/firewallRules' with name '{o.get('name')}' was not found.")
                s_["firewall"] = [r for r in s_["firewall"] if r["name"] != o.get("name")]
                _az_save(sess, W)
                return ""
    if sub == "db":
        s_ = _az_find(W, "sql", o.get("server"), o.get("g"), "Microsoft.Sql/servers")
        if act == "list":
            return _azo(o, [_sqldb(s_, d) for d in s_["dbs"]], [("Name", "name"), ("Sku", "currentSku.name"), ("Status", "status"), ("MaxSizeGb", lambda r: r["maxSizeBytes"] // 1024 ** 3)])
        d = next((d for d in s_["dbs"] if d["name"] == o.get("name")), None)
        if not d:
            raise Fail(f"ERROR: (ResourceNotFound) The requested resource of type 'Microsoft.Sql/servers/databases' with name '{o.get('name')}' was not found.")
        if act == "show":
            return _azo(o, _sqldb(s_, d))
        if act == "list-usages":
            res = [{"name": "database_size", "displayName": "Database Size", "currentValue": int(d["usedGb"] * 1024 ** 3), "limit": d["maxSizeBytes"], "unit": "Bytes"}]
            pct = d["usedGb"] / (d["maxSizeBytes"] / 1024 ** 3) * 100
            return Result(_azo(o, res), f"WARNING: {d['name']} usa el {pct:.1f}% de su tamaño máximo." if pct > 85 else "", 0)
        _az_deny(sess, "Microsoft.Sql/servers/databases/write", _rid(s_["resourceGroup"], "Microsoft.Sql/servers", s_["name"]) + "/databases/" + d["name"],
                 "prod" if "prod" in s_["name"] else "pre")
        if act == "update":
            if o.get("max-size"):
                m = _re.fullmatch(r"(\d+)\s*(GB|TB)", o["max-size"].upper())
                if not m:
                    raise Fail("ERROR: argument --max-size: invalid size_conversion value (use p. ej. 500GB)")
                size = int(m.group(1)) * (1024 if m.group(2) == "TB" else 1)
                limit = {"Basic": 2, "Standard": 1024, "GeneralPurpose": 4096}.get(d["sku"]["tier"], 1024)
                if size > limit:
                    raise Fail(f"ERROR: (InvalidMaxSizeTierCombination) The tier '{d['sku']['tier']}' does not support the database max size '{size} GB'.")
                if size < d["usedGb"]:
                    raise Fail("ERROR: (InvalidMaxSizeTierCombination) The max size can't be smaller than the current used space.")
                d["maxSizeBytes"] = size * 1024 ** 3
            if o.get("service-objective"):
                d["sku"]["name"] = o["service-objective"]
            _az_save(sess, W)
            return _azo(o, _sqldb(s_, d))
        if act == "pause" or act == "resume":
            d["status"] = "Paused" if act == "pause" else "Online"
            _az_save(sess, W)
            return ""
    raise Fail(f"ERROR: 'sql {sub} {act or ''}' is misspelled or not recognized by the system.")


def _sqldb(s_, d):
    return {"name": d["name"], "id": _rid(s_["resourceGroup"], "Microsoft.Sql/servers", s_["name"]) + "/databases/" + d["name"], "status": d["status"],
            "currentSku": d["sku"], "maxSizeBytes": d["maxSizeBytes"], "zoneRedundant": d["zoneRedundant"], "currentBackupStorageRedundancy": d["backupStorageRedundancy"],
            "location": s_["location"], "resourceGroup": s_["resourceGroup"]}


def _stacct(W, name):
    a = next((a for a in W["storage"] if a["name"] == name), None)
    if not a:
        raise Fail(f"ERROR: The specified account '{name}' was not found." if name else "ERROR: Missing account name: --account-name")
    return a


def _az_storage(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    env_of = lambda a: _az_env(a["resourceGroup"])  # noqa: E731
    if sub == "account":
        if act == "list":
            return _azo(o, [{k: v for k, v in a.items() if k not in ("containers", "fs")} for a in W["storage"] if not o.get("g") or a["resourceGroup"] == o["g"]],
                        [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Kind", "kind"), ("Sku", "sku.name"), ("HNS", "isHnsEnabled")])
        a = _stacct(W, o.get("name") or o.get("account-name"))
        if act == "show":
            return _azo(o, {k: v for k, v in a.items() if k not in ("containers", "fs")} | {"primaryEndpoints": {"blob": f"https://{a['name']}.blob.core.windows.net/",
                                                                                                                  "dfs": f"https://{a['name']}.dfs.core.windows.net/"}})
        if act == "update":
            _az_deny(sess, "Microsoft.Storage/storageAccounts/write", _rid(a["resourceGroup"], "Microsoft.Storage/storageAccounts", a["name"]), env_of(a))
            if o.get("allow-blob-public-access") is not None:
                a["allowBlobPublicAccess"] = o["allow-blob-public-access"] is True or str(o["allow-blob-public-access"]).lower() == "true"
            if o.get("min-tls-version"):
                a["minimumTlsVersion"] = o["min-tls-version"]
            _az_save(sess, W)
            note = ""
            if not a["allowBlobPublicAccess"] and any(c_["publicAccess"] for c_ in a["containers"].values()):
                note = "Nota: los contenedores con acceso público dejan de servirse anónimamente (comprueba que la web no cargaba imágenes de ahí)."
            return Result(_azo(o, {k: v for k, v in a.items() if k not in ("containers", "fs")}), note, 0)
        if act == "keys":
            _az_deny(sess, "Microsoft.Storage/storageAccounts/listKeys/action", _rid(a["resourceGroup"], "Microsoft.Storage/storageAccounts", a["name"]), env_of(a))
            return Result(_azo(o, [{"keyName": f"key{i}", "permissions": "FULL", "value": sha(a["name"] + str(i), 86) + "=="} for i in (1, 2)]),
                          "WARNING: las account keys dan acceso total; preferible --auth-mode login (Entra ID + RBAC) o SAS con caducidad corta.", 0)
    a = _stacct(W, o.get("account-name"))
    if sess.role == "viewer" and act in ("upload", "delete", "create", "download"):
        raise Fail(f"ERROR: You do not have the required permissions needed to perform this operation.\nDepending on your operation, you may need to be assigned one of the "
                   f"following roles:\n    \"Storage Blob Data Owner\"\n    \"Storage Blob Data Contributor\"\n    \"Storage Blob Data Reader\"\n    \"Storage Queue Data Contributor\"")
    if sub == "container":
        if act == "list":
            return _azo(o, [{"name": n, "properties": {"publicAccess": c_["publicAccess"], "lastModified": ago_iso(86400 * 30)}} for n, c_ in a["containers"].items()] +
                        [{"name": n, "properties": {"publicAccess": None}} for n in a["fs"]], [("Name", "name"), ("PublicAccess", "properties.publicAccess")])
        if act == "create":
            _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/write", a["name"], env_of(a))
            n = o.get("name")
            if not _re.fullmatch(r"[a-z0-9](?:[a-z0-9]|-(?!-)){1,61}[a-z0-9]", n or ""):
                raise Fail("ERROR: (InvalidResourceName) The specifed resource name contains invalid characters.")
            if o.get("public-access") and not a["allowBlobPublicAccess"]:
                raise Fail("ERROR: (PublicAccessNotPermitted) Public access is not permitted on this storage account.")
            created = n not in a["containers"]
            a["containers"].setdefault(n, {"publicAccess": o.get("public-access"), "blobs": {}})
            _az_save(sess, W)
            return _azo(o, {"created": created})
    if sub == "blob":
        c_ = a["containers"].get(o.get("container-name") or "")
        if c_ is None and o.get("container-name") in a["fs"]:
            c_ = {"blobs": a["fs"][o["container-name"]]}
        if c_ is None:
            raise Fail("ERROR: The specified container does not exist.\nErrorCode:ContainerNotFound")
        blobs = c_["blobs"]
        if act == "list":
            pre = o.get("prefix") or ""
            return _azo(o, [{"name": k, "properties": {"contentLength": v, "blobType": "BlockBlob", "lastModified": ago_iso(86400)}} for k, v in sorted(blobs.items()) if k.startswith(pre)],
                        [("Name", "name"), ("Blob Type", "properties.blobType"), ("Length", "properties.contentLength"), ("Last Modified", "properties.lastModified")])
        if act == "upload":
            _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write", a["name"], env_of(a))
            f = o.get("file")
            if not f:
                raise Fail("ERROR: the following arguments are required: --file/-f")
            body = sess.vfs.read(sess.path(f))
            name = o.get("name") or f.rsplit("/", 1)[-1]
            if name in blobs and not o.get("overwrite"):
                raise Fail("ERROR: The specified blob already exists.\nRequestId:" + sha(now_iso(), 8) + "\nErrorCode:BlobAlreadyExists\n(usa --overwrite)")
            blobs[name] = len(body.encode())
            _az_save(sess, W)
            return Result(_azo(o, {"etag": '"0x8DC' + sha(name, 12).upper() + '"', "lastModified": now_iso()}), "Finished[#############################################################]  100.0000%", 0)
        if act == "download":
            name = o.get("name")
            if name not in blobs:
                raise Fail("ERROR: The specified blob does not exist.\nErrorCode:BlobNotFound")
            sess.vfs.write(sess.path(o.get("file") or name.rsplit("/", 1)[-1]), f"(simulador) contenido de {a['name']}/{o.get('container-name')}/{name} ({blobs[name]} bytes)\n",
                           owner=sess.file_owner(), make_parents=True)
            return Result(_azo(o, {"name": name, "properties": {"contentLength": blobs[name]}}), "Finished[#############################################################]  100.0000%", 0)
        if act == "delete":
            _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete", a["name"], env_of(a))
            if o.get("name") not in blobs:
                raise Fail("ERROR: The specified blob does not exist.\nErrorCode:BlobNotFound")
            del blobs[o["name"]]
            _az_save(sess, W)
            return ""
    if sub == "fs":
        if not a["isHnsEnabled"]:
            raise Fail(f"ERROR: This endpoint does not support BlobStorageEvents or SoftDelete. Please disable these account features if you would like to use this endpoint.\n"
                       f"(simulador) {a['name']} no tiene espacio de nombres jerárquico (HNS): no es ADLS Gen2. Usa sttiendadatalake.")
        if act == "list":
            return _azo(o, [{"name": n, "lastModified": ago_iso(86400 * 60), "publicAccess": None} for n in a["fs"]], [("Name", "name"), ("Public Access", "publicAccess")])
        if act == "create":
            _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/write", a["name"], env_of(a))
            n = o.get("name")
            if n in a["fs"]:
                raise Fail("ERROR: The specified filesystem already exists.\nErrorCode:ContainerAlreadyExists")
            a["fs"][n] = {}
            _az_save(sess, W)
            return _azo(o, {"client_request_id": _guid(now_iso()), "etag": '"0x8DC' + sha(n, 12).upper() + '"', "last_modified": now_iso()})
        fsname = o.get("file-system")
        if fsname not in a["fs"]:
            raise Fail("ERROR: The specified filesystem does not exist.\nErrorCode:FilesystemNotFound")
        files = a["fs"][fsname]
        if act == "directory":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                base = (o.get("path") or "").strip("/")
                dirs = set()
                for k in files:
                    parts = k.split("/")[:-1]
                    for i in range(1, len(parts) + 1):
                        d = "/".join(parts[:i])
                        if not base or d.startswith(base + "/"):
                            if o.get("recursive", True) or d.count("/") == (base.count("/") + 1 if base else 0):
                                dirs.add(d)
                return _azo(o, [{"name": d, "isDirectory": True, "permissions": "rwxr-x---", "owner": "$superuser", "group": "$superuser"} for d in sorted(dirs)],
                            [("Name", "name"), ("IsDirectory", "isDirectory"), ("Permissions", "permissions")])
            if act2 == "create":
                _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write", a["name"], env_of(a))
                files[o["name"].strip("/") + "/.keep"] = 0
                _az_save(sess, W)
                return ""
            if act2 == "access":
                return _azo(o, {"acl": "user::rwx,group::r-x,other::---,group:" + _guid("grp-data-team") + ":r-x", "group": "$superuser", "owner": "$superuser",
                                "permissions": "rwxr-x---"})
        if act == "file":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                base = (o.get("path") or "").strip("/")
                data = [{"name": k, "contentLength": v, "isDirectory": False, "lastModified": ago_iso(86400)} for k, v in sorted(files.items())
                        if not k.endswith("/.keep") and (not base or k.startswith(base + "/"))]
                return _azo(o, data, [("Name", "name"), ("Content Length", "contentLength"), ("Last Modified", "lastModified")])
            if act2 == "upload":
                _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/write", a["name"], env_of(a))
                body = sess.vfs.read(sess.path(o.get("source") or ""))
                files[(o.get("path") or "").strip("/")] = len(body.encode())
                _az_save(sess, W)
                return _azo(o, {"etag": '"0x8DC' + sha(o.get("path") or "", 12).upper() + '"'})
            if act2 == "delete":
                _az_deny(sess, "Microsoft.Storage/storageAccounts/blobServices/containers/blobs/delete", a["name"], env_of(a))
                files.pop((o.get("path") or "").strip("/"), None)
                _az_save(sess, W)
                return ""
    raise Fail(f"ERROR: 'storage {sub} {act or ''}' is misspelled or not recognized by the system.")


def _az_databricks(sess, pos, o, W):
    sub, act = (pos[1] if len(pos) > 1 else None), (pos[2] if len(pos) > 2 else None)
    if sub == "workspace":
        if act == "list":
            return _azo(o, W["databricks"], [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Sku", "sku.name"), ("WorkspaceUrl", "workspaceUrl")])
        if act == "show":
            return _azo(o, _az_find(W, "databricks", o.get("name"), o.get("g"), "Microsoft.Databricks/workspaces"))
    raise Fail(f"ERROR: 'databricks {sub} {act or ''}' is misspelled or not recognized by the system.")


def _az_functionapp(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    if sub == "list":
        return _azo(o, [{k: v for k, v in f.items() if k not in ("settings", "functions")} for f in W["functionapps"] if not o.get("g") or f["resourceGroup"] == o["g"]],
                    [("Name", "name"), ("Location", "location"), ("State", "state"), ("ResourceGroup", "resourceGroup"), ("DefaultHostName", "defaultHostName")])
    _need(o, "g", "name")
    f = _az_find(W, "functionapps", o["name"], o["g"], "Microsoft.Web/sites")
    env = _az_env(f["resourceGroup"])
    if sub == "show":
        return _azo(o, {k: v for k, v in f.items() if k not in ("settings", "functions")} | {"siteConfig": {"linuxFxVersion": f["runtime"]}})
    if sub == "function" and (pos[2] if len(pos) > 2 else "") == "list":
        return _azo(o, [{"name": f"{f['name']}/{x}", "isDisabled": False, "language": f["runtime"].split("|")[0].lower()} for x in f["functions"]])
    if sub in ("restart", "stop", "start"):
        _az_deny(sess, f"Microsoft.Web/sites/{sub}/action", _rid(f["resourceGroup"], "Microsoft.Web/sites", f["name"]), env)
        f["state"] = "Stopped" if sub == "stop" else "Running"
        _az_save(sess, W)
        return ""
    if sub == "config" and (pos[2] if len(pos) > 2 else "") == "appsettings":
        act = pos[3] if len(pos) > 3 else "list"
        if act == "list":
            if sess.role == "viewer":
                raise Fail(f"ERROR: (AuthorizationFailed) The client '{sess.username}@tienda.example.com' does not have authorization to perform action "
                           f"'Microsoft.Web/sites/config/list/action' over scope '{_rid(f['resourceGroup'], 'Microsoft.Web/sites', f['name'])}/config/appsettings'.")
            data = [{"name": k, "slotSetting": False, "value": v} for k, v in f["settings"].items()]
            plain = [k for k, v in f["settings"].items() if "SharedAccessKey=" in v or "AccountKey=" in v]
            return Result(_azo(o, data, [("Name", "name"), ("Value", "value")]),
                          "\n".join(f"WARNING: {k} contiene un secreto en claro; usa una referencia a Key Vault (@Microsoft.KeyVault(SecretUri=...))." for k in plain), 0)
        _az_deny(sess, "Microsoft.Web/sites/config/write", _rid(f["resourceGroup"], "Microsoft.Web/sites", f["name"]), env)
        if act == "set":
            for kv in (o.get("settings") or []):
                k, _, v = kv.partition("=")
                f["settings"][k] = v
        elif act == "delete":
            for k in (o.get("setting-names") or []):
                f["settings"].pop(k, None)
        _az_save(sess, W)
        return Result(_azo(o, [{"name": k, "slotSetting": False, "value": None} for k in f["settings"]]), "Nota: cambiar app settings reinicia la Function App.", 0)
    raise Fail(f"ERROR: 'functionapp {sub}' is misspelled or not recognized by the system.")


def _az_network(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    nid = lambda t, n: _rid("rg-tienda-network", f"Microsoft.Network/{t}", n)  # noqa: E731
    if sub == "vnet":
        if act == "list":
            return _azo(o, [{k: v for k, v in x.items() if k not in ("subnets", "peerings")} | {"id": nid("virtualNetworks", x["name"])} for x in W["vnets"]
                            if not o.get("g") or x["resourceGroup"] == o["g"]], [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Location", "location"),
                                                                                  ("AddressSpace", lambda r: ",".join(r["addressSpace"]["addressPrefixes"]))])
        vn = _az_find(W, "vnets", o.get("vnet-name") or o.get("name"), o.get("g"), "Microsoft.Network/virtualNetworks")
        if act == "show":
            return _azo(o, dict(vn, id=nid("virtualNetworks", vn["name"])))
        if act == "subnet":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _azo(o, vn["subnets"], [("Name", "name"), ("AddressPrefix", "addressPrefix"), ("NSG", "networkSecurityGroup")])
            s_ = next((s_ for s_ in vn["subnets"] if s_["name"] == o.get("name")), None)
            if not s_:
                raise Fail(f"ERROR: (NotFound) Resource '{o.get('name')}' not found.")
            return _azo(o, s_)
        if act == "peering":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _azo(o, vn["peerings"], [("Name", "name"), ("PeeringState", "peeringState"), ("Remote", "remote")])
            p = next((p for p in vn["peerings"] if p["name"] == o.get("name")), None)
            if not p:
                raise Fail(f"ERROR: (NotFound) Resource '{o.get('name')}' not found.")
            if act2 == "show":
                return _azo(o, p)
            if act2 == "sync":
                _az_deny(sess, "Microsoft.Network/virtualNetworks/virtualNetworkPeerings/write", nid("virtualNetworks", vn["name"]))
                p["peeringState"] = "Connected"
                for other in W["vnets"]:
                    for q in other["peerings"]:
                        if q["remote"] == vn["name"]:
                            q["peeringState"] = "Connected"
                _az_save(sess, W)
                return _azo(o, p)
    if sub == "nsg":
        if act == "list":
            return _azo(o, [{k: v for k, v in x.items() if k != "rules"} for x in W["nsgs"]], [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Location", "location")])
        if act == "rule":
            act2 = pos[3] if len(pos) > 3 else "list"
            n = _az_find(W, "nsgs", o.get("nsg-name"), o.get("g"), "Microsoft.Network/networkSecurityGroups")
            if act2 == "list":
                return _azo(o, sorted(n["rules"], key=lambda r: r["priority"]), [("Name", "name"), ("Priority", "priority"), ("Direction", "direction"), ("Access", "access"),
                                                                                  ("Protocol", "protocol"), ("SourceAddressPrefix", "sourceAddressPrefix"),
                                                                                  ("DestinationPortRange", "destinationPortRange")])
            _az_deny(sess, "Microsoft.Network/networkSecurityGroups/securityRules/write", nid("networkSecurityGroups", n["name"]))
            if act2 in ("create", "update"):
                _need(o, "name")
                r = next((r for r in n["rules"] if r["name"] == o["name"]), None)
                if act2 == "create":
                    _need(o, "priority")
                    pr = int(o["priority"])
                    clash = next((r for r in n["rules"] if r["priority"] == pr and r["direction"] == o.get("direction", "Inbound") and r["name"] != o["name"]), None)
                    if clash:
                        raise Fail(f"ERROR: (SecurityRuleConflict) Security rule {o['name']} conflicts with rule {clash['name']}. Rules cannot have the same Priority and Direction.")
                    if not 100 <= pr <= 4096:
                        raise Fail("ERROR: (SecurityRuleInvalidPriority) Security rule has invalid Priority. Value provided: %d Allowed range 100-4096." % pr)
                    src = o.get("source-address-prefixes") or ["*"]
                    ports = o.get("destination-port-ranges") or ["*"]
                    r = {"name": o["name"], "priority": pr, "direction": o.get("direction", "Inbound"), "access": o.get("access", "Allow"), "protocol": o.get("protocol", "*"),
                         "sourceAddressPrefix": ",".join(src), "destinationPortRange": ",".join(ports)}
                    n["rules"] = [x for x in n["rules"] if x["name"] != o["name"]] + [r]
                else:
                    if not r:
                        raise Fail(f"ERROR: (NotFound) Security rule '{o['name']}' not found.")
                    if o.get("source-address-prefixes"):
                        r["sourceAddressPrefix"] = ",".join(o["source-address-prefixes"])
                    if o.get("access"):
                        r["access"] = o["access"]
                    if o.get("destination-port-ranges"):
                        r["destinationPortRange"] = ",".join(o["destination-port-ranges"])
                _az_save(sess, W)
                warn = ""
                if r["access"] == "Allow" and r["sourceAddressPrefix"] in ("*", "Internet", "0.0.0.0/0") and any(p in r["destinationPortRange"].split(",") for p in ("22", "3389", "*")):
                    warn = "WARNING: regla de entrada abierta a Internet para administración; usa Azure Bastion o restringe el origen."
                return Result(_azo(o, r), warn, 0)
            if act2 == "delete":
                n["rules"] = [r for r in n["rules"] if r["name"] != o.get("name")]
                _az_save(sess, W)
                return ""
    if sub == "vnet-gateway":
        if act == "list":
            return _azo(o, W["vgws"], [("Name", "name"), ("GatewayType", "gatewayType"), ("Sku", "sku.name"), ("EnableBgp", "enableBgp")])
        gw = _az_find(W, "vgws", o.get("name"), o.get("g"), "Microsoft.Network/virtualNetworkGateways")
        if act == "show":
            return _azo(o, gw)
        if act == "list-bgp-peer-status":
            peers = [{"neighbor": "192.168.255.1", "asn": 65010, "state": "Connected", "connectedDuration": "12.04:11:31", "routesReceived": 6, "messagesSent": 21002, "messagesReceived": 20980},
                     {"neighbor": "169.254.21.1", "asn": 64512, "state": "Connected" if _vpn_ok(W) else "Connecting", "connectedDuration": "00:03:12" if _vpn_ok(W) else "",
                      "routesReceived": 3 if _vpn_ok(W) else 0, "messagesSent": 12, "messagesReceived": 12 if _vpn_ok(W) else 0}]
            return _azo(o, {"value": peers}, None)
        if act == "list-learned-routes":
            routes = [{"network": "192.168.0.0/16", "origin": "EBgp", "sourcePeer": "192.168.255.1", "asPath": "65010", "nextHop": "192.168.255.1"}]
            if _vpn_ok(W):
                routes += [{"network": n, "origin": "EBgp", "sourcePeer": "169.254.21.1", "asPath": "64512", "nextHop": "169.254.21.1"}
                           for n in ("10.20.0.0/16", "10.21.0.0/16", "10.0.0.0/16")]
            return _azo(o, {"value": routes})
        if act == "reset":
            _az_deny(sess, "Microsoft.Network/virtualNetworkGateways/reset/action", nid("virtualNetworkGateways", gw["name"]))
            return Result("", "Nota: reiniciar el gateway corta todos los túneles ~1-2 min y no arregla una PSK o una política IKE que no coinciden.", 0)
    if sub == "vpn-connection":
        if act == "list":
            return _azo(o, [{k: v for k, v in c_.items() if not k.startswith("x-") and k != "sharedKeyHash"} for c_ in W["vpnconns"]],
                        [("Name", "name"), ("ConnectionType", "connectionType"), ("ConnectionStatus", "connectionStatus"), ("EnableBgp", "enableBgp")])
        c_ = _az_find(W, "vpnconns", o.get("name"), o.get("g"), "Microsoft.Network/connections")
        if act == "show":
            return _azo(o, {k: v for k, v in c_.items() if not k.startswith("x-") and k != "sharedKeyHash"})
        if act == "shared-key":
            act2 = pos[3] if len(pos) > 3 else "show"
            name = o.get("connection-name") or o.get("name")
            c_ = _az_find(W, "vpnconns", name, o.get("g"), "Microsoft.Network/connections")
            if act2 == "show":
                _az_deny(sess, "Microsoft.Network/connections/sharedKey/read", nid("connections", c_["name"]))
                return _azo(o, {"value": "(hash) " + c_["sharedKeyHash"]})
            if act2 in ("update", "reset"):
                _az_deny(sess, "Microsoft.Network/connections/sharedKey/write", nid("connections", c_["name"]))
                val = o.get("value") or ""
                c_["sharedKeyHash"] = sha("psk-aws" if val == "psk-aws" or sha(val, 12) == c_.get("x-expected") else val, 12) if val else c_["sharedKeyHash"]
                c_["connectionStatus"] = "Connected" if c_.get("x-expected") in (None, c_["sharedKeyHash"]) else "NotConnected"
                _az_save(sess, W)
                return _azo(o, {"value": "(oculto)"})
        if act == "show-device-config-script" or act == "list-ike-sas":
            return _azo(o, [{"localEndpoint": "20.86.14.201", "remoteEndpoint": c_["remoteAddress"], "state": "Established" if c_["connectionStatus"] == "Connected" else "Initiating",
                             "lastError": "" if c_["connectionStatus"] == "Connected" else "IKE authentication credentials are unacceptable (AUTHENTICATION_FAILED)"}])
    if sub == "vpn-gateway" and act == "list":
        return _azo(o, [])
    if sub == "local-gateway" and act == "list":
        return _azo(o, W["lgws"], [("Name", "name"), ("GatewayIpAddress", "gatewayIpAddress")])
    if sub == "public-ip" and act == "list":
        return _azo(o, W["pips"], [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("IpAddress", "ipAddress"), ("Sku", "sku.name")])
    if sub == "private-endpoint" and act == "list":
        return _azo(o, W["pes"], [("Name", "name"), ("Target", "target"), ("GroupIds", lambda r: ",".join(r["groupIds"])), ("PrivateIp", "privateIp"), ("State", "connectionState")])
    if sub == "private-dns" and act == "zone" and (pos[3] if len(pos) > 3 else "") == "list":
        return _azo(o, W["dnszones"], [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("NumberOfRecordSets", "numberOfRecordSets")])
    raise Fail(f"ERROR: 'network {sub} {act or ''}' is misspelled or not recognized by the system.\n(simulador) soportado: network vnet [subnet|peering], nsg [rule], vnet-gateway, "
               "vpn-connection [shared-key], vpn-gateway list, local-gateway list, public-ip list, private-endpoint list, private-dns zone list")


def _vpn_ok(W):
    c_ = next((c_ for c_ in W["vpnconns"] if c_["name"] == "cn-aws-tienda-tgw"), None)
    return bool(c_ and c_["connectionStatus"] == "Connected")


def _az_aro(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    if sub == "list":
        return _azo(o, [{k: v for k, v in x.items() if k != "kubeadminPassword"} for x in W["aro"]],
                    [("Name", "name"), ("ResourceGroup", "resourceGroup"), ("Version", "clusterProfile.version"), ("ProvisioningState", "provisioningState")])
    _need(o, "g", "name")
    x = _az_find(W, "aro", o["name"], o["g"], "Microsoft.RedHatOpenShift/openShiftClusters")
    if sub == "show":
        return _azo(o, {k: v for k, v in x.items() if k != "kubeadminPassword"})
    if sub == "list-credentials":
        _az_deny(sess, "Microsoft.RedHatOpenShift/openShiftClusters/listCredentials/action", _rid(x["resourceGroup"], "Microsoft.RedHatOpenShift/openShiftClusters", x["name"]))
        return Result(_azo(o, {"kubeadminPassword": x["kubeadminPassword"], "kubeadminUsername": "kubeadmin"}),
                      "Nota: kubeadmin es una cuenta de emergencia; lo normal es entrar con el IdP (oc login --web).", 0)
    if sub == "get-versions":
        return _azo(o, ["4.13.40", "4.14.16", "4.15.27"])
    raise Fail(f"ERROR: 'aro {sub}' is misspelled or not recognized by the system.")


def _ado_defaults(sess, o):
    st = sess.state.setdefault("az", {})
    d = st.get("devops", {})
    org = o.get("organization") or o.get("org") or d.get("organization")
    proj = o.get("project") or o.get("p") or d.get("project")
    if not org:
        raise Fail("ERROR: --organization must be specified. The value should be the URI of your Azure DevOps organization, for example: https://dev.azure.com/MyOrganization/ "
                   "or your Azure DevOps Server organization. You can set a default value by running: az devops configure --defaults organization=https://dev.azure.com/MyOrganization/. "
                   "For auto detection to work (--detect true), you must be in a local Git directory that has a \"remote\" referencing a Azure DevOps or Azure DevOps Server repository.")
    if org.rstrip("/") != "https://dev.azure.com/tienda":
        raise Fail(f"ERROR: TF400813: The user '{sess.username}@tienda.example.com' is not authorized to access this resource. ({org})")
    return org, proj


def _az_devops(sess, pos, o, W):
    sub = pos[1] if len(pos) > 1 else None
    if sub == "configure":
        st = sess.state.setdefault("az", {})
        d = st.setdefault("devops", {})
        defaults = o.get("defaults")
        if defaults:
            for kv in (defaults if isinstance(defaults, list) else [defaults]):
                for part in kv.split():
                    k, _, v = part.partition("=")
                    d[k] = v
            sess.save()
            return ""
        if o.get("list") or len(pos) == 2:
            return f"[defaults]\norganization = {d.get('organization', '')}\nproject = {d.get('project', '')}"
    _ado_defaults(sess, o)
    if sub == "project" and (pos[2] if len(pos) > 2 else "") == "list":
        return _azo(o, {"value": W["devops"]["projects"]} if (o.get("output") or "json") == "json" else W["devops"]["projects"],
                    [("ID", "id"), ("Name", "name"), ("Visibility", "visibility")])
    if sub == "service-endpoint" and (pos[2] if len(pos) > 2 else "") == "list":
        return _azo(o, [{"name": "arm-tienda-prod", "type": "azurerm", "authorization": {"scheme": "WorkloadIdentityFederation"}, "isReady": True},
                        {"name": "arm-tienda-nonprod", "type": "azurerm", "authorization": {"scheme": "ServicePrincipal"}, "isReady": True},
                        {"name": "acr-tiendaregistry", "type": "dockerregistry", "authorization": {"scheme": "ServicePrincipal"}, "isReady": True}],
                    [("Name", "name"), ("Type", "type"), ("Scheme", "authorization.scheme")])
    raise Fail(f"ERROR: 'devops {sub}' is misspelled or not recognized by the system.")


def _az_repos(sess, pos, o, W):
    _ado_defaults(sess, o)
    repos = sorted({p["repo"] for p in W["devops"]["pipelines"]})
    return _azo(o, [{"name": r, "defaultBranch": "refs/heads/main", "remoteUrl": f"https://tienda@dev.azure.com/tienda/_git/{r}"} for r in repos],
                [("Name", "name"), ("DefaultBranch", "defaultBranch")])


def _az_pipelines(sess, pos, o, W):
    org, proj = _ado_defaults(sess, o)
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    D = W["devops"]
    pls = [p for p in D["pipelines"] if not proj or p["project"] == proj]

    def view_run(r):
        p = next(x for x in D["pipelines"] if x["id"] == r["pipeline"])
        return {"id": r["id"], "buildNumber": f"20261217.{r['id'] % 10}", "definition": {"id": p["id"], "name": p["name"]}, "project": {"name": p["project"]},
                "result": r["result"], "status": r["status"], "sourceBranch": r["sourceBranch"], "queueTime": r["queueTime"], "finishTime": r["finishTime"],
                "requestedFor": {"displayName": r["requestedFor"]}, "url": f"{org}/{p['project']}/_build/results?buildId={r['id']}"}
    if sub == "list":
        return _azo(o, [{"id": p["id"], "name": p["name"], "path": p["folder"], "queueStatus": "enabled", "repository": {"name": p["repo"]}} for p in pls],
                    [("ID", "id"), ("Path", "path"), ("Name", "name"), ("Status", "queueStatus")])
    if sub == "show":
        p = next((p for p in D["pipelines"] if p["name"] == o.get("name") or str(p["id"]) == str(o.get("id"))), None)
        if not p:
            raise Fail(f"ERROR: There were no build definitions matching name \"{o.get('name')}\" in project \"{proj}\".")
        return _azo(o, p)
    if sub == "run":
        p = next((p for p in pls if p["name"] == o.get("name") or str(p["id"]) == str(o.get("id"))), None)
        if not p:
            raise Fail(f"ERROR: There were no build definitions matching name \"{o.get('name')}\" in project \"{proj}\".")
        if sess.role == "viewer":
            raise Fail(f"ERROR: TF215106: Access denied. {sess.username}@tienda.example.com needs Queue builds permissions for build pipeline {p['name']} to queue the build.")
        rid = max(r["id"] for r in D["runs"]) + 1
        result, log = "succeeded", ""
        if p["name"] == "infra-network" and not _vpn_ok(W):
            result, log = "failed", "##[error]Error: creating Virtual Network Gateway Connection \"cn-aws-tienda-tgw\": IPsec shared key does not match the remote peer (IKE_SA_INIT failed)"
        r = {"id": rid, "pipeline": p["id"], "result": result, "status": "completed", "sourceBranch": "refs/heads/" + (o.get("branch") or "main").replace("refs/heads/", ""),
             "queueTime": now_iso(), "finishTime": now_iso(), "requestedFor": sess.username, "x-log": log}
        D["runs"].append(r)
        _az_save(sess, W)
        return _azo(o, view_run(r))
    if sub == "runs":
        if act == "list":
            runs = [r for r in D["runs"] if any(p["id"] == r["pipeline"] for p in pls)]
            if o.get("pipeline-ids"):
                runs = [r for r in runs if str(r["pipeline"]) == str(o["pipeline-ids"])]
            if o.get("result"):
                runs = [r for r in runs if r["result"] == o["result"]]
            runs = sorted(runs, key=lambda r: -r["id"])[:int(o.get("top") or 50)]
            return _azo(o, [view_run(r) for r in runs], [("Run ID", "id"), ("Number", "buildNumber"), ("Status", "status"), ("Result", "result"),
                                                         ("Pipeline Name", "definition.name"), ("Source Branch", "sourceBranch"), ("Queued Time", "queueTime")])
        if act == "show":
            r = next((r for r in D["runs"] if str(r["id"]) == str(o.get("id"))), None)
            if not r:
                raise Fail(f"ERROR: The requested build {o.get('id')} could not be found.")
            out = view_run(r)
            return Result(_azo(o, out), r.get("x-log") or "", 0)
    if sub == "variable-group" and act == "list":
        return _azo(o, D["variablegroups"], [("ID", "id"), ("Name", "name"), ("Type", "type")])
    raise Fail(f"ERROR: 'pipelines {sub} {act or ''}' is misspelled or not recognized by the system.")


def _az_acr(sess, pos, o, W):
    reg = sess.store.get("cloud.acr", "tiendaregistry")
    sub = pos[1]
    if (o.get("name") or o.get("registry")) not in ("tiendaregistry", None):
        raise Fail(f"ERROR: The resource with name '{o.get('name') or o.get('registry')}' and type 'Microsoft.ContainerRegistry/registries' could not be found in subscription.")
    if sub == "show":
        return _azo(o, {"name": "tiendaregistry", "loginServer": reg["loginServer"], "sku": {"name": reg["sku"], "tier": reg["sku"]}, "resourceGroup": reg["resourceGroup"],
                        "adminUserEnabled": False, "publicNetworkAccess": "Enabled", "zoneRedundancy": "Enabled", "anonymousPullEnabled": False,
                        "policies": {"retentionPolicy": {"days": 30, "status": "enabled"}, "quarantinePolicy": {"status": "disabled"}, "trustPolicy": {"status": "disabled"}}})
    if sub == "check-health":
        return Result("Docker daemon status: available\nDocker version: 'Docker version 26.1.4'\nDocker pull of 'mcr.microsoft.com/mcr/hello-world:latest' : OK\n"
                      "Azure CLI version: 2.61.0\nDNS lookup to tiendaregistry.azurecr.io at IP 20.61.97.130 : OK\nChallenge endpoint https://tiendaregistry.azurecr.io/v2/ : OK\n"
                      "Fetch refresh token for registry 'tiendaregistry.azurecr.io' : OK\nFetch access token for registry 'tiendaregistry.azurecr.io' : OK\n\nPlease refer to "
                      "https://aka.ms/acr/health-check for more information.", "", 0)
    if sub == "task":
        return _azo(o, [{"name": "purge-old-tags", "status": "Enabled", "platform": {"os": "linux"}, "trigger": {"timerTriggers": [{"schedule": "0 3 * * *"}]},
                         "step": {"type": "EncodedTask", "cmd": "acr purge --filter 'tienda/.*:.*' --ago 90d --untagged --keep 10"}}],
                    [("Name", "name"), ("Platform", "platform.os"), ("Status", "status"), ("Trigger", lambda r: "Timer")])
    act = pos[2]
    repo = sess.store.get("registry.repo", f"registry.tienda.io/{o.get('repository') or (o.get('image') or '').split(':')[0]}")
    if not repo:
        raise Fail("ERROR: The requested data does not exist.")
    if act == "show":
        if o.get("image"):
            tag = o["image"].split(":", 1)[1] if ":" in o["image"] else "latest"
            t = repo["tags"].get(tag)
            if not t:
                raise Fail("ERROR: The requested data does not exist.")
            return _azo(o, {"digest": t["digest"], "name": tag, "createdTime": t["pushed"], "lastUpdateTime": t["pushed"], "signed": False,
                            "changeableAttributes": {"deleteEnabled": True, "writeEnabled": True, "readEnabled": True, "listEnabled": True}})
        return _azo(o, {"registry": reg["loginServer"], "imageName": o["repository"], "tagCount": len(repo["tags"]), "manifestCount": len(repo["tags"]),
                        "createdTime": min(v["pushed"] for v in repo["tags"].values()), "lastUpdateTime": max(v["pushed"] for v in repo["tags"].values())})
    if act == "untag":
        sess.can_write("aks-prod", "delete", "registry tags")
        tag = (o.get("image") or "").split(":", 1)[1] if ":" in (o.get("image") or "") else None
        if tag not in repo["tags"]:
            raise Fail("ERROR: The requested data does not exist.")
        del repo["tags"][tag]
        sess.store.put("registry.repo", f"registry.tienda.io/{o['image'].split(':')[0]}", {k: v for k, v in repo.items() if not k.startswith("_")})
        return ""
    return NotImplemented


def _az_security(sess, pos, o, W):
    """Defender for Cloud: hallazgos de vulnerabilidades de las imágenes del registro (el 'scan' de ACR)."""
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    findings = []
    for r in sess.store.list("registry.repo"):
        if not r["_name"].startswith("registry.tienda.io/"):
            continue
        name = r["_name"].split("/", 1)[1]
        tags = sorted(r["tags"], key=lambda t: r["tags"][t]["pushed"])
        for i, t in enumerate(tags):
            old = len(tags) - i - 1
            for j in range(old * 2 + (1 if "php" in name else 0)):
                sev = ["High", "Medium", "Low", "High"][j % 4] if old else "Medium"
                cve = f"CVE-2024-{int(sha(name + t + str(j), 4), 16) % 9000 + 1000}"
                findings.append({"id": f"{_rid('rg-tienda-shared', 'Microsoft.ContainerRegistry/registries', 'tiendaregistry')}/providers/Microsoft.Security/assessments/"
                                       f"c0b7cfc6-3172-465a-b378-53c7ff2cc0d5/subAssessments/{_guid(cve + name + t)}",
                                 "displayName": f"[{sev}] {cve} en {['openssl', 'libcurl', 'glibc', 'zlib', 'php8.2-common'][j % 5]}", "status": {"code": "Unhealthy", "severity": sev},
                                 "resourceDetails": {"id": f"tiendaregistry.azurecr.io/{name}@{r['tags'][t]['digest']}"},
                                 "additionalData": {"assessedResourceType": "ContainerRegistryVulnerability", "repositoryName": name, "imageDigest": r["tags"][t]["digest"],
                                                    "tags": [t], "cve": cve, "patchable": j % 3 != 2}})
    if sub == "sub-assessment" and act == "list":
        data = findings
        if o.get("assessed-resource-id") and "tiendaregistry" not in o["assessed-resource-id"]:
            data = []
        return _azo(o, data, [("Repository", "additionalData.repositoryName"), ("Tag", lambda r: r["additionalData"]["tags"][0]), ("Severity", "status.severity"),
                              ("CVE", "additionalData.cve"), ("Patchable", "additionalData.patchable")])
    if sub == "assessment" and act == "list":
        n_high = sum(1 for f in findings if f["status"]["severity"] == "High")
        data = [{"displayName": "Azure registry container images should have vulnerabilities resolved (powered by Microsoft Defender Vulnerability Management)",
                 "name": "c0b7cfc6-3172-465a-b378-53c7ff2cc0d5", "status": {"code": "Unhealthy" if findings else "Healthy", "description": f"{len(findings)} findings ({n_high} High)"}},
                {"displayName": "Storage accounts should prevent public blob access", "name": "a0f1f3c3-public-blob",
                 "status": {"code": "Unhealthy" if any(a["allowBlobPublicAccess"] for a in W["storage"]) else "Healthy"}},
                {"displayName": "Management ports should be closed on your virtual machines", "name": "bc303248-mgmt-ports",
                 "status": {"code": "Unhealthy" if any(r["sourceAddressPrefix"] in ("*", "Internet") and r["destinationPortRange"] == "22" and r["access"] == "Allow"
                                                         for n in W["nsgs"] for r in n["rules"]) else "Healthy"}},
                {"displayName": "Azure SQL Database should have firewall rules that don't allow all IPs", "name": "sql-fw-all",
                 "status": {"code": "Unhealthy" if any(r["endIpAddress"] == "255.255.255.255" for s_ in W["sql"] for r in s_["firewall"]) else "Healthy"}},
                {"displayName": "Key Vault secrets should have an expiration date", "name": "kv-expiration",
                 "status": {"code": "Unhealthy" if any(not s_["expires"] for kv in W["keyvaults"] for s_ in kv["secrets"]) else "Healthy"}}]
        return _azo(o, data, [("Name", "displayName"), ("Status", "status.code")])
    raise Fail(f"ERROR: 'security {sub} {act or ''}' is misspelled or not recognized by the system.\n(simulador) soportado: security assessment list, security sub-assessment list")


def _az_configure(sess, pos, o, W):
    return Result("", "(simulador) az configure: usa --defaults group=<rg> (no persistente en el simulador)", 0)


# ====================================================================================================
# Ampliación de gcloud (y gsutil): compute (VMs, VPC, subredes, rutas, firewall, Cloud Router/NAT, HA VPN,
# Interconnect, direcciones, forwarding rules), container (node-pools, upgrade/update de clústeres), iam
# (service accounts, roles, Workload Identity Federation), storage, sql, kms, secrets, logging, monitoring,
# projects y billing. Estado en el documento gcp.world (creado perezosamente).
# ====================================================================================================
GC_WORLD_REV = 1
GC_BOOLS = {"quiet", "master", "enable-autoscaling", "no-enable-autoscaling", "internal-ip", "no-launch-browser", "include-tags", "enabled", "available",
            "enable-master-authorized-networks", "no-enable-master-authorized-networks", "enable-shielded-nodes", "spot", "preemptible", "recursive",
            "no-user-output-enabled", "async", "enable-private-nodes", "enable-private-endpoint", "enable-network-policy", "no-enable-network-policy",
            "uniform-bucket-level-access", "no-uniform-bucket-level-access", "storage-auto-increase", "no-storage-auto-increase", "versioning",
            "no-versioning", "public-access-prevention", "no-public-access-prevention", "include-all", "show-config", "enable-autorepair",
            "enable-autoupgrade", "no-enable-autoupgrade", "all", "long", "l", "r", "R", "dry-run", "deletion-protection", "no-deletion-protection",
            "enable-image-streaming", "disabled", "unmask", "skip-dependency-check", "skip-final-snapshot", "no-backup", "enable-bin-auth",
            "enable-workload-identity", "billing-enabled"}
GC_LIST = set()
GKE_VERSIONS = ["1.28.14-gke.1012000", "1.29.6-gke.1038000", "1.29.8-gke.1211000", "1.30.4-gke.1348000", "1.30.5-gke.1014001", "1.31.1-gke.1678000"]
GC_ENVS = ("dev", "pre", "prod")
SEV = {"DEFAULT": 0, "DEBUG": 100, "INFO": 200, "NOTICE": 300, "WARNING": 400, "ERROR": 500, "CRITICAL": 600, "ALERT": 700, "EMERGENCY": 800}


def _gc_parse(args):
    pos, o = [], {}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-q":
            o["quiet"] = True
        elif a.startswith("--") and len(a) > 2:
            name, eq, val = a[2:].partition("=")
            if eq:
                o[name] = val
            elif name in GC_BOOLS:
                o[name] = True
            elif i + 1 < len(args):
                o[name] = args[i + 1]
                i += 1
            else:
                raise Fail(f"ERROR: (gcloud) argument --{name}: expected one argument")
        else:
            pos.append(a)
        i += 1
    return pos, o


def _gpath(d, path):
    path = path.strip()
    fn = None
    m = _re.fullmatch(r"(.+?)\.(basename|len|date|join|size)\((.*?)\)", path)
    if m:
        path, fn = m.group(1), m.group(2)
    cur = d
    for part in _re.findall(r"[^.\[\]]+|\[\d+\]", path):
        if part.startswith("["):
            idx = int(part[1:-1])
            cur = cur[idx] if isinstance(cur, list) and idx < len(cur) else None
        elif isinstance(cur, list):
            cur = [x.get(part) if isinstance(x, dict) else None for x in cur]
        elif isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    if fn == "basename":
        cur = [str(x).rsplit("/", 1)[-1] for x in cur] if isinstance(cur, list) else (str(cur).rsplit("/", 1)[-1] if cur is not None else None)
    elif fn == "len":
        cur = len(cur or [])
    elif fn == "date":
        cur = str(cur)[:10] if cur else cur
    return cur


def _gflatten(r, keys):
    """--flatten=a.b: un registro por cada elemento de la lista en esa ruta (anidable)."""
    if not keys or not isinstance(r, dict):
        return [r]
    k, rest = keys[0], keys[1:]
    v = r.get(k)
    if isinstance(v, list):
        return [x for item in (v or [None]) for x in ([dict(r, **{k: y}) for y in _gflatten(item, rest)] if isinstance(item, dict) else [dict(r, **{k: item})])]
    if isinstance(v, dict):
        return [dict(r, **{k: y}) for y in _gflatten(v, rest)]
    return [r]


def _gstr(v, sep=";"):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, list):
        return sep.join(_gstr(x) for x in v)
    if isinstance(v, dict):
        return ",".join(f"{k}={_gstr(x)}" for k, x in v.items())
    return str(v)


def _gcmp(actual, op, want):
    vals = actual if isinstance(actual, list) else [actual]
    for v in vals:
        if v is None:
            continue
        sv = str(v)
        w = want
        if isinstance(v, bool):
            sv = str(v).lower()
            w = w.lower()
        if op in ("=", ":"):
            if w.endswith("*"):
                if sv.lower().startswith(w[:-1].lower()):
                    return True
            elif op == "=" and sv.lower() == w.lower():
                return True
            elif op == ":" and (w.lower() in sv.lower()):
                return True
        elif op == "!=":
            if sv.lower() == w.lower():
                return False
        elif op == "~":
            if _re.search(w, sv):
                return True
        elif op == "!~":
            if _re.search(w, sv):
                return False
        else:
            a, b = sv, w
            if sv.upper() in SEV and w.upper() in SEV:
                a, b = SEV[sv.upper()], SEV[w.upper()]
            else:
                try:
                    a, b = float(sv), float(w)
                except ValueError:
                    pass
            if {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]:
                return True
    return op in ("!=", "!~")


def _gfilter(expr):
    toks = _re.findall(r'"[^"]*"|\(|\)|[^\s()]+', expr or "")
    clauses = [[]]   # OR de ANDs
    neg = False
    for t in toks:
        if t in ("(", ")"):
            continue
        if t == "AND":
            continue
        if t == "OR":
            clauses.append([])
            continue
        if t == "NOT":
            neg = True
            continue
        if t.startswith("-") and len(t) > 1:
            neg, t = True, t[1:]
        m = _re.fullmatch(r'([\w.\-/]+)\s*(!=|>=|<=|!~|=|:|~|<|>)\s*"?(.*?)"?', t)
        if not m:
            # término libre: busca en todo el objeto
            word = t.strip('"').lower()
            clauses[-1].append((lambda w, n: (lambda r: (w in json.dumps(r, ensure_ascii=False).lower()) != n))(word, neg))
        else:
            k, op, v = m.groups()
            clauses[-1].append((lambda k, op, v, n: (lambda r: _gcmp(_gpath(r, k), op, v) != n))(k, op, v, neg))
        neg = False
    return lambda r: any(all(f(r) for f in cl) for cl in clauses if cl) if any(clauses) else True


def _gf(o, data, cols, kind=None):
    """--format / --filter / --sort-by / --limit / --flatten al estilo de gcloud."""
    if o.get("flatten"):
        out = []
        for r in (data if isinstance(data, list) else [data]):
            out.extend(_gflatten(r, o["flatten"].replace("[]", "").split(".")))
        data = out
    if isinstance(data, list):
        if o.get("filter"):
            data = [r for r in data if _gfilter(o["filter"])(r)]
        if o.get("sort-by"):
            key = o["sort-by"]
            rev = key.startswith("~")
            data = sorted(data, key=lambda r: _gstr(_gpath(r, key.lstrip("~"))), reverse=rev)
        if o.get("limit"):
            data = data[:int(o["limit"])]
    fmt = (o.get("format") or "").strip()
    if fmt.startswith("json"):
        return json.dumps(data, indent=2, ensure_ascii=False)
    if fmt.startswith("yaml") or (not fmt and not cols):
        import yaml
        if isinstance(data, list):
            return "\n---\n".join(yaml.safe_dump(d, sort_keys=True, allow_unicode=True).rstrip() for d in data)
        return yaml.safe_dump(data, sort_keys=True, allow_unicode=True).rstrip()
    rows = data if isinstance(data, list) else [data]
    m = _re.fullmatch(r"(value|table|csv|list|get)(\[[^\]]*\])?\((.*)\)", fmt, _re.S) if fmt else None
    if fmt and not m and fmt not in ("table", "value", "csv"):
        raise Fail(f"ERROR: (gcloud) Unknown format name [{fmt.split('(')[0]}]. (simulador: json, yaml, value(...), table(...), csv(...))")
    if m:
        kindf, attrs, fields = m.group(1), m.group(2) or "", m.group(3)
        specs = []
        for f in _re.split(r",(?![^()]*\))", fields):
            f = f.strip()
            if not f:
                continue
            path, _, lab = f.partition(":")
            label = _re.search(r"label=([^:]+)", lab)
            bare = _re.sub(r"\.(basename|len|date|join|size)\(.*?\)$", "", path)
            specs.append((label.group(1) if label else _re.sub(r"(?<!^)(?=[A-Z])", "_", bare.split(".")[-1].split("[")[0]).upper(), path))
        sep = ";"
        msep = _re.search(r"separator=(.)", attrs)
        if kindf in ("value", "get"):
            fsep = msep.group(1) if msep else "\t"
            return "\n".join(fsep.join(_gstr(_gpath(r, p)) for _, p in specs) for r in rows)
        if kindf == "csv":
            out = [] if "no-heading" in attrs else [",".join(h.lower() for h, _ in specs)]
            out += [",".join(_gstr(_gpath(r, p), sep) for _, p in specs) for r in rows]
            return "\n".join(out)
        if kindf == "list":
            return "\n".join(" - " + _gstr(_gpath(r, specs[0][1])) for r in rows)
        hdr = [h for h, _ in specs]
        return "" if not rows else table(hdr, [[_gstr(_gpath(r, p)) for _, p in specs] for r in rows]) if "no-heading" not in attrs else \
            "\n".join("  ".join(_gstr(_gpath(r, p)) for _, p in specs) for r in rows)
    if fmt == "value":
        return "\n".join(_gstr(r) for r in rows)
    if not rows:
        return Result("", "Listed 0 items.", 0)
    return table([h for h, _ in cols], [[_gstr(g(r) if callable(g) else _gpath(r, g)) for _, g in cols] for r in rows])


def _gc_deny(sess, cmd, perm, resource, env):
    if sess.role == "viewer" or (sess.role == "developer" and env == "prod"):
        raise Fail(f"ERROR: ({cmd}) PERMISSION_DENIED: Permission '{perm}' denied on resource '{resource}' (or it may not exist).\n"
                   f"(rol {sess.role}: {'sólo lectura' if sess.role == 'viewer' else 'prod es de sólo lectura para developers'})")


def _gc_world(sess):
    W = sess.store.get("gcp.world", "world")
    if W and W.get("rev") == GC_WORLD_REV:
        return W
    W = _gc_seed()
    sess.store.put("gcp.world", "world", W)
    return W


def _gc_save(sess, W):
    sess.store.put("gcp.world", "world", W)


def _pnum(env):
    return {"dev": 100000, "pre": 100001, "prod": 100002}[env] * 1000 + 417


def _gc_seed():
    W = {"rev": GC_WORLD_REV, "p": {}}
    for i, e in enumerate(GC_ENVS):
        pj = f"tienda-{e}"
        num = _pnum(e)
        net = f"vpc-tienda-{e}"
        o8 = 8 + i * 8
        P = {}
        P["instances"] = [{"name": f"bastion-{e}", "zone": "europe-west1-b", "machineType": "e2-small", "status": "RUNNING", "networkIP": f"10.{o8}.0.10",
                           "natIP": "34.140.22.%d" % (10 + i) if e == "prod" else None, "tags": ["bastion", "ssh"], "network": net,
                           "serviceAccount": f"{num}-compute@developer.gserviceaccount.com", "shieldedVm": e != "dev", "labels": {"env": e, "role": "bastion"}}]
        if e == "prod":
            P["instances"].append({"name": "legacy-ftp", "zone": "europe-west1-c", "machineType": "n1-standard-1", "status": "TERMINATED", "networkIP": "10.24.0.30",
                                   "natIP": None, "tags": ["ftp"], "network": net, "serviceAccount": f"{num}-compute@developer.gserviceaccount.com", "shieldedVm": False,
                                   "labels": {"env": e, "owner": "unknown"}})
        P["networks"] = [{"name": net, "subnetMode": "CUSTOM", "routingMode": "GLOBAL" if e == "prod" else "REGIONAL", "mtu": 1460, "autoCreateSubnetworks": False}]
        if e == "dev":
            P["networks"].append({"name": "default", "subnetMode": "AUTO", "routingMode": "REGIONAL", "mtu": 1460, "autoCreateSubnetworks": True})
        P["subnets"] = [{"name": f"gke-{e}-ew1", "region": "europe-west1", "network": net, "ipCidrRange": f"10.{o8}.0.0/20", "privateIpGoogleAccess": e != "dev",
                         "secondaryIpRanges": [{"rangeName": "pods", "ipCidrRange": f"10.{o8 + 1}.0.0/17"}, {"rangeName": "services", "ipCidrRange": f"10.{o8 + 2}.0.0/22"}],
                         "purpose": "PRIVATE", "logConfig": {"enable": e == "prod"}},
                        {"name": f"proxy-only-{e}-ew1", "region": "europe-west1", "network": net, "ipCidrRange": f"10.{o8 + 3}.0.0/23", "privateIpGoogleAccess": False,
                         "secondaryIpRanges": [], "purpose": "REGIONAL_MANAGED_PROXY", "role": "ACTIVE"}]
        P["routes"] = [{"name": f"default-route-{sha(pj + 'r0', 16)}", "network": net, "destRange": "0.0.0.0/0", "nextHopGateway": "default-internet-gateway", "priority": 1000},
                       {"name": f"default-route-{sha(pj + 'r1', 16)}", "network": net, "destRange": f"10.{o8}.0.0/20", "nextHopNetwork": net, "priority": 0}]
        if e == "prod":
            P["routes"].append({"name": "peering-route-sql", "network": net, "destRange": "10.200.0.0/24", "nextHopPeering": "servicenetworking-googleapis-com", "priority": 0})
        fw = [{"name": f"{net}-allow-internal", "network": net, "direction": "INGRESS", "priority": 1000, "sourceRanges": [f"10.{o8}.0.0/14"],
               "allowed": [{"IPProtocol": "all"}], "disabled": False, "targetTags": []},
              {"name": f"{net}-allow-health-checks", "network": net, "direction": "INGRESS", "priority": 1000, "sourceRanges": ["35.191.0.0/16", "130.211.0.0/22"],
               "allowed": [{"IPProtocol": "tcp"}], "disabled": False, "targetTags": ["gke-node"]},
              {"name": f"{net}-allow-ssh-iap", "network": net, "direction": "INGRESS", "priority": 1000, "sourceRanges": ["35.235.240.0/20"],
               "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}], "disabled": False, "targetTags": ["ssh"]}]
        if e == "prod":
            fw.append({"name": "allow-ssh-all", "network": net, "direction": "INGRESS", "priority": 900, "sourceRanges": ["0.0.0.0/0"],
                       "allowed": [{"IPProtocol": "tcp", "ports": ["22"]}], "disabled": False, "targetTags": ["bastion"], "description": "temporal - incidencia 2024-03"})
        if e == "dev":
            fw.append({"name": "default-allow-rdp", "network": "default", "direction": "INGRESS", "priority": 65534, "sourceRanges": ["0.0.0.0/0"],
                       "allowed": [{"IPProtocol": "tcp", "ports": ["3389"]}], "disabled": False, "targetTags": []})
        P["firewalls"] = fw
        nat_ips = [f"35.205.{40 + i}.{n}" for n in (11, 12)]
        P["routers"] = [{"name": f"cr-{e}-ew1", "region": "europe-west1", "network": net, "bgp": {"asn": 64514 + i, "advertiseMode": "DEFAULT"},
                         "nats": [{"name": f"nat-{e}-ew1", "natIpAllocateOption": "MANUAL_ONLY", "natIps": [f"nat-ip-{e}-{n}" for n in (1, 2)],
                                   "sourceSubnetworkIpRangesToNat": "ALL_SUBNETWORKS_ALL_IP_RANGES", "minPortsPerVm": 64, "enableDynamicPortAllocation": False,
                                   "logConfig": {"enable": e == "prod", "filter": "ERRORS_ONLY"}}],
                         "bgpPeers": []}]
        P["addresses"] = [{"name": f"nat-ip-{e}-{n}", "region": "europe-west1", "address": nat_ips[n - 1], "addressType": "EXTERNAL", "status": "IN_USE",
                           "users": [f"routers/cr-{e}-ew1"]} for n in (1, 2)] + \
            [{"name": f"tienda-{e}-ingress-ip", "region": None, "address": f"34.120.{30 + i}.7", "addressType": "EXTERNAL", "status": "IN_USE",
              "users": [f"global/forwardingRules/k8s2-fr-{sha(e, 8)}-tienda-web-ingress"]}]
        if e == "prod":
            P["addresses"].append({"name": "old-lb-ip", "region": "europe-west1", "address": "35.205.99.4", "addressType": "EXTERNAL", "status": "RESERVED", "users": []})
        P["forwardingrules"] = [{"name": f"k8s2-fr-{sha(e, 8)}-tienda-web-ingress", "region": None, "IPAddress": f"34.120.{30 + i}.7", "IPProtocol": "TCP", "portRange": "443-443",
                                 "loadBalancingScheme": "EXTERNAL_MANAGED", "target": f"targetHttpsProxies/k8s2-ts-{sha(e, 8)}-tienda-web-ingress"}]
        P["sslcerts"] = [{"name": f"tienda-{e}-managed-cert", "type": "MANAGED", "managed": {"status": "ACTIVE", "domains": [f"{'' if e == 'prod' else e + '.'}tienda.example.com"]},
                          "expireTime": ago_iso(-86400 * 70)}]
        P["vpngateways"], P["tunnels"], P["interconnects"], P["attachments"] = [], [], [], []
        if e == "prod":
            P["vpngateways"] = [{"name": "havpn-ew1", "region": "europe-west1", "network": net, "vpnInterfaces": [{"id": 0, "ipAddress": "35.242.51.10"}, {"id": 1, "ipAddress": "35.220.51.11"}]}]
            P["externalgws"] = [{"name": "onprem-madrid", "redundancyType": "TWO_IPS_REDUNDANCY", "interfaces": [{"id": 0, "ipAddress": "81.44.12.1"}, {"id": 1, "ipAddress": "81.44.12.2"}]},
                                {"name": "aws-tgw", "redundancyType": "FOUR_IPS_REDUNDANCY", "interfaces": [{"id": k, "ipAddress": f"52.18.44.{21 + k}"} for k in range(4)]}]
            P["tunnels"] = [
                {"name": "tun-onprem-0", "region": "europe-west1", "peerIp": "81.44.12.1", "status": "ESTABLISHED", "detailedStatus": "Tunnel is up and running.", "ikeVersion": 2,
                 "vpnGateway": "havpn-ew1", "vpnGatewayInterface": 0, "router": "cr-prod-ew1"},
                {"name": "tun-onprem-1", "region": "europe-west1", "peerIp": "81.44.12.2", "status": "NO_INCOMING_PACKETS", "detailedStatus": "No incoming packets from peer.",
                 "ikeVersion": 2, "vpnGateway": "havpn-ew1", "vpnGatewayInterface": 1, "router": "cr-prod-ew1"},
                {"name": "tun-aws-0", "region": "europe-west1", "peerIp": "52.18.44.21", "status": "ESTABLISHED", "detailedStatus": "Tunnel is up and running.", "ikeVersion": 2,
                 "vpnGateway": "havpn-ew1", "vpnGatewayInterface": 0, "router": "cr-prod-ew1"},
                {"name": "tun-aws-1", "region": "europe-west1", "peerIp": "52.18.44.22", "status": "ESTABLISHED", "detailedStatus": "Tunnel is up and running.", "ikeVersion": 2,
                 "vpnGateway": "havpn-ew1", "vpnGatewayInterface": 1, "router": "cr-prod-ew1"}]
            P["routers"][0]["bgpPeers"] = [
                {"name": "bgp-onprem-0", "interfaceName": "if-tun-onprem-0", "peerIpAddress": "169.254.10.2", "ipAddress": "169.254.10.1", "peerAsn": 65010, "status": "UP", "learned": ["192.168.0.0/16"]},
                {"name": "bgp-onprem-1", "interfaceName": "if-tun-onprem-1", "peerIpAddress": "169.254.11.2", "ipAddress": "169.254.11.1", "peerAsn": 65010, "status": "DOWN", "learned": []},
                {"name": "bgp-aws-0", "interfaceName": "if-tun-aws-0", "peerIpAddress": "169.254.20.2", "ipAddress": "169.254.20.1", "peerAsn": 64512, "status": "UP",
                 "learned": ["10.20.0.0/16", "10.21.0.0/16"]},
                {"name": "bgp-aws-1", "interfaceName": "if-tun-aws-1", "peerIpAddress": "169.254.21.2", "ipAddress": "169.254.21.1", "peerAsn": 64512, "status": "UP",
                 "learned": ["10.20.0.0/16", "10.21.0.0/16"]},
                {"name": "bgp-ic-mad-1", "interfaceName": "if-ia-mad-1", "peerIpAddress": "169.254.30.2", "ipAddress": "169.254.30.1", "peerAsn": 65010, "status": "UP",
                 "learned": ["192.168.0.0/16", "172.16.0.0/12"]}]
            P["interconnects"] = [{"name": "ic-tienda-mad-1", "interconnectType": "DEDICATED", "linkType": "LINK_TYPE_ETHERNET_10G_LR", "requestedLinkCount": 1,
                                   "location": "mad-zone1-2121", "operationalStatus": "OS_ACTIVE", "state": "ACTIVE", "provisionedLinkCount": 1, "adminEnabled": True,
                                   "circuitInfos": [{"googleCircuitId": "GCP-MAD-" + sha("c1", 6).upper(), "customerDemarcId": "PANEL-4/PORT-12"}]},
                                  {"name": "ic-tienda-mad-2", "interconnectType": "DEDICATED", "linkType": "LINK_TYPE_ETHERNET_10G_LR", "requestedLinkCount": 1,
                                   "location": "mad-zone2-2121", "operationalStatus": "OS_UNPROVISIONED", "state": "UNPROVISIONED", "provisionedLinkCount": 0, "adminEnabled": True,
                                   "circuitInfos": []}]
            P["attachments"] = [{"name": "ia-mad-1", "region": "europe-west1", "interconnect": "ic-tienda-mad-1", "router": "cr-prod-ew1", "vlanTag8021q": 101, "state": "ACTIVE",
                                 "operationalStatus": "OS_ACTIVE", "cloudRouterIpAddress": "169.254.30.1/29", "customerRouterIpAddress": "169.254.30.2/29", "bandwidth": "BPS_10G",
                                 "type": "DEDICATED"},
                                {"name": "ia-mad-2", "region": "europe-west1", "interconnect": "ic-tienda-mad-2", "router": "cr-prod-ew1", "vlanTag8021q": 102, "state": "UNPROVISIONED",
                                 "operationalStatus": "OS_UNPROVISIONED", "cloudRouterIpAddress": "169.254.31.1/29", "customerRouterIpAddress": "169.254.31.2/29",
                                 "bandwidth": "BPS_10G", "type": "DEDICATED"}]
        # IAM
        sas = [("gke-nodes", "Nodos de GKE"), ("external-dns", "external-dns (Workload Identity)"), ("cloudsql-proxy", "Cloud SQL Auth Proxy"),
               ("github-deploy", "Despliegues desde GitHub Actions"), ("terraform", "Terraform")]
        if e == "prod":
            sas.append(("apigee-synchronizer", "Apigee hybrid synchronizer"))
        P["sas"] = []
        for n, dn in sas:
            keys = [{"name": sha(pj + n + "sys", 40), "keyType": "SYSTEM_MANAGED", "validAfterTime": ago_iso(86400 * 10), "validBeforeTime": ago_iso(-86400 * 700)}]
            if n == "apigee-synchronizer":
                keys.append({"name": sha(pj + n + "u1", 40), "keyType": "USER_MANAGED", "validAfterTime": ago_iso(86400 * 412), "validBeforeTime": "9999-12-31T23:59:59Z"})
            if n == "terraform":
                keys.append({"name": sha(pj + n + "u1", 40), "keyType": "USER_MANAGED", "validAfterTime": ago_iso(86400 * 190), "validBeforeTime": "9999-12-31T23:59:59Z"})
            P["sas"].append({"email": f"{n}@{pj}.iam.gserviceaccount.com", "displayName": dn, "disabled": False, "uniqueId": str(int(sha(pj + n, 10), 16) % 10 ** 21),
                             "keys": keys, "policy": []})
        wi = f"{pj}.svc.id.goog"
        for sa in P["sas"]:
            n = sa["email"].split("@")[0]
            if n == "external-dns":
                sa["policy"] = [{"role": "roles/iam.workloadIdentityUser", "members": [f"serviceAccount:{wi}[external-dns/external-dns]"]}]
            if n == "cloudsql-proxy" and e != "pre":
                sa["policy"] = [{"role": "roles/iam.workloadIdentityUser", "members": [f"serviceAccount:{wi}[backend/php-api]"]}]
            if n == "github-deploy" and e != "dev":
                sa["policy"] = [{"role": "roles/iam.workloadIdentityUser", "members": [f"principalSet://iam.googleapis.com/projects/{num}/locations/global/workloadIdentityPools/github-pool/attribute.repository/tienda/infra"]}]
        P["iam"] = [{"role": "roles/owner", "members": ["group:platform-admins@tienda.example.com", f"serviceAccount:terraform@{pj}.iam.gserviceaccount.com"]},
                    {"role": "roles/container.admin", "members": ["group:platform-team@tienda.example.com"]},
                    {"role": "roles/container.developer", "members": ["group:developers@tienda.example.com"] if e != "prod" else []},
                    {"role": "roles/viewer", "members": ["group:developers@tienda.example.com", "group:auditors@tienda.example.com"]},
                    {"role": "roles/editor", "members": [f"serviceAccount:{num}-compute@developer.gserviceaccount.com", f"serviceAccount:{num}@cloudservices.gserviceaccount.com"]},
                    {"role": "roles/cloudsql.client", "members": [f"serviceAccount:cloudsql-proxy@{pj}.iam.gserviceaccount.com"]},
                    {"role": "roles/dns.admin", "members": [f"serviceAccount:external-dns@{pj}.iam.gserviceaccount.com"]},
                    {"role": "roles/container.nodeServiceAccount", "members": [f"serviceAccount:gke-nodes@{pj}.iam.gserviceaccount.com"]}]
        P["iam"] = [b for b in P["iam"] if b["members"]]
        P["wipools"] = [] if e == "dev" else [{"name": f"projects/{num}/locations/global/workloadIdentityPools/github-pool", "displayName": "GitHub Actions", "state": "ACTIVE",
                                               "disabled": False, "providers": [{"name": f"projects/{num}/locations/global/workloadIdentityPools/github-pool/providers/github",
                                                                                 "displayName": "GitHub OIDC", "state": "ACTIVE", "oidc": {"issuerUri": "https://token.actions.githubusercontent.com"},
                                                                                 "attributeMapping": {"google.subject": "assertion.sub", "attribute.repository": "assertion.repository",
                                                                                                      "attribute.repository_owner": "assertion.repository_owner"},
                                                                                 "attributeCondition": "assertion.repository_owner=='tienda'" if e == "prod" else None}]}]
        # Storage
        P["buckets"] = [{"name": f"tienda-{e}-assets", "location": "EU", "storageClass": "STANDARD", "uniformBucketLevelAccess": True, "versioning": False,
                         "publicAccessPrevention": "inherited", "iam": [{"role": "roles/storage.objectViewer", "members": ["allUsers"]}],
                         "objects": {"img/logo.png": 48211, "css/app.css": 22011, "js/app.js": 181022}},
                        {"name": f"tienda-{e}-backups", "location": "EUROPE-WEST1", "storageClass": "NEARLINE", "uniformBucketLevelAccess": e != "pre", "versioning": e == "prod",
                         "publicAccessPrevention": "enforced" if e == "prod" else "inherited",
                         "iam": [{"role": "roles/storage.objectViewer", "members": ["allUsers"]}] if e == "pre" else [],
                         "objects": {f"pg/tienda-{e}-2026-12-1{d}.sql.gz": 41_000_000 + d * 1000 for d in range(4, 7)}}]
        if e == "prod":
            P["buckets"].append({"name": "tienda-tfstate", "location": "EU", "storageClass": "STANDARD", "uniformBucketLevelAccess": True, "versioning": True,
                                 "publicAccessPrevention": "enforced", "iam": [], "objects": {"gcp/prod/default.tfstate": 402_113, "gcp/pre/default.tfstate": 311_002}})
        # Cloud SQL
        P["sql"] = [{"name": f"tienda-{e}-pg", "databaseVersion": "POSTGRES_15", "region": "europe-west1", "gceZone": "europe-west1-b", "state": "RUNNABLE",
                     "settings": {"tier": {"dev": "db-f1-micro", "pre": "db-custom-1-3840", "prod": "db-custom-4-15360"}[e], "availabilityType": "REGIONAL" if e == "prod" else "ZONAL",
                                  "dataDiskSizeGb": {"dev": "10", "pre": "50", "prod": "100"}[e], "storageAutoResize": e != "prod",
                                  "backupConfiguration": {"enabled": e != "dev", "pointInTimeRecoveryEnabled": e == "prod", "startTime": "02:00",
                                                          "backupRetentionSettings": {"retainedBackups": 7}},
                                  "ipConfiguration": {"ipv4Enabled": e == "dev", "privateNetwork": f"projects/{pj}/global/networks/{net}", "requireSsl": e == "prod",
                                                      "authorizedNetworks": [{"name": "anywhere", "value": "0.0.0.0/0"}] if e == "dev" else []},
                                  "deletionProtectionEnabled": e == "prod"},
                     "ipAddresses": [{"type": "PRIVATE", "ipAddress": f"10.200.{i}.3"}] + ([{"type": "PRIMARY", "ipAddress": "34.76.12.90"}] if e == "dev" else []),
                     "x-used-gb": {"dev": 2.1, "pre": 19.5, "prod": 92.4}[e], "databases": ["postgres", "tienda", "keycloak"],
                     "users": ["postgres", "tienda_app", "keycloak"], "connectionName": f"{pj}:europe-west1:tienda-{e}-pg"}]
        P["sqlbackups"] = [] if e == "dev" else [{"id": str(1734300000000 + k * 86400000 + i), "instance": f"tienda-{e}-pg", "type": "AUTOMATED", "status": "SUCCESSFUL",
                                                  "windowStartTime": ago_iso(86400 * (k + 1))} for k in range(7)]
        # KMS
        P["keyrings"] = [{"name": f"projects/{pj}/locations/europe-west1/keyRings/tienda-{e}", "createTime": ago_iso(86400 * 400),
                          "keys": [{"name": "sops", "purpose": "ENCRYPT_DECRYPT", "rotationPeriod": "7776000s", "nextRotationTime": ago_iso(-86400 * 20),
                                    "primary": {"name": "1", "state": "ENABLED", "algorithm": "GOOGLE_SYMMETRIC_ENCRYPTION"}, "versions": ["1"]},
                                   {"name": "cloudsql-cmek", "purpose": "ENCRYPT_DECRYPT", "rotationPeriod": None, "nextRotationTime": None,
                                    "primary": {"name": "1", "state": "ENABLED", "algorithm": "GOOGLE_SYMMETRIC_ENCRYPTION"}, "versions": ["1"]}]}]
        # Secret Manager
        sm = [("tienda-db-password", 3), ("stripe-api-key", 1), ("keycloak-admin", 2)]
        if e == "prod":
            sm.append(("apigee-sync-sa-key", 1))
        P["secrets"] = [{"name": f"projects/{num}/secrets/{n}", "short": n, "createTime": ago_iso(86400 * 300), "replication": {"automatic": {}},
                         "labels": {"env": e}, "versions": [{"v": str(k + 1), "state": "ENABLED" if k == nv - 1 else "DISABLED" if k == nv - 2 else "DESTROYED",
                                                             "createTime": ago_iso(86400 * (100 - k * 30)), "data": f"{n}-{sha(pj + n + str(k), 16)}"} for k in range(nv)]}
                        for n, nv in sm]
        # Monitoring
        P["policies"] = [{"name": f"projects/{pj}/alertPolicies/{int(sha(pj + 'p1', 8), 16)}", "displayName": "GKE container restarts", "enabled": True,
                          "conditions": [{"displayName": "restart_count > 3 en 10 min"}], "notificationChannels": [f"projects/{pj}/notificationChannels/{int(sha(pj + 'c1', 8), 16)}"],
                          "severity": "WARNING"},
                         {"name": f"projects/{pj}/alertPolicies/{int(sha(pj + 'p2', 8), 16)}", "displayName": "Cloud SQL disk utilization > 90%", "enabled": e == "prod",
                          "conditions": [{"displayName": "database/disk/utilization > 0.9"}], "notificationChannels": [] if e == "prod" else [], "severity": "CRITICAL"},
                         {"name": f"projects/{pj}/alertPolicies/{int(sha(pj + 'p3', 8), 16)}", "displayName": "Uptime tienda web", "enabled": True,
                          "conditions": [{"displayName": "uptime check failed"}], "notificationChannels": [f"projects/{pj}/notificationChannels/{int(sha(pj + 'c1', 8), 16)}"],
                          "severity": "CRITICAL"}]
        P["channels"] = [{"name": f"projects/{pj}/notificationChannels/{int(sha(pj + 'c1', 8), 16)}", "displayName": "PagerDuty plataforma", "type": "pagerduty", "enabled": True},
                         {"name": f"projects/{pj}/notificationChannels/{int(sha(pj + 'c2', 8), 16)}", "displayName": "email plataforma", "type": "email", "enabled": True}]
        P["uptime"] = [{"name": f"projects/{pj}/uptimeCheckConfigs/tienda-web-{e}", "displayName": f"tienda web {e}", "period": "60s", "timeout": "10s",
                        "httpCheck": {"path": "/health", "port": 443, "useSsl": True}, "monitoredResource": {"type": "uptime_url", "labels": {"host": f"{'' if e == 'prod' else e + '.'}tienda.example.com"}}}]
        P["services"] = ["container.googleapis.com", "compute.googleapis.com", "iam.googleapis.com", "sqladmin.googleapis.com", "secretmanager.googleapis.com",
                         "cloudkms.googleapis.com", "logging.googleapis.com", "monitoring.googleapis.com", "artifactregistry.googleapis.com", "servicenetworking.googleapis.com"]
        W["p"][pj] = P
    W["billing"] = {"accounts": [{"name": "billingAccounts/01A2B3-C4D5E6-F7A8B9", "displayName": "Tienda - Facturación principal", "open": True, "masterBillingAccount": ""}],
                    "projects": {"tienda-dev": True, "tienda-pre": True, "tienda-prod": True, "tienda-sandbox-old": False},
                    "budgets": [{"name": "billingAccounts/01A2B3-C4D5E6-F7A8B9/budgets/" + _guid("bud1"), "displayName": "tienda-prod mensual",
                                 "amount": {"specifiedAmount": {"currencyCode": "EUR", "units": "6000"}}, "budgetFilter": {"projects": [f"projects/{_pnum('prod')}"]},
                                 "thresholdRules": [{"thresholdPercent": 0.5}, {"thresholdPercent": 0.9}, {"thresholdPercent": 1.0, "spendBasis": "FORECASTED_SPEND"}]},
                                {"name": "billingAccounts/01A2B3-C4D5E6-F7A8B9/budgets/" + _guid("bud2"), "displayName": "nonprod mensual",
                                 "amount": {"specifiedAmount": {"currencyCode": "EUR", "units": "1500"}}, "budgetFilter": {"projects": [f"projects/{_pnum('dev')}", f"projects/{_pnum('pre')}"]},
                                 "thresholdRules": [{"thresholdPercent": 0.8}]}]}
    return W


def _gke_ensure(sess, g):
    changed = False
    env = g["project"].replace("tienda-", "")
    for k, v in (("workloadIdentityConfig", {"workloadPool": f"{g['project']}.svc.id.goog"} if env != "dev" else None),
                 ("masterAuthorizedNetworksConfig", {"enabled": env == "prod", "cidrBlocks": [{"displayName": "oficina", "cidrBlock": "81.44.12.0/24"}] if env == "prod" else []}),
                 ("addonsConfig", {"httpLoadBalancing": {}, "horizontalPodAutoscaling": {}, "gcePersistentDiskCsiDriverConfig": {"enabled": True},
                                   "networkPolicyConfig": {"disabled": env != "prod"}}),
                 ("loggingConfig", {"componentConfig": {"enableComponents": ["SYSTEM_COMPONENTS", "WORKLOADS"]}}),
                 ("privateClusterConfig", {"enablePrivateNodes": True, "enablePrivateEndpoint": False, "masterIpv4CidrBlock": f"172.16.{GC_ENVS.index(env)}.0/28"}),
                 ("network", f"vpc-tienda-{env}"), ("subnetwork", f"gke-{env}-ew1")):
        if k not in g:
            g[k] = v
            changed = True
    for p in g["nodePools"]:
        for k, v in (("version", g["currentNodeVersion"]), ("management", {"autoRepair": True, "autoUpgrade": env != "prod"}), ("locations", ["europe-west1-b", "europe-west1-c", "europe-west1-d"]),
                     ("config", p.get("config") or {}), ("upgradeSettings", {"maxSurge": 1, "maxUnavailable": 0, "strategy": "SURGE"})):
            if k not in p:
                p[k] = v
                changed = True
        p["config"].setdefault("machineType", "e2-standard-4")
        p["config"].setdefault("diskSizeGb", 100)
        if "workloadMetadataConfig" not in p["config"]:
            p["config"]["workloadMetadataConfig"] = {"mode": "GKE_METADATA" if env != "dev" else "GCE_METADATA"}
            changed = True
    if changed:
        sess.store.put("cloud.gke", g["name"], g)
    return g


def _gke_pool_nodes(sess, g, pool):
    from ..seed import node_obj
    cluster = g["name"]
    nodes = [n for n in sess.store.list("Node", "", cluster) if n["metadata"]["labels"].get("cloud.google.com/gke-nodepool", "default-pool") == pool["name"]]
    want = int(pool.get("nodeCount") or 0)
    used = {n["_name"] for n in sess.store.list("Node", "", cluster)}
    grp = sha(cluster + pool["name"], 8)
    i = 0
    created = now_iso()
    while len(nodes) < want:
        name = f"gke-{cluster}-{pool['name']}-{grp}-{sha(cluster + pool['name'] + str(i), 4)}"[:63]
        i += 1
        if name in used:
            continue
        o_ = node_obj(cluster, name, i, created, 16, 4)
        o_["metadata"]["labels"].update({"cloud.google.com/gke-nodepool": pool["name"], "node.kubernetes.io/instance-type": pool["config"].get("machineType", "e2-standard-4"),
                                         **(pool["config"].get("labels") or {})})
        if pool["config"].get("spot"):
            o_["metadata"]["labels"]["cloud.google.com/gke-spot"] = "true"
        if pool["config"].get("taints"):
            o_["spec"]["taints"] = [{"key": t["key"], "value": t.get("value", ""), "effect": t["effect"]} for t in pool["config"]["taints"]]
        o_["status"]["nodeInfo"]["kubeletVersion"] = "v" + pool.get("version", g["currentNodeVersion"])
        sess.store.put("Node", name, o_, "", cluster)
        o_["_name"] = name
        nodes.append(o_)
        used.add(name)
    for n in sorted(nodes, key=lambda x: x["_name"])[want:]:
        for p in sess.store.list("Pod", None, cluster):
            if p["spec"].get("nodeName") == n["_name"]:
                sess.store.delete("Pod", p["_name"], p["_ns"], cluster)
        sess.store.delete("Node", n["_name"], "", cluster)
    for n in sess.store.list("Node", "", cluster):
        if n["metadata"]["labels"].get("cloud.google.com/gke-nodepool", "default-pool") == pool["name"]:
            kv = "v" + pool.get("version", g["currentNodeVersion"])
            if n["status"]["nodeInfo"]["kubeletVersion"] != kv:
                n["status"]["nodeInfo"]["kubeletVersion"] = kv
                sess.store.put("Node", n["_name"], n, "", cluster)
    sess.touch(cluster)


def _gminor(v):
    return int(v.split(".")[1])


def _gc_container(sess, pos, o, W, project):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    env = project.replace("tienda-", "")
    gk_name = f"gke-{env}"
    g = sess.store.get("cloud.gke", gk_name)
    if g:
        _gke_ensure(sess, g)
    if sub == "get-server-config" or (sub == "clusters" and act == "get-server-config"):
        return _gf({**o, "format": o.get("format") or "yaml"}, {"defaultClusterVersion": "1.30.5-gke.1014001", "validMasterVersions": GKE_VERSIONS[::-1],
                                                                 "validNodeVersions": GKE_VERSIONS[::-1],
                                                                 "channels": [{"channel": "REGULAR", "defaultVersion": "1.30.5-gke.1014001", "validVersions": GKE_VERSIONS[2:][::-1]},
                                                                              {"channel": "STABLE", "defaultVersion": "1.29.8-gke.1211000", "validVersions": GKE_VERSIONS[1:4][::-1]}]}, None)
    if sub == "clusters" and act == "resize":
        name = pos[3] if len(pos) > 3 else None
        g = _gke(sess, name)
        if len(g["nodePools"]) == 1:
            return NotImplemented
        _gke_ensure(sess, g)
        pname = o.get("node-pool")
        if not pname:
            raise Fail("ERROR: (gcloud.container.clusters.resize) --node-pool must be specified when the cluster has more than one node pool.")
        pool = next((p for p in g["nodePools"] if p["name"] == pname), None)
        if not pool:
            raise Fail(f"ERROR: (gcloud.container.clusters.resize) No node pool named '{pname}' in {name}.")
        if not str(o.get("num-nodes") or "").isdigit():
            raise Fail("ERROR: (gcloud.container.clusters.resize) argument --num-nodes: Must be specified.")
        sess.can_write(name, "resize", "clusters")
        pool["nodeCount"] = int(o["num-nodes"])
        sess.store.put("cloud.gke", name, g)
        _gke_pool_nodes(sess, g, pool)
        return Result(f"Resizing {name}...done.\nUpdated [https://container.googleapis.com/v1/projects/{project}/locations/{g['location']}/clusters/{name}].\n", "", 0)
    if sub == "clusters" and act in ("upgrade", "update"):
        name = pos[3] if len(pos) > 3 else None
        if not name:
            raise Fail(f"ERROR: (gcloud.container.clusters.{act}) argument NAME: Must be specified.")
        g = _gke(sess, name)
        _gke_ensure(sess, g)
        if g["project"] != project:
            raise Fail(f"ERROR: (gcloud.container.clusters.{act}) ResponseError: code=404, message=Not found: projects/{project}/locations/-/clusters/{name}.")
        loc = o.get("region") or o.get("zone") or o.get("location")
        if not loc:
            raise Fail(f"ERROR: (gcloud.container.clusters.{act}) One of [--location, --zone, --region] must be supplied.")
        if loc != g["location"]:
            raise Fail(f"ERROR: (gcloud.container.clusters.{act}) ResponseError: code=404, message=Not found: projects/{project}/locations/{loc}/clusters/{name}.")
        sess.can_write(name, act, "clusters")
        if act == "upgrade":
            v = o.get("cluster-version")
            if o.get("master"):
                v = v or GKE_VERSIONS[min(len(GKE_VERSIONS) - 1, next(i for i, x in enumerate(GKE_VERSIONS) if x.startswith(".".join(g["currentMasterVersion"].split(".")[:2]))) + 2)]
                if v not in GKE_VERSIONS:
                    raise Fail(f"ERROR: (gcloud.container.clusters.upgrade) ResponseError: code=400, message=Master version \"{v}\" is unsupported.")
                if _gminor(v) - _gminor(g["currentMasterVersion"]) > 1:
                    raise Fail(f"ERROR: (gcloud.container.clusters.upgrade) ResponseError: code=400, message=Master cannot be upgraded to \"{v}\": "
                               f"specified version is more than one minor version above the current version {g['currentMasterVersion']}.")
                if v.split("-")[0] < g["currentMasterVersion"].split("-")[0] and _gminor(v) < _gminor(g["currentMasterVersion"]):
                    raise Fail("ERROR: (gcloud.container.clusters.upgrade) ResponseError: code=400, message=Master downgrade to a lower minor version is not supported.")
                if not o.get("quiet") and sess.interactive:
                    if sess.readline(f"Master of cluster [{name}] will be upgraded from version [{g['currentMasterVersion']}] to version [{v}]. This operation is long-running and "
                                     "will block other operations on the cluster (including delete) until it has run to completion.\n\nDo you want to continue (Y/n)?  ").strip().lower() == "n":
                        return ""
                if k8s.cluster_env(name) == "prod":
                    from .kubectl import confirm_prod
                    confirm_prod(sess, name, f"actualizar el control plane a {v}")
                g["currentMasterVersion"] = v
                c_ = sess.store.get("Cluster", name)
                if c_:
                    c_["version"] = "v" + v
                    sess.store.put("Cluster", name, c_)
                sess.store.put("cloud.gke", name, g)
                sess.store.audit(name, "gcloud.container.clusters.upgrade", name, "master " + v)
                warn = ""
                if k8s.cluster_env(name) == "prod":
                    pre = sess.store.get("cloud.gke", "gke-pre")
                    if pre and _gminor(pre["currentMasterVersion"]) < _gminor(v):
                        warn = f"WARNING: estás actualizando prod a {v} sin haberlo hecho antes en pre ({pre['currentMasterVersion']})."
                return Result("", (warn + "\n" if warn else "") + f"Upgrading {name}...done.\nUpdated [https://container.googleapis.com/v1/projects/{project}/locations/{loc}/clusters/{name}].", 0)
            pname = o.get("node-pool") or "default-pool"
            pool = next((p for p in g["nodePools"] if p["name"] == pname), None)
            if not pool:
                raise Fail(f"ERROR: (gcloud.container.clusters.upgrade) No node pool found matching the name [{pname}].")
            v = v or g["currentMasterVersion"]
            if _gminor(v) > _gminor(g["currentMasterVersion"]) or (v.split("-")[0] > g["currentMasterVersion"].split("-")[0] and _gminor(v) == _gminor(g["currentMasterVersion"])):
                raise Fail(f"ERROR: (gcloud.container.clusters.upgrade) ResponseError: code=400, message=Node version \"{v}\" must not be newer than the master version "
                           f"\"{g['currentMasterVersion']}\". Upgrade the master first (--master).")
            if not o.get("quiet") and sess.interactive:
                if sess.readline(f"All nodes in node pool [{pname}] of cluster [{name}] will be upgraded from version [{pool['version']}] to version [{v}]. This operation is long-running "
                                 "and will block other operations on the cluster (including delete) until it has run to completion.\n\nDo you want to continue (Y/n)?  ").strip().lower() == "n":
                    return ""
            if k8s.cluster_env(name) == "prod":
                from .kubectl import confirm_prod
                confirm_prod(sess, name, f"actualizar el node pool {pname} a {v}")
            pool["version"] = v
            g["currentNodeVersion"] = min((p["version"] for p in g["nodePools"]), key=lambda x: tuple(int(y) for y in _re.findall(r"\d+", x)))
            sess.store.put("cloud.gke", name, g)
            _gke_pool_nodes(sess, g, pool)
            sess.store.audit(name, "gcloud.container.clusters.upgrade", name, f"{pname} {v}")
            return Result("", f"Upgrading {name}... Done with 1 out of 1 nodes (100.0%): 1 succeeded...done.\nUpdated [https://container.googleapis.com/v1/projects/{project}/locations/{loc}/clusters/{name}].", 0)
        # update
        notes = []
        if o.get("enable-autoscaling") or o.get("no-enable-autoscaling"):
            pname = o.get("node-pool")
            if not pname and len(g["nodePools"]) > 1:
                raise Fail("ERROR: (gcloud.container.clusters.update) Please specify --node-pool when using --enable-autoscaling on a multi-pool cluster.")
            pool = next((p for p in g["nodePools"] if p["name"] == (pname or g["nodePools"][0]["name"])), None)
            if not pool:
                raise Fail(f"ERROR: (gcloud.container.clusters.update) No node pool named '{pname}'.")
            if o.get("enable-autoscaling"):
                if not (o.get("min-nodes") and o.get("max-nodes")) and not (o.get("total-min-nodes") and o.get("total-max-nodes")):
                    raise Fail("ERROR: (gcloud.container.clusters.update) Must specify both --max-nodes and --min-nodes")
                mn, mx = int(o.get("min-nodes") or o.get("total-min-nodes")), int(o.get("max-nodes") or o.get("total-max-nodes"))
                if mn > mx:
                    raise Fail("ERROR: (gcloud.container.clusters.update) ResponseError: code=400, message=MinNodeCount must be less than or equal to MaxNodeCount.")
                pool["autoscaling"] = {"enabled": True, "minNodeCount": mn, "maxNodeCount": mx}
                if pool["nodeCount"] < mn or pool["nodeCount"] > mx:
                    pool["nodeCount"] = max(mn, min(mx, pool["nodeCount"]))
                    _gke_pool_nodes(sess, g, pool)
            else:
                pool["autoscaling"] = {"enabled": False}
        if o.get("workload-pool"):
            if o["workload-pool"] != f"{project}.svc.id.goog":
                raise Fail(f"ERROR: (gcloud.container.clusters.update) ResponseError: code=400, message=Workload Identity pool must be \"{project}.svc.id.goog\".")
            g["workloadIdentityConfig"] = {"workloadPool": o["workload-pool"]}
            notes.append("Nota: los node pools existentes siguen con GCE_METADATA; actualízalos con: gcloud container node-pools update <pool> --workload-metadata=GKE_METADATA")
        if o.get("disable-workload-identity"):
            g["workloadIdentityConfig"] = None
        if o.get("enable-master-authorized-networks") or o.get("master-authorized-networks"):
            cidrs = [c_ for c_ in (o.get("master-authorized-networks") or "").split(",") if c_]
            g["masterAuthorizedNetworksConfig"] = {"enabled": True, "cidrBlocks": [{"cidrBlock": c_} for c_ in cidrs]}
            if not cidrs:
                notes.append("WARNING: authorized networks activado sin CIDRs: sólo se podrá acceder al API desde dentro de la VPC.")
        if o.get("no-enable-master-authorized-networks"):
            g["masterAuthorizedNetworksConfig"] = {"enabled": False, "cidrBlocks": []}
            notes.append("WARNING: el API server queda accesible desde cualquier IP (sólo protegido por autenticación).")
        if o.get("release-channel"):
            if o["release-channel"].upper() not in ("RAPID", "REGULAR", "STABLE", "NONE", "EXTENDED"):
                raise Fail(f"ERROR: (gcloud.container.clusters.update) argument --release-channel: Invalid choice: '{o['release-channel']}'.")
            g["releaseChannel"] = {"channel": o["release-channel"].upper()}
        if o.get("update-addons"):
            for kv in o["update-addons"].split(","):
                k_, _, v_ = kv.partition("=")
                key = k_[0].lower() + k_[1:]
                g["addonsConfig"].setdefault(key, {})["disabled"] = v_.upper() == "DISABLED"
        if o.get("logging"):
            g["loggingConfig"] = {"componentConfig": {"enableComponents": [x.strip().upper() + ("_COMPONENTS" if x.strip().upper() == "SYSTEM" else "S" if x.strip().upper() == "WORKLOAD" else "")
                                                                           for x in o["logging"].split(",")]}}
        if o.get("enable-network-policy"):
            g["addonsConfig"]["networkPolicyConfig"] = {"disabled": False}
        sess.store.put("cloud.gke", name, g)
        sess.store.audit(name, "gcloud.container.clusters.update", name, " ".join(sorted(o)))
        return Result("", "\n".join(notes + [f"Updating {name}...done.", f"Updated [https://container.googleapis.com/v1/projects/{project}/locations/{loc}/clusters/{name}]."]), 0)
    if sub == "node-pools":
        cl = o.get("cluster") or sess.state.get("gcloud", {}).get("props", {}).get("container/cluster")
        if not cl:
            raise Fail(f"ERROR: (gcloud.container.node-pools.{act}) Error parsing [cluster].\nThe [cluster] resource is not properly specified.\nFailed to find attribute [cluster].")
        g = _gke(sess, cl)
        _gke_ensure(sess, g)
        name = pos[3] if len(pos) > 3 else None
        if act == "list":
            return _gf(o, g["nodePools"], [("NAME", "name"), ("MACHINE_TYPE", "config.machineType"), ("DISK_SIZE_GB", "config.diskSizeGb"), ("NODE_VERSION", "version")])
        if not name:
            raise Fail(f"ERROR: (gcloud.container.node-pools.{act}) argument NAME: Must be specified.")
        pool = next((p for p in g["nodePools"] if p["name"] == name), None)
        if act == "describe":
            if not pool:
                raise Fail(f"ERROR: (gcloud.container.node-pools.describe) ResponseError: code=404, message=Not found: node pool \"{name}\" not found.")
            return _gf({**o, "format": o.get("format") or "yaml"}, pool, None)
        sess.can_write(cl, act, "nodePools")
        if act == "create":
            if pool:
                raise Fail(f"ERROR: (gcloud.container.node-pools.create) ResponseError: code=409, message=Already exists: projects/{project}/locations/{g['location']}/clusters/{cl}/nodePools/{name}.")
            if not _re.fullmatch(r"[a-z](?:[-a-z0-9]{0,38}[a-z0-9])?", name):
                raise Fail("ERROR: (gcloud.container.node-pools.create) ResponseError: code=400, message=Invalid node pool name.")
            v = o.get("node-version") or g["currentMasterVersion"]
            if _gminor(v) > _gminor(g["currentMasterVersion"]):
                raise Fail(f"ERROR: (gcloud.container.node-pools.create) ResponseError: code=400, message=Node version \"{v}\" must not be newer than the master version.")
            labels = dict(kv.split("=", 1) for kv in (o.get("node-labels") or "").split(",") if "=" in kv)
            taints = []
            for t in [x for x in (o.get("node-taints") or "").split(",") if x]:
                kv, _, eff = t.partition(":")
                k_, _, v_ = kv.partition("=")
                taints.append({"key": k_, "value": v_, "effect": {"NoSchedule": "NO_SCHEDULE", "PreferNoSchedule": "PREFER_NO_SCHEDULE", "NoExecute": "NO_EXECUTE"}.get(eff, eff)})
            n = int(o.get("num-nodes") or 3)
            pool = {"name": name, "nodeCount": n, "initialNodeCount": n, "version": v, "status": "RUNNING",
                    "config": {"machineType": o.get("machine-type") or "e2-standard-4", "diskSizeGb": int(o.get("disk-size") or 100), "labels": labels, "taints": taints,
                               "spot": bool(o.get("spot")), "serviceAccount": o.get("service-account") or f"{_pnum(env)}-compute@developer.gserviceaccount.com",
                               "workloadMetadataConfig": {"mode": o.get("workload-metadata") or ("GKE_METADATA" if g.get("workloadIdentityConfig") else "GCE_METADATA")}},
                    "autoscaling": {"enabled": bool(o.get("enable-autoscaling")), "minNodeCount": int(o.get("min-nodes") or 0), "maxNodeCount": int(o.get("max-nodes") or 0)},
                    "management": {"autoRepair": True, "autoUpgrade": True}, "locations": ["europe-west1-b", "europe-west1-c", "europe-west1-d"],
                    "upgradeSettings": {"maxSurge": 1, "maxUnavailable": 0, "strategy": "SURGE"}}
            g["nodePools"].append(pool)
            sess.store.put("cloud.gke", cl, g)
            _gke_pool_nodes(sess, g, pool)
            sess.store.audit(cl, "gcloud.container.node-pools.create", name, str(n))
            notes = []
            if not o.get("service-account"):
                notes.append("WARNING: el pool usa la cuenta de servicio por defecto de Compute (roles/editor en el proyecto). Usa --service-account con una SA mínima (gke-nodes@...).")
            return Result(table(["NAME", "MACHINE_TYPE", "DISK_SIZE_GB", "NODE_VERSION"], [[name, pool["config"]["machineType"], pool["config"]["diskSizeGb"], v]]),
                          "\n".join(notes + [f"Creating node pool {name}...done.", f"Created [https://container.googleapis.com/v1/projects/{project}/zones/{g['location']}/clusters/{cl}/nodePools/{name}]."]), 0)
        if not pool:
            raise Fail(f"ERROR: (gcloud.container.node-pools.{act}) ResponseError: code=404, message=Not found: node pool \"{name}\" not found.")
        if act == "delete":
            if len(g["nodePools"]) == 1:
                raise Fail("ERROR: (gcloud.container.node-pools.delete) ResponseError: code=400, message=Cannot delete the last node pool of a cluster.")
            if k8s.cluster_env(cl) == "prod":
                from .kubectl import confirm_prod
                confirm_prod(sess, cl, f"borrar el node pool {name}")
            if not o.get("quiet") and sess.interactive:
                if sess.readline(f"The following node pool will be deleted.\n[{name}] in cluster [{cl}] in [{g['location']}]\n\nDo you want to continue (Y/n)?  ").strip().lower() == "n":
                    return ""
            pool["nodeCount"] = 0
            _gke_pool_nodes(sess, g, pool)
            g["nodePools"].remove(pool)
            sess.store.put("cloud.gke", cl, g)
            sess.store.audit(cl, "gcloud.container.node-pools.delete", name, "")
            return Result("", f"Deleting node pool {name}...done.\nDeleted [https://container.googleapis.com/v1/projects/{project}/zones/{g['location']}/clusters/{cl}/nodePools/{name}].", 0)
        if act == "update":
            if not any(o.get(k) for k in ("node-labels", "node-taints", "workload-metadata", "machine-type", "max-surge-upgrade", "max-unavailable-upgrade")):
                return NotImplemented
            if o.get("node-labels") is not None:
                pool["config"]["labels"] = dict(kv.split("=", 1) for kv in o["node-labels"].split(",") if "=" in kv)
            if o.get("workload-metadata"):
                if o["workload-metadata"] == "GKE_METADATA" and not g.get("workloadIdentityConfig"):
                    raise Fail("ERROR: (gcloud.container.node-pools.update) ResponseError: code=400, message=Workload Identity must be enabled on the cluster to use GKE_METADATA.")
                pool["config"]["workloadMetadataConfig"] = {"mode": o["workload-metadata"]}
            if o.get("machine-type"):
                pool["config"]["machineType"] = o["machine-type"]
            if o.get("max-surge-upgrade"):
                pool["upgradeSettings"]["maxSurge"] = int(o["max-surge-upgrade"])
            if o.get("max-unavailable-upgrade"):
                pool["upgradeSettings"]["maxUnavailable"] = int(o["max-unavailable-upgrade"])
            sess.store.put("cloud.gke", cl, g)
            for n in sess.store.list("Node", "", cl):
                if n["metadata"]["labels"].get("cloud.google.com/gke-nodepool", "default-pool") == name:
                    n["metadata"]["labels"].update(pool["config"].get("labels") or {})
                    sess.store.put("Node", n["_name"], n, "", cl)
            sess.touch(cl)
            return Result("", f"Updating node pool {name}... Done.\nUpdated [https://container.googleapis.com/v1/projects/{project}/zones/{g['location']}/clusters/{cl}/nodePools/{name}].", 0)
        if act == "rollback":
            return Result("", f"(simulador) rollback de {name}: no hay una actualización en curso que deshacer.", 0)
    return NotImplemented


def _gc_compute(sess, pos, o, W, project):
    P = W["p"][project]
    env = project.replace("tienda-", "")
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    name = pos[3] if len(pos) > 3 else None
    cmd = f"gcloud.compute.{sub}.{act}"
    base = f"https://www.googleapis.com/compute/v1/projects/{project}"

    def need_name():
        if not name:
            raise Fail(f"ERROR: ({cmd}) argument NAME: Must be specified.")

    def notfound(kind, n, where="global"):
        raise Fail(f"ERROR: ({cmd}) Could not fetch resource:\n - The resource 'projects/{project}/{where}/{kind}/{n}' was not found")
    if sub == "instances":
        insts = [dict(i) for i in P["instances"]]
        g = sess.store.get("cloud.gke", f"gke-{env}")
        if g:
            for k, n in enumerate(sess.store.list("Node", "", g["name"])):
                lab = n["metadata"]["labels"]
                insts.append({"name": n["_name"], "zone": lab.get("topology.kubernetes.io/zone", "europe-west1-b"), "machineType": lab.get("node.kubernetes.io/instance-type"),
                              "status": "RUNNING", "networkIP": n["status"]["addresses"][0]["address"], "natIP": None, "tags": ["gke-node", f"gke-{g['name']}-{sha(g['name'], 8)}-node"],
                              "network": f"vpc-tienda-{env}", "serviceAccount": f"gke-nodes@{project}.iam.gserviceaccount.com", "shieldedVm": True,
                              "labels": {"goog-gke-node": "", "goog-k8s-cluster-name": g["name"]}, "x-node": n["_name"]})
        view = lambda i: {"name": i["name"], "zone": f"{base}/zones/{i['zone']}", "machineType": f"{base}/zones/{i['zone']}/machineTypes/{i['machineType']}", "status": i["status"],  # noqa: E731
                          "networkInterfaces": [{"network": f"{base}/global/networks/{i['network']}", "networkIP": i["networkIP"],
                                                 "accessConfigs": [{"natIP": i["natIP"], "type": "ONE_TO_ONE_NAT"}] if i["natIP"] else []}],
                          "tags": {"items": i["tags"]}, "labels": i["labels"], "serviceAccounts": [{"email": i["serviceAccount"], "scopes": ["https://www.googleapis.com/auth/cloud-platform"]}],
                          "shieldedInstanceConfig": {"enableSecureBoot": i["shieldedVm"], "enableVtpm": i["shieldedVm"]}}
        if act == "list":
            return _gf(o, [view(i) for i in insts], [("NAME", "name"), ("ZONE", "zone.basename()"), ("MACHINE_TYPE", "machineType.basename()"), ("PREEMPTIBLE", lambda r: ""),
                                                      ("INTERNAL_IP", "networkInterfaces[0].networkIP"), ("EXTERNAL_IP", "networkInterfaces[0].accessConfigs[0].natIP"),
                                                      ("STATUS", "status")])
        need_name()
        i = next((i for i in insts if i["name"] == name), None)
        if not i:
            notfound("instances", name, f"zones/{o.get('zone') or 'europe-west1-b'}")
        if o.get("zone") and o["zone"] != i["zone"]:
            notfound("instances", name, f"zones/{o['zone']}")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, view(i), None)
        if act in ("start", "stop", "reset", "delete", "add-tags", "remove-tags"):
            _gc_deny(sess, cmd, f"compute.instances.{act if act not in ('add-tags', 'remove-tags') else 'setTags'}", f"projects/{project}/zones/{i['zone']}/instances/{name}", env)
            if i.get("x-node"):
                if act in ("stop", "delete"):
                    from .kubectl import confirm_prod
                    confirm_prod(sess, f"gke-{env}", f"{act} del nodo {name}")
                    for p in sess.store.list("Pod", None, f"gke-{env}"):
                        if p["spec"].get("nodeName") == name:
                            sess.store.delete("Pod", p["_name"], p["_ns"], f"gke-{env}")
                    sess.store.delete("Node", name, "", f"gke-{env}")
                    g = sess.store.get("cloud.gke", f"gke-{env}")
                    for pool in g["nodePools"]:
                        _gke_pool_nodes(sess, g, pool)   # el MIG recrea la instancia
                    return Result("", f"{'Stopping' if act == 'stop' else 'Deleting'} instance(s) {name}...done.\n(simulador) la VM pertenece al grupo de instancias del node pool: "
                                      "el MIG crea otra para mantener el tamaño. Para quitar nodos, redimensiona el pool.", 0)
                return Result("", f"Updated [{base}/zones/{i['zone']}/instances/{name}].", 0)
            ri = next(x for x in P["instances"] if x["name"] == name)
            if act == "delete":
                P["instances"].remove(ri)
            elif act in ("add-tags", "remove-tags"):
                tags = [t for t in (o.get("tags") or "").split(",") if t]
                ri["tags"] = sorted(set(ri["tags"]) | set(tags)) if act == "add-tags" else [t for t in ri["tags"] if t not in tags]
            else:
                ri["status"] = "TERMINATED" if act == "stop" else "RUNNING"
            _gc_save(sess, W)
            verb = {"start": "Starting", "stop": "Stopping", "reset": "Resetting", "delete": "Deleted", "add-tags": "Updated", "remove-tags": "Updated"}[act]
            return Result("", f"{verb} [{base}/zones/{ri['zone']}/instances/{name}]...done." if act not in ("delete",) else f"Deleted [{base}/zones/{ri['zone']}/instances/{name}].", 0)
    if sub == "networks":
        if act == "list":
            return _gf(o, P["networks"], [("NAME", "name"), ("SUBNET_MODE", "subnetMode"), ("BGP_ROUTING_MODE", "routingMode"), ("IPV4_RANGE", lambda r: ""), ("GATEWAY_IPV4", lambda r: "")])
        if act == "describe":
            need_name()
            n = next((n for n in P["networks"] if n["name"] == name), None) or notfound("networks", name)
            return _gf({**o, "format": o.get("format") or "yaml"}, dict(n, subnetworks=[f"{base}/regions/{s_['region']}/subnetworks/{s_['name']}" for s_ in P["subnets"] if s_["network"] == name]), None)
        if act == "subnets":
            act2 = pos[3] if len(pos) > 3 else "list"
            name = pos[4] if len(pos) > 4 else None
            subs = P["subnets"]
            if act2 == "list":
                if o.get("network"):
                    subs = [s_ for s_ in subs if s_["network"] == o["network"]]
                return _gf(o, subs, [("NAME", "name"), ("REGION", "region"), ("NETWORK", "network"), ("RANGE", "ipCidrRange"), ("STACK_TYPE", lambda r: "IPV4_ONLY"),
                                     ("IPV6_ACCESS_TYPE", lambda r: ""), ("INTERNAL_IPV6_PREFIX", lambda r: ""), ("EXTERNAL_IPV6_PREFIX", lambda r: "")])
            if act2 == "list-usable":
                return _gf(o, subs, [("PROJECT", lambda r: project), ("REGION", "region"), ("NETWORK", "network"), ("SUBNET", "name"), ("RANGE", "ipCidrRange"),
                                     ("SECONDARY_RANGES", lambda r: ";".join(f"{x['rangeName']} {x['ipCidrRange']}" for x in r["secondaryIpRanges"]))])
            s_ = next((s_ for s_ in subs if s_["name"] == name), None)
            if not s_:
                raise Fail(f"ERROR: (gcloud.compute.networks.subnets.{act2}) Could not fetch resource:\n - The resource 'projects/{project}/regions/{o.get('region', 'europe-west1')}/subnetworks/{name}' was not found")
            if act2 == "describe":
                return _gf({**o, "format": o.get("format") or "yaml"}, s_, None)
            if act2 == "update":
                _gc_deny(sess, "gcloud.compute.networks.subnets.update", "compute.subnetworks.update", f"projects/{project}/regions/{s_['region']}/subnetworks/{name}", env)
                if o.get("enable-private-ip-google-access"):
                    s_["privateIpGoogleAccess"] = True
                if o.get("no-enable-private-ip-google-access"):
                    s_["privateIpGoogleAccess"] = False
                if o.get("enable-flow-logs"):
                    s_["logConfig"] = {"enable": True}
                _gc_save(sess, W)
                return Result("", f"Updated [{base}/regions/{s_['region']}/subnetworks/{name}].", 0)
        if act == "peerings" and (pos[3] if len(pos) > 3 else "") == "list":
            data = [{"name": "servicenetworking-googleapis-com", "network": f"vpc-tienda-{env}", "peerNetwork": "servicenetworking", "state": "ACTIVE", "exportCustomRoutes": False,
                     "importCustomRoutes": False}]
            return _gf(o, data, [("NAME", "name"), ("NETWORK", "network"), ("PEER_NETWORK", "peerNetwork"), ("STATE", "state"), ("IMPORT_CUSTOM_ROUTES", "importCustomRoutes")])
    if sub == "routes":
        if act == "list":
            return _gf(o, P["routes"], [("NAME", "name"), ("NETWORK", "network"), ("DEST_RANGE", "destRange"),
                                        ("NEXT_HOP", lambda r: r.get("nextHopGateway") or r.get("nextHopNetwork") or r.get("nextHopPeering") or r.get("nextHopIp", "")), ("PRIORITY", "priority")])
        need_name()
        r = next((r for r in P["routes"] if r["name"] == name), None)
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, r or notfound("routes", name), None)
        _gc_deny(sess, cmd, f"compute.routes.{act}", f"projects/{project}/global/routes/{name}", env)
        if act == "create":
            if r:
                raise Fail(f"ERROR: ({cmd}) Could not fetch resource:\n - The resource 'projects/{project}/global/routes/{name}' already exists")
            r = {"name": name, "network": o.get("network", "default"), "destRange": o.get("destination-range"), "priority": int(o.get("priority") or 1000)}
            for k in ("next-hop-gateway", "next-hop-ip", "next-hop-instance", "next-hop-vpn-tunnel", "next-hop-ilb"):
                if o.get(k):
                    r[{"next-hop-gateway": "nextHopGateway", "next-hop-ip": "nextHopIp", "next-hop-instance": "nextHopInstance", "next-hop-vpn-tunnel": "nextHopVpnTunnel",
                       "next-hop-ilb": "nextHopIlb"}[k]] = o[k]
            if not r["destRange"]:
                raise Fail(f"ERROR: ({cmd}) argument --destination-range: Must be specified.")
            P["routes"].append(r)
        elif act == "delete":
            r or notfound("routes", name)
            P["routes"].remove(r)
        _gc_save(sess, W)
        return Result("", f"{'Created' if act == 'create' else 'Deleted'} [{base}/global/routes/{name}].", 0)
    if sub == "firewall-rules":
        fws = P["firewalls"]
        view = lambda f: dict(f, sourceRanges=f["sourceRanges"])  # noqa: E731
        if act == "list":
            data = [view(f) for f in fws]
            return _gf(o, data, [("NAME", "name"), ("NETWORK", "network"), ("DIRECTION", "direction"), ("PRIORITY", "priority"),
                                 ("ALLOW", lambda r: ",".join(a["IPProtocol"] + (":" + ",".join(a.get("ports", [])) if a.get("ports") else "") for a in r.get("allowed", []))),
                                 ("DENY", lambda r: ",".join(a["IPProtocol"] for a in r.get("denied", []))), ("DISABLED", "disabled")])
        need_name()
        f = next((f for f in fws if f["name"] == name), None)
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, f or notfound("firewalls", name), None)
        _gc_deny(sess, cmd, f"compute.firewalls.{ {'create': 'create', 'delete': 'delete', 'update': 'update'}.get(act, act) }", f"projects/{project}/global/firewalls/{name}", env)
        warn = ""
        if act == "create":
            if f:
                raise Fail(f"ERROR: ({cmd}) Could not fetch resource:\n - The resource 'projects/{project}/global/firewalls/{name}' already exists")
            if not (o.get("allow") or o.get("rules")) and not o.get("action"):
                raise Fail(f"ERROR: ({cmd}) Exactly one of (--action | --allow) must be specified.")
            rules = (o.get("allow") or o.get("rules") or "").split(",")
            spec = []
            for rl in rules:
                proto, _, ports = rl.partition(":")
                spec.append({"IPProtocol": proto, **({"ports": [ports]} if ports else {})})
            key = "denied" if (o.get("action") or "ALLOW").upper() == "DENY" else "allowed"
            f = {"name": name, "network": o.get("network") or "default", "direction": (o.get("direction") or "INGRESS").upper(), "priority": int(o.get("priority") or 1000),
                 "sourceRanges": (o.get("source-ranges") or "0.0.0.0/0").split(","), key: spec, "disabled": False,
                 "targetTags": [t for t in (o.get("target-tags") or "").split(",") if t]}
            if f["network"] not in [n["name"] for n in P["networks"]]:
                raise Fail(f"ERROR: ({cmd}) Could not fetch resource:\n - The resource 'projects/{project}/global/networks/{f['network']}' was not found")
            fws.append(f)
            if "0.0.0.0/0" in f["sourceRanges"] and key == "allowed" and any(p in ("22", "3389") or not a.get("ports") for a in spec for p in (a.get("ports") or ["*"])):
                warn = "WARNING: regla abierta a 0.0.0.0/0 para SSH/RDP/todos los puertos; usa IAP (35.235.240.0/20) o una VPN."
            if not o.get("source-ranges") and f["direction"] == "INGRESS":
                warn = (warn + "\n" if warn else "") + "WARNING: sin --source-ranges, el origen por defecto es 0.0.0.0/0."
        elif act == "update":
            f or notfound("firewalls", name)
            if o.get("source-ranges"):
                f["sourceRanges"] = o["source-ranges"].split(",")
            if o.get("disabled"):
                f["disabled"] = True
            if o.get("no-disabled"):
                f["disabled"] = False
            if o.get("priority"):
                f["priority"] = int(o["priority"])
            if o.get("target-tags") is not None:
                f["targetTags"] = [t for t in o["target-tags"].split(",") if t]
        elif act == "delete":
            f or notfound("firewalls", name)
            if not o.get("quiet") and sess.interactive:
                if sess.readline(f"The following firewalls will be deleted:\n - [{name}]\n\nDo you want to continue (Y/n)?  ").strip().lower() == "n":
                    return ""
            fws.remove(f)
        _gc_save(sess, W)
        verb = {"create": "Creating firewall...done.\nCreated", "update": "Updating firewall...done.\nUpdated", "delete": "Deleted"}[act]
        return Result(table(["NAME", "NETWORK", "DIRECTION", "PRIORITY"], [[f["name"], f["network"], f["direction"], f["priority"]]]) if act == "create" else "",
                      (warn + "\n" if warn else "") + f"{verb} [{base}/global/firewalls/{name}].", 0)
    if sub == "routers":
        if act == "list":
            return _gf(o, P["routers"], [("NAME", "name"), ("REGION", "region"), ("NETWORK", "network")])
        need_name()
        r = next((r for r in P["routers"] if r["name"] == name), None) or notfound("routers", name, "regions/europe-west1")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, {k: v for k, v in r.items() if k != "bgpPeers"} | {"bgpPeers": [{k: v for k, v in p.items() if k not in ("status", "learned")}
                                                                                                                                 for p in r["bgpPeers"]]}, None)
        if act == "get-status":
            best = []
            for p in r["bgpPeers"]:
                if p["status"] == "UP":
                    for pref in p["learned"]:
                        best.append({"destRange": pref, "nextHopIp": p["peerIpAddress"], "priority": 100 if "ic" in p["name"] else 200 + int(p["name"][-1] if p["name"][-1].isdigit() else 0),
                                     "routeType": "BGP"})
            st = {"result": {"network": f"{base}/global/networks/{r['network']}", "bestRoutes": best,
                             "bgpPeerStatus": [{"name": p["name"], "ipAddress": p["ipAddress"], "peerIpAddress": p["peerIpAddress"], "state": "Established" if p["status"] == "UP" else "Active",
                                                "status": p["status"], "numLearnedRoutes": len(p["learned"]) if p["status"] == "UP" else 0, "uptime": "12 days, 4 hours" if p["status"] == "UP" else "",
                                                "statusReason": "" if p["status"] == "UP" else "MD5_AUTH_INTERNAL_PROBLEM" if "ic" in p["name"] else "TUNNEL_DOWN"} for p in r["bgpPeers"]],
                             "natStatus": [{"name": n["name"], "userAllocatedNatIps": [a["address"] for a in P["addresses"] if a["name"] in n["natIps"]],
                                            "minExtraNatIpsNeeded": 0 if n["minPortsPerVm"] <= 64 else 1, "numVmEndpointsWithNatMappings": 4} for n in r["nats"]]}}
            return _gf({**o, "format": o.get("format") or "yaml"}, st, None)
        if act == "nats":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _gf(o, r["nats"], [("NAME", "name"), ("NAT_IP_ALLOCATE_OPTION", "natIpAllocateOption"), ("SOURCE_SUBNETWORK_IP_RANGES_TO_NAT", "sourceSubnetworkIpRangesToNat")])
            nn = pos[4] if len(pos) > 4 else None
            n = next((n for n in r["nats"] if n["name"] == nn), None)
            if not n:
                raise Fail(f"ERROR: (gcloud.compute.routers.nats.{act2}) NAT `{nn}` not found")
            if act2 == "describe":
                return _gf({**o, "format": o.get("format") or "yaml"}, n, None)
            if act2 == "update":
                _gc_deny(sess, "gcloud.compute.routers.nats.update", "compute.routers.update", f"projects/{project}/regions/europe-west1/routers/{r['name']}", env)
                if o.get("min-ports-per-vm"):
                    n["minPortsPerVm"] = int(o["min-ports-per-vm"])
                if o.get("enable-dynamic-port-allocation"):
                    n["enableDynamicPortAllocation"] = True
                if o.get("enable-logging"):
                    n["logConfig"]["enable"] = True
                _gc_save(sess, W)
                return Result("", f"Updating nat [{nn}] in router [{r['name']}]...done.", 0)
        if act in ("add-bgp-peer", "update-bgp-peer", "remove-bgp-peer"):
            _gc_deny(sess, cmd, "compute.routers.update", f"projects/{project}/regions/europe-west1/routers/{name}", env)
            pn = o.get("peer-name")
            p = next((p for p in r["bgpPeers"] if p["name"] == pn), None)
            if act == "remove-bgp-peer":
                if not p:
                    raise Fail(f"ERROR: ({cmd}) peer `{pn}` not found")
                r["bgpPeers"].remove(p)
            elif act == "update-bgp-peer":
                if not p:
                    raise Fail(f"ERROR: ({cmd}) peer `{pn}` not found")
                if o.get("advertised-route-priority"):
                    p["advertisedRoutePriority"] = int(o["advertised-route-priority"])
                if o.get("peer-asn"):
                    p["peerAsn"] = int(o["peer-asn"])
            _gc_save(sess, W)
            return Result("", f"Updating router [{name}]...done.", 0)
    if sub == "vpn-tunnels":
        tuns = P.get("tunnels", [])
        if act == "list":
            return _gf(o, tuns, [("NAME", "name"), ("REGION", "region"), ("GATEWAY", "vpnGateway"), ("PEER_ADDRESS", "peerIp")])
        need_name()
        t = next((t for t in tuns if t["name"] == name), None)
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, (t or notfound("vpnTunnels", name, "regions/europe-west1")) | {"sharedSecretHash": sha(name, 27)}, None)
        _gc_deny(sess, cmd, f"compute.vpnTunnels.{act}", f"projects/{project}/regions/europe-west1/vpnTunnels/{name}", env)
        if act == "delete":
            t or notfound("vpnTunnels", name, "regions/europe-west1")
            tuns.remove(t)
            for r in P["routers"]:
                for p in r["bgpPeers"]:
                    if p["interfaceName"] == f"if-{name}":
                        p["status"] = "DOWN"
                        p["learned"] = []
            _gc_save(sess, W)
            return Result("", f"Deleted [{base}/regions/europe-west1/vpnTunnels/{name}].", 0)
        if act == "create":
            if t:
                raise Fail(f"ERROR: ({cmd}) Could not fetch resource:\n - The resource 'projects/{project}/regions/europe-west1/vpnTunnels/{name}' already exists")
            if not o.get("shared-secret"):
                raise Fail(f"ERROR: ({cmd}) argument --shared-secret: Must be specified.")
            ext = next((x for x in P.get("externalgws", []) if x["name"] == o.get("peer-external-gateway")), None)
            peer = None
            if ext:
                iface = int(o.get("peer-external-gateway-interface") or 0)
                peer = next((x["ipAddress"] for x in ext["interfaces"] if x["id"] == iface), None)
            ok = bool(peer) and o.get("ike-version", "2") == "2"
            t = {"name": name, "region": "europe-west1", "peerIp": peer or o.get("peer-address", ""), "status": "ESTABLISHED" if ok else "WAITING_FOR_FULL_CONFIG",
                 "detailedStatus": "Tunnel is up and running." if ok else "Waiting for configuration (peer gateway / router interface).", "ikeVersion": int(o.get("ike-version") or 2),
                 "vpnGateway": o.get("vpn-gateway"), "vpnGatewayInterface": int(o.get("interface") or 0), "router": o.get("router")}
            tuns.append(t)
            for r in P["routers"]:
                for p in r["bgpPeers"]:
                    if p["interfaceName"] == f"if-{name}" and ok:
                        p["status"] = "UP"
                        p["learned"] = ["192.168.0.0/16"] if "onprem" in name else ["10.20.0.0/16", "10.21.0.0/16"]
            _gc_save(sess, W)
            return Result(table(["NAME", "REGION", "GATEWAY", "VPN_INTERFACE", "PEER_ADDRESS"], [[name, "europe-west1", t["vpnGateway"] or "", t["vpnGatewayInterface"], t["peerIp"]]]),
                          f"Creating VPN tunnel...done.\nCreated [{base}/regions/europe-west1/vpnTunnels/{name}].", 0)
    if sub == "vpn-gateways":
        gws = P.get("vpngateways", [])
        if act == "list":
            return _gf(o, gws, [("NAME", "name"), ("INTERFACE0", "vpnInterfaces[0].ipAddress"), ("INTERFACE1", "vpnInterfaces[1].ipAddress"), ("NETWORK", "network"), ("REGION", "region")])
        need_name()
        gw = next((x for x in gws if x["name"] == name), None) or notfound("vpnGateways", name, "regions/europe-west1")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, gw, None)
        if act == "get-status":
            res = {"result": {"vpnConnections": [{"peerExternalGateway": "onprem-madrid" if "onprem" in t["name"] else "aws-tgw",
                                                  "tunnels": [{"tunnelUrl": f"{base}/regions/europe-west1/vpnTunnels/{t['name']}", "localGatewayInterface": t["vpnGatewayInterface"],
                                                               "peerGatewayInterface": t["vpnGatewayInterface"]}],
                                                  "state": {"state": "CONNECTION_REDUNDANCY_MET" if all(x["status"] == "ESTABLISHED" for x in P["tunnels"] if x["name"][:-1] == t["name"][:-1])
                                                            else "CONNECTION_REDUNDANCY_NOT_MET", "unsatisfiedReason": "" if all(x["status"] == "ESTABLISHED" for x in P["tunnels"]
                                                                                                                                if x["name"][:-1] == t["name"][:-1]) else "INCOMPLETE_TUNNELS_COVERAGE"}}
                                                 for t in P["tunnels"] if t["name"].endswith("0")]}}
            return _gf({**o, "format": o.get("format") or "yaml"}, res, None)
    if sub == "external-vpn-gateways" and act == "list":
        return _gf(o, P.get("externalgws", []), [("NAME", "name"), ("REDUNDANCY_TYPE", "redundancyType"), ("INTERFACES", lambda r: ", ".join(f"{x['id']}={x['ipAddress']}" for x in r["interfaces"]))])
    if sub == "interconnects":
        ics = P.get("interconnects", [])
        if act == "list":
            return _gf(o, ics, [("NAME", "name"), ("LOCATION", "location"), ("OPERATIONAL_STATUS", "operationalStatus"), ("ADMIN_ENABLED", "adminEnabled"),
                                ("INTERCONNECT_TYPE", "interconnectType")])
        if act == "attachments":
            act2 = pos[3] if len(pos) > 3 else "list"
            if act2 == "list":
                return _gf(o, P.get("attachments", []), [("NAME", "name"), ("REGION", "region"), ("TYPE", "type"), ("INTERCONNECT", "interconnect"), ("ROUTER", "router"),
                                                          ("STATE", "state")])
            nm = pos[4] if len(pos) > 4 else None
            at = next((x for x in P.get("attachments", []) if x["name"] == nm), None)
            if not at:
                raise Fail(f"ERROR: (gcloud.compute.interconnects.attachments.describe) Could not fetch resource:\n - The resource 'projects/{project}/regions/europe-west1/interconnectAttachments/{nm}' was not found")
            return _gf({**o, "format": o.get("format") or "yaml"}, at, None)
        need_name()
        ic = next((x for x in ics if x["name"] == name), None) or notfound("interconnects", name)
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, ic, None)
        if act == "get-diagnostics":
            ok = ic["operationalStatus"] == "OS_ACTIVE"
            return _gf({**o, "format": o.get("format") or "yaml"}, {"result": {"links": [{"circuitId": (ic["circuitInfos"] or [{"googleCircuitId": "-"}])[0]["googleCircuitId"],
                                                                                          "receivingOpticalPower": {"value": -2.3 if ok else -40.0, "state": "OK" if ok else "LOW_ALARM"},
                                                                                          "transmittingOpticalPower": {"value": -1.9, "state": "OK"},
                                                                                          "lacpStatus": {"state": "ACTIVE" if ok else "DETACHED"}, "operationalStatus": "LINK_OPERATIONAL_STATUS_UP" if ok else "LINK_OPERATIONAL_STATUS_DOWN"}],
                                                                               "bundleOperationalStatus": "BUNDLE_OPERATIONAL_STATUS_UP" if ok else "BUNDLE_OPERATIONAL_STATUS_DOWN"}}, None)
    if sub == "addresses":
        if act == "list":
            return _gf(o, P["addresses"], [("NAME", "name"), ("ADDRESS/RANGE", "address"), ("TYPE", "addressType"), ("PURPOSE", lambda r: ""), ("NETWORK", lambda r: ""),
                                           ("REGION", lambda r: r.get("region") or ""), ("SUBNET", lambda r: ""), ("STATUS", "status")])
        need_name()
        a = next((x for x in P["addresses"] if x["name"] == name), None) or notfound("addresses", name, "regions/europe-west1")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, a, None)
        if act == "delete":
            _gc_deny(sess, cmd, "compute.addresses.delete", f"projects/{project}/regions/europe-west1/addresses/{name}", env)
            if a["status"] == "IN_USE":
                raise Fail(f"ERROR: ({cmd}) Could not fetch resource:\n - The address resource 'projects/{project}/regions/europe-west1/addresses/{name}' is already being used by "
                           f"'{a['users'][0]}'")
            P["addresses"].remove(a)
            _gc_save(sess, W)
            return Result("", f"Deleted [{base}/regions/europe-west1/addresses/{name}].", 0)
    if sub == "forwarding-rules" and act in ("list", "describe"):
        if act == "list":
            return _gf(o, P["forwardingrules"], [("NAME", "name"), ("REGION", lambda r: r.get("region") or ""), ("IP_ADDRESS", "IPAddress"), ("IP_PROTOCOL", "IPProtocol"),
                                                 ("TARGET", "target")])
        need_name()
        return _gf({**o, "format": o.get("format") or "yaml"}, next((x for x in P["forwardingrules"] if x["name"] == name), None) or notfound("forwardingRules", name), None)
    if sub == "ssl-certificates" and act == "list":
        return _gf(o, P["sslcerts"], [("NAME", "name"), ("TYPE", "type"), ("CREATION_TIMESTAMP", lambda r: ago_iso(86400 * 300)), ("EXPIRE_TIME", "expireTime"),
                                      ("MANAGED_STATUS", "managed.status")])
    if sub in ("regions", "zones") and act == "list":
        if sub == "regions":
            return _gf(o, [{"name": r, "status": "UP"} for r in ("europe-west1", "europe-west3", "europe-southwest1", "us-central1")], [("NAME", "name"), ("STATUS", "status")])
        return _gf(o, [{"name": f"europe-west1-{z}", "region": "europe-west1", "status": "UP"} for z in "bcd"], [("NAME", "name"), ("REGION", "region"), ("STATUS", "status")])
    if sub == "ssh":
        return Result("", "(simulador) para entrar en las VMs usa IAP: gcloud compute ssh NAME --tunnel-through-iap (no modelado; usa ssh bastion desde el terminal)", 1)
    raise Fail(f"ERROR: (gcloud.compute) Invalid choice: '{sub} {act or ''}'.\n(simulador) soportado: instances, networks [subnets|peerings], routes, firewall-rules, routers [nats], "
               "vpn-tunnels, vpn-gateways, external-vpn-gateways, interconnects [attachments], addresses, forwarding-rules, ssl-certificates, regions, zones")


def _gc_iam(sess, pos, o, W, project):
    P = W["p"][project]
    env = project.replace("tienda-", "")
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "service-accounts":
        if act == "list":
            return _gf(o, [{k: v for k, v in s_.items() if k not in ("keys", "policy")} for s_ in P["sas"]], [("DISPLAY NAME", "displayName"), ("EMAIL", "email"), ("DISABLED", "disabled")])
        if act == "create":
            name = pos[3] if len(pos) > 3 else None
            if not name:
                raise Fail("ERROR: (gcloud.iam.service-accounts.create) argument NAME: Must be specified.")
            _gc_deny(sess, "gcloud.iam.service-accounts.create", "iam.serviceAccounts.create", f"projects/{project}", env)
            if not _re.fullmatch(r"[a-z](?:[-a-z0-9]{4,28}[a-z0-9])", name):
                raise Fail(f"ERROR: (gcloud.iam.service-accounts.create) argument NAME: Bad value [{name}]: Service account name must be between 6 and 30 characters "
                           "(inclusive), must begin with a lowercase letter, and consist of lowercase alphanumeric characters that can be separated by hyphens.")
            email = f"{name}@{project}.iam.gserviceaccount.com"
            if any(s_["email"] == email for s_ in P["sas"]):
                raise Fail(f"ERROR: (gcloud.iam.service-accounts.create) Resource in projects [{project}] is the subject of a conflict: Service account {name} already exists within project projects/{project}.")
            P["sas"].append({"email": email, "displayName": o.get("display-name") or "", "disabled": False, "uniqueId": str(int(sha(email, 10), 16) % 10 ** 21),
                             "keys": [{"name": sha(email, 40), "keyType": "SYSTEM_MANAGED", "validAfterTime": now_iso(), "validBeforeTime": ago_iso(-86400 * 700)}], "policy": []})
            _gc_save(sess, W)
            return Result("", f"Created service account [{name}].", 0)
        email = pos[3] if len(pos) > 3 else None
        if act == "keys":
            act2 = pos[3] if len(pos) > 3 else "list"
            email = o.get("iam-account")
            s_ = next((s_ for s_ in P["sas"] if s_["email"] == email), None)
            if not s_:
                raise Fail(f"ERROR: (gcloud.iam.service-accounts.keys.{act2}) NOT_FOUND: Unknown service account" if email else
                           f"ERROR: (gcloud.iam.service-accounts.keys.{act2}) argument --iam-account: Must be specified.")
            if act2 == "list":
                keys = s_["keys"]
                if o.get("managed-by"):
                    keys = [k for k in keys if k["keyType"] == ("USER_MANAGED" if o["managed-by"] == "user" else "SYSTEM_MANAGED")]
                res = _gf(o, keys, [("KEY_ID", "name"), ("CREATED_AT", "validAfterTime"), ("EXPIRES_AT", "validBeforeTime"), ("DISABLED", lambda r: "False")])
                old = [k for k in keys if k["keyType"] == "USER_MANAGED" and _days_to(k["validAfterTime"]) < -90]
                if old and isinstance(res, str):
                    return Result(res, "\n".join(f"WARNING: la clave {k['name'][:12]}... tiene {-_days_to(k['validAfterTime'])} días; rota o elimina las claves de usuario "
                                                 "(mejor Workload Identity / WIF sin claves)." for k in old), 0)
                return res
            _gc_deny(sess, f"gcloud.iam.service-accounts.keys.{act2}", f"iam.serviceAccountKeys.{act2}", f"projects/{project}/serviceAccounts/{email}", env)
            if act2 == "create":
                out = pos[4] if len(pos) > 4 else None
                if not out:
                    raise Fail("ERROR: (gcloud.iam.service-accounts.keys.create) argument OUTPUT-FILE: Must be specified.")
                if project == "tienda-prod" and sess.state.get("gcloud", {}).get("org_policy_keys", True):
                    raise Fail("ERROR: (gcloud.iam.service-accounts.keys.create) FAILED_PRECONDITION: Key creation is not allowed on this service account.\n- '@type': "
                               "type.googleapis.com/google.rpc.PreconditionFailure\n  violations:\n  - description: Key creation is not allowed on this service account.\n"
                               "    subject: projects/tienda-prod?configvalue=" + email + "\n    type: constraints/iam.disableServiceAccountKeyCreation")
                kid = sha(email + now_iso(), 40)
                s_["keys"].append({"name": kid, "keyType": "USER_MANAGED", "validAfterTime": now_iso(), "validBeforeTime": "9999-12-31T23:59:59Z"})
                sess.vfs.write(sess.path(out), json.dumps({"type": "service_account", "project_id": project, "private_key_id": kid, "private_key": "-----BEGIN PRIVATE KEY-----\n(simulado)\n-----END PRIVATE KEY-----\n",
                                                           "client_email": email, "client_id": s_["uniqueId"]}, indent=2), owner=sess.file_owner(), mode="600")
                _gc_save(sess, W)
                return Result("", f"created key [{kid}] of type [json] as [{out}] for [{email}]\nWARNING: guarda la clave fuera del repositorio y bórrala cuando no la necesites.", 0)
            if act2 == "delete":
                kid = pos[4] if len(pos) > 4 else None
                k = next((k for k in s_["keys"] if k["name"] == kid or k["name"].startswith(kid or "#")), None)
                if not k:
                    raise Fail(f"ERROR: (gcloud.iam.service-accounts.keys.delete) NOT_FOUND: Service account key {kid} does not exist.")
                if k["keyType"] == "SYSTEM_MANAGED":
                    raise Fail("ERROR: (gcloud.iam.service-accounts.keys.delete) FAILED_PRECONDITION: System-managed keys cannot be deleted.")
                s_["keys"].remove(k)
                _gc_save(sess, W)
                return Result("", f"deleted key [{k['name']}] for service account [{email}]", 0)
        s_ = next((s_ for s_ in P["sas"] if s_["email"] == email), None)
        if not s_:
            raise Fail(f"ERROR: (gcloud.iam.service-accounts.{act}) NOT_FOUND: Unknown service account" if email else f"ERROR: (gcloud.iam.service-accounts.{act}) argument SERVICE_ACCOUNT: Must be specified.")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, {k: v for k, v in s_.items() if k not in ("keys", "policy")} | {"name": f"projects/{project}/serviceAccounts/{email}",
                                                                                                                                  "projectId": project}, None)
        if act == "get-iam-policy":
            return _gf({**o, "format": o.get("format") or "yaml"}, {"bindings": s_["policy"], "etag": "BwY" + sha(json.dumps(s_["policy"]), 8), "version": 1} if s_["policy"] else
                       {"etag": "ACAB"}, None)
        _gc_deny(sess, f"gcloud.iam.service-accounts.{act}", f"iam.serviceAccounts.{'setIamPolicy' if 'binding' in act else act}", f"projects/{project}/serviceAccounts/{email}", env)
        if act in ("add-iam-policy-binding", "remove-iam-policy-binding"):
            mem, role = o.get("member"), o.get("role")
            if not mem or not role:
                raise Fail(f"ERROR: (gcloud.iam.service-accounts.{act}) argument --member --role: Must be specified.")
            if not _re.match(r"(user|group|serviceAccount|domain|principal|principalSet|allUsers|allAuthenticatedUsers)", mem):
                raise Fail(f"ERROR: (gcloud.iam.service-accounts.{act}) INVALID_ARGUMENT: Invalid member type for member {mem}")
            m = _re.fullmatch(r"serviceAccount:([\w-]+)\.svc\.id\.goog\[([\w-]+)/([\w-]+)\]", mem)
            if m and m.group(1) != project:
                raise Fail(f"ERROR: (gcloud.iam.service-accounts.{act}) INVALID_ARGUMENT: Identity Pool does not exist ({m.group(1)}.svc.id.goog). "
                           "Please check that you specified a valid resource name as returned in the `name` attribute in the configuration API.")
            b = next((b for b in s_["policy"] if b["role"] == role), None)
            if act == "add-iam-policy-binding":
                if not b:
                    b = {"role": role, "members": []}
                    s_["policy"].append(b)
                if mem not in b["members"]:
                    b["members"].append(mem)
            else:
                if not b or mem not in b["members"]:
                    raise Fail(f"ERROR: (gcloud.iam.service-accounts.remove-iam-policy-binding) Policy binding with the specified principal, role, and condition not found!")
                b["members"].remove(mem)
                if not b["members"]:
                    s_["policy"].remove(b)
            _gc_save(sess, W)
            note = ""
            if m:
                note = (f"Nota: anota el ServiceAccount de Kubernetes: kubectl annotate sa {m.group(3)} -n {m.group(2)} "
                        f"iam.gke.io/gcp-service-account={email} --context gke-{env}")
            return Result(_gf({**o, "format": o.get("format") or "yaml"}, {"bindings": s_["policy"], "etag": "BwY" + sha(json.dumps(s_["policy"]), 8), "version": 1}, None),
                          f"Updated IAM policy for serviceAccount [{email}].\n" + note, 0)
        if act in ("disable", "enable", "delete"):
            if act == "delete":
                if not o.get("quiet") and sess.interactive:
                    if sess.readline(f"You are about to delete service account [{email}].\n\nDo you want to continue (Y/n)?  ").strip().lower() == "n":
                        return ""
                P["sas"].remove(s_)
            else:
                s_["disabled"] = act == "disable"
            _gc_save(sess, W)
            return Result("", {"disable": "Disabled", "enable": "Enabled", "delete": "deleted"}[act] + f" service account [{email}].", 0)
    if sub == "roles":
        roles = {"roles/owner": ["*"], "roles/editor": ["(casi todo excepto IAM)"], "roles/viewer": ["*.get", "*.list"],
                 "roles/container.admin": ["container.*"], "roles/container.developer": ["container.pods.*", "container.deployments.*", "container.services.*"],
                 "roles/container.viewer": ["container.*.get", "container.*.list"], "roles/container.nodeServiceAccount": ["logging.logEntries.create", "monitoring.timeSeries.create",
                                                                                                                          "artifactregistry.repositories.downloadArtifacts"],
                 "roles/iam.workloadIdentityUser": ["iam.serviceAccounts.getAccessToken", "iam.serviceAccounts.getOpenIdToken"],
                 "roles/iam.serviceAccountTokenCreator": ["iam.serviceAccounts.getAccessToken", "iam.serviceAccounts.signBlob", "iam.serviceAccounts.signJwt"],
                 "roles/cloudsql.client": ["cloudsql.instances.connect", "cloudsql.instances.get"], "roles/dns.admin": ["dns.*"],
                 "roles/storage.objectViewer": ["storage.objects.get", "storage.objects.list"], "roles/storage.objectAdmin": ["storage.objects.*"],
                 "roles/secretmanager.secretAccessor": ["secretmanager.versions.access"], "roles/cloudkms.cryptoKeyEncrypterDecrypter": ["cloudkms.cryptoKeyVersions.useToEncrypt",
                                                                                                                                       "cloudkms.cryptoKeyVersions.useToDecrypt"],
                 "roles/logging.viewer": ["logging.logEntries.list", "logging.logs.list"], "roles/monitoring.viewer": ["monitoring.*.get", "monitoring.*.list"]}
        if act == "list":
            return _gf(o, [{"name": r, "title": r.split("/")[1].replace(".", " ").title(), "stage": "GA"} for r in roles], [("NAME", "name"), ("TITLE", "title")]) \
                if o.get("format") else _gf({**o, "format": "yaml"}, [{"name": r, "title": r.split("/")[1].replace(".", " ").title(), "stage": "GA"} for r in roles], None)
        if act == "describe":
            r = pos[3] if len(pos) > 3 else None
            if r not in roles:
                raise Fail(f"ERROR: (gcloud.iam.roles.describe) NOT_FOUND: The role named {r} was not found.")
            return _gf({**o, "format": o.get("format") or "yaml"}, {"name": r, "title": r.split("/")[1], "includedPermissions": roles[r], "stage": "GA", "etag": "AA=="}, None)
    if sub == "workload-identity-pools":
        pools = P["wipools"]
        if act == "list":
            return _gf({**o, "format": o.get("format") or "yaml"} if not o.get("format") else o, [{k: v for k, v in p.items() if k != "providers"} for p in pools], None)
        if act == "providers":
            act2 = pos[3] if len(pos) > 3 else "list"
            pool = next((p for p in pools if p["name"].endswith("/" + (o.get("workload-identity-pool") or "#"))), None)
            if not pool:
                raise Fail(f"ERROR: (gcloud.iam.workload-identity-pools.providers.{act2}) NOT_FOUND: Requested entity was not found.")
            if act2 == "list":
                return _gf({**o, "format": o.get("format") or "yaml"}, pool["providers"], None)
            pn = pos[4] if len(pos) > 4 else None
            prov = next((p for p in pool["providers"] if p["name"].endswith("/" + (pn or "#"))), None)
            if act2 == "describe":
                if not prov:
                    raise Fail("ERROR: (gcloud.iam.workload-identity-pools.providers.describe) NOT_FOUND: Requested entity was not found.")
                return _gf({**o, "format": o.get("format") or "yaml"}, prov, None)
            _gc_deny(sess, f"gcloud.iam.workload-identity-pools.providers.{act2}", "iam.workloadIdentityPoolProviders.create", pool["name"], env)
            if act2 == "create-oidc":
                if prov:
                    raise Fail("ERROR: (gcloud.iam.workload-identity-pools.providers.create-oidc) ALREADY_EXISTS: Requested entity already exists")
                if not o.get("issuer-uri") or not o.get("attribute-mapping"):
                    raise Fail("ERROR: (gcloud.iam.workload-identity-pools.providers.create-oidc) argument --attribute-mapping --issuer-uri: Must be specified.")
                mp = dict(kv.split("=", 1) for kv in o["attribute-mapping"].split(",") if "=" in kv)
                if "google.subject" not in mp:
                    raise Fail("ERROR: (gcloud.iam.workload-identity-pools.providers.create-oidc) INVALID_ARGUMENT: The attribute mapping must contain a mapping for google.subject.")
                prov = {"name": f"{pool['name']}/providers/{pn}", "displayName": o.get("display-name") or pn, "state": "ACTIVE", "oidc": {"issuerUri": o["issuer-uri"]},
                        "attributeMapping": mp, "attributeCondition": o.get("attribute-condition")}
                pool["providers"].append(prov)
                _gc_save(sess, W)
                warn = "" if o.get("attribute-condition") else ("WARNING: sin --attribute-condition cualquier repositorio de GitHub podría intentar federarse; "
                                                                "restringe por assertion.repository_owner o assertion.repository.")
                return Result("", (warn + "\n" if warn else "") + f"Created workload identity pool provider [{pn}].", 0)
            if act2 == "update-oidc":
                if not prov:
                    raise Fail("ERROR: NOT_FOUND")
                if o.get("attribute-condition") is not None:
                    prov["attributeCondition"] = o["attribute-condition"]
                _gc_save(sess, W)
                return Result("", f"Updated workload identity pool provider [{pn}].", 0)
        pn = pos[3] if len(pos) > 3 else None
        pool = next((p for p in pools if p["name"].endswith("/" + (pn or "#"))), None)
        if act == "describe":
            if not pool:
                raise Fail("ERROR: (gcloud.iam.workload-identity-pools.describe) NOT_FOUND: Requested entity was not found.")
            return _gf({**o, "format": o.get("format") or "yaml"}, {k: v for k, v in pool.items() if k != "providers"}, None)
        if act == "create":
            _gc_deny(sess, "gcloud.iam.workload-identity-pools.create", "iam.workloadIdentityPools.create", f"projects/{project}/locations/global", env)
            if pool:
                raise Fail("ERROR: (gcloud.iam.workload-identity-pools.create) ALREADY_EXISTS: Requested entity already exists")
            if (o.get("location") or "") != "global":
                raise Fail("ERROR: (gcloud.iam.workload-identity-pools.create) argument --location: Must be specified (global).")
            pools.append({"name": f"projects/{_pnum(env)}/locations/global/workloadIdentityPools/{pn}", "displayName": o.get("display-name") or pn, "state": "ACTIVE",
                          "disabled": False, "providers": []})
            _gc_save(sess, W)
            return Result("", f"Created workload identity pool [{pn}].", 0)
    raise Fail(f"ERROR: (gcloud.iam) Invalid choice: '{sub} {act or ''}'.")


def _gc_projects(sess, pos, o, W, project):
    act = pos[1] if len(pos) > 1 else None
    if act == "list":
        data = [{"projectId": f"tienda-{e}", "name": f"Tienda {e}", "projectNumber": str(_pnum(e)), "lifecycleState": "ACTIVE"} for e in GC_ENVS]
        return _gf(o, data, [("PROJECT_ID", "projectId"), ("NAME", "name"), ("PROJECT_NUMBER", "projectNumber")])
    pj = pos[2] if len(pos) > 2 else None
    if pj not in W["p"]:
        raise Fail(f"ERROR: (gcloud.projects.{act}) [{sess.state.get('gcloud', {}).get('account')}] does not have permission to access projects instance [{pj}] (or it may not exist)")
    P = W["p"][pj]
    env = pj.replace("tienda-", "")
    if act == "describe":
        return _gf({**o, "format": o.get("format") or "yaml"}, {"projectId": pj, "projectNumber": str(_pnum(env)), "name": f"Tienda {env}", "lifecycleState": "ACTIVE",
                                                                 "parent": {"type": "folder", "id": "418225500001"}, "labels": {"env": env}, "createTime": "2023-02-01T10:00:00Z"}, None)
    if act == "get-iam-policy":
        return _gf({**o, "format": o.get("format") or "yaml"}, {"bindings": P["iam"], "etag": "BwY" + sha(json.dumps(P["iam"]), 8), "version": 1}, None)
    if act in ("add-iam-policy-binding", "remove-iam-policy-binding"):
        if sess.role != "sre":
            raise Fail(f"ERROR: (gcloud.projects.{act}) PERMISSION_DENIED: Policy update access denied.")
        mem, role = o.get("member"), o.get("role")
        if not mem or not role:
            raise Fail(f"ERROR: (gcloud.projects.{act}) argument --member --role: Must be specified.")
        if not role.startswith(("roles/", "projects/", "organizations/")):
            raise Fail(f"ERROR: (gcloud.projects.{act}) INVALID_ARGUMENT: Role {role} is not supported for this resource.")
        b = next((b for b in P["iam"] if b["role"] == role), None)
        warn = ""
        if act == "add-iam-policy-binding":
            if not b:
                b = {"role": role, "members": []}
                P["iam"].append(b)
            if mem not in b["members"]:
                b["members"].append(mem)
            if role in ("roles/owner", "roles/editor"):
                warn = "WARNING: rol básico muy amplio; usa un rol predefinido (roles/container.developer, roles/cloudsql.client...)."
            if mem in ("allUsers", "allAuthenticatedUsers"):
                warn = "WARNING: estás dando acceso público a todo el proyecto."
        else:
            if not b or mem not in b["members"]:
                raise Fail(f"ERROR: (gcloud.projects.remove-iam-policy-binding) Policy binding with the specified principal, role, and condition not found!")
            b["members"].remove(mem)
            if not b["members"]:
                P["iam"].remove(b)
        _gc_save(sess, W)
        return Result(_gf({**o, "format": o.get("format") or "yaml"}, {"bindings": P["iam"], "etag": "BwY" + sha(json.dumps(P["iam"]), 8), "version": 1}, None),
                      (warn + "\n" if warn else "") + f"Updated IAM policy for project [{pj}].", 0)
    raise Fail(f"ERROR: (gcloud.projects) Invalid choice: '{act}'.")


def _gs_split(u):
    if not u.startswith("gs://"):
        return None, None
    b, _, k = u[5:].partition("/")
    return b, k


def _gc_bucket(W, project, b, cmd):
    for pj, P in W["p"].items():
        for x in P["buckets"]:
            if x["name"] == b:
                if pj != project and pj == "tienda-prod" and project != "tienda-prod":
                    raise Fail(f"ERROR: ({cmd}) [{b}] 403: does not have storage.objects.list access to the Google Cloud Storage bucket.")
                return pj, x
    raise Fail(f"ERROR: ({cmd}) gs://{b} not found: 404." if cmd.startswith("gcloud") else f"BucketNotFoundException: 404 gs://{b} bucket does not exist.")


def _gc_storage(sess, pos, o, W, project, gsutil=False):
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    cmd = "gsutil" if gsutil else f"gcloud.storage.{sub}"
    env = project.replace("tienda-", "")
    P = W["p"][project]
    if sub == "buckets":
        if act == "list":
            return _gf(o, [{"name": b["name"], "location": b["location"], "storage_url": f"gs://{b['name']}/", "default_storage_class": b["storageClass"],
                            "uniform_bucket_level_access": b["uniformBucketLevelAccess"], "versioning_enabled": b["versioning"], "public_access_prevention": b["publicAccessPrevention"]}
                           for b in P["buckets"]], [("NAME", "name"), ("LOCATION", "location"), ("STORAGE_CLASS", "default_storage_class")]) if o.get("format") else \
                _gf({**o, "format": "yaml"}, [{"name": b["name"], "location": b["location"], "storage_url": f"gs://{b['name']}/", "default_storage_class": b["storageClass"]} for b in P["buckets"]], None)
        url = pos[3] if len(pos) > 3 else ""
        bn, _ = _gs_split(url)
        _, b = _gc_bucket(W, project, bn, f"gcloud.storage.buckets.{act}")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, {"name": b["name"], "location": b["location"], "default_storage_class": b["storageClass"],
                                                                     "uniform_bucket_level_access": b["uniformBucketLevelAccess"], "versioning_enabled": b["versioning"],
                                                                     "public_access_prevention": b["publicAccessPrevention"], "storage_url": f"gs://{b['name']}/"}, None)
        if act == "get-iam-policy":
            return _gf({**o, "format": o.get("format") or "yaml"}, {"bindings": b["iam"] + [{"role": "roles/storage.legacyBucketOwner", "members": [f"projectOwner:{project}"]}],
                                                                     "etag": "CAE="}, None)
        _gc_deny(sess, f"gcloud.storage.buckets.{act}", "storage.buckets.update", f"projects/_/buckets/{bn}", env)
        if act == "update":
            if o.get("versioning"):
                b["versioning"] = True
            if o.get("no-versioning"):
                b["versioning"] = False
            if o.get("uniform-bucket-level-access"):
                b["uniformBucketLevelAccess"] = True
            if o.get("public-access-prevention"):
                b["publicAccessPrevention"] = "enforced"
                b["iam"] = [x for x in b["iam"] if not set(x["members"]) & {"allUsers", "allAuthenticatedUsers"}]
            _gc_save(sess, W)
            return Result("", f"Updating gs://{bn}/...\n  Completed 1", 0)
        if act in ("add-iam-policy-binding", "remove-iam-policy-binding"):
            mem, role = o.get("member"), o.get("role")
            if mem in ("allUsers", "allAuthenticatedUsers") and b["publicAccessPrevention"] == "enforced":
                raise Fail(f"ERROR: (gcloud.storage.buckets.add-iam-policy-binding) HTTPError 412: One or more users named in the policy do not belong to a permitted customer, "
                           "perhaps due to an organization policy. (public access prevention: enforced)")
            bd = next((x for x in b["iam"] if x["role"] == role), None)
            if act.startswith("add"):
                if not bd:
                    bd = {"role": role, "members": []}
                    b["iam"].append(bd)
                if mem not in bd["members"]:
                    bd["members"].append(mem)
            else:
                if not bd or mem not in bd["members"]:
                    raise Fail("ERROR: (gcloud.storage.buckets.remove-iam-policy-binding) Policy binding with the specified principal, role, and condition not found!")
                bd["members"].remove(mem)
                if not bd["members"]:
                    b["iam"].remove(bd)
            _gc_save(sess, W)
            return _gf({**o, "format": o.get("format") or "yaml"}, {"bindings": b["iam"], "etag": "CAI="}, None)
    # ls / cp / rm / du
    args = pos[2:] if not gsutil else pos[1:]
    verb = sub if not gsutil else pos[0]
    if gsutil:
        verb = pos[0]
        args = pos[1:]
    if verb == "ls":
        if not args:
            return "\n".join(f"gs://{b['name']}/" for b in P["buckets"])
        out = []
        for u in args:
            bn, pre = _gs_split(u)
            _, b = _gc_bucket(W, project, bn, cmd)
            keys = sorted(b["objects"])
            if o.get("recursive") or o.get("r") or o.get("R"):
                out += [f"gs://{bn}/{k}" for k in keys if k.startswith(pre)]
            else:
                seen = set()
                for k in keys:
                    if not k.startswith(pre):
                        continue
                    rest = k[len(pre):].lstrip("/") if pre and not pre.endswith("/") else k[len(pre):]
                    first = rest.split("/", 1)[0] + ("/" if "/" in rest else "")
                    full = f"gs://{bn}/{(pre if pre.endswith('/') or not pre else pre + '/')}{first}" if pre else f"gs://{bn}/{first}"
                    if full not in seen:
                        seen.add(full)
                        out.append((f"{b['objects'][k]:>10}  {ago_iso(86400)}  " if (o.get("long") or o.get("l")) and not first.endswith("/") else "") + full)
        return "\n".join(out)
    if verb == "du":
        tot = 0
        for u in args:
            bn, pre = _gs_split(u)
            _, b = _gc_bucket(W, project, bn, cmd)
            tot += sum(v for k, v in b["objects"].items() if k.startswith(pre))
        return f"{tot}  {' '.join(args)}" if o.get("summarize") else "\n".join(
            f"{v}  gs://{_gs_split(u)[0]}/{k}" for u in args for k, v in _gc_bucket(W, project, _gs_split(u)[0], cmd)[1]["objects"].items() if k.startswith(_gs_split(u)[1]))
    if verb in ("cp", "mv"):
        if len(args) < 2:
            raise Fail(f"ERROR: ({cmd}) argument SOURCE DESTINATION: Must be specified." if not gsutil else "CommandException: Wrong number of arguments for \"cp\" command.")
        src, dst = args[0], args[-1]
        sb, sk = _gs_split(src)
        db, dk = _gs_split(dst)
        if sb is None and db is not None:
            pj, b = _gc_bucket(W, project, db, cmd)
            _gc_deny(sess, cmd, "storage.objects.create", f"projects/_/buckets/{db}", pj.replace("tienda-", ""))
            body = sess.vfs.read(sess.path(src))
            key = (dk + src.rsplit("/", 1)[-1]) if (not dk or dk.endswith("/")) else dk
            b["objects"][key] = len(body.encode())
            _gc_save(sess, W)
            return Result("", f"Copying file://{src} to gs://{db}/{key}\n  Completed files 1/1 | {len(body.encode())}B", 0)
        if sb is not None and db is None:
            pj, b = _gc_bucket(W, project, sb, cmd)
            if sk not in b["objects"]:
                raise Fail(f"ERROR: ({cmd}) The following URLs matched no objects or files:\n-{src}" if not gsutil else f"CommandException: No URLs matched: {src}")
            target = sess.path(dst)
            if sess.vfs.isdir(target):
                target = target.rstrip("/") + "/" + sk.rsplit("/", 1)[-1]
            sess.vfs.write(target, f"(simulador) contenido de gs://{sb}/{sk} ({b['objects'][sk]} bytes)\n", owner=sess.file_owner(), make_parents=True)
            return Result("", f"Copying gs://{sb}/{sk} to file://{dst}\n  Completed files 1/1 | {b['objects'][sk]}B", 0)
        if sb and db:
            _, b1 = _gc_bucket(W, project, sb, cmd)
            pj, b2 = _gc_bucket(W, project, db, cmd)
            _gc_deny(sess, cmd, "storage.objects.create", f"projects/_/buckets/{db}", pj.replace("tienda-", ""))
            if sk not in b1["objects"]:
                raise Fail(f"ERROR: ({cmd}) The following URLs matched no objects or files:\n-{src}")
            key = (dk + sk.rsplit("/", 1)[-1]) if (not dk or dk.endswith("/")) else dk
            b2["objects"][key] = b1["objects"][sk]
            _gc_save(sess, W)
            return Result("", f"Copying gs://{sb}/{sk} to gs://{db}/{key}\n  Completed files 1/1", 0)
    if verb == "rm":
        out = []
        for u in args:
            bn, k = _gs_split(u)
            pj, b = _gc_bucket(W, project, bn, cmd)
            _gc_deny(sess, cmd, "storage.objects.delete", f"projects/_/buckets/{bn}", pj.replace("tienda-", ""))
            keys = [x for x in b["objects"] if x == k or (o.get("recursive") and x.startswith(k))]
            if not keys:
                raise Fail(f"ERROR: ({cmd}) The following URLs matched no objects or files:\n-{u}" if not gsutil else f"CommandException: No URLs matched: {u}")
            for x in keys:
                del b["objects"][x]
                out.append(f"Removing objects:\nRemoving gs://{bn}/{x}...")
            _gc_save(sess, W)
        return Result("", "\n".join(out), 0)
    if verb == "mb" and gsutil:
        u = args[-1] if args else ""
        bn, _ = _gs_split(u)
        _gc_deny(sess, cmd, "storage.buckets.create", f"projects/{project}", env)
        if any(b["name"] == bn for P2 in W["p"].values() for b in P2["buckets"]):
            raise Fail(f"ServiceException: 409 A Cloud Storage bucket named '{bn}' already exists. Try another name. Bucket names must be globally unique across all Google Cloud projects, "
                       "including those outside of your organization.")
        P["buckets"].append({"name": bn, "location": "US", "storageClass": "STANDARD", "uniformBucketLevelAccess": False, "versioning": False, "publicAccessPrevention": "inherited",
                             "iam": [], "objects": {}})
        _gc_save(sess, W)
        return Result("", f"Creating gs://{bn}/...\n(simulador) sin -l la ubicación por defecto es US y sin -b on el acceso no es uniforme: usa gsutil mb -l europe-west1 -b on", 0)
    if verb == "iam" and gsutil:
        if args and args[0] == "get":
            bn, _ = _gs_split(args[1] if len(args) > 1 else "")
            _, b = _gc_bucket(W, project, bn, cmd)
            return json.dumps({"bindings": b["iam"] + [{"role": "roles/storage.legacyBucketOwner", "members": [f"projectOwner:{project}"]}], "etag": "CAE="}, indent=2)
    raise Fail(f"ERROR: ({cmd}) (simulador) soportado: storage buckets list|describe|update|get-iam-policy|add-iam-policy-binding, storage ls|cp|mv|rm|du; gsutil ls|cp|mv|rm|du|mb|iam get")


def _gc_sql(sess, pos, o, W, project):
    P = W["p"][project]
    env = project.replace("tienda-", "")
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    ins = P["sql"]

    def inst(n):
        x = next((x for x in ins if x["name"] == n), None)
        if not x:
            raise Fail(f"ERROR: (gcloud.sql.{sub}.{act}) HTTPError 404: The Cloud SQL instance does not exist." if n else
                       f"ERROR: (gcloud.sql.{sub}.{act}) argument --instance/-i: Must be specified.")
        return x
    if sub == "instances":
        if act == "list":
            return _gf(o, ins, [("NAME", "name"), ("DATABASE_VERSION", "databaseVersion"), ("LOCATION", "gceZone"), ("TIER", "settings.tier"),
                                ("PRIMARY_ADDRESS", lambda r: next((a["ipAddress"] for a in r["ipAddresses"] if a["type"] == "PRIMARY"), "-")),
                                ("PRIVATE_ADDRESS", lambda r: next((a["ipAddress"] for a in r["ipAddresses"] if a["type"] == "PRIVATE"), "-")), ("STATUS", "state")])
        x = inst(pos[3] if len(pos) > 3 else None)
        if act == "describe":
            d = {k: v for k, v in x.items() if not k.startswith("x-") and k not in ("databases", "users")}
            res = _gf({**o, "format": o.get("format") or "yaml"}, d, None)
            pct = x["x-used-gb"] / float(x["settings"]["dataDiskSizeGb"]) * 100
            if pct > 85 and isinstance(res, str):
                return Result(res, f"WARNING: disco al {pct:.0f}% ({x['x-used-gb']} de {x['settings']['dataDiskSizeGb']} GB) y storageAutoResize={x['settings']['storageAutoResize']}.", 0)
            return res
        _gc_deny(sess, f"gcloud.sql.instances.{act}", f"cloudsql.instances.{'update' if act == 'patch' else act}", f"projects/{project}/instances/{x['name']}", env)
        if act == "patch":
            s_ = x["settings"]
            changed = []
            if o.get("tier"):
                s_["tier"] = o["tier"]
                changed.append("tier (reinicio)")
            if o.get("storage-size"):
                new = int(str(o["storage-size"]).upper().rstrip("GB"))
                if new < int(s_["dataDiskSizeGb"]):
                    raise Fail("ERROR: (gcloud.sql.instances.patch) HTTPError 400: Invalid request: Disk size can't be decreased.")
                s_["dataDiskSizeGb"] = str(new)
            if o.get("storage-auto-increase"):
                s_["storageAutoResize"] = True
            if o.get("no-storage-auto-increase"):
                s_["storageAutoResize"] = False
            if o.get("backup-start-time"):
                s_["backupConfiguration"].update(enabled=True, startTime=o["backup-start-time"])
            if o.get("no-backup"):
                s_["backupConfiguration"]["enabled"] = False
            if o.get("enable-point-in-time-recovery"):
                s_["backupConfiguration"]["pointInTimeRecoveryEnabled"] = True
            if o.get("authorized-networks") is not None:
                s_["ipConfiguration"]["authorizedNetworks"] = [{"value": c_} for c_ in o["authorized-networks"].split(",") if c_]
            if o.get("clear-authorized-networks"):
                s_["ipConfiguration"]["authorizedNetworks"] = []
            if o.get("require-ssl"):
                s_["ipConfiguration"]["requireSsl"] = True
            if o.get("deletion-protection"):
                s_["deletionProtectionEnabled"] = True
            if k8s.cluster_env(f"x-{env}") == "prod" and "tier (reinicio)" in changed:
                from .kubectl import confirm_prod
                confirm_prod(sess, f"gke-{env}", f"cambiar el tier de {x['name']} (reinicia la instancia)")
            _gc_save(sess, W)
            return Result("", f"The following message will be used for the patch API method.\n{{\"name\": \"{x['name']}\", \"project\": \"{project}\", \"settings\": {{...}}}}\n"
                              f"Patching Cloud SQL instance...done.\nUpdated [https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}/instances/{x['name']}].", 0)
        if act == "restart":
            if env == "prod":
                from .kubectl import confirm_prod
                confirm_prod(sess, "gke-prod", f"reiniciar {x['name']}")
            return Result("", f"Restarting Cloud SQL instance...done.\nRestarted [https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}/instances/{x['name']}].", 0)
        if act == "delete":
            if x["settings"]["deletionProtectionEnabled"]:
                raise Fail("ERROR: (gcloud.sql.instances.delete) HTTPError 400: Invalid request: The instance or operation is not in an appropriate state to handle the request. "
                           "(deletion protection is enabled)")
            raise Fail("ERROR: (gcloud.sql.instances.delete) (simulador) borrado de instancias deshabilitado")
    if sub in ("databases", "users"):
        x = inst(o.get("instance") or o.get("i"))
        if act == "list":
            if sub == "databases":
                return _gf(o, [{"name": d, "charset": "UTF8", "collation": "en_US.UTF8"} for d in x["databases"]], [("NAME", "name"), ("CHARSET", "charset"), ("COLLATION", "collation")])
            return _gf(o, [{"name": u, "host": "", "type": "BUILT_IN"} for u in x["users"]], [("NAME", "name"), ("HOST", "host"), ("TYPE", "type")])
        _gc_deny(sess, f"gcloud.sql.{sub}.{act}", f"cloudsql.{sub}.{act}", f"projects/{project}/instances/{x['name']}", env)
        nm = pos[3] if len(pos) > 3 else None
        if act == "create":
            (x["databases"] if sub == "databases" else x["users"]).append(nm)
            _gc_save(sess, W)
            return Result("", f"Creating Cloud SQL {sub[:-1]}...done.\nCreated {sub[:-1]} [{nm}].", 0)
        if act == "set-password" and sub == "users":
            if nm not in x["users"]:
                raise Fail("ERROR: (gcloud.sql.users.set-password) HTTPError 404: The user does not exist.")
            return Result("", "Updating Cloud SQL user...done.\nNota: actualiza el secreto en Secret Manager y reinicia las apps que lo usan.", 0)
    if sub == "backups":
        bks = P["sqlbackups"]
        if act == "list":
            x = inst(o.get("instance") or o.get("i"))
            res = _gf(o, [b for b in bks if b["instance"] == x["name"]], [("ID", "id"), ("WINDOW_START_TIME", "windowStartTime"), ("ERROR", lambda r: "-"), ("STATUS", "status"),
                                                                          ("INSTANCE", "instance")])
            if not [b for b in bks if b["instance"] == x["name"]]:
                return Result("", "Listed 0 items.\nWARNING: la instancia no tiene backups (backupConfiguration.enabled=false).", 0)
            return res
        if act == "create":
            x = inst(o.get("instance") or o.get("i"))
            _gc_deny(sess, "gcloud.sql.backups.create", "cloudsql.backupRuns.create", f"projects/{project}/instances/{x['name']}", env)
            bks.append({"id": str(1734900000000 + len(bks)), "instance": x["name"], "type": "ON_DEMAND", "status": "SUCCESSFUL", "windowStartTime": now_iso()})
            _gc_save(sess, W)
            return Result("", f"Backing up Cloud SQL instance...done.\n[https://sqladmin.googleapis.com/sql/v1beta4/projects/{project}/instances/{x['name']}] backed up.", 0)
    raise Fail(f"ERROR: (gcloud.sql) Invalid choice: '{sub} {act or ''}'.")


def _gc_kms(sess, pos, o, W, project):
    P = W["p"][project]
    env = project.replace("tienda-", "")
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    loc = o.get("location")
    if sub in ("keyrings", "keys", "encrypt", "decrypt") and not loc:
        raise Fail(f"ERROR: (gcloud.kms.{sub}) Error parsing [keyring].\nThe [keyring] resource is not properly specified.\nFailed to find attribute [location]. "
                   "The attribute can be set in the following ways:\n- provide the argument `--location` on the command line\n- set the property `kms/location`")
    rings = [r for r in P["keyrings"] if f"/locations/{loc}/" in r["name"]]
    if sub == "keyrings" and act == "list":
        return _gf(o, rings, [("NAME", "name")])
    ring = next((r for r in rings if r["name"].endswith("/" + (o.get("keyring") or "#"))), None)
    if not ring:
        raise Fail(f"ERROR: (gcloud.kms.{sub}) NOT_FOUND: KeyRing projects/{project}/locations/{loc}/keyRings/{o.get('keyring')} not found.")
    if sub == "keys":
        if act == "list":
            return _gf(o, [{"name": f"{ring['name']}/cryptoKeys/{k['name']}", "purpose": k["purpose"], "algorithm": k["primary"]["algorithm"], "protectionLevel": "SOFTWARE",
                            "primaryId": k["primary"]["name"], "primaryState": k["primary"]["state"], "rotationPeriod": k["rotationPeriod"], "nextRotationTime": k["nextRotationTime"]}
                           for k in ring["keys"]], [("NAME", "name"), ("PURPOSE", "purpose"), ("ALGORITHM", "algorithm"), ("PROTECTION_LEVEL", "protectionLevel"),
                                                    ("LABELS", lambda r: ""), ("PRIMARY_ID", "primaryId"), ("PRIMARY_STATE", "primaryState")])
        kn = pos[3] if len(pos) > 3 else None
        k = next((k for k in ring["keys"] if k["name"] == kn), None)
        if not k:
            raise Fail(f"ERROR: (gcloud.kms.keys.{act}) NOT_FOUND: CryptoKey {ring['name']}/cryptoKeys/{kn} not found.")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, {"name": f"{ring['name']}/cryptoKeys/{k['name']}", **{x: y for x, y in k.items() if x != "name"}}, None)
        if act == "update":
            _gc_deny(sess, "gcloud.kms.keys.update", "cloudkms.cryptoKeys.update", f"{ring['name']}/cryptoKeys/{kn}", env)
            if o.get("rotation-period"):
                k["rotationPeriod"] = str(int(o["rotation-period"].rstrip("d")) * 86400) + "s" if o["rotation-period"].endswith("d") else o["rotation-period"]
                k["nextRotationTime"] = o.get("next-rotation-time") or ago_iso(-86400 * 30)
            _gc_save(sess, W)
            return _gf({**o, "format": o.get("format") or "yaml"}, k, None)
        if act == "versions":
            act2 = pos[3] if len(pos) > 3 else "list"
            k = next((k for k in ring["keys"] if k["name"] == o.get("key")), None)
            if not k:
                raise Fail("ERROR: (gcloud.kms.keys.versions) NOT_FOUND: CryptoKey not found.")
            if act2 == "list":
                return _gf(o, [{"name": f"{ring['name']}/cryptoKeys/{k['name']}/cryptoKeyVersions/{v}", "state": "ENABLED" if v == k["primary"]["name"] else "DISABLED"} for v in k["versions"]],
                           [("NAME", "name"), ("STATE", "state")])
            if act2 == "create":
                _gc_deny(sess, "gcloud.kms.keys.versions.create", "cloudkms.cryptoKeyVersions.create", f"{ring['name']}/cryptoKeys/{k['name']}", env)
                nv = str(len(k["versions"]) + 1)
                k["versions"].append(nv)
                if o.get("primary"):
                    k["primary"]["name"] = nv
                _gc_save(sess, W)
                return Result("", f"Created version [{nv}].", 0)
    if sub in ("encrypt", "decrypt"):
        k = next((k for k in ring["keys"] if k["name"] == o.get("key")), None)
        if not k:
            raise Fail(f"ERROR: (gcloud.kms.{sub}) NOT_FOUND: CryptoKey {ring['name']}/cryptoKeys/{o.get('key')} not found.")
        if sess.role == "viewer":
            raise Fail(f"ERROR: (gcloud.kms.{sub}) PERMISSION_DENIED: Permission 'cloudkms.cryptoKeyVersions.useTo{sub.capitalize()}' denied on resource '{ring['name']}/cryptoKeys/{k['name']}'")
        src = o.get("plaintext-file" if sub == "encrypt" else "ciphertext-file")
        dst = o.get("ciphertext-file" if sub == "encrypt" else "plaintext-file")
        if not src or not dst:
            raise Fail(f"ERROR: (gcloud.kms.{sub}) argument --{'plaintext-file' if sub == 'encrypt' else 'ciphertext-file'} --{'ciphertext-file' if sub == 'encrypt' else 'plaintext-file'}: Must be specified.")
        import base64 as _b64
        data = sys_stdin_or_file(sess, src)
        if sub == "encrypt":
            out = "gkms1:" + project + ":" + k["name"] + ":" + _b64.b64encode(data.encode()).decode()
        else:
            if not data.startswith("gkms1:"):
                raise Fail("ERROR: (gcloud.kms.decrypt) INVALID_ARGUMENT: Decryption failed: the ciphertext is invalid.")
            _, pj, kn, b64 = data.strip().split(":", 3)
            if pj != project or kn != k["name"]:
                raise Fail("ERROR: (gcloud.kms.decrypt) INVALID_ARGUMENT: Decryption failed: the ciphertext is invalid. (¿clave o proyecto distintos de los usados al cifrar?)")
            out = _b64.b64decode(b64).decode()
        if dst == "-":
            return out
        sess.vfs.write(sess.path(dst), out, owner=sess.file_owner())
        return ""
    raise Fail(f"ERROR: (gcloud.kms) Invalid choice: '{sub} {act or ''}'.")


def sys_stdin_or_file(sess, path):
    return sess.vfs.read(sess.path(path))


def _gc_secrets(sess, pos, o, W, project, stdin):
    P = W["p"][project]
    env = project.replace("tienda-", "")
    act = pos[1] if len(pos) > 1 else None
    secs = P["secrets"]
    if act == "list":
        return _gf(o, [{"name": s_["name"], "createTime": s_["createTime"], "replication": s_["replication"], "labels": s_["labels"]} for s_ in secs],
                   [("NAME", "name.basename()"), ("CREATED", "createTime"), ("REPLICATION_POLICY", lambda r: "automatic"), ("LOCATIONS", lambda r: "-")])
    if act == "versions":
        act2 = pos[2] if len(pos) > 2 else "list"
        ver = pos[3] if len(pos) > 3 else None
        sname = o.get("secret") or (ver if act2 in ("list", "add") else None)
        s_ = next((s_ for s_ in secs if s_["short"] == sname), None)
        if not s_:
            raise Fail(f"ERROR: (gcloud.secrets.versions.{act2}) NOT_FOUND: Secret [projects/{_pnum(env)}/secrets/{sname}] not found or has no versions.")
        if act2 == "list":
            return _gf(o, [{"name": f"{s_['name']}/versions/{v['v']}", "state": v["state"], "createTime": v["createTime"]} for v in reversed(s_["versions"])],
                       [("NAME", "name.basename()"), ("STATE", "state"), ("CREATED", "createTime"), ("DESTROYED", lambda r: "-")])
        if act2 == "access":
            if sess.role == "viewer" or (sess.role == "developer" and env == "prod"):
                raise Fail(f"ERROR: (gcloud.secrets.versions.access) PERMISSION_DENIED: Permission 'secretmanager.versions.access' denied for resource "
                           f"'{s_['name']}/versions/{ver}' (or it may not exist).")
            v = [x for x in s_["versions"] if x["state"] == "ENABLED"][-1] if ver in (None, "latest") else next((x for x in s_["versions"] if x["v"] == ver), None)
            if not v:
                raise Fail(f"ERROR: (gcloud.secrets.versions.access) NOT_FOUND: Secret Version [{s_['name']}/versions/{ver}] not found.")
            if v["state"] != "ENABLED":
                raise Fail(f"ERROR: (gcloud.secrets.versions.access) FAILED_PRECONDITION: Secret Version [{s_['name']}/versions/{v['v']}] is in {v['state']} state.")
            return v["data"]
        _gc_deny(sess, f"gcloud.secrets.versions.{act2}", f"secretmanager.versions.{act2}", s_["name"], env)
        if act2 == "add":
            src = o.get("data-file")
            if not src:
                raise Fail("ERROR: (gcloud.secrets.versions.add) argument --data-file: Must be specified.")
            data = (stdin or "") if src == "-" else sess.vfs.read(sess.path(src))
            nv = str(int(s_["versions"][-1]["v"]) + 1)
            s_["versions"].append({"v": nv, "state": "ENABLED", "createTime": now_iso(), "data": data.rstrip("\n")})
            _gc_save(sess, W)
            return Result("", f"Created version [{nv}] of the secret [{sname}].\nNota: las versiones anteriores siguen ENABLED; desactívalas cuando las apps usen la nueva.", 0)
        v = next((x for x in s_["versions"] if x["v"] == ver), None)
        if not v:
            raise Fail(f"ERROR: (gcloud.secrets.versions.{act2}) NOT_FOUND: Secret Version [{s_['name']}/versions/{ver}] not found.")
        if act2 in ("disable", "enable", "destroy"):
            if v["state"] == "DESTROYED":
                raise Fail(f"ERROR: (gcloud.secrets.versions.{act2}) FAILED_PRECONDITION: Secret Version is in DESTROYED state.")
            v["state"] = {"disable": "DISABLED", "enable": "ENABLED", "destroy": "DESTROYED"}[act2]
            if act2 == "destroy":
                v["data"] = ""
            _gc_save(sess, W)
            return Result("", f"{act2.capitalize()}d version [{ver}] of the secret [{sname}].", 0)
    name = pos[2] if len(pos) > 2 else None
    s_ = next((s_ for s_ in secs if s_["short"] == name), None)
    if act == "describe":
        if not s_:
            raise Fail(f"ERROR: (gcloud.secrets.describe) NOT_FOUND: Secret [projects/{_pnum(env)}/secrets/{name}] not found.")
        return _gf({**o, "format": o.get("format") or "yaml"}, {k: v for k, v in s_.items() if k not in ("versions", "short")}, None)
    if act == "create":
        _gc_deny(sess, "gcloud.secrets.create", "secretmanager.secrets.create", f"projects/{project}", env)
        if s_:
            raise Fail(f"ERROR: (gcloud.secrets.create) ALREADY_EXISTS: Secret [projects/{_pnum(env)}/secrets/{name}] already exists.")
        s_ = {"name": f"projects/{_pnum(env)}/secrets/{name}", "short": name, "createTime": now_iso(), "replication": {"automatic": {}}, "labels": {}, "versions": []}
        if o.get("data-file"):
            data = (stdin or "") if o["data-file"] == "-" else sess.vfs.read(sess.path(o["data-file"]))
            s_["versions"].append({"v": "1", "state": "ENABLED", "createTime": now_iso(), "data": data.rstrip("\n")})
        secs.append(s_)
        _gc_save(sess, W)
        return Result("", f"Created secret [{name}]." + (f"\nCreated version [1] of the secret [{name}]." if s_["versions"] else ""), 0)
    if act == "delete":
        _gc_deny(sess, "gcloud.secrets.delete", "secretmanager.secrets.delete", f"projects/{project}/secrets/{name}", env)
        if not s_:
            raise Fail(f"ERROR: (gcloud.secrets.delete) NOT_FOUND: Secret [{name}] not found.")
        secs.remove(s_)
        _gc_save(sess, W)
        return Result("", f"Deleted secret [{name}].", 0)
    raise Fail(f"ERROR: (gcloud.secrets) Invalid choice: '{act}'.")


def _gc_log_entries(sess, project):
    env = project.replace("tienda-", "")
    cl = f"gke-{env}"
    import time as _t
    import datetime as _dt
    now_ = _t.time()
    ts = lambda s: _dt.datetime.fromtimestamp(now_ - s, _dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f000Z")  # noqa: E731
    out = []
    for p in sess.store.list("Pod", None, cl):
        ready = k8s.pod_is_ready(p)
        app = p["metadata"].get("labels", {}).get("app", p["_name"].rsplit("-", 2)[0])
        for i in range(5):
            h = int(sha(p["_name"] + str(i), 4), 16)
            err = (not ready and i % 2 == 0) or h % 23 == 0
            entry = {"insertId": sha(p["_name"] + str(i), 16), "logName": f"projects/{project}/logs/{'stderr' if err else 'stdout'}",
                     "receiveTimestamp": ts(20 + i * 120 + h % 90), "timestamp": ts(25 + i * 120 + h % 90),
                     "resource": {"type": "k8s_container", "labels": {"cluster_name": cl, "container_name": app, "location": "europe-west1", "namespace_name": p["_ns"],
                                                                     "pod_name": p["_name"], "project_id": project}},
                     "severity": "ERROR" if err else "INFO",
                     "textPayload": (f"{app}: dial tcp 10.200.{GC_ENVS.index(env)}.3:5432: connect: connection timed out" if err and h % 2 else
                                     f"{app}: upstream request timeout (504) calling payments" if err else f"{app}: GET /health 200 {h % 40}ms")}
            out.append(entry)
    for n in sess.store.list("Node", "", cl):
        out.append({"insertId": sha(n["_name"], 16), "logName": f"projects/{project}/logs/kubelet", "timestamp": ts(300), "receiveTimestamp": ts(299), "severity": "INFO",
                    "resource": {"type": "k8s_node", "labels": {"cluster_name": cl, "node_name": n["_name"], "location": "europe-west1", "project_id": project}},
                    "jsonPayload": {"MESSAGE": "Successfully probed container runtime", "SYSLOG_IDENTIFIER": "kubelet"}})
    for ts_, action, target, detail in sess.conn.execute("SELECT ts, action, target, detail FROM cmd_audit WHERE user_id=? AND cluster=? ORDER BY id DESC LIMIT 30",
                                                         (sess.uid, cl)).fetchall():
        out.append({"insertId": sha(ts_ + action, 16), "logName": f"projects/{project}/logs/cloudaudit.googleapis.com%2Factivity", "timestamp": ts_, "receiveTimestamp": ts_,
                    "severity": "NOTICE", "resource": {"type": "gke_cluster", "labels": {"cluster_name": cl, "location": "europe-west1", "project_id": project}},
                    "protoPayload": {"@type": "type.googleapis.com/google.cloud.audit.AuditLog", "methodName": action, "resourceName": target,
                                     "authenticationInfo": {"principalEmail": f"{sess.username}@tienda.example.com"}, "request": {"detail": detail}}})
    if env == "prod":
        out.append({"insertId": sha("vpn", 16), "logName": f"projects/{project}/logs/compute.googleapis.com%2Fvpn_gateway", "timestamp": ts(600), "receiveTimestamp": ts(600),
                    "severity": "WARNING", "resource": {"type": "vpn_gateway", "labels": {"gateway_id": "havpn-ew1", "region": "europe-west1", "project_id": project}},
                    "textPayload": "tun-onprem-1: IKE_SA_INIT retransmit 5 of request with message ID 0 (peer 81.44.12.2 not responding)"})
        out.append({"insertId": sha("sql", 16), "logName": f"projects/{project}/logs/cloudsql.googleapis.com%2Fpostgres.log", "timestamp": ts(900), "receiveTimestamp": ts(900),
                    "severity": "WARNING", "resource": {"type": "cloudsql_database", "labels": {"database_id": f"{project}:tienda-prod-pg", "region": "europe-west1", "project_id": project}},
                    "textPayload": "LOG:  disk usage 92% of 100GB; storage auto increase is disabled"})
    return sorted(out, key=lambda e: e["timestamp"], reverse=True)


def _gc_logging(sess, pos, o, W, project):
    act = pos[1] if len(pos) > 1 else None
    if act == "read":
        flt = pos[2] if len(pos) > 2 else ""
        ents = _gc_log_entries(sess, project)
        fr = o.get("freshness", "1d")
        m = _re.fullmatch(r"(\d+)([smhd])", fr)
        if m:
            import datetime as _dt
            lim = (_dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(seconds=int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)])).strftime("%Y-%m-%dT%H:%M:%S")
            ents = [e for e in ents if e["timestamp"][:19] >= lim]
        if flt:
            pred = _gfilter(flt)
            ents = [e for e in ents if pred(e)]
        if o.get("order") == "asc":
            ents = ents[::-1]
        ents = ents[:int(o.get("limit") or 1000)]
        o2 = {k: v for k, v in o.items() if k not in ("filter", "limit")}
        if not o2.get("format"):
            o2["format"] = "yaml"
        return _gf(o2, ents, None)
    if act == "logs" and (pos[2] if len(pos) > 2 else "") == "list":
        return "\n".join(sorted({e["logName"] for e in _gc_log_entries(sess, project)}))
    raise Fail(f"ERROR: (gcloud.logging) Invalid choice: '{act}'.")


def _gc_monitoring(sess, pos, o, W, project):
    P = W["p"][project]
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "policies":
        if act == "list":
            return _gf({**o, "format": o.get("format") or "yaml"} if not o.get("format") else o, P["policies"], None)
        pid = pos[3] if len(pos) > 3 else None
        p = next((p for p in P["policies"] if p["name"] == pid or p["name"].endswith("/" + str(pid))), None)
        if not p:
            raise Fail(f"ERROR: (gcloud.monitoring.policies.{act}) NOT_FOUND: Requested entity was not found.")
        if act == "describe":
            res = _gf({**o, "format": o.get("format") or "yaml"}, p, None)
            if not p["notificationChannels"]:
                return Result(res, "WARNING: la política no tiene canales de notificación: si salta, nadie se entera.", 0)
            return res
        if act == "update":
            _gc_deny(sess, "gcloud.monitoring.policies.update", "monitoring.alertPolicies.update", p["name"], project.replace("tienda-", ""))
            if o.get("add-notification-channels"):
                p["notificationChannels"] += o["add-notification-channels"].split(",")
            if o.get("enabled"):
                p["enabled"] = True
            if o.get("no-enabled"):
                p["enabled"] = False
            _gc_save(sess, W)
            return Result("", f"Updated alert policy [{p['name']}].", 0)
    if sub == "channels" and act == "list":
        return _gf({**o, "format": o.get("format") or "yaml"} if not o.get("format") else o, P["channels"], None)
    if sub == "uptime" and act in ("list-configs", "list"):
        return _gf(o, P["uptime"], [("DISPLAY_NAME", "displayName"), ("NAME", "name.basename()"), ("PERIOD", "period"), ("HOST", "monitoredResource.labels.host")])
    if sub == "dashboards" and act == "list":
        return _gf({**o, "format": o.get("format") or "yaml"}, [{"name": f"projects/{_pnum(project.replace('tienda-', ''))}/dashboards/{_guid(project + d)}", "displayName": d}
                                                                 for d in ("GKE - visión general", "Cloud SQL", "Tienda - SLOs")], None)
    raise Fail(f"ERROR: (gcloud.monitoring) Invalid choice: '{sub} {act or ''}'.\n(simulador) soportado: monitoring policies list|describe|update, channels list, uptime list-configs, dashboards list")


def _gc_billing(sess, pos, o, W, project):
    B = W["billing"]
    sub = pos[1] if len(pos) > 1 else None
    act = pos[2] if len(pos) > 2 else None
    if sub == "accounts" and act in ("list", "describe"):
        data = [{"name": a["name"], "displayName": a["displayName"], "open": a["open"], "masterBillingAccount": a["masterBillingAccount"]} for a in B["accounts"]]
        return _gf(o, data, [("ACCOUNT_ID", "name.basename()"), ("NAME", "displayName"), ("OPEN", "open"), ("MASTER_ACCOUNT_ID", "masterBillingAccount")])
    if sub == "projects":
        if act == "list":
            return _gf(o, [{"projectId": p, "billingAccountName": B["accounts"][0]["name"], "billingEnabled": en} for p, en in B["projects"].items()],
                       [("PROJECT_ID", "projectId"), ("BILLING_ACCOUNT_ID", "billingAccountName.basename()"), ("BILLING_ENABLED", "billingEnabled")])
        pj = pos[3] if len(pos) > 3 else None
        if pj not in B["projects"]:
            raise Fail(f"ERROR: (gcloud.billing.projects.{act}) PERMISSION_DENIED: The caller does not have permission")
        if act == "describe":
            return _gf({**o, "format": o.get("format") or "yaml"}, {"billingAccountName": B["accounts"][0]["name"] if B["projects"][pj] else "", "billingEnabled": B["projects"][pj],
                                                                     "name": f"projects/{pj}/billingInfo", "projectId": pj}, None)
        if act in ("link", "unlink"):
            if sess.role != "sre":
                raise Fail(f"ERROR: (gcloud.billing.projects.{act}) PERMISSION_DENIED: The caller does not have permission")
            if act == "unlink" and pj.startswith("tienda-") and pj in ("tienda-dev", "tienda-pre", "tienda-prod"):
                if pj == "tienda-prod":
                    raise Fail("ERROR: (gcloud.billing.projects.unlink) (simulador) desvincular la facturación de prod apaga todos sus servicios: bloqueado por política.")
            B["projects"][pj] = act == "link"
            _gc_save(sess, W)
            return _gf({**o, "format": o.get("format") or "yaml"}, {"billingAccountName": B["accounts"][0]["name"] if act == "link" else "", "billingEnabled": act == "link",
                                                                     "projectId": pj}, None)
    if sub == "budgets" and act in ("list", "describe"):
        if not o.get("billing-account"):
            raise Fail("ERROR: (gcloud.billing.budgets.list) argument --billing-account: Must be specified.")
        return _gf({**o, "format": o.get("format") or "yaml"} if not o.get("format") else o, B["budgets"], None)
    raise Fail(f"ERROR: (gcloud.billing) Invalid choice: '{sub} {act or ''}'.\n(simulador) los costes detallados se consultan con la exportación de facturación a BigQuery.")


def _gc_services(sess, pos, o, W, project):
    P = W["p"][project]
    act = pos[1] if len(pos) > 1 else "list"
    if act == "list":
        return _gf(o, [{"config": {"name": s_, "title": s_.split(".")[0].title() + " API"}} for s_ in P["services"]], [("NAME", "config.name"), ("TITLE", "config.title")])
    if act in ("enable", "disable"):
        _gc_deny(sess, f"gcloud.services.{act}", f"serviceusage.services.{act}", f"projects/{project}", project.replace("tienda-", ""))
        for s_ in pos[2:]:
            if act == "enable" and s_ not in P["services"]:
                P["services"].append(s_)
            if act == "disable":
                if s_ in ("container.googleapis.com", "compute.googleapis.com") and not o.get("force"):
                    raise Fail(f"ERROR: (gcloud.services.disable) FAILED_PRECONDITION: The service {s_} is depended on by the following active service(s) or has resources in use; "
                               "use --force if you really want to disable it.")
                P["services"] = [x for x in P["services"] if x != s_]
        _gc_save(sess, W)
        return Result("", f"Operation \"operations/acf.p2-{_pnum('dev')}-{sha(now_iso(), 8)}\" finished successfully.", 0)
    raise Fail(f"ERROR: (gcloud.services) Invalid choice: '{act}'.")


GC_EXT_GROUPS = {"compute", "iam", "storage", "sql", "kms", "secrets", "logging", "monitoring", "billing", "projects", "container", "services"}


def gc_ext(sess, args, stdin):
    if args and args[0] in ("alpha", "beta"):
        args = args[1:]
    if not args or args[0] not in GC_EXT_GROUPS:
        return NotImplemented
    pos, o = _gc_parse(args)
    g = pos[0]
    sub = pos[1] if len(pos) > 1 else None
    if g == "projects" and sub == "list":
        return NotImplemented
    if g == "container" and not ((sub == "clusters" and len(pos) > 2 and pos[2] in ("upgrade", "update", "get-server-config", "resize")) or sub == "get-server-config"
                                 or (sub == "node-pools" and len(pos) > 2 and pos[2] in ("create", "delete", "describe", "update", "rollback", "list"))):
        return NotImplemented
    st = sess.state.setdefault("gcloud", {"logged_in": False, "project": None, "account": None})
    if not st.get("logged_in"):
        raise Fail("ERROR: (gcloud) You do not currently have an active account selected.\nPlease run:\n\n  $ gcloud auth login\n\nto obtain new credentials.")
    project = o.get("project") or st.get("project")
    if not project and g not in ("billing", "projects"):
        raise Fail(f"ERROR: (gcloud.{g}) The required property [project] is not currently set.\nIt can be set on a per-command basis by re-running your command with the [--project] flag.\n\n"
                   "You may set it for your current workspace by running:\n\n  $ gcloud config set project VALUE")
    W = _gc_world(sess)
    if project and project not in W["p"]:
        raise Fail(f"ERROR: (gcloud.{g}) [{st.get('account')}] does not have permission to access projects instance [{project}] (or it may not exist)")
    if g == "container" and sub == "node-pools" and len(pos) > 2 and pos[2] == "update":
        r = _gc_container(sess, pos, o, W, project)
        return r
    if g == "secrets":
        return _gc_secrets(sess, pos, o, W, project, stdin)
    return globals()["_gc_" + g](sess, pos, o, W, project)


@command("gsutil", help="Cloud Storage (gsutil): ls, cp, mv, rm, du, mb, iam get", usage="gsutil ls gs://tienda-prod-backups/ | gsutil cp backup.sql.gz gs://tienda-dev-backups/", area=A)
def gsutil(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("gsutil: command not found", 127)
    if not args or args[0] in ("-h", "help", "--help"):
        return "Usage: gsutil [-D] [-DD] [-h header]... [-i service_account] [-m] [-o section:flag=value]... [-q] [-u user_project] [command [opts...] args...]\n" \
               "Available commands: cp, du, iam, ls, mb, mv, rm"
    st = sess.state.get("gcloud", {})
    if not st.get("logged_in"):
        raise Fail("ServiceException: 401 Anonymous caller does not have storage.objects.list access to the Google Cloud Storage bucket. Permission 'storage.objects.list' denied on "
                   "resource (or it may not exist).\n(ejecuta gcloud auth login)")
    flags = [a for a in args if a.startswith("-") and len(a) == 2]
    pos = [a for a in args if not (a.startswith("-") and len(a) == 2)]
    o = {"recursive": "-r" in flags or "-R" in flags, "long": "-l" in flags, "summarize": "-s" in flags}
    project = st.get("project") or "tienda-dev"
    W = _gc_world(sess)
    return _gc_storage(sess, pos, o, W, project, gsutil=True)
