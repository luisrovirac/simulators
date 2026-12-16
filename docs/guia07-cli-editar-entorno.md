# Guía 7 · Línea de comandos: editar el entorno paso a paso

Esta guía parte de lo creado en la [Guía 6](guia06-cli-crear-entorno.md) y lo modifica solo con comandos: escalar,
actualizar versiones, desplegar imágenes nuevas, cambiar configuración, rotar secretos, deshacer cambios y llevarlo
todo a git para que el CI lo despliegue. Son las operaciones de los Pasos 4 y 5 de la guía DevOps de la Guía 1.

## Qué vas a conseguir

- **Parte A (Azure)**: parar y arrancar la VM, rotar un secreto, ampliar la red, mover un recurso entre grupos,
  comprobar cómo actúan los bloqueos y borrar el grupo `rg-tienda-cli`.
- **Parte B (Google Cloud)**: escalar y actualizar el clúster GKE y sus aplicaciones, cambiar Cloud SQL, Redis, Pub/Sub,
  firewall, CI y alertas, rotar un secreto y borrar el proyecto `tienda-plataforma-cli`.
- **Parte C (terminal DevOps/SRE)**: cambiar Deployments a mano y con Kustomize, deshacer cambios, hacer un cambio
  GitOps en una rama, escalar y actualizar AKS y GKE, deshacer un release de Helm y limpiar.

## Requisitos

| Parte | Qué debe estar hecho antes | Cómo comprobarlo |
| :--- | :--- | :--- |
| A | Guía 6, Parte A completa (pasos A2 a A7) | En el Cloud Shell de Azure: `az resource list -g rg-tienda-cli -o table` muestra `sttiendacli01` y `vm-tienda-jump`, y `az lock list` muestra `no-borrar-cli` |
| A (paso A4) | Guía 2, Paso 1 (grupo `rg-tienda-dev`) | `az group list -o table` muestra `rg-tienda-dev` |
| B | Guía 6, Parte B completa | En el Cloud Shell de Google Cloud: `gcloud config set project tienda-plataforma-cli` responde `Updated property [core/project].` |
| C | Guía 6, Parte C, pasos C2, C3 y C4 | En el terminal de Comandos: `kubectl config use-context aks-dev` y luego `kubectl -n tienda-lab get deploy` muestra `hola` y `api` |

Las terminales y cómo abrirlas son las mismas que en la Guía 6 (sección "Las tres terminales"). Recuerda: en los Cloud
Shell de Azure y de Google Cloud se ejecuta **una línea cada vez**; en el terminal de Comandos puedes pegar bloques.

> **Método para cada cambio**: 1) mira el estado actual (`show`, `describe`, `get`, `diff`); 2) cambia una sola cosa;
> 3) verifica; 4) si algo va mal, deshaz (`rollout undo`, versión anterior del secreto, `git revert`).

---

## Parte A · Azure con el Cloud Shell del portal

Abre el Cloud Shell: menú lateral → **Azure** → icono **Cloud Shell** de la barra superior.

### Paso A1: Cambiar el estado de una VM

```bash
az vm show -n vm-tienda-jump
az vm stop -n vm-tienda-jump
az vm start -n vm-tienda-jump
az vm restart -n vm-tienda-jump
az vm list -o table
```

- `az vm show -n vm-tienda-jump`: muestra la VM en JSON; fíjate en el campo `"status"`.
- `az vm stop`: detiene la VM. En Azure real, para dejar de pagar el cómputo hay que *desasignarla*
  (`az vm deallocate`); el simulador solo tiene `stop` y lo muestra como `Stopped`.
- `az vm start`: la arranca. `az vm restart`: la reinicia.
- `az vm list -o table`: confirma el estado final.

✅ **Qué debes ver**: `"status": "Running"` en el `show`; después `VM 'vm-tienda-jump' -> Stopped`,
`VM 'vm-tienda-jump' -> Running` y otra vez `VM 'vm-tienda-jump' -> Running`; en la tabla, `PowerState` `Running`.
En el portal, el **Registro de actividad** muestra *Stop virtual machine*, *Start virtual machine* y *Restart virtual
machine*.

El bloqueo `no-borrar-cli` (tipo `CanNotDelete`) no impide estas operaciones: solo impide borrar.

### Paso A2: Rotar un secreto

```bash
az keyvault secret show --vault-name kv-tienda-dev -n grafana-admin
az keyvault secret set --vault-name kv-tienda-dev -n grafana-admin --value "Nuevo-456"
az keyvault secret show --vault-name kv-tienda-dev -n grafana-admin
```

- `secret show`: muestra el nombre, el valor y la versión actuales del secreto.
- `secret set` sobre un nombre que ya existe: guarda el valor nuevo como **versión nueva**.
- El segundo `show` confirma el cambio.

✅ **Qué debes ver**: el primer `show` devuelve `"value": "Cambiar-123"` y una `"version"` de 6 caracteres
(la que se generó en la Guía 6). El `set` devuelve un `"id"` que termina en `/grafana-admin/<versión nueva>`. El segundo
`show` devuelve `"value": "Nuevo-456"` y esa versión nueva.

❌ **Si falla** con `ResourceNotFound`: no hiciste el paso A6 de la Guía 6 (el secreto no existe) o el Key Vault no se
llama `kv-tienda-dev`.

### Paso A3: Ampliar la red

