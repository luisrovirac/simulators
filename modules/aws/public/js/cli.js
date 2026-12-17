// =====================================================================
//  AWS CLI simulada (sin DOM): aws, eksctl, kubectl y unos pocos comandos de shell.
//  Opera sobre la misma API que la consola (/api/aws), así lo que se crea aquí aparece en la consola.
//  ctx: { api:{get,post,put,del}, account(), region(), setRegion(r), identity(), lang(), print(text, cls), fs, onChange() }
// =====================================================================
import {
  TYPES, SERVICES, getType, REGION_CODES, REGIONS, azsOf, EKS_VERSIONS, EKS_EXTENDED, EKS_ADDONS, addonVersion,
  AWS_MANAGED_POLICIES, nextEksVersion, fieldVisible, formatAccount,
} from './registry.js';

const kebab = (s) => String(s).replace(/_/g, '-');
const pascal = (s) => String(s || '').replace(/(^|[\s_-])(\w)/g, (m, a, c) => c.toUpperCase()).replace(/[^\w]/g, '');
const camel = (s) => { const p = pascal(s); return p.charAt(0).toLowerCase() + p.slice(1); };
const q = (v) => (/[\s,;|&<>"'*$(){}[\]]/.test(String(v)) ? `'${String(v).replace(/'/g, "'\\''")}'` : String(v));
const isEmpty = (v) => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const isoNoMs = (s) => String(s || new Date().toISOString()).replace(/\.\d{3}Z$/, '+00:00');
const tagsList = (o) => Object.entries(o || {}).map(([Key, Value]) => ({ Key, Value }));
const hash = (s) => { let h = 2166136261; for (const c of String(s)) { h ^= c.charCodeAt(0); h = Math.imul(h, 16777619); } return h >>> 0; };

// ---------------------------------------------------------------- Comando equivalente (formularios de la consola)
export function buildCommand(tp, name, data, region) {
  const svc = SERVICES.find((s) => s.id === tp.service);
  const cli = tp.cliSvc || svc.cli;
  const rg = tp.global ? '' : ` --region ${region}`;
  const flags = () => {
    const out = [];
    for (const f of tp.fields) {
      if (!fieldVisible(f, data)) continue;
      const v = data[f.id];
      const isDefault = JSON.stringify(v) === JSON.stringify(f.def);
      if (f.type === 'bool') { if (v !== undefined && !!v !== !!f.def) out.push(v ? `--${f.flag || kebab(f.id)}` : `--no-${f.flag || kebab(f.id)}`); continue; }
      if (isEmpty(v) || (isDefault && !f.req)) continue;
      if (f.type === 'password') { out.push(`--${f.flag || kebab(f.id)} '********'`); continue; }
      if (Array.isArray(v)) out.push(`--${f.flag || kebab(f.id)} ${v.map(q).join(' ')}`);
      else if (typeof v === 'object') out.push(`--${f.flag || kebab(f.id)} ${Object.entries(v).map(([k, x]) => `${k}=${x}`).join(',')}`);
      else if (f.type === 'code') out.push(`--${f.flag || kebab(f.id)} file://${f.id}.json`);
      else out.push(`--${f.flag || kebab(f.id)} ${q(v)}`);
    }
    return out;
  };
  const j = (base, fl) => [base + rg, ...fl].join(' \\\n    ');
  const d = data;
  switch (tp.key) {
    case 'ec2.instances': return j('aws ec2 run-instances', [`--image-id resolve:ssm:/aws/service/${String(d.ami).split(' ')[0]}`, `--instance-type ${d.instance_type}`, '--count 1', ...(d.subnet ? [`--subnet-id ${d.subnet}`] : []), ...(d.key_pair ? [`--key-name ${d.key_pair}`] : []), ...((d.security_groups || []).length ? [`--security-group-ids ${d.security_groups.join(' ')}`] : []), `--block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=${d.volume_size || 8},VolumeType=${d.volume_type || 'gp3'}}'`, ...(d.imdsv2 && d.imdsv2.startsWith('V2') ? ['--metadata-options HttpTokens=required'] : []), `--tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=${name}}]'`]);
    case 'vpc.vpcs': return j('aws ec2 create-vpc', [`--cidr-block ${d.cidr}`, `--tag-specifications 'ResourceType=vpc,Tags=[{Key=Name,Value=${name}}]'`]);
    case 'vpc.subnets': return j('aws ec2 create-subnet', [`--vpc-id ${d.vpc}`, `--cidr-block ${d.cidr}`, `--availability-zone ${d.availability_zone}`, `--tag-specifications 'ResourceType=subnet,Tags=[{Key=Name,Value=${name}}]'`]);
    case 'vpc.securitygroups': return [j('aws ec2 create-security-group', [`--group-name ${q(name)}`, `--description ${q(d.description || name)}`, `--vpc-id ${d.vpc}`]), ...(d.inbound || []).map((r) => { const [p, port, src] = r.split(':'); return `aws ec2 authorize-security-group-ingress${rg} --group-id <sg-id> --protocol ${p === 'all' ? '-1' : p} --port ${port} ${src.startsWith('sg-') ? `--source-group ${src}` : `--cidr ${src}`}`; })].join('\n');
    case 'eks.clusters': return j('aws eks create-cluster', [`--name ${name}`, `--kubernetes-version ${d.version}`, `--role-arn arn:aws:iam::<account>:role/${d.role}`, `--resources-vpc-config subnetIds=${(d.subnets || []).join(',')}${(d.security_groups || []).length ? `,securityGroupIds=${d.security_groups.join(',')}` : ''},endpointPublicAccess=${d.endpoint_access !== 'Private'},endpointPrivateAccess=${d.endpoint_access !== 'Public'}`, `--access-config authenticationMode=${({ 'EKS API': 'API', 'EKS API and ConfigMap': 'API_AND_CONFIG_MAP', ConfigMap: 'CONFIG_MAP' })[d.auth_mode] || 'API'}`, `--upgrade-policy supportType=${d.upgrade_policy || 'STANDARD'}`, ...((d.logging || []).length ? [`--logging '{"clusterLogging":[{"types":${JSON.stringify(d.logging)},"enabled":true}]}'`] : [])]) + `\n# eksctl: eksctl create cluster --name ${name} --region ${region} --version ${d.version} --without-nodegroup`;
    case 'eks.nodegroups': return j('aws eks create-nodegroup', [`--cluster-name ${d.cluster}`, `--nodegroup-name ${name}`, `--node-role arn:aws:iam::<account>:role/${d.node_role}`, `--subnets ${(d.subnets || []).join(' ') || '<subnet-ids>'}`, `--instance-types ${d.instance_type}`, `--scaling-config minSize=${d.min_size},maxSize=${d.max_size},desiredSize=${d.desired}`, `--ami-type ${d.ami_type}`, `--capacity-type ${d.capacity_type}`, `--kubernetes-version ${d.version}`]) + `\n# eksctl: eksctl create nodegroup --cluster ${d.cluster} --name ${name} --node-type ${d.instance_type} --nodes ${d.desired} --nodes-min ${d.min_size} --nodes-max ${d.max_size}`;
    case 'eks.addons': return j('aws eks create-addon', [`--cluster-name ${d.cluster}`, `--addon-name ${name}`, ...(d.addon_version ? [`--addon-version ${d.addon_version}`] : []), ...(d.service_account_role ? [`--service-account-role-arn arn:aws:iam::<account>:role/${d.service_account_role}`] : []), `--resolve-conflicts ${d.conflict || 'OVERWRITE'}`]);
    case 'eks.access': return [j('aws eks create-access-entry', [`--cluster-name ${d.cluster}`, `--principal-arn ${name}`, `--type ${d.entry_type || 'STANDARD'}`]), ...(d.policies || []).map((p) => `aws eks associate-access-policy${rg} --cluster-name ${d.cluster} --principal-arn ${name} --policy-arn arn:aws:eks::aws:cluster-access-policy/${p} --access-scope type=${d.access_scope || 'cluster'}${d.access_scope === 'namespace' ? `,namespaces=${(d.namespaces || []).join(',')}` : ''}`)].join('\n');
    case 'eks.podidentity': return j('aws eks create-pod-identity-association', [`--cluster-name ${d.cluster}`, `--namespace ${d.namespace}`, `--service-account ${name}`, `--role-arn arn:aws:iam::<account>:role/${d.role}`]);
    case 's3.buckets': return `aws s3 mb s3://${name} --region ${d.bucket_region || region}` + (d.versioning ? `\naws s3api put-bucket-versioning --bucket ${name} --versioning-configuration Status=Enabled` : '') + (d.block_public ? `\naws s3api put-public-access-block --bucket ${name} --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true` : '');
    case 's3.objects': return `aws s3 cp ./${name.split('/').pop()} s3://${d.bucket}/${name} --storage-class ${d.storage_class || 'STANDARD'}`;
    case 'iam.roles': return j('aws iam create-role', [`--role-name ${name}`, '--assume-role-policy-document file://trust-policy.json', ...(d.description ? [`--description ${q(d.description)}`] : [])]) + (d.policies || []).map((p) => `\naws iam attach-role-policy --role-name ${name} --policy-arn arn:aws:iam::aws:policy/${p}`).join('') + (d.customer_policies || []).map((p) => `\naws iam attach-role-policy --role-name ${name} --policy-arn arn:aws:iam::<account>:policy/${p}`).join('');
    case 'iam.users': return `aws iam create-user --user-name ${name}` + (d.groups || []).map((g) => `\naws iam add-user-to-group --user-name ${name} --group-name ${g}`).join('') + (d.console_access ? `\naws iam create-login-profile --user-name ${name} --password '********' --password-reset-required` : '');
    case 'iam.policies': return `aws iam create-policy --policy-name ${name} --policy-document file://policy.json`;
    case 'iam.oidc': return `aws iam create-open-id-connect-provider --url https://${name} --client-id-list ${(d.audiences || ['sts.amazonaws.com']).join(' ')} --thumbprint-list ${d.thumbprint || '<thumbprint>'}`;
    case 'rds.instances': { const [engine, ver] = String(d.engine).split(' '); return j('aws rds create-db-instance', [`--db-instance-identifier ${name}`, `--engine ${engine}`, `--engine-version ${ver}`, `--db-instance-class ${d.instance_class}`, `--allocated-storage ${d.storage}`, `--storage-type ${d.storage_type}`, `--master-username ${d.master_username}`, d.manage_secret ? '--manage-master-user-password' : "--master-user-password '********'", d.multi_az ? '--multi-az' : '--no-multi-az', ...(d.subnet_group ? [`--db-subnet-group-name ${d.subnet_group}`] : []), d.encrypted ? '--storage-encrypted' : '', `--backup-retention-period ${d.backup_retention}`, ...(d.deletion_protection ? ['--deletion-protection'] : [])].filter(Boolean)); }
    case 'route53.records': return `aws route53 change-resource-record-sets --hosted-zone-id <zone-id> --change-batch '${JSON.stringify({ Changes: [{ Action: 'UPSERT', ResourceRecordSet: { Name: name, Type: d.record_type, ...(d.alias ? { AliasTarget: { DNSName: d.value, EvaluateTargetHealth: true, HostedZoneId: '<alias-zone-id>' } } : { TTL: d.ttl, ResourceRecords: String(d.value).split(',').map((v) => ({ Value: v.trim() })) }), ...(d.set_id ? { SetIdentifier: d.set_id } : {}), ...(d.routing === 'Weighted' ? { Weight: d.weight } : {}), ...(d.routing === 'Latency' ? { Region: d.latency_region } : {}) } }] })}'`;
    case 'route53.zones': return `aws route53 create-hosted-zone --name ${name} --caller-reference $(date +%s)`;
    case 'acm.certificates': return j('aws acm request-certificate', [`--domain-name ${name}`, `--validation-method ${d.validation === 'Email validation' ? 'EMAIL' : 'DNS'}`, ...((d.sans || []).length ? [`--subject-alternative-names ${d.sans.join(' ')}`] : [])]);
    case 'cloudwatch.alarms': return j('aws cloudwatch put-metric-alarm', [`--alarm-name ${q(name)}`, `--namespace ${d.namespace}`, `--metric-name ${d.metric}`, `--statistic ${d.statistic}`, `--period ${d.period}`, `--threshold ${d.threshold}`, `--comparison-operator ${d.comparison}`, `--evaluation-periods ${d.evaluation}`, `--datapoints-to-alarm ${d.datapoints}`, ...(Object.keys(d.dimensions || {}).length ? [`--dimensions ${Object.entries(d.dimensions).map(([k, v]) => `Name=${k},Value=${v}`).join(' ')}`] : []), ...(d.sns_topic ? [`--alarm-actions arn:aws:sns:${region}:<account>:${d.sns_topic}`] : [])]);
    case 'cloudwatch.loggroups': return `aws logs create-log-group --log-group-name ${name}${rg}` + (d.retention && d.retention !== 'Never expire' ? `\naws logs put-retention-policy --log-group-name ${name} --retention-in-days ${({ '1 day': 1, '7 days': 7, '14 days': 14, '30 days': 30, '90 days': 90, '1 year': 365, '10 years': 3653 })[d.retention]}${rg}` : '');
    case 'sqs.queues': return `aws sqs create-queue --queue-name ${name}${rg}${d.queue_type === 'FIFO' ? ' --attributes FifoQueue=true' : ''}`;
    case 'sns.topics': return `aws sns create-topic --name ${name}${rg}`;
    case 'kms.keys': return `aws kms create-key --description ${q(d.description || name)}${rg}\naws kms create-alias --alias-name ${name} --target-key-id <key-id>${rg}${d.rotation ? `\naws kms enable-key-rotation --key-id <key-id>${rg}` : ''}`;
    case 'secretsmanager.secrets': return `aws secretsmanager create-secret --name ${name} --secret-string '********'${rg}`;
    case 'ecr.repositories': return `aws ecr create-repository --repository-name ${name} --image-tag-mutability ${d.tag_mutability} --image-scanning-configuration scanOnPush=${!!d.scan_on_push}${rg}`;
    case 'lambda.functions': return j('aws lambda create-function', [`--function-name ${name}`, `--runtime ${d.runtime}`, `--handler ${d.handler}`, `--role arn:aws:iam::<account>:role/${d.role}`, `--memory-size ${d.memory}`, `--timeout ${d.timeout}`, '--zip-file fileb://function.zip']);
    case 'stepfunctions.statemachines': return `aws stepfunctions create-state-machine --name ${name} --definition file://definition.asl.json --role-arn arn:aws:iam::<account>:role/${d.role} --type ${d.sm_type}${rg}`;
    case 'cloudformation.stacks': return `aws cloudformation create-stack --stack-name ${name} --template-body file://template.yaml${Object.keys(d.parameters || {}).length ? ` --parameters ${Object.entries(d.parameters).map(([k, v]) => `ParameterKey=${k},ParameterValue=${v}`).join(' ')}` : ''}${(d.capabilities || []).length ? ` --capabilities ${d.capabilities.join(' ')}` : ''}${rg}`;
    case 'ssm.parameters': return `aws ssm put-parameter --name ${name} --type ${d.param_type} --value ${q(d.param_type === 'SecureString' ? '********' : d.value)}${rg}`;
    case 'apigateway.apis': return `aws apigatewayv2 create-api --name ${q(name)} --protocol-type ${d.protocol}${rg}`;
    case 'apigateway.authorizers': return `aws apigatewayv2 create-authorizer --api-id <api-id> --name ${name} --authorizer-type ${d.authorizer_type === 'JWT' ? 'JWT' : 'REQUEST'} --identity-source '${d.identity_source}'${d.authorizer_type === 'JWT' ? ` --jwt-configuration Audience=${(d.audience || []).join(',')},Issuer=${d.issuer}` : ''}${rg}`;
    case 'apigateway.routes': return `aws apigatewayv2 create-route --api-id <api-id> --route-key ${q(name)}${d.authorizer ? ' --authorization-type JWT --authorizer-id <authorizer-id>' : ''}${rg}`;
    case 'organizations.accounts': return `aws organizations create-account --email ${d.email} --account-name ${q(name)}`;
    case 'billing.budgets': return `aws budgets create-budget --account-id <account> --budget '{"BudgetName":"${name}","BudgetLimit":{"Amount":"${d.amount}","Unit":"USD"},"TimeUnit":"${String(d.period).toUpperCase()}","BudgetType":"COST"}' --notifications-with-subscribers file://notifications.json`;
    default:
  }
  const verb = `create-${kebab(String(tp.singular.en).toLowerCase().replace(/\s+/g, '-'))}`;
  return j(`aws ${cli} ${verb}`, [`--name ${q(name)}`, ...flags()]);
}

// ---------------------------------------------------------------- Analizador de argumentos
export function tokenize(line) {
  const out = []; let cur = '', quote = null, has = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (quote) { if (c === quote) quote = null; else if (c === '\\' && quote === '"' && (line[i + 1] === '"' || line[i + 1] === '\\')) { cur += line[i + 1]; i++; } else cur += c; continue; }
    if (c === '"' || c === "'") { quote = c; has = true; continue; }
    if (/\s/.test(c)) { if (cur || has) out.push(cur); cur = ''; has = false; continue; }
    if (c === '\\' && line[i + 1] === '\n') { i++; continue; }
    cur += c;
  }
  if (cur || has) out.push(cur);
  return out;
}
const BOOL_FLAGS = new Set(['approve', 'all-regions', 'force', 'recursive', 'multi-az', 'no-multi-az', 'skip-final-snapshot', 'apply-immediately', 'with-decryption', 'overwrite', 'follow', 'help', 'no-cli-pager', 'no-paginate', 'debug', 'dryrun', 'dry-run', 'wait', 'without-nodegroup', 'manage-master-user-password', 'storage-encrypted', 'deletion-protection', 'no-deletion-protection', 'quiet', 'override-existing-serviceaccounts', 'force-delete-without-recovery', 'all-namespaces', 'no-verify-ssl', 'human-readable', 'summarize', 'publicly-accessible', 'no-publicly-accessible', 'enable-key-rotation', 'version', 'watch', 'show-labels']);
export function parseArgs(tokens) {
  const pos = [], flags = {};
  for (let i = 0; i < tokens.length; i++) {
    const tk = tokens[i];
    if (tk.startsWith('--') && tk.length > 2) {
      const eq = tk.indexOf('=');
      const k = eq > 0 ? tk.slice(2, eq) : tk.slice(2);
      if (eq > 0) { flags[k] = tk.slice(eq + 1); continue; }
      if (BOOL_FLAGS.has(k)) { flags[k] = true; continue; }
      const vals = [];
      while (tokens[i + 1] !== undefined && !(tokens[i + 1].startsWith('--') && tokens[i + 1].length > 2)) { vals.push(tokens[++i]); }
      flags[k] = vals.length === 0 ? true : vals.length === 1 ? vals[0] : vals;
    } else if (/^-[a-zA-Z]$/.test(tk)) {
      const k = tk.slice(1);
      if ('noflc'.includes(k) && tokens[i + 1] !== undefined && !tokens[i + 1].startsWith('-')) { flags[k] = tokens[++i]; } else flags[k] = true;
    } else pos.push(tk);
  }
  return { pos, flags };
}
const arr = (v) => (v === undefined || v === true ? [] : Array.isArray(v) ? v.flatMap((x) => String(x).split(/[\s]+/)) : String(v).split(/\s+/)).filter(Boolean);
// "Name=instance-state-name,Values=running,stopped"  →  { 'instance-state-name': ['running','stopped'] }
function parseFilters(v) {
  const out = {};
  for (const f of arr(v)) {
    const m = /Name=([^,]+),Values=(.+)/.exec(f);
    if (m) out[m[1]] = m[2].split(',');
  }
  return out;
}
// "minSize=1,maxSize=3,desiredSize=2" → objeto
function shorthand(v) {
  if (v === undefined || v === true) return {};
  const s = Array.isArray(v) ? v.join(',') : String(v);
  if (s.trim().startsWith('{')) { try { return JSON.parse(s); } catch { /* sigue */ } }
  const out = {};
  for (const part of s.match(/(\w+)=(\[[^\]]*\]|[^,]*)/g) || []) { const i = part.indexOf('='); let val = part.slice(i + 1); if (val.startsWith('[')) val = val.slice(1, -1).split(','); out[part.slice(0, i)] = val; }
  return out;
}

// ---------------------------------------------------------------- JMESPath (subconjunto) para --query
export function jmes(expr, data) {
  let i = 0; const s = String(expr).trim();
  const ws = () => { while (/\s/.test(s[i] || '')) i++; };
  const peek = (t) => { ws(); return s.startsWith(t, i); };
  const eat = (t) => { ws(); if (s.startsWith(t, i)) { i += t.length; return true; } return false; };
  const ident = () => { ws(); const m = /^[A-Za-z_][\w-]*|^"[^"]*"/.exec(s.slice(i)); if (!m) return null; i += m[0].length; return m[0].replace(/^"|"$/g, ''); };
  const literal = () => {
    ws();
    if (s[i] === "'") { const j = s.indexOf("'", i + 1); const v = s.slice(i + 1, j); i = j + 1; return { lit: v }; }
    if (s[i] === '`') { const j = s.indexOf('`', i + 1); const raw = s.slice(i + 1, j); i = j + 1; try { return { lit: JSON.parse(raw) }; } catch { return { lit: raw }; } }
    const m = /^-?\d+(\.\d+)?/.exec(s.slice(i)); if (m) { i += m[0].length; return { lit: Number(m[0]) }; }
    return null;
  };
  // Devuelve una función (valor) => resultado. Las proyecciones se marcan con .proj
  function parsePipe() { let left = parseOr(); while (eat('|')) { const l = left, r = parseOr(); left = (v) => r(unproj(l(v))); } return left; }
  function parseOr() { let left = parseAnd(); while (peek('||')) { i += 2; const l = left, r = parseAnd(); left = (v) => { const a = unproj(l(v)); return truthy(a) ? a : r(v); }; } return left; }
  function parseAnd() { let left = parseCmp(); while (peek('&&')) { i += 2; const l = left, r = parseCmp(); left = (v) => { const a = unproj(l(v)); return truthy(a) ? r(v) : a; }; } return left; }
  function parseCmp() {
    const left = parseChain();
    ws();
    const m = /^(==|!=|<=|>=|<|>)/.exec(s.slice(i));
    if (!m) return left;
    i += m[0].length;
    const lit = literal(); const right = lit ? () => lit.lit : parseChain();
    const op = m[0];
    return (v) => { const a = unproj(left(v)), b = unproj(right(v)); switch (op) { case '==': return JSON.stringify(a) === JSON.stringify(b); case '!=': return JSON.stringify(a) !== JSON.stringify(b); case '<': return a < b; case '>': return a > b; case '<=': return a <= b; default: return a >= b; } };
  }
  function parseTerm() {
    ws();
    if (eat('!')) { const t = parseTerm(); return (v) => !truthy(unproj(t(v))); }
    if (eat('(')) { const e = parsePipe(); eat(')'); return e; }
    if (eat('@')) return (v) => v;
    if (peek('{')) { i++; const pairs = []; do { const k = ident(); eat(':'); pairs.push([k, parsePipe()]); } while (eat(',')); eat('}'); return (v) => (v == null ? null : Object.fromEntries(pairs.map(([k, f]) => [k, unproj(f(v))]))); }
    const lit = literal(); if (lit) return () => lit.lit;
    if (peek('[')) return (v) => v; // empieza con proyección / índice: se trata en parseChain
    if (eat('*')) return wildcardObj;
    const id = ident();
    if (id === null) throw new Error(`Bad jmespath expression: ${s}`);
    if (peek('(')) { i++; const args = []; if (!eat(')')) { do { args.push(parsePipe()); } while (eat(',')); eat(')'); } return (v) => callFn(id, args.map((a) => unproj(a(v)))); }
    return (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v[id] ?? null : null);
  }
  function wildcardObj(v) { if (!v || typeof v !== 'object' || Array.isArray(v)) return null; return proj(Object.values(v)); }
  function parseChain() {
    let f = parseTerm();
    for (;;) {
      ws();
      if (s[i] === '.' && s[i + 1] !== '.') {
        i++;
        if (peek('{') || peek('[')) {
          const g = parseBracketOrHash(); const prev = f; f = (v) => apply(prev(v), g);
        } else if (eat('*')) { const prev = f; f = (v) => apply(prev(v), wildcardObj); }
        else { const name = ident(); const prev = f; f = (v) => apply(prev(v), (x) => (x && typeof x === 'object' && !Array.isArray(x) ? x[name] ?? null : null)); }
        continue;
      }
      if (s[i] === '[') {
        const prev = f;
        if (eat('[]')) { f = (v) => flatten(prev(v)); continue; }
        if (eat('[*]')) { f = (v) => { const x = prev(v); const a = x && x.proj ? x : unproj(x); return Array.isArray(a) ? (a.proj ? proj(a) : proj([...a])) : null; }; continue; }
        if (peek('[?')) { i += 2; const cond = parsePipe(); eat(']'); f = (v) => { const a = unproj(prev(v)); return Array.isArray(a) ? proj(a.filter((x) => truthy(unproj(cond(x))))) : null; }; continue; }
        const m = /^\[\s*(-?\d+)?\s*(:\s*(-?\d+)?\s*)?\]/.exec(s.slice(i));
        if (m) {
          i += m[0].length;
          if (m[2] !== undefined) { const a0 = m[1] === undefined ? undefined : Number(m[1]); const b0 = m[3] === undefined ? undefined : Number(m[3]); f = (v) => apply(prev(v), (x) => (Array.isArray(x) ? proj(x.slice(a0, b0)) : null)); continue; }
          const n = Number(m[1]);
          f = (v) => apply(prev(v), (x) => (Array.isArray(x) ? (n < 0 ? x[x.length + n] : x[n]) ?? null : null));
          continue;
        }
        // lista multiselección [a, b]
        i++; const items = []; do { items.push(parsePipe()); } while (eat(',')); eat(']');
        f = (v) => apply(prev(v), (x) => (x == null ? null : items.map((g) => unproj(g(x)))));
        continue;
      }
      return f;
    }
  }
  function parseBracketOrHash() {
    if (peek('{')) return parseTerm();
    i++; const items = []; do { items.push(parsePipe()); } while (eat(',')); eat(']');
    return (x) => (x == null ? null : items.map((g) => unproj(g(x))));
  }
  const proj = (a) => { const r = [...a]; r.proj = true; return r; };
  const unproj = (v) => v;
  function apply(v, g) { if (Array.isArray(v) && v.proj) return proj(v.map(g).filter((x) => x !== null && x !== undefined)); return g(v); }
  function flatten(v) { const a = v && v.proj ? v : v; if (!Array.isArray(a)) return null; return proj(a.flatMap((x) => (Array.isArray(x) ? x : [x])).filter((x) => x !== null && x !== undefined)); }
  function truthy(v) { return !(v === null || v === undefined || v === false || v === '' || (Array.isArray(v) && !v.length) || (typeof v === 'object' && !Array.isArray(v) && !Object.keys(v).length)); }
  function callFn(name, a) {
    switch (name) {
      case 'length': return a[0] == null ? null : (typeof a[0] === 'object' && !Array.isArray(a[0]) ? Object.keys(a[0]).length : a[0].length);
      case 'sort': return [...(a[0] || [])].sort();
      case 'sort_by': return a[0];
      case 'join': return (a[1] || []).join(a[0]);
      case 'contains': return Array.isArray(a[0]) ? a[0].includes(a[1]) : String(a[0] ?? '').includes(a[1]);
      case 'starts_with': return String(a[0] ?? '').startsWith(a[1]);
      case 'keys': return Object.keys(a[0] || {});
      case 'max': return Math.max(...(a[0] || []));
      case 'min': return Math.min(...(a[0] || []));
      case 'sum': return (a[0] || []).reduce((x, y) => x + y, 0);
      case 'to_string': return typeof a[0] === 'string' ? a[0] : JSON.stringify(a[0]);
      default: throw new Error(`Unknown function: ${name}()`);
    }
  }
  const fn = parsePipe();
  ws(); if (i < s.length) throw new Error(`Bad jmespath expression: Unexpected token at column ${i}: ${s.slice(i)}`);
  const r = fn(data);
  const clean = (v) => (Array.isArray(v) ? v.map(clean) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([k, x]) => [k, clean(x)])) : v);
  return clean(r);
}

