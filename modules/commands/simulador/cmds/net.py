"""Red y diagnóstico: resolución DNS simulada, conectividad TCP/HTTP coherente con el clúster."""
import hashlib
import json
import random
import re
import urllib.parse

from . import command
from .. import k8s
from ..util import Fail, Result, parse_flags, table, now, b64e, sha
from .linux import join

A_NET = "Redes y diagnóstico"
A_SEC = "Seguridad y utilidades"

PUBLIC = {"google.com": "142.250.184.14", "github.com": "140.82.121.4", "registry.tienda.io": "20.50.2.10",
          "api.github.com": "140.82.121.6", "login.microsoftonline.com": "20.190.159.0", "deb.debian.org": "151.101.134.132",
          "pkg.go.dev": "34.149.140.181", "repo.packagist.org": "54.36.53.46", "registry.npmjs.org": "104.16.2.35",
          "hub.docker.com": "44.207.95.11", "1.1.1.1": "1.1.1.1", "8.8.8.8": "8.8.8.8"}
ENV_BY_HOST = {"dev.tienda.example.com": "dev", "pre.tienda.example.com": "pre", "tienda.example.com": "prod"}


def ingress_lookup(sess, host):
    """host público -> (cluster, ingress) si existe."""
    for env_host, env in ENV_BY_HOST.items():
        if host.endswith("." + env_host) or host == env_host:
            cluster = f"aks-{env}"
            for ing in sess.store.list("Ingress", None, cluster):
                for rule in ing["spec"].get("rules", []):
                    if rule.get("host") == host:
                        return cluster, ing
    return None, None


def lb_ip(sess, cluster):
    svc = sess.store.get("Service", "ingress-nginx-controller", "ingress-nginx", cluster)
    try:
        return svc["status"]["loadBalancer"]["ingress"][0]["ip"]
    except (TypeError, KeyError, IndexError):
        return "20.0.0.1"


def coredns_ok(sess, cluster):
    d = sess.store.get("Deployment", "coredns", "kube-system", cluster)
    return bool(d and d.get("status", {}).get("readyReplicas", 0) > 0)


def parse_svc_dns(host, default_ns):
    """svc | svc.ns | svc.ns.svc | svc.ns.svc.cluster.local | pod-0.svc.ns..."""
    h = host.rstrip(".")
    if h.endswith(".svc.cluster.local"):
        h = h[: -len(".svc.cluster.local")]
    elif h.endswith(".svc"):
        h = h[:-4]
    parts = h.split(".")
    if len(parts) == 1:
        return None, parts[0], default_ns
    if len(parts) == 2:
        return None, parts[0], parts[1]
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    return None, None, None


def resolve(sess, host):
    """Devuelve dict con ip y destino o lanza Fail."""
    h = sess.host
    if host in ("localhost", "127.0.0.1", "::1"):
        return {"kind": "local", "ip": "127.0.0.1"}
    if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", host):
        return {"kind": "ip", "ip": host}
    cluster, ing = ingress_lookup(sess, host)
    if ing:
        return {"kind": "ingress", "ip": lb_ip(sess, cluster), "cluster": cluster, "ingress": ing, "host": host}
    if host in PUBLIC:
        return {"kind": "public", "ip": PUBLIC[host]}
    if h["type"] == "pod":
        cluster = h["cluster"]
        if not coredns_ok(sess, cluster):
            raise Fail(f";; connection timed out; no servers could be reached (CoreDNS sin réplicas listas en kube-system)")
        pod_name, svc, ns = parse_svc_dns(host, h["ns"])
        if svc:
            s = sess.store.get("Service", svc, ns, cluster)
            if s:
                return {"kind": "svc", "ip": s["spec"].get("clusterIP", "10.0.0.10"), "cluster": cluster, "ns": ns, "svc": s, "pod_name": pod_name}
        raise Fail(f"Could not resolve host: {host} (NXDOMAIN en la DNS del clúster)")
    if h["type"] == "node" and (".svc" in host or "." not in host):
        raise Fail(f"Could not resolve host: {host} (los nodos no usan la DNS interna del clúster)")
    if host.endswith(".local") or ".svc" in host or host.count(".") <= 1 and host not in PUBLIC:
        raise Fail(f"Could not resolve host: {host}\n(pista: los nombres *.svc.cluster.local sólo se resuelven DENTRO del clúster: "
                   f"usa 'kubectl exec' o 'kubectl port-forward')")
    raise Fail(f"Could not resolve host: {host}")


