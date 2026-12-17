// =====================================================================
//  AWS CloudShell (interfaz): terminal con historial, ficheros en memoria y la AWS CLI simulada
// =====================================================================
import { AwsCli, tokenize } from './cli.js';
import { getLang } from './i18n.js';

const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const FS_KEY = 'aws-sim-cloudshell-fs';
const HIST_KEY = 'aws-sim-cloudshell-history';

export class Shell {
  constructor(el, ctx) {
    this.el = el;
    this.ctx = ctx; // { api, account(), region(), identity(), onChange(), userName() }
    this.history = JSON.parse(localStorage.getItem(HIST_KEY) || '[]');
    this.hpos = this.history.length;
    this.files = new Map(Object.entries(JSON.parse(localStorage.getItem(FS_KEY) || '{}')));
    if (!this.files.size) this.files.set('trust-policy.json', JSON.stringify({ Version: '2012-10-17', Statement: [{ Effect: 'Allow', Principal: { Service: 'lambda.amazonaws.com' }, Action: 'sts:AssumeRole' }] }, null, 2));
    const fs = { get: (k) => this.files.get(k), set: (k, v) => { this.files.set(k, v); this.saveFs(); }, del: (k) => { this.files.delete(k); this.saveFs(); } };
    this.cli = new AwsCli({ ...ctx, lang: getLang, print: (t, cls) => this.print(t, cls), fs });
    this.busy = false;
    this.render();
  }
  saveFs() { localStorage.setItem(FS_KEY, JSON.stringify(Object.fromEntries(this.files))); }
  render() {
    this.el.innerHTML = `
      <div class="shell-head" id="shell-drag">
        <span class="tab"><span class="ms sm">terminal</span>${esc(this.ctx.region())}</span>
        <span style="flex:1"></span>
        <button type="button" data-act="clear" title="Clear"><span class="ms sm">delete_sweep</span></button>
        <button type="button" data-act="close" title="Close"><span class="ms sm">close</span></button>
      </div>
      <div class="shell-out" id="shell-out"></div>`;
    this.out = this.el.querySelector('#shell-out');
    this.el.querySelector('[data-act=clear]').onclick = () => { this.out.innerHTML = ''; this.newLine(); };
    this.el.querySelector('[data-act=close]').onclick = () => this.ctx.close();
    this.out.addEventListener('click', () => { if (!window.getSelection().toString()) this.input?.focus(); });
    this.print(getLang() === 'es'
      ? `Preparando el entorno de CloudShell…\n\nBienvenido a AWS CloudShell (simulado). Escribe "help" para ver los comandos.\nLa AWS CLI usa las credenciales de tu sesión de la consola (cuenta ${this.ctx.account()}).\nPrueba: aws sts get-caller-identity · aws eks list-clusters · eksctl get clusters --all-regions`
      : `Preparing your CloudShell environment…\n\nWelcome to AWS CloudShell (simulated). Type "help" to list commands.\nThe AWS CLI uses your console session credentials (account ${this.ctx.account()}).\nTry: aws sts get-caller-identity · aws eks list-clusters · eksctl get clusters --all-regions`, 'dim');
    this.newLine();
  }
  promptHtml() { return `<span class="prompt">[cloudshell-user@ip-10-130-${(this.ctx.account().charCodeAt(3) % 250)}-17 <b>~</b>]$</span>`; }
  refreshPrompt() { const tab = this.el.querySelector('.shell-head .tab'); if (tab) tab.innerHTML = `<span class="ms sm">terminal</span>${esc(this.ctx.region())}`; }
  print(text, cls = '') {
    const div = document.createElement('div');
    if (cls) div.className = cls;
    div.textContent = text;
    (this.lineEl ? this.out.insertBefore(div, this.lineEl) : this.out.appendChild(div));
    this.out.scrollTop = this.out.scrollHeight;
  }
  newLine() {
    this.lineEl?.remove();
    const line = document.createElement('div');
    line.className = 'shell-line';
    line.innerHTML = `${this.promptHtml()}<input type="text" spellcheck="false" autocomplete="off" aria-label="CloudShell">`;
    this.out.appendChild(line);
    this.lineEl = line;
    this.input = line.querySelector('input');
    this.input.addEventListener('keydown', (e) => this.onKey(e));
    this.input.focus();
    this.out.scrollTop = this.out.scrollHeight;
  }
  focus() { this.input?.focus(); }
  onKey(e) {
    if (e.key === 'Enter') { e.preventDefault(); this.submit(this.input.value); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); if (this.hpos > 0) { this.hpos--; this.input.value = this.history[this.hpos] || ''; } }
    else if (e.key === 'ArrowDown') { e.preventDefault(); if (this.hpos < this.history.length) { this.hpos++; this.input.value = this.history[this.hpos] || ''; } }
    else if (e.key === 'l' && e.ctrlKey) { e.preventDefault(); this.out.innerHTML = ''; this.newLine(); }
    else if (e.key === 'c' && e.ctrlKey && !window.getSelection().toString()) { e.preventDefault(); this.echoCmd(this.input.value + '^C'); this.input.value = ''; }
    else if (e.key === 'Tab') { e.preventDefault(); this.complete(); }
  }
  complete() {
    const v = this.input.value;
    const words = ['aws ', 'eksctl ', 'kubectl ', 'aws sts get-caller-identity', 'aws eks list-clusters', 'aws eks describe-cluster --name ', 'aws eks update-kubeconfig --name ', 'aws eks update-cluster-version --name ', 'aws ec2 describe-instances', 'aws ec2 describe-vpcs', 'aws s3 ls', 'aws iam list-roles', 'aws rds describe-db-instances', 'aws route53 list-hosted-zones', 'aws cloudwatch describe-alarms', 'aws logs tail ', 'eksctl get clusters', 'eksctl get nodegroup --cluster ', 'kubectl get nodes', 'kubectl get pods -A'];
    const m = words.filter((w) => w.startsWith(v) && w !== v);
    if (m.length === 1) this.input.value = m[0];
    else if (m.length > 1) { this.echoCmd(v); this.print(m.join('   '), 'dim'); }
  }
  echoCmd(cmd) {
    const div = document.createElement('div');
    div.innerHTML = `${this.promptHtml()} <span class="cmd">${esc(cmd)}</span>`;
    this.out.insertBefore(div, this.lineEl);
  }
  async submit(raw) {
    const cmd = raw.trim();
    this.echoCmd(raw);
    this.input.value = '';
    if (!cmd) return;
    if (this.history[this.history.length - 1] !== cmd) this.history.push(cmd);
    this.history = this.history.slice(-200);
    localStorage.setItem(HIST_KEY, JSON.stringify(this.history));
    this.hpos = this.history.length;
    this.lineEl.style.visibility = 'hidden';
    try { await this.exec(cmd); } finally { this.lineEl.style.visibility = ''; this.input.focus(); this.out.scrollTop = this.out.scrollHeight; }
  }
  async run(cmd) { this.focus(); await this.submit(cmd); }
  async exec(cmd) {
    // redirección simple:  echo '...' > fichero   ·   comando > fichero
    const redir = /^(.*?)\s>\s*(\S+)$/.exec(cmd);
    if (redir && !/^\s*(aws|eksctl|kubectl)\b/.test(redir[1])) {
      const [, left, file] = redir;
      const tk = tokenize(left);
      if (tk[0] === 'echo' || tk[0] === 'printf') { this.files.set(file.replace(/^\.\//, ''), tk.slice(1).join(' ').replace(/\\n/g, '\n') + '\n'); this.saveFs(); return; }
    }
    if (redir && /^\s*(aws|eksctl|kubectl)\b/.test(redir[1])) {
      const captured = [];
      const orig = this.cli.ctx.print;
      this.cli.ctx.print = (t, cls) => (cls === 'err' ? orig(t, cls) : captured.push(t));
      try { await this.cli.run(redir[1]); } finally { this.cli.ctx.print = orig; }
      this.files.set(redir[2].replace(/^\.\//, ''), captured.join('\n') + '\n'); this.saveFs();
      return;
    }
    // tuberías básicas: … | grep X  ·  … | head -n N  ·  … | jq .
    const pipe = cmd.split(/\s\|\s/);
    if (pipe.length > 1) {
      const captured = [];
      const orig = this.cli.ctx.print;
      this.cli.ctx.print = (t, cls) => (cls === 'err' ? orig(t, cls) : captured.push(String(t)));
      try { await this.exec1(pipe[0]); } finally { this.cli.ctx.print = orig; }
      let lines = captured.join('\n').split('\n');
      for (const p of pipe.slice(1)) {
        const tk = tokenize(p);
        if (tk[0] === 'grep') { const inv = tk.includes('-v'); const ic = tk.includes('-i'); const pat = tk.filter((x) => !x.startsWith('-')).slice(1)[0] || ''; const re = new RegExp(pat.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), ic ? 'i' : ''); lines = lines.filter((l) => re.test(l) !== inv); }
        else if (tk[0] === 'head') lines = lines.slice(0, Number(tk[tk.indexOf('-n') + 1] || (tk[1] || '-10').replace('-', '')) || 10);
        else if (tk[0] === 'tail') lines = lines.slice(-(Number(tk[tk.indexOf('-n') + 1] || (tk[1] || '-10').replace('-', '')) || 10));
        else if (tk[0] === 'wc' && tk[1] === '-l') lines = [String(lines.filter(Boolean).length)];
        else if (tk[0] === 'sort') lines = [...lines].sort();
        else if (tk[0] === 'jq') { /* la salida ya es JSON formateado */ }
        else { this.print(`-bash: ${tk[0]}: ${getLang() === 'es' ? 'no soportado en tuberías del simulador' : 'not supported in simulator pipes'}`, 'err'); return; }
      }
      this.print(lines.join('\n'));
      return;
    }
    return this.exec1(cmd);
  }
  async exec1(cmd) {
    const tk = tokenize(cmd);
    const es = getLang() === 'es';
    switch (tk[0]) {
      case 'clear': this.out.innerHTML = ''; this.newLine(); return;
      case 'help':
        this.print(es
          ? 'Comandos: aws … · eksctl … · kubectl … · ls · cat F · rm F · echo \'texto\' > F · pwd · whoami · date · history · clear · exit\nTuberías: … | grep X · | head -n N · | tail -n N · | wc -l · | sort    Redirección: aws … > salida.json\nEscribe "aws help" para la lista de servicios y comandos de la AWS CLI.'
          : 'Commands: aws … · eksctl … · kubectl … · ls · cat F · rm F · echo \'text\' > F · pwd · whoami · date · history · clear · exit\nPipes: … | grep X · | head -n N · | tail -n N · | wc -l · | sort    Redirect: aws … > out.json\nType "aws help" for AWS CLI services and commands.');
        return;
      case 'ls': case 'll': this.print([...this.files.keys()].filter((k) => !k.startsWith('.')).sort().join('  ') || ''); return;
      case 'cat': { const f = this.files.get(String(tk[1] || '').replace(/^\.\//, '').replace(/^~\//, '')); if (f === undefined) this.print(`cat: ${tk[1] || ''}: No such file or directory`, 'err'); else this.print(f.replace(/\n$/, '')); return; }
      case 'rm': for (const f of tk.slice(1).filter((x) => !x.startsWith('-'))) { if (!this.files.delete(f)) this.print(`rm: cannot remove '${f}': No such file or directory`, 'err'); } this.saveFs(); return;
      case 'touch': for (const f of tk.slice(1)) if (!this.files.has(f)) this.files.set(f, ''); this.saveFs(); return;
      case 'pwd': this.print('/home/cloudshell-user'); return;
      case 'whoami': this.print('cloudshell-user'); return;
      case 'date': this.print(new Date().toUTCString()); return;
      case 'echo': this.print(tk.slice(1).join(' ').replace(/\$AWS_REGION|\$AWS_DEFAULT_REGION/g, this.cli.region())); return;
      case 'history': this.print(this.history.map((h, i) => `${String(i + 1).padStart(5)}  ${h}`).join('\n')); return;
      case 'exit': this.ctx.close(); return;
      case 'env': this.print(`AWS_REGION=${this.cli.region()}\nAWS_DEFAULT_REGION=${this.cli.region()}\nAWS_EXECUTION_ENV=CloudShell\nHOME=/home/cloudshell-user`); return;
      case 'export': { const m = /^(AWS_REGION|AWS_DEFAULT_REGION)=(.+)$/.exec(tk[1] || ''); if (m) this.cli.cfg.region = m[2]; return; }
      default: await this.cli.run(cmd);
    }
  }
}
