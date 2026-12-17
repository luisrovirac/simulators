import crypto from "node:crypto";
import { getDb } from "@/lib/db";
import { fail, guard, logActivity, ok, parseTags, str } from "@/lib/api";
import { safeProps, safeTags } from "@/lib/catalog";
import { validateCollections } from "@/lib/catalog-ext";
import { resourceLookup } from "@/lib/catalog-v3";
import { QUICKSTART_TEMPLATES, expandTemplate, whatIf } from "@/lib/arm";
import { checkLocks, enforcePolicies } from "@/lib/governance";

function shape(row, full = false) {
  const parse = (v, d) => {
    try {
      return JSON.parse(v);
    } catch {
      return d;
    }
  };
  const changes = parse(row.changes, []);
  return {
    id: row.id,
    name: row.name,
    resourceGroupId: row.resource_group_id,
    resourceGroupName: row.resource_group_name,
    subscriptionId: row.subscription_id,
    mode: row.mode,
    status: row.status,
    error: row.error,
    durationMs: row.duration_ms,
    principal: row.principal,
    createdAt: row.created_at,
    outputs: parse(row.outputs, {}),
    changes,
    resourceCount: changes.filter((c) => c.changeType === "Create" || c.changeType === "Modify").length,
    ...(full ? { template: parse(row.template, {}), parameters: parse(row.parameters, {}) } : {}),
  };
}

export async function GET(request) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const { searchParams } = new URL(request.url);
  const rg = searchParams.get("resourceGroupId");
  const rows = rg
    ? db.prepare("SELECT * FROM az_deployments WHERE tenant_id = ? AND resource_group_id = ? ORDER BY created_at DESC").all(tid, rg)
    : db.prepare("SELECT * FROM az_deployments WHERE tenant_id = ? ORDER BY created_at DESC LIMIT 200").all(tid);
  return ok({ items: rows.map((row) => shape(row)), templates: QUICKSTART_TEMPLATES });
}

function errorPayload(code, message) {
  return { code, message: typeof message === "string" ? { es: message, en: message } : message };
}

