"""Sincronización del terminal con los portales desplegados ("Azure desplegado" y "Google Cloud desplegado").

El terminal simula la empresa Tienda (aks-dev/pre/prod en rg-tienda-<entorno>, gke-dev/pre/prod en los proyectos
tienda-<entorno>). Los portales desplegados tienen esos mismos recursos en el mundo del usuario sombra
(core/worlds.mjs): tenant_id en az_* y user_id en gcp_*. Antes de cada comando se traen los cambios hechos en los
portales y después se llevan los del terminal, comparando con la última foto sincronizada (state["portal_sync"]):

  AKS  <->  az_resources (Microsoft.ContainerService/managedClusters): nodos, versión de Kubernetes y encendido/apagado;
            además, terminal -> portal: grupos de nodos y pods por namespace.
  GKE  <->  gcp_resources (gke.clusters): nodos y versión; gke.workloads: réplicas (en los dos sentidos), imagen y
            altas/bajas de Deployments y StatefulSets (terminal -> portal).

Si los dos lados cambiaron lo mismo, gana el terminal. Nada de esto se ejecuta si el portal aún no se ha abierto
(sus tablas o su mundo no existen todavía).
"""
import json
import sqlite3
import uuid

from .util import now_iso

ENVS = ("dev", "pre", "prod")
AKS_TYPE = "Microsoft.ContainerService/managedClusters"
SUB = "8f3c2b1a-0000-4c1d-9e7a-1234567890ab"
SYSTEM_NS = {"kube-system", "kube-public", "kube-node-lease"}
WL_KINDS = ("Deployment", "StatefulSet")
SYNC_ACTOR = "kubectl (terminal)"


def _q(conn, sql, args=()):
    try:
        return conn.execute(sql, args).fetchall()
    except sqlite3.OperationalError:  # el portal todavía no ha creado sus tablas
        return []


def _snap(sess):
    return sess.state.setdefault("portal_sync", {"az": {}, "gke": {}, "wl": {}})


# ------------------------------------------------------------------ lectura de cada lado
def _term_aks(a):
    pools = a.get("agentPoolProfiles") or []
    return {"count": sum(int(p.get("count") or 0) for p in pools), "version": a.get("kubernetesVersion"),
            "power": a.get("powerState") or "Running"}


def _portal_aks(row):
    props = json.loads(row["properties"] or "{}")
    pools = props.get("nodePools") or []
    count = sum(int(p.get("count") or 0) for p in pools) if pools else int(props.get("nodeCount") or 0)
    return props, {"count": count, "version": props.get("kubernetesVersion"),
                   "power": "Stopped" if row["status"] == "Stopped" else "Running"}


def _term_gke(g):
    pool = (g.get("nodePools") or [{}])[0]
    return {"count": int(pool.get("nodeCount") or 0), "version": g.get("currentMasterVersion")}


def _portal_gke(row):
    data = json.loads(row["data"] or "{}")
    return data, {"count": int(data.get("num_nodes") or 0), "version": data.get("version")}


def _az_rows(conn, tid):
    rows = _q(conn, "SELECT id, name, properties, status FROM az_resources WHERE tenant_id=? AND type=? AND name IN ('aks-dev','aks-pre','aks-prod')",
              (tid, AKS_TYPE))
    return {r[1]: {"id": r[0], "name": r[1], "properties": r[2], "status": r[3]} for r in rows}


def _gke_rows(conn, gid):
    rows = _q(conn, "SELECT id, project_id, name, data FROM gcp_resources WHERE user_id=? AND type='gke.clusters' "
                    "AND name IN ('gke-dev','gke-pre','gke-prod') AND project_id = 'tienda-' || substr(name, 5)", (gid,))
    return {r[2]: {"id": r[0], "project": r[1], "name": r[2], "data": r[3]} for r in rows}


