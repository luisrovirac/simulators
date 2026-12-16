"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Icon } from "./Icon";
import { useI18n } from "@/app/providers";

/* ------------------------------------------------------------------ */
/* Breadcrumbs                                                         */
/* ------------------------------------------------------------------ */

export function Breadcrumbs({ items }) {
  return (
    <nav className="breadcrumb" aria-label="Breadcrumb">
      {items.map((item, index) => (
        <span key={`${item.label}-${index}`} style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
          {index > 0 ? <span className="bc-sep">›</span> : null}
          {item.href && index < items.length - 1 ? (
            <Link href={item.href}>{item.label}</Link>
          ) : (
            <span className={index === items.length - 1 ? "bc-current" : ""}>{item.label}</span>
          )}
        </span>
      ))}
    </nav>
  );
}

/* ------------------------------------------------------------------ */
/* Page header                                                         */
/* ------------------------------------------------------------------ */

export function PageHeader({ icon, title, subtitle, actions, children }) {
  return (
    <div className="page-header">
      <div className="page-header-main">
        {icon ? <span style={{ marginTop: 2 }}>{icon}</span> : null}
        <div style={{ minWidth: 0 }}>
          <h1 className="page-title">{title}</h1>
          {subtitle ? <p className="page-subtitle">{subtitle}</p> : null}
          {children}
        </div>
      </div>
      {actions ? <div className="page-actions">{actions}</div> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Badges                                                              */
/* ------------------------------------------------------------------ */

const STATUS_TONES = {
  Running: "success",
  Active: "success",
  Enabled: "success",
  Succeeded: "success",
  Healthy: "success",
  Stopped: "neutral",
  Deallocated: "neutral",
  Disabled: "neutral",
  Updating: "warning",
  Warning: "warning",
  Warned: "warning",
  Failed: "danger",
  Error: "danger",
  Sev1: "danger",
  Sev2: "warning",
  Sev3: "info",
  Sev4: "neutral",
};

export function Badge({ tone = "neutral", dot = false, children, className = "" }) {
  const toneClass = tone === "neutral" ? "" : `badge-${tone}`;
  return (
    <span className={`badge ${toneClass} ${className}`}>
      {dot ? <span className="dot" /> : null}
      {children}
    </span>
  );
}

export function StatusBadge({ status }) {
  const { t } = useI18n();
  const tone = STATUS_TONES[status] || "neutral";
  return (
    <Badge tone={tone} dot>
      {t(`status.${status}`) === `status.${status}` ? status : t(`status.${status}`)}
    </Badge>
  );
}

/* ------------------------------------------------------------------ */
/* Tabs                                                                */
/* ------------------------------------------------------------------ */

export function Tabs({ tabs, active, onChange }) {
  return (
    <div className="pill-tabs" role="tablist">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          type="button"
          role="tab"
          aria-selected={active === tab.id}
          className={`pill-tab ${active === tab.id ? "active" : ""}`}
          onClick={() => onChange(tab.id)}
        >
          {tab.icon ? <Icon name={tab.icon} size={15} /> : null}
          {tab.label}
          {tab.badge != null ? <span className="badge">{tab.badge}</span> : null}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Table                                                               */
/* ------------------------------------------------------------------ */

export function DataTable({ columns, rows, rowKey, onRowClick, empty, loading, dense = false }) {
  const { t } = useI18n();
  const [sort, setSort] = useState(null);

  const sorted = useMemo(() => {
    if (!sort) return rows;
    const column = columns.find((c) => c.key === sort.key);
    if (!column) return rows;
    const getValue = column.sortValue || ((row) => row[column.key]);
    return [...rows].sort((a, b) => {
      const av = getValue(a);
      const bv = getValue(b);
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === "number" && typeof bv === "number") return (av - bv) * (sort.dir === "asc" ? 1 : -1);
      return String(av).localeCompare(String(bv), undefined, { numeric: true }) * (sort.dir === "asc" ? 1 : -1);
    });
  }, [rows, sort, columns]);

  const toggleSort = (column) => {
    if (column.sortable === false) return;
    setSort((current) => {
      if (!current || current.key !== column.key) return { key: column.key, dir: "asc" };
      if (current.dir === "asc") return { key: column.key, dir: "desc" };
      return null;
    });
  };

  if (loading) {
    return (
      <div className="loading-block">
        <span className="spinner" />
        {t("common.loading")}
      </div>
    );
  }

  if (!rows.length) {
    return empty || <EmptyState icon="search" title={t("common.noResults")} />;
  }

  return (
    <div className="table-wrap">
      <table className="az-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.key} style={{ width: column.width, textAlign: column.align }}>
                {column.header ? (
                  <button type="button" onClick={() => toggleSort(column)} style={{ cursor: column.sortable === false ? "default" : "pointer" }}>
                    {column.header}
                    {column.sortable !== false ? (
                      <span className="sort-arrow">{sort?.key === column.key ? (sort.dir === "asc" ? "▲" : "▼") : "↕"}</span>
                    ) : null}
                  </button>
                ) : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {sorted.map((row, index) => (
            <tr
              key={rowKey ? rowKey(row) : row.id || index}
              className={onRowClick ? "clickable" : undefined}
              onClick={onRowClick ? (event) => onRowClick(row, event) : undefined}
              style={dense ? { fontSize: 12 } : undefined}
            >
              {columns.map((column) => (
                <td key={column.key} style={{ textAlign: column.align }} className={column.className}>
                  {column.render ? column.render(row) : row[column.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Empty / loading                                                     */
/* ------------------------------------------------------------------ */

export function EmptyState({ icon = "info", title, desc, action }) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Icon name={icon} size={24} />
      </span>
      {title ? <div className="empty-title">{title}</div> : null}
      {desc ? <div className="empty-desc">{desc}</div> : null}
      {action ? <div style={{ marginTop: 6 }}>{action}</div> : null}
    </div>
  );
}

export function LoadingBlock({ label }) {
  const { t } = useI18n();
  return (
    <div className="loading-block">
      <span className="spinner" />
      {label || t("common.loading")}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Modal                                                               */
/* ------------------------------------------------------------------ */

export function Modal({ open, onClose, title, children, footer, wide, narrow, dark, closeLabel }) {
  const { t } = useI18n();

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event) => {
      if (event.key === "Escape") onClose?.();
    };
    document.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose?.();
      }}
    >
      <div
        className={`modal ${wide ? "modal-wide" : ""} ${narrow ? "modal-narrow" : ""} ${dark ? "modal-dark" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="modal-header">
          <div className="modal-title">{title}</div>
          <button type="button" className="modal-close" onClick={onClose} aria-label={closeLabel || t("common.close")}>
            <Icon name="close" size={16} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
        {footer ? <div className="modal-footer">{footer}</div> : null}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Confirm dialog                                                      */
/* ------------------------------------------------------------------ */

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  message,
  confirmLabel,
  loading,
  tone = "danger",
  typeToConfirm,
  warning,
}) {
  const { t } = useI18n();
  const [typed, setTyped] = useState("");

  useEffect(() => {
    if (open) setTyped("");
  }, [open]);

  const canConfirm = !typeToConfirm || typed === typeToConfirm;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      narrow
      footer={
        <>
          <button type="button" className="btn" onClick={onClose} disabled={loading}>
            {t("common.cancel")}
          </button>
          <button
            type="button"
            className={`btn ${tone === "danger" ? "btn-danger" : "btn-primary"}`}
            onClick={onConfirm}
            disabled={loading || !canConfirm}
          >
            {loading ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
            {confirmLabel || t("common.confirm")}
          </button>
        </>
      }
    >
      {message ? <p style={{ fontSize: 13, color: "var(--text-secondary)" }}>{message}</p> : null}
      {warning ? (
        <div className="callout callout-warning" style={{ marginTop: 12 }}>
          <span className="callout-icon">
            <Icon name="warning" size={16} />
          </span>
          <span>{warning}</span>
        </div>
      ) : null}
      {typeToConfirm ? (
        <div className="field" style={{ marginTop: 16 }}>
          <label className="field-label">{t("common.typeToConfirm")}</label>
          <input
            className="input"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            placeholder={typeToConfirm}
            autoFocus
          />
          <div className="field-hint">
            <span className="inline-code">{typeToConfirm}</span>
          </div>
        </div>
      ) : null}
    </Modal>
  );
}

/* ------------------------------------------------------------------ */
/* Forms                                                               */
/* ------------------------------------------------------------------ */

export function Field({ label, required, hint, error, children, className = "" }) {
  return (
    <div className={`field ${className}`}>
      {label ? (
        <label className="field-label">
          {label}
          {required ? <span className="req">*</span> : null}
        </label>
      ) : null}
      {children}
      {hint ? <div className="field-hint">{hint}</div> : null}
      {error ? (
        <div className="field-error">
          <Icon name="error" size={13} />
          {error}
        </div>
      ) : null}
    </div>
  );
}

export function Toggle({ checked, onChange, label, hint, disabled }) {
  return (
    <div>
      <div className="switch-row">
        <button
          type="button"
          role="switch"
          aria-checked={checked}
          className="switch"
          data-on={checked ? "true" : "false"}
          onClick={() => onChange?.(!checked)}
          disabled={disabled}
          aria-label={label}
        />
        {label ? <span className="sr-label">{label}</span> : null}
      </div>
      {hint ? <div className="field-hint" style={{ marginLeft: 50 }}>{hint}</div> : null}
    </div>
  );
}

export function TagEditor({ value, onChange, disabled }) {
  const { t } = useI18n();
  const [rows, setRows] = useState(() =>
    Object.entries(value || {}).map(([key, val]) => ({ key, value: val }))
  );
  const lastEmittedRef = useRef(JSON.stringify(value || {}));

  useEffect(() => {
    const serialized = JSON.stringify(value || {});
    if (serialized !== lastEmittedRef.current) {
      lastEmittedRef.current = serialized;
      setRows(Object.entries(value || {}).map(([key, val]) => ({ key, value: val })));
    }
  }, [value]);

  const update = (next) => {
    setRows(next);
    const obj = {};
    for (const row of next) {
      if (row.key.trim()) obj[row.key.trim()] = row.value;
    }
    lastEmittedRef.current = JSON.stringify(obj);
    onChange?.(obj);
  };

  const duplicate = useMemo(() => {
    const seen = new Set();
    for (const row of rows) {
      const key = row.key.trim();
      if (!key) continue;
      if (seen.has(key)) return key;
      seen.add(key);
    }
    return null;
  }, [rows]);

  return (
    <div>
      <div className="tag-list">
        {rows.map((row, index) => (
          <div className="tag-row" key={index}>
            <input
              className="input"
              placeholder={t("tags.keyPlaceholder")}
              value={row.key}
              disabled={disabled}
              onChange={(event) => {
                const next = [...rows];
                next[index] = { ...next[index], key: event.target.value };
                update(next);
              }}
            />
            <input
              className="input tag-value"
              placeholder={t("tags.valuePlaceholder")}
              value={row.value}
              disabled={disabled}
              onChange={(event) => {
                const next = [...rows];
                next[index] = { ...next[index], value: event.target.value };
                update(next);
              }}
            />
            <button
              type="button"
              className="btn btn-icon-only btn-ghost"
              title={t("tags.remove")}
              disabled={disabled}
              onClick={() => update(rows.filter((_, i) => i !== index))}
            >
              <Icon name="trash" size={14} />
            </button>
          </div>
        ))}
      </div>
      {duplicate ? <div className="field-error" style={{ marginTop: 6 }}>{t("tags.duplicateKey")}</div> : null}
      <button
        type="button"
        className="btn btn-sm"
        style={{ marginTop: 10 }}
        disabled={disabled}
        onClick={() => update([...rows, { key: "", value: "" }])}
      >
        <Icon name="plus" size={13} />
        {t("tags.add")}
      </button>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Info grid / progress / misc                                         */
/* ------------------------------------------------------------------ */

export function InfoGrid({ items }) {
  return (
    <div className="info-grid">
      {items.map((item) => (
        <div className="info-item" key={item.label} style={item.full ? { gridColumn: "1 / -1" } : undefined}>
          <span className="info-label">{item.label}</span>
          <span className={`info-value ${item.mono ? "mono" : ""}`}>{item.value}</span>
        </div>
      ))}
    </div>
  );
}

export function Progress({ value, max = 100, tone, label }) {
  const pct = Math.max(0, Math.min(100, max > 0 ? (Number(value) / Number(max)) * 100 : 0));
  return (
    <div>
      {label ? (
        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11.5, color: "var(--text-secondary)", marginBottom: 4 }}>
          <span>{label}</span>
          <span>{Math.round(pct)}%</span>
        </div>
      ) : null}
      <div className="progress">
        <div className={`progress-bar ${tone || ""}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function SearchInput({ value, onChange, placeholder, className = "" }) {
  return (
    <span className={`search-mini ${className}`}>
      <Icon name="search" size={14} />
      <input className="input" value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} />
    </span>
  );
}
