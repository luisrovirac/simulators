// Gobernanza: bloqueos de recursos (Resource Locks) y Azure Policy.
// Se usa desde las rutas API para hacer cumplir CanNotDelete / ReadOnly y los efectos Deny / Modify / Audit.

import { NextResponse } from "next/server";
import { getType, safeProps, safeTags } from "./catalog.js";
import { isInternetSource, portMatches } from "./network.js";

/* ------------------------------------------------------------------ */
/* Ámbitos                                                             */
/* ------------------------------------------------------------------ */

// Ámbitos de herencia de un recurso: tenant → suscripción → grupo → recurso.
export function scopeChain({ subscriptionId, resourceGroupId, resourceId }) {
  const chain = ["tenant"];
  if (subscriptionId) chain.push(`subscription:${subscriptionId}`);
  if (resourceGroupId) chain.push(`rg:${resourceGroupId}`);
  if (resourceId) chain.push(`resource:${resourceId}`);
  return chain;
}

export function scopeLabelFor(db, tenantId, scope) {
  if (scope === "tenant") return "Tenant Root Group";
  const [kind, id] = scope.split(/:(.*)/s);
  if (kind === "subscription") return db.prepare("SELECT name FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tenantId, id)?.name || null;
  if (kind === "rg") return db.prepare("SELECT name FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tenantId, id)?.name || null;
  if (kind === "resource") return db.prepare("SELECT name FROM az_resources WHERE tenant_id = ? AND id = ?").get(tenantId, id)?.name || null;
  return null;
}

/* ------------------------------------------------------------------ */
/* Bloqueos                                                            */
/* ------------------------------------------------------------------ */

export function shapeLock(row) {
  return {
    id: row.id,
    name: row.name,
    scope: row.scope,
    scopeLabel: row.scope_label,
    level: row.level,
    notes: row.notes || "",
    createdBy: row.created_by,
    createdAt: row.created_at,
  };
}

export function effectiveLocks(db, tenantId, target) {
  const chain = scopeChain(target).filter((scope) => scope !== "tenant");
  if (!chain.length) return [];
  const placeholders = chain.map(() => "?").join(",");
  return db.prepare(`SELECT * FROM az_locks WHERE tenant_id = ? AND scope IN (${placeholders}) ORDER BY created_at`).all(tenantId, ...chain).map(shapeLock);
}

function lockedResponse(lock, operation) {
  return NextResponse.json(
    {
      error: "locked",
      details: {
        lock: lock.name,
        level: lock.level,
        scope: lock.scopeLabel,
        operation,
        message: {
          es: `ScopeLocked: el bloqueo «${lock.name}» (${lock.level}) en «${lock.scopeLabel}» impide esta operación. Elimina el bloqueo primero.`,
          en: `ScopeLocked: lock «${lock.name}» (${lock.level}) on «${lock.scopeLabel}» prevents this operation. Remove the lock first.`,
        },
      },
    },
    { status: 409 }
  );
}

// op: "delete" | "write". ReadOnly bloquea ambos; CanNotDelete solo delete.
export function checkLocks(db, tenantId, target, op) {
  const locks = effectiveLocks(db, tenantId, target);
  const blocking = locks.find((lock) => lock.level === "ReadOnly" || (op === "delete" && lock.level === "CanNotDelete"));
  return blocking ? lockedResponse(blocking, op) : null;
}

// Para borrar un grupo o suscripción, cualquier bloqueo en un recurso hijo también lo impide.
export function checkLocksForGroupDelete(db, tenantId, group) {
  const direct = checkLocks(db, tenantId, { subscriptionId: group.subscription_id, resourceGroupId: group.id }, "delete");
  if (direct) return direct;
  const child = db
    .prepare(
      `SELECT l.* FROM az_locks l JOIN az_resources r ON r.tenant_id = l.tenant_id AND l.scope = 'resource:' || r.id
       WHERE l.tenant_id = ? AND r.resource_group_id = ? LIMIT 1`
    )
    .get(tenantId, group.id);
  return child ? lockedResponse(shapeLock(child), "delete") : null;
}

export function checkLocksForSubscriptionDelete(db, tenantId, subscriptionId) {
  const any = db
    .prepare(
      `SELECT l.* FROM az_locks l
       WHERE l.tenant_id = ? AND (
             l.scope = ?
          OR l.scope IN (SELECT 'rg:' || id FROM az_resource_groups WHERE tenant_id = ? AND subscription_id = ?)
          OR l.scope IN (SELECT 'resource:' || r.id FROM az_resources r
                         JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
                         WHERE r.tenant_id = ? AND g.subscription_id = ?))
       LIMIT 1`
    )
    .get(tenantId, `subscription:${subscriptionId}`, tenantId, subscriptionId, tenantId, subscriptionId);
  return any ? lockedResponse(shapeLock(any), "delete") : null;
}

/* ------------------------------------------------------------------ */
/* Azure Policy                                                        */
/* ------------------------------------------------------------------ */

const listParam = (value) =>
  (Array.isArray(value) ? value : String(value || "").split(","))
    .map((item) => String(item).trim())
    .filter(Boolean);

export const POLICY_DEFINITIONS = [
  {
    id: "allowed-locations",
    category: "General",
    name: { es: "Ubicaciones permitidas", en: "Allowed locations" },
    description: {
      es: "Restringe las regiones en las que se pueden implementar recursos (residencia de datos / RGPD).",
      en: "Restricts the regions where resources can be deployed (data residency / GDPR).",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Deny",
    params: [{ key: "locations", label: { es: "Ubicaciones permitidas", en: "Allowed locations" }, kind: "list", default: "westeurope,northeurope,spaincentral" }],
    evaluate: (r, p) => listParam(p.locations).map((x) => x.toLowerCase()).includes(String(r.location).toLowerCase()),
    reason: (r, p) => ({ es: `Región «${r.location}» no está en [${listParam(p.locations).join(", ")}]`, en: `Region «${r.location}» is not in [${listParam(p.locations).join(", ")}]` }),
  },
  {
    id: "require-tag",
    category: "Tags",
    name: { es: "Requerir una etiqueta en los recursos", en: "Require a tag on resources" },
    description: {
      es: "Exige que los recursos tengan la etiqueta indicada (p. ej. costCenter o env) para FinOps y chargeback.",
      en: "Enforces that resources carry the specified tag (e.g. costCenter or env) for FinOps and chargeback.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [{ key: "tagName", label: { es: "Nombre de etiqueta", en: "Tag name" }, kind: "text", default: "env" }],
    evaluate: (r, p) => {
      const tags = r.tags || {};
      const key = Object.keys(tags).find((k) => k.toLowerCase() === String(p.tagName || "").toLowerCase());
      return !!key && String(tags[key]).trim() !== "";
    },
    reason: (r, p) => ({ es: `Falta la etiqueta «${p.tagName}»`, en: `Missing tag «${p.tagName}»` }),
  },
  {
    id: "inherit-rg-tag",
    category: "Tags",
    name: { es: "Heredar una etiqueta del grupo de recursos si falta", en: "Inherit a tag from the resource group if missing" },
    description: {
      es: "Efecto Modify: copia la etiqueta del grupo de recursos al recurso cuando se crea o actualiza.",
      en: "Modify effect: copies the tag from the resource group to the resource on create or update.",
    },
    effects: ["Modify", "Audit"],
    defaultEffect: "Modify",
    params: [{ key: "tagName", label: { es: "Nombre de etiqueta", en: "Tag name" }, kind: "text", default: "env" }],
    evaluate: (r, p) => {
      const rgValue = (r.rgTags || {})[p.tagName];
      if (!rgValue) return true;
      return (r.tags || {})[p.tagName] === rgValue;
    },
    modify: (r, p) => {
      const rgValue = (r.rgTags || {})[p.tagName];
      if (rgValue && !(r.tags || {})[p.tagName]) r.tags = { ...(r.tags || {}), [p.tagName]: rgValue };
    },
    reason: (r, p) => ({ es: `La etiqueta «${p.tagName}» no coincide con la del grupo`, en: `Tag «${p.tagName}» does not match the resource group` }),
  },
  {
    id: "allowed-vm-skus",
    category: "Compute",
    name: { es: "SKU de tamaño de máquina virtual permitidas", en: "Allowed virtual machine size SKUs" },
    description: {
      es: "Limita los tamaños de VM (y VMSS) que se pueden implementar para controlar costos.",
      en: "Limits the VM (and VMSS) sizes that can be deployed to control cost.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Deny",
    params: [{ key: "skus", label: { es: "SKU permitidas", en: "Allowed SKUs" }, kind: "list", default: "Standard_B2s,Standard_D2s_v3" }],
    appliesTo: ["Microsoft.Compute/virtualMachines", "Microsoft.Compute/virtualMachineScaleSets"],
    evaluate: (r, p) => listParam(p.skus).includes(r.properties.size || r.sku),
    reason: (r, p) => ({ es: `Tamaño «${r.properties.size || r.sku}» no permitido`, en: `Size «${r.properties.size || r.sku}» is not allowed` }),
  },
  {
    id: "deny-public-ip",
    category: "Network",
    name: { es: "Las VM no deben tener IP pública", en: "Virtual machines should not have a public IP" },
    description: {
      es: "Impide exponer VM directamente a Internet. Usa Azure Bastion, un Load Balancer o Application Gateway.",
      en: "Prevents exposing VMs directly to the Internet. Use Azure Bastion, a Load Balancer or Application Gateway.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Compute/virtualMachines"],
    evaluate: (r) => !r.properties.publicIp,
    reason: () => ({ es: "La VM tiene una IP pública asociada", en: "The VM has a public IP attached" }),
  },
  {
    id: "storage-redundancy",
    category: "Storage",
    name: { es: "Las cuentas de almacenamiento deben usar redundancia geográfica o de zona", en: "Storage accounts should use zone or geo redundancy" },
    description: {
      es: "Requiere ZRS, GRS o GZRS para cargas de producción (resiliencia ante fallos de zona/región).",
      en: "Requires ZRS, GRS or GZRS for production workloads (zone/region failure resiliency).",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Storage/storageAccounts"],
    evaluate: (r) => ["ZRS", "GRS", "GZRS", "RA-GRS"].includes(r.properties.replication),
    reason: (r) => ({ es: `Replicación «${r.properties.replication}» sin redundancia de zona/región`, en: `Replication «${r.properties.replication}» has no zone/region redundancy` }),
  },
  {
    id: "storage-no-public-containers",
    category: "Storage",
    name: { es: "El acceso público anónimo a blobs debe estar deshabilitado", en: "Storage account public blob access should be disallowed" },
    description: {
      es: "Ningún contenedor puede tener nivel de acceso Blob o Container (anónimo).",
      en: "No container may have Blob or Container (anonymous) access level.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Storage/storageAccounts"],
    evaluate: (r) => !(r.properties.containers || []).some((x) => x.publicAccess && x.publicAccess !== "Private"),
    reason: () => ({ es: "Hay contenedores con acceso público anónimo", en: "Some containers allow anonymous public access" }),
  },
  {
    id: "webapp-https-only",
    category: "App Service",
    name: { es: "Las aplicaciones de App Service solo deben ser accesibles por HTTPS", en: "App Service apps should only be accessible over HTTPS" },
    description: { es: "Exige httpsOnly = true en Web Apps y Function Apps.", en: "Requires httpsOnly = true on Web Apps and Function Apps." },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Web/sites", "Microsoft.Web/sites/functionapp"],
    evaluate: (r) => !!r.properties.httpsOnly,
    reason: () => ({ es: "httpsOnly está deshabilitado", en: "httpsOnly is disabled" }),
  },
  {
    id: "keyvault-purge-protection",
    category: "Key Vault",
    name: { es: "Los Key Vault deben tener habilitada la protección de purga", en: "Key vaults should have purge protection enabled" },
    description: {
      es: "Evita la pérdida permanente de secretos por eliminación malintencionada o accidental.",
      en: "Prevents permanent loss of secrets from malicious or accidental deletion.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.KeyVault/vaults"],
    evaluate: (r) => !!r.properties.purgeProtection,
    reason: () => ({ es: "Protección de purga deshabilitada", en: "Purge protection is disabled" }),
  },
  {
    id: "nsg-no-mgmt-from-internet",
    category: "Network",
    name: { es: "Los puertos de administración (22/3389) no deben estar abiertos a Internet", en: "Management ports (22/3389) should not be open to the Internet" },
    description: {
      es: "Detecta reglas NSG de entrada Allow desde Internet/Any hacia SSH o RDP.",
      en: "Detects inbound Allow NSG rules from Internet/Any to SSH or RDP.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Network/networkSecurityGroups"],
    evaluate: (r) =>
      !(r.properties.securityRules || []).some(
        (rule) => rule.direction !== "Outbound" && rule.access === "Allow" && isInternetSource(rule.source) && (portMatches(rule.port, 22) || portMatches(rule.port, 3389))
      ),
    reason: () => ({ es: "Regla Allow de Internet a 22/3389", en: "Allow rule from Internet to 22/3389" }),
  },
  {
    id: "not-allowed-types",
    category: "General",
    name: { es: "Tipos de recursos no permitidos", en: "Not allowed resource types" },
    description: {
      es: "Bloquea la creación de tipos de recursos concretos (p. ej. GPUs o servicios no aprobados).",
      en: "Blocks creation of specific resource types (e.g. GPUs or unapproved services).",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Deny",
    params: [{ key: "types", label: { es: "Tipos (separados por coma)", en: "Types (comma-separated)" }, kind: "list", default: "Microsoft.Network/azureFirewalls" }],
    evaluate: (r, p) => !listParam(p.types).map((x) => x.toLowerCase()).includes(String(r.type).toLowerCase()),
    reason: (r) => ({ es: `Tipo «${r.type}» no permitido`, en: `Type «${r.type}» is not allowed` }),
  },
  {
    id: "sql-no-allow-all",
    category: "SQL",
    name: { es: "SQL no debe permitir todo el rango 0.0.0.0–255.255.255.255", en: "SQL servers should not allow all IPs (0.0.0.0–255.255.255.255)" },
    description: {
      es: "Detecta reglas de firewall que abren la base de datos a todo Internet. Usa Private Endpoint.",
      en: "Detects firewall rules that open the database to the entire Internet. Use Private Endpoint.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Sql/servers", "Microsoft.DBforPostgreSQL/flexibleServers"],
    evaluate: (r) => !(r.properties.firewallRules || []).some((rule) => rule.startIp === "0.0.0.0" && rule.endIp === "255.255.255.255"),
    reason: () => ({ es: "Regla de firewall abierta a todo Internet", en: "Firewall rule open to the whole Internet" }),
  },
  {
    id: "aks-defender-enabled",
    category: "Kubernetes",
    name: { es: "Los clústeres de AKS deben tener Defender for Containers", en: "AKS clusters should have Defender for Containers enabled" },
    description: {
      es: "Exige el perfil de seguridad de Defender (análisis de vulnerabilidades y detección de amenazas en tiempo de ejecución).",
      en: "Requires the Defender security profile (vulnerability assessment and runtime threat detection).",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.ContainerService/managedClusters"],
    evaluate: (r) => !!r.properties.defenderForContainers,
    reason: () => ({ es: "Defender for Containers deshabilitado", en: "Defender for Containers is disabled" }),
  },
  {
    id: "aks-hardening-baseline",
    category: "Kubernetes",
    name: { es: "Línea base de hardening de AKS", en: "AKS hardening baseline" },
    description: {
      es: "Exige Entra ID + RBAC, cuentas locales deshabilitadas, directiva de red y complemento Azure Policy (Gatekeeper).",
      en: "Requires Entra ID + RBAC, local accounts disabled, a network policy and the Azure Policy add-on (Gatekeeper).",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.ContainerService/managedClusters"],
    evaluate: (r) => !!r.properties.entraRbac && !!r.properties.disableLocalAccounts && !!r.properties.azurePolicy && !!r.properties.networkPolicy && r.properties.networkPolicy !== "none",
    reason: (r) => {
      const missing = [
        !r.properties.entraRbac && "entraRbac",
        !r.properties.disableLocalAccounts && "disableLocalAccounts",
        !r.properties.azurePolicy && "azurePolicy",
        (!r.properties.networkPolicy || r.properties.networkPolicy === "none") && "networkPolicy",
      ].filter(Boolean);
      return { es: `Faltan controles: ${missing.join(", ")}`, en: `Missing controls: ${missing.join(", ")}` };
    },
  },
  {
    id: "disable-local-auth",
    category: "Security",
    name: { es: "Deshabilitar la autenticación local (App Configuration, Event Hubs, Service Bus)", en: "Disable local authentication (App Configuration, Event Hubs, Service Bus)" },
    description: {
      es: "Obliga a usar Microsoft Entra ID (RBAC) en lugar de claves de acceso / SAS.",
      en: "Forces Microsoft Entra ID (RBAC) instead of access keys / SAS.",
    },
    effects: ["Deny", "Audit", "Modify"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.AppConfiguration/configurationStores", "Microsoft.EventHub/namespaces", "Microsoft.ServiceBus/namespaces"],
    evaluate: (r) => r.properties.localAuth === false,
    reason: () => ({ es: "La autenticación local está habilitada", en: "Local authentication is enabled" }),
    modify: (r) => {
      r.properties.localAuth = false;
    },
  },
  {
    id: "sql-entra-only-auth",
    category: "SQL",
    name: { es: "Azure SQL debe usar solo autenticación de Microsoft Entra", en: "Azure SQL should use Microsoft Entra-only authentication" },
    description: {
      es: "Bloquea los inicios de sesión SQL con contraseña.",
      en: "Blocks password-based SQL logins.",
    },
    effects: ["Deny", "Audit"],
    defaultEffect: "Audit",
    params: [],
    appliesTo: ["Microsoft.Sql/servers"],
    evaluate: (r) => !!r.properties.entraOnlyAuth,
    reason: () => ({ es: "Autenticación SQL con contraseña habilitada", en: "Password-based SQL authentication is enabled" }),
  },
];

export function getPolicyDefinition(id) {
  return POLICY_DEFINITIONS.find((definition) => definition.id === id) || null;
}

export function publicPolicyDefinition(definition) {
  const { evaluate, reason, modify, ...rest } = definition;
  return { ...rest, appliesTo: definition.appliesTo || ["*"] };
}

export function shapeAssignment(row) {
  let parameters = {};
  try {
    parameters = JSON.parse(row.parameters || "{}");
  } catch {}
  return {
    id: row.id,
    policyId: row.policy_id,
    name: row.name,
    scope: row.scope,
    scopeLabel: row.scope_label,
    effect: row.effect,
    parameters,
    enabled: !!row.enabled,
    createdBy: row.created_by,
    createdAt: row.created_at,
  };
}

function applies(definition, resource) {
  return !definition.appliesTo || definition.appliesTo.includes(resource.type);
}

// Recurso normalizado para evaluar: { type, location, sku, properties, tags, rgTags }
export function evaluateAssignment(assignment, resource) {
  const definition = getPolicyDefinition(assignment.policyId);
  if (!definition || !applies(definition, resource)) return null;
  const compliant = definition.evaluate(resource, assignment.parameters || {});
  return {
    compliant,
    reason: compliant ? null : definition.reason(resource, assignment.parameters || {}),
  };
}

export function assignmentsInScope(db, tenantId, target) {
  const chain = scopeChain(target);
  const placeholders = chain.map(() => "?").join(",");
  return db
    .prepare(`SELECT * FROM az_policy_assignments WHERE tenant_id = ? AND enabled = 1 AND scope IN (${placeholders})`)
    .all(tenantId, ...chain)
    .map(shapeAssignment);
}

// Aplica Modify y valida Deny. Devuelve { resource, response } (response != null => denegado).
export function enforcePolicies(db, tenantId, target, resource) {
  const assignments = assignmentsInScope(db, tenantId, target);
  const candidate = { ...resource, properties: { ...(resource.properties || {}) }, tags: { ...(resource.tags || {}) } };
  for (const assignment of assignments) {
    const definition = getPolicyDefinition(assignment.policyId);
    if (definition && assignment.effect === "Modify" && definition.modify && applies(definition, candidate)) {
      definition.modify(candidate, assignment.parameters || {});
    }
  }
  for (const assignment of assignments) {
    if (assignment.effect !== "Deny") continue;
    const result = evaluateAssignment(assignment, candidate);
    if (result && !result.compliant) {
      const definition = getPolicyDefinition(assignment.policyId);
      return {
        resource: candidate,
        response: NextResponse.json(
          {
            error: "policy_denied",
            details: {
              assignment: assignment.name,
              policy: definition.name,
              scope: assignment.scopeLabel,
              reason: result.reason,
              message: {
                es: `RequestDisallowedByPolicy: la asignación «${assignment.name}» (${definition.name.es}) denegó la solicitud. ${result.reason.es}.`,
                en: `RequestDisallowedByPolicy: assignment «${assignment.name}» (${definition.name.en}) denied the request. ${result.reason.en}.`,
              },
            },
          },
          { status: 403 }
        ),
      };
    }
  }
  return { resource: candidate, response: null };
}

// Carga todos los recursos con datos del grupo para evaluaciones masivas.
export function loadResourcesForEvaluation(db, tenantId) {
  return db
    .prepare(
      `SELECT r.*, g.name AS group_name, g.tags AS group_tags, g.subscription_id AS subscription_id, s.name AS subscription_name
       FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE r.tenant_id = ?`
    )
    .all(tenantId)
    .map((row) => ({
      id: row.id,
      name: row.name,
      type: row.type,
      location: row.location,
      sku: row.sku,
      status: row.status,
      properties: safeProps(row),
      tags: safeTags(row),
      rgTags: safeTags({ tags: row.group_tags }),
      resourceGroupId: row.resource_group_id,
      resourceGroupName: row.group_name,
      subscriptionId: row.subscription_id,
      subscriptionName: row.subscription_name,
      typeKey: getType(row.type)?.key || "generic",
      createdAt: row.created_at,
    }));
}

export function inScope(assignment, resource) {
  if (assignment.scope === "tenant") return true;
  if (assignment.scope === `subscription:${resource.subscriptionId}`) return true;
  if (assignment.scope === `rg:${resource.resourceGroupId}`) return true;
  return assignment.scope === `resource:${resource.id}`;
}

export function complianceReport(db, tenantId) {
  const assignments = db.prepare("SELECT * FROM az_policy_assignments WHERE tenant_id = ? ORDER BY created_at").all(tenantId).map(shapeAssignment);
  const resources = loadResourcesForEvaluation(db, tenantId);
  const nonCompliant = [];
  const perAssignment = assignments.map((assignment) => {
    let compliant = 0;
    let failing = 0;
    if (assignment.enabled) {
      for (const resource of resources) {
        if (!inScope(assignment, resource)) continue;
        const result = evaluateAssignment(assignment, resource);
        if (!result) continue;
        if (result.compliant) compliant += 1;
        else {
          failing += 1;
          nonCompliant.push({
            assignmentId: assignment.id,
            assignmentName: assignment.name,
            policyId: assignment.policyId,
            effect: assignment.effect,
            resourceId: resource.id,
            resourceName: resource.name,
            resourceType: resource.type,
            resourceGroupName: resource.resourceGroupName,
            reason: result.reason,
          });
        }
      }
    }
    const total = compliant + failing;
    return { ...assignment, compliant, nonCompliant: failing, total, compliancePct: total ? Math.round((compliant / total) * 100) : 100 };
  });
  const failingIds = new Set(nonCompliant.map((x) => x.resourceId));
  const evaluated = new Set();
  for (const a of assignments.filter((x) => x.enabled)) {
    for (const r of resources) if (inScope(a, r) && evaluateAssignment(a, r)) evaluated.add(r.id);
  }
  return {
    assignments: perAssignment,
    nonCompliant,
    summary: {
      resourcesEvaluated: evaluated.size,
      nonCompliantResources: failingIds.size,
      compliancePct: evaluated.size ? Math.round(((evaluated.size - failingIds.size) / evaluated.size) * 100) : 100,
      assignments: assignments.length,
    },
  };
}
