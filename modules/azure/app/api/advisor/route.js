import { getDb } from "@/lib/db";
import { guard, ok } from "@/lib/api";
import { computeAdvisor } from "@/lib/advisor";
import { loadResourcesForEvaluation } from "@/lib/governance";

export async function GET() {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const resources = loadResourcesForEvaluation(db, tid);
  const alerts = db.prepare("SELECT resource_id FROM az_alerts WHERE tenant_id = ? AND enabled = 1").all(tid);
  return ok({ resourceCount: resources.length, ...computeAdvisor(resources, { alerts }) });
}
