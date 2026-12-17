// =====================================================================
//  Registro de servicios del simulador de AWS (compartido por servidor y cliente)
//  Servicio → tipos de recurso → campos, salidas, estados, acciones y coste.
//  Clave de tipo: "<servicio>.<tipo>"  (ej. "ec2.instances", "eks.clusters")
//  Los servicios con global: true (IAM, Route 53, S3, CloudFront…) no dependen de la región.
// =====================================================================

export const L = (en, es) => ({ en, es: es ?? en });

// ---------- Regiones ----------
export const REGIONS = [
  ['us-east-1', 'US East (N. Virginia)', 'EE. UU. Este (Norte de Virginia)'],
  ['us-east-2', 'US East (Ohio)', 'EE. UU. Este (Ohio)'],
  ['us-west-1', 'US West (N. California)', 'EE. UU. Oeste (Norte de California)'],
  ['us-west-2', 'US West (Oregon)', 'EE. UU. Oeste (Oregón)'],
  ['ca-central-1', 'Canada (Central)', 'Canadá (Central)'],
  ['sa-east-1', 'South America (São Paulo)', 'América del Sur (São Paulo)'],
  ['eu-west-1', 'Europe (Ireland)', 'Europa (Irlanda)'],
  ['eu-west-2', 'Europe (London)', 'Europa (Londres)'],
  ['eu-west-3', 'Europe (Paris)', 'Europa (París)'],
  ['eu-central-1', 'Europe (Frankfurt)', 'Europa (Fráncfort)'],
  ['eu-central-2', 'Europe (Zurich)', 'Europa (Zúrich)'],
  ['eu-south-1', 'Europe (Milan)', 'Europa (Milán)'],
  ['eu-south-2', 'Europe (Spain)', 'Europa (España)'],
  ['eu-north-1', 'Europe (Stockholm)', 'Europa (Estocolmo)'],
  ['ap-south-1', 'Asia Pacific (Mumbai)', 'Asia Pacífico (Mumbai)'],
  ['ap-southeast-1', 'Asia Pacific (Singapore)', 'Asia Pacífico (Singapur)'],
  ['ap-southeast-2', 'Asia Pacific (Sydney)', 'Asia Pacífico (Sídney)'],
  ['ap-northeast-1', 'Asia Pacific (Tokyo)', 'Asia Pacífico (Tokio)'],
  ['ap-northeast-2', 'Asia Pacific (Seoul)', 'Asia Pacífico (Seúl)'],
  ['me-central-1', 'Middle East (UAE)', 'Oriente Medio (EAU)'],
].map(([code, en, es]) => ({ code, label: L(en, es) }));
export const REGION_CODES = REGIONS.map((r) => r.code);
export const regionLabel = (code) => REGIONS.find((r) => r.code === code)?.label || L(code);
export const azsOf = (region) => ['a', 'b', 'c'].map((z) => `${region}${z}`);
export const ALL_AZS = REGION_CODES.flatMap(azsOf);
// Factor de precio por región (us-east-1 = 1)
export function regionFactor(region) {
  if (!region || region === 'global' || region.startsWith('us-')) return 1;
  if (region === 'eu-west-1' || region === 'eu-north-1') return 1.06;
  if (region === 'sa-east-1') return 1.55;
  if (region.startsWith('eu-')) return 1.12;
  if (region.startsWith('ap-') || region.startsWith('me-')) return 1.18;
  return 1.1;
}

// ---------- Catálogos ----------
export const INSTANCE_PRICES = { // USD/mes bajo demanda en us-east-1 (730 h)
  't3.micro': 7.59, 't3.small': 15.18, 't3.medium': 30.37, 't3.large': 60.74, 't3.xlarge': 121.47,
  't4g.small': 12.26, 't4g.medium': 24.53, 'm5.large': 70.08, 'm5.xlarge': 140.16, 'm6i.large': 70.08,
  'm6i.xlarge': 140.16, 'm6i.2xlarge': 280.32, 'm7g.large': 59.57, 'm7g.xlarge': 119.14, 'c6i.large': 62.05,
  'c7g.xlarge': 104.98, 'r6i.large': 91.98, 'r6i.xlarge': 183.96, 'r6i.2xlarge': 367.92, 'g5.xlarge': 734.38,
};
export const INSTANCE_TYPES = Object.keys(INSTANCE_PRICES);
export const AMIS = [
  'al2023-ami-2023.6 (Amazon Linux 2023)', 'ubuntu-24.04-amd64-server', 'ubuntu-22.04-amd64-server', 'RHEL-9.5.0_HVM',
  'debian-12-amd64', 'suse-sles-15-sp6', 'Windows_Server-2022-English-Full-Base', 'amazon-eks-node-al2023-x86_64-standard', 'bottlerocket-aws-k8s-x86_64',
];
const EBS_PRICE = { gp3: 0.08, gp2: 0.1, io2: 0.125, st1: 0.045, sc1: 0.015 };
export const EBS_TYPES = Object.keys(EBS_PRICE);
export const DB_CLASSES = { 'db.t3.micro': 12.41, 'db.t3.small': 24.82, 'db.t3.medium': 49.64, 'db.t4g.medium': 47.45, 'db.m6g.large': 113.15, 'db.m6i.large': 124.1, 'db.r6g.large': 175.2, 'db.r6i.xlarge': 365.0 };
export const DB_ENGINES = ['postgres 17.2', 'postgres 16.6', 'postgres 15.10', 'mysql 8.4.4', 'mysql 8.0.41', 'mariadb 11.4.5', 'oracle-se2 19', 'sqlserver-ex 16.00'];
export const CACHE_NODES = { 'cache.t4g.micro': 11.68, 'cache.t4g.small': 23.36, 'cache.m7g.large': 113.15, 'cache.r7g.large': 158.41 };
// Versiones de Kubernetes en EKS: estándar (14 meses) y soporte extendido (más caro: 0,60 USD/h el plano de control)
export const EKS_VERSIONS = ['1.35', '1.34', '1.33', '1.32', '1.31', '1.30'];
export const EKS_EXTENDED = ['1.32', '1.31', '1.30'];
export const EKS_ADDONS = {
  'vpc-cni': 'v1.20.4-eksbuild.1', coredns: 'v1.12.4-eksbuild.1', 'kube-proxy': 'v{k8s}.0-eksbuild.2', 'aws-ebs-csi-driver': 'v1.48.0-eksbuild.1',
  'aws-efs-csi-driver': 'v2.1.10-eksbuild.1', 'eks-pod-identity-agent': 'v1.3.8-eksbuild.2', 'aws-load-balancer-controller': 'v2.13.4-eksbuild.1',
  'amazon-cloudwatch-observability': 'v4.3.0-eksbuild.1', 'adot': 'v0.117.0-eksbuild.1', 'snapshot-controller': 'v8.2.0-eksbuild.1', 'metrics-server': 'v0.8.0-eksbuild.1',
};
export const EKS_ACCESS_POLICIES = ['AmazonEKSClusterAdminPolicy', 'AmazonEKSAdminPolicy', 'AmazonEKSEditPolicy', 'AmazonEKSViewPolicy', 'AmazonEKSAdminViewPolicy'];
export const AWS_MANAGED_POLICIES = [
  'AdministratorAccess', 'PowerUserAccess', 'ReadOnlyAccess', 'ViewOnlyAccess', 'IAMFullAccess', 'AmazonEKSClusterPolicy', 'AmazonEKSWorkerNodePolicy',
  'AmazonEKS_CNI_Policy', 'AmazonEC2ContainerRegistryReadOnly', 'AmazonEBSCSIDriverPolicy', 'AmazonSSMManagedInstanceCore', 'CloudWatchAgentServerPolicy',
  'AmazonS3FullAccess', 'AmazonS3ReadOnlyAccess', 'AmazonRDSFullAccess', 'AmazonDynamoDBFullAccess', 'AWSLambdaBasicExecutionRole', 'AWSLambdaVPCAccessExecutionRole',
  'AmazonSQSFullAccess', 'AmazonSNSFullAccess', 'SecretsManagerReadWrite', 'AWSStepFunctionsFullAccess', 'AWSCloudFormationFullAccess', 'AWSBillingReadOnlyAccess',
  'AmazonPrometheusRemoteWriteAccess', 'AWSXRayDaemonWriteAccess', 'AWSCodeBuildDeveloperAccess', 'AmazonAPIGatewayAdministrator',
];
const LAMBDA_RUNTIMES = ['nodejs22.x', 'nodejs20.x', 'python3.13', 'python3.12', 'java21', 'dotnet8', 'provided.al2023', 'ruby3.3'];
const SERVICE_PRINCIPALS = ['ec2.amazonaws.com', 'eks.amazonaws.com', 'lambda.amazonaws.com', 'states.amazonaws.com', 'ecs-tasks.amazonaws.com', 'codebuild.amazonaws.com', 'codepipeline.amazonaws.com', 'pods.eks.amazonaws.com', 'apigateway.amazonaws.com', 'events.amazonaws.com', 'backup.amazonaws.com', 'grafana.amazonaws.com'];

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
const TAGS = () => fld('tags', 'Tags', 'Etiquetas', 'kv', { def: {}, sec: 'tags', help: L('key=value pairs separated by commas', 'Pares clave=valor separados por comas') });
const DESC = () => area('description', 'Description', 'Descripción');
const az = (o) => sel('availability_zone', 'Availability Zone', 'Zona de disponibilidad', ALL_AZS, { regional: true, col: true, imm: true, ...o });
const vpcRef = (o) => ref('vpc', 'VPC', 'VPC', 'vpc.vpcs', { req: true, imm: true, col: true, ...o });
const subnetRef = (o) => ref('subnet', 'Subnet', 'Subred', 'vpc.subnets', { req: true, imm: true, col: true, ...o });
const roleRef = (id = 'role', o) => ref(id, 'IAM role', 'Rol de IAM', 'iam.roles', { req: true, ...o });
const out = (id, en, es, o) => ({ id, label: L(en, es), ...o });
const jsonPolicy = (stmts) => JSON.stringify({ Version: '2012-10-17', Statement: stmts }, null, 2);
export const CIDR_RE = '^(25[0-5]|2[0-4]\\d|1?\\d?\\d)(\\.(25[0-5]|2[0-4]\\d|1?\\d?\\d)){3}/(\\d|[12]\\d|3[0-2])$';

