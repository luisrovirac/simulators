# Guía 3 · Google Cloud: crear el entorno paso a paso (consola)

Esta guía lleva a la práctica la **Guía 2 de Google Cloud** de `guia01.md` dentro del área **Google Cloud** de la
plataforma. Vas a montar, solo con la consola, el entorno "Tienda" sobre **GKE** (Kubernetes gestionado por Google).

## Qué vas a conseguir

Al terminar tendrás, dentro del proyecto `tienda-plataforma-dev`:

- 7 APIs más habilitadas (además de las que trae el proyecto).
- Una red privada `vpc-tienda` con una subred y 3 reglas de firewall.
- Un repositorio de imágenes `apps` con 3 imágenes (`go-orders`, `go-payments`, `web`).
- Una cuenta de servicio `sa-gke-apps` con 3 roles.
- Un clúster `gke-tienda-dev` con 2 cargas de trabajo y 2 servicios.
- Una base de datos MySQL (`sql-tienda-dev`), un Redis (`redis-tienda-dev`) y una cola de mensajes (`pedidos`).
- 3 secretos, un activador de CI, 1 canal de notificación, 2 alertas, 1 panel y 1 receptor de registros.

## Requisitos

- Tener una cuenta en la plataforma e iniciar sesión.
- Nada más: todo es simulado. No se crea nada en Google Cloud real, pero lo que hagas se guarda en tu cuenta y al
  volver sigue ahí.

## Cómo se usa la consola (léelo una vez)

- **Abrir el simulador**: en el menú lateral de la plataforma, haz clic en **Google Cloud**. La primera vez se crean
  dos proyectos de ejemplo: `My First Project` (`my-first-project-42`) y `Sandbox` (`sandbox-project-2026`). No los
  usarás en esta guía.
- **Idioma**: la guía usa los textos en español. Si la consola aparece en inglés, haz clic en **⋮** (arriba a la
  derecha) → **Español**.
- **Menú de navegación (☰)**: es el botón de tres rayas arriba a la izquierda. Abre la lista de productos agrupados por
  categorías (Computación, Bases de datos, Redes…). Al hacer clic en un producto se abre su página y aparece a la
  izquierda una **barra lateral** con sus secciones (por ejemplo, en **Red de VPC**: *Redes de VPC*, *Subredes*,
  *Firewall*…).
- **Crear**: cada lista tiene arriba un botón **Crear …** (por ejemplo **Crear subred**). Al final de cada formulario
  hay tres botones: **Crear**, **Cancelar** y **Código equivalente**.
- **Secciones plegadas**: algunos formularios tienen secciones que se abren y cierran al hacer clic en su título. Las
  secciones **Protección de datos** y **Opciones avanzadas** empiezan **cerradas**; cuando la guía te pida un campo de
  esas secciones, haz clic primero en el título de la sección para desplegarla.
- **Tipos de campo**:
  - *Lista desplegable*: elige el valor exacto que indica la guía.
  - *Casilla / interruptor*: "activado" = marcado, "desactivado" = sin marcar.
  - *Lista de valores* (por ejemplo **Rangos IPv4 de origen**): escribe los valores separados por comas, p. ej.
    `tcp:80, tcp:443`. Borra antes el valor que trae el campo.
  - *Etiquetas* y *Variables de entorno*: pares `clave=valor` separados por comas, p. ej. `proyecto=tienda, entorno=dev`.
  - *Casillas múltiples* (por ejemplo **Roles** o **Gráficos**): marca exactamente las que indica la guía y desmarca
    las demás.
- **Abrir un recurso**: en una lista, haz clic en el **nombre** del recurso (texto azul). Se abre su página de
  detalles con los botones **Editar**, las acciones del recurso y **Borrar**.
- **Código equivalente**: muestra el comando `gcloud` que crearía el mismo recurso. Si quieres, cópialo con
  **Copiar**: te servirá en la [Guía 6](guia06-cli-crear-entorno.md).
- **Estados**: algunos recursos muestran primero un estado con un círculo girando (por ejemplo `PROVISIONING`) y a
  los pocos segundos pasan al estado final (por ejemplo `RUNNING`). Si no cambia, pulsa **Actualizar** en la lista.

## Nombres que vas a usar

| Pieza | Nombre |
| :--- | :--- |
| Proyecto | ID `tienda-plataforma-dev`, nombre `Tienda dev` |
| Región | `europe-west1` |
| Red VPC y subred | `vpc-tienda` / `snet-gke-euw1` (`10.30.0.0/20`) |
| Reglas de firewall | `vpc-tienda-allow-internal`, `vpc-tienda-allow-health-checks`, `vpc-tienda-deny-ssh` |
| Repositorio de imágenes | `apps` (Docker, `europe-west1`) |
| Imágenes | `go-orders`, `go-payments`, `web` |
| Cuenta de servicio | `sa-gke-apps` (`sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com`) |
| Clúster GKE | `gke-tienda-dev` |
| Cargas de trabajo y servicios | `go-orders`, `web` (espacio de nombres `microservices`) |
| Cloud SQL (MySQL) | instancia `sql-tienda-dev`, base de datos `tienda`, usuario `app` |
| Memorystore (Redis) | `redis-tienda-dev` |
| Pub/Sub | tema `pedidos`, suscripción `pedidos-worker` |
| Secretos | `mysql-app-password`, `redis-auth`, `api-key` |
| Activador de Cloud Build | `ci-go-orders` |
| Observabilidad | canal `email-sre`, alertas `sql-cpu-alta` y `pubsub-backlog`, panel `tienda-dev`, receptor `errores-a-bigquery` |

Contraseñas y valores de ejemplo (son ficticios; úsalos tal cual para que las guías 3 y 5 coincidan):

| Para | Valor |
| :--- | :--- |
| Contraseña root de MySQL | `Root-Tienda-123` |
| Contraseña del usuario `app` de MySQL | `App-Tienda-123` |
| Valor del secreto `redis-auth` | `Redis-Tienda-123` |
| Valor del secreto `api-key` | `tienda-dev-api-key-0001` |

