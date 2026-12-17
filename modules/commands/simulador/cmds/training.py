"""Entrenamiento: incidentes de producción (inyección + validación real del estado), tareas guiadas, quiz,
progreso, ayuda y gestión del mundo."""
import json
import posixpath
import random

from . import command, COMMANDS, HELP, AREAS
from .. import k8s, gitsim, kustomize
from ..seed import CLUSTERS
from ..db import list_users, wipe_world, ROLES, create_user
from ..util import Fail, Result, c, table, now_iso, mem_to_mi, age
from .linux import join

A = "Entrenamiento"


# ====================================================================== helpers de validación
def wl_healthy(store, cluster, kind, name, ns):
    w = store.get(kind, name, ns, cluster)
    if not w:
        return False, f"{kind}/{name} no existe en {cluster}"
    rep = int(w["spec"].get("replicas", 1))
    st = w.get("status", {})
    if rep == 0:
        return False, f"{kind}/{name} en {cluster} tiene 0 réplicas"
    if w.get("x-sim", {}).get("rollout_stuck") or st.get("updatedReplicas", rep) < rep:
        return False, f"{kind}/{name} en {cluster}: el rollout no ha terminado ({st.get('updatedReplicas', 0)}/{rep} réplicas actualizadas y sanas)"
    if st.get("readyReplicas", 0) < rep:
        return False, f"{kind}/{name} en {cluster}: {st.get('readyReplicas', 0)}/{rep} ready"
    return True, ""


def recon(store, *clusters):
    for cl in clusters:
        k8s.reconcile(store, cl)


def node_by_idx(store, cluster, idx):
    nodes = sorted(store.list("Node", "", cluster), key=lambda n: n["metadata"]["name"])
    return nodes[idx]


def bump(w, cause):
    from .. import k8s_apply
    k8s_apply.bump_revision(w, cause)


def restart_template(w):
    ann = w["spec"]["template"]["metadata"].setdefault("annotations", {})
    ann["kubectl.kubernetes.io/restartedAt"] = now_iso()


# ====================================================================== INCIDENTES
INCIDENTS = []


def incident(id_, title, cluster, severity, area, summary, hints, rca_keywords, explain):
    def deco(cls):
        cls.id, cls.title, cls.cluster, cls.severity, cls.area = id_, title, cluster, severity, area
        cls.summary, cls.hints, cls.rca_keywords, cls.explain = summary, hints, rca_keywords, explain
        INCIDENTS.append(cls)
        return cls
    return deco


@incident("INC-001", "go-payments reinicia en bucle en producción (GKE)", "gke-prod", "SEV1", "Kubernetes / recursos",
          "PagerDuty: 'PodCrashLooping microservices/go-payments' en gke-prod. Los pagos fallan intermitentemente desde el último pico de tráfico.",
          ["Empieza por 'kubectl get pods -n microservices' en el contexto gke-prod (¿tienes credenciales? gcloud container clusters get-credentials).",
           "'kubectl describe pod' → mira 'Last State', 'Reason' y 'Exit Code'. ¿Qué significa 137?",
           "Compara el uso real (kubectl top pod / logs -p) con resources.limits.memory del Deployment.",
           "Sube el límite: kubectl set resources deploy/go-payments -n microservices --limits=memory=512Mi (y llévalo al overlay en git)."],
          ["oom", "137", "limit", "memor"],
          "El contenedor superaba su limits.memory: el kernel (cgroup) lo mata con SIGKILL → exit 137 / OOMKilled. Fix: ajustar requests/limits "
          "(y revisar fuga de memoria en el código); prevención: alertas sobre container_memory_working_set_bytes / limit y VPA en modo recomendación.")
class Inc001:
    def inject(self, s):
        w = s.get("Deployment", "go-payments", "microservices", self.cluster)
        lim = mem_to_mi(k8s.main_container(w)["resources"]["limits"]["memory"])
        w["x-sim"]["memory_mi"] = int(lim * 1.45)
        s.put("Deployment", "go-payments", w, "microservices", self.cluster)

    def check(self, s):
        w = s.get("Deployment", "go-payments", "microservices", self.cluster)
        lim = mem_to_mi(k8s.main_container(w)["resources"]["limits"].get("memory")) or 0
        if lim and lim < w["x-sim"]["memory_mi"]:
            return False, f"el límite de memoria ({int(lim)}Mi) sigue por debajo del consumo real (~{w['x-sim']['memory_mi']}Mi)"
        return wl_healthy(s, self.cluster, "Deployment", "go-payments", "microservices")


@incident("INC-002", "Despliegue de php-api atascado en preproducción", "aks-pre", "SEV3", "Kubernetes / imágenes",
          "El equipo de QA dice que la release 1.9.2 de php-api no aparece en pre. 'kubectl rollout status' no termina.",
          ["kubectl --context aks-pre -n backend get pods: ¿hay algún pod en ErrImagePull / ImagePullBackOff?",
           "kubectl describe pod <pod-nuevo> → Events. ¿Existe esa etiqueta en el registry? az acr repository show-tags -n tiendaregistry --repository php-api",
           "O haces rollback (kubectl rollout undo / set image a una tag existente) o construyes y publicas la imagen 1.9.2 (docker build/push)."],
          ["tag", "imag", "registry", "no exist", "not found", "pull"],
          "Se desplegó una etiqueta de imagen que nunca se publicó en el registry (el pipeline de build no llegó a hacer push). "
          "Kubernetes mantiene los pods viejos (RollingUpdate) y el nuevo queda en ImagePullBackOff. Prevención: desplegar por digest/tag generado por CI tras el push.")
class Inc002:
    def inject(self, s):
        w = s.get("Deployment", "php-api", "backend", self.cluster)
        k8s.main_container(w)["image"] = "registry.tienda.io/php-api:1.9.2"
        bump(w, "kubectl set image deployment/php-api php-api=registry.tienda.io/php-api:1.9.2")
        s.put("Deployment", "php-api", w, "backend", self.cluster)

    def check(self, s):
        return wl_healthy(s, self.cluster, "Deployment", "php-api", "backend")


@incident("INC-003", "php-api en CrashLoopBackOff en desarrollo", "aks-dev", "SEV4", "Kubernetes / configuración",
          "Tras un cambio manual de configuración en dev, php-api no arranca. Los desarrolladores no pueden probar.",
          ["kubectl -n backend logs deploy/php-api --previous: ¿qué error da Laravel al arrancar?",
           "¿De dónde saca el pod sus variables? Mira envFrom en el Deployment y el ConfigMap php-api-config.",
           "Restaura la clave que falta: kubectl -n backend edit cm php-api-config (o kubectl apply -k overlays/aks-dev) y reinicia: kubectl rollout restart."],
          ["db_host", "configmap", "variable", "env"],
          "Alguien editó el ConfigMap php-api-config a mano y borró DB_HOST; la app falla en el arranque (exit 1). Fix: restaurar desde Git "
          "(kubectl apply -k) y reiniciar. Prevención: GitOps / no editar en caliente, validación de config al arrancar.")
class Inc003:
    def inject(self, s):
        cm = s.get("ConfigMap", "php-api-config", "backend", self.cluster)
        cm["data"].pop("DB_HOST", None)
        s.put("ConfigMap", "php-api-config", cm, "backend", self.cluster)

    def check(self, s):
        cm = s.get("ConfigMap", "php-api-config", "backend", self.cluster)
        if not cm or not cm.get("data", {}).get("DB_HOST"):
            return False, "el ConfigMap php-api-config sigue sin DB_HOST"
        return wl_healthy(s, self.cluster, "Deployment", "php-api", "backend")


@incident("INC-004", "Errores 500 en la API de producción: Redis OOM", "aks-prod", "SEV2", "Redis",
          "Alerta HighErrorRate en php-api (aks-prod). Los usuarios no pueden iniciar sesión ni añadir al carrito.",
          ["Los pods están Running… mira los logs de la aplicación: kubectl -n backend logs deploy/php-api --tail=20",
           "Conéctate a Redis: kubectl -n data exec -it redis-0 -- redis-cli -a <pass> (la contraseña está en el secret redis-auth).",
           "INFO memory y CONFIG GET maxmemory-policy. ¿Qué pasa con 'noeviction' cuando se llega a maxmemory?",
           "CONFIG SET maxmemory-policy allkeys-lru (y/o aumentar maxmemory). Persiste el cambio en la configuración."],
          ["noeviction", "maxmemory", "evic", "polic"],
          "Redis llegó a maxmemory con maxmemory-policy=noeviction: rechaza escrituras (OOM command not allowed) y la API devuelve 500. "
          "Para caché/sesiones lo adecuado es allkeys-lru o volatile-lru con TTLs. Prevención: alerta RedisMemoryHigh y TTL en todas las claves de caché.")
