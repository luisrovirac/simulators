import Database from "better-sqlite3";
import fs from "node:fs";
import path from "node:path";
import { hashPassword } from "./password.js";
import { seedTienda } from "./seed-tienda.js";
import { aksIssuerUrl, fakeGuid } from "./catalog-v3.js";

// Base de datos compartida de la plataforma. Todas las tablas de este módulo
// llevan el prefijo az_ y una columna tenant_id (= id del usuario de la
// plataforma): cada usuario tiene su propio "tenant" de Azure aislado.
const DB_FILE = process.env.SIM_DB || path.join(process.cwd(), "data", "simuladores.db");

export const AZ_TABLES = [
  "az_users",
  "az_subscriptions",
  "az_resource_groups",
  "az_resources",
  "az_role_assignments",
  "az_alerts",
  "az_budgets",
  "az_activity_log",
  "az_settings",
  "az_lab_progress",
  "az_locks",
  "az_policy_assignments",
  "az_deployments",
  "az_interview_sessions",
];

export const SCHEMA = `
CREATE TABLE IF NOT EXISTS az_users (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  email TEXT NOT NULL,
  display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'Reader',
  last_login TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, email)
);

CREATE TABLE IF NOT EXISTS az_subscriptions (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  offer TEXT NOT NULL DEFAULT 'Pay-As-You-Go',
  state TEXT NOT NULL DEFAULT 'Enabled',
  tenant TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id)
);

CREATE TABLE IF NOT EXISTS az_resource_groups (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  subscription_id TEXT NOT NULL,
  location TEXT NOT NULL,
  tags TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, subscription_id, name),
  FOREIGN KEY (tenant_id, subscription_id) REFERENCES az_subscriptions(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS az_resources (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  type TEXT NOT NULL,
  resource_group_id TEXT NOT NULL,
  location TEXT NOT NULL,
  sku TEXT,
  properties TEXT NOT NULL DEFAULT '{}',
  tags TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'Active',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id),
  UNIQUE (tenant_id, resource_group_id, name, type),
  FOREIGN KEY (tenant_id, resource_group_id) REFERENCES az_resource_groups(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS az_role_assignments (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  scope TEXT NOT NULL,
  scope_label TEXT NOT NULL,
  principal_id TEXT NOT NULL,
  role TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, principal_id) REFERENCES az_users(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS az_alerts (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  resource_id TEXT,
  severity TEXT NOT NULL DEFAULT 'Sev3',
  condition TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, resource_id) REFERENCES az_resources(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS az_budgets (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  subscription_id TEXT NOT NULL,
  amount REAL NOT NULL,
  spent REAL NOT NULL DEFAULT 0,
  period TEXT NOT NULL DEFAULT 'Monthly',
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id),
  FOREIGN KEY (tenant_id, subscription_id) REFERENCES az_subscriptions(tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS az_activity_log (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  ts TEXT NOT NULL,
  operation TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Succeeded',
  level TEXT NOT NULL DEFAULT 'Informational',
  resource_name TEXT,
  resource_id TEXT,
  principal TEXT,
  subscription_id TEXT,
  PRIMARY KEY (tenant_id, id)
);
CREATE INDEX IF NOT EXISTS az_activity_log_tenant_ts ON az_activity_log(tenant_id, ts);

CREATE TABLE IF NOT EXISTS az_settings (
  tenant_id INTEGER NOT NULL,
  key TEXT NOT NULL,
  value TEXT,
  PRIMARY KEY (tenant_id, key)
);

CREATE TABLE IF NOT EXISTS az_lab_progress (
  tenant_id INTEGER NOT NULL,
  lab_id TEXT NOT NULL,
  completed INTEGER NOT NULL DEFAULT 0,
  score INTEGER NOT NULL DEFAULT 0,
  last_checked_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, lab_id)
);

CREATE TABLE IF NOT EXISTS az_locks (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  scope TEXT NOT NULL,
  scope_label TEXT NOT NULL,
  level TEXT NOT NULL,
  notes TEXT,
  created_by TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id)
);

CREATE TABLE IF NOT EXISTS az_policy_assignments (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  policy_id TEXT NOT NULL,
  name TEXT NOT NULL,
  scope TEXT NOT NULL,
  scope_label TEXT NOT NULL,
  effect TEXT NOT NULL,
  parameters TEXT NOT NULL DEFAULT '{}',
  enabled INTEGER NOT NULL DEFAULT 1,
  created_by TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id)
);

CREATE TABLE IF NOT EXISTS az_deployments (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  name TEXT NOT NULL,
  resource_group_id TEXT NOT NULL,
  resource_group_name TEXT NOT NULL,
  subscription_id TEXT,
  mode TEXT NOT NULL DEFAULT 'Incremental',
  status TEXT NOT NULL,
  template TEXT NOT NULL,
  parameters TEXT NOT NULL DEFAULT '{}',
  outputs TEXT NOT NULL DEFAULT '{}',
  changes TEXT NOT NULL DEFAULT '[]',
  error TEXT,
  duration_ms INTEGER NOT NULL DEFAULT 0,
  principal TEXT,
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id)
);

CREATE TABLE IF NOT EXISTS az_interview_sessions (
  tenant_id INTEGER NOT NULL,
  id TEXT NOT NULL,
  mode TEXT NOT NULL,
  category TEXT NOT NULL,
  difficulty TEXT NOT NULL,
  total INTEGER NOT NULL,
  correct INTEGER NOT NULL,
  details TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL,
  PRIMARY KEY (tenant_id, id)
);
`;

// Solo crea el esquema; los datos de cada tenant se siembran con ensureTenant().
export function getDb() {
  const cached = globalThis.__azureSimDb;
  if (cached) return cached;
  fs.mkdirSync(path.dirname(DB_FILE), { recursive: true });
  const db = new Database(DB_FILE);
  db.pragma("journal_mode = WAL");
  db.pragma("foreign_keys = ON");
  db.pragma("busy_timeout = 5000");
  db.exec(SCHEMA);
  globalThis.__azureSimDb = db;
  return db;
}

export function tenantIdOf(tenantId) {
  const t = Number(tenantId);
  if (!Number.isInteger(t) || t <= 0) throw new Error(`invalid tenant id: ${tenantId}`);
  return t;
}

// Correo de la identidad Azure del usuario de la plataforma (usr-me). El panel
// "mi actividad" de la plataforma filtra az_activity_log por este principal.
export function identityEmail(username) {
  let local = String(username || "user")
    .toLowerCase()
    .replace(/[^a-z0-9._-]/g, "");
  if (!local) local = "user";
  return `${local}@contoso.onmicrosoft.com`;
}

function seededTenants() {
  if (!globalThis.__azureSimSeededTenants) globalThis.__azureSimSeededTenants = new Set();
  return globalThis.__azureSimSeededTenants;
}

// Variantes de tenant: "contoso" (datos de ejemplo, el Azure normal de cada usuario) y "tienda" (la empresa de la
// oferta ya desplegada: área "Azure desplegado"). La variante se guarda en az_settings para que "restablecer"
// vuelva a sembrar la misma.
export const VARIANTS = ["contoso", "tienda"];

function seedTenant(db, t, identity) {
  if (identity?.variant === "tienda") return seedTienda(db, t, identity);
  seedDatabase(db, t, identity);
  seedV2(db, t);
  seedV3(db, t);
}

// Siembra perezosa del tenant la primera vez que se ve a un usuario
// (seedDatabase + seedV2 dentro de una sola transacción).
export function ensureTenant(db, tenantId, { username, displayName, variant } = {}) {
  const t = tenantIdOf(tenantId);
  const cache = seededTenants();
  if (cache.has(t)) return;
  const isSeeded = () =>
    db.prepare("SELECT value FROM az_settings WHERE tenant_id = ? AND key = 'seeded_v2'").get(t);
  if (!isSeeded()) {
    db.transaction(() => {
      if (isSeeded()) return;
      wipeTenant(db, t); // por si quedó una siembra a medias
      seedTenant(db, t, { username, displayName, variant });
    }).immediate();
  } else {
    // Migración de la etapa 3 para tenants «contoso» ya sembrados (idempotente: INSERT OR IGNORE).
    const v3 = db.prepare("SELECT value FROM az_settings WHERE tenant_id = ? AND key = 'seeded_v3'").get(t);
    const tenantVariant = db.prepare("SELECT value FROM az_settings WHERE tenant_id = ? AND key = 'variant'").get(t)?.value;
    if (!v3 && tenantVariant !== "tienda") db.transaction(() => seedV3(db, t)).immediate();
  }
  cache.add(t);
}