def connect(sess, host, port):
    """Comprueba conectividad TCP; devuelve destino lógico."""
    r = resolve(sess, host)
    h = sess.host
    port = int(port)
    if r["kind"] == "local":
        if h["type"] == "workstation":
            pf = next((p for p in sess.state.get("port_forwards", []) if int(p["local"]) == port), None)
            if not pf:
                raise Fail(f"Failed to connect to {host} port {port} after 0 ms: Connection refused (¿falta un 'kubectl port-forward'?)", 7)
            cluster, ns, target = pf["ctx"], pf["ns"], pf["target"]
            kind, name = target.split("/", 1)
            if kind in ("svc", "service"):
                s = sess.store.get("Service", name, ns, cluster)
                if not s:
                    raise Fail(f"Connection refused (el Service {ns}/{name} ya no existe; el port-forward murió)", 7)
                ok, why = k8s.service_ready(sess.store, cluster, ns, name)
                if not ok:
                    raise Fail(f"E1214 portforward.go:409] an error occurred forwarding {port} -> {pf['remote']}: error forwarding port {pf['remote']} to pod: {why}\nConnection reset by peer", 56)
                return {"kind": "svc", "cluster": cluster, "ns": ns, "svc": s, "port": int(pf["remote"])}
            pod = sess.store.get("Pod", name, ns, cluster)
            if not pod or not k8s.pod_is_ready(pod):
                raise Fail(f"error: lost connection to pod {name}\nConnection refused", 7)
            return {"kind": "pod", "cluster": cluster, "ns": ns, "pod": pod, "port": int(pf["remote"])}
        if h["type"] == "pod":
            pod = sess.store.get("Pod", h["pod"], h["ns"], h["cluster"])
            ports = [p.get("containerPort") for p in pod["spec"]["containers"][0].get("ports", [])]
            if port not in ports:
                raise Fail(f"connect to {host} port {port} (tcp) failed: Connection refused", 7)
            return {"kind": "pod", "cluster": h["cluster"], "ns": h["ns"], "pod": pod, "port": port}
        if h["type"] == "node":
            if port in (10250, 22, 10256):
                return {"kind": "node", "port": port}
            raise Fail(f"connect to {host} port {port} (tcp) failed: Connection refused", 7)
    if r["kind"] == "svc":
        s = r["svc"]
        ports = [p["port"] for p in s["spec"]["ports"]]
        if port not in ports:
            raise Fail(f"connect to {host} port {port} (tcp) timed out: el Service {r['ns']}/{s['metadata']['name']} expone {ports}", 28)
        ok, why = k8s.service_ready(sess.store, r["cluster"], r["ns"], s["metadata"]["name"])
        if not ok:
            raise Fail(f"connect to {host} port {port} (tcp) failed: Connection refused ({why})", 7)
        return {"kind": "svc", "cluster": r["cluster"], "ns": r["ns"], "svc": s, "port": port}
    if r["kind"] == "ingress":
        if port not in (80, 443):
            raise Fail(f"connect to {host} port {port} (tcp) timed out", 28)
        return {"kind": "ingress", "cluster": r["cluster"], "ingress": r["ingress"], "host": host, "port": port}
    if r["kind"] == "public":
        if port in (80, 443, 22):
            return {"kind": "public", "host": host, "port": port}
        raise Fail(f"connect to {host} port {port} (tcp) timed out", 28)
    # IP literal
    ip = r["ip"]
    if h["type"] == "workstation" and (ip.startswith("10.0.") or ip.startswith("10.244.")):
        raise Fail(f"connect to {ip} port {port} (tcp) timed out (las IPs de Services/Pods no son enrutables fuera del clúster)", 28)
    return {"kind": "ip", "ip": ip, "port": port}


# ------------------------------------------------------------------ DNS
@command("dig", help="Consulta DNS", usage="dig [+short] host [A|AAAA|MX|TXT]", area=A_NET)
def dig(sess, args, stdin):
    short = "+short" in args
    names = [a for a in args if not a.startswith("+") and not a.startswith("@") and a.upper() not in ("A", "AAAA", "MX", "TXT", "CNAME", "NS")]
    if not names:
        return "; <<>> DiG 9.18.18 <<>>\n;; global options: +cmd\n;; ANSWER SECTION:\n.  518400 IN NS a.root-servers.net."
    host = names[0]
    try:
        r = resolve(sess, host)
    except Fail as e:
        if "timed out" in e.msg:
            raise
        if short:
            return ""
        return f"; <<>> DiG 9.18.18 <<>> {host}\n;; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: {random.randint(1000, 65000)}\n;; QUESTION SECTION:\n;{host}.\t\tIN\tA"
    ip = r["ip"]
    fqdn = host
    if r["kind"] == "svc":
        fqdn = f"{r['svc']['metadata']['name']}.{r['ns']}.svc.cluster.local"
    if short:
        return ip
    server = "10.0.0.10#53(10.0.0.10)" if sess.host["type"] == "pod" else "127.0.0.53#53(127.0.0.53)"
    return join([f"; <<>> DiG 9.18.18 <<>> {host}", ";; global options: +cmd", f";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: {random.randint(1000, 65000)}",
                 "", ";; ANSWER SECTION:", f"{fqdn}.\t30\tIN\tA\t{ip}", "", f";; Query time: {random.randint(1, 12)} msec", f";; SERVER: {server} (UDP)"])


@command("nslookup", "host", help="Consulta DNS", usage="nslookup host", area=A_NET)
def nslookup(sess, args, stdin):
    names = [a for a in args if not a.startswith("-")]
    if not names:
        raise Fail("Usage: nslookup [-opt ...] host")
    host = names[0]
    r = resolve(sess, host)
    fqdn = f"{r['svc']['metadata']['name']}.{r['ns']}.svc.cluster.local" if r["kind"] == "svc" else host
    server = "10.0.0.10" if sess.host["type"] == "pod" else "127.0.0.53"
    return join([f"Server:\t\t{server}", f"Address:\t{server}#53", "", f"Name:\t{fqdn}", f"Address: {r['ip']}"])


