import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, parseTags, str, tagsToJson } from "@/lib/api";
import { getType, monthlyCost, safeProps, safeTags } from "@/lib/catalog";
import { validateCollections } from "@/lib/catalog-ext";
import { resourceLookup } from "@/lib/catalog-v3";
import { checkLocks, effectiveLocks, enforcePolicies, evaluateAssignment, assignmentsInScope } from "@/lib/governance";

function loadResource(db, tid, id) {
  return db
    .prepare(
      `SELECT r.*, g.name AS group_name, g.tags AS group_tags, g.subscription_id AS subscription_id, s.name AS subscription_name
       FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE r.tenant_id = ? AND r.id = ?`
    )
    .get(tid, id);
}

export async function GET(request, { params }) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const row = loadResource(db, tid, id);
  if (!row) return fail("not_found", 404);

  const alerts = db.prepare("SELECT * FROM az_alerts WHERE tenant_id = ? AND resource_id = ? ORDER BY created_at DESC").all(tid, id);
  const assignments = db
    .prepare(
      `SELECT ra.*, u.display_name, u.email FROM az_role_assignments ra
       JOIN az_users u ON u.tenant_id = ra.tenant_id AND u.id = ra.principal_id
       WHERE ra.tenant_id = ? AND ra.scope IN (?, ?, ?) ORDER BY ra.created_at`
    )
    .all(tid, `resource:${id}`, `rg:${row.resource_group_id}`, `subscription:${row.subscription_id}`);

  const activity = db
    .prepare(
      `SELECT * FROM az_activity_log WHERE tenant_id = ? AND (resource_id = ? OR (resource_name = ? AND resource_id IS NULL))
       ORDER BY ts DESC LIMIT 15`
    )
    .all(tid, id, row.name);

  const target = { subscriptionId: row.subscription_id, resourceGroupId: row.resource_group_id, resourceId: row.id };
  const locks = effectiveLocks(db, tid, target);
  const evalTarget = {
    type: row.type,
    location: row.location,
    sku: row.sku,
    properties: safeProps(row),
    tags: parseTags(row.tags),
    rgTags: safeTags({ tags: row.group_tags }),
  };
  const policies = assignmentsInScope(db, tid, target)
    .map((assignment) => {
      const result = evaluateAssignment(assignment, evalTarget);
      if (!result) return null;
      return { id: assignment.id, name: assignment.name, policyId: assignment.policyId, effect: assignment.effect, scopeLabel: assignment.scopeLabel, ...result };
    })
    .filter(Boolean);

  return ok({
    locks,
    policies,
    item: {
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
    },
    alerts: alerts.map((alert) => ({
      id: alert.id,
      name: alert.name,
      severity: alert.severity,
      condition: alert.condition,
      enabled: !!alert.enabled,
      resourceId: alert.resource_id,
      createdAt: alert.created_at,
    })),
    assignments: assignments.map((assignment) => ({
      id: assignment.id,
      scope: assignment.scope,
      scopeLabel: assignment.scope_label,
      principalId: assignment.principal_id,
      principalName: assignment.display_name,
      principalEmail: assignment.email,
      role: assignment.role,
      createdAt: assignment.created_at,
    })),
    activity: activity.map((entry) => ({
      id: entry.id,
      ts: entry.ts,
      operation: entry.operation,
      status: entry.status,
      level: entry.level,
      principal: entry.principal,
    })),
  });
}

