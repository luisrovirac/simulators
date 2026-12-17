// Etapa 3 del catálogo: servicios y capacidades exigidos en puestos Cloud / DevOps / Data (ver
// docs/forUpdateAwsAndImprovements.md): Databricks (Unity Catalog, Asset Bundles, MLflow), Azure ML,
// App Configuration, Entra ID (registros de aplicaciones, service principals, credenciales federadas OIDC,
// grupos), ADLS Gen2 (HNS + ACL), Durable Functions, Event Hubs (consumer groups, Capture, Kafka),
// Azure Monitor (availability tests, DCR, action groups, Managed Prometheus, Managed Grafana),
// Azure SQL (failover groups, retención de copias), MySQL flexible, complementos de AKS, ARO,
// Azure DevOps (+ migración a GitHub Enterprise), NAT Gateway, Local Network Gateway, ExpressRoute,
// Backup vault (Backup for AKS) y Site Recovery.
//
// Se integra desde catalog-ext.js (COLLECTIONS_V3, NEW_TYPES_V3, validateV3) y catalog.js (FIELD_EXTENSIONS).

import { cidrOverlaps, parseCidr } from "./network.js";

const VM_PRICES = {
  Standard_B2s: 38,
  Standard_D2s_v3: 70,
  Standard_D4s_v3: 140,
  Standard_D8s_v3: 280,
  Standard_D16s_v3: 560,
  Standard_E4s_v3: 180,
  Standard_E8s_v3: 365,
  Standard_DS3_v2: 214,
  Standard_NC6s_v3: 620,
  Standard_NC4as_T4_v3: 385,
};
const priceOfVm = (size) => VM_PRICES[size] ?? 140;
const DBX_NODE_TYPES = ["Standard_DS3_v2", "Standard_D4s_v3", "Standard_D8s_v3", "Standard_E8s_v3", "Standard_NC4as_T4_v3"];
const ML_SIZES = ["Standard_DS3_v2", "Standard_D4s_v3", "Standard_E4s_v3", "Standard_NC4as_T4_v3", "Standard_NC6s_v3"];

export const EXTRA_CATEGORIES_V3 = [
  { id: "aiml", icon: "flask", color: "#8764b8" },
  { id: "devops", icon: "infinity", color: "#0078d4" },
];

// l: [es, en]
const c = (key, l, kind = "text", extra = {}) => ({ key, l, kind, ...extra });
const n = (rows) => (Array.isArray(rows) ? rows : []);

const ROLE_OPTIONS = [
  "Owner",
  "Contributor",
  "Reader",
  "User Access Administrator",
  "AcrPush",
  "AcrPull",
  "Key Vault Secrets User",
  "Key Vault Secrets Officer",
  "Storage Blob Data Contributor",
  "Storage Blob Data Reader",
  "Azure Kubernetes Service Cluster User Role",
  "Azure Kubernetes Service RBAC Writer",
  "App Configuration Data Reader",
  "Azure Event Hubs Data Sender",
  "Azure Event Hubs Data Receiver",
  "Monitoring Metrics Publisher",
];

const FEDERATED_COLUMNS = [
  c("name", ["Nombre", "Name"], "text", { required: true, pattern: "^[A-Za-z0-9][A-Za-z0-9_-]{0,119}$" }),
  c("scenario", ["Escenario", "Scenario"], "select", {
    options: ["GitHub Actions", "Kubernetes (AKS workload identity)", "Azure DevOps (service connection)", "Other issuer"],
  }),
  c("issuer", ["Emisor (issuer)", "Issuer"], "text", { required: true, placeholder: "https://token.actions.githubusercontent.com" }),
  c("subject", ["Identificador de sujeto (sub)", "Subject identifier (sub)"], "text", { required: true, placeholder: "repo:contoso/web:ref:refs/heads/main" }),
  c("audience", ["Audiencia", "Audience"], "text", { default: "api://AzureADTokenExchange" }),
];

const ROLE_ASSIGNMENT_COLLECTION = {
  key: "roleAssignments",
  l: ["Asignaciones de roles de Azure (RBAC)", "Azure role assignments (RBAC)"],
  icon: "users",
  uniqueBy: ["name", "scope"],
  columns: [
    c("name", ["Rol", "Role"], "select", { required: true, options: ROLE_OPTIONS }),
    c("scope", ["Ámbito", "Scope"], "text", { required: true, placeholder: "/subscriptions/…/resourceGroups/rg-web-prod" }),
  ],
};

/* ------------------------------------------------------------------ */
/* Campos nuevos en tipos existentes                                   */
/* ------------------------------------------------------------------ */

export const FIELD_EXTENSIONS = {
  storage: {
    defaults: { isHnsEnabled: false, sftp: false, nfsV3: false, minTls: "TLS1_2", allowSharedKeyAccess: true },
    fields: [
      { key: "isHnsEnabled", kind: "toggle" },
      { key: "sftp", kind: "toggle" },
      { key: "nfsV3", kind: "toggle" },
      { key: "minTls", kind: "select", options: ["TLS1_2", "TLS1_1", "TLS1_0"] },
      { key: "allowSharedKeyAccess", kind: "toggle" },
    ],
  },
  sql: {
    defaults: { entraAdmin: "grp-sql-admins", entraOnlyAuth: false, minTls: "1.2", publicNetworkAccess: true, auditing: true, defenderForSql: false },
    fields: [
      { key: "entraAdmin", kind: "text" },
      { key: "entraOnlyAuth", kind: "toggle" },
      { key: "minTls", kind: "select", options: ["1.2", "1.3", "1.1", "1.0"] },
      { key: "publicNetworkAccess", kind: "toggle" },
      { key: "auditing", kind: "toggle" },
      { key: "defenderForSql", kind: "toggle" },
    ],
  },
  aks: {
    defaults: {
      upgradeChannel: "patch",
      nodeOsUpgradeChannel: "NodeImage",
      oidcIssuer: false,
      workloadIdentity: false,
      networkPolicy: "none",
      keyVaultSecretsProvider: false,
      istioServiceMesh: false,
      azurePolicy: false,
      defenderForContainers: false,
      managedPrometheus: false,
      imageCleaner: false,
      disableLocalAccounts: false,
    },
    fields: [
      { key: "upgradeChannel", kind: "select", options: ["none", "patch", "stable", "rapid", "node-image"] },
      { key: "nodeOsUpgradeChannel", kind: "select", options: ["None", "Unmanaged", "NodeImage", "SecurityPatch"] },
      { key: "oidcIssuer", kind: "toggle" },
      { key: "workloadIdentity", kind: "toggle" },
      { key: "networkPolicy", kind: "select", options: ["none", "azure", "calico", "cilium"] },
      { key: "keyVaultSecretsProvider", kind: "toggle" },
      { key: "istioServiceMesh", kind: "toggle" },
      { key: "azurePolicy", kind: "toggle" },
      { key: "defenderForContainers", kind: "toggle" },
      { key: "managedPrometheus", kind: "toggle" },
      { key: "imageCleaner", kind: "toggle" },
      { key: "disableLocalAccounts", kind: "toggle" },
    ],
  },
  functionapp: {
    defaults: { durableBackend: "Azure Storage", taskHub: "DurableTaskHub" },
    fields: [
      { key: "durableBackend", kind: "select", options: ["Azure Storage", "Durable Task Scheduler", "MSSQL", "Netherite"] },
      { key: "taskHub", kind: "text" },
    ],
  },
  eventhub: {
    defaults: { zoneRedundant: true, localAuth: true, minTls: "1.2" },
    fields: [
      { key: "zoneRedundant", kind: "toggle" },
      { key: "localAuth", kind: "toggle" },
      { key: "minTls", kind: "select", options: ["1.2", "1.1", "1.0"] },
    ],
  },
  appinsights: {
    defaults: { ingestionMode: "Workspace-based", samplingPct: 100, localAuth: true },
    fields: [
      { key: "ingestionMode", kind: "select", options: ["Workspace-based", "Classic (retired)"] },
      { key: "samplingPct", kind: "number" },
      { key: "localAuth", kind: "toggle" },
    ],
  },
  keyvault: {
    defaults: { rbacAuthorization: true, publicNetworkAccess: true },
    fields: [
      { key: "rbacAuthorization", kind: "toggle" },
      { key: "publicNetworkAccess", kind: "toggle" },
    ],
  },
};

/* ------------------------------------------------------------------ */
/* Colecciones (plano de datos)                                        */
/* ------------------------------------------------------------------ */

