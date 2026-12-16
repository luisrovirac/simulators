import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok } from "@/lib/api";

export async function DELETE(request, { params }) {
  const auth = await guard("identity");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db
    .prepare(
      `SELECT ra.*, u.display_name FROM az_role_assignments ra
       JOIN az_users u ON u.tenant_id = ra.tenant_id AND u.id = ra.principal_id WHERE ra.tenant_id = ? AND ra.id = ?`
    )
    .get(tid, id);
  if (!existing) return fail("not_found", 404);

  db.prepare("DELETE FROM az_role_assignments WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Remove role assignment", resourceName: existing.scope_label, principal: auth.user.email });

  return ok({ ok: true });
}
