import { getDb } from "@/lib/db";
import { guard, ok, parseTags } from "@/lib/api";
import { getType, monthlyCost, safeProps } from "@/lib/catalog";

export async function GET() {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const db = getDb();
  const count = (sql) => db.prepare(sql).get(tid).count; // sql siempre filtra por tenant_id = ?

  const resources = db
    .prepare(
      `SELECT r.*, g.name AS group_name, g.subscription_id AS subscription_id, s.name AS subscription_name
       FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE r.tenant_id = ?`
    )
    .all(tid);

  const typeMap = new Map();
  for (const resource of resources) {
    const definition = getType(resource.type);
    const key = definition?.key || "generic";
    const current = typeMap.get(key) || { key, count: 0, cost: 0, color: definition?.color || "#0078d4" };
    current.count += 1;
    current.cost += monthlyCost(resource);
    typeMap.set(key, current);
  }

  const subscriptions = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? ORDER BY lower(name)").all(tid);
  const budgets = db.prepare("SELECT * FROM az_budgets WHERE tenant_id = ?").all(tid);
  const bySubscription = subscriptions.map((subscription) => {
    const groupIds = new Set(
      db.prepare("SELECT id FROM az_resource_groups WHERE tenant_id = ? AND subscription_id = ?").all(tid, subscription.id).map((row) => row.id)
    );
    const subResources = resources.filter((resource) => groupIds.has(resource.resource_group_id));
    const subBudgets = budgets.filter((budget) => budget.subscription_id === subscription.id);
    return {
      id: subscription.id,
      name: subscription.name,
      state: subscription.state,
      resourceCount: subResources.length,
      cost: Math.round(subResources.reduce((sum, resource) => sum + monthlyCost(resource), 0) * 100) / 100,
      budget: subBudgets.reduce((sum, budget) => sum + budget.amount, 0),
      spent: subBudgets.reduce((sum, budget) => sum + budget.spent, 0),
    };
  });

  const recentResources = [...resources]
    .sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))
    .slice(0, 6)
    .map((resource) => ({
      id: resource.id,
      name: resource.name,
      type: resource.type,
      status: resource.status,
      location: resource.location,
      resourceGroupName: resource.group_name,
      subscriptionName: resource.subscription_name,
      updatedAt: resource.updated_at,
      properties: safeProps(resource),
      tags: parseTags(resource.tags),
    }));

  const recentActivity = db
    .prepare(
      `SELECT a.*, s.name AS subscription_name FROM az_activity_log a
       LEFT JOIN az_subscriptions s ON s.tenant_id = a.tenant_id AND s.id = a.subscription_id
       WHERE a.tenant_id = ?
       ORDER BY a.ts DESC LIMIT 5`
    )
    .all(tid)
    .map((entry) => ({
      id: entry.id,
      ts: entry.ts,
      operation: entry.operation,
      status: entry.status,
      level: entry.level,
      resourceName: entry.resource_name,
      resourceId: entry.resource_id,
      principal: entry.principal,
      subscriptionName: entry.subscription_name,
    }));

  const monthlyCostTotal = resources.reduce((sum, resource) => sum + monthlyCost(resource), 0);

  return ok({
    counts: {
      subscriptions: count("SELECT COUNT(*) AS count FROM az_subscriptions WHERE tenant_id = ?"),
      resourceGroups: count("SELECT COUNT(*) AS count FROM az_resource_groups WHERE tenant_id = ?"),
      resources: resources.length,
      users: count("SELECT COUNT(*) AS count FROM az_users WHERE tenant_id = ?"),
      alerts: count("SELECT COUNT(*) AS count FROM az_alerts WHERE tenant_id = ?"),
      enabledAlerts: db.prepare("SELECT COUNT(*) AS count FROM az_alerts WHERE tenant_id = ? AND enabled = 1").get(tid).count,
      budgets: budgets.length,
    },
    spend: {
      monthly: Math.round(monthlyCostTotal * 100) / 100,
      budgetTotal: Math.round(budgets.reduce((sum, budget) => sum + budget.amount, 0) * 100) / 100,
      budgetSpent: Math.round(budgets.reduce((sum, budget) => sum + budget.spent, 0) * 100) / 100,
    },
    byType: [...typeMap.values()]
      .map((entry) => ({ ...entry, cost: Math.round(entry.cost * 100) / 100 }))
      .sort((a, b) => b.cost - a.cost || b.count - a.count),
    bySubscription,
    recentResources,
    recentActivity,
    tenantName: db.prepare("SELECT value FROM az_settings WHERE tenant_id = ? AND key = 'tenant_name'").get(tid)?.value || "Contoso",
  });
}
