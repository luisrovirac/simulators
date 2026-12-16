"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Icon } from "./Icon";
import { useI18n } from "@/app/providers";
import { apiFetch } from "@/lib/client";
import { formatCurrency } from "@/lib/format";
import { INTERVIEW_QUESTIONS } from "@/lib/interview";

function buildAuditFindings(summary, resources, alerts, budgets, locale) {
  const es = locale === "es";
  const findings = [];
  const stoppedVms = resources.filter((r) => r.type === "Microsoft.Compute/virtualMachines" && r.status === "Stopped");
  if (stoppedVms.length) {
    findings.push({
      tone: "info",
      text: es
        ? `${stoppedVms.length} VM(s) detenida(s) (${stoppedVms.map((v) => v.name).join(", ")}). Recuerda: en Azure, "Stop (Deallocate)" libera el cobro de cómputo, pero los discos administrados siguen facturando.`
        : `${stoppedVms.length} stopped VM(s) (${stoppedVms.map((v) => v.name).join(", ")}). Remember: "Stop (Deallocate)" halts compute billing, while managed disks continue billing.`,
      href: `/resources/${stoppedVms[0].id}`,
    });
  }

  const publicVms = resources.filter(
    (r) => r.type === "Microsoft.Compute/virtualMachines" && r.properties?.publicIp
  );
  if (publicVms.length) {
    findings.push({
      tone: "warning",
      text: es
        ? `${publicVms.length} VM(s) con IP pública (${publicVms.map((v) => v.name).join(", ")}). En producción usa Azure Bastion o Private Link en lugar de exponer RDP/SSH.`
        : `${publicVms.length} VM(s) with a public IP (${publicVms.map((v) => v.name).join(", ")}). In production prefer Azure Bastion over public SSH/RDP.`,
      href: `/resources/${publicVms[0].id}`,
    });
  }

  const untagged = resources.filter((r) => !Object.keys(r.tags || {}).length);
  if (untagged.length) {
    findings.push({
      tone: "warning",
      text: es
        ? `${untagged.length} recurso(s) sin etiquetas (tags). En entrevistas FinOps cita Azure Policy ("Require a tag") para gobernanza.`
        : `${untagged.length} resource(s) have no tags. In FinOps interviews cite Azure Policy ("Require a tag") for governance.`,
      href: "/resources",
    });
  }

  const disabledAlerts = alerts.filter((a) => !a.enabled);
  if (disabledAlerts.length) {
    findings.push({
      tone: "warning",
      text: es
        ? `Tienes ${disabledAlerts.length} alerta(s) deshabilitada(s) (${disabledAlerts.map((a) => a.name).join(", ")}). Revisa Monitor → Alertas.`
        : `${disabledAlerts.length} alert rule(s) are currently disabled (${disabledAlerts.map((a) => a.name).join(", ")}). Check Monitor → Alerts.`,
      href: "/monitor/alerts",
    });
  }

  const highBudgets = budgets.filter((b) => b.amount > 0 && b.spent / b.amount >= 0.65);
  if (highBudgets.length) {
    findings.push({
      tone: "info",
      text: es
        ? `Presupuesto «${highBudgets[0].name}» al ${Math.round((highBudgets[0].spent / highBudgets[0].amount) * 100)}% (${formatCurrency(highBudgets[0].spent, locale)} / ${formatCurrency(highBudgets[0].amount, locale)}).`
        : `Budget «${highBudgets[0].name}» is at ${Math.round((highBudgets[0].spent / highBudgets[0].amount) * 100)}% utilization.`,
      href: "/cost/budgets",
    });
  }

  if (!findings.length) {
    findings.push({
      tone: "success",
      text: es
        ? "Tu entorno simulado cumple las comprobaciones básicas de seguridad, etiquetas y alertas."
        : "Your simulated environment passes baseline security, tagging, and alerting checks.",
      href: "/interview",
    });
  }
  return findings;
}

function cliHintsForPath(pathname) {
  if (pathname.startsWith("/users")) {
    return ["az ad user list -o table", "az role assignment list -o table"];
  }
  if (pathname.startsWith("/resource-groups")) {
    return ["az group list -o table", "az group create -n rg-cli-lab -l eastus"];
  }
  if (pathname.startsWith("/monitor")) {
    return ["az monitor alert list -o table"];
  }
  if (pathname.startsWith("/cost")) {
    return ["az consumption budget list -o table"];
  }
  return [
    "az account show",
    "az vm list -o table",
    "az resource list -o table",
  ];
}

