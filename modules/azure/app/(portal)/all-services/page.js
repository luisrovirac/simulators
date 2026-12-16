"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import { Breadcrumbs, EmptyState, PageHeader, SearchInput } from "@/components/Ui";
import { useI18n } from "@/app/providers";
import { CATEGORIES, RESOURCE_TYPES } from "@/lib/catalog";

const MANAGEMENT = [
  { id: "interview", href: "/interview", icon: "sparkle", labelKey: "nav.interview" },
  { id: "subscriptions", href: "/subscriptions", icon: "layers", labelKey: "nav.subscriptions" },
  { id: "resource-groups", href: "/resource-groups", icon: "layers3", labelKey: "nav.resourceGroups" },
  { id: "resources", href: "/resources", icon: "box", labelKey: "nav.allResources" },
  { id: "alerts", href: "/monitor/alerts", icon: "alertBell", labelKey: "nav.alerts" },
  { id: "budgets", href: "/cost/budgets", icon: "money", labelKey: "nav.budgets" },
  { id: "activity", href: "/activity-log", icon: "list", labelKey: "nav.activityLog" },
  { id: "policy", href: "/policy", icon: "policy", labelKey: "nav.policy" },
  { id: "advisor", href: "/advisor", icon: "advisor", labelKey: "nav.advisor" },
  { id: "defender", href: "/defender", icon: "shield", labelKey: "nav.defender" },
  { id: "cost-analysis", href: "/cost/analysis", icon: "chart", labelKey: "nav.costAnalysis" },
  { id: "deployments", href: "/deployments", icon: "rocket", labelKey: "nav.deployments" },
  { id: "resource-graph", href: "/resource-graph", icon: "graph", labelKey: "nav.resourceGraph" },
  { id: "users", href: "/users", icon: "users", labelKey: "nav.identity" },
  { id: "settings", href: "/settings", icon: "settings", labelKey: "nav.settings" },
];

export default function AllServicesPage() {
  const { t } = useI18n();
  const searchParams = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("q") || "");
  const [category, setCategory] = useState("all");

  const services = useMemo(() => {
    const q = query.trim().toLowerCase();
    return RESOURCE_TYPES.filter((definition) => {
      if (category !== "all" && definition.category !== category) return false;
      if (!q) return true;
      const label = t(`type.${definition.key}`).toLowerCase();
      const cat = t(`cat.${definition.category}`).toLowerCase();
      return `${label} ${cat} ${definition.type}`.toLowerCase().includes(q);
    });
  }, [query, category, t]);

  const management = useMemo(() => {
    if (category !== "all" && category !== "management") return [];
    const q = query.trim().toLowerCase();
    return MANAGEMENT.filter((item) => !q || t(item.labelKey).toLowerCase().includes(q));
  }, [query, category, t]);

  const filters = [...CATEGORIES.map((item) => ({ id: item.id, label: t(`cat.${item.id}`) })), { id: "management", label: t("cat.management") }];
  const total = services.length + management.length;

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("nav.allServices") }]} />
      <div className="page">
        <PageHeader
          title={t("all.title")}
          subtitle={t("all.subtitle")}
          actions={
            <Link href="/create" className="btn btn-primary">
              <Icon name="plus" size={15} />
              {t("nav.createResource")}
            </Link>
          }
        />

        <div className="card mb-16">
          <div className="toolbar" style={{ borderBottom: "0" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={t("all.searchPlaceholder")} />
            <span className="spacer" />
            <span className="text-small text-secondary">{t("all.count", { count: total })}</span>
          </div>
          <div className="service-cats" style={{ padding: "0 14px 12px" }}>
            <button
              type="button"
              className={`pill-tab ${category === "all" ? "active" : ""}`}
              onClick={() => setCategory("all")}
            >
              {t("common.all")}
            </button>
            {filters.map((filter) => (
              <button
                key={filter.id}
                type="button"
                className={`pill-tab ${category === filter.id ? "active" : ""}`}
                onClick={() => setCategory(filter.id)}
              >
                {filter.label}
              </button>
            ))}
          </div>
        </div>

        {services.length ? (
          <section className="mb-24">
            <h2 className="form-section-title mb-8">{category === "management" ? t("cat.management") : t("all.catalog")}</h2>
            <div className="service-grid">
              {services.map((definition) => (
                <Link key={definition.type} href={`/create?type=${encodeURIComponent(definition.type)}`} className="service-tile">
                  <ServiceIcon name={definition.icon} color={definition.color} size={38} />
                  <span className="st-main">
                    <span className="st-name">{t(`type.${definition.key}`)}</span>
                    <span className="st-sub">{t(`cat.${definition.category}`)}</span>
                  </span>
                  <Icon name="chevronRight" size={14} />
                </Link>
              ))}
            </div>
          </section>
        ) : null}

        {management.length ? (
          <section className="mb-24">
            <h2 className="form-section-title mb-8">{t("all.management")}</h2>
            <div className="service-grid">
              {management.map((item) => (
                <Link key={item.id} href={item.href} className="service-tile">
                  <ServiceIcon name={item.icon} color="#605e5c" size={38} />
                  <span className="st-main">
                    <span className="st-name">{t(item.labelKey)}</span>
                    <span className="st-sub">{t("cat.management")}</span>
                  </span>
                  <Icon name="chevronRight" size={14} />
                </Link>
              ))}
            </div>
          </section>
        ) : null}

        {!total ? (
          <div className="card">
            <EmptyState
              icon="search"
              title={t("all.noResults")}
              desc={t("create.searchHint", { count: RESOURCE_TYPES.length })}
              action={
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setQuery("");
                    setCategory("all");
                  }}
                >
                  {t("common.clear")}
                </button>
              }
            />
          </div>
        ) : null}
      </div>
    </>
  );
}
