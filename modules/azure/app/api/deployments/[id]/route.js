import { getDb } from "@/lib/db";
import { fail, guard, ok } from "@/lib/api";

export async function GET(request, { params }) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const { id } = await params;
  const row = getDb().prepare("SELECT * FROM az_deployments WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!row) return fail("not_found", 404);
  const parse = (v, d) => {
    try {
      return JSON.parse(v);
    } catch {
      return d;
    }
  };
  return ok({
    item: {
      id: row.id,
      name: row.name,
      resourceGroupId: row.resource_group_id,
      resourceGroupName: row.resource_group_name,
      mode: row.mode,
      status: row.status,
      error: parse(row.error, row.error),
      durationMs: row.duration_ms,
      principal: row.principal,
      createdAt: row.created_at,
      template: parse(row.template, {}),
      parameters: parse(row.parameters, {}),
      outputs: parse(row.outputs, {}),
      changes: parse(row.changes, []),
    },
  });
}
