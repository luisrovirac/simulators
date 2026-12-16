# Guía 5 · Google Cloud: actualizar el entorno paso a paso (consola)

Esta guía parte del proyecto `tienda-plataforma-dev` que creaste en la [Guía 3](guia03-gcp-crear-entorno.md) y lo hace
evolucionar como pasaría en el día a día: más capacidad, nuevas versiones, rotación de contraseñas, ajustes de red, de
CI y de alertas.

## Qué vas a conseguir

| Recurso | Antes (Guía 3) | Después (esta guía) |
| :--- | :--- | :--- |
| Etiquetas de `gke-tienda-dev`, `sql-tienda-dev`, `apps`, `pedidos` | `proyecto=tienda, entorno=dev` | + `owner=equipo-plataforma, costcenter=plataforma` |
| Clúster `gke-tienda-dev` | 3 nodos, versión `1.32.6-gke.200` | 4 nodos, versión `1.33.2-gke.100` |
| Carga `go-orders` | imagen `1.0.0`, 2 réplicas | imagen `1.1.0`, 3 réplicas, `LOG_LEVEL=info` |
| Carga `web` y servicio `web` | imagen `1.0.0`, puerto de destino `8080` | imagen `1.1.0`, puerto de destino `3000` |
| Cloud SQL `sql-tienda-dev` | `db-custom-2-8192`, 20 GB, `ZONAL` | `db-custom-4-16384`, 50 GB, `REGIONAL`, 1 copia manual |
| Usuario `app` y secreto `mysql-app-password` | `App-Tienda-123` (versión 1) | `App-Tienda-456` (versión 2; la 1 destruida) |
| Redis `redis-tienda-dev` | 1 GB, `REDIS_7_0` | 2 GB, `REDIS_7_2` |
| Suscripción `pedidos-worker` | plazo de confirmación 30 s | 60 s |
| Firewall `vpc-tienda-allow-health-checks` | `tcp:80, tcp:443` | `tcp:80, tcp:443, tcp:3000` |
| Subred `snet-gke-euw1` | registros de flujo activados | desactivados |
| Cuenta `sa-gke-apps` | 3 roles | 5 roles (+ Pub/Sub) |
| Activador `ci-go-orders` | solo la rama `main` | la rama `main` y las ramas `release/…` |
| Alertas y panel | `sql-cpu-alta` 80 / 5 min, aviso por email | 85 / 10 min, aviso por Slack; panel con memoria; receptor con exclusión |
| Facturación | sin presupuesto | presupuesto `presupuesto-tienda-dev` de 1000 USD |

## Requisitos

- Haber terminado **todos los pasos de la [Guía 3](guia03-gcp-crear-entorno.md)** con los mismos nombres y valores.
  Cada paso de esta guía indica de qué paso de la Guía 3 depende.
- Haber leído el apartado **Cómo se usa la consola** de la Guía 3 (menú ☰, barra lateral, secciones plegadas, listas
  separadas por comas).

## Antes de cada cambio

- **Proyecto correcto**: el selector de proyecto de la barra superior debe mostrar **Tienda dev**. Si muestra otro,
  haz clic en él y, en la ventana **Selecciona un proyecto**, haz clic en la fila `Tienda dev`.
- **Cómo se edita un recurso** (se repite en toda la guía): abre la lista del recurso → haz clic en su **nombre** →
  en la página de detalles haz clic en **Editar** → cambia los campos indicados → haz clic en **Guardar**. Aparece el
  aviso *Se actualizó `<nombre>`* y vuelves a la página de detalles, donde ya se ven los valores nuevos.
- **Campos bloqueados**: algunos campos no se pueden cambiar después de crear el recurso (por ejemplo **Modo** y
  **Ubicación** de un clúster, **Versión de la base de datos** de Cloud SQL, **Nivel** de Memorystore o **Red** de
  cualquier recurso). En el formulario **Editar** aparecen en gris, con el texto *🔒 No se puede cambiar después de la
  creación* debajo. Para cambiarlos de verdad hay que crear un recurso nuevo y migrar los datos.
- **Acciones**: los botones como **Conmutación por error**, **Publicar mensaje**, **Ejecutar** o **Inhabilitar** están
  en la fila de botones de la página de detalles del recurso, junto a **Editar**.

---

## Paso 1: Etiquetas y productos fijados

**Por qué**: las etiquetas `owner` y `costcenter` indican quién es responsable de cada recurso y a qué centro de coste
se carga. Así, en la factura, puedes ver cuánto gasta cada equipo.

**Depende de**: Guía 3, pasos 4.1, 6.1, 7.1 y 7.4.

> Memorystore no tiene campo **Etiquetas** en este simulador, por eso `redis-tienda-dev` no está en la tabla.