# ------------------------------------------------------------------ ping / traceroute
@command("ping", help="ICMP echo", usage="ping -c 3 host", area=A_NET)
def ping(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"c": ["-c"], "W": ["-W"], "i": ["-i"], "w": ["-w"]}, bools={"q": ["-q"]}, cmd="ping")
    if not pos:
        raise Fail("ping: usage error: Destination address required", 2)
    host = pos[0]
    try:
        r = resolve(sess, host)
    except Fail:
        raise Fail(f"ping: {host}: Name or service not known", 2)
    n = int(o["c"] or 4)
    ip = r["ip"]
    lines = [f"PING {host} ({ip}) 56(84) bytes of data."]
    unreachable = r["kind"] == "svc" or (sess.host["type"] == "workstation" and (ip.startswith("10.0.") or ip.startswith("10.244.")))
    if unreachable:
        lines += ["", f"--- {host} ping statistics ---", f"{n} packets transmitted, 0 received, 100% packet loss, time {n * 1000}ms"]
        if r["kind"] == "svc":
            lines.append("(pista: las ClusterIP son virtuales (kube-proxy/iptables) y no responden a ICMP; prueba TCP: nc -zv host puerto o curl)")
        return Result(join(lines), "", 1)
    times = [round(random.uniform(0.3, 2.0) if ip.startswith("10.") else random.uniform(8, 30), 2) for _ in range(n)]
    for i, t in enumerate(times, 1):
        lines.append(f"64 bytes from {ip}: icmp_seq={i} ttl=57 time={t} ms")
    lines += ["", f"--- {host} ping statistics ---", f"{n} packets transmitted, {n} received, 0% packet loss, time {n * 1001}ms",
              f"rtt min/avg/max/mdev = {min(times)}/{sum(times) / n:.3f}/{max(times)}/0.211 ms"]
    return join(lines)


@command("traceroute", "tracepath", "mtr", help="Ruta de red", usage="traceroute host", area=A_NET)
def traceroute(sess, args, stdin):
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        raise Fail("Usage: traceroute [ -46dFITnreAUDV ] host")
    r = resolve(sess, pos[0])
    hops = ["10.10.0.1", "100.64.12.1", "62.42.0.1", "195.66.224.1", r["ip"]]
    return join([f"traceroute to {pos[0]} ({r['ip']}), 30 hops max, 60 byte packets"] +
                [f" {i}  {h} ({h})  {random.uniform(0.5, 25):.3f} ms  {random.uniform(0.5, 25):.3f} ms" for i, h in enumerate(hops, 1)])


# ------------------------------------------------------------------ nc / telnet / nmap
@command("nc", "netcat", "telnet", help="Prueba conexión TCP", usage="nc -zv host puerto", area=A_NET)
def nc(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"w": ["-w"]}, bools={"z": ["-z"], "v": ["-v"], "u": ["-u"], "l": ["-l"], "n": ["-n"], "zv": ["-zv", "-vz"]}, cmd="nc")
    if o["l"]:
        return "(simulador) nc -l no está soportado: no se pueden abrir puertos de escucha"
    if len(pos) < 2:
        raise Fail("usage: nc [-46CDdFhklNnrStUuvZz] [destination] [port]")
    host, port = pos[0], pos[1]
    try:
        connect(sess, host, port)
    except Fail as e:
        msg = e.msg.split("\n")[0]
        raise Fail(f"nc: connect to {host} port {port} (tcp) failed: {msg.split(': ', 1)[-1] if 'failed' in msg or 'timed' in msg else msg}", 1)
    return Result("", f"Connection to {host} ({resolve(sess, host)['ip']}) {port} port [tcp/*] succeeded!", 0)


@command("nmap", help="Escaneo de puertos", usage="nmap -p 80,443 host", area=A_NET)
def nmap(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"p": ["-p"]}, bools={"sV": ["-sV"], "Pn": ["-Pn"], "sT": ["-sT"]}, cmd="nmap")
    if not pos:
        raise Fail("Nmap 7.80: no target specified")
    host = pos[0]
    ports = [int(x) for x in (o["p"] or "22,80,443,3306,5672,6379,8080,9090,27017").split(",")]
    rows = []
    for p in ports:
        try:
            connect(sess, host, p)
            rows.append([f"{p}/tcp", "open", {22: "ssh", 80: "http", 443: "https", 3306: "mysql", 6379: "redis", 5672: "amqp", 27017: "mongod"}.get(p, "unknown")])
        except Fail:
            rows.append([f"{p}/tcp", "filtered", "unknown"])
    r = resolve(sess, host)
    return f"Starting Nmap 7.80\nNmap scan report for {host} ({r['ip']})\nHost is up (0.0012s latency).\n" + table(["PORT", "STATE", "SERVICE"], rows, " ")


# ------------------------------------------------------------------ curl / wget
def parse_url(url):
    if "://" not in url:
        url = "http://" + url
    u = urllib.parse.urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    return u.scheme, u.hostname, port, (u.path or "/") + (("?" + u.query) if u.query else "")


def http_request(sess, method, url, headers=None, data=None, auth=None, insecure=False):
    """Devuelve (status, headers, body, ttotal)."""
    from .. import httpsim
    scheme, host, port, path = parse_url(url)
    if not host:
        raise Fail(f"curl: (3) URL using bad/illegal format or missing URL", 3)
    target = connect(sess, host, port)
    return httpsim.handle(sess, target, scheme, host, port, method, path, headers or {}, data, auth)


