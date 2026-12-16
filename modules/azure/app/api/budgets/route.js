import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";

const PERIODS = ["Monthly", "Quarterly", "Annual"];

export async function GET() {
  const auth = await guard("cost", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const rows = db
    .prepare(
      `SELECT b.*, s.name AS subscription_name FROM az_budgets b
       JOIN az_subscriptions s ON s.tenant_id = b.tenant_id AND s.id = b.subscription_id
       WHERE b.tenant_id = ?
       ORDER BY lower(b.name)`
    )
    .all(tid);

  return ok({
    items: rows.map((row) => ({
      id: row.id,
      name: row.name,
      subscriptionId: row.subscription_id,
      subscriptionName: row.subscription_name,
      amount: row.amount,
      spent: row.spent,
      period: row.period,
      createdAt: row.created_at,
    })),
  });
}

export async function POST(request) {
  const auth = await guard("cost");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const name = str(body.name, 100);
  const subscriptionId = str(body.subscriptionId, 100);
  const amount = Number(body.amount);
  const spent = Number(body.spent || 0);
  const period = PERIODS.includes(body.period) ? body.period : "Monthly";

  if (!name) return fail("validation", 400);
  if (!Number.isFinite(amount) || amount <= 0) return fail("validation", 400);
  if (!Number.isFinite(spent) || spent < 0) return fail("validation", 400);

  const db = getDb();
  const subscription = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, subscriptionId);
  if (!subscription) return fail("not_found", 404);

  const id = `bd-${crypto.randomUUID()}`;
  const now = new Date().toISOString();
  db.prepare(
    "INSERT INTO az_budgets (tenant_id, id, name, subscription_id, amount, spent, period, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  ).run(tid, id, name, subscriptionId, amount, spent, period, now);

  logActivity({ tenantId: tid, operation: "Create budget", resourceName: name, principal: auth.user.email, subscriptionId });

  return ok({
    item: {
      id,
      name,
      subscriptionId,
      subscriptionName: subscription.name,
      amount,
      spent,
      period,
      createdAt: now,
    },
  });
}