def _wl_rows(conn, gid):
    rows = _q(conn, "SELECT id, project_id, name, data, created_by FROM gcp_resources WHERE user_id=? AND type='gke.workloads' "
                    "AND project_id IN ('tienda-dev','tienda-pre','tienda-prod')", (gid,))
    out = {}
    for rid, pid, name, data, by in rows:
        d = json.loads(data or "{}")
        out[f"{d.get('cluster')}/{d.get('namespace')}/{name}"] = {"id": rid, "project": pid, "name": name, "data": d, "by": by}
    return out


def _term_workloads(store, cluster):
    out = {}
    for kind in WL_KINDS:
        for w in store.list(kind, None, cluster):
            if w["_ns"] in SYSTEM_NS:
                continue
            cs = (((w.get("spec") or {}).get("template") or {}).get("spec") or {}).get("containers") or [{}]
            out[f"{cluster}/{w['_ns']}/{w['_name']}"] = {"kind": kind, "ns": w["_ns"], "name": w["_name"],
                                                          "replicas": int((w.get("spec") or {}).get("replicas", 1) or 0),
                                                          "image": cs[0].get("image", "")}
    return out


# ------------------------------------------------------------------ portal -> terminal
def pull(sess, cfg):
    """Aplica en el terminal lo que se haya cambiado en los portales desde la última sincronización."""
    from .cmds.cloud import _resize_nodes
    conn, store, snap, changed = sess.conn, sess.store, _snap(sess), 0
    if cfg.get("az"):
        for name, row in _az_rows(conn, cfg["az"]).items():
            last = snap["az"].get(name)
            a = store.get("cloud.aks", name)
            if not last or not a:
                continue
            _, p = _portal_aks(row)
            before = changed
            if p["count"] != last["count"] and p["count"] >= 1:
                pools = a.get("agentPoolProfiles") or []
                if pools:
                    others = sum(int(x.get("count") or 0) for x in pools[1:])
                    pools[0]["count"] = max(1, p["count"] - others)
                _resize_nodes(sess, name, sum(int(x.get("count") or 0) for x in pools) or p["count"])
                changed += 1
            if p["version"] and p["version"] != last["version"]:
                a["kubernetesVersion"] = p["version"]
                for x in a.get("agentPoolProfiles") or []:
                    x["orchestratorVersion"] = p["version"]
                changed += 1
            if p["power"] != last["power"]:
                a["powerState"] = p["power"]
                changed += 1
            if changed != before:
                store.put("cloud.aks", name, a)
                store.audit(name, "portal.sync", name, json.dumps(p))
                sess.touch(name)
                # lo traído del portal ya no es un cambio del terminal: no se registra de vuelta como tal
                snap["az"][name] = _term_aks(store.get("cloud.aks", name) or a)
    if cfg.get("gcp"):
        for name, row in _gke_rows(conn, cfg["gcp"]).items():
            last = snap["gke"].get(name)
            g = store.get("cloud.gke", name)
            if not last or not g:
                continue
            _, p = _portal_gke(row)
            before = changed
            if p["count"] != last["count"] and p["count"] >= 1 and g.get("nodePools"):
                g["nodePools"][0]["nodeCount"] = p["count"]
                _resize_nodes(sess, name, p["count"])
                changed += 1
            if p["version"] and p["version"] != last["version"]:
                g["currentMasterVersion"] = g["currentNodeVersion"] = p["version"]
                changed += 1
            if changed != before:
                store.put("cloud.gke", name, g)
                store.audit(name, "portal.sync", name, json.dumps(p))
                sess.touch(name)
                snap["gke"][name] = _term_gke(store.get("cloud.gke", name) or g)
        # réplicas de las cargas de trabajo cambiadas en la consola
        for key, row in _wl_rows(conn, cfg["gcp"]).items():
            last = snap["wl"].get(key)
            if last is None or row["data"].get("replicas") == last:
                continue
            cluster, ns, name = key.split("/", 2)
            for kind in WL_KINDS:
                w = store.get(kind, name, ns, cluster)
                if w:
                    w.setdefault("spec", {})["replicas"] = int(row["data"].get("replicas") or 0)
                    store.put(kind, name, w, ns, cluster)
                    store.audit(cluster, "portal.scale", f"{kind.lower()}/{name}", str(w["spec"]["replicas"]))
                    sess.touch(cluster)
                    snap["wl"][key] = w["spec"]["replicas"]
                    changed += 1
                    break
    if changed:
        sess.flush()
        sess.save()
    return changed


