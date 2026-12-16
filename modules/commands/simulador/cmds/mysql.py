"""MySQL simulado: el contenido de cada base de datos se guarda como dump SQL y se ejecuta sobre SQLite."""
import random
import re
import sqlite3

from . import command
from ._ds import locate, repl
from ..util import Fail, Result, parse_flags, ascii_table, now_iso
from .linux import join

A = "Bases de datos"
SYSTEM_DBS = ["information_schema", "mysql", "performance_schema", "sys"]


def _server(store, cluster):
    my = store.get("mysql.server", "mysql", "data", cluster)
    if not my:
        raise Fail("ERROR 2005 (HY000): Unknown MySQL server host")
    return my


def open_db(store, cluster, dbname):
    my = _server(store, cluster)
    if dbname not in my["databases"]:
        raise Fail(f"ERROR 1049 (42000): Unknown database '{dbname}'")
    conn = sqlite3.connect(":memory:")
    conn.executescript(my["databases"][dbname])
    return conn


def save_db(store, cluster, dbname, conn):
    my = _server(store, cluster)
    my["databases"][dbname] = "\n".join(l for l in conn.iterdump() if l not in ("BEGIN TRANSACTION;", "COMMIT;") and "sqlite_sequence" not in l)
    store.put("mysql.server", "mysql", my, "data", cluster)


def to_sqlite(sql):
    s = sql
    s = re.sub(r"\bAUTO_INCREMENT\b(\s*=\s*\d+)?", "", s, flags=re.I)
    s = re.sub(r"\bENGINE\s*=\s*\w+|\bDEFAULT\s+CHARSET\s*=\s*\w+|\bCOLLATE\s*=\s*\w+|\bUNSIGNED\b", "", s, flags=re.I)
    s = re.sub(r"\bNOW\(\)", "datetime('now')", s, flags=re.I)
    s = re.sub(r"\bCURDATE\(\)", "date('now')", s, flags=re.I)
    s = re.sub(r"`", '"', s)
    s = re.sub(r"\bINT\s+NOT\s+NULL\s+PRIMARY\s+KEY\b", "INTEGER NOT NULL PRIMARY KEY", s, flags=re.I)
    s = re.sub(r"\bLIMIT\s+(\d+)\s*,\s*(\d+)", r"LIMIT \2 OFFSET \1", s, flags=re.I)
    return s


def _mysql_err(e, sql):
    msg = str(e)
    m = re.search(r"no such table: (\w+)", msg)
    if m:
        return f"ERROR 1146 (42S02): Table '{m.group(1)}' doesn't exist"
    m = re.search(r"no such column: ([\w.]+)", msg)
    if m:
        return f"ERROR 1054 (42S22): Unknown column '{m.group(1)}' in 'field list'"
    m = re.search(r"UNIQUE constraint failed: ([\w.]+)", msg)
    if m:
        return f"ERROR 1062 (23000): Duplicate entry for key '{m.group(1)}'"
    if "syntax error" in msg:
        near = re.search(r'near "([^"]*)"', msg)
        return f"ERROR 1064 (42000): You have an error in your SQL syntax; check the manual that corresponds to your MySQL server version for the right syntax to use near '{near.group(1) if near else sql[:30]}' at line 1"
    if "already exists" in msg:
        return f"ERROR 1050 (42S01): {msg.capitalize()}"
    return f"ERROR 1105 (HY000): {msg}"


def processlist(store, cluster, my):
    rows = list(my["processlist"])
    php = store.get("Deployment", "php-api", "backend", cluster)
    ready = php["status"].get("readyReplicas", 0) if php else 0
    pid = 100
    for p in range(ready):
        for i in range(my.get("pool_per_pod", 10)):
            pid += 1
            rows.append({"id": pid, "user": "app", "host": f"10.244.{p + 1}.{20 + p}:{40000 + i}", "db": "tienda", "command": "Sleep",
                         "time": random.randint(0, 30), "state": "", "info": None})
    return rows