```bash
az network vnet subnet create --vnet-name vnet-tienda-dev -n snet-batch --address-prefixes 10.20.21.0/24
az network nsg rule create --nsg-name nsg-tienda-web -n Deny-RDP-Internet --priority 210 --destination-port-ranges 3389 --access Deny --source-address-prefixes Internet
az network nsg rule list --nsg-name nsg-tienda-web -o table
```

- `subnet create … snet-batch`: nueva subred `10.20.21.0/24` en `vnet-tienda-dev` (no se solapa con `snet-jump`,
  `10.20.20.0/24`).
- `nsg rule create … Deny-RDP-Internet`: regla de entrada que **deniega** (`--access Deny`) el puerto 3389 (escritorio
  remoto de Windows, RDP) desde Internet (`--source-address-prefixes Internet`), con prioridad 210.
- `nsg rule list`: lista las reglas ordenadas por prioridad: la de número más bajo se evalúa primero.

✅ **Qué debes ver**: `Subnet 'snet-batch' (10.20.21.0/24) created in 'vnet-tienda-dev'.`,
`Rule 'Deny-RDP-Internet' created in 'nsg-tienda-web'.` y la tabla `Priority  Name  Direction  Access  Port  Source`
con 4 reglas en este orden: `100 Allow-HTTPS`, `150 Allow-SSH-Jump`, `200 Deny-SSH-Internet`,
`210 Deny-RDP-Internet  Inbound  Deny  3389  Internet`.

❌ **Si falla** con `Prioridad 210 duplicada` o `Nombre duplicado`: ya la creaste antes; continúa.

### Paso A4: Mover un recurso a otro grupo

Vas a mover `vm-tienda-jump` de `rg-tienda-cli` a `rg-tienda-dev` (el grupo de la Guía 2).

**Este primer intento falla a propósito**: mover un recurso cuenta como borrarlo del grupo de origen, y
`rg-tienda-cli` tiene el bloqueo `no-borrar-cli` (`CanNotDelete`) de la Guía 6.

```bash
az resource move -n vm-tienda-jump --destination-group rg-tienda-dev
```

- `az resource move`: mueve el recurso `-n` al grupo `--destination-group`.

❌ **Error esperado**:
`ScopeLocked: lock «no-borrar-cli» (CanNotDelete) on «rg-tienda-cli» prevents this operation. Remove the lock first.`

Quita el bloqueo y repite:

```bash
az lock delete -n no-borrar-cli -g rg-tienda-cli
az resource move -n vm-tienda-jump --destination-group rg-tienda-dev
az resource list -g rg-tienda-dev -o table
```

- `az lock delete`: borra el bloqueo `no-borrar-cli`.
- `az resource move`: ahora sí mueve la VM.
- `az resource list -g rg-tienda-dev -o table`: lista los recursos del grupo de destino.

✅ **Qué debes ver**: `Deleted lock 'no-borrar-cli'.`, `Moved 'vm-tienda-jump' to resource group 'rg-tienda-dev'.` y,
en la tabla, la fila `vm-tienda-jump  Microsoft.Compute/virtualMachines  rg-tienda-dev  westeurope  Running` junto a
los recursos de la Guía 2.

❌ **Otros errores posibles**

- `ResourceNotFound`: `rg-tienda-dev` no existe (Guía 2, Paso 1).
- `ScopeLocked: lock «…» (ReadOnly) on «rg-tienda-dev» …`: el grupo de destino tiene un bloqueo `ReadOnly`, que
  impide añadir recursos. (Un bloqueo `CanNotDelete` en el destino, como `no-borrar-dev` de la Guía 4, **no** impide el
  movimiento.)
- `RequestDisallowedByPolicy: …`: una directiva *Deny* del grupo de destino rechaza la VM (por ejemplo, por su región).
  Revisa `az policy assignment list -o table`.

### Paso A5: Cambiar la protección a "solo lectura"

```bash
az lock create -n solo-lectura-cli -g rg-tienda-cli --lock-type ReadOnly
az lock list
```

- `az lock create … --lock-type ReadOnly`: con `ReadOnly` nadie puede modificar ni borrar los recursos del grupo, ni
  siquiera un administrador global.
- `az lock list`: confirma el bloqueo.

✅ **Qué debes ver**: un JSON con `"name": "solo-lectura-cli"` y `"level": "ReadOnly"`; en la tabla,
`solo-lectura-cli  ReadOnly  rg-tienda-cli` (y ya no aparece `no-borrar-cli`).

**Este comando falla a propósito**: intenta crear un contenedor en la cuenta de almacenamiento, que está en el grupo
bloqueado.

```bash
az storage container create --account-name sttiendacli01 -n prueba --public-access off
```

❌ **Error esperado**:
`ScopeLocked: lock «solo-lectura-cli» (ReadOnly) on «rg-tienda-cli» prevents this operation. Remove the lock first.`

### Paso A6: Limpieza

```bash
az lock delete -n solo-lectura-cli -g rg-tienda-cli
az group delete -n rg-tienda-cli -y
az group list -o table
```

- `az lock delete`: quita el bloqueo `ReadOnly` (con él puesto, el grupo no se puede borrar).
- `az group delete -n rg-tienda-cli -y`: borra el grupo y lo que contiene (la cuenta `sttiendacli01`). `-y` confirma
  sin preguntar.
- `az group list -o table`: comprueba que ya no está.

✅ **Qué debes ver**: `Deleted lock 'solo-lectura-cli'.`, `Deleted resource group 'rg-tienda-cli'.` y una tabla sin
`rg-tienda-cli`.

La VM `vm-tienda-jump` sigue en `rg-tienda-dev` porque la moviste en A4. Para borrarla:

