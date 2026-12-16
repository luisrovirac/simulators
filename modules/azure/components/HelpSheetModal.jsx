"use client";

import { useState } from "react";
import Link from "next/link";
import { Icon } from "./Icon";
import { Modal, Tabs } from "./Ui";
import { useI18n } from "@/app/providers";

export default function HelpSheetModal({ open, onClose }) {
  const { t, locale } = useI18n();
  const es = locale === "es";
  const [tab, setTab] = useState("rbac");

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t("help.title")}
      wide
      footer={
        <>
          <Link href="/interview" className="btn btn-primary" onClick={onClose}>
            <Icon name="sparkle" size={14} />
            {t("nav.interview")}
          </Link>
          <button type="button" className="btn" onClick={onClose}>
            {t("common.close")}
          </button>
        </>
      }
    >
      <p className="text-small text-secondary mb-16">{t("help.subtitle")}</p>

      <Tabs
        active={tab}
        onChange={setTab}
        tabs={[
          { id: "rbac", label: es ? "RBAC vs Entra ID" : "RBAC vs Entra ID", icon: "users" },
          { id: "network", label: es ? "Redes y CIDR" : "Networking & CIDR", icon: "network" },
          { id: "cli", label: es ? "Comandos az CLI" : "az CLI Cheat Sheet", icon: "terminal" },
        ]}
      />

      {tab === "rbac" ? (
        <div className="table-wrap">
          <table className="az-table">
            <thead>
              <tr>
                <th>{es ? "Rol" : "Role"}</th>
                <th>{es ? "Plano / Ámbito" : "Plane / Scope"}</th>
                <th>{es ? "Qué permite en entrevistas" : "Key Interview Distinction"}</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><strong>Global Administrator</strong></td>
                <td>Microsoft Entra ID</td>
                <td>{es ? "Control total del directorio (usuarios, dominios). No da Owner de suscripción salvo elevación explícita." : "Full tenant identity control. Does not automatically grant Azure subscription Owner."}</td>
              </tr>
              <tr>
                <td><strong>Owner</strong></td>
                <td>Azure RBAC</td>
                <td>{es ? "Acceso total a recursos + gestión de permisos IAM (Contributor + User Access Admin)." : "Full resource access + IAM role assignment management."}</td>
              </tr>
              <tr>
                <td><strong>Contributor</strong></td>
                <td>Azure RBAC</td>
                <td>{es ? "Crea y administra todo tipo de recursos, pero NO puede asignar roles a otros usuarios." : "Creates and manages all resources, but CANNOT grant RBAC access to others."}</td>
              </tr>
              <tr>
                <td><strong>User Access Administrator</strong></td>
                <td>Azure RBAC</td>
                <td>{es ? "Solo administra asignaciones de acceso (IAM) sin modificar recursos." : "Manages IAM role assignments only; cannot modify compute/storage resources."}</td>
              </tr>
              <tr>
                <td><strong>Reader</strong></td>
                <td>Azure RBAC</td>
                <td>{es ? "Solo lectura: ve configuraciones y métricas, no puede modificar ni leer secretos/keys." : "Read-only view of resources; cannot modify resources or read storage keys/secrets."}</td>
              </tr>
            </tbody>
          </table>
        </div>
      ) : null}

      {tab === "network" ? (
        <div className="stack" style={{ gap: 10 }}>
          <div className="callout callout-info">
            <span className="callout-icon"><Icon name="info" size={16} /></span>
            <span>
              <strong>{es ? "Regla de oro CIDR en Azure:" : "Azure CIDR Golden Rule:"}</strong>{" "}
              {es
                ? "Azure reserva siempre 5 IPs por subred (.0 red, .1 gateway, .2/.3 DNS, última broadcast). Un /24 tiene 251 IPs utilizables; un /29 (el mínimo) tiene 3."
                : "Azure reserves 5 IPs per subnet (.0 network, .1 gateway, .2/.3 DNS, last broadcast). A /24 has 251 usable IPs; smallest /29 has 3."}
            </span>
          </div>
          <div className="table-wrap">
            <table className="az-table">
              <thead>
                <tr>
                  <th>{es ? "Servicio / Puerto" : "Service / Port"}</th>
                  <th>{es ? "Uso habitual" : "Typical Use"}</th>
                </tr>
              </thead>
              <tbody>
                <tr><td className="mono">443 (HTTPS)</td><td>{es ? "Tráfico web cifrado, Application Gateway, Private Link, Bastion." : "Encrypted web traffic, App Gateway, Private Link, Bastion."}</td></tr>
                <tr><td className="mono">22 (SSH) / 3389 (RDP)</td><td>{es ? "Administración Linux/Windows — evita abrir a 0.0.0.0/0; usa Azure Bastion." : "Linux/Windows admin — avoid 0.0.0.0/0; use Azure Bastion."}</td></tr>
                <tr><td className="mono">1433 (SQL)</td><td>{es ? "Azure SQL Database — prefiere Private Endpoint + Private DNS." : "Azure SQL Database — prefer Private Endpoint + Private DNS."}</td></tr>
                <tr><td className="mono">AzureBastionSubnet</td><td>{es ? "Nombre obligatorio de subred (/26 o mayor) para Azure Bastion." : "Required subnet name (/26 or larger) for Azure Bastion."}</td></tr>
              </tbody>
            </table>
          </div>
        </div>
      ) : null}

      {tab === "cli" ? (
        <div className="stack" style={{ gap: 8 }}>
          {[
            "az account list -o table",
            "az group create -n rg-interview-prod -l spaincentral",
            "az vm list -o table",
            "az vm start -n vm-linux-01",
            "az storage account create -n stclilab01 -g rg-cli-lab -l eastus --sku Standard_ZRS",
            "az role assignment list -o table",
            "az monitor alert list -o table",
          ].map((cmd) => (
            <code key={cmd} className="copy-line">
              {cmd}
            </code>
          ))}
        </div>
      ) : null}
    </Modal>
  );
}
