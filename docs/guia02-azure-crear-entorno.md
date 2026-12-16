# Guía 2 · Azure: crear el entorno paso a paso (portal)

Esta guía lleva a la práctica la **Guía 1** (`guia01.md`) dentro del área **Azure** de la plataforma. Vas a crear, solo con
el portal y sin escribir comandos, el entorno de la tienda online: red, registro de imágenes, clúster de Kubernetes,
secretos, bases de datos, mensajería, observabilidad y unas reglas mínimas de gobierno.

## Qué vas a conseguir

Al terminar tendrás **2 grupos de recursos** y **12 recursos** en la suscripción *Development*:

- En `rg-tienda-shared` (piezas compartidas por todos los entornos): el registro de imágenes `acrtienda`, el área de
  logs `log-tienda-dev` y la monitorización de aplicaciones `appi-tienda-dev`.
- En `rg-tienda-dev` (el entorno de desarrollo): la red `vnet-tienda-dev`, el cortafuegos `nsg-tienda-web`, la identidad
  `id-tienda-aks`, el clúster `aks-tienda-dev`, el almacén de secretos `kv-tienda-dev` y los servicios de datos
  `psql-tienda-dev`, `redis-tienda-dev`, `cosmos-tienda-dev` y `sb-tienda-dev`.
- Una alerta de CPU, un presupuesto y un bloqueo contra borrados.

## Requisitos

- Tener cuenta en la plataforma y haber iniciado sesión.
- Haber leído la Guía 1 (explica qué es cada pieza y por qué se usa).
- Tiempo estimado: 60–90 minutos. Puedes parar entre pasos: todo lo que creas queda guardado en tu cuenta.

## Antes de empezar

1. En el menú lateral de la plataforma (a la izquierda), haz clic en **Azure**. Se abre el portal de Azure simulado.
   La primera vez se crea tu propio *tenant* (tu copia privada de Azure) con datos de ejemplo: las suscripciones
   *Development*, *Production* y *Sandbox* y grupos como `rg-web-prod` o `rg-app-dev`. **No los borres**: no
   molestan y sirven de referencia.
2. Comprueba el idioma: si los menús salen en inglés, haz clic en el círculo con tus iniciales (arriba a la derecha),
   y en la fila **Language** pulsa **ES**.
3. Averigua tu correo del portal: haz clic en el círculo con tus iniciales (arriba a la derecha). Debajo de tu nombre
   aparece un correo con la forma `<usuario>@contoso.onmicrosoft.com`, donde `<usuario>` es el nombre con el que entras
   en la plataforma, en minúsculas. Apúntalo: es el que verás en el **Registro de actividad** como autor de tus cambios
   y el que usarás como valor de la etiqueta `owner` en la Guía 4. Cierra el menú haciendo clic fuera de él.

Cosas que conviene saber del simulador:

- Todo es simulado: no se crea nada en Azure real ni se paga nada. Los importes son orientativos.
- El menú lateral del portal tiene arriba el botón **Crear un recurso** y debajo entradas como **Grupos de recursos**,
  **Todos los recursos**, **Administración de costos**, **Registro de actividad** y, en la sección **Gobernanza y
  operaciones**, **Azure Policy** y **Resource Graph Explorer**.
- **Crear un recurso** abre siempre un asistente de 4 pasos: **1 Conceptos básicos → 2 Configuración avanzada →
  3 Etiquetas → 4 Revisar y crear**. Se avanza con el botón **Siguiente** (abajo a la derecha), se retrocede con
  **Atrás** y al final se pulsa **Crear recurso**. Al crear, el portal abre automáticamente la página del recurso.
- La página de cada recurso tiene pestañas: **Información general**, **Configuración del servicio** (solo en los
  recursos que tienen elementos internos, como subredes o secretos), **Propiedades**, **Etiquetas**, **Alertas**,
  **Control de acceso (IAM)**, **Bloqueos**, **Directivas** y **Registro de actividad**.

### Términos básicos

- **Suscripción**: la "cuenta de facturación" de Azure. Todo lo que crees se cobra a una suscripción. Aquí usarás
  *Development*.
- **Grupo de recursos**: una carpeta lógica que agrupa recursos que se crean, se gestionan y se borran juntos.
- **Región**: el centro de datos donde vive el recurso. Usarás `westeurope` (Países Bajos).
- **Etiqueta** (*tag*): una pareja **nombre = valor** que pegas a un recurso para clasificarlo (proyecto, entorno,
  responsable…) y poder filtrar y repartir costos. En el portal, cada etiqueta se escribe en **dos cajas separadas**:
  la de la izquierda es el nombre y la de la derecha es el valor. Por cada etiqueta hay que pulsar una vez
  **Agregar etiqueta**.

## Nombres que vas a usar

| Pieza | Nombre | Grupo de recursos |
| :--- | :--- | :--- |
| Grupo compartido | `rg-tienda-shared` | — (suscripción *Development*, región `westeurope`) |
| Grupo del entorno | `rg-tienda-dev` | — (suscripción *Development*, región `westeurope`) |
| Red virtual | `vnet-tienda-dev` (espacio `10.20.0.0/16`) | `rg-tienda-dev` |
| Grupo de seguridad de red (NSG) | `nsg-tienda-web` | `rg-tienda-dev` |
| Registro de contenedores | `acrtienda` | `rg-tienda-shared` |
| Log Analytics | `log-tienda-dev` | `rg-tienda-shared` |
| Application Insights | `appi-tienda-dev` | `rg-tienda-shared` |
| Identidad administrada | `id-tienda-aks` | `rg-tienda-dev` |
| Clúster AKS | `aks-tienda-dev` | `rg-tienda-dev` |
| Key Vault | `kv-tienda-dev` | `rg-tienda-dev` |
| PostgreSQL | `psql-tienda-dev` | `rg-tienda-dev` |
| Redis | `redis-tienda-dev` | `rg-tienda-dev` |
| Cosmos DB (API MongoDB) | `cosmos-tienda-dev` | `rg-tienda-dev` |
| Service Bus | `sb-tienda-dev` | `rg-tienda-dev` |