```bash
az resource delete -n vm-tienda-jump -g rg-tienda-dev -y
```

✅ `Deleted resource 'vm-tienda-jump'.`

❌ **Si falla** con `ScopeLocked: lock «no-borrar-dev» (CanNotDelete) on «rg-tienda-dev» …`: es el bloqueo de la
Guía 4 haciendo su trabajo. Déjala ahí, o quita ese bloqueo, borra la VM y vuelve a crear el bloqueo desde el portal.

> El resto de cambios de Azure (tamaño de AKS, SKUs, propiedades de bases de datos) se hacen en el portal (Guía 4) o,
> para los clústeres AKS de "Tienda", desde el terminal DevOps/SRE (Parte C).

---

## Parte B · Google Cloud con el Cloud Shell de la consola

Abre el Cloud Shell (menú lateral → **Google Cloud** → **Activar Cloud Shell**) y selecciona el proyecto de la Guía 6:

```bash
gcloud config set project tienda-plataforma-cli
```

✅ `Updated property [core/project].` y el indicador termina en `(tienda-plataforma-cli)$`. Si sale
`WARNING: You do not appear to have access to project…`, haz antes la Parte B de la Guía 6.

En este Cloud Shell, todos los productos aceptan `update NOMBRE --marca=valor` con las mismas marcas que `create`. Los
campos **inmutables** (modo y ubicación del clúster, versión del motor de base de datos, red, nivel de Memorystore…)
devuelven un error si intentas cambiarlos.

### Paso B1: Escalar y actualizar el clúster GKE

```bash
gcloud container clusters describe gke-tienda-dev --region=europe-west1
gcloud container clusters resize gke-tienda-dev --region=europe-west1 --num-nodes=4
gcloud container clusters update gke-tienda-dev --region=europe-west1 --cluster-version=1.33.2-gke.100 --release-channel=stable
gcloud container clusters update gke-tienda-dev --region=europe-west1 --labels=proyecto=tienda,entorno=dev,owner=sre
gcloud container clusters list
```

- `describe`: estado actual (anota `version: 1.32.6-gke.200` y `numNodes: 3`).
- `resize … --num-nodes=4`: pasa a 4 nodos.
- `update … --cluster-version=1.33.2-gke.100 --release-channel=stable`: actualiza la versión de Kubernetes y cambia al
  canal `stable` (actualizaciones automáticas más conservadoras).
- `update … --labels=…`: sustituye las etiquetas por las tres indicadas (añade `owner=sre`).
- `list`: comprueba el resultado.

✅ **Qué debes ver**: cada `resize`/`update` imprime `Updated [https://…/clusters/gke-tienda-dev].` y la tabla muestra
`gke-tienda-dev  Standard  europe-west1  1.33.2-gke.100  4  <IP>  RUNNING`.

**Este comando falla a propósito**: el modo (Standard/Autopilot) no se puede cambiar después de crear el clúster.

```bash
gcloud container clusters update gke-tienda-dev --mode=Autopilot
```

❌ **Error esperado**: `ERROR: (gcloud.container.clusters.update) "Modo" no se puede cambiar después de la creación`.

### Paso B2: Escalar una aplicación

```bash
gcloud container clusters get-credentials gke-tienda-dev --region=europe-west1
kubectl scale deployment go-orders --replicas=4 -n microservices
kubectl get deployments -n microservices
kubectl get pods -n microservices
```

- `get-credentials`: conecta `kubectl` al clúster (necesario cada vez que abres el Cloud Shell).
- `kubectl scale … --replicas=4`: pasa `go-orders` de 2 a 4 pods.
- `get deployments` / `get pods`: comprueban el cambio.

✅ **Qué debes ver**: `deployment.apps/go-orders scaled`, `go-orders  Deployment  4/4  4  4` y 4 pods `go-orders-…`
en `Running`.

### Paso B3: Cloud SQL

```bash
gcloud sql instances describe sql-tienda-dev
gcloud sql instances update sql-tienda-dev --tier=db-custom-4-16384 --storage-size=50
gcloud sql instances update sql-tienda-dev --availability-type=REGIONAL
gcloud sql instances failover sql-tienda-dev
gcloud sql instances list
gcloud sql users update app --instance=sql-tienda-dev --password=Nuevo-456
```

- `describe`: estado actual (`tier: db-custom-2-8192`, `storageSize: 10`, `availabilityType: ZONAL`).
- `update --tier=db-custom-4-16384 --storage-size=50`: sube a 4 vCPU / 16 GB y a 50 GB de disco.
- `update --availability-type=REGIONAL`: alta disponibilidad (una réplica en espera en otra zona).
- `failover`: fuerza el cambio a la réplica en espera (para probar la alta disponibilidad).
- `list`: estado.
- `sql users update app --password=…`: cambia la contraseña del usuario `app`.

✅ **Qué debes ver**: `Updated […/instances/sql-tienda-dev].` (dos veces), `Failover [sql-tienda-dev]...done.`, y en la
tabla `sql-tienda-dev  MYSQL_8_0  europe-west1  REGIONAL  db-custom-4-16384  …  MAINTENANCE` (durante unos segundos
tras el failover; después vuelve a `RUNNABLE`). Por último, `Updated […/users/app].`

❌ **Si falla** el `failover` con `La acción "failover" no es válida para el estado …`: la instancia todavía está en
`MAINTENANCE` o `PENDING_CREATE`; espera unos segundos y repite.

