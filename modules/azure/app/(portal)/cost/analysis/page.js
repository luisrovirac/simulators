"use client";

import { useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Icon, ServiceIcon } from "@/components/Icon";
import { Breadcrumbs, DataTable, LoadingBlock, PageHeader, StatusBadge } from "@/components/Ui";
import { useI18n } from "@/app/providers";
import { useApi } from "@/lib/client";
import { formatCurrency, formatDate } from "@/lib/format";

const W = 760;
const H = 260;
const PAD = { top: 16, right: 16, bottom: 28, left: 64 };

function niceMax(value) {
  if (value <= 0) return 10;
  const exp = 10 ** Math.floor(Math.log10(value));
  const n = value / exp;
  const step = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10;
  return step * exp;
}

function AccumulatedChart({ daily, budget, locale, t }) {
  const [hover, setHover] = useState(null);
  const ref = useRef(null);
  const maxY = niceMax(Math.max(budget || 0, ...daily.map((d) => d.accumulated)) * 1.05);
  const innerW = W - PAD.left - PAD.right;
  const innerH = H - PAD.top - PAD.bottom;
  const x = (i) => PAD.left + (daily.length <= 1 ? 0 : (i / (daily.length - 1)) * innerW);
  const y = (v) => PAD.top + innerH - (v / maxY) * innerH;

  const actual = daily.filter((d) => d.actual);
  const lastActual = actual.length - 1;
  const actualPath = actual.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.accumulated).toFixed(1)}`).join(" ");
  const areaPath = actual.length ? `${actualPath} L${x(lastActual).toFixed(1)},${y(0)} L${x(0).toFixed(1)},${y(0)} Z` : "";
  const forecastPath = daily
    .map((d, i) => ({ d, i }))
    .filter(({ i }) => i >= lastActual)
    .map(({ d, i }, k) => `${k ? "L" : "M"}${x(i).toFixed(1)},${y(d.accumulated).toFixed(1)}`)
    .join(" ");
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * maxY);

  const onMove = (event) => {
    const rect = ref.current.getBoundingClientRect();
    const px = ((event.clientX - rect.left) / rect.width) * W;
    const i = Math.max(0, Math.min(daily.length - 1, Math.round(((px - PAD.left) / innerW) * (daily.length - 1))));
    setHover(i);
  };

  const hp = hover != null ? daily[hover] : null;

  return (
    <div className="chart-wrap">
      <div className="chart-legend">
        <span>
          <span className="swatch" />
          {t("ca.actual")}
        </span>
        <span>
          <span className="swatch dashed" />
          {t("ca.forecast")}
        </span>
        {budget ? (
          <span>
            <span className="swatch dashed budget" style={{ borderTopColor: "var(--text-tertiary)" }} />
            {t("ca.budget")}
          </span>
        ) : null}
      </div>
      <svg ref={ref} viewBox={`0 0 ${W} ${H}`} onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img" aria-label={t("ca.accumulated")}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(tick)} y2={y(tick)} stroke="var(--border)" strokeWidth="1" />
            <text x={PAD.left - 8} y={y(tick)} textAnchor="end" dominantBaseline="middle" fontSize="11" fill="var(--text-secondary)">
              {formatCurrency(tick, locale, { maximumFractionDigits: 0 })}
            </text>
          </g>
        ))}
        {daily.map((d, i) =>
          i % 5 === 0 || i === daily.length - 1 ? (
            <text key={d.date} x={x(i)} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--text-secondary)">
              {d.day}
            </text>
          ) : null
        )}
        {budget ? (
          <g>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(budget)} y2={y(budget)} stroke="var(--text-tertiary)" strokeDasharray="6 4" strokeWidth="1.5" />
            <text x={W - PAD.right} y={y(budget) - 6} textAnchor="end" fontSize="11" fill="var(--text-secondary)">
              {t("ca.budget")} {formatCurrency(budget, locale, { maximumFractionDigits: 0 })}
            </text>
          </g>
        ) : null}
        {areaPath ? <path d={areaPath} fill="var(--brand)" opacity="0.12" /> : null}
        {forecastPath ? <path d={forecastPath} fill="none" stroke="var(--brand)" strokeWidth="2" strokeDasharray="5 4" /> : null}
        {actualPath ? <path d={actualPath} fill="none" stroke="var(--brand)" strokeWidth="2" strokeLinejoin="round" /> : null}
        {hp ? (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.top} y2={PAD.top + innerH} stroke="var(--border-strong)" strokeWidth="1" />
            <circle cx={x(hover)} cy={y(hp.accumulated)} r="4.5" fill="var(--brand)" stroke="var(--bg-elevated)" strokeWidth="2" />
          </g>
        ) : null}
      </svg>
      {hp ? (
        <div className="chart-tooltip" style={{ left: `${(x(hover) / W) * 100}%`, top: `${(y(hp.accumulated) / H) * 100}%` }}>
          <div style={{ fontWeight: 600 }}>{formatDate(hp.date, locale)}</div>
          <div>
            {hp.actual ? t("ca.accumulated") : t("ca.forecast")}: <b>{formatCurrency(hp.accumulated, locale)}</b>
          </div>
          <div className="text-secondary">
            {t("ca.daily")}: {formatCurrency(hp.cost, locale)}
          </div>
        </div>
      ) : null}
    </div>
  );
}

function Breakdown({ title, icon, rows, labelFor, locale, hrefFor, otherLabel = "Other" }) {
  const max = Math.max(1, ...rows.map((r) => r.cost));
  const shown = rows.slice(0, 8);
  const rest = rows.slice(8).reduce((s, r) => s + r.cost, 0);
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Icon name={icon} size={16} />
          {title}
        </div>
      </div>
      <div className="card-body">
        {shown.map((row) => (
          <div className="hbar" key={row.key} title={`${labelFor(row)}: ${formatCurrency(row.cost, locale)} (${row.count})`}>
            <span className="hbar-label">{hrefFor ? <Link href={hrefFor(row)}>{labelFor(row)}</Link> : labelFor(row)}</span>
            <span className="hbar-track">
              <span className="hbar-fill" style={{ width: `${Math.max(2, (row.cost / max) * 100)}%` }} />
            </span>
            <span className="hbar-value">{formatCurrency(row.cost, locale)}</span>
          </div>
        ))}
        {rest > 0 ? (
          <div className="hbar">
            <span className="hbar-label">{otherLabel}</span>
            <span className="hbar-track">
              <span className="hbar-fill" style={{ width: `${Math.max(2, (rest / max) * 100)}%` }} />
            </span>
            <span className="hbar-value">{formatCurrency(rest, locale)}</span>
          </div>
        ) : null}
      </div>
    </div>
  );
}

export default function CostAnalysisPage() {
  const { t, locale } = useI18n();
  const [subscriptionId, setSubscriptionId] = useState("");
  const { data: subsData } = useApi("/api/subscriptions");
  const { data, loading } = useApi(`/api/cost${subscriptionId ? `?subscriptionId=${subscriptionId}` : ""}`);

  const totals = data?.totals;
  const overForecast = totals && totals.budget > 0 && totals.forecast > totals.budget;
  const typeLabel = (key) => (t(`type.${key}`) === `type.${key}` ? key : t(`type.${key}`));

  const topColumns = useMemo(
    () => [
      { key: "name", header: t("common.name"), render: (row) => <Link href={`/resources/${row.id}`}>{row.name}</Link> },
      { key: "typeKey", header: t("res.type"), render: (row) => typeLabel(row.typeKey) },
      { key: "resourceGroupName", header: t("common.resourceGroup") },
      { key: "status", header: t("common.status"), render: (row) => <StatusBadge status={row.status} /> },
      { key: "cost", header: t("ca.monthly"), align: "right", render: (row) => formatCurrency(row.cost, locale) },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [t, locale]
  );

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("nav.cost"), href: "/cost/budgets" }, { label: t("ca.title") }]} />
      <div className="page">
        <PageHeader
          icon={<ServiceIcon name="chart" color="#107c10" size={46} />}
          title={t("ca.title")}
          subtitle={t("ca.subtitle")}
          actions={
            <>
              <select className="select" value={subscriptionId} onChange={(e) => setSubscriptionId(e.target.value)}>
                <option value="">{t("cost.allSubscriptions")}</option>
                {(subsData?.items || []).map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
              <Link href="/cost/budgets" className="btn">
                <Icon name="money" size={14} />
                {t("cost.budgets")}
              </Link>
              <Link href="/advisor" className="btn">
                <Icon name="advisor" size={14} />
                {t("adv.title")}
              </Link>
            </>
          }
        />

        {loading || !data ? (
          <LoadingBlock />
        ) : (
          <>
            <div className="grid grid-4 mb-16">
              <div className="stat-card">
                <ServiceIcon name="money" color="#0078d4" size={38} />
                <span>
                  <span className="stat-label">{t("ca.mtd")}</span>
                  <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.monthToDate, locale)}</div>
                  <div className="stat-note">{t("ca.dayOf", { day: data.period.today, days: data.period.daysInMonth })}</div>
                </span>
              </div>
              <div className="stat-card">
                <ServiceIcon name="chart" color="#8764b8" size={38} />
                <span>
                  <span className="stat-label">{t("ca.forecast")}</span>
                  <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.forecast, locale)}</div>
                  <div className="stat-note">{t("ca.endOfMonth")}</div>
                </span>
              </div>
              <div className="stat-card">
                <ServiceIcon name="clock" color="#605e5c" size={38} />
                <span>
                  <span className="stat-label">{t("ca.lastMonth")}</span>
                  <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.lastMonth, locale)}</div>
                  <div className="stat-note">
                    {totals.forecast >= totals.lastMonth ? "▲" : "▼"} {Math.abs(Math.round(((totals.forecast - totals.lastMonth) / Math.max(1, totals.lastMonth)) * 100))}%
                  </div>
                </span>
              </div>
              <div className="stat-card">
                <ServiceIcon name={overForecast ? "warning" : "checkCircle"} color={overForecast ? "#d13438" : "#107c10"} size={38} />
                <span>
                  <span className="stat-label">{t("ca.budget")}</span>
                  <div className="stat-value" style={{ fontSize: 22 }}>{formatCurrency(totals.budget, locale)}</div>
                  <div className="stat-note">{overForecast ? t("ca.overForecast") : t("ca.withinBudget")}</div>
                </span>
              </div>
            </div>

            <div className="card mb-16">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="activity" size={16} />
                  {t("ca.accumulated")}
                </div>
                <span className="card-sub">{t("ca.simulatedNote")}</span>
              </div>
              <div className="card-body">
                <AccumulatedChart daily={data.daily} budget={totals.budget} locale={locale} t={t} />
              </div>
            </div>

            <div className="grid grid-3 mb-16">
              <Breakdown title={t("ca.byService")} icon="grid" rows={data.byService} labelFor={(r) => typeLabel(r.key)} locale={locale} otherLabel={t("ca.other")} />
              <Breakdown
                title={t("ca.byResourceGroup")}
                icon="layers3"
                rows={data.byResourceGroup}
                labelFor={(r) => r.label}
                hrefFor={(r) => `/resource-groups/${r.key}`}
                locale={locale}
              />
              <Breakdown title={t("ca.byLocation")} icon="location" rows={data.byLocation} labelFor={(r) => r.label} locale={locale} />
            </div>
            <div className="grid grid-2 mb-16">
              <Breakdown title={t("ca.bySubscription")} icon="layers" rows={data.bySubscription} labelFor={(r) => r.label} locale={locale} />
              <Breakdown title={t("ca.byTag")} icon="tag" rows={data.byEnv} labelFor={(r) => `env: ${r.label}`} locale={locale} />
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="list" size={16} />
                  {t("ca.topResources")}
                </div>
              </div>
              <DataTable columns={topColumns} rows={data.topResources} rowKey={(row) => row.id} />
            </div>
          </>
        )}
      </div>
    </>
  );
}