class Inc004:
    def inject(self, s):
        rd = s.get("redis.server", "redis", "data", self.cluster)
        rd["config"]["maxmemory-policy"] = "noeviction"
        rd["used_memory"] = rd["config"]["maxmemory"]
        s.put("redis.server", "redis", rd, "data", self.cluster)

    def check(self, s):
        rd = s.get("redis.server", "redis", "data", self.cluster)
        if rd["config"]["maxmemory-policy"] == "noeviction" and rd["used_memory"] >= rd["config"]["maxmemory"] > 0:
            return False, "Redis sigue lleno con política noeviction"
        w = s.get("Deployment", "php-api", "backend", self.cluster)
        if k8s.app_degradation(s, self.cluster, w):
            return False, "php-api sigue degradada"
        return True, ""


@incident("INC-005", "Pedidos sin procesar: cola de RabbitMQ creciendo", "gke-prod", "SEV2", "RabbitMQ / microservicios",
          "Alerta RabbitMQQueueBacklog en gke-prod. Los clientes reciben confirmación de compra pero los pedidos no avanzan.",
          ["Mira las colas: rabbitmqadmin list queues (port-forward a rabbitmq-management:15672) o kubectl exec rabbitmq-0 -- rabbitmqctl list_queues name messages consumers",
           "¿Qué cola crece y cuántos consumidores tiene? ¿Qué servicio consume orders.created?",
           "kubectl -n microservices get deploy go-orders → ¿cuántas réplicas? Revisa 'kubectl rollout history' o eventos.",
           "kubectl -n microservices scale deploy/go-orders --replicas=3 y comprueba que la cola se vacía."],
          ["consum", "replica", "go-orders", "escal", "scale", "0"],
          "go-orders estaba escalado a 0 réplicas (alguien lo bajó durante un mantenimiento y no lo restauró): la cola orders.created no tenía consumidores. "
          "Prevención: alerta sobre consumers==0, PodDisruptionBudget/minReplicas en HPA y cambios sólo vía Git.")
class Inc005:
    def inject(self, s):
        w = s.get("Deployment", "go-orders", "microservices", self.cluster)
        w["spec"]["replicas"] = 0
        s.put("Deployment", "go-orders", w, "microservices", self.cluster)
        rq = s.get("rabbitmq.server", "rabbitmq", "data", self.cluster)
        rq["vhosts"]["/"]["queues"]["orders.created"]["messages"] = 25840
        s.put("rabbitmq.server", "rabbitmq", rq, "data", self.cluster)

    def check(self, s):
        rq = s.get("rabbitmq.server", "rabbitmq", "data", self.cluster)
        q = rq["vhosts"]["/"]["queues"].get("orders.created", {})
        if q.get("consumers", 0) == 0:
            return False, "orders.created sigue sin consumidores"
        if q.get("messages", 0) > 1000:
            return False, f"orders.created todavía tiene {q['messages']} mensajes"
        return wl_healthy(s, self.cluster, "Deployment", "go-orders", "microservices")


@incident("INC-006", "MySQL: Too many connections", "aks-prod", "SEV1", "MySQL",
          "La API de producción devuelve 500 en todas las rutas que tocan base de datos. Alerta MySQLTooManyConnections.",
          ["kubectl -n backend logs deploy/php-api: ¿qué SQLSTATE aparece?",
           "Entra en MySQL como root (secret mysql-credentials): kubectl -n data exec -it mysql-0 -- mysql -uroot -p",
           "SHOW VARIABLES LIKE 'max_connections'; SHOW PROCESSLIST; ¿quién ocupa las conexiones y cuánto tiempo llevan en Sleep?",
           "KILL <id> de las conexiones colgadas del usuario 'reporting' y/o SET GLOBAL max_connections=151. Persistir en my.cnf/ConfigMap."],
          ["max_connections", "processlist", "sleep", "kill", "report", "conexion"],
          "max_connections se había bajado a 30 y un job de reporting dejaba conexiones en Sleep sin cerrar (fuga). php-api (10 conexiones de pool por pod) "
          "no conseguía conexión → ERROR 1040. Fix: matar las conexiones fugadas y restaurar max_connections; prevención: wait_timeout bajo para ese usuario, "
          "pool con límite, alerta threads_connected/max_connections > 0.9.")
class Inc006:
    def inject(self, s):
        my = s.get("mysql.server", "mysql", "data", self.cluster)
        my["variables"]["max_connections"] = 30
        base = 4100
        for i in range(14):
            my["processlist"].append({"id": base + i, "user": "reporting", "host": f"10.244.2.{30 + i}:5{1000 + i}", "db": "tienda",
                                      "command": "Sleep", "time": 3000 + i * 97, "state": "", "info": None, "leaked": True})
        s.put("mysql.server", "mysql", my, "data", self.cluster)

    def check(self, s):
        my = s.get("mysql.server", "mysql", "data", self.cluster)
        if my["threads_connected"] >= my["variables"]["max_connections"]:
            return False, f"threads_connected={my['threads_connected']} >= max_connections={my['variables']['max_connections']}"
        return wl_healthy(s, self.cluster, "Deployment", "php-api", "backend")


@incident("INC-007", "Pods desalojados: nodo con DiskPressure", "aks-prod", "SEV2", "Linux / nodos",
          "Varios pods de producción aparecen como 'Evicted'. Alerta KubeNodeDiskPressure en un nodo de aks-prod.",
          ["kubectl get nodes / kubectl describe node <nodo> → Conditions. ¿Qué nodo tiene DiskPressure?",
           "Entra al nodo: kubectl debug node/<nodo> -it --image=busybox (luego chroot /host) o ssh. Usa df -h y du -sh /var/log/* | sort -h",
           "Libera espacio: borra el fichero gigante que no debería estar ahí, journalctl --vacuum-size=200M, crictl rmi --prune.",
           "Después limpia los pods Evicted: kubectl delete pod --field-selector=status.phase=Failed -A"],
          ["disk", "log", "journal", "espacio", "/var"],
          "Un volcado de depuración olvidado en /var/log/app y el journal sin rotación llenaron el disco del nodo; el kubelet marcó DiskPressure "
          "y desalojó pods. Fix: liberar espacio y limpiar Evicted. Prevención: logrotate/journald SystemMaxUse, logs a stdout, alertas de disco al 80%.")
class Inc007:
    def inject(self, s):
        n = node_by_idx(s, self.cluster, 1)
        n["x-sim"].setdefault("big_files", {})["/var/log/app/debug-dump-20261213.log"] = 78.0
        n["x-sim"]["disk"]["journal_gb"] = 9.4
        k8s.set_node_condition(n, "DiskPressure", "True", "KubeletHasDiskPressure", "kubelet has disk pressure")
        s.put("Node", n["metadata"]["name"], n, "", self.cluster)
        k8s.emit_event(s, self.cluster, "default", "Node", n["metadata"]["name"], "Warning", "EvictionThresholdMet", "Attempting to reclaim ephemeral-storage")
        self.node = n["metadata"]["name"]

    def check(self, s):
        bad = [n["metadata"]["name"] for n in s.list("Node", "", self.cluster) if k8s.node_condition(n, "DiskPressure")]
        if bad:
            return False, f"nodo(s) con DiskPressure: {', '.join(bad)}"
        for kind, name, ns in (("Deployment", "php-api", "backend"), ("Deployment", "webapp", "web")):
            ok, why = wl_healthy(s, self.cluster, kind, name, ns)
            if not ok:
                return ok, why
        return True, ""


@incident("INC-008", "Latencia p95 > 2s en la API (Black Friday)", "aks-prod", "SEV2", "Observabilidad / escalado",
          "Alerta HighLatencyP95 en php-api. Marketing lanzó una campaña y el tráfico se ha triplicado.",
          ["Mide antes de tocar: promtool query / curl a Prometheus: http_requests_total, http_request_duration_seconds:p95 por servicio.",
           "kubectl top pods -n backend: ¿CPU al límite? ¿Cuántas réplicas hay frente a la carga (rps)?",
           "Escala horizontalmente: kubectl scale deploy/php-api --replicas=N o kubectl autoscale deploy/php-api --min=3 --max=12 --cpu-percent=70.",
           "Verifica que la p95 vuelve por debajo de 0.5s."],
          ["rps", "tráfico", "trafico", "escal", "hpa", "réplica", "replica", "cpu", "capacidad"],
          "La carga (≈900 rps) superaba con creces la capacidad de las réplicas (≈150 rps/pod): saturación de CPU y colas → latencia. "
          "Fix: escalar / HPA; prevención: HPA con métricas, pruebas de carga antes de campañas, capacity planning.")
