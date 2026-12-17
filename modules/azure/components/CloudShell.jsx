"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import { Modal } from "./Ui";
import { useI18n } from "@/app/providers";
import { useSession } from "./Session";
import { apiFetch } from "@/lib/client";
import { V3_AUTOCOMPLETE, V3_HELP, runAzV3 } from "@/lib/cli-v3";

const AUTOCOMPLETE_COMMANDS = [
  "help",
  "clear",
  "whoami",
  "history",
  "az account list",
  "az account show",
  "az group list",
  "az group list -o table",
  "az group show -n ",
  "az group create -n rg-cli-lab -l eastus",
  "az group delete -n ",
  "az resource list",
  "az resource list -o table",
  "az resource show -n ",
  "az vm list",
  "az vm list -o table",
  "az vm show -n ",
  "az vm start -n ",
  "az vm stop -n ",
  "az vm restart -n ",
  "az vm create -n vm-cli-01 -g rg-app-dev -l eastus --size Standard_B2s",
  "az storage account list",
  "az storage account create -n stclilab01 -g rg-cli-lab -l eastus --sku Standard_ZRS",
  "az webapp list",
  "az webapp start -n ",
  "az webapp stop -n ",
  "az webapp restart -n ",
  "az network vnet list",
  "az network nsg list",
  "az keyvault list",
  "az monitor alert list",
  "az consumption budget list",
  "az role assignment list",
  "az ad user list",
  "az lock list",
  "az lock create -n lock-cli -g rg-lab-sandbox --lock-type CanNotDelete",
  "az lock delete -n lock-cli -g rg-lab-sandbox",
  "az policy assignment list",
  "az policy state summarize",
  "az policy assignment create -n deny-eastus --policy allowed-locations -g rg-lab-sandbox --params locations=westeurope",
  "az deployment group list -g rg-web-prod",
  "az advisor recommendation list --category Security",
  "az graph query -q \"Resources | summarize count() by type\"",
  "az aks list",
  "az functionapp list",
  "az cosmosdb list",
  "az servicebus namespace list",
  "az backup vault list",
  "az network vnet subnet list --vnet-name vnet-hub",
  "az network vnet subnet create --vnet-name vnet-hub -n snet-cli --address-prefixes 10.0.10.0/24",
  "az network nsg rule list --nsg-name nsg-web",
  "az network nsg rule create --nsg-name nsg-web -n Deny-SSH --priority 200 --destination-port-ranges 22 --access Deny --source-address-prefixes Internet",
  "az keyvault secret list --vault-name kv-contoso-prod",
  "az keyvault secret set --vault-name kv-contoso-prod -n api-key --value s3cr3t",
  "az storage container list --account-name stprodcontoso01",
  "az storage container create --account-name stprodcontoso01 -n uploads --public-access off",
  "az resource move -n disk-old-sql-data --destination-group rg-lab-sandbox",
  "az storage account create -n stlakelab01 -g rg-lab-sandbox --sku Standard_ZRS --hns true",
  ...V3_AUTOCOMPLETE,
];

const LIST_TYPES = {
  aks: { type: "Microsoft.ContainerService/managedClusters", cols: ["Name", "ResourceGroup", "Location", "KubernetesVersion", "Nodes"], row: (r) => [r.name, r.resourceGroupName, r.location, r.properties?.kubernetesVersion || "—", (r.properties?.nodePools || []).reduce((s, p) => s + Number(p.count || 0), 0) || r.properties?.nodeCount || 0] },
  functionapp: { type: "Microsoft.Web/sites/functionapp", cols: ["Name", "ResourceGroup", "Location", "Runtime", "State"], row: (r) => [r.name, r.resourceGroupName, r.location, r.properties?.runtime || "—", r.status] },
  cosmosdb: { type: "Microsoft.DocumentDB/databaseAccounts", cols: ["Name", "ResourceGroup", "Location", "API", "Consistency"], row: (r) => [r.name, r.resourceGroupName, r.location, r.properties?.api || "—", r.properties?.consistency || "—"] },
  containerapp: { type: "Microsoft.App/containerApps", cols: ["Name", "ResourceGroup", "Location", "Ingress"], row: (r) => [r.name, r.resourceGroupName, r.location, r.properties?.ingress || "—"] },
  redis: { type: "Microsoft.Cache/redis", cols: ["Name", "ResourceGroup", "Location", "SKU"], row: (r) => [r.name, r.resourceGroupName, r.location, r.sku] },
  vmss: { type: "Microsoft.Compute/virtualMachineScaleSets", cols: ["Name", "ResourceGroup", "Location", "Capacity"], row: (r) => [r.name, r.resourceGroupName, r.location, r.properties?.instances ?? 0] },
};

function tokenize(raw) {
  const tokens = [];
  let current = "";
  let quote = null;
  for (let i = 0; i < raw.length; i += 1) {
    const ch = raw[i];
    if (quote) {
      if (ch === quote) quote = null;
      else current += ch;
    } else if (ch === "'" || ch === '"') {
      quote = ch;
    } else if (/\s/.test(ch)) {
      if (current) {
        tokens.push(current);
        current = "";
      }
    } else {
      current += ch;
    }
  }
  if (current) tokens.push(current);
  return tokens;
}

