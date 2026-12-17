// Cloud Shell, etapa 3: comandos az (y algunos CLI auxiliares: databricks, func, gh ado2gh) para los
// servicios de lib/catalog-v3.js. Se invoca desde components/CloudShell.jsx con un contexto de utilidades;
// devuelve true si ha tratado el comando.

import { aksIssuerUrl, fakeGuid } from "./catalog-v3.js";

const T = {
  databricks: "Microsoft.Databricks/workspaces",
  ml: "Microsoft.MachineLearningServices/workspaces",
  appconfig: "Microsoft.AppConfiguration/configurationStores",
  appreg: "Microsoft.Graph/applications",
  group: "Microsoft.Graph/groups",
  identity: "Microsoft.ManagedIdentity/userAssignedIdentities",
  func: "Microsoft.Web/sites/functionapp",
  eventhubs: "Microsoft.EventHub/namespaces",
  appi: "Microsoft.Insights/components",
  log: "Microsoft.OperationalInsights/workspaces",
  ag: "Microsoft.Insights/actionGroups",
  dcr: "Microsoft.Insights/dataCollectionRules",
  amw: "Microsoft.Monitor/accounts",
  grafana: "Microsoft.Dashboard/grafana",
  sql: "Microsoft.Sql/servers",
  mysql: "Microsoft.DBforMySQL/flexibleServers",
  aks: "Microsoft.ContainerService/managedClusters",
  aro: "Microsoft.RedHatOpenShift/openShiftClusters",
  ado: "Microsoft.VisualStudio/account",
  natgw: "Microsoft.Network/natGateways",
  vgw: "Microsoft.Network/virtualNetworkGateways",
  lng: "Microsoft.Network/localNetworkGateways",
  er: "Microsoft.Network/expressRouteCircuits",
  dns: "Microsoft.Network/dnsZones",
  afd: "Microsoft.Cdn/profiles",
  bvault: "Microsoft.DataProtection/backupVaults",
  rsv: "Microsoft.RecoveryServices/vaults",
  storage: "Microsoft.Storage/storageAccounts",
  kv: "Microsoft.KeyVault/vaults",
};

export const V3_AUTOCOMPLETE = [
  "az databricks workspace list",
  "az databricks workspace create -n dbw-lab -g rg-lab-sandbox --sku premium",
  "databricks clusters list",
  "databricks jobs list",
  "databricks catalogs list",
  "databricks bundle validate -t dev",
  "databricks bundle deploy -t prod",
  "databricks registered-models list",
  "databricks serving-endpoints list",
  "databricks secrets list-scopes",
  "az ml workspace list",
  "az appconfig kv list -n appcs-contoso",
  "az appconfig kv set -n appcs-contoso --key Orders:Timeout --value 30 --label prod",
  "az appconfig kv set-keyvault -n appcs-contoso --key Orders:Db:Password --label prod --secret-identifier https://kv-contoso-prod.vault.azure.net/secrets/sql-admin-password",
  "az appconfig feature list -n appcs-contoso",
  "az appconfig feature set -n appcs-contoso --feature DarkMode --label prod",
  "az appconfig feature enable -n appcs-contoso --feature DarkMode --label prod",
  "az ad app list",
  "az ad app federated-credential list --id sp-github-deploy",
  "az ad app federated-credential create --id sp-github-deploy --name gh-pr --issuer https://token.actions.githubusercontent.com --subject repo:contoso/web:pull_request",
  "az ad sp list",
  "az ad sp create-for-rbac -n sp-terraform --role Contributor --scopes /subscriptions/b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10/resourceGroups/rg-lab-sandbox",
  "az ad group list",
  "az ad group member list --group grp-data-engineers",
  "az identity list",
  "az identity federated-credential list --identity-name id-contoso-deploy",
  "az identity federated-credential create -n fc-worker --identity-name id-contoso-deploy --issuer <oidc-issuer> --subject system:serviceaccount:contoso-api:worker-sa",
  "az functionapp function list -n func-contoso-orders",
  "func durable get-instances --app-name func-contoso-orders",
  "func durable start-new --function-name OrderSaga --app-name func-contoso-orders",
  "az eventhubs namespace list",
  "az eventhubs eventhub list --namespace-name evh-contoso-telemetry",
  "az eventhubs eventhub consumer-group list --namespace-name evh-contoso-telemetry --eventhub-name telemetry",
  "az eventhubs eventhub consumer-group create --namespace-name evh-contoso-telemetry --eventhub-name telemetry -n analytics",
  "az monitor app-insights component show",
  "az monitor app-insights web-test list",
  "az monitor log-analytics workspace list",
  "az monitor log-analytics workspace table list --workspace-name log-contoso",
  "az monitor action-group list",
  "az monitor data-collection rule list",
  "az monitor account list",
  "az grafana list",
  "az sql server list",
  "az sql db list -s sql-contoso-prod",
  "az sql failover-group list -s sql-contoso-prod",
  "az sql failover-group set-primary -n fog-contoso -s sql-contoso-dr",
  "az mysql flexible-server list",
  "az aks show -n aks-contoso-prod",
  "az aks get-upgrades -n aks-contoso-prod",
  "az aks upgrade -n aks-contoso-prod -k 1.31.1",
  "az aks enable-addons -n aks-contoso-prod -a azure-policy",
  "az aks update -n aks-contoso-prod --enable-defender",
  "az aks mesh enable -n aks-contoso-prod",
  "az aks nodepool list --cluster-name aks-contoso-prod",
  "az k8s-configuration flux list -c aks-contoso-prod",
  "az k8s-extension create -c aks-contoso-prod -n azure-aks-backup --extension-type microsoft.dataprotection.kubernetes",
  "az aro list",
  "az aro list-credentials -n ",
  "az devops project list",
  "az pipelines list",
  "az devops service-endpoint list",
  "gh ado2gh migrate-repo --ado-team-project Contoso.Web --ado-repo infra-terraform --github-org contoso-enterprise",
  "az network nat gateway list",
  "az network vnet-gateway list",
  "az network local-gateway list",
  "az network express-route list",
  "az network private-dns zone list",
  "az afd profile list",
  "az dataprotection backup-vault list",
  "az dataprotection backup-instance list --vault-name bvault-contoso-prod",
  "az site-recovery protected-item list --vault-name rsv-contoso-prod",
  "az storage fs list --account-name stcontosodatalake",
  "az storage fs access show --account-name stcontosodatalake -f raw -p /",
  "az storage fs access set --account-name stcontosodatalake -f curated -p /gold --acl group:grp-bi:r-x",
  "az keyvault secret delete --vault-name kv-contoso-prod -n api-key",
];

export const V3_HELP = [
  "  az databricks workspace list|show|create  ·  databricks clusters|jobs|catalogs|schemas|registered-models|serving-endpoints list",
  "  databricks bundle validate|deploy|run -t <target>  ·  databricks secrets list-scopes  ·  az ml workspace|model|online-endpoint list",
  "  az appconfig list|create  ·  az appconfig kv list|set|set-keyvault|delete  ·  az appconfig feature list|set|enable|disable",
  "  az ad app list|create|credential reset  ·  az ad app federated-credential list|create  ·  az ad sp list|create-for-rbac",
  "  az ad group list|create  ·  az ad group member list|add  ·  az identity list|create|federated-credential list|create",
  "  az functionapp function list  ·  func durable get-instances|start-new|terminate --app-name <app>",
  "  az eventhubs namespace list|create  ·  az eventhubs eventhub list|create  ·  az eventhubs eventhub consumer-group list|create",
  "  az monitor app-insights component show|web-test list  ·  az monitor log-analytics workspace list|table list|update",
  "  az monitor action-group|data-collection rule|account list  ·  az grafana list",
  "  az sql server|db list  ·  az sql failover-group list|create|set-primary  ·  az mysql flexible-server list|create  ·  az postgres flexible-server list",
  "  az aks show|get-upgrades|upgrade|enable-addons|disable-addons|update|mesh enable  ·  az aks nodepool list|scale",
  "  az k8s-configuration flux list|create  ·  az k8s-extension list|create  ·  az aro list|show|create|list-credentials",
  "  az devops project list  ·  az repos list  ·  az pipelines list|run  ·  az devops service-endpoint list  ·  gh ado2gh migrate-repo",
  "  az network nat gateway|vnet-gateway|vpn-connection|local-gateway|express-route|private-dns zone list  ·  az afd profile list",
  "  az dataprotection backup-vault|backup-instance list  ·  az site-recovery protected-item list  ·  az backup item list",
  "  az storage account create --hns true  ·  az storage fs list  ·  az storage fs access show|set  ·  az keyvault secret delete",
];

const lower = (v) => String(v ?? "").toLowerCase();
const truthy = (v) => v === true || ["true", "yes", "1"].includes(lower(v));
const guidFrom = fakeGuid;
const randomSecret = () => {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz0123456789~._-";
  let out = "";
  for (let i = 0; i < 40; i += 1) out += chars[Math.floor(Math.random() * chars.length)];
  return out;
};

