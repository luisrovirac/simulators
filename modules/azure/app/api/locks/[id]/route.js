import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok } from "@/lib/api";

export async function DELETE(request, { params }) {
  const auth = await guard("governance");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const { id } = await params;
  const db = getDb();
  const lock = db.prepare("SELECT * FROM az_locks WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!lock) return fail("not_found", 404);
  db.prepare("DELETE FROM az_locks WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Delete management lock", resourceName: `${lock.scope_label} (${lock.level})`, principal: auth.user.email });
  return ok({ ok: true });
}