class Client:
    def __init__(self, sess, cluster, user, database, via):
        self.sess, self.cluster, self.user, self.db, self.via = sess, cluster, user, database, via
        self.my = _server(sess.store, cluster)
        self.is_root = user == "root"

    def reload(self):
        self.my = _server(self.sess.store, self.cluster)

    def save(self):
        self.sess.store.put("mysql.server", "mysql", self.my, "data", self.cluster)

    def need_priv(self, what="SUPER"):
        if not self.is_root:
            raise Fail(f"ERROR 1227 (42000): Access denied; you need (at least one of) the {what} privilege(s) for this operation")

    def var(self, name):
        v = self.my["variables"]
        if name == "version":
            return self.my["version"]
        if name not in v:
            raise Fail(f"ERROR 1193 (HY000): Unknown system variable '{name}'")
        return v[name]

    def run(self, sql, batch=False, skip_names=False, vertical=False):
        out = []
        for stmt in split_sql(sql):
            r = self.one(stmt)
            if r is None:
                continue
            if isinstance(r, str):
                out.append(r)
                continue
            headers, rows, extra = r
            if batch:
                if not skip_names and headers:
                    out.append("\t".join(headers))
                out += ["\t".join("NULL" if v is None else str(v) for v in row) for row in rows]
            elif vertical or stmt.rstrip().endswith("\\G"):
                for i, row in enumerate(rows, 1):
                    out.append(f"*************************** {i}. row ***************************")
                    w = max(len(h) for h in headers)
                    out += [f"{h:>{w}}: {'NULL' if v is None else v}" for h, v in zip(headers, row)]
                out.append(f"{len(rows)} row{'s' if len(rows) != 1 else ''} in set (0.00 sec)\n")
            elif rows:
                out.append(ascii_table(headers, rows))
                out.append(f"{len(rows)} row{'s' if len(rows) != 1 else ''} in set (0.0{random.randint(0, 9)} sec)\n")
            else:
                out.append(extra or "Empty set (0.00 sec)\n")
        return join(out)

    def one(self, stmt):
        s = stmt.strip().rstrip(";").strip()
        if s.endswith("\\G"):
            s = s[:-2].strip()
        if not s:
            return None
        low = s.lower()
        my = self.my
        m = re.fullmatch(r"use\s+`?(\w+)`?", s, re.I)
        if m:
            if m.group(1) not in my["databases"] and m.group(1) not in SYSTEM_DBS:
                raise Fail(f"ERROR 1049 (42000): Unknown database '{m.group(1)}'")
            if not self.is_root and m.group(1) not in ("tienda",):
                raise Fail(f"ERROR 1044 (42000): Access denied for user '{self.user}'@'%' to database '{m.group(1)}'")
            self.db = m.group(1)
            return "Database changed"
        if low in ("show databases", "show schemas"):
            dbs = (SYSTEM_DBS + sorted(my["databases"])) if self.is_root else ["information_schema", "performance_schema"] + [d for d in my["databases"] if d == "tienda"]
            return ["Database"], [[d] for d in sorted(dbs)], None
        if low.startswith("show tables"):
            conn = self._conn()
            rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
            return [f"Tables_in_{self.db}"], [list(r) for r in rows], None
        m = re.fullmatch(r"(?:describe|desc|show columns from)\s+`?(\w+)`?", s, re.I)
        if m:
            conn = self._conn()
            cols = conn.execute(f'PRAGMA table_info("{m.group(1)}")').fetchall()
            if not cols:
                raise Fail(f"ERROR 1146 (42S02): Table '{self.db}.{m.group(1)}' doesn't exist")
            return ["Field", "Type", "Null", "Key", "Default", "Extra"], \
                [[c_[1], c_[2].lower() or "text", "NO" if c_[3] else "YES", "PRI" if c_[5] else "", c_[4], "auto_increment" if c_[5] and "int" in c_[2].lower() else ""] for c_ in cols], None
        m = re.fullmatch(r"show\s+create\s+table\s+`?(\w+)`?", s, re.I)
        if m:
            conn = self._conn()
            r = conn.execute("SELECT sql FROM sqlite_master WHERE name=?", (m.group(1),)).fetchone()
            if not r:
                raise Fail(f"ERROR 1146 (42S02): Table '{self.db}.{m.group(1)}' doesn't exist")
            return ["Table", "Create Table"], [[m.group(1), r[0].replace('"', "`") + " ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"]], None
        m = re.fullmatch(r"show\s+(full\s+)?processlist", s, re.I)
        if m or "information_schema.processlist" in low:
            self.need_priv("PROCESS") if not self.is_root and False else None
            rows = processlist(self.sess.store, self.cluster, my)
            rows.append({"id": 9999, "user": self.user, "host": "localhost" if self.via == "local" else "127.0.0.1:52344", "db": self.db,
                         "command": "Query", "time": 0, "state": "init", "info": "show processlist"})
            if not self.is_root:
                rows = [r for r in rows if r["user"] == self.user]
            if "where" in low and "sleep" in low:
                rows = [r for r in rows if r["command"] == "Sleep"]
            return ["Id", "User", "Host", "db", "Command", "Time", "State", "Info"], \
                [[r["id"], r["user"], r["host"], r["db"], r["command"], r["time"], r["state"], r["info"]] for r in rows], None
        m = re.fullmatch(r"show\s+(global\s+|session\s+)?variables(?:\s+like\s+'([^']*)')?", s, re.I)
        if m:
            pat = (m.group(2) or "%").replace("%", ".*").replace("_", ".")
            return ["Variable_name", "Value"], [[k, v] for k, v in sorted(my["variables"].items()) if re.fullmatch(pat, k, re.I)] + \
                ([["version", my["version"]]] if re.fullmatch(pat, "version") else []), None
        m = re.fullmatch(r"show\s+(global\s+|session\s+)?status(?:\s+like\s+'([^']*)')?", s, re.I)
        if m:
            st = dict(my["status"])
            st["Threads_connected"] = my["threads_connected"] + 1
            st["Threads_running"] = random.randint(1, 4)
            st["Max_used_connections"] = max(st.get("Max_used_connections", 0), my["threads_connected"] + 1)
            st["Connections"] = st.get("Questions", 0) // 1000
            pat = (m.group(2) or "%").replace("%", ".*").replace("_", ".")
            return ["Variable_name", "Value"], [[k, v] for k, v in sorted(st.items()) if re.fullmatch(pat, k, re.I)], None
        if re.fullmatch(r"show\s+(slave|replica)\s+status", s, re.I):
            rp = my["replica"]
            if not rp["enabled"]:
                return ["Replica_IO_State"], [], "Empty set (0.00 sec)\n"
            return ["Replica_IO_State", "Source_Host", "Replica_IO_Running", "Replica_SQL_Running", "Seconds_Behind_Source", "Last_Error"], \
                [["Waiting for source to send event", rp["source"], rp["io_running"], rp["sql_running"], rp["seconds_behind"], ""]], None
        if re.fullmatch(r"show\s+(master|binary\s+log)\s+status", s, re.I):
            return ["File", "Position", "Binlog_Do_DB", "Binlog_Ignore_DB"], [["binlog.000142", 48213, "", ""]], None
        if re.fullmatch(r"show\s+engine\s+innodb\s+status", s, re.I):
            self.need_priv("PROCESS")
            return ["Type", "Name", "Status"], [["InnoDB", "", "=====================================\nLATEST DETECTED DEADLOCK\n------------------------\n(none)\n"
                                                                     f"Buffer pool size   {my['variables']['innodb_buffer_pool_size'] // 16384}\nHistory list length 12\n"]], None
        m = re.fullmatch(r"show\s+grants(?:\s+for\s+'?(\w+)'?@'?([\w%.]+)'?)?", s, re.I)
        if m:
            key = f"{m.group(1)}@{m.group(2)}" if m.group(1) else f"{self.user}@%" if f"{self.user}@%" in my["users"] else f"{self.user}@localhost"
            if key not in my["users"]:
                raise Fail(f"ERROR 1141 (42000): There is no such grant defined for user '{key.split('@')[0]}' on host '{key.split('@')[1]}'")
            if m.group(1) and m.group(1) != self.user:
                self.need_priv("SELECT on mysql")
            return [f"Grants for {key.replace('@', '@')}"], [[g] for g in my["users"][key]["grants"]], None
        m = re.fullmatch(r"set\s+(?:global|persist)\s+(\w+)\s*=\s*'?([\w.\-]+)'?", s, re.I) or re.fullmatch(r"set\s+@@global\.(\w+)\s*=\s*'?([\w.\-]+)'?", s, re.I)
        if m:
            self.need_priv("SUPER or SYSTEM_VARIABLES_ADMIN")
            name, val = m.group(1).lower(), m.group(2)
            if name not in my["variables"]:
                raise Fail(f"ERROR 1193 (HY000): Unknown system variable '{name}'")
            cur = my["variables"][name]
            if isinstance(cur, int):
                if not val.isdigit():
                    raise Fail(f"ERROR 1232 (42000): Incorrect argument type to variable '{name}'")
                val = int(val)
                if name == "max_connections" and not (1 <= val <= 100000):
                    raise Fail("ERROR 1231 (42000): Variable 'max_connections' can't be set to the value of '" + str(val) + "'")
            elif val.upper() in ("ON", "OFF", "1", "0"):
                val = "ON" if val.upper() in ("ON", "1") else "OFF"
            my["variables"][name] = val
            self.save()
            self.sess.store.audit(self.cluster, "mysql.set_global", name, str(val))
            self.sess.touch(self.cluster)
            return "Query OK, 0 rows affected (0.00 sec)\n"
        if re.fullmatch(r"set\s+(names|session|@)\S*.*", s, re.I):
            return "Query OK, 0 rows affected (0.00 sec)\n"
        m = re.fullmatch(r"kill\s+(?:connection\s+|query\s+)?(\d+)", s, re.I)
        if m:
            pid = int(m.group(1))
            plist = processlist(self.sess.store, self.cluster, my)
            target = next((p for p in plist if p["id"] == pid), None)
            if not target:
                raise Fail(f"ERROR 1094 (HY000): Unknown thread id: {pid}")
            if target["user"] != self.user:
                self.need_priv("CONNECTION_ADMIN or SUPER")
            if target["user"] == "event_scheduler":
                raise Fail("ERROR 1095 (HY000): You are not owner of thread 8 (es el event scheduler del sistema)")
            my["processlist"] = [p for p in my["processlist"] if p["id"] != pid]
            self.save()
            self.sess.touch(self.cluster)
            return "Query OK, 0 rows affected (0.00 sec)\n"
        m = re.fullmatch(r"select\s+@@(?:global\.)?(\w+)(?:\s*,\s*@@(?:global\.)?(\w+))*", s, re.I)
        if m:
            names = re.findall(r"@@(?:global\.)?(\w+)", s)
            return [f"@@{n}" for n in names], [[self.var(n) for n in names]], None
        if re.fullmatch(r"select\s+version\(\)", s, re.I):
            return ["version()"], [[my["version"]]], None
        if re.fullmatch(r"select\s+(user|current_user)\(\)", s, re.I):
            return [low.split()[1]], [[f"{self.user}@localhost"]], None
        if re.fullmatch(r"select\s+database\(\)", s, re.I):
            return ["database()"], [[self.db]], None
        m = re.fullmatch(r"create\s+database\s+(if\s+not\s+exists\s+)?`?(\w+)`?.*", s, re.I)
        if m:
            self.need_priv("CREATE")
            if m.group(2) in my["databases"]:
                if m.group(1):
                    return "Query OK, 1 row affected, 1 warning (0.00 sec)\n"
                raise Fail(f"ERROR 1007 (HY000): Can't create database '{m.group(2)}'; database exists")
            my["databases"][m.group(2)] = ""
            self.save()
            return "Query OK, 1 row affected (0.01 sec)\n"
        m = re.fullmatch(r"drop\s+database\s+(if\s+exists\s+)?`?(\w+)`?", s, re.I)
        if m:
            self.need_priv("DROP")
            if m.group(2) not in my["databases"]:
                if m.group(1):
                    return "Query OK, 0 rows affected, 1 warning (0.00 sec)\n"
                raise Fail(f"ERROR 1008 (HY000): Can't drop database '{m.group(2)}'; database doesn't exist")
            if self.sess.interactive and m.group(2) == "tienda":
                if self.sess.readline("⚠ Vas a borrar la base de datos de la tienda. Escribe el nombre para confirmar: ").strip() != "tienda":
                    raise Fail("(cancelado)")
            del my["databases"][m.group(2)]
            self.save()
            self.sess.store.audit(self.cluster, "mysql.drop_database", m.group(2))
            return "Query OK, 0 rows affected (0.02 sec)\n"
        m = re.fullmatch(r"create\s+user\s+'(\w+)'@'([\w%.]+)'\s+identified\s+by\s+'([^']+)'", s, re.I)
        if m:
            self.need_priv("CREATE USER")
            key = f"{m.group(1)}@{m.group(2)}"
            if key in my["users"]:
                raise Fail(f"ERROR 1396 (HY000): Operation CREATE USER failed for '{m.group(1)}'@'{m.group(2)}'")
            if len(m.group(3)) < 8:
                raise Fail("ERROR 1819 (HY000): Your password does not satisfy the current policy requirements")
            my["users"][key] = {"password": m.group(3), "grants": [f"GRANT USAGE ON *.* TO `{m.group(1)}`@`{m.group(2)}`"]}
            self.save()
            return "Query OK, 0 rows affected (0.01 sec)\n"
        m = re.fullmatch(r"alter\s+user\s+'(\w+)'@'([\w%.]+)'\s+identified\s+by\s+'([^']+)'", s, re.I)
        if m:
            key = f"{m.group(1)}@{m.group(2)}"
            if m.group(1) != self.user:
                self.need_priv("CREATE USER")
            if key not in my["users"]:
                raise Fail(f"ERROR 1396 (HY000): Operation ALTER USER failed for '{m.group(1)}'@'{m.group(2)}'")
            my["users"][key]["password"] = m.group(3)
            self.save()
            return "Query OK, 0 rows affected (0.01 sec)\n"
        m = re.fullmatch(r"grant\s+(.+?)\s+on\s+(\S+)\s+to\s+'(\w+)'@'([\w%.]+)'", s, re.I)
        if m:
            self.need_priv("GRANT OPTION")
            key = f"{m.group(3)}@{m.group(4)}"
            if key not in my["users"]:
                raise Fail(f"ERROR 1410 (42000): You are not allowed to create a user with GRANT")
            my["users"][key]["grants"].append(f"GRANT {m.group(1).upper()} ON {m.group(2)} TO `{m.group(3)}`@`{m.group(4)}`")
            self.save()
            return "Query OK, 0 rows affected (0.01 sec)\n"
        m = re.fullmatch(r"drop\s+user\s+'(\w+)'@'([\w%.]+)'", s, re.I)
        if m:
            self.need_priv("CREATE USER")
            key = f"{m.group(1)}@{m.group(2)}"
            if key not in my["users"]:
                raise Fail(f"ERROR 1396 (HY000): Operation DROP USER failed for '{m.group(1)}'@'{m.group(2)}'")
            del my["users"][key]
            self.save()
            return "Query OK, 0 rows affected (0.01 sec)\n"
        if re.fullmatch(r"select\s+user\s*,\s*host\s+from\s+mysql\.user.*", s, re.I):
            self.need_priv("SELECT on mysql.user")
            return ["user", "host"], [k.split("@") for k in my["users"]] + [["mysql.sys", "localhost"]], None
        if re.fullmatch(r"flush\s+(privileges|tables|logs|status|hosts)", s, re.I):
            self.need_priv("RELOAD")
            return "Query OK, 0 rows affected (0.00 sec)\n"
        if low.startswith("explain "):
            inner = s[8:]
            conn = self._conn()
            try:
                plan = conn.execute("EXPLAIN QUERY PLAN " + to_sqlite(inner)).fetchall()
            except sqlite3.Error as e:
                raise Fail(_mysql_err(e, inner))
            rows = []
            for i, p in enumerate(plan, 1):
                detail = p[3]
                tbl = re.search(r"(?:SCAN|SEARCH) (\w+)", detail)
                full = detail.startswith("SCAN")
                rows.append([i, "SIMPLE", tbl.group(1) if tbl else None, "ALL" if full else "ref", None if full else "idx", 50 if full else 1,
                             "Using where" if "where" in inner.lower() else None])
            return ["id", "select_type", "table", "type", "key", "rows", "Extra"], rows, None
        if low.startswith(("select", "insert", "update", "delete", "create table", "drop table", "alter table", "create index", "truncate", "with", "replace", "create view")):
            qual = sorted({m_.group(1) for m_ in re.finditer(r"`?(\w+)`?\.`?\w+`?", s) if m_.group(1) in self.my["databases"]})
            if qual and (not self.db or self.db == qual[0]) and len(qual) == 1:
                prev = self.db
                self.db = qual[0]
                try:
                    return self.one(re.sub(rf"`?\b{qual[0]}`?\.", "", s))
                finally:
                    self.db = prev
            if not self.db:
                raise Fail("ERROR 1046 (3D000): No database selected")
            if self.my["variables"].get("read_only") == "ON" and not low.startswith(("select", "with")) and not self.is_root:
                raise Fail("ERROR 1290 (HY000): The MySQL server is running with the --read-only option so it cannot execute this statement")
            if not self.is_root and low.startswith(("create", "drop", "alter", "truncate")):
                raise Fail(f"ERROR 1142 (42000): {low.split()[0].upper()} command denied to user '{self.user}'@'%' for table")
            if low.startswith("delete") and " where " not in f" {low} " and self.sess.interactive:
                pass
            conn = self._conn()
            q = to_sqlite(s)
            if low.startswith("truncate"):
                q = re.sub(r"truncate\s+(table\s+)?", "DELETE FROM ", q, flags=re.I)
            try:
                cur = conn.execute(q)
            except sqlite3.Error as e:
                raise Fail(_mysql_err(e, s))
            if low.startswith(("select", "with")):
                headers = [d[0] for d in cur.description]
                rows = [list(r) for r in cur.fetchall()]
                return headers, rows, None
            conn.commit()
            save_db(self.sess.store, self.cluster, self.db, conn)
            self.reload()
            n = cur.rowcount if cur.rowcount >= 0 else 0
            return f"Query OK, {n} row{'s' if n != 1 else ''} affected (0.01 sec)\n" + (f"Rows matched: {n}  Changed: {n}  Warnings: 0\n" if low.startswith("update") else "")
        if low in ("status", "\\s"):
            return join(["--------------", f"mysql  Ver 8.0.36 for Linux on x86_64 (MySQL Community Server - GPL)", "",
                         f"Current database:\t{self.db or ''}", f"Current user:\t\t{self.user}@localhost", f"Server version:\t\t{my['version']} MySQL Community Server - GPL",
                         f"Uptime:\t\t\t{my['status']['Uptime'] // 86400} days", f"Threads: {my['threads_connected'] + 1}  Questions: {my['status']['Questions']}  Slow queries: {my['status']['Slow_queries']}",
                         "--------------"])
        if low in ("help", "\\h", "?"):
            return "Comandos útiles: SHOW DATABASES; USE db; SHOW TABLES; DESCRIBE t; SHOW PROCESSLIST; SHOW VARIABLES LIKE 'max_conn%';\n" \
                   "SHOW GLOBAL STATUS LIKE 'Threads%'; SET GLOBAL max_connections=300; KILL <id>; SHOW GRANTS; EXPLAIN SELECT ...; exit"
        raise Fail(f"ERROR 1064 (42000): You have an error in your SQL syntax; check the manual that corresponds to your MySQL server version for the right syntax to use near '{s[:40]}' at line 1")

    def _conn(self):
        if not self.db:
            raise Fail("ERROR 1046 (3D000): No database selected")
        if self.db in SYSTEM_DBS:
            raise Fail("ERROR 1044 (42000): (simulador) las bases de sistema no son consultables; usa SHOW ...")
        return open_db(self.sess.store, self.cluster, self.db)