export async function runAzV3(ctx) {
  const { cmd0, positional, flags, outputMode, print, renderOutput, formatJson, apiFetch, notFound, findGroup, patchCollection } = ctx;
  const blank = { kind: "blank", text: "" };
  const say = (...texts) => print([...texts.map((text) => ({ kind: "out", text })), blank]);
  const json = (obj) => print([...formatJson(obj), blank]);
  const list = async (type) => (await apiFetch(`/api/resources?type=${encodeURIComponent(type)}`)).items || [];
  const byName = async (type, name, label) => {
    if (!name) throw new Error(`Usage: missing ${label || "--name"}`);
    const match = (await list(type)).find((r) => lower(r.name) === lower(name));
    if (!match) throw notFound();
    return match;
  };
  const firstOrNamed = async (type, name, what) => {
    const items = await list(type);
    const match = name ? items.find((r) => lower(r.name) === lower(name)) : items[0];
    if (!match) throw new Error(name ? `ResourceNotFound: ${what} '${name}' was not found.` : `No ${what} found in this tenant.`);
    return match;
  };
  const patchProps = (resource, props, sku) =>
    apiFetch(`/api/resources/${resource.id}`, { method: "PATCH", body: JSON.stringify(sku ? { properties: props, sku } : { properties: props }) });
  const create = async (type, name, rgName, props, sku) => {
    if (!name) throw new Error("Usage: -n <name> is required");
    let rg;
    if (rgName) rg = await findGroup(rgName);
    else {
      const groups = (await apiFetch("/api/resource-groups")).items || [];
      rg = groups.find((g) => g.name === "rg-lab-sandbox") || groups[0];
      if (!rg) throw new Error("No resource group available: use -g <rg>.");
    }
    const created = await apiFetch("/api/resources", {
      method: "POST",
      body: JSON.stringify({ name: String(name), type, resourceGroupId: rg.id, location: String(flags.l || flags.location || rg.location), sku, properties: props }),
    });
    return created.item;
  };
  const rows = (resource, key) => (Array.isArray(resource.properties?.[key]) ? resource.properties[key] : []);
  const name = flags.n || flags.name;
  const rg = flags.g || flags["resource-group"];
  const [p1, p2, p3, p4] = [1, 2, 3, 4].map((i) => lower(positional[i]));

  /* --------------------------- databricks CLI --------------------------- */
  if (cmd0 === "databricks") {
    const ws = await firstOrNamed(T.databricks, flags.workspace || flags.profile, "Databricks workspace");
    const area = lower(positional[1]);
    const verb = lower(positional[2]);
    const header = { kind: "muted", text: `# workspace: ${ws.name}` };
    if (area === "clusters" && verb === "list") {
      print([header]);
      const items = rows(ws, "clusters");
      renderOutput(outputMode, ["Name", "State", "Runtime", "NodeType", "Workers", "AccessMode", "AutoTerminate"], items.map((c) => [c.name, c.state, c.runtime, c.nodeType, c.autoscaleMax ? `${c.workers}-${c.autoscaleMax}` : c.workers, c.accessMode, c.autoterminateMin ? `${c.autoterminateMin} min` : "never"]), items);
      return true;
    }
    if (area === "clusters" && ["start", "delete"].includes(verb)) {
      const target = positional[3] || flags["cluster-name"];
      const items = rows(ws, "clusters");
      const cl = items.find((c) => lower(c.name) === lower(target));
      if (!cl) throw notFound();
      await patchCollection(ws, "clusters", items.map((c) => (c === cl ? { ...c, state: verb === "start" ? "Running" : "Terminated" } : c)));
      say(`Cluster '${cl.name}' -> ${verb === "start" ? "RUNNING" : "TERMINATED"}`);
      return true;
    }
    if (area === "jobs" && verb === "list") {
      print([header]);
      const items = rows(ws, "jobs");
      renderOutput(outputMode, ["Name", "Task", "Compute", "Schedule", "LastRun"], items.map((j) => [j.name, j.taskType, j.compute, j.schedule || "(manual)", j.lastRun]), items);
      return true;
    }
    if (area === "jobs" && verb === "run-now") {
      const target = positional[3] || flags["job-name"];
      const items = rows(ws, "jobs");
      const job = items.find((j) => lower(j.name) === lower(target));
      if (!job) throw notFound();
      await patchCollection(ws, "jobs", items.map((j) => (j === job ? { ...j, lastRun: "Running" } : j)));
      json({ run_id: Math.floor(Math.random() * 1e9), job: job.name, state: { life_cycle_state: "RUNNING" } });
      return true;
    }
    if (area === "catalogs" && verb === "list") {
      const items = rows(ws, "catalogs");
      const cats = [...new Map(items.map((c) => [c.name, c])).values()];
      renderOutput(outputMode, ["Name", "Type", "Owner", "StorageRoot"], cats.map((c) => [c.name, c.catalogType, c.owner, c.storageRoot || ""]), cats);
      return true;
    }
    if (area === "schemas" && verb === "list") {
      const items = rows(ws, "catalogs").filter((c) => !positional[3] || lower(c.name) === lower(positional[3]));
      renderOutput(outputMode, ["FullName", "Owner", "Tables"], items.map((c) => [`${c.name}.${c.schema}`, c.owner, c.tables ?? 0]), items);
      return true;
    }
    if (area === "registered-models" && verb === "list") {
      const items = rows(ws, "registeredModels");
      renderOutput(outputMode, ["Name", "Version", "Alias", "Flavor"], items.map((m) => [m.name, m.version, m.alias === "none" ? "" : `@${m.alias}`, m.flavor]), items);
      return true;
    }
    if (area === "experiments" && (verb === "list" || verb === "search-experiments")) {
      const items = rows(ws, "experiments");
      renderOutput(outputMode, ["Name", "Runs", "BestMetric"], items.map((e) => [e.name, e.runs, e.bestMetric || ""]), items);
      return true;
    }
    if (area === "serving-endpoints" && verb === "list") {
      const items = rows(ws, "servingEndpoints");
      renderOutput(outputMode, ["Name", "State", "Model", "Size", "ScaleToZero"], items.map((e) => [e.name, e.state, `${e.model}/${e.version}`, e.workloadSize, String(!!e.scaleToZero)]), items);
      return true;
    }
    if (area === "secrets" && verb === "list-scopes") {
      const items = rows(ws, "secretScopes");
      renderOutput(outputMode, ["Scope", "Backend", "KeyVault"], items.map((s) => [s.name, s.backend, s.keyVault || ""]), items);
      return true;
    }
    if (area === "bundle" && ["validate", "deploy", "run", "summary"].includes(verb)) {
      const target = String(flags.t || flags.target || "dev");
      const items = rows(ws, "bundles");
      const bundle = items.find((b) => b.target === target && (!flags.bundle || lower(b.name) === lower(flags.bundle))) || null;
      if (!bundle) throw new Error(`Error: target '${target}' is not defined in databricks.yml (bundles: ${items.map((b) => `${b.name}:${b.target}`).join(", ") || "none"})`);
      if (verb === "validate" || verb === "summary") {
        const warnings = target === "prod" && bundle.mode !== "production" ? ["Warning: target 'prod' should use mode: production"] : [];
        say(`Name: ${bundle.name}`, `Target: ${target}`, `Workspace: ${ws.name}`, `  Mode: ${bundle.mode}  Git ref: ${bundle.gitRef}`, `Resources: ${bundle.resources} job(s)/pipeline(s)`, ...warnings, warnings.length ? "Found 1 warning" : "Validation OK!");
        return true;
      }
      if (verb === "deploy") {
        await patchCollection(ws, "bundles", items.map((b) => (b === bundle ? { ...b, lastDeploy: "Succeeded" } : b)));
        say(`Uploading bundle files to /Workspace/Users/.../.bundle/${bundle.name}/${target}/files...`, "Deploying resources...", "Updating deployment state...", "Deployment complete!");
        return true;
      }
      say(`Run URL: https://${ws.name}.azuredatabricks.net/#job/run`, `${new Date().toISOString()} "${bundle.name}" RUNNING`);
      return true;
    }
    throw new Error("Usage: databricks clusters|jobs|catalogs|schemas|registered-models|experiments|serving-endpoints list · databricks bundle validate|deploy|run -t <target> · databricks secrets list-scopes [--workspace <name>]");
  }

  /* ------------------------------ func CLI ------------------------------ */
  if (cmd0 === "func") {
    if (p1 !== "durable") return false;
    const app = await byName(T.func, flags["app-name"], "--app-name");
    const items = rows(app, "orchestrations");
    const verb = lower(positional[2]);
    if (verb === "get-instances") {
      renderOutput(outputMode, ["InstanceId", "Orchestrator", "RuntimeStatus", "Output"], items.map((o) => [o.name, o.orchestrator, o.status, o.output || ""]), items);
      return true;
    }
    if (verb === "get-runtime-status") {
      const inst = items.find((o) => o.name === String(flags.id));
      if (!inst) throw notFound();
      json({ instanceId: inst.name, name: inst.orchestrator, runtimeStatus: inst.status, output: inst.output || null, taskHub: app.properties?.taskHub });
      return true;
    }
    if (verb === "start-new") {
      const fn = String(flags["function-name"] || "");
      const id = String(flags.id || Math.random().toString(16).slice(2, 12));
      await patchCollection(app, "orchestrations", [...items, { name: id, orchestrator: fn, pattern: "Function chaining", status: "Running", output: "" }]);
      say(`Started '${fn}' with new instance '${id}'. Status: Running (task hub ${app.properties?.taskHub || "DurableTaskHub"})`);
      return true;
    }
    if (verb === "terminate" || verb === "raise-event" || verb === "rewind") {
      const inst = items.find((o) => o.name === String(flags.id));
      if (!inst) throw notFound();
      const status = verb === "terminate" ? "Terminated" : "Running";
      await patchCollection(app, "orchestrations", items.map((o) => (o === inst ? { ...o, status } : o)));
      say(`Instance '${inst.name}' -> ${status}`);
      return true;
    }
    throw new Error("Usage: func durable get-instances|get-runtime-status|start-new|terminate|raise-event|rewind --app-name <app> [--id <instanceId>] [--function-name <orchestrator>]");
  }

  /* --------------------------- gh ado2gh (GEI) --------------------------- */
  if (cmd0 === "gh") {
    if (p1 !== "ado2gh" || p2 !== "migrate-repo") return false;
    const org = await firstOrNamed(T.ado, flags["ado-org"], "Azure DevOps organization");
    const project = String(flags["ado-team-project"] || "");
    const repo = String(flags["ado-repo"] || "");
    const ghOrg = String(flags["github-org"] || org.properties?.githubEnterpriseOrg || "");
    if (!project || !repo || !ghOrg) throw new Error("Usage: gh ado2gh migrate-repo --ado-org <org> --ado-team-project <project> --ado-repo <repo> --github-org <org> [--github-repo <name>]");
    const items = rows(org, "githubMigrations").filter((m) => !(lower(m.project) === lower(project) && lower(m.name) === lower(repo)));
    await patchCollection(org, "githubMigrations", [...items, { project, name: repo, targetOrg: ghOrg, tool: "GEI (gh ado2gh)", status: "Succeeded" }]);
    say(
      `[INFO] Migrating Repo...`,
      `[INFO] ADO ORG: ${org.name}  ADO TEAM PROJECT: ${project}  ADO REPO: ${repo}`,
      `[INFO] GITHUB ORG: ${ghOrg}  GITHUB REPO: ${flags["github-repo"] || repo}`,
      `[INFO] Migration completed (ID: RM_${Math.random().toString(36).slice(2, 10).toUpperCase()})! State: SUCCEEDED`,
      `[INFO] Next: gh ado2gh rewire-pipeline / gh actions-importer migrate azure-devops pipeline`
    );
    return true;
  }

  if (cmd0 !== "az") return false;
  const group = p1;
  const sub = p2;
  const action = p3;

  /* ------------------------------ Databricks ----------------------------- */
  if (group === "databricks" && sub === "workspace") {
    if (action === "list") {
      const items = await list(T.databricks);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "Sku", "UnityCatalog"], items.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.pricingTier, String(!!r.properties?.unityCatalog)]), items);
      return true;
    }
    if (action === "show") {
      json(await byName(T.databricks, name));
      return true;
    }
    if (action === "create") {
      const tier = { premium: "Premium", standard: "Standard", trial: "Trial" }[lower(flags.sku || "premium")] || "Premium";
      const item = await create(T.databricks, name, rg, { pricingTier: tier, unityCatalog: tier === "Premium", metastore: "uc-metastore-westeurope", secureClusterConnectivity: !flags["enable-no-public-ip"] || truthy(flags["enable-no-public-ip"]) }, tier);
      json(item);
      return true;
    }
  }

  if (group === "ml") {
    const ws = sub === "workspace" ? null : await firstOrNamed(T.ml, flags.w || flags["workspace-name"], "Azure ML workspace");
    if (sub === "workspace" && action === "list") {
      const items = await list(T.ml);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "ManagedNetwork"], items.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.managedNetwork]), items);
      return true;
    }
    if (sub === "model" && action === "list") {
      const items = rows(ws, "models");
      renderOutput(outputMode, ["Name", "Version", "Type"], items.map((m) => [m.name, m.version, m.modelType]), items);
      return true;
    }
    if (sub === "online-endpoint" && action === "list") {
      const items = rows(ws, "onlineEndpoints");
      renderOutput(outputMode, ["Endpoint", "Deployment", "Model", "Traffic", "Auth"], items.map((e) => [e.name, e.deployment, e.model, `${e.trafficPct}%`, e.authMode]), items);
      return true;
    }
    if (sub === "compute" && action === "list") {
      const items = rows(ws, "computes");
      renderOutput(outputMode, ["Name", "Type", "VmSize", "Nodes"], items.map((c) => [c.name, c.computeType, c.vmSize, `${c.minNodes}-${c.maxNodes}`]), items);
      return true;
    }
  }

  /* --------------------------- App Configuration -------------------------- */
  if (group === "appconfig") {
    if (sub === "list") {
      const items = await list(T.appconfig);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "Sku", "Endpoint"], items.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.skuName, `https://${r.name}.azconfig.io`]), items);
      return true;
    }
    if (sub === "create") {
      const sku = { free: "Free", developer: "Developer", standard: "Standard", premium: "Premium" }[lower(flags.sku || "standard")] || "Standard";
      json(await create(T.appconfig, name, rg, { skuName: sku, localAuth: !truthy(flags["disable-local-auth"]) }, sku));
      return true;
    }
    const store = await byName(T.appconfig, name, "-n <store>");
    const label = flags.label == null ? "" : String(flags.label);
    if (sub === "kv") {
      const items = rows(store, "keyValues");
      const keyFlag = flags.key ? String(flags.key) : "";
      if (action === "list") {
        const filtered = items.filter((kv) => (flags.label == null || (kv.label || "") === label) && (!keyFlag || new RegExp(`^${keyFlag.replace(/[.+?^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*")}$`).test(kv.name)));
        renderOutput(outputMode, ["Key", "Label", "Value", "ContentType", "Locked"], filtered.map((kv) => [kv.name, kv.label || "(No label)", String(kv.contentType || "").includes("keyvaultref") ? `{"uri":"${kv.value}"}` : kv.value, kv.contentType || "", String(!!kv.locked)]), filtered);
        return true;
      }
      if (action === "set" || action === "set-keyvault") {
        if (!keyFlag) throw new Error(`Usage: az appconfig kv ${action} -n <store> --key <key> ${action === "set" ? "--value <v>" : "--secret-identifier <uri>"} [--label <l>]`);
        const existing = items.find((kv) => kv.name === keyFlag && (kv.label || "") === label);
        if (existing?.locked) throw new Error(`Failed to update key-value '${keyFlag}': the key-value is read-only (locked). Unlock it first.`);
        const row =
          action === "set"
            ? { name: keyFlag, label, value: String(flags.value ?? ""), contentType: String(flags["content-type"] || "text/plain"), locked: false }
            : { name: keyFlag, label, value: String(flags["secret-identifier"] || ""), contentType: "application/vnd.microsoft.appconfig.keyvaultref+json;charset=utf-8", locked: false };
        await patchCollection(store, "keyValues", [...items.filter((kv) => kv !== existing), row]);
        json({ key: row.name, label: row.label || null, value: action === "set" ? row.value : `{"uri":"${row.value}"}`, contentType: row.contentType, locked: false });
        return true;
      }
      if (action === "delete") {
        const existing = items.find((kv) => kv.name === keyFlag && (kv.label || "") === label);
        if (!existing) throw notFound();
        if (existing.locked) throw new Error("Failed to delete: the key-value is locked.");
        await patchCollection(store, "keyValues", items.filter((kv) => kv !== existing));
        say(`Deleted key-value '${keyFlag}' (label: ${label || "(No label)"}).`);
        return true;
      }
      if (action === "lock" || action === "unlock") {
        const existing = items.find((kv) => kv.name === keyFlag && (kv.label || "") === label);
        if (!existing) throw notFound();
        await patchCollection(store, "keyValues", items.map((kv) => (kv === existing ? { ...kv, locked: action === "lock" } : kv)));
        say(`Key-value '${keyFlag}' ${action}ed.`);
        return true;
      }
    }
    if (sub === "feature") {
      const items = rows(store, "featureFlags");
      const feature = String(flags.feature || "");
      const existing = items.find((ff) => ff.name === feature && (ff.label || "") === label);
      if (action === "list") {
        renderOutput(outputMode, ["Feature", "Label", "State", "Filter"], items.map((ff) => [ff.name, ff.label || "(No label)", ff.enabled ? "on" : "off", ff.filter === "None" ? "" : `${ff.filter}(${ff.filterValue || ""})`]), items);
        return true;
      }
      if (action === "set") {
        if (!feature) throw new Error("Usage: az appconfig feature set -n <store> --feature <name> [--label <l>]");
        await patchCollection(store, "featureFlags", [...items.filter((ff) => ff !== existing), { name: feature, label, enabled: false, filter: "None", filterValue: "", ...(existing || {}) }]);
        say(`Feature flag '${feature}' saved (state: ${existing?.enabled ? "on" : "off"}). Key: .appconfig.featureflag/${feature}`);
        return true;
      }
      if (action === "enable" || action === "disable") {
        if (!existing) throw notFound();
        await patchCollection(store, "featureFlags", items.map((ff) => (ff === existing ? { ...ff, enabled: action === "enable" } : ff)));
        say(`Feature flag '${feature}' -> ${action === "enable" ? "on" : "off"}`);
        return true;
      }
      if (action === "filter" && p4 === "add") {
        if (!existing) throw notFound();
        const params = String(flags["filter-parameters"] || "");
        const value = params.includes("=") ? params.split("=").slice(1).join("=") : params;
        await patchCollection(store, "featureFlags", items.map((ff) => (ff === existing ? { ...ff, filter: String(flags["filter-name"] || "Microsoft.Percentage"), filterValue: value } : ff)));
        say(`Filter '${flags["filter-name"] || "Microsoft.Percentage"}' added to '${feature}'.`);
        return true;
      }
    }
  }

  /* ------------------------------- Entra ID ------------------------------- */
  if (group === "ad" && (sub === "app" || sub === "sp")) {
    const appName = flags.id || flags["display-name"] || name;
    if (sub === "app" && action === "list") {
      const items = await list(T.appreg);
      renderOutput(outputMode, ["DisplayName", "AppId", "SignInAudience", "Secrets", "FederatedCreds"], items.map((r) => [r.name, guidFrom(`app:${r.name}`), r.properties?.signInAudience, rows(r, "clientSecrets").length, rows(r, "federatedCredentials").length]), items);
      return true;
    }
    if (sub === "sp" && action === "list") {
      const items = (await list(T.appreg)).filter((r) => r.properties?.servicePrincipal);
      renderOutput(outputMode, ["DisplayName", "AppId", "ObjectId", "RoleAssignments"], items.map((r) => [r.name, guidFrom(`app:${r.name}`), guidFrom(`sp:${r.name}`), rows(r, "roleAssignments").map((a) => a.name).join(", ")]), items);
      return true;
    }
    if (sub === "app" && action === "create") {
      const item = await create(T.appreg, appName, rg, { signInAudience: String(flags["sign-in-audience"] || "AzureADMyOrg"), servicePrincipal: false }, "—");
      json({ appId: guidFrom(`app:${item.name}`), displayName: item.name, signInAudience: item.properties.signInAudience, id: guidFrom(`obj:${item.name}`) });
      return true;
    }
    if (sub === "sp" && action === "create-for-rbac") {
      if (!appName) throw new Error("Usage: az ad sp create-for-rbac -n <name> [--role Contributor --scopes <scope>]");
      const items = await list(T.appreg);
      let app = items.find((r) => lower(r.name) === lower(appName));
      const secret = randomSecret();
      const expires = new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10);
      const role = flags.role ? [{ name: String(flags.role), scope: String(flags.scopes || "/subscriptions/b5d4c8e1-7a2f-4c9b-9d1e-3a6f8c2b4d10") }] : [];
      if (!app) {
        app = await create(T.appreg, appName, rg, { signInAudience: "AzureADMyOrg", servicePrincipal: true, clientSecrets: [{ name: "rbac", expires, hint: secret.slice(0, 3) }], roleAssignments: role }, "—");
      } else {
        await patchProps(app, { servicePrincipal: true, clientSecrets: [...rows(app, "clientSecrets"), { name: "rbac", expires, hint: secret.slice(0, 3) }], roleAssignments: [...rows(app, "roleAssignments"), ...role] });
      }
      print([{ kind: "muted", text: role.length ? `Creating '${role[0].name}' role assignment under scope '${role[0].scope}'` : "Creating service principal without role assignment" }]);
      print([{ kind: "err", text: "The output includes credentials that you must protect. Prefer federated credentials (OIDC) for CI/CD." }]);
      json({ appId: guidFrom(`app:${app.name}`), displayName: app.name, password: secret, tenant: guidFrom("tenant") });
      return true;
    }
    const app = await byName(T.appreg, appName, "--id <app>");
    if (sub === "app" && action === "show") {
      json({ appId: guidFrom(`app:${app.name}`), displayName: app.name, ...app.properties, clientSecrets: rows(app, "clientSecrets").map((s) => ({ displayName: s.name, endDateTime: s.expires, hint: s.hint })) });
      return true;
    }
    if (sub === "app" && action === "federated-credential") {
      const items = rows(app, "federatedCredentials");
      if (p4 === "list") {
        renderOutput(outputMode, ["Name", "Issuer", "Subject", "Audiences"], items.map((f) => [f.name, f.issuer, f.subject, f.audience]), items);
        return true;
      }
      if (p4 === "create") {
        let params = {};
        if (flags.parameters) {
          try {
            params = JSON.parse(String(flags.parameters));
          } catch {
            throw new Error("--parameters must be a JSON object: {\"name\":\"…\",\"issuer\":\"…\",\"subject\":\"…\",\"audiences\":[\"api://AzureADTokenExchange\"]}");
          }
        }
        const issuer = String(params.issuer || flags.issuer || "");
        const fc = {
          name: String(params.name || flags.name || ""),
          issuer,
          subject: String(params.subject || flags.subject || ""),
          audience: String((params.audiences || [])[0] || flags.audiences || "api://AzureADTokenExchange"),
          scenario: issuer === "https://token.actions.githubusercontent.com" ? "GitHub Actions" : issuer.includes("oic.prod-aks") ? "Kubernetes (AKS workload identity)" : issuer.includes("vstoken") ? "Azure DevOps (service connection)" : "Other issuer",
        };
        await patchCollection(app, "federatedCredentials", [...items, fc]);
        json(fc);
        return true;
      }
    }
    if (sub === "app" && action === "credential" && p4 === "reset") {
      const secret = randomSecret();
      const years = Number(flags.years || 1);
      const expires = new Date(Date.now() + years * 365 * 86400000).toISOString().slice(0, 10);
      const keep = truthy(flags.append) ? rows(app, "clientSecrets") : [];
      await patchCollection(app, "clientSecrets", [...keep, { name: String(flags["display-name"] || "cli-reset"), expires, hint: secret.slice(0, 3) }]);
      json({ appId: guidFrom(`app:${app.name}`), password: secret, tenant: guidFrom("tenant") });
      return true;
    }
  }
  if (group === "ad" && sub === "group") {
    if (action === "list") {
      const items = await list(T.group);
      renderOutput(outputMode, ["DisplayName", "Type", "Membership", "Members"], items.map((r) => [r.name, r.properties?.groupType, r.properties?.membershipType, rows(r, "members").length]), items);
      return true;
    }
    if (action === "create") {
      json(await create(T.group, flags["display-name"] || name, rg, { groupType: "Security", membershipType: "Assigned" }, "—"));
      return true;
    }
    if (action === "member") {
      const grp = await byName(T.group, flags.group || flags.g, "--group <group>");
      const items = rows(grp, "members");
      if (p4 === "list") {
        renderOutput(outputMode, ["Member", "Type"], items.map((m) => [m.name, m.memberType]), items);
        return true;
      }
      if (p4 === "add" || p4 === "remove") {
        const member = String(flags["member-id"] || "");
        const next = p4 === "add" ? [...items, { name: member, memberType: member.includes("@") ? "User" : "Service principal" }] : items.filter((m) => lower(m.name) !== lower(member));
        await patchCollection(grp, "members", next);
        say(`Member '${member}' ${p4 === "add" ? "added to" : "removed from"} '${grp.name}'.`);
        return true;
      }
    }
  }

  /* --------------------------- Managed identity --------------------------- */
  if (group === "identity") {
    if (sub === "list") {
      const items = await list(T.identity);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "ClientId", "FederatedCreds"], items.map((r) => [r.name, r.resourceGroupName, r.location, guidFrom(`mi:${r.name}`), rows(r, "federatedCredentials").length]), items);
      return true;
    }
    if (sub === "create") {
      json(await create(T.identity, name, rg, {}, "—"));
      return true;
    }
    if (sub === "federated-credential") {
      const mi = await byName(T.identity, flags["identity-name"], "--identity-name <identity>");
      const items = rows(mi, "federatedCredentials");
      if (action === "list") {
        renderOutput(outputMode, ["Name", "Issuer", "Subject"], items.map((f) => [f.name, f.issuer, f.subject]), items);
        return true;
      }
      if (action === "create") {
        const issuer = String(flags.issuer || "");
        const fc = {
          name: String(name || ""),
          issuer,
          subject: String(flags.subject || ""),
          audience: String(flags.audiences || "api://AzureADTokenExchange"),
          scenario: String(flags.subject || "").startsWith("system:serviceaccount:") ? "Kubernetes (AKS workload identity)" : issuer === "https://token.actions.githubusercontent.com" ? "GitHub Actions" : "Other issuer",
        };
        await patchCollection(mi, "federatedCredentials", [...items, fc]);
        json(fc);
        return true;
      }
      if (action === "delete") {
        await patchCollection(mi, "federatedCredentials", items.filter((f) => lower(f.name) !== lower(name)));
        say(`Deleted federated credential '${name}'.`);
        return true;
      }
    }
  }

  /* ---------------------------- Functions app ---------------------------- */
  if (group === "functionapp" && sub === "function" && action === "list") {
    const app = await byName(T.func, name);
    const items = rows(app, "functions");
    renderOutput(outputMode, ["Name", "Trigger", "Source", "AuthLevel", "Enabled"], items.map((f) => [f.name, f.trigger, f.source || "", f.authLevel, String(f.enabled !== false)]), items);
    return true;
  }

  /* ------------------------------ Event Hubs ------------------------------ */
  if (group === "eventhubs") {
    if (sub === "namespace" && action === "list") {
      const items = await list(T.eventhubs);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Sku", "TU", "Kafka", "Hubs"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.skuName, r.properties?.throughputUnits, String(!!r.properties?.kafka), rows(r, "hubs").length]), items);
      return true;
    }
    if (sub === "namespace" && action === "create") {
      const sku = { basic: "Basic", standard: "Standard", premium: "Premium" }[lower(flags.sku || "standard")] || "Standard";
      json(await create(T.eventhubs, name, rg, { skuName: sku, throughputUnits: Number(flags.capacity || 1), kafka: sku !== "Basic" && flags["enable-kafka"] !== "false" }, sku));
      return true;
    }
    if (sub === "eventhub") {
      const ns = await byName(T.eventhubs, flags["namespace-name"], "--namespace-name <ns>");
      const hubs = rows(ns, "hubs");
      if (action === "list") {
        renderOutput(outputMode, ["Name", "Partitions", "RetentionHours", "Capture", "Cleanup"], hubs.map((h) => [h.name, h.partitions, h.retentionHours, h.capture ? h.captureDestination || "on" : "off", h.cleanupPolicy || "Delete"]), hubs);
        return true;
      }
      if (action === "create") {
        if (!name) throw new Error("Usage: az eventhubs eventhub create --namespace-name <ns> -n <hub> [--partition-count 4] [--retention-time 24] [--cleanup-policy Delete|Compact]");
        const hub = { name: String(name), partitions: Number(flags["partition-count"] || 4), retentionHours: Number(flags["retention-time"] || flags["retention-time-in-hours"] || 24), capture: truthy(flags["enable-capture"]), captureDestination: String(flags["storage-account"] || ""), cleanupPolicy: String(flags["cleanup-policy"] || "Delete") };
        await patchProps(ns, { hubs: [...hubs, hub], consumerGroups: [...rows(ns, "consumerGroups"), { hub: hub.name, name: "$Default", userMetadata: "" }] });
        json(hub);
        return true;
      }
      if (action === "consumer-group") {
        const hubName = String(flags["eventhub-name"] || "");
        const groups = rows(ns, "consumerGroups");
        if (lower(positional[4]) === "list") {
          const filtered = groups.filter((g) => lower(g.hub) === lower(hubName));
          renderOutput(outputMode, ["Name", "EventHub", "UserMetadata"], filtered.map((g) => [g.name, g.hub, g.userMetadata || ""]), filtered);
          return true;
        }
        if (lower(positional[4]) === "create") {
          await patchCollection(ns, "consumerGroups", [...groups, { hub: hubName, name: String(name || ""), userMetadata: String(flags["user-metadata"] || "") }]);
          say(`Consumer group '${name}' created on '${hubName}'.`);
          return true;
        }
        if (lower(positional[4]) === "delete") {
          if (name === "$Default") throw new Error("The $Default consumer group cannot be deleted.");
          await patchCollection(ns, "consumerGroups", groups.filter((g) => !(lower(g.hub) === lower(hubName) && g.name === name)));
          say(`Consumer group '${name}' deleted.`);
          return true;
        }
      }
    }
  }

  /* ---------------------------- Azure Monitor ---------------------------- */
  if (group === "monitor") {
    if (sub === "app-insights" && action === "component") {
      const items = await list(T.appi);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Workspace", "Sampling", "AvailabilityTests"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.workspace || "", `${r.properties?.samplingPct ?? 100}%`, rows(r, "availabilityTests").length]), items);
      return true;
    }
    if (sub === "app-insights" && action === "web-test") {
      const items = (await list(T.appi)).flatMap((r) => rows(r, "availabilityTests").map((tst) => ({ component: r.name, ...tst })));
      renderOutput(outputMode, ["Name", "Component", "Kind", "Url", "Freq(s)", "Locations", "LastResult"], items.map((x) => [x.name, x.component, x.kind, x.url, x.frequencySec, x.locations, x.lastResult]), items);
      return true;
    }
    if (sub === "log-analytics" && action === "workspace") {
      if (p4 === "list") {
        const items = await list(T.log);
        renderOutput(outputMode, ["Name", "ResourceGroup", "Sku", "RetentionDays", "DailyCapGB"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.skuName, r.properties?.retention, r.properties?.dailyCap]), items);
        return true;
      }
      if (p4 === "table") {
        const ws = await byName(T.log, flags["workspace-name"], "--workspace-name <ws>");
        const items = rows(ws, "tables");
        const op = lower(positional[5]);
        if (op === "list") {
          renderOutput(outputMode, ["Table", "Plan", "Retention", "TotalRetention"], items.map((tb) => [tb.name, tb.plan, tb.retentionDays, tb.totalRetentionDays]), items);
          return true;
        }
        if (op === "update" || op === "create") {
          const existing = items.find((tb) => tb.name === name);
          const row = { name: String(name || ""), plan: String(flags.plan || existing?.plan || "Analytics"), retentionDays: Number(flags["retention-time"] || existing?.retentionDays || 30), totalRetentionDays: Number(flags["total-retention-time"] || existing?.totalRetentionDays || 90) };
          await patchCollection(ws, "tables", [...items.filter((tb) => tb !== existing), row]);
          json(row);
          return true;
        }
      }
    }
    if (sub === "action-group" && action === "list") {
      const items = await list(T.ag);
      renderOutput(outputMode, ["Name", "ShortName", "Enabled", "Receivers"], items.map((r) => [r.name, r.properties?.shortName, String(r.properties?.enabled !== false), rows(r, "receivers").map((x) => `${x.receiverType}:${x.target}`).join(", ")]), items);
      return true;
    }
    if (sub === "data-collection" && action === "rule" && p4 === "list") {
      const items = await list(T.dcr);
      renderOutput(outputMode, ["Name", "Platform", "Destination", "DataSources", "Associations"], items.map((r) => [r.name, r.properties?.platform, r.properties?.destination, rows(r, "dataSources").map((d) => d.sourceType).join(", "), rows(r, "associations").length]), items);
      return true;
    }
    if (sub === "account" && action === "list") {
      const items = await list(T.amw);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "LinkedClusters", "RuleGroups"], items.map((r) => [r.name, r.resourceGroupName, r.location, rows(r, "linkedClusters").map((c) => c.name).join(", "), rows(r, "ruleGroups").length]), items);
      return true;
    }
  }
  if (group === "grafana" && sub === "list") {
    const items = await list(T.grafana);
    renderOutput(outputMode, ["Name", "ResourceGroup", "Sku", "Version", "Endpoint"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.skuName, r.properties?.majorVersion, `https://${r.name}.grafana.azure.com`]), items);
    return true;
  }

  /* --------------------------------- SQL --------------------------------- */
  if (group === "sql") {
    if (sub === "server" && action === "list") {
      const items = await list(T.sql);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "EntraOnly", "FQDN"], items.map((r) => [r.name, r.resourceGroupName, r.location, String(!!r.properties?.entraOnlyAuth), `${r.name}.database.windows.net`]), items);
      return true;
    }
    const server = await byName(T.sql, flags.s || flags.server, "-s <server>");
    if (sub === "db" && action === "list") {
      const items = rows(server, "databases");
      const retention = rows(server, "backupRetention");
      renderOutput(outputMode, ["Name", "Tier", "MaxSizeGB", "PITRdays", "LTR"], items.map((d) => {
        const br = retention.find((b) => lower(b.name) === lower(d.name));
        return [d.name, d.tier, d.maxSizeGb, br?.pitrDays ?? 7, br ? `${br.ltrWeekly}/${br.ltrMonthly}/${br.ltrYearly}` : "None"];
      }), items);
      return true;
    }
    if (sub === "db" && action === "create") {
      const items = rows(server, "databases");
      const row = { name: String(name || ""), tier: String(flags["edition"] || "General Purpose"), maxSizeGb: Number(flags["max-size"] || 32), geoReplica: false, tde: true };
      await patchCollection(server, "databases", [...items, row]);
      json(row);
      return true;
    }
    if (sub === "failover-group") {
      const groups = rows(server, "failoverGroups");
      if (action === "list") {
        renderOutput(outputMode, ["Name", "Partner", "Policy", "GraceHours", "Databases", "Role"], groups.map((g) => [g.name, g.partnerServer, g.policy, g.graceHours, g.databases, g.role]), groups);
        return true;
      }
      if (action === "create") {
        const row = { name: String(name || ""), partnerServer: String(flags["partner-server"] || ""), policy: String(flags["failover-policy"] || "Automatic"), graceHours: Number(flags["grace-period"] || 1), databases: String(flags["add-db"] || ""), role: "Primary" };
        await patchCollection(server, "failoverGroups", [...groups, row]);
        say(`Failover group '${row.name}' created. Listener: ${row.name}.database.windows.net (read-write), ${row.name}.secondary.database.windows.net (read-only)`);
        return true;
      }
      if (action === "set-primary") {
        // -s es el servidor que pasará a ser primario (el secundario actual).
        const owner = (await list(T.sql)).find((r) => rows(r, "failoverGroups").some((g) => lower(g.name) === lower(name) && (lower(g.partnerServer) === lower(server.name) || lower(r.name) === lower(server.name))));
        if (!owner) throw notFound();
        const fg = rows(owner, "failoverGroups").find((g) => lower(g.name) === lower(name));
        const newRole = lower(owner.name) === lower(server.name) ? "Primary" : "Secondary";
        await patchCollection(owner, "failoverGroups", rows(owner, "failoverGroups").map((g) => (g === fg ? { ...g, role: newRole } : g)));
        say(`Failover group '${fg.name}': ${server.name} is now PRIMARY${truthy(flags["allow-data-loss"]) ? " (forced, possible data loss)" : " (planned, no data loss)"}. The listener now points to ${server.name}.`);
        return true;
      }
    }
  }
  if (group === "postgres" && sub === "flexible-server" && action === "list") {
    const items = await list("Microsoft.DBforPostgreSQL/flexibleServers");
    renderOutput(outputMode, ["Name", "ResourceGroup", "Version", "Tier", "HA"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.version, r.properties?.tier, String(!!r.properties?.highAvailability)]), items);
    return true;
  }
  if (group === "mysql" && sub === "flexible-server") {
    if (action === "list") {
      const items = await list(T.mysql);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Version", "Tier", "HA", "BackupDays"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.version, r.properties?.tier, r.properties?.highAvailability, r.properties?.backupRetentionDays]), items);
      return true;
    }
    if (action === "create") {
      const tier = String(flags.tier || "GeneralPurpose");
      json(await create(T.mysql, name, rg, { version: String(flags.version || "8.0.21"), tier, adminLogin: String(flags["admin-user"] || "mysqladmin"), storageGb: Number(flags["storage-size"] || 64), highAvailability: String(flags["high-availability"] || "Disabled"), backupRetentionDays: Number(flags["backup-retention"] || 7) }, tier));
      return true;
    }
  }

  /* --------------------------------- AKS --------------------------------- */
  const ADDONS = {
    monitoring: "monitoring",
    "azure-keyvault-secrets-provider": "keyVaultSecretsProvider",
    "azure-policy": "azurePolicy",
  };
  if (group === "aks" && ["show", "get-upgrades", "upgrade", "enable-addons", "disable-addons", "update", "mesh", "nodepool", "get-credentials"].includes(sub)) {
    const cluster = await byName(T.aks, sub === "nodepool" ? flags["cluster-name"] : name, sub === "nodepool" ? "--cluster-name <cluster>" : "-n <cluster>");
    const p = cluster.properties || {};
    if (sub === "show") {
      json({ name: cluster.name, kubernetesVersion: p.kubernetesVersion, oidcIssuerProfile: { enabled: !!p.oidcIssuer, issuerUrl: p.oidcIssuer ? aksIssuerUrl(cluster.location, cluster.name) : null }, securityProfile: { workloadIdentity: { enabled: !!p.workloadIdentity }, defender: { enabled: !!p.defenderForContainers } }, networkProfile: { networkPlugin: p.networkPlugin, networkPolicy: p.networkPolicy }, autoUpgradeProfile: { upgradeChannel: p.upgradeChannel, nodeOSUpgradeChannel: p.nodeOsUpgradeChannel }, serviceMeshProfile: { mode: p.istioServiceMesh ? "Istio" : "Disabled" }, disableLocalAccounts: !!p.disableLocalAccounts, addonProfiles: { omsagent: { enabled: !!p.monitoring }, azureKeyvaultSecretsProvider: { enabled: !!p.keyVaultSecretsProvider }, azurepolicy: { enabled: !!p.azurePolicy } }, extensions: rows(cluster, "extensions").map((e) => e.name) });
      return true;
    }
    if (sub === "get-credentials") {
      if (p.disableLocalAccounts && truthy(flags.admin)) throw new Error("(BadRequest) Getting static credential is not allowed because this cluster is set to disable local accounts.");
      say(`Merged "${cluster.name}${truthy(flags.admin) ? "-admin" : ""}" as current context in /home/user/.kube/config`, p.entraRbac && !truthy(flags.admin) ? "Tip: run 'kubelogin convert-kubeconfig -l azurecli' to use Entra ID tokens." : "");
      return true;
    }
    if (sub === "get-upgrades") {
      const versions = ["1.29.8", "1.30.4", "1.31.1", "1.32.5", "1.33.1"];
      const [maj, min] = String(p.kubernetesVersion).split(".").map(Number);
      const upgrades = versions.filter((ver) => {
        const [a, b] = ver.split(".").map(Number);
        return a === maj && (b === min + 1 || (b === min && ver !== p.kubernetesVersion));
      });
      renderOutput(outputMode, ["Name", "ResourceGroup", "MasterVersion", "Upgrades"], [[cluster.name, cluster.resourceGroupName, p.kubernetesVersion, upgrades.join(", ") || "None available"]], { controlPlaneProfile: { kubernetesVersion: p.kubernetesVersion, upgrades: upgrades.map((kubernetesVersion) => ({ kubernetesVersion })) } });
      return true;
    }
    if (sub === "upgrade") {
      const k = String(flags.k || flags["kubernetes-version"] || "");
      if (!k) throw new Error("Usage: az aks upgrade -n <cluster> -k <version> [--control-plane-only]");
      await patchProps(cluster, { kubernetesVersion: k });
      say(`Kubernetes may be unavailable during cluster upgrades.`, `Upgrading control plane${truthy(flags["control-plane-only"]) ? "" : " and all node pools (surge: max 10%, cordon + drain respecting PodDisruptionBudgets)"} to ${k}... Succeeded.`);
      return true;
    }
    if (sub === "enable-addons" || sub === "disable-addons") {
      const addons = String(flags.a || flags.addons || "").split(",").map((x) => x.trim()).filter(Boolean);
      if (!addons.length) throw new Error("Usage: az aks enable-addons -n <cluster> -a monitoring,azure-keyvault-secrets-provider,azure-policy");
      const props = {};
      for (const addon of addons) {
        if (!ADDONS[addon]) throw new Error(`Unknown add-on '${addon}'. Supported: ${Object.keys(ADDONS).join(", ")}`);
        props[ADDONS[addon]] = sub === "enable-addons";
      }
      await patchProps(cluster, props);
      say(`${sub === "enable-addons" ? "Enabled" : "Disabled"} add-on(s): ${addons.join(", ")} on '${cluster.name}'.`);
      return true;
    }
    if (sub === "update") {
      const props = {};
      if (flags["enable-oidc-issuer"]) props.oidcIssuer = true;
      if (flags["enable-workload-identity"]) props.workloadIdentity = true;
      if (flags["disable-workload-identity"]) props.workloadIdentity = false;
      if (flags["network-policy"]) props.networkPolicy = String(flags["network-policy"]);
      if (flags["enable-defender"]) props.defenderForContainers = true;
      if (flags["disable-defender"]) props.defenderForContainers = false;
      if (flags["enable-azure-monitor-metrics"]) props.managedPrometheus = true;
      if (flags["auto-upgrade-channel"]) props.upgradeChannel = String(flags["auto-upgrade-channel"]);
      if (flags["node-os-upgrade-channel"]) props.nodeOsUpgradeChannel = String(flags["node-os-upgrade-channel"]);
      if (flags["disable-local-accounts"]) props.disableLocalAccounts = true;
      if (flags["enable-local-accounts"]) props.disableLocalAccounts = false;
      if (flags["enable-image-cleaner"]) props.imageCleaner = true;
      if (flags["enable-azure-rbac"]) props.entraRbac = true;
      if (!Object.keys(props).length) throw new Error("Usage: az aks update -n <cluster> [--enable-oidc-issuer] [--enable-workload-identity] [--network-policy azure|calico|cilium] [--enable-defender] [--enable-azure-monitor-metrics] [--auto-upgrade-channel patch|stable|rapid|node-image|none] [--disable-local-accounts] [--enable-image-cleaner]");
      await patchProps(cluster, props);
      json({ name: cluster.name, updated: props });
      return true;
    }
    if (sub === "mesh") {
      if (action !== "enable" && action !== "disable") throw new Error("Usage: az aks mesh enable|disable -n <cluster>");
      await patchProps(cluster, { istioServiceMesh: action === "enable" });
      say(action === "enable" ? "Istio add-on enabled (revision asm-1-24). Label namespaces with istio.io/rev=asm-1-24 to inject sidecars." : "Istio add-on disabled.");
      return true;
    }
    if (sub === "nodepool") {
      const pools = rows(cluster, "nodePools");
      if (action === "list") {
        renderOutput(outputMode, ["Name", "Mode", "VmSize", "Count", "Autoscale", "OsType"], pools.map((np) => [np.name, np.mode, np.vmSize, np.count, String(!!np.autoscale), np.osType]), pools);
        return true;
      }
      if (action === "scale") {
        const np = pools.find((x) => lower(x.name) === lower(name));
        if (!np) throw notFound();
        if (np.autoscale) throw new Error("Cannot scale manually a node pool with the cluster autoscaler enabled. Use --update-cluster-autoscaler --min-count/--max-count.");
        await patchCollection(cluster, "nodePools", pools.map((x) => (x === np ? { ...x, count: Number(flags["node-count"] || x.count) } : x)));
        say(`Node pool '${np.name}' scaled to ${flags["node-count"]} node(s).`);
        return true;
      }
      if (action === "add") {
        const row = { name: String(name || ""), mode: String(flags.mode || "User"), vmSize: String(flags["node-vm-size"] || "Standard_D2s_v3"), count: Number(flags["node-count"] || 3), autoscale: truthy(flags["enable-cluster-autoscaler"]), osType: String(flags["os-type"] || "Linux") };
        await patchCollection(cluster, "nodePools", [...pools, row]);
        json(row);
        return true;
      }
    }
  }
  if (group === "k8s-configuration" && sub === "flux") {
    const cluster = await byName(T.aks, flags.c || flags["cluster-name"], "-c <cluster>");
    const items = rows(cluster, "fluxConfigurations");
    if (action === "list") {
      renderOutput(outputMode, ["Name", "Namespace", "Scope", "Repo", "Branch", "Path", "Compliance"], items.map((f) => [f.name, f.namespace, f.scope, f.repoUrl, f.branch, f.path, f.compliance]), items);
      return true;
    }
    if (action === "create") {
      const kustom = String(flags.kustomization || "");
      const pathMatch = /path=([^\s]+)/.exec(kustom);
      const row = { name: String(name || ""), namespace: String(flags.namespace || "flux-system"), scope: String(flags.scope || "cluster"), repoUrl: String(flags.u || flags.url || ""), branch: String(flags.branch || "main"), path: pathMatch ? pathMatch[1] : "./", syncIntervalMin: 10, compliance: "Pending" };
      const exts = rows(cluster, "extensions");
      const props = { fluxConfigurations: [...items, row] };
      if (!exts.some((e) => e.name === "microsoft.flux")) {
        props.extensions = [...exts, { name: "microsoft.flux", version: "latest", state: "Succeeded" }];
        print([{ kind: "muted", text: "'Microsoft.Flux' extension not found on the cluster: installing it first..." }]);
      }
      await patchProps(cluster, props);
      json(row);
      return true;
    }
    if (action === "delete") {
      await patchCollection(cluster, "fluxConfigurations", items.filter((f) => lower(f.name) !== lower(name)));
      say(`Flux configuration '${name}' deleted.`);
      return true;
    }
  }
  if (group === "k8s-extension") {
    const cluster = await byName(T.aks, flags.c || flags["cluster-name"], "-c <cluster>");
    const items = rows(cluster, "extensions");
    if (sub === "list") {
      renderOutput(outputMode, ["ExtensionType", "Version", "ProvisioningState"], items.map((e) => [e.name, e.version, e.state]), items);
      return true;
    }
    if (sub === "create") {
      const type = lower(flags["extension-type"]);
      await patchCollection(cluster, "extensions", [...items.filter((e) => e.name !== type), { name: type, version: "latest", state: "Succeeded" }]);
      say(`Extension '${type}' installed on '${cluster.name}'.`);
      return true;
    }
  }

  /* --------------------------------- ARO --------------------------------- */
  if (group === "aro") {
    if (sub === "list") {
      const items = await list(T.aro);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Location", "Version", "ApiVisibility", "Workers"], items.map((r) => [r.name, r.resourceGroupName, r.location, r.properties?.version, r.properties?.apiVisibility, r.properties?.workerCount]), items);
      return true;
    }
    if (sub === "create") {
      if (!flags.vnet || !flags["master-subnet"] || !flags["worker-subnet"]) throw new Error("Usage: az aro create -n <cluster> -g <rg> --vnet <vnet> --master-subnet <subnet> --worker-subnet <subnet> [--worker-count 3] [--apiserver-visibility Private] [--ingress-visibility Private] [--pull-secret @pull-secret.txt]");
      json(await create(T.aro, name, rg, {
        version: String(flags.version || "4.16.30"),
        domain: String(flags.domain || name),
        vnet: String(flags.vnet),
        masterSubnet: String(flags["master-subnet"]),
        workerSubnet: String(flags["worker-subnet"]),
        workerCount: Number(flags["worker-count"] || 3),
        workerVmSize: String(flags["worker-vm-size"] || "Standard_D4s_v3"),
        apiVisibility: String(flags["apiserver-visibility"] || "Public"),
        ingressVisibility: String(flags["ingress-visibility"] || "Public"),
        fipsEnabled: truthy(flags["fips-validated-modules"]),
        pullSecret: !!flags["pull-secret"],
      }, "—"));
      if (!flags["pull-secret"]) print([{ kind: "muted", text: "No --pull-secret provided: the cluster cannot pull Red Hat certified content (OperatorHub) until you add one." }, blank]);
      return true;
    }
    const cluster = await byName(T.aro, name);
    const p = cluster.properties || {};
    if (sub === "show") {
      json({ name: cluster.name, clusterProfile: { version: p.version, domain: p.domain, fipsValidatedModules: p.fipsEnabled ? "Enabled" : "Disabled" }, consoleProfile: { url: `https://console-openshift-console.apps.${p.domain}.${cluster.location}.aroapp.io/` }, apiserverProfile: { visibility: p.apiVisibility, url: `https://api.${p.domain}.${cluster.location}.aroapp.io:6443/` }, ingressProfiles: [{ name: "default", visibility: p.ingressVisibility }], workerProfiles: rows(cluster, "machineSets") });
      return true;
    }
    if (sub === "list-credentials") {
      const raw = (guidFrom(cluster.name) + guidFrom(`kubeadmin:${cluster.name}`)).replace(/-/g, "");
      json({ kubeadminUsername: "kubeadmin", kubeadminPassword: [0, 7, 14, 21].map((i) => raw.slice(i, i + 5)).join("-") });
      return true;
    }
    if (sub === "update" || sub === "upgrade") {
      const version = String(flags.version || "");
      if (!version) throw new Error("Usage: az aro update -n <cluster> --version <4.x.y>  (in-cluster upgrades are usually done with 'oc adm upgrade')");
      await patchProps(cluster, { version });
      say(`Cluster '${cluster.name}' upgrading ${p.version} -> ${version} (ClusterVersion operator). Check with: oc get clusterversion`);
      return true;
    }
  }

  /* ------------------------------ Azure DevOps ----------------------------- */
  if (group === "devops" || group === "pipelines" || group === "repos") {
    const orgFlag = String(flags.org || flags.organization || "").replace(/^https:\/\/dev\.azure\.com\//, "").replace(/\/$/, "");
    const org = await firstOrNamed(T.ado, orgFlag || null, "Azure DevOps organization");
    const projectFlag = flags.project || flags.p;
    const inProject = (row) => !projectFlag || lower(row.project) === lower(projectFlag);
    if (group === "devops" && sub === "project" && action === "list") {
      const items = rows(org, "projects");
      renderOutput(outputMode, ["Name", "Process", "Visibility", "VersionControl"], items.map((x) => [x.name, x.process, x.visibility, x.versionControl]), { value: items, organization: `https://dev.azure.com/${org.name}` });
      return true;
    }
    if (group === "devops" && sub === "project" && action === "create") {
      const row = { name: String(name || ""), process: String(flags.process || "Agile"), visibility: String(flags.visibility || "Private"), versionControl: String(flags["source-control"] || "Git") === "tfvc" ? "TFVC" : "Git" };
      await patchCollection(org, "projects", [...rows(org, "projects"), row]);
      json(row);
      return true;
    }
    if (group === "devops" && sub === "service-endpoint" && action === "list") {
      const items = rows(org, "serviceConnections").filter(inProject);
      renderOutput(outputMode, ["Name", "Project", "Type", "AuthScheme", "Scope"], items.map((x) => [x.name, x.project, x.connType, x.authScheme, x.scope || ""]), items);
      return true;
    }
    if (group === "repos" && sub === "list") {
      const items = rows(org, "repos").filter(inProject);
      renderOutput(outputMode, ["Name", "Project", "DefaultBranch", "BranchPolicy"], items.map((x) => [x.name, x.project, x.defaultBranch, String(!!x.branchPolicy)]), items);
      return true;
    }
    if (group === "pipelines" && sub === "list") {
      const items = rows(org, "pipelines").filter(inProject);
      renderOutput(outputMode, ["Name", "Project", "Kind", "YamlPath", "Pool", "LastRun"], items.map((x) => [x.name, x.project, x.kind, x.yamlPath || "", x.agentPool, x.lastRun]), items);
      return true;
    }
    if (group === "pipelines" && sub === "run") {
      const items = rows(org, "pipelines");
      const pl = items.find((x) => lower(x.name) === lower(name) && inProject(x));
      if (!pl) throw notFound();
      await patchCollection(org, "pipelines", items.map((x) => (x === pl ? { ...x, lastRun: "Succeeded" } : x)));
      json({ id: Math.floor(Math.random() * 90000) + 10000, definition: { name: pl.name }, project: { name: pl.project }, status: "inProgress", sourceBranch: `refs/heads/${flags.branch || "main"}` });
      return true;
    }
    if (group === "pipelines" && sub === "variable-group" && action === "list") {
      const items = rows(org, "variableGroups").filter(inProject);
      renderOutput(outputMode, ["Name", "Project", "KeyVault", "Variables"], items.map((x) => [x.name, x.project, x.keyVault || "", x.variables]), items);
      return true;
    }
  }

  /* ------------------------------ Conectividad ----------------------------- */
  if (group === "network") {
    if (sub === "nat" && action === "gateway") {
      if (p4 === "list") {
        const items = await list(T.natgw);
        renderOutput(outputMode, ["Name", "ResourceGroup", "PublicIPs", "IdleTimeout", "Subnets"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.publicIps, `${r.properties?.idleTimeoutMin} min`, rows(r, "subnetAssociations").map((s) => s.name).join(", ")]), items);
        return true;
      }
      if (p4 === "create") {
        json(await create(T.natgw, name, rg, { idleTimeoutMin: Number(flags["idle-timeout"] || 4), publicIps: String(flags["public-ip-addresses"] || "pip").split(/[ ,]+/).filter(Boolean).length }, "Standard"));
        return true;
      }
    }
    if (sub === "vnet-gateway" && action === "list") {
      const items = await list(T.vgw);
      renderOutput(outputMode, ["Name", "ResourceGroup", "GatewayType", "VpnType", "Sku", "ActiveActive"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.gatewayType, r.properties?.vpnType, r.properties?.gatewaySku, String(!!r.properties?.activeActive)]), items);
      return true;
    }
    if (sub === "vpn-connection" && action === "list") {
      const items = (await list(T.vgw)).flatMap((r) => rows(r, "connections").map((cn) => ({ gateway: r.name, ...cn })));
      renderOutput(outputMode, ["Name", "Gateway", "Type", "Peer", "Status"], items.map((x) => [x.name, x.gateway, x.type, x.peer, x.status]), items);
      return true;
    }
    if (sub === "local-gateway") {
      if (action === "list") {
        const items = await list(T.lng);
        renderOutput(outputMode, ["Name", "ResourceGroup", "GatewayIp", "AddressPrefixes", "BgpAsn"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.gatewayIp, r.properties?.addressPrefixes, r.properties?.bgpAsn || ""]), items);
        return true;
      }
      if (action === "create") {
        json(await create(T.lng, name, rg, { gatewayIp: String(flags["gateway-ip-address"] || ""), addressPrefixes: String(flags["local-address-prefixes"] || ""), bgpAsn: Number(flags.asn || 0), bgpPeerIp: String(flags["bgp-peering-address"] || "") }, "—"));
        return true;
      }
    }
    if (sub === "express-route" && action === "list") {
      const items = await list(T.er);
      renderOutput(outputMode, ["Name", "Provider", "Location", "Bandwidth", "Sku", "ProviderStatus"], items.map((r) => [r.name, r.properties?.provider, r.properties?.peeringLocation, `${r.properties?.bandwidthMbps} Mbps`, `${r.properties?.skuTier}_${r.properties?.skuFamily}`, r.properties?.providerStatus]), items);
      return true;
    }
    if (sub === "private-dns" && action === "zone" && p4 === "list") {
      const items = (await list(T.dns)).filter((r) => r.properties?.zoneType === "Private");
      renderOutput(outputMode, ["Name", "ResourceGroup", "Records", "VnetLinks"], items.map((r) => [r.name, r.resourceGroupName, rows(r, "records").length, rows(r, "vnetLinks").map((l) => l.vnet).join(", ")]), items);
      return true;
    }
  }
  if (group === "afd" && sub === "profile" && action === "list") {
    const items = await list(T.afd);
    renderOutput(outputMode, ["Name", "ResourceGroup", "Sku", "WAF", "Endpoints"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.tier, String(!!r.properties?.wafPolicy), rows(r, "endpoints").length]), items);
    return true;
  }

  /* ---------------------------- Copias y DR ---------------------------- */
  if (group === "dataprotection") {
    if (sub === "backup-vault" && action === "list") {
      const items = await list(T.bvault);
      renderOutput(outputMode, ["Name", "ResourceGroup", "Redundancy", "Immutability", "Instances"], items.map((r) => [r.name, r.resourceGroupName, r.properties?.redundancy, r.properties?.immutability, rows(r, "backupInstances").length]), items);
      return true;
    }
    if (sub === "backup-instance" && action === "list") {
      const vault = await byName(T.bvault, flags["vault-name"], "--vault-name <vault>");
      const items = rows(vault, "backupInstances");
      renderOutput(outputMode, ["Name", "DatasourceType", "Policy", "ProtectionStatus"], items.map((x) => [x.name, x.datasourceType, x.policy, x.status]), items);
      return true;
    }
  }
  if (group === "backup" && sub === "item" && action === "list") {
    const vault = await byName(T.rsv, flags["vault-name"] || flags.v, "--vault-name <vault>");
    const items = rows(vault, "backupItems");
    renderOutput(outputMode, ["Name", "Workload", "Policy", "LastBackup"], items.map((x) => [x.name, x.workload, x.policy, x.lastBackup]), items);
    return true;
  }
  if (group === "site-recovery" && sub === "protected-item" && action === "list") {
    const vault = await byName(T.rsv, flags["vault-name"], "--vault-name <vault>");
    const items = rows(vault, "replicatedItems");
    renderOutput(outputMode, ["Name", "Source", "Target", "RPO(min)", "Health", "FailoverState", "TestFailover"], items.map((x) => [x.name, x.sourceRegion, x.targetRegion, x.rpoMinutes, x.health, x.failoverState, x.lastTestFailover]), items);
    return true;
  }

  /* ----------------------------- ADLS Gen2 ----------------------------- */
  if (group === "storage" && sub === "fs") {
    const account = await byName(T.storage, flags["account-name"], "--account-name <account>");
    if (!account.properties?.isHnsEnabled) throw new Error(`The account '${account.name}' does not have a hierarchical namespace: 'az storage fs' requires ADLS Gen2 (HNS).`);
    if (action === "list") {
      const items = rows(account, "containers");
      renderOutput(outputMode, ["Name", "PublicAccess", "Blobs"], items.map((x) => [x.name, x.publicAccess, x.blobs ?? 0]), items);
      return true;
    }
    if (action === "create") {
      await patchCollection(account, "containers", [...rows(account, "containers"), { name: String(name || ""), publicAccess: "Private", immutable: false, blobs: 0 }]);
      say(`File system '${name}' created: abfss://${name}@${account.name}.dfs.core.windows.net/`);
      return true;
    }
    if (action === "access") {
      const fs = String(flags.f || flags["file-system"] || "");
      const path = String(flags.p || flags.path || "/");
      const acls = rows(account, "aclEntries");
      if (p4 === "show") {
        const entries = acls.filter((a) => a.filesystem === fs && a.path === path);
        const acl = ["user::rwx", ...entries.filter((e) => !e.defaultAcl).map((e) => `${e.principalType === "servicePrincipal" ? "user" : e.principalType}:${e.principalType === "other" || e.principalType === "mask" ? "" : e.principal}:${e.permissions}`), ...entries.filter((e) => e.defaultAcl).map((e) => `default:${e.principalType === "servicePrincipal" ? "user" : e.principalType}:${e.principal}:${e.permissions}`)];
        json({ acl: acl.join(","), group: "$superuser", owner: "$superuser", permissions: "rwxr-x---" });
        return true;
      }
      if (p4 === "set" || p4 === "update-recursive") {
        const spec = String(flags.acl || "");
        const parsed = spec.split(",").map((part) => part.trim()).filter(Boolean).map((part) => {
          const bits = part.split(":");
          const isDefault = bits[0] === "default";
          const [type, principal, perms] = isDefault ? bits.slice(1) : bits;
          return { filesystem: fs, path, principalType: type === "user" ? "user" : type, principal: principal || type, permissions: perms, defaultAcl: isDefault };
        });
        if (!parsed.length) throw new Error("Usage: az storage fs access set --account-name <acct> -f <fs> -p <path> --acl \"group:<objectId>:r-x,default:group:<objectId>:r-x\"");
        const next = acls.filter((a) => !(a.filesystem === fs && a.path === path && parsed.some((x) => x.principal === a.principal && x.defaultAcl === a.defaultAcl)));
        await patchCollection(account, "aclEntries", [...next, ...parsed]);
        say(`ACL updated on ${fs}${path}${p4 === "update-recursive" ? " (recursively applied to existing children)" : " (only this path: use update-recursive for existing children; default ACLs apply to new children)"}.`);
        return true;
      }
    }
  }

  if (group === "keyvault" && sub === "secret" && action === "delete") {
    const vault = await byName(T.kv, flags["vault-name"], "--vault-name <vault>");
    const items = rows(vault, "secrets");
    if (!items.some((s) => lower(s.name) === lower(name))) throw notFound();
    await patchCollection(vault, "secrets", items.filter((s) => lower(s.name) !== lower(name)));
    say(`Secret '${name}' deleted.${vault.properties?.softDelete ? ` Recoverable for ${vault.properties.softDelete} days (soft delete)${vault.properties?.purgeProtection ? "; purge protection prevents permanent deletion" : ""}.` : ""}`);
    return true;
  }

  return false;
}
