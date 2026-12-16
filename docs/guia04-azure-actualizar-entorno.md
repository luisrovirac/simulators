# Guía 4 · Azure: actualizar el entorno paso a paso (portal)

Esta guía parte del entorno que dejaste al terminar la [Guía 2](guia02-azure-crear-entorno.md) y lo hace evolucionar
como en el día a día de un SRE/DevOps: corregir etiquetas, escalar, actualizar Kubernetes, publicar imágenes, rotar
secretos, cambiar la red y los datos, ajustar costos y aplicar gobierno.

## Qué vas a conseguir

- Los 12 recursos y los 2 grupos con las etiquetas `owner` y `costCenter`, y una directiva que las mantiene.
- El clúster `aks-tienda-dev` escalado, con un grupo de nodos extra y actualizado a Kubernetes `1.31.1`.
- Una imagen nueva en `acrtienda`, un secreto rotado, una clave de cifrado y una subred nueva.
- Servicios de datos redimensionados, observabilidad y presupuesto ajustados.
- Un bloqueo y una directiva de regiones en `rg-tienda-dev`, un recurso movido de grupo y un cambio aplicado con una
  plantilla ARM previsualizada con What-If.

## Requisitos

- Haber terminado **todos** los pasos de la Guía 2. Cada paso de esta guía indica de qué paso de la Guía 2 depende.
- Saber tu correo del portal: haz clic en el círculo con tus iniciales (arriba a la derecha del portal). Debajo de tu
  nombre aparece `<usuario>@contoso.onmicrosoft.com`, donde `<usuario>` es el nombre con el que entras en la plataforma,
  en minúsculas. En esta guía lo llamamos **tu correo**.
- Tiempo estimado: 60–90 minutos.

## Reglas de oro para cada cambio

1. **Antes**: mira el **Costo mensual** en la pestaña **Información general** del recurso y si tiene bloqueos (pestaña
   **Bloqueos**).
2. **Durante**: cambia una sola cosa y guarda. Según la pestaña, el botón es **Guardar propiedades** (pestaña
   **Propiedades**), **Guardar etiquetas** (pestaña **Etiquetas**) o **Guardar** (ventanas de **Configuración del
   servicio**).
3. **Después**: abre la pestaña **Registro de actividad** del recurso: el cambio aparece como *Update resource* con tu
   correo.

En la vida real, cada cambio se hace primero en dev y después en pre y en prod, en ese orden.

**Cómo abrir un recurso** (se usa en toda la guía): en el menú lateral del portal pulsa **Todos los recursos**, escribe
el nombre del recurso en la caja **Filtrar recursos por nombre** y haz clic en el nombre en la lista. Cada paso te dice
qué nombre escribir.

---

## Paso 1: Corregir y completar etiquetas

Depende de: Guía 2, Paso 1 a Paso 8 (los 12 recursos con las etiquetas `proyecto` y `entorno`).

**Por qué**: sin la etiqueta `owner` no sabes a quién preguntar por un recurso, y sin `costCenter` no puedes repartir
la factura. Primero localizas qué recursos no la tienen, después la añades y por último pones una regla para que no
vuelva a pasar.

### 1.1 Encontrar los recursos sin `owner`

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Resource Graph Explorer**.
2. Haz clic dentro de la caja **Consulta**, borra su contenido (Ctrl+A y Supr) y escribe:

   ```kusto
   Resources
   | where resourceGroup startswith 'rg-tienda'
   | where isempty(tags.owner)
   | project name, type, resourceGroup
   ```

   (`isempty(tags.owner)` = "la etiqueta `owner` no existe o está vacía").
3. Pulsa **Ejecutar consulta**.

✅ **Comprueba**: en **Resultados** aparecen **12 filas**, las de la tabla de 1.2. Es lo esperado: en la Guía 2 no se puso
`owner` a ningún recurso.

### 1.2 Añadir `owner` y `costCenter` a cada recurso

Haz los pasos 1 a 6 **una vez por cada fila** de esta tabla (12 veces en total):

| Fila | Recurso | Grupo de recursos |
| :--- | :--- | :--- |
| 1 | `acrtienda` | `rg-tienda-shared` |
| 2 | `log-tienda-dev` | `rg-tienda-shared` |
| 3 | `appi-tienda-dev` | `rg-tienda-shared` |
| 4 | `vnet-tienda-dev` | `rg-tienda-dev` |
| 5 | `nsg-tienda-web` | `rg-tienda-dev` |
| 6 | `id-tienda-aks` | `rg-tienda-dev` |
| 7 | `aks-tienda-dev` | `rg-tienda-dev` |
| 8 | `kv-tienda-dev` | `rg-tienda-dev` |
| 9 | `psql-tienda-dev` | `rg-tienda-dev` |
| 10 | `redis-tienda-dev` | `rg-tienda-dev` |
| 11 | `cosmos-tienda-dev` | `rg-tienda-dev` |
| 12 | `sb-tienda-dev` | `rg-tienda-dev` |

1. En el menú lateral, pulsa **Todos los recursos**, escribe el nombre de la fila en **Filtrar recursos por nombre** y
   haz clic en ese nombre.
