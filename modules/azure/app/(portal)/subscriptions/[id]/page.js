"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Breadcrumbs,
  ConfirmDialog,
  DataTable,
  EmptyState,
  Field,
  InfoGrid,
  LoadingBlock,
  Modal,
  PageHeader,
  Progress,
  StatusBadge,
  Tabs,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, copyText, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatDate, formatNumber } from "@/lib/format";

const OFFERS = ["Pay-As-You-Go", "Enterprise Agreement", "Visual Studio Enterprise"];
const STATES = ["Enabled", "Disabled", "Warned"];
const ROLE_KEYS = {
  "Global Administrator": "id.roleGlobalAdmin",
  Owner: "id.roleOwner",
  Contributor: "id.roleContributor",
  Reader: "id.roleReader",
  "User Access Administrator": "id.roleUserAccessAdmin",
};

export default function SubscriptionDetailPage() {
  const { id } = useParams();
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "subscription");

  const { data, loading, error, reload } = useApi(`/api/subscriptions/${id}`);
  const { data: rolesData } = useApi("/api/roles");
  const { data: budgetsData, reload: reloadBudgets } = useApi("/api/budgets");

  const [tab, setTab] = useState("overview");
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: "", offer: OFFERS[0], state: "Enabled" });
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteLoading, setDeleteLoading] = useState(false);

  const item = data?.item;
  const groups = data?.groups || [];
  const resources = data?.resources || [];
  const assignments = useMemo(
    () => (rolesData?.items || []).filter((assignment) => assignment.scope === `subscription:${id}`),
    [rolesData, id]
  );
  const budgets = useMemo(
    () => (budgetsData?.items || []).filter((budget) => budget.subscriptionId === id),
    [budgetsData, id]
  );

  const roleLabel = (role) => (ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : role);

  const openEdit = () => {
    if (!item) return;
    setForm({ name: item.name, offer: item.offer, state: item.state });
    setFormError("");
    setEditing(true);
  };

  const save = async () => {
    if (form.name.trim().length < 2) {
      setFormError(t("rg.validationName"));
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      await apiFetch(`/api/subscriptions/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: form.name.trim(), offer: form.offer, state: form.state }),
      });
      toast.push({ title: t("sub.updateSuccess"), tone: "success" });
      setEditing(false);
      reload();
    } catch (err) {
      setFormError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/subscriptions/${id}`, { method: "DELETE" });
      toast.push({ title: t("sub.deleteSuccess"), tone: "success" });
      router.push("/subscriptions");
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
      setDeleteLoading(false);
    }
  };

  const copyId = async () => {
    const copied = await copyText(id);
    if (copied) toast.push({ title: t("common.copied"), tone: "success" });
  };

  if (loading) {
    return (
      <>
        <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("sub.title"), href: "/subscriptions" }]} />
        <div className="page">
          <LoadingBlock />
        </div>
      </>
    );
  }

  if (error || !item) {
    return (
      <>
        <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("sub.title"), href: "/subscriptions" }]} />
        <div className="page">
          <div className="card">
            <EmptyState
              icon="error"
              title={t("errors.notFound")}
              action={
                <Link href="/subscriptions" className="btn btn-sm">
                  {t("sub.title")}
                </Link>
              }
            />
          </div>
        </div>
      </>
    );
  }

  const budgetPct = item.budget > 0 ? (item.spent / item.budget) * 100 : 0;

  const groupColumns = [
    {
      key: "name",
      header: t("common.name"),
      render: (row) => (
        <div className="cell-main">
          <ServiceIcon name="layers3" color="#0078d4" size={26} />
          <Link href={`/resource-groups/${row.id}`} className="cell-link">
            {row.name}
          </Link>
        </div>
      ),
    },
    { key: "location", header: t("common.location"), render: (row) => row.location },
    { key: "resourceCount", header: t("rg.resources"), align: "right", render: (row) => formatNumber(row.resourceCount, locale) },
    { key: "createdAt", header: t("common.created"), render: (row) => formatDate(row.createdAt, locale) },
  ];

  const budgetColumns = [
    { key: "name", header: t("cost.budgetName"), render: (row) => row.name },
    { key: "amount", header: t("cost.budgetAmount"), align: "right", render: (row) => formatCurrency(row.amount, locale) },
    { key: "spent", header: t("cost.spent"), align: "right", render: (row) => formatCurrency(row.spent, locale) },
    {
      key: "utilization",
      header: t("cost.utilization"),
      width: 190,
      render: (row) => (
        <div>
          <Progress
            value={row.spent}
            max={row.amount}
            tone={row.spent > row.amount ? "danger" : row.spent / Math.max(row.amount, 1) > 0.8 ? "warning" : "success"}
          />
          <span className="text-small text-secondary">{t("cost.utilizationPct", { pct: Math.round((row.spent / Math.max(row.amount, 1)) * 100) })}</span>
        </div>
      ),
    },
    { key: "period", header: t("cost.period"), render: (row) => t(`cost.${row.period.toLowerCase()}`) },
  ];

  const assignmentColumns = [
    {
      key: "principalName",
      header: t("id.principal"),
      render: (row) => (
        <span>
          {row.principalName}
          <span className="cell-sub">{row.principalEmail}</span>
        </span>
      ),
    },
    { key: "role", header: t("common.role"), render: (row) => <span className="badge badge-info">{roleLabel(row.role)}</span> },
    { key: "scopeLabel", header: t("id.scope"), render: (row) => row.scopeLabel },
    { key: "createdAt", header: t("common.created"), render: (row) => formatDate(row.createdAt, locale) },
  ];

  return (
    <>
      <Breadcrumbs
        items={[
          { label: t("nav.home"), href: "/" },
          { label: t("sub.title"), href: "/subscriptions" },
          { label: item.name },
        ]}
      />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name="layers" color="#0078d4" size={46} />}
          title={item.name}
          subtitle={t("sub.detail")}
          actions={
            <>
              <Link href={`/resource-groups?subscriptionId=${id}&new=1`} className="btn">
                <Icon name="plus" size={14} />
                {t("sub.createGroup")}
              </Link>
              <Link href={`/resources?subscriptionId=${id}`} className="btn">
                <Icon name="box" size={14} />
                {t("home.viewAllResources")}
              </Link>
              {canWrite ? (
                <>
                  <button type="button" className="btn" onClick={openEdit}>
                    <Icon name="pencil" size={14} />
                    {t("common.edit")}
                  </button>
                  <button type="button" className="btn btn-outline-danger" onClick={() => setDeleting(true)}>
                    <Icon name="trash" size={14} />
                    {t("common.delete")}
                  </button>
                </>
              ) : null}
            </>
          }
        >
          <div className="resource-subline">
            <StatusBadge status={item.state} />
            <span>{item.offer}</span>
            <span>·</span>
            <span className="mono">{item.id}</span>
            <button type="button" className="btn btn-sm btn-ghost" onClick={copyId} title={t("common.copy")}>
              <Icon name="copy" size={12} />
            </button>
          </div>
        </PageHeader>

        <Tabs
          active={tab}
          onChange={setTab}
          tabs={[
            { id: "overview", label: t("common.overview"), icon: "dashboard" },
            { id: "groups", label: t("rg.title"), icon: "layers3", badge: groups.length },
            { id: "budgets", label: t("cost.budgets"), icon: "money", badge: budgets.length },
            { id: "iam", label: t("common.accessControl"), icon: "users", badge: assignments.length },
          ]}
        />

        {tab === "overview" ? (
          <div className="grid grid-sidebar">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="info" size={16} />
                  {t("rg.essentials")}
                </div>
              </div>
              <div className="card-body">
                <InfoGrid
                  items={[
                    { label: t("common.name"), value: item.name },
                    { label: t("sub.offer"), value: item.offer },
                    { label: t("common.status"), value: <StatusBadge status={item.state} /> },
                    { label: t("common.tenant"), value: item.tenant },
                    { label: t("res.id"), value: item.id, mono: true, full: true },
                    { label: t("common.created"), value: formatDate(item.createdAt, locale) },
                    { label: t("home.resourceGroups"), value: formatNumber(item.resourceGroupCount, locale) },
                    { label: t("home.resources"), value: formatNumber(item.resourceCount, locale) },
                    { label: t("rg.monthlyCost"), value: formatCurrency(item.monthlyCost, locale) },
                    { label: t("cost.totalBudget"), value: formatCurrency(item.budget, locale) },
                  ]}
                />
              </div>
            </div>

            <div className="stack">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="money" size={16} />
                    {t("home.monthlySpend")}
                  </div>
                </div>
                <div className="card-body">
                  <div className="stat-value" style={{ fontSize: 30 }}>{formatCurrency(item.monthlyCost, locale)}</div>
                  <div className="text-small text-secondary mt-8">{t("home.costNote")}</div>
                  <div className="divider" />
                  <div className="info-grid" style={{ gridTemplateColumns: "1fr" }}>
                    <div className="info-item">
                      <span className="info-label">{t("cost.budgetScope")}</span>
                      <span className="info-value">{formatCurrency(item.spent, locale)} / {formatCurrency(item.budget, locale)}</span>
                      <Progress
                        value={item.spent}
                        max={item.budget || 1}
                        tone={budgetPct > 100 ? "danger" : budgetPct > 80 ? "warning" : "success"}
                      />
                    </div>
                  </div>
                  <Link href="/cost/budgets" className="link-btn mt-16" style={{ display: "inline-block" }}>
                    {t("cost.budgets")} →
                  </Link>
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="layers3" size={16} />
                    {t("home.resourceGroups")}
                  </div>
                  <Link href={`/resource-groups?subscriptionId=${id}`} className="link-btn">
                    {t("common.viewAll")}
                  </Link>
                </div>
                <div className="card-body" style={{ paddingTop: 8, paddingBottom: 8 }}>
                  {groups.length ? (
                    groups.slice(0, 5).map((group) => (
                      <div className="health-row" key={group.id}>
                        <Link href={`/resource-groups/${group.id}`}>{group.name}</Link>
                        <span className="text-small text-secondary">
                          {formatNumber(group.resourceCount, locale)} {t("rg.resources").toLowerCase()}
                        </span>
                      </div>
                    ))
                  ) : (
                    <div className="text-secondary text-small">{t("sub.noGroups")}</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : null}

        {tab === "groups" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="layers3" size={16} />
                {t("rg.title")}
              </div>
              <Link href={`/resource-groups?subscriptionId=${id}&new=1`} className="btn btn-sm">
                <Icon name="plus" size={13} />
                {t("rg.create")}
              </Link>
            </div>
            <DataTable
              columns={groupColumns}
              rows={groups}
              rowKey={(row) => row.id}
              onRowClick={(row) => router.push(`/resource-groups/${row.id}`)}
              empty={<EmptyState icon="layers3" title={t("sub.noGroups")} />}
            />
          </div>
        ) : null}

        {tab === "budgets" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="money" size={16} />
                {t("cost.budgets")}
              </div>
              <Link href="/cost/budgets" className="btn btn-sm">
                <Icon name="plus" size={13} />
                {t("cost.newBudget")}
              </Link>
            </div>
            <DataTable
              columns={budgetColumns}
              rows={budgets}
              rowKey={(row) => row.id}
              empty={<EmptyState icon="money" title={t("cost.noBudgets")} />}
            />
          </div>
        ) : null}

        {tab === "iam" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="users" size={16} />
                {t("common.accessControl")}
              </div>
              <Link href="/users" className="btn btn-sm">
                <Icon name="settings" size={13} />
                {t("id.newAssignment")}
              </Link>
            </div>
            <div className="card-body" style={{ padding: "12px 18px" }}>
              <p className="text-small text-secondary">{t("id.assignmentDesc")}</p>
            </div>
            <DataTable
              columns={assignmentColumns}
              rows={assignments}
              rowKey={(row) => row.id}
              empty={<EmptyState icon="users" title={t("id.noAssignments")} />}
            />
          </div>
        ) : null}

        <div className="row mt-16">
          <Link href={`/activity-log?q=${encodeURIComponent(item.name)}`} className="btn btn-sm">
            <Icon name="list" size={13} />
            {t("common.activityLog")}
          </Link>
          <Link href={`/resources?subscriptionId=${id}`} className="btn btn-sm">
            <Icon name="box" size={13} />
            {t("home.viewAllResources")}
          </Link>
        </div>
      </div>

      <Modal
        open={editing}
        onClose={() => setEditing(false)}
        title={t("sub.editTitle")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setEditing(false)} disabled={saving}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={save} disabled={saving}>
              {saving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {t("common.save")}
            </button>
          </>
        }
      >
        <Field label={t("common.name")} required error={formError}>
          <input
            className={`input ${formError ? "invalid" : ""}`}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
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
      </Modal>

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        onConfirm={confirmDelete}
        title={t("sub.deleteTitle")}
        message={t("sub.deleteDesc", { name: item.name })}
        warning={t("rg.deletedResourcesNote")}
        confirmLabel={t("common.delete")}
        typeToConfirm={item.name}
        loading={deleteLoading}
      />
    </>
  );
}