1. Para **cada fila** de la tabla siguiente:
   1. Abre la lista indicada en la columna *Dónde* y haz clic en el nombre del recurso.
   2. Haz clic en **Editar**.
   3. Haz clic en el título **Opciones avanzadas** para desplegar la sección.
   4. En **Etiquetas**, borra el contenido y escribe exactamente:
      `proyecto=tienda, entorno=dev, owner=equipo-plataforma, costcenter=plataforma`
   5. Haz clic en **Guardar**.

   | Recurso | Dónde |
   | :--- | :--- |
   | `gke-tienda-dev` | ☰ → **Kubernetes Engine** → barra lateral **Clústeres** |
   | `sql-tienda-dev` | ☰ → **Cloud SQL** → barra lateral **Instancias** |
   | `apps` | ☰ → **Artifact Registry** → barra lateral **Repositorios** |
   | `pedidos` | ☰ → **Pub/Sub** → barra lateral **Temas** |

✅ **Comprueba**: en la página de detalles de cada uno de los 4 recursos, la fila **Etiquetas** (bajo **Opciones
avanzadas**) muestra 4 etiquetas: `proyecto: tienda`, `entorno: dev`, `owner: equipo-plataforma` y
`costcenter: plataforma`.

❌ **Si no lo ves**: si solo aparecen `owner` y `costcenter`, escribiste solo las nuevas; el campo se sustituye entero.
Edita otra vez y escribe las 4.

2. Fija los productos que más vas a usar en esta guía, para tenerlos arriba del menú:
   1. Abre el menú ☰.
   2. Pasa el ratón por encima de **Kubernetes Engine** (categoría **Computación**): a la derecha del nombre hay un
      icono de chincheta con el texto de ayuda **Fijar**. Haz clic en la chincheta.
   3. Pasa el ratón por encima de **Monitoring** (categoría **Observabilidad**) y haz clic en su chincheta.
   4. No toques la chincheta de **Cloud SQL**: ya viene fijado por defecto (su chincheta aparece rellena y su texto de
      ayuda es **No fijar**). Si haces clic en ella, lo desfijas; en ese caso, haz clic otra vez para volver a fijarlo.

✅ **Comprueba**: al abrir el menú ☰, la sección **Productos fijados** (arriba) incluye **Kubernetes Engine**,
**Cloud SQL** y **Monitoring**, además de los que ya venían fijados (Compute Engine, Cloud Storage, Cloud Run, BigQuery
e IAM y administración).

## Paso 2: Escalar el clúster GKE

**Por qué**: si los pods no caben en los nodos actuales (falta CPU o memoria), se añade un nodo más. Escalar en
horizontal es la forma más sencilla de ganar capacidad.

**Depende de**: Guía 3, paso 6.1.

1. Abre el menú ☰ → **Kubernetes Engine** → en la barra lateral, **Clústeres**.
2. Haz clic en el nombre `gke-tienda-dev`.
3. Haz clic en **Editar**.
4. Cambia **Cantidad de nodos** de `3` a `4`. Fíjate en la tarjeta **Estimación mensual** de la derecha: pasa de unos
   **366,49 US$** a unos **464,32 US$** (73 US$ del clúster + 4 nodos `e2-standard-4` de 97,83 US$).
5. Fíjate también en los campos **Modo**, **Ubicación** y **Red**: están en gris con el texto *No se puede cambiar
   después de la creación*. No los toques.
6. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `gke-tienda-dev`, **Cantidad de nodos** vale `4`; **Modo** sigue en
`Standard` y **Ubicación** en `europe-west1`.

## Paso 3: Actualizar la versión de GKE

**Por qué**: Google retira las versiones antiguas de Kubernetes; hay que actualizar con regularidad para recibir
parches de seguridad. Se sube **una versión menor cada vez** (1.32 → 1.33) y primero en dev, luego en preproducción y
por último en producción.

**Depende de**: Guía 3, paso 6.1 (versión `1.32.6-gke.200`).

1. En la página de detalles de `gke-tienda-dev` (☰ → **Kubernetes Engine** → **Clústeres** → clic en
   `gke-tienda-dev`), haz clic en **Editar**.
2. Cambia **Versión del plano de control** de `1.32.6-gke.200` a `1.33.2-gke.100`.
3. Deja **Canal de versiones** en `regular`. (En producción se suele usar `stable`, que recibe las versiones más
   tarde y más probadas; en dev no hace falta.)
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Clústeres**, la columna **Versión del plano de control** de `gke-tienda-dev` muestra
`1.33.2-gke.100`.

