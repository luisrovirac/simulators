// Ampliación del catálogo: servicios adicionales de Azure y "colecciones" del plano de datos
// (contenedores de blobs, secretos, reglas NSG, subredes, pools de nodos, etc.).
// Las colecciones se guardan como arrays dentro de resource.properties[collection.key].

import { cidrContains, cidrOverlaps, parseCidr, splitAddressSpaces } from "./network.js";
import { COLLECTIONS_V3, EXTRA_CATEGORIES_V3, NEW_TYPES_V3, validateV3 } from "./catalog-v3.js";

const VM_PRICES = {
  Standard_B2s: 38,
  Standard_D2s_v3: 70,
  Standard_D4s_v3: 140,
  Standard_E4s_v3: 180,
  Standard_NC6s_v3: 620,
};
const VM_SIZES = Object.keys(VM_PRICES);

export const EXTRA_CATEGORIES = [{ id: "integration", icon: "queue", color: "#5c2d91" }, ...EXTRA_CATEGORIES_V3];

// l: [es, en]
const c = (key, l, kind = "text", extra = {}) => ({ key, l, kind, ...extra });

export const COLLECTIONS = {
  vm: [
    {
      key: "dataDisks",
      l: ["Discos de datos", "Data disks"],
      icon: "storage",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("lun", ["LUN", "LUN"], "number", { min: 0, max: 63, default: 0 }),
        c("sizeGb", ["Tamaño (GiB)", "Size (GiB)"], "number", { min: 4, max: 32767, default: 128 }),
        c("sku", ["Tipo", "Type"], "select", { options: ["Premium_LRS", "StandardSSD_LRS", "Standard_LRS", "UltraSSD_LRS"] }),
        c("caching", ["Caché", "Host caching"], "select", { options: ["ReadOnly", "ReadWrite", "None"] }),
      ],
    },
    {
      key: "extensions",
      l: ["Extensiones", "Extensions"],
      icon: "settings",
      columns: [
        c("name", ["Extensión", "Extension"], "select", {
          required: true,
          options: ["AzureMonitorAgent", "CustomScriptExtension", "MDE.Linux", "MDE.Windows", "DependencyAgent", "AADLoginForWindows", "AADSSHLoginForLinux"],
        }),
        c("version", ["Versión", "Version"], "text", { default: "1.*" }),
        c("status", ["Estado", "Status"], "select", { options: ["Provisioning succeeded", "Transitioning", "Failed"] }),
      ],
    },
  ],
  storage: [
    {
      key: "containers",
      l: ["Contenedores (Blob)", "Containers (Blob)"],
      icon: "storage",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true, pattern: "^[a-z0-9](?!.*--)[a-z0-9-]{1,61}[a-z0-9]$" }),
        c("publicAccess", ["Acceso público", "Public access level"], "select", { options: ["Private", "Blob", "Container"] }),
        c("immutable", ["Inmutabilidad (WORM)", "Immutability (WORM)"], "toggle"),
        c("blobs", ["Blobs", "Blobs"], "number", { min: 0, default: 0 }),
      ],
    },
    {
      key: "fileShares",
      l: ["Recursos compartidos de archivos", "File shares"],
      icon: "file",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("quotaGb", ["Cuota (GiB)", "Quota (GiB)"], "number", { min: 1, max: 102400, default: 100 }),
        c("tier", ["Nivel", "Tier"], "select", { options: ["TransactionOptimized", "Hot", "Cool", "Premium"] }),
        c("protocol", ["Protocolo", "Protocol"], "select", { options: ["SMB", "NFS"] }),
      ],
    },
    {
      key: "lifecycleRules",
      l: ["Administración del ciclo de vida", "Lifecycle management"],
      icon: "refresh",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("prefix", ["Prefijo", "Prefix filter"], "text", { placeholder: "logs/" }),
        c("toCoolDays", ["→ Cool (días)", "→ Cool (days)"], "number", { min: 0, default: 30 }),
        c("toArchiveDays", ["→ Archive (días)", "→ Archive (days)"], "number", { min: 0, default: 90 }),
        c("deleteDays", ["Eliminar (días)", "Delete (days)"], "number", { min: 0, default: 365 }),
      ],
    },
  ],
  webapp: [
    {
      key: "appSettings",
      l: ["Configuración de la aplicación", "App settings"],
      icon: "settings",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("value", ["Valor", "Value"], "secret"),
        c("slotSetting", ["Config. de ranura", "Deployment slot setting"], "toggle"),
        c("keyVaultRef", ["Referencia a Key Vault", "Key Vault reference"], "toggle"),
      ],
    },
    {
      key: "slots",
      l: ["Ranuras de implementación", "Deployment slots"],
      icon: "layers",
      columns: [
        c("name", ["Ranura", "Slot"], "text", { required: true, placeholder: "staging" }),
        c("trafficPct", ["% tráfico", "Traffic %"], "number", { min: 0, max: 100, default: 0 }),
        c("status", ["Estado", "Status"], "select", { options: ["Running", "Stopped"] }),
      ],
    },
    {
      key: "customDomains",
      l: ["Dominios personalizados", "Custom domains"],
      icon: "globe",
      columns: [
        c("name", ["Dominio", "Domain"], "text", { required: true, placeholder: "www.contoso.com" }),
        c("ssl", ["Enlace TLS/SSL", "TLS/SSL binding"], "select", { options: ["SNI SSL", "IP SSL", "None"] }),
        c("certificate", ["Certificado", "Certificate"], "select", { options: ["App Service Managed", "Key Vault", "Uploaded (PFX)"] }),
      ],
    },
  ],
  sql: [
    {
      key: "databases",
      l: ["Bases de datos SQL", "SQL databases"],
      icon: "database",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("tier", ["Nivel de servicio", "Service tier"], "select", { options: ["Basic", "Standard S0", "General Purpose", "Business Critical", "Hyperscale", "Serverless"] }),
        c("maxSizeGb", ["Tamaño máx. (GB)", "Max size (GB)"], "number", { min: 1, default: 32 }),
        c("geoReplica", ["Réplica geográfica", "Geo-replica"], "toggle"),
        c("tde", ["TDE", "TDE"], "toggle", { default: true }),
      ],
    },
    {
      key: "firewallRules",
      l: ["Reglas de firewall", "Firewall rules"],
      icon: "shield",
      columns: [
        c("name", ["Regla", "Rule name"], "text", { required: true }),
        c("startIp", ["IP inicial", "Start IP"], "ip", { required: true }),
        c("endIp", ["IP final", "End IP"], "ip", { required: true }),
      ],
    },
  ],
  vnet: [
    {
      key: "subnetList",
      l: ["Subredes", "Subnets"],
      icon: "network",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("prefix", ["Prefijo (CIDR)", "Address prefix (CIDR)"], "cidr", { required: true, placeholder: "10.0.1.0/24" }),
        c("nsg", ["NSG asociado", "Associated NSG"], "text", { placeholder: "nsg-web" }),
        c("delegation", ["Delegación", "Delegation"], "select", { options: ["None", "Microsoft.Web/serverFarms", "Microsoft.ContainerInstance/containerGroups", "Microsoft.DBforPostgreSQL/flexibleServers"] }),
        c("privateEndpointPolicies", ["Directivas de punto de conexión privado", "Private endpoint policies"], "toggle"),
      ],
    },
    {
      key: "peerings",
      l: ["Emparejamientos", "Peerings"],
      icon: "link",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("remoteVnet", ["Red virtual remota", "Remote virtual network"], "text", { required: true, placeholder: "vnet-spoke-01" }),
        c("allowForwardedTraffic", ["Permitir tráfico reenviado", "Allow forwarded traffic"], "toggle"),
        c("useRemoteGateways", ["Usar gateways remotos", "Use remote gateways"], "toggle"),
        c("state", ["Estado", "Peering state"], "select", { options: ["Connected", "Initiated", "Disconnected"] }),
      ],
    },
    {
      key: "routes",
      l: ["Rutas definidas por el usuario (UDR)", "User-defined routes (UDR)"],
      icon: "arrowRight",
      columns: [
        c("name", ["Ruta", "Route"], "text", { required: true }),
        c("prefix", ["Prefijo destino", "Address prefix"], "cidr", { required: true, placeholder: "0.0.0.0/0" }),
        c("nextHopType", ["Tipo de próximo salto", "Next hop type"], "select", { options: ["VirtualAppliance", "VirtualNetworkGateway", "Internet", "VnetLocal", "None"] }),
        c("nextHopIp", ["IP de próximo salto", "Next hop IP"], "text", { placeholder: "10.0.0.4" }),
      ],
    },
  ],
  nsg: [
    {
      key: "securityRules",
      l: ["Reglas de seguridad", "Security rules"],
      icon: "shield",
      sortBy: "priority",
      columns: [
        c("priority", ["Prioridad", "Priority"], "number", { required: true, min: 100, max: 4096, default: 100 }),
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("direction", ["Dirección", "Direction"], "select", { options: ["Inbound", "Outbound"] }),
        c("port", ["Puerto", "Port"], "text", { default: "443", placeholder: "443, 8080-8090, *" }),
        c("protocol", ["Protocolo", "Protocol"], "select", { options: ["TCP", "UDP", "ICMP", "Any"] }),
        c("source", ["Origen", "Source"], "text", { default: "Internet", placeholder: "Internet, VirtualNetwork, 10.0.0.0/16" }),
        c("destination", ["Destino", "Destination"], "text", { default: "Any" }),
        c("access", ["Acción", "Action"], "select", { options: ["Allow", "Deny"] }),
      ],
    },
  ],
  keyvault: [
    {
      key: "secrets",
      l: ["Secretos", "Secrets"],
      icon: "lock",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true, pattern: "^[0-9a-zA-Z-]{1,127}$" }),
        c("value", ["Valor", "Value"], "secret", { required: true }),
        c("enabled", ["Habilitado", "Enabled"], "toggle", { default: true }),
        c("expires", ["Expira", "Expiration date"], "date"),
        c("version", ["Versión", "Version"], "readonly"),
      ],
    },
    {
      key: "keys",
      l: ["Claves", "Keys"],
      icon: "key",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("keyType", ["Tipo", "Key type"], "select", { options: ["RSA", "RSA-HSM", "EC", "EC-HSM"] }),
        c("size", ["Tamaño", "Key size"], "select", { options: ["2048", "3072", "4096", "P-256", "P-384"] }),
        c("rotation", ["Rotación automática", "Auto-rotation"], "toggle"),
      ],
    },
    {
      key: "certificates",
      l: ["Certificados", "Certificates"],
      icon: "file",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("subject", ["Sujeto", "Subject"], "text", { placeholder: "CN=www.contoso.com" }),
        c("issuer", ["Emisor", "Issuer"], "select", { options: ["Self-signed", "DigiCert", "GlobalSign"] }),
        c("expires", ["Expira", "Expiration date"], "date"),
      ],
    },
  ],
  acr: [
    {
      key: "repositories",
      l: ["Repositorios", "Repositories"],
      icon: "box",
      columns: [
        c("name", ["Repositorio", "Repository"], "text", { required: true, placeholder: "contoso/api" }),
        c("tags", ["Etiquetas de imagen", "Image tags"], "text", { default: "latest" }),
        c("sizeMb", ["Tamaño (MB)", "Size (MB)"], "number", { min: 0, default: 120 }),
      ],
    },
  ],
  aks: [
    {
      key: "nodePools",
      l: ["Grupos de nodos", "Node pools"],
      icon: "cpu",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true, pattern: "^[a-z][a-z0-9]{0,11}$" }),
        c("mode", ["Modo", "Mode"], "select", { options: ["System", "User"] }),
        c("vmSize", ["Tamaño de nodo", "Node size"], "select", { options: VM_SIZES }),
        c("count", ["Nodos", "Node count"], "number", { min: 0, max: 1000, default: 3 }),
        c("autoscale", ["Escalado automático", "Autoscaling"], "toggle", { default: true }),
        c("osType", ["SO", "OS"], "select", { options: ["Linux", "Windows"] }),
      ],
    },
    {
      key: "namespaces",
      l: ["Espacios de nombres", "Namespaces"],
      icon: "layers",
      columns: [
        c("name", ["Namespace", "Namespace"], "text", { required: true }),
        c("pods", ["Pods", "Pods"], "number", { min: 0, default: 3 }),
        c("networkPolicy", ["Directiva de red", "Network policy"], "toggle"),
      ],
    },
  ],
  vmss: [
    {
      key: "autoscaleRules",
      l: ["Reglas de escalado automático", "Autoscale rules"],
      icon: "chart",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("metric", ["Métrica", "Metric"], "select", { options: ["Percentage CPU", "Available Memory Bytes", "Network In Total", "Disk Read Operations/Sec"] }),
        c("operator", ["Operador", "Operator"], "select", { options: [">", ">=", "<", "<="] }),
        c("threshold", ["Umbral", "Threshold"], "number", { default: 70 }),
        c("action", ["Acción", "Action"], "select", { options: ["Increase count by 1", "Increase count by 2", "Decrease count by 1"] }),
        c("cooldownMin", ["Enfriamiento (min)", "Cool down (min)"], "number", { min: 1, default: 5 }),
      ],
    },
  ],
  functionapp: [
    {
      key: "functions",
      l: ["Funciones", "Functions"],
      icon: "bolt",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("trigger", ["Desencadenador", "Trigger"], "select", {
          options: ["HTTP", "Timer", "Blob", "Queue", "Service Bus", "Event Grid", "Event Hub", "Cosmos DB", "Kafka", "Durable orchestration", "Durable activity", "Durable entity", "Durable client (HTTP starter)"],
        }),
        c("source", ["Origen / programación", "Source / schedule"], "text", { placeholder: "0 */5 * * * * | orders | evh-telemetry" }),
        c("authLevel", ["Nivel de autorización", "Authorization level"], "select", { options: ["function", "anonymous", "admin"] }),
        c("enabled", ["Habilitada", "Enabled"], "toggle", { default: true }),
      ],
    },
    {
      key: "appSettings",
      l: ["Configuración de la aplicación", "App settings"],
      icon: "settings",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("value", ["Valor", "Value"], "secret"),
      ],
    },
  ],
  containerapp: [
    {
      key: "revisions",
      l: ["Revisiones", "Revisions"],
      icon: "layers",
      columns: [
        c("name", ["Revisión", "Revision"], "text", { required: true }),
        c("image", ["Imagen", "Image"], "text"),
        c("trafficPct", ["% tráfico", "Traffic %"], "number", { min: 0, max: 100, default: 100 }),
        c("active", ["Activa", "Active"], "toggle", { default: true }),
      ],
    },
    {
      key: "scaleRules",
      l: ["Reglas de escalado (KEDA)", "Scale rules (KEDA)"],
      icon: "chart",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("type", ["Tipo", "Type"], "select", { options: ["HTTP", "Azure Service Bus", "Azure Queue", "CPU", "Memory", "Custom"] }),
        c("threshold", ["Umbral", "Threshold"], "number", { default: 100 }),
      ],
    },
  ],
  cosmos: [
    {
      key: "containers",
      l: ["Contenedores", "Containers"],
      icon: "database",
      columns: [
        c("database", ["Base de datos", "Database"], "text", { required: true, default: "appdb" }),
        c("name", ["Contenedor", "Container"], "text", { required: true }),
        c("partitionKey", ["Clave de partición", "Partition key"], "text", { required: true, default: "/id", pattern: "^/" }),
        c("throughput", ["RU/s", "RU/s"], "number", { min: 400, max: 1000000, default: 400 }),
        c("autoscale", ["Escalado automático", "Autoscale"], "toggle"),
      ],
    },
    {
      key: "regions",
      l: ["Replicación global", "Global replication"],
      icon: "globe",
      columns: [
        c("name", ["Región", "Region"], "text", { required: true, placeholder: "northeurope" }),
        c("role", ["Rol", "Role"], "select", { options: ["Write", "Read"] }),
        c("failoverPriority", ["Prioridad de conmutación", "Failover priority"], "number", { min: 0, default: 1 }),
      ],
    },
  ],
  postgres: [
    {
      key: "databases",
      l: ["Bases de datos", "Databases"],
      icon: "database",
      columns: [c("name", ["Nombre", "Name"], "text", { required: true }), c("charset", ["Charset", "Charset"], "text", { default: "UTF8" })],
    },
    {
      key: "firewallRules",
      l: ["Reglas de firewall", "Firewall rules"],
      icon: "shield",
      columns: [
        c("name", ["Regla", "Rule name"], "text", { required: true }),
        c("startIp", ["IP inicial", "Start IP"], "ip", { required: true }),
        c("endIp", ["IP final", "End IP"], "ip", { required: true }),
      ],
    },
  ],
  lb: [
    {
      key: "backendPool",
      l: ["Grupo de back-end", "Backend pool"],
      icon: "vm",
      columns: [c("name", ["Destino", "Target"], "text", { required: true, placeholder: "vm-web-01" }), c("ip", ["IP privada", "Private IP"], "ip")],
    },
    {
      key: "lbRules",
      l: ["Reglas de equilibrio de carga", "Load balancing rules"],
      icon: "arrowRight",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("protocol", ["Protocolo", "Protocol"], "select", { options: ["TCP", "UDP"] }),
        c("frontendPort", ["Puerto front-end", "Frontend port"], "number", { min: 1, max: 65535, default: 80 }),
        c("backendPort", ["Puerto back-end", "Backend port"], "number", { min: 1, max: 65535, default: 80 }),
        c("probe", ["Sondeo de estado", "Health probe"], "text", { default: "tcp:80" }),
        c("sessionPersistence", ["Persistencia de sesión", "Session persistence"], "select", { options: ["None", "Client IP", "Client IP and protocol"] }),
      ],
    },
  ],
  appgw: [
    {
      key: "backendPools",
      l: ["Grupos de back-end", "Backend pools"],
      icon: "vm",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("targets", ["Destinos", "Targets"], "text", { placeholder: "app-contoso-web.azurewebsites.net, 10.0.1.4" }),
        c("probePath", ["Ruta de sondeo", "Probe path"], "text", { default: "/health" }),
      ],
    },
    {
      key: "routingRules",
      l: ["Reglas de enrutamiento", "Routing rules"],
      icon: "arrowRight",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("listener", ["Agente de escucha", "Listener"], "select", { options: ["HTTPS:443", "HTTP:80"] }),
        c("path", ["Ruta", "Path"], "text", { default: "/*" }),
        c("backendPool", ["Grupo de back-end", "Backend pool"], "text", { required: true }),
        c("priority", ["Prioridad", "Priority"], "number", { min: 1, max: 20000, default: 100 }),
      ],
    },
  ],
  firewall: [
    {
      key: "networkRules",
      l: ["Reglas de red", "Network rules"],
      icon: "shield",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("source", ["Origen", "Source"], "text", { default: "10.0.0.0/16" }),
        c("destination", ["Destino", "Destination"], "text", { default: "*" }),
        c("ports", ["Puertos", "Ports"], "text", { default: "443" }),
        c("protocol", ["Protocolo", "Protocol"], "select", { options: ["TCP", "UDP", "ICMP", "Any"] }),
        c("action", ["Acción", "Action"], "select", { options: ["Allow", "Deny"] }),
      ],
    },
    {
      key: "appRules",
      l: ["Reglas de aplicación (FQDN)", "Application rules (FQDN)"],
      icon: "globe",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("source", ["Origen", "Source"], "text", { default: "10.0.0.0/16" }),
        c("fqdn", ["FQDN destino", "Target FQDN"], "text", { required: true, placeholder: "*.microsoft.com" }),
        c("action", ["Acción", "Action"], "select", { options: ["Allow", "Deny"] }),
      ],
    },
  ],
  vpngw: [
    {
      key: "connections",
      l: ["Conexiones", "Connections"],
      icon: "link",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("type", ["Tipo", "Connection type"], "select", { options: ["Site-to-site (IPsec)", "VNet-to-VNet", "ExpressRoute", "Point-to-site"] }),
        c("peer", ["Par / red local", "Peer / local network"], "text", { placeholder: "lng-onprem-madrid" }),
        c("status", ["Estado", "Status"], "select", { options: ["Connected", "Connecting", "NotConnected"] }),
      ],
    },
  ],
  frontdoor: [
    {
      key: "endpoints",
      l: ["Puntos de conexión y rutas", "Endpoints & routes"],
      icon: "globe",
      columns: [
        c("name", ["Punto de conexión", "Endpoint"], "text", { required: true }),
        c("origin", ["Origen", "Origin"], "text", { required: true, placeholder: "app-contoso-web.azurewebsites.net" }),
        c("caching", ["Caché", "Caching"], "toggle", { default: true }),
        c("httpsRedirect", ["Redirigir a HTTPS", "Redirect to HTTPS"], "toggle", { default: true }),
      ],
    },
  ],
  dnszone: [
    {
      key: "records",
      l: ["Conjuntos de registros", "Record sets"],
      icon: "list",
      uniqueBy: ["name", "type"],
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true, default: "@" }),
        c("type", ["Tipo", "Type"], "select", { options: ["A", "AAAA", "CNAME", "MX", "TXT", "NS", "SRV", "CAA"] }),
        c("value", ["Valor", "Value"], "text", { required: true }),
        c("ttl", ["TTL", "TTL"], "number", { min: 1, default: 3600 }),
      ],
    },
    {
      key: "vnetLinks",
      l: ["Vínculos de red virtual", "Virtual network links"],
      icon: "link",
      columns: [
        c("name", ["Vínculo", "Link"], "text", { required: true }),
        c("vnet", ["Red virtual", "Virtual network"], "text", { required: true }),
        c("autoRegistration", ["Registro automático", "Auto registration"], "toggle"),
      ],
    },
  ],
  rsv: [
    {
      key: "backupItems",
      l: ["Elementos de copia de seguridad", "Backup items"],
      icon: "save",
      columns: [
        c("name", ["Elemento protegido", "Protected item"], "text", { required: true, placeholder: "vm-win-01" }),
        c("workload", ["Carga de trabajo", "Workload"], "select", { options: ["Azure Virtual Machine", "SQL in Azure VM", "Azure Files", "Azure Blobs", "SAP HANA"] }),
        c("policy", ["Directiva", "Backup policy"], "select", { options: ["DefaultPolicy", "EnhancedPolicy", "Daily-30d", "Weekly-12w"] }),
        c("lastBackup", ["Última copia", "Last backup"], "select", { options: ["Succeeded", "Warning", "Failed", "Not yet run"] }),
      ],
    },
    {
      key: "policies",
      l: ["Directivas de copia de seguridad", "Backup policies"],
      icon: "clock",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("frequency", ["Frecuencia", "Frequency"], "select", { options: ["Daily", "Hourly (4h)", "Weekly"] }),
        c("retentionDays", ["Retención diaria (días)", "Daily retention (days)"], "number", { min: 7, max: 9999, default: 30 }),
        c("instantRestoreDays", ["Restauración instantánea (días)", "Instant restore (days)"], "number", { min: 1, max: 30, default: 2 }),
      ],
    },
  ],
  servicebus: [
    {
      key: "queues",
      l: ["Colas", "Queues"],
      icon: "queue",
      columns: [
        c("name", ["Cola", "Queue"], "text", { required: true }),
        c("maxSizeMb", ["Tamaño máx. (MB)", "Max size (MB)"], "number", { min: 1024, default: 1024 }),
        c("sessions", ["Sesiones (FIFO)", "Sessions (FIFO)"], "toggle"),
        c("deadLettering", ["Mensajes fallidos al expirar", "Dead-letter on expiration"], "toggle", { default: true }),
        c("activeMessages", ["Mensajes activos", "Active messages"], "number", { min: 0, default: 0 }),
      ],
    },
    {
      key: "topics",
      l: ["Temas", "Topics"],
      icon: "share",
      columns: [
        c("name", ["Tema", "Topic"], "text", { required: true }),
        c("subscriptions", ["Suscripciones", "Subscriptions"], "number", { min: 0, default: 1 }),
      ],
    },
  ],
  eventhub: [
    {
      key: "hubs",
      l: ["Event Hubs", "Event Hubs"],
      icon: "bolt",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("partitions", ["Particiones", "Partitions"], "number", { min: 1, max: 32, default: 4 }),
        c("retentionHours", ["Retención (horas)", "Retention (hours)"], "number", { min: 1, max: 168, default: 24 }),
        c("capture", ["Capture", "Capture"], "toggle"),
        c("captureDestination", ["Destino de Capture", "Capture destination"], "text", { placeholder: "stdatalake/capture" }),
        c("cleanupPolicy", ["Directiva de limpieza", "Cleanup policy"], "select", { options: ["Delete", "Compact"] }),
      ],
    },
  ],
  apim: [
    {
      key: "apis",
      l: ["API", "APIs"],
      icon: "link",
      columns: [
        c("name", ["API", "API"], "text", { required: true }),
        c("path", ["Sufijo de URL", "URL suffix"], "text", { required: true, placeholder: "orders" }),
        c("backend", ["Servicio back-end", "Backend service"], "text", { placeholder: "https://app-contoso-web.azurewebsites.net/api" }),
        c("subscriptionRequired", ["Requiere suscripción", "Subscription required"], "toggle", { default: true }),
        c("rateLimit", ["Límite (llamadas/min)", "Rate limit (calls/min)"], "number", { min: 0, default: 100 }),
      ],
    },
  ],
  datafactory: [
    {
      key: "pipelines",
      l: ["Canalizaciones", "Pipelines"],
      icon: "arrowRight",
      columns: [
        c("name", ["Canalización", "Pipeline"], "text", { required: true }),
        c("activity", ["Actividad principal", "Main activity"], "select", { options: ["Copy data", "Data flow", "Databricks notebook", "Stored procedure", "Web"] }),
        c("trigger", ["Desencadenador", "Trigger"], "select", { options: ["Schedule", "Tumbling window", "Storage event", "Manual"] }),
        c("lastRun", ["Última ejecución", "Last run"], "select", { options: ["Succeeded", "Failed", "In progress", "Never"] }),
      ],
    },
  ],
  logicapp: [
    {
      key: "steps",
      l: ["Pasos del flujo de trabajo", "Workflow steps"],
      icon: "list",
      columns: [
        c("name", ["Paso", "Step"], "text", { required: true }),
        c("connector", ["Conector", "Connector"], "select", { options: ["HTTP", "Office 365 Outlook", "Service Bus", "Azure Blob Storage", "SQL Server", "Teams", "Condition"] }),
      ],
    },
  ],
  redis: [],
};

