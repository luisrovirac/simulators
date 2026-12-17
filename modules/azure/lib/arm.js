// Motor mínimo de plantillas ARM: expresiones, parámetros, variables, copy loops,
// mapeo a tipos del catálogo, what-if y exportación.

import crypto from "node:crypto";
import { RESOURCE_TYPES, deriveSku, getType } from "./catalog.js";

/* ------------------------------------------------------------------ */
/* Expresiones                                                         */
/* ------------------------------------------------------------------ */

function tokenize(src) {
  const tokens = [];
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (/\s/.test(ch)) {
      i += 1;
    } else if (ch === "'") {
      let value = "";
      i += 1;
      while (i < src.length) {
        if (src[i] === "'" && src[i + 1] === "'") {
          value += "'";
          i += 2;
        } else if (src[i] === "'") {
          break;
        } else {
          value += src[i];
          i += 1;
        }
      }
      i += 1;
      tokens.push({ t: "str", v: value });
    } else if (/[0-9]/.test(ch) || (ch === "-" && /[0-9]/.test(src[i + 1] || ""))) {
      let num = ch;
      i += 1;
      while (i < src.length && /[0-9.]/.test(src[i])) num += src[i++];
      tokens.push({ t: "num", v: Number(num) });
    } else if (/[A-Za-z_]/.test(ch)) {
      let id = "";
      while (i < src.length && /[A-Za-z0-9_]/.test(src[i])) id += src[i++];
      tokens.push({ t: "id", v: id });
    } else if ("(),.[]".includes(ch)) {
      tokens.push({ t: ch });
      i += 1;
    } else {
      throw new Error(`Unexpected character '${ch}' in expression`);
    }
  }
  return tokens;
}

function hashString(...parts) {
  return crypto.createHash("sha256").update(parts.join("|")).digest("hex").replace(/[^a-z0-9]/g, "").slice(0, 13);
}

function makeFunctions(ctx) {
  const fns = {
    parameters: (name) => {
      if (!(name in ctx.parameters)) throw new Error(`The template parameter '${name}' is not found.`);
      return ctx.parameters[name];
    },
    variables: (name) => {
      if (!(name in ctx.variables)) throw new Error(`The template variable '${name}' is not found.`);
      return ctx.variables[name];
    },
    resourceGroup: () => ({ name: ctx.rg.name, location: ctx.rg.location, id: `/subscriptions/${ctx.rg.subscription_id}/resourceGroups/${ctx.rg.name}` }),
    subscription: () => ({ subscriptionId: ctx.rg.subscription_id, id: `/subscriptions/${ctx.rg.subscription_id}` }),
    deployment: () => ({ name: ctx.deploymentName }),
    concat: (...args) => (args.every(Array.isArray) && args.length ? args.flat() : args.map((a) => (a == null ? "" : String(a))).join("")),
    format: (fmt, ...args) => String(fmt).replace(/\{(\d+)\}/g, (_, n) => String(args[Number(n)] ?? "")),
    uniqueString: (...args) => hashString(...args.map(String)),
    toLower: (v) => String(v).toLowerCase(),
    toUpper: (v) => String(v).toUpperCase(),
    substring: (v, start, len) => String(v).substr(start, len),
    replace: (v, a, b) => String(v).split(a).join(b),
    copyIndex: (offset = 0) => {
      if (ctx.copyIndex == null) throw new Error("copyIndex() can only be used inside a copy loop.");
      return ctx.copyIndex + Number(offset);
    },
    if: (cond, a, b) => (cond ? a : b),
    equals: (a, b) => a === b,
    not: (a) => !a,
    and: (...a) => a.every(Boolean),
    or: (...a) => a.some(Boolean),
    add: (a, b) => Number(a) + Number(b),
    mul: (a, b) => Number(a) * Number(b),
    string: (a) => (typeof a === "string" ? a : JSON.stringify(a)),
    int: (a) => parseInt(a, 10),
    bool: (a) => a === true || String(a).toLowerCase() === "true",
    length: (a) => (a == null ? 0 : a.length ?? Object.keys(a).length),
    resourceId: (...args) => {
      const parts = args.map(String);
      const type = parts.find((p) => p.includes("/")) || "";
      const names = parts.slice(parts.indexOf(type) + 1);
      return `/subscriptions/${ctx.rg.subscription_id}/resourceGroups/${ctx.rg.name}/providers/${type}/${names.join("/")}`;
    },
    utcNow: () => new Date().toISOString(),
    createArray: (...a) => a,
    union: (...objs) => Object.assign({}, ...objs),
    first: (a) => (Array.isArray(a) ? a[0] : String(a)[0]),
    last: (a) => (Array.isArray(a) ? a[a.length - 1] : String(a).slice(-1)),
  };
  return fns;
}

