"""Sistema: usuarios, procesos, recursos, servicios, paquetes, ssh a nodos, jobs, scripts."""
import random
import re

from . import command
from .. import k8s
from ..util import Fail, Result, parse_flags, table, now, now_iso, human_bytes, age, seconds_since
from .linux import join

A_PROC = "Procesos y recursos"
A_PKG = "Paquetes y servicios"


def is_root(sess):
    return sess.host["type"] != "workstation" or sess.env.get("__SUDO") == "1"


def need_root(sess, msg):
    if not is_root(sess):
        raise Fail(msg + " (¿has probado con sudo?)")


def sudo_strip(sess, args):
    args = args[1:]
    while args and args[0].startswith("-"):
        if args[0] in ("-u", "-g"):
            args = args[2:]
        elif args[0] in ("-i", "-s"):
            raise Fail("(simulador) no se abre una shell de root; antepone 'sudo' a cada comando que lo necesite", 0)
        else:
            args = args[1:]
    if sess.role == "viewer" and sess.host["type"] == "workstation":
        raise Fail(f"{sess.username} is not in the sudoers file.  This incident will be reported.")
    if args and args[0] == "su":
        raise Fail("(simulador) no se abre una shell de root; antepone 'sudo' a cada comando que lo necesite", 0)
    return args


# ------------------------------------------------------------------ identidad
@command("whoami", help="Usuario actual")
def whoami(sess, args, stdin):
    return "root" if sess.host["type"] != "workstation" or sess.env.get("__SUDO") == "1" else sess.username


@command("id", help="UID/GID y grupos")
def id_(sess, args, stdin):
    if is_root(sess):
        return "uid=0(root) gid=0(root) groups=0(root)"
    return f"uid=1000({sess.username}) gid=1000({sess.username}) groups=1000({sess.username}),27(sudo),998(docker)"


def _hostname(sess):
    h = sess.host
    if h["type"] == "workstation":
        return "sre-workstation"
    if h["type"] == "node":
        return h["node"]
    if h["type"] == "server":
        return h["name"]
    return h["pod"]


@command("hostname", help="Nombre del host")
def hostname(sess, args, stdin):
    if "-I" in args or "-i" in args:
        return "10.10.0.20" if sess.host["type"] == "workstation" else _host_ip(sess)
    return _hostname(sess)


def _host_ip(sess):
    h = sess.host
    if h["type"] == "node":
        n = sess.store.get("Node", h["node"], "", h["cluster"])
        return n["status"]["addresses"][0]["address"] if n else "10.224.0.4"
    if h["type"] == "pod":
        p = sess.store.get("Pod", h["pod"], h["ns"], h["cluster"])
        return p["status"].get("podIP", "10.244.0.10") if p else "10.244.0.10"
    return "10.10.0.20"


@command("uname", help="Info del sistema", usage="uname [-a|-r|-m]")
def uname(sess, args, stdin):
    if sess.host["type"] == "server":
        from .rhel import uname_server
        return uname_server(sess, args)
    kern ="5.15.0-1061-azure" if sess.host["type"] == "node" and sess.host["cluster"].startswith("aks") else \
        "6.1.75+" if sess.host["type"] == "node" else "6.5.0-41-generic"
    if "-a" in args:
        return f"Linux {_hostname(sess)} {kern} #70-Ubuntu SMP x86_64 x86_64 x86_64 GNU/Linux"
    if "-r" in args:
        return kern
    if "-m" in args:
        return "x86_64"
    if "-n" in args:
        return _hostname(sess)
    return "Linux"


@command("hostnamectl", help="Info del host (systemd)")
def hostnamectl(sess, args, stdin):
    if args and args[0] == "set-hostname":
        need_root(sess, "Could not set static hostname: Access denied")
        return ""
    if sess.host["type"] == "server":
        from .rhel import hostnamectl_server
        return hostnamectl_server(sess)
    return join([f" Static hostname: {_hostname(sess)}", "       Icon name: computer-vm", "         Chassis: vm",
                 "  Virtualization: microsoft" if sess.host["type"] != "pod" else "  Virtualization: container",
                 "Operating System: Ubuntu 22.04.4 LTS", f"          Kernel: Linux {uname(sess, ['-r'], '')}", "    Architecture: x86-64"])


@command("timedatectl", help="Fecha/zona horaria (systemd)")
def timedatectl(sess, args, stdin):
    if args and args[0] in ("set-timezone", "set-ntp", "set-time"):
        need_root(sess, "Failed to set time zone: Access denied")
        return ""
    if args and args[0] == "list-timezones":
        return join(["Europe/Madrid", "Europe/London", "UTC", "America/Caracas", "America/New_York"])
    n = now()
    return join([f"               Local time: {n.strftime('%a %Y-%m-%d %H:%M:%S')} UTC", f"           Universal time: {n.strftime('%a %Y-%m-%d %H:%M:%S')} UTC",
                 "                Time zone: Etc/UTC (UTC, +0000)", "System clock synchronized: yes", "              NTP service: active"])


@command("date", help="Fecha actual", usage="date [+FORMATO] [-u]")
def date(sess, args, stdin):
    n = now()
    fmt = next((a[1:] for a in args if a.startswith("+")), None)
    if fmt:
        fmt = fmt.replace("%F", "%Y-%m-%d").replace("%T", "%H:%M:%S").replace("%s", str(int(n.timestamp())))
        return n.strftime(fmt)
    if "-Iseconds" in args or "--iso-8601=seconds" in args:
        return n.isoformat()
    return n.strftime("%a %b %d %H:%M:%S UTC %Y")


@command("history", help="Historial de comandos (persistido en BD)", usage="history [N] | history -c")
def history(sess, args, stdin):
    if args and args[0] == "-c":
        sess.conn.execute("DELETE FROM cmd_history WHERE user_id=?", (sess.uid,))
        return ""
    n = int(args[0]) if args and args[0].isdigit() else 50
    rows = sess.conn.execute("SELECT id, command FROM cmd_history WHERE user_id=? ORDER BY id DESC LIMIT ?", (sess.uid, n)).fetchall()
    return join(f"{i:5}  {c_}" for i, c_ in reversed(rows))


@command("man", help="Manual de un comando")
def man(sess, args, stdin):
    from . import HELP, COMMANDS
    if not args:
        raise Fail("What manual page do you want?\nFor example, try 'man man'.")
    name = args[-1]
    if name not in COMMANDS:
        raise Fail(f"No manual entry for {name}", 16)
    fn = COMMANDS[name]
    primary = fn._names[0]
    h, usage = HELP.get(primary, ("", ""))
    return join([f"{name.upper()}(1)", "", "NOMBRE", f"       {name} - {h}", "", "SINOPSIS", f"       {usage or name + ' [opciones]'}", "",
                 "NOTA", "       Página resumida del simulador. Prueba también '<comando> --help'."])


@command("exit", "logout", help="Sale del host actual (nodo/pod) o de la sesión")
def exit_(sess, args, stdin):
    hs = sess.state.get("host_stack") or []
    if hs:
        h = hs.pop()
        sess.save()
        if h["type"] in ("node", "server"):
            return f"logout\nConnection to {h.get('node') or h.get('name')} closed."
        if h.get("rm"):
            sess.store.delete("Pod", h["pod"], h["ns"], h["cluster"])
            return f"Session ended, resume using 'kubectl attach {h['pod']}' command when the pod is running\npod \"{h['pod']}\" deleted"
        return "exit"
    raise SystemExit(0)


# ------------------------------------------------------------------ ssh / scp / rsync
def find_node(sess, target):
    """Busca nodo por nombre o IP en los contextos disponibles."""
    for ctx in [sess.context] + [c_ for c_ in sess.state.get("contexts", []) if c_ != sess.context]:
        if not ctx:
            continue
        for n in sess.store.list("Node", "", ctx):
            ips = [a["address"] for a in n["status"]["addresses"]]
            if target == n["metadata"]["name"] or target in ips:
                return ctx, n
    return None, None


