"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Breadcrumbs,
  ConfirmDialog,
  DataTable,
  EmptyState,
  Field,
  Modal,
  PageHeader,
  Progress,
  SearchInput,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatNumber } from "@/lib/format";

const PERIODS = ["Monthly", "Quarterly", "Annual"];

function emptyForm(subscriptionId) {
  return { name: "", subscriptionId: subscriptionId || "", amount: "", spent: "", period: "Monthly" };
}

export default function BudgetsPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "cost");

  const { data, loading, reload } = useApi("/api/budgets");
  const { data: subsData } = useApi("/api/subscriptions");
  const { data: summaryData } = useApi("/api/summary");

  const subscriptions = subsData?.items || [];
  const [query, setQuery] = useState("");
  const [subscriptionId, setSubscriptionId] = useState("");
  const [editor, setEditor] = useState(null);
  const [form, setForm] = useState(emptyForm());
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);

  const items = useMemo(() => {
    const rows = data?.items || [];
    const q = query.trim().toLowerCase();
    return rows.filter((row) => {
      if (subscriptionId && row.subscriptionId !== subscriptionId) return false;
      if (q && !`${row.name} ${row.subscriptionName}`.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [data, query, subscriptionId]);

  const totals = useMemo(() => {
    const rows = data?.items || [];
    const amount = rows.reduce((sum, row) => sum + Number(row.amount || 0), 0);
    const spent = rows.reduce((sum, row) => sum + Number(row.spent || 0), 0);
    return {
      amount,
      spent,
      remaining: Math.max(0, amount - spent),
      over: rows.filter((row) => Number(row.spent) > Number(row.amount)).length,
    };
  }, [data]);

  const bySubscription = summaryData?.bySubscription || [];
  const maxSpend = Math.max(1, ...bySubscription.map((entry) => entry.cost));

  const openCreate = () => {
    setEditor({ mode: "create" });
    setForm(emptyForm(subscriptions[0]?.id));
    setFormError("");
  };

  const openEdit = (item) => {
    setEditor({ mode: "edit", item });
    setForm({
      name: item.name,
      subscriptionId: item.subscriptionId,
      amount: item.amount,
      spent: item.spent,
      period: item.period,
    });
    setFormError("");
  };

  const submit = async () => {
    const name = form.name.trim();
    const amount = Number(form.amount);
    const spent = Number(form.spent || 0);
    if (!name || !form.subscriptionId || !Number.isFinite(amount) || amount <= 0 || spent < 0) {
      setFormError(t("errors.validation"));
      return;
    }
    setSaving(true);
    setFormError("");
    const payload = { name, subscriptionId: form.subscriptionId, amount, spent, period: form.period };
    try {
      if (editor.mode === "create") {
        await apiFetch("/api/budgets", { method: "POST", body: JSON.stringify(payload) });
        toast.push({ title: t("cost.budgetCreated"), tone: "success" });
      } else {
        await apiFetch(`/api/budgets/${editor.item.id}`, { method: "PATCH", body: JSON.stringify(payload) });
        toast.push({ title: t("cost.budgetUpdated"), tone: "success" });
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
      await apiFetch(`/api/budgets/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("cost.budgetDeleted"), tone: "success" });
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
      header: t("cost.budgetName"),
      render: (row) => (
        <div className="cell-main">
          <ServiceIcon name="money" color="#107c10" size={28} />
          <span style={{ minWidth: 0 }}>
            <span className="cell-link">{row.name}</span>
            <span className="cell-sub">{row.subscriptionName}</span>
          </span>
        </div>
      ),
    },
    {
      key: "period",
      header: t("cost.period"),
      render: (row) => (t(`cost.${row.period.toLowerCase()}`) === `cost.${row.period.toLowerCase()}` ? row.period : t(`cost.${row.period.toLowerCase()}`)),
    },
    {
      key: "amount",
      header: t("cost.budgetAmount"),
      align: "right",
      render: (row) => formatCurrency(row.amount, locale),
    },
    {
      key: "spent",
      header: t("cost.spent"),
      align: "right",
      render: (row) => formatCurrency(row.spent, locale),
    },
    {
      key: "utilization",
      header: t("cost.utilization"),
      width: 190,
      render: (row) => {
        const pct = row.amount > 0 ? (Number(row.spent) / Number(row.amount)) * 100 : 0;
        const tone = pct > 100 ? "danger" : pct > 80 ? "warning" : "success";
        return (
          <div>
            <Progress value={pct} max={100} tone={tone} />
            <span className="cell-sub">{t("cost.utilizationPct", { pct: Math.round(pct) })}</span>
          </div>
        );
      },
    },
    {
      key: "status",
      header: t("common.status"),
      render: (row) => (
        <span className={`badge ${Number(row.spent) > Number(row.amount) ? "badge-danger" : "badge-success"}`} style={{ whiteSpace: "nowrap" }}>
          {Number(row.spent) > Number(row.amount) ? t("cost.overBudget") : t("cost.onTrack")}
        </span>
      ),
    },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 130,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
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
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("cost.budgets") }]} />
      <div className="page">
        <PageHeader
          title={t("cost.title")}
          subtitle={t("cost.subtitle")}
          actions={
            canWrite ? (
              <button type="button" className="btn btn-primary" onClick={openCreate}>
                <Icon name="plus" size={15} />
                {t("cost.newBudget")}
              </button>
            ) : null
          }
        />

        <div className="grid grid-4 mb-16">
          <div className="stat-card">
            <ServiceIcon name="money" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("cost.totalBudget")}</span>
              <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.amount, locale)}</div>
              <div className="stat-note">{t("cost.period")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="chart" color="#8764b8" size={38} />
            <span>
              <span className="stat-label">{t("cost.totalSpent")}</span>
              <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.spent, locale)}</div>
              <div className="stat-note">{t("cost.spent")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="currency" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("cost.remaining")}</span>
              <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.remaining, locale)}</div>
              <div className="stat-note">{t("cost.utilizationPct", { pct: totals.amount > 0 ? Math.round((totals.spent / totals.amount) * 100) : 0 })}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="warning" color="#d13438" size={38} />
            <span>
              <span className="stat-label">{t("cost.overBudget")}</span>
              <div className="stat-value">{formatNumber(totals.over, locale)}</div>
              <div className="stat-note">{t("cost.budgets")}</div>
            </span>
          </div>
        </div>

        {!canWrite ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>{t("cost.noPermission")}</span>
          </div>
        ) : null}

        <div className="grid grid-sidebar mb-16">
          <div className="card">
            <div className="toolbar">
              <SearchInput value={query} onChange={setQuery} placeholder={t("common.searchPlaceholder")} />
              <select className="select" value={subscriptionId} onChange={(event) => setSubscriptionId(event.target.value)}>
                <option value="">{t("cost.allSubscriptions")}</option>
                {subscriptions.map((subscription) => (
                  <option key={subscription.id} value={subscription.id}>
                    {subscription.name}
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
              empty={
                <EmptyState
                  icon="money"
                  title={t("cost.noBudgets")}
                  desc={t("cost.budgetDesc")}
                  action={
                    canWrite ? (
                      <button type="button" className="btn btn-primary btn-sm" onClick={openCreate}>
                        {t("cost.newBudget")}
                      </button>
                    ) : null
                  }
                />
              }
            />
          </div>

          <div className="stack">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="chart" size={16} />
                  {t("cost.bySubscription")}
                </div>
                <Link href="/subscriptions" className="link-btn">
                  {t("common.viewAll")}
                </Link>
              </div>
              <div className="card-body">
                {bySubscription.length ? (
                  bySubscription.map((entry) => (
                    <div className="hbar" key={entry.id}>
                      <span className="hbar-label">{entry.name}</span>
                      <span className="hbar-track">
                        <span className="hbar-fill" style={{ width: `${Math.max(3, (entry.cost / maxSpend) * 100)}%` }} />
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
                  <Icon name="info" size={16} />
                  {t("cost.forecast")}
                </div>
              </div>
              <div className="card-body">
                <div className="stat-value" style={{ fontSize: 26 }}>{formatCurrency(summaryData?.spend?.monthly || 0, locale)}</div>
                <div className="text-small text-secondary">{t("cost.notificationNote")}</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <Modal
        open={!!editor}
        onClose={() => setEditor(null)}
        title={editor?.mode === "edit" ? t("cost.editBudget") : t("cost.newBudget")}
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
        <Field label={t("cost.budgetName")} required error={formError}>
          <input
            className={`input ${formError ? "invalid" : ""}`}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
            placeholder="Budget · Production"
            autoFocus
          />
        </Field>
        <Field label={t("cost.budgetScope")} required>
          <select
            className="select"
            value={form.subscriptionId}
            onChange={(event) => setForm({ ...form, subscriptionId: event.target.value })}
          >
            <option value="">{t("common.subscription")}</option>
            {subscriptions.map((subscription) => (
              <option key={subscription.id} value={subscription.id}>
                {subscription.name}
              </option>
            ))}
          </select>
        </Field>
        <div className="field-row">
          <Field label={t("cost.amount")} required hint={t("cost.amountHelp")}>
            <input
              className="input"
              type="number"
              min="1"
              step="1"
              value={form.amount}
              onChange={(event) => setForm({ ...form, amount: event.target.value })}
              placeholder="500"
            />
          </Field>
          <Field label={t("cost.spent")} hint={t("cost.spentHelp")}>
            <input
              className="input"
              type="number"
              min="0"
              step="1"
              value={form.spent}
              onChange={(event) => setForm({ ...form, spent: event.target.value })}
              placeholder="0"
            />
          </Field>
        </div>
        <Field label={t("cost.period")}>
          <select className="select" value={form.period} onChange={(event) => setForm({ ...form, period: event.target.value })}>
            {PERIODS.map((period) => (
              <option key={period} value={period}>
                {t(`cost.${period.toLowerCase()}`)}
              </option>
            ))}
          </select>
        </Field>
        <div className="callout callout-info">
          <span className="callout-icon">
            <Icon name="info" size={15} />
          </span>
          <span>{t("cost.notificationNote")}</span>
        </div>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("cost.deleteTitle")}
        message={deleting ? t("cost.deleteDesc", { name: deleting.name }) : ""}
        confirmLabel={t("common.delete")}
        loading={deleteLoading}
      />
    </>
  );
}
