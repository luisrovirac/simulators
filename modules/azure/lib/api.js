import { NextResponse } from "next/server";
import { getCurrentUser } from "./auth";
import { getDb, tenantIdOf } from "./db";

export function ok(data) {
  return NextResponse.json(data);
}

export function fail(error, status = 400, details) {
  return NextResponse.json(details ? { error, details } : { error }, { status });
}

export function parseBody(body) {
  return body && typeof body === "object" ? body : {};
}

export function str(value, max = 500) {
  if (value == null) return "";
  return String(value).trim().slice(0, max);
}

export function tagsToJson(tags) {
  if (!tags || typeof tags !== "object") return "{}";
  const clean = {};
  for (const [k, v] of Object.entries(tags)) {
    const key = String(k).trim();
    if (!key) continue;
    clean[key] = String(v ?? "").trim();
  }
  return JSON.stringify(clean);
}

export function parseTags(raw) {
  if (!raw) return {};
  if (typeof raw === "object") return raw;
  try {
    return JSON.parse(raw);
  } catch {
    return {};
  }
}

const AREA_PERMISSIONS = {
  "Global Administrator": ["subscription", "resource", "monitor", "cost", "identity", "settings", "governance"],
  Owner: ["subscription", "resource", "monitor", "cost", "identity", "settings", "governance"],
  Contributor: ["resource", "monitor", "cost"],
  "User Access Administrator": ["identity", "governance"],
  Reader: [],
};

export function canWrite(user, area) {
  if (!user) return false;
  const allowed = AREA_PERMISSIONS[user.role] || [];
  return allowed.includes(area);
}

// Returns { user } when authorized (user.tenantId = tenant of the platform user), or { response } to return immediately.
export async function guard(area = "resource", { write = true } = {}) {
  const user = await getCurrentUser();
  if (!user) return { response: fail("unauthorized", 401) };
  if (write && !canWrite(user, area)) return { response: fail("forbidden", 403) };
  return { user };
}

export function logActivity({
  tenantId,
  operation,
  resourceName = null,
  resourceId = null,
  principal = null,
  subscriptionId = null,
  status = "Succeeded",
  level = "Informational",
}) {
  getDb()
    .prepare(
      `INSERT INTO az_activity_log (tenant_id, id, ts, operation, status, level, resource_name, resource_id, principal, subscription_id)
       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
    )
    .run(
      tenantIdOf(tenantId),
      `log-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      new Date().toISOString(),
      operation,
      status,
      level,
      resourceName,
      resourceId,
      principal,
      subscriptionId
    );
}

export function resourceWithMeta(row) {
  if (!row) return null;
  return {
    ...row,
    properties: parseTags(row.properties),
    tags: parseTags(row.tags),
  };
}

export function newId(prefix) {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}