def enter_node(sess, cluster, node):
    sess.state.setdefault("host_stack", []).append({"type": "node", "cluster": cluster, "node": node["metadata"]["name"], "cwd": "/root"})
    sess.save()
    vfs = sess.vfs
    if not vfs.exists("/var"):
        for d in ["/root", "/etc", "/etc/kubernetes", "/var", "/var/log", "/var/log/pods", "/var/log/containers", "/var/lib",
                  "/var/lib/kubelet", "/var/lib/containerd", "/tmp", "/proc"]:
            vfs.mkdir(d, parents=True)
        vfs.write("/etc/hostname", node["metadata"]["name"] + "\n")
        vfs.write("/etc/os-release", 'PRETTY_NAME="Ubuntu 22.04.4 LTS"\n')
        vfs.write("/var/lib/kubelet/config.yaml", "apiVersion: kubelet.config.k8s.io/v1beta1\nkind: KubeletConfiguration\n"
                  "evictionHard:\n  nodefs.available: 10%\n  imagefs.available: 15%\n  memory.available: 100Mi\nfailSwapOn: true\n")
        vfs.write("/etc/kubernetes/kubelet.conf", "apiVersion: v1\nkind: Config\nclusters:\n- cluster:\n    server: https://kubernetes.default\n")
        vfs.write("/var/log/syslog", "\n".join(f"{now().strftime('%b %d %H:%M:%S')} {node['metadata']['name']} kubelet[1342]: I1214 status update ok" for _ in range(5)) + "\n")
        vfs.write("/proc/meminfo", "MemTotal:       16374436 kB\nMemFree:         4021112 kB\nMemAvailable:    9012334 kB\nSwapTotal:       0 kB\n")
    swap = node.get("x-sim", {}).get("swap")
    vfs.write("/proc/swaps", "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n" +
              ("/swapfile                               file\t\t4194300\t\t0\t\t-2\n" if swap else ""))
    if not vfs.exists("/etc/fstab"):
        vfs.write("/etc/fstab", "LABEL=cloudimg-rootfs\t/\text4\tdefaults\t0 1\n" + ("/swapfile none swap sw 0 0\n" if swap else ""))
    for path in node.get("x-sim", {}).get("big_files", {}):
        if not vfs.exists(path):
            vfs.write(path, "[contenido truncado por el simulador]\n", make_parents=True)


@command("ssh", help="Conecta por SSH (a nodos del clúster)", usage="ssh azureuser@<nodo|IP>", area="Linux / shell")
def ssh(sess, args, stdin):
    pos, o, rest = parse_flags(args, values={"i": ["-i"], "p": ["-p"], "o": ["-o"], "J": ["-J"], "l": ["-l"]},
                               bools={"v": ["-v"], "t": ["-t"], "A": ["-A"], "N": ["-N"]}, cmd="ssh")
    if not pos:
        raise Fail("usage: ssh [-46AaCfGgKkMNnqsTtVvXxYy] [-i identity_file] [-J destination] [-p port] destination [command]")
    if sess.host["type"] != "workstation":
        raise Fail("ssh: (simulador) conecta desde tu estación de trabajo; usa 'exit' primero")
    dest = pos[0]
    user, _, target = dest.rpartition("@")
    ctx, node = find_node(sess, target)
    if not node:
        from .rhel import lab_ssh  # servidores RHEL/OL/SLES/Debian del laboratorio
        r = lab_ssh(sess, user, target, pos[1:])
        if r is not None:
            return r
        if target in ("bastion-prod", "bastion-pre", "10.10.0.5", "10.10.0.6"):
            raise Fail(f"ssh: connect to host {target} port 22: Connection timed out (el bastión está deprecado: usa 'kubectl debug node/<nodo>' o ssh directo al nodo)", 255)
        raise Fail(f"ssh: Could not resolve hostname {target}: Name or service not known", 255)
    expected = "azureuser" if ctx.startswith("aks") else sess.username
    if user and user != expected:
        raise Fail(f"{user}@{target}: Permission denied (publickey).", 255)
    if not sess.wvfs().exists(f"{sess.home}/.ssh/id_ed25519") and not sess.wvfs().exists(f"{sess.home}/.ssh/id_rsa"):
        raise Fail(f"{expected}@{target}: Permission denied (publickey).\n(pista: genera una clave con ssh-keygen y regístrala: "
                   f"{'az aks update ... --ssh-key-value' if ctx.startswith('aks') else 'gcloud compute ssh la propaga'}; "
                   f"en el simulador basta con ssh-keygen)", 255)
    sess.can_write(ctx, "ssh", "nodes")
    enter_node(sess, ctx, node)
    if len(pos) > 1:
        from ..shell import Shell
        r = Shell(sess).capture(" ".join(pos[1:]))
        sess.state["host_stack"].pop()
        sess.save()
        return Result(r.out, r.err, r.rc)
    return join([f"Welcome to Ubuntu 22.04.4 LTS (GNU/Linux {uname(sess, ['-r'], '')} x86_64)",
                 f"Last login: {now().strftime('%a %b %d %H:%M:%S %Y')} from 10.10.0.20",
                 "(estás en el nodo como root; 'exit' para volver)"])


@command("scp", "sftp", "rsync", help="Copia remota (simulada hacia/desde nodos)", usage="scp fichero azureuser@nodo:/tmp/")
def scp(sess, args, stdin):
    pos = [a for a in args if not a.startswith("-")]
    if len(pos) < 2:
        raise Fail("usage: scp [-346ABCOpqRrsTv] source ... target")
    remote = [p for p in pos if ":" in p]
    if not remote:
        return __import__("simulador.cmds.linux", fromlist=["cp"]).cp(sess, args, stdin)
    host = remote[0].split(":")[0].rpartition("@")[2]
    ctx, node = find_node(sess, host)
    if not node:
        raise Fail(f"ssh: Could not resolve hostname {host}: Name or service not known\nlost connection", 255)
    src, dst = pos[0], pos[-1]
    from ..vfs import VFS
    nvfs = VFS(sess.conn, sess.uid, f"node:{ctx}/{node['metadata']['name']}")
    if ":" in dst:
        data = sess.vfs.read(sess.path(src), "scp")
        rpath = dst.split(":", 1)[1] or "/root/"
        if rpath.endswith("/"):
            rpath += src.rsplit("/", 1)[-1]
        nvfs.write(rpath, data, make_parents=True)
        return f"{src.rsplit('/', 1)[-1]}                         100%  {len(data)}   1.2MB/s   00:00"
    rpath = src.split(":", 1)[1]
    data = nvfs.read(rpath, "scp")
    sess.vfs.write(sess.path(dst) if not sess.vfs.isdir(sess.path(dst)) else sess.path(dst) + "/" + rpath.rsplit("/", 1)[-1], data, owner=sess.username)
    return f"{rpath.rsplit('/', 1)[-1]}                         100%  {len(data)}   1.2MB/s   00:00"


@command("su", help="Cambia de usuario")
def su(sess, args, stdin):
    raise Fail("su: Authentication failure (en este puesto se usa sudo, no la contraseña de root)")


# ------------------------------------------------------------------ usuarios
@command("useradd", "adduser", help="Crea usuario del sistema", usage="sudo useradd -m usuario")
def useradd(sess, args, stdin):
    need_root(sess, "useradd: Permission denied.\nuseradd: cannot lock /etc/passwd; try again later.")
    pos, o, _ = parse_flags(args, values={"s": ["-s"], "G": ["-G"], "d": ["-d"], "c": ["-c"]}, bools={"m": ["-m"], "r": ["-r"]}, cmd="useradd")
    if not pos:
        raise Fail("Usage: useradd [options] LOGIN")
    name = pos[0]
    users = sess.state.setdefault("extra_users", [])
    if name in users or name in (sess.username, "root"):
        raise Fail(f"useradd: user '{name}' already exists", 9)
    users.append(name)
    sess.vfs.write("/etc/passwd", f"{name}:x:{1000 + len(users)}:{1000 + len(users)}::/home/{name}:{o['s'] or '/bin/sh'}\n", append=True)
    if o["m"]:
        sess.vfs.mkdir(f"/home/{name}", parents=True, owner=name)
    sess.save()