class Inc008:
    def inject(self, s):
        w = s.get("Deployment", "php-api", "backend", self.cluster)
        w["x-sim"]["rps"] = 900
        s.put("Deployment", "php-api", w, "backend", self.cluster)

    def check(self, s):
        w = s.get("Deployment", "php-api", "backend", self.cluster)
        ld = k8s.workload_load(s, self.cluster, w)
        if ld["p95"] > 0.5:
            return False, f"p95 actual {ld['p95']}s (carga {ld['load']}x)"
        return wl_healthy(s, self.cluster, "Deployment", "php-api", "backend")


@incident("INC-009", "Pipeline de go-payments en rojo bloquea las releases", "gke-dev", "SEV3", "CI/CD / Go",
          "El último commit a main de go-payments rompió el pipeline. Nadie puede desplegar pagos hasta que esté verde.",
          ["cd ~/repos/go-payments && git pull && gh run list → gh run view <id> --log-failed",
           "Reproduce en local: go test ./... -v. ¿Qué caso falla y por qué?",
           "Lee payment.go y git log -p -1: ¿qué cambió en el redondeo de la comisión?",
           "Arregla el código (o git revert), go test, commit y git push. Comprueba que el pipeline vuelve a verde."],
          ["redonde", "round", "fee", "test", "revert", "commit"],
          "Un commit 'simplificó' Fee() quitando el redondeo al alza: 1001 céntimos daban 15 en vez de 16. Los tests unitarios lo detectaron en CI "
          "(¡el pipeline hizo su trabajo!). Fix: revert o corregir y push. Prevención: tests obligatorios en PR + branch protection.")
class Inc009:
    REPO = "repos/go-payments"
    BUG = """package main

// Fee calcula la comisión en céntimos (1.5%).
func Fee(amount int64) int64 {
\treturn amount * 15 / 1000
}
"""

    def inject_sess(self, sess):
        root = f"{sess.home}/{self.REPO}"
        repo = gitsim.load(sess, root)
        head = repo["remote_refs"]["main"]
        tree = dict(gitsim.commit_tree(repo, head))
        tree["payment.go"] = self.BUG
        cid = gitsim.make_commit(repo, tree, "refactor: simplifica cálculo de comisión", "Marcos Dev <marcos@tienda.example.com>", head)
        repo["remote_refs"]["main"] = cid
        gitsim.save(sess, root, repo)
        from . import ci
        sess.state.setdefault("incident_data", {})["INC-009"] = {"bad_commit": cid}
        ci.trigger(sess, root, cid, "main", "push")

    def check_sess(self, sess):
        from . import ci
        root = f"{sess.home}/{self.REPO}"
        repo = gitsim.load(sess, root)
        bad = sess.state.get("incident_data", {}).get("INC-009", {}).get("bad_commit")
        runs = [r for r in ci.runs_for(sess, root) if r["branch"] == "main" and r["event"] in ("push", "jenkins")]
        if not runs:
            return False, "no hay ejecuciones del pipeline"
        if runs[0]["commit"] == bad or runs[0]["conclusion"] != "success":
            return False, f"el último pipeline de main ({runs[0]['id']}) está en '{runs[0]['conclusion']}'"
        if repo["remote_refs"]["main"] != runs[0]["commit"]:
            return False, "origin/main tiene commits sin pipeline verde"
        return True, ""


@incident("INC-010", "Pods Pending en preproducción tras cambiar recursos", "gke-pre", "SEV3", "Kubernetes / scheduling",
          "Tras un cambio de recursos, go-orders en gke-pre no tiene pods corriendo: todos 'Pending'.",
          ["kubectl --context gke-pre -n microservices get pods; kubectl describe pod <pod> → Events (FailedScheduling).",
           "¿Qué dice el mensaje 'Insufficient memory'? Compara requests.memory del pod con kubectl describe node → Allocatable.",
           "Corrige requests (kubectl set resources ... --requests=memory=128Mi) o añade nodos más grandes (gcloud container clusters resize / node-pools)."],
          ["request", "memor", "allocatable", "insufficient", "schedul"],
          "Alguien puso requests.memory=16Gi (quería 16Mi o confundió requests con limits). Ningún nodo (e2-standard-4, ~12.8Gi allocatable) puede alojarlo: FailedScheduling. "
          "Fix: requests realistas. Prevención: LimitRange/ResourceQuota y revisión de PR en los overlays.")
class Inc010:
    def inject(self, s):
        w = s.get("Deployment", "go-orders", "microservices", self.cluster)
        k8s.main_container(w).setdefault("resources", {}).setdefault("requests", {})["memory"] = "16Gi"
        bump(w, "kubectl apply -k overlays/gke-pre (requests.memory=16Gi)")
        s.put("Deployment", "go-orders", w, "microservices", self.cluster)
        for p in k8s.owned_pods(s, self.cluster, "microservices", "Deployment", "go-orders"):
            s.delete("Pod", p["_name"], "microservices", self.cluster)

    def check(self, s):
        return wl_healthy(s, self.cluster, "Deployment", "go-orders", "microservices")


@incident("INC-011", "La API de preproducción no está lista (readiness falla)", "aks-pre", "SEV3", "MySQL / Kubernetes",
          "En pre, php-api está Running pero 0/2 Ready. El ingress devuelve 503.",
          ["kubectl -n backend describe pod: 'Readiness probe failed'. ¿Qué dicen los logs de la app?",
           "¿Responde la dependencia? kubectl -n data get sts,pods,endpoints",
           "kubectl -n data scale sts/mysql --replicas=1 y espera: kubectl -n data rollout status sts/mysql"],
          ["mysql", "statefulset", "réplica", "replica", "0", "endpoint", "dependen"],
          "El StatefulSet de MySQL estaba escalado a 0 (tras una prueba de restauración no se volvió a levantar): el Service no tiene endpoints "
          "y la readiness de php-api (que comprueba la BD) falla. Prevención: alertas sobre kube_statefulset_status_replicas_ready y runbooks de restore.")
class Inc011:
    def inject(self, s):
        w = s.get("StatefulSet", "mysql", "data", self.cluster)
        w["spec"]["replicas"] = 0
        s.put("StatefulSet", "mysql", w, "data", self.cluster)

    def check(self, s):
        ok, why = wl_healthy(s, self.cluster, "StatefulSet", "mysql", "data")
        if not ok:
            return ok, why
        return wl_healthy(s, self.cluster, "Deployment", "php-api", "backend")


@incident("INC-012", "Producción con configuración de preproducción (drift de Kustomize)", "aks-prod", "SEV2", "Kustomize",
          "Los logs de prod dicen APP_ENV=staging, hay solo 2 réplicas de php-api y la versión no coincide con la release aprobada.",
          ["Compara el estado vivo con Git: kubectl diff -k ~/repos/platform-k8s/overlays/aks-prod (contexto aks-prod).",
           "kubectl -n backend get cm php-api-config -o yaml; kubectl -n backend get deploy php-api -o jsonpath='{.spec.template.spec.containers[0].image}'",
           "Mira las anotaciones/rollout history: ¿desde qué overlay se aplicó?",
           "Reaplica el overlay correcto con el contexto correcto: kubectl --context aks-prod apply -k overlays/aks-prod"],
          ["overlay", "kustomize", "contexto", "context", "aks-pre", "drift"],
          "Alguien ejecutó 'kubectl apply -k overlays/aks-pre' con el contexto apuntando a aks-prod. Fix: reaplicar overlays/aks-prod. "
          "Prevención: kubectx con prompt visible, CI/CD/GitOps como única vía a prod, RBAC restringido y comprobación de contexto en los scripts.")
class Inc012:
    def inject_sess(self, sess):
        from .. import k8s_apply
        objs = kustomize.build(sess.vfs, f"{sess.home}/repos/platform-k8s/overlays/aks-pre")
        for o in objs:
            if o["kind"] in ("Deployment", "ConfigMap") and o["metadata"]["name"] in ("php-api", "php-api-config", "webapp"):
                k8s_apply.apply_object(sess.store, self.cluster, o, "default", src="overlays/aks-pre", mode="apply",
                                       record="kubectl apply -k overlays/aks-pre")
        w = sess.store.get("Deployment", "php-api", "backend", self.cluster)
        restart_template(w)
        sess.store.put("Deployment", "php-api", w, "backend", self.cluster)

    def check_sess(self, sess):
        objs = kustomize.build(sess.vfs, f"{sess.home}/repos/platform-k8s/overlays/aks-prod")
        s = sess.store
        for o in objs:
            name, ns = o["metadata"]["name"], o["metadata"].get("namespace")
            if o["kind"] == "ConfigMap" and name == "php-api-config":
                live = s.get("ConfigMap", name, ns, self.cluster)
                if (live or {}).get("data") != o.get("data"):
                    return False, "php-api-config no coincide con overlays/aks-prod"
            if o["kind"] == "Deployment" and name in ("php-api", "webapp"):
                live = s.get("Deployment", name, ns, self.cluster)
                if k8s.main_container(live)["image"] != k8s.main_container(o)["image"]:
                    return False, f"{name}: imagen {k8s.main_container(live)['image']} ≠ {k8s.main_container(o)['image']} (Git)"
                if int(live["spec"].get("replicas", 1)) < int(o["spec"].get("replicas", 1)):
                    return False, f"{name}: réplicas {live['spec'].get('replicas')} < {o['spec'].get('replicas')} (Git)"
        return wl_healthy(s, self.cluster, "Deployment", "php-api", "backend")


