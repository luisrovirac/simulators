"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Breadcrumbs,
  EmptyState,
  Field,
  InfoGrid,
  Modal,
  PageHeader,
  SearchInput,
  TagEditor,
  Toggle,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatCurrency, formatNumber } from "@/lib/format";
import { CATEGORIES, LOCATIONS, RESOURCE_TYPES, deriveSku, getType, monthlyCost } from "@/lib/catalog";

const NAME_PATTERN = /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,62}[a-zA-Z0-9]$/;

function skuFor(definition, properties) {
  return deriveSku(definition, properties);
}

function estimateCost(definition, properties) {
  if (!definition) return 0;
  return monthlyCost({ type: definition.type, properties: properties || {}, sku: skuFor(definition, properties) });
}

function defaultProps(definition) {
  return { ...(definition?.defaults || {}) };
}

export default function CreateResourcePage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "resource");

  const initialType = getType(searchParams.get("type")) ? searchParams.get("type") : "";
  const initialRg = searchParams.get("resourceGroupId") || "";

  const { data: subsData, loading: subsLoading } = useApi("/api/subscriptions");
  const { data: groupsData, reload: reloadGroups } = useApi("/api/resource-groups");

  const subscriptions = subsData?.items || [];
  const groups = groupsData?.items || [];

  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [selectedType, setSelectedType] = useState(initialType);
  const [step, setStep] = useState(0);
  const [form, setForm] = useState({
    subscriptionId: "",
    resourceGroupId: initialRg,
    createRg: false,
    newRgName: "",
    name: "",
    location: "westeurope",
    properties: {},
    tags: {},
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [provisioning, setProvisioning] = useState(false);
  const [initializedRg, setInitializedRg] = useState("");

  const definition = selectedType ? getType(selectedType) : null;

  /* Initialize subscription / resource group once data arrives. */
  useEffect(() => {
    if (!subscriptions.length) return;
    setForm((current) => {
      if (current.subscriptionId) return current;
      const fromGroup = groups.find((group) => group.id === current.resourceGroupId);
      const subscriptionId = fromGroup?.subscriptionId || subscriptions[0].id;
      const firstGroup = groups.find((group) => group.subscriptionId === subscriptionId);
      return {
        ...current,
        subscriptionId,
        resourceGroupId: current.resourceGroupId || firstGroup?.id || "",
      };
    });
  }, [subscriptions, groups]);

  /* If the URL points to a resource group, select it and its subscription. */
  useEffect(() => {
    if (!initialRg || initializedRg === initialRg) return;
    const group = groups.find((entry) => entry.id === initialRg);
    if (!group) return;
    setInitializedRg(initialRg);
    setForm((current) => ({
      ...current,
      resourceGroupId: group.id,
      subscriptionId: group.subscriptionId,
    }));
  }, [groups, initialRg, initializedRg]);

  const applyType = (type) => {
    const next = getType(type);
    if (!next) return;
    setSelectedType(type);
    setStep(0);
    setError("");
    setForm((current) => {
      const available = groups.filter((group) => group.subscriptionId === current.subscriptionId);
      const keepGroup = available.some((group) => group.id === current.resourceGroupId);
      return {
        ...current,
        resourceGroupId: keepGroup ? current.resourceGroupId : available[0]?.id || "",
        name: current.name || "",
        properties: defaultProps(next),
        tags: {},
      };
    });
  };

  const filteredTypes = useMemo(() => {
    const q = query.trim().toLowerCase();
    return RESOURCE_TYPES.filter((entry) => {
      if (category !== "all" && entry.category !== category) return false;
      if (!q) return true;
      return `${t(`type.${entry.key}`)} ${entry.type} ${t(`cat.${entry.category}`)}`.toLowerCase().includes(q);
    });
  }, [query, category, t]);

  const availableGroups = useMemo(
    () => groups.filter((group) => group.subscriptionId === form.subscriptionId),
    [groups, form.subscriptionId]
  );

  useEffect(() => {
    if (!form.subscriptionId) return;
    setForm((current) => {
      if (current.createRg) return current;
      if (availableGroups.some((group) => group.id === current.resourceGroupId)) return current;
      return { ...current, resourceGroupId: availableGroups[0]?.id || "" };
    });
  }, [availableGroups, form.subscriptionId]);

  const setProps = (key, value) =>
    setForm((current) => ({ ...current, properties: { ...current.properties, [key]: value } }));

  const estimated = estimateCost(definition, form.properties);
  const sku = skuFor(definition, form.properties);

  const validateBasics = () => {
    if (!form.subscriptionId) return t("create.validationRequired");
    if (!form.createRg && !form.resourceGroupId) return t("create.validationRequired");
    if (form.createRg && form.newRgName.trim().length < 2) return t("create.validationRequired");
    if (!form.name.trim()) return t("create.validationRequired");
    if (!NAME_PATTERN.test(form.name.trim())) return t("create.invalidName");
    if (!form.location) return t("create.validationRequired");
    return "";
  };

  const next = () => {
    if (step === 0) {
      const message = validateBasics();
      if (message) {
        setError(message);
        return;
      }
    }
    setError("");
    setStep((current) => Math.min(3, current + 1));
  };

  const back = () => {
    setError("");
    setStep((current) => Math.max(0, current - 1));
  };

  const submit = async () => {
    const message = validateBasics();
    if (message) {
      setStep(0);
      setError(message);
      return;
    }
    setSaving(true);
    setProvisioning(true);
    setError("");
    try {
      let resourceGroupId = form.resourceGroupId;
      if (form.createRg) {
        const created = await apiFetch("/api/resource-groups", {
          method: "POST",
          body: JSON.stringify({
            name: form.newRgName.trim(),
            subscriptionId: form.subscriptionId,
            location: form.location,
          }),
        });
        resourceGroupId = created.item.id;
        reloadGroups();
      }
      const result = await apiFetch("/api/resources", {
        method: "POST",
        body: JSON.stringify({
          name: form.name.trim(),
          type: selectedType,
          resourceGroupId,
          location: form.location,
          sku,
          properties: form.properties,
          tags: form.tags,
        }),
      });
      toast.push({ title: t("create.created"), tone: "success" });
      setTimeout(() => {
        router.push(`/resources/${result.item.id}`);
      }, 900);
    } catch (err) {
      setProvisioning(false);
      setSaving(false);
      setError(errorText(t, err, locale));
    }
  };

  const categories = [{ id: "all", label: t("common.all") }, ...CATEGORIES.map((entry) => ({ id: entry.id, label: t(`cat.${entry.id}`) }))];
  const steps = [t("create.basics"), t("create.advanced"), t("common.tags"), t("common.reviewCreate")];

  if (!canWrite) {
    return (
      <>
        <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("create.title") }]} />
        <div className="page">
          <PageHeader title={t("create.title")} subtitle={t("create.subtitle")} />
          <div className="card card-pad">
            <EmptyState
              icon="lock"
              title={t("errors.forbidden")}
              desc={t("errors.readerDenied")}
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

  return (
    <>
      <Breadcrumbs
        items={[
          { label: t("nav.home"), href: "/" },
          { label: t("res.title"), href: "/resources" },
          { label: t("create.title") },
        ]}
      />
      <div className="page">
        <PageHeader
          title={t("create.title")}
          subtitle={t("create.subtitle")}
          actions={
            <Link href="/all-services" className="btn">
              <Icon name="grid" size={15} />
              {t("nav.allServices")}
            </Link>
          }
        />

        {!definition ? (
          <>
            <div className="card mb-16">
              <div className="toolbar" style={{ borderBottom: 0 }}>
                <SearchInput value={query} onChange={setQuery} placeholder={t("create.searchPlaceholder")} />
                <span className="spacer" />
                <span className="text-small text-secondary">{t("all.count", { count: filteredTypes.length })}</span>
              </div>
              <div className="service-cats" style={{ padding: "0 14px 12px" }}>
                {categories.map((entry) => (
                  <button
                    key={entry.id}
                    type="button"
                    className={`pill-tab ${category === entry.id ? "active" : ""}`}
                    onClick={() => setCategory(entry.id)}
                  >
                    {entry.label}
                  </button>
                ))}
              </div>
            </div>

            {filteredTypes.length ? (
              <div className="service-grid">
                {filteredTypes.map((entry) => (
                  <button key={entry.type} type="button" className="service-tile" onClick={() => applyType(entry.type)}>
                    <ServiceIcon name={entry.icon} color={entry.color} size={38} />
                    <span className="st-main">
                      <span className="st-name">{t(`type.${entry.key}`)}</span>
                      <span className="st-sub">{t(`cat.${entry.category}`)}</span>
                    </span>
                    <Icon name="chevronRight" size={14} />
                  </button>
                ))}
              </div>
            ) : (
              <div className="card">
                <EmptyState icon="search" title={t("create.noTypes")} desc={t("create.searchHint", { count: RESOURCE_TYPES.length })} />
              </div>
            )}
          </>
        ) : (
          <div className="create-layout">
            <aside className="card service-picker">
              <div className="picker-search">
                <SearchInput value={query} onChange={setQuery} placeholder={t("create.searchPlaceholder")} />
              </div>
              <div className="service-list">
                {filteredTypes.map((entry) => (
                  <button
                    key={entry.type}
                    type="button"
                    className={`service-item ${entry.type === selectedType ? "active" : ""}`}
                    onClick={() => applyType(entry.type)}
                  >
                    <ServiceIcon name={entry.icon} color={entry.color} size={26} />
                    <span className="si-main">
                      <span style={{ display: "block" }}>{t(`type.${entry.key}`)}</span>
                      <span className="si-sub">{t(`cat.${entry.category}`)}</span>
                    </span>
                  </button>
                ))}
                {!filteredTypes.length ? (
                  <div className="text-small text-secondary" style={{ padding: "10px 8px" }}>
                    {t("create.noTypes")}
                  </div>
                ) : null}
              </div>
            </aside>

            <div>
              <div className="card card-pad mb-16">
                <div className="row" style={{ gap: 12 }}>
                  <ServiceIcon name={definition.icon} color={definition.color} size={44} />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div className="text-small text-secondary">{t("create.selectedType")}</div>
                    <div style={{ fontSize: 17, fontWeight: 600 }}>{t(`type.${definition.key}`)}</div>
                    <div className="mono text-secondary">{definition.type}</div>
                  </div>
                  <button type="button" className="btn btn-sm" onClick={() => setSelectedType("")}>
                    {t("create.changeType")}
                  </button>
                </div>
              </div>

              <div className="wizard-steps">
                {steps.map((label, index) => (
                  <span key={label} style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                    {index > 0 ? <span className="wizard-step-sep">›</span> : null}
                    <button
                      type="button"
                      className={`wizard-step ${step === index ? "active" : ""} ${step > index ? "done" : ""}`}
                      onClick={() => setStep(index)}
                    >
                      <span className="step-num">{step > index ? "✓" : index + 1}</span>
                      {label}
                    </button>
                  </span>
                ))}
              </div>

              <div className="card">
                <div className="card-header">
                  <div className="card-title">
                    {step === 0
                      ? t("create.basics")
                      : step === 1
                        ? t("create.advanced")
                        : step === 2
                          ? t("common.tags")
                          : t("common.reviewCreate")}
                  </div>
                  <span className="card-sub">{t("create.stepOf", { current: step + 1, total: steps.length })}</span>
                </div>

                <div className="card-body">
                  {step === 0 ? (
                    <>
                      <p className="form-section-desc">{t("create.basicsDesc")}</p>
                      <Field label={t("common.subscription")} required hint={t("create.subscriptionHelp")}>
                        <select
                          className="select"
                          value={form.subscriptionId}
                          onChange={(event) => {
                            const subscriptionId = event.target.value;
                            const firstGroup = groups.find((group) => group.subscriptionId === subscriptionId);
                            setForm((current) => ({
                              ...current,
                              subscriptionId,
                              resourceGroupId: firstGroup?.id || "",
                            }));
                          }}
                        >
                          {subscriptions.map((subscription) => (
                            <option key={subscription.id} value={subscription.id}>
                              {subscription.name}
                            </option>
                          ))}
                        </select>
                      </Field>

                      <Field label={t("common.resourceGroup")} required hint={t("create.rgHelp")}>
                        <div className="row" style={{ gap: 8 }}>
                          <select
                            className="select"
                            value={form.createRg ? "__new" : form.resourceGroupId}
                            onChange={(event) => {
                              if (event.target.value === "__new") {
                                setForm((current) => ({ ...current, createRg: true }));
                              } else {
                                setForm((current) => ({ ...current, createRg: false, resourceGroupId: event.target.value }));
                              }
                            }}
                          >
                            {availableGroups.map((group) => (
                              <option key={group.id} value={group.id}>
                                {group.name}
                              </option>
                            ))}
                            <option value="__new">{t("create.newRg")}</option>
                          </select>
                        </div>
                      </Field>

                      {form.createRg ? (
                        <Field label={t("create.rgName")} required hint={t("create.newRgDesc")}>
                          <input
                            className="input"
                            value={form.newRgName}
                            onChange={(event) => setForm((current) => ({ ...current, newRgName: event.target.value }))}
                            placeholder="rg-contoso-dev"
                          />
                        </Field>
                      ) : null}

                      <div className="field-row">
                        <Field label={t("common.name")} required hint={t("create.nameHelp")}>
                          <input
                            className={`input ${error ? "invalid" : ""}`}
                            value={form.name}
                            onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))}
                            placeholder={`${definition.defaultName || "res-"}contoso`}
                            autoFocus
                          />
                        </Field>
                        <Field label={t("create.region")} required hint={t("create.regionHelp")}>
                          <select
                            className="select"
                            value={form.location}
                            onChange={(event) => setForm((current) => ({ ...current, location: event.target.value }))}
                          >
                            {LOCATIONS.map((location) => (
                              <option key={location} value={location}>
                                {location}
                              </option>
                            ))}
                          </select>
                        </Field>
                      </div>

                      {error ? (
                        <div className="callout callout-danger">
                          <span className="callout-icon">
                            <Icon name="error" size={16} />
                          </span>
                          <span>{error}</span>
                        </div>
                      ) : null}
                    </>
                  ) : null}

                  {step === 1 ? (
                    <>
                      <p className="form-section-desc">{t("create.skuHelp")}</p>
                      {definition.fields.length ? (
                        <div className="field-row">
                          {definition.fields.map((field) => {
                            const label = t(`field.${field.key}`);
                            if (field.kind === "toggle") {
                              return (
                                <Field key={field.key} label={label}>
                                  <Toggle
                                    checked={!!form.properties[field.key]}
                                    onChange={(value) => setProps(field.key, value)}
                                    label={label}
                                  />
                                </Field>
                              );
                            }
                            if (field.kind === "select") {
                              return (
                                <Field key={field.key} label={label}>
                                  <select
                                    className="select"
                                    value={form.properties[field.key] ?? ""}
                                    onChange={(event) => setProps(field.key, event.target.value)}
                                  >
                                    {field.options.map((option) => (
                                      <option key={option} value={option}>
                                        {option}
                                      </option>
                                    ))}
                                  </select>
                                </Field>
                              );
                            }
                            return (
                              <Field key={field.key} label={label}>
                                <input
                                  className="input"
                                  type={field.kind === "number" ? "number" : "text"}
                                  value={form.properties[field.key] ?? ""}
                                  onChange={(event) =>
                                    setProps(
                                      field.key,
                                      field.kind === "number" ? Number(event.target.value) : event.target.value
                                    )
                                  }
                                />
                              </Field>
                            );
                          })}
                        </div>
                      ) : (
                        <div className="text-secondary text-small">{t("create.ready")}</div>
                      )}
                      <div className="callout callout-info" style={{ marginTop: 8 }}>
                        <span className="callout-icon">
                          <Icon name="info" size={16} />
                        </span>
                        <span>
                          {t("create.estimatedCost")}: <strong>{formatCurrency(estimated, locale)}</strong>
                          <span className="text-secondary"> {t("common.perMonth")}</span>
                        </span>
                      </div>
                    </>
                  ) : null}

                  {step === 2 ? (
                    <>
                      <p className="form-section-desc">{t("create.tagsDesc")}</p>
                      <TagEditor value={form.tags} onChange={(tags) => setForm((current) => ({ ...current, tags }))} />
                    </>
                  ) : null}

                  {step === 3 ? (
                    <>
                      <InfoGrid
                        items={[
                          { label: t("create.selectedType"), value: t(`type.${definition.key}`) },
                          {
                            label: t("common.subscription"),
                            value: subscriptions.find((entry) => entry.id === form.subscriptionId)?.name || "—",
                          },
                          {
                            label: t("common.resourceGroup"),
                            value: form.createRg
                              ? form.newRgName || t("create.newRg")
                              : availableGroups.find((entry) => entry.id === form.resourceGroupId)?.name || "—",
                          },
                          { label: t("common.name"), value: form.name || "—" },
                          { label: t("create.region"), value: form.location },
                          { label: t("common.type"), value: definition.type, mono: true },
                          { label: "SKU", value: sku },
                          {
                            label: t("common.tags"),
                            value: formatNumber(Object.keys(form.tags || {}).length, locale),
                          },
                          {
                            label: t("create.estimatedCost"),
                            value: `${formatCurrency(estimated, locale)} ${t("common.perMonth")}`,
                          },
                        ]}
                      />
                      {error ? (
                        <div className="callout callout-danger" style={{ marginTop: 14 }}>
                          <span className="callout-icon">
                            <Icon name="error" size={16} />
                          </span>
                          <span>{error}</span>
                        </div>
                      ) : null}
                      <div className="callout callout-info" style={{ marginTop: 14 }}>
                        <span className="callout-icon">
                          <Icon name="info" size={16} />
                        </span>
                        <span>{t("create.reviewNote")}</span>
                      </div>
                    </>
                  ) : null}
                </div>

                <div className="modal-footer" style={{ borderTop: "1px solid var(--border)" }}>
                  <span className="left">
                    {step > 0 ? (
                      <button type="button" className="btn" onClick={back} disabled={saving}>
                        <Icon name="arrowLeft" size={14} />
                        {t("common.back")}
                      </button>
                    ) : null}
                  </span>
                  {step < 3 ? (
                    <button type="button" className="btn btn-primary" onClick={next}>
                      {t("common.next")}
                      <Icon name="arrowRight" size={14} />
                    </button>
                  ) : (
                    <button type="button" className="btn btn-primary" onClick={submit} disabled={saving}>
                      {saving ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
                      {t("create.createResource")}
                    </button>
                  )}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      <Modal
        open={provisioning}
        onClose={() => {}}
        title={t("create.provisioning")}
        narrow
        footer={
          <button type="button" className="btn" disabled>
            {t("create.provisioning")}
          </button>
        }
      >
        <div className="loading-block" style={{ padding: "14px 0" }}>
          <span className="spinner" />
          <span>{t("create.provisioningDesc")}</span>
        </div>
        <div className="progress">
          <div className="progress-bar" style={{ width: "70%", transition: "width .6s" }} />
        </div>
        <p className="text-small text-secondary" style={{ marginTop: 12 }}>
          {form.name} · {definition ? t(`type.${definition.key}`) : ""}
        </p>
      </Modal>
    </>
  );
}
