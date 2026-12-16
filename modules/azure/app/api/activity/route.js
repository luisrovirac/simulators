import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok } from "@/lib/api";

export async function GET(request) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const { searchParams } = new URL(request.url);
  const q = (searchParams.get("q") || "").trim().toLowerCase();
  const status = searchParams.get("status");
  const level = searchParams.get("level");
  const hours = Number(searchParams.get("hours") || 0);
  const limit = Math.min(Number(searchParams.get("limit") || 300), 1000);

  const conditions = ["a.tenant_id = ?"];
  const args = [tid];
  if (status) {
    conditions.push("a.status = ?");
    args.push(status);
  }
  if (level) {
    conditions.push("a.level = ?");
    args.push(level);
  }
  if (hours > 0) {
    conditions.push("a.ts >= ?");
    args.push(new Date(Date.now() - hours * 3600 * 1000).toISOString());
  }
  const where = conditions.length ? `WHERE ${conditions.join(" AND ")}` : "";

  const rows = db
    .prepare(
      `SELECT a.*, s.name AS subscription_name FROM az_activity_log a
       LEFT JOIN az_subscriptions s ON s.tenant_id = a.tenant_id AND s.id = a.subscription_id
       ${where} ORDER BY a.ts DESC`
    )
    .all(...args);

  const filtered = q
    ? rows.filter((row) =>
        [row.operation, row.resource_name, row.principal, row.subscription_name]
          .filter(Boolean)
          .some((value) => String(value).toLowerCase().includes(q))
      )
    : rows;

  return ok({
    total: filtered.length,
    items: filtered.slice(0, limit).map((row) => ({
      id: row.id,
      ts: row.ts,
      operation: row.operation,
      status: row.status,
      level: row.level,
      resourceName: row.resource_name,
      resourceId: row.resource_id,
      principal: row.principal,
      subscriptionId: row.subscription_id,
      subscriptionName: row.subscription_name,
    })),
  });
}

export async function DELETE() {
  const auth = await guard("settings");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  db.prepare("DELETE FROM az_activity_log WHERE tenant_id = ?").run(tid);
  logActivity({ tenantId: tid,
    operation: "Purge activity log",
    resourceName: "Activity log",
    principal: auth.user.email,
    status: "Succeeded",
    level: "Warning",
  });

  return ok({ ok: true });
}
