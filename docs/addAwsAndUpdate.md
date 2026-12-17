
El glosario ya está terminado: pasa de 437 a 918 términos y de 12 a 21 categorías. Las categorías nuevas son AWS, OpenShift,
  IaC/automatización, Seguridad, IA/MLOps, Virtualización, Middleware, Preventa y Certificaciones. Comprobé que el fichero
  carga bien, que no hay términos repetidos y que todos los enlaces entre términos llevan a uno que existe. No lo he abierto en
  el navegador.

  Hay que revisar dos cosas de esta parte:
  - Everpure: el agente no supo bien qué marca es y la describió con cautela como almacenamiento all-flash «asociado a Pure
    Storage». Confírmalo o corrígelo, por favor.
  - Ejemplos del glosario: muchos citan comandos del terminal que otros agentes todavía están añadiendo. Cuando terminen,
    comprobaré que esos comandos existen.

● Azure ya está terminado. El build de Next.js compila sin errores y el agente lo comprobó contra un servidor de prueba.

  Tipos de recurso nuevos (16):
  - Datos e IA: Databricks (clústeres, jobs, Unity Catalog, Asset Bundles y MLflow) y Azure ML.
  - Configuración e identidad: App Configuration (claves, feature flags y referencias a Key Vault), registros de aplicación de
    Entra ID (secretos y federated credentials OIDC) y grupos de Entra.
  - Monitorización: Data Collection Rules, Action Groups, Managed Prometheus y Managed Grafana.
  - Bases de datos y contenedores: MySQL flexible y Azure Red Hat OpenShift.
  - DevOps: Azure DevOps, con migración a GitHub Enterprise.
  - Red y copias: NAT Gateway, Local Network Gateway, ExpressRoute y Backup Vault (Backup for AKS).

  Tipos existentes ampliados:
  - AKS: upgrades, OIDC issuer, Workload Identity, Network Policies, Flux (GitOps), Istio y Key Vault CSI.
  - Almacenamiento: ADLS Gen2 con espacio de nombres jerárquico y ACLs.
  - Functions: Durable Functions.
  - Event Hubs: consumer groups, Capture y compatibilidad con Kafka.
  - SQL: failover groups y retención de copias.
  - Application Insights: availability tests (checks sintéticos).
  - Recovery Services: Site Recovery.

  Cloud Shell: unos 120 comandos az nuevos y un CLI databricks.

  Reglas: 20 reglas nuevas en Advisor y Defender y 4 políticas de hardening.

  Datos de ejemplo: el mundo base (contoso) recibe recursos de ejemplo. Algunos están mal configurados a propósito para
  practicar, por ejemplo un secreto a punto de caducar o una API key en claro. Los usuarios que ya existen los reciben una sola
  vez en su próxima visita. El mundo «tienda» no se ha tocado.

  Limitación: los registros de aplicación de Entra, los grupos y las organizaciones de Azure DevOps tienen que estar dentro de
  un grupo de recursos, porque el simulador guarda así todo. En Azure real no es así.

  Laboratorio de servidores: el comando lab da cinco servidores a los que se entra con ssh: RHEL 9, RHEL 8, Oracle Linux 8,
  SLES 15 y Debian 12. También hay dos servidores Windows y un dominio de Active Directory. Traen averías preparadas para
  practicar:
  - httpd no arranca porque SELinux le bloquea el puerto.
  - Un disco multipath está caído.
  - / está lleno al 91 %.
  - Hay un servidor sin suscripción de Red Hat.
  - chronyd está parado.

  Comandos nuevos:
  - Paquetes: dnf (módulos e historial), zypper, subscription-manager.
  - Almacenamiento: LVM completo, mkfs y xfs_growfs, multipath, iSCSI. Los cambios se reflejan en df y lsblk.
  - Seguridad: SELinux, auditctl/ausearch y políticas criptográficas.
  - Rendimiento: tuned-adm, sysctl, pidstat, iotop, numastat, chronyc.
  - Red y dominio: nmcli (VLAN y bond), realm/ldapsearch/kinit y un PowerShell básico.
  - Bases de datos: psql con PostGIS, sqlplus/rman y sqlcmd.
  - Mensajería: las herramientas de Kafka y pulsar-admin.
  - Datos y MLOps: spark-submit, parquet-tools, mlflow y databricks.
  - Identidad: kcadm.sh (Keycloak).
  - Python: python, pip, venv y pytest (los scripts se ejecutan de verdad, aislados y con un límite de 8 segundos), además de
    uvicorn, flask y django-admin.
  - Java: java, mvn y gradle, con tests JUnit reales.
  - PHP y Node: symfony / bin/console, nest, tsc.
  - Claude Code: un claude simulado.

  Al primer uso se crean cuatro repos de ejemplo en ~/repos: py-api, java-orders, symfony-shop y nest-api. También añadió 17
  preguntas al quiz.

  Cambios en ficheros que ya existían: para que los servidores funcionen, tocó session.py, sim.py, shell.py y system.py.
  Además, php ahora se envuelve para que php bin/console funcione; el resto de usos de php sigue igual.

  Qué no se probó: los modos interactivos de psql, sqlplus, rman, sqlcmd, pyspark y python sólo se revisaron leyendo el código.