function parseFlags(tokens) {
  const flags = {};
  const positional = [];
  for (let i = 0; i < tokens.length; i += 1) {
    const tok = tokens[i];
    if (tok.startsWith("--")) {
      const eq = tok.indexOf("=");
      if (eq !== -1) {
        flags[tok.slice(2, eq)] = tok.slice(eq + 1);
      } else {
        const next = tokens[i + 1];
        if (next && !next.startsWith("-")) {
          flags[tok.slice(2)] = next;
          i += 1;
        } else {
          flags[tok.slice(2)] = true;
        }
      }
    } else if (tok.startsWith("-") && tok.length === 2) {
      const key = tok.slice(1);
      const next = tokens[i + 1];
      if (next && !next.startsWith("-")) {
        flags[key] = next;
        i += 1;
      } else {
        flags[key] = true;
      }
    } else {
      positional.push(tok);
    }
  }
  return { flags, positional };
}

function formatTable(headers, rows) {
  const widths = headers.map((h, idx) =>
    Math.max(h.length, ...rows.map((r) => String(r[idx] ?? "").length)) + 2
  );
  const line = (cols) => cols.map((c, idx) => String(c ?? "").padEnd(widths[idx])).join("");
  return [
    { kind: "muted", text: line(headers) },
    { kind: "muted", text: widths.map((w) => "-".repeat(Math.max(2, w - 2))).join("  ") },
    ...rows.map((r) => ({ kind: "out", text: line(r) })),
  ];
}

function formatJson(obj) {
  return JSON.stringify(obj, null, 2)
    .split("\n")
    .map((line) => ({ kind: "out", text: line }));
}