@command("usermod", help="Modifica usuario", usage="sudo usermod -aG docker usuario")
def usermod(sess, args, stdin):
    need_root(sess, "usermod: Permission denied.")
    pos, o, _ = parse_flags(args, values={"G": ["-G"], "s": ["-s"]}, bools={"a": ["-a"], "L": ["-L"], "U": ["-U"]}, cmd="usermod")
    if not pos:
        raise Fail("Usage: usermod [options] LOGIN")
    if pos[0] not in sess.state.get("extra_users", []) + [sess.username]:
        raise Fail(f"usermod: user '{pos[0]}' does not exist", 6)
    if o["G"] and not o["a"]:
        return "(aviso) -G sin -a REEMPLAZA los grupos suplementarios del usuario; normalmente se usa -aG"
    return ""


@command("passwd", help="Cambia tu contraseña del simulador")
def passwd(sess, args, stdin):
    from ..db import change_password
    if args and args[0] != sess.username:
        need_root(sess, f"passwd: You may not view or modify password information for {args[0]}.")
        return "passwd: password updated successfully"
    new = sess.read_secret("New password: ")
    again = sess.read_secret("Retype new password: ")
    if new != again:
        raise Fail("Sorry, passwords do not match.\npasswd: Authentication token manipulation error\npasswd: password unchanged", 10)
    change_password(sess.conn, sess.uid, new)
    return "passwd: password updated successfully"


@command("crontab", help="Tareas programadas", usage="crontab -l | -e | -r | crontab fichero")
def crontab(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"l": ["-l"], "e": ["-e"], "r": ["-r"]}, values={"u": ["-u"]}, cmd="crontab")
    if o["l"]:
        if not sess.state.get("crontab"):
            raise Fail(f"no crontab for {sess.username}")
        return sess.state["crontab"]
    if o["r"]:
        sess.state["crontab"] = ""
        sess.save()
        return ""
    if o["e"]:
        from .linux import line_editor
        new = line_editor(sess, "crontab", sess.state.get("crontab", "# m h dom mon dow command\n"))
        if new is None:
            return "crontab: no changes made to crontab"
        text = new
    elif pos or stdin:
        text = sess.vfs.read(sess.path(pos[0])) if pos and pos[0] != "-" else stdin
    else:
        raise Fail("usage: crontab [-u user] { -e | -l | -r }")
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.strip().startswith("#") or re.match(r"^\w+=", line):
            continue
        parts = line.split()
        if parts[0].startswith("@"):
            if parts[0] not in ("@reboot", "@hourly", "@daily", "@weekly", "@monthly", "@yearly") or len(parts) < 2:
                raise Fail(f'"-":{i}: bad minute\nerrors in crontab file, can\'t install.')
            continue
        if len(parts) < 6:
            raise Fail(f'"-":{i}: bad command\nerrors in crontab file, can\'t install.')
        ranges = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]
        for (lo, hi), fld, nm in zip(ranges, parts[:5], ("minute", "hour", "day-of-month", "month", "day-of-week")):
            for piece in fld.split(","):
                base = piece.split("/")[0]
                if base == "*":
                    continue
                for v in base.split("-"):
                    if not v.isdigit() or not lo <= int(v) <= hi:
                        raise Fail(f'"-":{i}: bad {nm}\nerrors in crontab file, can\'t install.')
    sess.state["crontab"] = text if text.endswith("\n") else text + "\n"
    sess.save()
    return "crontab: installing new crontab"


# ------------------------------------------------------------------ jobs / procesos
@command("jobs", help="Trabajos en segundo plano (p.ej. port-forward)")
def jobs(sess, args, stdin):
    out = []
    for j in sess.state.get("port_forwards", []):
        out.append(f"[{j['id']}]  Running                 kubectl port-forward -n {j['ns']} {j['target']} {j['local']}:{j['remote']} --context {j['ctx']} &")
    return join(out)


@command("bg", "fg", help="Gestión de jobs")
def fg(sess, args, stdin):
    pfs = sess.state.get("port_forwards", [])
    if not pfs:
        raise Fail("bash: fg: current: no such job")
    j = pfs[-1]
    return f"kubectl port-forward {j['target']} {j['local']}:{j['remote']}\n(simulador: el job sigue en segundo plano; usa 'kill %{j['id']}' para pararlo)"


def _proc_table(sess):
    """Procesos visibles en el host actual: (pid, user, cpu, mem, cmd)."""
    h = sess.host
    procs = [(1, "root", 0.0, 0.1, "/sbin/init")]
    if h["type"] == "workstation":
        procs += [(642, "root", 0.0, 0.2, "/usr/sbin/sshd -D"), (811, "root", 0.3, 1.1, "/usr/bin/dockerd -H fd://"),
                  (812, "root", 0.1, 0.6, "/usr/bin/containerd"), (900, "root", 0.0, 0.1, "/usr/sbin/cron -f"),
                  (2001, sess.username, 0.0, 0.2, "-bash")]
        for j in sess.state.get("port_forwards", []):
            procs.append((j["pid"], sess.username, 0.1, 0.4, f"kubectl port-forward -n {j['ns']} {j['target']} {j['local']}:{j['remote']}"))
        for ctr in sess.store.list("docker.container"):
            if ctr["state"] == "running":
                procs.append((ctr["pid"], "root", 0.4, 0.8, f"containerd-shim -namespace moby -id {ctr['id'][:12]}"))
    elif h["type"] == "node":
        node = sess.store.get("Node", h["node"], "", h["cluster"])
        kubelet = node.get("x-sim", {}).get("kubelet", "active")
        procs += [(588, "root", 0.0, 0.2, "/usr/sbin/sshd -D"), (702, "root", 1.2, 1.5, "/usr/bin/containerd")]
        if kubelet == "active":
            procs.append((1342, "root", 2.4, 1.8, "/usr/local/bin/kubelet --config=/var/lib/kubelet/config.yaml --container-runtime-endpoint=unix:///run/containerd/containerd.sock"))
        pid = 3000
        for p in sess.store.list("Pod", None, h["cluster"]):
            if p["spec"].get("nodeName") == h["node"] and p["status"].get("phase") == "Running":
                cpu_m, mem = k8s.pod_usage(sess.store, h["cluster"], p)
                procs.append((pid, "root", 0.0, 0.1, f"/usr/bin/containerd-shim-runc-v2 -namespace k8s.io -id {k8s.short_hash(p['_name'], 12)}"))
                procs.append((pid + 1, "65532" if "go-" in p["_name"] else "root", round(cpu_m / 40, 1), round(mem / 160, 1), _main_cmd(p)))
                pid += 37
    elif h["type"] == "server":
        from .rhel import server_procs
        procs += server_procs(sess)
    else:
        p = sess.store.get("Pod", h["pod"], h["ns"], h["cluster"])
        procs = [(1, "root", 1.0, 2.0, _main_cmd(p) if p else "sleep infinity")]
        if p and "php" in p["_name"]:
            procs += [(7, "www-data", 0.5, 1.2, "php-fpm: pool www"), (8, "www-data", 0.4, 1.1, "php-fpm: pool www")]
        procs.append((97, "root", 0.0, 0.0, "sh"))
    return procs


def _main_cmd(p):
    img = p["spec"]["containers"][0]["image"]
    for key, cmd in (("php-api", "php-fpm: master process (/usr/local/etc/php-fpm.conf)"), ("go-", "/app"), ("webapp", "nginx: master process nginx -g daemon off;"),
                     ("mysql", "mysqld --user=mysql"), ("redis", "redis-server *:6379"), ("rabbitmq", "/opt/erlang/lib/erlang/erts-14.2/bin/beam.smp -- -root /opt/erlang/lib/erlang -- rabbit"),
                     ("mongo", "mongod --bind_ip_all --replSet rs0"), ("grafana", "grafana server --homepath=/usr/share/grafana"),
                     ("prometheus", "/bin/prometheus --config.file=/etc/prometheus/prometheus.yml"), ("loki", "/usr/bin/loki -config.file=/etc/loki/local-config.yaml"),
                     ("coredns", "/coredns -conf /etc/coredns/Corefile"), ("alertmanager", "/bin/alertmanager"), ("metrics-server", "/metrics-server")):
        if key in p["_name"] or key in img:
            return cmd
    return (p["spec"]["containers"][0].get("command") or ["/bin/sh"])[0]


