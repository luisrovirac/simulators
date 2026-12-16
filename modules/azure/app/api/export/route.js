import { getDb, getSetting } from "@/lib/db";
import { guard, ok } from "@/lib/api";

export async function GET() {
  const auth = await guard("settings");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const users = db
    .prepare("SELECT id, email, display_name, role, last_login, created_at FROM az_users WHERE tenant_id = ?")
    .all(tid);

  const data = {
    exportedAt: new Date().toISOString(),
    tenantName: getSetting(tid, "tenant_name", "Contoso"),
    subscriptions: db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ?").all(tid),
    resourceGroups: db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ?").all(tid),
    resources: db.prepare("SELECT * FROM az_resources WHERE tenant_id = ?").all(tid),
    users,
    roleAssignments: db.prepare("SELECT * FROM az_role_assignments WHERE tenant_id = ?").all(tid),
    alerts: db.prepare("SELECT * FROM az_alerts WHERE tenant_id = ?").all(tid),
    budgets: db.prepare("SELECT * FROM az_budgets WHERE tenant_id = ?").all(tid),
    activity: db.prepare("SELECT * FROM az_activity_log WHERE tenant_id = ? ORDER BY ts DESC").all(tid),
  };

  return ok(data);
}