export default function CloudShell({ open, onClose }) {
  const { t } = useI18n();
  const { user, tenantName } = useSession();
  const [lines, setLines] = useState([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [cmdHistory, setCmdHistory] = useState([]);
  const [histIdx, setHistIdx] = useState(-1);
  const inputRef = useRef(null);
  const termRef = useRef(null);

  const userHandle = (user?.email || "ana@contoso.onmicrosoft.com").split("@")[0] || "azure";
  const promptLabel = `${userHandle}@Azure:~$`;

  useEffect(() => {
    if (!open) return;
    setLines((current) =>
      current.length
        ? current
        : [
            { kind: "muted", text: "Azure Cloud Shell · " + t("cs.poweredBy") },
            { kind: "out", text: t("cs.welcome") },
            { kind: "blank", text: "" },
          ]
    );
    setTimeout(() => inputRef.current?.focus(), 60);
  }, [open, t]);

  useEffect(() => {
    if (termRef.current) termRef.current.scrollTop = termRef.current.scrollHeight;
  }, [lines, busy]);

  const print = (entries) => setLines((current) => [...current, ...entries]);

  const printError = (err) => {
    if (err?.details?.message) {
      const msg = err.details.message;
      print([{ kind: "err", text: typeof msg === "object" ? msg.en : String(msg) }, { kind: "blank", text: "" }]);
      return;
    }
    if (err?.code === "forbidden") {
      print([
        {
          kind: "err",
          text: `AuthorizationFailed: The client '${user?.email || ""}' with role '${user?.role || ""}' does not have authorization to perform this action.`,
        },
        { kind: "blank", text: "" },
      ]);
      return;
    }
    if (err?.code === "duplicate") {
      print([{ kind: "err", text: "ConflictError: Resource or resource group already exists." }, { kind: "blank", text: "" }]);
      return;
    }
    if (err?.code === "not_found") {
      print([{ kind: "err", text: "ResourceNotFound: The requested item was not found." }, { kind: "blank", text: "" }]);
      return;
    }
    print([{ kind: "err", text: err?.message || t("errors.network") }, { kind: "blank", text: "" }]);
  };

  const renderOutput = (outputMode, headers, rows, jsonPayload) => {
    if (outputMode === "json") {
      print([...formatJson(jsonPayload), { kind: "blank", text: "" }]);
    } else {
      if (!rows.length) {
        print([{ kind: "muted", text: "(empty)" }, { kind: "blank", text: "" }]);
      } else {
        print([...formatTable(headers, rows), { kind: "blank", text: "" }]);
      }
    }
  };

  const run = async (raw) => {
    const command = raw.trim();
    if (!command) return;
    print([{ kind: "in", text: command }]);
    setCmdHistory((prev) => [command, ...prev.slice(0, 49)]);
    setHistIdx(-1);
    setInput("");

    const tokens = tokenize(command);
    const { flags, positional } = parseFlags(tokens);
    const outputMode = String(flags.o || flags.output || "table").toLowerCase();
    const cmd0 = (positional[0] || "").toLowerCase();

    if (cmd0 === "clear" || cmd0 === "cls") {
      setLines([]);
      return;
    }
    if (cmd0 === "whoami") {
      print([{ kind: "out", text: `${user?.email || "ana@contoso.onmicrosoft.com"} (${user?.role || "Reader"})` }, { kind: "blank", text: "" }]);
      return;
    }
    if (cmd0 === "history") {
      print([
        ...cmdHistory.slice().reverse().map((c, idx) => ({ kind: "out", text: `${String(idx + 1).padStart(3)}  ${c}` })),
        { kind: "blank", text: "" },
      ]);
      return;
    }
    if (cmd0 === "help" || (cmd0 === "az" && positional[1]?.toLowerCase() === "help")) {
      print([
        { kind: "out", text: t("cs.help") },
        { kind: "muted", text: "  az account list | show [-o json|table]" },
        { kind: "muted", text: "  az group list | show -n <rg> | create -n <rg> -l <loc> | delete -n <rg> -y" },
        { kind: "muted", text: "  az resource list | show -n <name> | delete -n <name> -y" },
        { kind: "muted", text: "  az vm list | show -n <vm> | start|stop|restart -n <vm> | create -n <vm> -g <rg> [-l <loc>] [--size <sku>]" },
        { kind: "muted", text: "  az storage account list | create -n <name> -g <rg> [-l <loc>] [--sku Standard_ZRS]" },
        { kind: "muted", text: "  az webapp list | start|stop|restart -n <app>" },
        { kind: "muted", text: "  az network vnet list | az network nsg list | az keyvault list" },
        { kind: "muted", text: "  az monitor alert list | az consumption budget list | az role assignment list | az ad user list" },
        { kind: "muted", text: "  az lock list|create|delete  ·  az policy assignment list|create  ·  az policy state summarize" },
        { kind: "muted", text: "  az deployment group list -g <rg>  ·  az advisor recommendation list [--category Cost]" },
        { kind: "muted", text: "  az graph query -q \"<KQL>\"  ·  az aks|functionapp|cosmosdb|containerapp|redis|vmss list" },
        { kind: "muted", text: "  az network vnet subnet list|create  ·  az network nsg rule list|create  ·  az resource move" },
        { kind: "muted", text: "  az keyvault secret list|set  ·  az storage container list|create  ·  az backup vault list" },
        ...V3_HELP.map((text) => ({ kind: "muted", text })),
        { kind: "muted", text: "  Tips: ArrowUp/ArrowDown for history, Tab for autocomplete, -o json for JSON output." },
        { kind: "blank", text: "" },
      ]);
      return;
    }

    if (!["az", "databricks", "func", "gh"].includes(cmd0)) {
      print([{ kind: "out", text: t("cs.notFound") }, { kind: "muted", text: t("cs.tryHelp") }, { kind: "blank", text: "" }]);
      return;
    }

    const group = (positional[1] || "").toLowerCase();
    const sub = (positional[2] || "").toLowerCase();
    const action = (positional[3] || "").toLowerCase();
    const nameFlag = flags.n || flags.name;
    const rgFlag = flags.g || flags["resource-group"];
    const locFlag = flags.l || flags.location;

    setBusy(true);
    try {
      // az account
      if (group === "account") {
        const data = await apiFetch("/api/subscriptions");
        const subs = data.items || [];
        if (sub === "list") {
          renderOutput(
            outputMode,
            ["Name", "SubscriptionId", "State", "Offer"],
            subs.map((s) => [s.name, s.id, s.state, s.offer]),
            subs
          );
          return;
        }
        if (sub === "show") {
          const primary = subs[0] || {};
          print([
            ...formatJson({
              environmentName: "AzureCloud",
              id: primary.id || "b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10",
              name: primary.name || "Production",
              state: primary.state || "Enabled",
              tenantDisplayName: tenantName || "Contoso",
              user: { name: user?.email, role: user?.role },
            }),
            { kind: "blank", text: "" },
          ]);
          return;
        }
      }

      // az group
      if (group === "group") {
        if (sub === "list") {
          const data = await apiFetch("/api/resource-groups");
          const groups = data.items || [];
          renderOutput(
            outputMode,
            ["Name", "Location", "Subscription", "Resources"],
            groups.map((g) => [g.name, g.location, g.subscriptionName || "", g.resourceCount ?? 0]),
            groups
          );
          return;
        }
        if (sub === "show") {
          if (!nameFlag) throw new Error("Usage: az group show -n <name>");
          const data = await apiFetch("/api/resource-groups");
          const match = (data.items || []).find((g) => g.name.toLowerCase() === String(nameFlag).toLowerCase());
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          print([...formatJson(match), { kind: "blank", text: "" }]);
          return;
        }
        if (sub === "create") {
          if (!nameFlag || !locFlag) throw new Error("Usage: az group create -n <name> -l <location>");
          const subsData = await apiFetch("/api/subscriptions");
          const subName = flags.subscription;
          const targetSub = subName
            ? (subsData.items || []).find(
                (s) => s.name.toLowerCase() === String(subName).toLowerCase() || s.id === subName
              )
            : (subsData.items || [])[0];
          if (!targetSub) throw new Error("Subscription not found");
          const created = await apiFetch("/api/resource-groups", {
            method: "POST",
            body: JSON.stringify({
              name: String(nameFlag),
              location: String(locFlag),
              subscriptionId: targetSub.id,
            }),
          });
          print([...formatJson(created.item), { kind: "blank", text: "" }]);
          return;
        }
        if (sub === "delete") {
          if (!nameFlag) throw new Error("Usage: az group delete -n <name> -y");
          const data = await apiFetch("/api/resource-groups");
          const match = (data.items || []).find((g) => g.name.toLowerCase() === String(nameFlag).toLowerCase());
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          await apiFetch(`/api/resource-groups/${match.id}`, { method: "DELETE" });
          print([{ kind: "out", text: `Deleted resource group '${match.name}'.` }, { kind: "blank", text: "" }]);
          return;
        }
      }

      // az resource
      if (group === "resource") {
        const data = await apiFetch("/api/resources");
        const all = data.items || [];
        if (sub === "list") {
          const filtered = rgFlag
            ? all.filter((r) => r.resourceGroupName.toLowerCase() === String(rgFlag).toLowerCase())
            : all;
          renderOutput(
            outputMode,
            ["Name", "Type", "ResourceGroup", "Location", "Status"],
            filtered.map((r) => [r.name, r.type, r.resourceGroupName, r.location, r.status]),
            filtered
          );
          return;
        }
        if (sub === "show") {
          if (!nameFlag) throw new Error("Usage: az resource show -n <name> [-g <rg>]");
          const match = all.find(
            (r) =>
              r.name.toLowerCase() === String(nameFlag).toLowerCase() &&
              (!rgFlag || r.resourceGroupName.toLowerCase() === String(rgFlag).toLowerCase())
          );
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          print([...formatJson(match), { kind: "blank", text: "" }]);
          return;
        }
        if (sub === "delete") {
          if (!nameFlag) throw new Error("Usage: az resource delete -n <name> [-g <rg>] -y");
          const match = all.find(
            (r) =>
              r.name.toLowerCase() === String(nameFlag).toLowerCase() &&
              (!rgFlag || r.resourceGroupName.toLowerCase() === String(rgFlag).toLowerCase())
          );
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          await apiFetch(`/api/resources/${match.id}`, { method: "DELETE" });
          print([{ kind: "out", text: `Deleted resource '${match.name}'.` }, { kind: "blank", text: "" }]);
          return;
        }
      }

      // az vm
      if (group === "vm") {
        const data = await apiFetch("/api/resources?type=Microsoft.Compute/virtualMachines");
        const vms = data.items || [];
        if (sub === "list") {
          renderOutput(
            outputMode,
            ["Name", "ResourceGroup", "Location", "Size", "PowerState"],
            vms.map((r) => [r.name, r.resourceGroupName, r.location, r.sku, r.status]),
            vms
          );
          return;
        }
        if (sub === "show") {
          if (!nameFlag) throw new Error("Usage: az vm show -n <name>");
          const match = vms.find((r) => r.name.toLowerCase() === String(nameFlag).toLowerCase());
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          print([...formatJson(match), { kind: "blank", text: "" }]);
          return;
        }
        if (["start", "stop", "restart"].includes(sub)) {
          if (!nameFlag) throw new Error(`Usage: az vm ${sub} -n <name>`);
          const match = vms.find(
            (r) =>
              r.name.toLowerCase() === String(nameFlag).toLowerCase() &&
              (!rgFlag || r.resourceGroupName.toLowerCase() === String(rgFlag).toLowerCase())
          );
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          const res = await apiFetch(`/api/resources/${match.id}`, {
            method: "PATCH",
            body: JSON.stringify({ action: sub }),
          });
          print([
            { kind: "out", text: `VM '${match.name}' -> ${res.item?.status || sub}` },
            { kind: "blank", text: "" },
          ]);
          return;
        }
        if (sub === "create") {
          if (!nameFlag || !rgFlag) throw new Error("Usage: az vm create -n <name> -g <rg> [-l <location>] [--size Standard_B2s]");
          const rgData = await apiFetch("/api/resource-groups");
          const rgObj = (rgData.items || []).find((g) => g.name.toLowerCase() === String(rgFlag).toLowerCase());
          if (!rgObj) throw new Error(`Resource group '${rgFlag}' not found.`);
          const size = String(flags.size || "Standard_B2s");
          const os = String(flags.image || flags.os || "Ubuntu 24.04 LTS");
          const created = await apiFetch("/api/resources", {
            method: "POST",
            body: JSON.stringify({
              name: String(nameFlag),
              type: "Microsoft.Compute/virtualMachines",
              resourceGroupId: rgObj.id,
              location: String(locFlag || rgObj.location),
              sku: size,
              properties: { size, os, adminUser: "azureuser", vnet: "vnet-hub", publicIp: false },
            }),
          });
          print([...formatJson(created.item), { kind: "blank", text: "" }]);
          return;
        }
      }

      // az storage account
      if (group === "storage" && sub === "account") {
        const data = await apiFetch("/api/resources?type=Microsoft.Storage/storageAccounts");
        const accounts = data.items || [];
        if (action === "list") {
          renderOutput(
            outputMode,
            ["Name", "ResourceGroup", "Location", "SKU", "AccessTier"],
            accounts.map((r) => [r.name, r.resourceGroupName, r.location, r.sku, r.properties?.accessTier || "Hot"]),
            accounts
          );
          return;
        }
        if (action === "create") {
          if (!nameFlag || !rgFlag) {
            throw new Error("Usage: az storage account create -n <name> -g <rg> [-l <location>] [--sku Standard_LRS]");
          }
          const rgData = await apiFetch("/api/resource-groups");
          const rgObj = (rgData.items || []).find((g) => g.name.toLowerCase() === String(rgFlag).toLowerCase());
          if (!rgObj) throw new Error(`Resource group '${rgFlag}' not found.`);
          const sku = String(flags.sku || "Standard_LRS");
          const [perf = "Standard", replication = "LRS"] = sku.split("_");
          const created = await apiFetch("/api/resources", {
            method: "POST",
            body: JSON.stringify({
              name: String(nameFlag),
              type: "Microsoft.Storage/storageAccounts",
              resourceGroupId: rgObj.id,
              location: String(locFlag || rgObj.location),
              sku,
              properties: {
                perf,
                replication,
                kind: "StorageV2",
                accessTier: "Hot",
                isHnsEnabled: ["true", "yes", "1"].includes(String(flags.hns ?? flags["enable-hierarchical-namespace"] ?? "").toLowerCase()) || flags.hns === true,
              },
            }),
          });
          print([...formatJson(created.item), { kind: "blank", text: "" }]);
          return;
        }
      }

      // az webapp
      if (group === "webapp") {
        const data = await apiFetch("/api/resources?type=Microsoft.Web/sites");
        const apps = data.items || [];
        if (sub === "list") {
          renderOutput(
            outputMode,
            ["Name", "ResourceGroup", "Location", "Runtime", "State"],
            apps.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.runtime || "—", r.status]),
            apps
          );
          return;
        }
        if (["start", "stop", "restart"].includes(sub)) {
          if (!nameFlag) throw new Error(`Usage: az webapp ${sub} -n <name>`);
          const match = apps.find((r) => r.name.toLowerCase() === String(nameFlag).toLowerCase());
          if (!match) {
            const e = new Error("not_found");
            e.code = "not_found";
            throw e;
          }
          const res = await apiFetch(`/api/resources/${match.id}`, {
            method: "PATCH",
            body: JSON.stringify({ action: sub }),
          });
          print([{ kind: "out", text: `WebApp '${match.name}' -> ${res.item?.status || sub}` }, { kind: "blank", text: "" }]);
          return;
        }
      }

      // az network vnet / nsg list
      if (group === "network" && sub === "vnet" && action === "list") {
        const data = await apiFetch("/api/resources?type=Microsoft.Network/virtualNetworks");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["Name", "ResourceGroup", "Location", "AddressSpace", "Subnets"],
          items.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.addressSpace || "—", r.properties?.subnets ?? 0]),
          items
        );
        return;
      }
      if (group === "network" && sub === "nsg" && action === "list") {
        const data = await apiFetch("/api/resources?type=Microsoft.Network/networkSecurityGroups");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["Name", "ResourceGroup", "Location", "InboundPorts"],
          items.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.inboundPorts || "—"]),
          items
        );
        return;
      }

      // az keyvault list
      if (group === "keyvault" && sub === "list") {
        const data = await apiFetch("/api/resources?type=Microsoft.KeyVault/vaults");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["Name", "ResourceGroup", "Location", "SKU", "PurgeProtection"],
          items.map((r) => [r.name, r.resourceGroupName, r.location, r.sku, String(!!r.properties?.purgeProtection)]),
          items
        );
        return;
      }

      // az monitor alert list
      if (group === "monitor" && sub === "alert" && action === "list") {
        const data = await apiFetch("/api/alerts");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["Name", "Severity", "Target", "Enabled"],
          items.map((a) => [a.name, a.severity, a.resourceName || "—", String(a.enabled)]),
          items
        );
        return;
      }

      // az consumption budget list
      if (group === "consumption" && sub === "budget" && action === "list") {
        const data = await apiFetch("/api/budgets");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["Name", "Subscription", "Amount", "Spent", "Period"],
          items.map((b) => [b.name, b.subscriptionName, b.amount, b.spent, b.period]),
          items
        );
        return;
      }

      // az role assignment list
      if (group === "role" && sub === "assignment" && action === "list") {
        const data = await apiFetch("/api/roles");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["Principal", "Role", "Scope"],
          items.map((r) => [r.principalEmail, r.role, r.scopeLabel]),
          items
        );
        return;
      }

      // az ad user list
      if (group === "ad" && sub === "user" && action === "list") {
        const data = await apiFetch("/api/users");
        const items = data.items || [];
        renderOutput(
          outputMode,
          ["DisplayName", "UPN", "DirectoryRole"],
          items.map((u) => [u.displayName, u.email, u.role]),
          items
        );
        return;
      }

      const notFound = () => {
        const e = new Error("not_found");
        e.code = "not_found";
        return e;
      };
      const findByType = async (type, name) => {
        const data = await apiFetch(`/api/resources?type=${encodeURIComponent(type)}`);
        const match = (data.items || []).find((r) => r.name.toLowerCase() === String(name || "").toLowerCase());
        if (!match) throw notFound();
        return match;
      };
      const patchCollection = async (resource, key, rows) =>
        apiFetch(`/api/resources/${resource.id}`, { method: "PATCH", body: JSON.stringify({ properties: { [key]: rows } }) });
      const findGroup = async (name) => {
        const data = await apiFetch("/api/resource-groups");
        const match = (data.items || []).find((g) => g.name.toLowerCase() === String(name || "").toLowerCase());
        if (!match) throw notFound();
        return match;
      };

      // Listas genéricas por tipo: az aks list, az functionapp list...
      if (LIST_TYPES[group] && sub === "list") {
        const spec = LIST_TYPES[group];
        const data = await apiFetch(`/api/resources?type=${encodeURIComponent(spec.type)}`);
        const items = data.items || [];
        renderOutput(outputMode, spec.cols, items.map(spec.row), items);
        return;
      }
      if (group === "servicebus" && sub === "namespace" && action === "list") {
        const data = await apiFetch("/api/resources?type=Microsoft.ServiceBus/namespaces");
        const items = data.items || [];
        renderOutput(outputMode, ["Name", "ResourceGroup", "SKU", "Queues"], items.map((r) => [r.name, r.resourceGroupName, r.sku, (r.properties?.queues || []).length]), items);
        return;
      }
      if (group === "backup" && sub === "vault" && action === "list") {
        const data = await apiFetch("/api/resources?type=Microsoft.RecoveryServices/vaults");
        const items = data.items || [];
        renderOutput(outputMode, ["Name", "ResourceGroup", "Redundancy", "ProtectedItems"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.redundancy || "—", (r.properties?.backupItems || []).length]), items);
        return;
      }

      // az lock
      if (group === "lock") {
        if (sub === "list") {
          const data = await apiFetch("/api/locks");
          let items = data.items || [];
          if (rgFlag) {
            const g = await findGroup(rgFlag);
            items = items.filter((l) => l.scope === `rg:${g.id}`);
          }
          renderOutput(outputMode, ["Name", "Level", "Scope", "Notes"], items.map((l) => [l.name, l.level, l.scopeLabel, l.notes || ""]), items);
          return;
        }
        if (sub === "create") {
          if (!nameFlag || !rgFlag) throw new Error("Usage: az lock create -n <name> -g <rg> --lock-type CanNotDelete|ReadOnly [--resource <name>]");
          const g = await findGroup(rgFlag);
          let scope = `rg:${g.id}`;
          if (flags.resource) {
            const all = await apiFetch(`/api/resources?resourceGroupId=${g.id}`);
            const r = (all.items || []).find((x) => x.name.toLowerCase() === String(flags.resource).toLowerCase());
            if (!r) throw notFound();
            scope = `resource:${r.id}`;
          }
          const created = await apiFetch("/api/locks", {
            method: "POST",
            body: JSON.stringify({ name: String(nameFlag), scope, level: String(flags["lock-type"] || "CanNotDelete"), notes: String(flags.notes || "") }),
          });
          print([...formatJson(created.item), { kind: "blank", text: "" }]);
          return;
        }
        if (sub === "delete") {
          if (!nameFlag) throw new Error("Usage: az lock delete -n <name> [-g <rg>]");
          const data = await apiFetch("/api/locks");
          const match = (data.items || []).find((l) => l.name.toLowerCase() === String(nameFlag).toLowerCase());
          if (!match) throw notFound();
          await apiFetch(`/api/locks/${match.id}`, { method: "DELETE" });
          print([{ kind: "out", text: `Deleted lock '${match.name}'.` }, { kind: "blank", text: "" }]);
          return;
        }
      }

      // az policy
      if (group === "policy") {
        const data = await apiFetch("/api/policy");
        if (sub === "assignment" && action === "list") {
          const items = data.assignments || [];
          renderOutput(outputMode, ["Name", "Policy", "Effect", "Scope", "Compliance"], items.map((a) => [a.name, a.policyId, a.effect, a.scopeLabel, `${a.compliancePct}%`]), items);
          return;
        }
        if (sub === "assignment" && action === "create") {
          if (!nameFlag || !flags.policy) throw new Error("Usage: az policy assignment create -n <name> --policy <definitionId> [-g <rg>] [--effect Deny|Audit|Modify] [--params k=v]");
          let scope = "tenant";
          if (rgFlag) scope = `rg:${(await findGroup(rgFlag)).id}`;
          const parameters = {};
          if (flags.params) {
            for (const pair of String(flags.params).split(";")) {
              const [k, ...v] = pair.split("=");
              if (k) parameters[k.trim()] = v.join("=").trim();
            }
          }
          const created = await apiFetch("/api/policy", {
            method: "POST",
            body: JSON.stringify({ name: String(nameFlag), policyId: String(flags.policy), scope, effect: flags.effect ? String(flags.effect) : undefined, parameters }),
          });
          print([...formatJson(created.item), { kind: "blank", text: "" }]);
          return;
        }
        if (sub === "definition" && action === "list") {
          const items = data.definitions || [];
          renderOutput(outputMode, ["Name", "Category", "Effects"], items.map((d) => [d.id, d.category, d.effects.join("/")]), items);
          return;
        }
        if (sub === "state") {
          const sum = data.summary || {};
          print([
            ...formatJson({ resourcesEvaluated: sum.resourcesEvaluated, nonCompliantResources: sum.nonCompliantResources, compliancePercentage: sum.compliancePct }),
            ...(data.nonCompliant || []).slice(0, 20).map((x) => ({ kind: "muted", text: `  NonCompliant  ${x.resourceName.padEnd(26)} ${x.assignmentName}` })),
            { kind: "blank", text: "" },
          ]);
          return;
        }
      }

      // az deployment group list
      if (group === "deployment" && sub === "group" && action === "list") {
        let url = "/api/deployments";
        if (rgFlag) url += `?resourceGroupId=${(await findGroup(rgFlag)).id}`;
        const data = await apiFetch(url);
        const items = data.items || [];
        renderOutput(outputMode, ["Name", "ResourceGroup", "State", "Mode", "Timestamp"], items.map((d) => [d.name, d.resourceGroupName, d.status, d.mode, d.createdAt]), items);
        return;
      }

      // az advisor recommendation list
      if (group === "advisor" && sub === "recommendation" && action === "list") {
        const data = await apiFetch("/api/advisor");
        let items = data.recommendations || [];
        if (flags.category) items = items.filter((r) => r.category.toLowerCase() === String(flags.category).toLowerCase());
        renderOutput(outputMode, ["Category", "Impact", "Resource", "Recommendation"], items.map((r) => [r.category, r.impact, r.resourceName, r.title.en]), items);
        return;
      }

      // az graph query
      if (group === "graph" && sub === "query") {
        const q = flags.q || flags["graph-query"];
        if (!q) throw new Error('Usage: az graph query -q "Resources | where type =~ \'microsoft.compute/virtualmachines\'"');
        const [{ runKql }, res, rgs] = await Promise.all([import("@/lib/kql"), apiFetch("/api/resources"), apiFetch("/api/resource-groups")]);
        const tables = {
          Resources: (res.items || []).map((r) => ({ name: r.name, type: r.type.toLowerCase(), location: r.location, resourceGroup: r.resourceGroupName, subscriptionId: r.subscriptionId, sku: r.sku, status: r.status, tags: r.tags, properties: r.properties, monthlyCost: r.monthlyCost })),
          ResourceContainers: (rgs.items || []).map((g) => ({ name: g.name, type: "microsoft.resources/subscriptions/resourcegroups", location: g.location, subscriptionId: g.subscriptionId, tags: g.tags })),
        };
        const result = runKql(String(q), tables);
        const show = (v) => (v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));
        renderOutput(outputMode, result.columns, result.rows.map((row) => result.columns.map((c) => show(row[c]))), { count: result.rows.length, data: result.rows });
        return;
      }

      // az resource move
      if (group === "resource" && sub === "move") {
        const dest = flags["destination-group"];
        if (!nameFlag || !dest) throw new Error("Usage: az resource move -n <name> --destination-group <rg>");
        const all = await apiFetch("/api/resources");
        const match = (all.items || []).find((r) => r.name.toLowerCase() === String(nameFlag).toLowerCase());
        if (!match) throw notFound();
        const g = await findGroup(dest);
        await apiFetch(`/api/resources/${match.id}`, { method: "PATCH", body: JSON.stringify({ action: "move", targetResourceGroupId: g.id }) });
        print([{ kind: "out", text: `Moved '${match.name}' to resource group '${g.name}'.` }, { kind: "blank", text: "" }]);
        return;
      }

      // az network vnet subnet
      if (group === "network" && sub === "vnet" && action === "subnet") {
        const op = (positional[4] || "").toLowerCase();
        const vnet = await findByType("Microsoft.Network/virtualNetworks", flags["vnet-name"]);
        const rows = vnet.properties?.subnetList || [];
        if (op === "list") {
          renderOutput(outputMode, ["Name", "AddressPrefix", "NSG"], rows.map((r) => [r.name, r.prefix, r.nsg || ""]), rows);
          return;
        }
        if (op === "create") {
          if (!nameFlag || !flags["address-prefixes"]) throw new Error("Usage: az network vnet subnet create --vnet-name <vnet> -n <name> --address-prefixes <cidr>");
          await patchCollection(vnet, "subnetList", [...rows, { name: String(nameFlag), prefix: String(flags["address-prefixes"]), nsg: String(flags["network-security-group"] || ""), delegation: "None", privateEndpointPolicies: false }]);
          print([{ kind: "out", text: `Subnet '${nameFlag}' (${flags["address-prefixes"]}) created in '${vnet.name}'.` }, { kind: "blank", text: "" }]);
          return;
        }
      }

      // az network nsg rule
      if (group === "network" && sub === "nsg" && action === "rule") {
        const op = (positional[4] || "").toLowerCase();
        const nsg = await findByType("Microsoft.Network/networkSecurityGroups", flags["nsg-name"]);
        const rows = nsg.properties?.securityRules || [];
        if (op === "list") {
          const sorted = rows.slice().sort((a, b) => a.priority - b.priority);
          renderOutput(outputMode, ["Priority", "Name", "Direction", "Access", "Port", "Source"], sorted.map((r) => [r.priority, r.name, r.direction, r.access, r.port, r.source]), sorted);
          return;
        }
        if (op === "create") {
          if (!nameFlag || !flags.priority) throw new Error("Usage: az network nsg rule create --nsg-name <nsg> -n <name> --priority <100-4096> [--destination-port-ranges 22] [--access Allow|Deny] [--direction Inbound|Outbound]");
          await patchCollection(nsg, "securityRules", [
            ...rows,
            {
              priority: Number(flags.priority),
              name: String(nameFlag),
              direction: String(flags.direction || "Inbound"),
              port: String(flags["destination-port-ranges"] || "*"),
              protocol: String(flags.protocol || "TCP").toUpperCase() === "*" ? "Any" : String(flags.protocol || "TCP").toUpperCase(),
              source: String(flags["source-address-prefixes"] || "Any"),
              destination: String(flags["destination-address-prefixes"] || "Any"),
              access: String(flags.access || "Allow"),
            },
          ]);
          print([{ kind: "out", text: `Rule '${nameFlag}' created in '${nsg.name}'.` }, { kind: "blank", text: "" }]);
          return;
        }
      }

      // az keyvault secret
      if (group === "keyvault" && sub === "secret") {
        const vault = await findByType("Microsoft.KeyVault/vaults", flags["vault-name"]);
        const rows = vault.properties?.secrets || [];
        if (action === "list") {
          renderOutput(outputMode, ["Name", "Enabled", "Expires"], rows.map((r) => [r.name, String(r.enabled !== false), r.expires || ""]), rows.map(({ value, ...rest }) => rest));
          return;
        }
        if (action === "set") {
          if (!nameFlag || flags.value == null) throw new Error("Usage: az keyvault secret set --vault-name <kv> -n <name> --value <value>");
          const version = Math.random().toString(16).slice(2, 8);
          const next = rows.filter((r) => r.name.toLowerCase() !== String(nameFlag).toLowerCase());
          next.push({ name: String(nameFlag), value: String(flags.value), enabled: true, expires: String(flags.expires || ""), version });
          await patchCollection(vault, "secrets", next);
          print([...formatJson({ id: `https://${vault.name}.vault.azure.net/secrets/${nameFlag}/${version}`, name: nameFlag, attributes: { enabled: true } }), { kind: "blank", text: "" }]);
          return;
        }
        if (action === "show") {
          const match = rows.find((r) => r.name.toLowerCase() === String(nameFlag || "").toLowerCase());
          if (!match) throw notFound();
          print([...formatJson({ name: match.name, value: match.value, version: match.version }), { kind: "blank", text: "" }]);
          return;
        }
      }

      // az storage container
      if (group === "storage" && sub === "container") {
        const account = await findByType("Microsoft.Storage/storageAccounts", flags["account-name"]);
        const rows = account.properties?.containers || [];
        if (action === "list") {
          renderOutput(outputMode, ["Name", "PublicAccess", "Blobs"], rows.map((r) => [r.name, r.publicAccess, r.blobs ?? 0]), rows);
          return;
        }
        if (action === "create") {
          if (!nameFlag) throw new Error("Usage: az storage container create --account-name <account> -n <name> [--public-access off|blob|container]");
          const accessMap = { off: "Private", blob: "Blob", container: "Container" };
          await patchCollection(account, "containers", [
            ...rows,
            { name: String(nameFlag), publicAccess: accessMap[String(flags["public-access"] || "off").toLowerCase()] || "Private", immutable: false, blobs: 0 },
          ]);
          print([...formatJson({ created: true }), { kind: "blank", text: "" }]);
          return;
        }
      }

      // Etapa 3: Databricks, App Configuration, Entra ID, Event Hubs, Monitor, SQL, AKS, ARO, DevOps...
      const handled = await runAzV3({ cmd0, positional, flags, outputMode, print, renderOutput, formatJson, apiFetch, notFound, findGroup, patchCollection });
      if (handled) return;

      print([{ kind: "out", text: t("cs.notFound") }, { kind: "muted", text: t("cs.tryHelp") }, { kind: "blank", text: "" }]);
    } catch (err) {
      printError(err);
    } finally {
      setBusy(false);
    }
  };

  const handleKeyDown = (event) => {
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!cmdHistory.length) return;
      const nextIdx = Math.min(cmdHistory.length - 1, histIdx + 1);
      setHistIdx(nextIdx);
      setInput(cmdHistory[nextIdx]);
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      if (histIdx <= 0) {
        setHistIdx(-1);
        setInput("");
      } else {
        const nextIdx = histIdx - 1;
        setHistIdx(nextIdx);
        setInput(cmdHistory[nextIdx]);
      }
    } else if (event.key === "Tab") {
      event.preventDefault();
      const q = input.toLowerCase();
      if (!q) return;
      const match = AUTOCOMPLETE_COMMANDS.find((c) => c.toLowerCase().startsWith(q));
      if (match) setInput(match);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={t("cs.title")}
      dark
      wide
      footer={
        <>
          <span className="left" style={{ fontSize: 11, color: "#858585" }}>
            <Icon name="terminal" size={12} style={{ verticalAlign: "-2px", marginRight: 4 }} />
            {t("cs.interactiveNote")}
          </span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setLines([])}
            style={{ background: "#262626", borderColor: "#3f3f3f", color: "#d4d4d4" }}
          >
            {t("cs.clear")}
          </button>
          <button type="button" className="btn btn-sm" onClick={onClose} style={{ background: "#262626", borderColor: "#3f3f3f", color: "#d4d4d4" }}>
            {t("common.close")}
          </button>
        </>
      }
    >
      <div className="cs-body" style={{ margin: "-20px", borderRadius: 0 }}>
        <div className="cs-terminal" ref={termRef}>
          {lines.map((line, index) =>
            line.kind === "blank" ? (
              <div key={index} className="cs-line">
                &nbsp;
              </div>
            ) : (
              <div
                key={index}
                className={`cs-line ${
                  line.kind === "in"
                    ? "cs-accent"
                    : line.kind === "muted"
                      ? "cs-muted"
                      : line.kind === "err"
                        ? "cs-err"
                        : ""
                }`}
              >
                {line.kind === "in" ? (
                  <>
                    <span className="cs-prompt">{promptLabel}</span> {line.text}
                  </>
                ) : (
                  line.text
                )}
              </div>
            )
          )}
          {busy ? (
            <div className="cs-line cs-muted">
              <span className="spinner" style={{ width: 11, height: 11, borderWidth: 1.5, verticalAlign: "-1px", marginRight: 6 }} />
              Running…
            </div>
          ) : null}
        </div>
        <form
          className="cs-input-row"
          onSubmit={(event) => {
            event.preventDefault();
            run(input);
          }}
        >
          <span className="cs-prompt">{promptLabel}</span>
          <input
            ref={inputRef}
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={t("cs.placeholder")}
            autoComplete="off"
            spellCheck={false}
          />
        </form>
      </div>
    </Modal>
  );
}
