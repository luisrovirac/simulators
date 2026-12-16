"""Clouds: az (AKS/ACR) y gcloud (GKE/Artifact Registry)."""
import json

from . import command
from .. import k8s
from ..util import Fail, Result, parse_flags, table, sha, now_iso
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
    nodes = sess.store.list("Node", "", cluster)
    prov = k8s.cluster_provider(cluster)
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
    q = o.get("query")
    if not q:
        return data
    from .obs import JQ
    q = q.strip()
    expr = q.replace("[*]", "[]").replace("[].", "[]|.")
    if q.startswith("[?"):
        raise Fail("ERROR: (simulador) usa --query sencillas tipo 'name', '[].name', 'agentPoolProfiles[0].count'")
    if not expr.startswith("."):
        expr = "." + expr if not expr.startswith("[") else "." + expr
    m = __import__("re").fullmatch(r"\.?\[\]\|\.\{(.+)\}", expr)
    if m:
        fields = [f.split(":") for f in m.group(1).split(",")]
        return [{k.strip(): d.get(v.strip()) for k, v in fields} for d in data]
    vals = list(JQ(expr).compile()(data))
    return vals if len(vals) != 1 or q.startswith("[") else vals[0]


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


@command("az", help="Azure CLI (login, aks, acr)", usage="az login | az aks list -o table | az aks get-credentials -g rg-tienda-pre -n aks-pre | az acr login -n tiendaregistry", area=A)
def az(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("az: command not found", 127)
    if not args or args[0] in ("-h", "--help"):
        return "Group\n    az\n\nSubgroups:\n    account, acr, aks, group, monitor, vm\n\nCommands:\n    login, logout, version"
    if args[0] == "version" or args[0] == "--version":
        return json.dumps({"azure-cli": "2.61.0", "azure-cli-core": "2.61.0", "extensions": {"aks-preview": "5.0.0b1"}}, indent=2)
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
        "cluster-version": ["--cluster-version"], "filter": ["--filter"]}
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
    if fmt.startswith("value("):
        fields = fmt[6:-1].split(",")
        from .obs import JQ
        rows = data if isinstance(data, list) else [data]
        return join("\t".join(" ".join(str(v) for v in JQ("." + f.strip()).compile()(r) if v is not None) for f in fields) for r in rows)
    return table(*tbl)


@command("gcloud", help="Google Cloud CLI (auth, config, container clusters, artifacts)", usage="gcloud auth login | gcloud config set project tienda-pre | gcloud container clusters get-credentials gke-pre --region europe-west1", area=A)
def gcloud(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("gcloud: command not found", 127)
    if not args or args[0] in ("-h", "--help", "help"):
        return "Usage: gcloud [optional flags] <group | command>\n  group may be: auth | config | container | artifacts | compute | projects\n  command may be: version | info"
    if args[0] in ("version", "--version"):
        return "Google Cloud SDK 480.0.0\nbq 2.1.5\ncore 2024.06.14\ngke-gcloud-auth-plugin 0.5.8\nkubectl 1.29.5"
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
    if g in ("compute", "logging"):
        return "(simulador) usa los comandos de container/kubectl; compute/logging no están modelados"
    raise Fail(f"ERROR: (gcloud) Invalid choice: '{g}'.\nMaybe you meant:\n  gcloud container clusters list")
