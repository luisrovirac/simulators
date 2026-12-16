"""Respuestas HTTP simuladas de las aplicaciones (php-api, webapp, Grafana, Prometheus, Loki, RabbitMQ...)."""
import json
import random
import urllib.parse

from . import k8s
from .util import Fail, b64d, now_iso


def _json(obj, status=200, extra=None):
    h = {"content-type": "application/json", "date": now_iso()}
    h.update(extra or {})
    return status, h, json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def _html(body, status=200):
    return status, {"content-type": "text/html; charset=utf-8", "date": now_iso()}, body


def handle(sess, target, scheme, host, port, method, path, headers, data, auth):
    kind = target["kind"]
    if kind == "public":
        if scheme == "http" and port == 80:
            return 301, {"location": f"https://{host}{path}"}, "", 0.05
        return 200, {"content-type": "text/html"}, f"<!doctype html><title>{host}</title><p>OK</p>\n", random.uniform(0.05, 0.2)
    if kind == "node":
        return 401, {"content-type": "text/plain"}, "Unauthorized\n", 0.01
    if kind == "ip":
        raise Fail(f"Failed to connect to {target['ip']} port {target['port']}: Connection timed out", 28)
    if kind == "ingress":
        if scheme == "http":
            return 308, {"location": f"https://{host}{path}", "content-type": "text/html"}, \
                "<html><head><title>308 Permanent Redirect</title></head><body><center><h1>308 Permanent Redirect</h1></center><hr><center>nginx</center></body></html>\n", 0.01
        ing = target["ingress"]
        cluster = target["cluster"]
        backend = ing["spec"]["rules"][0]["http"]["paths"][0]["backend"]["service"]
        ns = ing["metadata"]["namespace"]
        svc_name = backend["name"]
        if not sess.store.get("Service", svc_name, ns, cluster):
            return 503, {"content-type": "text/html"}, "<html><head><title>503 Service Temporarily Unavailable</title></head><body><center><h1>503 Service Temporarily Unavailable</h1></center><hr><center>nginx</center></body></html>\n", 0.01
        ok, why = k8s.service_ready(sess.store, cluster, ns, svc_name)
        if not ok:
            return 503, {"content-type": "text/html"}, "<html><head><title>503 Service Temporarily Unavailable</title></head><body><center><h1>503 Service Temporarily Unavailable</h1></center><hr><center>nginx</center></body></html>\n", 0.02
        return app(sess, cluster, ns, svc_name, method, path, headers, data, auth, via_ingress=True)
    if kind == "svc":
        s = target["svc"]
        app_name = (s["spec"].get("selector") or {}).get("app", s["metadata"]["name"])
        return app(sess, target["cluster"], target["ns"], app_name, method, path, headers, data, auth, port=target["port"])
    if kind == "pod":
        p = target["pod"]
        app_name = p["metadata"].get("labels", {}).get("app", p["metadata"]["name"])
        return app(sess, target["cluster"], target["ns"], app_name, method, path, headers, data, auth, port=target["port"])
    raise Fail("Connection refused", 7)


def _latency(sess, cluster, ns, name):
    wl = sess.store.get("Deployment", name, ns, cluster)
    if not wl:
        return random.uniform(0.005, 0.03)
    ld = k8s.workload_load(sess.store, cluster, wl)
    return max(0.01, random.gauss(ld["p95"] * 0.7, ld["p95"] * 0.1))


def _basic(auth, headers):
    if auth:
        return auth
    h = headers.get("authorization", "")
    if h.lower().startswith("basic "):
        try:
            return b64d(h.split(" ", 1)[1])
        except Exception:
            return None
    return None


