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
- **51 productos / 172 tipos de recursos** con CRUD completo (crear, listar, ver, editar, borrar), entre ellos:
  Compute Engine, GKE, Cloud Run, Cloud Run functions, App Engine, Cloud Storage, Filestore, Cloud SQL, Firestore,
  Spanner, Bigtable, Memorystore, BigQuery, Pub/Sub, Dataflow, Dataproc, Composer, Vertex AI, VPC, Load Balancing,
  Cloud DNS, Cloud NAT, Cloud Armor, Cloud VPN, IAM, cuentas de servicio, Secret Manager, KMS, Security Command Center,
  Artifact Registry, Cloud Build, Cloud Scheduler, Cloud Tasks, Workflows, Logging, Monitoring, APIs y servicios, Facturación.
- **Comportamiento realista**: hay que **habilitar la API** de cada producto, estados con transición
  (PROVISIONING → RUNNING), acciones (iniciar, detener, reiniciar…), campos que no se pueden cambiar tras crear,
  validación de nombres, protección contra eliminación, dependencias (no se puede borrar una red en uso),
  borrado en cascada (bucket → objetos) y estimación de costos mensual.
- **Ampliación (redes híbridas, GKE avanzado, seguridad, DR, IaC, CI/CD, datos, MLOps, preventa)**:
  Cloud Router + sesiones BGP, Cloud Interconnect (dedicado / partner con clave de emparejamiento), HA VPN con túneles y
  pasarelas externas, Network Connectivity Center, Private Service Connect, zonas DNS privadas / reenvío / políticas DNS,
  Certificate Manager, backend services con Cloud CDN e IAP, **Connectivity Tests** (Network Intelligence Center) que
  evalúan de verdad firewall, rutas, peering, Cloud NAT y BGP; GKE con grupos de nodos (surge / blue-green, actualizar y
  revertir), versiones y ventanas de mantenimiento, Network Policies, Gateway API, StorageClass/PVC, Managed Prometheus,
  Binary Authorization, Backup for GKE, flota con Config Sync y Cloud Service Mesh; condiciones IAM, Workload Identity
  Federation con proveedores y vinculaciones a cuentas de servicio, IAP, VPC Service Controls, KMS (CMEK, versiones,
  rotación, destrucción programada, EKM), análisis de vulnerabilidades en Artifact Registry; Backup and DR (bóvedas,
  planes, recursos protegidos), programaciones de instantáneas, réplicas entre regiones de Cloud SQL, estrategias de DR
  con evaluación RPO/RTO y simulacros; Infrastructure Manager (Terraform: apply, revisiones, previews), Deployment Manager,
  Cloud Deploy (canalizaciones, destinos con aprobación, promoción, rollback); Managed Kafka, Redis Cluster / Valkey,
  AlloyDB, Dataproc Serverless, conexiones BigQuery / BigLake / Iceberg; Gemini, RAG Engine, Vector Search, experimentos
  y versiones de modelos en Vertex AI; Trace, Error Reporting, Profiler, comprobaciones sintéticas, Ops Agent y reglas
  de Prometheus.
- **Calculadora de precios** (`#/pricing`, desde Facturación): añade productos, total mensual / anual, soporte, divisas,
  ahorro por CUD, previsión de capacidad y coste con crecimiento mensual, importar el proyecto actual, guardar como
  estimación y exportar CSV / JSON. **Recomendaciones** (`#/recommender`): reglas de coste, seguridad y fiabilidad sobre
  los recursos del proyecto, con aplicar y descartar.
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
