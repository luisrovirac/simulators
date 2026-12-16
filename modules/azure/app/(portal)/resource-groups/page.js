"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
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
  TagEditor,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatDate, formatNumber } from "@/lib/format";
import { LOCATIONS } from "@/lib/catalog";

const EMPTY_FORM = { name: "", subscriptionId: "", location: LOCATIONS[0], tags: {} };

export default function ResourceGroupsPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");

  const initialSubscription = searchParams.get("subscriptionId") || "";
  const { data, loading, reload } = useApi("/api/resource-groups");
  const { data: subsData } = useApi("/api/subscriptions");

  const [query, setQuery] = useState("");
  const [subscriptionId, setSubscriptionId] = useState(initialSubscription);
  const [editor, setEditor] = useState(null);
  const [form, setForm] = useState({ ...EMPTY_FORM, subscriptionId: initialSubscription });
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const openedNew = useRef(false);

  const subscriptions = subsData?.items || [];

  useEffect(() => {
    if (openedNew.current) return;
    if (searchParams.get("new") !== "1") return;
    if (!subscriptions.length) return;
    openedNew.current = true;
    if (!canWrite) return;
    setEditor({ mode: "create" });
    setForm({ ...EMPTY_FORM, subscriptionId: initialSubscription || subscriptions[0].id });
    setFormError("");
  }, [searchParams, subscriptions, initialSubscription, canWrite]);

  const items = useMemo(() => {
    const rows = data?.items || [];
    const q = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (subscriptionId && row.subscriptionId !== subscriptionId) return false;
      if (q && !`${row.name} ${row.location} ${row.subscriptionName}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data, query, subscriptionId]);

  const openCreate = () => {
    setEditor({ mode: "create" });
    setForm({ ...EMPTY_FORM, subscriptionId: subscriptionId || subscriptions[0]?.id || "" });
    setFormError("");
  };

  const openEdit = (item) => {
    setEditor({ mode: "edit", item });
    setForm({ name: item.name, subscriptionId: item.subscriptionId, location: item.location, tags: item.tags || {} });
    setFormError("");
  };

  const submit = async () => {
    const name = form.name.trim();
    if (!/^[a-zA-Z0-9._()-]{2,90}$/.test(name)) {
      setFormError(t("rg.validationName"));
      return;
    }
    if (!form.subscriptionId) {
      setFormError(t("sub.selectRequired"));
      return;
    }
    if (!form.location) {
      setFormError(t("rg.validationLocation"));
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      if (editor.mode === "create") {
        const result = await apiFetch("/api/resource-groups", {
          method: "POST",
          body: JSON.stringify({ name, subscriptionId: form.subscriptionId, location: form.location, tags: form.tags }),
        });
        toast.push({ title: t("rg.createSuccess"), tone: "success" });
        setEditor(null);
        reload();
        router.push(`/resource-groups/${result.item.id}`);
      } else {
        await apiFetch(`/api/resource-groups/${editor.item.id}`, {
          method: "PATCH",
          body: JSON.stringify({ name, location: form.location, tags: form.tags }),
        });
        toast.push({ title: t("rg.updateSuccess"), tone: "success" });
        setEditor(null);
        reload();
      }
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
      await apiFetch(`/api/resource-groups/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("rg.deleteSuccess"), tone: "success" });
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
          <ServiceIcon name="layers3" color="#0078d4" size={28} />
          <Link href={`/resource-groups/${row.id}`} className="cell-link">
            {row.name}
          </Link>
        </div>
      ),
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
    {
      key: "tags",
      header: t("common.tags"),
      sortable: false,
      render: (row) => {
        const entries = Object.entries(row.tags || {});
        if (!entries.length) return <span className="text-secondary text-small">{t("rg.noTags")}</span>;
        return (
          <span className="tag-chips">
            {entries.slice(0, 3).map(([key, value]) => (
              <span className="tag-chip" key={key}>
                <b>{key}</b>
                {value}
              </span>
            ))}
            {entries.length > 3 ? <span className="tag-chip">+{entries.length - 3}</span> : null}
          </span>
        );
      },
    },
    {
      key: "resourceCount",
      header: t("rg.resources"),
      align: "right",
      render: (row) => formatNumber(row.resourceCount, locale),
    },
    {
      key: "monthlyCost",
      header: t("rg.monthlyCost"),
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
          <Link href={`/resource-groups/${row.id}`} className="btn btn-sm" title={t("common.open")}>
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

  const selectedSubscription = subscriptions.find((sub) => sub.id === subscriptionId);

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("rg.title") }]} />
      <div className="page">
        <PageHeader
          title={t("rg.title")}
          subtitle={selectedSubscription ? t("rg.showingIn", { sub: selectedSubscription.name }) : t("rg.subtitle")}
          actions={
            canWrite ? (
              <button type="button" className="btn btn-primary" onClick={openCreate}>
                <Icon name="plus" size={15} />
                {t("rg.create")}
              </button>
            ) : null
          }
        />

        <div className="card">
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} placeholder={t("rg.filterPlaceholder")} />
            <select className="select" value={subscriptionId} onChange={(event) => setSubscriptionId(event.target.value)}>
              <option value="">{t("rg.allSubscriptions")}</option>
              {subscriptions.map((sub) => (
                <option key={sub.id} value={sub.id}>
                  {sub.name}
                </option>
              ))}
            </select>
            <span className="spacer" />
            <span className="text-small text-secondary">{t("common.count", { count: items.length })}</span>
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
            onRowClick={(row) => router.push(`/resource-groups/${row.id}`)}
            empty={
              <EmptyState
                icon="layers3"
                title={query || subscriptionId ? t("common.noResults") : t("rg.empty")}
                action={
                  canWrite && !query ? (
                    <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
                      {t("rg.create")}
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
        title={editor?.mode === "edit" ? t("rg.editTitle") : t("rg.createTitle")}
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
        <Field label={t("common.name")} required error={formError} hint={t("rg.nameHelp")}>
          <input
            className={`input ${formError ? "invalid" : ""}`}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
            placeholder={t("rg.namePlaceholder")}
            autoFocus
          />
        </Field>
        <div className="field-row">
          <Field label={t("common.subscription")} required>
            <select
              className="select"
              value={form.subscriptionId}
              onChange={(event) => setForm({ ...form, subscriptionId: event.target.value })}
              disabled={editor?.mode === "edit"}
            >
              <option value="">{t("rg.selectSubscription")}</option>
              {subscriptions.map((sub) => (
                <option key={sub.id} value={sub.id}>
                  {sub.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("common.location")} required hint={t("rg.locationHelp")}>
            <select className="select" value={form.location} onChange={(event) => setForm({ ...form, location: event.target.value })}>
              {LOCATIONS.map((location) => (
                <option key={location} value={location}>
                  {location}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label={t("common.tags")} hint={t("rg.tagsHint")}>
          <TagEditor value={form.tags} onChange={(tags) => setForm({ ...form, tags })} />
        </Field>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("rg.deleteTitle")}
        message={deleting ? t("rg.deleteDesc", { name: deleting.name }) : ""}
        warning={deleting?.resourceCount ? t("rg.deleteWarning", { count: deleting.resourceCount }) : t("rg.deletedResourcesNote")}
        confirmLabel={t("common.delete")}
        typeToConfirm={deleting?.name}
        loading={deleteLoading}
      />
    </>
  );
}
