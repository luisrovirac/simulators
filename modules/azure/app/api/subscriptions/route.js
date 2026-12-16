import { NextResponse } from "next/server";
import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { guard, logActivity, ok, fail, str } from "@/lib/api";
import { monthlyCost } from "@/lib/catalog";

export async function GET() {
  const auth = await guard("subscription", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const items = db
    .prepare(
      `SELECT s.*,
        (SELECT COUNT(*) FROM az_resource_groups g WHERE g.tenant_id = s.tenant_id AND g.subscription_id = s.id) AS rg_count,
        (SELECT COUNT(*) FROM az_resources r
           JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
           WHERE r.tenant_id = s.tenant_id AND g.subscription_id = s.id) AS res_count
       FROM az_subscriptions s WHERE s.tenant_id = ? ORDER BY lower(s.name)`
    )
    .all(tid);

  const resourceRows = db
    .prepare(
      `SELECT r.*, g.subscription_id FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       WHERE r.tenant_id = ?`
    )
    .all(tid);
  const costMap = {};
  for (const row of resourceRows) {
    costMap[row.subscription_id] = (costMap[row.subscription_id] || 0) + monthlyCost(row);
  }

  return ok({
    items: items.map((item) => ({
      id: item.id,
      name: item.name,
      offer: item.offer,
      state: item.state,
      tenant: item.tenant,
      createdAt: item.created_at,
      resourceGroupCount: item.rg_count,
      resourceCount: item.res_count,
      monthlyCost: Math.round((costMap[item.id] || 0) * 100) / 100,
    })),
  });
}

export async function POST(request) {
  const auth = await guard("subscription");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const name = str(body.name, 80);
  if (name.length < 2) return fail("validation", 400);

  const db = getDb();
  const id = crypto.randomUUID();
  const offer = str(body.offer, 60) || "Pay-As-You-Go";
  const state = ["Enabled", "Disabled", "Warned"].includes(body.state) ? body.state : "Enabled";

  db.prepare("INSERT INTO az_subscriptions (tenant_id, id, name, offer, state, tenant, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)").run(
    tid,
    id,
    name,
    offer,
    state,
    str(body.tenant, 120) || "contoso.onmicrosoft.com",
    new Date().toISOString()
  );
  logActivity({ tenantId: tid, operation: "Create subscription", resourceName: name, principal: auth.user.email, subscriptionId: id });

  return ok({ item: { id, name, offer, state } });
}
