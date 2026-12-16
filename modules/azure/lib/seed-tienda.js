// Siembra del tenant "Azure desplegado": la plataforma de la empresa Tienda ya montada en Azure, tal como la
// describe la oferta (AKS en dev/pre/prod con Kustomize, CI/CD de PHP, Go y webapps, MySQL, Redis y
// Grafana/Prometheus/Loki dentro del clúster) y con los mismos nombres que el terminal de Comandos
// (suscripción tienda-sub-001, grupos rg-tienda-<entorno>, clústeres aks-<entorno>, registro tiendaregistry).
// El terminal se sincroniza con este tenant (nodos, versión, estado y pods por namespace de cada AKS).

const SUB = "8f3c2b1a-0000-4c1d-9e7a-1234567890ab"; // tienda-sub-001 (mismo id que "az account list" en el terminal)
const SANDBOX = "1a2b3c4d-0000-4e5f-8a9b-0c1d2e3f4a5b"; // tienda-sandbox
const DOMAIN = "tienda.onmicrosoft.com";
const ENVS = ["dev", "pre", "prod"];
const NODES = { dev: 2, pre: 3, prod: 4 }; // igual que el terminal

const daysAgo = (d) => new Date(Date.now() - d * 24 * 3600 * 1000).toISOString();
const hoursAgo = (h) => new Date(Date.now() - h * 3600 * 1000).toISOString();

export function tiendaEmail(username) {
  let local = String(username || "user").toLowerCase().replace(/[^a-z0-9._-]/g, "");
  if (!local) local = "user";
  return `${local}@${DOMAIN}`;
}