> En GKE real primero se actualiza el plano de control y después los grupos de nodos
> (`gcloud container clusters upgrade gke-tienda-dev --master`, ver [Guía 7](guia07-cli-editar-entorno.md)).

## Paso 4: Desplegar nuevas versiones de las cargas de trabajo

**Por qué**: así se publica una versión nueva de una aplicación: el pipeline sube la imagen nueva al registro y luego
se cambia la imagen en la carga de trabajo. En este paso publicas `go-orders` 1.1.0 (con más réplicas y más registro)
y `web` 1.1.0, que **ahora escucha en el puerto 3000** en lugar del 8080.

**Depende de**: Guía 3, pasos 4.2, 6.2 y 6.3.

### 4.1 Registrar las etiquetas 1.1.0 en Artifact Registry

En el simulador no se puede crear otra imagen con el mismo nombre (`go-orders` ya existe en `apps`): lo que haces es
añadir la etiqueta `1.1.0` a la imagen existente, que es lo que pasa en realidad cuando el pipeline hace
`docker push europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/go-orders:1.1.0`.

1. Abre el menú ☰ → **Artifact Registry** → en la barra lateral, **Imágenes / paquetes**.
2. Haz clic en el nombre `go-orders` → **Editar**.
3. En **Etiquetas**, borra el contenido y escribe `1.0.0, 1.1.0, latest`.
4. Haz clic en **Guardar**.
5. Vuelve a la lista **Imágenes / paquetes** (barra lateral) y haz clic en el nombre `web` → **Editar**.
6. En **Etiquetas**, borra el contenido y escribe `1.0.0, 1.1.0, latest`.
7. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Imágenes / paquetes**, `go-orders` y `web` muestran las etiquetas `1.0.0`, `1.1.0` y
`latest`; `go-payments` sigue con `1.0.0` y `latest`.

### 4.2 Actualizar la carga de trabajo `go-orders`

1. Abre el menú ☰ → **Kubernetes Engine** → en la barra lateral, **Cargas de trabajo**.
2. Haz clic en el nombre `go-orders` → **Editar**.
3. Cambia estos campos:

   | Campo | Valor anterior | Valor nuevo |
   | :--- | :--- | :--- |
   | Imagen de contenedor | `europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/go-orders:1.0.0` | `europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/go-orders:1.1.0` |
   | Réplicas | `2` | `3` |
   | Variables de entorno | `APP_ENV=dev` | `APP_ENV=dev, LOG_LEVEL=info` |

   El campo **Clúster** está bloqueado (no se puede mover una carga a otro clúster).
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `go-orders`, **Imagen de contenedor** termina en `go-orders:1.1.0`,
**Réplicas** vale `3` y **Variables de entorno** muestra `APP_ENV: dev` y `LOG_LEVEL: info`.

### 4.3 Actualizar la carga de trabajo `web`

1. En la barra lateral de **Kubernetes Engine**, haz clic en **Cargas de trabajo**.
2. Haz clic en el nombre `web` → **Editar**.
3. Cambia **Imagen de contenedor** de `europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/web:1.0.0` a
   `europe-west1-docker.pkg.dev/tienda-plataforma-dev/apps/web:1.1.0`. No cambies nada más.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `web`, **Imagen de contenedor** termina en `web:1.1.0` y **Réplicas** sigue
en `2`.

### 4.4 Cambiar el puerto de destino del servicio `web`

La web 1.1.0 escucha en el puerto `3000`. Si el servicio siguiera enviando el tráfico al `8080`, la web dejaría de
responder.

1. En la barra lateral de **Kubernetes Engine**, haz clic en **Servicios e Ingress**.
2. Haz clic en el nombre `web` → **Editar**.
3. Cambia **Puerto de destino** de `8080` a `3000`. Deja **Puerto** en `80` (los clientes siguen entrando por el 80).
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles del servicio `web`, **Puerto** vale `80`, **Puerto de destino** vale `3000`
y **Extremos** sigue mostrando la IP pública seguida de `:80`.

## Paso 5: Cloud SQL

**Por qué**: la base de datos crece y en producción no puede caerse. En este paso haces una copia de seguridad, le das
más máquina y disco, la pasas a alta disponibilidad, pruebas la conmutación por error y cambias la contraseña del
usuario de la aplicación.

**Depende de**: Guía 3, pasos 7.1 y 7.2.

### 5.1 Copia de seguridad manual antes de tocar nada

1. Abre el menú ☰ → **Cloud SQL** → en la barra lateral, **Instancias**.
2. Haz clic en el nombre `sql-tienda-dev`.
3. Al final de la página, en la sección **Copias de seguridad (0)**, haz clic en **Agregar** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre (opcional) | vacío (el simulador pone un número: `1`) |
   | Instancia | `sql-tienda-dev` (ya viene puesta) |
   | Tipo | `ON_DEMAND` (por defecto; copia manual) |
   | Descripción | `Antes de pasar a REGIONAL` |

