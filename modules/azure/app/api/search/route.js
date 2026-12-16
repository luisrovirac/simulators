import { getDb } from "@/lib/db";
import { guard, ok } from "@/lib/api";
import { RESOURCE_TYPES, getType } from "@/lib/catalog";
import { translate } from "@/lib/i18n";

const PAGES = [
  { id: "page-home", key: "nav.home", href: "/", icon: "home", color: "#0078d4" },
  { id: "page-interview", key: "nav.interview", href: "/interview", icon: "sparkle", color: "#5c2d91" },
  { id: "page-services", key: "nav.allServices", href: "/all-services", icon: "grid", color: "#0078d4" },
  { id: "page-subs", key: "nav.subscriptions", href: "/subscriptions", icon: "layers", color: "#0078d4" },
  { id: "page-groups", key: "nav.resourceGroups", href: "/resource-groups", icon: "layers3", color: "#0078d4" },
  { id: "page-resources", key: "nav.allResources", href: "/resources", icon: "box", color: "#0078d4" },
  { id: "page-alerts", key: "nav.alerts", href: "/monitor/alerts", icon: "alertBell", color: "#d13438" },
  { id: "page-budgets", key: "nav.budgets", href: "/cost/budgets", icon: "money", color: "#107c10" },
  { id: "page-activity", key: "nav.activityLog", href: "/activity-log", icon: "list", color: "#605e5c" },
  { id: "page-users", key: "nav.identity", href: "/users", icon: "users", color: "#0078d4" },
  { id: "page-settings", key: "nav.settings", href: "/settings", icon: "settings", color: "#605e5c" },
];

export async function GET(request) {
  const auth = await guard("resource", { write: false });
  if (auth.response) return auth.response;
  const tid = auth.user.tenantId;

  const { searchParams } = new URL(request.url);
  const q = (searchParams.get("q") || "").trim().toLowerCase();
  const locale = request.cookies.get("locale")?.value === "en" ? "en" : "es";
  if (q.length < 2) return ok({ resources: [], groups: [], subscriptions: [], services: [], users: [] });

  const db = getDb();

  const resources = db
    .prepare(
      `SELECT r.id, r.name, r.type, r.location, g.name AS group_name, s.name AS subscription_name
       FROM az_resources r
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE r.tenant_id = ?`
    )
    .all(tid)
    .filter((row) => row.name.toLowerCase().includes(q) || row.type.toLowerCase().includes(q))
    .slice(0, 5)
    .map((row) => {
      const definition = getType(row.type);
      return {
        id: row.id,
        label: row.name,
        sub: `${definition ? translate(locale, `type.${definition.key}`) : row.type} · ${row.group_name}`,
        href: `/resources/${row.id}`,
        icon: definition?.icon || "box",
        color: definition?.color || "#0078d4",
      };
    });

  const groups = db
    .prepare(
      `SELECT g.id, g.name, g.location, s.name AS subscription_name FROM az_resource_groups g
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE g.tenant_id = ?`
    )
    .all(tid)
    .filter((row) => row.name.toLowerCase().includes(q))
    .slice(0, 5)
    .map((row) => ({
      id: row.id,
      label: row.name,
      sub: `${row.subscription_name} · ${row.location}`,
      href: `/resource-groups/${row.id}`,
      icon: "layers3",
      color: "#0078d4",
    }));

  const subscriptions = db
    .prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ?").all(tid)
    .filter((row) => row.name.toLowerCase().includes(q) || row.id.toLowerCase().includes(q))
    .slice(0, 4)
    .map((row) => ({
      id: row.id,
      label: row.name,
      sub: row.id,
      href: `/subscriptions/${row.id}`,
      icon: "layers",
      color: "#0078d4",
    }));

  const users = db
    .prepare("SELECT id, display_name, email FROM az_users WHERE tenant_id = ?").all(tid)
    .filter((row) => row.display_name.toLowerCase().includes(q) || row.email.toLowerCase().includes(q))
    .slice(0, 4)
    .map((row) => ({
      id: row.id,
      label: row.display_name,
      sub: row.email,
      href: "/users",
      icon: "users",
      color: "#0078d4",
    }));

  const services = [
    ...RESOURCE_TYPES.map((definition) => ({
      id: definition.type,
      label: translate(locale, `type.${definition.key}`),
      sub: translate(locale, `cat.${definition.category}`),
      href: `/create?type=${encodeURIComponent(definition.type)}`,
      icon: definition.icon,
      color: definition.color,
      keywords: `${definition.type} ${definition.category}`,
    })),
    ...PAGES.map((page) => ({
      id: page.id,
      label: translate(locale, page.key),
      sub: translate(locale, "nav.allServices"),
      href: page.href,
      icon: page.icon,
      color: page.color,
      keywords: page.key,
    })),
  ]
    .filter((service) => `${service.label} ${service.keywords}`.toLowerCase().includes(q))
    .slice(0, 6)
    .map(({ keywords, ...service }) => service);

  return ok({ resources, groups, subscriptions, services, users });
}