@incident("INC-013", "Nodo NotReady en producción GKE", "gke-prod", "SEV2", "Linux / kubelet",
          "Un nodo de gke-prod aparece NotReady tras un mantenimiento del SO. La capacidad del clúster está reducida.",
          ["kubectl get nodes; kubectl describe node <nodo> → Conditions ('Kubelet stopped posting node status').",
           "Entra al nodo (gcloud compute ssh / ssh <nodo>) y revisa el servicio: systemctl status kubelet; journalctl -u kubelet -n 50",
           "El kubelet se niega a arrancar con swap activa: sudo swapoff -a (y quítala de /etc/fstab), luego sudo systemctl restart kubelet."],
          ["swap", "kubelet", "fstab"],
          "El mantenimiento dejó un /swapfile activo; el kubelet (failSwapOn=true) no arranca → el nodo deja de reportar y queda NotReady. "
          "Fix: swapoff -a, quitar de fstab y reiniciar kubelet. Prevención: imágenes de nodo inmutables / node auto-repair (GKE), no tocar nodos a mano.")
class Inc013:
    def inject(self, s):
        n = node_by_idx(s, self.cluster, 0)
        n["x-sim"]["swap"] = True
        n["x-sim"]["kubelet"] = "failed"
        k8s.set_node_condition(n, "Ready", "Unknown", "NodeStatusUnknown", "Kubelet stopped posting node status.")
        s.put("Node", n["metadata"]["name"], n, "", self.cluster)
        self.node = n["metadata"]["name"]

    def check(self, s):
        bad = [n["metadata"]["name"] for n in s.list("Node", "", self.cluster) if not k8s.node_ready(n)]
        if bad:
            return False, f"nodo(s) NotReady: {', '.join(bad)}"
        n = node_by_idx(s, self.cluster, 0)
        if n["x-sim"].get("swap"):
            return False, "la swap sigue activa en el nodo"
        return True, ""


INC_BY_ID = {cls.id: cls for cls in INCIDENTS}


def _inc_rows(sess):
    return {r[0]: r for r in sess.conn.execute("SELECT incident_id,status,started_at,resolved_at,hints_used,rca,score FROM cmd_incidents WHERE user_id=?", (sess.uid,))}


def _inject(sess, cls):
    inst = cls()
    if hasattr(inst, "inject_sess"):
        inst.inject_sess(sess)
    else:
        inst.inject(sess.store)
    recon(sess.store, cls.cluster)


def _check(sess, cls):
    inst = cls()
    recon(sess.store, cls.cluster)
    if hasattr(inst, "check_sess"):
        return inst.check_sess(sess)
    return inst.check(sess.store)


def _score_rca(cls, rca):
    rca_l = (rca or "").lower()
    hits = [k for k in cls.rca_keywords if k in rca_l]
    return min(30, 10 * len(hits)), hits


@command("incident", "incidente", help="Incidentes de producción: list, start, status, hint, check, resolve --rca, abandon", area=A,
         usage="incident list | incident start INC-001 | incident hint | incident check | incident resolve --rca \"causa raíz\"")
def incident_cmd(sess, args, stdin):
    sub = args[0] if args else "list"
    rows = _inc_rows(sess)
    active = sess.state.get("active_incident")
    if sub in ("list", "ls"):
        out = []
        for cls in INCIDENTS:
            r = rows.get(cls.id)
            st = r[1] if r else "pendiente"
            col = {"resolved": "green", "active": "yellow", "abandoned": "gray"}.get(st, None)
            out.append([cls.id, cls.severity, cls.cluster, cls.area, c(st, col) if col else st, str(r[6]) if r and r[6] is not None else "-", cls.title])
        return table(["ID", "SEV", "CLÚSTER", "ÁREA", "ESTADO", "PUNTOS", "TÍTULO"], out) + \
            "\n\nEmpieza con: incident start <ID>   (un incidente activo a la vez; los fallos se inyectan en TU mundo)"
    if sub == "start":
        if len(args) < 2:
            raise Fail("uso: incident start <ID>  (incident list para ver la lista)")
        iid = args[1].upper()
        cls = INC_BY_ID.get(iid)
        if not cls:
            raise Fail(f"incidente desconocido: {iid}")
        if active and active != iid:
            raise Fail(f"ya tienes activo {active}. Resuélvelo (incident resolve) o abandónalo (incident abandon).")
        if sess.role == "viewer" or (sess.role == "developer" and cls.cluster.endswith("prod")):
            raise Fail(f"tu rol ({sess.role}) no puede escribir en {cls.cluster}: este incidente requiere el rol sre"
                       + (" (los developers pueden practicar los de dev/pre)" if sess.role == "developer" else ""))
        if active != iid:
            _inject(sess, cls)
        sess.state["active_incident"] = iid
        sess.save()
        sess.conn.execute("INSERT INTO cmd_incidents(user_id,incident_id,status,started_at,hints_used) VALUES(?,?,?,?,0) "
                          "ON CONFLICT(user_id,incident_id) DO UPDATE SET status='active', started_at=excluded.started_at, resolved_at=NULL, hints_used=0, rca=NULL, score=NULL",
                          (sess.uid, iid, "active", now_iso()))
        ctx_note = "" if cls.cluster in sess.state["contexts"] else \
            f"\n⚠ No tienes credenciales de {cls.cluster}: " + (f"az login && az aks get-credentials -g rg-tienda-{cls.cluster.split('-')[1]} -n {cls.cluster}" if cls.cluster.startswith("aks")
                                                               else f"gcloud auth login && gcloud config set project tienda-{cls.cluster.split('-')[1]} && gcloud container clusters get-credentials {cls.cluster} --region europe-west1")
        return join([c(f"🚨 {cls.id} [{cls.severity}] {cls.title}", "red"), f"   Clúster: {cls.cluster}   Área: {cls.area}", "",
                     f"   {cls.summary}", "", "   Objetivo: restaurar el servicio y documentar la causa raíz.",
                     "   Comandos: incident status | incident hint | incident check | incident resolve --rca \"...\"" + ctx_note])
    if sub == "status":
        if not active:
            return "No hay incidente activo. 'incident list' / 'incident start <ID>'."
        cls = INC_BY_ID[active]
        r = rows.get(active)
        return join([f"{cls.id} [{cls.severity}] {cls.title}", f"Clúster: {cls.cluster}", f"Iniciado hace {age(r[2]) if r else '?'}",
                     f"Pistas usadas: {r[4] if r else 0}/{len(cls.hints)}", "", cls.summary])
    if sub in ("hint", "pista"):
        if not active:
            raise Fail("no hay incidente activo")
        cls = INC_BY_ID[active]
        used = rows[active][4] if active in rows else 0
        if used >= len(cls.hints):
            return "Ya has visto todas las pistas:\n" + join(f"  {i + 1}. {h}" for i, h in enumerate(cls.hints))
        sess.conn.execute("UPDATE cmd_incidents SET hints_used=hints_used+1 WHERE user_id=? AND incident_id=?", (sess.uid, active))
        return c(f"Pista {used + 1}/{len(cls.hints)} (-10 puntos): ", "yellow") + cls.hints[used]
    if sub == "check":
        if not active:
            raise Fail("no hay incidente activo")
        ok, why = _check(sess, INC_BY_ID[active])
        return c("✓ El servicio está restaurado. Documenta la causa raíz: incident resolve --rca \"...\"", "green") if ok else \
            Result(c(f"✗ Aún no: {why}", "red"), "", 1)
    if sub == "resolve":
        if not active:
            raise Fail("no hay incidente activo")
        cls = INC_BY_ID[active]
        rca = ""
        if "--rca" in args:
            i = args.index("--rca")
            rca = " ".join(args[i + 1:])
        ok, why = _check(sess, cls)
        if not ok:
            return Result(c(f"✗ El incidente no está resuelto: {why}", "red") + "\n(usa 'incident hint' si te atascas)", "", 1)
        if not rca:
            rca = sess.readline("Causa raíz (RCA) en una frase: ") if sess.interactive else ""
        hints = rows[active][4] if active in rows else 0
        bonus, hits = _score_rca(cls, rca)
        score = max(0, 70 - 10 * hints) + bonus
        sess.conn.execute("UPDATE cmd_incidents SET status='resolved', resolved_at=?, rca=?, score=? WHERE user_id=? AND incident_id=?",
                          (now_iso(), rca, score, sess.uid, active))
        sess.state["active_incident"] = None
        sess.save()
        return join([c(f"✓ {cls.id} resuelto. Puntuación: {score}/100", "green"),
                     f"   servicio restaurado: 70 - {10 * hints} (pistas) | RCA: +{bonus} (conceptos: {', '.join(hits) or 'ninguno reconocido'})",
                     "", c("Análisis de referencia:", "bold"), "   " + cls.explain])
    if sub == "abandon":
        if not active:
            raise Fail("no hay incidente activo")
        sess.conn.execute("UPDATE cmd_incidents SET status='abandoned' WHERE user_id=? AND incident_id=?", (sess.uid, active))
        sess.state["active_incident"] = None
        sess.save()
        return f"{active} abandonado (el fallo sigue en tu mundo; puedes arreglarlo igualmente o usar reset-world).\nSolución de referencia: {INC_BY_ID[active].explain}"
    if sub == "show" and len(args) > 1:
        cls = INC_BY_ID.get(args[1].upper())
        if not cls:
            raise Fail("incidente desconocido")
        r = rows.get(cls.id)
        out = [f"{cls.id} [{cls.severity}] {cls.title}", cls.summary]
        if r and r[1] == "resolved":
            out += ["", f"Tu RCA: {r[5]}", f"Puntuación: {r[6]}", "", "Referencia: " + cls.explain]
        return join(out)
    raise Fail("uso: incident list|start <ID>|status|hint|check|resolve --rca \"...\"|abandon|show <ID>")