def split_sql(sql):
    out, buf, q = [], [], None
    for ch in sql:
        if q:
            buf.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "'\"`":
            q = ch
        if ch == ";":
            out.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if "".join(buf).strip():
        out.append("".join(buf))
    return [s for s in out if s.strip() and not s.strip().startswith("--")]


def connect_mysql(sess, o, prog="mysql"):
    host, port = o.get("h"), int(o.get("P") or 3306)
    if sess.host["type"] == "workstation" and host in (None, "localhost") and not o.get("protocol"):
        raise Fail("ERROR 2002 (HY000): Can't connect to local MySQL server through socket '/var/run/mysqld/mysqld.sock' (2)\n"
                   "(pista: con port-forward usa TCP: -h 127.0.0.1 -P <puerto>)")
    cluster, via = locate(sess, host, port, "mysql", f"ERROR 2003 (HY000): Can't connect to MySQL server on '{host or 'localhost'}:{port}'")
    my = _server(sess.store, cluster)
    user = o.get("u") or ("root" if sess.host["type"] == "pod" else sess.username)
    pw = o.get("p")
    if pw is None and o.get("ask_pw"):
        pw = sess.read_secret("Enter password: ")
    if pw is None:
        pw = sess.env.get("MYSQL_PWD")
        if pw is None and sess.host["type"] == "pod":
            from .kubectl import pod_env
            pw = pod_env(sess, sess.host).get("MYSQL_ROOT_PASSWORD") if user == "root" else None
    key = next((k for k in (f"{user}@%", f"{user}@localhost") if k in my["users"]), None)
    if not key or (key.endswith("@localhost") and via != "local") or my["users"][key]["password"] != (pw or ""):
        raise Fail(f"ERROR 1045 (28000): Access denied for user '{user}'@'{'localhost' if via == 'local' else '10.244.0.1'}' (using password: {'YES' if pw else 'NO'})")
    if my["threads_connected"] >= my["variables"]["max_connections"]:
        if user != "root" or my["threads_connected"] > my["variables"]["max_connections"]:
            raise Fail("ERROR 1040 (HY000): Too many connections")
    return Client(sess, cluster, user, o.get("D"), via)


