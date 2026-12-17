// Azure Advisor + Microsoft Defender for Cloud (simulados).
// Las recomendaciones se calculan en vivo a partir del estado real de la base de datos.

import { isInternetSource, portMatches } from "./network.js";
import { monthlyCost } from "./catalog.js";

const T = {
  "Microsoft.Compute/virtualMachines": "vm",
  "Microsoft.Storage/storageAccounts": "storage",
  "Microsoft.Web/sites": "webapp",
  "Microsoft.Web/sites/functionapp": "functionapp",
  "Microsoft.Web/serverFarms": "plan",
  "Microsoft.Sql/servers": "sql",
  "Microsoft.Network/networkSecurityGroups": "nsg",
  "Microsoft.Network/publicIPAddresses": "pip",
  "Microsoft.KeyVault/vaults": "keyvault",
  "Microsoft.ContainerRegistry/registries": "acr",
  "Microsoft.OperationalInsights/workspaces": "loganalytics",
  "Microsoft.ContainerService/managedClusters": "aks",
  "Microsoft.Compute/disks": "disk",
  "Microsoft.DocumentDB/databaseAccounts": "cosmos",
  "Microsoft.Cache/redis": "redis",
  "Microsoft.Network/applicationGateways": "appgw",
  "Microsoft.DBforPostgreSQL/flexibleServers": "postgres",
  "Microsoft.Network/virtualNetworks": "vnet",
};