@command("ps", help="Lista procesos", usage="ps aux | ps -ef | ps -o pid,cmd -p PID", area=A_PROC)
def ps(sess, args, stdin):
    procs = _proc_table(sess)
    if any(a in args for a in ("aux", "-aux", "auxf")):
        rows = [[u, pid, cpu, mem, random.randint(10000, 900000), random.randint(1000, 90000), "?", "Ssl", "08:01", "0:12", cmd] for pid, u, cpu, mem, cmd in procs]
        return table(["USER", "PID", "%CPU", "%MEM", "VSZ", "RSS", "TTY", "STAT", "START", "TIME", "COMMAND"], rows, " ")
    if "-ef" in args or "-e" in args:
        rows = [[u, pid, 1 if pid != 1 else 0, 0, "08:01", "?", "00:00:12", cmd] for pid, u, cpu, mem, cmd in procs]
        return table(["UID", "PID", "PPID", "C", "STIME", "TTY", "TIME", "CMD"], rows, " ")
    if "-p" in args:
        pid = args[args.index("-p") + 1]
        rows = [[p[0], "00:00:12", p[4]] for p in procs if str(p[0]) == pid]
        if not rows:
            return Result(table(["PID", "TIME", "CMD"], []), "", 1)
        return table(["PID", "TIME", "CMD"], rows, " ")
    return table(["PID", "TTY", "TIME", "CMD"], [[2001, "pts/0", "00:00:00", "bash"], [random.randint(3000, 9000), "pts/0", "00:00:00", "ps"]], " ")


def _host_load(sess):
    h = sess.host
    if h["type"] == "node":
        n = sess.store.get("Node", h["node"], "", h["cluster"])
        xs = n.get("x-sim", {})
        return xs.get("cpu_pct", 20), xs.get("mem_pct", 40), 16 * 1024, 4
    if h["type"] == "server":
        return 14, 52, 32 * 1024, 8
    if h["type"] == "pod":
        return 10, 20, 1024, 1
    return 7, 35, 32 * 1024, 8


@command("top", "htop", "atop", help="Uso de CPU/memoria por proceso (instantánea)", area=A_PROC)
def top(sess, args, stdin):
    cpu, mem, total_mb, cores = _host_load(sess)
    procs = sorted(_proc_table(sess), key=lambda p: -p[2])
    hdr = [f"top - {now().strftime('%H:%M:%S')} up 12 days,  3:12,  1 user,  load average: {cpu / 25:.2f}, {cpu / 27:.2f}, {cpu / 30:.2f}",
           f"Tasks: {len(procs)} total,   1 running, {len(procs) - 1} sleeping,   0 stopped,   0 zombie",
           f"%Cpu(s): {cpu:.1f} us,  2.1 sy,  0.0 ni, {100 - cpu - 3:.1f} id,  0.4 wa,  0.0 hi,  0.5 si,  0.0 st",
           f"MiB Mem : {total_mb:8.1f} total, {total_mb * (100 - mem) / 100 * 0.6:8.1f} free, {total_mb * mem / 100:8.1f} used, {total_mb * 0.25:8.1f} buff/cache",
           "MiB Swap:      0.0 total,      0.0 free,      0.0 used.", ""]
    rows = [[p[0], p[1], 20, 0, "S", p[2], p[3], "0:12.31", p[4][:60]] for p in procs[:15]]
    return join(hdr) + table(["PID", "USER", "PR", "NI", "S", "%CPU", "%MEM", "TIME+", "COMMAND"], rows, " ")


@command("uptime", help="Tiempo encendido y carga", area=A_PROC)
def uptime(sess, args, stdin):
    cpu, *_ = _host_load(sess)
    return f" {now().strftime('%H:%M:%S')} up 12 days,  3:12,  1 user,  load average: {cpu / 25:.2f}, {cpu / 27:.2f}, {cpu / 30:.2f}"


@command("free", help="Memoria libre", usage="free -h | free -m", area=A_PROC)
def free(sess, args, stdin):
    cpu, mem, total, _ = _host_load(sess)
    used = total * mem / 100
    cache = total * 0.2
    fr = total - used - cache
    f = (lambda v: f"{v / 1024:.1f}Gi") if "-h" in args else (lambda v: str(int(v)) if "-m" in args else str(int(v * 1024)))
    return table(["", "total", "used", "free", "shared", "buff/cache", "available"],
                 [["Mem:", f(total), f(used), f(fr), f(64), f(cache), f(total - used)], ["Swap:", f(0), f(0), f(0), "", "", ""]], "  ")


@command("vmstat", help="Estadísticas de memoria virtual", area=A_PROC)
def vmstat(sess, args, stdin):
    cpu, mem, total, _ = _host_load(sess)
    return join(["procs -----------memory---------- ---swap-- -----io---- -system-- ------cpu-----",
                 " r  b   swpd   free   buff  cache   si   so    bi    bo   in   cs us sy id wa st",
                 f" 1  0      0 {int(total * (100 - mem) / 100 * 600):6} 102400 {int(total * 200):6}    0    0    12    40  410  820 {cpu:2} 2 {97 - cpu:2}  1  0"])


@command("iostat", help="Estadísticas de E/S", area=A_PROC)
def iostat(sess, args, stdin):
    cpu, *_ = _host_load(sess)
    return join([f"Linux {uname(sess, ['-r'], '')} ({_hostname(sess)}) \t{now().strftime('%m/%d/%Y')} \t_x86_64_\t(4 CPU)", "",
                 "avg-cpu:  %user   %nice %system %iowait  %steal   %idle", f"          {cpu:5.2f}    0.00    2.10    0.40    0.00   {97 - cpu:5.2f}", "",
                 "Device             tps    kB_read/s    kB_wrtn/s    kB_dscd/s", "sda              12.40        40.12       310.55         0.00",
                 "sdb               3.10         2.01        55.20         0.00"])


@command("mpstat", "sar", help="Estadísticas por CPU", area=A_PROC)
def mpstat(sess, args, stdin):
    cpu, *_ = _host_load(sess)
    rows = [["all", cpu, 0.0, 2.1, 0.4, 97 - cpu]] + [[i, cpu + random.randint(-5, 5), 0.0, 2.0, 0.3, 95 - cpu] for i in range(4)]
    return table(["CPU", "%usr", "%nice", "%sys", "%iowait", "%idle"], rows, "  ")


# ------------------------------------------------------------------ discos
def node_disk(node):
    d = node.get("x-sim", {}).get("disk", {})
    big = sum(node.get("x-sim", {}).get("big_files", {}).values())
    used = d.get("images_gb", 0) + d.get("journal_gb", 0) + d.get("logs_gb", 0) + d.get("other_gb", 0) + big
    return d.get("size_gb", 128), used


def node_disk_changed(sess, cluster, node_name):
    node = sess.store.get("Node", node_name, "", cluster)
    if not node:
        return
    size, used = node_disk(node)
    pct = used / size
    had = k8s.node_condition(node, "DiskPressure")
    if pct >= 0.9 and not had:
        k8s.set_node_condition(node, "DiskPressure", "True", "KubeletHasDiskPressure", "kubelet has disk pressure")
        k8s.emit_event(sess.store, cluster, "default", "Node", node_name, "Warning", "EvictionThresholdMet", "Attempting to reclaim ephemeral-storage")
    elif pct < 0.85 and had:
        k8s.set_node_condition(node, "DiskPressure", "False", "KubeletHasNoDiskPressure", "kubelet has no disk pressure")
        k8s.emit_event(sess.store, cluster, "default", "Node", node_name, "Normal", "NodeHasNoDiskPressure",
                       f"Node {node_name} status is now: NodeHasNoDiskPressure")
    sess.store.put("Node", node_name, node, "", cluster)
    sess.touch(cluster)


def node_disk_after_rm(sess, path):
    h = sess.host
    if h["type"] != "node":
        return
    node = sess.store.get("Node", h["node"], "", h["cluster"])
    big = node.get("x-sim", {}).get("big_files", {})
    removed = [p for p in big if p == path or p.startswith(path.rstrip("/") + "/")]
    for p in removed:
        del big[p]
    if removed:
        sess.store.put("Node", h["node"], node, "", h["cluster"])
        node_disk_changed(sess, h["cluster"], h["node"])