MYSQL_FLAGS = dict(values={"u": ["-u", "--user"], "h": ["-h", "--host"], "P": ["-P", "--port"], "e": ["-e", "--execute"], "D": ["-D", "--database"],
                           "protocol": ["--protocol"], "default-character-set": ["--default-character-set"], "ssl-mode": ["--ssl-mode"]},
                   bools={"B": ["-B", "--batch", "-s", "--silent"], "N": ["-N", "--skip-column-names"], "t": ["-t", "--table"], "E": ["-E", "--vertical"],
                          "v": ["-v", "--verbose"], "f": ["-f", "--force"], "A": ["-A", "--no-auto-rehash"], "r": ["-r", "--raw"]})


def _parse_mysql_args(args):
    """-p sin valor pide contraseña; -pSecret / --password=Secret la da (como mysql real)."""
    pw, ask, rest = None, False, []
    for a in args:
        if a in ("-p", "--password"):
            ask = True
        elif a.startswith("--password="):
            pw = a.split("=", 1)[1]
        elif a.startswith("-p") and not a.startswith("--") and len(a) > 2:
            pw = a[2:]
        else:
            rest.append(a)
    pos, o, _ = parse_flags(rest, **MYSQL_FLAGS, cmd="mysql")
    o["p"], o["ask_pw"] = pw, ask
    if pos and not o["D"]:
        o["D"] = pos[0]
    return pos, o