function parseExpression(tokens, fns) {
  let pos = 0;
  const peek = () => tokens[pos];
  const expect = (t) => {
    if (tokens[pos]?.t !== t) throw new Error(`Expected '${t}' in template expression`);
    pos += 1;
  };

  const parsePrimary = () => {
    const tok = tokens[pos++];
    if (!tok) throw new Error("Unexpected end of expression");
    let value;
    if (tok.t === "str" || tok.t === "num") value = tok.v;
    else if (tok.t === "id") {
      if (tok.v === "true" || tok.v === "false") value = tok.v === "true";
      else if (tok.v === "null") value = null;
      else {
        const fn = fns[tok.v];
        if (!fn) throw new Error(`The template function '${tok.v}' is not valid (not supported by the simulator).`);
        expect("(");
        const args = [];
        if (peek()?.t !== ")") {
          args.push(parsePrimary());
          while (peek()?.t === ",") {
            pos += 1;
            args.push(parsePrimary());
          }
        }
        expect(")");
        value = fn(...args);
      }
    } else throw new Error(`Unexpected token '${tok.t}'`);

    // Acceso a propiedades: .prop o [index]
    while (peek() && (peek().t === "." || peek().t === "[")) {
      if (peek().t === ".") {
        pos += 1;
        const prop = tokens[pos++];
        value = value?.[prop.v];
      } else {
        pos += 1;
        const index = parsePrimary();
        expect("]");
        value = value?.[index];
      }
    }
    return value;
  };

  const result = parsePrimary();
  if (pos !== tokens.length) throw new Error("Unexpected trailing tokens in expression");
  return result;
}

export function evalValue(value, ctx) {
  if (typeof value === "string") {
    if (value.startsWith("[[")) return value.slice(1);
    if (value.startsWith("[") && value.endsWith("]")) {
      return parseExpression(tokenize(value.slice(1, -1)), makeFunctions(ctx));
    }
    return value;
  }
  if (Array.isArray(value)) return value.map((v) => evalValue(v, ctx));
  if (value && typeof value === "object") {
    const out = {};
    for (const [k, v] of Object.entries(value)) out[k] = evalValue(v, ctx);
    return out;
  }
  return value;
}

/* ------------------------------------------------------------------ */
/* Mapeo de recursos ARM → modelo del simulador                        */
/* ------------------------------------------------------------------ */

function findDefinition(type, kind) {
  const lower = String(type || "").toLowerCase();
  if (lower === "microsoft.web/sites" && String(kind || "").toLowerCase().includes("functionapp")) {
    return getType("Microsoft.Web/sites/functionapp");
  }
  if (lower === "microsoft.network/privatednszones") return getType("Microsoft.Network/dnsZones");
  if (lower === "microsoft.sql/servers/databases") return null;
  return RESOURCE_TYPES.find((d) => d.type.toLowerCase() === lower) || null;
}