@command("truncate", help="Ajusta tamaño de fichero", usage="truncate -s 0 fichero")
def truncate(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"s": ["-s", "--size"]}, cmd="truncate")
    if not o["s"] or not pos:
        raise Fail("truncate: you must specify either '--size' or '--reference'")
    for f in pos:
        p = sess.path(f)
        if not sess.vfs.exists(p):
            sess.vfs.touch(p)
        sess.vfs.write(p, "")
        node_disk_after_rm(sess, p)


@command("df", help="Uso de disco por sistema de ficheros", usage="df -h", area=A_PROC)
def df(sess, args, stdin):
    h = sess.host
    hfmt = "-h" in args or "-H" in args

    def f(gb):
        return f"{gb:.0f}G" if hfmt else str(int(gb * 1024 * 1024))
    rows = []
    if h["type"] == "node":
        node = sess.store.get("Node", h["node"], "", h["cluster"])
        size, used = node_disk(node)
        rows = [["/dev/root", f(size), f(used), f(max(0, size - used)), f"{int(used / size * 100)}%", "/"],
                ["tmpfs", f(7.8), f(0), f(7.8), "0%", "/dev/shm"], ["/dev/sdb1", f(16), f(1), f(15), "1%", "/mnt"]]
    elif h["type"] == "pod":
        rows = [["overlay", f(124), f(48), f(76), "39%", "/"], ["tmpfs", f(0.06), f(0), f(0.06), "0%", "/dev"]]
        p = sess.store.get("Pod", h["pod"], h["ns"], h["cluster"])
        if p and p["x-sim"].get("workload_kind") == "StatefulSet":
            pvc = sess.store.get("PersistentVolumeClaim", f"data-{h['pod']}", h["ns"], h["cluster"])
            if pvc:
                size = int(re.match(r"\d+", pvc["spec"]["resources"]["requests"]["storage"]).group(0))
                u = round(size * 0.41, 1)
                rows.append(["/dev/sdc", f(size), f(u), f(size - u), f"{int(u / size * 100)}%", "/data" if "mongo" not in h["pod"] else "/data/db"])
    else:
        rows = [["/dev/sda1", f(250), f(97), f(153), "39%", "/"], ["tmpfs", f(16), f(0.1), f(16), "1%", "/dev/shm"],
                ["/dev/sdb1", f(500), f(210), f(290), "42%", "/home"]]
    return table(["Filesystem", "Size" if hfmt else "1K-blocks", "Used", "Avail", "Use%", "Mounted on"], rows, "  ")


@command("du", help="Uso de disco por directorio", usage="du -sh ruta", area=A_PROC)
def du(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"d": ["-d", "--max-depth"]}, bools={"s": ["-s"], "h": ["-h"], "c": ["-c"], "a": ["-a"]}, cmd="du")
    targets = pos or ["."]
    out = []
    node = sess.store.get("Node", sess.host["node"], "", sess.host["cluster"]) if sess.host["type"] == "node" else None
    for t in targets:
        p = sess.path(t)
        if not sess.vfs.exists(p):
            raise Fail(f"du: cannot access '{t}': No such file or directory")
        size = sess.vfs.total_size(p)
        if node:
            big = node.get("x-sim", {}).get("big_files", {})
            size += sum(v for k, v in big.items() if k == p or k.startswith(p.rstrip("/") + "/")) * 1024 ** 3
            disk = node["x-sim"]["disk"]
            extra = {"/var/lib/containerd": disk["images_gb"], "/var/log/journal": disk["journal_gb"], "/var/log": disk["journal_gb"] + disk["logs_gb"],
                     "/var/lib": disk["images_gb"] + 1.2, "/var": disk["images_gb"] + disk["journal_gb"] + disk["logs_gb"] + 1.2}
            size += extra.get(p.rstrip("/"), 0) * 1024 ** 3
        out.append(f"{human_bytes(size) if o['h'] else size // 1024}\t{t}")
    return join(out)


@command("lsblk", help="Dispositivos de bloque", area=A_PROC)
def lsblk(sess, args, stdin):
    return join(["NAME    MAJ:MIN RM   SIZE RO TYPE MOUNTPOINTS", "sda       8:0    0   128G  0 disk", "├─sda1    8:1    0 127.9G  0 part /",
                 "└─sda15   8:15   0   106M  0 part /boot/efi", "sdb       8:16   0    16G  0 disk", "└─sdb1    8:17   0    16G  0 part /mnt"])


@command("blkid", help="UUID de dispositivos", area=A_PROC)
def blkid(sess, args, stdin):
    return '/dev/sda1: LABEL="cloudimg-rootfs" UUID="5f2c1d2a-8a1e-4a4b-9c0b-1f3d2b6a7e11" TYPE="ext4"\n/dev/sdb1: UUID="9e1b..." TYPE="ext4"'


@command("fdisk", help="Particiones (sólo -l)", area=A_PROC)
def fdisk(sess, args, stdin):
    need_root(sess, "fdisk: cannot open /dev/sda: Permission denied")
    if "-l" not in args:
        raise Fail("fdisk: (simulador) sólo se permite 'fdisk -l' (listar)")
    return "Disk /dev/sda: 128 GiB, 137438953472 bytes, 268435456 sectors\nDisk model: Virtual Disk\nDevice     Start       End   Sectors   Size Type\n/dev/sda1 227328 268435422 268208095 127.9G Linux filesystem"


@command("mount", "umount", help="Montajes", area=A_PROC)
def mount(sess, args, stdin):
    if args and args[0] not in ("-l", "-t"):
        need_root(sess, "mount: only root can do that")
        return ""
    return join(["/dev/sda1 on / type ext4 (rw,relatime,discard)", "tmpfs on /dev/shm type tmpfs (rw,nosuid,nodev)",
                 "/dev/sdb1 on /mnt type ext4 (rw,relatime)"])


@command("dmesg", help="Mensajes del kernel", usage="dmesg -T | grep -i oom", area=A_PROC)
def dmesg(sess, args, stdin):
    h = sess.host
    out = ["[    0.000000] Linux version 5.15.0-1061-azure (buildd@lcy02-amd64-020)", "[    1.204411] EXT4-fs (sda1): mounted filesystem with ordered data mode"]
    if h["type"] == "node":
        for p in sess.store.list("Pod", None, h["cluster"]):
            d = p.get("x-sim", {}).get("diag") or {}
            if p["spec"].get("nodeName") == h["node"] and d.get("last") == "OOMKilled":
                pid = random.randint(20000, 40000)
                lim = int((d.get("oom") or {}).get("limit", 256))
                out += [f"[{random.randint(100000, 900000)}.{random.randint(100000, 999999)}] {p['_name'].split('-')[1] if '-' in p['_name'] else 'app'} invoked oom-killer: gfp_mask=0xcc0(GFP_KERNEL), order=0, oom_score_adj=993",
                        f"[{random.randint(100000, 900000)}.{random.randint(100000, 999999)}] Memory cgroup out of memory: Killed process {pid} (app) total-vm:{lim * 1400}kB, anon-rss:{lim * 1024}kB, file-rss:0kB, shmem-rss:0kB, UID:65532 pgtables:1200kB oom_score_adj:993",
                        f"[{random.randint(100000, 900000)}.{random.randint(100000, 999999)}] oom_reaper: reaped process {pid} (app), now anon-rss:0kB"]
        node = sess.store.get("Node", h["node"], "", h["cluster"])
        if k8s.node_condition(node, "DiskPressure"):
            out.append("[812233.120011] EXT4-fs warning (device sda1): ext4_dx_add_entry: Directory index full!")
    elif h["type"] == "workstation" and not is_root(sess):
        raise Fail("dmesg: read kernel buffer failed: Operation not permitted")
    return join(out)


