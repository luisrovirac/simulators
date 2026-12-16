# Guía 6 · Línea de comandos: crear el entorno paso a paso

Esta guía repite parte de lo que hiciste con ratón en las Guías 2 y 3, pero **solo con comandos**, y añade lo que solo
se hace bien desde una terminal: Kubernetes con `kubectl` y Kustomize (`base` + `overlays`), tal como pide la Guía 1.

## Qué vas a conseguir

- **Parte A (Azure)**: un grupo `rg-tienda-cli` con una cuenta de almacenamiento `sttiendacli01` (2 contenedores) y una
  VM `vm-tienda-jump`; una subred y una regla de seguridad nuevas en la red de la Guía 2; un secreto nuevo en el Key
  Vault de la Guía 2; y un bloqueo que impide borrar el grupo.
- **Parte B (Google Cloud)**: un proyecto nuevo `tienda-plataforma-cli` con red, registro de imágenes, cuenta de
  servicio, clúster GKE con una aplicación, MySQL, Redis, Pub/Sub, un secreto, un disparador de CI, una alerta y un
  receptor de logs.
- **Parte C (terminal DevOps/SRE)**: un namespace `tienda-lab` en `aks-dev` con una app creada a mano y otra creada con
  Kustomize, y un namespace `tienda-workers` en `gke-dev` con un Deployment, un Service, un Job y un CronJob.

Las tres partes son independientes: puedes hacer solo una. La [Guía 7](guia07-cli-editar-entorno.md) modifica lo que
crees aquí.

## Las tres terminales

En la plataforma hay **tres terminales distintas**; cada una trabaja sobre su propio "mundo":