2. Haz clic en la pestaña **Etiquetas**. Ves dos filas ya rellenas: `proyecto` y `entorno`.
3. Pulsa **Agregar etiqueta** dos veces. Aparecen dos filas vacías debajo.
4. Rellena las dos filas nuevas (caja izquierda = nombre, caja derecha = valor):

   | Fila nueva | Nombre | Valor |
   | :--- | :--- | :--- |
   | 1 | `owner` | tu correo (por ejemplo, si entras en la plataforma como `laura`, escribe `laura@contoso.onmicrosoft.com`) |
   | 2 | `costCenter` | `plataforma` |

5. Pulsa **Guardar etiquetas** (arriba a la derecha de la tarjeta).
6. Comprueba que aparece el aviso «Etiquetas guardadas.» y que la pestaña pone **Etiquetas 4**.

❌ **Si no lo ves**: «Ya existe una etiqueta con ese nombre» significa que has escrito dos veces el mismo nombre; borra la
fila sobrante con el icono de la papelera.

### 1.3 Añadir las mismas dos etiquetas a los grupos de recursos

Haz los pasos 1 a 5 **una vez por cada grupo**: primero `rg-tienda-dev` y después `rg-tienda-shared`.

1. En el menú lateral, pulsa **Grupos de recursos** y haz clic en el nombre del grupo.
2. Haz clic en la pestaña **Etiquetas**.
3. Pulsa **Agregar etiqueta** dos veces.
4. Rellena las dos filas nuevas: fila 1 `owner` = tu correo; fila 2 `costCenter` = `plataforma`.
5. Pulsa **Guardar etiquetas**.

(La guía original decía "Editar grupo de recursos": el botón **Editar** de la página del grupo solo cambia nombre y
región; las etiquetas se editan en la pestaña **Etiquetas**.)

### 1.4 Evitar que vuelva a pasar con Azure Policy

Términos: **Azure Policy** aplica reglas automáticas a los recursos de un ámbito. Cada regla tiene un **efecto**:
*Deny* rechaza la operación, *Audit* solo la marca como "no conforme" y *Modify* corrige el recurso al crearlo o
actualizarlo. La directiva que vas a asignar copia la etiqueta `owner` del grupo al recurso cuando al recurso le falta.

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Azure Policy**.
2. Haz clic en la pestaña **Definiciones**.
3. En la fila **Heredar una etiqueta del grupo de recursos si falta**, pulsa **Asignar**. Se abre la ventana **Asignar
   directiva**.
4. Rellena y pulsa **Asignar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre de la asignación | `heredar-owner-tienda-dev` |
   | Ámbito | `Grupo de recursos: rg-tienda-dev` |
   | Efecto | `Modify` (déjalo como está) |
   | Nombre de etiqueta | `owner` (borra el `env` que viene escrito) |

✅ **Comprueba**:

- Se abre la pestaña **Asignaciones** con `heredar-owner-tienda-dev`, ámbito `rg-tienda-dev`, efecto *Modify* y
  parámetro `tagName=owner`.
- Vuelve a **Resource Graph Explorer**, pega la consulta de 1.1 y pulsa **Ejecutar consulta**: ahora sale **0 filas**
  («No se encontraron resultados»).
- Abre `kv-tienda-dev` (menú **Todos los recursos** → filtra `kv-tienda-dev` → clic en el nombre) y haz clic en la
  pestaña **Directivas**: la fila `heredar-owner-tienda-dev` pone **Conforme**.

---

## Paso 2: Escalar el clúster AKS

Depende de: Guía 2, Paso 6 (grupos de nodos `systempool` y `userpool`).

**Por qué**: escalar es añadir capacidad cuando hay más carga. Se hace por grupo de nodos: más nodos (escalado
horizontal) o nodos más grandes (vertical).

Nota sobre el simulador: el campo **Número de nodos** de la pestaña **Propiedades** solo se usa cuando el clúster no tiene
grupos de nodos. Como en la Guía 2 creaste `systempool` y `userpool`, el tamaño y el costo del clúster salen de la
lista **Grupos de nodos**, y ahí es donde se escala.

1. Abre `aks-tienda-dev` (menú **Todos los recursos** → filtra `aks-tienda-dev` → clic en el nombre). En **Información
   general**, la tarjeta **Costo mensual** pone **563,00 US$**.
2. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Grupos de nodos (2)**).
3. En la fila `systempool`, pulsa el lápiz (**Editar**). Se abre **Editar · Grupos de nodos**.
4. Cambia **Nodos** de `3` a `4`, deja el resto como está y pulsa **Guardar**.
5. En la fila `userpool`, pulsa el lápiz (**Editar**).
6. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nodos | `3` (antes `2`) |
   | Tamaño de nodo | `Standard_D4s_v3` (déjalo como está) |
   | Escalado automático | activado (déjalo como está) |

   En Azure real, el escalado automático se configura con un mínimo y un máximo de nodos (por ejemplo 2 y 5). El
   simulador solo tiene el interruptor, sin mínimo ni máximo.
