import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { ROLE_DEFINITIONS } from "@/lib/catalog";

const VALID_ROLES = ROLE_DEFINITIONS.map((role) => role.id);

export async function GET(request) {
  const auth = await guard("identity", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const rows = db
    .prepare(
      `SELECT ra.*, u.display_name, u.email FROM az_role_assignments ra
       JOIN az_users u ON u.tenant_id = ra.tenant_id AND u.id = ra.principal_id
       WHERE ra.tenant_id = ?
       ORDER BY ra.created_at DESC`
    )
    .all(tid);

  return ok({
    items: rows.map((row) => ({
      id: row.id,
      scope: row.scope,
      scopeLabel: row.scope_label,
      principalId: row.principal_id,
      principalName: row.display_name,
      principalEmail: row.email,
      role: row.role,
      createdAt: row.created_at,
    })),
  });
}

export async function POST(request) {
  const auth = await guard("identity");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const principalId = str(body.principalId, 100);
  const role = str(body.role, 60);
  const scopeType = str(body.scopeType, 20);
  const scopeId = str(body.scopeId, 100);

  if (!VALID_ROLES.includes(role)) return fail("validation", 400);
  if (!["subscription", "rg", "resource"].includes(scopeType)) return fail("validation", 400);

  const db = getDb();
  const principal = db.prepare("SELECT * FROM az_users WHERE tenant_id = ? AND id = ?").get(tid, principalId);
  if (!principal) return fail("not_found", 404);

  let scopeLabel = "";
  if (scopeType === "subscription") {
    const subscription = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND id = ?").get(tid, scopeId);
    if (!subscription) return fail("not_found", 404);
    scopeLabel = subscription.name;
  } else if (scopeType === "rg") {
    const group = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, scopeId);
    if (!group) return fail("not_found", 404);
    scopeLabel = group.name;
  } else {
    const resource = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND id = ?").get(tid, scopeId);
    if (!resource) return fail("not_found", 404);
    scopeLabel = resource.name;
  }

  const scope = `${scopeType}:${scopeId}`;
  const duplicate = db
    .prepare("SELECT id FROM az_role_assignments WHERE tenant_id = ? AND scope = ? AND principal_id = ? AND role = ?").get(tid, scope, principalId, role);
  if (duplicate) return fail("duplicate", 409);

  const id = `ra-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  const now = new Date().toISOString();
  db.prepare(
    "INSERT INTO az_role_assignments (tenant_id, id, scope, scope_label, principal_id, role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)"
  ).run(tid, id, scope, scopeLabel, principalId, role, now);

  logActivity({ tenantId: tid, operation: "Assign role", resourceName: scopeLabel, principal: auth.user.email });

  return ok({
    item: {
      id,
      scope,
      scopeLabel,
      principalId,
      principalName: principal.display_name,
      principalEmail: principal.email,
      role,
      createdAt: now,
    },
  });
}
