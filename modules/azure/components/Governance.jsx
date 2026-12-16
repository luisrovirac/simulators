"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { Icon } from "./Icon";
import { ConfirmDialog, DataTable, EmptyState, Field, Modal, StatusBadge, Toggle } from "./Ui";
import { useI18n, useToast } from "@/app/providers";
import { apiFetch, errorText } from "@/lib/client";
import { formatDate } from "@/lib/format";

export function lbl(pair, locale) {
  if (!pair) return "";
  if (Array.isArray(pair)) return locale === "en" ? pair[1] : pair[0];
  if (typeof pair === "object") return pair[locale] || pair.es || pair.en;
  return String(pair);
}

/* ------------------------------------------------------------------ */
/* Bloqueos de recursos                                                */
/* ------------------------------------------------------------------ */

export function LocksPanel({ scope, scopeLabel, locks = [], canManage, onChanged }) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const [editor, setEditor] = useState(false);
  const [form, setForm] = useState({ name: "", level: "CanNotDelete", notes: "" });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);

  const submit = async () => {
    if (!form.name.trim()) {
      setError(t("errors.validation"));
      return;
    }
    setSaving(true);
    setError("");
    try {
      await apiFetch("/api/locks", { method: "POST", body: JSON.stringify({ ...form, scope }) });
      toast.push({ title: t("lock.created"), tone: "success" });
      setEditor(false);
      onChanged?.();
    } catch (err) {
      setError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    setDeleteLoading(true);
    try {
      await apiFetch(`/api/locks/${deleting.id}`, { method: "DELETE" });
      toast.push({ title: t("lock.deleted"), tone: "success" });
      setDeleting(null);
      onChanged?.();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteLoading(false);
    }
  };

  const columns = [
    {
      key: "name",
      header: t("lock.name"),
      render: (row) => (
        <span className="cell-main">
          <Icon name="lock" size={14} />
          <span>
            {row.name}
            {row.notes ? <span className="cell-sub">{row.notes}</span> : null}
          </span>
        </span>
      ),
    },
    {
      key: "level",
      header: t("lock.level"),
      render: (row) => <span className={`badge ${row.level === "ReadOnly" ? "badge-danger" : "badge-warning"}`}>{row.level === "ReadOnly" ? t("lock.readOnly") : t("lock.cannotDelete")}</span>,
    },
    {
      key: "scopeLabel",
      header: t("id.scope"),
      render: (row) => (
        <span>
          {row.scopeLabel}
          {row.scope !== scope ? <span className="cell-sub">{t("lock.inherited")}</span> : null}
        </span>
      ),
    },
    { key: "createdBy", header: t("lock.createdBy"), render: (row) => <span className="text-small">{row.createdBy || "—"}</span> },
    { key: "createdAt", header: t("common.created"), render: (row) => formatDate(row.createdAt, locale) },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 60,
      render: (row) =>
        canManage && row.scope === scope ? (
          <button type="button" className="btn btn-sm btn-outline-danger" title={t("common.delete")} onClick={() => setDeleting(row)}>
            <Icon name="trash" size={13} />
          </button>
        ) : null,
    },
  ];

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Icon name="lock" size={16} />
          {t("lock.title")}
        </div>
        {canManage ? (
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => {
              setForm({ name: "", level: "CanNotDelete", notes: "" });
              setError("");
              setEditor(true);
            }}
          >
            <Icon name="plus" size={13} />
            {t("lock.add")}
          </button>
        ) : null}
      </div>
      <div className="card-body" style={{ padding: "12px 18px" }}>
        <p className="text-small text-secondary">{t("lock.desc")}</p>
        {!canManage ? <p className="text-small text-secondary mt-8">{t("lock.noPermission")}</p> : null}
      </div>
      <DataTable columns={columns} rows={locks} rowKey={(row) => row.id} empty={<EmptyState icon="lock" title={t("lock.none")} />} />

      <Modal
        open={editor}
        onClose={() => setEditor(false)}
        title={t("lock.add")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setEditor(false)} disabled={saving}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submit} disabled={saving}>
              {saving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {t("common.create")}
            </button>
          </>
        }
      >
        <Field label={t("lock.name")} required error={error}>
          <input className="input" value={form.name} autoFocus placeholder="lock-prod-nodelete" onChange={(e) => setForm({ ...form, name: e.target.value })} />
        </Field>
        <Field label={t("lock.level")} hint={form.level === "ReadOnly" ? t("lock.readOnlyHelp") : t("lock.cannotDeleteHelp")}>
          <select className="select" value={form.level} onChange={(e) => setForm({ ...form, level: e.target.value })}>
            <option value="CanNotDelete">{t("lock.cannotDelete")}</option>
            <option value="ReadOnly">{t("lock.readOnly")}</option>
          </select>
        </Field>
        <Field label={t("lock.notes")}>
          <input className="input" value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
        </Field>
        <Field label={t("id.scope")}>
          <input className="input" value={scopeLabel || scope} disabled />
        </Field>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("lock.deleteTitle")}
        message={deleting ? t("lock.deleteDesc", { name: deleting.name }) : ""}
        confirmLabel={t("common.delete")}
        loading={deleteLoading}
      />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Editor de colecciones (plano de datos)                              */
