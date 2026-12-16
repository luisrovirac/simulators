import { headers } from "next/headers";
import { ensureTenant, getDb, identityEmail } from "./db";
import { tiendaEmail } from "./seed-tienda";

// La autenticación la hace el servidor de la plataforma (server.mjs): para cada
// petición bajo /azure inyecta cabeceras de confianza (y elimina las que envíe
// el cliente). Esta app nunca valida contraseñas ni cookies propias.
const HEADER_USER_ID = "x-sim-user-id";
const HEADER_USERNAME = "x-sim-username";
const HEADER_DISPLAY_NAME = "x-sim-display-name";
// Mundo: "tienda" en el área "Azure desplegado" (el tenant es entonces el del usuario sombra, ver core/worlds.mjs).
const HEADER_WORLD = "x-sim-world";

// Identidad Azure del usuario de la plataforma dentro de su tenant.
export const SELF_USER_ID = "usr-me";

// x-sim-display-name llega codificado con encodeURIComponent (nombres no ASCII).
function decodeHeader(value, fallback = "") {
  if (!value) return fallback;
  try {
    return decodeURIComponent(String(value)).trim();
  } catch {
    return fallback;
  }
}

export function publicUser(row, tenantId) {
  if (!row) return null;
  return {
    id: row.id,
    email: row.email,
    displayName: row.display_name,
    role: row.role,
    lastLogin: row.last_login,
    createdAt: row.created_at,
    tenantId,
  };
}

export function findUserById(tenantId, id) {
  return getDb().prepare("SELECT * FROM az_users WHERE tenant_id = ? AND id = ?").get(tenantId, id) || null;
}

// Devuelve la identidad Azure (usr-me) del usuario de la plataforma, sembrando
// su tenant la primera vez. null si faltan las cabeceras de confianza.
export async function getCurrentUser() {
  const h = await headers();
  const tenantId = Number(h.get(HEADER_USER_ID));
  if (!Number.isInteger(tenantId) || tenantId <= 0) return null;
  const username = String(h.get(HEADER_USERNAME) || "").trim() || `user${tenantId}`;
  const displayName = (decodeHeader(h.get(HEADER_DISPLAY_NAME), username) || username).slice(0, 80);

  const variant = h.get(HEADER_WORLD) === "tienda" ? "tienda" : "contoso";
  const db = getDb();
  ensureTenant(db, tenantId, { username, displayName, variant });

  let row = findUserById(tenantId, SELF_USER_ID);
  if (!row) {
    // La identidad propia no debería desaparecer (no se puede borrar), pero si
    // ocurre se recrea para que el usuario no quede fuera de su tenant.
    const now = new Date().toISOString();
    const insertSelf = db.prepare(
      `INSERT OR IGNORE INTO az_users (tenant_id, id, email, display_name, password_hash, role, last_login, created_at)
       VALUES (?, ?, ?, ?, '!', 'Global Administrator', ?, ?)`
    );
    insertSelf.run(tenantId, SELF_USER_ID, variant === "tienda" ? tiendaEmail(username) : identityEmail(username), displayName, now, now);
    insertSelf.run(tenantId, SELF_USER_ID, `me-${tenantId}@contoso.onmicrosoft.com`, displayName, now, now);
    row = findUserById(tenantId, SELF_USER_ID);
    if (!row) return null;
  }
  if (row.display_name !== displayName) {
    db.prepare("UPDATE az_users SET display_name = ? WHERE tenant_id = ? AND id = ?").run(displayName, tenantId, SELF_USER_ID);
    row = { ...row, display_name: displayName };
  }
  return { ...publicUser(row, tenantId), username };
}