@command("curl", help="Cliente HTTP", usage="curl [-sSvIiLfk] [-X M] [-H h] [-d datos] [-u u:p] [-o f] [-w fmt] URL", area=A_NET)
def curl(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"X": ["-X", "--request"], "d": ["-d", "--data", "--data-raw", "--data-binary"], "u": ["-u", "--user"],
                                          "o": ["-o", "--output"], "w": ["-w", "--write-out"], "m": ["-m", "--max-time"],
                                          "connect-timeout": ["--connect-timeout"], "A": ["-A", "--user-agent"], "resolve": ["--resolve"],
                                          "cacert": ["--cacert"], "retry": ["--retry"]},
                            multi={"H": ["-H", "--header"]},
                            bools={"s": ["-s", "--silent"], "S": ["-S", "--show-error"], "v": ["-v", "--verbose"], "I": ["-I", "--head"],
                                   "i": ["-i", "--include"], "L": ["-L", "--location"], "f": ["-f", "--fail"], "k": ["-k", "--insecure"],
                                   "O": ["-O"], "sS": ["-sS"], "fsSL": ["-fsSL"], "sSL": ["-sSL"], "sL": ["-sL"], "sf": ["-sf"]}, cmd="curl")
    for combo in ("sS", "fsSL", "sSL", "sL", "sf"):
        if o[combo]:
            for ch in combo:
                if ch in o:
                    o[ch] = True
    if not pos:
        raise Fail("curl: try 'curl --help' or 'curl --manual' for more information", 2)
    url = pos[0]
    headers = {}
    for h in o["H"]:
        k, _, v = h.partition(":")
        headers[k.strip().lower()] = v.strip()
    method = o["X"] or ("HEAD" if o["I"] else "POST" if o["d"] else "GET")
    data = o["d"]
    if data and data.startswith("@"):
        data = sess.vfs.read(sess.path(data[1:]), "curl")
    hops = 0
    verbose = []
    while True:
        try:
            status, rh, body, ttotal = http_request(sess, method, url, headers, data, o["u"], o["k"])
        except Fail as e:
            msg = e.msg
            code = e.rc if e.rc in (6, 7, 28, 35, 56, 3) else 7
            if "resolve" in msg:
                code = 6
            if o["s"] and not o["S"]:
                return Result("", "", code)
            raise Fail(f"curl: ({code}) {msg}", code)
        if o["v"]:
            sch, host, port, path = parse_url(url)
            verbose += [f"*   Trying {resolve(sess, host)['ip']}:{port}...", f"* Connected to {host} port {port}",
                        f"> {method} {path} HTTP/1.1", f"> Host: {host}", "> User-Agent: curl/7.81.0", ">", f"< HTTP/1.1 {status}"] + \
                       [f"< {k}: {v}" for k, v in rh.items()] + ["<"]
        if o["L"] and status in (301, 302, 307, 308) and "location" in rh and hops < 5:
            url = rh["location"]
            hops += 1
            continue
        break
    head = f"HTTP/1.1 {status} {_reason(status)}\n" + "".join(f"{k}: {v}\n" for k, v in rh.items()) + "\n"
    out = ""
    if o["I"]:
        out = head
    else:
        out = (head if o["i"] else "") + body
    if o["o"]:
        if o["o"] != "/dev/null":
            sess.vfs.write(sess.path(o["o"]), body, owner=sess.file_owner())
        out = head if o["I"] else ""
        if not o["s"]:
            verbose.append(f"  % Total    % Received   Time\n100  {len(body)}  100  {len(body)}    0:00:00")
    if o["w"]:
        w = o["w"].replace("%{http_code}", str(status)).replace("%{time_total}", f"{ttotal:.6f}").replace("%{time_connect}", f"{ttotal / 8:.6f}") \
            .replace("%{time_starttransfer}", f"{ttotal * 0.9:.6f}").replace("%{size_download}", str(len(body))).replace("%{url_effective}", url) \
            .replace("\\n", "\n")
        out += w
    err = "\n".join(verbose)
    if o["f"] and status >= 400:
        return Result("", (err + "\n" if err else "") + ("" if o["s"] and not o["S"] else f"curl: (22) The requested URL returned error: {status}"), 22)
    return Result(out, err, 0)


def _reason(status):
    return {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently", 302: "Found", 308: "Permanent Redirect",
            400: "Bad Request", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed",
            500: "Internal Server Error", 502: "Bad Gateway", 503: "Service Unavailable", 504: "Gateway Timeout"}.get(status, "")