**Etiquetas de esta guía** (todas las piezas llevan exactamente dos):

| Dónde está el recurso | Etiqueta 1 (nombre = valor) | Etiqueta 2 (nombre = valor) |
| :--- | :--- | :--- |
| `rg-tienda-shared` y todo lo que hay dentro | `proyecto` = `tienda` | `entorno` = `shared` |
| `rg-tienda-dev` y todo lo que hay dentro | `proyecto` = `tienda` | `entorno` = `dev` |

Las etiquetas `owner` (responsable) y `costCenter` (centro de costo) **no** se ponen en esta guía: las añadirás en el
Paso 1 de la Guía 4, que practica justamente cómo corregir etiquetas que faltan.

---

## Paso 1: Grupos de recursos

**Por qué**: separar lo compartido (`rg-tienda-shared`) de lo que es solo del entorno de desarrollo (`rg-tienda-dev`)
permite borrar o rehacer el entorno sin tocar el registro de imágenes ni los logs.

### 1.1 Crear `rg-tienda-shared`

1. En el menú lateral del portal, haz clic en **Grupos de recursos**. Se abre la lista de grupos.
2. Arriba a la derecha, pulsa el botón azul **Crear grupo de recursos**. Se abre la ventana **Crear un grupo de
   recursos**.
3. Rellena los campos:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `rg-tienda-shared` |
   | Suscripción | `Development` |
   | Región | `westeurope` |

4. En la sección **Etiquetas** de la misma ventana, pulsa **Agregar etiqueta** dos veces. Aparecen dos filas, cada una
   con dos cajas: la izquierda (texto gris «p. ej., env») es el **nombre** y la derecha (texto gris «p. ej., prod») es
   el **valor**.
5. Rellena las dos filas:

   | Fila | Nombre (caja izquierda) | Valor (caja derecha) |
   | :--- | :--- | :--- |
   | 1 | `proyecto` | `tienda` |
   | 2 | `entorno` | `shared` |

6. Pulsa **Crear** (abajo a la derecha de la ventana). Aparece el aviso «Grupo de recursos creado.» y el portal abre la
   página del grupo `rg-tienda-shared`.

### 1.2 Crear `rg-tienda-dev`

1. En el menú lateral del portal, haz clic en **Grupos de recursos**.
2. Pulsa el botón azul **Crear grupo de recursos**.
3. Rellena los campos:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `rg-tienda-dev` |
   | Suscripción | `Development` |
   | Región | `westeurope` |

4. En **Etiquetas**, pulsa **Agregar etiqueta** dos veces.
5. Rellena las dos filas:

   | Fila | Nombre (caja izquierda) | Valor (caja derecha) |
   | :--- | :--- | :--- |
   | 1 | `proyecto` | `tienda` |
   | 2 | `entorno` | `dev` |

6. Pulsa **Crear**. Se abre la página del grupo `rg-tienda-dev`.

✅ **Comprueba**: en el menú lateral pulsa **Grupos de recursos**. En la lista aparecen `rg-tienda-dev` y
`rg-tienda-shared`, en la columna **Suscripción** pone *Development* (con `westeurope` debajo), en **Etiquetas** se
ven sus dos etiquetas y en **Recursos** pone `0`.

❌ **Si no lo ves**: si sale «El nombre es obligatorio y debe tener entre 2 y 90 caracteres», revisa que el nombre no
tenga espacios. Si sale «Ya existe un elemento con esos datos», el grupo ya estaba creado: búscalo en la lista.

---

## Paso 2: Red (VNet, subredes y NSG)

**Por qué**: el clúster y las bases de datos necesitan una red privada propia, dividida en zonas (subredes), y un
cortafuegos que decida qué tráfico entra desde Internet.

Términos:

- **Red virtual (VNet)**: tu red privada en Azure. Tiene un **espacio de direcciones**, el rango de IP privadas que
  puede usar.
- **CIDR / prefijo**: forma de escribir un rango de IP. `10.20.0.0/16` significa "las IP que empiezan por `10.20.`"
  (65 536 direcciones); cuanto mayor es el número tras la barra, más pequeño es el rango (`/24` = 256 direcciones).
- **Subred**: un trozo del espacio de direcciones de la VNet. Sus rangos no pueden solaparse entre sí.
- **Delegación**: marcar una subred como reservada para un servicio concreto de Azure (aquí, PostgreSQL).
- **NSG (grupo de seguridad de red)**: un cortafuegos con reglas que permiten (*Allow*) o deniegan (*Deny*) tráfico.
  Cada regla tiene una **prioridad**: se evalúan de menor a mayor número y gana la primera que coincide.

### 2.1 Crear la red virtual `vnet-tienda-dev`

1. En el menú lateral del portal, pulsa **Crear un recurso**.
2. En la caja **Buscar en Marketplace**, escribe `Red virtual` y haz clic en la tarjeta que se llama exactamente
   **Red virtual** (categoría *Redes*). Se abre el asistente en **1 Conceptos básicos**.