# ====================================================================== TAREAS
def _ctx(sess, cl):
    return cl in sess.state.get("contexts", [])


def _file(sess, p):
    return sess.wvfs().isfile(p) if hasattr(sess, "wvfs") else False


def _ws_vfs(sess):
    return sess.wvfs()


TASKS = [
    ("T01", "Kubernetes", "Obtén credenciales de aks-prod y gke-prod (az aks get-credentials / gcloud ... get-credentials)",
     lambda s: _ctx(s, "aks-prod") and _ctx(s, "gke-prod")),
    ("T02", "Kubernetes", "Crea el namespace 'sandbox' en aks-dev con la etiqueta team=plataforma",
     lambda s: (s.store.get("Namespace", "sandbox", "", "aks-dev") or {}).get("metadata", {}).get("labels", {}).get("team") == "plataforma"),
    ("T03", "Kubernetes", "Escala webapp en aks-dev a 3 réplicas y verifica que están Ready",
     lambda s: wl_healthy(s.store, "aks-dev", "Deployment", "webapp", "web")[0] and s.store.get("Deployment", "webapp", "web", "aks-dev")["spec"]["replicas"] == 3),
    ("T04", "Kubernetes", "Crea un HPA para php-api en aks-pre (min 2, max 6, CPU 70%)",
     lambda s: s.store.exists("HorizontalPodAutoscaler", "php-api", "backend", "aks-pre")),
    ("T05", "Kustomize", "Cambia la imagen de go-orders a 2.3.0 en overlays/gke-dev con 'kustomize edit set image' y aplícalo a gke-dev",
     lambda s: k8s.main_container(s.store.get("Deployment", "go-orders", "microservices", "gke-dev"))["image"].endswith(":2.3.0")),
    ("T06", "Kubernetes", "Haz cordon y drain de un nodo de aks-dev, y después uncordon (deja el nodo schedulable y con eventos de drain)",
     lambda s: any(e.get("reason") == "NodeNotSchedulable" or "drain" in json.dumps(e).lower() for e in s.store.list("Event", None, "aks-dev"))
     and all(not n["spec"].get("unschedulable") for n in s.store.list("Node", "", "aks-dev"))),
    ("T07", "CI/CD", "Haz un cambio en ~/repos/go-orders, commit y push a main con pipeline verde",
     lambda s: any(r["conclusion"] == "success" and r["event"] == "push" for r in s.store.list("ci.run") if r["repo"] == "go-orders")),
    ("T08", "CI/CD", "Construye y publica registry.tienda.io/webapp:3.3.0 (docker build + docker push) desde ~/repos/webapp",
     lambda s: "3.3.0" in (s.store.get("registry.repo", "registry.tienda.io/webapp") or {}).get("tags", {})),
    ("T09", "PHP", "Ejecuta los tests y el análisis estático del backend PHP sin errores (composer install, phpunit, phpstan)",
     lambda s: s.wvfs().isdir(f"{s.home}/repos/php-backend/vendor")),
    ("T10", "MySQL", "Haz un backup consistente de la BD tienda de aks-dev en ~/backups/tienda.sql (mysqldump --single-transaction)",
     lambda s: s.wvfs().isfile(f"{s.home}/backups/tienda.sql") and "CREATE TABLE" in s.wvfs().read(f"{s.home}/backups/tienda.sql")),
    ("T11", "MySQL", "Activa el slow query log en MySQL de aks-dev (slow_query_log=ON, long_query_time=1)",
     lambda s: (lambda m: m["variables"]["slow_query_log"] == "ON" and float(m["variables"]["long_query_time"]) <= 1)(s.store.get("mysql.server", "mysql", "data", "aks-dev"))),
    ("T12", "MongoDB", "Crea un índice sobre 'customer' en orders.orders (gke-dev)",
     lambda s: any("customer" in ix["key"] for ix in s.store.get("mongodb.server", "mongodb", "data", "gke-dev")["indexes"].get("orders.orders", []))),
    ("T13", "Redis", "Activa la persistencia AOF en el Redis de aks-dev (appendonly yes)",
     lambda s: s.store.get("redis.server", "redis", "data", "aks-dev")["config"]["appendonly"] == "yes"),
    ("T14", "RabbitMQ", "Crea la cola durable 'audit.events' enlazada al exchange 'orders' con routing key 'order.#' en gke-dev",
     lambda s: (lambda v: "audit.events" in v["queues"] and any(b["destination"] == "audit.events" and b["source"] == "orders" for b in v["bindings"]))(
         s.store.get("rabbitmq.server", "rabbitmq", "data", "gke-dev")["vhosts"]["/"])),
    ("T15", "Observabilidad", "Crea un silencio de 2h en Alertmanager para la alerta HighLatencyP95",
     lambda s: any("HighLatencyP95" in json.dumps(x) for cl in CLUSTERS for x in s.store.list("am.silence", "monitoring", cl))),
    ("T16", "Observabilidad", "Añade una regla de alerta 'GoPaymentsDown' al ConfigMap prometheus-rules de aks-dev y valídala con promtool",
     lambda s: "GoPaymentsDown" in (s.store.get("ConfigMap", "prometheus-rules", "monitoring", "aks-dev") or {}).get("data", {}).get("alerts.yaml", "")),
    ("T17", "Linux", "Programa en tu crontab un backup diario a las 03:00 (crontab -e / crontab fichero)",
     lambda s: any(l.strip().startswith("0 3 ") for l in (s.state.get("crontab") or "").splitlines())),
    ("T18", "Cloud", "Escala el node pool de aks-pre a 4 nodos (az aks scale / nodepool scale)",
     lambda s: len(s.store.list("Node", "", "aks-pre")) == 4),
]


@command("tasks", "tareas", help="Tareas prácticas guiadas con validación automática", area=A, usage="tasks | tasks check | tasks show T05")
def tasks_cmd(sess, args, stdin):
    done = {r[0]: r[1] for r in sess.conn.execute("SELECT task_id,done_at FROM cmd_tasks_done WHERE user_id=?", (sess.uid,))}
    sub = args[0] if args else "list"
    if sub == "check":
        newly = []
        for tid, area, desc, fn in TASKS:
            if tid in done:
                continue
            try:
                ok = bool(fn(sess))
            except Exception:
                ok = False
            if ok:
                sess.conn.execute("INSERT OR IGNORE INTO cmd_tasks_done(user_id,task_id,done_at) VALUES(?,?,?)", (sess.uid, tid, now_iso()))
                newly.append(tid)
                done[tid] = now_iso()
        msg = c(f"✓ Nuevas tareas completadas: {', '.join(newly)}", "green") if newly else "Ninguna tarea nueva completada."
        return msg + f"\nProgreso: {len(done)}/{len(TASKS)}"
    if sub == "show" and len(args) > 1:
        t = next((t for t in TASKS if t[0] == args[1].upper()), None)
        if not t:
            raise Fail("tarea desconocida")
        return f"{t[0]} [{t[1]}] {t[2]}\nEstado: {'✓ completada' if t[0] in done else 'pendiente'}  (valida con 'tasks check')"
    rows = [[tid, area, c("✓", "green") if tid in done else "·", desc] for tid, area, desc, _ in TASKS]
    return table(["ID", "ÁREA", "", "TAREA"], rows) + f"\n\nCompletadas {len(done)}/{len(TASKS)}. Valida tu trabajo con 'tasks check'."