**Etiquetas (*labels*)**: son pares `clave=valor` que se ponen a los recursos para clasificarlos (por proyecto,
entorno, equipo…) y luego filtrar o repartir costes. En esta guía usarás `proyecto=tienda, entorno=dev`.

---

## Paso 1: Crear el proyecto

**Por qué**: en Google Cloud todo recurso vive dentro de un **proyecto**. Separar el entorno en su propio proyecto
permite controlar permisos, APIs y costes de forma independiente.

1. En la barra superior, haz clic en el **selector de proyecto** (el botón con el nombre del proyecto actual, a la
   derecha del logo de Google Cloud). Se abre la ventana **Selecciona un proyecto**.
2. En esa ventana, haz clic en **Proyecto nuevo** (arriba a la derecha).
3. En el formulario **Proyecto nuevo**, rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre del proyecto | `Tienda dev` |
   | ID del proyecto | `tienda-plataforma-dev` (borra el ID sugerido y escribe este) |
   | Organización / Ubicación | `No organization` (por defecto) |
   | Etiquetas | `proyecto=tienda, entorno=dev` |

4. Haz clic en **Crear**. La consola te lleva a la página **Administrar recursos** y muestra un aviso abajo con el
   botón **Seleccionar proyecto**.
5. Haz clic en **Seleccionar proyecto** en el aviso. Si el aviso ya ha desaparecido, haz clic en el nombre
   `Tienda dev` en la lista de **Administrar recursos**.

✅ **Comprueba**: el selector de proyecto de la barra superior muestra **Tienda dev**, y en **Administrar recursos** la
fila `Tienda dev` tiene la marca `actual` y las etiquetas `proyecto: tienda` y `entorno: dev`. Todo lo que crees a
partir de ahora irá a este proyecto.

❌ **Si no lo ves**:
- Error *"El ID del proyecto debe tener entre 6 y 30 letras minúsculas, dígitos o guiones, comenzar con una letra y
  no terminar con guion"*: revisa que el ID sea exactamente `tienda-plataforma-dev`, en minúsculas y sin espacios.
- Error *"El ID de proyecto "tienda-plataforma-dev" ya está en uso"*: ya lo creaste antes. Ábrelo con el selector de proyecto en lugar de
  crearlo otra vez.

> Al crear el proyecto, el simulador ya habilita la **Compute Engine API** y crea una red llamada `default` con 4
> reglas de firewall (`default-allow-…`). No la uses: en el Paso 3 crearás tu propia red.

## Paso 2: Habilitar las APIs

**Por qué**: cada producto de Google Cloud se activa por proyecto habilitando su **API**. Si abres un producto cuya API
no está habilitada, la consola muestra el texto *"Para usar este producto, habilita la API:"* seguido del nombre de la
API y un botón
**Habilitar**, y no deja crear nada.

Un proyecto nuevo del simulador trae 9 APIs habilitadas: BigQuery, Cloud Storage, Cloud Logging, Cloud Monitoring,
Cloud Resource Manager, Service Usage, IAM, Cloud Billing y Compute Engine (esta última se usa para la red VPC y el
firewall). Te faltan las 7 de la tabla.

1. Abre el menú ☰ → en la categoría **Administración**, haz clic en **APIs y servicios**.
2. En la barra lateral, haz clic en **Biblioteca**. Se abre **Biblioteca de APIs**.
3. Para **cada fila** de la tabla siguiente, haz estas cuatro acciones:
   1. En el cuadro **Buscar APIs y servicios**, borra lo que haya, escribe el valor de la columna *Escribe en el
      buscador* y pulsa **Enter**.
   2. Haz clic en la tarjeta cuyo título es el de la columna *Tarjeta*.
   3. Haz clic en **Habilitar**. El botón muestra *Habilitando…* y aparece el aviso *API habilitada:* seguido del nombre de la API (por
      ejemplo, en la primera fila, *API habilitada: container.googleapis.com*).
   4. Haz clic en la flecha **←** (arriba a la izquierda, junto al título) para volver a la biblioteca.

   | Escribe en el buscador | Tarjeta | Para qué la necesitas |
   | :--- | :--- | :--- |
   | `container.googleapis.com` | Kubernetes Engine API | Clúster GKE (Paso 6) |
   | `artifactregistry.googleapis.com` | Artifact Registry API | Repositorio de imágenes (Paso 4) |
   | `sqladmin.googleapis.com` | Cloud SQL Admin API | MySQL (Paso 7) |
   | `redis.googleapis.com` | Google Cloud Memorystore for Redis API | Redis (Paso 7) |
   | `pubsub.googleapis.com` | Cloud Pub/Sub API | Mensajería (Paso 7) |
   | `secretmanager.googleapis.com` | Secret Manager API | Secretos (Paso 8) |
   | `cloudbuild.googleapis.com` | Cloud Build API | CI/CD (Paso 9) |

4. En la barra lateral, haz clic en **APIs y servicios habilitados**.

✅ **Comprueba**: la lista **APIs y servicios habilitados** tiene **16 filas**, todas con estado `ENABLED`: las 9 que traía
el proyecto más las 7 de la tabla. En la tarjeta de cada API habilitada de la biblioteca aparece *API habilitada*.

❌ **Si no lo ves**: si faltan APIs, comprueba que el selector de proyecto muestra **Tienda dev** (si estabas en otro
proyecto, las habilitaste allí) y repite las filas que falten.

## Paso 3: Red VPC, subred y firewall

**Por qué**: una **VPC** (*Virtual Private Cloud*) es tu red privada dentro de Google Cloud; los nodos del clúster, la
base de datos y Redis se comunicarán por ella sin salir a Internet. Una **subred** es un trozo de esa red en una
región, definido por un rango **CIDR** (una forma de escribir un rango de IPs: `10.30.0.0/20` son las 4096
direcciones de `10.30.0.0` a `10.30.15.255`). El **firewall** decide qué tráfico entra o sale.

### 3.1 Crear la red