@command("mysql", help="Cliente MySQL", usage="mysql -h 127.0.0.1 -P 3306 -u root -p [db] [-e 'SQL']", area=A)
def mysql(sess, args, stdin):
    if "--version" in args or "-V" in args:
        return "mysql  Ver 8.0.36 for Linux on x86_64 (MySQL Community Server - GPL)"
    pos, o = _parse_mysql_args(args)
    if o["ask_pw"] and stdin and not sess.interactive:
        pass
    cl = connect_mysql(sess, o)
    if o["e"] is not None:
        return cl.run(o["e"], batch=o["B"] and not o["t"], skip_names=o["N"], vertical=o["E"])
    if stdin:
        return cl.run(stdin, batch=not o["t"], skip_names=o["N"])
    if not sess.interactive:
        return ""
    print(f"Welcome to the MySQL monitor.  Commands end with ; or \\g.\nYour MySQL connection id is {random.randint(1000, 9000)}\n"
          f"Server version: {cl.my['version']} MySQL Community Server - GPL\n\nType 'help;' or '\\h' for help.\n")
    return repl(sess, lambda: f"mysql [{cl.db or '(none)'}]> ", lambda st: cl.run(st, vertical=st.rstrip().endswith("\\G")), "    -> ", ";")


@command("mysqladmin", help="Administración de MySQL", usage="mysqladmin -h 127.0.0.1 -u root -p ping|status|processlist|variables|kill ID", area=A)
def mysqladmin(sess, args, stdin):
    pos, o = _parse_mysql_args(args)
    if o["D"]:
        pos = pos
    if not pos:
        raise Fail("mysqladmin: (simulador) indica un comando: ping, status, processlist, variables, extended-status, kill, flush-privileges, version")
    cl = connect_mysql(sess, {**o, "D": None})
    cmd = pos[0]
    if cmd == "ping":
        return "mysqld is alive"
    if cmd == "status":
        my = cl.my
        return f"Uptime: {my['status']['Uptime']}  Threads: {my['threads_connected'] + 1}  Questions: {my['status']['Questions']}  Slow queries: {my['status']['Slow_queries']}  Opens: 812  Open tables: 400  Queries per second avg: 46.4"
    if cmd == "version":
        return f"mysqladmin  Ver 8.0.36\nServer version\t\t{cl.my['version']}\nUptime:\t\t\t{cl.my['status']['Uptime'] // 86400} days"
    if cmd == "processlist":
        return cl.run("SHOW PROCESSLIST")
    if cmd == "variables":
        return cl.run("SHOW VARIABLES")
    if cmd == "extended-status":
        return cl.run("SHOW GLOBAL STATUS")
    if cmd == "kill":
        if len(pos) < 2:
            raise Fail("mysqladmin: kill requires an argument")
        return join(cl.run(f"KILL {i}") and "" for i in pos[1].split(","))
    if cmd in ("flush-privileges", "reload", "flush-hosts", "flush-logs"):
        cl.need_priv("RELOAD")
        return ""
    if cmd == "shutdown":
        raise Fail("mysqladmin: (simulador) shutdown deshabilitado: reinicia el pod con kubectl si lo necesitas")
    raise Fail(f"mysqladmin: Unknown command: '{cmd}'")


