import { parseTags } from "./api";
import { safeProps } from "./catalog";
import { isInternetSource, portMatches } from "./network";

function evaluateLab1(db, t) {
  const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND lower(name) = 'rg-interview-prod'").get(t);
  const rgTags = rg ? parseTags(rg.tags) : {};
  const storage = rg
    ? db
        .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? AND type = 'Microsoft.Storage/storageAccounts'")
        .all(t, rg.id)
    : [];
  const matchingStorage = storage.find((row) => {
    const props = safeProps(row);
    return props.replication === "GRS" && props.accessTier === "Hot";
  });

  return [
    {
      id: "rg",
      passed: !!rg && rg.location === "spaincentral",
      labelEs: "Grupo «rg-interview-prod» en región «spaincentral»",
      labelEn: "Resource group «rg-interview-prod» in «spaincentral»",
    },
    {
      id: "tags",
      passed: !!rg && String(rgTags.env || "").toLowerCase() === "prod" && Boolean(String(rgTags.owner || "").trim()),
      labelEs: "Etiquetas «env: prod» y «owner» en el grupo de recursos",
      labelEn: "Tags «env: prod» and «owner» on the resource group",
    },
    {
      id: "storage",
      passed: !!matchingStorage,
      labelEs: "Storage Account dentro del grupo con replicación GRS y nivel Hot",
      labelEn: "Storage Account in the group with GRS replication and Hot tier",
    },
  ];
}

function evaluateLab2(db, t) {
  const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND lower(name) = 'rg-app-dev'").get(t);
  const vms = rg
    ? db
        .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? AND type = 'Microsoft.Compute/virtualMachines'")
        .all(t, rg.id)
    : [];

  const ubuntuVm = vms.find((row) => String(safeProps(row).os || "").toLowerCase().includes("ubuntu"));
  const optimalVm = vms.find((row) => {
    const p = safeProps(row);
    return (
      String(p.os || "").toLowerCase().includes("ubuntu") &&
      (row.sku === "Standard_B2s" || p.size === "Standard_B2s") &&
      !p.publicIp
    );
  });
  const runningOptimal = vms.find((row) => {
    const p = safeProps(row);
    return (
      String(p.os || "").toLowerCase().includes("ubuntu") &&
      (row.sku === "Standard_B2s" || p.size === "Standard_B2s") &&
      !p.publicIp &&
      row.status === "Running"
    );
  });

  return [
    {
      id: "ubuntu",
      passed: !!ubuntuVm,
      labelEs: "VM con sistema operativo Ubuntu en «rg-app-dev»",
      labelEn: "Ubuntu VM inside «rg-app-dev»",
    },
    {
      id: "hardened",
      passed: !!optimalVm,
      labelEs: "Tamaño Standard_B2s y sin IP pública",
      labelEn: "Standard_B2s size with Public IP disabled",
    },
    {
      id: "running",
      passed: !!runningOptimal,
      labelEs: "VM en estado Running (En ejecución)",
      labelEn: "VM in Running state",
    },
  ];
}