7. Pulsa **Agregar** para crear un grupo para cargas especiales (procesos por lotes que usan mucha memoria).
8. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `batchpool` |
   | Modo | `User` |
   | Tamaño de nodo | `Standard_E4s_v3` (máquina con más memoria) |
   | Nodos | `0` |
   | Escalado automático | activado |
   | SO | `Linux` |

   Con 0 nodos no cuesta nada: el escalado automático crearía nodos solo cuando haya pods que los necesiten.
9. Haz clic en la pestaña **Información general**.

✅ **Comprueba**: **Grupos de nodos (3)** y **Costo mensual** **773,00 US$** (4 × 70 + 3 × 140 + 0 × 180 + 73 del plan).

---

## Paso 3: Actualizar la versión de Kubernetes

Depende de: Guía 2, Paso 6.1 (clúster creado con la versión `1.30.4`).

**Por qué**: cada versión menor de Kubernetes tiene soporte limitado; hay que actualizar con regularidad.

1. Abre `aks-tienda-dev` (menú **Todos los recursos** → filtra `aks-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Propiedades**. El campo **Versión de Kubernetes** pone `1.30.4`.
3. En **Versión de Kubernetes**, elige `1.31.1`. No toques ningún otro campo.
4. Pulsa **Guardar propiedades**.

✅ **Comprueba**: aparece el aviso «Propiedades guardadas.» y, en la pestaña **Registro de actividad**, una línea nueva
*Update resource* con tu correo.

Buenas prácticas que este paso representa:

- Se sube **una versión menor cada vez** (la versión menor es el número del medio: 1.**30** → 1.**31**). Saltarse una no
  está soportado.
- Primero dev, después pre y por último prod, dejando días de margen entre cada uno.
- Antes de subir se revisan las APIs de Kubernetes que desaparecen en la nueva versión y los *PodDisruptionBudgets*
  (reglas que limitan cuántos pods pueden pararse a la vez). Eso se practica en el área **Comandos** con
  `az aks get-upgrades` y `az aks upgrade` (Guía 7).

---

## Paso 4: Publicar una nueva imagen en ACR

Depende de: Guía 2, Paso 3 (`acrtienda` con el repositorio `tienda/php-api` en `1.0.0`).

**Por qué**: cada vez que el pipeline de CI construye una versión nueva, la sube (`docker push`) al registro con una
etiqueta de imagen nueva. Aquí lo simulas a mano.

### 4.1 Añadir la etiqueta de imagen `1.1.0`

1. Abre `acrtienda` (menú **Todos los recursos** → filtra `acrtienda` → clic en el nombre).
2. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Repositorios (3)**).
3. En la fila `tienda/php-api`, pulsa el lápiz (**Editar**).
4. En **Etiquetas de imagen** escribe `1.0.0,1.1.0` (las dos versiones, separadas por coma) y pulsa **Guardar**.

✅ **Comprueba**: la fila `tienda/php-api` muestra `1.0.0,1.1.0`.

### 4.2 Pasar el registro a Premium

**Por qué**: el SKU `Premium` permite la geo-replicación (copias del registro en varias regiones), necesaria cuando el
clúster se despliegue en más de una región. Aquí lo haces para ver el impacto en el costo.

1. Sigues en `acrtienda`. Haz clic en la pestaña **Propiedades**.
2. En el desplegable **SKU** (el primero de la lista), elige `Premium`. El campo de texto **SKU** del final de la lista
   se actualiza solo; no lo toques.
3. Pulsa **Guardar propiedades**.
4. Haz clic en la pestaña **Información general**.

✅ **Comprueba**: el **Costo mensual** pasa de **20,00 US$** a **50,00 US$**.

---

## Paso 5: Rotar secretos en Key Vault

Depende de: Guía 2, Paso 7 (`kv-tienda-dev` con `db-password`, `redis-key` y `servicebus-connection`).

**Por qué**: **rotar** un secreto es cambiar su valor de forma periódica (o tras una sospecha de filtración). Cada cambio
crea una **versión** nueva, que es la que leen las aplicaciones.

### 5.1 Rotar `db-password`

1. Abre `kv-tienda-dev` (menú **Todos los recursos** → filtra `kv-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Secretos (3)**). Anota la **Versión** de
   `db-password`.
3. En la fila `db-password`, pulsa el lápiz (**Editar**).
4. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Valor | `Tienda-Dev-2027!` (borra el valor anterior) |
   | Habilitado | activado (déjalo como está) |
   | Expira | 30/06/2027 (elígelo en el calendario o escríbelo en el formato que muestre el campo) |

✅ **Comprueba**: la **Versión** de `db-password` es distinta de la que anotaste y **Expira** muestra `2027-06-30`.

### 5.2 Desactivar `redis-key`

**Por qué**: supón que la aplicación ya se conecta a Redis con su identidad administrada (Microsoft Entra ID) y la clave
`redis-key` ya no se usa. Desactivarla (en lugar de borrarla) permite volver atrás si algo falla.

1. Sigues en **Secretos**. En la fila `redis-key`, pulsa el lápiz (**Editar**).
2. Pon **Habilitado** en desactivado (el texto cambia a «Deshabilitado») y pulsa **Guardar**.