# ------------------------------------------------------------------ kill / nice / trazas
@command("kill", "killall", "pkill", help="Envía señales a procesos/jobs", usage="kill [-9] PID | kill %1", area=A_PROC)
def kill(sess, args, stdin):
    if not args:
        raise Fail("kill: usage: kill [-s sigspec | -n signum | -sigspec] pid | jobspec ... or kill -l [sigspec]")
    if args[0] == "-l":
        return " 1) SIGHUP\t 2) SIGINT\t 3) SIGQUIT\t 9) SIGKILL\t15) SIGTERM\t19) SIGSTOP"
    targets = [a for a in args if not a.startswith("-")]
    pfs = sess.state.get("port_forwards", [])
    out = []
    for t in targets:
        if t.startswith("%"):
            j = next((p for p in pfs if str(p["id"]) == t[1:]), None)
            if not j:
                raise Fail(f"bash: kill: {t}: no such job")
            pfs.remove(j)
            out.append(f"[{j['id']}]+  Terminated              kubectl port-forward {j['target']} {j['local']}:{j['remote']}")
            continue
        j = next((p for p in pfs if str(p["pid"]) == t or (not t.isdigit() and t in ("kubectl", "port-forward"))), None)
        if j:
            pfs.remove(j)
            continue
        if sess.host["type"] == "pod" and t == "1":
            from .kubectl import restart_container
            restart_container(sess, sess.host)
            sess.state["host_stack"].pop()
            sess.save()
            return "command terminated with exit code 137 (has matado el PID 1: el contenedor se reinicia)"
        procs = _proc_table(sess)
        if t.isdigit() and not any(str(p[0]) == t for p in procs):
            raise Fail(f"bash: kill: ({t}) - No such process")
        if not t.isdigit() and not any(t in p[4] for p in procs):
            raise Fail(f"{t}: no process found")
    sess.save()
    return join(out)


@command("nice", "renice", help="Prioridad de procesos", area=A_PROC)
def nice(sess, args, stdin):
    if args and args[0] in ("-n",) and int(args[1]) < 0:
        need_root(sess, "nice: cannot set niceness: Permission denied")
    return ""


@command("strace", "ltrace", help="Traza llamadas al sistema/librería", usage="strace -p PID", area=A_PROC)
def strace(sess, args, stdin):
    need_root(sess, "strace: attach: ptrace(PTRACE_SEIZE, 1): Operation not permitted")
    pid = args[args.index("-p") + 1] if "-p" in args else "1"
    return join([f"strace: Process {pid} attached", 'epoll_wait(4, [{events=EPOLLIN, data={u32=7, u64=7}}], 128, -1) = 1',
                 'accept4(3, {sa_family=AF_INET, sin_port=htons(51234), sin_addr=inet_addr("10.244.1.12")}, [16], SOCK_CLOEXEC) = 9',
                 'read(9, "GET /health HTTP/1.1\\r\\nHost: 10.244"..., 4096) = 112', 'write(9, "HTTP/1.1 200 OK\\r\\n"..., 128) = 128',
                 'connect(10, {sa_family=AF_INET, sin_port=htons(3306), sin_addr=inet_addr("10.0.12.40")}, 16) = -1 EINPROGRESS',
                 f"strace: Process {pid} detached"])


@command("perf", help="Profiler de Linux", usage="perf top | perf record -p PID", area=A_PROC)
def perf(sess, args, stdin):
    need_root(sess, "Error: Access to performance monitoring and observability operations is limited.")
    return join(["Samples: 12K of event 'cpu-clock', 4000 Hz", "Overhead  Shared Object      Symbol", "  18.21%  php-fpm            [.] execute_ex",
                 "   9.80%  libc.so.6          [.] __memmove_avx_unaligned_erms", "   7.12%  [kernel]           [k] _raw_spin_unlock_irqrestore",
                 "   5.44%  app                [.] runtime.mallocgc", "   4.01%  app                [.] encoding/json.(*decodeState).object"])


@command("swapon", help="Activa swap", area=A_PROC)
def swapon(sess, args, stdin):
    sess.__dict__["_cmdname"] = "swapon"
    try:
        return swapoff(sess, args, stdin)
    finally:
        sess.__dict__.pop("_cmdname", None)


@command("swapoff", help="Desactiva swap (necesario para el kubelet)", area=A_PROC)
def swapoff(sess, args, stdin):
    need_root(sess, "swapoff: Not superuser.")
    h = sess.host
    if h["type"] == "node":
        node = sess.store.get("Node", h["node"], "", h["cluster"])
        on = sess.__dict__.get("_cmdname") == "swapon" or (args and args[0] == "--on")
        node["x-sim"]["swap"] = bool(on)
        sess.store.put("Node", h["node"], node, "", h["cluster"])
        sess.vfs.write("/proc/swaps", "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n" +
                       ("/swapfile                               file\t\t4194300\t\t0\t\t-2\n" if on else ""))
    return ""


# ------------------------------------------------------------------ nohup / screen / watch / timeout
@command("nohup", help="Ejecuta inmune a hangups (salida a nohup.out)")
def nohup(sess, args, stdin):
    if not args:
        raise Fail("nohup: missing operand")
    from ..shell import Shell
    import shlex
    r = Shell(sess).capture(" ".join(shlex.quote(a) for a in args))
    sess.vfs.write(sess.path("nohup.out"), r.out + (r.err + "\n" if r.err else ""), append=True, owner=sess.file_owner())
    return Result("", "nohup: ignoring input and appending output to 'nohup.out'", r.rc)


@command("screen", "tmux", help="Multiplexores de terminal (simulados)")
def screen(sess, args, stdin):
    if args and args[0] in ("ls", "-ls", "list-sessions"):
        return "No Sockets found in /run/screen/S-user." if not args[0] == "list-sessions" else "no server running on /tmp/tmux-1000/default"
    return "(simulador) los multiplexores no están soportados; la sesión del simulador ya es persistente: sal y vuelve a entrar y todo seguirá igual"


@command("watch", help="Repite un comando (simulado: una ejecución)", usage="watch [-n 2] comando")
def watch(sess, args, stdin):
    pos, o, rest = parse_flags(args, values={"n": ["-n", "--interval"]}, bools={"d": ["-d"], "t": ["-t"]}, allow_unknown=True, cmd="watch")
    if not pos:
        raise Fail("Usage:\n watch [options] command")
    from ..shell import Shell
    import shlex
    line = " ".join(pos) if len(pos) > 1 else pos[0]
    r = Shell(sess).capture(line)
    hdr = f"Every {float(o['n'] or 2):.1f}s: {line}    {_hostname(sess)}: {now().strftime('%a %b %d %H:%M:%S %Y')}\n\n"
    return Result(hdr + r.out, r.err, r.rc)


@command("timeout", help="Ejecuta con límite de tiempo", usage="timeout 10s comando")
def timeout(sess, args, stdin):
    if len(args) < 2:
        raise Fail("timeout: missing operand")
    from ..shell import Shell
    import shlex
    r = Shell(sess).capture(" ".join(shlex.quote(a) for a in args[1:]), stdin)
    return Result(r.out, r.err, r.rc)


@command("time", help="Mide la duración de un comando")
def time_(sess, args, stdin):
    from ..shell import Shell
    import shlex
    r = Shell(sess).capture(" ".join(shlex.quote(a) for a in args), stdin)
    return Result(r.out, (r.err + "\n" if r.err else "") + f"\nreal\t0m0.{random.randint(100, 900)}s\nuser\t0m0.050s\nsys\t0m0.020s", r.rc)


@command("bash", "sh", "zsh", help="Ejecuta un script o comando (-c)", usage="bash script.sh | bash -c 'cmd'")
def bash(sess, args, stdin):
    if not args:
        if sess.host["type"] == "pod":
            return ""
        return "(ya estás en bash)"
    if args[0] == "-c":
        from ..shell import Shell
        r = Shell(sess).capture(args[1] if len(args) > 1 else "", stdin)
        return Result(r.out, r.err, r.rc)
    if args[0] in ("-x", "-e", "-ex"):
        args = args[1:]
    return run_script(sess, [sess.path(args[0])] + args[1:], stdin)