@command("mysqldump", help="Volcado lógico de MySQL", usage="mysqldump -h 127.0.0.1 -u root -p --single-transaction tienda > tienda.sql", area=A)
def mysqldump(sess, args, stdin):
    flags = [a for a in args if a in ("--single-transaction", "--routines", "--triggers", "--no-data", "--all-databases", "-A", "--quick", "--set-gtid-purged=OFF", "--no-tablespaces")]
    pos, o = _parse_mysql_args([a for a in args if a not in flags])
    cl = connect_mysql(sess, {**o, "D": None})
    dbs = list(cl.my["databases"]) if ("--all-databases" in flags or "-A" in flags) else pos[:1]
    if not dbs:
        raise Fail("Usage: mysqldump [OPTIONS] database [tables]\nOR     mysqldump [OPTIONS] --databases [OPTIONS] DB1 [DB2 DB3...]\nOR     mysqldump [OPTIONS] --all-databases [OPTIONS]")
    tables = pos[1:]
    out = [f"-- MySQL dump 10.13  Distrib 8.0.36, for Linux (x86_64)", f"--", f"-- Host: {o['h'] or 'localhost'}    Database: {dbs[0]}",
           "-- ------------------------------------------------------", f"-- Server version\t{cl.my['version']}", ""]
    warn = "" if "--single-transaction" in flags else "Warning: sin --single-transaction se bloquean las tablas InnoDB durante el volcado (en prod usa --single-transaction)"
    for db in dbs:
        if db not in cl.my["databases"]:
            raise Fail(f"mysqldump: Got error: 1049: Unknown database '{db}' when selecting the database")
        if len(dbs) > 1:
            out += [f"CREATE DATABASE /*!32312 IF NOT EXISTS*/ `{db}`;", f"USE `{db}`;", ""]
        for line in cl.my["databases"][db].splitlines():
            if tables and not any(f'"{t}"' in line or f" {t} " in line or f"TABLE {t}" in line or f"INTO {t}" in line for t in tables):
                continue
            if "--no-data" in flags and line.upper().startswith("INSERT"):
                continue
            out.append(line.replace('"', "`"))
    out.append(f"-- Dump completed on {now_iso().replace('T', ' ')[:19]}")
    return Result(join(out), warn, 0)