function evaluateLab3(db, t) {
  const vnets = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.Network/virtualNetworks'").all(t);
  const nsgs = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.Network/networkSecurityGroups'").all(t);
  const kvs = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.KeyVault/vaults'").all(t);

  const matchingVnet = vnets.find((row) => {
    const p = safeProps(row);
    return String(p.addressSpace || "").trim() === "10.20.0.0/16" && Number(p.subnets || 0) >= 2;
  });

  const matchingNsg = nsgs.find((row) => {
    const p = safeProps(row);
    const ports = String(p.inboundPorts || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    return ports.length === 1 && ports[0] === "443";
  });

  const matchingKv = kvs.find((row) => !!safeProps(row).purgeProtection && row.id !== "res-kv-prod");

  return [
    {
      id: "vnet",
      passed: !!matchingVnet,
      labelEs: "VNet con espacio 10.20.0.0/16 y >= 2 subredes",
      labelEn: "VNet with 10.20.0.0/16 address space and >= 2 subnets",
    },
    {
      id: "nsg",
      passed: !!matchingNsg,
      labelEs: "NSG permitiendo únicamente el puerto 443",
      labelEn: "NSG allowing only inbound port 443",
    },
    {
      id: "kv",
      passed: !!matchingKv,
      labelEs: "Nuevo Key Vault con protección de purga habilitada",
      labelEn: "New Key Vault with purge protection enabled",
    },
  ];
}

function evaluateLab4(db, t) {
  const carlos = db.prepare("SELECT * FROM az_users WHERE tenant_id = ? AND lower(email) = 'carlos@contoso.onmicrosoft.com'").get(t);
  const sandbox = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND lower(name) = 'rg-lab-sandbox'").get(t);
  const assignment =
    carlos && sandbox
      ? db
          .prepare("SELECT * FROM az_role_assignments WHERE tenant_id = ? AND principal_id = ? AND scope = ? AND role = 'Contributor'")
          .get(t, carlos.id, `rg:${sandbox.id}`)
      : null;

  return [
    {
      id: "user",
      passed: !!carlos && carlos.role === "Reader",
      labelEs: "Usuario carlos@contoso.onmicrosoft.com con rol de directorio Reader",
      labelEn: "User carlos@contoso.onmicrosoft.com with Reader directory role",
    },
    {
      id: "rbac",
      passed: !!assignment,
      labelEs: "Asignación RBAC «Contributor» para Carlos en scope «rg-lab-sandbox»",
      labelEn: "RBAC «Contributor» assignment for Carlos scoped to «rg-lab-sandbox»",
    },
  ];
}

function evaluateLab5(db, t) {
  const sev1Prod = db
    .prepare(
      `SELECT a.* FROM az_alerts a
       JOIN az_resources r ON r.tenant_id = a.tenant_id AND r.id = a.resource_id
       JOIN az_resource_groups g ON g.tenant_id = r.tenant_id AND g.id = r.resource_group_id
       JOIN az_subscriptions s ON s.tenant_id = g.tenant_id AND s.id = g.subscription_id
       WHERE a.tenant_id = ? AND a.severity = 'Sev1' AND a.enabled = 1 AND lower(s.name) = 'production' AND a.id <> 'al-2'`
    )
    .get(t);
  const sqlAlert = db.prepare("SELECT * FROM az_alerts WHERE tenant_id = ? AND (id = 'al-4' OR lower(name) = 'alert-sql-dtu')").get(t);

  return [
    {
      id: "sev1",
      passed: !!sev1Prod,
      labelEs: "Nueva alerta habilitada de severidad Sev1 en suscripción Production",
      labelEn: "New enabled Sev1 alert rule targeting a Production resource",
    },
    {
      id: "sql",
      passed: !!sqlAlert && !!sqlAlert.enabled,
      labelEs: "Regla «alert-sql-dtu» habilitada",
      labelEn: "Rule «alert-sql-dtu» enabled",
    },
  ];
}

function evaluateLab6(db, t) {
  const devSub = db.prepare("SELECT * FROM az_subscriptions WHERE tenant_id = ? AND lower(name) = 'development'").get(t);
  const budget = devSub
    ? db
        .prepare("SELECT * FROM az_budgets WHERE tenant_id = ? AND subscription_id = ? AND period = 'Monthly' AND amount <= 1000 AND amount > 0")
        .get(t, devSub.id)
    : null;
  const webApp = db
    .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.Web/sites' AND id <> 'res-app-web'")
    .all(t)
    .find((row) => !!safeProps(row).httpsOnly);

  return [
    {
      id: "budget",
      passed: !!budget,
      labelEs: "Presupuesto mensual en Development <= 1000",
      labelEn: "Monthly budget in Development <= 1000",
    },
    {
      id: "webapp",
      passed: !!webApp,
      labelEs: "Nueva Web App desplegada con «Solo HTTPS» activado",
      labelEn: "New Web App deployed with «HTTPS Only» enabled",
    },
  ];
}

function evaluateLab7(db, t) {
  const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND lower(name) = 'rg-cli-lab'").get(t);
  const st = rg
    ? db
        .prepare(
          "SELECT * FROM az_resources WHERE tenant_id = ? AND resource_group_id = ? AND type = 'Microsoft.Storage/storageAccounts' AND lower(name) = 'stclilab01'"
        )
        .get(t, rg.id)
    : null;
  const zrs = st ? safeProps(st).replication === "ZRS" || st.sku === "Standard_ZRS" : false;

  return [
    {
      id: "rg-cli",
      passed: !!rg,
      labelEs: "Grupo «rg-cli-lab» creado (p. ej. vía Cloud Shell)",
      labelEn: "Resource group «rg-cli-lab» created (e.g., via Cloud Shell)",
    },
    {
      id: "st-cli",
      passed: !!st && zrs,
      labelEs: "Storage «stclilab01» dentro de «rg-cli-lab» con SKU Standard_ZRS",
      labelEn: "Storage «stclilab01» inside «rg-cli-lab» with Standard_ZRS SKU",
    },
  ];
}

function evaluateLab8(db, t) {
  const acr = db
    .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.ContainerRegistry/registries'")
    .all(t)
    .find((row) => {
      const p = safeProps(row);
      return (row.sku === "Premium" || p.skuName === "Premium") && !p.adminUser;
    });

  const logWs = db
    .prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND (id = 'res-log' OR lower(name) = 'log-contoso')")
    .get(t);
  const retention = logWs ? Number(safeProps(logWs).retention || 0) : 0;

  return [
    {
      id: "acr",
      passed: !!acr,
      labelEs: "ACR con SKU Premium y usuario administrador deshabilitado",
      labelEn: "ACR with Premium SKU and admin user disabled",
    },
    {
      id: "retention",
      passed: retention >= 90,
      labelEs: "Log Analytics «log-contoso» con retención >= 90 días",
      labelEn: "Log Analytics «log-contoso» retention >= 90 days",
    },
  ];
}

function propsOf(db, t, name, type) {
  const row = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND lower(name) = lower(?) AND type = ?").get(t, name, type);
  return row ? { row, props: safeProps(row) } : null;
}

function evaluateLab9(db, t) {
  const rg = db.prepare("SELECT * FROM az_resource_groups WHERE tenant_id = ? AND (id = 'rg-lab-sandbox' OR lower(name) = 'rg-lab-sandbox')").get(t);
  const scopes = rg ? ["tenant", `subscription:${rg.subscription_id}`, `rg:${rg.id}`] : [];
  const assignments = db.prepare("SELECT * FROM az_policy_assignments WHERE tenant_id = ? AND enabled = 1").all(t);
  const locationPolicy = assignments.find((a) => {
    if (a.policy_id !== "allowed-locations" || a.effect !== "Deny" || !scopes.includes(a.scope)) return false;
    let params = {};
    try {
      params = JSON.parse(a.parameters || "{}");
    } catch {}
    const list = String(params.locations || "").toLowerCase().split(",").map((x) => x.trim());
    return !list.includes("eastus") && !list.includes("eastus2");
  });
  const lock = rg ? db.prepare("SELECT * FROM az_locks WHERE tenant_id = ? AND scope = ?").get(t, `rg:${rg.id}`) : null;
  const modify = assignments.find((a) => a.policy_id === "inherit-rg-tag" && a.effect === "Modify");
  return [
    { id: "policy", passed: !!locationPolicy, labelEs: "«Ubicaciones permitidas» (Deny) cubre rg-lab-sandbox sin regiones de EE. UU.", labelEn: "«Allowed locations» (Deny) covers rg-lab-sandbox without US regions" },
    { id: "lock", passed: !!lock, labelEs: "Bloqueo sobre «rg-lab-sandbox»", labelEn: "Lock on «rg-lab-sandbox»" },
    { id: "modify", passed: !!modify, labelEs: "Directiva Modify para heredar etiquetas del grupo", labelEn: "Modify policy to inherit resource group tags" },
  ];
}

function evaluateLab10(db, t) {
  const hub = propsOf(db, t, "vnet-hub", "Microsoft.Network/virtualNetworks");
  const subnet = (hub?.props.subnetList || []).find((s) => s.name === "snet-app");
  const nsg = propsOf(db, t, "nsg-web", "Microsoft.Network/networkSecurityGroups");
  const rules = (nsg?.props.securityRules || [])
    .filter((r) => r.direction !== "Outbound" && portMatches(r.port, 3389) && ["any", "*", "tcp"].includes(String(r.protocol).toLowerCase()) && (isInternetSource(r.source) || String(r.source).toLowerCase() === "internet"))
    .sort((a, b) => Number(a.priority) - Number(b.priority));
  const rdpDenied = !!nsg && (!rules.length || rules[0].access === "Deny");
  const peering = (hub?.props.peerings || []).find((p) => String(p.remoteVnet).toLowerCase() === "vnet-spoke-app" && p.state === "Connected");
  return [
    { id: "subnet", passed: !!subnet, labelEs: "Subred «snet-app» en vnet-hub", labelEn: "Subnet «snet-app» in vnet-hub" },
    { id: "rdp", passed: rdpDenied, labelEs: "RDP (3389) desde Internet denegado en nsg-web", labelEn: "RDP (3389) from Internet denied on nsg-web" },
    { id: "peering", passed: !!peering, labelEs: "Peering vnet-hub → vnet-spoke-app conectado", labelEn: "Peering vnet-hub → vnet-spoke-app connected" },
  ];
}

function evaluateLab11(db, t) {
  const vaults = db.prepare("SELECT * FROM az_resources WHERE tenant_id = ? AND type = 'Microsoft.RecoveryServices/vaults'").all(t);
  const backedUp = vaults.some((v) => (safeProps(v).backupItems || []).some((i) => String(i.name).toLowerCase() === "vm-win-01"));
  const storage = propsOf(db, t, "stprodcontoso01", "Microsoft.Storage/storageAccounts");
  const geo = ["GRS", "GZRS", "RA-GRS"].includes(storage?.props.replication);
  const dep = db.prepare("SELECT id FROM az_deployments WHERE tenant_id = ? AND status = 'Succeeded' AND (resource_group_id = 'rg-lab-sandbox' OR lower(resource_group_name) = 'rg-lab-sandbox')").get(t);
  return [
    { id: "backup", passed: backedUp, labelEs: "vm-win-01 protegida por Azure Backup", labelEn: "vm-win-01 protected by Azure Backup" },
    { id: "geo", passed: geo, labelEs: "stprodcontoso01 con redundancia geográfica", labelEn: "stprodcontoso01 geo-redundant" },
    { id: "arm", passed: !!dep, labelEs: "Implementación ARM correcta en rg-lab-sandbox", labelEn: "Successful ARM deployment in rg-lab-sandbox" },
  ];
}

const EVALUATORS = {
  "lab-governance-storage": evaluateLab1,
  "lab-vm-lifecycle": evaluateLab2,
  "lab-network-security": evaluateLab3,
  "lab-iam-rbac": evaluateLab4,
  "lab-monitoring-alerts": evaluateLab5,
  "lab-finops-budget": evaluateLab6,
  "lab-cli-cloudshell": evaluateLab7,
  "lab-observability-containers": evaluateLab8,
  "lab-governance-policy": evaluateLab9,
  "lab-network-segmentation": evaluateLab10,
  "lab-bcdr-iac": evaluateLab11,
};

export function evaluateLab(db, tenantId, labId) {
  const fn = EVALUATORS[labId];
  if (!fn) return null;
  const checks = fn(db, tenantId);
  const passedCount = checks.filter((c) => c.passed).length;
  const completed = passedCount === checks.length;
  const score = Math.round((passedCount / checks.length) * 100);
  return { labId, checks, completed, score };
}

export function evaluateAllLabs(db, tenantId) {
  const results = {};
  for (const labId of Object.keys(EVALUATORS)) {
    results[labId] = evaluateLab(db, tenantId, labId);
  }
  return results;
}
