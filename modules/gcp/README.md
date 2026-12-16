# Simulador de la consola de Google Cloud

Réplica visual de la consola de Google Cloud **para entrenamiento personal**. No crea ningún recurso real:
todo se guarda en una base de datos SQLite local (`data/gcp-simulator.db`).

## Requisitos
- Node.js **22.13 o superior** (usa el módulo integrado `node:sqlite`; no hay que instalar dependencias).

## Uso
```bash
npm start            # inicia en http://localhost:3080
npm run reset        # borra la base de datos y vuelve a crear los datos de ejemplo
```
Puerto distinto: `PORT=4000 npm start` (PowerShell: `$env:PORT=4000; npm start`).

## Qué incluye
- **Idioma español / inglés** (menú ⋮ de la barra superior o *Configuración*) y **tema oscuro**.
- **Proyectos**: crear, cambiar (selector de proyectos), editar y cerrar.
- **35 productos / 87 tipos de recursos** con CRUD completo (crear, listar, ver, editar, borrar), entre ellos:
  Compute Engine, GKE, Cloud Run, Cloud Run functions, App Engine, Cloud Storage, Filestore, Cloud SQL, Firestore,
  Spanner, Bigtable, Memorystore, BigQuery, Pub/Sub, Dataflow, Dataproc, Composer, Vertex AI, VPC, Load Balancing,
  Cloud DNS, Cloud NAT, Cloud Armor, Cloud VPN, IAM, cuentas de servicio, Secret Manager, KMS, Security Command Center,
  Artifact Registry, Cloud Build, Cloud Scheduler, Cloud Tasks, Workflows, Logging, Monitoring, APIs y servicios, Facturación.
- **Comportamiento realista**: hay que **habilitar la API** de cada producto, estados con transición
  (PROVISIONING → RUNNING), acciones (iniciar, detener, reiniciar…), campos que no se pueden cambiar tras crear,
  validación de nombres, protección contra eliminación, dependencias (no se puede borrar una red en uso),
  borrado en cascada (bucket → objetos) y estimación de costos mensual.
- **Código equivalente**: cada formulario muestra el comando `gcloud` y el cuerpo REST equivalentes.
- **Cloud Shell simulado** (icono de terminal o `Ctrl+``): `gcloud`, `gsutil`, `bq`, `kubectl`. Escribe `help`.
- **Explorador de registros**, registro de **actividad**, notificaciones, búsqueda global (`/`), facturación y presupuestos.
- Exportar todos los datos en JSON y restablecer la base de datos desde *Configuración*.
- **Funciona sin internet**: los íconos son de [Iconsax](https://iconsax.io) (licencia MIT) y están incluidos en
  `public/js/icons.js`. Sin conexión, la fuente Roboto se reemplaza por Segoe UI / Arial.

## Estructura
```
server.js              Servidor HTTP + API REST + SQLite
public/index.html      Página principal
public/css/console.css Estilos de la consola
public/js/registry.js  Definición de productos, tipos de recurso, campos y acciones (compartido con el servidor)
public/js/app.js       Aplicación (rutas, vistas, formularios, tablas)
public/js/shell.js     Cloud Shell simulado
public/js/i18n.js      Textos en inglés / español
public/js/icons.js     Íconos Iconsax en SVG (generado)
public/js/iconify.js   Convierte <span class="ms">nombre</span> en el SVG correspondiente
tools/build-icons.mjs  Generador de icons.js
```
Para agregar un producto nuevo basta con añadir una entrada en `SERVICES` dentro de `registry.js`:
formularios, tablas, validación, Cloud Shell y comando equivalente se generan automáticamente.

Los íconos se nombran como en Material Symbols (`delete`, `check_circle`…) y `tools/build-icons.mjs` los traduce
a Iconsax. Para usar un ícono nuevo: agrégalo a `MAP` en ese archivo y ejecuta `npm install` (una vez) y `npm run icons`.

> Proyecto educativo no afiliado a Google. "Google Cloud" es una marca de Google LLC.