export function seedTienda(db, t, { username, displayName } = {}) {
  const now = new Date().toISOString();
  const meEmail = tiendaEmail(username);
  const meName = String(displayName || username || "Admin").trim().slice(0, 80) || "Admin";
  const mail = (local) => {
    const e = `${local}@${DOMAIN}`;
    return e === meEmail ? `${local}.equipo@${DOMAIN}` : e;
  };
  const LUCIA = mail("lucia"), PABLO = mail("pablo"), SARA = mail("sara"), CI = `sp-github-actions@${DOMAIN}`;

  // ---- identidades
  const insertUser = db.prepare(
    "INSERT INTO az_users (tenant_id, id, email, display_name, password_hash, role, last_login, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  );
  insertUser.run(t, "usr-me", meEmail, meName, "!", "Global Administrator", now, now);
  insertUser.run(t, "usr-lucia", LUCIA, "Lucía Martín (Platform Lead)", "!", "Global Administrator", hoursAgo(3), daysAgo(540));
  insertUser.run(t, "usr-pablo", PABLO, "Pablo Ortega (Backend PHP/Go)", "!", "Contributor", hoursAgo(20), daysAgo(300));
  insertUser.run(t, "usr-sara", SARA, "Sara Gil (QA)", "!", "Reader", hoursAgo(50), daysAgo(120));
  insertUser.run(t, "usr-ci", CI, "sp-github-actions (pipeline CI/CD)", "!", "Contributor", hoursAgo(1), daysAgo(400));

  // ---- suscripciones
  const insertSub = db.prepare("INSERT INTO az_subscriptions (tenant_id, id, name, offer, state, tenant, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)");
  insertSub.run(t, SUB, "tienda-sub-001", "Pay-As-You-Go", "Enabled", DOMAIN, daysAgo(720));
  insertSub.run(t, SANDBOX, "tienda-sandbox", "Pay-As-You-Go", "Enabled", DOMAIN, daysAgo(200));

  // ---- grupos de recursos
  const insertRg = db.prepare("INSERT INTO az_resource_groups (tenant_id, id, name, subscription_id, location, tags, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)");
  insertRg.run(t, "rg-tienda-shared", "rg-tienda-shared", SUB, "westeurope", JSON.stringify({ proyecto: "tienda", entorno: "shared", owner: "platform" }), daysAgo(700));
  for (const e of ENVS) {
    insertRg.run(t, `rg-tienda-${e}`, `rg-tienda-${e}`, SUB, "westeurope",
      JSON.stringify({ proyecto: "tienda", entorno: e, owner: "platform", ...(e === "prod" ? { criticidad: "alta" } : {}) }), daysAgo(690 - ENVS.indexOf(e) * 20));
  }
  insertRg.run(t, "rg-tienda-sandbox", "rg-tienda-sandbox", SANDBOX, "westeurope", JSON.stringify({ proyecto: "tienda", entorno: "sandbox" }), daysAgo(90));

  // ---- recursos
  const insertRes = db.prepare(
    `INSERT INTO az_resources (tenant_id, id, name, type, resource_group_id, location, sku, properties, tags, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const res = (id, name, type, rg, sku, props, tags, status, days, loc = "westeurope") => {
    const created = daysAgo(days);
    insertRes.run(t, id, name, type, rg, loc, sku, JSON.stringify(props), JSON.stringify({ proyecto: "tienda", ...tags }), status, created, hoursAgo(days % 13 + 1));
  };

  // Compartido: registro de imágenes, logs centralizados, zona DNS y copias de seguridad.
  res("res-acr", "tiendaregistry", "Microsoft.ContainerRegistry/registries", "rg-tienda-shared", "Premium",
    { skuName: "Premium", adminUser: false, loginServer: "registry.tienda.io", geoReplication: "northeurope",
      repositories: [
        { name: "php-api", tags: "1.9.1, 1.9.0, 1.8.2", sizeMb: 186 },
        { name: "webapp", tags: "3.2.0, 3.1.4", sizeMb: 64 },
        { name: "go-orders", tags: "2.3.1, 2.3.0, 2.2.0", sizeMb: 28 },
        { name: "go-payments", tags: "2.3.5, 2.3.4", sizeMb: 31 },
      ] },
    { entorno: "shared" }, "Active", 650);
  res("res-log", "log-tienda", "Microsoft.OperationalInsights/workspaces", "rg-tienda-shared", "PerGB2018",
    { skuName: "PerGB2018", retention: 30, dailyCap: 10 }, { entorno: "shared" }, "Active", 640);
  res("res-st-backups", "sttiendabackups", "Microsoft.Storage/storageAccounts", "rg-tienda-shared", "Standard_GRS",
    { perf: "Standard", replication: "GRS", kind: "StorageV2", accessTier: "Cool",
      containers: [
        { name: "mysql-dumps", publicAccess: "Private", immutable: true, blobs: 540 },
        { name: "mongo-dumps", publicAccess: "Private", immutable: true, blobs: 212 },
        { name: "velero", publicAccess: "Private", immutable: false, blobs: 1290 },
      ],
      lifecycleRules: [{ name: "backups-a-archivo", prefix: "", toCoolDays: 7, toArchiveDays: 30, deleteDays: 365 }] },
    { entorno: "shared", datos: "backups" }, "Active", 600);
  res("res-dns", "tienda.io", "Microsoft.Network/dnsZones", "rg-tienda-shared", "—",
    { zoneType: "Public",
      records: [
        { name: "www", type: "A", value: "20.86.31.17", ttl: 300 },
        { name: "api", type: "A", value: "20.86.31.17", ttl: 300 },
        { name: "pre", type: "A", value: "20.86.44.102", ttl: 300 },
        { name: "dev", type: "A", value: "20.86.52.9", ttl: 300 },
        { name: "registry", type: "CNAME", value: "tiendaregistry.azurecr.io", ttl: 3600 },
        { name: "grafana", type: "CNAME", value: "www.tienda.io", ttl: 3600 },
      ] },
    { entorno: "shared" }, "Active", 700, "global");
  res("res-id-ci", "id-tienda-github", "Microsoft.ManagedIdentity/userAssignedIdentities", "rg-tienda-shared", "—",
    { federatedCredential: "repo:tienda/*:ref:refs/heads/main", usedBy: "GitHub Actions (OIDC)" }, { entorno: "shared" }, "Active", 400);

  // Por entorno: red, NSG, identidad del clúster, AKS, Key Vault, Application Insights e IP pública del ingress.
  ENVS.forEach((e, i) => {
    const n = NODES[e];
    const net = 20 + i * 10; // 10.20 dev, 10.30 pre, 10.40 prod
    const age = 620 - i * 30;
    res(`res-vnet-${e}`, `vnet-tienda-${e}`, "Microsoft.Network/virtualNetworks", `rg-tienda-${e}`, "—",
      { addressSpace: `10.${net}.0.0/16`, subnets: 3, dns: "Azure provided",
        subnetList: [
          { name: "snet-aks", prefix: `10.${net}.0.0/22`, nsg: `nsg-tienda-${e}`, delegation: "None", privateEndpointPolicies: false },
          { name: "snet-ingress", prefix: `10.${net}.4.0/24`, nsg: `nsg-tienda-${e}`, delegation: "None", privateEndpointPolicies: false },
          { name: "snet-pe", prefix: `10.${net}.5.0/24`, nsg: "", delegation: "None", privateEndpointPolicies: true },
        ],
        peerings: [], routes: [] },
      { entorno: e }, "Active", age);
    res(`res-nsg-${e}`, `nsg-tienda-${e}`, "Microsoft.Network/networkSecurityGroups", `rg-tienda-${e}`, "—",
      { rules: 4, inboundPorts: "80,443",
        securityRules: [
          { priority: 100, name: "Allow-HTTPS-Inbound", direction: "Inbound", port: "443", protocol: "TCP", source: "Internet", destination: "Any", access: "Allow" },
          { priority: 110, name: "Allow-HTTP-Inbound", direction: "Inbound", port: "80", protocol: "TCP", source: "Internet", destination: "Any", access: "Allow" },
          { priority: 200, name: "Allow-SSH-Bastion", direction: "Inbound", port: "22", protocol: "TCP", source: "10.10.0.0/24", destination: "Any", access: "Allow" },
          { priority: 4000, name: "Deny-All-Inbound", direction: "Inbound", port: "*", protocol: "Any", source: "Any", destination: "Any", access: "Deny" },
        ] },
      { entorno: e }, "Active", age);
    res(`res-id-aks-${e}`, `id-tienda-aks-${e}`, "Microsoft.ManagedIdentity/userAssignedIdentities", `rg-tienda-${e}`, "—",
      { roles: "AcrPull (tiendaregistry), Key Vault Secrets User (kv-tienda-" + e + ")" }, { entorno: e }, "Active", age);
    res(`res-aks-${e}`, `aks-${e}`, "Microsoft.ContainerService/managedClusters", `rg-tienda-${e}`, e === "prod" ? "Standard" : "Free",
      { kubernetesVersion: "1.29.4", tier: e === "prod" ? "Standard" : "Free", nodeSize: "Standard_D4s_v5", nodeCount: n,
        networkPlugin: "Azure CNI", networkPolicy: "calico", entraRbac: true, privateCluster: false, monitoring: true,
        fqdn: `aks-${e}-dns.hcp.westeurope.azmk8s.io`, nodeResourceGroup: `MC_rg-tienda-${e}_aks-${e}_westeurope`,
        nodePools: [{ name: "nodepool1", mode: "System", vmSize: "Standard_D4s_v5", count: n, autoscale: false, osType: "Linux" }],
        namespaces: [
          { name: "backend", pods: e === "prod" ? 4 : 2, networkPolicy: true },
          { name: "web", pods: e === "prod" ? 3 : 2, networkPolicy: true },
          { name: "data", pods: 2, networkPolicy: true },
          { name: "monitoring", pods: 4, networkPolicy: false },
          { name: "ingress-nginx", pods: 2, networkPolicy: false },
        ],
        syncedWith: "Terminal de Comandos (contexto " + `aks-${e}` + ")" },
      { entorno: e, equipo: "platform", gitops: "platform-k8s/overlays/aks-" + e }, "Running", age - 10);
    res(`res-kv-${e}`, `kv-tienda-${e}`, "Microsoft.KeyVault/vaults", `rg-tienda-${e}`, e === "prod" ? "Premium" : "Standard",
      { skuName: e === "prod" ? "Premium" : "Standard", softDelete: 90, purgeProtection: e !== "dev",
        secrets: [
          { name: "mysql-root-password", value: "(oculto)", enabled: true, expires: "2027-06-30", version: "3c1f0a" },
          { name: "mysql-app-password", value: "(oculto)", enabled: true, expires: "2027-06-30", version: "a77e21" },
          { name: "redis-password", value: "(oculto)", enabled: true, expires: "", version: "9be014" },
          { name: "rabbitmq-orders-password", value: "(oculto)", enabled: true, expires: "", version: "51d2c8" },
          { name: "stripe-api-key", value: "(oculto)", enabled: e === "prod", expires: "2027-01-31", version: "e0a4b6" },
        ],
        certificates: [{ name: `wildcard-tienda-${e}`, subject: e === "prod" ? "CN=*.tienda.io" : `CN=*.${e}.tienda.io`, issuer: "Let's Encrypt (cert-manager)", expires: "2027-02-14" }] },
      { entorno: e, datos: "secretos" }, "Active", age - 5);
    res(`res-appi-${e}`, `appi-tienda-${e}`, "Microsoft.Insights/components", `rg-tienda-${e}`, "web",
      { kind: "web", retention: 90, workspace: "log-tienda" }, { entorno: e }, "Active", age - 20);
    res(`res-pip-${e}`, `pip-ingress-${e}`, "Microsoft.Network/publicIPAddresses", `rg-tienda-${e}`, "Standard",
      { allocation: "Static", ipVersion: "IPv4", dnsLabel: `tienda-${e}`, attachedTo: `aks-${e} / ingress-nginx` },
      { entorno: e }, "Active", age - 12);
  });
  // Front Door / WAF delante de producción.
  res("res-agw", "agw-tienda-prod", "Microsoft.Network/applicationGateways", "rg-tienda-prod", "WAF_v2",
    { tier: "WAF_v2", minCapacity: 2, maxCapacity: 6, wafMode: "Prevention", http2: true, subnet: "vnet-tienda-prod/snet-ingress",
      backendPools: [{ name: "pool-ingress-nginx", targets: "pip-ingress-prod", probePath: "/healthz" }],
      routingRules: [
        { name: "rule-www", listener: "HTTPS:443 www.tienda.io", path: "/*", backendPool: "pool-ingress-nginx", priority: 100 },
        { name: "rule-api", listener: "HTTPS:443 api.tienda.io", path: "/*", backendPool: "pool-ingress-nginx", priority: 110 },
      ] },
    { entorno: "prod" }, "Active", 380);
  // Sandbox: una VM para pruebas de carga.
  res("res-vm-k6", "vm-k6-loadtest", "Microsoft.Compute/virtualMachines", "rg-tienda-sandbox", "Standard_B2s",
    { size: "Standard_B2s", os: "Ubuntu 24.04 LTS", adminUser: "azureuser", vnet: "vnet-tienda-dev", publicIp: false },
    { entorno: "sandbox", uso: "k6" }, "Stopped", 60);

  // ---- RBAC
  const insertRole = db.prepare("INSERT INTO az_role_assignments (tenant_id, id, scope, scope_label, principal_id, role, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)");
  insertRole.run(t, "ra-me", `subscription:${SUB}`, "tienda-sub-001", "usr-me", "Owner", now);
  insertRole.run(t, "ra-1", `subscription:${SUB}`, "tienda-sub-001", "usr-lucia", "Owner", daysAgo(540));
  insertRole.run(t, "ra-2", "rg:rg-tienda-dev", "rg-tienda-dev", "usr-pablo", "Contributor", daysAgo(300));
  insertRole.run(t, "ra-3", "rg:rg-tienda-pre", "rg-tienda-pre", "usr-pablo", "Contributor", daysAgo(300));
  insertRole.run(t, "ra-4", "rg:rg-tienda-prod", "rg-tienda-prod", "usr-pablo", "Reader", daysAgo(300));
  insertRole.run(t, "ra-5", `subscription:${SUB}`, "tienda-sub-001", "usr-sara", "Reader", daysAgo(120));
  insertRole.run(t, "ra-6", "rg:rg-tienda-shared", "rg-tienda-shared", "usr-ci", "Contributor", daysAgo(400));
  for (const e of ENVS) insertRole.run(t, `ra-ci-${e}`, `rg:rg-tienda-${e}`, `rg-tienda-${e}`, "usr-ci", "Contributor", daysAgo(400));

  // ---- alertas (Azure Monitor)
  const insertAlert = db.prepare("INSERT INTO az_alerts (tenant_id, id, name, resource_id, severity, condition, enabled, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)");
  insertAlert.run(t, "al-1", "aks-prod-node-cpu", "res-aks-prod", "Sev2", "node_cpu_usage_percentage > 80 for 10 minutes", 1, daysAgo(200));
  insertAlert.run(t, "al-2", "aks-prod-pods-not-ready", "res-aks-prod", "Sev1", "kube_pod_status_ready == 0 for 5 minutes", 1, daysAgo(200));
  insertAlert.run(t, "al-3", "aks-prod-oomkilled", "res-aks-prod", "Sev2", "kube_pod_container_status_last_terminated_reason{reason=\"OOMKilled\"} > 0", 1, daysAgo(150));
  insertAlert.run(t, "al-4", "web-5xx-prod", "res-appi-prod", "Sev1", "requests/failed > 20 in 5 minutes", 1, daysAgo(180));
  insertAlert.run(t, "al-5", "api-latency-p95-prod", "res-appi-prod", "Sev2", "requests/duration p95 > 800 ms", 1, daysAgo(90));
  insertAlert.run(t, "al-6", "aks-pre-node-disk", "res-aks-pre", "Sev3", "node_disk_usage_percentage > 85", 1, daysAgo(60));
  insertAlert.run(t, "al-7", "backups-storage-availability", "res-st-backups", "Sev3", "Availability < 99 %", 0, daysAgo(30));

  // ---- presupuestos
  const insertBudget = db.prepare("INSERT INTO az_budgets (tenant_id, id, name, subscription_id, amount, spent, period, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)");
  insertBudget.run(t, "bd-1", "budget-tienda-mensual", SUB, 6000, 4182.4, "Monthly", daysAgo(300));
  insertBudget.run(t, "bd-2", "budget-tienda-sandbox", SANDBOX, 250, 61.9, "Monthly", daysAgo(80));

  // ---- bloqueos y directivas (gobernanza de producción)
  const insertLock = db.prepare("INSERT INTO az_locks (tenant_id, id, name, scope, scope_label, level, notes, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)");
  insertLock.run(t, "lock-1", "lock-prod-nodelete", "rg:rg-tienda-prod", "rg-tienda-prod", "CanNotDelete", "Producción: impedir borrados accidentales", LUCIA, daysAgo(400));
  insertLock.run(t, "lock-2", "lock-backups-nodelete", "resource:res-st-backups", "sttiendabackups", "CanNotDelete", "Copias de seguridad de MySQL y MongoDB", LUCIA, daysAgo(300));
  insertLock.run(t, "lock-3", "lock-kv-prod-readonly", "resource:res-kv-prod", "kv-tienda-prod", "ReadOnly", "Secretos de prod solo vía pipeline", LUCIA, daysAgo(200));
  const insertPolicy = db.prepare(
    `INSERT INTO az_policy_assignments (tenant_id, id, policy_id, name, scope, scope_label, effect, parameters, enabled, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  insertPolicy.run(t, "pa-1", "allowed-locations", "Regiones permitidas: UE", `subscription:${SUB}`, "tienda-sub-001", "Deny",
    JSON.stringify({ locations: "westeurope,northeurope,spaincentral,global" }), 1, LUCIA, daysAgo(500));
  insertPolicy.run(t, "pa-2", "require-tag", "Etiqueta 'entorno' obligatoria", `subscription:${SUB}`, "tienda-sub-001", "Audit",
    JSON.stringify({ tagName: "entorno" }), 1, LUCIA, daysAgo(480));
  insertPolicy.run(t, "pa-3", "nsg-no-mgmt-from-internet", "Sin RDP/SSH desde Internet", "tenant", "Tenant Root Group", "Audit", "{}", 1, LUCIA, daysAgo(300));
  insertPolicy.run(t, "pa-4", "keyvault-purge-protection", "Key Vault con protección de purga", "rg:rg-tienda-prod", "rg-tienda-prod", "Audit", "{}", 1, LUCIA, daysAgo(200));

  // ---- historial de implementaciones (IaC)
  const insertDep = db.prepare(
    `INSERT INTO az_deployments (tenant_id, id, name, resource_group_id, resource_group_name, subscription_id, mode, status, template, parameters, outputs, changes, error, duration_ms, principal, created_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`
  );
  const tpl = (resources) => JSON.stringify({ $schema: "https://schema.management.azure.com/schemas/2019-04-01/deploymentTemplate.json#", contentVersion: "1.0.0.0", resources });
  insertDep.run(t, "dep-1", "platform-network-prod", "rg-tienda-prod", "rg-tienda-prod", SUB, "Incremental", "Succeeded", tpl([]), "{}", "{}",
    JSON.stringify([{ changeType: "NoChange", name: "vnet-tienda-prod", type: "Microsoft.Network/virtualNetworks" }]), null, 38110, LUCIA, daysAgo(120));
  insertDep.run(t, "dep-2", "aks-pre-upgrade-1.29", "rg-tienda-pre", "rg-tienda-pre", SUB, "Incremental", "Succeeded", tpl([]), JSON.stringify({ kubernetesVersion: { value: "1.29.4" } }), "{}",
    JSON.stringify([{ changeType: "Modify", name: "aks-pre", type: "Microsoft.ContainerService/managedClusters" }]), null, 912400, CI, daysAgo(40));
  insertDep.run(t, "dep-3", "kv-secrets-rotation", "rg-tienda-dev", "rg-tienda-dev", SUB, "Incremental", "Failed", tpl([]), "{}", "{}", "[]",
    JSON.stringify({ code: "Forbidden", message: "The client 'sp-github-actions' does not have secrets/set permission on key vault 'kv-tienda-dev'." }), 4210, CI, daysAgo(9));

  // ---- registro de actividad del equipo
  const insertLog = db.prepare(
    "INSERT INTO az_activity_log (tenant_id, id, ts, operation, status, level, resource_name, resource_id, principal, subscription_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
  );
  const logs = [
    ["log-1", 0.6, "Push image registry.tienda.io/php-api:1.9.1", "Succeeded", "Informational", "tiendaregistry", "res-acr", CI],
    ["log-2", 0.7, "List cluster user credential (az aks get-credentials)", "Succeeded", "Informational", "aks-dev", "res-aks-dev", CI],
    ["log-3", 5, "Get secret mysql-app-password", "Succeeded", "Informational", "kv-tienda-pre", "res-kv-pre", "id-tienda-aks-pre"],
    ["log-4", 9, "Create or update alert rule", "Succeeded", "Informational", "aks-prod-oomkilled", null, LUCIA],
    ["log-5", 26, "Scale managed cluster node pool", "Succeeded", "Informational", "aks-pre", "res-aks-pre", LUCIA],
    ["log-6", 30, "Push image registry.tienda.io/go-orders:2.3.1", "Succeeded", "Informational", "tiendaregistry", "res-acr", CI],
    ["log-7", 49, "Set secret stripe-api-key", "Failed", "Error", "kv-tienda-prod", "res-kv-prod", PABLO],
    ["log-8", 72, "Run command in managed cluster", "Succeeded", "Informational", "aks-prod", "res-aks-prod", LUCIA],
    ["log-9", 120, "Update network security group", "Succeeded", "Informational", "nsg-tienda-prod", "res-nsg-prod", LUCIA],
    ["log-10", 200, "Delete resource group", "Failed", "Error", "rg-tienda-prod", null, SARA],
    ["log-11", 260, "Upgrade managed cluster (1.28.9 → 1.29.4)", "Succeeded", "Warning", "aks-pre", "res-aks-pre", CI],
    ["log-12", 400, "Create managed cluster", "Succeeded", "Informational", "aks-prod", "res-aks-prod", LUCIA],
  ];
  for (const [id, h, op, status, level, name, resId, principal] of logs) insertLog.run(t, id, hoursAgo(h), op, status, level, name, resId, principal, SUB);

  for (const [k, v] of [["seeded", now], ["tenant_name", "Tienda"], ["variant", "tienda"], ["seeded_v2", now]]) {
    db.prepare("INSERT INTO az_settings (tenant_id, key, value) VALUES (?, ?, ?) ON CONFLICT(tenant_id, key) DO UPDATE SET value = excluded.value").run(t, k, v);
  }
}
