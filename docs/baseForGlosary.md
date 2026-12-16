
Aclarar
* La base es común y reutilizable; cada overlay referencia la base y añade parches con solo las diferencias del entorno. Evita duplicar manifiestos y el drift entre entornos.
drift, overlay, cluster, manifiestos
* ¿Qué hace Kubernetes cuando un contenedor de un Pod gestionado por un Deployment termina con error?
pod, deployment, CrashLoopBackOff, backoff, 
*  El plano de control: API server, scheduler, controller-manager y etcd
scheduler, controller-manager, etcd, nodos worker, ConfigMaps
* El Service ClusterIP ofrece una IP virtual y un nombre DNS interno estable y balancea entre los endpoints del selector. El Ingress publica HTTP(S) desde fuera y necesita un Ingress Controller.
ClusterIP, Ingress Controller
* Cambian las integraciones del proveedor (identidad, red, almacenamiento CSI, registry, balanceadores), pero la API de Kubernetes, kubectl, los manifiestos y Kustomize se reutilizan.
Kustomize
* Los timeouts acotan la espera, el backoff con jitter evita tormentas de reintentos y el circuit breaker corta las llamadas a un servicio degradado. Complementa con bulkhead e idempotencia.
jitter, circuit breaker, bulkhead, idempotencia
* EXPLAIN muestra si hay full scan, índices sin usar o joins costosos. Revisa también el slow query log y el volumen de filas antes de tocar infraestructura.
EXPLAIN, full scan
* maxmemory fija el techo y maxmemory-policy la estrategia de expulsión. Con noeviction, Redis rechaza escrituras al llegar al límite. Define también TTL para los datos temporales.
noeviction, TTL
* Respuesta correcta: Un binding, con su binding key o routing key.
El productor publica en el exchange; según su tipo (direct, topic, fanout, headers) y los bindings, el mensaje se enruta a una o varias queues de las que leen los consumidores.
binding, binding key, routing key
*
idempotencia, at-least-once
* Un backup no vale hasta que se ha restaurado con éxito. Prueba la restauración, mide tiempos y define RTO (tiempo de recuperación) y RPO (pérdida de datos aceptable).
RTO, RPO
* Prometheus almacena series temporales de métricas, Loki logs indexados por labels y Tempo trazas distribuidas. Grafana consulta las tres fuentes y construye dashboards y alertas.
Prometheus, Grafana, Loki
* La media diluye los picos. p95/p99 muestran la experiencia del peor tramo de usuarios, que es lo que suele generar quejas y timeouts en cascada.
p95, p99
* 137 = 128 + 9 (SIGKILL). Se confirma con Last State: OOMKilled en kubectl describe pod. Revisa el uso real de memoria frente a limits y corrige la causa (fuga, caché, flags de la JVM).
listado de errores y grupos explicado
* Primero se reduce el impacto (rollback, failover, escalado, feature flag). Con el servicio estabilizado se investiga la causa raíz sin culpables y se añaden guardrails para evitar la recurrencia
rollback, failover, escalado, feature flag, guardrails
* Correcto. Los contenedores aíslan procesos con namespaces y cgroups sobre el kernel del host; una VM incluye un sistema operativo completo, por eso pesa y arranca más.
namespaces, cgroups, kernel del host
* Correcto. El scheduler asigna Pods a nodos y el kubelet, en cada nodo, se comunica con el API server y con el container runtime para ejecutar y vigilar los contenedores.
scheduler, kubelet, container runtime
* Falso. El Ingress son solo reglas (host, path, TLS). Necesita un Ingress Controller (nginx, Traefik, ALB, GCLB) que las implemente y normalmente un Service detrás.
Ingress, TLS, Ingress Controller, nginx, Traefik, ALB, GCLB
* 