/* ------------------------------------------------------------------ */

function emptyRow(collection) {
  const row = {};
  for (const column of collection.columns) {
    if (column.default !== undefined) row[column.key] = column.default;
    else if (column.kind === "select") row[column.key] = column.options[0];
    else if (column.kind === "toggle") row[column.key] = false;
    else if (column.kind === "number") row[column.key] = "";
    else row[column.key] = "";
  }
  return row;
}

function SecretCell({ value }) {
  const [show, setShow] = useState(false);
  if (!value) return <span className="text-secondary">—</span>;
  return (
    <span className="row" style={{ gap: 4, flexWrap: "nowrap" }}>
      <span className="mono" style={{ fontSize: 11.5, maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
        {show ? value : "••••••••••"}
      </span>
      <button type="button" className="btn btn-sm btn-ghost" onClick={() => setShow(!show)}>
        <Icon name={show ? "eyeOff" : "eye"} size={12} />
      </button>
    </span>
  );
}

export function CollectionEditor({ collection, rows = [], canWrite, onSave, renderExtra }) {
  const { t, locale } = useI18n();
  const toast = useToast();
  const [editor, setEditor] = useState(null);
  const [form, setForm] = useState({});
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(null);
  const [deleteLoading, setDeleteLoading] = useState(false);

  const sorted = useMemo(() => {
    const list = rows.map((row, index) => ({ ...row, __index: index }));
    if (collection.sortBy) list.sort((a, b) => Number(a[collection.sortBy]) - Number(b[collection.sortBy]));
    return list;
  }, [rows, collection.sortBy]);

  const persist = async (next) => {
    await onSave(next.map(({ __index, ...rest }) => rest));
  };

  const submit = async () => {
    const clean = {};
    for (const column of collection.columns) {
      let value = form[column.key];
      if (column.kind === "number") value = value === "" || value == null ? (column.default ?? 0) : Number(value);
      if (column.kind === "readonly") value = editor.mode === "edit" ? form[column.key] : Math.random().toString(16).slice(2, 8);
      if (typeof value === "string") value = value.trim();
      clean[column.key] = value;
    }
    if (collection.key === "secrets" && editor.mode === "edit") clean.version = Math.random().toString(16).slice(2, 8);
    const next = rows.slice();
    if (editor.mode === "edit") next[editor.index] = clean;
    else next.push(clean);
    setSaving(true);
    setError("");
    try {
      await persist(next);
      toast.push({ title: t("svc.saved"), tone: "success" });
      setEditor(null);
    } catch (err) {
      setError(errorText(t, err, locale));
    } finally {
      setSaving(false);
    }
  };

  const confirmDelete = async () => {
    setDeleteLoading(true);
    try {
      await persist(rows.filter((_, index) => index !== deleting.__index));
      toast.push({ title: t("svc.removed"), tone: "success" });
      setDeleting(null);
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteLoading(false);
    }
  };

  const renderValue = (column, value) => {
    if (column.kind === "toggle") return value ? <span className="badge badge-success">{t("common.yes")}</span> : <span className="badge">{t("common.no")}</span>;
    if (column.kind === "secret") return <SecretCell value={value} />;
    if (value == null || value === "") return <span className="text-secondary">—</span>;
    if (["Allow", "Connected", "Succeeded", "Running", "Provisioning succeeded", "Write"].includes(value)) return <StatusBadge status={value === "Allow" || value === "Write" ? "Active" : "Succeeded"} />;
    if (["Deny", "Failed", "NotConnected", "Disconnected"].includes(value)) return <span className="badge badge-danger">{value}</span>;
    if (["cidr", "ip"].includes(column.kind) || ["port", "prefix", "value", "partitionKey", "fqdn"].includes(column.key)) {
      return <span className="mono" style={{ fontSize: 11.5 }}>{String(value)}</span>;
    }
    return String(value);
  };

  const columns = [
    ...collection.columns.map((column) => ({
      key: column.key,
      header: lbl(column.l, locale),
      render: (row) => renderValue(column, row[column.key]),
      sortValue: (row) => row[column.key],
    })),
    ...(renderExtra ? [{ key: "__extra", header: "", sortable: false, render: (row) => renderExtra(row) }] : []),
    {
      key: "__actions",
      header: "",
      sortable: false,
      width: 100,
      render: (row) =>
        canWrite ? (
          <div className="row" style={{ gap: 4, justifyContent: "flex-end", flexWrap: "nowrap" }}>
            <button
              type="button"
              className="btn btn-sm"
              title={t("common.edit")}
              onClick={() => {
                const { __index, ...rest } = row;
                setForm({ ...emptyRow(collection), ...rest });
                setError("");
                setEditor({ mode: "edit", index: __index });
              }}
            >
              <Icon name="pencil" size={13} />
            </button>
            <button type="button" className="btn btn-sm btn-outline-danger" title={t("common.delete")} onClick={() => setDeleting(row)}>
              <Icon name="trash" size={13} />
            </button>
          </div>
        ) : null,
    },
  ];

  return (
    <>
      <div className="toolbar">
        <span className="card-title" style={{ fontSize: 14 }}>
          <Icon name={collection.icon || "list"} size={15} />
          {lbl(collection.l, locale)}
        </span>
        <span className="badge">{rows.length}</span>
        <span className="spacer" />
        {canWrite ? (
          <button
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => {
              setForm(emptyRow(collection));
              setError("");
              setEditor({ mode: "create" });
            }}
          >
            <Icon name="plus" size={13} />
            {t("common.add")}
          </button>
        ) : null}
      </div>
      <DataTable
        columns={columns}
        rows={sorted}
        rowKey={(row) => `${row.__index}-${row.name}`}
        empty={<EmptyState icon={collection.icon || "list"} title={t("svc.empty", { name: lbl(collection.l, locale) })} />}
      />

      <Modal
        open={!!editor}
        onClose={() => setEditor(null)}
        title={`${editor?.mode === "edit" ? t("common.edit") : t("common.add")} · ${lbl(collection.l, locale)}`}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setEditor(null)} disabled={saving}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submit} disabled={saving}>
              {saving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : <Icon name="save" size={13} />}
              {t("common.save")}
            </button>
          </>
        }
      >
        {error ? (
          <div className="callout callout-danger mb-16">
            <span className="callout-icon">
              <Icon name="error" size={15} />
            </span>
            <span>{error}</span>
          </div>
        ) : null}
        <div className="field-row">
          {collection.columns
            .filter((column) => column.kind !== "readonly")
            .map((column) => (
              <Field key={column.key} label={lbl(column.l, locale)} required={column.required}>
                {column.kind === "select" ? (
                  <select className="select" value={form[column.key] ?? ""} onChange={(e) => setForm({ ...form, [column.key]: e.target.value })}>
                    {column.options.map((option) => (
                      <option key={option} value={option}>
                        {option}
                      </option>
                    ))}
                  </select>
                ) : column.kind === "toggle" ? (
                  <Toggle
                    checked={!!form[column.key]}
                    label={form[column.key] ? t("common.enabled") : t("common.disabled")}
                    onChange={(next) => setForm({ ...form, [column.key]: next })}
                  />
                ) : (
                  <input
                    className="input"
                    type={column.kind === "number" ? "number" : column.kind === "date" ? "date" : column.kind === "secret" ? "password" : "text"}
                    min={column.min}
                    max={column.max}
                    value={form[column.key] ?? ""}
                    placeholder={column.placeholder || ""}
                    onChange={(e) => setForm({ ...form, [column.key]: e.target.value })}
                  />
                )}
              </Field>
            ))}
        </div>
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={confirmDelete}
        title={t("common.delete")}
        message={deleting ? `${deleting.name || deleting.priority}` : ""}
        confirmLabel={t("common.delete")}
        loading={deleteLoading}
      />
    </>
  );
}