**Este comando falla a propósito**: la versión del motor es inmutable (en la realidad se migra con una réplica o un
*dump*).

```bash
gcloud sql instances update sql-tienda-dev --database-version=POSTGRES_16
```

❌ **Error esperado**: `ERROR: (gcloud.sql.instances.update) "Versión de la base de datos" no se puede cambiar después
de la creación`.

### Paso B4: Memorystore y Pub/Sub

```bash
gcloud redis instances update redis-tienda-dev --size=2 --region=europe-west1
gcloud redis instances list --region=europe-west1
gcloud pubsub subscriptions update pedidos-worker --ack-deadline=60 --message-ordering
gcloud pubsub subscriptions describe pedidos-worker
gcloud pubsub topics publish pedidos
gcloud pubsub subscriptions pull pedidos-worker
```

- `redis instances update … --size=2`: amplía Redis a 2 GB (repetir `--region` con el mismo valor es válido; cambiarlo
  daría error porque es inmutable).
- `subscriptions update … --ack-deadline=60 --message-ordering`: 60 s para confirmar cada mensaje y entrega en orden.
- `subscriptions describe`: comprueba los cambios.
- `topics publish pedidos`: publica un mensaje de prueba.
- `subscriptions pull`: intenta leer mensajes.

✅ **Qué debes ver**

- Redis: `redis-tienda-dev  BASIC  2  europe-west1  REDIS_7_2  …  READY`.
- `describe`: `ackDeadline: 60` y `messageOrdering: true`.
- `publish`: `messageIds:` con un número.
- `pull`: `Listed 0 items. (El simulador no almacena mensajes reales)`; el simulador solo cuenta los mensajes.

### Paso B5: Rotar un secreto

```bash
gcloud secrets versions add mysql-app-password --data-file=Nuevo-456
gcloud secrets versions list --secret=mysql-app-password
gcloud secrets versions disable 1 --secret=mysql-app-password
gcloud secrets versions list --secret=mysql-app-password
```

- `versions add`: añade una versión nueva con el valor `Nuevo-456` (en el simulador `--data-file` recibe el valor).
- `versions list --secret=…`: lista las versiones del secreto.
- `versions disable 1`: desactiva la versión `1` (la original, creada en la Guía 6). Las aplicaciones que leen
  `latest` ya usan la `2`.

✅ **Qué debes ver**: `Created […/versions/2].` con la fila `2  mysql-app-password  ENABLED`; la lista con `1 … ENABLED`
y `2 … ENABLED`; `Disable [1]...done.`; y la lista final con `1  mysql-app-password  DISABLED` y
`2  mysql-app-password  ENABLED`.

Para deshacer: `gcloud secrets versions enable 1 --secret=mysql-app-password`. Cuando nada use la versión antigua se
destruye con `gcloud secrets versions destroy 1 --secret=mysql-app-password` (irreversible).

### Paso B6: Firewall, CI y alertas

```bash
gcloud compute firewall-rules update vpc-tienda-deny-ssh --priority=800
gcloud compute firewall-rules update vpc-tienda-allow-internal --disabled
gcloud compute firewall-rules describe vpc-tienda-allow-internal
gcloud compute firewall-rules update vpc-tienda-allow-internal --no-disabled
gcloud compute firewall-rules list
```

- `update vpc-tienda-deny-ssh --priority=800`: sube la prioridad de la regla de denegación (900 → 800).
- `update … --disabled`: desactiva la regla sin borrarla; `describe` muestra `disabled: true`.
- `update … --no-disabled`: la vuelve a activar.
- `list`: estado final.

✅ **Qué debes ver**: `Updated […]` en cada `update`, `disabled: true` en el `describe` y, en la lista,
`vpc-tienda-deny-ssh … deny  800` y `vpc-tienda-allow-internal … allow  1000`.

```bash
gcloud builds triggers update ci-go-orders --branch-pattern='^(main|release/.*)$'
gcloud builds triggers run ci-go-orders
gcloud builds list
gcloud monitoring policies update sql-cpu-alta --threshold=85 --duration="10 min"
gcloud monitoring policies describe sql-cpu-alta
```

- `triggers update … --branch-pattern='^(main|release/.*)$'`: el CI se dispara también con ramas `release/…`.
- `triggers run`: lanza una compilación manual.
- `builds list`: lista las compilaciones.
- `policies update … --threshold=85 --duration="10 min"`: la alerta salta al 85 % durante 10 minutos.
- `policies describe`: comprueba el cambio.

✅ **Qué debes ver**: `Run [ci-go-orders]...done.` seguido de `Created [<identificador>]`; en `builds list` una fila
con `TRIGGER ci-go-orders` en estado `WORKING` (a los ~7 segundos, `SUCCESS` si repites el comando); en el `describe`,
`threshold: 85` y `duration: 10 min`.

### Paso B7: Limpieza

**Este primer borrado falla a propósito**: la instancia de Cloud SQL tiene la protección contra eliminación activada
por defecto.

```bash
gcloud sql instances delete sql-tienda-dev
```

❌ **Error esperado**: `ERROR: (gcloud.sql.instances.delete) "sql-tienda-dev" tiene habilitada la protección contra
eliminación. Deshabilítela primero.`

```bash
gcloud sql instances update sql-tienda-dev --no-deletion-protection
gcloud sql instances delete sql-tienda-dev
gcloud container clusters delete gke-tienda-dev
gcloud projects delete tienda-plataforma-cli
gcloud projects list
```

