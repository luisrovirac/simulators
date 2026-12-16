/* =========================================================================
   Temario: bloques, subtemas y apuntes de estudio.
   Fuente: docs/propuestaWorkKubernetesCicdEndtoend.md
   ========================================================================= */
(function () {
  "use strict";

  var BLOQUES = [
    {
      id: "b1",
      nombre: "Kubernetes, AKS/GKE y entornos",
      icono: "☸️",
      color: "#38bdf8",
      resumen:
        "Contenedores, orquestación, plano de control, nodos, objetos de la API, redes, escalado, almacenamiento y las particularidades de AKS y GKE."
    },
    {
      id: "b2",
      nombre: "Kustomize",
      icono: "🧱",
      color: "#a78bfa",
      resumen:
        "Bases y overlays, parches, réplicas, imágenes, variables de entorno y el flujo kubectl apply -k para dev, preproducción y producción."
    },
    {
      id: "b3",
      nombre: "CI/CD para PHP, Go y webapps",
      icono: "🚀",
      color: "#34d399",
      resumen:
        "Integración, entrega y despliegue continuo; etapas del pipeline, imágenes Docker, microservicios y resiliencia."
    },
    {
      id: "b4",
      nombre: "MySQL, MongoDB, Redis y RabbitMQ",
      icono: "🗄️",
      color: "#fbbf24",
      resumen:
        "Modelos de datos, operación y mantenimiento: backups, réplicas, failover, recursos, colas y comunicación asíncrona."
    },
    {
      id: "b5",
      nombre: "Observabilidad con Grafana",
      icono: "📊",
      color: "#f472b6",
      resumen:
        "Métricas, logs y trazas; Prometheus, Loki y Tempo; dashboards, alertas, latencia, QPS y cuellos de botella."
    },
    {
      id: "b6",
      nombre: "Incidencias: del clúster al código",
      icono: "🛠️",
      color: "#fb7185",
      resumen:
        "Diagnóstico con kubectl, eventos y logs, códigos de salida, OOMKilled, exit 137, SIGKILL, RCA y prevención."
    }
  ];

  var SUBTEMAS = [
    { id: "s1", bloque: "b1", nombre: "Fundamentos de contenedores y Kubernetes", corto: "Contenedores y K8s" },
    { id: "s2", bloque: "b1", nombre: "Clúster, plano de control, nodos, pods y auto-reparación", corto: "Clúster y auto-reparación" },
    { id: "s3", bloque: "b1", nombre: "Manifiestos YAML y kubectl", corto: "YAML y kubectl" },
    { id: "s4", bloque: "b1", nombre: "Redes, escalado y almacenamiento en Kubernetes", corto: "Redes, escalado y storage" },
    { id: "s5", bloque: "b1", nombre: "AKS y GKE como servicios gestionados", corto: "AKS y GKE" },
    { id: "s6", bloque: "b1", nombre: "Entornos: desarrollo, preproducción y producción", corto: "Entornos" },

    { id: "s7", bloque: "b2", nombre: "Kustomize: bases, overlays, parches y réplicas", corto: "Base, overlays y parches" },
    { id: "s8", bloque: "b2", nombre: "Imágenes, variables de entorno y kubectl apply -k", corto: "Imágenes, env y apply -k" },

    { id: "s9", bloque: "b3", nombre: "CI/CD: Integración, Entrega y Despliegue Continuo", corto: "CI vs CD vs Deployment" },
    { id: "s10", bloque: "b3", nombre: "Pipelines: build, tests, imágenes Docker y despliegue", corto: "Etapas del pipeline" },
    { id: "s11", bloque: "b3", nombre: "Backend PHP: Composer, análisis estático y PHPUnit", corto: "Pipeline PHP" },
    { id: "s12", bloque: "b3", nombre: "Go: compilación, binarios, tests y microservicios", corto: "Pipeline Go" },
    { id: "s13", bloque: "b3", nombre: "Webapps: build, tests y despliegue", corto: "Pipeline webapp" },
    { id: "s14", bloque: "b3", nombre: "Microservicios y comunicación HTTP/mensajería", corto: "Microservicios" },

    { id: "s15", bloque: "b4", nombre: "MySQL, SQL y bases de datos relacionales", corto: "MySQL y SQL" },
    { id: "s16", bloque: "b4", nombre: "MongoDB, NoSQL, JSON/BSON y esquema flexible", corto: "MongoDB" },
    { id: "s17", bloque: "b4", nombre: "Redis: clave-valor, caché, sesiones y persistencia", corto: "Redis" },
    { id: "s18", bloque: "b4", nombre: "RabbitMQ, AMQP, brokers, colas y pub/sub", corto: "RabbitMQ y AMQP" },
    { id: "s19", bloque: "b4", nombre: "Comunicación asíncrona y tolerancia a fallos", corto: "Asíncrono y resiliencia" },
    { id: "s20", bloque: "b4", nombre: "Mantenimiento: salud, backups, parches, réplicas y failover", corto: "Mantenimiento y failover" },

    { id: "s21", bloque: "b5", nombre: "Observabilidad: pilares y stack Grafana/Prometheus/Loki/Tempo", corto: "Pilares y stack" },
    { id: "s22", bloque: "b5", nombre: "Dashboards, alertas, latencia, QPS y cuellos de botella", corto: "Alertas y rendimiento" },

    { id: "s23", bloque: "b6", nombre: "Diagnóstico: pods, eventos, kubectl describe y kubectl logs", corto: "Diagnóstico en el clúster" },
    { id: "s24", bloque: "b6", nombre: "Códigos de salida, OOMKilled, exit 137 y SIGKILL", corto: "Exit codes y OOMKilled" },
    { id: "s25", bloque: "b6", nombre: "RCA, restauración del servicio y prevención", corto: "RCA y prevención" }
  ];

  /* ---------------------------------------------------------------------
     Apuntes de estudio (hoja de repaso orientada a la entrevista)
     --------------------------------------------------------------------- */
  var APUNTES = [
    {
      bloque: "b1",
      puntos: [
        "**Contenedor**: empaqueta la aplicación y sus dependencias y comparte el kernel del host. **Kubernetes** es el orquestador: decide dónde ejecutar cada contenedor, lo reinicia si falla y gestiona red y almacenamiento.",
        "**Plano de control**: `kube-apiserver` (puerta de entrada), `etcd` (estado), `kube-scheduler` (asigna Pods a nodos) y `controller-manager` (bucles de reconciliación). En AKS/GKE lo administra el proveedor.",
        "**Nodos**: ejecutan los Pods con `kubelet` (agente), el container runtime (containerd) y `kube-proxy`/CNI para la red. **Pod**: unidad mínima desplegable, con uno o más contenedores que comparten red y volúmenes.",
        "**Estado deseado**: los manifiestos son declarativos; los controladores comparan continuamente estado real y deseado (*reconciliation loop*).",
        "**Cargas de trabajo**: Deployment (stateless, rolling updates), ReplicaSet, StatefulSet (identidad y almacenamiento estable), DaemonSet (un Pod por nodo), Job/CronJob.",
        "**Auto-reparación**: `restartPolicy` reinicia contenedores y el controlador recrea Pods que no alcanzan el número de réplicas. Las **probes** (liveness, readiness, startup) deciden cuándo reiniciar o sacar un Pod del balanceo.",
        "**Redes**: Service `ClusterIP` (IP/DNS interno + balanceo), `NodePort`, `LoadBalancer`; Ingress para HTTP(S) con un Ingress Controller; NetworkPolicy para segmentar; DNS interno `svc.cluster.local`.",
        "**Escalado**: HPA escala réplicas por métricas (necesita `metrics-server` y **requests** definidos); VPA ajusta recursos; cluster autoscaler añade nodos. **PDB** protege la disponibilidad durante drenajes.",
        "**Almacenamiento**: PV/PVC y StorageClass (CSI). `emptyDir` es efímero; un PVC sobrevive al Pod. StatefulSet + PVC para bases de datos.",
        "**Requests vs limits**: requests reservan capacidad para el scheduler; limits son el techo. Superar el límite de memoria provoca OOMKilled.",
        "**AKS**: Azure gestiona el control plane; node pools, integración con Entra ID/Workload Identity, ACR, Azure CNI, CSI de Azure Disk/Files. **GKE**: Google gestiona el control plane (Standard/Autopilot); Workload Identity, Artifact Registry, GKE Dataplane V2, CSI de GCE PD. La API de Kubernetes es la misma: los manifiestos y Kustomize se reutilizan.",
        "**Entornos**: dev (iteración rápida), preproducción (espejo con configuración y datos realistas, sin usuarios reales) y producción (usuarios reales, cambios progresivos, observabilidad y rollback listos)."
      ],
      comandos: [
        "kubectl get pods,svc,deploy -n <ns> -o wide",
        "kubectl describe pod <pod> -n <ns>",
        "kubectl logs <pod> -c <contenedor> -f --previous",
        "kubectl rollout status deploy/<nombre> && kubectl rollout undo deploy/<nombre>",
        "kubectl top pods -n <ns>  ·  kubectl get events --sort-by=.lastTimestamp",
        "kubectl apply -k overlays/prod  ·  kubectl diff -k overlays/prod",
        "az aks get-credentials -g <rg> -n <cluster>  ·  gcloud container clusters get-credentials <cluster> --region <region>"
      ],
      entrevista: [
        "¿Qué diferencia hay entre un Deployment y un StatefulSet?",
        "¿Qué pasa exactamente cuando un Pod entra en CrashLoopBackOff?",
        "¿Cómo funciona un Service y en qué se diferencia de un Ingress?",
        "¿Quién gestiona el plano de control en AKS y en GKE? ¿Qué sigue siendo tu responsabilidad?",
        "¿Cómo diseñarías dev/preprod/prod para que preprod sea un espejo fiable?"
      ]
    },
    {
      bloque: "b2",
      puntos: [
        "**Kustomize** personaliza YAML sin plantillas: una **base** común y **overlays** por entorno que aplican parches. Es nativo de kubectl (`-k`).",
        "`kustomization.yaml` declara `resources`, `patches`, `replicas`, `images`, `configMapGenerator`, `secretGenerator`, `namePrefix`/`nameSuffix`, `commonLabels`/`labels` y `components`.",
        "**Parches**: strategic merge patch (fragmento del propio manifiesto) y JSON 6902 (operaciones add/replace/remove por ruta). Útiles para resources, env, args o probes.",
        "**Réplicas**: `replicas: [{name: api, count: 6}]`. **Imágenes**: `images: [{name: api, newName: registry/api, newTag: <sha>}]`; fija tags inmutables o digests, nunca `latest` en producción.",
        "**Variables de entorno**: `configMapGenerator` + `envFrom`/`env`, y Secretos vía `secretGenerator` (o External Secrets/SOPS/SealedSecrets: no metas secretos en git en claro).",
        "**Flujo**: `kubectl kustomize overlays/prod` (renderiza), `kubectl diff -k overlays/prod` (previsualiza), `kubectl apply -k overlays/prod` (aplica). `-f` espera manifiestos planos, no un kustomization.",
        "Estructura típica: `base/` + `overlays/dev|staging|prod/`. Los overlays solo contienen diferencias: réplicas, imagen, recursos, hostnames, réplicas de HPA, flags."
      ],
      comandos: [
        "kubectl kustomize overlays/prod",
        "kubectl diff -k overlays/prod",
        "kubectl apply -k overlays/prod --dry-run=server",
        "kustomize edit set image api=registry/api:<sha>",
        "kustomize edit set replicas api --replicas=6"
      ],
      entrevista: [
        "¿Por qué Kustomize y no Helm? ¿Qué gana y qué pierde cada uno?",
        "¿Cómo cambias la imagen de producción sin tocar la base?",
        "¿Dónde guardarías los secretos de cada entorno?",
        "¿Cómo validarías un overlay antes de aplicarlo en producción?"
      ]
    },
    {
      bloque: "b3",
      puntos: [
        "**CI**: integrar y probar cada cambio de forma automática. **Entrega continua**: el artefacto queda siempre desplegable (a menudo con aprobación manual). **Despliegue continuo**: cada cambio validado llega solo a producción.",
        "**Pipeline típico**: lint/análisis estático → tests → build de imagen → escaneo (Trivy/SBOM) → push al registry con tag del commit → deploy (Kustomize) → smoke tests. Falla rápido: lo barato primero.",
        "**Docker**: multi-stage build para dejar fuera toolchains; usuario no root; `.dockerignore`; cache de capas (BuildKit); imágenes pequeñas (alpine/distroless) reducen superficie de ataque y tiempos.",
        "**PHP**: `composer install` (respeta `composer.lock`; `--no-dev` en producción), PHPStan/Psalm y PHPCS, PHPUnit, OPcache, migraciones controladas y php-fpm detrás de nginx.",
        "**Go**: módulos con `go.sum`, `go vet` y `go test -race ./...`, compilación `CGO_ENABLED=0 GOOS=linux GOARCH=<arch> go build -trimpath` y copia del binario a distroless/scratch. Ojo con la arquitectura en nodos arm64 (o buildx multi-arquitectura).",
        "**Webapps**: build (Vite/Webpack/Next), tests, artefacto `dist/` con assets hasheados, cache larga para assets y corta/revalidada para `index.html`, CDN. Configuración por entorno en runtime cuando sea posible.",
        "**Microservicios**: 12-factor, configuración por entorno, health/readiness, timeouts, reintentos con backoff y jitter, circuit breaker, bulkhead, idempotencia, DLQ. Cada servicio es dueño de sus datos.",
        "**GitOps** (Argo CD/Flux): el estado del clúster se deriva de git; el pipeline actualiza la referencia de imagen en el overlay y el agente sincroniza. Rollback = revertir commit."
      ],
      comandos: [
        "composer install --no-dev --optimize-autoloader --no-interaction",
        "vendor/bin/phpstan analyse  ·  vendor/bin/phpunit --coverage-text",
        "go test -race ./...  ·  CGO_ENABLED=0 go build -trimpath -ldflags='-s -w' -o app ./cmd/api",
        "docker buildx build --platform linux/amd64,linux/arm64 -t registry/app:<sha> --push .",
        "trivy image --severity HIGH,CRITICAL registry/app:<sha>"
      ],
      entrevista: [
        "Explícame la diferencia entre entrega y despliegue continuo con un ejemplo.",
        "¿Qué etapas y qué orden tiene tu pipeline ideal y por qué?",
        "¿Cómo reducirías un pipeline de 45 a 10 minutos?",
        "¿Cómo evitas publicar una imagen rota o con vulnerabilidades críticas?",
        "¿Cómo hace rollback tu equipo si el deploy falla?"
      ]
    },
    {
      bloque: "b4",
      puntos: [
        "**MySQL**: relacional, InnoDB con ACID y transacciones. Índices aceleran lecturas y encarecen escrituras; diagnostica con `EXPLAIN` y *slow query log*. Replicación primario/réplica (lag), backups (dump/snapshots + binlogs para PITR), pool de conexiones y `max_connections`.",
        "**MongoDB**: documental (BSON), esquema flexible, colecciones. Modela por patrones de acceso: *embed* para datos que se leen juntos, *reference* para relaciones grandes. Índices compuestos + `explain()`. Replica set con elección automática; transacciones multi-documento disponibles.",
        "**Redis**: clave-valor en memoria, baja latencia. Usos: caché, sesiones, rate limiting, locks, colas ligeras. Controla `maxmemory` y `maxmemory-policy` (allkeys-lru, volatile-ttl, noeviction); persistencia opcional RDB/AOF. Vigila hot keys y claves gigantes.",
        "**RabbitMQ**: broker AMQP. El productor publica en un **exchange** (direct, topic, fanout, headers) que enruta por **bindings** a **queues**; el consumidor hace `prefetch`, procesa y confirma con **ACK** (o NACK/reject). **DLQ** para rechazados, expirados o sin reintentos. Quorum queues para HA.",
        "**Asíncrono**: desacopla productor y consumidor y mejora la tolerancia a fallos; implica entrega *at-least-once*, así que los consumidores deben ser **idempotentes** (clave de idempotencia, upsert, deduplicación).",
        "**Mantenimiento**: salud y disponibilidad, conexiones, disco y crecimiento, memoria y evicciones, replicación/lag, backups **probados con restauración** (RTO/RPO), parches de seguridad, capacidad y alertas. Purga de binlogs/relay logs y retención definida.",
        "**Failover**: conmutación a la réplica de respaldo; en MySQL con réplica gestionada/orquestador, en MongoDB por elección del replica set, en Redis con Sentinel/Cluster, en RabbitMQ con quorum queues."
      ],
      comandos: [
        "mysql -e 'SHOW FULL PROCESSLIST;'  ·  EXPLAIN ANALYZE <consulta>",
        "mongosh --eval 'db.pedidos.createIndex({status:1, createdAt:-1})'",
        "redis-cli INFO memory  ·  redis-cli --bigkeys  ·  redis-cli CONFIG GET maxmemory-policy",
        "rabbitmqctl list_queues name messages consumers  ·  rabbitmqctl list_consumers",
        "mysqldump --single-transaction --routines --triggers <db> | gzip > backup.sql.gz"
      ],
      entrevista: [
        "¿Cómo diagnosticas una consulta lenta en MySQL?",
        "¿Cuándo modelarías con documentos embebidos y cuándo con referencias en MongoDB?",
        "¿Qué pasa en Redis cuando se alcanza maxmemory?",
        "Explica el recorrido de un mensaje en RabbitMQ y qué es una DLQ.",
        "¿Cómo garantizas que un backup sirve realmente?"
      ]
    },
    {
      bloque: "b5",
      puntos: [
        "**Observabilidad**: entender el estado interno del sistema por sus señales externas. Pilares: **métricas** (numéricas en el tiempo), **logs** (eventos textuales con contexto) y **trazas** (recorrido de una petición por todos los servicios).",
        "**Prometheus**: métricas por *pull* con exporters; PromQL (`rate`, `histogram_quantile`, `sum by`). **Loki**: logs indexados por labels, consultas LogQL. **Tempo**: trazas (OpenTelemetry, sampling). **Grafana**: visualización, dashboards y alertas sobre esas fuentes.",
        "**Señales doradas**: latencia, tráfico, errores y saturación. Alternativas: USE (utilización, saturación, errores) para recursos y RED (rate, errors, duration) para servicios.",
        "**Percentiles**: p95/p99 reflejan la experiencia de la cola; la media oculta picos. Mide por endpoint y por servicio.",
        "**Dashboards**: por servicio (latencia, errores, QPS, saturación), por infraestructura (nodos, pods, bases de datos, colas) y de negocio. Deben responder a preguntas, no acumular gráficos.",
        "**Alertas**: basadas en síntomas (SLO: errores, latencia, disponibilidad) más que en causas; umbral + `for` para evitar ruido; enlaza runbook. La fatiga de alertas hace que se ignoren las importantes.",
        "**Trazas**: permiten ver qué servicio de la cadena añade latencia y dónde falla; correlaciona con logs mediante trace-id."
      ],
      comandos: [
        "histogram_quantile(0.99, sum by (le, service) (rate(http_request_duration_seconds_bucket[5m])))",
        "sum(rate(http_requests_total{status=~\"5..\"}[5m])) by (service) / sum(rate(http_requests_total[5m])) by (service)",
        "{namespace=\"prod\", app=\"api\"} |= \"error\"",
        "kubectl top pods -n prod  ·  kubectl get --raw /apis/metrics.k8s.io/v1beta1/pods"
      ],
      entrevista: [
        "¿Qué diferencia hay entre métrica, log y traza?",
        "¿Cómo encontrarías qué microservicio causa la lentitud?",
        "¿Por qué alertar sobre p99 y no sobre la media?",
        "¿Qué alertas pondrías para una API en producción y cuáles evitarías?",
        "¿Qué es un SLO y cómo se relaciona con las alertas?"
      ]
    },
    {
      bloque: "b6",
      puntos: [
        "**Incidente**: evento que degrada o interrumpe el servicio. Prioridad: **mitigar/restaurar** (rollback, escalar, failover, feature flag) y comunicar; después **RCA** para prevenir recurrencias.",
        "**Triage**: ¿qué cambió? (deploy, config, tráfico, dependencia) → alcance y severidad → dashboards y SLO → logs/trazas → estado del clúster.",
        "**Diagnóstico en el clúster**: `kubectl get pods` (estado, reinicios), `kubectl describe` (eventos, condiciones, últimos estados), `kubectl logs` y `--previous`, `kubectl get events`, `kubectl top`.",
        "**Estados típicos**: Pending (sin capacidad/afinidad/PVC), ImagePullBackOff (credenciales/tag), CrashLoopBackOff (la app falla al arrancar), Running pero no Ready (readiness), Evicted (presión de recursos).",
        "**Códigos de salida**: 0 éxito; 1 error genérico; 137 = 128 + 9 (**SIGKILL**, típico **OOMKilled**); 143 = 128 + 15 (SIGTERM, terminación normal). Confirma OOMKilled en `describe` (Last State) y compara uso real con limits.",
        "**Del clúster al código**: si la infraestructura está sana, sigue con la app: logs, trazas, métricas de negocio, versión desplegada, flags y datos. La causa puede ser una consulta lenta, una fuga de memoria, un N+1 o un timeout.",
        "**RCA / postmortem sin culpables**: línea temporal con evidencias, causa raíz y factores contribuyentes, impacto, acciones con responsable y fecha, tests/alerts/guardrails que eviten la repetición. Guarda runbooks por servicio.",
        "**Rollback**: `kubectl rollout undo` o revertir el commit en GitOps; verifica con métricas y smoke tests. Documenta el cambio para el postmortem."
      ],
      comandos: [
        "kubectl get pods -n prod -o wide --sort-by=.status.startTime",
        "kubectl describe pod <pod> -n prod | sed -n '/Events/,$p'",
        "kubectl logs <pod> -n prod --previous --tail=200",
        "kubectl get pod <pod> -n prod -o jsonpath='{.status.containerStatuses[*].lastState}'",
        "kubectl rollout undo deploy/<nombre> -n prod && kubectl rollout status deploy/<nombre> -n prod"
      ],
      entrevista: [
        "Un Pod está en CrashLoopBackOff: ¿qué haces en los primeros 5 minutos?",
        "El Ingress devuelve 502 pero los Pods están Running. ¿Por dónde empiezas?",
        "¿Qué significa exit code 137 y cómo lo confirmas?",
        "Cuéntame un incidente que resolverías de principio a fin: clúster y código.",
        "¿Qué contiene un buen postmortem?"
      ]
    }
  ];

  window.TEMARIO = {
    bloques: BLOQUES,
    subtemas: SUBTEMAS,
    apuntes: APUNTES
  };
})();
