"""redis-cli y redis-benchmark simulados."""
import fnmatch
import random
import shlex

from . import command
from ._ds import locate, repl
from ..util import Fail, parse_flags, human_bytes, now_iso, seconds_since, parse_ts
from .linux import join

A = "Bases de datos"


def _srv(sess, cluster):
    rd = sess.store.get("redis.server", "redis", "data", cluster)
    if not rd:
        raise Fail("Could not connect to Redis: Connection refused")
    return rd


def _size(v):
    if isinstance(v, str):
        return len(v) + 64
    if isinstance(v, dict):
        return sum(len(k) + len(x) for k, x in v.items()) + 96
    return sum(len(x) for x in v) + 96


class R:
    def __init__(self, sess, cluster, authed, db="0"):
        self.sess, self.cluster, self.authed, self.db = sess, cluster, authed, db

    def srv(self):
        return _srv(self.sess, self.cluster)

    def save(self, rd):
        self.sess.store.put("redis.server", "redis", rd, "data", self.cluster)
        self.sess.touch(self.cluster)

    def keys(self, rd):
        ks = rd["keys"].setdefault(self.db, {})
        now = now_iso()
        dead = [k for k, v in ks.items() if v.get("expire_at") and v["expire_at"] < now]
        for k in dead:
            del ks[k]
        return ks

    def write_guard(self, rd, extra):
        cfg = rd["config"]
        if cfg["maxmemory"] and rd["used_memory"] + extra > cfg["maxmemory"] and cfg["maxmemory-policy"] == "noeviction":
            raise Fail("(error) OOM command not allowed when used memory > 'maxmemory'.")
        rd["used_memory"] += extra
        rd["stats"]["total_commands_processed"] += 1

    def ex(self, argv):
        if not argv:
            return ""
        cmd = argv[0].upper()
        a = argv[1:]
        rd = self.srv()
        if cmd == "AUTH":
            pw = a[-1] if a else ""
            if not rd["config"].get("requirepass"):
                raise Fail("(error) ERR AUTH <password> called without any password configured for the default user.")
            if pw != rd["config"]["requirepass"]:
                raise Fail("(error) WRONGPASS invalid username-password pair or user is disabled.")
            self.authed = True
            return "OK"
        if rd["config"].get("requirepass") and not self.authed and cmd not in ("HELLO", "QUIT"):
            raise Fail("(error) NOAUTH Authentication required.")
        ks = self.keys(rd)

        def need(n):
            if len(a) < n:
                raise Fail(f"(error) ERR wrong number of arguments for '{cmd.lower()}' command")

        def get(k, typ):
            v = ks.get(k)
            if v and v["type"] != typ:
                raise Fail("(error) WRONGTYPE Operation against a key holding the wrong kind of value")
            return v
        if cmd == "PING":
            return "PONG" if not a else f'"{a[0]}"'
        if cmd == "SELECT":
            need(1)
            if not a[0].isdigit() or int(a[0]) >= int(rd["config"]["databases"]):
                raise Fail("(error) ERR DB index is out of range")
            self.db = a[0]
            return "OK"
        if cmd == "DBSIZE":
            return f"(integer) {len(ks)}"
        if cmd == "KEYS":
            need(1)
            res = sorted(k for k in ks if fnmatch.fnmatchcase(k, a[0]))
            warn = "" if len(ks) < 10000 else ""
            return join(f'{i}) "{k}"' for i, k in enumerate(res, 1)) or "(empty array)"
        if cmd == "SCAN":
            need(1)
            pat = a[a.index("MATCH") + 1] if "MATCH" in [x.upper() for x in a] else "*"
            if "match" in a:
                pat = a[a.index("match") + 1]
            res = sorted(k for k in ks if fnmatch.fnmatchcase(k, pat))
            return '1) "0"\n2) ' + ("\n   ".join(f'{i}) "{k}"' for i, k in enumerate(res, 1)) or "(empty array)")
        if cmd == "TYPE":
            need(1)
            return ks[a[0]]["type"] if a[0] in ks else "none"
        if cmd == "EXISTS":
            need(1)
            return f"(integer) {sum(1 for k in a if k in ks)}"
        if cmd in ("DEL", "UNLINK"):
            need(1)
            n = 0
            for k in a:
                if k in ks:
                    rd["used_memory"] = max(1_000_000, rd["used_memory"] - _size(ks[k]["value"]))
                    del ks[k]
                    n += 1
            self.save(rd)
            return f"(integer) {n}"
        if cmd == "TTL" or cmd == "PTTL":
            need(1)
            v = ks.get(a[0])
            if not v:
                return "(integer) -2"
            if not v.get("expire_at") and not v.get("expire"):
                return "(integer) -1"
            if v.get("expire_at"):
                t = int(-seconds_since(v["expire_at"]))
            else:
                t = v["expire"]
            return f"(integer) {t * (1000 if cmd == 'PTTL' else 1)}"
        if cmd in ("EXPIRE", "PERSIST"):
            need(1)
            v = ks.get(a[0])
            if not v:
                return "(integer) 0"
            if cmd == "PERSIST":
                v.pop("expire_at", None)
                v["expire"] = None
            else:
                need(2)
                from ..util import ago_iso
                v["expire_at"] = ago_iso(-int(a[1]))
            self.save(rd)
            return "(integer) 1"
        if cmd == "GET":
            need(1)
            v = get(a[0], "string")
            rd["stats"]["keyspace_hits" if v else "keyspace_misses"] += 1
            self.save(rd)
            return f'"{v["value"]}"' if v else "(nil)"
        if cmd == "MGET":
            return join(f'{i}) ' + (f'"{ks[k]["value"]}"' if k in ks and ks[k]["type"] == "string" else "(nil)") for i, k in enumerate(a, 1))
        if cmd in ("SET", "SETEX"):
            if cmd == "SETEX":
                need(3)
                k, ttl, val = a[0], int(a[1]), a[2]
            else:
                need(2)
                k, val = a[0], a[1]
                up = [x.upper() for x in a[2:]]
                ttl = int(a[2 + up.index("EX") + 1]) if "EX" in up else None
                if "NX" in up and k in ks:
                    return "(nil)"
            self.write_guard(rd, _size(val))
            from ..util import ago_iso
            ks[k] = {"type": "string", "value": val, "expire": ttl, **({"expire_at": ago_iso(-ttl)} if ttl else {})}
            self.save(rd)
            return "OK"
        if cmd in ("INCR", "DECR", "INCRBY"):
            need(1)
            v = get(a[0], "string") or {"type": "string", "value": "0", "expire": None}
            try:
                n = int(v["value"]) + (int(a[1]) if cmd == "INCRBY" else -1 if cmd == "DECR" else 1)
            except ValueError:
                raise Fail("(error) ERR value is not an integer or out of range")
            self.write_guard(rd, 8)
            v["value"] = str(n)
            ks[a[0]] = v
            self.save(rd)
            return f"(integer) {n}"
        if cmd == "HGETALL":
            need(1)
            v = get(a[0], "hash")
            if not v:
                return "(empty array)"
            out, i = [], 1
            for k, x in v["value"].items():
                out += [f'{i}) "{k}"', f'{i + 1}) "{x}"']
                i += 2
            return join(out)
        if cmd == "HGET":
            need(2)
            v = get(a[0], "hash")
            return f'"{v["value"][a[1]]}"' if v and a[1] in v["value"] else "(nil)"
        if cmd == "HSET":
            need(3)
            v = get(a[0], "hash") or {"type": "hash", "value": {}, "expire": None}
            n = 0
            for i in range(1, len(a) - 1, 2):
                n += a[i] not in v["value"]
                v["value"][a[i]] = a[i + 1]
            self.write_guard(rd, 64)
            ks[a[0]] = v
            self.save(rd)
            return f"(integer) {n}"
        if cmd in ("LPUSH", "RPUSH"):
            need(2)
            v = get(a[0], "list") or {"type": "list", "value": [], "expire": None}
            for x in a[1:]:
                v["value"].insert(0, x) if cmd == "LPUSH" else v["value"].append(x)
            self.write_guard(rd, sum(len(x) for x in a[1:]))
            ks[a[0]] = v
            self.save(rd)
            return f"(integer) {len(v['value'])}"
        if cmd == "LRANGE":
            need(3)
            v = get(a[0], "list")
            if not v:
                return "(empty array)"
            st, en = int(a[1]), int(a[2])
            items = v["value"][st:(None if en == -1 else en + 1)]
            return join(f'{i}) "{x}"' for i, x in enumerate(items, 1)) or "(empty array)"
        if cmd == "LLEN":
            need(1)
            v = get(a[0], "list")
            return f"(integer) {len(v['value']) if v else 0}"
        if cmd in ("LPOP", "RPOP"):
            need(1)
            v = get(a[0], "list")
            if not v or not v["value"]:
                return "(nil)"
            x = v["value"].pop(0 if cmd == "LPOP" else -1)
            self.save(rd)
            return f'"{x}"'
        if cmd == "SMEMBERS":
            need(1)
            v = get(a[0], "set")
            return join(f'{i}) "{x}"' for i, x in enumerate(v["value"], 1)) if v else "(empty array)"
        if cmd == "SADD":
            need(2)
            v = get(a[0], "set") or {"type": "set", "value": [], "expire": None}
            n = 0
            for x in a[1:]:
                if x not in v["value"]:
                    v["value"].append(x)
                    n += 1
            ks[a[0]] = v
            self.write_guard(rd, 16)
            self.save(rd)
            return f"(integer) {n}"
        if cmd in ("FLUSHDB", "FLUSHALL"):
            if self.sess.interactive and k8s_env(self.cluster) == "prod":
                if self.sess.readline(f"⚠ {cmd} en PRODUCCIÓN borra todas las sesiones/caché. ¿Seguro? [y/N] ").strip().lower() != "y":
                    raise Fail("(cancelado)")
            if cmd == "FLUSHALL":
                rd["keys"] = {}
            else:
                rd["keys"][self.db] = {}
            rd["used_memory"] = 1_200_000
            self.save(rd)
            self.sess.store.audit(self.cluster, "redis." + cmd.lower(), self.db)
            return "OK"
        if cmd == "CONFIG":
            need(1)
            sub = a[0].upper()
            cfg = rd["config"]
            if sub == "GET":
                need(2)
                res = [(k, v) for k, v in cfg.items() if fnmatch.fnmatchcase(k, a[1].lower())]
                out, i = [], 1
                for k, v in res:
                    out += [f'{i}) "{k}"', f'{i + 1}) "{v}"']
                    i += 2
                return join(out) or "(empty array)"
            if sub == "SET":
                need(3)
                k, v = a[1].lower(), a[2]
                if k not in cfg:
                    raise Fail(f"(error) ERR Unknown option or number of arguments for CONFIG SET - '{k}'")
                if k == "maxmemory-policy" and v not in ("noeviction", "allkeys-lru", "allkeys-lfu", "allkeys-random", "volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl"):
                    raise Fail(f"(error) ERR CONFIG SET failed (possibly related to argument 'maxmemory-policy') - argument(s) must be one of the following: volatile-lru, allkeys-lru, volatile-lfu, allkeys-lfu, volatile-random, allkeys-random, volatile-ttl, noeviction")
                if k == "maxmemory":
                    mult = {"kb": 1024, "mb": 1024 ** 2, "gb": 1024 ** 3}
                    low = v.lower()
                    num = next((int(low[:-2]) * m for s, m in mult.items() if low.endswith(s) and low[:-2].isdigit()), None)
                    if num is None:
                        if not low.isdigit():
                            raise Fail("(error) ERR CONFIG SET failed (possibly related to argument 'maxmemory') - argument couldn't be parsed into an integer")
                        num = int(low)
                    v = num
                cfg[k] = v
                self.save(rd)
                self.sess.store.audit(self.cluster, "redis.config_set", k, str(v))
                return "OK"
            if sub == "REWRITE":
                return "OK"
            if sub == "RESETSTAT":
                rd["stats"]["evicted_keys"] = 0
                self.save(rd)
                return "OK"
            raise Fail(f"(error) ERR unknown subcommand '{a[0]}'.")
        if cmd == "INFO":
            sec = (a[0].lower() if a else "all")
            st, cfg = rd["stats"], rd["config"]
            parts = {
                "server": ["# Server", f"redis_version:{rd['version']}", "redis_mode:standalone", "os:Linux 5.15.0 x86_64", f"uptime_in_days:{random.randint(5, 30)}", "tcp_port:6379"],
                "clients": ["# Clients", f"connected_clients:{st['connected_clients']}", "blocked_clients:0", f"maxclients:{cfg['maxclients']}"],
                "memory": ["# Memory", f"used_memory:{rd['used_memory']}", f"used_memory_human:{human_bytes(rd['used_memory'])}", f"used_memory_peak_human:{human_bytes(max(rd['used_memory'], int(rd['used_memory'] * 1.1)))}",
                           f"maxmemory:{cfg['maxmemory']}", f"maxmemory_human:{human_bytes(cfg['maxmemory'])}", f"maxmemory_policy:{cfg['maxmemory-policy']}",
                           f"mem_fragmentation_ratio:{random.uniform(1.0, 1.4):.2f}"],
                "persistence": ["# Persistence", "loading:0", f"rdb_last_save_time:{int(parse_ts(rd['last_save']).timestamp())}", "rdb_last_bgsave_status:ok", f"aof_enabled:{1 if cfg['appendonly'] == 'yes' else 0}"],
                "stats": ["# Stats", f"total_commands_processed:{st['total_commands_processed']}", f"instantaneous_ops_per_sec:{random.randint(200, 900)}",
                          f"rejected_connections:{st['rejected_connections']}", f"expired_keys:{st['expired_keys']}", f"evicted_keys:{st['evicted_keys']}",
                          f"keyspace_hits:{st['keyspace_hits']}", f"keyspace_misses:{st['keyspace_misses']}"],
                "replication": ["# Replication", f"role:{rd['role']}", "connected_slaves:0"],
                "keyspace": ["# Keyspace"] + [f"db{d}:keys={len(k)},expires={sum(1 for v in k.values() if v.get('expire'))},avg_ttl=0" for d, k in rd["keys"].items() if k],
            }
            if sec in ("all", "everything", "default"):
                return "\n\n".join(join(v) for v in parts.values())
            if sec not in parts:
                return ""
            return join(parts[sec])
        if cmd == "SLOWLOG":
            need(1)
            sub = a[0].upper()
            if sub == "LEN":
                return f"(integer) {len(rd['slowlog'])}"
            if sub == "RESET":
                rd["slowlog"] = []
                self.save(rd)
                return "OK"
            out = []
            for i, e in enumerate(rd["slowlog"], 1):
                out += [f"{i}) 1) (integer) {e['id']}", f"   2) (integer) {int(parse_ts(e['ts']).timestamp())}", f"   3) (integer) {e['duration_us']}",
                        f"   4) " + "\n      ".join(f'{j}) "{w}"' for j, w in enumerate(e["cmd"].split(), 1))]
            return join(out) or "(empty array)"
        if cmd == "CLIENT":
            need(1)
            if a[0].upper() == "LIST":
                return join(f"id={i} addr=10.244.{i % 3 + 1}.{20 + i}:{40000 + i} name= age={random.randint(10, 9000)} idle={random.randint(0, 30)} db=0 cmd={'get' if i % 2 else 'set'}"
                            for i in range(1, rd["stats"]["connected_clients"] + 1))
            return "OK"
        if cmd == "MEMORY":
            need(1)
            if a[0].upper() == "USAGE":
                need(2)
                v = ks.get(a[1])
                return f"(integer) {_size(v['value'])}" if v else "(nil)"
            if a[0].upper() == "DOCTOR":
                cfg = rd["config"]
                if cfg["maxmemory"] and rd["used_memory"] >= cfg["maxmemory"] * 0.95:
                    return f"Sam, I detected a few issues in this Redis instance memory implants:\n\n * Used memory is close to maxmemory ({human_bytes(rd['used_memory'])}/{human_bytes(cfg['maxmemory'])}) with policy {cfg['maxmemory-policy']}."
                return "Hi Sam, I can't find any memory issue in your instance. I can only account for what occurs on this base."
            if a[0].upper() == "STATS":
                return f'1) "peak.allocated"\n2) (integer) {rd["used_memory"]}\n3) "total.allocated"\n4) (integer) {rd["used_memory"]}'
        if cmd in ("BGSAVE", "SAVE"):
            rd["last_save"] = now_iso()
            self.save(rd)
            return "Background saving started" if cmd == "BGSAVE" else "OK"
        if cmd == "LASTSAVE":
            return f"(integer) {int(parse_ts(rd['last_save']).timestamp())}"
        if cmd == "ROLE":
            return f'1) "{rd["role"]}"\n2) (integer) 0\n3) (empty array)'
        if cmd == "MONITOR":
            return 'OK\n1734100000.123456 [0 10.244.1.21:40012] "GET" "cache:product:3"\n1734100000.223456 [0 10.244.2.22:40013] "SETEX" "session:ab12" "1800" "{...}"\n(simulador: MONITOR se corta aquí; en prod úsalo sólo unos segundos)'
        if cmd in ("SHUTDOWN", "DEBUG"):
            raise Fail(f"(error) ERR (simulador) {cmd} deshabilitado")
        if cmd in ("COMMAND", "HELLO"):
            return "OK"
        raise Fail(f"(error) ERR unknown command '{argv[0]}', with args beginning with: {' '.join(repr(x) for x in a[:3])}")