1. Abre el menú ☰ → en **Redes**, haz clic en **Red de VPC**.
2. En la barra lateral, haz clic en **Redes de VPC**.
3. Haz clic en **Crear red de VPC** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `vpc-tienda` | |
   | Modo de creación de subredes | `custom` | Tú decides qué subredes y rangos hay (`auto` crea una en cada región) |
   | Modo de enrutamiento dinámico | `REGIONAL` | Solo usas una región |
   | Unidad máxima de transmisión (MTU) | `1460` (por defecto) | |
   | Configurar rango interno IPv6 ULA | desactivado (por defecto) | No usas IPv6 |
   | Descripción | `Red del entorno Tienda dev` | |

4. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Redes de VPC** muestra `default` y `vpc-tienda` (modo `custom`, `REGIONAL`, MTU `1460`).

### 3.2 Crear la subred

1. En la barra lateral de **Red de VPC**, haz clic en **Subredes**.
2. Haz clic en **Crear subred** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `snet-gke-euw1` | |
   | Red | `vpc-tienda` (cambia el valor `default`) | |
   | Región | `europe-west1` | |
   | Rango IPv4 | `10.30.0.0/20` | 4096 direcciones para nodos y servicios |
   | Tipo de pila IP | `IPV4_ONLY` (por defecto) | |
   | Acceso privado a Google | activado | Los nodos llegan a las APIs de Google sin tener IP pública |
   | Registros de flujo | activado | Guarda un registro del tráfico de red, útil para diagnosticar |

3. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Subredes** muestra `snet-gke-euw1` con red `vpc-tienda`, región `europe-west1`, rango
`10.30.0.0/20` y puerta de enlace `10.30.0.1`.

❌ **Si no lo ves**: el error *"Rango IPv4" tiene un formato no válido* indica que el rango está mal escrito (debe ser
exactamente `10.30.0.0/20`).

### 3.3 Crear las tres reglas de firewall

Cada regla tiene una **prioridad**: el número más bajo gana. Por eso la regla que bloquea SSH (`900`) se aplica antes
que las que permiten tráfico (`1000`).

1. En la barra lateral de **Red de VPC**, haz clic en **Firewall**.
2. Haz clic en **Crear regla de firewall** y rellena la **primera regla** (tráfico interno entre los recursos de la
   subred):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `vpc-tienda-allow-internal` |
   | Red | `vpc-tienda` |
   | Dirección del tráfico | `INGRESS` |
   | Acción en caso de coincidencia | `allow` |
   | Prioridad | `1000` |
   | Destinos | `All instances in the network` (por defecto) |
   | Rangos IPv4 de origen | `10.30.0.0/20` (borra `0.0.0.0/0`) |
   | Protocolos y puertos | `tcp:0-65535, udp:0-65535, icmp` (borra `tcp:22`) |
   | Registros | desactivado |
   | Inhabilitada | desactivado |
   | Descripción | `Trafico interno de la subred` |

3. Haz clic en **Crear**. Vuelves a la lista **Firewall**.
4. Haz clic en **Crear regla de firewall** y rellena la **segunda regla** (permite las comprobaciones de salud de los
   balanceadores de Google, que vienen siempre de estos dos rangos):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `vpc-tienda-allow-health-checks` |
   | Red | `vpc-tienda` |
   | Dirección del tráfico | `INGRESS` |
   | Acción en caso de coincidencia | `allow` |
   | Prioridad | `1000` |
   | Destinos | `All instances in the network` (por defecto) |
   | Rangos IPv4 de origen | `35.191.0.0/16, 130.211.0.0/22` |
   | Protocolos y puertos | `tcp:80, tcp:443` |
   | Registros | desactivado |
   | Inhabilitada | desactivado |
   | Descripción | `Health checks de los balanceadores de Google` |

5. Haz clic en **Crear**.
6. Haz clic en **Crear regla de firewall** y rellena la **tercera regla** (bloquea SSH desde cualquier sitio):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `vpc-tienda-deny-ssh` |
   | Red | `vpc-tienda` |
   | Dirección del tráfico | `INGRESS` |
   | Acción en caso de coincidencia | `deny` |
   | Prioridad | `900` |
   | Destinos | `All instances in the network` (por defecto) |
   | Rangos IPv4 de origen | `0.0.0.0/0` (el valor por defecto) |
   | Protocolos y puertos | `tcp:22` (el valor por defecto) |
   | Registros | desactivado |
   | Inhabilitada | desactivado |
   | Descripción | `Sin SSH desde Internet` |

7. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Firewall** muestra las 4 reglas `default-allow-…` de la red `default` y tus 3 reglas de
`vpc-tienda`. Escribe `vpc-tienda` en el cuadro **Filtrar** para ver solo las tuyas.

## Paso 4: Artifact Registry (repositorio de imágenes)

**Por qué**: Artifact Registry guarda las imágenes Docker de tus aplicaciones. El pipeline de CI hará `docker push`
aquí y el clúster descargará las imágenes desde aquí.

### 4.1 Crear el repositorio

1. Abre el menú ☰ → en **CI/CD e integración**, haz clic en **Artifact Registry**.
2. En la barra lateral, haz clic en **Repositorios**.
3. Haz clic en **Crear repositorio** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `apps` |
   | Formato | `Docker` |
   | Modo | `Standard` |
   | Ubicación | `europe-west1` (cambia `us-central1`) |
   | Etiquetas de imagen inmutables | desactivado (por defecto) |
   | Políticas de limpieza | `Delete artifacts` (por defecto) |
   | Análisis de vulnerabilidades | activado (por defecto) |
   | Descripción | `Imagenes Docker de la Tienda` |
   | Etiquetas (en **Opciones avanzadas**) | `proyecto=tienda, entorno=dev` |

4. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Repositorios** muestra `apps` con **URL del repositorio**
`europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps`. Esa URL es el destino del `docker push` del pipeline y el
prefijo de las imágenes del clúster.

❌ **Si no lo ves**: si la página muestra *"Para usar este producto, habilita la API: artifactregistry.googleapis.com"*,
no hiciste esa fila del Paso 2. Pulsa **Habilitar** ahí mismo.