function flattenProps(definition, armResource) {
  const props = { ...(definition.defaults || {}) };
  const src = armResource.properties || {};
  const known = new Set([...(definition.fields || []).map((f) => f.key), ...(definition.collections || []).map((c) => c.key)]);
  for (const [k, v] of Object.entries(src)) {
    if (known.has(k) || typeof v !== "object" || Array.isArray(v)) props[k] = v;
  }
  const skuName = typeof armResource.sku === "string" ? armResource.sku : armResource.sku?.name;
  if (definition.key === "storage") {
    if (skuName) {
      const [perf, replication] = String(skuName).split("_");
      if (perf) props.perf = perf;
      if (replication) props.replication = replication;
    }
    if (armResource.kind) props.kind = armResource.kind;
    if (src.accessTier) props.accessTier = src.accessTier;
    if (src.supportsHttpsTrafficOnly != null) props.httpsOnly = !!src.supportsHttpsTrafficOnly;
  } else if (definition.key === "vm") {
    const size = src.hardwareProfile?.vmSize || src.size;
    if (size) props.size = size;
    if (src.osProfile?.adminUsername) props.adminUser = src.osProfile.adminUsername;
  } else if (definition.key === "vnet") {
    const prefixes = src.addressSpace?.addressPrefixes;
    if (Array.isArray(prefixes)) props.addressSpace = prefixes.join(", ");
    if (Array.isArray(src.subnets)) {
      props.subnetList = src.subnets.map((s) => ({ name: s.name, prefix: s.properties?.addressPrefix || s.prefix, nsg: "", delegation: "None" }));
      props.subnets = props.subnetList.length;
    }
  } else if (definition.key === "nsg" && Array.isArray(src.securityRules)) {
    props.securityRules = src.securityRules.map((r) => ({
      name: r.name,
      priority: Number(r.properties?.priority ?? r.priority ?? 100),
      direction: r.properties?.direction || r.direction || "Inbound",
      port: String(r.properties?.destinationPortRange ?? r.port ?? "*"),
      protocol: (r.properties?.protocol || r.protocol || "TCP").replace("Tcp", "TCP").replace("Udp", "UDP").replace("*", "Any"),
      source: r.properties?.sourceAddressPrefix || r.source || "Any",
      destination: r.properties?.destinationAddressPrefix || r.destination || "Any",
      access: r.properties?.access || r.access || "Allow",
    }));
    props.rules = props.securityRules.length;
  } else if (definition.key === "keyvault") {
    if (src.enablePurgeProtection != null) props.purgeProtection = !!src.enablePurgeProtection;
    if (src.softDeleteRetentionInDays != null) props.softDelete = Number(src.softDeleteRetentionInDays);
    if (src.sku?.name) props.skuName = src.sku.name[0].toUpperCase() + src.sku.name.slice(1);
  } else if (definition.key === "webapp" || definition.key === "functionapp") {
    if (src.httpsOnly != null) props.httpsOnly = !!src.httpsOnly;
  } else if (definition.key === "aks") {
    if (Array.isArray(src.agentPoolProfiles)) {
      props.nodePools = src.agentPoolProfiles.map((p) => ({ name: p.name, mode: p.mode || "System", vmSize: p.vmSize || "Standard_D2s_v3", count: Number(p.count || 1), autoscale: !!p.enableAutoScaling, osType: p.osType || "Linux" }));
    }
    // Propiedades ARM reales de AKS → modelo del simulador.
    if (src.oidcIssuerProfile?.enabled != null) props.oidcIssuer = !!src.oidcIssuerProfile.enabled;
    if (src.securityProfile?.workloadIdentity?.enabled != null) props.workloadIdentity = !!src.securityProfile.workloadIdentity.enabled;
    if (src.securityProfile?.defender?.securityMonitoring?.enabled != null) props.defenderForContainers = !!src.securityProfile.defender.securityMonitoring.enabled;
    if (src.securityProfile?.imageCleaner?.enabled != null) props.imageCleaner = !!src.securityProfile.imageCleaner.enabled;
    if (src.networkProfile?.networkPolicy) props.networkPolicy = String(src.networkProfile.networkPolicy).toLowerCase();
    if (src.autoUpgradeProfile?.upgradeChannel) props.upgradeChannel = src.autoUpgradeProfile.upgradeChannel;
    if (src.autoUpgradeProfile?.nodeOSUpgradeChannel) props.nodeOsUpgradeChannel = src.autoUpgradeProfile.nodeOSUpgradeChannel;
    if (src.serviceMeshProfile?.mode) props.istioServiceMesh = src.serviceMeshProfile.mode === "Istio";
    if (src.disableLocalAccounts != null) props.disableLocalAccounts = !!src.disableLocalAccounts;
    if (src.addonProfiles?.azureKeyvaultSecretsProvider?.enabled != null) props.keyVaultSecretsProvider = !!src.addonProfiles.azureKeyvaultSecretsProvider.enabled;
    if (src.addonProfiles?.azurepolicy?.enabled != null) props.azurePolicy = !!src.addonProfiles.azurepolicy.enabled;
    if (src.azureMonitorProfile?.metrics?.enabled != null) props.managedPrometheus = !!src.azureMonitorProfile.metrics.enabled;
  } else if (definition.key === "databricks" && src.parameters) {
    if (src.parameters.enableNoPublicIp?.value != null) props.secureClusterConnectivity = !!src.parameters.enableNoPublicIp.value;
    if (src.parameters.customVirtualNetworkId?.value) props.vnetInjection = true;
  }
  const skuField = definition.skuField && definition.key !== "storage" ? definition.skuField : { vm: "size", plan: "tier", keyvault: "skuName", acr: "skuName", loganalytics: "skuName" }[definition.key];
  if (skuName && skuField && definition.key !== "vm") props[skuField] = skuName;
  return props;
}