✅ **Comprueba**: en la fila `redis-key`, la columna **Habilitado** pone **No**.

### 5.3 Crear una clave de cifrado

Término: una **clave** (a diferencia de un secreto) no se lee: se usa dentro del Key Vault para cifrar y descifrar datos.
La **rotación automática** genera una versión nueva de la clave periódicamente.

1. Sigues en **Configuración del servicio**. Haz clic en el botón **Claves (0)**.
2. Pulsa **Agregar**, rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `clave-cifrado` |
   | Tipo | `RSA` |
   | Tamaño | `3072` |
   | Rotación automática | activado |

✅ **Comprueba**: **Claves (1)** con `clave-cifrado`, `RSA`, `3072` y **Rotación automática** = *Sí*.

> Tras rotar un secreto hay que reiniciar los pods que solo lo leen al arrancar (`kubectl rollout restart`, Guía 7).

---

## Paso 6: Cambios de red

Depende de: Guía 2, Paso 2 (`vnet-tienda-dev` con 3 subredes y `nsg-tienda-web` con 2 reglas).

### 6.1 Nueva subred (y prueba de solapamiento)

**Por qué**: reservas espacio para un futuro *Application Gateway* (el balanceador web de Azure). De paso compruebas que
el portal no te deja crear una subred que se solape con otra.

1. Abre `vnet-tienda-dev` (menú **Todos los recursos** → filtra `vnet-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Subredes (3)**).
3. Pulsa **Agregar**.
4. Rellena con un prefijo **erróneo a propósito** y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre | `snet-appgw` |
   | Prefijo (CIDR) | `10.20.0.0/24` |
   | NSG asociado | vacío |
   | Delegación | `None` |
   | Directivas de punto de conexión privado | desactivado |

5. Lee el error rojo dentro de la ventana: «La subred snet-appgw (10.20.0.0/24) se superpone con snet-aks
   (10.20.0.0/22)». `10.20.0.0/22` ocupa de `10.20.0.0` a `10.20.3.255`, así que `10.20.0.0/24` está dentro.
6. Sin cerrar la ventana, cambia **Prefijo (CIDR)** a `10.20.10.0/24` y pulsa **Guardar**.

✅ **Comprueba**: **Subredes (4)** y la fila `snet-appgw` con `10.20.10.0/24` y «251 IP utilizables».

### 6.2 Permitir HTTP en el NSG

**Por qué**: la web debe aceptar el puerto 80 para redirigir a HTTPS a quien escriba la dirección sin `https://`.

1. Abre `nsg-tienda-web` (menú **Todos los recursos** → filtra `nsg-tienda-web` → clic en el nombre).
2. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Reglas de seguridad (2)**).
3. Pulsa **Agregar**, rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Prioridad | `110` |
   | Nombre | `Allow-HTTP-Redirect` |
   | Dirección | `Inbound` |
   | Puerto | `80` |
   | Protocolo | `TCP` |
   | Origen | `Internet` |
   | Destino | `Any` |
   | Acción | `Allow` |

✅ **Comprueba**: la tabla tiene 3 reglas, en este orden: `100 Allow-HTTPS`, `110 Allow-HTTP-Redirect`,
`200 Deny-SSH-Internet`.

### 6.3 Verificar con la comprobación del flujo de IP

1. Sigues en **Configuración del servicio** de `nsg-tienda-web`. Baja hasta **Comprobación del flujo de IP (Network
   Watcher)**.
2. Deja **Dirección** `Inbound`, **Protocolo** `TCP` y **Origen** `Internet`. Escribe en **Puerto**, uno detrás de otro,
   los valores de la tabla y lee el resultado de cada uno (se actualiza solo).

✅ **Comprueba**:

| Puerto | Resultado | Regla coincidente |
| :--- | :--- | :--- |
| `80` | **Permitido** | `Allow-HTTP-Redirect (110)` |
| `443` | **Permitido** | `Allow-HTTPS (100)` |
| `22` | **Denegado** | `Deny-SSH-Internet (200)` |

Las reglas se evalúan de menor a mayor prioridad y gana la primera que coincide.

---

## Paso 7: Ajustar los servicios de datos

Depende de: Guía 2, Paso 8 (los cuatro servicios de datos).

### 7.1 PostgreSQL: más potencia y más disco

1. Abre `psql-tienda-dev` (menú **Todos los recursos** → filtra `psql-tienda-dev` → clic en el nombre). El **Costo
   mensual** es **29,72 US$**.
2. Haz clic en la pestaña **Propiedades**.
3. Cambia estos dos campos (el resto, como está):

   | Campo | Valor |
   | :--- | :--- |
   | Plan de tarifa | `GeneralPurpose` (antes `Burstable`) |
   | Almacenamiento (GiB) | `256` (antes `128`) |

4. Pulsa **Guardar propiedades**.
5. Haz clic en **Información general**: el **Costo mensual** es **169,44 US$**. En Azure real el almacenamiento solo se
   puede aumentar, nunca reducir (el simulador no lo comprueba).

### 7.2 PostgreSQL: probar la alta disponibilidad y quitarla

