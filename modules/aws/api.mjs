// =====================================================================
//  Simulador de la consola de AWS - API REST (montada en /api/aws/*)
//  Base de datos: la única de la plataforma (tablas aws_*), un mundo por usuario:
//  cuentas (Organizations), recursos por cuenta y región, eventos de CloudTrail y ajustes.
// =====================================================================
import { randomUUID } from 'node:crypto';
import {
  SERVICES, getType, refsTo, fieldVisible, helpers as R, REGION_CODES, azsOf, EKS_VERSIONS, EKS_EXTENDED, EKS_ADDONS,
  AWS_MANAGED_POLICIES, nextEksVersion, addonVersion, trustPolicyFor, regionFactor,
} from './public/js/registry.js';

const SCHEMA = `
CREATE TABLE IF NOT EXISTS aws_accounts (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  id TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL, alias TEXT,
  is_management INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL,
  PRIMARY KEY (user_id, id)
);
CREATE TABLE IF NOT EXISTS aws_resources (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  account_id TEXT NOT NULL, region TEXT NOT NULL,
  type TEXT NOT NULL, name TEXT NOT NULL, scope TEXT NOT NULL DEFAULT '',
  rid TEXT NOT NULL, arn TEXT, data TEXT NOT NULL DEFAULT '{}', status TEXT,
  pending_status TEXT, pending_until INTEGER,
  created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_aws_resources ON aws_resources(user_id, account_id, type, region);
CREATE TABLE IF NOT EXISTS aws_activity (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  account_id TEXT, region TEXT, ts TEXT NOT NULL, actor TEXT, event_name TEXT, event_source TEXT,
  type TEXT, name TEXT, rid TEXT, user_agent TEXT, error TEXT, details TEXT
);
CREATE INDEX IF NOT EXISTS ix_aws_activity ON aws_activity(user_id, account_id, id);
CREATE TABLE IF NOT EXISTS aws_settings (
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  key TEXT NOT NULL, value TEXT,
  PRIMARY KEY (user_id, key)
);
`;

// ---------------------------------------------------------------- Mensajes bilingües (con el código de error de AWS)
const MSG = {
  notFound: ['ResourceNotFoundException: The specified resource does not exist', 'ResourceNotFoundException: el recurso especificado no existe'],
  accountNotFound: ['Account {0} not found', 'No se encontró la cuenta {0}'],
  badRegion: ['InvalidParameterValue: Region "{0}" is not valid', 'InvalidParameterValue: la región "{0}" no es válida'],
  required: ['ValidationError: "{0}" is required', 'ValidationError: "{0}" es obligatorio'],
  nameInvalid: ['ValidationError: Name "{0}" is invalid. It must match {1}', 'ValidationError: el nombre "{0}" no es válido. Debe cumplir {1}'],
  exists: ['AlreadyExists: A {0} named "{1}" already exists', 'AlreadyExists: ya existe un recurso {0} llamado "{1}"'],
  existsGlobal: ['BucketAlreadyExists: The requested name "{0}" is not available. Names must be globally unique', 'BucketAlreadyExists: el nombre "{0}" no está disponible. Los nombres deben ser únicos a nivel global'],
  badOption: ['ValidationError: Invalid value "{1}" for "{0}"', 'ValidationError: valor no válido "{1}" para "{0}"'],
  badNumber: ['ValidationError: "{0}" must be a number between {1} and {2}', 'ValidationError: "{0}" debe ser un número entre {1} y {2}'],
  badPattern: ['ValidationError: "{0}" has an invalid format', 'ValidationError: "{0}" tiene un formato no válido'],
  badJson: ['MalformedPolicyDocument: "{0}" must be valid JSON', 'MalformedPolicyDocument: "{0}" debe ser un JSON válido'],
  refMissing: ['InvalidParameterValue: "{0}": resource "{1}" does not exist', 'InvalidParameterValue: "{0}": el recurso "{1}" no existe'],
  immutable: ['ValidationError: "{0}" cannot be changed after creation', 'ValidationError: "{0}" no se puede cambiar después de la creación'],
  inUse: ['DependencyViolation: Cannot delete "{0}": it is in use by {1}', 'DependencyViolation: no se puede eliminar "{0}": está en uso por {1}'],
  protected: ['OperationNotPermitted: "{0}" has termination/deletion protection enabled. Disable it first.', 'OperationNotPermitted: "{0}" tiene habilitada la protección contra terminación/eliminación. Deshabilítela primero.'],
  badAction: ['IncorrectState: Action "{0}" is not valid while the resource is {1}', 'IncorrectState: la acción "{0}" no es válida mientras el recurso está {1}'],
  unknownType: ['Unknown resource type "{0}"', 'Tipo de recurso desconocido "{0}"'],
  custom: ['{0}', '{1}'],
};
class ApiError extends Error { constructor(status, key, ...args) { super(key); this.status = status; this.key = key; this.args = args; } }
const fail = (status, en, es) => { throw new ApiError(status, 'custom', en, es ?? en); };
const fmt = (lang, key, args) => { const m = MSG[key] || [key, key]; let s = m[lang === 'es' ? 1 : 0]; args.forEach((a, i) => { s = s.replaceAll(`{${i}}`, a && typeof a === 'object' ? (a[lang] ?? a.en) : a); }); return s; };

const now = () => new Date().toISOString();
const MGMT_ACCOUNT = '123456789012';
const CLI_SVC = Object.fromEntries(SERVICES.map((s) => [s.id, s.cli]));
const pascal = (s) => String(s || '').replace(/(^|[\s_-])(\w)/g, (m, a, c) => c.toUpperCase()).replace(/[^\w]/g, '');

// ---------------------------------------------------------------- Utilidades de red (CIDR)
const ipToInt = (ip) => ip.split('.').reduce((a, o) => (a * 256) + Number(o), 0);
function parseCidr(c) {
  const m = /^(\d{1,3}(?:\.\d{1,3}){3})\/(\d{1,2})$/.exec(String(c || '').trim());
  if (!m) return null;
  const bits = Number(m[2]);
  const size = 2 ** (32 - bits);
  const start = Math.floor(ipToInt(m[1]) / size) * size;
  return { start, end: start + size - 1, bits, aligned: start === ipToInt(m[1]) };
}
const cidrContains = (outer, inner) => outer.start <= inner.start && inner.end <= outer.end;
const cidrOverlap = (a, b) => a.start <= b.end && b.start <= a.end;

function coerce(f, v) {
  if (v === undefined || v === null) return v;
  switch (f.type) {
    case 'number': return v === '' ? '' : Number(v);
    case 'bool': return v === true || v === 'true' || v === 1 || v === '1' || v === 'on';
    case 'list': case 'multi':
      if (Array.isArray(v)) return v.map((x) => String(x).trim()).filter(Boolean);
      return String(v).split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
    case 'kv':
      if (typeof v === 'object') return v;
      return Object.fromEntries(String(v).split(/[\n,]/).map((x) => x.trim()).filter(Boolean).map((p) => { const i = p.indexOf('='); return i < 0 ? [p, ''] : [p.slice(0, i).trim(), p.slice(i + 1).trim()]; }));
    default: return String(v);
  }
}
const isEmpty = (v) => v === undefined || v === null || v === '' || (Array.isArray(v) && v.length === 0);
const refById = (t) => !!t.idPrefix; // los recursos con ID de AWS (vpc-0…, sg-0…) se referencian por su ID
const refKey = (t, r) => (refById(t) ? r.rid : r.name);

