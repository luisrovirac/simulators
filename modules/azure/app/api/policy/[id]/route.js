import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { getPolicyDefinition, shapeAssignment } from "@/lib/governance";

export async function PATCH(request, { params }) {
  const auth = await guard("governance");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const { id } = await params;
  const db = getDb();
  const row = db.prepare("SELECT * FROM az_policy_assignments WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!row) return fail("not_found", 404);
  const body = await request.json().catch(() => ({}));
  const definition = getPolicyDefinition(row.policy_id);
  const effect = body.effect != null ? str(body.effect, 20) : row.effect;
  if (!definition.effects.includes(effect)) return fail("validation", 400);
  const enabled = body.enabled != null ? (body.enabled ? 1 : 0) : row.enabled;
  const parameters = body.parameters ? JSON.stringify({ ...JSON.parse(row.parameters || "{}"), ...body.parameters }) : row.parameters;
  db.prepare("UPDATE az_policy_assignments SET effect = ?, enabled = ?, parameters = ? WHERE id = ? AND tenant_id = ?").run(effect, enabled, parameters, id, tid);
  logActivity({ tenantId: tid, operation: "Update policy assignment", resourceName: row.name, principal: auth.user.email });
  return ok({ item: shapeAssignment(db.prepare("SELECT * FROM az_policy_assignments WHERE tenant_id = ? AND id = ?").get(tid, id)) });
}

export async function DELETE(request, { params }) {
  const auth = await guard("governance");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const { id } = await params;
  const db = getDb();
  const row = db.prepare("SELECT * FROM az_policy_assignments WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!row) return fail("not_found", 404);
  db.prepare("DELETE FROM az_policy_assignments WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Delete policy assignment", resourceName: row.name, principal: auth.user.email });
  return ok({ ok: true });
}