● Google Cloud está terminado: pasa de 35 productos y 88 tipos de recurso a 51 productos y 172 tipos.

  Servicios nuevos (16):
  - Redes híbridas: Cloud Router con BGP, Interconnect (dedicado y de partner), HA VPN, Network Connectivity Center y
    Connectivity Tests. Estos últimos evalúan de verdad el firewall, las rutas, NAT y BGP, y devuelven la ruta salto a salto.
  - Seguridad: Certificate Manager, IAP, VPC Service Controls y Binary Authorization.
  - Backup y DR: Backup for GKE y Backup and DR, con estrategias que comprueban si se cumplen el RPO y el RTO y permiten hacer
    simulacros.
  - Infraestructura como código y despliegue: Infrastructure Manager (Terraform), Deployment Manager y Cloud Deploy (promoción
    entre entornos, aprobaciones, canary y rollback).
  - GKE gestionado: Fleet, con Config Sync (GitOps) y Cloud Service Mesh.
  - Datos y observabilidad: Managed Kafka, AlloyDB, Trace, Error Reporting y Profiler.

  Ampliaciones de lo que ya había:
  - GKE: node pools (upgrade y rollback), Gateway API, Network Policies, StorageClass/PVC, PodMonitoring y ventanas de
    mantenimiento.
  - Cloud SQL: réplica entre regiones, PITR, PostGIS y pgvector.
  - Vertex AI: RAG y Vector Search.
  - Identidad y cifrado: condiciones de IAM, proveedores de Workload Identity Federation y rotación de claves KMS.
  - Monitorización: checks sintéticos, alertas PromQL y error budget de los SLO.

  Preventa: una calculadora de precios al estilo de Google Cloud Pricing Calculator. Muestra totales mensuales, anuales y a 3
  años, admite varias monedas y descuentos por compromiso, hace previsiones con un % de crecimiento y exporta a CSV o JSON.
  Además hay una página de recomendaciones con unas 20 reglas de coste, seguridad y fiabilidad, que se pueden aplicar o
  descartar.

  Cloud Shell: muchos comandos gcloud nuevos, por ejemplo routers con BGP, attachments de Interconnect, upgrade de clústeres y
  node pools, IAP, kms encrypt y deploy releases promote.

  Cambios en el comportamiento que ya existía:
  - gcloud container clusters create ahora crea un clúster Standard; antes creaba uno Autopilot por error. Para Autopilot sigue
    estando create-auto.
  - El mundo «tienda» (/gcpd) recibe recursos nuevos: node pools, backups, un pipeline de Cloud Deploy y VPN con BGP hasta un
    centro de datos en Madrid.

  Pruebas: el agente pasó 44 pruebas de API, 79 comandos de Cloud Shell y abrió los 89 formularios nuevos en Chrome sin
  interfaz gráfica, sin errores de JavaScript. Hubo cuatro fallos y todos tenían explicación:
  - Tres eran acciones lanzadas mientras el recurso aún estaba cambiando de estado; funcionaron al repetirlas.
  - Uno fue un bloqueo correcto: no deja borrar un clúster que tiene un plan de backup.

