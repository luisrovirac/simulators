import { getDb, getSetting, setSetting } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";

export async function GET() {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  // Solo cuenta filas del tenant del usuario (las tablas son siempre az_*).
  const count = (table) => db.prepare(`SELECT COUNT(*) AS count FROM ${table} WHERE tenant_id = ?`).get(tid).count;

  return ok({
    tenantName: getSetting(tid, "tenant_name", "Contoso"),
    engine: "SQLite 3",
    database: "data/simuladores.db (az_*)",
    version: "1.0.0",
    counts: {
      subscriptions: count("az_subscriptions"),
      resourceGroups: count("az_resource_groups"),
      resources: count("az_resources"),
      users: count("az_users"),
      roleAssignments: count("az_role_assignments"),
      activity: count("az_activity_log"),
    },
  });
}

export async function PATCH(request) {
  const auth = await guard("settings");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const tenantName = str(body.tenantName, 80);
  if (tenantName.length < 2) return fail("validation", 400);

  setSetting(tid, "tenant_name", tenantName);
  logActivity({ tenantId: tid, operation: "Update tenant settings", resourceName: tenantName, principal: auth.user.email });

  return ok({ tenantName });
}