# ====================================================================== QUIZ
QUIZ = [
    ("k8s-1", "Kubernetes", "Un contenedor termina con exit code 137. ¿Qué significa normalmente?",
     ["Error de sintaxis en la app", "SIGKILL (128+9), típicamente OOMKilled", "El liveness probe pasó", "Imagen no encontrada"], 1),
    ("k8s-2", "Kubernetes", "¿Qué componente decide en qué nodo se ejecuta un pod?",
     ["kubelet", "kube-proxy", "kube-scheduler", "etcd"], 2),
    ("k8s-3", "Kubernetes", "Pod en 'Pending' con evento 'Insufficient memory'. ¿Qué miras primero?",
     ["Los logs del pod", "requests.memory del pod frente a Allocatable de los nodos", "La imagen", "El Service"], 1),
    ("k8s-4", "Kubernetes", "Diferencia entre readinessProbe y livenessProbe:",
     ["Ninguna", "Readiness saca el pod del Service; liveness reinicia el contenedor", "Liveness saca del Service; readiness reinicia", "Readiness sólo aplica a StatefulSets"], 1),
    ("k8s-5", "Kubernetes", "¿Qué comando muestra los logs del contenedor ANTERIOR (tras un crash)?",
     ["kubectl logs --previous", "kubectl describe --logs", "kubectl get events", "kubectl logs --since=0"], 0),
    ("k8s-6", "Kubernetes", "¿Para qué sirve 'kubectl drain'?",
     ["Borrar el nodo", "Marcar el nodo unschedulable y desalojar sus pods respetando PDBs", "Vaciar los logs", "Reiniciar kubelet"], 1),
    ("k8s-7", "Kubernetes", "En AKS/GKE, ¿quién gestiona el plano de control?",
     ["Tú, en tus nodos", "El proveedor cloud", "Helm", "El kubelet"], 1),
    ("kus-1", "Kustomize", "¿Qué hace 'kubectl apply -k overlays/aks-prod'?",
     ["Aplica Helm charts", "Construye base+overlay con Kustomize y aplica el resultado", "Borra recursos huérfanos", "Sólo valida YAML"], 1),
    ("kus-2", "Kustomize", "¿Dónde pones las diferencias por entorno (réplicas, imagen, env)?",
     ["En la base", "En los overlays (parches, images, replicas, configMapGenerator)", "En el Dockerfile", "En el kubeconfig"], 1),
    ("kus-3", "Kustomize", "¿Para qué sirve el hash que añade configMapGenerator al nombre del ConfigMap?",
     ["Seguridad", "Forzar rollout de los pods cuando cambia la configuración", "Compresión", "Nada"], 1),
    ("ci-1", "CI/CD", "Diferencia entre Continuous Delivery y Continuous Deployment:",
     ["Son lo mismo", "Delivery deja listo para desplegar (aprobación manual); Deployment despliega automáticamente", "Delivery es sólo CI", "Deployment no ejecuta tests"], 1),
    ("ci-2", "CI/CD", "¿Por qué 'composer install' en CI y no 'composer update'?",
     ["Es más rápido sin más", "install respeta composer.lock → builds reproducibles", "update no existe", "install no descarga nada"], 1),
    ("ci-3", "CI/CD", "¿Por qué 'npm ci' en lugar de 'npm install' en un pipeline?",
     ["Instala exactamente package-lock.json y falla si no está sincronizado", "Es un alias", "No usa red", "Actualiza dependencias"], 0),
    ("ci-4", "CI/CD", "Ventaja de un build multi-stage de Docker para Go:",
     ["Más capas", "La imagen final sólo lleva el binario (pequeña, menos superficie de ataque)", "Compila más rápido siempre", "Permite usar PHP"], 1),
    ("ci-5", "CI/CD", "¿Qué etiqueta de imagen es mejor para desplegar en producción?",
     [":latest", "Tag inmutable (versión o SHA del commit) / digest", ":prod", "Ninguna"], 1),
    ("py-1", "Python", "¿Por qué crear un entorno virtual (python3 -m venv .venv) por proyecto?",
     ["Es más rápido", "Aísla las dependencias y versiones del proyecto del Python del sistema y de otros proyectos", "Lo exige pytest", "Para usar Python 2"], 1),
    ("py-2", "Python", "En pytest, ¿qué hace 'pytest -k discount -x'?",
     ["Ejecuta sólo tests cuyo id contiene 'discount' y se detiene en el primer fallo", "Excluye los tests de 'discount'", "Mide cobertura", "Ejecuta en paralelo"], 0),
    ("py-3", "Python", "Con FastAPI, una petición con un body que no cumple el modelo Pydantic devuelve…",
     ["500 Internal Server Error", "422 Unprocessable Entity con el detalle de validación", "404 Not Found", "200 con el campo a null"], 1),
    ("jv-1", "Java", "'mvn package' falla en la fase de tests y necesitas el jar ya. Opción menos mala:",
     ["Borrar los tests", "mvn package -DskipTests, abrir incidencia y arreglar el test cuanto antes", "Cambiar a Gradle", "mvn clean"], 1),
    ("jv-2", "Java", "En Maven, ¿qué fases ejecuta 'mvn package'?",
     ["Sólo package", "validate, compile, test (incl. test-compile) y package", "clean y package", "install y deploy"], 1),
    ("ai-1", "IA en el SDLC", "Buena práctica al integrar Claude Code en el SDLC:",
     ["Aceptar todos los cambios sin revisar", "Mantener un CLAUDE.md con comandos/convenciones y revisar los cambios con tests y PR", "Darle credenciales de producción", "Desactivar los tests"], 1),
    ("db-1", "MySQL", "ERROR 1040 'Too many connections'. Primeros pasos:",
     ["Reiniciar el clúster", "SHOW PROCESSLIST, revisar max_connections, matar conexiones colgadas, revisar pools", "DROP DATABASE", "Aumentar la RAM del nodo"], 1),
    ("db-2", "MySQL", "Opción de mysqldump para un backup consistente de InnoDB sin bloquear:",
     ["--lock-all-tables", "--single-transaction", "--no-data", "--force"], 1),
    ("db-3", "MongoDB", "Una consulta en MongoDB hace COLLSCAN sobre millones de documentos. Solución típica:",
     ["Más réplicas", "Crear un índice adecuado (createIndex) y verificar con explain()", "Cambiar a MySQL", "Aumentar oplog"], 1),
    ("rd-1", "Redis", "Redis con maxmemory alcanzado y política noeviction:",
     ["Borra claves aleatorias", "Rechaza escrituras con 'OOM command not allowed'", "Escribe a disco", "Se reinicia"], 1),
    ("rd-2", "Redis", "¿Por qué no usar KEYS * en producción?",
     ["Es O(N) y bloquea Redis (single-thread); usa SCAN", "No existe", "Borra claves", "Requiere AOF"], 0),
    ("mq-1", "RabbitMQ", "Una cola crece sin parar. ¿Qué compruebas primero?",
     ["El número de consumidores y si los consumidores están sanos / ack", "El disco del nodo de CI", "La versión de Erlang", "El DNS"], 0),
    ("mq-2", "RabbitMQ", "¿Para qué sirve una dead-letter exchange (DLX)?",
     ["Cifrar mensajes", "Recibir mensajes rechazados/expirados para analizarlos o reintentar", "Balancear consumidores", "Borrar colas"], 1),
    ("pg-1", "PostgreSQL", "¿Qué formato de pg_dump permite restaurar selectivamente y en paralelo con pg_restore -j?",
     ["Plano (-Fp) siempre", "Custom (-Fc) o directory (-Fd)", "Sólo CSV", "Ninguno: hay que usar psql -f"], 1),
    ("pg-2", "PostgreSQL", "En PostGIS, ¿cómo obtienes la distancia en metros entre dos puntos WGS84 (SRID 4326)?",
     ["ST_Distance(a, b) sobre geometry", "ST_Distance(a::geography, b::geography)", "ST_Area(a, b)", "a <-> b siempre devuelve metros"], 1),
    ("kf-1", "Kafka", "En kafka-consumer-groups --describe, ¿qué indica la columna LAG?",
     ["Latencia de red del broker", "LOG-END-OFFSET menos CURRENT-OFFSET: mensajes pendientes de consumir", "Número de réplicas fuera del ISR", "Tiempo de retención restante"], 1),
    ("kf-2", "Kafka", "¿Cuándo puedes ejecutar --reset-offsets --execute sobre un consumer group?",
     ["Siempre", "Sólo cuando el grupo está inactivo (sin consumidores conectados)", "Sólo con --zookeeper", "Sólo en topics compactados"], 1),
    ("ml-1", "MLOps", "En el Model Registry de MLflow, ¿qué ventaja tiene servir 'models:/churn@champion' frente a fijar una versión?",
     ["Ninguna", "Promocionar un modelo es mover el alias, sin cambiar la configuración del despliegue", "Es más rápido de inferir", "Evita registrar métricas"], 1),
    ("ml-2", "MLOps", "¿Qué hace 'databricks bundle deploy -t dev' en un Databricks Asset Bundle?",
     ["Ejecuta el job", "Sube los ficheros y crea/actualiza los recursos (jobs, pipelines) del target dev", "Borra el workspace", "Sólo valida la sintaxis YAML"], 1),
    ("obs-1", "Observabilidad", "Los tres pilares de la observabilidad:",
     ["CPU, RAM, disco", "Métricas, logs y trazas", "Grafana, Kibana, Jaeger", "Alertas, dashboards, SLAs"], 1),
    ("obs-2", "Observabilidad", "PromQL para la tasa de peticiones por segundo de los últimos 5 minutos:",
     ["sum(http_requests_total)", "rate(http_requests_total[5m])", "http_requests_total[5m]", "increase(http_requests_total)"], 1),
    ("obs-3", "Observabilidad", "En Grafana, Loki es la fuente de datos para…",
     ["Métricas", "Logs", "Trazas", "Alertas"], 1),
    ("obs-4", "Observabilidad", "¿Por qué alertar sobre síntomas (latencia, errores) más que sobre causas (CPU)?",
     ["Porque reflejan el impacto en el usuario y reducen ruido", "Porque la CPU no se puede medir", "Da igual", "Por coste"], 0),
    ("inc-1", "Incidentes", "Ante un incidente SEV1 en producción, la prioridad es:",
     ["Encontrar la causa raíz antes de tocar nada", "Restaurar el servicio (mitigar) y después el RCA", "Escribir el postmortem", "Desplegar una versión nueva"], 1),
    ("inc-2", "Incidentes", "Un buen postmortem es…",
     ["Para buscar culpables", "Blameless: línea temporal, causa raíz, impacto y acciones preventivas", "Opcional siempre", "Sólo para SEV4"], 1),
    ("lin-1", "Linux", "Disco lleno en un nodo. Comando para encontrar qué ocupa más en /var/log:",
     ["ls -l /var/log", "du -sh /var/log/* | sort -h", "free -h", "top"], 1),
    ("lin-2", "Linux", "¿Por qué el kubelet no arranca con swap activa por defecto?",
     ["Bug", "failSwapOn: Kubernetes requiere swap desactivada para garantizar la gestión de memoria", "Por licencia", "Por el CNI"], 1),
    ("rhel-1", "Linux avanzado", "Tras 'lvextend -L +10G /dev/rhel/root' (XFS montado en /), df sigue mostrando el tamaño anterior. ¿Qué falta?",
     ["Reiniciar", "Ampliar el sistema de ficheros: xfs_growfs / (o haber usado lvextend -r)", "resize2fs /dev/rhel/root", "vgextend"], 1),
    ("rhel-2", "Linux avanzado", "httpd no arranca en RHEL al escuchar en el puerto 8081 con SELinux enforcing. Solución correcta:",
     ["setenforce 0 de forma permanente", "semanage port -a -t http_port_t -p tcp 8081", "chmod 777 /etc/httpd", "Desactivar firewalld"], 1),
    ("rhel-3", "Linux avanzado", "Montas un LV a mano y tras reiniciar ya no está montado. ¿Por qué?",
     ["LVM borra los LVs al reiniciar", "No estaba en /etc/fstab (compruébalo con findmnt --verify y mount -a)", "Falta tuned", "Por SELinux"], 1),
    ("rhel-4", "Linux avanzado", "'multipath -ll' muestra un camino 'failed faulty'. ¿Qué implica?",
     ["Se han perdido datos", "El LUN sigue accesible por los caminos activos, pero sin redundancia: hay que recuperar el camino (FC/iSCSI)", "Hay que reformatear", "El VG está corrupto"], 1),
    ("rhel-5", "Linux avanzado", "¿Qué cambio de sysctl sobrevive a un reinicio?",
     ["sysctl -w clave=valor", "Un fichero en /etc/sysctl.d/*.conf aplicado con sysctl --system", "echo valor > /proc/sys/...", "ulimit -n"], 1),
    ("aws-1", "Cloud (AWS)", "Tras 'aws eks update-kubeconfig --name eks-dev', kubectl devuelve 'You must be logged in to the server (Unauthorized)'. ¿Causa más probable?",
     ["El clúster está parado", "Tu rol IAM no tiene access entry / mapeo en aws-auth en el clúster (o la sesión SSO caducó)", "Falta instalar el CNI", "El kubeconfig está en YAML"], 1),
    ("aws-2", "Cloud (AWS)", "Para que un pod de EKS asuma un rol IAM sin claves estáticas (IRSA) hace falta:",
     ["Guardar access keys en un Secret", "Proveedor OIDC del clúster en IAM + rol con trust policy al ServiceAccount + anotación eks.amazonaws.com/role-arn", "Abrir el security group", "Un NAT Gateway"], 1),
    ("aws-3", "Cloud (AWS)", "Quieres subir EKS de 1.29 a 1.31. ¿Cómo se hace?",
     ["Directamente a 1.31", "De minor en minor: control plane a 1.30, luego nodegroups y add-ons; después repetir a 1.31", "Sólo los nodegroups", "Recreando el clúster siempre"], 1),
    ("aws-4", "Cloud (AWS)", "Un certificado de ACM se queda en PENDING_VALIDATION. ¿Qué falta normalmente?",
     ["Reiniciar el ALB", "Crear en Route 53 el registro CNAME de validación DNS que indica ACM", "Pagar el certificado", "Habilitar CloudTrail"], 1),
    ("aws-5", "Cloud (AWS)", "'aws s3 rb' en prod falla con AccessDenied siendo administrador. ¿Qué lo explica?",
     ["Bug de la CLI", "Un deny explícito (SCP o política) prevalece siempre sobre cualquier allow", "El bucket está en otra región", "Falta --force-sso"], 1),
    ("azgcp-1", "Cloud (Azure / GCP)", "Habilitas Workload Identity en AKS pero el pod sigue sin token de Azure AD. ¿Qué revisas?",
     ["La versión de Helm", "La credencial federada de la identidad (issuer del clúster y subject system:serviceaccount:<ns>:<sa> exactos) y la anotación client-id del ServiceAccount", "El SKU del Load Balancer", "El tamaño del nodo"], 1),
    ("azgcp-2", "Cloud (Azure / GCP)", "En GKE, gcloud container clusters upgrade --master a una versión dos minors por encima:",
     ["Funciona", "Falla: el control plane sólo sube de minor en minor; y los nodos no pueden ir por delante del master", "Actualiza sólo los nodos", "Borra los node pools"], 1),
    ("azgcp-3", "Cloud (Azure / GCP)", "Un túnel HA VPN en estado NO_INCOMING_PACKETS y su sesión BGP DOWN implica que:",
     ["Todo el tráfico se pierde", "Se pierde la redundancia: el tráfico va por el túnel restante hasta revisar el peer (IP, PSK, IKE)", "Hay que borrar el Cloud Router", "Es normal en HA VPN"], 1),
]