export function expandTemplate(template, { rg, parameters: provided = {}, deploymentName = "deployment" }) {
  if (!template || typeof template !== "object") throw new Error("InvalidTemplate: the template must be a JSON object.");
  if (!Array.isArray(template.resources)) throw new Error("InvalidTemplate: 'resources' must be an array.");

  const ctx = { rg, parameters: {}, variables: {}, deploymentName, copyIndex: null };

  for (const [name, def] of Object.entries(template.parameters || {})) {
    let value = provided[name];
    if (value && typeof value === "object" && "value" in value) value = value.value;
    if (value === undefined || value === "") value = def.defaultValue !== undefined ? evalValue(def.defaultValue, ctx) : undefined;
    if (value === undefined) throw new Error(`InvalidTemplate: missing value for parameter '${name}'.`);
    if (def.type === "int") value = Number(value);
    if (def.type === "bool") value = value === true || String(value).toLowerCase() === "true";
    if (Array.isArray(def.allowedValues) && !def.allowedValues.includes(value)) {
      throw new Error(`InvalidTemplate: value '${value}' for parameter '${name}' is not in allowedValues [${def.allowedValues.join(", ")}].`);
    }
    if (def.minLength && String(value).length < def.minLength) throw new Error(`InvalidTemplate: parameter '${name}' is shorter than minLength ${def.minLength}.`);
    if (def.maxLength && String(value).length > def.maxLength) throw new Error(`InvalidTemplate: parameter '${name}' exceeds maxLength ${def.maxLength}.`);
    ctx.parameters[name] = value;
  }
  for (const [name, value] of Object.entries(template.variables || {})) {
    ctx.variables[name] = evalValue(value, ctx);
  }

  const expanded = [];
  const unsupported = [];
  for (const raw of template.resources) {
    const count = raw.copy ? Number(evalValue(raw.copy.count, ctx)) : 1;
    if (!Number.isInteger(count) || count < 0 || count > 50) throw new Error("InvalidTemplate: copy.count must be an integer between 0 and 50.");
    for (let i = 0; i < count; i += 1) {
      ctx.copyIndex = raw.copy ? i : null;
      if (raw.condition !== undefined && !evalValue(raw.condition, ctx)) continue;
      const { copy, ...rest } = raw;
      const resolved = evalValue(rest, ctx);
      const definition = findDefinition(resolved.type, resolved.kind);
      if (!definition) {
        unsupported.push(resolved.type);
        continue;
      }
      const name = String(resolved.name || "");
      if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]{1,79}$/.test(name)) throw new Error(`InvalidTemplate: invalid resource name '${name}'.`);
      const properties = flattenProps(definition, resolved);
      expanded.push({
        name,
        type: definition.type,
        definition,
        location: String(resolved.location || rg.location),
        tags: resolved.tags && typeof resolved.tags === "object" ? resolved.tags : {},
        properties,
        sku: deriveSku(definition, properties),
        dependsOn: Array.isArray(resolved.dependsOn) ? resolved.dependsOn : [],
      });
    }
    ctx.copyIndex = null;
  }

  const outputs = {};
  for (const [name, def] of Object.entries(template.outputs || {})) {
    try {
      outputs[name] = { type: def.type, value: evalValue(def.value, ctx) };
    } catch (err) {
      outputs[name] = { type: def.type, value: `<${err.message}>` };
    }
  }
  return { resources: expanded, outputs, unsupported, parameters: ctx.parameters };
}

