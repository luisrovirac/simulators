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
];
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
          LABELS(),
        ],
        status: { initial: 'READY', via: 'CREATING' },
        estimate: (d) => (d.size_gb || 0) * (DISK_PRICE[d.disk_type] || 0.1),
      },
      {
        id: 'snapshots', label: L('Snapshots', 'Instantáneas'), singular: L('snapshot', 'instantánea'), cli: 'compute snapshots',
        fields: [
          ref('source_disk', 'Source disk', 'Disco de origen', 'compute.disks', { req: true, col: true, imm: true, onDelete: 'null' }),
          sel('location', 'Location', 'Ubicación', [...MULTI_REGIONS.map(m => m.toLowerCase()), ...REGIONS], { col: true, flag: 'storage-location' }),
          sel('snapshot_type', 'Type', 'Tipo', ['STANDARD', 'ARCHIVE']), DESC(), LABELS(),
        ],
        status: { initial: 'READY', via: 'CREATING' },
        estimate: () => 2.6,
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
          sel('version', 'Control plane version', 'Versión del plano de control', ['1.33.2-gke.100', '1.32.6-gke.200', '1.31.9-gke.300', '1.30.12-gke.400', '1.30.5-gke.1014001', '1.29.6-gke.1038000'], { col: true, flag: 'cluster-version' }),
          num('num_nodes', 'Number of nodes', 'Cantidad de nodos', 3, { min: 0, max: 1000, showIf: ['mode', 'Standard'], col: true }),
          machine('machine_type', { showIf: ['mode', 'Standard'], col: false }),
          network(),
          bool('private_cluster', 'Private cluster', 'Clúster privado'),
          bool('workload_identity', 'Workload Identity', 'Workload Identity', true),
          LABELS(),
        ],
        outputs: [out('endpoint', 'Endpoint', 'Extremo', { col: true })],
        auto: () => ({ endpoint: R.ipExt() }),
        status: { initial: 'RUNNING', via: 'PROVISIONING', delay: 6000 },
        estimate: (d) => 73 + (d.mode === 'Standard' ? (d.num_nodes || 0) * (MACHINE_PRICES[d.machine_type] || 24) : 90),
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
          LABELS(),
        ],
        outputs: [out('gsutil_uri', 'gsutil URI', 'URI de gsutil')],
        auto: (d) => ({ gsutil_uri: `gs://${d.__name}` }),
        estimate: () => 0.5,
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
          pass('root_password', 'Password (root / postgres)', 'Contraseña (root / postgres)', { req: true }),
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
          bool('pitr', 'Point-in-time recovery', 'Recuperación de un momento determinado', true, { sec: 'data' }),
          bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', true, { sec: 'data' }),
          LABELS(),
        ],
        outputs: [out('ip_address', 'Public IP address', 'Dirección IP pública', { col: true }), out('connection_name', 'Connection name', 'Nombre de conexión')],
        auto: (d, c) => ({ ip_address: d.public_ip ? R.ipExt() : R.ipInt(), connection_name: `${c.project}:${d.region}:${d.__name}` }),
        status: { initial: 'RUNNABLE', via: 'PENDING_CREATE', delay: 6000 },
        actions: [A.stop('STOPPED', 'STOPPING', ['RUNNABLE']), A.start('RUNNABLE', 'STARTING', ['STOPPED']), A.restart('RUNNABLE'),
          { id: 'failover', label: L('Failover', 'Conmutación por error'), icon: 'swap_horiz', from: ['RUNNABLE'], via: 'MAINTENANCE', to: 'RUNNABLE' }],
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
        estimate: (d) => (d.size_gb || 1) * (d.tier === 'STANDARD_HA' ? 70 : 35),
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
          sel('table_type', 'Table type', 'Tipo de tabla', ['Native table', 'External table', 'View', 'Materialized view'], { col: true }),
          sel('source', 'Create table from', 'Crear tabla desde', ['Empty table', 'Google Cloud Storage', 'Upload', 'Drive']),
          code('schema', 'Schema (name:TYPE, ...)', 'Esquema (nombre:TIPO, ...)', { def: 'id:INTEGER,name:STRING,created_at:TIMESTAMP', showIf: ['table_type', 'Native table', 'External table'] }),
          code('view_query', 'View query (SQL)', 'Consulta de la vista (SQL)', { showIf: ['table_type', 'View', 'Materialized view'] }),
          sel('partitioning', 'Partitioning', 'Partición', ['No partitioning', 'By ingestion time', 'By DAY on field', 'By integer range']),
          txt('clustering', 'Clustering order', 'Orden de agrupamiento en clústeres'),
          num('rows', 'Rows (simulated)', 'Filas (simuladas)', 0, { min: 0, col: true }),
          DESC(),
        ],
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
          txt('artifact_uri', 'Model artifact location', 'Ubicación del artefacto del modelo', { def: 'gs://my-bucket/model/' }),
          DESC(),
        ],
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
          sel('next_hop', 'Next hop', 'Próximo salto', ['Default internet gateway', 'Specify an instance', 'Specify IP address', 'Specify VPN tunnel', 'Internal TCP/UDP load balancer'], { col: true }),
          txt('next_hop_value', 'Next hop value', 'Valor del próximo salto'),
          DESC(),
        ],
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
          ref('private_network', 'Network (private zones)', 'Red (zonas privadas)', 'vpc.networks', { showIf: ['visibility', 'private'], allowNone: true, onDelete: 'null', flag: 'networks' }),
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
          sel('vpn_type', 'VPN option', 'Opción de VPN', ['High-availability (HA) VPN', 'Classic VPN'], { col: true }),
          ref('network', 'Network', 'Red', 'vpc.networks', { req: true, col: true, onDelete: 'cascade', def: 'default' }),
          region(),
          txt('peer_ip', 'Peer VPN gateway IP', 'IP de la puerta de enlace par', { req: true, def: '203.0.113.1', col: true }),
          sel('ike_version', 'IKE version', 'Versión de IKE', ['IKEv2', 'IKEv1']),
          pass('shared_secret', 'IKE pre-shared key', 'Clave precompartida de IKE', { req: true }),
          list('remote_ranges', 'Remote network IP ranges', 'Rangos IP de la red remota', { def: ['192.168.0.0/16'] }),
        ],
        status: { initial: 'ESTABLISHED', via: 'FIRST_HANDSHAKE' },
        estimate: () => 36.5,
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
          txt('condition', 'IAM condition (CEL, optional)', 'Condición de IAM (CEL, opcional)'),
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
          sel('provider', 'Provider', 'Proveedor', ['OpenID Connect (OIDC)', 'AWS', 'SAML', 'GitHub Actions (OIDC)'], { col: true }),
          txt('issuer_uri', 'Issuer (URL)', 'Emisor (URL)', { def: 'https://token.actions.githubusercontent.com' }),
          txt('attribute_mapping', 'Attribute mapping', 'Asignación de atributos', { def: 'google.subject=assertion.sub' }),
        ],
        status: { initial: 'ACTIVE' },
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
          sel('protection_level', 'Protection level', 'Nivel de protección', ['SOFTWARE', 'HSM', 'EXTERNAL'], { col: true }),
          sel('purpose', 'Purpose', 'Propósito', ['ENCRYPT_DECRYPT', 'ASYMMETRIC_SIGN', 'ASYMMETRIC_DECRYPT', 'MAC'], { col: true, imm: true }),
          sel('algorithm', 'Algorithm', 'Algoritmo', ['GOOGLE_SYMMETRIC_ENCRYPTION', 'RSA_SIGN_PKCS1_2048_SHA256', 'EC_SIGN_P256_SHA256', 'RSA_DECRYPT_OAEP_2048_SHA256', 'HMAC_SHA256'], { flag: 'default-algorithm' }),
          sel('rotation_period', 'Key rotation period', 'Período de rotación', ['90 days', '30 days', '365 days', 'Never (manual rotation)'], { col: true }),
        ],
        status: { initial: 'ENABLED' },
        actions: [A.disable(), A.enable(), { id: 'rotate', label: L('Rotate key', 'Rotar clave'), icon: 'autorenew', inc: 'version' }],
        estimate: (d) => d.protection_level === 'HSM' ? 2.5 : 0.06,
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
          sel('category', 'Category', 'Categoría', ['PUBLIC_BUCKET_ACL', 'OPEN_FIREWALL', 'PUBLIC_IP_ADDRESS', 'MFA_NOT_ENFORCED', 'SQL_NO_ROOT_PASSWORD', 'SERVICE_ACCOUNT_KEY_NOT_ROTATED', 'MALWARE'], { col: true }),
          sel('severity', 'Severity', 'Gravedad', ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'], { col: true }),
          txt('resource', 'Resource name', 'Nombre del recurso', { col: true }),
          sel('finding_class', 'Finding class', 'Clase', ['MISCONFIGURATION', 'VULNERABILITY', 'THREAT', 'OBSERVATION']),
        ],
        status: { initial: 'ACTIVE' },
        actions: [{ id: 'mute', label: L('Mute', 'Silenciar'), icon: 'notifications_off', from: ['ACTIVE'], to: 'MUTED' }, { id: 'inactivate', label: L('Set inactive', 'Marcar como inactivo'), icon: 'done', from: ['ACTIVE', 'MUTED'], to: 'INACTIVE' }],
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
        outputs: [out('digest', 'Digest', 'Resumen', { col: true })],
        auto: () => ({ digest: `sha256:${R.hex(12)}` }),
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
          sel('metric', 'Metric', 'Métrica', ['VM Instance - CPU utilization', 'VM Instance - Memory utilization', 'VM Instance - Disk read bytes', 'Cloud Run - Request count', 'Cloud Run - Request latencies', 'Cloud SQL - CPU utilization', 'Uptime check - Check passed', 'Pub/Sub - Unacked messages'], { col: true }),
          sel('condition', 'Condition type', 'Tipo de condición', ['Threshold - above', 'Threshold - below', 'Metric absence'], { col: true }),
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
    extraNav: [{ route: '#/billing', label: L('Overview & reports', 'Descripción general e informes'), icon: 'bar_chart' }],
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
export { regionCode };
