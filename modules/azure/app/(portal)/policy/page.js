"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Icon, ServiceIcon } from "@/components/Icon";
import { Breadcrumbs, ConfirmDialog, DataTable, EmptyState, Field, Modal, PageHeader, Progress, Tabs, Toggle } from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { lbl } from "@/components/Governance";

const EFFECT_TONE = { Deny: "badge-danger", Audit: "badge-info", Modify: "badge-purple" };

export default function PolicyPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "governance");
  const { data, loading, reload } = useApi("/api/policy");
  const { data: subsData } = useApi("/api/subscriptions");
  const { data: groupsData } = useApi("/api/resource-groups");

  const [tab, setTab] = useState("compliance");
  const [editor, setEditor] = useState(null);
  const [form, setForm] = useState({});
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [defQuery, setDefQuery] = useState("");

  const definitions = data?.definitions || [];
  const assignments = data?.assignments || [];
  const nonCompliant = data?.nonCompliant || [];
  const summary = data?.summary || { compliancePct: 100, resourcesEvaluated: 0, nonCompliantResources: 0, assignments: 0 };
  const defById = useMemo(() => Object.fromEntries(definitions.map((d) => [d.id, d])), [definitions]);

  const scopes = useMemo(() => {
    const list = [{ value: "tenant", label: "Tenant Root Group" }];
    for (const s of subsData?.items || []) list.push({ value: `subscription:${s.id}`, label: `${t("common.subscription")}: ${s.name}` });
    for (const g of groupsData?.items || []) list.push({ value: `rg:${g.id}`, label: `${t("common.resourceGroup")}: ${g.name}` });
    return list;
  }, [subsData, groupsData, t]);

  const openAssign = (definition) => {
    const params = {};
    for (const p of definition.params) params[p.key] = p.default;
    setForm({ policyId: definition.id, name: lbl(definition.name, locale), scope: "tenant", effect: definition.defaultEffect, parameters: params });
    setFormError("");
    setEditor({ definition });
  };

  const submit = async () => {
    setSaving(true);
    setFormError("");
    try {
      await apiFetch("/api/policy", { method: "POST", body: JSON.stringify(form) });
      toast.push({ title: t("pol.assigned"), tone: "success" });
      setEditor(null);
      setTab("assignments");
      reload();
    } catch (err) {
      setFormError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const patch = async (row, body) => {
    try {
      await apiFetch(`/api/policy/${row.id}`, { method: "PATCH", body: JSON.stringify(body) });
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    }
  };

  const confirmDelete = async () => {
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/policy/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("pol.unassigned"), tone: "success" });
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteLoading(false);
    }
  };

  const assignmentColumns = [
    {
      key: "name",
      header: t("pol.assignment"),
      render: (row) => (
        <span>
          <span className="cell-main">{row.name}</span>
          <span className="cell-sub">{lbl(defById[row.policyId]?.name, locale)}</span>
        </span>
      ),
    },
    { key: "scopeLabel", header: t("id.scope") },
    {
      key: "effect",
      header: t("pol.effect"),
      render: (row) =>
        canWrite ? (
          <select className="select" style={{ minWidth: 100 }} value={row.effect} onChange={(e) => patch(row, { effect: e.target.value })}>
            {(defById[row.policyId]?.effects || [row.effect]).map((effect) => (
              <option key={effect}>{effect}</option>
            ))}
          </select>
        ) : (
          <span className={`badge ${EFFECT_TONE[row.effect] || ""}`}>{row.effect}</span>
        ),
    },
    {
      key: "parameters",
      header: t("pol.parameters"),
      render: (row) => (
        <span className="mono" style={{ fontSize: 11 }}>
          {Object.entries(row.parameters || {}).map(([k, v]) => `${k}=${v}`).join("; ") || "—"}
        </span>
      ),
    },
    {
      key: "compliancePct",
      header: t("pol.compliance"),
      width: 170,
      render: (row) =>
        row.enabled ? (
          <div>
            <Progress value={row.compliancePct} max={100} tone={row.compliancePct === 100 ? "success" : row.compliancePct >= 70 ? "warning" : "danger"} />
            <span className="cell-sub">
              {row.compliancePct}% · {t("pol.nonCompliantCount", { count: row.nonCompliant })}
            </span>
          </div>
        ) : (
          <span className="badge">{t("common.disabled")}</span>
        ),
    },
    {
      key: "enabled",
      header: t("pol.enforcement"),
      render: (row) => <Toggle checked={row.enabled} disabled={!canWrite} onChange={(next) => patch(row, { enabled: next })} />,
    },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 60,
      render: (row) =>
        canWrite ? (
          <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => setDeleting(row)} title={t("common.delete")}>
            <Icon name="trash" size={13} />
          </button>
        ) : null,
    },
  ];

  const nonCompliantColumns = [
    {
      key: "resourceName",
      header: t("common.resource"),
      render: (row) => (
        <Link href={`/resources/${row.resourceId}`}>
          {row.resourceName}
          <span className="cell-sub">{row.resourceGroupName}</span>
        </Link>
      ),
    },
    { key: "resourceType", header: t("res.type"), render: (row) => <span className="mono" style={{ fontSize: 11 }}>{row.resourceType}</span> },
    { key: "assignmentName", header: t("pol.assignment") },
    { key: "effect", header: t("pol.effect"), render: (row) => <span className={`badge ${EFFECT_TONE[row.effect] || ""}`}>{row.effect}</span> },
    { key: "reason", header: t("pol.reason"), render: (row) => <span className="text-small">{lbl(row.reason, locale)}</span> },
  ];

  const filteredDefs = definitions.filter((d) => {
    const q = defQuery.trim().toLowerCase();
    return !q || `${lbl(d.name, locale)} ${d.category} ${d.id}`.toLowerCase().includes(q);
  });

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("pol.title") }]} />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name="policy" color="#5c2d91" size={46} />}
          title={t("pol.title")}
          subtitle={t("pol.subtitle")}
          actions={
            <button type="button" className="btn" onClick={reload}>
              <Icon name="refresh" size={14} />
              {t("pol.reevaluate")}
            </button>
          }
        />

        <div className="grid grid-4 mb-16">
          <div className="stat-card">
            <ServiceIcon name="policy" color={summary.compliancePct === 100 ? "#107c10" : "#d13438"} size={38} />
            <span>
              <span className="stat-label">{t("pol.overall")}</span>
              <div className="stat-value">{summary.compliancePct}%</div>
              <div className="stat-note">{t("pol.overallNote")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="box" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("pol.evaluated")}</span>
              <div className="stat-value">{summary.resourcesEvaluated}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="warning" color="#d13438" size={38} />
            <span>
              <span className="stat-label">{t("pol.nonCompliantResources")}</span>
              <div className="stat-value">{summary.nonCompliantResources}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="list" color="#5c2d91" size={38} />
            <span>
              <span className="stat-label">{t("pol.assignments")}</span>
              <div className="stat-value">{summary.assignments}</div>
            </span>
          </div>
        </div>

        {!canWrite ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>{t("pol.noPermission")}</span>
          </div>
        ) : null}

        <Tabs
          active={tab}
          onChange={setTab}
          tabs={[
            { id: "compliance", label: t("pol.compliance"), icon: "checkCircle", badge: nonCompliant.length },
            { id: "assignments", label: t("pol.assignments"), icon: "list", badge: assignments.length },
            { id: "definitions", label: t("pol.definitions"), icon: "file", badge: definitions.length },
          ]}
        />

        {tab === "compliance" ? (
          <div className="card">
            <div className="card-body" style={{ padding: "12px 18px" }}>
              <p className="text-small text-secondary">{t("pol.complianceDesc")}</p>
            </div>
            <DataTable
              columns={nonCompliantColumns}
              rows={nonCompliant}
              loading={loading}
              rowKey={(row) => `${row.assignmentId}-${row.resourceId}`}
              empty={<EmptyState icon="checkCircle" title={t("pol.allCompliant")} />}
            />
          </div>
        ) : null}

        {tab === "assignments" ? (
          <div className="card">
            <DataTable
              columns={assignmentColumns}
              rows={assignments}
              loading={loading}
              rowKey={(row) => row.id}
              empty={<EmptyState icon="policy" title={t("pol.noAssignments")} />}
            />
          </div>
        ) : null}

        {tab === "definitions" ? (
          <div className="card">
            <div className="toolbar">
              <input className="input" style={{ maxWidth: 320 }} placeholder={t("common.searchPlaceholder")} value={defQuery} onChange={(e) => setDefQuery(e.target.value)} />
              <span className="spacer" />
              <span className="text-small text-secondary">{t("pol.builtIn")}</span>
            </div>
            <DataTable
              columns={[
                {
                  key: "name",
                  header: t("pol.definition"),
                  render: (row) => (
                    <span>
                      <span className="cell-main">{lbl(row.name, locale)}</span>
                      <span className="cell-sub">{lbl(row.description, locale)}</span>
                    </span>
                  ),
                  sortValue: (row) => lbl(row.name, locale),
                },
                { key: "category", header: t("pol.category") },
                { key: "effects", header: t("pol.effects"), render: (row) => row.effects.join(", ") },
                {
                  key: "actions",
                  header: "",
                  sortable: false,
                  width: 110,
                  render: (row) =>
                    canWrite ? (
                      <button type="button" className="btn btn-sm btn-primary" onClick={() => openAssign(row)}>
                        {t("pol.assign")}
                      </button>
                    ) : null,
                },
              ]}
              rows={filteredDefs}
              rowKey={(row) => row.id}
            />
          </div>
        ) : null}
      </div>

      <Modal
        open={!!editor}
        onClose={() => setEditor(null)}
        title={t("pol.assignTitle")}
        wide
        footer={
          <>
            <button type="button" className="btn" onClick={() => setEditor(null)} disabled={saving}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submit} disabled={saving}>
              {saving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {t("pol.assign")}
            </button>
          </>
        }
      >
        {editor ? (
          <>
            <div className="callout callout-info mb-16">
              <span className="callout-icon">
                <Icon name="info" size={15} />
              </span>
              <span>
                <strong>{lbl(editor.definition.name, locale)}</strong> — {lbl(editor.definition.description, locale)}
              </span>
            </div>
            {formError ? (
              <div className="callout callout-danger mb-16">
                <span className="callout-icon">
                  <Icon name="error" size={15} />
                </span>
                <span>{formError}</span>
              </div>
            ) : null}
            <Field label={t("pol.assignmentName")} required>
              <input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </Field>
            <div className="field-row">
              <Field label={t("id.scope")} hint={t("pol.scopeHelp")}>
                <select className="select" value={form.scope} onChange={(e) => setForm({ ...form, scope: e.target.value })}>
                  {scopes.map((scope) => (
                    <option key={scope.value} value={scope.value}>
                      {scope.label}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label={t("pol.effect")} hint={t(`pol.effectHelp${form.effect}`)}>
                <select className="select" value={form.effect} onChange={(e) => setForm({ ...form, effect: e.target.value })}>
                  {editor.definition.effects.map((effect) => (
                    <option key={effect}>{effect}</option>
                  ))}
                </select>
              </Field>
            </div>
            {editor.definition.params.map((param) => (
              <Field key={param.key} label={lbl(param.label, locale)} hint={param.kind === "list" ? t("pol.listHelp") : undefined}>
                <input
                  className="input"
                  value={form.parameters?.[param.key] ?? ""}
                  onChange={(e) => setForm({ ...form, parameters: { ...form.parameters, [param.key]: e.target.value } })}
                />
              </Field>
            ))}
          </>
        ) : null}
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("pol.unassign")}
        message={deleting ? deleting.name : ""}
        confirmLabel={t("common.delete")}
        loading={deleteLoading}
      />
    </>
  );
}