/* ------------------------------------------------------------------ */
/* What-if                                                             */
/* ------------------------------------------------------------------ */

function diffObjects(before, after) {
  const changes = [];
  const keys = new Set([...Object.keys(before || {}), ...Object.keys(after || {})]);
  for (const key of keys) {
    const a = JSON.stringify(before?.[key]);
    const b = JSON.stringify(after?.[key]);
    if (a !== b && after && key in after) changes.push({ path: key, before: before?.[key], after: after?.[key] });
  }
  return changes;
}

export function whatIf(existing, expanded, mode) {
  const changes = [];
  const touched = new Set();
  for (const res of expanded) {
    const match = existing.find((e) => e.type === res.type && e.name.toLowerCase() === res.name.toLowerCase());
    if (!match) {
      changes.push({ changeType: "Create", name: res.name, type: res.type, location: res.location, sku: res.sku });
      continue;
    }
    touched.add(match.id);
    const delta = [
      ...diffObjects(match.properties, res.properties).map((d) => ({ ...d, path: `properties.${d.path}` })),
      ...diffObjects(match.tags, res.tags).map((d) => ({ ...d, path: `tags.${d.path}` })),
    ];
    if (match.location !== res.location) {
      changes.push({ changeType: "Error", name: res.name, type: res.type, message: "InvalidResourceLocation: the location of an existing resource cannot be changed." });
      continue;
    }
    changes.push({ changeType: delta.length ? "Modify" : "NoChange", name: res.name, type: res.type, resourceId: match.id, delta });
  }
  for (const e of existing) {
    if (touched.has(e.id)) continue;
    changes.push({ changeType: mode === "Complete" ? "Delete" : "Ignore", name: e.name, type: e.type, resourceId: e.id });
  }
  return changes;
}

/* ------------------------------------------------------------------ */
/* Exportación                                                         */
/* ------------------------------------------------------------------ */

export function toArmResource(resource) {
  const definition = getType(resource.type);
  const out = {
    type: definition?.armType || resource.type,
    apiVersion: "2024-01-01",
    name: resource.name,
    location: resource.location,
  };
  if (definition?.armKind) out.kind = definition.armKind;
  if (resource.sku && resource.sku !== "—") out.sku = { name: resource.sku };
  out.tags = resource.tags || {};
  out.properties = resource.properties || {};
  return out;
}

export function exportTemplate(resources) {
  return {
    $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
    contentVersion: "1.0.0.0",
    parameters: {
      location: { type: "string", defaultValue: "[resourceGroup().location]" },
    },
    resources: resources.map(toArmResource),
  };
}

/* ------------------------------------------------------------------ */
/* Plantillas de inicio rápido                                         */
/* ------------------------------------------------------------------ */