@command("wget", help="Descarga HTTP", usage="wget [-qO-] URL", area=A_NET)
def wget(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"O": ["-O", "--output-document"], "T": ["-T", "--timeout"], "header": ["--header"]},
                            bools={"q": ["-q", "--quiet"], "S": ["-S"], "spider": ["--spider"], "qO-": ["-qO-"]}, cmd="wget")
    if o["qO-"]:
        o["q"], o["O"] = True, "-"
    if not pos:
        raise Fail("wget: missing URL")
    url = pos[0]
    try:
        status, rh, body, _ = http_request(sess, "GET", url)
    except Fail as e:
        raise Fail(f"wget: unable to resolve host address" if "resolve" in e.msg else f"failed: {e.msg.splitlines()[0]}", 4)
    if status >= 400:
        raise Fail(f"ERROR {status}: {_reason(status)}.", 8)
    if o["spider"]:
        return Result("", f"Remote file exists.", 0)
    if o["O"] == "-":
        return Result(body, "" if o["q"] else f"HTTP request sent, awaiting response... {status} {_reason(status)}", 0)
    name = o["O"] or (urllib.parse.urlsplit(url if "://" in url else "http://" + url).path.rsplit("/", 1)[-1] or "index.html")
    sess.vfs.write(sess.path(name), body, owner=sess.file_owner())
    return Result("", "" if o["q"] else f"HTTP request sent, awaiting response... {status} {_reason(status)}\nSaving to: '{name}'\n\n'{name}' saved [{len(body)}]", 0)


# ------------------------------------------------------------------ interfaces / sockets
def _ip_info(sess):
    h = sess.host
    from .system import _host_ip
    if h["type"] == "workstation":
        return "eth0", "10.10.0.20/24", "10.10.0.1"
    if h["type"] == "node":
        return "eth0", _host_ip(sess) + "/16", "10.224.0.1"
    return "eth0", _host_ip(sess) + "/32", "169.254.1.1"


@command("ip", help="Interfaces y rutas", usage="ip a | ip r | ip link", area=A_NET)
def ip(sess, args, stdin):
    dev, addr, gw = _ip_info(sess)
    sub = args[0] if args else "a"
    if sub in ("a", "addr", "address"):
        lines = ["1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN", "    inet 127.0.0.1/8 scope host lo",
                 f"2: {dev}: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc mq state UP", f"    link/ether 00:0d:3a:{random.randint(10, 99)}:5b:1c brd ff:ff:ff:ff:ff:ff",
                 f"    inet {addr} brd 10.255.255.255 scope global {dev}"]
        if sess.host["type"] == "workstation":
            lines += ["3: docker0: <NO-CARRIER,BROADCAST,MULTICAST,UP> mtu 1500 state DOWN", "    inet 172.17.0.1/16 brd 172.17.255.255 scope global docker0"]
        return join(lines)
    if sub in ("r", "route"):
        return join([f"default via {gw} dev {dev} proto dhcp metric 100", f"{addr.rsplit('.', 1)[0]}.0/24 dev {dev} proto kernel scope link"])
    if sub == "link":
        return join(["1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536", f"2: {dev}: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 state UP"])
    raise Fail(f'Object "{sub}" is unknown, try "ip help".')


@command("ifconfig", help="Interfaces (net-tools)", area=A_NET)
def ifconfig(sess, args, stdin):
    dev, addr, _ = _ip_info(sess)
    return join([f"{dev}: flags=4163<UP,BROADCAST,RUNNING,MULTICAST>  mtu 1500", f"        inet {addr.split('/')[0]}  netmask 255.255.255.0",
                 "        RX packets 1203344  bytes 912334411 (912.3 MB)", "        TX packets 803112  bytes 120334411 (120.3 MB)", "",
                 "lo: flags=73<UP,LOOPBACK,RUNNING>  mtu 65536", "        inet 127.0.0.1  netmask 255.0.0.0"])


@command("route", help="Tabla de rutas (net-tools)", area=A_NET)
def route(sess, args, stdin):
    dev, addr, gw = _ip_info(sess)
    return table(["Destination", "Gateway", "Genmask", "Flags", "Metric", "Ref", "Use", "Iface"],
                 [["0.0.0.0", gw, "0.0.0.0", "UG", 100, 0, 0, dev], [addr.rsplit(".", 1)[0] + ".0", "0.0.0.0", "255.255.255.0", "U", 0, 0, 0, dev]], " ")


def _listening(sess):
    h = sess.host
    rows = []
    if h["type"] == "workstation":
        rows.append(("0.0.0.0", 22, "sshd", 642))
        for p in sess.state.get("port_forwards", []):
            rows.append(("127.0.0.1", int(p["local"]), "kubectl", p["pid"]))
        for ctr in sess.store.list("docker.container"):
            if ctr["state"] == "running":
                for hp in ctr.get("ports", {}):
                    rows.append(("0.0.0.0", int(hp), "docker-proxy", ctr["pid"] + 1))
    elif h["type"] == "node":
        rows += [("0.0.0.0", 22, "sshd", 588), ("127.0.0.1", 10248, "kubelet", 1342), ("0.0.0.0", 10250, "kubelet", 1342), ("0.0.0.0", 10256, "kube-proxy", 1500)]
    else:
        pod = sess.store.get("Pod", h["pod"], h["ns"], h["cluster"])
        for p in pod["spec"]["containers"][0].get("ports", []):
            rows.append(("0.0.0.0", p["containerPort"], "app", 1))
    return rows


@command("ss", "netstat", help="Sockets", usage="ss -tulpn | netstat -tulpn", area=A_NET)
def ss(sess, args, stdin):
    rows = [["tcp", "LISTEN", 0, 4096, f"{a}:{p}", "0.0.0.0:*", f'users:(("{n}",pid={pid},fd=3))'] for a, p, n, pid in _listening(sess)]
    return table(["Netid", "State", "Recv-Q", "Send-Q", "Local Address:Port", "Peer Address:Port", "Process"], rows, " ")