3. Rellena (elige primero la suscripción, porque al cambiarla se reinicia el grupo de recursos):

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `vnet-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**. Estás en **2 Configuración avanzada**.
5. Rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Espacio de direcciones | `10.20.0.0/16` (borra el `10.0.0.0/16` que viene escrito) |
   | Subredes | `3` (déjalo como está; es solo un contador, las subredes reales se crean en 2.2) |
   | Servidores DNS | `Azure provided` (déjalo como está) |

6. Pulsa **Siguiente**. Estás en **3 Etiquetas**.
7. Pulsa **Agregar etiqueta** dos veces.
8. Rellena:

   | Fila | Nombre | Valor |
   | :--- | :--- | :--- |
   | 1 | `proyecto` | `tienda` |
   | 2 | `entorno` | `dev` |

9. Pulsa **Siguiente**. Estás en **4 Revisar y crear**: el resumen muestra *Development*, `rg-tienda-dev`,
   `vnet-tienda-dev`, `westeurope` y **Etiquetas: 2**.
10. Pulsa **Crear recurso**. Aparece «Implementación en curso» y después se abre la página de `vnet-tienda-dev`.

### 2.2 Crear las tres subredes

Estás en la página de `vnet-tienda-dev` (si no, en el menú lateral pulsa **Todos los recursos**, escribe
`vnet-tienda-dev` en **Filtrar recursos por nombre** y haz clic en el nombre `vnet-tienda-dev`).

1. Haz clic en la pestaña **Configuración del servicio**. Debajo aparecen unos botones redondeados: **Subredes (0)**,
   **Emparejamientos (0)** y **Rutas definidas por el usuario (UDR) (0)**. **Subredes** ya está seleccionado.
2. Pulsa **Agregar** (botón azul a la derecha). Se abre la ventana **Agregar · Subredes**.
3. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `snet-aks` |
   | Prefijo (CIDR) | `10.20.0.0/22` |
   | NSG asociado | déjalo vacío (se rellena en 2.5) |
   | Delegación | `None` (déjalo como está) |
   | Directivas de punto de conexión privado | desactivado (déjalo como está) |

   `snet-aks` es la subred de los nodos y pods del clúster; `/22` da 1 024 direcciones.
4. Pulsa **Agregar** otra vez.
5. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `snet-data` |
   | Prefijo (CIDR) | `10.20.8.0/24` |
   | NSG asociado | déjalo vacío |
   | Delegación | `Microsoft.DBforPostgreSQL/flexibleServers` |
   | Directivas de punto de conexión privado | desactivado |

   La delegación reserva esta subred para el servidor PostgreSQL, que así queda dentro de la red y sin IP pública.
6. Pulsa **Agregar** otra vez.
7. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `snet-endpoints` |
   | Prefijo (CIDR) | `10.20.9.0/24` |
   | NSG asociado | déjalo vacío |
   | Delegación | `None` |
   | Directivas de punto de conexión privado | desactivado |

   Esta subred queda reservada para futuros *puntos de conexión privados* (accesos privados a servicios como Key Vault).

✅ **Comprueba**: el botón pone **Subredes (3)** y la tabla muestra `snet-aks` (con «1019 IP utilizables»),
`snet-data` y `snet-endpoints` (con «251 IP utilizables» cada una). Azure reserva 5 IP de cada subred.

❌ **Si no lo ves**: si en la ventana sale «…no está dentro del espacio de direcciones…», el espacio de la VNet no es
`10.20.0.0/16`: ve a la pestaña **Propiedades**, corrige **Espacio de direcciones** y pulsa **Guardar propiedades**. Si
sale «…se superpone con…», has escrito mal un prefijo. Si sale «…no está alineado a su máscara», el prefijo tiene un
error de tecleo (por ejemplo `10.20.1.0/22` en lugar de `10.20.0.0/22`).

### 2.3 Crear el NSG `nsg-tienda-web`

1. En el menú lateral del portal, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Grupo de seguridad` y haz clic en la tarjeta **Grupo de seguridad de red**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `nsg-tienda-web` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** deja los dos campos como están: **Reglas de seguridad** `4` y **Puertos de entrada**
   `80,443`. Mientras el NSG no tenga reglas propias, el simulador muestra reglas de ejemplo para esos puertos; en cuanto
   agregues tus reglas (2.4), mandan solo las tuyas.
6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `nsg-tienda-web`.

### 2.4 Agregar las reglas de seguridad

Estás en la página de `nsg-tienda-web`.

1. Haz clic en la pestaña **Configuración del servicio**. Está seleccionado **Reglas de seguridad (0)**.
2. Pulsa **Agregar**. Se abre **Agregar · Reglas de seguridad**.
3. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Prioridad | `100` |
   | Nombre | `Allow-HTTPS` |
   | Dirección | `Inbound` (entrada) |
   | Puerto | `443` |
   | Protocolo | `TCP` |
   | Origen | `Internet` |
   | Destino | `Any` |
   | Acción | `Allow` |

4. Pulsa **Agregar** otra vez.
5. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Prioridad | `200` |
   | Nombre | `Deny-SSH-Internet` |
   | Dirección | `Inbound` |
   | Puerto | `22` |
   | Protocolo | `TCP` |
   | Origen | `Internet` |
   | Destino | `Any` |
   | Acción | `Deny` |

   Así nadie puede intentar entrar por SSH (puerto 22) desde Internet.

✅ **Comprueba**: la tabla muestra las dos reglas ordenadas por prioridad: `100 Allow-HTTPS … Allow` y
`200 Deny-SSH-Internet … Deny`.

### 2.5 Asociar el NSG a la subred `snet-aks`

1. En el menú lateral, pulsa **Todos los recursos**, escribe `vnet-tienda-dev` en **Filtrar recursos por nombre** y haz
   clic en el nombre `vnet-tienda-dev`.
