"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import { Breadcrumbs, DataTable, EmptyState, Field, Modal, PageHeader, StatusBadge, Tabs } from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, downloadFile, errorText, useApi } from "@/lib/client";
import { timeAgo } from "@/lib/format";
import { lbl } from "@/components/Governance";

const CHANGE_STYLE = {
  Create: { tone: "badge-success", symbol: "+" },
  Modify: { tone: "badge-purple", symbol: "~" },
  Delete: { tone: "badge-danger", symbol: "-" },
  NoChange: { tone: "", symbol: "=" },
  Ignore: { tone: "", symbol: "*" },
  Error: { tone: "badge-danger", symbol: "!" },
};

function templateParams(text) {
  try {
    const parsed = JSON.parse(text);
    return Object.entries(parsed.parameters || {}).map(([name, def]) => ({ name, ...def }));
  } catch {
    return [];
  }
}

function ChangeList({ changes, t }) {
  if (!changes?.length) return <div className="text-secondary text-small">{t("common.noData")}</div>;
  return (
    <div className="stack" style={{ gap: 6 }}>
      {changes.map((change, index) => {
        const style = CHANGE_STYLE[change.changeType] || CHANGE_STYLE.NoChange;
        return (
          <div key={`${change.name}-${index}`} className="whatif-row">
            <span className={`badge ${style.tone}`} style={{ minWidth: 86, justifyContent: "center" }}>
              {style.symbol} {change.changeType}
            </span>
            <span className="mono" style={{ fontSize: 12 }}>
              {change.type}/<b>{change.name}</b>
            </span>
            {change.message ? <span className="text-small" style={{ color: "var(--danger)" }}>{change.message}</span> : null}
            {change.delta?.length ? (
              <div className="whatif-delta">
                {change.delta.map((d) => (
                  <div key={d.path} className="mono">
                    ~ {d.path}: {JSON.stringify(d.before) ?? "null"} → {JSON.stringify(d.after)}
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}

export default function DeploymentsPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const searchParams = useSearchParams();
  const router = useRouter();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");
  const initialRg = searchParams.get("resourceGroupId") || "";
  const selectedId = searchParams.get("id");

  const { data, loading, reload } = useApi("/api/deployments");
  const { data: groupsData } = useApi("/api/resource-groups");
  const { data: detailData } = useApi(selectedId ? `/api/deployments/${selectedId}` : null, { enabled: !!selectedId });

  const templates = data?.templates || [];
  const groups = groupsData?.items || [];

  const [tab, setTab] = useState(initialRg ? "deploy" : "history");
  const [form, setForm] = useState({ resourceGroupId: initialRg, name: "", mode: "Incremental", templateId: "storage" });
  const [templateText, setTemplateText] = useState("");
  const [params, setParams] = useState({});
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!templateText && templates.length) {
      setTemplateText(JSON.stringify(templates[0].template, null, 2));
    }
  }, [templates, templateText]);

  useEffect(() => {
    if (!form.resourceGroupId && groups.length) setForm((f) => ({ ...f, resourceGroupId: groups[0].id }));
  }, [groups, form.resourceGroupId]);

  const paramDefs = useMemo(() => templateParams(templateText), [templateText]);

  const loadTemplate = (templateId) => {
    const tpl = templates.find((x) => x.id === templateId);
    setForm({ ...form, templateId });
    if (tpl) setTemplateText(JSON.stringify(tpl.template, null, 2));
    setParams({});
    setResult(null);
    setError("");
  };

  const run = async (whatIf) => {
    setBusy(whatIf ? "whatif" : "deploy");
    setError("");
    if (!whatIf) setResult(null);
    try {
      const cleanParams = {};
      for (const def of paramDefs) if (params[def.name] !== undefined && params[def.name] !== "") cleanParams[def.name] = params[def.name];
      const res = await apiFetch("/api/deployments", {
        method: "POST",
        body: JSON.stringify({
          resourceGroupId: form.resourceGroupId,
          name: form.name.trim() || `${form.templateId || "custom"}-${Date.now().toString(36)}`,
          mode: form.mode,
          template: templateText,
          parameters: cleanParams,
          whatIf,
        }),
      });
      if (whatIf) setResult({ kind: "whatif", ...res });
      else {
        setResult({ kind: "deployed", ...res.item });
        toast.push({ title: t("dep.succeeded"), message: res.item.name, tone: "success" });
        reload();
      }
    } catch (err) {
      setError(errorText(t, err, locale));
      if (err.details?.problems) setResult({ kind: "failed", problems: err.details.problems });
      if (!whatIf) reload();
    } finally {
      setBusy("");
    }
  };

  const historyRows = useMemo(
    () => (data?.items || []).filter((row) => !initialRg || row.resourceGroupId === initialRg),
    [data, initialRg]
  );

  const columns = [
    {
      key: "name",
      header: t("dep.name"),
      render: (row) => (
        <Link href={`/deployments?id=${row.id}`} className="cell-main">
          <Icon name="rocket" size={14} />
          {row.name}
        </Link>
      ),
    },
    { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
    { key: "resourceGroupName", header: t("common.resourceGroup"), render: (row) => <Link href={`/resource-groups/${row.resourceGroupId}`}>{row.resourceGroupName}</Link> },
    { key: "mode", header: t("dep.mode") },
    { key: "resourceCount", header: t("dep.resources") },
    { key: "durationMs", header: t("dep.duration"), render: (row) => `${Math.round(row.durationMs / 1000)} s` },
    { key: "createdAt", header: t("common.created"), render: (row) => timeAgo(row.createdAt, locale) },
    { key: "principal", header: t("act.principal"), render: (row) => <span className="text-small">{row.principal}</span> },
  ];

  const detail = detailData?.item;

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("dep.title") }]} />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name="rocket" color="#0078d4" size={46} />}
          title={t("dep.title")}
          subtitle={t("dep.subtitle")}
          actions={
            canWrite ? (
              <button type="button" className="btn btn-primary" onClick={() => setTab("deploy")}>
                <Icon name="plus" size={14} />
                {t("dep.deployTemplate")}
              </button>
            ) : null
          }
        />

        <Tabs
          active={tab}
          onChange={setTab}
          tabs={[
            { id: "history", label: t("dep.history"), icon: "list", badge: historyRows.length },
            { id: "deploy", label: t("dep.deployTemplate"), icon: "rocket" },
          ]}
        />

        {tab === "history" ? (
          <div className="card">
            {initialRg ? (
              <div className="toolbar">
                <span className="text-small text-secondary">{t("dep.filteredBy", { rg: groups.find((g) => g.id === initialRg)?.name || initialRg })}</span>
                <span className="spacer" />
                <Link href="/deployments" className="btn btn-sm">
                  {t("common.clear")}
                </Link>
              </div>
            ) : null}
            <DataTable columns={columns} rows={historyRows} loading={loading} rowKey={(row) => row.id} empty={<EmptyState icon="rocket" title={t("dep.none")} />} />
          </div>
        ) : null}

        {tab === "deploy" ? (
          <div className="grid grid-sidebar">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="file" size={16} />
                  {t("dep.template")}
                </div>
                <select className="select" style={{ maxWidth: 300 }} value={form.templateId} onChange={(e) => loadTemplate(e.target.value)}>
                  {templates.map((tpl) => (
                    <option key={tpl.id} value={tpl.id}>
                      {lbl(tpl.name, locale)}
                    </option>
                  ))}
                  <option value="custom">{t("dep.custom")}</option>
                </select>
              </div>
              <div className="card-body">
                <textarea
                  className="textarea mono"
                  spellCheck={false}
                  style={{ minHeight: 420, fontSize: 12, lineHeight: 1.5 }}
                  value={templateText}
                  onChange={(e) => {
                    setTemplateText(e.target.value);
                    setForm((f) => ({ ...f, templateId: "custom" }));
                  }}
                />
                <div className="text-small text-secondary mt-8">{t("dep.supported")}</div>
              </div>
            </div>

            <div className="stack">
              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    <Icon name="settings" size={16} />
                    {t("dep.basics")}
                  </div>
                </div>
                <div className="card-body">
                  <Field label={t("common.resourceGroup")} required>
                    <select className="select" value={form.resourceGroupId} onChange={(e) => setForm({ ...form, resourceGroupId: e.target.value })}>
                      {groups.map((g) => (
                        <option key={g.id} value={g.id}>
                          {g.subscriptionName} / {g.name} ({g.location})
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label={t("dep.name")}>
                    <input className="input" value={form.name} placeholder="deploy-storage-01" onChange={(e) => setForm({ ...form, name: e.target.value })} />
                  </Field>
                  <Field label={t("dep.mode")} hint={form.mode === "Complete" ? t("dep.completeHelp") : t("dep.incrementalHelp")}>
                    <select className="select" value={form.mode} onChange={(e) => setForm({ ...form, mode: e.target.value })}>
                      <option value="Incremental">Incremental</option>
                      <option value="Complete">Complete</option>
                    </select>
                  </Field>
                  {paramDefs.length ? <div className="form-section-title mb-8">{t("dep.parameters")}</div> : null}
                  {paramDefs.map((def) => (
                    <Field key={def.name} label={`${def.name} (${def.type})`} hint={def.allowedValues ? `allowedValues: ${def.allowedValues.join(", ")}` : `default: ${JSON.stringify(def.defaultValue)}`}>
                      {def.allowedValues ? (
                        <select className="select" value={params[def.name] ?? def.defaultValue ?? ""} onChange={(e) => setParams({ ...params, [def.name]: e.target.value })}>
                          {def.allowedValues.map((v) => (
                            <option key={v}>{v}</option>
                          ))}
                        </select>
                      ) : (
                        <input className="input" value={params[def.name] ?? ""} placeholder={String(def.defaultValue ?? "")} onChange={(e) => setParams({ ...params, [def.name]: e.target.value })} />
                      )}
                    </Field>
                  ))}
                  <div className="row mt-16">
                    <button type="button" className="btn" disabled={!!busy || !canWrite} onClick={() => run(true)}>
                      {busy === "whatif" ? <span className="spinner" /> : <Icon name="eye" size={14} />}
                      {t("dep.whatIf")}
                    </button>
                    <button type="button" className="btn btn-primary" disabled={!!busy || !canWrite} onClick={() => run(false)}>
                      {busy === "deploy" ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : <Icon name="rocket" size={14} />}
                      {t("dep.deploy")}
                    </button>
                  </div>
                  {!canWrite ? <div className="text-small text-secondary mt-8">{t("errors.forbidden")}</div> : null}
                </div>
              </div>

              {error ? (
                <div className="callout callout-danger">
                  <span className="callout-icon">
                    <Icon name="error" size={16} />
                  </span>
                  <span>{error}</span>
                </div>
              ) : null}

              {result ? (
                <div className="card">
                  <div className="card-header">
                    <div className="card-title">
                      <Icon name={result.kind === "deployed" ? "checkCircle" : result.kind === "failed" ? "error" : "eye"} size={16} />
                      {result.kind === "deployed" ? t("dep.succeeded") : result.kind === "failed" ? t("dep.failed") : t("dep.whatIfResult")}
                    </div>
                  </div>
                  <div className="card-body">
                    {result.problems?.length ? (
                      <div className="stack mb-16" style={{ gap: 6 }}>
                        {result.problems.map((p, i) => (
                          <div key={i} className="callout callout-danger">
                            <span className="callout-icon">
                              <Icon name="error" size={14} />
                            </span>
                            <span>
                              <b>{p.code}</b>: {lbl(p.message, locale)}
                            </span>
                          </div>
                        ))}
                      </div>
                    ) : null}
                    {result.changes ? <ChangeList changes={result.changes} t={t} /> : null}
                    {result.unsupported?.length ? (
                      <div className="text-small text-secondary mt-8">
                        {t("dep.unsupported")}: {result.unsupported.join(", ")}
                      </div>
                    ) : null}
                    {result.outputs && Object.keys(result.outputs).length ? (
                      <>
                        <div className="form-section-title mt-16 mb-8">{t("dep.outputs")}</div>
                        {Object.entries(result.outputs).map(([k, v]) => (
                          <div key={k} className="copy-line">
                            {k} = {String(v.value)}
                          </div>
                        ))}
                      </>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        ) : null}
      </div>

      <Modal
        open={!!selectedId && !!detail}
        onClose={() => router.push("/deployments")}
        title={detail ? `${t("dep.title")} · ${detail.name}` : ""}
        wide
        footer={
          detail ? (
            <>
              <button
                type="button"
                className="btn"
                onClick={() => downloadFile(`${detail.name}.json`, JSON.stringify(detail.template, null, 2), "application/json")}
              >
                <Icon name="download" size={13} />
                {t("dep.downloadTemplate")}
              </button>
              <Link href="/deployments" className="btn btn-primary">
                {t("common.close")}
              </Link>
            </>
          ) : null
        }
      >
        {detail ? (
          <>
            <div className="row mb-16">
              <StatusBadge status={detail.status} />
              <span className="text-small text-secondary">
                {detail.resourceGroupName} · {detail.mode} · {Math.round(detail.durationMs / 1000)} s · {detail.principal}
              </span>
            </div>
            {Array.isArray(detail.error)
              ? detail.error.map((p, i) => (
                  <div key={i} className="callout callout-danger mb-8">
                    <span className="callout-icon">
                      <Icon name="error" size={14} />
                    </span>
                    <span>
                      <b>{p.code}</b>: {lbl(p.message, locale)}
                    </span>
                  </div>
                ))
              : null}
            <div className="form-section-title mb-8">{t("dep.changes")}</div>
            <ChangeList changes={detail.changes} t={t} />
            {Object.keys(detail.outputs || {}).length ? (
              <>
                <div className="form-section-title mt-16 mb-8">{t("dep.outputs")}</div>
                {Object.entries(detail.outputs).map(([k, v]) => (
                  <div key={k} className="copy-line">
                    {k} = {String(v.value)}
                  </div>
                ))}
              </>
            ) : null}
          </>
        ) : null}
      </Modal>
    </>
  );
}
