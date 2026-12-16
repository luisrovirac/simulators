import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";

const SEVERITIES = ["Sev1", "Sev2", "Sev3", "Sev4"];

export async function PATCH(request, { params }) {
  const auth = await guard("monitor");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_alerts WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  const body = await request.json().catch(() => ({}));
  const name = body.name != null ? str(body.name, 120) : existing.name;
  const condition = body.condition != null ? str(body.condition, 240) : existing.condition;
  const severity = SEVERITIES.includes(body.severity) ? body.severity : existing.severity;
  const enabled = body.enabled != null ? (body.enabled ? 1 : 0) : existing.enabled;
  let resourceId = existing.resource_id;

  if (body.resourceId != null) {
    const resource = db.prepare("SELECT id FROM az_resources WHERE tenant_id = ? AND id = ?").get(tid, body.resourceId);
    if (!resource) return fail("validation", 400);
    resourceId = resource.id;
  }

  if (!name) return fail("validation", 400);
  if (!condition) return fail("validation", 400);

  db.prepare("UPDATE az_alerts SET name = ?, condition = ?, severity = ?, enabled = ?, resource_id = ? WHERE id = ? AND tenant_id = ?").run(
    name,
    condition,
    severity,
    enabled,
    resourceId,
    id,
    tid
  );
  logActivity({ tenantId: tid, operation: "Update alert rule", resourceName: name, principal: auth.user.email });

  return ok({ item: { id, name, severity, condition, enabled: !!enabled, resourceId } });
}

export async function DELETE(request, { params }) {
  const auth = await guard("monitor");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_alerts WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  db.prepare("DELETE FROM az_alerts WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Delete alert rule", resourceName: existing.name, principal: auth.user.email });

  return ok({ ok: true });
}
