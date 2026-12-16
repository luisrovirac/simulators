import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";

const PERIODS = ["Monthly", "Quarterly", "Annual"];

export async function PATCH(request, { params }) {
  const auth = await guard("cost");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_budgets WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  const body = await request.json().catch(() => ({}));
  const name = body.name != null ? str(body.name, 100) : existing.name;
  const amount = body.amount != null ? Number(body.amount) : existing.amount;
  const spent = body.spent != null ? Number(body.spent) : existing.spent;
  const period = PERIODS.includes(body.period) ? body.period : existing.period;
  const subscriptionId = body.subscriptionId != null ? str(body.subscriptionId, 100) : existing.subscription_id;

  if (!name) return fail("validation", 400);
  if (!Number.isFinite(amount) || amount <= 0) return fail("validation", 400);
  if (!Number.isFinite(spent) || spent < 0) return fail("validation", 400);

  const subscription = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, subscriptionId);
  if (!subscription) return fail("not_found", 404);

  db.prepare("UPDATE az_budgets SET name = ?, amount = ?, spent = ?, period = ?, subscription_id = ? WHERE id = ? AND tenant_id = ?").run(
    name,
    amount,
    spent,
    period,
    subscriptionId,
    id,
    tid
  );
  logActivity({ tenantId: tid, operation: "Update budget", resourceName: name, principal: auth.user.email, subscriptionId });

  return ok({ item: { id, name, amount, spent, period, subscriptionId, subscriptionName: subscription.name } });
}

export async function DELETE(request, { params }) {
  const auth = await guard("cost");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_budgets WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  db.prepare("DELETE FROM az_budgets WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Delete budget", resourceName: existing.name, principal: auth.user.email });

  return ok({ ok: true });
}