export const COLLECTIONS_V3 = {
  // ADLS Gen2: ACL POSIX sobre los file systems (= contenedores con HNS).
  storage: [
    {
      key: "aclEntries",
      l: ["ACL de ADLS Gen2 (POSIX)", "ADLS Gen2 ACLs (POSIX)"],
      icon: "lock",
      uniqueBy: ["filesystem", "path", "principal", "defaultAcl"],
      columns: [
        c("filesystem", ["File system (contenedor)", "File system (container)"], "text", { required: true, placeholder: "raw" }),
        c("path", ["Ruta", "Path"], "text", { required: true, default: "/", pattern: "^/" }),
        c("principalType", ["Tipo", "Type"], "select", { options: ["group", "user", "servicePrincipal", "mask", "other"] }),
        c("principal", ["Entidad (objeto/nombre)", "Principal (object/name)"], "text", { required: true, placeholder: "grp-data-engineers" }),
        c("permissions", ["Permisos (rwx)", "Permissions (rwx)"], "text", { required: true, default: "r-x", pattern: "^[r-][w-][x-]$" }),
        c("defaultAcl", ["ACL predeterminada (herencia)", "Default ACL (inheritance)"], "toggle"),
      ],
    },
  ],
  identity: [
    { key: "federatedCredentials", l: ["Credenciales federadas (OIDC)", "Federated credentials (OIDC)"], icon: "link", columns: FEDERATED_COLUMNS },
    ROLE_ASSIGNMENT_COLLECTION,
  ],
  functionapp: [
    {
      key: "orchestrations",
      l: ["Durable Functions: instancias", "Durable Functions: instances"],
      icon: "workflow",
      columns: [
        c("name", ["Id. de instancia", "Instance ID"], "text", { required: true }),
        c("orchestrator", ["Orquestador", "Orchestrator"], "text", { required: true, placeholder: "OrderSaga" }),
        c("pattern", ["Patrón", "Pattern"], "select", {
          options: ["Function chaining", "Fan-out/fan-in", "Async HTTP APIs", "Monitor", "Human interaction", "Aggregator (entities)"],
        }),
        c("status", ["Estado", "Runtime status"], "select", { options: ["Running", "Completed", "Pending", "Failed", "Terminated", "Suspended", "ContinuedAsNew"] }),
        c("output", ["Salida / error", "Output / error"], "text"),
      ],
    },
  ],
  eventhub: [
    {
      key: "consumerGroups",
      l: ["Grupos de consumidores", "Consumer groups"],
      icon: "users",
      uniqueBy: ["hub", "name"],
      columns: [
        c("hub", ["Event Hub", "Event Hub"], "text", { required: true }),
        c("name", ["Grupo de consumidores", "Consumer group"], "text", { required: true, default: "$Default" }),
        c("userMetadata", ["Metadatos", "User metadata"], "text"),
      ],
    },
  ],
  appinsights: [
    {
      key: "availabilityTests",
      l: ["Pruebas de disponibilidad (checks sintéticos)", "Availability tests (synthetic checks)"],
      icon: "checkCircle",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("kind", ["Tipo", "Kind"], "select", { options: ["Standard", "Custom (TrackAvailability)", "URL ping (retired)"] }),
        c("url", ["URL", "URL"], "text", { required: true, placeholder: "https://app-contoso-web.azurewebsites.net/health", pattern: "^https?://" }),
        c("frequencySec", ["Frecuencia (s)", "Frequency (s)"], "select", { options: ["300", "600", "900"] }),
        c("locations", ["Ubicaciones de prueba", "Test locations"], "number", { min: 1, max: 16, default: 5 }),
        c("expectedStatus", ["Código esperado", "Expected status"], "number", { min: 100, max: 599, default: 200 }),
        c("sslCheck", ["Validar certificado TLS", "TLS certificate check"], "toggle", { default: true }),
        c("lastResult", ["Último resultado", "Last result"], "select", { options: ["Passed", "Failed", "Not run"] }),
      ],
    },
  ],
  loganalytics: [
    {
      key: "tables",
      l: ["Tablas (plan y retención)", "Tables (plan & retention)"],
      icon: "list",
      columns: [
        c("name", ["Tabla", "Table"], "text", { required: true, pattern: "^[A-Za-z][A-Za-z0-9_]*$" }),
        c("plan", ["Plan", "Plan"], "select", { options: ["Analytics", "Basic", "Auxiliary"] }),
        c("retentionDays", ["Retención interactiva (días)", "Interactive retention (days)"], "number", { min: 4, max: 730, default: 30 }),
        c("totalRetentionDays", ["Retención total (días)", "Total retention (days)"], "number", { min: 4, max: 4383, default: 90 }),
      ],
    },
  ],
  sql: [
    {
      key: "failoverGroups",
      l: ["Grupos de conmutación por error", "Failover groups"],
      icon: "refresh",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true, pattern: "^[a-z0-9][a-z0-9-]{0,61}[a-z0-9]$" }),
        c("partnerServer", ["Servidor asociado (secundario)", "Partner server (secondary)"], "text", { required: true, placeholder: "sql-contoso-dr" }),
        c("policy", ["Directiva de conmutación", "Failover policy"], "select", { options: ["Automatic", "Manual"] }),
        c("graceHours", ["Período de gracia (h)", "Grace period (h)"], "number", { min: 1, max: 24, default: 1 }),
        c("databases", ["Bases de datos (coma)", "Databases (comma)"], "text", { required: true, placeholder: "contosodb" }),
        c("role", ["Rol actual del servidor", "Current server role"], "select", { options: ["Primary", "Secondary"] }),
      ],
    },
    {
      key: "backupRetention",
      l: ["Copias de seguridad (PITR / LTR)", "Backups (PITR / LTR)"],
      icon: "backup",
      columns: [
        c("name", ["Base de datos", "Database"], "text", { required: true }),
        c("pitrDays", ["PITR (días)", "PITR (days)"], "number", { min: 1, max: 35, default: 7 }),
        c("diffHours", ["Diferencial cada (h)", "Differential every (h)"], "select", { options: ["12", "24"] }),
        c("ltrWeekly", ["LTR semanal", "LTR weekly"], "text", { default: "P4W", pattern: "^(P\\d+[DWMY]|None)$" }),
        c("ltrMonthly", ["LTR mensual", "LTR monthly"], "text", { default: "P12M", pattern: "^(P\\d+[DWMY]|None)$" }),
        c("ltrYearly", ["LTR anual", "LTR yearly"], "text", { default: "P5Y", pattern: "^(P\\d+[DWMY]|None)$" }),
        c("redundancy", ["Redundancia de copia", "Backup storage redundancy"], "select", { options: ["Geo", "GeoZone", "Zone", "Local"] }),
      ],
    },
  ],
  aks: [
    {
      key: "extensions",
      l: ["Extensiones de clúster", "Cluster extensions"],
      icon: "settings",
      columns: [
        c("name", ["Extensión", "Extension"], "select", {
          required: true,
          options: ["microsoft.flux", "microsoft.dataprotection.kubernetes", "microsoft.dapr", "microsoft.azureml.kubernetes", "microsoft.azuremonitor.containers", "microsoft.azure.argocd"],
        }),
        c("version", ["Versión", "Version"], "text", { default: "latest" }),
        c("state", ["Estado", "State"], "select", { options: ["Succeeded", "Installing", "Failed"] }),
      ],
    },
    {
      key: "fluxConfigurations",
      l: ["GitOps (Flux v2)", "GitOps (Flux v2)"],
      icon: "share",
      columns: [
        c("name", ["Configuración", "Configuration"], "text", { required: true, pattern: "^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$" }),
        c("namespace", ["Namespace", "Namespace"], "text", { default: "flux-system" }),
        c("scope", ["Ámbito", "Scope"], "select", { options: ["cluster", "namespace"] }),
        c("repoUrl", ["Repositorio Git", "Git repository"], "text", { required: true, placeholder: "https://github.com/contoso/gitops", pattern: "^(https://|ssh://git@|git@)" }),
        c("branch", ["Rama", "Branch"], "text", { default: "main" }),
        c("path", ["Ruta (kustomization)", "Path (kustomization)"], "text", { default: "./clusters/prod" }),
        c("syncIntervalMin", ["Intervalo de sincronización (min)", "Sync interval (min)"], "number", { min: 1, max: 1440, default: 10 }),
        c("compliance", ["Cumplimiento", "Compliance"], "select", { options: ["Compliant", "Non-Compliant", "Pending"] }),
      ],
    },
    {
      key: "serviceAccounts",
      l: ["Service accounts (workload identity)", "Service accounts (workload identity)"],
      icon: "key",
      uniqueBy: ["namespace", "name"],
      columns: [
        c("namespace", ["Namespace", "Namespace"], "text", { required: true }),
        c("name", ["ServiceAccount", "ServiceAccount"], "text", { required: true }),
        c("identity", ["Identidad administrada", "Managed identity"], "text", { placeholder: "id-contoso-deploy" }),
        c("clientId", ["azure.workload.identity/client-id", "azure.workload.identity/client-id"], "text"),
      ],
    },
  ],
  rsv: [
    {
      key: "replicatedItems",
      l: ["Site Recovery: elementos replicados", "Site Recovery: replicated items"],
      icon: "refresh",
      columns: [
        c("name", ["Máquina", "Machine"], "text", { required: true }),
        c("sourceRegion", ["Región de origen", "Source region"], "text", { required: true, default: "westeurope" }),
        c("targetRegion", ["Región de destino", "Target region"], "text", { required: true, default: "northeurope" }),
        c("rpoMinutes", ["RPO (min)", "RPO (min)"], "number", { min: 0, default: 5 }),
        c("health", ["Estado de replicación", "Replication health"], "select", { options: ["Healthy", "Warning", "Critical"] }),
        c("failoverState", ["Estado de conmutación", "Failover state"], "select", { options: ["Protected", "Failover initiated", "Failed over", "Failover committed", "Re-protected"] }),
        c("lastTestFailover", ["Última conmutación de prueba", "Last test failover"], "select", { options: ["Not done", "Succeeded", "Failed"] }),
      ],
    },
  ],

  /* ------------------------- Tipos nuevos ------------------------- */
  databricks: [
    {
      key: "clusters",
      l: ["Clústeres (cómputo)", "Clusters (compute)"],
      icon: "cpu",
      columns: [
        c("name", ["Clúster", "Cluster"], "text", { required: true }),
        c("runtime", ["Databricks Runtime", "Databricks Runtime"], "select", { options: ["15.4 LTS", "15.4 LTS ML", "14.3 LTS", "16.1", "13.3 LTS"] }),
        c("nodeType", ["Tipo de nodo", "Node type"], "select", { options: DBX_NODE_TYPES }),
        c("workers", ["Workers", "Workers"], "number", { min: 0, max: 200, default: 2 }),
        c("autoscaleMax", ["Autoescalado máx. (0 = no)", "Autoscale max (0 = off)"], "number", { min: 0, max: 400, default: 0 }),
        c("autoterminateMin", ["Autoterminación (min, 0 = nunca)", "Auto-termination (min, 0 = never)"], "number", { min: 0, max: 43200, default: 60 }),
        c("accessMode", ["Modo de acceso", "Access mode"], "select", { options: ["Single user", "Shared", "No isolation shared"] }),
        c("state", ["Estado", "State"], "select", { options: ["Terminated", "Running", "Pending", "Error"] }),
      ],
    },
    {
      key: "jobs",
      l: ["Lakeflow Jobs", "Lakeflow Jobs"],
      icon: "clock",
      columns: [
        c("name", ["Job", "Job"], "text", { required: true }),
        c("taskType", ["Tipo de tarea", "Task type"], "select", { options: ["Notebook", "Python wheel", "SQL", "DLT pipeline", "dbt", "Spark JAR"] }),
        c("compute", ["Cómputo", "Compute"], "text", { default: "Serverless", placeholder: "Serverless | job cluster | <cluster>" }),
        c("schedule", ["Programación (Quartz cron)", "Schedule (Quartz cron)"], "text", { placeholder: "0 0 2 * * ?" }),
        c("lastRun", ["Última ejecución", "Last run"], "select", { options: ["Succeeded", "Failed", "Running", "Never"] }),
      ],
    },
    {
      key: "catalogs",
      l: ["Unity Catalog (catálogos y esquemas)", "Unity Catalog (catalogs & schemas)"],
      icon: "database",
      uniqueBy: ["name", "schema"],
      columns: [
        c("name", ["Catálogo", "Catalog"], "text", { required: true, pattern: "^[a-z0-9_]+$" }),
        c("schema", ["Esquema", "Schema"], "text", { required: true, default: "default", pattern: "^[a-z0-9_]+$" }),
        c("catalogType", ["Tipo", "Type"], "select", { options: ["Managed", "External location", "Foreign (Lakehouse Federation)", "Delta Sharing"] }),
        c("storageRoot", ["Ubicación de almacenamiento", "Storage location"], "text", { placeholder: "abfss://unity-catalog@stdatalake.dfs.core.windows.net/" }),
        c("owner", ["Propietario", "Owner"], "text", { default: "grp-data-engineers" }),
        c("tables", ["Tablas", "Tables"], "number", { min: 0, default: 0 }),
      ],
    },
    {
      key: "secretScopes",
      l: ["Ámbitos de secretos", "Secret scopes"],
      icon: "lock",
      columns: [
        c("name", ["Ámbito", "Scope"], "text", { required: true }),
        c("backend", ["Back-end", "Backend"], "select", { options: ["Azure Key Vault", "Databricks"] }),
        c("keyVault", ["Key Vault", "Key Vault"], "text", { placeholder: "kv-contoso-prod" }),
      ],
    },
    {
      key: "bundles",
      l: ["Databricks Asset Bundles", "Databricks Asset Bundles"],
      icon: "box",
      uniqueBy: ["name", "target"],
      columns: [
        c("name", ["Bundle", "Bundle"], "text", { required: true }),
        c("target", ["Destino (target)", "Target"], "select", { options: ["dev", "staging", "prod"] }),
        c("mode", ["Modo", "Mode"], "select", { options: ["development", "production"] }),
        c("gitRef", ["Ref. Git", "Git ref"], "text", { default: "main" }),
        c("resources", ["Recursos (jobs/pipelines)", "Resources (jobs/pipelines)"], "number", { min: 0, default: 1 }),
        c("lastDeploy", ["Último despliegue", "Last deploy"], "select", { options: ["Succeeded", "Failed", "Never"] }),
      ],
    },
    {
      key: "experiments",
      l: ["MLflow: experimentos", "MLflow: experiments"],
      icon: "flask",
      columns: [
        c("name", ["Experimento", "Experiment"], "text", { required: true, placeholder: "/Shared/churn-model" }),
        c("runs", ["Ejecuciones", "Runs"], "number", { min: 0, default: 0 }),
        c("bestMetric", ["Mejor métrica", "Best metric"], "text", { placeholder: "val_auc=0.91" }),
      ],
    },
    {
      key: "registeredModels",
      l: ["MLflow: modelos registrados", "MLflow: registered models"],
      icon: "layers",
      uniqueBy: ["name", "version"],
      columns: [
        c("name", ["Modelo (catálogo.esquema.modelo)", "Model (catalog.schema.model)"], "text", { required: true, placeholder: "ml.churn.churn_model" }),
        c("version", ["Versión", "Version"], "number", { min: 1, default: 1 }),
        c("alias", ["Alias", "Alias"], "select", { options: ["champion", "challenger", "none"] }),
        c("flavor", ["Flavor", "Flavor"], "select", { options: ["sklearn", "xgboost", "pytorch", "transformers", "pyfunc", "langchain"] }),
      ],
    },
    {
      key: "servingEndpoints",
      l: ["Model Serving (endpoints)", "Model Serving (endpoints)"],
      icon: "globe",
      columns: [
        c("name", ["Endpoint", "Endpoint"], "text", { required: true }),
        c("model", ["Modelo servido", "Served model"], "text", { required: true, placeholder: "ml.churn.churn_model" }),
        c("version", ["Versión", "Version"], "number", { min: 1, default: 1 }),
        c("workloadSize", ["Tamaño de carga", "Workload size"], "select", { options: ["Small", "Medium", "Large"] }),
        c("scaleToZero", ["Escalar a cero", "Scale to zero"], "toggle", { default: true }),
        c("trafficPct", ["% tráfico", "Traffic %"], "number", { min: 0, max: 100, default: 100 }),
        c("state", ["Estado", "State"], "select", { options: ["Ready", "Updating", "Not ready"] }),
      ],
    },
  ],
  mlworkspace: [
    {
      key: "computes",
      l: ["Destinos de proceso", "Compute targets"],
      icon: "cpu",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("computeType", ["Tipo", "Type"], "select", { options: ["Compute instance", "Compute cluster", "Kubernetes (attached AKS)", "Serverless Spark"] }),
        c("vmSize", ["Tamaño de VM", "VM size"], "select", { options: ML_SIZES }),
        c("minNodes", ["Nodos mín.", "Min nodes"], "number", { min: 0, max: 100, default: 0 }),
        c("maxNodes", ["Nodos máx.", "Max nodes"], "number", { min: 1, max: 100, default: 4 }),
      ],
    },
    {
      key: "experiments",
      l: ["Trabajos / experimentos (MLflow)", "Jobs / experiments (MLflow)"],
      icon: "flask",
      columns: [
        c("name", ["Experimento", "Experiment"], "text", { required: true }),
        c("runs", ["Ejecuciones", "Runs"], "number", { min: 0, default: 0 }),
        c("bestMetric", ["Mejor métrica", "Best metric"], "text"),
      ],
    },
    {
      key: "models",
      l: ["Modelos registrados", "Registered models"],
      icon: "layers",
      uniqueBy: ["name", "version"],
      columns: [
        c("name", ["Modelo", "Model"], "text", { required: true }),
        c("version", ["Versión", "Version"], "number", { min: 1, default: 1 }),
        c("modelType", ["Tipo", "Type"], "select", { options: ["mlflow_model", "custom_model", "triton_model"] }),
      ],
    },
    {
      key: "onlineEndpoints",
      l: ["Endpoints en línea", "Online endpoints"],
      icon: "globe",
      uniqueBy: ["name", "deployment"],
      columns: [
        c("name", ["Endpoint", "Endpoint"], "text", { required: true }),
        c("deployment", ["Implementación", "Deployment"], "text", { required: true, default: "blue" }),
        c("model", ["Modelo:versión", "Model:version"], "text", { required: true, placeholder: "churn:1" }),
        c("instanceType", ["Tipo de instancia", "Instance type"], "select", { options: ML_SIZES }),
        c("instances", ["Instancias", "Instances"], "number", { min: 1, max: 20, default: 1 }),
        c("trafficPct", ["% tráfico", "Traffic %"], "number", { min: 0, max: 100, default: 100 }),
        c("authMode", ["Autenticación", "Auth mode"], "select", { options: ["key", "aml_token", "aad_token"] }),
      ],
    },
  ],
  appconfig: [
    {
      key: "keyValues",
      l: ["Explorador de configuración (key-values)", "Configuration explorer (key-values)"],
      icon: "settings",
      uniqueBy: ["name", "label"],
      columns: [
        c("name", ["Clave", "Key"], "text", { required: true, placeholder: "Orders:Api:BaseUrl" }),
        c("label", ["Etiqueta", "Label"], "text", { placeholder: "prod" }),
        c("value", ["Valor", "Value"], "text"),
        c("contentType", ["Tipo de contenido", "Content type"], "select", {
          options: ["text/plain", "application/json", "application/vnd.microsoft.appconfig.keyvaultref+json;charset=utf-8"],
        }),
        c("locked", ["Bloqueado (solo lectura)", "Locked (read-only)"], "toggle"),
      ],
    },
    {
      key: "featureFlags",
      l: ["Administrador de características (feature flags)", "Feature manager (feature flags)"],
      icon: "checkCircle",
      uniqueBy: ["name", "label"],
      columns: [
        c("name", ["Característica", "Feature"], "text", { required: true, pattern: "^[A-Za-z0-9._-]+$" }),
        c("label", ["Etiqueta", "Label"], "text"),
        c("enabled", ["Habilitada", "Enabled"], "toggle"),
        c("filter", ["Filtro", "Filter"], "select", { options: ["None", "Microsoft.Percentage", "Microsoft.Targeting", "Microsoft.TimeWindow"] }),
        c("filterValue", ["Parámetro del filtro", "Filter parameter"], "text", { placeholder: "50 | grp-beta | 2027-01-01/2027-02-01" }),
      ],
    },
    {
      key: "replicas",
      l: ["Réplicas geográficas", "Geo-replicas"],
      icon: "globe",
      columns: [c("name", ["Réplica", "Replica"], "text", { required: true }), c("location", ["Región", "Location"], "text", { required: true, default: "northeurope" })],
    },
  ],
  appreg: [
    {
      key: "clientSecrets",
      l: ["Secretos de cliente", "Client secrets"],
      icon: "key",
      columns: [
        c("name", ["Descripción", "Description"], "text", { required: true }),
        c("expires", ["Expira", "Expires"], "date", { required: true }),
        c("hint", ["Pista (3 primeros)", "Hint (first 3)"], "readonly"),
      ],
    },
    {
      key: "certificates",
      l: ["Certificados", "Certificates"],
      icon: "file",
      columns: [
        c("name", ["Descripción", "Description"], "text", { required: true }),
        c("thumbprint", ["Huella digital", "Thumbprint"], "text", { required: true, pattern: "^[A-Fa-f0-9]{40}$" }),
        c("expires", ["Expira", "Expires"], "date"),
      ],
    },
    { key: "federatedCredentials", l: ["Credenciales federadas (OIDC)", "Federated credentials (OIDC)"], icon: "link", columns: FEDERATED_COLUMNS },
    {
      key: "apiPermissions",
      l: ["Permisos de API", "API permissions"],
      icon: "shield",
      uniqueBy: ["api", "name"],
      columns: [
        c("api", ["API", "API"], "select", { options: ["Microsoft Graph", "Azure Service Management", "Azure Key Vault", "Azure Storage", "Azure DevOps", "Custom API"] }),
        c("name", ["Permiso", "Permission"], "text", { required: true, placeholder: "User.Read" }),
        c("permType", ["Tipo", "Type"], "select", { options: ["Delegated", "Application"] }),
        c("adminConsent", ["Consentimiento de administrador", "Admin consent granted"], "toggle"),
      ],
    },
    {
      key: "redirectUris",
      l: ["URI de redirección", "Redirect URIs"],
      icon: "arrowRight",
      columns: [
        c("name", ["URI", "URI"], "text", { required: true, placeholder: "https://app-contoso-web.azurewebsites.net/signin-oidc", pattern: "^(https://|http://localhost)" }),
        c("platform", ["Plataforma", "Platform"], "select", { options: ["Web", "SPA", "Public client / native"] }),
      ],
    },
    ROLE_ASSIGNMENT_COLLECTION,
  ],
  entragroup: [
    {
      key: "members",
      l: ["Miembros", "Members"],
      icon: "users",
      columns: [
        c("name", ["Miembro", "Member"], "text", { required: true, placeholder: "ana@contoso.onmicrosoft.com" }),
        c("memberType", ["Tipo", "Type"], "select", { options: ["User", "Group", "Service principal", "Managed identity", "Device"] }),
      ],
    },
    ROLE_ASSIGNMENT_COLLECTION,
  ],
  dcr: [
    {
      key: "dataSources",
      l: ["Orígenes de datos", "Data sources"],
      icon: "upload",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("sourceType", ["Tipo", "Type"], "select", {
          options: ["Performance counters", "Windows event logs", "Syslog", "Custom text logs", "IIS logs", "Prometheus metrics"],
        }),
        c("stream", ["Flujo (stream)", "Stream"], "select", {
          options: ["Microsoft-Perf", "Microsoft-InsightsMetrics", "Microsoft-Event", "Microsoft-Syslog", "Custom-Text_CL", "Microsoft-W3CIISLog", "Microsoft-PrometheusMetrics"],
        }),
        c("samplingSec", ["Muestreo (s)", "Sampling (s)"], "number", { min: 1, max: 1800, default: 60 }),
        c("filter", ["Filtro / XPath / facilidad", "Filter / XPath / facility"], "text", { placeholder: "System!*[System[(Level=1 or Level=2)]]" }),
      ],
    },
    {
      key: "associations",
      l: ["Recursos asociados", "Associated resources"],
      icon: "link",
      columns: [c("name", ["Recurso", "Resource"], "text", { required: true, placeholder: "vm-linux-01" })],
    },
  ],
  actiongroup: [
    {
      key: "receivers",
      l: ["Notificaciones y acciones", "Notifications & actions"],
      icon: "bell",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("receiverType", ["Tipo", "Type"], "select", {
          options: ["Email", "SMS", "Voice", "Azure app push", "Webhook", "Secure webhook", "Azure Function", "Logic App", "Automation Runbook", "ITSM", "Event Hub"],
        }),
        c("target", ["Destino", "Target"], "text", { required: true, placeholder: "oncall@contoso.com | https://hooks.example/… | func-x" }),
        c("commonAlertSchema", ["Esquema común de alertas", "Common alert schema"], "toggle", { default: true }),
      ],
    },
  ],
  monitorworkspace: [
    {
      key: "linkedClusters",
      l: ["Clústeres que envían métricas", "Clusters sending metrics"],
      icon: "kubernetes",
      columns: [
        c("name", ["Clúster (AKS/ARO)", "Cluster (AKS/ARO)"], "text", { required: true }),
        c("scrape", ["Configuración de scraping", "Scrape config"], "select", {
          options: ["Default targets", "Default + custom (ama-metrics-prometheus-config)", "Pod annotations"],
        }),
      ],
    },
    {
      key: "ruleGroups",
      l: ["Grupos de reglas de Prometheus", "Prometheus rule groups"],
      icon: "alertBell",
      columns: [
        c("name", ["Regla", "Rule"], "text", { required: true }),
        c("ruleType", ["Tipo", "Type"], "select", { options: ["Alert", "Recording"] }),
        c("expression", ["Expresión PromQL", "PromQL expression"], "text", {
          required: true,
          placeholder: "sum(rate(container_cpu_usage_seconds_total[5m])) by (namespace) > 4",
        }),
        c("forMin", ["Durante (min)", "For (min)"], "number", { min: 0, max: 1440, default: 5 }),
        c("severity", ["Severidad", "Severity"], "select", { options: ["Sev0", "Sev1", "Sev2", "Sev3", "Sev4"] }),
        c("actionGroup", ["Grupo de acciones", "Action group"], "text", { placeholder: "ag-oncall" }),
      ],
    },
  ],
  grafana: [
    {
      key: "dataSources",
      l: ["Orígenes de datos", "Data sources"],
      icon: "database",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("dsType", ["Tipo", "Type"], "select", {
          options: ["Azure Monitor", "Azure Managed Prometheus", "Azure Data Explorer", "Loki", "Tempo", "Elasticsearch", "OpenSearch", "PostgreSQL"],
        }),
        c("target", ["URL / recurso", "URL / resource"], "text", { placeholder: "amw-contoso-prod" }),
      ],
    },
    {
      key: "dashboards",
      l: ["Paneles", "Dashboards"],
      icon: "dashboard",
      columns: [
        c("name", ["Panel", "Dashboard"], "text", { required: true }),
        c("folder", ["Carpeta", "Folder"], "text", { default: "General" }),
        c("source", ["Origen", "Source"], "select", { options: ["Azure Monitor (built-in)", "grafana.com import", "Custom JSON", "Provisioned (GitOps)"] }),
      ],
    },
  ],
  mysql: [
    {
      key: "databases",
      l: ["Bases de datos", "Databases"],
      icon: "database",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("charset", ["Charset", "Charset"], "text", { default: "utf8mb4" }),
        c("collation", ["Intercalación", "Collation"], "text", { default: "utf8mb4_0900_ai_ci" }),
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
    {
      key: "serverParameters",
      l: ["Parámetros del servidor", "Server parameters"],
      icon: "settings",
      columns: [
        c("name", ["Parámetro", "Parameter"], "select", {
          required: true,
          options: ["require_secure_transport", "tls_version", "slow_query_log", "long_query_time", "max_connections", "innodb_buffer_pool_size", "time_zone", "binlog_expire_logs_seconds"],
        }),
        c("value", ["Valor", "Value"], "text", { required: true }),
      ],
    },
    {
      key: "readReplicas",
      l: ["Réplicas de lectura", "Read replicas"],
      icon: "layers",
      columns: [c("name", ["Réplica", "Replica"], "text", { required: true }), c("location", ["Región", "Location"], "text", { default: "northeurope" })],
    },
  ],
  aro: [
    {
      key: "machineSets",
      l: ["MachineSets (workers)", "MachineSets (workers)"],
      icon: "cpu",
      columns: [
        c("name", ["MachineSet", "MachineSet"], "text", { required: true }),
        c("vmSize", ["Tamaño de VM", "VM size"], "select", { options: ["Standard_D4s_v3", "Standard_D8s_v3", "Standard_D16s_v3", "Standard_E8s_v3"] }),
        c("replicas", ["Réplicas", "Replicas"], "number", { min: 0, max: 60, default: 1 }),
        c("zone", ["Zona", "Zone"], "select", { options: ["1", "2", "3"] }),
        c("role", ["Rol", "Role"], "select", { options: ["worker", "infra"] }),
      ],
    },
    {
      key: "operators",
      l: ["Operadores (OLM)", "Operators (OLM)"],
      icon: "box",
      columns: [
        c("name", ["Operador", "Operator"], "select", {
          required: true,
          options: [
            "Red Hat OpenShift GitOps",
            "Red Hat OpenShift Pipelines",
            "Red Hat OpenShift Service Mesh",
            "OpenShift Data Foundation",
            "Advanced Cluster Management",
            "Red Hat Quay",
            "OpenShift Logging",
            "cert-manager Operator",
            "Compliance Operator",
            "OADP (Velero)",
          ],
        }),
        c("channel", ["Canal", "Channel"], "text", { default: "stable" }),
        c("approval", ["Aprobación de InstallPlan", "InstallPlan approval"], "select", { options: ["Automatic", "Manual"] }),
        c("status", ["Estado (CSV)", "Status (CSV)"], "select", { options: ["Succeeded", "Installing", "UpgradePending", "Failed"] }),
      ],
    },
    {
      key: "projects",
      l: ["Proyectos (quotas y limits)", "Projects (quotas & limits)"],
      icon: "layers",
      columns: [
        c("name", ["Proyecto", "Project"], "text", { required: true, pattern: "^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$" }),
        c("cpuQuota", ["ResourceQuota CPU", "ResourceQuota CPU"], "number", { min: 0, default: 8 }),
        c("memQuotaGi", ["ResourceQuota memoria (Gi)", "ResourceQuota memory (Gi)"], "number", { min: 0, default: 16 }),
        c("limitRange", ["LimitRange", "LimitRange"], "toggle", { default: true }),
      ],
    },
  ],
  devopsorg: [
    {
      key: "projects",
      l: ["Proyectos", "Projects"],
      icon: "layers",
      columns: [
        c("name", ["Proyecto", "Project"], "text", { required: true }),
        c("process", ["Proceso", "Process"], "select", { options: ["Agile", "Scrum", "Basic", "CMMI"] }),
        c("visibility", ["Visibilidad", "Visibility"], "select", { options: ["Private", "Public"] }),
        c("versionControl", ["Control de versiones", "Version control"], "select", { options: ["Git", "TFVC"] }),
      ],
    },
    {
      key: "repos",
      l: ["Repos", "Repos"],
      icon: "share",
      uniqueBy: ["project", "name"],
      columns: [
        c("project", ["Proyecto", "Project"], "text", { required: true }),
        c("name", ["Repositorio", "Repository"], "text", { required: true }),
        c("defaultBranch", ["Rama predeterminada", "Default branch"], "text", { default: "main" }),
        c("branchPolicy", ["Directivas de rama (PR obligatoria)", "Branch policies (required PR)"], "toggle", { default: true }),
      ],
    },
    {
      key: "pipelines",
      l: ["Pipelines", "Pipelines"],
      icon: "rocket",
      uniqueBy: ["project", "name"],
      columns: [
        c("project", ["Proyecto", "Project"], "text", { required: true }),
        c("name", ["Pipeline", "Pipeline"], "text", { required: true }),
        c("kind", ["Tipo", "Kind"], "select", { options: ["YAML", "Classic build", "Classic release"] }),
        c("yamlPath", ["Ruta YAML", "YAML path"], "text", { default: "azure-pipelines.yml" }),
        c("agentPool", ["Grupo de agentes", "Agent pool"], "text", { default: "Azure Pipelines" }),
        c("lastRun", ["Última ejecución", "Last run"], "select", { options: ["Succeeded", "Failed", "Partially succeeded", "Canceled", "Never"] }),
      ],
    },
    {
      key: "serviceConnections",
      l: ["Conexiones de servicio", "Service connections"],
      icon: "link",
      uniqueBy: ["project", "name"],
      columns: [
        c("project", ["Proyecto", "Project"], "text", { required: true }),
        c("name", ["Conexión", "Connection"], "text", { required: true }),
        c("connType", ["Tipo", "Type"], "select", { options: ["Azure Resource Manager", "Docker Registry", "Kubernetes", "GitHub", "Generic", "SSH"] }),
        c("authScheme", ["Autenticación", "Authentication"], "select", {
          options: ["Workload identity federation", "Service principal (secret)", "Managed identity", "Service account token", "Basic", "Token"],
        }),
        c("scope", ["Ámbito / destino", "Scope / target"], "text", { placeholder: "/subscriptions/…/resourceGroups/rg-web-prod" }),
      ],
    },
    {
      key: "agentPools",
      l: ["Grupos de agentes", "Agent pools"],
      icon: "cpu",
      columns: [
        c("name", ["Grupo", "Pool"], "text", { required: true }),
        c("poolType", ["Tipo", "Type"], "select", { options: ["Microsoft-hosted", "Self-hosted", "Managed DevOps Pool", "Azure VM Scale Set"] }),
        c("agents", ["Agentes", "Agents"], "number", { min: 0, default: 1 }),
      ],
    },
    {
      key: "variableGroups",
      l: ["Grupos de variables (Library)", "Variable groups (Library)"],
      icon: "list",
      uniqueBy: ["project", "name"],
      columns: [
        c("project", ["Proyecto", "Project"], "text", { required: true }),
        c("name", ["Grupo", "Group"], "text", { required: true }),
        c("keyVault", ["Vinculado a Key Vault", "Linked Key Vault"], "text", { placeholder: "kv-contoso-prod" }),
        c("variables", ["Variables", "Variables"], "number", { min: 0, default: 0 }),
      ],
    },
    {
      key: "githubMigrations",
      l: ["Migración a GitHub Enterprise", "Migration to GitHub Enterprise"],
      icon: "move",
      uniqueBy: ["project", "name"],
      columns: [
        c("project", ["Proyecto", "Project"], "text", { required: true }),
        c("name", ["Repositorio", "Repository"], "text", { required: true }),
        c("targetOrg", ["Organización de GitHub", "GitHub organization"], "text", { required: true, placeholder: "contoso-enterprise" }),
        c("tool", ["Herramienta", "Tool"], "select", { options: ["GEI (gh ado2gh)", "GitHub Actions Importer", "Manual (git push --mirror)"] }),
        c("status", ["Estado", "Status"], "select", { options: ["Pending", "Queued", "In progress", "Succeeded", "Failed"] }),
      ],
    },
  ],
  natgw: [
    {
      key: "subnetAssociations",
      l: ["Subredes asociadas", "Associated subnets"],
      icon: "network",
      columns: [c("name", ["Red virtual / subred", "Virtual network / subnet"], "text", { required: true, placeholder: "vnet-hub/snet-web", pattern: "^[^/]+/[^/]+$" })],
    },
  ],
  ercircuit: [
    {
      key: "peerings",
      l: ["Emparejamientos", "Peerings"],
      icon: "link",
      columns: [
        c("name", ["Tipo", "Type"], "select", { required: true, options: ["AzurePrivatePeering", "MicrosoftPeering"] }),
        c("peerAsn", ["ASN del par", "Peer ASN"], "number", { min: 1, max: 4294967295, default: 65010 }),
        c("primarySubnet", ["Subred principal (/30)", "Primary subnet (/30)"], "cidr", { required: true, placeholder: "192.168.100.0/30" }),
        c("secondarySubnet", ["Subred secundaria (/30)", "Secondary subnet (/30)"], "cidr", { required: true, placeholder: "192.168.100.4/30" }),
        c("vlanId", ["VLAN ID", "VLAN ID"], "number", { min: 1, max: 4094, default: 100 }),
      ],
    },
  ],
  backupvault: [
    {
      key: "backupInstances",
      l: ["Instancias de copia de seguridad", "Backup instances"],
      icon: "save",
      columns: [
        c("name", ["Origen de datos", "Datasource"], "text", { required: true, placeholder: "aks-contoso-prod" }),
        c("datasourceType", ["Tipo", "Datasource type"], "select", {
          options: ["Azure Kubernetes Service", "Azure Blobs (operational)", "Azure Blobs (vaulted)", "Azure Disks", "Azure Database for PostgreSQL flexible", "Azure Database for MySQL flexible"],
        }),
        c("policy", ["Directiva", "Policy"], "text", { required: true }),
        c("status", ["Estado de protección", "Protection status"], "select", { options: ["Protection configured", "Configuring", "ProtectionError", "Stopped"] }),
      ],
    },
    {
      key: "policies",
      l: ["Directivas de copia de seguridad", "Backup policies"],
      icon: "clock",
      columns: [
        c("name", ["Nombre", "Name"], "text", { required: true }),
        c("datasourceType", ["Tipo de origen", "Datasource type"], "select", {
          options: ["Azure Kubernetes Service", "Azure Blobs (operational)", "Azure Blobs (vaulted)", "Azure Disks", "Azure Database for PostgreSQL flexible", "Azure Database for MySQL flexible"],
        }),
        c("everyHours", ["Frecuencia (h)", "Frequency (h)"], "select", { options: ["4", "6", "8", "12", "24"] }),
        c("retentionDays", ["Retención (días)", "Retention (days)"], "number", { min: 1, max: 3650, default: 7 }),
        c("tier", ["Nivel de almacén", "Datastore tier"], "select", { options: ["Operational", "Vault"] }),
      ],
    },
  ],
};