@command("lsof", help="Ficheros/sockets abiertos", usage="lsof -i :3306", area=A_NET)
def lsof(sess, args, stdin):
    port = None
    if "-i" in args:
        i = args.index("-i")
        if i + 1 < len(args):
            m = re.search(r":(\d+)", args[i + 1])
            port = int(m.group(1)) if m else None
    rows = [[n, pid, "user", "3u", "IPv4", 0, "0t0", "TCP", f"{a}:{p} (LISTEN)"] for a, p, n, pid in _listening(sess) if port in (None, p)]
    if not rows:
        return Result("", "", 1)
    return table(["COMMAND", "PID", "USER", "FD", "TYPE", "DEVICE", "SIZE/OFF", "NODE", "NAME"], rows, " ")


@command("tcpdump", help="Captura de tráfico", usage="sudo tcpdump -i eth0 port 3306 -c 5", area=A_NET)
def tcpdump(sess, args, stdin):
    from .system import need_root
    need_root(sess, "tcpdump: eth0: You don't have permission to capture on that device\n(socket: Operation not permitted)")
    c_ = int(args[args.index("-c") + 1]) if "-c" in args else 5
    port = next((args[i + 1] for i, a in enumerate(args) if a == "port" and i + 1 < len(args)), "443")
    lines = ["tcpdump: verbose output suppressed, use -v[v]... for full protocol decode", "listening on eth0, link-type EN10MB (Ethernet), snapshot length 262144 bytes"]
    for _ in range(c_):
        lines.append(f"{now().strftime('%H:%M:%S.%f')} IP 10.244.{random.randint(0, 3)}.{random.randint(2, 250)}.{random.randint(30000, 60000)} > "
                     f"10.0.{random.randint(0, 255)}.{random.randint(2, 250)}.{port}: Flags [P.], seq {random.randint(1, 99999)}:{random.randint(1, 99999)}, ack 1, win 502, length {random.randint(40, 1400)}")
    lines.append(f"{c_} packets captured")
    return join(lines)


@command("iptables", "nft", help="Reglas de firewall / kube-proxy", usage="sudo iptables -t nat -L KUBE-SERVICES -n", area=A_NET)
def iptables(sess, args, stdin):
    from .system import need_root
    need_root(sess, "iptables v1.8.7 (nf_tables): Permission denied (you must be root)")
    h = sess.host
    if any(a in ("-A", "-I", "-D", "-F") for a in args):
        return ""
    if h["type"] == "node":
        lines = ["Chain KUBE-SERVICES (2 references)", "target     prot opt source               destination"]
        for svc in sess.store.list("Service", None, h["cluster"]):
            ip_ = svc["spec"].get("clusterIP")
            port = svc["spec"]["ports"][0]["port"]
            lines.append(f"KUBE-SVC-{k8s.short_hash(svc['_name'] + svc['_ns'], 16).upper()}  tcp  --  0.0.0.0/0  {ip_}  /* {svc['_ns']}/{svc['_name']} cluster IP */ tcp dpt:{port}")
        return join(lines)
    return join(["Chain INPUT (policy ACCEPT)", "target     prot opt source               destination", "ACCEPT     tcp  --  0.0.0.0/0            0.0.0.0/0            tcp dpt:22",
                 "", "Chain FORWARD (policy DROP)", "DOCKER-USER  all  --  0.0.0.0/0            0.0.0.0/0", "", "Chain OUTPUT (policy ACCEPT)"])


@command("ufw", "firewall-cmd", help="Firewall de alto nivel", usage="sudo ufw status | sudo ufw allow 22/tcp", area=A_NET)
def ufw(sess, args, stdin):
    from .system import need_root
    need_root(sess, "ERROR: You need to be root to run this script")
    fw = sess.state.setdefault("ufw", {"enabled": False, "rules": ["22/tcp"]})
    if not args or args[0] in ("status", "--list-all", "--state"):
        st = "Status: " + ("active" if fw["enabled"] else "inactive")
        return st + ("\n\nTo                         Action      From\n" + "\n".join(f"{r:<26} ALLOW       Anywhere" for r in fw["rules"]) if fw["enabled"] else "")
    if args[0] == "enable":
        if "22/tcp" not in fw["rules"] and "OpenSSH" not in fw["rules"]:
            return "Command may disrupt existing ssh connections. (no hay regla para 22/tcp: ¡te quedarías fuera!)"
        fw["enabled"] = True
    elif args[0] == "disable":
        fw["enabled"] = False
    elif args[0] in ("allow", "deny") and len(args) > 1:
        if args[0] == "allow" and args[1] not in fw["rules"]:
            fw["rules"].append(args[1])
        if args[0] == "deny" and args[1] in fw["rules"]:
            fw["rules"].remove(args[1])
        sess.save()
        return "Rule added"
    elif args[0].startswith("--"):
        return "success"
    sess.save()
    return "Firewall is " + ("active and enabled on system startup" if fw["enabled"] else "stopped and disabled on system startup")


