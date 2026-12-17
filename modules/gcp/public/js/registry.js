// =====================================================================
//  Registro de servicios del simulador (compartido por servidor y cliente)
//  Cada servicio define tipos de recurso con campos, estados y acciones.
//  Clave de tipo: "<servicio>.<tipo>"  (ej. "compute.instances")
// =====================================================================

export const L = (en, es) => ({ en, es: es ?? en });

// ---------- Catálogos ----------
export const REGIONS = [
  'us-central1', 'us-east1', 'us-east4', 'us-east5', 'us-south1', 'us-west1', 'us-west2', 'us-west4',
  'northamerica-northeast1', 'northamerica-south1', 'southamerica-east1', 'southamerica-west1',
  'europe-west1', 'europe-west2', 'europe-west3', 'europe-west4', 'europe-southwest1', 'europe-north1',
  'asia-east1', 'asia-northeast1', 'asia-south1', 'asia-southeast1', 'australia-southeast1', 'me-central1',
];
export const ZONES = REGIONS.flatMap(r => ['a', 'b', 'c'].map(z => `${r}-${z}`));
export const MULTI_REGIONS = ['US', 'EU', 'ASIA'];
export const MACHINE_PRICES = {
  'e2-micro': 6.11, 'e2-small': 12.23, 'e2-medium': 24.46, 'e2-standard-2': 48.92, 'e2-standard-4': 97.83,
  'e2-standard-8': 195.67, 'e2-highmem-2': 66.0, 'n1-standard-1': 24.27, 'n1-standard-2': 48.55,
  'n2-standard-2': 70.9, 'n2-standard-4': 141.8, 'n2-standard-8': 283.6, 'n2-highmem-4': 191.3,
  'n2d-standard-2': 61.7, 'c3-standard-4': 152.5, 'c3-highcpu-8': 252.1, 't2d-standard-2': 61.5,
  'c4-standard-4': 168.2, 'm3-ultramem-32': 3412.0, 'a2-highgpu-1g': 2681.0, 'g2-standard-4': 516.0,
};
export const MACHINE_TYPES = Object.keys(MACHINE_PRICES);
export const IMAGES = [
  'debian-12-bookworm', 'debian-11-bullseye', 'ubuntu-2404-lts', 'ubuntu-2204-lts', 'rocky-linux-9',
  'centos-stream-9', 'rhel-9', 'sles-15', 'cos-stable', 'windows-server-2022-dc', 'windows-server-2019-dc',
];
export const DISK_TYPES = ['pd-balanced', 'pd-standard', 'pd-ssd', 'pd-extreme', 'hyperdisk-balanced', 'hyperdisk-throughput'];
const DISK_PRICE = { 'pd-standard': 0.04, 'pd-balanced': 0.1, 'pd-ssd': 0.17, 'pd-extreme': 0.125, 'hyperdisk-balanced': 0.08, 'hyperdisk-throughput': 0.05 };
export const ROLES = [
  'roles/owner', 'roles/editor', 'roles/viewer', 'roles/browser',
  'roles/compute.admin', 'roles/compute.instanceAdmin.v1', 'roles/compute.networkAdmin', 'roles/compute.viewer',
  'roles/container.admin', 'roles/container.developer', 'roles/run.admin', 'roles/run.invoker',
  'roles/cloudfunctions.developer', 'roles/storage.admin', 'roles/storage.objectAdmin', 'roles/storage.objectViewer',
  'roles/cloudsql.admin', 'roles/cloudsql.client', 'roles/bigquery.admin', 'roles/bigquery.dataEditor',
  'roles/bigquery.dataViewer', 'roles/bigquery.jobUser', 'roles/pubsub.admin', 'roles/pubsub.publisher',
  'roles/pubsub.subscriber', 'roles/iam.serviceAccountUser', 'roles/iam.serviceAccountAdmin',
  'roles/iam.securityAdmin', 'roles/resourcemanager.projectIamAdmin', 'roles/secretmanager.admin',
  'roles/secretmanager.secretAccessor', 'roles/cloudkms.admin', 'roles/cloudkms.cryptoKeyEncrypterDecrypter',
  'roles/logging.viewer', 'roles/logging.admin', 'roles/monitoring.viewer', 'roles/monitoring.editor',
  'roles/artifactregistry.writer', 'roles/artifactregistry.reader', 'roles/cloudbuild.builds.editor',
  'roles/aiplatform.user', 'roles/billing.viewer', 'roles/serviceusage.serviceUsageAdmin',
  'roles/iam.workloadIdentityUser', 'roles/iam.serviceAccountTokenCreator', 'roles/iap.httpsResourceAccessor', 'roles/iap.tunnelResourceAccessor',
  'roles/clouddeploy.releaser', 'roles/clouddeploy.approver', 'roles/config.admin', 'roles/managedkafka.admin', 'roles/alloydb.admin',
  'roles/gkebackup.admin', 'roles/backupdr.admin', 'roles/accesscontextmanager.policyAdmin', 'roles/certificatemanager.owner',
  'roles/binaryauthorization.attestorsViewer', 'roles/containeranalysis.occurrences.viewer', 'roles/cloudtrace.user', 'roles/errorreporting.user',
  'roles/networkmanagement.admin', 'roles/compute.securityAdmin', 'roles/gkehub.admin', 'roles/meshconfig.admin',
];
// Versiones de GKE (de la más nueva a la más antigua): las acciones de upgrade suben a la siguiente.
export const GKE_VERSIONS = ['1.33.2-gke.100', '1.32.6-gke.200', '1.31.9-gke.300', '1.30.12-gke.400', '1.30.5-gke.1014001', '1.29.6-gke.1038000'];
const nextGke = (v) => { const i = GKE_VERSIONS.indexOf(v); return i > 0 ? GKE_VERSIONS[i - 1] : GKE_VERSIONS[0]; };
// Ubicaciones de colocation de Cloud Interconnect (instalaciones de ejemplo)
const IC_LOCATIONS = ['mad-zone1-1', 'mad-zone2-2', 'fra-zone1-4', 'ams-zone1-1', 'lhr-zone1-47', 'iad-zone1-1', 'dfw-zone2-4', 'gru-zone1-1', 'scl-zone1-1', 'bog-zone1-1'];
// Ayudas de CIDR (pruebas de conectividad)
const ip2n = (ip) => String(ip).split('.').reduce((a, x) => a * 256 + (Number(x) || 0), 0);
const inCidr = (ip, cidr) => { const [base, bits = '32'] = String(cidr).split('/'); const b = Number(bits); if (!b) return true; const d = 2 ** (32 - b); return Math.floor(ip2n(ip) / d) === Math.floor(ip2n(base) / d); };
const isPrivateIp = (ip) => /^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(String(ip));

// ---------- Análisis de conectividad (Network Intelligence Center): recorre firewall, rutas, NAT, peering y BGP ----------
function connectivityAnalysis(d, c) {
  const lines = [];
  const res = (ok, why) => ({ result: ok ? `REACHABLE${why ? ` (${why})` : ''}` : `UNREACHABLE: ${why}`, trace: lines.join('\n') });
  const vms = c.list('compute.instances');
  const src = d.source_instance ? vms.find((v) => v.name === d.source_instance) : null;
  const dst = d.destination_instance ? vms.find((v) => v.name === d.destination_instance) : null;
  const srcIp = src ? src.data.internal_ip : d.source_ip;
  const dstIp = dst ? dst.data.internal_ip : d.destination_ip;
  if (!srcIp || !dstIp) { lines.push('ABORT  source or destination not specified'); return res(false, 'ABORTED - source or destination not specified'); }
  const proto = String(d.protocol || 'TCP').toLowerCase();
  const port = Number(d.destination_port) || 0;
  const srcNet = src?.data.network || d.network || 'default';
  const dstNet = dst?.data.network || srcNet;
  lines.push(`START   ${src ? `VM ${src.name}` : 'IP'} ${srcIp} -> ${dst ? `VM ${dst.name}` : 'IP'} ${dstIp}:${port}/${proto.toUpperCase()}`);
  if (src && (src.target_status || src.status) !== 'RUNNING') { lines.push(`DROP    source VM is ${src.status}`); return res(false, 'source VM is not running'); }
  const fw = c.list('vpc.firewall').filter((f) => !f.data.disabled);
  const portOk = (f) => (f.data.protocols_ports || []).some((pp) => {
    const [pr, ports] = String(pp).toLowerCase().split(':');
    if (pr === 'all') return true;
    if (pr !== proto) return false;
    if (!ports || proto === 'icmp') return true;
    return ports.split(',').some((rg) => { const [a, b] = rg.split('-').map(Number); return port >= a && port <= (b ?? a); });
  });
  const tagOk = (f, vm) => f.data.targets !== 'Specified target tags' || !(f.data.target_tags || []).length || !!(vm && (vm.data.tags || []).some((t) => f.data.target_tags.includes(t)));
  const pick = (rules) => rules.sort((a, b) => (a.data.priority - b.data.priority) || (a.data.action === 'deny' ? -1 : 1))[0];
  if (src) {
    const eg = pick(fw.filter((f) => f.data.network === srcNet && f.data.direction === 'EGRESS' && portOk(f) && tagOk(f, src) && (f.data.source_ranges || ['0.0.0.0/0']).some((r) => inCidr(dstIp, r))));
    if (eg && eg.data.action === 'deny') { lines.push(`DROP    egress firewall rule ${eg.name} (priority ${eg.data.priority})`); return res(false, `blocked by egress rule ${eg.name}`); }
    lines.push(eg ? `ALLOW   egress firewall rule ${eg.name} (priority ${eg.data.priority})` : 'ALLOW   implied allow egress rule (priority 65535)');
  }
  if (!dst && !isPrivateIp(dstIp)) {
    const nat = c.list('netservices.nat').find((n) => n.data.network === srcNet);
    if (src?.data.external_ip_address) { lines.push(`ROUTE   default-internet-gateway (VM external IP ${src.data.external_ip_address})`, 'DELIVER internet'); return res(true, 'internet'); }
    if (nat) { lines.push(`NAT     Cloud NAT ${nat.name} (router ${nat.data.router})`, 'DELIVER internet'); return res(true, 'internet via Cloud NAT'); }
    lines.push('DROP    VM has no external IP and the network has no Cloud NAT');
    return res(false, 'no route to the internet (add Cloud NAT or an external IP)');
  }
  if (!dst) {
    const subnet = c.list('vpc.subnets').find((s) => s.data.network === srcNet && s.data.ip_range && inCidr(dstIp, s.data.ip_range));
    if (subnet) { lines.push(`ROUTE   subnet route ${subnet.name} (${subnet.data.ip_range})`, 'DROP    no endpoint uses this IP address'); return res(false, 'no endpoint with that IP in the subnet'); }
    const route = c.list('vpc.routes').filter((r) => r.data.network === srcNet && r.data.dest_range && r.data.dest_range !== '0.0.0.0/0' && inCidr(dstIp, r.data.dest_range))
      .sort((a, b) => Number(b.data.dest_range.split('/')[1]) - Number(a.data.dest_range.split('/')[1]))[0];
    if (route) { lines.push(`ROUTE   ${route.name} -> ${route.data.next_hop} ${route.data.next_hop_value || ''}`.trim(), 'DELIVER peer network (not verifiable beyond this hop)'); return res(true, 'via static route'); }
    const routers = c.list('hybrid.routers').filter((r) => r.data.network === srcNet).map((r) => r.name);
    const peer = c.list('hybrid.bgppeers').find((p) => routers.includes(p.data.router) && (p.target_status || p.status) === 'ESTABLISHED');
    if (peer) { lines.push(`ROUTE   dynamic route learned by BGP (Cloud Router ${peer.data.router}, peer ${peer.name}, ASN ${peer.data.peer_asn})`, 'DELIVER on-premises network'); return res(true, 'via Cloud Router BGP (VPN / Interconnect)'); }
    lines.push('DROP    no matching route');
    return res(false, 'no route to destination (add HA VPN / Interconnect with Cloud Router, or a static route)');
  }
  if (src && dstNet !== srcNet) {
    const peering = c.list('vpc.peerings').find((p) => p.data.network === srcNet && p.data.peer_network === dstNet);
    if (!peering) { lines.push(`DROP    networks ${srcNet} and ${dstNet} are not connected`); return res(false, 'different VPC networks without peering'); }
    lines.push(`ROUTE   VPC peering ${peering.name}`);
  } else lines.push(`ROUTE   subnet route in network ${dstNet}`);
  if ((dst.target_status || dst.status) !== 'RUNNING') { lines.push(`DROP    destination VM is ${dst.status}`); return res(false, 'destination VM is not running'); }
  const ing = pick(fw.filter((f) => f.data.network === dstNet && f.data.direction === 'INGRESS' && portOk(f) && tagOk(f, dst) && (f.data.source_ranges || []).some((r) => inCidr(srcIp, r))));
  if (!ing) { lines.push('DROP    implied deny ingress rule (priority 65535)'); return res(false, 'no ingress firewall rule allows this traffic'); }
  if (ing.data.action === 'deny') { lines.push(`DROP    ingress firewall rule ${ing.name} (priority ${ing.data.priority})`); return res(false, `blocked by ingress rule ${ing.name}`); }
  lines.push(`ALLOW   ingress firewall rule ${ing.name} (priority ${ing.data.priority})`, `DELIVER VM ${dst.name}`);
  return res(true);
}

// ---------- Preparación de una estrategia de DR: comprueba que existen los recursos que la sostienen ----------
function drReadiness(d, c) {
  const out = []; const comps = d.components || [];
  const chk = (name, ok, okMsg, gapMsg) => { if (comps.includes(name)) out.push(`${ok ? 'OK  ' : 'GAP '} ${name}: ${ok ? okMsg : gapMsg}`); };
  const replica = c.list('sql.instances').find((s) => s.data.master_instance && s.data.region === d.dr_region);
  chk('Cloud SQL (cross-region replica)', !!replica, `replica ${replica?.name} in ${d.dr_region}`, `no Cloud SQL replica in ${d.dr_region} (action "Create cross-region read replica")`);
  const plans = c.list('gkebackup.plans').filter((p) => (p.target_status || p.status) === 'READY');
  chk('GKE (Backup for GKE)', plans.length > 0, `${plans.length} active backup plan(s)`, 'no active Backup for GKE plan');
  const sec = c.list('alloydb.clusters').find((x) => String(x.data.cluster_type).startsWith('SECONDARY'));
  chk('AlloyDB (secondary cluster)', !!sec, `secondary cluster ${sec?.name}`, 'no AlloyDB secondary cluster');
  const bk = c.list('storage.buckets').filter((b) => b.data.location_type && b.data.location_type !== 'Region');
  chk('Cloud Storage (dual/multi-region)', bk.length > 0, `${bk.length} dual/multi-region bucket(s)`, 'all buckets are regional');
  const sch = c.list('compute.resourcepolicies').filter((p) => p.data.policy_type === 'Snapshot schedule').length + c.list('backupdr.associations').length;
  chk('Compute Engine (Backup and DR / snapshot schedules)', sch > 0, `${sch} snapshot schedule(s) / protected resource(s)`, 'no snapshot schedules or Backup and DR protected resources');
  const links = c.list('hybrid.vpntunnels').length + c.list('hybrid.attachments').length;
  chk('Hybrid connectivity redundancy (2+ tunnels/attachments)', links >= 2, `${links} tunnels/attachments`, `${links} tunnel(s)/attachment(s): no redundancy`);
  const zones = c.list('netservices.dnszones').length;
  chk('DNS failover (Cloud DNS)', zones > 0, `${zones} managed zone(s)`, 'no Cloud DNS managed zone');
  if (d.primary_region === d.dr_region) out.push('GAP  DR region is the same as the primary region');
  if (d.strategy === 'Backup & restore (cold)' && Number(d.rto_minutes) < 240) out.push('GAP  RTO under 4 h is unrealistic with backup & restore: use pilot light or warm standby');
  if (d.strategy === 'Multi-site active/active' && Number(d.rpo_minutes) > 5) out.push('INFO active/active usually targets RPO close to 0');
  return { readiness: out.join('\n') || 'No components selected' };
}

const RUNTIMES = ['nodejs22', 'nodejs20', 'python313', 'python312', 'python311', 'go123', 'go122', 'java21', 'java17', 'ruby33', 'php83', 'dotnet8'];
const TIMEZONES = ['Etc/UTC', 'America/New_York', 'America/Chicago', 'America/Los_Angeles', 'America/Mexico_City', 'America/Bogota', 'America/Lima', 'America/Caracas', 'America/Santiago', 'America/Argentina/Buenos_Aires', 'America/Sao_Paulo', 'Europe/Madrid', 'Europe/London', 'Asia/Tokyo'];

// ---------- Ayudantes para definir campos ----------
function fld(id, en, es, type, o = {}) { return { id, label: L(en, es), type, ...o }; }
const txt = (id, en, es, o) => fld(id, en, es, 'text', o);
const area = (id, en, es, o) => fld(id, en, es, 'textarea', o);
const code = (id, en, es, o) => fld(id, en, es, 'code', o);
const num = (id, en, es, def, o) => fld(id, en, es, 'number', { def, ...o });
const sel = (id, en, es, options, o = {}) => fld(id, en, es, 'select', { options, def: options[0], ...o });
const multi = (id, en, es, options, o = {}) => fld(id, en, es, 'multi', { options, def: [], ...o });
const bool = (id, en, es, def = false, o) => fld(id, en, es, 'bool', { def, ...o });
const ref = (id, en, es, target, o) => fld(id, en, es, 'ref', { ref: target, ...o });
const list = (id, en, es, o) => fld(id, en, es, 'list', { def: [], ...o });
const pass = (id, en, es, o) => fld(id, en, es, 'password', o);
const LABELS = () => fld('labels', 'Labels', 'Etiquetas', 'kv', { def: {}, sec: 'adv', help: L('key=value pairs separated by commas', 'Pares clave=valor separados por comas') });
const DESC = () => area('description', 'Description', 'Descripción');
const region = (o) => sel('region', 'Region', 'Región', REGIONS, { col: true, imm: true, req: true, ...o });
const zone = (o) => sel('zone', 'Zone', 'Zona', ZONES, { col: true, imm: true, req: true, def: 'us-central1-a', ...o });
const network = (o) => ref('network', 'Network', 'Red', 'vpc.networks', { def: 'default', req: true, imm: true, ...o });
// Clave CMEK de Cloud KMS (solo visible si el cifrado elegido es CMEK)
const kmsKey = (dep = 'encryption', val = 'Customer-managed (CMEK)', o) => ref('kms_key', 'Cloud KMS key (CMEK)', 'Clave de Cloud KMS (CMEK)', 'kms.keys', { allowNone: true, showIf: [dep, val], ...o });
const machine = (id = 'machine_type', o) => sel(id, 'Machine type', 'Tipo de máquina', MACHINE_TYPES, { def: 'e2-medium', col: true, flag: id.replace(/_/g, '-'), ...o });

