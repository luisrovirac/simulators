// Contenido del centro de entrevistas: laboratorios prácticos en vivo,
// preguntas técnicas por dominio y escenarios de arquitectura (ES / EN).

export const INTERVIEW_CATEGORIES = [
  { id: "all", labelEs: "Todas", labelEn: "All" },
  { id: "compute", labelEs: "Cómputo", labelEn: "Compute" },
  { id: "networking", labelEs: "Redes", labelEn: "Networking" },
  { id: "storage", labelEs: "Almacenamiento", labelEn: "Storage" },
  { id: "identity", labelEs: "Identidad y RBAC", labelEn: "Identity & RBAC" },
  { id: "monitoring", labelEs: "Monitorización", labelEn: "Monitoring" },
  { id: "architecture", labelEs: "Arquitectura y FinOps", labelEn: "Architecture & FinOps" },
];

export const INTERVIEW_LABS = [
  {
    id: "lab-governance-storage",
    category: "storage",
    difficulty: "junior",
    durationMin: 5,
    href: "/create?type=Microsoft.Storage/storageAccounts",
    title: {
      es: "1. Gobernanza, Etiquetas y Storage Redundante",
      en: "1. Governance, Tags & Geo-Redundant Storage",
    },
    scenario: {
      es: "En una entrevista te piden aislar un entorno nuevo en España con etiquetado obligatorio de FinOps y una cuenta de almacenamiento con replicación geográfica.",
      en: "In an interview scenario, you are asked to isolate a new workload in Spain Central with FinOps tags and a geo-redundant storage account.",
    },
    tasks: {
      es: [
        "Crea un grupo de recursos llamado «rg-interview-prod» en la región «spaincentral».",
        "Añade al grupo de recursos las etiquetas «env: prod» y «owner» (cualquier valor).",
        "Dentro de «rg-interview-prod», crea una cuenta de almacenamiento con replicación «GRS» y nivel de acceso «Hot».",
      ],
      en: [
        "Create a resource group named «rg-interview-prod» in the «spaincentral» region.",
        "Add tags «env: prod» and «owner» (any value) to that resource group.",
        "Inside «rg-interview-prod», create a Storage Account with «GRS» replication and «Hot» access tier.",
      ],
    },
    hint: {
      es: "Puedes crear el grupo desde «Grupos de recursos» o directamente en el paso Básicos de «Crear un recurso».",
      en: "You can create the group from «Resource groups» or inline during the Basics step of «Create a resource».",
    },
  },
  {
    id: "lab-vm-lifecycle",
    category: "compute",
    difficulty: "junior",
    durationMin: 5,
    href: "/create?type=Microsoft.Compute/virtualMachines",
    title: {
      es: "2. Despliegue de VM Linux y Optimización",
      en: "2. Linux VM Deployment & Lifecycle",
    },
    scenario: {
      es: "El equipo de desarrollo necesita una máquina virtual Ubuntu económica en el grupo «rg-app-dev» y debes garantizar que quede en ejecución.",
      en: "The development team needs an affordable Ubuntu virtual machine inside «rg-app-dev», and it must be running.",
    },
    tasks: {
      es: [
        "Crea una máquina virtual en el grupo «rg-app-dev» con SO «Ubuntu 24.04 LTS» o «Ubuntu 22.04 LTS».",
        "Usa el tamaño económico «Standard_B2s» y desactiva la IP pública (publicIp = false) por seguridad.",
        "Verifica que la VM quede en estado «Running» (En ejecución).",
      ],
      en: [
        "Create a virtual machine inside «rg-app-dev» running «Ubuntu 24.04 LTS» or «Ubuntu 22.04 LTS».",
        "Select the cost-effective «Standard_B2s» size and disable public IP (publicIp = false) for security.",
        "Verify that the VM status is «Running».",
      ],
    },
    hint: {
      es: "Recuerda en el paso Avanzado de creación cambiar el tamaño a Standard_B2s y apagar el interruptor de IP pública.",
      en: "In the Advanced step of the wizard, choose Standard_B2s and toggle off Public IP.",
    },
  },
  {
    id: "lab-network-security",
    category: "networking",
    difficulty: "mid",
    durationMin: 6,
    href: "/create?type=Microsoft.Network/virtualNetworks",
    title: {
      es: "3. Topología VNet, NSG y Key Vault Seguro",
      en: "3. VNet Topology, NSG & Hardened Key Vault",
    },
    scenario: {
      es: "Arquitectura segura: diseña una red virtual segmentada, restringe el tráfico entrante solo a HTTPS (443) y protege secretos frente a borrado accidental.",
      en: "Zero-trust setup: deploy a segmented virtual network, restrict inbound traffic to HTTPS (443), and protect secrets against accidental deletion.",
    },
    tasks: {
      es: [
        "Crea una Red virtual con espacio de direcciones «10.20.0.0/16» y al menos 2 subredes.",
        "Crea un Grupo de seguridad de red (NSG) que solo permita el puerto de entrada «443» (sin puerto 80 ni 22/3389).",
        "Crea un Key Vault con protección de purga («purgeProtection») habilitada.",
      ],
      en: [
        "Create a Virtual Network with address space «10.20.0.0/16» and at least 2 subnets.",
        "Create a Network Security Group (NSG) allowing only inbound port «443» (no 80, 22, or 3389).",
        "Create a Key Vault with purge protection («purgeProtection») enabled.",
      ],
    },
    hint: {
      es: "En «Todos los servicios» filtra por Redes y Seguridad para crear los tres recursos.",
      en: "Filter by Networking and Security in «All services» to provision the three resources.",
    },
  },
  {
    id: "lab-iam-rbac",
    category: "identity",
    difficulty: "mid",
    durationMin: 5,
    href: "/users",
    title: {
      es: "4. Microsoft Entra ID y Mínimo Privilegio (RBAC)",
      en: "4. Microsoft Entra ID & Least Privilege RBAC",
    },
    scenario: {
      es: "Se incorpora un nuevo ingeniero llamado Carlos. Debe tener acceso mínimo en el directorio pero poder desplegar recursos únicamente en el Sandbox.",
      en: "A new engineer named Carlos joins the team. Grant minimal directory permissions while allowing deployments only inside the Sandbox group.",
    },
    tasks: {
      es: [
        "Crea el usuario «carlos@contoso.onmicrosoft.com» con rol de directorio «Reader» (Lector).",
        "En «Asignaciones de roles (IAM)», asígnale el rol «Contributor» con ámbito limitado al grupo «rg-lab-sandbox».",
      ],
      en: [
        "Create user «carlos@contoso.onmicrosoft.com» with directory role «Reader».",
        "In «Role assignments (IAM)», assign him «Contributor» scoped strictly to «rg-lab-sandbox».",
      ],
    },
    hint: {
      es: "Ve a Microsoft Entra ID (/users). Si iniciaste sesión como Colaborador o Lector, entra primero como Ana Torres (Global Administrator).",
      en: "Open Microsoft Entra ID (/users). If you are signed in as Contributor or Reader, sign in as Ana Torres (Global Administrator) first.",
    },
  },
  {
    id: "lab-monitoring-alerts",
    category: "monitoring",
    difficulty: "junior",
    durationMin: 4,
    href: "/monitor/alerts",
    title: {
      es: "5. Alertas Proactivas en Azure Monitor",
      en: "5. Proactive Alerting with Azure Monitor",
    },
    scenario: {
      es: "Tras un incidente de caída en producción, necesitas configurar alertas críticas habilitadas tanto para la aplicación web como para la base SQL.",
      en: "After a production outage, configure enabled critical alerts to catch CPU spikes and database saturation early.",
    },
    tasks: {
      es: [
        "Crea una nueva regla de alerta habilitada de severidad «Sev1» apuntando a un recurso de producción (p. ej. «vm-win-01» o «app-contoso-web»).",
        "Habilita también la regla «alert-sql-dtu» que viene deshabilitada por defecto.",
      ],
      en: [
        "Create a new enabled «Sev1» alert rule targeting a production resource (e.g., «vm-win-01» or «app-contoso-web»).",
        "Enable the existing «alert-sql-dtu» rule which starts disabled by default.",
      ],
    },
    hint: {
      es: "Puedes gestionar y activar todas las reglas desde Monitor → Alertas.",
      en: "You can create and toggle rules from Monitor → Alerts.",
    },
  },
  {
    id: "lab-finops-budget",
    category: "architecture",
    difficulty: "mid",
    durationMin: 5,
    href: "/cost/budgets",
    title: {
      es: "6. Control FinOps: Presupuestos y App Service PaaS",
      en: "6. FinOps Control: Budgets & Secure PaaS Web App",
    },
    scenario: {
      es: "Finanzas exige controlar el gasto de Desarrollo y migrar un microservicio a PaaS asegurando tráfico cifrado HTTPS.",
      en: "Finance requires capping Development spend and deploying a microservice to PaaS with enforced HTTPS.",
    },
    tasks: {
      es: [
        "Crea o ajusta un presupuesto mensual en la suscripción «Development» por un monto máximo de 1000 €/$ (<= 1000).",
        "Despliega una Aplicación web («Microsoft.Web/sites») con «Solo HTTPS» activado.",
      ],
      en: [
        "Create or ensure a monthly budget on the «Development» subscription with an amount <= 1000.",
        "Deploy a Web App («Microsoft.Web/sites») with «HTTPS Only» enabled.",
      ],
    },
    hint: {
      es: "Revisa Administración de costos → Presupuestos y luego crea una Web App en «Crear un recurso».",
      en: "Visit Cost Management → Budgets and create a Web App in «Create a resource».",
    },
  },
  {
    id: "lab-cli-cloudshell",
    category: "compute",
    difficulty: "senior",
    durationMin: 5,
    href: "/",
    title: {
      es: "7. Automatización con Azure CLI en Cloud Shell",
      en: "7. Azure CLI Automation via Cloud Shell",
    },
    scenario: {
      es: "En entrevistas prácticas te pedirán resolver tareas rápidamente sin usar el ratón, empleando el CLI `az` en Cloud Shell.",
      en: "In live technical interviews, you will often be asked to provision and manage resources using the `az` CLI in Cloud Shell.",
    },
    tasks: {
      es: [
        "Abre Cloud Shell (>_) en la barra superior.",
        "Crea el grupo «rg-cli-lab» con el comando: `az group create -n rg-cli-lab -l eastus`",
        "Crea una cuenta de almacenamiento dentro con `az storage account create -n stclilab01 -g rg-cli-lab -l eastus --sku Standard_ZRS`",
      ],
      en: [
        "Open Cloud Shell (>_) in the top bar.",
        "Create resource group «rg-cli-lab» using: `az group create -n rg-cli-lab -l eastus`",
        "Create a storage account inside it using `az storage account create -n stclilab01 -g rg-cli-lab -l eastus --sku Standard_ZRS`",
      ],
    },
    hint: {
      es: "Escribe `help` dentro de Cloud Shell para ver todos los comandos `az` interactivos soportados.",
      en: "Type `help` inside Cloud Shell to see all supported interactive `az` commands.",
    },
  },
  {
    id: "lab-observability-containers",
    category: "monitoring",
    difficulty: "senior",
    durationMin: 6,
    href: "/create?type=Microsoft.ContainerRegistry/registries",
    title: {
      es: "8. Contenedores Privados y Observabilidad",
      en: "8. Private Container Registry & Observability",
    },
    scenario: {
      es: "Prepara el entorno para contenedores en producción sin credenciales de administrador expuestas y con retención de logs de auditoría de 90 días.",
      en: "Harden container operations by disabling the ACR admin user and configuring 90-day log retention for compliance.",
    },
    tasks: {
      es: [
        "Crea un Registro de contenedores (ACR) con SKU «Premium» y usuario administrador deshabilitado (adminUser = false).",
        "Actualiza el área de trabajo de Log Analytics «log-contoso» para que su retención sea de al menos 90 días.",
      ],
      en: [
        "Create a Container Registry (ACR) with SKU «Premium» and admin user disabled (adminUser = false).",
        "Update the «log-contoso» Log Analytics workspace to retain logs for at least 90 days.",
      ],
    },
    hint: {
      es: "Edita las propiedades de «log-contoso» desde Todos los recursos → log-contoso → Propiedades.",
      en: "Edit «log-contoso» properties from All resources → log-contoso → Properties.",
    },
  },
  {
    id: "lab-governance-policy",
    category: "architecture",
    difficulty: "mid",
    durationMin: 7,
    href: "/policy",
    title: {
      es: "9. Gobernanza con Azure Policy y bloqueos",
      en: "9. Governance with Azure Policy and Locks",
    },
    scenario: {
      es: "El equipo de cumplimiento exige residencia de datos en Europa para el entorno sandbox, que nadie pueda borrar el grupo por accidente y que las etiquetas del grupo se propaguen a los recursos.",
      en: "Compliance requires EU data residency for the sandbox, protection against accidental deletion of the group and automatic propagation of group tags to resources.",
    },
    tasks: {
      es: [
        "Asigna la directiva «Ubicaciones permitidas» con efecto «Deny» en un ámbito que incluya «rg-lab-sandbox» (sin «eastus» ni «eastus2» en la lista).",
        "Crea un bloqueo «CanNotDelete» o «ReadOnly» sobre el grupo «rg-lab-sandbox».",
        "Asigna la directiva «Heredar una etiqueta del grupo de recursos» con efecto «Modify».",
      ],
      en: [
        "Assign the «Allowed locations» policy with «Deny» effect at a scope that includes «rg-lab-sandbox» (without «eastus» or «eastus2» in the list).",
        "Create a «CanNotDelete» or «ReadOnly» lock on the «rg-lab-sandbox» resource group.",
        "Assign the «Inherit a tag from the resource group» policy with «Modify» effect.",
      ],
    },
    hint: {
      es: "Azure Policy → Definiciones → Asignar. Los bloqueos se crean en Grupo de recursos → Bloqueos (requiere Owner, no Contributor). Prueba luego a crear un recurso en eastus: verás RequestDisallowedByPolicy.",
      en: "Azure Policy → Definitions → Assign. Locks live in Resource group → Locks (needs Owner, not Contributor). Then try creating a resource in eastus: you will get RequestDisallowedByPolicy.",
    },
  },
  {
    id: "lab-network-segmentation",
    category: "networking",
    difficulty: "senior",
    durationMin: 8,
    href: "/resources/res-vnet-hub",
    title: {
      es: "10. Segmentación de red: subredes, NSG y peering",
      en: "10. Network segmentation: subnets, NSG and peering",
    },
    scenario: {
      es: "Una auditoría detectó RDP abierto a Internet en «nsg-web». Además, el equipo de aplicaciones necesita una subred nueva en el hub y conectividad con la spoke «vnet-spoke-app».",
      en: "An audit found RDP open to the Internet on «nsg-web». The app team also needs a new subnet in the hub and connectivity to the «vnet-spoke-app» spoke.",
    },
    tasks: {
      es: [
        "En «vnet-hub», crea una subred «snet-app» dentro de 10.0.0.0/16 sin solaparse con las existentes.",
        "Asegura que en «nsg-web» el tráfico entrante desde Internet al puerto 3389 quede DENEGADO (compruébalo con la comprobación de flujo de IP).",
        "Crea un emparejamiento desde «vnet-hub» hacia «vnet-spoke-app» en estado «Connected».",
      ],
      en: [
        "In «vnet-hub», create subnet «snet-app» inside 10.0.0.0/16 without overlapping existing subnets.",
        "Make sure inbound Internet traffic to port 3389 is DENIED on «nsg-web» (verify it with IP flow verify).",
        "Create a peering from «vnet-hub» to «vnet-spoke-app» in «Connected» state.",
      ],
    },
    hint: {
      es: "Recuerda: gana la regla con el número de prioridad MÁS BAJO. Puedes borrar «Allow-RDP-Temp» o añadir una regla Deny con prioridad < 300. El peering falla si los espacios de direcciones se solapan.",
      en: "Remember: the rule with the LOWEST priority number wins. Delete «Allow-RDP-Temp» or add a Deny rule with priority < 300. Peering fails if address spaces overlap.",
    },
  },
  {
    id: "lab-bcdr-iac",
    category: "architecture",
    difficulty: "senior",
    durationMin: 8,
    href: "/deployments",
    title: {
      es: "11. Continuidad de negocio e infraestructura como código",
      en: "11. Business continuity and Infrastructure as Code",
    },
    scenario: {
      es: "Prepara el plan BCDR: la VM de producción debe tener copia de seguridad, los datos deben sobrevivir a una caída regional y el entorno sandbox debe desplegarse de forma repetible con ARM.",
      en: "Prepare the BCDR plan: the production VM must be backed up, data must survive a regional outage and the sandbox must be deployed repeatably with ARM.",
    },
    tasks: {
      es: [
        "Protege «vm-win-01» como elemento de copia de seguridad en un almacén de Recovery Services.",
        "Cambia «stprodcontoso01» a una replicación con redundancia geográfica (GRS, GZRS o RA-GRS).",
        "Realiza una implementación ARM correcta (Succeeded) en «rg-lab-sandbox».",
      ],
      en: [
        "Protect «vm-win-01» as a backup item in a Recovery Services vault.",
        "Change «stprodcontoso01» to geo-redundant replication (GRS, GZRS or RA-GRS).",
        "Run a successful (Succeeded) ARM deployment into «rg-lab-sandbox».",
      ],
    },
    hint: {
      es: "rsv-contoso-prod → Configuración del servicio → Elementos de copia de seguridad. Advisor ofrece «Corrección rápida» para la replicación. En Implementaciones usa What-If antes de desplegar.",
      en: "rsv-contoso-prod → Service configuration → Backup items. Advisor offers a «Quick fix» for replication. In Deployments, run What-If before deploying.",
    },
  },
];