4. Haz clic en **Crear**.

✅ **Comprueba**: la lista **Copias de seguridad** muestra la copia `1`, instancia `sql-tienda-dev`, tipo `ON_DEMAND`,
con estado `RUNNING` que pasa a `SUCCESSFUL`. Si un cambio saliera mal, abrirías esa copia (clic en `1`) y pulsarías
**Restablecer** (el estado pasa por `RESTORING` y vuelve a `SUCCESSFUL`). No lo hagas ahora.

### 5.2 Más máquina y más disco (escalado vertical)

1. Abre el menú ☰ → **Cloud SQL** → **Instancias** → haz clic en el nombre `sql-tienda-dev` → **Editar**.
2. Cambia estos campos (están en la sección **Configuración de la máquina**):

   | Campo | Valor anterior | Valor nuevo |
   | :--- | :--- | :--- |
   | Configuración de máquina | `db-custom-2-8192` | `db-custom-4-16384` (4 vCPU y 16 GB) |
   | Capacidad de almacenamiento (GB) | `20` | `50` |

   En la sección **Conexiones**, deja **Redes autorizadas (CIDR)** vacío: la instancia solo tiene IP privada.
   La **Estimación mensual** pasa de unos 106,80 US$ a unos **215,30 US$**.
3. Haz clic en **Guardar**.

> En Cloud SQL real el almacenamiento solo puede **aumentar**, nunca reducirse. El simulador no lo comprueba: no
> bajes nunca este valor.

✅ **Comprueba**: en la página de detalles, **Configuración de máquina** vale `db-custom-4-16384` y **Capacidad de
almacenamiento (GB)** vale `50`. **Versión de la base de datos** sigue en `MYSQL_8_0` (ese campo está bloqueado).

### 5.3 Alta disponibilidad y conmutación por error

Con disponibilidad **REGIONAL** hay una segunda copia de la base de datos en otra zona; si la principal falla, Cloud SQL
cambia a la copia (**conmutación por error** o *failover*).

1. En la página de detalles de `sql-tienda-dev`, haz clic en **Editar**.
2. Cambia **Disponibilidad zonal** de `ZONAL` a `REGIONAL`. La **Estimación mensual** pasa a unos **422,10 US$**: la
   parte de la máquina se duplica, que es lo normal en producción.
3. Haz clic en **Guardar**.
4. En la página de detalles de `sql-tienda-dev`, haz clic en **Conmutación por error**.

✅ **Comprueba**: aparece el aviso *Conmutación por error: sql-tienda-dev*; el **Estado** pasa a `MAINTENANCE` (círculo
girando) y a los pocos segundos vuelve a `RUNNABLE`. **Disponibilidad zonal** vale `REGIONAL`.

❌ **Si no lo ves**: el botón **Conmutación por error** solo está activo cuando el estado es `RUNNABLE`. Si está gris,
espera unos segundos y pulsa **Actualizar** en la lista de instancias.

### 5.4 Cambiar la contraseña del usuario `app`

1. En la barra lateral de **Cloud SQL**, haz clic en **Usuarios**.
2. Haz clic en el nombre `app` → **Editar**.
3. En **Contraseña**, borra el contenido y escribe `App-Tienda-456`.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `app`, en **Contraseña** haz clic en **Mostrar**: se ve `App-Tienda-456`.

> La aplicación lee esta contraseña del secreto `mysql-app-password`. En el **Paso 7** guardarás la misma contraseña en
> una versión nueva del secreto. Hazlo justo después: mientras no coincidan, la aplicación no podría conectarse.

### 5.5 Comprobar la protección contra eliminación

1. Abre el menú ☰ → **Cloud SQL** → **Instancias** → haz clic en el nombre `sql-tienda-dev`.
2. Haz clic en **Borrar**. En la ventana *¿Borrar instancia?*, haz clic en **Borrar**.

✅ **Comprueba**: aparece un aviso de error *"sql-tienda-dev" tiene habilitada la protección contra eliminación.
Deshabilítela primero.* y la instancia sigue en la lista **Instancias**. Es lo esperado: la protección evita borrados
accidentales.

## Paso 6: Memorystore y Pub/Sub

**Por qué**: la caché necesita más memoria y una versión de Redis más reciente, y el worker de pedidos tarda más en
procesar cada mensaje, así que necesita más tiempo antes de que Pub/Sub se lo reenvíe.

**Depende de**: Guía 3, pasos 7.3 y 7.4.

### 6.1 Redis: más capacidad y nueva versión