def app(sess, cluster, ns, name, method, path, headers, data, auth, via_ingress=False, port=None):
    u = urllib.parse.urlsplit(path)
    p, q = u.path, dict(urllib.parse.parse_qsl(u.query))
    store = sess.store
    env = k8s.cluster_env(cluster)
    if name in ("mysql", "redis", "mongodb") or (name == "rabbitmq" and port == 5672):
        raise Fail("Received HTTP/0.9 when not allowed (ese puerto no habla HTTP: usa el cliente propio: mysql, redis-cli, mongosh...)", 1)
    if name == "php-api":
        wl = store.get("Deployment", "php-api", ns, cluster)
        t = _latency(sess, cluster, ns, name)
        deg = k8s.app_degradation(store, cluster, wl) if wl else None
        if p in ("/health", "/healthz", "/api/health"):
            if deg:
                return (*_json({"status": "degraded", "error": deg["msg"]}, 503), t)
            return (*_json({"status": "ok", "env": {"dev": "development", "pre": "staging", "prod": "production"}[env], "db": "ok", "redis": "ok"}), t)
        if deg and random.random() < 0.85:
            return (*_json({"message": "Server Error"}, 500), t)
        if p == "/api/products":
            from .cmds.mysql import open_db
            try:
                db = open_db(store, cluster, "tienda")
                rows = db.execute("SELECT id, sku, name, price, stock FROM products ORDER BY id LIMIT 20").fetchall()
                items = [{"id": r[0], "sku": r[1], "name": r[2], "price": float(r[3]), "stock": r[4]} for r in rows]
            except Exception as e:
                return (*_json({"message": "SQLSTATE[42S02]: Base table or view not found", "detail": str(e)}, 500), t)
            return (*_json({"data": items, "count": len(items)}), t)
        if p.startswith("/api/orders"):
            if method == "POST":
                return (*_json({"status": "created", "id": random.randint(5000, 9999)}, 201), t)
            return (*_json({"data": [], "message": "Unauthenticated."}, 401), t)
        return (*_json({"message": f"The route {p.lstrip('/')} could not be found."}, 404), t)
    if name == "webapp":
        t = _latency(sess, cluster, ns, name)
        return (*_html(f'<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Tienda</title>'
                       f'<script type="module" src="/assets/index-{k8s.short_hash(env, 8)}.js"></script></head><body><div id="app"></div></body></html>\n'), t)
    if name in ("go-orders", "go-payments"):
        t = _latency(sess, cluster, ns, name)
        if p in ("/healthz", "/readyz"):
            return 200, {"content-type": "text/plain"}, "ok\n", t
        if p == "/metrics":
            wl = store.get("Deployment", name, ns, cluster)
            ld = k8s.workload_load(store, cluster, wl)
            body = (f'# HELP http_requests_total Total HTTP requests\n# TYPE http_requests_total counter\n'
                    f'http_requests_total{{service="{name}",code="200"}} {int(ld["rps"] * 86400)}\n'
                    f'http_requests_total{{service="{name}",code="500"}} {int(ld["rps"] * 86400 * ld["error_rate"])}\n'
                    f'go_goroutines {random.randint(20, 80)}\ngo_memstats_alloc_bytes {wl["x-sim"].get("memory_mi", 64) * 1024 * 1024}\n')
            return 200, {"content-type": "text/plain; version=0.0.4"}, body, t
        return 404, {"content-type": "text/plain"}, "404 page not found\n", t
    if name == "grafana":
        return _grafana(sess, cluster, method, p, q, headers, data, auth)
    if name == "prometheus":
        from .cmds.obs import prom_query, active_alerts, PromError
        if p in ("/-/healthy", "/-/ready"):
            return 200, {"content-type": "text/plain"}, "Prometheus Server is Healthy.\n", 0.01
        if p == "/api/v1/query":
            expr = q.get("query") or (urllib.parse.parse_qs(data or "").get("query", [""])[0])
            try:
                res = prom_query(sess, cluster, expr)
            except PromError as e:
                return (*_json({"status": "error", "errorType": "bad_data", "error": str(e)}, 400), 0.01)
            return (*_json({"status": "success", "data": {"resultType": "vector", "result": [
                {"metric": m, "value": [round(random.uniform(1.7e9, 1.8e9), 3), str(v)]} for m, v in res]}}), 0.02)
        if p == "/api/v1/alerts":
            return (*_json({"status": "success", "data": {"alerts": [{"labels": a["labels"], "state": "firing", "activeAt": a["since"],
                                                                         "value": str(a["value"])} for a in active_alerts(sess, cluster)]}}), 0.02)
        if p == "/api/v1/targets":
            return (*_json({"status": "success", "data": {"activeTargets": [{"labels": {"job": j}, "health": "up"} for j in
                                                                          ("kubernetes-pods", "kube-state-metrics", "node-exporter", "mysqld-exporter", "redis-exporter", "rabbitmq")]}}), 0.02)
        return 404, {"content-type": "text/plain"}, "404 page not found\n", 0.01
    if name == "alertmanager":
        from .cmds.obs import active_alerts
        if p.startswith("/api/v2/alerts"):
            sil = [s for s in store.list("am.silence", None, cluster) if s.get("active")]
            out = []
            for a in active_alerts(sess, cluster):
                silenced = any(all(a["labels"].get(m["name"]) == m["value"] for m in s["matchers"]) for s in sil)
                out.append({"labels": a["labels"], "annotations": a.get("annotations", {}), "startsAt": a["since"],
                            "status": {"state": "suppressed" if silenced else "active"}})
            return (*_json(out), 0.01)
        if p.startswith("/api/v2/silences"):
            return (*_json([{"id": s["_name"], "matchers": s["matchers"], "comment": s["comment"], "status": {"state": "active" if s.get("active") else "expired"}}
                            for s in store.list("am.silence", None, cluster)]), 0.01)
        return 200, {"content-type": "text/plain"}, "OK\n", 0.01
    if name == "loki":
        from .cmds.obs import loki_query
        if p == "/ready":
            return 200, {"content-type": "text/plain"}, "ready\n", 0.01
        if p.startswith("/loki/api/v1/query"):
            lines = loki_query(sess, cluster, q.get("query", ""), int(q.get("limit", 30)))
            return (*_json({"status": "success", "data": {"resultType": "streams", "result": [{"stream": s, "values": [[str(i), l] for i, l in enumerate(v)]} for s, v in lines]}}), 0.03)
        return 404, {"content-type": "text/plain"}, "404 page not found\n", 0.01
    if name == "rabbitmq":
        rq = store.get("rabbitmq.server", "rabbitmq", "data", cluster)
        cred = _basic(auth, headers)
        user, _, pw = (cred or "").partition(":")
        if not rq or user not in rq["users"] or rq["users"][user]["password"] != pw:
            return (*_json({"error": "not_authorised", "reason": "Login failed"}, 401), 0.01)
        if p == "/api/overview":
            tot = sum(qq["messages"] for qq in rq["vhosts"]["/"]["queues"].values())
            return (*_json({"rabbitmq_version": rq["version"], "erlang_version": rq["erlang"], "cluster_name": rq["node"],
                            "queue_totals": {"messages": tot}, "object_totals": {"queues": len(rq["vhosts"]["/"]["queues"]),
                                                                                  "consumers": sum(qq["consumers"] for qq in rq["vhosts"]["/"]["queues"].values())}}), 0.02)
        if p.startswith("/api/queues"):
            return (*_json([{"name": n, "vhost": "/", "messages": qq["messages"], "consumers": qq["consumers"], "durable": qq["durable"], "type": qq["type"]}
                            for n, qq in rq["vhosts"]["/"]["queues"].items()]), 0.02)
        if p.startswith("/api/health"):
            return (*_json({"status": "ok"}), 0.01)
        return (*_json({"error": "Object Not Found", "reason": "Not Found"}, 404), 0.01)
    if name in ("coredns", "metrics-server"):
        return 404, {"content-type": "text/plain"}, "404 page not found\n", 0.01
    return 200, {"content-type": "text/plain"}, "OK\n", 0.02