### 4.2 Registrar las tres imágenes

En la consola real las imágenes aparecen al hacer `docker push`; en el simulador las registras con un formulario.

1. En la barra lateral de **Artifact Registry**, haz clic en **Imágenes / paquetes**.
2. Para **cada fila** de la tabla siguiente: haz clic en **Crear imagen**, rellena los campos con los valores de la
   fila y haz clic en **Crear**.

   | Nombre | Repositorio | Etiquetas | Tamaño virtual (MB) |
   | :--- | :--- | :--- | :--- |
   | `go-orders` | `apps` | `1.0.0, latest` | `120` (por defecto) |
   | `go-payments` | `apps` | `1.0.0, latest` | `120` (por defecto) |
   | `web` | `apps` | `1.0.0, latest` | `120` (por defecto) |

✅ **Comprueba**: la lista **Imágenes / paquetes** muestra `go-orders`, `go-payments` y `web`, cada una con las etiquetas
`1.0.0` y `latest` y un **Resumen** que empieza por `sha256:`.

## Paso 5: Cuenta de servicio e IAM

**Por qué**: una **cuenta de servicio** es una identidad para programas, no para personas. Los pods del clúster la usarán
mediante **Workload Identity** (un mecanismo de GKE que permite a un pod actuar como una cuenta de servicio de Google sin
guardar claves JSON en el clúster). Con **IAM** le das solo los permisos que necesita (principio de **mínimo
privilegio**: nada de `roles/owner` ni `roles/editor`).

### 5.1 Crear la cuenta de servicio

1. Abre el menú ☰ → en **Seguridad e identidad**, haz clic en **IAM y administración**.
2. En la barra lateral, haz clic en **Cuentas de servicio**.
3. Haz clic en **Crear cuenta de servicio** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | ID de la cuenta de servicio | `sa-gke-apps` |
   | Nombre de la cuenta de servicio | `Apps de GKE` |
   | Descripción | `Identidad de los pods via Workload Identity` |

4. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Cuentas de servicio** muestra `sa-gke-apps` con estado `ENABLED` y **Correo electrónico**
`sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com`.

### 5.2 Darle permisos (roles)

1. En la barra lateral de **IAM y administración**, haz clic en **IAM**. Verás una fila con tu usuario y el rol
   `roles/owner` (es el creador del proyecto).
2. Haz clic en **Otorgar acceso** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Principales nuevas | `sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com` |
   | Tipo de principal | `serviceAccount` |
   | Roles | marca **solo** estas 3 casillas (y **desmarca** `roles/viewer`, que viene marcada) |
   | Condición de IAM (CEL, opcional) | vacío |

   Los 3 roles y para qué sirven:

   | Rol | Permite |
   | :--- | :--- |
   | `roles/artifactregistry.reader` | Descargar imágenes del repositorio `apps` |
   | `roles/secretmanager.secretAccessor` | Leer el valor de los secretos del Paso 8 |
   | `roles/cloudsql.client` | Conectarse a la instancia de Cloud SQL |

3. Haz clic en **Crear**.

✅ **Comprueba**: la lista **IAM** muestra la fila `sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com`, tipo
`serviceAccount`, con exactamente los 3 roles anteriores.

❌ **Si no lo ves**: si la fila muestra también `roles/viewer`, haz clic en el nombre de la fila → **Editar** →
desmarca `roles/viewer` → **Guardar**.

## Paso 6: Clúster GKE, cargas de trabajo y servicios

**Por qué**: el clúster GKE es donde se ejecutan los microservicios en contenedores. Una **carga de trabajo**
(*Deployment*) dice qué imagen ejecutar y cuántas copias (**réplicas**). Un **servicio** da una dirección estable a esas
réplicas: **ClusterIP** = solo accesible desde dentro del clúster; **LoadBalancer** = crea una IP pública para entrar
desde Internet.

### 6.1 Crear el clúster

1. Abre el menú ☰ → en **Computación**, haz clic en **Kubernetes Engine**.
2. En la barra lateral, haz clic en **Clústeres**.
3. Haz clic en **Crear clúster** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `gke-tienda-dev` | |
   | Modo | `Standard` (cambia `Autopilot`) | Controlas los nodos tú (en *Autopilot* los gestiona Google) |
   | Ubicación | `europe-west1` (la región, no una zona como `europe-west1-b`) | Clúster regional: el plano de control se replica en 3 zonas |
   | Canal de versiones | `regular` (por defecto) | Actualizaciones ya probadas |
   | Versión del plano de control | `1.32.6-gke.200` (cambia `1.33.2-gke.100`) | Una por debajo de la última: así practicarás el upgrade en la Guía 5 |
   | Cantidad de nodos | `3` (por defecto) | Aparece al elegir `Standard` |
   | Tipo de máquina | `e2-standard-4` (cambia `e2-medium`) | 4 vCPU y 16 GB por nodo |
   | Red | `vpc-tienda` (cambia `default`) | La red del Paso 3 |
   | Clúster privado | desactivado (por defecto) | En dev los nodos pueden tener IP pública |
   | Workload Identity | activado (por defecto) | Los pods usan `sa-gke-apps` sin claves JSON |
   | Etiquetas (en **Opciones avanzadas**) | `proyecto=tienda, entorno=dev` | |

   La tarjeta **Estimación mensual** de la derecha debe mostrar unos **366,49 US$**.
4. Haz clic en **Crear**.

✅ **Comprueba**: en la lista **Clústeres**, `gke-tienda-dev` aparece con estado `PROVISIONING` (círculo girando) y a los
pocos segundos pasa a `RUNNING`, con modo `Standard`, ubicación `europe-west1`, versión `1.32.6-gke.200`, `3` nodos y
una IP en la columna **Extremo**.

❌ **Si no lo ves**: el error *"Red": el recurso "vpc-tienda" no existe* significa que no terminaste el Paso 3.1 en este
proyecto.

### 6.2 Crear las dos cargas de trabajo

