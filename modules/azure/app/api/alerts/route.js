import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";

const SEVERITIES = ["Sev1", "Sev2", "Sev3", "Sev4"];

function shape(row) {
  return {
    id: row.id,
    name: row.name,
    severity: row.severity,
    condition: row.condition,
    enabled: !!row.enabled,
    resourceId: row.resource_id,
    resourceName: row.resource_name,
    resourceType: row.resource_type,
    subscriptionId: row.subscription_id,
    createdAt: row.created_at,
  };
}

export async function GET() {
  const auth = await guard("monitor", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const rows = db
    .prepare(
      `SELECT a.*, r.name AS resource_name, r.type AS resource_type, g.subscription_id
       FROM az_alerts a
       LEFT JOIN az_resources r ON r.tenant_id = a.tenant_id AND r.id = a.resource_id
       LEFT JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       WHERE a.tenant_id = ?
       ORDER BY a.created_at DESC`
    )
    .all(tid);

  return ok({ items: rows.map(shape) });
}

export async function POST(request) {
  const auth = await guard("monitor");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const name = str(body.name, 120);
  const resourceId = str(body.resourceId, 100);
  const severity = SEVERITIES.includes(body.severity) ? body.severity : "Sev3";
  const condition = str(body.condition, 240);

  if (!name) return fail("validation", 400);
  if (!condition) return fail("validation", 400);

  const db = getDb();
  const resource = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND id = ?").get(tid, resourceId);
  if (!resource) return fail("validation", 400);

  const id = `al-${crypto.randomUUID()}`;
  const now = new Date().toISOString();
  db.prepare(
    "INSERT INTO az_alerts (tenant_id, id, name, resource_id, severity, condition, enabled, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  ).run(tid, id, name, resourceId, severity, condition, body.enabled === false ? 0 : 1, now);

  logActivity({ tenantId: tid, operation: "Create alert rule", resourceName: name, resourceId: resource.id, principal: auth.user.email });

  return ok({
    item: shape({
      id,
      name,
      severity,
      condition,
      enabled: body.enabled === false ? 0 : 1,
      resource_id: resourceId,
      resource_name: resource.name,
      resource_type: resource.type,
      created_at: now,
    }),
  });
}
