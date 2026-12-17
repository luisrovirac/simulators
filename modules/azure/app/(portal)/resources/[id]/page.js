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
  Progress,
  StatusBadge,
  Tabs,
  TagEditor,
  Toggle,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, copyText, downloadFile, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatDate, formatNumber, timeAgo } from "@/lib/format";
import { getType, safeProps, skuFieldOf } from "@/lib/catalog";
import { overviewOf } from "@/lib/catalog-v3";
import { CollectionEditor, LocksPanel, PolicyStatusPanel, lbl } from "@/components/Governance";
import { cidrRange, isInternetSource, portMatches, usableAzureIps } from "@/lib/network";
import { ROLE_KEYS } from "@/lib/roles";

const SEVERITIES = ["Sev1", "Sev2", "Sev3", "Sev4"];
const RUNNABLE = ["vm", "webapp", "functionapp", "aks", "containerapp", "vmss"];

const DEFAULT_NSG_RULES = [
  { priority: 65000, name: "AllowVnetInBound", direction: "Inbound", port: "*", protocol: "Any", source: "VirtualNetwork", destination: "VirtualNetwork", access: "Allow", builtIn: true },
  { priority: 65001, name: "AllowAzureLoadBalancerInBound", direction: "Inbound", port: "*", protocol: "Any", source: "AzureLoadBalancer", destination: "Any", access: "Allow", builtIn: true },
  { priority: 65500, name: "DenyAllInBound", direction: "Inbound", port: "*", protocol: "Any", source: "Any", destination: "Any", access: "Deny", builtIn: true },
  { priority: 65000, name: "AllowVnetOutBound", direction: "Outbound", port: "*", protocol: "Any", source: "VirtualNetwork", destination: "VirtualNetwork", access: "Allow", builtIn: true },
  { priority: 65001, name: "AllowInternetOutBound", direction: "Outbound", port: "*", protocol: "Any", source: "Any", destination: "Internet", access: "Allow", builtIn: true },
  { priority: 65500, name: "DenyAllOutBound", direction: "Outbound", port: "*", protocol: "Any", source: "Any", destination: "Any", access: "Deny", builtIn: true },
];

function nsgRulesOf(properties) {
  if (Array.isArray(properties.securityRules)) return properties.securityRules;
  return String(properties.inboundPorts || "80,443")
    .split(",")
    .map((p) => p.trim())
    .filter(Boolean)
    .map((port, idx) => ({ priority: 100 + idx * 10, name: `Allow-Inbound-${port}`, direction: "Inbound", port, protocol: "TCP", source: "Internet", destination: "Any", access: "Allow" }));
}

function sourceMatches(ruleSource, source) {
  const rule = String(ruleSource || "").trim().toLowerCase();
  const value = String(source || "").trim().toLowerCase();
  if (rule === "*" || rule === "any") return true;
  if (rule === value) return true;
  if (value === "internet" && isInternetSource(rule)) return true;
  if (rule === "virtualnetwork" && /^10\.|^192\.168\.|^172\.(1[6-9]|2\d|3[01])\./.test(value)) return true;
  if (rule === "internet" && value && !/^10\.|^192\.168\.|^172\.(1[6-9]|2\d|3[01])\./.test(value) && value !== "virtualnetwork" && value !== "azureloadbalancer") return true;
  return false;
}

function ipFlowVerify(rules, { direction, port, protocol, source }) {
  const ordered = [...rules, ...DEFAULT_NSG_RULES]
    .filter((rule) => (rule.direction || "Inbound") === direction)
    .sort((a, b) => Number(a.priority) - Number(b.priority));
  for (const rule of ordered) {
    const protoOk = rule.protocol === "Any" || rule.protocol === "*" || String(rule.protocol).toUpperCase() === protocol;
    if (!protoOk || !portMatches(rule.port, Number(port))) continue;
    const src = direction === "Inbound" ? rule.source : rule.destination;
    if (!sourceMatches(src, source)) continue;
    return rule;
  }
  return null;
}

function IpFlowVerify({ rules }) {
  const { t } = useI18n();
  const [query, setQuery] = useState({ direction: "Inbound", port: "3389", protocol: "TCP", source: "Internet" });
  const match = ipFlowVerify(rules, query);
  return (
    <div className="card-body" style={{ borderTop: "1px solid var(--border)" }}>
      <div className="form-section-title mb-8">{t("svc.ipFlow")}</div>
      <p className="text-small text-secondary mb-8">{t("svc.ipFlowDesc")}</p>
      <div className="field-row">
        <Field label={t("svc.direction")}>
          <select className="select" value={query.direction} onChange={(e) => setQuery({ ...query, direction: e.target.value })}>
            <option>Inbound</option>
            <option>Outbound</option>
          </select>
        </Field>
        <Field label={t("svc.protocol")}>
          <select className="select" value={query.protocol} onChange={(e) => setQuery({ ...query, protocol: e.target.value })}>
            <option>TCP</option>
            <option>UDP</option>
          </select>
        </Field>
        <Field label={t("svc.port")}>
          <input className="input" type="number" value={query.port} onChange={(e) => setQuery({ ...query, port: e.target.value })} />
        </Field>
        <Field label={query.direction === "Inbound" ? t("svc.source") : t("svc.destination")}>
          <input className="input" value={query.source} onChange={(e) => setQuery({ ...query, source: e.target.value })} placeholder="Internet, 10.0.1.4, VirtualNetwork" />
        </Field>
      </div>
      <div className={`callout ${match?.access === "Allow" ? "callout-info" : "callout-danger"}`}>
        <span className="callout-icon">
          <Icon name={match?.access === "Allow" ? "checkCircle" : "error"} size={16} />
        </span>
        <span>
          <strong>{match?.access === "Allow" ? t("svc.allowed") : t("svc.denied")}</strong> — {t("svc.matchedRule")}: <span className="mono">{match ? `${match.name} (${match.priority})` : "—"}</span>
        </span>
      </div>
    </div>
  );
}
const EMPTY_ALERT = { name: "", severity: "Sev3", condition: "", enabled: true };