// Etapa 3: colecciones nuevas (y adicionales para tipos existentes).
for (const [typeKey, list] of Object.entries(COLLECTIONS_V3)) {
  COLLECTIONS[typeKey] = [...(COLLECTIONS[typeKey] || []), ...list];
}

function priceOfVm(size) {
  return VM_PRICES[size] ?? 70;
}

export const NEW_TYPES = [
  {
    type: "Microsoft.Compute/virtualMachineScaleSets",
    key: "vmss",
    category: "compute",
    icon: "scale",
    color: "#0078d4",
    defaultName: "vmss-",
    sku: "Standard_D2s_v3",
    cost: 140,
    skuField: "size",
    costFn: (p) => priceOfVm(p.size) * Math.max(0, Number(p.instances ?? 2)),
    defaults: { size: "Standard_D2s_v3", os: "Ubuntu 24.04 LTS", instances: 2, minInstances: 2, maxInstances: 10, orchestration: "Uniform", zones: "1,2,3" },
    fields: [
      { key: "size", kind: "select", options: VM_SIZES },
      { key: "os", kind: "select", options: ["Ubuntu 24.04 LTS", "Ubuntu 22.04 LTS", "Windows Server 2022"] },
      { key: "instances", kind: "number" },
      { key: "minInstances", kind: "number" },
      { key: "maxInstances", kind: "number" },
      { key: "orchestration", kind: "select", options: ["Uniform", "Flexible"] },
      { key: "zones", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Compute/disks",
    key: "disk",
    category: "compute",
    icon: "disk",
    color: "#0078d4",
    defaultName: "disk-",
    sku: "Premium_LRS",
    cost: 19,
    skuField: "diskSku",
    costFn: (p) => {
      const perGb = { Standard_LRS: 0.045, StandardSSD_LRS: 0.075, Premium_LRS: 0.15, PremiumV2_LRS: 0.12, UltraSSD_LRS: 0.6 };
      return Math.round((perGb[p.diskSku] ?? 0.15) * Number(p.sizeGb || 128) * 100) / 100;
    },
    defaults: { diskSku: "Premium_LRS", sizeGb: 128, attachedTo: "", encryption: "Platform-managed key" },
    fields: [
      { key: "diskSku", kind: "select", options: ["Standard_LRS", "StandardSSD_LRS", "Premium_LRS", "PremiumV2_LRS", "UltraSSD_LRS"] },
      { key: "sizeGb", kind: "number" },
      { key: "attachedTo", kind: "text" },
      { key: "encryption", kind: "select", options: ["Platform-managed key", "Customer-managed key", "Double encryption"] },
    ],
  },
  {
    type: "Microsoft.ContainerService/managedClusters",
    key: "aks",
    category: "containers",
    icon: "kubernetes",
    color: "#326ce5",
    defaultName: "aks-",
    sku: "Standard",
    cost: 420,
    skuField: "tier",
    costFn: (p) => {
      const pools = Array.isArray(p.nodePools) && p.nodePools.length ? p.nodePools : [{ vmSize: p.nodeSize, count: p.nodeCount }];
      const nodes = pools.reduce((sum, pool) => sum + priceOfVm(pool.vmSize) * Number(pool.count || 0), 0);
      return Math.round((nodes + (p.tier === "Free" ? 0 : 73)) * 100) / 100;
    },
    defaults: { kubernetesVersion: "1.30.4", tier: "Standard", nodeSize: "Standard_D2s_v3", nodeCount: 3, networkPlugin: "Azure CNI Overlay", entraRbac: true, privateCluster: false, monitoring: true },
    fields: [
      { key: "kubernetesVersion", kind: "select", options: ["1.33.1", "1.32.5", "1.31.1", "1.30.4", "1.29.8"] },
      { key: "tier", kind: "select", options: ["Free", "Standard", "Premium"] },
      { key: "nodeSize", kind: "select", options: VM_SIZES },
      { key: "nodeCount", kind: "number" },
      { key: "networkPlugin", kind: "select", options: ["Azure CNI Overlay", "Azure CNI", "kubenet"] },
      { key: "entraRbac", kind: "toggle" },
      { key: "privateCluster", kind: "toggle" },
      { key: "monitoring", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.App/containerApps",
    key: "containerapp",
    category: "containers",
    icon: "box",
    color: "#5c2d91",
    defaultName: "ca-",
    sku: "Consumption",
    cost: 25,
    defaults: { image: "mcr.microsoft.com/k8se/quickstart:latest", ingress: "External", targetPort: 80, minReplicas: 0, maxReplicas: 10, environment: "cae-contoso" },
    fields: [
      { key: "image", kind: "text" },
      { key: "ingress", kind: "select", options: ["External", "Internal", "Disabled"] },
      { key: "targetPort", kind: "number" },
      { key: "minReplicas", kind: "number" },
      { key: "maxReplicas", kind: "number" },
      { key: "environment", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Web/sites/functionapp",
    armType: "Microsoft.Web/sites",
    armKind: "functionapp",
    key: "functionapp",
    category: "web",
    icon: "bolt",
    color: "#e8a200",
    defaultName: "func-",
    sku: "Consumption",
    cost: 0,
    skuField: "hostingPlan",
    costMap: { Consumption: 0, "Flex Consumption": 8, "Premium EP1": 155, "Dedicated S1": 73 },
    defaults: { runtime: "Node 20", hostingPlan: "Consumption", storageAccount: "stprodcontoso01", httpsOnly: true, appInsights: true },
    fields: [
      { key: "runtime", kind: "select", options: ["Node 20", ".NET 8 Isolated", "Python 3.11", "Java 17", "PowerShell 7.4"] },
      { key: "hostingPlan", kind: "select", options: ["Consumption", "Flex Consumption", "Premium EP1", "Dedicated S1"] },
      { key: "storageAccount", kind: "text" },
      { key: "httpsOnly", kind: "toggle" },
      { key: "appInsights", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Logic/workflows",
    key: "logicapp",
    category: "integration",
    icon: "workflow",
    color: "#0078d4",
    defaultName: "logic-",
    sku: "Consumption",
    cost: 5,
    skuField: "plan",
    costMap: { Consumption: 5, Standard: 180 },
    defaults: { plan: "Consumption", trigger: "When a HTTP request is received", state: "Enabled" },
    fields: [
      { key: "plan", kind: "select", options: ["Consumption", "Standard"] },
      { key: "trigger", kind: "select", options: ["When a HTTP request is received", "Recurrence", "When a blob is added", "When a message is received in a queue"] },
      { key: "state", kind: "select", options: ["Enabled", "Disabled"] },
    ],
  },
  {
    type: "Microsoft.DocumentDB/databaseAccounts",
    key: "cosmos",
    category: "databases",
    icon: "cosmos",
    color: "#0078d4",
    defaultName: "cosmos-",
    sku: "Provisioned",
    cost: 24,
    skuField: "capacityMode",
    costFn: (p) => {
      if (p.capacityMode === "Serverless") return 5;
      const containers = Array.isArray(p.containers) ? p.containers : [];
      const ru = containers.reduce((sum, item) => sum + Number(item.throughput || 400), 0) || 400;
      const regions = 1 + (Array.isArray(p.regions) ? p.regions.length : 0);
      return Math.round((ru / 100) * 5.84 * regions * 100) / 100;
    },
    defaults: { api: "NoSQL", capacityMode: "Provisioned", consistency: "Session", multiRegionWrites: false, backupPolicy: "Periodic", publicNetworkAccess: true },
    fields: [
      { key: "api", kind: "select", options: ["NoSQL", "MongoDB", "Cassandra", "Gremlin", "Table", "PostgreSQL"] },
      { key: "capacityMode", kind: "select", options: ["Provisioned", "Serverless"] },
      { key: "consistency", kind: "select", options: ["Strong", "Bounded Staleness", "Session", "Consistent Prefix", "Eventual"] },
      { key: "multiRegionWrites", kind: "toggle" },
      { key: "backupPolicy", kind: "select", options: ["Periodic", "Continuous (7 days)", "Continuous (30 days)"] },
      { key: "publicNetworkAccess", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.DBforPostgreSQL/flexibleServers",
    key: "postgres",
    category: "databases",
    icon: "database",
    color: "#336791",
    defaultName: "psql-",
    sku: "GeneralPurpose",
    cost: 140,
    skuField: "tier",
    costMap: { Burstable: 15, GeneralPurpose: 140, MemoryOptimized: 260 },
    costFn: (p) => {
      const base = { Burstable: 15, GeneralPurpose: 140, MemoryOptimized: 260 }[p.tier] ?? 140;
      return base * (p.highAvailability ? 2 : 1) + Number(p.storageGb || 128) * 0.115;
    },
    defaults: { version: "16", tier: "GeneralPurpose", adminLogin: "pgadmin", storageGb: 128, highAvailability: false, publicAccess: false },
    fields: [
      { key: "version", kind: "select", options: ["16", "15", "14", "13"] },
      { key: "tier", kind: "select", options: ["Burstable", "GeneralPurpose", "MemoryOptimized"] },
      { key: "adminLogin", kind: "text" },
      { key: "storageGb", kind: "number" },
      { key: "highAvailability", kind: "toggle" },
      { key: "publicAccess", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Cache/redis",
    key: "redis",
    category: "databases",
    icon: "bolt",
    color: "#d13438",
    defaultName: "redis-",
    sku: "Standard",
    cost: 40,
    skuField: "skuName",
    costMap: { Basic: 16, Standard: 40, Premium: 400 },
    defaults: { skuName: "Standard", capacity: "C1", nonSslPort: false, minTls: "1.2" },
    fields: [
      { key: "skuName", kind: "select", options: ["Basic", "Standard", "Premium"] },
      { key: "capacity", kind: "select", options: ["C0", "C1", "C2", "C3", "P1", "P2"] },
      { key: "nonSslPort", kind: "toggle" },
      { key: "minTls", kind: "select", options: ["1.2", "1.0"] },
    ],
  },
  {
    type: "Microsoft.Network/loadBalancers",
    key: "lb",
    category: "networking",
    icon: "loadbalancer",
    color: "#0078d4",
    defaultName: "lb-",
    sku: "Standard",
    cost: 18,
    skuField: "skuName",
    costMap: { Basic: 0, Standard: 18, Gateway: 25 },
    defaults: { skuName: "Standard", lbType: "Public", tierScope: "Regional" },
    fields: [
      { key: "skuName", kind: "select", options: ["Basic", "Standard", "Gateway"] },
      { key: "lbType", kind: "select", options: ["Public", "Internal"] },
      { key: "tierScope", kind: "select", options: ["Regional", "Global"] },
    ],
  },
  {
    type: "Microsoft.Network/applicationGateways",
    key: "appgw",
    category: "networking",
    icon: "gateway",
    color: "#0078d4",
    defaultName: "agw-",
    sku: "WAF_v2",
    cost: 320,
    skuField: "tier",
    costMap: { Standard_v2: 180, WAF_v2: 320 },
    defaults: { tier: "WAF_v2", minCapacity: 2, maxCapacity: 10, wafMode: "Prevention", http2: true, subnet: "vnet-hub/snet-agw" },
    fields: [
      { key: "tier", kind: "select", options: ["Standard_v2", "WAF_v2"] },
      { key: "minCapacity", kind: "number" },
      { key: "maxCapacity", kind: "number" },
      { key: "wafMode", kind: "select", options: ["Prevention", "Detection", "Disabled"] },
      { key: "http2", kind: "toggle" },
      { key: "subnet", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Network/azureFirewalls",
    key: "firewall",
    category: "networking",
    icon: "firewall",
    color: "#d13438",
    defaultName: "afw-",
    sku: "Standard",
    cost: 912,
    skuField: "tier",
    costMap: { Basic: 290, Standard: 912, Premium: 1280 },
    defaults: { tier: "Standard", threatIntel: "Alert", vnet: "vnet-hub", dnsProxy: true },
    fields: [
      { key: "tier", kind: "select", options: ["Basic", "Standard", "Premium"] },
      { key: "threatIntel", kind: "select", options: ["Off", "Alert", "Alert and deny"] },
      { key: "vnet", kind: "text" },
      { key: "dnsProxy", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Network/bastionHosts",
    key: "bastion",
    category: "networking",
    icon: "lock",
    color: "#0078d4",
    defaultName: "bas-",
    sku: "Standard",
    cost: 210,
    skuField: "tier",
    costMap: { Developer: 0, Basic: 140, Standard: 210, Premium: 320 },
    defaults: { tier: "Standard", vnet: "vnet-hub", scaleUnits: 2, nativeClient: true },
    fields: [
      { key: "tier", kind: "select", options: ["Developer", "Basic", "Standard", "Premium"] },
      { key: "vnet", kind: "text" },
      { key: "scaleUnits", kind: "number" },
      { key: "nativeClient", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Network/virtualNetworkGateways",
    key: "vpngw",
    category: "networking",
    icon: "gateway",
    color: "#0078d4",
    defaultName: "vgw-",
    sku: "VpnGw1",
    cost: 140,
    skuField: "gatewaySku",
    costMap: { Basic: 27, VpnGw1: 140, VpnGw2: 360, VpnGw3: 920, ErGw1AZ: 270 },
    defaults: { gatewayType: "Vpn", vpnType: "RouteBased", gatewaySku: "VpnGw1", activeActive: false, bgp: false, vnet: "vnet-hub" },
    fields: [
      { key: "gatewayType", kind: "select", options: ["Vpn", "ExpressRoute"] },
      { key: "vpnType", kind: "select", options: ["RouteBased", "PolicyBased"] },
      { key: "gatewaySku", kind: "select", options: ["Basic", "VpnGw1", "VpnGw2", "VpnGw3", "ErGw1AZ"] },
      { key: "activeActive", kind: "toggle" },
      { key: "bgp", kind: "toggle" },
      { key: "vnet", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Network/privateEndpoints",
    key: "privateendpoint",
    category: "networking",
    icon: "link",
    color: "#0078d4",
    defaultName: "pe-",
    sku: "—",
    cost: 7.3,
    defaults: { targetResource: "stprodcontoso01", subResource: "blob", subnet: "vnet-hub/snet-pe", privateDnsIntegration: true },
    fields: [
      { key: "targetResource", kind: "text" },
      { key: "subResource", kind: "select", options: ["blob", "file", "vault", "sqlServer", "sites", "registry", "Sql"] },
      { key: "subnet", kind: "text" },
      { key: "privateDnsIntegration", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Network/dnsZones",
    key: "dnszone",
    category: "networking",
    icon: "dns",
    color: "#0078d4",
    defaultName: "",
    sku: "—",
    cost: 1,
    defaults: { zoneType: "Public" },
    fields: [{ key: "zoneType", kind: "select", options: ["Public", "Private"] }],
  },
  {
    type: "Microsoft.Cdn/profiles",
    key: "frontdoor",
    category: "networking",
    icon: "globe",
    color: "#0078d4",
    defaultName: "afd-",
    sku: "Standard_AzureFrontDoor",
    cost: 35,
    skuField: "tier",
    costMap: { Standard_AzureFrontDoor: 35, Premium_AzureFrontDoor: 330 },
    defaults: { tier: "Standard_AzureFrontDoor", wafPolicy: false },
    fields: [
      { key: "tier", kind: "select", options: ["Standard_AzureFrontDoor", "Premium_AzureFrontDoor"] },
      { key: "wafPolicy", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.RecoveryServices/vaults",
    key: "rsv",
    category: "security",
    icon: "backup",
    color: "#107c10",
    defaultName: "rsv-",
    sku: "Standard",
    cost: 10,
    costFn: (p) => 10 + 10 * (Array.isArray(p.backupItems) ? p.backupItems.length : 0),
    defaults: { redundancy: "GeoRedundant", softDelete: true, crossRegionRestore: false, immutability: "Disabled" },
    fields: [
      { key: "redundancy", kind: "select", options: ["LocallyRedundant", "ZoneRedundant", "GeoRedundant"] },
      { key: "softDelete", kind: "toggle" },
      { key: "crossRegionRestore", kind: "toggle" },
      { key: "immutability", kind: "select", options: ["Disabled", "Unlocked", "Locked"] },
    ],
  },
  {
    type: "Microsoft.ServiceBus/namespaces",
    key: "servicebus",
    category: "integration",
    icon: "queue",
    color: "#0078d4",
    defaultName: "sb-",
    sku: "Standard",
    cost: 10,
    skuField: "skuName",
    costMap: { Basic: 0.05, Standard: 10, Premium: 677 },
    defaults: { skuName: "Standard", minTls: "1.2", localAuth: true },
    fields: [
      { key: "skuName", kind: "select", options: ["Basic", "Standard", "Premium"] },
      { key: "minTls", kind: "select", options: ["1.2", "1.1", "1.0"] },
      { key: "localAuth", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.EventHub/namespaces",
    key: "eventhub",
    category: "integration",
    icon: "bolt",
    color: "#0078d4",
    defaultName: "evhns-",
    sku: "Standard",
    cost: 22,
    skuField: "skuName",
    costFn: (p) => ({ Basic: 11, Standard: 22, Premium: 870 }[p.skuName] ?? 22) * Math.max(1, Number(p.throughputUnits || 1)),
    defaults: { skuName: "Standard", throughputUnits: 1, autoInflate: false, kafka: true },
    fields: [
      { key: "skuName", kind: "select", options: ["Basic", "Standard", "Premium"] },
      { key: "throughputUnits", kind: "number" },
      { key: "autoInflate", kind: "toggle" },
      { key: "kafka", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.ApiManagement/service",
    key: "apim",
    category: "integration",
    icon: "gateway",
    color: "#5c2d91",
    defaultName: "apim-",
    sku: "Developer",
    cost: 50,
    skuField: "skuName",
    costMap: { Consumption: 4, Developer: 50, Basic: 150, Standard: 700, Premium: 2800 },
    defaults: { skuName: "Developer", publisherEmail: "admin@contoso.com", vnetMode: "None" },
    fields: [
      { key: "skuName", kind: "select", options: ["Consumption", "Developer", "Basic", "Standard", "Premium"] },
      { key: "publisherEmail", kind: "text" },
      { key: "vnetMode", kind: "select", options: ["None", "External", "Internal"] },
    ],
  },
  {
    type: "Microsoft.DataFactory/factories",
    key: "datafactory",
    category: "analytics",
    icon: "workflow",
    color: "#0078d4",
    defaultName: "adf-",
    sku: "—",
    cost: 15,
    defaults: { gitIntegration: false, managedVnet: true, publicNetworkAccess: true },
    fields: [
      { key: "gitIntegration", kind: "toggle" },
      { key: "managedVnet", kind: "toggle" },
      { key: "publicNetworkAccess", kind: "toggle" },
    ],
  },
  ...NEW_TYPES_V3,
];

/* ------------------------------------------------------------------ */
/* Validación de colecciones                                           */
/* ------------------------------------------------------------------ */

function validIp(value) {
  return /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.test(String(value || "")) &&
    String(value).split(".").every((n) => Number(n) <= 255);
}

// Devuelve null si es válido, o { code, collection, message: {es, en} }.
export function validateCollections(definition, properties, context = {}) {
  const collections = COLLECTIONS[definition?.key] || [];
  for (const collection of collections) {
    const rows = properties?.[collection.key];
    if (rows == null) continue;
    if (!Array.isArray(rows)) return err(collection, "Formato inválido", "Invalid format");
    const seen = new Set();
    for (const row of rows) {
      for (const column of collection.columns) {
        const value = row?.[column.key];
        if (column.required && (value == null || String(value).trim() === "")) {
          return err(collection, `«${column.l[0]}» es obligatorio`, `«${column.l[1]}» is required`);
        }
        if (value == null || value === "") continue;
        if (column.kind === "number") {
          const n = Number(value);
          if (!Number.isFinite(n)) return err(collection, `«${column.l[0]}» debe ser numérico`, `«${column.l[1]}» must be a number`);
          if (column.min != null && n < column.min) return err(collection, `«${column.l[0]}» mínimo ${column.min}`, `«${column.l[1]}» minimum is ${column.min}`);
          if (column.max != null && n > column.max) return err(collection, `«${column.l[0]}» máximo ${column.max}`, `«${column.l[1]}» maximum is ${column.max}`);
        }
        if (column.kind === "ip" && !validIp(value)) return err(collection, `IP no válida: ${value}`, `Invalid IP: ${value}`);
        if (column.kind === "cidr") {
          const parsed = parseCidr(value);
          if (!parsed) return err(collection, `CIDR no válido: ${value}`, `Invalid CIDR: ${value}`);
          if (!parsed.aligned) return err(collection, `${value} no está alineado a su máscara`, `${value} is not aligned to its prefix length`);
        }
        if (column.pattern && column.kind !== "number" && !new RegExp(column.pattern).test(String(value))) {
          return err(collection, `Valor no válido para «${column.l[0]}»: ${value}`, `Invalid value for «${column.l[1]}»: ${value}`);
        }
      }
      if (collection.uniqueBy) {
        const k = collection.uniqueBy.map((field) => String(row?.[field] ?? "").toLowerCase()).join(" / ");
        if (seen.has(k)) return err(collection, `Elemento duplicado: ${k}`, `Duplicate item: ${k}`);
        seen.add(k);
        continue;
      }
      const uniqueKey = definition.key === "nsg" ? `${row.direction}:${row.priority}` : String(row.name || "").toLowerCase();
      const nameKey = String(row.name || "").toLowerCase();
      if (definition.key === "nsg") {
        if (seen.has(uniqueKey)) return err(collection, `Prioridad ${row.priority} duplicada (${row.direction})`, `Duplicate priority ${row.priority} (${row.direction})`);
        if (seen.has(`n:${nameKey}`)) return err(collection, `Nombre duplicado: ${row.name}`, `Duplicate name: ${row.name}`);
        seen.add(uniqueKey);
        seen.add(`n:${nameKey}`);
      } else if (definition.key === "cosmos" && collection.key === "containers") {
        const k = `${row.database}/${row.name}`.toLowerCase();
        if (seen.has(k)) return err(collection, `Contenedor duplicado: ${k}`, `Duplicate container: ${k}`);
        seen.add(k);
      } else {
        if (seen.has(nameKey)) return err(collection, `Nombre duplicado: ${row.name}`, `Duplicate name: ${row.name}`);
        seen.add(nameKey);
      }
    }
  }

  // Reglas específicas de red virtual.
  if (definition?.key === "vnet") {
    const spaces = splitAddressSpaces(properties.addressSpace);
    for (const space of spaces) {
      if (!parseCidr(space)) return { code: "validation", message: { es: `Espacio de direcciones no válido: ${space}`, en: `Invalid address space: ${space}` } };
    }
    const subnets = Array.isArray(properties.subnetList) ? properties.subnetList : [];
    for (let i = 0; i < subnets.length; i += 1) {
      const s = subnets[i];
      if (!spaces.some((space) => cidrContains(space, s.prefix))) {
        return {
          code: "validation",
          message: {
            es: `La subred ${s.name} (${s.prefix}) no está dentro del espacio de direcciones ${spaces.join(", ")}`,
            en: `Subnet ${s.name} (${s.prefix}) is not within the address space ${spaces.join(", ")}`,
          },
        };
      }
      if (Number(String(s.prefix).split("/")[1]) > 29) {
        return { code: "validation", message: { es: "La subred más pequeña admitida en Azure es /29", en: "The smallest supported Azure subnet is /29" } };
      }
      for (let j = 0; j < i; j += 1) {
        if (cidrOverlaps(subnets[j].prefix, s.prefix)) {
          return {
            code: "validation",
            message: {
              es: `La subred ${s.name} (${s.prefix}) se superpone con ${subnets[j].name} (${subnets[j].prefix})`,
              en: `Subnet ${s.name} (${s.prefix}) overlaps with ${subnets[j].name} (${subnets[j].prefix})`,
            },
          };
        }
      }
      if (s.name === "GatewaySubnet" && s.nsg) {
        return { code: "validation", message: { es: "GatewaySubnet no admite un NSG asociado", en: "GatewaySubnet does not support an associated NSG" } };
      }
    }
    const peerings = Array.isArray(properties.peerings) ? properties.peerings : [];
    const others = context.vnets || [];
    for (const peering of peerings) {
      const remote = others.find((v) => v.name.toLowerCase() === String(peering.remoteVnet || "").toLowerCase());
      if (!remote) {
        return { code: "validation", message: { es: `No existe la red virtual remota «${peering.remoteVnet}»`, en: `Remote virtual network «${peering.remoteVnet}» was not found` } };
      }
      if (remote.id === context.selfId) {
        return { code: "validation", message: { es: "Una red virtual no puede emparejarse consigo misma", en: "A virtual network cannot be peered with itself" } };
      }
      const remoteSpaces = splitAddressSpaces(remote.addressSpace);
      for (const a of spaces) {
        for (const b of remoteSpaces) {
          if (cidrOverlaps(a, b)) {
            return {
              code: "validation",
              message: {
                es: `No se puede emparejar: el espacio ${a} se superpone con ${b} de ${remote.name}`,
                en: `Cannot peer: address space ${a} overlaps ${b} in ${remote.name}`,
              },
            };
          }
        }
      }
    }
  }
  return validateV3(definition, properties || {}, context);
}

function err(collection, es, en) {
  return { code: "validation", collection: collection.key, message: { es: `${collection.l[0]}: ${es}`, en: `${collection.l[1]}: ${en}` } };
}
