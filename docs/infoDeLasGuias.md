
Creé en plataforma/docs las seis guías, numeradas a continuación de guia01.md y enlazadas entre sí. Montan el entorno
  «Tienda» de la guia01.md dentro de los simuladores de la plataforma.

  ┌────────────────────────────────────┬────────────────────────────────────────────────────────────────────────────────────┐
  │              Archivo               │                                     Contenido                                      │
  ├────────────────────────────────────┼────────────────────────────────────────────────────────────────────────────────────┤
  │                                    │ Azure en el portal: grupos de recursos, red y NSG, ACR, Log Analytics y            │
  │ guia02-azure-crear-entorno.md      │ Application Insights, identidad, AKS con grupos de nodos y namespaces, Key Vault,  │
  │                                    │ servicios de datos, alertas, presupuesto y bloqueo                                 │
  ├────────────────────────────────────┼────────────────────────────────────────────────────────────────────────────────────┤
  │                                    │ Google Cloud en la consola: proyecto, APIs, VPC y firewall, Artifact Registry,     │
  │ guia03-gcp-crear-entorno.md        │ cuenta de servicio, GKE con cargas de trabajo, Cloud SQL, Memorystore, Pub/Sub,    │
  │                                    │ secretos, Cloud Build y Monitoring/Logging                                         │
  ├────────────────────────────────────┼────────────────────────────────────────────────────────────────────────────────────┤
  │                                    │ Actualizar en Azure: etiquetas y directivas, escalar AKS, subir la versión de      │
  │ guia04-azure-actualizar-entorno.md │ Kubernetes, rotar secretos, cambios de red y de datos, bloqueos, mover recursos y  │
  │                                    │ desplegar plantillas ARM con What-If                                               │
  ├────────────────────────────────────┼────────────────────────────────────────────────────────────────────────────────────┤
  │                                    │ Actualizar en GCP: escalar y subir la versión de GKE, nueva imagen y réplicas,     │
  │ guia05-gcp-actualizar-entorno.md   │ Cloud SQL (tamaño, alta disponibilidad, conmutación por error), rotación de        │
  │                                    │ secretos, firewall, CI y alertas                                                   │
  ├────────────────────────────────────┼────────────────────────────────────────────────────────────────────────────────────┤
  │ guia06-cli-crear-entorno.md        │ Crear por línea de comandos en las tres terminales: Cloud Shell de Azure, Cloud    │
  │                                    │ Shell de GCP y el terminal de Comandos (kubectl y Kustomize con base + overlays)   │
  ├────────────────────────────────────┼────────────────────────────────────────────────────────────────────────────────────┤
  │                                    │ Editar por línea de comandos: update/resize, kubectl set/scale/rollout undo,       │
  │ guia07-cli-editar-entorno.md       │ kustomize edit, cambios llevados a git, escalado y actualización de AKS/GKE, y una │
  │                                    │  tabla resumen                                                                     │
  └────────────────────────────────────┴────────────────────────────────────────────────────────────────────────────────────┘

  Qué comprobé y qué no
  - Terminal de Comandos: ejecuté sus comandos de las guías 6 y 7 contra una base de datos temporal.
  - Cloud Shells de Azure y GCP: los comandos los saqué del código del simulador, pero no los ejecuté en el navegador.
  - Pasos del portal y la consola: los nombres de botones, campos y opciones salen del propio código y textos de la interfaz.
  - Ajustes al verificar:
    - Cambié la etiqueta de imagen de los ejemplos, porque la primera que puse no existía en el registro.
    - Quité tres comandos que el simulador no admite: helm upgrade --reuse-values, az aks update --attach-acr y
      --format=value(...).
    - Corregí el formulario de alertas de Azure y la consulta KQL.

  Limitaciones del simulador que señalo en las guías
  - Azure no tiene MySQL ni Managed Grafana: las guías usan PostgreSQL y explican la equivalencia.
  - GCP no tiene MongoDB gestionado: se cita Firestore como alternativa, y RabbitMQ se sustituye por Pub/Sub.
  - El Cloud Shell de Azure no crea AKS, ACR ni bases de datos: esos recursos se crean en el portal.
  - El terminal de Comandos tiene sus propios clústeres (aks-dev, gke-dev, etc., de la empresa «Tienda»). No son los que creas
    en el portal o la consola; lo explico al principio de las guías 6 y 7.