1. En la barra lateral de **Kubernetes Engine**, haz clic en **Cargas de trabajo**.
2. Haz clic en **Crear carga de trabajo** y rellena la carga **`go-orders`** (microservicio de pedidos):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `go-orders` |
   | Clúster | `gke-tienda-dev` |
   | Espacio de nombres | `microservices` (borra `default`) |
   | Tipo | `Deployment` (por defecto) |
   | Imagen de contenedor | `europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/go-orders:1.0.0` (borra `nginx:latest`) |
   | Réplicas | `2` (cambia `3`) |
   | Variables de entorno | `APP_ENV=dev` |
   | Manifiesto YAML (opcional) | vacío |

   Un **espacio de nombres** (*namespace*) es una carpeta lógica dentro del clúster para agrupar recursos.
3. Haz clic en **Crear**.
4. Haz clic en **Crear carga de trabajo** y rellena la carga **`web`** (la aplicación web de la tienda):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `web` |
   | Clúster | `gke-tienda-dev` |
   | Espacio de nombres | `microservices` (borra `default`) |
   | Tipo | `Deployment` (por defecto) |
   | Imagen de contenedor | `europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/web:1.0.0` (borra `nginx:latest`) |
   | Réplicas | `2` (cambia `3`) |
   | Variables de entorno | `APP_ENV=dev` |
   | Manifiesto YAML (opcional) | vacío |

5. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Cargas de trabajo** muestra `go-orders` y `web`, las dos con estado `OK`, clúster
`gke-tienda-dev`, espacio de nombres `microservices`, tipo `Deployment` y `2` réplicas.

### 6.3 Crear los dos servicios

1. En la barra lateral de **Kubernetes Engine**, haz clic en **Servicios e Ingress**.
2. Haz clic en **Crear servicio** y rellena el servicio **`go-orders`** (interno: solo lo llaman otros pods):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `go-orders` |
   | Clúster | `gke-tienda-dev` |
   | Espacio de nombres | `microservices` (borra `default`) |
   | Tipo | `ClusterIP` (por defecto) |
   | Selector | `app=go-orders` (borra `app=web`) |
   | Puerto | `80` (por defecto) |
   | Puerto de destino | `8080` (por defecto) |

   El **selector** indica a qué pods envía tráfico el servicio; el **puerto** es el que se llama desde fuera del
   servicio y el **puerto de destino**, aquel en el que escucha el contenedor.
3. Haz clic en **Crear**.
4. Haz clic en **Crear servicio** y rellena el servicio **`web`** (público: lo usan los clientes desde Internet):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `web` |
   | Clúster | `gke-tienda-dev` |
   | Espacio de nombres | `microservices` (borra `default`) |
   | Tipo | `LoadBalancer` |
   | Selector | `app=web` (por defecto) |
   | Puerto | `80` (por defecto) |
   | Puerto de destino | `8080` (por defecto) |

5. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Servicios e Ingress** muestra:
- `go-orders`, tipo `ClusterIP`, con una IP interna (empieza por `10.`) en la columna **Extremos**.
- `web`, tipo `LoadBalancer`, con una IP pública seguida de `:80` en **Extremos**.

Además, si haces clic en el nombre `gke-tienda-dev` en **Clústeres**, al final de la página verás las secciones
**Cargas de trabajo (2)** y **Servicios e Ingress (2)**.

> La estructura `base` + `overlays` de Kustomize y `kubectl apply -k` se practican en la
> [Guía 6](guia06-cli-crear-entorno.md) (área **Comandos**), porque son idénticos en AKS y GKE.

## Paso 7: Servicios de datos

**Por qué**: la tienda necesita una base de datos relacional (pedidos, clientes), una caché (sesiones) y una cola de
mensajes (procesar pedidos en segundo plano). Así se corresponden las piezas de la Guía 1 con este simulador:

| Necesidad (Guía 1) | Recurso en el simulador |
| :--- | :--- |
| MySQL | **Cloud SQL** con `MYSQL_8_0` |
| Redis | **Memorystore** (instancias de Redis) |
| RabbitMQ | **Pub/Sub** (en GKE real se usaría RabbitMQ Cluster Operator; se practica en el área **Comandos**) |
| MongoDB | No hay producto gestionado de Google (se usa MongoDB Atlas). Alternativa documental: **Firestore** (no se crea en esta guía) |

### 7.1 Crear la instancia de Cloud SQL

1. Abre el menú ☰ → en **Bases de datos**, haz clic en **Cloud SQL**.
2. En la barra lateral, haz clic en **Instancias**.
3. Haz clic en **Crear instancia** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `sql-tienda-dev` | |
   | Versión de la base de datos | `MYSQL_8_0` (cambia `MYSQL_8_4`) | |
   | Edición de Cloud SQL | `ENTERPRISE` (por defecto) | |
   | Contraseña (root / postgres) | `Root-Tienda-123` | Contraseña del usuario `root` de MySQL |
   | Región | `europe-west1` (cambia `us-central1`) | Misma región que el clúster |
   | Disponibilidad zonal | `ZONAL` (por defecto) | Una sola zona: suficiente en dev |
   | Sección **Configuración de la máquina** → Configuración de máquina | `db-custom-2-8192` | 2 vCPU y 8 GB |
   | Sección **Configuración de la máquina** → Tipo de almacenamiento | `SSD` (por defecto) | |
   | Sección **Configuración de la máquina** → Capacidad de almacenamiento (GB) | `20` (cambia `10`) | |
   | Sección **Configuración de la máquina** → Aumento automático de almacenamiento | activado (por defecto) | Crece solo si se llena |
   | Sección **Conexiones** → IP pública | **desactivado** (viene activado) | La base de datos no debe ser accesible desde Internet |
   | Sección **Conexiones** → IP privada | **activado** | Acceso desde la VPC |
   | Sección **Conexiones** → Redes autorizadas (CIDR) | vacío | Solo hacen falta con IP pública |
   | Sección **Protección de datos** → Copias de seguridad diarias automáticas | activado (por defecto) | |
   | Sección **Protección de datos** → Recuperación de un momento determinado | activado (por defecto) | Permite volver a cualquier minuto reciente |
   | Sección **Protección de datos** → Protección contra eliminación | activado (por defecto) | Impide borrarla por error |
   | Sección **Opciones avanzadas** → Etiquetas | `proyecto=tienda, entorno=dev` | |

   La tarjeta **Estimación mensual** debe mostrar unos **106,80 US$**.
