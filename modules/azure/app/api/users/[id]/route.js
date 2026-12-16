import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { hashPassword } from "@/lib/password";
import { SELF_USER_ID } from "@/lib/auth";
import { ROLE_DEFINITIONS } from "@/lib/catalog";

const VALID_ROLES = ROLE_DEFINITIONS.map((role) => role.id);

function adminCount(db, tid) {
  return db.prepare("SELECT COUNT(*) AS count FROM az_users WHERE tenant_id = ? AND role = 'Global Administrator'").get(tid).count;
}

export async function PATCH(request, { params }) {
  const auth = await guard("identity");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_users WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);

  const body = await request.json().catch(() => ({}));
  const displayName = body.displayName != null ? str(body.displayName, 80) : existing.display_name;
  // El correo de la identidad propia (usr-me) lo fija la plataforma: no se cambia.
  const email = body.email != null && id !== SELF_USER_ID ? str(body.email, 160).toLowerCase() : existing.email;
  const role = body.role != null ? str(body.role, 60) : existing.role;
  const password = body.password ? String(body.password) : "";

  if (displayName.length < 2) return fail("validation", 400);
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return fail("validation", 400);
  if (!VALID_ROLES.includes(role)) return fail("validation", 400);
  if (password && password.length < 8) return fail("validation", 400);

  const duplicate = db.prepare("SELECT id FROM az_users WHERE tenant_id = ? AND lower(email) = ? AND id <> ?").get(tid, email, id);
  if (duplicate) return fail("duplicate", 409);

  if (existing.role === "Global Administrator" && role !== "Global Administrator" && adminCount(db, tid) <= 1) {
    return fail("last_admin", 400);
  }

  const hash = password ? hashPassword(password) : existing.password_hash;
  db.prepare("UPDATE az_users SET display_name = ?, email = ?, role = ?, password_hash = ? WHERE tenant_id = ? AND id = ?").run(
    displayName,
    email,
    role,
    hash,
    tid,
    id
  );

  logActivity({ tenantId: tid, operation: "Update user", resourceName: displayName, principal: auth.user.email });

  return ok({ item: { id, email, displayName, role, lastLogin: existing.last_login, createdAt: existing.created_at } });
}

export async function DELETE(request, { params }) {
  const auth = await guard("identity");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { id } = await params;
  if (id === auth.user.id || id === SELF_USER_ID) return fail("cannot_delete_self", 400);

  const db = getDb();
  const existing = db.prepare("SELECT * FROM az_users WHERE tenant_id = ? AND id = ?").get(tid, id);
  if (!existing) return fail("not_found", 404);
  if (existing.role === "Global Administrator" && adminCount(db, tid) <= 1) return fail("last_admin", 400);

  db.prepare("DELETE FROM az_users WHERE tenant_id = ? AND id = ?").run(tid, id);
  logActivity({ tenantId: tid, operation: "Delete user", resourceName: existing.display_name, principal: auth.user.email });

  return ok({ ok: true });
}
