"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Icon, ServiceIcon } from "./Icon";
import { Breadcrumbs, DataTable, EmptyState, PageHeader, Progress } from "./Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "./Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatCurrency } from "@/lib/format";
import { lbl } from "./Governance";

const CATEGORIES = ["Cost", "Security", "Reliability", "OperationalExcellence", "Performance"];
const CATEGORY_ICON = { Cost: "money", Security: "shield", Reliability: "refresh", OperationalExcellence: "settings", Performance: "activity" };
const IMPACT_TONE = { High: "badge-danger", Medium: "badge-warning", Low: "badge-info" };

function ScoreRing({ pct, size = 120, label }) {
  const r = (size - 14) / 2;
  const circ = 2 * Math.PI * r;
  const tone = pct >= 80 ? "var(--success-solid)" : pct >= 50 ? "#d18f00" : "var(--danger-solid)";
  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label}: ${pct}%`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="var(--bg-active)" strokeWidth="10" />
      <circle
        cx={size / 2}
        cy={size / 2}
        r={r}
        fill="none"
        stroke={tone}
        strokeWidth="10"
        strokeLinecap="round"
        strokeDasharray={`${(pct / 100) * circ} ${circ}`}
        transform={`rotate(-90 ${size / 2} ${size / 2})`}
      />
      <text x="50%" y="50%" textAnchor="middle" dominantBaseline="central" fill="var(--text)" fontSize={size * 0.22} fontWeight="600">
        {pct}%
      </text>
    </svg>
  );
}

export default function AdvisorView({ mode = "advisor" }) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");
  const { data, loading, reload } = useApi("/api/advisor");
  const [category, setCategory] = useState(mode === "defender" ? "Security" : "all");
  const [fixing, setFixing] = useState("");

  const recs = data?.recommendations || [];
  const visible = useMemo(() => recs.filter((r) => category === "all" || r.category === category), [recs, category]);
  const secure = data?.secureScore || { pct: 100, score: 0, max: 0, controls: [] };

  const applyFix = async (rec) => {
    setFixing(rec.id);
    try {
      await apiFetch(`/api/resources/${rec.resourceId}`, {
        method: "PATCH",
        body: JSON.stringify({ properties: rec.fix.properties, ...(rec.fix.sku ? { sku: rec.fix.sku } : {}) }),
      });
      toast.push({ title: t("adv.fixed"), message: rec.resourceName, tone: "success" });
      reload();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setFixing("");
    }
  };

  const columns = [
    {
      key: "title",
      header: t("adv.recommendation"),
      render: (row) => (
        <span>
          <span className="cell-main">{lbl(row.title, locale)}</span>
          <span className="cell-sub">{lbl(row.desc, locale)}</span>
        </span>
      ),
      sortValue: (row) => lbl(row.title, locale),
    },
    {
      key: "impact",
      header: t("adv.impact"),
      render: (row) => <span className={`badge ${IMPACT_TONE[row.impact]}`}>{t(`adv.impact${row.impact}`)}</span>,
      sortValue: (row) => ({ High: 0, Medium: 1, Low: 2 })[row.impact],
    },
    ...(mode === "advisor" ? [{ key: "category", header: t("adv.category"), render: (row) => t(`adv.cat${row.category}`) }] : []),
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
    ...(mode === "advisor"
      ? [{ key: "savings", header: t("adv.savings"), align: "right", render: (row) => (row.savings ? formatCurrency(row.savings, locale) : "—") }]
      : []),
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 130,
      render: (row) =>
        row.fix && canWrite ? (
          <button type="button" className="btn btn-sm btn-primary" disabled={!!fixing} onClick={() => applyFix(row)}>
            {fixing === row.id ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : <Icon name="check" size={13} />}
            {t("adv.quickFix")}
          </button>
        ) : (
          <Link href={`/resources/${row.resourceId}`} className="btn btn-sm">
            {t("adv.view")}
          </Link>
        ),
    },
  ];

  const title = mode === "defender" ? t("def.title") : t("adv.title");

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: title }]} />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name={mode === "defender" ? "shield" : "advisor"} color={mode === "defender" ? "#107c10" : "#0078d4"} size={46} />}
          title={title}
          subtitle={mode === "defender" ? t("def.subtitle") : t("adv.subtitle")}
          actions={
            <button type="button" className="btn" onClick={reload}>
              <Icon name="refresh" size={14} />
              {t("common.refresh")}
            </button>
          }
        />

        {mode === "advisor" ? (
          <div className="grid grid-4 mb-16">
            <div className="stat-card">
              <ServiceIcon name="advisor" color="#0078d4" size={38} />
              <span>
                <span className="stat-label">{t("adv.score")}</span>
                <div className="stat-value">{data?.advisorScore ?? "—"}%</div>
                <div className="stat-note">{t("adv.scoreNote")}</div>
              </span>
            </div>
            <div className="stat-card">
              <ServiceIcon name="money" color="#107c10" size={38} />
              <span>
                <span className="stat-label">{t("adv.potentialSavings")}</span>
                <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(data?.potentialSavings || 0, locale)}</div>
                <div className="stat-note">{t("adv.perMonth")}</div>
              </span>
            </div>
            <div className="stat-card">
              <ServiceIcon name="shield" color="#d13438" size={38} />
              <span>
                <span className="stat-label">{t("def.secureScore")}</span>
                <div className="stat-value">{secure.pct}%</div>
                <div className="stat-note">
                  <Link href="/defender">{t("def.title")} →</Link>
                </div>
              </span>
            </div>
            <div className="stat-card">
              <ServiceIcon name="list" color="#5c2d91" size={38} />
              <span>
                <span className="stat-label">{t("adv.total")}</span>
                <div className="stat-value">{recs.length}</div>
                <div className="stat-note">{t("adv.resourcesAnalyzed", { count: data?.resourceCount ?? 0 })}</div>
              </span>
            </div>
          </div>
        ) : (
          <div className="grid grid-sidebar mb-16">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="shield" size={16} />
                  {t("def.controls")}
                </div>
              </div>
              <div className="table-wrap">
                <table className="az-table">
                  <thead>
                    <tr>
                      <th>{t("def.control")}</th>
                      <th style={{ width: 220 }}>{t("def.score")}</th>
                      <th>{t("def.unhealthy")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {secure.controls.map((control) => (
                      <tr key={control.id}>
                        <td>{lbl(control.name, locale)}</td>
                        <td>
                          <Progress value={control.score} max={control.maxScore} tone={control.score === control.maxScore ? "success" : "warning"} />
                          <span className="cell-sub">
                            {control.score} / {control.maxScore}
                          </span>
                        </td>
                        <td>
                          {control.unhealthy} / {control.evaluated}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="shield" size={16} />
                  {t("def.secureScore")}
                </div>
              </div>
              <div className="card-body" style={{ textAlign: "center" }}>
                <ScoreRing pct={secure.pct} size={140} label={t("def.secureScore")} />
                <div className="text-small text-secondary mt-8">
                  {secure.score} / {secure.max} {t("def.points")}
                </div>
                <div className="callout callout-info mt-16" style={{ textAlign: "left" }}>
                  <span className="callout-icon">
                    <Icon name="info" size={15} />
                  </span>
                  <span>{t("def.note")}</span>
                </div>
              </div>
            </div>
          </div>
        )}

        <div className="card">
          {mode === "advisor" ? (
            <div className="service-cats" style={{ padding: "12px 14px" }}>
              <button type="button" className={`pill-tab ${category === "all" ? "active" : ""}`} onClick={() => setCategory("all")}>
                {t("common.all")} ({recs.length})
              </button>
              {CATEGORIES.map((cat) => (
                <button key={cat} type="button" className={`pill-tab ${category === cat ? "active" : ""}`} onClick={() => setCategory(cat)}>
                  <Icon name={CATEGORY_ICON[cat]} size={12} /> {t(`adv.cat${cat}`)} ({data?.byCategory?.[cat] || 0})
                </button>
              ))}
            </div>
          ) : (
            <div className="card-header">
              <div className="card-title">
                <Icon name="list" size={16} />
                {t("def.recommendations")}
              </div>
            </div>
          )}
          <DataTable
            columns={columns}
            rows={visible}
            loading={loading}
            rowKey={(row) => row.id}
            empty={<EmptyState icon="checkCircle" title={t("adv.none")} />}
          />
        </div>
      </div>
    </>
  );
}