1. Abre el menú ☰ → **Memorystore** → en la barra lateral, **Instancias de Redis**.
2. Haz clic en el nombre `redis-tienda-dev` → **Editar**.
3. Cambia estos campos:

   | Campo | Valor anterior | Valor nuevo |
   | :--- | :--- | :--- |
   | Capacidad (GB) | `1` | `2` |
   | Versión | `REDIS_7_0` | `REDIS_7_2` |

   El campo **Nivel** (`BASIC`) está bloqueado: para tener alta disponibilidad (`STANDARD_HA`) habría que crear una
   instancia nueva y migrar. La **Estimación mensual** pasa de 35,00 US$ a **70,00 US$**.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Instancias de Redis**, `redis-tienda-dev` muestra **Capacidad (GB)** `2` y **Versión**
`REDIS_7_2`; **Nivel** sigue en `BASIC`.

### 6.2 Pub/Sub: más plazo de confirmación

1. Abre el menú ☰ → **Pub/Sub** → en la barra lateral, **Suscripciones**.
2. Haz clic en el nombre `pedidos-worker` → **Editar**.
3. Cambia **Plazo de confirmación (s)** de `30` a `60`. No cambies nada más (el campo **Tema de Cloud Pub/Sub** está
   bloqueado).
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Suscripciones**, `pedidos-worker` muestra **Plazo de confirmación (s)** `60`.

> En Pub/Sub real, **Orden de los mensajes** y **Filtro de la suscripción** solo se pueden elegir al crear la
> suscripción. Si los necesitaras (por ejemplo, el filtro `attributes.tipo = "nuevo"` para recibir solo pedidos nuevos),
> crearías una suscripción nueva. El simulador deja editarlos, pero no lo hagas para no aprender algo que en real falla.

### 6.3 Probar el flujo de mensajes

1. En la barra lateral de **Pub/Sub**, haz clic en **Temas** → haz clic en el nombre `pedidos`.
2. Haz clic en **Publicar mensaje**. Aparece el aviso *Publicar mensaje: pedidos*.
3. En la barra lateral, haz clic en **Suscripciones** → haz clic en el nombre `pedidos-worker`.
4. Haz clic en **Extraer mensajes**. Aparece el aviso *Extraer mensajes: pedidos-worker*.

✅ **Comprueba**: en la página de detalles del tema `pedidos`, la fila `messages_published` vale `1`; en la de
`pedidos-worker`, la fila `messages_pulled` vale `1`. Cada clic suma 1.

## Paso 7: Rotar el secreto de MySQL

**Por qué**: rotar una contraseña es cambiarla periódicamente (en la Guía 3 pusiste un período de 90 días). Secret
Manager guarda **versiones**: creas una versión nueva con la contraseña nueva, las aplicaciones que leen la versión
`latest` toman la nueva, y la vieja se inhabilita y luego se destruye.

**Depende de**: Guía 3, paso 8, y el paso 5.4 de esta guía (contraseña `App-Tienda-456`).

1. Abre el menú ☰ → **Secret Manager** → en la barra lateral, **Secretos**.
2. Haz clic en el nombre `mysql-app-password`.
3. Al final de la página, en la sección **Versiones del secreto (1)**, haz clic en **Agregar** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre (opcional) | vacío (el simulador pone `2`) |
   | Secreto | `mysql-app-password` (ya viene puesto) |
   | Valor del secreto | `App-Tienda-456` |

4. Haz clic en **Crear**. Vuelves a la lista **Versiones del secreto**.
5. En la barra lateral, haz clic en **Secretos** → haz clic en el nombre `mysql-app-password`. Ahora la sección se
   llama **Versiones del secreto (2)**.
6. En esa sección, haz clic en la versión `1`.
7. Haz clic en **Inhabilitar**. El estado pasa a `DISABLED`: nadie puede leerla, pero aún se podría volver a
   **Habilitar** si algo fallara.
8. Cuando hayas comprobado que nada usa la versión `1` (en este ejercicio, ya), haz clic en **Destruir**. El estado
   pasa a `DESTROYED` y ya no se puede recuperar.

✅ **Comprueba**: en la página de detalles de `mysql-app-password`, la sección **Versiones del secreto (2)** muestra la
versión `1` en estado `DESTROYED` y la versión `2` en `ENABLED`.

> Los pods leen el secreto al arrancar. En Kubernetes real, después de rotar se reinicia el despliegue con
> `kubectl rollout restart deployment/go-orders -n microservices` (ver [Guía 7](guia07-cli-editar-entorno.md)).

## Paso 8: Red y seguridad

**Por qué**: el firewall debe seguir el cambio de puerto de la web; las reglas se pueden apagar temporalmente para
diagnosticar; y los permisos deben ajustarse a lo que la aplicación usa de verdad.

