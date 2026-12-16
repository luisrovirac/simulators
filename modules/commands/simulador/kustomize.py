"""Motor Kustomize simplificado: resources, namespace, labels/commonLabels, images, replicas,
patches (strategic merge por fichero o inline), patchesStrategicMerge, configMapGenerator,
secretGenerator, namePrefix/nameSuffix, generatorOptions."""
import copy
import posixpath

import yaml

from .util import Fail, deep_merge, b64e, short_hash

KFILES = ("kustomization.yaml", "kustomization.yml", "Kustomization")


def find_kfile(vfs, d):
    for f in KFILES:
        p = posixpath.join(d, f)
        if vfs.isfile(p):
            return p
    return None


def load_yaml_docs(text, src="<stdin>"):
    try:
        docs = [d for d in yaml.safe_load_all(text) if d is not None]
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        where = f" (línea {mark.line + 1}, columna {mark.column + 1})" if mark else ""
        raise Fail(f"error: error parsing {src}: error converting YAML to JSON: {getattr(e, 'problem', e)}{where}")
    out = []
    for d in docs:
        if not isinstance(d, dict):
            raise Fail(f"error: error parsing {src}: el documento YAML no es un objeto")
        if d.get("kind") == "List":
            out.extend(d.get("items", []))
        else:
            out.append(d)
    return out