@command("mysqlcheck", help="Comprueba/repara/optimiza tablas", usage="mysqlcheck -h 127.0.0.1 -u root -p --check tienda", area=A)
def mysqlcheck(sess, args, stdin):
    flags = [a for a in args if a in ("--check", "-c", "--analyze", "-a", "--optimize", "-o", "--repair", "-r", "--all-databases", "-A")]
    pos, o = _parse_mysql_args([a for a in args if a not in flags])
    cl = connect_mysql(sess, {**o, "D": None})
    dbs = list(cl.my["databases"]) if ("--all-databases" in flags or "-A" in flags) else pos[:1]
    if not dbs:
        raise Fail("Usage: mysqlcheck [OPTIONS] database [tables]")
    out = []
    for db in dbs:
        conn = open_db(sess.store, cl.cluster, db)
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            if "--optimize" in flags or "-o" in flags:
                out.append(f"{db}.{t}\nnote     : Table does not support optimize, doing recreate + analyze instead\nstatus   : OK")
            else:
                out.append(f"{db}.{t:<40} OK")
    return join(out)


@command("mysqlimport", help="Importa ficheros de texto en tablas", usage="mysqlimport -h 127.0.0.1 -u root -p --local tienda products.txt", area=A)
def mysqlimport(sess, args, stdin):
    flags = [a for a in args if a.startswith("--fields") or a in ("--local", "-L", "--ignore-lines=1", "--replace", "--ignore")]
    pos, o = _parse_mysql_args([a for a in args if a not in flags])
    if len(pos) < 2:
        raise Fail("Usage: mysqlimport [OPTIONS] database textfile...")
    cl = connect_mysql(sess, {**o, "D": pos[0]})
    sep = ","
    for f in flags:
        if f.startswith("--fields-terminated-by="):
            sep = f.split("=", 1)[1].strip("'\"").replace("\\t", "\t")
    out = []
    for path in pos[1:]:
        table = path.rsplit("/", 1)[-1].split(".")[0]
        data = sess.vfs.read(sess.path(path), "mysqlimport")
        lines = [l for l in data.splitlines() if l.strip()]
        if "--ignore-lines=1" in flags:
            lines = lines[1:]
        conn = open_db(sess.store, cl.cluster, pos[0])
        n = 0
        for l in lines:
            vals = l.split(sep)
            try:
                conn.execute(f'INSERT {"OR REPLACE " if "--replace" in flags else "OR IGNORE " if "--ignore" in flags else ""}INTO "{table}" VALUES({",".join("?" * len(vals))})', vals)
                n += 1
            except sqlite3.Error as e:
                raise Fail(f"mysqlimport: Error: {_mysql_err(e, l)}, when using table: {table}")
        conn.commit()
        save_db(sess.store, cl.cluster, pos[0], conn)
        out.append(f"{pos[0]}.{table}: Records: {n}  Deleted: 0  Skipped: 0  Warnings: 0")
    return join(out)