// ---------------------------------------------------------------- Formatos de salida
function fmtText(v) {
  if (v === null || v === undefined) return 'None';
  if (Array.isArray(v)) {
    if (v.every((x) => x === null || typeof x !== 'object')) return v.map((x) => (x === null ? 'None' : String(x))).join('\t');
    return v.map((x) => fmtText(x)).join('\n');
  }
  if (typeof v === 'object') {
    const scal = Object.entries(v).filter(([, x]) => x === null || typeof x !== 'object');
    const nested = Object.entries(v).filter(([, x]) => x !== null && typeof x === 'object');
    const lines = [];
    if (scal.length) lines.push(scal.map(([, x]) => (x === null ? 'None' : String(x))).join('\t'));
    for (const [k, x] of nested) { const t = fmtText(x); if (t) lines.push(Array.isArray(x) && x.every((y) => y === null || typeof y !== 'object') ? `${k.toUpperCase()}\t${t}` : t); }
    return lines.join('\n');
  }
  return String(v);
}
function fmtTable(title, v) {
  const cellStr = (x) => (x === null || x === undefined ? 'None' : typeof x === 'object' ? JSON.stringify(x) : String(x));
  let rows, cols;
  const pickArray = (o) => (Array.isArray(o) ? o : o && typeof o === 'object' ? Object.values(o).find(Array.isArray) : null);
  const a = pickArray(v);
  if (a && a.length && a.every((x) => x && typeof x === 'object' && !Array.isArray(x))) {
    const flat = a.flatMap((x) => { const inner = Object.values(x).find((y) => Array.isArray(y) && y.length && typeof y[0] === 'object'); return inner && Object.keys(x).length <= 3 ? inner : [x]; });
    cols = [...new Set(flat.flatMap((x) => Object.keys(x).filter((k) => x[k] === null || typeof x[k] !== 'object' || (x[k] && x[k].Name && Object.keys(x[k]).length <= 2))))].slice(0, 8);
    rows = flat.map((x) => cols.map((c) => (x[c] && typeof x[c] === 'object' && x[c].Name ? x[c].Name : cellStr(x[c]))));
  } else if (a && a.length && a.every(Array.isArray)) { const n = Math.max(...a.map((x) => x.length)); cols = Array.from({ length: n }, (_, k) => `${k + 1}`); rows = a.map((x) => cols.map((_, k) => cellStr(x[k]))); return renderTable(title, cols, rows, false); }
  else if (a) { cols = [title]; rows = a.map((x) => [cellStr(Array.isArray(x) ? x.join(', ') : x)]); return renderTable(title, cols, rows, false); }
  else if (v && typeof v === 'object') {
    const inner = Object.values(v).length === 1 && Object.values(v)[0] && typeof Object.values(v)[0] === 'object' ? Object.values(v)[0] : v;
    cols = ['Key', 'Value']; rows = Object.entries(inner).filter(([, x]) => x === null || typeof x !== 'object' || Array.isArray(x)).map(([k, x]) => [k, Array.isArray(x) ? x.map(cellStr).join(', ') : cellStr(x)]);
  } else { cols = [title]; rows = [[cellStr(v)]]; }
  return renderTable(title, cols, rows, true);
}
function renderTable(title, cols, rows, header) {
  const w = cols.map((c, k) => Math.max(header ? c.length : 0, ...rows.map((r) => String(r[k]).length)) + 2);
  const minTotal = title.length + 2;
  const cur = w.reduce((x, y) => x + y, 0) + w.length - 1;
  if (cur < minTotal) w[w.length - 1] += minTotal - cur;
  const total = w.reduce((x, y) => x + y, 0) + w.length - 1;
  const sep = '+' + w.map((n) => '-'.repeat(n)).join('+') + '+';
  const pad = (t, n) => ` ${String(t).padEnd(n - 1)}`;
  const center = (t) => { const tt = t.slice(0, total); const l = Math.floor((total - tt.length) / 2); return '|' + ' '.repeat(l) + tt + ' '.repeat(total - tt.length - l) + '|'; };
  return ['-'.repeat(total + 2), center(title), sep, ...(header ? ['|' + cols.map((c, k) => pad(c, w[k])).join('|') + '|', sep] : []), ...rows.map((r) => '|' + r.map((c, k) => pad(c, w[k])).join('|') + '|'), sep].join('\n');
}
function fmtYaml(v, ind = '') {
  if (v === null || v === undefined) return 'null';
  if (Array.isArray(v)) return v.length ? v.map((x) => (x && typeof x === 'object' ? `${ind}- ${fmtYaml(x, ind + '  ').trimStart()}` : `${ind}- ${x}`)).join('\n') : '[]';
  if (typeof v === 'object') return Object.entries(v).map(([k, x]) => (x && typeof x === 'object' && (Array.isArray(x) ? x.length : Object.keys(x).length) ? `${ind}${k}:\n${fmtYaml(x, ind + '  ')}` : `${ind}${k}: ${x && typeof x === 'object' ? (Array.isArray(x) ? '[]' : '{}') : x === null ? 'null' : typeof x === 'string' && /[:#{}[\],&*?|<>=!%@`]/.test(x) ? `'${x}'` : x}`)).join('\n');
  return String(v);
}

// ---------------------------------------------------------------- Errores con el formato de la AWS CLI
class CliError extends Error { constructor(msg, code = 254) { super(msg); this.code = code; } }
const opName = (cmd) => pascal(cmd);

// =====================================================================
export class AwsCli {
  constructor(ctx) {
    this.ctx = ctx;
    this.cfg = { region: null, output: 'json' };
    this.kube = null; // { cluster, region, arn }
  }
  get es() { return this.ctx.lang() === 'es'; }
  get account() { return this.ctx.account(); }
  region(flags = {}) { return flags.region || this.cfg.region || this.ctx.region(); }
  print(t, cls = '') { this.ctx.print(t, cls); }
  err(t) { this.ctx.print(t, 'err'); }
  // ---- acceso a datos
  A() { return `/accounts/${encodeURIComponent(this.account)}`; }
  async list(type, region) { return this.ctx.api.get(`${this.A()}/resources?type=${type}&region=${encodeURIComponent(region || 'all')}`); }
  async find(type, region, v, pred = () => true) { return (await this.list(type, region)).find((r) => (r.name === v || r.rid === v || r.arn === v || r.data.id === v) && pred(r)); }
  async create(type, name, data, region) { const r = await this.ctx.api.post(`${this.A()}/resources`, { type, name, data, region }); this.ctx.onChange(); return r; }
  async update(r, data) { const x = await this.ctx.api.put(`${this.A()}/resources/${r.id}`, { data }); this.ctx.onChange(); return x; }
  async del(r, force = false) { const x = await this.ctx.api.del(`${this.A()}/resources/${r.id}${force ? '?force=1' : ''}`); this.ctx.onChange(); return x; }
  async act(r, action, params = {}) { const x = await this.ctx.api.post(`${this.A()}/resources/${r.id}/actions/${action}`, { params }); this.ctx.onChange(); return x; }
  // ---- salida
  out(v, flags, title = 'Result') {
    let val = v;
    if (flags.query && flags.query !== true) {
      try { val = jmes(flags.query, v); } catch (e) { throw new CliError(`\n${e.message}`, 255); }
    }
    const o = flags.output || this.cfg.output || 'json';
    if (val === undefined) return true;
    if (o === 'text') this.print(fmtText(val));
    else if (o === 'table') this.print(fmtTable(title, val));
    else if (o === 'yaml') this.print(fmtYaml(val));
    else this.print(JSON.stringify(val, null, 4));
    return true;
  }
  need(flags, ...names) {
    for (const n of names) if (flags[n] === undefined || flags[n] === true) throw new CliError(`\naws: error: the following arguments are required: --${n}`, 252);
  }
  async readParam(v) {
    if (typeof v !== 'string') return v;
    const m = /^(file|fileb):\/\/(.+)$/.exec(v);
    if (!m) return v;
    const c = this.ctx.fs.get(m[2].replace(/^\.\//, ''));
    if (c === undefined) throw new CliError(`\nError parsing parameter: Unable to load paramfile ${v}: [Errno 2] No such file or directory: '${m[2]}'`, 252);
    return c;
  }

  // ------------------------------------------------------------ Entrada principal
  async run(line) {
    const tokens = tokenize(line);
    const [cmd, ...rest] = tokens;
    try {
      if (cmd === 'aws') return await this.aws(rest);
      if (cmd === 'eksctl') return await this.eksctl(rest);
      if (cmd === 'kubectl' || cmd === 'k') return await this.kubectl(rest);
      throw new CliError(`-bash: ${cmd}: command not found`, 127);
    } catch (e) {
      if (e instanceof CliError) { this.err(e.message.replace(/^\n/, '')); return false; }
      this.err(e.awsMsg || `\nAn error occurred: ${e.message}`);
      return false;
    }
  }
  // Traduce un error de la API ("Code: mensaje") al formato de la CLI
  apiErr(e, op) {
    const m = /^([A-Za-z.]+(?:Exception|Error|Violation|NotFound|Range|Conflict|Exists|Empty|NotEmpty|Permitted|Document|State|Batch|Definition|Delete|Value)?):\s*([\s\S]*)$/.exec(e.message);
    const code = m ? m[1] : 'ValidationException';
    const msg = m ? m[2] : e.message;
    const err = new CliError(`\nAn error occurred (${code}) when calling the ${op} operation: ${msg}`);
    return err;
  }
  async call(op, fn) { try { return await fn(); } catch (e) { if (e instanceof CliError) throw e; throw this.apiErr(e, op); } }

  async aws(args) {
    const { pos, flags } = parseArgs(args);
    if (flags.version === true && !pos.length) { this.print('aws-cli/2.27.50 Python/3.13.4 Linux/6.1.134-152.225.amzn2023.x86_64 exec-env/CloudShell exe/x86_64.amzn.2023'); return true; }
    if (flags.region && flags.region !== true && !REGION_CODES.includes(flags.region)) throw new CliError(`\nCould not connect to the endpoint URL: "https://${pos[0] || 'sts'}.${flags.region}.amazonaws.com/"`, 255);
    const [svc, cmd] = pos;
    if (!svc || svc === 'help' || flags.help === true && !cmd) return this.help();
    if (!cmd || cmd === 'help' || flags.help === true) return this.svcHelp(svc);
    const region = this.region(flags);
    const h = {
      configure: () => this.configure(pos.slice(1), flags),
      sts: () => this.sts(cmd, flags),
      ec2: () => this.ec2(cmd, flags, region),
      eks: () => this.eks(cmd, flags, region),
      s3: () => this.s3(cmd, pos.slice(2), flags, region),
      s3api: () => this.s3api(cmd, flags, region),
      iam: () => this.iam(cmd, flags),
      rds: () => this.rds(cmd, flags, region),
      route53: () => this.route53(cmd, flags),
      cloudwatch: () => this.cloudwatch(cmd, flags, region),
      logs: () => this.logs(cmd, pos.slice(2), flags, region),
      acm: () => this.acm(cmd, flags, region),
      kms: () => this.kms(cmd, flags, region),
      secretsmanager: () => this.secrets(cmd, flags, region),
      ecr: () => this.ecr(cmd, flags, region),
      lambda: () => this.lambda(cmd, flags, region),
      sqs: () => this.sqs(cmd, flags, region),
      sns: () => this.sns(cmd, flags, region),
      stepfunctions: () => this.sfn(cmd, flags, region),
      cloudformation: () => this.cfn(cmd, flags, region),
      ssm: () => this.ssm(cmd, flags, region),
      organizations: () => this.orgs(cmd, flags),
      ce: () => this.ce(cmd, flags, region),
      budgets: () => this.budgets(cmd, flags),
      cloudtrail: () => this.cloudtrail(cmd, flags, region),
      apigatewayv2: () => this.apigw(cmd, flags, region),
      elbv2: () => this.elbv2(cmd, flags, region),
      autoscaling: () => this.asg(cmd, flags, region),
      synthetics: () => this.synthetics(cmd, flags, region),
    }[svc];
    if (h) { const r = await h(); if (r !== undefined) return r; }
    return this.generic(svc, cmd, flags, region);
  }

  help() {
    this.print(this.es ? `AWS CLI simulada (CloudShell). Uso: aws <servicio> <comando> [opciones] [--region R] [--output json|table|text|yaml] [--query JMESPATH]
  aws sts get-caller-identity              aws configure list | get region | set region eu-west-1
  aws ec2 describe-instances|run-instances|start-instances|stop-instances|terminate-instances
  aws ec2 describe-vpcs|create-vpc|describe-subnets|create-subnet|describe-security-groups|create-security-group
  aws eks list-clusters|describe-cluster|update-kubeconfig|update-cluster-version|describe-cluster-versions
  aws eks list-nodegroups|describe-nodegroup|create-nodegroup|update-nodegroup-config|update-nodegroup-version
  aws eks list-addons|create-addon|describe-addon-versions|list-access-entries|create-access-entry|associate-access-policy
  aws eks list-pod-identity-associations|create-pod-identity-association
  aws s3 ls|mb|rb|cp|rm|presign      aws s3api list-buckets|put-bucket-versioning
  aws iam list-roles|get-role|create-role|attach-role-policy|list-users|create-user|list-policies|create-policy
  aws iam list-open-id-connect-providers|create-open-id-connect-provider
  aws rds describe-db-instances|create-db-instance|stop-db-instance|start-db-instance|create-db-snapshot
  aws route53 list-hosted-zones|list-resource-record-sets|change-resource-record-sets
  aws cloudwatch describe-alarms|put-metric-alarm|set-alarm-state|list-metrics|get-metric-statistics
  aws logs describe-log-groups|create-log-group|tail GRUPO|put-retention-policy
  aws acm|kms|secretsmanager|ecr|lambda|sqs|sns|stepfunctions|cloudformation|ssm|organizations|ce|budgets|cloudtrail|apigatewayv2|elbv2 ...
  Cualquier servicio: aws <servicio> <list-…|describe-…> lista sus recursos.
  eksctl get clusters [--all-regions] | get nodegroup --cluster C | scale nodegroup | create cluster | upgrade cluster
  eksctl utils associate-iam-oidc-provider --cluster C --approve | create iamserviceaccount ... --approve
  kubectl get nodes|pods|ns|sa|svc (tras aws eks update-kubeconfig)
  Ficheros: echo '...' > fichero.json  ·  cat  ·  ls  ·  rm   (para file://fichero.json)` : `Simulated AWS CLI (CloudShell). Usage: aws <service> <command> [options] [--region R] [--output json|table|text|yaml] [--query JMESPATH]
  aws sts get-caller-identity              aws configure list | get region | set region eu-west-1
  aws ec2 describe-instances|run-instances|start-instances|stop-instances|terminate-instances
  aws ec2 describe-vpcs|create-vpc|describe-subnets|create-subnet|describe-security-groups|create-security-group
  aws eks list-clusters|describe-cluster|update-kubeconfig|update-cluster-version|describe-cluster-versions
  aws eks list-nodegroups|describe-nodegroup|create-nodegroup|update-nodegroup-config|update-nodegroup-version
  aws eks list-addons|create-addon|describe-addon-versions|list-access-entries|create-access-entry|associate-access-policy
  aws eks list-pod-identity-associations|create-pod-identity-association
  aws s3 ls|mb|rb|cp|rm|presign      aws s3api list-buckets|put-bucket-versioning
  aws iam list-roles|get-role|create-role|attach-role-policy|list-users|create-user|list-policies|create-policy
  aws iam list-open-id-connect-providers|create-open-id-connect-provider
  aws rds describe-db-instances|create-db-instance|stop-db-instance|start-db-instance|create-db-snapshot
  aws route53 list-hosted-zones|list-resource-record-sets|change-resource-record-sets
  aws cloudwatch describe-alarms|put-metric-alarm|set-alarm-state|list-metrics|get-metric-statistics
  aws logs describe-log-groups|create-log-group|tail GROUP|put-retention-policy
  aws acm|kms|secretsmanager|ecr|lambda|sqs|sns|stepfunctions|cloudformation|ssm|organizations|ce|budgets|cloudtrail|apigatewayv2|elbv2 ...
  Any service: aws <service> <list-…|describe-…> lists its resources.
  eksctl get clusters [--all-regions] | get nodegroup --cluster C | scale nodegroup | create cluster | upgrade cluster
  eksctl utils associate-iam-oidc-provider --cluster C --approve | create iamserviceaccount ... --approve
  kubectl get nodes|pods|ns|sa|svc (after aws eks update-kubeconfig)
  Files: echo '...' > file.json  ·  cat  ·  ls  ·  rm   (for file://file.json)`);
    return true;
  }
  svcHelp(svc) {
    const types = Object.values(TYPES).filter((t) => (t.cliSvc || SERVICES.find((s) => s.id === t.service).cli) === svc);
    if (!types.length && !['configure', 'sts', 's3', 'ce', 'logs'].includes(svc)) throw new CliError(`\naws: error: argument command: Invalid choice, valid choices are:\n\n${[...new Set(SERVICES.map((s) => s.cli))].sort().join(' | ')}`, 252);
    this.print(`${svc}\n\n${this.es ? 'Comandos de listado soportados' : 'Supported list commands'}:\n${types.map((t) => `  o ${t.cliList}`).join('\n') || '  (see "aws help")'}`);
    return true;
  }
  configure(p, flags) {
    const [verb, key, val] = p;
    if (verb === 'list') {
      const src = this.cfg.region ? 'config-file    ~/.aws/config' : "env    ['AWS_REGION', 'AWS_DEFAULT_REGION']";
      this.print(['      Name                    Value             Type    Location', '      ----                    -----             ----    --------', '   profile                <not set>             None    None', 'access_key     ****************SIMU      container-role', 'secret_key     ****************LATE      container-role', `    region                ${this.region().padEnd(16)}  ${src}`].join('\n'));
      return true;
    }
    if (verb === 'get') { const v = key === 'region' ? this.region() : key === 'output' ? this.cfg.output : ''; if (v) this.print(v); return true; }
    if (verb === 'set') {
      if (key === 'region' || key === 'default.region') { if (!REGION_CODES.includes(val)) throw new CliError(`\nInvalid region: ${val}`, 252); this.cfg.region = val; return true; }
      if (key === 'output' || key === 'default.output') { this.cfg.output = val; return true; }
      return true;
    }
    this.print(this.es ? 'En CloudShell las credenciales vienen de la sesión de la consola. Usa "aws configure set region R" o "aws configure list".' : 'In CloudShell, credentials come from the console session. Use "aws configure set region R" or "aws configure list".');
    return true;
  }
  sts(cmd, flags) {
    const id = this.ctx.identity();
    if (cmd === 'get-caller-identity') return this.out({ UserId: id.UserId, Account: this.account, Arn: id.Arn.replace(/::\d{12}:/, `::${this.account}:`) }, flags, 'GetCallerIdentity');
    if (cmd === 'assume-role' || cmd === 'assume-role-with-web-identity') {
      this.need(flags, 'role-arn', 'role-session-name');
      const exp = new Date(Date.now() + 3600e3).toISOString();
      return this.out({ Credentials: { AccessKeyId: `ASIA${Math.random().toString(36).slice(2, 18).toUpperCase()}`, SecretAccessKey: Math.random().toString(36).repeat(3).slice(0, 40), SessionToken: `IQoJb3JpZ2luX2VjE${Math.random().toString(36).slice(2)}...SIMULATED`, Expiration: isoNoMs(exp) }, AssumedRoleUser: { AssumedRoleId: `AROA${Math.random().toString(36).slice(2, 19).toUpperCase()}:${flags['role-session-name']}`, Arn: String(flags['role-arn']).replace(':iam::', ':sts::').replace(':role/', ':assumed-role/') + `/${flags['role-session-name']}` } }, flags, 'AssumeRole');
    }
    if (cmd === 'get-session-token') return this.out({ Credentials: { AccessKeyId: 'ASIASIMULATEDTOKEN01', SecretAccessKey: '****', SessionToken: '****', Expiration: isoNoMs(new Date(Date.now() + 43200e3).toISOString()) } }, flags, 'GetSessionToken');
    return undefined;
  }

  // ------------------------------------------------------------ Representaciones (estilo API de AWS)
  ec2Instance(r) {
    const codes = { pending: 0, running: 16, 'shutting-down': 32, terminated: 48, stopping: 64, stopped: 80, rebooting: 16 };
    return { AmiLaunchIndex: 0, ImageId: `ami-0${(hash(r.data.ami) >>> 0).toString(16).padStart(16, '0').slice(0, 16)}`, InstanceId: r.rid, InstanceType: r.data.instance_type, KeyName: r.data.key_pair || undefined, LaunchTime: isoNoMs(r.created_at), Monitoring: { State: 'disabled' }, Placement: { AvailabilityZone: r.data.availability_zone, Tenancy: 'default' }, PrivateDnsName: `ip-${String(r.data.private_ip || '').replace(/\./g, '-')}.${r.region}.compute.internal`, PrivateIpAddress: r.data.private_ip, PublicIpAddress: r.status === 'running' ? r.data.public_ip_address || undefined : undefined, State: { Code: codes[r.status] ?? 0, Name: r.status }, SubnetId: r.data.subnet, VpcId: r.data.vpc, Architecture: 'x86_64', RootDeviceName: '/dev/xvda', SecurityGroups: (r.data.security_groups || []).map((g) => ({ GroupId: g })), MetadataOptions: { HttpTokens: String(r.data.imdsv2).startsWith('V2') ? 'required' : 'optional' }, Tags: tagsList({ Name: r.name, ...(r.data.tags || {}) }) };
  }
  ekscluster(c, subnetsMap = {}) {
    const d = c.data;
    return { cluster: { name: c.name, arn: c.arn, createdAt: isoNoMs(c.created_at), version: d.version, endpoint: d.endpoint, roleArn: `arn:aws:iam::${this.account}:role/${d.role}`, resourcesVpcConfig: { subnetIds: d.subnets || [], securityGroupIds: d.security_groups || [], clusterSecurityGroupId: `sg-0${(hash(c.name + c.region) >>> 0).toString(16).padStart(16, '0')}`, vpcId: d.vpc, endpointPublicAccess: d.endpoint_access !== 'Private', endpointPrivateAccess: d.endpoint_access !== 'Public', publicAccessCidrs: ['0.0.0.0/0'] }, kubernetesNetworkConfig: { serviceIpv4Cidr: d.service_cidr, ipFamily: String(d.ip_family || 'IPv4').toLowerCase() }, logging: { clusterLogging: [{ types: d.logging || [], enabled: !!(d.logging || []).length }] }, identity: { oidc: { issuer: d.oidc_issuer } }, status: c.status, certificateAuthority: { data: 'LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCk1JSURCVENDQWUyZ0F3SUJBZ0lJU0lNVUxBVEVECi0tLS0tRU5EIENFUlRJRklDQVRFLS0tLS0K' }, platformVersion: d.platform_version, tags: d.tags || {}, encryptionConfig: d.secrets_key ? [{ resources: ['secrets'], provider: { keyArn: `arn:aws:kms:${c.region}:${this.account}:alias/${String(d.secrets_key).replace(/^alias\//, '')}` } }] : undefined, accessConfig: { authenticationMode: ({ 'EKS API': 'API', 'EKS API and ConfigMap': 'API_AND_CONFIG_MAP', ConfigMap: 'CONFIG_MAP' })[d.auth_mode] || 'API' }, upgradePolicy: { supportType: d.upgrade_policy || 'STANDARD' }, computeConfig: d.auto_mode ? { enabled: true, nodePools: ['general-purpose', 'system'] } : undefined } };
  }
  eksNodegroup(n) {
    const d = n.data;
    return { nodegroup: { nodegroupName: n.name, nodegroupArn: n.arn, clusterName: d.cluster, version: d.version, releaseVersion: `${d.version}.0-20261201`, createdAt: isoNoMs(n.created_at), modifiedAt: isoNoMs(n.updated_at), status: n.status, capacityType: d.capacity_type, scalingConfig: { minSize: d.min_size, maxSize: d.max_size, desiredSize: d.desired }, instanceTypes: [d.instance_type], subnets: d.subnets || [], amiType: d.ami_type, nodeRole: `arn:aws:iam::${this.account}:role/${d.node_role}`, labels: d.labels || {}, taints: (d.taints || []).map((t) => { const m = /^([^=]+)=?([^:]*):(\w+)$/.exec(t) || []; return { key: m[1] || t, value: m[2] || '', effect: ({ NoSchedule: 'NO_SCHEDULE', NoExecute: 'NO_EXECUTE', PreferNoSchedule: 'PREFER_NO_SCHEDULE' })[m[3]] || 'NO_SCHEDULE' }; }), diskSize: d.disk_size, health: { issues: [] }, updateConfig: { maxUnavailable: d.max_unavailable || 1 }, resources: { autoScalingGroups: [{ name: `eks-${n.name}-${(hash(n.arn) >>> 0).toString(16)}` }] } } };
  }

  // ------------------------------------------------------------ EC2 / VPC
  async ec2(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      switch (cmd) {
        case 'describe-regions': return this.out({ Regions: REGIONS.map((r) => ({ Endpoint: `ec2.${r.code}.amazonaws.com`, RegionName: r.code, OptInStatus: /^(eu-south|eu-central-2|me-|ap-south-2)/.test(r.code) ? 'opted-in' : 'opt-in-not-required' })) }, flags, op);
        case 'describe-availability-zones': return this.out({ AvailabilityZones: azsOf(region).map((z, k) => ({ State: 'available', OptInStatus: 'opt-in-not-required', RegionName: region, ZoneName: z, ZoneId: `${region.replace(/-(\w)\w*-/, '$1').slice(0, 4)}-az${k + 1}`, ZoneType: 'availability-zone' })) }, flags, op);
        case 'describe-instances': {
          let rows = await this.list('ec2.instances', region);
          const ids = arr(flags['instance-ids']);
          if (ids.length) { const miss = ids.find((id) => !rows.some((r) => r.rid === id)); if (miss) throw new Error(`InvalidInstanceID.NotFound: The instance ID '${miss}' does not exist`); rows = rows.filter((r) => ids.includes(r.rid)); }
          const f = parseFilters(flags.filters);
          for (const [k, vals] of Object.entries(f)) {
            rows = rows.filter((r) => {
              const v = k === 'instance-state-name' ? r.status : k === 'instance-type' ? r.data.instance_type : k === 'vpc-id' ? r.data.vpc : k === 'subnet-id' ? r.data.subnet : k === 'availability-zone' ? r.data.availability_zone : k === 'tag:Name' ? r.name : k.startsWith('tag:') ? (r.data.tags || {})[k.slice(4)] : undefined;
              return vals.some((x) => (x.includes('*') ? new RegExp('^' + x.replace(/\*/g, '.*') + '$').test(v || '') : x === v));
            });
          }
          return this.out({ Reservations: rows.map((r) => ({ ReservationId: `r-0${(hash(r.rid) >>> 0).toString(16).padStart(16, '0')}`, OwnerId: this.account, Groups: [], Instances: [this.ec2Instance(r)] })) }, flags, op);
        }
        case 'run-instances': {
          const tagSpec = String(flags['tag-specifications'] || '');
          const nm = (/Key=Name,Value=([^}\],]+)/.exec(tagSpec) || [])[1] || '';
          const count = Number(flags.count || 1);
          let vpc; const subnet = flags['subnet-id'];
          if (subnet && subnet !== true) { const s = await this.find('vpc.subnets', region, subnet); if (!s) throw new Error(`InvalidSubnetID.NotFound: The subnet ID '${subnet}' does not exist`); vpc = s.data.vpc; }
          else { const dv = (await this.list('vpc.vpcs', region)).find((v) => v.data.is_default); if (!dv) throw new Error('VPCIdNotSpecified: No default VPC for this user'); vpc = dv.rid; }
          const img = String(flags['image-id'] || '');
          const ami = (await import('./registry.js')).AMIS.find((a) => img && a.toLowerCase().includes(img.replace(/^resolve:ssm:\/aws\/service\//, '').split('/')[0].toLowerCase().slice(0, 6))) || 'al2023-ami-2023.6 (Amazon Linux 2023)';
          const created = [];
          for (let k = 0; k < count; k++) {
            created.push(await this.create('ec2.instances', nm || '', { ami, instance_type: flags['instance-type'] || 't3.micro', key_pair: flags['key-name'] || '', vpc, subnet: subnet && subnet !== true ? subnet : '', security_groups: arr(flags['security-group-ids']).length ? arr(flags['security-group-ids']) : ['default'], tags: {} }, region));
          }
          return this.out({ Groups: [], Instances: created.map((r) => this.ec2Instance(r)), OwnerId: this.account, ReservationId: `r-0${(hash(created[0].rid) >>> 0).toString(16).padStart(16, '0')}` }, flags, op);
        }
        case 'start-instances': case 'stop-instances': case 'reboot-instances': case 'terminate-instances': {
          const ids = arr(flags['instance-ids']); this.need(flags, 'instance-ids');
          const action = { 'start-instances': 'start', 'stop-instances': 'stop', 'reboot-instances': 'reboot', 'terminate-instances': 'terminate' }[cmd];
          const outRows = [];
          for (const id of ids) {
            const r = await this.find('ec2.instances', region, id);
            if (!r) throw new Error(`InvalidInstanceID.NotFound: The instance ID '${id}' does not exist`);
            const prev = r.status;
            const res = await this.act(r, action);
            outRows.push({ CurrentState: { Code: 0, Name: res.resource.status }, InstanceId: id, PreviousState: { Code: 16, Name: prev } });
          }
          if (cmd === 'reboot-instances') return true;
          return this.out({ [{ 'start-instances': 'StartingInstances', 'stop-instances': 'StoppingInstances', 'terminate-instances': 'TerminatingInstances' }[cmd]]: outRows }, flags, op);
        }
        case 'describe-vpcs': {
          let rows = await this.list('vpc.vpcs', region);
          const ids = arr(flags['vpc-ids']); if (ids.length) rows = rows.filter((r) => ids.includes(r.rid));
          const f = parseFilters(flags.filters); if (f['is-default']) rows = rows.filter((r) => String(!!r.data.is_default) === f['is-default'][0]); if (f['tag:Name']) rows = rows.filter((r) => f['tag:Name'].includes(r.name));
          return this.out({ Vpcs: rows.map((r) => ({ CidrBlock: r.data.cidr, DhcpOptionsId: 'dopt-0a1b2c3d4e5f60718', State: r.status, VpcId: r.rid, OwnerId: this.account, InstanceTenancy: r.data.tenancy || 'default', IsDefault: !!r.data.is_default, Tags: r.name !== 'default' || !r.data.is_default ? tagsList({ Name: r.name, ...(r.data.tags || {}) }) : undefined })) }, flags, op);
        }
        case 'create-vpc': {
          this.need(flags, 'cidr-block');
          const nm = (/Key=Name,Value=([^}\],]+)/.exec(String(flags['tag-specifications'] || '')) || [])[1] || '';
          const r = await this.create('vpc.vpcs', nm, { cidr: flags['cidr-block'] }, region);
          return this.out({ Vpc: { CidrBlock: r.data.cidr, State: 'pending', VpcId: r.rid, OwnerId: this.account, InstanceTenancy: 'default', IsDefault: false } }, flags, op);
        }
        case 'delete-vpc': case 'delete-subnet': case 'delete-security-group': case 'delete-internet-gateway': case 'delete-nat-gateway': case 'delete-route-table': case 'delete-key-pair': case 'delete-volume': case 'terminate': {
          const [type, key] = { 'delete-vpc': ['vpc.vpcs', 'vpc-id'], 'delete-subnet': ['vpc.subnets', 'subnet-id'], 'delete-security-group': ['vpc.securitygroups', 'group-id'], 'delete-internet-gateway': ['vpc.igws', 'internet-gateway-id'], 'delete-nat-gateway': ['vpc.natgws', 'nat-gateway-id'], 'delete-route-table': ['vpc.routetables', 'route-table-id'], 'delete-key-pair': ['ec2.keypairs', 'key-name'], 'delete-volume': ['ec2.volumes', 'volume-id'] }[cmd];
          const v = flags[key] ?? flags['group-name'] ?? flags['key-pair-id']; if (!v || v === true) this.need(flags, key);
          const r = await this.find(type, region, v);
          if (!r) throw new Error(`${type === 'vpc.vpcs' ? 'InvalidVpcID' : type === 'vpc.subnets' ? 'InvalidSubnetID' : type === 'vpc.securitygroups' ? 'InvalidGroup' : 'InvalidID'}.NotFound: The ID '${v}' does not exist`);
          await this.del(r);
          return cmd === 'delete-nat-gateway' ? this.out({ NatGatewayId: r.rid }, flags, op) : true;
        }
        case 'describe-subnets': {
          let rows = await this.list('vpc.subnets', region);
          const f = parseFilters(flags.filters); if (f['vpc-id']) rows = rows.filter((r) => f['vpc-id'].includes(r.data.vpc)); if (f['availability-zone']) rows = rows.filter((r) => f['availability-zone'].includes(r.data.availability_zone));
          const ids = arr(flags['subnet-ids']); if (ids.length) rows = rows.filter((r) => ids.includes(r.rid));
          return this.out({ Subnets: rows.map((r) => ({ AvailabilityZone: r.data.availability_zone, AvailableIpAddressCount: r.data.available_ips, CidrBlock: r.data.cidr, DefaultForAz: r.name.startsWith('default-'), MapPublicIpOnLaunch: !!r.data.map_public_ip, State: r.status, SubnetId: r.rid, VpcId: r.data.vpc, OwnerId: this.account, SubnetArn: r.arn, Tags: tagsList({ Name: r.name, ...(r.data.tags || {}) }) })) }, flags, op);
        }
        case 'create-subnet': {
          this.need(flags, 'vpc-id', 'cidr-block');
          const nm = (/Key=Name,Value=([^}\],]+)/.exec(String(flags['tag-specifications'] || '')) || [])[1] || '';
          const r = await this.create('vpc.subnets', nm, { vpc: flags['vpc-id'], cidr: flags['cidr-block'], availability_zone: flags['availability-zone'] && flags['availability-zone'] !== true ? flags['availability-zone'] : `${region}a` }, region);
          return this.out({ Subnet: { AvailabilityZone: r.data.availability_zone, AvailableIpAddressCount: r.data.available_ips, CidrBlock: r.data.cidr, State: 'pending', SubnetId: r.rid, VpcId: r.data.vpc, OwnerId: this.account, SubnetArn: r.arn } }, flags, op);
        }
        case 'describe-security-groups': {
          let rows = await this.list('vpc.securitygroups', region);
          const ids = arr(flags['group-ids']); if (ids.length) rows = rows.filter((r) => ids.includes(r.rid));
          const names = arr(flags['group-names']); if (names.length) rows = rows.filter((r) => names.includes(r.name));
          const f = parseFilters(flags.filters); if (f['vpc-id']) rows = rows.filter((r) => f['vpc-id'].includes(r.data.vpc)); if (f['group-name']) rows = rows.filter((r) => f['group-name'].includes(r.name));
          const perm = (rules) => (rules || []).map((x) => { const [p, port, src] = x.split(':'); return { IpProtocol: p === 'all' ? '-1' : p, ...(p === 'all' ? {} : { FromPort: Number(port), ToPort: Number(port) }), IpRanges: /^\d/.test(src || '') ? [{ CidrIp: src }] : [], UserIdGroupPairs: /^(sg-|self)/.test(src || '') ? [{ GroupId: src === 'self' ? undefined : src, UserId: this.account }] : [] }; });
          return this.out({ SecurityGroups: rows.map((r) => ({ Description: r.data.description, GroupName: r.name, IpPermissions: perm(r.data.inbound), OwnerId: this.account, GroupId: r.rid, IpPermissionsEgress: perm(r.data.outbound), VpcId: r.data.vpc, SecurityGroupArn: r.arn })) }, flags, op);
        }
        case 'create-security-group': {
          this.need(flags, 'group-name', 'description');
          let vpc = flags['vpc-id'];
          if (!vpc || vpc === true) vpc = (await this.list('vpc.vpcs', region)).find((v) => v.data.is_default)?.rid;
          const r = await this.create('vpc.securitygroups', flags['group-name'], { vpc, description: flags.description, inbound: [] }, region);
          return this.out({ GroupId: r.rid, SecurityGroupArn: r.arn }, flags, op);
        }
        case 'authorize-security-group-ingress': case 'revoke-security-group-ingress': {
          const r = await this.find('vpc.securitygroups', region, flags['group-id'] || flags['group-name']);
          if (!r) throw new Error(`InvalidGroup.NotFound: The security group '${flags['group-id'] || flags['group-name']}' does not exist`);
          let rules = [];
          if (flags['ip-permissions']) { const p = shorthand(flags['ip-permissions']); rules = [`${p.IpProtocol === '-1' ? 'all' : p.IpProtocol}:${p.FromPort ?? -1}:${(/CidrIp=([\d./]+)/.exec(String(flags['ip-permissions'])) || [])[1] || '0.0.0.0/0'}`]; }
          else rules = [`${flags.protocol === '-1' || flags.protocol === 'all' ? 'all' : flags.protocol || 'tcp'}:${flags.port ?? -1}:${flags['source-group'] && flags['source-group'] !== true ? flags['source-group'] : flags.cidr || '0.0.0.0/0'}`];
          const cur = r.data.inbound || [];
          if (cmd.startsWith('authorize')) {
            const dup = rules.find((x) => cur.includes(x)); if (dup) throw new Error(`InvalidPermission.Duplicate: the specified rule "peer: ${dup.split(':')[2]}, ${dup.split(':')[0].toUpperCase()}, from port: ${dup.split(':')[1]}, to port: ${dup.split(':')[1]}, ALLOW" already exists`);
            await this.update(r, { inbound: [...cur, ...rules] });
            return this.out({ Return: true, SecurityGroupRules: rules.map((x) => ({ SecurityGroupRuleId: `sgr-0${(hash(x + r.rid) >>> 0).toString(16).padStart(16, '0')}`, GroupId: r.rid, IsEgress: false, IpProtocol: x.split(':')[0] === 'all' ? '-1' : x.split(':')[0], FromPort: Number(x.split(':')[1]), ToPort: Number(x.split(':')[1]), CidrIpv4: x.split(':')[2] })) }, flags, op);
          }
          await this.update(r, { inbound: cur.filter((x) => !rules.includes(x)) });
          return this.out({ Return: true }, flags, op);
        }
        case 'describe-key-pairs': return this.out({ KeyPairs: (await this.list('ec2.keypairs', region)).map((r) => ({ KeyPairId: r.rid, KeyFingerprint: r.data.fingerprint, KeyName: r.name, KeyType: String(r.data.key_type).toLowerCase(), CreateTime: isoNoMs(r.created_at) })) }, flags, op);
        case 'create-key-pair': {
          this.need(flags, 'key-name');
          const r = await this.create('ec2.keypairs', flags['key-name'], { key_type: String(flags['key-type'] || 'ed25519').toUpperCase() === 'RSA' ? 'RSA' : 'ED25519' }, region);
          return this.out({ KeyFingerprint: r.data.fingerprint, KeyMaterial: '-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n...SIMULATED...\n-----END OPENSSH PRIVATE KEY-----', KeyName: r.name, KeyPairId: r.rid }, flags, op);
        }
        case 'describe-volumes': return this.out({ Volumes: (await this.list('ec2.volumes', region)).map((r) => ({ AvailabilityZone: r.data.availability_zone, CreateTime: isoNoMs(r.created_at), Encrypted: !!r.data.encrypted, Size: r.data.size, State: r.data.attached_to ? 'in-use' : r.status, VolumeId: r.rid, Iops: r.data.iops, VolumeType: r.data.volume_type, Attachments: r.data.attached_to ? [{ InstanceId: r.data.attached_to, State: 'attached', Device: '/dev/sdf' }] : [] })) }, flags, op);
        case 'describe-internet-gateways': return this.out({ InternetGateways: (await this.list('vpc.igws', region)).map((r) => ({ Attachments: r.data.vpc ? [{ State: 'available', VpcId: r.data.vpc }] : [], InternetGatewayId: r.rid, OwnerId: this.account, Tags: tagsList({ Name: r.name }) })) }, flags, op);
        case 'describe-nat-gateways': return this.out({ NatGateways: (await this.list('vpc.natgws', region)).map((r) => ({ CreateTime: isoNoMs(r.created_at), NatGatewayId: r.rid, State: r.status, SubnetId: r.data.subnet, ConnectivityType: String(r.data.connectivity).toLowerCase(), NatGatewayAddresses: [{ AllocationId: r.data.eip, PrivateIp: r.data.private_ip }], Tags: tagsList({ Name: r.name }) })) }, flags, op);
        case 'describe-route-tables': return this.out({ RouteTables: (await this.list('vpc.routetables', region)).map((r) => ({ RouteTableId: r.rid, VpcId: r.data.vpc, Associations: r.data.main ? [{ Main: true, RouteTableId: r.rid }] : [], Routes: (r.data.routes || []).map((x) => (x === 'local' ? { DestinationCidrBlock: 'local', GatewayId: 'local', State: 'active' } : { DestinationCidrBlock: x.split('→')[0].trim(), GatewayId: (x.split('→')[1] || '').trim(), State: 'active' })), Tags: tagsList({ Name: r.name }) })) }, flags, op);
        case 'describe-addresses': return this.out({ Addresses: (await this.list('vpc.eips', region)).map((r) => ({ PublicIp: r.data.public_ip, AllocationId: r.rid, Domain: 'vpc', InstanceId: r.data.instance || undefined, NetworkBorderGroup: region })) }, flags, op);
        case 'allocate-address': { const r = await this.create('vpc.eips', '', {}, region); return this.out({ PublicIp: r.data.public_ip, AllocationId: r.rid, PublicIpv4Pool: 'amazon', NetworkBorderGroup: region, Domain: 'vpc' }, flags, op); }
        case 'describe-vpc-endpoints': return this.out({ VpcEndpoints: (await this.list('vpc.endpoints', region)).map((r) => ({ VpcEndpointId: r.rid, VpcEndpointType: r.data.endpoint_type, VpcId: r.data.vpc, ServiceName: String(r.data.service).replace('{region}', region), State: r.status, SubnetIds: r.data.subnets || [] })) }, flags, op);
        case 'describe-network-acls': return this.out({ NetworkAcls: (await this.list('vpc.nacls', region)).map((r) => ({ NetworkAclId: r.rid, VpcId: r.data.vpc, IsDefault: !!r.data.is_default, Entries: [...(r.data.inbound || []).map((e) => ({ e, Egress: false })), ...(r.data.outbound || []).map((e) => ({ e, Egress: true }))].map(({ e, Egress }) => { const [n, p, , cidr, act] = e.split(':'); return { RuleNumber: n === '*' ? 32767 : Number(n), Protocol: p === 'all' ? '-1' : p, CidrBlock: cidr, RuleAction: act, Egress }; }) })) }, flags, op);
        case 'describe-transit-gateways': return this.out({ TransitGateways: (await this.list('vpc.tgws', region)).map((r) => ({ TransitGatewayId: r.rid, TransitGatewayArn: r.arn, State: r.status, OwnerId: this.account, Description: r.data.description, Options: { AmazonSideAsn: r.data.asn, DnsSupport: r.data.dns_support ? 'enable' : 'disable' } })) }, flags, op);
        case 'describe-vpn-connections': return this.out({ VpnConnections: (await this.list('vpc.vpns', region)).map((r) => ({ VpnConnectionId: r.rid, State: r.status, CustomerGatewayId: r.data.customer_gateway, TransitGatewayId: r.data.target_id, Type: 'ipsec.1', VgwTelemetry: String(r.data.tunnels || '').split(' · ').map((x) => ({ OutsideIpAddress: (x.match(/[\d.]{7,}/) || [''])[0], Status: 'UP' })) })) }, flags, op);
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ EKS
  async cluster(name, region, op) {
    if (!name || name === true) throw new CliError('\naws: error: the following arguments are required: --name', 252);
    const c = await this.find('eks.clusters', region, name);
    if (!c) throw new CliError(`\nAn error occurred (ResourceNotFoundException) when calling the ${op} operation: No cluster found for name: ${name}.`);
    return c;
  }
  async eks(cmd, flags, region) {
    const op = opName(cmd);
    const cn = flags['cluster-name'] || flags.name;
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-clusters': return this.out({ clusters: (await this.list('eks.clusters', region)).map((c) => c.name) }, flags, op);
        case 'describe-cluster': { const c = await this.cluster(flags.name, region, op); return this.out(this.ekscluster(c), flags, op); }
        case 'describe-cluster-versions': return this.out({ clusterVersions: EKS_VERSIONS.map((v, k) => ({ clusterVersion: v, clusterType: 'eks', defaultPlatformVersion: `eks.${12 - k}`, defaultVersion: v === '1.34', releaseDate: `${2026 - Math.floor(k / 3)}-${String(((10 - k * 4) % 12 + 12) % 12 + 1).padStart(2, '0')}-01T00:00:00+00:00`, versionStatus: EKS_EXTENDED.includes(v) ? 'EXTENDED_SUPPORT' : 'STANDARD_SUPPORT' })) }, flags, op);
        case 'update-kubeconfig': {
          const c = await this.cluster(flags.name, region, op);
          this.kube = { cluster: c.name, region, arn: c.arn };
          this.print(`${(await this.ctx.fs.get('.kube/config')) ? 'Updated context' : 'Added new context'} ${flags.alias && flags.alias !== true ? flags.alias : c.arn} to /home/cloudshell-user/.kube/config`);
          this.ctx.fs.set('.kube/config', `apiVersion: v1\nclusters:\n- cluster:\n    server: ${c.data.endpoint}\n  name: ${c.arn}\ncurrent-context: ${c.arn}\nkind: Config\nusers:\n- name: ${c.arn}\n  user:\n    exec:\n      apiVersion: client.authentication.k8s.io/v1beta1\n      command: aws\n      args: [--region, ${region}, eks, get-token, --cluster-name, ${c.name}, --output, json]\n`);
          return true;
        }
        case 'get-token': { const c = await this.cluster(cn, region, op); return this.out({ kind: 'ExecCredential', apiVersion: 'client.authentication.k8s.io/v1beta1', spec: {}, status: { expirationTimestamp: isoNoMs(new Date(Date.now() + 900e3).toISOString()).replace('+00:00', 'Z'), token: `k8s-aws-v1.${btoa(`https://sts.${region}.amazonaws.com/?Action=GetCallerIdentity&X-Amz-Cluster=${c.name}`).replace(/=+$/, '')}` } }, flags, op); }
        case 'create-cluster': {
          this.need(flags, 'name', 'role-arn', 'resources-vpc-config');
          const v = shorthand(flags['resources-vpc-config']);
          const subnets = [].concat(v.subnetIds || []).flatMap((x) => String(x).split(','));
          const s0 = subnets[0] && await this.find('vpc.subnets', region, subnets[0]);
          if (!s0) throw new Error(`InvalidParameterException: The subnet ID '${subnets[0] || ''}' does not exist`);
          const c = await this.create('eks.clusters', flags.name, { version: flags['kubernetes-version'] && flags['kubernetes-version'] !== true ? flags['kubernetes-version'] : '1.34', role: String(flags['role-arn']).split('/').pop(), vpc: s0.data.vpc, subnets, security_groups: [].concat(v.securityGroupIds || []).flatMap((x) => String(x).split(',')).filter(Boolean), endpoint_access: v.endpointPublicAccess === 'false' ? 'Private' : v.endpointPrivateAccess === 'true' ? 'Public and private' : 'Public', auth_mode: ({ API: 'EKS API', API_AND_CONFIG_MAP: 'EKS API and ConfigMap', CONFIG_MAP: 'ConfigMap' })[shorthand(flags['access-config']).authenticationMode] || 'EKS API', upgrade_policy: shorthand(flags['upgrade-policy']).supportType || 'STANDARD' }, region);
          return this.out(this.ekscluster(c), flags, op);
        }
        case 'delete-cluster': { const c = await this.cluster(flags.name, region, op); await this.del(c); const o = this.ekscluster(c); o.cluster.status = 'DELETING'; return this.out(o, flags, op); }
        case 'update-cluster-version': {
          this.need(flags, 'name', 'kubernetes-version');
          const c = await this.cluster(flags.name, region, op);
          const res = await this.act(c, 'upgrade', { version: String(flags['kubernetes-version']) });
          return this.out({ update: { ...res.result.update, createdAt: isoNoMs(), errors: [] } }, flags, op);
        }
        case 'describe-update': return this.out({ update: { id: flags['update-id'], status: 'Successful', type: 'VersionUpdate', createdAt: isoNoMs(), errors: [] } }, flags, op);
        case 'list-updates': return this.out({ updateIds: [] }, flags, op);
        case 'list-nodegroups': { const c = await this.cluster(cn, region, op); return this.out({ nodegroups: (await this.list('eks.nodegroups', region)).filter((n) => n.data.cluster === c.name).map((n) => n.name) }, flags, op); }
        case 'describe-nodegroup': {
          this.need(flags, 'cluster-name', 'nodegroup-name');
          const n = await this.find('eks.nodegroups', region, flags['nodegroup-name'], (x) => x.data.cluster === flags['cluster-name']);
          if (!n) throw new Error(`ResourceNotFoundException: No node group found for name: ${flags['nodegroup-name']}.`);
          return this.out(this.eksNodegroup(n), flags, op);
        }
        case 'create-nodegroup': {
          this.need(flags, 'cluster-name', 'nodegroup-name', 'node-role', 'subnets');
          const sc = shorthand(flags['scaling-config']);
          const c = await this.cluster(flags['cluster-name'], region, op);
          const n = await this.create('eks.nodegroups', flags['nodegroup-name'], { cluster: c.name, node_role: String(flags['node-role']).split('/').pop(), subnets: arr(flags.subnets), instance_type: arr(flags['instance-types'])[0] || 't3.medium', min_size: Number(sc.minSize ?? 1), desired: Number(sc.desiredSize ?? 2), max_size: Number(sc.maxSize ?? 2), version: flags['kubernetes-version'] && flags['kubernetes-version'] !== true ? flags['kubernetes-version'] : c.data.version, capacity_type: flags['capacity-type'] || 'ON_DEMAND', ami_type: flags['ami-type'] || 'AL2023_x86_64_STANDARD', disk_size: Number(flags['disk-size'] || 20) }, region);
          return this.out(this.eksNodegroup(n), flags, op);
        }
        case 'delete-nodegroup': {
          const n = await this.find('eks.nodegroups', region, flags['nodegroup-name'], (x) => x.data.cluster === flags['cluster-name']);
          if (!n) throw new Error(`ResourceNotFoundException: No node group found for name: ${flags['nodegroup-name']}.`);
          await this.del(n); const o = this.eksNodegroup(n); o.nodegroup.status = 'DELETING'; return this.out(o, flags, op);
        }
        case 'update-nodegroup-config': {
          const n = await this.find('eks.nodegroups', region, flags['nodegroup-name'], (x) => x.data.cluster === flags['cluster-name']);
          if (!n) throw new Error(`ResourceNotFoundException: No node group found for name: ${flags['nodegroup-name']}.`);
          const sc = shorthand(flags['scaling-config']);
          await this.act(n, 'scale', { min_size: Number(sc.minSize ?? n.data.min_size), desired: Number(sc.desiredSize ?? n.data.desired), max_size: Number(sc.maxSize ?? n.data.max_size) });
          return this.out({ update: { id: crypto.randomUUID(), status: 'InProgress', type: 'ConfigUpdate', params: Object.entries(sc).map(([k, v]) => ({ type: pascal(k), value: String(v) })), createdAt: isoNoMs(), errors: [] } }, flags, op);
        }
        case 'update-nodegroup-version': {
          const n = await this.find('eks.nodegroups', region, flags['nodegroup-name'], (x) => x.data.cluster === flags['cluster-name']);
          if (!n) throw new Error(`ResourceNotFoundException: No node group found for name: ${flags['nodegroup-name']}.`);
          await this.act(n, 'upgrade');
          return this.out({ update: { id: crypto.randomUUID(), status: 'InProgress', type: 'VersionUpdate', createdAt: isoNoMs(), errors: [] } }, flags, op);
        }
        case 'list-addons': { const c = await this.cluster(cn, region, op); return this.out({ addons: (await this.list('eks.addons', region)).filter((a) => a.data.cluster === c.name).map((a) => a.name) }, flags, op); }
        case 'describe-addon': {
          const a = await this.find('eks.addons', region, flags['addon-name'], (x) => x.data.cluster === flags['cluster-name']);
          if (!a) throw new Error(`ResourceNotFoundException: No addon: ${flags['addon-name']} found in cluster: ${flags['cluster-name']}`);
          return this.out({ addon: { addonName: a.name, clusterName: a.data.cluster, status: a.status, addonVersion: a.data.addon_version, health: { issues: [] }, addonArn: a.arn, createdAt: isoNoMs(a.created_at), serviceAccountRoleArn: a.data.service_account_role ? `arn:aws:iam::${this.account}:role/${a.data.service_account_role}` : undefined, configurationValues: a.data.configuration } }, flags, op);
        }
        case 'create-addon': case 'update-addon': {
          this.need(flags, 'cluster-name', 'addon-name');
          if (cmd === 'update-addon') { const a = await this.find('eks.addons', region, flags['addon-name'], (x) => x.data.cluster === flags['cluster-name']); if (!a) throw new Error(`ResourceNotFoundException: No addon: ${flags['addon-name']}`); const r = await this.act(a, 'update'); return this.out({ update: { id: crypto.randomUUID(), status: 'InProgress', type: 'AddonUpdate', params: [{ type: 'AddonVersion', value: r.resource.data.addon_version }] } }, flags, op); }
          const a = await this.create('eks.addons', flags['addon-name'], { cluster: flags['cluster-name'], addon_version: flags['addon-version'] && flags['addon-version'] !== true ? flags['addon-version'] : '', service_account_role: flags['service-account-role-arn'] ? String(flags['service-account-role-arn']).split('/').pop() : '', conflict: flags['resolve-conflicts'] || 'OVERWRITE' }, region);
          return this.out({ addon: { addonName: a.name, clusterName: a.data.cluster, status: a.status, addonVersion: a.data.addon_version, addonArn: a.arn, createdAt: isoNoMs(a.created_at) } }, flags, op);
        }
        case 'delete-addon': { const a = await this.find('eks.addons', region, flags['addon-name'], (x) => x.data.cluster === flags['cluster-name']); if (!a) throw new Error(`ResourceNotFoundException: No addon: ${flags['addon-name']}`); await this.del(a); return this.out({ addon: { addonName: a.name, clusterName: a.data.cluster, status: 'DELETING' } }, flags, op); }
        case 'describe-addon-versions': {
          const names = flags['addon-name'] && flags['addon-name'] !== true ? [flags['addon-name']] : Object.keys(EKS_ADDONS);
          const k8s = flags['kubernetes-version'] && flags['kubernetes-version'] !== true ? [flags['kubernetes-version']] : EKS_VERSIONS.slice(0, 4);
          return this.out({ addons: names.map((n) => ({ addonName: n, type: /csi|snapshot/.test(n) ? 'storage' : /cni|proxy|dns|load-balancer/.test(n) ? 'networking' : 'observability', addonVersions: k8s.map((v, k) => ({ addonVersion: addonVersion(n, v).replace(/eksbuild\.\d/, `eksbuild.${k + 1}`), architecture: ['amd64', 'arm64'], compatibilities: [{ clusterVersion: v, defaultVersion: true }], requiresConfiguration: false })), publisher: 'eks', owner: 'aws' })) }, flags, op);
        }
        case 'list-access-entries': { const c = await this.cluster(cn, region, op); return this.out({ accessEntries: (await this.list('eks.access', region)).filter((a) => a.data.cluster === c.name).map((a) => a.name) }, flags, op); }
        case 'describe-access-entry': { const a = await this.find('eks.access', region, flags['principal-arn'], (x) => x.data.cluster === flags['cluster-name']); if (!a) throw new Error(`ResourceNotFoundException: The specified access entry resource is not found.`); return this.out({ accessEntry: { clusterName: a.data.cluster, principalArn: a.name, kubernetesGroups: a.data.k8s_groups || [], accessEntryArn: a.arn, createdAt: isoNoMs(a.created_at), username: a.data.username || a.name, type: a.data.entry_type } }, flags, op); }
        case 'create-access-entry': {
          this.need(flags, 'cluster-name', 'principal-arn');
          const a = await this.create('eks.access', flags['principal-arn'], { cluster: flags['cluster-name'], entry_type: flags.type || 'STANDARD', username: flags.username || '', k8s_groups: arr(flags['kubernetes-groups']) }, region);
          return this.out({ accessEntry: { clusterName: a.data.cluster, principalArn: a.name, kubernetesGroups: a.data.k8s_groups, accessEntryArn: a.arn, createdAt: isoNoMs(a.created_at), type: a.data.entry_type } }, flags, op);
        }
        case 'associate-access-policy': case 'disassociate-access-policy': {
          this.need(flags, 'cluster-name', 'principal-arn', 'policy-arn');
          const a = await this.find('eks.access', region, flags['principal-arn'], (x) => x.data.cluster === flags['cluster-name']);
          if (!a) throw new Error('ResourceNotFoundException: The specified access entry resource is not found.');
          const pol = String(flags['policy-arn']).split('/').pop();
          const sc = shorthand(flags['access-scope']);
          const pols = cmd.startsWith('associate') ? [...new Set([...(a.data.policies || []), pol])] : (a.data.policies || []).filter((x) => x !== pol);
          await this.update(a, { policies: pols, access_scope: sc.type || a.data.access_scope || 'cluster', namespaces: [].concat(sc.namespaces || a.data.namespaces || []).flatMap((x) => String(x).split(',')) });
          return cmd.startsWith('associate') ? this.out({ clusterName: a.data.cluster, principalArn: a.name, associatedAccessPolicy: { policyArn: flags['policy-arn'], accessScope: { type: sc.type || 'cluster', namespaces: [].concat(sc.namespaces || []) }, associatedAt: isoNoMs() } }, flags, op) : true;
        }
        case 'list-associated-access-policies': { const a = await this.find('eks.access', region, flags['principal-arn'], (x) => x.data.cluster === flags['cluster-name']); return this.out({ clusterName: flags['cluster-name'], principalArn: flags['principal-arn'], associatedAccessPolicies: (a?.data.policies || []).map((p) => ({ policyArn: `arn:aws:eks::aws:cluster-access-policy/${p}`, accessScope: { type: a.data.access_scope, namespaces: a.data.namespaces || [] } })) }, flags, op); }
        case 'list-access-policies': return this.out({ accessPolicies: ['AmazonEKSClusterAdminPolicy', 'AmazonEKSAdminPolicy', 'AmazonEKSEditPolicy', 'AmazonEKSViewPolicy', 'AmazonEKSAdminViewPolicy'].map((p) => ({ name: p, arn: `arn:aws:eks::aws:cluster-access-policy/${p}` })) }, flags, op);
        case 'delete-access-entry': { const a = await this.find('eks.access', region, flags['principal-arn'], (x) => x.data.cluster === flags['cluster-name']); if (!a) throw new Error('ResourceNotFoundException: The specified access entry resource is not found.'); await this.del(a); return true; }
        case 'list-pod-identity-associations': { const c = await this.cluster(cn, region, op); return this.out({ associations: (await this.list('eks.podidentity', region)).filter((a) => a.data.cluster === c.name).map((a) => ({ clusterName: c.name, namespace: a.data.namespace, serviceAccount: a.name, associationArn: a.arn, associationId: a.rid })) }, flags, op); }
        case 'create-pod-identity-association': {
          this.need(flags, 'cluster-name', 'namespace', 'service-account', 'role-arn');
          const a = await this.create('eks.podidentity', flags['service-account'], { cluster: flags['cluster-name'], namespace: flags.namespace, role: String(flags['role-arn']).split('/').pop() }, region);
          return this.out({ association: { clusterName: a.data.cluster, namespace: a.data.namespace, serviceAccount: a.name, roleArn: flags['role-arn'], associationArn: a.arn, associationId: a.rid, createdAt: isoNoMs(a.created_at) } }, flags, op);
        }
        case 'list-fargate-profiles': { const c = await this.cluster(cn, region, op); return this.out({ fargateProfileNames: (await this.list('eks.fargate', region)).filter((a) => a.data.cluster === c.name).map((a) => a.name) }, flags, op); }
        case 'list-insights': {
          const c = await this.cluster(cn, region, op);
          const ngs = (await this.list('eks.nodegroups', region)).filter((n) => n.data.cluster === c.name);
          const next = nextEksVersion(c.data.version);
          return this.out({ insights: [{ id: crypto.randomUUID(), name: `Kubelet version skew`, category: 'UPGRADE_READINESS', kubernetesVersion: next || c.data.version, insightStatus: { status: ngs.some((n) => n.data.version !== c.data.version) ? 'WARNING' : 'PASSING', reason: ngs.filter((n) => n.data.version !== c.data.version).map((n) => `${n.name}: ${n.data.version}`).join(', ') || 'All nodes match the control plane version' } }, { id: crypto.randomUUID(), name: 'Deprecated APIs removed in Kubernetes v' + (next || c.data.version), category: 'UPGRADE_READINESS', kubernetesVersion: next || c.data.version, insightStatus: { status: 'PASSING', reason: 'No deprecated API usage detected' } }] }, flags, op);
        }
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ eksctl
  async eksctl(args) {
    const { pos, flags } = parseArgs(args);
    const [verb, noun, extra] = pos;
    const region = this.region(flags);
    const info = (t) => this.print(`${new Date().toISOString().slice(0, 19).replace('T', ' ')} [ℹ]  ${t}`);
    const okm = (t) => this.print(`${new Date().toISOString().slice(0, 19).replace('T', ' ')} [✔]  ${t}`, 'ok');
    const fail = (t) => { throw new CliError(`Error: ${t}`, 1); };
    const cluster = async (n) => { const c = await this.find('eks.clusters', region, n); if (!c) fail(`unable to describe cluster control plane: operation error EKS: DescribeCluster, https response error StatusCode: 404, ResourceNotFoundException: No cluster found for name: ${n}.`); return c; };
    const waitActive = async (type, n, pred = () => true) => { for (let k = 0; k < 40; k++) { const r = await this.find(type, region, n, pred); if (!r || !r.transitioning) return r; await sleep(500); } return null; };
    if (verb === 'version' || flags.version) { this.print('0.210.0'); return true; }
    if (!verb || verb === 'help' || flags.help) { this.print('The official CLI for Amazon EKS (simulated)\n\nUsage: eksctl [command] [flags]\n\nCommands:\n  eksctl create cluster|nodegroup|addon|iamserviceaccount\n  eksctl get clusters|nodegroup|addons|iamserviceaccount\n  eksctl scale nodegroup\n  eksctl upgrade cluster|nodegroup\n  eksctl delete cluster|nodegroup\n  eksctl utils associate-iam-oidc-provider'); return true; }
    if (verb === 'get' && /^clusters?$/.test(noun)) {
      const regs = flags['all-regions'] ? REGION_CODES : [region];
      const rows = [];
      for (const rg of regs) for (const c of await this.list('eks.clusters', rg)) if (c.region === rg) rows.push(c);
      if (flags.name) { const c = rows.find((x) => x.name === flags.name); if (!c) fail(`unable to describe cluster control plane: ResourceNotFoundException: No cluster found for name: ${flags.name}.`); }
      const list = rows.filter((c) => !flags.name || c.name === flags.name);
      if (flags.o === 'json' || flags.output === 'json') { this.print(JSON.stringify(list.map((c) => ({ Name: c.name, Region: c.region, Owned: 'False' })), null, 4)); return true; }
      if (!list.length) { this.print(`No clusters found`); return true; }
      this.print(['NAME\t\tREGION\t\tEKSCTL CREATED', ...list.map((c) => `${c.name}\t${c.region}\t${c.data.tags?.['alpha.eksctl.io/cluster-name'] ? 'True' : 'False'}`)].join('\n'));
      return true;
    }
    const cname = flags.cluster || flags.name;
    if (verb === 'get' && /^(nodegroups?|ng)$/.test(noun)) {
      const c = await cluster(flags.cluster || cname);
      const ngs = (await this.list('eks.nodegroups', region)).filter((n) => n.data.cluster === c.name && (!flags.name || flags.cluster === undefined || n.name === flags.name));
      this.print(['CLUSTER\tNODEGROUP\tSTATUS\tCREATED\t\t\tMIN SIZE\tMAX SIZE\tDESIRED CAPACITY\tINSTANCE TYPE\tIMAGE ID\t\t\tASG NAME\t\t\t\tTYPE', ...ngs.map((n) => `${c.name}\t${n.name}\t${n.status}\t${isoNoMs(n.created_at).replace('+00:00', 'Z')}\t${n.data.min_size}\t\t${n.data.max_size}\t\t${n.data.desired}\t\t\t${n.data.instance_type}\t${n.data.ami_type}\teks-${n.name}-${(hash(n.arn) >>> 0).toString(16)}\tmanaged`)].join('\n'));
      return true;
    }
    if (verb === 'get' && /^addons?$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const ads = (await this.list('eks.addons', region)).filter((a) => a.data.cluster === c.name);
      this.print(['NAME\t\t\t\tVERSION\t\t\tSTATUS\tISSUES\tIAMROLE\tUPDATE AVAILABLE', ...ads.map((a) => `${a.name.padEnd(24)}\t${a.data.addon_version}\t${a.status}\t0\t${a.data.service_account_role ? `arn:aws:iam::${this.account}:role/${a.data.service_account_role}` : ''}\t${a.data.addon_version !== addonVersion(a.name, c.data.version) ? addonVersion(a.name, c.data.version) : ''}`)].join('\n'));
      return true;
    }
    if (verb === 'get' && /^iamserviceaccounts?$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const issuer = String(c.data.oidc_issuer).replace('https://', '');
      const roles = (await this.list('iam.roles', 'global')).filter((r) => r.data.oidc_provider === issuer && /^system:serviceaccount:/.test(r.data.oidc_sub || ''));
      this.print(['NAMESPACE\tNAME\t\t\t\tROLE ARN', ...roles.map((r) => { const [, , ns, sa] = r.data.oidc_sub.split(':'); return `${ns}\t${sa.padEnd(24)}\t${r.arn}`; })].join('\n'));
      return true;
    }
    if (verb === 'scale' && /^(nodegroup|ng)$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const n = await this.find('eks.nodegroups', region, flags.name || extra, (x) => x.data.cluster === c.name);
      if (!n) fail(`nodegroup ${flags.name || extra} not found`);
      const desired = Number(flags.nodes ?? flags.N ?? n.data.desired);
      const min = Number(flags['nodes-min'] ?? Math.min(n.data.min_size, desired)); const max = Number(flags['nodes-max'] ?? Math.max(n.data.max_size, desired));
      info(`scaling nodegroup "${n.name}" in cluster ${c.name}`);
      try { await this.act(n, 'scale', { min_size: min, desired, max_size: max }); } catch (e) { fail(e.message); }
      info(`initiated scaling of nodegroup\n${new Date().toISOString().slice(0, 19).replace('T', ' ')} [ℹ]  to see the status of the scaling run \`eksctl get nodegroup --cluster ${c.name} --region ${region} --name ${n.name}\``);
      return true;
    }
    if (verb === 'utils' && noun === 'associate-iam-oidc-provider') {
      const c = await cluster(flags.cluster);
      const url = String(c.data.oidc_issuer).replace('https://', '');
      const exists = await this.find('iam.oidc', 'global', url);
      if (exists) { info(`IAM Open ID Connect provider is already associated with cluster "${c.name}" in "${region}"`); return true; }
      if (!flags.approve) { info(`(plan) would create IAM Open ID Connect provider for cluster "${c.name}" in "${region}"\n${new Date().toISOString().slice(0, 19).replace('T', ' ')} [!]  no changes were applied, run again with '--approve' to apply the changes`); return true; }
      try { await this.act(c, 'associate-oidc'); } catch (e) { fail(e.message); }
      okm(`created IAM Open ID Connect provider for cluster "${c.name}" in "${region}"`);
      return true;
    }
    if (verb === 'create' && /^iamserviceaccounts?$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const url = String(c.data.oidc_issuer).replace('https://', '');
      if (!(await this.find('iam.oidc', 'global', url))) fail(`unable to create iamserviceaccount(s) without IAM OIDC provider enabled`);
      const ns = flags.namespace || 'default';
      const name = flags.name; if (!name) fail('--name must be set');
      const roleName = flags['role-name'] || `eksctl-${c.name}-addon-iamserviceaccount-${ns}-${name}`.slice(0, 64);
      const pols = arr(flags['attach-policy-arn']);
      info(`1 iamserviceaccount (${ns}/${name}) was included (based on the include/exclude rules)`);
      if (!flags.approve) { this.print(`${new Date().toISOString().slice(0, 19).replace('T', ' ')} [!]  no changes were applied, run again with '--approve' to apply the changes`); return true; }
      try {
        await this.create('iam.roles', roleName, { trusted_entity: 'Web identity', oidc_provider: url, oidc_sub: `system:serviceaccount:${ns}:${name}`, policies: pols.filter((p) => p.includes(':aws:policy/')).map((p) => p.split('/').pop()), customer_policies: pols.filter((p) => !p.includes(':aws:policy/')).map((p) => p.split('/').pop()), description: `IRSA for ${ns}/${name} in ${c.name}`, tags: { 'alpha.eksctl.io/cluster-name': c.name, 'alpha.eksctl.io/iamserviceaccount-name': `${ns}/${name}` } }, 'global');
      } catch (e) { fail(e.message); }
      info(`building iamserviceaccount stack "eksctl-${c.name}-addon-iamserviceaccount-${ns}-${name}"`);
      info(`deploying stack "eksctl-${c.name}-addon-iamserviceaccount-${ns}-${name}"`);
      info(`created serviceaccount "${ns}/${name}"`);
      return true;
    }
    if (verb === 'create' && /^addons?$/.test(noun)) {
      const c = await cluster(flags.cluster);
      try { await this.create('eks.addons', flags.name, { cluster: c.name, addon_version: flags.version && flags.version !== 'latest' ? flags.version : '', service_account_role: flags['service-account-role-arn'] ? String(flags['service-account-role-arn']).split('/').pop() : '' }, region); } catch (e) { fail(e.message); }
      info(`creating addon "${flags.name}"`); return true;
    }
    if (verb === 'upgrade' && noun === 'cluster') {
      const c = await cluster(flags.name || flags.cluster);
      const target = flags.version && flags.version !== true ? String(flags.version) : nextEksVersion(c.data.version);
      if (!target) { info(`no cluster version update required`); return true; }
      info(`will upgrade cluster "${c.name}" control plane from current version "${c.data.version}" to "${target}"`);
      if (!flags.approve) { this.print(`${new Date().toISOString().slice(0, 19).replace('T', ' ')} [!]  no changes were applied, run again with '--approve' to apply the changes`); return true; }
      try { await this.act(c, 'upgrade', { version: target }); } catch (e) { fail(e.message); }
      await waitActive('eks.clusters', c.name);
      okm(`cluster "${c.name}" control plane has been upgraded to version "${target}"`);
      info(`you will need to follow the upgrade procedure for all of nodegroups and add-ons`);
      return true;
    }
    if (verb === 'upgrade' && /^(nodegroup|ng)$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const n = await this.find('eks.nodegroups', region, flags.name, (x) => x.data.cluster === c.name);
      if (!n) fail(`nodegroup ${flags.name} not found`);
      try { await this.act(n, 'upgrade'); } catch (e) { fail(e.message); }
      info(`upgrading nodegroup version\n${new Date().toISOString().slice(0, 19).replace('T', ' ')} [ℹ]  waiting for upgrade of nodegroup "${n.name}" to complete`);
      await waitActive('eks.nodegroups', n.name, (x) => x.data.cluster === c.name);
      okm(`nodegroup successfully upgraded`); return true;
    }
    if (verb === 'create' && /^(nodegroup|ng)$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const nodes = Number(flags.nodes || 2);
      try { await this.create('eks.nodegroups', flags.name || `ng-${Math.random().toString(16).slice(2, 10)}`, { cluster: c.name, node_role: 'eksNodeRole', instance_type: flags['node-type'] || 'm5.large', min_size: Number(flags['nodes-min'] || nodes), desired: nodes, max_size: Number(flags['nodes-max'] || nodes), version: c.data.version, capacity_type: flags.spot ? 'SPOT' : 'ON_DEMAND' }, region); } catch (e) { fail(e.message); }
      info(`nodegroup "${flags.name}" will use "" [AmazonLinux2023/${c.data.version}]`); okm(`created 1 managed nodegroup(s) in cluster "${c.name}"`); return true;
    }
    if (verb === 'create' && noun === 'cluster') {
      const name = flags.name || `attractive-sculpture-${Math.floor(Math.random() * 1e10)}`;
      const ver = flags.version && flags.version !== true ? String(flags.version) : '1.34';
      info(`eksctl version 0.210.0`);
      info(`using region ${region}`);
      const azs = azsOf(region);
      info(`setting availability zones to [${azs.join(' ')}]`);
      try {
        const vpc = await this.create('vpc.vpcs', `eksctl-${name}-cluster/VPC`, { cidr: '192.168.0.0/16', tags: { 'alpha.eksctl.io/cluster-name': name } }, region);
        await this.create('vpc.igws', `eksctl-${name}-cluster/InternetGateway`, { vpc: vpc.rid }, region);
        const subs = [];
        for (let k = 0; k < azs.length; k++) {
          subs.push(await this.create('vpc.subnets', `eksctl-${name}-cluster/SubnetPrivate${azs[k].slice(-2).toUpperCase()}`, { vpc: vpc.rid, availability_zone: azs[k], cidr: `192.168.${96 + k * 32}.0/19`, tags: { 'kubernetes.io/role/internal-elb': '1' } }, region));
          await this.create('vpc.subnets', `eksctl-${name}-cluster/SubnetPublic${azs[k].slice(-2).toUpperCase()}`, { vpc: vpc.rid, availability_zone: azs[k], cidr: `192.168.${k * 32}.0/19`, map_public_ip: true, tags: { 'kubernetes.io/role/elb': '1' } }, region);
        }
        info(`subnets for ${azs.join(' ')} - public:192.168.0.0/19 192.168.32.0/19 192.168.64.0/19 private:192.168.96.0/19 192.168.128.0/19 192.168.160.0/19`);
        info(`using Kubernetes version ${ver}`);
        info(`creating EKS cluster "${name}" in "${region}" region with managed nodes`);
        await this.create('eks.clusters', name, { version: ver, role: 'eksClusterRole', vpc: vpc.rid, subnets: subs.map((s) => s.rid), endpoint_access: 'Public and private', tags: { 'alpha.eksctl.io/cluster-name': name } }, region);
        info(`building cluster stack "eksctl-${name}-cluster"`);
        info(`waiting for CloudFormation stack "eksctl-${name}-cluster"`);
        await waitActive('eks.clusters', name);
        for (const ad of ['vpc-cni', 'kube-proxy', 'coredns', 'metrics-server']) await this.create('eks.addons', ad, { cluster: name }, region);
        info(`creating addon: vpc-cni · kube-proxy · coredns · metrics-server`);
        if (!flags['without-nodegroup']) {
          const ng = flags['nodegroup-name'] || 'ng-1';
          const nodes = Number(flags.nodes || 2);
          await this.create('eks.nodegroups', ng, { cluster: name, node_role: 'eksNodeRole', instance_type: flags['node-type'] || 'm5.large', min_size: Number(flags['nodes-min'] || nodes), desired: nodes, max_size: Number(flags['nodes-max'] || nodes), version: ver, subnets: subs.map((s) => s.rid) }, region);
          info(`building managed nodegroup stack "eksctl-${name}-nodegroup-${ng}"`);
          await waitActive('eks.nodegroups', ng, (x) => x.data.cluster === name);
          info(`nodegroup "${ng}" has ${nodes} node(s)`);
        }
      } catch (e) { fail(e.message); }
      const c = await this.find('eks.clusters', region, name);
      this.kube = { cluster: name, region, arn: c.arn };
      okm(`saved kubeconfig as "/home/cloudshell-user/.kube/config"`);
      okm(`EKS cluster "${name}" in "${region}" region is ready`);
      return true;
    }
    if (verb === 'delete' && noun === 'cluster') {
      const c = await cluster(flags.name || extra);
      info(`deleting EKS cluster "${c.name}"`);
      for (const n of (await this.list('eks.nodegroups', region)).filter((x) => x.data.cluster === c.name)) { info(`will delete stack "eksctl-${c.name}-nodegroup-${n.name}"`); }
      try { await this.del(c, true); } catch (e) { fail(e.message); }
      if (this.kube?.cluster === c.name) this.kube = null;
      okm(`all cluster resources were deleted`);
      return true;
    }
    if (verb === 'delete' && /^(nodegroup|ng)$/.test(noun)) {
      const c = await cluster(flags.cluster);
      const n = await this.find('eks.nodegroups', region, flags.name, (x) => x.data.cluster === c.name);
      if (!n) fail(`nodegroup ${flags.name} not found`);
      await this.del(n); okm(`deleted 1 nodegroup(s) from cluster "${c.name}"`); return true;
    }
    throw new CliError(`Error: unknown command "${pos.join(' ')}" for "eksctl"\nRun 'eksctl --help' for usage.`, 1);
  }

  // ------------------------------------------------------------ kubectl (contexto creado con update-kubeconfig)
  async kubectl(args) {
    const { pos, flags } = parseArgs(args);
    const [verb, kindRaw, name] = pos;
    if (verb === 'version' && flags.client) { this.print('Client Version: v1.34.2\nKustomize Version: v5.7.1'); return true; }
    if (verb === 'config') {
      if (kindRaw === 'current-context') { if (!this.kube) throw new CliError('error: current-context is not set', 1); this.print(this.kube.arn); return true; }
      if (kindRaw === 'get-contexts') { this.print(`CURRENT   NAME${' '.repeat(50)}CLUSTER\n${this.kube ? `*         ${this.kube.arn}   ${this.kube.arn}` : ''}`); return true; }
      if (kindRaw === 'use-context') { const c = (await this.list('eks.clusters', 'all')).find((x) => x.arn === name || x.name === name); if (!c) throw new CliError(`error: no context exists with the name: "${name}"`, 1); this.kube = { cluster: c.name, region: c.region, arn: c.arn }; this.print(`Switched to context "${c.arn}".`); return true; }
      if (kindRaw === 'view') { this.print(this.ctx.fs.get('.kube/config') || 'apiVersion: v1\nclusters: null\ncontexts: null\ncurrent-context: ""\nkind: Config\nusers: null'); return true; }
    }
    if (!this.kube) throw new CliError('E1217 10:00:00.000000    1234 memcache.go:265] couldn\'t get current server API group list: Get "http://localhost:8080/api?timeout=32s": dial tcp 127.0.0.1:8080: connect: connection refused\nThe connection to the server localhost:8080 was refused - did you specify the right host or port?\n' + (this.es ? 'Sugerencia: aws eks update-kubeconfig --name apigee-hybrid --region eu-west-1' : 'Hint: aws eks update-kubeconfig --name apigee-hybrid --region eu-west-1'), 1);
    const { cluster: cn, region } = this.kube;
    const c = await this.find('eks.clusters', region, cn);
    if (!c) { this.kube = null; throw new CliError(`Unable to connect to the server: dial tcp: lookup ${cn}: no such host`, 1); }
    const ngs = (await this.list('eks.nodegroups', region)).filter((n) => n.data.cluster === cn);
    const addons = (await this.list('eks.addons', region)).filter((a) => a.data.cluster === cn).map((a) => a.name);
    const nodes = ngs.flatMap((n) => Array.from({ length: n.status === 'CREATING' ? 0 : n.data.desired || 0 }, (_, k) => ({ name: `ip-10-${hash(n.name) % 250}-${(k * 37 + 11) % 250}-${(hash(n.name + k) % 240) + 10}.${region}.compute.internal`, ng: n.name, version: `v${n.data.version}.4-eks-${(hash(n.data.version) >>> 0).toString(16).slice(0, 7)}`, type: n.data.instance_type, zone: azsOf(region)[k % 3] })));
    const tbl = (rows, cols) => { if (!rows.length) return ''; const w = cols.map((cc) => Math.max(cc.length, ...rows.map((r) => String(r[cc] ?? '').length))); return [cols.map((cc, k) => cc.padEnd(w[k])).join('   '), ...rows.map((r) => cols.map((cc, k) => String(r[cc] ?? '').padEnd(w[k])).join('   '))].join('\n'); };
    const ns = flags.n || flags.namespace || 'default';
    const allNs = flags.A || flags['all-namespaces'];
    const age = (iso) => { const m = Math.max(1, Math.round((Date.now() - Date.parse(iso)) / 60000)); return m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m / 60)}h` : `${Math.floor(m / 1440)}d`; };
    const kind = String(kindRaw || '').toLowerCase();
    if (verb === 'cluster-info') { this.print(`Kubernetes control plane is running at ${c.data.endpoint}\nCoreDNS is running at ${c.data.endpoint}/api/v1/namespaces/kube-system/services/kube-dns:dns/proxy`); return true; }
    if (verb === 'version') { this.print(`Client Version: v1.34.2\nKustomize Version: v5.7.1\nServer Version: v${c.data.version}.6-eks-${(hash(c.data.version) >>> 0).toString(16).slice(0, 7)}`); return true; }
    if (verb !== 'get') throw new CliError(`error: ${this.es ? 'el simulador sólo soporta' : 'the simulator only supports'}: kubectl get nodes|pods|ns|sa|svc|deploy, cluster-info, version, config`, 1);
    if (['nodes', 'node', 'no'].includes(kind)) {
      const rows = nodes.map((n) => ({ NAME: n.name, STATUS: 'Ready', ROLES: '<none>', AGE: age(c.created_at), VERSION: n.version, 'INSTANCE-TYPE': n.type, NODEGROUP: n.ng, ZONE: n.zone }));
      this.print(rows.length ? tbl(rows, ['NAME', 'STATUS', 'ROLES', 'AGE', 'VERSION', ...(flags.L || flags.o === 'wide' ? ['INSTANCE-TYPE', 'NODEGROUP', 'ZONE'] : [])]) : 'No resources found');
      return true;
    }
    const sysPods = [];
    const per = (prefix, n) => nodes.forEach((nd, k) => sysPods.push({ ns: 'kube-system', name: `${prefix}-${(hash(nd.name + prefix) >>> 0).toString(36).slice(0, 5)}`, ready: n }));
    const dep = (prefix, count, nsx = 'kube-system', ready = '1/1') => { for (let k = 0; k < count; k++) sysPods.push({ ns: nsx, name: `${prefix}-${(hash(prefix + cn) >>> 0).toString(36).slice(0, 10)}-${(hash(prefix + k) >>> 0).toString(36).slice(0, 5)}`, ready }); };
    if (addons.includes('vpc-cni')) per('aws-node', '2/2');
    if (addons.includes('kube-proxy')) per('kube-proxy', '1/1');
    if (addons.includes('coredns') && nodes.length) dep('coredns', 2);
    if (addons.includes('aws-ebs-csi-driver') && nodes.length) { dep('ebs-csi-controller', 2, 'kube-system', '6/6'); per('ebs-csi-node', '3/3'); }
    if (addons.includes('eks-pod-identity-agent')) per('eks-pod-identity-agent', '1/1');
    if (addons.includes('metrics-server') && nodes.length) dep('metrics-server', 2);
    if (addons.includes('aws-load-balancer-controller') && nodes.length) dep('aws-load-balancer-controller', 2);
    if (addons.includes('amazon-cloudwatch-observability')) { per('cloudwatch-agent', '1/1'); per('fluent-bit', '1/1'); sysPods.forEach((p) => { if (/cloudwatch|fluent/.test(p.name)) p.ns = 'amazon-cloudwatch'; }); }
    if (cn === 'apigee-hybrid' && nodes.length) { dep('apigee-runtime-org-env', 2, 'apigee', '1/1'); dep('apigee-synchronizer-org-env', 2, 'apigee', '1/1'); dep('apigee-udca-org-env', 2, 'apigee', '1/1'); dep('apigee-mart-org', 2, 'apigee', '2/2'); for (let k = 0; k < 3; k++) sysPods.push({ ns: 'apigee', name: `apigee-cassandra-default-${k}`, ready: '1/1' }); dep('apigee-controller-manager', 1, 'apigee-system', '2/2'); dep('istio-ingressgateway', 2, 'istio-system', '1/1'); }
    if (['pods', 'pod', 'po'].includes(kind)) {
      const list = sysPods.filter((p) => allNs || p.ns === ns);
      if (!list.length) { this.print(`No resources found in ${ns} namespace.`); return true; }
      this.print(tbl(list.map((p) => ({ NAMESPACE: p.ns, NAME: p.name, READY: p.ready, STATUS: 'Running', RESTARTS: String(hash(p.name) % 3 === 0 ? 1 : 0), AGE: age(c.created_at) })), allNs ? ['NAMESPACE', 'NAME', 'READY', 'STATUS', 'RESTARTS', 'AGE'] : ['NAME', 'READY', 'STATUS', 'RESTARTS', 'AGE']));
      return true;
    }
    if (['ns', 'namespace', 'namespaces'].includes(kind)) {
      const list = [...new Set(['default', 'kube-node-lease', 'kube-public', 'kube-system', ...sysPods.map((p) => p.ns)])];
      this.print(tbl(list.map((n) => ({ NAME: n, STATUS: 'Active', AGE: age(c.created_at) })), ['NAME', 'STATUS', 'AGE']));
      return true;
    }
    if (['sa', 'serviceaccount', 'serviceaccounts'].includes(kind)) {
      const issuer = String(c.data.oidc_issuer).replace('https://', '');
      const roles = (await this.list('iam.roles', 'global')).filter((r) => r.data.oidc_provider === issuer && /^system:serviceaccount:/.test(r.data.oidc_sub || ''));
      const pods = (await this.list('eks.podidentity', region)).filter((p) => p.data.cluster === cn);
      const sas = [{ ns, name: 'default' }, ...roles.map((r) => { const [, , n2, sa] = r.data.oidc_sub.split(':'); return { ns: n2, name: sa, role: r.arn }; }), ...pods.map((p) => ({ ns: p.data.namespace, name: p.name, pod: true }))].filter((s) => allNs || s.ns === ns);
      if (flags.o === 'yaml' && name) {
        const s = sas.find((x) => x.name === name);
        if (!s) throw new CliError(`Error from server (NotFound): serviceaccounts "${name}" not found`, 1);
        this.print(`apiVersion: v1\nkind: ServiceAccount\nmetadata:\n  name: ${s.name}\n  namespace: ${s.ns}${s.role ? `\n  annotations:\n    eks.amazonaws.com/role-arn: ${s.role}` : ''}`);
        return true;
      }
      this.print(tbl(sas.filter((s) => !name || s.name === name).map((s) => ({ NAMESPACE: s.ns, NAME: s.name, SECRETS: '0', AGE: age(c.created_at), 'IAM ROLE (IRSA)': s.role || (s.pod ? '(EKS Pod Identity)' : '') })), allNs ? ['NAMESPACE', 'NAME', 'SECRETS', 'AGE', 'IAM ROLE (IRSA)'] : ['NAME', 'SECRETS', 'AGE', 'IAM ROLE (IRSA)']));
      return true;
    }
    if (['svc', 'service', 'services'].includes(kind)) {
      const rows = [{ NAMESPACE: 'default', NAME: 'kubernetes', TYPE: 'ClusterIP', 'CLUSTER-IP': '172.20.0.1', 'EXTERNAL-IP': '<none>', 'PORT(S)': '443/TCP' }, ...(addons.includes('coredns') ? [{ NAMESPACE: 'kube-system', NAME: 'kube-dns', TYPE: 'ClusterIP', 'CLUSTER-IP': '172.20.0.10', 'EXTERNAL-IP': '<none>', 'PORT(S)': '53/UDP,53/TCP,9153/TCP' }] : [])];
      if (cn === 'apigee-hybrid') { const nlb = await this.find('elb.loadbalancers', region, 'apigee-ingress-nlb'); rows.push({ NAMESPACE: 'istio-system', NAME: 'istio-ingressgateway', TYPE: 'LoadBalancer', 'CLUSTER-IP': '172.20.81.14', 'EXTERNAL-IP': nlb ? nlb.data.dns_name : '<pending>', 'PORT(S)': '443:31390/TCP' }); }
      this.print(tbl(rows.filter((r) => allNs || r.NAMESPACE === ns), allNs ? ['NAMESPACE', 'NAME', 'TYPE', 'CLUSTER-IP', 'EXTERNAL-IP', 'PORT(S)'] : ['NAME', 'TYPE', 'CLUSTER-IP', 'EXTERNAL-IP', 'PORT(S)']) || `No resources found in ${ns} namespace.`);
      return true;
    }
    if (['deploy', 'deployment', 'deployments', 'ds', 'daemonset', 'daemonsets'].includes(kind)) {
      const isDs = kind.startsWith('d') && kind !== 'deploy' && !kind.startsWith('deployment');
      const groups = {};
      for (const p of sysPods.filter((x) => allNs || x.ns === ns)) { const base = p.name.replace(/-[a-z0-9]{10}-[a-z0-9]{5}$|-[a-z0-9]{5}$|-\d+$/, ''); const ds = /aws-node|kube-proxy|ebs-csi-node|pod-identity|cloudwatch-agent|fluent-bit/.test(base); if (ds !== isDs) continue; (groups[`${p.ns}/${base}`] ||= []).push(p); }
      const rows = Object.entries(groups).map(([k, ps]) => ({ NAMESPACE: k.split('/')[0], NAME: k.split('/')[1], READY: `${ps.length}/${ps.length}`, 'UP-TO-DATE': ps.length, AVAILABLE: ps.length, AGE: age(c.created_at) }));
      this.print(rows.length ? tbl(rows, allNs ? ['NAMESPACE', 'NAME', 'READY', 'UP-TO-DATE', 'AVAILABLE', 'AGE'] : ['NAME', 'READY', 'UP-TO-DATE', 'AVAILABLE', 'AGE']) : `No resources found in ${ns} namespace.`);
      return true;
    }
    throw new CliError(`error: the server doesn't have a resource type "${kindRaw}"`, 1);
  }

  // ------------------------------------------------------------ S3
  async s3(cmd, args, flags, region) {
    const parse = (u) => { const m = /^s3:\/\/([^/]+)\/?(.*)$/.exec(u || ''); return m ? { b: m[1], k: m[2] } : null; };
    const bucket = async (b) => { const r = await this.find('s3.buckets', 'global', b); if (!r) throw new CliError(`\nAn error occurred (NoSuchBucket) when calling the ListObjectsV2 operation: The specified bucket does not exist`); return r; };
    switch (cmd) {
      case 'ls': {
        const u = parse(args[0]);
        if (!u) { for (const b of await this.list('s3.buckets', 'global')) this.print(`${isoNoMs(b.created_at).slice(0, 19).replace('T', ' ')} ${b.name}`); return true; }
        await bucket(u.b);
        const objs = (await this.list('s3.objects', 'global')).filter((o) => o.data.bucket === u.b && o.name.startsWith(u.k));
        const pre = new Set(); const files = [];
        for (const o of objs) { const rest = o.name.slice(u.k.length); if (!flags.recursive && rest.includes('/')) pre.add(rest.split('/')[0] + '/'); else files.push(o); }
        for (const p of pre) this.print(`                           PRE ${p}`);
        for (const o of files) this.print(`${isoNoMs(o.created_at).slice(0, 19).replace('T', ' ')} ${String(Math.round((o.data.size_kb || 0) * 1024)).padStart(10)} ${flags.recursive ? o.name : o.name.slice(u.k.length)}`);
        if (flags.summarize) this.print(`\nTotal Objects: ${files.length}\n   Total Size: ${files.reduce((a, o) => a + Math.round((o.data.size_kb || 0) * 1024), 0)}`);
        return true;
      }
      case 'mb': {
        const u = parse(args[0]); if (!u) throw new CliError('\naws: error: the following arguments are required: path', 252);
        try { await this.create('s3.buckets', u.b, { bucket_region: region }, 'global'); } catch (e) { throw new CliError(`make_bucket failed: s3://${u.b} An error occurred (${/^(\w+)/.exec(e.message)?.[1] || 'InvalidBucketName'}) when calling the CreateBucket operation: ${e.message.replace(/^\w+:\s*/, '')}`, 1); }
        this.print(`make_bucket: ${u.b}`); return true;
      }
      case 'rb': {
        const u = parse(args[0]); const b = await bucket(u?.b);
        if (flags.force) { const objs = (await this.list('s3.objects', 'global')).filter((o) => o.data.bucket === b.name); for (const o of objs) this.print(`delete: s3://${b.name}/${o.name}`); }
        try { await this.del(b, !!flags.force); } catch (e) { throw new CliError(`remove_bucket failed: s3://${b.name} An error occurred (BucketNotEmpty) when calling the DeleteBucket operation: The bucket you tried to delete is not empty`, 1); }
        this.print(`remove_bucket: ${b.name}`); return true;
      }
      case 'cp': case 'mv': {
        const [src, dst] = args; const s = parse(src), d = parse(dst);
        if (!s && d) {
          const b = await bucket(d.b);
          const content = this.ctx.fs.get(src.replace(/^\.\//, ''));
          if (content === undefined) throw new CliError(`The user-provided path ${src} does not exist.`, 255);
          const key = !d.k || d.k.endsWith('/') ? d.k + src.split('/').pop() : d.k;
          const ex = (await this.list('s3.objects', 'global')).find((o) => o.data.bucket === b.name && o.name === key);
          if (ex) await this.del(ex);
          await this.create('s3.objects', key, { bucket: b.name, content, size_kb: Math.max(1, Math.round(content.length / 1024)), content_type: /\.json$/.test(key) ? 'application/json' : /\.ya?ml$/.test(key) ? 'application/yaml' : 'text/plain', storage_class: flags['storage-class'] || 'STANDARD' }, 'global');
          if (cmd === 'mv') this.ctx.fs.del(src.replace(/^\.\//, ''));
          this.print(`upload: ${src} to s3://${b.name}/${key}`); return true;
        }
        if (s && !d) {
          await bucket(s.b);
          const o = (await this.list('s3.objects', 'global')).find((x) => x.data.bucket === s.b && x.name === s.k);
          if (!o) throw new CliError(`fatal error: An error occurred (404) when calling the HeadObject operation: Key "${s.k}" does not exist`, 1);
          const target = !dst || dst === '.' || dst === './' ? s.k.split('/').pop() : dst.replace(/^\.\//, '');
          this.ctx.fs.set(target, o.data.content || '');
          this.print(`download: s3://${s.b}/${s.k} to ${dst || './' + target}`); return true;
        }
        if (s && d) {
          const o = (await this.list('s3.objects', 'global')).find((x) => x.data.bucket === s.b && x.name === s.k);
          if (!o) throw new CliError(`fatal error: An error occurred (404) when calling the HeadObject operation: Key "${s.k}" does not exist`, 1);
          await bucket(d.b); const key = !d.k || d.k.endsWith('/') ? d.k + s.k.split('/').pop() : d.k;
          await this.create('s3.objects', key, { ...o.data, bucket: d.b }, 'global');
          if (cmd === 'mv') await this.del(o);
          this.print(`copy: s3://${s.b}/${s.k} to s3://${d.b}/${key}`); return true;
        }
        throw new CliError('\naws: error: the following arguments are required: paths', 252);
      }
      case 'rm': {
        const u = parse(args[0]); await bucket(u?.b);
        const objs = (await this.list('s3.objects', 'global')).filter((o) => o.data.bucket === u.b && (flags.recursive ? o.name.startsWith(u.k) : o.name === u.k));
        for (const o of objs) { await this.del(o); this.print(`delete: s3://${u.b}/${o.name}`); }
        return true;
      }
      case 'presign': { const u = parse(args[0]); this.print(`https://${u.b}.s3.${region}.amazonaws.com/${u.k}?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=ASIASIMULATED%2F${new Date().toISOString().slice(0, 10).replace(/-/g, '')}%2F${region}%2Fs3%2Faws4_request&X-Amz-Expires=${flags['expires-in'] || 3600}&X-Amz-SignedHeaders=host&X-Amz-Signature=${Math.random().toString(16).slice(2).repeat(4).slice(0, 64)}`); return true; }
      case 'sync': this.print(this.es ? '(simulado) sync: sin cambios que subir' : '(simulated) sync: nothing to upload'); return true;
      default: throw new CliError(`\naws: error: argument subcommand: Invalid choice, valid choices are:\n\nls | website | cp | mv | rm | sync | mb | rb | presign`, 252);
    }
  }
  async s3api(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      const b = flags.bucket && await this.find('s3.buckets', 'global', flags.bucket);
      if (flags.bucket && !b && cmd !== 'create-bucket') throw new Error('NoSuchBucket: The specified bucket does not exist');
      switch (cmd) {
        case 'list-buckets': return this.out({ Buckets: (await this.list('s3.buckets', 'global')).map((x) => ({ Name: x.name, CreationDate: isoNoMs(x.created_at), BucketRegion: x.data.bucket_region })), Owner: { DisplayName: 'sim', ID: (hash(this.account) >>> 0).toString(16).repeat(8).slice(0, 64) } }, flags, op);
        case 'create-bucket': { const loc = shorthand(flags['create-bucket-configuration']).LocationConstraint || region; await this.create('s3.buckets', flags.bucket, { bucket_region: loc }, 'global'); return this.out({ Location: loc === 'us-east-1' ? `/${flags.bucket}` : `http://${flags.bucket}.s3.amazonaws.com/` }, flags, op); }
        case 'delete-bucket': await this.del(b); return true;
        case 'head-bucket': return this.out({ BucketRegion: b.data.bucket_region, AccessPointAlias: false }, flags, op);
        case 'get-bucket-location': return this.out({ LocationConstraint: b.data.bucket_region === 'us-east-1' ? null : b.data.bucket_region }, flags, op);
        case 'get-bucket-versioning': return this.out(b.data.versioning ? { Status: 'Enabled', MFADelete: 'Disabled' } : {}, flags, op);
        case 'put-bucket-versioning': await this.update(b, { versioning: /Status=Enabled|"Enabled"/.test(String(flags['versioning-configuration'])) }); return true;
        case 'put-public-access-block': await this.update(b, { block_public: !/=false/.test(String(flags['public-access-block-configuration'])) }); return true;
        case 'get-public-access-block': return this.out({ PublicAccessBlockConfiguration: { BlockPublicAcls: !!b.data.block_public, IgnorePublicAcls: !!b.data.block_public, BlockPublicPolicy: !!b.data.block_public, RestrictPublicBuckets: !!b.data.block_public } }, flags, op);
        case 'get-bucket-policy': if (!b.data.bucket_policy) throw new Error('NoSuchBucketPolicy: The bucket policy does not exist'); return this.out({ Policy: b.data.bucket_policy }, flags, op);
        case 'put-bucket-policy': await this.update(b, { bucket_policy: await this.readParam(flags.policy) }); return true;
        case 'get-bucket-encryption': return this.out({ ServerSideEncryptionConfiguration: { Rules: [{ ApplyServerSideEncryptionByDefault: { SSEAlgorithm: b.data.encryption === 'SSE-S3' ? 'AES256' : 'aws:kms', ...(b.data.kms_key ? { KMSMasterKeyID: b.data.kms_key } : {}) }, BucketKeyEnabled: true }] } }, flags, op);
        case 'list-objects-v2': case 'list-objects': { const objs = (await this.list('s3.objects', 'global')).filter((o) => o.data.bucket === b.name && (!flags.prefix || o.name.startsWith(flags.prefix))); return this.out({ Contents: objs.map((o) => ({ Key: o.name, LastModified: isoNoMs(o.updated_at), ETag: o.data.etag, Size: Math.round((o.data.size_kb || 0) * 1024), StorageClass: o.data.storage_class })), KeyCount: objs.length, Name: b.name, Prefix: flags.prefix || '', MaxKeys: 1000 }, flags, op); }
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ IAM
  async iam(cmd, flags) {
    const op = opName(cmd);
    const G = 'global';
    const role = async (n) => { const r = await this.find('iam.roles', G, n); if (!r) throw new Error(`NoSuchEntity: The role with name ${n} cannot be found.`); return r; };
    const roleRepr = (r) => ({ Path: '/', RoleName: r.name, RoleId: r.rid, Arn: r.arn, CreateDate: isoNoMs(r.created_at), AssumeRolePolicyDocument: JSON.parse(r.data.assume_role_policy || '{}'), Description: r.data.description || undefined, MaxSessionDuration: (r.data.max_session || 1) * 3600 });
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-roles': return this.out({ Roles: (await this.list('iam.roles', G)).map(roleRepr) }, flags, op);
        case 'get-role': { const r = await role(flags['role-name']); return this.out({ Role: { ...roleRepr(r), Tags: tagsList(r.data.tags), RoleLastUsed: {} } }, flags, op); }
        case 'create-role': {
          this.need(flags, 'role-name', 'assume-role-policy-document');
          const doc = await this.readParam(flags['assume-role-policy-document']);
          let j; try { j = JSON.parse(doc); } catch { throw new Error('MalformedPolicyDocument: This policy contains invalid Json'); }
          const st = [].concat(j.Statement || [])[0] || {};
          const fed = st.Principal?.Federated && String(st.Principal.Federated).split('oidc-provider/')[1];
          const sub = fed && Object.values(st.Condition || {}).map((c) => c[`${fed}:sub`]).find(Boolean);
          const data = fed ? { trusted_entity: 'Web identity', oidc_provider: fed, oidc_sub: sub || '' } : st.Principal?.Service && !Array.isArray(st.Principal.Service) ? { trusted_entity: 'AWS service', service: st.Principal.Service } : { trusted_entity: 'Custom trust policy', custom_trust: doc };
          const r = await this.create('iam.roles', flags['role-name'], { ...data, description: flags.description && flags.description !== true ? flags.description : '', max_session: Math.round(Number(flags['max-session-duration'] || 3600) / 3600) }, G);
          return this.out({ Role: roleRepr(r) }, flags, op);
        }
        case 'delete-role': { const r = await role(flags['role-name']); if ((r.data.policies || []).length || (r.data.customer_policies || []).length) throw new Error('DeleteConflict: Cannot delete entity, must detach all policies first.'); await this.del(r); return true; }
        case 'attach-role-policy': case 'detach-role-policy': case 'attach-user-policy': case 'detach-user-policy': case 'attach-group-policy': case 'detach-group-policy': {
          const kind = cmd.includes('role') ? 'role' : cmd.includes('user') ? 'user' : 'group';
          const r = kind === 'role' ? await role(flags['role-name']) : await this.find(`iam.${kind}s`, G, flags[`${kind}-name`]);
          if (!r) throw new Error(`NoSuchEntity: The ${kind} with name ${flags[`${kind}-name`]} cannot be found.`);
          const arnP = String(flags['policy-arn'] || ''); const pn = arnP.split('/').pop();
          const managed = arnP.includes(':aws:policy/');
          if (managed && !AWS_MANAGED_POLICIES.includes(pn)) throw new Error(`NoSuchEntity: Policy ${arnP} does not exist or is not attachable.`);
          const key = managed ? 'policies' : 'customer_policies';
          const cur = r.data[key] || [];
          await this.update(r, { [key]: cmd.startsWith('attach') ? [...new Set([...cur, pn])] : cur.filter((x) => x !== pn) });
          return true;
        }
        case 'list-attached-role-policies': { const r = await role(flags['role-name']); return this.out({ AttachedPolicies: [...(r.data.policies || []).map((p) => ({ PolicyName: p, PolicyArn: `arn:aws:iam::aws:policy/${p}` })), ...(r.data.customer_policies || []).map((p) => ({ PolicyName: p, PolicyArn: `arn:aws:iam::${this.account}:policy/${p}` }))] }, flags, op); }
        case 'list-users': return this.out({ Users: (await this.list('iam.users', G)).map((u) => ({ Path: u.data.path || '/', UserName: u.name, UserId: u.rid, Arn: u.arn, CreateDate: isoNoMs(u.created_at) })) }, flags, op);
        case 'get-user': { const u = flags['user-name'] ? await this.find('iam.users', G, flags['user-name']) : await this.find('iam.users', G, this.ctx.identity().Arn.split('/').pop()); if (!u) throw new Error(`NoSuchEntity: The user with name ${flags['user-name']} cannot be found.`); return this.out({ User: { Path: '/', UserName: u.name, UserId: u.rid, Arn: u.arn, CreateDate: isoNoMs(u.created_at), Tags: tagsList(u.data.tags) } }, flags, op); }
        case 'create-user': { this.need(flags, 'user-name'); const u = await this.create('iam.users', flags['user-name'], {}, G); return this.out({ User: { Path: '/', UserName: u.name, UserId: u.rid, Arn: u.arn, CreateDate: isoNoMs(u.created_at) } }, flags, op); }
        case 'delete-user': { const u = await this.find('iam.users', G, flags['user-name']); if (!u) throw new Error(`NoSuchEntity: The user with name ${flags['user-name']} cannot be found.`); await this.del(u); return true; }
        case 'add-user-to-group': { const u = await this.find('iam.users', G, flags['user-name']); if (!u) throw new Error(`NoSuchEntity: The user with name ${flags['user-name']} cannot be found.`); await this.update(u, { groups: [...new Set([...(u.data.groups || []), flags['group-name']])] }); return true; }
        case 'list-groups': return this.out({ Groups: (await this.list('iam.groups', G)).map((g) => ({ Path: '/', GroupName: g.name, GroupId: g.rid, Arn: g.arn, CreateDate: isoNoMs(g.created_at) })) }, flags, op);
        case 'create-group': { const g = await this.create('iam.groups', flags['group-name'], {}, G); return this.out({ Group: { Path: '/', GroupName: g.name, GroupId: g.rid, Arn: g.arn, CreateDate: isoNoMs(g.created_at) } }, flags, op); }
        case 'list-policies': {
          const scope = flags.scope || 'All';
          const local = scope === 'AWS' ? [] : (await this.list('iam.policies', G)).map((p) => ({ PolicyName: p.name, PolicyId: p.rid, Arn: p.arn, Path: '/', DefaultVersionId: p.data.default_version, AttachmentCount: p.data.attachments || 0, IsAttachable: true, CreateDate: isoNoMs(p.created_at), UpdateDate: isoNoMs(p.updated_at) }));
          const aws = scope === 'Local' ? [] : AWS_MANAGED_POLICIES.map((p) => ({ PolicyName: p, Arn: `arn:aws:iam::aws:policy/${p}`, Path: '/', DefaultVersionId: 'v1', IsAttachable: true }));
          return this.out({ Policies: [...local, ...aws] }, flags, op);
        }
        case 'get-policy': { const n = String(flags['policy-arn']).split('/').pop(); const p = await this.find('iam.policies', G, n); if (!p) throw new Error(`NoSuchEntity: Policy ${flags['policy-arn']} does not exist or is not attachable.`); return this.out({ Policy: { PolicyName: p.name, PolicyId: p.rid, Arn: p.arn, DefaultVersionId: p.data.default_version, AttachmentCount: p.data.attachments || 0, Description: p.data.description } }, flags, op); }
        case 'get-policy-version': { const n = String(flags['policy-arn']).split('/').pop(); const p = await this.find('iam.policies', G, n); if (!p) throw new Error(`NoSuchEntity: Policy ${flags['policy-arn']} does not exist.`); return this.out({ PolicyVersion: { Document: JSON.parse(p.data.document), VersionId: p.data.default_version, IsDefaultVersion: true } }, flags, op); }
        case 'create-policy': { this.need(flags, 'policy-name', 'policy-document'); const p = await this.create('iam.policies', flags['policy-name'], { document: await this.readParam(flags['policy-document']), description: flags.description && flags.description !== true ? flags.description : '' }, G); return this.out({ Policy: { PolicyName: p.name, PolicyId: p.rid, Arn: p.arn, Path: '/', DefaultVersionId: 'v1', AttachmentCount: 0, IsAttachable: true, CreateDate: isoNoMs(p.created_at) } }, flags, op); }
        case 'delete-policy': { const n = String(flags['policy-arn']).split('/').pop(); const p = await this.find('iam.policies', G, n); if (!p) throw new Error(`NoSuchEntity: Policy ${flags['policy-arn']} does not exist.`); if (p.data.attachments) throw new Error('DeleteConflict: Cannot delete a policy attached to entities.'); await this.del(p); return true; }
        case 'list-open-id-connect-providers': return this.out({ OpenIDConnectProviderList: (await this.list('iam.oidc', G)).map((o) => ({ Arn: o.arn })) }, flags, op);
        case 'get-open-id-connect-provider': { const u = String(flags['open-id-connect-provider-arn']).split('oidc-provider/')[1]; const o = await this.find('iam.oidc', G, u); if (!o) throw new Error(`NoSuchEntity: OpenIDConnect Provider not found for arn ${flags['open-id-connect-provider-arn']}`); return this.out({ Url: o.name, ClientIDList: o.data.audiences, ThumbprintList: [o.data.thumbprint], CreateDate: isoNoMs(o.created_at), Tags: tagsList(o.data.tags) }, flags, op); }
        case 'create-open-id-connect-provider': { this.need(flags, 'url'); const o = await this.create('iam.oidc', String(flags.url).replace(/^https:\/\//, ''), { audiences: arr(flags['client-id-list']).length ? arr(flags['client-id-list']) : ['sts.amazonaws.com'], thumbprint: arr(flags['thumbprint-list'])[0] || '9e99a48a9960b14926bb7f3b02e22da2b0ab7280' }, G); return this.out({ OpenIDConnectProviderArn: o.arn }, flags, op); }
        case 'delete-open-id-connect-provider': { const u = String(flags['open-id-connect-provider-arn']).split('oidc-provider/')[1]; const o = await this.find('iam.oidc', G, u); if (!o) throw new Error('NoSuchEntity: OpenIDConnect Provider not found'); await this.del(o); return true; }
        case 'create-access-key': { const u = await this.find('iam.users', G, flags['user-name']); if (!u) throw new Error(`NoSuchEntity: The user with name ${flags['user-name']} cannot be found.`); const k = await this.create('iam.accesskeys', '', { user: u.name, use_case: 'Command Line Interface (CLI)' }, G); return this.out({ AccessKey: { UserName: u.name, AccessKeyId: k.name, Status: 'Active', SecretAccessKey: k.data.secret, CreateDate: isoNoMs(k.created_at) } }, flags, op); }
        case 'list-access-keys': return this.out({ AccessKeyMetadata: (await this.list('iam.accesskeys', G)).filter((k) => !flags['user-name'] || k.data.user === flags['user-name']).map((k) => ({ UserName: k.data.user, AccessKeyId: k.name, Status: k.status, CreateDate: isoNoMs(k.created_at) })) }, flags, op);
        case 'get-account-summary': { const all = await this.list(null, G).catch(() => []); return this.out({ SummaryMap: { Users: (await this.list('iam.users', G)).length, Roles: (await this.list('iam.roles', G)).length, Groups: (await this.list('iam.groups', G)).length, Policies: (await this.list('iam.policies', G)).length, Providers: (await this.list('iam.oidc', G)).length, MFADevices: 1, AccountMFAEnabled: 1, UsersQuota: 5000, RolesQuota: 1000, x: all.length ? undefined : undefined } }, flags, op); }
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ RDS
  async rds(cmd, flags, region) {
    const op = opName(cmd);
    const repr = (r) => ({ DBInstanceIdentifier: r.name, DBInstanceClass: r.data.instance_class, Engine: String(r.data.engine).split(' ')[0], EngineVersion: String(r.data.engine).split(' ')[1], DBInstanceStatus: r.status, MasterUsername: r.data.master_username, Endpoint: { Address: r.data.endpoint, Port: r.data.port }, AllocatedStorage: r.data.storage, InstanceCreateTime: isoNoMs(r.created_at), BackupRetentionPeriod: r.data.backup_retention, MultiAZ: !!r.data.multi_az, AvailabilityZone: `${region}a`, StorageType: r.data.storage_type, StorageEncrypted: !!r.data.encrypted, DBSubnetGroup: r.data.subnet_group ? { DBSubnetGroupName: r.data.subnet_group } : undefined, VpcSecurityGroups: (r.data.security_groups || []).map((g) => ({ VpcSecurityGroupId: g, Status: 'active' })), PubliclyAccessible: !!r.data.public, DeletionProtection: !!r.data.deletion_protection, PerformanceInsightsEnabled: !!r.data.performance_insights, DBInstanceArn: r.arn });
    const inst = async () => { const r = await this.find('rds.instances', region, flags['db-instance-identifier']); if (!r) throw new Error(`DBInstanceNotFound: DBInstance ${flags['db-instance-identifier']} not found.`); return r; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'describe-db-instances': { let rows = await this.list('rds.instances', region); if (flags['db-instance-identifier']) { rows = rows.filter((r) => r.name === flags['db-instance-identifier']); if (!rows.length) throw new Error(`DBInstanceNotFound: DBInstance ${flags['db-instance-identifier']} not found.`); } return this.out({ DBInstances: rows.map(repr) }, flags, op); }
        case 'create-db-instance': {
          this.need(flags, 'db-instance-identifier', 'db-instance-class', 'engine');
          const eng = `${flags.engine} ${flags['engine-version'] && flags['engine-version'] !== true ? flags['engine-version'] : ({ postgres: '17.2', mysql: '8.4.4', mariadb: '11.4.5' })[flags.engine] || ''}`.trim();
          const r = await this.create('rds.instances', flags['db-instance-identifier'], { engine: eng, instance_class: flags['db-instance-class'], storage: Number(flags['allocated-storage'] || 20), master_username: flags['master-username'] || 'postgres', master_password: flags['master-user-password'] && flags['master-user-password'] !== true ? flags['master-user-password'] : (flags['manage-master-user-password'] ? 'managed-by-secrets-manager' : ''), multi_az: !!flags['multi-az'], subnet_group: flags['db-subnet-group-name'] || '', deletion_protection: !!flags['deletion-protection'], public: !!flags['publicly-accessible'] }, region);
          return this.out({ DBInstance: repr(r) }, flags, op);
        }
        case 'delete-db-instance': { const r = await inst(); if (!flags['skip-final-snapshot'] && !flags['final-db-snapshot-identifier']) throw new Error('InvalidParameterCombination: FinalDBSnapshotIdentifier is required unless SkipFinalSnapshot is specified.'); if (flags['final-db-snapshot-identifier']) await this.act(r, 'snapshot'); await this.del(r); return this.out({ DBInstance: { ...repr(r), DBInstanceStatus: 'deleting' } }, flags, op); }
        case 'start-db-instance': case 'stop-db-instance': case 'reboot-db-instance': { const r = await inst(); const x = await this.act(r, cmd.split('-')[0] === 'reboot' && flags['force-failover'] ? 'failover' : cmd.split('-')[0]); return this.out({ DBInstance: repr(x.resource) }, flags, op); }
        case 'modify-db-instance': { const r = await inst(); const ch = {}; if (flags['db-instance-class']) ch.instance_class = flags['db-instance-class']; if (flags['allocated-storage']) ch.storage = Number(flags['allocated-storage']); if (flags['multi-az']) ch.multi_az = true; if (flags['no-multi-az']) ch.multi_az = false; if (flags['deletion-protection']) ch.deletion_protection = true; if (flags['no-deletion-protection']) ch.deletion_protection = false; if (flags['backup-retention-period']) ch.backup_retention = Number(flags['backup-retention-period']); const x = await this.update(r, ch); return this.out({ DBInstance: repr(x) }, flags, op); }
        case 'create-db-snapshot': { const r = await inst(); const s = await this.create('rds.snapshots', flags['db-snapshot-identifier'] || `${r.name}-snap`, { source: r.name, snapshot_type: 'manual' }, region); return this.out({ DBSnapshot: { DBSnapshotIdentifier: s.name, DBInstanceIdentifier: r.name, Status: s.status, SnapshotType: 'manual', DBSnapshotArn: s.arn } }, flags, op); }
        case 'describe-db-snapshots': return this.out({ DBSnapshots: (await this.list('rds.snapshots', region)).map((s) => ({ DBSnapshotIdentifier: s.name, DBInstanceIdentifier: s.data.source, Status: s.status, SnapshotType: s.data.snapshot_type, SnapshotCreateTime: isoNoMs(s.created_at), DBSnapshotArn: s.arn })) }, flags, op);
        case 'describe-db-clusters': return this.out({ DBClusters: (await this.list('rds.clusters', region)).map((c) => ({ DBClusterIdentifier: c.name, Engine: String(c.data.engine).split(' ')[0], EngineVersion: String(c.data.engine).split(' ')[1], Status: c.status, Endpoint: c.data.endpoint, ReaderEndpoint: c.data.reader_endpoint, MultiAZ: (c.data.readers || 0) > 0, DBClusterArn: c.arn, ServerlessV2ScalingConfiguration: c.data.capacity === 'Serverless v2' ? { MinCapacity: c.data.min_acu, MaxCapacity: c.data.max_acu } : undefined })) }, flags, op);
        case 'describe-db-subnet-groups': return this.out({ DBSubnetGroups: (await this.list('rds.subnetgroups', region)).map((g) => ({ DBSubnetGroupName: g.name, VpcId: g.data.vpc, SubnetGroupStatus: 'Complete', Subnets: (g.data.subnets || []).map((s) => ({ SubnetIdentifier: s, SubnetStatus: 'Active' })), DBSubnetGroupArn: g.arn })) }, flags, op);
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ Route 53
  async route53(cmd, flags) {
    const op = opName(cmd);
    const zoneById = async (id) => { const z = (await this.list('route53.zones', 'global')).find((x) => x.rid === String(id).replace('/hostedzone/', '') || x.name === id || x.name + '.' === id); if (!z) throw new Error(`NoSuchHostedZone: No hosted zone found with ID: ${id}`); return z; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-hosted-zones': case 'list-hosted-zones-by-name': {
          const recs = await this.list('route53.records', 'global');
          return this.out({ HostedZones: (await this.list('route53.zones', 'global')).map((z) => ({ Id: `/hostedzone/${z.rid}`, Name: `${z.name}.`, CallerReference: `sim-${hash(z.name)}`, Config: { Comment: z.data.description || undefined, PrivateZone: z.data.zone_type === 'Private hosted zone' }, ResourceRecordSetCount: recs.filter((r) => r.data.zone === z.name).length + 2 })) }, flags, op);
        }
        case 'get-hosted-zone': { const z = await zoneById(flags.id); return this.out({ HostedZone: { Id: `/hostedzone/${z.rid}`, Name: `${z.name}.`, Config: { PrivateZone: z.data.zone_type === 'Private hosted zone' } }, DelegationSet: { NameServers: z.data.name_servers } }, flags, op); }
        case 'create-hosted-zone': { this.need(flags, 'name'); const z = await this.create('route53.zones', String(flags.name).replace(/\.$/, ''), { zone_type: flags.vpc ? 'Private hosted zone' : 'Public hosted zone' }, 'global'); return this.out({ Location: `https://route53.amazonaws.com/2013-04-01/hostedzone/${z.rid}`, HostedZone: { Id: `/hostedzone/${z.rid}`, Name: `${z.name}.`, CallerReference: flags['caller-reference'], Config: { PrivateZone: false }, ResourceRecordSetCount: 2 }, ChangeInfo: { Id: `/change/C${Math.random().toString(36).slice(2, 15).toUpperCase()}`, Status: 'PENDING', SubmittedAt: isoNoMs() }, DelegationSet: { NameServers: z.data.name_servers } }, flags, op); }
        case 'delete-hosted-zone': { const z = await zoneById(flags.id); await this.del(z); return this.out({ ChangeInfo: { Id: `/change/C${Math.random().toString(36).slice(2, 15).toUpperCase()}`, Status: 'PENDING', SubmittedAt: isoNoMs() } }, flags, op); }
        case 'list-resource-record-sets': {
          const z = await zoneById(flags['hosted-zone-id']);
          const recs = (await this.list('route53.records', 'global')).filter((r) => r.data.zone === z.name);
          const rows = [{ Name: `${z.name}.`, Type: 'NS', TTL: 172800, ResourceRecords: (z.data.name_servers || []).map((v) => ({ Value: `${v}.` })) }, { Name: `${z.name}.`, Type: 'SOA', TTL: 900, ResourceRecords: [{ Value: `${(z.data.name_servers || ['ns'])[0]}. awsdns-hostmaster.amazon.com. 1 7200 900 1209600 86400` }] },
            ...recs.map((r) => ({ Name: `${r.name}.`, Type: r.data.record_type, ...(r.data.set_id ? { SetIdentifier: r.data.set_id } : {}), ...(r.data.routing === 'Weighted' ? { Weight: r.data.weight } : {}), ...(r.data.routing === 'Latency' ? { Region: r.data.latency_region } : {}), ...(r.data.routing === 'Failover' ? { Failover: r.data.failover } : {}), ...(r.data.alias ? { AliasTarget: { HostedZoneId: 'Z2IFOLAFXWLO4F', DNSName: `${r.data.value}.`, EvaluateTargetHealth: true } } : { TTL: r.data.ttl, ResourceRecords: String(r.data.value).split(',').map((v) => ({ Value: v.trim() })) }), ...(r.data.health_check ? { HealthCheckId: r.data.health_check } : {}) }))];
          return this.out({ ResourceRecordSets: rows, IsTruncated: false, MaxItems: '300' }, flags, op);
        }
        case 'change-resource-record-sets': {
          this.need(flags, 'hosted-zone-id', 'change-batch');
          const z = await zoneById(flags['hosted-zone-id']);
          let batch; try { batch = JSON.parse(await this.readParam(flags['change-batch'])); } catch { throw new Error('InvalidInput: Invalid JSON in --change-batch'); }
          const recs = (await this.list('route53.records', 'global')).filter((r) => r.data.zone === z.name);
          for (const ch of batch.Changes || []) {
            const rr = ch.ResourceRecordSet || {}; const nm = String(rr.Name || '').replace(/\.$/, '');
            const ex = recs.find((r) => r.name === nm && r.data.record_type === rr.Type && (r.data.set_id || '') === (rr.SetIdentifier || ''));
            const data = { zone: z.name, record_type: rr.Type, alias: !!rr.AliasTarget, value: rr.AliasTarget ? String(rr.AliasTarget.DNSName).replace(/\.$/, '') : (rr.ResourceRecords || []).map((x) => x.Value).join(','), ttl: rr.TTL ?? 300, routing: rr.Weight !== undefined ? 'Weighted' : rr.Region ? 'Latency' : rr.Failover ? 'Failover' : 'Simple', set_id: rr.SetIdentifier || '', weight: rr.Weight ?? 100, latency_region: rr.Region || 'us-east-1', failover: rr.Failover || 'PRIMARY' };
            if (ch.Action === 'DELETE') { if (!ex) throw new Error(`InvalidChangeBatch: [Tried to delete resource record set [name='${rr.Name}', type='${rr.Type}'] but it was not found]`); await this.del(ex); }
            else if (ch.Action === 'CREATE' && ex) throw new Error(`InvalidChangeBatch: [Tried to create resource record set [name='${rr.Name}', type='${rr.Type}'] but it already exists]`);
            else if (ex) await this.update(ex, data);
            else await this.create('route53.records', nm, data, 'global');
          }
          return this.out({ ChangeInfo: { Id: `/change/C${Math.random().toString(36).slice(2, 15).toUpperCase()}`, Status: 'PENDING', SubmittedAt: isoNoMs(), Comment: batch.Comment } }, flags, op);
        }
        case 'list-health-checks': return this.out({ HealthChecks: (await this.list('route53.healthchecks', 'global')).map((h) => ({ Id: h.rid, CallerReference: h.name, HealthCheckConfig: { Type: h.data.protocol, FullyQualifiedDomainName: h.data.domain, Port: h.data.port, ResourcePath: h.data.path, RequestInterval: Number(h.data.interval), FailureThreshold: h.data.failure_threshold }, HealthCheckVersion: 1 })) }, flags, op);
        case 'get-health-check-status': { const h = (await this.list('route53.healthchecks', 'global')).find((x) => x.rid === flags['health-check-id'] || x.name === flags['health-check-id']); if (!h) throw new Error('NoSuchHealthCheck: No health check exists with the specified ID'); return this.out({ HealthCheckObservations: ['us-east-1', 'eu-west-1', 'ap-southeast-1', 'sa-east-1'].map((r, k) => ({ Region: r, IPAddress: `15.177.${k * 8}.${(hash(h.name) % 200) + 10}`, StatusReport: { Status: h.status === 'Healthy' ? 'Success: HTTP Status Code 200, OK' : 'Failure', CheckedTime: isoNoMs() } })) }, flags, op); }
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ CloudWatch / Logs / Synthetics
  async cloudwatch(cmd, flags, region) {
    const op = opName(cmd);
    const alarmRepr = (a) => ({ AlarmName: a.name, AlarmArn: a.arn, AlarmDescription: a.data.description || undefined, ActionsEnabled: a.data.actions_enabled !== false, AlarmActions: a.data.sns_topic ? [`arn:aws:sns:${region}:${this.account}:${a.data.sns_topic}`] : [], StateValue: a.status === 'INSUFFICIENT_DATA' || a.status === 'OK' || a.status === 'ALARM' ? a.status : 'OK', StateReason: a.data.state_reason || (a.status === 'ALARM' ? `Threshold Crossed: 3 out of the last 3 datapoints were greater than the threshold (${a.data.threshold}).` : `Threshold Crossed: no datapoints were greater than the threshold (${a.data.threshold}).`), StateUpdatedTimestamp: isoNoMs(a.updated_at), MetricName: a.data.metric, Namespace: a.data.namespace, Statistic: /^p\d/.test(a.data.statistic) ? undefined : a.data.statistic, ExtendedStatistic: /^p\d/.test(a.data.statistic) ? a.data.statistic : undefined, Dimensions: Object.entries(a.data.dimensions || {}).map(([Name, Value]) => ({ Name, Value })), Period: Number(a.data.period), EvaluationPeriods: a.data.evaluation, DatapointsToAlarm: a.data.datapoints, Threshold: a.data.threshold, ComparisonOperator: a.data.comparison, TreatMissingData: a.data.missing });
    return this.call(op, async () => {
      switch (cmd) {
        case 'describe-alarms': {
          let rows = await this.list('cloudwatch.alarms', region);
          const names = arr(flags['alarm-names']); if (names.length) rows = rows.filter((a) => names.includes(a.name));
          if (flags['state-value']) rows = rows.filter((a) => a.status === flags['state-value']);
          if (flags['alarm-name-prefix']) rows = rows.filter((a) => a.name.startsWith(flags['alarm-name-prefix']));
          return this.out({ MetricAlarms: rows.map(alarmRepr), CompositeAlarms: [] }, flags, op);
        }
        case 'put-metric-alarm': {
          this.need(flags, 'alarm-name', 'metric-name', 'namespace', 'threshold', 'comparison-operator', 'evaluation-periods');
          const dims = Object.fromEntries(arr(flags.dimensions).map((d) => { const o = shorthand(d); return [o.Name, o.Value]; }).filter(([k]) => k));
          const data = { namespace: flags.namespace, metric: flags['metric-name'], dimensions: dims, statistic: flags.statistic || flags['extended-statistic'] || 'Average', period: String(flags.period || 300), comparison: flags['comparison-operator'], threshold: Number(flags.threshold), evaluation: Number(flags['evaluation-periods']), datapoints: Number(flags['datapoints-to-alarm'] || flags['evaluation-periods']), missing: flags['treat-missing-data'] || 'missing', sns_topic: flags['alarm-actions'] ? String(arr(flags['alarm-actions'])[0]).split(':').pop() : '', description: flags['alarm-description'] && flags['alarm-description'] !== true ? flags['alarm-description'] : '' };
          const ex = await this.find('cloudwatch.alarms', region, flags['alarm-name']);
          if (ex) await this.update(ex, data); else await this.create('cloudwatch.alarms', flags['alarm-name'], data, region);
          return true;
        }
        case 'set-alarm-state': { this.need(flags, 'alarm-name', 'state-value', 'state-reason'); const a = await this.find('cloudwatch.alarms', region, flags['alarm-name']); if (!a) throw new Error(`ResourceNotFound: Alarm ${flags['alarm-name']} does not exist`); await this.act(a, 'set-state', { state: flags['state-value'] }); return true; }
        case 'delete-alarms': { for (const n of arr(flags['alarm-names'])) { const a = await this.find('cloudwatch.alarms', region, n); if (a) await this.del(a); } return true; }
        case 'list-dashboards': return this.out({ DashboardEntries: (await this.list('cloudwatch.dashboards', region)).map((d) => ({ DashboardName: d.name, DashboardArn: d.arn, LastModified: isoNoMs(d.updated_at), Size: 1500 + (d.data.widgets || []).length * 300 })) }, flags, op);
        case 'get-dashboard': { const d = await this.find('cloudwatch.dashboards', region, flags['dashboard-name']); if (!d) throw new Error(`ResourceNotFound: Dashboard ${flags['dashboard-name']} does not exist`); return this.out({ DashboardArn: d.arn, DashboardName: d.name, DashboardBody: JSON.stringify({ widgets: (d.data.widgets || []).map((w, k) => ({ type: 'metric', x: (k % 2) * 12, y: Math.floor(k / 2) * 6, width: 12, height: 6, properties: { metrics: [[w.split(':')[0], w.split(':')[1]]], region, period: 300, stat: 'Average' } })) }) }, flags, op); }
        case 'list-metrics': {
          const metrics = await this.metricsCatalog(region);
          const rows = metrics.filter((m) => (!flags.namespace || m.Namespace === flags.namespace) && (!flags['metric-name'] || m.MetricName === flags['metric-name']));
          return this.out({ Metrics: rows }, flags, op);
        }
        case 'get-metric-statistics': {
          this.need(flags, 'namespace', 'metric-name');
          const period = Number(flags.period || 300); const stats = arr(flags.statistics).length ? arr(flags.statistics) : ['Average'];
          const end = flags['end-time'] && flags['end-time'] !== true ? Date.parse(flags['end-time']) || Date.now() : Date.now();
          const start = flags['start-time'] && flags['start-time'] !== true ? Date.parse(flags['start-time']) || end - 3600e3 : end - 3600e3;
          const n = Math.min(60, Math.max(1, Math.floor((end - start) / (period * 1000))));
          let seed = hash(flags.namespace + flags['metric-name'] + JSON.stringify(flags.dimensions || ''));
          const pts = Array.from({ length: n }, (_, k) => { seed = (seed * 1103515245 + 12345) >>> 0; const v = 20 + (seed % 5000) / 100; return { Timestamp: isoNoMs(new Date(start + k * period * 1000).toISOString()), ...Object.fromEntries(stats.map((s) => [s, Number((s === 'Sum' ? v * 10 : s === 'Maximum' ? v * 1.3 : s === 'Minimum' ? v * 0.6 : s === 'SampleCount' ? 5 : v).toFixed(2))])), Unit: /CPU|Percent|Utilization/i.test(flags['metric-name']) ? 'Percent' : 'Count' }; });
          return this.out({ Label: flags['metric-name'], Datapoints: pts }, flags, op);
        }
        default: return undefined;
      }
    });
  }
  async metricsCatalog(region) {
    const out = [];
    const add = (ns, m, dims) => out.push({ Namespace: ns, MetricName: m, Dimensions: Object.entries(dims).map(([Name, Value]) => ({ Name, Value })) });
    for (const i of await this.list('ec2.instances', region)) for (const m of ['CPUUtilization', 'NetworkIn', 'NetworkOut', 'StatusCheckFailed']) add('AWS/EC2', m, { InstanceId: i.rid });
    for (const c of await this.list('eks.clusters', region)) { for (const m of ['node_cpu_utilization', 'node_memory_utilization', 'pod_number_of_container_restarts', 'cluster_failed_node_count']) add('ContainerInsights', m, { ClusterName: c.name }); add('AWS/EKS', 'apiserver_request_total', { ClusterName: c.name }); }
    for (const d of await this.list('rds.instances', region)) for (const m of ['CPUUtilization', 'DatabaseConnections', 'FreeStorageSpace', 'ReadLatency']) add('AWS/RDS', m, { DBInstanceIdentifier: d.name });
    for (const l of await this.list('elb.loadbalancers', region)) for (const m of l.data.lb_type === 'network' ? ['ActiveFlowCount', 'ProcessedBytes', 'UnHealthyHostCount'] : ['RequestCount', 'TargetResponseTime', 'HTTPCode_Target_5XX_Count']) add(l.data.lb_type === 'network' ? 'AWS/NetworkELB' : 'AWS/ApplicationELB', m, { LoadBalancer: String(l.arn).split('loadbalancer/')[1] });
    for (const q2 of await this.list('sqs.queues', region)) for (const m of ['ApproximateNumberOfMessagesVisible', 'NumberOfMessagesSent', 'ApproximateAgeOfOldestMessage']) add('AWS/SQS', m, { QueueName: q2.name });
    for (const f of await this.list('lambda.functions', region)) for (const m of ['Invocations', 'Errors', 'Duration', 'Throttles']) add('AWS/Lambda', m, { FunctionName: f.name });
    for (const a of await this.list('apigateway.apis', region)) for (const m of ['Count', '4xx', '5xx', 'Latency']) add('AWS/ApiGateway', m, { ApiId: a.rid });
    for (const c of await this.list('cloudwatch.canaries', region)) for (const m of ['SuccessPercent', 'Duration', 'Failed']) add('CloudWatchSynthetics', m, { CanaryName: c.name });
    add('AWS/Billing', 'EstimatedCharges', { Currency: 'USD' });
    return out;
  }
  async logs(cmd, args, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      switch (cmd) {
        case 'describe-log-groups': { let rows = await this.list('cloudwatch.loggroups', region); if (flags['log-group-name-prefix']) rows = rows.filter((g) => g.name.startsWith(flags['log-group-name-prefix'])); return this.out({ logGroups: rows.map((g) => ({ logGroupName: g.name, creationTime: Date.parse(g.created_at), retentionInDays: ({ '1 day': 1, '7 days': 7, '14 days': 14, '30 days': 30, '90 days': 90, '1 year': 365, '10 years': 3653 })[g.data.retention], metricFilterCount: 0, arn: `${g.arn}:*`, storedBytes: Math.round((g.data.stored_gb || 0) * 1073741824), logGroupClass: g.data.log_class === 'Infrequent Access' ? 'INFREQUENT_ACCESS' : 'STANDARD', logGroupArn: g.arn })) }, flags, op); }
        case 'create-log-group': { this.need(flags, 'log-group-name'); await this.create('cloudwatch.loggroups', flags['log-group-name'], { retention: 'Never expire', stored_gb: 0 }, region); return true; }
        case 'delete-log-group': { const g = await this.find('cloudwatch.loggroups', region, flags['log-group-name']); if (!g) throw new Error('ResourceNotFoundException: The specified log group does not exist.'); await this.del(g); return true; }
        case 'put-retention-policy': { const g = await this.find('cloudwatch.loggroups', region, flags['log-group-name']); if (!g) throw new Error('ResourceNotFoundException: The specified log group does not exist.'); const d = Number(flags['retention-in-days']); const map = { 1: '1 day', 7: '7 days', 14: '14 days', 30: '30 days', 90: '90 days', 365: '1 year', 3653: '10 years' }; if (!map[d]) throw new Error(`InvalidParameterException: 1 validation error detected: Value '${d}' at 'retentionInDays' failed to satisfy constraint: Member must satisfy enum value set: [1, 3, 5, 7, 14, 30, 60, 90, 120, 150, 180, 365, 400, 545, 731, 1096, 1827, 2192, 2557, 2922, 3288, 3653]`); await this.update(g, { retention: map[d] }); return true; }
        case 'tail': case 'filter-log-events': case 'get-log-events': {
          const name = args[0] || flags['log-group-name'];
          const g = await this.find('cloudwatch.loggroups', region, name);
          if (!g) throw new Error(`ResourceNotFoundException: The specified log group does not exist.`);
          const lines = logLines(g.name, 25).filter((l) => !flags['filter-pattern'] || l.msg.toLowerCase().includes(String(flags['filter-pattern']).replace(/"/g, '').toLowerCase()));
          if (cmd === 'tail') { for (const l of lines) this.print(`${l.ts} ${l.stream} ${l.msg}`); if (flags.follow) this.print(this.es ? '(simulado: --follow termina aquí)' : '(simulated: --follow stops here)', 'dim'); return true; }
          return this.out({ events: lines.map((l) => ({ logStreamName: l.stream, timestamp: Date.parse(l.ts), message: l.msg, ingestionTime: Date.parse(l.ts) + 300, eventId: String(hash(l.ts + l.msg)) })), searchedLogStreams: [] }, flags, op);
        }
        case 'start-query': this.need(flags, 'log-group-name', 'query-string'); return this.out({ queryId: crypto.randomUUID() }, flags, op);
        case 'get-query-results': return this.out({ results: logLines('query', 5).map((l) => [{ field: '@timestamp', value: l.ts }, { field: '@message', value: l.msg }]), statistics: { recordsMatched: 5, recordsScanned: 12034, bytesScanned: 3456789 }, status: 'Complete' }, flags, op);
        default: return undefined;
      }
    });
  }
  async synthetics(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      if (cmd === 'describe-canaries') return this.out({ Canaries: (await this.list('cloudwatch.canaries', region)).map((c) => ({ Id: c.rid, Name: c.name, Code: { Handler: 'index.handler' }, Schedule: { Expression: c.data.schedule }, RuntimeVersion: c.data.runtime, Status: { State: c.status }, SuccessRetentionPeriodInDays: 31, ArtifactS3Location: c.data.artifacts_bucket })) }, flags, op);
      if (cmd === 'start-canary' || cmd === 'stop-canary') { const c = await this.find('cloudwatch.canaries', region, flags.name); if (!c) throw new Error(`ResourceNotFoundException: Canary ${flags.name} not found`); await this.act(c, cmd.split('-')[0]); return true; }
      if (cmd === 'get-canary-runs') return this.out({ CanaryRuns: Array.from({ length: 5 }, (_, k) => ({ Name: flags.name, Status: { State: 'PASSED' }, Timeline: { Started: isoNoMs(new Date(Date.now() - k * 300e3).toISOString()) } })) }, flags, op);
      return undefined;
    });
  }

  // ------------------------------------------------------------ Seguridad
  async acm(cmd, flags, region) {
    const op = opName(cmd);
    const get = async () => { const c = (await this.list('acm.certificates', region)).find((x) => x.arn === flags['certificate-arn'] || x.rid === flags['certificate-arn']); if (!c) throw new Error(`ResourceNotFoundException: Could not find certificate ${flags['certificate-arn']}.`); return c; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-certificates': return this.out({ CertificateSummaryList: (await this.list('acm.certificates', region)).map((c) => ({ CertificateArn: c.arn, DomainName: c.name, SubjectAlternativeNameSummaries: [c.name, ...(c.data.sans || [])], Status: c.status, Type: c.data.cert_type === 'Imported' ? 'IMPORTED' : c.data.cert_type.startsWith('Private') ? 'PRIVATE' : 'AMAZON_ISSUED', KeyAlgorithm: String(c.data.key_algorithm).replace(/ /g, '_').replace('ECDSA_P_', 'EC_prime'), InUse: c.data.in_use === 'Yes', NotAfter: c.data.not_after, CreatedAt: isoNoMs(c.created_at) })) }, flags, op);
        case 'request-certificate': { this.need(flags, 'domain-name'); const c = await this.create('acm.certificates', flags['domain-name'], { sans: arr(flags['subject-alternative-names']), validation: flags['validation-method'] === 'EMAIL' ? 'Email validation' : 'DNS validation' }, region); return this.out({ CertificateArn: c.arn }, flags, op); }
        case 'describe-certificate': { const c = await get(); const [rn, , rv] = String(c.data.validation_record).split(' '); return this.out({ Certificate: { CertificateArn: c.arn, DomainName: c.name, SubjectAlternativeNames: [c.name, ...(c.data.sans || [])], DomainValidationOptions: [{ DomainName: c.name, ValidationDomain: c.name, ValidationStatus: c.status === 'ISSUED' ? 'SUCCESS' : 'PENDING_VALIDATION', ResourceRecord: { Name: rn, Type: 'CNAME', Value: rv }, ValidationMethod: 'DNS' }], Status: c.status, Type: 'AMAZON_ISSUED', NotAfter: c.data.not_after, RenewalEligibility: 'ELIGIBLE', KeyAlgorithm: 'RSA_2048', InUseBy: [] } }, flags, op); }
        case 'delete-certificate': { const c = await get(); await this.del(c); return true; }
        default: return undefined;
      }
    });
  }
  async kms(cmd, flags, region) {
    const op = opName(cmd);
    const key = async (v) => { const k = (await this.list('kms.keys', region)).find((x) => [x.rid, x.name, x.arn].includes(v)); if (!k) throw new Error(`NotFoundException: Key '${v}' does not exist`); return k; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-keys': return this.out({ Keys: (await this.list('kms.keys', region)).map((k) => ({ KeyId: k.rid, KeyArn: k.arn })) }, flags, op);
        case 'list-aliases': return this.out({ Aliases: [...(await this.list('kms.keys', region)).map((k) => ({ AliasName: k.name, AliasArn: `arn:aws:kms:${region}:${this.account}:${k.name}`, TargetKeyId: k.rid })), { AliasName: 'alias/aws/s3', AliasArn: `arn:aws:kms:${region}:${this.account}:alias/aws/s3`, TargetKeyId: crypto.randomUUID() }, { AliasName: 'alias/aws/ebs', AliasArn: `arn:aws:kms:${region}:${this.account}:alias/aws/ebs`, TargetKeyId: crypto.randomUUID() }] }, flags, op);
        case 'describe-key': { const k = await key(flags['key-id']); return this.out({ KeyMetadata: { AWSAccountId: this.account, KeyId: k.rid, Arn: k.arn, CreationDate: isoNoMs(k.created_at), Enabled: k.status === 'Enabled', Description: k.data.description, KeyUsage: k.data.key_usage, KeyState: k.status, Origin: 'AWS_KMS', KeyManager: 'CUSTOMER', KeySpec: k.data.key_type === 'Symmetric' ? 'SYMMETRIC_DEFAULT' : 'RSA_2048', MultiRegion: !!k.data.multi_region, DeletionDate: k.data.deletion_date } }, flags, op); }
        case 'create-key': { const alias = `alias/key-${Math.random().toString(36).slice(2, 8)}`; const k = await this.create('kms.keys', alias, { description: flags.description && flags.description !== true ? flags.description : '', rotation: false }, region); return this.out({ KeyMetadata: { AWSAccountId: this.account, KeyId: k.rid, Arn: k.arn, Enabled: true, KeyState: 'Enabled', KeyUsage: 'ENCRYPT_DECRYPT', KeySpec: 'SYMMETRIC_DEFAULT', Description: k.data.description } }, flags, op); }
        case 'create-alias': { const k = await key(flags['target-key-id']); const nk = await this.create('kms.keys', flags['alias-name'], { ...k.data }, region); await this.ctx.api.del(`${this.A()}/resources/${k.id}?force=1`).catch(() => {}); void nk; return true; }
        case 'enable-key-rotation': case 'disable-key-rotation': { const k = await key(flags['key-id']); await this.update(k, { rotation: cmd.startsWith('enable') }); return true; }
        case 'get-key-rotation-status': { const k = await key(flags['key-id']); return this.out({ KeyRotationEnabled: !!k.data.rotation, KeyId: k.arn, RotationPeriodInDays: 365 }, flags, op); }
        case 'schedule-key-deletion': { const k = await key(flags['key-id']); const r = await this.act(k, 'schedule-deletion', { days: Number(flags['pending-window-in-days'] || 30) }); return this.out({ KeyId: k.arn, DeletionDate: r.resource.data.deletion_date, KeyState: 'PendingDeletion', PendingWindowInDays: Number(flags['pending-window-in-days'] || 30) }, flags, op); }
        case 'cancel-key-deletion': { const k = await key(flags['key-id']); await this.act(k, 'cancel-deletion'); return this.out({ KeyId: k.arn }, flags, op); }
        case 'encrypt': { const k = await key(flags['key-id']); if (k.status !== 'Enabled') throw new Error(`DisabledException: ${k.arn} is disabled.`); return this.out({ CiphertextBlob: btoa(`AQICAH${k.rid.slice(0, 8)}${String(flags.plaintext || '')}`.split('').reverse().join('')), KeyId: k.arn, EncryptionAlgorithm: 'SYMMETRIC_DEFAULT' }, flags, op); }
        case 'decrypt': return this.out({ KeyId: (await this.list('kms.keys', region))[0]?.arn, Plaintext: btoa('simulated-plaintext'), EncryptionAlgorithm: 'SYMMETRIC_DEFAULT' }, flags, op);
        default: return undefined;
      }
    });
  }
  async secrets(cmd, flags, region) {
    const op = opName(cmd);
    const sec = async () => { const s = (await this.list('secretsmanager.secrets', region)).find((x) => x.name === flags['secret-id'] || x.arn === flags['secret-id']); if (!s) throw new Error(`ResourceNotFoundException: Secrets Manager can't find the specified secret.`); return s; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-secrets': return this.out({ SecretList: (await this.list('secretsmanager.secrets', region)).map((s) => ({ ARN: s.arn, Name: s.name, Description: s.data.description || undefined, KmsKeyId: s.data.kms_key || undefined, RotationEnabled: !!s.data.rotation, LastChangedDate: isoNoMs(s.updated_at), Tags: tagsList(s.data.tags), SecretVersionsToStages: { [s.data.version]: ['AWSCURRENT'] }, CreatedDate: isoNoMs(s.created_at) })) }, flags, op);
        case 'create-secret': { this.need(flags, 'name'); const s = await this.create('secretsmanager.secrets', flags.name, { value: flags['secret-string'] && flags['secret-string'] !== true ? await this.readParam(flags['secret-string']) : '(binary)', description: flags.description && flags.description !== true ? flags.description : '', kms_key: flags['kms-key-id'] || '' }, region); return this.out({ ARN: s.arn, Name: s.name, VersionId: s.data.version }, flags, op); }
        case 'get-secret-value': { const s = await sec(); return this.out({ ARN: s.arn, Name: s.name, VersionId: s.data.version, SecretString: s.data.value, VersionStages: ['AWSCURRENT'], CreatedDate: isoNoMs(s.updated_at) }, flags, op); }
        case 'describe-secret': { const s = await sec(); return this.out({ ARN: s.arn, Name: s.name, Description: s.data.description, RotationEnabled: !!s.data.rotation, RotationRules: s.data.rotation ? { AutomaticallyAfterDays: s.data.rotation_days } : undefined, LastRotatedDate: s.data.last_rotated !== '—' ? s.data.last_rotated : undefined, VersionIdsToStages: { [s.data.version]: ['AWSCURRENT'] } }, flags, op); }
        case 'put-secret-value': { const s = await sec(); const x = await this.update(s, { value: await this.readParam(flags['secret-string']) }); return this.out({ ARN: x.arn, Name: x.name, VersionId: crypto.randomUUID(), VersionStages: ['AWSCURRENT'] }, flags, op); }
        case 'rotate-secret': { const s = await sec(); const r = await this.act(s, 'rotate'); return this.out({ ARN: s.arn, Name: s.name, VersionId: r.resource.data.version }, flags, op); }
        case 'delete-secret': { const s = await sec(); await this.del(s); return this.out({ ARN: s.arn, Name: s.name, DeletionDate: isoNoMs(new Date(Date.now() + (flags['force-delete-without-recovery'] ? 0 : (Number(flags['recovery-window-in-days']) || 30) * 864e5)).toISOString()) }, flags, op); }
        default: return undefined;
      }
    });
  }

  // ------------------------------------------------------------ Contenedores, cómputo e integración
  async ecr(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      const repo = async () => { const r = await this.find('ecr.repositories', region, flags['repository-name']); if (!r) throw new Error(`RepositoryNotFoundException: The repository with name '${flags['repository-name']}' does not exist in the registry with id '${this.account}'`); return r; };
      switch (cmd) {
        case 'describe-repositories': return this.out({ repositories: (await this.list('ecr.repositories', region)).filter((r) => !flags['repository-names'] || arr(flags['repository-names']).includes(r.name)).map((r) => ({ repositoryArn: r.arn, registryId: this.account, repositoryName: r.name, repositoryUri: r.data.uri, createdAt: isoNoMs(r.created_at), imageTagMutability: r.data.tag_mutability, imageScanningConfiguration: { scanOnPush: !!r.data.scan_on_push }, encryptionConfiguration: { encryptionType: r.data.encryption === 'KMS' ? 'KMS' : 'AES256' } })) }, flags, op);
        case 'create-repository': { this.need(flags, 'repository-name'); const r = await this.create('ecr.repositories', flags['repository-name'], { tag_mutability: flags['image-tag-mutability'] || 'MUTABLE', scan_on_push: /scanOnPush=true/.test(String(flags['image-scanning-configuration'] || '')) }, region); return this.out({ repository: { repositoryArn: r.arn, registryId: this.account, repositoryName: r.name, repositoryUri: r.data.uri, createdAt: isoNoMs(r.created_at), imageTagMutability: r.data.tag_mutability } }, flags, op); }
        case 'delete-repository': { const r = await repo(); await this.del(r, !!flags.force); return this.out({ repository: { repositoryArn: r.arn, repositoryName: r.name } }, flags, op); }
        case 'list-images': { const r = await repo(); return this.out({ imageIds: (await this.list('ecr.images', region)).filter((i) => i.data.repository === r.name).map((i) => ({ imageDigest: i.data.digest, imageTag: i.name })) }, flags, op); }
        case 'describe-images': { const r = await repo(); return this.out({ imageDetails: (await this.list('ecr.images', region)).filter((i) => i.data.repository === r.name).map((i) => ({ registryId: this.account, repositoryName: r.name, imageDigest: i.data.digest, imageTags: [i.name], imageSizeInBytes: (i.data.size_mb || 0) * 1048576, imagePushedAt: isoNoMs(i.created_at), imageScanStatus: { status: 'COMPLETE' }, imageScanFindingsSummary: { findingSeverityCounts: Object.fromEntries(String(i.data.scan).split(',').map((x) => x.trim().split(' ')).filter((x) => x[0] !== '0').map(([n, s]) => [s.toUpperCase(), Number(n)])) } })) }, flags, op); }
        case 'get-login-password': this.print(`eyJwYXlsb2FkIjoi${btoa(`${this.account}-${region}-${Date.now()}`).replace(/=+$/, '')}SIMULATEDTOKEN`); return true;
        case 'get-authorization-token': return this.out({ authorizationData: [{ authorizationToken: btoa(`AWS:simulated-${Date.now()}`), expiresAt: isoNoMs(new Date(Date.now() + 12 * 3600e3).toISOString()), proxyEndpoint: `https://${this.account}.dkr.ecr.${region}.amazonaws.com` }] }, flags, op);
        default: return undefined;
      }
    });
  }
  async lambda(cmd, flags, region) {
    const op = opName(cmd);
    const fnRepr = (f) => ({ FunctionName: f.name, FunctionArn: f.arn, Runtime: f.data.runtime, Role: `arn:aws:iam::${this.account}:role/${f.data.role}`, Handler: f.data.handler, CodeSize: 1024 + (hash(f.name) % 50000), Timeout: f.data.timeout, MemorySize: f.data.memory, LastModified: isoNoMs(f.data.last_modified || f.updated_at).replace('+00:00', '+0000'), Version: '$LATEST', Environment: Object.keys(f.data.env || {}).length ? { Variables: f.data.env } : undefined, State: f.status, Architectures: [f.data.architecture], PackageType: 'Zip' });
    const fn = async () => { const f = await this.find('lambda.functions', region, flags['function-name']); if (!f) throw new Error(`ResourceNotFoundException: Function not found: arn:aws:lambda:${region}:${this.account}:function:${flags['function-name']}`); return f; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-functions': return this.out({ Functions: (await this.list('lambda.functions', region)).map(fnRepr) }, flags, op);
        case 'get-function': case 'get-function-configuration': { const f = await fn(); const c = fnRepr(f); return this.out(cmd === 'get-function' ? { Configuration: c, Code: { RepositoryType: 'S3', Location: `https://awslambda-${region}-tasks.s3.${region}.amazonaws.com/snapshots/${this.account}/${f.name}-SIMULATED` } } : c, flags, op); }
        case 'invoke': {
          const f = await fn();
          const r = await this.act(f, 'invoke', { payload: flags.payload && flags.payload !== true ? await this.readParam(flags.payload) : '{}' });
          const outFile = arguments.length && flags.__outfile;
          void outFile;
          return this.out({ StatusCode: 200, ExecutedVersion: '$LATEST', ...(flags['log-type'] === 'Tail' ? { LogResult: btoa(`START RequestId: ${r.result.RequestId} Version: $LATEST\nEND RequestId: ${r.result.RequestId}\nREPORT Duration: ${r.result.Duration} Billed Duration: ${r.result.BilledDuration} Memory Size: ${f.data.memory} MB Max Memory Used: ${r.result.MaxMemoryUsed}`) } : {}) }, flags, op);
        }
        case 'create-function': { this.need(flags, 'function-name', 'runtime', 'role'); const f = await this.create('lambda.functions', flags['function-name'], { runtime: flags.runtime, role: String(flags.role).split('/').pop(), handler: flags.handler || 'index.handler', memory: Number(flags['memory-size'] || 128), timeout: Number(flags.timeout || 3) }, region); return this.out(fnRepr(f), flags, op); }
        case 'update-function-configuration': { const f = await fn(); const ch = {}; if (flags['memory-size']) ch.memory = Number(flags['memory-size']); if (flags.timeout) ch.timeout = Number(flags.timeout); if (flags.environment) ch.env = shorthand(String(flags.environment).replace(/^Variables=\{|\}$/g, '')); const x = await this.update(f, ch); return this.out(fnRepr(x), flags, op); }
        case 'delete-function': { const f = await fn(); await this.del(f); return true; }
        default: return undefined;
      }
    });
  }
  async sqs(cmd, flags, region) {
    const op = opName(cmd);
    const queue = async () => { const u = flags['queue-url']; const qq = (await this.list('sqs.queues', region)).find((x) => x.data.url === u || x.name === u || String(u).endsWith('/' + x.name)); if (!qq) throw new Error('AWS.SimpleQueueService.NonExistentQueue: The specified queue does not exist.'); return qq; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-queues': return this.out({ QueueUrls: (await this.list('sqs.queues', region)).filter((x) => !flags['queue-name-prefix'] || x.name.startsWith(flags['queue-name-prefix'])).map((x) => x.data.url) }, flags, op);
        case 'create-queue': { this.need(flags, 'queue-name'); const at = shorthand(flags.attributes); const x = await this.create('sqs.queues', flags['queue-name'], { queue_type: at.FifoQueue === 'true' ? 'FIFO' : 'Standard', visibility_timeout: Number(at.VisibilityTimeout || 30) }, region); return this.out({ QueueUrl: x.data.url }, flags, op); }
        case 'get-queue-url': { const x = await this.find('sqs.queues', region, flags['queue-name']); if (!x) throw new Error('AWS.SimpleQueueService.NonExistentQueue: The specified queue does not exist.'); return this.out({ QueueUrl: x.data.url }, flags, op); }
        case 'get-queue-attributes': { const x = await queue(); return this.out({ Attributes: { QueueArn: x.arn, ApproximateNumberOfMessages: String(x.data.messages || 0), ApproximateNumberOfMessagesNotVisible: '0', VisibilityTimeout: String(x.data.visibility_timeout), MessageRetentionPeriod: String(x.data.retention), MaximumMessageSize: String((x.data.max_size || 256) * 1024), DelaySeconds: String(x.data.delay || 0), ReceiveMessageWaitTimeSeconds: String(x.data.receive_wait || 0), CreatedTimestamp: String(Math.floor(Date.parse(x.created_at) / 1000)), SqsManagedSseEnabled: String(x.data.encryption === 'SSE-SQS'), ...(x.data.dlq ? { RedrivePolicy: JSON.stringify({ deadLetterTargetArn: `arn:aws:sqs:${region}:${this.account}:${x.data.dlq}`, maxReceiveCount: x.data.max_receives }) } : {}), ...(x.data.queue_type === 'FIFO' ? { FifoQueue: 'true' } : {}) } }, flags, op); }
        case 'send-message': { const x = await queue(); const r = await this.act(x, 'send', { body: flags['message-body'] }); return this.out({ MD5OfMessageBody: r.result.MD5OfMessageBody, MessageId: r.result.MessageId }, flags, op); }
        case 'receive-message': { const x = await queue(); const n = Math.min(Number(flags['max-number-of-messages'] || 1), x.data.messages || 0); return this.out(n ? { Messages: Array.from({ length: n }, (_, k) => ({ MessageId: crypto.randomUUID(), ReceiptHandle: `AQEB${Math.random().toString(36).slice(2)}==`, MD5OfBody: hash(String(k)).toString(16), Body: JSON.stringify({ orderId: 1000 + k, status: 'NEW' }) })) } : undefined, flags, op); }
        case 'purge-queue': { const x = await queue(); await this.act(x, 'purge'); return true; }
        case 'delete-queue': { const x = await queue(); await this.del(x); return true; }
        default: return undefined;
      }
    });
  }
  async sns(cmd, flags, region) {
    const op = opName(cmd);
    const topic = async () => { const t = (await this.list('sns.topics', region)).find((x) => x.arn === flags['topic-arn'] || x.name === flags['topic-arn']); if (!t) throw new Error('NotFound: Topic does not exist'); return t; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-topics': return this.out({ Topics: (await this.list('sns.topics', region)).map((t) => ({ TopicArn: t.arn })) }, flags, op);
        case 'create-topic': { this.need(flags, 'name'); const t = await this.create('sns.topics', flags.name, { topic_type: String(flags.name).endsWith('.fifo') ? 'FIFO' : 'Standard' }, region); return this.out({ TopicArn: t.arn }, flags, op); }
        case 'delete-topic': { const t = await topic(); await this.del(t, true); return true; }
        case 'publish': { const t = await topic(); const r = await this.act(t, 'publish', { subject: flags.subject || '', message: flags.message || '' }); return this.out({ MessageId: r.result.MessageId }, flags, op); }
        case 'subscribe': { const t = await topic(); const s = await this.create('sns.subscriptions', '', { topic: t.name, protocol: flags.protocol, endpoint: flags['notification-endpoint'] }, region); return this.out({ SubscriptionArn: flags.protocol === 'email' ? 'pending confirmation' : `${t.arn}:${s.name}` }, flags, op); }
        case 'list-subscriptions': case 'list-subscriptions-by-topic': return this.out({ Subscriptions: (await this.list('sns.subscriptions', region)).filter((s) => !flags['topic-arn'] || flags['topic-arn'].endsWith(':' + s.data.topic)).map((s) => ({ SubscriptionArn: s.status === 'Confirmed' ? `arn:aws:sns:${region}:${this.account}:${s.data.topic}:${s.name}` : 'PendingConfirmation', Owner: this.account, Protocol: s.data.protocol, Endpoint: s.data.endpoint, TopicArn: `arn:aws:sns:${region}:${this.account}:${s.data.topic}` })) }, flags, op);
        default: return undefined;
      }
    });
  }
  async sfn(cmd, flags, region) {
    const op = opName(cmd);
    const sm = async () => { const s = (await this.list('stepfunctions.statemachines', region)).find((x) => x.arn === flags['state-machine-arn'] || x.name === flags['state-machine-arn']); if (!s) throw new Error(`StateMachineDoesNotExist: State Machine Does Not Exist: '${flags['state-machine-arn']}'`); return s; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-state-machines': return this.out({ stateMachines: (await this.list('stepfunctions.statemachines', region)).map((s) => ({ stateMachineArn: s.arn, name: s.name, type: s.data.sm_type, creationDate: isoNoMs(s.created_at) })) }, flags, op);
        case 'describe-state-machine': { const s = await sm(); return this.out({ stateMachineArn: s.arn, name: s.name, status: s.status, definition: s.data.definition, roleArn: `arn:aws:iam::${this.account}:role/${s.data.role}`, type: s.data.sm_type, creationDate: isoNoMs(s.created_at), loggingConfiguration: { level: s.data.logging, includeExecutionData: false }, tracingConfiguration: { enabled: !!s.data.tracing } }, flags, op); }
        case 'start-execution': { const s = await sm(); const r = await this.act(s, 'start-execution', { input: flags.input && flags.input !== true ? await this.readParam(flags.input) : '{}' }); return this.out({ executionArn: r.spawned.arn, startDate: isoNoMs(r.spawned.created_at) }, flags, op); }
        case 'list-executions': { const s = await sm(); return this.out({ executions: (await this.list('stepfunctions.executions', region)).filter((e) => e.data.state_machine === s.name).map((e) => ({ executionArn: e.arn, stateMachineArn: s.arn, name: e.name, status: e.status, startDate: isoNoMs(e.created_at), stopDate: e.status !== 'RUNNING' ? isoNoMs(e.updated_at) : undefined })) }, flags, op); }
        case 'describe-execution': { const e = (await this.list('stepfunctions.executions', region)).find((x) => x.arn === flags['execution-arn']); if (!e) throw new Error(`ExecutionDoesNotExist: Execution Does Not Exist: '${flags['execution-arn']}'`); return this.out({ executionArn: e.arn, stateMachineArn: e.arn.replace(':execution:', ':stateMachine:').replace(/:[^:]+$/, ''), name: e.name, status: e.status, startDate: isoNoMs(e.created_at), input: e.data.input || '{}', output: e.status === 'SUCCEEDED' ? JSON.stringify({ ok: true, orderId: '1234' }) : undefined }, flags, op); }
        default: return undefined;
      }
    });
  }
  async cfn(cmd, flags, region) {
    const op = opName(cmd);
    const repr = (s) => ({ StackId: s.data.stack_id, StackName: s.name, Description: (/Description:\s*(.+)/.exec(s.data.template) || [])[1], Parameters: Object.entries(s.data.parameters || {}).map(([ParameterKey, ParameterValue]) => ({ ParameterKey, ParameterValue })), CreationTime: isoNoMs(s.created_at), StackStatus: s.status, DisableRollback: s.data.on_failure !== 'ROLLBACK', Capabilities: s.data.capabilities || [], EnableTerminationProtection: !!s.data.termination_protection, DriftInformation: { StackDriftStatus: s.data.drift } });
    return this.call(op, async () => {
      switch (cmd) {
        case 'list-stacks': return this.out({ StackSummaries: (await this.list('cloudformation.stacks', region)).map((s) => ({ StackId: s.data.stack_id, StackName: s.name, CreationTime: isoNoMs(s.created_at), StackStatus: s.status, DriftInformation: { StackDriftStatus: s.data.drift } })) }, flags, op);
        case 'describe-stacks': { let rows = await this.list('cloudformation.stacks', region); if (flags['stack-name']) { rows = rows.filter((s) => s.name === flags['stack-name']); if (!rows.length) throw new Error(`ValidationError: Stack with id ${flags['stack-name']} does not exist`); } return this.out({ Stacks: rows.map(repr) }, flags, op); }
        case 'create-stack': case 'deploy': {
          const nm = flags['stack-name']; const tpl = await this.readParam(flags['template-body'] || (flags['template-file'] ? `file://${flags['template-file']}` : undefined));
          if (!nm || !tpl) throw new CliError('\naws: error: the following arguments are required: --stack-name, --template-body', 252);
          const params = Object.fromEntries(arr(flags.parameters || flags['parameter-overrides']).map((p) => { const o = shorthand(p); return o.ParameterKey ? [o.ParameterKey, o.ParameterValue] : p.split('='); }));
          const ex = await this.find('cloudformation.stacks', region, nm);
          if (ex && cmd === 'deploy') { await this.update(ex, { template: tpl, parameters: params }); await this.act(ex, 'update'); this.print(`\nWaiting for changeset to be created..\nWaiting for stack create/update to complete\nSuccessfully created/updated stack - ${nm}`); return true; }
          const s = await this.create('cloudformation.stacks', nm, { template: tpl, parameters: params, capabilities: arr(flags.capabilities) }, region);
          if (cmd === 'deploy') { this.print(`\nWaiting for changeset to be created..\nWaiting for stack create/update to complete\nSuccessfully created/updated stack - ${nm}`); return true; }
          return this.out({ StackId: s.data.stack_id }, flags, op);
        }
        case 'delete-stack': { const s = await this.find('cloudformation.stacks', region, flags['stack-name']); if (s) await this.del(s); return true; }
        case 'detect-stack-drift': { const s = await this.find('cloudformation.stacks', region, flags['stack-name']); if (!s) throw new Error(`ValidationError: Stack with id ${flags['stack-name']} does not exist`); await this.act(s, 'detect-drift'); return this.out({ StackDriftDetectionId: crypto.randomUUID() }, flags, op); }
        case 'validate-template': { const tpl = await this.readParam(flags['template-body']); if (!/Resources\s*:|"Resources"/.test(tpl || '')) throw new Error('ValidationError: Template format error: At least one Resources member must be defined.'); return this.out({ Parameters: [], Description: (/Description:\s*(.+)/.exec(tpl) || [])[1] }, flags, op); }
        default: return undefined;
      }
    });
  }
  async ssm(cmd, flags, region) {
    const op = opName(cmd);
    const repr = (p, dec) => ({ Name: p.name, Type: p.data.param_type, Value: p.data.param_type === 'SecureString' && !dec ? `AQICAH${btoa(p.name).slice(0, 40)}...` : p.data.value, Version: p.data.version, LastModifiedDate: isoNoMs(p.updated_at), ARN: p.arn, DataType: 'text' });
    return this.call(op, async () => {
      switch (cmd) {
        case 'get-parameter': { const p = await this.find('ssm.parameters', region, flags.name); if (!p) throw new Error(`ParameterNotFound: Parameter ${flags.name} not found.`); return this.out({ Parameter: repr(p, flags['with-decryption']) }, flags, op); }
        case 'get-parameters-by-path': { const rows = (await this.list('ssm.parameters', region)).filter((p) => p.name.startsWith(String(flags.path || '/'))); return this.out({ Parameters: rows.map((p) => repr(p, flags['with-decryption'])) }, flags, op); }
        case 'describe-parameters': return this.out({ Parameters: (await this.list('ssm.parameters', region)).map((p) => ({ Name: p.name, Type: p.data.param_type, LastModifiedDate: isoNoMs(p.updated_at), Version: p.data.version, Tier: p.data.tier, DataType: 'text' })) }, flags, op);
        case 'put-parameter': {
          this.need(flags, 'name', 'value');
          const ex = await this.find('ssm.parameters', region, flags.name);
          if (ex && !flags.overwrite) throw new Error('ParameterAlreadyExists: The parameter already exists. To overwrite this value, set the overwrite option in the request to true.');
          const r = ex ? await this.update(ex, { value: flags.value }) : await this.create('ssm.parameters', flags.name, { value: flags.value, param_type: flags.type || 'String', tier: flags.tier || 'Standard' }, region);
          return this.out({ Version: r.data.version, Tier: r.data.tier }, flags, op);
        }
        case 'delete-parameter': { const p = await this.find('ssm.parameters', region, flags.name); if (!p) throw new Error(`ParameterNotFound: Parameter ${flags.name} not found.`); await this.del(p); return true; }
        case 'start-session': { const i = await this.find('ec2.instances', region, flags.target); if (!i) throw new Error(`TargetNotConnected: ${flags.target} is not connected.`); if (i.status !== 'running') throw new Error(`TargetNotConnected: ${flags.target} is not running.`); this.print(`\nStarting session with SessionId: ${this.ctx.identity().Arn.split('/').pop()}-${Math.random().toString(16).slice(2, 19)}\nsh-5.2$ (${this.es ? 'sesión simulada de Session Manager; escribe exit' : 'simulated Session Manager session; type exit'})\n\nExiting session with sessionId.`); return true; }
        case 'describe-instance-information': return this.out({ InstanceInformationList: (await this.list('ec2.instances', region)).filter((i) => i.status === 'running').map((i) => ({ InstanceId: i.rid, PingStatus: 'Online', AgentVersion: '3.3.1957.0', PlatformType: 'Linux', PlatformName: 'Amazon Linux', ComputerName: `ip-${String(i.data.private_ip).replace(/\./g, '-')}.${region}.compute.internal`, IPAddress: i.data.private_ip })) }, flags, op);
        default: return undefined;
      }
    });
  }
  async orgs(cmd, flags) {
    const op = opName(cmd);
    return this.call(op, async () => {
      const accts = await this.list('organizations.accounts', 'global');
      switch (cmd) {
        case 'describe-organization': return this.out({ Organization: { Id: 'o-sim0123456', Arn: `arn:aws:organizations::123456789012:organization/o-sim0123456`, FeatureSet: 'ALL', MasterAccountArn: 'arn:aws:organizations::123456789012:account/o-sim0123456/123456789012', MasterAccountId: '123456789012', MasterAccountEmail: accts.find((a) => a.rid === '123456789012')?.data.email, AvailablePolicyTypes: [{ Type: 'SERVICE_CONTROL_POLICY', Status: 'ENABLED' }] } }, flags, op);
        case 'list-accounts': return this.out({ Accounts: accts.map((a) => ({ Id: a.rid, Arn: a.arn, Email: a.data.email, Name: a.name, Status: a.status, State: a.status, JoinedMethod: a.rid === '123456789012' ? 'INVITED' : 'CREATED', JoinedTimestamp: isoNoMs(a.created_at) })) }, flags, op);
        case 'create-account': { this.need(flags, 'email', 'account-name'); const a = await this.create('organizations.accounts', flags['account-name'], { email: flags.email }, 'global'); return this.out({ CreateAccountStatus: { Id: `car-${Math.random().toString(16).slice(2, 34)}`, AccountName: a.name, State: 'IN_PROGRESS', RequestedTimestamp: isoNoMs(), AccountId: a.rid } }, flags, op); }
        case 'list-roots': return this.out({ Roots: [{ Id: 'r-sim0', Arn: 'arn:aws:organizations::123456789012:root/o-sim0123456/r-sim0', Name: 'Root', PolicyTypes: [{ Type: 'SERVICE_CONTROL_POLICY', Status: 'ENABLED' }] }] }, flags, op);
        case 'list-organizational-units-for-parent': return this.out({ OrganizationalUnits: (await this.list('organizations.ous', 'global')).map((o) => ({ Id: o.rid, Arn: `arn:aws:organizations::123456789012:ou/o-sim0123456/${o.rid}`, Name: o.name })) }, flags, op);
        case 'list-policies': return this.out({ Policies: [{ Id: 'p-FullAWSAccess', Arn: 'arn:aws:organizations::aws:policy/service_control_policy/p-FullAWSAccess', Name: 'FullAWSAccess', Type: 'SERVICE_CONTROL_POLICY', AwsManaged: true }, ...(await this.list('organizations.scps', 'global')).map((p) => ({ Id: p.rid, Arn: `arn:aws:organizations::123456789012:policy/o-sim0123456/service_control_policy/${p.rid}`, Name: p.name, Description: p.data.description, Type: 'SERVICE_CONTROL_POLICY', AwsManaged: false }))] }, flags, op);
        default: return undefined;
      }
    });
  }
  async ce(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      const s = await this.ctx.api.get(`${this.A()}/summary?region=${region}`);
      const svcName = (id) => { const sv = SERVICES.find((x) => x.id === id); return sv ? `Amazon ${sv.label.en}`.replace('Amazon AWS', 'AWS').replace('Amazon Amazon', 'Amazon') : id; };
      const tp = shorthand(flags['time-period']);
      const start = tp.Start || new Date().toISOString().slice(0, 8) + '01'; const end = tp.End || new Date().toISOString().slice(0, 10);
      if (cmd === 'get-cost-and-usage') {
        const gb = shorthand(flags['group-by']);
        const daily = flags.granularity === 'DAILY';
        const groups = gb.Key === 'SERVICE' ? Object.entries(s.cost).map(([k, v]) => ({ Keys: [svcName(k)], Metrics: { UnblendedCost: { Amount: (v * s.day / s.daysInMonth).toFixed(10), Unit: 'USD' } } })) : gb.Key === 'REGION' ? Object.entries(s.costRegion).map(([k, v]) => ({ Keys: [k === 'global' ? 'global' : k], Metrics: { UnblendedCost: { Amount: (v * s.day / s.daysInMonth).toFixed(10), Unit: 'USD' } } })) : [];
        const results = daily ? s.daily.slice(0, s.day).map((v, k) => { const d = new Date(Date.UTC(new Date().getUTCFullYear(), new Date().getUTCMonth(), k + 1)); return { TimePeriod: { Start: d.toISOString().slice(0, 10), End: new Date(d.getTime() + 864e5).toISOString().slice(0, 10) }, Total: { UnblendedCost: { Amount: v.toFixed(10), Unit: 'USD' } }, Groups: [], Estimated: true }; }) : [{ TimePeriod: { Start: start, End: end }, Total: groups.length ? {} : { UnblendedCost: { Amount: s.mtd.toFixed(10), Unit: 'USD' } }, Groups: groups, Estimated: true }];
        return this.out({ GroupDefinitions: gb.Key ? [{ Type: gb.Type || 'DIMENSION', Key: gb.Key }] : undefined, ResultsByTime: results, DimensionValueAttributes: [] }, flags, op);
      }
      if (cmd === 'get-cost-forecast') return this.out({ Total: { Amount: s.forecast.toFixed(10), Unit: 'USD' }, ForecastResultsByTime: [{ TimePeriod: { Start: start, End: end }, MeanValue: s.forecast.toFixed(10), PredictionIntervalLowerBound: (s.forecast * 0.93).toFixed(10), PredictionIntervalUpperBound: (s.forecast * 1.08).toFixed(10) }] }, flags, op);
      return undefined;
    });
  }
  async budgets(cmd, flags) {
    const op = opName(cmd);
    return this.call(op, async () => {
      if (cmd !== 'describe-budgets' && cmd !== 'describe-budget') return undefined;
      const s = await this.ctx.api.get(`${this.A()}/summary?region=${this.region()}`);
      const rows = (await this.list('billing.budgets', 'global')).filter((b) => cmd === 'describe-budgets' || b.name === flags['budget-name']);
      const repr = (b) => ({ BudgetName: b.name, BudgetLimit: { Amount: String(b.data.amount), Unit: 'USD' }, CostFilters: Object.fromEntries(Object.entries(b.data.filters || {}).map(([k, v]) => [k, [v]])), TimeUnit: String(b.data.period).toUpperCase(), CalculatedSpend: { ActualSpend: { Amount: s.mtd.toFixed(2), Unit: 'USD' }, ForecastedSpend: { Amount: s.forecast.toFixed(2), Unit: 'USD' } }, BudgetType: 'COST', LastUpdatedTime: isoNoMs(b.updated_at) });
      return this.out(cmd === 'describe-budget' ? { Budget: repr(rows[0] || {}) } : { Budgets: rows.map(repr) }, flags, op);
    });
  }
  async cloudtrail(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      if (cmd === 'lookup-events') {
        const la = shorthand(flags['lookup-attributes']);
        let ev = await this.ctx.api.get(`${this.A()}/activity?limit=${Number(flags['max-results'] || 50)}&region=${region}${la.AttributeKey === 'EventName' ? `&event=${encodeURIComponent(la.AttributeValue)}` : ''}${la.AttributeKey === 'ResourceName' ? `&name=${encodeURIComponent(la.AttributeValue)}` : ''}`);
        if (la.AttributeKey === 'Username') ev = ev.filter((e) => String(e.actor).endsWith(la.AttributeValue));
        return this.out({ Events: ev.map((e) => ({ EventId: crypto.randomUUID ? `${hash(e.id + e.ts).toString(16)}-${e.id}` : String(e.id), EventName: e.event_name, ReadOnly: 'false', EventTime: isoNoMs(e.ts), EventSource: e.event_source, Username: String(e.actor).split('/').pop(), Resources: e.name ? [{ ResourceType: e.type, ResourceName: e.name }] : [], CloudTrailEvent: JSON.stringify({ eventVersion: '1.10', userIdentity: { type: 'IAMUser', arn: e.actor, accountId: this.account }, eventTime: e.ts, eventSource: e.event_source, eventName: e.event_name, awsRegion: e.region, sourceIPAddress: '203.0.113.25', userAgent: e.user_agent, requestParameters: e.details, errorCode: e.error || undefined }) })) }, flags, op);
      }
      if (cmd === 'describe-trails') return this.out({ trailList: (await this.list('cloudtrail.trails', 'all')).map((t) => ({ Name: t.name, S3BucketName: t.data.bucket, IncludeGlobalServiceEvents: true, IsMultiRegionTrail: !!t.data.multi_region, HomeRegion: t.region, TrailARN: t.arn, LogFileValidationEnabled: !!t.data.log_validation, HasCustomEventSelectors: false, IsOrganizationTrail: !!t.data.org_trail })) }, flags, op);
      if (cmd === 'get-trail-status') { const t = (await this.list('cloudtrail.trails', 'all')).find((x) => x.name === flags.name || x.arn === flags.name); if (!t) throw new Error(`TrailNotFoundException: Unknown trail: ${flags.name}`); return this.out({ IsLogging: t.status === 'Logging', LatestDeliveryTime: isoNoMs() }, flags, op); }
      return undefined;
    });
  }
  async apigw(cmd, flags, region) {
    const op = opName(cmd);
    const api = async () => { const a = (await this.list('apigateway.apis', region)).find((x) => x.rid === flags['api-id'] || x.name === flags['api-id']); if (!a) throw new Error(`NotFoundException: Invalid API identifier specified ${this.account}:${flags['api-id']}`); return a; };
    return this.call(op, async () => {
      switch (cmd) {
        case 'get-apis': return this.out({ Items: (await this.list('apigateway.apis', region)).map((a) => ({ ApiEndpoint: a.data.endpoint, ApiId: a.rid, Name: a.name, ProtocolType: a.data.protocol, CreatedDate: isoNoMs(a.created_at), CorsConfiguration: a.data.cors ? { AllowOrigins: a.data.cors_origins } : undefined, DisableExecuteApiEndpoint: !!a.data.disable_default_endpoint, RouteSelectionExpression: '$request.method $request.path' })) }, flags, op);
        case 'create-api': { this.need(flags, 'name', 'protocol-type'); const a = await this.create('apigateway.apis', flags.name, { protocol: flags['protocol-type'] }, region); return this.out({ ApiEndpoint: a.data.endpoint, ApiId: a.rid, Name: a.name, ProtocolType: a.data.protocol, CreatedDate: isoNoMs(a.created_at) }, flags, op); }
        case 'delete-api': { const a = await api(); await this.del(a); return true; }
        case 'get-authorizers': { const a = await api(); return this.out({ Items: (await this.list('apigateway.authorizers', region)).filter((x) => x.data.api === a.name).map((x) => ({ AuthorizerId: x.rid, AuthorizerType: x.data.authorizer_type === 'JWT' ? 'JWT' : 'REQUEST', IdentitySource: [x.data.identity_source], Name: x.name, JwtConfiguration: x.data.authorizer_type === 'JWT' ? { Audience: x.data.audience, Issuer: x.data.issuer } : undefined })) }, flags, op); }
        case 'create-authorizer': { const a = await api(); const jc = shorthand(flags['jwt-configuration']); const x = await this.create('apigateway.authorizers', flags.name, { api: a.name, authorizer_type: flags['authorizer-type'] === 'JWT' ? 'JWT' : 'Lambda (REQUEST)', identity_source: arr(flags['identity-source'])[0] || '$request.header.Authorization', issuer: jc.Issuer || '', audience: [].concat(jc.Audience || []).flatMap((y) => String(y).split(',')) }, region); return this.out({ AuthorizerId: x.rid, AuthorizerType: flags['authorizer-type'], Name: x.name, IdentitySource: [x.data.identity_source], JwtConfiguration: { Audience: x.data.audience, Issuer: x.data.issuer } }, flags, op); }
        case 'get-routes': { const a = await api(); const auths = await this.list('apigateway.authorizers', region); return this.out({ Items: (await this.list('apigateway.routes', region)).filter((x) => x.data.api === a.name).map((x) => ({ RouteId: (hash(x.name) >>> 0).toString(36).slice(0, 7), RouteKey: x.name, AuthorizationType: x.data.authorizer ? 'JWT' : 'NONE', AuthorizerId: auths.find((z) => z.name === x.data.authorizer && z.data.api === a.name)?.rid, Target: `integrations/${(hash(x.name + 'i') >>> 0).toString(36).slice(0, 7)}`, ApiKeyRequired: false })) }, flags, op); }
        case 'create-route': { const a = await api(); const auth = flags['authorizer-id'] ? (await this.list('apigateway.authorizers', region)).find((z) => z.rid === flags['authorizer-id']) : null; const x = await this.create('apigateway.routes', flags['route-key'], { api: a.name, integration: 'HTTP URI', target: flags.target || 'https://example.com', authorizer: auth ? auth.name : '' }, region); return this.out({ RouteId: (hash(x.name) >>> 0).toString(36).slice(0, 7), RouteKey: x.name, AuthorizationType: auth ? 'JWT' : 'NONE', AuthorizerId: auth?.rid }, flags, op); }
        case 'get-stages': { const a = await api(); return this.out({ Items: (await this.list('apigateway.stages', region)).filter((x) => x.data.api === a.name).map((x) => ({ StageName: x.name, AutoDeploy: !!x.data.auto_deploy, DeploymentId: x.data.deployment, DefaultRouteSettings: { ThrottlingRateLimit: x.data.rate_limit, ThrottlingBurstLimit: x.data.burst_limit }, CreatedDate: isoNoMs(x.created_at), StageVariables: x.data.variables })) }, flags, op); }
        default: return undefined;
      }
    });
  }
  async elbv2(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      switch (cmd) {
        case 'describe-load-balancers': return this.out({ LoadBalancers: (await this.list('elb.loadbalancers', region)).filter((l) => !flags.names || arr(flags.names).includes(l.name)).map((l) => ({ LoadBalancerArn: l.arn, DNSName: l.data.dns_name, CanonicalHostedZoneId: 'Z2IFOLAFXWLO4F', CreatedTime: isoNoMs(l.created_at), LoadBalancerName: l.name, Scheme: l.data.scheme, VpcId: l.data.vpc, State: { Code: l.status }, Type: l.data.lb_type, AvailabilityZones: (l.data.subnets || []).map((s, k) => ({ ZoneName: azsOf(region)[k % 3], SubnetId: s })), SecurityGroups: l.data.security_groups, IpAddressType: l.data.ip_type })) }, flags, op);
        case 'describe-target-groups': return this.out({ TargetGroups: (await this.list('elb.targetgroups', region)).map((t) => ({ TargetGroupArn: t.arn, TargetGroupName: t.name, Protocol: t.data.protocol, Port: t.data.port, VpcId: t.data.vpc, HealthCheckPath: t.data.health_path, TargetType: t.data.target_type })) }, flags, op);
        case 'describe-target-health': { const t = (await this.list('elb.targetgroups', region)).find((x) => x.arn === flags['target-group-arn'] || x.name === flags['target-group-arn']); if (!t) throw new Error('TargetGroupNotFound: One or more target groups not found'); return this.out({ TargetHealthDescriptions: (t.data.targets || []).map((x) => ({ Target: { Id: x, Port: t.data.port }, HealthCheckPort: String(t.data.port), TargetHealth: { State: 'healthy' } })) }, flags, op); }
        case 'describe-listeners': { const lb = flags['load-balancer-arn'] && (await this.list('elb.loadbalancers', region)).find((x) => x.arn === flags['load-balancer-arn'] || x.name === flags['load-balancer-arn']); return this.out({ Listeners: (await this.list('elb.listeners', region)).filter((x) => !lb || x.data.load_balancer === lb.name).map((x) => ({ ListenerArn: x.arn, LoadBalancerArn: lb?.arn, Port: Number(x.name.split(':')[1]), Protocol: x.name.split(':')[0], Certificates: x.data.certificate ? [{ CertificateArn: x.data.certificate }] : [], SslPolicy: x.data.certificate ? x.data.ssl_policy : undefined, DefaultActions: [{ Type: x.data.default_action.split(' ')[0], TargetGroupArn: x.data.target_group || undefined }] })) }, flags, op); }
        default: return undefined;
      }
    });
  }
  async asg(cmd, flags, region) {
    const op = opName(cmd);
    return this.call(op, async () => {
      if (cmd === 'describe-auto-scaling-groups') return this.out({ AutoScalingGroups: (await this.list('autoscaling.groups', region)).map((g) => ({ AutoScalingGroupName: g.name, AutoScalingGroupARN: g.arn, LaunchTemplate: { LaunchTemplateName: g.data.launch_template, Version: '$Default' }, MinSize: g.data.min_size, MaxSize: g.data.max_size, DesiredCapacity: g.data.desired, HealthCheckType: g.data.health_check, VPCZoneIdentifier: (g.data.subnets || []).join(','), Instances: [] })) }, flags, op);
      if (cmd === 'set-desired-capacity') { const g = await this.find('autoscaling.groups', region, flags['auto-scaling-group-name']); if (!g) throw new Error(`ValidationError: AutoScalingGroup name not found - ${flags['auto-scaling-group-name']}`); await this.act(g, 'set-desired', { desired: Number(flags['desired-capacity']) }); return true; }
      return undefined;
    });
  }

  // ------------------------------------------------------------ Genérico: cualquier tipo del registro
  async generic(svc, cmd, flags, region) {
    const types = Object.values(TYPES).filter((t) => (t.cliSvc || SERVICES.find((s) => s.id === t.service).cli) === svc);
    if (!types.length) throw new CliError(`\naws: error: argument command: Invalid choice: '${svc}'. ${this.es ? 'Escribe "aws help" para ver los servicios del simulador.' : 'Type "aws help" to see the simulator services.'}`, 252);
    const op = opName(cmd);
    const lt = types.find((t) => t.cliList === cmd);
    if (lt) {
      const rows = await this.list(lt.key, lt.global ? 'global' : region);
      const key = pascal(cmd.replace(/^(list|describe|get)-/, '').replace(/-v2$/, ''));
      return this.out({ [key]: rows.map((r) => this.generic_(lt, r)) }, flags, op);
    }
    // describe-x / get-x --name N
    const m = /^(describe|get|delete|create)-(.+)$/.exec(cmd);
    if (m) {
      const word = m[2].replace(/s$/, '');
      const t = types.find((x) => kebab(String(x.singular.en).toLowerCase().replace(/\s+/g, '-')) === word || x.id.replace(/s$/, '') === word || String(x.cliList).endsWith(word + 's'));
      if (t) {
        const nameFlag = Object.keys(flags).find((k) => /(^name$|-name$|-id$|^id$|-identifier$|-arn$)/.test(k));
        const nm = nameFlag ? flags[nameFlag] : undefined;
        if (m[1] === 'create') {
          if (!nm && !t.autoName) throw new CliError(`\naws: error: the following arguments are required: --name`, 252);
          const data = {};
          for (const f of t.fields) { const v = flags[f.flag || kebab(f.id)]; if (v !== undefined) data[f.id] = f.type === 'number' ? Number(v) : f.type === 'bool' ? v === true || v === 'true' : f.type === 'list' || f.type === 'multi' ? arr(v) : f.type === 'kv' ? shorthand(v) : v; }
          return this.call(op, async () => { const r = await this.create(t.key, nm || '', data, t.global ? 'global' : region); return this.out({ [pascal(t.singular.en)]: this.generic_(t, r) }, flags, op); });
        }
        return this.call(op, async () => {
          const r = await this.find(t.key, t.global ? 'global' : region, nm);
          if (!r) throw new Error(`ResourceNotFoundException: ${t.singular.en} ${nm} not found`);
          if (m[1] === 'delete') { await this.del(r); return true; }
          return this.out({ [pascal(t.singular.en)]: this.generic_(t, r) }, flags, op);
        });
      }
    }
    throw new CliError(`\naws: error: argument operation: Invalid choice, valid choices are:\n\n${types.map((t) => t.cliList).join(' | ')}`, 252);
  }
  generic_(t, r) { return this.genericRepr(t, r); }
  genericRepr(t, r) {
    const o = { Name: r.name };
    if (r.data.id && r.data.id !== r.name) o.Id = r.data.id;
    if (r.arn) o.Arn = r.arn;
    if (r.status) o.Status = r.status;
    for (const f of t.fields) { if (f.type === 'password' || f.secret) continue; const v = r.data[f.id]; if (isEmpty(v)) continue; o[pascal(f.id)] = f.id === 'tags' ? tagsList(v) : v; }
    for (const f of t.outputs) { if (f.secret || f.id === 'id') continue; const v = r.data[f.id]; if (!isEmpty(v)) o[pascal(f.id)] = v; }
    if (!t.global && r.region) o.Region = r.region;
    o.CreatedAt = isoNoMs(r.created_at);
    return o;
  }
}