● La consola AWS está terminada e integrada en la plataforma. Tiene su entrada en el menú lateral, una tarjeta en Inicio, el
  filtro de actividad y el tema claro u oscuro. También la recogen el script de restablecer datos y el build de Netlify.

  Alcance: 42 servicios y 98 tipos de recurso en 20 regiones.
  - Contenedores: EKS completo: node groups, add-ons, access entries, Pod Identity, IRSA/OIDC y upgrades.
  - Redes: VPC con NAT, peering, Transit Gateway y VPN; ELB, Route 53, ACM, API Gateway con authorizers JWT y Direct Connect.
  - Identidad y seguridad: IAM y KMS.
  - Bases de datos y mensajería: RDS/Aurora, MSK (Kafka) y Amazon MQ.
  - Observabilidad: CloudWatch con alarmas, logs y Synthetics.
  - Gestión y costes: Step Functions, CloudFormation, Organizations, Cost Explorer con previsión de capacidad y Pricing
    Calculator.

  Mundo inicial: la cuenta 123456789012 trae Apigee Hybrid sobre EKS en 8 regiones, como en la primera oferta del compendio.
  Los clústeres tienen versiones de Kubernetes mezcladas para practicar upgrades, y hay DNS con enrutamiento por latencia y
  health checks.

  Validaciones realistas:
  - No deja borrar una VPC que aún tiene subredes.
  - Un clúster EKS necesita subredes en al menos 2 zonas de disponibilidad.
  - Los upgrades de EKS van de una versión menor en una versión menor.
  - Un listener HTTPS necesita un certificado emitido.

  CloudShell: incluye la AWS CLI con --output y --query, eksctl y kubectl en modo lectura.

  Limitaciones: las métricas y los logs son sintéticos, kubectl sólo lee, y --query admite sólo una parte de JMESPath.

  Pruebas: el agente lo probó por API, con unos 30 comandos de CloudShell y abriendo unas 30 pantallas en Edge sin interfaz
  gráfica, sin errores de JavaScript.

  El agente de clouds del terminal ya terminó.

  aws y eksctl:
  - El terminal tiene ahora la AWS CLI y eksctl, con perfiles, SSO y los códigos de salida reales.
  - Los permisos dependen del rol:
    - sre: puede operar, pero en producción hay un bloqueo explícito que le impide borrar datos.
    - developer: sólo puede escribir en la cuenta de no producción.
    - viewer: sólo lectura y sin acceso a secretos.
  - El mundo tiene ahora clústeres EKS: eks-dev, eks-pre, eks-prod y 7 clústeres regionales de Apigee. Con kubectl y helm se
    trabaja sobre ellos después de aws eks update-kubeconfig.
  - Los usuarios que ya existían los reciben solos en su siguiente comando, sin perder nada.
  - Hay escenarios encadenados entre servicios:
    - Un certificado ACM no pasa a emitido hasta que se crea su registro CNAME en Route 53.
    - Un canary de Synthetics falla si a un certificado le quedan menos de 14 días o si no hay pods listos.
    - Una ejecución de Step Functions falla si apigee-runtime no tiene pods listos.

  az mucho más amplio:
  - Node pools, complementos, Workload Identity y OIDC en AKS.
  - Key Vault, App Configuration, Entra ID (SP y federated credentials) y consultas KQL en Log Analytics.
  - Event Hubs, SQL, ADLS Gen2, Databricks, VPN con BGP, ARO y Azure DevOps.

  gcloud y un comando gsutil nuevo:
  - --format, --filter y --sort-by funcionan como en la herramienta real.
  - Redes: subredes, firewall, routers con BGP, túneles VPN e Interconnect.
  - GKE: node pools y upgrades del clúster y de los nodos.
  - IAM y Workload Identity, Cloud Storage, Cloud SQL, KMS, secretos, logging, monitoring y billing.

  Averías preparadas para practicar:
  - Una regla de firewall abierta a todo Internet.
  - Un túnel VPN caído por una clave compartida que no coincide.
  - Una base de datos al 92 % de su tamaño.
  - Un secreto a punto de caducar.
  - Una federated credential con una errata en el subject.

  Cambios en lo que ya existía:
  - az y gcloud siguen funcionando como antes en los comandos que ya tenían; el agente los volvió a probar.
  - La función que sincroniza el número de nodos con los portales ahora admite varios node pools; con un solo pool hace lo
    mismo que antes.
  - Añadió 8 preguntas al quiz.

  Detalle pendiente: si escribes $? en la misma línea que el comando anterior, muestra el código de salida de la línea previa.
  En líneas separadas funciona bien.

  Queda un solo agente, el de herramientas de plataforma del terminal: OpenShift, Terraform, Ansible, Argo CD, Vault y
  similares.