# ------------------------------------------------------------------ terminal -> portal
def _az_log(conn, tid, operation, name, res_id, actor):
    conn.execute("INSERT INTO az_activity_log (tenant_id, id, ts, operation, status, level, resource_name, resource_id, principal, subscription_id) "
                 "VALUES (?, ?, ?, ?, 'Succeeded', 'Informational', ?, ?, ?, ?)",
                 (tid, "sync-" + uuid.uuid4().hex[:12], now_iso(), operation, name, res_id, actor, SUB))


def _gcp_log(conn, gid, pid, verb, rtype, name, actor, details):
    conn.execute("INSERT INTO gcp_activity(user_id, project_id, ts, actor, verb, type, name, severity, details) VALUES(?,?,?,?,?,?,?,?,?)",
                 (gid, pid, now_iso(), actor, verb, rtype, name, "NOTICE", json.dumps(details)))


def _aks_namespaces(store, cluster, previous):
    prev = {n.get("name"): n for n in previous or []}
    pods = {}
    for p in store.list("Pod", None, cluster):
        pods[p["_ns"]] = pods.get(p["_ns"], 0) + 1
    out = []
    for ns in store.list("Namespace", "", cluster):
        name = ns["_name"]
        if name in SYSTEM_NS or (name == "default" and not pods.get(name)):
            continue
        has_np = bool(store.list("NetworkPolicy", name, cluster))
        out.append({"name": name, "pods": pods.get(name, 0), "networkPolicy": prev.get(name, {}).get("networkPolicy", has_np)})
    return out