// ---------- Ayudantes para valores generados ----------
const R = {
  int: (a, b) => a + Math.floor(Math.random() * (b - a + 1)),
  hex: (n) => Array.from({ length: n }, () => '0123456789abcdef'[Math.floor(Math.random() * 16)]).join(''),
  up: (n) => Array.from({ length: n }, () => 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'[Math.floor(Math.random() * 36)]).join(''),
  low: (n) => Array.from({ length: n }, () => 'abcdefghijklmnopqrstuvwxyz0123456789'[Math.floor(Math.random() * 36)]).join(''),
  uuid: () => `${R.hex(8)}-${R.hex(4)}-4${R.hex(3)}-${'89ab'[R.int(0, 3)]}${R.hex(3)}-${R.hex(12)}`,
  awsId: (prefix) => `${prefix}-0${R.hex(16)}`,
  ipPriv: (cidr) => { const b = String(cidr || '10.0.0.0/16').split('/')[0].split('.'); return `${b[0]}.${b[1]}.${R.int(0, 15) + Number(b[2] || 0)}.${R.int(4, 250)}`; },
  ipPub: () => `${[3, 13, 18, 34, 52, 54][R.int(0, 5)]}.${R.int(1, 254)}.${R.int(1, 254)}.${R.int(1, 254)}`,
};
export const helpers = R;

// ---------- Acciones reutilizables ----------
const A = {
  start: (from = ['stopped'], via = 'pending', to = 'running') => ({ id: 'start', label: L('Start', 'Iniciar'), icon: 'play_arrow', from, via, to }),
  stop: (from = ['running'], via = 'stopping', to = 'stopped') => ({ id: 'stop', label: L('Stop', 'Detener'), icon: 'stop', from, via, to }),
  reboot: (from = ['running'], via = 'rebooting', to = 'running') => ({ id: 'reboot', label: L('Reboot', 'Reiniciar'), icon: 'restart_alt', from, via, to }),
  enable: (from = ['Disabled'], to = 'Enabled') => ({ id: 'enable', label: L('Enable', 'Habilitar'), icon: 'check_circle', from, to }),
  disable: (from = ['Enabled'], to = 'Disabled') => ({ id: 'disable', label: L('Disable', 'Deshabilitar'), icon: 'block', from, to }),
};

// =====================================================================
//  CATEGORÍAS (como el menú "Servicios" de la consola)
// =====================================================================
export const CATEGORIES = [
  { id: 'compute', label: L('Compute', 'Informática') },
  { id: 'containers', label: L('Containers', 'Contenedores') },
  { id: 'storage', label: L('Storage', 'Almacenamiento') },
  { id: 'database', label: L('Database', 'Base de datos') },
  { id: 'networking', label: L('Networking & Content Delivery', 'Redes y entrega de contenido') },
  { id: 'security', label: L('Security, Identity, & Compliance', 'Seguridad, identidad y conformidad') },
  { id: 'integration', label: L('Application Integration', 'Integración de aplicaciones') },
  { id: 'analytics', label: L('Analytics', 'Análisis') },
  { id: 'management', label: L('Management & Governance', 'Administración y gobierno') },
  { id: 'devtools', label: L('Developer Tools', 'Herramientas para desarrolladores') },
  { id: 'cost', label: L('Cloud Financial Management', 'Administración financiera en la nube') },
];

const hourly = (h) => h * 730;

// =====================================================================
//  SERVICIOS
// =====================================================================
export const SERVICES = [
  // ------------------------------------------------------------ EC2
  {
    id: 'ec2', cat: 'compute', icon: 'computer', cli: 'ec2', label: L('EC2'), desc: L('Virtual servers in the cloud', 'Servidores virtuales en la nube'),
    extraNav: [
      { label: L('Security Groups', 'Grupos de seguridad'), route: '#/s/vpc/securitygroups', icon: 'shield' },
      { label: L('Elastic IPs', 'Direcciones IP elásticas'), route: '#/s/vpc/eips', icon: 'pin_drop' },
      { label: L('Load Balancers', 'Balanceadores de carga'), route: '#/s/elb/loadbalancers', icon: 'balance' },
      { label: L('Auto Scaling Groups', 'Grupos de Auto Scaling'), route: '#/s/autoscaling/groups', icon: 'workspaces' },
    ],
    types: [
      {
        id: 'instances', label: L('Instances', 'Instancias'), singular: L('instance', 'instancia'), idPrefix: 'i', nameLabel: L('Name', 'Nombre'), freeName: true,
        cliList: 'describe-instances', createLabel: L('Launch instances', 'Lanzar instancias'),
        fields: [
          sel('ami', 'Application and OS Image (AMI)', 'Imagen de aplicación y sistema operativo (AMI)', AMIS, { sec: 'ami', flag: 'image-id' }),
          sel('instance_type', 'Instance type', 'Tipo de instancia', INSTANCE_TYPES, { def: 't3.micro', col: true }),
          ref('key_pair', 'Key pair (login)', 'Par de claves (inicio de sesión)', 'ec2.keypairs', { allowNone: true, onDelete: 'null', flag: 'key-name' }),
          vpcRef({ sec: 'net', def: 'default', col: false }),
          subnetRef({ sec: 'net', col: false, req: false, allowNone: true }),
          bool('public_ip', 'Auto-assign public IP', 'Asignar automáticamente la IP pública', true, { sec: 'net' }),
          list('security_groups', 'Security groups', 'Grupos de seguridad', { refList: 'vpc.securitygroups',  sec: 'net', def: ['default'], help: L('Names of security groups in the same VPC', 'Nombres de grupos de seguridad de la misma VPC') }),
          num('volume_size', 'Root volume (GiB)', 'Volumen raíz (GiB)', 8, { min: 8, max: 16384, sec: 'storage' }),
          sel('volume_type', 'Volume type', 'Tipo de volumen', EBS_TYPES, { sec: 'storage' }),
          ref('iam_profile', 'IAM instance profile', 'Perfil de instancia de IAM', 'iam.roles', { allowNone: true, onDelete: 'null', sec: 'adv' }),
          sel('purchasing', 'Purchasing option', 'Opción de compra', ['On-Demand', 'Spot'], { sec: 'adv' }),
          bool('termination_protection', 'Termination protection', 'Protección de terminación', false, { sec: 'adv' }),
          sel('imdsv2', 'Metadata version (IMDS)', 'Versión de metadatos (IMDS)', ['V2 only (token required)', 'V1 and V2 (token optional)'], { sec: 'adv' }),
          code('user_data', 'User data', 'Datos de usuario', { sec: 'adv', def: '#!/bin/bash\ndnf -y update\n' }),
          TAGS(),
        ],
        outputs: [out('id', 'Instance ID', 'ID de instancia', { col: true, mono: true }), out('availability_zone', 'Availability Zone', 'Zona de disponibilidad', { col: true }), out('private_ip', 'Private IPv4', 'IPv4 privada'), out('public_ip_address', 'Public IPv4', 'IPv4 pública', { col: true })],
        auto: (d, c) => ({ availability_zone: `${c.region}${'abc'[R.int(0, 2)]}`, private_ip: R.ipPriv(c.vpcCidr), public_ip_address: d.public_ip ? R.ipPub() : '' }),
        status: { initial: 'running', via: 'pending', delay: 4000 },
        actions: [A.start(), A.stop(), A.reboot(), { id: 'terminate', label: L('Terminate instance', 'Terminar instancia'), icon: 'delete_forever', from: ['running', 'stopped'], via: 'shutting-down', to: 'terminated', danger: true }],
        protect: 'termination_protection',
        stoppedFactor: 0.06, stoppedStates: ['stopped', 'terminated'],
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:instance/${c.id}`,
        estimate: (d, c) => ((INSTANCE_PRICES[d.instance_type] || 30) * (d.purchasing === 'Spot' ? 0.32 : 1) + (d.volume_size || 8) * (EBS_PRICE[d.volume_type] || 0.08)) * regionFactor(c?.region),
      },
      {
        id: 'templates', label: L('Launch Templates', 'Plantillas de lanzamiento'), singular: L('launch template', 'plantilla de lanzamiento'), idPrefix: 'lt', cliList: 'describe-launch-templates',
        namePattern: '^[a-zA-Z0-9()./_-]{3,128}$',
        fields: [sel('ami', 'AMI', 'AMI', AMIS, { col: true }), sel('instance_type', 'Instance type', 'Tipo de instancia', INSTANCE_TYPES, { def: 't3.medium', col: true }), list('security_groups', 'Security groups', 'Grupos de seguridad', { refList: 'vpc.securitygroups' }), code('user_data', 'User data', 'Datos de usuario'), DESC(), TAGS()],
        outputs: [out('id', 'Launch template ID', 'ID de plantilla', { col: true, mono: true }), out('version', 'Default version', 'Versión predeterminada')],
        auto: () => ({ version: 1 }),
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:launch-template/${c.id}`,
      },
      {
        id: 'keypairs', label: L('Key Pairs', 'Pares de claves'), singular: L('key pair', 'par de claves'), idPrefix: 'key', cliList: 'describe-key-pairs', namePattern: '^[\\w .@-]{1,255}$',
        fields: [sel('key_type', 'Key pair type', 'Tipo de par de claves', ['ED25519', 'RSA'], { col: true, imm: true }), sel('format', 'Private key file format', 'Formato del archivo', ['.pem', '.ppk'], { imm: true }), TAGS()],
        outputs: [out('fingerprint', 'Fingerprint', 'Huella digital', { col: true, mono: true }), out('id', 'ID', 'ID', { mono: true })],
        auto: () => ({ fingerprint: Array.from({ length: 16 }, () => R.hex(2)).join(':') }),
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:key-pair/${c.id}`,
      },
      {
        id: 'volumes', label: L('Volumes', 'Volúmenes'), singular: L('volume', 'volumen'), idPrefix: 'vol', freeName: true, cliList: 'describe-volumes',
        fields: [az(), sel('volume_type', 'Volume type', 'Tipo de volumen', EBS_TYPES, { col: true }), num('size', 'Size (GiB)', 'Tamaño (GiB)', 100, { min: 1, max: 16384, col: true }), num('iops', 'IOPS', 'IOPS', 3000, { min: 100, max: 256000 }), bool('encrypted', 'Encrypted', 'Cifrado', true), ref('kms_key', 'KMS key', 'Clave de KMS', 'kms.keys', { allowNone: true, onDelete: 'null', showIf: ['encrypted', true] }), ref('attached_to', 'Attached instance', 'Instancia adjunta', 'ec2.instances', { allowNone: true, onDelete: 'null', col: true }), TAGS()],
        outputs: [out('id', 'Volume ID', 'ID de volumen', { col: true, mono: true })],
        status: { initial: 'available', via: 'creating' },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:volume/${c.id}`,
        estimate: (d, c) => (d.size || 0) * (EBS_PRICE[d.volume_type] || 0.08) * regionFactor(c?.region),
      },
      {
        id: 'snapshots', label: L('Snapshots', 'Instantáneas'), singular: L('snapshot', 'instantánea'), idPrefix: 'snap', freeName: true, cliList: 'describe-snapshots',
        fields: [ref('volume', 'Source volume', 'Volumen de origen', 'ec2.volumes', { req: true, imm: true, col: true, onDelete: 'null' }), DESC(), TAGS()],
        outputs: [out('id', 'Snapshot ID', 'ID de instantánea', { col: true, mono: true })],
        status: { initial: 'completed', via: 'pending', delay: 5000 },
        arn: (c) => `arn:aws:ec2:${c.region}::snapshot/${c.id}`,
        estimate: () => 2.5,
      },
      {
        id: 'amis', label: L('AMIs', 'AMI'), singular: L('AMI', 'AMI'), idPrefix: 'ami', cliList: 'describe-images', namePattern: '^[a-zA-Z0-9()\\[\\] ./\'@_-]{3,128}$',
        fields: [ref('source_instance', 'Source instance', 'Instancia de origen', 'ec2.instances', { allowNone: true, onDelete: 'null', imm: true }), sel('architecture', 'Architecture', 'Arquitectura', ['x86_64', 'arm64'], { col: true }), sel('visibility', 'Visibility', 'Visibilidad', ['Private', 'Public'], { col: true }), DESC(), TAGS()],
        outputs: [out('id', 'AMI ID', 'ID de AMI', { col: true, mono: true })],
        status: { initial: 'available', via: 'pending', delay: 5000 },
        arn: (c) => `arn:aws:ec2:${c.region}::image/${c.id}`,
      },
    ],
  },
  // ------------------------------------------------------------ Auto Scaling
  {
    id: 'autoscaling', cat: 'compute', icon: 'workspaces', cli: 'autoscaling', label: L('EC2 Auto Scaling'), desc: L('Scale compute capacity to meet demand', 'Escala la capacidad de cómputo según la demanda'),
    types: [{
      id: 'groups', label: L('Auto Scaling groups', 'Grupos de Auto Scaling'), singular: L('Auto Scaling group', 'grupo de Auto Scaling'), cliList: 'describe-auto-scaling-groups', namePattern: '^[\\w.-]{1,255}$',
      fields: [ref('launch_template', 'Launch template', 'Plantilla de lanzamiento', 'ec2.templates', { req: true, col: true }), vpcRef({ def: 'default', col: false }), list('subnets', 'Subnets', 'Subredes', { refList: 'vpc.subnets',  req: true }),
        num('min_size', 'Minimum capacity', 'Capacidad mínima', 1, { min: 0, sec: 'scaling' }), num('desired', 'Desired capacity', 'Capacidad deseada', 2, { min: 0, col: true, sec: 'scaling' }), num('max_size', 'Maximum capacity', 'Capacidad máxima', 4, { min: 0, sec: 'scaling' }),
        sel('scaling_policy', 'Scaling policy', 'Política de escalado', ['Target tracking (CPU 50%)', 'Target tracking (ALB requests)', 'Step scaling', 'None'], { sec: 'scaling' }),
        ref('target_group', 'Target group', 'Grupo de destino', 'elb.targetgroups', { allowNone: true, onDelete: 'null' }), sel('health_check', 'Health check type', 'Tipo de comprobación de estado', ['EC2', 'ELB']), TAGS()],
      actions: [{ id: 'set-desired', label: L('Set desired capacity', 'Cambiar capacidad deseada'), icon: 'speed', params: [num('desired', 'Desired capacity', 'Capacidad deseada', 2, { min: 0 })] }],
      arn: (c) => `arn:aws:autoscaling:${c.region}:${c.account}:autoScalingGroup:${R.uuid()}:autoScalingGroupName/${c.name}`,
      estimate: (d, c) => (d.desired || 0) * 30.37 * regionFactor(c?.region),
    }],
  },
  // ------------------------------------------------------------ Lambda
  {
    id: 'lambda', cat: 'compute', icon: 'function', cli: 'lambda', label: L('Lambda'), desc: L('Run code without thinking about servers', 'Ejecuta código sin pensar en servidores'),
    types: [{
      id: 'functions', label: L('Functions', 'Funciones'), singular: L('function', 'función'), cliList: 'list-functions', namePattern: '^[a-zA-Z0-9_-]{1,64}$', createLabel: L('Create function', 'Crear función'),
      fields: [sel('runtime', 'Runtime', 'Tiempo de ejecución', LAMBDA_RUNTIMES, { col: true }), sel('architecture', 'Architecture', 'Arquitectura', ['arm64', 'x86_64']), txt('handler', 'Handler', 'Controlador', { def: 'index.handler' }),
        roleRef('role', { sec: 'perm' }), num('memory', 'Memory (MB)', 'Memoria (MB)', 128, { min: 128, max: 10240, sec: 'config' }), num('timeout', 'Timeout (s)', 'Tiempo de espera (s)', 3, { min: 1, max: 900, sec: 'config' }),
        num('reserved_concurrency', 'Reserved concurrency', 'Simultaneidad reservada', 0, { min: 0, sec: 'config' }), fld('env', 'Environment variables', 'Variables de entorno', 'kv', { def: {}, sec: 'config' }),
        ref('vpc', 'VPC', 'VPC', 'vpc.vpcs', { allowNone: true, onDelete: 'null', sec: 'config' }), bool('function_url', 'Enable function URL', 'Habilitar URL de función', false, { sec: 'config' }),
        code('code', 'Code source', 'Código fuente', { def: "export const handler = async (event) => {\n  return { statusCode: 200, body: JSON.stringify('Hello from Lambda!') };\n};\n" }), TAGS()],
      outputs: [out('last_modified', 'Last modified', 'Última modificación'), out('url', 'Function URL', 'URL de función', { link: true })],
      derive: (d, c) => ({ last_modified: new Date().toISOString(), url: d.function_url ? `https://${R.low(32)}.lambda-url.${c.region}.on.aws/` : '' }),
      status: { initial: 'Active', via: 'Pending' },
      actions: [{ id: 'invoke', label: L('Test (invoke)', 'Probar (invocar)'), icon: 'play_arrow', params: [code('payload', 'Event JSON', 'Evento JSON', { def: '{\n  "key1": "value1"\n}' })], result: true }],
      arn: (c) => `arn:aws:lambda:${c.region}:${c.account}:function:${c.name}`,
      estimate: (d) => ((d.memory || 128) / 1024) * 0.0000166667 * 100000 * 0.5 + 0.02,
    }],
  },
  // ------------------------------------------------------------ EKS
  {
    id: 'eks', cat: 'containers', icon: 'view_in_ar', cli: 'eks', label: L('Elastic Kubernetes Service'), short: 'EKS', desc: L('Managed Kubernetes service', 'Servicio de Kubernetes administrado'),
    types: [
      {
        id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('cluster', 'clúster'), cliList: 'list-clusters', namePattern: '^[0-9A-Za-z][A-Za-z0-9_-]{0,99}$', createLabel: L('Create cluster', 'Crear clúster'),
        fields: [
          sel('version', 'Kubernetes version', 'Versión de Kubernetes', EKS_VERSIONS, { def: '1.34', col: true, flag: 'kubernetes-version' }),
          sel('upgrade_policy', 'Upgrade policy', 'Política de actualización', ['STANDARD', 'EXTENDED'], { help: L('EXTENDED keeps the cluster on a version for 26 months at a higher price', 'EXTENDED mantiene la versión 26 meses con un precio mayor') }),
          roleRef('role', { label: L('Cluster IAM role', 'Rol de IAM del clúster') }),
          vpcRef({ sec: 'net', col: false }), list('subnets', 'Subnets', 'Subredes', { refList: 'vpc.subnets',  req: true, sec: 'net', help: L('At least two subnets in different Availability Zones', 'Al menos dos subredes en zonas de disponibilidad distintas') }),
          list('security_groups', 'Additional security groups', 'Grupos de seguridad adicionales', { refList: 'vpc.securitygroups',  sec: 'net' }),
          sel('endpoint_access', 'Cluster endpoint access', 'Acceso al punto de enlace del clúster', ['Public and private', 'Private', 'Public'], { sec: 'net' }),
          sel('ip_family', 'IP family', 'Familia de IP', ['IPv4', 'IPv6'], { sec: 'net', imm: true }),
          txt('service_cidr', 'Kubernetes service IPv4 range', 'Rango IPv4 de servicios de Kubernetes', { def: '172.20.0.0/16', pattern: CIDR_RE, sec: 'net', imm: true }),
          sel('auth_mode', 'Cluster authentication mode', 'Modo de autenticación del clúster', ['EKS API', 'EKS API and ConfigMap', 'ConfigMap'], { sec: 'access' }),
          bool('admin_access', 'Bootstrap cluster administrator access', 'Acceso de administrador para el creador', true, { sec: 'access' }),
          ref('secrets_key', 'Secrets encryption (KMS key)', 'Cifrado de secretos (clave KMS)', 'kms.keys', { allowNone: true, onDelete: 'null', sec: 'access' }),
          multi('logging', 'Control plane logging', 'Registro del plano de control', ['api', 'audit', 'authenticator', 'controllerManager', 'scheduler'], { sec: 'obs' }),
          bool('auto_mode', 'EKS Auto Mode', 'Modo automático de EKS', false, { sec: 'compute', imm: true }),
          TAGS(),
        ],
        outputs: [out('status_detail', 'Health', 'Estado de salud'), out('endpoint', 'API server endpoint', 'Punto de enlace del servidor de API', { mono: true }), out('oidc_issuer', 'OpenID Connect provider URL', 'URL del proveedor OpenID Connect', { mono: true }), out('platform_version', 'Platform version', 'Versión de plataforma', { col: true }), out('support', 'Support period', 'Periodo de soporte', { col: true })],
        auto: (d, c) => { const id = R.up(32); return { endpoint: `https://${id}.gr7.${c.region}.eks.amazonaws.com`, oidc_issuer: `https://oidc.eks.${c.region}.amazonaws.com/id/${id}`, status_detail: 'No health issues' }; },
        derive: (d) => ({ platform_version: `eks.${R.int(8, 24)}`, support: EKS_EXTENDED.includes(d.version) ? 'Extended support' : 'Standard support' }),
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 8000 },
        actions: [
          { id: 'upgrade', label: L('Upgrade version', 'Actualizar versión'), icon: 'arrow_upward', from: ['ACTIVE'], via: 'UPDATING', to: 'ACTIVE', delay: 8000, params: [sel('version', 'Kubernetes version', 'Versión de Kubernetes', EKS_VERSIONS)] },
          { id: 'associate-oidc', label: L('Associate IAM OIDC provider', 'Asociar proveedor OIDC de IAM'), icon: 'fingerprint', from: ['ACTIVE'] },
        ],
        arn: (c) => `arn:aws:eks:${c.region}:${c.account}:cluster/${c.name}`,
        estimate: (d, c) => (EKS_EXTENDED.includes(d.version) ? hourly(0.6) : hourly(0.1)) * (c?.region === 'global' ? 1 : 1),
      },
      {
        id: 'nodegroups', label: L('Node groups', 'Grupos de nodos'), singular: L('node group', 'grupo de nodos'), cliList: 'list-nodegroups', namePattern: '^[0-9A-Za-z][A-Za-z0-9_-]{0,62}$',
        fields: [
          ref('cluster', 'Cluster', 'Clúster', 'eks.clusters', { req: true, imm: true, col: true, onDelete: 'restrict', parent: true }),
          roleRef('node_role', { label: L('Node IAM role', 'Rol de IAM de los nodos'), imm: true }),
          sel('ami_type', 'AMI type', 'Tipo de AMI', ['AL2023_x86_64_STANDARD', 'AL2023_ARM_64_STANDARD', 'BOTTLEROCKET_x86_64', 'AL2023_x86_64_NVIDIA', 'WINDOWS_CORE_2022_x86_64'], { imm: true }),
          sel('capacity_type', 'Capacity type', 'Tipo de capacidad', ['ON_DEMAND', 'SPOT'], { imm: true }),
          sel('instance_type', 'Instance type', 'Tipo de instancia', INSTANCE_TYPES, { def: 'm6i.large', col: true }),
          num('disk_size', 'Disk size (GiB)', 'Tamaño del disco (GiB)', 20, { min: 1, max: 16384 }),
          num('min_size', 'Minimum size', 'Tamaño mínimo', 2, { min: 0, sec: 'scaling' }), num('desired', 'Desired size', 'Tamaño deseado', 2, { min: 0, sec: 'scaling', col: true }), num('max_size', 'Maximum size', 'Tamaño máximo', 4, { min: 1, sec: 'scaling' }),
          num('max_unavailable', 'Maximum unavailable (update)', 'Máximo no disponible (actualización)', 1, { min: 1, sec: 'scaling' }),
          sel('version', 'Kubernetes version', 'Versión de Kubernetes', EKS_VERSIONS, { def: '1.34', col: true, help: L('Must not be newer than the control plane', 'No puede ser más nueva que el plano de control') }),
          list('subnets', 'Subnets', 'Subredes', { refList: 'vpc.subnets',  sec: 'net' }),
          fld('labels', 'Kubernetes labels', 'Etiquetas de Kubernetes', 'kv', { def: {}, sec: 'adv' }), list('taints', 'Kubernetes taints', 'Taints de Kubernetes', { sec: 'adv', help: L('key=value:NoSchedule', 'clave=valor:NoSchedule') }),
          TAGS(),
        ],
        scope: (d) => d.cluster,
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 7000 },
        actions: [
          { id: 'scale', label: L('Edit scaling', 'Editar escalado'), icon: 'speed', from: ['ACTIVE'], via: 'UPDATING', to: 'ACTIVE', delay: 3500, params: [num('min_size', 'Minimum size', 'Tamaño mínimo', 2, { min: 0 }), num('desired', 'Desired size', 'Tamaño deseado', 2, { min: 0 }), num('max_size', 'Maximum size', 'Tamaño máximo', 4, { min: 1 })] },
          { id: 'upgrade', label: L('Update version', 'Actualizar versión'), icon: 'arrow_upward', from: ['ACTIVE'], via: 'UPDATING', to: 'ACTIVE', delay: 7000 },
        ],
        arn: (c) => `arn:aws:eks:${c.region}:${c.account}:nodegroup/${c.d.cluster}/${c.name}/${R.uuid()}`,
        estimate: (d, c) => (d.desired || 0) * ((INSTANCE_PRICES[d.instance_type] || 70) * (d.capacity_type === 'SPOT' ? 0.32 : 1) + (d.disk_size || 20) * 0.08) * regionFactor(c?.region),
      },
      {
        id: 'addons', label: L('Add-ons', 'Complementos'), singular: L('add-on', 'complemento'), cliList: 'list-addons', namePattern: '^[a-z0-9-]{2,100}$',
        nameOptions: Object.keys(EKS_ADDONS), nameLabel: L('Add-on name', 'Nombre del complemento'),
        fields: [ref('cluster', 'Cluster', 'Clúster', 'eks.clusters', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), txt('addon_version', 'Version', 'Versión', { col: true, help: L('Empty = default version for the cluster', 'Vacío = versión predeterminada para el clúster') }),
          ref('service_account_role', 'IAM role for service account (IRSA)', 'Rol de IAM para la cuenta de servicio (IRSA)', 'iam.roles', { allowNone: true, onDelete: 'null' }),
          sel('conflict', 'Conflict resolution', 'Resolución de conflictos', ['OVERWRITE', 'PRESERVE', 'NONE']), code('configuration', 'Configuration values (JSON)', 'Valores de configuración (JSON)', { def: '{}', json: true })],
        scope: (d) => d.cluster,
        status: { initial: 'ACTIVE', via: 'CREATING', delay: 4000 },
        actions: [{ id: 'update', label: L('Update to latest', 'Actualizar a la última'), icon: 'arrow_upward', from: ['ACTIVE', 'DEGRADED'], via: 'UPDATING', to: 'ACTIVE' }],
        arn: (c) => `arn:aws:eks:${c.region}:${c.account}:addon/${c.d.cluster}/${c.name}/${R.uuid()}`,
      },
      {
        id: 'access', label: L('Access entries', 'Entradas de acceso'), singular: L('access entry', 'entrada de acceso'), cliList: 'list-access-entries',
        namePattern: '^arn:aws:(iam|sts)::\\d{12}:(role|user|assumed-role)/[\\w+=,.@/-]+$', nameLabel: L('IAM principal ARN', 'ARN de la entidad principal de IAM'), nameHelp: L('e.g. arn:aws:iam::123456789012:role/platform-admins', 'p. ej. arn:aws:iam::123456789012:role/platform-admins'),
        fields: [ref('cluster', 'Cluster', 'Clúster', 'eks.clusters', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('entry_type', 'Type', 'Tipo', ['STANDARD', 'EC2_LINUX', 'EC2_WINDOWS', 'FARGATE_LINUX'], { col: true, imm: true }),
          txt('username', 'Username', 'Nombre de usuario'), list('k8s_groups', 'Kubernetes groups', 'Grupos de Kubernetes'), multi('policies', 'Access policies', 'Políticas de acceso', EKS_ACCESS_POLICIES, { col: true }),
          sel('access_scope', 'Access scope', 'Ámbito de acceso', ['cluster', 'namespace']), list('namespaces', 'Namespaces', 'Espacios de nombres', { showIf: ['access_scope', 'namespace'] })],
        scope: (d) => d.cluster,
        arn: (c) => `arn:aws:eks:${c.region}:${c.account}:access-entry/${c.d.cluster}/${R.uuid()}`,
      },
      {
        id: 'podidentity', label: L('Pod Identity associations', 'Asociaciones de Pod Identity'), singular: L('Pod Identity association', 'asociación de Pod Identity'), cliList: 'list-pod-identity-associations', idPrefix: 'a', freeName: true,
        nameLabel: L('Service account', 'Cuenta de servicio'), namePattern: '^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$',
        fields: [ref('cluster', 'Cluster', 'Clúster', 'eks.clusters', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), txt('namespace', 'Namespace', 'Espacio de nombres', { req: true, def: 'default', col: true, imm: true }), roleRef('role', { col: true })],
        scope: (d) => `${d.cluster}/${d.namespace}`,
        outputs: [out('id', 'Association ID', 'ID de asociación', { mono: true })],
        arn: (c) => `arn:aws:eks:${c.region}:${c.account}:podidentityassociation/${c.d.cluster}/${c.id}`,
      },
      {
        id: 'fargate', label: L('Fargate profiles', 'Perfiles de Fargate'), singular: L('Fargate profile', 'perfil de Fargate'), cliList: 'list-fargate-profiles', namePattern: '^[0-9A-Za-z][A-Za-z0-9_-]{0,99}$',
        fields: [ref('cluster', 'Cluster', 'Clúster', 'eks.clusters', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), roleRef('pod_role', { label: L('Pod execution role', 'Rol de ejecución de pods') }), list('selectors', 'Selectors (namespace[:labels])', 'Selectores (espacio[:etiquetas])', { req: true, col: true }), list('subnets', 'Private subnets', 'Subredes privadas', { refList: 'vpc.subnets' })],
        scope: (d) => d.cluster,
        status: { initial: 'ACTIVE', via: 'CREATING' },
        arn: (c) => `arn:aws:eks:${c.region}:${c.account}:fargateprofile/${c.d.cluster}/${c.name}/${R.uuid()}`,
      },
    ],
  },
  // ------------------------------------------------------------ ECR
  {
    id: 'ecr', cat: 'containers', icon: 'deployed_code', cli: 'ecr', label: L('Elastic Container Registry'), short: 'ECR', desc: L('Fully managed container registry', 'Registro de contenedores completamente administrado'),
    types: [
      {
        id: 'repositories', label: L('Repositories', 'Repositorios'), singular: L('repository', 'repositorio'), cliList: 'describe-repositories', namePattern: '^(?:[a-z0-9]+(?:[._-][a-z0-9]+)*/)*[a-z0-9]+(?:[._-][a-z0-9]+)*$',
        fields: [sel('tag_mutability', 'Tag immutability', 'Inmutabilidad de etiquetas', ['MUTABLE', 'IMMUTABLE'], { col: true }), bool('scan_on_push', 'Scan on push', 'Escanear al enviar', true, { col: true }), sel('encryption', 'Encryption', 'Cifrado', ['AES-256', 'KMS']), code('lifecycle_policy', 'Lifecycle policy (JSON)', 'Política de ciclo de vida (JSON)', { def: '{"rules":[{"rulePriority":1,"description":"Keep last 30","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":30},"action":{"type":"expire"}}]}', json: true, sec: 'adv' }), TAGS()],
        outputs: [out('uri', 'URI', 'URI', { col: true, mono: true })],
        auto: (d, c) => ({ uri: `${c.account}.dkr.ecr.${c.region}.amazonaws.com/${d.__name}` }),
        arn: (c) => `arn:aws:ecr:${c.region}:${c.account}:repository/${c.name}`,
        estimate: () => 1.5,
      },
      {
        id: 'images', label: L('Images', 'Imágenes'), singular: L('image', 'imagen'), cliList: 'list-images', nameLabel: L('Image tag', 'Etiqueta de imagen'), namePattern: '^[\\w][\\w.-]{0,127}$',
        fields: [ref('repository', 'Repository', 'Repositorio', 'ecr.repositories', { req: true, imm: true, col: true, onDelete: 'restrict', parent: true }), num('size_mb', 'Size (MB)', 'Tamaño (MB)', 45, { min: 1, col: true })],
        outputs: [out('digest', 'Digest', 'Resumen', { mono: true }), out('scan', 'Scan findings', 'Resultados del escaneo', { col: true })],
        auto: () => ({ digest: `sha256:${R.hex(64)}`, scan: ['0 critical, 0 high', '0 critical, 2 high', '1 critical, 3 high'][R.int(0, 2)] }),
        scope: (d) => d.repository,
      },
    ],
  },
  // ------------------------------------------------------------ S3
  {
    id: 's3', cat: 'storage', icon: 'inventory_2', cli: 's3api', global: true, label: L('S3'), desc: L('Scalable storage in the cloud', 'Almacenamiento escalable en la nube'),
    types: [
      {
        id: 'buckets', label: L('Buckets', 'Buckets'), singular: L('bucket', 'bucket'), cliList: 'list-buckets', globalName: true, createLabel: L('Create bucket', 'Crear bucket'),
        namePattern: '^(?!xn--)(?!.*\\.\\.)(?!\\d+\\.\\d+\\.\\d+\\.\\d+$)[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$', nameHelp: L('3-63 lowercase letters, numbers, dots and hyphens; globally unique', '3-63 minúsculas, números, puntos y guiones; único globalmente'),
        fields: [sel('bucket_region', 'AWS Region', 'Región de AWS', REGION_CODES, { def: 'eu-west-1', col: true, imm: true, flag: 'region' }), sel('object_ownership', 'Object Ownership', 'Propiedad de objetos', ['Bucket owner enforced (ACLs disabled)', 'Bucket owner preferred', 'Object writer']),
          bool('block_public', 'Block all public access', 'Bloquear todo el acceso público', true, { col: true }), bool('versioning', 'Bucket Versioning', 'Control de versiones', false), sel('encryption', 'Default encryption', 'Cifrado predeterminado', ['SSE-S3', 'SSE-KMS', 'DSSE-KMS']),
          ref('kms_key', 'KMS key', 'Clave de KMS', 'kms.keys', { allowNone: true, onDelete: 'null', showIf: ['encryption', 'SSE-KMS', 'DSSE-KMS'] }), bool('object_lock', 'Object Lock', 'Bloqueo de objetos', false, { imm: true, sec: 'adv' }),
          code('bucket_policy', 'Bucket policy (JSON)', 'Política del bucket (JSON)', { def: '', sec: 'adv' }), code('lifecycle', 'Lifecycle rules (JSON)', 'Reglas de ciclo de vida (JSON)', { def: '', sec: 'adv' }), TAGS()],
        outputs: [out('size_gb', 'Size (GB)', 'Tamaño (GB)')],
        auto: () => ({ size_gb: R.int(1, 50) }),
        actions: [{ id: 'empty', label: L('Empty', 'Vaciar'), icon: 'delete_sweep', danger: true }],
        arn: (c) => `arn:aws:s3:::${c.name}`,
        estimate: (d, c) => (d.size_gb || 1) * 0.023 * regionFactor(d.bucket_region),
      },
      {
        id: 'objects', label: L('Objects', 'Objetos'), singular: L('object', 'objeto'), cliList: 'list-objects-v2', nameLabel: L('Key', 'Clave'), namePattern: '^[^\\s].{0,1023}$',
        fields: [ref('bucket', 'Bucket', 'Bucket', 's3.buckets', { req: true, imm: true, col: true, onDelete: 'restrict', parent: true }), sel('storage_class', 'Storage class', 'Clase de almacenamiento', ['STANDARD', 'INTELLIGENT_TIERING', 'STANDARD_IA', 'ONEZONE_IA', 'GLACIER_IR', 'GLACIER', 'DEEP_ARCHIVE'], { col: true }),
          txt('content_type', 'Content type', 'Tipo de contenido', { def: 'text/plain' }), num('size_kb', 'Size (KB)', 'Tamaño (KB)', 1, { min: 0, col: true }), area('content', 'Content', 'Contenido')],
        outputs: [out('etag', 'ETag', 'ETag', { mono: true })],
        auto: () => ({ etag: `"${R.hex(32)}"` }),
        scope: (d) => d.bucket,
        arn: (c) => `arn:aws:s3:::${c.d.bucket}/${c.name}`,
      },
    ],
  },
  // ------------------------------------------------------------ Backup
  {
    id: 'backup', cat: 'storage', icon: 'backup', cli: 'backup', label: L('AWS Backup'), desc: L('Centrally manage and automate backups', 'Administra y automatiza las copias de seguridad'),
    types: [
      {
        id: 'vaults', label: L('Backup vaults', 'Almacenes de copias'), singular: L('backup vault', 'almacén de copias'), cliList: 'list-backup-vaults', namePattern: '^[a-zA-Z0-9_-]{2,50}$',
        fields: [ref('kms_key', 'Encryption key', 'Clave de cifrado', 'kms.keys', { allowNone: true, onDelete: 'null' }), bool('vault_lock', 'Vault Lock (compliance mode)', 'Vault Lock (modo de conformidad)', false, { col: true }), num('recovery_points', 'Recovery points', 'Puntos de recuperación', 0, { min: 0, col: true }), TAGS()],
        arn: (c) => `arn:aws:backup:${c.region}:${c.account}:backup-vault:${c.name}`,
        estimate: (d) => (d.recovery_points || 0) * 1.2,
      },
      {
        id: 'plans', label: L('Backup plans', 'Planes de copias'), singular: L('backup plan', 'plan de copias'), cliList: 'list-backup-plans', namePattern: '^[\\w.-]{1,50}$',
        fields: [ref('vault', 'Target vault', 'Almacén de destino', 'backup.vaults', { req: true, col: true }), sel('frequency', 'Frequency', 'Frecuencia', ['Daily', 'Hourly', 'Weekly', 'Monthly'], { col: true }), num('retention_days', 'Retention (days)', 'Retención (días)', 35, { min: 1, max: 36500, col: true }),
          bool('cross_region_copy', 'Copy to another Region', 'Copiar a otra región', false), sel('copy_region', 'Destination Region', 'Región de destino', REGION_CODES, { showIf: ['cross_region_copy', true] }), list('resources', 'Assigned resources (ARNs or tags)', 'Recursos asignados (ARN o etiquetas)', { def: ['tag:backup=true'] })],
        arn: (c) => `arn:aws:backup:${c.region}:${c.account}:backup-plan:${R.uuid()}`,
      },
    ],
  },
  // ------------------------------------------------------------ RDS
  {
    id: 'rds', cat: 'database', icon: 'database', cli: 'rds', label: L('Aurora and RDS'), short: 'RDS', desc: L('Managed relational database service', 'Servicio de bases de datos relacionales administrado'),
    types: [
      {
        id: 'instances', label: L('Databases', 'Bases de datos'), singular: L('DB instance', 'instancia de BD'), cliList: 'describe-db-instances', namePattern: '^[a-zA-Z](?!.*--)[a-zA-Z0-9-]{0,62}(?<!-)$', nameLabel: L('DB instance identifier', 'Identificador de instancia de BD'),
        fields: [sel('engine', 'Engine version', 'Versión del motor', DB_ENGINES, { col: true, imm: true }), sel('instance_class', 'DB instance class', 'Clase de instancia de BD', Object.keys(DB_CLASSES), { def: 'db.t3.micro', col: true }),
          bool('multi_az', 'Multi-AZ DB instance', 'Instancia de BD Multi-AZ', false, { col: true }), txt('master_username', 'Master username', 'Nombre de usuario maestro', { def: 'postgres', req: true, imm: true }),
          pass('master_password', 'Master password', 'Contraseña maestra', { req: true, help: L('At least 8 printable characters', 'Al menos 8 caracteres imprimibles') }), bool('manage_secret', 'Manage master credentials in Secrets Manager', 'Administrar credenciales en Secrets Manager', true),
          sel('storage_type', 'Storage type', 'Tipo de almacenamiento', ['gp3', 'gp2', 'io2'], { sec: 'storage' }), num('storage', 'Allocated storage (GiB)', 'Almacenamiento asignado (GiB)', 20, { min: 20, max: 65536, sec: 'storage' }),
          vpcRef({ sec: 'net', def: 'default', col: false }), ref('subnet_group', 'DB subnet group', 'Grupo de subredes de BD', 'rds.subnetgroups', { allowNone: true, onDelete: 'restrict', sec: 'net' }), bool('public', 'Public access', 'Acceso público', false, { sec: 'net' }),
          list('security_groups', 'VPC security groups', 'Grupos de seguridad de VPC', { refList: 'vpc.securitygroups',  sec: 'net', def: ['default'] }), num('backup_retention', 'Backup retention (days)', 'Retención de copias (días)', 7, { min: 0, max: 35, sec: 'adv' }),
          bool('encrypted', 'Encryption', 'Cifrado', true, { sec: 'adv', imm: true }), bool('performance_insights', 'Performance Insights', 'Performance Insights', true, { sec: 'adv' }), bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', false, { sec: 'adv' }), TAGS()],
        outputs: [out('endpoint', 'Endpoint', 'Punto de enlace', { mono: true }), out('port', 'Port', 'Puerto')],
        auto: (d, c) => ({ endpoint: `${d.__name}.c${R.low(10)}.${c.region}.rds.amazonaws.com`, port: /mysql|maria/.test(d.engine) ? 3306 : /oracle/.test(d.engine) ? 1521 : /sqlserver/.test(d.engine) ? 1433 : 5432 }),
        status: { initial: 'available', via: 'creating', delay: 8000 },
        actions: [A.start(['stopped'], 'starting', 'available'), A.stop(['available'], 'stopping', 'stopped'), A.reboot(['available'], 'rebooting', 'available'),
          { id: 'snapshot', label: L('Take snapshot', 'Tomar instantánea'), icon: 'photo_camera', from: ['available'], spawn: (r) => ({ type: 'rds.snapshots', name: `${r.name}-${new Date().toISOString().slice(0, 10)}-${R.low(4)}`, data: { source: r.name, snapshot_type: 'manual' } }) },
          { id: 'failover', label: L('Failover (Multi-AZ)', 'Conmutar por error (Multi-AZ)'), icon: 'sync_alt', from: ['available'], via: 'rebooting', to: 'available', needs: 'multi_az' }],
        protect: 'deletion_protection', stoppedStates: ['stopped'], stoppedFactor: 0.15,
        arn: (c) => `arn:aws:rds:${c.region}:${c.account}:db:${c.name}`,
        estimate: (d, c) => ((DB_CLASSES[d.instance_class] || 50) * (d.multi_az ? 2 : 1) + (d.storage || 20) * 0.115) * regionFactor(c?.region),
      },
      {
        id: 'clusters', label: L('Aurora clusters', 'Clústeres Aurora'), singular: L('DB cluster', 'clúster de BD'), cliList: 'describe-db-clusters', namePattern: '^[a-zA-Z](?!.*--)[a-zA-Z0-9-]{0,62}(?<!-)$',
        fields: [sel('engine', 'Engine', 'Motor', ['aurora-postgresql 16.6', 'aurora-postgresql 15.10', 'aurora-mysql 8.0.mysql_aurora.3.08.0'], { col: true, imm: true }), sel('capacity', 'Capacity type', 'Tipo de capacidad', ['Provisioned', 'Serverless v2'], { col: true }),
          sel('instance_class', 'Writer instance class', 'Clase de la instancia de escritura', Object.keys(DB_CLASSES), { def: 'db.r6g.large', showIf: ['capacity', 'Provisioned'] }), num('min_acu', 'Min ACUs', 'ACU mínimas', 0.5, { min: 0, max: 256, showIf: ['capacity', 'Serverless v2'] }), num('max_acu', 'Max ACUs', 'ACU máximas', 8, { min: 1, max: 256, showIf: ['capacity', 'Serverless v2'] }),
          num('readers', 'Reader instances', 'Instancias de lectura', 1, { min: 0, max: 15, col: true }), bool('global_database', 'Aurora Global Database', 'Aurora Global Database', false), txt('master_username', 'Master username', 'Nombre de usuario maestro', { def: 'postgres', req: true, imm: true }), pass('master_password', 'Master password', 'Contraseña maestra', { req: true }),
          vpcRef({ sec: 'net', def: 'default', col: false }), ref('subnet_group', 'DB subnet group', 'Grupo de subredes de BD', 'rds.subnetgroups', { allowNone: true, onDelete: 'restrict', sec: 'net' }), bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', true, { sec: 'adv' }), TAGS()],
        outputs: [out('endpoint', 'Writer endpoint', 'Punto de enlace de escritura', { mono: true }), out('reader_endpoint', 'Reader endpoint', 'Punto de enlace de lectura', { mono: true })],
        auto: (d, c) => { const h = R.low(12); return { endpoint: `${d.__name}.cluster-${h}.${c.region}.rds.amazonaws.com`, reader_endpoint: `${d.__name}.cluster-ro-${h}.${c.region}.rds.amazonaws.com` }; },
        status: { initial: 'available', via: 'creating', delay: 9000 },
        actions: [A.start(['stopped'], 'starting', 'available'), A.stop(['available'], 'stopping', 'stopped'), { id: 'failover', label: L('Failover', 'Conmutar por error'), icon: 'sync_alt', from: ['available'], via: 'failing-over', to: 'available' }],
        protect: 'deletion_protection', stoppedStates: ['stopped'], stoppedFactor: 0.1,
        arn: (c) => `arn:aws:rds:${c.region}:${c.account}:cluster:${c.name}`,
        estimate: (d, c) => (d.capacity === 'Serverless v2' ? (d.min_acu || 0.5) * hourly(0.12) * 2 : (DB_CLASSES[d.instance_class] || 175) * (1 + (d.readers || 0))) * regionFactor(c?.region),
      },
      {
        id: 'snapshots', label: L('Snapshots', 'Instantáneas'), singular: L('DB snapshot', 'instantánea de BD'), cliList: 'describe-db-snapshots', namePattern: '^[a-zA-Z][a-zA-Z0-9-]{0,254}$',
        fields: [ref('source', 'DB instance', 'Instancia de BD', 'rds.instances', { req: true, imm: true, col: true, onDelete: 'null' }), sel('snapshot_type', 'Type', 'Tipo', ['manual', 'automated'], { col: true })],
        status: { initial: 'available', via: 'creating', delay: 5000 },
        arn: (c) => `arn:aws:rds:${c.region}:${c.account}:snapshot:${c.name}`,
        estimate: () => 1.9,
      },
      {
        id: 'subnetgroups', label: L('Subnet groups', 'Grupos de subredes'), singular: L('DB subnet group', 'grupo de subredes de BD'), cliList: 'describe-db-subnet-groups', namePattern: '^[a-z0-9 ._-]{1,255}$',
        fields: [vpcRef(), list('subnets', 'Subnets', 'Subredes', { refList: 'vpc.subnets',  req: true, col: true }), DESC()],
        arn: (c) => `arn:aws:rds:${c.region}:${c.account}:subgrp:${c.name}`,
      },
    ],
  },
  // ------------------------------------------------------------ ElastiCache
  {
    id: 'elasticache', cat: 'database', icon: 'speed', cli: 'elasticache', label: L('ElastiCache'), desc: L('In-memory caching (Valkey, Redis OSS, Memcached)', 'Caché en memoria (Valkey, Redis OSS, Memcached)'),
    types: [{
      id: 'clusters', label: L('Caches', 'Cachés'), singular: L('cache', 'caché'), cliList: 'describe-replication-groups', namePattern: '^[a-z][a-z0-9-]{0,39}$',
      fields: [sel('engine', 'Engine', 'Motor', ['valkey 8.0', 'redis 7.1', 'memcached 1.6.22'], { col: true, imm: true }), sel('node_type', 'Node type', 'Tipo de nodo', Object.keys(CACHE_NODES), { def: 'cache.t4g.small', col: true }),
        num('shards', 'Shards', 'Particiones', 1, { min: 1, max: 500 }), num('replicas', 'Replicas per shard', 'Réplicas por partición', 1, { min: 0, max: 5, col: true }), bool('multi_az', 'Multi-AZ with auto-failover', 'Multi-AZ con conmutación automática', true),
        bool('in_transit', 'Encryption in transit (TLS)', 'Cifrado en tránsito (TLS)', true), bool('at_rest', 'Encryption at rest', 'Cifrado en reposo', true), vpcRef({ sec: 'net', def: 'default', col: false }), TAGS()],
      outputs: [out('endpoint', 'Primary endpoint', 'Punto de enlace principal', { mono: true })],
      auto: (d, c) => ({ endpoint: `master.${d.__name}.${R.low(6)}.${c.region.replace(/-/g, '')}.cache.amazonaws.com:6379` }),
      status: { initial: 'available', via: 'creating', delay: 7000 },
      actions: [{ id: 'failover', label: L('Test failover', 'Probar conmutación'), icon: 'sync_alt', from: ['available'], via: 'modifying', to: 'available' }],
      arn: (c) => `arn:aws:elasticache:${c.region}:${c.account}:replicationgroup:${c.name}`,
      estimate: (d, c) => (CACHE_NODES[d.node_type] || 23) * (d.shards || 1) * (1 + (d.replicas || 0)) * regionFactor(c?.region),
    }],
  },
  // ------------------------------------------------------------ DocumentDB
  {
    id: 'docdb', cat: 'database', icon: 'description', cli: 'docdb', label: L('Amazon DocumentDB'), desc: L('MongoDB-compatible document database', 'Base de datos de documentos compatible con MongoDB'),
    types: [{
      id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('cluster', 'clúster'), cliList: 'describe-db-clusters', namePattern: '^[a-zA-Z][a-zA-Z0-9-]{0,62}$',
      fields: [sel('engine_version', 'Engine version', 'Versión del motor', ['8.0.0', '5.0.0', '4.0.0'], { col: true }), sel('instance_class', 'Instance class', 'Clase de instancia', ['db.t4g.medium', 'db.r6g.large', 'db.r6g.xlarge'], { col: true }), num('instances', 'Number of instances', 'Número de instancias', 3, { min: 1, max: 16, col: true }),
        txt('master_username', 'Master username', 'Usuario maestro', { def: 'docdbadmin', req: true }), pass('master_password', 'Master password', 'Contraseña maestra', { req: true }), bool('tls', 'TLS', 'TLS', true), bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', false), TAGS()],
      outputs: [out('endpoint', 'Cluster endpoint', 'Punto de enlace', { mono: true })],
      auto: (d, c) => ({ endpoint: `${d.__name}.cluster-${R.low(12)}.${c.region}.docdb.amazonaws.com:27017` }),
      status: { initial: 'available', via: 'creating', delay: 8000 },
      actions: [A.start(['stopped'], 'starting', 'available'), A.stop(['available'], 'stopping', 'stopped')],
      protect: 'deletion_protection', stoppedStates: ['stopped'], stoppedFactor: 0.1,
      arn: (c) => `arn:aws:rds:${c.region}:${c.account}:cluster:${c.name}`,
      estimate: (d, c) => ({ 'db.t4g.medium': 57, 'db.r6g.large': 199, 'db.r6g.xlarge': 398 }[d.instance_class] || 100) * (d.instances || 1) * regionFactor(c?.region),
    }],
  },
  // ------------------------------------------------------------ VPC
  {
    id: 'vpc', cat: 'networking', icon: 'lan', cli: 'ec2', label: L('VPC'), desc: L('Isolated cloud resources', 'Recursos de nube aislados'),
    types: [
      {
        id: 'vpcs', label: L('Your VPCs', 'Sus VPC'), singular: L('VPC', 'VPC'), idPrefix: 'vpc', freeName: true, cliList: 'describe-vpcs', createLabel: L('Create VPC', 'Crear VPC'),
        fields: [txt('cidr', 'IPv4 CIDR', 'CIDR IPv4', { req: true, def: '10.0.0.0/16', pattern: CIDR_RE, col: true, imm: true, flag: 'cidr-block' }), bool('ipv6', 'Amazon-provided IPv6 CIDR block', 'Bloque CIDR IPv6 de Amazon', false, { imm: true }),
          sel('tenancy', 'Tenancy', 'Tenencia', ['default', 'dedicated'], { imm: true }), bool('dns_hostnames', 'Enable DNS hostnames', 'Habilitar nombres de host DNS', true), bool('dns_support', 'Enable DNS resolution', 'Habilitar resolución DNS', true), TAGS()],
        outputs: [out('id', 'VPC ID', 'ID de VPC', { col: true, mono: true }), out('is_default', 'Default VPC', 'VPC predeterminada', { col: true })],
        status: { initial: 'available', via: 'pending', delay: 1500 },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:vpc/${c.id}`,
      },
      {
        id: 'subnets', label: L('Subnets', 'Subredes'), singular: L('subnet', 'subred'), idPrefix: 'subnet', freeName: true, cliList: 'describe-subnets',
        fields: [vpcRef({ onDelete: 'restrict' }), az(), txt('cidr', 'IPv4 subnet CIDR block', 'Bloque CIDR IPv4 de la subred', { req: true, def: '10.0.1.0/24', pattern: CIDR_RE, col: true, imm: true, flag: 'cidr-block' }),
          bool('map_public_ip', 'Auto-assign public IPv4', 'Asignar IPv4 pública automáticamente', false, { col: true }), ref('route_table', 'Route table', 'Tabla de enrutamiento', 'vpc.routetables', { allowNone: true, onDelete: 'null' }), ref('nacl', 'Network ACL', 'ACL de red', 'vpc.nacls', { allowNone: true, onDelete: 'null' }), TAGS()],
        outputs: [out('id', 'Subnet ID', 'ID de subred', { col: true, mono: true }), out('available_ips', 'Available IPv4 addresses', 'Direcciones IPv4 disponibles')],
        derive: (d) => ({ available_ips: Math.max(0, 2 ** (32 - Number(String(d.cidr).split('/')[1] || 24)) - 5) }),
        status: { initial: 'available', via: 'pending', delay: 1200 },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:subnet/${c.id}`,
      },
      {
        id: 'routetables', label: L('Route tables', 'Tablas de enrutamiento'), singular: L('route table', 'tabla de enrutamiento'), idPrefix: 'rtb', freeName: true, cliList: 'describe-route-tables',
        fields: [vpcRef({ onDelete: 'restrict' }), bool('main', 'Main route table', 'Tabla principal', false, { col: true, imm: true }), list('routes', 'Routes (destination → target)', 'Rutas (destino → destino)', { def: ['local'], help: L('e.g. 0.0.0.0/0 → igw-main, 10.20.0.0/16 → tgw-core', 'p. ej. 0.0.0.0/0 → igw-main, 10.20.0.0/16 → tgw-core') }), TAGS()],
        outputs: [out('id', 'Route table ID', 'ID de tabla', { col: true, mono: true })],
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:route-table/${c.id}`,
      },
      {
        id: 'igws', label: L('Internet gateways', 'Puertas de enlace de Internet'), singular: L('internet gateway', 'puerta de enlace de Internet'), idPrefix: 'igw', freeName: true, cliList: 'describe-internet-gateways',
        fields: [ref('vpc', 'Attached VPC', 'VPC adjunta', 'vpc.vpcs', { allowNone: true, onDelete: 'restrict', col: true }), TAGS()],
        outputs: [out('id', 'Internet gateway ID', 'ID de puerta de enlace', { col: true, mono: true })],
        derive: (d) => ({ state: d.vpc ? 'attached' : 'detached' }),
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:internet-gateway/${c.id}`,
      },
      {
        id: 'natgws', label: L('NAT gateways', 'Puertas de enlace NAT'), singular: L('NAT gateway', 'puerta de enlace NAT'), idPrefix: 'nat', freeName: true, cliList: 'describe-nat-gateways',
        fields: [subnetRef({ help: L('Public subnet for a public NAT gateway', 'Subred pública para una NAT pública') }), sel('connectivity', 'Connectivity type', 'Tipo de conectividad', ['Public', 'Private'], { col: true, imm: true }), ref('eip', 'Elastic IP', 'IP elástica', 'vpc.eips', { allowNone: true, onDelete: 'restrict', showIf: ['connectivity', 'Public'] }), TAGS()],
        outputs: [out('id', 'NAT gateway ID', 'ID de NAT', { col: true, mono: true }), out('private_ip', 'Private IP', 'IP privada')],
        auto: () => ({ private_ip: R.ipPriv('10.0.0.0/16') }),
        status: { initial: 'available', via: 'pending', delay: 5000 },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:natgateway/${c.id}`,
        estimate: (d, c) => (hourly(0.045) + 100 * 0.045) * regionFactor(c?.region),
      },
      {
        id: 'securitygroups', label: L('Security groups', 'Grupos de seguridad'), singular: L('security group', 'grupo de seguridad'), idPrefix: 'sg', cliList: 'describe-security-groups', namePattern: '^[\\w .:/()#,@\\[\\]+=&;{}!$*-]{1,255}$',
        fields: [vpcRef({ onDelete: 'restrict' }), txt('description', 'Description', 'Descripción', { req: true, def: 'Managed by the simulator', col: true, imm: true }),
          list('inbound', 'Inbound rules (proto:port:source)', 'Reglas de entrada (proto:puerto:origen)', { def: [], help: L('e.g. tcp:443:0.0.0.0/0, tcp:22:10.0.0.0/8, tcp:5432:sg-app, all:-1:self', 'p. ej. tcp:443:0.0.0.0/0, tcp:22:10.0.0.0/8, tcp:5432:sg-app, all:-1:self') }),
          list('outbound', 'Outbound rules (proto:port:destination)', 'Reglas de salida (proto:puerto:destino)', { def: ['all:-1:0.0.0.0/0'] }), TAGS()],
        outputs: [out('id', 'Security group ID', 'ID del grupo', { col: true, mono: true })],
        scope: (d) => d.vpc,
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:security-group/${c.id}`,
      },
      {
        id: 'nacls', label: L('Network ACLs', 'ACL de red'), singular: L('network ACL', 'ACL de red'), idPrefix: 'acl', freeName: true, cliList: 'describe-network-acls',
        fields: [vpcRef({ onDelete: 'restrict' }), bool('is_default', 'Default', 'Predeterminada', false, { col: true, imm: true }),
          list('inbound', 'Inbound rules (rule#:proto:port:cidr:allow|deny)', 'Reglas de entrada (n.º:proto:puerto:cidr:allow|deny)', { def: ['100:all:-1:0.0.0.0/0:allow', '*:all:-1:0.0.0.0/0:deny'] }),
          list('outbound', 'Outbound rules', 'Reglas de salida', { def: ['100:all:-1:0.0.0.0/0:allow', '*:all:-1:0.0.0.0/0:deny'] }), TAGS()],
        outputs: [out('id', 'Network ACL ID', 'ID de ACL', { col: true, mono: true })],
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:network-acl/${c.id}`,
      },
      {
        id: 'eips', label: L('Elastic IPs', 'Direcciones IP elásticas'), singular: L('Elastic IP', 'IP elástica'), idPrefix: 'eipalloc', freeName: true, cliList: 'describe-addresses',
        fields: [sel('border_group', 'Network border group', 'Grupo de borde de red', ['region'], { imm: true }), ref('instance', 'Associated instance', 'Instancia asociada', 'ec2.instances', { allowNone: true, onDelete: 'null', col: true }), TAGS()],
        outputs: [out('public_ip', 'Allocated IPv4 address', 'Dirección IPv4 asignada', { col: true, mono: true }), out('id', 'Allocation ID', 'ID de asignación', { col: true, mono: true })],
        auto: () => ({ public_ip: R.ipPub() }),
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:elastic-ip/${c.id}`,
        estimate: (d, c) => hourly(0.005) * regionFactor(c?.region),
      },
      {
        id: 'endpoints', label: L('Endpoints', 'Puntos de enlace'), singular: L('VPC endpoint', 'punto de enlace de VPC'), idPrefix: 'vpce', freeName: true, cliList: 'describe-vpc-endpoints',
        fields: [vpcRef(), sel('service', 'Service', 'Servicio', ['com.amazonaws.{region}.s3', 'com.amazonaws.{region}.ecr.api', 'com.amazonaws.{region}.ecr.dkr', 'com.amazonaws.{region}.sts', 'com.amazonaws.{region}.secretsmanager', 'com.amazonaws.{region}.logs', 'com.amazonaws.{region}.ssm', 'com.amazonaws.{region}.dynamodb'], { col: true }),
          sel('endpoint_type', 'Type', 'Tipo', ['Interface', 'Gateway'], { col: true }), list('subnets', 'Subnets', 'Subredes', { refList: 'vpc.subnets' }), bool('private_dns', 'Enable private DNS name', 'Habilitar nombre DNS privado', true), TAGS()],
        outputs: [out('id', 'Endpoint ID', 'ID del punto de enlace', { col: true, mono: true })],
        status: { initial: 'available', via: 'pending' },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:vpc-endpoint/${c.id}`,
        estimate: (d, c) => (d.endpoint_type === 'Gateway' ? 0 : hourly(0.01) * Math.max(1, (d.subnets || []).length)) * regionFactor(c?.region),
      },
      {
        id: 'peerings', label: L('Peering connections', 'Interconexiones'), singular: L('peering connection', 'interconexión'), idPrefix: 'pcx', freeName: true, cliList: 'describe-vpc-peering-connections',
        fields: [ref('requester_vpc', 'Requester VPC', 'VPC solicitante', 'vpc.vpcs', { req: true, imm: true, col: true }), txt('accepter_vpc_id', 'Accepter VPC ID', 'ID de VPC aceptante', { req: true, imm: true, col: true }), txt('accepter_account', 'Accepter account', 'Cuenta aceptante', { imm: true }), sel('accepter_region', 'Accepter Region', 'Región aceptante', REGION_CODES, { imm: true }), TAGS()],
        outputs: [out('id', 'Peering connection ID', 'ID de interconexión', { col: true, mono: true })],
        status: { initial: 'pending-acceptance', via: 'provisioning', delay: 1500 },
        actions: [{ id: 'accept', label: L('Accept request', 'Aceptar solicitud'), icon: 'check', from: ['pending-acceptance'], via: 'provisioning', to: 'active' }, { id: 'reject', label: L('Reject request', 'Rechazar solicitud'), icon: 'block', from: ['pending-acceptance'], to: 'rejected' }],
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:vpc-peering-connection/${c.id}`,
      },
      {
        id: 'tgws', label: L('Transit gateways', 'Puertas de enlace de tránsito'), singular: L('transit gateway', 'puerta de enlace de tránsito'), idPrefix: 'tgw', freeName: true, cliList: 'describe-transit-gateways',
        fields: [num('asn', 'Amazon side ASN', 'ASN del lado de Amazon', 64512, { min: 64512, max: 65534 }), list('attachments', 'VPC attachments', 'Adjuntos de VPC', { col: true }), bool('dns_support', 'DNS support', 'Soporte DNS', true), DESC(), TAGS()],
        outputs: [out('id', 'Transit gateway ID', 'ID', { col: true, mono: true })],
        status: { initial: 'available', via: 'pending', delay: 5000 },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:transit-gateway/${c.id}`,
        estimate: (d, c) => hourly(0.05) * Math.max(1, (d.attachments || []).length) * regionFactor(c?.region),
      },
      {
        id: 'cgws', label: L('Customer gateways', 'Puertas de enlace de cliente'), singular: L('customer gateway', 'puerta de enlace de cliente'), idPrefix: 'cgw', freeName: true, cliList: 'describe-customer-gateways',
        fields: [txt('ip', 'IP address', 'Dirección IP', { req: true, pattern: '^(\\d{1,3}\\.){3}\\d{1,3}$', col: true }), num('bgp_asn', 'BGP ASN', 'ASN de BGP', 65000, { min: 1, max: 4294967294 }), TAGS()],
        outputs: [out('id', 'Customer gateway ID', 'ID', { col: true, mono: true })],
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:customer-gateway/${c.id}`,
      },
      {
        id: 'vpns', label: L('Site-to-Site VPN connections', 'Conexiones VPN de sitio a sitio'), singular: L('VPN connection', 'conexión VPN'), idPrefix: 'vpn', freeName: true, cliList: 'describe-vpn-connections',
        fields: [ref('customer_gateway', 'Customer gateway', 'Puerta de enlace de cliente', 'vpc.cgws', { req: true, col: true }), sel('target', 'Target gateway type', 'Tipo de destino', ['Transit gateway', 'Virtual private gateway'], { col: true }), txt('target_id', 'Target gateway ID', 'ID de destino'),
          sel('routing', 'Routing options', 'Opciones de enrutamiento', ['Dynamic (BGP)', 'Static']), list('static_routes', 'Static IP prefixes', 'Prefijos estáticos', { showIf: ['routing', 'Static'] }), TAGS()],
        outputs: [out('id', 'VPN ID', 'ID de VPN', { col: true, mono: true }), out('tunnels', 'Tunnels', 'Túneles')],
        auto: () => ({ tunnels: `Tunnel 1: ${R.ipPub()} UP · Tunnel 2: ${R.ipPub()} UP` }),
        status: { initial: 'available', via: 'pending', delay: 6000 },
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:vpn-connection/${c.id}`,
        estimate: (d, c) => hourly(0.05) * regionFactor(c?.region),
      },
      {
        id: 'flowlogs', label: L('Flow logs', 'Registros de flujo'), singular: L('flow log', 'registro de flujo'), idPrefix: 'fl', freeName: true, cliList: 'describe-flow-logs',
        fields: [ref('vpc', 'VPC', 'VPC', 'vpc.vpcs', { req: true, col: true, onDelete: 'cascade' }), sel('traffic', 'Filter', 'Filtro', ['ALL', 'ACCEPT', 'REJECT'], { col: true }), sel('destination', 'Destination', 'Destino', ['CloudWatch Logs', 'S3', 'Kinesis Data Firehose'], { col: true }), txt('log_group', 'Destination log group / bucket', 'Grupo de registros / bucket', { def: '/aws/vpc/flowlogs' })],
        outputs: [out('id', 'Flow log ID', 'ID', { col: true, mono: true })],
        arn: (c) => `arn:aws:ec2:${c.region}:${c.account}:vpc-flow-log/${c.id}`,
        estimate: () => 5,
      },
    ],
  },
  // ------------------------------------------------------------ ELB
  {
    id: 'elb', cat: 'networking', icon: 'balance', cli: 'elbv2', label: L('Elastic Load Balancing'), short: 'ELB', desc: L('Application, Network and Gateway Load Balancers', 'Balanceadores de carga de aplicación, red y puerta de enlace'),
    types: [
      {
        id: 'loadbalancers', label: L('Load balancers', 'Balanceadores de carga'), singular: L('load balancer', 'balanceador de carga'), cliList: 'describe-load-balancers', namePattern: '^(?!internal-)[a-zA-Z0-9](?!.*--)[a-zA-Z0-9-]{0,30}[a-zA-Z0-9]$', createLabel: L('Create load balancer', 'Crear balanceador de carga'),
        fields: [sel('lb_type', 'Load balancer type', 'Tipo de balanceador', ['application', 'network', 'gateway'], { col: true, imm: true }), sel('scheme', 'Scheme', 'Esquema', ['internet-facing', 'internal'], { col: true, imm: true }),
          sel('ip_type', 'IP address type', 'Tipo de dirección IP', ['ipv4', 'dualstack']), vpcRef({ sec: 'net', col: false }), list('subnets', 'Subnets (one per AZ)', 'Subredes (una por AZ)', { refList: 'vpc.subnets',  req: true, sec: 'net' }), list('security_groups', 'Security groups', 'Grupos de seguridad', { refList: 'vpc.securitygroups',  sec: 'net', showIf: ['lb_type', 'application'] }),
          ref('waf_acl', 'AWS WAF web ACL', 'ACL web de AWS WAF', 'waf.webacls', { allowNone: true, onDelete: 'null', showIf: ['lb_type', 'application'] }), bool('deletion_protection', 'Deletion protection', 'Protección contra eliminación', false, { sec: 'adv' }), bool('access_logs', 'Access logs to S3', 'Registros de acceso en S3', false, { sec: 'adv' }), TAGS()],
        outputs: [out('dns_name', 'DNS name', 'Nombre DNS', { col: true, mono: true })],
        auto: (d, c) => ({ dns_name: d.lb_type === 'network' ? `${d.__name}-${R.hex(16)}.elb.${c.region}.amazonaws.com` : `${d.scheme === 'internal' ? 'internal-' : ''}${d.__name}-${R.int(100000000, 999999999)}.${c.region}.elb.amazonaws.com` }),
        status: { initial: 'active', via: 'provisioning', delay: 5000 },
        protect: 'deletion_protection',
        arn: (c) => `arn:aws:elasticloadbalancing:${c.region}:${c.account}:loadbalancer/${c.d.lb_type === 'network' ? 'net' : c.d.lb_type === 'gateway' ? 'gwy' : 'app'}/${c.name}/${R.hex(16)}`,
        estimate: (d, c) => (hourly(d.lb_type === 'gateway' ? 0.0125 : 0.0225) + 15) * regionFactor(c?.region),
      },
      {
        id: 'targetgroups', label: L('Target groups', 'Grupos de destino'), singular: L('target group', 'grupo de destino'), cliList: 'describe-target-groups', namePattern: '^[a-zA-Z0-9](?!.*--)[a-zA-Z0-9-]{0,30}[a-zA-Z0-9]$',
        fields: [sel('target_type', 'Target type', 'Tipo de destino', ['instance', 'ip', 'lambda', 'alb'], { col: true, imm: true }), sel('protocol', 'Protocol', 'Protocolo', ['HTTP', 'HTTPS', 'TCP', 'TLS', 'UDP', 'GENEVE'], { col: true, imm: true }), num('port', 'Port', 'Puerto', 80, { min: 1, max: 65535, col: true, imm: true }),
          vpcRef({ col: false }), txt('health_path', 'Health check path', 'Ruta de comprobación de estado', { def: '/' }), list('targets', 'Registered targets', 'Destinos registrados', { col: true })],
        outputs: [out('healthy', 'Healthy targets', 'Destinos en buen estado')],
        derive: (d) => ({ healthy: `${(d.targets || []).length}/${(d.targets || []).length}` }),
        arn: (c) => `arn:aws:elasticloadbalancing:${c.region}:${c.account}:targetgroup/${c.name}/${R.hex(16)}`,
      },
      {
        id: 'listeners', label: L('Listeners', 'Agentes de escucha'), singular: L('listener', 'agente de escucha'), cliList: 'describe-listeners', nameLabel: L('Protocol:Port', 'Protocolo:Puerto'), namePattern: '^(HTTP|HTTPS|TCP|TLS|UDP|TCP_UDP):\\d{1,5}$', nameHelp: L('e.g. HTTPS:443', 'p. ej. HTTPS:443'),
        fields: [ref('load_balancer', 'Load balancer', 'Balanceador de carga', 'elb.loadbalancers', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('default_action', 'Default action', 'Acción predeterminada', ['forward', 'redirect to HTTPS', 'fixed-response 404'], { col: true }),
          ref('target_group', 'Target group', 'Grupo de destino', 'elb.targetgroups', { allowNone: true, onDelete: 'restrict' }), ref('certificate', 'ACM certificate', 'Certificado de ACM', 'acm.certificates', { allowNone: true, onDelete: 'restrict' }), sel('ssl_policy', 'Security policy', 'Política de seguridad', ['ELBSecurityPolicy-TLS13-1-2-2021-06', 'ELBSecurityPolicy-TLS13-1-3-2021-06', 'ELBSecurityPolicy-2016-08']), list('rules', 'Rules (condition → action)', 'Reglas (condición → acción)')],
        scope: (d) => d.load_balancer,
        arn: (c) => `arn:aws:elasticloadbalancing:${c.region}:${c.account}:listener/app/${c.d.load_balancer}/${R.hex(16)}/${R.hex(16)}`,
      },
    ],
  },
  // ------------------------------------------------------------ Route 53
  {
    id: 'route53', cat: 'networking', icon: 'dns', cli: 'route53', global: true, label: L('Route 53'), desc: L('Scalable DNS and domain name registration', 'DNS escalable y registro de dominios'),
    types: [
      {
        id: 'zones', label: L('Hosted zones', 'Zonas alojadas'), singular: L('hosted zone', 'zona alojada'), cliList: 'list-hosted-zones', nameLabel: L('Domain name', 'Nombre de dominio'), namePattern: '^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,}\\.?$',
        fields: [sel('zone_type', 'Type', 'Tipo', ['Public hosted zone', 'Private hosted zone'], { col: true, imm: true }), ref('vpc', 'VPC (private zones)', 'VPC (zonas privadas)', 'vpc.vpcs', { allowNone: true, onDelete: 'null', showIf: ['zone_type', 'Private hosted zone'], anyRegion: true }), DESC(), bool('dnssec', 'DNSSEC signing', 'Firma DNSSEC', false), TAGS()],
        outputs: [out('id', 'Hosted zone ID', 'ID de zona', { col: true, mono: true }), out('name_servers', 'Name servers', 'Servidores de nombres')],
        genId: () => `Z${R.up(13)}`,
        auto: () => ({ name_servers: [`ns-${R.int(100, 2000)}.awsdns-${R.int(10, 63)}.org`, `ns-${R.int(100, 2000)}.awsdns-${R.int(10, 63)}.co.uk`, `ns-${R.int(100, 999)}.awsdns-${R.int(10, 63)}.com`, `ns-${R.int(100, 999)}.awsdns-${R.int(10, 63)}.net`] }),
        arn: (c) => `arn:aws:route53:::hostedzone/${c.id}`,
        estimate: () => 0.5,
      },
      {
        id: 'records', label: L('Records', 'Registros'), singular: L('record', 'registro'), cliList: 'list-resource-record-sets', nameLabel: L('Record name', 'Nombre del registro'), namePattern: '^(\\*\\.)?([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9])?\\.)*[a-z]{2,}\\.?$',
        fields: [ref('zone', 'Hosted zone', 'Zona alojada', 'route53.zones', { req: true, imm: true, col: true, onDelete: 'restrict', parent: true }), sel('record_type', 'Record type', 'Tipo de registro', ['A', 'AAAA', 'CNAME', 'TXT', 'MX', 'NS', 'CAA', 'SRV'], { col: true }),
          bool('alias', 'Alias', 'Alias', false), txt('value', 'Value / alias target', 'Valor / destino del alias', { req: true, col: true }), num('ttl', 'TTL (seconds)', 'TTL (segundos)', 300, { min: 0, max: 2147483647, showIf: ['alias', false] }),
          sel('routing', 'Routing policy', 'Política de enrutamiento', ['Simple', 'Weighted', 'Latency', 'Failover', 'Geolocation', 'Multivalue answer', 'IP-based'], { col: true }),
          txt('set_id', 'Record ID (set identifier)', 'ID del registro (identificador)', { showIf: ['routing', 'Weighted', 'Latency', 'Failover', 'Geolocation', 'Multivalue answer', 'IP-based'] }),
          num('weight', 'Weight', 'Peso', 100, { min: 0, max: 255, showIf: ['routing', 'Weighted'] }), sel('latency_region', 'Region', 'Región', REGION_CODES, { showIf: ['routing', 'Latency'] }),
          sel('failover', 'Failover record type', 'Tipo de conmutación', ['PRIMARY', 'SECONDARY'], { showIf: ['routing', 'Failover'] }), ref('health_check', 'Health check', 'Comprobación de estado', 'route53.healthchecks', { allowNone: true, onDelete: 'null' })],
        scope: (d) => `${d.zone}/${d.record_type}/${d.set_id || ''}`,
      },
      {
        id: 'healthchecks', label: L('Health checks', 'Comprobaciones de estado'), singular: L('health check', 'comprobación de estado'), cliList: 'list-health-checks', namePattern: '^[\\w .:/-]{1,64}$',
        fields: [sel('protocol', 'Protocol', 'Protocolo', ['HTTPS', 'HTTP', 'TCP'], { col: true }), txt('domain', 'Domain name', 'Nombre de dominio', { req: true, col: true }), num('port', 'Port', 'Puerto', 443, { min: 1, max: 65535 }), txt('path', 'Path', 'Ruta', { def: '/healthz' }),
          sel('interval', 'Request interval', 'Intervalo', ['30', '10']), num('failure_threshold', 'Failure threshold', 'Umbral de errores', 3, { min: 1, max: 10 }), bool('latency_graphs', 'Latency graphs', 'Gráficos de latencia', true)],
        outputs: [out('id', 'Health check ID', 'ID', { mono: true })],
        genId: () => R.uuid(),
        status: { initial: 'Healthy', via: 'Unknown', delay: 4000 },
        arn: (c) => `arn:aws:route53:::healthcheck/${c.id}`,
        estimate: (d) => (d.protocol === 'HTTPS' ? 1.0 : 0.75) + (d.interval === '10' ? 1 : 0),
      },
    ],
  },
  // ------------------------------------------------------------ CloudFront
  {
    id: 'cloudfront', cat: 'networking', icon: 'language', cli: 'cloudfront', global: true, label: L('CloudFront'), desc: L('Global content delivery network', 'Red global de entrega de contenido'),
    types: [{
      id: 'distributions', label: L('Distributions', 'Distribuciones'), singular: L('distribution', 'distribución'), cliList: 'list-distributions', freeName: true, nameLabel: L('Description', 'Descripción'),
      fields: [txt('origin', 'Origin domain', 'Dominio de origen', { req: true, col: true, def: 'my-bucket.s3.amazonaws.com' }), list('aliases', 'Alternate domain names (CNAMEs)', 'Nombres de dominio alternativos (CNAME)'), ref('certificate', 'Custom SSL certificate (us-east-1)', 'Certificado SSL (us-east-1)', 'acm.certificates', { allowNone: true, onDelete: 'restrict', anyRegion: true }),
        sel('price_class', 'Price class', 'Clase de precio', ['PriceClass_All', 'PriceClass_200', 'PriceClass_100'], { col: true }), sel('viewer_protocol', 'Viewer protocol policy', 'Política de protocolo', ['Redirect HTTP to HTTPS', 'HTTPS only', 'HTTP and HTTPS']), ref('waf_acl', 'AWS WAF (CLOUDFRONT scope)', 'AWS WAF (ámbito CLOUDFRONT)', 'waf.webacls', { allowNone: true, onDelete: 'null', anyRegion: true }), TAGS()],
      outputs: [out('id', 'ID', 'ID', { col: true, mono: true }), out('domain', 'Domain name', 'Nombre de dominio', { col: true, mono: true })],
      genId: () => `E${R.up(13)}`,
      auto: () => ({ domain: `d${R.low(13)}.cloudfront.net` }),
      status: { initial: 'Deployed', via: 'In Progress', delay: 8000 },
      actions: [{ id: 'invalidate', label: L('Create invalidation', 'Crear invalidación'), icon: 'refresh', params: [txt('paths', 'Object paths', 'Rutas de objetos', { def: '/*' })], via: 'In Progress', to: 'Deployed', delay: 4000 }],
      arn: (c) => `arn:aws:cloudfront::${c.account}:distribution/${c.id}`,
      estimate: (d) => ({ PriceClass_All: 85, PriceClass_200: 75, PriceClass_100: 60 }[d.price_class] || 70),
    }],
  },
  // ------------------------------------------------------------ API Gateway
  {
    id: 'apigateway', cat: 'networking', icon: 'api', cli: 'apigatewayv2', label: L('API Gateway'), desc: L('Build, deploy and manage APIs', 'Crea, implementa y administra API'),
    types: [
      {
        id: 'apis', label: L('APIs', 'API'), singular: L('API', 'API'), cliList: 'get-apis', namePattern: '^[\\w .-]{1,128}$', createLabel: L('Create API', 'Crear API'),
        fields: [sel('protocol', 'API type', 'Tipo de API', ['HTTP', 'REST', 'WEBSOCKET'], { col: true, imm: true }), sel('endpoint_type', 'Endpoint type', 'Tipo de punto de enlace', ['Regional', 'Edge-optimized', 'Private'], { col: true }),
          bool('cors', 'Configure CORS', 'Configurar CORS', true), list('cors_origins', 'Allowed origins', 'Orígenes permitidos', { def: ['https://app.example.com'], showIf: ['cors', true] }), bool('disable_default_endpoint', 'Disable default endpoint', 'Deshabilitar punto de enlace predeterminado', false), DESC(), TAGS()],
        outputs: [out('id', 'API ID', 'ID de API', { col: true, mono: true }), out('endpoint', 'Invoke URL', 'URL de invocación', { link: true, mono: true })],
        genId: () => R.low(10),
        auto: (d, c) => ({ endpoint: `https://${c.id}.execute-api.${c.region}.amazonaws.com` }),
        arn: (c) => `arn:aws:apigateway:${c.region}::/apis/${c.id}`,
        estimate: (d) => (d.protocol === 'REST' ? 3.5 : 1.0) * 5,
      },
      {
        id: 'authorizers', label: L('Authorizers', 'Autorizadores'), singular: L('authorizer', 'autorizador'), cliList: 'get-authorizers', namePattern: '^[\\w.-]{1,128}$',
        fields: [ref('api', 'API', 'API', 'apigateway.apis', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('authorizer_type', 'Authorizer type', 'Tipo de autorizador', ['JWT', 'Lambda (REQUEST)', 'Cognito user pool', 'IAM'], { col: true }),
          txt('identity_source', 'Identity source', 'Origen de identidad', { def: '$request.header.Authorization' }), txt('issuer', 'Issuer URL', 'URL del emisor', { showIf: ['authorizer_type', 'JWT'], help: L('e.g. https://cognito-idp.eu-west-1.amazonaws.com/eu-west-1_AbCdEf', 'p. ej. https://cognito-idp.eu-west-1.amazonaws.com/eu-west-1_AbCdEf') }),
          list('audience', 'Audience', 'Audiencia', { showIf: ['authorizer_type', 'JWT'] }), ref('lambda', 'Lambda function', 'Función Lambda', 'lambda.functions', { allowNone: true, onDelete: 'null', showIf: ['authorizer_type', 'Lambda (REQUEST)'] }),
          ref('user_pool', 'Cognito user pool', 'Grupo de usuarios de Cognito', 'cognito.userpools', { allowNone: true, onDelete: 'null', showIf: ['authorizer_type', 'Cognito user pool'] }), list('scopes', 'Authorization scopes', 'Ámbitos de autorización')],
        outputs: [out('id', 'Authorizer ID', 'ID', { mono: true })],
        genId: () => R.low(6),
        scope: (d) => d.api,
      },
      {
        id: 'routes', label: L('Routes', 'Rutas'), singular: L('route', 'ruta'), cliList: 'get-routes', nameLabel: L('Route key', 'Clave de ruta'), namePattern: '^(\\$default|(ANY|GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS) /[\\w{}+/.-]*)$', nameHelp: L('e.g. GET /orders/{id} or $default', 'p. ej. GET /orders/{id} o $default'),
        fields: [ref('api', 'API', 'API', 'apigateway.apis', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('integration', 'Integration', 'Integración', ['Lambda function', 'HTTP URI', 'Private (VPC link / NLB)', 'Step Functions StartExecution', 'SQS SendMessage', 'Mock'], { col: true }),
          ref('lambda', 'Lambda function', 'Función Lambda', 'lambda.functions', { allowNone: true, onDelete: 'restrict', showIf: ['integration', 'Lambda function'] }), txt('target', 'Target (URI / ARN)', 'Destino (URI / ARN)', { showIf: ['integration', 'HTTP URI', 'Private (VPC link / NLB)', 'Step Functions StartExecution', 'SQS SendMessage'] }),
          ref('authorizer', 'Authorizer', 'Autorizador', 'apigateway.authorizers', { allowNone: true, onDelete: 'null', col: true }), num('throttle_rate', 'Throttling rate (req/s)', 'Limitación (sol./s)', 1000, { min: 0 })],
        scope: (d) => d.api,
      },
      {
        id: 'stages', label: L('Stages', 'Etapas'), singular: L('stage', 'etapa'), cliList: 'get-stages', namePattern: '^(\\$default|[\\w-]{1,128})$',
        fields: [ref('api', 'API', 'API', 'apigateway.apis', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), bool('auto_deploy', 'Automatic deployment', 'Implementación automática', true, { col: true }), num('rate_limit', 'Default route throttling (req/s)', 'Limitación predeterminada (sol./s)', 10000, { min: 0 }), num('burst_limit', 'Burst limit', 'Límite de ráfaga', 5000, { min: 0 }),
          bool('access_logs', 'Access logging (CloudWatch)', 'Registro de acceso (CloudWatch)', true), fld('variables', 'Stage variables', 'Variables de etapa', 'kv', { def: {} })],
        outputs: [out('deployment', 'Last deployment', 'Última implementación', { col: true })],
        derive: () => ({ deployment: R.low(6) }),
        scope: (d) => d.api,
        actions: [{ id: 'deploy', label: L('Deploy', 'Implementar'), icon: 'rocket_launch', set: {}, inc: 'deployments' }],
      },
      {
        id: 'domains', label: L('Custom domain names', 'Nombres de dominio personalizados'), singular: L('custom domain name', 'nombre de dominio personalizado'), cliList: 'get-domain-names', namePattern: '^([a-z0-9-]+\\.)+[a-z]{2,}$',
        fields: [ref('certificate', 'ACM certificate', 'Certificado de ACM', 'acm.certificates', { req: true, onDelete: 'restrict', col: true }), sel('endpoint_type', 'Endpoint type', 'Tipo de punto de enlace', ['Regional', 'Edge-optimized']), sel('tls', 'Minimum TLS version', 'Versión mínima de TLS', ['TLS 1.2', 'TLS 1.3']), bool('mtls', 'Mutual TLS authentication', 'Autenticación TLS mutua', false), list('mappings', 'API mappings (api:stage:path)', 'Asignaciones de API (api:etapa:ruta)', { col: true })],
        outputs: [out('target_domain', 'API Gateway domain name', 'Nombre de dominio de API Gateway', { mono: true })],
        auto: (d, c) => ({ target_domain: `d-${R.low(10)}.execute-api.${c.region}.amazonaws.com` }),
      },
    ],
  },
  // ------------------------------------------------------------ Direct Connect
  {
    id: 'directconnect', cat: 'networking', icon: 'router', cli: 'directconnect', label: L('Direct Connect'), desc: L('Dedicated network connection to AWS', 'Conexión de red dedicada a AWS'),
    types: [{
      id: 'connections', label: L('Connections', 'Conexiones'), singular: L('connection', 'conexión'), cliList: 'describe-connections', idPrefix: 'dxcon', namePattern: '^[\\w .-]{1,100}$',
      fields: [sel('location', 'Location', 'Ubicación', ['Equinix MD2, Madrid', 'Interxion MAD2, Madrid', 'Equinix FR5, Frankfurt', 'Digital Realty DUB1, Dublin', 'Equinix DC2, Ashburn'], { col: true }), sel('bandwidth', 'Port speed', 'Velocidad del puerto', ['1Gbps', '10Gbps', '100Gbps', '500Mbps'], { col: true }), txt('provider', 'Service provider', 'Proveedor', { def: 'Resold by partner' }), list('vifs', 'Virtual interfaces', 'Interfaces virtuales')],
      outputs: [out('id', 'Connection ID', 'ID de conexión', { col: true, mono: true })],
      status: { initial: 'available', via: 'ordering', delay: 6000 },
      arn: (c) => `arn:aws:directconnect:${c.region}:${c.account}:dxcon/${c.id}`,
      estimate: (d) => ({ '500Mbps': 0.12, '1Gbps': 0.3, '10Gbps': 2.25, '100Gbps': 22.5 }[d.bandwidth] || 0.3) * 730,
    }],
  },
  // ------------------------------------------------------------ IAM
  {
    id: 'iam', cat: 'security', icon: 'admin_panel_settings', cli: 'iam', global: true, label: L('IAM'), desc: L('Manage access to AWS resources', 'Administra el acceso a los recursos de AWS'),
    types: [
      {
        id: 'users', label: L('Users', 'Usuarios'), singular: L('user', 'usuario'), cliList: 'list-users', namePattern: '^[\\w+=,.@-]{1,64}$', createLabel: L('Create user', 'Crear usuario'),
        fields: [bool('console_access', 'Provide access to the AWS Management Console', 'Acceso a la consola de administración', false, { col: true }), list('groups', 'User groups', 'Grupos de usuarios', { col: true }), multi('policies', 'Attached managed policies', 'Políticas administradas adjuntas', AWS_MANAGED_POLICIES), list('customer_policies', 'Customer managed policies', 'Políticas administradas por el cliente'),
          bool('mfa', 'MFA device assigned', 'Dispositivo MFA asignado', false, { col: true }), txt('path', 'Path', 'Ruta', { def: '/' }), TAGS()],
        outputs: [out('id', 'User ID', 'ID de usuario', { mono: true }), out('last_activity', 'Last activity', 'Última actividad', { col: true })],
        genId: () => `AIDA${R.up(17)}`,
        auto: () => ({ last_activity: 'None' }),
        arn: (c) => `arn:aws:iam::${c.account}:user${c.d.path && c.d.path !== '/' ? c.d.path.replace(/\/?$/, '/') : '/'}${c.name}`,
      },
      {
        id: 'groups', label: L('User groups', 'Grupos de usuarios'), singular: L('user group', 'grupo de usuarios'), cliList: 'list-groups', namePattern: '^[\\w+=,.@-]{1,128}$',
        fields: [multi('policies', 'Attached managed policies', 'Políticas administradas adjuntas', AWS_MANAGED_POLICIES, { col: true }), list('customer_policies', 'Customer managed policies', 'Políticas administradas por el cliente')],
        outputs: [out('id', 'Group ID', 'ID de grupo', { mono: true })],
        genId: () => `AGPA${R.up(17)}`,
        arn: (c) => `arn:aws:iam::${c.account}:group/${c.name}`,
      },
      {
        id: 'roles', label: L('Roles', 'Roles'), singular: L('role', 'rol'), cliList: 'list-roles', namePattern: '^[\\w+=,.@-]{1,64}$', createLabel: L('Create role', 'Crear rol'),
        fields: [
          sel('trusted_entity', 'Trusted entity type', 'Tipo de entidad de confianza', ['AWS service', 'AWS account', 'Web identity', 'SAML 2.0 federation', 'Custom trust policy'], { col: true }),
          sel('service', 'Service or use case', 'Servicio o caso de uso', SERVICE_PRINCIPALS, { showIf: ['trusted_entity', 'AWS service'] }),
          txt('trusted_account', 'Account ID', 'ID de cuenta', { pattern: '^\\d{12}$', showIf: ['trusted_entity', 'AWS account'] }),
          ref('oidc_provider', 'Identity provider (OIDC)', 'Proveedor de identidad (OIDC)', 'iam.oidc', { allowNone: true, onDelete: 'restrict', showIf: ['trusted_entity', 'Web identity'] }),
          txt('oidc_sub', 'Subject (sub) condition', 'Condición del sujeto (sub)', { showIf: ['trusted_entity', 'Web identity'], help: L('IRSA: system:serviceaccount:<namespace>:<serviceaccount> · GitHub: repo:org/repo:ref:refs/heads/main', 'IRSA: system:serviceaccount:<espacio>:<cuenta> · GitHub: repo:org/repo:ref:refs/heads/main') }),
          code('custom_trust', 'Custom trust policy', 'Política de confianza personalizada', { json: true, showIf: ['trusted_entity', 'Custom trust policy'], def: jsonPolicy([{ Effect: 'Allow', Principal: { Service: 'ec2.amazonaws.com' }, Action: 'sts:AssumeRole' }]) }),
          multi('policies', 'AWS managed policies', 'Políticas administradas por AWS', AWS_MANAGED_POLICIES), list('customer_policies', 'Customer managed policies', 'Políticas administradas por el cliente'),
          num('max_session', 'Maximum session duration (hours)', 'Duración máxima de sesión (horas)', 1, { min: 1, max: 12 }), txt('permissions_boundary', 'Permissions boundary', 'Límite de permisos'), DESC(), TAGS(),
        ],
        outputs: [out('id', 'Role ID', 'ID de rol', { mono: true }), out('trusted', 'Trusted entities', 'Entidades de confianza', { col: true }), out('assume_role_policy', 'Trust policy', 'Política de confianza', { code: true })],
        genId: () => `AROA${R.up(17)}`,
        arn: (c) => `arn:aws:iam::${c.account}:role/${c.name}`,
      },
      {
        id: 'policies', label: L('Policies', 'Políticas'), singular: L('policy', 'política'), cliList: 'list-policies', namePattern: '^[\\w+=,.@-]{1,128}$', createLabel: L('Create policy', 'Crear política'),
        fields: [code('document', 'Policy document (JSON)', 'Documento de política (JSON)', { req: true, json: true, def: jsonPolicy([{ Sid: 'ReadBuckets', Effect: 'Allow', Action: ['s3:GetObject', 's3:ListBucket'], Resource: ['arn:aws:s3:::my-bucket', 'arn:aws:s3:::my-bucket/*'] }]) }), DESC(), TAGS()],
        outputs: [out('id', 'Policy ID', 'ID de política', { mono: true }), out('default_version', 'Default version', 'Versión predeterminada', { col: true }), out('attachments', 'Attachments', 'Adjuntos', { col: true })],
        genId: () => `ANPA${R.up(17)}`,
        auto: () => ({ default_version: 'v1' }),
        arn: (c) => `arn:aws:iam::${c.account}:policy/${c.name}`,
      },
      {
        id: 'oidc', label: L('Identity providers', 'Proveedores de identidad'), singular: L('identity provider', 'proveedor de identidad'), cliList: 'list-open-id-connect-providers', nameLabel: L('Provider URL (without https://)', 'URL del proveedor (sin https://)'),
        namePattern: '^[a-z0-9.-]+\\.[a-z]{2,}(/[\\w./-]*)?$', nameHelp: L('e.g. oidc.eks.eu-west-1.amazonaws.com/id/ABC123… or token.actions.githubusercontent.com', 'p. ej. oidc.eks.eu-west-1.amazonaws.com/id/ABC123… o token.actions.githubusercontent.com'),
        fields: [sel('provider_type', 'Provider type', 'Tipo de proveedor', ['OpenID Connect', 'SAML'], { col: true, imm: true }), list('audiences', 'Audience', 'Audiencia', { def: ['sts.amazonaws.com'], col: true }), txt('thumbprint', 'Thumbprint', 'Huella digital', { def: '9e99a48a9960b14926bb7f3b02e22da2b0ab7280' }), TAGS()],
        arn: (c) => `arn:aws:iam::${c.account}:oidc-provider/${c.name}`,
      },
      {
        id: 'accesskeys', label: L('Access keys', 'Claves de acceso'), singular: L('access key', 'clave de acceso'), cliList: 'list-access-keys', autoName: true, nameLabel: L('Access key ID', 'ID de clave de acceso'),
        fields: [ref('user', 'User', 'Usuario', 'iam.users', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('use_case', 'Use case', 'Caso de uso', ['Command Line Interface (CLI)', 'Local code', 'Application running on AWS compute', 'Third-party service'])],
        outputs: [out('secret', 'Secret access key', 'Clave de acceso secreta', { secret: true }), out('last_used', 'Last used', 'Último uso', { col: true })],
        auto: () => ({ secret: R.up(20) + R.low(20), last_used: 'N/A' }),
        status: { initial: 'Active', via: 'Active' },
        actions: [{ id: 'deactivate', label: L('Deactivate', 'Desactivar'), icon: 'block', from: ['Active'], to: 'Inactive' }, { id: 'activate', label: L('Activate', 'Activar'), icon: 'check_circle', from: ['Inactive'], to: 'Active' }],
      },
    ],
  },
  // ------------------------------------------------------------ Cognito
  {
    id: 'cognito', cat: 'security', icon: 'fingerprint', cli: 'cognito-idp', label: L('Cognito'), desc: L('User sign-up, sign-in and JWT tokens', 'Registro e inicio de sesión de usuarios y tokens JWT'),
    types: [
      {
        id: 'userpools', label: L('User pools', 'Grupos de usuarios'), singular: L('user pool', 'grupo de usuarios'), cliList: 'list-user-pools', namePattern: '^[\\w\\s+=,.@-]{1,128}$',
        fields: [multi('sign_in', 'Sign-in identifiers', 'Identificadores de inicio de sesión', ['email', 'username', 'phone_number'], { def: ['email'] }), sel('mfa', 'MFA enforcement', 'Exigencia de MFA', ['Optional', 'Required', 'No MFA'], { col: true }),
          num('password_min', 'Password minimum length', 'Longitud mínima de contraseña', 12, { min: 6, max: 99 }), sel('feature_plan', 'Feature plan', 'Plan de funciones', ['Essentials', 'Lite', 'Plus'], { col: true }), num('users', 'Estimated users (MAU)', 'Usuarios estimados (MAU)', 1000, { min: 0 }), TAGS()],
        outputs: [out('id', 'User pool ID', 'ID del grupo', { col: true, mono: true }), out('issuer', 'Token signing key URL (issuer)', 'URL del emisor de tokens', { mono: true })],
        genId: (c) => `${c.region}_${'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'.split('').sort(() => Math.random() - 0.5).slice(0, 9).join('')}`,
        auto: (d, c) => ({ issuer: `https://cognito-idp.${c.region}.amazonaws.com/${c.id}` }),
        arn: (c) => `arn:aws:cognito-idp:${c.region}:${c.account}:userpool/${c.id}`,
        estimate: (d) => Math.max(0, (d.users || 0) - 10000) * 0.015,
      },
      {
        id: 'appclients', label: L('App clients', 'Clientes de aplicación'), singular: L('app client', 'cliente de aplicación'), cliList: 'list-user-pool-clients', namePattern: '^[\\w\\s+=,.@-]{1,128}$',
        fields: [ref('user_pool', 'User pool', 'Grupo de usuarios', 'cognito.userpools', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('client_type', 'App type', 'Tipo de aplicación', ['Single-page application', 'Traditional web app (secret)', 'Machine-to-machine (client credentials)', 'Mobile app'], { col: true }),
          list('oauth_scopes', 'OAuth scopes', 'Ámbitos OAuth', { def: ['openid', 'email'] }), list('callback_urls', 'Callback URLs', 'URL de devolución'), num('access_token_minutes', 'Access token expiration (min)', 'Caducidad del token de acceso (min)', 60, { min: 5, max: 1440 })],
        outputs: [out('id', 'Client ID', 'ID de cliente', { col: true, mono: true })],
        genId: () => R.low(26),
        scope: (d) => d.user_pool,
      },
    ],
  },
  // ------------------------------------------------------------ ACM
  {
    id: 'acm', cat: 'security', icon: 'verified_user', cli: 'acm', label: L('Certificate Manager'), short: 'ACM', desc: L('Provision and manage SSL/TLS certificates', 'Aprovisiona y administra certificados SSL/TLS'),
    types: [{
      id: 'certificates', label: L('Certificates', 'Certificados'), singular: L('certificate', 'certificado'), cliList: 'list-certificates', nameLabel: L('Fully qualified domain name', 'Nombre de dominio completo'), namePattern: '^(\\*\\.)?([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,}$', createLabel: L('Request certificate', 'Solicitar certificado'),
      fields: [sel('cert_type', 'Certificate type', 'Tipo de certificado', ['Amazon issued (public)', 'Private (AWS Private CA)', 'Imported'], { col: true, imm: true }), list('sans', 'Additional names (SAN)', 'Nombres adicionales (SAN)', { imm: true }),
        sel('validation', 'Validation method', 'Método de validación', ['DNS validation', 'Email validation'], { imm: true, col: true }), sel('key_algorithm', 'Key algorithm', 'Algoritmo de clave', ['RSA 2048', 'ECDSA P 256', 'ECDSA P 384'], { imm: true }), bool('export', 'Allow export', 'Permitir exportación', false), TAGS()],
      outputs: [out('id', 'Certificate ID', 'ID de certificado', { mono: true }), out('validation_record', 'CNAME for DNS validation', 'CNAME para validación DNS', { mono: true }), out('not_after', 'Expires', 'Caduca', { col: true }), out('in_use', 'In use', 'En uso', { col: true })],
      genId: () => R.uuid(),
      auto: (d) => ({ validation_record: `_${R.hex(32)}.${String(d.__name).replace(/^\*\./, '')}. CNAME _${R.hex(32)}.xlfgrmvvlj.acm-validations.aws.`, not_after: new Date(Date.now() + 395 * 864e5).toISOString().slice(0, 10), in_use: 'No' }),
      status: { initial: 'ISSUED', via: 'PENDING_VALIDATION', delay: 9000 },
      actions: [{ id: 'renew', label: L('Renew now', 'Renovar ahora'), icon: 'autorenew', from: ['ISSUED', 'EXPIRED'], via: 'PENDING_VALIDATION', to: 'ISSUED', delay: 4000 }],
      arn: (c) => `arn:aws:acm:${c.region}:${c.account}:certificate/${c.id}`,
      estimate: (d) => (d.cert_type === 'Private (AWS Private CA)' ? 0.75 : 0),
    }],
  },
  // ------------------------------------------------------------ KMS
  {
    id: 'kms', cat: 'security', icon: 'key', cli: 'kms', label: L('Key Management Service'), short: 'KMS', desc: L('Create and control encryption keys', 'Crea y controla claves de cifrado'),
    types: [{
      id: 'keys', label: L('Customer managed keys', 'Claves administradas por el cliente'), singular: L('KMS key', 'clave de KMS'), cliList: 'list-keys', nameLabel: L('Alias', 'Alias'), namePattern: '^alias/[a-zA-Z0-9/_-]{1,250}$', nameHelp: L('e.g. alias/app-data', 'p. ej. alias/app-data'),
      fields: [sel('key_type', 'Key type', 'Tipo de clave', ['Symmetric', 'Asymmetric', 'HMAC'], { col: true, imm: true }), sel('key_usage', 'Key usage', 'Uso de la clave', ['ENCRYPT_DECRYPT', 'SIGN_VERIFY', 'GENERATE_VERIFY_MAC'], { imm: true }), bool('multi_region', 'Multi-Region key', 'Clave multirregión', false, { imm: true }),
        bool('rotation', 'Automatic key rotation (yearly)', 'Rotación automática (anual)', true, { col: true }), list('admins', 'Key administrators', 'Administradores de la clave'), list('users', 'Key users', 'Usuarios de la clave'), DESC(), TAGS()],
      outputs: [out('id', 'Key ID', 'ID de clave', { col: true, mono: true })],
      genId: () => (R.int(0, 9) > 7 ? 'mrk-' + R.hex(32) : R.uuid()),
      status: { initial: 'Enabled', via: 'Creating', delay: 1500 },
      actions: [A.enable(), A.disable(), { id: 'schedule-deletion', label: L('Schedule key deletion', 'Programar eliminación'), icon: 'delete', from: ['Enabled', 'Disabled'], to: 'PendingDeletion', danger: true, params: [num('days', 'Waiting period (days)', 'Período de espera (días)', 30, { min: 7, max: 30 })] }, { id: 'cancel-deletion', label: L('Cancel key deletion', 'Cancelar eliminación'), icon: 'replay', from: ['PendingDeletion'], to: 'Disabled' }],
      arn: (c) => `arn:aws:kms:${c.region}:${c.account}:key/${c.id}`,
      estimate: () => 1,
    }],
  },
  // ------------------------------------------------------------ Secrets Manager
  {
    id: 'secretsmanager', cat: 'security', icon: 'password', cli: 'secretsmanager', label: L('Secrets Manager'), desc: L('Easily rotate, manage and retrieve secrets', 'Rota, administra y recupera secretos fácilmente'),
    types: [{
      id: 'secrets', label: L('Secrets', 'Secretos'), singular: L('secret', 'secreto'), cliList: 'list-secrets', namePattern: '^[\\w/+=.@-]{1,512}$', createLabel: L('Store a new secret', 'Almacenar un secreto nuevo'),
      fields: [sel('secret_type', 'Secret type', 'Tipo de secreto', ['Other type of secret', 'Credentials for Amazon RDS database', 'Credentials for Amazon DocumentDB', 'Credentials for Amazon Redshift'], { col: true }), pass('value', 'Secret value', 'Valor del secreto', { req: true }),
        ref('kms_key', 'Encryption key', 'Clave de cifrado', 'kms.keys', { allowNone: true, onDelete: 'restrict' }), bool('rotation', 'Automatic rotation', 'Rotación automática', false, { col: true }), num('rotation_days', 'Rotation schedule (days)', 'Programación de rotación (días)', 30, { min: 1, max: 1000, showIf: ['rotation', true] }),
        ref('rotation_lambda', 'Rotation function', 'Función de rotación', 'lambda.functions', { allowNone: true, onDelete: 'null', showIf: ['rotation', true] }), list('replica_regions', 'Replicate to Regions', 'Replicar en regiones'), DESC(), TAGS()],
      outputs: [out('version', 'Current version (AWSCURRENT)', 'Versión actual (AWSCURRENT)'), out('last_rotated', 'Last rotated', 'Última rotación', { col: true })],
      auto: () => ({ version: R.uuid(), last_rotated: '—' }),
      actions: [{ id: 'rotate', label: L('Rotate secret immediately', 'Rotar el secreto ahora'), icon: 'autorenew', inc: 'rotations' }],
      arn: (c) => `arn:aws:secretsmanager:${c.region}:${c.account}:secret:${c.name}-${R.low(6)}`,
      estimate: (d) => 0.4 * (1 + (d.replica_regions || []).length),
    }],
  },
  // ------------------------------------------------------------ WAF
  {
    id: 'waf', cat: 'security', icon: 'shield', cli: 'wafv2', label: L('WAF & Shield'), short: 'WAF', desc: L('Protect web applications from common exploits', 'Protege aplicaciones web frente a ataques comunes'),
    types: [
      {
        id: 'webacls', label: L('Web ACLs', 'ACL web'), singular: L('web ACL', 'ACL web'), cliList: 'list-web-acls', namePattern: '^[\\w-]{1,128}$',
        fields: [sel('scope', 'Resource type', 'Tipo de recurso', ['REGIONAL', 'CLOUDFRONT'], { col: true, imm: true }), sel('default_action', 'Default action', 'Acción predeterminada', ['Allow', 'Block'], { col: true }),
          multi('managed_rules', 'AWS managed rule groups', 'Grupos de reglas administrados por AWS', ['AWSManagedRulesCommonRuleSet', 'AWSManagedRulesKnownBadInputsRuleSet', 'AWSManagedRulesSQLiRuleSet', 'AWSManagedRulesLinuxRuleSet', 'AWSManagedRulesAmazonIpReputationList', 'AWSManagedRulesBotControlRuleSet', 'AWSManagedRulesATPRuleSet'], { def: ['AWSManagedRulesCommonRuleSet'] }),
          num('rate_limit', 'Rate-based rule (requests / 5 min / IP)', 'Regla basada en frecuencia (sol./5 min/IP)', 2000, { min: 0 }), list('ip_sets', 'Blocked IP sets', 'Conjuntos de IP bloqueados'), list('geo_block', 'Blocked countries', 'Países bloqueados'), bool('logging', 'Logging', 'Registro', true), TAGS()],
        outputs: [out('id', 'ID', 'ID', { mono: true }), out('wcu', 'Capacity (WCU)', 'Capacidad (WCU)', { col: true })],
        genId: () => R.uuid(),
        derive: (d) => ({ wcu: (d.managed_rules || []).length * 200 + (d.rate_limit ? 2 : 0) + (d.ip_sets || []).length + (d.geo_block || []).length }),
        arn: (c) => `arn:aws:wafv2:${c.d.scope === 'CLOUDFRONT' ? 'us-east-1' : c.region}:${c.account}:${c.d.scope === 'CLOUDFRONT' ? 'global' : 'regional'}/webacl/${c.name}/${c.id}`,
        estimate: (d) => 5 + (d.managed_rules || []).length + (d.managed_rules || []).includes('AWSManagedRulesBotControlRuleSet') * 10,
      },
      {
        id: 'ipsets', label: L('IP sets', 'Conjuntos de IP'), singular: L('IP set', 'conjunto de IP'), cliList: 'list-ip-sets', namePattern: '^[\\w-]{1,128}$',
        fields: [sel('ip_version', 'IP version', 'Versión de IP', ['IPV4', 'IPV6'], { col: true }), list('addresses', 'IP addresses (CIDR)', 'Direcciones IP (CIDR)', { col: true }), DESC()],
        genId: () => R.uuid(),
        arn: (c) => `arn:aws:wafv2:${c.region}:${c.account}:regional/ipset/${c.name}/${c.id}`,
      },
    ],
  },
  // ------------------------------------------------------------ Shield
  {
    id: 'shield', cat: 'security', icon: 'security', cli: 'shield', global: true, label: L('Shield'), desc: L('DDoS protection', 'Protección frente a DDoS'),
    types: [{
      id: 'protections', label: L('Protected resources', 'Recursos protegidos'), singular: L('protection', 'protección'), cliList: 'list-protections', namePattern: '^[\\w .()-]{1,128}$',
      fields: [sel('resource_type', 'Resource type', 'Tipo de recurso', ['Application Load Balancer', 'Network Load Balancer', 'CloudFront distribution', 'Route 53 hosted zone', 'Elastic IP', 'Global Accelerator'], { col: true }), txt('resource_arn', 'Resource ARN', 'ARN del recurso', { req: true }), sel('tier', 'Subscription', 'Suscripción', ['Shield Advanced', 'Shield Standard'], { col: true }), bool('auto_mitigation', 'Application layer automatic mitigation', 'Mitigación automática en capa de aplicación', true), bool('health_based', 'Health-based detection (Route 53)', 'Detección basada en estado (Route 53)', false)],
      genId: () => R.uuid(),
      arn: (c) => `arn:aws:shield::${c.account}:protection/${c.id}`,
      estimate: (d) => (d.tier === 'Shield Advanced' ? 3000 / 4 : 0),
    }],
  },
  // ------------------------------------------------------------ GuardDuty
  {
    id: 'guardduty', cat: 'security', icon: 'bug_report', cli: 'guardduty', label: L('GuardDuty'), desc: L('Intelligent threat detection', 'Detección inteligente de amenazas'),
    types: [
      {
        id: 'detectors', label: L('Detectors', 'Detectores'), singular: L('detector', 'detector'), cliList: 'list-detectors', autoName: true,
        fields: [multi('protection_plans', 'Protection plans', 'Planes de protección', ['S3 Protection', 'EKS Protection', 'Runtime Monitoring', 'Malware Protection for EC2', 'RDS Protection', 'Lambda Protection'], { def: ['S3 Protection', 'EKS Protection'], col: true }), sel('frequency', 'Findings export frequency', 'Frecuencia de exportación', ['SIX_HOURS', 'ONE_HOUR', 'FIFTEEN_MINUTES'])],
        status: { initial: 'ENABLED', via: 'ENABLED' },
        actions: [{ id: 'suspend', label: L('Suspend', 'Suspender'), icon: 'pause', from: ['ENABLED'], to: 'DISABLED' }, { id: 'enable', label: L('Enable', 'Habilitar'), icon: 'play_arrow', from: ['DISABLED'], to: 'ENABLED' }],
        estimate: (d, c) => (4 + (d.protection_plans || []).length * 3) * regionFactor(c?.region),
      },
      {
        id: 'findings', label: L('Findings', 'Resultados'), singular: L('finding', 'resultado'), cliList: 'list-findings', nameLabel: L('Finding type', 'Tipo de resultado'), namePattern: '^[\\w:/.!-]{3,200}$', freeName: true, idPrefix: 'gd',
        fields: [sel('severity', 'Severity', 'Gravedad', ['High', 'Medium', 'Low', 'Critical'], { col: true }), txt('resource', 'Resource', 'Recurso', { col: true }), area('summary', 'Summary', 'Resumen'), num('count', 'Count', 'Recuento', 1, { min: 1 })],
        status: { initial: 'ACTIVE', via: 'ACTIVE' },
        actions: [{ id: 'archive', label: L('Archive', 'Archivar'), icon: 'inventory', from: ['ACTIVE'], to: 'ARCHIVED' }, { id: 'unarchive', label: L('Unarchive', 'Desarchivar'), icon: 'replay', from: ['ARCHIVED'], to: 'ACTIVE' }],
      },
    ],
  },
  // ------------------------------------------------------------ Security Hub
  {
    id: 'securityhub', cat: 'security', icon: 'policy', cli: 'securityhub', label: L('Security Hub'), desc: L('Unified view of security alerts and posture', 'Vista unificada de alertas y postura de seguridad'),
    types: [
      {
        id: 'standards', label: L('Security standards', 'Estándares de seguridad'), singular: L('standard', 'estándar'), cliList: 'get-enabled-standards', nameOptions: ['AWS Foundational Security Best Practices v1.0.0', 'CIS AWS Foundations Benchmark v3.0.0', 'PCI DSS v4.0.1', 'NIST SP 800-53 Rev. 5', 'AWS Resource Tagging Standard v1.0.0'], namePattern: '^[\\w .,-]{3,120}$',
        fields: [num('score', 'Security score (%)', 'Puntuación de seguridad (%)', 80, { min: 0, max: 100, col: true }), num('failed_controls', 'Failed controls', 'Controles con errores', 5, { min: 0, col: true })],
        status: { initial: 'READY', via: 'PENDING' },
        actions: [A.disable(['READY'], 'DISABLED'), A.enable(['DISABLED'], 'READY')],
        estimate: (d, c) => 10 * regionFactor(c?.region),
      },
      {
        id: 'findings', label: L('Findings', 'Resultados'), singular: L('finding', 'resultado'), cliList: 'get-findings', nameLabel: L('Control / title', 'Control / título'), namePattern: '^.{3,256}$',
        fields: [sel('severity', 'Severity', 'Gravedad', ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFORMATIONAL'], { col: true }), txt('resource', 'Resource', 'Recurso', { col: true }), sel('workflow', 'Workflow status', 'Estado de flujo', ['NEW', 'NOTIFIED', 'SUPPRESSED', 'RESOLVED'], { col: true }), area('remediation', 'Remediation', 'Corrección')],
        status: { initial: 'FAILED', via: 'FAILED' },
        actions: [{ id: 'resolve', label: L('Set as resolved', 'Marcar como resuelto'), icon: 'check', from: ['FAILED'], to: 'PASSED', set: { workflow: 'RESOLVED' } }, { id: 'suppress', label: L('Suppress', 'Suprimir'), icon: 'notifications_off', from: ['FAILED'], set: { workflow: 'SUPPRESSED' } }],
      },
    ],
  },
  // ------------------------------------------------------------ SQS
  {
    id: 'sqs', cat: 'integration', icon: 'queue', cli: 'sqs', label: L('Simple Queue Service'), short: 'SQS', desc: L('Managed message queues', 'Colas de mensajes administradas'),
    types: [{
      id: 'queues', label: L('Queues', 'Colas'), singular: L('queue', 'cola'), cliList: 'list-queues', namePattern: '^[\\w-]{1,75}(\\.fifo)?$', createLabel: L('Create queue', 'Crear cola'),
      fields: [sel('queue_type', 'Type', 'Tipo', ['Standard', 'FIFO'], { col: true, imm: true }), num('visibility_timeout', 'Visibility timeout (s)', 'Tiempo de visibilidad (s)', 30, { min: 0, max: 43200 }), num('retention', 'Message retention (s)', 'Retención de mensajes (s)', 345600, { min: 60, max: 1209600 }),
        num('max_size', 'Maximum message size (KB)', 'Tamaño máximo (KB)', 256, { min: 1, max: 1024 }), num('delay', 'Delivery delay (s)', 'Retraso de entrega (s)', 0, { min: 0, max: 900 }), num('receive_wait', 'Receive message wait time (s)', 'Espera de recepción (s)', 0, { min: 0, max: 20 }),
        ref('dlq', 'Dead-letter queue', 'Cola de mensajes fallidos', 'sqs.queues', { allowNone: true, onDelete: 'restrict' }), num('max_receives', 'Maximum receives', 'Recepciones máximas', 5, { min: 1, max: 1000 }), sel('encryption', 'Server-side encryption', 'Cifrado del lado del servidor', ['SSE-SQS', 'SSE-KMS', 'Disabled']), num('messages', 'Messages available', 'Mensajes disponibles', 0, { min: 0, col: true }), TAGS()],
      outputs: [out('url', 'URL', 'URL', { col: true, mono: true })],
      auto: (d, c) => ({ url: `https://sqs.${c.region}.amazonaws.com/${c.account}/${d.__name}` }),
      actions: [{ id: 'send', label: L('Send message', 'Enviar mensaje'), icon: 'send', params: [area('body', 'Message body', 'Cuerpo del mensaje', { def: '{"orderId": 1}' })], inc: 'messages' }, { id: 'purge', label: L('Purge', 'Purgar'), icon: 'delete_sweep', set: { messages: 0 } }],
      arn: (c) => `arn:aws:sqs:${c.region}:${c.account}:${c.name}`,
      estimate: () => 0.8,
    }],
  },
  // ------------------------------------------------------------ SNS
  {
    id: 'sns', cat: 'integration', icon: 'campaign', cli: 'sns', label: L('Simple Notification Service'), short: 'SNS', desc: L('Pub/sub messaging and notifications', 'Mensajería pub/sub y notificaciones'),
    types: [
      {
        id: 'topics', label: L('Topics', 'Temas'), singular: L('topic', 'tema'), cliList: 'list-topics', namePattern: '^[\\w-]{1,251}(\\.fifo)?$',
        fields: [sel('topic_type', 'Type', 'Tipo', ['Standard', 'FIFO'], { col: true, imm: true }), txt('display_name', 'Display name', 'Nombre para mostrar'), ref('kms_key', 'Encryption key', 'Clave de cifrado', 'kms.keys', { allowNone: true, onDelete: 'null' }), code('access_policy', 'Access policy (JSON)', 'Política de acceso (JSON)'), TAGS()],
        actions: [{ id: 'publish', label: L('Publish message', 'Publicar mensaje'), icon: 'send', params: [txt('subject', 'Subject', 'Asunto'), area('message', 'Message body', 'Cuerpo del mensaje', { def: 'Hello' })], inc: 'published' }],
        arn: (c) => `arn:aws:sns:${c.region}:${c.account}:${c.name}`,
        estimate: () => 0.5,
      },
      {
        id: 'subscriptions', label: L('Subscriptions', 'Suscripciones'), singular: L('subscription', 'suscripción'), cliList: 'list-subscriptions', autoName: true, nameLabel: L('Subscription ID', 'ID de suscripción'),
        fields: [ref('topic', 'Topic', 'Tema', 'sns.topics', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), sel('protocol', 'Protocol', 'Protocolo', ['email', 'sqs', 'lambda', 'https', 'sms', 'firehose'], { col: true }), txt('endpoint', 'Endpoint', 'Punto de enlace', { req: true, col: true }), code('filter_policy', 'Subscription filter policy', 'Política de filtro'), bool('raw', 'Raw message delivery', 'Entrega de mensaje sin procesar', false)],
        status: { initial: 'Confirmed', via: 'Pending confirmation', delay: 5000 },
      },
    ],
  },
  // ------------------------------------------------------------ EventBridge
  {
    id: 'eventbridge', cat: 'integration', icon: 'bolt', cli: 'events', label: L('EventBridge'), desc: L('Serverless event bus and scheduler', 'Bus de eventos y programador sin servidor'),
    types: [
      {
        id: 'buses', label: L('Event buses', 'Buses de eventos'), singular: L('event bus', 'bus de eventos'), cliList: 'list-event-buses', namePattern: '^[\\w/.-]{1,256}$',
        fields: [DESC(), bool('archive', 'Archive events', 'Archivar eventos', false, { col: true }), num('archive_days', 'Retention (days)', 'Retención (días)', 30, { min: 0, showIf: ['archive', true] }), TAGS()],
        arn: (c) => `arn:aws:events:${c.region}:${c.account}:event-bus/${c.name}`,
      },
      {
        id: 'rules', label: L('Rules', 'Reglas'), singular: L('rule', 'regla'), cliList: 'list-rules', namePattern: '^[\\w.-]{1,64}$',
        fields: [ref('bus', 'Event bus', 'Bus de eventos', 'eventbridge.buses', { req: true, def: 'default', col: true, onDelete: 'cascade' }), sel('rule_type', 'Rule type', 'Tipo de regla', ['Event pattern', 'Schedule'], { col: true }),
          code('pattern', 'Event pattern', 'Patrón de eventos', { json: true, def: '{\n  "source": ["aws.ec2"],\n  "detail-type": ["EC2 Instance State-change Notification"]\n}', showIf: ['rule_type', 'Event pattern'] }), txt('schedule', 'Schedule expression', 'Expresión de programación', { def: 'rate(5 minutes)', showIf: ['rule_type', 'Schedule'] }),
          sel('target_type', 'Target', 'Destino', ['Lambda function', 'SQS queue', 'SNS topic', 'Step Functions state machine', 'CloudWatch log group', 'API destination'], { col: true }), txt('target', 'Target name / ARN', 'Nombre / ARN del destino', { req: true })],
        scope: (d) => d.bus,
        status: { initial: 'ENABLED', via: 'ENABLED' },
        actions: [A.disable(['ENABLED'], 'DISABLED'), A.enable(['DISABLED'], 'ENABLED')],
        arn: (c) => `arn:aws:events:${c.region}:${c.account}:rule/${c.d.bus && c.d.bus !== 'default' ? c.d.bus + '/' : ''}${c.name}`,
      },
    ],
  },
  // ------------------------------------------------------------ Step Functions
  {
    id: 'stepfunctions', cat: 'integration', icon: 'linear_scale', cli: 'stepfunctions', label: L('Step Functions'), desc: L('Visual workflows for distributed applications', 'Flujos de trabajo visuales para aplicaciones distribuidas'),
    types: [
      {
        id: 'statemachines', label: L('State machines', 'Máquinas de estado'), singular: L('state machine', 'máquina de estado'), cliList: 'list-state-machines', namePattern: '^[\\w-]{1,80}$',
        fields: [sel('sm_type', 'Type', 'Tipo', ['STANDARD', 'EXPRESS'], { col: true, imm: true }), roleRef('role'),
          code('definition', 'Definition (Amazon States Language)', 'Definición (Amazon States Language)', { req: true, json: true, def: '{\n  "Comment": "Order workflow",\n  "StartAt": "Validate",\n  "States": {\n    "Validate": { "Type": "Task", "Resource": "arn:aws:states:::lambda:invoke", "Next": "Done" },\n    "Done": { "Type": "Succeed" }\n  }\n}' }),
          sel('logging', 'Log level', 'Nivel de registro', ['OFF', 'ERROR', 'ALL', 'FATAL']), bool('tracing', 'X-Ray tracing', 'Rastreo de X-Ray', false), TAGS()],
        outputs: [out('states', 'States', 'Estados', { col: true })],
        derive: (d) => { try { return { states: Object.keys(JSON.parse(d.definition).States || {}).length }; } catch { return { states: 0 }; } },
        status: { initial: 'ACTIVE', via: 'ACTIVE' },
        actions: [{ id: 'start-execution', label: L('Start execution', 'Iniciar ejecución'), icon: 'play_arrow', from: ['ACTIVE'], params: [code('input', 'Input (JSON)', 'Entrada (JSON)', { def: '{\n  "orderId": "1234"\n}' })], spawn: (r) => ({ type: 'stepfunctions.executions', name: R.uuid(), data: { state_machine: r.name } }) }],
        arn: (c) => `arn:aws:states:${c.region}:${c.account}:stateMachine:${c.name}`,
        estimate: (d) => (d.sm_type === 'EXPRESS' ? 2 : 5),
      },
      {
        id: 'executions', label: L('Executions', 'Ejecuciones'), singular: L('execution', 'ejecución'), cliList: 'list-executions', autoName: true, noCreateForm: true,
        fields: [ref('state_machine', 'State machine', 'Máquina de estado', 'stepfunctions.statemachines', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), code('input', 'Input', 'Entrada')],
        outputs: [out('duration', 'Duration', 'Duración', { col: true })],
        auto: () => ({ duration: `${(R.int(120, 4800) / 1000).toFixed(3)} s` }),
        status: { initial: 'SUCCEEDED', via: 'RUNNING', delay: 5000 },
        actions: [{ id: 'stop', label: L('Stop execution', 'Detener ejecución'), icon: 'stop', from: ['RUNNING'], to: 'ABORTED' }],
        arn: (c) => `arn:aws:states:${c.region}:${c.account}:execution:${c.d.state_machine}:${c.name}`,
      },
    ],
  },
  // ------------------------------------------------------------ Amazon MQ
  {
    id: 'mq', cat: 'integration', icon: 'swap_horiz', cli: 'mq', label: L('Amazon MQ'), desc: L('Managed message broker for RabbitMQ and ActiveMQ', 'Agente de mensajes administrado para RabbitMQ y ActiveMQ'),
    types: [{
      id: 'brokers', label: L('Brokers', 'Agentes'), singular: L('broker', 'agente'), cliList: 'list-brokers', idPrefix: 'b', namePattern: '^[\\w-]{1,50}$',
      fields: [sel('engine', 'Broker engine', 'Motor', ['RabbitMQ 3.13', 'ActiveMQ 5.18'], { col: true, imm: true }), sel('deployment', 'Deployment mode', 'Modo de implementación', ['Cluster deployment', 'Single-instance broker', 'Active/standby broker'], { col: true, imm: true }),
        sel('instance_type', 'Broker instance type', 'Tipo de instancia', ['mq.m7g.large', 'mq.m5.large', 'mq.t3.micro'], { col: true }), txt('username', 'Username', 'Nombre de usuario', { def: 'admin', req: true }), pass('password', 'Password', 'Contraseña', { req: true }), bool('public', 'Public accessibility', 'Acceso público', false), vpcRef({ sec: 'net', def: 'default', col: false }), TAGS()],
      outputs: [out('console', 'Web console', 'Consola web', { link: true, mono: true }), out('endpoint', 'Endpoint (AMQPS)', 'Punto de enlace (AMQPS)', { mono: true })],
      auto: (d, c) => { const id = R.awsId('b'); return { console: `https://${id}.mq.${c.region}.on.aws`, endpoint: `amqps://${id}.mq.${c.region}.on.aws:5671` }; },
      status: { initial: 'RUNNING', via: 'CREATION_IN_PROGRESS', delay: 8000 },
      actions: [{ id: 'reboot', label: L('Reboot', 'Reiniciar'), icon: 'restart_alt', from: ['RUNNING'], via: 'REBOOT_IN_PROGRESS', to: 'RUNNING' }],
      arn: (c) => `arn:aws:mq:${c.region}:${c.account}:broker:${c.name}:${c.id}`,
      estimate: (d, c) => ({ 'mq.m7g.large': 210, 'mq.m5.large': 210, 'mq.t3.micro': 25 }[d.instance_type] || 100) * (d.deployment === 'Cluster deployment' ? 3 : d.deployment === 'Active/standby broker' ? 2 : 1) * regionFactor(c?.region),
    }],
  },
  // ------------------------------------------------------------ MSK
  {
    id: 'msk', cat: 'analytics', icon: 'hive', cli: 'kafka', label: L('Amazon MSK'), desc: L('Managed Apache Kafka', 'Apache Kafka administrado'),
    types: [{
      id: 'clusters', label: L('Clusters', 'Clústeres'), singular: L('cluster', 'clúster'), cliList: 'list-clusters-v2', namePattern: '^[a-zA-Z0-9-]{1,64}$',
      fields: [sel('cluster_type', 'Cluster type', 'Tipo de clúster', ['Provisioned', 'Serverless'], { col: true, imm: true }), sel('kafka_version', 'Apache Kafka version', 'Versión de Apache Kafka', ['3.8.x', '3.7.x.kraft', '3.6.0'], { col: true, showIf: ['cluster_type', 'Provisioned'] }),
        sel('broker_type', 'Broker type', 'Tipo de agente', ['kafka.m7g.large', 'kafka.m5.large', 'kafka.t3.small'], { showIf: ['cluster_type', 'Provisioned'] }), num('brokers', 'Number of brokers', 'Número de agentes', 3, { min: 2, max: 30, col: true, showIf: ['cluster_type', 'Provisioned'] }),
        num('storage', 'Storage per broker (GiB)', 'Almacenamiento por agente (GiB)', 100, { min: 1, max: 16384, showIf: ['cluster_type', 'Provisioned'] }), multi('auth', 'Access control methods', 'Métodos de control de acceso', ['IAM role-based authentication', 'SASL/SCRAM', 'TLS client authentication', 'Unauthenticated'], { def: ['IAM role-based authentication'] }), vpcRef({ sec: 'net', col: false }), TAGS()],
      outputs: [out('bootstrap', 'Bootstrap servers', 'Servidores de arranque', { mono: true })],
      auto: (d, c) => ({ bootstrap: Array.from({ length: Math.min(3, d.brokers || 3) }, (_, i) => `b-${i + 1}.${d.__name}.${R.low(6)}.c${R.int(1, 9)}.kafka.${c.region}.amazonaws.com:9098`).join(',') }),
      status: { initial: 'ACTIVE', via: 'CREATING', delay: 9000 },
      arn: (c) => `arn:aws:kafka:${c.region}:${c.account}:cluster/${c.name}/${R.uuid()}-${R.int(1, 25)}`,
      estimate: (d, c) => (d.cluster_type === 'Serverless' ? hourly(0.75) : ({ 'kafka.m7g.large': 150, 'kafka.m5.large': 153, 'kafka.t3.small': 33 }[d.broker_type] || 150) * (d.brokers || 3) + (d.storage || 100) * (d.brokers || 3) * 0.1) * regionFactor(c?.region),
    }],
  },
  // ------------------------------------------------------------ OpenSearch
  {
    id: 'opensearch', cat: 'analytics', icon: 'manage_search', cli: 'opensearch', label: L('Amazon OpenSearch Service'), short: 'OpenSearch', desc: L('Search, log analytics and observability', 'Búsqueda, análisis de registros y observabilidad'),
    types: [{
      id: 'domains', label: L('Domains', 'Dominios'), singular: L('domain', 'dominio'), cliList: 'list-domain-names', namePattern: '^[a-z][a-z0-9-]{2,27}$',
      fields: [sel('engine', 'Engine version', 'Versión del motor', ['OpenSearch_2.19', 'OpenSearch_2.17', 'Elasticsearch_7.10'], { col: true }), sel('instance_type', 'Instance type', 'Tipo de instancia', ['r7g.large.search', 'm7g.large.search', 't3.small.search'], { col: true }), num('data_nodes', 'Data nodes', 'Nodos de datos', 3, { min: 1, max: 80, col: true }),
        bool('dedicated_masters', 'Dedicated master nodes', 'Nodos maestros dedicados', true), num('ebs_size', 'EBS storage per node (GiB)', 'Almacenamiento EBS por nodo (GiB)', 100, { min: 10 }), bool('fine_grained', 'Fine-grained access control', 'Control de acceso detallado', true), bool('ultrawarm', 'UltraWarm', 'UltraWarm', false), TAGS()],
      outputs: [out('endpoint', 'Domain endpoint', 'Punto de enlace', { mono: true }), out('dashboards', 'OpenSearch Dashboards URL', 'URL de OpenSearch Dashboards', { link: true, mono: true })],
      auto: (d, c) => { const e = `search-${d.__name}-${R.low(26)}.${c.region}.es.amazonaws.com`; return { endpoint: `https://${e}`, dashboards: `https://${e}/_dashboards` }; },
      status: { initial: 'Active', via: 'Processing', delay: 9000 },
      arn: (c) => `arn:aws:es:${c.region}:${c.account}:domain/${c.name}`,
      estimate: (d, c) => (({ 'r7g.large.search': 122, 'm7g.large.search': 99, 't3.small.search': 26 }[d.instance_type] || 100) * (d.data_nodes || 1) + (d.dedicated_masters ? 3 * 26 : 0) + (d.ebs_size || 10) * (d.data_nodes || 1) * 0.122) * regionFactor(c?.region),
    }],
  },
  // ------------------------------------------------------------ CloudWatch
  {
    id: 'cloudwatch', cat: 'management', icon: 'monitoring', cli: 'cloudwatch', label: L('CloudWatch'), desc: L('Observability of AWS resources and applications', 'Observabilidad de recursos y aplicaciones'),
    extraNav: [{ label: L('All metrics', 'Todas las métricas'), route: '#/cloudwatch/metrics', icon: 'insights' }, { label: L('Logs Insights', 'Logs Insights'), route: '#/cloudwatch/insights', icon: 'query_stats' }],
    types: [
      {
        id: 'alarms', label: L('Alarms', 'Alarmas'), singular: L('alarm', 'alarma'), cliList: 'describe-alarms', namePattern: '^[^\\x00-\\x1f]{1,255}$', createLabel: L('Create alarm', 'Crear alarma'),
        fields: [sel('namespace', 'Namespace', 'Espacio de nombres', ['AWS/EC2', 'AWS/EKS', 'ContainerInsights', 'AWS/RDS', 'AWS/ApplicationELB', 'AWS/NetworkELB', 'AWS/ApiGateway', 'AWS/Lambda', 'AWS/SQS', 'AWS/States', 'CloudWatchSynthetics', 'AWS/Billing', 'AWS/Route53'], { col: true }),
          txt('metric', 'Metric name', 'Nombre de la métrica', { req: true, def: 'CPUUtilization', col: true }), fld('dimensions', 'Dimensions', 'Dimensiones', 'kv', { def: {} }), sel('statistic', 'Statistic', 'Estadística', ['Average', 'Sum', 'Maximum', 'Minimum', 'SampleCount', 'p95', 'p99']),
          sel('period', 'Period', 'Periodo', ['300', '60', '10', '900', '3600']), sel('comparison', 'Condition', 'Condición', ['GreaterThanThreshold', 'GreaterThanOrEqualToThreshold', 'LessThanThreshold', 'LessThanOrEqualToThreshold']), num('threshold', 'Threshold', 'Umbral', 80, { col: true }),
          num('datapoints', 'Datapoints to alarm', 'Puntos de datos para alarma', 3, { min: 1 }), num('evaluation', 'Evaluation periods', 'Periodos de evaluación', 3, { min: 1 }), sel('missing', 'Missing data treatment', 'Tratamiento de datos faltantes', ['missing', 'notBreaching', 'breaching', 'ignore']),
          ref('sns_topic', 'Notification (SNS topic)', 'Notificación (tema SNS)', 'sns.topics', { allowNone: true, onDelete: 'null' }), DESC()],
        status: { initial: 'OK', via: 'INSUFFICIENT_DATA', delay: 6000 },
        actions: [{ id: 'set-state', label: L('Set alarm state (test)', 'Fijar estado (prueba)'), icon: 'notifications_active', params: [sel('state', 'State', 'Estado', ['ALARM', 'OK', 'INSUFFICIENT_DATA'])] }, { id: 'disable-actions', label: L('Disable actions', 'Deshabilitar acciones'), icon: 'notifications_off', set: { actions_enabled: false } }],
        arn: (c) => `arn:aws:cloudwatch:${c.region}:${c.account}:alarm:${c.name}`,
        estimate: (d) => (Number(d.period) < 60 ? 0.3 : 0.1),
      },
      {
        id: 'dashboards', label: L('Dashboards', 'Paneles'), singular: L('dashboard', 'panel'), cliList: 'list-dashboards', namePattern: '^[\\w-]{1,255}$',
        fields: [list('widgets', 'Widgets (namespace:metric)', 'Widgets (espacio:métrica)', { def: ['AWS/EC2:CPUUtilization', 'AWS/ApplicationELB:RequestCount', 'AWS/ApplicationELB:TargetResponseTime'], col: true }), sel('period', 'Default period', 'Periodo predeterminado', ['3h', '1h', '12h', '1d', '1w'])],
        arn: (c) => `arn:aws:cloudwatch::${c.account}:dashboard/${c.name}`,
        estimate: () => 3,
      },
      {
        id: 'loggroups', label: L('Log groups', 'Grupos de registros'), singular: L('log group', 'grupo de registros'), cliList: 'describe-log-groups', namePattern: '^[\\w/.#-]{1,512}$', cliSvc: 'logs',
        fields: [sel('retention', 'Retention', 'Retención', ['Never expire', '1 day', '7 days', '14 days', '30 days', '90 days', '1 year', '10 years'], { col: true }), sel('log_class', 'Log class', 'Clase de registro', ['Standard', 'Infrequent Access'], { imm: true }), ref('kms_key', 'KMS key', 'Clave de KMS', 'kms.keys', { allowNone: true, onDelete: 'null' }), num('stored_gb', 'Stored bytes (GB)', 'Bytes almacenados (GB)', 1, { min: 0, col: true }), list('subscription_filters', 'Subscription filters', 'Filtros de suscripción'), TAGS()],
        arn: (c) => `arn:aws:logs:${c.region}:${c.account}:log-group:${c.name}`,
        estimate: (d, c) => ((d.stored_gb || 0) * 0.03 + (d.stored_gb || 0) * 0.5 * (d.log_class === 'Infrequent Access' ? 0.5 : 1)) * regionFactor(c?.region),
      },
      {
        id: 'canaries', label: L('Synthetics canaries', 'Canaries de Synthetics'), singular: L('canary', 'canary'), cliList: 'describe-canaries', namePattern: '^[0-9a-z_-]{1,255}$', cliSvc: 'synthetics',
        fields: [sel('blueprint', 'Blueprint', 'Plano', ['Heartbeat monitoring', 'API canary', 'Broken link checker', 'Visual monitoring', 'GUI workflow builder'], { col: true }), txt('endpoint', 'Application or endpoint URL', 'URL de la aplicación o punto de enlace', { req: true, def: 'https://api.example.com/healthz', col: true }),
          sel('runtime', 'Runtime version', 'Versión del tiempo de ejecución', ['syn-nodejs-puppeteer-10.0', 'syn-nodejs-playwright-2.0', 'syn-python-selenium-6.0']), sel('schedule', 'Schedule', 'Programación', ['rate(5 minutes)', 'rate(1 minute)', 'rate(15 minutes)', 'rate(1 hour)', 'Run once']),
          num('success_threshold', 'Success threshold for alarm (%)', 'Umbral de éxito para la alarma (%)', 90, { min: 0, max: 100 }), txt('artifacts_bucket', 'Artifacts S3 location', 'Ubicación S3 de artefactos', { def: 's3://cw-syn-results/' }), bool('xray', 'Active tracing (X-Ray)', 'Rastreo activo (X-Ray)', false), ref('vpc', 'VPC (private endpoints)', 'VPC (puntos privados)', 'vpc.vpcs', { allowNone: true, onDelete: 'null' })],
        outputs: [out('success_rate', 'Success %', '% de éxito', { col: true }), out('last_run', 'Last run', 'Última ejecución', { col: true })],
        auto: () => ({ success_rate: `${R.int(97, 100)}%`, last_run: 'PASSED' }),
        status: { initial: 'RUNNING', via: 'CREATING', delay: 5000 },
        actions: [{ id: 'stop', label: L('Stop', 'Detener'), icon: 'stop', from: ['RUNNING'], via: 'STOPPING', to: 'STOPPED' }, { id: 'start', label: L('Start', 'Iniciar'), icon: 'play_arrow', from: ['STOPPED', 'READY'], via: 'STARTING', to: 'RUNNING' }],
        arn: (c) => `arn:aws:synthetics:${c.region}:${c.account}:canary:${c.name}`,
        stoppedStates: ['STOPPED'], stoppedFactor: 0,
        estimate: (d) => ({ 'rate(1 minute)': 43200, 'rate(5 minutes)': 8640, 'rate(15 minutes)': 2880, 'rate(1 hour)': 720, 'Run once': 1 }[d.schedule] || 8640) * 0.0012,
      },
    ],
  },
  // ------------------------------------------------------------ Managed Grafana / Prometheus
  {
    id: 'grafana', cat: 'management', icon: 'insights', cli: 'grafana', label: L('Amazon Managed Grafana'), short: 'Grafana', desc: L('Managed Grafana workspaces', 'Espacios de trabajo de Grafana administrados'),
    types: [{
      id: 'workspaces', label: L('Workspaces', 'Espacios de trabajo'), singular: L('workspace', 'espacio de trabajo'), cliList: 'list-workspaces', namePattern: '^[\\w-]{1,255}$',
      fields: [sel('auth', 'Authentication', 'Autenticación', ['AWS IAM Identity Center', 'SAML'], { col: true }), multi('data_sources', 'Data sources', 'Orígenes de datos', ['Amazon Managed Service for Prometheus', 'CloudWatch', 'Amazon OpenSearch Service', 'AWS X-Ray', 'Amazon Timestream', 'Athena'], { def: ['Amazon Managed Service for Prometheus', 'CloudWatch'] }),
        num('editors', 'Editor licenses', 'Licencias de editor', 2, { min: 0, col: true }), num('viewers', 'Viewer licenses', 'Licencias de lector', 10, { min: 0 }), sel('grafana_version', 'Grafana version', 'Versión de Grafana', ['10.4', '9.4'])],
      outputs: [out('url', 'Grafana workspace URL', 'URL del espacio de trabajo', { link: true, mono: true })],
      auto: (d, c) => ({ url: `https://g-${R.low(10)}.grafana-workspace.${c.region}.amazonaws.com` }),
      status: { initial: 'ACTIVE', via: 'CREATING', delay: 7000 },
      arn: (c) => `arn:aws:grafana:${c.region}:${c.account}:/workspaces/g-${R.low(10)}`,
      estimate: (d) => (d.editors || 0) * 9 + (d.viewers || 0) * 5,
    }],
  },
  {
    id: 'prometheus', cat: 'management', icon: 'data_usage', cli: 'amp', label: L('Amazon Managed Service for Prometheus'), short: 'AMP', desc: L('Prometheus-compatible monitoring', 'Monitorización compatible con Prometheus'),
    types: [
      {
        id: 'workspaces', label: L('Workspaces', 'Espacios de trabajo'), singular: L('workspace', 'espacio de trabajo'), cliList: 'list-workspaces', nameLabel: L('Alias', 'Alias'), namePattern: '^[\\w-]{1,100}$',
        fields: [num('samples_millions', 'Ingested samples / month (millions)', 'Muestras ingeridas / mes (millones)', 500, { min: 0, col: true }), ref('kms_key', 'KMS key', 'Clave de KMS', 'kms.keys', { allowNone: true, onDelete: 'null' }), txt('scraper', 'Managed scraper source (EKS cluster)', 'Origen del recopilador (clúster EKS)')],
        outputs: [out('id', 'Workspace ID', 'ID', { col: true, mono: true }), out('remote_write', 'Remote write URL', 'URL de escritura remota', { mono: true })],
        genId: () => `ws-${R.uuid()}`,
        auto: (d, c) => ({ remote_write: `https://aps-workspaces.${c.region}.amazonaws.com/workspaces/${c.id}/api/v1/remote_write` }),
        status: { initial: 'ACTIVE', via: 'CREATING' },
        arn: (c) => `arn:aws:aps:${c.region}:${c.account}:workspace/${c.id}`,
        estimate: (d) => (d.samples_millions || 0) * 0.9 / 10 + 3,
      },
      {
        id: 'rulegroups', label: L('Rule groups namespaces', 'Espacios de grupos de reglas'), singular: L('rule groups namespace', 'espacio de reglas'), cliList: 'list-rule-groups-namespaces', namePattern: '^[\\w-]{1,64}$',
        fields: [ref('workspace', 'Workspace', 'Espacio de trabajo', 'prometheus.workspaces', { req: true, imm: true, col: true, onDelete: 'cascade', parent: true }), code('rules', 'Rules (YAML)', 'Reglas (YAML)', { def: 'groups:\n  - name: apigee\n    rules:\n      - alert: HighErrorRate\n        expr: sum(rate(http_requests_total{code=~"5.."}[5m])) / sum(rate(http_requests_total[5m])) > 0.05\n        for: 10m\n        labels: { severity: critical }\n' })],
        scope: (d) => d.workspace,
      },
    ],
  },
  // ------------------------------------------------------------ CloudTrail
  {
    id: 'cloudtrail', cat: 'management', icon: 'history', cli: 'cloudtrail', label: L('CloudTrail'), desc: L('Track user activity and API usage', 'Registra la actividad de usuarios y el uso de API'),
    extraNav: [{ label: L('Event history', 'Historial de eventos'), route: '#/cloudtrail', icon: 'history' }],
    types: [{
      id: 'trails', label: L('Trails', 'Registros de seguimiento'), singular: L('trail', 'registro de seguimiento'), cliList: 'describe-trails', namePattern: '^[\\w.-]{3,128}$',
      fields: [bool('multi_region', 'Multi-region trail', 'Registro multirregión', true, { col: true }), bool('org_trail', 'Enable for all accounts in my organization', 'Habilitar para todas las cuentas de la organización', false), ref('bucket', 'S3 bucket', 'Bucket de S3', 's3.buckets', { req: true, col: true, onDelete: 'restrict' }),
        bool('log_validation', 'Log file validation', 'Validación de archivos de registro', true), ref('kms_key', 'SSE-KMS key', 'Clave SSE-KMS', 'kms.keys', { allowNone: true, onDelete: 'null' }), txt('cw_log_group', 'CloudWatch Logs log group', 'Grupo de registros de CloudWatch'), multi('events', 'Event types', 'Tipos de eventos', ['Management events', 'Data events', 'Insights events', 'Network activity events'], { def: ['Management events'] })],
      status: { initial: 'Logging', via: 'Logging' },
      actions: [{ id: 'stop', label: L('Stop logging', 'Detener registro'), icon: 'stop', from: ['Logging'], to: 'Not logging' }, { id: 'start', label: L('Start logging', 'Iniciar registro'), icon: 'play_arrow', from: ['Not logging'], to: 'Logging' }],
      arn: (c) => `arn:aws:cloudtrail:${c.region}:${c.account}:trail/${c.name}`,
      estimate: (d) => (d.events || []).includes('Data events') ? 20 : 2,
    }],
  },
  // ------------------------------------------------------------ CloudFormation
  {
    id: 'cloudformation', cat: 'management', icon: 'schema', cli: 'cloudformation', label: L('CloudFormation'), desc: L('Create and manage resources with templates', 'Crea y administra recursos con plantillas'),
    types: [{
      id: 'stacks', label: L('Stacks', 'Pilas'), singular: L('stack', 'pila'), cliList: 'describe-stacks', namePattern: '^[a-zA-Z][-a-zA-Z0-9]{0,127}$', createLabel: L('Create stack', 'Crear pila'),
      fields: [code('template', 'Template (YAML or JSON)', 'Plantilla (YAML o JSON)', { req: true, def: "AWSTemplateFormatVersion: '2010-09-09'\nDescription: Network baseline\nParameters:\n  Env:\n    Type: String\n    Default: dev\nResources:\n  Bucket:\n    Type: AWS::S3::Bucket\n  Queue:\n    Type: AWS::SQS::Queue\nOutputs:\n  BucketName:\n    Value: !Ref Bucket\n" }),
        fld('parameters', 'Parameters', 'Parámetros', 'kv', { def: {} }), multi('capabilities', 'Capabilities', 'Capacidades', ['CAPABILITY_IAM', 'CAPABILITY_NAMED_IAM', 'CAPABILITY_AUTO_EXPAND']), bool('termination_protection', 'Termination protection', 'Protección de terminación', false), sel('on_failure', 'Behavior on provisioning failure', 'Comportamiento ante errores', ['ROLLBACK', 'DO_NOTHING', 'DELETE']), roleRef('role', { req: false, allowNone: true, onDelete: 'null' }), TAGS()],
      outputs: [out('resources', 'Resources', 'Recursos', { col: true }), out('drift', 'Drift status', 'Estado de desviación', { col: true }), out('stack_id', 'Stack ID', 'ID de pila', { mono: true })],
      derive: (d) => ({ resources: (String(d.template).match(/^\s{2}\w+:\s*\n\s{4}Type: AWS::/gm) || String(d.template).match(/"Type"\s*:\s*"AWS::/g) || []).length }),
      auto: (d, c) => ({ drift: 'NOT_CHECKED', stack_id: `arn:aws:cloudformation:${c.region}:${c.account}:stack/${d.__name}/${R.uuid()}` }),
      status: { initial: 'CREATE_COMPLETE', via: 'CREATE_IN_PROGRESS', delay: 7000 },
      actions: [{ id: 'detect-drift', label: L('Detect drift', 'Detectar desviación'), icon: 'sync_alt', set: { drift: 'IN_SYNC' } }, { id: 'update', label: L('Update (re-apply)', 'Actualizar (volver a aplicar)'), icon: 'refresh', from: ['CREATE_COMPLETE', 'UPDATE_COMPLETE', 'UPDATE_ROLLBACK_COMPLETE'], via: 'UPDATE_IN_PROGRESS', to: 'UPDATE_COMPLETE', delay: 5000 }],
      protect: 'termination_protection',
      arn: (c) => c.d.stack_id || `arn:aws:cloudformation:${c.region}:${c.account}:stack/${c.name}`,
    }],
  },
  // ------------------------------------------------------------ Systems Manager
  {
    id: 'ssm', cat: 'management', icon: 'settings', cli: 'ssm', label: L('Systems Manager'), desc: L('Operational insights and actions on AWS resources', 'Información y acciones operativas sobre recursos'),
    types: [
      {
        id: 'parameters', label: L('Parameter Store', 'Almacén de parámetros'), singular: L('parameter', 'parámetro'), cliList: 'describe-parameters', namePattern: '^/?[\\w.\\-/]{1,1011}$',
        fields: [sel('tier', 'Tier', 'Nivel', ['Standard', 'Advanced'], { col: true }), sel('param_type', 'Type', 'Tipo', ['String', 'StringList', 'SecureString'], { col: true }), area('value', 'Value', 'Valor', { req: true }), ref('kms_key', 'KMS key (SecureString)', 'Clave de KMS (SecureString)', 'kms.keys', { allowNone: true, onDelete: 'null', showIf: ['param_type', 'SecureString'] }), DESC(), TAGS()],
        outputs: [out('version', 'Version', 'Versión', { col: true })],
        auto: () => ({ version: 1 }),
        arn: (c) => `arn:aws:ssm:${c.region}:${c.account}:parameter${c.name.startsWith('/') ? '' : '/'}${c.name}`,
        estimate: (d) => (d.tier === 'Advanced' ? 0.05 : 0),
      },
      {
        id: 'patchbaselines', label: L('Patch baselines', 'Líneas base de parches'), singular: L('patch baseline', 'línea base de parches'), cliList: 'describe-patch-baselines', idPrefix: 'pb', namePattern: '^[\\w.-]{3,128}$',
        fields: [sel('os', 'Operating system', 'Sistema operativo', ['AMAZON_LINUX_2023', 'UBUNTU', 'REDHAT_ENTERPRISE_LINUX', 'WINDOWS', 'SUSE'], { col: true }), num('approve_after', 'Auto-approve after (days)', 'Aprobar automáticamente tras (días)', 7, { min: 0, max: 360, col: true }), multi('classifications', 'Classifications', 'Clasificaciones', ['Security', 'Bugfix', 'Enhancement', 'Recommended'], { def: ['Security', 'Bugfix'] }), sel('schedule', 'Maintenance window', 'Ventana de mantenimiento', ['cron(0 3 ? * SUN *)', 'cron(0 2 * * ? *)', 'None'])],
        outputs: [out('id', 'Baseline ID', 'ID', { mono: true })],
      },
    ],
  },
  // ------------------------------------------------------------ Organizations
  {
    id: 'organizations', cat: 'management', icon: 'account_tree', cli: 'organizations', global: true, label: L('AWS Organizations'), desc: L('Central management of multiple accounts', 'Administración central de varias cuentas'),
    types: [
      {
        id: 'accounts', label: L('AWS accounts', 'Cuentas de AWS'), singular: L('account', 'cuenta'), cliList: 'list-accounts', namePattern: '^[\\w .@-]{1,50}$', nameLabel: L('Account name', 'Nombre de la cuenta'),
        fields: [txt('email', 'Email address of the account owner', 'Correo del propietario de la cuenta', { req: true, imm: true, pattern: '^[^@\\s]+@[^@\\s]+\\.[a-z]{2,}$', col: true }), ref('ou', 'Organizational unit', 'Unidad organizativa', 'organizations.ous', { allowNone: true, onDelete: 'null', col: true }), txt('role_name', 'IAM role name', 'Nombre del rol de IAM', { def: 'OrganizationAccountAccessRole', imm: true })],
        outputs: [out('id', 'Account ID', 'ID de cuenta', { col: true, mono: true }), out('joined', 'Joined method', 'Método de unión', { col: true })],
        genId: () => String(R.int(100000000000, 999999999999)),
        auto: () => ({ joined: 'CREATED' }),
        status: { initial: 'ACTIVE', via: 'PENDING_CREATION', delay: 4000 },
        arn: (c) => `arn:aws:organizations::${c.account}:account/o-${R.low(10)}/${c.id}`,
      },
      {
        id: 'ous', label: L('Organizational units', 'Unidades organizativas'), singular: L('organizational unit', 'unidad organizativa'), cliList: 'list-organizational-units-for-parent', namePattern: '^[\\w .-]{1,128}$',
        fields: [txt('parent', 'Parent', 'Principal', { def: 'Root', col: true })],
        outputs: [out('id', 'OU ID', 'ID de OU', { col: true, mono: true })],
        genId: () => `ou-${R.low(4)}-${R.low(8)}`,
      },
      {
        id: 'scps', label: L('Service control policies', 'Políticas de control de servicios'), singular: L('SCP', 'SCP'), cliList: 'list-policies', namePattern: '^[\\w+=,.@ -]{1,128}$',
        fields: [code('document', 'Policy (JSON)', 'Política (JSON)', { req: true, json: true, def: jsonPolicy([{ Sid: 'DenyLeaveOrg', Effect: 'Deny', Action: 'organizations:LeaveOrganization', Resource: '*' }]) }), list('targets', 'Targets (Root, OU or account)', 'Destinos (raíz, OU o cuenta)', { col: true }), DESC()],
        outputs: [out('id', 'Policy ID', 'ID de política', { mono: true })],
        genId: () => `p-${R.low(8)}`,
      },
    ],
  },
  // ------------------------------------------------------------ CodeBuild / CodePipeline
  {
    id: 'codebuild', cat: 'devtools', icon: 'build', cli: 'codebuild', label: L('CodeBuild'), desc: L('Build and test code', 'Compila y prueba código'),
    types: [{
      id: 'projects', label: L('Build projects', 'Proyectos de compilación'), singular: L('build project', 'proyecto de compilación'), cliList: 'list-projects', namePattern: '^[A-Za-z0-9][A-Za-z0-9_-]{1,254}$',
      fields: [sel('source', 'Source provider', 'Proveedor de origen', ['GitHub', 'GitLab', 'Bitbucket', 'Amazon S3', 'CodeCommit'], { col: true }), txt('repository', 'Repository URL', 'URL del repositorio', { req: true, def: 'https://github.com/example/app' }),
        sel('image', 'Environment image', 'Imagen de entorno', ['aws/codebuild/amazonlinux-x86_64-standard:5.0', 'aws/codebuild/standard:7.0', 'aws/codebuild/amazonlinux-aarch64-standard:3.0'], { col: true }), sel('compute', 'Compute', 'Cómputo', ['BUILD_GENERAL1_SMALL', 'BUILD_GENERAL1_MEDIUM', 'BUILD_GENERAL1_LARGE', 'BUILD_LAMBDA_2GB']),
        bool('privileged', 'Privileged (Docker builds)', 'Privilegiado (compilaciones Docker)', true), roleRef('role'), code('buildspec', 'Buildspec', 'Buildspec', { def: 'version: 0.2\nphases:\n  build:\n    commands:\n      - make test\n      - docker build -t $IMAGE .\n' }), num('builds_month', 'Build minutes / month', 'Minutos de compilación / mes', 300, { min: 0 })],
      actions: [{ id: 'start-build', label: L('Start build', 'Iniciar compilación'), icon: 'play_arrow', inc: 'builds' }],
      arn: (c) => `arn:aws:codebuild:${c.region}:${c.account}:project/${c.name}`,
      estimate: (d) => Math.max(0, (d.builds_month || 0) - 100) * 0.005,
    }],
  },
  {
    id: 'codepipeline', cat: 'devtools', icon: 'rocket_launch', cli: 'codepipeline', label: L('CodePipeline'), desc: L('Release software using continuous delivery', 'Publica software con entrega continua'),
    types: [{
      id: 'pipelines', label: L('Pipelines', 'Canalizaciones'), singular: L('pipeline', 'canalización'), cliList: 'list-pipelines', namePattern: '^[A-Za-z0-9.@_-]{1,100}$',
      fields: [sel('pipeline_type', 'Pipeline type', 'Tipo', ['V2', 'V1'], { col: true }), sel('source', 'Source', 'Origen', ['GitHub (via GitHub App)', 'Amazon ECR', 'Amazon S3', 'Bitbucket'], { col: true }), ref('build_project', 'Build stage (CodeBuild)', 'Etapa de compilación (CodeBuild)', 'codebuild.projects', { allowNone: true, onDelete: 'null' }),
        sel('deploy', 'Deploy provider', 'Proveedor de implementación', ['Amazon EKS', 'AWS CloudFormation', 'Amazon ECS', 'AWS CodeDeploy', 'Amazon S3', 'None']), bool('manual_approval', 'Manual approval before production', 'Aprobación manual antes de producción', true), roleRef('role')],
      outputs: [out('last_execution', 'Latest execution', 'Última ejecución', { col: true })],
      auto: () => ({ last_execution: 'Succeeded' }),
      status: { initial: 'Succeeded', via: 'InProgress', delay: 3000 },
      actions: [{ id: 'release', label: L('Release change', 'Publicar cambio'), icon: 'rocket_launch', via: 'InProgress', to: 'Succeeded', delay: 7000, set: { last_execution: 'Succeeded' } }],
      arn: (c) => `arn:aws:codepipeline:${c.region}:${c.account}:${c.name}`,
      estimate: (d) => (d.pipeline_type === 'V1' ? 1 : 2),
    }],
  },
  // ------------------------------------------------------------ Billing / Budgets
  {
    id: 'billing', cat: 'cost', icon: 'payments', cli: 'budgets', global: true, label: L('Billing and Cost Management'), desc: L('Cost Explorer, Budgets and Pricing Calculator', 'Cost Explorer, presupuestos y calculadora de precios'),
    extraNav: [{ label: L('Home', 'Inicio'), route: '#/billing', icon: 'home' }, { label: L('Cost Explorer'), route: '#/costexplorer', icon: 'bar_chart' }, { label: L('Pricing Calculator', 'Calculadora de precios'), route: '#/pricing', icon: 'receipt_long' }],
    types: [{
      id: 'budgets', label: L('Budgets', 'Presupuestos'), singular: L('budget', 'presupuesto'), cliList: 'describe-budgets', namePattern: '^[^:\\\\]{1,100}$', createLabel: L('Create budget', 'Crear presupuesto'),
      fields: [sel('budget_type', 'Budget type', 'Tipo de presupuesto', ['Cost budget', 'Usage budget', 'Savings Plans coverage', 'Reservation utilization'], { col: true }), sel('period', 'Period', 'Periodo', ['Monthly', 'Quarterly', 'Annually', 'Daily'], { col: true }),
        num('amount', 'Budgeted amount (USD)', 'Importe presupuestado (USD)', 1000, { min: 1, col: true }), multi('thresholds', 'Alert thresholds (% of budget)', 'Umbrales de alerta (% del presupuesto)', ['50', '80', '100', '120'], { def: ['80', '100'] }),
        sel('threshold_type', 'Trigger', 'Activador', ['Actual', 'Forecasted']), list('emails', 'Email recipients', 'Destinatarios de correo'), ref('sns_topic', 'Amazon SNS alerts', 'Alertas de Amazon SNS', 'sns.topics', { allowNone: true, onDelete: 'null', anyRegion: true }), fld('filters', 'Filters (Service, Region, Tag…)', 'Filtros (servicio, región, etiqueta…)', 'kv', { def: {} })],
      arn: (c) => `arn:aws:budgets::${c.account}:budget/${c.name}`,
    }],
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
    t.global = !!s.global;
    t.fields = t.fields || [];
    t.outputs = t.outputs || [];
    t.actions = t.actions || [];
    t.parentField = (t.fields.find((f) => f.parent) || {}).id || null;
    TYPES[t.key] = t;
  }
}
export const getType = (key) => TYPES[key];
export const getService = (id) => SERVICES.find((s) => s.id === id);
export const serviceShort = (s) => s.short || s.label.en;

// Tipos de recurso que referencian al tipo dado (para eliminaciones en cascada / restricción)
export function refsTo(typeKey) {
  const res = [];
  for (const t of Object.values(TYPES)) for (const f of t.fields) if (f.type === 'ref' && f.ref === typeKey) res.push({ type: t, field: f });
  return res;
}
// Evalúa si un campo debe mostrarse (showIf: [campo, valor1, valor2…])
export function fieldVisible(f, data) {
  if (!f.showIf) return true;
  const [dep, ...vals] = f.showIf;
  return vals.some((v) => (data || {})[dep] === v || (typeof v === 'boolean' && !!(data || {})[dep] === v));
}
// Siguiente versión menor de Kubernetes (EKS sólo permite subir de una en una)
export function nextEksVersion(v) {
  const [maj, min] = String(v).split('.').map(Number);
  const n = `${maj}.${min + 1}`;
  return EKS_VERSIONS.includes(n) ? n : null;
}
export function addonVersion(name, k8s) {
  return (EKS_ADDONS[name] || 'v1.0.0-eksbuild.1').replace('{k8s}', k8s || '1.34');
}
// Política de confianza que genera el asistente de "Crear rol"
export function trustPolicyFor(d, account, providerUrl) {
  switch (d.trusted_entity) {
    case 'AWS service': return jsonPolicy([{ Effect: 'Allow', Principal: { Service: d.service || 'ec2.amazonaws.com' }, Action: d.service === 'pods.eks.amazonaws.com' ? ['sts:AssumeRole', 'sts:TagSession'] : 'sts:AssumeRole' }]);
    case 'AWS account': return jsonPolicy([{ Effect: 'Allow', Principal: { AWS: `arn:aws:iam::${d.trusted_account || account}:root` }, Action: 'sts:AssumeRole', Condition: {} }]);
    case 'Web identity': {
      const p = providerUrl || d.oidc_provider || 'oidc.example.com';
      const cond = { StringEquals: { [`${p}:aud`]: p.includes('githubusercontent') ? 'sts.amazonaws.com' : 'sts.amazonaws.com' } };
      if (d.oidc_sub) (d.oidc_sub.includes('*') ? (cond.StringLike = { [`${p}:sub`]: d.oidc_sub }) : (cond.StringEquals[`${p}:sub`] = d.oidc_sub));
      return jsonPolicy([{ Effect: 'Allow', Principal: { Federated: `arn:aws:iam::${account}:oidc-provider/${p}` }, Action: 'sts:AssumeRoleWithWebIdentity', Condition: cond }]);
    }
    case 'SAML 2.0 federation': return jsonPolicy([{ Effect: 'Allow', Principal: { Federated: `arn:aws:iam::${account}:saml-provider/CorporateIdP` }, Action: 'sts:AssumeRoleWithSAML', Condition: { StringEquals: { 'SAML:aud': 'https://signin.aws.amazon.com/saml' } } }]);
    default: return d.custom_trust || '{}';
  }
}
export const formatAccount = (id) => String(id).replace(/^(\d{4})(\d{4})(\d{4})$/, '$1-$2-$3');