// ---------- Ayudantes para valores generados ----------
const R = {
  int: (a, b) => a + Math.floor(Math.random() * (b - a + 1)),
  hex: (n) => Array.from({ length: n }, () => '0123456789abcdef'[Math.floor(Math.random() * 16)]).join(''),
  alnum: (n) => Array.from({ length: n }, () => 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789'[Math.floor(Math.random() * 62)]).join(''),
  ipInt: () => `10.${R.int(0, 200)}.${R.int(0, 255)}.${R.int(2, 254)}`,
  ipExt: () => `${[34, 35, 104, 130, 136][R.int(0, 4)]}.${R.int(1, 254)}.${R.int(1, 254)}.${R.int(1, 254)}`,
  regionOf: (z) => (z || '').replace(/-[a-z]$/, ''),
};
const regionCode = (r) => ({ 'us-central1': 'uc', 'us-east1': 'ue', 'us-west1': 'uw', 'europe-west1': 'ew', 'southamerica-east1': 'rj' }[r] || 'an');
const out = (id, en, es, o) => ({ id, label: L(en, es), ...o });

// ---------- Acciones reutilizables ----------
const A = {
  start: (to = 'RUNNING', via = 'STAGING', from = ['TERMINATED', 'STOPPED', 'SUSPENDED']) => ({ id: 'start', label: L('Start / Resume', 'Iniciar / Reanudar'), icon: 'play_arrow', from, via, to }),
  stop: (to = 'TERMINATED', via = 'STOPPING', from = ['RUNNING']) => ({ id: 'stop', label: L('Stop', 'Detener'), icon: 'stop', from, via, to }),
  reset: () => ({ id: 'reset', label: L('Reset', 'Restablecer'), icon: 'restart_alt', from: ['RUNNING'], via: 'STOPPING', to: 'RUNNING' }),
  restart: (to = 'RUNNING') => ({ id: 'restart', label: L('Restart', 'Reiniciar'), icon: 'restart_alt', from: [to], via: 'MAINTENANCE', to }),
  disable: (from = ['ENABLED'], to = 'DISABLED') => ({ id: 'disable', label: L('Disable', 'Inhabilitar'), icon: 'block', from, to }),
  enable: (from = ['DISABLED'], to = 'ENABLED') => ({ id: 'enable', label: L('Enable', 'Habilitar'), icon: 'check_circle', from, to }),
  pause: (from = ['ENABLED', 'RUNNING'], to = 'PAUSED') => ({ id: 'pause', label: L('Pause', 'Pausar'), icon: 'pause', from, to }),
  resume: (to = 'ENABLED') => ({ id: 'resume', label: L('Resume', 'Reanudar'), icon: 'play_arrow', from: ['PAUSED'], to }),
};

// =====================================================================
//  CATEGORÍAS
// =====================================================================
export const CATEGORIES = [
  { id: 'compute', label: L('Compute', 'Computación') },
  { id: 'serverless', label: L('Serverless', 'Sin servidores') },
  { id: 'storage', label: L('Storage', 'Almacenamiento') },
  { id: 'databases', label: L('Databases', 'Bases de datos') },
  { id: 'analytics', label: L('Analytics', 'Analítica') },
  { id: 'ai', label: L('Artificial Intelligence', 'Inteligencia artificial') },
  { id: 'networking', label: L('Networking', 'Redes') },
  { id: 'security', label: L('Security & Identity', 'Seguridad e identidad') },
  { id: 'devops', label: L('CI/CD & Integration', 'CI/CD e integración') },
  { id: 'operations', label: L('Observability', 'Observabilidad') },
  { id: 'management', label: L('Management', 'Administración') },
];

// =====================================================================
//  SERVICIOS
// =====================================================================
export const SERVICES = [
  // ------------------------------------------------------------ COMPUTE ENGINE
  {
    id: 'compute', cat: 'compute', icon: 'computer', api: 'compute.googleapis.com', apiTitle: 'Compute Engine API',
    label: L('Compute Engine'), desc: L('Virtual machines running in Google\'s data centers', 'Máquinas virtuales que se ejecutan en los centros de datos de Google'),
    types: [
      {
        id: 'instances', label: L('VM instances', 'Instancias de VM'), singular: L('instance', 'instancia'), cli: 'compute instances',
        fields: [
          zone(),
          machine(),
          sel('provisioning_model', 'VM provisioning model', 'Modelo de aprovisionamiento', ['STANDARD', 'SPOT'], { sec: 'machine' }),
          sel('image', 'Boot disk image', 'Imagen del disco de arranque', IMAGES, { sec: 'disk', flag: 'image-family' }),
          sel('boot_disk_type', 'Boot disk type', 'Tipo de disco de arranque', DISK_TYPES, { sec: 'disk' }),
          num('boot_disk_size', 'Boot disk size (GB)', 'Tamaño del disco (GB)', 10, { min: 10, max: 65536, sec: 'disk' }),
          network({ sec: 'net' }),
          sel('external_ip', 'External IPv4 address', 'Dirección IPv4 externa', ['Ephemeral', 'None', 'Static'], { sec: 'net' }),
          list('tags', 'Network tags', 'Etiquetas de red', { sec: 'net' }),
          bool('allow_http', 'Allow HTTP traffic', 'Permitir tráfico HTTP', false, { sec: 'net' }),
          bool('allow_https', 'Allow HTTPS traffic', 'Permitir tráfico HTTPS', false, { sec: 'net' }),
          txt('service_account', 'Service account', 'Cuenta de servicio', { def: 'Compute Engine default service account', sec: 'security' }),
          bool('deletion_protection', 'Enable deletion protection', 'Habilitar protección contra eliminación', false, { sec: 'security' }),
          bool('shielded_vm', 'Shielded VM (Secure Boot)', 'VM protegida (Inicio seguro)', true, { sec: 'security' }),
          code('startup_script', 'Startup script', 'Secuencia de comandos de inicio', { sec: 'adv', def: '#! /bin/bash\napt-get update\n' }),
          bool('ops_agent', 'Install Ops Agent (logging and metrics)', 'Instalar el agente de operaciones (registros y métricas)', false, { sec: 'adv', flag: 'enable-ops-agent' }),
          ref('resource_policy', 'Instance schedule (resource policy)', 'Programación de instancia (política de recursos)', 'compute.resourcepolicies', { allowNone: true, onDelete: 'null', sec: 'adv', flag: 'resource-policies' }),
          LABELS(),
        ],
        outputs: [
          out('internal_ip', 'Internal IP', 'IP interna', { col: true }),
          out('external_ip_address', 'External IP', 'IP externa', { col: true }),
        ],
        auto: (d) => ({ internal_ip: R.ipInt(), external_ip_address: d.external_ip === 'None' ? '' : R.ipExt() }),
        status: { initial: 'RUNNING', via: 'PROVISIONING' },
        actions: [A.start(), A.stop(), A.reset(), { id: 'suspend', label: L('Suspend', 'Suspender'), icon: 'pause', from: ['RUNNING'], via: 'SUSPENDING', to: 'SUSPENDED' }],
        protect: 'deletion_protection',
        estimate: (d) => (MACHINE_PRICES[d.machine_type] || 25) * (d.provisioning_model === 'SPOT' ? 0.35 : 1) + (d.boot_disk_size || 10) * (DISK_PRICE[d.boot_disk_type] || 0.1),
      },
      {
        id: 'templates', label: L('Instance templates', 'Plantillas de instancia'), singular: L('instance template', 'plantilla de instancia'), cli: 'compute instance-templates',
        fields: [
          machine(), sel('image', 'Boot disk image', 'Imagen del disco', IMAGES, { col: true, flag: 'image-family' }),
          num('boot_disk_size', 'Boot disk size (GB)', 'Tamaño del disco (GB)', 10, { min: 10 }),
          network(), list('tags', 'Network tags', 'Etiquetas de red'), DESC(), LABELS(),
        ],
      },
      {
        id: 'groups', label: L('Instance groups', 'Grupos de instancias'), singular: L('instance group', 'grupo de instancias'), cli: 'compute instance-groups managed',
        fields: [
          sel('group_type', 'Type', 'Tipo', ['Managed (stateless)', 'Managed (stateful)', 'Unmanaged'], { col: true }),
          ref('template', 'Instance template', 'Plantilla de instancia', 'compute.templates', { req: true, col: true }),
          sel('location', 'Location', 'Ubicación', [...REGIONS, ...ZONES], { def: 'us-central1', col: true, imm: true, flag: 'region' }),
          num('size', 'Number of instances', 'Cantidad de instancias', 2, { min: 0, max: 1000, col: true }),
          bool('autoscaling', 'Autoscaling', 'Ajuste de escala automático', true),
          num('min_replicas', 'Minimum instances', 'Mínimo de instancias', 1, { min: 0, showIf: ['autoscaling', true] }),
          num('max_replicas', 'Maximum instances', 'Máximo de instancias', 10, { min: 1, showIf: ['autoscaling', true] }),
          num('cpu_target', 'Target CPU utilization (%)', 'Uso de CPU objetivo (%)', 60, { min: 10, max: 100, showIf: ['autoscaling', true] }),
          txt('health_check', 'Health check', 'Verificación de estado'),
        ],
        status: { initial: 'RUNNING', via: 'PROVISIONING' },
        estimate: (d) => (d.size || 0) * 24.46,
      },
      {
        id: 'disks', label: L('Disks', 'Discos'), singular: L('disk', 'disco'), cli: 'compute disks',
        fields: [
          zone(), sel('disk_type', 'Disk type', 'Tipo de disco', DISK_TYPES, { col: true, flag: 'type' }),
          num('size_gb', 'Size (GB)', 'Tamaño (GB)', 100, { min: 10, max: 65536, col: true, flag: 'size' }),
          sel('source_image', 'Source', 'Origen', ['Blank disk', ...IMAGES]),
          ref('attached_to', 'In use by', 'En uso por', 'compute.instances', { allowNone: true, onDelete: 'null', col: true }),
          sel('encryption', 'Encryption', 'Encriptación', ['Google-managed', 'Customer-managed (CMEK)', 'Customer-supplied (CSEK)']),
          kmsKey(),
          ref('snapshot_schedule', 'Snapshot schedule (resource policy)', 'Programación de instantáneas (política de recursos)', 'compute.resourcepolicies', { allowNone: true, onDelete: 'null', col: true, flag: 'resource-policies' }),
          sel('replication', 'Replication', 'Replicación', ['Zonal', 'Regional (synchronous, 2 zones)', 'Asynchronous (to another region)']),
          LABELS(),
        ],
        status: { initial: 'READY', via: 'CREATING' },
        estimate: (d) => (d.size_gb || 0) * (DISK_PRICE[d.disk_type] || 0.1) * (!d.replication || d.replication === 'Zonal' ? 1 : 2),
      },
      {
        id: 'snapshots', label: L('Snapshots', 'Instantáneas'), singular: L('snapshot', 'instantánea'), cli: 'compute snapshots',
        fields: [
          ref('source_disk', 'Source disk', 'Disco de origen', 'compute.disks', { req: true, col: true, imm: true, onDelete: 'null' }),
          sel('location', 'Location', 'Ubicación', [...MULTI_REGIONS.map(m => m.toLowerCase()), ...REGIONS], { col: true, flag: 'storage-location' }),
          sel('snapshot_type', 'Type', 'Tipo', ['STANDARD', 'ARCHIVE', 'INSTANT']), DESC(), LABELS(),
          txt('created_by_policy', 'Created by schedule', 'Creada por programación', { col: true, sec: 'adv' }),
        ],
        status: { initial: 'READY', via: 'CREATING' },
        actions: [{ id: 'restore', label: L('Create disk from snapshot', 'Crear disco desde la instantánea'), icon: 'settings_backup_restore', from: ['READY'],
          spawn: (r, c) => { const src = c.get('compute.disks', r.data.source_disk); return { type: 'compute.disks', name: `${r.name}-restored-${R.hex(4)}`.slice(0, 63), data: { zone: src?.data.zone || 'us-central1-a', disk_type: src?.data.disk_type || 'pd-balanced', size_gb: src?.data.size_gb || 100, source_image: 'Blank disk' } }; } }],
        estimate: (d) => (d.snapshot_type === 'ARCHIVE' ? 1.0 : 2.6),
      },
      {
        id: 'resourcepolicies', label: L('Snapshot & instance schedules', 'Programaciones de instantáneas e instancias'), singular: L('resource policy', 'política de recursos'), cli: 'compute resource-policies',
        fields: [
          region(),
          sel('policy_type', 'Policy type', 'Tipo de política', ['Snapshot schedule', 'Instance schedule', 'Group placement'], { col: true, imm: true }),
          sel('frequency', 'Schedule frequency', 'Frecuencia', ['daily', 'hourly', 'weekly'], { col: true, showIf: ['policy_type', 'Snapshot schedule'], flag: 'schedule-frequency' }),
          txt('start_time', 'Start time (UTC, HH:00)', 'Hora de inicio (UTC, HH:00)', { def: '03:00', pattern: '^\\d{2}:00$', showIf: ['policy_type', 'Snapshot schedule'] }),
          num('max_retention_days', 'Auto-delete snapshots after (days)', 'Eliminar instantáneas tras (días)', 14, { min: 1, max: 65536, col: true, showIf: ['policy_type', 'Snapshot schedule'] }),
          sel('on_source_disk_delete', 'Deletion rule', 'Regla de eliminación', ['keep-auto-snapshots', 'apply-retention-policy'], { showIf: ['policy_type', 'Snapshot schedule'] }),
          sel('storage_location', 'Snapshot location', 'Ubicación de las instantáneas', ['Multi-regional (default)', ...REGIONS], { showIf: ['policy_type', 'Snapshot schedule'] }),
          bool('guest_flush', 'Application consistent (guest flush / VSS)', 'Coherente con la aplicación (guest flush / VSS)', false, { showIf: ['policy_type', 'Snapshot schedule'] }),
          txt('vm_start_schedule', 'VM start (cron)', 'Inicio de VM (cron)', { def: '0 8 * * 1-5', showIf: ['policy_type', 'Instance schedule'] }),
          txt('vm_stop_schedule', 'VM stop (cron)', 'Parada de VM (cron)', { def: '0 20 * * 1-5', showIf: ['policy_type', 'Instance schedule'] }),
          sel('timezone', 'Time zone', 'Zona horaria', TIMEZONES, { showIf: ['policy_type', 'Instance schedule'] }),
          num('vm_count', 'VM count (placement)', 'Número de VM (colocación)', 2, { min: 2, max: 22, showIf: ['policy_type', 'Group placement'] }),
          sel('collocation', 'Collocation', 'Colocación', ['SPREAD (availability domains)', 'COLLOCATED (low latency)'], { showIf: ['policy_type', 'Group placement'] }),
          DESC(),
        ],
        status: { initial: 'READY' },
        actions: [{ id: 'run-now', label: L('Take snapshots now', 'Tomar instantáneas ahora'), icon: 'photo_camera', from: ['READY'],
          spawn: (r, c) => { const d = c.list('compute.disks').find((x) => x.data.snapshot_schedule === r.name); return d ? { type: 'compute.snapshots', name: `${d.name}-${R.hex(8)}`, data: { source_disk: d.name, created_by_policy: r.name } } : null; } }],
      },
      {
        id: 'images', label: L('Images', 'Imágenes'), singular: L('image', 'imagen'), cli: 'compute images',
        fields: [
          sel('source_type', 'Source', 'Origen', ['Disk', 'Snapshot', 'Cloud Storage file', 'Virtual disk (VMDK, VHD)']),
          ref('source_disk', 'Source disk', 'Disco de origen', 'compute.disks', { allowNone: true, onDelete: 'null', showIf: ['source_type', 'Disk'] }),
          txt('family', 'Family', 'Familia', { col: true }),
          sel('location', 'Location', 'Ubicación', ['Multi-regional', 'Regional'], { col: true }), DESC(), LABELS(),
        ],
        status: { initial: 'READY', via: 'PENDING' },
      },
    ],
  },
  // ------------------------------------------------------------ GKE
  {
    id: 'gke', cat: 'compute', icon: 'view_in_ar', api: 'container.googleapis.com', apiTitle: 'Kubernetes Engine API',
    label: L('Kubernetes Engine'), desc: L('Managed Kubernetes clusters', 'Clústeres de Kubernetes administrados'),
    types: [
      {
        id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('cluster', 'clúster'), cli: 'container clusters',
        fields: [
          sel('mode', 'Mode', 'Modo', ['Autopilot', 'Standard'], { col: true, imm: true }),
          sel('location', 'Location', 'Ubicación', [...REGIONS, ...ZONES], { def: 'us-central1', col: true, imm: true, flag: 'region' }),
          sel('release_channel', 'Release channel', 'Canal de versiones', ['regular', 'rapid', 'stable', 'extended']),
          sel('version', 'Control plane version', 'Versión del plano de control', GKE_VERSIONS, { col: true, flag: 'cluster-version' }),
          num('num_nodes', 'Number of nodes', 'Cantidad de nodos', 3, { min: 0, max: 1000, showIf: ['mode', 'Standard'], col: true }),
          machine('machine_type', { showIf: ['mode', 'Standard'], col: false }),
          network(),
          bool('private_cluster', 'Private cluster', 'Clúster privado'),
          bool('workload_identity', 'Workload Identity', 'Workload Identity', true),
          sel('dataplane', 'Dataplane', 'Plano de datos', ['Dataplane V2 (eBPF)', 'Legacy (kube-proxy + Calico)'], { sec: 'net', flag: 'datapath-provider' }),
          bool('network_policy', 'Enforce Kubernetes NetworkPolicy', 'Aplicar NetworkPolicy de Kubernetes', true, { sec: 'net', flag: 'enable-network-policy' }),
          sel('gateway_api', 'Gateway API', 'Gateway API', ['standard', 'disabled'], { sec: 'net', flag: 'gateway-api' }),
          sel('maintenance_window', 'Maintenance window', 'Período de mantenimiento', ['Any time', 'Sat-Sun 02:00-06:00 UTC', 'Mon-Fri 01:00-05:00 UTC', 'Daily 03:00-07:00 UTC'], { sec: 'adv', flag: 'maintenance-window' }),
          list('maintenance_exclusions', 'Maintenance exclusions (name:start/end)', 'Exclusiones de mantenimiento (nombre:inicio/fin)', { sec: 'adv', flag: 'add-maintenance-exclusion-name' }),
          sel('binauthz', 'Binary Authorization', 'Autorización binaria', ['DISABLED', 'PROJECT_SINGLETON_POLICY_ENFORCE'], { sec: 'security', flag: 'binauthz-evaluation-mode' }),
          bool('shielded_nodes', 'Shielded GKE nodes', 'Nodos de GKE protegidos', true, { sec: 'security', flag: 'enable-shielded-nodes' }),
          sel('secrets_encryption', 'Application-layer secrets encryption', 'Encriptación de secretos en la capa de aplicación', ['Google-managed', 'Customer-managed (CMEK)'], { sec: 'security' }),
          kmsKey('secrets_encryption', 'Customer-managed (CMEK)', { sec: 'security', flag: 'database-encryption-key' }),
          bool('security_posture', 'Security posture & workload vulnerability scanning', 'Postura de seguridad y análisis de vulnerabilidades', true, { sec: 'security', flag: 'enable-workload-vulnerability-scanning' }),
          bool('managed_prometheus', 'Managed Service for Prometheus', 'Servicio administrado para Prometheus', true, { sec: 'adv', flag: 'enable-managed-prometheus' }),
          bool('backup_agent', 'Backup for GKE agent', 'Agente de Copia de seguridad para GKE', false, { sec: 'adv', flag: 'enable-backup-restore' }),
          bool('filestore_csi', 'Filestore CSI driver', 'Controlador CSI de Filestore', false, { sec: 'adv', flag: 'enable-filestore-csi-driver' }),
          LABELS(),
        ],
        outputs: [out('endpoint', 'Endpoint', 'Extremo', { col: true }), out('node_version', 'Node version', 'Versión de los nodos'), out('workload_pool', 'Workload pool', 'Grupo de cargas de trabajo')],
        auto: (d, c) => ({ endpoint: R.ipExt(), node_version: d.version, workload_pool: d.workload_identity ? `${c.project}.svc.id.goog` : '' }),
        status: { initial: 'RUNNING', via: 'PROVISIONING', delay: 6000 },
        actions: [
          { id: 'upgrade', label: L('Upgrade control plane', 'Actualizar el plano de control'), icon: 'autorenew', from: ['RUNNING'], via: 'RECONCILING', to: 'RUNNING', delay: 6000, apply: (d) => ({ version: nextGke(d.version) }) },
          { id: 'upgrade-nodes', label: L('Upgrade nodes to control plane version', 'Actualizar nodos a la versión del plano de control'), icon: 'autorenew', from: ['RUNNING'], via: 'RECONCILING', to: 'RUNNING', delay: 6000, apply: (d) => ({ node_version: d.version }) },
          { id: 'rotate-credentials', label: L('Rotate credentials (CA)', 'Rotar credenciales (CA)'), icon: 'key', from: ['RUNNING'], via: 'RECONCILING', to: 'RUNNING', inc: 'credential_rotations' },
        ],
        estimate: (d) => 73 + (d.mode === 'Standard' ? (d.num_nodes || 0) * (MACHINE_PRICES[d.machine_type] || 24) : 90),
      },
      {
        id: 'nodepools', label: L('Node pools', 'Grupos de nodos'), singular: L('node pool', 'grupo de nodos'), cli: 'container node-pools',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          machine('machine_type', { def: 'e2-standard-4' }),
          num('num_nodes', 'Number of nodes (per zone)', 'Cantidad de nodos (por zona)', 3, { min: 0, max: 1000, col: true }),
          bool('autoscaling', 'Enable cluster autoscaler', 'Habilitar el escalador automático', false, { flag: 'enable-autoscaling' }),
          num('min_nodes', 'Minimum nodes', 'Nodos mínimos', 1, { min: 0, showIf: ['autoscaling', true] }),
          num('max_nodes', 'Maximum nodes', 'Nodos máximos', 5, { min: 1, showIf: ['autoscaling', true] }),
          bool('spot', 'Spot VMs', 'VM Spot', false, { col: true }),
          sel('image_type', 'Image type', 'Tipo de imagen', ['COS_CONTAINERD', 'UBUNTU_CONTAINERD', 'WINDOWS_LTSC_CONTAINERD']),
          sel('disk_type', 'Boot disk type', 'Tipo de disco de arranque', DISK_TYPES),
          num('disk_size', 'Boot disk size (GB)', 'Tamaño del disco (GB)', 100, { min: 10 }),
          sel('node_version', 'Node version', 'Versión de los nodos', GKE_VERSIONS, { col: true }),
          fld('node_labels', 'Kubernetes labels', 'Etiquetas de Kubernetes', 'kv', { def: {} }),
          list('node_taints', 'Taints (key=value:NoSchedule)', 'Taints (clave=valor:NoSchedule)'),
          bool('auto_upgrade', 'Auto-upgrade', 'Actualización automática', true, { flag: 'enable-autoupgrade' }),
          bool('auto_repair', 'Auto-repair', 'Reparación automática', true, { flag: 'enable-autorepair' }),
          sel('upgrade_strategy', 'Upgrade strategy', 'Estrategia de actualización', ['SURGE', 'BLUE_GREEN'], { col: true }),
          num('max_surge', 'Max surge', 'Aumento máximo (max surge)', 1, { min: 0, showIf: ['upgrade_strategy', 'SURGE'], flag: 'max-surge-upgrade' }),
          num('max_unavailable', 'Max unavailable', 'Máximo no disponible', 0, { min: 0, showIf: ['upgrade_strategy', 'SURGE'], flag: 'max-unavailable-upgrade' }),
          txt('service_account', 'Service account', 'Cuenta de servicio', { def: 'default' }),
          txt('previous_version', 'Previous version (rollback)', 'Versión anterior (reversión)', { sec: 'adv' }),
        ],
        scope: (d) => d.cluster,
        status: { initial: 'RUNNING', via: 'PROVISIONING', delay: 5000 },
        actions: [
          { id: 'upgrade', label: L('Upgrade nodes', 'Actualizar nodos'), icon: 'autorenew', from: ['RUNNING'], via: 'RECONCILING', to: 'RUNNING', delay: 6000, apply: (d, c) => ({ previous_version: d.node_version, node_version: c.get('gke.clusters', d.cluster)?.data.version || nextGke(d.node_version) }) },
          { id: 'rollback', label: L('Roll back upgrade', 'Revertir actualización'), icon: 'replay', from: ['RUNNING'], via: 'RECONCILING', to: 'RUNNING', apply: (d) => (d.previous_version ? { node_version: d.previous_version, previous_version: '' } : {}) },
        ],
        estimate: (d) => (d.num_nodes || 0) * (MACHINE_PRICES[d.machine_type] || 97) * (d.spot ? 0.35 : 1) + (d.num_nodes || 0) * (d.disk_size || 100) * (DISK_PRICE[d.disk_type] || 0.1),
      },
      {
        id: 'workloads', label: L('Workloads', 'Cargas de trabajo'), singular: L('workload', 'carga de trabajo'),
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', col: true }),
          sel('kind', 'Type', 'Tipo', ['Deployment', 'StatefulSet', 'DaemonSet', 'Job', 'CronJob'], { col: true }),
          txt('image', 'Container image', 'Imagen de contenedor', { req: true, def: 'nginx:latest' }),
          num('replicas', 'Replicas', 'Réplicas', 3, { min: 0, col: true }),
          fld('env', 'Environment variables', 'Variables de entorno', 'kv', { def: {} }),
          code('manifest', 'YAML manifest (optional)', 'Manifiesto YAML (opcional)'),
        ],
        scope: (d) => `${d.cluster}/${d.namespace}`,
        status: { initial: 'OK', via: 'PENDING' },
      },
      {
        id: 'services', label: L('Services & Ingress', 'Servicios e Ingress'), singular: L('service', 'servicio'),
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', col: true }),
          sel('service_type', 'Type', 'Tipo', ['ClusterIP', 'NodePort', 'LoadBalancer', 'Ingress'], { col: true }),
          txt('selector', 'Selector', 'Selector', { def: 'app=web' }),
          num('port', 'Port', 'Puerto', 80, { min: 1, max: 65535 }), num('target_port', 'Target port', 'Puerto de destino', 8080, { min: 1, max: 65535 }),
        ],
        outputs: [out('endpoints', 'Endpoints', 'Extremos', { col: true })],
        auto: (d) => ({ endpoints: d.service_type === 'ClusterIP' ? R.ipInt() : `${R.ipExt()}:${d.port}` }),
        scope: (d) => `${d.cluster}/${d.namespace}`,
        status: { initial: 'OK', via: 'CREATING' },
      },
      {
        id: 'gateways', label: L('Gateways (Gateway API)', 'Gateways (Gateway API)'), singular: L('gateway', 'gateway'),
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', col: true }),
          sel('gateway_class', 'GatewayClass', 'GatewayClass', ['gke-l7-global-external-managed', 'gke-l7-regional-external-managed', 'gke-l7-rilb', 'gke-l7-gxlb', 'gke-l7-global-external-managed-mc'], { col: true }),
          list('listeners', 'Listeners (PROTOCOL:port)', 'Listeners (PROTOCOLO:puerto)', { def: ['HTTPS:443', 'HTTP:80'] }),
          txt('certificate_map', 'Certificate Manager map (annotation)', 'Mapa de Certificate Manager (anotación)'),
          list('http_routes', 'HTTPRoutes (host/path -> service:port weight)', 'HTTPRoutes (host/ruta -> servicio:puerto peso)', { def: ['store.example.com/ -> store-v1:8080 90', 'store.example.com/ -> store-v2:8080 10'] }),
          ref('security_policy', 'Cloud Armor policy (GCPBackendPolicy)', 'Política de Cloud Armor (GCPBackendPolicy)', 'netservices.armor', { allowNone: true, onDelete: 'null' }),
        ],
        outputs: [out('address', 'Address', 'Dirección', { col: true })],
        auto: (d) => ({ address: /rilb/.test(d.gateway_class) ? R.ipInt() : R.ipExt() }),
        scope: (d) => `${d.cluster}/${d.namespace}`,
        status: { initial: 'PROGRAMMED', via: 'PENDING', delay: 6000 },
        estimate: () => 18.26,
      },
      {
        id: 'netpolicies', label: L('Network policies', 'Políticas de red'), singular: L('NetworkPolicy', 'NetworkPolicy'),
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', col: true }),
          txt('pod_selector', 'Pod selector (empty = all pods)', 'Selector de pods (vacío = todos)', { def: 'app=go-orders', col: true }),
          multi('policy_types', 'Policy types', 'Tipos de política', ['Ingress', 'Egress'], { def: ['Ingress'], col: true }),
          list('ingress_from', 'Ingress from (podSelector: / namespaceSelector: / ipBlock:)', 'Ingress desde (podSelector: / namespaceSelector: / ipBlock:)', { def: ['namespaceSelector: name=ingress-nginx', 'podSelector: app=frontend'] }),
          list('egress_to', 'Egress to', 'Egress hacia'),
          list('ports', 'Ports (PROTOCOL:port)', 'Puertos (PROTOCOLO:puerto)', { def: ['TCP:8080'] }),
          code('manifest', 'YAML manifest (optional)', 'Manifiesto YAML (opcional)', { def: 'apiVersion: networking.k8s.io/v1\nkind: NetworkPolicy\nmetadata:\n  name: default-deny-ingress\nspec:\n  podSelector: {}\n  policyTypes: [Ingress]\n' }),
        ],
        scope: (d) => `${d.cluster}/${d.namespace}`,
        status: { initial: 'OK' },
      },
      {
        id: 'storageclasses', label: L('Storage classes', 'Clases de almacenamiento'), singular: L('StorageClass', 'StorageClass'), namePattern: '^[a-z0-9]([-a-z0-9.]{0,61}[a-z0-9])?$',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          sel('provisioner', 'Provisioner (CSI driver)', 'Aprovisionador (controlador CSI)', ['pd.csi.storage.gke.io', 'filestore.csi.storage.gke.io', 'gcsfuse.csi.storage.gke.io', 'parallelstore.csi.storage.gke.io'], { col: true, imm: true }),
          sel('disk_type', 'Disk type (parameters.type)', 'Tipo de disco (parameters.type)', [...DISK_TYPES, 'standard (Filestore)', 'premium-rwx (Filestore)', 'enterprise (Filestore)'], { col: true }),
          sel('replication', 'Replication', 'Replicación', ['none (zonal)', 'regional-pd']),
          sel('reclaim_policy', 'Reclaim policy', 'Política de recuperación', ['Delete', 'Retain'], { col: true }),
          sel('binding_mode', 'Volume binding mode', 'Modo de vinculación', ['WaitForFirstConsumer', 'Immediate']),
          bool('allow_expansion', 'Allow volume expansion', 'Permitir ampliar volúmenes', true),
          bool('default_class', 'Default class', 'Clase predeterminada', false, { col: true }),
        ],
        scope: (d) => d.cluster,
      },
      {
        id: 'pvcs', label: L('Persistent volume claims', 'Reclamaciones de volumen persistente'), singular: L('PersistentVolumeClaim', 'PersistentVolumeClaim'),
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', col: true }),
          txt('storage_class', 'StorageClass', 'StorageClass', { def: 'standard-rwo', col: true }),
          sel('access_mode', 'Access mode', 'Modo de acceso', ['ReadWriteOnce', 'ReadWriteOncePod', 'ReadOnlyMany', 'ReadWriteMany'], { col: true }),
          num('size_gi', 'Capacity (Gi)', 'Capacidad (Gi)', 10, { min: 1, col: true }),
          txt('used_by', 'Used by (pod / StatefulSet)', 'Usado por (pod / StatefulSet)'),
        ],
        outputs: [out('volume', 'Volume (PV)', 'Volumen (PV)', { col: true })],
        auto: () => ({ volume: `pvc-${R.hex(8)}-${R.hex(4)}-${R.hex(4)}-${R.hex(12)}` }),
        scope: (d) => `${d.cluster}/${d.namespace}`,
        status: { initial: 'Bound', via: 'Pending' },
        actions: [{ id: 'expand', label: L('Expand +10Gi', 'Ampliar +10Gi'), icon: 'add', from: ['Bound'], via: 'Resizing', to: 'Bound', apply: (d) => ({ size_gi: (Number(d.size_gi) || 0) + 10 }) },
          { id: 'snapshot', label: L('Take VolumeSnapshot', 'Crear VolumeSnapshot'), icon: 'photo_camera', from: ['Bound'], inc: 'volume_snapshots' }],
        estimate: (d) => (d.size_gi || 0) * (/premium|ssd/.test(d.storage_class) ? 0.17 : 0.1),
      },
      {
        id: 'podmonitorings', label: L('PodMonitorings (Prometheus)', 'PodMonitorings (Prometheus)'), singular: L('PodMonitoring', 'PodMonitoring'),
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', col: true }),
          sel('kind', 'Kind', 'Tipo', ['PodMonitoring', 'ClusterPodMonitoring', 'ClusterNodeMonitoring'], { col: true }),
          txt('selector', 'Selector (matchLabels)', 'Selector (matchLabels)', { def: 'app=go-orders', col: true }),
          txt('port', 'Port name', 'Nombre del puerto', { def: 'metrics' }),
          txt('path', 'Path', 'Ruta', { def: '/metrics' }),
          sel('interval', 'Scrape interval', 'Intervalo de recogida', ['30s', '15s', '60s', '5s']),
        ],
        scope: (d) => `${d.cluster}/${d.namespace}`,
        status: { initial: 'OK' },
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD RUN
  {
    id: 'run', cat: 'serverless', icon: 'rocket_launch', api: 'run.googleapis.com', apiTitle: 'Cloud Run Admin API',
    label: L('Cloud Run'), desc: L('Fully managed serverless containers', 'Contenedores sin servidores completamente administrados'),
    types: [
      {
        id: 'services', label: L('Services', 'Servicios'), singular: L('service', 'servicio'), cli: 'run services', createVerb: 'deploy',
        fields: [
          txt('image', 'Container image URL', 'URL de imagen de contenedor', { req: true, def: 'us-docker.pkg.dev/cloudrun/container/hello', col: true }),
          region(),
          sel('billing', 'Billing', 'Facturación', ['Request-based', 'Instance-based']),
          bool('allow_unauthenticated', 'Allow unauthenticated invocations', 'Permitir invocaciones sin autenticar', true, { col: true }),
          sel('ingress', 'Ingress', 'Entrada', ['all', 'internal', 'internal-and-cloud-load-balancing']),
          sel('cpu', 'CPU', 'CPU', ['1', '2', '4', '8'], { sec: 'container' }),
          sel('memory', 'Memory', 'Memoria', ['512Mi', '1Gi', '2Gi', '4Gi', '8Gi', '16Gi'], { sec: 'container' }),
          num('port', 'Container port', 'Puerto del contenedor', 8080, { min: 1, max: 65535, sec: 'container' }),
          num('concurrency', 'Max concurrent requests per instance', 'Solicitudes simultáneas por instancia', 80, { min: 1, max: 1000, sec: 'container' }),
          num('timeout', 'Request timeout (s)', 'Tiempo de espera (s)', 300, { min: 1, max: 3600, sec: 'container' }),
          num('min_instances', 'Minimum instances', 'Instancias mínimas', 0, { min: 0, sec: 'container' }),
          num('max_instances', 'Maximum instances', 'Instancias máximas', 100, { min: 1, sec: 'container' }),
          fld('env_vars', 'Environment variables', 'Variables de entorno', 'kv', { def: {}, sec: 'container', flag: 'set-env-vars' }),
          LABELS(),
        ],
        outputs: [out('url', 'URL', 'URL', { col: true, link: true }), out('revision', 'Latest revision', 'Última revisión')],
        auto: (d, c) => ({ url: `https://${d.__name}-${c.projectNumber}.${d.region}.run.app`, revision: `${d.__name}-00001-${R.alnum(3).toLowerCase()}` }),
        status: { initial: 'Ready', via: 'Deploying' },
        estimate: (d) => (d.min_instances || 0) * 35 * Number(d.cpu || 1),
      },
      {
        id: 'jobs', label: L('Jobs', 'Trabajos'), singular: L('job', 'trabajo'), cli: 'run jobs',
        fields: [
          txt('image', 'Container image URL', 'URL de imagen de contenedor', { req: true, def: 'us-docker.pkg.dev/cloudrun/container/job', col: true }),
          region(),
          num('tasks', 'Number of tasks', 'Cantidad de tareas', 1, { min: 1, max: 10000 }),
          num('parallelism', 'Parallelism', 'Paralelismo', 0, { min: 0 }),
          num('max_retries', 'Max retries per task', 'Reintentos máximos', 3, { min: 0, max: 10 }),
          num('task_timeout', 'Task timeout (s)', 'Tiempo de espera de la tarea (s)', 600, { min: 1 }),
          sel('memory', 'Memory', 'Memoria', ['512Mi', '1Gi', '2Gi', '4Gi']),
          sel('schedule', 'Execute', 'Ejecutar', ['Manually', 'On a schedule (Cloud Scheduler)']),
        ],
        status: { initial: 'Ready', via: 'Creating' },
        actions: [{ id: 'execute', label: L('Execute', 'Ejecutar'), icon: 'play_arrow', via: 'Running', to: 'Succeeded', delay: 5000 }],
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD FUNCTIONS
  {
    id: 'functions', cat: 'serverless', icon: 'function', api: 'cloudfunctions.googleapis.com', apiTitle: 'Cloud Functions API',
    label: L('Cloud Run functions', 'Funciones de Cloud Run'), desc: L('Event-driven serverless functions', 'Funciones sin servidores controladas por eventos'),
    types: [
      {
        id: 'functions', label: L('Functions', 'Funciones'), singular: L('function', 'función'), cli: 'functions', createVerb: 'deploy',
        fields: [
          sel('environment', 'Environment', 'Entorno', ['2nd gen', '1st gen'], { col: true, imm: true, flag: 'gen' }),
          region(),
          sel('runtime', 'Runtime', 'Entorno de ejecución', RUNTIMES, { col: true, req: true }),
          txt('entry_point', 'Entry point', 'Punto de entrada', { def: 'helloHttp', req: true }),
          sel('trigger', 'Trigger type', 'Tipo de activador', ['HTTPS', 'Cloud Pub/Sub', 'Cloud Storage', 'Firestore', 'Eventarc'], { col: true, flag: 'trigger-type' }),
          ref('trigger_topic', 'Pub/Sub topic', 'Tema de Pub/Sub', 'pubsub.topics', { showIf: ['trigger', 'Cloud Pub/Sub'], onDelete: 'null', allowNone: true }),
          ref('trigger_bucket', 'Bucket', 'Bucket', 'storage.buckets', { showIf: ['trigger', 'Cloud Storage'], onDelete: 'null', allowNone: true }),
          bool('allow_unauthenticated', 'Allow unauthenticated invocations', 'Permitir invocaciones sin autenticar', false, { showIf: ['trigger', 'HTTPS'] }),
          sel('memory', 'Memory allocated', 'Memoria asignada', ['256Mi', '128Mi', '512Mi', '1Gi', '2Gi', '4Gi', '8Gi'], { sec: 'runtime' }),
          num('timeout', 'Timeout (s)', 'Tiempo de espera (s)', 60, { min: 1, max: 3600, sec: 'runtime' }),
          num('max_instances', 'Maximum instances', 'Instancias máximas', 100, { min: 1, sec: 'runtime' }),
          fld('env_vars', 'Runtime environment variables', 'Variables de entorno', 'kv', { def: {}, sec: 'runtime', flag: 'set-env-vars' }),
          code('source', 'Source code', 'Código fuente', { def: "const functions = require('@google-cloud/functions-framework');\n\nfunctions.http('helloHttp', (req, res) => {\n  res.send(`Hello ${req.query.name || req.body.name || 'World'}!`);\n});\n" }),
        ],
        outputs: [out('url', 'URL', 'URL', { col: true, link: true })],
        auto: (d, c) => ({ url: d.trigger === 'HTTPS' ? `https://${d.region}-${c.project}.cloudfunctions.net/${d.__name}` : '' }),
        status: { initial: 'ACTIVE', via: 'DEPLOYING', delay: 5000 },
        estimate: () => 0.4,
      },
    ],
  },
  // ------------------------------------------------------------ APP ENGINE
  {
    id: 'appengine', cat: 'serverless', icon: 'apps', api: 'appengine.googleapis.com', apiTitle: 'App Engine Admin API',
    label: L('App Engine'), desc: L('Platform as a service for web apps', 'Plataforma como servicio para aplicaciones web'),
    types: [
      {
        id: 'services', label: L('Services', 'Servicios'), singular: L('service', 'servicio'), cli: 'app services', createVerb: 'deploy',
        fields: [
          sel('environment', 'Environment', 'Entorno', ['standard', 'flexible'], { col: true, imm: true }),
          sel('runtime', 'Runtime', 'Entorno de ejecución', RUNTIMES, { col: true }),
          txt('version', 'Version', 'Versión', { def: '20260101t120000', col: true }),
          num('traffic_split', 'Traffic allocation (%)', 'Asignación de tráfico (%)', 100, { min: 0, max: 100 }),
          sel('instance_class', 'Instance class', 'Clase de instancia', ['F1', 'F2', 'F4', 'F4_1G', 'B1', 'B2', 'B4']),
          sel('scaling', 'Scaling', 'Escalamiento', ['automatic', 'basic', 'manual']),
          code('app_yaml', 'app.yaml', 'app.yaml', { def: 'runtime: python312\nentrypoint: gunicorn -b :$PORT main:app\n' }),
        ],
        outputs: [out('url', 'URL', 'URL', { link: true, col: true })],
        auto: (d, c) => ({ url: d.__name === 'default' ? `https://${c.project}.uc.r.appspot.com` : `https://${d.__name}-dot-${c.project}.uc.r.appspot.com` }),
        status: { initial: 'SERVING', via: 'DEPLOYING' },
        actions: [{ id: 'stop', label: L('Stop', 'Detener'), icon: 'stop', from: ['SERVING'], to: 'STOPPED' }, { id: 'start', label: L('Start', 'Iniciar'), icon: 'play_arrow', from: ['STOPPED'], to: 'SERVING' }],
        estimate: () => 18,
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD STORAGE
  {
    id: 'storage', cat: 'storage', icon: 'inventory_2', api: 'storage.googleapis.com', apiTitle: 'Cloud Storage API',
    label: L('Cloud Storage'), desc: L('Object storage for any amount of data', 'Almacenamiento de objetos para cualquier cantidad de datos'),
    types: [
      {
        id: 'buckets', label: L('Buckets', 'Buckets'), singular: L('bucket', 'bucket'), cli: 'storage buckets',
        namePattern: '^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$', globalName: true,
        nameHelp: L('Globally unique. Lowercase letters, numbers, dashes, underscores and dots.', 'Único a nivel global. Minúsculas, números, guiones, guiones bajos y puntos.'),
        fields: [
          sel('location_type', 'Location type', 'Tipo de ubicación', ['Multi-region', 'Dual-region', 'Region'], { col: true }),
          sel('location', 'Location', 'Ubicación', [...MULTI_REGIONS, 'NAM4', 'EUR4', ...REGIONS.map(r => r.toUpperCase())], { col: true, imm: true, req: true }),
          sel('storage_class', 'Default storage class', 'Clase de almacenamiento predeterminada', ['STANDARD', 'NEARLINE', 'COLDLINE', 'ARCHIVE', 'Autoclass'], { col: true, flag: 'default-storage-class' }),
          sel('access_control', 'Access control', 'Control de acceso', ['Uniform', 'Fine-grained'], { col: true, sec: 'access' }),
          bool('public_access_prevention', 'Enforce public access prevention', 'Aplicar prevención de acceso público', true, { sec: 'access', col: true }),
          bool('versioning', 'Object versioning', 'Control de versiones de objetos', false, { sec: 'protection' }),
          num('soft_delete_days', 'Soft delete retention (days)', 'Retención de eliminación no definitiva (días)', 7, { min: 0, max: 90, sec: 'protection' }),
          num('retention_days', 'Retention policy (days, 0 = none)', 'Política de retención (días, 0 = ninguna)', 0, { min: 0, sec: 'protection' }),
          sel('encryption', 'Data encryption', 'Encriptación de datos', ['Google-managed', 'Customer-managed (CMEK)'], { sec: 'protection' }),
          kmsKey('encryption', 'Customer-managed (CMEK)', { sec: 'protection', flag: 'default-encryption-key' }),
          bool('retention_lock', 'Lock retention policy (WORM)', 'Bloquear la política de retención (WORM)', false, { sec: 'protection' }),
          sel('rpo', 'Replication (dual/multi-region)', 'Replicación (doble / multirregión)', ['DEFAULT (RPO ~12h)', 'ASYNC_TURBO (RPO 15 min)'], { sec: 'protection', flag: 'recovery-point-objective' }),
          list('lifecycle_rules', 'Lifecycle rules (ACTION condition)', 'Reglas de ciclo de vida (ACCIÓN condición)', { sec: 'protection', def: [], help: L('E.g. SetStorageClass:NEARLINE age>30, Delete age>365, Delete numNewerVersions>3', 'Ej. SetStorageClass:NEARLINE age>30, Delete age>365, Delete numNewerVersions>3') }),
          LABELS(),
        ],
        outputs: [out('gsutil_uri', 'gsutil URI', 'URI de gsutil')],
        auto: (d) => ({ gsutil_uri: `gs://${d.__name}` }),
        actions: [{ id: 'lock-retention', label: L('Lock retention policy', 'Bloquear retención'), icon: 'lock', set: { retention_lock: true } }],
        estimate: (d) => 0.5 * (d.location_type === 'Dual-region' ? 1.8 : d.location_type === 'Multi-region' ? 1.3 : 1) * (String(d.rpo).startsWith('ASYNC') ? 1.4 : 1),
      },
      {
        id: 'objects', label: L('Objects', 'Objetos'), singular: L('object', 'objeto'), cli: 'storage objects', createVerb: 'cp',
        namePattern: '^[^\\s#\\[\\]*?][^#\\[\\]*?]{0,1023}$', nameLabel: L('Object name (path)', 'Nombre del objeto (ruta)'),
        nameHelp: L('Example: images/photo.png', 'Ejemplo: imagenes/foto.png'),
        fields: [
          ref('bucket', 'Bucket', 'Bucket', 'storage.buckets', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('content_type', 'Content type', 'Tipo de contenido', ['text/plain', 'application/json', 'text/html', 'text/csv', 'image/png', 'image/jpeg', 'application/pdf', 'video/mp4', 'application/octet-stream'], { col: true }),
          sel('storage_class', 'Storage class', 'Clase de almacenamiento', ['STANDARD', 'NEARLINE', 'COLDLINE', 'ARCHIVE'], { col: true }),
          num('size_kb', 'Size (KB)', 'Tamaño (KB)', 1, { min: 0, col: true }),
          bool('public', 'Public to internet', 'Público en internet', false),
          area('content', 'Content (text)', 'Contenido (texto)'),
          fld('metadata', 'Custom metadata', 'Metadatos personalizados', 'kv', { def: {} }),
        ],
        outputs: [out('gsutil_uri', 'gsutil URI', 'URI de gsutil'), out('public_url', 'Public URL', 'URL pública', { link: true })],
        auto: (d) => ({ gsutil_uri: `gs://${d.bucket}/${d.__name}`, public_url: `https://storage.googleapis.com/${d.bucket}/${d.__name}` }),
      },
    ],
  },
  // ------------------------------------------------------------ FILESTORE
  {
    id: 'filestore', cat: 'storage', icon: 'folder_shared', api: 'file.googleapis.com', apiTitle: 'Cloud Filestore API',
    label: L('Filestore'), desc: L('Managed NFS file servers', 'Servidores de archivos NFS administrados'),
    types: [
      {
        id: 'instances', label: L('Instances', 'Instancias'), singular: L('instance', 'instancia'), cli: 'filestore instances',
        fields: [
          sel('tier', 'Tier', 'Nivel', ['BASIC_HDD', 'BASIC_SSD', 'ZONAL', 'REGIONAL', 'ENTERPRISE'], { col: true, imm: true }),
          zone({ flag: 'location' }),
          num('capacity_gb', 'Capacity (GiB)', 'Capacidad (GiB)', 1024, { min: 1024, max: 102400, col: true }),
          txt('file_share', 'File share name', 'Nombre del recurso compartido', { def: 'vol1', req: true }),
          network(),
        ],
        outputs: [out('ip_address', 'IP address', 'Dirección IP', { col: true })],
        auto: () => ({ ip_address: R.ipInt() }),
        status: { initial: 'READY', via: 'CREATING', delay: 5000 },
        estimate: (d) => (d.capacity_gb || 1024) * (d.tier === 'BASIC_HDD' ? 0.16 : 0.3),
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD SQL
  {
    id: 'sql', cat: 'databases', icon: 'database', api: 'sqladmin.googleapis.com', apiTitle: 'Cloud SQL Admin API',
    label: L('Cloud SQL'), desc: L('Managed MySQL, PostgreSQL and SQL Server', 'MySQL, PostgreSQL y SQL Server administrados'),
    types: [
      {
        id: 'instances', label: L('Instances', 'Instancias'), singular: L('instance', 'instancia'), cli: 'sql instances',
        fields: [
          sel('database_version', 'Database version', 'Versión de la base de datos', ['MYSQL_8_4', 'MYSQL_8_0', 'POSTGRES_17', 'POSTGRES_16', 'POSTGRES_15', 'SQLSERVER_2022_STANDARD', 'SQLSERVER_2022_EXPRESS'], { col: true, imm: true }),
          sel('edition', 'Cloud SQL edition', 'Edición de Cloud SQL', ['ENTERPRISE', 'ENTERPRISE_PLUS']),
          ref('master_instance', 'Primary instance (read / cross-region replica)', 'Instancia principal (réplica de lectura / entre regiones)', 'sql.instances', { allowNone: true, imm: true, onDelete: 'restrict', flag: 'master-instance-name', col: true }),
          pass('root_password', 'Password (root / postgres)', 'Contraseña (root / postgres)', { req: true, reqUnless: 'master_instance' }),
          region(),
          sel('availability_type', 'Zonal availability', 'Disponibilidad zonal', ['ZONAL', 'REGIONAL'], { col: true }),
          sel('tier', 'Machine configuration', 'Configuración de máquina', ['db-f1-micro', 'db-g1-small', 'db-custom-1-3840', 'db-custom-2-8192', 'db-custom-4-16384', 'db-custom-8-32768', 'db-perf-optimized-N-2'], { col: true, sec: 'machine' }),
          sel('storage_type', 'Storage type', 'Tipo de almacenamiento', ['SSD', 'HDD'], { sec: 'machine' }),
          num('storage_size', 'Storage capacity (GB)', 'Capacidad de almacenamiento (GB)', 10, { min: 10, max: 65536, sec: 'machine' }),
          bool('storage_auto_increase', 'Enable automatic storage increases', 'Aumento automático de almacenamiento', true, { sec: 'machine' }),
          bool('public_ip', 'Public IP', 'IP pública', true, { sec: 'connections' }),
          bool('private_ip', 'Private IP', 'IP privada', false, { sec: 'connections' }),
          list('authorized_networks', 'Authorized networks (CIDR)', 'Redes autorizadas (CIDR)', { sec: 'connections' }),
          bool('backups', 'Automated daily backups', 'Copias de seguridad diarias automáticas', true, { sec: 'data' }),
          txt('backup_start_time', 'Backup window start (UTC)', 'Inicio de la ventana de copia (UTC)', { def: '02:00', sec: 'data' }),
          num('retained_backups', 'Automated backups to retain', 'Copias automáticas a conservar', 7, { min: 1, max: 365, sec: 'data', flag: 'retained-backups-count' }),
          sel('backup_location', 'Backup location', 'Ubicación de las copias', ['Multi-region (default)', 'eu', 'us', 'asia', ...REGIONS], { sec: 'data' }),
          bool('pitr', 'Point-in-time recovery', 'Recuperación de un momento determinado', true, { sec: 'data' }),
          num('pitr_days', 'Transaction log retention (days)', 'Retención de registros de transacciones (días)', 7, { min: 1, max: 35, sec: 'data', showIf: ['pitr', true], flag: 'retained-transaction-log-days' }),
          bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', true, { sec: 'data' }),
          sel('encryption', 'Encryption', 'Encriptación', ['Google-managed', 'Customer-managed (CMEK)'], { sec: 'data' }),
          kmsKey('encryption', 'Customer-managed (CMEK)', { sec: 'data', flag: 'disk-encryption-key' }),
          sel('maintenance_window', 'Maintenance window', 'Período de mantenimiento', ['Any', 'Sun 03:00 UTC', 'Sat 03:00 UTC', 'Wed 02:00 UTC'], { sec: 'adv', flag: 'maintenance-window-day' }),
          fld('database_flags', 'Database flags', 'Marcas de base de datos', 'kv', { def: {}, sec: 'adv', help: L('E.g. max_connections=200, cloudsql.iam_authentication=on', 'Ej. max_connections=200, cloudsql.iam_authentication=on') }),
          LABELS(),
        ],
        outputs: [out('ip_address', 'Public IP address', 'Dirección IP pública', { col: true }), out('connection_name', 'Connection name', 'Nombre de conexión')],
        auto: (d, c) => ({ ip_address: d.public_ip ? R.ipExt() : R.ipInt(), connection_name: `${c.project}:${d.region}:${d.__name}` }),
        status: { initial: 'RUNNABLE', via: 'PENDING_CREATE', delay: 6000 },
        actions: [A.stop('STOPPED', 'STOPPING', ['RUNNABLE']), A.start('RUNNABLE', 'STARTING', ['STOPPED']), A.restart('RUNNABLE'),
          { id: 'failover', label: L('Failover (HA)', 'Conmutación por error (HA)'), icon: 'swap_horiz', from: ['RUNNABLE'], via: 'MAINTENANCE', to: 'RUNNABLE' },
          { id: 'create-replica', label: L('Create cross-region read replica', 'Crear réplica de lectura entre regiones'), icon: 'content_copy', from: ['RUNNABLE'],
            spawn: (r) => { const alt = { 'europe-west1': 'europe-southwest1', 'europe-southwest1': 'europe-west1', 'us-central1': 'us-east1', 'us-east1': 'us-central1' }[r.data.region] || 'us-central1'; return { type: 'sql.instances', name: `${r.name}-replica-${R.hex(3)}`, data: { ...r.data, master_instance: r.name, region: alt, root_password: '', availability_type: 'ZONAL', deletion_protection: false } }; } },
          { id: 'promote-replica', label: L('Promote replica (DR)', 'Promover réplica (DR)'), icon: 'arrow_upward', from: ['RUNNABLE'], via: 'MAINTENANCE', to: 'RUNNABLE', apply: (d) => (d.master_instance ? { master_instance: '', promoted_from: d.master_instance } : {}) },
          { id: 'switchover', label: L('Switchover (Enterprise Plus DR)', 'Switchover (DR Enterprise Plus)'), icon: 'sync_alt', from: ['RUNNABLE'], via: 'MAINTENANCE', to: 'RUNNABLE', inc: 'switchovers' }],
        protect: 'deletion_protection',
        estimate: (d) => ({ 'db-f1-micro': 9.37, 'db-g1-small': 25.55, 'db-custom-1-3840': 50.1, 'db-custom-2-8192': 103.4, 'db-custom-4-16384': 206.8, 'db-custom-8-32768': 413.6, 'db-perf-optimized-N-2': 180 }[d.tier] || 50) * (d.availability_type === 'REGIONAL' ? 2 : 1) + (d.storage_size || 10) * 0.17,
      },
      {
        id: 'databases', label: L('Databases', 'Bases de datos'), singular: L('database', 'base de datos'), cli: 'sql databases',
        namePattern: '^[A-Za-z_][A-Za-z0-9_$-]{0,62}$',
        fields: [
          ref('instance', 'Instance', 'Instancia', 'sql.instances', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('charset', 'Character set', 'Conjunto de caracteres', ['utf8mb4', 'UTF8', 'latin1'], { col: true }),
          sel('collation', 'Collation', 'Intercalación', ['default', 'utf8mb4_0900_ai_ci', 'en_US.UTF8', 'es_ES.UTF8']),
          multi('extensions', 'PostgreSQL extensions (CREATE EXTENSION)', 'Extensiones de PostgreSQL (CREATE EXTENSION)', ['postgis', 'postgis_topology', 'postgis_raster', 'pgrouting', 'vector (pgvector)', 'pg_stat_statements', 'uuid-ossp', 'hstore', 'pg_trgm', 'pgaudit'], { col: true }),
        ],
      },
      {
        id: 'users', label: L('Users', 'Usuarios'), singular: L('user', 'usuario'), cli: 'sql users',
        namePattern: '^[A-Za-z0-9_.@-]{1,63}$',
        fields: [
          ref('instance', 'Instance', 'Instancia', 'sql.instances', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('auth_type', 'Authentication', 'Autenticación', ['Built-in', 'Cloud IAM'], { col: true }),
          pass('password', 'Password', 'Contraseña', { showIf: ['auth_type', 'Built-in'] }),
          txt('host', 'Host name', 'Nombre de host', { def: '%', col: true }),
        ],
      },
      {
        id: 'backups', label: L('Backups', 'Copias de seguridad'), singular: L('backup', 'copia de seguridad'), cli: 'sql backups', autoName: 'num',
        fields: [
          ref('instance', 'Instance', 'Instancia', 'sql.instances', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('backup_type', 'Type', 'Tipo', ['ON_DEMAND', 'AUTOMATED'], { col: true }), DESC(),
        ],
        status: { initial: 'SUCCESSFUL', via: 'RUNNING' },
        actions: [{ id: 'restore', label: L('Restore', 'Restablecer'), icon: 'settings_backup_restore', from: ['SUCCESSFUL'], via: 'RESTORING', to: 'SUCCESSFUL' }],
      },
    ],
  },
  // ------------------------------------------------------------ FIRESTORE
  {
    id: 'firestore', cat: 'databases', icon: 'local_fire_department', api: 'firestore.googleapis.com', apiTitle: 'Cloud Firestore API',
    label: L('Firestore'), desc: L('Serverless NoSQL document database', 'Base de datos de documentos NoSQL sin servidores'),
    types: [
      {
        id: 'databases', label: L('Databases', 'Bases de datos'), singular: L('database', 'base de datos'), cli: 'firestore databases',
        namePattern: '^(\\(default\\)|[a-z][a-z0-9-]{2,61}[a-z0-9])$', nameHelp: L('Use (default) or a lowercase ID', 'Use (default) o un ID en minúsculas'),
        fields: [
          sel('mode', 'Mode', 'Modo', ['Native', 'Datastore'], { col: true, imm: true, flag: 'type' }),
          sel('edition', 'Edition', 'Edición', ['Standard', 'Enterprise'], { col: true }),
          sel('location', 'Location', 'Ubicación', ['nam5', 'eur3', ...REGIONS], { col: true, imm: true }),
          bool('delete_protection', 'Delete protection', 'Protección contra eliminación'),
          bool('pitr', 'Point-in-time recovery', 'Recuperación de un momento determinado'),
        ],
        protect: 'delete_protection',
        estimate: () => 1.2,
      },
      {
        id: 'documents', label: L('Data (documents)', 'Datos (documentos)'), singular: L('document', 'documento'), autoName: 'hex',
        namePattern: '^[^/]{1,1500}$', nameLabel: L('Document ID', 'ID del documento'), nameHelp: L('Leave empty for an auto-generated ID', 'Déjelo vacío para generar un ID automático'),
        fields: [
          ref('database', 'Database', 'Base de datos', 'firestore.databases', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          txt('collection', 'Collection ID', 'ID de colección', { req: true, col: true, imm: true, def: 'users' }),
          code('fields_json', 'Fields (JSON)', 'Campos (JSON)', { def: '{\n  "name": "Ada",\n  "age": 36\n}', json: true }),
        ],
        scope: (d) => `${d.database}/${d.collection}`,
      },
      {
        id: 'indexes', label: L('Indexes', 'Índices'), singular: L('index', 'índice'), autoName: 'hex', cli: 'firestore indexes composite',
        fields: [
          ref('database', 'Database', 'Base de datos', 'firestore.databases', { req: true, col: true, onDelete: 'cascade', parent: true }),
          txt('collection', 'Collection ID', 'ID de colección', { req: true, col: true, flag: 'collection-group', def: 'users' }),
          list('index_fields', 'Fields (field:ASCENDING|DESCENDING)', 'Campos (campo:ASCENDING|DESCENDING)', { req: true, def: ['name:ASCENDING', 'age:DESCENDING'], col: true, flag: 'field-config' }),
          sel('query_scope', 'Query scope', 'Alcance de consulta', ['Collection', 'Collection group']),
        ],
        status: { initial: 'READY', via: 'CREATING', delay: 5000 },
      },
    ],
  },
  // ------------------------------------------------------------ SPANNER
  {
    id: 'spanner', cat: 'databases', icon: 'table_chart', api: 'spanner.googleapis.com', apiTitle: 'Cloud Spanner API',
    label: L('Spanner'), desc: L('Globally distributed relational database', 'Base de datos relacional distribuida globalmente'),
    types: [
      {
        id: 'instances', label: L('Instances', 'Instancias'), singular: L('instance', 'instancia'), cli: 'spanner instances',
        fields: [
          txt('display_name', 'Instance name', 'Nombre de la instancia', { req: true, col: true, flag: 'description' }),
          sel('edition', 'Edition', 'Edición', ['STANDARD', 'ENTERPRISE', 'ENTERPRISE_PLUS'], { col: true }),
          sel('config', 'Configuration', 'Configuración', ['regional-us-central1', 'regional-us-east1', 'regional-europe-west1', 'regional-southamerica-east1', 'nam6', 'nam-eur-asia1', 'eur3'], { col: true, imm: true }),
          sel('compute_unit', 'Compute capacity unit', 'Unidad de capacidad de procesamiento', ['Processing units', 'Nodes']),
          num('capacity', 'Quantity', 'Cantidad', 100, { min: 1, col: true, flag: 'processing-units' }),
        ],
        status: { initial: 'READY', via: 'CREATING' },
        estimate: (d) => d.compute_unit === 'Nodes' ? (d.capacity || 1) * 657 : (d.capacity || 100) * 0.657,
      },
      {
        id: 'databases', label: L('Databases', 'Bases de datos'), singular: L('database', 'base de datos'), cli: 'spanner databases',
        fields: [
          ref('instance', 'Instance', 'Instancia', 'spanner.instances', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('dialect', 'Database dialect', 'Dialecto de la base de datos', ['Google Standard SQL', 'PostgreSQL'], { col: true, imm: true, flag: 'database-dialect' }),
          code('ddl', 'Schema (DDL)', 'Esquema (DDL)', { def: 'CREATE TABLE Singers (\n  SingerId INT64 NOT NULL,\n  FirstName STRING(1024),\n) PRIMARY KEY (SingerId);' }),
        ],
        status: { initial: 'READY', via: 'CREATING' },
      },
    ],
  },
  // ------------------------------------------------------------ BIGTABLE
  {
    id: 'bigtable', cat: 'databases', icon: 'grid_view', api: 'bigtableadmin.googleapis.com', apiTitle: 'Cloud Bigtable Admin API',
    label: L('Bigtable'), desc: L('Wide-column NoSQL database for large workloads', 'Base de datos NoSQL de columnas anchas'),
    types: [
      {
        id: 'instances', label: L('Instances', 'Instancias'), singular: L('instance', 'instancia'), cli: 'bigtable instances',
        fields: [
          txt('display_name', 'Instance name', 'Nombre de la instancia', { req: true, col: true }),
          sel('storage_type', 'Storage type', 'Tipo de almacenamiento', ['SSD', 'HDD'], { col: true, imm: true }),
          txt('cluster_id', 'Cluster ID', 'ID del clúster', { def: 'cluster-1', req: true }),
          zone({ id: 'cluster_zone', flag: 'cluster-zone' }),
          num('nodes', 'Nodes', 'Nodos', 1, { min: 1, col: true }),
          bool('autoscaling', 'Autoscaling', 'Ajuste de escala automático'),
        ],
        status: { initial: 'READY', via: 'CREATING' },
        estimate: (d) => (d.nodes || 1) * 474,
      },
      {
        id: 'tables', label: L('Tables', 'Tablas'), singular: L('table', 'tabla'),
        fields: [
          ref('instance', 'Instance', 'Instancia', 'bigtable.instances', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          list('column_families', 'Column families', 'Familias de columnas', { def: ['cf1'], col: true }),
          num('gc_versions', 'Max versions (GC)', 'Versiones máximas (GC)', 1, { min: 1 }),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ MEMORYSTORE
  {
    id: 'memorystore', cat: 'databases', icon: 'bolt', api: 'redis.googleapis.com', apiTitle: 'Google Cloud Memorystore for Redis API',
    label: L('Memorystore'), desc: L('Managed Redis and Valkey in-memory store', 'Redis y Valkey administrados en memoria'),
    types: [
      {
        id: 'instances', label: L('Redis instances', 'Instancias de Redis'), singular: L('instance', 'instancia'), cli: 'redis instances',
        fields: [
          sel('tier', 'Tier', 'Nivel', ['BASIC', 'STANDARD_HA'], { col: true, imm: true }),
          num('size_gb', 'Capacity (GB)', 'Capacidad (GB)', 1, { min: 1, max: 300, col: true, flag: 'size' }),
          region(),
          sel('redis_version', 'Version', 'Versión', ['REDIS_7_2', 'REDIS_7_0', 'REDIS_6_X'], { col: true }),
          network(),
          bool('auth_enabled', 'Enable AUTH', 'Habilitar AUTH'),
          bool('transit_encryption', 'In-transit encryption', 'Encriptación en tránsito'),
        ],
        outputs: [out('host', 'Primary endpoint', 'Extremo principal', { col: true }), out('port', 'Port', 'Puerto')],
        auto: () => ({ host: R.ipInt(), port: 6379 }),
        status: { initial: 'READY', via: 'CREATING', delay: 5000 },
        actions: [{ id: 'failover', label: L('Manual failover', 'Conmutación manual'), icon: 'swap_horiz', from: ['READY'], via: 'FAILING_OVER', to: 'READY' },
          { id: 'export', label: L('Export RDB to Cloud Storage', 'Exportar RDB a Cloud Storage'), icon: 'download', from: ['READY'], inc: 'exports' }],
        estimate: (d) => (d.size_gb || 1) * (d.tier === 'STANDARD_HA' ? 70 : 35),
      },
      {
        id: 'clusters', label: L('Redis Cluster', 'Redis Cluster'), singular: L('Redis cluster', 'clúster de Redis'), cli: 'redis clusters',
        fields: [
          region(),
          num('shard_count', 'Shards', 'Fragmentos (shards)', 3, { min: 1, max: 250, col: true }),
          num('replica_count', 'Replicas per shard', 'Réplicas por fragmento', 1, { min: 0, max: 2, col: true }),
          sel('node_type', 'Node type', 'Tipo de nodo', ['REDIS_STANDARD_SMALL', 'REDIS_SHARED_CORE_NANO', 'REDIS_HIGHMEM_MEDIUM', 'REDIS_HIGHMEM_XLARGE'], { col: true }),
          network(),
          sel('zone_distribution', 'Zone distribution', 'Distribución por zonas', ['MULTI_ZONE', 'SINGLE_ZONE']),
          sel('auth_mode', 'Authentication', 'Autenticación', ['AUTH_MODE_DISABLED', 'AUTH_MODE_IAM_AUTH']),
          sel('transit_encryption', 'In-transit encryption', 'Encriptación en tránsito', ['TRANSIT_ENCRYPTION_MODE_SERVER_AUTHENTICATION', 'TRANSIT_ENCRYPTION_MODE_DISABLED']),
          sel('persistence', 'Persistence', 'Persistencia', ['Disabled', 'RDB snapshots', 'AOF (append-only file)']),
          bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', true),
        ],
        outputs: [out('discovery_endpoint', 'Discovery endpoint', 'Extremo de descubrimiento', { col: true })],
        auto: () => ({ discovery_endpoint: `${R.ipInt()}:6379` }),
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 7000 },
        protect: 'deletion_protection',
        actions: [{ id: 'scale-out', label: L('Add shard', 'Añadir fragmento'), icon: 'add', from: ['ACTIVE'], via: 'UPDATING', to: 'ACTIVE', apply: (d) => ({ shard_count: (Number(d.shard_count) || 1) + 1 }) }],
        estimate: (d) => (d.shard_count || 1) * (1 + (d.replica_count || 0)) * ({ REDIS_SHARED_CORE_NANO: 46, REDIS_STANDARD_SMALL: 135, REDIS_HIGHMEM_MEDIUM: 229, REDIS_HIGHMEM_XLARGE: 916 }[d.node_type] || 135),
      },
      {
        id: 'valkey', label: L('Valkey instances', 'Instancias de Valkey'), singular: L('Valkey instance', 'instancia de Valkey'), cli: 'memorystore instances',
        fields: [
          region({ flag: 'location' }),
          sel('engine_version', 'Engine version', 'Versión del motor', ['VALKEY_8_0', 'VALKEY_7_2'], { col: true }),
          sel('mode', 'Mode', 'Modo', ['Cluster', 'Cluster disabled'], { col: true }),
          num('shard_count', 'Shards', 'Fragmentos', 3, { min: 1, showIf: ['mode', 'Cluster'] }),
          num('replica_count', 'Replicas per shard', 'Réplicas por fragmento', 1, { min: 0, max: 5, col: true }),
          sel('node_type', 'Node type', 'Tipo de nodo', ['standard-small', 'shared-core-nano', 'highmem-medium', 'highmem-xlarge'], { col: true }),
          network(),
        ],
        outputs: [out('endpoint', 'Endpoint', 'Extremo', { col: true })],
        auto: () => ({ endpoint: `${R.ipInt()}:6379` }),
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 6000 },
        estimate: (d) => (d.mode === 'Cluster' ? d.shard_count || 1 : 1) * (1 + (d.replica_count || 0)) * ({ 'shared-core-nano': 46, 'standard-small': 135, 'highmem-medium': 229, 'highmem-xlarge': 916 }[d.node_type] || 135),
      },
    ],
  },
  // ------------------------------------------------------------ BIGQUERY
  {
    id: 'bigquery', cat: 'analytics', icon: 'query_stats', api: 'bigquery.googleapis.com', apiTitle: 'BigQuery API',
    label: L('BigQuery'), desc: L('Serverless data warehouse', 'Almacén de datos sin servidores'),
    types: [
      {
        id: 'datasets', label: L('Datasets', 'Conjuntos de datos'), singular: L('dataset', 'conjunto de datos'), cli: 'bigquery datasets',
        namePattern: '^[A-Za-z0-9_]{1,1024}$', nameLabel: L('Dataset ID', 'ID del conjunto de datos'), nameHelp: L('Letters, numbers and underscores', 'Letras, números y guiones bajos'),
        fields: [
          sel('location', 'Data location', 'Ubicación de los datos', [...MULTI_REGIONS.slice(0, 2), ...REGIONS], { col: true, imm: true }),
          num('default_table_expiration_days', 'Default table expiration (days, 0 = never)', 'Vencimiento predeterminado de tablas (días, 0 = nunca)', 0, { min: 0 }),
          DESC(), LABELS(),
        ],
      },
      {
        id: 'tables', label: L('Tables', 'Tablas'), singular: L('table', 'tabla'), cli: 'bigquery tables',
        namePattern: '^[A-Za-z0-9_-]{1,1024}$',
        fields: [
          ref('dataset', 'Dataset', 'Conjunto de datos', 'bigquery.datasets', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('table_type', 'Table type', 'Tipo de tabla', ['Native table', 'External table', 'BigLake table', 'Iceberg table (BigLake)', 'View', 'Materialized view'], { col: true }),
          sel('source', 'Create table from', 'Crear tabla desde', ['Empty table', 'Google Cloud Storage', 'Upload', 'Drive', 'Amazon S3 (Omni)', 'Azure Blob Storage (Omni)']),
          sel('source_format', 'File format', 'Formato de archivo', ['PARQUET', 'AVRO', 'ORC', 'CSV', 'NEWLINE_DELIMITED_JSON', 'ICEBERG'], { col: true, showIf: ['source', 'Google Cloud Storage', 'Upload', 'Amazon S3 (Omni)', 'Azure Blob Storage (Omni)'], flag: 'source-format' }),
          list('source_uris', 'Source URIs (gs://bucket/path/*.parquet)', 'URI de origen (gs://bucket/ruta/*.parquet)', { showIf: ['source', 'Google Cloud Storage', 'Amazon S3 (Omni)', 'Azure Blob Storage (Omni)'] }),
          ref('connection', 'Cloud resource connection (BigLake)', 'Conexión de recurso de nube (BigLake)', 'bigquery.connections', { allowNone: true, onDelete: 'null', showIf: ['table_type', 'BigLake table', 'Iceberg table (BigLake)'] }),
          bool('metadata_caching', 'Metadata caching (BigLake)', 'Caché de metadatos (BigLake)', false, { showIf: ['table_type', 'BigLake table', 'Iceberg table (BigLake)'] }),
          code('schema', 'Schema (name:TYPE, ...)', 'Esquema (nombre:TIPO, ...)', { def: 'id:INTEGER,name:STRING,created_at:TIMESTAMP', showIf: ['table_type', 'Native table', 'External table', 'BigLake table', 'Iceberg table (BigLake)'] }),
          code('view_query', 'View query (SQL)', 'Consulta de la vista (SQL)', { showIf: ['table_type', 'View', 'Materialized view'] }),
          sel('partitioning', 'Partitioning', 'Partición', ['No partitioning', 'By ingestion time', 'By DAY on field', 'By integer range']),
          txt('clustering', 'Clustering order', 'Orden de agrupamiento en clústeres'),
          num('rows', 'Rows (simulated)', 'Filas (simuladas)', 0, { min: 0, col: true }),
          DESC(),
        ],
      },
      {
        id: 'connections', label: L('External connections', 'Conexiones externas'), singular: L('connection', 'conexión'),
        fields: [
          sel('connection_type', 'Connection type', 'Tipo de conexión', ['CLOUD_RESOURCE (BigLake, Vertex AI, remote functions)', 'CLOUD_SQL', 'CLOUD_SPANNER', 'AWS (Omni)', 'AZURE (Omni)'], { col: true, imm: true }),
          sel('location', 'Location', 'Ubicación', [...MULTI_REGIONS.slice(0, 2), ...REGIONS], { col: true, imm: true }),
          txt('instance', 'Cloud SQL / Spanner instance (connection name)', 'Instancia de Cloud SQL / Spanner (nombre de conexión)', { showIf: ['connection_type', 'CLOUD_SQL', 'CLOUD_SPANNER'] }),
          txt('iam_role_arn', 'AWS IAM role ARN', 'ARN del rol IAM de AWS', { showIf: ['connection_type', 'AWS (Omni)'] }),
          DESC(),
        ],
        outputs: [out('service_account', 'Service account (grant on bucket / model)', 'Cuenta de servicio (dar permisos en bucket / modelo)', { col: true })],
        auto: (d, c) => ({ service_account: String(d.connection_type).startsWith('CLOUD_RESOURCE') ? `bqcx-${c.projectNumber}-${R.alnum(4).toLowerCase()}@gcp-sa-bigquery-condel.iam.gserviceaccount.com` : '' }),
      },
      {
        id: 'queries', label: L('Saved queries', 'Consultas guardadas'), singular: L('query', 'consulta'),
        nameLabel: L('Query name', 'Nombre de la consulta'), namePattern: '^.{1,100}$',
        fields: [
          code('sql', 'SQL', 'SQL', { req: true, def: 'SELECT name, SUM(number) AS total\nFROM `bigquery-public-data.usa_names.usa_1910_2013`\nGROUP BY name\nORDER BY total DESC\nLIMIT 10;' }),
          sel('visibility', 'Visibility', 'Visibilidad', ['Personal', 'Project', 'Public'], { col: true }),
          sel('dialect', 'SQL dialect', 'Dialecto SQL', ['GoogleSQL', 'Legacy SQL']),
        ],
        actions: [{ id: 'run', label: L('Run', 'Ejecutar'), icon: 'play_arrow', via: 'RUNNING', to: 'DONE' }],
        status: { initial: 'SAVED' },
      },
    ],
  },
  // ------------------------------------------------------------ PUB/SUB
  {
    id: 'pubsub', cat: 'analytics', icon: 'forum', api: 'pubsub.googleapis.com', apiTitle: 'Cloud Pub/Sub API',
    label: L('Pub/Sub'), desc: L('Global real-time messaging', 'Mensajería global en tiempo real'),
    types: [
      {
        id: 'topics', label: L('Topics', 'Temas'), singular: L('topic', 'tema'), cli: 'pubsub topics',
        namePattern: '^[A-Za-z][A-Za-z0-9._~+%-]{2,254}$',
        fields: [
          bool('default_subscription', 'Add a default subscription', 'Agregar una suscripción predeterminada', true),
          sel('message_retention', 'Message retention', 'Retención de mensajes', ['None', '1 day', '7 days', '31 days']),
          bool('use_schema', 'Use a schema', 'Usar un esquema'),
          sel('encryption', 'Encryption', 'Encriptación', ['Google-managed', 'Customer-managed (CMEK)']),
          kmsKey('encryption', 'Customer-managed (CMEK)', { flag: 'topic-encryption-key' }),
          LABELS(),
        ],
        outputs: [out('topic_path', 'Topic name', 'Nombre del tema', { col: true })],
        auto: (d, c) => ({ topic_path: `projects/${c.project}/topics/${d.__name}` }),
        spawnOnCreate: (d) => d.default_subscription ? [{ type: 'pubsub.subscriptions', name: `${d.__name}-sub`, data: { topic: d.__name } }] : [],
        actions: [{ id: 'publish', label: L('Publish message', 'Publicar mensaje'), icon: 'send', inc: 'messages_published' }],
      },
      {
        id: 'subscriptions', label: L('Subscriptions', 'Suscripciones'), singular: L('subscription', 'suscripción'), cli: 'pubsub subscriptions',
        namePattern: '^[A-Za-z][A-Za-z0-9._~+%-]{2,254}$',
        fields: [
          ref('topic', 'Cloud Pub/Sub topic', 'Tema de Cloud Pub/Sub', 'pubsub.topics', { req: true, col: true, imm: true, onDelete: 'null' }),
          sel('delivery_type', 'Delivery type', 'Tipo de entrega', ['Pull', 'Push', 'Write to BigQuery', 'Write to Cloud Storage'], { col: true }),
          txt('push_endpoint', 'Endpoint URL', 'URL del extremo', { showIf: ['delivery_type', 'Push'] }),
          num('ack_deadline', 'Acknowledgement deadline (s)', 'Plazo de confirmación (s)', 10, { min: 10, max: 600, col: true }),
          sel('retention_duration', 'Message retention duration', 'Duración de retención', ['7 days', '1 day', '3 days', '10 minutes']),
          bool('exactly_once', 'Exactly once delivery', 'Entrega exactamente una vez'),
          bool('message_ordering', 'Message ordering', 'Orden de los mensajes'),
          bool('dead_lettering', 'Dead lettering', 'Mensajes no entregados'),
          txt('filter', 'Subscription filter', 'Filtro de la suscripción'),
        ],
        actions: [{ id: 'pull', label: L('Pull messages', 'Extraer mensajes'), icon: 'download', inc: 'messages_pulled' }],
      },
      {
        id: 'schemas', label: L('Schemas', 'Esquemas'), singular: L('schema', 'esquema'), cli: 'pubsub schemas',
        fields: [
          sel('schema_type', 'Schema type', 'Tipo de esquema', ['AVRO', 'PROTOCOL_BUFFER'], { col: true, flag: 'type' }),
          code('definition', 'Schema definition', 'Definición del esquema', { req: true, def: '{\n  "type": "record",\n  "name": "Avro",\n  "fields": [{"name": "StringField", "type": "string"}]\n}' }),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ DATAFLOW
  {
    id: 'dataflow', cat: 'analytics', icon: 'water', api: 'dataflow.googleapis.com', apiTitle: 'Dataflow API',
    label: L('Dataflow'), desc: L('Unified stream and batch data processing', 'Procesamiento unificado de datos por lotes y en streaming'),
    types: [
      {
        id: 'jobs', label: L('Jobs', 'Trabajos'), singular: L('job', 'trabajo'), cli: 'dataflow jobs', createVerb: 'run',
        fields: [
          region(),
          sel('template', 'Dataflow template', 'Plantilla de Dataflow', ['Word Count', 'Pub/Sub to BigQuery', 'Text Files on Cloud Storage to BigQuery', 'Pub/Sub to Text Files on Cloud Storage', 'JDBC to BigQuery', 'Datastream to BigQuery', 'Custom template'], { col: true, flag: 'gcs-location' }),
          sel('job_type', 'Job type', 'Tipo de trabajo', ['Batch', 'Streaming'], { col: true }),
          txt('temp_location', 'Temporary location', 'Ubicación temporal', { def: 'gs://my-bucket/temp', req: true, flag: 'staging-location' }),
          num('max_workers', 'Max workers', 'Trabajadores máximos', 10, { min: 1 }),
          machine('worker_machine_type', { col: false }),
          fld('parameters', 'Template parameters', 'Parámetros de la plantilla', 'kv', { def: {} }),
        ],
        status: { initial: 'Running', via: 'Starting' },
        actions: [{ id: 'cancel', label: L('Cancel', 'Cancelar'), icon: 'cancel', from: ['Running'], via: 'Cancelling', to: 'Cancelled' },
          { id: 'drain', label: L('Drain', 'Desviar'), icon: 'water_drop', from: ['Running'], via: 'Draining', to: 'Drained' }],
        estimate: (d) => (d.max_workers || 1) * 40,
      },
    ],
  },
  // ------------------------------------------------------------ DATAPROC
  {
    id: 'dataproc', cat: 'analytics', icon: 'hive', api: 'dataproc.googleapis.com', apiTitle: 'Cloud Dataproc API',
    label: L('Dataproc'), desc: L('Managed Spark and Hadoop', 'Spark y Hadoop administrados'),
    types: [
      {
        id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('cluster', 'clúster'), cli: 'dataproc clusters',
        fields: [
          region(),
          sel('cluster_type', 'Cluster type', 'Tipo de clúster', ['Standard (1 master, N workers)', 'Single Node (1 master, 0 workers)', 'High Availability (3 masters, N workers)'], { col: true }),
          sel('image_version', 'Image version', 'Versión de imagen', ['2.2-debian12', '2.2-ubuntu22', '2.1-debian11', '2.0-debian10'], { col: true }),
          machine('master_machine_type', { def: 'n2-standard-4', col: false }),
          num('num_workers', 'Worker nodes', 'Nodos trabajadores', 2, { min: 0, col: true }),
          machine('worker_machine_type', { def: 'n2-standard-4', col: false }),
          multi('optional_components', 'Optional components', 'Componentes opcionales', ['JUPYTER', 'ZEPPELIN', 'PRESTO', 'FLINK', 'DOCKER', 'HIVE_WEBHCAT']),
          bool('component_gateway', 'Enable component gateway', 'Habilitar puerta de enlace de componentes', true),
        ],
        status: { initial: 'RUNNING', via: 'CREATING', delay: 6000 },
        actions: [A.stop('STOPPED'), A.start('RUNNING', 'STARTING', ['STOPPED'])],
        estimate: (d) => ((d.num_workers || 0) + 1) * (MACHINE_PRICES[d.worker_machine_type] || 140),
      },
      {
        id: 'jobs', label: L('Jobs', 'Trabajos'), singular: L('job', 'trabajo'), cli: 'dataproc jobs', createVerb: 'submit', autoName: 'hex',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'dataproc.clusters', { req: true, col: true, onDelete: 'cascade' }),
          sel('job_type', 'Job type', 'Tipo de trabajo', ['Spark', 'PySpark', 'SparkSql', 'SparkR', 'Hive', 'Pig', 'Hadoop'], { col: true }),
          txt('main_file', 'Main class or jar / Python file', 'Clase principal, jar o archivo Python', { def: 'gs://my-bucket/job.py', req: true }),
          list('args', 'Arguments', 'Argumentos'),
        ],
        status: { initial: 'DONE', via: 'RUNNING', delay: 6000 },
      },
      {
        id: 'batches', label: L('Serverless batches (Spark)', 'Lotes sin servidor (Spark)'), singular: L('batch', 'lote'), cli: 'dataproc batches', createVerb: 'submit',
        fields: [
          region(),
          sel('batch_type', 'Batch type', 'Tipo de lote', ['pyspark', 'spark', 'spark-sql', 'spark-r'], { col: true, imm: true }),
          txt('main_file', 'Main file (gs://.../job.py, jar or SQL file)', 'Archivo principal (gs://.../job.py, jar o SQL)', { req: true, def: 'gs://my-bucket/jobs/etl_parquet.py', col: true }),
          list('args', 'Arguments', 'Argumentos', { def: ['--input=gs://raw/orders/*.json', '--output=gs://curated/orders/'] }),
          sel('runtime_version', 'Runtime version', 'Versión del entorno', ['2.2', '2.3', '1.2'], { col: true, flag: 'version' }),
          fld('properties', 'Spark properties', 'Propiedades de Spark', 'kv', { def: { 'spark.executor.instances': '2', 'spark.dynamicAllocation.maxExecutors': '10' } }),
          txt('subnet', 'Subnetwork', 'Subred', { def: 'default' }),
          txt('deps_bucket', 'Dependencies bucket', 'Bucket de dependencias', { def: 'gs://my-bucket/deps' }),
          txt('service_account', 'Service account', 'Cuenta de servicio'),
          txt('metastore', 'Dataproc Metastore / BigLake metastore', 'Dataproc Metastore / metastore de BigLake'),
        ],
        outputs: [out('dcu_hours', 'DCU-hours (simulated)', 'Horas DCU (simuladas)', { col: true })],
        auto: () => ({ dcu_hours: (R.int(4, 60) / 10).toFixed(1) }),
        status: { initial: 'SUCCEEDED', via: 'RUNNING', delay: 8000 },
        actions: [{ id: 'cancel', label: L('Cancel', 'Cancelar'), icon: 'cancel', from: ['RUNNING', 'PENDING'], to: 'CANCELLED' }],
      },
    ],
  },
  // ------------------------------------------------------------ COMPOSER
  {
    id: 'composer', cat: 'analytics', icon: 'schema', api: 'composer.googleapis.com', apiTitle: 'Cloud Composer API',
    label: L('Composer'), desc: L('Managed Apache Airflow workflow orchestration', 'Orquestación de flujos de trabajo con Apache Airflow'),
    types: [
      {
        id: 'environments', label: L('Environments', 'Entornos'), singular: L('environment', 'entorno'), cli: 'composer environments',
        fields: [
          sel('version', 'Composer version', 'Versión de Composer', ['Composer 3', 'Composer 2'], { col: true, imm: true }),
          region({ flag: 'location' }),
          sel('image_version', 'Image version', 'Versión de imagen', ['composer-3-airflow-2.10.5', 'composer-3-airflow-2.9.3', 'composer-2.13.1-airflow-2.10.5'], { col: true }),
          sel('environment_size', 'Environment resources', 'Recursos del entorno', ['Small', 'Medium', 'Large']),
          txt('service_account', 'Service account', 'Cuenta de servicio', { def: 'default' }),
        ],
        outputs: [out('airflow_uri', 'Airflow webserver', 'Servidor web de Airflow', { link: true, col: true })],
        auto: () => ({ airflow_uri: `https://${R.hex(16)}-dot-us-central1.composer.googleusercontent.com` }),
        status: { initial: 'RUNNING', via: 'CREATING', delay: 8000 },
        estimate: (d) => ({ Small: 360, Medium: 720, Large: 1440 }[d.environment_size] || 360),
      },
    ],
  },
  // ------------------------------------------------------------ VERTEX AI
  {
    id: 'vertex', cat: 'ai', icon: 'psychology', api: 'aiplatform.googleapis.com', apiTitle: 'Vertex AI API',
    label: L('Vertex AI'), desc: L('Build, deploy and scale ML models and generative AI', 'Crear, implementar y escalar modelos de AA e IA generativa'),
    types: [
      {
        id: 'datasets', label: L('Datasets', 'Conjuntos de datos'), singular: L('dataset', 'conjunto de datos'), cli: 'ai datasets', namePattern: '^.{1,128}$',
        fields: [
          sel('data_type', 'Data type', 'Tipo de datos', ['Image', 'Tabular', 'Text', 'Video'], { col: true, imm: true }),
          sel('objective', 'Objective', 'Objetivo', ['Classification (single-label)', 'Classification (multi-label)', 'Regression', 'Object detection', 'Forecasting', 'Segmentation'], { col: true }),
          region(),
          txt('source_uri', 'Import source (gs:// or bq://)', 'Origen de importación (gs:// o bq://)'),
        ],
        status: { initial: 'READY', via: 'IMPORTING' },
      },
      {
        id: 'models', label: L('Model Registry', 'Registro de modelos'), singular: L('model', 'modelo'), cli: 'ai models', createVerb: 'upload', namePattern: '^.{1,128}$',
        fields: [
          region(),
          sel('framework', 'Framework', 'Framework', ['TensorFlow', 'PyTorch', 'scikit-learn', 'XGBoost', 'Custom container', 'AutoML'], { col: true }),
          txt('version', 'Version', 'Versión', { def: '1', col: true }),
          list('version_aliases', 'Version aliases', 'Alias de versión', { def: ['default'], col: true }),
          txt('artifact_uri', 'Model artifact location', 'Ubicación del artefacto del modelo', { def: 'gs://my-bucket/model/' }),
          txt('container_image', 'Serving container image', 'Imagen del contenedor de servicio', { def: 'us-docker.pkg.dev/vertex-ai/prediction/sklearn-cpu.1-3:latest' }),
          fld('metrics', 'Evaluation metrics', 'Métricas de evaluación', 'kv', { def: { auc: '0.91', f1: '0.84' } }),
          DESC(),
        ],
        actions: [{ id: 'new-version', label: L('Upload new version', 'Subir nueva versión'), icon: 'add', apply: (d) => ({ version: String((Number(d.version) || 1) + 1) }) },
          { id: 'promote', label: L('Set alias champion', 'Marcar como champion'), icon: 'star_rate', apply: (d) => ({ version_aliases: [...new Set([...(d.version_aliases || []), 'champion'])] }) }],
      },
      {
        id: 'endpoints', label: L('Online prediction (Endpoints)', 'Predicción en línea (Extremos)'), singular: L('endpoint', 'extremo'), cli: 'ai endpoints', namePattern: '^.{1,128}$',
        fields: [
          region(),
          ref('model', 'Model', 'Modelo', 'vertex.models', { allowNone: true, onDelete: 'null', col: true }),
          machine('machine_type', { def: 'n1-standard-2' }),
          sel('accelerator', 'Accelerator', 'Acelerador', ['None', 'NVIDIA_TESLA_T4', 'NVIDIA_L4', 'NVIDIA_TESLA_A100']),
          num('min_replicas', 'Minimum compute nodes', 'Nodos mínimos', 1, { min: 1 }),
          num('max_replicas', 'Maximum compute nodes', 'Nodos máximos', 1, { min: 1 }),
          num('traffic', 'Traffic split (%)', 'División del tráfico (%)', 100, { min: 0, max: 100 }),
        ],
        status: { initial: 'ACTIVE', via: 'DEPLOYING', delay: 6000 },
        estimate: (d) => (d.min_replicas || 1) * ((MACHINE_PRICES[d.machine_type] || 50) * 1.15 + (d.accelerator === 'None' ? 0 : 260)),
      },
      {
        id: 'workbench', label: L('Workbench instances', 'Instancias de Workbench'), singular: L('instance', 'instancia'), cli: 'workbench instances',
        fields: [
          zone({ flag: 'location' }),
          machine('machine_type', { def: 'e2-standard-4' }),
          sel('gpu', 'GPU', 'GPU', ['None', 'NVIDIA_TESLA_T4', 'NVIDIA_L4', 'NVIDIA_TESLA_A100'], { col: true, flag: 'accelerator-type' }),
          sel('environment', 'Environment', 'Entorno', ['Python 3 (with Intel MKL)', 'TensorFlow 2.17', 'PyTorch 2.4', 'R 4.4', 'JupyterLab 4']),
          num('disk_size', 'Data disk size (GB)', 'Tamaño del disco de datos (GB)', 100, { min: 10 }),
          bool('idle_shutdown', 'Enable idle shutdown', 'Apagar por inactividad', true),
        ],
        outputs: [out('proxy_uri', 'JupyterLab', 'JupyterLab', { link: true })],
        auto: () => ({ proxy_uri: `https://${R.hex(16)}-dot-us-central1.notebooks.googleusercontent.com/lab` }),
        status: { initial: 'ACTIVE', via: 'PROVISIONING', delay: 6000 },
        actions: [A.stop('STOPPED', 'STOPPING', ['ACTIVE']), A.start('ACTIVE', 'STARTING', ['STOPPED'])],
        estimate: (d) => (MACHINE_PRICES[d.machine_type] || 97) + (d.gpu === 'None' ? 0 : 260),
      },
      {
        id: 'genai', label: L('Gemini & Model Garden', 'Gemini y Model Garden'), singular: L('generative AI deployment', 'implementación de IA generativa'), namePattern: '^[a-z][-a-z0-9]{0,62}$',
        fields: [
          sel('model', 'Model', 'Modelo', ['gemini-2.5-pro', 'gemini-2.5-flash', 'gemini-2.5-flash-lite', 'gemini-2.0-flash', 'text-embedding-005', 'gemini-embedding-001', 'gemma-3-27b-it (Model Garden)', 'llama-3.3-70b (Model Garden)', 'claude (Model Garden partner)'], { col: true }),
          sel('location', 'Location', 'Ubicación', ['global', 'us-central1', 'europe-west1', 'europe-southwest1', 'europe-west4'], { col: true }),
          sel('throughput', 'Consumption', 'Consumo', ['Pay-as-you-go', 'Provisioned Throughput (GSU)', 'Dedicated endpoint (Model Garden)'], { col: true }),
          num('gsu', 'Generative AI scale units', 'Unidades de escalado (GSU)', 1, { min: 1, showIf: ['throughput', 'Provisioned Throughput (GSU)'] }),
          area('system_instruction', 'System instruction', 'Instrucción del sistema', { def: 'Eres un asistente de soporte de Tienda. Responde solo con información de los documentos recuperados.' }),
          num('temperature', 'Temperature', 'Temperatura', 0.2, { min: 0, max: 2 }),
          num('max_output_tokens', 'Max output tokens', 'Tokens de salida máximos', 2048, { min: 1, max: 65536 }),
          bool('structured_output', 'Structured output (responseSchema JSON)', 'Salida estructurada (responseSchema JSON)'),
          code('response_schema', 'Response schema', 'Esquema de respuesta', { showIf: ['structured_output', true], json: true, def: '{\n  "type": "object",\n  "properties": { "answer": {"type": "string"}, "sources": {"type": "array", "items": {"type": "string"}} }\n}' }),
          multi('tools', 'Tools & grounding', 'Herramientas y grounding', ['Function calling', 'Google Search grounding', 'Vertex AI Search grounding', 'RAG Engine retrieval', 'Code execution', 'URL context']),
          ref('rag_corpus', 'RAG corpus', 'Corpus RAG', 'vertex.ragcorpora', { allowNone: true, onDelete: 'null' }),
          sel('safety', 'Safety filters', 'Filtros de seguridad', ['BLOCK_MEDIUM_AND_ABOVE', 'BLOCK_ONLY_HIGH', 'BLOCK_LOW_AND_ABOVE', 'OFF']),
        ],
        outputs: [out('endpoint', 'REST endpoint', 'Extremo REST')],
        auto: (d, c) => ({ endpoint: `https://aiplatform.googleapis.com/v1/projects/${c.project}/locations/${d.location}/publishers/google/models/${String(d.model).split(' ')[0]}:generateContent` }),
        status: { initial: 'ACTIVE', via: 'PROVISIONING' },
        actions: [{ id: 'test', label: L('Send test prompt', 'Enviar prompt de prueba'), icon: 'send', from: ['ACTIVE'], inc: 'test_requests' }],
        estimate: (d) => (d.throughput === 'Provisioned Throughput (GSU)' ? (d.gsu || 1) * 2000 : d.throughput === 'Dedicated endpoint (Model Garden)' ? 2700 : 0),
      },
      {
        id: 'ragcorpora', label: L('RAG Engine corpora', 'Corpus de RAG Engine'), singular: L('RAG corpus', 'corpus RAG'), namePattern: '^[a-z][-a-z0-9]{0,62}$',
        fields: [
          region(),
          sel('embedding_model', 'Embedding model', 'Modelo de embeddings', ['text-embedding-005', 'text-multilingual-embedding-002', 'gemini-embedding-001'], { col: true }),
          sel('vector_db', 'Vector database', 'Base de datos vectorial', ['RagManaged DB (default)', 'Vertex AI Vector Search', 'AlloyDB (pgvector / ScaNN)', 'Pinecone', 'Weaviate'], { col: true }),
          ref('vector_index', 'Vector Search index', 'Índice de Vector Search', 'vertex.vectorindexes', { allowNone: true, onDelete: 'null', showIf: ['vector_db', 'Vertex AI Vector Search'] }),
          num('chunk_size', 'Chunk size (tokens)', 'Tamaño de fragmento (tokens)', 512, { min: 64, max: 4096 }),
          num('chunk_overlap', 'Chunk overlap (tokens)', 'Solapamiento (tokens)', 100, { min: 0, max: 1024 }),
          list('source_uris', 'Sources (gs://, Drive, Jira, Slack...)', 'Orígenes (gs://, Drive, Jira, Slack...)', { def: ['gs://my-bucket/docs/'] }),
          num('top_k', 'Retrieval top-k', 'top-k de recuperación', 5, { min: 1, max: 50 }),
          num('vector_distance_threshold', 'Similarity threshold', 'Umbral de similitud', 0.5, { min: 0, max: 1 }),
        ],
        outputs: [out('files', 'Indexed files', 'Archivos indexados', { col: true })],
        auto: () => ({ files: 0 }),
        status: { initial: 'ACTIVE', via: 'CREATING' },
        actions: [{ id: 'import', label: L('Import files (chunk + embed + index)', 'Importar archivos (fragmentar + embeddings + indexar)'), icon: 'download', from: ['ACTIVE'], via: 'IMPORTING', to: 'ACTIVE', delay: 5000, apply: (d) => ({ files: (Number(d.files) || 0) + R.int(20, 200) }) },
          { id: 'retrieve', label: L('Test retrieval query', 'Probar consulta de recuperación'), icon: 'manage_search', from: ['ACTIVE'], inc: 'retrieval_queries' }],
        estimate: (d) => (d.vector_db === 'RagManaged DB (default)' ? 65 : 5),
      },
      {
        id: 'vectorindexes', label: L('Vector Search indexes', 'Índices de Vector Search'), singular: L('index', 'índice'), cli: 'ai indexes', namePattern: '^.{1,128}$',
        fields: [
          region(),
          num('dimensions', 'Dimensions', 'Dimensiones', 768, { min: 1, max: 4096, col: true }),
          sel('distance_measure', 'Distance measure', 'Medida de distancia', ['DOT_PRODUCT_DISTANCE', 'COSINE_DISTANCE', 'SQUARED_L2_DISTANCE'], { col: true }),
          sel('algorithm', 'Algorithm', 'Algoritmo', ['Tree-AH (ScaNN, approximate)', 'Brute force (exact)']),
          num('approximate_neighbors', 'Approximate neighbors count', 'Vecinos aproximados', 150, { min: 1 }),
          sel('update_method', 'Update method', 'Método de actualización', ['BATCH_UPDATE', 'STREAM_UPDATE'], { col: true }),
          txt('contents_delta_uri', 'Embeddings location (gs://)', 'Ubicación de los embeddings (gs://)', { def: 'gs://my-bucket/embeddings/' }),
          sel('shard_size', 'Shard size', 'Tamaño de fragmento', ['SHARD_SIZE_MEDIUM', 'SHARD_SIZE_SMALL', 'SHARD_SIZE_LARGE']),
        ],
        outputs: [out('vectors', 'Vectors', 'Vectores', { col: true })],
        auto: () => ({ vectors: R.int(10000, 900000) }),
        status: { initial: 'READY', via: 'CREATING', delay: 7000 },
        actions: [{ id: 'upsert', label: L('Upsert datapoints', 'Insertar datapoints'), icon: 'add', from: ['READY'], apply: (d) => ({ vectors: (Number(d.vectors) || 0) + R.int(100, 5000) }) }],
        estimate: (d) => Math.max(1, (d.vectors || 0) * (d.dimensions || 768) * 4 / 1e9) * 3,
      },
      {
        id: 'indexendpoints', label: L('Vector Search index endpoints', 'Extremos de índices de Vector Search'), singular: L('index endpoint', 'extremo de índice'), cli: 'ai index-endpoints', namePattern: '^.{1,128}$',
        fields: [
          region(),
          sel('access', 'Access', 'Acceso', ['Public endpoint', 'Private Service Connect', 'VPC peering'], { col: true }),
          ref('deployed_index', 'Deployed index', 'Índice desplegado', 'vertex.vectorindexes', { allowNone: true, onDelete: 'null', col: true }),
          sel('machine_type', 'Machine type', 'Tipo de máquina', ['e2-standard-16', 'e2-standard-2', 'n2d-standard-32'], { col: true }),
          num('min_replicas', 'Min replicas', 'Réplicas mínimas', 2, { min: 1 }),
          num('max_replicas', 'Max replicas', 'Réplicas máximas', 4, { min: 1 }),
        ],
        outputs: [out('endpoint', 'Endpoint', 'Extremo')],
        auto: () => ({ endpoint: `${R.int(1000000000, 1999999999)}.us-central1-${R.int(100000000000, 999999999999)}.vdb.vertexai.goog` }),
        status: { initial: 'ACTIVE', via: 'DEPLOYING', delay: 7000 },
        actions: [{ id: 'query', label: L('Find neighbors (test)', 'Buscar vecinos (prueba)'), icon: 'manage_search', from: ['ACTIVE'], inc: 'queries' }],
        estimate: (d) => (d.min_replicas || 1) * ({ 'e2-standard-2': 66, 'e2-standard-16': 547, 'n2d-standard-32': 1150 }[d.machine_type] || 547),
      },
      {
        id: 'experiments', label: L('Experiments (MLOps)', 'Experimentos (MLOps)'), singular: L('experiment', 'experimento'), namePattern: '^[a-z][-a-z0-9]{0,127}$',
        fields: [
          region(),
          DESC(),
          bool('tensorboard', 'Backing TensorBoard', 'TensorBoard asociado', true),
          txt('tracking_uri', 'MLflow-compatible tracking (optional)', 'Seguimiento compatible con MLflow (opcional)'),
        ],
        outputs: [out('runs', 'Runs', 'Ejecuciones', { col: true }), out('last_run_metrics', 'Last run metrics', 'Métricas de la última ejecución', { col: true })],
        auto: () => ({ runs: 0, last_run_metrics: '' }),
        actions: [{ id: 'log-run', label: L('Log run (params + metrics)', 'Registrar ejecución (parámetros + métricas)'), icon: 'insights', apply: (d) => ({ runs: (Number(d.runs) || 0) + 1, last_run_metrics: `auc=${(0.8 + Math.random() * 0.15).toFixed(3)} loss=${(Math.random() * 0.4).toFixed(3)}` }) }],
      },
      {
        id: 'pipelines', label: L('Pipelines', 'Canalizaciones'), singular: L('pipeline run', 'ejecución de canalización'), autoName: 'hex',
        fields: [
          region(),
          txt('template_uri', 'Pipeline template (YAML/JSON)', 'Plantilla de canalización', { def: 'gs://my-bucket/pipeline.yaml', req: true, col: true }),
          txt('output_dir', 'Output directory', 'Directorio de salida', { def: 'gs://my-bucket/output' }),
        ],
        status: { initial: 'Succeeded', via: 'Running', delay: 8000 },
      },
    ],
  },
  // ------------------------------------------------------------ VPC NETWORK
  {
    id: 'vpc', cat: 'networking', icon: 'lan', api: 'compute.googleapis.com',
    label: L('VPC network', 'Red de VPC'), desc: L('Virtual Private Cloud networks, subnets and firewall', 'Redes de nube privada virtual, subredes y firewall'),
    types: [
      {
        id: 'networks', label: L('VPC networks', 'Redes de VPC'), singular: L('VPC network', 'red de VPC'), cli: 'compute networks',
        fields: [
          sel('subnet_mode', 'Subnet creation mode', 'Modo de creación de subredes', ['auto', 'custom'], { col: true }),
          sel('routing_mode', 'Dynamic routing mode', 'Modo de enrutamiento dinámico', ['REGIONAL', 'GLOBAL'], { col: true, flag: 'bgp-routing-mode' }),
          sel('mtu', 'Maximum transmission unit (MTU)', 'Unidad máxima de transmisión (MTU)', ['1460', '1500', '8896'], { col: true }),
          bool('ula_internal_ipv6', 'Configure IPv6 ULA internal range', 'Configurar rango interno IPv6 ULA'),
          DESC(),
        ],
      },
      {
        id: 'subnets', label: L('Subnets', 'Subredes'), singular: L('subnet', 'subred'), cli: 'compute networks subnets',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, imm: true, onDelete: 'cascade', def: 'default' }),
          region(),
          txt('ip_range', 'IPv4 range', 'Rango IPv4', { req: true, def: '10.10.0.0/24', col: true, pattern: '^\\d{1,3}(\\.\\d{1,3}){3}/\\d{1,2}$', flag: 'range' }),
          sel('stack_type', 'IP stack type', 'Tipo de pila IP', ['IPV4_ONLY', 'IPV4_IPV6']),
          bool('private_google_access', 'Private Google Access', 'Acceso privado a Google', false, { col: true, flag: 'enable-private-ip-google-access' }),
          bool('flow_logs', 'Flow logs', 'Registros de flujo', false, { flag: 'enable-flow-logs' }),
        ],
        scope: (d) => d.region,
        outputs: [out('gateway', 'Gateway', 'Puerta de enlace', { col: true })],
        auto: (d) => ({ gateway: (d.ip_range || '').replace(/\d+\/\d+$/, '1') }),
      },
      {
        id: 'firewall', label: L('Firewall', 'Firewall'), singular: L('firewall rule', 'regla de firewall'), cli: 'compute firewall-rules',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, imm: true, onDelete: 'cascade', def: 'default' }),
          sel('direction', 'Direction of traffic', 'Dirección del tráfico', ['INGRESS', 'EGRESS'], { col: true }),
          sel('action', 'Action on match', 'Acción en caso de coincidencia', ['allow', 'deny'], { col: true }),
          num('priority', 'Priority', 'Prioridad', 1000, { min: 0, max: 65535, col: true }),
          sel('targets', 'Targets', 'Destinos', ['All instances in the network', 'Specified target tags', 'Specified service account']),
          list('target_tags', 'Target tags', 'Etiquetas de destino', { showIf: ['targets', 'Specified target tags'], col: true }),
          list('source_ranges', 'Source IPv4 ranges', 'Rangos IPv4 de origen', { def: ['0.0.0.0/0'], col: true }),
          list('protocols_ports', 'Protocols and ports', 'Protocolos y puertos', { def: ['tcp:22'], col: true, flag: 'allow', help: L('Examples: tcp:22, tcp:80-443, udp:53, icmp, all', 'Ejemplos: tcp:22, tcp:80-443, udp:53, icmp, all') }),
          bool('logs', 'Logs', 'Registros', false, { flag: 'enable-logging' }),
          bool('disabled', 'Disabled', 'Inhabilitada', false),
          DESC(),
        ],
      },
      {
        id: 'routes', label: L('Routes', 'Rutas'), singular: L('route', 'ruta'), cli: 'compute routes',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, imm: true, onDelete: 'cascade', def: 'default' }),
          txt('dest_range', 'Destination IPv4 range', 'Rango IPv4 de destino', { req: true, def: '0.0.0.0/0', col: true, flag: 'destination-range' }),
          num('priority', 'Priority', 'Prioridad', 1000, { min: 0, max: 65535, col: true }),
          list('tags', 'Instance tags', 'Etiquetas de instancia'),
          sel('next_hop', 'Next hop', 'Próximo salto', ['Default internet gateway', 'Specify an instance', 'Specify IP address', 'Specify VPN tunnel', 'Internal TCP/UDP load balancer', 'Network Connectivity Center hub'], { col: true }),
          txt('next_hop_value', 'Next hop value', 'Valor del próximo salto'),
          sel('route_type', 'Route type', 'Tipo de ruta', ['Static (custom)', 'Dynamic (learned via BGP, read-only)', 'Subnet (system)', 'Peering (imported)'], { col: true }),
          DESC(),
        ],
      },
      {
        id: 'psc', label: L('Private Service Connect endpoints', 'Extremos de Private Service Connect'), singular: L('PSC endpoint', 'extremo PSC'), cli: 'compute forwarding-rules',
        fields: [
          sel('target_type', 'Target', 'Destino', ['All Google APIs (all-apis)', 'VPC-SC Google APIs (vpc-sc)', 'Published service (service attachment)'], { col: true, imm: true }),
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, imm: true, onDelete: 'cascade', def: 'default' }),
          sel('region', 'Region (published services)', 'Región (servicios publicados)', REGIONS, { showIf: ['target_type', 'Published service (service attachment)'] }),
          txt('target_service_attachment', 'Target service attachment', 'Adjunto de servicio de destino', { showIf: ['target_type', 'Published service (service attachment)'], def: 'projects/producer-prj/regions/europe-west1/serviceAttachments/sa-orders' }),
          txt('address', 'Internal IP address', 'Dirección IP interna', { def: '10.200.0.5', req: true, col: true, pattern: '^\\d{1,3}(\\.\\d{1,3}){3}$' }),
          bool('global_access', 'Global access', 'Acceso global'),
          txt('dns_name', 'Private DNS name (p.googleapis.com)', 'Nombre DNS privado (p.googleapis.com)'),
        ],
        outputs: [out('psc_connection_id', 'PSC connection ID', 'ID de conexión PSC', { col: true })],
        auto: () => ({ psc_connection_id: String(R.int(10000000, 99999999)) + String(R.int(10000000, 99999999)) }),
        status: { initial: 'ACCEPTED', via: 'PENDING' },
        estimate: () => 7.3,
      },
      {
        id: 'serviceattachments', label: L('Published services (PSC producer)', 'Servicios publicados (productor PSC)'), singular: L('service attachment', 'adjunto de servicio'), cli: 'compute service-attachments',
        fields: [
          region(),
          txt('producer_forwarding_rule', 'Producer forwarding rule (internal LB)', 'Regla de reenvío del productor (LB interno)', { req: true, def: 'ilb-orders', col: true }),
          list('nat_subnets', 'PSC NAT subnets', 'Subredes NAT de PSC', { def: ['psc-nat-subnet'] }),
          sel('connection_preference', 'Connection preference', 'Preferencia de conexión', ['ACCEPT_AUTOMATIC', 'ACCEPT_MANUAL'], { col: true }),
          list('consumer_accept_list', 'Accepted consumer projects (project=limit)', 'Proyectos consumidores aceptados (proyecto=límite)'),
          bool('enable_proxy_protocol', 'Proxy protocol', 'Protocolo proxy'),
        ],
        outputs: [out('uri', 'Service attachment URI', 'URI del adjunto', { col: true })],
        auto: (d, c) => ({ uri: `projects/${c.project}/regions/${d.region}/serviceAttachments/${d.__name}` }),
        estimate: () => 0,
      },
      {
        id: 'addresses', label: L('IP addresses', 'Direcciones IP'), singular: L('IP address', 'dirección IP'), cli: 'compute addresses',
        fields: [
          sel('address_type', 'Type', 'Tipo', ['External', 'Internal'], { col: true }),
          sel('network_tier', 'Network Service Tier', 'Nivel de servicio de red', ['PREMIUM', 'STANDARD']),
          sel('ip_version', 'IP version', 'Versión de IP', ['IPv4', 'IPv6']),
          sel('scope', 'Type (scope)', 'Alcance', ['Regional', 'Global'], { col: true }),
          sel('region', 'Region', 'Región', REGIONS, { showIf: ['scope', 'Regional'], col: true }),
          ref('attached_to', 'Attached to', 'Conectada a', 'compute.instances', { allowNone: true, onDelete: 'null', col: true }),
        ],
        outputs: [out('address', 'IP address', 'Dirección IP', { col: true })],
        auto: (d) => ({ address: d.address_type === 'Internal' ? R.ipInt() : R.ipExt() }),
        status: { initial: 'RESERVED' },
        estimate: (d) => d.attached_to ? 3.65 : 7.3,
      },
      {
        id: 'peerings', label: L('VPC network peering', 'Intercambio de tráfico entre redes de VPC'), singular: L('peering connection', 'conexión de intercambio'), cli: 'compute networks peerings',
        fields: [
          ref('network', 'Your VPC network', 'Tu red de VPC', 'vpc.networks', { req: true, col: true, onDelete: 'cascade' }),
          txt('peer_project', 'Peered project ID', 'ID del proyecto con intercambio', { req: true, col: true }),
          txt('peer_network', 'Peered VPC network', 'Red de VPC con intercambio', { req: true, col: true }),
          bool('export_custom_routes', 'Export custom routes', 'Exportar rutas personalizadas'),
          bool('import_custom_routes', 'Import custom routes', 'Importar rutas personalizadas'),
        ],
        status: { initial: 'ACTIVE', via: 'INACTIVE' },
      },
    ],
  },
  // ------------------------------------------------------------ NETWORK SERVICES
  {
    id: 'netservices', cat: 'networking', icon: 'router', api: 'compute.googleapis.com',
    label: L('Network services', 'Servicios de red'), desc: L('Load balancing, Cloud DNS, Cloud NAT, Cloud CDN, Cloud Armor and VPN', 'Balanceo de cargas, Cloud DNS, Cloud NAT, Cloud CDN, Cloud Armor y VPN'),
    types: [
      {
        id: 'loadbalancers', label: L('Load balancing', 'Balanceo de cargas'), singular: L('load balancer', 'balanceador de cargas'), cli: 'compute load-balancers',
        fields: [
          sel('lb_type', 'Type of load balancer', 'Tipo de balanceador', ['Application Load Balancer (HTTP/S)', 'Network Load Balancer (proxy)', 'Network Load Balancer (passthrough)'], { col: true, imm: true }),
          sel('facing', 'Public facing or internal', 'Público o interno', ['Public facing (external)', 'Internal'], { col: true }),
          sel('deployment', 'Global or single region', 'Global o de una sola región', ['Global', 'Single region']),
          sel('region', 'Region', 'Región', REGIONS, { showIf: ['deployment', 'Single region'] }),
          sel('protocol', 'Frontend protocol', 'Protocolo de frontend', ['HTTP', 'HTTPS', 'TCP', 'UDP', 'SSL'], { col: true }),
          num('port', 'Port', 'Puerto', 80, { min: 1, max: 65535 }),
          sel('backend_type', 'Backend type', 'Tipo de backend', ['Instance group', 'Serverless NEG (Cloud Run)', 'Backend bucket', 'Zonal NEG', 'Internet NEG']),
          txt('backend', 'Backend', 'Backend', { req: true, def: 'my-instance-group' }),
          txt('health_check', 'Health check', 'Verificación de estado', { def: 'http-basic-check' }),
          bool('cdn', 'Enable Cloud CDN', 'Habilitar Cloud CDN', false, { col: true }),
          ref('security_policy', 'Cloud Armor policy', 'Política de Cloud Armor', 'netservices.armor', { allowNone: true, onDelete: 'null' }),
        ],
        outputs: [out('frontend_ip', 'Frontend IP', 'IP de frontend', { col: true })],
        auto: () => ({ frontend_ip: R.ipExt() }),
        estimate: () => 18.26,
      },
      {
        id: 'dnszones', label: L('Cloud DNS', 'Cloud DNS'), singular: L('zone', 'zona'), cli: 'dns managed-zones',
        fields: [
          txt('dns_name', 'DNS name', 'Nombre de DNS', { req: true, def: 'example.com.', col: true, imm: true, pattern: '^([a-z0-9-]+\\.)+$', help: L('Must end with a dot', 'Debe terminar con un punto') }),
          sel('visibility', 'Zone type', 'Tipo de zona', ['public', 'private'], { col: true, imm: true }),
          sel('private_kind', 'Private zone kind', 'Clase de zona privada', ['Standard', 'Forwarding', 'Peering', 'Response policy (RPZ)', 'Service Directory'], { showIf: ['visibility', 'private'], col: true }),
          ref('private_network', 'Network (private zones)', 'Red (zonas privadas)', 'vpc.networks', { showIf: ['visibility', 'private'], allowNone: true, onDelete: 'null', flag: 'networks' }),
          list('forwarding_targets', 'Forwarding targets (on-prem DNS IPs)', 'Destinos de reenvío (IP de DNS locales)', { showIf: ['private_kind', 'Forwarding'], flag: 'forwarding-targets', def: ['192.168.10.53', '192.168.20.53'] }),
          txt('target_network', 'Peering target network (project/network)', 'Red de destino del peering (proyecto/red)', { showIf: ['private_kind', 'Peering'], flag: 'target-network' }),
          bool('dnssec', 'DNSSEC', 'DNSSEC', false, { col: true }),
          DESC(),
        ],
        outputs: [out('name_servers', 'Name servers', 'Servidores de nombres')],
        auto: () => { const n = R.int(1, 9); return { name_servers: [`ns-cloud-a${n}.googledomains.com.`, `ns-cloud-b${n}.googledomains.com.`, `ns-cloud-c${n}.googledomains.com.`, `ns-cloud-d${n}.googledomains.com.`].join(', ') }; },
        estimate: () => 0.2,
      },
      {
        id: 'dnsrecords', label: L('DNS record sets', 'Conjuntos de registros DNS'), singular: L('record set', 'conjunto de registros'), cli: 'dns record-sets',
        namePattern: '^([a-z0-9*_-]+\\.)+$', nameLabel: L('DNS name', 'Nombre de DNS'), nameHelp: L('Fully qualified, ending with a dot. E.g. www.example.com.', 'Completo, terminado en punto. Ej. www.example.com.'),
        fields: [
          ref('zone', 'Zone', 'Zona', 'netservices.dnszones', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('record_type', 'Resource record type', 'Tipo de registro', ['A', 'AAAA', 'CNAME', 'MX', 'TXT', 'NS', 'SRV', 'CAA', 'PTR'], { col: true, imm: true, flag: 'type' }),
          num('ttl', 'TTL (seconds)', 'TTL (segundos)', 300, { min: 0, col: true }),
          list('rrdatas', 'Data', 'Datos', { req: true, def: ['203.0.113.10'], col: true }),
        ],
        scope: (d) => `${d.zone}/${d.record_type}`,
      },
      {
        id: 'dnspolicies', label: L('DNS server policies', 'Políticas de servidor DNS'), singular: L('DNS policy', 'política DNS'), cli: 'dns policies',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, onDelete: 'cascade', def: 'default', flag: 'networks' }),
          bool('inbound_forwarding', 'Inbound query forwarding (on-prem -> Cloud DNS)', 'Reenvío de consultas entrantes (local -> Cloud DNS)', true, { col: true, flag: 'enable-inbound-forwarding' }),
          bool('logging', 'DNS query logging', 'Registro de consultas DNS', false, { flag: 'enable-logging' }),
          list('alternative_name_servers', 'Alternative name servers', 'Servidores de nombres alternativos', { flag: 'alternative-name-servers' }),
          DESC(),
        ],
        outputs: [out('inbound_ips', 'Inbound forwarder IPs', 'IP de reenvío entrante', { col: true })],
        auto: (d) => ({ inbound_ips: d.inbound_forwarding ? `${R.ipInt()}, ${R.ipInt()}` : '' }),
      },
      {
        id: 'healthchecks', label: L('Health checks', 'Verificaciones de estado'), singular: L('health check', 'verificación de estado'), cli: 'compute health-checks',
        fields: [
          sel('protocol', 'Protocol', 'Protocolo', ['HTTP', 'HTTPS', 'HTTP2', 'TCP', 'SSL', 'GRPC'], { col: true, imm: true }),
          sel('scope', 'Scope', 'Alcance', ['Global', 'Regional']),
          num('port', 'Port', 'Puerto', 80, { min: 1, max: 65535, col: true }),
          txt('request_path', 'Request path', 'Ruta de la solicitud', { def: '/healthz', col: true }),
          num('check_interval', 'Check interval (s)', 'Intervalo (s)', 5, { min: 1, max: 300 }),
          num('timeout', 'Timeout (s)', 'Tiempo de espera (s)', 5, { min: 1, max: 300 }),
          num('healthy_threshold', 'Healthy threshold', 'Umbral correcto', 2, { min: 1, max: 10 }),
          num('unhealthy_threshold', 'Unhealthy threshold', 'Umbral incorrecto', 2, { min: 1, max: 10 }),
          bool('logging', 'Logs', 'Registros', false, { flag: 'enable-logging' }),
        ],
      },
      {
        id: 'backendservices', label: L('Backend services (Cloud CDN, IAP)', 'Servicios de backend (Cloud CDN, IAP)'), singular: L('backend service', 'servicio de backend'), cli: 'compute backend-services',
        fields: [
          sel('load_balancing_scheme', 'Load balancing scheme', 'Esquema de balanceo', ['EXTERNAL_MANAGED', 'INTERNAL_MANAGED', 'EXTERNAL', 'INTERNAL'], { col: true, imm: true }),
          sel('protocol', 'Protocol', 'Protocolo', ['HTTP', 'HTTPS', 'HTTP2', 'TCP', 'GRPC'], { col: true }),
          list('backends', 'Backends (instance groups / NEGs)', 'Backends (grupos de instancias / NEG)', { def: ['ig-web-europe-west1'], col: true }),
          ref('health_check', 'Health check', 'Verificación de estado', 'netservices.healthchecks', { allowNone: true, onDelete: 'null', flag: 'health-checks' }),
          num('timeout', 'Timeout (s)', 'Tiempo de espera (s)', 30, { min: 1 }),
          sel('session_affinity', 'Session affinity', 'Afinidad de sesión', ['NONE', 'CLIENT_IP', 'GENERATED_COOKIE', 'HTTP_COOKIE']),
          bool('enable_cdn', 'Enable Cloud CDN', 'Habilitar Cloud CDN', false, { col: true, flag: 'enable-cdn' }),
          sel('cache_mode', 'CDN cache mode', 'Modo de caché de CDN', ['CACHE_ALL_STATIC', 'USE_ORIGIN_HEADERS', 'FORCE_CACHE_ALL'], { showIf: ['enable_cdn', true], flag: 'cache-mode' }),
          num('default_ttl', 'CDN default TTL (s)', 'TTL predeterminado de CDN (s)', 3600, { min: 0, showIf: ['enable_cdn', true], flag: 'default-ttl' }),
          ref('security_policy', 'Cloud Armor policy', 'Política de Cloud Armor', 'netservices.armor', { allowNone: true, onDelete: 'null' }),
          bool('iap', 'Identity-Aware Proxy (IAP)', 'Identity-Aware Proxy (IAP)', false, { col: true }),
          bool('logging', 'Request logging', 'Registro de solicitudes', true, { flag: 'enable-logging' }),
        ],
        actions: [{ id: 'invalidate-cdn-cache', label: L('Invalidate CDN cache', 'Invalidar caché de CDN'), icon: 'delete_sweep', inc: 'cache_invalidations' }],
        estimate: (d) => (d.enable_cdn ? 20 : 0),
      },
      {
        id: 'backendbuckets', label: L('Backend buckets (Cloud CDN)', 'Buckets de backend (Cloud CDN)'), singular: L('backend bucket', 'bucket de backend'), cli: 'compute backend-buckets',
        fields: [
          ref('gcs_bucket', 'Cloud Storage bucket', 'Bucket de Cloud Storage', 'storage.buckets', { req: true, col: true, onDelete: 'restrict', flag: 'gcs-bucket-name' }),
          bool('enable_cdn', 'Enable Cloud CDN', 'Habilitar Cloud CDN', true, { col: true, flag: 'enable-cdn' }),
          sel('cache_mode', 'Cache mode', 'Modo de caché', ['CACHE_ALL_STATIC', 'USE_ORIGIN_HEADERS', 'FORCE_CACHE_ALL'], { flag: 'cache-mode' }),
          num('default_ttl', 'Default TTL (s)', 'TTL predeterminado (s)', 3600, { min: 0, flag: 'default-ttl' }),
          bool('signed_urls', 'Signed URLs / cookies', 'URL / cookies firmadas'),
          DESC(),
        ],
        actions: [{ id: 'invalidate-cdn-cache', label: L('Invalidate CDN cache', 'Invalidar caché de CDN'), icon: 'delete_sweep', inc: 'cache_invalidations' }],
        estimate: (d) => (d.enable_cdn ? 20 : 0),
      },
      {
        id: 'sslcerts', label: L('SSL certificates (classic)', 'Certificados SSL (clásicos)'), singular: L('SSL certificate', 'certificado SSL'), cli: 'compute ssl-certificates',
        fields: [
          sel('cert_type', 'Type', 'Tipo', ['Google-managed', 'Self-managed'], { col: true, imm: true }),
          list('domains', 'Domains', 'Dominios', { def: ['www.example.com'], col: true, showIf: ['cert_type', 'Google-managed'] }),
          code('certificate', 'Certificate (PEM)', 'Certificado (PEM)', { showIf: ['cert_type', 'Self-managed'], def: '-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----' }),
          pass('private_key', 'Private key (PEM)', 'Clave privada (PEM)', { showIf: ['cert_type', 'Self-managed'] }),
        ],
        outputs: [out('expire_time', 'Expires', 'Vence', { col: true })],
        auto: () => ({ expire_time: new Date(Date.now() + 90 * 864e5).toISOString().slice(0, 10) }),
        status: { initial: 'ACTIVE', via: 'PROVISIONING', delay: 6000 },
      },
      {
        id: 'nat', label: L('Cloud NAT', 'Cloud NAT'), singular: L('NAT gateway', 'puerta de enlace NAT'), cli: 'compute routers nats',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, imm: true, onDelete: 'cascade', def: 'default' }),
          region(),
          txt('router', 'Cloud Router', 'Cloud Router', { def: 'nat-router', req: true, col: true }),
          sel('ip_allocation', 'Cloud NAT IP addresses', 'Direcciones IP de Cloud NAT', ['Automatic (recommended)', 'Manual']),
          sel('source', 'Source endpoint type', 'Tipo de extremo de origen', ['All subnets primary and secondary ranges', 'Primary ranges only', 'Custom']),
          bool('logging', 'Logging', 'Registro'),
        ],
        status: { initial: 'RUNNING' },
        estimate: () => 32.85,
      },
      {
        id: 'armor', label: L('Cloud Armor policies', 'Políticas de Cloud Armor'), singular: L('security policy', 'política de seguridad'), cli: 'compute security-policies',
        fields: [
          sel('policy_type', 'Policy type', 'Tipo de política', ['Backend security policy', 'Edge security policy'], { col: true }),
          sel('default_action', 'Default rule action', 'Acción predeterminada', ['Allow', 'Deny (403)', 'Deny (404)', 'Deny (502)'], { col: true }),
          code('rules', 'Rules (priority action expression)', 'Reglas (prioridad acción expresión)', { def: "1000 deny(403) origin.region_code == 'XX'\n2000 allow evaluatePreconfiguredExpr('xss-stable')" }),
          bool('adaptive_protection', 'Adaptive Protection', 'Protección adaptable'),
          DESC(),
        ],
        estimate: () => 5,
      },
      {
        id: 'vpn', label: L('Cloud VPN', 'Cloud VPN'), singular: L('VPN gateway', 'puerta de enlace de VPN'), cli: 'compute vpn-gateways',
        fields: [
          sel('vpn_type', 'VPN option', 'Opción de VPN', ['High-availability (HA) VPN', 'Classic VPN'], { col: true, imm: true }),
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, onDelete: 'cascade', def: 'default' }),
          region(),
          sel('stack_type', 'IP stack type', 'Tipo de pila IP', ['IPV4_ONLY', 'IPV4_IPV6'], { showIf: ['vpn_type', 'High-availability (HA) VPN'] }),
          txt('peer_ip', 'Peer VPN gateway IP', 'IP de la puerta de enlace par', { req: true, def: '203.0.113.1', col: true, showIf: ['vpn_type', 'Classic VPN'] }),
          sel('ike_version', 'IKE version', 'Versión de IKE', ['IKEv2', 'IKEv1'], { showIf: ['vpn_type', 'Classic VPN'] }),
          pass('shared_secret', 'IKE pre-shared key', 'Clave precompartida de IKE', { req: true, showIf: ['vpn_type', 'Classic VPN'] }),
          list('remote_ranges', 'Remote network IP ranges', 'Rangos IP de la red remota', { def: ['192.168.0.0/16'], showIf: ['vpn_type', 'Classic VPN'] }),
        ],
        outputs: [out('interfaces', 'Gateway interfaces (HA: 2 public IPs)', 'Interfaces (HA: 2 IP públicas)', { col: true })],
        auto: (d) => ({ interfaces: d.vpn_type === 'Classic VPN' ? R.ipExt() : `0=${R.ipExt()}, 1=${R.ipExt()}` }),
        statusFor: (d) => (d.vpn_type === 'Classic VPN' ? 'ESTABLISHED' : 'READY'),
        status: { initial: 'ESTABLISHED', via: 'FIRST_HANDSHAKE' },
        estimate: (d) => (d.vpn_type === 'Classic VPN' ? 36.5 : 0),
      },
    ],
  },
  // ------------------------------------------------------------ IAM
  {
    id: 'iam', cat: 'security', icon: 'admin_panel_settings', api: null,
    label: L('IAM & Admin', 'IAM y administración'), desc: L('Identity and Access Management', 'Administración de identidades y accesos'),
    types: [
      {
        id: 'policy', label: L('IAM', 'IAM'), singular: L('principal', 'principal'), cli: 'projects iam-policy',
        namePattern: '^(\\S+@\\S+\\.\\S+|allUsers|allAuthenticatedUsers|domain:\\S+)$', nameLabel: L('New principals', 'Principales nuevas'),
        nameHelp: L('E.g. user@example.com, group@example.com, sa@project.iam.gserviceaccount.com', 'Ej. usuario@ejemplo.com, grupo@ejemplo.com, sa@proyecto.iam.gserviceaccount.com'),
        fields: [
          sel('principal_type', 'Principal type', 'Tipo de principal', ['user', 'group', 'serviceAccount', 'domain', 'allUsers'], { col: true }),
          multi('roles', 'Roles', 'Roles', ROLES, { req: true, col: true, def: ['roles/viewer'], flag: 'role' }),
          txt('condition', 'IAM condition (CEL, optional)', 'Condición de IAM (CEL, opcional)', { col: true, help: L('E.g. request.time < timestamp("2027-01-01T00:00:00Z") or resource.name.startsWith("projects/_/buckets/logs")', 'Ej. request.time < timestamp("2027-01-01T00:00:00Z") o resource.name.startsWith("projects/_/buckets/logs")') }),
          txt('condition_title', 'Condition title', 'Título de la condición'),
        ],
      },
      {
        id: 'serviceaccounts', label: L('Service accounts', 'Cuentas de servicio'), singular: L('service account', 'cuenta de servicio'), cli: 'iam service-accounts',
        namePattern: '^[a-z][a-z0-9-]{4,28}[a-z0-9]$', nameLabel: L('Service account ID', 'ID de la cuenta de servicio'),
        fields: [
          txt('display_name', 'Service account name', 'Nombre de la cuenta de servicio', { col: true }),
          DESC(),
        ],
        outputs: [out('email', 'Email', 'Correo electrónico', { col: true }), out('unique_id', 'Unique ID', 'ID único')],
        auto: (d, c) => ({ email: `${d.__name}@${c.project}.iam.gserviceaccount.com`, unique_id: String(R.int(100000000, 999999999)) + String(R.int(100000000, 999999999)) }),
        status: { initial: 'ENABLED' },
        actions: [A.disable(), A.enable()],
      },
      {
        id: 'keys', label: L('Service account keys', 'Claves de cuentas de servicio'), singular: L('key', 'clave'), cli: 'iam service-accounts keys', autoName: 'hex',
        fields: [
          ref('service_account', 'Service account', 'Cuenta de servicio', 'iam.serviceaccounts', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true, flag: 'iam-account' }),
          sel('key_type', 'Key type', 'Tipo de clave', ['JSON', 'P12'], { col: true }),
        ],
        outputs: [out('expires', 'Key expiration date', 'Fecha de vencimiento', { col: true })],
        auto: () => ({ expires: '9999-12-31' }),
        status: { initial: 'ENABLED' },
        actions: [A.disable(), A.enable()],
      },
      {
        id: 'roles', label: L('Roles (custom)', 'Roles (personalizados)'), singular: L('role', 'rol'), cli: 'iam roles',
        namePattern: '^[a-zA-Z0-9_.]{3,64}$', nameLabel: L('Role ID', 'ID del rol'),
        fields: [
          txt('title', 'Title', 'Título', { req: true, col: true }),
          DESC(),
          sel('stage', 'Role launch stage', 'Etapa de lanzamiento', ['ALPHA', 'BETA', 'GA', 'DISABLED'], { col: true, flag: 'stage' }),
          list('permissions', 'Assigned permissions', 'Permisos asignados', { req: true, def: ['compute.instances.get', 'compute.instances.list'], flag: 'permissions' }),
        ],
      },
      {
        id: 'wif', label: L('Workload Identity Federation', 'Federación de identidades para cargas de trabajo'), singular: L('pool', 'grupo'), cli: 'iam workload-identity-pools',
        fields: [
          txt('display_name', 'Name', 'Nombre', { col: true }),
          sel('location', 'Location', 'Ubicación', ['global'], { imm: true }),
          sel('provider', 'Provider', 'Proveedor', ['OpenID Connect (OIDC)', 'AWS', 'SAML', 'GitHub Actions (OIDC)', 'GitLab CI (OIDC)', 'Azure Entra ID (OIDC)', 'Kubernetes / EKS (OIDC)'], { col: true }),
          txt('issuer_uri', 'Issuer (URL)', 'Emisor (URL)', { def: 'https://token.actions.githubusercontent.com' }),
          txt('attribute_mapping', 'Attribute mapping', 'Asignación de atributos', { def: 'google.subject=assertion.sub' }),
          txt('attribute_condition', 'Attribute condition (CEL)', 'Condición de atributos (CEL)', { def: "assertion.repository_owner == 'my-org'" }),
          num('session_duration', 'Session duration (s)', 'Duración de la sesión (s)', 3600, { min: 900, max: 43200 }),
          DESC(),
        ],
        outputs: [out('principal_set', 'Principal set (for IAM bindings)', 'Conjunto de principales (para IAM)', { col: true })],
        auto: (d, c) => ({ principal_set: `principalSet://iam.googleapis.com/projects/${c.projectNumber}/locations/global/workloadIdentityPools/${d.__name}/*` }),
        status: { initial: 'ACTIVE' },
        actions: [A.disable(['ACTIVE'], 'DISABLED'), A.enable(['DISABLED'], 'ACTIVE')],
      },
      {
        id: 'wifproviders', label: L('Workload identity pool providers', 'Proveedores de grupos de identidades'), singular: L('provider', 'proveedor'), cli: 'iam workload-identity-pools providers',
        fields: [
          ref('pool', 'Workload identity pool', 'Grupo de identidades para cargas de trabajo', 'iam.wif', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true, flag: 'workload-identity-pool' }),
          sel('provider_type', 'Provider type', 'Tipo de proveedor', ['oidc', 'aws', 'saml', 'x509'], { col: true, imm: true }),
          txt('issuer_uri', 'Issuer URI', 'URI del emisor', { def: 'https://token.actions.githubusercontent.com', showIf: ['provider_type', 'oidc'], col: true }),
          list('allowed_audiences', 'Allowed audiences', 'Audiencias permitidas', { showIf: ['provider_type', 'oidc'] }),
          txt('account_id', 'AWS account ID', 'ID de cuenta de AWS', { showIf: ['provider_type', 'aws'] }),
          code('idp_metadata', 'SAML IdP metadata (XML)', 'Metadatos del IdP SAML (XML)', { showIf: ['provider_type', 'saml'] }),
          txt('attribute_mapping', 'Attribute mapping', 'Asignación de atributos', { def: 'google.subject=assertion.sub,attribute.repository=assertion.repository', flag: 'attribute-mapping' }),
          txt('attribute_condition', 'Attribute condition (CEL)', 'Condición de atributos (CEL)', { def: "assertion.repository_owner == 'my-org'", flag: 'attribute-condition' }),
        ],
        status: { initial: 'ACTIVE' },
        actions: [A.disable(['ACTIVE'], 'DISABLED'), A.enable(['DISABLED'], 'ACTIVE')],
      },
      {
        id: 'sabindings', label: L('Service account IAM (impersonation / Workload Identity)', 'IAM de cuentas de servicio (suplantación / Workload Identity)'), singular: L('binding', 'vinculación'),
        namePattern: '^\\S{3,300}$', nameLabel: L('Member', 'Miembro'),
        nameHelp: L('E.g. serviceAccount:PROJECT.svc.id.goog[namespace/ksa] or principalSet://iam.googleapis.com/.../attribute.repository/org/repo', 'Ej. serviceAccount:PROYECTO.svc.id.goog[namespace/ksa] o principalSet://iam.googleapis.com/.../attribute.repository/org/repo'),
        fields: [
          ref('service_account', 'Service account', 'Cuenta de servicio', 'iam.serviceaccounts', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('role', 'Role', 'Rol', ['roles/iam.workloadIdentityUser', 'roles/iam.serviceAccountTokenCreator', 'roles/iam.serviceAccountUser', 'roles/iam.serviceAccountAdmin'], { col: true }),
          txt('condition', 'Condition (CEL, optional)', 'Condición (CEL, opcional)'),
        ],
      },
      {
        id: 'orgpolicies', label: L('Organization policies', 'Políticas de la organización'), singular: L('policy', 'política'), cli: 'resource-manager org-policies',
        namePattern: '^[a-zA-Z0-9_./]{3,128}$', nameLabel: L('Constraint', 'Restricción'),
        nameHelp: L('E.g. compute.vmExternalIpAccess', 'Ej. compute.vmExternalIpAccess'),
        fields: [
          sel('enforcement', 'Policy enforcement', 'Aplicación de la política', ['Enforced', 'Not enforced', 'Allow all', 'Deny all', 'Custom'], { col: true }),
          list('values', 'Values', 'Valores', { col: true }),
          sel('inheritance', 'Inheritance', 'Herencia', ['Inherit parent\'s policy', 'Override parent\'s policy', 'Merge with parent']),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ SECRET MANAGER
  {
    id: 'secrets', cat: 'security', icon: 'key', api: 'secretmanager.googleapis.com', apiTitle: 'Secret Manager API',
    label: L('Secret Manager'), desc: L('Store API keys, passwords and certificates', 'Almacenar claves de API, contraseñas y certificados'),
    types: [
      {
        id: 'secrets', label: L('Secrets', 'Secretos'), singular: L('secret', 'secreto'), cli: 'secrets',
        namePattern: '^[A-Za-z0-9_-]{1,255}$',
        fields: [
          pass('secret_value', 'Secret value', 'Valor del secreto', { flag: 'data-file' }),
          sel('replication', 'Replication policy', 'Política de replicación', ['automatic', 'user-managed'], { col: true, imm: true, flag: 'replication-policy' }),
          multi('locations', 'Locations', 'Ubicaciones', REGIONS, { showIf: ['replication', 'user-managed'] }),
          sel('encryption', 'Encryption', 'Encriptación', ['Google-managed', 'Customer-managed (CMEK)']),
          kmsKey('encryption', 'Customer-managed (CMEK)', { flag: 'kms-key-name' }),
          ref('rotation_topic', 'Rotation notifications topic', 'Tema de notificaciones de rotación', 'pubsub.topics', { allowNone: true, onDelete: 'null', flag: 'topics' }),
          bool('rotation', 'Set rotation period', 'Establecer período de rotación'),
          sel('rotation_period', 'Rotation period', 'Período de rotación', ['30 days', '90 days', '180 days', '365 days'], { showIf: ['rotation', true] }),
          txt('expiration', 'Expiration (optional, YYYY-MM-DD)', 'Vencimiento (opcional, AAAA-MM-DD)'),
          LABELS(),
        ],
        spawnOnCreate: (d) => d.secret_value ? [{ type: 'secrets.versions', name: '1', data: { secret: d.__name, value: d.secret_value } }] : [],
      },
      {
        id: 'versions', label: L('Secret versions', 'Versiones del secreto'), singular: L('version', 'versión'), cli: 'secrets versions', createVerb: 'add', autoName: 'num',
        namePattern: '^[0-9]+$',
        fields: [
          ref('secret', 'Secret', 'Secreto', 'secrets.secrets', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          pass('value', 'Secret value', 'Valor del secreto', { req: true, flag: 'data-file' }),
        ],
        status: { initial: 'ENABLED' },
        actions: [A.disable(), A.enable(), { id: 'destroy', label: L('Destroy', 'Destruir'), icon: 'delete_forever', from: ['ENABLED', 'DISABLED'], to: 'DESTROYED' }],
      },
    ],
  },
  // ------------------------------------------------------------ KMS
  {
    id: 'kms', cat: 'security', icon: 'vpn_key', api: 'cloudkms.googleapis.com', apiTitle: 'Cloud Key Management Service (KMS) API',
    label: L('Key Management', 'Administración de claves'), desc: L('Manage cryptographic keys', 'Administrar claves criptográficas'),
    types: [
      {
        id: 'keyrings', label: L('Key rings', 'Llaveros'), singular: L('key ring', 'llavero'), cli: 'kms keyrings',
        namePattern: '^[A-Za-z0-9_-]{1,63}$',
        fields: [sel('location', 'Location', 'Ubicación', ['global', ...MULTI_REGIONS.map(m => m.toLowerCase()), ...REGIONS], { col: true, imm: true })],
      },
      {
        id: 'keys', label: L('Keys', 'Claves'), singular: L('key', 'clave'), cli: 'kms keys',
        namePattern: '^[A-Za-z0-9_-]{1,63}$',
        fields: [
          ref('keyring', 'Key ring', 'Llavero', 'kms.keyrings', { req: true, col: true, imm: true, parent: true }),
          sel('location', 'Location', 'Ubicación', ['global', ...MULTI_REGIONS.map(m => m.toLowerCase()), ...REGIONS], { imm: true }),
          sel('protection_level', 'Protection level', 'Nivel de protección', ['SOFTWARE', 'HSM', 'EXTERNAL'], { col: true }),
          sel('purpose', 'Purpose', 'Propósito', ['ENCRYPT_DECRYPT', 'ASYMMETRIC_SIGN', 'ASYMMETRIC_DECRYPT', 'MAC'], { col: true, imm: true }),
          sel('algorithm', 'Algorithm', 'Algoritmo', ['GOOGLE_SYMMETRIC_ENCRYPTION', 'RSA_SIGN_PKCS1_2048_SHA256', 'EC_SIGN_P256_SHA256', 'RSA_DECRYPT_OAEP_2048_SHA256', 'HMAC_SHA256'], { flag: 'default-algorithm' }),
          sel('rotation_period', 'Key rotation period', 'Período de rotación', ['90 days', '30 days', '365 days', 'Never (manual rotation)'], { col: true }),
          num('destroy_scheduled_days', 'Scheduled for destruction duration (days)', 'Duración antes de destruir (días)', 30, { min: 1, max: 120, flag: 'destroy-scheduled-duration' }),
          LABELS(),
        ],
        outputs: [out('primary_version', 'Primary version', 'Versión principal', { col: true }), out('next_rotation', 'Next rotation', 'Próxima rotación', { col: true })],
        auto: (d) => ({ primary_version: '1', next_rotation: /^\d+/.test(d.rotation_period || '') ? new Date(Date.now() + parseInt(d.rotation_period, 10) * 864e5).toISOString().slice(0, 10) : '—' }),
        spawnOnCreate: (d) => [{ type: 'kms.versions', name: '1', data: { key: d.__name } }],
        status: { initial: 'ENABLED' },
        actions: [A.disable(), A.enable(), { id: 'rotate', label: L('Rotate key (new primary version)', 'Rotar clave (nueva versión principal)'), icon: 'autorenew', inc: 'version',
          apply: (d) => ({ primary_version: String((Number(d.primary_version) || 1) + 1), next_rotation: /^\d+/.test(d.rotation_period || '') ? new Date(Date.now() + parseInt(d.rotation_period, 10) * 864e5).toISOString().slice(0, 10) : '—' }),
          spawn: (r) => ({ type: 'kms.versions', name: String((Number(r.data.primary_version) || 2)), data: { key: r.name } }) }],
        estimate: (d) => (d.protection_level === 'HSM' ? 2.5 : 0.06),
      },
      {
        id: 'versions', label: L('Key versions', 'Versiones de clave'), singular: L('key version', 'versión de clave'), cli: 'kms keys versions', autoName: 'num', namePattern: '^[0-9]+$',
        fields: [ref('key', 'Key', 'Clave', 'kms.keys', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true })],
        status: { initial: 'ENABLED', via: 'PENDING_GENERATION', delay: 2000 },
        actions: [A.disable(), A.enable(), { id: 'destroy', label: L('Schedule destruction', 'Programar destrucción'), icon: 'delete_forever', from: ['ENABLED', 'DISABLED'], to: 'DESTROY_SCHEDULED' },
          { id: 'restore', label: L('Restore', 'Restaurar'), icon: 'settings_backup_restore', from: ['DESTROY_SCHEDULED'], to: 'DISABLED' }],
        estimate: () => 0.06,
      },
      {
        id: 'ekm', label: L('Autokey & EKM connections', 'Autokey y conexiones EKM'), singular: L('key handle / EKM connection', 'identificador de clave / conexión EKM'),
        fields: [
          sel('kind', 'Kind', 'Clase', ['Autokey key handle', 'External Key Manager (EKM) connection'], { col: true, imm: true }),
          sel('resource_type', 'Protected resource type', 'Tipo de recurso protegido', ['compute.googleapis.com/Disk', 'storage.googleapis.com/Bucket', 'bigquery.googleapis.com/Dataset', 'sqladmin.googleapis.com/Instance', 'secretmanager.googleapis.com/Secret'], { showIf: ['kind', 'Autokey key handle'], col: true }),
          sel('location', 'Location', 'Ubicación', REGIONS, { col: true }),
          txt('ekm_uri', 'External key manager URI (Thales, Fortanix...)', 'URI del gestor externo (Thales, Fortanix...)', { showIf: ['kind', 'External Key Manager (EKM) connection'] }),
        ],
        status: { initial: 'ACTIVE' },
      },
    ],
  },
  // ------------------------------------------------------------ SECURITY COMMAND CENTER
  {
    id: 'scc', cat: 'security', icon: 'shield', api: 'securitycenter.googleapis.com', apiTitle: 'Security Command Center API',
    label: L('Security Command Center'), desc: L('Security and risk management platform', 'Plataforma de seguridad y administración de riesgos'),
    types: [
      {
        id: 'findings', label: L('Findings', 'Resultados'), singular: L('finding', 'resultado'), autoName: 'hex',
        fields: [
          sel('category', 'Category', 'Categoría', ['PUBLIC_BUCKET_ACL', 'OPEN_FIREWALL', 'PUBLIC_IP_ADDRESS', 'MFA_NOT_ENFORCED', 'SQL_NO_ROOT_PASSWORD', 'SERVICE_ACCOUNT_KEY_NOT_ROTATED', 'MALWARE', 'OS_VULNERABILITY', 'CONTAINER_IMAGE_VULNERABILITY', 'GKE_PRIVILEGED_CONTAINER', 'GKE_RBAC_WILDCARD', 'KMS_KEY_NOT_ROTATED', 'BUCKET_CMEK_DISABLED', 'VPC_SC_VIOLATION'], { col: true }),
          sel('severity', 'Severity', 'Gravedad', ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'], { col: true }),
          txt('resource', 'Resource name', 'Nombre del recurso', { col: true }),
          sel('finding_class', 'Finding class', 'Clase', ['MISCONFIGURATION', 'VULNERABILITY', 'THREAT', 'OBSERVATION']),
        ],
        status: { initial: 'ACTIVE' },
        actions: [{ id: 'mute', label: L('Mute', 'Silenciar'), icon: 'notifications_off', from: ['ACTIVE'], to: 'MUTED' }, { id: 'inactivate', label: L('Set inactive', 'Marcar como inactivo'), icon: 'done', from: ['ACTIVE', 'MUTED'], to: 'INACTIVE' }],
      },
      {
        id: 'muteconfigs', label: L('Mute rules', 'Reglas de silenciamiento'), singular: L('mute rule', 'regla de silenciamiento'), cli: 'scc muteconfigs',
        fields: [
          txt('filter', 'Findings filter', 'Filtro de resultados', { req: true, def: 'category="OPEN_FIREWALL" AND resource.project_display_name="sandbox"', col: true }),
          sel('mute_type', 'Type', 'Tipo', ['STATIC', 'DYNAMIC'], { col: true }), DESC(),
        ],
      },
      {
        id: 'notifications', label: L('Continuous exports (Pub/Sub)', 'Exportaciones continuas (Pub/Sub)'), singular: L('notification config', 'configuración de notificación'), cli: 'scc notifications',
        fields: [
          ref('pubsub_topic', 'Pub/Sub topic', 'Tema de Pub/Sub', 'pubsub.topics', { req: true, col: true, onDelete: 'cascade' }),
          txt('filter', 'Filter', 'Filtro', { def: 'severity="HIGH" OR severity="CRITICAL"', col: true }), DESC(),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ ARTIFACT REGISTRY
  {
    id: 'artifacts', cat: 'devops', icon: 'deployed_code', api: 'artifactregistry.googleapis.com', apiTitle: 'Artifact Registry API',
    label: L('Artifact Registry'), desc: L('Store and manage build artifacts', 'Almacenar y administrar artefactos de compilación'),
    types: [
      {
        id: 'repositories', label: L('Repositories', 'Repositorios'), singular: L('repository', 'repositorio'), cli: 'artifacts repositories',
        fields: [
          sel('format', 'Format', 'Formato', ['Docker', 'Maven', 'npm', 'Python', 'Apt', 'Yum', 'Go', 'Generic'], { col: true, imm: true, flag: 'repository-format' }),
          sel('mode', 'Mode', 'Modo', ['Standard', 'Remote', 'Virtual'], { col: true, imm: true }),
          sel('location', 'Location', 'Ubicación', [...MULTI_REGIONS.map(m => m.toLowerCase()), ...REGIONS], { col: true, imm: true, def: 'us-central1' }),
          bool('immutable_tags', 'Immutable image tags', 'Etiquetas de imagen inmutables'),
          sel('cleanup', 'Cleanup policies', 'Políticas de limpieza', ['Delete artifacts', 'Dry run']),
          bool('vulnerability_scanning', 'Vulnerability scanning', 'Análisis de vulnerabilidades', true),
          DESC(), LABELS(),
        ],
        outputs: [out('url', 'Repository URL', 'URL del repositorio', { col: true })],
        auto: (d, c) => ({ url: `${d.location}-${(d.format || 'docker').toLowerCase()}.pkg.dev/${c.project}/${d.__name}` }),
        estimate: () => 0.5,
      },
      {
        id: 'images', label: L('Images / packages', 'Imágenes / paquetes'), singular: L('image', 'imagen'), cli: 'artifacts docker images',
        namePattern: '^[a-z0-9._/-]{1,255}$',
        fields: [
          ref('repository', 'Repository', 'Repositorio', 'artifacts.repositories', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          list('tags', 'Tags', 'Etiquetas', { def: ['latest'], col: true }),
          num('size_mb', 'Virtual size (MB)', 'Tamaño virtual (MB)', 120, { min: 0, col: true }),
        ],
        outputs: [out('digest', 'Digest', 'Resumen', { col: true }), out('vulnerabilities', 'Vulnerabilities (C/H/M/L)', 'Vulnerabilidades (C/A/M/B)', { col: true }), out('scanned_at', 'Last scan', 'Último análisis')],
        auto: () => ({ digest: `sha256:${R.hex(12)}`, vulnerabilities: `${R.int(0, 1)}/${R.int(0, 4)}/${R.int(0, 9)}/${R.int(0, 15)}`, scanned_at: new Date().toISOString() }),
        actions: [{ id: 'scan', label: L('Scan on demand', 'Analizar bajo demanda'), icon: 'bug_report', apply: () => ({ vulnerabilities: `${R.int(0, 1)}/${R.int(0, 3)}/${R.int(0, 8)}/${R.int(0, 12)}`, scanned_at: new Date().toISOString() }) },
          { id: 'attest', label: L('Create attestation (Binary Authorization)', 'Crear atestación (Autorización binaria)'), icon: 'verified_user', inc: 'attestations' }],
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD BUILD
  {
    id: 'cloudbuild', cat: 'devops', icon: 'build', api: 'cloudbuild.googleapis.com', apiTitle: 'Cloud Build API',
    label: L('Cloud Build'), desc: L('Continuous integration and delivery', 'Integración y entrega continuas'),
    types: [
      {
        id: 'triggers', label: L('Triggers', 'Activadores'), singular: L('trigger', 'activador'), cli: 'builds triggers',
        fields: [
          sel('region', 'Region', 'Región', ['global', ...REGIONS], { col: true }),
          DESC(),
          sel('event', 'Event', 'Evento', ['Push to a branch', 'Push new tag', 'Pull request', 'Manual invocation', 'Pub/Sub message', 'Webhook event'], { col: true }),
          txt('repository', 'Repository', 'Repositorio', { req: true, def: 'github.com/my-org/my-app', col: true, flag: 'repo-name' }),
          txt('branch', 'Branch (regex)', 'Rama (regex)', { def: '^main$', flag: 'branch-pattern' }),
          sel('config_type', 'Configuration', 'Configuración', ['Cloud Build configuration file (yaml or json)', 'Dockerfile', 'Buildpacks', 'Inline']),
          txt('config_path', 'Cloud Build configuration file location', 'Ubicación del archivo de configuración', { def: '/cloudbuild.yaml', flag: 'build-config' }),
          txt('service_account', 'Service account', 'Cuenta de servicio'),
          bool('disabled', 'Disabled', 'Inhabilitado'),
        ],
        actions: [{ id: 'run', label: L('Run', 'Ejecutar'), icon: 'play_arrow', spawn: (r) => ({ type: 'cloudbuild.builds', data: { trigger: r.name, source: r.data.repository, branch: (r.data.branch || 'main').replace(/[\^$]/g, '') } }) }],
      },
      {
        id: 'connections', label: L('Repositories (2nd gen connections)', 'Repositorios (conexiones de 2.ª gen.)'), singular: L('connection', 'conexión'), cli: 'builds connections',
        fields: [
          region(),
          sel('provider', 'Provider', 'Proveedor', ['GitHub', 'GitHub Enterprise', 'GitLab', 'GitLab Enterprise', 'Bitbucket Cloud', 'Bitbucket Data Center'], { col: true, imm: true }),
          txt('host_uri', 'Host URI (enterprise)', 'URI del host (enterprise)', { def: 'https://github.example.com' }),
          list('repositories', 'Linked repositories', 'Repositorios vinculados', { def: ['my-org/my-app'], col: true }),
          txt('token_secret', 'Token secret (Secret Manager)', 'Secreto del token (Secret Manager)', { def: 'projects/PROJECT/secrets/github-token/versions/latest' }),
        ],
        status: { initial: 'COMPLETE', via: 'PENDING_USER_OAUTH', delay: 5000 },
      },
      {
        id: 'workerpools', label: L('Private worker pools', 'Grupos de trabajadores privados'), singular: L('worker pool', 'grupo de trabajadores'), cli: 'builds worker-pools',
        fields: [
          region(),
          sel('worker_machine_type', 'Machine type', 'Tipo de máquina', ['e2-standard-4', 'e2-standard-8', 'e2-highcpu-32', 'n2-standard-8'], { col: true }),
          num('worker_disk_size', 'Disk size (GB)', 'Tamaño del disco (GB)', 100, { min: 100 }),
          txt('peered_network', 'Peered VPC network', 'Red de VPC con intercambio', { def: 'projects/PROJECT/global/networks/default', col: true }),
          bool('no_external_ip', 'No external IPs', 'Sin IP externas', true),
        ],
        status: { initial: 'RUNNING', via: 'CREATING', delay: 5000 },
        estimate: () => 0,
      },
      {
        id: 'builds', label: L('History', 'Historial'), singular: L('build', 'compilación'), cli: 'builds', createVerb: 'submit', autoName: 'uuid',
        fields: [
          ref('trigger', 'Trigger', 'Activador', 'cloudbuild.triggers', { allowNone: true, onDelete: 'null', col: true }),
          txt('source', 'Source', 'Origen', { def: './', col: true }),
          txt('branch', 'Ref', 'Referencia', { def: 'main', col: true }),
          txt('tag', 'Image tag (--tag)', 'Etiqueta de imagen (--tag)'),
          code('config', 'cloudbuild.yaml', 'cloudbuild.yaml', { def: "steps:\n- name: 'gcr.io/cloud-builders/docker'\n  args: ['build', '-t', 'us-docker.pkg.dev/$PROJECT_ID/repo/app', '.']\n" }),
        ],
        status: { initial: 'SUCCESS', via: 'WORKING', delay: 7000 },
        actions: [{ id: 'cancel', label: L('Cancel', 'Cancelar'), icon: 'cancel', from: ['WORKING', 'QUEUED'], to: 'CANCELLED' },
          { id: 'retry', label: L('Rebuild', 'Volver a compilar'), icon: 'replay', from: ['SUCCESS', 'FAILURE', 'CANCELLED'], via: 'WORKING', to: 'SUCCESS', delay: 7000 }],
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD SCHEDULER
  {
    id: 'scheduler', cat: 'devops', icon: 'schedule', api: 'cloudscheduler.googleapis.com', apiTitle: 'Cloud Scheduler API',
    label: L('Cloud Scheduler'), desc: L('Managed cron job service', 'Servicio administrado de trabajos cron'),
    types: [
      {
        id: 'jobs', label: L('Scheduler jobs', 'Trabajos del programador'), singular: L('job', 'trabajo'), cli: 'scheduler jobs',
        fields: [
          region({ flag: 'location' }), DESC(),
          txt('frequency', 'Frequency (unix-cron)', 'Frecuencia (unix-cron)', { req: true, def: '0 * * * *', col: true, flag: 'schedule' }),
          sel('timezone', 'Time zone', 'Zona horaria', TIMEZONES, { col: true, flag: 'time-zone' }),
          sel('target_type', 'Target type', 'Tipo de destino', ['HTTP', 'Pub/Sub', 'App Engine HTTP', 'Workflows via HTTP'], { col: true }),
          txt('url', 'URL', 'URL', { def: 'https://example.com/task', showIf: ['target_type', 'HTTP', 'Workflows via HTTP'], flag: 'uri' }),
          sel('http_method', 'HTTP method', 'Método HTTP', ['POST', 'GET', 'PUT', 'DELETE', 'PATCH'], { showIf: ['target_type', 'HTTP', 'App Engine HTTP'] }),
          ref('topic', 'Cloud Pub/Sub topic', 'Tema de Cloud Pub/Sub', 'pubsub.topics', { showIf: ['target_type', 'Pub/Sub'], allowNone: true, onDelete: 'null' }),
          area('body', 'Body', 'Cuerpo', { flag: 'message-body' }),
        ],
        status: { initial: 'ENABLED' },
        actions: [A.pause(['ENABLED']), A.resume(), { id: 'run', label: L('Force run', 'Forzar ejecución'), icon: 'play_arrow', from: ['ENABLED', 'PAUSED'], inc: 'runs' }],
        estimate: () => 0.1,
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD TASKS
  {
    id: 'tasks', cat: 'devops', icon: 'checklist', api: 'cloudtasks.googleapis.com', apiTitle: 'Cloud Tasks API',
    label: L('Cloud Tasks'), desc: L('Asynchronous task execution', 'Ejecución asíncrona de tareas'),
    types: [
      {
        id: 'queues', label: L('Queues', 'Colas'), singular: L('queue', 'cola'), cli: 'tasks queues',
        fields: [
          region({ flag: 'location' }),
          num('max_dispatches_per_second', 'Max dispatches per second', 'Envíos máximos por segundo', 500, { min: 1, col: true }),
          num('max_concurrent_dispatches', 'Max concurrent dispatches', 'Envíos simultáneos máximos', 1000, { min: 1, col: true }),
          num('max_attempts', 'Max attempts', 'Intentos máximos', 100, { min: -1 }),
          sel('min_backoff', 'Min backoff', 'Retirada mínima', ['0.1s', '1s', '10s']),
        ],
        status: { initial: 'RUNNING' },
        actions: [A.pause(['RUNNING']), A.resume('RUNNING'), { id: 'purge', label: L('Purge queue', 'Vaciar cola'), icon: 'delete_sweep', set: { tasks_in_queue: 0 } }],
      },
    ],
  },
  // ------------------------------------------------------------ WORKFLOWS
  {
    id: 'workflows', cat: 'devops', icon: 'linear_scale', api: 'workflows.googleapis.com', apiTitle: 'Workflows API',
    label: L('Workflows'), desc: L('Orchestrate services with serverless workflows', 'Orquestar servicios con flujos de trabajo sin servidores'),
    types: [
      {
        id: 'workflows', label: L('Workflows', 'Flujos de trabajo'), singular: L('workflow', 'flujo de trabajo'), cli: 'workflows', createVerb: 'deploy',
        fields: [
          region({ flag: 'location' }), DESC(),
          txt('service_account', 'Service account', 'Cuenta de servicio', { def: 'Compute Engine default service account' }),
          sel('call_log_level', 'Call log level', 'Nivel de registro de llamadas', ['Not specified', 'All calls', 'Errors only', 'No logging']),
          code('source', 'Definition (YAML)', 'Definición (YAML)', { def: 'main:\n  steps:\n  - getTime:\n      call: http.get\n      args:\n        url: https://timeapi.io/api/Time/current/zone?timeZone=UTC\n      result: t\n  - done:\n      return: ${t.body}\n' }),
        ],
        status: { initial: 'ACTIVE', via: 'DEPLOYING' },
        actions: [{ id: 'execute', label: L('Execute', 'Ejecutar'), icon: 'play_arrow', from: ['ACTIVE'], inc: 'executions' }],
      },
    ],
  },
  // ------------------------------------------------------------ LOGGING
  {
    id: 'logging', cat: 'operations', icon: 'receipt_long', api: 'logging.googleapis.com', apiTitle: 'Cloud Logging API',
    label: L('Logging', 'Logging'), desc: L('Store, search, analyze and alert on log data', 'Almacenar, buscar, analizar y alertar sobre registros'),
    extraNav: [{ route: '#/logs', label: L('Logs Explorer', 'Explorador de registros'), icon: 'search' }],
    types: [
      {
        id: 'sinks', label: L('Log Router (sinks)', 'Enrutador de registros (receptores)'), singular: L('sink', 'receptor'), cli: 'logging sinks',
        fields: [
          DESC(),
          sel('destination_type', 'Sink service', 'Servicio del receptor', ['Cloud Logging bucket', 'BigQuery dataset', 'Cloud Storage bucket', 'Pub/Sub topic', 'Splunk', 'Other project'], { col: true }),
          txt('destination', 'Sink destination', 'Destino del receptor', { req: true, def: 'storage.googleapis.com/my-log-bucket', col: true }),
          txt('filter', 'Inclusion filter', 'Filtro de inclusión', { def: 'severity>=ERROR', col: true, flag: 'log-filter' }),
          txt('exclusion', 'Exclusion filter', 'Filtro de exclusión'),
          bool('disabled', 'Disabled', 'Inhabilitado'),
        ],
        outputs: [out('writer_identity', 'Writer identity', 'Identidad del escritor')],
        auto: (d, c) => ({ writer_identity: `serviceAccount:service-${c.projectNumber}@gcp-sa-logging.iam.gserviceaccount.com` }),
      },
      {
        id: 'buckets', label: L('Logs Storage', 'Almacenamiento de registros'), singular: L('log bucket', 'bucket de registros'), cli: 'logging buckets',
        fields: [
          sel('location', 'Region', 'Región', ['global', ...REGIONS], { col: true, imm: true }),
          num('retention_days', 'Retention period (days)', 'Período de retención (días)', 30, { min: 1, max: 3650, col: true }),
          bool('analytics', 'Upgrade to use Log Analytics', 'Actualizar para usar Log Analytics', false, { col: true, flag: 'enable-analytics' }),
          DESC(),
        ],
      },
      {
        id: 'metrics', label: L('Log-based metrics', 'Métricas basadas en registros'), singular: L('metric', 'métrica'), cli: 'logging metrics',
        namePattern: '^[A-Za-z0-9_./-]{1,100}$',
        fields: [
          sel('metric_type', 'Metric type', 'Tipo de métrica', ['Counter', 'Distribution'], { col: true }),
          DESC(),
          txt('filter', 'Build filter', 'Filtro', { req: true, def: 'resource.type="gce_instance" AND severity>=ERROR', col: true, flag: 'log-filter' }),
          txt('units', 'Units', 'Unidades', { def: '1' }),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ MONITORING
  {
    id: 'monitoring', cat: 'operations', icon: 'monitoring', api: 'monitoring.googleapis.com', apiTitle: 'Cloud Monitoring API',
    label: L('Monitoring', 'Monitoring'), desc: L('Metrics, dashboards, alerting and uptime checks', 'Métricas, paneles, alertas y verificaciones de tiempo de actividad'),
    types: [
      {
        id: 'alerts', label: L('Alerting policies', 'Políticas de alertas'), singular: L('policy', 'política'), cli: 'monitoring policies', namePattern: '^.{1,256}$',
        fields: [
          sel('metric', 'Metric', 'Métrica', ['VM Instance - CPU utilization', 'VM Instance - Memory utilization', 'VM Instance - Disk read bytes', 'Cloud Run - Request count', 'Cloud Run - Request latencies', 'Cloud SQL - CPU utilization', 'Uptime check - Check passed', 'Pub/Sub - Unacked messages', 'Kubernetes Container - Restart count', 'Kubernetes Node - Allocatable CPU utilization', 'Managed Kafka - Consumer group lag', 'AlloyDB - CPU utilization', 'Load Balancer - 5xx ratio', 'Error Reporting - New error group', 'Synthetic monitor - Check failed', 'Prometheus (PromQL)'], { col: true }),
          sel('condition', 'Condition type', 'Tipo de condición', ['Threshold - above', 'Threshold - below', 'Metric absence', 'PromQL query', 'Forecast (predicted to exceed)', 'Log match'], { col: true }),
          code('promql', 'PromQL query', 'Consulta PromQL', { showIf: ['condition', 'PromQL query'], def: 'sum(rate(http_requests_total{code=~"5.."}[5m])) / sum(rate(http_requests_total[5m])) > 0.05' }),
          num('threshold', 'Threshold value', 'Valor del umbral', 80, { col: true }),
          sel('duration', 'Retest window', 'Ventana de nueva prueba', ['No retest', '1 min', '5 min', '10 min', '30 min']),
          ref('channel', 'Notification channel', 'Canal de notificación', 'monitoring.channels', { allowNone: true, onDelete: 'null', flag: 'notification-channels' }),
          sel('severity', 'Policy severity level', 'Nivel de gravedad', ['No severity', 'Critical', 'Error', 'Warning'], { col: true }),
          area('documentation', 'Documentation', 'Documentación'),
          bool('enabled', 'Enabled', 'Habilitada', true, { col: true }),
        ],
        estimate: () => 0.1,
      },
      {
        id: 'channels', label: L('Notification channels', 'Canales de notificación'), singular: L('channel', 'canal'), cli: 'monitoring channels', namePattern: '^.{1,256}$',
        fields: [
          sel('channel_type', 'Type', 'Tipo', ['Email', 'SMS', 'Slack', 'PagerDuty', 'Webhooks', 'Pub/Sub', 'Google Chat', 'Mobile Devices'], { col: true, flag: 'type' }),
          txt('address', 'Address / endpoint', 'Dirección / extremo', { req: true, def: 'alerts@example.com', col: true }),
          bool('enabled', 'Enabled', 'Habilitado', true, { col: true }),
        ],
        status: { initial: 'VERIFIED' },
      },
      {
        id: 'uptime', label: L('Uptime checks', 'Verificaciones de tiempo de actividad'), singular: L('uptime check', 'verificación'), cli: 'monitoring uptime', namePattern: '^.{1,256}$',
        fields: [
          sel('protocol', 'Protocol', 'Protocolo', ['HTTPS', 'HTTP', 'TCP'], { col: true }),
          sel('resource_type', 'Resource type', 'Tipo de recurso', ['URL', 'Kubernetes LB Service', 'Instance', 'App Engine', 'Elastic Load Balancer']),
          txt('host', 'Hostname', 'Nombre de host', { req: true, def: 'www.example.com', col: true }),
          txt('path', 'Path', 'Ruta', { def: '/' }),
          sel('frequency', 'Check frequency', 'Frecuencia', ['1 minute', '5 minutes', '10 minutes', '15 minutes'], { col: true, flag: 'period' }),
          multi('regions', 'Regions', 'Regiones', ['USA', 'EUROPE', 'SOUTH_AMERICA', 'ASIA_PACIFIC'], { def: ['USA', 'EUROPE', 'SOUTH_AMERICA', 'ASIA_PACIFIC'] }),
          num('timeout', 'Response timeout (s)', 'Tiempo de espera (s)', 10, { min: 1, max: 60 }),
        ],
        status: { initial: 'PASSING' },
      },
      {
        id: 'dashboards', label: L('Dashboards', 'Paneles'), singular: L('dashboard', 'panel'), cli: 'monitoring dashboards', namePattern: '^.{1,256}$',
        fields: [
          sel('layout', 'Layout', 'Diseño', ['Mosaic', 'Grid', 'Rows', 'Columns'], { col: true }),
          multi('widgets', 'Charts', 'Gráficos', ['CPU utilization', 'Memory utilization', 'Network bytes', 'Request count', 'Latency p95', 'Error rate', 'Log panel'], { def: ['CPU utilization', 'Request count'], col: true }),
          LABELS(),
        ],
      },
      {
        id: 'slos', label: L('SLOs', 'SLO'), singular: L('SLO', 'SLO'), namePattern: '^.{1,256}$',
        fields: [
          txt('service', 'Service', 'Servicio', { req: true, col: true }),
          sel('sli', 'SLI', 'SLI', ['Availability', 'Latency', 'Other'], { col: true }),
          num('goal', 'Goal (%)', 'Objetivo (%)', 99.9, { min: 0, max: 100, col: true }),
          sel('period', 'Compliance period', 'Período de cumplimiento', ['Rolling 28 days', 'Rolling 7 days', 'Calendar month']),
        ],
        outputs: [out('error_budget', 'Error budget remaining', 'Presupuesto de errores restante', { col: true })],
        auto: () => ({ error_budget: `${R.int(35, 98)}%` }),
      },
      {
        id: 'synthetics', label: L('Synthetic monitors', 'Monitores sintéticos'), singular: L('synthetic monitor', 'monitor sintético'), namePattern: '^.{1,256}$',
        fields: [
          sel('template', 'Template', 'Plantilla', ['Mocha (generic)', 'Broken-link checker', 'Puppeteer (user journey)', 'Selenium WebDriver'], { col: true }),
          txt('target', 'Cloud Run function (runner)', 'Función de Cloud Run (ejecutora)', { req: true, def: 'synthetic-checkout', col: true }),
          txt('url', 'Start URL', 'URL inicial', { def: 'https://www.example.com/checkout' }),
          sel('frequency', 'Check frequency', 'Frecuencia', ['5 minutes', '1 minute', '10 minutes', '15 minutes', '30 minutes', '60 minutes'], { col: true }),
          num('timeout', 'Timeout (s)', 'Tiempo de espera (s)', 60, { min: 1, max: 540 }),
          ref('channel', 'Alert notification channel', 'Canal de notificación de alertas', 'monitoring.channels', { allowNone: true, onDelete: 'null' }),
        ],
        status: { initial: 'PASSING', via: 'CREATING' },
        actions: [{ id: 'run', label: L('Run now', 'Ejecutar ahora'), icon: 'play_arrow', inc: 'runs' }, A.pause(['PASSING', 'FAILING']), A.resume('PASSING')],
        estimate: (d) => ({ '1 minute': 52, '5 minutes': 10.5, '10 minutes': 5.2, '15 minutes': 3.5, '30 minutes': 1.8, '60 minutes': 0.9 }[d.frequency] || 10.5),
      },
      {
        id: 'opsagents', label: L('Ops Agent policies', 'Políticas del agente de operaciones'), singular: L('agent policy', 'política de agente'), cli: 'compute instances ops-agents policies',
        fields: [
          zone(),
          fld('instance_labels', 'VM selector (labels)', 'Selector de VM (etiquetas)', 'kv', { def: { env: 'prod' }, col: true }),
          list('os_types', 'OS short names', 'Nombres cortos de SO', { def: ['debian', 'ubuntu', 'rocky', 'rhel'] }),
          sel('agent_version', 'Agent version', 'Versión del agente', ['latest', '2.*.*', 'current-major'], { col: true }),
          code('config', 'Ops Agent config (config.yaml)', 'Configuración del agente (config.yaml)', { def: 'logging:\n  receivers:\n    nginx_access:\n      type: nginx_access\n  service:\n    pipelines:\n      nginx:\n        receivers: [nginx_access]\nmetrics:\n  receivers:\n    nginx:\n      type: nginx\n      stub_status_url: http://127.0.0.1/status\n  service:\n    pipelines:\n      nginx:\n        receivers: [nginx]\n' }),
        ],
        outputs: [out('covered_vms', 'Covered VMs', 'VM cubiertas', { col: true })],
        auto: () => ({ covered_vms: R.int(1, 12) }),
        status: { initial: 'ACTIVE', via: 'ROLLING_OUT', delay: 5000 },
      },
      {
        id: 'promrules', label: L('Prometheus rules (managed)', 'Reglas de Prometheus (administradas)'), singular: L('rule group', 'grupo de reglas'),
        fields: [
          sel('kind', 'Kind', 'Tipo', ['Rules (namespace)', 'ClusterRules', 'GlobalRules'], { col: true }),
          ref('cluster', 'GKE cluster', 'Clúster de GKE', 'gke.clusters', { allowNone: true, onDelete: 'cascade', col: true }),
          txt('namespace', 'Namespace', 'Espacio de nombres', { def: 'default', showIf: ['kind', 'Rules (namespace)'] }),
          code('expr', 'Alert expression (PromQL)', 'Expresión de alerta (PromQL)', { req: true, def: 'histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[5m]))) > 0.5' }),
          txt('for', 'For', 'Durante', { def: '10m' }),
          sel('severity', 'Severity label', 'Etiqueta de gravedad', ['critical', 'warning', 'info'], { col: true }),
          txt('summary', 'Annotation: summary', 'Anotación: resumen', { def: 'p95 latency above 500ms' }),
        ],
        status: { initial: 'OK' },
      },
    ],
  },
  // ------------------------------------------------------------ APIs & SERVICES
  {
    id: 'apis', cat: 'management', icon: 'api', api: null,
    label: L('APIs & Services', 'APIs y servicios'), desc: L('Enable APIs, manage credentials and quotas', 'Habilitar APIs, administrar credenciales y cuotas'),
    extraNav: [{ route: '#/apis/library', label: L('Library', 'Biblioteca'), icon: 'local_library' }],
    types: [
      {
        id: 'enabled', label: L('Enabled APIs & services', 'APIs y servicios habilitados'), singular: L('API', 'API'), cli: 'services', createVerb: 'enable', deleteVerb: 'disable',
        namePattern: '^[a-z0-9.-]+\\.googleapis\\.com$', nameLabel: L('Service name', 'Nombre del servicio'), noCreateForm: true,
        fields: [],
        outputs: [out('title', 'Name', 'Nombre', { col: true })],
        auto: (d) => ({ title: (API_LIST.find(a => a.api === d.__name) || {}).title || d.__name }),
        status: { initial: 'ENABLED', via: 'ENABLING' },
      },
      {
        id: 'apikeys', label: L('Credentials: API keys', 'Credenciales: claves de API'), singular: L('API key', 'clave de API'), cli: 'services api-keys', namePattern: '^.{1,63}$',
        nameLabel: L('Display name', 'Nombre visible'),
        fields: [
          sel('application_restriction', 'Application restrictions', 'Restricciones de aplicaciones', ['None', 'Websites', 'IP addresses', 'Android apps', 'iOS apps'], { col: true }),
          list('allowed', 'Allowed referrers / IPs / apps', 'Referentes / IP / apps permitidos', { showIf: ['application_restriction', 'Websites', 'IP addresses', 'Android apps', 'iOS apps'] }),
          multi('api_targets', 'API restrictions', 'Restricciones de API', [], { dynamicOptions: 'apis', col: true }),
        ],
        outputs: [out('key_string', 'Key', 'Clave', { secret: true, col: true })],
        auto: () => ({ key_string: `AIzaSy${R.alnum(33)}` }),
      },
      {
        id: 'oauth', label: L('Credentials: OAuth clients', 'Credenciales: clientes OAuth'), singular: L('OAuth client ID', 'ID de cliente OAuth'), namePattern: '^.{1,63}$',
        fields: [
          sel('application_type', 'Application type', 'Tipo de aplicación', ['Web application', 'Android', 'Chrome extension', 'iOS', 'TVs and Limited Input devices', 'Desktop app'], { col: true }),
          list('js_origins', 'Authorized JavaScript origins', 'Orígenes de JavaScript autorizados', { showIf: ['application_type', 'Web application'] }),
          list('redirect_uris', 'Authorized redirect URIs', 'URI de redireccionamiento autorizados', { showIf: ['application_type', 'Web application'] }),
        ],
        outputs: [out('client_id', 'Client ID', 'ID de cliente', { col: true }), out('client_secret', 'Client secret', 'Secreto del cliente', { secret: true })],
        auto: (d, c) => ({ client_id: `${c.projectNumber}-${R.alnum(32).toLowerCase()}.apps.googleusercontent.com`, client_secret: `GOCSPX-${R.alnum(28)}` }),
      },
      {
        id: 'consent', label: L('OAuth consent screen', 'Pantalla de consentimiento de OAuth'), singular: L('consent screen', 'pantalla de consentimiento'), namePattern: '^.{1,63}$', nameLabel: L('App name', 'Nombre de la aplicación'),
        fields: [
          sel('user_type', 'User type', 'Tipo de usuario', ['External', 'Internal'], { col: true }),
          txt('support_email', 'User support email', 'Correo de asistencia', { req: true, def: 'support@example.com', col: true }),
          sel('publishing_status', 'Publishing status', 'Estado de publicación', ['Testing', 'In production'], { col: true }),
          list('scopes', 'Scopes', 'Permisos', { def: ['openid', 'email', 'profile'] }),
          list('test_users', 'Test users', 'Usuarios de prueba'),
        ],
      },
      {
        id: 'quotas', label: L('Quotas & system limits', 'Cuotas y límites del sistema'), singular: L('quota adjustment', 'ajuste de cuota'), namePattern: '^.{1,100}$', nameLabel: L('Quota', 'Cuota'),
        fields: [
          sel('service', 'Service', 'Servicio', [], { dynamicOptions: 'apis', col: true }),
          sel('dimension', 'Dimensions (e.g. location)', 'Dimensiones (ej. ubicación)', ['global', ...REGIONS], { col: true }),
          num('value', 'Value', 'Valor', 24, { min: 0, col: true }),
          area('justification', 'Request description', 'Descripción de la solicitud'),
        ],
        status: { initial: 'APPROVED', via: 'PENDING', delay: 5000 },
      },
    ],
  },
  // ------------------------------------------------------------ BILLING
  {
    id: 'billing', cat: 'management', icon: 'payments', api: null,
    label: L('Billing', 'Facturación'), desc: L('Cost management, budgets and reports', 'Administración de costos, presupuestos e informes'),
    extraNav: [{ route: '#/billing', label: L('Overview & reports', 'Descripción general e informes'), icon: 'bar_chart' },
      { route: '#/pricing', label: L('Pricing calculator', 'Calculadora de precios'), icon: 'payments' },
      { route: '#/recommender', label: L('Recommendations (Active Assist)', 'Recomendaciones (Active Assist)'), icon: 'auto_awesome' }],
    types: [
      {
        id: 'budgets', label: L('Budgets & alerts', 'Presupuestos y alertas'), singular: L('budget', 'presupuesto'), cli: 'billing budgets', namePattern: '^.{1,60}$',
        fields: [
          sel('time_range', 'Time range', 'Intervalo de tiempo', ['Monthly', 'Quarterly', 'Yearly', 'Custom range'], { col: true, flag: 'calendar-period' }),
          sel('budget_type', 'Budget type', 'Tipo de presupuesto', ['Specified amount', 'Last month\'s spend']),
          num('amount', 'Target amount', 'Importe objetivo', 100, { min: 0, req: true, col: true, flag: 'budget-amount' }),
          sel('currency', 'Currency', 'Moneda', ['USD', 'EUR', 'MXN', 'COP', 'ARS', 'CLP', 'PEN', 'BRL']),
          list('thresholds', 'Alert thresholds (% of budget)', 'Umbrales de alerta (% del presupuesto)', { def: ['50', '90', '100'], col: true, flag: 'threshold-rule' }),
          bool('email_admins', 'Email alerts to billing admins and users', 'Enviar alertas por correo a administradores', true),
          ref('pubsub_topic', 'Connect a Pub/Sub topic', 'Conectar un tema de Pub/Sub', 'pubsub.topics', { allowNone: true, onDelete: 'null' }),
        ],
      },
      {
        id: 'commitments', label: L('Committed use discounts', 'Descuentos por compromiso de uso'), singular: L('commitment', 'compromiso'), cli: 'compute commitments',
        fields: [
          region(),
          sel('plan', 'Duration', 'Duración', ['1 year', '3 years'], { col: true }),
          sel('commitment_type', 'Commitment type', 'Tipo de compromiso', ['General-purpose E2', 'General-purpose N2', 'Compute-optimized C3', 'Memory-optimized M3'], { col: true }),
          num('vcpus', 'Cores (vCPU)', 'Núcleos (vCPU)', 4, { min: 1, col: true }),
          num('memory_gb', 'Memory (GB)', 'Memoria (GB)', 16, { min: 1 }),
        ],
        status: { initial: 'ACTIVE', via: 'NOT_YET_ACTIVE' },
        estimate: (d) => (d.vcpus || 1) * 15,
      },
      {
        id: 'estimates', label: L('Saved cost estimates', 'Estimaciones de costes guardadas'), singular: L('estimate', 'estimación'), namePattern: '^.{1,80}$', nameLabel: L('Estimate name', 'Nombre de la estimación'),
        fields: [
          txt('customer', 'Customer / opportunity (RFP)', 'Cliente / oportunidad (RFP)', { col: true }),
          sel('currency', 'Currency', 'Moneda', ['USD', 'EUR', 'GBP', 'MXN', 'COP', 'BRL'], { col: true }),
          num('monthly_total', 'Monthly total', 'Total mensual', 0, { min: 0, col: true }),
          code('items', 'Items (JSON, edited from the calculator)', 'Elementos (JSON, se editan desde la calculadora)', { json: true, def: '[]' }),
          area('assumptions', 'Scope, assumptions and risks', 'Alcance, supuestos y riesgos'),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ CONECTIVIDAD HÍBRIDA (Cloud Router, Interconnect, HA VPN)
  {
    id: 'hybrid', cat: 'networking', icon: 'router', api: 'compute.googleapis.com',
    label: L('Hybrid Connectivity', 'Conectividad híbrida'), desc: L('Cloud Router (BGP), Cloud Interconnect and HA VPN tunnels', 'Cloud Router (BGP), Cloud Interconnect y túneles de VPN con alta disponibilidad'),
    types: [
      {
        id: 'routers', label: L('Cloud Routers', 'Cloud Routers'), singular: L('Cloud Router', 'Cloud Router'), cli: 'compute routers',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, imm: true, onDelete: 'cascade', def: 'default' }),
          region(),
          num('asn', 'Google ASN', 'ASN de Google', 64512, { min: 1, max: 4294967294, col: true }),
          sel('advertise_mode', 'BGP advertisement mode', 'Modo de anuncio BGP', ['DEFAULT', 'CUSTOM'], { col: true, flag: 'advertisement-mode' }),
          multi('advertised_groups', 'Advertised groups', 'Grupos anunciados', ['ALL_SUBNETS', 'ALL_VPC_SUBNETS', 'ALL_PEER_VPC_SUBNETS'], { showIf: ['advertise_mode', 'CUSTOM'], flag: 'set-advertisement-groups' }),
          list('advertised_ranges', 'Custom advertised IP ranges', 'Rangos IP anunciados personalizados', { showIf: ['advertise_mode', 'CUSTOM'], flag: 'set-advertisement-ranges' }),
          num('keepalive', 'BGP keepalive interval (s)', 'Intervalo keepalive de BGP (s)', 20, { min: 20, max: 60, flag: 'keepalive-interval' }),
          list('interfaces', 'Interfaces (name=tunnel|attachment ip/mask)', 'Interfaces (nombre=túnel|adjunto ip/máscara)'),
          bool('encrypted_interconnect', 'Encrypted Interconnect router (HA VPN over Interconnect)', 'Router para Interconnect cifrado (HA VPN sobre Interconnect)', false, { flag: 'encrypted-interconnect-router' }),
          DESC(),
        ],
        estimate: () => 0,
      },
      {
        id: 'interconnects', label: L('Dedicated Interconnect connections', 'Conexiones de Dedicated Interconnect'), singular: L('Interconnect connection', 'conexión de Interconnect'), cli: 'compute interconnects',
        fields: [
          sel('location', 'Colocation facility', 'Instalación de colocation', IC_LOCATIONS, { col: true, imm: true, req: true }),
          sel('link_type', 'Link type', 'Tipo de enlace', ['LINK_TYPE_ETHERNET_10G_LR', 'LINK_TYPE_ETHERNET_100G_LR', 'LINK_TYPE_ETHERNET_400G_LR4'], { col: true, imm: true }),
          num('requested_link_count', 'Links (LACP bundle)', 'Enlaces (agregado LACP)', 1, { min: 1, max: 8, col: true }),
          sel('redundancy', 'Topology', 'Topología', ['99.9% (2 connections, 1 metro, 2 edge domains)', '99.99% (4 connections, 2 metros)', 'No SLA (single connection)']),
          txt('customer_name', 'Customer name (LOA-CFA)', 'Nombre del cliente (LOA-CFA)', { req: true, def: 'Tienda S.L.' }),
          txt('noc_contact_email', 'NOC contact email', 'Correo de contacto del NOC', { def: 'noc@example.com' }),
          bool('admin_enabled', 'Administratively enabled', 'Habilitada administrativamente', true),
          bool('macsec', 'MACsec encryption', 'Cifrado MACsec'),
        ],
        outputs: [out('google_ip', 'Google IP (link)', 'IP de Google (enlace)'), out('circuit_id', 'Circuit ID', 'ID del circuito', { col: true })],
        auto: () => ({ google_ip: `169.254.${R.int(0, 255)}.1`, circuit_id: `GCP-${R.alnum(8).toUpperCase()}` }),
        status: { initial: 'ACTIVE', via: 'PENDING_LOA_CROSS_CONNECT', delay: 8000 },
        actions: [{ id: 'disable', label: L('Disable (admin down)', 'Deshabilitar (admin down)'), icon: 'block', from: ['ACTIVE'], to: 'DISABLED', set: { admin_enabled: false } },
          { id: 'enable', label: L('Enable', 'Habilitar'), icon: 'check_circle', from: ['DISABLED'], to: 'ACTIVE', set: { admin_enabled: true } }],
        estimate: (d) => (d.requested_link_count || 1) * ({ LINK_TYPE_ETHERNET_10G_LR: 1700, LINK_TYPE_ETHERNET_100G_LR: 13000, LINK_TYPE_ETHERNET_400G_LR4: 45000 }[d.link_type] || 1700),
      },
      {
        id: 'attachments', label: L('VLAN attachments', 'Adjuntos de VLAN'), singular: L('VLAN attachment', 'adjunto de VLAN'), cli: 'compute interconnects attachments',
        fields: [
          sel('attachment_type', 'Type', 'Tipo', ['DEDICATED', 'PARTNER'], { col: true, imm: true }),
          ref('interconnect', 'Interconnect connection', 'Conexión de Interconnect', 'hybrid.interconnects', { allowNone: true, imm: true, onDelete: 'restrict', showIf: ['attachment_type', 'DEDICATED'] }),
          ref('router', 'Cloud Router', 'Cloud Router', 'hybrid.routers', { req: true, col: true, imm: true, onDelete: 'restrict' }),
          region(),
          num('vlan', 'VLAN ID (802.1Q)', 'ID de VLAN (802.1Q)', 1000, { min: 2, max: 4094, showIf: ['attachment_type', 'DEDICATED'], col: true }),
          sel('bandwidth', 'Capacity', 'Capacidad', ['BPS_1G', 'BPS_50M', 'BPS_100M', 'BPS_500M', 'BPS_2G', 'BPS_5G', 'BPS_10G', 'BPS_20G', 'BPS_50G'], { col: true }),
          sel('edge_availability_domain', 'Edge availability domain', 'Dominio de disponibilidad perimetral', ['availability-domain-1', 'availability-domain-2', 'any'], { showIf: ['attachment_type', 'PARTNER'] }),
          sel('mtu', 'MTU', 'MTU', ['1440', '1500', '8896']),
          sel('encryption', 'Encryption', 'Cifrado', ['NONE', 'IPSEC (HA VPN over Interconnect)']),
          sel('stack_type', 'Stack type', 'Tipo de pila', ['IPV4_ONLY', 'IPV4_IPV6']),
        ],
        outputs: [out('cloud_router_ip', 'Cloud Router BGP IP', 'IP BGP del Cloud Router', { col: true }), out('customer_router_ip', 'Customer router BGP IP', 'IP BGP del router del cliente'), out('pairing_key', 'Pairing key (give it to your partner)', 'Clave de emparejamiento (para el proveedor)')],
        auto: (d) => { const n = R.int(0, 63) * 4; return { cloud_router_ip: `169.254.${R.int(0, 255)}.${n + 1}/29`, customer_router_ip: `169.254.x.${n + 2}/29`, pairing_key: d.attachment_type === 'PARTNER' ? `${R.hex(8)}-${R.hex(4)}-${R.hex(4)}/${d.region}/${d.edge_availability_domain === 'availability-domain-2' ? 2 : 1}` : '' }; },
        statusFor: (d) => (d.attachment_type === 'PARTNER' ? 'PENDING_PARTNER' : 'ACTIVE'),
        status: { initial: 'ACTIVE', via: 'PROVISIONING', delay: 5000 },
        actions: [{ id: 'activate', label: L('Activate (partner provisioned)', 'Activar (aprovisionado por el proveedor)'), icon: 'check_circle', from: ['PENDING_PARTNER'], via: 'PROVISIONING', to: 'ACTIVE' }],
        estimate: (d) => (d.attachment_type === 'DEDICATED' ? 73 : ({ BPS_50M: 40, BPS_100M: 50, BPS_500M: 110, BPS_1G: 160, BPS_2G: 270, BPS_5G: 600, BPS_10G: 1000, BPS_20G: 2000, BPS_50G: 5000 }[d.bandwidth] || 160)),
      },
      {
        id: 'peergateways', label: L('Peer VPN gateways', 'Puertas de enlace de VPN de intercambio'), singular: L('peer VPN gateway', 'puerta de enlace de intercambio'), cli: 'compute external-vpn-gateways',
        fields: [
          sel('redundancy', 'Redundancy', 'Redundancia', ['TWO_IPS_REDUNDANCY', 'SINGLE_IP_INTERNALLY_REDUNDANT', 'FOUR_IPS_REDUNDANCY'], { col: true, imm: true, flag: 'redundancy-type' }),
          list('interfaces', 'Interfaces (index=public IP)', 'Interfaces (índice=IP pública)', { def: ['0=203.0.113.10', '1=203.0.113.11'], col: true, req: true }),
          DESC(),
        ],
      },
      {
        id: 'vpntunnels', label: L('VPN tunnels (HA VPN)', 'Túneles de VPN (HA VPN)'), singular: L('VPN tunnel', 'túnel de VPN'), cli: 'compute vpn-tunnels',
        fields: [
          ref('vpn_gateway', 'Cloud VPN gateway', 'Puerta de enlace de Cloud VPN', 'netservices.vpn', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          sel('interface', 'Gateway interface', 'Interfaz de la puerta de enlace', ['0', '1'], { col: true }),
          ref('peer_external_gateway', 'Peer VPN gateway (on-prem / other cloud)', 'Puerta de enlace de intercambio (local / otra nube)', 'hybrid.peergateways', { allowNone: true, onDelete: 'restrict' }),
          sel('peer_external_gateway_interface', 'Peer gateway interface', 'Interfaz de la puerta de enlace de intercambio', ['0', '1', '2', '3']),
          txt('peer_gcp_gateway', 'Peer HA VPN gateway (GCP to GCP)', 'Puerta de enlace HA VPN de intercambio (GCP a GCP)'),
          ref('router', 'Cloud Router', 'Cloud Router', 'hybrid.routers', { req: true, col: true, onDelete: 'restrict' }),
          region(),
          sel('ike_version', 'IKE version', 'Versión de IKE', ['2', '1']),
          pass('shared_secret', 'IKE pre-shared key', 'Clave precompartida de IKE', { req: true }),
        ],
        outputs: [out('detailed_status', 'Detailed status', 'Estado detallado', { col: true })],
        auto: () => ({ detailed_status: 'Tunnel is up and running.' }),
        status: { initial: 'ESTABLISHED', via: 'FIRST_HANDSHAKE', delay: 5000 },
        actions: [{ id: 'reset', label: L('Reset tunnel (rekey)', 'Reiniciar túnel (renegociar)'), icon: 'restart_alt', from: ['ESTABLISHED'], via: 'FIRST_HANDSHAKE', to: 'ESTABLISHED' }],
        estimate: () => 36.5,
      },
      {
        id: 'bgppeers', label: L('BGP sessions', 'Sesiones BGP'), singular: L('BGP peer', 'par BGP'),
        fields: [
          ref('router', 'Cloud Router', 'Cloud Router', 'hybrid.routers', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          txt('interface', 'Router interface', 'Interfaz del router', { def: 'if-tunnel-0', col: true }),
          txt('linked_to', 'Linked VPN tunnel / VLAN attachment', 'Túnel de VPN / adjunto de VLAN asociado', { col: true }),
          txt('ip_address', 'Cloud Router BGP IP', 'IP BGP del Cloud Router', { def: '169.254.0.1' }),
          txt('peer_ip', 'Peer BGP IP', 'IP BGP del par', { def: '169.254.0.2', req: true, col: true, flag: 'peer-ip-address' }),
          num('peer_asn', 'Peer ASN', 'ASN del par', 65001, { min: 1, max: 4294967294, req: true, col: true }),
          num('advertised_route_priority', 'Advertised route priority (MED)', 'Prioridad de rutas anunciadas (MED)', 100, { min: 0, max: 65535 }),
          bool('bfd', 'BFD', 'BFD'),
          bool('md5', 'MD5 authentication', 'Autenticación MD5'),
        ],
        outputs: [out('learned_routes', 'Learned routes', 'Rutas aprendidas', { col: true })],
        auto: () => ({ learned_routes: R.int(1, 24) }),
        statusFor: (d, c) => {
          if (!d.linked_to) return 'ESTABLISHED';
          const t = c.get('hybrid.vpntunnels', d.linked_to) || c.get('hybrid.attachments', d.linked_to);
          return t && ['ESTABLISHED', 'ACTIVE'].includes(t.target_status || t.status) ? 'ESTABLISHED' : 'DOWN';
        },
        status: { initial: 'ESTABLISHED', via: 'CONNECT', delay: 4000 },
      },
    ],
  },
  // ------------------------------------------------------------ NETWORK CONNECTIVITY CENTER
  {
    id: 'ncc', cat: 'networking', icon: 'hub', api: 'networkconnectivity.googleapis.com', apiTitle: 'Network Connectivity API',
    label: L('Network Connectivity Center'), desc: L('Hub-and-spoke connectivity across VPCs, on-prem and other clouds', 'Conectividad hub-and-spoke entre VPC, entornos locales y otras nubes'),
    types: [
      {
        id: 'hubs', label: L('Hubs', 'Hubs'), singular: L('hub', 'hub'), cli: 'network-connectivity hubs',
        fields: [sel('preset_topology', 'Topology', 'Topología', ['MESH', 'STAR'], { col: true }), bool('export_psc', 'Export PSC endpoints', 'Exportar extremos PSC'), DESC()],
        status: { initial: 'ACTIVE', via: 'CREATING' },
      },
      {
        id: 'spokes', label: L('Spokes', 'Radios (spokes)'), singular: L('spoke', 'radio'), cli: 'network-connectivity spokes',
        fields: [
          ref('hub', 'Hub', 'Hub', 'ncc.hubs', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('spoke_type', 'Spoke type', 'Tipo de radio', ['VPC network', 'VPN tunnels', 'Interconnect attachments', 'Router appliance (SD-WAN)', 'Producer VPC'], { col: true, imm: true }),
          sel('location', 'Location', 'Ubicación', ['global', ...REGIONS], { col: true }),
          list('linked_resources', 'Linked resources', 'Recursos vinculados', { col: true, req: true, def: ['vpc-tienda-prod'] }),
          bool('site_to_site', 'Site-to-site data transfer', 'Transferencia de datos sitio a sitio'),
          list('exclude_export_ranges', 'Exclude export ranges', 'Rangos excluidos de la exportación'),
        ],
        status: { initial: 'ACTIVE', via: 'CREATING' },
        estimate: () => 36.5,
      },
      {
        id: 'pbr', label: L('Policy-based routes', 'Rutas basadas en políticas'), singular: L('policy-based route', 'ruta basada en políticas'), cli: 'network-connectivity policy-based-routes',
        fields: [
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, onDelete: 'cascade', def: 'default' }),
          num('priority', 'Priority', 'Prioridad', 1000, { min: 1, max: 65535, col: true }),
          txt('source_range', 'Source range', 'Rango de origen', { def: '10.0.0.0/8', col: true }),
          txt('destination_range', 'Destination range', 'Rango de destino', { def: '0.0.0.0/0', col: true }),
          sel('protocol', 'Protocol', 'Protocolo', ['ALL', 'TCP', 'UDP']),
          txt('next_hop_ilb_ip', 'Next hop (internal LB IP, e.g. firewall NVA)', 'Próximo salto (IP de LB interno, ej. NVA de firewall)', { def: '10.10.0.100', col: true }),
          list('tags', 'Network tags', 'Etiquetas de red'),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ NETWORK INTELLIGENCE CENTER
  {
    id: 'netintel', cat: 'networking', icon: 'travel_explore', api: 'networkmanagement.googleapis.com', apiTitle: 'Network Management API',
    label: L('Network Intelligence Center'), desc: L('Connectivity tests, topology and firewall insights', 'Pruebas de conectividad, topología y estadísticas de firewall'),
    types: [
      {
        id: 'conntests', label: L('Connectivity Tests', 'Pruebas de conectividad'), singular: L('connectivity test', 'prueba de conectividad'), cli: 'network-management connectivity-tests',
        fields: [
          ref('source_instance', 'Source VM', 'VM de origen', 'compute.instances', { allowNone: true, onDelete: 'null', flag: 'source-instance' }),
          txt('source_ip', 'Source IP (if no VM: on-prem, internet...)', 'IP de origen (si no hay VM: local, internet...)', { flag: 'source-ip-address', col: true }),
          ref('destination_instance', 'Destination VM', 'VM de destino', 'compute.instances', { allowNone: true, onDelete: 'null', flag: 'destination-instance' }),
          txt('destination_ip', 'Destination IP', 'IP de destino', { flag: 'destination-ip-address', col: true }),
          num('destination_port', 'Destination port', 'Puerto de destino', 22, { min: 0, max: 65535, col: true }),
          sel('protocol', 'Protocol', 'Protocolo', ['TCP', 'UDP', 'ICMP'], { col: true }),
          ref('network', 'Network (if no VM)', 'Red (si no hay VM)', 'vpc.networks', { allowNone: true, onDelete: 'null', flag: 'source-network' }),
        ],
        outputs: [out('result', 'Result', 'Resultado', { col: true }), out('trace', 'Trace', 'Traza', { type: 'code' })],
        analyze: (d, c) => connectivityAnalysis(d, c),
        statusFor: (d) => (String(d.result || '').startsWith('REACHABLE') ? 'REACHABLE' : 'UNREACHABLE'),
        status: { initial: 'REACHABLE', via: 'RUNNING', delay: 2500 },
        actions: [{ id: 'rerun', label: L('Rerun test', 'Volver a ejecutar'), icon: 'replay', via: 'RUNNING', to: 'REACHABLE', delay: 2500, reanalyze: true }],
      },
    ],
  },
  // ------------------------------------------------------------ CERTIFICATE MANAGER
  {
    id: 'certmanager', cat: 'security', icon: 'verified_user', api: 'certificatemanager.googleapis.com', apiTitle: 'Certificate Manager API',
    label: L('Certificate Manager'), desc: L('TLS certificates for load balancers (Google-managed or self-managed)', 'Certificados TLS para balanceadores (administrados por Google o propios)'),
    types: [
      {
        id: 'certificates', label: L('Certificates', 'Certificados'), singular: L('certificate', 'certificado'), cli: 'certificate-manager certificates',
        fields: [
          sel('cert_type', 'Type', 'Tipo', ['Google-managed (DNS authorization)', 'Google-managed (load balancer authorization)', 'Google-managed (private CA / CAS)', 'Self-managed'], { col: true, imm: true }),
          sel('scope', 'Scope', 'Alcance', ['DEFAULT', 'ALL_REGIONS', 'EDGE_CACHE', 'CLIENT_AUTH']),
          list('domains', 'Domains', 'Dominios', { def: ['www.example.com', '*.example.com'], col: true }),
          list('dns_authorizations', 'DNS authorizations', 'Autorizaciones DNS', { showIf: ['cert_type', 'Google-managed (DNS authorization)'], flag: 'dns-authorizations' }),
          code('certificate', 'Certificate chain (PEM)', 'Cadena de certificados (PEM)', { showIf: ['cert_type', 'Self-managed'], flag: 'certificate-file', def: '-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----' }),
          pass('private_key', 'Private key (PEM)', 'Clave privada (PEM)', { showIf: ['cert_type', 'Self-managed'], flag: 'private-key-file' }),
        ],
        outputs: [out('expire_time', 'Expires', 'Vence', { col: true })],
        auto: (d) => ({ expire_time: new Date(Date.now() + (d.cert_type === 'Self-managed' ? 365 : 90) * 864e5).toISOString().slice(0, 10) }),
        status: { initial: 'ACTIVE', via: 'PROVISIONING', delay: 6000 },
        estimate: () => 0.2,
      },
      {
        id: 'maps', label: L('Certificate maps', 'Mapas de certificados'), singular: L('certificate map', 'mapa de certificados'), cli: 'certificate-manager maps',
        fields: [DESC(), LABELS()],
      },
      {
        id: 'mapentries', label: L('Certificate map entries', 'Entradas de mapas de certificados'), singular: L('map entry', 'entrada de mapa'), cli: 'certificate-manager maps entries',
        fields: [
          ref('map', 'Certificate map', 'Mapa de certificados', 'certmanager.maps', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          txt('hostname', 'Hostname (empty = PRIMARY entry)', 'Nombre de host (vacío = entrada PRIMARY)', { def: 'www.example.com', col: true }),
          list('certificates', 'Certificates', 'Certificados', { req: true, col: true }),
        ],
      },
      {
        id: 'dnsauths', label: L('DNS authorizations', 'Autorizaciones DNS'), singular: L('DNS authorization', 'autorización DNS'), cli: 'certificate-manager dns-authorizations',
        fields: [txt('domain', 'Domain', 'Dominio', { req: true, def: 'example.com', col: true, imm: true }), sel('auth_type', 'Type', 'Tipo', ['FIXED_RECORD', 'PER_PROJECT_RECORD'])],
        outputs: [out('dns_record', 'CNAME record to create', 'Registro CNAME a crear', { col: true })],
        auto: (d) => ({ dns_record: `_acme-challenge.${d.domain}. CNAME ${R.hex(8)}.${R.int(1, 9)}.authorize.certificatemanager.goog.` }),
      },
    ],
  },
  // ------------------------------------------------------------ BACKUP FOR GKE
  {
    id: 'gkebackup', cat: 'compute', icon: 'backup', api: 'gkebackup.googleapis.com', apiTitle: 'Backup for GKE API',
    label: L('Backup for GKE', 'Copia de seguridad para GKE'), desc: L('Backup plans, backups and restores of GKE workloads and persistent volumes', 'Planes de copia, copias y restauraciones de cargas de GKE y volúmenes persistentes'),
    types: [
      {
        id: 'plans', label: L('Backup plans', 'Planes de copia de seguridad'), singular: L('backup plan', 'plan de copia de seguridad'), cli: 'container backup-restore backup-plans',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'restrict' }),
          region({ flag: 'location' }),
          sel('scope', 'Backup scope', 'Alcance de la copia', ['All namespaces', 'Selected namespaces', 'Selected applications (ProtectedApplication)'], { col: true }),
          list('namespaces', 'Namespaces', 'Espacios de nombres', { showIf: ['scope', 'Selected namespaces'], flag: 'selected-namespaces', def: ['microservices', 'data'] }),
          bool('include_volume_data', 'Include persistent volume data', 'Incluir datos de volúmenes persistentes', true, { flag: 'include-volume-data' }),
          bool('include_secrets', 'Include Secrets', 'Incluir Secrets', true, { flag: 'include-secrets' }),
          txt('cron_schedule', 'Schedule (cron)', 'Programación (cron)', { def: '0 3 * * *', col: true, flag: 'cron-schedule' }),
          num('target_rpo_minutes', 'Target RPO (minutes, RPO-based schedule)', 'RPO objetivo (minutos, programación por RPO)', 0, { min: 0, max: 86400 }),
          num('retain_days', 'Retain backups for (days)', 'Conservar copias durante (días)', 30, { min: 1, max: 7990, col: true, flag: 'backup-retain-days' }),
          num('delete_lock_days', 'Delete lock (days)', 'Bloqueo de eliminación (días)', 0, { min: 0, max: 90, flag: 'backup-delete-lock-days' }),
          kmsKey('include_secrets', true, { flag: 'encryption-key' }),
        ],
        status: { initial: 'READY', via: 'PROVISIONING', delay: 4000 },
        actions: [
          { id: 'backup-now', label: L('Start a backup', 'Iniciar una copia'), icon: 'backup', from: ['READY'], spawn: (r) => ({ type: 'gkebackup.backups', name: `manual-${new Date().toISOString().slice(0, 10).replace(/-/g, '')}-${R.hex(4)}`, data: { backup_plan: r.name, manual: true } }) },
          { id: 'deactivate', label: L('Deactivate (no new backups)', 'Desactivar (sin nuevas copias)'), icon: 'pause', from: ['READY'], to: 'DEACTIVATED' },
        ],
        estimate: () => 1,
      },
      {
        id: 'backups', label: L('Backups', 'Copias de seguridad'), singular: L('backup', 'copia de seguridad'), cli: 'container backup-restore backups',
        fields: [
          ref('backup_plan', 'Backup plan', 'Plan de copia', 'gkebackup.plans', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          bool('manual', 'Manual backup', 'Copia manual', true, { col: true }),
          num('retain_days', 'Retain (days, 0 = plan default)', 'Conservar (días, 0 = la del plan)', 0, { min: 0 }),
        ],
        outputs: [out('resource_count', 'Resources', 'Recursos', { col: true }), out('volume_count', 'Volumes', 'Volúmenes', { col: true }), out('size_mb', 'Size (MB)', 'Tamaño (MB)', { col: true })],
        auto: () => ({ resource_count: R.int(40, 400), volume_count: R.int(0, 6), size_mb: R.int(50, 20000) }),
        status: { initial: 'SUCCEEDED', via: 'IN_PROGRESS', delay: 6000 },
        estimate: (d) => ((d.size_mb || 0) / 1024) * 0.03 + 0.5,
      },
      {
        id: 'restoreplans', label: L('Restore plans', 'Planes de restauración'), singular: L('restore plan', 'plan de restauración'), cli: 'container backup-restore restore-plans',
        fields: [
          ref('backup_plan', 'Source backup plan', 'Plan de copia de origen', 'gkebackup.plans', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          ref('cluster', 'Target cluster', 'Clúster de destino', 'gke.clusters', { req: true, col: true, onDelete: 'cascade' }),
          region({ flag: 'location' }),
          sel('namespaced_mode', 'Namespaced resource conflict', 'Conflicto de recursos con espacio de nombres', ['FAIL_ON_CONFLICT', 'DELETE_AND_RESTORE', 'MERGE_SKIP_ON_CONFLICT', 'MERGE_REPLACE_VOLUME_ON_CONFLICT'], { flag: 'namespaced-resource-restore-mode' }),
          sel('volume_policy', 'Volume data restore policy', 'Política de restauración de volúmenes', ['RESTORE_VOLUME_DATA_FROM_BACKUP', 'REUSE_VOLUME_HANDLE_FROM_BACKUP', 'NO_VOLUME_DATA_RESTORATION'], { flag: 'volume-data-restore-policy' }),
          sel('restore_scope', 'Restore scope', 'Alcance de la restauración', ['All namespaces', 'Selected namespaces', 'Selected applications'], { col: true }),
          list('namespaces', 'Namespaces', 'Espacios de nombres', { showIf: ['restore_scope', 'Selected namespaces'] }),
          bool('cluster_resources', 'Restore cluster-scoped resources (StorageClass, CRD...)', 'Restaurar recursos de clúster (StorageClass, CRD...)', true),
          list('transformation_rules', 'Substitution rules (e.g. spec.replicas=1)', 'Reglas de sustitución (ej. spec.replicas=1)'),
        ],
        status: { initial: 'READY' },
      },
      {
        id: 'restores', label: L('Restores', 'Restauraciones'), singular: L('restore', 'restauración'), cli: 'container backup-restore restores',
        fields: [
          ref('restore_plan', 'Restore plan', 'Plan de restauración', 'gkebackup.restoreplans', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          ref('backup', 'Backup', 'Copia de seguridad', 'gkebackup.backups', { req: true, col: true, imm: true, onDelete: 'restrict' }),
          DESC(),
        ],
        outputs: [out('resources_restored', 'Resources restored', 'Recursos restaurados', { col: true })],
        auto: () => ({ resources_restored: R.int(30, 300) }),
        status: { initial: 'SUCCEEDED', via: 'IN_PROGRESS', delay: 7000 },
      },
    ],
  },
  // ------------------------------------------------------------ FLEET (Config Sync, Cloud Service Mesh)
  {
    id: 'fleet', cat: 'compute', icon: 'workspaces', api: 'gkehub.googleapis.com', apiTitle: 'GKE Hub API (Fleet)',
    label: L('GKE Enterprise / Fleet', 'GKE Enterprise / Flota'), desc: L('Fleet memberships, Config Sync (GitOps), Policy Controller and Cloud Service Mesh (Istio)', 'Miembros de la flota, Config Sync (GitOps), Policy Controller y Cloud Service Mesh (Istio)'),
    types: [
      {
        id: 'memberships', label: L('Fleet memberships', 'Miembros de la flota'), singular: L('membership', 'miembro'), cli: 'container fleet memberships', createVerb: 'register',
        fields: [
          ref('gke_cluster', 'GKE cluster', 'Clúster de GKE', 'gke.clusters', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          sel('location', 'Location', 'Ubicación', ['global', ...REGIONS], { col: true }),
          bool('workload_identity', 'Fleet Workload Identity', 'Workload Identity de la flota', true, { flag: 'enable-workload-identity' }),
        ],
        outputs: [out('unique_id', 'Unique ID', 'ID único')],
        auto: () => ({ unique_id: `${R.hex(8)}-${R.hex(4)}-${R.hex(4)}-${R.hex(12)}` }),
        status: { initial: 'READY', via: 'CREATING' },
        estimate: () => 0,
      },
      {
        id: 'configsync', label: L('Config Sync (GitOps)', 'Config Sync (GitOps)'), singular: L('Config Sync configuration', 'configuración de Config Sync'), cli: 'container fleet config-management', createVerb: 'apply', nameFromFlag: 'membership',
        nameLabel: L('Membership', 'Miembro de la flota'),
        fields: [
          ref('membership', 'Fleet membership', 'Miembro de la flota', 'fleet.memberships', { req: true, col: true, imm: true, onDelete: 'cascade' }),
          sel('source_type', 'Source type', 'Tipo de origen', ['git', 'oci', 'helm'], { col: true }),
          txt('sync_repo', 'Repository', 'Repositorio', { def: 'https://github.com/my-org/platform-config', col: true, req: true }),
          txt('sync_branch', 'Branch', 'Rama', { def: 'main', showIf: ['source_type', 'git'] }),
          txt('policy_dir', 'Directory', 'Directorio', { def: 'clusters/prod' }),
          txt('sync_rev', 'Revision', 'Revisión', { def: 'HEAD' }),
          sel('secret_type', 'Authentication', 'Autenticación', ['none', 'ssh', 'token', 'gcpserviceaccount', 'githubapp']),
          sel('source_format', 'Source format', 'Formato del origen', ['unstructured', 'hierarchy']),
          bool('prevent_drift', 'Prevent drift (admission webhook)', 'Evitar desviaciones (webhook de admisión)', true),
          bool('policy_controller', 'Policy Controller (OPA Gatekeeper) bundles', 'Paquetes de Policy Controller (OPA Gatekeeper)', false),
        ],
        outputs: [out('last_synced_commit', 'Last synced commit', 'Último commit sincronizado', { col: true })],
        auto: () => ({ last_synced_commit: R.hex(7) }),
        status: { initial: 'SYNCED', via: 'SYNCING', delay: 4000 },
        actions: [{ id: 'sync', label: L('Sync now (new commit)', 'Sincronizar ahora (nuevo commit)'), icon: 'sync_alt', via: 'SYNCING', to: 'SYNCED', delay: 4000, apply: () => ({ last_synced_commit: R.hex(7) }) },
          { id: 'stop', label: L('Stop syncing', 'Detener sincronización'), icon: 'pause', from: ['SYNCED'], to: 'STOPPED' }],
      },
      {
        id: 'mesh', label: L('Cloud Service Mesh', 'Cloud Service Mesh'), singular: L('mesh membership', 'miembro de la malla'), cli: 'container fleet mesh', createVerb: 'enable', nameFromFlag: 'memberships',
        nameLabel: L('Membership', 'Miembro de la flota'),
        fields: [
          ref('membership', 'Fleet membership', 'Miembro de la flota', 'fleet.memberships', { req: true, col: true, imm: true, onDelete: 'cascade', flag: 'memberships' }),
          sel('management', 'Management', 'Administración', ['MANAGEMENT_AUTOMATIC', 'MANAGEMENT_MANUAL'], { col: true }),
          sel('control_plane', 'Control plane', 'Plano de control', ['Managed (Traffic Director)', 'Managed (Istiod)', 'In-cluster (istiod)'], { col: true }),
          sel('mtls_mode', 'Mesh-wide mTLS (PeerAuthentication)', 'mTLS de toda la malla (PeerAuthentication)', ['STRICT', 'PERMISSIVE'], { col: true }),
          sel('channel', 'Release channel', 'Canal de versiones', ['regular', 'rapid', 'stable']),
          list('injection_namespaces', 'Namespaces with sidecar injection', 'Espacios de nombres con inyección de sidecar', { def: ['microservices'] }),
          list('traffic_rules', 'VirtualService/DestinationRule (canary, retries...)', 'VirtualService/DestinationRule (canary, reintentos...)', { def: ['go-orders: v1=90 v2=10', 'go-payments: retries=3 timeout=2s'] }),
        ],
        outputs: [out('revision', 'Revision', 'Revisión', { col: true })],
        auto: (d) => ({ revision: d.control_plane === 'In-cluster (istiod)' ? 'asm-1-23' : 'asm-managed' }),
        status: { initial: 'ACTIVE', via: 'PROVISIONING', delay: 6000 },
        estimate: () => 37,
      },
    ],
  },
  // ------------------------------------------------------------ BINARY AUTHORIZATION
  {
    id: 'binauthz', cat: 'security', icon: 'verified_user', api: 'binaryauthorization.googleapis.com', apiTitle: 'Binary Authorization API',
    label: L('Binary Authorization', 'Autorización binaria'), desc: L('Deploy-time policies: only signed/attested images reach GKE and Cloud Run', 'Políticas en el despliegue: solo imágenes firmadas/atestiguadas llegan a GKE y Cloud Run'),
    types: [
      {
        id: 'policy', label: L('Policy', 'Política'), singular: L('policy', 'política'), namePattern: '^default$', nameHelp: L('The project has a single policy named default', 'El proyecto tiene una única política llamada default'),
        fields: [
          sel('default_rule', 'Default rule', 'Regla predeterminada', ['Require attestations', 'Allow all images', 'Disallow all images'], { col: true }),
          list('required_attestors', 'Required attestors', 'Atestiguadores requeridos', { col: true }),
          sel('enforcement_mode', 'Enforcement mode', 'Modo de aplicación', ['ENFORCED_BLOCK_AND_AUDIT_LOG', 'DRYRUN_AUDIT_LOG_ONLY'], { col: true }),
          list('allowlist_patterns', 'Exempt image patterns', 'Patrones de imágenes exentas', { def: ['gcr.io/gke-release/*', 'europe-west1-docker.pkg.dev/PROJECT/base/*'] }),
          bool('global_policy_evaluation', 'Trust Google-provided system images', 'Confiar en imágenes del sistema de Google', true),
          code('cluster_rules', 'Cluster-specific rules (YAML)', 'Reglas por clúster (YAML)', { def: 'europe-west1.gke-prod:\n  evaluationMode: REQUIRE_ATTESTATION\n  requireAttestationsBy: [projects/PROJECT/attestors/built-by-cloud-build]\n' }),
        ],
      },
      {
        id: 'attestors', label: L('Attestors', 'Atestiguadores'), singular: L('attestor', 'atestiguador'), cli: 'container binauthz attestors',
        fields: [
          txt('note', 'Container Analysis note', 'Nota de Container Analysis', { def: 'projects/PROJECT/notes/build-attestor-note', col: true, flag: 'attestation-authority-note' }),
          list('public_keys', 'Public keys (KMS key versions / PGP)', 'Claves públicas (versiones de KMS / PGP)', { def: ['projects/PROJECT/locations/global/keyRings/binauthz/cryptoKeys/attestor/cryptoKeyVersions/1'], col: true }),
          DESC(),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ IDENTITY-AWARE PROXY
  {
    id: 'iap', cat: 'security', icon: 'lock', api: 'iap.googleapis.com', apiTitle: 'Cloud Identity-Aware Proxy API',
    label: L('Identity-Aware Proxy'), desc: L('Zero-trust access to web apps and SSH/RDP without VPN or public IPs', 'Acceso de confianza cero a apps web y SSH/RDP sin VPN ni IP públicas'),
    types: [
      {
        id: 'resources', label: L('IAP-secured resources', 'Recursos protegidos con IAP'), singular: L('IAP resource', 'recurso de IAP'), cli: 'iap web', createVerb: 'enable', nameFromFlag: 'service',
        nameLabel: L('Backend service / app', 'Servicio de backend / app'),
        fields: [
          sel('resource_type', 'Resource type', 'Tipo de recurso', ['backend-services', 'app-engine', 'cloud-run', 'tcp-forwarding (VM SSH/RDP)'], { col: true, imm: true }),
          txt('oauth_client', 'OAuth client (optional, Google-managed by default)', 'Cliente OAuth (opcional, administrado por Google)', { def: 'Google-managed' }),
          txt('access_levels', 'Required access levels', 'Niveles de acceso requeridos', { col: true }),
        ],
        status: { initial: 'ENABLED' },
        actions: [A.disable(), A.enable()],
      },
      {
        id: 'bindings', label: L('IAP access (IAM)', 'Acceso de IAP (IAM)'), singular: L('IAP binding', 'vinculación de IAP'),
        namePattern: '^\\S{3,200}$', nameLabel: L('Member', 'Miembro'), nameHelp: L('E.g. user:ana@example.com or group:devs@example.com', 'Ej. user:ana@example.com o group:devs@example.com'),
        fields: [
          ref('resource', 'IAP resource', 'Recurso de IAP', 'iap.resources', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('role', 'Role', 'Rol', ['roles/iap.httpsResourceAccessor', 'roles/iap.tunnelResourceAccessor', 'roles/iap.admin'], { col: true }),
          txt('condition', 'Condition (access level, time...)', 'Condición (nivel de acceso, horario...)', { col: true }),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ VPC SERVICE CONTROLS
  {
    id: 'accesscontext', cat: 'security', icon: 'security', api: 'accesscontextmanager.googleapis.com', apiTitle: 'Access Context Manager API',
    label: L('VPC Service Controls', 'Controles del servicio de VPC'), desc: L('Service perimeters against data exfiltration and access levels', 'Perímetros de servicio contra la exfiltración de datos y niveles de acceso'),
    types: [
      {
        id: 'perimeters', label: L('Service perimeters', 'Perímetros de servicio'), singular: L('service perimeter', 'perímetro de servicio'), cli: 'access-context-manager perimeters', namePattern: '^[A-Za-z0-9_]{1,50}$',
        fields: [
          txt('title', 'Title', 'Título', { req: true, col: true }),
          sel('perimeter_type', 'Perimeter type', 'Tipo de perímetro', ['regular', 'bridge'], { col: true, imm: true }),
          list('resources', 'Protected projects', 'Proyectos protegidos', { def: ['projects/PROJECT_NUMBER'], col: true }),
          list('restricted_services', 'Restricted services', 'Servicios restringidos', { def: ['storage.googleapis.com', 'bigquery.googleapis.com', 'secretmanager.googleapis.com'], col: true }),
          list('access_levels', 'Access levels', 'Niveles de acceso', { flag: 'access-levels' }),
          list('vpc_accessible_services', 'VPC accessible services', 'Servicios accesibles desde la VPC', { def: ['RESTRICTED-SERVICES'] }),
          bool('dry_run', 'Dry-run mode (log violations only)', 'Modo de prueba (solo registrar infracciones)', true, { col: true }),
          code('ingress_policies', 'Ingress rules (YAML)', 'Reglas de entrada (YAML)', { def: '- ingressFrom:\n    identities: [serviceAccount:etl@PROJECT.iam.gserviceaccount.com]\n    sources: [{accessLevel: "*"}]\n  ingressTo:\n    operations: [{serviceName: bigquery.googleapis.com, methodSelectors: [{method: "*"}]}]\n    resources: ["*"]\n' }),
          code('egress_policies', 'Egress rules (YAML)', 'Reglas de salida (YAML)'),
        ],
        status: { initial: 'ACTIVE' },
        actions: [{ id: 'enforce', label: L('Enforce (leave dry-run)', 'Aplicar (salir de modo de prueba)'), icon: 'lock', set: { dry_run: false } },
          { id: 'dry-run', label: L('Back to dry-run', 'Volver a modo de prueba'), icon: 'visibility', set: { dry_run: true } }],
      },
      {
        id: 'levels', label: L('Access levels', 'Niveles de acceso'), singular: L('access level', 'nivel de acceso'), cli: 'access-context-manager levels', namePattern: '^[A-Za-z0-9_]{1,50}$',
        fields: [
          txt('title', 'Title', 'Título', { req: true, col: true }),
          list('ip_subnetworks', 'IP subnetworks', 'Subredes IP', { def: ['203.0.113.0/24'], col: true }),
          list('regions', 'Regions (ISO country codes)', 'Regiones (códigos de país ISO)', { def: ['ES'], col: true }),
          list('members', 'Members', 'Miembros'),
          sel('device_policy', 'Device policy', 'Política de dispositivo', ['None', 'Require screen lock', 'Require corp-owned device', 'Require disk encryption']),
          sel('combining_function', 'Combine conditions with', 'Combinar condiciones con', ['AND', 'OR']),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ BACKUP AND DR
  {
    id: 'backupdr', cat: 'storage', icon: 'settings_backup_restore', api: 'backupdr.googleapis.com', apiTitle: 'Backup and DR Service API',
    label: L('Backup and DR', 'Copia de seguridad y DR'), desc: L('Immutable backup vaults, backup plans, RPO/RTO and disaster recovery strategies', 'Bóvedas inmutables, planes de copia, RPO/RTO y estrategias de recuperación ante desastres'),
    types: [
      {
        id: 'vaults', label: L('Backup vaults', 'Bóvedas de copias'), singular: L('backup vault', 'bóveda de copias'), cli: 'backup-dr backup-vaults',
        fields: [
          region({ flag: 'location' }),
          sel('min_retention', 'Minimum enforced retention', 'Retención mínima obligatoria', ['7d', '14d', '30d', '90d', '365d'], { col: true, flag: 'backup-min-enforced-retention' }),
          sel('access_restriction', 'Access restriction', 'Restricción de acceso', ['WITHIN_ORGANIZATION', 'WITHIN_PROJECT', 'UNRESTRICTED']),
          bool('lock', 'Lock retention (immutable, cannot be shortened)', 'Bloquear retención (inmutable)', false, { col: true }),
          DESC(),
        ],
        status: { initial: 'ACTIVE', via: 'CREATING' },
        estimate: () => 5,
      },
      {
        id: 'plans', label: L('Backup plans', 'Planes de copia'), singular: L('backup plan', 'plan de copia'), cli: 'backup-dr backup-plans',
        fields: [
          ref('vault', 'Backup vault', 'Bóveda de copias', 'backupdr.vaults', { req: true, col: true, imm: true, onDelete: 'restrict', flag: 'backup-vault' }),
          region({ flag: 'location' }),
          sel('resource_type', 'Resource type', 'Tipo de recurso', ['compute.googleapis.com/Instance', 'compute.googleapis.com/Disk', 'sqladmin.googleapis.com/Instance', 'file.googleapis.com/Instance', 'alloydb.googleapis.com/Cluster'], { col: true, imm: true }),
          list('backup_rules', 'Backup rules (id: recurrence, window, retention)', 'Reglas (id: recurrencia, ventana, retención)', { def: ['daily: DAILY 02:00-06:00 retain 30d', 'weekly: WEEKLY SUN retain 12w', 'monthly: MONTHLY 1 retain 12m'], col: true, flag: 'backup-rule' }),
          num('rpo_hours', 'Target RPO (hours)', 'RPO objetivo (horas)', 24, { min: 1, max: 720 }),
          DESC(),
        ],
        status: { initial: 'ACTIVE', via: 'CREATING' },
      },
      {
        id: 'associations', label: L('Protected resources', 'Recursos protegidos'), singular: L('backup plan association', 'asociación de plan de copia'), cli: 'backup-dr backup-plan-associations',
        fields: [
          ref('plan', 'Backup plan', 'Plan de copia', 'backupdr.plans', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true, flag: 'backup-plan' }),
          txt('resource', 'Resource (VM, disk, Cloud SQL instance...)', 'Recurso (VM, disco, instancia de Cloud SQL...)', { req: true, col: true, def: 'instance-1' }),
          region({ flag: 'location' }),
        ],
        outputs: [out('last_backup', 'Last successful backup', 'Última copia correcta', { col: true })],
        auto: () => ({ last_backup: '—' }),
        status: { initial: 'ACTIVE', via: 'CREATING' },
        actions: [{ id: 'trigger-backup', label: L('Back up now (on-demand)', 'Hacer copia ahora (bajo demanda)'), icon: 'backup', from: ['ACTIVE'], apply: () => ({ last_backup: new Date().toISOString() }),
          spawn: (r) => ({ type: 'backupdr.backups', name: `${r.name}-${R.hex(6)}`, data: { association: r.name, resource: r.data.resource } }) }],
      },
      {
        id: 'backups', label: L('Backups (vault)', 'Copias (bóveda)'), singular: L('backup', 'copia'), cli: 'backup-dr backups',
        fields: [
          ref('association', 'Protected resource', 'Recurso protegido', 'backupdr.associations', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          txt('resource', 'Source resource', 'Recurso de origen', { col: true }),
        ],
        outputs: [out('size_gb', 'Size (GB)', 'Tamaño (GB)', { col: true }), out('enforced_until', 'Enforced retention until', 'Retención obligatoria hasta', { col: true })],
        auto: () => ({ size_gb: R.int(5, 500), enforced_until: new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10) }),
        status: { initial: 'SUCCEEDED', via: 'RUNNING', delay: 6000 },
        actions: [{ id: 'restore', label: L('Restore (new resource)', 'Restaurar (recurso nuevo)'), icon: 'settings_backup_restore', from: ['SUCCEEDED'], via: 'RESTORING', to: 'SUCCEEDED', delay: 6000, inc: 'restores' }],
        estimate: (d) => (d.size_gb || 0) * 0.1,
      },
      {
        id: 'drplans', label: L('DR strategies (RPO / RTO)', 'Estrategias de DR (RPO / RTO)'), singular: L('DR strategy', 'estrategia de DR'),
        fields: [
          sel('strategy', 'Strategy', 'Estrategia', ['Backup & restore (cold)', 'Pilot light', 'Warm standby', 'Multi-site active/active'], { col: true }),
          sel('primary_region', 'Primary region', 'Región principal', REGIONS, { def: 'europe-west1', col: true }),
          sel('dr_region', 'DR region', 'Región de DR', REGIONS, { def: 'europe-southwest1', col: true }),
          num('rpo_minutes', 'Target RPO (minutes)', 'RPO objetivo (minutos)', 15, { min: 0, col: true }),
          num('rto_minutes', 'Target RTO (minutes)', 'RTO objetivo (minutos)', 60, { min: 1, col: true }),
          multi('components', 'Components', 'Componentes', ['GKE (Backup for GKE)', 'Cloud SQL (cross-region replica)', 'AlloyDB (secondary cluster)', 'Cloud Storage (dual/multi-region)', 'Compute Engine (Backup and DR / snapshot schedules)', 'Hybrid connectivity redundancy (2+ tunnels/attachments)', 'DNS failover (Cloud DNS)'], { def: ['GKE (Backup for GKE)', 'Cloud SQL (cross-region replica)', 'Cloud Storage (dual/multi-region)'] }),
          code('runbook', 'Runbook', 'Runbook', { def: '1. Declarar desastre (SRE on-call)\n2. Promover réplica de Cloud SQL en la región de DR\n3. Restaurar Backup for GKE en el clúster de DR\n4. Cambiar registros DNS / backend del balanceador\n5. Verificar SLO y comunicar\n' }),
        ],
        outputs: [out('readiness', 'Readiness assessment', 'Evaluación de preparación', { type: 'code' }), out('last_drill', 'Last DR drill', 'Último simulacro de DR', { col: true })],
        analyze: (d, c) => drReadiness(d, c),
        statusFor: (d) => (String(d.readiness || '').includes('GAP') ? 'GAPS_FOUND' : 'READY'),
        status: { initial: 'READY' },
        actions: [{ id: 'reassess', label: L('Reassess readiness', 'Reevaluar preparación'), icon: 'refresh', reanalyze: true, to: 'READY' },
          { id: 'drill', label: L('Run DR drill', 'Ejecutar simulacro de DR'), icon: 'play_arrow', inc: 'drills', apply: (d) => { const rpo = Math.max(0, Math.round((d.rpo_minutes || 15) * (0.4 + Math.random()))); const rto = Math.round((d.rto_minutes || 60) * (0.5 + Math.random() * 0.9)); return { last_drill: `${new Date().toISOString().slice(0, 16)}Z RPO=${rpo}m RTO=${rto}m ${rpo <= (d.rpo_minutes || 15) && rto <= (d.rto_minutes || 60) ? 'PASSED' : 'MISSED TARGET'}` }; } }],
      },
    ],
  },
  // ------------------------------------------------------------ INFRASTRUCTURE MANAGER (Terraform administrado)
  {
    id: 'infra', cat: 'devops', icon: 'account_tree', api: 'config.googleapis.com', apiTitle: 'Infrastructure Manager API',
    label: L('Infrastructure Manager'), desc: L('Managed Terraform: deployments, revisions, previews (plan) and state', 'Terraform administrado: implementaciones, revisiones, vistas previas (plan) y estado'),
    types: [
      {
        id: 'deployments', label: L('Deployments', 'Implementaciones'), singular: L('deployment', 'implementación'), cli: 'infra-manager deployments', createVerb: 'apply', upsertAction: 'apply',
        fields: [
          region({ flag: 'location' }),
          sel('source_type', 'Terraform source', 'Origen de Terraform', ['Git repository', 'Cloud Storage', 'Local directory (uploaded)'], { col: true }),
          txt('git_source_repo', 'Git repository', 'Repositorio Git', { def: 'https://github.com/my-org/infra-terraform', showIf: ['source_type', 'Git repository'], col: true }),
          txt('git_source_directory', 'Directory', 'Directorio', { def: 'envs/prod', showIf: ['source_type', 'Git repository'] }),
          txt('git_source_ref', 'Ref (branch / tag / commit)', 'Referencia (rama / tag / commit)', { def: 'main', showIf: ['source_type', 'Git repository'] }),
          txt('gcs_source', 'Cloud Storage source', 'Origen en Cloud Storage', { def: 'gs://my-bucket/terraform/prod.tar.gz', showIf: ['source_type', 'Cloud Storage'] }),
          fld('input_values', 'Input variables (tfvars)', 'Variables de entrada (tfvars)', 'kv', { def: { project_id: 'PROJECT', region: 'europe-west1', env: 'prod' } }),
          txt('service_account', 'Service account', 'Cuenta de servicio', { req: true, def: 'projects/PROJECT/serviceAccounts/infra-manager@PROJECT.iam.gserviceaccount.com' }),
          sel('tf_version', 'Terraform version', 'Versión de Terraform', ['1.5.7', '1.5.2'], { flag: 'tf-version-constraint' }),
          code('main_tf', 'main.tf (preview)', 'main.tf (vista)', { def: 'module "vpc" {\n  source  = "terraform-google-modules/network/google"\n  version = "~> 9.0"\n  project_id   = var.project_id\n  network_name = "vpc-${var.env}"\n  subnets = [{ subnet_name = "snet-gke", subnet_ip = "10.70.0.0/20", subnet_region = var.region }]\n}\n\nmodule "gke" {\n  source  = "terraform-google-modules/kubernetes-engine/google//modules/private-cluster"\n  name    = "gke-${var.env}"\n  regional = true\n}\n' }),
          LABELS(),
        ],
        outputs: [out('latest_revision', 'Latest revision', 'Última revisión', { col: true }), out('state_file', 'Terraform state', 'Estado de Terraform'), out('resources', 'Managed resources', 'Recursos administrados', { col: true })],
        auto: (d, c) => ({ latest_revision: 'r-1', state_file: `gs://${c.project}-infra-manager-state/${d.__name}/default.tfstate`, resources: R.int(8, 60) }),
        spawnOnCreate: (d) => [{ type: 'infra.revisions', data: { deployment: d.__name, action: 'CREATE' } }],
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 7000 },
        actions: [
          { id: 'apply', label: L('Apply (terraform apply)', 'Aplicar (terraform apply)'), icon: 'play_arrow', from: ['ACTIVE', 'FAILED'], via: 'UPDATING', to: 'ACTIVE', delay: 6000, apply: (d) => ({ latest_revision: `r-${(Number(String(d.latest_revision || 'r-1').slice(2)) || 1) + 1}`, resources: (Number(d.resources) || 10) + R.int(-2, 4) }),
            spawn: (r) => ({ type: 'infra.revisions', data: { deployment: r.name, action: 'UPDATE' } }) },
          { id: 'lock', label: L('Lock deployment', 'Bloquear implementación'), icon: 'lock', from: ['ACTIVE'], to: 'LOCKED' },
          { id: 'unlock', label: L('Unlock', 'Desbloquear'), icon: 'check_circle', from: ['LOCKED'], to: 'ACTIVE' },
          { id: 'export-statefile', label: L('Export state file', 'Exportar archivo de estado'), icon: 'download', inc: 'state_exports' },
        ],
      },
      {
        id: 'revisions', label: L('Revisions', 'Revisiones'), singular: L('revision', 'revisión'), cli: 'infra-manager revisions', autoName: 'num', namePattern: '^[0-9]+$',
        fields: [
          ref('deployment', 'Deployment', 'Implementación', 'infra.deployments', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('action', 'Action', 'Acción', ['CREATE', 'UPDATE', 'DELETE'], { col: true }),
        ],
        outputs: [out('apply_results', 'Apply results', 'Resultado del apply', { col: true }), out('build', 'Cloud Build ID', 'ID de Cloud Build')],
        auto: () => ({ apply_results: `Apply complete! Resources: ${R.int(0, 12)} added, ${R.int(0, 5)} changed, ${R.int(0, 2)} destroyed.`, build: `${R.hex(8)}-${R.hex(4)}-${R.hex(4)}-${R.hex(12)}` }),
        status: { initial: 'APPLIED', via: 'APPLYING', delay: 6000 },
      },
      {
        id: 'previews', label: L('Previews (terraform plan)', 'Vistas previas (terraform plan)'), singular: L('preview', 'vista previa'), cli: 'infra-manager previews',
        fields: [
          ref('deployment', 'Existing deployment (optional)', 'Implementación existente (opcional)', 'infra.deployments', { allowNone: true, onDelete: 'null', col: true }),
          region({ flag: 'location' }),
          sel('preview_mode', 'Preview mode', 'Modo', ['DEFAULT', 'DELETE'], { col: true }),
          txt('git_source_repo', 'Git repository', 'Repositorio Git', { def: 'https://github.com/my-org/infra-terraform' }),
          txt('git_source_directory', 'Directory', 'Directorio', { def: 'envs/prod' }),
          fld('input_values', 'Input variables', 'Variables de entrada', 'kv', { def: {} }),
        ],
        outputs: [out('plan_summary', 'Plan', 'Plan', { col: true })],
        auto: (d) => ({ plan_summary: d.preview_mode === 'DELETE' ? `Plan: 0 to add, 0 to change, ${R.int(5, 40)} to destroy.` : `Plan: ${R.int(0, 9)} to add, ${R.int(0, 4)} to change, ${R.int(0, 2)} to destroy.` }),
        status: { initial: 'SUCCEEDED', via: 'CREATING', delay: 5000 },
        actions: [{ id: 'export', label: L('Export plan (tfplan / JSON)', 'Exportar plan (tfplan / JSON)'), icon: 'download', inc: 'exports' }],
      },
    ],
  },
  // ------------------------------------------------------------ DEPLOYMENT MANAGER (heredado)
  {
    id: 'deploymentmanager', cat: 'devops', icon: 'schema', api: 'deploymentmanager.googleapis.com', apiTitle: 'Cloud Deployment Manager V2 API',
    label: L('Deployment Manager'), desc: L('Legacy declarative templates (YAML/Jinja). Migrate to Infrastructure Manager', 'Plantillas declarativas heredadas (YAML/Jinja). Migrar a Infrastructure Manager'),
    types: [
      {
        id: 'deployments', label: L('Deployments', 'Implementaciones'), singular: L('deployment', 'implementación'), cli: 'deployment-manager deployments',
        fields: [
          code('config', 'Configuration (YAML)', 'Configuración (YAML)', { req: true, def: 'resources:\n- name: vm-dm-1\n  type: compute.v1.instance\n  properties:\n    zone: europe-west1-b\n    machineType: zones/europe-west1-b/machineTypes/e2-small\n', flag: 'config' }),
          bool('preview', 'Preview only', 'Solo vista previa'),
          DESC(),
        ],
        outputs: [out('manifest', 'Manifest', 'Manifiesto', { col: true })],
        auto: () => ({ manifest: `manifest-${Date.now()}` }),
        statusFor: (d) => (d.preview ? 'PREVIEW' : 'DONE'),
        status: { initial: 'DONE', via: 'RUNNING', delay: 5000 },
        actions: [{ id: 'commit-preview', label: L('Deploy previewed config', 'Desplegar la vista previa'), icon: 'play_arrow', from: ['PREVIEW'], via: 'RUNNING', to: 'DONE', set: { preview: false } }],
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD DEPLOY (entrega continua)
  {
    id: 'clouddeploy', cat: 'devops', icon: 'rocket_launch', api: 'clouddeploy.googleapis.com', apiTitle: 'Cloud Deploy API',
    label: L('Cloud Deploy'), desc: L('Continuous delivery to GKE and Cloud Run with promotions, approvals and rollbacks', 'Entrega continua a GKE y Cloud Run con promociones, aprobaciones y reversiones'),
    types: [
      {
        id: 'pipelines', label: L('Delivery pipelines', 'Canalizaciones de entrega'), singular: L('delivery pipeline', 'canalización de entrega'), cli: 'deploy delivery-pipelines',
        fields: [
          region(),
          list('stages', 'Stages (target IDs, in order)', 'Etapas (ID de destinos, en orden)', { req: true, def: ['dev', 'staging', 'prod'], col: true }),
          sel('strategy', 'Deployment strategy', 'Estrategia de despliegue', ['Standard', 'Canary 25% / 50% / 100%', 'Canary with Service Mesh / Gateway API'], { col: true }),
          bool('verify', 'Run deployment verification (skaffold verify)', 'Ejecutar verificación del despliegue (skaffold verify)'),
          DESC(), LABELS(),
        ],
        status: { initial: 'ACTIVE' },
        actions: [{ id: 'suspend', label: L('Suspend', 'Suspender'), icon: 'pause', from: ['ACTIVE'], to: 'SUSPENDED' }, { id: 'resume', label: L('Resume', 'Reanudar'), icon: 'play_arrow', from: ['SUSPENDED'], to: 'ACTIVE' }],
      },
      {
        id: 'targets', label: L('Targets', 'Destinos'), singular: L('target', 'destino'), cli: 'deploy targets',
        fields: [
          region(),
          sel('runtime', 'Runtime', 'Entorno de ejecución', ['GKE', 'GKE Enterprise (fleet membership)', 'Cloud Run', 'Custom target'], { col: true }),
          txt('gke_cluster', 'GKE cluster (projects/P/locations/L/clusters/C)', 'Clúster de GKE (projects/P/locations/L/clusters/C)', { showIf: ['runtime', 'GKE'], def: 'projects/PROJECT/locations/europe-west1/clusters/gke-prod', col: true }),
          txt('run_location', 'Cloud Run location', 'Ubicación de Cloud Run', { showIf: ['runtime', 'Cloud Run'], def: 'projects/PROJECT/locations/europe-west1' }),
          bool('require_approval', 'Require approval', 'Requerir aprobación', false, { col: true }),
          txt('execution_sa', 'Execution service account', 'Cuenta de servicio de ejecución'),
          fld('deploy_parameters', 'Deploy parameters', 'Parámetros de despliegue', 'kv', { def: {} }),
        ],
      },
      {
        id: 'releases', label: L('Releases', 'Versiones (releases)'), singular: L('release', 'release'), cli: 'deploy releases',
        fields: [
          ref('pipeline', 'Delivery pipeline', 'Canalización de entrega', 'clouddeploy.pipelines', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true, flag: 'delivery-pipeline' }),
          region(),
          fld('images', 'Images (name=image:tag)', 'Imágenes (nombre=imagen:tag)', 'kv', { def: { app: 'europe-west1-docker.pkg.dev/PROJECT/apps/app:1.0.0' }, col: true }),
          txt('skaffold_file', 'Skaffold file', 'Archivo de Skaffold', { def: 'skaffold.yaml' }),
          txt('source', 'Source', 'Origen', { def: '.' }),
          txt('to_target', 'First target (empty = first stage)', 'Primer destino (vacío = primera etapa)'),
        ],
        outputs: [out('render_state', 'Render state', 'Estado de renderizado')],
        auto: () => ({ render_state: 'SUCCEEDED' }),
        spawnOnCreate: (d, c) => { const pl = c && c.get('clouddeploy.pipelines', d.pipeline); const tg = d.to_target || pl?.data.stages?.[0]; return tg ? [{ type: 'clouddeploy.rollouts', name: `${d.__name}-to-${tg}-0001`.toLowerCase().slice(0, 63), data: { release: d.__name, target: tg } }] : []; },
        status: { initial: 'SUCCEEDED', via: 'RENDERING', delay: 3000 },
        actions: [
          { id: 'promote', label: L('Promote to next target', 'Promover al siguiente destino'), icon: 'arrow_forward', from: ['SUCCEEDED'],
            spawn: (r, c) => {
              const stages = c.get('clouddeploy.pipelines', r.data.pipeline)?.data.stages || [];
              const done = c.list('clouddeploy.rollouts').filter((x) => x.data.release === r.name).map((x) => stages.indexOf(x.data.target));
              const next = stages[Math.max(-1, ...done) + 1];
              return next ? { type: 'clouddeploy.rollouts', name: `${r.name}-to-${next}-0001`.toLowerCase().slice(0, 63), data: { release: r.name, target: next } } : null;
            } },
          { id: 'abandon', label: L('Abandon release', 'Abandonar release'), icon: 'block', from: ['SUCCEEDED'], to: 'ABANDONED' },
        ],
      },
      {
        id: 'rollouts', label: L('Rollouts', 'Lanzamientos (rollouts)'), singular: L('rollout', 'rollout'), cli: 'deploy rollouts',
        fields: [
          ref('release', 'Release', 'Release', 'clouddeploy.releases', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          txt('target', 'Target', 'Destino', { req: true, col: true, imm: true }),
          sel('phase', 'Phase', 'Fase', ['stable', 'canary-25', 'canary-50']),
        ],
        statusFor: (d, c) => (c.get('clouddeploy.targets', d.target)?.data.require_approval ? 'PENDING_APPROVAL' : 'SUCCEEDED'),
        status: { initial: 'SUCCEEDED', via: 'PENDING', delay: 4000 },
        actions: [
          { id: 'approve', label: L('Approve', 'Aprobar'), icon: 'check_circle', from: ['PENDING_APPROVAL'], via: 'IN_PROGRESS', to: 'SUCCEEDED', delay: 5000 },
          { id: 'reject', label: L('Reject', 'Rechazar'), icon: 'block', from: ['PENDING_APPROVAL'], to: 'REJECTED' },
          { id: 'advance', label: L('Advance canary phase', 'Avanzar fase canary'), icon: 'arrow_forward', from: ['SUCCEEDED'], apply: (d) => ({ phase: d.phase === 'canary-25' ? 'canary-50' : 'stable' }) },
          { id: 'rollback', label: L('Roll back target', 'Revertir destino'), icon: 'replay', from: ['SUCCEEDED'], via: 'IN_PROGRESS', to: 'ROLLED_BACK', delay: 4000 },
          { id: 'retry-job', label: L('Retry', 'Reintentar'), icon: 'replay', from: ['FAILED', 'ROLLED_BACK'], via: 'IN_PROGRESS', to: 'SUCCEEDED' },
        ],
      },
    ],
  },
  // ------------------------------------------------------------ MANAGED SERVICE FOR APACHE KAFKA
  {
    id: 'kafka', cat: 'analytics', icon: 'forum', api: 'managedkafka.googleapis.com', apiTitle: 'Managed Service for Apache Kafka API',
    label: L('Managed Service for Apache Kafka', 'Servicio administrado para Apache Kafka'), desc: L('Managed Apache Kafka clusters, topics and consumer groups', 'Clústeres, temas y grupos de consumidores de Apache Kafka administrados'),
    types: [
      {
        id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('Kafka cluster', 'clúster de Kafka'), cli: 'managed-kafka clusters',
        fields: [
          region({ flag: 'location' }),
          num('cpu', 'vCPU', 'vCPU', 3, { min: 3, max: 3000, col: true }),
          num('memory', 'Memory (GiB)', 'Memoria (GiB)', 12, { min: 3, col: true }),
          list('subnets', 'Subnets (PSC access)', 'Subredes (acceso PSC)', { def: ['projects/PROJECT/regions/europe-west1/subnetworks/default'] }),
          bool('auto_rebalance', 'Auto rebalance on scale-up', 'Reequilibrio automático al escalar', true),
          sel('encryption', 'Encryption', 'Encriptación', ['Google-managed', 'Customer-managed (CMEK)']),
          kmsKey('encryption', 'Customer-managed (CMEK)', { flag: 'encryption-key' }),
          bool('mtls', 'mTLS client authentication', 'Autenticación de clientes mTLS'),
          LABELS(),
        ],
        outputs: [out('bootstrap_address', 'Bootstrap address', 'Dirección de arranque', { col: true })],
        auto: (d, c) => ({ bootstrap_address: `bootstrap.${d.__name}.${d.region}.managedkafka.${c.project}.cloud.goog:9092` }),
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 8000 },
        actions: [{ id: 'scale-up', label: L('Scale up (+3 vCPU, +12 GiB)', 'Escalar (+3 vCPU, +12 GiB)'), icon: 'add', from: ['ACTIVE'], via: 'UPDATING', to: 'ACTIVE', apply: (d) => ({ cpu: (Number(d.cpu) || 3) + 3, memory: (Number(d.memory) || 12) + 12 }) }],
        estimate: (d) => (d.cpu || 3) * 65.7 + (d.memory || 12) * 8.9,
      },
      {
        id: 'topics', label: L('Topics', 'Temas'), singular: L('topic', 'tema'), cli: 'managed-kafka topics', namePattern: '^[A-Za-z0-9._-]{1,249}$',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'kafka.clusters', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          num('partitions', 'Partitions', 'Particiones', 6, { min: 1, max: 10000, col: true }),
          num('replication_factor', 'Replication factor', 'Factor de replicación', 3, { min: 1, max: 5, col: true, imm: true }),
          fld('configs', 'Topic configs', 'Configuración del tema', 'kv', { def: { 'retention.ms': '604800000', 'cleanup.policy': 'delete', 'min.insync.replicas': '2' }, col: true }),
        ],
        actions: [{ id: 'add-partitions', label: L('Add 3 partitions', 'Añadir 3 particiones'), icon: 'add', apply: (d) => ({ partitions: (Number(d.partitions) || 1) + 3 }) }],
      },
      {
        id: 'consumergroups', label: L('Consumer groups', 'Grupos de consumidores'), singular: L('consumer group', 'grupo de consumidores'), cli: 'managed-kafka consumer-groups',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'kafka.clusters', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          list('topics', 'Subscribed topics', 'Temas suscritos', { col: true }),
        ],
        outputs: [out('lag', 'Total lag (messages)', 'Retraso total (mensajes)', { col: true })],
        auto: () => ({ lag: R.int(0, 5000) }),
        status: { initial: 'STABLE' },
        actions: [{ id: 'reset-offsets', label: L('Reset offsets to latest', 'Restablecer offsets al último'), icon: 'restart_alt', set: { lag: 0 } }],
      },
    ],
  },
  // ------------------------------------------------------------ ALLOYDB
  {
    id: 'alloydb', cat: 'databases', icon: 'database', api: 'alloydb.googleapis.com', apiTitle: 'AlloyDB API',
    label: L('AlloyDB for PostgreSQL', 'AlloyDB para PostgreSQL'), desc: L('PostgreSQL-compatible: HA, read pools, columnar engine, pgvector/ScaNN and PostGIS', 'Compatible con PostgreSQL: HA, grupos de lectura, motor columnar, pgvector/ScaNN y PostGIS'),
    types: [
      {
        id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('AlloyDB cluster', 'clúster de AlloyDB'), cli: 'alloydb clusters',
        fields: [
          region(),
          sel('cluster_type', 'Cluster type', 'Tipo de clúster', ['PRIMARY', 'SECONDARY (cross-region DR)'], { col: true, imm: true }),
          ref('primary_cluster', 'Primary cluster', 'Clúster principal', 'alloydb.clusters', { allowNone: true, imm: true, onDelete: 'restrict', showIf: ['cluster_type', 'SECONDARY (cross-region DR)'] }),
          network(),
          pass('password', 'postgres user password', 'Contraseña del usuario postgres', { req: true, reqUnless: 'primary_cluster' }),
          sel('database_version', 'PostgreSQL version', 'Versión de PostgreSQL', ['POSTGRES_16', 'POSTGRES_15', 'POSTGRES_14'], { col: true }),
          bool('automated_backup', 'Automated backups', 'Copias automáticas', true, { sec: 'data' }),
          num('backup_retention_days', 'Backup retention (days)', 'Retención de copias (días)', 14, { min: 1, max: 365, sec: 'data' }),
          bool('continuous_backup', 'Continuous backup (PITR)', 'Copia continua (PITR)', true, { sec: 'data' }),
          num('recovery_window_days', 'Recovery window (days)', 'Ventana de recuperación (días)', 14, { min: 1, max: 35, sec: 'data', flag: 'continuous-backup-recovery-window-days' }),
          sel('encryption', 'Encryption', 'Encriptación', ['Google-managed', 'Customer-managed (CMEK)'], { sec: 'data' }),
          kmsKey('encryption', 'Customer-managed (CMEK)', { sec: 'data' }),
          multi('extensions', 'Extensions', 'Extensiones', ['vector (pgvector)', 'alloydb_scann', 'google_ml_integration', 'postgis', 'pg_stat_statements', 'pgaudit'], { def: ['vector (pgvector)', 'postgis'], col: true }),
        ],
        status: { initial: 'READY', via: 'CREATING', delay: 7000 },
        actions: [{ id: 'promote', label: L('Promote secondary (DR)', 'Promover secundario (DR)'), icon: 'arrow_upward', from: ['READY'], via: 'PROMOTING', to: 'READY', apply: (d) => (String(d.cluster_type).startsWith('SECONDARY') ? { cluster_type: 'PRIMARY', primary_cluster: '' } : {}) },
          { id: 'switchover', label: L('Switchover', 'Switchover'), icon: 'sync_alt', from: ['READY'], via: 'PROMOTING', to: 'READY', inc: 'switchovers' }],
        estimate: () => 10,
      },
      {
        id: 'instances', label: L('Instances', 'Instancias'), singular: L('AlloyDB instance', 'instancia de AlloyDB'), cli: 'alloydb instances',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'alloydb.clusters', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          sel('instance_type', 'Instance type', 'Tipo de instancia', ['PRIMARY', 'READ_POOL'], { col: true, imm: true }),
          sel('cpu_count', 'vCPU', 'vCPU', ['2', '4', '8', '16', '32', '64', '96', '128'], { def: '4', col: true }),
          num('read_pool_node_count', 'Read pool nodes', 'Nodos del grupo de lectura', 2, { min: 1, max: 20, showIf: ['instance_type', 'READ_POOL'] }),
          sel('availability_type', 'Availability', 'Disponibilidad', ['REGIONAL', 'ZONAL'], { col: true }),
          bool('columnar_engine', 'Columnar engine (analytics)', 'Motor columnar (analítica)'),
          bool('public_ip', 'Public IP (authorized networks)', 'IP pública (redes autorizadas)', false, { flag: 'assign-inbound-public-ip' }),
          fld('database_flags', 'Database flags', 'Marcas de base de datos', 'kv', { def: {} }),
        ],
        outputs: [out('ip_address', 'IP address', 'Dirección IP', { col: true })],
        auto: () => ({ ip_address: R.ipInt() }),
        status: { initial: 'READY', via: 'CREATING', delay: 7000 },
        actions: [A.restart('READY'), { id: 'failover', label: L('Failover', 'Conmutación por error'), icon: 'swap_horiz', from: ['READY'], via: 'MAINTENANCE', to: 'READY' }],
        estimate: (d) => { const cpu = Number(d.cpu_count) || 4; const node = cpu * 48.2 + cpu * 8 * 8.18; return d.instance_type === 'READ_POOL' ? node * (d.read_pool_node_count || 1) : node * (d.availability_type === 'REGIONAL' ? 2 : 1); },
      },
      {
        id: 'backups', label: L('Backups', 'Copias de seguridad'), singular: L('AlloyDB backup', 'copia de AlloyDB'), cli: 'alloydb backups',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'alloydb.clusters', { req: true, col: true, imm: true, onDelete: 'cascade', parent: true }),
          region(),
          sel('backup_type', 'Type', 'Tipo', ['ON_DEMAND', 'AUTOMATED', 'CONTINUOUS'], { col: true }),
        ],
        outputs: [out('size_gb', 'Size (GB)', 'Tamaño (GB)', { col: true })],
        auto: () => ({ size_gb: R.int(1, 400) }),
        status: { initial: 'READY', via: 'CREATING', delay: 5000 },
        actions: [{ id: 'restore', label: L('Restore to a new cluster', 'Restaurar en un clúster nuevo'), icon: 'settings_backup_restore', from: ['READY'],
          spawn: (r, c) => { const src = c.get('alloydb.clusters', r.data.cluster); return src ? { type: 'alloydb.clusters', name: `${src.name}-restored-${R.hex(4)}`, data: { ...src.data, cluster_type: 'PRIMARY', primary_cluster: '' } } : null; } }],
        estimate: (d) => (d.size_gb || 0) * 0.1,
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD TRACE
  {
    id: 'trace', cat: 'operations', icon: 'linear_scale', api: 'cloudtrace.googleapis.com', apiTitle: 'Cloud Trace API',
    label: L('Trace', 'Trace'), desc: L('Distributed tracing (OpenTelemetry): latency per span and request', 'Trazas distribuidas (OpenTelemetry): latencia por span y solicitud'),
    types: [
      {
        id: 'traces', label: L('Trace explorer', 'Explorador de trazas'), singular: L('trace', 'traza'), autoName: 'hex', nameLabel: L('Trace ID', 'ID de la traza'),
        fields: [
          txt('service', 'Service', 'Servicio', { req: true, def: 'go-orders', col: true }),
          txt('root_span', 'Root span', 'Span raíz', { def: 'POST /api/orders', col: true }),
          num('latency_ms', 'Latency (ms)', 'Latencia (ms)', 230, { min: 0, col: true }),
          num('spans', 'Spans', 'Spans', 12, { min: 1, col: true }),
          num('http_status', 'HTTP status', 'Estado HTTP', 200, { min: 100, max: 599, col: true }),
          list('span_breakdown', 'Span breakdown (span: ms)', 'Desglose de spans (span: ms)', { def: ['go-orders POST /api/orders: 230', 'mongodb find orders: 35', 'rabbitmq publish order.created: 8', 'go-payments POST /charge: 150'] }),
          sel('source', 'Instrumentation', 'Instrumentación', ['OpenTelemetry SDK', 'OpenTelemetry Collector', 'Cloud Service Mesh (Envoy)', 'Cloud Run / Load Balancer (automatic)']),
        ],
      },
    ],
  },
  // ------------------------------------------------------------ ERROR REPORTING
  {
    id: 'errorreporting', cat: 'operations', icon: 'bug_report', api: 'clouderrorreporting.googleapis.com', apiTitle: 'Error Reporting API',
    label: L('Error Reporting'), desc: L('Groups application errors and exceptions; notifies new errors', 'Agrupa errores y excepciones de aplicaciones; avisa de errores nuevos'),
    types: [
      {
        id: 'groups', label: L('Error groups', 'Grupos de errores'), singular: L('error group', 'grupo de errores'), autoName: 'hex', nameLabel: L('Group ID', 'ID del grupo'),
        fields: [
          txt('service', 'Service', 'Servicio', { req: true, def: 'go-payments', col: true }),
          txt('version', 'Version', 'Versión', { def: '2.3.5', col: true }),
          txt('exception_type', 'Error', 'Error', { def: 'panic: runtime error: invalid memory address or nil pointer dereference', col: true }),
          num('occurrences', 'Occurrences', 'Ocurrencias', 17, { min: 1, col: true }),
          num('affected_users', 'Affected users', 'Usuarios afectados', 4, { min: 0 }),
          code('stack', 'Stack trace', 'Traza de pila', { def: 'goroutine 42 [running]:\nmain.(*PaymentHandler).Charge(...)\n\t/app/handler.go:88\nnet/http.HandlerFunc.ServeHTTP(...)' }),
          txt('issue_url', 'Linked issue', 'Incidencia vinculada'),
        ],
        status: { initial: 'OPEN' },
        actions: [{ id: 'acknowledge', label: L('Acknowledge', 'Reconocer'), icon: 'done', from: ['OPEN'], to: 'ACKNOWLEDGED' },
          { id: 'resolve', label: L('Resolve', 'Resolver'), icon: 'check_circle', from: ['OPEN', 'ACKNOWLEDGED'], to: 'RESOLVED' },
          { id: 'mute', label: L('Mute', 'Silenciar'), icon: 'notifications_off', from: ['OPEN', 'ACKNOWLEDGED'], to: 'MUTED' },
          { id: 'reopen', label: L('Reopen', 'Reabrir'), icon: 'replay', from: ['RESOLVED', 'MUTED', 'ACKNOWLEDGED'], to: 'OPEN' }],
      },
    ],
  },
  // ------------------------------------------------------------ CLOUD PROFILER
  {
    id: 'profiler', cat: 'operations', icon: 'speed', api: 'cloudprofiler.googleapis.com', apiTitle: 'Cloud Profiler API',
    label: L('Profiler'), desc: L('Continuous CPU and heap profiling in production', 'Perfilado continuo de CPU y memoria en producción'),
    types: [
      {
        id: 'profiles', label: L('Profiles', 'Perfiles'), singular: L('profile', 'perfil'), autoName: 'hex',
        fields: [
          txt('service', 'Service', 'Servicio', { req: true, def: 'go-orders', col: true }),
          txt('version', 'Version', 'Versión', { def: '2.3.1', col: true }),
          sel('language', 'Language', 'Lenguaje', ['Go', 'Java', 'Node.js', 'Python'], { col: true }),
          sel('profile_type', 'Profile type', 'Tipo de perfil', ['CPU time', 'Heap', 'Allocated heap', 'Contention', 'Threads', 'Wall time'], { col: true }),
          sel('zone', 'Zone', 'Zona', ZONES, { def: 'europe-west1-b' }),
        ],
        outputs: [out('top_frames', 'Top functions (flame graph)', 'Funciones principales (gráfico de llamas)', { type: 'code' })],
        auto: (d) => ({ top_frames: ({ Go: ['runtime.mallocgc 18%', 'encoding/json.Marshal 14%', 'go.mongodb.org/mongo-driver.(*Collection).Find 11%', 'net/http.(*conn).serve 9%'], Java: ['java.util.HashMap.resize 15%', 'com.fasterxml.jackson.databind.ObjectMapper.writeValue 12%', 'org.hibernate.loader.Loader.doQuery 10%'], 'Node.js': ['JSON.stringify 16%', '(garbage collector) 12%', 'express.Router.handle 8%'], Python: ['json.dumps 17%', 'sqlalchemy.orm.query.Query.all 13%', 'pandas.core.frame.DataFrame.merge 11%'] }[d.language] || []).join('\n') }),
      },
    ],
  },
];

// =====================================================================
//  Índices derivados
// =====================================================================
export const TYPES = {};
for (const s of SERVICES) {
  for (const t of s.types) {
    t.key = `${s.id}.${t.id}`;
    t.service = s.id;
    t.fields = t.fields || [];
    t.outputs = t.outputs || [];
    t.actions = t.actions || [];
    t.parentField = (t.fields.find(f => f.parent) || {}).id || null;
    TYPES[t.key] = t;
  }
}
export const getType = (key) => TYPES[key];
export const getService = (id) => SERVICES.find(s => s.id === id);

// Lista de APIs (biblioteca)
export const API_LIST = [];
for (const s of SERVICES) {
  if (s.api && !API_LIST.find(a => a.api === s.api)) API_LIST.push({ api: s.api, title: s.apiTitle || s.label.en, service: s.id, icon: s.icon, desc: s.desc });
}
for (const extra of [
  { api: 'iam.googleapis.com', title: 'Identity and Access Management (IAM) API', service: 'iam', icon: 'admin_panel_settings', desc: L('Manages identity and access control', 'Administra la identidad y el control de acceso') },
  { api: 'cloudresourcemanager.googleapis.com', title: 'Cloud Resource Manager API', service: null, icon: 'account_tree', desc: L('Creates, reads and updates metadata for Google Cloud containers', 'Crea, lee y actualiza metadatos de contenedores de Google Cloud') },
  { api: 'serviceusage.googleapis.com', title: 'Service Usage API', service: 'apis', icon: 'api', desc: L('Enables services that service consumers want to use', 'Habilita los servicios que se desean usar') },
  { api: 'cloudbilling.googleapis.com', title: 'Cloud Billing API', service: 'billing', icon: 'payments', desc: L('Allows developers to manage billing', 'Permite administrar la facturación') },
  { api: 'generativelanguage.googleapis.com', title: 'Gemini API', service: null, icon: 'auto_awesome', desc: L('Gemini models for generative AI', 'Modelos Gemini para IA generativa') },
  { api: 'eventarc.googleapis.com', title: 'Eventarc API', service: null, icon: 'bolt', desc: L('Build event-driven architectures', 'Crear arquitecturas controladas por eventos') },
  { api: 'translate.googleapis.com', title: 'Cloud Translation API', service: null, icon: 'translate', desc: L('Dynamic text translation', 'Traducción dinámica de texto') },
  { api: 'vision.googleapis.com', title: 'Cloud Vision API', service: null, icon: 'visibility', desc: L('Image labeling, face, logo and landmark detection, OCR', 'Etiquetado de imágenes, detección de rostros, logotipos y OCR') },
  { api: 'speech.googleapis.com', title: 'Cloud Speech-to-Text API', service: null, icon: 'mic', desc: L('Speech recognition', 'Reconocimiento de voz') },
]) API_LIST.push(extra);

// APIs habilitadas por defecto en un proyecto nuevo (como en GCP real)
export const DEFAULT_APIS = [
  'bigquery.googleapis.com', 'storage.googleapis.com', 'logging.googleapis.com', 'monitoring.googleapis.com',
  'cloudresourcemanager.googleapis.com', 'serviceusage.googleapis.com', 'iam.googleapis.com', 'cloudbilling.googleapis.com',
];

// Tipos de recurso que referencian al tipo dado (para eliminaciones en cascada / restricción)
export function refsTo(typeKey) {
  const res = [];
  for (const t of Object.values(TYPES)) for (const f of t.fields) if (f.type === 'ref' && f.ref === typeKey) res.push({ type: t, field: f });
  return res;
}

// Evalúa si un campo debe mostrarse (showIf)
export function fieldVisible(f, data) {
  if (!f.showIf) return true;
  const [dep, ...vals] = f.showIf;
  return vals.some(v => (data || {})[dep] === v || (typeof v === 'boolean' && !!(data || {})[dep] === v));
}

export const helpers = R;
export { regionCode, inCidr, isPrivateIp };

// =====================================================================
//  Catálogo de la calculadora de precios (preventa). Precios orientativos en USD/mes
//  (us-central1 / europe-west1, lista pública aproximada). Sirven para dimensionar y comparar, no para facturar.
// =====================================================================
const vcpusOf = (m) => { if (/micro|small|medium/.test(m || '')) return 2; const x = /-(\d+)g?$/.exec(m || ''); return x ? Number(x[1]) : 2; };
const STORAGE_GB = { STANDARD: 0.020, NEARLINE: 0.010, COLDLINE: 0.004, ARCHIVE: 0.0012 };
export const PRICING = [
  {
    id: 'compute', icon: 'computer', label: L('Compute Engine (VMs)', 'Compute Engine (VM)'),
    fields: [machine('machine_type', { def: 'e2-standard-4' }), num('count', 'Number of VMs', 'Número de VM', 2, { min: 1 }), num('hours', 'Hours per month', 'Horas al mes', 730, { min: 1, max: 730 }),
      sel('model', 'Pricing model', 'Modelo de precio', ['On-demand', 'Spot', 'CUD 1 year', 'CUD 3 years']),
      sel('os', 'OS license', 'Licencia del SO', ['Free (Debian, Ubuntu, Rocky, COS)', 'RHEL', 'SLES', 'Windows Server']),
      sel('disk_type', 'Disk type', 'Tipo de disco', DISK_TYPES), num('disk_gb', 'Disk per VM (GB)', 'Disco por VM (GB)', 50, { min: 10 })],
    price: (d) => { const h = (d.hours || 730) / 730; const f = { Spot: 0.35, 'CUD 1 year': 0.63, 'CUD 3 years': 0.45 }[d.model] || 1; const v = vcpusOf(d.machine_type); const lic = { RHEL: v <= 4 ? 43.8 : 94.9, SLES: 14.6, 'Windows Server': 0.046 * 730 * v }[d.os] || 0; return (d.count || 1) * ((MACHINE_PRICES[d.machine_type] || 25) * h * f + lic * h + (d.disk_gb || 0) * (DISK_PRICE[d.disk_type] || 0.1)); },
  },
  {
    id: 'gke', icon: 'view_in_ar', label: L('Google Kubernetes Engine'),
    fields: [sel('mode', 'Mode', 'Modo', ['Standard', 'Autopilot']), num('clusters', 'Clusters', 'Clústeres', 1, { min: 1 }),
      num('nodes', 'Nodes (Standard)', 'Nodos (Standard)', 3, { min: 0, showIf: ['mode', 'Standard'] }), machine('machine_type', { def: 'e2-standard-4', showIf: ['mode', 'Standard'] }),
      bool('spot', 'Spot nodes', 'Nodos Spot', false, { showIf: ['mode', 'Standard'] }),
      num('vcpu', 'Pod vCPU requested (Autopilot)', 'vCPU solicitadas por pods (Autopilot)', 8, { min: 0, showIf: ['mode', 'Autopilot'] }),
      num('mem', 'Pod memory GiB (Autopilot)', 'Memoria de pods GiB (Autopilot)', 32, { min: 0, showIf: ['mode', 'Autopilot'] }),
      bool('enterprise', 'GKE Enterprise (per vCPU)', 'GKE Enterprise (por vCPU)')],
    price: (d) => { const fee = (d.clusters || 1) * 73; if (d.mode === 'Autopilot') return fee + (d.vcpu || 0) * 0.0445 * 730 + (d.mem || 0) * 0.0049225 * 730 + (d.enterprise ? (d.vcpu || 0) * 0.00822 * 730 : 0); const n = d.nodes || 0; return fee + n * (MACHINE_PRICES[d.machine_type] || 98) * (d.spot ? 0.35 : 1) + n * 100 * 0.1 + (d.enterprise ? n * vcpusOf(d.machine_type) * 0.00822 * 730 : 0); },
  },
  {
    id: 'run', icon: 'rocket_launch', label: L('Cloud Run'),
    fields: [sel('vcpu', 'vCPU per instance', 'vCPU por instancia', ['1', '2', '4', '8']), num('mem', 'Memory (GiB)', 'Memoria (GiB)', 0.5, { min: 0.125 }),
      num('requests_m', 'Requests per month (millions)', 'Solicitudes al mes (millones)', 10, { min: 0 }), num('latency_ms', 'Average latency (ms)', 'Latencia media (ms)', 200, { min: 1 }),
      num('concurrency', 'Concurrency', 'Simultaneidad', 80, { min: 1 }), num('min_instances', 'Minimum instances', 'Instancias mínimas', 0, { min: 0 })],
    price: (d) => { const v = Number(d.vcpu) || 1; const secs = (d.requests_m || 0) * 1e6 * (d.latency_ms || 200) / 1000 / Math.max(1, Math.min(d.concurrency || 80, 10)); const active = secs * (v * 0.000024 + (d.mem || 0.5) * 0.0000025); const req = Math.max(0, (d.requests_m || 0) - 2) * 0.4; const idle = (d.min_instances || 0) * 2.628e6 * (v * 0.0000025 + (d.mem || 0.5) * 0.0000025); return active + req + idle; },
  },
  {
    id: 'storage', icon: 'inventory_2', label: L('Cloud Storage'),
    fields: [sel('storage_class', 'Storage class', 'Clase', ['STANDARD', 'NEARLINE', 'COLDLINE', 'ARCHIVE']), sel('location_type', 'Location type', 'Tipo de ubicación', ['Region', 'Dual-region', 'Multi-region']),
      bool('turbo', 'Turbo replication (RPO 15 min)', 'Replicación turbo (RPO 15 min)', false, { showIf: ['location_type', 'Dual-region'] }),
      num('gb', 'Stored data (GB)', 'Datos almacenados (GB)', 1000, { min: 0 }), num('ops_m', 'Class A operations (millions)', 'Operaciones clase A (millones)', 1, { min: 0 }),
      num('egress_gb', 'Internet egress (GB)', 'Salida a internet (GB)', 100, { min: 0 })],
    price: (d) => { const m = { Region: 1, 'Dual-region': 1.8, 'Multi-region': 1.3 }[d.location_type] || 1; return (d.gb || 0) * (STORAGE_GB[d.storage_class] || 0.02) * m + (d.turbo ? (d.gb || 0) * 0.04 * 0.1 : 0) + (d.ops_m || 0) * 5 + (d.egress_gb || 0) * 0.12; },
  },
  {
    id: 'sql', icon: 'database', label: L('Cloud SQL'),
    fields: [sel('engine', 'Engine', 'Motor', ['PostgreSQL', 'MySQL', 'SQL Server Standard', 'SQL Server Enterprise']), sel('edition', 'Edition', 'Edición', ['Enterprise', 'Enterprise Plus']),
      num('vcpu', 'vCPU', 'vCPU', 2, { min: 1 }), num('mem_gb', 'Memory (GB)', 'Memoria (GB)', 8, { min: 1 }), bool('ha', 'High availability (regional)', 'Alta disponibilidad (regional)', true),
      num('storage_gb', 'SSD storage (GB)', 'Almacenamiento SSD (GB)', 100, { min: 10 }), num('backup_gb', 'Backups (GB)', 'Copias (GB)', 100, { min: 0 }),
      num('replicas', 'Read / cross-region replicas', 'Réplicas de lectura / entre regiones', 0, { min: 0 })],
    price: (d) => { const e = d.edition === 'Enterprise Plus' ? 1.3 : 1; const inst = ((d.vcpu || 1) * 30.15 + (d.mem_gb || 1) * 5.11) * e; const lic = { 'SQL Server Standard': 94.9, 'SQL Server Enterprise': 343 }[d.engine] || 0; const one = inst + (d.storage_gb || 0) * 0.17 + lic * (d.vcpu || 1); return one * (d.ha ? 2 : 1) + (d.backup_gb || 0) * 0.08 + (d.replicas || 0) * one; },
  },
  {
    id: 'alloydb', icon: 'database', label: L('AlloyDB for PostgreSQL', 'AlloyDB para PostgreSQL'),
    fields: [sel('vcpu', 'vCPU (primary)', 'vCPU (principal)', ['2', '4', '8', '16', '32', '64']), bool('ha', 'High availability', 'Alta disponibilidad', true),
      num('read_nodes', 'Read pool nodes', 'Nodos de lectura', 0, { min: 0 }), num('storage_gb', 'Storage (GB)', 'Almacenamiento (GB)', 100, { min: 1 }), num('backup_gb', 'Backups (GB)', 'Copias (GB)', 100, { min: 0 }),
      bool('secondary', 'Secondary cluster for DR', 'Clúster secundario para DR')],
    price: (d) => { const v = Number(d.vcpu) || 2; const node = v * 48.2 + v * 8 * 8.18; const prim = node * (d.ha ? 2 : 1) + (d.read_nodes || 0) * node + (d.storage_gb || 0) * 0.3 + (d.backup_gb || 0) * 0.1; return prim + (d.secondary ? node + (d.storage_gb || 0) * 0.3 : 0); },
  },
  {
    id: 'memorystore', icon: 'bolt', label: L('Memorystore (Redis / Valkey)'),
    fields: [sel('kind', 'Offering', 'Oferta', ['Redis Basic', 'Redis Standard HA', 'Redis Cluster / Valkey']), num('gb', 'Capacity (GB)', 'Capacidad (GB)', 5, { min: 1, showIf: ['kind', 'Redis Basic', 'Redis Standard HA'] }),
      num('shards', 'Shards', 'Fragmentos', 3, { min: 1, showIf: ['kind', 'Redis Cluster / Valkey'] }), num('replicas', 'Replicas per shard', 'Réplicas por fragmento', 1, { min: 0, showIf: ['kind', 'Redis Cluster / Valkey'] }),
      sel('node', 'Node type', 'Tipo de nodo', ['standard-small', 'shared-core-nano', 'highmem-medium', 'highmem-xlarge'], { showIf: ['kind', 'Redis Cluster / Valkey'] })],
    price: (d) => (d.kind === 'Redis Cluster / Valkey' ? (d.shards || 1) * (1 + (d.replicas || 0)) * ({ 'shared-core-nano': 46, 'standard-small': 135, 'highmem-medium': 229, 'highmem-xlarge': 916 }[d.node] || 135) : (d.gb || 1) * (d.kind === 'Redis Standard HA' ? 70 : 35)),
  },
  {
    id: 'bigquery', icon: 'query_stats', label: L('BigQuery'),
    fields: [sel('model', 'Compute pricing', 'Precio de cómputo', ['On-demand', 'Editions Standard', 'Editions Enterprise', 'Editions Enterprise Plus']),
      num('tb_scanned', 'TB scanned per month', 'TB analizados al mes', 10, { min: 0, showIf: ['model', 'On-demand'] }), num('slots', 'Baseline slots', 'Slots de base', 100, { min: 0 }),
      num('active_gb', 'Active storage (GB)', 'Almacenamiento activo (GB)', 1000, { min: 0 }), num('longterm_gb', 'Long-term storage (GB)', 'Almacenamiento a largo plazo (GB)', 0, { min: 0 }),
      num('streaming_gb', 'Storage Write API (GB)', 'Storage Write API (GB)', 0, { min: 0 })],
    price: (d) => { const comp = d.model === 'On-demand' ? Math.max(0, (d.tb_scanned || 0) - 1) * 6.25 : (d.slots || 0) * ({ 'Editions Standard': 0.04, 'Editions Enterprise': 0.06, 'Editions Enterprise Plus': 0.1 }[d.model] || 0.04) * 730; return comp + (d.active_gb || 0) * 0.02 + (d.longterm_gb || 0) * 0.01 + (d.streaming_gb || 0) * 0.025; },
  },
  {
    id: 'messaging', icon: 'forum', label: L('Pub/Sub & Managed Kafka', 'Pub/Sub y Kafka administrado'),
    fields: [num('pubsub_tib', 'Pub/Sub throughput (TiB/month)', 'Rendimiento de Pub/Sub (TiB/mes)', 1, { min: 0 }),
      num('kafka_vcpu', 'Managed Kafka vCPU', 'vCPU de Kafka administrado', 0, { min: 0 }), num('kafka_mem', 'Managed Kafka memory (GiB)', 'Memoria de Kafka (GiB)', 0, { min: 0 }),
      num('kafka_storage_gb', 'Kafka storage (GB)', 'Almacenamiento de Kafka (GB)', 0, { min: 0 })],
    price: (d) => Math.max(0, (d.pubsub_tib || 0) - 0.01) * 40 + (d.kafka_vcpu || 0) * 65.7 + (d.kafka_mem || 0) * 8.9 + (d.kafka_storage_gb || 0) * 0.1,
  },
  {
    id: 'network', icon: 'lan', label: L('Networking (egress, LB, NAT, VPN, Interconnect, CDN)', 'Redes (salida, LB, NAT, VPN, Interconnect, CDN)'),
    fields: [num('egress_internet_gb', 'Internet egress (GB)', 'Salida a internet (GB)', 1000, { min: 0 }), num('egress_region_gb', 'Inter-region egress (GB)', 'Tráfico entre regiones (GB)', 500, { min: 0 }),
      num('lb_rules', 'Load balancer forwarding rules', 'Reglas de reenvío de balanceadores', 1, { min: 0 }), num('lb_gb', 'LB data processed (GB)', 'Datos procesados por LB (GB)', 1000, { min: 0 }),
      num('nat_gateways', 'Cloud NAT gateways', 'Puertas de enlace Cloud NAT', 1, { min: 0 }), num('nat_gb', 'NAT data processed (GB)', 'Datos procesados por NAT (GB)', 500, { min: 0 }),
      num('vpn_tunnels', 'HA VPN tunnels', 'Túneles de HA VPN', 2, { min: 0 }),
      sel('interconnect', 'Interconnect', 'Interconnect', ['None', 'Partner 1 Gbps x2 (99.9%)', 'Partner 10 Gbps x2 (99.9%)', 'Dedicated 10G x2 (99.9%)', 'Dedicated 10G x4 (99.99%)', 'Dedicated 100G x2 (99.9%)']),
      num('interconnect_gb', 'Egress via Interconnect (GB)', 'Salida por Interconnect (GB)', 0, { min: 0 }),
      num('cdn_gb', 'Cloud CDN cache egress (GB)', 'Salida de caché de Cloud CDN (GB)', 0, { min: 0 }), num('armor_policies', 'Cloud Armor policies', 'Políticas de Cloud Armor', 0, { min: 0 })],
    price: (d) => { const ic = { 'Partner 1 Gbps x2 (99.9%)': 2 * 160, 'Partner 10 Gbps x2 (99.9%)': 2 * 1000, 'Dedicated 10G x2 (99.9%)': 2 * 1700 + 2 * 73, 'Dedicated 10G x4 (99.99%)': 4 * 1700 + 4 * 73, 'Dedicated 100G x2 (99.9%)': 2 * 13000 + 2 * 73 }[d.interconnect] || 0;
      return (d.egress_internet_gb || 0) * 0.12 + (d.egress_region_gb || 0) * 0.02 + (d.lb_rules || 0) * 18.26 + (d.lb_gb || 0) * 0.008 + (d.nat_gateways || 0) * 32.85 + (d.nat_gb || 0) * 0.045 + (d.vpn_tunnels || 0) * 36.5 + ic + (d.interconnect_gb || 0) * 0.02 + (d.cdn_gb || 0) * 0.08 + (d.armor_policies || 0) * (5 + 5); },
  },
  {
    id: 'ai', icon: 'psychology', label: L('Vertex AI & Gemini', 'Vertex AI y Gemini'),
    fields: [sel('model', 'Model', 'Modelo', ['gemini-2.5-flash', 'gemini-2.5-pro', 'gemini-2.5-flash-lite', 'text-embedding-005']),
      num('input_mtok', 'Input tokens per month (millions)', 'Tokens de entrada al mes (millones)', 100, { min: 0 }), num('output_mtok', 'Output tokens per month (millions)', 'Tokens de salida al mes (millones)', 20, { min: 0 }),
      num('vector_nodes', 'Vector Search nodes (e2-standard-16)', 'Nodos de Vector Search (e2-standard-16)', 0, { min: 0 }),
      num('endpoint_nodes', 'Online prediction nodes (n1-standard-4)', 'Nodos de predicción en línea (n1-standard-4)', 0, { min: 0 })],
    price: (d) => { const p = { 'gemini-2.5-pro': [1.25, 10], 'gemini-2.5-flash': [0.3, 2.5], 'gemini-2.5-flash-lite': [0.1, 0.4], 'text-embedding-005': [0.025, 0] }[d.model] || [0.3, 2.5]; return (d.input_mtok || 0) * p[0] + (d.output_mtok || 0) * p[1] + (d.vector_nodes || 0) * 547 + (d.endpoint_nodes || 0) * 140; },
  },
  {
    id: 'operations', icon: 'monitoring', label: L('Observability (Logging, Monitoring, Trace)', 'Observabilidad (Logging, Monitoring, Trace)'),
    fields: [num('logs_gib', 'Logs ingested (GiB)', 'Registros ingeridos (GiB)', 100, { min: 0 }), num('metrics_mib', 'Chargeable metrics (MiB)', 'Métricas facturables (MiB)', 0, { min: 0 }),
      num('prom_samples_m', 'Managed Prometheus samples (millions)', 'Muestras de Prometheus administrado (millones)', 0, { min: 0 }), num('spans_m', 'Trace spans (millions)', 'Spans de trazas (millones)', 0, { min: 0 })],
    price: (d) => Math.max(0, (d.logs_gib || 0) - 50) * 0.5 + Math.max(0, (d.metrics_mib || 0) - 150) * 0.258 + (d.prom_samples_m || 0) * 0.06 + Math.max(0, (d.spans_m || 0) - 2.5) * 0.2,
  },
  {
    id: 'backup', icon: 'backup', label: L('Backup & DR', 'Copias y DR'),
    fields: [num('snapshot_gb', 'Disk snapshots (GB)', 'Instantáneas de disco (GB)', 500, { min: 0 }), sel('snapshot_type', 'Snapshot type', 'Tipo de instantánea', ['STANDARD', 'ARCHIVE']),
      num('vault_gb', 'Backup vault data (GB)', 'Datos en bóveda de copias (GB)', 0, { min: 0 }),
      num('gke_pods', 'Pods protected by Backup for GKE', 'Pods protegidos por Backup for GKE', 0, { min: 0 }), num('gke_backup_gb', 'Backup for GKE storage (GB)', 'Almacenamiento de Backup for GKE (GB)', 0, { min: 0 })],
    price: (d) => (d.snapshot_gb || 0) * (d.snapshot_type === 'ARCHIVE' ? 0.019 : 0.05) + (d.vault_gb || 0) * 0.1 + (d.gke_pods || 0) * 1 + (d.gke_backup_gb || 0) * 0.028,
  },
];
export const SUPPORT_PLANS = [
  { id: 'basic', label: L('Basic (free)', 'Básico (gratis)'), price: () => 0 },
  { id: 'standard', label: L('Standard: $29 or 3% of spend', 'Standard: 29 $ o 3 % del gasto'), price: (s) => Math.max(29, s * 0.03) },
  { id: 'enhanced', label: L('Enhanced: $500 or 3% of spend', 'Enhanced: 500 $ o 3 % del gasto'), price: (s) => Math.max(500, s * 0.03) },
  { id: 'premium', label: L('Premium: $15,000 or 10% of spend', 'Premium: 15 000 $ o 10 % del gasto'), price: (s) => Math.max(15000, s * 0.1) },
];