@command("quiz", help="Preguntas tipo entrevista con registro de resultados", area=A, usage="quiz [área] [-n 5] | quiz stats")
def quiz_cmd(sess, args, stdin):
    if args and args[0] == "stats":
        rows = sess.conn.execute("SELECT area, SUM(correct), COUNT(*) FROM cmd_quiz_results WHERE user_id=? GROUP BY area ORDER BY area", (sess.uid,)).fetchall()
        if not rows:
            return "Aún no has respondido preguntas. Prueba 'quiz'."
        return table(["ÁREA", "ACIERTOS", "TOTAL", "%"], [[a, ok, n, f"{100 * ok // n}%"] for a, ok, n in rows])
    n = 5
    area = None
    i = 0
    while i < len(args):
        if args[i] == "-n" and i + 1 < len(args):
            n = int(args[i + 1])
            i += 2
            continue
        area = args[i]
        i += 1
    pool = [q for q in QUIZ if not area or q[1].lower().startswith(area.lower())]
    if not pool:
        raise Fail(f"no hay preguntas del área '{area}'. Áreas: {', '.join(sorted({q[1] for q in QUIZ}))}")
    answers = [l.strip() for l in (stdin or "").splitlines() if l.strip()]
    qs = random.sample(pool, min(n, len(pool)))
    out, good = [], 0
    for k, (qid, qarea, text, opts, right) in enumerate(qs, 1):
        block = [f"\n[{k}/{len(qs)}] ({qarea}) {text}"] + [f"   {chr(97 + j)}) {o}" for j, o in enumerate(opts)]
        if sess.interactive and not answers:
            print(join(block))
            ans = sess.readline("Respuesta (a/b/c/d): ").strip().lower()
        else:
            out += block
            ans = answers.pop(0).lower() if answers else ""
        ok = ans[:1] == chr(97 + right)
        good += ok
        sess.conn.execute("INSERT INTO cmd_quiz_results(user_id,ts,area,question_id,correct) VALUES(?,?,?,?,?)", (sess.uid, now_iso(), qarea, qid, int(ok)))
        fb = c("✓ Correcto", "green") if ok else c(f"✗ Incorrecto. Respuesta: {chr(97 + right)}) {opts[right]}", "red")
        if sess.interactive and out == []:
            print(fb)
        else:
            out.append(fb)
    out.append(f"\nResultado: {good}/{len(qs)}  (historial: quiz stats)")
    return join(out)


