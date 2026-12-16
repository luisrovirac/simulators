import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { effectiveLocks, scopeLabelFor, shapeLock } from "@/lib/governance";

const LEVELS = ["CanNotDelete", "ReadOnly"];

function subscriptionOf(db, tid, scope) {
  const [kind, id] = scope.split(/:(.*)/s);
  if (kind === "subscription") return id;
  if (kind === "rg") return db.prepare("SELECT subscription_id FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, id)?.subscription_id || null;
  if (kind === "resource") {
    return (
      db
        .prepare(
          "SELECT g.subscription_id FROM az_resources r JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id WHERE r.tenant_id = ? AND r.id = ?"
        )
        .get(tid, id)?.subscription_id || null
    );
  }
  return null;
}

// GET /api/locks?scope=rg:<id>&effective=1
export async function GET(request) {
  const auth = await guard("governance", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const { searchParams } = new URL(request.url);
  const scope = searchParams.get("scope");
  if (scope && searchParams.get("effective")) {
    const [kind, id] = scope.split(/:(.*)/s);
    let target = {};
    if (kind === "subscription") target = { subscriptionId: id };
    if (kind === "rg") {
      const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, id);
      target = { subscriptionId: rg?.subscription_id, resourceGroupId: id };
    }
    if (kind === "resource") {
      const r = db.prepare("SELECT r.id, r.resource_group_id, g.subscription_id FROM az_resources r JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id WHERE r.tenant_id = ? AND r.id = ?").get(tid, id);
      target = { subscriptionId: r?.subscription_id, resourceGroupId: r?.resource_group_id, resourceId: id };
    }
    return ok({ items: effectiveLocks(db, tid, target) });
  }
  const rows = scope
    ? db.prepare("SELECT * FROM az_locks WHERE tenant_id = ? AND scope = ? ORDER BY created_at DESC").all(tid, scope)
    : db.prepare("SELECT * FROM az_locks WHERE tenant_id = ? ORDER BY created_at DESC").all(tid);
  return ok({ items: rows.map(shapeLock) });
}

export async function POST(request) {
  // Microsoft.Authorization/locks/* — solo Owner / User Access Administrator (no Contributor).
  const auth = await guard("governance");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const body = await request.json().catch(() => ({}));
  const name = str(body.name, 90);
  const scope = str(body.scope, 200);
  const level = str(body.level, 20);
  const notes = str(body.notes, 512);
  if (!/^[a-zA-Z0-9._-]{1,90}$/.test(name)) return fail("name_invalid", 400);
  if (!LEVELS.includes(level)) return fail("validation", 400);
  const label = scopeLabelFor(db, tid, scope);
  if (!label || scope === "tenant") return fail("not_found", 404);
  const dup = db.prepare("SELECT id FROM az_locks WHERE tenant_id = ? AND scope = ? AND lower(name) = lower(?)").get(tid, scope, name);
  if (dup) return fail("duplicate", 409);

  const id = `lock-${crypto.randomUUID()}`;
  const now = new Date().toISOString();
  db.prepare("INSERT INTO az_locks (tenant_id, id, name, scope, scope_label, level, notes, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)").run(
    tid,
    id,
    name,
    scope,
    label,
    level,
    notes,
    auth.user.email,
    now
  );
  logActivity({ tenantId: tid,
    operation: "Create management lock",
    resourceName: `${label} (${level})`,
    principal: auth.user.email,
    subscriptionId: subscriptionOf(db, tid, scope),
  });
  return ok({ item: shapeLock(db.prepare("SELECT * FROM az_locks WHERE tenant_id = ? AND id = ?").get(tid, id)) });
}