export async function POST(request) {
  const auth = await guard("resource");
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const started = Date.now();
  const body = await request.json().catch(() => ({}));
  const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND id = ?").get(tid, str(body.resourceGroupId, 100));
  if (!rg) return fail("not_found", 404);
  const mode = body.mode === "Complete" ? "Complete" : "Incremental";
  const name = str(body.name, 64) || `deployment-${Date.now().toString(36)}`;
  if (!/^[a-zA-Z0-9._()-]{1,64}$/.test(name)) return fail("name_invalid", 400);

  let template = body.template;
  if (typeof template === "string") {
    try {
      template = JSON.parse(template);
    } catch (err) {
      return fail("validation", 400, { message: { es: `JSON no válido: ${err.message}`, en: `Invalid JSON: ${err.message}` } });
    }
  }

  let expanded;
  try {
    expanded = expandTemplate(template, { rg, parameters: body.parameters || {}, deploymentName: name });
  } catch (err) {
    return fail("validation", 400, { message: { es: err.message, en: err.message } });
  }

  const existing = db
    .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND resource_group_id = ?").all(tid, rg.id)
    .map((row) => ({ id: row.id, name: row.name, type: row.type, location: row.location, properties: safeProps(row), tags: parseTags(row.tags) }));
  const changes = whatIf(existing, expanded.resources, mode);

  // Validación previa (preflight): bloqueos, directivas y reglas de servicio.
  const target = { subscriptionId: rg.subscription_id, resourceGroupId: rg.id };
  const problems = [];
  const writes = changes.filter((c) => c.changeType === "Create" || c.changeType === "Modify");
  if (writes.length) {
    const locked = checkLocks(db, tid, target, "write");
    if (locked) problems.push(errorPayload("ScopeLocked", (await locked.json()).details.message));
  }
  for (const change of changes) {
    if (change.changeType === "Error") problems.push(errorPayload("InvalidResourceLocation", change.message));
    if (change.changeType === "Delete") {
      const locked = checkLocks(db, tid, { ...target, resourceId: change.resourceId }, "delete");
      if (locked) problems.push(errorPayload("ScopeLocked", (await locked.json()).details.message));
    }
  }
  const planned = [];
  const vnets = db
    .prepare("SELECT id, name, properties FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.Network/virtualNetworks'").all(tid)
    .map((row) => ({ id: row.id, name: row.name, addressSpace: safeProps(row).addressSpace }));
  const lookup = resourceLookup(db, tid);
  for (const res of expanded.resources) {
    const match = existing.find((e) => e.type === res.type && e.name.toLowerCase() === res.name.toLowerCase());
    if (!match) {
      const dup = db.prepare("SELECT id FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? AND lower(name) = lower(?) AND type = ?").get(tid, rg.id, res.name, res.type);
      if (dup) problems.push(errorPayload("Conflict", `Resource ${res.name} already exists.`));
    }
    const props = match ? { ...match.properties, ...res.properties } : res.properties;
    const invalid = validateCollections(res.definition, props, { vnets, selfId: match?.id, previous: match?.properties, location: res.location, lookup });
    if (invalid) problems.push(errorPayload("InvalidRequestContent", invalid.message));
    const policy = enforcePolicies(db, tid, match ? { ...target, resourceId: match.id } : target, {
      type: res.type,
      name: res.name,
      location: res.location,
      sku: res.sku,
      properties: props,
      tags: { ...(match?.tags || {}), ...res.tags },
      rgTags: safeTags(rg),
    });
    if (policy.response) problems.push(errorPayload("RequestDisallowedByPolicy", (await policy.response.json()).details.message));
    planned.push({ res, match, properties: policy.resource.properties, tags: policy.resource.tags });
  }

  if (body.whatIf) {
    return ok({ whatIf: true, changes, problems, outputs: expanded.outputs, unsupported: expanded.unsupported, parameters: expanded.parameters });
  }

  const id = `dep-${crypto.randomUUID()}`;
  const now = new Date().toISOString();
  const insertDeployment = (status, error) =>
    db
      .prepare(
        `INSERT INTO az_deployments (tenant_id, id, name, resource_group_id, resource_group_name, subscription_id, mode, status, template, parameters, outputs, changes, error, duration_ms, principal, created_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
      )
      .run(
        tid,
        id,
        name,
        rg.id,
        rg.name,
        rg.subscription_id,
        mode,
        status,
        JSON.stringify(template),
        JSON.stringify(expanded.parameters),
        JSON.stringify(status === "Succeeded" ? expanded.outputs : {}),
        JSON.stringify(changes),
        error,
        Date.now() - started + 1500 + expanded.resources.length * 2300,
        auth.user.email,
        now
      );

  if (problems.length) {
    insertDeployment("Failed", JSON.stringify(problems));
    logActivity({ tenantId: tid, operation: "Create deployment", resourceName: name, principal: auth.user.email, subscriptionId: rg.subscription_id, status: "Failed", level: "Error" });
    return fail("deployment_failed", 400, {
      deploymentId: id,
      problems,
      message: {
        es: `DeploymentFailed: ${problems.length} error(es). ${problems[0].message.es}`,
        en: `DeploymentFailed: ${problems.length} error(s). ${problems[0].message.en}`,
      },
    });
  }

  db.transaction(() => {
    for (const { res, match, properties, tags } of planned) {
      if (match) {
        db.prepare("UPDATE az_resources SET properties = ?, tags = ?, sku = ?, updated_at = ? WHERE tenant_id = ? AND id = ?").run(
          JSON.stringify(properties),
          JSON.stringify(tags),
          res.sku,
          now,
          tid,
          match.id
        );
      } else {
        const status = ["vm", "vmss", "webapp", "functionapp", "aks", "containerapp"].includes(res.definition.key) ? "Running" : "Active";
        db.prepare(
          `INSERT INTO az_resources (tenant_id, id, name, type, resource_group_id, location, sku, properties, tags, status, created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
        ).run(tid, `res-${crypto.randomUUID()}`, res.name, res.type, rg.id, res.location, res.sku, JSON.stringify(properties), JSON.stringify(tags), status, now, now);
      }
    }
    for (const change of changes.filter((c) => c.changeType === "Delete")) {
      db.prepare("DELETE FROM az_resources WHERE tenant_id = ? AND id = ?").run(tid, change.resourceId);
    }
    insertDeployment("Succeeded", null);
  })();

  logActivity({ tenantId: tid, operation: "Create deployment", resourceName: name, principal: auth.user.email, subscriptionId: rg.subscription_id });
  return ok({ item: shape(db.prepare("SELECT * FROM az_deployments WHERE tenant_id = ? AND id = ?").get(tid, id)) });
}