# ====================================================================== PROGRESO / AYUDA / MUNDO
@command("progress", "progreso", help="Resumen de tu progreso (incidentes, tareas, quiz, comandos)", area=A)
def progress_cmd(sess, args, stdin):
    inc = sess.conn.execute("SELECT COUNT(*), COALESCE(SUM(score),0) FROM cmd_incidents WHERE user_id=? AND status='resolved'", (sess.uid,)).fetchone()
    tasks = sess.conn.execute("SELECT COUNT(*) FROM cmd_tasks_done WHERE user_id=?", (sess.uid,)).fetchone()[0]
    q = sess.conn.execute("SELECT COALESCE(SUM(correct),0), COUNT(*) FROM cmd_quiz_results WHERE user_id=?", (sess.uid,)).fetchone()
    h = sess.conn.execute("SELECT COUNT(*), SUM(CASE WHEN rc=0 THEN 1 ELSE 0 END) FROM cmd_history WHERE user_id=?", (sess.uid,)).fetchone()
    top = sess.conn.execute("SELECT substr(command,1,instr(command||' ',' ')-1) AS cmd, COUNT(*) n FROM cmd_history WHERE user_id=? GROUP BY cmd ORDER BY n DESC LIMIT 8", (sess.uid,)).fetchall()
    used = {r[0] for r in sess.conn.execute("SELECT DISTINCT substr(command,1,instr(command||' ',' ')-1) FROM cmd_history WHERE user_id=?", (sess.uid,))}
    by_area = []
    for area, names in AREAS.items():
        tot = len(names)
        u = len([nm for nm in names if nm in used])
        by_area.append([area, f"{u}/{tot}", "█" * int(10 * u / tot) + "░" * (10 - int(10 * u / tot))])
    return join([c(f"Progreso de {sess.username} ({sess.role})", "bold"),
                 f"  Incidentes resueltos: {inc[0]}/{len(INCIDENTS)}   puntos: {inc[1]}",
                 f"  Tareas completadas:   {tasks}/{len(TASKS)}",
                 f"  Quiz:                 {q[0]}/{q[1]} aciertos",
                 f"  Comandos ejecutados:  {h[0]} ({h[1] or 0} con éxito)",
                 "", "Cobertura de comandos por área:", table(["ÁREA", "USADOS", ""], by_area),
                 "", "Más usados: " + ", ".join(f"{a}({n})" for a, n in top)])


@command("help", "ayuda", help="Guía del simulador y lista de comandos por área", area=A, usage="help | help <comando> | help <área>")
def help_cmd(sess, args, stdin):
    if args:
        name = args[0]
        if name in COMMANDS:
            fn = COMMANDS[name]
            main = fn._names[0]
            h, u = HELP.get(main, ("", ""))
            return join([f"{name} — {h}", f"Uso: {u}" if u else "", f"Alias: {', '.join(fn._names)}" if len(fn._names) > 1 else ""]).strip()
        area = next((a for a in AREAS if a.lower().startswith(name.lower())), None)
        if area:
            return table(["COMANDO", "DESCRIPCIÓN"], [[n, HELP[n][0]] for n in sorted(AREAS[area])])
        raise Fail(f"help: no hay ayuda para '{name}'")
    return join([c("Simulador DevOps/SRE — AKS · GKE · Kustomize · CI/CD · MySQL · MongoDB · Redis · RabbitMQ · Grafana", "bold"), "",
                 "Tienes una estación de trabajo Linux con repos en ~/repos y acceso a 6 clústeres (aks/gke × dev/pre/prod).",
                 "Todo lo que hagas se guarda en la base de datos y sigue ahí la próxima vez que entres.", "",
                 c("Por dónde empezar:", "bold"),
                 "  cat ~/README.txt            descripción del entorno",
                 "  kubectl config get-contexts contextos disponibles (prod requiere get-credentials)",
                 "  incident list               incidentes de producción para resolver",
                 "  tasks                       tareas prácticas con validación",
                 "  quiz                        preguntas tipo entrevista",
                 "  progress                    tu progreso", "",
                 c("Áreas (help <área> para ver sus comandos):", "bold")] +
                [f"  {a:<22} {len(n):>3} comandos: {', '.join(sorted(n)[:8])}{'…' if len(n) > 8 else ''}" for a, n in AREAS.items()] +
                ["", "help <comando> muestra el uso; muchos comandos aceptan --help. Pipes, redirecciones, &&, ||, $(...), heredocs y alias funcionan."])


@command("commands", help="Lista todos los comandos disponibles", area=A)
def commands_cmd(sess, args, stdin):
    return join(sorted(COMMANDS))


@command("users", help="Usuarios del simulador (sre: crear usuarios)", area=A, usage="users | users add <nombre> <rol>")
def users_cmd(sess, args, stdin):
    if args and args[0] == "add":
        if sess.role != "sre":
            raise Fail("users add: sólo un usuario con rol sre puede crear usuarios")
        if len(args) < 3:
            raise Fail(f"uso: users add <nombre> <rol>  (roles: {', '.join(ROLES)})")
        pw = sess.read_secret("Contraseña para el nuevo usuario: ")
        create_user(sess.conn, args[1], pw, args[2])
        return f"usuario {args[1]} ({args[2]}) creado; su mundo se generará en su primer login"
    rows = [[u[1], u[2], u[3][:10], u[4][:16] if u[4] else "-", "← tú" if u[0] == sess.uid else ""] for u in list_users(sess.conn)]
    return table(["USUARIO", "ROL", "CREADO", "ÚLTIMO LOGIN", ""], rows)


@command("roles", help="Describe los roles y permisos", area=A)
def roles_cmd(sess, args, stdin):
    return join(f"{r:<10} {d}" for r, d in ROLES.items()) + f"\n\nTu rol: {sess.role}"


@command("reset-world", help="Restaura tu mundo al estado inicial (borra tus cambios; conserva progreso)", area=A, usage="reset-world --yes")
def reset_world(sess, args, stdin):
    if "--yes" not in args:
        ans = sess.readline("Esto borra TODOS tus cambios (clústeres, ficheros, repos). El progreso se conserva. Escribe 'reset' para confirmar: ") if sess.interactive else ""
        if ans.strip() != "reset":
            return "Cancelado."
    from ..seed import seed_world
    sess.conn.execute("UPDATE cmd_incidents SET status='abandoned' WHERE user_id=? AND status='active'", (sess.uid,))
    saved = sess.conn.execute("SELECT incident_id,status,started_at,resolved_at,hints_used,rca,score FROM cmd_incidents WHERE user_id=?", (sess.uid,)).fetchall()
    wipe_world(sess.conn, sess.uid)
    seed_world(sess.conn, sess.user)
    for r in saved:
        sess.conn.execute("INSERT OR REPLACE INTO cmd_incidents(user_id,incident_id,status,started_at,resolved_at,hints_used,rca,score) VALUES(?,?,?,?,?,?,?,?)", (sess.uid,) + tuple(r))
    from ..db import load_state
    sess.state = load_state(sess.conn, sess.uid)
    return "Mundo restaurado. Bienvenido de nuevo a ~."