- `update --no-deletion-protection`: quita la protección.
- `sql instances delete`: borra la instancia (y su base de datos y usuarios).
- `container clusters delete`: borra el clúster (y sus cargas de trabajo).
- `projects delete`: borra el proyecto con todo lo que queda dentro.
- `projects list`: comprueba que ya no está.

✅ **Qué debes ver**: en cada borrado, la lista `- [nombre]`, `Do you want to continue (Y/n)?  Y` (se responde solo) y
`Deleted […]`; el del proyecto añade `(En el simulador la eliminación es permanente.)`. En `projects list` ya no
aparece `tienda-plataforma-cli`.

---

## Parte C · Kubernetes en AKS y GKE desde el terminal DevOps/SRE

Abre el terminal (menú lateral → **Comandos**). Esta parte usa los namespaces `tienda-lab` (en `aks-dev`) y
`tienda-workers` (en `gke-dev`) y la carpeta `~/lab` creados en la Guía 6 (pasos C2 a C4).

### Paso C1: Cambios imperativos sobre un Deployment

```bash
kubectl config use-context aks-dev
kubectl -n tienda-lab get deploy hola -o wide
kubectl -n tienda-lab scale deployment hola --replicas=4
kubectl -n tienda-lab set image deployment/hola nginx=nginx:alpine
kubectl -n tienda-lab set env deployment/hola APP_ENV=pre
kubectl -n tienda-lab set resources deployment/hola --limits=memory=256Mi,cpu=500m --requests=memory=128Mi,cpu=100m
kubectl -n tienda-lab patch deployment hola -p '{"spec":{"replicas":3}}'
kubectl -n tienda-lab label deployment hola tier=frontend
kubectl -n tienda-lab annotate deployment hola owner=sre
kubectl -n tienda-lab get deploy hola -o wide --show-labels
```

- `use-context aks-dev`: asegura el clúster correcto.
- `get deploy hola -o wide`: estado inicial (2 réplicas, imagen `nginx:1.27`).
- `scale --replicas=4`: 4 réplicas.
- `set image deployment/hola nginx=nginx:alpine`: cambia la imagen del contenedor llamado `nginx` a la variante
  `alpine` (las etiquetas de nginx disponibles en el simulador son `1.25`, `1.25-alpine`, `1.27`, `latest` y `alpine`;
  con otra, los pods nuevos quedan en `ImagePullBackOff`).
- `set env … APP_ENV=pre`: añade o cambia una variable de entorno.
- `set resources`: `--requests` es lo que el pod reserva (128 MiB de memoria, 0,1 CPU) y `--limits` el máximo que puede
  usar (256 MiB, 0,5 CPU).
- `patch -p '{"spec":{"replicas":3}}'`: cambia un campo concreto con un fragmento JSON (aquí, 3 réplicas).
- `label … tier=frontend`: añade una etiqueta (sirve para seleccionar y filtrar).
- `annotate … owner=sre`: añade una anotación (información para personas o herramientas; no sirve para seleccionar).
- `get … -o wide --show-labels`: estado final con columnas extra y etiquetas.

✅ **Qué debes ver**: al principio `hola  2/2 … nginx  nginx:1.27  app=hola`. Después, por orden:
`deployment.apps/hola scaled`, `… image updated`, `… env updated`, `… resource requirements updated`, `… patched`,
`… labeled`, `… annotated`. Al final, `hola  3/3  3  3 … nginx  nginx:alpine … app=hola,tier=frontend`.

### Paso C2: Historial, deshacer y reinicio controlado

```bash
kubectl -n tienda-lab rollout history deployment/hola
kubectl -n tienda-lab rollout undo deployment/hola
kubectl -n tienda-lab rollout restart deployment/hola
kubectl -n tienda-lab rollout status deployment/hola
kubectl -n tienda-lab rollout history deployment/hola
```

- `rollout history`: lista las revisiones del Deployment. Solo los cambios en la plantilla de los pods (imagen,
  variables, recursos) crean revisión; `scale`, `patch` de réplicas, `label` y `annotate` no.
- `rollout undo`: vuelve a la revisión anterior (deshace solo el **último** cambio: el `set resources`).
- `rollout restart`: recrea todos los pods sin cambiar nada más. Es lo que usa la Guía 1 para limpiar la OPcache de PHP
  o para que los pods lean un secreto rotado.
- `rollout status`: espera a que termine.
- `rollout history` (otra vez): muestra cómo han quedado las revisiones.

✅ **Qué debes ver**

- Primer `history`: revisiones `1 <none>`, `2 kubectl set image…`, `3 kubectl set env…`, `4 kubectl set resources…`.
- `deployment.apps/hola rolled back`, `deployment.apps/hola restarted`, `deployment "hola" successfully rolled out`.
- Segundo `history`: `1`, `2`, `4`, `5 kubectl set env…`, `6 kubectl rollout restart`. La revisión 3 desaparece porque
  el `undo` la reutiliza como revisión 5 (estado: imagen `alpine`, `APP_ENV=pre` y **sin** `resources`).

### Paso C3: Autoescalado de pods

```bash
kubectl -n tienda-lab autoscale deployment hola --min=2 --max=5 --cpu-percent=70
kubectl -n tienda-lab get hpa
```

- `autoscale`: crea un HorizontalPodAutoscaler (HPA) que mantiene entre 2 (`--min`) y 5 (`--max`) pods y añade pods
  cuando la CPU media supera el 70 % de lo reservado (`--cpu-percent`).
- `get hpa`: muestra el autoescalador.

✅ **Qué debes ver**

