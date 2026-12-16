import { getDb } from "@/lib/db";
import { fail, guard, ok, parseTags } from "@/lib/api";
import { safeProps } from "@/lib/catalog";
import { exportTemplate } from "@/lib/arm";

export async function GET(request, { params }) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const { id } = await params;
  const db = getDb();
  const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!rg) return fail("not_found", 404);
  const resources = db
    .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? ORDER BY name")
    .all(tid, id)
    .map((row) => ({ ...row, properties: safeProps(row), tags: parseTags(row.tags) }));
  return ok({ template: exportTemplate(resources) });
}