function stableMetric(seed, min, max) {
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) hash = (hash * 31 + seed.charCodeAt(i)) % 9973;
  return Math.round(min + (hash / 9973) * (max - min));
}

function MetricBar({ label, value, tone }) {
  return (
    <div style={{ marginBottom: 14 }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, marginBottom: 4 }}>
        <span className="text-secondary">{label}</span>
        <span style={{ fontVariantNumeric: "tabular-nums" }}>{value}%</span>
      </div>
      <Progress value={value} max={100} tone={tone} />
    </div>
  );
}

export default function ResourceDetailPage() {
  const { id } = useParams();
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");
  const canMonitor = canWriteArea(user, "monitor");

  const { data, loading, error, reload, setData } = useApi(`/api/resources/${id}`);
  const item = data?.item;
  const definition = item ? getType(item.type) : null;
  const isVm = definition?.key === "vm";
  const isWebApp = definition?.key === "webapp" || definition?.key === "functionapp";
  const isRunnable = RUNNABLE.includes(definition?.key);
  const collections = definition?.collections || [];
  const locks = data?.locks || [];
  const policies = data?.policies || [];
  const nonCompliant = policies.filter((p) => !p.compliant).length;
  const canGovern = canWriteArea(user, "governance");
  const { data: groupsData } = useApi("/api/resource-groups");

  const [tab, setTab] = useState("overview");
  const [activeCollection, setActiveCollection] = useState("");
  const [moveOpen, setMoveOpen] = useState(false);
  const [moveTarget, setMoveTarget] = useState("");
  const [moveError, setMoveError] = useState("");
  const [moving, setMoving] = useState(false);
  const [properties, setProperties] = useState({});
  const [sku, setSku] = useState("");
  const [savingProperties, setSavingProperties] = useState(false);
  const [tags, setTags] = useState({});
  const [savingTags, setSavingTags] = useState(false);
  const [busyAction, setBusyAction] = useState("");
  const [connectOpen, setConnectOpen] = useState(false);
  const [webPreviewOpen, setWebPreviewOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [stopOpen, setStopOpen] = useState(false);
  const [stopLoading, setStopLoading] = useState(false);

  const [alertEditor, setAlertEditor] = useState(null);
  const [alertForm, setAlertForm] = useState(EMPTY_ALERT);
  const [alertError, setAlertError] = useState("");
  const [savingAlert, setSavingAlert] = useState(false);
  const [deletingAlert, setDeletingAlert] = useState(null);
  const [deleteAlertLoading, setDeleteAlertLoading] = useState(false);

  useEffect(() => {
    if (!item) return;
    setProperties(safeProps(item));
    setSku(item.sku || "");
    setTags(item.tags || {});
  }, [item]);

  const roleLabel = (role) => (ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : role);
  const azureId = item
    ? `/subscriptions/${item.subscriptionId}/resourceGroups/${item.resourceGroupName}/providers/${item.type}/${item.name}`
    : "";

  const metrics = useMemo(() => {
    if (!item) return { cpu: 0, memory: 0, network: 0, disk: 0 };
    return {
      cpu: stableMetric(`${item.id}-cpu`, 12, 82),
      memory: stableMetric(`${item.id}-mem`, 24, 74),
      network: stableMetric(`${item.id}-net`, 8, 58),
      disk: stableMetric(`${item.id}-disk`, 30, 66),
    };
  }, [item]);

  const copyId = async () => {
    const copied = await copyText(azureId);
    if (copied) toast.push({ title: t("common.copied"), tone: "success" });
  };

  const saveProperties = async () => {
    setSavingProperties(true);
    try {
      await apiFetch(`/api/resources/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ properties, sku }),
      });
      toast.push({ title: t("res.propertiesSaved"), tone: "success" });
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setSavingProperties(false);
    }
  };

  const saveTags = async () => {
    setSavingTags(true);
    try {
      await apiFetch(`/api/resources/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ tags }),
      });
      toast.push({ title: t("res.tagsSaved"), tone: "success" });
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setSavingTags(false);
    }
  };

  const runAction = async (action) => {
    setBusyAction(action);
    try {
      await apiFetch(`/api/resources/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ action }),
      });
      toast.push({ title: t(`res.${action}Success`), tone: "success" });
      await reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setBusyAction("");
      setStopOpen(false);
      setStopLoading(false);
    }
  };

  const saveCollection = async (key, rows) => {
    await apiFetch(`/api/resources/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ properties: { [key]: rows } }),
    });
    await reload();
  };

  const submitMove = async () => {
    if (!moveTarget) {
      setMoveError(t("errors.validation"));
      return;
    }
    setMoving(true);
    setMoveError("");
    try {
      const res = await apiFetch(`/api/resources/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ action: "move", targetResourceGroupId: moveTarget }),
      });
      toast.push({ title: t("move.success", { rg: res.item.resourceGroupName }), tone: "success" });
      setMoveOpen(false);
      reload();
    } catch (err) {
      setMoveError(errorText(t, err, locale));
    } finally {
      setMoving(false);
    }
  };

  const confirmDelete = async () => {
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/resources/${id}`, { method: "DELETE" });
      toast.push({ title: t("res.deleteSuccess"), tone: "success" });
      router.push("/resources");
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
      setDeleteLoading(false);
    }
  };

  const openAlertCreate = () => {
    setAlertForm(EMPTY_ALERT);
    setAlertError("");
    setAlertEditor({ mode: "create" });
  };

  const openAlertEdit = (alert) => {
    setAlertForm({
      name: alert.name,
      severity: alert.severity,
      condition: alert.condition,
      enabled: alert.enabled,
    });
    setAlertError("");
    setAlertEditor({ mode: "edit", item: alert });
  };

  const submitAlert = async () => {
    if (!alertForm.name.trim()) {
      setAlertError(t("mon.nameRequired"));
      return;
    }
    if (!alertForm.condition.trim()) {
      setAlertError(t("mon.conditionRequired"));
      return;
    }
    setSavingAlert(true);
    setAlertError("");
    try {
      if (alertEditor.mode === "create") {
        await apiFetch("/api/alerts", {
          method: "POST",
          body: JSON.stringify({ ...alertForm, resourceId: id }),
        });
        toast.push({ title: t("mon.alertCreated"), tone: "success" });
      } else {
        await apiFetch(`/api/alerts/${alertEditor.item.id}`, {
          method: "PATCH",
          body: JSON.stringify(alertForm),
        });
        toast.push({ title: t("mon.alertUpdated"), tone: "success" });
      }
      setAlertEditor(null);
      reload();
    } catch (err) {
      setAlertError(errorText(t, err, locale));
    } finally {
      setSavingAlert(false);
    }
  };

  const toggleAlert = async (alert) => {
    try {
      await apiFetch(`/api/alerts/${alert.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !alert.enabled }),
      });
      setData((current) =>
        current
          ? {
              ...current,
              alerts: current.alerts.map((entry) =>
                entry.id === alert.id ? { ...entry, enabled: !entry.enabled } : entry
              ),
            }
          : current
      );
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    }
  };

  const confirmDeleteAlert = async () => {
    if (!deletingAlert) return;
    setDeleteAlertLoading(true);
    try {
      await apiFetch(`/api/alerts/${deletingAlert.id}`, { method: "DELETE" });
      toast.push({ title: t("mon.alertDeleted"), tone: "success" });
      setDeletingAlert(null);
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteAlertLoading(false);
    }
  };

  const openBrowse = () => {
    setWebPreviewOpen(true);
  };

  const downloadRdp = () => {
    const content = [
      `full address:s:${item.name}.${item.location}.cloudapp.azure.com`,
      `username:s:${safeProps(item).adminUser || "azureuser"}`,
      "prompt for credentials:i:1",
      "authentication level:i:2",
    ].join("\r\n");
    downloadFile(`${item.name}.rdp`, content, "application/x-rdp");
    toast.push({ title: t("res.rdp"), message: t("res.connectDesc"), tone: "info" });
  };

  const exportTemplate = () => {
    if (!item) return;
    downloadFile(
      `${item.name}-template.json`,
      JSON.stringify(
        {
          $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#",
          contentVersion: "1.0.0.0",
          resources: [
            {
              type: item.type,
              apiVersion: "2024-01-01",
              name: item.name,
              location: item.location,
              sku: item.sku,
              properties: item.properties,
              tags: item.tags,
            },
          ],
        },
        null,
        2
      ),
      "application/json"
    );
    toast.push({ title: t("res.exportTemplate"), message: t("toast.demo"), tone: "info" });
  };

  const tagEntries = useMemo(() => Object.entries(item?.tags || {}), [item]);

  const activityColumns = [
    { key: "ts", header: t("act.time"), render: (row) => timeAgo(row.ts, locale) },
    { key: "operation", header: t("act.operation") },
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    { key: "level", header: t("act.level"), render: (row) => row.level },
    { key: "principal", header: t("act.principal"), render: (row) => <span className="text-small">{row.principal || "—"}</span> },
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

  if (loading) {
    return (
      <>
        <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("res.title"), href: "/resources" }]} />
        <div className="page">
          <LoadingBlock />
        </div>
      </>
    );
  }

  if (error || !item) {
    return (
      <>
        <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("res.title"), href: "/resources" }]} />
        <div className="page">
          <div className="card">
            <EmptyState
              icon="error"
              title={t("res.notFound")}
              action={
                <Link href="/resources" className="btn btn-sm">
                  {t("res.title")}
                </Link>
              }
            />
          </div>
        </div>
      </>
    );
  }

  const propertyItems = definition?.fields || [];

  return (
    <>
      <Breadcrumbs
        items={[
          { label: t("nav.home"), href: "/" },
          { label: t("res.title"), href: "/resources" },
          { label: item.resourceGroupName, href: `/resource-groups/${item.resourceGroupId}` },
          { label: item.name },
        ]}
      />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name={definition?.icon || "box"} color={definition?.color} size={48} />}
          title={item.name}
          subtitle={definition ? `${t(`type.${definition.key}`)} · ${item.type}` : item.type}
          actions={
            <>
              {isRunnable && !isWebApp ? (
                <>
                  <button
                    type="button"
                    className="btn"
                    disabled={!canWrite || !!busyAction || item.status === "Running"}
                    onClick={() => runAction("start")}
                  >
                    {busyAction === "start" ? <span className="spinner" /> : <Icon name="play" size={14} />}
                    {t("res.start")}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={!canWrite || !!busyAction || item.status === "Stopped"}
                    onClick={() => setStopOpen(true)}
                  >
                    {busyAction === "stop" || stopLoading ? <span className="spinner" /> : <Icon name="stop" size={14} />}
                    {t("res.stop")}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={!canWrite || !!busyAction || item.status === "Stopped"}
                    onClick={() => runAction("restart")}
                  >
                    {busyAction === "restart" ? <span className="spinner" /> : <Icon name="restart" size={14} />}
                    {t("res.restart")}
                  </button>
                  {isVm ? (
                    <button type="button" className="btn" onClick={() => setConnectOpen(true)}>
                      <Icon name="terminal" size={14} />
                      {t("res.connect")}
                    </button>
                  ) : null}
                </>
              ) : null}
              {isWebApp ? (
                <>
                  <button
                    type="button"
                    className="btn"
                    disabled={!canWrite || !!busyAction || item.status === "Running"}
                    onClick={() => runAction("start")}
                  >
                    {busyAction === "start" ? <span className="spinner" /> : <Icon name="play" size={14} />}
                    {t("res.start")}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={!canWrite || !!busyAction || item.status === "Stopped"}
                    onClick={() => runAction("stop")}
                  >
                    {busyAction === "stop" ? <span className="spinner" /> : <Icon name="stop" size={14} />}
                    {t("res.stop")}
                  </button>
                  <button
                    type="button"
                    className="btn"
                    disabled={!canWrite || !!busyAction || item.status === "Stopped"}
                    onClick={() => runAction("restart")}
                  >
                    {busyAction === "restart" ? <span className="spinner" /> : <Icon name="restart" size={14} />}
                    {t("res.restart")}
                  </button>
                  <button type="button" className="btn" onClick={openBrowse}>
                    <Icon name="external" size={14} />
                    {t("res.browse")}
                  </button>
                </>
              ) : null}
              {canWrite ? (
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setMoveTarget("");
                    setMoveError("");
                    setMoveOpen(true);
                  }}
                >
                  <Icon name="move" size={14} />
                  {t("move.button")}
                </button>
              ) : null}
              <button type="button" className="btn" onClick={exportTemplate}>
                <Icon name="download" size={14} />
                {t("res.exportTemplate")}
              </button>
              {canWrite ? (
                <button type="button" className="btn btn-outline-danger" onClick={() => setDeleting(true)}>
                  <Icon name="trash" size={14} />
                  {t("common.delete")}
                </button>
              ) : null}
            </>
          }
        >
          <div className="resource-subline">
            <StatusBadge status={item.status} />
            <span>{item.location}</span>
            <span>·</span>
            <span>{item.resourceGroupName}</span>
            <span>·</span>
            <span>{item.subscriptionName}</span>
            <span className="mono">{azureId}</span>
            <button type="button" className="btn btn-sm btn-ghost" onClick={copyId} title={t("common.copy")}>
              <Icon name="copy" size={12} />
            </button>
          </div>
        </PageHeader>

        {locks.length ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>
              {t("lock.banner", {
                list: locks.map((lock) => `${lock.name} (${lock.level} · ${lock.scopeLabel})`).join(", "),
              })}
            </span>
          </div>
        ) : null}

        <Tabs
          active={tab}
          onChange={setTab}
          tabs={[
            { id: "overview", label: t("common.overview"), icon: "dashboard" },
            ...(collections.length ? [{ id: "service", label: t("svc.tab"), icon: definition?.icon || "list" }] : []),
            { id: "properties", label: t("common.properties"), icon: "settings" },
            { id: "tags", label: t("common.tags"), icon: "tag", badge: tagEntries.length },
            { id: "alerts", label: t("common.alerts"), icon: "alertBell", badge: data?.alerts?.length || 0 },
            { id: "iam", label: t("common.accessControl"), icon: "users", badge: data?.assignments?.length || 0 },
            { id: "locks", label: t("lock.title"), icon: "lock", badge: locks.length },
            { id: "policy", label: t("pol.short"), icon: "policy", badge: nonCompliant || 0 },
            { id: "activity", label: t("common.activityLog"), icon: "list" },
          ]}
        />

        {tab === "overview" ? (
          <div className="grid grid-sidebar">
            <div className="stack">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="info" size={16} />
                    {t("res.essentials")}
                  </div>
                </div>
                <div className="card-body">
                  <InfoGrid
                    items={[
                      { label: t("common.name"), value: item.name },
                      { label: t("res.type"), value: definition ? t(`type.${definition.key}`) : item.type },
                      { label: t("common.status"), value: <StatusBadge status={item.status} /> },
                      { label: t("common.location"), value: item.location },
                      { label: t("common.subscription"), value: item.subscriptionName },
                      {
                        label: t("common.resourceGroup"),
                        value: <Link href={`/resource-groups/${item.resourceGroupId}`}>{item.resourceGroupName}</Link>,
                      },
                      { label: t("res.id"), value: azureId, mono: true, full: true },
                      { label: t("common.created"), value: formatDate(item.createdAt, locale) },
                      { label: t("res.lastUpdated"), value: timeAgo(item.updatedAt, locale) },
                      { label: t("res.cost"), value: formatCurrency(item.monthlyCost, locale) },
                      { label: t("common.tags"), value: tagEntries.length ? t("tags.count", { count: tagEntries.length }) : t("res.noTags") },
                      { label: t("common.role"), value: roleLabel(user?.role) },
                    ]}
                  />
                </div>
              </div>

              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="cpu" size={16} />
                    {t("res.metricsTitle")}
                  </div>
                  <span className="card-sub">{t("res.metricsNote")}</span>
                </div>
                <div className="card-body">
                  <div className="grid grid-2">
                    <div>
                      <MetricBar label={t("res.cpu")} value={metrics.cpu} tone={metrics.cpu > 75 ? "warning" : "success"} />
                      <MetricBar label={t("res.memory")} value={metrics.memory} tone={metrics.memory > 70 ? "warning" : "success"} />
                    </div>
                    <div>
                      <MetricBar label={t("res.network")} value={metrics.network} tone="success" />
                      <MetricBar label={t("res.disk")} value={metrics.disk} tone="success" />
                    </div>
                  </div>
                </div>
              </div>

              {definition && ["storage", "vnet", "nsg", "keyvault", "sql", "webapp"].includes(definition.key) ? (
                <div className="card">
                  <div className="card-header">
                    <div className="card-title">
                      <Icon name={definition.icon || "settings"} size={16} />
                      {t("res.servicePanel")}
                    </div>
                  </div>
                  <div className="card-body">
                    {definition.key === "nsg" ? (
                      <div className="table-wrap">
                        <table className="az-table">
                          <thead>
                            <tr>
                              <th>Priority</th>
                              <th>Name</th>
                              <th>Port</th>
                              <th>Action</th>
                            </tr>
                          </thead>
                          <tbody>
                            {nsgRulesOf(properties)
                              .filter((rule) => rule.direction !== "Outbound")
                              .sort((a, b) => Number(a.priority) - Number(b.priority))
                              .map((rule) => (
                                <tr key={`${rule.priority}-${rule.name}`}>
                                  <td className="mono">{rule.priority}</td>
                                  <td>{rule.name}</td>
                                  <td className="mono">{rule.port} / {rule.protocol} · {rule.source}</td>
                                  <td>{rule.access === "Deny" ? <span className="badge badge-danger">Deny</span> : <StatusBadge status="Active" />}</td>
                                </tr>
                              ))}
                            <tr>
                              <td className="mono">65500</td>
                              <td>DenyAllInBound</td>
                              <td className="mono">*</td>
                              <td><StatusBadge status="Failed" /></td>
                            </tr>
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <InfoGrid
                        items={
                          definition.key === "vnet"
                            ? [
                                { label: t("field.addressSpace"), value: properties.addressSpace || "10.0.0.0/16", mono: true },
                                { label: t("field.subnets"), value: String(Array.isArray(properties.subnetList) ? properties.subnetList.length : properties.subnets ?? 3) },
                                { label: t("svc.peerings"), value: String((properties.peerings || []).length) },
                                { label: t("field.dns"), value: properties.dns || "Azure provided" },
                                { label: "Reserved IPs / subnet", value: "5 (.0, .1, .2, .3, broadcast)" },
                              ]
                            : definition.key === "storage"
                              ? [
                                  { label: t("field.kind"), value: properties.kind || "StorageV2" },
                                  { label: t("field.replication"), value: properties.replication || "LRS" },
                                  { label: t("field.accessTier"), value: properties.accessTier || "Hot" },
                                  { label: "Blob Endpoint", value: `https://${item.name}.blob.core.windows.net`, mono: true },
                                ]
                              : definition.key === "keyvault"
                                ? [
                                    { label: t("field.skuName"), value: properties.skuName || "Standard" },
                                    { label: t("field.softDelete"), value: `${properties.softDelete ?? 90} d` },
                                    { label: t("field.purgeProtection"), value: properties.purgeProtection ? t("common.enabled") : t("common.disabled") },
                                    { label: "Vault URI", value: `https://${item.name}.vault.azure.net/`, mono: true },
                                  ]
                                : definition.key === "sql"
                                  ? [
                                      { label: t("field.database"), value: properties.database || "contosodb" },
                                      { label: t("field.edition"), value: properties.edition || "General Purpose" },
                                      { label: t("field.adminLogin"), value: properties.adminLogin || "sqladmin" },
                                      { label: "FQDN", value: `${item.name}.database.windows.net`, mono: true },
                                    ]
                                  : [
                                      { label: t("field.runtime"), value: properties.runtime || "Node 20 LTS" },
                                      { label: t("field.plan"), value: properties.plan || "asp-contoso-prod" },
                                      { label: t("field.httpsOnly"), value: properties.httpsOnly ? t("common.yes") : t("common.no") },
                                      { label: "Default Domain", value: `https://${item.name}.azurewebsites.net`, mono: true },
                                    ]
                        }
                      />
                    )}
                  </div>
                </div>
              ) : null}

              {(() => {
                const extra = definition ? overviewOf(definition.key, item) : null;
                if (!extra || !extra.length) return null;
                return (
                  <div className="card">
                    <div className="card-header">
                      <div className="card-title">
                        <Icon name={definition.icon || "link"} size={16} />
                        {t("svc.overviewExtra")}
                      </div>
                    </div>
                    <div className="card-body">
                      <InfoGrid items={extra.map((entry) => ({ label: lbl(entry.label, locale), value: entry.value, mono: entry.mono }))} />
                    </div>
                  </div>
                );
              })()}
            </div>

            <div className="stack">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="money" size={16} />
                    {t("res.cost")}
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

              {isVm ? (
                <div className="card">
                  <div className="card-header">
                    <div className="card-title">
                      <Icon name="vm" size={16} />
                      {t("res.vmConfig")}
                    </div>
                  </div>
                  <div className="card-body">
                    <InfoGrid
                      items={[
                        { label: t("field.size"), value: item.sku },
                        { label: t("field.os"), value: properties.os || "—" },
                        { label: t("res.username"), value: properties.adminUser || "—" },
                        { label: t("field.vnet"), value: properties.vnet || "—" },
                        { label: t("res.ipAddress"), value: properties.publicIp ? `20.${stableMetric(item.id, 10, 250)}.${stableMetric(item.name, 1, 250)}.14` : t("common.none") },
                        { label: t("res.publicIpEnabled"), value: properties.publicIp ? t("common.yes") : t("common.no") },
                      ]}
                    />
                    <div className="callout callout-info mt-16">
                      <span className="callout-icon">
                        <Icon name="info" size={16} />
                      </span>
                      <span>{t("res.deallocateWarning")}</span>
                    </div>
                  </div>
                </div>
              ) : null}

              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="link" size={16} />
                    {t("res.quickLinks")}
                  </div>
                </div>
                <div className="card-body" style={{ paddingTop: 8, paddingBottom: 8 }}>
                  <div className="health-row">
                    <Link href={`/activity-log?q=${encodeURIComponent(item.name)}`}>{t("common.activityLog")}</Link>
                    <Icon name="chevronRight" size={13} />
                  </div>
                  <div className="health-row">
                    <Link href={`/monitor/alerts?resourceId=${id}`}>{t("common.alerts")}</Link>
                    <Icon name="chevronRight" size={13} />
                  </div>
                  <div className="health-row">
                    <Link href={`/resources?resourceGroupId=${item.resourceGroupId}`}>{t("common.resourceGroup")}</Link>
                    <Icon name="chevronRight" size={13} />
                  </div>
                  <div className="health-row">
                    <Link href={`/resources?subscriptionId=${item.subscriptionId}`}>{t("common.subscription")}</Link>
                    <Icon name="chevronRight" size={13} />
                  </div>
                </div>
              </div>
            </div>
          </div>
        ) : null}

        {tab === "service" && collections.length ? (
          <div className="stack">
            <div className="card">
              <div className="service-cats" style={{ padding: "12px 14px" }}>
                {collections.map((collection) => {
                  const current = activeCollection || collections[0].key;
                  const count = Array.isArray(properties[collection.key]) ? properties[collection.key].length : 0;
                  return (
                    <button
                      key={collection.key}
                      type="button"
                      className={`pill-tab ${current === collection.key ? "active" : ""}`}
                      onClick={() => setActiveCollection(collection.key)}
                    >
                      {lbl(collection.l, locale)} ({count})
                    </button>
                  );
                })}
              </div>
              {collections
                .filter((collection) => collection.key === (activeCollection || collections[0].key))
                .map((collection) => (
                  <CollectionEditor
                    key={collection.key}
                    collection={collection}
                    rows={Array.isArray(item.properties?.[collection.key]) ? item.properties[collection.key] : []}
                    canWrite={canWrite}
                    onSave={(rows) => saveCollection(collection.key, rows)}
                    renderExtra={
                      collection.key === "subnetList"
                        ? (row) => (
                            <span className="text-small text-secondary" title={(() => { const r = cidrRange(row.prefix); return r ? `${r.firstUsable} – ${r.lastUsable}` : ""; })()}>
                              {t("svc.usableIps", { count: usableAzureIps(row.prefix) })}
                            </span>
                          )
                        : collection.key === "backendPools"
                          ? (row) =>
                              String(row.targets || "").trim() ? (
                                <span className="badge badge-success">{t("svc.healthy")}</span>
                              ) : (
                                <span className="badge badge-danger" title="502 Bad Gateway">{t("svc.unhealthy")}</span>
                              )
                          : null
                    }
                  />
                ))}
              {definition?.key === "nsg" ? <IpFlowVerify rules={nsgRulesOf(item.properties || {})} /> : null}
              {definition?.key === "nsg" ? (
                <div className="card-body" style={{ borderTop: "1px solid var(--border)" }}>
                  <div className="form-section-title mb-8">{t("svc.defaultRules")}</div>
                  <div className="table-wrap">
                    <table className="az-table">
                      <tbody>
                        {DEFAULT_NSG_RULES.map((rule) => (
                          <tr key={`${rule.direction}-${rule.name}`}>
                            <td className="mono">{rule.priority}</td>
                            <td>{rule.name}</td>
                            <td>{rule.direction}</td>
                            <td className="mono">{rule.source} → {rule.destination}</td>
                            <td>{rule.access === "Deny" ? <span className="badge badge-danger">Deny</span> : <span className="badge badge-success">Allow</span>}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}

        {tab === "locks" ? (
          <LocksPanel
            scope={`resource:${id}`}
            scopeLabel={item.name}
            locks={locks}
            canManage={canGovern}
            onChanged={reload}
          />
        ) : null}

        {tab === "policy" ? <PolicyStatusPanel policies={policies} /> : null}

        {tab === "properties" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="settings" size={16} />
                {t("res.propertiesTitle")}
              </div>
              {canWrite ? (
                <button type="button" className="btn btn-sm btn-primary" onClick={saveProperties} disabled={savingProperties}>
                  {savingProperties ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : <Icon name="save" size={13} />}
                  {t("res.saveProperties")}
                </button>
              ) : null}
            </div>
            <div className="card-body">
              <p className="text-small text-secondary mb-16">{t("res.propertiesDesc")}</p>
              {propertyItems.length ? (
                <div className="field-row">
                  {propertyItems.map((field) => (
                    <Field
                      key={field.key}
                      label={t(`field.${field.key}`) === `field.${field.key}` ? field.key : t(`field.${field.key}`)}
                    >
                      {field.kind === "select" ? (
                        <select
                          className="select"
                          value={properties[field.key] ?? ""}
                          disabled={!canWrite}
                          onChange={(event) => {
                            const val = event.target.value;
                            setProperties({ ...properties, [field.key]: val });
                            if (field.key === skuFieldOf(definition)) {
                              setSku(val);
                            } else if (definition?.key === "storage" && ["perf", "replication"].includes(field.key)) {
                              const next = { ...properties, [field.key]: val };
                              setSku(`${next.perf || "Standard"}_${next.replication || "LRS"}`);
                            }
                          }}
                        >
                          {field.options.map((option) => (
                            <option key={option} value={option}>
                              {option}
                            </option>
                          ))}
                        </select>
                      ) : field.kind === "toggle" ? (
                        <Toggle
                          checked={!!properties[field.key]}
                          disabled={!canWrite}
                          label={properties[field.key] ? t("common.enabled") : t("common.disabled")}
                          onChange={(next) => setProperties({ ...properties, [field.key]: next })}
                        />
                      ) : field.kind === "number" ? (
                        <input
                          type="number"
                          className="input"
                          value={properties[field.key] ?? ""}
                          disabled={!canWrite}
                          onChange={(event) =>
                            setProperties({ ...properties, [field.key]: Number(event.target.value) })
                          }
                        />
                      ) : (
                        <input
                          className="input"
                          value={properties[field.key] ?? ""}
                          disabled={!canWrite}
                          onChange={(event) => setProperties({ ...properties, [field.key]: event.target.value })}
                        />
                      )}
                    </Field>
                  ))}
                  <Field label={t("create.sku")} hint={t("create.skuHelp")}>
                    <input className="input" value={sku} disabled={!canWrite} onChange={(event) => setSku(event.target.value)} />
                  </Field>
                </div>
              ) : (
                <div className="text-secondary text-small">{t("common.noData")}</div>
              )}
            </div>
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
                <TagEditor value={item.tags} onChange={setTags} />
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

        {tab === "alerts" ? (
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="alertBell" size={16} />
                {t("common.alerts")}
              </div>
              {canMonitor ? (
                <button type="button" className="btn btn-sm btn-primary" onClick={openAlertCreate}>
                  <Icon name="plus" size={13} />
                  {t("res.addAlert")}
                </button>
              ) : null}
            </div>
            {(data?.alerts || []).length ? (
              <div className="table-wrap">
                <table className="az-table">
                  <thead>
                    <tr>
                      <th>{t("mon.alertName")}</th>
                      <th>{t("mon.severity")}</th>
                      <th>{t("mon.condition")}</th>
                      <th>{t("mon.status")}</th>
                      <th style={{ width: 120 }} />
                    </tr>
                  </thead>
                  <tbody>
                    {data.alerts.map((alert) => (
                      <tr key={alert.id}>
                        <td>
                          <span className="cell-main">{alert.name}</span>
                        </td>
                        <td>
                          <StatusBadge status={alert.severity} />
                        </td>
                        <td>
                          <span className="mono" style={{ fontSize: 11.5 }}>{alert.condition}</span>
                        </td>
                        <td>
                          <Toggle checked={alert.enabled} disabled={!canMonitor} onChange={() => toggleAlert(alert)} />
                        </td>
                        <td>
                          {canMonitor ? (
                            <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
                              <button type="button" className="btn btn-sm" title={t("common.edit")} onClick={() => openAlertEdit(alert)}>
                                <Icon name="pencil" size={13} />
                              </button>
                              <button
                                type="button"
                                className="btn btn-sm btn-outline-danger"
                                title={t("common.delete")}
                                onClick={() => setDeletingAlert(alert)}
                              >
                                <Icon name="trash" size={13} />
                              </button>
                            </div>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState
                icon="alertBell"
                title={t("res.noAlerts")}
                action={
                  canMonitor ? (
                    <button type="button" className="btn btn-primary btn-sm" onClick={openAlertCreate}>
                      {t("res.addAlert")}
                    </button>
                  ) : null
                }
              />
            )}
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
              <p className="text-small text-secondary">{t("res.iamDesc")}</p>
            </div>
            <DataTable
              columns={assignmentColumns}
              rows={data?.assignments || []}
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
              <Link href={`/activity-log?q=${encodeURIComponent(item.name)}`} className="btn btn-sm">
                <Icon name="external" size={13} />
                {t("common.viewAll")}
              </Link>
            </div>
            <DataTable
              columns={activityColumns}
              rows={data?.activity || []}
              rowKey={(row) => row.id}
              empty={<EmptyState icon="list" title={t("res.noActivity")} />}
            />
          </div>
        ) : null}
      </div>

      <Modal
        open={!!alertEditor}
        onClose={() => setAlertEditor(null)}
        title={alertEditor?.mode === "edit" ? t("mon.editAlert") : t("mon.newAlert")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setAlertEditor(null)} disabled={savingAlert}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submitAlert} disabled={savingAlert}>
              {savingAlert ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {alertEditor?.mode === "edit" ? t("common.save") : t("common.create")}
            </button>
          </>
        }
      >
        <Field label={t("mon.alertName")} required error={alertError}>
          <input
            className={`input ${alertError ? "invalid" : ""}`}
            value={alertForm.name}
            onChange={(event) => setAlertForm({ ...alertForm, name: event.target.value })}
            placeholder="alert-cpu-high"
            autoFocus
          />
        </Field>
        <div className="field-row">
          <Field label={t("mon.severity")}>
            <select
              className="select"
              value={alertForm.severity}
              onChange={(event) => setAlertForm({ ...alertForm, severity: event.target.value })}
            >
              {SEVERITIES.map((severity) => (
                <option key={severity} value={severity}>
                  {severity === "Sev1" ? t("mon.sev1") : severity === "Sev2" ? t("mon.sev2") : severity === "Sev3" ? t("mon.sev3") : t("mon.sev4")}
                </option>
              ))}
            </select>
          </Field>
          <Field label={t("mon.target")}>
            <input className="input" value={item.name} disabled />
          </Field>
        </div>
        <Field label={t("mon.condition")} required hint={t("mon.conditionHelp")}>
          <input
            className={`input ${alertError ? "invalid" : ""}`}
            value={alertForm.condition}
            onChange={(event) => setAlertForm({ ...alertForm, condition: event.target.value })}
            placeholder={t("mon.conditionHelp")}
          />
        </Field>
        <Field label={t("mon.status")} hint={t("mon.enabledHelp")}>
          <Toggle
            checked={alertForm.enabled}
            label={alertForm.enabled ? t("common.enabled") : t("common.disabled")}
            onChange={(next) => setAlertForm({ ...alertForm, enabled: next })}
          />
        </Field>
      </Modal>

      <Modal
        open={connectOpen}
        onClose={() => setConnectOpen(false)}
        title={t("res.connectTitle")}
        footer={
          <button type="button" className="btn" onClick={() => setConnectOpen(false)}>
            {t("common.close")}
          </button>
        }
      >
        <p className="text-small text-secondary mb-16">{t("res.connectDesc")}</p>
        <InfoGrid
          items={[
            { label: t("res.username"), value: properties.adminUser || "azureuser" },
            { label: t("res.ipAddress"), value: `20.${stableMetric(item.id, 10, 250)}.${stableMetric(item.name, 1, 250)}.14` },
            { label: t("field.os"), value: properties.os || "—" },
            { label: t("common.status"), value: <StatusBadge status={item.status} /> },
          ]}
        />
        <div className="row mt-16">
          {String(properties.os || "").toLowerCase().includes("windows") ? (
            <button type="button" className="btn" onClick={downloadRdp}>
              <Icon name="download" size={13} />
              {t("res.rdp")}
            </button>
          ) : null}
          <button
            type="button"
            className="btn"
            onClick={async () => {
              const copied = await copyText(`ssh ${properties.adminUser || "azureuser"}@${item.name}.${item.location}.cloudapp.azure.com`);
              if (copied) toast.push({ title: t("common.copied"), tone: "success" });
            }}
          >
            <Icon name="copy" size={13} />
            {t("res.ssh")}
          </button>
        </div>
        <div className="copy-line mt-16">
          ssh {properties.adminUser || "azureuser"}@{item.name}.{item.location}.cloudapp.azure.com
        </div>
      </Modal>

      <Modal
        open={webPreviewOpen}
        onClose={() => setWebPreviewOpen(false)}
        title={t("res.webPreviewTitle")}
        footer={
          <button type="button" className="btn" onClick={() => setWebPreviewOpen(false)}>
            {t("common.close")}
          </button>
        }
      >
        <p className="text-small text-secondary mb-16">{t("res.webPreviewDesc")}</p>
        <InfoGrid
          items={[
            { label: t("res.simulatedEndpoint"), value: `https://${item.name}.azurewebsites.net`, mono: true, full: true },
            { label: t("res.httpStatus"), value: item.status === "Running" ? "200 OK" : "503 Service Unavailable (Stopped)" },
            { label: t("field.runtime"), value: properties.runtime || "Node 20 LTS" },
            { label: t("field.httpsOnly"), value: properties.httpsOnly ? t("common.yes") : t("common.no") },
            { label: t("field.plan"), value: properties.plan || "asp-contoso-prod" },
          ]}
        />
        <div className={`callout ${item.status === "Running" ? "callout-info" : "callout-warning"} mt-16`}>
          <span className="callout-icon">
            <Icon name={item.status === "Running" ? "checkCircle" : "warning"} size={16} />
          </span>
          <span>
            {item.status === "Running"
              ? `GET https://${item.name}.azurewebsites.net/health → 200 OK (${stableMetric(item.id, 18, 55)} ms)`
              : `GET https://${item.name}.azurewebsites.net/health → 503 Site Stopped`}
          </span>
        </div>
      </Modal>

      <Modal
        open={moveOpen}
        onClose={() => setMoveOpen(false)}
        title={t("move.title")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setMoveOpen(false)} disabled={moving}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submitMove} disabled={moving || !moveTarget}>
              {moving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {t("move.confirm")}
            </button>
          </>
        }
      >
        <p className="text-small text-secondary mb-16">{t("move.desc")}</p>
        {moveError ? (
          <div className="callout callout-danger mb-16">
            <span className="callout-icon">
              <Icon name="error" size={15} />
            </span>
            <span>{moveError}</span>
          </div>
        ) : null}
        <Field label={t("move.source")}>
          <input className="input" value={`${item.subscriptionName} / ${item.resourceGroupName}`} disabled />
        </Field>
        <Field label={t("move.target")} required>
          <select className="select" value={moveTarget} onChange={(e) => setMoveTarget(e.target.value)}>
            <option value="">—</option>
            {(groupsData?.items || [])
              .filter((g) => g.id !== item.resourceGroupId)
              .map((g) => (
                <option key={g.id} value={g.id}>
                  {g.subscriptionName} / {g.name}
                </option>
              ))}
          </select>
        </Field>
        <div className="callout callout-info">
          <span className="callout-icon">
            <Icon name="info" size={15} />
          </span>
          <span>{t("move.note")}</span>
        </div>
      </Modal>

      <ConfirmDialog
        open={stopOpen}
        onClose={() => setStopOpen(false)}
        onConfirm={() => runAction("stop")}
        title={t("res.stopTitle")}
        message={t("res.stopDesc", { name: item.name })}
        confirmLabel={t("res.stop")}
        loading={busyAction === "stop" || stopLoading}
      />

      <ConfirmDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        onConfirm={confirmDelete}
        title={t("res.deleteTitle")}
        message={t("res.deleteDesc", { name: item.name })}
        confirmLabel={t("common.delete")}
        typeToConfirm={item.name}
        loading={deleteLoading}
      />

      <ConfirmDialog
        open={!!deletingAlert}
        onClose={() => setDeletingAlert(null)}
        onConfirm={confirmDeleteAlert}
        title={t("common.delete")}
        message={deletingAlert ? `${deletingAlert.name}` : ""}
        confirmLabel={t("common.delete")}
        loading={deleteAlertLoading}
      />
    </>
  );
}