2. Haz clic en la pestaña **Configuración del servicio** (queda seleccionado **Subredes (3)**).
3. En la fila `snet-aks`, pulsa el botón del lápiz (**Editar**). Se abre **Editar · Subredes**.
4. En **NSG asociado** escribe `nsg-tienda-web` y pulsa **Guardar**.

✅ **Comprueba**: en la fila `snet-aks`, la columna **NSG asociado** pone `nsg-tienda-web`.

### 2.6 Probar el NSG con la comprobación del flujo de IP

**Por qué**: la *Comprobación del flujo de IP (Network Watcher)* simula un paquete y te dice qué regla lo deja pasar o
lo para. Es la forma de comprobar un cortafuegos sin adivinar.

1. En el menú lateral, pulsa **Todos los recursos**, escribe `nsg-tienda-web` en **Filtrar recursos por nombre** y haz
   clic en `nsg-tienda-web`.
2. Haz clic en la pestaña **Configuración del servicio** y baja hasta la sección **Comprobación del flujo de IP
   (Network Watcher)**.
3. Rellena la prueba del puerto 22:

   | Campo | Valor |
   | :--- | :--- |
   | Dirección | `Inbound` |
   | Protocolo | `TCP` |
   | Puerto | `22` |
   | Origen | `Internet` |

4. Lee el resultado (se actualiza solo, no hay botón).
5. Cambia solo **Puerto** a `443` y lee el resultado.

✅ **Comprueba**:

| Puerto | Resultado que debes ver |
| :--- | :--- |
| `22` | **Denegado** — Regla coincidente: `Deny-SSH-Internet (200)` |
| `443` | **Permitido** — Regla coincidente: `Allow-HTTPS (100)` |

Si pruebas el `80`, sale **Denegado** por `DenyAllInBound (65500)`, una regla predeterminada que deniega todo lo que no
se haya permitido antes. Lo abrirás en la Guía 4.

---

## Paso 3: Registro de contenedores (ACR)

**Por qué**: el pipeline de CI publica aquí las imágenes Docker de la tienda y el clúster las descarga desde aquí.
Va en `rg-tienda-shared` porque lo usarán todos los entornos.

Términos: **SKU** es el nivel de producto (y de precio) de un servicio. **Repositorio** es una carpeta del registro
para una imagen (`tienda/php-api`); cada versión de la imagen se identifica con una **etiqueta de imagen** (`1.0.0`),
que no tiene nada que ver con las etiquetas de Azure.

### 3.1 Crear `acrtienda`

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Registro de contenedores` y haz clic en la tarjeta **Registro de contenedores**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-shared` |
   | Nombre | `acrtienda` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** comprueba (son los valores por defecto):

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | SKU | `Standard` | Suficiente para dev. `Premium` añade geo-replicación (lo verás en la Guía 4) |
   | Usuario administrador | desactivado | El clúster descargará imágenes con su identidad, no con usuario y contraseña |

   El aviso de abajo muestra **Costo mensual estimado: 20,00 US$ /mes**.
6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `shared`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `acrtienda`.

### 3.2 Agregar los repositorios

Estás en la página de `acrtienda`.

1. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Repositorios (0)**).
2. Haz lo siguiente **una vez por cada fila** de la tabla: pulsa **Agregar**, rellena **Repositorio** y **Etiquetas de
   imagen** con los valores de la fila, deja **Tamaño (MB)** en `120` y pulsa **Guardar**.

   | Fila | Repositorio | Etiquetas de imagen |
   | :--- | :--- | :--- |
   | 1 | `tienda/php-api` | `1.0.0` |
   | 2 | `tienda/webapp` | `1.0.0` |
   | 3 | `tienda/go-orders` | `1.0.0` |

✅ **Comprueba**: el botón pone **Repositorios (3)** y la tabla muestra los tres repositorios con `1.0.0`.

---

## Paso 4: Observabilidad base (Log Analytics y Application Insights)

**Por qué**: necesitas un sitio central donde guardar logs y métricas del clúster (Log Analytics) y otro que mida las
peticiones, errores y tiempos de respuesta de las aplicaciones (Application Insights). App Insights guarda sus datos
dentro del área de Log Analytics, así todo se consulta en un único sitio.

### 4.1 Crear `log-tienda-dev`

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Log Analytics` y haz clic en **Área de trabajo de Log Analytics**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-shared` |
   | Nombre | `log-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** comprueba (son los valores por defecto):

   | Campo | Valor | Significado |
   | :--- | :--- | :--- |
   | SKU | `PerGB2018` | Pagas por GB de datos que recibe |
   | Retención (días) | `30` | Días que se guardan los datos |
   | Límite diario (GB) | `5` | Tope diario de ingesta para no llevarte sustos en la factura |

6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `shared`.
8. Pulsa **Siguiente** y después **Crear recurso**.

### 4.2 Crear `appi-tienda-dev`

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Application Insights` y haz clic en **Application Insights**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-shared` |
   | Nombre | `appi-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Tipo de cuenta | `web` (déjalo como está) |
   | Retención (días) | `90` (déjalo como está) |
   | Área de trabajo | `log-tienda-dev` (borra el `log-contoso` que viene escrito) |

6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `shared`.
8. Pulsa **Siguiente** y después **Crear recurso**.

✅ **Comprueba**: en el menú lateral pulsa **Grupos de recursos** y haz clic en `rg-tienda-shared`; en la pestaña
**Recursos** aparecen `acrtienda`, `appi-tienda-dev` y `log-tienda-dev`.