def run_script(sess, args, stdin, source=False):
    path = args[0]
    text = sess.vfs.read(path, "bash")
    from ..shell import Shell
    sh = Shell(sess)
    outs, errs, rc = [], [], 0
    saved = {f"{i}": sess.env.get(f"{i}") for i in range(1, 10)}
    for i, a in enumerate(args[1:], 1):
        sess.env[str(i)] = a
    try:
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            line = lines[i]
            while line.endswith("\\") and i + 1 < len(lines):
                i += 1
                line = line[:-1] + " " + lines[i].strip()
            i += 1
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith(("set ", "if ", "fi", "then", "else", "for ", "do", "done", "while ")):
                errs.append(f"(simulador) estructura de control no soportada en scripts: '{s}'")
                continue
            r = sh.capture(s)
            outs.append(r.out)
            if r.err:
                errs.append(r.err)
            rc = r.rc
    finally:
        for k, v in saved.items():
            if v is None:
                sess.env.pop(k, None)
            else:
                sess.env[k] = v
    return Result("".join(outs), "\n".join(errs), rc)


# ------------------------------------------------------------------ servicios
DEFAULT_SERVICES = {"workstation": {"docker": "active", "ssh": "active", "cron": "active", "containerd": "active", "nginx": "inactive"},
                    "node": {"kubelet": "active", "containerd": "active", "ssh": "active", "cron": "active"}}


def _services(sess):
    h = sess.host
    if h["type"] == "pod":
        raise Fail("System has not been booted with systemd as init system (PID 1). Can't operate.\nFailed to connect to bus: Host is down")
    key = sess.host_key()
    svcs = sess.state.setdefault("services", {}).setdefault(key, dict(DEFAULT_SERVICES["node" if h["type"] == "node" else "workstation"]))
    if h["type"] == "node":
        node = sess.store.get("Node", h["node"], "", h["cluster"])
        svcs["kubelet"] = node.get("x-sim", {}).get("kubelet", "active")
    return svcs


def _set_kubelet(sess, state):
    h = sess.host
    node = sess.store.get("Node", h["node"], "", h["cluster"])
    xs = node.setdefault("x-sim", {})
    if state == "active" and xs.get("swap"):
        xs["kubelet"] = "failed"
        sess.store.put("Node", h["node"], node, "", h["cluster"])
        raise Fail("Job for kubelet.service failed because the control process exited with error code.\n"
                   "See \"systemctl status kubelet.service\" and \"journalctl -xeu kubelet.service\" for details.")
    xs["kubelet"] = state
    if state == "active":
        k8s.set_node_condition(node, "Ready", "True", "KubeletReady", "kubelet is posting ready status")
        k8s.emit_event(sess.store, h["cluster"], "default", "Node", h["node"], "Normal", "NodeReady", f"Node {h['node']} status is now: NodeReady")
    else:
        k8s.set_node_condition(node, "Ready", "Unknown", "NodeStatusUnknown", "Kubelet stopped posting node status.")
        k8s.emit_event(sess.store, h["cluster"], "default", "Node", h["node"], "Normal", "NodeNotReady", f"Node {h['node']} status is now: NodeNotReady")
    sess.store.put("Node", h["node"], node, "", h["cluster"])
    sess.touch(h["cluster"])


@command("systemctl", help="Gestiona servicios systemd", usage="systemctl status|start|stop|restart|enable|is-active <svc> | list-units --failed", area=A_PKG)
def systemctl(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"failed": ["--failed"], "now": ["--now"], "no-pager": ["--no-pager"], "all": ["-a", "--all"], "l": ["-l"]},
                            values={"type": ["--type", "-t"], "state": ["--state"]}, cmd="systemctl")
    svcs = _services(sess)
    if not pos or pos[0] in ("list-units", "list-unit-files"):
        rows = [[f"{n}.service", "loaded", "active" if s == "active" else "failed" if s == "failed" else "inactive",
                 "running" if s == "active" else s if s == "failed" else "dead", n] for n, s in sorted(svcs.items())
                if not o["failed"] or s == "failed"]
        return table(["UNIT", "LOAD", "ACTIVE", "SUB", "DESCRIPTION"], rows, "  ") + f"\n\n{len(rows)} loaded units listed."
    if pos[0] == "daemon-reload":
        need_root(sess, "Failed to reload daemon: Access denied")
        return ""
    if len(pos) < 2:
        raise Fail(f"Too few arguments.")
    verb, unit = pos[0], pos[1].replace(".service", "")
    if unit not in svcs:
        if verb == "status":
            raise Fail(f"Unit {unit}.service could not be found.", 4)
        raise Fail(f"Failed to {verb} {unit}.service: Unit {unit}.service not found.", 5)
    st = svcs[unit]
    if verb == "status":
        icon = {"active": "●", "failed": "×", "inactive": "○"}[st]
        lines = [f"{icon} {unit}.service - {unit}", f"     Loaded: loaded (/lib/systemd/system/{unit}.service; enabled; vendor preset: enabled)",
                 f"     Active: {'active (running)' if st == 'active' else 'failed (Result: exit-code)' if st == 'failed' else 'inactive (dead)'} since {now().strftime('%a %Y-%m-%d %H:%M:%S')} UTC; 3min ago"]
        if st == "active":
            lines.append(f"   Main PID: {1342 if unit == 'kubelet' else 811} ({unit})")
        lines.append("")
        lines += _journal_lines(sess, unit, 5)
        return Result(join(lines), "", 0 if st == "active" else 3)
    if verb == "is-active":
        return Result(st + "\n" if st != "inactive" else "inactive\n", "", 0 if st == "active" else 3)
    if verb == "is-enabled":
        return "enabled"
    if verb in ("start", "stop", "restart", "reload", "enable", "disable"):
        need_root(sess, f"Failed to {verb} {unit}.service: Access denied\nSee system logs and 'systemctl status {unit}.service' for details.")
        new = {"start": "active", "restart": "active", "reload": st, "stop": "inactive", "enable": st, "disable": st}[verb]
        if o["now"] and verb == "enable":
            new = "active"
        if unit == "kubelet" and sess.host["type"] == "node":
            _set_kubelet(sess, new)
        svcs[unit] = new
        sess.save()
        return ""
    raise Fail(f'Unknown command verb {verb}.')


@command("service", help="Interfaz SysV para servicios", usage="service <svc> status|start|stop|restart", area=A_PKG)
def service(sess, args, stdin):
    if len(args) == 1 and args[0] == "--status-all":
        return join(f" [ {'+' if s == 'active' else '-'} ]  {n}" for n, s in sorted(_services(sess).items()))
    if len(args) < 2:
        raise Fail("Usage: service < option > | --status-all | [ service_name [ command | --full-restart ] ]")
    return systemctl(sess, [args[1], args[0]], stdin)


def _journal_lines(sess, unit, n=20):
    h = sess.host
    ts = now().strftime("%b %d %H:%M:%S")
    host = _hostname(sess)
    if unit == "kubelet" and h["type"] == "node":
        node = sess.store.get("Node", h["node"], "", h["cluster"])
        xs = node.get("x-sim", {})
        if xs.get("kubelet") == "failed":
            msg = ["E1214 command failed: running with swap on is not supported, please disable swap or set --fail-swap-on flag to false. /proc/swaps contained: [Filename Type Size Used Priority /swapfile file 4194300 0 -2]"] if xs.get("swap") \
                else ["E1214 failed to run Kubelet: unable to load bootstrap kubeconfig"]
            return [f"{ts} {host} kubelet[1342]: {m}" for m in msg] + [f"{ts} {host} systemd[1]: kubelet.service: Main process exited, code=exited, status=1/FAILURE",
                                                                         f"{ts} {host} systemd[1]: kubelet.service: Failed with result 'exit-code'."]
        lines = [f"{ts} {host} kubelet[1342]: I1214 kubelet_node_status.go:73] \"Successfully registered node\" node=\"{h['node']}\""]
        if k8s.node_condition(node, "DiskPressure"):
            lines += [f"{ts} {host} kubelet[1342]: W1214 eviction_manager.go:366] \"Eviction manager: attempting to reclaim\" resourceName=\"ephemeral-storage\"",
                      f"{ts} {host} kubelet[1342]: I1214 eviction_manager.go:396] \"Eviction manager: must evict pod(s) to reclaim\" resourceName=\"ephemeral-storage\"",
                      f"{ts} {host} kubelet[1342]: I1214 image_gc_manager.go:338] \"Disk usage on image filesystem is over the high threshold, trying to free bytes down to the low threshold\" usage=93 highThreshold=85"]
        for p in sess.store.list("Pod", None, h["cluster"]):
            d = (p.get("x-sim") or {}).get("diag") or {}
            if p["spec"].get("nodeName") == h["node"] and d.get("state") == "crash":
                lines.append(f"{ts} {host} kubelet[1342]: E1214 pod_workers.go:1298] \"Error syncing pod, skipping\" err=\"failed to \\\"StartContainer\\\" for \\\"{p['spec']['containers'][0]['name']}\\\" with CrashLoopBackOff\" pod=\"{p['_ns']}/{p['_name']}\"")
        return lines[-n:]
    if unit == "containerd":
        return [f"{ts} {host} containerd[702]: time=\"{now_iso()}\" level=info msg=\"ImageCreate event name:\\\"registry.tienda.io/php-api:1.8.2\\\"\""]
    return [f"{ts} {host} systemd[1]: Started {unit}.service."]