def k8s_env(cluster):
    from ..k8s import cluster_env
    return cluster_env(cluster)


@command("redis-cli", help="Cliente de Redis", usage="redis-cli -h 127.0.0.1 -p 6379 -a PASS [--no-auth-warning] [COMANDO ...] | --bigkeys | --stat", area=A)
def redis_cli(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"h": ["-h"], "p": ["-p"], "a": ["-a", "--pass"], "n": ["-n"], "u": ["-u"], "pattern": ["--pattern"], "user": ["--user"],
                                          "r": ["-r"], "i": ["-i"]},
                            bools={"no-auth-warning": ["--no-auth-warning"], "bigkeys": ["--bigkeys"], "memkeys": ["--memkeys"], "stat": ["--stat"], "scan": ["--scan"],
                                   "latency": ["--latency"], "raw": ["--raw"], "c": ["-c"], "tls": ["--tls"], "version": ["-v", "--version"]}, cmd="redis-cli")
    if o["version"]:
        return "redis-cli 7.2.4"
    host, port = o["h"], int(o["p"] or 6379)
    if o["u"]:
        import urllib.parse
        u = urllib.parse.urlparse(o["u"])
        host, port, o["a"] = u.hostname, u.port or 6379, u.password
    cluster, via = locate(sess, host, port, "redis", f"Could not connect to Redis at {host or '127.0.0.1'}:{port}: Connection refused")
    rd = _srv(sess, cluster)
    warn = []
    authed = False
    pw = o["a"] or sess.env.get("REDISCLI_AUTH")
    if pw:
        if not o["no-auth-warning"] and o["a"]:
            warn.append("Warning: Using a password with '-a' or '-u' option on the command line interface may not be safe.")
        if pw != rd["config"].get("requirepass"):
            r = Fail("AUTH failed: WRONGPASS invalid username-password pair or user is disabled.")
            raise r
        authed = True
    cli = R(sess, cluster, authed, o["n"] or "0")
    from ..util import Result
    if o["bigkeys"] or o["memkeys"]:
        if rd["config"].get("requirepass") and not authed:
            raise Fail("NOAUTH Authentication required.")
        ks = cli.keys(rd)
        by_type = {}
        for k, v in ks.items():
            by_type.setdefault(v["type"], []).append((k, _size(v["value"])))
        out = ["# Scanning the entire keyspace to find biggest keys as well as", "# average sizes per key type.", ""]
        for t, items in by_type.items():
            k, sz = max(items, key=lambda x: x[1])
            out.append(f"Biggest {t:>6} found '{k}' has {sz} bytes")
        out += ["", f"{len(ks)} keys sampled"] + [f"{len(v)} {t}s" for t, v in by_type.items()]
        return Result(join(out), "\n".join(warn), 0)
    if o["scan"]:
        if rd["config"].get("requirepass") and not authed:
            raise Fail("NOAUTH Authentication required.")
        return join(k for k in cli.keys(rd) if fnmatch.fnmatchcase(k, o["pattern"] or "*"))
    if o["stat"]:
        st = rd["stats"]
        return join(["------- data ------ --------------------- load -------------------- - child -",
                     "keys       mem      clients blocked requests            connections",
                     f"{sum(len(k) for k in rd['keys'].values()):<10} {human_bytes(rd['used_memory']):<8} {st['connected_clients']:<7} 0       {st['total_commands_processed']} (+0)    {st['connected_clients']}"])
    if o["latency"]:
        return f"min: 0, max: {random.randint(1, 4)}, avg: 0.{random.randint(10, 40)} ({random.randint(800, 1200)} samples)"
    if pos:
        try:
            out = cli.ex(pos)
        except Fail as e:
            msg = e.msg
            return Result(msg.replace("(error) ", "") if o["raw"] else msg, "\n".join(warn), 0 if not msg.startswith("AUTH failed") else 1)
        if o["raw"]:
            out = "\n".join(l.split(") ", 1)[-1].strip('"') if l[:1].isdigit() else l.strip('"') for l in out.splitlines())
            out = out.replace("(integer) ", "")
        return Result(out + "\n" if out else "", "\n".join(warn), 0)
    if stdin:
        res = []
        for line in stdin.splitlines():
            if line.strip():
                try:
                    res.append(cli.ex(shlex.split(line)))
                except Fail as e:
                    res.append(e.msg)
        return join(res)
    if not sess.interactive:
        return ""
    if warn:
        print(warn[0])
    prompt = lambda: f"{host or '127.0.0.1'}:{port}{'[' + cli.db + ']' if cli.db != '0' else ''}> "
    return repl(sess, prompt, lambda s: cli.ex(shlex.split(s)))


