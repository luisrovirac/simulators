import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import {
  POLICY_DEFINITIONS,
  complianceReport,
  getPolicyDefinition,
  publicPolicyDefinition,
  scopeLabelFor,
  shapeAssignment,
} from "@/lib/governance";

export async function GET() {
  const auth = await guard("governance", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const report = complianceReport(db, tid);
  return ok({ definitions: POLICY_DEFINITIONS.map(publicPolicyDefinition), ...report });
}

export async function POST(request) {
  const auth = await guard("governance");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const body = await request.json().catch(() => ({}));
  const definition = getPolicyDefinition(str(body.policyId, 80));
  if (!definition) return fail("validation", 400);
  const name = str(body.name, 120) || definition.name.en;
  const scope = str(body.scope, 200) || "tenant";
  const effect = str(body.effect, 20) || definition.defaultEffect;
  if (!definition.effects.includes(effect)) return fail("validation", 400);
  const label = scopeLabelFor(db, tid, tid, scope);
  if (!label) return fail("not_found", 404);

  const parameters = {};
  for (const param of definition.params) {
    const value = body.parameters?.[param.key] ?? param.default;
    if (value == null || String(value).trim() === "") return fail("validation", 400);
    parameters[param.key] = String(value).trim();
  }

  const id = `pa-${crypto.randomUUID()}`;
  db.prepare(
    `INSERT INTO az_policy_assignments (tenant_id, id, policy_id, name, scope, scope_label, effect, parameters, enabled, created_by, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)`
  ).run(tid, id, definition.id, name, scope, label, effect, JSON.stringify(parameters), auth.user.email, new Date().toISOString());
  logActivity({ tenantId: tid, operation: "Create policy assignment", resourceName: `${name} @ ${label}`, principal: auth.user.email });
  return ok({ item: shapeAssignment(db.prepare("SELECT * FROM az_policy_assignments WHERE tenant_id = ? AND id = ?").get(tid, id)) });
}