def push(sess, cfg):
    """Lleva a los portales el estado del terminal. Devuelve cuántos recursos del portal cambiaron."""
    conn, store, snap = sess.conn, sess.store, _snap(sess)
    res = {"azure": 0, "gcp": 0}
    actor = cfg.get("actor") or sess.username
    if cfg.get("az"):
        tid = cfg["az"]
        for name, row in _az_rows(conn, tid).items():
            a = store.get("cloud.aks", name)
            if not a:
                continue
            t = _term_aks(a)
            props, p = _portal_aks(row)
            new = dict(props)
            new["kubernetesVersion"] = t["version"]
            new["nodeCount"] = t["count"]
            new["nodePools"] = [{"name": x.get("name"), "mode": x.get("mode") or "System", "vmSize": x.get("vmSize"),
                                 "count": int(x.get("count") or 0), "autoscale": bool(x.get("enableAutoScaling")),
                                 "osType": x.get("osType") or "Linux"} for x in a.get("agentPoolProfiles") or []]
            new["namespaces"] = _aks_namespaces(store, name, props.get("namespaces"))
            status = "Stopped" if t["power"] == "Stopped" else "Running"
            if new != props or status != row["status"]:
                conn.execute("UPDATE az_resources SET properties=?, status=?, updated_at=? WHERE tenant_id=? AND id=?",
                             (json.dumps(new), status, now_iso(), tid, row["id"]))
                res["azure"] += 1
            last = snap["az"].get(name)
            if last and t != last:
                if t["count"] != last["count"]:
                    _az_log(conn, tid, f"Scale managed cluster ({last['count']} → {t['count']} nodos) desde el terminal", name, row["id"], actor)
                if t["version"] != last["version"]:
                    _az_log(conn, tid, f"Upgrade managed cluster ({last['version']} → {t['version']}) desde el terminal", name, row["id"], actor)
                if t["power"] != last["power"]:
                    _az_log(conn, tid, ("Stop" if t["power"] == "Stopped" else "Start") + " managed cluster desde el terminal", name, row["id"], actor)
            snap["az"][name] = t
    if cfg.get("gcp"):
        gid = cfg["gcp"]
        gke_rows = _gke_rows(conn, gid)
        for name, row in gke_rows.items():
            g = store.get("cloud.gke", name)
            if not g:
                continue
            t = _term_gke(g)
            data, p = _portal_gke(row)
            new = {**data, "num_nodes": t["count"], "version": t["version"]}
            if new != data:
                conn.execute("UPDATE gcp_resources SET data=?, updated_at=? WHERE user_id=? AND id=?", (json.dumps(new), now_iso(), gid, row["id"]))
                res["gcp"] += 1
            last = snap["gke"].get(name)
            if last and t != last:
                _gcp_log(conn, gid, row["project"], "update", "gke.clusters", name, actor,
                         {"origen": "terminal", "changed": [k for k in t if t[k] != last.get(k)]})
            snap["gke"][name] = t
        # cargas de trabajo: el terminal manda sobre las que gestiona (created_by = kubectl (terminal))
        portal_wl = _wl_rows(conn, gid)
        term_wl = {}
        for name in gke_rows:
            if store.get("cloud.gke", name):
                term_wl.update(_term_workloads(store, name))
        ts = now_iso()
        for key, w in term_wl.items():
            cluster = key.split("/", 1)[0]
            pid = gke_rows[cluster]["project"]
            row = portal_wl.get(key)
            if row is None:
                data = {"cluster": cluster, "namespace": w["ns"], "kind": w["kind"], "image": w["image"], "replicas": w["replicas"],
                        "env": {}, "manifest": "# Sincronizado con el terminal de Comandos (kubectl)"}
                try:
                    conn.execute("INSERT INTO gcp_resources(user_id,project_id,type,name,scope,data,status,pending_status,pending_until,created_by,created_at,updated_at) "
                                 "VALUES(?,?,?,?,?,?,?,NULL,NULL,?,?,?)",
                                 (gid, pid, "gke.workloads", w["name"], f"{cluster}/{w['ns']}", json.dumps(data), "OK", SYNC_ACTOR, ts, ts))
                    _gcp_log(conn, gid, pid, "create", "gke.workloads", w["name"], actor, {"origen": "terminal", "scope": f"{cluster}/{w['ns']}"})
                    res["gcp"] += 1
                except sqlite3.IntegrityError:
                    pass
            else:
                d = row["data"]
                if d.get("replicas") != w["replicas"] or d.get("image") != w["image"] or d.get("kind") != w["kind"]:
                    nd = {**d, "replicas": w["replicas"], "image": w["image"], "kind": w["kind"]}
                    conn.execute("UPDATE gcp_resources SET data=?, updated_at=? WHERE user_id=? AND id=?", (json.dumps(nd), ts, gid, row["id"]))
                    if snap["wl"].get(key) is not None and snap["wl"][key] != w["replicas"]:
                        _gcp_log(conn, gid, pid, "update", "gke.workloads", w["name"], actor, {"origen": "terminal", "replicas": w["replicas"]})
                    res["gcp"] += 1
            snap["wl"][key] = w["replicas"]
        for key, row in portal_wl.items():
            if key not in term_wl and row["by"] == SYNC_ACTOR and key.split("/", 1)[0] in gke_rows:
                conn.execute("DELETE FROM gcp_resources WHERE user_id=? AND id=?", (gid, row["id"]))
                _gcp_log(conn, gid, row["project"], "delete", "gke.workloads", row["name"], actor, {"origen": "terminal"})
                snap["wl"].pop(key, None)
                res["gcp"] += 1
    sess.save()
    return res


def sync(sess, cfg, phase):
    """phase: 'pull' (antes del comando) o 'push' (después). Nunca rompe el comando: los errores se ignoran."""
    if not cfg or not (cfg.get("az") or cfg.get("gcp")):
        return 0 if phase == "pull" else {"azure": 0, "gcp": 0}
    try:
        return pull(sess, cfg) if phase == "pull" else push(sess, cfg)
    except Exception as e:  # noqa: BLE001
        import os
        import sys
        if os.environ.get("SIMPODS_DEBUG"):
            import traceback
            traceback.print_exc(file=sys.stderr)
        else:
            sys.stderr.write(f"[portal_sync] {type(e).__name__}: {e}\n")
        return 0 if phase == "pull" else {"azure": 0, "gcp": 0}