| Terminal | Cómo se abre | Qué crea | Dónde se ve el resultado |
| :--- | :--- | :--- | :--- |
| **Cloud Shell de Azure** | Menú lateral → **Azure** → en la barra azul superior, icono **Cloud Shell** (un recuadro con `>_`, a la derecha) | Grupos, almacenamiento, VMs, subredes, reglas NSG, secretos, bloqueos | En el portal de Azure |
| **Cloud Shell de Google Cloud** | Menú lateral → **Google Cloud** → botón **Activar Cloud Shell** (icono `>_` arriba a la derecha) o el atajo `Ctrl` + `` ` `` | Proyectos, APIs y casi cualquier producto (`gcloud <grupo> create`) | En la consola de Google Cloud |
| **Terminal DevOps/SRE** | Menú lateral → **Comandos** | Objetos de Kubernetes en los clústeres de la empresa "Tienda" (`aks-dev`, `aks-pre`, `aks-prod`, `gke-dev`, `gke-pre`, `gke-prod`), con Kustomize, Helm y git | Solo dentro de esa terminal |

> **Importante**: los clústeres del área **Comandos** son de una empresa simulada ("Tienda") y **no** son los que
> creaste en el portal (Guía 2) o en la consola (Guía 3). Los comandos `az` y `gcloud` de esa terminal hablan con ese
> otro mundo.

### Cómo escribir los comandos (léelo antes de empezar)

- **Cloud Shell de Azure y de Google Cloud**: la línea de entrada solo admite **un comando cada vez**. Copia una línea
  de un bloque, pégala, pulsa `Enter`, espera a que termine y pasa a la siguiente. Si pegas varias líneas juntas se
  unen en una sola y el comando falla. Tampoco admiten `\` para partir un comando en varias líneas.
- **Terminal DevOps/SRE (Comandos)**: sí puedes pegar un bloque entero de varias líneas; se envía de una vez.
- Los bloques de esta guía **no llevan comentarios**: se pueden copiar tal cual. La explicación de cada comando está
  justo debajo del bloque.
- `help` muestra los comandos disponibles en cada terminal. En Google Cloud, `gcloud <grupo> --help` (por ejemplo
  `gcloud sql instances --help`) lista las marcas de ese producto.
- Teclas útiles en las tres: flecha **↑** recupera el comando anterior; **Tab** autocompleta.

### Marcas que vas a ver muchas veces

| Marca | Significado |
| :--- | :--- |
| `-n` | En `az`: nombre del recurso (`--name`). En `kubectl`: namespace (espacio de nombres) donde actuar |
| `-g` | Grupo de recursos de Azure (`--resource-group`) |
| `-l` | Región (`--location`), por ejemplo `westeurope` |
| `-o table` / `-o json` | Formato de salida: tabla legible o JSON completo |
| `--region=europe-west1` | Región de Google Cloud (Bélgica) |
| `-y` / `--yes` / `--quiet` | Responder "sí" a la confirmación |

---

## Parte A · Azure con el Cloud Shell del portal

### Requisitos de la Parte A

1. Haber hecho la [Guía 2](guia02-azure-crear-entorno.md), al menos:
   - **Paso 2** (red): crea la red virtual `vnet-tienda-dev` y el grupo de seguridad `nsg-tienda-web` con las reglas
     `Allow-HTTPS` (prioridad 100) y `Deny-SSH-Internet` (prioridad 200).
   - **Paso 7** (Key Vault): crea `kv-tienda-dev`.
   Los pasos A1 a A4 no dependen de la Guía 2; los pasos A5 y A6 sí.
2. Abrir el Cloud Shell: menú lateral → **Azure** → icono **Cloud Shell** en la barra superior. Se abre una ventana
   oscura con el texto `Bienvenido a Azure Cloud Shell (simulado)` y un indicador `tu-usuario@Azure:~$`.

### Paso A1: Comprobar quién eres y qué hay

```bash
whoami
az account list -o table
az group list -o table
```

- `whoami`: muestra tu identidad y tu rol en Azure.
- `az account list -o table`: lista las suscripciones (contenedores de facturación) a las que tienes acceso.
- `az group list -o table`: lista los grupos de recursos (carpetas lógicas de recursos).

✅ **Qué debes ver**

- `whoami`: `tu-usuario@contoso.onmicrosoft.com (Global Administrator)`.
- `az account list`: columnas `Name  SubscriptionId  State  Offer`, con al menos `Production` y `Development` en estado
  `Enabled`.
- `az group list`: columnas `Name  Location  Subscription  Resources`. Si hiciste la Guía 2, aparecen `rg-tienda-dev` y
  `rg-tienda-shared` en `westeurope`, suscripción `Development`.

### Paso A2: Crear el grupo de recursos

```bash
az group create -n rg-tienda-cli -l westeurope --subscription Development
az group show -n rg-tienda-cli
```

- `az group create`: crea el grupo `rg-tienda-cli` (`-n`) en la región `westeurope` (`-l`) dentro de la suscripción
  `Development` (`--subscription`; si la omites, se usa la primera de la lista, que es `Production`).
- `az group show`: muestra los datos del grupo en JSON.

✅ **Qué debes ver**: un bloque JSON con `"name": "rg-tienda-cli"`, `"location": "westeurope"` y
`"subscriptionName": "Development"`.

❌ **Si falla**

- `ConflictError: Resource or resource group already exists.`: el grupo ya existe (lo creaste en un intento anterior).
  Sigue con el paso A3.
- `Subscription not found`: has escrito mal `Development` (no distingue mayúsculas, pero sí letras).

### Paso A3: Almacenamiento para artefactos y copias

```bash
az storage account create -n sttiendacli01 -g rg-tienda-cli -l westeurope --sku Standard_ZRS
az storage container create --account-name sttiendacli01 -n uploads --public-access off
az storage container create --account-name sttiendacli01 -n backups --public-access off
az storage container list --account-name sttiendacli01
```

- `az storage account create`: crea la cuenta de almacenamiento `sttiendacli01` en el grupo `rg-tienda-cli` (`-g`).
  `--sku Standard_ZRS` elige el nivel *Standard* con redundancia de zona (3 copias en 3 zonas de la región).
- `az storage container create` (dos veces): crea los contenedores `uploads` y `backups` dentro de la cuenta
  (`--account-name`). `--public-access off` significa que nadie puede leerlos sin credenciales.
- `az storage container list`: lista los contenedores de la cuenta.

✅ **Qué debes ver**

- El primer comando devuelve un JSON con `"name": "sttiendacli01"`, `"sku": "Standard_ZRS"` y `"status": "Active"`.
- Cada `container create` devuelve `{ "created": true }`.
- `container list`: tabla `Name  PublicAccess  Blobs` con `uploads  Private  0` y `backups  Private  0`.

❌ **Si falla**

- `name_invalid`: el nombre de la cuenta solo admite letras minúsculas y números (sin guiones).
- `Resource group 'rg-tienda-cli' not found.`: no completaste el paso A2.

### Paso A4: Máquina de salto (*jumpbox*)

Una *jumpbox* es una VM pequeña desde la que los administradores entran por SSH a la red privada.

```bash
az vm create -n vm-tienda-jump -g rg-tienda-cli -l westeurope --size Standard_B2s
az vm list -o table
```

- `az vm create`: crea la VM `vm-tienda-jump`. `--size Standard_B2s` es el tamaño (2 vCPU, 4 GB de RAM, económico).
  Si no pones `--size`, el simulador usa `Standard_B2s` igualmente.
- `az vm list -o table`: lista todas las VMs del tenant.

✅ **Qué debes ver**: el JSON de la VM con `"status": "Running"`, y en la tabla (`Name  ResourceGroup  Location  Size
PowerState`) una fila `vm-tienda-jump  rg-tienda-cli  westeurope  Standard_B2s  Running` junto a las VMs de ejemplo
del tenant.

> En el simulador la VM se registra siempre en la red `vnet-hub` (campo `properties.vnet` del JSON); no queda conectada
> a la subred que crearás en el paso A5. La subred y la regla de A5 sirven para practicar la configuración de red.

### Paso A5: Ampliar la red de la Guía 2

**Antes de seguir, comprueba que existen la red y el NSG de la Guía 2:**

```bash
az network vnet list -o table
az network nsg list -o table
```

- `az network vnet list`: lista las redes virtuales. Debe aparecer `vnet-tienda-dev` con `AddressSpace` `10.20.0.0/16`.
- `az network nsg list`: lista los grupos de seguridad de red. Debe aparecer `nsg-tienda-web`.

Si alguna no aparece, haz primero el **Paso 2 de la Guía 2**.

Ahora añade una subred para la jumpbox y una regla que permita SSH solo desde esa subred:

```bash
az network vnet subnet create --vnet-name vnet-tienda-dev -n snet-jump --address-prefixes 10.20.20.0/24
az network vnet subnet list --vnet-name vnet-tienda-dev
az network nsg rule create --nsg-name nsg-tienda-web -n Allow-SSH-Jump --priority 150 --destination-port-ranges 22 --access Allow --source-address-prefixes 10.20.20.0/24
az network nsg rule list --nsg-name nsg-tienda-web
```

- `az network vnet subnet create`: crea la subred `snet-jump` dentro de `vnet-tienda-dev` (`--vnet-name`) con el rango
  `10.20.20.0/24` (`--address-prefixes`: 256 direcciones, de 10.20.20.0 a 10.20.20.255).
- `az network vnet subnet list`: lista las subredes de esa red.
- `az network nsg rule create`: añade a `nsg-tienda-web` (`--nsg-name`) la regla `Allow-SSH-Jump`:
  - `--priority 150`: número de orden; las reglas se evalúan de menor a mayor y gana la primera que coincide.
  - `--destination-port-ranges 22`: puerto de destino (22 = SSH).
  - `--access Allow`: permitir (la otra opción es `Deny`).
  - `--source-address-prefixes 10.20.20.0/24`: solo el tráfico que viene de la subred `snet-jump`.
  - La dirección es `Inbound` (entrada) y el protocolo `TCP` por defecto.
- `az network nsg rule list`: lista las reglas ordenadas por prioridad.

✅ **Qué debes ver**

- `subnet create`: `Subnet 'snet-jump' (10.20.20.0/24) created in 'vnet-tienda-dev'.`
- `subnet list`: tabla `Name  AddressPrefix  NSG` con `snet-aks`, `snet-data`, `snet-endpoints` (de la Guía 2) y la
  nueva `snet-jump  10.20.20.0/24`.
- `rule create`: `Rule 'Allow-SSH-Jump' created in 'nsg-tienda-web'.`
- `rule list`: tabla `Priority  Name  Direction  Access  Port  Source` en este orden:
  `100 Allow-HTTPS … Allow 443 Internet`, `150 Allow-SSH-Jump Inbound Allow 22 10.20.20.0/24`,
  `200 Deny-SSH-Internet Inbound Deny 22 Internet`.

Así el SSH desde la subred de la jumpbox se permite (prioridad 150) antes de que la regla `Deny-SSH-Internet`
(prioridad 200) bloquee el SSH desde Internet.

❌ **Si falla**

- `ResourceNotFound: The requested item was not found.`: el nombre de la red o del NSG no coincide; revisa la salida
  de `az network vnet list` / `az network nsg list`.
- `… se superpone con …` / `overlaps with`: ya existe una subred con un rango que se solapa; usa el rango indicado.
- `Nombre duplicado` / `Duplicate name` o `Prioridad 150 duplicada`: la subred o la regla ya existen (las creaste en un
  intento anterior); continúa.

### Paso A6: Guardar un secreto en el Key Vault

**Comprueba antes** que existe el Key Vault de la Guía 2 (Paso 7):

```bash
az keyvault list -o table
```

- `az keyvault list`: lista los almacenes de secretos. Debe aparecer `kv-tienda-dev`. Si no, haz el Paso 7 de la Guía 2.

```bash
az keyvault secret set --vault-name kv-tienda-dev -n grafana-admin --value "Cambiar-123"
az keyvault secret list --vault-name kv-tienda-dev
```

- `az keyvault secret set`: guarda en `kv-tienda-dev` (`--vault-name`) el secreto `grafana-admin` con el valor
  `Cambiar-123` (`--value`; las comillas evitan problemas con caracteres especiales).
- `az keyvault secret list`: lista los secretos (sin mostrar sus valores).

✅ **Qué debes ver**

- `secret set`: un JSON con `"id": "https://kv-tienda-dev.vault.azure.net/secrets/grafana-admin/xxxxxx"`. Los 6
  caracteres finales (`xxxxxx`) son la **versión** del secreto; cambian en cada `set`.
- `secret list`: tabla `Name  Enabled  Expires` con los secretos de la Guía 2 (`db-password`, `redis-key`,
  `servicebus-connection`) y `grafana-admin  true`.

### Paso A7: Protección y gobierno

```bash
az lock create -n no-borrar-cli -g rg-tienda-cli --lock-type CanNotDelete
az lock list
az policy assignment list -o table
az policy state summarize
```

- `az lock create`: crea el bloqueo `no-borrar-cli` sobre el grupo `rg-tienda-cli`. `--lock-type CanNotDelete` permite
  modificar los recursos pero impide borrarlos (la otra opción, `ReadOnly`, impide también modificarlos).
- `az lock list`: lista todos los bloqueos del tenant.
- `az policy assignment list -o table`: lista las directivas (reglas de gobierno) asignadas y su cumplimiento.
- `az policy state summarize`: resumen de cumplimiento: cuántos recursos se evaluaron y cuántos no cumplen.

✅ **Qué debes ver**

- `lock create`: JSON con `"name": "no-borrar-cli"`, `"level": "CanNotDelete"` y `"scopeLabel": "rg-tienda-cli"`.
- `lock list`: tabla `Name  Level  Scope  Notes` con `no-borrar-cli  CanNotDelete  rg-tienda-cli` y los bloqueos de
  ejemplo del tenant (`lock-data-nodelete`, `lock-kv-readonly`…).
- `policy assignment list`: tabla `Name  Policy  Effect  Scope  Compliance` con las directivas de ejemplo
  (`Require env tag`, `Block RDP/SSH from Internet`…).
- `policy state summarize`: JSON con `resourcesEvaluated`, `nonCompliantResources` y `compliancePercentage`, seguido de
  líneas `NonCompliant <recurso> <directiva>`.

> **No uses `az policy assignment create`** en esta versión del simulador: el comando aparece en `help`, pero la
> petición falla en el servidor y el Cloud Shell solo muestra `generic`. Las directivas se consultan por comando y
> se asignan desde el portal (Guía 4).

### Paso A8: Comprobar todo

```bash
az resource list -g rg-tienda-cli -o table
az graph query -q "Resources | where resourceGroup =~ 'rg-tienda-cli' | project name, type, location"
```

- `az resource list -g rg-tienda-cli -o table`: lista los recursos de ese grupo.
- `az graph query -q "…"`: lanza una consulta KQL (el lenguaje de Azure Resource Graph). `where resourceGroup =~ '…'`
  filtra por grupo sin distinguir mayúsculas (`=~`) y `project name, type, location` elige las columnas a mostrar.

✅ **Qué debes ver**

- `resource list`: 2 filas: `sttiendacli01  Microsoft.Storage/storageAccounts  rg-tienda-cli  westeurope  Active` y
  `vm-tienda-jump  Microsoft.Compute/virtualMachines  rg-tienda-cli  westeurope  Running`.
- `graph query`: tabla `name  type  location` con las mismas 2 filas (los tipos salen en minúsculas).

Cierra el Cloud Shell (botón **Cerrar**) y abre en el portal **Grupos de recursos → rg-tienda-cli**: verás los dos
recursos, el bloqueo en **Bloqueos** y cada operación en el **Registro de actividad**.

> El Cloud Shell de Azure del simulador **no crea** clústeres AKS, registros ACR ni bases de datos (`az aks list`,
> `az redis list`… solo listan). Esos recursos se crean en el portal (Guía 2). Para operar AKS por comandos usa la
> Parte C.

---

## Parte B · Google Cloud con el Cloud Shell de la consola

### Requisitos de la Parte B

- No depende de la Guía 3: aquí creas un proyecto nuevo, `tienda-plataforma-cli`, separado de
  `tienda-plataforma-dev` (el de la Guía 3).
- Abrir el Cloud Shell: menú lateral → **Google Cloud** → botón **Activar Cloud Shell** (arriba a la derecha). Se abre un
  panel en la parte inferior con el mensaje `Te damos la bienvenida a Cloud Shell (SIMULADO)` y un indicador
  `tu-usuario@cloudshell:~ (proyecto-actual)$`.
- Recuerda: **un comando cada vez**.

### Paso B1: Crear el proyecto y elegir la región

```bash
gcloud projects create tienda-plataforma-cli --name="Tienda CLI" --labels=proyecto=tienda,entorno=dev
gcloud config set project tienda-plataforma-cli
gcloud config set compute/region europe-west1
gcloud config list
```

- `gcloud projects create`: crea el proyecto con ID `tienda-plataforma-cli` (único e inmutable), nombre visible
  `Tienda CLI` (`--name`) y dos etiquetas (`--labels=clave=valor,clave=valor`).
- `gcloud config set project`: hace que los comandos siguientes trabajen en ese proyecto. El indicador del Cloud Shell
  cambia a `(tienda-plataforma-cli)`.
- `gcloud config set compute/region europe-west1`: región por defecto. Con ella ya no haría falta escribir `--region`
  en cada comando (en esta guía se escribe igualmente para que se vea).
- `gcloud config list`: muestra la configuración activa.

✅ **Qué debes ver**

- `projects create`: `Create in progress for […/projects/tienda-plataforma-cli]` y `… finished successfully.`
- `config set project`: `Updated property [core/project].`
- `config set compute/region`: `Updated property [compute/region].`
- `config list`: en `[compute]` la línea `region = europe-west1` y en `[core]` la línea `project = tienda-plataforma-cli`.

❌ **Si falla**

- `El ID de proyecto "tienda-plataforma-cli" ya está en uso`: ya lo creaste antes; ejecuta solo el resto del bloque.
- `WARNING: You do not appear to have access to project [tienda-plataforma-cli] or it does not exist.` al hacer
  `config set project`: el proyecto no se creó; repite el primer comando.

### Paso B2: Habilitar las APIs

En Google Cloud cada producto tiene una API que hay que habilitar en el proyecto antes de usarlo.

```bash
gcloud services enable compute.googleapis.com container.googleapis.com artifactregistry.googleapis.com sqladmin.googleapis.com redis.googleapis.com pubsub.googleapis.com secretmanager.googleapis.com cloudbuild.googleapis.com
gcloud services list
```

- `gcloud services enable …`: habilita de una vez las APIs de Compute (red), Kubernetes Engine, Artifact Registry,
  Cloud SQL, Memorystore (Redis), Pub/Sub, Secret Manager y Cloud Build.
- `gcloud services list`: lista las APIs habilitadas.

✅ **Qué debes ver**: `Operation "operations/acf…" finished successfully.` y una tabla `NAME  TITLE` con 16 APIs: las
8 que acabas de habilitar más las que trae todo proyecto nuevo (`logging`, `monitoring`, `iam`, `storage`,
`bigquery`…).

❌ **Si falla** más adelante con `… no se ha usado antes en el proyecto … o está inhabilitada. Habilítela y vuelva a
intentarlo.`: falta habilitar la API de ese producto; repite este paso.

### Paso B3: Red

```bash
gcloud compute networks create vpc-tienda --subnet-mode=custom --bgp-routing-mode=REGIONAL
gcloud compute networks subnets create snet-gke-euw1 --network=vpc-tienda --region=europe-west1 --range=10.30.0.0/20 --enable-private-ip-google-access
gcloud compute firewall-rules create vpc-tienda-allow-internal --network=vpc-tienda --direction=INGRESS --action=allow --source-ranges=10.30.0.0/20 --allow=tcp:0-65535,udp:0-65535,icmp
gcloud compute firewall-rules create vpc-tienda-deny-ssh --network=vpc-tienda --direction=INGRESS --action=deny --priority=900 --source-ranges=0.0.0.0/0 --allow=tcp:22
gcloud compute firewall-rules list
```

- `networks create vpc-tienda`: crea la red privada. `--subnet-mode=custom` = las subredes las defines tú (no se crean
  automáticamente en cada región); `--bgp-routing-mode=REGIONAL` = las rutas se anuncian solo en su región.
- `networks subnets create snet-gke-euw1`: crea una subred en `vpc-tienda` (`--network`), en `europe-west1`, con el
  rango `10.30.0.0/20` (`--range`, 4096 direcciones). `--enable-private-ip-google-access` deja que las máquinas sin IP
  pública lleguen a las APIs de Google.
- `firewall-rules create vpc-tienda-allow-internal`: regla de entrada (`--direction=INGRESS`) que permite
  (`--action=allow`) todo el tráfico TCP, UDP e ICMP (`--allow=…`) que venga de la propia subred (`--source-ranges`).
  Prioridad por defecto: 1000.
- `firewall-rules create vpc-tienda-deny-ssh`: regla que **deniega** (`--action=deny`) el puerto 22 (`--allow=tcp:22`
  indica a qué protocolo/puerto se aplica) desde cualquier IP (`0.0.0.0/0`), con prioridad `900` (en Google Cloud,
  número más bajo = más prioridad).
- `firewall-rules list`: lista las reglas de todas las redes del proyecto.

> En este simulador, las marcas siguen los campos del formulario de la consola: `--action` es la acción y `--allow` la
> lista de protocolos y puertos **también en las reglas de denegación**. En `gcloud` real, las reglas de denegación
> usan `--action=DENY --rules=tcp:22`.

✅ **Qué debes ver**: cada `create` imprime `Created [https://…/vpc-tienda…]` y una fila de tabla. En
`firewall-rules list` (columnas `NAME  NETWORK  DIRECTION  ACTION  PRIORITY  TARGET_TAGS  SOURCE_RANGES
PROTOCOLS_PORTS`) aparecen las 4 reglas `default-allow-*` de la red `default` (prioridad 65534) y tus dos reglas:
`vpc-tienda-allow-internal … allow 1000 … 10.30.0.0/20 tcp:0-65535,udp:0-65535,icmp` y
`vpc-tienda-deny-ssh … deny 900 … 0.0.0.0/0 tcp:22`.

### Paso B4: Artifact Registry e identidad

```bash
gcloud artifacts repositories create apps --repository-format=docker --location=europe-west1 --description="Imágenes de la tienda"
gcloud artifacts repositories list
gcloud iam service-accounts create sa-gke-apps --display-name="Apps de GKE"
gcloud iam service-accounts list
```

- `artifacts repositories create apps`: crea el repositorio de imágenes `apps`, de tipo Docker
  (`--repository-format`), en `europe-west1` (`--location`), con una descripción.
- `artifacts repositories list`: lista los repositorios.
- `iam service-accounts create sa-gke-apps`: crea una cuenta de servicio (identidad para aplicaciones, no para
  personas) con nombre visible `Apps de GKE`.
- `iam service-accounts list`: lista las cuentas de servicio.

✅ **Qué debes ver**

- Repositorio: fila `apps  Docker  Standard  europe-west1  europe-west1-docker.pkg.dev/tienda-plataforma-cli/apps`
  (la última columna es la URL a la que se suben las imágenes).
- Cuenta de servicio: fila `sa-gke-apps  Apps de GKE  sa-gke-apps@tienda-plataforma-cli.iam.gserviceaccount.com
  ENABLED`.

### Paso B5: Clúster GKE y primera aplicación

```bash
gcloud container clusters create gke-tienda-dev --mode=Standard --region=europe-west1 --release-channel=regular --cluster-version=1.32.6-gke.200 --num-nodes=3 --machine-type=e2-standard-4 --network=vpc-tienda --labels=proyecto=tienda,entorno=dev
gcloud container clusters list
```

- `container clusters create gke-tienda-dev`: crea el clúster de Kubernetes:
  - `--mode=Standard`: tú gestionas los nodos (la alternativa, `Autopilot`, los gestiona Google).
  - `--release-channel=regular`: canal de actualizaciones automáticas.
  - `--cluster-version=1.32.6-gke.200`: versión de Kubernetes.
  - `--num-nodes=3` y `--machine-type=e2-standard-4`: 3 nodos de 4 vCPU y 16 GB.
  - `--network=vpc-tienda`: red creada en B3 (debe existir).
- `container clusters list`: lista los clústeres y su estado.

✅ **Qué debes ver**: fila `gke-tienda-dev  Standard  europe-west1  1.32.6-gke.200  3  <IP>  PROVISIONING`. Espera unos
6 segundos y repite `gcloud container clusters list` hasta que la columna `STATUS` diga `RUNNING`.

❌ **Si falla** con un error que termina en `el recurso "vpc-tienda" no existe`: no completaste el paso B3.

Cuando esté en `RUNNING`, conecta `kubectl` y despliega una aplicación:

```bash
gcloud container clusters get-credentials gke-tienda-dev --region=europe-west1
kubectl create deployment go-orders --image=europe-west1-docker.pkg.dev/tienda-plataforma-cli/apps/go-orders:1.0.0 --replicas=2 -n microservices
kubectl expose deployment go-orders --type=ClusterIP --port=80 --target-port=8080 -n microservices
kubectl get deployments -n microservices
kubectl get services -n microservices
kubectl get nodes
```

- `get-credentials`: configura `kubectl` para que hable con `gke-tienda-dev`.
- `kubectl create deployment go-orders`: crea un Deployment (conjunto de pods iguales) con la imagen indicada
  (`--image`), 2 copias (`--replicas=2`), en el namespace `microservices` (`-n`).
- `kubectl expose deployment go-orders`: crea un Service (dirección estable) interno (`--type=ClusterIP`) que escucha en
  el puerto 80 (`--port`) y reenvía al 8080 del contenedor (`--target-port`).
- `kubectl get deployments|services|nodes`: listan Deployments, Services y nodos.

✅ **Qué debes ver**

- `get-credentials`: `kubeconfig entry generated for gke-tienda-dev.`
- `create deployment`: `deployment.apps/go-orders created`; `expose`: `service/go-orders exposed`.
- `get deployments`: `go-orders  Deployment  2/2  2  2`.
- `get services`: `kubernetes  ClusterIP  34.118.224.1 … 443/TCP` (servicio del propio clúster) y
  `go-orders  ClusterIP  34.118.x.x  <none>  80/TCP`.
- `get nodes`: 3 nodos `gke-gke-tienda-dev-default-pool-…` en estado `Ready`, versión `v1.32.6`.

> El `kubectl` de este Cloud Shell solo cubre lo básico: `get`, `create deployment`, `expose`, `scale` y `delete`.
> Kustomize y el resto de Kubernetes se practican en la Parte C.

### Paso B6: Datos, mensajería y secretos

Ejecuta las líneas una a una:

```bash
gcloud sql instances create sql-tienda-dev --database-version=MYSQL_8_0 --region=europe-west1 --tier=db-custom-2-8192 --root-password=Cambiar-123 --no-public-ip --private-ip
gcloud sql databases create tienda --instance=sql-tienda-dev
gcloud sql users create app --instance=sql-tienda-dev --password=Cambiar-123
gcloud redis instances create redis-tienda-dev --region=europe-west1 --size=1 --tier=BASIC --network=vpc-tienda --auth-enabled
gcloud pubsub topics create pedidos --no-default-subscription
gcloud pubsub subscriptions create pedidos-worker --topic=pedidos --ack-deadline=30
gcloud secrets create mysql-app-password --replication-policy=automatic --data-file=Cambiar-123
gcloud secrets list
```

- `sql instances create sql-tienda-dev`: instancia de MySQL 8.0 (`--database-version`) con 2 vCPU y 8 GB
  (`--tier=db-custom-2-8192`), contraseña de `root` (`--root-password`), sin IP pública (`--no-public-ip`) y con IP
  privada (`--private-ip`). En general, `--no-X` desactiva la opción `X`.
- `sql databases create tienda`: crea la base de datos `tienda` dentro de la instancia (`--instance`).
- `sql users create app`: crea el usuario `app` con su contraseña.
- `redis instances create redis-tienda-dev`: Redis de 1 GB (`--size=1`), sin réplica (`--tier=BASIC`), en `vpc-tienda`
  y con contraseña obligatoria (`--auth-enabled`).
- `pubsub topics create pedidos`: crea el tema (canal de mensajes) `pedidos`. `--no-default-subscription` evita que la
  consola cree automáticamente la suscripción `pedidos-sub`.
- `pubsub subscriptions create pedidos-worker`: suscripción al tema (`--topic`); el consumidor tiene 30 s para confirmar
  cada mensaje (`--ack-deadline=30`).
- `secrets create mysql-app-password`: crea el secreto con replicación automática y su primera versión con el valor
  `Cambiar-123`.
- `secrets list`: lista los secretos.

> En el simulador, `--data-file` recibe **directamente el valor** del secreto. En Google Cloud real es la ruta a un
> fichero (o `-` para leerlo de la entrada estándar).

✅ **Qué debes ver**

- Instancia SQL: fila `sql-tienda-dev  MYSQL_8_0  europe-west1  ZONAL  db-custom-2-8192  10.x.x.x  PENDING_CREATE`
  (pasa a `RUNNABLE` a los pocos segundos).
- Base de datos: `tienda  sql-tienda-dev  utf8mb4`. Usuario: `app  sql-tienda-dev  Built-in  %`.
- Redis: `redis-tienda-dev  BASIC  1  europe-west1  REDIS_7_2  10.x.x.x  CREATING` (pasa a `READY`).
- Tema: `pedidos  projects/tienda-plataforma-cli/topics/pedidos`. Suscripción: `pedidos-worker  pedidos  Pull  30`.
- `secrets list`: `mysql-app-password  automatic`. Con `gcloud secrets versions list --secret=mysql-app-password` verás
  la versión `1` en estado `ENABLED`.

### Paso B7: CI/CD y observabilidad

```bash
gcloud builds triggers create ci-go-orders --region=europe-west1 --repo-name=github.com/tienda/go-orders --branch-pattern='^main$' --build-config=/cloudbuild.yaml
gcloud monitoring channels create email-sre --type=Email --address=sre@tienda.example.com
gcloud monitoring policies create sql-cpu-alta --metric="Cloud SQL - CPU utilization" --threshold=80 --duration="5 min" --notification-channels=email-sre --severity=Critical
gcloud logging sinks create errores-a-bigquery --destination-type="BigQuery dataset" --destination=bigquery.googleapis.com/projects/tienda-plataforma-cli/datasets/logs --log-filter="severity>=ERROR"
```

- `builds triggers create ci-go-orders`: disparador de Cloud Build que compila el repositorio `--repo-name` cuando hay un
  push a una rama que cumple la expresión regular `^main$` (exactamente `main`), usando el fichero `/cloudbuild.yaml`.
- `monitoring channels create email-sre`: canal de notificación por correo (`--type=Email`) a la dirección indicada.
- `monitoring policies create sql-cpu-alta`: alerta cuando la CPU de Cloud SQL (`--metric`) supera el 80 %
  (`--threshold`) durante 5 minutos (`--duration`); avisa por `email-sre` con gravedad `Critical`.
- `logging sinks create errores-a-bigquery`: envía a un dataset de BigQuery (`--destination-type`,
  `--destination`) solo los logs de gravedad ERROR o superior (`--log-filter`).

✅ **Qué debes ver** (una fila por comando tras `Created […]`):

- `ci-go-orders  europe-west1  Push to a branch  github.com/tienda/go-orders`
- `email-sre  Email  sre@tienda.example.com  True  VERIFIED`
- `sql-cpu-alta  Cloud SQL - CPU utilization  Threshold - above  80  Critical  True`
- `errores-a-bigquery  BigQuery dataset  bigquery.googleapis.com/projects/tienda-plataforma-cli/datasets/logs
  severity>=ERROR`

❌ **Si falla** la alerta con un error que termina en `el recurso "email-sre" no existe`: crea primero el canal
(segunda línea) y repite la de la alerta.

### Paso B8: Comprobar

```bash
gcloud container clusters describe gke-tienda-dev --region=europe-west1
gcloud sql instances list
gcloud redis instances list --region=europe-west1
```

- `clusters describe`: todos los datos del clúster en formato YAML.
- `sql instances list` / `redis instances list`: estado de las bases de datos.

✅ **Qué debes ver**: en el `describe`, `status: RUNNING`, `mode: Standard`, `version: 1.32.6-gke.200`, `numNodes: 3`,
`network: vpc-tienda` y las etiquetas `proyecto: tienda` y `entorno: dev`. La instancia SQL en `RUNNABLE` y Redis en
`READY`.

En la consola, elige el proyecto `tienda-plataforma-cli` en el selector de proyectos de la barra superior: todo lo
creado aparece en sus productos y en **Actividad**. Cada formulario de la consola tiene además un botón **Código
equivalente** que muestra el comando `gcloud` exacto.

---

## Parte C · Kubernetes en AKS y GKE desde el terminal DevOps/SRE

### Requisitos de la Parte C

- No depende de las Guías 2 y 3.
- Tu **rol en el terminal** debe ser `sre` (es el rol por defecto). Compruébalo en el menú lateral → tu nombre (abajo,
  **Mi perfil**) → **Rol en el terminal DevOps/SRE**. Con `developer` o `viewer` algunos comandos se deniegan.
- Abrir el terminal: menú lateral → **Comandos**. La primera vez verás `preparando tu entorno…` unos segundos. Después
  aparece el indicador `[aks-dev:default] tu-usuario@workstation:~$`: entre corchetes, el **contexto** (clúster) y el
  **namespace** activos. El color indica el entorno: verde = dev, amarillo = pre, rojo = prod.

Para situarte, ejecuta:

```bash
cat ~/README.txt
help
```

- `cat ~/README.txt`: describe el entorno: los repos de `~/repos` y en qué clúster se despliega cada uno.
- `help`: lista las áreas de comandos disponibles (`help kubectl`, `help git`… muestran los de cada una).

### Paso C1: Iniciar sesión y conectar `kubectl`

```bash
az login
az account set --subscription tienda-sub-001
az aks list -o table
az acr repository list -n tiendaregistry
gcloud auth login
gcloud config set project tienda-dev
gcloud container clusters list
kubectl config get-contexts
```

- `az login`: inicia sesión en Azure (simulado; no abre navegador).
- `az account set --subscription tienda-sub-001`: elige la suscripción de trabajo.
- `az aks list -o table`: lista los clústeres AKS.
- `az acr repository list -n tiendaregistry`: lista los repositorios de imágenes del registro `tiendaregistry`.
- `gcloud auth login` y `gcloud config set project tienda-dev`: inicia sesión en Google Cloud y elige el proyecto de dev.
- `gcloud container clusters list`: lista los clústeres GKE del proyecto `tienda-dev`.
- `kubectl config get-contexts`: lista los contextos (clústeres) que `kubectl` conoce; el marcado con `*` es el activo.

✅ **Qué debes ver**

- `az login`: JSON con las suscripciones `tienda-sub-001` (`"isDefault": true`) y `tienda-sandbox`.
- `az account set`: no imprime nada (si no hay error, ha funcionado).
- `az aks list`: `aks-dev`, `aks-pre` y `aks-prod`, todos en `westeurope`, versión `1.29.4`, `Succeeded`.
- `az acr repository list`: `"go-orders"`, `"go-payments"`, `"php-api"`, `"webapp"`.
- `gcloud auth login`: `You are now logged in as [tu-usuario@tienda.example.com].`
- `gcloud container clusters list`: solo `gke-dev` (`europe-west1`, 3 nodos, `RUNNING`): cada entorno de GKE está en su
  propio proyecto.
- `kubectl config get-contexts`: dos contextos, `aks-dev` (con `*`) y `gke-dev`.

Solo los contextos de **dev** vienen configurados. Para **pre** hay que pedir credenciales:

```bash
az aks get-credentials -g rg-tienda-pre -n aks-pre
gcloud container clusters get-credentials gke-pre --region europe-west1 --project tienda-pre
kubectl config get-contexts
kubectl config use-context aks-dev
```

- `az aks get-credentials`: añade el contexto `aks-pre` (clúster `aks-pre` del grupo `rg-tienda-pre`) **y lo activa**.
- `gcloud container clusters get-credentials … --project tienda-pre`: añade el contexto `gke-pre` y lo activa.
  `--project tienda-pre` es necesario porque `gke-pre` está en otro proyecto distinto de `tienda-dev`.
- `kubectl config get-contexts`: ahora hay 4 contextos.
- `kubectl config use-context aks-dev`: **vuelve a dev**. Sin este comando seguirías trabajando sobre `gke-pre`.

✅ **Qué debes ver**: `Merged "aks-pre" as current context…`, `kubeconfig entry generated for gke-pre.`, una tabla con
`aks-dev`, `gke-dev`, `aks-pre` y `gke-pre` (con `*` en `gke-pre`) y por último `Switched to context "aks-dev".` El
indicador vuelve a ser `[aks-dev:default]`.

❌ **Si falla** el comando de `gke-pre` con `ResponseError: code=404 … (pista: el clúster gke-pre está en el proyecto
tienda-pre)`: te has olvidado de `--project tienda-pre`.

> Trabaja siempre en dev. Antes de crear o aplicar nada, mira el indicador o ejecuta `kubectl config current-context`.

### Paso C2: Objetos imperativos (rápidos, para probar)

"Imperativo" significa crear objetos con órdenes directas, sin ficheros. Es rápido para pruebas, pero no queda
registrado en git.

```bash
kubectl config use-context aks-dev
kubectl create namespace tienda-lab
kubectl -n tienda-lab create deployment hola --image=nginx:1.27 --replicas=2
kubectl -n tienda-lab expose deployment hola --port=80 --target-port=80
kubectl -n tienda-lab create configmap hola-config --from-literal=APP_ENV=dev
kubectl -n tienda-lab create secret generic hola-secret --from-literal=DB_PASS=Cambiar-123
kubectl -n tienda-lab get deploy,svc,pods,configmap,secret
```

- `use-context aks-dev`: asegura que trabajas en `aks-dev`.
- `create namespace tienda-lab`: crea el namespace (carpeta lógica dentro del clúster).
- `-n tienda-lab` al principio: todos los comandos siguientes actúan en ese namespace.
- `create deployment hola`: Deployment con la imagen pública `nginx:1.27` y 2 réplicas.
- `expose deployment hola`: Service en el puerto 80 que reenvía al 80 de los pods.
- `create configmap hola-config --from-literal=APP_ENV=dev`: configuración no secreta (clave `APP_ENV`, valor `dev`).
- `create secret generic hola-secret --from-literal=…`: dato secreto (se guarda codificado en base64).
- `get deploy,svc,pods,configmap,secret`: lista varios tipos de objeto a la vez.

✅ **Qué debes ver**: `namespace/tienda-lab created`, `deployment.apps/hola created`, `service/hola exposed`,
`configmap/hola-config created`, `secret/hola-secret created`, y en el `get`:

- `deployment.apps/hola   2/2   2   2`
- `service/hola   ClusterIP   10.0.x.x   <none>   80/TCP`
- dos pods `pod/hola-…   1/1   Running`
- `configmap/hola-config   1` y `secret/hola-secret   Opaque   1` (la columna `DATA` es el número de claves).

❌ **Si falla** con `Error from server (AlreadyExists)`: el objeto ya existe de un intento anterior; sigue adelante.

### Paso C3: Kustomize desde cero (`base` + `overlays`)

Kustomize separa lo común (`base`) de lo que cambia en cada entorno (`overlays/dev`, `overlays/pre`…). Es la
estructura que pide la Guía 1.

**Comprueba antes** que la etiqueta de imagen que vas a usar existe en el registro:

```bash
az acr repository show-tags -n tiendaregistry --repository php-api -o table
```

- `show-tags`: lista las versiones publicadas de la imagen `php-api`.

✅ Debe aparecer `1.9.0` (la lista completa es `1.7.9`, `1.8.0`, `1.8.1`, `1.8.2`, `1.9.0`, `1.9.1`). Si usaras una
etiqueta que no existe, los pods quedarían en `ImagePullBackOff` (es uno de los incidentes que se practican con
`incident list`).

Ahora crea los ficheros. **Copia el bloque entero y pégalo de una vez** en el terminal:

```bash
mkdir -p ~/lab/base ~/lab/overlays/dev
cat > ~/lab/base/deployment.yaml <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api
spec:
  replicas: 1
  selector:
    matchLabels:
      app: api
  template:
    metadata:
      labels:
        app: api
    spec:
      containers:
      - name: api
        image: registry.tienda.io/php-api:1.9.0
        ports:
        - containerPort: 8080
YAML
cat > ~/lab/base/kustomization.yaml <<'YAML'
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
- deployment.yaml
YAML
cat > ~/lab/overlays/dev/kustomization.yaml <<'YAML'
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
namespace: tienda-lab
resources:
- ../../base
replicas:
- name: api
  count: 2
YAML
```

- `mkdir -p ~/lab/base ~/lab/overlays/dev`: crea las carpetas (`-p` crea también las intermedias y no falla si ya
  existen).
- `cat > fichero <<'YAML' … YAML`: es un *heredoc*: escribe en `fichero` todo el texto que hay entre la primera línea y
  la línea que contiene solo `YAML`. Las comillas en `'YAML'` hacen que el texto se copie literalmente.
- `base/deployment.yaml`: el Deployment `api` común a todos los entornos (1 réplica, imagen `php-api:1.9.0`).
- `base/kustomization.yaml`: dice qué ficheros forman la base.
- `overlays/dev/kustomization.yaml`: toma la base (`resources: - ../../base`), la mete en el namespace `tienda-lab` y
  cambia las réplicas de `api` a 2.

✅ **Qué debes ver**: ninguna salida (los `cat >` escriben en ficheros). Si pegas línea a línea, mientras dura cada
heredoc el indicador cambia a `> `.

Revisa lo que se generará y aplícalo:

```bash
kustomize build ~/lab/overlays/dev
kubectl apply -k ~/lab/overlays/dev --dry-run=server
kubectl apply -k ~/lab/overlays/dev
kubectl -n tienda-lab rollout status deployment/api
kubectl -n tienda-lab get pods
```

- `kustomize build`: muestra el YAML final (base + cambios del overlay) sin aplicarlo.
- `kubectl apply -k <carpeta> --dry-run=server`: `-k` aplica una carpeta de Kustomize; `--dry-run=server` hace que el
  clúster valide los objetos **sin guardarlos** (simulacro).
- `kubectl apply -k <carpeta>`: aplica de verdad.
- `rollout status deployment/api`: espera a que el despliegue termine.
- `get pods`: lista los pods del namespace.

✅ **Qué debes ver**

- `kustomize build`: el Deployment `api` con `namespace: tienda-lab`, `replicas: 2` e imagen
  `registry.tienda.io/php-api:1.9.0`.
- `--dry-run=server`: `deployment.apps/api created (server dry run)`.
- `apply`: `deployment.apps/api created`.
- `rollout status`: `deployment "api" successfully rolled out`.
- `get pods`: 2 pods `api-…` y 2 pods `hola-…`, todos `1/1 Running`.

### Paso C4: Manifiesto YAML en GKE (Deployment + Service)

```bash
kubectl config use-context gke-dev
kubectl create namespace tienda-workers
```

- `use-context gke-dev`: cambia al clúster `gke-dev` (el indicador pasa a `[gke-dev:default]`).
- `create namespace tienda-workers`: crea el namespace en `gke-dev`.

✅ `Switched to context "gke-dev".` y `namespace/tienda-workers created`.

Crea el manifiesto (pega el bloque entero). Contiene dos objetos separados por `---`:

```bash
cat > ~/lab/worker.yaml <<'YAML'
apiVersion: apps/v1
kind: Deployment
metadata:
  name: orders-worker
  namespace: tienda-workers
spec:
  replicas: 2
  selector:
    matchLabels:
      app: orders-worker
  template:
    metadata:
      labels:
        app: orders-worker
    spec:
      containers:
      - name: worker
        image: registry.tienda.io/go-orders:2.3.1
        env:
        - name: QUEUE
          value: pedidos
---
apiVersion: v1
kind: Service
metadata:
  name: orders-worker
  namespace: tienda-workers
spec:
  selector:
    app: orders-worker
  ports:
  - port: 80
    targetPort: 8080
YAML
```

- Deployment `orders-worker`: 2 réplicas de `go-orders:2.3.1` (etiqueta existente: compruébalo con
  `az acr repository show-tags -n tiendaregistry --repository go-orders -o table`, que lista `2.2.0`, `2.3.0` y `2.3.1`),
  con la variable de entorno `QUEUE=pedidos`.
- Service `orders-worker`: envía el tráfico del puerto 80 al 8080 de los pods con la etiqueta `app: orders-worker`.

Valídalo y aplícalo:

```bash
kubectl apply -f ~/lab/worker.yaml --dry-run=server
kubectl apply -f ~/lab/worker.yaml
kubectl -n tienda-workers get deploy,svc,pods -o wide
```

- `apply -f <fichero>`: aplica un fichero YAML (con `-k` sería una carpeta de Kustomize).
- `-o wide`: añade columnas (imagen, selector, nodo e IP de cada pod).

✅ **Qué debes ver**

- Dry run: `deployment.apps/orders-worker created (server dry run)` y `service/orders-worker created (server dry run)`.
- Apply: las mismas dos líneas sin `(server dry run)`.
- `get`: `deployment.apps/orders-worker 2/2` con `IMAGES registry.tienda.io/go-orders:2.3.1`; `service/orders-worker
  ClusterIP … 80/TCP`; dos pods `orders-worker-…  1/1  Running` en nodos `gke-gke-dev-default-pool-…`.

### Paso C5: Tareas programadas

Sigues en `gke-dev`.

```bash
kubectl -n tienda-workers create job migracion --image=busybox -- echo migrando
kubectl -n tienda-workers create cronjob limpieza --image=busybox --schedule="0 3 * * *" -- echo limpiar
kubectl -n tienda-workers get jobs,cronjobs
```

- `create job migracion`: tarea que se ejecuta una sola vez. Lo que va después de `--` es el comando del contenedor
  (`echo migrando`).
- `create cronjob limpieza`: tarea periódica. `--schedule="0 3 * * *"` es formato cron: minuto 0, hora 3, todos los
  días (cada día a las 03:00).
- `get jobs,cronjobs`: lista ambos.

✅ **Qué debes ver**: `job.batch/migracion created`, `cronjob.batch/limpieza created`, y en el `get`:
`job.batch/migracion   Complete   1/1` y `cronjob.batch/limpieza   0 3 * * *   …   False   0` (`SUSPEND False` = activo).

### Paso C6: Revisar los servicios de datos de cada clúster

```bash
helm list -A
kubectl -n data get pods
kubectl config use-context aks-dev
helm list -A
kubectl -n data get pods
```

- `helm list -A`: lista las aplicaciones instaladas con Helm (gestor de paquetes de Kubernetes) en todos los
  namespaces (`-A`) del contexto activo.
- `kubectl -n data get pods`: pods del namespace `data`, donde están las bases de datos y colas.
- Los dos primeros comandos se ejecutan en `gke-dev` (sigues ahí desde C4); después cambias a `aks-dev` y repites.

✅ **Qué debes ver**

- En `gke-dev`: `helm list -A` muestra `rabbitmq` (namespace `data`, revisión `3`, chart `rabbitmq-14.0.1`) y `mongodb`
  (revisión `2`); en `data` hay dos pods: `mongodb-0` y `rabbitmq-0`.
- En `aks-dev`: `helm list -A` muestra `ingress-nginx`, `cert-manager`, `kube-prometheus-stack` y `loki` (entrada web,
  certificados y observabilidad); en `data` hay dos pods: `mysql-0` y `redis-0` (no aparecen en `helm list`).

Son los servicios de datos de la Guía 1 dentro de los clústeres: RabbitMQ y MongoDB en GKE, MySQL y Redis en AKS.

### Paso C7: Comprobar

```bash
kubectl config get-contexts
kubectl get ns
progress
```

- `config get-contexts`: contextos configurados.
- `get ns`: namespaces del clúster activo (`aks-dev`).
- `progress`: tu progreso en el terminal (comandos usados por área, incidentes y tareas).

✅ **Qué debes ver**: 4 contextos con `*` en `aks-dev`; en `get ns`, entre otros, `backend`, `data`, `monitoring`, `web`
y tu `tienda-lab` en estado `Active`; `progress` muestra `Progreso de tu-usuario (sre)` y una tabla de cobertura por
área.

Para seguir practicando con incidentes realistas: `incident list`.

---

**Siguiente**: [Guía 7: editar el entorno por línea de comandos](guia07-cli-editar-entorno.md)