**Por qué**: la **alta disponibilidad (zona)** mantiene una réplica en espera en otra zona del centro de datos. Duplica
el costo del servidor; se usa en prod, no en dev. Aquí la activas para ver el impacto y la vuelves a quitar.

1. Sigues en `psql-tienda-dev`. Haz clic en la pestaña **Propiedades**.
2. Activa **Alta disponibilidad (zona)** y pulsa **Guardar propiedades**.
3. Haz clic en **Información general**: el **Costo mensual** es **309,44 US$**.
4. Haz clic en **Propiedades**, desactiva **Alta disponibilidad (zona)** y pulsa **Guardar propiedades**.

✅ **Comprueba**: en **Información general**, el **Costo mensual** vuelve a **169,44 US$**.

### 7.3 Redis: más capacidad

1. Abre `redis-tienda-dev` (menú **Todos los recursos** → filtra `redis-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Propiedades**.
3. Cambia **Capacidad** de `C1` a `C2` y pulsa **Guardar propiedades**.

✅ **Comprueba**: «Propiedades guardadas.» y **Capacidad** `C2`. Es escalado vertical (caché más grande). El simulador
calcula el costo de Redis solo por SKU, así que el **Costo mensual** sigue en **40,00 US$**.

### 7.4 Cosmos DB: capacidad aprovisionada y réplica en otra región

**Por qué**: la replicación global (copias de lectura en otras regiones) en Azure real exige capacidad **aprovisionada**
(*Provisioned*): reservas un rendimiento fijo medido en **RU/s** (unidades de petición por segundo). El costo se
multiplica por cada región.

1. Abre `cosmos-tienda-dev` (menú **Todos los recursos** → filtra `cosmos-tienda-dev` → clic en el nombre). El **Costo
   mensual** es **5,00 US$**.
2. Haz clic en la pestaña **Propiedades**.
3. Cambia **Modo de capacidad** de `Serverless` a `Provisioned` y pulsa **Guardar propiedades**.
4. Haz clic en **Información general**: el **Costo mensual** es **23,36 US$** (400 RU/s en una región).
5. Haz clic en la pestaña **Configuración del servicio** y después en el botón **Replicación global (0)**.
6. Pulsa **Agregar**, rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Región | `northeurope` |
   | Rol | `Read` (réplica de solo lectura) |
   | Prioridad de conmutación | `1` (déjalo como está; orden en que asumiría el servicio si cae la región principal) |

7. Haz clic en **Información general**.

✅ **Comprueba**: **Replicación global (1)** y **Costo mensual** **46,72 US$** (el doble: dos regiones).

### 7.5 Service Bus: orden garantizado en la cola

**Por qué**: con **Sesiones (FIFO)** los mensajes de una misma sesión (por ejemplo, del mismo pedido) se entregan en el
orden en que llegaron.

1. Abre `sb-tienda-dev` (menú **Todos los recursos** → filtra `sb-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Configuración del servicio** (está seleccionado **Colas (1)**).
3. En la fila `pedidos-nuevos`, pulsa el lápiz (**Editar**).
4. Activa **Sesiones (FIFO)** y pulsa **Guardar**.

✅ **Comprueba**: en la fila `pedidos-nuevos`, **Sesiones (FIFO)** pone **Sí**.

---

## Paso 8: Observabilidad y costos

Depende de: Guía 2, Paso 4 (`log-tienda-dev`) y Paso 9 (alerta `cpu-nodos-alta` y presupuesto
`presupuesto-tienda-dev`).

### 8.1 Más retención en Log Analytics

**Por qué**: muchas auditorías exigen guardar los logs al menos 90 días; al subir la retención, sube también el tope
diario para no perder datos en picos.

1. Abre `log-tienda-dev` (menú **Todos los recursos** → filtra `log-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Propiedades**. Hay dos campos llamados **SKU** (un desplegable y un campo de texto al final):
   no los toques.
3. Cambia estos dos campos:

   | Campo | Valor |
   | :--- | :--- |
   | Retención (días) | `90` (antes `30`) |
   | Límite diario (GB) | `10` (antes `5`) |

4. Pulsa **Guardar propiedades**.

✅ **Comprueba**: «Propiedades guardadas.» y los valores `90` y `10` en la pestaña.

### 8.2 Ajustar la alerta de CPU

**Por qué**: una alerta que salta por picos cortos genera ruido y la gente deja de hacerle caso. Exigir más CPU durante
más tiempo reduce los falsos positivos; y como así solo salta cuando hay un problema real, se le sube la gravedad.

1. Abre `aks-tienda-dev` (menú **Todos los recursos** → filtra `aks-tienda-dev` → clic en el nombre).
2. Haz clic en la pestaña **Alertas**.
3. En la fila `cpu-nodos-alta`, pulsa el lápiz (**Editar**). Se abre **Editar regla de alerta**.
4. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre de la alerta | `cpu-nodos-alta` (déjalo como está) |
   | Gravedad | `Sev 1 (crítica)` (antes *Sev 2 (alta)*) |
   | Condición | `Percentage CPU > 85 durante 10 minutos` (borra el texto anterior) |
   | Estado | activado (déjalo como está) |

✅ **Comprueba**: la fila muestra gravedad *Sev1* y la condición nueva.

### 8.3 Actualizar el presupuesto

1. En el menú lateral, pulsa **Grupos de recursos** y anota el **Costo mensual estimado** de `rg-tienda-dev`. Debe ser
   **1044,16 US$** (AKS 773 + PostgreSQL 169,44 + Cosmos DB 46,72 + Redis 40 + Service Bus 10 + Key Vault 5).
2. En el menú lateral, pulsa **Administración de costos**.
3. En la fila `presupuesto-tienda-dev`, pulsa el lápiz (**Editar**). Se abre **Editar presupuesto**.
4. Rellena y pulsa **Guardar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre del presupuesto | `presupuesto-tienda-dev` (déjalo como está) |
   | Ámbito | `Development` (déjalo como está) |
   | Importe del presupuesto | `2500` (antes `1500`) |
   | Gastado | `1045` (el costo de `rg-tienda-dev` redondeado) |
   | Período | `Mensual` |

✅ **Comprueba**: la fila muestra **Uso** «42% del presupuesto» y **Dentro del presupuesto**.

### 8.4 Revisar el análisis de costos

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Análisis de costos**.
2. Busca la tarjeta **Por grupo de recursos**.

✅ **Comprueba**: aparecen `rg-tienda-dev` y `rg-tienda-shared` junto a los grupos de ejemplo. La tarjeta **Por
etiqueta «env»** no agrupa tus recursos porque usan `entorno`, no `env` (ver 9.3).

### 8.5 Revisar Advisor

Término: **Advisor** analiza tus recursos y propone mejoras en cinco categorías: Costo, Seguridad, Confiabilidad,
Excelencia operativa y Rendimiento.

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Advisor**.
2. Haz clic en el botón **Seguridad**.

✅ **Comprueba**: aparece «Los secretos de Key Vault deben tener fecha de expiración» para `kv-tienda-dev`, porque
`redis-key` y `servicebus-connection` no tienen **Expira**. Se resolvería dando fecha de expiración a esos dos secretos
(pestaña **Configuración del servicio** de `kv-tienda-dev`, lápiz de cada fila, campo **Expira**). En el botón **Costo**
no hay recomendaciones sobre tus recursos (las que salen son de los grupos de ejemplo). En **Excelencia operativa**
aparece «Etiqueta los recursos con «env»» para tus recursos, por el mismo motivo que en 9.3.

---

## Paso 9: Gobierno y protección

Depende de: Guía 2, Paso 9.3 (bloqueo `no-borrar-shared`) y Paso 1.4 de esta guía.

### 9.1 Bloquear el borrado en `rg-tienda-dev`

1. En el menú lateral, pulsa **Grupos de recursos** y haz clic en el nombre `rg-tienda-dev`.
2. Haz clic en la pestaña **Bloqueos**.
3. Pulsa **Agregar bloqueo**, rellena y pulsa **Crear**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre del bloqueo | `no-borrar-dev` |
   | Tipo de bloqueo | `Eliminar (CanNotDelete)` (déjalo como está) |
   | Notas | `Entorno dev: no borrar sin quitar antes el bloqueo` |

4. Prueba el bloqueo: abre `redis-tienda-dev` (menú **Todos los recursos** → filtra `redis-tienda-dev` → clic en el
   nombre). Arriba aparece el aviso amarillo «Bloqueos activos: no-borrar-dev (CanNotDelete · rg-tienda-dev)»: el
   bloqueo del grupo se hereda a todos sus recursos.
5. Pulsa **Eliminar** (botón rojo arriba a la derecha).
6. En la ventana **¿Eliminar el recurso?**, escribe `redis-tienda-dev` en **Escribe el nombre para confirmar** y pulsa
   **Eliminar**.

✅ **Comprueba**: aparece el aviso rojo «No se pudo completar la operación.» con el texto «ScopeLocked: el bloqueo
«no-borrar-dev» (CanNotDelete) en «rg-tienda-dev» impide esta operación. Elimina el bloqueo primero.» y
`redis-tienda-dev` sigue existiendo.

### 9.2 Restringir las regiones permitidas

**Por qué**: por residencia de datos (RGPD), el entorno solo puede tener recursos en Europa. Con efecto *Deny*, Azure
rechaza crear un recurso en otra región.

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Azure Policy**.
2. Haz clic en la pestaña **Definiciones**.
3. En la fila **Ubicaciones permitidas**, pulsa **Asignar**.
4. Rellena y pulsa **Asignar**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre de la asignación | `ubicaciones-tienda-dev` |
   | Ámbito | `Grupo de recursos: rg-tienda-dev` |
   | Efecto | `Deny` (déjalo como está) |
   | Ubicaciones permitidas | `westeurope,northeurope` (borra el texto que viene escrito) |

5. Prueba la directiva creando un recurso en `eastus`. En el menú lateral, pulsa **Crear un recurso**.
6. En **Buscar en Marketplace** escribe `Identidad` y haz clic en **Identidad administrada**.
7. En **1 Conceptos básicos** rellena:

   | Campo | Valor |
   | :--- | :--- |
   | Suscripción | `Development` |
   | Grupo de recursos | `rg-tienda-dev` |
   | Nombre | `id-prueba-eastus` |
   | Región | `eastus` |

8. Pulsa **Siguiente** tres veces (sin etiquetas) hasta **4 Revisar y crear**.
9. Pulsa **Crear recurso**.

✅ **Comprueba**: el asistente se queda en **Revisar y crear** con el error rojo «RequestDisallowedByPolicy: la
asignación «ubicaciones-tienda-dev» (Ubicaciones permitidas) denegó la solicitud. Región «eastus» no está en
[westeurope, northeurope].» y el recurso no se crea.

### 9.3 Revisar el cumplimiento

1. En el menú lateral, en **Gobernanza y operaciones**, pulsa **Azure Policy**.
2. Haz clic en la pestaña **Cumplimiento**.

✅ **Comprueba**: tus recursos **no** aparecen por `ubicaciones-tienda-dev` ni por `heredar-owner-tienda-dev` (todos
están en `westeurope` y tienen `owner`). Sí aparecen por la asignación de ejemplo **Require env tag** (efecto *Audit*,
motivo «Falta la etiqueta «env»»): el tenant de ejemplo exige una etiqueta `env` y estas guías usan `entorno`. Como es
*Audit*, solo se informa; no bloquea nada.

---

## Paso 10: Reorganizar y actualizar como código

Depende de: Guía 2, Paso 4.2 (`appi-tienda-dev` en `rg-tienda-shared`) y Paso 9.3 (bloqueo `no-borrar-shared`), y del
Paso 7.3 de esta guía (Redis en `C2`).

### 10.1 Mover `appi-tienda-dev` a `rg-tienda-dev`

**Por qué**: App Insights mide solo las aplicaciones de dev, así que debe vivir con ellas. **Mover** un recurso cambia su
grupo (y por tanto su identificador), pero no su región. Mover exige poder "sacar" el recurso del grupo de origen, así
que un bloqueo *CanNotDelete* en el origen lo impide.

1. Abre `appi-tienda-dev` (menú **Todos los recursos** → filtra `appi-tienda-dev` → clic en el nombre). Anota el **Id. de
   recurso** de **Información general**: contiene `resourceGroups/rg-tienda-shared`.
2. Pulsa **Mover** (botón de arriba). Se abre **Mover recurso a otro grupo de recursos**.
3. En **Grupo de recursos de destino** elige `Development / rg-tienda-dev` y pulsa **Mover**.
4. Lee el error rojo de la ventana: «ScopeLocked: el bloqueo «no-borrar-shared» (CanNotDelete) en «rg-tienda-shared»
   impide esta operación. Elimina el bloqueo primero.». Pulsa **Cancelar**.
5. Quita el bloqueo temporalmente: en el menú lateral, pulsa **Grupos de recursos**, haz clic en `rg-tienda-shared` y
   después en la pestaña **Bloqueos**.
6. En la fila `no-borrar-shared`, pulsa el icono de la papelera y, en la ventana **Eliminar bloqueo**, pulsa **Eliminar**.
7. Abre `appi-tienda-dev` (menú **Todos los recursos** → filtra `appi-tienda-dev` → clic en el nombre) y pulsa **Mover**.
8. En **Grupo de recursos de destino** elige `Development / rg-tienda-dev` y pulsa **Mover**. Aparece «Recurso movido a
   rg-tienda-dev».
9. Vuelve a poner el bloqueo: en el menú lateral, pulsa **Grupos de recursos**, haz clic en `rg-tienda-shared`, pestaña
   **Bloqueos**, pulsa **Agregar bloqueo**, rellena y pulsa **Crear**:

   | Campo | Valor |
   | :--- | :--- |
   | Nombre del bloqueo | `no-borrar-shared` |
   | Tipo de bloqueo | `Eliminar (CanNotDelete)` |
   | Notas | `Registro y observabilidad compartidos: no borrar` |

✅ **Comprueba**: en `appi-tienda-dev`, el **Id. de recurso** contiene ahora `resourceGroups/rg-tienda-dev` y la
**Región** sigue siendo `westeurope`. `rg-tienda-shared` tiene otra vez el bloqueo `no-borrar-shared`.

### 10.2 Cambiar Redis con una plantilla ARM y What-If

Términos: **What-If** simula una implementación y lista qué recursos se crearían (*Create*), cambiarían (*Modify*), se
quedarían igual (*NoChange*) o se borrarían (*Delete*), sin tocar nada. El modo **Incremental** crea o actualiza lo que
está en la plantilla y deja intacto lo demás; el modo *Complete* borra lo que no esté en la plantilla (no lo uses aquí).

1. En el menú lateral, pulsa **Grupos de recursos** y haz clic en `rg-tienda-dev`.
2. Pulsa **Exportar plantilla**. Se descarga `rg-tienda-dev-template.json` (ahora con 10 recursos, porque incluye
   `appi-tienda-dev`).
3. Abre ese fichero con un editor de texto (en Windows: clic derecho sobre el fichero en tu carpeta de Descargas →
   **Abrir con** → **Bloc de notas**).
4. Busca (Ctrl+F) el texto `"capacity"`. Solo aparece una vez, dentro de `redis-tienda-dev`: `"capacity": "C2"`.
   Cámbialo por `"capacity": "C3"`. No cambies nada más.
5. Selecciona todo el texto del fichero (Ctrl+A) y cópialo (Ctrl+C).
6. Vuelve al portal, a la página de `rg-tienda-dev`, y pulsa **Implementar una plantilla**. Se abre **Implementaciones**
   en la pestaña **Implementar una plantilla**, con **Grupo de recursos** = `Development / rg-tienda-dev (westeurope)`.
7. Haz clic dentro de la caja grande **Plantilla (JSON)**, selecciona todo (Ctrl+A) y pega (Ctrl+V). El desplegable de
   encima cambia solo a **Plantilla personalizada**.
8. Rellena el panel **Aspectos básicos**:

   | Campo | Valor |
   | :--- | :--- |
   | Grupo de recursos | `Development / rg-tienda-dev (westeurope)` (déjalo como está) |
   | Nombre de la implementación | `deploy-redis-c3` |
   | Modo | `Incremental` (déjalo como está) |
   | location (string) | vacío (usa la región del grupo) |

9. Pulsa **What-If**. Aparece la tarjeta **Resultado de What-If**.
10. Revisa el resultado (ver la comprobación de abajo). Si coincide, pulsa **Implementar**.

✅ **Comprueba** el What-If (paso 9):

- `~ Modify Microsoft.Cache/redis/redis-tienda-dev` con la línea `~ properties.capacity: "C2" → "C3"`.
- `~ Modify Microsoft.Network/networkSecurityGroups/nsg-tienda-web` con `properties.securityRules`: es un efecto del
  simulador, que reordena los campos de cada regla al leer la plantilla; los valores son los mismos y no cambia nada.
- `= NoChange` en el resto de recursos. No debe aparecer ningún `Delete`.

✅ **Comprueba** la implementación (paso 10): aparece el aviso «Implementación correcta» y la tarjeta muestra los mismos
cambios. Abre `redis-tienda-dev` (menú **Todos los recursos** → filtra `redis-tienda-dev` → clic en el nombre),
pestaña **Propiedades**: **Capacidad** = `C3`. En `rg-tienda-dev`, la pestaña **Implementaciones** muestra
`deploy-redis-c3` con estado **Correcto**.

❌ **Si no lo ves**: si sale «InvalidTemplate…» o un error de JSON, el texto pegado está incompleto o has borrado una
comilla; vuelve a copiar el fichero completo. Si What-If muestra `Delete`, el modo está en *Complete*: cámbialo a
`Incremental`.

---

## Paso 11: Verificación y limpieza

### 11.1 Verificación

1. En el menú lateral, pulsa **Registro de actividad**, y en **Buscar por operación, recurso o usuario** escribe
   `tienda`.

✅ **Comprueba**: aparecen los cambios de esta guía (*Update resource*, *Move resources*, *Create management lock*,
*Create deployment*…) con tu correo en **Entidad de seguridad**; los intentos bloqueados (borrar Redis, crear en
`eastus`) aparecen con estado **Error**.

2. En el menú lateral de la **plataforma** (fuera del portal de Azure), haz clic en **Inicio**.

✅ **Comprueba**: en la tarjeta de Azure, el número de **operaciones tuyas** ha subido respecto a antes de empezar.

### 11.2 Limpieza (opcional)

Haz esto solo si quieres borrar el entorno. Los bloqueos impiden borrar, así que se quitan primero.

1. En el menú lateral, pulsa **Grupos de recursos**, haz clic en `rg-tienda-dev` y en la pestaña **Bloqueos**. En la
   fila `no-borrar-dev`, pulsa la papelera y después **Eliminar**.
2. En el menú lateral, pulsa **Grupos de recursos**, haz clic en `rg-tienda-shared` y en la pestaña **Bloqueos**. En la
   fila `no-borrar-shared`, pulsa la papelera y después **Eliminar**.
3. En el menú lateral, pulsa **Grupos de recursos**. En la fila `rg-tienda-dev`, pulsa la papelera, escribe
   `rg-tienda-dev` en **Escribe el nombre para confirmar** y pulsa **Eliminar**. Al borrar un grupo se borran todos sus
   recursos.
4. En la fila `rg-tienda-shared`, pulsa la papelera, escribe `rg-tienda-shared` y pulsa **Eliminar**.
5. En el menú lateral, pulsa **Azure Policy** y la pestaña **Asignaciones**. En las filas `heredar-owner-tienda-dev` y
   `ubicaciones-tienda-dev`, pulsa la papelera y después **Eliminar**.
6. En el menú lateral, pulsa **Administración de costos**. En la fila `presupuesto-tienda-dev`, pulsa la papelera y
   después **Eliminar**.

✅ **Comprueba**: en **Grupos de recursos** ya no aparecen `rg-tienda-dev` ni `rg-tienda-shared`.

---

**Siguiente**: [Guía 7: editar el entorno por línea de comandos](guia07-cli-editar-entorno.md) ·
Equivalente en Google Cloud: [Guía 5](guia05-gcp-actualizar-entorno.md)