# ------------------------------------------------------------------ openssl / claves
@command("openssl", help="Herramientas TLS", usage="openssl s_client -connect host:443 -servername host | openssl x509 -in cert.pem -noout -dates | openssl rand -base64 32", area=A_SEC)
def openssl(sess, args, stdin):
    if not args:
        raise Fail("usage: openssl command [options]")
    sub = args[0]
    if sub == "rand":
        n = int(args[-1]) if args[-1].isdigit() else 32
        raw = "".join(random.choice("0123456789abcdef") for _ in range(n * 2))
        return b64e(raw)[:int(n * 4 / 3)] if "-base64" in args else raw
    if sub == "version":
        return "OpenSSL 3.0.2 15 Mar 2022 (Library: OpenSSL 3.0.2 15 Mar 2022)"
    if sub == "s_client":
        if "-connect" not in args:
            raise Fail("s_client: -connect host:port requerido")
        hp = args[args.index("-connect") + 1]
        host, _, port = hp.partition(":")
        connect(sess, host, port or 443)
        nb = now().replace(day=1)
        na = nb.replace(year=nb.year + 1) if host not in PUBLIC else nb.replace(month=12)
        return join(["CONNECTED(00000003)", "depth=1 C = US, O = Let's Encrypt, CN = R11", f"depth=0 CN = {host}", "---", "Certificate chain",
                     f" 0 s:CN = {host}", "   i:C = US, O = Let's Encrypt, CN = R11", "---", "Server certificate", "-----BEGIN CERTIFICATE-----",
                     "MIIF3jCCBMagAwIBAgISA" + sha(host, 40), "-----END CERTIFICATE-----", f"subject=CN = {host}", "issuer=C = US, O = Let's Encrypt, CN = R11",
                     f"notBefore={nb.strftime('%b %d %H:%M:%S %Y GMT')}", f"notAfter={na.strftime('%b %d %H:%M:%S %Y GMT')}", "---", "Verify return code: 0 (ok)"])
    if sub == "x509":
        text = stdin
        if "-in" in args:
            text = sess.vfs.read(sess.path(args[args.index("-in") + 1]), "openssl")
        if "BEGIN CERTIFICATE" not in text:
            raise Fail("Could not read certificate from <stdin>\nUnable to load certificate")
        m = re.search(r"notAfter=(.*)", text)
        cn = re.search(r"subject=CN = (\S+)", text)
        out = []
        if "-subject" in args:
            out.append(f"subject=CN = {cn.group(1) if cn else 'unknown'}")
        if "-dates" in args or "-enddate" in args:
            nb = re.search(r"notBefore=(.*)", text)
            if "-dates" in args:
                out.append(f"notBefore={nb.group(1) if nb else 'Jan  1 00:00:00 2026 GMT'}")
            out.append(f"notAfter={m.group(1) if m else 'Jan  1 00:00:00 2027 GMT'}")
        return join(out) or text
    if sub in ("genrsa", "req", "genpkey", "ecparam"):
        if "-out" in args:
            path = args[args.index("-out") + 1]
            kind = "CERTIFICATE" if sub == "req" and "-x509" in args else "CERTIFICATE REQUEST" if sub == "req" else "PRIVATE KEY"
            subj = re.search(r"CN=([^/]+)", " ".join(args))
            body = f"-----BEGIN {kind}-----\n{b64e(sha(path, 40) * 3)}\n-----END {kind}-----\n"
            if kind == "CERTIFICATE":
                n = now()
                body += f"subject=CN = {subj.group(1) if subj else 'localhost'}\nnotBefore={n.strftime('%b %d %H:%M:%S %Y GMT')}\nnotAfter={n.replace(year=n.year + 1).strftime('%b %d %H:%M:%S %Y GMT')}\n"
            sess.vfs.write(sess.path(path), body, owner=sess.file_owner(), mode="600" if "KEY" in kind else "644")
        if "-keyout" in args:
            sess.vfs.write(sess.path(args[args.index("-keyout") + 1]), f"-----BEGIN PRIVATE KEY-----\n{b64e(sha('k', 40))}\n-----END PRIVATE KEY-----\n",
                           owner=sess.file_owner(), mode="600")
        return ""
    if sub in ("enc", "dgst", "base64", "passwd"):
        if sub == "dgst":
            return f"SHA2-256(stdin)= {hashlib.sha256(stdin.encode()).hexdigest()}"
        if sub == "base64":
            return b64e(stdin)
        if sub == "passwd":
            return "$6$" + sha(" ".join(args), 16) + "$" + sha(stdin + "x", 86)
        return b64e(stdin)
    raise Fail(f"Invalid command '{sub}'; type \"help\" for a list.")


