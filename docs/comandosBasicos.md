# Comandos básicos del puesto DevOps / SRE

Chuleta de los comandos que más se usan en el puesto: operar AKS y GKE (dev, pre y prod) con Kustomize, mantener los
pipelines de CI/CD (PHP, Go y webapps), cuidar MySQL, MongoDB, Redis y RabbitMQ, vigilar la plataforma con
Grafana/Prometheus/Loki y resolver incidencias desde el clúster hasta el código.

Los ejemplos usan los nombres de la empresa «Tienda» de la plataforma: clústeres `aks-dev/pre/prod` y `gke-dev/pre/prod`,
grupos de recursos `rg-tienda-<entorno>`, proyectos `tienda-<entorno>`, registro `registry.tienda.io` y los namespaces
`backend` (PHP), `web` (webapp), `microservices` (Go), `data` (bases de datos y colas) y `monitoring`.

> Formato: cada comando va en su bloque y debajo se explica para qué sirve y cuándo usarlo.
> `<...>` indica un valor que hay que sustituir.

> **Rutas de Kustomize.** Los manifiestos están en el repo `~/repos/platform-k8s`, con **un overlay por clúster**:
> `overlays/aks-dev`, `overlays/aks-pre`, `overlays/aks-prod`, `overlays/gke-dev`, `overlays/gke-pre` y
> `overlays/gke-prod`. Todos los comandos con `overlays/...` se lanzan desde esa carpeta:
> ```bash
> cd ~/repos/platform-k8s
> ls overlays
> ```
> Si los lanzas desde otra carpeta verás `Error: must build at directory: not a valid directory`.

