// Catálogo de tipos de recurso de Azure soportados por el simulador.
// Los valores "kind: select" usan valores técnicos reales de Azure (no se traducen).

import { COLLECTIONS, EXTRA_CATEGORIES, NEW_TYPES } from "./catalog-ext.js";
import { FIELD_EXTENSIONS } from "./catalog-v3.js";

export const CATEGORIES = [
  { id: "compute", icon: "vm", color: "#0078d4" },
  { id: "storage", icon: "storage", color: "#0078d4" },
  { id: "web", icon: "globe", color: "#0078d4" },
  { id: "databases", icon: "database", color: "#d13438" },
  { id: "networking", icon: "network", color: "#0078d4" },
  { id: "security", icon: "shield", color: "#107c10" },
  { id: "analytics", icon: "chart", color: "#8764b8" },
  { id: "containers", icon: "box", color: "#0078d4" },
  { id: "identity", icon: "users", color: "#0078d4" },
  ...EXTRA_CATEGORIES,
];

export const RESOURCE_TYPES = [
  {
    type: "Microsoft.Compute/virtualMachines",
    key: "vm",
    category: "compute",
    icon: "vm",
    color: "#0078d4",
    defaultName: "vm-",
    sku: "Standard_D2s_v3",
    cost: 70,
    costMap: {
      Standard_B2s: 38,
      Standard_D2s_v3: 70,
      Standard_D4s_v3: 140,
      Standard_E4s_v3: 180,
      Standard_NC6s_v3: 620,
    },
    defaults: {
      size: "Standard_D2s_v3",
      os: "Windows Server 2022",
      adminUser: "azureuser",
      vnet: "vnet-hub",
      publicIp: true,
    },
    fields: [
      {
        key: "size",
        kind: "select",
        options: ["Standard_B2s", "Standard_D2s_v3", "Standard_D4s_v3", "Standard_E4s_v3", "Standard_NC6s_v3"],
      },
      {
        key: "os",
        kind: "select",
        options: ["Windows Server 2022", "Windows Server 2019", "Ubuntu 24.04 LTS", "Ubuntu 22.04 LTS", "Red Hat Enterprise Linux 9"],
      },
      { key: "adminUser", kind: "text" },
      { key: "vnet", kind: "text" },
      { key: "publicIp", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Storage/storageAccounts",
    key: "storage",
    category: "storage",
    icon: "storage",
    color: "#0078d4",
    defaultName: "st",
    sku: "Standard_LRS",
    cost: 20,
    costMap: { Standard_LRS: 20, Standard_ZRS: 28, Standard_GRS: 45, Premium_LRS: 60 },
    skuField: "skuName",
    defaults: {
      perf: "Standard",
      replication: "LRS",
      kind: "StorageV2",
      accessTier: "Hot",
    },
    fields: [
      { key: "perf", kind: "select", options: ["Standard", "Premium"] },
      { key: "replication", kind: "select", options: ["LRS", "ZRS", "GRS", "GZRS"] },
      { key: "kind", kind: "select", options: ["StorageV2", "BlobStorage", "FileStorage", "BlockBlobStorage"] },
      { key: "accessTier", kind: "select", options: ["Hot", "Cool", "Cold", "Archive"] },
    ],
  },
  {
    type: "Microsoft.Web/sites",
    key: "webapp",
    category: "web",
    icon: "globe",
    color: "#0078d4",
    defaultName: "app-",
    sku: "S1",
    cost: 73,
    defaults: {
      runtime: "Node 20 LTS",
      plan: "asp-contoso-prod",
      httpsOnly: true,
    },
    fields: [
      {
        key: "runtime",
        kind: "select",
        options: ["Node 20 LTS", "Node 22 LTS", ".NET 8", "Python 3.12", "Java 17", "PHP 8.3"],
      },
      { key: "plan", kind: "text" },
      { key: "httpsOnly", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.Web/serverFarms",
    key: "plan",
    category: "web",
    icon: "appservice",
    color: "#0078d4",
    defaultName: "asp-",
    sku: "S1",
    cost: 73,
    costMap: { Free: 0, B1: 13, B2: 26, S1: 73, S2: 146, P1v3: 146, P2v3: 292 },
    defaults: { tier: "S1", capacity: 1 },
    fields: [
      { key: "tier", kind: "select", options: ["Free", "B1", "B2", "S1", "S2", "P1v3", "P2v3"] },
      { key: "capacity", kind: "number" },
    ],
  },
  {
    type: "Microsoft.Sql/servers",
    key: "sql",
    category: "databases",
    icon: "database",
    color: "#d13438",
    defaultName: "sql-",
    sku: "GeneralPurpose",
    cost: 370,
    costMap: { "General Purpose": 370, "Business Critical": 1200, Hyperscale: 900 },
    defaults: {
      adminLogin: "sqladmin",
      database: "contosodb",
      edition: "General Purpose",
    },
    fields: [
      { key: "adminLogin", kind: "text" },
      { key: "database", kind: "text" },
      { key: "edition", kind: "select", options: ["General Purpose", "Business Critical", "Hyperscale"] },
    ],
  },
  {
    type: "Microsoft.Network/virtualNetworks",
    key: "vnet",
    category: "networking",
    icon: "network",
    color: "#0078d4",
    defaultName: "vnet-",
    sku: "—",
    cost: 0,
    defaults: { addressSpace: "10.0.0.0/16", subnets: 3, dns: "Azure provided" },
    fields: [
      { key: "addressSpace", kind: "text" },
      { key: "subnets", kind: "number" },
      { key: "dns", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Network/networkSecurityGroups",
    key: "nsg",
    category: "networking",
    icon: "shield",
    color: "#0078d4",
    defaultName: "nsg-",
    sku: "—",
    cost: 0,
    defaults: { rules: 4, inboundPorts: "80,443" },
    fields: [
      { key: "rules", kind: "number" },
      { key: "inboundPorts", kind: "text" },
    ],
  },
  {
    type: "Microsoft.Network/publicIPAddresses",
    key: "pip",
    category: "networking",
    icon: "network",
    color: "#0078d4",
    defaultName: "pip-",
    sku: "Static",
    cost: 4,
    defaults: { allocation: "Static", ipVersion: "IPv4", dnsLabel: "" },
    fields: [
      { key: "allocation", kind: "select", options: ["Static", "Dynamic"] },
      { key: "ipVersion", kind: "select", options: ["IPv4", "IPv6"] },
      { key: "dnsLabel", kind: "text" },
    ],
  },
  {
    type: "Microsoft.KeyVault/vaults",
    key: "keyvault",
    category: "security",
    icon: "key",
    color: "#107c10",
    defaultName: "kv-",
    sku: "Standard",
    cost: 5,
    defaults: { skuName: "Standard", softDelete: 90, purgeProtection: true },
    fields: [
      { key: "skuName", kind: "select", options: ["Standard", "Premium"] },
      { key: "softDelete", kind: "number" },
      { key: "purgeProtection", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.ContainerRegistry/registries",
    key: "acr",
    category: "containers",
    icon: "box",
    color: "#0078d4",
    defaultName: "acr",
    sku: "Standard",
    cost: 20,
    costMap: { Basic: 5, Standard: 20, Premium: 50 },
    defaults: { skuName: "Standard", adminUser: false },
    fields: [
      { key: "skuName", kind: "select", options: ["Basic", "Standard", "Premium"] },
      { key: "adminUser", kind: "toggle" },
    ],
  },
  {
    type: "Microsoft.OperationalInsights/workspaces",
    key: "loganalytics",
    category: "analytics",
    icon: "chart",
    color: "#8764b8",
    defaultName: "log-",
    sku: "PerGB2018",
    cost: 60,
    defaults: { skuName: "PerGB2018", retention: 30, dailyCap: 5 },
    fields: [
      { key: "skuName", kind: "select", options: ["PerGB2018", "CapacityReservation", "Free"] },
      { key: "retention", kind: "number" },
      { key: "dailyCap", kind: "number" },
    ],
  },
  {
    type: "Microsoft.Insights/components",
    key: "appinsights",
    category: "analytics",
    icon: "chart",
    color: "#8764b8",
    defaultName: "appi-",
    sku: "web",
    cost: 30,
    defaults: { kind: "web", retention: 90, workspace: "log-contoso" },
    fields: [
      { key: "kind", kind: "select", options: ["web", "ios", "java", "store"] },
      { key: "retention", kind: "number" },
      { key: "workspace", kind: "text" },
    ],
  },
  {
    type: "Microsoft.ManagedIdentity/userAssignedIdentities",
    key: "identity",
    category: "identity",
    icon: "users",
    color: "#0078d4",
    defaultName: "id-",
    sku: "—",
    cost: 0,
    defaults: {},
    fields: [],
  },
  ...NEW_TYPES,
];

// Colecciones del plano de datos (subrecursos) por tipo.
for (const definition of RESOURCE_TYPES) {
  definition.collections = COLLECTIONS[definition.key] || [];
  // Etapa 3: campos adicionales en tipos existentes (ADLS Gen2, complementos de AKS, Entra en SQL...).
  const extension = FIELD_EXTENSIONS[definition.key];
  if (extension) {
    const known = new Set(definition.fields.map((field) => field.key));
    definition.fields = [...definition.fields, ...extension.fields.filter((field) => !known.has(field.key))];
    definition.defaults = { ...(definition.defaults || {}), ...extension.defaults };
  }
}

const SKU_FIELDS = { vm: "size", plan: "tier", sql: "edition", keyvault: "skuName", acr: "skuName", loganalytics: "skuName" };

export function skuFieldOf(definition) {
  if (!definition) return null;
  if (definition.key === "storage") return null;
  return SKU_FIELDS[definition.key] || definition.skuField || null;
}

// SKU visible derivado de las propiedades (equivalente a lo que muestra el portal).
export function deriveSku(definition, properties) {
  if (!definition) return "—";
  const props = properties || {};
  if (definition.key === "storage") return `${props.perf || "Standard"}_${props.replication || "LRS"}`;
  const field = skuFieldOf(definition);
  return (field && props[field]) || definition.sku || "—";
}

export function collectionsOf(type) {
  return getType(type)?.collections || [];
}

export function getType(type) {
  return RESOURCE_TYPES.find((t) => t.type === type) || null;
}

export function typeKey(type) {
  return getType(type)?.key || "generic";
}

export function monthlyCost(resource) {
  const def = getType(resource.type);
  if (!def) return 0;
  const props = safeProps(resource);
  if (typeof def.costFn === "function") {
    const value = Number(def.costFn(props, resource));
    return Number.isFinite(value) ? Math.round(value * 100) / 100 : def.cost || 0;
  }
  const candidates = [def.skuField ? props[def.skuField] : null, props.size, props.tier, props.skuName, props.edition, resource.sku];
  for (const c of candidates) {
    if (c && def.costMap && def.costMap[c] != null) return def.costMap[c];
  }
  return def.cost || 0;
}

export function safeProps(resource) {
  if (!resource) return {};
  if (typeof resource.properties === "string") {
    try {
      return JSON.parse(resource.properties || "{}");
    } catch {
      return {};
    }
  }
  return resource.properties || {};
}

export function safeTags(row) {
  if (!row) return {};
  if (typeof row.tags === "string") {
    try {
      return JSON.parse(row.tags || "{}");
    } catch {
      return {};
    }
  }
  return row.tags || {};
}

export function slugifyName(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9-]/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
}

export const LOCATIONS = [
  "westeurope",
  "eastus",
  "eastus2",
  "centralus",
  "westus2",
  "northeurope",
  "uksouth",
  "spaincentral",
  "brazilsouth",
  "japaneast",
  "southeastasia",
];

export const ROLE_DEFINITIONS = [
  { id: "Global Administrator", key: "globalAdmin" },
  { id: "Owner", key: "owner" },
  { id: "Contributor", key: "contributor" },
  { id: "Reader", key: "reader" },
  { id: "User Access Administrator", key: "userAccessAdmin" },
];