// Líneas de registro sintéticas para CloudWatch Logs (aws logs tail, consola)
export function logLines(group, n = 30) {
  let seed = hash(group + new Date().toISOString().slice(0, 13));
  const rnd = () => { seed = (seed * 1103515245 + 12345) >>> 0; return seed; };
  const now = Date.now();
  const tpl = /eks|kube|cluster/.test(group) ? [
    (s) => `I1217 ${s} 1 controller.go:615] quota admission added evaluator for: leases.coordination.k8s.io`,
    (s) => `I1217 ${s} 10 trace.go:236] Trace[${rnd() % 99999}]: "Update" url:/apis/apps/v1/namespaces/apigee/deployments/apigee-runtime-org-env,user-agent:apigee-controller (total time: ${rnd() % 900}ms)`,
    () => `{"kind":"Event","level":"Metadata","verb":"get","user":{"username":"system:serviceaccount:kube-system:aws-load-balancer-controller"},"responseStatus":{"code":200}}`,
    () => `time="${new Date().toISOString()}" level=info msg="access granted" arn="arn:aws:iam::123456789012:role/github-actions-deploy" client="127.0.0.1:443" groups="[]" method=POST path=/authenticate`,
    () => `W1217 webhook.go:154] Failed calling webhook, failing open istio-sidecar-injector: context deadline exceeded`,
  ] : /lambda/.test(group) ? [
    () => `START RequestId: ${(rnd() >>> 0).toString(16)}-${(rnd() >>> 0).toString(16)} Version: $LATEST`,
    () => `INFO\tvalidated order ${1000 + (rnd() % 9000)} total=${(rnd() % 50000) / 100} EUR`,
    () => `END RequestId: ${(rnd() >>> 0).toString(16)}`,
    () => `REPORT RequestId: ${(rnd() >>> 0).toString(16)}\tDuration: ${(rnd() % 30000) / 100} ms\tBilled Duration: ${rnd() % 300} ms\tMemory Size: 256 MB\tMax Memory Used: ${60 + rnd() % 90} MB`,
    () => `ERROR\tInvoke Error \t{"errorType":"ValidationError","errorMessage":"missing customerId"}`,
  ] : /apigateway|api/.test(group) ? [
    () => `{"requestId":"${(rnd() >>> 0).toString(36)}=","ip":"198.51.100.${rnd() % 250}","requestTime":"${new Date().toUTCString()}","httpMethod":"POST","routeKey":"POST /orders","status":"${[200, 200, 200, 201, 401, 500][rnd() % 6]}","protocol":"HTTP/1.1","responseLength":"${rnd() % 900}","integrationLatency":"${rnd() % 400}"}`,
  ] : /vpc|flow/.test(group) ? [
    () => `2 123456789012 eni-0${(rnd() >>> 0).toString(16)} 10.${rnd() % 40}.${rnd() % 250}.${rnd() % 250} 203.0.113.${rnd() % 250} ${rnd() % 65535} 443 6 ${rnd() % 40} ${rnd() % 9000} ${Math.floor(now / 1000) - 60} ${Math.floor(now / 1000)} REJECT OK`,
  ] : [
    () => `INFO  request handled path=/healthz status=200 duration=${rnd() % 40}ms`,
    () => `WARN  slow query on orders (${rnd() % 3000} ms)`,
    () => `ERROR upstream connect error or disconnect/reset before headers. reset reason: connection timeout`,
  ];
  let back = 0;
  return Array.from({ length: n }, () => { back += rnd() % 20000 + 2000; return back; }).reverse().map((ago) => {
    const ts = new Date(now - ago);
    const s = ts.toISOString().slice(11, 23);
    return { ts: ts.toISOString().replace(/\.\d{3}Z$/, '.' + String(ts.getUTCMilliseconds()).padStart(3, '0') + '000+00:00'), stream: `${group.split('/').filter(Boolean).pop()}/${(hash(group) >>> 0).toString(16).slice(0, 8)}`, msg: tpl[rnd() % tpl.length](s) };
  });
}
export { fmtTable, fmtText, formatAccount };
