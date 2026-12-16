"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Breadcrumbs,
  ConfirmDialog,
  DataTable,
  EmptyState,
  PageHeader,
  SearchInput,
  StatusBadge,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatNumber, timeAgo } from "@/lib/format";
import { RESOURCE_TYPES, getType } from "@/lib/catalog";

export default function ResourcesPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");

  const { data, loading, reload } = useApi("/api/resources");
  const { data: subsData } = useApi("/api/subscriptions");
  const { data: groupsData } = useApi("/api/resource-groups");

  const [query, setQuery] = useState(searchParams.get("q") || "");
  const [subscriptionId, setSubscriptionId] = useState(searchParams.get("subscriptionId") || "");
  const [resourceGroupId, setResourceGroupId] = useState(searchParams.get("resourceGroupId") || "");
  const [type, setType] = useState(searchParams.get("type") || "");
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);

  const subscriptions = subsData?.items || [];
  const groups = groupsData?.items || [];

  const items = useMemo(() => {
    const rows = data?.items || [];
    const q = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (subscriptionId && row.subscriptionId !== subscriptionId) return false;
      if (resourceGroupId && row.resourceGroupId !== resourceGroupId) return false;
      if (type && row.type !== type) return false;
      if (q && !`${row.name} ${row.type} ${row.resourceGroupName} ${row.subscriptionName}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data, query, subscriptionId, resourceGroupId, type]);

  const totalCost = useMemo(
    () => items.reduce((sum, row) => sum + Number(row.monthlyCost || 0), 0),
    [items]
  );

  const filteredGroups = subscriptionId
    ? groups.filter((group) => group.subscriptionId === subscriptionId)
    : groups;

  const confirmDelete = async () => {
    if (!deleting) return;
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/resources/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("res.deleteSuccess"), tone: "success" });
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteLoading(false);
    }
  };

  const createHref = resourceGroupId
    ? `/create?resourceGroupId=${resourceGroupId}`
    : "/create";

  const columns = [
    {
      key: "name",
      header: t("common.name"),
      render: (row) => {
        const definition = getType(row.type);
        return (
          <div className="cell-main">
            <ServiceIcon name={definition?.icon || "box"} color={definition?.color} size={28} />
            <span style={{ minWidth: 0 }}>
              <Link href={`/resources/${row.id}`} className="cell-link">
                {row.name}
              </Link>
              <span className="cell-sub">{row.resourceGroupName}</span>
            </span>
          </div>
        );
      },
    },
    {
      key: "type",
      header: t("common.type"),
      render: (row) => {
        const definition = getType(row.type);
        return (
          <span>
            {definition ? t(`type.${definition.key}`) : row.type}
            <span className="cell-sub">{row.type}</span>
          </span>
        );
      },
      sortValue: (row) => getType(row.type)?.key || row.type,
    },
    {
      key: "subscriptionName",
      header: t("common.subscription"),
      render: (row) => (
        <span>
          {row.subscriptionName}
          <span className="cell-sub">{row.location}</span>
        </span>
      ),
    },
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    {
      key: "tags",
      header: t("common.tags"),
      sortable: false,
      render: (row) => {
        const entries = Object.entries(row.tags || {});
        if (!entries.length) return <span className="text-secondary text-small">{t("rg.noTags")}</span>;
        return (
          <span className="tag-chips">
            {entries.slice(0, 2).map(([key, value]) => (
              <span className="tag-chip" key={key}>
                <b>{key}</b>
                {value}
              </span>
            ))}
            {entries.length > 2 ? <span className="tag-chip">+{entries.length - 2}</span> : null}
          </span>
        );
      },
    },
    {
      key: "monthlyCost",
      header: t("res.cost"),
      align: "right",
      render: (row) => formatCurrency(row.monthlyCost, locale),
    },
    { key: "updatedAt", header: t("common.updated"), render: (row) => timeAgo(row.updatedAt, locale) },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 120,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }} onClick={(event) => event.stopPropagation()}>
          <Link href={`/resources/${row.id}`} className="btn btn-sm" title={t("common.open")}>
            <Icon name="eye" size={13} />
          </Link>
          {canWrite ? (
            <button
              type="button"
              className="btn btn-sm btn-outline-danger"
              title={t("common.delete")}
              onClick={() => setDeleting(row)}
            >
              <Icon name="trash" size={13} />
            </button>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("res.title") }]} />
      <div className="page">
        <PageHeader
          title={t("res.title")}
          subtitle={t("res.subtitle")}
          actions={
            canWrite ? (
              <Link href={createHref} className="btn btn-primary">
                <Icon name="plus" size={15} />
                {t("res.create")}
              </Link>
            ) : null
          }
        />

        <div className="grid grid-3 mb-16">
          <div className="stat-card">
            <ServiceIcon name="box" color="#0078d4" size={36} />
            <span>
              <span className="stat-label">{t("home.resources")}</span>
              <div className="stat-value">{formatNumber(items.length, locale)}</div>
              <div className="stat-note">{t("res.count", { count: items.length })}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="layers3" color="#0078d4" size={36} />
            <span>
              <span className="stat-label">{t("home.resourceGroups")}</span>
              <div className="stat-value">
                {formatNumber(new Set(items.map((row) => row.resourceGroupId)).size, locale)}
              </div>
              <div className="stat-note">{t("rg.title")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="money" color="#107c10" size={36} />
            <span>
              <span className="stat-label">{t("home.monthlySpend")}</span>
              <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totalCost, locale)}</div>
              <div className="stat-note">{t("home.costNote")}</div>
            </span>
          </div>
        </div>

        <div className="card">
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} placeholder={t("res.searchPlaceholder")} />
            <select
              className="select"
              value={subscriptionId}
              onChange={(event) => {
                setSubscriptionId(event.target.value);
                setResourceGroupId("");
              }}
            >
              <option value="">{t("res.subscriptionFilter")}</option>
              {subscriptions.map((sub) => (
                <option key={sub.id} value={sub.id}>
                  {sub.name}
                </option>
              ))}
            </select>
            <select className="select" value={resourceGroupId} onChange={(event) => setResourceGroupId(event.target.value)}>
              <option value="">{t("res.rgFilter")}</option>
              {filteredGroups.map((group) => (
                <option key={group.id} value={group.id}>
                  {group.name}
                </option>
              ))}
            </select>
            <select className="select" value={type} onChange={(event) => setType(event.target.value)}>
              <option value="">{t("res.typeFilter")}</option>
              {RESOURCE_TYPES.map((definition) => (
                <option key={definition.type} value={definition.type}>
                  {t(`type.${definition.key}`)}
                </option>
              ))}
            </select>
            <span className="spacer" />
            <span className="text-small text-secondary">{t("res.count", { count: items.length })}</span>
            <button type="button" className="btn btn-sm" onClick={reload}>
              <Icon name="refresh" size={13} />
              {t("common.refresh")}
            </button>
          </div>
          <DataTable
            columns={columns}
            rows={items}
            rowKey={(row) => row.id}
            loading={loading}
            onRowClick={(row) => router.push(`/resources/${row.id}`)}
            empty={
              <EmptyState
                icon="box"
                title={t("res.empty")}
                action={
                  canWrite ? (
                    <Link href={createHref} className="btn btn-primary btn-sm">
                      {t("res.create")}
                    </Link>
                  ) : null
                }
              />
            }
          />
        </div>
      </div>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("res.deleteTitle")}
        message={deleting ? t("res.deleteDesc", { name: deleting.name }) : ""}
        confirmLabel={t("common.delete")}
        typeToConfirm={deleting?.name}
        loading={deleteLoading}
      />
    </>
  );
}