> En Azure real añadirías **Azure Managed Grafana** conectado a Azure Monitor. El simulador no lo incluye: la parte de
> Grafana, Prometheus y Loki se practica en el área **Comandos** (ver Guía 6).

---

## Paso 5: Identidad administrada

**Por qué**: una **identidad administrada** es una "cuenta de servicio" que Azure gestiona por ti, sin contraseñas.
El clúster la usará para leer imágenes de `acrtienda` y secretos de `kv-tienda-dev`.

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Identidad` y haz clic en **Identidad administrada**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `id-tienda-aks` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**. **2 Configuración avanzada** no tiene campos (pone «Listo para crear»).
5. Pulsa **Siguiente**.
6. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
7. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `id-tienda-aks`.
8. Haz clic en la pestaña **Control de acceso (IAM)**.

✅ **Comprueba**: la pestaña muestra «No hay asignaciones de roles.». Es lo esperado: el simulador solo asigna roles a
usuarios, no a identidades. En Azure real darías a `id-tienda-aks` el rol *AcrPull* sobre `acrtienda` (descargar
imágenes) y *Key Vault Secrets User* sobre `kv-tienda-dev` (leer secretos).

---

## Paso 6: Clúster AKS

**Por qué**: AKS (Azure Kubernetes Service) es el Kubernetes gestionado donde correrán los contenedores de la tienda.

Términos: un **grupo de nodos** es un conjunto de máquinas virtuales iguales del clúster. El grupo en modo **System**
ejecuta los componentes internos de Kubernetes; el grupo en modo **User** ejecuta tus aplicaciones. Un **espacio de
nombres** (*namespace*) es una carpeta lógica dentro del clúster. La **directiva de red** (*network policy*) limita qué
pods pueden hablar con los de ese espacio de nombres.

### 6.1 Crear `aks-tienda-dev`

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Kubernetes` y haz clic en **Kubernetes Service (AKS)**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `aks-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** comprueba que todo queda así (son los valores por defecto; corrige el que no
   coincida):

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Versión de Kubernetes | `1.30.4` | Una por debajo de la más nueva (`1.31.1`): deja margen para practicar la actualización en la Guía 4 |
   | Plan de tarifa | `Standard` | Incluye SLA (garantía de disponibilidad) del plano de control |
   | Tamaño de nodo | `Standard_D2s_v3` | 2 vCPU y 8 GB por nodo: suficiente para dev |
   | Número de nodos | `3` | Nodos iniciales |
   | Configuración de red | `Azure CNI Overlay` | Los pods usan IP propias fuera de la VNet y no agotan la subred |
   | Microsoft Entra ID + Azure RBAC | activado | Se entra al clúster con identidades de Entra ID, sin certificados locales |
   | Clúster privado | desactivado | En dev se deja público; en prod se activa |
   | Container Insights | activado | Envía métricas y logs a Log Analytics |

   El aviso de abajo muestra **Costo mensual estimado: 283,00 US$ /mes** (3 nodos × 70 US$ + 73 US$ del plan
   Standard).
6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `aks-tienda-dev` con estado **En ejecución**.

### 6.2 Agregar los grupos de nodos

**Importante**: en cuanto la lista de grupos de nodos tiene algún elemento, el simulador calcula el costo del clúster a
partir de esa lista (y no de **Número de nodos**). Por eso primero se registra el grupo del sistema y después el de
aplicaciones.

Estás en la página de `aks-tienda-dev`.

1. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Grupos de nodos (0)**).
2. Pulsa **Agregar**. Se abre **Agregar · Grupos de nodos**.
3. Rellena y pulsa **Guardar** (grupo del sistema):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `systempool` (solo minúsculas y números, máximo 12 caracteres) |
   | Modo | `System` |
   | Tamaño de nodo | `Standard_D2s_v3` |
   | Nodos | `3` |
   | Escalado automático | activado |
   | SO | `Linux` |

4. Pulsa **Agregar** otra vez.
5. Rellena y pulsa **Guardar** (grupo de aplicaciones):

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `userpool` |
   | Modo | `User` |
   | Tamaño de nodo | `Standard_D4s_v3` |
   | Nodos | `2` |
   | Escalado automático | activado |
   | SO | `Linux` |

6. Haz clic en la pestaña **Información general** y mira la tarjeta **Costo mensual**.

✅ **Comprueba**: **Grupos de nodos (2)** con `systempool` y `userpool`; en **Información general**, el **Costo mensual**
ha subido de 283,00 US$ a **563,00 US$** (se suman 2 nodos `Standard_D4s_v3` de 140 US$).

❌ **Si no lo ves**: si sale «Valor no válido para «Nombre»», el nombre lleva mayúsculas, guiones o más de 12 caracteres.

### 6.3 Agregar los espacios de nombres

1. Sigues en la pestaña **Configuración del servicio** de `aks-tienda-dev`. Haz clic en el botón **Espacios de nombres
   (0)**.
2. Haz lo siguiente **una vez por cada fila** de la tabla: pulsa **Agregar**, escribe el valor de la fila en
   **Namespace**, deja **Pods** en `3`, pon **Directiva de red** como indica la fila y pulsa **Guardar**.

   | Fila | Namespace | Directiva de red | Para qué |
   | :--- | :--- | :--- | :--- |
   | 1 | `backend` | activado | APIs (`php-api`, `go-orders`); solo deben recibir tráfico del frontal |
   | 2 | `web` | desactivado | Frontal web |
   | 3 | `data` | activado | Componentes que tocan datos; muy restringido |
   | 4 | `monitoring` | desactivado | Agentes de monitorización |

✅ **Comprueba**: **Espacios de nombres (4)**, con **Directiva de red** = *Sí* en `backend` y `data`. Después haz clic
en la pestaña **Registro de actividad**: aparece *Create Kubernetes service* y una línea *Update resource* por cada
grupo de nodos y espacio de nombres que has guardado, con tu correo en **Entidad de seguridad**.

---

## Paso 7: Key Vault y secretos

**Por qué**: las contraseñas y cadenas de conexión no deben estar en el código ni en la configuración de la app. Se
guardan en un **Key Vault** (almacén cifrado) y las aplicaciones las leen con su identidad.

Términos: **secreto** = valor sensible guardado en el Key Vault (cada cambio crea una nueva **versión**).
**Eliminación temporal** = durante X días un secreto o el almacén borrado se puede recuperar. **Protección de purga** =
impide borrar definitivamente antes de que pasen esos días, ni siquiera un administrador.

### 7.1 Crear `kv-tienda-dev`

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Key Vault` y haz clic en **Key Vault**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `kv-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** comprueba (son los valores por defecto):

   | Campo | Valor |
   | :--- | :--- |
   | SKU | `Standard` |
   | Días de eliminación temporal | `90` |
   | Protección de purga | activado |

6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `kv-tienda-dev`.

### 7.2 Agregar los secretos

Estás en la página de `kv-tienda-dev`. Los valores son inventados (es un simulador); en un entorno real nunca se
escriben contraseñas en una guía.

1. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Secretos (0)**).
2. Haz lo siguiente **una vez por cada fila**: pulsa **Agregar**, rellena **Nombre**, **Valor** y **Expira** con los
   valores de la fila, deja **Habilitado** activado y pulsa **Guardar**. **Expira** es un campo de fecha: elige el día en
   el calendario o escríbelo en el formato que muestre el campo (normalmente dd/mm/aaaa). Si la fila dice "vacío", no
   rellenes **Expira**.

   | Fila | Nombre | Valor | Expira |
   | :--- | :--- | :--- | :--- |
   | 1 | `db-password` | `Tienda-Dev-2026!` | 31/03/2027 |
   | 2 | `redis-key` | `redis-clave-dev-001` | vacío |
   | 3 | `servicebus-connection` | `Endpoint=sb://sb-tienda-dev.servicebus.windows.net/;SharedAccessKeyName=RootManageSharedAccessKey;SharedAccessKey=clave-dev-001` | vacío |

