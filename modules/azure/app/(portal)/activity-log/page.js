"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Badge,
  Breadcrumbs,
  ConfirmDialog,
  DataTable,
  EmptyState,
  InfoGrid,
  Modal,
  PageHeader,
  SearchInput,
  StatusBadge,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, downloadFile, errorText, useApi } from "@/lib/client";
import { fileToCsv, formatDateTime, formatNumber } from "@/lib/format";

const STATUSES = ["Succeeded", "Failed"];
const LEVELS = ["Informational", "Warning", "Error"];
const RANGES = [
  { value: "0", label: "act.allTime" },
  { value: "1", label: "act.lastHour" },
  { value: "24", label: "act.last24h" },
  { value: "168", label: "act.last7d" },
];

const LEVEL_TONES = { Informational: "info", Warning: "warning", Error: "danger" };

export default function ActivityLogPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const searchParams = useSearchParams();
  const { user } = useSession();
  const canClear = canWriteArea(user, "settings");

  const [query, setQuery] = useState(searchParams.get("q") || "");
  const [status, setStatus] = useState("");
  const [level, setLevel] = useState("");
  const [hours, setHours] = useState("0");
  const [details, setDetails] = useState(null);
  const [clearOpen, setClearOpen] = useState(false);
  const [clearLoading, setClearLoading] = useState(false);

  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  if (status) params.set("status", status);
  if (level) params.set("level", level);
  if (hours !== "0") params.set("hours", hours);
  const url = `/api/activity?${params.toString()}`;

  const { data, loading, reload } = useApi(url);
  const items = data?.items || [];

  const stats = useMemo(
    () => ({
      total: data?.total ?? 0,
      succeeded: items.filter((row) => row.status === "Succeeded").length,
      failed: items.filter((row) => row.status === "Failed").length,
      warnings: items.filter((row) => row.level === "Warning").length,
    }),
    [data, items]
  );

  const exportCsv = () => {
    const rows = [
      [t("act.time"), t("act.operation"), t("act.resource"), t("act.principal"), t("act.level"), t("common.status")],
      ...items.map((row) => [
        formatDateTime(row.ts, locale),
        row.operation,
        row.resourceName || "",
        row.principal || "",
        row.level,
        row.status,
      ]),
    ];
    downloadFile("activity-log.csv", fileToCsv(rows), "text/csv;charset=utf-8");
    toast.push({ title: t("act.export"), tone: "success" });
  };

  const clearLog = async () => {
    setClearLoading(true);
    try {
      await apiFetch("/api/activity", { method: "DELETE" });
      toast.push({ title: t("act.cleared"), tone: "success" });
      setClearOpen(false);
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setClearLoading(false);
    }
  };

  const columns = [
    {
      key: "ts",
      header: t("act.time"),
      width: 170,
      render: (row) => formatDateTime(row.ts, locale),
      sortValue: (row) => row.ts,
    },
    {
      key: "operation",
      header: t("act.operation"),
      render: (row) => (
        <span>
          <span className="cell-link">{row.operation}</span>
          <span className="cell-sub mono">{row.id}</span>
        </span>
      ),
    },
    {
      key: "resourceName",
      header: t("act.resource"),
      render: (row) =>
        row.resourceId ? (
          <Link href={`/resources/${row.resourceId}`} className="cell-link">
            {row.resourceName || row.resourceId}
          </Link>
        ) : (
          row.resourceName || "—"
        ),
    },
    {
      key: "principal",
      header: t("act.principal"),
      render: (row) => <span className="mono">{row.principal || "—"}</span>,
    },
    {
      key: "level",
      header: t("act.level"),
      render: (row) => (
        <Badge tone={LEVEL_TONES[row.level] || "neutral"} dot>
          {t(
            row.level === "Warning"
              ? "common.warning"
              : row.level === "Error"
                ? "common.error"
                : "common.informational"
          )}
        </Badge>
      ),
    },
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 90,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }} onClick={(event) => event.stopPropagation()}>
          <button type="button" className="btn btn-sm" title={t("common.details")} onClick={() => setDetails(row)}>
            <Icon name="eye" size={13} />
          </button>
        </div>
      ),
    },
  ];

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("act.title") }]} />
      <div className="page">
        <PageHeader
          title={t("act.title")}
          subtitle={t("act.subtitle")}
          actions={
            <>
              <button type="button" className="btn" onClick={exportCsv} disabled={!items.length}>
                <Icon name="download" size={15} />
                {t("act.export")}
              </button>
              {canClear ? (
                <button type="button" className="btn btn-outline-danger" onClick={() => setClearOpen(true)}>
                  <Icon name="trash" size={15} />
                  {t("act.clear")}
                </button>
              ) : null}
            </>
          }
        />

        <div className="grid grid-4 mb-16">
          <div className="stat-card">
            <ServiceIcon name="list" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("act.title")}</span>
              <div className="stat-value">{formatNumber(stats.total, locale)}</div>
              <div className="stat-note">{t("act.entries", { count: stats.total })}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="checkCircle" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("common.succeeded")}</span>
              <div className="stat-value">{formatNumber(stats.succeeded, locale)}</div>
              <div className="stat-note">{t("common.status")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="error" color="#d13438" size={38} />
            <span>
              <span className="stat-label">{t("common.failed")}</span>
              <div className="stat-value">{formatNumber(stats.failed, locale)}</div>
              <div className="stat-note">{t("common.status")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="warning" color="#d18f00" size={38} />
            <span>
              <span className="stat-label">{t("common.warning")}</span>
              <div className="stat-value">{formatNumber(stats.warnings, locale)}</div>
              <div className="stat-note">{t("act.level")}</div>
            </span>
          </div>
        </div>

        <div className="card">
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} placeholder={t("act.searchPlaceholder")} />
            <select className="select" value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">{t("act.allStatuses")}</option>
              {STATUSES.map((value) => (
                <option key={value} value={value}>
                  {t(`status.${value}`)}
                </option>
              ))}
            </select>
            <select className="select" value={level} onChange={(event) => setLevel(event.target.value)}>
              <option value="">{t("act.allLevels")}</option>
              {LEVELS.map((value) => (
                <option key={value} value={value}>
                  {t(
                    value === "Warning"
                      ? "common.warning"
                      : value === "Error"
                        ? "common.error"
                        : "common.informational"
                  )}
                </option>
              ))}
            </select>
            <select className="select" value={hours} onChange={(event) => setHours(event.target.value)}>
              {RANGES.map((range) => (
                <option key={range.value} value={range.value}>
                  {t(range.label)}
                </option>
              ))}
            </select>
            <span className="spacer" />
            <span className="text-small text-secondary">{t("act.entries", { count: items.length })}</span>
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
            onRowClick={(row) => setDetails(row)}
            empty={
              <EmptyState
                icon="list"
                title={t("act.empty")}
                desc={t("act.clearedNote")}
                action={
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setQuery("");
                      setStatus("");
                      setLevel("");
                      setHours("0");
                    }}
                  >
                    {t("common.clear")}
                  </button>
                }
              />
            }
          />
        </div>

        <div className="callout callout-info mt-16">
          <span className="callout-icon">
            <Icon name="info" size={16} />
          </span>
          <span>{t("act.readOnly")}</span>
        </div>
      </div>

      <Modal
        open={!!details}
        onClose={() => setDetails(null)}
        title={t("act.detailsTitle")}
        wide
        footer={
          <button type="button" className="btn" onClick={() => setDetails(null)}>
            {t("common.close")}
          </button>
        }
      >
        {details ? (
          <>
            <div className="card card-pad mb-16" style={{ background: "var(--bg-subtle)" }}>
              <div className="row" style={{ gap: 12 }}>
                {details.resourceId ? (
                  <ServiceIcon name="box" color="#0078d4" size={36} />
                ) : (
                  <ServiceIcon name="list" color="#605e5c" size={36} />
                )}
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 16, fontWeight: 600 }}>{details.operation}</div>
                  <div className="text-small text-secondary">{formatDateTime(details.ts, locale)}</div>
                </div>
                <div className="row" style={{ gap: 6 }}>
                  <Badge tone={LEVEL_TONES[details.level] || "neutral"} dot>
                    {details.level === "Warning"
                      ? t("common.warning")
                      : details.level === "Error"
                        ? t("common.error")
                        : t("common.informational")}
                  </Badge>
                  <StatusBadge status={details.status} />
                </div>
              </div>
            </div>
            <InfoGrid
              items={[
                { label: t("act.operation"), value: details.operation },
                { label: t("act.resource"), value: details.resourceName || "—" },
                { label: t("act.principal"), value: details.principal || "—" },
                { label: t("common.subscription"), value: details.subscriptionName || "—" },
                { label: t("act.level"), value: details.level },
                { label: t("common.status"), value: details.status },
                { label: t("act.operationId"), value: details.id, mono: true, full: true },
                {
                  label: t("act.correlationId"),
                  value: `${details.id.slice(-8).toUpperCase()}-${details.id.slice(-12, -8).toUpperCase() || "0000"}`,
                  mono: true,
                  full: true,
                },
              ]}
            />
          </>
        ) : null}
      </Modal>

      <ConfirmDialog
        open={clearOpen}
        onClose={() => setClearOpen(false)}
        onConfirm={clearLog}
        title={t("act.clearTitle")}
        message={t("act.clearDesc")}
        warning={t("set.resetWarning")}
        confirmLabel={t("act.clear")}
        typeToConfirm={t("act.clear").toUpperCase()}
        loading={clearLoading}
      />
    </>
  );
}