// Cada regla: { id, category, impact, control (Defender), applies(type), check(r, ctx) → true si hay problema, fix? }
const RULES = [
  // ---------------- COSTO ----------------
  {
    id: "vm-stopped-not-deallocated",
    category: "Cost",
    impact: "High",
    types: ["vm"],
    check: (r) => r.status === "Stopped",
    title: { es: "Desasigna o elimina las VM detenidas", en: "Deallocate or delete stopped VMs" },
    desc: {
      es: "La VM está detenida pero el cómputo puede seguir facturándose si no está desasignada. Usa «Detener (desasignar)» o un apagado automático.",
      en: "The VM is stopped but compute may still be billed if it is not deallocated. Use «Stop (deallocate)» or auto-shutdown.",
    },
    savings: (r) => r.cost,
  },
  {
    id: "unattached-disk",
    category: "Cost",
    impact: "Medium",
    types: ["disk"],
    check: (r) => !String(r.properties.attachedTo || "").trim(),
    title: { es: "Elimina los discos administrados no conectados", en: "Delete unattached managed disks" },
    desc: { es: "El disco no está asociado a ninguna VM y genera costo de almacenamiento.", en: "The disk is not attached to any VM and still incurs storage cost." },
    savings: (r) => r.cost,
  },
  {
    id: "orphan-public-ip",
    category: "Cost",
    impact: "Low",
    types: ["pip"],
    check: (r, ctx) => !ctx.vmNames.has(String(r.properties.dnsLabel || r.name.replace(/^pip-/, "")).toLowerCase()),
    title: { es: "Elimina las IP públicas no asociadas", en: "Delete unassociated public IP addresses" },
    desc: { es: "Las IP públicas estáticas se facturan aunque no estén asociadas a un recurso.", en: "Static public IPs are billed even when not associated with a resource." },
    savings: (r) => r.cost,
  },
  {
    id: "dev-oversized",
    category: "Cost",
    impact: "Medium",
    types: ["vm", "vmss", "plan", "sql"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "dev" && r.cost >= 140,
    title: { es: "Ajusta el tamaño de recursos de desarrollo sobredimensionados", en: "Right-size oversized dev/test resources" },
    desc: { es: "Recurso etiquetado como dev con SKU de alto costo. Considera B-series, Dev/Test pricing o apagado programado.", en: "Resource tagged dev with an expensive SKU. Consider B-series, Dev/Test pricing or scheduled shutdown." },
    savings: (r) => Math.round(r.cost * 0.5),
  },
  {
    id: "reserved-instances",
    category: "Cost",
    impact: "High",
    types: ["vm", "sql", "cosmos"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && r.status !== "Stopped" && r.cost >= 60,
    title: { es: "Compra instancias reservadas o un Savings Plan", en: "Buy reserved instances or a Savings Plan" },
    desc: { es: "Carga de producción estable: una reserva de 3 años puede ahorrar hasta un 60-72 %.", en: "Steady production workload: a 3-year reservation can save up to 60-72%." },
    savings: (r) => Math.round(r.cost * 0.4),
  },
  // ---------------- SEGURIDAD ----------------
  {
    id: "vm-public-ip",
    category: "Security",
    impact: "High",
    control: "secure-management-ports",
    types: ["vm"],
    check: (r) => !!r.properties.publicIp,
    title: { es: "Las VM no deben exponerse con IP pública", en: "VMs should not be exposed with a public IP" },
    desc: { es: "Usa Azure Bastion o Just-In-Time (JIT) VM access para RDP/SSH.", en: "Use Azure Bastion or Just-In-Time (JIT) VM access for RDP/SSH." },
    fix: { properties: { publicIp: false } },
  },
  {
    id: "nsg-mgmt-open",
    category: "Security",
    impact: "High",
    control: "secure-management-ports",
    types: ["nsg"],
    check: (r) =>
      (r.properties.securityRules || []).some(
        (rule) => rule.direction !== "Outbound" && rule.access === "Allow" && isInternetSource(rule.source) && (portMatches(rule.port, 22) || portMatches(rule.port, 3389))
      ) || /(^|,)\s*(22|3389)\s*(,|$)/.test(String(r.properties.inboundPorts || "")),
    title: { es: "Cierra los puertos de administración abiertos a Internet", en: "Close management ports open to the Internet" },
    desc: { es: "Hay reglas que permiten 22/3389 desde Internet. Restringe el origen o usa Bastion.", en: "Rules allow 22/3389 from the Internet. Restrict the source or use Bastion." },
  },
  {
    id: "kv-purge",
    category: "Security",
    impact: "Medium",
    control: "data-protection",
    types: ["keyvault"],
    check: (r) => !r.properties.purgeProtection,
    title: { es: "Habilita la protección de purga en Key Vault", en: "Enable purge protection on Key Vault" },
    desc: { es: "Sin protección de purga un secreto eliminado puede perderse para siempre.", en: "Without purge protection a deleted secret can be lost forever." },
    fix: { properties: { purgeProtection: true } },
  },
  {
    id: "kv-secret-expiry",
    category: "Security",
    impact: "Low",
    control: "data-protection",
    types: ["keyvault"],
    check: (r) => (r.properties.secrets || []).some((s) => !s.expires),
    title: { es: "Los secretos de Key Vault deben tener fecha de expiración", en: "Key Vault secrets should have an expiration date" },
    desc: { es: "Define expiración y rotación para limitar el impacto de una filtración.", en: "Set expiration and rotation to limit the impact of a leak." },
  },
  {
    id: "webapp-https",
    category: "Security",
    impact: "High",
    control: "encrypt-in-transit",
    types: ["webapp", "functionapp"],
    check: (r) => !r.properties.httpsOnly,
    title: { es: "App Service solo debe ser accesible por HTTPS", en: "App Service should only be accessible over HTTPS" },
    desc: { es: "Activa «Solo HTTPS» para redirigir HTTP a HTTPS.", en: "Enable «HTTPS Only» to redirect HTTP to HTTPS." },
    fix: { properties: { httpsOnly: true } },
  },
  {
    id: "webapp-plain-secrets",
    category: "Security",
    impact: "Medium",
    control: "data-protection",
    types: ["webapp", "functionapp"],
    check: (r) => (r.properties.appSettings || []).some((s) => /password|secret|key|connectionstring/i.test(s.name) && !s.keyVaultRef),
    title: { es: "Usa referencias a Key Vault en la configuración de la app", en: "Use Key Vault references in app settings" },
    desc: { es: "Hay ajustes con credenciales en texto plano. Usa @Microsoft.KeyVault(...) e identidad administrada.", en: "Some settings hold plaintext credentials. Use @Microsoft.KeyVault(...) with a managed identity." },
  },
  {
    id: "acr-admin",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["acr"],
    check: (r) => !!r.properties.adminUser,
    title: { es: "Deshabilita el usuario administrador de ACR", en: "Disable the ACR admin user" },
    desc: { es: "Usa identidades administradas o tokens con ámbito en lugar de la cuenta admin compartida.", en: "Use managed identities or scoped tokens instead of the shared admin account." },
    fix: { properties: { adminUser: false } },
  },
  {
    id: "storage-public-containers",
    category: "Security",
    impact: "High",
    control: "data-protection",
    types: ["storage"],
    check: (r) => (r.properties.containers || []).some((x) => x.publicAccess && x.publicAccess !== "Private"),
    title: { es: "Deshabilita el acceso público anónimo a blobs", en: "Disallow anonymous public blob access" },
    desc: { es: "Hay contenedores accesibles sin autenticación. Usa SAS, Entra ID o Private Endpoint.", en: "Some containers are accessible without authentication. Use SAS, Entra ID or Private Endpoint." },
  },
  {
    id: "sql-open-firewall",
    category: "Security",
    impact: "High",
    control: "restrict-network",
    types: ["sql", "postgres"],
    check: (r) => (r.properties.firewallRules || []).some((x) => x.startIp === "0.0.0.0" && x.endIp === "255.255.255.255") || !!r.properties.publicAccess,
    title: { es: "Restringe el acceso de red a la base de datos", en: "Restrict network access to the database" },
    desc: { es: "La base de datos acepta conexiones desde Internet. Usa Private Endpoint o reglas de IP concretas.", en: "The database accepts connections from the Internet. Use Private Endpoint or specific IP rules." },
  },
  {
    id: "aks-rbac",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["aks"],
    check: (r) => !r.properties.entraRbac,
    title: { es: "Integra AKS con Microsoft Entra ID y RBAC de Azure", en: "Integrate AKS with Microsoft Entra ID and Azure RBAC" },
    desc: { es: "Evita el uso de certificados de clúster locales para el acceso al API server.", en: "Avoid local cluster certificates for API server access." },
    fix: { properties: { entraRbac: true } },
  },
  {
    id: "redis-non-ssl",
    category: "Security",
    impact: "Medium",
    control: "encrypt-in-transit",
    types: ["redis"],
    check: (r) => !!r.properties.nonSslPort,
    title: { es: "Solo deben permitirse conexiones seguras a Redis", en: "Only secure connections to Redis should be enabled" },
    desc: { es: "Deshabilita el puerto 6379 sin TLS.", en: "Disable the non-TLS port 6379." },
    fix: { properties: { nonSslPort: false } },
  },
  {
    id: "appgw-waf",
    category: "Security",
    impact: "Medium",
    control: "restrict-network",
    types: ["appgw"],
    check: (r) => r.properties.tier !== "WAF_v2" || r.properties.wafMode === "Disabled",
    title: { es: "Habilita WAF en Application Gateway", en: "Enable WAF on Application Gateway" },
    desc: { es: "Protege frente a OWASP Top 10 con WAF_v2 en modo Prevention.", en: "Protect against OWASP Top 10 with WAF_v2 in Prevention mode." },
    fix: { properties: { tier: "WAF_v2", wafMode: "Prevention" }, sku: "WAF_v2" },
  },
  // ---------------- CONFIABILIDAD ----------------
  {
    id: "storage-lrs-prod",
    category: "Reliability",
    impact: "High",
    types: ["storage"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && ["LRS"].includes(r.properties.replication),
    title: { es: "Usa ZRS/GRS en cuentas de almacenamiento de producción", en: "Use ZRS/GRS for production storage accounts" },
    desc: { es: "LRS solo protege dentro de un centro de datos. Una caída zonal o regional provocaría pérdida de disponibilidad.", en: "LRS only protects within one datacenter. A zonal or regional outage would cause unavailability." },
    fix: { properties: { replication: "GRS" }, sku: "Standard_GRS" },
  },
  {
    id: "vm-no-backup",
    category: "Reliability",
    impact: "High",
    types: ["vm"],
    check: (r, ctx) => !ctx.backedUp.has(r.name.toLowerCase()),
    title: { es: "Protege la VM con Azure Backup", en: "Protect the VM with Azure Backup" },
    desc: { es: "La VM no figura como elemento protegido en ningún almacén de Recovery Services.", en: "The VM is not a protected item in any Recovery Services vault." },
  },
  {
    id: "plan-single-instance",
    category: "Reliability",
    impact: "Medium",
    types: ["plan"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && Number(r.properties.capacity || 1) < 2,
    title: { es: "Usa al menos 2 instancias en planes de producción", en: "Use at least 2 instances for production plans" },
    desc: { es: "Una sola instancia no tiene SLA ante actualizaciones o fallos de la instancia.", en: "A single instance has no resiliency during platform updates or instance failure." },
    fix: { properties: { capacity: 2 } },
  },
  {
    id: "aks-single-node",
    category: "Reliability",
    impact: "Medium",
    types: ["aks"],
    check: (r) => Number(r.properties.nodeCount || 0) < 3 && !(r.properties.nodePools || []).some((p) => p.mode === "System" && Number(p.count) >= 3),
    title: { es: "El pool de sistema de AKS debe tener al menos 3 nodos", en: "AKS system node pool should have at least 3 nodes" },
    desc: { es: "Recomendado para alta disponibilidad de los componentes del sistema.", en: "Recommended for high availability of system components." },
  },
  {
    id: "kv-soft-delete",
    category: "Reliability",
    impact: "Low",
    types: ["keyvault"],
    check: (r) => Number(r.properties.softDelete || 0) < 7,
    title: { es: "Aumenta la retención de eliminación temporal de Key Vault", en: "Increase Key Vault soft-delete retention" },
    desc: { es: "La retención mínima recomendada es de 90 días.", en: "The recommended retention is 90 days." },
  },
  {
    id: "postgres-ha",
    category: "Reliability",
    impact: "Medium",
    types: ["postgres"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && !r.properties.highAvailability,
    title: { es: "Habilita alta disponibilidad con redundancia de zona", en: "Enable zone-redundant high availability" },
    desc: { es: "Servidor de producción sin réplica en espera.", en: "Production server without a standby replica." },
    fix: { properties: { highAvailability: true } },
  },
  // ---------------- EXCELENCIA OPERATIVA ----------------
  {
    id: "missing-env-tag",
    category: "OperationalExcellence",
    impact: "Low",
    types: "*",
    check: (r) => !r.tags.env,
    title: { es: "Etiqueta los recursos con «env»", en: "Tag resources with «env»" },
    desc: { es: "Sin etiquetas no es posible asignar costos ni automatizar por entorno.", en: "Without tags you cannot allocate cost or automate per environment." },
  },
  {
    id: "no-alerts",
    category: "OperationalExcellence",
    impact: "Medium",
    types: ["vm", "webapp", "sql", "aks", "functionapp"],
    check: (r, ctx) => !ctx.alerted.has(r.id),
    title: { es: "Configura reglas de alerta para el recurso", en: "Configure alert rules for the resource" },
    desc: { es: "No hay alertas de métricas. Configura al menos CPU/errores y un grupo de acciones.", en: "No metric alerts. Configure at least CPU/errors and an action group." },
  },
  {
    id: "log-retention",
    category: "OperationalExcellence",
    impact: "Low",
    types: ["loganalytics"],
    check: (r) => Number(r.properties.retention || 0) < 90,
    title: { es: "Aumenta la retención de Log Analytics a 90 días", en: "Increase Log Analytics retention to 90 days" },
    desc: { es: "Muchas auditorías exigen al menos 90 días (gratis en Sentinel).", en: "Many audits require at least 90 days." },
    fix: { properties: { retention: 90 } },
  },
  // ---------------- RENDIMIENTO ----------------
  {
    id: "plan-free-prod",
    category: "Performance",
    impact: "Medium",
    types: ["plan"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && ["Free", "B1"].includes(r.properties.tier),
    title: { es: "Escala el plan de App Service de producción", en: "Scale up the production App Service plan" },
    desc: { es: "Free/B1 no admite escalado automático ni ranuras de implementación.", en: "Free/B1 does not support autoscale or deployment slots." },
    fix: { properties: { tier: "S1" }, sku: "S1" },
  },
  {
    id: "disk-standard-prod",
    category: "Performance",
    impact: "Low",
    types: ["disk"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && r.properties.diskSku === "Standard_LRS",
    title: { es: "Usa discos SSD en producción", en: "Use SSD disks in production" },
    desc: { es: "Los HDD Standard tienen IOPS y latencia limitadas.", en: "Standard HDDs have limited IOPS and latency." },
    fix: { properties: { diskSku: "Premium_LRS" }, sku: "Premium_LRS" },
  },

  // ---------------- ETAPA 3: contenedores, identidad, datos y DevOps ----------------
  {
    id: "aks-defender",
    category: "Security",
    impact: "High",
    control: "container-security",
    types: ["aks"],
    check: (r) => !r.properties.defenderForContainers,
    title: { es: "Habilita Microsoft Defender for Containers", en: "Enable Microsoft Defender for Containers" },
    desc: {
      es: "Analiza vulnerabilidades de imágenes (ACR y en ejecución), detecta amenazas en tiempo de ejecución y evalúa la postura del clúster.",
      en: "Scans image vulnerabilities (ACR and running), detects runtime threats and assesses cluster posture.",
    },
    fix: { properties: { defenderForContainers: true } },
  },
  {
    id: "aks-azure-policy",
    category: "Security",
    impact: "Medium",
    control: "container-security",
    types: ["aks"],
    check: (r) => !r.properties.azurePolicy,
    title: { es: "Instala el complemento Azure Policy (Gatekeeper) en AKS", en: "Install the Azure Policy add-on (Gatekeeper) on AKS" },
    desc: {
      es: "Permite aplicar las líneas base de seguridad de pods (sin contenedores privilegiados, sin hostPath, imágenes de registros permitidos).",
      en: "Enforces pod security baselines (no privileged containers, no hostPath, images from allowed registries).",
    },
    fix: { properties: { azurePolicy: true } },
  },
  {
    id: "aks-network-policy",
    category: "Security",
    impact: "Medium",
    control: "restrict-network",
    types: ["aks"],
    check: (r) => !r.properties.networkPolicy || r.properties.networkPolicy === "none",
    title: { es: "Define un motor de Network Policies en AKS", en: "Configure a Network Policy engine on AKS" },
    desc: {
      es: "Sin motor de directivas de red todos los pods pueden hablar entre sí (movimiento lateral). Usa Azure, Calico o Cilium.",
      en: "Without a network policy engine every pod can talk to every other pod (lateral movement). Use Azure, Calico or Cilium.",
    },
  },
  {
    id: "aks-local-accounts",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["aks"],
    check: (r) => !!r.properties.entraRbac && !r.properties.disableLocalAccounts,
    title: { es: "Deshabilita las cuentas locales de AKS", en: "Disable AKS local accounts" },
    desc: {
      es: "El kubeconfig de administrador local (clusterAdmin) evita Entra ID y el registro de auditoría por usuario.",
      en: "The local admin kubeconfig (clusterAdmin) bypasses Entra ID and per-user auditing.",
    },
    fix: { properties: { disableLocalAccounts: true } },
  },
  {
    id: "aks-auto-upgrade",
    category: "OperationalExcellence",
    impact: "Medium",
    types: ["aks"],
    check: (r) => !r.properties.upgradeChannel || r.properties.upgradeChannel === "none",
    title: { es: "Configura un canal de actualización automática en AKS", en: "Set an automatic upgrade channel on AKS" },
    desc: {
      es: "Las versiones de Kubernetes salen de soporte en ~12 meses. Usa patch o stable con una ventana de mantenimiento.",
      en: "Kubernetes versions fall out of support in ~12 months. Use patch or stable with a maintenance window.",
    },
    fix: { properties: { upgradeChannel: "patch" } },
  },
  {
    id: "aks-no-backup",
    category: "Reliability",
    impact: "Medium",
    types: ["aks"],
    check: (r, ctx) => String(r.tags.env || "").toLowerCase() === "prod" && !ctx.aksBackups.has(r.name.toLowerCase()),
    title: { es: "Protege el clúster con Backup for AKS", en: "Protect the cluster with Backup for AKS" },
    desc: {
      es: "Instala la extensión microsoft.dataprotection.kubernetes y crea una instancia en un almacén de Backup (recursos de Kubernetes y volúmenes persistentes).",
      en: "Install the microsoft.dataprotection.kubernetes extension and add an instance in a Backup vault (Kubernetes resources and persistent volumes).",
    },
  },
  {
    id: "aks-wi-without-fic",
    category: "Security",
    impact: "High",
    control: "identity",
    types: ["aks"],
    check: (r, ctx) =>
      !!r.properties.workloadIdentity &&
      (r.properties.serviceAccounts || []).some(
        (sa) => sa.identity && !ctx.federatedSubjects.has(`${String(sa.identity).toLowerCase()}|system:serviceaccount:${sa.namespace}:${sa.name}`)
      ),
    title: { es: "Workload identity: falta la credencial federada de un ServiceAccount", en: "Workload identity: a ServiceAccount has no federated credential" },
    desc: {
      es: "La identidad administrada necesita una credencial federada con sujeto system:serviceaccount:<ns>:<sa> y el emisor OIDC del clúster; sin ella el pod recibe AADSTS70021.",
      en: "The managed identity needs a federated credential with subject system:serviceaccount:<ns>:<sa> and the cluster OIDC issuer; otherwise the pod gets AADSTS70021.",
    },
  },
  {
    id: "aro-private",
    category: "Security",
    impact: "Medium",
    control: "restrict-network",
    types: ["aro"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && r.properties.apiVisibility === "Public",
    title: { es: "Haz privado el servidor de API de OpenShift en producción", en: "Make the OpenShift API server private in production" },
    desc: { es: "Expón la API solo en la red privada (VPN/ExpressRoute o bastión).", en: "Expose the API only on the private network (VPN/ExpressRoute or bastion)." },
  },
  {
    id: "databricks-public-ip",
    category: "Security",
    impact: "Medium",
    control: "restrict-network",
    types: ["databricks"],
    check: (r) => !r.properties.secureClusterConnectivity,
    title: { es: "Habilita la conectividad segura de clústeres en Databricks", en: "Enable secure cluster connectivity on Databricks" },
    desc: { es: "Sin SCC los nodos de los clústeres tienen IP pública.", en: "Without SCC cluster nodes get public IPs." },
    fix: { properties: { secureClusterConnectivity: true } },
  },
  {
    id: "databricks-autoterminate",
    category: "Cost",
    impact: "High",
    types: ["databricks"],
    check: (r) => (r.properties.clusters || []).some((cl) => Number(cl.autoterminateMin) === 0),
    title: { es: "Configura la autoterminación de los clústeres de Databricks", en: "Configure auto-termination on Databricks clusters" },
    desc: {
      es: "Un clúster all-purpose sin autoterminación consume VM + DBU las 24 h. Usa 30-60 min o jobs/serverless.",
      en: "An all-purpose cluster without auto-termination burns VM + DBU 24/7. Use 30-60 min or jobs/serverless.",
    },
    savings: (r) => r.cost * 0.4,
  },
  {
    id: "appreg-secret-expiry",
    category: "Security",
    impact: "High",
    control: "identity",
    types: ["appreg"],
    check: (r) => (r.properties.clientSecrets || []).some((sec) => sec.expires && new Date(sec.expires).getTime() - Date.now() < 30 * 86400000),
    title: { es: "Rota los secretos de cliente caducados o a punto de caducar", en: "Rotate expired or expiring client secrets" },
    desc: { es: "Un secreto caducado rompe pipelines y aplicaciones (AADSTS7000222).", en: "An expired secret breaks pipelines and apps (AADSTS7000222)." },
  },
  {
    id: "appreg-prefer-federation",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["appreg"],
    check: (r) => (r.properties.clientSecrets || []).length > 0 && !(r.properties.federatedCredentials || []).length,
    title: { es: "Sustituye los secretos por credenciales federadas (OIDC)", en: "Replace secrets with federated credentials (OIDC)" },
    desc: {
      es: "GitHub Actions, Azure DevOps y AKS pueden obtener tokens sin secretos mediante la federación de identidades de carga de trabajo.",
      en: "GitHub Actions, Azure DevOps and AKS can obtain tokens without secrets using workload identity federation.",
    },
  },
  {
    id: "devops-sc-secret",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["devopsorg"],
    check: (r) => (r.properties.serviceConnections || []).some((sc) => sc.connType === "Azure Resource Manager" && sc.authScheme === "Service principal (secret)"),
    title: { es: "Convierte las conexiones de servicio ARM a federación de identidades", en: "Convert ARM service connections to workload identity federation" },
    desc: { es: "Evita secretos de service principal que caducan y pueden filtrarse.", en: "Avoid service principal secrets that expire and can leak." },
  },
  {
    id: "appconfig-local-auth",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["appconfig", "eventhub", "servicebus"],
    check: (r) => r.properties.localAuth !== false,
    title: { es: "Deshabilita la autenticación local (claves de acceso)", en: "Disable local authentication (access keys)" },
    desc: { es: "Usa Microsoft Entra ID + RBAC (identidad administrada) en lugar de cadenas de conexión.", en: "Use Microsoft Entra ID + RBAC (managed identity) instead of connection strings." },
    fix: { properties: { localAuth: false } },
  },
  {
    id: "appconfig-plain-secrets",
    category: "Security",
    impact: "High",
    control: "data-protection",
    types: ["appconfig"],
    check: (r) =>
      (r.properties.keyValues || []).some((kv) => /(password|secret|connectionstring|apikey|pwd)/i.test(String(kv.name)) && !String(kv.contentType || "").includes("keyvaultref")),
    title: { es: "Guarda los secretos como referencias a Key Vault", en: "Store secrets as Key Vault references" },
    desc: { es: "App Configuration no es un almacén de secretos: usa referencias a Key Vault.", en: "App Configuration is not a secret store: use Key Vault references." },
  },
  {
    id: "sql-entra-only",
    category: "Security",
    impact: "Medium",
    control: "identity",
    types: ["sql"],
    check: (r) => !r.properties.entraOnlyAuth,
    title: { es: "Habilita la autenticación solo con Microsoft Entra en SQL", en: "Enable Microsoft Entra-only authentication on SQL" },
    desc: { es: "Elimina los inicios de sesión SQL con contraseña; usa identidades administradas y grupos.", en: "Removes password-based SQL logins; use managed identities and groups." },
  },
  {
    id: "sql-no-failover-group",
    category: "Reliability",
    impact: "Medium",
    types: ["sql"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && !(r.properties.failoverGroups || []).length,
    title: { es: "Configura un grupo de conmutación por error para SQL", en: "Configure a failover group for SQL" },
    desc: { es: "Replica a otra región con un punto de conexión de escucha estable para DR.", en: "Replicates to another region with a stable listener endpoint for DR." },
  },
  {
    id: "mysql-ha",
    category: "Reliability",
    impact: "Medium",
    types: ["mysql"],
    check: (r) => String(r.tags.env || "").toLowerCase() === "prod" && (r.properties.highAvailability || "Disabled") === "Disabled",
    title: { es: "Habilita la alta disponibilidad en MySQL de producción", en: "Enable high availability on production MySQL" },
    desc: { es: "La HA con redundancia de zona mantiene un standby síncrono.", en: "Zone-redundant HA keeps a synchronous standby." },
    fix: { properties: { highAvailability: "ZoneRedundant" } },
  },
  {
    id: "appinsights-no-tests",
    category: "OperationalExcellence",
    impact: "Low",
    types: ["appinsights"],
    check: (r) => !(r.properties.availabilityTests || []).length,
    title: { es: "Añade pruebas de disponibilidad (checks sintéticos)", en: "Add availability tests (synthetic checks)" },
    desc: { es: "Comprueba el endpoint desde varias regiones y alerta antes que los usuarios.", en: "Probes the endpoint from several regions and alerts before users notice." },
  },
  {
    id: "storage-shared-key",
    category: "Security",
    impact: "Low",
    control: "identity",
    types: ["storage"],
    check: (r) => !!r.properties.isHnsEnabled && r.properties.allowSharedKeyAccess !== false,
    title: { es: "Data Lake: desactiva el acceso por clave compartida", en: "Data Lake: disable shared key access" },
    desc: { es: "Las ACL POSIX solo se aplican con identidades de Entra; la clave de cuenta las omite.", en: "POSIX ACLs only apply to Entra identities; the account key bypasses them." },
    fix: { properties: { allowSharedKeyAccess: false } },
  },
];

export const DEFENDER_CONTROLS = [
  { id: "secure-management-ports", maxScore: 8, name: { es: "Proteger los puertos de administración", en: "Secure management ports" } },
  { id: "encrypt-in-transit", maxScore: 4, name: { es: "Cifrar los datos en tránsito", en: "Encrypt data in transit" } },
  { id: "data-protection", maxScore: 6, name: { es: "Proteger los datos y secretos", en: "Protect data and secrets" } },
  { id: "identity", maxScore: 5, name: { es: "Administrar el acceso y los permisos", en: "Manage access and permissions" } },
  { id: "restrict-network", maxScore: 6, name: { es: "Restringir el acceso de red no autorizado", en: "Restrict unauthorized network access" } },
  { id: "container-security", maxScore: 5, name: { es: "Proteger los contenedores y Kubernetes", en: "Secure containers and Kubernetes" } },
];

const IMPACT_ORDER = { High: 0, Medium: 1, Low: 2 };

export function computeAdvisor(resources, { alerts = [] } = {}) {
  const backedUp = new Set();
  for (const r of resources) {
    if (r.type === "Microsoft.RecoveryServices/vaults") {
      for (const item of r.properties.backupItems || []) backedUp.add(String(item.name || "").toLowerCase());
    }
  }
  const aksBackups = new Set();
  const federatedSubjects = new Set();
  for (const r of resources) {
    if (r.type === "Microsoft.DataProtection/backupVaults") {
      for (const item of r.properties.backupInstances || []) {
        if (item.datasourceType === "Azure Kubernetes Service") aksBackups.add(String(item.name || "").toLowerCase());
      }
    }
    if (r.type === "Microsoft.ManagedIdentity/userAssignedIdentities") {
      for (const fc of r.properties.federatedCredentials || []) federatedSubjects.add(`${r.name.toLowerCase()}|${fc.subject}`);
    }
  }
  const ctx = {
    aksBackups,
    federatedSubjects,
    backedUp,
    alerted: new Set(alerts.map((a) => a.resource_id).filter(Boolean)),
    vmNames: new Set(resources.filter((r) => r.type === "Microsoft.Compute/virtualMachines").map((r) => r.name.toLowerCase())),
  };

  const recommendations = [];
  for (const raw of resources) {
    const key = T[raw.type] || raw.typeKey;
    const r = { ...raw, cost: monthlyCost(raw) };
    for (const rule of RULES) {
      if (rule.types !== "*" && !rule.types.includes(key)) continue;
      let problem = false;
      try {
        problem = rule.check(r, ctx);
      } catch {
        problem = false;
      }
      if (!problem) continue;
      recommendations.push({
        id: `${rule.id}:${r.id}`,
        ruleId: rule.id,
        category: rule.category,
        impact: rule.impact,
        control: rule.control || null,
        title: rule.title,
        desc: rule.desc,
        resourceId: r.id,
        resourceName: r.name,
        resourceType: r.type,
        resourceGroupName: r.resourceGroupName,
        subscriptionName: r.subscriptionName,
        savings: rule.savings ? Number(rule.savings(r)) || 0 : 0,
        fix: rule.fix || null,
      });
    }
  }
  recommendations.sort((a, b) => IMPACT_ORDER[a.impact] - IMPACT_ORDER[b.impact] || a.category.localeCompare(b.category));

  // Puntuación de seguridad: por control, proporción de recursos sanos frente a evaluados.
  const controls = DEFENDER_CONTROLS.map((control) => {
    const rules = RULES.filter((rule) => rule.control === control.id);
    let evaluated = 0;
    let unhealthy = 0;
    for (const raw of resources) {
      const key = T[raw.type] || raw.typeKey;
      const applicable = rules.filter((rule) => rule.types === "*" || rule.types.includes(key));
      if (!applicable.length) continue;
      evaluated += 1;
      const r = { ...raw, cost: 0 };
      if (applicable.some((rule) => { try { return rule.check(r, ctx); } catch { return false; } })) unhealthy += 1;
    }
    const healthyRatio = evaluated ? (evaluated - unhealthy) / evaluated : 1;
    return {
      ...control,
      evaluated,
      unhealthy,
      score: Math.round(control.maxScore * healthyRatio * 100) / 100,
    };
  });
  const max = controls.reduce((s, c) => s + c.maxScore, 0);
  const score = controls.reduce((s, c) => s + c.score, 0);

  const byCategory = {};
  for (const rec of recommendations) byCategory[rec.category] = (byCategory[rec.category] || 0) + 1;
  const advisorScore = Math.max(0, Math.round(100 - (recommendations.reduce((s, r) => s + (r.impact === "High" ? 4 : r.impact === "Medium" ? 2 : 1), 0) / Math.max(1, resources.length)) * 12));

  return {
    recommendations,
    byCategory,
    advisorScore,
    potentialSavings: Math.round(recommendations.reduce((s, r) => s + r.savings, 0) * 100) / 100,
    secureScore: { score: Math.round(score * 100) / 100, max, pct: max ? Math.round((score / max) * 100) : 100, controls },
  };
}