✅ **Comprueba**: **Secretos (3)**. La columna **Valor** muestra `••••••••••` (pulsa el ojo para verlo) y cada secreto
tiene una **Versión** de 6 caracteres generada automáticamente.

### 7.3 Revisar el acceso

1. Haz clic en la pestaña **Control de acceso (IAM)**.

✅ **Comprueba**: «No hay asignaciones de roles.». En el diseño real, `id-tienda-aks` tendría el rol *Key Vault Secrets
User* y los secretos llegarían a los pods con el *Secrets Store CSI driver*; en el simulador no se puede asignar un rol
a una identidad (ver Paso 5).

---

## Paso 8: Servicios de datos

**Por qué**: la tienda necesita una base de datos relacional (pedidos, clientes), una caché, una base de datos de
documentos y una cola de mensajes. La Guía 1 pide MySQL, MongoDB, Redis y RabbitMQ; estas son las equivalencias que
ofrece el simulador:

| Necesidad (Guía 1) | Recurso en el simulador | Nota |
| :--- | :--- | :--- |
| MySQL | **Azure Database for PostgreSQL** | El simulador no tiene MySQL; el flujo de creación es el mismo |
| MongoDB | **Azure Cosmos DB** con API `MongoDB` | Compatible con los drivers de MongoDB |
| Redis | **Azure Cache for Redis** | |
| RabbitMQ | **Service Bus** (colas y temas) | |

### 8.1 PostgreSQL `psql-tienda-dev`