**Depende de**: Guía 3, pasos 3 y 5, y el paso 4.4 de esta guía (web en el puerto `3000`).

### 8.1 Abrir el puerto 3000 a las comprobaciones de salud

Los balanceadores de Google comprueban que la web responde llamando a su puerto. Como ahora es el `3000`, la regla
debe permitirlo.

1. Abre el menú ☰ → **Red de VPC** → en la barra lateral, **Firewall**.
2. Haz clic en el nombre `vpc-tienda-allow-health-checks` → **Editar**.
3. En **Protocolos y puertos**, borra el contenido y escribe `tcp:80, tcp:443, tcp:3000`.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Firewall**, `vpc-tienda-allow-health-checks` muestra en **Protocolos y puertos** `tcp:80`,
`tcp:443` y `tcp:3000`.

### 8.2 Inhabilitar y volver a habilitar una regla

Cuando hay un problema de conectividad, apagar una regla un momento ayuda a saber si es la culpable, sin borrarla.

1. En la lista **Firewall**, haz clic en el nombre `vpc-tienda-deny-ssh` → **Editar**.
2. Activa la casilla **Inhabilitada**.
3. Haz clic en **Guardar**. En la página de detalles, **Inhabilitada** muestra `Activado`: la regla existe pero no se
   aplica.
4. Haz clic en **Editar** otra vez.
5. Desactiva la casilla **Inhabilitada**.
6. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `vpc-tienda-deny-ssh`, **Inhabilitada** muestra `Desactivado` (la regla
vuelve a bloquear SSH). En **Actividad** (☰ → **Actividad**) aparecen dos filas *Se actualizó regla de firewall
vpc-tienda-deny-ssh*.

### 8.3 Desactivar los registros de flujo en dev

Los registros de flujo generan muchos logs y cuestan dinero. En dev ya no los necesitas.

1. En la barra lateral de **Red de VPC**, haz clic en **Subredes**.
2. Haz clic en el nombre `snet-gke-euw1` → **Editar**.
3. Desactiva la casilla **Registros de flujo**. Los campos **Red** y **Región** están bloqueados.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `snet-gke-euw1`, **Registros de flujo** muestra `Desactivado` y **Acceso
privado a Google** sigue en `Activado`.

### 8.4 Ajustar los roles de `sa-gke-apps`

El worker de pedidos ya publica y lee mensajes de Pub/Sub, así que la cuenta de servicio necesita esos dos roles. Al
mismo tiempo compruebas que no tiene ningún rol de más.

1. Abre el menú ☰ → **IAM y administración** → en la barra lateral, **IAM**.
2. Haz clic en el nombre `sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com` → **Editar**.
3. En **Roles**, deja marcadas **exactamente** estas 5 casillas y desmarca cualquier otra (en especial `roles/viewer`,
   `roles/owner` y `roles/editor`):

   | Rol | Estado |
   | :--- | :--- |
   | `roles/artifactregistry.reader` | ya estaba |
   | `roles/secretmanager.secretAccessor` | ya estaba |
   | `roles/cloudsql.client` | ya estaba |
   | `roles/pubsub.publisher` | **nuevo**: publicar en el tema `pedidos` |
   | `roles/pubsub.subscriber` | **nuevo**: leer de la suscripción `pedidos-worker` |

4. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **IAM**, la fila de `sa-gke-apps@tienda-plataforma-dev.iam.gserviceaccount.com` muestra 4 roles y `+1` (haz clic en el nombre para
ver los 5).

### 8.5 Inhabilitar y habilitar una cuenta de servicio

Cuando una cuenta de servicio deja de usarse, primero se **inhabilita** (se puede deshacer) y, pasado un tiempo sin
quejas, se borra. Aquí lo practicas con `sa-gke-apps` y la vuelves a habilitar enseguida, porque sí se usa.

1. En la barra lateral de **IAM y administración**, haz clic en **Cuentas de servicio**.
2. Haz clic en el nombre `sa-gke-apps`.
3. Haz clic en **Inhabilitar**. El estado pasa a `DISABLED`. (En real, desde este momento los pods que la usan
   recibirían errores de permisos.)
4. Haz clic en **Habilitar**. El estado vuelve a `ENABLED`.

✅ **Comprueba**: en la lista **Cuentas de servicio**, `sa-gke-apps` está en estado `ENABLED`.

## Paso 9: CI/CD

**Por qué**: el equipo empieza a crear ramas `release/…` para preparar versiones, y también deben compilarse
automáticamente. Además, practicas cómo pausar el pipeline durante un mantenimiento.

**Depende de**: Guía 3, paso 9.

