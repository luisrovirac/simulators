"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import { Badge, Breadcrumbs, DataTable, PageHeader, StatusBadge } from "@/components/Ui";
import { useI18n } from "@/app/providers";
import { useSession } from "@/components/Session";
import { useApi } from "@/lib/client";
import { formatCurrency, formatNumber, timeAgo } from "@/lib/format";
import { getType } from "@/lib/catalog";

const HEALTH_SERVICES = ["vm", "storage", "webapp", "sql", "vnet", "keyvault"];

export default function HomePage() {
  const { t, locale } = useI18n();
  const { user } = useSession();
  const router = useRouter();
  const { data, loading } = useApi("/api/summary");

  const firstName = (user?.displayName || "").split(" ")[0];
  const counts = data?.counts || {};
  const spend = data?.spend || {};

  const columns = [
    {
      key: "name",
      header: t("common.name"),
      render: (row) => {
        const definition = getType(row.type);
        return (
          <div className="cell-main">
            <ServiceIcon name={definition?.icon || "box"} color={definition?.color} size={28} />
            <span className="cell-link">{row.name}</span>
          </div>
        );
      },
    },
    {
      key: "type",
      header: t("common.type"),
      render: (row) => (getType(row.type) ? t(`type.${getType(row.type).key}`) : row.type),
      sortValue: (row) => getType(row.type)?.key || row.type,
    },
    {
      key: "resourceGroupName",
      header: t("common.resourceGroup"),
      render: (row) => (
        <span>
          {row.resourceGroupName}
          <span className="cell-sub">{row.subscriptionName}</span>
        </span>
      ),
    },
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    { key: "updatedAt", header: t("common.updated"), render: (row) => timeAgo(row.updatedAt, locale) },
  ];

  const maxCost = Math.max(1, ...(data?.byType || []).map((entry) => entry.cost));

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home") }]} />
      <div className="page">
        <PageHeader
          title={t("home.greeting", { name: firstName })}
          subtitle={t("home.subtitle")}
          actions={
            <>
              <Link href="/create" className="btn btn-primary">
                <Icon name="plus" size={15} />
                {t("nav.createResource")}
              </Link>
              <Link href="/all-services" className="btn">
                <Icon name="grid" size={15} />
                {t("nav.allServices")}
              </Link>
            </>
          }
        />

        <div className="grid grid-4 mb-16">
          <Link href="/subscriptions" className="stat-card">
            <ServiceIcon name="layers" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("home.subscriptions")}</span>
              <div className="stat-value">{formatNumber(counts.subscriptions ?? 0, locale)}</div>
              <div className="stat-note">{t("common.total")}</div>
            </span>
          </Link>
          <Link href="/resource-groups" className="stat-card">
            <ServiceIcon name="layers3" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("home.resourceGroups")}</span>
              <div className="stat-value">{formatNumber(counts.resourceGroups ?? 0, locale)}</div>
              <div className="stat-note">{t("common.total")}</div>
            </span>
          </Link>
          <Link href="/resources" className="stat-card">
            <ServiceIcon name="box" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("home.resources")}</span>
              <div className="stat-value">{formatNumber(counts.resources ?? 0, locale)}</div>
              <div className="stat-note">{formatNumber(counts.alerts ?? 0, locale)} {t("common.alerts").toLowerCase()}</div>
            </span>
          </Link>
          <Link href="/cost/budgets" className="stat-card">
            <ServiceIcon name="money" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("home.monthlySpend")}</span>
              <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(spend.monthly ?? 0, locale)}</div>
              <div className="stat-note">{t("home.last30")}</div>
            </span>
          </Link>
        </div>

        <div className="welcome-card mb-16">
          <div>
            <h2>{t("home.getStarted")}</h2>
            <p>{t("home.getStartedDesc")}</p>
          </div>
          <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
            <Link href="/interview" className="btn btn-primary">
              <Icon name="sparkle" size={15} />
              {t("nav.interview")}
            </Link>
            <Link href="/create?type=Microsoft.Compute/virtualMachines" className="btn">
              <Icon name="vm" size={15} />
              {t("home.createVm")}
            </Link>
            <Link href="/create?type=Microsoft.Web/sites" className="btn">
              <Icon name="globe" size={15} />
              {t("home.createWebApp")}
            </Link>
          </div>
        </div>

        <div className="grid grid-sidebar mb-16">
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="clock" size={16} />
                {t("home.recentResources")}
              </div>
              <Link href="/resources" className="link-btn">
                {t("home.viewAllResources")}
              </Link>
            </div>
            <DataTable
              columns={columns}
              rows={data?.recentResources || []}
              rowKey={(row) => row.id}
              loading={loading}
              onRowClick={(row) => router.push(`/resources/${row.id}`)}
              empty={
                <div className="empty">
                  <span className="empty-icon">
                    <Icon name="box" size={22} />
                  </span>
                  <div className="empty-title">{t("home.noResources")}</div>
                  <Link href="/create" className="btn btn-primary btn-sm">
                    {t("nav.createResource")}
                  </Link>
                </div>
              }
            />
          </div>

          <div className="stack">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="plusCircle" size={16} />
                  {t("home.quickActions")}
                </div>
              </div>
              <div className="card-body">
                <div className="quick-grid">
                  <Link href="/create?type=Microsoft.Compute/virtualMachines" className="quick-action">
                    <Icon name="vm" size={17} />
                    {t("home.createVm")}
                  </Link>
                  <Link href="/create?type=Microsoft.Web/sites" className="quick-action">
                    <Icon name="globe" size={17} />
                    {t("home.createWebApp")}
                  </Link>
                  <Link href="/create?type=Microsoft.Storage/storageAccounts" className="quick-action">
                    <Icon name="storage" size={17} />
                    {t("home.createStorage")}
                  </Link>
                  <Link href="/resource-groups" className="quick-action">
                    <Icon name="layers3" size={17} />
                    {t("home.createRg")}
                  </Link>
                  <Link href="/subscriptions" className="quick-action">
                    <Icon name="layers" size={17} />
                    {t("home.manageSubs")}
                  </Link>
                  <Link href="/resources" className="quick-action">
                    <Icon name="list" size={17} />
                    {t("home.viewAllResources")}
                  </Link>
                </div>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="checkCircle" size={16} />
                  {t("home.serviceHealth")}
                </div>
                <Badge tone="success" dot>
                  {t("home.healthy")}
                </Badge>
              </div>
              <div className="card-body" style={{ paddingTop: 8, paddingBottom: 8 }}>
                {HEALTH_SERVICES.map((key) => (
                  <div key={key} className="health-row">
                    <span>{t(`type.${key}`)}</span>
                    <span className="text-success" style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12 }}>
                      <Icon name="checkCircle" size={13} />
                      {t("home.healthy")}
                    </span>
                  </div>
                ))}
                <div className="text-small text-secondary" style={{ padding: "8px 0 4px" }}>
                  {t("home.servicesOk")}
                </div>
              </div>
            </div>
          </div>
        </div>

        <div className="grid grid-2 mb-16">
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="money" size={16} />
                {t("home.costByType")}
              </div>
              <span className="card-sub">{t("home.costNote")}</span>
            </div>
            <div className="card-body">
              {data?.byType?.length ? (
                data.byType.slice(0, 6).map((entry) => (
                  <div className="hbar" key={entry.key}>
                    <span className="hbar-label">{t(`type.${entry.key}`)}</span>
                    <span className="hbar-track">
                      <span className="hbar-fill" style={{ width: `${Math.max(3, (entry.cost / maxCost) * 100)}%` }} />
                    </span>
                    <span className="hbar-value">{formatCurrency(entry.cost, locale)}</span>
                  </div>
                ))
              ) : (
                <div className="text-secondary text-small">{t("common.noData")}</div>
              )}
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="activity" size={16} />
                {t("home.notifications")}
              </div>
              <Link href="/activity-log" className="link-btn">
                {t("common.viewAll")}
              </Link>
            </div>
            <div className="card-body" style={{ paddingTop: 10, paddingBottom: 10 }}>
              {data?.recentActivity?.length ? (
                data.recentActivity.map((entry) => (
                  <div key={entry.id} className="activity-line">
                    <span
                      className="activity-dot"
                      style={{
                        background:
                          entry.status === "Failed" ? "var(--danger-solid)" : entry.level === "Warning" ? "#d18f00" : "var(--success-solid)",
                      }}
                    />
                    <span style={{ flex: 1, minWidth: 0 }}>
                      <span className="activity-title">{entry.operation}</span>
                      <span className="activity-sub">
                        {entry.resourceName || "—"} · {timeAgo(entry.ts, locale)}
                      </span>
                    </span>
                  </div>
                ))
              ) : (
                <div className="text-secondary text-small">{t("home.noActivity")}</div>
              )}
            </div>
          </div>
        </div>

        <div className="callout callout-info">
          <span className="callout-icon">
            <Icon name="info" size={16} />
          </span>
          <span>
            <strong>{t("home.tip")}: </strong>
            {t("home.tipText")}
          </span>
        </div>
      </div>
    </>
  );
}