4. Haz clic en **Crear**.

✅ **Comprueba**: en la lista **Instancias**, `sql-tienda-dev` aparece con estado `PENDING_CREATE` y a los pocos segundos
pasa a `RUNNABLE`, con versión `MYSQL_8_0`, disponibilidad `ZONAL` y máquina `db-custom-2-8192`.

### 7.2 Crear la base de datos `tienda` y el usuario `app`

1. En la lista **Instancias**, haz clic en el nombre `sql-tienda-dev`. Al final de la página de detalles verás las
   secciones **Bases de datos (0)**, **Usuarios (0)** y **Copias de seguridad (0)**.
2. En la sección **Bases de datos (0)**, haz clic en **Agregar** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `tienda` |
   | Instancia | `sql-tienda-dev` (ya viene puesta) |
   | Conjunto de caracteres | `utf8mb4` (por defecto; admite cualquier carácter, incluidos emojis) |
   | Intercalación | `default` (por defecto) |

3. Haz clic en **Crear**. Vuelves a la lista **Bases de datos**.
4. En la barra lateral de **Cloud SQL**, haz clic en **Instancias** y luego en el nombre `sql-tienda-dev`.
5. En la sección **Usuarios (0)**, haz clic en **Agregar** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `app` |
   | Instancia | `sql-tienda-dev` (ya viene puesta) |
   | Autenticación | `Built-in` (por defecto) |
   | Contraseña | `App-Tienda-123` |
   | Nombre de host | `%` (por defecto; significa "desde cualquier host") |

6. Haz clic en **Crear**.

✅ **Comprueba**: en la página de detalles de `sql-tienda-dev` (☰ → **Cloud SQL** → **Instancias** → clic en
`sql-tienda-dev`) aparecen **Bases de datos (1)** con `tienda` y **Usuarios (1)** con `app`.

### 7.3 Crear la instancia de Memorystore (Redis)

1. Abre el menú ☰ → en **Bases de datos**, haz clic en **Memorystore**.
2. En la barra lateral, haz clic en **Instancias de Redis**.
3. Haz clic en **Crear instancia** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `redis-tienda-dev` | |
   | Nivel | `BASIC` (por defecto) | Sin réplica: suficiente en dev (`STANDARD_HA` tiene réplica) |
   | Capacidad (GB) | `1` (por defecto) | |
   | Región | `europe-west1` (cambia `us-central1`) | |
   | Versión | `REDIS_7_0` (cambia `REDIS_7_2`) | Una por debajo de la última: la actualizarás en la Guía 5 |
   | Red | `vpc-tienda` (cambia `default`) | Redis solo es accesible desde la VPC |
   | Habilitar AUTH | activado | Exige contraseña para conectarse |
   | Encriptación en tránsito | activado | Cifra el tráfico entre la app y Redis |

   La tarjeta **Estimación mensual** debe mostrar **35,00 US$**.
4. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Instancias de Redis** muestra `redis-tienda-dev` con estado `CREATING` y a los pocos segundos
`READY`, nivel `BASIC`, `1` GB, versión `REDIS_7_0` y una IP interna en **Extremo principal**.

### 7.4 Crear el tema y la suscripción de Pub/Sub

Un **tema** (*topic*) es el buzón donde se publican los mensajes (aquí, "pedido creado"); una **suscripción** es la
cola de la que un consumidor (el *worker*) lee esos mensajes.

1. Abre el menú ☰ → en **Analítica**, haz clic en **Pub/Sub**.
2. En la barra lateral, haz clic en **Temas**.
3. Haz clic en **Crear tema** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `pedidos` | |
   | Agregar una suscripción predeterminada | **desactivado** (viene activado) | Crearás tu propia suscripción con nombre y opciones |
   | Retención de mensajes | `7 days` | El tema guarda los mensajes 7 días aunque ya se hayan leído |
   | Usar un esquema | desactivado (por defecto) | |
   | Encriptación | `Google-managed` (por defecto) | |
   | Etiquetas (en **Opciones avanzadas**) | `proyecto=tienda, entorno=dev` | |

4. Haz clic en **Crear**.
5. En la barra lateral de **Pub/Sub**, haz clic en **Suscripciones**.
6. Haz clic en **Crear suscripción** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `pedidos-worker` | |
   | Tema de Cloud Pub/Sub | `pedidos` | |
   | Tipo de entrega | `Pull` (por defecto) | El worker pide los mensajes cuando está listo |
   | Plazo de confirmación (s) | `30` (cambia `10`) | Ver explicación debajo |
   | Duración de retención | `7 days` (por defecto) | |
   | Entrega exactamente una vez | desactivado (por defecto) | |
   | Orden de los mensajes | desactivado (por defecto) | |
   | Mensajes no entregados | activado | Ver explicación debajo |
   | Filtro de la suscripción | vacío | |

   - **Plazo de confirmación** (*ack deadline*): segundos que tiene el worker para confirmar que ha procesado un
     mensaje; si no lo confirma a tiempo, Pub/Sub se lo vuelve a entregar.
   - **Mensajes no entregados** (*dead lettering*): los mensajes que fallan una y otra vez se apartan a otro tema en
     lugar de reintentarse para siempre.
7. Haz clic en **Crear**.

✅ **Comprueba**:
- La lista **Temas** muestra **solo** `pedidos` con **Nombre del tema** `projects/tienda-plataforma-dev/topics/pedidos`.
- La lista **Suscripciones** muestra **solo** `pedidos-worker`, tema `pedidos`, entrega `Pull`, plazo `30`.

❌ **Si no lo ves**: si en **Suscripciones** aparece también `pedidos-sub`, dejaste activada la suscripción
predeterminada. Marca su casilla en la lista y haz clic en **Borrar** → **Borrar**.