/* ------------------------------------------------------------------ */
/* Estado de directivas de un recurso                                  */
/* ------------------------------------------------------------------ */

export function PolicyStatusPanel({ policies = [] }) {
  const { t, locale } = useI18n();
  const columns = [
    { key: "name", header: t("pol.assignment"), render: (row) => <span className="cell-main">{row.name}</span> },
    { key: "effect", header: t("pol.effect"), render: (row) => <span className={`badge ${row.effect === "Deny" ? "badge-danger" : row.effect === "Modify" ? "badge-purple" : "badge-info"}`}>{row.effect}</span> },
    { key: "scopeLabel", header: t("id.scope") },
    {
      key: "compliant",
      header: t("pol.compliance"),
      render: (row) =>
        row.compliant ? (
          <span className="badge badge-success">{t("pol.compliant")}</span>
        ) : (
          <span>
            <span className="badge badge-danger">{t("pol.nonCompliant")}</span>
            <span className="cell-sub">{lbl(row.reason, locale)}</span>
          </span>
        ),
    },
  ];
  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title">
          <Icon name="policy" size={16} />
          {t("pol.title")}
        </div>
        <Link href="/policy" className="btn btn-sm">
          <Icon name="external" size={13} />
          {t("pol.open")}
        </Link>
      </div>
      <DataTable columns={columns} rows={policies} rowKey={(row) => row.id} empty={<EmptyState icon="policy" title={t("pol.noneApplied")} />} />
    </div>
  );
}