export const INTERVIEW_QUESTIONS = [
  // COMPUTE
  {
    id: "q-comp-1",
    category: "compute",
    difficulty: "junior",
    question: {
      es: "¿Cuál es la diferencia clave entre «Detener» (Stop desde el SO) y «Detener / Desasignar» (Stop / Deallocate) una VM en Azure?",
      en: "What is the key difference between stopping a VM from inside the OS vs «Stop (Deallocate)» in the Azure Portal?",
    },
    options: {
      es: [
        "Al desasignar se liberan los recursos de cómputo y dejas de pagar por la CPU/RAM de la VM.",
        "Stop dentro del SO elimina automáticamente los discos administrados de la VM.",
        "Desasignar cambia el SKU de la VM a Standard_B1s automáticamente.",
        "No hay diferencia: ambos detienen la facturación de cómputo y almacenamiento.",
      ],
      en: [
        "Deallocating releases the underlying compute hardware and stops compute billing for the VM.",
        "Stopping from inside the OS automatically deletes the managed OS disk.",
        "Deallocating automatically downgrades the VM SKU to Standard_B1s.",
        "There is no difference: both stop compute and storage billing.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Cuando apagas desde el sistema operativo (Stopped), Azure mantiene asignado el hardware reservado y sigue cobrando el cómputo. Al pulsar Detener en el portal (Stopped/Deallocated), se libera el hardware y solo sigues pagando el almacenamiento del disco e IP estática si existe.",
      en: "Shutting down inside the guest OS keeps the VM allocated on physical hardware, so compute charges continue. Stopping via Azure Portal/CLI deallocates the compute reservation so you only pay for attached storage and static IPs.",
    },
    talkingPoints: {
      es: [
        "Menciona el estado «Stopped (Deallocated)» vs «Stopped».",
        "Aclara que los discos administrados y las IPs públicas estáticas siguen generando costo.",
        "Conecta con FinOps: usar Azure Automation o DevTest Labs para auto-shutdown fuera de horario.",
      ],
      en: [
        "Mention «Stopped (Deallocated)» vs «Stopped» power states.",
        "Clarify that managed disks and static public IPs still incur charges.",
        "Tie it to FinOps: auto-shutdown schedules for dev/test VMs.",
      ],
    },
    practiceHref: "/resources/res-vm-win01",
  },
  {
    id: "q-comp-2",
    category: "compute",
    difficulty: "mid",
    question: {
      es: "¿Qué SLA ofrece Azure para máquinas virtuales de producción desplegadas en distintas Zonas de Disponibilidad (Availability Zones) dentro de una región?",
      en: "What uptime SLA does Azure guarantee when deploying 2 or more VMs across different Availability Zones in a region?",
    },
    options: {
      es: ["99.9%", "99.95%", "99.99%", "99.5%"],
      en: ["99.9%", "99.95%", "99.99%", "99.5%"],
    },
    correctIndex: 2,
    explanation: {
      es: "Dos o más VMs distribuidas en al menos 2 Availability Zones alcanzan un SLA del 99.99% (protección ante fallos completos de datacenter). Un Availability Set ofrece 99.95% y una sola VM con Premium SSD ofrece 99.9%.",
      en: "Two or more VMs spread across 2+ Availability Zones achieve a 99.99% SLA (datacenter-level fault isolation). Availability Sets provide 99.95%, while a single VM with Premium SSD has a 99.9% SLA.",
    },
    talkingPoints: {
      es: [
        "Compara los 3 niveles: Single VM (99.9% con Premium SSD), Availability Set (99.95%), Availability Zones (99.99%).",
        "Explica Fault Domains vs Update Domains en Availability Sets.",
      ],
      en: [
        "Compare the SLA tiers: Single VM w/ Premium SSD (99.9%), Availability Set (99.95%), Availability Zones (99.99%).",
        "Explain Fault Domains vs Update Domains inside Availability Sets.",
      ],
    },
    practiceHref: "/create?type=Microsoft.Compute/virtualMachines",
  },
  {
    id: "q-comp-3",
    category: "compute",
    difficulty: "mid",
    question: {
      es: "En Azure App Service, ¿qué define realmente la capacidad de cómputo, las características de escalado y el costo mensual de una Web App?",
      en: "In Azure App Service, what resource actually defines the compute capacity, scaling features, and monthly cost of a Web App?",
    },
    options: {
      es: [
        "El App Service Plan (Microsoft.Web/serverFarms)",
        "El Application Insights asociado",
        "La cadena de conexión en Key Vault",
        "El runtime seleccionado (Node, .NET, Python)",
      ],
      en: [
        "The App Service Plan (Microsoft.Web/serverFarms)",
        "The attached Application Insights component",
        "The Key Vault connection string",
        "The selected language runtime (Node, .NET, Python)",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Varias Web Apps pueden compartir un mismo App Service Plan y se factura por el plan (Free, B1, S1, P1v3, etc.), no por cada sitio web individual.",
      en: "Multiple Web Apps can share a single App Service Plan. Billing, CPU/RAM, VNet integration, and autoscaling depend on the App Service Plan tier (Free, B1, S1, P1v3, etc.).",
    },
    talkingPoints: {
      es: [
        "Diferencia Scale Up (cambiar SKU, ej. S1 → P1v3) vs Scale Out (aumentar instancias).",
        "Menciona Deployment Slots disponibles a partir de Standard (S1).",
      ],
      en: [
        "Differentiate Scale Up (tier change, e.g. S1 → P1v3) vs Scale Out (instance count).",
        "Mention Deployment Slots (blue/green swaps) available from Standard tier upwards.",
      ],
    },
    practiceHref: "/create?type=Microsoft.Web/serverFarms",
  },
  {
    id: "q-comp-4",
    category: "compute",
    difficulty: "senior",
    question: {
      es: "¿Cuándo elegirías Azure Container Apps frente a Azure Kubernetes Service (AKS) en una arquitectura nueva?",
      en: "When would you recommend Azure Container Apps over Azure Kubernetes Service (AKS) for a new workload?",
    },
    options: {
      es: [
        "Cuando necesitas microservicios serverless con escalado por eventos (KEDA) y Dapr sin gestionar el plano de control de Kubernetes.",
        "Cuando necesitas acceso directo al API server de Kubernetes, DaemonSets y control total de nodos.",
        "Cuando ejecutas aplicaciones Windows monolíticas que requieren escritorio remoto RDP.",
        "Cuando necesitas almacenar blobs de más de 100 TB sin contenedores.",
      ],
      en: [
        "When you want serverless microservices with KEDA event-driven scaling and Dapr without managing Kubernetes control planes.",
        "When you need direct Kubernetes API server access, DaemonSets, and full node-pool customization.",
        "When running legacy Windows monoliths requiring RDP desktop access.",
        "When storing 100 TB+ of unstructured blobs without containers.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure Container Apps abstrae Kubernetes, ofrece escalado a cero con KEDA e integración nativa con Envoy y Dapr. AKS es ideal cuando el equipo necesita el ecosistema completo de Kubernetes o control granular de nodos.",
      en: "Container Apps abstracts Kubernetes while offering KEDA scale-to-zero, Envoy ingress, and Dapr. Choose AKS when you need full Kubernetes API access, custom operators, or strict node-level control.",
    },
    talkingPoints: {
      es: [
        "Habla del espectro de cómputo en Azure: VMs → App Service → Container Apps → AKS → Functions.",
        "Menciona el trade-off entre control operativo y velocidad de entrega.",
      ],
      en: [
        "Frame the Azure compute spectrum: VMs → App Service → Container Apps → AKS → Functions.",
        "Highlight the operational overhead vs control trade-off.",
      ],
    },
    practiceHref: "/create?type=Microsoft.ContainerRegistry/registries",
  },
  {
    id: "q-comp-5",
    category: "compute",
    difficulty: "junior",
    question: {
      es: "¿Qué servicio permite ejecutar código sin servidor orientado a eventos pagando únicamente por ejecución (Consumption Plan)?",
      en: "Which Azure service lets you run event-driven serverless code while paying only per execution on a Consumption Plan?",
    },
    options: {
      es: ["Azure Functions", "Azure Virtual Machine Scale Sets", "Azure Dedicated Host", "Azure Bastion"],
      en: ["Azure Functions", "Azure Virtual Machine Scale Sets", "Azure Dedicated Host", "Azure Bastion"],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure Functions ejecuta funciones disparadas por triggers (HTTP, Queue, Timer, Event Grid) y en plan Consumption escala automáticamente incluso a 0 instancias.",
      en: "Azure Functions runs trigger-based code (HTTP, Queue, Timer, Event Grid) and scales to zero on the Consumption plan.",
    },
    talkingPoints: {
      es: [
        "Menciona el problema de Cold Start en Consumption Plan y cómo mitigarlo con Premium Plan (EP1) o Flex Consumption.",
      ],
      en: [
        "Mention cold starts in Consumption Plan and mitigating them with Premium Plan or Flex Consumption.",
      ],
    },
    practiceHref: "/all-services",
  },

  // NETWORKING
  {
    id: "q-net-1",
    category: "networking",
    difficulty: "junior",
    question: {
      es: "En una VNet con espacio de direcciones 10.0.0.0/16, ¿cuántas direcciones IP utilizables por tus recursos tiene una subred /24 (recordando las IPs reservadas por Azure)?",
      en: "In a 10.0.0.0/16 VNet, how many usable IP addresses does a /24 subnet provide after accounting for Azure reserved IPs?",
    },
    options: {
      es: ["251 IPs utilizables (Azure reserva 5 IPs por subred)", "254 IPs utilizables (como en redes on-premises)", "256 IPs utilizables", "248 IPs utilizables"],
      en: ["251 usable IPs (Azure reserves 5 IPs per subnet)", "254 usable IPs (same as on-premises)", "256 usable IPs", "248 usable IPs"],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure reserva 5 direcciones en cada subred: la primera (.0 red), la segunda (.1 gateway por defecto), la tercera y cuarta (.2 y .3 mapeadas para Azure DNS) y la última (.255 broadcast). 256 - 5 = 251.",
      en: "Azure reserves 5 IPs in every subnet: .0 (network), .1 (default gateway), .2 and .3 (mapped to Azure DNS), and .255 (broadcast). 256 - 5 = 251.",
    },
    talkingPoints: {
      es: [
        "Esta es una de las preguntas favoritas en entrevistas AZ-104: cita exactamente qué hacen las 5 IPs reservadas (.0, .1, .2, .3, última).",
        "Recuerda que la subred más pequeña permitida en Azure VNet es /29 (8 - 5 = 3 IPs utilizables).",
      ],
      en: [
        "Classic AZ-104 interview question: name all 5 reserved IPs (.0, .1, .2, .3, last).",
        "Smallest supported Azure subnet is /29 (3 usable IPs).",
      ],
    },
    practiceHref: "/create?type=Microsoft.Network/virtualNetworks",
  },
  {
    id: "q-net-2",
    category: "networking",
    difficulty: "mid",
    question: {
      es: "Tienes un VNet Peering entre VNet-A ↔ VNet-Hub y otro entre VNet-Hub ↔ VNet-B. ¿Pueden comunicarse VNet-A y VNet-B directamente por defecto?",
      en: "You configure VNet Peering between VNet-A ↔ VNet-Hub and VNet-Hub ↔ VNet-B. Can VNet-A and VNet-B communicate directly by default?",
    },
    options: {
      es: [
        "No, el VNet Peering no es transitivo; requiere un NVA/Azure Firewall con UDR o peering directo entre A y B.",
        "Sí, todo peering en Azure es transitivo automáticamente.",
        "Sí, siempre que estén en la misma región.",
        "Solo si ambas usan el mismo NSG.",
      ],
      en: [
        "No, VNet Peering is non-transitive; you need an NVA/Azure Firewall with UDRs or direct peering between A and B.",
        "Yes, Azure VNet Peering is transitive by default.",
        "Yes, as long as both VNets are in the same region.",
        "Only if both VNets share the same NSG.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "El VNet Peering en Azure NO es transitivo. En una topología Hub-and-Spoke, los spokes se comunican entre sí pasando por un Azure Firewall o NVA en el Hub mediante User Defined Routes (UDR) o creando peering directo.",
      en: "Azure VNet Peering is NOT transitive. In Hub-and-Spoke topologies, spoke-to-spoke traffic routes through a Hub firewall/NVA using User Defined Routes (UDRs) or direct spoke peering.",
    },
    talkingPoints: {
      es: [
        "Explica la topología Hub-and-Spoke y «Use Remote Gateways» / «Allow Gateway Transit».",
        "Menciona que los rangos CIDR de VNets con peering NO pueden solaparse.",
      ],
      en: [
        "Explain Hub-and-Spoke and «Allow Gateway Transit» / «Use Remote Gateways».",
        "Note that peered VNet address spaces cannot overlap.",
      ],
    },
    practiceHref: "/resources/res-vnet-hub",
  },
  {
    id: "q-net-3",
    category: "networking",
    difficulty: "mid",
    question: {
      es: "¿Cuál es la diferencia principal entre un Azure Load Balancer (L4) y un Azure Application Gateway (L7)?",
      en: "What is the main difference between Azure Load Balancer (L4) and Azure Application Gateway (L7)?",
    },
    options: {
      es: [
        "Load Balancer opera en capa 4 (TCP/UDP) con latencia ultra baja; Application Gateway opera en capa 7 (HTTP/HTTPS) con enrutamiento por URL/host, SSL termination y WAF.",
        "Load Balancer incluye WAF nativo y Application Gateway solo balancea tráfico UDP.",
        "Application Gateway solo funciona para tráfico interno y no admite IP pública.",
        "Son exactamente el mismo servicio con diferente nombre comercial.",
      ],
      en: [
        "Load Balancer operates at Layer 4 (TCP/UDP) with ultra-low latency; Application Gateway operates at Layer 7 (HTTP/HTTPS) with path/host routing, SSL offloading, and WAF.",
        "Load Balancer includes native WAF while Application Gateway only balances UDP.",
        "Application Gateway only works internally without a public IP.",
        "They are identical services with different branding.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure Load Balancer trabaja en transporte (TCP/UDP), ideal para bases de datos, juegos o passthrough. Application Gateway inspecciona HTTP/HTTPS permitiendo reglas por ruta (/api, /images), terminación TLS y Web Application Firewall (WAF).",
      en: "Azure Load Balancer is L4 (TCP/UDP), great for non-HTTP workloads and high throughput. Application Gateway is an L7 reverse proxy supporting URL path routing, cookie affinity, TLS termination, and WAF.",
    },
    talkingPoints: {
      es: [
        "Añade Azure Front Door (L7 global anycast + CDN + WAF) y Traffic Manager (basado en DNS) para completar la matriz de balanceo.",
      ],
      en: [
        "Mention Azure Front Door (global L7 + CDN + WAF) and Traffic Manager (DNS-based global routing) to show full breadth.",
      ],
    },
    practiceHref: "/create?type=Microsoft.Network/networkSecurityGroups",
  },
  {
    id: "q-net-4",
    category: "networking",
    difficulty: "junior",
    question: {
      es: "¿Cuál es la forma más segura y recomendada de conectarse por SSH/RDP a VMs en Azure sin exponerles IPs públicas?",
      en: "What is the most secure, PaaS-native way to RDP/SSH into Azure VMs without assigning public IP addresses to them?",
    },
    options: {
      es: [
        "Azure Bastion (desplegado en AzureBastionSubnet)",
        "Abrir el puerto 22/3389 a 0.0.0.0/0 en el NSG",
        "Asignar una IP pública dinámica a cada VM",
        "Usar Azure Traffic Manager",
      ],
      en: [
        "Azure Bastion (deployed into AzureBastionSubnet)",
        "Open port 22/3389 to 0.0.0.0/0 in the NSG",
        "Assign a dynamic public IP to every VM",
        "Use Azure Traffic Manager",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure Bastion ofrece acceso RDP/SSH seguro directamente sobre TLS (443) desde el portal de Azure o cliente nativo sin exponer puertos de administración ni IPs públicas en las VMs.",
      en: "Azure Bastion provides browser/native RDP & SSH connectivity over TLS (443) without exposing public IPs or management ports on target VMs.",
    },
    talkingPoints: {
      es: [
        "Menciona el requisito exacto de la subred: debe llamarse «AzureBastionSubnet» (mínimo /26).",
        "Alternativa complementaria: Just-In-Time (JIT) VM Access en Microsoft Defender for Cloud.",
      ],
      en: [
        "Mention the exact subnet naming requirement: «AzureBastionSubnet» (/26 or larger).",
        "Also mention Just-In-Time (JIT) VM Access via Defender for Cloud.",
      ],
    },
    practiceHref: "/resources/res-nsg-web",
  },
  {
    id: "q-net-5",
    category: "networking",
    difficulty: "senior",
    question: {
      es: "¿Qué diferencia hay entre Service Endpoint y Private Endpoint al conectar una VNet con Azure SQL o Storage Account?",
      en: "What is the difference between a Virtual Network Service Endpoint and a Private Endpoint when connecting to Azure SQL or Storage?",
    },
    options: {
      es: [
        "Service Endpoint sigue usando la IP pública del servicio PaaS sobre el backbone de Azure; Private Endpoint asigna una IP privada de tu VNet (Private Link) accesible incluso desde on-premises.",
        "Service Endpoint cuesta más que Private Endpoint y requiere DNS privado.",
        "Private Endpoint abre el firewall del recurso PaaS a todo Internet.",
        "Service Endpoint funciona a través de VPN/ExpressRoute sin configuración adicional.",
      ],
      en: [
        "Service Endpoint routes to the PaaS public IP over the Azure backbone; Private Endpoint places a private IP from your VNet directly onto the resource (Private Link), reachable from on-premises.",
        "Service Endpoint is more expensive and requires Private DNS zones.",
        "Private Endpoint exposes the PaaS resource to the public internet.",
        "Service Endpoint works natively across VPN/ExpressRoute without extra hops.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Con Private Endpoint (Azure Private Link) el servicio PaaS obtiene una NIC con IP privada dentro de tu subred, eliminando la exposición pública y permitiendo acceso desde on-premises vía VPN/ExpressRoute (con Azure Private DNS Zones).",
      en: "Private Endpoint (Private Link) creates a NIC with a private IP inside your subnet, completely disabling public access and enabling on-premises connectivity over VPN/ExpressRoute with Private DNS Zones.",
    },
    talkingPoints: {
      es: [
        "Destaca el papel crítico de las Azure Private DNS Zones (p. ej. privatelink.blob.core.windows.net).",
        "Service Endpoints NO son accesibles directamente desde on-premises.",
      ],
      en: [
        "Highlight Azure Private DNS Zones (e.g., privatelink.database.windows.net).",
        "Point out that Service Endpoints cannot be reached directly from on-premises.",
      ],
    },
    practiceHref: "/resources/res-sql-prod",
  },

  // STORAGE
  {
    id: "q-sto-1",
    category: "storage",
    difficulty: "junior",
    question: {
      es: "¿Qué nivel de replicación de Azure Storage protege tus datos frente al fallo completo de una zona de disponibilidad dentro de la misma región?",
      en: "Which Azure Storage redundancy option protects data against an entire Availability Zone failure within a single region?",
    },
    options: {
      es: [
        "ZRS (Zone-Redundant Storage)",
        "LRS (Locally-Redundant Storage)",
        "Cool Access Tier",
        "Blob Soft Delete",
      ],
      en: [
        "ZRS (Zone-Redundant Storage)",
        "LRS (Locally-Redundant Storage)",
        "Cool Access Tier",
        "Blob Soft Delete",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "LRS replica 3 copias síncronas en un único datacenter. ZRS replica 3 copias síncronas distribuidas en 3 Availability Zones de la misma región. GRS y GZRS añaden replicación asíncrona a la región emparejada.",
      en: "LRS stores 3 synchronous copies in one datacenter. ZRS replicates synchronously across 3 Availability Zones in the primary region. GRS/GZRS add asynchronous geo-replication to a paired region.",
    },
    talkingPoints: {
      es: [
        "Recita la escalera de durabilidad: LRS (11 nueves) → ZRS (12 nueves) → GRS/RA-GRS (16 nueves) → GZRS/RA-GZRS (16 nueves).",
        "Menciona RA-GRS / RA-GZRS si necesitas acceso de lectura en la región secundaria antes de un failover.",
      ],
      en: [
        "Summarize durability: LRS (11 nines) → ZRS (12 nines) → GRS/GZRS (16 nines).",
        "Mention RA-GRS/RA-GZRS for read access in the secondary region.",
      ],
    },
    practiceHref: "/resources/res-stprod01",
  },
  {
    id: "q-sto-2",
    category: "storage",
    difficulty: "mid",
    question: {
      es: "Si mueves blobs de auditoría al nivel «Archive», ¿qué limitación importante debes advertir antes en una entrevista?",
      en: "If you move compliance audit blobs to the «Archive» access tier, what critical limitation must you highlight?",
    },
    options: {
      es: [
        "Los datos en Archive están offline y requieren rehidratación (que puede tardar horas) antes de poder leerse, además de una retención mínima de 180 días.",
        "Los datos en Archive se eliminan automáticamente a los 30 días.",
        "Archive solo admite bloques menores a 1 MB.",
        "No se puede cambiar de Hot a Archive mediante Lifecycle Management.",
      ],
      en: [
        "Archive blobs are offline and require rehydration (taking up to several hours) before reads, plus a 180-day early deletion minimum.",
        "Archive blobs are automatically purged after 30 days.",
        "Archive only supports blobs smaller than 1 MB.",
        "You cannot transition from Hot to Archive using Lifecycle Management rules.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Archive es el tier más barato para almacenamiento, pero está offline. Para leer un blob debes rehidratarlo a Hot o Cool (prioridad Standard hasta ~15h o High <1h con mayor costo). Además tiene penalización si se borra o mueve antes de 180 días.",
      en: "Archive has the lowest storage cost, but blobs are offline. Reading requires rehydration to Hot/Cool (Standard ~15h or High priority <1h), and early deletion fees apply before 180 days (Cold = 90 days, Cool = 30 days).",
    },
    talkingPoints: {
      es: [
        "Compara los 4 tiers y sus días mínimos: Hot (0d), Cool (30d), Cold (90d), Archive (180d).",
        "Propón Azure Storage Lifecycle Management para automatizar transiciones.",
      ],
      en: [
        "Compare early deletion minimums: Hot (0d), Cool (30d), Cold (90d), Archive (180d).",
        "Propose Blob Lifecycle Management policies to automate tiering.",
      ],
    },
    practiceHref: "/create?type=Microsoft.Storage/storageAccounts",
  },
  {
    id: "q-sto-3",
    category: "storage",
    difficulty: "mid",
    question: {
      es: "¿Cuál es la diferencia entre Shared Key, SAS (Shared Access Signature) y Entra ID para autenticar acceso a Azure Blob Storage?",
      en: "How do Shared Keys, SAS tokens, and Microsoft Entra ID compare for authenticating access to Azure Blob Storage?",
    },
    options: {
      es: [
        "Entra ID es el método más seguro (RBAC + sin secretos); SAS otorga acceso acotado por tiempo/permisos/IP; Shared Key da control total y debe evitarse en apps.",
        "SAS da permisos de administrador de suscripción a todo el tenant.",
        "Shared Key caduca cada 15 minutos automáticamente.",
        "Entra ID no soporta acceso desde Azure Functions o VMs.",
      ],
      en: [
        "Entra ID (with Managed Identity + RBAC) is most secure; SAS grants time/permission/IP-scoped access; Shared Key grants full account control and should be disabled where possible.",
        "SAS grants subscription Owner permissions across the tenant.",
        "Shared Keys automatically expire every 15 minutes.",
        "Entra ID cannot be used from VMs or Azure Functions.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "La mejor práctica en Azure es autenticar con Microsoft Entra ID (usando Managed Identities) y roles RBAC como «Storage Blob Data Reader», e incluso desactivar «Allow storage account key access» si no es necesario.",
      en: "Best practice is Microsoft Entra ID authentication via Managed Identities and data-plane RBAC roles (e.g., Storage Blob Data Contributor), disabling Shared Key access when possible. User Delegation SAS is preferred over Service/Account SAS.",
    },
    talkingPoints: {
      es: [
        "Menciona los 3 tipos de SAS: Account SAS, Service SAS y User Delegation SAS (firmado con credenciales Entra ID, el más seguro).",
        "Menciona Stored Access Policies para poder revocar Service SAS sin rotar las keys.",
      ],
      en: [
        "Name the 3 SAS types: Account SAS, Service SAS, and User Delegation SAS (signed with Entra ID credentials).",
        "Mention Stored Access Policies to revoke SAS tokens cleanly.",
      ],
    },
    practiceHref: "/resources/res-stprod01",
  },

  // IDENTITY & RBAC
  {
    id: "q-id-1",
    category: "identity",
    difficulty: "junior",
    question: {
      es: "¿Cuál es la diferencia fundamental entre los roles de Microsoft Entra ID (ej. Global Administrator) y los roles de Azure RBAC (ej. Owner, Contributor)?",
      en: "What is the fundamental difference between Microsoft Entra ID roles (e.g., Global Administrator) and Azure RBAC roles (e.g., Owner, Contributor)?",
    },
    options: {
      es: [
        "Entra ID gestiona identidades, usuarios, grupos y dominios en el tenant; Azure RBAC controla el acceso a recursos de Azure en scopes (Management Group, Suscripción, RG, Recurso).",
        "Son idénticos: un Global Administrator siempre tiene rol Owner en todas las suscripciones sin hacer nada.",
        "Azure RBAC gestiona contraseñas de usuarios y MFA.",
        "Entra ID solo existe dentro de una máquina virtual Windows.",
      ],
      en: [
        "Entra ID roles govern directory objects (users, groups, app registrations); Azure RBAC controls access to Azure resources across scopes (Management Group, Subscription, RG, Resource).",
        "They are identical: Global Admin always has Owner on every subscription automatically.",
        "Azure RBAC manages user passwords and MFA.",
        "Entra ID only exists inside Windows VMs.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Entra ID es el plano de identidad del tenant; Azure RBAC es el plano de autorización de recursos Azure. Aunque el Global Admin tiene un interruptor temporal («Access management for Azure resources») para elevarse a User Access Administrator si hiciera falta, son sistemas separados.",
      en: "Entra ID governs tenant identity objects; Azure RBAC governs Azure Resource Manager (ARM) resources via scopes. Global Admins do not automatically own subscriptions unless they explicitly elevate to User Access Administrator.",
    },
    talkingPoints: {
      es: [
        "Cita los 4 scopes jerárquicos de Azure RBAC: Management Group → Subscription → Resource Group → Resource.",
        "Recuerda que los permisos se heredan hacia abajo y se suman (son aditivos); las Deny Assignments vienen de Azure Blueprints / Managed Apps.",
      ],
      en: [
        "List the 4 Azure RBAC scopes: Management Group → Subscription → Resource Group → Resource.",
        "Mention inheritance downward and additive permissions.",
      ],
    },
    practiceHref: "/users",
  },
  {
    id: "q-id-2",
    category: "identity",
    difficulty: "junior",
    question: {
      es: "¿Qué puede hacer un usuario con el rol RBAC «Contributor» frente a uno con el rol «Owner»?",
      en: "What can an Azure RBAC «Owner» do that a «Contributor» cannot?",
    },
    options: {
      es: [
        "Gestionar el acceso de otros usuarios (crear/eliminar asignaciones RBAC en IAM).",
        "Crear y eliminar máquinas virtuales.",
        "Modificar etiquetas en un grupo de recursos.",
        "Reiniciar una Web App.",
      ],
      en: [
        "Manage access for other principals (create/remove RBAC role assignments in IAM).",
        "Create and delete virtual machines.",
        "Update tags on a resource group.",
        "Restart a Web App.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Contributor puede crear y administrar todos los recursos dentro del scope, pero NO puede otorgar acceso a otros. Owner = Contributor + User Access Administrator.",
      en: "Contributor can manage all Azure resources in the scope but cannot assign roles to others. Owner has full resource rights plus access management (equivalent to Contributor + User Access Administrator).",
    },
    talkingPoints: {
      es: [
        "Fórmula rápida: Owner = Contributor + User Access Administrator.",
        "Explica cómo usar «User Access Administrator» cuando alguien solo debe gestionar permisos sin tocar infraestructura.",
      ],
      en: [
        "Quick formula: Owner = Contributor + User Access Administrator.",
        "Explain least privilege using User Access Administrator vs Owner.",
      ],
    },
    practiceHref: "/users",
  },
  {
    id: "q-id-3",
    category: "identity",
    difficulty: "mid",
    question: {
      es: "¿Por qué deberías usar una Managed Identity (Identidad Administrada) para que tu App Service lea secretos de Azure Key Vault?",
      en: "Why should you use a Managed Identity for an App Service to read secrets from Azure Key Vault?",
    },
    options: {
      es: [
        "Elimina por completo secretos y credenciales del código/configuración; Azure rota el token internamente con Entra ID.",
        "Permite saltarse las reglas de RBAC y firewall de Key Vault.",
        "Hace que Key Vault sea gratuito.",
        "Sustituye el certificado TLS del dominio personalizado.",
      ],
      en: [
        "It eliminates storing client secrets or credentials in code/config; Azure manages token issuance and rotation via Entra ID.",
        "It bypasses Key Vault RBAC and network firewalls.",
        "It makes Key Vault usage free of charge.",
        "It replaces custom domain TLS certificates.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Las Managed Identities (System-assigned o User-assigned) eliminan el problema del «secret zero»: la app obtiene tokens OAuth de Entra ID contra el endpoint local IMDS sin guardar client secrets en appsettings.",
      en: "Managed Identities (System-assigned or User-assigned) solve the «secret zero» problem: the app requests Entra ID tokens from the local identity endpoint without storing any client secret.",
    },
    talkingPoints: {
      es: [
        "Compara System-assigned (1:1 ligada al ciclo de vida del recurso) vs User-assigned (recurso independiente compartido entre varias apps/VMs).",
      ],
      en: [
        "Compare System-assigned (tied 1:1 to resource lifecycle) vs User-assigned (standalone identity shared across multiple resources).",
      ],
    },
    practiceHref: "/create?type=Microsoft.ManagedIdentity/userAssignedIdentities",
  },
  {
    id: "q-id-4",
    category: "identity",
    difficulty: "senior",
    question: {
      es: "Un usuario tiene «Contributor» a nivel de Suscripción y «Reader» a nivel de un Resource Group concreto. ¿Cuál es su permiso efectivo en ese Resource Group?",
      en: "A user is assigned «Contributor» at Subscription scope and «Reader» on a specific Resource Group. What is their effective access on that Resource Group?",
    },
    options: {
      es: [
        "Contributor, porque los permisos RBAC en Azure son aditivos y se heredan de scopes superiores.",
        "Reader, porque el scope más específico sobrescribe al superior.",
        "Ninguno, hay un conflicto que bloquea el acceso.",
        "Owner por combinación de ambos roles.",
      ],
      en: [
        "Contributor, because Azure RBAC role assignments are additive and inherited downward.",
        "Reader, because the narrower scope overrides the parent scope.",
        "No access, because conflicting roles deny each other.",
        "Owner by combining the two roles.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure RBAC es estrictamente aditivo (unión de permisos heredados + directos). Para restringir un scope hijo debes asignar permisos solo en los scopes donde correspondan o usar Deny Assignments / Resource Locks.",
      en: "Azure RBAC is purely additive (union of inherited and direct permissions). Narrower roles do not subtract inherited parent permissions; to restrict access, assign Contributor only at the lower scope.",
    },
    talkingPoints: {
      es: [
        "Aclara la diferencia entre Azure RBAC (permisos de identidad) y Resource Locks (ReadOnly / CanNotDelete para todos, incluido Owner).",
      ],
      en: [
        "Distinguish Azure RBAC from Resource Locks (CanNotDelete / ReadOnly, which block even Owners until removed).",
      ],
    },
    practiceHref: "/users",
  },

  // MONITORING
  {
    id: "q-mon-1",
    category: "monitoring",
    difficulty: "junior",
    question: {
      es: "En Azure Monitor, ¿qué diferencia hay entre Activity Log, Metrics y Log Analytics (Logs)?",
      en: "In Azure Monitor, how do Activity Log, Metrics, and Log Analytics (Logs) differ?",
    },
    options: {
      es: [
        "Activity Log registra eventos del plano de control (quién creó/borró qué); Metrics son series numéricas casi en tiempo real; Log Analytics almacena logs consultables con KQL.",
        "Activity Log guarda logs de consola de aplicaciones; Metrics guarda contraseñas.",
        "Todos usan exactamente la misma base de datos SQL sin KQL.",
        "Metrics retiene datos 365 días por defecto sin coste adicional.",
      ],
      en: [
        "Activity Log tracks control-plane operations (who created/deleted what); Metrics store lightweight time-series numbers; Log Analytics stores rich logs queried with KQL.",
        "Activity Log stores application stdout; Metrics stores secrets.",
        "All three store data in the same SQL table without KQL.",
        "Metrics are retained for 365 days by default for free.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Activity Log audita acciones ARM (retención 90 días gratis; envíalo a Log Analytics o Storage para mayor retención). Metrics permite alertas rápidas de CPU/latencia (93 días por defecto). Log Analytics permite queries avanzadas en Kusto Query Language (KQL).",
      en: "Activity Log audits ARM control-plane events (90-day default retention). Metrics are fast numerical time-series (93 days). Log Analytics enables deep telemetry correlation using Kusto Query Language (KQL).",
    },
    talkingPoints: {
      es: [
        "Menciona Diagnostic Settings para enviar Activity Logs y logs de recursos hacia Log Analytics, Storage Account o Event Hubs.",
        "Cita KQL (Kusto Query Language) como herramienta clave de troubleshooting.",
      ],
      en: [
        "Mention Diagnostic Settings to route platform logs to Log Analytics, Storage, or Event Hubs.",
        "Cite KQL (Kusto Query Language) for root-cause analysis.",
      ],
    },
    practiceHref: "/activity-log",
  },
  {
    id: "q-mon-2",
    category: "monitoring",
    difficulty: "mid",
    question: {
      es: "¿Qué componente de Azure Monitor define «a quién y cómo» se notifica o ejecuta una automatización cuando se dispara una regla de alerta?",
      en: "In Azure Monitor, which component defines «who and how» to notify or automate when an alert rule fires?",
    },
    options: {
      es: [
        "Action Group (Grupo de acciones)",
        "Network Security Group",
        "Diagnostic Setting",
        "Data Collection Rule (DCR)",
      ],
      en: [
        "Action Group",
        "Network Security Group",
        "Diagnostic Setting",
        "Data Collection Rule (DCR)",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Un Action Group agrupa notificaciones (Email, SMS, Push, Webhook, ITSM) y acciones automáticas (Azure Function, Logic App, Runbook) reutilizables entre múltiples alertas.",
      en: "An Action Group defines reusable notification channels (Email, SMS, Webhook, ITSM) and automated remediation actions (Functions, Logic Apps, Automation Runbooks).",
    },
    talkingPoints: {
      es: [
        "Diferencia Alert Rule (señal + condición + severidad Sev0–Sev4) vs Action Group (notificación/remediación).",
        "Menciona Alert Processing Rules para silenciar alertas durante ventanas de mantenimiento.",
      ],
      en: [
        "Separate Alert Rule (signal + condition + Sev0–Sev4) from Action Group (targets/actions).",
        "Mention Alert Processing Rules for planned maintenance suppression.",
      ],
    },
    practiceHref: "/monitor/alerts",
  },
  {
    id: "q-mon-3",
    category: "monitoring",
    difficulty: "mid",
    question: {
      es: "¿Para qué sirve Application Insights y cómo se relaciona con Log Analytics?",
      en: "What is Application Insights used for, and how does it relate to a Log Analytics workspace?",
    },
    options: {
      es: [
        "Es la herramienta APM de Azure Monitor para latencia, dependencias, excepciones y trazado distribuido; hoy usa un workspace de Log Analytics como almacenamiento backend.",
        "Es un firewall de capa 7 que bloquea ataques SQL Injection.",
        "Sirve únicamente para hacer copias de seguridad de VMs.",
        "Reemplaza a Microsoft Entra ID para autenticar usuarios.",
      ],
      en: [
        "It is Azure Monitor's APM tool for request latency, dependencies, exceptions, and distributed tracing; modern instances store data in a Log Analytics workspace.",
        "It is an L7 firewall blocking SQL injection.",
        "It is used solely for VM backups.",
        "It replaces Microsoft Entra ID for user sign-in.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Application Insights (workspace-based) recopila telemetría APM de aplicaciones (Live Metrics, Application Map, Failures) y almacena los datos en tablas de Log Analytics (`AppRequests`, `AppExceptions`, etc.).",
      en: "Workspace-based Application Insights provides APM telemetry (Live Metrics, Application Map, distributed tracing) backed by Log Analytics tables (`AppRequests`, `AppExceptions`).",
    },
    talkingPoints: {
      es: [
        "Menciona Sampling (muestreo) para controlar costos de ingesta en aplicaciones con mucho tráfico.",
      ],
      en: [
        "Mention telemetry sampling to control ingestion costs under high traffic.",
      ],
    },
    practiceHref: "/resources/res-appi",
  },

  // ARCHITECTURE & FINOPS
  {
    id: "q-arch-1",
    category: "architecture",
    difficulty: "junior",
    question: {
      es: "¿Qué herramienta de Azure te permite garantizar que ningún usuario pueda crear recursos sin la etiqueta «costCenter» o fuera de «westeurope»?",
      en: "Which Azure governance service enforces that no user can deploy resources without a «costCenter» tag or outside «westeurope»?",
    },
    options: {
      es: [
        "Azure Policy",
        "Azure Advisor",
        "Azure Service Health",
        "Azure Cost Management Budgets",
      ],
      en: [
        "Azure Policy",
        "Azure Advisor",
        "Azure Service Health",
        "Azure Cost Management Budgets",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Azure Policy evalúa propiedades de recursos contra reglas declarativas con efectos como `Deny`, `Audit`, `Append` o `Modify` (por ejemplo, Require a tag / Allowed locations).",
      en: "Azure Policy evaluates ARM properties against declarative rules using effects like `Deny`, `Audit`, `Append`, or `Modify` (e.g., Allowed locations, Require a tag).",
    },
    talkingPoints: {
      es: [
        "Distingue Azure RBAC («quién puede hacer qué») vs Azure Policy («qué está permitido configurar en los recursos»).",
        "Menciona Policy Initiatives (conjuntos de políticas para estándares como CIS o ISO 27001).",
      ],
      en: [
        "Contrast Azure RBAC («who can act») vs Azure Policy («what resource state is compliant»).",
        "Mention Policy Initiatives for compliance frameworks.",
      ],
    },
    practiceHref: "/resource-groups",
  },
  {
    id: "q-arch-2",
    category: "architecture",
    difficulty: "mid",
    question: {
      es: "Un propietario (Owner) intenta eliminar accidentalmente el grupo de recursos de producción, pero Azure bloquea la operación. ¿Qué mecanismo lo impide?",
      en: "Even a Subscription Owner is blocked from deleting a production Resource Group. Which Azure governance mechanism prevents this?",
    },
    options: {
      es: [
        "Un Resource Lock de tipo CanNotDelete (Delete Lock) o ReadOnly.",
        "Un presupuesto (Budget) al 100%.",
        "El rol Contributor en la suscripción.",
        "Una regla de alerta Sev1.",
      ],
      en: [
        "A Resource Lock (CanNotDelete or ReadOnly).",
        "A Budget reaching 100% threshold.",
        "The Contributor role on the subscription.",
        "A Sev1 alert rule.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Los Resource Locks (`CanNotDelete` o `ReadOnly`) protegen suscripciones, RGs o recursos contra borrado/modificación accidental incluso para usuarios Owner. Primero hay que eliminar el bloqueo (requiere permiso `Microsoft.Authorization/locks/delete`, propio de Owner o User Access Admin).",
      en: "Resource Locks (`CanNotDelete` or `ReadOnly`) override even Owner permissions until explicitly removed. Caution: `ReadOnly` locks on Storage Accounts can block key listing/writes!",
    },
    talkingPoints: {
      es: [
        "Buen detalle senior: un bloqueo `ReadOnly` puede romper acciones de plano de datos/operación (p. ej. listar keys de Storage o iniciar/parar VMs); usa `CanNotDelete` en producción.",
      ],
      en: [
        "Senior detail: `ReadOnly` locks can break operational POST actions (like listing Storage keys or starting VMs); prefer `CanNotDelete` in production.",
      ],
    },
    practiceHref: "/resource-groups/rg-web-prod",
  },
  {
    id: "q-arch-3",
    category: "architecture",
    difficulty: "mid",
    question: {
      es: "La factura mensual de Azure se ha disparado por máquinas virtuales sobredimensionadas y discos huérfanos. ¿Qué combinación de prácticas FinOps recomiendas?",
      en: "Your monthly Azure bill spiked due to oversized VMs and unattached disks. What combination of FinOps practices should you recommend?",
    },
    options: {
      es: [
        "Azure Advisor (right-sizing) + Azure Reservations / Savings Plans (1-3 años) + limpieza de discos huérfanos + presupuestos con alertas.",
        "Cambiar todas las suscripciones a Free Tier.",
        "Eliminar todas las etiquetas para ahorrar almacenamiento.",
        "Desactivar Log Analytics y Key Vault.",
      ],
      en: [
        "Azure Advisor right-sizing + Reservations / Savings Plans (1-3 yr) + cleanup of unattached disks + Budgets with alert thresholds.",
        "Switch all production subscriptions to Free Tier.",
        "Delete all resource tags to save metadata storage.",
        "Disable Log Analytics and Key Vault.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "FinOps en Azure combina visibilidad (Tags + Cost Analysis + Budgets), optimización de uso (Azure Advisor right-sizing, auto-shutdown, borrar discos/IPs sin usar) y optimización de tarifa (Reserved Instances, Azure Savings Plan, Azure Hybrid Benefit).",
      en: "Azure FinOps combines visibility (Tags + Budgets), usage optimization (Advisor right-sizing, auto-shutdown, orphaned disk/PIP cleanup), and rate optimization (Reservations, Savings Plans, Azure Hybrid Benefit).",
    },
    talkingPoints: {
      es: [
        "Recuerda que un Budget por sí solo NO detiene recursos: envía notificaciones o dispara Action Groups (p. ej. apagar VMs de dev vía Automation/Function).",
      ],
      en: [
        "Key interview catch: Azure Budgets do NOT automatically stop spending — they trigger alerts or Action Groups to run automation.",
      ],
    },
    practiceHref: "/cost/budgets",
  },
  {
    id: "q-arch-4",
    category: "architecture",
    difficulty: "senior",
    question: {
      es: "En diseño de Disaster Recovery (DR), ¿qué significan RPO y RTO y qué servicio de Azure replica VMs entre regiones para DR?",
      en: "In Disaster Recovery design, what do RPO and RTO mean, and which native Azure service orchestrates cross-region VM failover?",
    },
    options: {
      es: [
        "RPO = pérdida máxima de datos tolerable (tiempo); RTO = tiempo máximo para restaurar el servicio; servicio: Azure Site Recovery.",
        "RPO = precio por hora; RTO = tiempo de compilación; servicio: Azure Migrate.",
        "RPO y RTO significan exactamente lo mismo; servicio: Azure Bastion.",
        "RPO = latencia de red; RTO = número de subredes; servicio: Azure DNS.",
      ],
      en: [
        "RPO = max tolerable data loss window; RTO = max tolerable downtime to restore service; service: Azure Site Recovery.",
        "RPO = hourly rate; RTO = build time; service: Azure Migrate.",
        "RPO and RTO are synonyms; service: Azure Bastion.",
        "RPO = network latency; RTO = subnet count; service: Azure DNS.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "RPO (Recovery Point Objective) mide cuántos datos puedes permitirte perder en tiempo; RTO (Recovery Time Objective) mide cuánto tiempo puede estar caído el negocio. Azure Site Recovery (ASR) automatiza replicación continua y failover/failback entre regiones.",
      en: "RPO measures maximum acceptable data loss in time; RTO measures maximum acceptable downtime. Azure Site Recovery (ASR) orchestrates continuous replication and failover drills between Azure regions.",
    },
    talkingPoints: {
      es: [
        "Compara estrategias de DR según presupuesto: Backup & Restore (RPO/RTO alto, barato) vs Pilot Light vs Warm Standby vs Active-Active Multi-Region (RPO/RTO ~0, costoso).",
      ],
      en: [
        "Compare DR patterns: Backup & Restore vs Pilot Light vs Warm Standby vs Multi-Region Active-Active.",
      ],
    },
    practiceHref: "/all-services",
  },
  {
    id: "q-arch-5",
    category: "architecture",
    difficulty: "senior",
    question: {
      es: "¿Cuáles son los 5 pilares del Microsoft Azure Well-Architected Framework?",
      en: "What are the 5 pillars of the Microsoft Azure Well-Architected Framework?",
    },
    options: {
      es: [
        "Reliability, Security, Cost Optimization, Operational Excellence, Performance Efficiency",
        "Compute, Storage, Networking, Identity, Billing",
        "DevOps, Agile, Scrum, Kanban, FinOps",
        "Availability, Confidentiality, Integrity, Scalability, Elasticity",
      ],
      en: [
        "Reliability, Security, Cost Optimization, Operational Excellence, Performance Efficiency",
        "Compute, Storage, Networking, Identity, Billing",
        "DevOps, Agile, Scrum, Kanban, FinOps",
        "Availability, Confidentiality, Integrity, Scalability, Elasticity",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Los 5 pilares de WAF son: Fiabilidad (Reliability), Seguridad (Security), Optimización de costos (Cost Optimization), Excelencia operativa (Operational Excellence) y Eficiencia del rendimiento (Performance Efficiency).",
      en: "The 5 Well-Architected Framework pillars are Reliability, Security, Cost Optimization, Operational Excellence, and Performance Efficiency.",
    },
    talkingPoints: {
      es: [
        "En entrevistas de arquitectura, estructura tus respuestas usando estos 5 pilares: muestra criterio senior inmediatamente.",
      ],
      en: [
        "Structuring system design answers around these 5 pillars immediately signals senior cloud architecture thinking.",
      ],
    },
    practiceHref: "/",
  },
  {
    id: "q-cli-1",
    category: "compute",
    difficulty: "mid",
    question: {
      es: "¿Qué comando de Azure CLI crea un grupo de recursos llamado «rg-prod» en «westeurope» y qué pasa si mueves recursos entre RGs?",
      en: "Which Azure CLI command creates a resource group named «rg-prod» in «westeurope», and what happens to resources if you delete a Resource Group?",
    },
    options: {
      es: [
        "`az group create -n rg-prod -l westeurope`; borrar un Resource Group elimina todos los recursos que contiene.",
        "`az rg new --name rg-prod`; los recursos se mueven al RG Default.",
        "`az group init rg-prod`; los recursos quedan huérfanos sin RG.",
        "`az resource-group add`; requiere reiniciar la suscripción.",
      ],
      en: [
        "`az group create -n rg-prod -l westeurope`; deleting a Resource Group permanently deletes every resource inside it.",
        "`az rg new --name rg-prod`; resources fall back to a Default RG.",
        "`az group init rg-prod`; resources remain orphaned without an RG.",
        "`az resource-group add`; requires restarting the subscription.",
      ],
    },
    correctIndex: 0,
    explanation: {
      es: "Todo recurso debe vivir exactamente en un Resource Group (unidad de ciclo de vida). Un Resource Group tiene región propia (para sus metadatos), pero puede contener recursos desplegados en otras regiones.",
      en: "Every ARM resource must belong to exactly one Resource Group (lifecycle boundary). Deleting the RG deletes all resources inside it. Note also that an RG's location stores deployment metadata and doesn't restrict where child resources reside.",
    },
    talkingPoints: {
      es: [
        "Pregunta trampa clásica: ¿Pueden convivir recursos de «eastus» dentro de un RG creado en «westeurope»? Sí.",
      ],
      en: [
        "Classic trap question: Can an «eastus» VM live inside a «westeurope» Resource Group? Yes — RG location only stores RG metadata.",
      ],
    },
    practiceHref: "/resource-groups",
  },
  {
    id: "q-gov-1",
    category: "architecture",
    difficulty: "mid",
    question: { es: "¿Cuál es la diferencia principal entre Azure RBAC y Azure Policy?", en: "What is the main difference between Azure RBAC and Azure Policy?" },
    options: {
      es: ["RBAC controla QUIÉN puede hacer acciones; Policy controla QUÉ configuraciones son válidas, sin importar quién las haga.", "Policy sustituye a RBAC en las suscripciones Enterprise.", "RBAC solo aplica a Entra ID y Policy solo a recursos de red.", "Son equivalentes; Policy es la versión nueva de RBAC."],
      en: ["RBAC controls WHO can perform actions; Policy controls WHAT configurations are valid regardless of who makes them.", "Policy replaces RBAC in Enterprise subscriptions.", "RBAC only applies to Entra ID and Policy only to network resources.", "They are equivalent; Policy is the newer version of RBAC."],
    },
    correctIndex: 0,
    explanation: { es: "RBAC autoriza acciones a identidades (un Owner puede crear una VM). Policy evalúa las propiedades del recurso: aunque seas Owner, una directiva Deny de «Ubicaciones permitidas» rechazará la VM en eastus con RequestDisallowedByPolicy.", en: "RBAC authorizes identities to perform actions (an Owner can create a VM). Policy evaluates resource properties: even an Owner gets RequestDisallowedByPolicy when an «Allowed locations» Deny policy blocks eastus." },
    talkingPoints: {
      es: ["Pon un ejemplo: Owner + directiva Deny = solicitud rechazada.", "Menciona efectos: Deny, Audit, Modify, DeployIfNotExists, Append.", "Habla de herencia: grupo de administración → suscripción → grupo de recursos."],
      en: ["Give an example: Owner + Deny policy = request rejected.", "Mention effects: Deny, Audit, Modify, DeployIfNotExists, Append.", "Talk about inheritance: management group → subscription → resource group."],
    },
  },
  {
    id: "q-gov-2",
    category: "architecture",
    difficulty: "junior",
    question: { es: "Aplicas un bloqueo «ReadOnly» a un grupo de recursos con una VM. ¿Qué ocurre al intentar detener la VM?", en: "You apply a «ReadOnly» lock on a resource group containing a VM. What happens when you try to stop the VM?" },
    options: {
      es: ["La operación falla: ReadOnly bloquea cualquier operación de escritura/acción, incluido start/stop.", "Funciona, porque ReadOnly solo impide eliminar.", "Funciona solo si eres Owner.", "La VM se desasigna pero no se puede volver a iniciar."],
      en: ["It fails: ReadOnly blocks any write/action operation, including start/stop.", "It works, because ReadOnly only prevents deletion.", "It works only if you are Owner.", "The VM deallocates but cannot be started again."],
    },
    correctIndex: 0,
    explanation: { es: "ReadOnly impide cualquier operación de escritura (PUT/PATCH/DELETE y acciones POST como start/stop/restart), incluso para Owner. CanNotDelete solo impide eliminar. Los bloqueos se heredan y se quitan con permisos Microsoft.Authorization/locks/*.", en: "ReadOnly blocks every write operation (PUT/PATCH/DELETE and POST actions such as start/stop/restart), even for Owners. CanNotDelete only blocks deletion. Locks are inherited and removed with Microsoft.Authorization/locks/* permissions." },
    talkingPoints: {
      es: ["Diferencia CanNotDelete vs ReadOnly.", "Los bloqueos aplican a todos, incluso Owner.", "ReadOnly en una cuenta de almacenamiento puede impedir listar claves (es una operación POST)."],
      en: ["Contrast CanNotDelete vs ReadOnly.", "Locks apply to everyone, even Owners.", "ReadOnly on a storage account can block listing keys (it is a POST operation)."],
    },
  },
  {
    id: "q-gov-3",
    category: "architecture",
    difficulty: "senior",
    question: { es: "Despliegas una plantilla ARM en modo «Complete» sobre un grupo con 5 recursos; la plantilla define 2. ¿Qué pasa con los otros 3?", en: "You deploy an ARM template in «Complete» mode to a group with 5 resources; the template defines 2. What happens to the other 3?" },
    options: {
      es: ["Se eliminan (salvo que un bloqueo lo impida), por eso conviene ejecutar What-If antes.", "Se mantienen intactos, igual que en modo Incremental.", "Se mueven a un grupo de recursos «orphaned».", "La implementación falla automáticamente."],
      en: ["They are deleted (unless a lock prevents it), which is why you should run What-If first.", "They stay untouched, same as Incremental mode.", "They are moved to an «orphaned» resource group.", "The deployment fails automatically."],
    },
    correctIndex: 0,
    explanation: { es: "En modo Complete, ARM hace que el grupo coincida exactamente con la plantilla y elimina lo que no aparece. Incremental (por defecto) solo crea/actualiza. What-If muestra Create/Modify/Delete/NoChange antes de aplicar.", en: "Complete mode makes the resource group match the template exactly and deletes anything not declared. Incremental (default) only creates/updates. What-If previews Create/Modify/Delete/NoChange before applying." },
    talkingPoints: {
      es: ["Menciona What-If (az deployment group what-if).", "Un bloqueo CanNotDelete hace fallar el borrado en modo Complete.", "Bicep compila a ARM JSON; la idempotencia es clave en IaC."],
      en: ["Mention What-If (az deployment group what-if).", "A CanNotDelete lock makes Complete-mode deletion fail.", "Bicep compiles to ARM JSON; idempotency is key in IaC."],
    },
  },
  {
    id: "q-net-nsg-prio",
    category: "networking",
    difficulty: "mid",
    question: { es: "Un NSG tiene: prioridad 300 Allow 3389 desde Any y prioridad 400 Deny 3389 desde Internet. ¿Se permite RDP desde Internet?", en: "An NSG has: priority 300 Allow 3389 from Any and priority 400 Deny 3389 from Internet. Is RDP from the Internet allowed?" },
    options: {
      es: ["Sí: se evalúa primero el número de prioridad más bajo (300) y deja de evaluar.", "No: Deny siempre gana sobre Allow.", "No: la regla más específica (Internet) gana.", "Depende de las reglas predeterminadas 65000+."],
      en: ["Yes: the lowest priority number (300) is evaluated first and processing stops.", "No: Deny always wins over Allow.", "No: the most specific rule (Internet) wins.", "It depends on the default 65000+ rules."],
    },
    correctIndex: 0,
    explanation: { es: "Las reglas NSG se procesan por prioridad ascendente (100-4096) y la primera coincidencia decide. Para bloquear RDP hay que poner la Deny con prioridad menor (p. ej. 200) o eliminar la Allow. Usa «Comprobación de flujo de IP» de Network Watcher para validarlo.", en: "NSG rules are processed in ascending priority (100-4096) and the first match decides. To block RDP put the Deny at a lower number (e.g. 200) or delete the Allow. Use Network Watcher «IP flow verify» to validate." },
    talkingPoints: {
      es: ["Reglas predeterminadas: AllowVnetInBound 65000, AllowAzureLoadBalancerInBound 65001, DenyAllInBound 65500.", "NSG a nivel de subred y NIC: ambos deben permitir.", "Mejor práctica: Bastion o JIT en lugar de abrir 3389/22."],
      en: ["Default rules: AllowVnetInBound 65000, AllowAzureLoadBalancerInBound 65001, DenyAllInBound 65500.", "Subnet- and NIC-level NSGs: both must allow.", "Best practice: Bastion or JIT instead of opening 3389/22."],
    },
  },
  {
    id: "q-net-peering",
    category: "networking",
    difficulty: "mid",
    question: { es: "¿Por qué falla un emparejamiento entre vnet-a (10.0.0.0/16) y vnet-b (10.0.128.0/17)?", en: "Why does peering between vnet-a (10.0.0.0/16) and vnet-b (10.0.128.0/17) fail?" },
    options: {
      es: ["Porque los espacios de direcciones se superponen; el peering exige rangos no solapados.", "Porque /17 no es un tamaño válido de VNet.", "Porque ambas deben estar en la misma suscripción.", "Porque falta una VPN Gateway."],
      en: ["Because the address spaces overlap; peering requires non-overlapping ranges.", "Because /17 is not a valid VNet size.", "Because both must be in the same subscription.", "Because a VPN Gateway is missing."],
    },
    correctIndex: 0,
    explanation: { es: "10.0.128.0/17 está contenido en 10.0.0.0/16. El peering (regional o global) requiere espacios de direcciones sin solapamiento. Además no es transitivo: en hub-and-spoke se necesita un NVA/Azure Firewall o Virtual WAN para spoke-to-spoke.", en: "10.0.128.0/17 is contained in 10.0.0.0/16. Peering (regional or global) requires non-overlapping address spaces. It is also non-transitive: hub-and-spoke needs an NVA/Azure Firewall or Virtual WAN for spoke-to-spoke." },
    talkingPoints: {
      es: ["Peering no es transitivo.", "Gateway transit: allowGatewayTransit en el hub y useRemoteGateways en la spoke.", "Planifica IPAM antes de desplegar."],
      en: ["Peering is not transitive.", "Gateway transit: allowGatewayTransit in the hub and useRemoteGateways in the spoke.", "Plan IPAM before deploying."],
    },
  },
  {
    id: "q-arch-advisor",
    category: "architecture",
    difficulty: "junior",
    question: { es: "¿Qué servicio te da recomendaciones de costo, seguridad, confiabilidad, rendimiento y excelencia operativa basadas en tu uso real?", en: "Which service gives cost, security, reliability, performance and operational excellence recommendations based on your actual usage?" },
    options: {
      es: ["Azure Advisor", "Azure Policy", "Azure Monitor Workbooks", "Microsoft Entra ID Protection"],
      en: ["Azure Advisor", "Azure Policy", "Azure Monitor Workbooks", "Microsoft Entra ID Protection"],
    },
    correctIndex: 0,
    explanation: { es: "Azure Advisor analiza la configuración y telemetría y ofrece recomendaciones en los 5 pilares del Well-Architected Framework, con puntuación de Advisor y ahorro estimado. Defender for Cloud se centra en seguridad (Secure Score).", en: "Azure Advisor analyzes configuration and telemetry and recommends across the 5 Well-Architected pillars, with an Advisor score and estimated savings. Defender for Cloud focuses on security (Secure Score)." },
    talkingPoints: {
      es: ["Pilares WAF: Costo, Seguridad, Confiabilidad, Excelencia operativa, Rendimiento.", "Reservas y Savings Plans aparecen como recomendaciones de costo.", "Se pueden crear alertas de Advisor."],
      en: ["WAF pillars: Cost, Security, Reliability, Operational Excellence, Performance.", "Reservations and Savings Plans show up as cost recommendations.", "You can create Advisor alerts."],
    },
  },
];

export const INTERVIEW_SCENARIOS = [
  {
    id: "sc-502",
    category: "networking",
    difficulty: "mid",
    title: {
      es: "Troubleshooting: Error 502 Bad Gateway en Application Gateway → App Service",
      en: "Troubleshooting: 502 Bad Gateway on Application Gateway → App Service",
    },
    prompt: {
      es: "Tu equipo ha colocado un Application Gateway (WAF v2) delante de una Web App en App Service, pero los usuarios reciben 502 Bad Gateway intermitente o constante. ¿Cómo lo diagnosticas paso a paso en una entrevista?",
      en: "Your team placed an Application Gateway (WAF v2) in front of an Azure App Service Web App, and users get 502 Bad Gateway errors. How do you troubleshoot this step by step?",
    },
    checklist: {
      es: [
        "1. Verificar Backend Health en Application Gateway: comprobar si la sonda (Health Probe) devuelve 200 o falla por timeout/status code.",
        "2. Revisar discrepancia de Host Header / SNI: App Service es multi-tenant y requiere el host correcto («Override with new host name» o Custom Domain configurado).",
        "3. Comprobar TLS/Certificado raíz si es End-to-End SSL (en App Service con certificado público el backend HTTP settings debe confiar en CA conocida).",
        "4. Revisar NSGs en la subred del App Gateway: no bloquear puertos efímeros ni el rango de infraestructura 65200-65535 requerido por App Gateway v2.",
        "5. Verificar Access Restrictions en App Service para asegurar que el tráfico del App Gateway (o su subnet/IP) está permitido.",
      ],
      en: [
        "1. Check Backend Health in Application Gateway to see the exact probe failure reason.",
        "2. Check Host Header / SNI mismatch: App Service is multi-tenant, so Backend HTTP Settings needs host header override or matching custom domain.",
        "3. Verify End-to-End TLS root certificate trust or trusted well-known CA setting.",
        "4. Inspect NSGs on the App Gateway subnet (must allow ports 65200-65535 from GatewayManager).",
        "5. Check App Service Networking → Access Restrictions to ensure App Gateway traffic isn't blocked.",
      ],
    },
    practiceHref: "/resources/res-app-web",
  },
  {
    id: "sc-hub-spoke",
    category: "architecture",
    difficulty: "senior",
    title: {
      es: "Diseño de Arquitectura: Hub-and-Spoke Corporativo Seguro",
      en: "Architecture Design: Secure Enterprise Hub-and-Spoke Landing Zone",
    },
    prompt: {
      es: "Diseña la arquitectura de red e identidad para una empresa con cargas Prod, Dev y conexión a On-Premises cumpliendo Zero Trust y aislamiento de costos.",
      en: "Design a multi-environment Azure network and identity architecture for Prod, Dev, and On-Premises connectivity following Zero Trust and cost isolation.",
    },
    checklist: {
      es: [
        "1. Gobernanza: Management Groups separados (Platform / Connectivity / Landing Zones Prod & Non-Prod) con Azure Policy heredadas.",
        "2. Suscripciones: Suscripciones dedicadas por entorno (Connectivity, Production, Development) para aislar límites, RBAC y presupuestos.",
        "3. Red Hub (Connectivity): Azure Firewall / NVA, VPN o ExpressRoute Gateway, Azure Bastion y Private DNS Resolver en la VNet Hub.",
        "4. Spokes sin IP pública: Peering Hub ↔ Spoke (Allow Gateway Transit) + UDR `0.0.0.0/0 → Firewall` para inspección centralizada.",
        "5. PaaS Privado: Azure SQL, Storage y Key Vault expuestos solo mediante Private Endpoints (Private Link) + Managed Identities.",
      ],
      en: [
        "1. Governance: Management Groups hierarchy (Platform / Connectivity / Prod & Non-Prod Landing Zones) with inherited Azure Policies.",
        "2. Subscriptions as isolation boundaries for RBAC, quotas, and Cost Management budgets.",
        "3. Connectivity Hub VNet: Azure Firewall, VPN/ExpressRoute Gateway, Azure Bastion, and Private DNS Zones.",
        "4. Zero-public-IP Spokes: Hub-Spoke peering with Gateway Transit + UDR `0.0.0.0/0 → Azure Firewall`.",
        "5. Private PaaS: Private Endpoints for SQL, Storage, and Key Vault + Managed Identities instead of connection strings.",
      ],
    },
    practiceHref: "/subscriptions",
  },
  {
    id: "sc-keyvault-incident",
    category: "identity",
    difficulty: "mid",
    title: {
      es: "Incidente de Seguridad: Alguien borró un Key Vault de producción",
      en: "Security Incident: Accidental Deletion of Production Key Vault",
    },
    prompt: {
      es: "Un script de limpieza eliminó un Azure Key Vault crítico. ¿Cómo lo recuperas y qué controles implantarías para que no vuelva a ocurrir?",
      en: "A cleanup script deleted a critical Azure Key Vault. How do you recover it, and what safeguards prevent permanent loss?",
    },
    checklist: {
      es: [
        "1. Recuperación inmediata: gracias a Soft Delete (activado por defecto, retención 7-90 días), restaurar el Key Vault con `az keyvault recover -n <name>` mientras no haya sido purgado.",
        "2. Habilitar Purge Protection: impide la purga permanente incluso por administradores durante el periodo de retención.",
        "3. Resource Lock (`CanNotDelete`): añadir bloqueo al Key Vault y su Resource Group.",
        "4. Migrar de Access Policies a Azure RBAC + revisar Activity Log para auditar qué principal ejecutó el borrado.",
      ],
      en: [
        "1. Immediate recovery: with Soft Delete (enabled by default, 7–90 days), recover via `az keyvault recover -n <name>`.",
        "2. Enable Purge Protection to prevent permanent purge during retention even by privileged admins.",
        "3. Apply a `CanNotDelete` Resource Lock to the Key Vault and its Resource Group.",
        "4. Prefer Azure RBAC over legacy Access Policies and audit the deletion principal in Activity Log.",
      ],
    },
    practiceHref: "/resources/res-kv-prod",
  },
  {
    id: "sc-vm-cost-perf",
    category: "compute",
    difficulty: "junior",
    title: {
      es: "Diagnóstico de VM: CPU al 98% y presupuesto excedido",
      en: "VM Triage: 98% CPU Spike & Monthly Budget Overrun",
    },
    prompt: {
      es: "Una aplicación en una VM tiene picos de CPU del 98% en horario laboral, pero el equipo de Finanzas alerta que el presupuesto mensual está casi agotado. ¿Qué opciones evalúas?",
      en: "A VM-hosted app hits 98% CPU during business hours, yet Finance warns the monthly budget is nearly exhausted. What options do you propose?",
    },
    checklist: {
      es: [
        "1. Diagnóstico primero: revisar métricas en Azure Monitor (CPU, Memory, Disk IOPS) para ver si es un proceso fugado o cuello de botella real.",
        "2. Optimizar entorno Dev/Sandbox: apagar/desasignar VMs no usadas (`vm-linux-01` / B-series) y crear presupuestos de alerta.",
        "3. Evaluar migración a PaaS (App Service con autoscale) o VM Scale Sets para escalar horizontalmente solo en horas punta y reducir instancias por la noche.",
        "4. Para cargas estables 24/7, aplicar Azure Reservations o Savings Plans (hasta ~40-72% de ahorro frente a Pay-As-You-Go).",
      ],
      en: [
        "1. Diagnose first: inspect Azure Monitor metrics (CPU, Memory, Disk) to distinguish runaway processes from real demand.",
        "2. Cut non-prod waste: deallocate idle dev/test VMs and set budget alerts.",
        "3. Consider App Service or VMSS with autoscaling so capacity scales out during business hours and scales in at night.",
        "4. Apply Reserved Instances or Azure Savings Plans for predictable baseline compute.",
      ],
    },
    practiceHref: "/resources/res-vm-win01",
  },
];