## Paso 8: Secretos

**Por qué**: las contraseñas y claves no deben ir en el código ni en los manifiestos. **Secret Manager** las guarda
cifradas y con versiones; los pods las leen gracias al rol `roles/secretmanager.secretAccessor` del Paso 5.

1. Abre el menú ☰ → en **Seguridad e identidad**, haz clic en **Secret Manager**.
2. En la barra lateral, haz clic en **Secretos**.
3. Haz clic en **Crear secreto** y rellena el secreto **`mysql-app-password`** (contraseña del usuario `app` de MySQL):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `mysql-app-password` |
   | Valor del secreto | `App-Tienda-123` (la misma del Paso 7.2) |
   | Política de replicación | `automatic` (por defecto; Google elige dónde replicarlo) |
   | Encriptación | `Google-managed` (por defecto) |
   | Establecer período de rotación | activado |
   | Período de rotación | `90 days` (aparece al activar la casilla anterior; cambia `30 days`) |
   | Vencimiento (opcional, AAAA-MM-DD) | vacío |

   El **período de rotación** es un recordatorio para cambiar la contraseña cada 90 días (lo harás en la Guía 5).
4. Haz clic en **Crear**.
5. Haz clic en **Crear secreto** y rellena el secreto **`redis-auth`** (contraseña AUTH de Redis):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `redis-auth` |
   | Valor del secreto | `Redis-Tienda-123` |
   | Política de replicación | `automatic` (por defecto) |
   | Encriptación | `Google-managed` (por defecto) |
   | Establecer período de rotación | desactivado (por defecto) |
   | Vencimiento (opcional, AAAA-MM-DD) | vacío |

6. Haz clic en **Crear**.
7. Haz clic en **Crear secreto** y rellena el secreto **`api-key`** (clave que usa la web para llamar a la API):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `api-key` |
   | Valor del secreto | `tienda-dev-api-key-0001` |
   | Política de replicación | `automatic` (por defecto) |
   | Encriptación | `Google-managed` (por defecto) |
   | Establecer período de rotación | desactivado (por defecto) |
   | Vencimiento (opcional, AAAA-MM-DD) | vacío |

8. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Secretos** muestra `api-key`, `mysql-app-password` y `redis-auth`, todos con replicación
`automatic`. Haz clic en el nombre `mysql-app-password`: en **Detalles** verás **Período de rotación** `90 days` y al
final la sección **Versiones del secreto (1)** con la versión `1` en estado `ENABLED` (se crea sola con el valor que
escribiste).

> En Memorystore real, la contraseña AUTH la genera Google; aquí la inventas para practicar.

## Paso 9: CI/CD con Cloud Build

**Por qué**: un **activador** (*trigger*) lanza el pipeline automáticamente cada vez que alguien sube código a la rama
`main` del repositorio, sin que nadie tenga que compilar ni desplegar a mano.

1. Abre el menú ☰ → en **CI/CD e integración**, haz clic en **Cloud Build**.
2. En la barra lateral, haz clic en **Activadores**.
3. Haz clic en **Crear activador** y rellena:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre | `ci-go-orders` | |
   | Región | `europe-west1` (cambia `global`) | |
   | Descripción | `Build, test y despliegue de go-orders` | |
   | Evento | `Push to a branch` (por defecto) | Se lanza en cada `git push` |
   | Repositorio | `github.com/tienda/go-orders` (borra `github.com/my-org/my-app`) | |
   | Rama (regex) | `^main$` (por defecto) | Expresión regular: solo la rama llamada exactamente `main` |
   | Configuración | `Cloud Build configuration file (yaml or json)` (por defecto) | Los pasos están en un fichero del repo |
   | Ubicación del archivo de configuración | `/cloudbuild.yaml` (por defecto) | |
   | Cuenta de servicio | `sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com` | Identidad con la que se ejecuta el pipeline |
   | Inhabilitado | desactivado (por defecto) | |

   > En un entorno real darías al pipeline su propia cuenta de servicio con `roles/artifactregistry.writer` y
   > `roles/container.developer`. Aquí reutilizas `sa-gke-apps` para no alargar la guía.
4. Haz clic en **Crear**.
5. En la lista **Activadores**, haz clic en el nombre `ci-go-orders`.
6. En la página del activador, haz clic en **Ejecutar**. Aparece un aviso *Ejecutar: ci-go-orders* con el enlace
   **Ver**.
7. En la barra lateral de **Cloud Build**, haz clic en **Historial**.

✅ **Comprueba**: la lista **Historial** muestra una compilación (su nombre es un identificador largo) con activador
`ci-go-orders`, origen `github.com/tienda/go-orders`, referencia `main` y estado `WORKING`, que a los pocos segundos
pasa a `SUCCESS`.

El `cloudbuild.yaml` real tendría los pasos de la Guía 1: `go test` → `docker build` → `docker push` a
`europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/go-orders` → `kubectl apply -k overlays/gke-dev`.

## Paso 10: Observabilidad

**Por qué**: necesitas enterarte de los problemas antes que los clientes. Para eso hay **canales de notificación**
(a quién avisar), **políticas de alertas** (cuándo avisar), **paneles** (ver la salud de un vistazo) y **receptores de
registros** (guardar los logs importantes en otro sitio).

### 10.1 Canal de notificación

1. Abre el menú ☰ → en **Observabilidad**, haz clic en **Monitoring**.
2. En la barra lateral, haz clic en **Canales de notificación**.
3. Haz clic en **Crear canal** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `email-sre` |
   | Tipo | `Email` (por defecto) |
   | Dirección / extremo | `sre@tienda.example.com` (borra `alerts@example.com`) |
   | Habilitado | activado (por defecto) |

4. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Canales de notificación** muestra `email-sre`, estado `VERIFIED`, tipo `Email`.

### 10.2 Dos políticas de alertas