- Un aviso `Warning: el contenedor no tiene requests.cpu: el HPA no podrá calcular la utilización (<unknown>)`: es
  correcto, porque el `undo` del paso C2 quitó los `requests`. En un entorno real tendrías que volver a ponerlos con
  `set resources`.
- `horizontalpodautoscaler.autoscaling/hola autoscaled`.
- `hola  Deployment/hola  cpu: …%/70%  2  5  …`.

### Paso C4: Editar con Kustomize (la forma correcta)

Los cambios imperativos se pierden en el siguiente despliegue. La forma correcta es cambiar el overlay y aplicarlo.

```bash
cd ~/lab/overlays/dev
kustomize edit set image registry.tienda.io/php-api=registry.tienda.io/php-api:1.9.1
kustomize edit set replicas api=3
cat kustomization.yaml
kubectl diff -k .
kubectl apply -k .
kubectl -n tienda-lab rollout status deployment/api
kubectl -n tienda-lab get deploy api -o wide
```

- `cd ~/lab/overlays/dev`: entra en el overlay de dev (el indicador muestra la carpeta).
- `kustomize edit set image …`: añade al `kustomization.yaml` una sección `images` que cambia la etiqueta de
  `php-api` a `1.9.1` (existe: `1.9.1` aparece en `az acr repository show-tags -n tiendaregistry --repository php-api -o
  table`).
- `kustomize edit set replicas api=3`: cambia las réplicas de `api` a 3.
- `cat kustomization.yaml`: muestra cómo ha quedado el fichero.
- `kubectl diff -k .`: compara lo que hay en el clúster con lo que generaría el overlay (`.` = carpeta actual).
- `kubectl apply -k .`: aplica.
- `rollout status` / `get deploy`: comprueban el resultado.

✅ **Qué debes ver**

- Los dos `kustomize edit` no imprimen nada.
- `cat`: `replicas: - name: api  count: 3` e `images: - name: registry.tienda.io/php-api  newTag: 1.9.1`.
- `diff`: líneas `-  replicas: 2` / `+  replicas: 3` y `-  image: …php-api:1.9.0` / `+  image: …php-api:1.9.1`.
  `kubectl diff` termina con código 1 cuando hay diferencias: es normal, no es un error.
- `apply`: `deployment.apps/api configured`; `rollout status`: `successfully rolled out`.
- `get`: `api  3/3  3  3 … registry.tienda.io/php-api:1.9.1`.

### Paso C5: Cambiar un entorno real con git (GitOps)

El repo `~/repos/platform-k8s` tiene la `base` y un overlay por clúster (`overlays/aks-dev`, `overlays/aks-pre`…). Vas
a cambiar dev en una rama: 2 réplicas de `php-api` y `LOG_LEVEL=info` en su configuración.

```bash
cd ~/repos/platform-k8s
git checkout -b sre/ajuste-dev
cd overlays/aks-dev
kustomize edit set replicas php-api=2
sed -i 's/LOG_LEVEL=debug/LOG_LEVEL=info/' kustomization.yaml
cat kustomization.yaml
```

- `git checkout -b sre/ajuste-dev`: crea la rama `sre/ajuste-dev` y se cambia a ella.
- `kustomize edit set replicas php-api=2`: 2 réplicas de `php-api` (antes 1).
- `sed -i 's/LOG_LEVEL=debug/LOG_LEVEL=info/' kustomization.yaml`: sustituye el texto dentro del fichero (`-i` = editar
  el fichero en el sitio; `s/antes/después/`).
- `cat`: revisa el resultado.

✅ **Qué debes ver**: `Switched to a new branch 'sre/ajuste-dev'`; en el `cat`, `- name: php-api  count: 2` y, dentro
de `configMapGenerator`, la línea `- LOG_LEVEL=info`.

Aplica en dev comprobando antes el contexto:

```bash
kubectl config current-context
kubectl diff -k .
kubectl apply -k .
kubectl -n backend get deploy php-api
kubectl -n backend get configmap php-api-config -o yaml
```

- `config current-context`: **debe decir `aks-dev`**. Si dice otra cosa, ejecuta `kubectl config use-context aks-dev`
  antes de seguir.
- `diff -k .` / `apply -k .`: revisa y aplica el overlay.
- `get deploy php-api` y `get configmap … -o yaml`: comprueban el cambio (`-o yaml` muestra el objeto completo).

✅ **Qué debes ver**: `aks-dev`; un `diff` con `replicas: 1` → `2` y `LOG_LEVEL: debug` → `info`; el `apply` con
`deployment.apps/php-api configured` y `configmap/php-api-config configured` (el resto `unchanged`);
`php-api  2/2  2  2`; y en el ConfigMap `LOG_LEVEL: info`.

Guarda el cambio en git y súbelo:

```bash
cd ~/repos/platform-k8s
git status
git add -A
git commit -m "dev: php-api 2 réplicas y LOG_LEVEL=info"
git push origin sre/ajuste-dev
git log --oneline -3
```

- `git status`: muestra los ficheros modificados.
- `git add -A`: prepara todos los cambios para el commit.
- `git commit -m "…"`: guarda el cambio con un mensaje.
- `git push origin sre/ajuste-dev`: sube la rama al remoto.
- `git log --oneline -3`: últimos 3 commits, uno por línea.