export async function PATCH(request, { params }) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = loadResource(db, tid, id);
  if (!existing) return fail("not_found", 404);

  const body = await request.json().catch(() => ({}));
  const action = str(body.action, 20);
  const target = { subscriptionId: existing.subscription_id, resourceGroupId: existing.resource_group_id, resourceId: id };
  const locked = checkLocks(db, tid, target, "write");
  if (locked) return locked;

  if (action === "move") {
    const targetId = str(body.targetResourceGroupId, 100);
    const destination = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, targetId);
    if (!destination) return fail("not_found", 404);
    if (destination.id === existing.resource_group_id) return fail("validation", 400);
    const sourceDeleteLock = checkLocks(db, tid, target, "delete");
    if (sourceDeleteLock) return sourceDeleteLock;
    const destLock = checkLocks(db, tid, { subscriptionId: destination.subscription_id, resourceGroupId: destination.id }, "write");
    if (destLock) return destLock;
    const clash = db
      .prepare("SELECT id FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? AND lower(name) = lower(?) AND type = ?").get(tid, destination.id, existing.name, existing.type);
    if (clash) return fail("duplicate", 409);
    const policy = enforcePolicies(
      db,
      tid,
      { subscriptionId: destination.subscription_id, resourceGroupId: destination.id },
      {
        type: existing.type,
        name: existing.name,
        location: existing.location,
        sku: existing.sku,
        properties: safeProps(existing),
        tags: parseTags(existing.tags),
        rgTags: parseTags(destination.tags),
      }
    );
    if (policy.response) return policy.response;
    const now = new Date().toISOString();
    db.prepare("UPDATE az_resources SET resource_group_id = ?, updated_at = ? WHERE id = ? AND tenant_id = ?").run(destination.id, now, id, tid);
    logActivity({ tenantId: tid,
      operation: "Move resources",
      resourceName: `${existing.name} → ${destination.name}`,
      resourceId: id,
      principal: auth.user.email,
      subscriptionId: destination.subscription_id,
    });
    return ok({ item: { id, resourceGroupId: destination.id, resourceGroupName: destination.name } });
  }

  if (action) {
    const definition = getType(existing.type);
    const nouns = { webapp: "web app", functionapp: "function app", aks: "Kubernetes cluster", vmss: "virtual machine scale set", containerapp: "container app" };
    const noun = nouns[definition?.key] || "virtual machine";
    const operations = {
      start: `Start ${noun}`,
      stop: `Stop ${noun}`,
      restart: `Restart ${noun}`,
    };
    const statuses = { start: "Running", stop: "Stopped", restart: "Running" };
    if (!operations[action]) return fail("validation", 400);
    db.prepare("UPDATE az_resources SET status = ?, updated_at = ? WHERE tenant_id = ? AND id = ?").run(
      statuses[action],
      new Date().toISOString(),
      tid,
      id
    );
    logActivity({ tenantId: tid,
      operation: operations[action],
      resourceName: existing.name,
      resourceId: id,
      principal: auth.user.email,
      subscriptionId: existing.subscription_id,
    });
    return ok({ item: { ...existing, status: statuses[action] } });
  }

  const definition = getType(existing.type);
  const nextProps = body.properties ? { ...safeProps(existing), ...body.properties } : safeProps(existing);
  const invalid = validateCollections(definition, nextProps, {
    selfId: id,
    previous: safeProps(existing),
    location: existing.location,
    lookup: resourceLookup(db, tid),
    vnets: db
      .prepare("SELECT id, name, properties FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.Network/virtualNetworks'").all(tid)
      .map((row) => ({ id: row.id, name: row.name, addressSpace: row.id === id ? nextProps.addressSpace : safeProps(row).addressSpace })),
  });
  if (invalid) return fail("validation", 400, { message: invalid.message });

  const policy = enforcePolicies(db, tid, target, {
    type: existing.type,
    name: existing.name,
    location: existing.location,
    sku: body.sku != null ? str(body.sku, 60) : existing.sku,
    properties: nextProps,
    tags: body.tags != null ? JSON.parse(tagsToJson(body.tags)) : parseTags(existing.tags),
    rgTags: safeTags({ tags: existing.group_tags }),
  });
  if (policy.response) {
    logActivity({ tenantId: tid,
      operation: "Update resource",
      resourceName: existing.name,
      resourceId: id,
      principal: auth.user.email,
      subscriptionId: existing.subscription_id,
      status: "Failed",
      level: "Error",
    });
    return policy.response;
  }

  if (definition?.key === "vnet" && Array.isArray(policy.resource.properties.subnetList)) {
    policy.resource.properties.subnets = policy.resource.properties.subnetList.length;
  }
  if (definition?.key === "nsg" && Array.isArray(policy.resource.properties.securityRules)) {
    policy.resource.properties.rules = policy.resource.properties.securityRules.length;
  }
  const properties = JSON.stringify(policy.resource.properties);
  const tags = JSON.stringify(policy.resource.tags);
  const sku = body.sku != null ? str(body.sku, 60) : existing.sku;
  const now = new Date().toISOString();

  db.prepare("UPDATE az_resources SET properties = ?, tags = ?, sku = ?, updated_at = ? WHERE id = ? AND tenant_id = ?").run(
    properties,
    tags,
    sku,
    now,
    id,
    tid
  );

  logActivity({ tenantId: tid,
    operation: "Update resource",
    resourceName: existing.name,
    resourceId: id,
    principal: auth.user.email,
    subscriptionId: existing.subscription_id,
  });

  return ok({ item: { id, properties: JSON.parse(properties), tags: parseTags(tags), sku, updatedAt: now } });
}

export async function DELETE(request, { params }) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = loadResource(db, tid, id);
  if (!existing) return fail("not_found", 404);

  const definition = getType(existing.type);
  const locked = checkLocks(db, tid, { subscriptionId: existing.subscription_id, resourceGroupId: existing.resource_group_id, resourceId: id }, "delete");
  if (locked) {
    logActivity({ tenantId: tid,
      operation: `Delete ${definition?.key === "vm" ? "virtual machine" : "resource"}`,
      resourceName: existing.name,
      resourceId: id,
      principal: auth.user.email,
      subscriptionId: existing.subscription_id,
      status: "Failed",
      level: "Error",
    });
    return locked;
  }
  db.prepare("DELETE FROM az_resources WHERE tenant_id = ? AND id = ?").run(tid, id);
  db.prepare("DELETE FROM az_locks WHERE tenant_id = ? AND scope = ?").run(tid, `resource:${id}`);
  logActivity({ tenantId: tid,
    operation: `Delete ${definition?.key === "vm" ? "virtual machine" : "resource"}`,
    resourceName: existing.name,
    principal: auth.user.email,
    subscriptionId: existing.subscription_id,
  });

  return ok({ ok: true });
}