Término: **Burstable** es el plan más barato, para cargas pequeñas con picos ocasionales; perfecto para dev.

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `PostgreSQL` y haz clic en **Azure Database for PostgreSQL**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `psql-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Versión | `16` (déjalo como está) |
   | Plan de tarifa | `Burstable` (cámbialo: por defecto pone `GeneralPurpose`) |
   | Inicio de sesión del administrador | `pgadmin` (déjalo como está) |
   | Almacenamiento (GiB) | `128` (déjalo como está) |
   | Alta disponibilidad (zona) | desactivado (déjalo como está) |
   | Acceso público | desactivado (déjalo como está; el servidor solo es accesible desde `snet-data`) |

   El aviso muestra **Costo mensual estimado: 29,72 US$ /mes**.
6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `psql-tienda-dev`.
9. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Bases de datos (0)**).
10. Pulsa **Agregar**, escribe **Nombre** `tienda`, deja **Charset** en `UTF8` y pulsa **Guardar**.

✅ **Comprueba**: **Bases de datos (1)** con `tienda` / `UTF8`.

### 8.2 Redis `redis-tienda-dev`

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Redis` y haz clic en **Azure Cache for Redis**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `redis-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** comprueba (son los valores por defecto):

   | Campo | Valor | Significado |
   | :--- | :--- | :--- |
   | SKU | `Standard` | Dos nodos con réplica (Basic no tiene réplica) |
   | Capacidad | `C1` | Tamaño de la caché (1 GB) |
   | Puerto sin TLS (6379) | desactivado | Solo conexiones cifradas |
   | Versión mínima de TLS | `1.2` | Rechaza versiones antiguas e inseguras |

6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**.

### 8.3 Cosmos DB `cosmos-tienda-dev` (API MongoDB)

Términos: **Serverless** = pagas por operación, sin capacidad reservada (ideal con poco tráfico). **Nivel de
coherencia Session** = cada cliente lee siempre sus propias escrituras. **Clave de partición** = el campo de los
documentos que Cosmos usa para repartirlos entre servidores; `/clienteId` agrupa los pedidos de cada cliente.

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Cosmos` y haz clic en **Azure Cosmos DB**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `cosmos-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | API | `MongoDB` (cámbialo: por defecto pone `NoSQL`) |
   | Modo de capacidad | `Serverless` (cámbialo: por defecto pone `Provisioned`) |
   | Nivel de coherencia | `Session` (déjalo como está) |
   | Escrituras multirregión | desactivado (déjalo como está) |
   | Directiva de copia de seguridad | `Periodic` (déjalo como está) |
   | Acceso de red público | activado (déjalo como está) |

6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `cosmos-tienda-dev`.
9. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Contenedores (0)**).
10. Pulsa **Agregar**, rellena y pulsa **Guardar**:

    | Campo | Valor |
    | :--- | :--- |
    | Base de datos | `tienda` (borra el `appdb` que viene escrito) |
    | Contenedor | `pedidos` |
    | Clave de partición | `/clienteId` (borra el `/id` que viene escrito; debe empezar por `/`) |
    | RU/s | `400` (déjalo como está; en modo Serverless no se usa) |
    | Escalado automático | desactivado |

✅ **Comprueba**: **Contenedores (1)** con `tienda` / `pedidos` / `/clienteId`.

### 8.4 Service Bus `sb-tienda-dev`

Términos: una **cola** entrega cada mensaje a un único consumidor (un pedido nuevo lo procesa un solo trabajador). Un
**tema** entrega una copia del mensaje a cada **suscripción** (un evento de pedido lo reciben, por ejemplo, facturación y
envíos). **Mensajes fallidos** (*dead-letter*) es una subcola donde van los mensajes que no se pudieron procesar o
caducaron, para revisarlos sin perderlos.

1. En el menú lateral, pulsa **Crear un recurso**.
2. En **Buscar en Marketplace** escribe `Service Bus` y haz clic en **Service Bus**.
3. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `sb-tienda-dev` |
   | Región | `westeurope` |

4. Pulsa **Siguiente**.
5. En **2 Configuración avanzada** deja los valores por defecto: **SKU** `Standard` (Basic no tiene temas),
   **Versión mínima de TLS** `1.2`, **Autenticación local (SAS)** activado.
6. Pulsa **Siguiente**.
7. En **3 Etiquetas** pulsa **Agregar etiqueta** dos veces y rellena: fila 1 `proyecto` = `tienda`; fila 2
   `entorno` = `dev`.
8. Pulsa **Siguiente** y después **Crear recurso**. Se abre la página de `sb-tienda-dev`.
9. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Colas (0)**).
10. Pulsa **Agregar**, rellena y pulsa **Guardar**:

    | Campo | Valor |
    | :--- | :--- |
    | Cola | `pedidos-nuevos` |
    | Tamaño máx. (MB) | `1024` (déjalo como está) |
    | Sesiones (FIFO) | desactivado |
    | Mensajes fallidos al expirar | activado (déjalo como está) |
    | Mensajes activos | `0` (déjalo como está) |

11. Haz clic en el botón **Temas (0)**.
12. Pulsa **Agregar**, escribe **Tema** `eventos-pedido`, en **Suscripciones** escribe `2` y pulsa **Guardar**.

✅ **Comprueba**: **Colas (1)** con `pedidos-nuevos` y **Temas (1)** con `eventos-pedido` y `2` suscripciones.

Las cadenas de conexión de estos servicios se guardan como secretos en `kv-tienda-dev` (ya lo hiciste en el Paso 7.2
con `redis-key` y `servicebus-connection`), nunca en la configuración de la aplicación.

---

## Paso 9: Gobierno mínimo (alerta, presupuesto y bloqueo)

**Por qué**: antes de dar el entorno por terminado hay que enterarse de los problemas (alerta), controlar el gasto
(presupuesto) y evitar borrados accidentales de lo compartido (bloqueo).

### 9.1 Alerta de CPU en el clúster

Términos: una **alerta** avisa cuando una métrica cumple una condición. La **gravedad** indica su urgencia, de *Sev 1*
(crítica) a *Sev 4* (informativa). En el simulador no se envía ningún aviso real.

1. En el menú lateral, pulsa **Todos los recursos**, escribe `aks-tienda-dev` en **Filtrar recursos por nombre** y haz
   clic en `aks-tienda-dev`.
2. Haz clic en la pestaña **Alertas**.
3. Pulsa **Nueva alerta**. Se abre la ventana **Crear regla de alerta**.
4. Rellena y pulsa **Crear**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre de la alerta | `cpu-nodos-alta` |
   | Gravedad | `Sev 2 (alta)` |
   | Recurso de destino | `aks-tienda-dev` (ya viene puesto y no se puede cambiar) |
   | Condición | `Percentage CPU > 80 durante 5 minutos` (es texto libre) |
   | Estado | activado («Habilitado») |

✅ **Comprueba**: la pestaña **Alertas (1)** muestra `cpu-nodos-alta`, gravedad *Sev2* y el interruptor de **Estado**
activado.

### 9.2 Presupuesto

Término: un **presupuesto** es un importe máximo de gasto por periodo; Azure avisa al acercarse o superarlo. En el
simulador el ámbito de un presupuesto es siempre una **suscripción** (no se puede limitar a un grupo de recursos) y el
campo **Gastado** se escribe a mano.

1. En el menú lateral, pulsa **Grupos de recursos** y anota el valor de la columna **Costo mensual estimado** de
   `rg-tienda-dev`. Debe ser **652,72 US$** (AKS 563 + PostgreSQL 29,72 + Redis 40 + Service Bus 10 + Key Vault 5 +
   Cosmos DB 5; la red, el NSG y la identidad no cuestan nada).
2. En el menú lateral, pulsa **Administración de costos**. Se abre la página de presupuestos.
3. Pulsa **Crear presupuesto** (arriba a la derecha). Se abre la ventana **Crear presupuesto**.
4. Rellena y pulsa **Crear**:

   | Campo | Valor | Por qué |
   | :--- | :--- | :--- |
   | Nombre del presupuesto | `presupuesto-tienda-dev` | |
   | Ámbito | `Development` | La suscripción del entorno |
   | Importe del presupuesto | `1500` | Algo más del doble del costo actual: deja margen para la Guía 4 |
   | Gastado | `653` | El costo de `rg-tienda-dev` redondeado |
   | Período | `Mensual` | |

✅ **Comprueba**: la tabla muestra `presupuesto-tienda-dev`, *Development*, importe 1500, **Uso** «44% del presupuesto» y
estado **Dentro del presupuesto**.

### 9.3 Bloqueo contra borrado en `rg-tienda-shared`

Término: un **bloqueo** protege un ámbito (suscripción, grupo o recurso) y todo lo que contiene. El tipo **Eliminar
(CanNotDelete)** deja leer y modificar, pero impide borrar; el tipo **Solo lectura (ReadOnly)** impide además cualquier
cambio. Se aplica a todos, incluidos los administradores.

1. En el menú lateral, pulsa **Grupos de recursos** y haz clic en el nombre `rg-tienda-shared`.
2. Haz clic en la pestaña **Bloqueos**.
3. Pulsa **Agregar bloqueo**. Se abre la ventana **Agregar bloqueo**.
4. Rellena y pulsa **Crear**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre del bloqueo | `no-borrar-shared` |
   | Tipo de bloqueo | `Eliminar (CanNotDelete)` (déjalo como está) |
   | Notas | `Registro y observabilidad compartidos: no borrar` |
   | Ámbito | `rg-tienda-shared` (ya viene puesto) |

✅ **Comprueba**: la tabla de **Bloqueos (1)** muestra `no-borrar-shared` con el tipo *Eliminar (CanNotDelete)*. Si
pasas a otra pestaña del grupo (por ejemplo **Información general**), arriba aparece el aviso amarillo «Bloqueos
activos: no-borrar-shared (CanNotDelete · rg-tienda-shared)».

---

## Paso 10: Verificación final

**Por qué**: comprobar con varias herramientas que no falta nada y que todo está bien etiquetado antes de pasar a la
Guía 4.

### 10.1 Todos los recursos

1. En el menú lateral, pulsa **Todos los recursos**.
2. En **Filtrar recursos por nombre** escribe `tienda`.

✅ **Comprueba**: a la derecha pone **12 recursos**: los 12 de la tabla *Nombres que vas a usar*. Si en el desplegable
**Todos los grupos** eliges `rg-tienda-dev` deben quedar 9, y con `rg-tienda-shared`, 3.

### 10.2 Resource Graph Explorer

Término: **Resource Graph** permite consultar todos tus recursos con **KQL**, un lenguaje de consultas que encadena
operaciones con `|` (filtrar con `where`, agrupar con `summarize`, elegir columnas con `project`).

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Resource Graph Explorer**.
2. Haz clic dentro de la caja **Consulta**, borra su contenido (Ctrl+A y Supr) y escribe:

   ```kusto
   Resources
   | where tags.proyecto =~ 'tienda'
   | summarize count() by type
   ```

   (`=~` compara sin distinguir mayúsculas y minúsculas.)
3. Pulsa **Ejecutar consulta**.

✅ **Comprueba**: en **Resultados** aparecen **12 filas** (una por tipo de recurso), cada una con `count_` = `1`.

❌ **Si no lo ves**: si salen menos de 12, a algún recurso le falta la etiqueta `proyecto` o está mal escrita. Ábrelo
(menú **Todos los recursos** → filtra por su nombre → clic en el nombre), ve a la pestaña **Etiquetas**, corrígela y
pulsa **Guardar etiquetas**.

### 10.3 Registro de actividad

1. En el menú lateral, pulsa **Registro de actividad**.
2. En la caja **Buscar por operación, recurso o usuario** escribe `tienda`.

✅ **Comprueba**: aparecen operaciones como *Create virtual network*, *Create Kubernetes service*, *Create resource* y
*Update resource* sobre tus recursos, todas con estado **Correcto** y con tu correo en **Entidad de seguridad**.

### 10.4 Exportar la plantilla del entorno

Término: una **plantilla ARM** es un fichero JSON que describe recursos de Azure; sirve para volver a crearlos o
modificarlos "como código". La usarás en la Guía 4.

1. En el menú lateral, pulsa **Grupos de recursos** y haz clic en el nombre `rg-tienda-dev`.
2. Pulsa el botón **Exportar plantilla** (arriba, junto al título).

✅ **Comprueba**: aparece el aviso «Plantilla ARM de todo el grupo de recursos descargada» y en tu carpeta de descargas
hay un fichero `rg-tienda-dev-template.json` con los 9 recursos del grupo. Es tu infraestructura como código de
partida.

---

**Siguiente**: [Guía 4: actualizar el entorno de Azure](guia04-azure-actualizar-entorno.md) ·
[Guía 6: crear el entorno por línea de comandos](guia06-cli-crear-entorno.md) ·
Equivalente en Google Cloud: [Guía 3](guia03-gcp-crear-entorno.md)