@command("ssh-keygen", help="Genera/gestiona claves SSH", usage="ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ''", area=A_SEC)
def ssh_keygen(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"t": ["-t"], "f": ["-f"], "N": ["-N"], "C": ["-C"], "b": ["-b"], "R": ["-R"]},
                            bools={"l": ["-l"], "y": ["-y"], "q": ["-q"]}, cmd="ssh-keygen")
    if o["R"]:
        return f"# Host {o['R']} found: line 3\n{sess.home}/.ssh/known_hosts updated."
    t = o["t"] or "rsa"
    if t not in ("rsa", "ed25519", "ecdsa"):
        raise Fail(f"unknown key type {t}")
    path = sess.path(o["f"] or f"~/.ssh/id_{t}")
    if o["l"]:
        data = sess.vfs.read(path, "ssh-keygen")
        return f"256 SHA256:{b64e(sha(data, 32))[:43]} {sess.username}@sre-workstation ({t.upper()})"
    if sess.vfs.exists(path):
        if not sess.interactive:
            raise Fail(f"{path} already exists.\nOverwrite (y/n)? n")
        if sess.readline(f"{path} already exists.\nOverwrite (y/n)? ").strip().lower() != "y":
            return ""
    if o["N"] is None and sess.interactive:
        sess.read_secret("Enter passphrase (empty for no passphrase): ")
        sess.read_secret("Enter same passphrase again: ")
    fp = b64e(sha(path + str(now()), 32))[:43]
    sess.vfs.write(path, f"-----BEGIN OPENSSH PRIVATE KEY-----\n{b64e(sha(fp, 40) * 4)}\n-----END OPENSSH PRIVATE KEY-----\n", owner=sess.file_owner(), mode="600")
    sess.vfs.write(path + ".pub", f"ssh-{t} AAAAC3NzaC1lZDI1NTE5AAAAI{sha(fp, 43)} {o['C'] or sess.username + '@sre-workstation'}\n", owner=sess.file_owner())
    return join([f"Generating public/private {t} key pair.", f"Your identification has been saved in {path}", f"Your public key has been saved in {path}.pub",
                 "The key fingerprint is:", f"SHA256:{fp} {o['C'] or sess.username + '@sre-workstation'}"])


@command("ssh-copy-id", help="Instala tu clave pública en un host", usage="ssh-copy-id azureuser@nodo", area=A_SEC)
def ssh_copy_id(sess, args, stdin):
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        raise Fail("Usage: /usr/bin/ssh-copy-id [-h|-?|-f|-n|-s] [-i [identity_file]] [-p port] [[-o <ssh -o options>] ...] [user@]hostname")
    if not any(sess.vfs.exists(sess.path(f"~/.ssh/id_{t}.pub")) for t in ("ed25519", "rsa", "ecdsa")):
        raise Fail("/usr/bin/ssh-copy-id: ERROR: No identities found")
    from .system import find_node
    host = pos[0].rpartition("@")[2]
    ctx, node = find_node(sess, host)
    if not node:
        raise Fail(f"ssh: Could not resolve hostname {host}: Name or service not known")
    return f"Number of key(s) added: 1\n\nNow try logging into the machine, with:   \"ssh '{pos[0]}'\""


@command("gpg", help="Cifrado/firma GPG", usage="gpg -c fichero | gpg -d fichero.gpg | gpg --list-keys", area=A_SEC)
def gpg(sess, args, stdin):
    if "--list-keys" in args or "-k" in args:
        return f"/home/{sess.username}/.gnupg/pubring.kbx\n-----------------------------\npub   ed25519 2026-01-10 [SC]\n      9F3C1E2D4B5A69788F1E2D3C4B5A6978\nuid           [ultimate] {sess.username} <{sess.username}@tienda.example.com>"
    if "-c" in args or "--symmetric" in args:
        f = args[-1]
        data = sess.vfs.read(sess.path(f), "gpg")
        sess.read_secret("Passphrase: ")
        sess.vfs.write(sess.path(f + ".gpg"), "GPGSIM:" + b64e(data), owner=sess.file_owner())
        return ""
    if "-d" in args or "--decrypt" in args:
        f = args[-1]
        data = sess.vfs.read(sess.path(f), "gpg")
        if not data.startswith("GPGSIM:"):
            raise Fail("gpg: no valid OpenPGP data found.")
        sess.read_secret("Passphrase: ")
        from ..util import b64d
        return b64d(data[7:])
    if "--gen-key" in args or "--full-generate-key" in args:
        return "gpg: key 8F1E2D3C4B5A6978 marked as ultimately trusted\npublic and secret key created and signed."
    raise Fail("gpg: (simulador) opciones soportadas: -c, -d, --list-keys, --gen-key")


@command("htpasswd", help="Genera credenciales basic-auth", usage="htpasswd -nb usuario clave | htpasswd -c fichero usuario", area=A_SEC)
def htpasswd(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"n": ["-n"], "b": ["-b"], "c": ["-c"], "B": ["-B"], "nb": ["-nb"], "nbB": ["-nbB"], "cb": ["-cb"]}, cmd="htpasswd")
    for combo in ("nb", "nbB", "cb"):
        if o[combo]:
            for ch in combo:
                o[ch] = True
    if o["n"]:
        if len(pos) < 1:
            raise Fail("Usage:\n\thtpasswd [-cimBdpsDv] [-C cost] passwordfile username")
        user = pos[0]
        pw_ = pos[1] if o["b"] and len(pos) > 1 else sess.read_secret("New password: ")
        return f"{user}:$apr1${sha(user, 8)}${b64e(sha(pw_, 16))[:22]}\n"
    if len(pos) < 2:
        raise Fail("Usage:\n\thtpasswd [-cimBdpsDv] [-C cost] passwordfile username")
    path = sess.path(pos[0])
    if not o["c"] and not sess.vfs.exists(path):
        raise Fail(f"htpasswd: cannot modify file {pos[0]}; use '-c' to create it")
    pw_ = pos[2] if o["b"] and len(pos) > 2 else sess.read_secret("New password: ")
    sess.vfs.write(path, f"{pos[1]}:$apr1${sha(pos[1], 8)}${b64e(sha(pw_, 16))[:22]}\n", append=not o["c"], owner=sess.file_owner())
    return f"{'Adding' if o['c'] else 'Updating'} password for user {pos[1]}"
