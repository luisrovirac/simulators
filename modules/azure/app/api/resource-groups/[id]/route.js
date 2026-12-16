import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, parseTags, str, tagsToJson } from "@/lib/api";
import { monthlyCost, safeProps } from "@/lib/catalog";
import { checkLocks, checkLocksForGroupDelete, effectiveLocks } from "@/lib/governance";

export async function GET(request, { params }) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const row = db
    .prepare(
      `SELECT g.*, s.name AS subscription_name FROM az_resource_groups g
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id WHERE g.tenant_id = ? AND g.id = ?`
    )
    .get(tid, id);
  if (!row) return fail("not_found", 404);

  const resources = db
    .prepare(
      `SELECT r.*, g.name AS group_name, g.subscription_id AS subscription_id
       FROM az_resources r JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       WHERE r.tenant_id = ? AND r.resource_group_id = ? ORDER BY lower(r.name)`
    )
    .all(tid, id);

  const assignments = db
    .prepare(
      `SELECT ra.*, u.display_name, u.email FROM az_role_assignments ra
       JOIN az_users u ON u.tenant_id = ra.tenant_id AND u.id = ra.principal_id WHERE ra.tenant_id = ? AND ra.scope = ? ORDER BY ra.created_at`
    )
    .all(tid, `rg:${id}`);

  const totalCost = resources.reduce((sum, resource) => sum + monthlyCost(resource), 0);

  return ok({
    locks: effectiveLocks(db, tid, { subscriptionId: row.subscription_id, resourceGroupId: row.id }),
    item: {
      id: row.id,
      name: row.name,
      subscriptionId: row.subscription_id,
      subscriptionName: row.subscription_name,
      location: row.location,
      tags: parseTags(row.tags),
      createdAt: row.created_at,
      provisioned: "Succeeded",
      monthlyCost: Math.round(totalCost * 100) / 100,
      resourceCount: resources.length,
    },
    resources: resources.map((resource) => ({
      id: resource.id,
      name: resource.name,
      type: resource.type,
      location: resource.location,
      sku: resource.sku,
      status: resource.status,
      tags: parseTags(resource.tags),
      properties: safeProps(resource),
      createdAt: resource.created_at,
      updatedAt: resource.updated_at,
      resourceGroupId: resource.resource_group_id,
      resourceGroupName: resource.group_name,
      subscriptionId: resource.subscription_id,
      monthlyCost: monthlyCost(resource),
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
  });
}

export async function PATCH(request, { params }) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);
  const locked = checkLocks(db, tid, { subscriptionId: existing.subscription_id, resourceGroupId: id }, "write");
  if (locked) return locked;

  const body = await request.json().catch(() => ({}));
  const name = body.name != null ? str(body.name, 90) : existing.name;
  if (!/^[a-zA-Z0-9._()-]{2,90}$/.test(name)) return fail("name_invalid", 400);
  const location = body.location != null ? str(body.location, 60) : existing.location;
  if (!location) return fail("validation", 400);
  const tags = body.tags != null ? tagsToJson(body.tags) : existing.tags;

  const duplicate = db
    .prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND subscription_id = ? AND lower(name) = lower(?) AND id <> ?").get(tid, existing.subscription_id, name, id);
  if (duplicate) return fail("duplicate", 409);

  db.prepare("UPDATE az_resource_groups SET name = ?, location = ?, tags = ? WHERE id = ? AND tenant_id = ?").run(name, location, tags, id, tid);
  logActivity({ tenantId: tid,
    operation: "Update resource group",
    resourceName: name,
    principal: auth.user.email,
    subscriptionId: existing.subscription_id,
  });

  return ok({ item: { id, name, location, tags: parseTags(tags) } });
}

export async function DELETE(request, { params }) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  const locked = checkLocksForGroupDelete(db, tid, existing);
  if (locked) {
    logActivity({ tenantId: tid,
      operation: "Delete resource group",
      resourceName: existing.name,
      principal: auth.user.email,
      subscriptionId: existing.subscription_id,
      status: "Failed",
      level: "Error",
    });
    return locked;
  }
  const count = db.prepare("SELECT COUNT(*) AS count FROM az_resources WHERE tenant_id = ? AND resource_group_id = ?").get(tid, id).count;
  db.prepare(
    "DELETE FROM az_locks WHERE tenant_id = ? AND (scope = ? OR scope IN (SELECT 'resource:' || id FROM az_resources WHERE tenant_id = ? AND resource_group_id = ?))"
  ).run(tid, `rg:${id}`, tid, id);
  db.prepare("DELETE FROM az_policy_assignments WHERE tenant_id = ? AND scope = ?").run(tid, `rg:${id}`);
  db.prepare("DELETE FROM az_resource_groups WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid,
    operation: "Delete resource group",
    resourceName: existing.name,
    principal: auth.user.email,
    subscriptionId: existing.subscription_id,
    status: "Succeeded",
  });

  return ok({ ok: true, deletedResources: count });
}