## Índice
1. [Regla de oro antes de tocar nada](#1-regla-de-oro-antes-de-tocar-nada)
2. [Acceso a la nube y a los clústeres](#2-acceso-a-la-nube-y-a-los-clústeres)
3. [Creación de infraestructura](#3-creación-de-infraestructura)
4. [Kubernetes: consultar el estado](#4-kubernetes-consultar-el-estado)
5. [Kubernetes: crear y desplegar](#5-kubernetes-crear-y-desplegar)
6. [Kubernetes: editar, escalar y revertir](#6-kubernetes-editar-escalar-y-revertir)
7. [Kustomize](#7-kustomize)
8. [Helm](#8-helm)
9. [Contenedores e imágenes](#9-contenedores-e-imágenes)
10. [Git y flujo de trabajo](#10-git-y-flujo-de-trabajo)
11. [CI/CD y build de aplicaciones (PHP, Go, webapps)](#11-cicd-y-build-de-aplicaciones-php-go-webapps)
12. [Bases de datos y colas](#12-bases-de-datos-y-colas)
13. [Observabilidad: logs, métricas, trazas y alertas](#13-observabilidad-logs-métricas-trazas-y-alertas)
14. [Diagnóstico de incidencias (del clúster al código)](#14-diagnóstico-de-incidencias-del-clúster-al-código)
15. [Linux en nodos y máquinas](#15-linux-en-nodos-y-máquinas)
16. [Red y conectividad](#16-red-y-conectividad)
17. [Seguridad, secretos y permisos](#17-seguridad-secretos-y-permisos)
18. [Mantenimiento: actualizaciones, backups y costes](#18-mantenimiento-actualizaciones-backups-y-costes)
19. [Utilidades de texto y JSON/YAML](#19-utilidades-de-texto-y-jsonyaml)
20. [Rutina diaria (checklist)](#20-rutina-diaria-checklist)
21. [Comandos propios del simulador](#21-comandos-propios-del-simulador)

---

## 1. Regla de oro antes de tocar nada

```bash
kubectl config current-context
```
Muestra a qué clúster apuntan tus comandos. Ejecútalo **siempre** antes de cualquier cambio: un `delete` en `aks-prod`
creyendo que estás en `aks-dev` es el error clásico del puesto.

```bash
cd ~/repos/platform-k8s
kubectl --context aks-dev diff -k overlays/aks-dev
```
Enseña qué cambiaría en el clúster sin aplicar nada. Es el «ensayo» obligatorio antes de un `apply` en pre o prod. Si no
imprime nada, el clúster ya coincide con el overlay. El overlay y el contexto deben ser **el mismo clúster**: poner
`--context` explícito evita aplicar el overlay de prod en dev o al revés.

```bash
kubectl --context aks-dev apply -k overlays/aks-dev --dry-run=server
```
Valida el manifiesto contra el API server (esquema, admission webhooks, cuotas) sin guardar cambios.

```bash
az aks get-credentials -g rg-tienda-prod -n aks-prod
kubectl --context aks-prod diff -k overlays/aks-prod
```
Para pre y prod primero hay que descargar las credenciales del clúster; sin ellas, kubectl responde
`context "aks-prod" does not exist`.

```bash
az deployment group what-if -g rg-tienda-prod --template-file main.json
```
Equivalente al `diff` para plantillas ARM/Bicep en Azure: lista qué recursos se crean, cambian o borran.

---

## 2. Acceso a la nube y a los clústeres

### Azure
```bash
az login
```
Inicia sesión en Azure (abre el navegador o usa código de dispositivo). Primer paso del día si el token ha caducado.

```bash
az account list -o table
az account set --subscription tienda-sub-001
```
Lista las suscripciones a las que tienes acceso y fija la activa. Muchos errores «no encuentro el recurso» son por estar
en otra suscripción.

```bash
az account show -o json
```
Confirma usuario, tenant y suscripción activos.

```bash
az aks get-credentials -g rg-tienda-prod -n aks-prod
```
Descarga las credenciales del clúster AKS y añade su contexto a `~/.kube/config`.

### Google Cloud
```bash
gcloud auth login
gcloud config set project tienda-prod
```
Inicia sesión y fija el proyecto activo.

```bash
gcloud config list
gcloud projects list
```
Muestra la configuración activa (cuenta, proyecto, región) y los proyectos disponibles.

```bash
gcloud container clusters get-credentials gke-prod --region europe-west1 --project tienda-prod
```
Descarga las credenciales del clúster GKE y crea su contexto en kubectl.

### Contextos de Kubernetes
```bash
kubectl config get-contexts
kubectl config use-context aks-pre
```
Lista los contextos (clústeres) configurados y cambia al indicado.

```bash
kubectl config set-context --current --namespace=backend
```
Fija el namespace por defecto del contexto actual para no tener que poner `-n` en cada comando.

```bash
kubectx aks-dev
kubens microservices
```
Atajos para cambiar de contexto y de namespace (más rápidos que `kubectl config`).

---

## 3. Creación de infraestructura

### Azure
```bash
az group create -n rg-tienda-dev -l westeurope --tags env=dev owner=plataforma
```
Crea un grupo de recursos: el contenedor lógico donde viven los recursos de un entorno. Las etiquetas sirven para costes
y gobierno.

```bash
az network vnet create -g rg-tienda-dev -n vnet-tienda-dev --address-prefix 10.10.0.0/16 \
  --subnet-name snet-aks --subnet-prefix 10.10.0.0/22
```
Crea la red virtual y la subred donde irán los nodos de AKS.

```bash
az network nsg create -g rg-tienda-dev -n nsg-aks
az network nsg rule create -g rg-tienda-dev --nsg-name nsg-aks -n allow-https --priority 100 \
  --destination-port-ranges 443 --access Allow --protocol Tcp
```
Crea un grupo de seguridad de red y una regla que permite HTTPS entrante.

```bash
az acr create -g rg-tienda-shared -n tiendaregistry --sku Premium
```
Crea el Azure Container Registry donde se publican las imágenes.

```bash
az aks create -g rg-tienda-dev -n aks-dev --node-count 3 --node-vm-size Standard_D4s_v5 \
  --enable-managed-identity --attach-acr tiendaregistry --generate-ssh-keys
```
Crea el clúster AKS con 3 nodos, identidad gestionada y permiso para tirar imágenes del ACR.

```bash
az aks nodepool add -g rg-tienda-dev --cluster-name aks-dev -n userpool --node-count 2 --mode User
```
Añade un grupo de nodos de usuario (para cargas de aplicación separadas de las del sistema).

```bash
az keyvault create -g rg-tienda-dev -n kv-tienda-dev -l westeurope
```
Crea el Key Vault donde guardar contraseñas, cadenas de conexión y certificados.

```bash
az monitor log-analytics workspace create -g rg-tienda-dev -n log-tienda-dev
```
Crea el área de trabajo de Log Analytics donde Azure Monitor guarda logs y métricas.

```bash
az postgres flexible-server create -g rg-tienda-dev -n pg-tienda-dev --tier Burstable --sku-name Standard_B1ms
az redis create -g rg-tienda-dev -n redis-tienda-dev -l westeurope --sku Basic --vm-size c0
```
Crea una base de datos gestionada y una caché Redis gestionada (PaaS), en lugar de operarlas dentro del clúster.

### Google Cloud
```bash
gcloud projects create tienda-dev
gcloud services enable container.googleapis.com artifactregistry.googleapis.com sqladmin.googleapis.com
```
Crea el proyecto y activa las APIs necesarias (GKE, Artifact Registry, Cloud SQL). Sin la API activada, nada se crea.

```bash
gcloud compute networks create vpc-tienda --subnet-mode=custom
gcloud compute networks subnets create snet-gke --network=vpc-tienda --region=europe-west1 --range=10.20.0.0/20
gcloud compute firewall-rules create allow-internal --network=vpc-tienda --allow=tcp,udp,icmp --source-ranges=10.20.0.0/20
```
Crea la VPC, la subred del clúster y una regla de firewall para el tráfico interno.

```bash
gcloud artifacts repositories create tienda --repository-format=docker --location=europe-west1
```
Crea el repositorio de imágenes Docker (equivalente al ACR).

```bash
gcloud iam service-accounts create gke-workloads --display-name="Cargas de GKE"
```
Crea una cuenta de servicio para que las aplicaciones accedan a otros servicios de GCP con permisos mínimos.

```bash
gcloud container clusters create gke-dev --region europe-west1 --num-nodes 1 \
  --machine-type e2-standard-4 --network vpc-tienda --subnetwork snet-gke --enable-ip-alias
```
Crea el clúster GKE regional (`--num-nodes` es por zona).

```bash
gcloud container node-pools create highmem --cluster gke-dev --region europe-west1 --machine-type e2-highmem-4 --num-nodes 1
```
Añade un grupo de nodos con más memoria (por ejemplo para MongoDB o RabbitMQ).

```bash
gcloud sql instances create sql-tienda-dev --database-version=MYSQL_8_0 --tier=db-custom-2-7680 --region=europe-west1
gcloud redis instances create redis-tienda-dev --size=1 --region=europe-west1
gcloud pubsub topics create orders-created
```
Crea MySQL gestionado (Cloud SQL), Redis gestionado (Memorystore) y un tema de Pub/Sub.

### Namespaces y objetos base en Kubernetes
```bash
kubectl create namespace backend
```
Crea un namespace (espacio aislado para una aplicación o equipo).

```bash
kubectl create secret generic mysql-credentials -n data --from-literal=root-password='<pwd>'
```
Crea un Secret a partir de valores literales. En la práctica, los secretos deben salir de Key Vault / Secret Manager, no
de la línea de comandos.

```bash
kubectl create configmap php-config -n backend --from-file=php.ini
```
Crea un ConfigMap a partir de un fichero (configuración no secreta).

```bash
kubectl create secret docker-registry regcred -n backend --docker-server=registry.tienda.io \
  --docker-username=<user> --docker-password=<token>
```
Crea el secreto que usa el clúster para descargar imágenes de un registro privado.

---

## 4. Kubernetes: consultar el estado

```bash
kubectl get nodes -o wide
```
Lista los nodos con su estado, versión, IP y sistema operativo. `NotReady` es señal de alarma.

```bash
kubectl get pods -A
kubectl get pods -n backend -o wide
```
Lista pods en todos los namespaces o en uno concreto (con `-o wide` se ve en qué nodo corre cada pod).

```bash
kubectl get pods -A | grep -v Running
kubectl get pods -A --field-selector=status.phase!=Running
```
Muestra sólo los pods que no están `Running`: el primer vistazo de cada mañana.

```bash
kubectl get all -n microservices
```
Resumen de Deployments, ReplicaSets, Pods y Services del namespace.

```bash
kubectl get deploy,sts,ds -A
```
Lista Deployments, StatefulSets y DaemonSets de todo el clúster.

```bash
kubectl get svc,ingress -n web
kubectl get endpoints php-api -n backend
```
Muestra cómo se expone una aplicación. Un Service sin endpoints significa que ningún pod coincide con su selector o
ninguno está listo.

```bash
kubectl get pvc -A
kubectl get pv
```
Lista los volúmenes persistentes y sus solicitudes. Un PVC en `Pending` bloquea el arranque de bases de datos.

```bash
kubectl get events -A --sort-by=.lastTimestamp | tail -30
kubectl get events -n backend --field-selector type=Warning
```
Muestra los eventos más recientes o sólo los avisos: aquí aparecen `FailedScheduling`, `BackOff`, `OOMKilling`, etc.

```bash
kubectl describe pod <pod> -n backend
```
Detalle completo de un pod: imagen, variables, sondas, límites, último estado (`OOMKilled`, `Error`) y eventos. Es el
comando más útil para diagnosticar.

```bash
kubectl describe node <nodo>
```
Detalle de un nodo: capacidad, recursos asignados, *taints* y condiciones (`MemoryPressure`, `DiskPressure`).

```bash
kubectl get deploy php-api -n backend -o yaml
kubectl get pod <pod> -n backend -o jsonpath='{.spec.containers[*].image}'
```
Muestra el objeto completo en YAML o extrae un campo concreto (por ejemplo, la imagen desplegada).

```bash
kubectl top nodes
kubectl top pods -n microservices --sort-by=memory
```
Consumo real de CPU y memoria (necesita metrics-server). Sirve para detectar pods cerca de su límite.

```bash
kubectl api-resources
kubectl explain deployment.spec.strategy
```
Lista los tipos de objeto del clúster y explica cualquier campo de un manifiesto sin salir del terminal.

```bash
kubectl get pods -n backend -l app=php-api -w
```
Observa en directo (`-w`) los pods de una aplicación filtrados por etiqueta; útil durante un despliegue.

```bash
k9s
```
Interfaz de texto interactiva para navegar por el clúster, ver logs y entrar en pods.

---

## 5. Kubernetes: crear y desplegar

```bash
kubectl apply -f deployment.yaml
```
Crea o actualiza los objetos definidos en un fichero (modo declarativo; es el que se usa en el día a día).

```bash
cd ~/repos/platform-k8s
kubectl --context aks-dev apply -k overlays/aks-dev
```
Aplica una configuración de Kustomize (base + parches del clúster). Es la forma estándar de desplegar en este puesto.

```bash
kubectl create deployment demo --image=nginx:1.27 -n web --dry-run=client -o yaml > demo.yaml
```
Genera un manifiesto de ejemplo sin crear nada; punto de partida rápido para escribir YAML.

```bash
kubectl expose deployment demo -n web --port=80 --target-port=8080
```
Crea un Service que expone un Deployment.

```bash
kubectl run tmp --rm -it --image=busybox -- sh
```
Lanza un pod temporal para hacer pruebas dentro del clúster (DNS, conectividad) y se borra al salir.

```bash
kubectl create job db-migrate --from=cronjob/mysql-backup -n data
```
Lanza a mano una ejecución de un CronJob (por ejemplo, forzar un backup o una migración).

```bash
kubectl delete -k overlays/aks-dev
kubectl delete pod <pod> -n backend
```
Borra lo que define un overlay o un pod concreto. Borrar un pod de un Deployment lo recrea: es una forma de reiniciarlo.

---

## 6. Kubernetes: editar, escalar y revertir

```bash
kubectl edit deploy php-api -n backend
```
Abre el objeto en el editor y aplica los cambios al guardar. Útil en una emergencia, pero el cambio se pierde en el
siguiente despliegue si no se lleva a git.

```bash
kubectl set image deploy/go-orders go-orders=registry.tienda.io/go-orders:2.3.1 -n microservices
```
Cambia la imagen de un contenedor y dispara un *rolling update*.

```bash
kubectl set env deploy/php-api -n backend LOG_LEVEL=debug
kubectl set resources deploy/php-api -n backend --limits=memory=512Mi --requests=cpu=200m
```
Cambia variables de entorno o los recursos (requests/limits) de un Deployment.

```bash
kubectl scale deploy go-payments --replicas=4 -n microservices
```
Cambia el número de réplicas.

```bash
kubectl autoscale deploy php-api -n backend --min=2 --max=10 --cpu-percent=70
kubectl get hpa -A
```
Crea un HorizontalPodAutoscaler que escala según la CPU, y lista los que existen con su uso actual.

```bash
kubectl rollout status deploy/php-api -n backend
```
Espera y muestra el progreso de un despliegue. En los pipelines marca si el despliegue terminó bien.

```bash
kubectl rollout history deploy/php-api -n backend
```
Lista las revisiones anteriores del Deployment.

```bash
kubectl rollout undo deploy/php-api -n backend
kubectl rollout undo deploy/php-api -n backend --to-revision=3
```
Vuelve a la revisión anterior (o a una concreta). Es el «botón rojo» cuando un despliegue rompe producción.

```bash
kubectl rollout restart deploy/php-api -n backend
```
Reinicia todos los pods de forma escalonada sin cambiar nada. En PHP con OPcache (`validate_timestamps=0`) es la forma de
cargar código o configuración nueva.

```bash
kubectl rollout pause deploy/webapp -n web
kubectl rollout resume deploy/webapp -n web
```
Pausa un despliegue (para encadenar varios cambios o hacer un canary manual) y lo reanuda.

```bash
kubectl patch deploy webapp -n web -p '{"spec":{"replicas":3}}'
```
Modifica un campo concreto con un parche JSON, sin abrir el editor.

```bash
kubectl label pod <pod> -n backend debug=true
kubectl annotate deploy php-api -n backend kubernetes.io/change-cause="hotfix IVA"
```
Añade etiquetas o anotaciones. La anotación `change-cause` aparece en `rollout history`.

```bash
kubectl cordon <nodo>
kubectl drain <nodo> --ignore-daemonsets --delete-emptydir-data
kubectl uncordon <nodo>
```
Marca un nodo como no planificable, lo vacía de pods (para mantenimiento) y lo vuelve a habilitar.

```bash
kubectl taint nodes <nodo> dedicated=db:NoSchedule
```
Reserva un nodo para cargas concretas (sólo podrán ir los pods que toleren ese *taint*).

---

## 7. Kustomize

```bash
cd ~/repos/platform-k8s
kustomize build overlays/aks-prod
kubectl kustomize overlays/gke-prod
```
Genera el YAML final de un clúster sin aplicarlo. Sirve para revisar qué se va a desplegar.

```bash
kustomize build overlays/aks-pre | kubectl diff -f -
```
Compara el resultado del overlay con lo que hay en el clúster.

```bash
cd ~/repos/platform-k8s/overlays/aks-pre && kustomize edit set image registry.tienda.io/php-api=registry.tienda.io/php-api:1.9.1
```
Cambia la etiqueta de imagen en el `kustomization.yaml` del entorno. Es lo que hace el pipeline al promocionar una versión.

```bash
kustomize edit add resource ../../base
kustomize edit add patch --path replicas.yaml --kind Deployment --name php-api
kustomize edit set namespace backend
kustomize edit add configmap app-config --from-literal=FEATURE_X=true
```
Añade recursos, parches, namespace o generadores de ConfigMap al `kustomization.yaml` sin editarlo a mano.

```bash
kustomize create --autodetect
```
Crea un `kustomization.yaml` con todos los YAML de la carpeta actual.

Estructura del repo `~/repos/platform-k8s`:
```
platform-k8s/
├── base/
│   ├── aks/             # php-api (backend PHP) + webapp
│   └── gke/             # go-orders + go-payments (microservicios Go)
└── overlays/            # un overlay por clúster
    ├── aks-dev/         # réplicas bajas, LOG_LEVEL=debug
    ├── aks-pre/
    ├── aks-prod/        # más réplicas y más memoria
    ├── gke-dev/
    ├── gke-pre/
    └── gke-prod/
```
En muchas empresas los overlays se llaman sólo `dev/pre/prod`; aquí llevan el nombre del clúster porque hay dos
proveedores (AKS y GKE).

---

## 8. Helm

```bash
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
```
Añade un repositorio de charts y actualiza el índice.

```bash
helm search repo rabbitmq
helm show values bitnami/rabbitmq > values.yaml
```
Busca charts y vuelca sus valores por defecto para personalizarlos.

```bash
helm install monitoring prometheus-community/kube-prometheus-stack -n monitoring --create-namespace -f values.yaml
```
Instala un chart (aquí la pila Prometheus + Grafana + Alertmanager).

```bash
helm upgrade --install monitoring prometheus-community/kube-prometheus-stack -n monitoring -f values.yaml
```
Actualiza la release o la instala si no existe (idempotente; la forma recomendada en pipelines).

```bash
helm list -A
helm status monitoring -n monitoring
helm history monitoring -n monitoring
```
Lista las releases, su estado y su historial de versiones.

```bash
helm rollback monitoring 2 -n monitoring
helm uninstall monitoring -n monitoring
```
Vuelve a una revisión anterior o desinstala la release.

```bash
helm template monitoring prometheus-community/kube-prometheus-stack -f values.yaml
helm get values monitoring -n monitoring
```
Renderiza el YAML sin instalar y muestra los valores con los que se instaló una release.

---

## 9. Contenedores e imágenes

```bash
docker build -t registry.tienda.io/go-orders:2.3.1 .
```
Construye una imagen a partir del `Dockerfile` de la carpeta actual.

```bash
docker run --rm -p 8080:8080 registry.tienda.io/go-orders:2.3.1
```
Ejecuta la imagen en local para probarla antes de publicarla.

```bash
docker login registry.tienda.io
az acr login -n tiendaregistry
gcloud auth configure-docker europe-west1-docker.pkg.dev
```
Inicia sesión en el registro de imágenes (genérico, ACR o Artifact Registry).

```bash
docker push registry.tienda.io/go-orders:2.3.1
docker pull registry.tienda.io/go-orders:2.3.1
```
Publica o descarga una imagen.

```bash
docker images
docker ps -a
docker logs -f <contenedor>
docker exec -it <contenedor> sh
```
Lista imágenes y contenedores, sigue los logs de uno y entra en él.

```bash
docker inspect <imagen|contenedor>
docker history registry.tienda.io/php-api:1.8.2
```
Muestra la configuración completa y las capas de la imagen (para ver por qué pesa tanto).

```bash
docker system df
docker system prune -a
```
Muestra el espacio que ocupa Docker y limpia imágenes y contenedores no usados.

```bash
docker compose up -d
docker compose logs -f
docker compose down
```
Levanta, observa y para un entorno local con varios servicios (app + MySQL + Redis…).

```bash
az acr repository list -n tiendaregistry -o table
az acr repository show-tags -n tiendaregistry --repository php-api -o table
gcloud artifacts docker images list europe-west1-docker.pkg.dev/tienda-prod/tienda
```
Lista repositorios y etiquetas del registro para comprobar que la versión a desplegar existe.

```bash
crictl ps
crictl logs <id>
crictl images
```
Lo mismo pero dentro de un nodo de Kubernetes (containerd), cuando kubectl no basta.

---

## 10. Git y flujo de trabajo

```bash
git status
git log --oneline --graph -20
```
Estado del repositorio y últimos commits en forma de árbol.

```bash
git switch -c fix/iva-redondeo
```
Crea y cambia a una rama nueva para el cambio.

```bash
git add -p
git commit -m "fix: redondeo de IVA en pedidos"
git push -u origin fix/iva-redondeo
```
Prepara los cambios por fragmentos, crea el commit y sube la rama.

```bash
git pull --rebase
git fetch --all --prune
```
Trae cambios del remoto manteniendo un historial lineal y limpia ramas remotas borradas.

```bash
git diff
git diff main...HEAD
git show <commit>
```
Muestra cambios sin confirmar, los de tu rama frente a `main` o los de un commit.

```bash
git log -p -- overlays/aks-prod/kustomization.yaml
git blame app/Services/OrderService.php
```
Historial de cambios de un fichero y quién cambió cada línea: clave para saber qué despliegue introdujo un fallo.

```bash
git revert <commit>
```
Deshace un commit creando otro nuevo (seguro en ramas compartidas, a diferencia de `reset`).

```bash
git bisect start
git bisect bad
git bisect good <commit>
```
Búsqueda binaria del commit que introdujo un error.

```bash
git tag -a v1.8.2 -m "Release 1.8.2"
git push origin v1.8.2
```
Etiqueta una versión; muchos pipelines despliegan a prod al crear una etiqueta.

```bash
git stash
git stash pop
```
Guarda temporalmente cambios sin confirmar para atender una urgencia y los recupera después.

```bash
gh pr create --fill
gh pr list
gh pr checks
gh run list
gh run view <id> --log-failed
```
Crea y lista pull requests, consulta el estado de los checks y los logs de las ejecuciones fallidas de GitHub Actions.

---

## 11. CI/CD y build de aplicaciones (PHP, Go, webapps)

### PHP
```bash
composer install --no-dev --optimize-autoloader
```
Instala dependencias exactas del `composer.lock` para producción. (`composer update` cambia versiones: sólo en desarrollo.)

```bash
vendor/bin/phpunit
vendor/bin/phpstan analyse --level=6
vendor/bin/phpcs
```
Ejecuta las pruebas, el análisis estático y la revisión de estilo.

```bash
php -v
php -m
php -i | grep opcache
```
Versión, extensiones cargadas y configuración de OPcache.

```bash
php artisan migrate --force
php artisan config:cache
```
Migraciones y caché de configuración en Laravel (se lanzan en el despliegue, normalmente como Job).

### Go
```bash
go mod tidy
go mod download
```
Ordena y descarga las dependencias del módulo.

```bash
go build ./...
CGO_ENABLED=0 GOOS=linux go build -o bin/app ./cmd/app
```
Compila el proyecto; la segunda forma genera un binario estático listo para una imagen `scratch`/`distroless`.

```bash
go test ./... -race -cover
go vet ./...
golangci-lint run
gofmt -l .
```
Pruebas con detector de carreras y cobertura, análisis estático, linter y comprobación de formato.

### Webapps
```bash
npm ci
npm run build
npm test
npm run lint
```
Instalación reproducible (desde `package-lock.json`), build de producción, pruebas y linter.

```bash
npm audit
npm outdated
```
Revisa vulnerabilidades y dependencias desactualizadas.

### Pipelines
```bash
gh workflow list
gh workflow run ci.yml --ref main
gh run watch
```
Lista y lanza a mano workflows de GitHub Actions y sigue una ejecución en directo.

```bash
act -j build
```
Ejecuta un job de GitHub Actions en local para depurar el pipeline sin hacer push.

```bash
az pipelines run --name tienda-ci
az pipelines runs list -o table
```
Lanza y lista ejecuciones de Azure DevOps Pipelines.

```bash
gcloud builds submit --config cloudbuild.yaml .
gcloud builds list --limit=5
gcloud builds log <id>
```
Lanza un build en Cloud Build y consulta ejecuciones y logs.

```bash
make build test
```
Muchos repos agrupan los pasos en un `Makefile`; `make` es la entrada común en local y en CI.

---

## 12. Bases de datos y colas

### MySQL
```bash
kubectl port-forward svc/mysql 3306:3306 -n data
mysql -h 127.0.0.1 -u root -p
```
Abre un túnel al MySQL del clúster y conéctate con el cliente.

```sql
SHOW DATABASES; SHOW PROCESSLIST; SHOW ENGINE INNODB STATUS\G
SHOW VARIABLES LIKE 'max_connections'; SHOW GLOBAL STATUS LIKE 'Threads_connected';
EXPLAIN SELECT * FROM orders WHERE status='pending';
```
Consultas de diagnóstico: conexiones activas, bloqueos, límites y plan de ejecución de una consulta lenta.

```bash
mysqldump -h 127.0.0.1 -u root -p --single-transaction tienda > tienda.sql
mysql -h 127.0.0.1 -u root -p tienda < tienda.sql
```
Copia de seguridad consistente sin bloquear tablas, y restauración.

```bash
mysqladmin -h 127.0.0.1 -u root -p status
mysqlcheck -h 127.0.0.1 -u root -p --all-databases
```
Estado rápido del servidor y comprobación de tablas.

### MongoDB
```bash
mongosh "mongodb://localhost:27017"
```
Cliente de MongoDB (tras un `port-forward svc/mongodb 27017 -n data`).

```js
rs.status()
db.serverStatus().connections
db.orders.find({status:"pending"}).limit(5)
db.orders.getIndexes()
db.orders.find({orderId:123}).explain("executionStats")
```
Estado del replica set, conexiones, consultas, índices y plan de ejecución.

```bash
mongodump --uri="mongodb://localhost:27017" --db=orders --out=backup/
mongorestore --uri="mongodb://localhost:27017" backup/
```
Copia de seguridad y restauración.

### Redis
```bash
redis-cli -h localhost -p 6379
```
Cliente de Redis.

```bash
redis-cli PING
redis-cli INFO memory
redis-cli INFO stats
redis-cli --bigkeys
redis-cli SLOWLOG GET 10
redis-cli DBSIZE
```
Comprueba que responde, uso de memoria, aciertos/fallos de caché, claves más grandes, comandos lentos y nº de claves.

```bash
redis-cli --scan --pattern 'session:*' | head
redis-cli TTL <clave>
```
Busca claves por patrón (nunca `KEYS *` en producción) y consulta cuánto les queda de vida.

### RabbitMQ
```bash
rabbitmqctl status
rabbitmqctl cluster_status
rabbitmq-diagnostics check_running
```
Estado del nodo y del clúster.

```bash
rabbitmqctl list_queues name messages consumers messages_unacknowledged
```
Mensajes pendientes y consumidores por cola. Una cola creciendo con `consumers 0` (p. ej. `orders.created`) indica que el
microservicio consumidor está caído.

```bash
rabbitmqctl list_exchanges
rabbitmqctl list_bindings
rabbitmqctl list_connections
rabbitmqctl list_users
rabbitmqctl list_permissions
```
Exchanges, enlaces, conexiones, usuarios y permisos.

```bash
rabbitmqadmin get queue=orders.dlq count=5
rabbitmqadmin purge queue name=orders.dlq
```
Inspecciona mensajes de la cola de mensajes muertos (DLQ) y la vacía cuando ya se han analizado.

```bash
rabbitmq-plugins list
rabbitmq-queues check_if_node_is_quorum_critical
```
Plugins activos y comprobación de que parar el nodo no deja sin quórum a las colas.

### Servicios gestionados
```bash
gcloud sql instances list
gcloud sql instances describe sql-tienda-prod
gcloud sql backups list --instance=sql-tienda-prod
gcloud sql instances failover sql-tienda-prod
```
Lista y detalle de Cloud SQL, sus backups y conmutación manual a la réplica en alta disponibilidad.

```bash
az postgres flexible-server list -o table
az redis list -o table
```
Lista bases de datos y Redis gestionados en Azure.

---

## 13. Observabilidad: logs, métricas, trazas y alertas

### Logs
```bash
kubectl logs <pod> -n backend
kubectl logs <pod> -n backend -c php-fpm
kubectl logs <pod> -n backend --previous
```
Logs de un pod, de un contenedor concreto y del contenedor **anterior** (imprescindible en `CrashLoopBackOff`: el
contenedor actual acaba de arrancar y no tiene el error).

```bash
kubectl logs -f deploy/go-orders -n microservices --since=10m
kubectl logs -l app=php-api -n backend --tail=100
```
Sigue en directo los logs de un Deployment o de todos los pods con una etiqueta.

```bash
stern go- -n microservices --since 5m
```
Sigue los logs de varios pods a la vez, coloreados por pod.

```bash
logcli query '{namespace="backend"} |= "ERROR"' --since=1h
logcli query 'sum by (app) (count_over_time({namespace="microservices"} |= "panic" [5m]))'
```
Consulta Loki desde el terminal con LogQL: errores de la última hora o recuento de `panic` por aplicación.

### Métricas
```bash
kubectl port-forward svc/prometheus 9090 -n monitoring
kubectl port-forward svc/grafana 3000:80 -n monitoring
```
Abre Prometheus y Grafana en el navegador local.

```promql
sum by (namespace) (rate(container_cpu_usage_seconds_total[5m]))
sum by (pod) (container_memory_working_set_bytes{namespace="backend"})
increase(kube_pod_container_status_restarts_total[1h]) > 0
sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[5m])))
kube_deployment_spec_replicas != kube_deployment_status_replicas_available
```
Consultas PromQL típicas: CPU por namespace, memoria por pod, pods que se reinician, tasa de errores 5xx, latencia p95
y Deployments con réplicas no disponibles.

```bash
promtool check rules alerts.yaml
promtool check config prometheus.yml
promtool query instant http://localhost:9090 'up == 0'
```
Valida reglas y configuración de Prometheus antes de desplegarlas, y lanza una consulta desde el terminal.

### Alertas
```bash
amtool alert query
amtool silence add alertname=PodCrashLooping namespace=backend --duration=1h --comment="INC-001 en curso"
amtool silence query
amtool silence expire <id>
```
Lista alertas activas en Alertmanager, silencia una durante una intervención (con comentario), y quita el silencio.

### Grafana
```bash
grafana-cli plugins ls
grafana-cli plugins install grafana-piechart-panel
curl -s -H "Authorization: Bearer $GRAFANA_TOKEN" http://localhost:3000/api/datasources | jq
curl -s -H "Authorization: Bearer $GRAFANA_TOKEN" "http://localhost:3000/api/search?query=Kubernetes" | jq
```
Gestiona plugins y consulta por API las fuentes de datos (Prometheus, Loki, Tempo) y los dashboards.

### Azure Monitor y Cloud Monitoring
```bash
az monitor metrics list --resource <id-aks> --metric node_cpu_usage_percentage
az monitor log-analytics query -w <workspace-id> --analytics-query "KubePodInventory | where PodStatus != 'Running' | take 20"
az monitor metrics alert list -g rg-tienda-prod -o table
az monitor activity-log list -g rg-tienda-prod --offset 1h
```
Métricas de un recurso, consulta KQL de logs, alertas configuradas y registro de actividad (quién cambió qué en la última
hora).

```bash
gcloud logging read 'resource.type="k8s_container" AND severity>=ERROR' --limit=20 --freshness=1h
gcloud monitoring policies list
```
Logs de error de GKE en Cloud Logging y políticas de alerta de Cloud Monitoring.

---

## 14. Diagnóstico de incidencias (del clúster al código)

Secuencia típica ante «la web va mal»:

```bash
kubectl get pods -A | grep -v Running
```
1. ¿Hay pods caídos, reiniciándose o pendientes?

```bash
kubectl describe pod <pod> -n <ns>
```
2. Mira **Last State** y **Events**. Pistas habituales:

| Síntoma | Causa probable | Siguiente paso |
|---|---|---|
| `CrashLoopBackOff` | La app falla al arrancar | `kubectl logs --previous` |
| `OOMKilled` | Supera el límite de memoria | `kubectl top pod`, subir `limits` o arreglar la fuga |
| `ImagePullBackOff` / `ErrImagePull` | Etiqueta inexistente o sin credenciales | `az acr repository show-tags`, revisar `imagePullSecrets` |
| `Pending` + `FailedScheduling` | Sin recursos, taints o PVC sin enlazar | `kubectl describe node`, `kubectl get pvc` |
| `Readiness probe failed` | La app no responde en la sonda | `kubectl exec` + `curl` al endpoint de salud |
| `CreateContainerConfigError` | Falta un Secret/ConfigMap o una clave | `kubectl get secret,cm -n <ns>` |

```bash
kubectl logs <pod> -n <ns> --previous
```
3. Lee el error de la aplicación.

```bash
kubectl rollout history deploy/<app> -n <ns>
git log --oneline -5 -- overlays/aks-prod
```
4. ¿Coincide con un despliegue reciente? Si es así, `kubectl rollout undo` primero y se investiga después.

```bash
kubectl exec -it <pod> -n backend -- sh
kubectl exec <pod> -n backend -- env | grep DB_
kubectl exec <pod> -n backend -- curl -s localhost:8080/health
```
5. Entra en el contenedor y comprueba variables, conectividad y endpoints desde dentro.

```bash
kubectl debug -it <pod> -n backend --image=busybox --target=php-fpm
kubectl debug node/<nodo> -it --image=ubuntu
```
6. Si la imagen no tiene shell (distroless), adjunta un contenedor efímero de depuración; o depura el propio nodo.

```bash
kubectl port-forward pod/<pod> 8080:8080 -n microservices
curl -v localhost:8080/metrics
```
7. Accede directamente al pod saltándote Service e Ingress para aislar dónde está el fallo.

```bash
kubectl get networkpolicy -n <ns>
kubectl auth can-i list secrets -n data --as=system:serviceaccount:backend:default
```
8. Descarta políticas de red y permisos.

```bash
kubectl cp backend/<pod>:/var/log/app.log ./app.log
```
9. Copia ficheros del pod a tu máquina para analizarlos.

Tras resolver: documenta la causa raíz (RCA), la acción correctora y la preventiva (alerta nueva, test, límite...).

---

## 15. Linux en nodos y máquinas

```bash
ssh azureuser@<ip-nodo>
gcloud compute ssh <nodo> --zone europe-west1-b
```
Conexión a una máquina o nodo.

```bash
uptime
free -h
df -h
du -sh /var/lib/* | sort -h | tail
```
Carga, memoria libre, espacio en disco y qué directorios ocupan más. `DiskPressure` en un nodo suele empezar aquí.

```bash
top
htop
ps aux --sort=-%mem | head
vmstat 1 5
iostat -x 1 3
```
Procesos que más CPU/memoria consumen, y actividad de memoria y disco segundo a segundo.

```bash
systemctl status kubelet
systemctl restart containerd
journalctl -u kubelet --since "30 min ago" -f
```
Estado y reinicio de servicios del nodo y sus logs del sistema.

```bash
dmesg -T | tail -50
dmesg -T | grep -i -E "oom|killed"
```
Mensajes del kernel: aquí se ve el OOM killer actuando a nivel de nodo.

```bash
kill -15 <pid>
kill -9 <pid>
pkill -f <patrón>
```
Termina un proceso (primero de forma ordenada con 15; 9 sólo si no responde).

```bash
tail -f /var/log/syslog
less +F /var/log/messages
```
Sigue un log del sistema en directo.

```bash
lsblk
mount | grep /var/lib
```
Discos, particiones y puntos de montaje.

```bash
tar czf logs-$(date +%F).tar.gz /var/log/app
rsync -avz ./dist/ user@host:/srv/app/
scp fichero user@host:/tmp/
```
Empaquetar, sincronizar y copiar ficheros entre máquinas.

```bash
crontab -l
crontab -e
```
Lista y edita tareas programadas.

```bash
watch -n 5 'kubectl get pods -n backend'
tmux new -s incidente
```
Repite un comando cada 5 s para observar cambios; `tmux` mantiene la sesión viva si se corta la conexión.

```bash
sudo apt update && sudo apt upgrade
sudo dnf update
```
Actualiza paquetes (Debian/Ubuntu o RHEL/Fedora).

---

## 16. Red y conectividad

```bash
curl -I https://www.tienda.io
curl -sv https://api.tienda.io/health
curl -s -o /dev/null -w "%{http_code} %{time_total}\n" https://www.tienda.io
```
Cabeceras de respuesta, detalle de la conexión TLS y código de estado con tiempo total.

```bash
dig www.tienda.io +short
nslookup php-api.backend.svc.cluster.local
```
Resolución DNS externa e interna del clúster (formato `<servicio>.<namespace>.svc.cluster.local`).

```bash
ping -c 3 <host>
traceroute <host>
mtr <host>
```
Alcance y ruta de red hasta un destino.

```bash
nc -zv mysql.data 3306
telnet rabbitmq.data 5672
```
Comprueba si un puerto está abierto (típico desde un pod: «¿llego a la base de datos?»).

```bash
ss -tulpn
lsof -i :8080
```
Qué procesos escuchan en qué puertos.

```bash
ip a
ip route
```
Interfaces, IPs y tabla de rutas.

```bash
openssl s_client -connect www.tienda.io:443 -servername www.tienda.io </dev/null | openssl x509 -noout -dates
```
Fechas de validez del certificado TLS: evita caducidades sorpresa.

```bash
tcpdump -i any port 5672 -nn
```
Captura de tráfico de red para depurar problemas finos de conectividad.

```bash
kubectl get ingress -A
kubectl describe ingress webapp -n web
kubectl get svc -n ingress-nginx
```
Revisa reglas de Ingress, sus backends y la IP pública del controlador.

```bash
az network nsg rule list -g rg-tienda-prod --nsg-name nsg-aks -o table
gcloud compute firewall-rules list
```
Reglas de firewall en Azure y GCP.

---

## 17. Seguridad, secretos y permisos

```bash
az keyvault secret set --vault-name kv-tienda-prod -n mysql-root-password --value '<pwd>'
az keyvault secret show --vault-name kv-tienda-prod -n mysql-root-password --query value -o tsv
az keyvault secret list --vault-name kv-tienda-prod -o table
```
Crea, lee y lista secretos en Key Vault. Crear una nueva versión de un secreto es la base de la rotación.

```bash
gcloud secrets create mongo-uri --replication-policy=automatic
echo -n '<valor>' | gcloud secrets versions add mongo-uri --data-file=-
gcloud secrets versions access latest --secret=mongo-uri
```
Lo mismo en Secret Manager de GCP.

```bash
kubectl get secret mysql-credentials -n data -o jsonpath='{.data.root-password}' | base64 -d
```
Lee el valor de un Secret de Kubernetes (están en base64, no cifrados: cuidado con quién tiene acceso).

```bash
kubectl auth can-i --list -n backend
kubectl auth can-i delete pods -n data --as=ana
kubectl get rolebinding,clusterrolebinding -A | grep <usuario>
```
Qué puedes hacer tú o otro usuario, y qué permisos tiene asignados.

```bash
kubectl create role pod-reader --verb=get,list,watch --resource=pods -n backend
kubectl create rolebinding dev-pod-reader --role=pod-reader --user=ana -n backend
```
Crea un rol de sólo lectura y lo asigna (RBAC con mínimo privilegio).

```bash
az role assignment create --assignee <id> --role "Azure Kubernetes Service Cluster User Role" --scope <id-aks>
az role assignment list -g rg-tienda-prod -o table
gcloud projects add-iam-policy-binding tienda-prod --member=user:<email> --role=roles/container.viewer
gcloud projects get-iam-policy tienda-prod
```
Asigna y revisa permisos en la nube.

```bash
az lock create -g rg-tienda-prod -n no-delete --lock-type CanNotDelete
az lock list -g rg-tienda-prod -o table
```
Impide que alguien borre por error los recursos de producción.

```bash
ssh-keygen -t ed25519 -C "<usuario>"
sha256sum fichero
gpg --verify fichero.sig fichero
```
Genera claves SSH y verifica la integridad o la firma de un fichero descargado.

```bash
trivy image registry.tienda.io/php-api:1.8.2
```
Escanea vulnerabilidades de una imagen antes de desplegarla (si la herramienta está disponible).

---

## 18. Mantenimiento: actualizaciones, backups y costes

### Actualizar Kubernetes
```bash
az aks get-upgrades -g rg-tienda-prod -n aks-prod -o table
az aks upgrade -g rg-tienda-prod -n aks-prod --kubernetes-version <versión>
az aks nodepool upgrade -g rg-tienda-prod --cluster-name aks-prod -n nodepool1 --kubernetes-version <versión>
```
Versiones disponibles y actualización del plano de control y de los nodos de AKS. Se hace primero en dev, luego pre y
por último prod.

```bash
gcloud container get-server-config --region europe-west1
gcloud container clusters upgrade gke-prod --region europe-west1 --master --cluster-version <versión>
gcloud container clusters upgrade gke-prod --region europe-west1 --node-pool default-pool
```
Lo mismo en GKE.

```bash
kubectl version
kubectl get nodes -o custom-columns=NAME:.metadata.name,VERSION:.status.nodeInfo.kubeletVersion
```
Versiones del cliente, del servidor y de cada nodo.

### Escalar la infraestructura
```bash
az aks scale -g rg-tienda-prod -n aks-prod --node-count 5
az aks update -g rg-tienda-prod -n aks-prod --enable-cluster-autoscaler --min-count 3 --max-count 8
gcloud container clusters resize gke-prod --region europe-west1 --node-pool default-pool --num-nodes 4
```
Cambia el número de nodos o activa el autoescalado del clúster.

```bash
az aks stop -g rg-tienda-dev -n aks-dev
az aks start -g rg-tienda-dev -n aks-dev
```
Apaga y enciende un clúster de desarrollo fuera de horario para ahorrar costes.

### Backups
```bash
kubectl get cronjob -A
kubectl get jobs -n data --sort-by=.metadata.creationTimestamp
kubectl logs job/<último-backup> -n data
```
Comprueba que los backups programados se ejecutan y terminan bien. Un backup que no se ha probado a restaurar no cuenta.

```bash
gcloud sql backups create --instance=sql-tienda-prod
az postgres flexible-server backup list -g rg-tienda-prod -n pg-tienda-prod -o table
```
Backups bajo demanda y listado de backups de bases de datos gestionadas.

### Costes y gobierno
```bash
az consumption budget list -o table
az resource list -g rg-tienda-dev -o table
az resource tag --tags env=dev owner=plataforma --ids <id>
az policy assignment list -o table
```
Presupuestos, inventario de recursos, etiquetado y directivas (Azure Policy) aplicadas.

```bash
gcloud billing accounts list
gcloud compute instances list
gcloud asset search-all-resources --scope=projects/tienda-dev
```
Cuentas de facturación e inventario de recursos en GCP.

```bash
kubectl get pods -A -o custom-columns=NS:.metadata.namespace,POD:.metadata.name,CPU_REQ:.spec.containers[*].resources.requests.cpu,MEM_REQ:.spec.containers[*].resources.requests.memory
```
Lista lo que pide cada pod: base para ajustar requests y no pagar nodos de más.

### Limpieza
```bash
kubectl delete pod -A --field-selector=status.phase==Succeeded
kubectl get rs -A | awk '$3==0'
docker image prune -a --filter "until=720h"
```
Elimina pods terminados, localiza ReplicaSets vacíos antiguos y limpia imágenes de más de 30 días.

---

## 19. Utilidades de texto y JSON/YAML

```bash
kubectl get pods -A -o json | jq -r '.items[] | select(.status.phase!="Running") | .metadata.name'
az aks list -o json | jq -r '.[] | "\(.name) \(.kubernetesVersion)"'
```
`jq` filtra y transforma JSON: imprescindible para sacar datos de `kubectl`, `az` y `gcloud`.

```bash
yq '.spec.replicas' deployment.yaml
yq -i '.spec.replicas = 3' deployment.yaml
```
`yq` hace lo mismo con YAML, incluso editando en sitio.

```bash
az aks list --query "[].{nombre:name, version:kubernetesVersion}" -o table
gcloud container clusters list --format="table(name,location,currentMasterVersion)"
```
Filtros nativos de los CLI de la nube (JMESPath en `az`, `--format` en `gcloud`).

```bash
grep -rn "DB_HOST" overlays/
grep -E "ERROR|FATAL" app.log | wc -l
awk '{print $1}' access.log | sort | uniq -c | sort -nr | head
sed -i 's/1.8.1/1.8.2/' overlays/aks-prod/kustomization.yaml
cut -d',' -f2 datos.csv | sort -u
xargs -I{} kubectl delete pod {} -n backend < pods.txt
```
Búsqueda de texto, recuento de errores, IPs con más peticiones, sustituciones rápidas, extracción de columnas y
ejecución de un comando por cada línea.

```bash
echo -n 'texto' | base64
echo 'dGV4dG8=' | base64 -d
```
Codifica y decodifica base64 (formato de los Secrets de Kubernetes).

```bash
history | grep kubectl
alias k=kubectl
export KUBE_EDITOR=nano
```
Recupera comandos anteriores, crea atajos y configura el editor de `kubectl edit`.

---

## 20. Rutina diaria (checklist)

**Al empezar el día**
```bash
az account show -o table && gcloud config list
kubectl config get-contexts
for c in aks-prod gke-prod; do echo "== $c"; kubectl --context $c get nodes; kubectl --context $c get pods -A | grep -v -E "Running|Completed"; done
amtool alert query
kubectl get events -A --field-selector type=Warning --sort-by=.lastTimestamp | tail -20
```
Comprueba credenciales, nodos y pods con problemas en producción, alertas abiertas y avisos recientes.

**Revisión de servicios críticos**
```bash
kubectl top nodes
kubectl get hpa -A
rabbitmqctl list_queues name messages consumers
kubectl get cronjob -n data
```
Capacidad, autoescalado, colas acumulando mensajes y estado de los backups.

**Antes de desplegar**
```bash
cd ~/repos/platform-k8s && git pull --rebase
kustomize build overlays/aks-pre | kubectl --context aks-pre diff -f -
kubectl --context aks-pre apply -k overlays/aks-pre
kubectl --context aks-pre rollout status deploy/<app> -n <ns>
```
Cambio pequeño, revisado, probado en pre y con el despliegue vigilado hasta el final.

**Tras desplegar**
```bash
kubectl get pods -n <ns> -l app=<app>
kubectl logs -l app=<app> -n <ns> --since=5m | grep -i error
curl -s -o /dev/null -w "%{http_code}\n" https://www.tienda.io/health
```
Pods sanos, sin errores nuevos en logs y el servicio respondiendo. Revisa también el dashboard de Grafana (errores 5xx y
latencia p95).

**Al cerrar**
- Cualquier cambio hecho a mano (`kubectl edit`, `scale`, `set image`) debe quedar también en git, o se perderá.
- Silencios de alertas expirados o justificados (`amtool silence query`).
- Incidencias documentadas (causa raíz, acción correctora y preventiva).
- Clústeres de dev parados si no se usan (`az aks stop`).

---

## 21. Comandos propios del simulador

En el área **Comandos** de la plataforma (`/terminal`) existen además estos comandos de práctica:

```bash
help
help kubectl
cat ~/README.txt
```
Ayuda general, ayuda por área o por comando, y descripción del entorno y los repos.

```bash
incident list
incident start INC-001
incident hint
incident check
incident resolve --rca "OOMKilled por límite de memoria bajo en php-api"
```
Incidentes de producción simulados: se inician, se piden pistas, se comprueba la solución y se cierran con el análisis de
causa raíz.

```bash
tasks
tasks check
```
Tareas prácticas con validación automática.

```bash
quiz kubernetes -n 10
quiz stats
progress
```
Preguntas tipo entrevista, estadísticas y progreso global (incidentes, tareas y cobertura de comandos).

```bash
reset-world --yes
```
Restaura tu mundo inicial (mantiene el progreso).

> Algunos comandos de esta chuleta son de la vida real y no están en el simulador (por ejemplo `trivy`, `act` o parte de
> `az pipelines`). Para saber qué admite el simulador, usa `help <comando>` dentro del terminal; las guías
> `guia06-cli-crear-entorno.md` y `guia07-cli-editar-entorno.md` contienen comandos ya probados en él.
