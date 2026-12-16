"use client";

import { useEffect, useMemo, useState } from "react";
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
  StatusBadge,
  Tabs,
  TagEditor,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, copyText, downloadFile, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatDate, formatNumber, timeAgo } from "@/lib/format";
import { LOCATIONS, getType } from "@/lib/catalog";
import { LocksPanel } from "@/components/Governance";

const ROLE_KEYS = {
  "Global Administrator": "id.roleGlobalAdmin",
  Owner: "id.roleOwner",
  Contributor: "id.roleContributor",
  Reader: "id.roleReader",
  "User Access Administrator": "id.roleUserAccessAdmin",
};

function ActivityDot({ entry }) {
  const color =
    entry.status === "Failed" ? "var(--danger-solid)" : entry.level === "Warning" ? "#d18f00" : "var(--success-solid)";
  return <span className="activity-dot" style={{ background: color }} />;
}

export default function ResourceGroupDetailPage() {
  const { id } = useParams();
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");

  const { data, loading, error, reload } = useApi(`/api/resource-groups/${id}`);
  const item = data?.item;
  const resources = data?.resources || [];
  const assignments = data?.assignments || [];
  const { data: activityData, reload: reloadActivity } = useApi(
    item ? `/api/activity?q=${encodeURIComponent(item.name)}&limit=100` : null,
    { enabled: !!item }
  );

  const [tab, setTab] = useState("overview");
  const locks = data?.locks || [];
  const canGovern = canWriteArea(user, "governance");
  const { data: deploymentsData } = useApi(`/api/deployments?resourceGroupId=${id}`);
  const deployments = deploymentsData?.items || [];

  const exportRgTemplate = async () => {
    try {
      const res = await apiFetch(`/api/resource-groups/${id}/export`);
      downloadFile(`${item.name}-template.json`, JSON.stringify(res.template, null, 2), "application/json");
      toast.push({ title: t("res.exportTemplate"), message: t("dep.exportedNote"), tone: "success" });
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    }
  };
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ name: "", location: LOCATIONS[0] });
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [tagValue, setTagValue] = useState({});
  const [savingTags, setSavingTags] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteLoading, setDeleteLoading] = useState(false);

  useEffect(() => {
    setTagValue(item?.tags || {});
  }, [item]);

  const roleLabel = (role) => (ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : role);
  const resourceIdLabel = item ? `/subscriptions/${item.subscriptionId}/resourceGroups/${item.name}` : "";

  const copyId = async () => {
    const copied = await copyText(resourceIdLabel);
    if (copied) toast.push({ title: t("common.copied"), tone: "success" });
  };

  const openEdit = () => {
    if (!item) return;
    setForm({ name: item.name, location: item.location });
    setFormError("");
    setEditing(true);
  };

  const save = async () => {
    const name = form.name.trim();
    if (!/^[a-zA-Z0-9._()-]{2,90}$/.test(name)) {
      setFormError(t("rg.validationName"));
      return;
    }
    if (!form.location) {
      setFormError(t("rg.validationLocation"));
      return;
    }
    setSaving(true);
    setFormError("");
    try {
      await apiFetch(`/api/resource-groups/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ name, location: form.location }),
      });
      toast.push({ title: t("rg.updateSuccess"), tone: "success" });
      setEditing(false);
      reload();
    } catch (err) {
      setFormError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const saveTags = async () => {
    setSavingTags(true);
    try {
      await apiFetch(`/api/resource-groups/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ tags: tagValue }),
      });
      toast.push({ title: t("tags.saved"), tone: "success" });
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setSavingTags(false);
    }
  };

  const confirmDelete = async () => {
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/resource-groups/${id}`, { method: "DELETE" });
      toast.push({ title: t("rg.deleteSuccess"), tone: "success" });
      router.push("/resource-groups");
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
      setDeleteLoading(false);
    }
  };

  const resourceColumns = [
    {
      key: "name",
      header: t("common.name"),
      render: (row) => {
        const definition = getType(row.type);
        return (
          <div className="cell-main">
            <ServiceIcon name={definition?.icon || "box"} color={definition?.color} size={26} />
            <Link href={`/resources/${row.id}`} className="cell-link">
              {row.name}
            </Link>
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
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    { key: "location", header: t("common.location"), render: (row) => row.location },
    {
      key: "monthlyCost",
      header: t("rg.monthlyCost"),
      align: "right",
      render: (row) => formatCurrency(row.monthlyCost, locale),
    },
    { key: "updatedAt", header: t("common.updated"), render: (row) => timeAgo(row.updatedAt, locale) },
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
    { key: "createdAt", header: t("common.created"), render: (row) => formatDate(row.createdAt, locale) },
  ];

  const activityColumns = [
    { key: "ts", header: t("act.time"), render: (row) => timeAgo(row.ts, locale) },
    {
      key: "operation",
      header: t("act.operation"),
      render: (row) => (
        <div className="cell-main">
          <ActivityDot entry={row} />
          <span>{row.operation}</span>
        </div>
      ),
    },
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    { key: "principal", header: t("act.principal"), render: (row) => <span className="text-small">{row.principal || "—"}</span> },
  ];

  const tagEntries = useMemo(() => Object.entries(item?.tags || {}), [item]);

  if (loading) {
    return (
      <>
        <Breadcrumbs
          items={[
            { label: t("nav.home"), href: "/" },
            { label: t("rg.title"), href: "/resource-groups" },
          ]}
        />
        <div className="page">
          <LoadingBlock />
        </div>
      </>
    );
  }

  if (error || !item) {
    return (
      <>
        <Breadcrumbs
          items={[
            { label: t("nav.home"), href: "/" },
            { label: t("rg.title"), href: "/resource-groups" },
          ]}
        />
        <div className="page">
          <div className="card">
            <EmptyState
              icon="error"
              title={t("errors.notFound")}
              action={
                <Link href="/resource-groups" className="btn btn-sm">
                  {t("rg.title")}
                </Link>
              }
            />
          </div>
        </div>
      </>
    );
  }

  return (
    <>
      <Breadcrumbs
        items={[
          { label: t("nav.home"), href: "/" },
          { label: t("rg.title"), href: "/resource-groups" },
          { label: item.name },
        ]}
      />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name="layers3" color="#0078d4" size={46} />}
          title={item.name}
          subtitle={t("rg.overviewDesc")}
          actions={
            <>
              <Link href={`/create?resourceGroupId=${id}`} className="btn">
                <Icon name="plus" size={14} />
                {t("rg.addResource")}
              </Link>
              <Link href={`/resources?resourceGroupId=${id}`} className="btn">
                <Icon name="box" size={14} />
                {t("home.viewAllResources")}
              </Link>
              <button type="button" className="btn" onClick={exportRgTemplate}>
                <Icon name="download" size={14} />
                {t("res.exportTemplate")}
              </button>
              <Link href={`/deployments?resourceGroupId=${id}`} className="btn">
                <Icon name="rocket" size={14} />
                {t("dep.deployTemplate")}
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
            <StatusBadge status="Succeeded" />
            <span>{item.subscriptionName}</span>
            <span>·</span>
            <span>{item.location}</span>
            <span className="mono">{resourceIdLabel}</span>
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
            { id: "resources", label: t("rg.resources"), icon: "box", badge: resources.length },
            { id: "tags", label: t("common.tags"), icon: "tag", badge: tagEntries.length },
            { id: "iam", label: t("common.accessControl"), icon: "users", badge: assignments.length },
            { id: "locks", label: t("lock.title"), icon: "lock", badge: locks.length },
            { id: "deployments", label: t("dep.title"), icon: "rocket", badge: deployments.length },
            { id: "activity", label: t("common.activityLog"), icon: "list" },
          ]}
        />

        {locks.length && tab !== "locks" ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>
              {t("lock.banner", { list: locks.map((lock) => `${lock.name} (${lock.level} · ${lock.scopeLabel})`).join(", ") })}
            </span>
          </div>
        ) : null}

        {tab === "locks" ? (
          <LocksPanel scope={`rg:${id}`} scopeLabel={item.name} locks={locks} canManage={canGovern} onChanged={reload} />
        ) : null}

        {tab === "deployments" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="rocket" size={16} />
                {t("dep.title")}
              </div>
              <Link href={`/deployments?resourceGroupId=${id}`} className="btn btn-sm btn-primary">
                <Icon name="plus" size={13} />
                {t("dep.deployTemplate")}
              </Link>
            </div>
            <DataTable
              columns={[
                { key: "name", header: t("common.name"), render: (row) => <Link href={`/deployments?id=${row.id}`}>{row.name}</Link> },
                { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
                { key: "mode", header: t("dep.mode") },
                { key: "resourceCount", header: t("dep.resources") },
                { key: "createdAt", header: t("common.created"), render: (row) => timeAgo(row.createdAt, locale) },
                { key: "principal", header: t("act.principal"), render: (row) => <span className="text-small">{row.principal}</span> },
              ]}
              rows={deployments}
              rowKey={(row) => row.id}
              empty={<EmptyState icon="rocket" title={t("dep.none")} />}
            />
          </div>
        ) : null}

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
                    { label: t("common.subscription"), value: item.subscriptionName },
                    { label: t("common.location"), value: item.location },
                    { label: t("rg.provisioningState"), value: <StatusBadge status={item.provisioned} /> },
                    { label: t("rg.resourceId"), value: resourceIdLabel, mono: true, full: true },
                    { label: t("rg.createdAt"), value: formatDate(item.createdAt, locale) },
                    { label: t("rg.resources"), value: formatNumber(item.resourceCount, locale) },
                    { label: t("rg.monthlyCost"), value: formatCurrency(item.monthlyCost, locale) },
                    { label: t("common.tags"), value: tagEntries.length ? t("tags.count", { count: tagEntries.length }) : t("res.noTags") },
                    { label: t("common.role"), value: roleLabel(user?.role) },
                  ]}
                />
              </div>
            </div>

            <div className="stack">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="money" size={16} />
                    {t("rg.monthlyCost")}
                  </div>
                </div>
                <div className="card-body">
                  <div className="stat-value" style={{ fontSize: 30 }}>{formatCurrency(item.monthlyCost, locale)}</div>
                  <div className="text-small text-secondary mt-8">{t("home.costNote")}</div>
                  <div className="divider" />
                  <Link href="/cost/budgets" className="link-btn">
                    {t("cost.budgets")} →
                  </Link>
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="box" size={16} />
                    {t("home.recentResources")}
                  </div>
                  <Link href={`/resources?resourceGroupId=${id}`} className="link-btn">
                    {t("common.viewAll")}
                  </Link>
                </div>
                <div className="card-body" style={{ paddingTop: 8, paddingBottom: 8 }}>
                  {resources.length ? (
                    resources.slice(0, 5).map((resource) => {
                      const definition = getType(resource.type);
                      return (
                        <div className="health-row" key={resource.id}>
                          <Link href={`/resources/${resource.id}`}>{resource.name}</Link>
                          <span className="text-small text-secondary">
                            {definition ? t(`type.${definition.key}`) : resource.type}
                          </span>
                        </div>
                      );
                    })
                  ) : (
                    <div className="text-secondary text-small">{t("rg.noResources")}</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        ) : null}

        {tab === "resources" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="box" size={16} />
                {t("rg.resources")}
              </div>
              <Link href={`/create?resourceGroupId=${id}`} className="btn btn-sm">
                <Icon name="plus" size={13} />
                {t("rg.addResource")}
              </Link>
            </div>
            <DataTable
              columns={resourceColumns}
              rows={resources}
              rowKey={(row) => row.id}
              onRowClick={(row) => router.push(`/resources/${row.id}`)}
              empty={
                <EmptyState
                  icon="box"
                  title={t("rg.noResources")}
                  action={
                    <Link href={`/create?resourceGroupId=${id}`} className="btn btn-primary btn-sm">
                      {t("rg.addResource")}
                    </Link>
                  }
                />
              }
            />
          </div>
        ) : null}

        {tab === "tags" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="tag" size={16} />
                {t("tags.title")}
              </div>
              {canWrite ? (
                <button type="button" className="btn btn-sm btn-primary" onClick={saveTags} disabled={savingTags}>
                  {savingTags ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : <Icon name="save" size={13} />}
                  {t("tags.save")}
                </button>
              ) : null}
            </div>
            <div className="card-body">
              <p className="text-small text-secondary mb-16">{t("tags.desc")}</p>
              {canWrite ? (
                <TagEditor value={item.tags} onChange={setTagValue} />
              ) : tagEntries.length ? (
                <div className="tag-chips">
                  {tagEntries.map(([key, value]) => (
                    <span className="tag-chip" key={key}>
                      <b>{key}</b>
                      {value}
                    </span>
                  ))}
                </div>
              ) : (
                <div className="text-secondary text-small">{t("tags.empty")}</div>
              )}
            </div>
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

        {tab === "activity" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="list" size={16} />
                {t("common.activityLog")}
              </div>
              <div className="row">
                <button type="button" className="btn btn-sm" onClick={reloadActivity}>
                  <Icon name="refresh" size={13} />
                  {t("common.refresh")}
                </button>
                <Link href={`/activity-log?q=${encodeURIComponent(item.name)}`} className="btn btn-sm">
                  <Icon name="external" size={13} />
                  {t("common.viewAll")}
                </Link>
              </div>
            </div>
            <DataTable
              columns={activityColumns}
              rows={activityData?.items || []}
              rowKey={(row) => row.id}
              empty={<EmptyState icon="list" title={t("act.empty")} />}
            />
          </div>
        ) : null}
      </div>

      <Modal
        open={editing}
        onClose={() => setEditing(false)}
        title={t("rg.editTitle")}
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
        <Field label={t("common.name")} required error={formError} hint={t("rg.nameHelp")}>
          <input
            className={`input ${formError ? "invalid" : ""}`}
            value={form.name}
            onChange={(event) => setForm({ ...form, name: event.target.value })}
            autoFocus
          />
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
      </Modal>

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        onConfirm={confirmDelete}
        title={t("rg.deleteTitle")}
        message={t("rg.deleteDesc", { name: item.name })}
        warning={item.resourceCount ? t("rg.deleteWarning", { count: item.resourceCount }) : t("rg.deletedResourcesNote")}
        confirmLabel={t("common.delete")}
        typeToConfirm={item.name}
        loading={deleteLoading}
      />
    </>
  );
}