✅ **Qué debes ver**: `modified:   overlays/aks-dev/kustomization.yaml`; `[sre/ajuste-dev xxxxxxx] dev: php-api 2
réplicas y LOG_LEVEL=info` (`xxxxxxx` es el identificador del commit, distinto cada vez); el `push` termina con
`* [new branch] sre/ajuste-dev -> sre/ajuste-dev` y la URL para abrir la *pull request* (o el comando
`gh pr create --base main --head sre/ajuste-dev --title '...'`); el `log` muestra tu commit encima de `main`.

Un `push` a `main` en los repos de aplicación (`~/repos/php-backend`, `~/repos/go-orders`…) ejecuta el workflow de CI:
tests → build/push de la imagen → despliegue en dev.

> **Nunca** apliques el overlay de un clúster con el contexto de otro: comprueba `kubectl config current-context` antes
> de cada `apply -k`.

### Paso C6: Escalar y actualizar AKS

```bash
cd ~
az aks nodepool list -g rg-tienda-dev --cluster-name aks-dev -o table
az aks nodepool scale -g rg-tienda-dev --cluster-name aks-dev -n nodepool1 --node-count 3
az aks nodepool update -g rg-tienda-dev --cluster-name aks-dev -n nodepool1 --enable-cluster-autoscaler --min-count 2 --max-count 5
az aks nodepool list -g rg-tienda-dev --cluster-name aks-dev -o table
```

- `cd ~`: vuelve a tu carpeta personal.
- `nodepool list`: grupos de nodos del clúster `aks-dev` (`--cluster-name`) en el grupo `rg-tienda-dev`.
- `nodepool scale … -n nodepool1 --node-count 3`: pasa `nodepool1` a 3 nodos (`-n` es aquí el nombre del grupo de
  nodos).
- `nodepool update … --enable-cluster-autoscaler --min-count 2 --max-count 5`: activa el escalado automático de nodos
  entre 2 y 5.

✅ **Qué debes ver**: primero `nodepool1  Linux  Standard_D4s_v5  2 …`; el `scale` devuelve un JSON con `"count": 3`;
el `update` uno con `"enableAutoScaling": true`, `"minCount": 2`, `"maxCount": 5`; y la tabla final con `Count` `3`.

**Este comando falla a propósito**: con el autoescalado activo no se escala a mano.

```bash
az aks nodepool scale -g rg-tienda-dev --cluster-name aks-dev -n nodepool1 --node-count 4
```

❌ **Error esperado**: `ERROR: (BadRequest) Cannot scale cluster autoscaler enabled node pool.`

Ahora actualiza la versión de Kubernetes:

```bash
az aks get-upgrades -g rg-tienda-dev -n aks-dev -o table
az aks upgrade -g rg-tienda-dev -n aks-dev --kubernetes-version 1.30.3 --yes
az aks list -o table
az aks check-acr -g rg-tienda-dev -n aks-dev --acr tiendaregistry
```

- `get-upgrades`: versiones a las que se puede actualizar desde la actual.
- `upgrade --kubernetes-version 1.30.3 --yes`: actualiza el plano de control y los nodos a 1.30.3 (`--yes` confirma).
- `aks list`: comprueba las versiones de los 3 clústeres.
- `check-acr`: comprueba que el clúster puede descargar imágenes del registro `tiendaregistry`.

✅ **Qué debes ver**: `default  rg-tienda-dev  1.29.4  1.29.7, 1.30.3`; un JSON con `"kubernetesVersion": "1.30.3"`;
en la lista, `aks-dev … 1.30.3` mientras `aks-pre` y `aks-prod` siguen en `1.29.4`; y
`Your cluster can pull images from tiendaregistry.azurecr.io!`.

Reglas que aplica el simulador, como Azure: solo se puede subir **una versión menor por salto** (de 1.29 a 1.30, no a
1.31), no se puede bajar de versión, y al actualizar `aks-prod` avisa si `aks-pre` va por detrás y pide confirmación.

❌ **Si falla** con `Upgrading to an older/equal version 1.30.3 is not allowed (actual 1.30.3)`: ya hiciste este paso
antes; `get-upgrades` mostrará `None available`.

### Paso C7: Escalar y actualizar GKE

```bash
gcloud auth login
gcloud config set project tienda-dev
gcloud container clusters resize gke-dev --region europe-west1 --num-nodes 4 --quiet
gcloud container node-pools update default-pool --cluster gke-dev --region europe-west1 --enable-autoscaling --min-nodes 2 --max-nodes 6
gcloud container clusters upgrade gke-dev --region europe-west1 --master --cluster-version 1.30.3-gke.1000 --quiet
gcloud container clusters describe gke-dev --region europe-west1
```

- `auth login` y `config set project tienda-dev`: sesión y proyecto (no hace falta si ya los ejecutaste en esta sesión).
- `clusters resize … --num-nodes 4 --quiet`: 4 nodos sin pedir confirmación.
- `node-pools update default-pool --cluster gke-dev … --enable-autoscaling --min-nodes 2 --max-nodes 6`: autoescalado
  del grupo de nodos `default-pool` entre 2 y 6.
- `clusters upgrade … --master --cluster-version 1.30.3-gke.1000`: actualiza **solo el plano de control** (`--master`).
- `describe`: comprueba versiones y autoescalado.

✅ **Qué debes ver**: `Resizing gke-dev...done.`, `Updating node pool default-pool...done.`, `Upgrading gke-dev...done.`
y en el `describe` `currentMasterVersion: 1.30.3-gke.1000`, `currentNodeVersion: 1.29.6-gke.1038000`, `nodeCount: 4` y
`autoscaling: enabled: true  minNodeCount: 2  maxNodeCount: 6`.