/* ------------------------------------------------------------------ */
/* Tipos nuevos                                                        */
/* ------------------------------------------------------------------ */

const DBU_RATE = { Standard: 0.4, Premium: 0.55, Trial: 0 };
const SERVING = { Small: 70, Medium: 280, Large: 1120 };

export const NEW_TYPES_V3 = [
  {
    type: "Microsoft.Databricks/workspaces",
    key: "databricks",
    category: "analytics",
    icon: "databricks",
    color: "#ff3621",
    defaultName: "dbw-",
    sku: "Premium",
    cost: 0,
    skuField: "pricingTier",
    costFn: (p) => {
      const rate = DBU_RATE[p.pricingTier] ?? 0.55;
      const clusters = n(p.clusters).reduce((sum, cl) => {
        if (cl.state === "Terminated") return sum + 0;
        const nodes = Number(cl.workers || 0) + 1;
        // Supone ~40 % del mes encendido: VM + DBU (0,75 DBU/h por nodo).
        return sum + nodes * (priceOfVm(cl.nodeType) * 0.4 + 292 * 0.75 * rate);
      }, 0);
      const serving = n(p.servingEndpoints).reduce((sum, ep) => sum + (SERVING[ep.workloadSize] ?? 70) * (ep.scaleToZero ? 0.4 : 1), 0);
      return Math.round((clusters + serving) * 100) / 100;
    },
    defaults: {
      pricingTier: "Premium",
      unityCatalog: true,
      metastore: "uc-metastore-westeurope",
      secureClusterConnectivity: true,
      vnetInjection: false,
      publicNetworkAccess: true,
      managedResourceGroup: "",
    },
    fields: [
      { key: "pricingTier", kind: "select", options: ["Premium", "Standard", "Trial"] },
      { key: "unityCatalog", kind: "toggle" },
      { key: "metastore", kind: "text" },
      { key: "secureClusterConnectivity", kind: "toggle" },
      { key: "vnetInjection", kind: "toggle" },
      { key: "publicNetworkAccess", kind: "toggle" },
      { key: "managedResourceGroup", kind: "text" },
    ],
  },
  {
    type: "Microsoft.MachineLearningServices/workspaces",
    key: "mlworkspace",
    category: "aiml",
    icon: "flask",
    color: "#8764b8",
    defaultName: "mlw-",
    sku: "Basic",
    cost: 0,
    costFn: (p) => {
      const computes = n(p.computes).reduce((s, cp) => {
        if (cp.computeType === "Compute instance") return s + priceOfVm(cp.vmSize) * 0.5;
        if (cp.computeType === "Compute cluster") return s + priceOfVm(cp.vmSize) * Number(cp.minNodes || 0);
        return s;
      }, 0);
      const endpoints = n(p.onlineEndpoints).reduce((s, ep) => s + priceOfVm(ep.instanceType) * Number(ep.instances || 1), 0);
      return Math.round((computes + endpoints) * 100) / 100;
    },
    defaults: {
      storageAccount: "stprodcontoso01",
      keyVault: "kv-contoso-prod",
      appInsights: "appi-contoso",
      containerRegistry: "acrcontoso",
      managedNetwork: "AllowOnlyApprovedOutbound",
      publicNetworkAccess: false,
    },
    fields: [
      { key: "storageAccount", kind: "text" },
      { key: "keyVault", kind: "text" },
      { key: "appInsights", kind: "text" },
      { key: "containerRegistry", kind: "text" },
      { key: "managedNetwork", kind: "select", options: ["Disabled", "AllowInternetOutbound", "AllowOnlyApprovedOutbound"] },
      { key: "publicNetworkAccess", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.AppConfiguration/configurationStores",
    key: "appconfig",
    category: "integration",
    icon: "sliders",
    color: "#0078d4",
    defaultName: "appcs-",
    sku: "Standard",
    cost: 36,
    skuField: "skuName",
    costFn: (p) => {
      const base = { Free: 0, Developer: 9, Standard: 36, Premium: 240 }[p.skuName] ?? 36;
      return base * (1 + n(p.replicas).length);
    },
    defaults: { skuName: "Standard", localAuth: false, publicNetworkAccess: true, softDeleteDays: 7, purgeProtection: true },
    fields: [
      { key: "skuName", kind: "select", options: ["Free", "Developer", "Standard", "Premium"] },
      { key: "localAuth", kind: "toggle" },
      { key: "publicNetworkAccess", kind: "toggle" },
      { key: "softDeleteDays", kind: "number" },
      { key: "purgeProtection", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Graph/applications",
    key: "appreg",
    category: "identity",
    icon: "entra",
    color: "#0078d4",
    defaultName: "app-reg-",
    sku: "—",
    cost: 0,
    defaults: { signInAudience: "AzureADMyOrg", appIdUri: "", servicePrincipal: true, assignmentRequired: false },
    fields: [
      { key: "signInAudience", kind: "select", options: ["AzureADMyOrg", "AzureADMultipleOrgs", "AzureADandPersonalMicrosoftAccount"] },
      { key: "appIdUri", kind: "text" },
      { key: "servicePrincipal", kind: "toggle" },
      { key: "assignmentRequired", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Graph/groups",
    key: "entragroup",
    category: "identity",
    icon: "users",
    color: "#0078d4",
    defaultName: "grp-",
    sku: "—",
    cost: 0,
    defaults: { groupType: "Security", membershipType: "Assigned", dynamicRule: "", roleAssignable: false },
    fields: [
      { key: "groupType", kind: "select", options: ["Security", "Microsoft 365"] },
      { key: "membershipType", kind: "select", options: ["Assigned", "Dynamic User", "Dynamic Device"] },
      { key: "dynamicRule", kind: "text" },
      { key: "roleAssignable", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Insights/dataCollectionRules",
    key: "dcr",
    category: "analytics",
    icon: "pulse",
    color: "#8764b8",
    defaultName: "dcr-",
    sku: "—",
    cost: 0,
    defaults: { platform: "Linux", destination: "log-contoso", transformKql: "source" },
    fields: [
      { key: "platform", kind: "select", options: ["Linux", "Windows", "All"] },
      { key: "destination", kind: "text" },
      { key: "transformKql", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Insights/actionGroups",
    key: "actiongroup",
    category: "analytics",
    icon: "alertBell",
    color: "#8764b8",
    defaultName: "ag-",
    sku: "—",
    cost: 0,
    costFn: (p) => Math.round(n(p.receivers).filter((r) => r.receiverType === "SMS" || r.receiverType === "Voice").length * 2 * 100) / 100,
    defaults: { shortName: "oncall", enabled: true },
    fields: [
      { key: "shortName", kind: "text" },
      { key: "enabled", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Monitor/accounts",
    key: "monitorworkspace",
    category: "analytics",
    icon: "pulse",
    color: "#e6522c",
    defaultName: "amw-",
    sku: "—",
    cost: 8,
    costFn: (p) => Math.round(((Number(p.samplesPerMonthM || 500) / 10) * 0.16 + n(p.ruleGroups).length * 0.5) * 100) / 100,
    defaults: { samplesPerMonthM: 500, publicNetworkAccess: true, retentionDays: 18 * 30 },
    fields: [
      { key: "samplesPerMonthM", kind: "number" },
      { key: "publicNetworkAccess", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Dashboard/grafana",
    key: "grafana",
    category: "analytics",
    icon: "chart",
    color: "#f46800",
    defaultName: "amg-",
    sku: "Standard",
    cost: 503,
    skuField: "skuName",
    costFn: (p) => (p.skuName === "Essential" ? 0 : 503 * (p.zoneRedundancy ? 1.25 : 1)),
    defaults: { skuName: "Standard", majorVersion: "11", zoneRedundancy: false, apiKeys: false, publicNetworkAccess: true },
    fields: [
      { key: "skuName", kind: "select", options: ["Essential", "Standard"] },
      { key: "majorVersion", kind: "select", options: ["11", "10"] },
      { key: "zoneRedundancy", kind: "toggle" },
      { key: "apiKeys", kind: "toggle" },
      { key: "publicNetworkAccess", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.DBforMySQL/flexibleServers",
    key: "mysql",
    category: "databases",
    icon: "database",
    color: "#00758f",
    defaultName: "mysql-",
    sku: "GeneralPurpose",
    cost: 130,
    skuField: "tier",
    costFn: (p) => {
      const base = { Burstable: 13, GeneralPurpose: 130, BusinessCritical: 250 }[p.tier] ?? 130;
      return Math.round((base * (p.highAvailability && p.highAvailability !== "Disabled" ? 2 : 1) + Number(p.storageGb || 64) * 0.115 + n(p.readReplicas).length * base) * 100) / 100;
    },
    defaults: { version: "8.0.21", tier: "GeneralPurpose", adminLogin: "mysqladmin", storageGb: 64, highAvailability: "Disabled", backupRetentionDays: 7, geoRedundantBackup: false, publicAccess: false },
    fields: [
      { key: "version", kind: "select", options: ["8.4", "8.0.21", "5.7"] },
      { key: "tier", kind: "select", options: ["Burstable", "GeneralPurpose", "BusinessCritical"] },
      { key: "adminLogin", kind: "text" },
      { key: "storageGb", kind: "number" },
      { key: "highAvailability", kind: "select", options: ["Disabled", "SameZone", "ZoneRedundant"] },
      { key: "backupRetentionDays", kind: "number" },
      { key: "geoRedundantBackup", kind: "toggle" },
      { key: "publicAccess", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.RedHatOpenShift/openShiftClusters",
    key: "aro",
    category: "containers",
    icon: "openshift",
    color: "#ee0000",
    defaultName: "aro-",
    sku: "—",
    cost: 2200,
    costFn: (p) => {
      const masters = 3 * priceOfVm(p.masterVmSize || "Standard_D8s_v3");
      const pools = n(p.machineSets).length
        ? n(p.machineSets).map((m) => ({ size: m.vmSize, count: Number(m.replicas || 0) }))
        : [{ size: p.workerVmSize, count: Number(p.workerCount || 3) }];
      // VM + tarifa de licencia de ARO por núcleo de worker (~ 0,171 USD/h por 4 vCPU).
      const workers = pools.reduce((s, pool) => s + pool.count * (priceOfVm(pool.size) + 125 * (priceOfVm(pool.size) / 140)), 0);
      return Math.round((masters + workers) * 100) / 100;
    },
    defaults: {
      version: "4.16.30",
      domain: "contoso-aro",
      masterVmSize: "Standard_D8s_v3",
      workerVmSize: "Standard_D4s_v3",
      workerCount: 3,
      apiVisibility: "Public",
      ingressVisibility: "Public",
      outboundType: "Loadbalancer",
      vnet: "vnet-aro",
      masterSubnet: "snet-master",
      workerSubnet: "snet-worker",
      fipsEnabled: false,
      encryptionAtHost: false,
      pullSecret: true,
    },
    fields: [
      { key: "version", kind: "select", options: ["4.17.27", "4.16.30", "4.15.35", "4.14.38"] },
      { key: "domain", kind: "text" },
      { key: "masterVmSize", kind: "select", options: ["Standard_D8s_v3", "Standard_D16s_v3", "Standard_E8s_v3"] },
      { key: "workerVmSize", kind: "select", options: ["Standard_D4s_v3", "Standard_D8s_v3", "Standard_D16s_v3", "Standard_E8s_v3"] },
      { key: "workerCount", kind: "number" },
      { key: "apiVisibility", kind: "select", options: ["Public", "Private"] },
      { key: "ingressVisibility", kind: "select", options: ["Public", "Private"] },
      { key: "outboundType", kind: "select", options: ["Loadbalancer", "UserDefinedRouting"] },
      { key: "vnet", kind: "text" },
      { key: "masterSubnet", kind: "text" },
      { key: "workerSubnet", kind: "text" },
      { key: "fipsEnabled", kind: "toggle" },
      { key: "encryptionAtHost", kind: "toggle" },
      { key: "pullSecret", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.VisualStudio/account",
    key: "devopsorg",
    category: "devops",
    icon: "infinity",
    color: "#0078d4",
    defaultName: "",
    sku: "—",
    cost: 0,
    costFn: (p) =>
      Math.max(0, Number(p.hostedParallelJobs || 1) - 1) * 40 +
      Math.max(0, Number(p.selfHostedParallelJobs || 1) - 1) * 15 +
      Math.max(0, Number(p.basicUsers || 5) - 5) * 6,
    defaults: { hostedParallelJobs: 1, selfHostedParallelJobs: 1, basicUsers: 5, entraConnected: true, githubEnterpriseOrg: "" },
    fields: [
      { key: "hostedParallelJobs", kind: "number" },
      { key: "selfHostedParallelJobs", kind: "number" },
      { key: "basicUsers", kind: "number" },
      { key: "entraConnected", kind: "toggle" },
      { key: "githubEnterpriseOrg", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Network/natGateways",
    key: "natgw",
    category: "networking",
    icon: "natgw",
    color: "#0078d4",
    defaultName: "ng-",
    sku: "Standard",
    cost: 32,
    costFn: (p) => Math.round((32.85 + 3.65 * Math.max(1, Number(p.publicIps || 1))) * 100) / 100,
    defaults: { idleTimeoutMin: 4, publicIps: 1, zone: "No zone" },
    fields: [
      { key: "idleTimeoutMin", kind: "number" },
      { key: "publicIps", kind: "number" },
      { key: "zone", kind: "select", options: ["No zone", "1", "2", "3"] },
    ],
  },
  {
    type: "Microsoft.Network/localNetworkGateways",
    key: "lng",
    category: "networking",
    icon: "location",
    color: "#0078d4",
    defaultName: "lng-",
    sku: "—",
    cost: 0,
    defaults: { gatewayIp: "83.44.10.1", addressPrefixes: "192.168.0.0/16", bgpAsn: 0, bgpPeerIp: "" },
    fields: [
      { key: "gatewayIp", kind: "text" },
      { key: "addressPrefixes", kind: "text" },
      { key: "bgpAsn", kind: "number" },
      { key: "bgpPeerIp", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Network/expressRouteCircuits",
    key: "ercircuit",
    category: "networking",
    icon: "link",
    color: "#0078d4",
    defaultName: "erc-",
    sku: "Standard_MeteredData",
    cost: 300,
    costFn: (p) => {
      const bw = Number(p.bandwidthMbps || 1000);
      const base = { 50: 55, 100: 100, 200: 180, 500: 300, 1000: 436, 2000: 810, 10000: 4800 }[bw] ?? 436;
      const unlimited = p.skuFamily === "UnlimitedData" ? 2.6 : 1;
      const tier = p.skuTier === "Premium" ? 1.5 : p.skuTier === "Local" ? 0.7 : 1;
      return Math.round(base * unlimited * tier * 100) / 100;
    },
    defaults: { provider: "Equinix", peeringLocation: "Madrid", bandwidthMbps: "1000", skuTier: "Standard", skuFamily: "MeteredData", providerStatus: "NotProvisioned", globalReach: false },
    fields: [
      { key: "provider", kind: "select", options: ["Equinix", "Megaport", "Colt", "Telefonica", "Orange", "AT&T NetBond"] },
      { key: "peeringLocation", kind: "select", options: ["Madrid", "Amsterdam", "London", "Frankfurt", "Paris", "Dublin"] },
      { key: "bandwidthMbps", kind: "select", options: ["50", "100", "200", "500", "1000", "2000", "10000"] },
      { key: "skuTier", kind: "select", options: ["Local", "Standard", "Premium"] },
      { key: "skuFamily", kind: "select", options: ["MeteredData", "UnlimitedData"] },
      { key: "providerStatus", kind: "select", options: ["NotProvisioned", "Provisioning", "Provisioned"] },
      { key: "globalReach", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.DataProtection/backupVaults",
    key: "backupvault",
    category: "security",
    icon: "backup",
    color: "#107c10",
    defaultName: "bvault-",
    sku: "—",
    cost: 5,
    costFn: (p) => 5 + 10 * n(p.backupInstances).length,
    defaults: { redundancy: "GeoRedundant", softDelete: true, crossRegionRestore: false, immutability: "Disabled" },
    fields: [
      { key: "redundancy", kind: "select", options: ["LocallyRedundant", "ZoneRedundant", "GeoRedundant"] },
      { key: "softDelete", kind: "toggle" },
      { key: "crossRegionRestore", kind: "toggle" },
      { key: "immutability", kind: "select", options: ["Disabled", "Unlocked", "Locked"] },
    ],
  },
];

/* ------------------------------------------------------------------ */
/* Validación específica (además de la genérica por columnas)          */
/* ------------------------------------------------------------------ */

const v = (es, en) => ({ code: "validation", message: { es, en } });
const minorOf = (version) => {
  const parts = String(version || "").split(".").map(Number);
  return parts.length >= 2 && parts.every(Number.isFinite) ? parts : null;
};
const names = (context, type) => (typeof context.lookup === "function" ? context.lookup(type) : null);
const hasName = (list, name) => list.some((r) => String(r.name).toLowerCase() === String(name || "").toLowerCase());
const validIpv4 = (value) =>
  /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.test(String(value || "")) && String(value).split(".").every((x) => Number(x) <= 255);
const GITHUB_ISSUER = "https://token.actions.githubusercontent.com";

function checkFederated(rows) {
  if (rows.length > 20) return v("Máximo 20 credenciales federadas por aplicación o identidad", "A maximum of 20 federated credentials is allowed per application or identity");
  const seen = new Set();
  for (const fc of rows) {
    if (!/^https:\/\//.test(String(fc.issuer || ""))) return v(`La credencial «${fc.name}»: el emisor debe ser una URL https`, `Credential «${fc.name}»: the issuer must be an https URL`);
    const pair = `${fc.issuer}|${fc.subject}`.toLowerCase();
    if (seen.has(pair)) return v(`Ya existe una credencial con el mismo emisor y sujeto (${fc.subject})`, `A credential with the same issuer and subject already exists (${fc.subject})`);
    seen.add(pair);
    if (fc.scenario === "GitHub Actions") {
      if (fc.issuer !== GITHUB_ISSUER) return v(`GitHub Actions usa el emisor ${GITHUB_ISSUER}`, `GitHub Actions uses the issuer ${GITHUB_ISSUER}`);
      if (!/^repo:[^/\s]+\/[^:\s]+:(ref:refs\/(heads|tags)\/\S+|environment:\S+|pull_request)$/.test(String(fc.subject || ""))) {
        return v(
          "Sujeto de GitHub no válido. Formatos: repo:org/repo:ref:refs/heads/main · repo:org/repo:environment:prod · repo:org/repo:pull_request",
          "Invalid GitHub subject. Formats: repo:org/repo:ref:refs/heads/main · repo:org/repo:environment:prod · repo:org/repo:pull_request"
        );
      }
    }
    if (fc.scenario === "Kubernetes (AKS workload identity)" && !/^system:serviceaccount:[a-z0-9-]+:[a-z0-9-]+$/.test(String(fc.subject || ""))) {
      return v("Sujeto de Kubernetes no válido: system:serviceaccount:<namespace>:<serviceaccount>", "Invalid Kubernetes subject: system:serviceaccount:<namespace>:<serviceaccount>");
    }
    if (fc.scenario === "Azure DevOps (service connection)" && !/^sc:\/\/[^/]+\/[^/]+\/[^/]+$/.test(String(fc.subject || ""))) {
      return v("Sujeto de Azure DevOps no válido: sc://<organización>/<proyecto>/<conexión>", "Invalid Azure DevOps subject: sc://<organization>/<project>/<connection>");
    }
    if (String(fc.audience || "api://AzureADTokenExchange") !== "api://AzureADTokenExchange") {
      return v("La audiencia recomendada (y la que esperan GitHub/AKS) es api://AzureADTokenExchange", "The recommended audience (expected by GitHub/AKS) is api://AzureADTokenExchange");
    }
  }
  return null;
}

function checkVersionUpgrade(prev, next, label) {
  const a = minorOf(prev);
  const b = minorOf(next);
  if (!a || !b || prev === next) return null;
  if (b[0] < a[0] || (b[0] === a[0] && b[1] < a[1]) || (b[0] === a[0] && b[1] === a[1] && (b[2] || 0) < (a[2] || 0))) {
    return v(`${label}: no se admite bajar de versión (${prev} → ${next})`, `${label}: downgrades are not supported (${prev} → ${next})`);
  }
  if (b[0] === a[0] && b[1] > a[1] + 1) {
    return v(
      `${label}: no se puede saltar versiones secundarias (${prev} → ${next}). Actualiza primero a ${a[0]}.${a[1] + 1}.x`,
      `${label}: minor versions cannot be skipped (${prev} → ${next}). Upgrade to ${a[0]}.${a[1] + 1}.x first`
    );
  }
  return null;
}

export function validateV3(definition, p, context = {}) {
  const key = definition?.key;
  const prev = context.previous || null;

  if (key === "storage") {
    if (prev?.isHnsEnabled && !p.isHnsEnabled) {
      return v("El espacio de nombres jerárquico (ADLS Gen2) no se puede deshabilitar una vez habilitado", "The hierarchical namespace (ADLS Gen2) cannot be disabled once enabled");
    }
    if ((p.sftp || p.nfsV3) && !p.isHnsEnabled) return v("SFTP y NFS v3 requieren el espacio de nombres jerárquico", "SFTP and NFS v3 require the hierarchical namespace");
    const acls = n(p.aclEntries);
    if (acls.length && !p.isHnsEnabled) return v("Las ACL POSIX solo existen con el espacio de nombres jerárquico (ADLS Gen2)", "POSIX ACLs only exist with the hierarchical namespace (ADLS Gen2)");
    for (const acl of acls) {
      if (!hasName(n(p.containers), acl.filesystem)) return v(`No existe el file system (contenedor) «${acl.filesystem}»`, `File system (container) «${acl.filesystem}» does not exist`);
    }
  }

  if (key === "identity" || key === "appreg") {
    const bad = checkFederated(n(p.federatedCredentials));
    if (bad) return bad;
  }

  if (key === "appreg") {
    if (n(p.roleAssignments).length && !p.servicePrincipal) {
      return v("Para asignar roles de Azure la aplicación necesita un service principal (aplicación empresarial)", "The application needs a service principal (enterprise application) to receive Azure role assignments");
    }
    const max = new Date();
    max.setMonth(max.getMonth() + 24);
    for (const s of n(p.clientSecrets)) {
      if (s.expires && new Date(s.expires) > max) return v(`El secreto «${s.name}» supera la vigencia máxima de 24 meses`, `Secret «${s.name}» exceeds the 24-month maximum lifetime`);
    }
    if (p.appIdUri && !/^(api:\/\/|https:\/\/)/.test(String(p.appIdUri))) return v("El URI de id. de aplicación debe empezar por api:// o https://", "The Application ID URI must start with api:// or https://");
  }

  if (key === "entragroup") {
    const dynamic = String(p.membershipType || "").startsWith("Dynamic");
    if (dynamic) {
      if (!/^\(?\s*(user|device)\.[A-Za-z]+\s+-(eq|ne|startsWith|contains|match|in)\s+/i.test(String(p.dynamicRule || ""))) {
        return v('Regla dinámica no válida. Ejemplo: (user.department -eq "Data")', 'Invalid dynamic rule. Example: (user.department -eq "Data")');
      }
      if (n(p.members).length) return v("En un grupo dinámico los miembros los calcula la regla: no se añaden manualmente", "In a dynamic group members are computed by the rule: they cannot be added manually");
    }
    if (p.roleAssignable && (p.groupType !== "Security" || dynamic)) {
      return v("Un grupo asignable a roles de Entra debe ser de seguridad y con pertenencia asignada", "A role-assignable group must be a Security group with assigned membership");
    }
  }

  if (key === "functionapp") {
    const fns = n(p.functions);
    if (fns.some((f) => String(f.trigger || "").startsWith("Durable")) && !p.durableBackend) {
      return v("Las funciones Durable necesitan un proveedor de almacenamiento (backend)", "Durable functions need a storage provider (backend)");
    }
    for (const f of fns) {
      if (f.trigger === "Timer" && f.source && String(f.source).trim().split(/\s+/).length !== 6) {
        return v(`«${f.name}»: el Timer trigger usa NCRONTAB de 6 campos ({segundo} {minuto} {hora} {día} {mes} {día-semana})`, `«${f.name}»: Timer triggers use 6-field NCRONTAB ({second} {minute} {hour} {day} {month} {day-of-week})`);
      }
    }
    const orchestrators = new Set(fns.filter((f) => f.trigger === "Durable orchestration").map((f) => String(f.name).toLowerCase()));
    for (const o of n(p.orchestrations)) {
      if (!orchestrators.has(String(o.orchestrator || "").toLowerCase())) {
        return v(`No hay ninguna función «${o.orchestrator}» con desencadenador Durable orchestration`, `There is no function «${o.orchestrator}» with a Durable orchestration trigger`);
      }
    }
  }

  if (key === "eventhub") {
    const hubs = n(p.hubs);
    const basic = p.skuName === "Basic";
    if (basic && p.kafka) return v("El nivel Basic no incluye el punto de conexión de Kafka", "The Basic tier does not include the Kafka endpoint");
    for (const h of hubs) {
      if (basic && h.capture) return v("Capture no está disponible en el nivel Basic", "Capture is not available in the Basic tier");
      if (basic && Number(h.retentionHours) > 24) return v("En Basic la retención máxima es de 24 horas", "Basic tier maximum retention is 24 hours");
      if (h.capture && !String(h.captureDestination || "").trim()) return v(`«${h.name}»: Capture necesita una cuenta/contenedor de destino`, `«${h.name}»: Capture needs a destination account/container`);
      if (h.cleanupPolicy === "Compact" && basic) return v("La compactación de registros requiere Standard o superior", "Log compaction requires Standard or higher");
    }
    const groups = n(p.consumerGroups);
    for (const g of groups) {
      if (!hasName(hubs, g.hub)) return v(`El grupo de consumidores «${g.name}» apunta a un Event Hub inexistente («${g.hub}»)`, `Consumer group «${g.name}» points to a missing Event Hub («${g.hub}»)`);
    }
    const limit = basic ? 1 : p.skuName === "Premium" ? 100 : 20;
    for (const h of hubs) {
      const count = groups.filter((g) => String(g.hub).toLowerCase() === String(h.name).toLowerCase()).length;
      if (count > limit) return v(`«${h.name}»: máximo ${limit} grupos de consumidores en ${p.skuName}`, `«${h.name}»: maximum ${limit} consumer groups in ${p.skuName}`);
    }
  }

  if (key === "appinsights") {
    const s = Number(p.samplingPct ?? 100);
    if (!(s > 0 && s <= 100)) return v("El muestreo debe estar entre 0,1 y 100 %", "Sampling must be between 0.1 and 100 %");
  }

  if (key === "loganalytics") {
    const builtin = new Set(["Heartbeat", "Perf", "Syslog", "Event", "SecurityEvent", "AzureActivity", "AzureDiagnostics", "AzureMetrics", "ContainerLogV2", "KubePodInventory", "KubeEvents", "InsightsMetrics", "AppRequests", "AppDependencies", "AppExceptions", "AppTraces", "AppAvailabilityResults", "StorageBlobLogs", "AzureFirewallNetworkRule"]);
    for (const tb of n(p.tables)) {
      if (!builtin.has(tb.name) && !/_CL$/.test(tb.name)) return v(`«${tb.name}»: las tablas personalizadas deben terminar en _CL`, `«${tb.name}»: custom tables must end with _CL`);
      if (tb.plan !== "Analytics" && Number(tb.retentionDays) !== 30) return v(`«${tb.name}»: en planes Basic/Auxiliary la retención interactiva es fija de 30 días`, `«${tb.name}»: Basic/Auxiliary plans have a fixed 30-day interactive retention`);
      if (Number(tb.totalRetentionDays) < Number(tb.retentionDays)) return v(`«${tb.name}»: la retención total no puede ser menor que la interactiva`, `«${tb.name}»: total retention cannot be lower than interactive retention`);
    }
  }

  if (key === "sql") {
    const dbs = n(p.databases);
    const servers = names(context, "Microsoft.Sql/servers");
    for (const fg of n(p.failoverGroups)) {
      if (servers) {
        const partner = servers.find((s) => s.name.toLowerCase() === String(fg.partnerServer).toLowerCase());
        if (!partner) return v(`No existe el servidor asociado «${fg.partnerServer}»`, `Partner server «${fg.partnerServer}» was not found`);
        if (partner.id === context.selfId) return v("El servidor asociado debe ser otro servidor (normalmente en otra región)", "The partner server must be a different server (usually in another region)");
        if (context.location && partner.location === context.location) {
          return v("El servidor asociado debe estar en otra región para tener recuperación ante desastres", "The partner server must be in another region for disaster recovery");
        }
      }
      for (const dbName of String(fg.databases || "").split(",").map((x) => x.trim()).filter(Boolean)) {
        if (!hasName(dbs, dbName)) return v(`La base de datos «${dbName}» del grupo «${fg.name}» no existe en este servidor`, `Database «${dbName}» in group «${fg.name}» does not exist on this server`);
      }
    }
    for (const br of n(p.backupRetention)) {
      const db = dbs.find((d) => String(d.name).toLowerCase() === String(br.name).toLowerCase());
      if (!db) return v(`No existe la base de datos «${br.name}»`, `Database «${br.name}» does not exist`);
      if (db.tier === "Basic" && Number(br.pitrDays) > 7) return v("En el nivel Basic la retención PITR máxima es de 7 días", "Basic tier maximum PITR retention is 7 days");
    }
    if (p.entraOnlyAuth && !String(p.entraAdmin || "").trim()) return v("Para la autenticación solo Entra hay que definir un administrador de Entra", "Entra-only authentication requires an Entra admin");
  }

  if (key === "mysql") {
    const days = Number(p.backupRetentionDays ?? 7);
    if (!(days >= 1 && days <= 35)) return v("La retención de copias de MySQL flexible va de 1 a 35 días", "MySQL flexible backup retention ranges from 1 to 35 days");
    if (p.tier === "Burstable" && p.highAvailability && p.highAvailability !== "Disabled") return v("La alta disponibilidad no está disponible en el nivel Burstable", "High availability is not available in the Burstable tier");
    if (p.tier === "Burstable" && n(p.readReplicas).length) return v("Las réplicas de lectura no están disponibles en Burstable", "Read replicas are not available in Burstable");
  }

  if (key === "aks") {
    const bad = prev ? checkVersionUpgrade(prev.kubernetesVersion, p.kubernetesVersion, "AKS") : null;
    if (bad) return bad;
    if (p.workloadIdentity && !p.oidcIssuer) return v("Workload Identity requiere habilitar el emisor OIDC del clúster", "Workload Identity requires the cluster OIDC issuer");
    if (prev?.oidcIssuer && !p.oidcIssuer) return v("El emisor OIDC no se puede deshabilitar una vez habilitado", "The OIDC issuer cannot be disabled once enabled");
    if (p.networkPolicy === "azure" && p.networkPlugin === "kubenet") return v("La directiva de red «azure» requiere Azure CNI", "The «azure» network policy requires Azure CNI");
    if (p.networkPolicy === "cilium" && p.networkPlugin !== "Azure CNI Overlay" && p.networkPlugin !== "Azure CNI") return v("Cilium requiere Azure CNI (Powered by Cilium)", "Cilium requires Azure CNI (Powered by Cilium)");
    if (p.disableLocalAccounts && !p.entraRbac) return v("Para deshabilitar las cuentas locales el clúster debe usar Microsoft Entra ID", "Disabling local accounts requires Microsoft Entra ID integration");
    const exts = n(p.extensions).map((e) => e.name);
    if (n(p.fluxConfigurations).length && !exts.includes("microsoft.flux")) {
      return v("Las configuraciones GitOps necesitan la extensión microsoft.flux instalada", "GitOps configurations need the microsoft.flux extension installed");
    }
    for (const sa of n(p.serviceAccounts)) {
      if (String(sa.clientId || "").trim() && !p.workloadIdentity) return v("Anotar ServiceAccounts con client-id requiere Workload Identity habilitado", "Annotating ServiceAccounts with a client-id requires Workload Identity");
      if (sa.clientId && !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(sa.clientId)) return v(`client-id no válido en ${sa.namespace}/${sa.name} (GUID)`, `Invalid client-id in ${sa.namespace}/${sa.name} (GUID)`);
    }
  }

  if (key === "aro") {
    const bad = prev ? checkVersionUpgrade(prev.version, p.version, "OpenShift") : null;
    if (bad) return bad;
    if (Number(p.workerCount) < 3 && !n(p.machineSets).length) return v("ARO necesita al menos 3 nodos worker", "ARO requires at least 3 worker nodes");
    if (p.masterSubnet && p.masterSubnet === p.workerSubnet) return v("Los nodos de control y los worker deben estar en subredes distintas", "Control plane and worker nodes must use different subnets");
    if (prev && prev.domain && prev.domain !== p.domain) return v("El dominio del clúster no se puede cambiar después de crearlo", "The cluster domain cannot be changed after creation");
    if (prev && !!prev.fipsEnabled !== !!p.fipsEnabled) return v("FIPS solo se puede elegir al crear el clúster", "FIPS can only be chosen at cluster creation");
    const workers = n(p.machineSets).filter((m) => m.role !== "infra").reduce((s, m) => s + Number(m.replicas || 0), 0);
    if (n(p.machineSets).length && workers < 3) return v("Los MachineSets de rol worker deben sumar al menos 3 réplicas", "Worker MachineSets must add up to at least 3 replicas");
  }

  if (key === "databricks") {
    const ucOn = !!p.unityCatalog;
    if (ucOn && p.pricingTier === "Standard") return v("Unity Catalog requiere el nivel Premium", "Unity Catalog requires the Premium tier");
    if (n(p.catalogs).length && !ucOn) return v("Para crear catálogos habilita Unity Catalog en el área de trabajo", "Enable Unity Catalog on the workspace to create catalogs");
    const catalogNames = new Set(n(p.catalogs).map((x) => `${x.name}.${x.schema}`.toLowerCase()));
    for (const m of n(p.registeredModels)) {
      if (ucOn) {
        const parts = String(m.name).split(".");
        if (parts.length !== 3) return v(`«${m.name}»: en Unity Catalog los modelos usan el nombre de 3 niveles catálogo.esquema.modelo`, `«${m.name}»: Unity Catalog models use the 3-level name catalog.schema.model`);
        if (!catalogNames.has(`${parts[0]}.${parts[1]}`.toLowerCase())) return v(`No existe el esquema ${parts[0]}.${parts[1]} en Unity Catalog`, `Schema ${parts[0]}.${parts[1]} does not exist in Unity Catalog`);
      }
    }
    const aliasSeen = new Set();
    for (const m of n(p.registeredModels)) {
      if (m.alias && m.alias !== "none") {
        const k = `${m.name}@${m.alias}`.toLowerCase();
        if (aliasSeen.has(k)) return v(`El alias «${m.alias}» ya está asignado a otra versión de ${m.name}`, `Alias «${m.alias}» is already assigned to another version of ${m.name}`);
        aliasSeen.add(k);
      }
    }
    for (const ep of n(p.servingEndpoints)) {
      if (!n(p.registeredModels).some((m) => String(m.name).toLowerCase() === String(ep.model).toLowerCase() && Number(m.version) === Number(ep.version))) {
        return v(`El endpoint «${ep.name}» sirve ${ep.model} v${ep.version}, que no está registrado`, `Endpoint «${ep.name}» serves ${ep.model} v${ep.version}, which is not registered`);
      }
    }
    const clusterNames = n(p.clusters).map((x) => x.name);
    for (const j of n(p.jobs)) {
      const compute = String(j.compute || "Serverless");
      if (!["serverless", "job cluster"].includes(compute.toLowerCase()) && !hasName(n(p.clusters), compute)) {
        return v(`El job «${j.name}» usa el clúster «${compute}», que no existe (${clusterNames.join(", ") || "—"})`, `Job «${j.name}» uses cluster «${compute}», which does not exist (${clusterNames.join(", ") || "—"})`);
      }
      if (j.schedule && String(j.schedule).trim().split(/\s+/).length < 6) return v(`«${j.name}»: Databricks usa expresiones Quartz cron (6-7 campos)`, `«${j.name}»: Databricks uses Quartz cron expressions (6-7 fields)`);
    }
    for (const b of n(p.bundles)) {
      if (b.target === "prod" && b.mode !== "production") return v(`Bundle «${b.name}»: el target prod debe usar mode: production`, `Bundle «${b.name}»: the prod target must use mode: production`);
    }
    for (const cl of n(p.clusters)) {
      if (ucOn && cl.accessMode === "No isolation shared") return v(`«${cl.name}»: el modo «No isolation shared» no es compatible con Unity Catalog`, `«${cl.name}»: «No isolation shared» is not compatible with Unity Catalog`);
      if (Number(cl.autoscaleMax) && Number(cl.autoscaleMax) < Number(cl.workers)) return v(`«${cl.name}»: el máximo de autoescalado no puede ser menor que los workers`, `«${cl.name}»: autoscale max cannot be lower than workers`);
    }
    const vaults = names(context, "Microsoft.KeyVault/vaults");
    for (const sc of n(p.secretScopes)) {
      if (sc.backend === "Azure Key Vault") {
        if (!String(sc.keyVault || "").trim()) return v(`El ámbito «${sc.name}» respaldado por Key Vault necesita el nombre del almacén`, `Scope «${sc.name}» backed by Key Vault needs the vault name`);
        if (vaults && !hasName(vaults, sc.keyVault)) return v(`No existe el Key Vault «${sc.keyVault}»`, `Key Vault «${sc.keyVault}» was not found`);
      }
    }
  }

  if (key === "mlworkspace") {
    for (const cp of n(p.computes)) {
      if (Number(cp.minNodes) > Number(cp.maxNodes)) return v(`«${cp.name}»: nodos mínimos > máximos`, `«${cp.name}»: min nodes > max nodes`);
    }
    const byEndpoint = {};
    for (const ep of n(p.onlineEndpoints)) byEndpoint[ep.name] = (byEndpoint[ep.name] || 0) + Number(ep.trafficPct || 0);
    for (const [name, total] of Object.entries(byEndpoint)) {
      if (total !== 100 && total !== 0) return v(`El tráfico del endpoint «${name}» suma ${total} % (debe sumar 100 %)`, `Endpoint «${name}» traffic adds up to ${total} % (must be 100 %)`);
    }
  }

  if (key === "appconfig") {
    const vaults = names(context, "Microsoft.KeyVault/vaults");
    for (const kv of n(p.keyValues)) {
      if (kv.name === "." || kv.name === ".." || String(kv.name).includes("%")) return v(`Clave no válida: «${kv.name}»`, `Invalid key: «${kv.name}»`);
      if (String(kv.contentType || "").includes("keyvaultref")) {
        const m = /^https:\/\/([a-z0-9-]+)\.vault\.azure\.net\/secrets\/[A-Za-z0-9-]+/.exec(String(kv.value || ""));
        if (!m) return v(`«${kv.name}»: una referencia a Key Vault debe ser https://<almacén>.vault.azure.net/secrets/<secreto>`, `«${kv.name}»: a Key Vault reference must be https://<vault>.vault.azure.net/secrets/<secret>`);
        if (vaults && !hasName(vaults, m[1])) return v(`«${kv.name}»: no existe el Key Vault «${m[1]}»`, `«${kv.name}»: Key Vault «${m[1]}» was not found`);
      }
      if (kv.contentType === "application/json" && kv.value) {
        try {
          JSON.parse(kv.value);
        } catch {
          return v(`«${kv.name}»: el valor no es JSON válido`, `«${kv.name}»: the value is not valid JSON`);
        }
      }
    }
    for (const ff of n(p.featureFlags)) {
      if (ff.filter === "Microsoft.Percentage") {
        const pct = Number(ff.filterValue);
        if (!(pct >= 0 && pct <= 100)) return v(`«${ff.name}»: el filtro de porcentaje necesita un valor entre 0 y 100`, `«${ff.name}»: the percentage filter needs a value between 0 and 100`);
      }
      if (ff.filter === "Microsoft.TimeWindow" && !/^\d{4}-\d{2}-\d{2}\/\d{4}-\d{2}-\d{2}$/.test(String(ff.filterValue || ""))) {
        return v(`«${ff.name}»: ventana de tiempo con formato AAAA-MM-DD/AAAA-MM-DD`, `«${ff.name}»: time window format YYYY-MM-DD/YYYY-MM-DD`);
      }
    }
    if (n(p.replicas).length && !["Standard", "Premium"].includes(p.skuName)) return v("La replicación geográfica requiere Standard o Premium", "Geo-replication requires Standard or Premium");
    const days = Number(p.softDeleteDays ?? 7);
    if (!(days >= 1 && days <= 7)) return v("La retención de eliminación temporal va de 1 a 7 días", "Soft-delete retention ranges from 1 to 7 days");
  }

  if (key === "dcr") {
    for (const ds of n(p.dataSources)) {
      if (p.platform === "Linux" && (ds.sourceType === "Windows event logs" || ds.sourceType === "IIS logs")) return v(`«${ds.name}»: ${ds.sourceType} no aplica a una DCR de Linux`, `«${ds.name}»: ${ds.sourceType} does not apply to a Linux DCR`);
      if (p.platform === "Windows" && ds.sourceType === "Syslog") return v(`«${ds.name}»: Syslog no aplica a una DCR de Windows`, `«${ds.name}»: Syslog does not apply to a Windows DCR`);
      const expected = {
        "Windows event logs": ["Microsoft-Event"],
        Syslog: ["Microsoft-Syslog"],
        "Performance counters": ["Microsoft-Perf", "Microsoft-InsightsMetrics"],
        "IIS logs": ["Microsoft-W3CIISLog"],
        "Custom text logs": ["Custom-Text_CL"],
        "Prometheus metrics": ["Microsoft-PrometheusMetrics"],
      }[ds.sourceType];
      if (expected && ds.stream && !expected.includes(ds.stream)) return v(`«${ds.name}»: el flujo para ${ds.sourceType} es ${expected.join(" o ")}`, `«${ds.name}»: the stream for ${ds.sourceType} is ${expected.join(" or ")}`);
    }
  }

  if (key === "actiongroup") {
    if (!String(p.shortName || "").trim() || String(p.shortName).length > 12) return v("El nombre corto es obligatorio y tiene un máximo de 12 caracteres", "The short name is required and has a maximum of 12 characters");
    for (const r of n(p.receivers)) {
      if (r.receiverType === "Email" && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(String(r.target))) return v(`«${r.name}»: correo no válido`, `«${r.name}»: invalid email`);
      if ((r.receiverType === "Webhook" || r.receiverType === "Secure webhook") && !/^https:\/\//.test(String(r.target))) return v(`«${r.name}»: el webhook debe ser https`, `«${r.name}»: the webhook must be https`);
      if ((r.receiverType === "SMS" || r.receiverType === "Voice") && !/^\+?\d[\d\s-]{6,}$/.test(String(r.target))) return v(`«${r.name}»: número de teléfono no válido`, `«${r.name}»: invalid phone number`);
    }
  }

  if (key === "monitorworkspace") {
    const aks = names(context, "Microsoft.ContainerService/managedClusters");
    const aro = names(context, "Microsoft.RedHatOpenShift/openShiftClusters");
    if (aks && aro) {
      for (const lc of n(p.linkedClusters)) {
        if (!hasName([...aks, ...aro], lc.name)) return v(`No existe el clúster «${lc.name}» (AKS/ARO)`, `Cluster «${lc.name}» (AKS/ARO) was not found`);
      }
    }
  }

  if (key === "grafana") {
    if (p.skuName === "Essential" && p.zoneRedundancy) return v("La redundancia de zona requiere el nivel Standard", "Zone redundancy requires the Standard tier");
    if (prev && !!prev.zoneRedundancy !== !!p.zoneRedundancy) return v("La redundancia de zona solo se elige al crear la instancia", "Zone redundancy can only be chosen at creation");
  }

  if (key === "devopsorg") {
    const projects = n(p.projects);
    for (const coll of ["repos", "pipelines", "serviceConnections", "variableGroups", "githubMigrations"]) {
      for (const row of n(p[coll])) {
        if (!hasName(projects, row.project)) return v(`«${row.name}» pertenece a un proyecto inexistente («${row.project}»)`, `«${row.name}» belongs to a missing project («${row.project}»)`);
      }
    }
    for (const mig of n(p.githubMigrations)) {
      const project = projects.find((x) => String(x.name).toLowerCase() === String(mig.project).toLowerCase());
      if (project?.versionControl === "TFVC" && mig.tool === "GEI (gh ado2gh)") {
        return v("GEI (gh ado2gh) solo migra repositorios Git: convierte TFVC a Git primero (git-tfs)", "GEI (gh ado2gh) only migrates Git repositories: convert TFVC to Git first (git-tfs)");
      }
      if (mig.tool !== "GitHub Actions Importer" && !n(p.repos).some((r) => String(r.project).toLowerCase() === String(mig.project).toLowerCase() && String(r.name).toLowerCase() === String(mig.name).toLowerCase())) {
        return v(`No existe el repositorio ${mig.project}/${mig.name}`, `Repository ${mig.project}/${mig.name} does not exist`);
      }
    }
    for (const sc of n(p.serviceConnections)) {
      const allowed = {
        "Azure Resource Manager": ["Workload identity federation", "Service principal (secret)", "Managed identity"],
        Kubernetes: ["Service account token", "Workload identity federation", "Token"],
        "Docker Registry": ["Basic", "Service principal (secret)", "Managed identity"],
        GitHub: ["Token"],
        Generic: ["Basic", "Token"],
        SSH: ["Basic"],
      }[sc.connType];
      if (allowed && !allowed.includes(sc.authScheme)) return v(`«${sc.name}»: ${sc.connType} no admite la autenticación «${sc.authScheme}»`, `«${sc.name}»: ${sc.connType} does not support «${sc.authScheme}» authentication`);
    }
  }

  if (key === "natgw") {
    const idle = Number(p.idleTimeoutMin ?? 4);
    if (!(idle >= 4 && idle <= 120)) return v("El tiempo de espera de inactividad TCP va de 4 a 120 minutos", "The TCP idle timeout ranges from 4 to 120 minutes");
    const ips = Number(p.publicIps ?? 1);
    if (!(ips >= 1 && ips <= 16)) return v("Un NAT Gateway admite de 1 a 16 IP públicas (64 512 puertos SNAT cada una)", "A NAT Gateway supports 1 to 16 public IPs (64,512 SNAT ports each)");
    const vnets = context.vnets || [];
    for (const a of n(p.subnetAssociations)) {
      const [vnetName, subnet] = String(a.name).split("/");
      if (subnet === "GatewaySubnet" || subnet === "AzureBastionSubnet") return v(`${subnet} no admite NAT Gateway`, `${subnet} does not support a NAT Gateway`);
      if (vnets.length && !vnets.some((x) => x.name.toLowerCase() === String(vnetName).toLowerCase())) return v(`No existe la red virtual «${vnetName}»`, `Virtual network «${vnetName}» was not found`);
    }
  }

  if (key === "lng") {
    if (!validIpv4(p.gatewayIp)) return v("La IP pública del dispositivo VPN local no es válida", "The on-premises VPN device public IP is invalid");
    for (const prefix of String(p.addressPrefixes || "").split(",").map((x) => x.trim()).filter(Boolean)) {
      if (!parseCidr(prefix)) return v(`Prefijo no válido: ${prefix}`, `Invalid prefix: ${prefix}`);
    }
    if (Number(p.bgpAsn) && (Number(p.bgpAsn) === 65515 || Number(p.bgpAsn) === 8075)) return v("El ASN 65515/8075 está reservado por Azure", "ASN 65515/8075 is reserved by Azure");
  }

  if (key === "ercircuit") {
    if (p.skuTier === "Local" && p.skuFamily !== "UnlimitedData") return v("ExpressRoute Local solo existe con datos ilimitados", "ExpressRoute Local is only available with unlimited data");
    if (p.skuTier === "Local" && p.globalReach) return v("Global Reach no está disponible en ExpressRoute Local", "Global Reach is not available on ExpressRoute Local");
    if (prev && Number(p.bandwidthMbps) < Number(prev.bandwidthMbps)) return v("El ancho de banda de un circuito no se puede reducir: crea uno nuevo", "Circuit bandwidth cannot be decreased: create a new circuit");
    for (const pe of n(p.peerings)) {
      for (const s of [pe.primarySubnet, pe.secondarySubnet]) {
        if (String(s).split("/")[1] !== "30") return v(`${pe.name}: las subredes de emparejamiento deben ser /30`, `${pe.name}: peering subnets must be /30`);
      }
      if (cidrOverlaps(pe.primarySubnet, pe.secondarySubnet)) return v(`${pe.name}: las subredes principal y secundaria se superponen`, `${pe.name}: primary and secondary subnets overlap`);
    }
  }

  if (key === "backupvault") {
    const policies = n(p.policies);
    const aks = names(context, "Microsoft.ContainerService/managedClusters");
    for (const bi of n(p.backupInstances)) {
      const pol = policies.find((x) => String(x.name).toLowerCase() === String(bi.policy).toLowerCase());
      if (!pol) return v(`La directiva «${bi.policy}» no existe en el almacén`, `Policy «${bi.policy}» does not exist in the vault`);
      if (pol.datasourceType !== bi.datasourceType) return v(`La directiva «${pol.name}» es para ${pol.datasourceType}, no para ${bi.datasourceType}`, `Policy «${pol.name}» is for ${pol.datasourceType}, not ${bi.datasourceType}`);
      if (bi.datasourceType === "Azure Kubernetes Service" && aks) {
        const cluster = aks.find((x) => x.name.toLowerCase() === String(bi.name).toLowerCase());
        if (!cluster) return v(`No existe el clúster AKS «${bi.name}»`, `AKS cluster «${bi.name}» was not found`);
        if (!n(cluster.properties?.extensions).some((e) => e.name === "microsoft.dataprotection.kubernetes")) {
          return v(
            `Backup for AKS: instala antes la extensión microsoft.dataprotection.kubernetes en «${cluster.name}»`,
            `Backup for AKS: install the microsoft.dataprotection.kubernetes extension on «${cluster.name}» first`
          );
        }
      }
    }
    for (const pol of policies) {
      if (pol.datasourceType === "Azure Blobs (operational)" && pol.tier !== "Operational") return v("Las copias operativas de blobs usan el nivel Operational", "Operational blob backups use the Operational tier");
    }
  }

  if (key === "rsv") {
    for (const item of n(p.replicatedItems)) {
      if (String(item.sourceRegion).toLowerCase() === String(item.targetRegion).toLowerCase()) {
        return v(`«${item.name}»: la región de destino de Site Recovery debe ser distinta de la de origen`, `«${item.name}»: the Site Recovery target region must differ from the source region`);
      }
    }
  }

  return null;
}

/* ------------------------------------------------------------------ */
/* Datos del panel «Información general» por tipo                       */
/* ------------------------------------------------------------------ */

const hash = (s) => {
  let h = 0;
  for (const ch of String(s)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return h;
};
const fakeGuid = (s) => {
  const hex = (hash(s).toString(16) + hash(`${s}#`).toString(16) + hash(`#${s}`).toString(16) + hash(`${s}!`).toString(16)).padEnd(32, "0").slice(0, 32);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-4${hex.slice(13, 16)}-a${hex.slice(17, 20)}-${hex.slice(20, 32)}`;
};
export { fakeGuid };
export const aksIssuerUrl = (location, name) => `https://${location}.oic.prod-aks.azure.com/${fakeGuid("tenant")}/${fakeGuid(name)}/`;

// Devuelve [{ label: [es, en], value, mono? }] o null.
export function overviewOf(definitionKey, item) {
  const p = item?.properties || {};
  const name = item?.name || "";
  switch (definitionKey) {
    case "storage":
      return p.isHnsEnabled
        ? [
            { label: ["Data Lake Storage (Gen2)", "Data Lake Storage (Gen2)"], value: "Hierarchical namespace: Enabled" },
            { label: ["Punto de conexión DFS", "DFS endpoint"], value: `https://${name}.dfs.core.windows.net`, mono: true },
            { label: ["URI ABFS", "ABFS URI"], value: `abfss://<filesystem>@${name}.dfs.core.windows.net/`, mono: true },
          ]
        : null;
    case "databricks":
      return [
        { label: ["URL del área de trabajo", "Workspace URL"], value: `https://adb-${hash(name) % 9000000000000000}.${hash(name) % 20}.azuredatabricks.net`, mono: true },
        { label: ["Metastore de Unity Catalog", "Unity Catalog metastore"], value: p.unityCatalog ? p.metastore || "—" : "Hive metastore (legacy)" },
        { label: ["Clústeres", "Clusters"], value: String(n(p.clusters).length) },
        { label: ["Grupo de recursos administrado", "Managed resource group"], value: p.managedResourceGroup || `databricks-rg-${name}`, mono: true },
      ];
    case "appconfig":
      return [
        { label: ["Punto de conexión", "Endpoint"], value: `https://${name}.azconfig.io`, mono: true },
        { label: ["Claves / características", "Keys / features"], value: `${n(p.keyValues).length} / ${n(p.featureFlags).length}` },
      ];
    case "appreg":
      return [
        { label: ["Id. de aplicación (cliente)", "Application (client) ID"], value: fakeGuid(`app:${name}`), mono: true },
        { label: ["Id. de objeto", "Object ID"], value: fakeGuid(`obj:${name}`), mono: true },
        { label: ["Service principal", "Service principal"], value: p.servicePrincipal ? fakeGuid(`sp:${name}`) : "—", mono: true },
      ];
    case "identity":
      return [
        { label: ["Id. de cliente", "Client ID"], value: fakeGuid(`mi:${name}`), mono: true },
        { label: ["Id. de entidad de seguridad", "Principal ID"], value: fakeGuid(`mip:${name}`), mono: true },
      ];
    case "aks":
      return [
        { label: ["Servidor de API", "API server"], value: `${name}-dns-${(hash(name) % 99999).toString(16)}.hcp.${item.location}.azmk8s.io`, mono: true },
        { label: ["URL del emisor OIDC", "OIDC issuer URL"], value: p.oidcIssuer ? aksIssuerUrl(item.location, name) : "—", mono: true },
        { label: ["Canal de actualización", "Upgrade channel"], value: `${p.upgradeChannel || "none"} · node OS: ${p.nodeOsUpgradeChannel || "NodeImage"}` },
        {
          label: ["Complementos", "Add-ons"],
          value:
            [
              p.monitoring && "monitoring",
              p.managedPrometheus && "managed-prometheus",
              p.keyVaultSecretsProvider && "azure-keyvault-secrets-provider",
              p.azurePolicy && "azure-policy",
              p.istioServiceMesh && "istio",
              p.workloadIdentity && "workload-identity",
              p.defenderForContainers && "defender",
            ]
              .filter(Boolean)
              .join(", ") || "—",
        },
      ];
    case "aro":
      return [
        { label: ["Consola web", "Web console"], value: `https://console-openshift-console.apps.${p.domain || name}.${item.location}.aroapp.io`, mono: true },
        { label: ["Servidor de API", "API server"], value: `https://api.${p.domain || name}.${item.location}.aroapp.io:6443`, mono: true },
        { label: ["Visibilidad API / ingress", "API / ingress visibility"], value: `${p.apiVisibility} / ${p.ingressVisibility}` },
      ];
    case "eventhub":
      return [
        { label: ["Nombre de host", "Host name"], value: `${name}.servicebus.windows.net`, mono: true },
        { label: ["Punto de conexión Kafka", "Kafka endpoint"], value: p.kafka && p.skuName !== "Basic" ? `${name}.servicebus.windows.net:9093 (SASL_SSL)` : "—", mono: true },
      ];
    case "devopsorg":
      return [
        { label: ["URL de la organización", "Organization URL"], value: `https://dev.azure.com/${name}`, mono: true },
        { label: ["Proyectos / pipelines", "Projects / pipelines"], value: `${n(p.projects).length} / ${n(p.pipelines).length}` },
        { label: ["GitHub Enterprise (destino)", "GitHub Enterprise (target)"], value: p.githubEnterpriseOrg ? `https://github.com/${p.githubEnterpriseOrg}` : "—", mono: true },
      ];
    case "grafana":
      return [{ label: ["Punto de conexión", "Endpoint"], value: `https://${name}-${(hash(name) % 0xffff).toString(16)}.weu.grafana.azure.com`, mono: true }];
    case "monitorworkspace":
      return [
        { label: ["Punto de conexión de consulta (PromQL)", "Query endpoint (PromQL)"], value: `https://${name}-${(hash(name) % 0xffff).toString(16)}.${item.location}.prometheus.monitor.azure.com`, mono: true },
        { label: ["Retención", "Retention"], value: "18 months" },
      ];
    case "mlworkspace":
      return [
        { label: ["URI de seguimiento de MLflow", "MLflow tracking URI"], value: `azureml://${item.location}.api.azureml.ms/mlflow/v1.0/subscriptions/…/workspaces/${name}`, mono: true },
        { label: ["Red administrada", "Managed network"], value: p.managedNetwork || "Disabled" },
      ];
    default:
      return null;
  }
}

// Búsqueda perezosa de recursos por tipo para validaciones entre recursos (servidor asociado de SQL,
// Key Vault referenciado, clúster AKS de Backup for AKS...). Se usa desde las rutas de la API.
export function resourceLookup(db, tenantId) {
  const cache = {};
  return (type) => {
    if (!cache[type]) {
      cache[type] = db
        .prepare("SELECT id, name, location, properties FROM az_resources WHERE tenant_id = ? AND type = ?")
        .all(tenantId, type)
        .map((row) => {
          let properties = {};
          try {
            properties = JSON.parse(row.properties || "{}");
          } catch {}
          return { id: row.id, name: row.name, location: row.location, properties };
        });
    }
    return cache[type];
  };
}
