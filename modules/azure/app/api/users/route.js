import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, str } from "@/lib/api";
import { hashPassword } from "@/lib/password";
import { ROLE_DEFINITIONS } from "@/lib/catalog";

const VALID_ROLES = ROLE_DEFINITIONS.map((role) => role.id);

export async function GET() {
  const auth = await guard("identity", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const users = db
    .prepare(
      `SELECT u.*, (SELECT COUNT(*) FROM az_role_assignments ra WHERE ra.tenant_id = u.tenant_id AND ra.principal_id = u.id) AS assignment_count
       FROM az_users u WHERE u.tenant_id = ? ORDER BY lower(u.display_name)`
    )
    .all(tid);

  return ok({
    items: users.map((user) => ({
      id: user.id,
      email: user.email,
      displayName: user.display_name,
      role: user.role,
      lastLogin: user.last_login,
      createdAt: user.created_at,
      assignmentCount: user.assignment_count,
      isSelf: user.id === auth.user.id,
    })),
  });
}

export async function POST(request) {
  const auth = await guard("identity");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const body = await request.json().catch(() => ({}));
  const displayName = str(body.displayName, 80);
  const email = str(body.email, 160).toLowerCase();
  const password = String(body.password || "");
  const role = str(body.role, 60);

  if (displayName.length < 2) return fail("validation", 400);
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return fail("validation", 400);
  if (password.length < 8) return fail("validation", 400);
  if (!VALID_ROLES.includes(role)) return fail("validation", 400);

  const db = getDb();
  const exists = db.prepare("SELECT id FROM az_users WHERE tenant_id = ? AND lower(email) = ?").get(tid, email);
  if (exists) return fail("duplicate", 409);

  const id = `usr-${crypto.randomUUID()}`;
  const now = new Date().toISOString();
  db.prepare(
    "INSERT INTO az_users (tenant_id, id, email, display_name, password_hash, role, last_login, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  ).run(tid, id, email, displayName, hashPassword(password), role, null, now);

  logActivity({ tenantId: tid, operation: "Create user", resourceName: displayName, principal: auth.user.email });

  return ok({ item: { id, email, displayName, role, lastLogin: null, createdAt: now, assignmentCount: 0 } });
}