@command("redis-benchmark", help="Benchmark de Redis", usage="redis-benchmark -h 127.0.0.1 -p 6379 -a PASS -t get,set -n 10000 -q", area=A)
def redis_benchmark(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"h": ["-h"], "p": ["-p"], "a": ["-a"], "t": ["-t"], "n": ["-n"], "c": ["-c"], "d": ["-d"], "P": ["-P"]},
                            bools={"q": ["-q"], "csv": ["--csv"]}, cmd="redis-benchmark")
    port = int(o["p"] or 6379)
    cluster, via = locate(sess, o["h"], port, "redis", f"Could not connect to Redis at {o['h'] or '127.0.0.1'}:{port}: Connection refused")
    rd = _srv(sess, cluster)
    if rd["config"].get("requirepass") and o["a"] != rd["config"]["requirepass"]:
        raise Fail("NOAUTH Authentication required. (usa -a <password>)")
    env = k8s_env(cluster)
    if env == "prod":
        warn = "⚠ Lanzar un benchmark contra PRODUCCIÓN degrada a los clientes reales. Hazlo en dev/pre."
    else:
        warn = ""
    tests = (o["t"] or "ping,set,get,incr,lpush,lpop").upper().split(",")
    n = int(o["n"] or 100000)
    out = []
    for t in tests:
        rps = random.randint(60000, 120000) // (1 if not o["P"] else 1) * (int(o["P"] or 1) if o["P"] else 1)
        if o["q"]:
            out.append(f"{t}: {rps:.2f} requests per second, p50=0.{random.randint(150, 400)} msec")
        else:
            out += [f"====== {t} ======", f"  {n} requests completed in {n / rps:.2f} seconds", f"  {o['c'] or 50} parallel clients", f"  {o['d'] or 3} bytes payload", "",
                    f"Summary:", f"  throughput summary: {rps:.2f} requests per second", ""]
    if "SET" in tests:
        rd["used_memory"] += min(n * 50, 4_000_000)
        sess.store.put("redis.server", "redis", rd, "data", cluster)
        sess.touch(cluster)
    from ..util import Result
    return Result(join(out), warn, 0)