def build(vfs, d, _seen=None):
    _seen = _seen or set()
    if d in _seen:
        raise Fail(f"Error: cycle detected in kustomization at {d}")
    _seen.add(d)
    if not vfs.isdir(d):
        raise Fail(f"Error: must build at directory: not a valid directory: evalsymlink failure on '{d}' : lstat {d}: no such file or directory")
    kf = find_kfile(vfs, d)
    if not kf:
        raise Fail(f"Error: unable to find one of 'kustomization.yaml', 'kustomization.yml' or 'Kustomization' in directory '{d}'")
    try:
        k = yaml.safe_load(vfs.read(kf)) or {}
    except yaml.YAMLError as e:
        raise Fail(f"Error: invalid Kustomization: {e}")
    if not isinstance(k, dict):
        raise Fail("Error: invalid Kustomization: no es un mapa YAML")
    allowed = {"apiVersion", "kind", "resources", "bases", "namespace", "namePrefix", "nameSuffix", "labels",
               "commonLabels", "commonAnnotations", "images", "replicas", "patches", "patchesStrategicMerge",
               "configMapGenerator", "secretGenerator", "generatorOptions", "components"}
    unknown = set(k) - allowed
    if unknown:
        raise Fail(f"Error: invalid Kustomization: json: unknown field \"{sorted(unknown)[0]}\"")
    objs = []
    for res in (k.get("resources") or []) + (k.get("bases") or []):
        p = posixpath.normpath(posixpath.join(d, res))
        if vfs.isdir(p):
            objs.extend(build(vfs, p, set(_seen)))
        elif vfs.isfile(p):
            objs.extend(load_yaml_docs(vfs.read(p), p))
        else:
            raise Fail(f"Error: accumulating resources: accumulation err='accumulating resources from '{res}': "
                       f"evalsymlink failure on '{p}' : lstat {p}: no such file or directory'")
    gen_opts = k.get("generatorOptions") or {}
    renames = {}
    for kind_, key in (("ConfigMap", "configMapGenerator"), ("Secret", "secretGenerator")):
        for g in k.get(key) or []:
            gen = _generate(vfs, d, g, kind_, gen_opts)
            behavior = g.get("behavior", "create")
            existing = [o for o in objs if o.get("kind") == kind_ and o["metadata"]["name"] == g["name"]]
            if behavior == "merge" and existing:
                existing[0].setdefault("data", {}).update(gen.get("data", {}))
                continue
            if behavior == "replace" and existing:
                objs.remove(existing[0])
            objs.append(gen)
            if gen["metadata"]["name"] != g["name"]:
                renames[(kind_, g["name"])] = gen["metadata"]["name"]
    if renames:
        for o in objs:
            for ctr in _containers(o):
                for ref in ctr.get("envFrom") or []:
                    for kk, kind_ in (("configMapRef", "ConfigMap"), ("secretRef", "Secret")):
                        if kk in ref and (kind_, ref[kk].get("name")) in renames:
                            ref[kk]["name"] = renames[(kind_, ref[kk]["name"])]
                for e in ctr.get("env") or []:
                    vf = e.get("valueFrom") or {}
                    for kk, kind_ in (("configMapKeyRef", "ConfigMap"), ("secretKeyRef", "Secret")):
                        if kk in vf and (kind_, vf[kk].get("name")) in renames:
                            vf[kk]["name"] = renames[(kind_, vf[kk]["name"])]
    # patches
    for p in k.get("patchesStrategicMerge") or []:
        objs = _apply_patch(objs, _load_patch(vfs, d, p))
    for p in k.get("patches") or []:
        if isinstance(p, str):
            patch_docs = _load_patch(vfs, d, p)
            target = None
        elif isinstance(p, dict):
            if "path" in p:
                patch_docs = _load_patch(vfs, d, p["path"])
            elif "patch" in p:
                patch_docs = load_yaml_docs(p["patch"], "patch") if not p["patch"].lstrip().startswith("- op") else []
                if not patch_docs:
                    objs = _apply_json6902(objs, yaml.safe_load(p["patch"]), p.get("target") or {})
                    continue
            else:
                raise Fail("Error: invalid patch: requiere 'path' o 'patch'")
            target = p.get("target")
        else:
            raise Fail("Error: invalid patch")
        objs = _apply_patch(objs, patch_docs, target)
    # nombres
    if k.get("namePrefix") or k.get("nameSuffix"):
        for o in objs:
            o["metadata"]["name"] = f"{k.get('namePrefix', '')}{o['metadata']['name']}{k.get('nameSuffix', '')}"
    if k.get("namespace"):
        for o in objs:
            if o.get("kind") not in ("Namespace", "Node", "ClusterRole", "ClusterRoleBinding"):
                o.setdefault("metadata", {})["namespace"] = k["namespace"]
    labels = dict(k.get("commonLabels") or {})
    for entry in k.get("labels") or []:
        pairs = entry.get("pairs") or {}
        for o in objs:
            o.setdefault("metadata", {}).setdefault("labels", {}).update(pairs)
            if entry.get("includeTemplates") or entry.get("includeSelectors"):
                tpl = o.get("spec", {}).get("template", {})
                if tpl:
                    tpl.setdefault("metadata", {}).setdefault("labels", {}).update(pairs)
            if entry.get("includeSelectors") and o.get("spec", {}).get("selector", {}).get("matchLabels") is not None:
                o["spec"]["selector"]["matchLabels"].update(pairs)
    if labels:
        for o in objs:
            o.setdefault("metadata", {}).setdefault("labels", {}).update(labels)
            tpl = o.get("spec", {}).get("template")
            if tpl:
                tpl.setdefault("metadata", {}).setdefault("labels", {}).update(labels)
            sel = o.get("spec", {}).get("selector")
            if isinstance(sel, dict) and "matchLabels" in sel:
                sel["matchLabels"].update(labels)
            elif o.get("kind") == "Service" and isinstance(sel, dict):
                sel.update(labels)
    if k.get("commonAnnotations"):
        for o in objs:
            o.setdefault("metadata", {}).setdefault("annotations", {}).update(k["commonAnnotations"])
    for img in k.get("images") or []:
        name = img.get("name")
        if not name:
            raise Fail("Error: invalid Kustomization: images[].name es obligatorio")
        for o in objs:
            for ctr in _containers(o):
                repo = ctr.get("image", "").rsplit(":", 1)[0] if ":" in ctr.get("image", "").rsplit("/", 1)[-1] else ctr.get("image", "")
                if repo == name:
                    new_repo = img.get("newName", repo)
                    if "digest" in img:
                        ctr["image"] = f"{new_repo}@{img['digest']}"
                    else:
                        tag = img.get("newTag") or (ctr["image"].rsplit(":", 1)[1] if ":" in ctr["image"].rsplit("/", 1)[-1] else "latest")
                        ctr["image"] = f"{new_repo}:{tag}"
    for rep in k.get("replicas") or []:
        found = False
        for o in objs:
            if o.get("metadata", {}).get("name") == rep.get("name") and o.get("kind") in ("Deployment", "StatefulSet", "ReplicaSet"):
                o.setdefault("spec", {})["replicas"] = int(rep.get("count", 1))
                found = True
        if not found:
            raise Fail(f"Error: replicas: no se encontró ningún workload llamado '{rep.get('name')}'")
    return objs