// ---------------------------------------------------------------- Mundo de un usuario
function world(db, uid, username, opts = {}) {
  const tx = (fn) => db.transaction(fn)();
  const getSetting = (k, def = null) => { const r = db.prepare('SELECT value FROM aws_settings WHERE user_id=? AND key=?').get(uid, k); return r ? JSON.parse(r.value) : def; };
  const setSetting = (k, v) => db.prepare('INSERT INTO aws_settings(user_id,key,value) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value').run(uid, k, JSON.stringify(v));
  const userName = () => getSetting('iam_user', username);
  const actorArn = (acct) => `arn:aws:iam::${acct}:user/${userName()}`;
  const agent = opts.cli ? 'aws-cli/2.27.50 Python/3.13.4 Linux/6.1 exe/x86_64.amzn.2023 (CloudShell)' : 'AWS Internal (Management Console)';

  function settle() {
    db.prepare('UPDATE aws_resources SET status = pending_status, pending_status = NULL, pending_until = NULL WHERE user_id=? AND pending_until IS NOT NULL AND pending_until <= ?').run(uid, Date.now());
  }
  function rowToRes(r) {
    if (!r) return null;
    return { id: r.id, account_id: r.account_id, region: r.region, type: r.type, name: r.name, rid: r.rid, arn: r.arn, scope: r.scope, data: JSON.parse(r.data), status: r.status, transitioning: !!r.pending_status, target_status: r.pending_status, created_by: r.created_by, created_at: r.created_at, updated_at: r.updated_at };
  }
  // ---- cuentas
  const accountRow = (a) => a && ({ id: a.id, name: a.name, email: a.email, alias: a.alias, is_management: !!a.is_management, created_at: a.created_at });
  const listAccounts = () => db.prepare('SELECT * FROM aws_accounts WHERE user_id=? ORDER BY is_management DESC, name').all(uid).map(accountRow);
  function getAccount(acct) {
    const a = db.prepare('SELECT * FROM aws_accounts WHERE user_id=? AND id=?').get(uid, acct);
    if (!a) throw new ApiError(404, 'accountNotFound', acct);
    return accountRow(a);
  }
  function log(acct, region, verb, t, r, details = {}, error = null) {
    const svc = t ? CLI_SVC[t.service] : 'organizations';
    const ev = eventName(verb, t);
    db.prepare('INSERT INTO aws_activity(user_id,account_id,region,ts,actor,event_name,event_source,type,name,rid,user_agent,error,details) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)')
      .run(uid, acct, region === 'global' ? 'us-east-1' : region, now(), actorArn(acct), ev, `${t?.cliSvc || svc}.amazonaws.com`, t ? t.key : 'account', r?.name || '', r?.rid || '', agent, error, JSON.stringify(details));
  }
  function eventName(verb, t) {
    if (!t) return verb;
    const special = {
      'ec2.instances': { create: 'RunInstances', delete: 'TerminateInstances', start: 'StartInstances', stop: 'StopInstances', reboot: 'RebootInstances', terminate: 'TerminateInstances' },
      'eks.clusters': { upgrade: 'UpdateClusterVersion', 'associate-oidc': 'CreateOpenIDConnectProvider', update: 'UpdateClusterConfig' },
      'eks.nodegroups': { create: 'CreateNodegroup', delete: 'DeleteNodegroup', scale: 'UpdateNodegroupConfig', upgrade: 'UpdateNodegroupVersion', update: 'UpdateNodegroupConfig' },
      's3.buckets': { create: 'CreateBucket', delete: 'DeleteBucket', update: 'PutBucketPolicy', empty: 'DeleteObjects' },
      's3.objects': { create: 'PutObject', delete: 'DeleteObject' },
      'rds.instances': { create: 'CreateDBInstance', delete: 'DeleteDBInstance', update: 'ModifyDBInstance', start: 'StartDBInstance', stop: 'StopDBInstance', reboot: 'RebootDBInstance', snapshot: 'CreateDBSnapshot' },
      'iam.oidc': { create: 'CreateOpenIDConnectProvider', delete: 'DeleteOpenIDConnectProvider' },
      'acm.certificates': { create: 'RequestCertificate', renew: 'RenewCertificate' },
      'cloudwatch.alarms': { create: 'PutMetricAlarm', update: 'PutMetricAlarm', delete: 'DeleteAlarms', 'set-state': 'SetAlarmState' },
      'route53.records': { create: 'ChangeResourceRecordSets', update: 'ChangeResourceRecordSets', delete: 'ChangeResourceRecordSets' },
      'lambda.functions': { invoke: 'Invoke', update: 'UpdateFunctionConfiguration' },
      'stepfunctions.statemachines': { 'start-execution': 'StartExecution' },
      'kms.keys': { 'schedule-deletion': 'ScheduleKeyDeletion', 'cancel-deletion': 'CancelKeyDeletion', enable: 'EnableKey', disable: 'DisableKey' },
    }[t.key] || {};
    if (special[verb]) return special[verb];
    const noun = pascal(t.singular.en);
    const v = { create: 'Create', update: 'Update', delete: 'Delete' }[verb];
    return v ? `${v}${noun}` : `${pascal(verb)}${noun}`;
  }
  // ---- recursos
  function listResources(acct, type, region) {
    settle();
    const args = [uid, acct]; let sql = 'SELECT * FROM aws_resources WHERE user_id=? AND account_id=?';
    if (type) { sql += ' AND type=?'; args.push(type); }
    if (region && region !== 'all') {
      const t = type && getType(type);
      if (t && t.global) { /* los globales no dependen de la región */ } else { sql += ' AND region IN (?, ?)'; args.push(region, 'global'); }
    }
    const rows = db.prepare(sql + ' ORDER BY type, name').all(...args).map(rowToRes);
    if (type === 'iam.policies') {
      const holders = db.prepare("SELECT data FROM aws_resources WHERE user_id=? AND account_id=? AND type IN ('iam.roles','iam.users','iam.groups')").all(uid, acct).map((x) => JSON.parse(x.data));
      for (const p of rows) p.data.attachments = holders.filter((h) => (h.customer_policies || []).includes(p.name)).length;
    }
    return rows;
  }
  function getResource(acct, id) {
    settle();
    const r = rowToRes(db.prepare('SELECT * FROM aws_resources WHERE user_id=? AND account_id=? AND id=?').get(uid, acct, Number(id)));
    if (!r) throw new ApiError(404, 'notFound');
    return r;
  }
  // Busca un recurso por nombre o ID de AWS dentro de la cuenta (y la región, salvo que el tipo sea global)
  function findRef(acct, region, typeKey, value, { anyRegion = false, scope = null } = {}) {
    const t = getType(typeKey);
    settle();
    const reg = t.global ? 'global' : region;
    let sql = 'SELECT * FROM aws_resources WHERE user_id=? AND account_id=? AND type=? AND (name=? OR rid=?)';
    const args = [uid, acct, typeKey, value, value];
    if (!anyRegion) { sql += ' AND region=?'; args.push(reg); }
    if (scope) { sql += ' AND scope=?'; args.push(scope); }
    return rowToRes(db.prepare(sql + ' ORDER BY id LIMIT 1').get(...args));
  }
  function resolveRefs(acct, region, t, data, fieldsToCheck) {
    for (const f of fieldsToCheck) {
      const v = data[f.id];
      if (isEmpty(v)) continue;
      if (f.type === 'ref') {
        const r = findRef(acct, region, f.ref, v, { anyRegion: !!f.anyRegion || (t.global && !getType(f.ref).global) });
        if (!r) throw new ApiError(400, 'refMissing', f.label, v);
        data[f.id] = refKey(getType(f.ref), r);
      } else if (f.refList) {
        const scope = f.refList === 'vpc.securitygroups' && data.vpc ? data.vpc : null;
        data[f.id] = v.map((x) => {
          const r = findRef(acct, region, f.refList, x, { scope }) || (scope ? null : null);
          if (!r) {
            const code = f.refList === 'vpc.subnets' ? 'InvalidSubnetID.NotFound' : 'InvalidGroup.NotFound';
            fail(400, `${code}: The ${f.refList === 'vpc.subnets' ? 'subnet' : 'security group'} '${x}' does not exist${scope ? ` in VPC '${scope}'` : ''}`, `${code}: ${f.refList === 'vpc.subnets' ? 'la subred' : 'el grupo de seguridad'} '${x}' no existe${scope ? ` en la VPC '${scope}'` : ''}`);
          }
          return r.rid;
        });
      }
    }
  }

  function validate(acct, region, t, input, existing) {
    const data = {};
    const src = input || {};
    for (const f of t.fields) {
      let v = coerce(f, src[f.id]);
      if (isEmpty(v) && !existing && f.def !== undefined && f.type !== 'bool' && !(f.type === 'ref' && f.allowNone)) v = Array.isArray(f.def) ? [...f.def] : (typeof f.def === 'object' ? { ...f.def } : f.def);
      if (f.type === 'bool' && v === undefined) v = existing ? !!existing.data[f.id] : !!f.def;
      data[f.id] = v;
    }
    const visible = [];
    for (const f of t.fields) {
      const label = f.label;
      const v = data[f.id];
      if (!fieldVisible(f, data)) { if (f.type !== 'bool') data[f.id] = isEmpty(v) ? (f.type === 'list' || f.type === 'multi' ? [] : '') : v; continue; }
      if (f.req && isEmpty(v)) throw new ApiError(400, 'required', label);
      if (isEmpty(v)) { data[f.id] = f.type === 'list' || f.type === 'multi' ? [] : f.type === 'kv' ? {} : ''; continue; }
      if (f.type === 'number' && (Number.isNaN(v) || (f.min !== undefined && v < f.min) || (f.max !== undefined && v > f.max))) throw new ApiError(400, 'badNumber', label, f.min ?? '-∞', f.max ?? '∞');
      if (f.type === 'select' && f.options.length && !f.options.includes(v) && !(f.regional && /^[a-z]{2}-[a-z]+-\d[a-z]$/.test(v))) throw new ApiError(400, 'badOption', label, v);
      if (f.type === 'multi' && f.options.length) for (const x of v) if (!f.options.includes(x)) throw new ApiError(400, 'badOption', label, x);
      if (f.pattern && !new RegExp(f.pattern).test(String(v))) throw new ApiError(400, 'badPattern', label);
      if (f.json) { try { JSON.parse(v); } catch { throw new ApiError(400, 'badJson', label); } }
      if (existing && f.imm && JSON.stringify(existing.data[f.id] ?? '') !== JSON.stringify(v ?? '') && !(f.type === 'ref' && JSON.stringify(existing.data[f.id]) === JSON.stringify(findRef(acct, region, f.ref, v)?.rid))) throw new ApiError(400, 'immutable', label);
      visible.push(f);
    }
    resolveRefs(acct, region, t, data, visible);
    return data;
  }

  // ---- comprobaciones realistas por tipo (después de validar los campos)
  function check(acct, region, t, name, data, existing) {
    const es = (en, esTxt) => fail(400, en, esTxt);
    const get = (typeKey, v, o) => (v ? findRef(acct, region, typeKey, v, o) : null);
    switch (t.key) {
      case 'vpc.vpcs': {
        const c = parseCidr(data.cidr);
        if (!c || c.bits < 16 || c.bits > 28) es(`InvalidVpc.Range: The CIDR '${data.cidr}' is invalid. The block size must be between /16 and /28`, `InvalidVpc.Range: el CIDR '${data.cidr}' no es válido. El tamaño del bloque debe estar entre /16 y /28`);
        if (!c.aligned) es(`InvalidParameterValue: Value (${data.cidr}) for parameter cidrBlock is invalid. This is not a valid CIDR block`, `InvalidParameterValue: el valor (${data.cidr}) no es un bloque CIDR válido (no está alineado)`);
        break;
      }
      case 'vpc.subnets': {
        const vpc = get('vpc.vpcs', data.vpc);
        const c = parseCidr(data.cidr), v = parseCidr(vpc?.data.cidr);
        if (!data.availability_zone.startsWith(region)) es(`InvalidParameterValue: Value (${data.availability_zone}) for parameter availabilityZone is invalid. Subnets can currently only be created in the following availability zones: ${azsOf(region).join(', ')}`, `InvalidParameterValue: la zona ${data.availability_zone} no pertenece a la región ${region} (${azsOf(region).join(', ')})`);
        if (!c || !c.aligned) es(`InvalidSubnet.Range: The CIDR '${data.cidr}' is invalid`, `InvalidSubnet.Range: el CIDR '${data.cidr}' no es válido`);
        if (c.bits < 16 || c.bits > 28) es(`InvalidSubnet.Range: The CIDR '${data.cidr}' is invalid. Subnet size must be between /16 and /28`, `InvalidSubnet.Range: el tamaño de la subred debe estar entre /16 y /28`);
        if (v && !cidrContains(v, c)) es(`InvalidSubnet.Range: The CIDR '${data.cidr}' is not within the VPC CIDR '${vpc.data.cidr}'`, `InvalidSubnet.Range: el CIDR '${data.cidr}' no está dentro del CIDR de la VPC '${vpc.data.cidr}'`);
        for (const s of listResources(acct, 'vpc.subnets', region)) {
          if (s.data.vpc === data.vpc && (!existing || s.id !== existing.id) && cidrOverlap(parseCidr(s.data.cidr), c)) es(`InvalidSubnet.Conflict: The CIDR '${data.cidr}' conflicts with another subnet (${s.rid} ${s.data.cidr})`, `InvalidSubnet.Conflict: el CIDR '${data.cidr}' se solapa con otra subred (${s.rid} ${s.data.cidr})`);
        }
        break;
      }
      case 'ec2.volumes': if (!data.availability_zone.startsWith(region)) es(`InvalidParameterValue: Availability Zone ${data.availability_zone} is not in ${region}`, `InvalidParameterValue: la zona ${data.availability_zone} no está en ${region}`); break;
      case 'ec2.instances': {
        const subnets = listResources(acct, 'vpc.subnets', region).filter((s) => s.data.vpc === data.vpc);
        if (!data.subnet) { if (!subnets.length) es(`VPCIdNotSpecified/MissingInput: VPC ${data.vpc} has no subnets in ${region}`, `MissingInput: la VPC ${data.vpc} no tiene subredes en ${region}`); data.subnet = subnets[0].rid; }
        const sn = subnets.find((s) => s.rid === data.subnet);
        if (!sn) es(`InvalidParameter: Security group and subnet belong to different networks (subnet ${data.subnet} is not in ${data.vpc})`, `InvalidParameter: la subred ${data.subnet} no pertenece a la VPC ${data.vpc}`);
        data.__az = sn.data.availability_zone; data.__cidr = sn.data.cidr;
        break;
      }
      case 'eks.clusters': {
        const role = get('iam.roles', data.role);
        if (role && !String(role.data.assume_role_policy || '').includes('eks.amazonaws.com')) es(`InvalidParameterException: Role ${role.arn} cannot be assumed by the Amazon EKS service principal (eks.amazonaws.com)`, `InvalidParameterException: el servicio de EKS (eks.amazonaws.com) no puede asumir el rol ${role.arn}; revisa su política de confianza`);
        const sns = (data.subnets || []).map((s) => findRef(acct, region, 'vpc.subnets', s));
        if (sns.some((s) => s && s.data.vpc !== data.vpc)) es('InvalidParameterException: Subnets must all belong to the same VPC as the cluster', 'InvalidParameterException: todas las subredes deben pertenecer a la VPC del clúster');
        if (new Set(sns.map((s) => s?.data.availability_zone)).size < 2) es('InvalidParameterException: Subnets specified must be in at least two different AZs', 'InvalidParameterException: las subredes deben estar en al menos dos zonas de disponibilidad distintas');
        if (existing && existing.data.version !== data.version) es('InvalidParameterException: Use the "Upgrade version" action (UpdateClusterVersion) to change the Kubernetes version', 'InvalidParameterException: usa la acción «Actualizar versión» (UpdateClusterVersion) para cambiar la versión de Kubernetes');
        break;
      }
      case 'eks.nodegroups': {
        const cl = get('eks.clusters', data.cluster);
        if (!existing && cl.status !== 'ACTIVE') es(`ResourceInUseException: Cluster ${cl.name} is in ${cl.status} state; node groups can only be created on ACTIVE clusters`, `ResourceInUseException: el clúster ${cl.name} está en ${cl.status}; los grupos de nodos sólo se crean en clústeres ACTIVE`);
        if (!(data.min_size <= data.desired && data.desired <= data.max_size)) es(`InvalidParameterException: Minimum (${data.min_size}) ≤ desired (${data.desired}) ≤ maximum (${data.max_size}) is required`, `InvalidParameterException: debe cumplirse mínimo (${data.min_size}) ≤ deseado (${data.desired}) ≤ máximo (${data.max_size})`);
        const [cm, cn] = cl.data.version.split('.').map(Number); const [nm, nn] = data.version.split('.').map(Number);
        if (nm * 100 + nn > cm * 100 + cn) es(`InvalidParameterException: Requested Nodegroup release version ${data.version} is newer than the cluster version ${cl.data.version}`, `InvalidParameterException: la versión del grupo de nodos ${data.version} es más nueva que la del clúster ${cl.data.version}`);
        if (cn - nn > 3) es(`InvalidParameterException: Node version ${data.version} is more than 3 minor versions behind the control plane (${cl.data.version})`, `InvalidParameterException: la versión de los nodos ${data.version} está más de 3 versiones menores por detrás del plano de control (${cl.data.version})`);
        const role = get('iam.roles', data.node_role);
        if (role && !String(role.data.assume_role_policy || '').includes('ec2.amazonaws.com')) es(`InvalidParameterException: Node role ${role.arn} must trust ec2.amazonaws.com`, `InvalidParameterException: el rol de los nodos ${role.arn} debe confiar en ec2.amazonaws.com`);
        if (!(data.subnets || []).length) data.subnets = [...(cl.data.subnets || [])];
        break;
      }
      case 'eks.addons': {
        const cl = get('eks.clusters', data.cluster);
        if (!EKS_ADDONS[name]) es(`InvalidParameterException: Addon ${name} specified is not supported (${Object.keys(EKS_ADDONS).join(', ')})`, `InvalidParameterException: el complemento ${name} no está soportado (${Object.keys(EKS_ADDONS).join(', ')})`);
        if (!existing && cl.status !== 'ACTIVE') es(`ResourceInUseException: Cluster ${cl.name} is not ACTIVE`, `ResourceInUseException: el clúster ${cl.name} no está ACTIVE`);
        if (!data.addon_version) data.addon_version = addonVersion(name, cl.data.version);
        break;
      }
      case 'eks.access': {
        const cl = get('eks.clusters', data.cluster);
        if (cl.data.auth_mode === 'ConfigMap') es('InvalidRequestException: The cluster authentication mode must include the EKS API to use access entries', 'InvalidRequestException: el modo de autenticación del clúster debe incluir la API de EKS para usar entradas de acceso');
        break;
      }
      case 'eks.podidentity': {
        const role = get('iam.roles', data.role);
        if (role && !String(role.data.assume_role_policy || '').includes('pods.eks.amazonaws.com')) es(`InvalidParameterException: Role ${role.arn} must trust pods.eks.amazonaws.com (sts:AssumeRole and sts:TagSession)`, `InvalidParameterException: el rol ${role.arn} debe confiar en pods.eks.amazonaws.com (sts:AssumeRole y sts:TagSession)`);
        break;
      }
      case 'iam.policies': case 'organizations.scps': {
        const d = JSON.parse(data.document);
        const st = Array.isArray(d.Statement) ? d.Statement : d.Statement ? [d.Statement] : null;
        if (!d.Version || !st) es('MalformedPolicyDocument: Policy document must contain "Version" and "Statement"', 'MalformedPolicyDocument: la política debe tener "Version" y "Statement"');
        if (!['2012-10-17', '2008-10-17'].includes(d.Version)) es(`MalformedPolicyDocument: The policy failed legacy parsing (Version "${d.Version}")`, `MalformedPolicyDocument: versión de política no válida ("${d.Version}")`);
        for (const s of st) {
          if (!['Allow', 'Deny'].includes(s.Effect)) es('MalformedPolicyDocument: Each statement must have Effect "Allow" or "Deny"', 'MalformedPolicyDocument: cada declaración debe tener Effect "Allow" o "Deny"');
          if (!s.Action && !s.NotAction) es('MalformedPolicyDocument: Policy statement must contain actions', 'MalformedPolicyDocument: la declaración debe contener acciones (Action)');
          if (t.key === 'iam.policies' && !s.Resource && !s.NotResource) es('MalformedPolicyDocument: Policy statement must contain resources', 'MalformedPolicyDocument: la declaración debe contener recursos (Resource)');
        }
        break;
      }
      case 'iam.roles': case 'iam.users': case 'iam.groups': {
        for (const p of data.customer_policies || []) if (!findRef(acct, 'global', 'iam.policies', p)) es(`NoSuchEntity: Policy arn:aws:iam::${acct}:policy/${p} does not exist or is not attachable`, `NoSuchEntity: la política arn:aws:iam::${acct}:policy/${p} no existe`);
        if (t.key === 'iam.users') for (const g of data.groups || []) if (!findRef(acct, 'global', 'iam.groups', g)) es(`NoSuchEntity: The group with name ${g} cannot be found`, `NoSuchEntity: no existe el grupo ${g}`);
        if (t.key === 'iam.roles') {
          if (data.trusted_entity === 'Web identity' && !data.oidc_provider) es('ValidationError: Select an identity provider for web identity roles', 'ValidationError: elige un proveedor de identidad para un rol de identidad web');
          if (data.trusted_entity === 'Custom trust policy') { const d = JSON.parse(data.custom_trust || '{}'); if (!d.Statement) es('MalformedPolicyDocument: Trust policy must contain "Statement"', 'MalformedPolicyDocument: la política de confianza debe contener "Statement"'); }
          data.assume_role_policy = trustPolicyFor(data, acct, data.oidc_provider);
          data.trusted = data.trusted_entity === 'AWS service' ? `AWS Service: ${String(data.service).split('.')[0]}` : data.trusted_entity === 'Web identity' ? `Identity Provider: ${String(data.oidc_provider).split('/')[0]}` : data.trusted_entity === 'AWS account' ? `Account: ${data.trusted_account || acct}` : data.trusted_entity;
        }
        break;
      }
      case 'route53.records': {
        const zone = String(data.zone).replace(/\.$/, '');
        const n = String(name).replace(/\.$/, '');
        if (n !== zone && !n.endsWith('.' + zone)) es(`InvalidChangeBatch: RRSet with DNS name ${n}. is not permitted in zone ${zone}.`, `InvalidChangeBatch: el registro ${n}. no está permitido en la zona ${zone}.`);
        if (data.record_type === 'CNAME' && n === zone) es(`InvalidChangeBatch: RRSet of type CNAME with DNS name ${n}. is not permitted at apex in zone ${zone}.`, `InvalidChangeBatch: no se permite un CNAME en el ápice de la zona ${zone}. (usa un alias A)`);
        if (data.record_type === 'A' && !data.alias && !/^(\d{1,3}\.){3}\d{1,3}(\s*,\s*(\d{1,3}\.){3}\d{1,3})*$/.test(data.value)) es(`InvalidChangeBatch: ARRDATAIllegalIPv4Address: Value is not a valid IPv4 address: ${data.value}`, `InvalidChangeBatch: el valor no es una IPv4 válida: ${data.value}. Para un balanceador usa Alias`);
        if (data.routing !== 'Simple' && !data.set_id) es('InvalidChangeBatch: A set identifier is required for non-simple routing policies', 'InvalidChangeBatch: las políticas de enrutamiento no simples requieren un identificador de registro');
        break;
      }
      case 'rds.instances': case 'rds.clusters': case 'docdb.clusters': case 'mq.brokers':
        if (data.master_password !== undefined && String(data.master_password || data.password || '').length < 8) es('InvalidParameterValue: The parameter MasterUserPassword is not a valid password because it is shorter than 8 characters', 'InvalidParameterValue: la contraseña maestra debe tener al menos 8 caracteres');
        if (t.key === 'mq.brokers' && String(data.password || '').length < 12) es('BadRequestException: Broker passwords must be at least 12 characters', 'BadRequestException: la contraseña del agente debe tener al menos 12 caracteres');
        break;
      case 'sqs.queues': case 'sns.topics': {
        const fifo = (data.queue_type || data.topic_type) === 'FIFO';
        if (fifo !== name.endsWith('.fifo')) es(fifo ? 'InvalidParameterValue: The name of a FIFO queue/topic can only include alphanumeric characters, hyphens, or underscores, must end with .fifo suffix' : 'InvalidParameterValue: Only FIFO queues/topics can have a name ending in .fifo', fifo ? 'InvalidParameterValue: el nombre de una cola/tema FIFO debe terminar en .fifo' : 'InvalidParameterValue: sólo las colas/temas FIFO pueden terminar en .fifo');
        if (data.dlq) { const q = get('sqs.queues', data.dlq); if (q && q.data.queue_type !== data.queue_type) es('InvalidParameterValue: Dead-letter target owner and queue type must match (Standard/FIFO)', 'InvalidParameterValue: la cola de mensajes fallidos debe ser del mismo tipo (Standard/FIFO)'); if (q && q.name === name) es('InvalidParameterValue: A queue cannot be its own dead-letter queue', 'InvalidParameterValue: una cola no puede ser su propia cola de mensajes fallidos'); }
        break;
      }
      case 'stepfunctions.statemachines': {
        const d = JSON.parse(data.definition);
        if (!d.StartAt || !d.States || !d.States[d.StartAt]) es(`InvalidDefinition: Invalid State Machine Definition: 'MISSING_TRANSITION_TARGET: Missing 'Next' target: ${d.StartAt || '(StartAt)'}'`, `InvalidDefinition: definición no válida: StartAt "${d.StartAt || ''}" no existe en States`);
        for (const [k, s] of Object.entries(d.States)) if (s.Next && !d.States[s.Next]) es(`InvalidDefinition: MISSING_TRANSITION_TARGET: Missing 'Next' target: ${s.Next} at /States/${k}/Next`, `InvalidDefinition: falta el estado de destino "${s.Next}" en /States/${k}/Next`);
        break;
      }
      case 'autoscaling.groups':
        if (!(data.min_size <= data.desired && data.desired <= data.max_size)) es('ValidationError: Desired capacity must be between min and max size', 'ValidationError: la capacidad deseada debe estar entre el mínimo y el máximo');
        break;
      case 'elb.listeners': {
        const proto = name.split(':')[0];
        if (['HTTPS', 'TLS'].includes(proto) && !data.certificate) es('CertificateNotFound: A certificate must be specified for HTTPS/TLS listeners', 'CertificateNotFound: los agentes de escucha HTTPS/TLS necesitan un certificado');
        if (data.default_action === 'forward' && !data.target_group) es('ValidationError: A target group must be specified for forward actions', 'ValidationError: la acción forward necesita un grupo de destino');
        if (data.certificate) { const c = get('acm.certificates', data.certificate); if (c && c.status !== 'ISSUED') es(`UnsupportedCertificate: The certificate ${c.arn} must be ISSUED (current status ${c.status})`, `UnsupportedCertificate: el certificado ${c.name} debe estar ISSUED (estado actual ${c.status})`); }
        break;
      }
      case 'apigateway.domains': {
        const c = get('acm.certificates', data.certificate);
        if (c && c.status !== 'ISSUED') es(`BadRequestException: Certificate ${c.name} is not ISSUED`, `BadRequestException: el certificado ${c.name} no está emitido (ISSUED)`);
        break;
      }
      case 'apigateway.authorizers':
        if (data.authorizer_type === 'JWT' && (!data.issuer || !(data.audience || []).length)) es('BadRequestException: JWT authorizers require an issuer URL and at least one audience', 'BadRequestException: un autorizador JWT necesita la URL del emisor y al menos una audiencia');
        if (data.authorizer_type === 'JWT' && !/^https:\/\//.test(data.issuer)) es('BadRequestException: Issuer must be an https URL', 'BadRequestException: el emisor debe ser una URL https');
        break;
      case 'acm.certificates': if (data.cert_type === 'Amazon issued (public)' && /\.(local|internal|corp)$/.test(name)) es(`InvalidDomainValidationOptionsException: Domain ${name} is not a public domain`, `InvalidDomainValidationOptionsException: ${name} no es un dominio público`); break;
      case 'secretsmanager.secrets': if (data.rotation && !data.rotation_lambda && !/RDS|DocumentDB|Redshift/.test(data.secret_type)) es('InvalidRequestException: A rotation function is required for this secret type', 'InvalidRequestException: este tipo de secreto necesita una función de rotación'); break;
      default:
    }
  }

  function genRid(t, c) {
    if (t.genId) return t.genId(c);
    if (t.idPrefix) return R.awsId(t.idPrefix);
    if (t.autoName) return t.key === 'iam.accesskeys' ? `AKIA${R.up(16)}` : randomUUID();
    return c.name;
  }
  function regionOf(t, region) {
    if (t.global) return 'global';
    if (!REGION_CODES.includes(region)) throw new ApiError(400, 'badRegion', region);
    return region;
  }

  function createResource(acct, typeKey, name, input, region, o = {}) {
    const t = getType(typeKey);
    if (!t) throw new ApiError(400, 'unknownType', typeKey);
    getAccount(acct);
    region = regionOf(t, region);
    const data = validate(acct, region, t, input, null);
    name = (name ?? '').toString().trim();
    if (t.nameOptions && !t.nameOptions.includes(name) && t.key !== 'eks.addons') throw new ApiError(400, 'badOption', t.nameLabel || { en: 'Name', es: 'Nombre' }, name);
    check(acct, region, t, name, data, null);
    const ctx = { account: acct, region, name, d: data, vpcCidr: data.__cidr || null };
    const rid = o.rid || genRid(t, ctx);
    if (!name && (t.autoName || t.freeName)) name = t.autoName ? rid : (o.allowEmpty ? rid : rid);
    if (!name) throw new ApiError(400, 'required', t.nameLabel || { en: 'Name', es: 'Nombre' });
    const re = t.namePattern || (t.autoName || t.freeName ? '^.{1,255}$' : '^[a-zA-Z0-9][\\w.-]{0,127}$');
    if (!t.autoName && name !== rid && !new RegExp(re).test(name)) throw new ApiError(400, 'nameInvalid', name, re);
    const scope = t.scope ? String(t.scope(data) ?? '') : t.parentField ? String(data[t.parentField] ?? '') : '';
    if (t.globalName) {
      if (db.prepare('SELECT 1 FROM aws_resources WHERE user_id=? AND type=? AND name=?').get(uid, typeKey, name)) throw new ApiError(409, 'existsGlobal', name);
    } else if (!t.freeName && db.prepare('SELECT 1 FROM aws_resources WHERE user_id=? AND account_id=? AND region=? AND type=? AND scope=? AND name=?').get(uid, acct, region, typeKey, scope, name)) {
      throw new ApiError(409, 'exists', t.singular, name);
    }
    ctx.id = rid; ctx.name = name;
    if (data.__az) { delete data.__cidr; }
    if (t.auto) Object.assign(data, t.auto({ ...data, __name: name }, ctx) || {});
    if (data.__az) { data.availability_zone = data.__az; delete data.__az; }
    if (t.derive) Object.assign(data, t.derive({ ...data, __name: name }, ctx) || {});
    if (t.idPrefix || t.genId) data.id = rid;
    if (t.key === 'vpc.vpcs' && data.is_default === undefined) data.is_default = !!o.isDefault;
    for (const a of t.actions) if (a.inc) data[a.inc] = data[a.inc] ?? 0;
    const arn = t.arn ? t.arn(ctx) : null;
    const st = t.status;
    const ts = now();
    const status = st ? (st.via || st.initial) : null;
    const pending = st && st.via && st.via !== st.initial ? st.initial : null;
    const until = pending ? Date.now() + (o.instant ? 0 : (st.delay || 3500)) : null;
    const info = db.prepare('INSERT INTO aws_resources(user_id,account_id,region,type,name,scope,rid,arn,data,status,pending_status,pending_until,created_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)')
      .run(uid, acct, region, typeKey, name, scope, rid, arn, JSON.stringify(data), status, pending, until, o.by || actorArn(acct), ts, ts);
    const id = Number(info.lastInsertRowid);
    if (!o.quiet) log(acct, region, 'create', t, { name, rid }, { scope });
    afterCreate(acct, region, t, { id, name, rid, data }, o);
    return getResource(acct, id);
  }
  // Efectos secundarios realistas al crear
  function afterCreate(acct, region, t, r, o) {
    if (t.key === 'vpc.vpcs' && !o.noDefaults) {
      // Toda VPC nueva trae su tabla de enrutamiento principal, su ACL de red y su grupo de seguridad "default"
      const q = { quiet: true, instant: true, by: o.by };
      createResource(acct, 'vpc.routetables', `${r.name}-main`, { vpc: r.rid, main: true, routes: ['local'] }, region, q);
      createResource(acct, 'vpc.nacls', `${r.name}-default`, { vpc: r.rid, is_default: true }, region, q);
      createResource(acct, 'vpc.securitygroups', 'default', { vpc: r.rid, description: 'default VPC security group', inbound: ['all:-1:self'], outbound: ['all:-1:0.0.0.0/0'] }, region, q);
    }
    if (t.key === 'organizations.accounts' && !o.noAccount) {
      db.prepare('INSERT OR IGNORE INTO aws_accounts(user_id,id,name,email,alias,is_management,created_at) VALUES(?,?,?,?,?,0,?)').run(uid, r.rid, r.name, r.data.email, r.name.toLowerCase().replace(/[^a-z0-9-]/g, '-'), now());
      seedAccountBaseline(r.rid);
    }
    if (t.key === 'ec2.volumes' && r.data.attached_to) { /* nada: sólo referencia */ }
  }

  function updateResource(acct, id, input) {
    const existing = getResource(acct, id);
    const t = getType(existing.type);
    const merged = { ...existing.data, ...(input || {}) };
    const data = validate(acct, existing.region, t, merged, existing);
    check(acct, existing.region, t, existing.name, data, existing);
    for (const o of t.outputs) if (existing.data[o.id] !== undefined && !(t.key === 'iam.roles' && ['assume_role_policy', 'trusted'].includes(o.id))) data[o.id] = data[o.id] ?? existing.data[o.id];
    for (const o of t.outputs) if (existing.data[o.id] !== undefined && data[o.id] === undefined) data[o.id] = existing.data[o.id];
    for (const k of ['id', 'is_default', 'availability_zone']) if (existing.data[k] !== undefined && !t.fields.some((f) => f.id === k)) data[k] = existing.data[k];
    for (const a of t.actions) if (a.inc && existing.data[a.inc] !== undefined) data[a.inc] = existing.data[a.inc];
    if (t.derive) Object.assign(data, t.derive({ ...data, __name: existing.name }, { account: acct, region: existing.region, id: existing.rid, name: existing.name }) || {});
    if (t.key === 'ssm.parameters') data.version = (Number(existing.data.version) || 1) + (existing.data.value !== data.value ? 1 : 0);
    if (t.key === 'iam.policies' && existing.data.document !== data.document) data.default_version = `v${Number(String(existing.data.default_version || 'v1').slice(1)) + 1}`;
    if (t.key === 'ec2.templates') data.version = (Number(existing.data.version) || 1) + 1;
    const scope = t.scope ? String(t.scope(data) ?? '') : t.parentField ? String(data[t.parentField] ?? '') : '';
    db.prepare('UPDATE aws_resources SET data=?, scope=?, updated_at=? WHERE user_id=? AND id=?').run(JSON.stringify(data), scope, now(), uid, existing.id);
    log(acct, existing.region, 'update', t, existing, { changed: Object.keys(input || {}).filter((k) => JSON.stringify(input[k]) !== JSON.stringify(existing.data[k])) });
    return getResource(acct, id);
  }

  // Recursos que referencian a r (por campo ref o por lista de IDs)
  function children(acct, r) {
    const t = getType(r.type);
    const key = refKey(t, r);
    const out = [];
    for (const { type: ct, field } of refsTo(r.type)) {
      for (const c of listResources(acct, ct.key, t.global || ct.global || field.anyRegion ? 'all' : r.region)) {
        if (!t.global && !ct.global && !field.anyRegion && c.region !== r.region) continue;
        const v = c.data[field.id];
        if (Array.isArray(v) ? v.includes(key) : v === key) out.push({ c, ct, field });
      }
    }
    for (const ct of Object.values(SERVICES.flatMap((s) => s.types))) {
      for (const field of ct.fields.filter((f) => f.refList === r.type)) {
        for (const c of listResources(acct, ct.key, r.region)) if ((c.data[field.id] || []).includes(key) && c.region === r.region) out.push({ c, ct, field: { ...field, onDelete: 'restrict' } });
      }
    }
    return out;
  }
  function deleteResource(acct, id, depth = 0, force = false) {
    const r = getResource(acct, id);
    const t = getType(r.type);
    if (t.protect && r.data[t.protect] && depth === 0) throw new ApiError(400, 'protected', r.name);
    if (t.key === 'vpc.securitygroups' && r.name === 'default' && depth === 0) fail(400, `CannotDelete: the specified group: "${r.rid}" name: "default" cannot be deleted by a user`, `CannotDelete: el grupo "${r.rid}" llamado "default" no lo puede eliminar un usuario (se borra con su VPC)`);
    if ((t.key === 'vpc.routetables' && r.data.main || t.key === 'vpc.nacls' && r.data.is_default) && depth === 0) fail(400, `DependencyViolation: The ${t.singular.en} '${r.rid}' is the default/main one of its VPC and cannot be deleted`, `DependencyViolation: ${r.rid} es la ${t.singular.es} principal de su VPC y no se puede eliminar`);
    if (t.key === 'organizations.accounts' && r.rid === MGMT_ACCOUNT) fail(400, 'ConstraintViolationException: You cannot close the management account of the organization', 'ConstraintViolationException: no se puede cerrar la cuenta de administración de la organización');
    if (t.key === 'kms.keys' && r.status !== 'PendingDeletion' && depth === 0) fail(400, 'KMSInvalidStateException: Keys cannot be deleted immediately. Use "Schedule key deletion" (7-30 days waiting period)', 'KMSInvalidStateException: las claves no se borran al momento. Usa «Programar eliminación» (espera de 7 a 30 días)');
    if (t.key === 'vpc.vpcs') {
      // la tabla principal, la ACL y el grupo "default" se van con la VPC
      for (const d of children(acct, r)) if ((d.ct.key === 'vpc.securitygroups' && d.c.name === 'default') || (d.ct.key === 'vpc.routetables' && d.c.data.main) || (d.ct.key === 'vpc.nacls' && d.c.data.is_default)) deleteResource(acct, d.c.id, depth + 1, true);
    }
    const deps = children(acct, r);
    const blocking = deps.filter((d) => (d.field.onDelete || 'restrict') === 'restrict');
    if (blocking.length && !force) {
      const codes = { 's3.buckets': 'BucketNotEmpty', 'ecr.repositories': 'RepositoryNotEmptyException', 'route53.zones': 'HostedZoneNotEmpty', 'eks.clusters': 'ResourceInUseException' };
      const desc = (l) => blocking.slice(0, 5).map((d) => `${d.ct.singular[l]} "${d.c.data.id || d.c.name}"${d.c.data.id && d.c.name !== d.c.data.id ? ` (${d.c.name})` : ''}`).join(', ') + (blocking.length > 5 ? ` +${blocking.length - 5}` : '');
      if (codes[t.key]) fail(409, `${codes[t.key]}: ${t.key === 's3.buckets' ? 'The bucket you tried to delete is not empty' : t.key === 'eks.clusters' ? 'Cluster has nodegroups attached' : 'It still contains'}: ${desc('en')}`, `${codes[t.key]}: ${t.key === 's3.buckets' ? 'el bucket no está vacío' : t.key === 'eks.clusters' ? 'el clúster tiene grupos de nodos' : 'todavía contiene'}: ${desc('es')}`);
      throw new ApiError(409, 'inUse', r.data.id || r.name, { en: desc('en'), es: desc('es') });
    }
    for (const d of deps) {
      const mode = d.field.onDelete || 'restrict';
      if (mode === 'cascade' || (mode === 'restrict' && force && !d.field.refList)) deleteResource(acct, d.c.id, depth + 1, force);
      else if (mode === 'null' || (force && d.field.refList)) {
        const key = refKey(t, r);
        const cur = d.c.data[d.field.id];
        const nd = { ...d.c.data, [d.field.id]: Array.isArray(cur) ? cur.filter((x) => x !== key) : '' };
        db.prepare('UPDATE aws_resources SET data=?, updated_at=? WHERE user_id=? AND id=?').run(JSON.stringify(nd), now(), uid, d.c.id);
      }
    }
    db.prepare('DELETE FROM aws_resources WHERE user_id=? AND id=?').run(uid, r.id);
    if (t.key === 'organizations.accounts') {
      db.prepare('DELETE FROM aws_resources WHERE user_id=? AND account_id=?').run(uid, r.rid);
      db.prepare('DELETE FROM aws_accounts WHERE user_id=? AND id=?').run(uid, r.rid);
      if (getSetting('account') === r.rid) setSetting('account', MGMT_ACCOUNT);
    }
    log(acct, r.region, 'delete', t, r, { cascade: depth > 0 });
    return { deleted: true, id: r.id, name: r.name, rid: r.rid };
  }

  function runAction(acct, id, actionId, params = {}) {
    const r = getResource(acct, id);
    const t = getType(r.type);
    const a = t.actions.find((x) => x.id === actionId);
    if (!a) throw new ApiError(400, 'badAction', actionId, r.status || '-');
    if (a.from && !a.from.includes(r.status)) throw new ApiError(400, 'badAction', actionId, r.status || '-');
    if (r.transitioning) throw new ApiError(409, 'badAction', actionId, `${r.status} → ${r.target_status}`);
    // parámetros del diálogo
    const p = {};
    for (const f of a.params || []) {
      let v = coerce(f, params[f.id]);
      if (isEmpty(v)) v = f.def;
      if (f.type === 'number' && (Number.isNaN(v) || (f.min !== undefined && v < f.min) || (f.max !== undefined && v > f.max))) throw new ApiError(400, 'badNumber', f.label, f.min ?? '-∞', f.max ?? '∞');
      if (f.type === 'select' && !f.options.includes(v)) throw new ApiError(400, 'badOption', f.label, v);
      p[f.id] = v;
    }
    const data = { ...r.data, ...(a.set || {}) };
    if (a.inc) data[a.inc] = (Number(data[a.inc]) || 0) + 1;
    let status = r.status, pending = null, until = null, result = null, spawned = null;
    if (a.to) { if (a.via) { status = a.via; pending = a.to; until = Date.now() + (a.delay || 3000); } else status = a.to; }
    const es = (en, esTxt) => fail(400, en, esTxt);
    switch (`${t.key}:${actionId}`) {
      case 'eks.clusters:upgrade': {
        const next = nextEksVersion(r.data.version);
        if (p.version === r.data.version) es(`InvalidParameterException: Cluster is already at version ${p.version}`, `InvalidParameterException: el clúster ya está en la versión ${p.version}`);
        if (p.version !== next) es(`InvalidParameterException: Unsupported Kubernetes minor version update from ${r.data.version} to ${p.version}${next ? ` (next allowed: ${next})` : ''}`, `InvalidParameterException: no se puede actualizar de ${r.data.version} a ${p.version}: sólo se sube de una versión menor en una${next ? ` (siguiente: ${next})` : ''}`);
        const lag = listResources(acct, 'eks.nodegroups', r.region).filter((n) => n.data.cluster === r.name && n.data.version !== r.data.version);
        if (lag.length) es(`InvalidRequestException: Nodegroups ${lag.map((n) => n.name).join(', ')} must be on version ${r.data.version} before updating the control plane to ${p.version}`, `InvalidRequestException: los grupos de nodos ${lag.map((n) => n.name).join(', ')} deben estar en ${r.data.version} antes de subir el plano de control a ${p.version}`);
        data.version = p.version;
        Object.assign(data, t.derive(data, {}));
        result = { update: { id: randomUUID(), status: 'InProgress', type: 'VersionUpdate', params: [{ type: 'Version', value: p.version }, { type: 'PlatformVersion', value: data.platform_version }] } };
        break;
      }
      case 'eks.clusters:associate-oidc': {
        const url = String(r.data.oidc_issuer).replace(/^https:\/\//, '');
        if (findRef(acct, 'global', 'iam.oidc', url)) es(`EntityAlreadyExists: IAM OIDC provider ${url} is already associated with cluster ${r.name}`, `EntityAlreadyExists: el proveedor OIDC ${url} ya está asociado al clúster ${r.name}`);
        spawned = createResource(acct, 'iam.oidc', url, { provider_type: 'OpenID Connect', audiences: ['sts.amazonaws.com'], tags: { 'alpha.eksctl.io/cluster-name': r.name } }, 'global');
        break;
      }
      case 'eks.nodegroups:scale':
        if (!(p.min_size <= p.desired && p.desired <= p.max_size)) es(`InvalidParameterException: Minimum (${p.min_size}) ≤ desired (${p.desired}) ≤ maximum (${p.max_size}) is required`, `InvalidParameterException: debe cumplirse mínimo (${p.min_size}) ≤ deseado (${p.desired}) ≤ máximo (${p.max_size})`);
        Object.assign(data, p);
        break;
      case 'eks.nodegroups:upgrade': {
        const cl = findRef(acct, r.region, 'eks.clusters', r.data.cluster);
        if (cl.data.version === r.data.version) es(`InvalidParameterException: Nodegroup ${r.name} is already at the cluster version (${cl.data.version})`, `InvalidParameterException: el grupo de nodos ${r.name} ya tiene la versión del clúster (${cl.data.version})`);
        data.version = cl.data.version;
        break;
      }
      case 'eks.addons:update': {
        const cl = findRef(acct, r.region, 'eks.clusters', r.data.cluster);
        data.addon_version = addonVersion(r.name, cl.data.version);
        break;
      }
      case 'autoscaling.groups:set-desired':
        if (p.desired < r.data.min_size || p.desired > r.data.max_size) es(`ValidationError: New SetDesiredCapacity value ${p.desired} is outside of min (${r.data.min_size}) / max (${r.data.max_size}) bounds`, `ValidationError: la capacidad ${p.desired} está fuera de los límites (${r.data.min_size}-${r.data.max_size})`);
        data.desired = p.desired;
        break;
      case 'cloudwatch.alarms:set-state': status = p.state; data.state_reason = 'Set manually (SetAlarmState)'; break;
      case 'lambda.functions:invoke': {
        let ev; try { ev = JSON.parse(p.payload || '{}'); } catch { es('InvalidRequestContentException: Could not parse request body into json', 'InvalidRequestContentException: el evento no es un JSON válido'); }
        result = { StatusCode: 200, ExecutedVersion: '$LATEST', Payload: { statusCode: 200, body: JSON.stringify(`Hello from Lambda! (${r.name})`), input: ev }, Duration: `${R.int(2, 180)}.${R.int(10, 99)} ms`, BilledDuration: `${R.int(3, 200)} ms`, MaxMemoryUsed: `${R.int(60, Math.max(61, r.data.memory || 128))} MB`, RequestId: randomUUID() };
        break;
      }
      case 'kms.keys:schedule-deletion': data.deletion_date = new Date(Date.now() + p.days * 864e5).toISOString().slice(0, 10); break;
      case 'kms.keys:cancel-deletion': delete data.deletion_date; break;
      case 'secretsmanager.secrets:rotate': data.version = randomUUID(); data.last_rotated = now().slice(0, 10); break;
      case 'sns.topics:publish': result = { MessageId: randomUUID() }; break;
      case 'sqs.queues:send': result = { MessageId: randomUUID(), MD5OfMessageBody: R.hex(32) }; break;
      case 'cloudfront.distributions:invalidate': result = { Invalidation: { Id: `I${R.up(13)}`, Status: 'InProgress', Paths: [p.paths] } }; break;
      case 'rds.instances:failover': if (!r.data.multi_az) es('InvalidDBInstanceState: Reboot with failover is only valid for Multi-AZ DB instances', 'InvalidDBInstanceState: el reinicio con conmutación sólo es válido para instancias Multi-AZ'); break;
      case 'ec2.instances:stop': if (r.data.purchasing === 'Spot') es('UnsupportedOperation: You can\'t stop the Spot Instance because it is associated with a one-time Spot Instance request', 'UnsupportedOperation: no se puede detener una instancia Spot de solicitud única'); break;
      case 's3.buckets:empty': {
        const objs = listResources(acct, 's3.objects', 'all').filter((o) => o.data.bucket === r.name);
        for (const o of objs) db.prepare('DELETE FROM aws_resources WHERE user_id=? AND id=?').run(uid, o.id);
        result = { Deleted: objs.length };
        break;
      }
      case 'apigateway.stages:deploy': data.deployment = R.low(6); break;
      case 'codebuild.projects:start-build': result = { build: { id: `${r.name}:${randomUUID()}`, buildStatus: 'IN_PROGRESS', buildNumber: data.builds } }; break;
      default:
    }
    if (a.spawn && !spawned) {
      const s = a.spawn(r);
      if (p.input !== undefined) s.data.input = p.input;
      spawned = createResource(acct, s.type, s.name, s.data, r.region);
    }
    db.prepare('UPDATE aws_resources SET data=?, status=?, pending_status=?, pending_until=?, updated_at=? WHERE user_id=? AND id=?').run(JSON.stringify(data), status, pending, until, now(), uid, r.id);
    log(acct, r.region, actionId, t, r, p);
    return { resource: getResource(acct, id), spawned, result };
  }

  // ---------------------------------------------------------------- Siembra
  const SEED_REGIONS = ['us-east-1', 'us-west-2', 'eu-west-1', 'eu-central-1', 'eu-south-2', 'ap-southeast-1', 'ap-northeast-1', 'sa-east-1'];
  function seedDefaultVpc(acct, region) {
    const q = { quiet: true, instant: true, by: 'AWS', noDefaults: true, isDefault: true };
    const vpc = createResource(acct, 'vpc.vpcs', 'default', { cidr: '172.31.0.0/16', tags: {} }, region, q);
    const rtb = createResource(acct, 'vpc.routetables', 'default-main', { vpc: vpc.rid, main: true, routes: ['local', '0.0.0.0/0 → igw (default)'] }, region, q);
    const nacl = createResource(acct, 'vpc.nacls', 'default', { vpc: vpc.rid, is_default: true }, region, q);
    createResource(acct, 'vpc.securitygroups', 'default', { vpc: vpc.rid, description: 'default VPC security group', inbound: ['all:-1:self'], outbound: ['all:-1:0.0.0.0/0'] }, region, q);
    createResource(acct, 'vpc.igws', 'default', { vpc: vpc.rid }, region, q);
    azsOf(region).forEach((zone, i) => createResource(acct, 'vpc.subnets', `default-${zone}`, { vpc: vpc.rid, availability_zone: zone, cidr: `172.31.${i * 16}.0/20`, map_public_ip: true, route_table: rtb.rid, nacl: nacl.rid }, region, q));
    return vpc;
  }
  function seedAccountBaseline(acct) {
    for (const region of REGION_CODES) seedDefaultVpc(acct, region);
    const q = { quiet: true, instant: true, by: 'AWS' };
    createResource(acct, 'iam.roles', 'OrganizationAccountAccessRole', { trusted_entity: 'AWS account', trusted_account: MGMT_ACCOUNT, policies: ['AdministratorAccess'], description: 'Created by AWS Organizations' }, 'global', q);
    createResource(acct, 'eventbridge.buses', 'default', { description: 'Default event bus' }, 'us-east-1', q);
  }
  function seed() {
    if (getSetting('seeded')) return;
    tx(() => {
      const ts = now();
      setSetting('lang', 'es');
      setSetting('region', 'eu-west-1');
      setSetting('account', MGMT_ACCOUNT);
      setSetting('favorites', ['ec2', 'eks', 's3', 'iam', 'vpc', 'cloudwatch', 'route53', 'billing']);
      setSetting('recent', ['eks', 'cloudwatch', 'iam']);
      db.prepare('INSERT INTO aws_accounts(user_id,id,name,email,alias,is_management,created_at) VALUES(?,?,?,?,?,1,?)').run(uid, MGMT_ACCOUNT, 'sim-management', `${username}@example.com`, 'sim-management', ts);
      const A = MGMT_ACCOUNT;
      const q = { quiet: true, instant: true };
      const C = (type, name, data, region = 'eu-west-1', o = {}) => createResource(A, type, name, data, region, { ...q, ...o });
      for (const region of REGION_CODES) seedDefaultVpc(A, region);
      for (const region of REGION_CODES) createResource(A, 'eventbridge.buses', 'default', { description: 'Default event bus' }, region, { ...q, by: 'AWS' });
      // ---- Organizations
      C('organizations.ous', 'Workloads', { parent: 'Root' }, 'global');
      C('organizations.ous', 'Security', { parent: 'Root' }, 'global');
      C('organizations.accounts', 'sim-management', { email: `${username}@example.com`, ou: '' }, 'global', { rid: A, noAccount: true });
      C('organizations.scps', 'DenyLeaveOrganization', {}, 'global');
      C('organizations.scps', 'DenyRegionsOutsideEU-US', { document: JSON.stringify({ Version: '2012-10-17', Statement: [{ Sid: 'DenyOtherRegions', Effect: 'Deny', NotAction: ['iam:*', 'organizations:*', 'route53:*', 'cloudfront:*', 'support:*', 'budgets:*'], Resource: '*', Condition: { StringNotEquals: { 'aws:RequestedRegion': SEED_REGIONS } } }] }, null, 2), targets: ['Workloads'], description: 'Sólo las 8 regiones de la plataforma Apigee' }, 'global');
      // ---- IAM
      C('iam.policies', 'AWSLoadBalancerControllerIAMPolicy', { document: JSON.stringify({ Version: '2012-10-17', Statement: [{ Effect: 'Allow', Action: ['elasticloadbalancing:*', 'ec2:Describe*', 'ec2:CreateSecurityGroup', 'ec2:AuthorizeSecurityGroupIngress', 'acm:ListCertificates', 'acm:DescribeCertificate', 'wafv2:GetWebACL', 'wafv2:AssociateWebACL', 'shield:GetSubscriptionState'], Resource: '*' }] }, null, 2), description: 'Policy for the AWS Load Balancer Controller (IRSA)' }, 'global');
      C('iam.policies', 'ApigeeHybridRuntimePolicy', { document: JSON.stringify({ Version: '2012-10-17', Statement: [{ Effect: 'Allow', Action: ['secretsmanager:GetSecretValue', 'kms:Decrypt'], Resource: [`arn:aws:secretsmanager:*:${A}:secret:apigee/*`, `arn:aws:kms:*:${A}:key/*`] }, { Effect: 'Allow', Action: ['logs:PutLogEvents', 'logs:CreateLogStream', 'cloudwatch:PutMetricData'], Resource: '*' }] }, null, 2), description: 'Apigee Hybrid runtime: secretos, KMS y telemetría' }, 'global');
      C('iam.policies', 'ExternalDNSPolicy', { document: JSON.stringify({ Version: '2012-10-17', Statement: [{ Effect: 'Allow', Action: ['route53:ChangeResourceRecordSets'], Resource: ['arn:aws:route53:::hostedzone/*'] }, { Effect: 'Allow', Action: ['route53:ListHostedZones', 'route53:ListResourceRecordSets'], Resource: '*' }] }, null, 2) }, 'global');
      C('iam.groups', 'Admins', { policies: ['AdministratorAccess'] }, 'global');
      C('iam.groups', 'PlatformEngineers', { policies: ['PowerUserAccess', 'IAMFullAccess'] }, 'global');
      C('iam.groups', 'ReadOnly', { policies: ['ReadOnlyAccess'] }, 'global');
      C('iam.users', username, { console_access: true, groups: ['Admins'], mfa: true }, 'global');
      C('iam.users', 'ana.sre', { console_access: true, groups: ['PlatformEngineers'], mfa: true }, 'global');
      C('iam.users', 'ci-legacy', { console_access: false, policies: ['AmazonEC2ContainerRegistryReadOnly'] }, 'global');
      C('iam.accesskeys', '', { user: 'ci-legacy', use_case: 'Third-party service' }, 'global');
      C('iam.roles', 'eksClusterRole', { trusted_entity: 'AWS service', service: 'eks.amazonaws.com', policies: ['AmazonEKSClusterPolicy'], description: 'Rol del plano de control de EKS' }, 'global');
      C('iam.roles', 'eksNodeRole', { trusted_entity: 'AWS service', service: 'ec2.amazonaws.com', policies: ['AmazonEKSWorkerNodePolicy', 'AmazonEKS_CNI_Policy', 'AmazonEC2ContainerRegistryReadOnly', 'AmazonSSMManagedInstanceCore'], description: 'Rol de los nodos de EKS' }, 'global');
      C('iam.roles', 'eksPodIdentity-apigee-runtime', { trusted_entity: 'AWS service', service: 'pods.eks.amazonaws.com', customer_policies: ['ApigeeHybridRuntimePolicy'], description: 'EKS Pod Identity para apigee-runtime' }, 'global');
      C('iam.roles', 'lambda-orders-exec', { trusted_entity: 'AWS service', service: 'lambda.amazonaws.com', policies: ['AWSLambdaBasicExecutionRole', 'AmazonSQSFullAccess'] }, 'global');
      C('iam.roles', 'stepfunctions-orders', { trusted_entity: 'AWS service', service: 'states.amazonaws.com', policies: ['AWSStepFunctionsFullAccess'] }, 'global');
      C('iam.roles', 'codebuild-apigee-proxies', { trusted_entity: 'AWS service', service: 'codebuild.amazonaws.com', policies: ['AWSCodeBuildDeveloperAccess', 'AmazonEC2ContainerRegistryReadOnly'] }, 'global');
      C('iam.roles', 'codepipeline-apigee', { trusted_entity: 'AWS service', service: 'codepipeline.amazonaws.com', policies: ['AWSCloudFormationFullAccess'] }, 'global');
      C('iam.oidc', 'token.actions.githubusercontent.com', { provider_type: 'OpenID Connect', audiences: ['sts.amazonaws.com'], thumbprint: '6938fd4d98bab03faadb97b34396831e3780aea1' }, 'global');
      C('iam.roles', 'github-actions-deploy', { trusted_entity: 'Web identity', oidc_provider: 'token.actions.githubusercontent.com', oidc_sub: 'repo:example-seguros/apigee-platform:ref:refs/heads/main', policies: ['PowerUserAccess'], description: 'Despliegue desde GitHub Actions (OIDC, sin claves de larga duración)' }, 'global');
      // ---- KMS / Secrets / ACM / Route 53 (globales y por región)
      const zone = C('route53.zones', 'example-seguros.com', { zone_type: 'Public hosted zone', description: 'Dominio público de las APIs' }, 'global');
      C('route53.records', 'www.example-seguros.com', { zone: zone.name, record_type: 'CNAME', value: 'd111111abcdef8.cloudfront.net', ttl: 300 }, 'global');
      C('route53.records', 'example-seguros.com', { zone: zone.name, record_type: 'TXT', value: '"v=spf1 include:amazonses.com -all"', ttl: 3600 }, 'global');
      // ---- Apigee Hybrid sobre EKS en 8 regiones
      const versions = { 'us-east-1': '1.33', 'us-west-2': '1.33', 'eu-west-1': '1.33', 'eu-central-1': '1.33', 'eu-south-2': '1.32', 'ap-southeast-1': '1.32', 'ap-northeast-1': '1.33', 'sa-east-1': '1.31' };
      SEED_REGIONS.forEach((region, i) => {
        const R2 = (type, name, data, o) => C(type, name, data, region, o);
        const base = `10.${20 + i}`;
        const vpc = R2('vpc.vpcs', 'apigee-vpc', { cidr: `${base}.0.0/16`, tags: { Name: 'apigee-vpc', platform: 'apigee-hybrid' } });
        const igw = R2('vpc.igws', 'apigee-igw', { vpc: vpc.rid });
        const azs = azsOf(region);
        const priv = azs.map((z, k) => R2('vpc.subnets', `apigee-private-${z}`, { vpc: vpc.rid, availability_zone: z, cidr: `${base}.${k * 32}.0/19`, tags: { 'kubernetes.io/role/internal-elb': '1' } }));
        const pub = azs.slice(0, 2).map((z, k) => R2('vpc.subnets', `apigee-public-${z}`, { vpc: vpc.rid, availability_zone: z, cidr: `${base}.${96 + k * 4}.0/22`, map_public_ip: true, tags: { 'kubernetes.io/role/elb': '1' } }));
        const eip = R2('vpc.eips', `apigee-nat-${region}`, {});
        const nat = R2('vpc.natgws', 'apigee-nat', { subnet: pub[0].rid, connectivity: 'Public', eip: eip.rid });
        R2('vpc.routetables', 'apigee-public-rt', { vpc: vpc.rid, routes: ['local', `0.0.0.0/0 → ${igw.rid}`] });
        R2('vpc.routetables', 'apigee-private-rt', { vpc: vpc.rid, routes: ['local', `0.0.0.0/0 → ${nat.rid}`] });
        R2('vpc.securitygroups', 'apigee-ingress', { vpc: vpc.rid, description: 'Apigee ingress (NLB → istio-ingressgateway)', inbound: ['tcp:443:0.0.0.0/0'] });
        R2('vpc.endpoints', 'apigee-s3', { vpc: vpc.rid, service: 'com.amazonaws.{region}.s3', endpoint_type: 'Gateway' });
        R2('vpc.endpoints', 'apigee-ecr-dkr', { vpc: vpc.rid, service: 'com.amazonaws.{region}.ecr.dkr', endpoint_type: 'Interface', subnets: priv.map((s) => s.rid) });
        R2('vpc.flowlogs', 'apigee-vpc-flowlogs', { vpc: vpc.rid, traffic: 'REJECT', destination: 'CloudWatch Logs', log_group: '/aws/vpc/apigee-vpc' });
        const kms = R2('kms.keys', 'alias/apigee-hybrid', { key_type: 'Symmetric', rotation: true, description: 'Cifrado de secretos de Kubernetes y de Cassandra' });
        const cl = R2('eks.clusters', 'apigee-hybrid', { version: versions[region], upgrade_policy: EKS_EXTENDED.includes(versions[region]) ? 'EXTENDED' : 'STANDARD', role: 'eksClusterRole', vpc: vpc.rid, subnets: priv.map((s) => s.rid), endpoint_access: 'Private', auth_mode: 'EKS API', secrets_key: kms.name, logging: ['api', 'audit', 'authenticator'], tags: { platform: 'apigee-hybrid', region } });
        R2('eks.nodegroups', 'apigee-runtime', { cluster: cl.name, node_role: 'eksNodeRole', instance_type: 'm6i.xlarge', min_size: 3, desired: region === 'eu-west-1' || region === 'us-east-1' ? 4 : 3, max_size: 9, version: versions[region], labels: { 'cloud.google.com/gke-nodepool': 'apigee-runtime' } });
        R2('eks.nodegroups', 'apigee-data', { cluster: cl.name, node_role: 'eksNodeRole', instance_type: 'r6i.xlarge', min_size: 3, desired: 3, max_size: 3, disk_size: 200, version: region === 'sa-east-1' ? '1.30' : versions[region], labels: { 'cloud.google.com/gke-nodepool': 'apigee-data' }, taints: ['workload=cassandra:NoSchedule'] });
        for (const ad of ['vpc-cni', 'coredns', 'kube-proxy', 'aws-ebs-csi-driver', 'eks-pod-identity-agent']) R2('eks.addons', ad, { cluster: cl.name });
        if (region !== 'sa-east-1') R2('eks.addons', 'amazon-cloudwatch-observability', { cluster: cl.name });
        R2('eks.access', `arn:aws:iam::${A}:role/github-actions-deploy`, { cluster: cl.name, entry_type: 'STANDARD', policies: ['AmazonEKSEditPolicy'], access_scope: 'namespace', namespaces: ['apigee', 'apigee-system'] });
        R2('eks.access', `arn:aws:iam::${A}:user/ana.sre`, { cluster: cl.name, entry_type: 'STANDARD', policies: ['AmazonEKSClusterAdminPolicy'] });
        R2('eks.podidentity', 'apigee-runtime', { cluster: cl.name, namespace: 'apigee', role: 'eksPodIdentity-apigee-runtime' });
        const issuer = cl.data.oidc_issuer.replace('https://', '');
        C('iam.oidc', issuer, { provider_type: 'OpenID Connect', audiences: ['sts.amazonaws.com'], tags: { 'alpha.eksctl.io/cluster-name': `apigee-hybrid (${region})` } }, 'global');
        C('iam.roles', `AmazonEKS_EBS_CSI_DriverRole-${region}`, { trusted_entity: 'Web identity', oidc_provider: issuer, oidc_sub: 'system:serviceaccount:kube-system:ebs-csi-controller-sa', policies: ['AmazonEBSCSIDriverPolicy'], description: `IRSA del driver EBS CSI (${region})` }, 'global');
        C('iam.roles', `AmazonEKSLoadBalancerControllerRole-${region}`, { trusted_entity: 'Web identity', oidc_provider: issuer, oidc_sub: 'system:serviceaccount:kube-system:aws-load-balancer-controller', customer_policies: ['AWSLoadBalancerControllerIAMPolicy'], description: `IRSA del AWS Load Balancer Controller (${region})` }, 'global');
        const cert = R2('acm.certificates', `api-${region}.example-seguros.com`, { cert_type: 'Amazon issued (public)', sans: ['api.example-seguros.com'], validation: 'DNS validation' });
        const nlb = R2('elb.loadbalancers', 'apigee-ingress-nlb', { lb_type: 'network', scheme: 'internet-facing', vpc: vpc.rid, subnets: pub.map((s) => s.rid) });
        const tg = R2('elb.targetgroups', 'apigee-istio-443', { target_type: 'ip', protocol: 'TCP', port: 443, vpc: vpc.rid, health_path: '/healthz/ready', targets: [`${base}.1.10`, `${base}.33.10`, `${base}.65.10`] });
        R2('elb.listeners', 'TLS:443', { load_balancer: nlb.name, default_action: 'forward', target_group: tg.name, certificate: cert.name, ssl_policy: 'ELBSecurityPolicy-TLS13-1-2-2021-06' });
        const hc = C('route53.healthchecks', `apigee-${region}`, { protocol: 'HTTPS', domain: `api-${region}.example-seguros.com`, path: '/healthz/ready', port: 443 }, 'global');
        C('route53.records', 'api.example-seguros.com', { zone: zone.name, record_type: 'A', alias: true, value: nlb.data.dns_name, routing: 'Latency', set_id: `apigee-${region}`, latency_region: region, health_check: hc.name }, 'global');
        C('route53.records', `api-${region}.example-seguros.com`, { zone: zone.name, record_type: 'A', alias: true, value: nlb.data.dns_name }, 'global');
        R2('cloudwatch.loggroups', '/aws/eks/apigee-hybrid/cluster', { retention: '90 days', stored_gb: 40 + i * 3 });
        R2('cloudwatch.loggroups', '/aws/containerinsights/apigee-hybrid/application', { retention: '30 days', stored_gb: 120 + i * 10 });
        R2('cloudwatch.canaries', `apigee-health-${region.replace(/-/g, '')}`, { blueprint: 'API canary', endpoint: `https://api-${region}.example-seguros.com/healthz/ready`, schedule: 'rate(5 minutes)', success_threshold: 95 });
        R2('cloudwatch.alarms', `apigee-${region}-nodes-cpu-high`, { namespace: 'ContainerInsights', metric: 'node_cpu_utilization', dimensions: { ClusterName: 'apigee-hybrid' }, threshold: 80, statistic: 'Average', description: 'CPU media de los nodos > 80 %' });
        R2('cloudwatch.alarms', `apigee-${region}-canary-failed`, { namespace: 'CloudWatchSynthetics', metric: 'SuccessPercent', dimensions: { CanaryName: `apigee-health-${region.replace(/-/g, '')}` }, comparison: 'LessThanThreshold', threshold: 95, statistic: 'Average' });
        R2('secretsmanager.secrets', 'apigee/cassandra/credentials', { secret_type: 'Other type of secret', value: '{"username":"cassandra","password":"********"}', kms_key: kms.name, description: 'Credenciales de Cassandra (Apigee)' });
        R2('guardduty.detectors', '', { protection_plans: ['S3 Protection', 'EKS Protection', 'Runtime Monitoring'] });
        R2('securityhub.standards', 'AWS Foundational Security Best Practices v1.0.0', { score: 78 + i, failed_controls: 9 - i });
        R2('prometheus.workspaces', 'apigee-metrics', { samples_millions: 900, scraper: 'apigee-hybrid' });
      });
      // ---- eu-west-1: aplicación de pedidos (serverless, colas, bases de datos) y operación
      const euKms = findRef(A, 'eu-west-1', 'kms.keys', 'alias/apigee-hybrid');
      C('kms.keys', 'alias/app-data', { key_type: 'Symmetric', rotation: true, description: 'Datos de aplicaciones (RDS, S3, SQS)' });
      C('s3.buckets', `sim-${A}-cloudtrail`, { bucket_region: 'us-east-1', versioning: true, encryption: 'SSE-S3', bucket_policy: '{"Version":"2012-10-17","Statement":[{"Sid":"AWSCloudTrailWrite","Effect":"Allow","Principal":{"Service":"cloudtrail.amazonaws.com"},"Action":"s3:PutObject","Resource":"arn:aws:s3:::sim-' + A + '-cloudtrail/AWSLogs/*"}]}' }, 'global');
      C('s3.buckets', 'example-seguros-artifacts', { bucket_region: 'eu-west-1', versioning: true, encryption: 'SSE-KMS', kms_key: 'alias/app-data' }, 'global');
      C('s3.buckets', 'example-seguros-backups', { bucket_region: 'eu-south-2', versioning: true, object_lock: true, lifecycle: '{"Rules":[{"ID":"glacier-30d","Status":"Enabled","Transitions":[{"Days":30,"StorageClass":"GLACIER"}]}]}' }, 'global');
      C('s3.objects', 'apigee/overrides-eu-west-1.yaml', { bucket: 'example-seguros-artifacts', content_type: 'application/yaml', size_kb: 6, content: 'instanceID: "eu-west-1"\nnamespace: apigee\ncassandra:\n  replicaCount: 3\n' }, 'global');
      C('s3.objects', 'README.txt', { bucket: 'example-seguros-artifacts', size_kb: 1, content: 'Simulador de AWS: nada de esto existe realmente.' }, 'global');
      C('cloudtrail.trails', 'management-events', { multi_region: true, org_trail: true, bucket: `sim-${A}-cloudtrail`, cw_log_group: 'aws-cloudtrail-logs', events: ['Management events'] }, 'us-east-1');
      C('ecr.repositories', 'apigee/apigee-runtime', { tag_mutability: 'IMMUTABLE' });
      C('ecr.repositories', 'orders-api', { tag_mutability: 'IMMUTABLE' });
      C('ecr.images', '1.14.2', { repository: 'apigee/apigee-runtime', size_mb: 312 });
      C('ecr.images', '2.3.1', { repository: 'orders-api', size_mb: 28 });
      C('ecr.images', '2.3.0', { repository: 'orders-api', size_mb: 27 });
      C('ec2.keypairs', 'ops-key', { key_type: 'ED25519' });
      const appVpc = findRef(A, 'eu-west-1', 'vpc.vpcs', 'apigee-vpc');
      const sgBastion = C('vpc.securitygroups', 'bastion-ssh', { vpc: appVpc.rid, description: 'SSH desde la oficina', inbound: ['tcp:22:203.0.113.0/24'] });
      const pubSn = findRef(A, 'eu-west-1', 'vpc.subnets', 'apigee-public-eu-west-1a');
      C('ec2.instances', 'bastion', { ami: 'al2023-ami-2023.6 (Amazon Linux 2023)', instance_type: 't3.micro', key_pair: 'ops-key', vpc: appVpc.rid, subnet: pubSn.rid, security_groups: [sgBastion.rid], tags: { Name: 'bastion', owner: 'sre' } });
      C('ec2.templates', 'apigee-mart-lt', { ami: 'amazon-eks-node-al2023-x86_64-standard', instance_type: 'm6i.large', description: 'Plantilla de nodos autogestionados (legacy)' });
      C('vpc.cgws', 'oficina-madrid', { ip: '203.0.113.10', bgp_asn: 65010 });
      const tgw = C('vpc.tgws', 'core-tgw', { asn: 64512, attachments: [appVpc.rid], description: 'Hub de red: VPC de Apigee + on-premises' });
      C('vpc.vpns', 'vpn-oficina-madrid', { customer_gateway: findRef(A, 'eu-west-1', 'vpc.cgws', 'oficina-madrid').rid, target: 'Transit gateway', target_id: tgw.rid, routing: 'Dynamic (BGP)' });
      C('directconnect.connections', 'dx-madrid-1g', { location: 'Equinix MD2, Madrid', bandwidth: '1Gbps', provider: 'Colt' });
      const sgDb = C('vpc.securitygroups', 'orders-db', { vpc: appVpc.rid, description: 'PostgreSQL desde la VPC', inbound: [`tcp:5432:${appVpc.data.cidr}`] });
      C('rds.subnetgroups', 'orders-db-subnets', { vpc: appVpc.rid, subnets: ['apigee-private-eu-west-1a', 'apigee-private-eu-west-1b', 'apigee-private-eu-west-1c'], description: 'Subredes privadas' });
      C('rds.instances', 'orders-db', { engine: 'postgres 16.6', instance_class: 'db.m6i.large', multi_az: true, master_username: 'orders', master_password: 'Sup3rS3cret!', storage: 100, vpc: appVpc.rid, subnet_group: 'orders-db-subnets', security_groups: [sgDb.rid], deletion_protection: true, backup_retention: 14 });
      C('rds.snapshots', 'orders-db-before-upgrade', { source: 'orders-db', snapshot_type: 'manual' });
      C('elasticache.clusters', 'sessions', { engine: 'valkey 8.0', node_type: 'cache.t4g.small', replicas: 1, vpc: appVpc.rid });
      C('docdb.clusters', 'catalog', { instance_class: 'db.t4g.medium', instances: 2, master_username: 'docdbadmin', master_password: 'Catal0gPassw0rd' });
      C('opensearch.domains', 'platform-logs', { engine: 'OpenSearch_2.19', instance_type: 'r7g.large.search', data_nodes: 3, ebs_size: 200 });
      C('msk.clusters', 'events', { cluster_type: 'Provisioned', kafka_version: '3.8.x', broker_type: 'kafka.m7g.large', brokers: 3, storage: 500, vpc: appVpc.rid });
      C('mq.brokers', 'rabbit-orders', { engine: 'RabbitMQ 3.13', deployment: 'Cluster deployment', instance_type: 'mq.m7g.large', username: 'admin', password: 'Rabbit-Orders-2026', vpc: appVpc.rid });
      C('sqs.queues', 'orders-dlq', { queue_type: 'Standard', retention: 1209600, messages: 3 });
      C('sqs.queues', 'orders', { queue_type: 'Standard', dlq: 'orders-dlq', max_receives: 5, messages: 12, encryption: 'SSE-KMS' });
      C('sns.topics', 'platform-alerts', { topic_type: 'Standard', display_name: 'Alertas de plataforma' });
      C('sns.subscriptions', '', { topic: 'platform-alerts', protocol: 'email', endpoint: 'sre@example-seguros.com' });
      C('sns.subscriptions', '', { topic: 'platform-alerts', protocol: 'https', endpoint: 'https://events.pagerduty.com/integration/abc123/enqueue' });
      C('lambda.functions', 'order-validator', { runtime: 'nodejs22.x', role: 'lambda-orders-exec', memory: 256, timeout: 10, env: { TABLE: 'orders', LOG_LEVEL: 'info' } });
      C('lambda.functions', 'jwt-custom-authorizer', { runtime: 'python3.13', handler: 'app.handler', role: 'lambda-orders-exec', memory: 128, timeout: 5 });
      C('stepfunctions.statemachines', 'order-processing', { sm_type: 'STANDARD', role: 'stepfunctions-orders', definition: JSON.stringify({ Comment: 'Procesa un pedido', StartAt: 'Validate', States: { Validate: { Type: 'Task', Resource: 'arn:aws:states:::lambda:invoke', Parameters: { FunctionName: 'order-validator' }, Next: 'Enqueue', Retry: [{ ErrorEquals: ['States.ALL'], MaxAttempts: 2 }] }, Enqueue: { Type: 'Task', Resource: 'arn:aws:states:::sqs:sendMessage', Parameters: { QueueUrl: `https://sqs.eu-west-1.amazonaws.com/${A}/orders`, 'MessageBody.$': '$' }, Next: 'Done' }, Done: { Type: 'Succeed' } } }, null, 2), logging: 'ERROR', tracing: true });
      C('eventbridge.rules', 'ec2-state-changes', { bus: 'default', rule_type: 'Event pattern', target_type: 'SNS topic', target: 'platform-alerts' });
      C('eventbridge.rules', 'nightly-cost-report', { bus: 'default', rule_type: 'Schedule', schedule: 'cron(0 6 * * ? *)', target_type: 'Lambda function', target: 'order-validator' });
      const pool = C('cognito.userpools', 'customers', { sign_in: ['email'], mfa: 'Optional', users: 25000 });
      C('cognito.appclients', 'orders-spa', { user_pool: pool.name, client_type: 'Single-page application', oauth_scopes: ['openid', 'email', 'orders/read'] });
      const api = C('apigateway.apis', 'orders-api', { protocol: 'HTTP', endpoint_type: 'Regional', description: 'API de pedidos (HTTP API) con JWT' });
      C('apigateway.authorizers', 'cognito-jwt', { api: api.name, authorizer_type: 'JWT', issuer: pool.data.issuer, audience: ['orders-spa'] });
      C('apigateway.routes', 'POST /orders', { api: api.name, integration: 'Step Functions StartExecution', target: `arn:aws:states:eu-west-1:${A}:stateMachine:order-processing`, authorizer: 'cognito-jwt' });
      C('apigateway.routes', 'GET /orders/{id}', { api: api.name, integration: 'Lambda function', lambda: 'order-validator', authorizer: 'cognito-jwt' });
      C('apigateway.stages', '$default', { api: api.name, auto_deploy: true });
      C('waf.webacls', 'apigee-edge-protection', { scope: 'REGIONAL', default_action: 'Allow', managed_rules: ['AWSManagedRulesCommonRuleSet', 'AWSManagedRulesKnownBadInputsRuleSet', 'AWSManagedRulesAmazonIpReputationList'], rate_limit: 2000 });
      C('waf.ipsets', 'blocked-scanners', { ip_version: 'IPV4', addresses: ['198.51.100.0/24'] });
      C('shield.protections', 'apigee-ingress-nlb (eu-west-1)', { resource_type: 'Network Load Balancer', resource_arn: findRef(A, 'eu-west-1', 'elb.loadbalancers', 'apigee-ingress-nlb').arn, tier: 'Shield Advanced' }, 'global');
      C('guardduty.findings', 'Recon:EC2/PortProbeUnprotectedPort', { severity: 'Low', resource: 'bastion', summary: 'El puerto 22 de la instancia bastion recibe sondeos desde Internet.' });
      C('guardduty.findings', 'Kubernetes/AnomalousBehavior.PermissionChecked', { severity: 'Medium', resource: 'apigee-hybrid', summary: 'Un usuario comprobó permisos de forma anómala en el clúster.' });
      C('securityhub.findings', 'IAM.6 Hardware MFA should be enabled for the root user', { severity: 'CRITICAL', resource: `AWS::::Account:${A}`, workflow: 'NEW', remediation: 'Activa un dispositivo MFA de hardware para el usuario raíz.' });
      C('securityhub.findings', 'EKS.1 EKS cluster endpoints should not be publicly accessible', { severity: 'HIGH', resource: 'apigee-hybrid', workflow: 'NEW', remediation: 'Usa acceso privado al endpoint del clúster.' });
      C('securityhub.findings', 'EC2.19 Security groups should not allow unrestricted access to ports with high risk', { severity: 'HIGH', resource: 'bastion-ssh', workflow: 'NOTIFIED', remediation: 'Restringe el puerto 22 a rangos conocidos o usa Session Manager.' });
      C('cloudwatch.dashboards', 'apigee-global', { widgets: ['ContainerInsights:node_cpu_utilization', 'AWS/NetworkELB:ActiveFlowCount', 'CloudWatchSynthetics:SuccessPercent', 'AWS/ApiGateway:Latency', 'AWS/RDS:CPUUtilization'] });
      C('cloudwatch.loggroups', '/aws/lambda/order-validator', { retention: '14 days', stored_gb: 2 });
      C('cloudwatch.loggroups', '/aws/apigateway/orders-api', { retention: '30 days', stored_gb: 5 });
      C('cloudwatch.alarms', 'orders-db-cpu-high', { namespace: 'AWS/RDS', metric: 'CPUUtilization', dimensions: { DBInstanceIdentifier: 'orders-db' }, threshold: 75, sns_topic: 'platform-alerts' });
      C('cloudwatch.alarms', 'orders-dlq-not-empty', { namespace: 'AWS/SQS', metric: 'ApproximateNumberOfMessagesVisible', dimensions: { QueueName: 'orders-dlq' }, threshold: 0, statistic: 'Maximum', sns_topic: 'platform-alerts' });
      C('cloudwatch.alarms', 'orders-api-5xx', { namespace: 'AWS/ApiGateway', metric: '5xx', dimensions: { ApiId: api.rid }, threshold: 5, statistic: 'Sum', period: '60', sns_topic: 'platform-alerts' });
      C('grafana.workspaces', 'observability', { auth: 'AWS IAM Identity Center', editors: 3, viewers: 15 });
      C('prometheus.rulegroups', 'apigee-alerts', { workspace: 'apigee-metrics' });
      C('backup.vaults', 'platform-vault', { kms_key: 'alias/app-data', vault_lock: true, recovery_points: 42 });
      C('backup.plans', 'daily-35d', { vault: 'platform-vault', frequency: 'Daily', retention_days: 35, cross_region_copy: true, copy_region: 'eu-south-2', resources: ['tag:backup=true', `arn:aws:rds:eu-west-1:${A}:db:orders-db`] });
      C('cloudformation.stacks', 'network-baseline', { parameters: { Env: 'prod' } });
      C('ssm.parameters', '/apigee/eu-west-1/org', { param_type: 'String', value: 'example-seguros-prod' });
      C('ssm.parameters', '/apigee/eu-west-1/env-group-hostnames', { param_type: 'StringList', value: 'api.example-seguros.com,api-eu-west-1.example-seguros.com' });
      C('ssm.parameters', '/orders/db/password', { param_type: 'SecureString', value: '********', kms_key: 'alias/app-data' });
      C('ssm.patchbaselines', 'al2023-security', { os: 'AMAZON_LINUX_2023', approve_after: 7 });
      C('codebuild.projects', 'apigee-proxies-build', { source: 'GitHub', repository: 'https://github.com/example-seguros/apigee-proxies', role: 'codebuild-apigee-proxies', builds_month: 600 });
      C('codepipeline.pipelines', 'apigee-proxies', { source: 'GitHub (via GitHub App)', build_project: 'apigee-proxies-build', deploy: 'Amazon EKS', role: 'codepipeline-apigee' });
      C('cloudfront.distributions', 'Portal de desarrolladores', { origin: 'example-seguros-artifacts.s3.eu-west-1.amazonaws.com', aliases: ['developers.example-seguros.com'], price_class: 'PriceClass_100' }, 'global');
      C('billing.budgets', 'monthly-total', { budget_type: 'Cost budget', period: 'Monthly', amount: 25000, thresholds: ['80', '100', '120'], threshold_type: 'Forecasted', emails: ['finops@example-seguros.com'] }, 'global');
      C('billing.budgets', 'eks-apigee', { budget_type: 'Cost budget', period: 'Monthly', amount: 15000, thresholds: ['80', '100'], filters: { Service: 'Amazon Elastic Kubernetes Service', 'tag:platform': 'apigee-hybrid' } }, 'global');
      // ---- us-east-1: certificado de CloudFront y un clúster de laboratorio pequeño
      C('acm.certificates', 'developers.example-seguros.com', { cert_type: 'Amazon issued (public)', validation: 'DNS validation' }, 'us-east-1');
      // ---- segunda cuenta (sandbox) creada desde Organizations
      createResource(A, 'organizations.accounts', 'sandbox', { email: `${username}+sandbox@example.com`, ou: 'Workloads' }, 'global', { ...q, rid: '210987654321' });
      void euKms;
      // Todo arranca ya creado (sin estados intermedios)
      db.prepare('UPDATE aws_resources SET status=pending_status, pending_status=NULL, pending_until=NULL WHERE user_id=? AND pending_status IS NOT NULL').run(uid);
      // Unas pocas operaciones de ejemplo en CloudTrail (eventos de otros usuarios)
      const evs = [['eu-west-1', 'ConsoleLogin', 'signin', 'account', 'ana.sre'], ['eu-west-1', 'UpdateNodegroupConfig', 'eks', 'eks.nodegroups', 'apigee-runtime'], ['us-east-1', 'PutMetricAlarm', 'monitoring', 'cloudwatch.alarms', 'apigee-us-east-1-nodes-cpu-high'], ['eu-west-1', 'AssumeRoleWithWebIdentity', 'sts', 'iam.roles', 'github-actions-deploy']];
      const past = Date.now() - 3 * 3600e3;
      evs.forEach(([rg, ev, src, type, name], k) => db.prepare('INSERT INTO aws_activity(user_id,account_id,region,ts,actor,event_name,event_source,type,name,rid,user_agent,error,details) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)')
        .run(uid, A, rg, new Date(past + k * 1800e3).toISOString(), ev === 'AssumeRoleWithWebIdentity' ? 'token.actions.githubusercontent.com' : `arn:aws:iam::${A}:user/ana.sre`, ev, `${src}.amazonaws.com`, type, name, '', 'console.amazonaws.com', null, '{}'));
      setSetting('seeded', now());
    });
  }
  function wipe() {
    tx(() => { for (const t of ['aws_activity', 'aws_resources', 'aws_accounts', 'aws_settings']) db.prepare(`DELETE FROM ${t} WHERE user_id=?`).run(uid); });
  }

  // ---------------------------------------------------------------- Resumen y costes
  function monthlyCost(r) {
    const t = getType(r.type);
    if (!t || !t.estimate) return 0;
    let c = 0; try { c = Number(t.estimate(r.data, { region: r.region })) || 0; } catch { c = 0; }
    if (t.stoppedStates && t.stoppedStates.includes(r.status)) c *= t.stoppedFactor ?? 0.08;
    if (r.status === 'terminated' || r.status === 'PendingDeletion') c = 0;
    return c;
  }
  function summary(acct, region) {
    getAccount(acct);
    const all = listResources(acct, null, 'all');
    const counts = {}, countsRegion = {}, cost = {}, costRegion = {}, costType = {};
    const d = new Date(); const daysInMonth = new Date(d.getUTCFullYear(), d.getUTCMonth() + 1, 0).getDate();
    const monthStart = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1);
    const day = d.getUTCDate();
    const daily = Array(daysInMonth).fill(0);
    let mtd = 0, runRate = 0;
    const seededAt = Date.parse(getSetting('seeded') || '') || 0;
    for (const r of all) {
      counts[r.type] = (counts[r.type] || 0) + 1;
      if (r.region === region || r.region === 'global') countsRegion[r.type] = (countsRegion[r.type] || 0) + 1;
      const m = monthlyCost(r);
      if (!m) continue;
      const t = getType(r.type);
      cost[t.service] = (cost[t.service] || 0) + m;
      costRegion[r.region] = (costRegion[r.region] || 0) + m;
      costType[r.type] = (costType[r.type] || 0) + m;
      runRate += m;
      // coste diario: desde la creación (los datos sembrados cuentan desde el día 1)
      const created = r.created_by === 'AWS' ? monthStart : Math.max(monthStart, Date.parse(r.created_at) || monthStart);
      const firstDay = Math.min(daysInMonth - 1, Math.floor((created - monthStart) / 864e5));
      const seededFull = seededAt && Math.abs(seededAt - (Date.parse(r.created_at) || 0)) < 120000;
      for (let k = seededFull ? 0 : firstDay; k < day; k++) daily[k] += m / daysInMonth;
    }
    mtd = daily.reduce((a, b) => a + b, 0);
    const forecast = mtd + (runRate / daysInMonth) * (daysInMonth - day);
    return { counts, countsRegion, cost, costRegion, costType, total: all.length, mtd, forecast, runRate, daily, day, daysInMonth };
  }

  return { tx, getSetting, setSetting, userName, actorArn, settle, rowToRes, listAccounts, getAccount, log, listResources, getResource, findRef, createResource, updateResource, deleteResource, runAction, children, seed, wipe, summary };
}

// ---------------------------------------------------------------- HTTP
export function initAws(db) { db.exec(SCHEMA); }

export async function handleAwsApi(db, req, res, url, user, body) {
  const send = (status, data) => { res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' }); res.end(JSON.stringify(data)); };
  const lang = req.headers['x-lang'] === 'en' ? 'en' : 'es';
  const parts = url.pathname.split('/').filter(Boolean).slice(2).map(decodeURIComponent); // tras "api/aws"
  const m = req.method;
  const W = world(db, user.id, user.username, { cli: req.headers['x-aws-client'] === 'cli' });
  try {
    W.seed();
    if (parts[0] === 'meta' && m === 'GET') {
      const acct = W.getSetting('account', MGMT_ACCOUNT);
      return send(200, {
        settings: { lang: W.getSetting('lang', 'es'), dark: W.getSetting('dark', true), region: W.getSetting('region', 'eu-west-1'), account: acct, favorites: W.getSetting('favorites', []), recent: W.getSetting('recent', []), calc: W.getSetting('calc', []), iam_user: W.userName() },
        accounts: W.listAccounts(),
        identity: { UserId: `AIDA${String(user.id).padStart(4, '0')}SIMULATOR${String(user.id).padStart(4, '0')}`, Account: acct, Arn: W.actorArn(acct) },
      });
    }
    if (parts[0] === 'settings' && m === 'PUT') {
      for (const [k, v] of Object.entries(body)) if (['lang', 'dark', 'region', 'account', 'favorites', 'recent', 'calc', 'iam_user'].includes(k)) W.setSetting(k, v);
      return send(200, { ok: true });
    }
    if (parts[0] === 'reset' && m === 'POST') { W.wipe(); W.seed(); return send(200, { ok: true }); }
    if (parts[0] === 'export' && m === 'GET') {
      res.setHeader('Content-Disposition', 'attachment; filename="aws-simulator-export.json"');
      return send(200, {
        exported_at: now(), user: user.username, accounts: W.listAccounts(),
        resources: db.prepare('SELECT * FROM aws_resources WHERE user_id=?').all(user.id),
        activity: db.prepare('SELECT * FROM aws_activity WHERE user_id=?').all(user.id),
        settings: db.prepare('SELECT key, value FROM aws_settings WHERE user_id=?').all(user.id),
      });
    }
    if (parts[0] === 'search' && m === 'GET') {
      const q = `%${(url.searchParams.get('q') || '').toLowerCase()}%`;
      const acct = url.searchParams.get('account'); const region = url.searchParams.get('region') || 'eu-west-1';
      const rows = db.prepare("SELECT * FROM aws_resources WHERE user_id=? AND account_id=? AND region IN (?, 'global') AND (lower(name) LIKE ? OR lower(rid) LIKE ?) ORDER BY updated_at DESC LIMIT 15").all(user.id, acct, region, q, q).map(W.rowToRes);
      return send(200, rows);
    }
    if (parts[0] !== 'accounts') throw new ApiError(404, 'notFound');
    if (parts.length === 1 && m === 'GET') return send(200, W.listAccounts());
    const acct = parts[1];
    W.getAccount(acct);
    if (parts.length === 2 && m === 'GET') return send(200, W.getAccount(acct));
    const sub = parts[2];
    if (sub === 'summary' && m === 'GET') return send(200, W.summary(acct, url.searchParams.get('region') || 'eu-west-1'));
    if (sub === 'activity' && m === 'GET') {
      const limit = Math.min(Number(url.searchParams.get('limit') || 200), 2000);
      let sql = 'SELECT * FROM aws_activity WHERE user_id=? AND account_id=?'; const args = [user.id, acct];
      for (const k of ['type', 'name', 'region']) { const v = url.searchParams.get(k); if (v) { sql += ` AND ${k}=?`; args.push(v); } }
      const ev = url.searchParams.get('event'); if (ev) { sql += ' AND event_name LIKE ?'; args.push(`%${ev}%`); }
      sql += ' ORDER BY id DESC LIMIT ?'; args.push(limit);
      return send(200, db.prepare(sql).all(...args).map((a) => ({ ...a, user_id: undefined, details: JSON.parse(a.details || '{}') })));
    }
    if (sub === 'resources') {
      const rid = parts[3];
      if (!rid) {
        if (m === 'GET') return send(200, W.listResources(acct, url.searchParams.get('type'), url.searchParams.get('region') || 'all'));
        if (m === 'POST') return send(201, W.tx(() => W.createResource(acct, body.type, body.name, body.data || {}, body.region || W.getSetting('region', 'eu-west-1'))));
      } else if (parts[4] === 'actions' && m === 'POST') {
        return send(200, W.tx(() => W.runAction(acct, rid, parts[5], body.params || {})));
      } else if (parts[4] === 'related' && m === 'GET') {
        const r = W.getResource(acct, rid);
        return send(200, W.children(acct, r).map((d) => ({ type: d.ct.key, field: d.field.id, resource: d.c })));
      } else {
        if (m === 'GET') return send(200, W.getResource(acct, rid));
        if (m === 'PUT') return send(200, W.tx(() => W.updateResource(acct, rid, body.data || {})));
        if (m === 'DELETE') return send(200, W.tx(() => W.deleteResource(acct, rid, 0, url.searchParams.get('force') === '1')));
      }
    }
    throw new ApiError(404, 'notFound');
  } catch (e) {
    if (e instanceof ApiError) return send(e.status, { error: { code: e.status, key: e.key, message: fmt(lang, e.key, e.args) } });
    console.error('[aws]', e);
    return send(500, { error: { code: 500, message: e.message } });
  }
}

// Resumen para la pantalla Inicio de la plataforma
export function awsSummary(db, uid) {
  const one = (sql, ...a) => db.prepare(sql).get(...a);
  const seeded = one("SELECT value FROM aws_settings WHERE user_id=? AND key='seeded'", uid);
  if (!seeded) return { used: false, activity: [] };
  const since = JSON.parse(seeded.value);
  return {
    used: true,
    accounts: one('SELECT COUNT(*) n FROM aws_accounts WHERE user_id=?', uid).n,
    resources: one("SELECT COUNT(*) n FROM aws_resources WHERE user_id=? AND created_by<>'AWS'", uid).n,
    clusters: one("SELECT COUNT(*) n FROM aws_resources WHERE user_id=? AND type='eks.clusters'", uid).n,
    operations: one('SELECT COUNT(*) n FROM aws_activity WHERE user_id=? AND ts>?', uid, since).n,
    activity: db.prepare('SELECT ts, event_name, name, region, error FROM aws_activity WHERE user_id=? AND ts>? ORDER BY id DESC LIMIT 15').all(uid, since)
      .map((a) => ({ module: 'aws', ts: a.ts, text: `${a.event_name}${a.name ? ` · ${a.name}` : ''} (${a.region})`, ok: !a.error })),
  };
}
export { regionFactor };
