// =====================================================================
//  Cloud Shell simulado: gcloud, gsutil, bq, kubectl y comandos básicos
// =====================================================================
import { TYPES, getType, getService, API_LIST, fieldVisible, inCidr } from './registry.js';

const kebab = (s) => s.replace(/_/g, '-');
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const q = (v) => (/[\s,;|&<>"'*$]/.test(String(v)) ? `"${String(v).replace(/"/g, '\\"')}"` : String(v));
const isEmpty = (v) => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);

// ---------------------------------------------------------------- Comando equivalente
export function buildCommand(tp, name, data, project) {
  const flagsFor = (skip = []) => {
    const out = [];
    for (const f of tp.fields) {
      if (skip.includes(f.id) || !fieldVisible(f, data)) continue;
      const v = data[f.id];
      const flag = f.flag || kebab(f.id);
      const isDefault = JSON.stringify(v) === JSON.stringify(f.def);
      if (f.type === 'bool') { if (v !== undefined && !!v !== !!f.def) out.push(v ? `--${flag}` : `--no-${flag}`); continue; }
      if (isEmpty(v) || (isDefault && !f.req && !f.imm)) continue;
      if (f.type === 'password') { out.push(`--${flag}=********`); continue; }
      if (Array.isArray(v)) out.push(`--${flag}=${q(v.join(','))}`);
      else if (typeof v === 'object') out.push(`--${flag}=${q(Object.entries(v).map(([k, x]) => `${k}=${x}`).join(','))}`);
      else out.push(`--${flag}=${q(v)}`);
    }
    return out;
  };
  const join = (base, flags) => [base, ...flags].join(' \\\n    ');
  switch (tp.key) {
    case 'apis.enabled': return `gcloud services enable ${name}`;
    case 'iam.policy': return (data.roles || ['roles/viewer']).map((r) => `gcloud projects add-iam-policy-binding ${project} --member=${data.principal_type === 'allUsers' ? 'allUsers' : `${data.principal_type || 'user'}:${name}`} --role=${r}`).join('\n');
    case 'storage.buckets': return join(`gcloud storage buckets create gs://${name}`, [`--location=${data.location || 'US'}`, `--default-storage-class=${data.storage_class === 'Autoclass' ? 'STANDARD' : data.storage_class || 'STANDARD'}`, ...(data.access_control === 'Uniform' ? ['--uniform-bucket-level-access'] : []), ...(data.public_access_prevention ? ['--public-access-prevention'] : [])]);
    case 'storage.objects': return `gcloud storage cp ./${name.split('/').pop()} gs://${data.bucket}/${name}`;
    case 'bigquery.datasets': return `bq mk --dataset --location=${data.location || 'US'}${data.description ? ` --description=${q(data.description)}` : ''} ${project}:${name}`;
    case 'bigquery.tables': return data.table_type === 'View' ? `bq mk --use_legacy_sql=false --view=${q(data.view_query || 'SELECT 1')} ${project}:${data.dataset}.${name}` : `bq mk --table ${project}:${data.dataset}.${name} ${data.schema || ''}`;
    case 'bigquery.queries': return `bq query --use_legacy_sql=false ${q((data.sql || '').replace(/\n/g, ' '))}`;
    case 'gke.workloads': return `kubectl create deployment ${name} --image=${data.image} --replicas=${data.replicas ?? 1} -n ${data.namespace || 'default'}`;
    case 'gke.services': return `kubectl expose deployment ${name} --type=${data.service_type === 'Ingress' ? 'LoadBalancer' : data.service_type} --port=${data.port} --target-port=${data.target_port} -n ${data.namespace || 'default'}`;
  }
  if (!tp.cli) return `# ${tp.label.en}: no gcloud command in this simulator. Use the console or the REST API.`;
  const verb = tp.createVerb || 'create';
  const nameArg = tp.autoName ? (tp.parentField && data[tp.parentField] ? '' : '') : name;
  let base = `gcloud ${tp.cli} ${verb}${nameArg ? ' ' + q(nameArg) : ''}`;
  if (tp.key === 'run.services') base = `gcloud run deploy ${name}`;
  if (tp.key === 'functions.functions') base = `gcloud functions deploy ${name}`;
  if (tp.key === 'appengine.services') return 'gcloud app deploy app.yaml';
  return join(base, flagsFor());
}

// ---------------------------------------------------------------- Analizador de argumentos
function tokenize(line) {
  const out = []; let cur = '', quote = null, has = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (quote) { if (c === quote) quote = null; else if (c === '\\' && line[i + 1] === quote) { cur += quote; i++; } else cur += c; continue; }
    if (c === '"' || c === "'") { quote = c; has = true; continue; }
    if (/\s/.test(c)) { if (cur || has) out.push(cur); cur = ''; has = false; continue; }
    if (c === '\\' && line[i + 1] === '\n') { i++; continue; }
    cur += c;
  }
  if (cur || has) out.push(cur);
  return out;
}
function parseArgs(tokens) {
  const pos = [], flags = {};
  for (let i = 0; i < tokens.length; i++) {
    const tk = tokens[i];
    if (tk.startsWith('--')) {
      const eq = tk.indexOf('=');
      if (eq > 0) flags[tk.slice(2, eq)] = tk.slice(eq + 1);
      else if (tokens[i + 1] !== undefined && !tokens[i + 1].startsWith('-') && !BOOL_HINT.test(tk)) { flags[tk.slice(2)] = tokens[i + 1]; i++; }
      else flags[tk.slice(2)] = true;
    } else if (/^-[a-zA-Z]$/.test(tk)) {
      if (tokens[i + 1] !== undefined && !tokens[i + 1].startsWith('-') && 'lcpn'.includes(tk[1])) { flags[tk.slice(1)] = tokens[i + 1]; i++; } else flags[tk.slice(1)] = true;
    } else pos.push(tk);
  }
  return { pos, flags };
}
const hashStrSh = (v) => { let h = 2166136261; for (const c of String(v)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return (h >>> 0).toString(16); };
const BOOL_HINT = /^--(no-|master$|tunnel-through-iap|daily-schedule|hourly-schedule|weekly-schedule|connection$|allow-unauthenticated|quiet|async|uniform-bucket-level-access|public-access-prevention|enable-|disable-|dataset|table|view|force|recursive|all|available|enabled|use_legacy_sql|preemptible|spot|private|async|default|autoscaling|exactly-once|message-ordering|versioning)/;

// Tabla de texto estilo gcloud
function table(rows, cols) {
  if (!rows.length) return 'Listed 0 items.';
  const w = cols.map((c) => Math.max(c.length, ...rows.map((r) => String(r[c] ?? '').length)));
  const line = (vals) => vals.map((v, i) => String(v ?? '').padEnd(w[i])).join('  ').trimEnd();
  return [line(cols), ...rows.map((r) => line(cols.map((c) => r[c])))].join('\n');
}
function yaml(obj, ind = '') {
  return Object.entries(obj).filter(([, v]) => !isEmpty(v)).map(([k, v]) => {
    if (Array.isArray(v)) return `${ind}${k}:\n${v.map((x) => `${ind}- ${x}`).join('\n')}`;
    if (v && typeof v === 'object') return `${ind}${k}:\n${yaml(v, ind + '  ')}`;
    return `${ind}${k}: ${String(v).includes('\n') ? `|\n${String(v).split('\n').map((l) => ind + '  ' + l).join('\n')}` : v}`;
  }).join('\n');
}

// ---------------------------------------------------------------- Clase Shell
export class Shell {
  constructor(el, ctx) {
    this.el = el; this.ctx = ctx; this.history = JSON.parse(localStorage.getItem('gcpsim_history') || '[]'); this.hi = this.history.length;
    this.config = { 'compute/zone': '', 'compute/region': '' };
    this.k8sCluster = null;
    el.innerHTML = `<div class="sh-bar"><div class="sh-tab"><span class="ms sm">terminal</span><span class="sh-title"></span></div><span class="grow"></span>
      <button class="icon-btn" data-sh="clear" title="Clear">${'<span class="ms sm">mop</span>'}</button>
      <button class="icon-btn" data-sh="close" title="Close">${'<span class="ms sm">close</span>'}</button></div>
      <div class="term" tabindex="0"><div class="out"></div><div class="inline-input"><span class="pr"></span><input type="text" spellcheck="false" autocomplete="off"></div></div>`;
    this.out = el.querySelector('.out'); this.term = el.querySelector('.term'); this.input = el.querySelector('input'); this.pr = el.querySelector('.pr');
    el.querySelector('[data-sh="close"]').addEventListener('click', () => ctx.onClose());
    el.querySelector('[data-sh="clear"]').addEventListener('click', () => { this.out.innerHTML = ''; this.focus(); });
    this.term.addEventListener('click', () => { if (!window.getSelection().toString()) this.focus(); });
    this.input.addEventListener('keydown', (e) => this.onKey(e));
    this.refreshPrompt();
    this.welcome();
  }
  get es() { return this.ctx.lang() === 'es'; }
  get project() { return this.ctx.getProject(); }
  get user() { return (this.ctx.getUser() || 'student@example.com').split('@')[0].replace(/[^a-z0-9_]/gi, '_'); }
  focus() { setTimeout(() => this.input.focus(), 0); }
  refreshPrompt() {
    this.pr.innerHTML = `<span class="prompt-u">${esc(this.user)}@cloudshell</span>:<span class="prompt-u" style="color:#8ab4f8">~</span> <span class="prompt-p">(${esc(this.project || '')})</span>$&nbsp;`;
    this.el.querySelector('.sh-title').textContent = `(${this.project || ''})`;
  }
  welcome() {
    this.print(this.es
      ? `Te damos la bienvenida a Cloud Shell (SIMULADO). Escribe "help" para comenzar.\nTu proyecto de Cloud Platform en esta sesión está configurado en <span class="prompt-p">${esc(this.project || '')}</span>.\nUsa "gcloud config set project [PROJECT_ID]" para cambiar a un proyecto diferente.`
      : `Welcome to Cloud Shell (SIMULATED)! Type "help" to get started.\nYour Cloud Platform project in this session is set to <span class="prompt-p">${esc(this.project || '')}</span>.\nUse "gcloud config set project [PROJECT_ID]" to change to a different project.`, '', true);
  }
  print(text, cls = '', html = false) {
    const d = document.createElement('div');
    if (cls) d.className = cls;
    if (html) d.innerHTML = text; else d.textContent = text;
    this.out.appendChild(d);
    this.term.scrollTop = this.term.scrollHeight;
  }
  err(text) { this.print(text, 'err'); }
  typeCommand(cmd) { this.input.value = cmd; this.focus(); }
  onKey(e) {
    if (e.key === 'Enter') {
      const line = this.input.value;
      this.input.value = '';
      this.print(`${this.pr.innerHTML}${esc(line)}`, '', true);
      if (line.trim()) { this.history.push(line); this.history = this.history.slice(-200); localStorage.setItem('gcpsim_history', JSON.stringify(this.history)); }
      this.hi = this.history.length;
      this.input.disabled = true;
      this.exec(line).catch((er) => this.err(`ERROR: ${er.message}`)).finally(() => { this.input.disabled = false; this.focus(); this.term.scrollTop = this.term.scrollHeight; });
    } else if (e.key === 'ArrowUp') { e.preventDefault(); if (this.hi > 0) { this.hi--; this.input.value = this.history[this.hi]; } }
    else if (e.key === 'ArrowDown') { e.preventDefault(); if (this.hi < this.history.length) { this.hi++; this.input.value = this.history[this.hi] || ''; } }
    else if (e.key === 'l' && e.ctrlKey) { e.preventDefault(); this.out.innerHTML = ''; }
    else if (e.key === 'Tab') { e.preventDefault(); this.complete(); }
  }
  complete() {
    const v = this.input.value;
    const words = ['gcloud', 'gsutil', 'bq', 'kubectl', 'help', 'clear', 'history', 'projects', 'config', 'services', 'compute', 'instances', 'container', 'clusters', 'storage', 'buckets', 'sql', 'run', 'deploy', 'functions', 'pubsub', 'topics', 'subscriptions', 'iam', 'service-accounts', 'secrets', 'list', 'create', 'delete', 'describe', 'update', 'networks', 'firewall-rules', 'subnets', '--zone=', '--region=', '--project=', '--format=json', '--machine-type=', '--image='];
    const parts = v.split(' '); const last = parts.pop();
    const m = words.filter((w) => w.startsWith(last));
    if (m.length === 1) this.input.value = [...parts, m[0]].join(' ') + (m[0].endsWith('=') ? '' : ' ');
    else if (m.length > 1) this.print(m.join('  '), 'dim');
  }

  // ------------------------------------------------------------ Ejecución
  async exec(line) {
    const cmds = line.split(/\s*&&\s*/);
    for (const c of cmds) { const ok = await this.run1(c.trim()); if (ok === false) break; }
  }
  async run1(line) {
    if (!line || line.startsWith('#')) return true;
    const tokens = tokenize(line);
    const [cmd, ...rest] = tokens;
    try {
      switch (cmd) {
        case 'gcloud': return await this.gcloud(rest);
        case 'gsutil': return await this.gsutil(rest);
        case 'bq': return await this.bq(rest);
        case 'kubectl': return await this.kubectl(rest);
        case 'help': return this.help();
        case 'clear': this.out.innerHTML = ''; return true;
        case 'history': this.print(this.history.map((h, i) => `${String(i + 1).padStart(5)}  ${h}`).join('\n')); return true;
        case 'whoami': this.print(this.user); return true;
        case 'pwd': this.print(`/home/${this.user}`); return true;
        case 'ls': this.print('README-cloudshell.txt'); return true;
        case 'cat': this.print(rest[0] === 'README-cloudshell.txt' ? (this.es ? 'Simulador de Cloud Shell. Nada de lo que hagas aquí crea recursos reales.' : 'Cloud Shell simulator. Nothing you do here creates real resources.') : `cat: ${rest[0] || ''}: No such file or directory`); return true;
        case 'echo': this.print(rest.join(' ').replace(/\$GOOGLE_CLOUD_PROJECT|\$DEVSHELL_PROJECT_ID/g, this.project || '')); return true;
        case 'date': this.print(new Date().toString()); return true;
        case 'cd': case 'mkdir': case 'touch': case 'nano': case 'vim': case 'export': return true;
        case 'exit': this.ctx.onClose(); return true;
        default: this.err(`-bash: ${cmd}: command not found`); return false;
      }
    } catch (e) {
      this.err(e.gcloudPrefix ? `${e.gcloudPrefix} ${e.message}` : `ERROR: ${e.message}`);
      return false;
    }
  }
  help() {
    this.print(this.es ? `Comandos disponibles en el simulador:
  gcloud config set project ID | gcloud config list | gcloud auth list
  gcloud projects list|create|delete|describe ID
  gcloud services list [--available] | enable API | disable API
  gcloud <grupo> list|create|describe|update|delete NOMBRE [--flags]
     ej. gcloud compute instances create vm-1 --zone=us-central1-a --machine-type=e2-micro
         gcloud compute instances stop vm-1        (también start, reset, suspend)
         gcloud sql instances create db-1 --database-version=POSTGRES_16 --region=us-central1 --root-password=secret
         gcloud run deploy web --image=nginx --region=us-central1 --allow-unauthenticated
         gcloud pubsub topics create pedidos && gcloud pubsub subscriptions create sub-1 --topic=pedidos
         gcloud iam service-accounts create mi-sa --display-name="Mi SA"
         gcloud projects add-iam-policy-binding PROYECTO --member=user:ana@example.com --role=roles/viewer
  Novedades:
         gcloud container node-pools create pool-2 --cluster=gke-1 --num-nodes=2 --spot
         gcloud container clusters upgrade gke-1 --master   |  --node-pool=default-pool
         gcloud container backup-restore backup-plans create bp-1 --cluster=gke-1 --location=europe-west1
         gcloud compute routers create cr-1 --network=default --region=europe-west1 --asn=64514
         gcloud compute vpn-tunnels create t-0 --vpn-gateway=ha-1 --peer-external-gateway=cpd --router=cr-1
         gcloud compute routers add-bgp-peer cr-1 --peer-name=bgp-0 --interface=if-0 --peer-ip-address=169.254.0.2 --peer-asn=65010
         gcloud compute routers get-status cr-1
         gcloud compute interconnects attachments partner create vlan-1 --router=cr-1 --region=europe-west1
         gcloud network-management connectivity-tests create t1 --source-instance=vm-1 --destination-ip=8.8.8.8 --destination-port=443
         gcloud compute ssh vm-1 --tunnel-through-iap    |  gcloud compute start-iap-tunnel vm-1 22
         gcloud compute resource-policies create snapshot-schedule diario --region=europe-west1 --daily-schedule --start-time=02:00
         gcloud kms keys create k1 --keyring=kr --purpose=encryption  |  gcloud kms encrypt --key=k1 --keyring=kr ...
         gcloud iam workload-identity-pools providers create-oidc github --workload-identity-pool=pool --issuer-uri=https://token.actions.githubusercontent.com
         gcloud iam service-accounts add-iam-policy-binding sa@P.iam.gserviceaccount.com --member=principalSet://... --role=roles/iam.workloadIdentityUser
         gcloud iap web enable --resource-type=backend-services --service=bs-1
         gcloud infra-manager deployments apply dep-1 --location=europe-west1 --git-source-repo=https://github.com/org/infra
         gcloud deploy releases create rel-1 --delivery-pipeline=app --region=europe-west1 --images=app=IMAGE
         gcloud deploy releases promote --release=rel-1 --delivery-pipeline=app
         gcloud managed-kafka clusters create k1 --location=europe-west1 --cpu=3 --memory=12
         gcloud dataproc batches submit pyspark gs://b/job.py --batch=b1 --region=europe-west1
         bq mk --connection --connection_type=CLOUD_RESOURCE --location=US conn1   |   bq load --source_format=PARQUET ds.t gs://b/*.parquet
  gcloud <grupo> --help         Lista los comandos de un grupo
  gcloud topics                 Lista todos los grupos soportados
  gsutil mb|ls|rb|cp|rm   bq ls|mk|rm|show|query   kubectl get|create|delete|scale
  clear, history, whoami, echo, date, exit` : `Available commands in the simulator:
  gcloud config set project ID | gcloud config list | gcloud auth list
  gcloud projects list|create|delete|describe ID
  gcloud services list [--available] | enable API | disable API
  gcloud <group> list|create|describe|update|delete NAME [--flags]
     e.g. gcloud compute instances create vm-1 --zone=us-central1-a --machine-type=e2-micro
          gcloud compute instances stop vm-1        (also start, reset, suspend)
          gcloud sql instances create db-1 --database-version=POSTGRES_16 --region=us-central1 --root-password=secret
          gcloud run deploy web --image=nginx --region=us-central1 --allow-unauthenticated
          gcloud pubsub topics create orders && gcloud pubsub subscriptions create sub-1 --topic=orders
          gcloud iam service-accounts create my-sa --display-name="My SA"
          gcloud projects add-iam-policy-binding PROJECT --member=user:ana@example.com --role=roles/viewer --condition='expression=request.time < timestamp("2027-01-01T00:00:00Z"),title=temporary'
  New:
          gcloud container node-pools create pool-2 --cluster=gke-1 --num-nodes=2 --spot
          gcloud container clusters upgrade gke-1 --master   |  --node-pool=default-pool
          gcloud container backup-restore backup-plans create bp-1 --cluster=gke-1 --location=europe-west1
          gcloud compute routers create cr-1 --network=default --region=europe-west1 --asn=64514
          gcloud compute routers add-bgp-peer cr-1 --peer-name=bgp-0 --interface=if-0 --peer-ip-address=169.254.0.2 --peer-asn=65010
          gcloud compute interconnects attachments partner create vlan-1 --router=cr-1 --region=europe-west1
          gcloud network-management connectivity-tests create t1 --source-instance=vm-1 --destination-ip=8.8.8.8 --destination-port=443
          gcloud compute ssh vm-1 --tunnel-through-iap    |  gcloud compute start-iap-tunnel vm-1 22
          gcloud compute resource-policies create snapshot-schedule daily --region=europe-west1 --daily-schedule --start-time=02:00
          gcloud kms encrypt --key=k1 --keyring=kr --location=global --plaintext-file=a.txt --ciphertext-file=a.enc
          gcloud iam workload-identity-pools providers create-oidc github --workload-identity-pool=pool --issuer-uri=...
          gcloud iap web enable --resource-type=backend-services --service=bs-1
          gcloud infra-manager deployments apply dep-1 --location=europe-west1 --git-source-repo=https://github.com/org/infra
          gcloud deploy releases promote --release=rel-1 --delivery-pipeline=app
          gcloud managed-kafka clusters create k1 --location=europe-west1 --cpu=3 --memory=12
          gcloud dataproc batches submit pyspark gs://b/job.py --batch=b1 --region=europe-west1
          bq mk --connection --connection_type=CLOUD_RESOURCE --location=US conn1   |   bq load --source_format=PARQUET ds.t gs://b/*.parquet
  gcloud <group> --help         Lists the commands of a group
  gcloud topics                 Lists all supported groups
  gsutil mb|ls|rb|cp|rm   bq ls|mk|rm|show|query   kubectl get|create|delete|scale
  clear, history, whoami, echo, date, exit`);
    return true;
  }

  // ------------------------------------------------------------ Acceso a datos
  P(pid) { return `/projects/${encodeURIComponent(pid || this.project)}`; }
  async list(typeKey, pid) { return this.ctx.api.get(`${this.P(pid)}/resources?type=${typeKey}`); }
  async find(typeKey, name, pid, filter = {}) {
    const rows = await this.list(typeKey, pid);
    return rows.find((r) => r.name === name && Object.entries(filter).every(([k, v]) => r.data[k] === v));
  }
  changed() { this.ctx.onChange(); }
  fail(prefix, msg) { const e = new Error(msg); e.gcloudPrefix = `ERROR: (${prefix})`; throw e; }

  // ------------------------------------------------------------ gcloud
  async gcloud(args) {
    const { pos, flags } = parseArgs(args);
    const pid = flags.project || this.project;
    const fmt = flags.format || '';
    if (!pos.length || flags.help === true && !pos.length) return this.help();
    const [g, ...r] = pos;
    if (g === 'version') { this.print('Google Cloud SDK 520.0.0 (simulator)\nalpha 2026.01.01\nbeta 2026.01.01\nbq 2.1.15\ncore 2026.01.01\ngsutil 5.34\nkubectl 1.33.2'); return true; }
    if (g === 'topics') { this.print(this.groups().join('\n')); return true; }
    if (g === 'info') { this.print(`Account: [${this.ctx.getUser()}]\nProject: [${this.project}]\n\nCurrent Properties:\n  [core]\n    account: [${this.ctx.getUser()}]\n    project: [${this.project}]`); return true; }
    if (g === 'auth') {
      if (r[0] === 'list') { this.print(`Credentialed Accounts\nACTIVE  ACCOUNT\n*       ${this.ctx.getUser()}\n\nTo set the active account, run:\n    $ gcloud config set account \`ACCOUNT\``); return true; }
      if (r[0] === 'login') { this.print(this.es ? 'Ya estás autenticado (simulado).' : 'You are already authenticated (simulated).', 'ok'); return true; }
      if (r[0] === 'print-access-token') { this.print('ya29.' + Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2) + '_SIMULATED'); return true; }
    }
    if (g === 'config') return this.gConfig(r, flags);
    if (g === 'projects') return this.gProjects(r, flags, fmt);
    if (g === 'services' && !['api-keys'].includes(r[0])) return this.gServices(r, flags, pid, fmt);
    // alias
    let p2 = [...pos];
    if (g === 'run' && r[0] === 'deploy') p2 = ['run', 'services', 'deploy', ...r.slice(1)];
    if (g === 'app' && r[0] === 'deploy') p2 = ['app', 'services', 'deploy', flags.service || 'default'];
    if (g === 'storage' && ['ls', 'cp', 'rm'].includes(r[0])) return this.gsutil([r[0], ...r.slice(1), ...(flags.recursive ? ['-r'] : [])]);
    if (g === 'container' && r[0] === 'clusters' && r[1] === 'create-auto') { p2 = ['container', 'clusters', 'create', ...r.slice(2)]; flags.mode = 'Autopilot'; }
    if (g === 'container' && r[0] === 'clusters' && r[1] === 'get-credentials') {
      const c = await this.find('gke.clusters', r[2], pid);
      if (!c) this.fail('gcloud.container.clusters.get-credentials', `ResponseError: code=404, message=Not found: projects/${pid}/locations/-/clusters/${r[2]}.`);
      this.k8sCluster = c.name;
      this.print(`Fetching cluster endpoint and auth data.\nkubeconfig entry generated for ${c.name}.`);
      return true;
    }
    const ext = await this.gExtra(g, r, flags, pid, fmt);
    if (Array.isArray(ext)) p2 = ext; else if (ext !== undefined) return ext;
    return this.gGeneric(p2, flags, pid, fmt);
  }
  groups() { return [...new Set(Object.values(TYPES).filter((t) => t.cli).map((t) => `gcloud ${t.cli}`))].sort(); }

  async gConfig(r, flags) {
    if (r[0] === 'set' && r[1] === 'project') {
      const id = r[2];
      await this.ctx.reloadProjects();
      if (!this.ctx.getProjects().some((p) => p.id === id)) {
        this.print(`WARNING: You do not appear to have access to project [${id}] or it does not exist.`, 'warn');
        return false;
      }
      await this.ctx.setProject(id);
      this.refreshPrompt();
      this.print('Updated property [core/project].');
      return true;
    }
    if (r[0] === 'set') { this.config[r[1]] = r[2]; this.print(`Updated property [${r[1]}].`); return true; }
    if (r[0] === 'unset') { delete this.config[r[1]]; this.print(`Unset property [${r[1]}].`); return true; }
    if (r[0] === 'get-value' || r[0] === 'get') { this.print(r[1] === 'project' ? this.project : r[1] === 'account' ? this.ctx.getUser() : this.config[r[1]] || '(unset)'); return true; }
    if (r[0] === 'list') {
      this.print(`[accessibility]\nscreen_reader = False\n[compute]\n${this.config['compute/region'] ? `region = ${this.config['compute/region']}\n` : ''}${this.config['compute/zone'] ? `zone = ${this.config['compute/zone']}\n` : ''}[core]\naccount = ${this.ctx.getUser()}\ndisable_usage_reporting = True\nproject = ${this.project}\n\nYour active configuration is: [cloudshell-${Math.floor(Math.random() * 9000 + 1000)}]`);
      return true;
    }
    this.fail('gcloud.config', `Invalid choice: '${r[0] || ''}'.`);
  }

  async gProjects(r, flags, fmt) {
    const [verb, id] = r;
    const prefix = `gcloud.projects.${verb}`;
    const api = this.ctx.api;
    if (verb === 'list') {
      const rows = await api.get('/projects');
      if (fmt.startsWith('json')) this.print(JSON.stringify(rows.map((p) => ({ projectId: p.id, name: p.name, projectNumber: p.number, lifecycleState: 'ACTIVE', createTime: p.created_at, labels: p.labels })), null, 2));
      else if (fmt.startsWith('value')) this.print(rows.map((p) => p.id).join('\n'));
      else this.print(table(rows.map((p) => ({ PROJECT_ID: p.id, NAME: p.name, PROJECT_NUMBER: p.number })), ['PROJECT_ID', 'NAME', 'PROJECT_NUMBER']));
      return true;
    }
    if (verb === 'create') {
      try { await api.post('/projects', { id, name: flags.name || id, labels: flags.labels ? Object.fromEntries(String(flags.labels).split(',').map((x) => x.split('='))) : {} }); } catch (e) { this.fail(prefix, e.message); }
      this.print(`Create in progress for [https://cloudresourcemanager.googleapis.com/v1/projects/${id}].\nWaiting for [operations/cp.${Math.floor(Math.random() * 1e15)}] to finish...done.\nEnabling service [cloudapis.googleapis.com] on project [${id}]...\nOperation "operations/acat.p2-${Math.floor(Math.random() * 1e12)}" finished successfully.`);
      await this.ctx.reloadProjects(); this.changed(); return true;
    }
    if (verb === 'delete') {
      try { await api.del(`/projects/${encodeURIComponent(id)}`); } catch (e) { this.fail(prefix, e.message); }
      this.print(`Deleted [https://cloudresourcemanager.googleapis.com/v1/projects/${id}].\n\nYou can undo this operation for a limited period by running the command below.\n    $ gcloud projects undelete ${id}\n(${this.es ? 'En el simulador la eliminación es permanente.' : 'In the simulator deletion is permanent.'})`);
      await this.ctx.reloadProjects();
      if (id === this.project) { const other = this.ctx.getProjects()[0]; if (other) await this.ctx.setProject(other.id); }
      this.refreshPrompt(); this.changed(); return true;
    }
    if (verb === 'describe') {
      let p; try { p = await api.get(`/projects/${encodeURIComponent(id)}`); } catch (e) { this.fail(prefix, e.message); }
      const o = { createTime: p.created_at, labels: p.labels, lifecycleState: 'ACTIVE', name: p.name, parent: { id: '0', type: 'organization' }, projectId: p.id, projectNumber: `'${p.number}'` };
      this.print(fmt.startsWith('json') ? JSON.stringify(o, null, 2) : yaml(o));
      return true;
    }
    if (verb === 'update') {
      try { await api.put(`/projects/${encodeURIComponent(id)}`, { name: flags.name }); } catch (e) { this.fail(prefix, e.message); }
      this.print(`Updated [https://cloudresourcemanager.googleapis.com/v1/projects/${id}].`); await this.ctx.reloadProjects(); this.changed(); return true;
    }
    if (verb === 'add-iam-policy-binding' || verb === 'remove-iam-policy-binding') {
      const member = flags.member, role = flags.role;
      if (!member || !role) this.fail(prefix, 'argument --member --role: Must be specified.');
      const [ptype, email] = member.includes(':') ? member.split(/:(.+)/) : [member, member];
      const existing = await this.find('iam.policy', email, id);
      const cnd = typeof flags.condition === 'string' && flags.condition !== 'None' ? flags.condition : '';
      const cond = cnd ? { condition: (/expression=(.*?)(,title=|,description=|$)/.exec(cnd) || [])[1] || cnd, condition_title: (/title=([^,]+)/.exec(cnd) || [])[1] || '' } : {};
      if (verb === 'add-iam-policy-binding') {
        try {
          if (existing) await api.put(`${this.P(id)}/resources/${existing.id}`, { data: { roles: [...new Set([...(existing.data.roles || []), role])], ...cond } });
          else await api.post(`${this.P(id)}/resources`, { type: 'iam.policy', name: email, data: { principal_type: ptype, roles: [role], ...cond } });
        } catch (e) { this.fail(prefix, e.message); }
        this.print(`Updated IAM policy for project [${id}].`);
      } else {
        if (!existing || !(existing.data.roles || []).includes(role)) this.fail(prefix, `Policy binding with the specified principal, role, and condition not found!`);
        const roles = existing.data.roles.filter((x) => x !== role);
        if (roles.length) await api.put(`${this.P(id)}/resources/${existing.id}`, { data: { roles } }); else await api.del(`${this.P(id)}/resources/${existing.id}`);
        this.print(`Updated IAM policy for project [${id}].`);
      }
      return this.printPolicy(id).then(() => { this.changed(); return true; });
    }
    if (verb === 'get-iam-policy') return this.printPolicy(id).then(() => true);
    this.fail('gcloud.projects', `Invalid choice: '${verb || ''}'. Valid choices: create, delete, describe, list, update, add-iam-policy-binding, remove-iam-policy-binding, get-iam-policy`);
  }
  async printPolicy(pid) {
    const rows = await this.list('iam.policy', pid);
    const byRole = {};
    const condOf = {};
    for (const r of rows) for (const role of r.data.roles || []) {
      const key = r.data.condition ? `${role}\u0000${r.data.condition}\u0000${r.data.condition_title || ''}` : role;
      (byRole[key] = byRole[key] || []).push(r.data.principal_type === 'allUsers' ? 'allUsers' : `${r.data.principal_type}:${r.name}`);
      if (r.data.condition) condOf[key] = r.data;
    }
    const anyCond = Object.keys(condOf).length > 0;
    this.print(`bindings:\n${Object.entries(byRole).map(([key, ms]) => `- ${condOf[key] ? `condition:\n    expression: ${condOf[key].condition}\n    title: ${condOf[key].condition_title || 'condition'}\n  ` : ''}members:\n${ms.map((m) => `  - ${m}`).join('\n')}\n  role: ${key.split('\u0000')[0]}`).join('\n')}\netag: BwY${Math.random().toString(36).slice(2, 8)}=\nversion: ${anyCond ? 3 : 1}`);
  }

  async gServices(r, flags, pid, fmt) {
    const [verb, ...apis] = r;
    const enabled = await this.list('apis.enabled', pid);
    if (verb === 'list') {
      const rows = flags.available ? API_LIST : API_LIST.filter((a) => enabled.some((e) => e.name === a.api)).concat(enabled.filter((e) => !API_LIST.some((a) => a.api === e.name)).map((e) => ({ api: e.name, title: e.name })));
      this.print(fmt.startsWith('json') ? JSON.stringify(rows.map((a) => ({ name: `projects/${pid}/services/${a.api}`, config: { name: a.api, title: a.title }, state: enabled.some((e) => e.name === a.api) ? 'ENABLED' : 'DISABLED' })), null, 2) : table(rows.map((a) => ({ NAME: a.api, TITLE: a.title })), ['NAME', 'TITLE']));
      return true;
    }
    if (verb === 'enable') {
      if (!apis.length) this.fail('gcloud.services.enable', 'argument SERVICE: Must be specified.');
      for (const a of apis) {
        if (!enabled.some((e) => e.name === a)) {
          try { await this.ctx.api.post(`${this.P(pid)}/resources`, { type: 'apis.enabled', name: a, data: {} }); } catch (e) { this.fail('gcloud.services.enable', e.message); }
        }
      }
      this.print(`Operation "operations/acf.p2-${Math.floor(Math.random() * 1e12)}-${Math.random().toString(16).slice(2, 10)}" finished successfully.`);
      this.changed(); return true;
    }
    if (verb === 'disable') {
      for (const a of apis) {
        const e = enabled.find((x) => x.name === a);
        if (!e) this.fail('gcloud.services.disable', `Service ${a} is not enabled for consumer project ${pid}`);
        await this.ctx.api.del(`${this.P(pid)}/resources/${e.id}`);
      }
      this.print(`Operation "operations/acf.p2-${Math.floor(Math.random() * 1e12)}" finished successfully.`);
      this.changed(); return true;
    }
    this.fail('gcloud.services', `Invalid choice: '${verb || ''}'. Valid choices: list, enable, disable`);
  }

  // ------------------------------------------------------------ comandos compuestos (red híbrida, GKE, IAP, KMS, CI/CD...)
  // Devuelve undefined si no aplica, un array con la nueva posición si es un alias, o true/false si lo ha resuelto.
  async gExtra(g, r, flags, pid, fmt) {
    const api = this.ctx.api;
    const es = this.es;
    const post = async (pre, type, name, data) => { try { return await api.post(`${this.P(pid)}/resources`, { type, name, data }); } catch (e) { this.fail(pre, e.message); } };
    const put = async (pre, res, data) => { try { return await api.put(`${this.P(pid)}/resources/${res.id}`, { data }); } catch (e) { this.fail(pre, e.message); } };
    const act = async (pre, res, id) => { try { return await api.post(`${this.P(pid)}/resources/${res.id}/actions/${id}`); } catch (e) { this.fail(pre, e.message); } };
    const must = async (pre, type, name, filter) => { const x = name ? await this.find(type, String(name).split('/').pop(), pid, filter) : null; if (!x) this.fail(pre, `NOT_FOUND: ${type.split('.')[1].replace(/s$/, '')} [${name || ''}] ${es ? 'no existe en el proyecto' : 'was not found in project'} ${pid}`); return x; };
    const done = () => { this.changed(); return true; };
    const k = `${g} ${r[0] || ''} ${r[1] || ''}`.trim();

    // ---------- Ajustes de marcas habituales
    if (k === 'container clusters create' && !flags.mode) flags.mode = 'Standard'; // "create-auto" es el que crea Autopilot
    if (k === 'compute firewall-rules create' && flags.rules && !flags.allow) { flags.allow = flags.rules; delete flags.rules; }
    if (k === 'compute instances create' && flags['no-address']) { flags['external-ip'] = 'None'; delete flags['no-address']; }
    if (k === 'kms keys create' && typeof flags.purpose === 'string') flags.purpose = { encryption: 'ENCRYPT_DECRYPT', 'asymmetric-signing': 'ASYMMETRIC_SIGN', 'asymmetric-encryption': 'ASYMMETRIC_DECRYPT', mac: 'MAC' }[flags.purpose] || flags.purpose;
    if (k === 'kms keys create' && typeof flags['rotation-period'] === 'string') { const dd = Math.round(parseInt(flags['rotation-period'], 10) / (/s$/.test(flags['rotation-period']) ? 86400 : 1)); flags['rotation-period'] = `${dd} days`; }
    if (g === 'compute' && r[0] === 'health-checks' && r[1] === 'create' && /^(http|https|http2|tcp|ssl|grpc)$/.test(r[2] || '')) { flags.protocol = r[2].toUpperCase(); return ['compute', 'health-checks', 'create', ...r.slice(3)]; }

    // ---------- GKE
    if (k === 'container clusters upgrade') {
      const pre = 'gcloud.container.clusters.upgrade';
      const c = await must(pre, 'gke.clusters', r[2]);
      if (flags['node-pool']) {
        const np = await must(pre, 'gke.nodepools', flags['node-pool'], { cluster: c.name });
        await act(pre, np, 'upgrade');
        this.print(`Upgrading ${c.name} node pool ${np.name} (surge upgrade, ${np.data.max_surge ?? 1} extra node at a time)...done.\nUpdated [https://container.googleapis.com/v1/projects/${pid}/locations/${c.data.location}/clusters/${c.name}/nodePools/${np.name}].`);
        return done();
      }
      if (flags.master || flags['cluster-version']) {
        if (typeof flags['cluster-version'] === 'string') await put(pre, c, { version: flags['cluster-version'] }); else await act(pre, c, 'upgrade');
        const n = await this.find('gke.clusters', c.name, pid);
        this.print(`Master of cluster [${c.name}] will be upgraded from version [${c.data.version}] to version [${n?.data.version}].\nUpgrading ${c.name}...done.`);
        return done();
      }
      await act(pre, c, 'upgrade-nodes');
      this.print(`All nodes in node pools of cluster [${c.name}] will be upgraded to the master version.\nUpgrading ${c.name}...done.`);
      return done();
    }
    if (k === 'container binauthz policy') {
      const verb = r[2];
      const pol = (await this.list('binauthz.policy', pid))[0];
      if (verb === 'export') {
        const d = pol?.data || { default_rule: 'Allow all images', enforcement_mode: 'ENFORCED_BLOCK_AND_AUDIT_LOG', allowlist_patterns: [], required_attestors: [] };
        const mode = { 'Require attestations': 'REQUIRE_ATTESTATION', 'Allow all images': 'ALWAYS_ALLOW', 'Disallow all images': 'ALWAYS_DENY' }[d.default_rule] || 'ALWAYS_ALLOW';
        this.print(`admissionWhitelistPatterns:\n${(d.allowlist_patterns || []).map((x) => `- namePattern: ${x}`).join('\n') || '[]'}\ndefaultAdmissionRule:\n  enforcementMode: ${d.enforcement_mode}\n  evaluationMode: ${mode}\n${mode === 'REQUIRE_ATTESTATION' ? `  requireAttestationsBy:\n${(d.required_attestors || []).map((a) => `  - projects/${pid}/attestors/${a}`).join('\n')}\n` : ''}globalPolicyEvaluationMode: ${d.global_policy_evaluation === false ? 'DISABLE' : 'ENABLE'}\nname: projects/${pid}/policy`);
        return true;
      }
      if (verb === 'import') {
        const data = { default_rule: 'Require attestations', enforcement_mode: 'ENFORCED_BLOCK_AND_AUDIT_LOG' };
        if (pol) await put('gcloud.container.binauthz.policy.import', pol, data); else await post('gcloud.container.binauthz.policy.import', 'binauthz.policy', 'default', data);
        this.print(`${es ? 'Política importada (el simulador aplica: requerir atestaciones, ENFORCED).' : 'Policy imported (the simulator applies: require attestations, ENFORCED).'}\nname: projects/${pid}/policy`);
        return done();
      }
    }

    // ---------- Red híbrida
    if (k === 'compute interconnects attachments' && ['dedicated', 'partner'].includes(r[2])) {
      flags['attachment-type'] = r[2].toUpperCase();
      return ['compute', 'interconnects', 'attachments', ...r.slice(3)];
    }
    if (g === 'compute' && r[0] === 'routers' && ['add-bgp-peer', 'remove-bgp-peer', 'update-bgp-peer', 'get-status', 'add-interface', 'remove-interface'].includes(r[1])) {
      const pre = `gcloud.compute.routers.${r[1]}`;
      const rt = await must(pre, 'hybrid.routers', r[2]);
      if (r[1] === 'add-bgp-peer') {
        if (!flags['peer-name'] || !flags['peer-asn']) this.fail(pre, 'argument --peer-name --peer-asn: Must be specified.');
        const iface = String(flags.interface || '');
        const linked = (rt.data.interfaces || []).map((x) => String(x)).find((x) => x.startsWith(`${iface}=`))?.split('=')[1]?.split(' ')[0] || '';
        await post(pre, 'hybrid.bgppeers', flags['peer-name'], { router: rt.name, interface: iface, linked_to: linked, peer_ip: flags['peer-ip-address'] || '169.254.0.2', ip_address: flags['ip-address'] || '', peer_asn: Number(flags['peer-asn']), advertised_route_priority: flags['advertised-route-priority'] ? Number(flags['advertised-route-priority']) : undefined, bfd: !!flags['bfd-session-initialization-mode'], md5: !!flags['md5-authentication-key'] });
        this.print(`Creating peer [${flags['peer-name']}] in router [${rt.name}]...done.`);
        return done();
      }
      if (r[1] === 'remove-bgp-peer' || r[1] === 'update-bgp-peer') {
        const peer = await must(pre, 'hybrid.bgppeers', flags['peer-name'], { router: rt.name });
        if (r[1] === 'remove-bgp-peer') { try { await api.del(`${this.P(pid)}/resources/${peer.id}`); } catch (e) { this.fail(pre, e.message); } }
        else await put(pre, peer, { ...(flags['peer-asn'] ? { peer_asn: Number(flags['peer-asn']) } : {}), ...(flags['advertised-route-priority'] ? { advertised_route_priority: Number(flags['advertised-route-priority']) } : {}), ...(flags['peer-ip-address'] ? { peer_ip: flags['peer-ip-address'] } : {}) });
        this.print(`Updating router [${rt.name}]...done.`);
        return done();
      }
      if (r[1] === 'add-interface' || r[1] === 'remove-interface') {
        const nm = flags['interface-name'];
        if (!nm) this.fail(pre, 'argument --interface-name: Must be specified.');
        const cur = (rt.data.interfaces || []).filter((x) => !String(x).startsWith(`${nm}=`));
        const target = flags['vpn-tunnel'] || flags['interconnect-attachment'] || '';
        const ip = flags['ip-address'] ? `${flags['ip-address']}/${flags['mask-length'] || 30}` : '';
        await put(pre, rt, { interfaces: r[1] === 'add-interface' ? [...cur, `${nm}=${String(target).split('/').pop()} ${ip}`.trim()] : cur });
        this.print(`Updating router [${rt.name}]...done.`);
        return done();
      }
      // get-status
      const peers = (await this.list('hybrid.bgppeers', pid)).filter((x) => x.data.router === rt.name);
      const subnets = (await this.list('vpc.subnets', pid)).filter((x) => x.data.network === rt.data.network);
      const learned = peers.filter((x) => x.status === 'ESTABLISHED').flatMap((x, i) => Array.from({ length: Math.min(3, Number(x.data.learned_routes) || 1) }, (_, j) => `  - destRange: 192.168.${i * 16 + j}.0/24\n    nextHopIp: ${x.data.peer_ip}\n    priority: ${x.data.advertised_route_priority ?? 100}\n    routeType: BGP`));
      this.print(`kind: compute#routerStatusResponse\nresult:\n  bestRoutes:\n${learned.join('\n') || '  []'}\n  bgpPeerStatus:\n${peers.map((x) => `  - name: ${x.name}\n    ipAddress: ${x.data.ip_address || ''}\n    peerIpAddress: ${x.data.peer_ip}\n    linkedVpnTunnel: ${x.data.linked_to || ''}\n    state: ${x.status === 'ESTABLISHED' ? 'Established' : 'Idle'}\n    status: ${x.status === 'ESTABLISHED' ? 'UP' : 'DOWN'}\n    numLearnedRoutes: ${x.status === 'ESTABLISHED' ? x.data.learned_routes : 0}\n    advertisedRoutes:\n${subnets.map((s) => `    - destRange: ${s.data.ip_range}`).join('\n') || '    []'}`).join('\n') || '  []'}\n  network: ${rt.data.network}`);
      return true;
    }
    if (g === 'compute' && r[0] === 'resource-policies' && r[1] === 'create' && ['snapshot-schedule', 'instance-schedule', 'group-placement'].includes(r[2])) {
      flags['policy-type'] = { 'snapshot-schedule': 'Snapshot schedule', 'instance-schedule': 'Instance schedule', 'group-placement': 'Group placement' }[r[2]];
      for (const fq of ['daily', 'hourly', 'weekly']) if (flags[`${fq}-schedule`]) { flags.frequency = fq; delete flags[`${fq}-schedule`]; }
      return ['compute', 'resource-policies', 'create', ...r.slice(3)];
    }
    if (g === 'compute' && r[0] === 'disks' && ['add-resource-policies', 'remove-resource-policies'].includes(r[1])) {
      const pre = `gcloud.compute.disks.${r[1]}`;
      const dk = await must(pre, 'compute.disks', r[2]);
      if (r[1] === 'add-resource-policies') await must(pre, 'compute.resourcepolicies', flags['resource-policies']);
      await put(pre, dk, { snapshot_schedule: r[1] === 'add-resource-policies' ? String(flags['resource-policies']).split('/').pop() : '' });
      this.print(`Updated [https://www.googleapis.com/compute/v1/projects/${pid}/zones/${dk.data.zone}/disks/${dk.name}].`);
      return done();
    }
    if (g === 'compute' && (r[0] === 'ssh' || r[0] === 'start-iap-tunnel')) {
      const pre = `gcloud.compute.${r[0]}`;
      const vmName = String(r[1] || '').replace(/^.*@/, '');
      const vm = await must(pre, 'compute.instances', vmName);
      if (vm.status !== 'RUNNING') this.fail(pre, `${es ? 'La instancia' : 'Instance'} [${vm.name}] ${es ? 'no está en ejecución' : 'is not running'} (${vm.status}).`);
      const port = Number(r[0] === 'ssh' ? 22 : r[2]) || 22;
      const iap = r[0] === 'start-iap-tunnel' || flags['tunnel-through-iap'] || !vm.data.external_ip_address;
      const fw = (await this.list('vpc.firewall', pid)).filter((f) => !f.data.disabled && f.data.network === vm.data.network && f.data.direction === 'INGRESS' && f.data.action === 'allow'
        && (f.data.targets !== 'Specified target tags' || !(f.data.target_tags || []).length || (vm.data.tags || []).some((t) => f.data.target_tags.includes(t)))
        && (f.data.protocols_ports || []).some((pp) => { const [pr, ps] = String(pp).toLowerCase().split(':'); if (pr === 'all') return true; if (pr !== 'tcp') return false; if (!ps) return true; return ps.split(',').some((x) => { const [a, b] = x.split('-').map(Number); return port >= a && port <= (b ?? a); }); })
        && (f.data.source_ranges || []).some((sr) => (iap ? inCidr('35.235.240.1', sr) : sr === '0.0.0.0/0' || inCidr('203.0.113.50', sr))));
      if (!fw.length) {
        this.err(iap
          ? `ERROR: (${pre}) Error while connecting [4003: 'failed to connect to backend']. ${es ? 'Ninguna regla de firewall permite tcp:' + port + ' desde el rango de IAP 35.235.240.0/20 en la red ' : 'No firewall rule allows tcp:' + port + ' from the IAP range 35.235.240.0/20 on network '}${vm.data.network}.\n  gcloud compute firewall-rules create allow-iap-${port} --network=${vm.data.network} --direction=INGRESS --action=allow --rules=tcp:${port} --source-ranges=35.235.240.0/20`
          : `ssh: connect to host ${vm.data.external_ip_address} port 22: Connection timed out`);
        return false;
      }
      if (iap) {
        const binds = (await this.list('iam.policy', pid)).filter((b) => (b.data.roles || []).some((x) => ['roles/owner', 'roles/iap.tunnelResourceAccessor'].includes(x)));
        if (!binds.length) this.print(es ? 'WARNING: ningún principal tiene roles/iap.tunnelResourceAccessor (el propietario sí puede).' : 'WARNING: no principal has roles/iap.tunnelResourceAccessor (owners can still connect).', 'warn');
      }
      if (r[0] === 'start-iap-tunnel') {
        const lp = String(flags['local-host-port'] || `localhost:${port === 22 ? 2222 : port}`);
        this.print(`Testing if tunnel connection works.\nListening on port [${lp.split(':').pop()}].\n${es ? '(Simulado) Túnel IAP abierto hacia' : '(Simulated) IAP tunnel open to'} ${vm.name}:${port} ${es ? 'mediante la regla' : 'via rule'} ${fw[0].name}.`, 'ok');
        return true;
      }
      this.print(`${iap && !vm.data.external_ip_address ? `External IP address was not found; defaulting to using IAP tunneling.\n` : ''}Updating project ssh metadata...done.\nWaiting for SSH key to propagate.\n${iap ? 'Connecting through IAP (35.235.240.0/20)' : `Connecting to ${vm.data.external_ip_address}`} ${es ? 'por la regla de firewall' : 'via firewall rule'} ${fw[0].name}\n\nLinux ${vm.name} 6.1.0-28-cloud-amd64 #1 SMP PREEMPT_DYNAMIC Debian x86_64\n${this.user}@${vm.name}:~$ ${es ? '(sesión SSH simulada cerrada)' : '(simulated SSH session closed)'}`);
      return true;
    }

    // ---------- IAM / identidad
    if (g === 'iam' && r[0] === 'service-accounts' && ['add-iam-policy-binding', 'remove-iam-policy-binding', 'get-iam-policy'].includes(r[1])) {
      const pre = `gcloud.iam.service-accounts.${r[1]}`;
      const sa = await must(pre, 'iam.serviceaccounts', String(r[2] || '').split('@')[0]);
      const binds = (await this.list('iam.sabindings', pid)).filter((x) => x.data.service_account === sa.name);
      if (r[1] === 'add-iam-policy-binding') {
        if (!flags.member || !flags.role) this.fail(pre, 'argument --member --role: Must be specified.');
        const ex = binds.find((x) => x.name === flags.member);
        if (ex) await put(pre, ex, { role: flags.role }); else await post(pre, 'iam.sabindings', flags.member, { service_account: sa.name, role: flags.role, condition: typeof flags.condition === 'string' ? flags.condition : '' });
      } else if (r[1] === 'remove-iam-policy-binding') {
        const ex = binds.find((x) => x.name === flags.member && (!flags.role || x.data.role === flags.role));
        if (!ex) this.fail(pre, 'Policy binding with the specified principal, role, and condition not found!');
        try { await api.del(`${this.P(pid)}/resources/${ex.id}`); } catch (e) { this.fail(pre, e.message); }
      }
      const now = (await this.list('iam.sabindings', pid)).filter((x) => x.data.service_account === sa.name);
      const byRole = {}; for (const b of now) (byRole[b.data.role] = byRole[b.data.role] || []).push(b.name);
      if (r[1] !== 'get-iam-policy') this.print(`Updated IAM policy for serviceAccount [${sa.name}@${pid}.iam.gserviceaccount.com].`);
      this.print(Object.keys(byRole).length ? `bindings:\n${Object.entries(byRole).map(([role, ms]) => `- members:\n${ms.map((m) => `  - ${m}`).join('\n')}\n  role: ${role}`).join('\n')}\netag: BwY${Math.random().toString(36).slice(2, 8)}=\nversion: 1` : 'etag: ACAB');
      if (r[1] !== 'get-iam-policy') this.changed();
      return true;
    }
    if (g === 'iam' && r[0] === 'workload-identity-pools' && r[1] === 'providers' && /^(create|update)-(oidc|aws|saml|x509)$/.test(r[2] || '')) {
      const [verb, type] = r[2].split('-');
      flags['provider-type'] = type;
      return ['iam', 'workload-identity-pools', 'providers', verb, ...r.slice(3)];
    }
    if (g === 'iap' && r[0] === 'web' && ['add-iam-policy-binding', 'remove-iam-policy-binding', 'get-iam-policy'].includes(r[1])) {
      const pre = `gcloud.iap.web.${r[1]}`;
      const res = await must(pre, 'iap.resources', flags.service || flags['resource-name'] || r[2]);
      if (r[1] === 'add-iam-policy-binding') {
        if (!flags.member || !flags.role) this.fail(pre, 'argument --member --role: Must be specified.');
        await post(pre, 'iap.bindings', flags.member, { resource: res.name, role: flags.role, condition: typeof flags.condition === 'string' ? flags.condition : '' });
        this.changed();
      } else if (r[1] === 'remove-iam-policy-binding') {
        const ex = await must(pre, 'iap.bindings', flags.member, { resource: res.name });
        try { await api.del(`${this.P(pid)}/resources/${ex.id}`); } catch (e) { this.fail(pre, e.message); }
        this.changed();
      }
      const rows = (await this.list('iap.bindings', pid)).filter((x) => x.data.resource === res.name);
      this.print(`bindings:\n${rows.map((b) => `- ${b.data.condition ? `condition:\n    expression: ${b.data.condition}\n  ` : ''}members:\n  - ${b.name}\n  role: ${b.data.role}`).join('\n') || '[]'}\netag: BwY${Math.random().toString(36).slice(2, 8)}=\nversion: ${rows.some((b) => b.data.condition) ? 3 : 1}`);
      return true;
    }
    if (g === 'kms' && ['encrypt', 'decrypt', 'asymmetric-sign'].includes(r[0])) {
      const pre = `gcloud.kms.${r[0]}`;
      const key = await must(pre, 'kms.keys', flags.key, flags.keyring ? { keyring: String(flags.keyring).split('/').pop() } : {});
      const vers = (await this.list('kms.versions', pid)).filter((x) => x.data.key === key.name);
      const v = flags.version ? vers.find((x) => x.name === String(flags.version)) : vers.find((x) => x.name === String(key.data.primary_version || '1')) || vers[0];
      if (!v) this.fail(pre, `FAILED_PRECONDITION: ${es ? 'la clave no tiene versión primaria' : 'the key has no primary version'}.`);
      if (v.status !== 'ENABLED') this.fail(pre, `FAILED_PRECONDITION: projects/${pid}/locations/${key.data.location}/keyRings/${key.data.keyring}/cryptoKeys/${key.name}/cryptoKeyVersions/${v.name} is not enabled, current state is: ${v.status}.`);
      if (r[0] !== 'asymmetric-sign' && key.data.purpose !== 'ENCRYPT_DECRYPT') this.fail(pre, `INVALID_ARGUMENT: ${es ? 'el propósito de la clave es' : 'key purpose is'} ${key.data.purpose}.`);
      const outF = flags['ciphertext-file'] || flags['plaintext-file'] || flags['signature-file'];
      this.print(`${es ? '(Simulado)' : '(Simulated)'} ${r[0]} ${es ? 'con' : 'with'} ${key.name}/cryptoKeyVersions/${v.name} (${key.data.protection_level})${outF ? ` -> ${r[0] === 'encrypt' ? flags['ciphertext-file'] : r[0] === 'decrypt' ? flags['plaintext-file'] : flags['signature-file']}` : ''}`, 'dim');
      return true;
    }

    // ---------- Datos / CI-CD
    if (g === 'dataproc' && r[0] === 'batches' && r[1] === 'submit' && ['pyspark', 'spark', 'spark-sql', 'spark-r'].includes(r[2])) {
      flags['batch-type'] = r[2];
      if (r[3] && !flags['main-file']) flags['main-file'] = r[3];
      if (flags.class && !flags['main-file']) flags['main-file'] = flags.class;
      const name = flags.batch || `batch-${Math.random().toString(16).slice(2, 10)}`;
      for (const x of ['batch', 'class', 'jars']) delete flags[x];
      return ['dataproc', 'batches', 'submit', name];
    }
    if (g === 'deploy' && r[0] === 'releases' && r[1] === 'promote') {
      const pre = 'gcloud.deploy.releases.promote';
      const rel = await must(pre, 'clouddeploy.releases', flags.release || r[2], flags['delivery-pipeline'] ? { pipeline: String(flags['delivery-pipeline']).split('/').pop() } : {});
      const out = await act(pre, rel, 'promote');
      if (!out?.spawned) { this.print(es ? `La release ${rel.name} ya está en la última etapa de la canalización.` : `Release ${rel.name} is already in the last stage of the pipeline.`, 'warn'); return true; }
      const ro = await this.find('clouddeploy.rollouts', out.spawned.name, pid);
      this.print(`Promoting release ${rel.name} to target ${ro?.data.target || ''}.\nCreating rollout projects/${pid}/locations/${rel.data.region}/deliveryPipelines/${rel.data.pipeline}/releases/${rel.name}/rollouts/${out.spawned.name} in target ${ro?.data.target || ''}\n${ro?.status === 'PENDING_APPROVAL' || ro?.target_status === 'PENDING_APPROVAL' ? (es ? 'El rollout requiere aprobación: gcloud deploy rollouts approve ' : 'The rollout requires approval: gcloud deploy rollouts approve ') + out.spawned.name + ` --release=${rel.name} --delivery-pipeline=${rel.data.pipeline}` : '...done.'}`);
      return done();
    }
    return undefined;
  }


  // ------------------------------------------------------------ gcloud genérico
  matchType(pos) {
    let best = null;
    for (const t of Object.values(TYPES)) {
      if (!t.cli) continue;
      const w = t.cli.split(' ');
      if (w.every((x, i) => pos[i] === x) && (!best || w.length > best.cli.split(' ').length)) best = t;
    }
    return best;
  }
  flagMap(tp) {
    const m = {};
    for (const f of tp.fields) { m[kebab(f.id)] = f; if (f.flag) m[f.flag] = f; }
    // alias comunes
    for (const f of tp.fields) {
      if (f.id === 'location' && !m.region) m.region = f;
      if (f.id === 'location' && !m.zone) m.zone = f;
      if ((f.id === 'region' || f.id === 'zone') && !m.location) m.location = f;
    }
    return m;
  }
  flagsToData(tp, flags, { partial = false } = {}) {
    const fm = this.flagMap(tp);
    const data = {}, unknown = [];
    const GLOBAL = ['project', 'format', 'quiet', 'q', 'async', 'help', 'verbosity', 'filter', 'limit', 'sort-by', 'force', 'data-file', 'location', 'region', 'zone'];
    for (let [k, v] of Object.entries(flags)) {
      if (GLOBAL.includes(k) && !fm[k]) continue;
      let neg = false;
      if (!fm[k] && k.startsWith('no-') && fm[k.slice(3)]) { k = k.slice(3); neg = true; }
      const f = fm[k];
      if (!f) { unknown.push(k); continue; }
      if (f.type === 'bool') data[f.id] = neg ? false : v === true || v === 'true';
      else if (f.type === 'ref') data[f.id] = String(v).split('/').pop().replace(/@.*$/, '').replace(/^gs:\/\//, '');
      else if (f.type === 'select' && f.options?.length) {
        const sv = String(v);
        data[f.id] = f.options.find((o) => o === sv) || f.options.find((o) => o.toLowerCase() === sv.toLowerCase()) || f.options.find((o) => o.toLowerCase().startsWith(sv.toLowerCase())) || f.options.find((o) => o.toLowerCase().replace(/[^a-z0-9]/g, '').includes(sv.toLowerCase().replace(/[^a-z0-9]/g, ''))) || sv;
      }
      else if (f.type === 'multi') data[f.id] = String(v).split(',').map((x) => x.trim());
      else data[f.id] = v === true ? '' : v;
    }
    // zona/región de la configuración
    if (!partial) {
      if (tp.fields.some((f) => f.id === 'zone') && data.zone === undefined && this.config['compute/zone']) data.zone = this.config['compute/zone'];
      if (tp.fields.some((f) => f.id === 'region') && data.region === undefined && this.config['compute/region']) data.region = this.config['compute/region'];
    }
    return { data, unknown };
  }
  row(tp, r) {
    const o = { NAME: r.name };
    for (const f of tp.fields) if (f.col) { const v = r.data[f.id]; o[f.id.toUpperCase()] = Array.isArray(v) ? v.join(',') : v && typeof v === 'object' ? Object.entries(v).map(([k, x]) => `${k}=${x}`).join(',') : typeof v === 'boolean' ? (v ? 'True' : 'False') : v ?? ''; }
    for (const out of tp.outputs) if (out.col) o[out.id.toUpperCase()] = out.secret ? '********' : r.data[out.id] ?? '';
    if (tp.status) o.STATUS = r.status;
    return o;
  }
  cols(tp) { return ['NAME', ...tp.fields.filter((f) => f.col).map((f) => f.id.toUpperCase()), ...tp.outputs.filter((o) => o.col).map((o) => o.id.toUpperCase()), ...(tp.status ? ['STATUS'] : [])]; }
  describe(tp, r, fmt, pid) {
    const o = { name: r.name, ...(r.status ? { status: r.status } : {}) };
    for (const f of tp.fields) o[f.id.replace(/_([a-z])/g, (m, c) => c.toUpperCase())] = f.type === 'password' ? '********' : r.data[f.id];
    for (const out of tp.outputs) o[out.id.replace(/_([a-z])/g, (m, c) => c.toUpperCase())] = r.data[out.id];
    o.creationTimestamp = r.created_at;
    o.selfLink = `https://www.googleapis.com/${tp.service}/v1/projects/${pid}/${tp.id}/${r.name}`;
    this.print(fmt.startsWith('json') ? JSON.stringify(o, null, 2) : yaml(o));
  }
  async gGeneric(pos, flags, pid, fmt) {
    const tp = this.matchType(pos);
    if (!tp) {
      const near = this.groups().filter((g) => g.startsWith(`gcloud ${pos[0]}`)).slice(0, 12);
      this.fail(`gcloud`, `Invalid choice: '${pos.join(' ')}'.${near.length ? `\n${this.es ? 'Grupos disponibles' : 'Available groups'}:\n  ${near.join('\n  ')}` : `\n${this.es ? 'Escribe "gcloud topics" para ver los grupos soportados.' : 'Type "gcloud topics" to see supported groups.'}`}`);
    }
    const cliW = tp.cli.split(' ').length;
    const verb = pos[cliW];
    let names = pos.slice(cliW + 1).map((n) => n.replace(/^gs:\/\//, '').replace(/\/$/, ''));
    const prefix = `gcloud.${tp.cli.replace(/ /g, '.')}.${verb || ''}`;
    const createVerbs = [tp.createVerb || 'create', 'create'];
    const actionIds = tp.actions.map((a) => a.id);
    if (!verb || flags.help) {
      this.print(`${this.es ? 'Comandos de' : 'Commands for'} gcloud ${tp.cli}:\n  list\n  describe NAME\n  ${tp.createVerb || 'create'} NAME [--flags]\n  update NAME [--flags]\n  delete NAME\n${actionIds.map((a) => `  ${a} NAME`).join('\n')}\n\nFlags:\n${tp.fields.map((f) => `  --${f.flag || kebab(f.id)}${f.type === 'bool' ? '' : `=${f.type === 'select' ? (f.options || []).slice(0, 4).join('|') + ((f.options || []).length > 4 ? '|…' : '') : f.type.toUpperCase()}`}${f.req ? '  (required)' : ''}`).join('\n')}`);
      return true;
    }
    // Padre por posición para tipos con nombre automático (ej. "secrets versions add MI_SECRETO")
    const isCreate = [tp.createVerb || 'create', 'create'].includes(verb);
    if (tp.autoName && tp.parentField && names.length) {
      const pf = tp.fields.find((f) => f.id === tp.parentField);
      const hasParent = Object.keys(flags).some((k) => this.flagMap(tp)[k]?.id === tp.parentField);
      if (!hasParent && isCreate) { flags[pf.flag || kebab(pf.id)] = names[0]; names = []; }
    }
    if (tp.autoName && isCreate) names = []; // los nombres se generan automáticamente (ej. "keys create key.json")
    if (tp.nameFromFlag && !names.length && flags[tp.nameFromFlag]) { names = [String(flags[tp.nameFromFlag]).split('/').pop()]; if (!this.flagMap(tp)[tp.nameFromFlag]) delete flags[tp.nameFromFlag]; }
    const { data: filterData } = this.flagsToData(tp, flags, { partial: true });
    const parentFilter = tp.parentField && filterData[tp.parentField] ? { [tp.parentField]: filterData[tp.parentField] } : {};
    const api = this.ctx.api;

    if (verb === 'list') {
      let rows = await this.list(tp.key, pid);
      rows = rows.filter((r) => Object.entries(filterData).every(([k, v]) => !['zone', 'region', 'location', tp.parentField].includes(k) || r.data[k] === v || !r.data[k]));
      if (flags.filter) { const fq = String(flags.filter).toLowerCase().replace(/^name[:=~]/, ''); rows = rows.filter((r) => JSON.stringify(r).toLowerCase().includes(fq)); }
      if (flags.limit) rows = rows.slice(0, Number(flags.limit));
      if (fmt.startsWith('json')) { this.print(JSON.stringify(rows.map((r) => ({ name: r.name, status: r.status, ...r.data, creationTimestamp: r.created_at })), null, 2)); return true; }
      if (fmt.startsWith('value')) { this.print(rows.map((r) => r.name).join('\n')); return true; }
      if (!rows.length) { this.print('Listed 0 items.', 'dim'); return true; }
      this.print(table(rows.map((r) => this.row(tp, r)), this.cols(tp)));
      return true;
    }
    if (createVerbs.includes(verb)) {
      const { data, unknown } = this.flagsToData(tp, flags);
      for (const u of unknown) this.print(`WARNING: ${this.es ? 'el simulador ignora la marca' : 'the simulator ignores flag'} --${u}`, 'warn');
      if (tp.key === 'secrets.versions' && flags['data-file'] && !data.value) data.value = flags['data-file'] === '-' ? 'stdin-secret' : String(flags['data-file']);
      if (tp.key === 'secrets.secrets' && flags['data-file']) data.secret_value = flags['data-file'] === '-' ? 'stdin-secret' : String(flags['data-file']);
      if (!names.length) names = [''];
      if (!tp.autoName && !names[0]) this.fail(prefix, 'argument NAME: Must be specified.');
      for (const name of names) {
        let r;
        const prev = verb !== 'create' && tp.createVerb && name ? await this.find(tp.key, name, pid) : null;
        if (prev) {
          try {
            await api.put(`${this.P(pid)}/resources/${prev.id}`, { data });
            if (tp.upsertAction) await api.post(`${this.P(pid)}/resources/${prev.id}/actions/${tp.upsertAction}`);
          } catch (e) { this.fail(prefix, e.message); }
          this.print(`Updated [https://www.googleapis.com/${tp.service}/v1/projects/${pid}/${tp.id}/${name}].`);
          continue;
        }
        try { r = await api.post(`${this.P(pid)}/resources`, { type: tp.key, name, data }); } catch (e) { this.fail(prefix, e.message); }
        if (tp.key === 'run.services') this.print(`Deploying container to Cloud Run service [${r.name}] in project [${pid}] region [${r.data.region}]\nOK Deploying new service... Done.\n  OK Creating Revision...\n  OK Routing traffic...\n${r.data.allow_unauthenticated ? '  OK Setting IAM Policy...\n' : ''}Done.\nService [${r.name}] revision [${r.data.revision}] has been deployed and is serving 100 percent of traffic.\nService URL: ${r.data.url}`);
        else if (tp.key === 'functions.functions') this.print(`Preparing function...done.\nDeploying function...\n  [Build]....done\n  [Service]....done\nDone.\nname: projects/${pid}/locations/${r.data.region}/functions/${r.name}\nstate: ACTIVE\nurl: ${r.data.url || '(event-driven)'}`);
        else this.print(`Created [https://www.googleapis.com/${tp.service}/v1/projects/${pid}/${tp.id}/${r.name}].`);
      }
      const rows = (await this.list(tp.key, pid)).filter((x) => names.includes(x.name) || (tp.autoName && x.created_at >= new Date(Date.now() - 5000).toISOString()));
      if (!['run.services', 'functions.functions'].includes(tp.key) && rows.length) this.print(table(rows.map((x) => this.row(tp, x)), this.cols(tp)));
      this.changed();
      return true;
    }
    if (!names.length) this.fail(prefix, 'argument NAME: Must be specified.');
    const targets = [];
    for (const n of names) {
      const r = await this.find(tp.key, n, pid, parentFilter);
      if (!r) this.fail(prefix, `HTTPError 404: The resource 'projects/${pid}/${tp.id}/${n}' was not found`);
      targets.push(r);
    }
    if (verb === 'describe') { for (const r of targets) this.describe(tp, r, fmt, pid); return true; }
    if (verb === 'delete' || (tp.deleteVerb && verb === tp.deleteVerb)) {
      this.print(`${this.es ? 'Se borrarán los siguientes recursos' : 'The following resources will be deleted'}:\n${targets.map((r) => ` - [${r.name}]`).join('\n')}\n\nDo you want to continue (Y/n)?  Y`, 'dim');
      for (const r of targets) {
        try { await api.del(`${this.P(pid)}/resources/${r.id}`); } catch (e) { this.fail(prefix, e.message); }
        this.print(`Deleted [https://www.googleapis.com/${tp.service}/v1/projects/${pid}/${tp.id}/${r.name}].`);
      }
      this.changed(); return true;
    }
    if (verb === 'update' || verb === 'patch' || (tp.key === 'gke.clusters' && verb === 'resize')) {
      const { data, unknown } = this.flagsToData(tp, flags, { partial: true });
      for (const u of unknown) this.print(`WARNING: ${this.es ? 'el simulador ignora la marca' : 'the simulator ignores flag'} --${u}`, 'warn');
      for (const r of targets) {
        try { await api.put(`${this.P(pid)}/resources/${r.id}`, { data }); } catch (e) { this.fail(prefix, e.message); }
        this.print(`Updated [https://www.googleapis.com/${tp.service}/v1/projects/${pid}/${tp.id}/${r.name}].`);
      }
      this.changed(); return true;
    }
    const act = tp.actions.find((a) => a.id === verb) || (verb === 'resume' ? tp.actions.find((a) => a.id === 'start') : null);
    if (act) {
      for (const r of targets) {
        let out;
        try { out = await api.post(`${this.P(pid)}/resources/${r.id}/actions/${act.id}`); } catch (e) { this.fail(prefix, e.message); }
        if (act.id === 'publish') this.print(`messageIds:\n- '${Math.floor(Math.random() * 1e16)}'`);
        else if (act.id === 'pull') this.print(this.es ? 'Listed 0 items. (El simulador no almacena mensajes reales)' : 'Listed 0 items. (The simulator does not store real messages)', 'dim');
        else this.print(`${act.label.en} [${r.name}]...done.${out.spawned ? `\nCreated [${out.spawned.name}].` : ''}`);
      }
      this.changed(); return true;
    }
    this.fail(prefix, `Invalid choice: '${verb}'. Valid choices: list, describe, ${tp.createVerb || 'create'}, update, delete${actionIds.length ? ', ' + actionIds.join(', ') : ''}.`);
  }

  // ------------------------------------------------------------ gsutil
  async gsutil(args) {
    const { pos, flags } = parseArgs(args);
    const [verb, ...rest] = pos;
    const api = this.ctx.api;
    const pid = this.project;
    const parse = (u) => { const m = /^gs:\/\/([^/]+)\/?(.*)$/.exec(u || ''); return m ? { bucket: m[1], obj: m[2] } : null; };
    if (verb === 'mb') {
      const g = parse(rest[0]); if (!g) { this.err('CommandException: The mb command requires at least 1 argument. Usage: gsutil mb [-l location] gs://bucket'); return false; }
      try { await api.post(`${this.P()}/resources`, { type: 'storage.buckets', name: g.bucket, data: { location: (flags.l || 'US').toUpperCase(), storage_class: (flags.c || 'STANDARD').toUpperCase() } }); } catch (e) { this.err(`ServiceException: 409 ${e.message}`); return false; }
      this.print(`Creating gs://${g.bucket}/...`); this.changed(); return true;
    }
    if (verb === 'ls' || verb === undefined) {
      const g = parse(rest[0]);
      if (!g) { const b = await this.list('storage.buckets'); this.print(b.map((x) => `gs://${x.name}/`).join('\n') || ''); return true; }
      const objs = (await this.list('storage.objects')).filter((o) => o.data.bucket === g.bucket && o.name.startsWith(g.obj));
      if (!(await this.find('storage.buckets', g.bucket))) { this.err(`BucketNotFoundException: 404 gs://${g.bucket} bucket does not exist.`); return false; }
      this.print(objs.map((o) => (flags.l ? `${String((o.data.size_kb || 0) * 1024).padStart(10)}  ${o.created_at.slice(0, 19)}Z  ` : '') + `gs://${g.bucket}/${o.name}`).join('\n'));
      return true;
    }
    if (verb === 'rb') {
      const g = parse(rest[0]); const b = g && await this.find('storage.buckets', g.bucket);
      if (!b) { this.err(`NotFoundException: 404 gs://${g?.bucket} bucket does not exist.`); return false; }
      await api.del(`${this.P()}/resources/${b.id}`); this.print(`Removing gs://${g.bucket}/...`); this.changed(); return true;
    }
    if (verb === 'cp') {
      const [src, dst] = rest; const g = parse(dst);
      if (!g) { this.err(this.es ? 'El simulador solo admite copiar archivos locales hacia gs://' : 'The simulator only supports copying local files to gs://'); return false; }
      const file = src.split('/').pop();
      const name = !g.obj || g.obj.endsWith('/') ? `${g.obj}${file}` : g.obj;
      const ext = (file.split('.').pop() || '').toLowerCase();
      const ct = { txt: 'text/plain', json: 'application/json', html: 'text/html', csv: 'text/csv', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', pdf: 'application/pdf', mp4: 'video/mp4' }[ext] || 'application/octet-stream';
      try { await api.post(`${this.P()}/resources`, { type: 'storage.objects', name, data: { bucket: g.bucket, content_type: ct, size_kb: Math.floor(Math.random() * 900 + 1) } }); } catch (e) { this.err(`CommandException: ${e.message}`); return false; }
      this.print(`Copying file://${src} [Content-Type=${ct}]...\n/ [1 files][  1.0 KiB/  1.0 KiB]\nOperation completed over 1 objects.`); this.changed(); return true;
    }
    if (verb === 'rm') {
      const g = parse(rest[0]);
      const objs = (await this.list('storage.objects')).filter((o) => o.data.bucket === g?.bucket && (o.name === g.obj || (flags.r && o.name.startsWith(g.obj))));
      if (!objs.length) { this.err(`CommandException: No URLs matched: ${rest[0]}`); return false; }
      for (const o of objs) { await api.del(`${this.P()}/resources/${o.id}`); this.print(`Removing gs://${g.bucket}/${o.name}...`); }
      this.changed(); return true;
    }
    this.err(`CommandException: Invalid command "${verb}". ${this.es ? 'Soportados' : 'Supported'}: mb, ls, rb, cp, rm`);
    return false;
  }

  // ------------------------------------------------------------ bq
  async bq(args) {
    const { pos, flags } = parseArgs(args);
    const [verb, ...rest] = pos;
    const api = this.ctx.api;
    const strip = (s) => (s || '').replace(/^[^:]+:/, '');
    if (verb === 'ls') {
      if (!rest[0]) { const d = await this.list('bigquery.datasets'); this.print(d.length ? table(d.map((x) => ({ datasetId: x.name })), ['datasetId']) : ''); return true; }
      const ds = strip(rest[0]);
      const tb = (await this.list('bigquery.tables')).filter((x) => x.data.dataset === ds);
      this.print(table(tb.map((x) => ({ tableId: x.name, Type: x.data.table_type === 'View' ? 'VIEW' : 'TABLE', Labels: '', 'Time Partitioning': x.data.partitioning === 'No partitioning' ? '' : 'DAY' })), ['tableId', 'Type', 'Labels', 'Time Partitioning']));
      return true;
    }
    if (verb === 'mk' && flags.connection) {
      const name = String(rest[0] || '').split('.').pop();
      const ct = String(flags.connection_type || 'CLOUD_RESOURCE').toUpperCase();
      const opts = ['CLOUD_RESOURCE (BigLake, Vertex AI, remote functions)', 'CLOUD_SQL', 'CLOUD_SPANNER', 'AWS (Omni)', 'AZURE (Omni)'];
      let r;
      try { r = await api.post(`${this.P()}/resources`, { type: 'bigquery.connections', name, data: { connection_type: opts.find((o) => o.startsWith(ct)) || opts[0], location: flags.location || 'US' } }); } catch (e) { this.err(`BigQuery error in mk operation: ${e.message}`); return false; }
      this.print(`Connection ${r.data.project_number || ''}.${String(r.data.location || 'us').toLowerCase()}.${name} successfully created`.replace(' .', ' '));
      if (r.data.service_account_id) this.print(`serviceAccountId: ${r.data.service_account_id}`, 'dim');
      this.changed(); return true;
    }
    if (verb === 'load') {
      const target = strip(rest[0] || ''); const [ds, tbl] = target.split('.');
      const uris = String(rest[1] || '').split(',').filter(Boolean);
      if (!ds || !tbl || !uris.length) { this.err('Usage: bq load --source_format=PARQUET DATASET.TABLE gs://bucket/path/*.parquet [SCHEMA]'); return false; }
      const fmtSrc = String(flags.source_format || 'CSV').toUpperCase();
      const ex = await this.find('bigquery.tables', tbl, undefined, { dataset: ds });
      const rows = Math.floor(Math.random() * 900000) + 1000;
      try {
        if (ex) await api.put(`${this.P()}/resources/${ex.id}`, { data: { rows: flags.replace ? rows : (Number(ex.data.rows) || 0) + rows, source_uris: uris, source_format: fmtSrc } });
        else await api.post(`${this.P()}/resources`, { type: 'bigquery.tables', name: tbl, data: { dataset: ds, table_type: 'Native table', source: 'Google Cloud Storage', source_format: fmtSrc, source_uris: uris, rows, schema: rest[2] || (['PARQUET', 'AVRO', 'ORC'].includes(fmtSrc) ? '(schema auto-detected from self-describing format)' : 'id:INTEGER') } });
      } catch (e) { this.err(`BigQuery error in load operation: ${e.message}`); return false; }
      this.print(`Waiting on bqjob_r${Math.random().toString(16).slice(2, 14)}_00000${Math.floor(Math.random() * 9)} ... (3s) Current status: DONE\n${rows} rows loaded into ${this.project}:${ds}.${tbl} (${fmtSrc}).`);
      this.changed(); return true;
    }
    if (verb === 'mk') {
      const target = strip(rest[0]);
      const isTable = flags.table || flags.t || flags.view || target.includes('.');
      try {
        if (isTable) {
          const [ds, tbl] = target.split('.');
          await api.post(`${this.P()}/resources`, { type: 'bigquery.tables', name: tbl, data: { dataset: ds, table_type: flags.view ? 'View' : 'Native table', schema: rest[1] || 'id:INTEGER', view_query: typeof flags.view === 'string' ? flags.view : '' } });
          this.print(`Table '${this.project}:${ds}.${tbl}' successfully created.`);
        } else {
          await api.post(`${this.P()}/resources`, { type: 'bigquery.datasets', name: target, data: { location: flags.location || 'US', description: flags.description || '' } });
          this.print(`Dataset '${this.project}:${target}' successfully created.`);
        }
      } catch (e) { this.err(`BigQuery error in mk operation: ${e.message}`); return false; }
      this.changed(); return true;
    }
    if (verb === 'rm') {
      const target = strip(rest[0]);
      if (target.includes('.')) {
        const [ds, tbl] = target.split('.');
        const r = await this.find('bigquery.tables', tbl, undefined, { dataset: ds });
        if (!r) { this.err(`BigQuery error in rm operation: Not found: Table ${this.project}:${target}`); return false; }
        await api.del(`${this.P()}/resources/${r.id}`);
      } else {
        const r = await this.find('bigquery.datasets', target);
        if (!r) { this.err(`BigQuery error in rm operation: Not found: Dataset ${this.project}:${target}`); return false; }
        const tables = (await this.list('bigquery.tables')).filter((x) => x.data.dataset === target);
        if (tables.length && !flags.r) { this.err(`BigQuery error in rm operation: Dataset ${this.project}:${target} is still in use. Use -r to delete.`); return false; }
        await api.del(`${this.P()}/resources/${r.id}`);
      }
      this.changed(); return true;
    }
    if (verb === 'show') {
      const target = strip(rest[0]);
      const r = target.includes('.') ? await this.find('bigquery.tables', target.split('.')[1], undefined, { dataset: target.split('.')[0] }) : await this.find('bigquery.datasets', target);
      if (!r) { this.err(`BigQuery error in show operation: Not found: ${target}`); return false; }
      this.print(yaml({ id: `${this.project}:${target}`, ...r.data, creationTime: r.created_at }));
      return true;
    }
    if (verb === 'query') {
      const sql = rest.join(' ');
      const n = Math.floor(Math.random() * 4) + 2;
      const rows = Array.from({ length: n }, (_, i) => ({ row: i + 1, value: Math.floor(Math.random() * 10000) }));
      this.print(`Waiting on bqjob_r${Math.random().toString(16).slice(2, 14)}_00000${Math.floor(Math.random() * 9)} ... (0s) Current status: DONE\n${this.es ? '(Resultados simulados para' : '(Simulated results for'}: ${sql.slice(0, 80)})\n+-----+-------+\n| row | value |\n+-----+-------+\n${rows.map((r) => `| ${String(r.row).padStart(3)} | ${String(r.value).padStart(5)} |`).join('\n')}\n+-----+-------+`);
      return true;
    }
    this.err(`Unknown command: ${verb || ''}. ${this.es ? 'Soportados' : 'Supported'}: ls, mk [--connection], load, rm, show, query`);
    return false;
  }

  // ------------------------------------------------------------ kubectl
  async kubectl(args) {
    const { pos, flags } = parseArgs(args);
    const [verb, kind, name] = pos;
    if (!this.k8sCluster) {
      const c = (await this.list('gke.clusters'))[0];
      if (!c) { this.err('E0101 memcache.go:265] couldn\'t get current server API group list: Get "http://localhost:8080/api?timeout=32s": dial tcp 127.0.0.1:8080: connect: connection refused\nThe connection to the server localhost:8080 was refused - did you specify the right host or port?'); this.print(this.es ? 'Sugerencia: crea un clúster y ejecuta "gcloud container clusters get-credentials NOMBRE"' : 'Hint: create a cluster and run "gcloud container clusters get-credentials NAME"', 'dim'); return false; }
      this.k8sCluster = c.name;
    }
    const ns = flags.n || flags.namespace || 'default';
    const api = this.ctx.api;
    const workloads = (await this.list('gke.workloads')).filter((w) => w.data.cluster === this.k8sCluster);
    const services = (await this.list('gke.services')).filter((w) => w.data.cluster === this.k8sCluster);
    const kindMap = { deployment: 'Deployment', deployments: 'Deployment', deploy: 'Deployment', statefulset: 'StatefulSet', statefulsets: 'StatefulSet', daemonset: 'DaemonSet', daemonsets: 'DaemonSet', job: 'Job', jobs: 'Job', cronjob: 'CronJob', cronjobs: 'CronJob' };
    if (verb === 'get') {
      if (['pods', 'pod', 'po'].includes(kind)) {
        const pods = workloads.filter((w) => w.data.namespace === ns).flatMap((w) => Array.from({ length: w.data.replicas || 0 }, () => ({ NAME: `${w.name}-${Math.random().toString(36).slice(2, 12)}-${Math.random().toString(36).slice(2, 7)}`, READY: '1/1', STATUS: 'Running', RESTARTS: '0', AGE: '5m' })));
        this.print(pods.length ? table(pods, ['NAME', 'READY', 'STATUS', 'RESTARTS', 'AGE']) : `No resources found in ${ns} namespace.`); return true;
      }
      if (['services', 'service', 'svc'].includes(kind)) {
        const rows = [{ NAME: 'kubernetes', TYPE: 'ClusterIP', 'CLUSTER-IP': '34.118.224.1', 'EXTERNAL-IP': '<none>', 'PORT(S)': '443/TCP' }, ...services.filter((s) => s.data.namespace === ns).map((s) => ({ NAME: s.name, TYPE: s.data.service_type, 'CLUSTER-IP': '34.118.' + Math.floor(Math.random() * 255) + '.' + Math.floor(Math.random() * 255), 'EXTERNAL-IP': s.data.service_type === 'LoadBalancer' ? String(s.data.endpoints).split(':')[0] : '<none>', 'PORT(S)': `${s.data.port}/TCP` }))];
        this.print(table(rows, ['NAME', 'TYPE', 'CLUSTER-IP', 'EXTERNAL-IP', 'PORT(S)'])); return true;
      }
      const k8sExtra = {
        networkpolicies: ['gke.netpolicies', (x) => ({ NAME: x.name, 'POD-SELECTOR': x.data.pod_selector || '<none>', AGE: '1h' })],
        persistentvolumeclaims: ['gke.pvcs', (x) => ({ NAME: x.name, STATUS: x.status === 'PENDING' ? 'Pending' : 'Bound', VOLUME: `pvc-${String(hashStrSh(x.name + x.id)).padStart(8, '0').slice(0, 8)}`, CAPACITY: `${x.data.size_gi}Gi`, 'ACCESS MODES': { ReadWriteOnce: 'RWO', ReadWriteOncePod: 'RWOP', ReadOnlyMany: 'ROX', ReadWriteMany: 'RWX' }[x.data.access_mode] || 'RWO', STORAGECLASS: x.data.storage_class, AGE: '1h' })],
        storageclasses: ['gke.storageclasses', (x) => ({ NAME: x.name + (x.data.default_class ? ' (default)' : ''), PROVISIONER: x.data.provisioner, RECLAIMPOLICY: x.data.reclaim_policy, VOLUMEBINDINGMODE: x.data.binding_mode, ALLOWVOLUMEEXPANSION: String(!!x.data.allow_expansion), AGE: '1h' }), true],
        gateways: ['gke.gateways', (x) => ({ NAME: x.name, CLASS: x.data.gateway_class, ADDRESS: x.data.address || '', PROGRAMMED: x.status === 'PROGRAMMED' ? 'True' : 'Unknown', AGE: '1h' })],
        podmonitorings: ['gke.podmonitorings', (x) => ({ NAME: x.name, KIND: x.data.kind, SELECTOR: x.data.selector, ENDPOINT: `${x.data.port}${x.data.path} every ${x.data.interval}`, AGE: '1h' })],
      };
      const alias = { netpol: 'networkpolicies', networkpolicy: 'networkpolicies', pvc: 'persistentvolumeclaims', persistentvolumeclaim: 'persistentvolumeclaims', sc: 'storageclasses', storageclass: 'storageclasses', gateway: 'gateways', gtw: 'gateways', podmonitoring: 'podmonitorings' };
      const xk = k8sExtra[alias[kind] || kind];
      if (xk) {
        const [type, fn, clusterScoped] = xk;
        const rows = (await this.list(type)).filter((x) => x.data.cluster === this.k8sCluster && (clusterScoped || flags.A || flags['all-namespaces'] || (x.data.namespace || 'default') === ns));
        this.print(rows.length ? table(rows.map(fn), Object.keys(fn(rows[0]))) : `No resources found${clusterScoped ? '' : ` in ${ns} namespace`}.`); return true;
      }
      if (['nodes', 'node', 'no'].includes(kind)) {
        const pools = (await this.list('gke.nodepools')).filter((x) => x.data.cluster === this.k8sCluster);
        if (pools.length) {
          const rows = pools.flatMap((pl) => Array.from({ length: Number(pl.data.num_nodes) || 0 }, (_, i) => ({ NAME: `gke-${this.k8sCluster}-${pl.name}-${String(hashStrSh(pl.name + pl.id)).slice(0, 8)}-${String.fromCharCode(97 + (i % 26))}${i}`, STATUS: pl.status === 'RECONCILING' ? 'Ready,SchedulingDisabled' : 'Ready', ROLES: '<none>', AGE: '1h', VERSION: `v${String(pl.data.node_version || '1.33.2').split('-')[0]}` })));
          this.print(rows.length ? table(rows, ['NAME', 'STATUS', 'ROLES', 'AGE', 'VERSION']) : 'No resources found'); return true;
        }
        const c = await this.find('gke.clusters', this.k8sCluster);
        const n = c?.data.mode === 'Standard' ? c.data.num_nodes || 0 : 3;
        this.print(table(Array.from({ length: n }, (_, i) => ({ NAME: `gke-${this.k8sCluster}-default-pool-${Math.random().toString(16).slice(2, 10)}-${i}`, STATUS: 'Ready', ROLES: '<none>', AGE: '1h', VERSION: `v${(c?.data.version || '1.33.2').split('-')[0]}` })), ['NAME', 'STATUS', 'ROLES', 'AGE', 'VERSION'])); return true;
      }
      if (['namespaces', 'ns'].includes(kind)) { const nss = [...new Set(['default', 'kube-system', 'kube-public', ...workloads.map((w) => w.data.namespace)])]; this.print(table(nss.map((n) => ({ NAME: n, STATUS: 'Active', AGE: '1h' })), ['NAME', 'STATUS', 'AGE'])); return true; }
      const k = kindMap[kind];
      if (k || kind === 'all') {
        const rows = workloads.filter((w) => w.data.namespace === ns && (kind === 'all' || w.data.kind === k));
        this.print(rows.length ? table(rows.map((w) => ({ NAME: w.name, KIND: w.data.kind, READY: `${w.data.replicas}/${w.data.replicas}`, 'UP-TO-DATE': w.data.replicas, AVAILABLE: w.data.replicas, AGE: '5m' })), ['NAME', 'KIND', 'READY', 'UP-TO-DATE', 'AVAILABLE', 'AGE']) : `No resources found in ${ns} namespace.`);
        return true;
      }
    }
    if (verb === 'create' && kindMap[kind]) {
      try { await api.post(`${this.P()}/resources`, { type: 'gke.workloads', name, data: { cluster: this.k8sCluster, namespace: ns, kind: kindMap[kind], image: flags.image || 'nginx', replicas: Number(flags.replicas || 1) } }); } catch (e) { this.err(`error: ${e.message}`); return false; }
      this.print(`${kind.replace(/s$/, '')}.apps/${name} created`); this.changed(); return true;
    }
    if (verb === 'expose') {
      try { await api.post(`${this.P()}/resources`, { type: 'gke.services', name, data: { cluster: this.k8sCluster, namespace: ns, service_type: flags.type || 'ClusterIP', port: Number(flags.port || 80), target_port: Number(flags['target-port'] || flags.port || 80) } }); } catch (e) { this.err(`error: ${e.message}`); return false; }
      this.print(`service/${name} exposed`); this.changed(); return true;
    }
    if (verb === 'scale') {
      const nm = name || (kind || '').split('/')[1];
      const w = workloads.find((x) => x.name === nm && x.data.namespace === ns);
      if (!w) { this.err(`Error from server (NotFound): deployments.apps "${nm}" not found`); return false; }
      await api.put(`${this.P()}/resources/${w.id}`, { data: { replicas: Number(flags.replicas) } });
      this.print(`deployment.apps/${nm} scaled`); this.changed(); return true;
    }
    if (verb === 'delete') {
      const isSvc = ['service', 'services', 'svc'].includes(kind);
      const list = isSvc ? services : workloads;
      const w = list.find((x) => x.name === name && x.data.namespace === ns);
      if (!w) { this.err(`Error from server (NotFound): ${kind} "${name}" not found`); return false; }
      await api.del(`${this.P()}/resources/${w.id}`);
      this.print(`${isSvc ? 'service' : kind.replace(/s$/, '') + '.apps'} "${name}" deleted`); this.changed(); return true;
    }
    if (verb === 'config' && kind === 'current-context') { this.print(`gke_${this.project}_${this.k8sCluster}`); return true; }
    if (verb === 'cluster-info') { this.print(`Kubernetes control plane is running at https://${this.k8sCluster}.simulated\nGLBCDefaultBackend is running at https://${this.k8sCluster}.simulated/api/v1/namespaces/kube-system/services/default-http-backend:http/proxy`); return true; }
    this.err(`error: ${this.es ? 'comando no soportado por el simulador' : 'command not supported by the simulator'}: kubectl ${pos.join(' ')}\n${this.es ? 'Soportados' : 'Supported'}: get pods|deployments|services|nodes|namespaces|pvc|storageclass|networkpolicy|gateway|podmonitoring, create deployment, expose, scale, delete, cluster-info`);
    return false;
  }
}
