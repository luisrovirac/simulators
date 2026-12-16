"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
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
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatNumber, formatDate } from "@/lib/format";

const OFFERS = ["Pay-As-You-Go", "Enterprise Agreement", "Visual Studio Enterprise"];
const STATES = ["Enabled", "Disabled", "Warned"];

export default function SubscriptionsPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "subscription");

  const { data, loading, reload } = useApi("/api/subscriptions");
  const [query, setQuery] = useState("");
  const [editor, setEditor] = useState(null);
  const [form, setForm] = useState({ name: "", offer: OFFERS[0], state: "Enabled" });
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);

  const items = useMemo(() => {
    const rows = data?.items || [];
    const q = query.trim().toLowerCase();
    return q ? rows.filter((row) => `${row.name} ${row.id} ${row.offer}`.toLowerCase().includes(q)) : rows;
  }, [data, query]);

  const totals = useMemo(
    () => ({
      subscriptions: items.length,
      groups: items.reduce((sum, item) => sum + item.resourceGroupCount, 0),
      resources: items.reduce((sum, item) => sum + item.resourceCount, 0),
      cost: items.reduce((sum, item) => sum + item.monthlyCost, 0),
    }),
    [items]
  );

  const openCreate = () => {
    setEditor({ mode: "create" });
    setForm({ name: "", offer: OFFERS[0], state: "Enabled" });
    setFormError("");
  };

  const openEdit = (item) => {
    setEditor({ mode: "edit", item });
    setForm({ name: item.name, offer: item.offer, state: item.state });
    setFormError("");
  };

  const submit = async () => {
    const name = form.name.trim();
    if (name.length < 2) {
      setFormError(t("rg.validationName"));
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      if (editor.mode === "create") {
        await apiFetch("/api/subscriptions", { method: "POST", body: JSON.stringify({ name, offer: form.offer, state: form.state }) });
        toast.push({ title: t("sub.createSuccess"), tone: "success" });
      } else {
        await apiFetch(`/api/subscriptions/${editor.item.id}`, {
          method: "PATCH",
          body: JSON.stringify({ name, offer: form.offer, state: form.state }),
        });
        toast.push({ title: t("sub.updateSuccess"), tone: "success" });
      }
      setEditor(null);
      reload();
    } catch (err) {
      setFormError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!deleting) return;
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/subscriptions/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("sub.deleteSuccess"), tone: "success" });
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
      header: t("common.name"),
      render: (row) => (
        <div className="cell-main">
          <ServiceIcon name="layers" color="#0078d4" size={28} />
          <span>
            <Link href={`/subscriptions/${row.id}`} className="cell-link">
              {row.name}
            </Link>
            <span className="cell-sub mono">{row.id}</span>
          </span>
        </div>
      ),
    },
    { key: "offer", header: t("sub.offer"), render: (row) => row.offer },
    { key: "state", header: t("common.status"), render: (row) => <StatusBadge status={row.state} /> },
    {
      key: "resourceGroupCount",
      header: t("sub.resourceGroups"),
      align: "right",
      render: (row) => formatNumber(row.resourceGroupCount, locale),
    },
    {
      key: "resourceCount",
      header: t("home.resources"),
      align: "right",
      render: (row) => formatNumber(row.resourceCount, locale),
    },
    {
      key: "monthlyCost",
      header: t("sub.monthlyCost"),
      align: "right",
      render: (row) => formatCurrency(row.monthlyCost, locale),
    },
    { key: "createdAt", header: t("common.created"), render: (row) => formatDate(row.createdAt, locale) },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 130,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }} onClick={(event) => event.stopPropagation()}>
          <Link href={`/subscriptions/${row.id}`} className="btn btn-sm" title={t("common.open")}>
            <Icon name="eye" size={13} />
          </Link>
          {canWrite ? (
            <>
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
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("sub.title") }]} />
      <div className="page">
        <PageHeader
          title={t("sub.title")}
          subtitle={t("sub.subtitle")}
          actions={
            canWrite ? (
              <button type="button" className="btn btn-primary" onClick={openCreate}>
                <Icon name="plus" size={15} />
                {t("sub.create")}
              </button>
            ) : null
          }
        />

        <div className="grid grid-4 mb-16">
          <div className="stat-card">
            <ServiceIcon name="layers" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("home.subscriptions")}</span>
              <div className="stat-value">{formatNumber(totals.subscriptions, locale)}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="layers3" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("home.resourceGroups")}</span>
              <div className="stat-value">{formatNumber(totals.groups, locale)}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="box" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("home.resources")}</span>
              <div className="stat-value">{formatNumber(totals.resources, locale)}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="money" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("home.monthlySpend")}</span>
              <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.cost, locale)}</div>
            </span>
          </div>
        </div>

        {!canWrite ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>{t("errors.readerDenied")}</span>
          </div>
        ) : null}

        <div className="card">
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} placeholder={t("sub.filterPlaceholder")} />
            <span className="spacer" />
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
            onRowClick={(row) => router.push(`/subscriptions/${row.id}`)}
            empty={
              <EmptyState
                icon="layers"
                title={query ? t("common.noResults") : t("sub.empty")}
                action={
                  canWrite && !query ? (
                    <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
                      {t("sub.create")}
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
        title={editor?.mode === "edit" ? t("sub.editTitle") : t("sub.createTitle")}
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
        <Field label={t("common.name")} required error={formError}>
          <input
            className={`input ${formError ? "invalid" : ""}`}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
            placeholder={t("sub.namePlaceholder")}
            autoFocus
          />
        </Field>
        <div className="field-row">
          <Field label={t("sub.offer")}>
            <select className="select" value={form.offer} onChange={(event) => setForm({ ...form, offer: event.target.value })}>
              {OFFERS.map((offer) => (
                <option key={offer} value={offer}>
                  {offer}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("common.status")}>
            <select className="select" value={form.state} onChange={(event) => setForm({ ...form, state: event.target.value })}>
              {STATES.map((state) => (
                <option key={state} value={state}>
                  {t(`status.${state}`) === `status.${state}` ? state : t(`status.${state}`)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="callout callout-info" style={{ marginTop: 4 }}>
          <span className="callout-icon">
            <Icon name="info" size={15} />
          </span>
          <span>{t("sub.offerHelp")}</span>
        </div>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("sub.deleteTitle")}
        message={deleting ? t("sub.deleteDesc", { name: deleting.name }) : ""}
        warning={t("rg.deletedResourcesNote")}
        confirmLabel={t("common.delete")}
        typeToConfirm={deleting?.name}
        loading={deleteLoading}
      />
    </>
  );
}