export default function CopilotDrawer({ open, onClose, onOpenCloudShell }) {
  const { t, locale } = useI18n();
  const pathname = usePathname();
  const es = locale === "es";

  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [snapshot, setSnapshot] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    Promise.all([
      apiFetch("/api/summary").catch(() => null),
      apiFetch("/api/resources").catch(() => ({ items: [] })),
      apiFetch("/api/alerts").catch(() => ({ items: [] })),
      apiFetch("/api/budgets").catch(() => ({ items: [] })),
    ])
      .then(([summary, res, alerts, budgets]) => {
        setSnapshot({
          summary,
          resources: res?.items || [],
          alerts: alerts?.items || [],
          budgets: budgets?.items || [],
        });
      })
      .finally(() => setLoading(false));
  }, [open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const findings = useMemo(() => {
    if (!snapshot) return [];
    return buildAuditFindings(snapshot.summary, snapshot.resources, snapshot.alerts, snapshot.budgets, locale);
  }, [snapshot, locale]);

  const cliHints = useMemo(() => cliHintsForPath(pathname || "/"), [pathname]);

  const respondToPrompt = (text) => {
    const q = text.trim();
    if (!q) return;
    const lower = q.toLowerCase();
    const userMsg = { id: `u-${Date.now()}`, role: "user", text: q };

    let reply;
    if (lower.includes("audit") || lower.includes("audita") || lower.includes("cost") || lower.includes("gasto") || lower.includes("estado")) {
      const monthly = snapshot?.summary?.spend?.monthly ?? 0;
      const count = snapshot?.resources?.length ?? 0;
      reply = {
        id: `a-${Date.now()}`,
        role: "assistant",
        title: es ? "Auditoría en vivo del entorno" : "Live Environment Audit",
        text: es
          ? `Tienes ${count} recursos con un gasto mensual estimado de ${formatCurrency(monthly, locale)}.`
          : `You have ${count} resources with an estimated monthly spend of ${formatCurrency(monthly, locale)}.`,
        bullets: findings.map((f) => f.text),
        href: "/interview",
        hrefLabel: es ? "Ir a Laboratorios de Entrevista" : "Open Interview Labs",
      };
    } else if (lower.includes("quiz") || lower.includes("pregunta") || lower.includes("entrevista") || lower.includes("az-104")) {
      const pick = INTERVIEW_QUESTIONS[Math.floor(Math.random() * INTERVIEW_QUESTIONS.length)];
      reply = {
        id: `a-${Date.now()}`,
        role: "assistant",
        title: es ? "Pregunta rápida de entrevista" : "Quick Interview Drill",
        text: pick.question[locale],
        bullets: [
          `${es ? "Respuesta clave" : "Answer"}: ${pick.options[locale][pick.correctIndex]}`,
          pick.explanation[locale],
        ],
        href: "/interview",
        hrefLabel: es ? "Abrir Simulador de Entrevista" : "Open Interview Simulator",
      };
    } else if (lower.includes("rbac") || lower.includes("entra") || lower.includes("permiso") || lower.includes("rol")) {
      reply = {
        id: `a-${Date.now()}`,
        role: "assistant",
        title: es ? "Entra ID vs Azure RBAC" : "Microsoft Entra ID vs Azure RBAC",
        text: es
          ? "Punto clave de entrevista: Entra ID gestiona identidades (usuarios/grupos) a nivel de tenant; Azure RBAC controla acciones sobre recursos por jerarquía de scopes."
          : "Key interview distinction: Entra ID governs tenant identities (users/groups); Azure RBAC governs ARM resource actions across hierarchical scopes.",
        bullets: es
          ? [
              "Jerarquía RBAC: Management Group → Subscription → Resource Group → Resource.",
              "Owner = Contributor + User Access Administrator.",
              "Los permisos RBAC son aditivos y se heredan hacia abajo.",
            ]
          : [
              "RBAC hierarchy: Management Group → Subscription → Resource Group → Resource.",
              "Owner = Contributor + User Access Administrator.",
              "RBAC permissions are additive and inherited downward.",
            ],
        href: "/users",
        hrefLabel: es ? "Practicar en Microsoft Entra ID" : "Practice in Microsoft Entra ID",
      };
    } else if (lower.includes("cli") || lower.includes("az ") || lower.includes("shell") || lower.includes("comando")) {
      reply = {
        id: `a-${Date.now()}`,
        role: "assistant",
        title: es ? "Comandos Azure CLI recomendados" : "Recommended Azure CLI Commands",
        text: es
          ? "Puedes ejecutar estos comandos directamente en Cloud Shell (>_) dentro del simulador:"
          : "You can run these commands directly in Cloud Shell (>_) inside the simulator:",
        bullets: cliHints,
        action: "cloudshell",
        hrefLabel: es ? "Abrir Cloud Shell" : "Open Cloud Shell",
      };
    } else {
      reply = {
        id: `a-${Date.now()}`,
        role: "assistant",
        title: t("copilot.title"),
        text: es
          ? "Puedo auditar tus recursos actuales, lanzarte preguntas tipo AZ-104/entrevista, explicar RBAC/Redes/Storage o sugerirte comandos `az` para Cloud Shell."
          : "I can audit your live simulator resources, quiz you on AZ-104 interview questions, explain RBAC/Networking/Storage, or suggest `az` CLI commands.",
        bullets: findings.slice(0, 2).map((f) => f.text),
        href: "/interview",
        hrefLabel: es ? "Ir al Centro de Entrevista" : "Go to Interview Center",
      };
    }

    setMessages((prev) => [...prev, userMsg, reply]);
    setInput("");
  };

  if (!open) return null;

  const quickPrompts = es
    ? [
        "Audita mi entorno y costos",
        "Hazme una pregunta de entrevista",
        "Explica RBAC vs Entra ID",
        "Comandos CLI para esta vista",
      ]
    : [
        "Audit my environment & spend",
        "Ask me an interview question",
        "Explain RBAC vs Entra ID",
        "CLI commands for this view",
      ];

  return (
    <div
      className="drawer-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose?.();
      }}
    >
      <aside className="copilot-drawer" role="dialog" aria-label={t("copilot.title")}>
        <div className="copilot-header">
          <div className="row" style={{ gap: 8 }}>
            <span className="copilot-badge">
              <Icon name="sparkle" size={15} />
            </span>
            <div>
              <div style={{ fontWeight: 600, fontSize: 14 }}>{t("copilot.title")}</div>
              <div style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>{t("copilot.subtitle")}</div>
            </div>
          </div>
          <button type="button" className="modal-close" onClick={onClose} aria-label={t("common.close")}>
            <Icon name="close" size={16} />
          </button>
        </div>

        <div className="copilot-body">
          <div className="copilot-card">
            <div className="copilot-card-title">
              <Icon name="activity" size={14} />
              {t("copilot.liveAudit")}
            </div>
            {loading ? (
              <div className="text-small text-secondary">{t("common.loading")}</div>
            ) : (
              <div className="stack" style={{ gap: 8 }}>
                {findings.slice(0, 3).map((item, idx) => (
                  <Link key={idx} href={item.href} onClick={onClose} className="copilot-finding">
                    <span className={`badge badge-${item.tone === "success" ? "success" : item.tone === "warning" ? "warning" : "info"}`}>
                      {item.tone === "success" ? "OK" : item.tone === "warning" ? "!" : "i"}
                    </span>
                    <span style={{ fontSize: 12, color: "var(--text)" }}>{item.text}</span>
                  </Link>
                ))}
              </div>
            )}
          </div>

          <div className="copilot-card">
            <div className="copilot-card-title">
              <Icon name="terminal" size={14} />
              {t("copilot.cliContext")}
            </div>
            <div className="stack" style={{ gap: 6 }}>
              {cliHints.map((cmd) => (
                <code key={cmd} className="copy-line" style={{ fontSize: 11.5 }}>
                  {cmd}
                </code>
              ))}
              <button
                type="button"
                className="btn btn-sm"
                style={{ alignSelf: "flex-start", marginTop: 2 }}
                onClick={() => {
                  onClose?.();
                  onOpenCloudShell?.();
                }}
              >
                <Icon name="terminal" size={13} />
                {t("nav.cloudShell")}
              </button>
            </div>
          </div>

          <div className="copilot-prompts">
            {quickPrompts.map((prompt) => (
              <button key={prompt} type="button" className="pill-tab" onClick={() => respondToPrompt(prompt)} style={{ border: "1px solid var(--border)", fontSize: 12 }}>
                {prompt}
              </button>
            ))}
          </div>

          {messages.map((msg) => (
            <div key={msg.id} className={`copilot-msg ${msg.role}`}>
              {msg.title ? <div className="copilot-msg-title">{msg.title}</div> : null}
              <div style={{ fontSize: 12.5 }}>{msg.text}</div>
              {msg.bullets?.length ? (
                <ul className="copilot-bullets">
                  {msg.bullets.map((b, i) => (
                    <li key={i}>{b}</li>
                  ))}
                </ul>
              ) : null}
              {msg.action === "cloudshell" ? (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  style={{ marginTop: 8 }}
                  onClick={() => {
                    onClose?.();
                    onOpenCloudShell?.();
                  }}
                >
                  {msg.hrefLabel}
                </button>
              ) : msg.href ? (
                <Link href={msg.href} onClick={onClose} className="btn btn-sm btn-primary" style={{ marginTop: 8, display: "inline-flex" }}>
                  {msg.hrefLabel}
                </Link>
              ) : null}
            </div>
          ))}
        </div>

        <form
          className="copilot-footer"
          onSubmit={(e) => {
            e.preventDefault();
            respondToPrompt(input);
          }}
        >
          <input
            className="input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={t("copilot.placeholder")}
          />
          <button type="submit" className="btn btn-primary" disabled={!input.trim()}>
            <Icon name="arrowRight" size={14} />
          </button>
        </form>
      </aside>
    </div>
  );
}
