import { checkLocksForSubscriptionDelete } from "@/lib/governance";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { monthlyCost } from "@/lib/catalog";

export async function GET(request, { params }) {
  const auth = await guard("subscription", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const item = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!item) return fail("not_found", 404);

  const groups = db
    .prepare(
      `SELECT g.*, (SELECT COUNT(*) FROM az_resources r WHERE r.tenant_id = g.tenant_id AND r.resource_group_id = g.id) AS res_count
       FROM az_resource_groups g WHERE g.tenant_id = ? AND g.subscription_id = ? ORDER BY lower(g.name)`
    )
    .all(tid, id);

  const resources = db
    .prepare(
      `SELECT r.*, g.name AS group_name FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       WHERE r.tenant_id = ? AND g.subscription_id = ?`
    )
    .all(tid, id);

  const totalCost = resources.reduce((sum, resource) => sum + monthlyCost(resource), 0);
  const budget = db
    .prepare("SELECT SUM(amount) AS amount, SUM(spent) AS spent FROM az_budgets WHERE tenant_id = ? AND subscription_id = ?").get(tid, id);

  return ok({
    item: {
      id: item.id,
      name: item.name,
      offer: item.offer,
      state: item.state,
      tenant: item.tenant,
      createdAt: item.created_at,
      monthlyCost: Math.round(totalCost * 100) / 100,
      resourceCount: resources.length,
      resourceGroupCount: groups.length,
      budget: budget?.amount || 0,
      spent: budget?.spent || 0,
    },
    groups: groups.map((group) => ({
      id: group.id,
      name: group.name,
      location: group.location,
      tags: group.tags,
      resourceCount: group.res_count,
      createdAt: group.created_at,
    })),
    resources: resources.map((resource) => ({
      id: resource.id,
      name: resource.name,
      type: resource.type,
      location: resource.location,
      status: resource.status,
      resourceGroupId: resource.resource_group_id,
      resourceGroupName: resource.group_name,
    })),
  });
}

export async function PATCH(request, { params }) {
  const auth = await guard("subscription");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const body = await request.json().catch(() => ({}));
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  const name = body.name != null ? str(body.name, 80) : existing.name;
  if (name.length < 2) return fail("validation", 400);
  const offer = body.offer != null ? str(body.offer, 60) : existing.offer;
  const state = body.state != null && ["Enabled", "Disabled", "Warned"].includes(body.state) ? body.state : existing.state;

  db.prepare("UPDATE az_subscriptions SET name = ?, offer = ?, state = ? WHERE id = ? AND tenant_id = ?").run(name, offer, state, id, tid);
  logActivity({ tenantId: tid, operation: "Update subscription", resourceName: name, principal: auth.user.email, subscriptionId: id });

  return ok({ item: { id, name, offer, state } });
}

export async function DELETE(request, { params }) {
  const auth = await guard("subscription");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);
  const locked = checkLocksForSubscriptionDelete(db, tid, id);
  if (locked) return locked;

  db.prepare("DELETE FROM az_subscriptions WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Delete subscription", resourceName: existing.name, principal: auth.user.email, subscriptionId: id });

  return ok({ ok: true });
}