export const QUICKSTART_TEMPLATES = [
  {
    id: "storage",
    name: { es: "Cuenta de almacenamiento (parámetro SKU)", en: "Storage account (SKU parameter)" },
    template: {
      $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
      contentVersion: "1.0.0.0",
      parameters: {
        storagePrefix: { type: "string", minLength: 3, maxLength: 11, defaultValue: "stdemo" },
        storageSKU: { type: "string", defaultValue: "Standard_LRS", allowedValues: ["Standard_LRS", "Standard_ZRS", "Standard_GRS", "Standard_GZRS", "Premium_LRS"] },
        location: { type: "string", defaultValue: "[resourceGroup().location]" },
      },
      variables: { storageName: "[concat(parameters('storagePrefix'), uniqueString(resourceGroup().id))]" },
      resources: [
        {
          type: "Microsoft.Storage/storageAccounts",
          apiVersion: "2023-05-01",
          name: "[variables('storageName')]",
          location: "[parameters('location')]",
          sku: { name: "[parameters('storageSKU')]" },
          kind: "StorageV2",
          tags: { env: "dev", deployedBy: "arm" },
          properties: { accessTier: "Hot", supportsHttpsTrafficOnly: true },
        },
      ],
      outputs: { storageEndpoint: { type: "string", value: "[concat('https://', variables('storageName'), '.blob.core.windows.net/')]" } },
    },
  },
  {
    id: "webapp",
    name: { es: "App Service plan + Web App", en: "App Service plan + Web App" },
    template: {
      $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
      contentVersion: "1.0.0.0",
      parameters: {
        appName: { type: "string", defaultValue: "app-arm-demo" },
        planSku: { type: "string", defaultValue: "S1", allowedValues: ["B1", "S1", "P1v3"] },
      },
      variables: { planName: "[concat('asp-', parameters('appName'))]" },
      resources: [
        {
          type: "Microsoft.Web/serverfarms",
          apiVersion: "2023-12-01",
          name: "[variables('planName')]",
          location: "[resourceGroup().location]",
          sku: { name: "[parameters('planSku')]" },
          tags: { env: "dev" },
          properties: { capacity: 1 },
        },
        {
          type: "Microsoft.Web/sites",
          apiVersion: "2023-12-01",
          name: "[parameters('appName')]",
          location: "[resourceGroup().location]",
          dependsOn: ["[resourceId('Microsoft.Web/serverfarms', variables('planName'))]"],
          tags: { env: "dev" },
          properties: { httpsOnly: true, runtime: "Node 20 LTS", plan: "[variables('planName')]" },
        },
      ],
      outputs: { url: { type: "string", value: "[concat('https://', parameters('appName'), '.azurewebsites.net')]" } },
    },
  },
  {
    id: "network",
    name: { es: "VNet hub con subredes + NSG", en: "Hub VNet with subnets + NSG" },
    template: {
      $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
      contentVersion: "1.0.0.0",
      parameters: { vnetName: { type: "string", defaultValue: "vnet-arm-hub" }, addressPrefix: { type: "string", defaultValue: "10.50.0.0/16" } },
      resources: [
        {
          type: "Microsoft.Network/networkSecurityGroups",
          apiVersion: "2024-01-01",
          name: "nsg-arm-web",
          location: "[resourceGroup().location]",
          tags: { env: "dev" },
          properties: {
            securityRules: [
              { name: "Allow-HTTPS", properties: { priority: 100, direction: "Inbound", access: "Allow", protocol: "Tcp", sourceAddressPrefix: "Internet", destinationPortRange: "443", destinationAddressPrefix: "*" } },
              { name: "Deny-RDP", properties: { priority: 200, direction: "Inbound", access: "Deny", protocol: "Tcp", sourceAddressPrefix: "*", destinationPortRange: "3389", destinationAddressPrefix: "*" } },
            ],
          },
        },
        {
          type: "Microsoft.Network/virtualNetworks",
          apiVersion: "2024-01-01",
          name: "[parameters('vnetName')]",
          location: "[resourceGroup().location]",
          tags: { env: "dev" },
          properties: {
            addressSpace: { addressPrefixes: ["[parameters('addressPrefix')]"] },
            subnets: [
              { name: "snet-web", properties: { addressPrefix: "10.50.1.0/24" } },
              { name: "snet-data", properties: { addressPrefix: "10.50.2.0/24" } },
              { name: "AzureBastionSubnet", properties: { addressPrefix: "10.50.250.0/26" } },
            ],
          },
        },
      ],
    },
  },
  {
    id: "copyloop",
    name: { es: "Bucle copy: 3 cuentas de almacenamiento", en: "Copy loop: 3 storage accounts" },
    template: {
      $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
      contentVersion: "1.0.0.0",
      parameters: { count: { type: "int", defaultValue: 3 } },
      resources: [
        {
          type: "Microsoft.Storage/storageAccounts",
          apiVersion: "2023-05-01",
          name: "[concat('stcopy', copyIndex(1), uniqueString(resourceGroup().id))]",
          location: "[resourceGroup().location]",
          sku: { name: "Standard_LRS" },
          kind: "StorageV2",
          tags: { env: "dev" },
          copy: { name: "storagecopy", count: "[parameters('count')]" },
          properties: {},
        },
      ],
    },
  },
  {
    id: "aks",
    name: { es: "Clúster AKS con pool de sistema", en: "AKS cluster with system pool" },
    template: {
      $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
      contentVersion: "1.0.0.0",
      parameters: { clusterName: { type: "string", defaultValue: "aks-arm-demo" }, nodeCount: { type: "int", defaultValue: 3 } },
      resources: [
        {
          type: "Microsoft.ContainerService/managedClusters",
          apiVersion: "2024-05-01",
          name: "[parameters('clusterName')]",
          location: "[resourceGroup().location]",
          sku: { name: "Standard" },
          tags: { env: "dev" },
          properties: {
            kubernetesVersion: "1.30.4",
            entraRbac: true,
            agentPoolProfiles: [{ name: "system", mode: "System", vmSize: "Standard_D2s_v3", count: "[parameters('nodeCount')]", osType: "Linux", enableAutoScaling: true }],
          },
        },
      ],
    },
  },
  {
    id: "datalake",
    name: { es: "Lakehouse: ADLS Gen2 + Databricks (Unity Catalog)", en: "Lakehouse: ADLS Gen2 + Databricks (Unity Catalog)" },
    template: {
      $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
      contentVersion: "1.0.0.0",
      parameters: { prefix: { type: "string", defaultValue: "lake" } },
      variables: { storageName: "[concat('st', parameters('prefix'), uniqueString(resourceGroup().id))]" },
      resources: [
        {
          type: "Microsoft.Storage/storageAccounts",
          apiVersion: "2023-05-01",
          name: "[variables('storageName')]",
          location: "[resourceGroup().location]",
          sku: { name: "Standard_ZRS" },
          kind: "StorageV2",
          tags: { env: "dev", workload: "lakehouse" },
          properties: { accessTier: "Hot", isHnsEnabled: true, supportsHttpsTrafficOnly: true },
        },
        {
          type: "Microsoft.Databricks/workspaces",
          apiVersion: "2024-05-01",
          name: "[concat('dbw-', parameters('prefix'))]",
          location: "[resourceGroup().location]",
          sku: { name: "Premium" },
          tags: { env: "dev", workload: "lakehouse" },
          dependsOn: ["[resourceId('Microsoft.Storage/storageAccounts', variables('storageName'))]"],
          properties: { unityCatalog: true, metastore: "uc-metastore-westeurope", parameters: { enableNoPublicIp: { value: true } } },
        },
      ],
      outputs: { dfsEndpoint: { type: "string", value: "[concat('https://', variables('storageName'), '.dfs.core.windows.net/')]" } },
    },
  },
];
