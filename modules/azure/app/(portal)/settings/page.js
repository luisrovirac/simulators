"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Breadcrumbs,
  ConfirmDialog,
  Field,
  InfoGrid,
  PageHeader,
} from "@/components/Ui";
import { useI18n, useTheme, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, downloadFile, errorText, useApi } from "@/lib/client";
import { formatNumber, initials } from "@/lib/format";
import { ROLE_KEYS } from "@/lib/roles";

export default function SettingsPage() {
  const { t, locale, setLocale } = useI18n();
  const { theme, setTheme } = useTheme();
  const toast = useToast();
  const router = useRouter();
  const { user, tenantName } = useSession();
  const canWrite = canWriteArea(user, "settings");

  const { data, loading, reload } = useApi("/api/settings");
  const [tenant, setTenant] = useState(tenantName || "Contoso");
  const [savingTenant, setSavingTenant] = useState(false);
  const [tenantError, setTenantError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [resetLoading, setResetLoading] = useState(false);

  useEffect(() => {
    if (data?.tenantName) setTenant(data.tenantName);
  }, [data?.tenantName]);

  const roleLabel = (role) => (ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : role);

  const saveTenant = async () => {
    if (tenant.trim().length < 2) {
      setTenantError(t("errors.validation"));
      return;
    }
    setSavingTenant(true);
    setTenantError("");
    try {
      await apiFetch("/api/settings", { method: "PATCH", body: JSON.stringify({ tenantName: tenant.trim() }) });
      toast.push({ title: t("set.tenantSaved"), tone: "success" });
      reload();
      router.refresh();
    } catch (err) {
      setTenantError(errorText(t, err, locale));
    } finally {
      setSavingTenant(false);
    }
  };

  const exportData = async () => {
    setExporting(true);
    try {
      const payload = await apiFetch("/api/export");
      downloadFile(`azure-simulator-${new Date().toISOString().slice(0, 10)}.json`, JSON.stringify(payload, null, 2), "application/json");
      toast.push({ title: t("set.exported"), tone: "success" });
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setExporting(false);
    }
  };

  const resetData = async () => {
    setResetLoading(true);
    try {
      await apiFetch("/api/reset", { method: "POST" });
      toast.push({ title: t("set.resetDone"), tone: "success" });
      setResetOpen(false);
      router.push("/");
      router.refresh();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setResetLoading(false);
    }
  };

  const counts = data?.counts || {};

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("set.title") }]} />
      <div className="page">
        <PageHeader title={t("set.title")} subtitle={t("set.subtitle")} />

        <div className="grid grid-sidebar">
          <div className="stack">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="settings" size={16} />
                  {t("set.general")}
                </div>
                <span className="badge">{t("set.demoBadge")}</span>
              </div>
              <div className="card-body">
                <Field label={t("set.tenantName")} hint={t("set.tenantNameHelp")} error={tenantError}>
                  <div className="row" style={{ gap: 8 }}>
                    <input
                      className={`input ${tenantError ? "invalid" : ""}`}
                      value={tenant}
                      onChange={(event) => setTenant(event.target.value)}
                      disabled={!canWrite}
                    />
                    {canWrite ? (
                      <button type="button" className="btn btn-primary" onClick={saveTenant} disabled={savingTenant}>
                        {savingTenant ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
                        {t("common.save")}
                      </button>
                    ) : null}
                  </div>
                </Field>
                {!canWrite ? (
                  <div className="callout callout-warning">
                    <span className="callout-icon">
                      <Icon name="lock" size={15} />
                    </span>
                    <span>{t("errors.adminOnly")}</span>
                  </div>
                ) : null}
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="sun" size={16} />
                  {t("set.appearance")}
                </div>
              </div>
              <div className="card-body">
                <p className="form-section-desc">{t("set.appearanceHelp")}</p>
                <div className="field-row">
                  <Field label={t("set.language")} hint={t("set.languageHelp")}>
                    <select className="select" value={locale} onChange={(event) => setLocale(event.target.value)}>
                      <option value="es">{t("set.spanish")}</option>
                      <option value="en">{t("set.english")}</option>
                    </select>
                  </Field>
                  <Field label={t("set.theme")} hint={t("set.themeHelp")}>
                    <div className="row" style={{ gap: 8, paddingTop: 2 }}>
                      <button
                        type="button"
                        className={`btn ${theme === "light" ? "btn-primary" : ""}`}
                        onClick={() => setTheme("light")}
                      >
                        <Icon name="sun" size={15} />
                        {t("common.light")}
                      </button>
                      <button
                        type="button"
                        className={`btn ${theme === "dark" ? "btn-primary" : ""}`}
                        onClick={() => setTheme("dark")}
                      >
                        <Icon name="moon" size={15} />
                        {t("common.dark")}
                      </button>
                    </div>
                  </Field>
                </div>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="file" size={16} />
                  {t("set.data")}
                </div>
              </div>
              <div className="card-body">
                <div className="row" style={{ gap: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
                  <div style={{ flex: 1, minWidth: 220 }}>
                    <div style={{ fontWeight: 600 }}>{t("set.exportData")}</div>
                    <div className="text-small text-secondary">{t("set.exportDesc")}</div>
                  </div>
                  <button type="button" className="btn" onClick={exportData} disabled={!canWrite || exporting}>
                    {exporting ? <span className="spinner" /> : <Icon name="download" size={15} />}
                    {t("set.exportBtn")}
                  </button>
                </div>
                <div className="callout callout-info mt-16">
                  <span className="callout-icon">
                    <Icon name="info" size={15} />
                  </span>
                  <span>{t("set.localOnly")}</span>
                </div>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title" style={{ color: "var(--danger)" }}>
                  <Icon name="warning" size={16} />
                  {t("set.danger")}
                </div>
              </div>
              <div className="card-body">
                <div className="row" style={{ gap: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
                  <div style={{ flex: 1, minWidth: 220 }}>
                    <div style={{ fontWeight: 600 }}>{t("set.reset")}</div>
                    <div className="text-small text-secondary">{t("set.resetNote")}</div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-outline-danger"
                    onClick={() => setResetOpen(true)}
                    disabled={!canWrite}
                  >
                    <Icon name="refresh" size={15} />
                    {t("set.resetBtn")}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div className="stack">
            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="users" size={16} />
                  {t("set.profile")}
                </div>
              </div>
              <div className="card-body">
                <div className="row" style={{ gap: 12, marginBottom: 16 }}>
                  <span className="avatar" style={{ width: 46, height: 46, fontSize: 16 }}>
                    {initials(user?.displayName) || "?"}
                  </span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600 }}>{user?.displayName}</div>
                    <div className="text-small text-secondary">{user?.email}</div>
                    <span className="badge badge-info" style={{ marginTop: 4 }}>
                      {roleLabel(user?.role)}
                    </span>
                  </div>
                </div>
                <InfoGrid
                  items={[
                    { label: t("common.tenant"), value: data?.tenantName || tenantName || "Contoso" },
                    { label: t("common.role"), value: roleLabel(user?.role) },
                    { label: t("common.email"), value: user?.email || "—", full: true },
                  ]}
                />
                <div className="text-small text-secondary mt-16">{t("set.sessionNote")}</div>
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="info" size={16} />
                  {t("set.about")}
                </div>
                <span className="badge">{data?.version || "1.0.0"}</span>
              </div>
              <div className="card-body">
                <p className="text-small text-secondary" style={{ marginBottom: 14 }}>
                  {t("set.aboutDesc")}
                </p>
                <InfoGrid
                  items={[
                    { label: t("set.version"), value: data?.version || "1.0.0" },
                    { label: t("set.storageEngine"), value: data?.engine || "SQLite 3" },
                    { label: t("set.database"), value: data?.database || "data/azure-simulator.db", mono: true, full: true },
                  ]}
                />
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <div className="card-title">
                  <Icon name="chart" size={16} />
                  {t("set.data")}
                </div>
              </div>
              <div className="card-body">
                <div className="grid grid-2" style={{ gap: 10 }}>
                  {[
                    { label: t("home.subscriptions"), value: counts.subscriptions, icon: "layers" },
                    { label: t("home.resourceGroups"), value: counts.resourceGroups, icon: "layers3" },
                    { label: t("home.resources"), value: counts.resources, icon: "box" },
                    { label: t("common.users"), value: counts.users, icon: "users" },
                    { label: t("id.rolesTab"), value: counts.roleAssignments, icon: "key" },
                    { label: t("act.title"), value: counts.activity, icon: "list" },
                  ].map((entry) => (
                    <div key={entry.label} className="row" style={{ gap: 8 }}>
                      <ServiceIcon name={entry.icon} color="#0078d4" size={26} />
                      <span style={{ minWidth: 0 }}>
                        <span className="text-small text-secondary" style={{ display: "block" }}>
                          {entry.label}
                        </span>
                        <span style={{ fontWeight: 600 }}>
                          {loading ? "…" : formatNumber(entry.value || 0, locale)}
                        </span>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <ConfirmDialog
        open={resetOpen}
        onClose={() => setResetOpen(false)}
        onConfirm={resetData}
        title={t("set.resetTitle")}
        message={t("set.resetDesc")}
        warning={t("set.resetWarning")}
        confirmLabel={t("set.resetBtn")}
        typeToConfirm={t("set.resetConfirm")}
        loading={resetLoading}
      />
    </>
  );
}