function wipeTenant(db, t) {
  // Orden hijo -> padre (las FK en cascada también lo cubrirían).
  for (const table of [
    "az_interview_sessions",
    "az_lab_progress",
    "az_deployments",
    "az_policy_assignments",
    "az_locks",
    "az_activity_log",
    "az_alerts",
    "az_budgets",
    "az_role_assignments",
    "az_resources",
    "az_resource_groups",
    "az_subscriptions",
    "az_users",
    "az_settings",
  ]) {
    db.prepare(`DELETE FROM ${table} WHERE tenant_id = ?`).run(t);
  }
}

// Borra y vuelve a sembrar SOLO el tenant indicado.
export function resetDemoData(tenantId, identity = {}) {
  const t = tenantIdOf(tenantId);
  const db = getDb();
  const variant = db.prepare("SELECT value FROM az_settings WHERE tenant_id = ? AND key = 'variant'").get(t)?.value || identity.variant;
  db.transaction(() => {
    wipeTenant(db, t);
    seedTenant(db, t, { ...identity, variant });
  }).immediate();
  seededTenants().add(t);
  return true;
}

// Datos de demostración de la segunda etapa: servicios ampliados, subrecursos,
// bloqueos, Azure Policy e historial de implementaciones ARM.
function seedV2(db, t) {
  const now = new Date().toISOString();
  const mergeProps = (id, extra) => {
    const row = db.prepare("SELECT properties FROM az_resources WHERE tenant_id = ? AND id = ?").get(t, id);
    if (!row) return;
    let props = {};
    try {
      props = JSON.parse(row.properties || "{}");
    } catch {}
    db.prepare("UPDATE az_resources SET properties = ? WHERE tenant_id = ? AND id = ?").run(JSON.stringify({ ...extra, ...props, ...extra }), t, id);
  };

  mergeProps("res-stprod01", {
    containers: [
      { name: "invoices", publicAccess: "Private", immutable: true, blobs: 18420 },
      { name: "static-assets", publicAccess: "Blob", immutable: false, blobs: 312 },
      { name: "backups", publicAccess: "Private", immutable: false, blobs: 96 },
    ],
    fileShares: [{ name: "finance", quotaGb: 512, tier: "TransactionOptimized", protocol: "SMB" }],
    lifecycleRules: [{ name: "logs-tiering", prefix: "logs/", toCoolDays: 30, toArchiveDays: 180, deleteDays: 730 }],
  });
  mergeProps("res-kv-prod", {
    secrets: [
      { name: "sql-admin-password", value: "P@ssw0rd-Demo!", enabled: true, expires: "2027-06-30", version: "a1f9c3" },
      { name: "storage-connection", value: "DefaultEndpointsProtocol=https;AccountName=stprodcontoso01", enabled: true, expires: "", version: "77be02" },
    ],
    keys: [{ name: "cmk-storage", keyType: "RSA-HSM", size: "3072", rotation: true }],
    certificates: [{ name: "wildcard-contoso", subject: "CN=*.contoso.com", issuer: "DigiCert", expires: "2027-03-01" }],
  });
  mergeProps("res-nsg-web", {
    securityRules: [
      { priority: 100, name: "Allow-HTTPS-Inbound", direction: "Inbound", port: "443", protocol: "TCP", source: "Internet", destination: "Any", access: "Allow" },
      { priority: 110, name: "Allow-HTTP-Inbound", direction: "Inbound", port: "80", protocol: "TCP", source: "Internet", destination: "Any", access: "Allow" },
      { priority: 300, name: "Allow-RDP-Temp", direction: "Inbound", port: "3389", protocol: "TCP", source: "Any", destination: "Any", access: "Allow" },
      { priority: 4000, name: "Deny-All-Inbound-Custom", direction: "Inbound", port: "*", protocol: "Any", source: "Any", destination: "Any", access: "Deny" },
    ],
  });
  mergeProps("res-vnet-hub", {
    subnetList: [
      { name: "snet-web", prefix: "10.0.1.0/24", nsg: "nsg-web", delegation: "None", privateEndpointPolicies: false },
      { name: "snet-data", prefix: "10.0.2.0/24", nsg: "", delegation: "None", privateEndpointPolicies: true },
      { name: "AzureBastionSubnet", prefix: "10.0.250.0/26", nsg: "", delegation: "None", privateEndpointPolicies: false },
      { name: "GatewaySubnet", prefix: "10.0.255.0/27", nsg: "", delegation: "None", privateEndpointPolicies: false },
    ],
    subnets: 4,
    peerings: [],
    routes: [{ name: "default-to-firewall", prefix: "0.0.0.0/0", nextHopType: "VirtualAppliance", nextHopIp: "10.0.3.4" }],
  });
  mergeProps("res-sql-prod", {
    databases: [
      { name: "contosodb", tier: "General Purpose", maxSizeGb: 250, geoReplica: true, tde: true },
      { name: "reportingdb", tier: "Serverless", maxSizeGb: 64, geoReplica: false, tde: true },
    ],
    firewallRules: [
      { name: "AllowAzureServices", startIp: "0.0.0.0", endIp: "0.0.0.0" },
      { name: "office-madrid", startIp: "83.44.10.0", endIp: "83.44.10.255" },
    ],
  });
  mergeProps("res-app-web", {
    appSettings: [
      { name: "NODE_ENV", value: "production", slotSetting: false, keyVaultRef: false },
      { name: "DB_PASSWORD", value: "@Microsoft.KeyVault(SecretUri=https://kv-contoso-prod.vault.azure.net/secrets/sql-admin-password)", slotSetting: true, keyVaultRef: true },
      { name: "APPLICATIONINSIGHTS_CONNECTION_STRING", value: "InstrumentationKey=0000-demo", slotSetting: false, keyVaultRef: false },
    ],
    slots: [{ name: "staging", trafficPct: 0, status: "Running" }],
    customDomains: [{ name: "www.contoso.com", ssl: "SNI SSL", certificate: "App Service Managed" }],
  });
  mergeProps("res-acr", {
    repositories: [
      { name: "contoso/web", tags: "latest, 1.4.2", sizeMb: 212 },
      { name: "contoso/api", tags: "latest, 2.0.0", sizeMb: 148 },
    ],
  });
  mergeProps("res-vm-win01", {
    dataDisks: [{ name: "vm-win-01-data01", lun: 0, sizeGb: 256, sku: "Premium_LRS", caching: "ReadOnly" }],
    extensions: [{ name: "AzureMonitorAgent", version: "1.*", status: "Provisioning succeeded" }],
  });

  const insertRes = db.prepare(
    `INSERT OR IGNORE INTO az_resources (tenant_id, id, name, type, resource_group_id, location, sku, properties, tags, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const add = (id, name, type, rg, loc, sku, props, tags, status, days) => {
    const exists = db.prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(t, rg);
    if (!exists) return;
    const created = daysAgo(days);
    insertRes.run(t, id, name, type, rg, loc, sku, JSON.stringify(props), JSON.stringify(tags || {}), status, created, created);
  };

  add("res-vnet-spoke", "vnet-spoke-app", "Microsoft.Network/virtualNetworks", "rg-web-prod", "westeurope", "—",
    { addressSpace: "10.1.0.0/16", subnets: 2, dns: "Azure provided",
      subnetList: [
        { name: "snet-app", prefix: "10.1.1.0/24", nsg: "nsg-web", delegation: "None", privateEndpointPolicies: false },
        { name: "snet-pe", prefix: "10.1.2.0/24", nsg: "", delegation: "None", privateEndpointPolicies: true },
      ],
      peerings: [] },
    { env: "prod" }, "Active", 400);
  add("res-aks-prod", "aks-contoso-prod", "Microsoft.ContainerService/managedClusters", "rg-web-prod", "westeurope", "Standard",
    { kubernetesVersion: "1.30.4", tier: "Standard", nodeSize: "Standard_D4s_v3", nodeCount: 3, networkPlugin: "Azure CNI Overlay", entraRbac: true, privateCluster: false, monitoring: true,
      nodePools: [
        { name: "system", mode: "System", vmSize: "Standard_D2s_v3", count: 3, autoscale: true, osType: "Linux" },
        { name: "apps", mode: "User", vmSize: "Standard_D4s_v3", count: 2, autoscale: true, osType: "Linux" },
      ],
      namespaces: [
        { name: "ingress-nginx", pods: 2, networkPolicy: true },
        { name: "contoso-api", pods: 6, networkPolicy: true },
      ] },
    { env: "prod", team: "platform" }, "Running", 220);
  add("res-func-orders", "func-contoso-orders", "Microsoft.Web/sites/functionapp", "rg-app-dev", "eastus", "Consumption",
    { runtime: "Node 20", hostingPlan: "Consumption", storageAccount: "stprodcontoso01", httpsOnly: false, appInsights: true,
      functions: [
        { name: "CreateOrder", trigger: "HTTP", authLevel: "function", enabled: true },
        { name: "ProcessOrderQueue", trigger: "Service Bus", authLevel: "function", enabled: true },
        { name: "NightlyCleanup", trigger: "Timer", authLevel: "function", enabled: true },
      ],
      appSettings: [{ name: "SB_CONNECTION_STRING", value: "Endpoint=sb://sb-contoso-dev.servicebus.windows.net/;SharedAccessKey=demo" }] },
    { env: "dev" }, "Running", 150);
  add("res-cosmos", "cosmos-contoso-catalog", "Microsoft.DocumentDB/databaseAccounts", "rg-data-prod", "westeurope", "Provisioned",
    { api: "NoSQL", capacityMode: "Provisioned", consistency: "Session", multiRegionWrites: false, backupPolicy: "Continuous (7 days)", publicNetworkAccess: false,
      containers: [
        { database: "catalog", name: "products", partitionKey: "/categoryId", throughput: 1000, autoscale: true },
        { database: "catalog", name: "carts", partitionKey: "/userId", throughput: 400, autoscale: false },
      ],
      regions: [{ name: "northeurope", role: "Read", failoverPriority: 1 }] },
    { env: "prod", data: "catalog" }, "Active", 300);
  add("res-rsv", "rsv-contoso-prod", "Microsoft.RecoveryServices/vaults", "rg-data-prod", "westeurope", "Standard",
    { redundancy: "GeoRedundant", softDelete: true, crossRegionRestore: true, immutability: "Disabled",
      backupItems: [{ name: "sql-contoso-prod", workload: "SQL in Azure VM", policy: "Daily-30d", lastBackup: "Succeeded" }],
      policies: [
        { name: "DefaultPolicy", frequency: "Daily", retentionDays: 30, instantRestoreDays: 2 },
        { name: "EnhancedPolicy", frequency: "Hourly (4h)", retentionDays: 30, instantRestoreDays: 7 },
      ] },
    { env: "prod" }, "Active", 500);
  add("res-agw", "agw-contoso-prod", "Microsoft.Network/applicationGateways", "rg-web-prod", "westeurope", "WAF_v2",
    { tier: "WAF_v2", minCapacity: 2, maxCapacity: 10, wafMode: "Detection", http2: true, subnet: "vnet-hub/snet-agw",
      backendPools: [
        { name: "pool-web", targets: "app-contoso-web.azurewebsites.net", probePath: "/health" },
        { name: "pool-legacy", targets: "", probePath: "/" },
      ],
      routingRules: [
        { name: "rule-https", listener: "HTTPS:443", path: "/*", backendPool: "pool-web", priority: 100 },
        { name: "rule-legacy", listener: "HTTPS:443", path: "/legacy/*", backendPool: "pool-legacy", priority: 200 },
      ] },
    { env: "prod" }, "Active", 360);
  add("res-sb", "sb-contoso-dev", "Microsoft.ServiceBus/namespaces", "rg-app-dev", "eastus", "Standard",
    { skuName: "Standard", minTls: "1.2", localAuth: true,
      queues: [
        { name: "orders", maxSizeMb: 1024, sessions: true, deadLettering: true, activeMessages: 42 },
        { name: "orders-poison", maxSizeMb: 1024, sessions: false, deadLettering: false, activeMessages: 3 },
      ],
      topics: [{ name: "order-events", subscriptions: 3 }] },
    { env: "dev" }, "Active", 140);
  add("res-disk-orphan", "disk-old-sql-data", "Microsoft.Compute/disks", "rg-app-dev", "eastus", "Premium_LRS",
    { diskSku: "Premium_LRS", sizeGb: 512, attachedTo: "", encryption: "Platform-managed key" },
    { env: "dev" }, "Active", 260);
  add("res-dns", "contoso.com", "Microsoft.Network/dnsZones", "rg-web-prod", "global", "—",
    { zoneType: "Public",
      records: [
        { name: "@", type: "A", value: "20.61.14.22", ttl: 3600 },
        { name: "www", type: "CNAME", value: "app-contoso-web.azurewebsites.net", ttl: 3600 },
        { name: "@", type: "MX", value: "10 contoso-com.mail.protection.outlook.com", ttl: 3600 },
        { name: "asuid.www", type: "TXT", value: "7F3A9C...domain-verification", ttl: 3600 },
      ] },
    { env: "prod" }, "Active", 650);

  const insertLock = db.prepare(
    "INSERT OR IGNORE INTO az_locks (tenant_id, id, name, scope, scope_label, level, notes, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
  );
  if (db.prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND id = 'rg-data-prod'").get(t)) {
    insertLock.run(t, "lock-1", "lock-data-nodelete", "rg:rg-data-prod", "rg-data-prod", "CanNotDelete", "Datos clasificados: impedir borrado accidental", "ana@contoso.onmicrosoft.com", daysAgo(200));
  }
  if (db.prepare("SELECT id FROM az_resources WHERE tenant_id = ? AND id = 'res-kv-prod'").get(t)) {
    insertLock.run(t, "lock-2", "lock-kv-readonly", "resource:res-kv-prod", "kv-contoso-prod", "ReadOnly", "Cambios solo vía pipeline", "ana@contoso.onmicrosoft.com", daysAgo(90));
  }

  const insertPolicy = db.prepare(
    `INSERT OR IGNORE INTO az_policy_assignments (tenant_id, id, policy_id, name, scope, scope_label, effect, parameters, enabled, created_by, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const prodSub = "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10";
  if (db.prepare("SELECT id FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(t, prodSub)) {
    insertPolicy.run(t, "pa-1", "allowed-locations", "Allowed locations - EU", `subscription:${prodSub}`, "Production", "Deny",
      JSON.stringify({ locations: "westeurope,northeurope,spaincentral,global" }), 1, "ana@contoso.onmicrosoft.com", daysAgo(400));
    insertPolicy.run(t, "pa-3", "storage-redundancy", "Storage must be zone/geo redundant", `subscription:${prodSub}`, "Production", "Audit",
      "{}", 1, "ana@contoso.onmicrosoft.com", daysAgo(150));
  }
  insertPolicy.run(t, "pa-2", "require-tag", "Require env tag", "tenant", "Tenant Root Group", "Audit", JSON.stringify({ tagName: "env" }), 1, "ana@contoso.onmicrosoft.com", daysAgo(300));
  insertPolicy.run(t, "pa-4", "nsg-no-mgmt-from-internet", "Block RDP/SSH from Internet", "tenant", "Tenant Root Group", "Audit", "{}", 1, "ana@contoso.onmicrosoft.com", daysAgo(120));
  insertPolicy.run(t, "pa-5", "keyvault-purge-protection", "Key Vault purge protection", "tenant", "Tenant Root Group", "Audit", "{}", 1, "ana@contoso.onmicrosoft.com", daysAgo(100));

  if (db.prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND id = 'rg-web-prod'").get(t)) {
    db.prepare(
      `INSERT OR IGNORE INTO az_deployments (tenant_id, id, name, resource_group_id, resource_group_name, subscription_id, mode, status, template, parameters, outputs, changes, error, duration_ms, principal, created_at)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    ).run(
      t, "dep-1", "webapp-release-142", "rg-web-prod", "rg-web-prod", prodSub, "Incremental", "Succeeded",
      JSON.stringify({ $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#", contentVersion: "1.0.0.0", resources: [] }),
      "{}", JSON.stringify({ url: { type: "string", value: "https://app-contoso-web.azurewebsites.net" } }),
      JSON.stringify([{ changeType: "NoChange", name: "app-contoso-web", type: "Microsoft.Web/sites" }]),
      null, 41230, "diego@contoso.onmicrosoft.com", daysAgo(12)
    );
  }

  db.prepare("INSERT INTO az_settings (tenant_id, key, value) VALUES (?, 'seeded_v2', ?) ON CONFLICT(tenant_id, key) DO UPDATE SET value = excluded.value").run(t, now);
}

// Datos de demostración de la etapa 3: Databricks + ADLS Gen2, App Configuration, Entra ID (OIDC),
// Durable Functions, Event Hubs, Azure Monitor, SQL DR, complementos de AKS, Azure DevOps y conectividad.
function seedV3(db, t) {
  const now = new Date().toISOString();
  const readProps = (id) => {
    const row = db.prepare("SELECT properties FROM az_resources WHERE tenant_id = ? AND id = ?").get(t, id);
    if (!row) return null;
    try {
      return JSON.parse(row.properties || "{}");
    } catch {
      return {};
    }
  };
  const mergeProps = (id, extra) => {
    const props = readProps(id);
    if (!props) return;
    db.prepare("UPDATE az_resources SET properties = ? WHERE tenant_id = ? AND id = ?").run(JSON.stringify({ ...props, ...extra }), t, id);
  };
  const insertRes = db.prepare(
    `INSERT OR IGNORE INTO az_resources (tenant_id, id, name, type, resource_group_id, location, sku, properties, tags, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const add = (id, name, type, rg, loc, sku, props, tags, status, days) => {
    if (!db.prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(t, rg)) return;
    const created = daysAgo(days);
    insertRes.run(t, id, name, type, rg, loc, sku, JSON.stringify(props), JSON.stringify(tags || {}), status, created, created);
  };

  // --- Datos: ADLS Gen2 + Databricks (Unity Catalog, DAB, MLflow) ---
  add("res-st-datalake", "stcontosodatalake", "Microsoft.Storage/storageAccounts", "rg-data-prod", "westeurope", "Standard_ZRS",
    { perf: "Standard", replication: "ZRS", kind: "StorageV2", accessTier: "Hot", isHnsEnabled: true, sftp: false, nfsV3: false, minTls: "TLS1_2", allowSharedKeyAccess: false,
      containers: [
        { name: "raw", publicAccess: "Private", immutable: false, blobs: 128400 },
        { name: "curated", publicAccess: "Private", immutable: false, blobs: 9320 },
        { name: "unity-catalog", publicAccess: "Private", immutable: false, blobs: 4100 },
        { name: "capture", publicAccess: "Private", immutable: false, blobs: 2210 },
      ],
      aclEntries: [
        { filesystem: "raw", path: "/", principalType: "group", principal: "grp-data-engineers", permissions: "rwx", defaultAcl: true },
        { filesystem: "raw", path: "/sales", principalType: "servicePrincipal", principal: "dbw-contoso-analytics (access connector)", permissions: "r-x", defaultAcl: false },
        { filesystem: "curated", path: "/", principalType: "group", principal: "grp-data-analysts", permissions: "r-x", defaultAcl: true },
        { filesystem: "curated", path: "/", principalType: "other", principal: "other", permissions: "---", defaultAcl: false },
      ] },
    { env: "prod", data: "lakehouse" }, "Active", 210);
  add("res-dbw", "dbw-contoso-analytics", "Microsoft.Databricks/workspaces", "rg-data-prod", "westeurope", "Premium",
    { pricingTier: "Premium", unityCatalog: true, metastore: "uc-metastore-westeurope", secureClusterConnectivity: true, vnetInjection: true, publicNetworkAccess: true, managedResourceGroup: "databricks-rg-dbw-contoso-analytics",
      clusters: [
        { name: "etl-shared", runtime: "15.4 LTS", nodeType: "Standard_DS3_v2", workers: 2, autoscaleMax: 6, autoterminateMin: 60, accessMode: "Shared", state: "Running" },
        { name: "ml-gpu", runtime: "15.4 LTS ML", nodeType: "Standard_NC4as_T4_v3", workers: 1, autoscaleMax: 0, autoterminateMin: 0, accessMode: "Single user", state: "Terminated" },
      ],
      jobs: [
        { name: "bronze-to-silver", taskType: "DLT pipeline", compute: "Serverless", schedule: "0 0 2 * * ?", lastRun: "Succeeded" },
        { name: "churn-training", taskType: "Notebook", compute: "ml-gpu", schedule: "0 0 4 ? * MON", lastRun: "Failed" },
      ],
      catalogs: [
        { name: "main", schema: "sales", catalogType: "Managed", storageRoot: "abfss://unity-catalog@stcontosodatalake.dfs.core.windows.net/", owner: "grp-data-engineers", tables: 14 },
        { name: "ml", schema: "churn", catalogType: "Managed", storageRoot: "abfss://unity-catalog@stcontosodatalake.dfs.core.windows.net/ml", owner: "grp-ml-engineers", tables: 3 },
      ],
      secretScopes: [{ name: "kv-prod", backend: "Azure Key Vault", keyVault: "kv-contoso-prod" }],
      bundles: [
        { name: "sales-etl", target: "dev", mode: "development", gitRef: "feature/scd2", resources: 3, lastDeploy: "Succeeded" },
        { name: "sales-etl", target: "prod", mode: "production", gitRef: "main", resources: 3, lastDeploy: "Succeeded" },
      ],
      experiments: [{ name: "/Shared/churn-model", runs: 46, bestMetric: "val_auc=0.912" }],
      registeredModels: [
        { name: "ml.churn.churn_model", version: 3, alias: "champion", flavor: "xgboost" },
        { name: "ml.churn.churn_model", version: 4, alias: "challenger", flavor: "xgboost" },
      ],
      servingEndpoints: [{ name: "churn-endpoint", model: "ml.churn.churn_model", version: 3, workloadSize: "Small", scaleToZero: true, trafficPct: 100, state: "Ready" }] },
    { env: "prod", data: "lakehouse", team: "data" }, "Active", 200);

  // --- Configuración e identidades ---
  add("res-appcs", "appcs-contoso", "Microsoft.AppConfiguration/configurationStores", "rg-web-prod", "westeurope", "Standard",
    { skuName: "Standard", localAuth: true, publicNetworkAccess: true, softDeleteDays: 7, purgeProtection: true,
      keyValues: [
        { name: "Orders:Api:BaseUrl", label: "prod", value: "https://apim-contoso.azure-api.net/orders", contentType: "text/plain", locked: false },
        { name: "Orders:Api:BaseUrl", label: "dev", value: "https://func-contoso-orders.azurewebsites.net/api", contentType: "text/plain", locked: false },
        { name: "Orders:Db:Password", label: "prod", value: "https://kv-contoso-prod.vault.azure.net/secrets/sql-admin-password", contentType: "application/vnd.microsoft.appconfig.keyvaultref+json;charset=utf-8", locked: true },
        { name: "Payments:ApiKey", label: "prod", value: "sk_live_demo_123", contentType: "text/plain", locked: false },
        { name: "Logging", label: "", value: "{\"LogLevel\":{\"Default\":\"Warning\"}}", contentType: "application/json", locked: false },
      ],
      featureFlags: [
        { name: "NewCheckout", label: "prod", enabled: true, filter: "Microsoft.Percentage", filterValue: "20" },
        { name: "BetaRecommendations", label: "prod", enabled: true, filter: "Microsoft.Targeting", filterValue: "grp-beta-testers" },
      ],
      replicas: [] },
    { env: "prod" }, "Active", 120);
  add("res-appreg-gh", "sp-github-deploy", "Microsoft.Graph/applications", "rg-web-prod", "global", "—",
    { signInAudience: "AzureADMyOrg", appIdUri: "", servicePrincipal: true, assignmentRequired: false,
      clientSecrets: [{ name: "legacy-pipeline", expires: new Date(Date.now() + 12 * 86400000).toISOString().slice(0, 10), hint: "Xq~" }],
      certificates: [],
      federatedCredentials: [
        { name: "gh-main", scenario: "GitHub Actions", issuer: "https://token.actions.githubusercontent.com", subject: "repo:contoso/web:ref:refs/heads/main", audience: "api://AzureADTokenExchange" },
        { name: "gh-env-prod", scenario: "GitHub Actions", issuer: "https://token.actions.githubusercontent.com", subject: "repo:contoso/web:environment:prod", audience: "api://AzureADTokenExchange" },
      ],
      apiPermissions: [{ api: "Microsoft Graph", name: "User.Read", permType: "Delegated", adminConsent: true }],
      redirectUris: [],
      roleAssignments: [
        { name: "Contributor", scope: "/subscriptions/b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10/resourceGroups/rg-web-prod" },
        { name: "AcrPush", scope: "/subscriptions/c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d/resourceGroups/rg-app-dev/providers/Microsoft.ContainerRegistry/registries/acrcontoso" },
      ] },
    { env: "prod", owner: "platform" }, "Active", 160);
  add("res-grp-data", "grp-data-engineers", "Microsoft.Graph/groups", "rg-data-prod", "global", "—",
    { groupType: "Security", membershipType: "Assigned", dynamicRule: "", roleAssignable: false,
      members: [
        { name: "marta@contoso.onmicrosoft.com", memberType: "User" },
        { name: "diego@contoso.onmicrosoft.com", memberType: "User" },
        { name: "dbw-contoso-analytics (access connector)", memberType: "Managed identity" },
      ],
      roleAssignments: [{ name: "Storage Blob Data Contributor", scope: "/subscriptions/b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10/resourceGroups/rg-data-prod/providers/Microsoft.Storage/storageAccounts/stcontosodatalake" }] },
    { env: "prod" }, "Active", 300);
  mergeProps("res-id-deploy", {
    federatedCredentials: [
      { name: "aks-contoso-api", scenario: "Kubernetes (AKS workload identity)", issuer: aksIssuerUrl("westeurope", "aks-contoso-prod"), subject: "system:serviceaccount:contoso-api:api-sa", audience: "api://AzureADTokenExchange" },
    ],
    roleAssignments: [{ name: "Key Vault Secrets User", scope: "/subscriptions/b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10/resourceGroups/rg-web-prod/providers/Microsoft.KeyVault/vaults/kv-contoso-prod" }],
  });

  // --- AKS: complementos, GitOps, workload identity ---
  const aks = readProps("res-aks-prod");
  if (aks) {
    mergeProps("res-aks-prod", {
      upgradeChannel: "patch",
      nodeOsUpgradeChannel: "NodeImage",
      oidcIssuer: true,
      workloadIdentity: true,
      networkPolicy: "azure",
      keyVaultSecretsProvider: true,
      istioServiceMesh: false,
      azurePolicy: false,
      defenderForContainers: false,
      managedPrometheus: true,
      imageCleaner: false,
      disableLocalAccounts: false,
      extensions: [{ name: "microsoft.flux", version: "1.14.1", state: "Succeeded" }],
      fluxConfigurations: [
        { name: "cluster-config", namespace: "flux-system", scope: "cluster", repoUrl: "https://github.com/contoso/gitops", branch: "main", path: "./clusters/prod", syncIntervalMin: 10, compliance: "Compliant" },
      ],
      serviceAccounts: [
        { namespace: "contoso-api", name: "api-sa", identity: "id-contoso-deploy", clientId: fakeGuid("mi:id-contoso-deploy") },
        { namespace: "contoso-api", name: "worker-sa", identity: "id-contoso-deploy", clientId: fakeGuid("mi:id-contoso-deploy") },
      ],
    });
  }

  // --- Durable Functions ---
  const func = readProps("res-func-orders");
  if (func) {
    mergeProps("res-func-orders", {
      durableBackend: "Azure Storage",
      taskHub: "OrdersHub",
      functions: [
        ...(func.functions || []).map((f) => (f.name === "NightlyCleanup" ? { ...f, source: "0 0 3 * * *" } : f)),
        { name: "OrderSaga", trigger: "Durable orchestration", source: "", authLevel: "function", enabled: true },
        { name: "ReserveStock", trigger: "Durable activity", source: "", authLevel: "function", enabled: true },
        { name: "ChargePayment", trigger: "Durable activity", source: "", authLevel: "function", enabled: true },
        { name: "StartOrderSaga", trigger: "Durable client (HTTP starter)", source: "", authLevel: "function", enabled: true },
        { name: "TelemetryIngest", trigger: "Event Hub", source: "evh-contoso-telemetry/telemetry", authLevel: "function", enabled: true },
      ],
      orchestrations: [
        { name: "a3f1c9e0b2", orchestrator: "OrderSaga", pattern: "Function chaining", status: "Completed", output: "{\"orderId\":1042,\"status\":\"Paid\"}" },
        { name: "7bd04e11aa", orchestrator: "OrderSaga", pattern: "Function chaining", status: "Failed", output: "ChargePayment: PaymentDeclined (compensated)" },
        { name: "c90e3f7d21", orchestrator: "OrderSaga", pattern: "Function chaining", status: "Running", output: "" },
      ],
    });
  }

  // --- Event Hubs (Kafka, consumer groups, Capture) ---
  add("res-evh", "evh-contoso-telemetry", "Microsoft.EventHub/namespaces", "rg-data-prod", "westeurope", "Standard",
    { skuName: "Standard", throughputUnits: 2, autoInflate: true, kafka: true, zoneRedundant: true, localAuth: true, minTls: "1.2",
      hubs: [
        { name: "telemetry", partitions: 8, retentionHours: 72, capture: true, captureDestination: "stcontosodatalake/capture", cleanupPolicy: "Delete" },
        { name: "orders-cdc", partitions: 4, retentionHours: 168, capture: false, captureDestination: "", cleanupPolicy: "Compact" },
      ],
      consumerGroups: [
        { hub: "telemetry", name: "$Default", userMetadata: "" },
        { hub: "telemetry", name: "func-ingest", userMetadata: "Azure Functions" },
        { hub: "telemetry", name: "databricks-stream", userMetadata: "Structured Streaming" },
        { hub: "orders-cdc", name: "$Default", userMetadata: "" },
      ] },
    { env: "prod", data: "streaming" }, "Active", 180);

  // --- Observabilidad ---
  mergeProps("res-appi", {
    ingestionMode: "Workspace-based",
    samplingPct: 50,
    localAuth: true,
    availabilityTests: [
      { name: "web-home", kind: "Standard", url: "https://app-contoso-web.azurewebsites.net/", frequencySec: "300", locations: 5, expectedStatus: 200, sslCheck: true, lastResult: "Passed" },
      { name: "api-health", kind: "Standard", url: "https://app-contoso-web.azurewebsites.net/health", frequencySec: "300", locations: 5, expectedStatus: 200, sslCheck: true, lastResult: "Failed" },
    ],
  });
  mergeProps("res-log", {
    tables: [
      { name: "ContainerLogV2", plan: "Basic", retentionDays: 30, totalRetentionDays: 90 },
      { name: "AppRequests", plan: "Analytics", retentionDays: 90, totalRetentionDays: 365 },
      { name: "AuditTrail_CL", plan: "Auxiliary", retentionDays: 30, totalRetentionDays: 2555 },
    ],
  });
  add("res-ag", "ag-oncall", "Microsoft.Insights/actionGroups", "rg-web-prod", "global", "—",
    { shortName: "oncall", enabled: true,
      receivers: [
        { name: "platform-team", receiverType: "Email", target: "platform@contoso.com", commonAlertSchema: true },
        { name: "teams-webhook", receiverType: "Webhook", target: "https://contoso.webhook.office.com/alerts", commonAlertSchema: true },
        { name: "itsm", receiverType: "ITSM", target: "ServiceNow - contoso", commonAlertSchema: true },
      ] },
    { env: "prod" }, "Active", 400);
  add("res-dcr", "dcr-linux-syslog", "Microsoft.Insights/dataCollectionRules", "rg-data-prod", "westeurope", "—",
    { platform: "Linux", destination: "log-contoso", transformKql: "source | where SeverityLevel != 'debug'",
      dataSources: [
        { name: "syslog-auth", sourceType: "Syslog", stream: "Microsoft-Syslog", samplingSec: 60, filter: "auth,authpriv: Warning" },
        { name: "perf-basic", sourceType: "Performance counters", stream: "Microsoft-Perf", samplingSec: 60, filter: "\\Processor(*)\\% Processor Time" },
      ],
      associations: [{ name: "vm-linux-01" }] },
    { env: "prod" }, "Active", 150);
  add("res-amw", "amw-contoso-prod", "Microsoft.Monitor/accounts", "rg-web-prod", "westeurope", "—",
    { samplesPerMonthM: 800, publicNetworkAccess: true,
      linkedClusters: [{ name: "aks-contoso-prod", scrape: "Default targets" }],
      ruleGroups: [
        { name: "KubePodCrashLooping", ruleType: "Alert", expression: "max_over_time(kube_pod_container_status_waiting_reason{reason=\"CrashLoopBackOff\"}[5m]) >= 1", forMin: 15, severity: "Sev2", actionGroup: "ag-oncall" },
        { name: "namespace:cpu:rate5m", ruleType: "Recording", expression: "sum(rate(container_cpu_usage_seconds_total[5m])) by (namespace)", forMin: 0, severity: "Sev4", actionGroup: "" },
      ] },
    { env: "prod" }, "Active", 140);
  add("res-amg", "amg-contoso", "Microsoft.Dashboard/grafana", "rg-web-prod", "westeurope", "Standard",
    { skuName: "Standard", majorVersion: "11", zoneRedundancy: false, apiKeys: false, publicNetworkAccess: true,
      dataSources: [
        { name: "Azure Monitor", dsType: "Azure Monitor", target: "Managed identity" },
        { name: "Managed Prometheus", dsType: "Azure Managed Prometheus", target: "amw-contoso-prod" },
      ],
      dashboards: [
        { name: "Kubernetes / Compute Resources / Namespace (Pods)", folder: "Managed Prometheus", source: "Azure Monitor (built-in)" },
        { name: "Orders SLO", folder: "Contoso", source: "Provisioned (GitOps)" },
      ] },
    { env: "prod" }, "Active", 130);

  // --- SQL: DR (grupo de conmutación) y retención de copias ---
  add("res-sql-dr", "sql-contoso-dr", "Microsoft.Sql/servers", "rg-data-prod", "northeurope", "General Purpose",
    { adminLogin: "sqladmin", database: "contosodb", edition: "General Purpose", entraAdmin: "grp-sql-admins", entraOnlyAuth: false, minTls: "1.2", publicNetworkAccess: false, auditing: true, defenderForSql: true,
      databases: [{ name: "contosodb", tier: "General Purpose", maxSizeGb: 250, geoReplica: false, tde: true }],
      firewallRules: [] },
    { env: "prod", role: "dr" }, "Active", 330);
  mergeProps("res-sql-prod", {
    entraAdmin: "grp-sql-admins",
    entraOnlyAuth: false,
    minTls: "1.2",
    publicNetworkAccess: true,
    auditing: true,
    defenderForSql: false,
    failoverGroups: [{ name: "fog-contoso", partnerServer: "sql-contoso-dr", policy: "Automatic", graceHours: 1, databases: "contosodb", role: "Primary" }],
    backupRetention: [
      { name: "contosodb", pitrDays: 14, diffHours: "12", ltrWeekly: "P4W", ltrMonthly: "P12M", ltrYearly: "P5Y", redundancy: "Geo" },
      { name: "reportingdb", pitrDays: 7, diffHours: "24", ltrWeekly: "None", ltrMonthly: "None", ltrYearly: "None", redundancy: "Local" },
    ],
  });

  // --- Copias: Backup for AKS + Site Recovery ---
  add("res-bvault", "bvault-contoso-prod", "Microsoft.DataProtection/backupVaults", "rg-data-prod", "westeurope", "—",
    { redundancy: "GeoRedundant", softDelete: true, crossRegionRestore: true, immutability: "Unlocked",
      backupInstances: [{ name: "stcontosodatalake", datasourceType: "Azure Blobs (operational)", policy: "blobs-30d", status: "Protection configured" }],
      policies: [
        { name: "blobs-30d", datasourceType: "Azure Blobs (operational)", everyHours: "24", retentionDays: 30, tier: "Operational" },
        { name: "aks-daily", datasourceType: "Azure Kubernetes Service", everyHours: "24", retentionDays: 14, tier: "Operational" },
      ] },
    { env: "prod" }, "Active", 90);
  const rsv = readProps("res-rsv");
  if (rsv) {
    mergeProps("res-rsv", {
      replicatedItems: [{ name: "vm-win-01", sourceRegion: "westeurope", targetRegion: "northeurope", rpoMinutes: 4, health: "Healthy", failoverState: "Protected", lastTestFailover: "Not done" }],
    });
  }

  // --- DevOps: Azure DevOps → GitHub Enterprise ---
  add("res-ado", "contoso-devops", "Microsoft.VisualStudio/account", "rg-app-dev", "westeurope", "—",
    { hostedParallelJobs: 3, selfHostedParallelJobs: 2, basicUsers: 18, entraConnected: true, githubEnterpriseOrg: "contoso-enterprise",
      projects: [
        { name: "Contoso.Web", process: "Agile", visibility: "Private", versionControl: "Git" },
        { name: "Legacy.ERP", process: "CMMI", visibility: "Private", versionControl: "TFVC" },
      ],
      repos: [
        { project: "Contoso.Web", name: "web", defaultBranch: "main", branchPolicy: true },
        { project: "Contoso.Web", name: "infra-terraform", defaultBranch: "main", branchPolicy: true },
      ],
      pipelines: [
        { project: "Contoso.Web", name: "web-ci", kind: "YAML", yamlPath: "azure-pipelines.yml", agentPool: "Azure Pipelines", lastRun: "Succeeded" },
        { project: "Contoso.Web", name: "infra-plan-apply", kind: "YAML", yamlPath: "pipelines/terraform.yml", agentPool: "mdp-linux", lastRun: "Partially succeeded" },
        { project: "Legacy.ERP", name: "erp-release", kind: "Classic release", yamlPath: "", agentPool: "onprem-windows", lastRun: "Failed" },
      ],
      serviceConnections: [
        { project: "Contoso.Web", name: "sc-azure-prod", connType: "Azure Resource Manager", authScheme: "Workload identity federation", scope: "/subscriptions/b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10" },
        { project: "Contoso.Web", name: "sc-azure-dev-legacy", connType: "Azure Resource Manager", authScheme: "Service principal (secret)", scope: "/subscriptions/c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d" },
        { project: "Contoso.Web", name: "sc-acr", connType: "Docker Registry", authScheme: "Managed identity", scope: "acrcontoso.azurecr.io" },
      ],
      agentPools: [
        { name: "Azure Pipelines", poolType: "Microsoft-hosted", agents: 3 },
        { name: "mdp-linux", poolType: "Managed DevOps Pool", agents: 4 },
        { name: "onprem-windows", poolType: "Self-hosted", agents: 2 },
      ],
      variableGroups: [{ project: "Contoso.Web", name: "prod-secrets", keyVault: "kv-contoso-prod", variables: 6 }],
      githubMigrations: [
        { project: "Contoso.Web", name: "web", targetOrg: "contoso-enterprise", tool: "GEI (gh ado2gh)", status: "Succeeded" },
        { project: "Contoso.Web", name: "infra-terraform", targetOrg: "contoso-enterprise", tool: "GEI (gh ado2gh)", status: "Pending" },
      ] },
    { env: "dev", owner: "platform" }, "Active", 900);

  // --- Conectividad ---
  add("res-natgw", "ng-contoso-hub", "Microsoft.Network/natGateways", "rg-web-prod", "westeurope", "Standard",
    { idleTimeoutMin: 4, publicIps: 2, zone: "1", subnetAssociations: [{ name: "vnet-spoke-app/snet-app" }] },
    { env: "prod" }, "Active", 200);
  add("res-lng", "lng-onprem-madrid", "Microsoft.Network/localNetworkGateways", "rg-web-prod", "westeurope", "—",
    { gatewayIp: "83.44.10.1", addressPrefixes: "192.168.0.0/16, 172.16.10.0/24", bgpAsn: 65010, bgpPeerIp: "192.168.255.1" },
    { env: "prod" }, "Active", 420);

  db.prepare("INSERT INTO az_settings (tenant_id, key, value) VALUES (?, 'seeded_v3', ?) ON CONFLICT(tenant_id, key) DO UPDATE SET value = excluded.value").run(t, now);
}

function hoursAgo(h) {
  return new Date(Date.now() - h * 3600 * 1000).toISOString();
}

function daysAgo(d) {
  return new Date(Date.now() - d * 24 * 3600 * 1000).toISOString();
}

function seedDatabase(db, t, { username, displayName } = {}) {
  const now = new Date().toISOString();
  const pass = hashPassword("Azure123!");
  const meEmail = identityEmail(username);
  const meName = String(displayName || username || "Admin").trim().slice(0, 80) || "Admin";

  const insertUser = db.prepare(
    "INSERT INTO az_users (tenant_id, id, email, display_name, password_hash, role, last_login, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  );
  // Identidad Azure del propio usuario de la plataforma (no se puede borrar).
  // Sin contraseña utilizable: la autenticación la hace la plataforma.
  insertUser.run(t, "usr-me", meEmail, meName, "!", "Global Administrator", now, now);
  // Si el usuario de la plataforma se llama como un usuario demo, el demo cambia de correo.
  const demoEmail = (local) => {
    const email = `${local}@contoso.onmicrosoft.com`;
    return email === meEmail ? `${local}.demo@contoso.onmicrosoft.com` : email;
  };
  insertUser.run(t, "usr-ana", demoEmail("ana"), "Ana Torres", pass, "Global Administrator", hoursAgo(2), daysAgo(320));
  insertUser.run(t, "usr-diego", demoEmail("diego"), "Diego Ramírez", pass, "Contributor", hoursAgo(26), daysAgo(210));
  insertUser.run(t, "usr-marta", demoEmail("marta"), "Marta López", pass, "Reader", hoursAgo(72), daysAgo(95));

  const insertSub = db.prepare(
    "INSERT INTO az_subscriptions (tenant_id, id, name, offer, state, tenant, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
  );
  insertSub.run(
    t,
    "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10",
    "Production",
    "Pay-As-You-Go",
    "Enabled",
    "contoso.onmicrosoft.com",
    daysAgo(720)
  );
  insertSub.run(
    t,
    "c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d",
    "Development",
    "Pay-As-You-Go",
    "Enabled",
    "contoso.onmicrosoft.com",
    daysAgo(410)
  );
  insertSub.run(
    t,
    "d9f3b4c5-6e7a-4b8c-9d0e-1f2a3b4c5d6e",
    "Sandbox",
    "Enterprise Agreement",
    "Enabled",
    "contoso.onmicrosoft.com",
    daysAgo(150)
  );

  const insertRg = db.prepare(
    "INSERT INTO az_resource_groups (tenant_id, id, name, subscription_id, location, tags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
  );
  insertRg.run(
    t,
    "rg-web-prod",
    "rg-web-prod",
    "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10",
    "westeurope",
    JSON.stringify({ env: "prod", team: "web", costCenter: "CC-1042" }),
    daysAgo(700)
  );
  insertRg.run(
    t,
    "rg-data-prod",
    "rg-data-prod",
    "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10",
    "westeurope",
    JSON.stringify({ env: "prod", data: "classified" }),
    daysAgo(680)
  );
  insertRg.run(
    t,
    "rg-app-dev",
    "rg-app-dev",
    "c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d",
    "eastus",
    JSON.stringify({ env: "dev", team: "web" }),
    daysAgo(300)
  );
  insertRg.run(
    t,
    "rg-lab-sandbox",
    "rg-lab-sandbox",
    "d9f3b4c5-6e7a-4b8c-9d0e-1f2a3b4c5d6e",
    "eastus2",
    JSON.stringify({ env: "sandbox", owner: "diego" }),
    daysAgo(120)
  );

  const insertRes = db.prepare(
    `INSERT INTO az_resources (tenant_id, id, name, type, resource_group_id, location, sku, properties, tags, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );

  const seedResource = (id, name, type, rg, loc, sku, props, tags, status, created) => {
    insertRes.run(t, id, name, type, rg, loc, sku, JSON.stringify(props), JSON.stringify(tags || {}), status, created, created);
  };

  seedResource(
    "res-vm-win01",
    "vm-win-01",
    "Microsoft.Compute/virtualMachines",
    "rg-web-prod",
    "westeurope",
    "Standard_D2s_v3",
    { size: "Standard_D2s_v3", os: "Windows Server 2022", adminUser: "azureuser", vnet: "vnet-hub", publicIp: true },
    { env: "prod", role: "web" },
    "Running",
    daysAgo(540)
  );
  seedResource(
    "res-vm-linux01",
    "vm-linux-01",
    "Microsoft.Compute/virtualMachines",
    "rg-app-dev",
    "eastus",
    "Standard_B2s",
    { size: "Standard_B2s", os: "Ubuntu 24.04 LTS", adminUser: "azureuser", vnet: "vnet-dev", publicIp: false },
    { env: "dev" },
    "Stopped",
    daysAgo(280)
  );
  seedResource(
    "res-stprod01",
    "stprodcontoso01",
    "Microsoft.Storage/storageAccounts",
    "rg-data-prod",
    "westeurope",
    "Standard_LRS",
    { perf: "Standard", replication: "LRS", kind: "StorageV2", accessTier: "Hot" },
    { env: "prod", data: "blobs" },
    "Active",
    daysAgo(690)
  );
  seedResource(
    "res-app-web",
    "app-contoso-web",
    "Microsoft.Web/sites",
    "rg-web-prod",
    "westeurope",
    "S1",
    { runtime: "Node 20 LTS", plan: "asp-contoso-prod", httpsOnly: true },
    { env: "prod" },
    "Running",
    daysAgo(500)
  );
  seedResource(
    "res-asp-prod",
    "asp-contoso-prod",
    "Microsoft.Web/serverFarms",
    "rg-web-prod",
    "westeurope",
    "S1",
    { tier: "S1", capacity: 2 },
    { env: "prod" },
    "Active",
    daysAgo(500)
  );
  seedResource(
    "res-sql-prod",
    "sql-contoso-prod",
    "Microsoft.Sql/servers",
    "rg-data-prod",
    "westeurope",
    "GeneralPurpose",
    { adminLogin: "sqladmin", database: "contosodb", edition: "General Purpose" },
    { env: "prod", data: "classified" },
    "Active",
    daysAgo(650)
  );
  seedResource(
    "res-vnet-hub",
    "vnet-hub",
    "Microsoft.Network/virtualNetworks",
    "rg-web-prod",
    "westeurope",
    "—",
    { addressSpace: "10.0.0.0/16", subnets: 3, dns: "Azure provided" },
    { env: "prod" },
    "Active",
    daysAgo(700)
  );
  seedResource(
    "res-nsg-web",
    "nsg-web",
    "Microsoft.Network/networkSecurityGroups",
    "rg-web-prod",
    "westeurope",
    "—",
    { rules: 4, inboundPorts: "80,443" },
    { env: "prod" },
    "Active",
    daysAgo(690)
  );
  seedResource(
    "res-pip-win01",
    "pip-vm-win-01",
    "Microsoft.Network/publicIPAddresses",
    "rg-web-prod",
    "westeurope",
    "Static",
    { allocation: "Static", ipVersion: "IPv4", dnsLabel: "vm-win-01" },
    { env: "prod" },
    "Active",
    daysAgo(540)
  );
  seedResource(
    "res-kv-prod",
    "kv-contoso-prod",
    "Microsoft.KeyVault/vaults",
    "rg-data-prod",
    "westeurope",
    "Standard",
    { skuName: "Standard", softDelete: 90, purgeProtection: true },
    { env: "prod", data: "secrets" },
    "Active",
    daysAgo(600)
  );
  seedResource(
    "res-acr",
    "acrcontoso",
    "Microsoft.ContainerRegistry/registries",
    "rg-app-dev",
    "eastus",
    "Standard",
    { skuName: "Standard", adminUser: false },
    { env: "dev" },
    "Active",
    daysAgo(250)
  );
  seedResource(
    "res-log",
    "log-contoso",
    "Microsoft.OperationalInsights/workspaces",
    "rg-data-prod",
    "westeurope",
    "PerGB2018",
    { skuName: "PerGB2018", retention: 30, dailyCap: 5 },
    { env: "prod" },
    "Active",
    daysAgo(610)
  );
  seedResource(
    "res-appi",
    "appi-contoso",
    "Microsoft.Insights/components",
    "rg-web-prod",
    "westeurope",
    "web",
    { kind: "web", retention: 90, workspace: "log-contoso" },
    { env: "prod" },
    "Active",
    daysAgo(480)
  );
  seedResource(
    "res-id-deploy",
    "id-contoso-deploy",
    "Microsoft.ManagedIdentity/userAssignedIdentities",
    "rg-app-dev",
    "eastus",
    "—",
    {},
    { env: "dev" },
    "Active",
    daysAgo(200)
  );

  const insertRole = db.prepare(
    "INSERT INTO az_role_assignments (tenant_id, id, scope, scope_label, principal_id, role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
  );
  insertRole.run(t, "ra-me", "subscription:b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10", "Production", "usr-me", "Owner", now);
  insertRole.run(t, "ra-1", "subscription:b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10", "Production", "usr-ana", "Owner", daysAgo(700));
  insertRole.run(t, "ra-2", "subscription:b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10", "Production", "usr-diego", "Contributor", daysAgo(400));
  insertRole.run(t, "ra-3", "subscription:b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10", "Production", "usr-marta", "Reader", daysAgo(300));
  insertRole.run(t, "ra-4", "rg:rg-app-dev", "rg-app-dev", "usr-diego", "Contributor", daysAgo(280));
  insertRole.run(t, "ra-5", "rg:rg-web-prod", "rg-web-prod", "usr-marta", "Reader", daysAgo(260));
  insertRole.run(t, "ra-6", "rg:rg-lab-sandbox", "rg-lab-sandbox", "usr-diego", "Owner", daysAgo(110));

  const insertAlert = db.prepare(
    "INSERT INTO az_alerts (tenant_id, id, name, resource_id, severity, condition, enabled, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  );
  insertAlert.run(t, "al-1", "alert-vm-cpu-high", "res-vm-win01", "Sev2", "Percentage CPU > 80 for 5 minutes", 1, daysAgo(90));
  insertAlert.run(t, "al-2", "alert-web-5xx", "res-app-web", "Sev1", "Http5xx > 10 in 5 minutes", 1, daysAgo(60));
  insertAlert.run(t, "al-3", "alert-storage-latency", "res-stprod01", "Sev3", "SuccessE2ELatency > 500 ms", 1, daysAgo(45));
  insertAlert.run(t, "al-4", "alert-sql-dtu", "res-sql-prod", "Sev2", "DTU percentage > 90 for 10 minutes", 0, daysAgo(30));

  const insertBudget = db.prepare(
    "INSERT INTO az_budgets (tenant_id, id, name, subscription_id, amount, spent, period, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  );
  insertBudget.run(t, "bd-1", "budget-production", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10", 5000, 3245.8, "Monthly", daysAgo(180));
  insertBudget.run(t, "bd-2", "budget-development", "c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d", 1500, 412.35, "Monthly", daysAgo(120));
  insertBudget.run(t, "bd-3", "budget-sandbox", "d9f3b4c5-6e7a-4b8c-9d0e-1f2a3b4c5d6e", 300, 37.2, "Monthly", daysAgo(60));

  const insertLog = db.prepare(
    "INSERT INTO az_activity_log (tenant_id, id, ts, operation, status, level, resource_name, resource_id, principal, subscription_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
  );
  const logs = [
    ["log-1", 0.4, "Start virtual machine", "Succeeded", "Informational", "vm-win-01", "res-vm-win01", "ana@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-2", 1.2, "Update tags", "Succeeded", "Informational", "rg-web-prod", null, "diego@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-3", 3.5, "Deploy web app", "Succeeded", "Informational", "app-contoso-web", "res-app-web", "diego@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-4", 6, "Create or update resource group", "Succeeded", "Informational", "rg-app-dev", null, "ana@contoso.onmicrosoft.com", "c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d"],
    ["log-5", 11, "List storage account keys", "Succeeded", "Informational", "stprodcontoso01", "res-stprod01", "marta@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-6", 14, "Delete public IP address", "Failed", "Error", "pip-old-01", null, "diego@contoso.onmicrosoft.com", "c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d"],
    ["log-7", 22, "Stop virtual machine", "Succeeded", "Informational", "vm-linux-01", "res-vm-linux01", "diego@contoso.onmicrosoft.com", "c7e1a2b3-4d5f-4a6b-8c9d-0e1f2a3b4c5d"],
    ["log-8", 28, "Create alert rule", "Succeeded", "Informational", "alert-web-5xx", null, "ana@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-9", 35, "Update budget", "Succeeded", "Informational", "budget-sandbox", null, "marta@contoso.onmicrosoft.com", "d9f3b4c5-6e7a-4b8c-9d0e-1f2a3b4c5d6e"],
    ["log-10", 44, "Assign role", "Succeeded", "Informational", "rg-web-prod", null, "ana@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-11", 52, "Create virtual network", "Succeeded", "Informational", "vnet-hub", "res-vnet-hub", "ana@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-12", 60, "Restart web app", "Succeeded", "Informational", "app-contoso-web", "res-app-web", "diego@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-13", 70, "Delete resource group", "Failed", "Error", "rg-old-tests", null, "marta@contoso.onmicrosoft.com", "d9f3b4c5-6e7a-4b8c-9d0e-1f2a3b4c5d6e"],
    ["log-14", 82, "Create key vault", "Succeeded", "Informational", "kv-contoso-prod", "res-kv-prod", "ana@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
    ["log-15", 96, "Update SQL database", "Succeeded", "Informational", "sql-contoso-prod", "res-sql-prod", "diego@contoso.onmicrosoft.com", "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10"],
  ];
  for (const [id, h, op, status, level, name, resId, principal, sub] of logs) {
    insertLog.run(t, id, hoursAgo(h), op, status, level, name, resId, principal, sub);
  }

  db.prepare("INSERT INTO az_settings (tenant_id, key, value) VALUES (?, ?, ?)").run(t, "seeded", now);
  db.prepare("INSERT INTO az_settings (tenant_id, key, value) VALUES (?, ?, ?)").run(t, "tenant_name", "Contoso");
}

export function getSetting(tenantId, key, fallback = null) {
  const row = getDb().prepare("SELECT value FROM az_settings WHERE tenant_id = ? AND key = ?").get(tenantIdOf(tenantId), key);
  return row ? row.value : fallback;
}

export function setSetting(tenantId, key, value) {
  getDb()
    .prepare(
      "INSERT INTO az_settings (tenant_id, key, value) VALUES (?, ?, ?) ON CONFLICT(tenant_id, key) DO UPDATE SET value = excluded.value"
    )
    .run(tenantIdOf(tenantId), key, value == null ? null : String(value));
}