1. En la barra lateral de **Monitoring**, haz clic en **Políticas de alertas**.
2. Haz clic en **Crear política** y rellena la alerta **`sql-cpu-alta`** (CPU de la base de datos por encima del 80 %):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `sql-cpu-alta` |
   | Métrica | `Cloud SQL - CPU utilization` |
   | Tipo de condición | `Threshold - above` (por defecto; "por encima del umbral") |
   | Valor del umbral | `80` (por defecto) |
   | Ventana de nueva prueba | `5 min` (la condición debe durar 5 minutos antes de avisar) |
   | Canal de notificación | `email-sre` (cambia `Ninguno`) |
   | Nivel de gravedad | `Critical` |
   | Documentación | `Runbook: https://wiki.tienda.example.com/runbooks/sql-cpu-alta` |
   | Habilitada | activado (por defecto) |

3. Haz clic en **Crear**.
4. Haz clic en **Crear política** y rellena la alerta **`pubsub-backlog`** (más de 1000 pedidos sin procesar en la
   cola):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `pubsub-backlog` |
   | Métrica | `Pub/Sub - Unacked messages` |
   | Tipo de condición | `Threshold - above` (por defecto) |
   | Valor del umbral | `1000` (cambia `80`) |
   | Ventana de nueva prueba | `5 min` |
   | Canal de notificación | `email-sre` (cambia `Ninguno`) |
   | Nivel de gravedad | `Warning` |
   | Documentación | `Runbook: https://wiki.tienda.example.com/runbooks/pubsub-backlog` |
   | Habilitada | activado (por defecto) |

5. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Políticas de alertas** muestra `pubsub-backlog` (umbral `1000`, `Warning`) y `sql-cpu-alta`
(umbral `80`, `Critical`), las dos con **Habilitada** activado.

### 10.3 Panel

1. En la barra lateral de **Monitoring**, haz clic en **Paneles**.
2. Haz clic en **Crear panel** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `tienda-dev` |
   | Diseño | `Mosaic` (por defecto) |
   | Gráficos | marca **solo** `CPU utilization`, `Request count`, `Latency p95`, `Error rate` y `Log panel` (deja sin marcar `Memory utilization` y `Network bytes`) |
   | Etiquetas (en **Opciones avanzadas**) | `proyecto=tienda, entorno=dev` |

3. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Paneles** muestra `tienda-dev`, diseño `Mosaic`, con los gráficos `CPU utilization`,
`Request count`, `Latency p95`, `Error rate` y uno más (`+1`, que es `Log panel`; haz clic en el nombre para verlos
todos).

### 10.4 Receptor de registros hacia BigQuery

Un **receptor** (*sink*) copia automáticamente los registros que cumplen un filtro a otro destino. Aquí enviarás los
errores a un conjunto de datos de BigQuery para analizarlos con SQL. Primero creas ese conjunto de datos.

1. Abre el menú ☰ → en **Analítica**, haz clic en **BigQuery**.
2. En la barra lateral, haz clic en **Conjuntos de datos**.
3. Haz clic en **Crear conjunto de datos** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | ID del conjunto de datos | `logs` |
   | Ubicación de los datos | `europe-west1` (cambia `US`) |
   | Vencimiento predeterminado de tablas (días, 0 = nunca) | `0` (por defecto) |
   | Descripción | `Errores exportados desde Logging` |

4. Haz clic en **Crear**.
5. Abre el menú ☰ → en **Observabilidad**, haz clic en **Logging**.
6. En la barra lateral, haz clic en **Enrutador de registros (receptores)**.
7. Haz clic en **Crear receptor** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `errores-a-bigquery` |
   | Descripción | `Errores a BigQuery` |
   | Servicio del receptor | `BigQuery dataset` |
   | Destino del receptor | `bigquery.googleapis.com/projects/tienda-plataforma-dev/datasets/logs` (borra el valor que trae) |
   | Filtro de inclusión | `severity>=ERROR` (por defecto; solo registros de gravedad ERROR o superior) |
   | Filtro de exclusión | vacío |
   | Inhabilitado | desactivado (por defecto) |

8. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Enrutador de registros (receptores)** muestra `errores-a-bigquery` con servicio
`BigQuery dataset`, el destino anterior y el filtro `severity>=ERROR`.

> En la Guía 1, Grafana usa *Managed Service for Prometheus* como fuente. El simulador cubre Cloud Monitoring; Grafana,
> Prometheus y Loki se practican en el área **Comandos**.

## Paso 11: Verificación final

**Por qué**: comprobar de un vistazo que todo está en su sitio antes de pasar a la Guía 5.

1. Haz clic en el logo **Google Cloud** (arriba a la izquierda). Se abre la página de inicio del proyecto.

   ✅ **Comprueba**: el texto *Estás trabajando en* **Tienda dev**; la tarjeta **Recursos** lista los tipos de recurso
   con más elementos; la tarjeta **Facturación** muestra **Cargos mensuales estimados** de unos **509 US$** (clúster
   366,49 + Cloud SQL 106,80 + Redis 35 + repositorio 0,50 + alertas 0,20); la tarjeta **APIs** muestra `16`.
2. Abre el menú ☰ → al final del menú, haz clic en **Actividad**.

   ✅ **Comprueba**: aparece una fila por cada recurso creado (*Se creó clúster gke-tienda-dev*, *Se creó instancia
   sql-tienda-dev*…) y en la columna **Cuenta** aparece tu usuario.
3. Abre el menú ☰ → **Kubernetes Engine** → **Clústeres** → haz clic en el nombre `gke-tienda-dev` → pestaña
   **REST / JSON**.

   ✅ **Comprueba**: al final aparece **Línea de comandos de gcloud** con un comando que empieza por
   `gcloud container clusters create gke-tienda-dev`. Cualquier recurso tiene esta pestaña: son los comandos para recrear el entorno por CLI.
4. En el menú lateral de la plataforma (fuera de la consola), haz clic en **Inicio**.

   ✅ **Comprueba**: el resumen incluye los proyectos, recursos y operaciones que has hecho en Google Cloud.

**Siguiente**: [Guía 5: actualizar el entorno de Google Cloud](guia05-gcp-actualizar-entorno.md) ·
[Guía 6: crear por línea de comandos](guia06-cli-crear-entorno.md)
