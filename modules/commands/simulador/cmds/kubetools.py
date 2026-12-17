"""kustomize, kubectx, kubens, k9s, stern, helm."""
import posixpath
import re

import yaml

from . import command
from .. import k8s, kustomize as kz
from ..util import Fail, Result, parse_flags, table, age, ago_iso
from .linux import join

A = "Kubernetes / Kustomize"


def _kfile(sess, d):
    p = kz.find_kfile(sess.vfs, d)
    if not p:
        raise Fail(f"Error: Missing kustomization file 'kustomization.yaml'.")
    return p, yaml.safe_load(sess.vfs.read(p)) or {}


def _save(sess, p, k):
    sess.vfs.write(p, yaml.safe_dump(k, sort_keys=False), owner=sess.file_owner())


@command("kustomize", help="Construye/edita overlays", usage="kustomize build DIR | kustomize edit set image repo=repo:tag | kustomize edit add resource x.yaml", area=A)
def kustomize(sess, args, stdin):
    if not args or args[0] in ("-h", "--help"):
        return "Usage:\n  kustomize build [DIR]\n  kustomize edit set image NAME=NEWNAME:TAG\n  kustomize edit set namespace NS\n  kustomize edit add resource FILE\n  kustomize edit add label k:v\n  kustomize create --autodetect\n  kustomize version"
    sub = args[0]
    if sub == "version":
        return "v5.4.1"
    if sub == "build":
        pos, o, _ = parse_flags(args[1:], values={"o": ["-o", "--output"], "load-restrictor": ["--load-restrictor"]},
                                bools={"enable-helm": ["--enable-helm"]}, cmd="kustomize")
        d = sess.path(pos[0] if pos else ".")
        out = kz.dump(kz.build(sess.vfs, d))
        if o["o"]:
            sess.vfs.write(sess.path(o["o"]), out, owner=sess.file_owner())
            return ""
        return out
    if sub == "create":
        p = posixpath.join(sess.cwd, "kustomization.yaml")
        if sess.vfs.exists(p):
            raise Fail("Error: kustomization file already exists")
        res = [n for n in sess.vfs.listdir(sess.cwd) if n.endswith((".yaml", ".yml"))] if "--autodetect" in args else []
        _save(sess, p, {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization", "resources": res})
        return ""
    if sub == "edit":
        if len(args) < 3:
            raise Fail("Error: please specify one of: add, set, remove, fix")
        verb, what, rest = args[1], args[2], args[3:]
        p, k = _kfile(sess, sess.cwd)
        if verb == "set" and what == "image":
            if not rest:
                raise Fail("Error: no image specified")
            for spec in rest:
                m = re.fullmatch(r"([^=]+?)(?:=([^:@]+(?::\d+/[^:@]+)?))?(?::([\w.\-]+))?(?:@(sha256:\w+))?", spec)
                if not m or not (m.group(2) or m.group(3) or m.group(4)):
                    raise Fail(f"Error: invalid format of image, use one of the following options:\n- <image>=<newimage>:<newtag>\n- <image>=<newimage>@<digest>\n- <image>:<newtag>")
                name = m.group(1)
                imgs = k.setdefault("images", [])
                entry = next((i for i in imgs if i.get("name") == name), None)
                if not entry:
                    entry = {"name": name}
                    imgs.append(entry)
                if m.group(2) and m.group(2) != name:
                    entry["newName"] = m.group(2)
                if m.group(3):
                    entry["newTag"] = m.group(3)
                if m.group(4):
                    entry["digest"] = m.group(4)
            _save(sess, p, k)
            return ""
        if verb == "set" and what == "namespace":
            if not rest:
                raise Fail("Error: must specify exactly one namespace value")
            k["namespace"] = rest[0]
            _save(sess, p, k)
            return ""
        if verb == "set" and what == "replicas":
            for spec in rest:
                name, _, cnt = spec.partition("=")
                if not cnt.isdigit():
                    raise Fail(f"Error: invalid replicas format {spec}, use NAME=COUNT")
                reps = k.setdefault("replicas", [])
                e = next((r for r in reps if r["name"] == name), None)
                if e:
                    e["count"] = int(cnt)
                else:
                    reps.append({"name": name, "count": int(cnt)})
            _save(sess, p, k)
            return ""
        if verb == "add" and what in ("resource", "resources"):
            for r in rest:
                full = posixpath.normpath(posixpath.join(sess.cwd, r))
                if not sess.vfs.exists(full):
                    raise Fail(f"Error: {r} has no match: must build at directory: not a valid directory")
                res = k.setdefault("resources", [])
                if r in res:
                    raise Fail(f"Error: resource {r} already in kustomization file")
                res.append(r)
            _save(sess, p, k)
            return ""
        if verb == "add" and what in ("label", "commonLabel", "annotation"):
            for spec in rest:
                if ":" not in spec:
                    raise Fail("Error: label must be in key:value format")
                kk, vv = spec.split(":", 1)
                if what == "annotation":
                    k.setdefault("commonAnnotations", {})[kk] = vv
                else:
                    k.setdefault("labels", [{"pairs": {}}])[0].setdefault("pairs", {})[kk] = vv
            _save(sess, p, k)
            return ""
        if verb == "add" and what == "configmap":
            pos, o, _ = parse_flags(rest, multi={"from-literal": ["--from-literal"]}, cmd="kustomize")
            if not pos:
                raise Fail("Error: a configmap name is required")
            k.setdefault("configMapGenerator", []).append({"name": pos[0], "literals": o["from-literal"]})
            _save(sess, p, k)
            return ""
        if verb == "remove" and what == "resource":
            res = k.get("resources", [])
            for r in rest:
                if r not in res:
                    raise Fail(f"Error: resource {r} not found")
                res.remove(r)
            _save(sess, p, k)
            return ""
        raise Fail(f"Error: unknown command \"{verb} {what}\" for \"kustomize edit\"")
    raise Fail(f'Error: unknown command "{sub}" for "kustomize"')


@command("kubectx", help="Lista/cambia de contexto", usage="kubectx [contexto] | kubectx -", area=A)
def kubectx(sess, args, stdin):
    from .kubectl import k_config
    st = sess.state
    if not args:
        return join(("\033[33m" + c_ + "\033[0m") if c_ == st["current_context"] else c_ for c_ in st["contexts"])
    if args[0] == "-c":
        return st["current_context"]
    if args[0] == "-":
        prev = st.get("prev_context")
        if not prev:
            raise Fail("error: no previous context found")
        args = [prev]
    st["prev_context"] = st["current_context"]
    r = k_config(sess, ["use-context", args[0]], stdin)
    return f'✔ Switched to context "{args[0]}".' if isinstance(r, str) else r


@command("kubens", help="Lista/cambia de namespace por defecto", usage="kubens [namespace]", area=A)
def kubens(sess, args, stdin):
    cluster = sess.require_context()
    nss = [n["_name"] for n in sess.store.list("Namespace", "", cluster)]
    cur = sess.namespace()
    if not args:
        return join(("\033[33m" + n + "\033[0m") if n == cur else n for n in nss)
    if args[0] == "-c":
        return cur
    if args[0] not in nss:
        raise Fail(f'error: no namespace exists with name "{args[0]}"')
    sess.state.setdefault("ns_by_ctx", {})[cluster] = args[0]
    sess.save()
    from ..seed import write_kubeconfig
    write_kubeconfig(sess.wvfs(), sess.username, sess.state)
    return f'Context "{cluster}" modified.\nActive namespace is "{args[0]}".'


@command("k9s", help="UI de terminal para Kubernetes (resumen en el simulador)", area=A)
def k9s(sess, args, stdin):
    from .kubectl import k_get
    cluster = sess.require_context()
    r = k_get(sess, ["pods", "-A"], stdin)
    body = r.out if isinstance(r, Result) else r
    return f" Context: {cluster}   Cluster: {cluster}   User: {sess.username}   K9s Rev: v0.32.4\n" \
           f" (simulador: vista estática de <pods>; k9s real es interactivo)\n\n{body}"


@command("stern", help="Logs de múltiples pods por patrón", usage="stern <regex> [-n ns] [--tail N] [-A]", area=A)
def stern(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--namespace"], "tail": ["--tail"], "context": ["--context"], "selector": ["-l", "--selector"],
                                          "c": ["-c", "--container"], "since": ["-s", "--since"]},
                            bools={"A": ["-A", "--all-namespaces"], "timestamps": ["-t", "--timestamps"]}, cmd="stern")
    from .kubectl import pod_logs
    cluster = sess.require_context(o["context"])
    ns = o["n"] or sess.namespace(cluster)
    if not pos and not o["selector"]:
        raise Fail("Error: requires exactly 1 arg(s), only received 0")
    rx = re.compile(pos[0]) if pos else re.compile(".")
    pods = sess.store.list("Pod", None if o["A"] else ns, cluster)
    sel = k8s.parse_selector(o["selector"])
    out = []
    colors = ["36", "35", "33", "32", "34"]
    for i, p in enumerate(p for p in pods if rx.search(p["_name"]) and k8s.selector_match(p["metadata"].get("labels", {}), sel)):
        try:
            lines = pod_logs(sess, cluster, p, p["spec"]["containers"][0]["name"])
        except Fail as e:
            out.append(f"\033[{colors[i % 5]}m{p['_name']}\033[0m {e.msg}")
            continue
        if o["tail"]:
            lines = lines[-int(o["tail"]):]
        out += [f"\033[{colors[i % 5]}m{p['_name']}\033[0m \033[90m{p['spec']['containers'][0]['name']}\033[0m {l}" for l in lines]
    if not out:
        return Result("", f"(no hay pods que coincidan con '{pos[0] if pos else o['selector']}' en {ns})", 0)
    return join(out)


HELM_RELEASES = {
    "aks": [("ingress-nginx", "ingress-nginx", "ingress-nginx-4.10.0", "1.10.0", 4), ("cert-manager", "cert-manager", "cert-manager-v1.14.4", "v1.14.4", 2),
            ("kube-prometheus-stack", "monitoring", "kube-prometheus-stack-58.2.1", "v0.73.2", 7), ("loki", "monitoring", "loki-5.47.2", "2.9.6", 3)],
    "gke": [("rabbitmq", "data", "rabbitmq-14.0.1", "3.13.1", 3), ("mongodb", "data", "mongodb-15.1.4", "7.0.8", 2)],
    "eks": [("aws-load-balancer-controller", "kube-system", "aws-load-balancer-controller-1.8.1", "v2.8.1", 3), ("cert-manager", "cert-manager", "cert-manager-v1.14.5", "v1.14.5", 2),
            ("external-dns", "kube-system", "external-dns-1.14.5", "0.14.2", 2), ("operator", "apigee-system", "apigee-operator-1.12.1", "1.12.1", 4),
            ("datastore", "apigee", "apigee-datastore-1.12.1", "1.12.1", 4), ("tienda-apis", "apigee", "apigee-org-1.12.1", "1.12.1", 6)],
}


@command("helm", help="Gestor de charts de Kubernetes", usage="helm list -A | helm status R -n ns | helm history R -n ns | helm get values R -n ns | helm repo list", area=A)
def helm(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--namespace"], "kube-context": ["--kube-context"], "f": ["-f", "--values"], "version": ["--version"],
                                          "o": ["-o", "--output"], "set": ["--set"], "revision": ["--revision"]},
                            bools={"A": ["-A", "--all-namespaces"], "install": ["-i", "--install"], "dry-run": ["--dry-run"], "atomic": ["--atomic"],
                                   "wait": ["--wait"], "all": ["-a", "--all"], "create-namespace": ["--create-namespace"]}, cmd="helm")
    if not pos:
        return "The Kubernetes package manager\n\nUsage:\n  helm [command]\n\nAvailable Commands: list, status, history, get, repo, search, upgrade, rollback, template, lint, uninstall, version"
    cluster = sess.require_context(o["kube-context"])
    prov = k8s.cluster_provider(cluster)
    ns = o["n"] or sess.namespace(cluster)
    rels = sess.state.setdefault("helm", {}).setdefault(cluster, [list(r) for r in HELM_RELEASES.get(prov, [])])
    sub = pos[0]
    if sub == "version":
        return 'version.BuildInfo{Version:"v3.14.4", GitCommit:"81c902a1", GoVersion:"go1.21.9"}'
    if sub in ("list", "ls"):
        rows = [[r[0], r[1], r[4], ago_iso(86400 * 9)[:19].replace("T", " ") + " +0000 UTC", "deployed", r[2], r[3]] for r in rels if o["A"] or r[1] == ns]
        return table(["NAME", "NAMESPACE", "REVISION", "UPDATED", "STATUS", "CHART", "APP VERSION"], rows, "\t")
    def find(name):
        r = next((r for r in rels if r[0] == name and (r[1] == ns)), None)
        if not r:
            raise Fail(f"Error: release: not found" if sub != "history" else f"Error: release: not found")
        return r
    if sub == "status":
        r = find(pos[1] if len(pos) > 1 else "")
        return f"NAME: {r[0]}\nLAST DEPLOYED: {ago_iso(86400 * 9)}\nNAMESPACE: {r[1]}\nSTATUS: deployed\nREVISION: {r[4]}\nTEST SUITE: None"
    if sub == "history":
        r = find(pos[1] if len(pos) > 1 else "")
        rows = [[i, ago_iso(86400 * (30 - i * 5))[:19], "superseded" if i < r[4] else "deployed", r[2], r[3], "Upgrade complete" if i > 1 else "Install complete"] for i in range(1, r[4] + 1)]
        return table(["REVISION", "UPDATED", "STATUS", "CHART", "APP VERSION", "DESCRIPTION"], rows, "\t")
    if sub == "get":
        if len(pos) < 3:
            raise Fail("Error: requires (values|manifest|notes|all) RELEASE")
        r = find(pos[2])
        if pos[1] == "values":
            return f"USER-SUPPLIED VALUES:\ncontroller:\n  replicaCount: 2\n  resources:\n    requests:\n      cpu: 100m\n      memory: 90Mi\n" if r[0] == "ingress-nginx" else "USER-SUPPLIED VALUES:\nnull"
        return f"# Source: {r[2]}/templates/...\n(simulador: manifiesto omitido)"
    if sub == "repo":
        if len(pos) > 1 and pos[1] == "list":
            return table(["NAME", "URL"], [["ingress-nginx", "https://kubernetes.github.io/ingress-nginx"], ["jetstack", "https://charts.jetstack.io"],
                                           ["prometheus-community", "https://prometheus-community.github.io/helm-charts"], ["grafana", "https://grafana.github.io/helm-charts"],
                                           ["bitnami", "https://charts.bitnami.com/bitnami"]], "\t")
        if len(pos) > 1 and pos[1] == "update":
            return "Hang tight while we grab the latest from your chart repositories...\nUpdate Complete. ⎈Happy Helming!⎈"
        if len(pos) > 1 and pos[1] == "add":
            return f'"{pos[2] if len(pos) > 2 else "repo"}" has been added to your repositories'
        raise Fail("Error: requires (add|list|update|remove)")
    if sub == "search":
        return table(["NAME", "CHART VERSION", "APP VERSION", "DESCRIPTION"], [["ingress-nginx/ingress-nginx", "4.10.1", "1.10.1", "Ingress controller for Kubernetes using NGINX"],
                                                                              ["bitnami/rabbitmq", "14.1.0", "3.13.2", "RabbitMQ is an open source general-purpose message broker"]], "\t")
    if sub in ("upgrade", "install", "rollback", "uninstall"):
        sess.can_write(cluster, sub, "releases")
        if len(pos) < 2:
            raise Fail(f"Error: \"helm {sub}\" requires at least 1 argument")
        if sub == "rollback":
            r = find(pos[1])
            if r[4] < 2:
                raise Fail("Error: no revision to rollback to")
            r[4] += 1
            sess.save()
            return "Rollback was a success! Happy Helming!"
        if sub == "uninstall":
            r = find(pos[1])
            from .kubectl import confirm_prod
            confirm_prod(sess, cluster, f"desinstalar la release {pos[1]}")
            rels.remove(r)
            sess.save()
            return f'release "{pos[1]}" uninstalled'
        name = pos[1]
        r = next((r for r in rels if r[0] == name and r[1] == ns), None)
        if not r and sub == "upgrade" and not o["install"]:
            raise Fail(f'Error: UPGRADE FAILED: "{name}" has no deployed releases')
        if o["dry-run"]:
            return f"Release \"{name}\" will be {'upgraded' if r else 'installed'} (dry run)."
        if r:
            r[4] += 1
        else:
            rels.append([name, ns, f"{pos[2].split('/')[-1] if len(pos) > 2 else name}-1.0.0", "1.0.0", 1])
        sess.save()
        return f"Release \"{name}\" has been {'upgraded' if r else 'installed'}. Happy Helming!\nNAME: {name}\nNAMESPACE: {ns}\nSTATUS: deployed\nREVISION: {r[4] if r else 1}"
    if sub in ("template", "lint"):
        return "==> Linting .\n[INFO] Chart.yaml: icon is recommended\n\n1 chart(s) linted, 0 chart(s) failed" if sub == "lint" else "(simulador) helm template: sin charts locales"
    raise Fail(f'Error: unknown command "{sub}" for "helm"')