def _containers(o):
    try:
        return o["spec"]["template"]["spec"]["containers"]
    except (KeyError, TypeError):
        try:
            return o["spec"]["jobTemplate"]["spec"]["template"]["spec"]["containers"]
        except (KeyError, TypeError):
            return []


def _load_patch(vfs, d, rel):
    p = posixpath.normpath(posixpath.join(d, rel))
    if not vfs.isfile(p):
        raise Fail(f"Error: trouble configuring builtin PatchTransformer: failed to get the patch file from path({rel}): open {p}: no such file or directory")
    return load_yaml_docs(vfs.read(p), p)


def _apply_patch(objs, patches, target=None):
    for patch in patches:
        pk, pn = patch.get("kind"), patch.get("metadata", {}).get("name")
        hit = False
        for i, o in enumerate(objs):
            if target:
                if target.get("kind") and o.get("kind") != target["kind"]:
                    continue
                if target.get("name") and o["metadata"].get("name") != target["name"]:
                    continue
            else:
                if o.get("kind") != pk or o["metadata"].get("name") != pn:
                    continue
            body = {k: v for k, v in patch.items() if k not in ("apiVersion", "kind")}
            body["metadata"] = {k: v for k, v in (patch.get("metadata") or {}).items() if k not in ("name", "namespace")}
            objs[i] = deep_merge(o, body)
            hit = True
        if not hit:
            raise Fail(f"Error: no matches for Id {pk}.v1.[noGrp]/{pn}.[noNs]; failed to find unique target for patch {pk}/{pn}")
    return objs


def _apply_json6902(objs, ops, target):
    for i, o in enumerate(objs):
        if target.get("kind") and o.get("kind") != target["kind"]:
            continue
        if target.get("name") and o["metadata"].get("name") != target["name"]:
            continue
        o = copy.deepcopy(o)
        for op in ops or []:
            path = [p.replace("~1", "/").replace("~0", "~") for p in op["path"].strip("/").split("/")]
            cur = o
            for part in path[:-1]:
                cur = cur[int(part)] if isinstance(cur, list) else cur.setdefault(part, {})
            last = path[-1]
            if op["op"] in ("replace", "add"):
                if isinstance(cur, list):
                    if last == "-":
                        cur.append(op["value"])
                    else:
                        cur.insert(int(last), op["value"]) if op["op"] == "add" else cur.__setitem__(int(last), op["value"])
                else:
                    cur[last] = op["value"]
            elif op["op"] == "remove":
                if isinstance(cur, list):
                    cur.pop(int(last))
                else:
                    cur.pop(last, None)
        objs[i] = o
    return objs


def _generate(vfs, d, g, kind, gen_opts):
    name = g.get("name")
    if not name:
        raise Fail(f"Error: {kind.lower()}Generator sin 'name'")
    data = {}
    for lit in g.get("literals") or []:
        if "=" not in lit:
            raise Fail(f"Error: invalid literal '{lit}': debe ser CLAVE=VALOR")
        kk, vv = lit.split("=", 1)
        data[kk] = vv
    for f in g.get("files") or []:
        key, _, rel = f.partition("=") if "=" in f else (posixpath.basename(f), "", f)
        p = posixpath.normpath(posixpath.join(d, rel))
        data[key] = vfs.read(p, "kustomize")
    for f in g.get("envs") or []:
        p = posixpath.normpath(posixpath.join(d, f))
        for line in vfs.read(p, "kustomize").splitlines():
            if line.strip() and not line.startswith("#") and "=" in line:
                kk, vv = line.split("=", 1)
                data[kk.strip()] = vv.strip()
    obj = {"apiVersion": "v1", "kind": kind, "metadata": {"name": name}}
    if g.get("namespace"):
        obj["metadata"]["namespace"] = g["namespace"]
    if kind == "Secret":
        obj["type"] = g.get("type", "Opaque")
        obj["data"] = {k: b64e(v) for k, v in data.items()}
    else:
        obj["data"] = data
    if not (gen_opts.get("disableNameSuffixHash") or (g.get("options") or {}).get("disableNameSuffixHash")):
        obj["metadata"]["name"] = f"{name}-{short_hash(data, 10)}"
    return obj


def dump(objs):
    return "---\n".join(yaml.safe_dump(o, sort_keys=False, default_flow_style=False) for o in objs)
