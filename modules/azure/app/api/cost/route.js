import { getDb } from "@/lib/db";
import { guard, ok } from "@/lib/api";
import { getType, monthlyCost } from "@/lib/catalog";
import { loadResourcesForEvaluation } from "@/lib/governance";

// Variación diaria determinista (días laborables algo más caros) para que el gráfico sea estable.
function dailyFactor(day, weekday) {
  const wave = Math.sin(day * 1.7) * 0.06;
  const weekend = weekday === 0 || weekday === 6 ? -0.12 : 0.04;
  return 1 + wave + weekend;
}

function group(rows, keyFn, labelFn = keyFn) {
  const map = new Map();
  for (const row of rows) {
    const key = keyFn(row) || "—";
    const entry = map.get(key) || { key, label: labelFn(row) || "—", cost: 0, count: 0 };
    entry.cost += row.cost;
    entry.count += 1;
    map.set(key, entry);
  }
  return [...map.values()]
    .map((e) => ({ ...e, cost: Math.round(e.cost * 100) / 100 }))
    .sort((a, b) => b.cost - a.cost);
}

export async function GET(request) {
  const auth = await guard("cost", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;
  const db = getDb();
  const { searchParams } = new URL(request.url);
  const subscriptionId = searchParams.get("subscriptionId");
  const resourceGroupId = searchParams.get("resourceGroupId");

  const rows = loadResourcesForEvaluation(db, tid)
    .filter((r) => (!subscriptionId || r.subscriptionId === subscriptionId) && (!resourceGroupId || r.resourceGroupId === resourceGroupId))
    .map((r) => {
      // Las VM desasignadas solo pagan disco (~15 %).
      const base = monthlyCost(r);
      const cost = r.typeKey === "vm" && r.status === "Stopped" ? base * 0.15 : base;
      return { ...r, cost };
    });

  const monthly = rows.reduce((s, r) => s + r.cost, 0);
  const now = new Date();
  const year = now.getUTCFullYear();
  const month = now.getUTCMonth();
  const daysInMonth = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const today = now.getUTCDate();
  const perDay = monthly / daysInMonth;

  const daily = [];
  let accumulated = 0;
  for (let day = 1; day <= daysInMonth; day += 1) {
    const weekday = new Date(Date.UTC(year, month, day)).getUTCDay();
    const cost = perDay * dailyFactor(day, weekday);
    const actual = day <= today;
    if (actual) accumulated += cost;
    daily.push({
      date: new Date(Date.UTC(year, month, day)).toISOString().slice(0, 10),
      day,
      cost: Math.round(cost * 100) / 100,
      actual,
    });
  }
  let running = 0;
  for (const point of daily) {
    running += point.cost;
    point.accumulated = Math.round(running * 100) / 100;
  }
  const forecast = daily[daily.length - 1]?.accumulated || 0;

  const budgets = db
    .prepare(
      "SELECT b.*, s.name AS subscription_name FROM az_budgets b JOIN az_subscriptions s ON s.tenant_id = b.tenant_id AND s.id = b.subscription_id WHERE b.tenant_id = ?"
    )
    .all(tid)
    .filter((b) => !subscriptionId || b.subscription_id === subscriptionId)
    .map((b) => ({ id: b.id, name: b.name, amount: b.amount, subscriptionName: b.subscription_name }));
  const budgetTotal = budgets.reduce((s, b) => s + Number(b.amount || 0), 0);

  return ok({
    currency: "USD",
    period: { year, month: month + 1, daysInMonth, today },
    totals: {
      monthToDate: Math.round(accumulated * 100) / 100,
      forecast: Math.round(forecast * 100) / 100,
      monthlyRunRate: Math.round(monthly * 100) / 100,
      lastMonth: Math.round(monthly * 0.94 * 100) / 100,
      budget: budgetTotal,
    },
    daily,
    budgets,
    byService: group(rows, (r) => r.typeKey, (r) => r.typeKey),
    byResourceGroup: group(rows, (r) => r.resourceGroupId, (r) => r.resourceGroupName),
    byLocation: group(rows, (r) => r.location),
    bySubscription: group(rows, (r) => r.subscriptionId, (r) => r.subscriptionName),
    byEnv: group(rows, (r) => r.tags.env || "untagged"),
    topResources: rows
      .slice()
      .sort((a, b) => b.cost - a.cost)
      .slice(0, 10)
      .map((r) => ({
        id: r.id,
        name: r.name,
        type: r.type,
        typeKey: getType(r.type)?.key || "generic",
        resourceGroupName: r.resourceGroupName,
        status: r.status,
        cost: Math.round(r.cost * 100) / 100,
      })),
  });
}