def _grafana(sess, cluster, method, p, q, headers, data, auth):
    store = sess.store
    if p == "/api/health":
        return (*_json({"commit": "a1b2c3d", "database": "ok", "version": "10.4.2"}), 0.01)
    if p in ("/", "/login"):
        return 200, {"content-type": "text/html"}, "<!doctype html><title>Grafana</title>\n", 0.02
    sec = store.get("Secret", "grafana-admin", "monitoring", cluster)
    expected = f"{b64d(sec['data']['admin-user'])}:{b64d(sec['data']['admin-password'])}" if sec else "admin:admin"
    cred = _basic(auth, headers)
    bearer = headers.get("authorization", "").lower().startswith("bearer ")
    if cred != expected and not bearer:
        return (*_json({"message": "Unauthorized"}, 401), 0.01)
    if p == "/api/search":
        dash = store.list("grafana.dashboard", None, cluster)
        qq = q.get("query", "").lower()
        return (*_json([{"id": d["id"], "uid": d["uid"], "title": d["title"], "type": "dash-db", "tags": d["tags"], "folderTitle": d.get("folder", "General"),
                         "url": f"/d/{d['uid']}"} for d in dash if qq in d["title"].lower()]), 0.02)
    if p.startswith("/api/dashboards/uid/"):
        uid = p.rsplit("/", 1)[-1]
        d = store.get("grafana.dashboard", uid, "monitoring", cluster)
        if not d:
            return (*_json({"message": "Dashboard not found"}, 404), 0.01)
        return (*_json({"dashboard": {k: v for k, v in d.items() if not k.startswith("_")}, "meta": {"folderTitle": d.get("folder")}}), 0.02)
    if p == "/api/dashboards/db" and method == "POST":
        try:
            body = json.loads(data or "{}")
            dash = body["dashboard"]
            title = dash["title"]
        except (ValueError, KeyError, TypeError):
            return (*_json({"message": "bad request data", "status": "error"}, 400), 0.01)
        uid = dash.get("uid") or k8s.short_hash(title, 9)
        existing = store.get("grafana.dashboard", uid, "monitoring", cluster)
        if existing and not body.get("overwrite"):
            return (*_json({"message": "A dashboard with the same uid already exists", "status": "name-exists"}, 412), 0.01)
        ids = [d["id"] for d in store.list("grafana.dashboard", None, cluster)]
        rec = {"id": existing["id"] if existing else max(ids + [0]) + 1, "uid": uid, "title": title, "tags": dash.get("tags", []),
               "folder": "General", "version": (existing or {}).get("version", 0) + 1,
               "panels": [{"id": i, "title": pnl.get("title", ""), "type": pnl.get("type", "timeseries"),
                           "expr": (pnl.get("targets") or [{}])[0].get("expr", pnl.get("expr", ""))} for i, pnl in enumerate(dash.get("panels", []), 1)]}
        store.put("grafana.dashboard", uid, rec, "monitoring", cluster)
        return (*_json({"id": rec["id"], "uid": uid, "status": "success", "url": f"/d/{uid}", "version": rec["version"]}), 0.03)
    if p.startswith("/api/dashboards/uid/") and method == "DELETE":
        uid = p.rsplit("/", 1)[-1]
        store.delete("grafana.dashboard", uid, "monitoring", cluster)
        return (*_json({"title": uid, "message": "Dashboard deleted"}), 0.01)
    if p == "/api/datasources":
        return (*_json([{k: v for k, v in d.items() if not k.startswith("_")} for d in store.list("grafana.datasource", None, cluster)]), 0.01)
    if p.startswith("/api/alertmanager") or p.startswith("/api/prometheus") or p == "/api/v1/provisioning/alert-rules":
        from .cmds.obs import active_alerts
        return (*_json([{"labels": a["labels"], "state": "firing"} for a in active_alerts(sess, cluster)]), 0.02)
    if p == "/api/org":
        return (*_json({"id": 1, "name": "Tienda"}), 0.01)
    return (*_json({"message": "Not found"}, 404), 0.01)
