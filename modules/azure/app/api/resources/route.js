import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, parseTags, str, tagsToJson } from "@/lib/api";
import { RESOURCE_TYPES, deriveSku, getType, monthlyCost, safeProps, safeTags } from "@/lib/catalog";
import { validateCollections } from "@/lib/catalog-ext";
import { resourceLookup } from "@/lib/catalog-v3";
import { checkLocks, enforcePolicies } from "@/lib/governance";

const CREATE_OPERATIONS = {
  vm: "Create virtual machine",
  storage: "Create storage account",
  webapp: "Create web app",
  plan: "Create App Service plan",
  sql: "Create SQL server",
  vnet: "Create virtual network",
  nsg: "Create network security group",
  pip: "Create public IP address",
  keyvault: "Create key vault",
  acr: "Create container registry",
  loganalytics: "Create Log Analytics workspace",
  appinsights: "Create Application Insights",
  identity: "Create managed identity",
  aks: "Create Kubernetes service",
  functionapp: "Create function app",
  cosmos: "Create Azure Cosmos DB account",
  rsv: "Create Recovery Services vault",
};

function shapeResource(row) {
  return {
    id: row.id,
    name: row.name,
    type: row.type,
    resourceGroupId: row.resource_group_id,
    resourceGroupName: row.group_name,
    subscriptionId: row.subscription_id,
    subscriptionName: row.subscription_name,
    location: row.location,
    sku: row.sku,
    properties: safeProps(row),
    tags: parseTags(row.tags),
    status: row.status,
    createdAt: row.created_at,
    updatedAt: row.updated_at,
    monthlyCost: monthlyCost(row),
  };
}

export async function GET(request) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const { searchParams } = new URL(request.url);
  const q = (searchParams.get("q") || "").trim().toLowerCase();
  const type = searchParams.get("type");
  const subscriptionId = searchParams.get("subscriptionId");
  const resourceGroupId = searchParams.get("resourceGroupId");
  const limit = Number(searchParams.get("limit") || 500);

  const rows = db
    .prepare(
      `SELECT r.*, g.name AS group_name, g.subscription_id AS subscription_id, s.name AS subscription_name
       FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE r.tenant_id = ?
       ORDER BY lower(r.name)`
    )
    .all(tid);

  const items = rows
    .filter((row) => {
      if (q && !row.name.toLowerCase().includes(q) && !row.type.toLowerCase().includes(q)) return false;
      if (type && row.type !== type) return false;
      if (subscriptionId && row.subscription_id !== subscriptionId) return false;
      if (resourceGroupId && row.resource_group_id !== resourceGroupId) return false;
      return true;
    })
    .slice(0, limit)
    .map(shapeResource);

  return ok({ items });
}

export async function POST(request) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const name = str(body.name, 64);
  const type = str(body.type, 120);
  const resourceGroupId = str(body.resourceGroupId, 100);
  const location = str(body.location, 60);

  if (!/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,62}[a-zA-Z0-9]$/.test(name)) return fail("name_invalid", 400);
  if (!getType(type)) return fail("validation", 400);
  if (!location) return fail("validation", 400);

  const db = getDb();
  const group = db
    .prepare(
      `SELECT g.*, s.name AS subscription_name FROM az_resource_groups g
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id WHERE g.tenant_id = ? AND g.id = ?`
    )
    .get(tid, resourceGroupId);
  if (!group) return fail("not_found", 404);

  const duplicate = db
    .prepare("SELECT id FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? AND lower(name) = lower(?) AND type = ?").get(tid, resourceGroupId, name, type);
  if (duplicate) return fail("duplicate", 409);

  const definition = getType(type);
  const target = { subscriptionId: group.subscription_id, resourceGroupId: group.id };
  const locked = checkLocks(db, tid, target, "write");
  if (locked) return locked;

  const baseProps = { ...(definition.defaults || {}), ...(body.properties || {}) };
  const invalid = validateCollections(definition, baseProps, {
    vnets: loadVnets(db, tid),
    selfId: null,
    location,
    lookup: resourceLookup(db, tid),
  });
  if (invalid) return fail("validation", 400, { message: invalid.message });

  const policy = enforcePolicies(db, tid, target, {
    type,
    name,
    location,
    sku: str(body.sku, 60) || deriveSku(definition, baseProps),
    properties: baseProps,
    tags: JSON.parse(tagsToJson(body.tags)),
    rgTags: safeTags(group),
  });
  if (policy.response) {
    logActivity({ tenantId: tid,
      operation: CREATE_OPERATIONS[definition.key] || "Create resource",
      resourceName: name,
      principal: auth.user.email,
      subscriptionId: group.subscription_id,
      status: "Failed",
      level: "Error",
    });
    return policy.response;
  }
  const properties = policy.resource.properties;
  const tags = JSON.stringify(policy.resource.tags);
  const sku = str(body.sku, 60) || deriveSku(definition, properties) || definition.sku || "—";
  const status = ["vm", "vmss", "webapp", "functionapp", "aks", "containerapp"].includes(definition.key) ? "Running" : "Active";
  const id = `res-${crypto.randomUUID()}`;
  const now = new Date().toISOString();

  db.prepare(
    `INSERT INTO az_resources (tenant_id, id, name, type, resource_group_id, location, sku, properties, tags, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  ).run(tid, id, name, type, resourceGroupId, location, sku, JSON.stringify(properties), tags, status, now, now);

  logActivity({ tenantId: tid,
    operation: CREATE_OPERATIONS[definition.key] || "Create resource",
    resourceName: name,
    resourceId: id,
    principal: auth.user.email,
    subscriptionId: group.subscription_id,
  });

  return ok({
    item: shapeResource({
      ...{
        id,
        name,
        type,
        resource_group_id: resourceGroupId,
        group_name: group.name,
        subscription_id: group.subscription_id,
        subscription_name: group.subscription_name,
        location,
        sku,
        properties: JSON.stringify(properties),
        tags,
        status,
        created_at: now,
        updated_at: now,
      },
    }),
  });
}

function loadVnets(db, tid) {
  return db
    .prepare("SELECT id, name, properties FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.Network/virtualNetworks'").all(tid)
    .map((row) => ({ id: row.id, name: row.name, addressSpace: safeProps(row).addressSpace }));
}

export { RESOURCE_TYPES };