1. Abre el menú ☰ → **Cloud Build** → en la barra lateral, **Activadores**.
2. Haz clic en el nombre `ci-go-orders` → **Editar**.
3. En **Rama (regex)**, borra `^main$` y escribe exactamente:

   ```
   ^(main|release/.*)$
   ```

   Significa: la rama `main` o cualquier rama cuyo nombre empiece por `release/`.
4. Activa la casilla **Inhabilitado** (pausa el activador durante el mantenimiento: los `git push` no lanzarían
   compilaciones).
5. Haz clic en **Guardar**. En la página del activador, **Inhabilitado** muestra `Activado`.
6. Haz clic en **Editar** otra vez.
7. Desactiva la casilla **Inhabilitado** (el mantenimiento ha terminado).
8. Haz clic en **Guardar**.
9. En la página del activador, haz clic en **Ejecutar**. Aparece el aviso *Ejecutar: ci-go-orders* con el enlace
   **Ver**.
10. En la barra lateral de **Cloud Build**, haz clic en **Historial**. Verás una compilación nueva en estado `WORKING`
    que a los pocos segundos pasa a `SUCCESS`.
11. Ahora practica la cancelación de una compilación colgada: en la barra lateral haz clic en **Activadores** → en el
    nombre `ci-go-orders` → **Ejecutar**.
12. En el aviso *Ejecutar: ci-go-orders*, haz clic enseguida en **Ver**: se abre la compilación nueva, en `WORKING`.
13. Haz clic en **Cancelar** antes de que termine (tienes unos 7 segundos).

✅ **Comprueba**: en **Historial** hay una compilación en `SUCCESS` de la Guía 3, otra en `SUCCESS` del punto 9 y una en
`CANCELLED` del punto 13. En la página del activador, **Rama (regex)** vale `^(main|release/.*)$` e **Inhabilitado**
muestra `Desactivado`.

❌ **Si no lo ves**: si la compilación del punto 13 llegó a `SUCCESS` antes de cancelarla, el botón **Cancelar** queda
gris. Repite los puntos 11 a 13 más rápido.

## Paso 10: Observabilidad

**Por qué**: la alerta de CPU saltaba demasiado (falsos positivos), el equipo prefiere recibir los avisos críticos en
Slack, quieren ver la memoria en el panel y los logs de depuración de los contenedores llenan BigQuery sin aportar nada.

**Depende de**: Guía 3, paso 10.

### 10.1 Afinar la alerta de CPU

1. Abre el menú ☰ → **Monitoring** → en la barra lateral, **Políticas de alertas**.
2. Haz clic en el nombre `sql-cpu-alta` → **Editar**.
3. Cambia **Valor del umbral** de `80` a `85` y **Ventana de nueva prueba** de `5 min` a `10 min`.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Políticas de alertas**, `sql-cpu-alta` muestra **Valor del umbral** `85`. En su página de
detalles, **Ventana de nueva prueba** vale `10 min`.

### 10.2 Pausar una alerta durante una migración

1. En la lista **Políticas de alertas**, haz clic en el nombre `pubsub-backlog` → **Editar**.
2. Desactiva la casilla **Habilitada** (durante una migración la cola se llena a propósito y no quieres avisos).
3. Haz clic en **Guardar**. En la lista, **Habilitada** de `pubsub-backlog` muestra `Desactivado`.
4. Haz clic otra vez en el nombre `pubsub-backlog` → **Editar**.
5. Activa la casilla **Habilitada** (la migración ha terminado).
6. Haz clic en **Guardar**.

✅ **Comprueba**: en la lista **Políticas de alertas**, las dos políticas muestran **Habilitada** `Activado`.

### 10.3 Canal de Slack para las alertas críticas

1. En la barra lateral de **Monitoring**, haz clic en **Canales de notificación**.
2. Haz clic en **Crear canal** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `slack-sre` |
   | Tipo | `Slack` |
   | Dirección / extremo | `#sre-alertas` (borra `alerts@example.com`) |
   | Habilitado | activado (por defecto) |

3. Haz clic en **Crear**.
4. En la barra lateral, haz clic en **Políticas de alertas** → haz clic en el nombre `sql-cpu-alta` → **Editar**.
5. Cambia **Canal de notificación** de `email-sre` a `slack-sre`. (En este simulador cada política tiene un solo canal;
   `pubsub-backlog`, que es de gravedad `Warning`, sigue avisando por email.)
6. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `sql-cpu-alta`, **Canal de notificación** muestra `slack-sre`; en
**Canales de notificación** aparecen `email-sre` y `slack-sre`, los dos `VERIFIED`.

### 10.4 Añadir la memoria al panel

