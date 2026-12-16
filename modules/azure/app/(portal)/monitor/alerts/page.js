"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Breadcrumbs,
  ConfirmDialog,
  DataTable,
  EmptyState,
  Field,
  Modal,
  PageHeader,
  SearchInput,
  StatusBadge,
  Toggle,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatNumber, timeAgo } from "@/lib/format";
import { getType } from "@/lib/catalog";

const SEVERITIES = ["Sev1", "Sev2", "Sev3", "Sev4"];
const EMPTY_FORM = { name: "", resourceId: "", severity: "Sev3", condition: "", enabled: true };

export default function AlertsPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const searchParams = useSearchParams();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "monitor");

  const { data, loading, reload } = useApi("/api/alerts");
  const { data: resourcesData } = useApi("/api/resources");

  const [query, setQuery] = useState("");
  const [severity, setSeverity] = useState("");
  const [resourceId, setResourceId] = useState(searchParams.get("resourceId") || "");

  const [editor, setEditor] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [busyId, setBusyId] = useState("");

  const resources = resourcesData?.items || [];

  const items = useMemo(() => {
    const rows = data?.items || [];
    const q = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (severity && row.severity !== severity) return false;
      if (resourceId && row.resourceId !== resourceId) return false;
      if (q && !`${row.name} ${row.condition} ${row.resourceName}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data, query, severity, resourceId]);

  const stats = useMemo(() => {
    const rows = data?.items || [];
    return {
      total: rows.length,
      enabled: rows.filter((row) => row.enabled).length,
      critical: rows.filter((row) => row.severity === "Sev1").length,
      disabled: rows.filter((row) => !row.enabled).length,
    };
  }, [data]);

  const openCreate = () => {
    setEditor({ mode: "create" });
    setForm({ ...EMPTY_FORM, resourceId: resourceId || resources[0]?.id || "" });
    setFormError("");
  };

  const openEdit = (item) => {
    setEditor({ mode: "edit", item });
    setForm({
      name: item.name,
      resourceId: item.resourceId || "",
      severity: item.severity,
      condition: item.condition,
      enabled: item.enabled,
    });
    setFormError("");
  };

  const submit = async () => {
    if (!form.name.trim()) {
      setFormError(t("mon.nameRequired"));
      return;
    }
    if (!form.resourceId) {
      setFormError(t("mon.targetRequired"));
      return;
    }
    if (!form.condition.trim()) {
      setFormError(t("mon.conditionRequired"));
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      if (editor.mode === "create") {
        await apiFetch("/api/alerts", { method: "POST", body: JSON.stringify(form) });
        toast.push({ title: t("mon.alertCreated"), tone: "success" });
      } else {
        await apiFetch(`/api/alerts/${editor.item.id}`, { method: "PATCH", body: JSON.stringify(form) });
        toast.push({ title: t("mon.alertUpdated"), tone: "success" });
      }
      setEditor(null);
      reload();
    } catch (err) {
      setFormError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const toggleEnabled = async (item) => {
    setBusyId(item.id);
    try {
      await apiFetch(`/api/alerts/${item.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !item.enabled }),
      });
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setBusyId("");
    }
  };

  const confirmDelete = async () => {
    if (!deleting) return;
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/alerts/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("mon.alertDeleted"), tone: "success" });
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteLoading(false);
    }
  };

  const columns = [
    {
      key: "name",
      header: t("mon.alertName"),
      render: (row) => (
        <div className="cell-main">
          <ServiceIcon name="alertBell" color={row.enabled ? "#0078d4" : "#8a8886"} size={28} />
          <span style={{ minWidth: 0 }}>
            <span className="cell-link">{row.name}</span>
            <span className="cell-sub">{row.condition}</span>
          </span>
        </div>
      ),
    },
    {
      key: "resourceName",
      header: t("mon.alertTarget"),
      render: (row) => {
        const definition = getType(row.resourceType);
        return (
          <span>
            {row.resourceId ? (
              <Link href={`/resources/${row.resourceId}`} className="cell-link">
                {row.resourceName || t("common.unknown")}
              </Link>
            ) : (
              row.resourceName || "—"
            )}
            <span className="cell-sub">{definition ? t(`type.${definition.key}`) : row.resourceType || ""}</span>
          </span>
        );
      },
    },
    {
      key: "severity",
      header: t("mon.severity"),
      render: (row) => (
        <span title={t(`mon.sev${row.severity.slice(-1)}`)}>
          <StatusBadge status={row.severity} />
        </span>
      ),
    },
    {
      key: "enabled",
      header: t("mon.status"),
      render: (row) => <StatusBadge status={row.enabled ? "Enabled" : "Disabled"} />,
    },
    { key: "createdAt", header: t("mon.created"), render: (row) => timeAgo(row.createdAt, locale) },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 150,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
          {canWrite ? (
            <>
              <button
                type="button"
                className="btn btn-sm"
                title={row.enabled ? t("common.disabled") : t("common.enabled")}
                onClick={() => toggleEnabled(row)}
                disabled={busyId === row.id}
              >
                <Icon name={row.enabled ? "stop" : "play"} size={13} />
              </button>
              <button type="button" className="btn btn-sm" title={t("common.edit")} onClick={() => openEdit(row)}>
                <Icon name="pencil" size={13} />
              </button>
              <button
                type="button"
                className="btn btn-sm btn-outline-danger"
                title={t("common.delete")}
                onClick={() => setDeleting(row)}
              >
                <Icon name="trash" size={13} />
              </button>
            </>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("mon.title") }]} />
      <div className="page">
        <PageHeader
          title={t("mon.title")}
          subtitle={t("mon.subtitle")}
          actions={
            canWrite ? (
              <button type="button" className="btn btn-primary" onClick={openCreate}>
                <Icon name="plus" size={15} />
                {t("mon.newAlert")}
              </button>
            ) : null
          }
        />

        <div className="grid grid-4 mb-16">
          <div className="stat-card">
            <ServiceIcon name="alertBell" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("mon.alertRules")}</span>
              <div className="stat-value">{formatNumber(stats.total, locale)}</div>
              <div className="stat-note">{t("mon.alertRule")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="checkCircle" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("common.enabled")}</span>
              <div className="stat-value">{formatNumber(stats.enabled, locale)}</div>
              <div className="stat-note">{t("mon.status")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="warning" color="#d13438" size={38} />
            <span>
              <span className="stat-label">{t("mon.sev1")}</span>
              <div className="stat-value">{formatNumber(stats.critical, locale)}</div>
              <div className="stat-note">{t("mon.severity")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="stop" color="#8a8886" size={38} />
            <span>
              <span className="stat-label">{t("common.disabled")}</span>
              <div className="stat-value">{formatNumber(stats.disabled, locale)}</div>
              <div className="stat-note">{t("mon.enabledHelp")}</div>
            </span>
          </div>
        </div>

        {!canWrite ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>{t("mon.noPermission")}</span>
          </div>
        ) : null}

        <div className="card">
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} placeholder={t("act.searchPlaceholder")} />
            <select className="select" value={severity} onChange={(event) => setSeverity(event.target.value)}>
              <option value="">{t("mon.severityFilter")}</option>
              {SEVERITIES.map((value) => (
                <option key={value} value={value}>
                  {t(`mon.sev${value.slice(-1)}`)}
                </option>
              ))}
            </select>
            <select className="select" value={resourceId} onChange={(event) => setResourceId(event.target.value)}>
              <option value="">{t("mon.target")}</option>
              {resources.map((resource) => (
                <option key={resource.id} value={resource.id}>
                  {resource.name}
                </option>
              ))}
            </select>
            <span className="spacer" />
            <span className="text-small text-secondary">{t("mon.count", { count: items.length })}</span>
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
            empty={
              <EmptyState
                icon="alertBell"
                title={t("mon.noAlerts")}
                desc={t("mon.description")}
                action={
                  canWrite ? (
                    <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
                      {t("mon.newAlert")}
                    </button>
                  ) : null
                }
              />
            }
          />
        </div>
      </div>

      <Modal
        open={!!editor}
        onClose={() => setEditor(null)}
        title={editor?.mode === "edit" ? t("mon.editAlert") : t("mon.newAlert")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setEditor(null)} disabled={saving}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submit} disabled={saving}>
              {saving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {editor?.mode === "edit" ? t("common.save") : t("common.create")}
            </button>
          </>
        }
      >
        <Field label={t("mon.alertName")} required error={formError}>
          <input
            className={`input ${formError ? "invalid" : ""}`}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
            placeholder="High CPU on vm-win01"
            autoFocus
          />
        </Field>
        <Field label={t("mon.target")} required>
          <select
            className="select"
            value={form.resourceId}
            onChange={(event) => setForm({ ...form, resourceId: event.target.value })}
          >
            <option value="">{t("mon.selectResource")}</option>
            {resources.map((resource) => (
              <option key={resource.id} value={resource.id}>
                {resource.name} · {resource.resourceGroupName}
              </option>
            ))}
          </select>
        </Field>
        <div className="field-row">
          <Field label={t("mon.severity")}>
            <select
              className="select"
              value={form.severity}
              onChange={(event) => setForm({ ...form, severity: event.target.value })}
            >
              {SEVERITIES.map((value) => (
                <option key={value} value={value}>
                  {t(`mon.sev${value.slice(-1)}`)}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("mon.status")}>
            <div style={{ paddingTop: 6 }}>
              <Toggle
                checked={form.enabled}
                onChange={(enabled) => setForm({ ...form, enabled })}
                label={form.enabled ? t("common.enabled") : t("common.disabled")}
              />
            </div>
          </Field>
        </div>
        <Field label={t("mon.condition")} required hint={t("mon.conditionHelp")}>
          <textarea
            className={`textarea ${formError ? "invalid" : ""}`}
            value={form.condition}
            onChange={(event) => setForm({ ...form, condition: event.target.value })}
            placeholder="Percentage CPU > 80 for 5 minutes"
          />
        </Field>
        <div className="callout callout-info">
          <span className="callout-icon">
            <Icon name="info" size={15} />
          </span>
          <span>{t("mon.description")}</span>
        </div>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("mon.deleteTitle")}
        message={deleting ? t("mon.deleteDesc", { name: deleting.name }) : ""}
        confirmLabel={t("common.delete")}
        loading={deleteLoading}
      />
    </>
  );
}