@command("journalctl", help="Logs de systemd", usage="journalctl -u kubelet -n 50 --no-pager | --disk-usage | --vacuum-size=200M", area=A_PKG)
def journalctl(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"u": ["-u", "--unit"], "n": ["-n", "--lines"], "since": ["--since"], "p": ["-p", "--priority"],
                                          "vacuum-size": ["--vacuum-size"], "vacuum-time": ["--vacuum-time"], "o": ["-o", "--output"]},
                            bools={"f": ["-f", "--follow"], "x": ["-x"], "e": ["-e"], "no-pager": ["--no-pager"], "k": ["-k", "--dmesg"],
                                   "disk-usage": ["--disk-usage"], "b": ["-b"], "r": ["-r"], "xe": ["-xe"], "xeu": ["-xeu"]}, cmd="journalctl")
    h = sess.host
    if h["type"] == "pod":
        raise Fail("No journal files were found.")
    if o["disk-usage"]:
        gb = 1.6
        if h["type"] == "node":
            gb = sess.store.get("Node", h["node"], "", h["cluster"])["x-sim"]["disk"]["journal_gb"]
        return f"Archived and active journals take up {gb:.1f}G in the file system."
    if o["vacuum-size"] or o["vacuum-time"]:
        need_root(sess, "Failed to open /var/log/journal: Permission denied")
        if h["type"] == "node":
            node = sess.store.get("Node", h["node"], "", h["cluster"])
            before = node["x-sim"]["disk"]["journal_gb"]
            node["x-sim"]["disk"]["journal_gb"] = 0.2 if o["vacuum-size"] else min(before, 0.4)
            sess.store.put("Node", h["node"], node, "", h["cluster"])
            node_disk_changed(sess, h["cluster"], h["node"])
            freed = max(0, before - node["x-sim"]["disk"]["journal_gb"])
            return f"Vacuuming done, freed {freed:.1f}G of archived journals from /var/log/journal/{k8s.short_hash(h['node'], 32)}."
        return "Vacuuming done, freed 1.2G of archived journals from /var/log/journal."
    unit = (o["u"] or "").replace(".service", "")
    if not unit and pos and pos[0].startswith("_SYSTEMD_UNIT="):
        unit = pos[0].split("=", 1)[1].replace(".service", "")
    if unit and unit not in _services(sess):
        return "-- No entries --"
    n = int(o["n"] or 20)
    if o["k"]:
        return dmesg(sess, [], stdin)
    lines = _journal_lines(sess, unit or "kubelet" if h["type"] == "node" else unit or "ssh", n)
    if o["f"]:
        lines.append("(simulador: -f no se queda escuchando)")
    return join(lines)


# ------------------------------------------------------------------ paquetes
KNOWN_PKGS = {"curl", "wget", "jq", "yq", "htop", "vim", "nano", "git", "make", "netcat-openbsd", "nmap", "tcpdump", "dnsutils", "mtr",
              "traceroute", "postgresql-client", "mysql-client", "redis-tools", "unzip", "zip", "tree", "strace", "ltrace", "sysstat",
              "apache2-utils", "gnupg", "openssl", "ca-certificates", "python3", "python3-pip", "nginx", "docker.io", "kubectl", "helm",
              "azure-cli", "google-cloud-cli", "golang", "php8.3-cli", "composer", "nodejs", "npm", "bind9-dnsutils", "iputils-ping", "net-tools", "iproute2"}


def _installed(sess):
    return sess.state.setdefault("packages", {}).setdefault(sess.host_key(), ["curl", "git", "vim", "openssl", "ca-certificates", "python3", "iproute2",
                                                                                "jq", "make", "docker.io", "kubectl"])


@command("apt", "apt-get", "dnf", "yum", "snap", help="Gestor de paquetes", usage="sudo apt install -y paquete", area=A_PKG)
def apt(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"y": ["-y", "--yes", "--assume-yes"], "q": ["-q", "-qq"], "installed": ["--installed"],
                                         "no-install-recommends": ["--no-install-recommends"], "classic": ["--classic"]}, cmd="apt")
    if not pos:
        raise Fail("apt 2.4.12 (amd64)\nUsage: apt [options] command")
    verb, pkgs = pos[0], pos[1:]
    inst = _installed(sess)
    if verb in ("list",) and o["installed"]:
        return "Listing... Done\n" + join(f"{p}/jammy,now 1.0 amd64 [installed]" for p in sorted(inst))
    if verb in ("search",):
        return join(f"{p}/jammy 1.0 amd64" for p in sorted(KNOWN_PKGS) if pkgs and pkgs[0] in p)
    if verb in ("show", "info", "policy"):
        if not pkgs or pkgs[0] not in KNOWN_PKGS:
            raise Fail(f"N: Unable to locate package {pkgs[0] if pkgs else ''}", 100)
        return f"Package: {pkgs[0]}\nVersion: 1.0\nInstalled: {'yes' if pkgs[0] in inst else 'no'}"
    if verb in ("install", "remove", "purge", "update", "upgrade", "autoremove", "refresh", "makecache"):
        need_root(sess, "E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)\n"
                        "E: Unable to acquire the dpkg frontend lock (/var/lib/dpkg/lock-frontend), are you root?")
        if verb in ("update", "makecache", "refresh"):
            return "Hit:1 http://azure.archive.ubuntu.com/ubuntu jammy InRelease\nReading package lists... Done\nAll packages are up to date."
        if verb in ("upgrade",):
            return "Reading package lists... Done\nCalculating upgrade... Done\n0 upgraded, 0 newly installed, 0 to remove and 0 not upgraded."
        if not pkgs and verb not in ("autoremove",):
            raise Fail("E: No packages specified", 100)
        out = ["Reading package lists... Done", "Building dependency tree... Done"]
        for p in pkgs:
            if p not in KNOWN_PKGS:
                raise Fail(f"E: Unable to locate package {p}", 100)
            if verb == "install":
                if p in inst:
                    out.append(f"{p} is already the newest version.")
                else:
                    if not o["y"] and sess.interactive:
                        ans = sess.readline("Do you want to continue? [Y/n] ")
                        if ans.strip().lower() not in ("", "y", "s", "yes", "si"):
                            return "Abort."
                    inst.append(p)
                    out += [f"Setting up {p} (1.0) ..."]
            elif verb in ("remove", "purge"):
                if p not in inst:
                    out.append(f"Package '{p}' is not installed, so not removed")
                else:
                    inst.remove(p)
                    out.append(f"Removing {p} (1.0) ...")
        sess.save()
        return join(out)
    raise Fail(f"E: Invalid operation {verb}", 100)


@command("dpkg", "rpm", help="Consulta paquetes instalados", usage="dpkg -l | dpkg -l | grep curl", area=A_PKG)
def dpkg(sess, args, stdin):
    inst = _installed(sess)
    if args and args[0] in ("-l", "-qa", "--list"):
        return join(f"ii  {p:<30} 1.0          amd64        {p}" for p in sorted(inst))
    if args and args[0] in ("-s", "-q"):
        p = args[1] if len(args) > 1 else ""
        if p in inst:
            return f"Package: {p}\nStatus: install ok installed"
        raise Fail(f"dpkg-query: package '{p}' is not installed and no information is available", 1)
    if args and args[0] == "-i":
        need_root(sess, "dpkg: error: requested operation requires superuser privilege")
        return "Selecting previously unselected package."
    raise Fail("dpkg: error: need an action option")