1. En la barra lateral de **Monitoring**, haz clic en **Paneles**.
2. Haz clic en el nombre `tienda-dev` → **Editar**.
3. En **Gráficos**, marca también `Memory utilization` (deja marcadas las 5 que ya estaban: `CPU utilization`,
   `Request count`, `Latency p95`, `Error rate` y `Log panel`; `Network bytes` sigue sin marcar).
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `tienda-dev`, **Gráficos** muestra 6 gráficos, entre ellos
`Memory utilization`.

### 10.5 Excluir los logs de depuración del receptor

Un **filtro de exclusión** descarta registros aunque cumplan el filtro de inclusión.

1. Abre el menú ☰ → **Logging** → en la barra lateral, **Enrutador de registros (receptores)**.
2. Haz clic en el nombre `errores-a-bigquery` → **Editar**.
3. En **Filtro de exclusión**, escribe `resource.type="k8s_container" AND severity=DEBUG`.
4. Haz clic en **Guardar**.

✅ **Comprueba**: en la página de detalles de `errores-a-bigquery`, **Filtro de inclusión** sigue en `severity>=ERROR` y
**Filtro de exclusión** muestra `resource.type="k8s_container" AND severity=DEBUG`.

## Paso 11: Verificación, presupuesto y limpieza

### 11.1 Revisar la actividad

1. Abre el menú ☰ → al final del menú, haz clic en **Actividad**.

✅ **Comprueba**: aparecen filas *Se actualizó …* para cada recurso que has editado en esta guía, y filas con el nombre de
cada acción que has lanzado (*Conmutación por error*, *Publicar mensaje*, *Extraer mensajes*, *Inhabilitar*,
*Habilitar*, *Destruir*, *Ejecutar*, *Cancelar*).

### 11.2 Crear un presupuesto

**Por qué**: un presupuesto avisa por correo cuando el gasto llega a un porcentaje del importe previsto, para que no
haya sorpresas en la factura.

1. Abre el menú ☰ → en **Administración**, haz clic en **Facturación**.
2. En la barra lateral, haz clic en **Descripción general e informes**. Anota el importe de **Mes actual (previsión)**:
   si has hecho todo, ronda los **957 US$** (clúster 464,32 + Cloud SQL 422,10 + Redis 70 + repositorio 0,50 + alertas
   0,20).
3. En la barra lateral, haz clic en **Presupuestos y alertas**.
4. Haz clic en **Crear presupuesto** y rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `presupuesto-tienda-dev` |
   | Intervalo de tiempo | `Monthly` (por defecto) |
   | Tipo de presupuesto | `Specified amount` (por defecto) |
   | Importe objetivo | `1000` |
   | Moneda | `USD` (por defecto) |
   | Umbrales de alerta (% del presupuesto) | `50, 90, 100` (por defecto) |
   | Enviar alertas por correo a administradores | activado (por defecto) |
   | Conectar un tema de Pub/Sub | `Ninguno` (por defecto) |

5. Haz clic en **Crear**.

✅ **Comprueba**: en **Descripción general e informes**, la tarjeta **Presupuestos y alertas** muestra
`presupuesto-tienda-dev` con una barra roja (el gasto previsto supera el 90 % de 1000 USD).

### 11.3 Limpieza (solo si ya no vas a usar el entorno)

**No lo hagas** si quieres conservar el entorno para repasar. Cerrar el proyecto borra **todos** sus recursos y no se
puede deshacer. Las guías 6 y 7 usan otro proyecto (`tienda-plataforma-cli`), así que no dependen de este.

1. Abre el menú ☰ → al final del menú, haz clic en **Administrar recursos**.
2. En la fila `Tienda dev`, haz clic en **Cerrar**.
3. En la ventana *Cerrar el proyecto "tienda-plataforma-dev"*, escribe `tienda-plataforma-dev` en el cuadro de texto
   (el botón **Cerrar** se activa solo cuando el texto coincide exactamente) y haz clic en **Cerrar**.

✅ **Comprueba**: aparece el aviso *Se borró tienda-plataforma-dev* y el proyecto desaparece de **Administrar recursos**.

> En Google Cloud real, antes de cerrar el proyecto tendrías que desactivar la **Protección contra eliminación** de
> `sql-tienda-dev` (☰ → **Cloud SQL** → `sql-tienda-dev` → **Editar** → sección **Protección de datos** → desactiva
> **Protección contra eliminación** → **Guardar**). En el simulador, cerrar el proyecto lo borra todo aunque la
> protección esté activada; la protección solo impide borrar la instancia suelta (lo viste en el Paso 5.5).

**Siguiente**: [Guía 7: editar por línea de comandos](guia07-cli-editar-entorno.md)
