import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, parseTags, str, tagsToJson } from "@/lib/api";
import { monthlyCost } from "@/lib/catalog";

function mapGroup(row) {
  return {
    id: row.id,
    name: row.name,
    subscriptionId: row.subscription_id,
    subscriptionName: row.subscription_name,
    location: row.location,
    tags: parseTags(row.tags),
    createdAt: row.created_at,
    resourceCount: row.res_count || 0,
  };
}

export async function GET(request) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const { searchParams } = new URL(request.url);
  const subscriptionId = searchParams.get("subscriptionId");
  const q = (searchParams.get("q") || "").trim().toLowerCase();

  const rows = db
    .prepare(
      `SELECT g.*, s.name AS subscription_name,
        (SELECT COUNT(*) FROM az_resources r WHERE r.tenant_id = g.tenant_id AND r.resource_group_id = g.id) AS res_count
       FROM az_resource_groups g
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE g.tenant_id = ? AND (? IS NULL OR g.subscription_id = ?)
       ORDER BY lower(g.name)`
    )
    .all(tid, subscriptionId || null, subscriptionId || null);

  const resources = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ?").all(tid);
  const costByGroup = {};
  for (const resource of resources) {
    costByGroup[resource.resource_group_id] = (costByGroup[resource.resource_group_id] || 0) + monthlyCost(resource);
  }

  const items = rows
    .filter((row) => !q || row.name.toLowerCase().includes(q))
    .map((row) => ({ ...mapGroup(row), monthlyCost: Math.round((costByGroup[row.id] || 0) * 100) / 100 }));

  return ok({ items });
}

export async function POST(request) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const name = str(body.name, 90);
  const subscriptionId = str(body.subscriptionId, 80);
  const location = str(body.location, 60);

  if (!/^[a-zA-Z0-9._()-]{2,90}$/.test(name)) return fail("name_invalid", 400);
  if (!location) return fail("validation", 400);

  const db = getDb();
  const subscription = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, subscriptionId);
  if (!subscription) return fail("not_found", 404);

  const duplicate = db
    .prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND subscription_id = ? AND lower(name) = lower(?)").get(tid, subscriptionId, name);
  if (duplicate) return fail("duplicate", 409);

  const id = `rg-${crypto.randomUUID()}`;
  const now = new Date().toISOString();
  db.prepare(
    "INSERT INTO az_resource_groups (tenant_id, id, name, subscription_id, location, tags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
  ).run(tid, id, name, subscriptionId, location, tagsToJson(body.tags), now);

  logActivity({ tenantId: tid,
    operation: "Create or update resource group",
    resourceName: name,
    principal: auth.user.email,
    subscriptionId,
  });

  return ok({
    item: {
      id,
      name,
      subscriptionId,
      subscriptionName: subscription.name,
      location,
      tags: parseTags(tagsToJson(body.tags)),
      createdAt: now,
      resourceCount: 0,
      monthlyCost: 0,
    },
  });
}