Primero se actualiza el plano de control y después los nodos:

```bash
gcloud container clusters upgrade gke-dev --region europe-west1 --node-pool default-pool --cluster-version 1.30.3-gke.1000 --quiet
gcloud container clusters list
```

- `upgrade … --node-pool default-pool --cluster-version …`: actualiza los nodos de `default-pool` (en el simulador
  `--cluster-version` es obligatorio también aquí).
- `clusters list`: comprueba.

✅ **Qué debes ver**: `Upgrading gke-dev...done.` y
`gke-dev  europe-west1  1.30.3-gke.1000 … 1.30.3-gke.1000  4  RUNNING` (`MASTER_VERSION` y `NODE_VERSION` iguales).

❌ **Si falla** con `--cluster-version es obligatorio en el simulador`: te falta la marca `--cluster-version`.

### Paso C8: Cambios en GKE con imagen y Helm

```bash
kubectl config use-context gke-dev
kubectl -n tienda-workers set image deployment/orders-worker worker=registry.tienda.io/go-orders:2.3.0
kubectl -n tienda-workers rollout status deployment/orders-worker
kubectl -n tienda-workers rollout history deployment/orders-worker
kubectl -n tienda-workers rollout undo deployment/orders-worker
kubectl -n tienda-workers get deploy orders-worker -o wide
```

- `use-context gke-dev`: cambia a GKE.
- `set image … worker=…:2.3.0`: despliega la versión anterior `2.3.0` en el contenedor `worker`.
- `rollout status` / `rollout history`: espera y muestra las revisiones.
- `rollout undo`: vuelve a la revisión anterior (`2.3.1`).
- `get … -o wide`: comprueba la imagen.

✅ **Qué debes ver**: `image updated`, `successfully rolled out`, revisiones `1 <none>` y `2 kubectl set image …:2.3.0`,
`rolled back` y finalmente `orders-worker  2/2 … registry.tienda.io/go-orders:2.3.1`.

Ahora deshaz un release de Helm. RabbitMQ está instalado con Helm en el namespace `data` de `gke-dev`:

```bash
helm -n data history rabbitmq
helm -n data rollback rabbitmq 2
helm -n data history rabbitmq
```

- `helm -n data history rabbitmq`: revisiones del release `rabbitmq`.
- `helm -n data rollback rabbitmq 2`: vuelve a la revisión `2` (la anterior a la desplegada).
- El segundo `history` muestra el resultado.

✅ **Qué debes ver**

- Primer `history`: revisión `1` (`Install complete`), `2` y `3` (`Upgrade complete`); la `3` en estado `deployed` y las
  demás `superseded`. Por eso el número que usas en el `rollback` es `2`.
- `Rollback was a success! Happy Helming!`
- Segundo `history`: aparece la revisión `4` en `deployed` (un rollback crea una revisión nueva con el contenido de la
  `2`) y la `3` pasa a `superseded`.

❌ **Si falla** con `Error: release: not found`: estás en `aks-dev` (allí no hay RabbitMQ); ejecuta
`kubectl config use-context gke-dev` y repite.

### Paso C9: Limpieza

```bash
kubectl config use-context gke-dev
kubectl delete -f ~/lab/worker.yaml
kubectl delete namespace tienda-workers
kubectl -n tienda-workers get all
kubectl config use-context aks-dev
kubectl delete namespace tienda-lab
kubectl -n tienda-lab get all
```

- `delete -f ~/lab/worker.yaml`: borra los objetos definidos en el fichero (Deployment y Service).
- `delete namespace …`: borra el namespace y todo lo que contiene (Job, CronJob, HPA, ConfigMap, Secret…).
- `-n … get all`: comprueba que no queda nada.

✅ **Qué debes ver**: `deployment.apps "orders-worker" deleted`, `service "orders-worker" deleted`,
`namespace "tienda-workers" deleted`, `namespace "tienda-lab" deleted` y, en cada `get all`,
`No resources found in … namespace.`

> En esta versión del simulador el nombre del namespace sigue apareciendo en `kubectl get ns` (vacío, como `Active`)
> después de borrarlo. Si repites la Guía 6, `kubectl create namespace tienda-lab` dirá `AlreadyExists`: ignóralo y
> continúa.

Si quieres volver al mundo inicial de este terminal (clústeres, repos y bases de datos como al principio; tu progreso
se conserva), ejecuta `reset-world --yes`.

---

## Resumen: comando según el tipo de cambio

| Cambio | Azure | Google Cloud | Kubernetes |
| :--- | :--- | :--- | :--- |
| Escalar nodos | `az aks nodepool scale` | `gcloud container clusters resize` | — |
| Autoescalado de nodos | `az aks nodepool update --enable-cluster-autoscaler` | `gcloud container node-pools update --enable-autoscaling` | — |
| Versión del clúster | `az aks upgrade` | `gcloud container clusters upgrade --master` y después `--node-pool` | — |
| Réplicas | — | `kubectl scale` (Cloud Shell de la consola) | `kubectl scale` / `kustomize edit set replicas` |
| Autoescalado de pods | — | — | `kubectl autoscale` |
| Imagen nueva | — | — | `kubectl set image` / `kustomize edit set image` |
| Configuración | `az keyvault secret set` | `gcloud secrets versions add` / `gcloud <producto> update` | `kubectl set env`, `configMapGenerator` |
| Deshacer | versión anterior del secreto | `gcloud secrets versions enable` | `kubectl rollout undo`, `helm rollback`, `git revert` |
