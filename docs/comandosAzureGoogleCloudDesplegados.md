# Comandos en Azure y Google Cloud desplegados (empresa «Tienda»)

Chuleta para **operar** la empresa que ya está montada en las áreas *Azure desplegado*, *Google Cloud desplegado* y
*Multicloud + comandos*. Aquí no se crea nada desde cero: los clústeres, los pods, las bases de datos, las colas, la
monitorización, los secretos y las alertas **ya existen**. El trabajo es el del día a día del puesto: revisar, vigilar,
cambiar con cuidado, hacer copias de seguridad y resolver incidencias.

Sigue el mismo formato que [comandosBasicos.md](comandosBasicos.md): cada comando va en su bloque y debajo se explica
para qué sirve. Para la teoría general de cada herramienta, consulta ese documento; aquí van los comandos **con los
nombres reales del entorno**.

> Todos los comandos de este documento se han ejecutado en los simuladores de la plataforma. Los que el simulador no
> admite están en [Limitaciones del simulador](#17-limitaciones-del-simulador).

## Índice
0. [Dónde se escribe cada comando](#0-dónde-se-escribe-cada-comando)
1. [Mapa del entorno: qué hay desplegado](#1-mapa-del-entorno-qué-hay-desplegado)
2. [Antes de tocar nada](#2-antes-de-tocar-nada)
3. [Inventario de la nube](#3-inventario-de-la-nube)
4. [Estado de los clústeres y de las aplicaciones](#4-estado-de-los-clústeres-y-de-las-aplicaciones)
5. [Logs](#5-logs)
6. [Métricas, alertas y Grafana](#6-métricas-alertas-y-grafana)
7. [MySQL y Redis (aks-*)](#7-mysql-y-redis-aks-)
8. [MongoDB y RabbitMQ (gke-*)](#8-mongodb-y-rabbitmq-gke-)
9. [Cambios en las aplicaciones](#9-cambios-en-las-aplicaciones)
10. [Kustomize y deriva de configuración](#10-kustomize-y-deriva-de-configuración)
11. [Nodos, escalado y actualizaciones de los clústeres](#11-nodos-escalado-y-actualizaciones-de-los-clústeres)
12. [Secretos, permisos y gobierno](#12-secretos-permisos-y-gobierno)
13. [Copias de seguridad](#13-copias-de-seguridad)
14. [Red y acceso desde fuera](#14-red-y-acceso-desde-fuera)
15. [Incidencias: qué ejecutar según el síntoma](#15-incidencias-qué-ejecutar-según-el-síntoma)
16. [Rutina diaria](#16-rutina-diaria)
17. [Limitaciones del simulador](#17-limitaciones-del-simulador)

---

## 0. Dónde se escribe cada comando

En este contexto hay **tres terminales**, y cada una admite comandos distintos:

| Terminal | Cómo se abre | Qué admite |
|---|---|---|
| **Terminal** de *Comandos* o de *Multicloud + comandos* | Menú → *Multicloud + comandos* (a la izquierda) | `kubectl`, `kustomize`, `helm`, `stern`, `az aks/acr/group/account`, `gcloud container/artifacts/projects/config`, `mysql`, `redis-cli`, `mongosh`, `rabbitmqctl`, `promtool`, `logcli`, `amtool`, `curl`, git, Linux… |
| **Cloud Shell de Azure** | Portal *Azure desplegado* → icono de terminal de la barra superior | `az` de gobierno y recursos: Key Vault, alertas, presupuestos, bloqueos, directivas, roles, redes, Advisor, almacenamiento |
| **Cloud Shell de GCP** | Consola *Google Cloud desplegado* → icono de terminal o `Ctrl+`` ` | `gcloud` de casi todos los productos (secretos, Pub/Sub, Monitoring, Logging, IAM, red, Cloud Build…), `gsutil`, `bq` y un `kubectl` básico |

En cada bloque de código la primera línea indica dónde va: `# [Terminal]`, `# [Cloud Shell Azure]` o `# [Cloud Shell GCP]`.

**Sincronización.** El terminal y los portales comparten clústeres. Lo que cambias con `az aks`, `gcloud container` o
`kubectl` (nodos, versión, encendido/apagado de AKS y GKE, réplicas de GKE, namespaces y pods de AKS) aparece en el
portal, y al revés. Si los dos cambian lo mismo, gana el terminal. Key Vault, alertas, permisos, presupuestos, etc. solo
existen en el portal.

---

## 1. Mapa del entorno: qué hay desplegado

### Clústeres
| Nube | Clústeres | Dónde | Versión | Nodos (prod) |
|---|---|---|---|---|
| Azure | `aks-dev`, `aks-pre`, `aks-prod` | grupos `rg-tienda-dev/pre/prod`, suscripción `tienda-sub-001`, `westeurope` | 1.29.4 | 4 × `Standard_D4s_v5` (`nodepool1`) |
| GCP | `gke-dev`, `gke-pre`, `gke-prod` | proyectos `tienda-dev/pre/prod`, región `europe-west1` | 1.29.6-gke.1038000 | 3 × `e2-standard-4` (`default-pool`, autoescalado 3–6) |

Solo vienen configurados los contextos de **dev**. Para pre y prod hay que descargar las credenciales (ver sección 2).

### Qué corre en cada clúster
| Clúster | Namespace | Carga | Tipo | Detalle |
|---|---|---|---|---|
| `aks-*` | `backend` | `php-api` | Deployment | Backend PHP (Laravel); prod: 3 réplicas, imagen `registry.tienda.io/php-api:1.8.2` |
| `aks-*` | `web` | `webapp` | Deployment | Webapp (Vue + nginx); prod: 2 réplicas, `webapp:3.2.0` |
| `aks-*` | `data` | `mysql`, `redis` | StatefulSet | MySQL 8 (BD `tienda`) y Redis 7; CronJob `mysql-backup` (02:00) |
| `aks-*` | `monitoring` | `prometheus`, `loki`, `grafana`, `alertmanager` | StatefulSet / Deployment | Observabilidad; reglas en el ConfigMap `prometheus-rules` |
| `aks-*` | `ingress-nginx` | `ingress-nginx-controller` | Service LoadBalancer | Entrada pública a `www.`, `api.` y `grafana.tienda.example.com` |
| `gke-*` | `microservices` | `go-orders`, `go-payments` | Deployment | Microservicios Go; prod: 3 y 2 réplicas |
| `gke-*` | `data` | `mongodb`, `rabbitmq` | StatefulSet | MongoDB (replica set `rs0`, BD `orders` y `catalog`) y RabbitMQ 3.13 |

### Secretos de Kubernetes (namespace)
| Secret | Claves | Para qué |
|---|---|---|
| `data/mysql-credentials` (aks) | `root-password`, `app-password` | MySQL |
| `data/redis-auth` (aks) | `password` | Redis |
| `monitoring/grafana-admin` (aks) | `admin-user`, `admin-password` | Grafana |
| `backend/php-api-secrets` (aks) | `DB_PASSWORD`, `REDIS_PASSWORD`… | Variables del backend |
| `data/mongodb-credentials` (gke) | `root-username`, `root-password` | MongoDB |
| `data/rabbitmq-credentials` (gke) | `username`, `password` | RabbitMQ (usuario `admin`) |
| `microservices/go-orders-secrets`, `go-payments-secrets` (gke) | `AMQP_URL` | Conexión a RabbitMQ |

### Recursos de nube
- **Azure** (`rg-tienda-<entorno>` y `rg-tienda-shared`): ACR `tiendaregistry`, Key Vault `kv-tienda-dev/pre/prod`,
  `vnet-tienda-*` y `nsg-tienda-*`, Application Gateway `agw-tienda-prod`, Application Insights `appi-tienda-*`,
  Log Analytics `log-tienda`, cuenta de almacenamiento de copias `sttiendabackups` (contenedores `mysql-dumps`,
  `mongo-dumps`, `velero`), 7 alertas, 2 presupuestos, 3 bloqueos y 4 directivas.
- **GCP** (`tienda-<entorno>`): Artifact Registry `tienda`, Secret Manager (`mongodb-root-password`,
  `rabbitmq-admin-password`, `payment-provider-key`), Pub/Sub `order-events`, VPC `vpc-tienda-*`, cuentas de servicio
  `github-deployer` y `gke-nodes`, trigger de Cloud Build `go-orders-release`, alertas, canales (Slack y correo),
  comprobación de disponibilidad `orders-api-https` y bucket `tienda-prod-backups`.

### Repos (terminal)
`~/repos/php-backend`, `~/repos/webapp`, `~/repos/go-orders`, `~/repos/go-payments` y `~/repos/platform-k8s`
(Kustomize con un overlay por clúster: `overlays/aks-prod`, `overlays/gke-prod`…).

---

## 2. Antes de tocar nada

```bash
# [Terminal]
cat ~/README.txt
```
Resumen del entorno y de los repos.

```bash
# [Terminal]
az login
az account show -o table
az account set --subscription tienda-sub-001
```
Inicia sesión en Azure y comprueba que estás en la suscripción de la empresa (`tienda-sub-001`, no `tienda-sandbox`).

```bash
# [Terminal]
gcloud auth login
gcloud config set project tienda-prod
gcloud config list
```
Inicia sesión en GCP y fija el proyecto. Los comandos `gcloud` actúan sobre el proyecto activo: si pides `gke-pre`
estando en `tienda-prod`, responde «Not found». Usa `--project tienda-pre` o cambia de proyecto.

```bash
# [Terminal]
az aks get-credentials -g rg-tienda-pre -n aks-pre
az aks get-credentials -g rg-tienda-prod -n aks-prod
gcloud container clusters get-credentials gke-pre --region europe-west1 --project tienda-pre
gcloud container clusters get-credentials gke-prod --region europe-west1 --project tienda-prod
```
Descarga las credenciales de pre y prod (dev ya viene configurado). Hazlo una vez; quedan guardadas.

```bash
# [Terminal]
kubectl config get-contexts
kubectl config current-context
kubectx aks-prod
kubens backend
```
Lista los seis contextos, muestra el activo y cambia de clúster o de namespace. Ojo: `kubens` deja ese namespace por
defecto en el contexto hasta que lo cambies.

```bash
# [Terminal]
kubectl --context aks-prod -n backend get pods
```
**Recomendado:** pon `--context` y `-n` explícitos en todo lo que toque pre o prod. Así un comando copiado nunca cae en
el clúster equivocado.

> En producción algunas operaciones (por ejemplo, reducir nodos) piden confirmación:
> `⚠ Estás en PRODUCCIÓN (aks-prod): … ¿Continuar? [y/N]`. Lee el mensaje antes de responder.
> El rol de tu usuario (*Mi perfil*) también limita: `developer` solo puede leer prod y `viewer` solo puede leer.

---

## 3. Inventario de la nube

### Azure
```bash
# [Terminal]
az group list -o table
az aks list -o table
az aks show -g rg-tienda-prod -n aks-prod -o table
az aks nodepool list -g rg-tienda-prod --cluster-name aks-prod -o table
```
Grupos de recursos, los tres AKS con su versión y estado, y los grupos de nodos de prod.

```bash
# [Terminal]
az acr repository list -n tiendaregistry -o table
az acr repository show-tags -n tiendaregistry --repository php-api -o table
az aks check-acr -g rg-tienda-prod -n aks-prod --acr tiendaregistry.azurecr.io
```
Imágenes del registro, etiquetas disponibles de `php-api` (1.7.9 … 1.9.1) y comprobación de que el clúster puede
descargarlas. Antes de desplegar una versión, confirma que la etiqueta existe.

```bash
# [Cloud Shell Azure]
az resource list -g rg-tienda-prod -o table
az storage account list -o table
az deployment group list -g rg-tienda-prod -o table
```
Todos los recursos de prod (AKS, Key Vault, red, Application Gateway, Application Insights…), las cuentas de
almacenamiento y los despliegues de plantillas.

### Google Cloud
```bash
# [Terminal]
gcloud projects list
gcloud container clusters list
gcloud container clusters describe gke-prod --region europe-west1
gcloud container node-pools list --cluster gke-prod --region europe-west1
gcloud artifacts repositories list
gcloud artifacts docker images list europe-west1-docker.pkg.dev/tienda-prod/tienda
```
Proyectos, clúster del proyecto activo, detalle de `gke-prod` (versión, canal, autoescalado), grupos de nodos y las
imágenes de `go-orders` y `go-payments` con sus etiquetas.

```bash
# [Cloud Shell GCP]
gcloud services list
gcloud compute networks list
gcloud compute networks subnets list
gcloud pubsub topics list
gcloud pubsub subscriptions list
gcloud builds triggers list
gcloud storage buckets list
```
APIs activadas, red, temas y suscripciones de Pub/Sub, el trigger de Cloud Build y los buckets.

---

## 4. Estado de los clústeres y de las aplicaciones

```bash
# [Terminal]
kubectl --context aks-prod get nodes -o wide
kubectl --context gke-prod get nodes
```
Nodos y su estado. Todos deben estar `Ready`.

```bash
# [Terminal]
kubectl --context aks-prod get pods -A
kubectl --context aks-prod get pods -A --field-selector=status.phase!=Running
```
Todos los pods y solo los que no están `Running`. Si el segundo dice `No resources found`, no hay pods caídos.

```bash
# [Terminal]
kubectl --context aks-prod get deploy,sts,cronjob -A
kubectl --context gke-prod get deploy,sts,cronjob -A
```
Cargas de cada clúster: réplicas listas frente a deseadas (`3/3`), StatefulSets de datos y el CronJob de copias.

```bash
# [Terminal]
kubectl --context aks-prod get deploy -A -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,IMAGE:.spec.template.spec.containers[0].image
kubectl --context gke-prod -n microservices get deploy -o wide
```
Qué versión de cada aplicación está desplegada. Es lo primero que se pregunta en una incidencia.

```bash
# [Terminal]
kubectl --context aks-prod top nodes
kubectl --context aks-prod top pods -A
kubectl --context gke-prod -n microservices top pods
```
Consumo real de CPU y memoria. Compáralo con los límites (`php-api` tiene 768Mi en prod).

```bash
# [Terminal]
kubectl --context aks-prod -n backend describe deploy php-api
kubectl --context aks-prod -n backend get deploy php-api -o jsonpath='{.spec.template.spec.containers[0].image}'
```
Detalle del Deployment (imagen, límites, ConfigMap y Secret que usa, condiciones y eventos) y un campo concreto.

```bash
# [Terminal]
kubectl --context aks-prod get events -A --sort-by=.lastTimestamp
kubectl --context aks-prod -n backend get events --field-selector type=Warning
```
Eventos recientes y solo los avisos (`Unhealthy`, `BackOff`, `FailedScheduling`…).

```bash
# [Terminal]
kubectl --context aks-prod get pvc -A
kubectl --context aks-prod get hpa -A
helm --kube-context aks-prod list -A
```
Volúmenes de MySQL y Redis (deben estar `Bound`), autoescaladores y releases de Helm instaladas (`ingress-nginx`,
`cert-manager`, `kube-prometheus-stack`, `loki`).

```bash
# [Cloud Shell GCP]
gcloud container clusters get-credentials gke-prod --region europe-west1
kubectl get deployments -n microservices
kubectl get pods -n microservices
```
Lo mismo visto desde la consola de GCP (su `kubectl` es más limitado que el del terminal).

---

## 5. Logs

```bash
# [Terminal]
kubectl --context aks-prod -n backend logs deploy/php-api --tail=50
kubectl --context aks-prod -n backend logs -l app=php-api --since=10m
kubectl --context aks-prod -n backend logs <pod> --previous
```
Logs de un pod del Deployment, de todos los pods de `php-api` en los últimos 10 minutos y del contenedor anterior
(imprescindible cuando un pod se reinicia).

```bash
# [Terminal]
kubectl --context gke-prod -n microservices logs deploy/go-orders --tail=50
kubectl --context gke-prod -n microservices logs -l app=go-payments --since=15m
```
Logs de los microservicios Go (formato `level=INFO msg="order processed" order_id=…`).

```bash
# [Terminal]
stern php-api -n backend --tail 20
```
Logs de todas las réplicas a la vez, con el nombre del pod delante.

```bash
# [Terminal]
kubectl --context aks-prod -n monitoring port-forward svc/loki 3100:3100 &
logcli --addr=http://127.0.0.1:3100 labels app
logcli --addr=http://127.0.0.1:3100 query '{app="php-api"}' --limit 20
logcli --addr=http://127.0.0.1:3100 query '{namespace="backend"} |= "ERROR"' --limit 50
logcli --addr=http://127.0.0.1:3100 query '{app="go-orders"}' --limit 20
```
Loki centraliza los logs de **los dos clústeres**: abre el túnel una vez y busca por aplicación, por namespace o por
texto con LogQL.

```bash
# [Cloud Shell GCP]
gcloud logging sinks list
```
Exportación de logs de auditoría al bucket `tienda-prod-backups`.

---

## 6. Métricas, alertas y Grafana

Abre los túneles una vez (quedan en segundo plano):
```bash
# [Terminal]
kubectl --context aks-prod -n monitoring port-forward svc/prometheus 9090:9090 &
kubectl --context aks-prod -n monitoring port-forward svc/alertmanager 9093:9093 &
kubectl --context aks-prod -n monitoring port-forward svc/grafana 3000:80 &
jobs
kill %3
```
`jobs` lista los túneles abiertos y `kill %N` cierra uno.

### Prometheus
```bash
# [Terminal]
promtool query instant http://127.0.0.1:9090 'up'
```
Qué objetivos se están recogiendo (de `aks-prod` y `gke-prod`). Un `0` es un exportador caído.

```bash
# [Terminal]
promtool query instant http://127.0.0.1:9090 'http_request_duration_seconds:p95'
promtool query instant http://127.0.0.1:9090 'http_requests:error_ratio'
```
Latencia p95 y proporción de errores 5xx por servicio (`php-api`, `webapp`, `go-orders`, `go-payments`). Son los dos
números que más se miran tras un despliegue.

```bash
# [Terminal]
promtool query instant http://127.0.0.1:9090 'sum by (namespace) (kube_pod_status_phase{phase="Running"})'
promtool query instant http://127.0.0.1:9090 'increase(kube_pod_container_status_restarts_total[1h]) > 0'
promtool query instant http://127.0.0.1:9090 'kube_deployment_spec_replicas != kube_deployment_status_replicas_available'
promtool query instant http://127.0.0.1:9090 'sum by (pod) (container_memory_working_set_bytes{namespace="backend"})'
```
Pods en marcha por namespace, pods que se han reiniciado en la última hora, Deployments con réplicas no disponibles y
memoria de cada pod del backend. Si una consulta no devuelve nada, no hay nada que cumpla la condición.

```bash
# [Terminal]
promtool query instant http://127.0.0.1:9090 'rabbitmq_queue_messages'
promtool query instant http://127.0.0.1:9090 'mysql_global_status_threads_connected'
```
Mensajes por cola de RabbitMQ y conexiones abiertas en MySQL.

```bash
# [Terminal]
kubectl --context aks-prod -n monitoring get cm prometheus-rules -o yaml
```
Reglas de alerta configuradas: `PodCrashLooping`, `HighLatencyP95`, `HighErrorRate`, `RabbitMQQueueBacklog`,
`MySQLTooManyConnections`, `RedisMemoryHigh`, `KubeNodeDiskPressure`…

### Alertmanager
```bash
# [Terminal]
amtool --alertmanager.url=http://127.0.0.1:9093 alert query
amtool --alertmanager.url=http://127.0.0.1:9093 silence add alertname=HighLatencyP95 --duration=2h --comment='Despliegue php-api 1.9.0'
amtool --alertmanager.url=http://127.0.0.1:9093 silence query
amtool --alertmanager.url=http://127.0.0.1:9093 silence expire <id>
```
Alertas que están sonando y silencios: créalos solo durante una intervención, con comentario y duración, y quítalos al
terminar.

### Grafana
```bash
# [Terminal]
GRAFANA_PWD=$(kubectl --context aks-prod -n monitoring get secret grafana-admin -o jsonpath='{.data.admin-password}' | base64 -d)
curl -s -u admin:$GRAFANA_PWD http://127.0.0.1:3000/api/health
curl -s -u admin:$GRAFANA_PWD http://127.0.0.1:3000/api/datasources
curl -s -u admin:$GRAFANA_PWD 'http://127.0.0.1:3000/api/search?query=Kubernetes'
kubectl --context aks-prod -n monitoring exec deploy/grafana -- grafana-cli plugins ls
```
Salud de Grafana, sus fuentes de datos (Prometheus, Loki, Tempo), los dashboards (por ejemplo «Kubernetes / Overview»)
y los plugins instalados.

### Alertas de la nube
```bash
# [Cloud Shell Azure]
az monitor alert list -o table
```
Las 7 alertas de Azure Monitor (CPU y pods de `aks-prod`, OOMKilled, 5xx y latencia de la web, disco de `aks-pre`,
disponibilidad del almacenamiento de copias, que está **desactivada**).

```bash
# [Cloud Shell GCP]
gcloud monitoring policies list
gcloud monitoring channels list
gcloud monitoring uptime list
```
Alertas de Cloud Monitoring (CPU y memoria de los nodos de `gke-prod`), canales de aviso (Slack `#alertas-prod` y
`sre@tienda.io`) y la comprobación de disponibilidad de `orders.tienda.io`.

---

## 7. MySQL y Redis (aks-*)

Las contraseñas se leen de los Secrets; no las copies a mano ni las dejes en ficheros.

### MySQL
```bash
# [Terminal]
kubectl --context aks-prod -n data port-forward svc/mysql 3306:3306 &
MYSQL_PWD=$(kubectl --context aks-prod -n data get secret mysql-credentials -o jsonpath='{.data.root-password}' | base64 -d)
mysql -h 127.0.0.1 -P 3306 -u root -p$MYSQL_PWD -e 'SHOW DATABASES'
```
Túnel al MySQL de producción, contraseña desde el Secret y primera conexión. (En un sistema real, `-p<clave>` queda en
el historial y en `ps`; mejor un fichero de opciones o la variable `MYSQL_PWD` sin `-p`.)

```bash
# [Terminal]
mysql -h 127.0.0.1 -u root -p$MYSQL_PWD tienda -e 'SHOW TABLES'
mysql -h 127.0.0.1 -u root -p$MYSQL_PWD tienda -e "SELECT status, COUNT(*) FROM orders GROUP BY status"
```
Tablas de la BD `tienda` (`customers`, `orders`, `order_items`, `products`, `migrations`) y pedidos por estado.

```bash
# [Terminal]
mysqladmin -h 127.0.0.1 -u root -p$MYSQL_PWD status
mysql -h 127.0.0.1 -u root -p$MYSQL_PWD -e 'SHOW PROCESSLIST'
mysql -h 127.0.0.1 -u root -p$MYSQL_PWD -e "SHOW VARIABLES LIKE 'max_connections'"
mysql -h 127.0.0.1 -u root -p$MYSQL_PWD -e "SHOW GLOBAL STATUS LIKE 'Threads_connected'"
```
Salud de MySQL: consultas lentas acumuladas, conexiones abiertas y su límite (151). Si `Threads_connected` se acerca a
`max_connections`, la API empezará a fallar con «Too many connections».

```bash
# [Terminal]
mysql -h 127.0.0.1 -u root -p$MYSQL_PWD tienda -e "EXPLAIN SELECT * FROM orders WHERE status='pending'"
```
Plan de una consulta. `type: ALL` y `key: NULL` significa que recorre toda la tabla: candidata a índice.

```bash
# [Terminal]
kubectl --context aks-prod -n data exec -it mysql-0 -- mysql -u root -p$MYSQL_PWD tienda -e 'SELECT COUNT(*) FROM orders'
```
Alternativa sin túnel: ejecutar el cliente dentro del propio pod.

```bash
# [Terminal]
kubectl --context aks-prod -n backend exec deploy/php-api -- php artisan migrate:status
```
Migraciones de Laravel aplicadas en la base de datos de producción.

### Redis
```bash
# [Terminal]
kubectl --context aks-prod -n data port-forward svc/redis 6379:6379 &
REDIS_PWD=$(kubectl --context aks-prod -n data get secret redis-auth -o jsonpath='{.data.password}' | base64 -d)
redis-cli -h 127.0.0.1 -p 6379 -a $REDIS_PWD --no-auth-warning PING
```
Túnel, contraseña y prueba de vida (`PONG`).

```bash
# [Terminal]
redis-cli -h 127.0.0.1 -a $REDIS_PWD --no-auth-warning INFO memory
redis-cli -h 127.0.0.1 -a $REDIS_PWD --no-auth-warning CONFIG GET maxmemory-policy
redis-cli -h 127.0.0.1 -a $REDIS_PWD --no-auth-warning DBSIZE
redis-cli -h 127.0.0.1 -a $REDIS_PWD --no-auth-warning --bigkeys
redis-cli -h 127.0.0.1 -a $REDIS_PWD --no-auth-warning SLOWLOG GET 5
```
Memoria usada frente al máximo (256 MB) y política de expulsión (`allkeys-lru`), número de claves, claves más grandes
(`session:*`, `cache:product:*`, `queue:emails`) y comandos lentos. Un `KEYS session:*` en el SLOWLOG es una mala
práctica que hay que corregir en el código (usar `SCAN`).

---

## 8. MongoDB y RabbitMQ (gke-*)

### MongoDB
```bash
# [Terminal]
kubectl --context gke-prod -n data port-forward svc/mongodb 27017:27017 &
MONGO_PWD=$(kubectl --context gke-prod -n data get secret mongodb-credentials -o jsonpath='{.data.root-password}' | base64 -d)
mongosh "mongodb://root:$MONGO_PWD@127.0.0.1:27017/admin" --eval "rs.status()"
```
Túnel, contraseña y estado del replica set `rs0` (el miembro debe estar `PRIMARY` con `health: 1`).

```bash
# [Terminal]
mongosh "mongodb://root:$MONGO_PWD@127.0.0.1:27017/admin" --eval "db.adminCommand('listDatabases')"
mongosh "mongodb://root:$MONGO_PWD@127.0.0.1:27017/admin" --eval "db.serverStatus().connections"
```
Bases de datos (`orders`, `catalog`) y conexiones abiertas.

```bash
# [Terminal]
mongosh "mongodb://root:$MONGO_PWD@127.0.0.1:27017/orders?authSource=admin" --eval "db.orders.countDocuments()"
mongosh "mongodb://root:$MONGO_PWD@127.0.0.1:27017/orders?authSource=admin" --eval "db.orders.getIndexes()"
mongosh "mongodb://root:$MONGO_PWD@127.0.0.1:27017/orders?authSource=admin" --eval "db.orders.find({orderId:3900}).explain('executionStats')"
```
Para trabajar en `orders`, el usuario `root` se autentica contra `admin`: añade `?authSource=admin` (si no, «Authentication
failed»). Recuento, índices (`orderId_1`, único) y plan de una consulta (`IXSCAN` = usa índice; `COLLSCAN` = no).

### RabbitMQ
```bash
# [Terminal]
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmq-diagnostics check_running
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl status
```
Que el nodo está arrancado, memoria y disco libres, y alarmas activas.

```bash
# [Terminal]
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl list_queues name messages consumers messages_unacknowledged
```
**El comando más importante de RabbitMQ.** Colas: `orders.created` (la consume `go-orders`), `payments.requested`
(`go-payments`), `orders.dlq` (mensajes muertos) y `emails.send`. Una cola que crece con `consumers 0` indica que su
microservicio está caído.

```bash
# [Terminal]
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl list_exchanges
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl list_bindings
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl list_connections
```
Exchanges (`orders` topic, `payments` direct, `dlx`), enlaces con su routing key y qué servicios están conectados
(`orders-svc`, `payments-svc`).

```bash
# [Terminal]
kubectl --context gke-prod -n data port-forward svc/rabbitmq-management 15672:15672 &
RABBIT_PWD=$(kubectl --context gke-prod -n data get secret rabbitmq-credentials -o jsonpath='{.data.password}' | base64 -d)
rabbitmqadmin -H 127.0.0.1 -P 15672 -u admin -p $RABBIT_PWD list queues
rabbitmqadmin -H 127.0.0.1 -P 15672 -u admin -p $RABBIT_PWD get queue=orders.dlq count=3
```
La API de gestión: mismas colas y lectura de mensajes de la DLQ **sin borrarlos**. En el entorno hay 17 pedidos con
`payment provider timeout`: el siguiente paso sería revisar `go-payments` y el proveedor de pagos, no purgar la cola.

```bash
# [Cloud Shell GCP]
gcloud pubsub topics list
gcloud pubsub subscriptions list
```
El tema `order-events` y su suscripción `order-events-analytics` (eventos de pedidos para analítica).

---

## 9. Cambios en las aplicaciones

> Cualquier cambio hecho a mano en un clúster (escalar, cambiar imagen, editar) **se pierde o se convierte en deriva**
> en el siguiente despliegue con Kustomize. En producción, los cambios definitivos van por git (sección 10).

```bash
# [Terminal]
kubectl --context aks-prod -n backend rollout restart deploy/php-api
kubectl --context aks-prod -n backend rollout status deploy/php-api
```
Reinicio escalonado de `php-api` (por ejemplo, para recargar OPcache o configuración) y espera a que termine.

```bash
# [Terminal]
kubectl --context gke-prod -n microservices set image deploy/go-orders go-orders=registry.tienda.io/go-orders:2.3.0
kubectl --context gke-prod -n microservices rollout status deploy/go-orders
```
Cambia la imagen de un microservicio (solo etiquetas que existan en el registro).

```bash
# [Terminal]
kubectl --context aks-prod -n backend rollout history deploy/php-api
kubectl --context gke-prod -n microservices rollout undo deploy/go-orders
```
Historial de versiones y vuelta a la anterior: la primera acción ante un despliegue que rompe producción.

```bash
# [Terminal]
kubectl --context aks-prod -n web scale deploy webapp --replicas=3
kubectl --context gke-prod -n microservices scale deploy go-payments --replicas=3
```
Más réplicas ante un pico de tráfico. En GKE el cambio se ve en la consola (*Cargas de trabajo*); en AKS, en el portal
(*Espacios de nombres*).

```bash
# [Cloud Shell GCP]
kubectl scale deployment go-orders --replicas=4 -n microservices
```
Lo mismo desde la consola de GCP.

```bash
# [Terminal]
kubectl --context aks-prod -n backend autoscale deploy php-api --min=3 --max=8 --cpu-percent=70
kubectl --context aks-prod get hpa -A
kubectl --context aks-prod -n backend delete hpa php-api
```
Crea un autoescalador para `php-api`, comprueba su objetivo de CPU y réplicas, y bórralo si fue temporal.

```bash
# [Terminal]
kubectl --context aks-prod -n backend exec deploy/php-api -- curl -s localhost:8080/health
kubectl --context aks-prod -n backend exec deploy/php-api -- env
```
Salud interna de la API (`db: ok`, `redis: ok`) y variables con las que corre (cuidado: incluye contraseñas).

---

## 10. Kustomize y deriva de configuración

```bash
# [Terminal]
cd ~/repos/platform-k8s
git pull --rebase
git log --oneline -5
kustomize build overlays/aks-prod | grep image:
```
Estado del repo y qué imágenes declara el overlay de producción.

```bash
# [Terminal]
kubectl --context aks-prod diff -k overlays/aks-prod
kubectl --context gke-prod diff -k overlays/gke-prod
```
Compara lo declarado en git con lo que corre. **Si no imprime nada, coinciden.** Si aparece algo, hay deriva: por
ejemplo, tras un `kubectl scale` manual se verá `- replicas: 8` / `+ replicas: 3`. Revisar la deriva de prod forma parte
de la rutina diaria.

```bash
# [Terminal]
kubectl --context aks-prod apply -k overlays/aks-prod
kubectl --context aks-prod diff -k overlays/aks-prod
```
Vuelve a dejar el clúster como dice git y confirma que ya no hay diferencias. Si el cambio manual era correcto, hazlo al
revés: llévalo al overlay, haz commit y aplícalo.

```bash
# [Terminal]
cd ~/repos/platform-k8s/overlays/aks-pre
kustomize edit set image registry.tienda.io/php-api=registry.tienda.io/php-api:1.9.1
cd ~/repos/platform-k8s
git diff
kubectl --context aks-pre diff -k overlays/aks-pre
kubectl --context aks-pre apply -k overlays/aks-pre
kubectl --context aks-pre -n backend rollout status deploy/php-api
git commit -am "chore: php-api 1.9.1 en pre"
git push
```
Promoción de una versión a preproducción por el camino correcto: cambio en el overlay, revisión, aplicación, seguimiento
y commit. Después, lo mismo con `overlays/aks-prod`.

---

## 11. Nodos, escalado y actualizaciones de los clústeres

### AKS
```bash
# [Terminal]
az aks scale -g rg-tienda-pre -n aks-pre --node-count 4
az aks nodepool scale -g rg-tienda-pre --cluster-name aks-pre -n nodepool1 --node-count 3
```
Cambia el número de nodos (se ve en el portal y en `kubectl get nodes`).

```bash
# [Terminal]
az aks nodepool update -g rg-tienda-prod --cluster-name aks-prod -n nodepool1 --enable-cluster-autoscaler --min-count 4 --max-count 8
```
Activa el autoescalado de nodos. A partir de ahí `az aks scale` devuelve «Cannot scale cluster autoscaler enabled node
pool»: el número lo decide el autoescalador.

```bash
# [Terminal]
az aks get-upgrades -g rg-tienda-prod -n aks-prod -o table
az aks upgrade -g rg-tienda-pre -n aks-pre --kubernetes-version 1.29.7 --yes
```
Versiones disponibles (1.29.7 y 1.30.3) y actualización. Orden: dev → pre → prod, comprobando las aplicaciones entre
cada paso.

```bash
# [Terminal]
az aks stop -g rg-tienda-dev -n aks-dev
az aks show -g rg-tienda-dev -n aks-dev -o json
az aks start -g rg-tienda-dev -n aks-dev
```
Apaga y enciende el clúster de desarrollo (ahorro fuera de horario). `powerState` en el JSON muestra el estado, y el
portal lo refleja.

### GKE
```bash
# [Terminal]
gcloud container clusters resize gke-prod --node-pool default-pool --num-nodes 4 --region europe-west1 --quiet
gcloud container node-pools update default-pool --cluster gke-prod --region europe-west1 --enable-autoscaling --min-nodes 3 --max-nodes 8
```
Cambia el número de nodos o los límites del autoescalado.

```bash
# [Terminal]
gcloud container clusters upgrade gke-pre --region europe-west1 --project tienda-pre --master --cluster-version 1.30.3-gke.1000 --quiet
gcloud container clusters upgrade gke-pre --region europe-west1 --project tienda-pre --node-pool default-pool --cluster-version 1.30.3-gke.1000 --quiet
gcloud container clusters list --project tienda-pre
```
Actualiza primero el plano de control (`--master`) y después los nodos; la lista muestra `MASTER_VERSION` y
`NODE_VERSION`.

### Mantenimiento de un nodo
```bash
# [Terminal]
kubectl --context aks-prod describe node <nodo>
kubectl --context aks-prod cordon <nodo>
kubectl --context aks-prod drain <nodo> --ignore-daemonsets --delete-emptydir-data
kubectl --context aks-prod uncordon <nodo>
```
Revisa condiciones (`MemoryPressure`, `DiskPressure`) y pods del nodo, lo saca del reparto, lo vacía (los pods se
recrean en otros nodos; `mysql-0` incluido, con su corte) y lo devuelve al servicio.

---

## 12. Secretos, permisos y gobierno

### Key Vault y Secret Manager
```bash
# [Cloud Shell Azure]
az keyvault list -o table
az keyvault secret list --vault-name kv-tienda-prod -o table
az keyvault secret show --vault-name kv-tienda-dev -n mysql-app-password
```
Los tres Key Vault (prod con protección de purga), los secretos de prod con su caducidad (`stripe-api-key` caduca el
2027-01-31) y un secreto concreto (el simulador oculta el valor).

```bash
# [Cloud Shell Azure]
az keyvault secret set --vault-name kv-tienda-dev -n mysql-app-password --value <nueva-clave>
```
Rotación: crea una versión nueva del secreto. Después hay que actualizar el Secret de Kubernetes y reiniciar la
aplicación (`rollout restart`). En prod, `kv-tienda-prod` tiene un bloqueo `ReadOnly`: los secretos de prod se cambian
por el pipeline.

```bash
# [Cloud Shell GCP]
gcloud secrets list
gcloud secrets versions list rabbitmq-admin-password
```
Secretos de GCP y sus versiones.

```bash
# [Terminal]
kubectl --context gke-prod -n data get secret rabbitmq-credentials -o jsonpath='{.data.username}' | base64 -d
```
Lee un valor de un Secret de Kubernetes (están en base64, no cifrados).

### Permisos
```bash
# [Cloud Shell Azure]
az role assignment list -o table
```
Quién tiene qué en Azure: `Owner` de la suscripción, `pablo` con `Contributor` en dev/pre y `Reader` en prod,
`sp-github-actions` (pipeline) con `Contributor` en los grupos…

```bash
# [Cloud Shell GCP]
gcloud projects get-iam-policy tienda-prod
gcloud iam service-accounts list
```
Permisos del proyecto de producción y cuentas de servicio (`github-deployer` puede desplegar en GKE y subir imágenes).

```bash
# [Terminal]
kubectl --context aks-prod auth can-i delete pods -n data
kubectl --context aks-prod auth can-i --list -n backend
```
Qué puedes hacer tú en el clúster.

### Gobierno
```bash
# [Cloud Shell Azure]
az lock list -o table
az lock create -n lock-pre-nodelete -g rg-tienda-pre --lock-type CanNotDelete
```
Bloqueos (`rg-tienda-prod` y las copias no se pueden borrar; `kv-tienda-prod` es de solo lectura) y creación de uno nuevo.

```bash
# [Cloud Shell Azure]
az policy assignment list -o table
az advisor recommendation list -o table
```
Directivas (regiones de la UE, etiqueta `entorno` obligatoria, sin RDP/SSH desde Internet, Key Vault con purga) y
recomendaciones de Advisor (coste, fiabilidad, seguridad): revísalas cada semana.

```bash
# [Cloud Shell Azure]
az consumption budget list -o table
```
Presupuestos: `budget-tienda-mensual` lleva gastados 4182,4 de 6000 al mes.

---

## 13. Copias de seguridad

```bash
# [Terminal]
kubectl --context aks-prod -n data get cronjob
kubectl --context aks-prod -n data describe cronjob mysql-backup
```
El CronJob `mysql-backup` hace un `mysqldump` comprimido cada día a las 02:00. Comprueba `LAST SCHEDULE`.

```bash
# [Terminal]
kubectl --context aks-prod -n data create job mysql-backup-manual --from=cronjob/mysql-backup
kubectl --context aks-prod -n data get jobs
kubectl --context aks-prod -n data describe job mysql-backup-manual
kubectl --context aks-prod -n data delete job mysql-backup-manual
```
Copia bajo demanda (antes de una migración o una actualización), comprobación de que terminó (`Complete 1/1`) y limpieza.

```bash
# [Terminal]
mkdir -p ~/backups
mysqldump -h 127.0.0.1 -u root -p$MYSQL_PWD --single-transaction tienda > ~/backups/tienda-prod.sql
ls -lh ~/backups
```
Copia manual de MySQL a tu estación de trabajo (necesita el túnel de la sección 7).

```bash
# [Terminal]
mongodump --uri="mongodb://root:$MONGO_PWD@127.0.0.1:27017/?authSource=admin" --db=orders --out=/home/<usuario>/backups/mongo
```
Copia de la BD `orders` de MongoDB (necesita el túnel de la sección 8).

```bash
# [Cloud Shell Azure]
az storage container list --account-name sttiendabackups -o table
```
Dónde acaban las copias en Azure: `mysql-dumps`, `mongo-dumps` y `velero` (copias del clúster).

```bash
# [Cloud Shell GCP]
gsutil ls
gcloud storage buckets list
```
Bucket de copias de GCP (`tienda-prod-backups`, clase Nearline).

> Una copia que nunca se ha restaurado no es una copia: prueba la restauración en dev de vez en cuando.

---

## 14. Red y acceso desde fuera

```bash
# [Terminal]
kubectl --context aks-prod get svc,ingress -A
kubectl --context aks-prod -n web describe ingress webapp
kubectl --context aks-prod -n ingress-nginx get svc
```
Cómo se publica cada aplicación: Ingress de `www.`, `api.` y `grafana.tienda.example.com`, certificado TLS (cert-manager
con Let's Encrypt) y la IP pública del controlador.

```bash
# [Terminal]
curl -s -o /dev/null -w "%{http_code} %{time_total}\n" https://www.tienda.example.com
curl -sI https://api.tienda.example.com/health
dig www.tienda.example.com +short
openssl s_client -connect www.tienda.example.com:443 -servername www.tienda.example.com
```
La web responde (código y tiempo), la API está sana, el DNS resuelve y el certificado es válido.

```bash
# [Terminal]
kubectl --context aks-prod -n backend exec deploy/php-api -- nc -zv mysql.data 3306
```
Comprueba desde dentro del pod que llega a la base de datos (`<servicio>.<namespace>`).

```bash
# [Cloud Shell Azure]
az network vnet list -o table
az network vnet subnet list -g rg-tienda-prod --vnet-name vnet-tienda-prod -o table
az network nsg list -o table
az network nsg rule list -g rg-tienda-prod --nsg-name nsg-tienda-prod -o table
```
Redes de Azure: `vnet-tienda-prod` (10.40.0.0/16) con subredes de AKS, ingress y endpoints privados, y las reglas del NSG
(HTTPS y HTTP desde Internet, SSH solo desde el bastión, todo lo demás denegado).

```bash
# [Cloud Shell GCP]
gcloud compute firewall-rules list
```
Reglas de firewall de GCP: health checks, tráfico interno y SSH solo por IAP.

---

## 15. Incidencias: qué ejecutar según el síntoma

```bash
# [Terminal]
incident list
incident start INC-005
incident hint
incident check
incident resolve --rca "go-orders sin consumidores: <causa> -> <acción>"
```
El terminal trae 13 incidencias reales del entorno (Redis OOM, MySQL Too many connections, cola creciendo, nodo
NotReady, deriva de Kustomize…). Al iniciar una, el fallo se inyecta en tu mundo y estos comandos son los que hay que
usar para encontrarlo.

| Síntoma | Comandos en este entorno |
|---|---|
| **Errores 5xx en la web o la API** | `promtool query instant http://127.0.0.1:9090 'http_requests:error_ratio'` → `kubectl --context aks-prod -n backend get pods` → `kubectl … logs -l app=php-api --since=10m` → `kubectl … exec deploy/php-api -- curl -s localhost:8080/health` |
| **La API va lenta (p95 alto)** | `promtool … 'http_request_duration_seconds:p95'` → `kubectl --context aks-prod -n backend top pods` → `kubectl get hpa -A` → `SHOW PROCESSLIST` en MySQL y `SLOWLOG GET` en Redis |
| **Pod en CrashLoopBackOff** | `kubectl … describe pod <pod>` (Last State, Exit Code) → `kubectl … logs <pod> --previous` → `kubectl … rollout history` → `rollout undo` si coincide con un despliegue |
| **OOMKilled / exit code 137** | `kubectl … describe pod <pod>` → `kubectl … top pods` → comparar con `limits` en `describe deploy` → subir el límite en el overlay |
| **Despliegue atascado / ImagePullBackOff** | `kubectl … rollout status` → `kubectl … get events --field-selector type=Warning` → `az acr repository show-tags -n tiendaregistry --repository <app>` → `az aks check-acr …` |
| **Pedidos sin procesar** | `kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl list_queues name messages consumers` → `kubectl --context gke-prod -n microservices get pods` → `logs deploy/go-orders` → `rabbitmqadmin get queue=orders.dlq` |
| **MySQL: Too many connections** | `SHOW GLOBAL STATUS LIKE 'Threads_connected'` frente a `max_connections` → `SHOW PROCESSLIST` (conexiones `Sleep` de la app) → réplicas de `php-api` × tamaño del pool |
| **Redis: errores de memoria** | `INFO memory` (`used_memory` frente a `maxmemory`) → `CONFIG GET maxmemory-policy` → `--bigkeys` |
| **Pods Pending / desalojados** | `kubectl … describe pod` (`FailedScheduling`) → `kubectl … describe node` (`DiskPressure`, recursos asignados) → `az aks scale` / `gcloud container clusters resize` |
| **Nodo NotReady** | `kubectl --context gke-prod get nodes` → `describe node` → `cordon` + `drain` → revisar el grupo de nodos en la nube |
| **Producción con configuración de pre** | `kubectl --context aks-prod diff -k overlays/aks-prod` → `kubectl --context aks-prod apply -k overlays/aks-prod` |

Al cerrar: deja escrita la causa raíz, la corrección y la medida preventiva (una alerta nueva, un límite, un test…), y
quita los silencios que pusiste.

---

## 16. Rutina diaria

**1. Al empezar (5 minutos)**
```bash
# [Terminal]
az account show -o table && gcloud config list
kubectl --context aks-prod get nodes
kubectl --context gke-prod get nodes
kubectl --context aks-prod get pods -A --field-selector=status.phase!=Running
kubectl --context gke-prod get pods -A --field-selector=status.phase!=Running
kubectl --context aks-prod get events -A --field-selector type=Warning
```
Sesiones activas, nodos y pods con problemas en los dos clústeres de producción, y avisos recientes.

**2. Salud de los servicios**
```bash
# [Terminal]
promtool query instant http://127.0.0.1:9090 'http_requests:error_ratio'
promtool query instant http://127.0.0.1:9090 'http_request_duration_seconds:p95'
promtool query instant http://127.0.0.1:9090 'increase(kube_pod_container_status_restarts_total[1h]) > 0'
amtool --alertmanager.url=http://127.0.0.1:9093 alert query
curl -s -o /dev/null -w "%{http_code} %{time_total}\n" https://www.tienda.example.com
```
Errores, latencia, reinicios, alertas abiertas y la web respondiendo.

**3. Datos y colas**
```bash
# [Terminal]
kubectl --context gke-prod -n data exec rabbitmq-0 -- rabbitmqctl list_queues name messages consumers
promtool query instant http://127.0.0.1:9090 'mysql_global_status_threads_connected'
kubectl --context aks-prod -n data get cronjob
```
Colas sin acumular (y mirar si `orders.dlq` crece), conexiones de MySQL y que la copia de la noche se hizo.

**4. Deriva y capacidad**
```bash
# [Terminal]
cd ~/repos/platform-k8s && git pull --rebase
kubectl --context aks-prod diff -k overlays/aks-prod
kubectl --context gke-prod diff -k overlays/gke-prod
kubectl --context aks-prod top nodes
kubectl --context gke-prod top nodes
```
Producción igual que git y con margen de CPU y memoria.

**5. Nube y gobierno (semanal)**
```bash
# [Cloud Shell Azure]
az monitor alert list -o table
az consumption budget list -o table
az advisor recommendation list -o table
az keyvault secret list --vault-name kv-tienda-prod -o table
```
```bash
# [Cloud Shell GCP]
gcloud monitoring uptime list
gcloud monitoring policies list
```
Alertas desactivadas que deberían estar activas, gasto frente a presupuesto, recomendaciones nuevas, secretos a punto de
caducar y disponibilidad del servicio de pedidos.

**6. Al cerrar**
- Los cambios hechos a mano están en git o se han revertido (`diff -k` vacío).
- No quedan silencios olvidados (`amtool … silence query`) ni túneles abiertos (`jobs`).
- `aks-dev` apagado si nadie lo usa (`az aks stop -g rg-tienda-dev -n aks-dev`).
- Incidencias documentadas.

---

## 17. Limitaciones del simulador

Comandos reales que el simulador no admite o admite de otra forma (no son errores tuyos):

| No funciona | Usa en su lugar |
|---|---|
| Bucles de shell (`for … do … done`, `while`) | Escribir un comando por clúster |
| `kubectl get ds` / `daemonset` y `kubectl get networkpolicy` | `kubectl get deploy,sts,cronjob -A` |
| `kubectl logs job/<nombre>` | `kubectl describe job <nombre>` |
| `az … --query <expr>` (por ejemplo `--query powerState`) | `-o json` y leer el campo |
| `jq '.[].name'` o `jq '.[] \| .name'` | La salida JSON sin filtrar (o `jq length`) |
| `az monitor …` en el terminal | El Cloud Shell de Azure (`az monitor alert list`) o Prometheus/Grafana |
| `gcloud container node-pools describe` y `gcloud container get-server-config` | `gcloud container clusters describe <clúster>` y `node-pools list` |
| `gcloud container clusters update … --enable-autoscaling` | `gcloud container node-pools update <pool> … --enable-autoscaling` |
| `gcloud container clusters upgrade … --node-pool` sin versión | Añadir `--cluster-version` |
| `mongosh …/orders` sin `authSource` | `…/orders?authSource=admin` o `--authenticationDatabase admin` |
| `az account set` en el Cloud Shell de Azure | No hace falta: el Cloud Shell muestra los recursos de las dos suscripciones |
| Crear AKS, ACR o bases de datos desde el Cloud Shell de Azure | El portal (pero en este contexto ya existen) |

Si un comando no se reconoce, `help <comando>` dentro del terminal muestra la sintaxis que admite el simulador.
