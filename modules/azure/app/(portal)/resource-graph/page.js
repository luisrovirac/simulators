"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Icon, ServiceIcon } from "@/components/Icon";
import { Breadcrumbs, EmptyState, PageHeader } from "@/components/Ui";
import { useI18n } from "@/app/providers";
import { downloadFile, useApi } from "@/lib/client";
import { fileToCsv } from "@/lib/format";
import { runKql } from "@/lib/kql";
import { getType } from "@/lib/catalog";

const SAMPLES = [
  { es: "Contar recursos por tipo", en: "Count resources by type", q: "Resources\n| summarize count() by type\n| order by count_ desc" },
  {
    es: "VM con IP pública",
    en: "VMs with a public IP",
    q: "Resources\n| where type =~ 'microsoft.compute/virtualmachines'\n| where properties.publicIp == true\n| project name, resourceGroup, location, size = tostring(properties.size)",
  },
  { es: "Recursos sin etiqueta env", en: "Resources without env tag", q: "Resources\n| where isempty(tags.env)\n| project name, type, resourceGroup" },
  {
    es: "Storage sin redundancia geográfica",
    en: "Storage without geo redundancy",
    q: "Resources\n| where type =~ 'microsoft.storage/storageaccounts'\n| where properties.replication in~ ('LRS', 'ZRS')\n| project name, replication = tostring(properties.replication), tags.env",
  },
  { es: "Recursos por región", en: "Resources by region", q: "Resources\n| summarize total = count() by location\n| order by total desc" },
  { es: "VM detenidas", en: "Stopped VMs", q: "Resources\n| where type =~ 'microsoft.compute/virtualmachines' and status == 'Stopped'\n| project name, resourceGroup, sku" },
  { es: "Grupos de recursos y suscripciones", en: "Resource groups and subscriptions", q: "ResourceContainers\n| project name, type, location, subscriptionId" },
  { es: "Top 5 recursos más caros", en: "Top 5 most expensive resources", q: "Resources\n| top 5 by monthlyCost desc\n| project name, type, monthlyCost" },
];

function display(value) {
  if (value == null) return "";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export default function ResourceGraphPage() {
  const { t, locale } = useI18n();
  const { data: resData, loading } = useApi("/api/resources");
  const { data: rgData } = useApi("/api/resource-groups");
  const { data: subData } = useApi("/api/subscriptions");
  const [query, setQuery] = useState(SAMPLES[0].q);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [elapsed, setElapsed] = useState(0);

  const tables = useMemo(() => {
    const resources = (resData?.items || []).map((r) => {
      const def = getType(r.type);
      return {
        id: `/subscriptions/${r.subscriptionId}/resourceGroups/${r.resourceGroupName}/providers/${def?.armType || r.type}/${r.name}`,
        name: r.name,
        type: String(def?.armType || r.type).toLowerCase(),
        kind: def?.armKind || "",
        location: r.location,
        resourceGroup: r.resourceGroupName,
        subscriptionId: r.subscriptionId,
        subscriptionName: r.subscriptionName,
        sku: r.sku,
        status: r.status,
        monthlyCost: r.monthlyCost,
        tags: r.tags || {},
        properties: r.properties || {},
        _id: r.id,
      };
    });
    const containers = [
      ...(rgData?.items || []).map((g) => ({
        id: `/subscriptions/${g.subscriptionId}/resourceGroups/${g.name}`,
        name: g.name,
        type: "microsoft.resources/subscriptions/resourcegroups",
        location: g.location,
        subscriptionId: g.subscriptionId,
        tags: g.tags || {},
        properties: { provisioningState: "Succeeded" },
      })),
      ...(subData?.items || []).map((s) => ({
        id: `/subscriptions/${s.id}`,
        name: s.name,
        type: "microsoft.resources/subscriptions",
        location: "",
        subscriptionId: s.id,
        tags: {},
        properties: { state: s.state, offer: s.offer },
      })),
    ];
    return { Resources: resources, ResourceContainers: containers };
  }, [resData, rgData, subData]);

  const run = () => {
    const started = performance.now();
    try {
      setResult(runKql(query, tables));
      setError("");
    } catch (err) {
      setResult(null);
      setError(err.message);
    }
    setElapsed(Math.max(1, Math.round(performance.now() - started)));
  };

  const exportCsv = () => {
    if (!result) return;
    downloadFile("resource-graph.csv", fileToCsv([result.columns, ...result.rows.map((row) => result.columns.map((c) => display(row[c])))]), "text/csv;charset=utf-8");
  };

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("rgx.title") }]} />
      <div className="page">
        <PageHeader icon={<ServiceIcon name="graph" color="#0078d4" size={46} />} title={t("rgx.title")} subtitle={t("rgx.subtitle")} />

        <div className="grid grid-sidebar mb-16">
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="terminal" size={16} />
                {t("rgx.query")}
              </div>
              <div className="row">
                <button type="button" className="btn btn-primary btn-sm" onClick={run} disabled={loading}>
                  <Icon name="play" size={13} />
                  {t("rgx.run")}
                </button>
              </div>
            </div>
            <div className="card-body">
              <textarea
                className="textarea kql-editor"
                spellCheck={false}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
                    e.preventDefault();
                    run();
                  }
                  if (e.shiftKey && e.key === "Enter") {
                    e.preventDefault();
                    run();
                  }
                }}
              />
              <div className="text-small text-secondary mt-8">{t("rgx.help")}</div>
            </div>
          </div>
          <div className="card">
            <div className="card-header">
              <div className="card-title">
                <Icon name="list" size={16} />
                {t("rgx.samples")}
              </div>
            </div>
            <div className="card-body" style={{ paddingTop: 6, paddingBottom: 6 }}>
              {SAMPLES.map((sample) => (
                <div className="health-row" key={sample.q}>
                  <button type="button" className="link-btn" style={{ textAlign: "left" }} onClick={() => setQuery(sample.q)}>
                    {locale === "en" ? sample.en : sample.es}
                  </button>
                  <Icon name="chevronRight" size={13} />
                </div>
              ))}
            </div>
          </div>
        </div>

        {error ? (
          <div className="callout callout-danger mb-16">
            <span className="callout-icon">
              <Icon name="error" size={16} />
            </span>
            <span className="mono">{error}</span>
          </div>
        ) : null}

        <div className="card">
          <div className="toolbar">
            <span className="card-title" style={{ fontSize: 14 }}>
              <Icon name="grid" size={15} />
              {t("rgx.results")}
            </span>
            {result ? <span className="text-small text-secondary">{t("rgx.stats", { count: result.rows.length, ms: elapsed })}</span> : null}
            <span className="spacer" />
            <button type="button" className="btn btn-sm" disabled={!result} onClick={exportCsv}>
              <Icon name="download" size={13} />
              CSV
            </button>
          </div>
          {result ? (
            result.rows.length ? (
              <div className="table-wrap">
                <table className="az-table">
                  <thead>
                    <tr>
                      {result.columns.map((c) => (
                        <th key={c}>{c}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {result.rows.slice(0, 500).map((row, i) => (
                      <tr key={i}>
                        {result.columns.map((c) => (
                          <td key={c} className={typeof row[c] === "object" ? "mono" : undefined} style={{ fontSize: 12 }}>
                            {c === "name" && row._id ? <Link href={`/resources/${row._id}`}>{display(row[c])}</Link> : display(row[c])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <EmptyState icon="search" title={t("common.noResults")} />
            )
          ) : (
            <EmptyState icon="graph" title={t("rgx.empty")} />
          )}
        </div>
      </div>
    </>
  );
}