La plataforma ya cubre lo que pide el compendio: el glosario está ampliado, hay un simulador de AWS nuevo, y Azure, Google
  Cloud y el terminal Linux tienen las funcionalidades que faltaban. 

  Lo probé todo junto con una base de datos y un puerto temporales, así que data/simuladores.db no se ha tocado. El servidor
  arranca y responden todas las áreas: Inicio, AWS, Google Cloud (base y desplegado), Azure, Tests y el terminal. El resumen de
  Inicio ya incluye AWS.

  Glosario: pasa de 437 a 918 términos y de 12 a 21 categorías. Las categorías nuevas son AWS, OpenShift, IaC/automatización,
  Seguridad, IA/MLOps, Virtualización y backup, Middleware/ITSM, Preventa y Certificaciones. El glosario interactivo las
  muestra solo.

  AWS (nuevo, en /aws):
  - Consola con 42 servicios y 98 tipos de recurso: EKS (node groups, add-ons, IRSA/OIDC, upgrades), VPC, IAM, Route 53, ACM,
    CloudWatch y Synthetics, API Gateway, RDS, Step Functions, Cost Explorer, Pricing Calculator y más.
  - Mundo inicial con Apigee Hybrid sobre EKS en 8 regiones, como en la primera oferta del compendio.
  - CloudShell con aws, eksctl y kubectl de sólo lectura.
  - Está en el menú, en Inicio, en el script de restablecer datos y en el build de Netlify.

  Azure: 16 tipos de recurso nuevos, entre ellos Databricks con Unity Catalog y MLflow, App Configuration, registros de
  aplicación de Entra ID, ARO, Azure DevOps, Managed Prometheus y Grafana, MySQL, NAT Gateway, ExpressRoute y Backup Vault.
  Amplía AKS, ADLS Gen2, Durable Functions, Event Hubs y SQL, y añade unos 120 comandos az en su Cloud Shell. El build compila
  sin errores.

  Google Cloud: pasa de 88 a 172 tipos de recurso. Añade Interconnect con BGP, node pools y upgrades de GKE, Backup for GKE,
  Backup and DR, Infrastructure Manager, Cloud Deploy, Managed Kafka, AlloyDB, IAP y VPC Service Controls. Incluye también una
  calculadora de precios y una página de recomendaciones.

  Terminal: pasa de unos 250 a 415 comandos.
  - Clouds: aws y eksctl con clústeres EKS en el mundo; az y gcloud mucho más amplios.
  - OpenShift: oc con un clúster ocp-prod, Operators y OLM, MachineConfigPools y routes.
  - GitOps y seguridad de la plataforma: argocd, vault, kubeseal, velero, istioctl, trivy.
  - Infraestructura como código: terraform lee los ficheros .tf reales; ansible y awx sí actúan sobre los servidores.
  - Servidores de práctica: RHEL 9, RHEL 8, Oracle Linux, SLES 15, Debian y Windows, a los que se entra con ssh. Ahí están LVM,
    multipath, SELinux, nmcli, dnf, zypper, AD y PowerShell.
  - Datos, mensajería y MLOps: psql con PostGIS, Kafka, Pulsar, mlflow, databricks y kcadm.sh (Keycloak).
  - Desarrollo: python, pytest, java/mvn, symfony, nest, claude.
  - Práctica: cada área trae averías preparadas, como un túnel VPN caído, un lock de Terraform o httpd bloqueado por SELinux.
    Hay 8 tareas prácticas nuevas (T19–T26) y unas 34 preguntas de quiz más.

  Lo que conviene que sepas:
  - Python del usuario: python/pytest ejecutan de verdad el código del usuario en el servidor. Va aislado, con un límite de 8 s
    y sin acceso a os ni a subprocess, y probé los intentos de escape habituales sin éxito. Aun así, este tipo de aislamiento
    en Python nunca es infalible. Si despliegas el servidor en público, tenlo en cuenta.
  - Dependencia nueva: he añadido Jinja2>=3.0 a modules/commands/requirements.txt para Ansible. Ejecuta pip install -r
    modules/commands/requirements.txt.
  - Everpure: en el glosario lo describí con cautela como almacenamiento all-flash «asociado a Pure Storage». Confírmame qué
    es.
  - Ejemplos del glosario: algunos usan herramientas reales que el terminal no simula, como govc, virsh, rosa, tkn o skopeo.
    Son ejemplos de uso real, no comandos del simulador.
  - Limitaciones menores:
    - Las métricas de AWS son sintéticas y su --query sólo admite una parte de JMESPath.
    - En Azure, los registros de Entra y las organizaciones de DevOps tienen que estar dentro de un grupo de recursos, cosa que
      en Azure real no pasa.
    - $? en la misma línea que el comando anterior muestra el código de salida de la línea previa.
  - Usuarios que ya existen: reciben los añadidos (EKS, servidores, repos, recursos nuevos de Azure) la próxima vez que entren,
    sin perder nada.


