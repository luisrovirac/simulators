"""Herramientas de datos, mensajería y MLOps.

- PostgreSQL (psql, pg_dump, pg_restore, pg_isready) con PostGIS simulado sobre SQLite.
- Oracle (sqlplus, rman), SQL Server / Azure SQL (sqlcmd).
- Kafka (kafka-topics, kafka-console-producer/consumer, kafka-consumer-groups) y Apache Pulsar (pulsar-admin, pulsar-client).
- Spark (spark-submit, pyspark), parquet-tools, MLflow, Databricks CLI (clusters, jobs, bundles, Unity Catalog).
- Keycloak (kcadm.sh).

Todo el estado vive en sess.state["datatools"] (se siembra perezosamente) y en el VFS del usuario, así que los cambios
(tablas, topics, offsets, backups, realms, experimentos...) persisten entre sesiones.
"""
import json
import math
import posixpath
import random
import re
import sqlite3
import uuid

from . import command, COMMANDS
from ._ds import repl
from ..util import Fail, Result, parse_flags, now, now_iso, table
from .linux import join

A_DATA = "Datos y mensajería"
A_ML = "Desarrollo y MLOps"


def soft_command(*names, **kw):
    """Registra sólo los nombres libres: no pisa comandos de otros módulos."""
    free = [n for n in names if n not in COMMANDS]

    def deco(fn):
        def wrapper(sess, args, stdin):
            _seed_all(sess)
            return fn(sess, args, stdin)
        wrapper.__name__ = fn.__name__
        wrapper.__doc__ = fn.__doc__
        return command(*free, **kw)(wrapper) if free else fn
    return deco


def _seed_all(sess):
    """Siembra una vez (en la estación) el estado y los ficheros de ayuda de todo el laboratorio de datos."""
    if sess.host["type"] != "workstation" or _st(sess).get("seeded_v1"):
        return
    for f in (_pg, _ora, _mssql, _kafka, _pulsar, _mlflow, _dbx, _kc, _data_seed):
        f(sess)
    _ensure_file(sess.vfs, f"{sess.home}/data/README-datos.txt", """Laboratorio de datos, mensajería y MLOps
========================================
PostgreSQL 16 + PostGIS   pg-01 (primario, 10.20.0.12) / pg-02 (réplica, 10.20.0.22)   credenciales en ~/.pgpass
                          psql -h pg-01 -U postgres -d gis -c 'SELECT PostGIS_Version()'
Oracle 19c                ora-01:1521 servicios ORCLCDB / ORCLPDB1                    ~/.oracle/tnsnames.ora
                          sqlplus scott/tiger@//ora-01:1521/ORCLPDB1 ; rman target sys/Oracle_19c@ORCLCDB
SQL Server 2022           mssql-01 (sa / P@ssw0rd2024!, certificado autofirmado: -C)
Azure SQL                 tienda-sql.database.windows.net (sqladmin / AzSql#2024, BD tienda)
Kafka 3.7 (KRaft)         kafka-01:9092, kafka-02:9092, kafka-03:9092
Pulsar                    pulsar-admin / pulsar-client (tenant tienda)
Spark 3.5                 ~/data/jobs/*.py, ~/data/raw, ~/data/curated (parquet-tools)
MLflow                    export MLFLOW_TRACKING_URI=http://mlflow.lab.local:5000 ; proyecto ~/ml/churn-model
Databricks                databricks configure --host https://adb-4815162342.7.azuredatabricks.net (token dapi...)
                          bundle de ejemplo: ~/repos/dbx-etl-bundle
Keycloak 25               kcadm.sh config credentials --server http://keycloak:8080 --realm master --user admin (Adm1n#KC)
""", sess.username)
    _st(sess)["seeded_v1"] = True
    sess.save()


# ====================================================================== utilidades comunes
def _st(sess):
    return sess.state.setdefault("datatools", {})


def _hostname(sess):
    h = sess.host
    return h.get("name") or h.get("node") or h.get("pod") or "sre-workstation"


def _on_host(sess, *names):
    h = sess.host
    return h.get("type") not in ("workstation", "pod", "node") and h.get("name") in names


def _home(sess):
    return sess.home if sess.host["type"] == "workstation" else "/root"


def _uid():
    return str(uuid.uuid4())


def _hexid(n=32):
    return uuid.uuid4().hex[:n]


def _expand_short(args, bool_chars, val_chars):
    """-tAc 'sql' -> -t -A -c 'sql' (flags cortos combinados con valor al final)."""
    out = []
    for a in args:
        if re.fullmatch(r"-[A-Za-z0-9]{2,}", a) and all(ch in bool_chars for ch in a[1:-1]) and (a[-1] in bool_chars or a[-1] in val_chars):
            out += ["-" + ch for ch in a[1:]]
        else:
            out.append(a)
    return out


def _strip_comments(sql):
    return "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))


def _split_sql(sql):
    out, buf, q = [], [], None
    for ch in _strip_comments(sql):
        if q:
            buf.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        if ch == ";":
            out.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    if "".join(buf).strip():
        out.append("".join(buf).strip())
    return [s for s in out if s]


def _sqlite_open(dump, funcs=()):
    conn = sqlite3.connect(":memory:")
    for name, nargs, fn in funcs:
        conn.create_function(name, nargs, fn)
    if dump:
        conn.executescript(dump)
    return conn


def _sqlite_dump(conn):
    return "\n".join(l for l in conn.iterdump() if l not in ("BEGIN TRANSACTION;", "COMMIT;") and "sqlite_sequence" not in l)


def _temp_table(conn, name, cols, rows):
    conn.execute(f'DROP TABLE IF EXISTS temp."{name}"')
    conn.execute(f'CREATE TEMP TABLE "{name}" ({", ".join(chr(34) + c_ + chr(34) for c_ in cols)})')
    if rows:
        conn.executemany(f'INSERT INTO temp."{name}" VALUES ({", ".join("?" * len(cols))})', rows)


def _user_tables(conn):
    return [r[0] for r in conn.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        if v == int(v) and abs(v) < 1e15:
            return str(int(v))
        return f"{v:.2f}" if abs(v - round(v, 2)) < 1e-9 else repr(round(v, 6))
    return str(v)


def _first_kw(stmt):
    m = re.match(r"\s*(\w+)", stmt)
    return m.group(1).upper() if m else ""


def _vfs_read(sess, path, prog):
    return sess.vfs.read(sess.path(path), prog)


def _vfs_write(sess, path, content, prog="bash"):
    sess.vfs.write(sess.path(path), content, owner=sess.file_owner(), prog=prog, make_parents=True)


def _ensure_file(vfs, path, content, owner, mode="644"):
    if not vfs.exists(path):
        vfs.write(path, content, owner=owner, mode=mode, make_parents=True)


# ---------------------------------------------------------------- PostGIS (puntos WKT en TEXT)
def _pt(g):
    if g is None:
        return None
    m = re.search(r"POINT\s*\(\s*(-?[\d.]+(?:e-?\d+)?)\s+(-?[\d.]+(?:e-?\d+)?)\s*\)", str(g), re.I)
    return (float(m.group(1)), float(m.group(2))) if m else None


def _num(x):
    return ("%.6f" % x).rstrip("0").rstrip(".")


def _hav(a, b):
    if not a or not b:
        return None
    r = 6371008.8
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(h)), 3)


def _planar(a, b):
    if not a or not b:
        return None
    return math.hypot(a[0] - b[0], a[1] - b[1])


PG_VERSION = "PostgreSQL 16.2 on x86_64-pc-linux-gnu, compiled by gcc (GCC) 8.5.0 20210514 (Red Hat 8.5.0-20), 64-bit"
POSTGIS_VERSION = "3.4 USE_GEOS=1 USE_PROJ=1 USE_STATS=1"

PG_FUNCS = [
    ("version", 0, lambda: PG_VERSION),
    ("postgis_version", 0, lambda: POSTGIS_VERSION),
    ("postgis_full_version", 0, lambda: 'POSTGIS="3.4.2 c19ce56" [EXTENSION] PGSQL="160" GEOS="3.12.1-CAPI-1.18.1" PROJ="9.3.1" LIBXML="2.9.13" LIBJSON="0.15" LIBPROTOBUF="1.4.1" WAGYU="0.5.0 (Internal)"'),
    ("now", 0, lambda: now().strftime("%Y-%m-%d %H:%M:%S.%f+00")),
    ("st_makepoint", 2, lambda x, y: f"POINT({_num(x)} {_num(y)})"),
    ("st_point", 2, lambda x, y: f"POINT({_num(x)} {_num(y)})"),
    ("st_setsrid", 2, lambda g, s: g),
    ("st_transform", 2, lambda g, s: g),
    ("st_geomfromtext", 1, lambda w: w),
    ("st_geomfromtext", 2, lambda w, s: w),
    ("st_astext", 1, lambda g: g),
    ("st_asgeojson", 1, lambda g: json.dumps({"type": "Point", "coordinates": list(_pt(g))}) if _pt(g) else None),
    ("st_x", 1, lambda g: _pt(g)[0] if _pt(g) else None),
    ("st_y", 1, lambda g: _pt(g)[1] if _pt(g) else None),
    ("st_srid", 1, lambda g: 4326),
    ("geometrytype", 1, lambda g: "POINT" if _pt(g) else None),
    ("st_isvalid", 1, lambda g: 1 if _pt(g) else 0),
    ("st_distance", 2, lambda a, b: _planar(_pt(a), _pt(b))),
    ("st_distancesphere", 2, lambda a, b: _hav(_pt(a), _pt(b))),
    ("st_distancespheroid", 2, lambda a, b: _hav(_pt(a), _pt(b))),
    ("st_distance_geog", 2, lambda a, b: _hav(_pt(a), _pt(b))),
    ("st_dwithin", 3, lambda a, b, d: int((_planar(_pt(a), _pt(b)) or 1e18) <= d)),
    ("st_dwithin_geog", 3, lambda a, b, d: int((_hav(_pt(a), _pt(b)) or 1e18) <= d)),
    ("pg_size_pretty", 1, lambda n: f"{int(n) // 1024} kB" if n and int(n) < 10 * 1024 * 1024 else f"{int(n or 0) // (1024 * 1024)} MB"),
    ("pg_is_in_recovery", 0, lambda: "f"),
    ("set_config", 3, lambda a, b, c_: b),
    ("gen_random_uuid", 0, lambda: _uid()),
    ("pg_postmaster_start_time", 0, lambda: "2026-12-01 06:00:12.311+00"),
    ("inet_server_addr", 0, lambda: "10.20.0.12"),
]

# ====================================================================== PostgreSQL
PG_HOSTS = {"pg-01", "pg-01.lab.local", "10.20.0.12", "rhel8-db01", "rhel8-db01.lab.local"}
PG_REPLICA = {"pg-02", "pg-02.lab.local", "10.20.0.22"}
PG_SUPER_PW = "PgS3cret!"

ORDERS_SQL = """CREATE TABLE customers (id INTEGER PRIMARY KEY, name VARCHAR(100) NOT NULL, email VARCHAR(150) UNIQUE, country CHAR(2), created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
INSERT INTO customers VALUES(1,'Ana Torres','ana@tienda.io','ES','2026-01-10 10:00:00');
INSERT INTO customers VALUES(2,'Luis Rovira','luis@tienda.io','ES','2026-02-02 12:30:00');
INSERT INTO customers VALUES(3,'María Pérez','maria@tienda.io','VE','2026-03-15 09:12:00');
INSERT INTO customers VALUES(4,'John Smith','john@shop.com','US','2026-04-01 18:45:00');
INSERT INTO customers VALUES(5,'Camila Gómez','camila@tienda.io','CO','2026-05-20 08:00:00');
INSERT INTO customers VALUES(6,'Pedro Alves','pedro@loja.pt','PT','2026-06-11 16:20:00');
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id), total NUMERIC(10,2), status VARCHAR(20), created_at TIMESTAMP);
CREATE INDEX idx_orders_customer ON orders(customer_id);
""" + "\n".join(f"INSERT INTO orders VALUES({i},{(i % 6) + 1},{round(19.9 + i * 13.37, 2)},'{['PAID', 'SHIPPED', 'PENDING', 'CANCELLED'][i % 4]}','2026-11-{(i % 28) + 1:02d} 10:{i:02d}:00');" for i in range(1, 13))

CITIES = [("Madrid", "ES", 3332035, -3.7038, 40.4168), ("Barcelona", "ES", 1636762, 2.1734, 41.3851), ("Valencia", "ES", 800215, -0.3763, 39.4699),
          ("Sevilla", "ES", 684234, -5.9845, 37.3891), ("Bilbao", "ES", 346405, -2.9350, 43.2630), ("Lisboa", "PT", 545923, -9.1393, 38.7223),
          ("Caracas", "VE", 1943901, -66.9036, 10.4806), ("Bogotá", "CO", 7901653, -74.0721, 4.7110)]
GIS_SQL = """CREATE TABLE spatial_ref_sys (srid INTEGER PRIMARY KEY, auth_name VARCHAR(256), auth_srid INTEGER, srtext VARCHAR(2048), proj4text VARCHAR(2048));
INSERT INTO spatial_ref_sys VALUES(4326,'EPSG',4326,'GEOGCS["WGS 84",DATUM["WGS_1984"]]','+proj=longlat +datum=WGS84 +no_defs');
INSERT INTO spatial_ref_sys VALUES(3857,'EPSG',3857,'PROJCS["WGS 84 / Pseudo-Mercator"]','+proj=merc +a=6378137 +b=6378137 +units=m +no_defs');
INSERT INTO spatial_ref_sys VALUES(25830,'EPSG',25830,'PROJCS["ETRS89 / UTM zone 30N"]','+proj=utm +zone=30 +ellps=GRS80 +units=m +no_defs');
CREATE TABLE cities (id INTEGER PRIMARY KEY, name VARCHAR(80) NOT NULL, country CHAR(2), population INTEGER, geom GEOMETRY_POINT_4326);
""" + "\n".join(f"INSERT INTO cities VALUES({i},'{n}','{c_}',{p},'POINT({x} {y})');" for i, (n, c_, p, x, y) in enumerate(CITIES, 1)) + """
CREATE INDEX idx_cities_geom ON cities(geom);
CREATE TABLE stores (id INTEGER PRIMARY KEY, name VARCHAR(80), city_id INTEGER REFERENCES cities(id), geom GEOMETRY_POINT_4326);
INSERT INTO stores VALUES(1,'Tienda Sol',1,'POINT(-3.7033 40.4169)');
INSERT INTO stores VALUES(2,'Tienda Castellana',1,'POINT(-3.6883 40.4530)');
INSERT INTO stores VALUES(3,'Tienda Diagonal',2,'POINT(2.1500 41.3950)');
INSERT INTO stores VALUES(4,'Tienda Ruzafa',3,'POINT(-0.3740 39.4620)');"""


def _pg(sess):
    st = _st(sess)
    if "pg" not in st:
        st["pg"] = {
            "users": {"postgres": {"password": PG_SUPER_PW, "super": True, "createdb": True, "login": True},
                      "app": {"password": "app123", "super": False, "createdb": False, "login": True},
                      "gis_reader": {"password": "gis123", "super": False, "createdb": False, "login": True, "readonly": True},
                      "replicator": {"password": "repl123", "super": False, "createdb": False, "login": True, "replication": True}},
            "dbs": {"postgres": {"owner": "postgres", "sql": "", "ext": ["plpgsql"]},
                    "orders": {"owner": "app", "sql": ORDERS_SQL, "ext": ["plpgsql"]},
                    "gis": {"owner": "postgres", "sql": GIS_SQL, "ext": ["plpgsql", "postgis"]}},
            "settings": {"max_connections": "200", "shared_buffers": "2GB", "work_mem": "16MB", "wal_level": "replica",
                         "max_wal_senders": "10", "listen_addresses": "*", "port": "5432", "server_version": "16.2",
                         "log_min_duration_statement": "500", "effective_cache_size": "6GB", "timezone": "UTC"},
        }
        if sess.host["type"] == "workstation":
            vfs = sess.vfs
            _ensure_file(vfs, f"{sess.home}/.pgpass", f"pg-01:5432:*:postgres:{PG_SUPER_PW}\npg-02:5432:*:postgres:{PG_SUPER_PW}\npg-01:5432:orders:app:app123\npg-01:5432:gis:gis_reader:gis123\n",
                         sess.username, "600")
        sess.save()
    return st["pg"]


def _pg_down(sess):
    svcs = sess.state.get("services", {}).get("server:rhel8-db01", {})
    return svcs.get("postgresql") in ("inactive", "failed")


def _pg_translate(sql):
    s = sql
    if re.search(r"::\s*geography|geography\s*\(", s, re.I):
        s = re.sub(r"\bST_Distance\s*\(", "ST_Distance_geog(", s, flags=re.I)
        s = re.sub(r"\bST_DWithin\s*\(", "ST_DWithin_geog(", s, flags=re.I)
    s = re.sub(r"\b(geometry|geography)\s*\(\s*(\w+)\s*,\s*(\d+)\s*\)", lambda m: f"{m.group(1).upper()}_{m.group(2).upper()}_{m.group(3)}", s, flags=re.I)
    s = re.sub(r"::\s*[a-zA-Z_]\w*(\s+precision)?(\(\d+(?:\s*,\s*\d+)?\))?(\[\])?", "", s)
    s = re.sub(r"\b(BIG|SMALL)?SERIAL\b", "INTEGER", s, flags=re.I)
    s = re.sub(r"\bILIKE\b", "LIKE", s, flags=re.I)
    s = re.sub(r"\bDEFAULT\s+now\(\)", "DEFAULT CURRENT_TIMESTAMP", s, flags=re.I)
    s = re.sub(r"\bDEFAULT\s+(\w+\([^()]*\))", r"DEFAULT (\1)", s, flags=re.I)
    s = re.sub(r"\b(public|pg_catalog)\.", "", s, flags=re.I)
    s = re.sub(r"\binformation_schema\.(tables|columns)\b", r"information_schema_\1", s, flags=re.I)
    s = re.sub(r"\b(current_user|session_user|current_database|current_schema)\b(?!\s*\()", r"\1()", s, flags=re.I)
    s = re.sub(r"^\s*TRUNCATE\s+(TABLE\s+)?", "DELETE FROM ", s, flags=re.I)
    return s


def _pg_err(e, stmt):
    msg = str(e)
    for pat, fmt in [(r"no such table: (?:main\.)?(\w+)", 'ERROR:  relation "{}" does not exist'),
                     (r"no such column: ([\w.]+)", 'ERROR:  column "{}" does not exist'),
                     (r"no such function: (\w+)", "ERROR:  function {}() does not exist\nHINT:  No function matches the given name and argument types. You might need to add explicit type casts."),
                     (r"UNIQUE constraint failed: (\w+)\.(\w+)", 'ERROR:  duplicate key value violates unique constraint "{}_{}_key"'),
                     (r"table (\w+) already exists", 'ERROR:  relation "{}" already exists'),
                     (r"index (\w+) already exists", 'ERROR:  relation "{}" already exists'),
                     (r'near "([^"]*)": syntax error', 'ERROR:  syntax error at or near "{}"'),
                     (r"NOT NULL constraint failed: \w+\.(\w+)", 'ERROR:  null value in column "{}" violates not-null constraint'),
                     (r"FOREIGN KEY constraint failed", "ERROR:  insert or update violates foreign key constraint")]:
        m = re.search(pat, msg)
        if m:
            return fmt.format(*m.groups())
    if "incomplete input" in msg:
        return "ERROR:  syntax error at end of input"
    return f"ERROR:  {msg}"


def pg_table(headers, rows, title=None, tuples=False, unaligned=False, sep="|", expanded=False):
    srows = [[("t" if v is True else "f" if v is False else _fmt(v)) for v in r] for r in rows]
    if unaligned:
        out = [] if tuples else [sep.join(headers)]
        out += [sep.join(r) for r in srows]
        if not tuples:
            out.append(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")
        return join(out)
    if expanded:
        if not rows:
            return "(0 rows)\n"
        w = max(len(h) for h in headers)
        vw = max([len(v) for r in srows for v in r] + [1])
        out = []
        for i, r in enumerate(srows, 1):
            if not tuples:
                tag = f"-[ RECORD {i} ]"
                out.append(tag + "-" * max(0, w + 1 - len(tag)) + "+" + "-" * (vw + 1))
            out += [f"{h.ljust(w)} | {v}" for h, v in zip(headers, r)]
        return join(out)
    widths = [len(h) for h in headers]
    for r in srows:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], len(v))
    numeric = [all(re.fullmatch(r"-?\d+(\.\d+)?", r[i] or "0") for r in srows) and srows for i in range(len(headers))]
    out = []
    if title and not tuples:
        total = sum(widths) + 3 * len(widths) - 1
        out.append(title.center(total).rstrip())
    if not tuples:
        out.append("|".join(f" {h.center(widths[i])} " for i, h in enumerate(headers)).rstrip())
        out.append("+".join("-" * (w + 2) for w in widths))
    for r in srows:
        out.append("|".join(f" {(v.rjust(widths[i]) if numeric[i] else v.ljust(widths[i]))} " for i, v in enumerate(r)).rstrip())
    if not tuples:
        out.append(f"({len(rows)} row{'s' if len(rows) != 1 else ''})")
    return join(out) + ("" if tuples else "\n")


def _pg_coltype(decl, pk):
    d = (decl or "").upper()
    m = re.fullmatch(r"(GEOMETRY|GEOGRAPHY)_(\w+?)_(\d+)", d)
    if m:
        return f"{m.group(1).lower()}({m.group(2).capitalize()},{m.group(3)})"
    if d in ("GEOMETRY", "GEOGRAPHY"):
        return d.lower()
    m = re.fullmatch(r"(VARCHAR|CHARACTER VARYING)\((\d+)\)", d)
    if m:
        return f"character varying({m.group(2)})"
    m = re.fullmatch(r"CHAR\((\d+)\)", d)
    if m:
        return f"character({m.group(1)})"
    if d.startswith("NUMERIC") or d.startswith("DECIMAL"):
        return d.lower().replace("decimal", "numeric")
    return {"INTEGER": "integer", "INT": "integer", "BIGINT": "bigint", "TEXT": "text", "TIMESTAMP": "timestamp without time zone",
            "TIMESTAMPTZ": "timestamp with time zone", "BOOLEAN": "boolean", "BOOL": "boolean", "DATE": "date", "JSONB": "jsonb",
            "JSON": "json", "UUID": "uuid", "REAL": "real", "DOUBLE PRECISION": "double precision", "": "text"}.get(d, d.lower())


class PgClient:
    def __init__(self, sess, user, db, host, opts=None):
        o = opts or {}
        self.sess, self.user, self.db, self.host = sess, user, db, host
        self.replica = host in PG_REPLICA
        self.addr = "10.20.0.22" if self.replica else "10.20.0.12"
        self.expanded = bool(o.get("x"))
        self.tuples = bool(o.get("t"))
        self.unaligned = bool(o.get("A"))
        self.sep = o.get("F") or "|"
        self.echo = bool(o.get("e"))
        self.conn = None
        self.dirty = False
        self.timing = False

    @property
    def srv(self):
        return _pg(self.sess)

    @property
    def uinfo(self):
        return self.srv["users"][self.user]

    def _open(self):
        if self.conn is None:
            d = self.srv["dbs"][self.db]
            sql = d["sql"]
            funcs = PG_FUNCS + [("current_database", 0, lambda: self.db), ("current_user", 0, lambda: self.user),
                                ("session_user", 0, lambda: self.user), ("current_schema", 0, lambda: "public"),
                                ("pg_database_size", 1, lambda n: 8 * 1024 * 1024 + len(self.srv["dbs"].get(n, {}).get("sql", "")) * 40),
                                ("pg_total_relation_size", 1, lambda n: 16384 + 8192 * 4),
                                ("pg_is_in_recovery", 0, lambda: "t" if self.replica else "f")]
            self.conn = _sqlite_open(sql, funcs)
            self._sys_tables()
        return self.conn

    def _sys_tables(self):
        c_ = self.conn
        srv = self.srv
        _temp_table(c_, "pg_stat_activity", ["datid", "datname", "pid", "usename", "application_name", "client_addr", "state", "wait_event_type", "query_start", "query"],
                    [[16384, self.db, 41022, self.user, "psql", "10.10.0.20", "active", None, now_iso(), "SELECT * FROM pg_stat_activity;"],
                     [16385, "orders", 3811, "app", "orders-api", "10.244.1.21", "idle", "Client", now_iso(), "COMMIT"],
                     [16385, "orders", 3812, "app", "orders-api", "10.244.1.22", "idle in transaction", "Client", "2026-12-17T07:02:11Z", "UPDATE orders SET status='PAID' WHERE id=42"],
                     [None, None, 2101, "replicator", "walreceiver", "10.20.0.22", "active", "Activity", now_iso(), ""]])
        _temp_table(c_, "pg_database", ["oid", "datname", "datdba", "encoding", "datcollate", "datallowconn"],
                    [[16380 + i, n, d["owner"], "UTF8", "en_US.UTF-8", 1] for i, (n, d) in enumerate(sorted(srv["dbs"].items()))])
        _temp_table(c_, "pg_roles", ["rolname", "rolsuper", "rolcreatedb", "rolcanlogin", "rolreplication"],
                    [[n, "t" if u.get("super") else "f", "t" if u.get("createdb") else "f", "t" if u.get("login") else "f", "t" if u.get("replication") else "f"]
                     for n, u in sorted(srv["users"].items())])
        _temp_table(c_, "pg_user", ["usename", "usesuper"], [[n, "t" if u.get("super") else "f"] for n, u in sorted(srv["users"].items())])
        _temp_table(c_, "pg_settings", ["name", "setting", "unit", "context"], [[k, v, None, "postmaster"] for k, v in sorted(srv["settings"].items())])
        _temp_table(c_, "pg_extension", ["extname", "extversion"], [[e, {"plpgsql": "1.0", "postgis": "3.4.2"}.get(e, "1.0")] for e in srv["dbs"][self.db]["ext"]])
        _temp_table(c_, "pg_stat_replication", ["pid", "usename", "application_name", "client_addr", "state", "sent_lsn", "replay_lsn", "sync_state", "replay_lag"],
                    [[2101, "replicator", "pg-02", "10.20.0.22", "streaming", "3/5A0012F8", "3/5A0012F8", "async", "00:00:00.000412"]])
        tabs = _user_tables(c_)
        _temp_table(c_, "pg_tables", ["schemaname", "tablename", "tableowner"], [["public", t, srv["dbs"][self.db]["owner"]] for t in tabs])
        _temp_table(c_, "information_schema_tables", ["table_catalog", "table_schema", "table_name", "table_type"], [[self.db, "public", t, "BASE TABLE"] for t in tabs])
        cols = []
        for t in tabs:
            for r in c_.execute(f'PRAGMA main.table_info("{t}")'):
                cols.append([self.db, "public", t, r[1], r[0] + 1, _pg_coltype(r[2], r[5])])
        _temp_table(c_, "information_schema_columns", ["table_catalog", "table_schema", "table_name", "column_name", "ordinal_position", "data_type"], cols)
        _temp_table(c_, "geometry_columns", ["f_table_schema", "f_table_name", "f_geometry_column", "coord_dimension", "srid", "type"],
                    [["public", t, r[1], 2, int(r[2].split("_")[-1]), r[2].split("_")[1]] for t in tabs for r in c_.execute(f'PRAGMA main.table_info("{t}")')
                     if re.fullmatch(r"GEO\w+_\w+_\d+", (r[2] or "").upper())] if "postgis" in srv["dbs"][self.db]["ext"] else [])

    def flush(self):
        if self.conn is not None and self.dirty:
            self.srv["dbs"][self.db]["sql"] = _sqlite_dump(self.conn)
            self.sess.save()
        self.dirty = False

    def close(self):
        self.flush()
        self.conn = None

    # --------------------------------------------------------- script
    def _items(self, text):
        buf, q = [], None
        for line in text.splitlines():
            s = line.strip()
            if not "".join(buf).strip() and s.startswith("\\"):
                yield "meta", s
                continue
            if not "".join(buf).strip() and (not s or s.startswith("--")):
                continue
            for ch in line + "\n":
                if q:
                    buf.append(ch)
                    if ch == q:
                        q = None
                    continue
                if ch in "'\"":
                    q = ch
                if ch == ";":
                    stmt = "".join(buf).strip()
                    buf = []
                    if stmt:
                        yield "sql", stmt
                    continue
                buf.append(ch)
        if "".join(buf).strip():
            yield "sql", "".join(buf).strip()

    def run(self, text, stop=False):
        out, err, rc = [], [], 0
        for kind, item in self._items(text):
            if self.echo:
                out.append(item + (";" if kind == "sql" else "") + "\n")
            try:
                r = self.meta(item) if kind == "meta" else self.stmt(item)
                if r:
                    out.append(r if r.endswith("\n") else r + "\n")
            except Fail as e:
                if e.rc == 99:  # \q
                    break
                err.append(e.msg)
                rc = 3 if stop else 1
                if stop:
                    break
        self.flush()
        return "".join(out), "\n".join(err), rc

    # --------------------------------------------------------- meta-comandos
    def meta(self, line):
        parts = line.split()
        cmd, args = parts[0], parts[1:]
        srv = self.srv
        if cmd in ("\\q", "\\quit"):
            raise Fail("", 99)
        if cmd in ("\\l", "\\l+", "\\list"):
            rows = [[n, d["owner"], "UTF8", "libc", "en_US.UTF-8", "en_US.UTF-8", ""] for n, d in sorted(srv["dbs"].items())]
            rows += [["template0", "postgres", "UTF8", "libc", "en_US.UTF-8", "en_US.UTF-8", "=c/postgres          +\n           |          |          |                 |             |             | postgres=CTc/postgres"],
                     ["template1", "postgres", "UTF8", "libc", "en_US.UTF-8", "en_US.UTF-8", "=c/postgres"]]
            rows.sort()
            rows = [r[:6] + [r[6].split("\n")[0]] for r in rows]
            return pg_table(["Name", "Owner", "Encoding", "Locale Provider", "Collate", "Ctype", "Access privileges"], rows, "List of databases",
                            self.tuples, self.unaligned, self.sep)
        if cmd in ("\\c", "\\connect"):
            if not args:
                return f'You are now connected to database "{self.db}" as user "{self.user}".'
            db = args[0] if args[0] != "-" else self.db
            user = args[1] if len(args) > 1 and args[1] != "-" else self.user
            if db not in srv["dbs"]:
                raise Fail(f'connection to server at "{self.host}", port 5432 failed: FATAL:  database "{db}" does not exist\nPrevious connection kept')
            if user not in srv["users"]:
                raise Fail(f'connection to server at "{self.host}", port 5432 failed: FATAL:  role "{user}" does not exist\nPrevious connection kept')
            self.close()
            self.db, self.user = db, user
            return f'You are now connected to database "{db}" as user "{user}".'
        if cmd in ("\\conninfo",):
            return f'You are connected to database "{self.db}" as user "{self.user}" on host "{self.host}" (address "{self.addr}") at port "5432".\nSSL connection (protocol: TLSv1.3, cipher: TLS_AES_256_GCM_SHA384, compression: off)'
        if cmd in ("\\dt", "\\dt+", "\\d", "\\d+") and (not args or cmd.startswith("\\dt")):
            c_ = self._open()
            tabs = _user_tables(c_)
            pat = args[0].replace("*", "") if args else ""
            rows = [["public", t, "table", srv["dbs"][self.db]["owner"]] for t in tabs if pat in t]
            if not rows:
                return "Did not find any relations." if not pat else f'Did not find any relation named "{args[0]}".'
            return pg_table(["Schema", "Name", "Type", "Owner"], rows, "List of relations", self.tuples, self.unaligned, self.sep)
        if cmd in ("\\d", "\\d+"):
            c_ = self._open()
            t = args[0].replace("public.", "")
            if t not in _user_tables(c_):
                raise Fail(f'Did not find any relation named "{args[0]}".')
            rows = []
            for r in c_.execute(f'PRAGMA main.table_info("{t}")'):
                typ = _pg_coltype(r[2], r[5])
                default = f"nextval('{t}_{r[1]}_seq'::regclass)" if r[5] and typ == "integer" else (r[4] or "")
                rows.append([r[1], typ, "", "not null" if (r[3] or r[5]) else "", default])
            out = pg_table(["Column", "Type", "Collation", "Nullable", "Default"], rows, f'Table "public.{t}"').rstrip("\n").split("\n")
            out = out[:-1]
            idx = [f'    "{t}_pkey" PRIMARY KEY, btree (id)'] if any(r[1] == "id" for r in rows) else []
            for name, sql in c_.execute("SELECT name, sql FROM main.sqlite_master WHERE type='index' AND tbl_name=? AND sql IS NOT NULL", (t,)):
                col = re.search(r"\((.*)\)", sql).group(1)
                kind = "gist" if "geom" in col else "btree"
                idx.append(f'    "{name}" {kind} ({col})')
            if idx:
                out += ["Indexes:"] + idx
            fks = list(c_.execute(f'PRAGMA main.foreign_key_list("{t}")'))
            if fks:
                out += ["Foreign-key constraints:"] + [f'    "{t}_{fk[3]}_fkey" FOREIGN KEY ({fk[3]}) REFERENCES {fk[2]}({fk[4]})' for fk in fks]
            return join(out)
        if cmd in ("\\du", "\\du+", "\\dg"):
            rows = []
            for n, u in sorted(srv["users"].items()):
                attrs = []
                if u.get("super"):
                    attrs = ["Superuser", "Create role", "Create DB", "Replication", "Bypass RLS"]
                else:
                    if u.get("createdb"):
                        attrs.append("Create DB")
                    if u.get("replication"):
                        attrs.append("Replication")
                    if not u.get("login"):
                        attrs.append("Cannot login")
                rows.append([n, ", ".join(attrs)])
            return pg_table(["Role name", "Attributes"], rows, "List of roles", self.tuples, self.unaligned, self.sep).replace("\n(" + str(len(rows)) + " rows)\n", "\n")
        if cmd in ("\\dn", "\\dn+"):
            return pg_table(["Name", "Owner"], [["public", "pg_database_owner"]] + ([["topology", "postgres"]] if "postgis" in srv["dbs"][self.db]["ext"] else []),
                            "List of schemas", self.tuples, self.unaligned, self.sep)
        if cmd in ("\\dx", "\\dx+"):
            desc = {"plpgsql": ("1.0", "pg_catalog", "PL/pgSQL procedural language"), "postgis": ("3.4.2", "public", "PostGIS geometry and geography spatial types and functions")}
            rows = [[e, *desc.get(e, ("1.0", "public", e))] for e in sorted(srv["dbs"][self.db]["ext"])]
            return pg_table(["Name", "Version", "Schema", "Description"], rows, "List of installed extensions", self.tuples, self.unaligned, self.sep)
        if cmd == "\\x":
            val = args[0] if args else ("off" if self.expanded else "on")
            self.expanded = val in ("on", "auto")
            return f"Expanded display is {'on' if self.expanded else 'off'}."
        if cmd == "\\timing":
            self.timing = not self.timing if not args else args[0] == "on"
            return f"Timing is {'on' if self.timing else 'off'}."
        if cmd == "\\t":
            self.tuples = not self.tuples
            return f"Tuples only is {'on' if self.tuples else 'off'}."
        if cmd == "\\a":
            self.unaligned = not self.unaligned
            return f"Output format is {'unaligned' if self.unaligned else 'aligned'}."
        if cmd == "\\echo":
            return " ".join(args)
        if cmd in ("\\i", "\\ir"):
            if not args:
                raise Fail("\\i: missing required argument")
            text = _vfs_read(self.sess, args[0], "psql")
            o, e, rc = self.run(text)
            if e:
                raise Fail(e, out=o)
            return o
        if cmd in ("\\?", "\\h", "\\help"):
            return join(["General", "  \\q                     quit psql", "  \\c[onnect] DBNAME [USER] connect to new database", "  \\conninfo              display information about current connection",
                         "Informational", "  \\l[+]   list databases", "  \\d[+]  [NAME] describe table", "  \\dt    list tables", "  \\du    list roles", "  \\dn    list schemas", "  \\dx    list extensions",
                         "Formatting", "  \\x [on|off]  toggle expanded output", "  \\t  tuples only", "  \\a  unaligned", "  \\timing [on|off]", "Input/Output", "  \\i FILE  execute commands from file", "  \\echo TEXT"])
        raise Fail(f'invalid command {cmd}\nTry \\? for help.')

    # --------------------------------------------------------- SQL
    def _need(self, cond, what):
        if not cond:
            raise Fail(f"ERROR:  permission denied to {what}")

    def stmt(self, stmt):
        srv = self.srv
        s = stmt.strip().rstrip(";").strip()
        low = s.lower()
        u = self.uinfo
        if self.replica and re.match(r"(insert|update|delete|create|drop|alter|truncate|grant|revoke|vacuum)\b", low):
            obj = s.split()[1].upper() if _first_kw(s) in ("CREATE", "DROP", "ALTER") and len(s.split()) > 1 else ""
            raise Fail(f"ERROR:  cannot execute {_first_kw(s)} {obj}".rstrip() + " in a read-only transaction")
        m = re.fullmatch(r"create\s+database\s+\"?(\w+)\"?(?:\s+(?:with\s+)?owner\s*=?\s*\"?(\w+)\"?)?.*", s, re.I | re.S)
        if m:
            self._need(u.get("super") or u.get("createdb"), "create database")
            name = m.group(1).lower()
            if name in srv["dbs"]:
                raise Fail(f'ERROR:  database "{name}" already exists')
            owner = (m.group(2) or self.user).lower()
            if owner not in srv["users"]:
                raise Fail(f'ERROR:  role "{owner}" does not exist')
            srv["dbs"][name] = {"owner": owner, "sql": "", "ext": ["plpgsql"]}
            self.sess.save()
            return "CREATE DATABASE"
        m = re.fullmatch(r"drop\s+database\s+(if\s+exists\s+)?\"?(\w+)\"?.*", s, re.I | re.S)
        if m:
            name = m.group(2).lower()
            if name not in srv["dbs"]:
                if m.group(1):
                    return f'NOTICE:  database "{name}" does not exist, skipping\nDROP DATABASE'
                raise Fail(f'ERROR:  database "{name}" does not exist')
            self._need(u.get("super") or srv["dbs"][name]["owner"] == self.user, f"drop database {name}")
            if name == self.db:
                raise Fail("ERROR:  cannot drop the currently open database")
            if name == "orders":
                raise Fail('ERROR:  database "orders" is being accessed by other users\nDETAIL:  There are 2 other sessions using the database.')
            del srv["dbs"][name]
            self.sess.save()
            return "DROP DATABASE"
        m = re.fullmatch(r"create\s+(user|role)\s+\"?(\w+)\"?(.*)", s, re.I | re.S)
        if m:
            self._need(u.get("super"), "create role")
            name, rest = m.group(2).lower(), m.group(3)
            if name in srv["users"]:
                raise Fail(f'ERROR:  role "{name}" already exists')
            pw = re.search(r"password\s+'([^']*)'", rest, re.I)
            srv["users"][name] = {"password": pw.group(1) if pw else None, "super": bool(re.search(r"\bsuperuser\b", rest, re.I)),
                                  "createdb": bool(re.search(r"\bcreatedb\b", rest, re.I)),
                                  "login": m.group(1).lower() == "user" or bool(re.search(r"\blogin\b", rest, re.I)),
                                  "replication": bool(re.search(r"\breplication\b", rest, re.I))}
            self.sess.save()
            return "CREATE ROLE"
        m = re.fullmatch(r"alter\s+(user|role)\s+\"?(\w+)\"?\s+(.*)", s, re.I | re.S)
        if m:
            name, rest = m.group(2).lower(), m.group(3)
            if name not in srv["users"]:
                raise Fail(f'ERROR:  role "{name}" does not exist')
            self._need(u.get("super") or name == self.user, "alter role")
            pw = re.search(r"password\s+'([^']*)'", rest, re.I)
            if pw:
                srv["users"][name]["password"] = pw.group(1)
            for flag, key in (("superuser", "super"), ("createdb", "createdb"), ("login", "login"), ("replication", "replication")):
                if re.search(rf"\bno{flag}\b", rest, re.I):
                    srv["users"][name][key] = False
                elif re.search(rf"\b{flag}\b", rest, re.I):
                    srv["users"][name][key] = True
            self.sess.save()
            return "ALTER ROLE"
        m = re.fullmatch(r"drop\s+(user|role)\s+(if\s+exists\s+)?\"?(\w+)\"?", s, re.I)
        if m:
            self._need(u.get("super"), "drop role")
            name = m.group(3).lower()
            if name not in srv["users"]:
                if m.group(2):
                    return f'NOTICE:  role "{name}" does not exist, skipping\nDROP ROLE'
                raise Fail(f'ERROR:  role "{name}" does not exist')
            if any(d["owner"] == name for d in srv["dbs"].values()):
                raise Fail(f'ERROR:  role "{name}" cannot be dropped because some objects depend on it\nDETAIL:  owner of database')
            del srv["users"][name]
            self.sess.save()
            return "DROP ROLE"
        if re.match(r"alter\s+(table|database|schema|sequence)\s+\S+\s+owner\s+to\s+", low):
            return f"ALTER {low.split()[1].upper()}"
        if re.match(r"(grant|revoke)\b", low):
            self._need(u.get("super") or srv["dbs"][self.db]["owner"] == self.user, "grant privileges")
            return low.split()[0].upper()
        m = re.fullmatch(r"create\s+extension\s+(if\s+not\s+exists\s+)?\"?(\w+)\"?.*", s, re.I | re.S)
        if m:
            ext = m.group(2).lower()
            if ext not in ("postgis", "pg_stat_statements", "uuid-ossp", "pgcrypto", "postgis_topology", "hstore", "pg_trgm", "vector"):
                raise Fail(f'ERROR:  extension "{ext}" is not available\nDETAIL:  Could not open extension control file "/usr/pgsql-16/share/extension/{ext}.control": No such file or directory.')
            self._need(u.get("super"), f'create extension "{ext}"\nHINT:  Must be superuser to create this extension.')
            exts = srv["dbs"][self.db]["ext"]
            if ext in exts:
                if m.group(1):
                    return f'NOTICE:  extension "{ext}" already exists, skipping\nCREATE EXTENSION'
                raise Fail(f'ERROR:  extension "{ext}" already exists')
            exts.append(ext)
            if ext == "postgis":
                c_ = self._open()
                c_.executescript(GIS_SQL.split("CREATE TABLE cities")[0])
                self.dirty = True
            self.sess.save()
            self.flush()
            self.conn = None
            return "CREATE EXTENSION"
        m = re.fullmatch(r"show\s+(\w+)", s, re.I)
        if m:
            k = m.group(1).lower()
            if k == "all":
                return pg_table(["name", "setting"], sorted(srv["settings"].items()), None, self.tuples, self.unaligned, self.sep)
            if k not in srv["settings"]:
                raise Fail(f'ERROR:  unrecognized configuration parameter "{k}"')
            return pg_table([k], [[srv["settings"][k]]], None, self.tuples, self.unaligned, self.sep, self.expanded)
        m = re.fullmatch(r"alter\s+system\s+set\s+(\w+)\s*(?:=|to)\s*'?([^']*)'?", s, re.I)
        if m:
            self._need(u.get("super"), "alter system")
            srv["settings"][m.group(1).lower()] = m.group(2)
            self.sess.save()
            return "ALTER SYSTEM"
        if re.match(r"(set|reset|begin|start\s+transaction|commit|end|rollback|savepoint|listen|notify|discard)\b", low):
            tag = {"start": "START TRANSACTION", "end": "COMMIT"}.get(low.split()[0], low.split()[0].upper())
            return tag
        if re.match(r"(vacuum|analyze|reindex|checkpoint|cluster)\b", low):
            if self.echo or "verbose" in low:
                return f'INFO:  vacuuming "{self.db}.public.orders"\nINFO:  "orders": found 0 removable, 12 nonremovable row versions\n{low.split()[0].upper()}'
            return low.split()[0].upper()
        if low.startswith("select pg_reload_conf"):
            return pg_table(["pg_reload_conf"], [["t"]], None, self.tuples, self.unaligned, self.sep)
        if low.startswith("explain"):
            inner = re.sub(r"^explain\s+(\(.*?\)\s*|analyze\s+)?", "", s, flags=re.I)
            tm = re.search(r"\bfrom\s+(\w+)", inner, re.I)
            t = tm.group(1) if tm else "result"
            c_ = self._open()
            try:
                plan = " ".join(str(r[-1]) for r in c_.execute("EXPLAIN QUERY PLAN " + _pg_translate(inner)))
            except sqlite3.Error as e:
                raise Fail(_pg_err(e, inner))
            im = re.search(r"INDEX (\w+)", plan)
            node = f"Index Scan using {im.group(1)} on {t}" if im else f"Seq Scan on {t}"
            lines = [f"{node}  (cost=0.00..{random.randint(10, 40)}.{random.randint(10, 99)} rows={random.randint(1, 50)} width={random.randint(16, 64)})"]
            if "analyze" in low:
                lines[0] += f" (actual time=0.0{random.randint(10, 99)}..0.{random.randint(100, 400)} rows={random.randint(1, 12)} loops=1)"
                lines += ["Planning Time: 0.112 ms", f"Execution Time: 0.{random.randint(100, 900)} ms"]
            return pg_table(["QUERY PLAN"], [[l] for l in lines], None, self.tuples, self.unaligned, self.sep)
        # ----------------------------------------------------------- SQL genérico sobre SQLite
        kw = _first_kw(s)
        if u.get("readonly") and kw in ("INSERT", "UPDATE", "DELETE", "CREATE", "DROP", "ALTER", "TRUNCATE"):
            tm = re.search(r"(?:into|update|from|table)\s+(\w+)", s, re.I)
            raise Fail(f"ERROR:  permission denied for table {tm.group(1) if tm else 'relation'}")
        if kw == "DROP" and re.search(r"\b(spatial_ref_sys)\b", low) and "postgis" in srv["dbs"][self.db]["ext"]:
            raise Fail("ERROR:  cannot drop table spatial_ref_sys because extension postgis requires it\nHINT:  You can drop extension postgis instead.")
        c_ = self._open()
        sq = _pg_translate(s)
        try:
            cur = c_.execute(sq)
            rows = cur.fetchall() if cur.description else None
        except sqlite3.Error as e:
            raise Fail(_pg_err(e, s))
        if rows is not None:
            headers = [d[0] if not re.fullmatch(r".*\(.*\).*", d[0]) else re.match(r"\s*(\w+)", d[0]).group(1).lower() for d in cur.description]
            if kw in ("INSERT", "UPDATE", "DELETE"):
                self.dirty = True
            out = pg_table(headers, rows, None, self.tuples, self.unaligned, self.sep, self.expanded)
            if self.timing:
                out += f"Time: {random.uniform(0.2, 3.5):.3f} ms\n"
            return out
        n = cur.rowcount
        self.dirty = True
        if kw == "INSERT":
            return f"INSERT 0 {n}"
        if kw in ("UPDATE", "DELETE"):
            return f"TRUNCATE TABLE" if re.match(r"\s*truncate", s, re.I) else f"{kw} {n}"
        words = s.split()
        if kw in ("CREATE", "DROP", "ALTER"):
            obj = words[1].upper()
            if obj in ("UNIQUE",):
                obj = "INDEX"
            if obj in ("OR",):
                obj = words[3].upper()
            return f"{kw} {obj}"
        return kw


def _pgpass_lookup(sess, host, port, db, user):
    p = f"{_home(sess)}/.pgpass"
    if not sess.vfs.isfile(p):
        return None
    for line in sess.vfs.read(p).splitlines():
        f = line.split(":")
        if len(f) == 5 and all(a in ("*", b) for a, b in zip(f[:4], (host, str(port), db, user))):
            return f[4]
    return None


def _parse_conninfo(target, o):
    m = re.fullmatch(r"postgres(?:ql)?://(?:([^:@/]+)(?::([^@/]*))?@)?([^:/?]+)?(?::(\d+))?(?:/([^?]*))?(?:\?.*)?", target)
    if m:
        o["U"] = o["U"] or m.group(1)
        o["pw"] = m.group(2)
        o["h"] = o["h"] or m.group(3)
        o["p"] = o["p"] or m.group(4)
        o["d"] = m.group(5) or o["d"]
        return True
    if "=" in target:
        kv = dict(re.findall(r"(\w+)=('[^']*'|\S+)", target))
        kv = {k: v.strip("'") for k, v in kv.items()}
        o["h"] = o["h"] or kv.get("host")
        o["p"] = o["p"] or kv.get("port")
        o["U"] = o["U"] or kv.get("user")
        o["d"] = kv.get("dbname") or o["d"]
        o["pw"] = kv.get("password")
        return True
    return False


PSQL_FLAGS = dict(values={"h": ["-h", "--host"], "p": ["-p", "--port"], "U": ["-U", "--username"], "d": ["-d", "--dbname"], "f": ["-f", "--file"],
                          "F": ["-F", "--field-separator"], "o": ["-o", "--output"], "P": ["-P", "--pset"]},
                  bools={"t": ["-t", "--tuples-only"], "A": ["-A", "--no-align"], "x": ["-x", "--expanded"], "X": ["-X", "--no-psqlrc"], "q": ["-q", "--quiet"],
                         "W": ["-W", "--password"], "w": ["-w", "--no-password"], "l": ["-l", "--list"], "e": ["-e", "--echo-queries"], "a": ["-a", "--echo-all"],
                         "1": ["-1", "--single-transaction"], "V": ["-V", "--version"], "b": ["-b", "--echo-errors"]},
                  multi={"c": ["-c", "--command"], "v": ["-v", "--set", "--variable"]})


def pg_connect(sess, o, prog="psql"):
    srv = _pg(sess)
    host = o.get("h") or sess.env.get("PGHOST")
    port = int(o.get("p") or sess.env.get("PGPORT") or 5432)
    local = host in (None, "", "localhost", "127.0.0.1", "/var/run/postgresql", "/tmp")
    if local and not _on_host(sess, "rhel8-db01"):
        where = f'server at "{host}" ({"::1" if host == "localhost" else "127.0.0.1"}), port {port}' if host in ("localhost", "127.0.0.1") \
            else f'server on socket "/var/run/postgresql/.s.PGSQL.{port}"'
        raise Fail(f"{prog}: error: connection to {where} failed: {'Connection refused' if host else 'No such file or directory'}\n\t"
                   f"Is the server running {'on that host and accepting TCP/IP connections' if host else 'locally and accepting connections on that socket'}?\n"
                   f"(pista: el PostgreSQL del laboratorio es pg-01 (rhel8-db01, 10.20.0.12): {prog} -h pg-01 -U postgres; credenciales en ~/.pgpass)", 2)
    if not local and host not in PG_HOSTS | PG_REPLICA:
        raise Fail(f'{prog}: error: could not translate host name "{host}" to address: Name or service not known', 2)
    if port != 5432:
        raise Fail(f'{prog}: error: connection to server at "{host}", port {port} failed: Connection refused\n\tIs the server running on that host and accepting TCP/IP connections?', 2)
    if _pg_down(sess):
        raise Fail(f'{prog}: error: connection to server at "{host or "localhost"}", port {port} failed: Connection refused\n\tIs the server running on that host and accepting TCP/IP connections?\n'
                   f"(el servicio postgresql está parado en rhel8-db01: systemctl start postgresql)", 2)
    peer = local and _on_host(sess, "rhel8-db01")
    user = (o.get("U") or sess.env.get("PGUSER") or ("postgres" if peer else sess.username)).lower()
    db = (o.get("d") or sess.env.get("PGDATABASE") or user).lower()
    shown = host or "/var/run/postgresql"
    if user not in srv["users"]:
        raise Fail(f'{prog}: error: connection to server at "{shown}" ({"10.20.0.22" if host in PG_REPLICA else "10.20.0.12"}), port {port} failed: FATAL:  password authentication failed for user "{user}"'
                   if not peer else f'{prog}: error: connection to server on socket "/var/run/postgresql/.s.PGSQL.5432" failed: FATAL:  role "{user}" does not exist', 2)
    if not peer:
        pw = o.get("pw")
        if pw is None and o.get("W"):
            pw = sess.read_secret(f"Password for user {user}: ")
        if pw is None:
            pw = sess.env.get("PGPASSWORD")
        if pw is None and not o.get("w"):
            pw = _pgpass_lookup(sess, host, port, db, user)
        if pw is None:
            raise Fail(f'{prog}: error: connection to server at "{shown}" ({"10.20.0.22" if host in PG_REPLICA else "10.20.0.12"}), port {port} failed: fe_sendauth: no password supplied', 2)
        if pw != srv["users"][user].get("password"):
            raise Fail(f'{prog}: error: connection to server at "{shown}" ({"10.20.0.22" if host in PG_REPLICA else "10.20.0.12"}), port {port} failed: FATAL:  password authentication failed for user "{user}"', 2)
    if not srv["users"][user].get("login", True):
        raise Fail(f'{prog}: error: connection to server at "{shown}", port {port} failed: FATAL:  role "{user}" is not permitted to log in', 2)
    if db not in srv["dbs"] and prog != "pg_restore_create":
        raise Fail(f'{prog}: error: connection to server at "{shown}" ({"10.20.0.22" if host in PG_REPLICA else "10.20.0.12"}), port {port} failed: FATAL:  database "{db}" does not exist', 2)
    return PgClient(sess, user, db, shown, o)


@soft_command("psql", help="Cliente de PostgreSQL (incluye PostGIS en la BD gis)", area=A_DATA,
              usage="psql -h pg-01 -U postgres -d gis -c 'SELECT PostGIS_Version()' | psql -h pg-01 -U app orders | psql -l | psql -f script.sql (contraseñas en ~/.pgpass)")
def psql(sess, args, stdin):
    args = _expand_short(args, "tAxXqWwle1ab", "hpUdcfFvoP")
    pos, o, _ = parse_flags(args, **PSQL_FLAGS, cmd="psql")
    if o["V"]:
        return "psql (PostgreSQL) 16.2"
    o["pw"] = None
    rest = []
    for p in pos:
        if not _parse_conninfo(p, o):
            rest.append(p)
    if rest and not o["d"]:
        o["d"] = rest[0]
    if len(rest) > 1 and not o["U"]:
        o["U"] = rest[1]
    if o["l"]:
        o["d"] = o["d"] or "postgres"
    cl = pg_connect(sess, o)
    stop = any(v.replace(" ", "").upper() in ("ON_ERROR_STOP=1", "ON_ERROR_STOP=ON", "ON_ERROR_STOP=TRUE") for v in o["v"])
    if o["l"]:
        out, err, rc = cl.run("\\l")
        return Result(out, err, rc)
    script = None
    if o["c"]:
        script = "\n".join(c_ if c_.strip().startswith("\\") or c_.rstrip().endswith(";") else c_ + ";" for c_ in o["c"])
    elif o["f"]:
        script = stdin if o["f"] == "-" else _vfs_read(sess, o["f"], "psql")
    elif stdin:
        script = stdin
    if script is not None:
        out, err, rc = cl.run(script, stop)
        if o["o"]:
            _vfs_write(sess, o["o"], out, "psql")
            out = ""
        if o["q"]:
            out = "\n".join(l for l in out.splitlines() if not re.fullmatch(r"(INSERT 0 \d+|UPDATE \d+|DELETE \d+|CREATE \w+|SET|BEGIN|COMMIT)", l)) + ("\n" if out else "")
        return Result(out, err, rc)
    if not sess.interactive:
        return ""
    print(f"psql (16.2)\nSSL connection (protocol: TLSv1.3, cipher: TLS_AES_256_GCM_SHA384, compression: off)\nType \"help\" for help.\n")

    def handler(stmt):
        out, err, rc = cl.run(stmt if stmt.strip().startswith("\\") or stmt.strip().endswith(";") else stmt + ";")
        if rc == 0 and not out and not err and stmt.strip() in ("\\q", "\\quit"):
            raise EOFError
        return out + (err + "\n" if err else "")

    buf_prompt = lambda: f"{cl.db}{'=#' if cl.uinfo.get('super') else '=>'} "
    _interactive_loop(sess, buf_prompt, lambda: f"{cl.db}-> ", handler, ";", meta_prefix="\\")
    return ""


def _interactive_loop(sess, prompt, cont, handler, terminator, meta_prefix=None, go_word=None):
    buf = []
    while True:
        try:
            line = sess.readline(cont() if buf else prompt())
        except EOFError:
            break
        s = line.strip()
        if not buf and s.lower() in ("exit", "quit", "\\q", "exit;", "quit;"):
            break
        if not s and not buf:
            continue
        if not buf and meta_prefix and s.startswith(meta_prefix):
            stmt = s
        else:
            if go_word:
                if s.upper() == go_word:
                    stmt = "\n".join(buf)
                    buf = []
                else:
                    buf.append(line)
                    continue
            else:
                buf.append(line)
                if not s.endswith(terminator):
                    continue
                stmt = "\n".join(buf)
                buf = []
        try:
            out = handler(stmt)
        except EOFError:
            break
        except Fail as e:
            out = e.msg
        if out:
            print(out.rstrip("\n"))


@soft_command("pg_isready", help="Comprueba si PostgreSQL acepta conexiones", area=A_DATA, usage="pg_isready -h pg-01 -p 5432 [-d orders] [-q]")
def pg_isready(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"h": ["-h", "--host"], "p": ["-p", "--port"], "d": ["-d", "--dbname"], "U": ["-U", "--username"], "t": ["-t", "--timeout"]},
                            bools={"q": ["-q", "--quiet"]}, cmd="pg_isready")
    host = o["h"] or sess.env.get("PGHOST")
    port = int(o["p"] or 5432)
    local = host in (None, "", "localhost", "127.0.0.1")
    shown = host or "/var/run/postgresql"
    if local and not _on_host(sess, "rhel8-db01"):
        return Result("" if o["q"] else f"{shown}:{port} - no response\n", "", 2)
    if not local and host not in PG_HOSTS | PG_REPLICA:
        return Result("" if o["q"] else f"{shown}:{port} - no attempt\n", f'pg_isready: could not translate host name "{host}" to address', 3)
    if port != 5432 or _pg_down(sess):
        return Result("" if o["q"] else f"{shown}:{port} - no response\n", "", 2)
    return Result("" if o["q"] else f"{shown}:{port} - accepting connections\n", "", 0)


def _pg_dump_sql(cl, tables=None, schema_only=False, data_only=False, create=False):
    c_ = cl._open()
    srv = cl.srv
    d = srv["dbs"][cl.db]
    out = ["--", "-- PostgreSQL database dump", "--", "", "-- Dumped from database version 16.2", "-- Dumped by pg_dump version 16.2", "",
           "SET statement_timeout = 0;", "SET lock_timeout = 0;", "SET client_encoding = 'UTF8';", "SET standard_conforming_strings = on;",
           "SELECT pg_catalog.set_config('search_path', '', false);", "SET check_function_bodies = false;", ""]
    if create:
        out += [f"--\n-- Name: {cl.db}; Type: DATABASE; Schema: -; Owner: {d['owner']}\n--", "", f"CREATE DATABASE {cl.db} WITH OWNER = {d['owner']} ENCODING = 'UTF8';", f"\\connect {cl.db}", ""]
    for e in d["ext"]:
        if e != "plpgsql" and not data_only:
            out += [f"--\n-- Name: {e}; Type: EXTENSION; Schema: -; Owner: -\n--", "", f"CREATE EXTENSION IF NOT EXISTS {e} WITH SCHEMA public;", ""]
    tabs = [t for t in _user_tables(c_) if not tables or t in tables]
    if tables:
        missing = [t for t in tables if t not in tabs]
        if missing:
            raise Fail(f'pg_dump: error: no matching tables were found for pattern "{missing[0]}"')
    for t in tabs:
        if t == "spatial_ref_sys" and "postgis" in d["ext"]:
            continue
        sql = c_.execute("SELECT sql FROM main.sqlite_master WHERE name=?", (t,)).fetchone()[0]
        if not data_only:
            out += [f"--\n-- Name: {t}; Type: TABLE; Schema: public; Owner: {d['owner']}\n--", "", sql.replace('"', "") + ";", "",
                    f"ALTER TABLE public.{t} OWNER TO {d['owner']};", ""]
        if not schema_only:
            out += [f"--\n-- Data for Name: {t}; Type: TABLE DATA; Schema: public; Owner: {d['owner']}\n--", ""]
            cols = [r[1] for r in c_.execute(f'PRAGMA main.table_info("{t}")')]
            for r in c_.execute(f'SELECT * FROM main."{t}"'):
                vals = ", ".join("NULL" if v is None else str(v) if isinstance(v, (int, float)) else "'" + str(v).replace("'", "''") + "'" for v in r)
                out.append(f"INSERT INTO public.{t} ({', '.join(cols)}) VALUES ({vals});")
            out.append("")
    if not data_only:
        for name, sql, tbl in c_.execute("SELECT name, sql, tbl_name FROM main.sqlite_master WHERE type='index' AND sql IS NOT NULL ORDER BY name"):
            if tbl in tabs:
                out += [f"--\n-- Name: {name}; Type: INDEX; Schema: public; Owner: {d['owner']}\n--", "", sql.replace('"', "").replace(" ON ", " ON public.") + ";", ""]
    out += ["--", "-- PostgreSQL database dump complete", "--", ""]
    return "\n".join(out)


@soft_command("pg_dump", help="Backup lógico de una base de datos PostgreSQL", area=A_DATA,
              usage="pg_dump -h pg-01 -U postgres -d orders -f orders.sql | pg_dump -Fc -d gis -f gis.dump | pg_dump -s -t customers orders")
def pg_dump(sess, args, stdin):
    args = _expand_short(args, "sacCOxv", "hpUdfFtnTj")
    pos, o, _ = parse_flags(args, values={"h": ["-h", "--host"], "p": ["-p", "--port"], "U": ["-U", "--username"], "d": ["-d", "--dbname"], "f": ["-f", "--file"],
                                          "F": ["-F", "--format"], "n": ["-n", "--schema"], "j": ["-j", "--jobs"], "Z": ["-Z", "--compress"]},
                            bools={"s": ["-s", "--schema-only"], "a": ["-a", "--data-only"], "c": ["--clean", "-c"], "C": ["-C", "--create"], "O": ["-O", "--no-owner"],
                                   "x": ["-x", "--no-privileges"], "v": ["-v", "--verbose"], "W": ["-W", "--password"], "w": ["-w", "--no-password"],
                                   "Fc": ["-Fc"], "Fp": ["-Fp"], "Ft": ["-Ft"], "Fd": ["-Fd"]},
                            multi={"t": ["-t", "--table"], "T": ["-T", "--exclude-table"]}, cmd="pg_dump")
    o["pw"] = None
    for p in pos:
        if not _parse_conninfo(p, o) and not o["d"]:
            o["d"] = p
    fmt = (o["F"] or ("c" if o["Fc"] else "t" if o["Ft"] else "d" if o["Fd"] else "p"))[0].lower()
    cl = pg_connect(sess, o, "pg_dump")
    tabs = o["t"] or None
    sql = _pg_dump_sql(cl, tabs, o["s"], o["a"], o["C"])
    if fmt in ("c", "t", "d"):
        if fmt == "d" and not o["f"]:
            raise Fail("pg_dump: error: option -F/--format=d requires option -f/--file")
        payload = f"PGDMP\x00\n-- format: {'custom' if fmt == 'c' else 'tar' if fmt == 't' else 'directory'}\n-- dbname: {cl.db}\n-- owner: {cl.srv['dbs'][cl.db]['owner']}\n{sql}"
        if not o["f"]:
            return payload
        target = o["f"] if fmt != "d" else o["f"].rstrip("/") + "/toc.dat"
        _vfs_write(sess, target, payload, "pg_dump")
    elif o["f"]:
        _vfs_write(sess, o["f"], sql, "pg_dump")
    else:
        return sql
    if o["v"]:
        return Result("", join([f"pg_dump: last built-in OID is 16383", "pg_dump: reading extensions", "pg_dump: identifying extension members",
                                "pg_dump: reading schemas", "pg_dump: reading user-defined tables"] +
                               [f'pg_dump: dumping contents of table "public.{t}"' for t in _user_tables(cl._open()) if not tabs or t in tabs]).rstrip("\n"), 0)
    return ""


@soft_command("pg_restore", help="Restaura un backup de pg_dump en formato custom/tar/directory", area=A_DATA,
              usage="pg_restore -h pg-01 -U postgres -d orders_restore --clean --if-exists orders.dump | pg_restore -l gis.dump | pg_restore -C -d postgres gis.dump")
def pg_restore(sess, args, stdin):
    args = _expand_short(args, "cCOxvle1", "hpUdfjnL")
    pos, o, _ = parse_flags(args, values={"h": ["-h", "--host"], "p": ["-p", "--port"], "U": ["-U", "--username"], "d": ["-d", "--dbname"], "f": ["-f", "--file"],
                                          "j": ["-j", "--jobs"], "n": ["-n", "--schema"], "F": ["-F", "--format"], "L": ["-L", "--use-list"]},
                            bools={"c": ["-c", "--clean"], "C": ["-C", "--create"], "O": ["-O", "--no-owner"], "x": ["-x", "--no-privileges"], "v": ["-v", "--verbose"],
                                   "l": ["-l", "--list"], "e": ["-e", "--exit-on-error"], "if-exists": ["--if-exists"], "1": ["-1", "--single-transaction"],
                                   "W": ["-W", "--password"], "w": ["-w", "--no-password"], "s": ["-s", "--schema-only"], "a": ["-a", "--data-only"]},
                            multi={"t": ["-t", "--table"]}, cmd="pg_restore")
    if not pos:
        raise Fail("pg_restore: error: (simulador) indica el fichero del backup: pg_restore -d DB fichero.dump")
    path = sess.path(pos[0])
    if sess.vfs.isdir(path) and sess.vfs.isfile(path + "/toc.dat"):
        path += "/toc.dat"
    data = sess.vfs.read(path, "pg_restore")
    if not data.startswith("PGDMP"):
        raise Fail("pg_restore: error: input file appears to be a text format dump. Please use psql.")
    head = dict(re.findall(r"^-- (\w+): (\S+)$", data[:300], re.M))
    src_db = head.get("dbname", "postgres")
    sql = data.split("\n", 4)[4]
    if o["l"]:
        tabs = re.findall(r"^-- Name: (\w+); Type: (TABLE|INDEX|EXTENSION|TABLE DATA)", sql, re.M)
        out = [";", f"; Archive created at {now().strftime('%Y-%m-%d %H:%M:%S')} UTC", f";     dbname: {src_db}", f";     TOC Entries: {len(tabs) + 6}",
               ";     Compression: gzip", ";     Dump Version: 1.15-0", f";     Format: {head.get('format', 'custom').upper()}", ";     Dumped from database version: 16.2", ";"]
        for i, (n, t) in enumerate(tabs, 1):
            out.append(f"{3000 + i}; {1259 + i} {16400 + i} {t} public {n} {head.get('owner', 'postgres')}")
        return join(out)
    if not o["d"]:
        return re.sub(r"\n{3,}", "\n\n", sql)
    o["pw"] = None
    cl = pg_connect(sess, o, "pg_restore")
    srv = cl.srv
    target = cl.db
    if o["C"]:
        if src_db in srv["dbs"] and not o["c"]:
            raise Fail(f'pg_restore: error: could not execute query: ERROR:  database "{src_db}" already exists\nCommand was: CREATE DATABASE {src_db}', 1)
        srv["dbs"][src_db] = {"owner": head.get("owner", cl.user), "sql": "", "ext": ["plpgsql"]}
        sess.save()
        cl.close()
        cl.db = target = src_db
    sql = re.sub(r"^CREATE DATABASE .*$|^\\connect .*$", "", sql, flags=re.M)
    if o["s"]:
        sql = "\n".join(l for l in sql.splitlines() if not l.startswith("INSERT INTO"))
    if o["a"]:
        sql = "\n".join(l for l in sql.splitlines() if l.startswith("INSERT INTO"))
    if o["t"]:
        sql = "\n".join(l for l in sql.splitlines() if not l.startswith(("INSERT INTO", "CREATE TABLE", "ALTER TABLE", "CREATE INDEX")) or
                        any(re.search(rf"\b(public\.)?{t}\b", l) for t in o["t"]))
    errs = []
    if o["c"] and not o["a"]:
        c_ = cl._open()
        for t in re.findall(r"^CREATE TABLE (\w+)", sql, re.M):
            if t in _user_tables(c_):
                c_.execute(f'DROP TABLE "{t}"')
                cl.dirty = True
            elif not o["if-exists"]:
                errs.append(f'pg_restore: error: could not execute query: ERROR:  table "{t}" does not exist\nCommand was: DROP TABLE public.{t};')
    out, err, rc = cl.run(sql, o["e"])
    if err:
        errs += [f"pg_restore: error: could not execute query: {e}" for e in err.split("\n") if e.startswith("ERROR")]
    if errs:
        errs.append(f"pg_restore: warning: errors ignored on restore: {len(errs)}")
        return Result("", "\n".join(errs), 1)
    if o["v"]:
        return Result("", f"pg_restore: connecting to database for restore\npg_restore: creating TABLE ...\npg_restore: processing data\n(restaurado en la base de datos {target})", 0)
    return ""


# ====================================================================== Oracle (sqlplus / rman)
ORA_HOSTS = {"ora-01", "ora-01.lab.local", "10.20.0.13", "ol8-ora01", "ol8-ora01.lab.local"}
ORA_PW = "Oracle_19c"
ORA_BANNER = "Oracle Database 19c Enterprise Edition Release 19.0.0.0.0 - Production\nVersion 19.22.0.0.0"
SCOTT_SQL = """CREATE TABLE DEPT (DEPTNO NUMBER(2) PRIMARY KEY, DNAME VARCHAR2(14), LOC VARCHAR2(13));
INSERT INTO DEPT VALUES(10,'ACCOUNTING','NEW YORK');
INSERT INTO DEPT VALUES(20,'RESEARCH','DALLAS');
INSERT INTO DEPT VALUES(30,'SALES','CHICAGO');
INSERT INTO DEPT VALUES(40,'OPERATIONS','BOSTON');
CREATE TABLE EMP (EMPNO NUMBER(4) PRIMARY KEY, ENAME VARCHAR2(10), JOB VARCHAR2(9), MGR NUMBER(4), HIREDATE DATE, SAL NUMBER(7,2), COMM NUMBER(7,2), DEPTNO NUMBER(2) REFERENCES DEPT(DEPTNO));
INSERT INTO EMP VALUES(7839,'KING','PRESIDENT',NULL,'1981-11-17',5000,NULL,10);
INSERT INTO EMP VALUES(7698,'BLAKE','MANAGER',7839,'1981-05-01',2850,NULL,30);
INSERT INTO EMP VALUES(7782,'CLARK','MANAGER',7839,'1981-06-09',2450,NULL,10);
INSERT INTO EMP VALUES(7566,'JONES','MANAGER',7839,'1981-04-02',2975,NULL,20);
INSERT INTO EMP VALUES(7788,'SCOTT','ANALYST',7566,'1987-04-19',3000,NULL,20);
INSERT INTO EMP VALUES(7902,'FORD','ANALYST',7566,'1981-12-03',3000,NULL,20);
INSERT INTO EMP VALUES(7369,'SMITH','CLERK',7902,'1980-12-17',800,NULL,20);
INSERT INTO EMP VALUES(7499,'ALLEN','SALESMAN',7698,'1981-02-20',1600,300,30);
INSERT INTO EMP VALUES(7521,'WARD','SALESMAN',7698,'1981-02-22',1250,500,30);
INSERT INTO EMP VALUES(7654,'MARTIN','SALESMAN',7698,'1981-09-28',1250,1400,30);
INSERT INTO EMP VALUES(7844,'TURNER','SALESMAN',7698,'1981-09-08',1500,0,30);
INSERT INTO EMP VALUES(7900,'JAMES','CLERK',7698,'1981-12-03',950,NULL,30);
CREATE TABLE INVOICES (ID NUMBER(10) PRIMARY KEY, CUSTOMER VARCHAR2(60), AMOUNT NUMBER(12,2), STATUS VARCHAR2(12), CREATED DATE);
INSERT INTO INVOICES VALUES(1,'ACME SL',1200.5,'PAID','2026-10-01');
INSERT INTO INVOICES VALUES(2,'GLOBEX SA',830,'PENDING','2026-11-12');
INSERT INTO INVOICES VALUES(3,'INITECH',99.99,'PAID','2026-12-01');"""


def _ora(sess):
    st = _st(sess)
    if "oracle" not in st:
        st["oracle"] = {"status": "OPEN", "log_mode": "ARCHIVELOG", "dbid": 2894567123,
                        "users": {"SYS": {"password": ORA_PW, "dba": True, "status": "OPEN"}, "SYSTEM": {"password": ORA_PW, "dba": True, "status": "OPEN"},
                                  "SCOTT": {"password": "tiger", "dba": False, "status": "OPEN"}, "APP": {"password": "App#2024", "dba": False, "status": "EXPIRED(GRACE)"},
                                  "HR": {"password": "hr", "dba": False, "status": "LOCKED"}},
                        "owners": {"DEPT": "SCOTT", "EMP": "SCOTT", "INVOICES": "APP"},
                        "pdbs": {"ORCLPDB1": {"sql": SCOTT_SQL, "open_mode": "READ WRITE"}},
                        "tablespaces": {"SYSTEM": 900, "SYSAUX": 750, "UNDOTBS1": 340, "USERS": 120, "TEMP": 64, "APP_DATA": 2048},
                        "backups": [], "rman": {"retention": "REDUNDANCY 1", "autobackup": "OFF"}, "next_bs": 1}
        if sess.host["type"] == "workstation":
            _ensure_file(sess.vfs, f"{sess.home}/.oracle/tnsnames.ora",
                         "ORCLCDB =\n  (DESCRIPTION = (ADDRESS = (PROTOCOL = TCP)(HOST = ora-01)(PORT = 1521))\n    (CONNECT_DATA = (SERVER = DEDICATED)(SERVICE_NAME = ORCLCDB)))\n\n"
                         "ORCLPDB1 =\n  (DESCRIPTION = (ADDRESS = (PROTOCOL = TCP)(HOST = ora-01)(PORT = 1521))\n    (CONNECT_DATA = (SERVER = DEDICATED)(SERVICE_NAME = ORCLPDB1)))\n"
                         f"# Usuarios del laboratorio: system/{ORA_PW}, scott/tiger, app/App#2024 (sys/{ORA_PW} as sysdba)\n", sess.username)
        sess.save()
    return st["oracle"]


def _ora_translate(sql):
    s = sql
    s = re.sub(r"\bv\$(\w+)", r"v_\1", s, flags=re.I)
    s = re.sub(r"\bgv\$(\w+)", r"v_\1", s, flags=re.I)
    s = re.sub(r"\bFROM\s+dual\b", "", s, flags=re.I)
    s = re.sub(r"\b(SYSDATE|SYSTIMESTAMP|CURRENT_DATE)\b", "datetime('now')", s, flags=re.I)
    s = re.sub(r"\bNVL\s*\(", "IFNULL(", s, flags=re.I)
    s = re.sub(r"\b(scott|app|system|sys|hr)\.", "", s, flags=re.I)
    lim = None
    m = re.search(r"\b(WHERE|AND)\s+ROWNUM\s*(<=|<)\s*(\d+)", s, re.I)
    if m:
        lim = int(m.group(3)) - (1 if m.group(2) == "<" else 0)
        s = s[:m.start()] + (" WHERE 1=1 " if m.group(1).upper() == "WHERE" else " ") + s[m.end():]
    m = re.search(r"\bFETCH\s+(FIRST|NEXT)\s+(\d+)\s+ROWS?\s+ONLY", s, re.I)
    if m:
        lim = int(m.group(2))
        s = s[:m.start()] + s[m.end():]
    if lim is not None:
        s = s.rstrip() + f" LIMIT {lim}"
    return s


def _ora_err(e):
    msg = str(e)
    if "no such table" in msg:
        return "ORA-00942: table or view does not exist"
    m = re.search(r"no such column: ([\w.]+)", msg)
    if m:
        return f'ORA-00904: "{m.group(1).upper()}": invalid identifier'
    if "UNIQUE constraint" in msg:
        return "ORA-00001: unique constraint (PK) violated"
    if "already exists" in msg:
        return "ORA-00955: name is already used by an existing object"
    if "NOT NULL" in msg:
        return "ORA-01400: cannot insert NULL"
    if "FOREIGN KEY" in msg:
        return "ORA-02291: integrity constraint violated - parent key not found"
    if "no such function" in msg:
        return f'ORA-00904: "{msg.split(":")[-1].strip().upper()}": invalid identifier'
    return "ORA-00933: SQL command not properly ended" if "syntax" in msg else f"ORA-00900: invalid SQL statement ({msg})"


def ora_table(headers, rows, pagesize=14, heading=True):
    srows = [[_fmt(v) for v in r] for r in rows]
    headers = [h.upper() for h in headers]
    widths = [len(h) for h in headers]
    for r in srows:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], len(v))
    numeric = [bool(srows) and all(re.fullmatch(r"-?\d+(\.\d+)?", r[i]) or r[i] == "" for r in srows) for i in range(len(headers))]
    out = [""]
    if heading and pagesize:
        out.append(" ".join(h.rjust(widths[i]) if numeric[i] else h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip())
        out.append(" ".join("-" * w for w in widths))
    for r in srows:
        out.append(" ".join(v.rjust(widths[i]) if numeric[i] else v.ljust(widths[i]) for i, v in enumerate(r)).rstrip())
    n = len(rows)
    if n == 0:
        return "\nno rows selected\n"
    if n >= 6:
        out += ["", f"{n} rows selected."]
    return join(out)


class OraSession:
    def __init__(self, sess, user, container, sysdba=False):
        self.sess, self.user, self.container, self.sysdba = sess, user, container, sysdba
        self.pagesize, self.heading, self.feedback = 14, True, True
        self.spool = None

    @property
    def srv(self):
        return _ora(self.sess)

    def _need_open(self):
        if self.srv["status"] != "OPEN":
            raise Fail("ORA-01109: database not open" if self.srv["status"] == "MOUNTED" else "ORA-01034: ORACLE not available\nORA-27101: shared memory realm does not exist\nLinux-x86_64 Error: 2: No such file or directory")

    def _is_dba(self):
        return self.sysdba or self.srv["users"].get(self.user, {}).get("dba")

    def _open(self):
        srv = self.srv
        dump = srv["pdbs"][self.container]["sql"] if self.container in srv["pdbs"] else ""
        c_ = _sqlite_open(dump, [("to_char", 1, lambda v: str(v)), ("to_char", 2, lambda v, f: str(v)), ("upper", 1, lambda v: str(v).upper() if v is not None else None),
                                 ("to_date", 2, lambda v, f: v), ("user", 0, lambda: self.user)])
        st = srv
        _temp_table(c_, "v_version", ["BANNER"], [["Oracle Database 19c Enterprise Edition Release 19.0.0.0.0 - Production"]])
        _temp_table(c_, "v_instance", ["INSTANCE_NAME", "HOST_NAME", "VERSION", "STATUS", "DATABASE_STATUS", "STARTUP_TIME"],
                    [["ORCLCDB", "ol8-ora01", "19.0.0.0.0", st["status"] if st["status"] != "MOUNTED" else "MOUNTED", "ACTIVE", "2026-12-01 06:01:44"]])
        _temp_table(c_, "v_database", ["DBID", "NAME", "OPEN_MODE", "LOG_MODE", "DATABASE_ROLE", "CDB"],
                    [[st["dbid"], "ORCLCDB", "READ WRITE" if st["status"] == "OPEN" else "MOUNTED", st["log_mode"], "PRIMARY", "YES"]])
        _temp_table(c_, "v_pdbs", ["CON_ID", "NAME", "OPEN_MODE", "RESTRICTED"], [[2, "PDB$SEED", "READ ONLY", "NO"]] +
                    [[3 + i, n, p["open_mode"], "NO"] for i, (n, p) in enumerate(sorted(st["pdbs"].items()))])
        _temp_table(c_, "v_session", ["SID", "SERIAL#", "USERNAME", "STATUS", "MACHINE", "PROGRAM"],
                    [[101, 4412, self.user, "ACTIVE", _hostname(self.sess), "sqlplus@" + _hostname(self.sess)], [87, 1201, "APP", "INACTIVE", "app01", "JDBC Thin Client"],
                     [88, 3011, "APP", "INACTIVE", "app02", "JDBC Thin Client"]])
        _temp_table(c_, "dba_users", ["USERNAME", "ACCOUNT_STATUS", "DEFAULT_TABLESPACE", "PROFILE"],
                    [[u, d["status"], "SYSTEM" if d.get("dba") else "USERS", "DEFAULT"] for u, d in sorted(st["users"].items())])
        _temp_table(c_, "all_users", ["USERNAME", "USER_ID"], [[u, i] for i, u in enumerate(sorted(st["users"]))])
        _temp_table(c_, "dba_tablespaces", ["TABLESPACE_NAME", "STATUS", "CONTENTS", "BIGFILE"],
                    [[t, "ONLINE", "TEMPORARY" if t == "TEMP" else "UNDO" if t.startswith("UNDO") else "PERMANENT", "NO"] for t in st["tablespaces"]])
        _temp_table(c_, "dba_data_files", ["FILE_NAME", "TABLESPACE_NAME", "BYTES", "AUTOEXTENSIBLE", "MAXBYTES"],
                    [[f"/u02/oradata/ORCLCDB/ORCLPDB1/{t.lower()}01.dbf", t, mb * 1024 * 1024, "YES", 34359721984] for t, mb in st["tablespaces"].items() if t != "TEMP"])
        _temp_table(c_, "dba_free_space", ["TABLESPACE_NAME", "BYTES"], [[t, int(mb * 0.3) * 1024 * 1024] for t, mb in st["tablespaces"].items()])
        tabs = _user_tables(c_)
        owners = st["owners"]
        _temp_table(c_, "user_tables", ["TABLE_NAME", "TABLESPACE_NAME", "NUM_ROWS"], [[t, "USERS", None] for t in tabs if owners.get(t, "SYSTEM") == self.user])
        _temp_table(c_, "all_tables", ["OWNER", "TABLE_NAME", "TABLESPACE_NAME"], [[owners.get(t, "SYSTEM"), t, "USERS"] for t in tabs])
        _temp_table(c_, "dba_tables", ["OWNER", "TABLE_NAME", "TABLESPACE_NAME"], [[owners.get(t, "SYSTEM"), t, "USERS"] for t in tabs])
        _temp_table(c_, "tab", ["TNAME", "TABTYPE"], [[t, "TABLE"] for t in tabs if owners.get(t, "SYSTEM") == self.user])
        return c_

    def _save(self, c_):
        if self.container in self.srv["pdbs"]:
            self.srv["pdbs"][self.container]["sql"] = _sqlite_dump(c_)
            self.sess.save()

    # SQL*Plus: devuelve lista de (tipo, texto)
    def items(self, text):
        buf = []
        for line in text.splitlines():
            s = line.strip()
            if not buf:
                if not s or s.startswith("--") or s.upper().startswith("REM"):
                    continue
                if re.match(r"(set|show|col|column|desc|describe|spool|prompt|exit|quit|connect|conn|startup|shutdown|archive|whenever|clear|ttitle|define|host|!|@)\b|^@", s, re.I):
                    yield "cmd", s.rstrip(";")
                    continue
            if s == "/":
                if buf:
                    yield "sql", "\n".join(buf)
                    buf = []
                continue
            buf.append(line)
            if s.endswith(";") and not re.match(r"\s*(begin|declare|create\s+(or\s+replace\s+)?(procedure|function|package|trigger))", "\n".join(buf), re.I):
                yield "sql", "\n".join(buf).strip().rstrip(";")
                buf = []
        if buf and "".join(buf).strip():
            yield "sql", "\n".join(buf).strip().rstrip(";")

    def run(self, text):
        out = []
        for kind, item in self.items(text):
            try:
                r = self.cmd(item) if kind == "cmd" else self.sql(item)
            except Fail as e:
                if e.rc == 99:
                    out.append(e.msg)
                    return "\n".join(o.rstrip("\n") for o in out if o is not None) + "\n", True
                r = (e.msg if e.msg.startswith(("ERROR", "SP2-", "ORA-01034", "ORA-01109")) else f"{item.splitlines()[0][:60]}\n*\nERROR at line 1:\n{e.msg}") if kind == "sql" else e.msg
            if r is not None:
                out.append(r)
        return "\n".join(o.rstrip("\n") for o in out) + ("\n" if out else ""), False

    def cmd(self, line):
        words = line.split()
        w0 = words[0].upper()
        srv = self.srv
        if w0 in ("EXIT", "QUIT"):
            raise Fail("Disconnected from " + ORA_BANNER.replace("\n", "\n"), 99)
        if w0 == "SET":
            k = words[1].upper() if len(words) > 1 else ""
            v = words[2].upper() if len(words) > 2 else ""
            if k.startswith("PAGES"):
                self.pagesize = int(v) if v.isdigit() else 14
            elif k.startswith("HEA"):
                self.heading = v != "OFF"
            elif k.startswith("FEED"):
                self.feedback = v != "OFF"
            return None
        if w0 in ("COL", "COLUMN", "CLEAR", "TTITLE", "DEFINE", "WHENEVER", "SPOOL"):
            return None
        if w0 == "PROMPT":
            return line[len(words[0]):].strip()
        if w0 == "SHOW" or w0 == "SHO":
            what = words[1].upper() if len(words) > 1 else ""
            if what == "USER":
                return f'USER is "{self.user}"'
            if what == "CON_NAME":
                return f"\nCON_NAME\n------------------------------\n{self.container}"
            if what == "PDBS":
                self._need_open() if srv["status"] == "DOWN" else None
                rows = [["2", "PDB$SEED", "READ ONLY", "NO"]] + [[str(3 + i), n, p["open_mode"], "NO"] for i, (n, p) in enumerate(sorted(srv["pdbs"].items()))]
                return "\n    CON_ID CON_NAME                       OPEN MODE  RESTRICTED\n---------- ------------------------------ ---------- ----------\n" + \
                    "\n".join(f"{r[0]:>10} {r[1]:<30} {r[2]:<10} {r[3]}" for r in rows)
            if what in ("SGA",):
                return "\nTotal System Global Area 4294964048 bytes\nFixed Size                  9143120 bytes\nVariable Size             855638016 bytes\nDatabase Buffers         3422552064 bytes\nRedo Buffers                7630848 bytes"
            if what == "PARAMETER":
                p = words[2].lower() if len(words) > 2 else ""
                params = {"db_name": ("string", "ORCLCDB"), "sga_target": ("big integer", "4G"), "pga_aggregate_target": ("big integer", "1G"),
                          "processes": ("integer", "640"), "db_recovery_file_dest": ("string", "/u03/fra"), "db_recovery_file_dest_size": ("big integer", "50G"),
                          "log_archive_dest_1": ("string", "LOCATION=USE_DB_RECOVERY_FILE_DEST"), "open_cursors": ("integer", "300")}
                rows = [(k, t, v) for k, (t, v) in params.items() if p in k]
                return "\nNAME                                 TYPE        VALUE\n------------------------------------ ----------- ------------------------------\n" + \
                    "\n".join(f"{k:<36} {t:<11} {v}" for k, t, v in rows)
            return f"SP2-0158: unknown SHOW option \"{what.lower()}\""
        if w0 in ("DESC", "DESCRIBE"):
            self._need_open()
            t = words[1].upper().split(".")[-1] if len(words) > 1 else ""
            c_ = self._open()
            if t not in _user_tables(c_):
                return f"ERROR:\nORA-04043: object {words[1] if len(words) > 1 else ''} does not exist"
            rows = list(c_.execute(f'PRAGMA main.table_info("{t}")'))
            return " Name" + " " * 28 + "Null?    Type\n ----------------------------------------- -------- ----------------------------\n" + \
                "\n".join(f" {r[1]:<41} {'NOT NULL' if r[3] or r[5] else '':<8} {r[2]}" for r in rows)
        if w0 in ("CONNECT", "CONN"):
            target = " ".join(words[1:])
            user, cont, sysdba = ora_login(self.sess, target, "sqlplus")
            self.user, self.container, self.sysdba = user, cont, sysdba
            return "Connected."
        if w0 == "STARTUP":
            self._need_sysdba()
            if srv["status"] == "OPEN":
                return "ORA-01081: cannot start already-running ORACLE - shut it down first"
            mode = words[1].upper() if len(words) > 1 else "OPEN"
            out = ["ORACLE instance started.", "", "Total System Global Area 4294964048 bytes", "Fixed Size                  9143120 bytes",
                   "Variable Size             855638016 bytes", "Database Buffers         3422552064 bytes", "Redo Buffers                7630848 bytes"]
            if mode in ("MOUNT", "OPEN", "RESTRICT"):
                out.append("Database mounted.")
            if mode in ("OPEN", "RESTRICT"):
                out.append("Database opened.")
            srv["status"] = "OPEN" if mode in ("OPEN", "RESTRICT") else "MOUNTED" if mode == "MOUNT" else "STARTED"
            self.sess.save()
            return "\n".join(out)
        if w0 == "SHUTDOWN":
            self._need_sysdba()
            if srv["status"] == "DOWN":
                return "ORA-01034: ORACLE not available\nORA-27101: shared memory realm does not exist"
            mode = words[1].upper() if len(words) > 1 else "NORMAL"
            srv["status"] = "DOWN"
            self.sess.save()
            return ("Database closed.\nDatabase dismounted.\n" if mode != "ABORT" else "") + "ORACLE instance shut down."
        if w0 == "ARCHIVE":
            self._need_sysdba()
            return join([f"Database log mode              {'Archive Mode' if srv['log_mode'] == 'ARCHIVELOG' else 'No Archive Mode'}",
                         f"Automatic archival             {'Enabled' if srv['log_mode'] == 'ARCHIVELOG' else 'Disabled'}",
                         "Archive destination            USE_DB_RECOVERY_FILE_DEST", "Oldest online log sequence     1418", "Next log sequence to archive   1420",
                         "Current log sequence           1420"]).rstrip("\n")
        if w0 in ("HOST", "!"):
            return "SP2-0738: (simulador) HOST no está permitido desde SQL*Plus"
        if line.startswith("@"):
            text = _vfs_read(self.sess, line[1:].split()[0] if line[1:].strip() else "", "sqlplus")
            out, ex = self.run(text)
            if ex:
                raise Fail(out.rstrip("\n"), 99)
            return out
        return f'SP2-0734: unknown command beginning "{line[:10]}..." - rest of line ignored.'

    def _need_sysdba(self):
        if not self.sysdba:
            raise Fail("ORA-01031: insufficient privileges")

    def sql(self, stmt):
        srv = self.srv
        s = stmt.strip().rstrip(";").strip()
        low = re.sub(r"\s+", " ", s.lower())
        if low.startswith("alter database"):
            self._need_sysdba()
            if "noarchivelog" in low or "archivelog" in low:
                if srv["status"] != "MOUNTED":
                    return "ERROR at line 1:\nORA-01126: database must be mounted in this instance and not open in any instance"
                srv["log_mode"] = "NOARCHIVELOG" if "noarchivelog" in low else "ARCHIVELOG"
            elif low.endswith(" open"):
                if srv["status"] != "MOUNTED":
                    return "ERROR at line 1:\nORA-01531: a database already open by the instance"
                srv["status"] = "OPEN"
            elif "datafile" in low and "resize" in low:
                m = re.search(r"/(\w+?)01\.dbf'?\s+resize\s+(\d+)([mg])", low)
                if m:
                    ts = m.group(1).upper()
                    if ts in srv["tablespaces"]:
                        srv["tablespaces"][ts] = int(m.group(2)) * (1024 if m.group(3) == "g" else 1)
            self.sess.save()
            return "\nDatabase altered."
        if low.startswith("alter system"):
            if not self._is_dba():
                raise Fail("ORA-01031: insufficient privileges")
            if "switch logfile" in low or "archive log current" in low:
                return "\nSystem altered."
            m = re.search(r"kill session '(\d+),(\d+)'", low)
            if m:
                return "\nSystem altered."
            return "\nSystem altered."
        m = re.match(r"alter session set container\s*=\s*(\S+)", low)
        if m:
            name = m.group(1).upper()
            if name != "CDB$ROOT" and name not in srv["pdbs"]:
                raise Fail("ORA-65011: Pluggable database " + name + " does not exist.")
            self.container = name
            return "\nSession altered."
        if low.startswith("alter session"):
            return "\nSession altered."
        m = re.match(r"alter pluggable database (\w+) (open|close)", low)
        if m:
            self._need_sysdba()
            name = m.group(1).upper()
            if name not in srv["pdbs"]:
                raise Fail("ORA-65011: Pluggable database " + name + " does not exist.")
            srv["pdbs"][name]["open_mode"] = "READ WRITE" if m.group(2) == "open" else "MOUNTED"
            self.sess.save()
            return "\nPluggable database altered."
        self._need_open()
        if self.container in srv["pdbs"] and srv["pdbs"][self.container]["open_mode"] == "MOUNTED" and not low.startswith("select") or \
                (self.container in srv["pdbs"] and srv["pdbs"][self.container]["open_mode"] == "MOUNTED"):
            raise Fail("ORA-01109: database not open")
        m = re.match(r"create user (\w+) identified by (\S+)", s, re.I)
        if m:
            if not self._is_dba():
                raise Fail("ORA-01031: insufficient privileges")
            u = m.group(1).upper()
            if u in srv["users"]:
                raise Fail(f"ORA-01920: user name '{u}' conflicts with another user or role name")
            srv["users"][u] = {"password": m.group(2).strip('"'), "dba": False, "status": "OPEN"}
            self.sess.save()
            return "\nUser created."
        m = re.match(r"alter user (\w+) (.*)", s, re.I | re.S)
        if m:
            u = m.group(1).upper()
            if u not in srv["users"]:
                raise Fail(f"ORA-01918: user '{u}' does not exist")
            if not self._is_dba() and u != self.user:
                raise Fail("ORA-01031: insufficient privileges")
            rest = m.group(2)
            pw = re.search(r"identified by (\S+)", rest, re.I)
            if pw:
                srv["users"][u]["password"] = pw.group(1).strip('"')
                if srv["users"][u]["status"].startswith("EXPIRED"):
                    srv["users"][u]["status"] = "OPEN"
            if re.search(r"account\s+unlock", rest, re.I):
                srv["users"][u]["status"] = "OPEN"
            if re.search(r"account\s+lock", rest, re.I):
                srv["users"][u]["status"] = "LOCKED"
            if re.search(r"password\s+expire", rest, re.I):
                srv["users"][u]["status"] = "EXPIRED"
            self.sess.save()
            return "\nUser altered."
        m = re.match(r"drop user (\w+)", s, re.I)
        if m:
            if not self._is_dba():
                raise Fail("ORA-01031: insufficient privileges")
            srv["users"].pop(m.group(1).upper(), None)
            self.sess.save()
            return "\nUser dropped."
        if re.match(r"(grant|revoke)\b", low):
            if not self._is_dba():
                raise Fail("ORA-01031: insufficient privileges")
            if re.search(r"\bdba\b", low) and low.startswith("grant"):
                m = re.search(r"\bto (\w+)", low)
                if m and m.group(1).upper() in srv["users"]:
                    srv["users"][m.group(1).upper()]["dba"] = True
                    self.sess.save()
            return "\nGrant succeeded." if low.startswith("grant") else "\nRevoke succeeded."
        m = re.match(r"(create|alter) tablespace (\w+)", low)
        if m:
            if not self._is_dba():
                raise Fail("ORA-01031: insufficient privileges")
            name = m.group(2).upper()
            size = re.search(r"size (\d+)([mg])", low)
            if m.group(1) == "create":
                srv["tablespaces"][name] = int(size.group(1)) * (1024 if size.group(2) == "g" else 1) if size else 100
            elif size and name in srv["tablespaces"]:
                srv["tablespaces"][name] += int(size.group(1)) * (1024 if size.group(2) == "g" else 1)
            self.sess.save()
            return f"\nTablespace {'created' if m.group(1) == 'create' else 'altered'}."
        if low in ("commit", "commit work"):
            return "\nCommit complete."
        if low == "rollback":
            return "\nRollback complete."
        if re.match(r"(begin|declare|exec|execute)\b", low):
            return "\nPL/SQL procedure successfully completed."
        if re.match(r"create (or replace )?(sequence|synonym|view|procedure|function|package|trigger)", low):
            kind = re.match(r"create (or replace )?(\w+)", low).group(2)
            return f"\n{kind.capitalize()} created."
        if (re.search(r"(\bv\$(?!version)|\bgv\$|\bdba_)", low)) and not self._is_dba():
            raise Fail("ORA-00942: table or view does not exist")
        if self.container == "CDB$ROOT" and re.search(r"\b(emp|dept|invoices)\b", low):
            raise Fail("ORA-00942: table or view does not exist")
        c_ = self._open()
        try:
            cur = c_.execute(_ora_translate(s))
            rows = cur.fetchall() if cur.description else None
        except sqlite3.Error as e:
            raise Fail(_ora_err(e))
        kw = _first_kw(s)
        if rows is not None:
            headers = [re.sub(r"\W+", "", d[0]) or d[0] for d in cur.description]
            headers = [d[0].upper() if not re.match(r".*\(", d[0]) else d[0].upper() for d in cur.description]
            return ora_table(headers, rows, self.pagesize, self.heading)
        n = cur.rowcount
        if kw == "CREATE" and re.match(r"create table (\w+)", low):
            srv["owners"][re.match(r"create table (?:\w+\.)?(\w+)", low).group(1).upper()] = self.user
        self._save(c_)
        if kw in ("INSERT", "UPDATE", "DELETE", "MERGE"):
            verb = {"INSERT": "created", "UPDATE": "updated", "DELETE": "deleted", "MERGE": "merged"}[kw]
            return f"\n{n} row{'s' if n != 1 else ''} {verb}." if self.feedback else None
        if kw in ("CREATE", "DROP", "ALTER", "TRUNCATE"):
            obj = s.split()[1].capitalize() if len(s.split()) > 1 else "Object"
            if obj.upper() == "UNIQUE":
                obj = "Index"
            return f"\n{obj} {'created' if kw == 'CREATE' else 'dropped' if kw == 'DROP' else 'altered' if kw == 'ALTER' else 'truncated'}." if kw != "TRUNCATE" else "\nTable truncated."
        return "\nStatement processed."


def ora_login(sess, target, prog):
    """Devuelve (usuario, contenedor, sysdba)."""
    srv = _ora(sess)
    t = target.strip()
    sysdba = bool(re.search(r"\bas\s+sysdba\b", t, re.I))
    t = re.sub(r"\s+as\s+sys(dba|oper|backup)\b", "", t, flags=re.I).strip()
    on_db = _on_host(sess, "ol8-ora01")
    if t in ("/", ""):
        if not on_db:
            raise Fail("ERROR:\nORA-12162: TNS:net service name is incorrectly specified\n"
                       "(pista: '/ as sysdba' sólo funciona en el servidor de BD (ssh ol8-ora01); desde aquí usa sys/Oracle_19c@//ora-01:1521/ORCLCDB as sysdba)")
        if not sysdba:
            raise Fail("ERROR:\nORA-01017: invalid username/password; logon denied")
        return "SYS", "CDB$ROOT", True
    m = re.fullmatch(r"([\w$#]+)(?:/(\"[^\"]*\"|[^@]*))?(?:@(.+))?", t)
    if not m:
        raise Fail("ERROR:\nORA-12154: TNS:could not resolve the connect identifier specified")
    user, pw, conn = m.group(1).upper(), (m.group(2) or "").strip('"'), m.group(3)
    if not pw:
        pw = sess.read_secret("Enter password: ") if sess.interactive else ""
    container = "ORCLPDB1"
    if conn:
        cm = re.fullmatch(r"(?://)?([\w.\-]+)(?::(\d+))?/([\w.$]+)", conn)
        if cm:
            host, port, svc = cm.group(1), cm.group(2) or "1521", cm.group(3).upper()
            if host not in ORA_HOSTS and host not in ("localhost", "127.0.0.1"):
                raise Fail("ERROR:\nORA-12545: Connect failed because target host or object does not exist")
            if host in ("localhost", "127.0.0.1") and not on_db:
                raise Fail("ERROR:\nORA-12541: TNS:no listener")
            if port != "1521":
                raise Fail("ERROR:\nORA-12541: TNS:no listener")
        else:
            svc = conn.upper()
            if svc not in ("ORCLCDB", "ORCLPDB1"):
                raise Fail("ERROR:\nORA-12154: TNS:could not resolve the connect identifier specified")
        svc = svc.split(".")[0]
        if svc not in ("ORCLCDB", "ORCLPDB1") + tuple(srv["pdbs"]):
            raise Fail("ERROR:\nORA-12514: TNS:listener does not currently know of service requested in connect descriptor")
        container = "CDB$ROOT" if svc == "ORCLCDB" else svc
    elif not on_db:
        raise Fail("ERROR:\nORA-12162: TNS:net service name is incorrectly specified\n(pista: añade @//ora-01:1521/ORCLPDB1 o un alias de ~/.oracle/tnsnames.ora)")
    u = srv["users"].get(user)
    if not u or u["password"] != pw:
        raise Fail("ERROR:\nORA-01017: invalid username/password; logon denied")
    if user == "SYS" and not sysdba:
        raise Fail("ERROR:\nORA-28009: connection as SYS should be as SYSDBA or SYSOPER")
    if sysdba and not u.get("dba"):
        raise Fail("ERROR:\nORA-01031: insufficient privileges")
    if u["status"] == "LOCKED":
        raise Fail("ERROR:\nORA-28000: The account is locked.")
    if srv["status"] != "OPEN" and not sysdba:
        raise Fail("ERROR:\nORA-01034: ORACLE not available\nORA-27101: shared memory realm does not exist\nProcess ID: 0\nSession ID: 0 Serial number: 0")
    if container in srv["pdbs"] and srv["pdbs"][container]["open_mode"] == "MOUNTED" and not sysdba:
        raise Fail("ERROR:\nORA-01109: database not open")
    return user, container, sysdba


def _sqlplus_header():
    return f"\nSQL*Plus: Release 19.0.0.0.0 - Production on {now().strftime('%a %b %d %H:%M:%S %Y')}\nVersion 19.22.0.0.0\n\nCopyright (c) 1982, 2023, Oracle.  All rights reserved.\n"


@soft_command("sqlplus", help="Cliente SQL*Plus de Oracle Database 19c", area=A_DATA,
              usage="sqlplus scott/tiger@//ora-01:1521/ORCLPDB1 | sqlplus -S system/Oracle_19c@ORCLPDB1 <<EOF ... EOF | sqlplus / as sysdba (en ol8-ora01) | sqlplus user/pw@db @script.sql")
def sqlplus(sess, args, stdin):
    silent = any(a.upper() in ("-S", "-SILENT") for a in args)
    args = [a for a in args if a.upper() not in ("-S", "-SILENT", "-L", "-NOLOGINTIME")]
    if any(a.upper() in ("-V", "-VERSION") for a in args):
        return "\nSQL*Plus: Release 19.0.0.0.0 - Production\nVersion 19.22.0.0.0\n"
    script = None
    if args and args[-1].startswith("@"):
        script = _vfs_read(sess, args[-1][1:], "sqlplus")
        args = args[:-1]
    logon = " ".join(args)
    out = [] if silent else [_sqlplus_header()]
    if logon.strip().lower() == "/nolog":
        osess = OraSession(sess, None, "CDB$ROOT")
        osess.user = None
    else:
        try:
            user, cont, sysdba = ora_login(sess, logon, "sqlplus")
        except Fail as e:
            return Result("", e.msg + ("\n\n\nSP2-0751: Unable to connect to Oracle.  Exiting SQL*Plus" if not sess.interactive else ""), 1)
        osess = OraSession(sess, user, cont, sysdba)
        if not silent:
            srv = _ora(sess)
            out.append(("Connected to an idle instance.\n" if srv["status"] == "DOWN" else
                        f"Last Successful login time: {now().strftime('%a %b %d %Y %H:%M:%S')} +00:00\n\nConnected to:\n{ORA_BANNER}\n"))
    text = script if script is not None else stdin
    if text:
        r, exited = osess.run(text)
        out.append(r)
        if not exited and not silent:
            out.append("Disconnected from " + ORA_BANNER + "\n")
        return "\n".join(o.rstrip("\n") for o in out if o) + "\n"
    if not sess.interactive:
        return "".join(out)
    print("".join(out))
    state = {"done": False}

    def handler(stmt):
        r, exited = osess.run(stmt if stmt.strip().endswith((";", "/")) or osess_is_cmd(stmt) else stmt + ";")
        if exited:
            print(r.rstrip("\n"))
            raise EOFError
        return r
    _interactive_loop(sess, lambda: "SQL> ", lambda: "  2  ", lambda st: handler(st), ";", meta_prefix=None)
    return ""


def osess_is_cmd(stmt):
    return bool(re.match(r"\s*(set|show|col|column|desc|describe|spool|prompt|exit|quit|connect|conn|startup|shutdown|archive|@)\b|^\s*@", stmt, re.I))


# ---------------------------------------------------------------- RMAN
def _rman_cmds(text):
    text = _strip_comments(text)
    text = re.sub(r"\brun\s*\{(.*?)\}", lambda m: m.group(1), text, flags=re.I | re.S)
    return [c_.strip() for c_ in text.split(";") if c_.strip()]


def rman_exec(sess, cmd):
    srv = _ora(sess)
    low = re.sub(r"\s+", " ", cmd.lower()).strip()
    ts = now().strftime("%d-%b-%y").upper()
    if low in ("exit", "quit"):
        raise Fail("\n\nRecovery Manager complete.", 99)
    if low.startswith(("allocate channel", "release channel", "sql ")):
        return "allocated channel: ch1\nchannel ch1: SID=245 device type=DISK" if low.startswith("allocate") else "released channel: ch1" if low.startswith("release") else "sql statement: " + cmd[4:]
    if srv["status"] == "DOWN" and not low.startswith("startup"):
        raise Fail("RMAN-00571: ===========================================================\nRMAN-00569: =============== ERROR MESSAGE STACK FOLLOWS ===============\n"
                   "RMAN-00571: ===========================================================\nRMAN-06403: could not obtain a fully authorized session\nORA-01034: ORACLE not available")
    if low.startswith("startup"):
        srv["status"] = "MOUNTED" if "mount" in low else "OPEN"
        sess.save()
        return "Oracle instance started\ndatabase mounted" + ("\ndatabase opened" if srv["status"] == "OPEN" else "")
    if low.startswith("shutdown"):
        srv["status"] = "DOWN"
        sess.save()
        return "database closed\ndatabase dismounted\nOracle instance shut down"
    if low.startswith("alter database open"):
        srv["status"] = "OPEN"
        sess.save()
        return "Statement processed"
    if low.startswith("show all"):
        r = srv["rman"]
        return join(["RMAN configuration parameters for database with db_unique_name ORCLCDB are:",
                     f"CONFIGURE RETENTION POLICY TO {r['retention']};{' # default' if r['retention'] == 'REDUNDANCY 1' else ''}",
                     "CONFIGURE BACKUP OPTIMIZATION OFF; # default", "CONFIGURE DEFAULT DEVICE TYPE TO DISK; # default",
                     f"CONFIGURE CONTROLFILE AUTOBACKUP {r['autobackup']};", "CONFIGURE DEVICE TYPE DISK PARALLELISM 1 BACKUP TYPE TO BACKUPSET; # default",
                     "CONFIGURE ARCHIVELOG DELETION POLICY TO NONE; # default", "CONFIGURE SNAPSHOT CONTROLFILE NAME TO '/u01/app/oracle/product/19c/dbhome_1/dbs/snapcf_ORCLCDB.f'; # default"])
    m = re.match(r"configure retention policy to (redundancy \d+|recovery window of \d+ days)", low)
    if m:
        srv["rman"]["retention"] = m.group(1).upper()
        sess.save()
        return f"new RMAN configuration parameters:\nCONFIGURE RETENTION POLICY TO {m.group(1).upper()};\nnew RMAN configuration parameters are successfully stored"
    m = re.match(r"configure controlfile autobackup (on|off)", low)
    if m:
        srv["rman"]["autobackup"] = m.group(1).upper()
        sess.save()
        return f"new RMAN configuration parameters:\nCONFIGURE CONTROLFILE AUTOBACKUP {m.group(1).upper()};\nnew RMAN configuration parameters are successfully stored"
    if low.startswith("configure"):
        return "new RMAN configuration parameters are successfully stored"
    if low.startswith("backup"):
        if srv["log_mode"] == "NOARCHIVELOG" and srv["status"] == "OPEN" and "database" in low:
            raise Fail("RMAN-03009: failure of backup command on ORA_DISK_1 channel\nORA-19602: cannot backup or copy active file in NOARCHIVELOG mode")
        if "archivelog" in low and srv["log_mode"] == "NOARCHIVELOG":
            raise Fail("RMAN-06089: archived log not found or database not in ARCHIVELOG mode")
        out = ["Starting backup at " + ts, "using target database control file instead of recovery catalog",
               "allocated channel: ORA_DISK_1", "channel ORA_DISK_1: SID=245 device type=DISK"]
        made = []
        lvl = re.search(r"incremental level (\d)", low)
        tag = (re.search(r"tag\s+'?(\w+)'?", cmd, re.I) or [None, None])[1] or f"TAG{now().strftime('%Y%m%dT%H%M%S')}"
        if "plus archivelog" in low or low.startswith("backup archivelog"):
            made.append(("Archive Log", None, 180))
        if "database" in low:
            made.append(("Incr" if lvl else "Full", lvl.group(1) if lvl else None, 2140 if not lvl or lvl.group(1) == "0" else 120))
        if "controlfile" in low or srv["rman"]["autobackup"] == "ON":
            made.append(("Full", "CF", 18))
        if not made:
            made.append(("Full", None, 2140))
        for typ, lvl_, mb in made:
            key = srv["next_bs"]
            srv["next_bs"] += 1
            piece = f"/u03/fra/ORCLCDB/backupset/{now().strftime('%Y_%m_%d')}/o1_mf_nnndf_{tag}_{key:04d}.bkp"
            srv["backups"].append({"key": key, "type": typ, "level": lvl_, "mb": int(mb * (0.35 if "compressed" in low else 1)), "time": now_iso(), "tag": tag,
                                   "piece": piece, "status": "AVAILABLE", "compressed": "compressed" in low})
            what = "archived log" if typ == "Archive Log" else "control file" if lvl_ == "CF" else "datafile"
            out += [f"channel ORA_DISK_1: starting {'compressed ' if 'compressed' in low else ''}{'incremental level ' + lvl_ + ' ' if lvl_ and lvl_ != 'CF' else 'full '}{what} backup set",
                    f"channel ORA_DISK_1: specifying {what}(s) in backup set", f"channel ORA_DISK_1: starting piece 1 at {ts}",
                    f"channel ORA_DISK_1: finished piece 1 at {ts}", f"piece handle={piece} tag={tag} comment=NONE",
                    f"channel ORA_DISK_1: backup set complete, elapsed time: 00:00:{random.randint(5, 59):02d}"]
        sess.save()
        out.append("Finished backup at " + ts)
        return join(out).rstrip("\n")
    if low.startswith("list backup"):
        bks = [b for b in srv["backups"] if b["status"] != "DELETED"]
        if not bks:
            return "specification does not match any backup in the repository"
        if "summary" in low:
            out = ["", "List of Backups", "===============", "Key     TY LV S Device Type Completion Time #Pieces #Copies Compressed Tag",
                   "------- -- -- - ----------- --------------- ------- ------- ---------- ---"]
            for b in bks:
                ty = "A" if b["type"] == "Archive Log" else "B"
                lv = "A" if b["type"] == "Archive Log" else ("F" if not b["level"] or b["level"] == "CF" else b["level"])
                out.append(f"{b['key']:<7} {ty}  {lv}  {b['status'][0]} DISK        {b['time'][:10]}      1       1       {'YES' if b.get('compressed') else 'NO ':<10} {b['tag']}")
            return join(out).rstrip("\n")
        out = []
        for b in bks:
            out += ["", "BS Key  Type LV Size       Device Type Elapsed Time Completion Time", "------- ---- -- ---------- ----------- ------------ ---------------",
                    f"{b['key']:<7} {b['type'] if b['type'] != 'Archive Log' else 'Full':<4} {(b['level'] or ''):<2} {str(b['mb']) + 'M':<10} DISK        00:00:31     {b['time'][:10]}",
                    f"        BP Key: {b['key'] + 100}   Status: {b['status']}  Compressed: {'YES' if b.get('compressed') else 'NO'}  Tag: {b['tag']}",
                    f"        Piece Name: {b['piece']}"]
        return join(out).rstrip("\n")
    if low.startswith(("report obsolete", "delete obsolete", "delete noprompt obsolete", "delete force noprompt obsolete")):
        red = int(re.search(r"\d+", srv["rman"]["retention"]).group(0)) if srv["rman"]["retention"].startswith("REDUNDANCY") else 1
        fulls = [b for b in srv["backups"] if b["status"] != "DELETED" and b["type"] == "Full" and b["level"] != "CF"]
        obsolete = fulls[:-red] if len(fulls) > red else []
        if not obsolete:
            return f"RMAN retention policy will be applied to the command\nRMAN retention policy is set to {srv['rman']['retention'].lower()}\nno obsolete backups found"
        out = [f"RMAN retention policy will be applied to the command", f"RMAN retention policy is set to {srv['rman']['retention'].lower()}",
               "Report of obsolete backups and copies", "Type                 Key    Completion Time    Filename/Handle",
               "-------------------- ------ ------------------ --------------------"]
        out += [f"Backup Set           {b['key']:<6} {b['time'][:10]}" + f"\n  Backup Piece       {b['key'] + 100:<6} {b['time'][:10]}         {b['piece']}" for b in obsolete]
        if low.startswith("delete"):
            for b in obsolete:
                b["status"] = "DELETED"
            sess.save()
            out += [f"deleted backup piece\nbackup piece handle={b['piece']} RECID={b['key']} STAMP=11{b['key']:07d}" for b in obsolete]
            out.append(f"Deleted {len(obsolete)} objects")
        return join(out).rstrip("\n")
    if low.startswith("crosscheck"):
        bks = [b for b in srv["backups"] if b["status"] != "DELETED"]
        return join(["using channel ORA_DISK_1"] + [f"crosschecked backup piece: found to be 'AVAILABLE'\nbackup piece handle={b['piece']} RECID={b['key']} STAMP=11{b['key']:07d}" for b in bks] +
                     [f"Crosschecked {len(bks)} objects"]).rstrip("\n")
    if low.startswith(("restore", "validate", "recover")):
        fulls = [b for b in srv["backups"] if b["status"] != "DELETED" and b["type"] in ("Full", "Incr") and b["level"] != "CF"]
        if low.startswith(("restore", "recover")) and "validate" not in low and srv["status"] == "OPEN" and "preview" not in low:
            raise Fail("RMAN-03002: failure of restore command\nORA-19573: cannot obtain exclusive enqueue for datafile 1\n(simulador: para restaurar, 'shutdown immediate' y 'startup mount' primero)")
        if low.startswith(("restore", "recover")) and not fulls:
            raise Fail("RMAN-03002: failure of restore command\nRMAN-06026: some targets not found - aborting restore\nRMAN-06023: no backup or copy of datafile 1 found to restore")
        if low.startswith("validate") or "validate" in low:
            return join([f"Starting {'restore' if low.startswith('restore') else 'validate'} at {ts}", "using channel ORA_DISK_1",
                         "channel ORA_DISK_1: starting validation of datafile backup set" if fulls else "channel ORA_DISK_1: starting validation of datafile",
                         "channel ORA_DISK_1: validation complete, elapsed time: 00:00:15",
                         "List of Datafiles\n=================\nFile Status Marked Corrupt Empty Blocks Blocks Examined High SCN\n---- ------ -------------- ------------ --------------- ----------\n1    OK     0              18011        115200          28833412",
                         f"Finished {'restore' if low.startswith('restore') else 'validate'} at {ts}"]).rstrip("\n")
        if low.startswith("restore"):
            return join([f"Starting restore at {ts}", "using channel ORA_DISK_1", "channel ORA_DISK_1: starting datafile backup set restore",
                         f"channel ORA_DISK_1: reading from backup piece {fulls[-1]['piece']}", "channel ORA_DISK_1: restored backup piece 1",
                         "channel ORA_DISK_1: restore complete, elapsed time: 00:01:12", f"Finished restore at {ts}"]).rstrip("\n")
        return join([f"Starting recover at {ts}", "using channel ORA_DISK_1", "starting media recovery", "media recovery complete, elapsed time: 00:00:04", f"Finished recover at {ts}"]).rstrip("\n")
    if low.startswith("report schema"):
        return join(["Report of database schema for database with db_unique_name ORCLCDB", "", "List of Permanent Datafiles", "===========================",
                     "File Size(MB) Tablespace           RB segs Datafile Name", "---- -------- -------------------- ------- ------------------------"] +
                    [f"{i:<4} {mb:<8} {t:<20} {'YES' if t.startswith('UNDO') else 'NO ':<7} /u02/oradata/ORCLCDB/{t.lower()}01.dbf" for i, (t, mb) in enumerate(srv["tablespaces"].items(), 1) if t != "TEMP"]).rstrip("\n")
    return f'RMAN-00558: error encountered while parsing input commands\nRMAN-01009: syntax error: found "{cmd.split()[0]}": expecting one of: "backup, configure, crosscheck, delete, list, recover, report, restore, run, show, validate"'


@soft_command("rman", help="Oracle Recovery Manager: backups, retención y validación", area=A_DATA,
              usage="rman target / (en ol8-ora01) | rman target sys/Oracle_19c@ORCLCDB <<EOF\nbackup database plus archivelog;\nlist backup summary;\nEOF")
def rman(sess, args, stdin):
    a = " ".join(args)
    m = re.search(r"\btarget\s*=?\s*(\S+)", a, re.I)
    cmdfile = re.search(r"\bcmdfile\s*=?\s*(\S+)", a, re.I)
    if not m:
        return Result("", "RMAN-00571: ===========================================================\nRMAN-06171: not connected to target database\n"
                          "(simulador: usa 'rman target /' en ol8-ora01 o 'rman target sys/Oracle_19c@ORCLCDB')", 1)
    target = m.group(1)
    try:
        ora_login(sess, target + " as sysdba", "rman")
    except Fail as e:
        return Result("", "RMAN-00571: ===========================================================\nRMAN-00554: initialization of internal recovery manager package failed\n"
                          "RMAN-04005: error from target database:\n" + e.msg.replace("ERROR:\n", ""), 1)
    srv = _ora(sess)
    out = [f"\nRecovery Manager: Release 19.0.0.0.0 - Production on {now().strftime('%a %b %d %H:%M:%S %Y')}\nVersion 19.22.0.0.0\n\nCopyright (c) 1982, 2019, Oracle and/or its affiliates.  All rights reserved.\n",
           f"connected to target database: ORCLCDB (DBID={srv['dbid']}{', not open' if srv['status'] == 'MOUNTED' else ''})" if srv["status"] != "DOWN" else "connected to target database (not started)"]
    text = _vfs_read(sess, cmdfile.group(1), "rman") if cmdfile else stdin
    rc = 0
    if text:
        for c_ in _rman_cmds(text):
            out.append(f"\nRMAN> {c_};" if True else "")
            try:
                out.append(rman_exec(sess, c_))
            except Fail as e:
                if e.rc == 99:
                    out.append(e.msg)
                    return "\n".join(out) + "\n"
                out.append(e.msg)
                rc = 1
        out.append("\nRMAN> \n\nRecovery Manager complete.")
        return Result("\n".join(out) + "\n", "", rc)
    if not sess.interactive:
        return "\n".join(out) + "\n"
    print("\n".join(out))

    def handler(stmt):
        res = []
        for c_ in _rman_cmds(stmt):
            try:
                res.append(rman_exec(sess, c_))
            except Fail as e:
                if e.rc == 99:
                    print(e.msg)
                    raise EOFError
                res.append(e.msg)
        return "\n".join(res)
    _interactive_loop(sess, lambda: "\nRMAN> ", lambda: "2> ", handler, ";")
    return ""


# ====================================================================== SQL Server / Azure SQL (sqlcmd)
MSSQL_SERVERS = {
    "mssql-01": {"aliases": {"mssql-01", "mssql-01.lab.local", "10.20.0.16", "win-sql01"}, "azure": False, "version":
                 "Microsoft SQL Server 2022 (RTM-CU14) (KB5038325) - 16.0.4135.4 (X64) \n\tJul 10 2024 14:09:09 \n\tCopyright (C) 2022 Microsoft Corporation\n\tDeveloper Edition (64-bit) on Linux (Red Hat Enterprise Linux 9.4 (Plow)) <X64>",
                 "logins": {"sa": "P@ssw0rd2024!", "app_inventory": "Inv#2024"}},
    "tienda-sql.database.windows.net": {"aliases": {"tienda-sql.database.windows.net"}, "azure": True, "version":
                                        "Microsoft SQL Azure (RTM) - 12.0.2000.8 \n\tNov  2 2026 15:07:54 \n\tCopyright (C) 2022 Microsoft Corporation",
                                        "logins": {"sqladmin": "AzSql#2024"}},
}
INVENTORY_SQL = """CREATE TABLE products (id INTEGER PRIMARY KEY, sku NVARCHAR(20) NOT NULL UNIQUE, name NVARCHAR(100), stock INT, price DECIMAL(10,2), warehouse NVARCHAR(10));
INSERT INTO products VALUES(1,'SKU-1001','Teclado mecánico',120,59.90,'MAD');
INSERT INTO products VALUES(2,'SKU-1002','Ratón inalámbrico',340,19.90,'MAD');
INSERT INTO products VALUES(3,'SKU-1003','Monitor 27"',35,229.00,'BCN');
INSERT INTO products VALUES(4,'SKU-1004','Portátil 14',12,899.00,'BCN');
INSERT INTO products VALUES(5,'SKU-1005','Dock USB-C',0,129.00,'VLC');
CREATE TABLE warehouses (code NVARCHAR(10) PRIMARY KEY, city NVARCHAR(50));
INSERT INTO warehouses VALUES('MAD','Madrid');
INSERT INTO warehouses VALUES('BCN','Barcelona');
INSERT INTO warehouses VALUES('VLC','Valencia');"""
TIENDA_SQL = """CREATE TABLE customers (id INTEGER PRIMARY KEY, name NVARCHAR(100), email NVARCHAR(150), created_at DATETIME2);
INSERT INTO customers VALUES(1,'Ana Torres','ana@tienda.io','2026-01-10 10:00:00');
INSERT INTO customers VALUES(2,'Luis Rovira','luis@tienda.io','2026-02-02 12:30:00');
INSERT INTO customers VALUES(3,'María Pérez','maria@tienda.io','2026-03-15 09:12:00');
CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INT, total DECIMAL(10,2), status NVARCHAR(20));
INSERT INTO orders VALUES(1,1,59.90,'PAID');
INSERT INTO orders VALUES(2,2,229.00,'SHIPPED');
INSERT INTO orders VALUES(3,3,19.90,'PENDING');"""


def _mssql(sess):
    st = _st(sess)
    if "mssql" not in st:
        st["mssql"] = {"mssql-01": {"dbs": {"master": "", "inventory": INVENTORY_SQL}, "recovery": {"inventory": "FULL", "master": "SIMPLE"}, "backups": []},
                       "tienda-sql.database.windows.net": {"dbs": {"master": "", "tienda": TIENDA_SQL}, "recovery": {"tienda": "FULL", "master": "SIMPLE"}, "backups": []}}
        sess.save()
    return st["mssql"]


def _tsql_translate(sql):
    s = sql
    m = re.match(r"(\s*SELECT\s+(?:DISTINCT\s+)?)TOP\s*\(?\s*(\d+)\s*\)?\s+", s, re.I)
    lim = None
    if m:
        lim = m.group(2)
        s = m.group(1) + s[m.end():]
    s = re.sub(r"\[(\w+)\]", r'"\1"', s)
    s = re.sub(r"\bN'", "'", s)
    s = re.sub(r"\b(GETDATE|SYSDATETIME|GETUTCDATE|SYSUTCDATETIME)\s*\(\s*\)", "datetime('now')", s, flags=re.I)
    s = re.sub(r"\bISNULL\s*\(", "IFNULL(", s, flags=re.I)
    s = re.sub(r"\bLEN\s*\(", "LENGTH(", s, flags=re.I)
    s = re.sub(r"\bdbo\.", "", s, flags=re.I)
    s = re.sub(r"\bsys\.(\w+)", r"sys_\1", s, flags=re.I)
    s = re.sub(r"\bINT\s+(NOT\s+NULL\s+)?IDENTITY\s*\(\s*\d+\s*,\s*\d+\s*\)\s+(NOT\s+NULL\s+)?PRIMARY\s+KEY", "INTEGER PRIMARY KEY", s, flags=re.I)
    s = re.sub(r"\bIDENTITY\s*\(\s*\d+\s*,\s*\d+\s*\)", "", s, flags=re.I)
    s = re.sub(r"@@(\w+)", lambda m_: f"atat_{m_.group(1).lower()}()", s)
    if lim:
        s = s.rstrip().rstrip(";") + f" LIMIT {lim}"
    return s


def _tsql_err(e, server, line=1):
    msg = str(e)
    head = lambda n, lvl=16, st=1: f"Msg {n}, Level {lvl}, State {st}, Server {server}, Line {line}\n"
    m = re.search(r"no such table: (?:main\.)?(\w+)", msg)
    if m:
        return head(208) + f"Invalid object name '{m.group(1)}'."
    m = re.search(r"no such column: ([\w.]+)", msg)
    if m:
        return head(207) + f"Invalid column name '{m.group(1)}'."
    m = re.search(r'near "([^"]*)"', msg)
    if m:
        return head(102, st=1) + f"Incorrect syntax near '{m.group(1)}'."
    if "UNIQUE" in msg:
        return head(2627, 14) + "Violation of UNIQUE KEY constraint. Cannot insert duplicate key."
    m = re.search(r"table (\w+) already exists", msg)
    if m:
        return head(2714) + f"There is already an object named '{m.group(1)}' in the database."
    m = re.search(r"no such function: (\w+)", msg)
    if m:
        return head(195, 15, 10) + f"'{m.group(1)}' is not a recognized built-in function name."
    return head(50000) + msg


TSQL_START = re.compile(r"\s*(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|EXEC|EXECUTE|PRINT|USE|BACKUP|RESTORE|DECLARE|BEGIN|COMMIT|ROLLBACK|WITH|TRUNCATE|GRANT|REVOKE|DBCC|SP_\w+)\b", re.I)


def _tsql_split(batch):
    out = []
    for part in _split_sql(batch):
        cur = []
        for line in part.splitlines():
            if cur and TSQL_START.match(line) and not re.search(r"[,(]\s*$", cur[-1]) and not (TSQL_START.match(line).group(1).upper() == "SELECT" and re.search(r"\b(INSERT\s+INTO\s+\S+|UNION(\s+ALL)?|AS|EXISTS)\s*$", cur[-1], re.I)):
                out.append("\n".join(cur))
                cur = []
            if line.strip():
                cur.append(line)
        if cur:
            out.append("\n".join(cur))
    return out


class SqlCmd:
    def __init__(self, sess, server, login, db, o):
        self.sess, self.server, self.login, self.db = sess, server, login, db
        self.info = MSSQL_SERVERS[server]
        self.headers = o.get("h") != "-1"
        self.trim = bool(o.get("W"))
        self.sep = o.get("s") or " "
        self.short = server.split(".")[0]

    @property
    def srv(self):
        return _mssql(self.sess)[self.server]

    def batches(self, text):
        buf = []
        for line in text.splitlines():
            if re.fullmatch(r"\s*go\s*(\d+)?\s*", line, re.I):
                if "\n".join(buf).strip():
                    yield "\n".join(buf)
                buf = []
            elif re.fullmatch(r"\s*(exit|quit)\s*", line, re.I):
                if "\n".join(buf).strip():
                    yield "\n".join(buf)
                return
            else:
                buf.append(line)
        if "\n".join(buf).strip():
            yield "\n".join(buf)

    def run(self, text):
        out, rc = [], 0
        for b in self.batches(text):
            for stmt in _tsql_split(b):
                try:
                    r = self.one(stmt)
                except Fail as e:
                    r, rc = e.msg, 1
                if r:
                    out.append(r.rstrip("\n"))
        return ("\n".join(out) + "\n") if out else "", rc

    def fmt(self, headers, rows):
        srows = [["NULL" if v is None else _fmt(v) for v in r] for r in rows]
        if self.trim:
            lines = ([self.sep.join(headers), self.sep.join("-" * len(h) for h in headers)] if self.headers else []) + [self.sep.join(r) for r in srows]
        else:
            widths = [max([len(h)] + [len(r[i]) for r in srows]) for i, h in enumerate(headers)]
            lines = ([self.sep.join(h.ljust(widths[i]) for i, h in enumerate(headers)), self.sep.join("-" * w for w in widths)] if self.headers else []) + \
                    [self.sep.join(v.ljust(widths[i]) for i, v in enumerate(r)) for r in srows]
        lines += ["", f"({len(rows)} row{'s' if len(rows) != 1 else ''} affected)"]
        return "\n".join(lines)

    def _open(self):
        srv = self.srv
        c_ = _sqlite_open(srv["dbs"][self.db], [("atat_version", 0, lambda: self.info["version"]), ("atat_servername", 0, lambda: self.short),
                                                ("atat_spid", 0, lambda: 57), ("atat_rowcount", 0, lambda: 0), ("db_name", 0, lambda: self.db),
                                                ("suser_sname", 0, lambda: self.login), ("newid", 0, lambda: _uid().upper())])
        _temp_table(c_, "sys_databases", ["name", "database_id", "state_desc", "recovery_model_desc", "compatibility_level"],
                    [[n, i + 1, "ONLINE", srv["recovery"].get(n, "FULL"), 160] for i, n in enumerate(sorted(srv["dbs"], key=lambda x: (x != "master", x)))])
        tabs = _user_tables(c_)
        _temp_table(c_, "sys_tables", ["name", "object_id", "schema_id", "create_date"], [[t, 901578250 + i, 1, "2026-01-01 00:00:00"] for i, t in enumerate(tabs)])
        _temp_table(c_, "sys_dm_exec_sessions", ["session_id", "login_name", "host_name", "program_name", "status"],
                    [[57, self.login, _hostname(self.sess), "SQLCMD", "running"], [61, "app_inventory", "app01", "Microsoft JDBC Driver 12.4", "sleeping"]])
        _temp_table(c_, "information_schema_tables", ["TABLE_CATALOG", "TABLE_SCHEMA", "TABLE_NAME", "TABLE_TYPE"], [[self.db, "dbo", t, "BASE TABLE"] for t in tabs])
        return c_

    def one(self, stmt):
        s = stmt.strip().rstrip(";").strip()
        if not s:
            return None
        low = re.sub(r"\s+", " ", s.lower())
        srv = self.srv
        sv = self.short
        m = re.fullmatch(r"use \[?(\w+)\]?", low)
        if m:
            if m.group(1) not in srv["dbs"]:
                raise Fail(f"Msg 911, Level 16, State 1, Server {sv}, Line 1\nDatabase '{m.group(1)}' does not exist. Make sure that the name is entered correctly.")
            if self.info["azure"] and m.group(1) != self.db:
                raise Fail(f"Msg 40508, Level 16, State 1, Server {sv}, Line 1\nUSE statement is not supported to switch between databases. Use a new connection to connect to a different database.")
            self.db = m.group(1)
            return f"Changed database context to '{self.db}'."
        if low.startswith("print "):
            return s[6:].strip().strip("'").lstrip("N'")
        m = re.fullmatch(r"create database \[?(\w+)\]?.*", low)
        if m:
            if m.group(1) in srv["dbs"]:
                raise Fail(f"Msg 1801, Level 16, State 3, Server {sv}, Line 1\nDatabase '{m.group(1)}' already exists. Choose a different database name.")
            srv["dbs"][m.group(1)] = ""
            srv["recovery"][m.group(1)] = "FULL"
            self.sess.save()
            return ""
        m = re.fullmatch(r"drop database \[?(\w+)\]?", low)
        if m:
            if m.group(1) not in srv["dbs"] or m.group(1) == "master":
                raise Fail(f"Msg 3701, Level 11, State 1, Server {sv}, Line 1\nCannot drop the database '{m.group(1)}', because it does not exist or you do not have permission.")
            del srv["dbs"][m.group(1)]
            self.sess.save()
            return ""
        m = re.match(r"backup (database|log) \[?(\w+)\]? to (disk|url)\s*=\s*n?'([^']+)'", low)
        if m:
            if self.info["azure"]:
                raise Fail(f"Msg 40510, Level 16, State 1, Server {sv}, Line 1\nStatement 'BACKUP DATABASE' is not supported in this version of SQL Server.\n"
                           "(Azure SQL Database hace backups automáticos con PITR: az sql db restore --time ...)")
            db = m.group(2)
            if db not in srv["dbs"]:
                raise Fail(f"Msg 911, Level 16, State 11, Server {sv}, Line 1\nDatabase '{db}' does not exist.")
            if m.group(1) == "log" and srv["recovery"].get(db) == "SIMPLE":
                raise Fail(f"Msg 4208, Level 16, State 1, Server {sv}, Line 1\nThe statement BACKUP LOG is not allowed while the recovery model is SIMPLE. Use BACKUP DATABASE or change the recovery model using ALTER DATABASE.")
            srv["backups"].append({"db": db, "type": m.group(1), "file": m.group(4), "time": now_iso(), "sql": srv["dbs"][db]})
            self.sess.save()
            pages = 400 + len(srv["dbs"][db]) // 10
            return (f"Processed {pages} pages for database '{db}', file '{db}' on file 1.\nProcessed 2 pages for database '{db}', file '{db}_log' on file 1.\n"
                    f"BACKUP {m.group(1).upper()} successfully processed {pages + 2} pages in 0.{random.randint(100, 900)} seconds ({random.uniform(20, 90):.3f} MB/sec).")
        m = re.match(r"restore (database|filelistonly|headeronly|verifyonly)(?: \[?(\w+)\]?)? from disk\s*=\s*n?'([^']+)'", low)
        if m:
            if self.info["azure"]:
                raise Fail(f"Msg 40510, Level 16, State 1, Server {sv}, Line 1\nStatement 'RESTORE DATABASE' is not supported in this version of SQL Server.")
            bk = next((b for b in reversed(srv["backups"]) if b["file"] == m.group(3)), None)
            if not bk:
                raise Fail(f"Msg 3201, Level 16, State 2, Server {sv}, Line 1\nCannot open backup device '{m.group(3)}'. Operating system error 2(The system cannot find the file specified.).\n"
                           f"Msg 3013, Level 16, State 1, Server {sv}, Line 1\nRESTORE DATABASE is terminating abnormally.")
            if m.group(1) == "verifyonly":
                return "The backup set on file 1 is valid."
            if m.group(1) == "headeronly":
                return self.fmt(["BackupName", "BackupType", "DatabaseName", "BackupFinishDate"], [[None, 1 if bk["type"] == "database" else 2, bk["db"], bk["time"]]])
            if m.group(1) == "filelistonly":
                return self.fmt(["LogicalName", "PhysicalName", "Type"], [[bk["db"], f"/var/opt/mssql/data/{bk['db']}.mdf", "D"], [bk["db"] + "_log", f"/var/opt/mssql/data/{bk['db']}_log.ldf", "L"]])
            db = m.group(2) or bk["db"]
            if db in srv["dbs"] and "replace" not in low and db != bk["db"]:
                raise Fail(f"Msg 3154, Level 16, State 4, Server {sv}, Line 1\nThe backup set holds a backup of a database other than the existing '{db}' database.")
            srv["dbs"][db] = bk["sql"]
            srv["recovery"].setdefault(db, "FULL")
            self.sess.save()
            return f"Processed 416 pages for database '{db}', file '{bk['db']}' on file 1.\nRESTORE DATABASE successfully processed 418 pages in 0.212 seconds (15.401 MB/sec)."
        m = re.match(r"alter database \[?(\w+)\]? set recovery (full|simple|bulk_logged)", low)
        if m:
            srv["recovery"][m.group(1)] = m.group(2).upper()
            self.sess.save()
            return ""
        if re.match(r"(exec(ute)? )?sp_who2?\b", low):
            return self.fmt(["spid", "status", "loginame", "hostname", "blk", "dbname", "cmd"],
                            [[57, "runnable", self.login, _hostname(self.sess), "  .", self.db, "SELECT INTO"], [61, "sleeping", "app_inventory", "app01", "  .", "inventory", "AWAITING COMMAND"]])
        if re.match(r"(exec(ute)? )?sp_databases\b", low):
            return self.fmt(["DATABASE_NAME", "DATABASE_SIZE", "REMARKS"], [[n, 16384, None] for n in sorted(srv["dbs"])])
        if re.match(r"(exec(ute)? )?sp_helpdb\b", low):
            return self.fmt(["name", "db_size", "owner", "status", "compatibility_level"], [[n, "16.00 MB", "sa", f"Recovery={srv['recovery'].get(n, 'FULL')}", 160] for n in sorted(srv["dbs"])])
        if re.match(r"(create|alter) login|create user|alter role|alter server role|grant|revoke|deny", low):
            return ""
        if re.match(r"(begin tran|commit|rollback|set |dbcc checkdb)", low):
            return ("CHECKDB found 0 allocation errors and 0 consistency errors in database '" + self.db + "'.\nDBCC execution completed. If DBCC printed error messages, contact your system administrator.") if "dbcc" in low else ""
        c_ = self._open()
        try:
            cur = c_.execute(_tsql_translate(s))
            rows = cur.fetchall() if cur.description else None
        except sqlite3.Error as e:
            raise Fail(_tsql_err(e, sv))
        if rows is not None:
            headers = [d[0] if not re.match(r"atat_|\w+\(", d[0]) else "" for d in cur.description]
            return self.fmt(headers, rows)
        srv["dbs"][self.db] = _sqlite_dump(c_)
        self.sess.save()
        kw = _first_kw(s)
        if kw in ("INSERT", "UPDATE", "DELETE", "MERGE"):
            return f"\n({cur.rowcount} row{'s' if cur.rowcount != 1 else ''} affected)"
        return ""


@soft_command("sqlcmd", help="Cliente de SQL Server / Azure SQL Database (go-sqlcmd / ODBC 18)", area=A_DATA,
              usage="sqlcmd -S mssql-01 -U sa -P 'P@ssw0rd2024!' -C -Q 'SELECT @@VERSION' | sqlcmd -S tienda-sql.database.windows.net -d tienda -U sqladmin -P 'AzSql#2024' -Q 'SELECT TOP 5 * FROM customers' | sqlcmd ... -i script.sql")
def sqlcmd(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"S": ["-S", "--server"], "U": ["-U", "--user-name"], "P": ["-P", "--password"], "d": ["-d", "--database-name"],
                                          "Q": ["-Q", "--query-and-exit"], "q": ["-q", "--query"], "i": ["-i", "--input-file"], "o": ["-o", "--output-file"],
                                          "h": ["-h", "--headers"], "s": ["-s", "--column-separator"], "l": ["-l", "--login-timeOut"], "N": ["-N", "--encrypt-connection"],
                                          "authentication-method": ["--authentication-method"]},
                            bools={"C": ["-C", "--trust-server-certificate"], "E": ["-E", "--use-trusted-connection"], "G": ["-G"], "W": ["-W", "--trim-spaces"],
                                   "b": ["-b", "--exit-on-error"], "version": ["--version", "-?"]}, cmd="sqlcmd")
    if o["version"]:
        return "sqlcmd: 1.8.0"
    server = (o["S"] or sess.env.get("SQLCMDSERVER") or "localhost")
    server = re.sub(r"^tcp:", "", server, flags=re.I)
    host, _, port = server.partition(",")
    host = host.split("\\")[0]
    name = next((k for k, v in MSSQL_SERVERS.items() if host.lower() in v["aliases"]), None)
    err = "Sqlcmd: Error: Microsoft ODBC Driver 18 for SQL Server : "
    if not name:
        return Result("", f"{err}Login timeout expired.\n{err}TCP Provider: Error code 0x2AF9.\n{err}A network-related or instance-specific error has occurred while establishing a connection to SQL Server. "
                          f"Server is not found or not accessible.\n(servidores del laboratorio: mssql-01 y tienda-sql.database.windows.net)", 1)
    info = MSSQL_SERVERS[name]
    if port and port != "1433":
        return Result("", f"{err}Login timeout expired.\n{err}TCP Provider: Error code 0x274D.", 1)
    if not info["azure"] and not o["C"] and (o["N"] or "mandatory").lower() not in ("o", "optional", "false", "no"):
        return Result("", f"{err}SSL Provider: [error:0A000086:SSL routines::certificate verify failed:self-signed certificate].\n"
                          f"{err}Client unable to establish connection. For solutions related to encryption errors, see https://go.microsoft.com/fwlink/?linkid=2226722.\n"
                          "(pista: el certificado de mssql-01 es autofirmado: añade -C / --trust-server-certificate)", 1)
    entra = o["G"] or (o["authentication-method"] or "").lower().startswith("activedirectory")
    if entra:
        if not info["azure"]:
            return Result("", f"{err}Login failed for user ''. (Entra ID sólo aplica a Azure SQL)", 1)
        login = o["U"] or f"{sess.username}@tienda.onmicrosoft.com"
    else:
        login = o["U"] or sess.env.get("SQLCMDUSER")
        if o["E"]:
            return Result("", f"{err}Login failed. The login is from an untrusted domain and cannot be used with Integrated authentication.", 1)
        if not login:
            return Result("", f"{err}Login failed for user ''.", 1)
        pw = o["P"] if o["P"] is not None else sess.env.get("SQLCMDPASSWORD")
        if pw is None:
            pw = sess.read_secret("Password: ")
        if info["logins"].get(login) != pw:
            return Result("", f"{err}Login failed for user '{login}'.", 1)
    db = o["d"] or ("master" if not info["azure"] else "master")
    srv = _mssql(sess)[name]
    if db not in srv["dbs"]:
        return Result("", f"{err}Cannot open database \"{db}\" requested by the login. The login failed.\n{err}Login failed for user '{login}'.", 1)
    cl = SqlCmd(sess, name, login, db, o)
    text = o["Q"] or o["q"]
    if o["i"]:
        text = _vfs_read(sess, o["i"], "sqlcmd")
    elif text is None and stdin:
        text = stdin
    if text is not None:
        out, rc = cl.run(text)
        if o["o"]:
            _vfs_write(sess, o["o"], out, "sqlcmd")
            out = ""
        if rc and o["b"]:
            return Result("", out.rstrip("\n"), 1)
        if rc:
            msgs = [b for b in out.split("\n") if b]
            return Result(out, "", 1 if o["b"] else 0)
        if o["Q"] or not sess.interactive:
            return out
    if not sess.interactive:
        return ""
    n = {"i": 1}

    def prompt():
        return f"{n['i']}> "

    def handler(stmt):
        n["i"] = 1
        out, rc = cl.run(stmt)
        return out
    _interactive_loop(sess, prompt, lambda: (n.__setitem__("i", n["i"] + 1) or f"{n['i']}> "), handler, None, go_word="GO")
    return ""


# ====================================================================== Kafka
KAFKA_HOSTS = {"kafka-01", "kafka-02", "kafka-03", "kafka-01.lab.local", "kafka-02.lab.local", "kafka-03.lab.local", "kafka", "kafka.lab.local",
               "10.20.0.31", "10.20.0.32", "10.20.0.33"}


def _kafka(sess):
    st = _st(sess)
    if "kafka" not in st:
        st["kafka"] = {
            "topics": {
                "orders.created": {"id": "q0J9pZ3rT7iBxkS1Wd4cXg", "partitions": [{"start": 0, "end": e, "msgs": {}} for e in (4210, 4188, 4302)], "rf": 3,
                                   "config": {"retention.ms": "604800000", "min.insync.replicas": "2"}, "isr_down": []},
                "payments.events": {"id": "M1o8sKf2RdeuYt0aVb7nQw", "partitions": [{"start": 0, "end": e, "msgs": {}} for e in (1200, 1180, 1215)], "rf": 3,
                                    "config": {"cleanup.policy": "delete"}, "isr_down": [2]},
                "orders.dlq": {"id": "Zx3Kq9WmRPa6bT1yUe0fJg", "partitions": [{"start": 0, "end": 7, "msgs": {}}], "rf": 3, "config": {}, "isr_down": []},
            },
            "groups": {
                "billing-service": {"offsets": {"orders.created": {"0": 3600, "1": 4188, "2": 3950}}, "members": [
                    {"id": "billing-service-7d9f-1-6c1e2a", "host": "/10.244.2.31", "client": "billing-service-7d9f-1", "parts": {"orders.created": [0, 1]}},
                    {"id": "billing-service-7d9f-2-91ab03", "host": "/10.244.3.17", "client": "billing-service-7d9f-2", "parts": {"orders.created": [2]}}]},
                "fraud-detector": {"offsets": {"payments.events": {"0": 1200, "1": 1100, "2": 1215}}, "members": []},
            },
        }
        sess.save()
    return st["kafka"]


def _kafka_msg(topic, p, o, part):
    m = part["msgs"].get(str(o))
    if m:
        return m
    if topic == "orders.created":
        oid = 100000 + o * 3 + p
        return [f"order-{oid}", json.dumps({"orderId": oid, "customerId": 1 + (oid % 97), "total": round(10 + (oid % 500) * 1.37, 2), "status": "CREATED"}), None]
    if topic == "payments.events":
        pid = 50000 + o * 3 + p
        return [f"pay-{pid}", json.dumps({"paymentId": pid, "orderId": 100000 + pid % 9000, "status": ["AUTHORIZED", "CAPTURED", "DECLINED"][pid % 3]}), None]
    return [None, json.dumps({"orderId": 100000 + o, "error": "schema validation failed: missing field 'customerId'"}), None]


def _kafka_bootstrap(sess, o, prog):
    bs = o.get("bootstrap-server") or o.get("broker-list")
    if not bs:
        raise Fail(f'Missing required argument "[bootstrap-server]"\n(uso: {prog} --bootstrap-server kafka-01:9092 ...)')
    for item in bs.split(","):
        host, _, port = item.partition(":")
        if host in KAFKA_HOSTS and (port or "9092") == "9092":
            return host
        if host in ("localhost", "127.0.0.1"):
            continue
    first = bs.split(",")[0]
    raise Fail(f"[{now().strftime('%Y-%m-%d %H:%M:%S,%f')[:-3]}] WARN [AdminClient clientId=adminclient-1] Connection to node -1 ({first.split(':')[0]}/{first}) could not be established. Broker may not be available. (org.apache.kafka.clients.NetworkClient)\n"
               "Exception in thread \"main\" org.apache.kafka.common.errors.TimeoutException: Timed out waiting for a node assignment. Call: listTopics\n"
               "(brokers del laboratorio: kafka-01:9092, kafka-02:9092, kafka-03:9092)")


KAFKA_COMMON = {"bootstrap-server": ["--bootstrap-server"], "broker-list": ["--broker-list"], "command-config": ["--command-config", "--consumer.config", "--producer.config"]}


def _no_zk(args):
    if any(a.startswith("--zookeeper") for a in args):
        raise Fail("Exception in thread \"main\" joptsimple.UnrecognizedOptionException: zookeeper is not a recognized option\n"
                   "(desde Kafka 3.0 se usa --bootstrap-server; el clúster corre en modo KRaft)")


@soft_command("kafka-topics.sh", "kafka-topics", help="Gestiona topics de Kafka (KRaft, 3 brokers)", area=A_DATA,
              usage="kafka-topics.sh --bootstrap-server kafka-01:9092 --list | --describe --topic orders.created | --create --topic t --partitions 3 --replication-factor 3 | --alter --topic t --partitions 6 | --delete --topic t")
def kafka_topics(sess, args, stdin):
    _no_zk(args)
    pos, o, _ = parse_flags(args, values={**KAFKA_COMMON, "topic": ["--topic"], "partitions": ["--partitions"], "replication-factor": ["--replication-factor"]},
                            bools={"list": ["--list"], "describe": ["--describe"], "create": ["--create"], "delete": ["--delete"], "alter": ["--alter"],
                                   "if-not-exists": ["--if-not-exists"], "if-exists": ["--if-exists"], "under": ["--under-replicated-partitions"],
                                   "exclude-internal": ["--exclude-internal"], "version": ["--version"], "unavailable": ["--unavailable-partitions"]},
                            multi={"config": ["--config"]}, cmd="kafka-topics")
    if o["version"]:
        return "3.7.1"
    _kafka_bootstrap(sess, o, "kafka-topics.sh")
    k = _kafka(sess)
    topics = k["topics"]
    t = o["topic"]
    if o["list"]:
        names = sorted(topics) + ([] if o["exclude-internal"] else ["__consumer_offsets"])
        return join(sorted(names))
    if o["create"]:
        if not t:
            raise Fail("Missing required argument \"[topic]\"")
        if t in topics:
            if o["if-not-exists"]:
                return ""
            raise Fail(f"Error while executing topic command : Topic '{t}' already exists.\n[{now_iso()}] ERROR org.apache.kafka.common.errors.TopicExistsException: Topic '{t}' already exists.")
        rf = int(o["replication-factor"] or 3)
        n = int(o["partitions"] or 1)
        if rf > 3:
            raise Fail(f"Error while executing topic command : Unable to replicate the partition {rf} time(s): The target replication factor of {rf} cannot be reached because only 3 broker(s) are registered.")
        if not re.fullmatch(r"[a-zA-Z0-9._-]+", t):
            raise Fail(f"Error while executing topic command : Topic name \"{t}\" is illegal, it contains a character other than ASCII alphanumerics, '.', '_' and '-'")
        topics[t] = {"id": _hexid(22), "partitions": [{"start": 0, "end": 0, "msgs": {}} for _ in range(n)], "rf": rf,
                     "config": dict(c_.split("=", 1) for c_ in o["config"] if "=" in c_), "isr_down": []}
        sess.save()
        warn = "WARNING: Due to limitations in metric names, topics with a period ('.') or underscore ('_') could collide. To avoid issues it is best to use either, but not both.\n" if ("." in t and "_" in t) else ""
        return f"{warn}Created topic {t}."
    if o["delete"] or o["alter"] or (o["describe"] and t):
        if t and t not in topics and t != "__consumer_offsets":
            if o["if-exists"]:
                return ""
            raise Fail(f"Error while executing topic command : Topic '{t}' does not exist as expected\n[{now_iso()}] ERROR java.lang.IllegalArgumentException: Topic '{t}' does not exist as expected")
    if o["delete"]:
        del topics[t]
        for g in k["groups"].values():
            g["offsets"].pop(t, None)
        sess.save()
        return ""
    if o["alter"]:
        n = int(o["partitions"] or 0)
        cur = len(topics[t]["partitions"])
        if n <= cur:
            raise Fail(f"Error while executing topic command : The topic {t} currently has {cur} partition(s); {n} would not be an increase.")
        topics[t]["partitions"] += [{"start": 0, "end": 0, "msgs": {}} for _ in range(n - cur)]
        sess.save()
        return "WARNING: If partitions are increased for a topic that has a key, the partition logic or ordering of the messages will be affected\nAdding partitions succeeded!"
    if o["describe"]:
        out = []
        for name in ([t] if t else sorted(topics)):
            if name == "__consumer_offsets":
                out.append("Topic: __consumer_offsets\tTopicId: Hb3oQ1xLSa6Wb0Z3cTi4kA\tPartitionCount: 50\tReplicationFactor: 3\tConfigs: compression.type=producer,cleanup.policy=compact,segment.bytes=104857600")
                continue
            tp = topics[name]
            lines = []
            for i, _p in enumerate(tp["partitions"]):
                reps = [((i + j) % 3) + 1 for j in range(tp["rf"])]
                isr = [r for r in reps if not (i in tp["isr_down"] and r == reps[-1])]
                if o["under"] and len(isr) == len(reps):
                    continue
                if o["unavailable"]:
                    continue
                lines.append(f"\tTopic: {name}\tPartition: {i}\tLeader: {reps[0]}\tReplicas: {','.join(map(str, reps))}\tIsr: {','.join(map(str, isr))}")
            if o["under"] or o["unavailable"]:
                out += lines
                continue
            cfg = ",".join(f"{k_}={v}" for k_, v in tp["config"].items())
            out.append(f"Topic: {name}\tTopicId: {tp['id']}\tPartitionCount: {len(tp['partitions'])}\tReplicationFactor: {tp['rf']}\tConfigs: {cfg}")
            out += lines
        return join(out)
    raise Fail("Exactly one of the following arguments is required: --list, --describe, --create, --alter, --delete")


@soft_command("kafka-console-producer.sh", "kafka-console-producer", help="Produce mensajes a un topic desde stdin", area=A_DATA,
              usage="echo '{\"id\":1}' | kafka-console-producer.sh --bootstrap-server kafka-01:9092 --topic orders.created [--property parse.key=true --property key.separator=:]")
def kafka_producer(sess, args, stdin):
    _no_zk(args)
    pos, o, _ = parse_flags(args, values={**KAFKA_COMMON, "topic": ["--topic"], "acks": ["--request-required-acks"], "compression": ["--compression-codec"]},
                            bools={"sync": ["--sync"]}, multi={"property": ["--property"], "producer-property": ["--producer-property"]}, cmd="kafka-console-producer")
    _kafka_bootstrap(sess, o, "kafka-console-producer.sh")
    if not o["topic"]:
        raise Fail('Missing required argument "[topic]"')
    k = _kafka(sess)
    t = o["topic"]
    props = dict(p.split("=", 1) for p in o["property"] if "=" in p)
    parse_key = props.get("parse.key", "false") == "true"
    sep = props.get("key.separator", "\t")
    lines = stdin.splitlines() if stdin else []
    if not stdin and sess.interactive:
        while True:
            try:
                l = sess.readline(">")
            except EOFError:
                break
            lines.append(l)
    if t not in k["topics"]:
        if not lines:
            return ""
        ts = now().strftime("%Y-%m-%d %H:%M:%S,%f")[:-3]
        raise Fail(f"[{ts}] WARN [Producer clientId=console-producer] Error while fetching metadata with correlation id 3 : {{{t}=UNKNOWN_TOPIC_OR_PARTITION}} (org.apache.kafka.clients.NetworkClient)\n"
                   f"[{ts}] ERROR Error when sending message to topic {t} with key: null, value: {len(lines[0])} bytes with error: (org.apache.kafka.clients.producer.internals.ErrorLoggingCallback)\n"
                   f"org.apache.kafka.common.errors.TimeoutException: Topic {t} not present in metadata after 60000 ms.\n(auto.create.topics.enable=false: créalo con kafka-topics.sh --create)")
    tp = k["topics"][t]
    n = len(tp["partitions"])
    rr = random.randint(0, n - 1)
    errs = []
    for l in lines:
        if not l.strip():
            continue
        key = None
        val = l
        if parse_key:
            if sep not in l:
                errs.append(f"org.apache.kafka.common.KafkaException: No key separator found on line number 1: '{l}'")
                break
            key, val = l.split(sep, 1)
        p = (sum(ord(c_) for c_ in key) % n) if key is not None else rr
        part = tp["partitions"][p]
        part["msgs"][str(part["end"])] = [key, val, now_iso()]
        part["end"] += 1
    sess.save()
    return Result("", "\n".join(errs), 1 if errs else 0)


def _commit_group(k, group, topic, pos):
    g = k["groups"].setdefault(group, {"offsets": {}, "members": []})
    g["offsets"].setdefault(topic, {}).update({str(p): o for p, o in pos.items()})


@soft_command("kafka-console-consumer.sh", "kafka-console-consumer", help="Consume mensajes de un topic (opcionalmente con consumer group)", area=A_DATA,
              usage="kafka-console-consumer.sh --bootstrap-server kafka-01:9092 --topic orders.created --from-beginning --max-messages 5 [--group g] [--property print.key=true] [--partition 0 --offset 100]")
def kafka_consumer(sess, args, stdin):
    _no_zk(args)
    pos, o, _ = parse_flags(args, values={**KAFKA_COMMON, "topic": ["--topic"], "group": ["--group"], "max": ["--max-messages"], "partition": ["--partition"],
                                          "offset": ["--offset"], "timeout": ["--timeout-ms"], "isolation": ["--isolation-level"], "formatter": ["--formatter"],
                                          "include": ["--include", "--whitelist"]},
                            bools={"from-beginning": ["--from-beginning"], "skip": ["--skip-message-on-error"]},
                            multi={"property": ["--property"], "consumer-property": ["--consumer-property"]}, cmd="kafka-console-consumer")
    _kafka_bootstrap(sess, o, "kafka-console-consumer.sh")
    k = _kafka(sess)
    t = o["topic"]
    if not t and not o["include"]:
        raise Fail("Exactly one of include/topic is required.")
    if o["include"]:
        rx = re.compile(o["include"])
        topics = [x for x in sorted(k["topics"]) if rx.fullmatch(x)]
    else:
        topics = [t]
    for cp in o["consumer-property"]:
        if cp.startswith("group.id="):
            o["group"] = o["group"] or cp.split("=", 1)[1]
    props = dict(p.split("=", 1) for p in o["property"] if "=" in p)
    show = {x: props.get(f"print.{x}", "false") == "true" for x in ("key", "partition", "offset", "timestamp", "headers")}
    sep = props.get("key.separator", "\t")
    maxn = int(o["max"]) if o["max"] else None
    cap = maxn if maxn is not None else 100
    out, count = [], 0
    warn = []
    for t in topics:
        if t not in k["topics"]:
            warn.append(f"[{now().strftime('%Y-%m-%d %H:%M:%S,%f')[:-3]}] WARN [Consumer clientId=console-consumer, groupId={o['group'] or 'console-consumer-' + str(random.randint(10000, 99999))}] Error while fetching metadata with correlation id 2 : {{{t}=UNKNOWN_TOPIC_OR_PARTITION}} (org.apache.kafka.clients.NetworkClient)")
            continue
        tp = k["topics"][t]
        g = k["groups"].get(o["group"]) if o["group"] else None
        parts = range(len(tp["partitions"]))
        if o["partition"] is not None:
            if o["group"]:
                raise Fail("Options group and partition cannot be specified together.")
            pi = int(o["partition"])
            if pi >= len(tp["partitions"]):
                raise Fail(f"(simulador) la partición {pi} no existe en {t} (tiene {len(tp['partitions'])})")
            parts = [pi]
        newpos = {}
        for p in parts:
            part = tp["partitions"][p]
            if o["offset"] is not None and o["partition"] is not None:
                start = part["start"] if o["offset"] == "earliest" else part["end"] if o["offset"] == "latest" else max(part["start"], min(int(o["offset"]), part["end"]))
            elif g and str(p) in g["offsets"].get(t, {}):
                start = g["offsets"][t][str(p)]
            else:
                start = part["start"] if o["from-beginning"] else part["end"]
            off = start
            while off < part["end"] and count < cap:
                key, val, ts = _kafka_msg(t, p, off, part)
                line = []
                if show["timestamp"]:
                    line.append(f"CreateTime:{int(now().timestamp() * 1000) - (part['end'] - off) * 1000}")
                if show["partition"]:
                    line.append(f"Partition:{p}")
                if show["offset"]:
                    line.append(f"Offset:{off}")
                if show["key"]:
                    line.append(str(key) if key is not None else "null")
                line.append(val)
                out.append(sep.join(line))
                count += 1
                off += 1
            newpos[p] = off
        if o["group"]:
            _commit_group(k, o["group"], t, newpos)
    sess.save()
    err = warn[:]
    if maxn is None:
        if o["timeout"]:
            err.append(f"[{now().strftime('%Y-%m-%d %H:%M:%S,%f')[:-3]}] ERROR Error processing message, terminating consumer process:  (kafka.tools.ConsoleConsumer$)\norg.apache.kafka.common.errors.TimeoutException")
        else:
            err.append("(simulador: el consumidor seguiría escuchando nuevos mensajes; se corta aquí como si pulsaras Ctrl+C"
                       + (f"; salida limitada a {cap} mensajes, usa --max-messages" if count >= cap else "") + ")")
    err.append(f"Processed a total of {count} messages")
    return Result(join(out), "\n".join(err), 0)


def _group_state(g):
    return "Stable" if g["members"] else "Empty"


def _describe_group(k, name, mode=None):
    g = k["groups"][name]
    if mode == "state":
        return [f"\nGROUP                     COORDINATOR (ID)          ASSIGNMENT-STRATEGY  STATE           #MEMBERS",
                f"{name:<25} kafka-02:9092 (2)         {'range' if g['members'] else '':<20} {_group_state(g):<15} {len(g['members'])}"]
    if mode == "members":
        rows = [[name, m["id"], m["host"], m["client"], sum(len(v) for v in m["parts"].values())] for m in g["members"]]
        return ["", table(["GROUP", "CONSUMER-ID", "HOST", "CLIENT-ID", "#PARTITIONS"], rows, "  ")] if rows else [f"\nConsumer group '{name}' has no active members."]
    rows = []
    for t, offs in sorted(g["offsets"].items()):
        if t not in k["topics"]:
            continue
        for p, part in enumerate(k["topics"][t]["partitions"]):
            cur = offs.get(str(p))
            mem = next((m for m in g["members"] if p in m["parts"].get(t, [])), None)
            rows.append([name, t, p, cur if cur is not None else "-", part["end"], part["end"] - cur if cur is not None else "-",
                         mem["id"] if mem else "-", mem["host"] if mem else "-", mem["client"] if mem else "-"])
    head = [] if g["members"] else [f"\nConsumer group '{name}' has no active members."]
    return head + ["", table(["GROUP", "TOPIC", "PARTITION", "CURRENT-OFFSET", "LOG-END-OFFSET", "LAG", "CONSUMER-ID", "HOST", "CLIENT-ID"], rows, "  ")]


@soft_command("kafka-consumer-groups.sh", "kafka-consumer-groups", help="Consumer groups de Kafka: lag, miembros y reset de offsets", area=A_DATA,
              usage="kafka-consumer-groups.sh --bootstrap-server kafka-01:9092 --list | --describe --group billing-service [--members|--state] | --reset-offsets --group g --topic t --to-earliest|--to-latest|--shift-by -10 --execute | --delete --group g")
def kafka_groups(sess, args, stdin):
    _no_zk(args)
    pos, o, _ = parse_flags(args, values={**KAFKA_COMMON, "group": ["--group"], "topic": ["--topic"], "to-offset": ["--to-offset"], "shift-by": ["--shift-by"],
                                          "to-datetime": ["--to-datetime"], "timeout": ["--timeout"]},
                            bools={"list": ["--list"], "describe": ["--describe"], "delete": ["--delete"], "reset": ["--reset-offsets"], "all-groups": ["--all-groups"],
                                   "all-topics": ["--all-topics"], "to-earliest": ["--to-earliest"], "to-latest": ["--to-latest"], "to-current": ["--to-current"],
                                   "execute": ["--execute"], "dry-run": ["--dry-run"], "members": ["--members"], "state": ["--state"], "offsets": ["--offsets"],
                                   "verbose": ["--verbose"]}, cmd="kafka-consumer-groups")
    _kafka_bootstrap(sess, o, "kafka-consumer-groups.sh")
    k = _kafka(sess)
    groups = k["groups"]
    if o["list"]:
        return join(sorted(groups))
    names = sorted(groups) if o["all-groups"] else [o["group"]] if o["group"] else []
    if not names:
        raise Fail("Option [describe|delete|reset-offsets] takes one of these options: [all-groups], [group]")
    for n in names:
        if n not in groups:
            if o["delete"]:
                raise Fail(f"Error: Deletion of some consumer groups failed:\n* Group '{n}' could not be deleted due to: java.util.concurrent.ExecutionException: org.apache.kafka.common.errors.GroupIdNotFoundException: The group id does not exist.")
            raise Fail(f"Error: Consumer group '{n}' does not exist.")
    if o["describe"]:
        out = []
        for n in names:
            out += _describe_group(k, n, "members" if o["members"] else "state" if o["state"] else None)
        return join(out)
    if o["delete"]:
        busy = [n for n in names if groups[n]["members"]]
        if busy:
            raise Fail("Error: Deletion of some consumer groups failed:\n" + "\n".join(f"* Group '{n}' could not be deleted due to: java.util.concurrent.ExecutionException: org.apache.kafka.common.errors.GroupNotEmptyException: The group is not empty." for n in busy))
        for n in names:
            del groups[n]
        sess.save()
        return "Deletion of requested consumer groups (" + ", ".join(f"'{n}'" for n in names) + ") was successful."
    if o["reset"]:
        out = []
        for n in names:
            g = groups[n]
            if g["members"] and (o["execute"]):
                raise Fail(f"Error: Assignments can only be reset if the group '{n}' is inactive, but the current state is Stable.\n"
                           f"(pista: para los consumidores del grupo (p.ej. escala el deployment a 0) o usa --dry-run)")
            if o["all-topics"]:
                tlist = sorted(g["offsets"])
            elif o["topic"]:
                tname, _, plist = o["topic"].partition(":")
                tlist = [tname]
            else:
                raise Fail("Option [reset-offsets] needs one of: [all-topics], [topic]")
            rows = []
            for t in tlist:
                if t not in k["topics"]:
                    raise Fail(f"Error: Executing consumer group command failed due to org.apache.kafka.common.errors.UnknownTopicOrPartitionException: This server does not host this topic-partition.")
                parts = k["topics"][t]["partitions"]
                sel = [int(x) for x in plist.split(",")] if (o["topic"] and ":" in o["topic"] and plist) else range(len(parts))
                new = {}
                for p in sel:
                    part = parts[p]
                    cur = g["offsets"].get(t, {}).get(str(p), part["end"])
                    if o["to-earliest"]:
                        v = part["start"]
                    elif o["to-latest"]:
                        v = part["end"]
                    elif o["to-offset"] is not None:
                        v = int(o["to-offset"])
                    elif o["shift-by"] is not None:
                        v = cur + int(o["shift-by"])
                    elif o["to-datetime"]:
                        v = max(part["start"], part["end"] - 500)
                    elif o["to-current"]:
                        v = cur
                    else:
                        raise Fail("Option [reset-offsets] needs one of: --to-earliest, --to-latest, --to-offset, --shift-by, --to-datetime, --to-current")
                    v = max(part["start"], min(part["end"], v))
                    new[p] = v
                    rows.append([n, t, p, v])
                if o["execute"]:
                    _commit_group(k, n, t, new)
            out += ["", table(["GROUP", "TOPIC", "PARTITION", "NEW-OFFSET"], rows, "  ")]
        if o["execute"]:
            sess.save()
        elif not o["dry-run"]:
            out.insert(0, "WARN: No action will be performed as the --execute option is missing. In a future major release, the default behavior of this command will be to prompt the user before executing the reset rather than doing a dry run. You should add the --dry-run option explicitly if you are scripting this command and want to keep the current default behavior without prompting.")
        return join(out)
    raise Fail("Command must include exactly one action: --list, --describe, --delete, --reset-offsets")


@soft_command("kafka-configs.sh", "kafka-configs", help="Consulta/modifica configuración dinámica de topics y brokers", area=A_DATA,
              usage="kafka-configs.sh --bootstrap-server kafka-01:9092 --entity-type topics --entity-name orders.created --describe | --alter --add-config retention.ms=86400000")
def kafka_configs(sess, args, stdin):
    _no_zk(args)
    pos, o, _ = parse_flags(args, values={**KAFKA_COMMON, "entity-type": ["--entity-type"], "entity-name": ["--entity-name"], "add-config": ["--add-config"],
                                          "delete-config": ["--delete-config"]},
                            bools={"describe": ["--describe"], "alter": ["--alter"], "all": ["--all"]}, cmd="kafka-configs")
    _kafka_bootstrap(sess, o, "kafka-configs.sh")
    k = _kafka(sess)
    if o["entity-type"] in ("brokers", "broker"):
        return f"Dynamic configs for broker {o['entity-name'] or 1} are:\n  log.retention.hours=168 sensitive=false synonyms={{STATIC_BROKER_CONFIG:log.retention.hours=168}}\n  min.insync.replicas=2 sensitive=false"
    t = o["entity-name"]
    if o["entity-type"] not in ("topics", "topic") or not t:
        raise Fail("(simulador) usa --entity-type topics --entity-name <topic>")
    if t not in k["topics"]:
        raise Fail(f"Error while executing config command with args '{' '.join(args)}'\njava.util.concurrent.ExecutionException: org.apache.kafka.common.errors.UnknownTopicOrPartitionException: The topic '{t}' does not exist.")
    cfg = k["topics"][t]["config"]
    if o["alter"]:
        for item in (o["add-config"] or "").split(","):
            if "=" in item:
                a, b = item.split("=", 1)
                cfg[a.strip()] = b.strip()
        for item in (o["delete-config"] or "").split(","):
            cfg.pop(item.strip(), None)
        sess.save()
        return f"Completed updating config for topic {t}."
    return f"Dynamic configs for topic {t} are:\n" + join(f"  {a}={b} sensitive=false synonyms={{DYNAMIC_TOPIC_CONFIG:{a}={b}}}" for a, b in cfg.items())


# ====================================================================== Apache Pulsar
def _pulsar(sess):
    st = _st(sess)
    if "pulsar" not in st:
        st["pulsar"] = {"clusters": ["pulsar-cluster-1"],
                        "tenants": {"public": {"admin_roles": [], "namespaces": {"default": {"retention": None, "ttl": None}}},
                                    "tienda": {"admin_roles": ["tienda-admin"], "namespaces": {"orders": {"retention": {"retentionTimeInMinutes": 10080, "retentionSizeInMB": 10240}, "ttl": None},
                                                                                              "notifications": {"retention": None, "ttl": 3600}}}},
                        "topics": {"persistent://tienda/orders/order-events": {"partitions": 0, "in": 18250, "storage": 5_812_331,
                                                                               "subs": {"billing-sub": {"type": "Shared", "backlog": 0, "consumers": 2},
                                                                                        "analytics-sub": {"type": "Failover", "backlog": 1432, "consumers": 0}}},
                                   "persistent://tienda/notifications/email": {"partitions": 3, "in": 920, "storage": 211_004,
                                                                              "subs": {"mailer": {"type": "Key_Shared", "backlog": 12, "consumers": 1}}}}}
        sess.save()
    return st["pulsar"]


def _ptopic(name):
    if name.startswith(("persistent://", "non-persistent://")):
        return name
    parts = name.split("/")
    if len(parts) == 3:
        return "persistent://" + name
    return f"persistent://public/default/{name}"


def _pulsar_err(code, reason):
    return f"{reason}\n\nReason: HTTP {code} {reason}" if code != 404 else f"{reason}\n\nReason: {reason}"


@soft_command("pulsar-admin", help="Administración de Apache Pulsar (tenants, namespaces, topics, suscripciones)", area=A_DATA,
              usage="pulsar-admin tenants list | namespaces list tienda | namespaces set-retention tienda/orders --size 10G --time 7d | topics list tienda/orders | topics stats persistent://tienda/orders/order-events | topics create-partitioned-topic persistent://t/ns/x -p 3")
def pulsar_admin(sess, args, stdin):
    args = [a for i, a in enumerate(args) if not (a == "--admin-url" or (i > 0 and args[i - 1] == "--admin-url"))]
    if args and args[0].startswith("--admin-url="):
        args = args[1:]
    if not args:
        raise Fail("Usage: pulsar-admin [options] [command] [command options]\n  Commands: clusters, brokers, tenants, namespaces, topics, functions, sinks, sources")
    p = _pulsar(sess)
    grp, verb, rest = args[0], (args[1] if len(args) > 1 else ""), args[2:]
    pos, o, _ = parse_flags(rest, values={"p": ["-p", "--partitions"], "size": ["--size", "-s"], "time": ["--time", "-t"], "ttl": ["--messageTTL", "-ttl"],
                                          "sub": ["--subscription"], "c": ["--allowed-clusters", "-c"], "r": ["--admin-roles", "-r"]},
                            bools={"force": ["-f", "--force"]}, allow_unknown=True, cmd="pulsar-admin")
    if grp == "clusters":
        if verb == "list":
            return join(p["clusters"])
        if verb == "get":
            return json.dumps({"serviceUrl": "http://pulsar-broker.pulsar.svc:8080", "brokerServiceUrl": "pulsar://pulsar-broker.pulsar.svc:6650"}, indent=2)
    if grp == "brokers":
        if verb == "list":
            return join([f"pulsar-broker-{i}.pulsar-broker.pulsar.svc.cluster.local:8080" for i in range(3)])
        if verb == "healthcheck":
            return "ok"
    if grp == "tenants":
        if verb == "list":
            return join(sorted(p["tenants"]))
        name = pos[0] if pos else None
        if verb == "create":
            if name in p["tenants"]:
                raise Fail(_pulsar_err(409, "Tenant already exists"))
            p["tenants"][name] = {"admin_roles": (o["r"] or "").split(",") if o["r"] else [], "namespaces": {}}
            sess.save()
            return ""
        if verb == "get":
            if name not in p["tenants"]:
                raise Fail(_pulsar_err(404, "Tenant does not exist"))
            return json.dumps({"adminRoles": p["tenants"][name]["admin_roles"], "allowedClusters": p["clusters"]}, indent=2)
        if verb == "delete":
            if name not in p["tenants"]:
                raise Fail(_pulsar_err(404, "Tenant does not exist"))
            if p["tenants"][name]["namespaces"] and not o["force"]:
                raise Fail(_pulsar_err(409, "The tenant still has active namespaces"))
            del p["tenants"][name]
            sess.save()
            return ""
    if grp == "namespaces":
        if verb == "list":
            t = pos[0] if pos else ""
            if t not in p["tenants"]:
                raise Fail(_pulsar_err(404, "Tenant does not exist"))
            return join(f"{t}/{n}" for n in sorted(p["tenants"][t]["namespaces"]))
        ns = pos[0] if pos else ""
        t, _, n = ns.partition("/")
        if t not in p["tenants"]:
            raise Fail(_pulsar_err(404, "Tenant does not exist"))
        nss = p["tenants"][t]["namespaces"]
        if verb == "create":
            if n in nss:
                raise Fail(_pulsar_err(409, "Namespace already exists"))
            nss[n] = {"retention": None, "ttl": None}
            sess.save()
            return ""
        if n not in nss:
            raise Fail(_pulsar_err(404, "Namespace does not exist"))
        if verb == "delete":
            if any(tp.split("://")[1].startswith(ns + "/") for tp in p["topics"]) and not o["force"]:
                raise Fail(_pulsar_err(409, "Cannot delete non empty namespace"))
            del nss[n]
            sess.save()
            return ""
        if verb == "policies":
            return json.dumps({"bundles": {"numBundles": 4}, "retention_policies": nss[n]["retention"], "message_ttl_in_seconds": nss[n]["ttl"],
                               "replication_clusters": p["clusters"], "deleted": False, "schema_compatibility_strategy": "UNDEFINED"}, indent=2)
        if verb == "set-retention":
            def mb(v):
                m = re.fullmatch(r"(-?\d+)([KMGT]?)", v or "0", re.I)
                return int(m.group(1)) * {"": 1, "K": 1, "M": 1, "G": 1024, "T": 1024 * 1024}[m.group(2).upper()] if m else 0

            def mins(v):
                m = re.fullmatch(r"(-?\d+)([smhdw]?)", v or "0")
                return int(m.group(1)) * {"": 1, "s": 1, "m": 1, "h": 60, "d": 1440, "w": 10080}[m.group(2)] // (60 if m.group(2) == "s" else 1) if m else 0
            nss[n]["retention"] = {"retentionTimeInMinutes": mins(o["time"]), "retentionSizeInMB": mb(o["size"])}
            sess.save()
            return ""
        if verb == "get-retention":
            return json.dumps(nss[n]["retention"] or {"retentionTimeInMinutes": 0, "retentionSizeInMB": 0}, indent=2)
        if verb == "set-message-ttl":
            nss[n]["ttl"] = int(o["ttl"] or 0)
            sess.save()
            return ""
        if verb == "get-message-ttl":
            return str(nss[n]["ttl"]) if nss[n]["ttl"] is not None else "null"
    if grp in ("topics", "persistent"):
        if verb in ("list", "list-partitioned-topics"):
            ns = pos[0] if pos else ""
            t, _, n = ns.partition("/")
            if t not in p["tenants"] or n not in p["tenants"][t]["namespaces"]:
                raise Fail(_pulsar_err(404, "Namespace does not exist"))
            out = []
            for name, tp in sorted(p["topics"].items()):
                if name.split("://")[1].startswith(ns + "/"):
                    if verb == "list" and tp["partitions"]:
                        out += [f"{name}-partition-{i}" for i in range(tp["partitions"])]
                    elif verb == "list" or tp["partitions"]:
                        out.append(name)
            return join(out)
        if not pos:
            raise Fail(f"Need to provide a topic name (pulsar-admin topics {verb} persistent://tenant/namespace/topic)")
        name = _ptopic(pos[0])
        tenant, ns_name = name.split("://")[1].split("/")[:2]
        if verb in ("create", "create-partitioned-topic"):
            if tenant not in p["tenants"] or ns_name not in p["tenants"][tenant]["namespaces"]:
                raise Fail(_pulsar_err(404, "Namespace does not exist"))
            if name in p["topics"]:
                raise Fail(_pulsar_err(409, "This topic already exists"))
            if verb == "create-partitioned-topic" and not o["p"]:
                raise Fail("The following option is required: [-p | --partitions]")
            p["topics"][name] = {"partitions": int(o["p"] or 0), "in": 0, "storage": 0, "subs": {}}
            sess.save()
            return ""
        tp = p["topics"].get(name)
        if not tp:
            raise Fail(_pulsar_err(404, "Topic not found" if verb != "stats" else f"Topic {name} not found"))
        if verb in ("delete", "delete-partitioned-topic"):
            if any(s_["consumers"] for s_ in tp["subs"].values()) and not o["force"]:
                raise Fail(_pulsar_err(412, "Topic has active producers/subscriptions"))
            del p["topics"][name]
            sess.save()
            return ""
        if verb in ("stats", "partitioned-stats"):
            subs = {s: {"msgRateOut": round(random.uniform(5, 40), 3) if d["consumers"] else 0.0, "msgBacklog": d["backlog"], "type": d["type"],
                        "msgRateExpired": 0.0, "unackedMessages": 0, "consumers": [{"consumerName": f"{s}-c{i}", "address": f"/10.244.{i + 1}.12:51234"} for i in range(d["consumers"])]}
                    for s, d in tp["subs"].items()}
            return json.dumps({"msgRateIn": round(random.uniform(10, 60), 3), "msgThroughputIn": round(random.uniform(5000, 30000), 3), "msgInCounter": tp["in"],
                               "storageSize": tp["storage"], "backlogSize": sum(d["backlog"] for d in tp["subs"].values()) * 320,
                               "publishers": [{"producerName": "orders-api-producer", "msgRateIn": 12.4}] if "order" in name else [],
                               "subscriptions": subs, "replication": {}, "deduplicationStatus": "Disabled"}, indent=2)
        if verb == "subscriptions":
            return join(sorted(tp["subs"]))
        sub = o["sub"] or next((pos[i + 1] for i, x in enumerate(pos) if x == "-s" and i + 1 < len(pos)), None)
        if verb == "create-subscription":
            if not sub:
                raise Fail("The following option is required: [-s | --subscription]")
            tp["subs"].setdefault(sub, {"type": "Exclusive", "backlog": 0, "consumers": 0})
            sess.save()
            return ""
        if verb in ("skip-all", "clear-backlog", "unsubscribe", "expire-messages-all-subscriptions"):
            targets = [sub] if sub else list(tp["subs"])
            for s in targets:
                if s not in tp["subs"]:
                    raise Fail(_pulsar_err(404, "Subscription not found"))
                if verb == "unsubscribe":
                    if tp["subs"][s]["consumers"]:
                        raise Fail(_pulsar_err(412, "Subscription has active connected consumers"))
                    del tp["subs"][s]
                else:
                    tp["subs"][s]["backlog"] = 0
            sess.save()
            return ""
        if verb == "lookup":
            return "pulsar://pulsar-broker-1.pulsar-broker.pulsar.svc.cluster.local:6650"
        if verb == "unload":
            return ""
    raise Fail(f"Expected a command, got {grp} {verb}".strip())


@soft_command("pulsar-client", help="Cliente de Apache Pulsar (produce/consume)", area=A_DATA,
              usage="pulsar-client produce persistent://tienda/orders/order-events -m 'hola' -n 10 | pulsar-client consume persistent://tienda/orders/order-events -s analytics-sub -n 5")
def pulsar_client(sess, args, stdin):
    if not args:
        raise Fail("Usage: pulsar-client [options] [command] [command options]\n  Commands: produce, consume")
    pos, o, _ = parse_flags(args[1:], values={"m": ["-m", "--messages"], "n": ["-n", "--num-messages", "--num-produce"], "s": ["-s", "--subscription-name"],
                                              "t": ["-t", "--subscription-type"], "p": ["-p", "--subscription-position"], "url": ["--url"]}, cmd="pulsar-client")
    p = _pulsar(sess)
    if not pos:
        raise Fail("Main parameters are required (\"TopicName\")")
    name = _ptopic(pos[0])
    tp = p["topics"].get(name)
    if args[0] == "produce":
        if not tp:
            tenant, ns_name = name.split("://")[1].split("/")[:2]
            if tenant not in p["tenants"] or ns_name not in p["tenants"][tenant]["namespaces"]:
                raise Fail(f"ERROR org.apache.pulsar.client.cli.PulsarClientTool - Error while producing messages\norg.apache.pulsar.client.api.PulsarClientException$TopicDoesNotExistException: Namespace not found")
            tp = p["topics"][name] = {"partitions": 0, "in": 0, "storage": 0, "subs": {}}
        msgs = (o["m"] or "").split(",") if o["m"] else []
        total = len(msgs) * int(o["n"] or 1)
        tp["in"] += total
        tp["storage"] += total * 64
        for s_ in tp["subs"].values():
            s_["backlog"] += total
        sess.save()
        return f"INFO  org.apache.pulsar.client.cli.PulsarClientTool - {total} messages successfully produced"
    if args[0] == "consume":
        if not tp:
            raise Fail("ERROR org.apache.pulsar.client.cli.PulsarClientTool - Error while consuming messages\nTopic not found")
        if not o["s"]:
            raise Fail("The following option is required: [-s | --subscription-name]")
        sub = tp["subs"].setdefault(o["s"], {"type": o["t"] or "Exclusive", "backlog": 0 if (o["p"] or "Latest") == "Latest" else tp["in"], "consumers": 0})
        n = int(o["n"] or 1)
        got = min(n, sub["backlog"]) if n > 0 else sub["backlog"]
        sub["backlog"] -= got
        sess.save()
        out = []
        for i in range(min(got, 20)):
            out += ["----- got message -----", f"key:[null], properties:[], content:{json.dumps({'event': 'OrderCreated', 'seq': tp['in'] - sub['backlog'] - got + i})}"]
        out.append(f"INFO  org.apache.pulsar.client.cli.PulsarClientTool - {got} messages successfully consumed")
        return join(out)
    raise Fail(f"Expected a command, got {args[0]}")


# ====================================================================== Spark y Parquet
def _data_seed(sess):
    """Crea perezosamente ~/data (CSV, job PySpark, parquet de ejemplo) en la estación."""
    if sess.host["type"] != "workstation":
        return
    st = _st(sess)
    if st.get("data_seeded"):
        return
    vfs, h, u = sess.vfs, sess.home, sess.username
    statuses = ["PAID", "SHIPPED", "PENDING", "CANCELLED", "PAID"]
    rows = [f"{i},{(i % 6) + 1},{round(15 + (i * 7.31) % 240, 2)},{statuses[i % 5]},2026-11-{(i % 28) + 1:02d}" for i in range(1, 41)]
    _ensure_file(vfs, f"{h}/data/raw/orders.csv", "order_id,customer_id,total,status,order_date\n" + "\n".join(rows) + "\n", u)
    _ensure_file(vfs, f"{h}/data/jobs/etl_orders.py", f'''"""ETL de pedidos: CSV bruto -> agregado por estado en Parquet (capa silver)."""
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.appName("etl-orders").getOrCreate()

orders = spark.read.option("header", True).option("inferSchema", True).csv("{h}/data/raw/orders.csv")
by_status = orders.groupBy("status").agg(F.count("*").alias("orders"), F.sum("total").alias("revenue"))
by_status.write.mode("overwrite").parquet("{h}/data/curated/orders_by_status")

spark.stop()
''', u)
    _ensure_file(vfs, f"{h}/data/jobs/pi.py", '''import sys
from random import random
from operator import add
from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("PythonPi").getOrCreate()
partitions = int(sys.argv[1]) if len(sys.argv) > 1 else 2
n = 100000 * partitions
count = spark.sparkContext.parallelize(range(1, n + 1), partitions).map(lambda _: 1 if random() ** 2 + random() ** 2 <= 1 else 0).reduce(add)
print("Pi is roughly %f" % (4.0 * count / n))
spark.stop()
''', u)
    _ensure_file(vfs, f"{h}/data/curated/customers.parquet", _parquet_bytes([["id", "int32"], ["name", "string"], ["country", "string"]],
                                                                                [[1, "Ana Torres", "ES"], [2, "Luis Rovira", "ES"], [3, "María Pérez", "VE"],
                                                                                 [4, "John Smith", "US"], [5, "Camila Gómez", "CO"], [6, "Pedro Alves", "PT"]]), u)
    st["data_seeded"] = True
    sess.save()


def _parquet_bytes(schema, rows, compression="SNAPPY"):
    return "PAR1\n" + json.dumps({"created_by": "parquet-mr version 1.13.1 (build db4183109d5b734ec5930d870cdae161e408ddba)", "compression": compression,
                                  "schema": schema, "rows": rows}, ensure_ascii=False) + "\nPAR1"


def _parquet_load(sess, path, prog="parquet-tools"):
    p = sess.path(path)
    vfs = sess.vfs
    files = []
    if vfs.isdir(p):
        files = [f for f in vfs.walk(p) if f.endswith(".parquet") and vfs.isfile(f)]
        if not files:
            raise Fail(f"{prog}: error: no parquet files found in {path}")
    elif vfs.isfile(p):
        files = [p]
    else:
        raise Fail(f"{prog}: error: [Errno 2] No such file or directory: '{path}'")
    schema, rows, meta = None, [], None
    for f in files:
        txt = vfs.read(f)
        if not txt.startswith("PAR1"):
            raise Fail(f"{prog}: error: {f} is not a Parquet file. Expected magic number at tail, but found {txt[-4:].encode()!r}")
        d = json.loads(txt.split("\n", 1)[1].rsplit("\nPAR1", 1)[0])
        schema = schema or d["schema"]
        rows += d["rows"]
        meta = d
    return {"schema": schema, "rows": rows, "meta": meta, "files": files}


def _spark_type(t):
    return {"int32": "integer", "int64": "long", "double": "double", "string": "string", "boolean": "boolean", "date": "date", "timestamp": "timestamp"}.get(t, t)


def _infer(values):
    def is_int(v):
        return re.fullmatch(r"-?\d+", v or "") is not None

    def is_num(v):
        return re.fullmatch(r"-?\d+(\.\d+)?", v or "") is not None
    vals = [v for v in values if v not in ("", None)]
    if vals and all(is_int(v) for v in vals):
        return "int32"
    if vals and all(is_num(v) for v in vals):
        return "double"
    if vals and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) for v in vals):
        return "date"
    return "string"


def _csv_load(sess, path, header=True, infer=False):
    p = sess.path(path)
    if not sess.vfs.isfile(p):
        raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [PATH_NOT_FOUND] Path does not exist: file:{p}.")
    lines = [l for l in sess.vfs.read(p).splitlines() if l.strip()]
    cells = [l.split(",") for l in lines]
    if header:
        names, data = cells[0], cells[1:]
    else:
        names, data = [f"_c{i}" for i in range(len(cells[0]))], cells
    types = [(_infer([r[i] if i < len(r) else "" for r in data]) if infer else "string") for i in range(len(names))]
    conv = {"int32": int, "double": float}
    rows = [[conv[types[i]](r[i]) if types[i] in conv and i < len(r) and r[i] != "" else (r[i] if i < len(r) else None) for i in range(len(names))] for r in data]
    return {"schema": [[n, t] for n, t in zip(names, types)], "rows": rows}


def spark_show(ds, n=20, truncate=True):
    names = [c_[0] for c_ in ds["schema"]]
    rows = [["null" if v is None else _fmt(v) for v in r] for r in ds["rows"][:n]]
    if truncate:
        rows = [[v if len(v) <= 20 else v[:17] + "..." for v in r] for r in rows]
    widths = [max([len(h)] + [len(r[i]) for r in rows]) for i, h in enumerate(names)]
    sep = "+" + "+".join("-" * w for w in widths) + "+"
    out = [sep, "|" + "|".join(h.rjust(widths[i]) for i, h in enumerate(names)) + "|", sep]
    out += ["|" + "|".join(v.rjust(widths[i]) for i, v in enumerate(r)) + "|" for r in rows]
    out.append(sep)
    if len(ds["rows"]) > n:
        out.append(f"only showing top {n} rows")
    return join(out)


def spark_schema(ds):
    return join(["root"] + [f" |-- {n}: {_spark_type(t)} (nullable = true)" for n, t in ds["schema"]])


def _spark_groupby(ds, script):
    g = re.search(r"groupBy\(\s*[\"'](\w+)[\"']\s*\)", script)
    if not g:
        return ds
    key = g.group(1)
    names = [c_[0] for c_ in ds["schema"]]
    if key not in names:
        raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column or function parameter with name `{key}` cannot be resolved. Did you mean one of the following? [{', '.join('`' + n + '`' for n in names)}].")
    ki = names.index(key)
    aggs = re.findall(r"F\.(count|sum|avg|max|min)\(\s*[\"']([\w*]+)[\"']\s*\)(?:\.alias\(\s*[\"'](\w+)[\"']\s*\))?", script)
    if not aggs and ".count()" in script:
        aggs = [("count", "*", "count")]
    groups = {}
    for r in ds["rows"]:
        groups.setdefault(r[ki], []).append(r)
    schema = [[key, ds["schema"][ki][1]]]
    for fn, col, alias in aggs:
        schema.append([alias or f"{fn}({col})", "int64" if fn == "count" else "double"])
    rows = []
    for k_, rs in sorted(groups.items(), key=lambda x: str(x[0])):
        row = [k_]
        for fn, col, alias in aggs:
            vals = [r[names.index(col)] for r in rs] if col != "*" and col in names else [1] * len(rs)
            if col != "*" and col not in names:
                raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column or function parameter with name `{col}` cannot be resolved.")
            nums = [float(v) for v in vals if v is not None]
            row.append(len(rs) if fn == "count" else round(sum(nums), 2) if fn == "sum" else round(sum(nums) / len(nums), 2) if fn == "avg" and nums else max(nums) if fn == "max" else min(nums))
        rows.append(row)
    return {"schema": schema, "rows": rows}


def _spark_write(sess, path, ds, mode):
    p = sess.path(path)
    vfs = sess.vfs
    if vfs.exists(p):
        if mode == "overwrite":
            vfs.remove(p, recursive=True)
        elif mode == "append":
            pass
        elif mode == "ignore":
            return
        else:
            raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [PATH_ALREADY_EXISTS] Path file:{p} already exists. Set mode as \"overwrite\" to overwrite the existing path.")
    vfs.mkdir(p, parents=True, owner=sess.file_owner())
    vfs.write(f"{p}/part-00000-{_uid()}-c000.snappy.parquet", _parquet_bytes(ds["schema"], ds["rows"]), owner=sess.file_owner())
    vfs.write(f"{p}/_SUCCESS", "", owner=sess.file_owner())


def _spark_log(sess, app, master):
    ts = now().strftime("%y/%m/%d %H:%M:%S")
    lines = [f"{ts} INFO SparkContext: Running Spark version 3.5.1", f"{ts} INFO SparkContext: OS info Linux, 6.5.0-41-generic, amd64",
             f"{ts} INFO SparkContext: Java version 17.0.12", f"{ts} INFO ResourceUtils: ==============================================================",
             f"{ts} INFO SparkContext: Submitted application: {app}"]
    if master.startswith("yarn"):
        appid = f"application_1734{random.randint(100000000, 999999999)}_{random.randint(1, 9999):04d}"
        lines += [f"{ts} INFO Client: Requesting a new application from cluster with 4 NodeManagers", f"{ts} INFO Client: Submitting application {appid} to ResourceManager",
                  f"{ts} INFO YarnClientImpl: Submitted application {appid}", f"{ts} INFO Client: Application report for {appid} (state: RUNNING)"]
    elif master.startswith("k8s://"):
        lines += [f"{ts} INFO KubernetesClusterManager: master {master}", f"{ts} INFO LoggingPodStatusWatcherImpl: State changed, new state: pod name: {app}-driver namespace: spark phase: Running"]
    else:
        lines += [f"{ts} INFO Utils: Successfully started service 'sparkDriver' on port {random.randint(30000, 45000)}.", f"{ts} INFO SparkUI: Bound SparkUI to 0.0.0.0, and started at http://sre-workstation:4040",
                  f"{ts} INFO Executor: Starting executor ID driver on host sre-workstation"]
    return lines


@soft_command("spark-submit", help="Lanza aplicaciones Spark (PySpark o JAR) en local, YARN o Kubernetes", area=A_ML,
              usage="spark-submit --master local[*] ~/data/jobs/etl_orders.py | spark-submit --master yarn --deploy-mode cluster --num-executors 4 job.py | spark-submit --class org.apache.spark.examples.SparkPi spark-examples.jar 100")
def spark_submit(sess, args, stdin):
    _data_seed(sess)
    pos, o, _ = parse_flags(args, values={"master": ["--master"], "deploy-mode": ["--deploy-mode"], "class": ["--class"], "name": ["--name"], "py-files": ["--py-files"],
                                          "packages": ["--packages"], "jars": ["--jars"], "executor-memory": ["--executor-memory"], "driver-memory": ["--driver-memory"],
                                          "num-executors": ["--num-executors"], "executor-cores": ["--executor-cores"], "files": ["--files"], "properties-file": ["--properties-file"]},
                            bools={"version": ["--version"], "verbose": ["-v", "--verbose"], "supervise": ["--supervise"]}, multi={"conf": ["--conf", "-c"]},
                            allow_unknown=False, cmd="spark-submit")
    if o["version"]:
        return Result("", "Welcome to\n      ____              __\n     / __/__  ___ _____/ /__\n    _\\ \\/ _ \\/ _ `/ __/  '_/\n   /___/ .__/\\_,_/_/ /_/\\_\\   version 3.5.1\n      /_/\n\nUsing Scala version 2.12.18, OpenJDK 64-Bit Server VM, 17.0.12", 0)
    if not pos:
        raise Fail("Error: Missing application resource.\n\nUsage: spark-submit [options] <app jar | python file | R file> [app arguments]")
    app = pos[0]
    master = o["master"] or "local[*]"
    if master.startswith("yarn") and not sess.env.get("HADOOP_CONF_DIR") and not sess.env.get("YARN_CONF_DIR"):
        raise Fail("Exception in thread \"main\" org.apache.spark.SparkException: When running with master 'yarn' either HADOOP_CONF_DIR or YARN_CONF_DIR must be set in the environment.")
    for c_ in o["conf"]:
        if "=" not in c_:
            raise Fail(f"Error: Spark config without '=': {c_}")
    name = o["name"] or (o["class"].split(".")[-1] if o["class"] else posixpath.basename(app).rsplit(".", 1)[0])
    if app.endswith(".jar"):
        if o["class"] and o["class"].endswith("SparkPi"):
            n = int(pos[1]) if len(pos) > 1 and pos[1].isdigit() else 2
            log = _spark_log(sess, "Spark Pi", master) + [f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO DAGScheduler: Job 0 finished: reduce at SparkPi.scala:38, took {random.uniform(0.4, 3):.6f} s"]
            return Result(f"Pi is roughly {3.14159 + random.uniform(-0.002, 0.002):.6f}\n", "\n".join(log), 0)
        if not sess.vfs.exists(sess.path(app)):
            raise Fail(f"Exception in thread \"main\" java.nio.file.NoSuchFileException: {sess.path(app)}\nError: Failed to load class {o['class'] or '?'}.")
        return Result("", "\n".join(_spark_log(sess, name, master) + [f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO SparkContext: Successfully stopped SparkContext"]), 0)
    path = sess.path(app)
    if not sess.vfs.isfile(path):
        raise Fail(f"python3: can't open file '{path}': [Errno 2] No such file or directory\n{now().strftime('%y/%m/%d %H:%M:%S')} INFO ShutdownHookManager: Shutdown hook called", 2)
    script = sess.vfs.read(path)
    try:
        compile(script, path, "exec")
    except SyntaxError as e:
        raise Fail(f"Traceback (most recent call last):\n  File \"{path}\", line {e.lineno}\n    {(e.text or '').strip()}\n    {' ' * max(0, (e.offset or 1) - 1)}^\nSyntaxError: {e.msg}")
    log = _spark_log(sess, name, master)
    out = []
    ds = None
    flat = re.sub(r"\\\s*\n\s*", "", script)
    flat = re.sub(r"\(\s*\n\s*", "(", flat)
    for m in re.finditer(r"spark\.read((?:\.option\([^)]*\)|\.options\([^)]*\)|\.format\([^)]*\)|\.schema\([^)]*\))*)\.(csv|parquet|json|load|table)\(\s*[\"']([^\"']+)[\"']([^)]*)\)", flat):
        chain, fmt, src, extra = m.groups()
        header = bool(re.search(r"header[\"']?\s*[,=]\s*(True|[\"']true[\"'])", chain + extra, re.I))
        infer = bool(re.search(r"inferSchema[\"']?\s*[,=]\s*(True|[\"']true[\"'])", chain + extra, re.I))
        if fmt == "csv" or "csv" in chain:
            ds = _csv_load(sess, src, header, infer)
        elif fmt == "table":
            raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [TABLE_OR_VIEW_NOT_FOUND] The table or view `{src}` cannot be found. (no hay metastore Hive en local)")
        else:
            try:
                ds = _parquet_load(sess, src, "spark")
            except Fail:
                raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [PATH_NOT_FOUND] Path does not exist: file:{sess.path(src)}.")
        log.append(f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO InMemoryFileIndex: It took {random.randint(20, 90)} ms to list leaf files for 1 paths.")
    if ds is not None:
        ds = _spark_groupby(ds, flat)
    for m in re.finditer(r"\.write((?:\.mode\([^)]*\)|\.option\([^)]*\)|\.format\([^)]*\)|\.partitionBy\([^)]*\))*)\.(parquet|csv|json|save|saveAsTable)\(\s*[\"']([^\"']+)[\"']", flat):
        chain, fmt, dst = m.groups()
        mode = (re.search(r"\.mode\(\s*[\"'](\w+)[\"']", chain) or [None, "errorifexists"])[1]
        if fmt == "saveAsTable":
            log.append(f"{now().strftime('%y/%m/%d %H:%M:%S')} WARN HiveExternalCatalog: Persisting data source table `default`.`{dst}` into Hive metastore in Spark SQL specific format")
            continue
        _spark_write(sess, dst, ds or {"schema": [["value", "string"]], "rows": []}, mode)
        log.append(f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO FileFormatWriter: Write Job {_uid()} committed. Elapsed time: {random.randint(200, 1500)} ms.")
    if "Pi is roughly" in script:
        out.append(f"Pi is roughly {3.14159 + random.uniform(-0.003, 0.003):.6f}")
    for m in re.finditer(r"^\s*print\(\s*[\"']([^\"'{}%]*)[\"']\s*\)", script, re.M):
        out.append(m.group(1))
    if re.search(r"\.show\(", flat) and ds is not None:
        out.append(spark_show(ds).rstrip("\n"))
    log += [f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO DAGScheduler: Job 0 finished: {'parquet' if '.write' in flat else 'collect'} at NativeMethodAccessorImpl.java:0, took {random.uniform(0.5, 4):.6f} s",
            f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO SparkContext: Successfully stopped SparkContext", f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO ShutdownHookManager: Shutdown hook called"]
    if master.startswith("yarn") and o["deploy-mode"] == "cluster":
        log.append(f"{now().strftime('%y/%m/%d %H:%M:%S')} INFO Client: \n\t client token: N/A\n\t final status: SUCCEEDED\n\t tracking URL: http://rm-01:8088/proxy/application_1734/")
    return Result(join(out), "\n".join(log), 0)


class PySparkShell:
    def __init__(self, sess):
        self.sess = sess
        self.vars = {}
        self.views = {}

    def _ds(self, expr):
        expr = expr.strip()
        m = re.fullmatch(r"spark\.read((?:\.option\([^)]*\)|\.format\([^)]*\))*)\.(csv|parquet|json|load)\(\s*[\"']([^\"']+)[\"']([^)]*)\)", expr)
        if m:
            chain, fmt, src, extra = m.groups()
            if fmt == "csv" or "csv" in chain:
                return _csv_load(self.sess, src, bool(re.search(r"header[\"']?\s*[,=]\s*(True|[\"']true[\"'])", chain + extra, re.I)),
                                 bool(re.search(r"inferSchema[\"']?\s*[,=]\s*(True|[\"']true[\"'])", chain + extra, re.I)))
            try:
                return _parquet_load(self.sess, src, "spark")
            except Fail:
                raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [PATH_NOT_FOUND] Path does not exist: file:{self.sess.path(src)}.")
        m = re.fullmatch(r"spark\.sql\(\s*[\"'](.+)[\"']\s*\)", expr, re.S)
        if m:
            return self._sql(m.group(1))
        m = re.fullmatch(r"spark\.table\(\s*[\"'](\w+)[\"']\s*\)", expr)
        if m:
            if m.group(1) not in self.views:
                raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [TABLE_OR_VIEW_NOT_FOUND] The table or view `{m.group(1)}` cannot be found.")
            return self.views[m.group(1)]
        m = re.fullmatch(r"(\w+)((?:\.\w+\([^)]*\))*)", expr)
        if m and m.group(1) in self.vars:
            ds = self.vars[m.group(1)]
            chain = m.group(2)
            if "groupBy" in chain:
                ds = _spark_groupby(ds, chain)
            lim = re.search(r"\.limit\((\d+)\)", chain)
            if lim:
                ds = {"schema": ds["schema"], "rows": ds["rows"][:int(lim.group(1))]}
            sel = re.search(r"\.select\(([^)]*)\)", chain)
            if sel:
                cols = re.findall(r"[\"'](\w+)[\"']", sel.group(1))
                names = [c_[0] for c_ in ds["schema"]]
                for c_ in cols:
                    if c_ not in names:
                        raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [UNRESOLVED_COLUMN.WITH_SUGGESTION] A column or function parameter with name `{c_}` cannot be resolved.")
                idx = [names.index(c_) for c_ in cols]
                ds = {"schema": [ds["schema"][i] for i in idx], "rows": [[r[i] for i in idx] for r in ds["rows"]]}
            return ds
        if m:
            raise Fail(f"Traceback (most recent call last):\n  File \"<stdin>\", line 1, in <module>\nNameError: name '{m.group(1)}' is not defined")
        raise Fail(f"(simulador) expresión PySpark no soportada: {expr[:60]}")

    def _sql(self, q):
        conn = sqlite3.connect(":memory:")
        for name, ds in self.views.items():
            conn.execute(f'CREATE TABLE "{name}" ({", ".join(chr(34) + c_[0] + chr(34) for c_ in ds["schema"])})')
            conn.executemany(f'INSERT INTO "{name}" VALUES ({", ".join("?" * len(ds["schema"]))})', ds["rows"])
        try:
            cur = conn.execute(q)
        except sqlite3.Error as e:
            m = re.search(r"no such table: (\w+)", str(e))
            if m:
                raise Fail(f"pyspark.errors.exceptions.captured.AnalysisException: [TABLE_OR_VIEW_NOT_FOUND] The table or view `{m.group(1)}` cannot be found. Verify the spelling and correctness of the schema and catalog.")
            raise Fail(f"pyspark.errors.exceptions.captured.ParseException: {e}")
        rows = [list(r) for r in cur.fetchall()]
        schema = [[d[0], _infer([str(r[i]) for r in rows if r[i] is not None]) if rows else "string"] for i, d in enumerate(cur.description)]
        return {"schema": schema, "rows": rows}

    def line(self, line):
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(("from ", "import ")):
            return ""
        if s in ("spark.version", "sc.version"):
            return "'3.5.1'"
        if s in ("spark", "sc"):
            return "<pyspark.sql.session.SparkSession object at 0x7f3c2a1d5e50>" if s == "spark" else "<SparkContext master=local[*] appName=PySparkShell>"
        m = re.fullmatch(r"(\w+)\s*=\s*(.+)", s)
        if m and not s.startswith(("print(",)):
            self.vars[m.group(1)] = self._ds(m.group(2))
            return ""
        m = re.fullmatch(r"(.+)\.show\((\d*)[^)]*\)", s)
        if m:
            return spark_show(self._ds(m.group(1)), int(m.group(2) or 20))
        m = re.fullmatch(r"(.+)\.printSchema\(\)", s)
        if m:
            return spark_schema(self._ds(m.group(1)))
        m = re.fullmatch(r"(.+)\.count\(\)", s)
        if m:
            return str(len(self._ds(m.group(1))["rows"]))
        m = re.fullmatch(r"(.+)\.columns", s)
        if m:
            return repr([c_[0] for c_ in self._ds(m.group(1))["schema"]])
        m = re.fullmatch(r"(.+)\.createOrReplaceTempView\(\s*[\"'](\w+)[\"']\s*\)", s)
        if m:
            self.views[m.group(2)] = self._ds(m.group(1))
            return ""
        m = re.fullmatch(r"(.+?)\.write((?:\.mode\([^)]*\)|\.option\([^)]*\))*)\.(parquet|csv|json|save)\(\s*[\"']([^\"']+)[\"']\s*\)", s)
        if m:
            mode = (re.search(r"\.mode\(\s*[\"'](\w+)[\"']", m.group(2)) or [None, "errorifexists"])[1]
            _spark_write(self.sess, m.group(4), self._ds(m.group(1)), mode)
            return ""
        m = re.fullmatch(r"print\((.+)\)", s)
        if m:
            inner = m.group(1).strip()
            if re.fullmatch(r"[\"'].*[\"']", inner):
                return inner[1:-1]
            return self.line(inner)
        if s in ("exit()", "quit()", "spark.stop()"):
            raise EOFError
        return self._ds(s) and f"DataFrame[{', '.join(f'{n}: {_spark_type(t)}' for n, t in self._ds(s)['schema'])}]"


@soft_command("pyspark", help="Shell interactiva de PySpark (subconjunto: read, show, printSchema, groupBy, spark.sql, write)", area=A_ML,
              usage="pyspark  (o: pyspark <<EOF\\ndf = spark.read.parquet('~/data/curated/customers.parquet')\\ndf.show()\\nEOF)")
def pyspark(sess, args, stdin):
    _data_seed(sess)
    if "--version" in args:
        return spark_submit(sess, ["--version"], stdin)
    sh = PySparkShell(sess)
    banner = ("Python 3.11.9 (main, Apr  2 2024, 08:25:04) [GCC 12.2.0] on linux\nType \"help\", \"copyright\", \"credits\" or \"license\" for more information.\n"
              "Setting default log level to \"WARN\".\nWelcome to\n      ____              __\n     / __/__  ___ _____/ /__\n    _\\ \\/ _ \\/ _ `/ __/  '_/\n"
              "   /__ / .__/\\_,_/_/ /_/\\_\\   version 3.5.1\n      /_/\n\nUsing Python version 3.11.9 (main, Apr  2 2024 08:25:04)\nSpark context Web UI available at http://sre-workstation:4040\n"
              "Spark context available as 'sc' (master = local[*], app id = local-1734).\nSparkSession available as 'spark'.")
    if stdin:
        out = []
        for l in stdin.splitlines():
            try:
                r = sh.line(l)
            except EOFError:
                break
            except Fail as e:
                r = e.msg
            if r:
                out.append(r.rstrip("\n"))
        return join(out)
    if not sess.interactive:
        return banner
    print(banner)
    while True:
        try:
            l = sess.readline(">>> ")
        except EOFError:
            break
        try:
            r = sh.line(l)
        except EOFError:
            break
        except Fail as e:
            r = e.msg
        if r:
            print(r.rstrip("\n"))
    return ""


@soft_command("parquet-tools", help="Inspecciona ficheros Parquet (schema, head, cat, meta, rowcount, show)", area=A_ML,
              usage="parquet-tools schema ~/data/curated/customers.parquet | parquet-tools head -n 5 FICHERO | parquet-tools meta FICHERO | parquet-tools rowcount DIR | parquet-tools show FICHERO")
def parquet_tools(sess, args, stdin):
    _data_seed(sess)
    if not args or args[0] in ("-h", "--help"):
        return "usage: parquet-tools [-h] {show,csv,inspect,schema,head,cat,meta,rowcount,merge} ..."
    sub = args[0]
    pos, o, _ = parse_flags(args[1:], values={"n": ["-n", "--records", "--head"]}, bools={"json": ["-j", "--json"], "detail": ["-d", "--detail"]}, cmd="parquet-tools")
    if not pos:
        raise Fail(f"parquet-tools {sub}: error: the following arguments are required: file")
    pq = _parquet_load(sess, pos[0])
    schema, rows, meta = pq["schema"], pq["rows"], pq["meta"]
    phys = {"int32": "INT32", "int64": "INT64", "double": "DOUBLE", "string": "BINARY", "boolean": "BOOLEAN", "date": "INT32", "timestamp": "INT96"}
    logical = {"string": " (STRING)", "date": " (DATE)"}
    if sub == "schema":
        return join(["message spark_schema {"] + [f"  optional {phys.get(t, 'BINARY').lower()} {n}{logical.get(t, '')};" for n, t in schema] + ["}"])
    if sub in ("head", "cat"):
        n = int(o["n"] or 5) if sub == "head" else len(rows)
        if o["json"] or sub == "cat":
            return join(json.dumps(dict(zip([s[0] for s in schema], r)), ensure_ascii=False) for r in rows[:n])
        out = []
        for r in rows[:n]:
            out += [f"{k} = {v}" for k, v in zip([s[0] for s in schema], r)] + [""]
        return join(out)
    if sub == "rowcount":
        return f"Total RowCount: {len(rows)}"
    if sub == "meta":
        out = [f"file:        file:{pq['files'][0]}", f"creator:     {meta['created_by']}", "extra:       org.apache.spark.version = 3.5.1", "",
               "file schema: spark_schema", "-" * 80]
        out += [f"{n + ':':<12} OPTIONAL {phys.get(t, 'BINARY')}{logical.get(t, '').replace(' (', ' L:').replace(')', '')} R:0 D:1" for n, t in schema]
        out += ["", f"row group 1: RC:{len(rows)} TS:{len(json.dumps(rows))} OFFSET:4", "-" * 80]
        out += [f"{n + ':':<12} {phys.get(t, 'BINARY')} {meta['compression']} DO:0 FPO:4 SZ:{40 + 9 * len(rows)}/{60 + 12 * len(rows)}/1.50 VC:{len(rows)} ENC:PLAIN,RLE,BIT_PACKED" for n, t in schema]
        return join(out)
    if sub == "inspect":
        return join(["############ file meta data ############", f"created_by: {meta['created_by']}", f"num_columns: {len(schema)}", f"num_rows: {len(rows)}",
                     "num_row_groups: 1", "format_version: 1.0", f"serialized_size: {len(json.dumps(meta))}", "", "############ Columns ############"] + [n for n, _ in schema] +
                    [""] + sum(([f"############ Column({n}) ############", f"name: {n}", f"path: {n}", f"max_definition_level: 1", f"physical_type: {phys.get(t, 'BYTE_ARRAY')}",
                                 f"logical_type: {'String' if t == 'string' else 'None'}", f"compression: {meta['compression']} (space_saved: 35%)", ""] for n, t in schema), []))
    if sub in ("show", "csv"):
        names = [s[0] for s in schema]
        if sub == "csv":
            return join([",".join(names)] + [",".join(_fmt(v) for v in r) for r in rows])
        w = [max([len(n)] + [len(_fmt(r[i])) for r in rows]) for i, n in enumerate(names)]
        line = "+" + "+".join("-" * (x + 2) for x in w) + "+"
        return join([line, "| " + " | ".join(n.ljust(w[i]) for i, n in enumerate(names)) + " |", line.replace("-", "=")] +
                    ["| " + " | ".join(_fmt(v).ljust(w[i]) for i, v in enumerate(r)) + " |" for r in rows] + [line])
    raise Fail(f"parquet-tools: error: argument command: invalid choice: '{sub}' (choose from 'show', 'csv', 'inspect', 'schema', 'head', 'cat', 'meta', 'rowcount')")


# ====================================================================== MLflow
MLFLOW_REMOTE = {"http://mlflow.lab.local:5000", "http://mlflow:5000", "https://mlflow.tienda.io", "databricks", "http://localhost:5000", "http://127.0.0.1:5000"}


def _run(exp, name, params, metrics, status="FINISHED", days_ago=3):
    rid = _hexid(32)
    return {"run_id": rid, "exp": exp, "name": name, "status": status, "start": f"2026-12-{max(1, 17 - days_ago):02d} 09:{random.randint(10, 59)}:00",
            "params": params, "metrics": metrics, "tags": {"mlflow.user": "ds-team", "mlflow.source.type": "PROJECT"}, "deleted": False,
            "artifacts": ["model/MLmodel", "model/model.pkl", "model/conda.yaml", "model/requirements.txt", "confusion_matrix.png"]}


def _mlflow(sess):
    st = _st(sess)
    if "mlflow" not in st:
        r1 = _run("1", "rf-baseline", {"n_estimators": "100", "max_depth": "8"}, {"accuracy": 0.861, "f1": 0.712, "roc_auc": 0.884}, days_ago=9)
        r2 = _run("1", "rf-tuned", {"n_estimators": "300", "max_depth": "12"}, {"accuracy": 0.893, "f1": 0.771, "roc_auc": 0.921}, days_ago=5)
        r3 = _run("1", "xgb-v1", {"learning_rate": "0.05", "max_depth": "6"}, {"accuracy": 0.902, "f1": 0.789, "roc_auc": 0.934}, days_ago=2)
        r4 = _run("2", "iforest", {"contamination": "0.01"}, {"precision": 0.64, "recall": 0.81}, days_ago=4)
        r5 = _run("1", "xgb-v2-broken", {"learning_rate": "0.5"}, {}, status="FAILED", days_ago=1)
        st["mlflow"] = {
            "remote": {"experiments": {"0": {"name": "Default", "stage": "active", "artifact": "mlflow-artifacts:/0"},
                                       "1": {"name": "churn-model", "stage": "active", "artifact": "mlflow-artifacts:/1"},
                                       "2": {"name": "fraud-detection", "stage": "active", "artifact": "mlflow-artifacts:/2"}},
                       "runs": [r1, r2, r3, r4, r5], "next_exp": 3,
                       "models": {"churn-classifier": {"versions": [{"v": 1, "run": r1["run_id"], "stage": "Archived"}, {"v": 2, "run": r2["run_id"], "stage": "Production"},
                                                                    {"v": 3, "run": r3["run_id"], "stage": "Staging"}], "aliases": {"champion": 2, "challenger": 3}},
                                  "fraud-iforest": {"versions": [{"v": 1, "run": r4["run_id"], "stage": "None"}], "aliases": {}}}},
            "local": {"experiments": {"0": {"name": "Default", "stage": "active", "artifact": "file:///home/mlruns/0"}}, "runs": [], "next_exp": 1, "models": {}},
            "serving": [],
        }
        if sess.host["type"] == "workstation":
            vfs, h, u = sess.vfs, sess.home, sess.username
            _ensure_file(vfs, f"{h}/ml/churn-model/MLproject", "name: churn-model\n\npython_env: python_env.yaml\n\nentry_points:\n  main:\n    parameters:\n"
                         "      n_estimators: {type: int, default: 200}\n      max_depth: {type: int, default: 10}\n      data: {type: string, default: data/churn.csv}\n"
                         "    command: \"python train.py --n-estimators {n_estimators} --max-depth {max_depth} --data {data}\"\n", u)
            _ensure_file(vfs, f"{h}/ml/churn-model/python_env.yaml", "python: \"3.11\"\nbuild_dependencies:\n  - pip\ndependencies:\n  - mlflow==2.18.0\n  - scikit-learn==1.5.2\n  - pandas==2.2.3\n", u)
            _ensure_file(vfs, f"{h}/ml/churn-model/train.py", '''import argparse

import mlflow
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import train_test_split

p = argparse.ArgumentParser()
p.add_argument("--n-estimators", type=int, default=200)
p.add_argument("--max-depth", type=int, default=10)
p.add_argument("--data", default="data/churn.csv")
a = p.parse_args()

df = pd.read_csv(a.data)
X, y = df.drop(columns=["churn"]), df["churn"]
X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, random_state=42)

with mlflow.start_run():
    mlflow.log_params(vars(a))
    model = RandomForestClassifier(n_estimators=a.n_estimators, max_depth=a.max_depth, random_state=42).fit(X_tr, y_tr)
    pred = model.predict(X_te)
    mlflow.log_metric("accuracy", accuracy_score(y_te, pred))
    mlflow.log_metric("f1", f1_score(y_te, pred))
    mlflow.sklearn.log_model(model, "model", registered_model_name="churn-classifier")
    print("accuracy:", accuracy_score(y_te, pred))
''', u)
            _ensure_file(vfs, f"{h}/ml/churn-model/data/churn.csv", "tenure,monthly_charges,support_calls,churn\n" +
                         "\n".join(f"{(i * 7) % 72},{round(20 + (i * 3.7) % 90, 2)},{i % 6},{1 if (i % 6) > 3 else 0}" for i in range(60)) + "\n", u)
            _ensure_file(vfs, f"{h}/ml/churn-model/input.json", json.dumps({"dataframe_split": {"columns": ["tenure", "monthly_charges", "support_calls"],
                                                                                              "data": [[2, 89.5, 5], [48, 35.0, 0], [12, 70.2, 2]]}}, indent=2) + "\n", u)
        sess.save()
    return st["mlflow"]


def _mlstore(sess):
    m = _mlflow(sess)
    uri = sess.env.get("MLFLOW_TRACKING_URI", "")
    if not uri or uri.startswith("file:") or uri.startswith("./") or uri == "mlruns":
        return m["local"], "local"
    if uri.rstrip("/") not in MLFLOW_REMOTE:
        host = re.sub(r"^\w+://", "", uri).split("/")[0]
        raise Fail(f"mlflow.exceptions.MlflowException: API request to {uri.rstrip('/')}/api/2.0/mlflow/experiments/search failed with exception "
                   f"HTTPConnectionPool(host='{host.split(':')[0]}', port={host.split(':')[1] if ':' in host else 80}): Max retries exceeded (Caused by NameResolutionError: Failed to resolve '{host.split(':')[0]}')\n"
                   "(servidor de tracking del laboratorio: export MLFLOW_TRACKING_URI=http://mlflow.lab.local:5000)")
    if uri == "databricks" and not _dbx_profile(sess):
        raise Fail("mlflow.exceptions.MlflowException: Reading Databricks credential configuration failed with MLflow tracking URI 'databricks'. Please ensure that the 'databricks-sdk' PyPI library is installed, the tracking URI is set correctly, and Databricks authentication is properly configured.")
    return m["remote"], "remote"


def _resolve_model(store, uri):
    m = re.fullmatch(r"models:/([\w.-]+)(?:/(\w+)|@(\w+))", uri)
    if m:
        name = m.group(1)
        if name not in store["models"]:
            raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: Registered Model with name={name} not found")
        mod = store["models"][name]
        if m.group(3):
            v = mod["aliases"].get(m.group(3))
            if v is None:
                raise Fail(f"mlflow.exceptions.RestException: INVALID_PARAMETER_VALUE: Registered model alias {m.group(3)} not found.")
            return name, next(x for x in mod["versions"] if x["v"] == v)
        sel = m.group(2)
        if sel.isdigit():
            ver = next((x for x in mod["versions"] if x["v"] == int(sel)), None)
        else:
            ver = next((x for x in reversed(mod["versions"]) if x["stage"].lower() == sel.lower()), None) if sel.lower() != "latest" else mod["versions"][-1]
        if not ver:
            raise Fail(f"mlflow.exceptions.MlflowException: No versions of model with name '{name}' and stage '{sel}' found")
        return name, ver
    m = re.fullmatch(r"runs:/(\w+)/(\S+)", uri)
    if m:
        run = next((r for r in store["runs"] if r["run_id"] == m.group(1)), None)
        if not run:
            raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: Run '{m.group(1)}' not found")
        if run["status"] != "FINISHED":
            raise Fail(f"mlflow.exceptions.MlflowException: Failed to download artifacts from path '{m.group(2)}': run {m.group(1)} has status {run['status']} and no logged model")
        return run["name"], {"v": None, "run": run["run_id"], "stage": "-"}
    raise Fail(f"mlflow.exceptions.MlflowException: Unsupported model URI '{uri}' (usa models:/<nombre>/<versión|stage>, models:/<nombre>@<alias> o runs:/<run_id>/model)")


@soft_command("mlflow", help="MLflow: experimentos, runs, proyectos, Model Registry y serving", area=A_ML,
              usage="export MLFLOW_TRACKING_URI=http://mlflow.lab.local:5000; mlflow experiments search | mlflow runs list --experiment-id 1 | mlflow run ~/ml/churn-model -P n_estimators=300 --experiment-name churn-model | mlflow models serve -m models:/churn-classifier/Production -p 5001 | mlflow models predict -m models:/churn-classifier@champion -i input.json")
def mlflow(sess, args, stdin):
    if not args or args[0] in ("--help", "-h"):
        return "Usage: mlflow [OPTIONS] COMMAND [ARGS]...\n\nCommands:\n  artifacts    Upload, list, and download artifacts\n  experiments  Manage experiments\n  gc           Permanently delete runs\n  models       Deploy MLflow models locally\n  run          Run an MLflow project\n  runs         Manage runs\n  server       Run the MLflow tracking server\n  ui           Launch the MLflow tracking UI\n  registry     (simulador) Model Registry: list, versions, transition, alias"
    if args[0] in ("--version", "-v"):
        return "mlflow, version 2.18.0"
    grp, rest = args[0], args[1:]
    if grp in ("server", "ui"):
        pos, o, _ = parse_flags(rest, values={"backend-store-uri": ["--backend-store-uri"], "default-artifact-root": ["--default-artifact-root", "--artifacts-destination"],
                                              "host": ["--host", "-h"], "port": ["--port", "-p"], "workers": ["--workers", "-w"]},
                                bools={"serve-artifacts": ["--serve-artifacts"], "dev": ["--dev"]}, cmd="mlflow")
        host, port = o["host"] or "127.0.0.1", o["port"] or "5000"
        return Result("", join([f"[{now().strftime('%Y-%m-%d %H:%M:%S +0000')}] [{random.randint(1000, 9999)}] [INFO] Starting gunicorn 22.0.0",
                                f"[{now().strftime('%Y-%m-%d %H:%M:%S +0000')}] [{random.randint(1000, 9999)}] [INFO] Listening at: http://{host}:{port}",
                                f"[{now().strftime('%Y-%m-%d %H:%M:%S +0000')}] [{random.randint(1000, 9999)}] [INFO] Using worker: sync"] +
                               [f"[{now().strftime('%Y-%m-%d %H:%M:%S +0000')}] [{random.randint(1000, 9999)}] [INFO] Booting worker with pid: {random.randint(1000, 9999)}" for _ in range(int(o['workers'] or 4))] +
                               ([f"INFO mlflow.store.db.utils: Creating initial MLflow database tables...  ({o['backend-store-uri']})"] if o["backend-store-uri"] and o["backend-store-uri"].startswith(("postgresql", "mysql", "sqlite")) else []) +
                               ["(simulador: el servidor quedaría en primer plano; el del laboratorio ya corre en http://mlflow.lab.local:5000)"]).rstrip("\n"), 0)
    store, kind = _mlstore(sess)
    exps = store["experiments"]
    if grp == "experiments":
        sub = rest[0] if rest else ""
        pos, o, _ = parse_flags(rest[1:], values={"n": ["-n", "--experiment-name"], "x": ["-x", "--experiment-id"], "l": ["-l", "--artifact-location"],
                                                  "new": ["--new-name"], "view": ["-v", "--view"], "o": ["-o", "--filename"]}, cmd="mlflow experiments")
        if sub in ("search", "list"):
            view = (o["view"] or "active_only").lower()
            rows = [[i, e["name"], e["artifact"]] for i, e in sorted(exps.items(), key=lambda x: int(x[0]))
                    if view == "all" or (view == "active_only") == (e["stage"] == "active")]
            return table(["Experiment Id", "Name", "Artifact Location"], rows, "  ")
        if sub == "create":
            if not o["n"]:
                raise Fail("Error: Missing option '--experiment-name' / '-n'.")
            if any(e["name"] == o["n"] for e in exps.values()):
                raise Fail(f"mlflow.exceptions.RestException: RESOURCE_ALREADY_EXISTS: Experiment(name={o['n']}) already exists. Error: (raised as a result of Query-invoked autoflush)")
            eid = str(store["next_exp"])
            store["next_exp"] += 1
            exps[eid] = {"name": o["n"], "stage": "active", "artifact": o["l"] or (f"mlflow-artifacts:/{eid}" if kind == "remote" else f"file:///home/mlruns/{eid}")}
            sess.save()
            return f"Created experiment '{o['n']}' with id {eid}"
        if sub in ("delete", "restore", "rename", "csv"):
            if o["x"] not in exps:
                raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: No Experiment with id={o['x']} exists")
            e = exps[o["x"]]
            if sub == "delete":
                if o["x"] == "0":
                    raise Fail("mlflow.exceptions.MlflowException: Cannot delete the default experiment '0'. This is an internally reserved experiment.")
                e["stage"] = "deleted"
            elif sub == "restore":
                e["stage"] = "active"
            elif sub == "rename":
                e["name"] = o["new"]
            else:
                runs = [r for r in store["runs"] if r["exp"] == o["x"] and not r["deleted"]]
                pk = sorted({k_ for r in runs for k_ in r["params"]})
                mk = sorted({k_ for r in runs for k_ in r["metrics"]})
                lines = [",".join(["run_id", "experiment_id", "status", "start_time", "tags.mlflow.runName"] + [f"params.{k_}" for k_ in pk] + [f"metrics.{k_}" for k_ in mk])]
                lines += [",".join([r["run_id"], r["exp"], r["status"], r["start"], r["name"]] + [r["params"].get(k_, "") for k_ in pk] + [str(r["metrics"].get(k_, "")) for k_ in mk]) for r in runs]
                if o["o"]:
                    _vfs_write(sess, o["o"], join(lines), "mlflow")
                    return ""
                return join(lines)
            sess.save()
            return f"Experiment with ID {o['x']} has been {'deleted' if sub == 'delete' else 'restored' if sub == 'restore' else 'renamed'}."
        raise Fail("Usage: mlflow experiments [OPTIONS] COMMAND [ARGS]...\nCommands: create, csv, delete, rename, restore, search")
    if grp == "runs":
        sub = rest[0] if rest else ""
        pos, o, _ = parse_flags(rest[1:], values={"x": ["--experiment-id"], "r": ["--run-id"], "v": ["--view", "-v"]}, cmd="mlflow runs")
        if sub == "list":
            if not o["x"]:
                raise Fail("Error: Missing option '--experiment-id'.")
            if o["x"] not in exps:
                raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: No Experiment with id={o['x']} exists")
            rows = [[r["start"], r["name"], r["run_id"]] for r in sorted(store["runs"], key=lambda r: r["start"], reverse=True) if r["exp"] == o["x"] and not r["deleted"]]
            return table(["Date", "Name", "ID"], rows, "  ")
        run = next((r for r in store["runs"] if r["run_id"] == o["r"]), None)
        if not run:
            raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: Run '{o['r']}' not found")
        if sub == "describe":
            return json.dumps({"info": {"run_id": run["run_id"], "run_name": run["name"], "experiment_id": run["exp"], "status": run["status"],
                                        "start_time": run["start"], "artifact_uri": f"mlflow-artifacts:/{run['exp']}/{run['run_id']}/artifacts",
                                        "lifecycle_stage": "deleted" if run["deleted"] else "active"},
                               "data": {"metrics": run["metrics"], "params": run["params"], "tags": run["tags"]}}, indent=4)
        if sub in ("delete", "restore"):
            run["deleted"] = sub == "delete"
            sess.save()
            return f"Run with ID {run['run_id']} has been {'deleted' if sub == 'delete' else 'restored'}."
        raise Fail("Usage: mlflow runs [OPTIONS] COMMAND [ARGS]...\nCommands: delete, describe, list, restore")
    if grp == "gc":
        gone = [r for r in store["runs"] if r["deleted"]]
        store["runs"] = [r for r in store["runs"] if not r["deleted"]]
        sess.save()
        return join(f"Run with ID {r['run_id']} has been permanently deleted." for r in gone)
    if grp == "artifacts":
        pos, o, _ = parse_flags(rest[1:], values={"r": ["--run-id", "-r"], "p": ["--artifact-path", "-a"], "u": ["--artifact-uri", "-u"], "d": ["--dst-path", "-d"]}, cmd="mlflow artifacts")
        run = next((r for r in store["runs"] if r["run_id"] == o["r"]), None)
        if not run:
            raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: Run '{o['r']}' not found")
        if rest and rest[0] == "list":
            return json.dumps([{"path": a, "is_dir": False, "file_size": random.randint(200, 90000)} for a in run["artifacts"]], indent=2)
        if rest and rest[0] == "download":
            dst = o["d"] or "."
            for a in run["artifacts"]:
                _vfs_write(sess, posixpath.join(dst, a), f"(artefacto {a} del run {run['run_id']})\n", "mlflow")
            return sess.path(dst)
    if grp == "run":
        pos, o, _ = parse_flags(rest, values={"e": ["-e", "--entry-point"], "n": ["--experiment-name"], "x": ["--experiment-id"], "env": ["--env-manager"],
                                              "b": ["-b", "--backend"], "rn": ["--run-name"], "v": ["-v", "--version"]},
                                multi={"P": ["-P", "--param-list"]}, bools={"no-conda": ["--no-conda"]}, cmd="mlflow run")
        if not pos:
            raise Fail("Error: Missing argument 'URI'.")
        root = sess.path(pos[0])
        mp = posixpath.join(root, "MLproject")
        if not sess.vfs.isfile(mp):
            raise Fail(f"mlflow.exceptions.ExecutionException: Could not find subdirectory {pos[0]} of {pos[0]} (no hay fichero MLproject)")
        import yaml
        try:
            proj = yaml.safe_load(sess.vfs.read(mp)) or {}
        except yaml.YAMLError as e:
            raise Fail(f"mlflow.exceptions.ExecutionException: Invalid MLproject file: {e}")
        ep = (proj.get("entry_points") or {}).get(o["e"] or "main")
        if not ep:
            raise Fail(f"mlflow.exceptions.ExecutionException: Could not find {o['e'] or 'main'} among entry points {list((proj.get('entry_points') or {}).keys())} or interpret {o['e']} as a runnable script.")
        params = {k_: (v.get("default") if isinstance(v, dict) else v) for k_, v in (ep.get("parameters") or {}).items()}
        for kv in o["P"]:
            k_, _, v = kv.partition("=")
            if k_ not in params:
                params[k_] = v
            else:
                ptype = (ep["parameters"][k_] or {}).get("type") if isinstance(ep["parameters"][k_], dict) else None
                if ptype in ("int", "float"):
                    try:
                        float(v)
                    except ValueError:
                        raise Fail(f"mlflow.exceptions.ExecutionException: Could not run entry point main: Parameter {k_} must be of type {ptype}, got '{v}'")
                params[k_] = v
        missing = [k_ for k_, v in params.items() if v is None]
        if missing:
            raise Fail(f"mlflow.exceptions.ExecutionException: No value given for missing parameters: {', '.join(repr(m_) for m_ in missing)}")
        exp_id = o["x"] or next((i for i, e in exps.items() if e["name"] == o["n"]), None) if (o["x"] or o["n"]) else "0"
        if exp_id is None:
            raise Fail(f"mlflow.exceptions.MlflowException: Experiment with name '{o['n']}' does not exist.")
        cmd = ep.get("command", "")
        for k_, v in params.items():
            cmd = cmd.replace("{" + k_ + "}", str(v))
        script = re.search(r"python\s+(\S+\.py)", cmd)
        out = [f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.projects.utils: === Created directory /tmp/tmp{_hexid(8)} for downloading remote URIs passed to arguments of type 'path' ==="]
        run = _run(exp_id, o["rn"] or f"{random.choice(['brave', 'calm', 'eager', 'gentle'])}-{random.choice(['owl', 'fox', 'lynx', 'hare'])}-{random.randint(100, 999)}",
                   {k_: str(v) for k_, v in params.items()}, {}, status="RUNNING", days_ago=0)
        run["start"] = now().strftime("%Y-%m-%d %H:%M:%S")
        out.append(f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.projects.backend.local: === Running command '{cmd}' in run with ID '{run['run_id']}' === ")
        ok = True
        if script:
            sp = posixpath.join(root, script.group(1))
            if not sess.vfs.isfile(sp):
                out.append(f"python: can't open file '{sp}': [Errno 2] No such file or directory")
                ok = False
            else:
                try:
                    compile(sess.vfs.read(sp), sp, "exec")
                except SyntaxError as e:
                    out.append(f"  File \"{sp}\", line {e.lineno}\n    {(e.text or '').strip()}\nSyntaxError: {e.msg}")
                    ok = False
        if ok:
            try:
                ne = float(params.get("n_estimators", 200))
                md = float(params.get("max_depth", 10))
            except (TypeError, ValueError):
                ne, md = 200.0, 10.0
            acc = round(min(0.95, 0.80 + 0.02 * math.log(ne + 1) + 0.004 * min(md, 14) - 0.003 * max(0, md - 14)), 4)
            run["metrics"] = {"accuracy": acc, "f1": round(acc - 0.12, 4)}
            run["status"] = "FINISHED"
            out.append(f"accuracy: {acc}")
            if kind == "remote" and "registered_model_name" in (sess.vfs.read(posixpath.join(root, script.group(1))) if script else ""):
                mod = store["models"].setdefault("churn-classifier", {"versions": [], "aliases": {}})
                v = (mod["versions"][-1]["v"] if mod["versions"] else 0) + 1
                mod["versions"].append({"v": v, "run": run["run_id"], "stage": "None"})
                out += [f"Registered model 'churn-classifier' already exists. Creating a new version of this model..." if v > 1 else "Successfully registered model 'churn-classifier'.",
                        f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.store.model_registry.abstract_store: Waiting up to 300 seconds for model version to finish creation. Model name: churn-classifier, version {v}",
                        f"Created version '{v}' of model 'churn-classifier'."]
            out.append(f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.projects: === Run (ID '{run['run_id']}') succeeded ===")
        else:
            run["status"] = "FAILED"
            out.append(f"{now().strftime('%Y/%m/%d %H:%M:%S')} ERROR mlflow.cli: === Run (ID '{run['run_id']}') failed ===")
        store["runs"].append(run)
        sess.save()
        return Result("", "\n".join(out), 0 if ok else 1)
    if grp == "models":
        sub = rest[0] if rest else ""
        pos, o, _ = parse_flags(rest[1:], values={"m": ["-m", "--model-uri"], "p": ["-p", "--port"], "h": ["-h", "--host"], "i": ["-i", "--input-path"],
                                                  "o": ["-o", "--output-path"], "t": ["-t", "--content-type"], "n": ["-n", "--name"], "env": ["--env-manager"],
                                                  "w": ["-w", "--workers"]}, bools={"no-conda": ["--no-conda"], "enable-mlserver": ["--enable-mlserver"]}, cmd="mlflow models")
        if not o["m"]:
            raise Fail("Error: Missing option '--model-uri' / '-m'.")
        name, ver = _resolve_model(store, o["m"])
        if sub == "serve":
            port = o["p"] or "5000"
            host = o["h"] or "127.0.0.1"
            m = _mlflow(sess)
            m["serving"] = [s for s in m["serving"] if s["port"] != port] + [{"uri": o["m"], "port": port, "model": name, "version": ver["v"]}]
            sess.save()
            return Result("", join([f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.models.flavor_backend_registry: Selected backend for flavor 'python_function'",
                                    f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.pyfunc.backend: === Running command 'exec uvicorn --host {host} --port {port} --workers {o['w'] or 1} mlflow.pyfunc.scoring_server.app:app'",
                                    f"INFO:     Started server process [{random.randint(2000, 9000)}]", "INFO:     Waiting for application startup.",
                                    "INFO:     Application startup complete.", f"INFO:     Uvicorn running on http://{host}:{port} (Press CTRL+C to quit)",
                                    f"(simulador: sirviendo {name} v{ver['v'] or '-'} [{ver['stage']}] en segundo plano; prueba 'mlflow models predict -m {o['m']} -i input.json')"]).rstrip("\n"), 0)
        if sub == "predict":
            if not o["i"]:
                raise Fail("Error: Missing option '--input-path' / '-i'.")
            raw = _vfs_read(sess, o["i"], "mlflow")
            try:
                if (o["t"] or "json") == "csv":
                    n = max(0, len([l for l in raw.splitlines() if l.strip()]) - 1)
                else:
                    d = json.loads(raw)
                    if "dataframe_split" in d:
                        n = len(d["dataframe_split"]["data"])
                    elif "dataframe_records" in d:
                        n = len(d["dataframe_records"])
                    elif "inputs" in d or "instances" in d:
                        n = len(d.get("inputs") or d.get("instances"))
                    else:
                        raise Fail("mlflow.exceptions.MlflowException: Failed to parse input from JSON. Ensure that input is a valid JSON formatted string. The input must contain one of: dataframe_split, dataframe_records, inputs, instances.")
            except json.JSONDecodeError as e:
                raise Fail(f"mlflow.exceptions.MlflowException: Failed to parse input from JSON: {e}")
            preds = [1 if (i * 7 + (ver["v"] or 1)) % 3 == 0 else 0 for i in range(n)]
            res = json.dumps({"predictions": preds})
            if o["o"]:
                _vfs_write(sess, o["o"], res + "\n", "mlflow")
                return ""
            return res
        if sub == "build-docker":
            img = o["n"] or "mlflow-pyfunc-servable"
            return Result("", join([f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.models.flavor_backend_registry: Selected backend for flavor 'python_function'",
                                    f"{now().strftime('%Y/%m/%d %H:%M:%S')} INFO mlflow.models.docker_utils: Building docker image with name {img}",
                                    "#1 [internal] load build definition from Dockerfile", "#7 [4/6] RUN python -c 'from mlflow.models import container as C; C._install_pyfunc_deps(...)'",
                                    f"#9 naming to docker.io/library/{img}:latest done"]).rstrip("\n"), 0)
        raise Fail("Usage: mlflow models [OPTIONS] COMMAND [ARGS]...\nCommands: build-docker, predict, serve")
    if grp == "registry":
        sub = rest[0] if rest else "list"
        models = store["models"]
        if sub == "list":
            rows = [[n, len(m_["versions"]), ", ".join(f"v{v['v']}:{v['stage']}" for v in m_["versions"] if v["stage"] != "None") or "-",
                     ", ".join(f"@{a}=v{v}" for a, v in m_["aliases"].items()) or "-"] for n, m_ in sorted(models.items())]
            return table(["NAME", "VERSIONS", "STAGES", "ALIASES"], rows, "  ")
        name = rest[1] if len(rest) > 1 else ""
        if name not in models:
            raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: Registered Model with name={name} not found")
        mod = models[name]
        if sub == "versions":
            run_by = {r["run_id"]: r for r in store["runs"]}
            return table(["VERSION", "STAGE", "RUN_ID", "METRICS"], [[v["v"], v["stage"], v["run"], json.dumps(run_by.get(v["run"], {}).get("metrics", {}))] for v in mod["versions"]], "  ")
        if sub == "transition" and len(rest) >= 4:
            v, stage = int(rest[2]), rest[3].capitalize()
            if stage not in ("None", "Staging", "Production", "Archived"):
                raise Fail(f"mlflow.exceptions.MlflowException: Invalid Model Version stage: {rest[3]}. Value must be one of None, Staging, Production, Archived.")
            target = next((x for x in mod["versions"] if x["v"] == v), None)
            if not target:
                raise Fail(f"mlflow.exceptions.RestException: RESOURCE_DOES_NOT_EXIST: Model Version (name={name}, version={v}) not found")
            if "--archive-existing" in rest and stage in ("Staging", "Production"):
                for x in mod["versions"]:
                    if x["stage"] == stage:
                        x["stage"] = "Archived"
            target["stage"] = stage
            sess.save()
            return f"Model version {name}/{v} transitioned to stage {stage}."
        if sub == "alias" and len(rest) >= 4:
            mod["aliases"][rest[2]] = int(rest[3])
            sess.save()
            return f"Alias @{rest[2]} -> {name} v{rest[3]}"
        raise Fail("(simulador) mlflow registry list | versions NOMBRE | transition NOMBRE VERSION STAGE [--archive-existing] | alias NOMBRE ALIAS VERSION")
    raise Fail(f"Error: No such command '{grp}'.")


# ====================================================================== Databricks CLI
DBX_HOST = "https://adb-4815162342.7.azuredatabricks.net"


def _dbx_profile(sess, name=None):
    host = sess.env.get("DATABRICKS_HOST")
    tok = sess.env.get("DATABRICKS_TOKEN")
    if host and tok and not name:
        return {"host": host.rstrip("/"), "token": tok, "auth_type": "pat"}
    p = f"{_home(sess)}/.databrickscfg"
    if not sess.vfs.isfile(p):
        return None
    prof, cur = {}, None
    for line in sess.vfs.read(p).splitlines():
        m = re.fullmatch(r"\s*\[([^\]]+)\]\s*", line)
        if m:
            cur = m.group(1)
            prof[cur] = {}
        elif cur and "=" in line:
            k_, v = line.split("=", 1)
            prof[cur][k_.strip()] = v.strip()
    return prof.get(name or sess.env.get("DATABRICKS_CONFIG_PROFILE") or "DEFAULT")


def _dbx(sess):
    st = _st(sess)
    if "databricks" not in st:
        st["databricks"] = {
            "clusters": {"0412-091530-abcd123": {"name": "shared-analytics", "state": "RUNNING", "spark": "15.4.x-scala2.12", "node": "Standard_DS3_v2", "workers": 4, "autoterm": 60},
                         "0412-101011-etl0042": {"name": "etl-cluster", "state": "TERMINATED", "spark": "14.3.x-scala2.12", "node": "Standard_E8ds_v5", "workers": 2, "autoterm": 30},
                         "0501-120000-ml00777": {"name": "ml-gpu", "state": "TERMINATED", "spark": "15.4.x-gpu-ml-scala2.12", "node": "Standard_NC6s_v3", "workers": 1, "autoterm": 20}},
            "jobs": {"101": {"name": "nightly-etl-orders", "tasks": ["bronze_ingest", "silver_clean", "gold_aggregates"], "schedule": "0 0 2 * * ?", "fail": None, "bundle": None},
                     "102": {"name": "ml-churn-training", "tasks": ["features", "train", "register_model"], "schedule": None, "fail": None, "bundle": None},
                     "103": {"name": "legacy-ingest", "tasks": ["copy_raw"], "schedule": "0 30 * * * ?",
                             "fail": "AnalysisException: [TABLE_OR_VIEW_NOT_FOUND] The table or view `hive_metastore`.`raw`.`orders_legacy` cannot be found. Verify the spelling and correctness of the schema and catalog.", "bundle": None}},
            "runs": [], "next_job": 104, "next_run": 900001,
            "catalogs": {"main": {"comment": "Default catalog", "schemas": {"default": {}, "bronze": {"orders_raw": ["order_id:bigint", "payload:string", "_ingested_at:timestamp"]},
                                                                          "silver": {"orders": ["order_id:bigint", "customer_id:bigint", "total:decimal(10,2)", "status:string"]},
                                                                          "gold": {"revenue_by_day": ["day:date", "revenue:decimal(18,2)"]}}},
                         "ml": {"comment": "Feature tables y modelos", "schemas": {"features": {"customer_features": ["customer_id:bigint", "tenure:int", "monthly_charges:double"]}, "models": {}}},
                         "system": {"comment": "System catalog (read-only)", "schemas": {"billing": {"usage": ["record_id:string", "usage_quantity:decimal(38,18)"]}, "access": {"audit": ["event_time:timestamp", "action_name:string"]}}}},
            "grants": {"main.silver.orders": [{"principal": "data-analysts", "privileges": ["SELECT"]}]},
            "bundles": {},
        }
        if sess.host["type"] == "workstation":
            vfs, h, u = sess.vfs, sess.home, sess.username
            root = f"{h}/repos/dbx-etl-bundle"
            _ensure_file(vfs, f"{root}/databricks.yml", f"""bundle:
  name: dbx_etl

include:
  - resources/*.yml

variables:
  catalog:
    description: Catálogo de Unity Catalog destino
    default: main

targets:
  dev:
    mode: development
    default: true
    workspace:
      host: {DBX_HOST}
  prod:
    mode: production
    workspace:
      host: {DBX_HOST}
      root_path: /Workspace/Shared/.bundle/${{bundle.name}}/${{bundle.target}}
    run_as:
      service_principal_name: 7f1d2c3b-aaaa-bbbb-cccc-0123456789ab
""", u)
            _ensure_file(vfs, f"{root}/resources/etl_job.yml", """resources:
  jobs:
    orders_etl:
      name: orders_etl
      tasks:
        - task_key: ingest
          notebook_task:
            notebook_path: ../src/ingest.py
          job_cluster_key: etl
        - task_key: transform
          depends_on:
            - task_key: ingest
          spark_python_task:
            python_file: ../src/transform.py
            parameters: ["--catalog", "${var.catalog}"]
          job_cluster_key: etl
      job_clusters:
        - job_cluster_key: etl
          new_cluster:
            spark_version: 15.4.x-scala2.12
            node_type_id: Standard_DS3_v2
            num_workers: 2
""", u)
            _ensure_file(vfs, f"{root}/src/ingest.py", "# Databricks notebook source\ndf = spark.read.json('/Volumes/main/bronze/landing/orders/')\ndf.write.mode('append').saveAsTable('main.bronze.orders_raw')\n", u)
            _ensure_file(vfs, f"{root}/src/transform.py", "import argparse\nfrom pyspark.sql import SparkSession\n\np = argparse.ArgumentParser(); p.add_argument('--catalog'); a = p.parse_args()\n"
                         "spark = SparkSession.builder.getOrCreate()\nspark.table(f'{a.catalog}.bronze.orders_raw').dropDuplicates(['order_id']).write.mode('overwrite').saveAsTable(f'{a.catalog}.silver.orders')\n", u)
            _ensure_file(vfs, f"{root}/README.md", "# dbx-etl-bundle\n\nDatabricks Asset Bundle de ejemplo.\n\n    databricks bundle validate\n    databricks bundle deploy -t dev\n    databricks bundle run -t dev orders_etl\n", u)
        sess.save()
    return st["databricks"]


def _dbx_auth(sess, o):
    prof = _dbx_profile(sess, o.get("profile"))
    if not prof or not prof.get("host"):
        raise Fail("Error: default auth: cannot configure default credentials, please check https://docs.databricks.com/en/dev-tools/auth.html#databricks-client-unified-authentication to configure credentials for your preferred authentication method.\n"
                   f"(pista: databricks configure --host {DBX_HOST}  (token dapi...) o databricks auth login --host {DBX_HOST})")
    if prof["host"].rstrip("/") != DBX_HOST:
        raise Fail(f"Error: Get \"{prof['host'].rstrip('/')}/api/2.0/preview/scim/v2/Me\": dial tcp: lookup {re.sub(r'^https?://', '', prof['host']).split('/')[0]}: no such host")
    if prof.get("auth_type") != "databricks-cli" and not (prof.get("token") or "").startswith("dapi"):
        raise Fail("Error: Invalid access token. Config: host=" + prof["host"] + ", token=***. Env: DATABRICKS_TOKEN")
    return prof


def _dbx_out(o, data, rows=None, headers=None):
    if (o.get("output") or "text").lower() == "json" or rows is None:
        return json.dumps(data, indent=2)
    return table(headers, rows, "  ")


def _bundle_root(sess):
    p = sess.cwd
    while True:
        for n in ("databricks.yml", "databricks.yaml", "bundle.yml"):
            if sess.vfs.isfile(posixpath.join(p, n)):
                return p, posixpath.join(p, n)
        if p in ("/", ""):
            return None, None
        p = posixpath.dirname(p)


def _bundle_load(sess, target):
    import yaml
    root, f = _bundle_root(sess)
    if not root:
        raise Fail("Error: unable to locate bundle root: databricks.yml not found\n(pista: cd ~/repos/dbx-etl-bundle)")
    try:
        cfg = yaml.safe_load(sess.vfs.read(f)) or {}
    except yaml.YAMLError as e:
        raise Fail(f"Error: failed to load {f}: {str(e).splitlines()[0]}")
    name = (cfg.get("bundle") or {}).get("name")
    if not name:
        raise Fail(f"Error: bundle.name is required\n  in {f}:1:1")
    jobs = dict(((cfg.get("resources") or {}).get("jobs") or {}))
    for pat in cfg.get("include") or []:
        for inc in sess.vfs.glob(posixpath.join(root, pat), root):
            full = inc if inc.startswith("/") else posixpath.join(root, inc)
            try:
                d = yaml.safe_load(sess.vfs.read(full)) or {}
            except yaml.YAMLError as e:
                raise Fail(f"Error: failed to load {full}: {str(e).splitlines()[0]}")
            jobs.update(((d.get("resources") or {}).get("jobs") or {}))
            for jk, jv in ((d.get("resources") or {}).get("jobs") or {}).items():
                for t in (jv or {}).get("tasks") or []:
                    src = (t.get("notebook_task") or {}).get("notebook_path") or (t.get("spark_python_task") or {}).get("python_file")
                    if src:
                        sp = posixpath.normpath(posixpath.join(posixpath.dirname(full), src))
                        if not sess.vfs.exists(sp) and not sess.vfs.exists(sp + ".py"):
                            raise Fail(f"Error: notebook or file {src} not found (referenced from resources.jobs.{jk}.tasks[task_key={t.get('task_key')}])\n  in {full}")
    targets = cfg.get("targets") or {}
    if not target:
        target = next((k_ for k_, v in targets.items() if (v or {}).get("default")), None) or (next(iter(targets)) if targets else "default")
    if targets and target not in targets:
        raise Fail(f'Error: {target}: no such target. Available targets: {", ".join(targets)}')
    tcfg = targets.get(target) or {}
    host = ((tcfg.get("workspace") or {}).get("host") or (cfg.get("workspace") or {}).get("host") or "")
    return {"root": root, "name": name, "target": target, "mode": tcfg.get("mode"), "host": host, "jobs": jobs, "cfg": cfg}


def _dbx_run_job(sess, d, jid, o):
    job = d["jobs"][jid]
    rid = str(d["next_run"])
    d["next_run"] += 1
    state = "FAILED" if job.get("fail") else "SUCCESS"
    run = {"run_id": rid, "job_id": jid, "name": job["name"], "state": "TERMINATED", "result": state, "start": now_iso(),
           "tasks": [{"task_key": t, "result": ("FAILED" if job.get("fail") and i == len(job["tasks"]) - 1 else "SUCCESS")} for i, t in enumerate(job["tasks"])],
           "error": job.get("fail")}
    d["runs"].append(run)
    sess.save()
    url = f"{DBX_HOST}/?o=4815162342#job/{jid}/run/{rid}"
    if o.get("no-wait"):
        return Result(json.dumps({"run_id": int(rid), "number_in_job": int(rid)}, indent=2) + "\n", "", 0)
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    lines = [f"Run URL: {url}", "", f'{ts} "{job["name"]}" RUNNING']
    lines += [f'{ts} "{job["name"]}" TERMINATED {state}']
    if state == "FAILED":
        return Result(join(lines), f"Error: failed to reach TERMINATED or SKIPPED, got INTERNAL_ERROR: Task {run['tasks'][-1]['task_key']} failed with message: Workload failed, see run output for details. "
                                   f"This caused all downstream tasks to get skipped.\n(databricks jobs get-run-output {rid})", 1)
    return join(lines)


@soft_command("databricks", help="Databricks CLI: auth, clusters, jobs, Asset Bundles y Unity Catalog", area=A_ML,
              usage=f"databricks configure --host {DBX_HOST} | databricks clusters list | databricks jobs list | databricks jobs run-now 101 | databricks bundle validate|deploy|run -t dev orders_etl | databricks catalogs list | databricks schemas list main | databricks tables list main silver")
def databricks(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"profile": ["-p", "--profile"], "output": ["-o", "--output"], "target": ["-t", "--target"], "host": ["--host"],
                                          "json": ["--json"], "job-id": ["--job-id"], "comment": ["--comment"], "var": ["--var"], "limit": ["--limit"]},
                            bools={"version": ["-v", "--version"], "token": ["--token"], "no-wait": ["--no-wait"], "auto-approve": ["--auto-approve"],
                                   "debug": ["--debug"], "force": ["--force"], "help": ["-h", "--help"]}, cmd="databricks")
    if o["version"] or (pos and pos[0] == "version"):
        return "Databricks CLI v0.236.0"
    if not pos or o["help"]:
        return ("Databricks CLI\n\nUsage:\n  databricks [command]\n\nAvailable Commands\n  auth, configure, current-user, clusters, jobs, bundle, catalogs, schemas, tables, grants, fs, workspace\n"
                "\nFlags:\n  -o, --output type   output type: text or json\n  -p, --profile string\n  -t, --target string   bundle target to use")
    grp, rest = pos[0], pos[1:]
    if grp == "configure":
        host = o["host"]
        if not host:
            if not sess.interactive and not stdin:
                raise Fail("Error: host is required (usa --host https://adb-....azuredatabricks.net)")
            host = sess.readline("Databricks host: ") if sess.interactive else None
        lines = stdin.splitlines() if stdin else []
        tok = lines[0].strip() if lines else (sess.read_secret("Personal access token: ") if sess.interactive else "")
        if not tok:
            raise Fail("Error: token is required (echo $TOKEN | databricks configure --host URL)")
        prof = o["profile"] or "DEFAULT"
        p = f"{_home(sess)}/.databrickscfg"
        content = sess.vfs.read(p) if sess.vfs.isfile(p) else ""
        content = re.sub(rf"\[{re.escape(prof)}\]\n(?:[^\[\n].*\n?)*", "", content)
        content += f"[{prof}]\nhost  = {host.rstrip('/')}\ntoken = {tok}\n"
        sess.vfs.write(p, content.lstrip("\n"), owner=sess.file_owner(), mode="600")
        return ""
    if grp == "auth":
        sub = rest[0] if rest else ""
        if sub == "login":
            host = o["host"] or DBX_HOST
            prof = o["profile"] or "DEFAULT"
            if host.rstrip("/") != DBX_HOST:
                raise Fail(f"Error: oidc: fetch .well-known: Get \"{host}/oidc/.well-known/oauth-authorization-server\": dial tcp: lookup {re.sub(r'^https?://', '', host)}: no such host")
            p = f"{_home(sess)}/.databrickscfg"
            content = sess.vfs.read(p) if sess.vfs.isfile(p) else ""
            content = re.sub(rf"\[{re.escape(prof)}\]\n(?:[^\[\n].*\n?)*", "", content)
            content += f"[{prof}]\nhost      = {host.rstrip('/')}\nauth_type = databricks-cli\n"
            sess.vfs.write(p, content.lstrip("\n"), owner=sess.file_owner(), mode="600")
            return f"(simulador: se abriría el navegador para el flujo OAuth U2M)\nProfile {prof} was successfully saved"
        if sub == "profiles":
            p = f"{_home(sess)}/.databrickscfg"
            names = re.findall(r"^\[([^\]]+)\]", sess.vfs.read(p), re.M) if sess.vfs.isfile(p) else []
            return table(["Name", "Host", "Valid"], [[n, (_dbx_profile(sess, n) or {}).get("host", ""), "YES" if (_dbx_profile(sess, n) or {}).get("host", "").rstrip("/") == DBX_HOST else "NO"] for n in names], "  ")
        if sub in ("describe", "env"):
            prof = _dbx_auth(sess, o)
            return f"Host: {prof['host']}\nUser: {sess.username}@tienda.io\nAuthenticated with: {prof.get('auth_type', 'pat')}\n-----\nCurrent configuration:\n  ✓ host: {prof['host']} (from ~/.databrickscfg config file)\n  ✓ profile: {o['profile'] or 'default'}"
        if sub == "token":
            _dbx_auth(sess, o)
            return json.dumps({"access_token": "eyJraWQiOi...", "token_type": "Bearer", "expiry": now_iso()}, indent=2)
        raise Fail("Usage: databricks auth [describe|env|login|profiles|token]")
    _dbx_auth(sess, o)
    d = _dbx(sess)
    if grp == "current-user":
        return json.dumps({"active": True, "displayName": sess.username, "userName": f"{sess.username}@tienda.io", "groups": [{"display": "admins"}, {"display": "data-engineers"}]}, indent=2)
    if grp == "clusters":
        sub = rest[0] if rest else ""
        cl = d["clusters"]
        if sub == "list":
            return _dbx_out(o, [{"cluster_id": k_, "cluster_name": v["name"], "state": v["state"], "spark_version": v["spark"]} for k_, v in cl.items()],
                            [[k_, v["name"], v["state"]] for k_, v in cl.items()], ["ID", "Name", "State"])
        if sub == "spark-versions":
            return json.dumps({"versions": [{"key": "15.4.x-scala2.12", "name": "15.4 LTS (includes Apache Spark 3.5.0, Scala 2.12)"},
                                            {"key": "14.3.x-scala2.12", "name": "14.3 LTS (includes Apache Spark 3.5.0, Scala 2.12)"},
                                            {"key": "15.4.x-gpu-ml-scala2.12", "name": "15.4 LTS ML (GPU)"}]}, indent=2)
        if sub == "create":
            if not o["json"]:
                raise Fail("Error: please provide command input in JSON format by specifying the --json flag")
            raw = _vfs_read(sess, o["json"][1:], "databricks") if o["json"].startswith("@") else o["json"]
            try:
                spec = json.loads(raw)
            except json.JSONDecodeError as e:
                raise Fail(f"Error: error decoding JSON at (inline):1:{e.colno}: {e.msg}")
            for req in ("spark_version",):
                if req not in spec:
                    raise Fail(f"Error: Missing required field: {req}")
            cid = f"{now().strftime('%m%d-%H%M%S')}-{_hexid(8)}"
            cl[cid] = {"name": spec.get("cluster_name", cid), "state": "RUNNING", "spark": spec["spark_version"], "node": spec.get("node_type_id", "Standard_DS3_v2"),
                       "workers": spec.get("num_workers", 0), "autoterm": spec.get("autotermination_minutes", 120)}
            sess.save()
            return json.dumps({"cluster_id": cid}, indent=2) if o["no-wait"] else json.dumps({"cluster_id": cid, "cluster_name": cl[cid]["name"], "state": "RUNNING"}, indent=2)
        cid = rest[1] if len(rest) > 1 else ""
        if cid not in cl:
            raise Fail(f"Error: Cluster {cid} does not exist")
        c_ = cl[cid]
        if sub == "get":
            return json.dumps({"cluster_id": cid, "cluster_name": c_["name"], "state": c_["state"], "spark_version": c_["spark"], "node_type_id": c_["node"],
                               "num_workers": c_["workers"], "autotermination_minutes": c_["autoterm"], "data_security_mode": "USER_ISOLATION",
                               "state_message": "" if c_["state"] == "RUNNING" else "Inactive cluster terminated (inactive for %d minutes)." % c_["autoterm"]}, indent=2)
        if sub == "start":
            if c_["state"] == "RUNNING":
                raise Fail(f"Error: Cluster {cid} is in unexpected state Running.")
            c_["state"] = "RUNNING"
            sess.save()
            return "" if o["no-wait"] else json.dumps({"cluster_id": cid, "state": "RUNNING"}, indent=2)
        if sub in ("delete", "terminate"):
            c_["state"] = "TERMINATED"
            sess.save()
            return ""
        if sub == "restart":
            if c_["state"] != "RUNNING":
                raise Fail(f"Error: Cluster {cid} is in unexpected state Terminated.")
            return ""
        if sub == "permanent-delete":
            del cl[cid]
            sess.save()
            return ""
        raise Fail("Usage: databricks clusters [create|delete|get|list|permanent-delete|restart|spark-versions|start]")
    if grp == "jobs":
        sub = rest[0] if rest else ""
        jobs = d["jobs"]
        if sub == "list":
            return _dbx_out(o, [{"job_id": int(k_), "settings": {"name": v["name"]}} for k_, v in jobs.items()], [[k_, v["name"]] for k_, v in jobs.items()], ["ID", "Name"])
        if sub == "list-runs":
            runs = [r for r in d["runs"] if not o["job-id"] or r["job_id"] == o["job-id"]]
            return _dbx_out(o, runs, [[r["job_id"], r["run_id"], r["name"], r["state"], r["result"], r["start"]] for r in runs], ["Job ID", "Run ID", "Name", "Life Cycle State", "Result State", "Start Time"])
        if sub == "create":
            if not o["json"]:
                raise Fail("Error: please provide command input in JSON format by specifying the --json flag")
            raw = _vfs_read(sess, o["json"][1:], "databricks") if o["json"].startswith("@") else o["json"]
            try:
                spec = json.loads(raw)
            except json.JSONDecodeError as e:
                raise Fail(f"Error: error decoding JSON: {e.msg}")
            jid = str(d["next_job"])
            d["next_job"] += 1
            jobs[jid] = {"name": spec.get("name", f"Untitled {jid}"), "tasks": [t.get("task_key", "task") for t in spec.get("tasks", [])] or ["task"], "schedule": None, "fail": None, "bundle": None}
            sess.save()
            return json.dumps({"job_id": int(jid)}, indent=2)
        if sub in ("get-run", "get-run-output", "cancel-run"):
            rid = rest[1] if len(rest) > 1 else ""
            run = next((r for r in d["runs"] if r["run_id"] == rid), None)
            if not run:
                raise Fail(f"Error: Run {rid} does not exist.")
            if sub == "cancel-run":
                return ""
            if sub == "get-run":
                return json.dumps({"run_id": int(rid), "job_id": int(run["job_id"]), "run_name": run["name"], "state": {"life_cycle_state": run["state"], "result_state": run["result"]},
                                   "tasks": [{"task_key": t["task_key"], "state": {"result_state": t["result"]}} for t in run["tasks"]]}, indent=2)
            return json.dumps({"metadata": {"run_id": int(rid), "state": {"result_state": run["result"]}},
                               **({"error": run["error"], "error_trace": "Traceback (most recent call last):\n  File \"/Workspace/legacy/copy_raw.py\", line 12, in <module>\n    spark.table(\"raw.orders_legacy\")\n" + run["error"]} if run["error"] else {"notebook_output": {"result": "OK"}})}, indent=2)
        jid = rest[1] if len(rest) > 1 else (o["job-id"] or "")
        if jid not in jobs:
            raise Fail(f"Error: Job {jid} does not exist.")
        if sub == "get":
            j = jobs[jid]
            return json.dumps({"job_id": int(jid), "settings": {"name": j["name"], "tasks": [{"task_key": t} for t in j["tasks"]],
                                                                **({"schedule": {"quartz_cron_expression": j["schedule"], "timezone_id": "UTC"}} if j["schedule"] else {})}}, indent=2)
        if sub == "run-now":
            return _dbx_run_job(sess, d, jid, o)
        if sub == "delete":
            del jobs[jid]
            sess.save()
            return ""
        raise Fail("Usage: databricks jobs [create|delete|get|get-run|get-run-output|list|list-runs|run-now|cancel-run]")
    if grp == "bundle":
        sub = rest[0] if rest else ""
        if sub == "init":
            tpl = rest[1] if len(rest) > 1 else "default-python"
            name = "my_project"
            root = posixpath.join(sess.cwd, name)
            if sess.vfs.exists(root):
                raise Fail(f"Error: failed to initialize: {root} already exists")
            _vfs_write(sess, f"{root}/databricks.yml", f"bundle:\n  name: {name}\n\ninclude:\n  - resources/*.yml\n\ntargets:\n  dev:\n    mode: development\n    default: true\n    workspace:\n      host: {DBX_HOST}\n", "databricks")
            _vfs_write(sess, f"{root}/resources/{name}.job.yml", f"resources:\n  jobs:\n    {name}_job:\n      name: {name}_job\n      tasks:\n        - task_key: main_task\n          spark_python_task:\n            python_file: ../src/main.py\n", "databricks")
            _vfs_write(sess, f"{root}/src/main.py", "print('hello from bundle')\n", "databricks")
            return f"Welcome to the {tpl} template for Databricks Asset Bundles!\nWorkspace to use (auto-detected, edit in '{name}/databricks.yml'): {DBX_HOST}\n\n✨ Your new project has been created in the '{name}' directory!"
        b = _bundle_load(sess, o["target"])
        user = f"{sess.username}@tienda.io"
        prefix = f"[dev {sess.username}] " if b["mode"] == "development" else ""
        wpath = f"/Workspace/Users/{user}/.bundle/{b['name']}/{b['target']}" if b["mode"] != "production" else f"/Workspace/Shared/.bundle/{b['name']}/{b['target']}"
        key = f"{b['name']}:{b['target']}"
        if sub == "validate":
            if o["output"] == "json":
                return json.dumps({"bundle": {"name": b["name"], "target": b["target"]}, "resources": {"jobs": {k_: {"name": prefix + (v or {}).get("name", k_)} for k_, v in b["jobs"].items()}}}, indent=2)
            warn = "" if b["host"] else "Warning: no workspace host configured for target, using profile host\n\n"
            return f"{warn}Name: {b['name']}\nTarget: {b['target']}\nWorkspace:\n  Host: {b['host'] or DBX_HOST}\n  User: {user}\n  Path: {wpath}\n\nValidation OK!"
        if sub == "deploy":
            if b["mode"] == "production" and sess.role != "sre":
                raise Fail("Error: cannot deploy to a production target with a personal identity (run_as service principal required)")
            deployed = d["bundles"].setdefault(key, {})
            for k_, v in b["jobs"].items():
                if k_ in deployed and deployed[k_] in d["jobs"]:
                    continue
                jid = str(d["next_job"])
                d["next_job"] += 1
                d["jobs"][jid] = {"name": prefix + (v or {}).get("name", k_), "tasks": [t.get("task_key", "task") for t in (v or {}).get("tasks") or []] or ["task"],
                                  "schedule": None, "fail": None, "bundle": key}
                deployed[k_] = jid
            sess.save()
            return Result("", f"Uploading bundle files to {wpath}/files...\nDeploying resources...\nUpdating deployment state...\nDeployment complete!", 0)
        if sub == "summary":
            deployed = d["bundles"].get(key, {})
            lines = [f"Name: {b['name']}", f"Target: {b['target']}", "Workspace:", f"  Host: {DBX_HOST}", f"  User: {user}", f"  Path: {wpath}", "Resources:", "  Jobs:"]
            for k_ in b["jobs"]:
                jid = deployed.get(k_)
                lines += [f"    {k_}:", f"      Name: {d['jobs'][jid]['name'] if jid in d['jobs'] else prefix + k_}", f"      URL:  {DBX_HOST + '/jobs/' + jid if jid in d['jobs'] else '(not deployed)'}"]
            return join(lines)
        if sub == "run":
            rk = rest[1] if len(rest) > 1 else (next(iter(b["jobs"])) if len(b["jobs"]) == 1 else None)
            if not rk:
                raise Fail("Error: expected a KEY of the resource to run")
            if rk not in b["jobs"]:
                raise Fail(f"Error: resource with key \"{rk}\" not found")
            jid = d["bundles"].get(key, {}).get(rk)
            if not jid or jid not in d["jobs"]:
                raise Fail(f"Error: job {rk} is not deployed yet. Run 'databricks bundle deploy -t {b['target']}' first")
            return _dbx_run_job(sess, d, jid, o)
        if sub == "destroy":
            if not o["auto-approve"] and not sess.interactive:
                raise Fail("Error: please specify --auto-approve since selected logging format is json or the terminal is not interactive")
            deployed = d["bundles"].pop(key, {})
            for jid in deployed.values():
                d["jobs"].pop(jid, None)
            sess.save()
            return Result("", "The following resources will be deleted:\n" + "\n".join(f"  delete job {k_}" for k_ in deployed) + f"\n\nAll files and directories at the following location will be deleted: {wpath}\n\nDestroy complete!", 0)
        raise Fail("Usage: databricks bundle [deploy|destroy|init|run|summary|validate]")
    if grp in ("catalogs", "schemas", "tables", "grants"):
        cats = d["catalogs"]
        sub = rest[0] if rest else ""
        if grp == "catalogs":
            if sub == "list":
                return _dbx_out(o, [{"name": n, "comment": c_["comment"]} for n, c_ in cats.items()],
                                [[n, "SYSTEM_CATALOG" if n == "system" else "MANAGED_CATALOG", c_["comment"]] for n, c_ in cats.items()], ["Name", "Type", "Comment"])
            name = rest[1] if len(rest) > 1 else ""
            if sub == "create":
                if name in cats:
                    raise Fail(f"Error: Catalog '{name}' already exists")
                cats[name] = {"comment": o["comment"] or "", "schemas": {"default": {}, "information_schema": {}}}
                sess.save()
                return json.dumps({"name": name, "owner": f"{sess.username}@tienda.io", "catalog_type": "MANAGED_CATALOG", "comment": o["comment"] or ""}, indent=2)
            if name not in cats:
                raise Fail(f"Error: Catalog '{name}' does not exist.")
            if sub == "get":
                return json.dumps({"name": name, "comment": cats[name]["comment"], "catalog_type": "MANAGED_CATALOG", "isolation_mode": "OPEN"}, indent=2)
            if sub == "delete":
                if name == "system":
                    raise Fail("Error: Cannot delete system catalog")
                if any(t for s in cats[name]["schemas"].values() for t in s) and not o["force"]:
                    raise Fail(f"Error: Catalog '{name}' is not empty. The catalog has 1 or more schemas with tables (use --force)")
                del cats[name]
                sess.save()
                return ""
        if grp == "schemas":
            if sub == "list":
                cat = rest[1] if len(rest) > 1 else ""
                if cat not in cats:
                    raise Fail(f"Error: Catalog '{cat}' does not exist.")
                return _dbx_out(o, [{"full_name": f"{cat}.{s}"} for s in cats[cat]["schemas"]], [[f"{cat}.{s}", s] for s in sorted(cats[cat]["schemas"])], ["Full Name", "Name"])
            if sub == "create":
                if len(rest) < 3:
                    raise Fail("Error: accepts 2 arg(s), received " + str(len(rest) - 1) + " (databricks schemas create NAME CATALOG_NAME)")
                name, cat = rest[1], rest[2]
                if cat not in cats:
                    raise Fail(f"Error: Catalog '{cat}' does not exist.")
                if name in cats[cat]["schemas"]:
                    raise Fail(f"Error: Schema '{cat}.{name}' already exists")
                cats[cat]["schemas"][name] = {}
                sess.save()
                return json.dumps({"full_name": f"{cat}.{name}", "catalog_name": cat, "name": name, "owner": f"{sess.username}@tienda.io"}, indent=2)
            if sub in ("get", "delete"):
                full = rest[1] if len(rest) > 1 else ""
                cat, _, sch = full.partition(".")
                if cat not in cats or sch not in cats[cat]["schemas"]:
                    raise Fail(f"Error: Schema '{full}' does not exist.")
                if sub == "delete":
                    if cats[cat]["schemas"][sch] and not o["force"]:
                        raise Fail(f"Error: Cannot delete schema '{full}': it contains tables")
                    del cats[cat]["schemas"][sch]
                    sess.save()
                    return ""
                return json.dumps({"full_name": full, "catalog_name": cat, "name": sch, "tables": len(cats[cat]["schemas"][sch])}, indent=2)
        if grp == "tables":
            if sub == "list":
                if len(rest) < 3:
                    raise Fail("Error: accepts 2 arg(s) (databricks tables list CATALOG_NAME SCHEMA_NAME)")
                cat, sch = rest[1], rest[2]
                if cat not in cats or sch not in cats[cat]["schemas"]:
                    raise Fail(f"Error: Schema '{cat}.{sch}' does not exist.")
                tabs = cats[cat]["schemas"][sch]
                return _dbx_out(o, [{"full_name": f"{cat}.{sch}.{t}", "table_type": "MANAGED", "data_source_format": "DELTA"} for t in tabs],
                                [[f"{cat}.{sch}.{t}", "MANAGED"] for t in sorted(tabs)], ["Full Name", "Table Type"])
            full = rest[1] if len(rest) > 1 else ""
            parts = full.split(".")
            if len(parts) != 3 or parts[0] not in cats or parts[1] not in cats[parts[0]]["schemas"] or parts[2] not in cats[parts[0]]["schemas"][parts[1]]:
                raise Fail(f"Error: Table '{full}' does not exist.")
            cols = cats[parts[0]]["schemas"][parts[1]][parts[2]]
            if sub == "get":
                return json.dumps({"full_name": full, "table_type": "MANAGED", "data_source_format": "DELTA", "storage_location": f"abfss://uc@tiendadatalake.dfs.core.windows.net/{_uid()}",
                                   "columns": [{"name": c_.split(":")[0], "type_name": c_.split(":")[1].split("(")[0].upper(), "type_text": c_.split(":")[1], "position": i}
                                               for i, c_ in enumerate(cols)], "owner": "data-engineers"}, indent=2)
            if sub == "delete":
                del cats[parts[0]]["schemas"][parts[1]][parts[2]]
                sess.save()
                return ""
        if grp == "grants":
            kind = rest[1] if len(rest) > 1 else ""
            full = rest[2] if len(rest) > 2 else ""
            if kind.lower() not in ("catalog", "schema", "table", "volume", "function"):
                raise Fail("Error: accepts 2 arg(s): SECURABLE_TYPE FULL_NAME (p.ej. databricks grants get table main.silver.orders)")
            g = d["grants"].setdefault(full, [])
            if sub == "get":
                return json.dumps({"privilege_assignments": [{"principal": x["principal"], "privileges": x["privileges"]} for x in g]}, indent=2)
            if sub == "update":
                if not o["json"]:
                    raise Fail("Error: please provide command input in JSON format by specifying the --json flag")
                try:
                    spec = json.loads(o["json"])
                except json.JSONDecodeError as e:
                    raise Fail(f"Error: error decoding JSON: {e.msg}")
                for ch in spec.get("changes", []):
                    ent = next((x for x in g if x["principal"] == ch["principal"]), None)
                    if not ent:
                        ent = {"principal": ch["principal"], "privileges": []}
                        g.append(ent)
                    ent["privileges"] = sorted(set(ent["privileges"]) | set(ch.get("add", [])) - set(ch.get("remove", [])))
                d["grants"][full] = [x for x in g if x["privileges"]]
                sess.save()
                return json.dumps({"privilege_assignments": d["grants"][full]}, indent=2)
        raise Fail(f"Usage: databricks {grp} [list|get|create|delete]")
    if grp == "fs":
        sub = rest[0] if rest else ""
        if sub == "ls":
            path = rest[1] if len(rest) > 1 else "dbfs:/"
            listing = {"dbfs:/": ["FileStore", "Volumes", "databricks-datasets", "tmp"], "dbfs:/Volumes": ["main"], "dbfs:/Volumes/main/bronze/landing/orders": ["2026-12-15.json", "2026-12-16.json", "2026-12-17.json"]}
            if path.rstrip("/") + ("/" if path.rstrip("/") == "dbfs:" else "") not in listing and path.rstrip("/") not in listing:
                raise Fail(f"Error: no such directory: {path}")
            return join(listing.get(path.rstrip("/"), listing.get("dbfs:/")))
        raise Fail("Usage: databricks fs [cat|cp|ls|mkdir|rm]")
    if grp == "workspace":
        if rest and rest[0] == "list":
            path = rest[1] if len(rest) > 1 else "/"
            return table(["ID", "Type", "Language", "Path"], [[1001, "DIRECTORY", "", "/Users"], [1002, "DIRECTORY", "", "/Shared"], [1003, "DIRECTORY", "", "/Repos"]] if path == "/" else
                         [[2001 + i, "NOTEBOOK", "PYTHON", f"{path.rstrip('/')}/{n}"] for i, n in enumerate(["exploration", "etl_debug"])], "  ")
        raise Fail("Usage: databricks workspace [list|export|import|mkdirs|delete]")
    raise Fail(f'Error: unknown command "{grp}" for "databricks"')


# ====================================================================== Keycloak (kcadm.sh)
KC_SERVERS = {"http://keycloak:8080", "http://keycloak.lab.local:8080", "https://sso.tienda.io", "http://10.20.0.40:8080"}
KC_ADMIN = ("admin", "Adm1n#KC")


def _kc(sess):
    st = _st(sess)
    if "keycloak" not in st:
        def client(cid, public=False, redirect=None, svc=False):
            return {"id": _uid(), "clientId": cid, "enabled": True, "publicClient": public, "protocol": "openid-connect",
                    "redirectUris": redirect or [], "serviceAccountsEnabled": svc, "secret": None if public else _hexid(32)}

        def user(name, email, roles=(), enabled=True):
            return {"id": _uid(), "username": name, "email": email, "enabled": enabled, "emailVerified": True, "createdTimestamp": 1733000000000,
                    "password": "Changeme1!", "temporary": False, "roles": list(roles)}
        st["keycloak"] = {"realms": {
            "master": {"id": "master", "realm": "master", "enabled": True, "sslRequired": "external", "accessTokenLifespan": 60,
                       "clients": [client("admin-cli", True), client("security-admin-console", True, ["/admin/master/console/*"])],
                       "users": [user("admin", "admin@tienda.io", ["admin"])], "roles": ["admin", "create-realm", "offline_access", "uma_authorization"], "groups": []},
            "tienda": {"id": _uid(), "realm": "tienda", "enabled": True, "sslRequired": "external", "accessTokenLifespan": 300, "registrationAllowed": False,
                       "clients": [client("tienda-web", True, ["https://tienda.io/*"]), client("orders-api", False, [], True), client("grafana", False, ["https://grafana.tienda.io/login/generic_oauth"])],
                       "users": [user("ana", "ana@tienda.io", ["admin", "user"]), user("luis", "luis@tienda.io", ["user"]), user("ex-employee", "old@tienda.io", ["user"], False)],
                       "roles": ["admin", "user", "offline_access", "uma_authorization"], "groups": [{"id": _uid(), "name": "sre"}, {"id": _uid(), "name": "developers"}]}}}
        sess.save()
    return st["keycloak"]


def _kc_cfg_path(sess):
    return f"{_home(sess)}/.keycloak/kcadm.config"


def _kc_set(args):
    out = {}
    for s in args:
        k_, _, v = s.partition("=")
        try:
            val = json.loads(v)
        except (json.JSONDecodeError, ValueError):
            val = v
        out[k_] = val
    return out


def _kc_public(obj, kind):
    hidden = {"password", "temporary", "roles", "secret", "clients", "users", "groups"}
    return {k_: v for k_, v in obj.items() if k_ not in hidden}


def _kc_render(data, o):
    fields = [f.strip() for f in (o.get("fields") or "").split(",") if f.strip()]

    def pick(x):
        return {f: x.get(f) for f in fields if f in x} if fields else x
    data = [pick(x) for x in data] if isinstance(data, list) else pick(data)
    if (o.get("format") or "").lower() == "csv":
        rows = data if isinstance(data, list) else [data]
        q = "" if o.get("noquotes") else '"'
        return join(",".join(f"{q}{'' if v is None else str(v).lower() if isinstance(v, bool) else v}{q}" for v in r.values()) for r in rows)
    return json.dumps(data, indent=2, ensure_ascii=False)


@soft_command("kcadm.sh", "kcadm", help="CLI de administración de Keycloak (realms, clients, users, roles)", area=A_DATA,
              usage="kcadm.sh config credentials --server http://keycloak:8080 --realm master --user admin --password 'Adm1n#KC' | kcadm.sh get realms --fields realm,enabled | kcadm.sh create clients -r tienda -s clientId=reports -s enabled=true | kcadm.sh get users -r tienda -q username=ana | kcadm.sh set-password -r tienda --username luis --new-password 'S3cret!' --temporary")
def kcadm(sess, args, stdin):
    if not args:
        raise Fail("Keycloak - Open Source Identity and Access Management\n\nUsage: kcadm.sh COMMAND [ARGUMENTS]\n\nCommands: config, create, get, update, delete, get-roles, add-roles, remove-roles, set-password")
    cmd, rest = args[0], args[1:]
    pos, o, _ = parse_flags(rest, values={"r": ["-r", "--target-realm"], "server": ["--server"], "realm": ["--realm"], "user": ["--user"], "password": ["--password"],
                                          "fields": ["--fields"], "format": ["--format"], "username": ["--username"], "new-password": ["--new-password"],
                                          "uusername": ["--uusername"], "uid": ["--uid"], "rolename": ["--rolename"], "client": ["--client", "--cclientid"],
                                          "f": ["-f", "--file"], "offset": ["--offset"], "limit": ["--limit"], "config": ["--config"]},
                            bools={"i": ["-i", "--id"], "noquotes": ["--noquotes"], "temporary": ["--temporary"], "F": ["-F"], "x": ["-x"]},
                            multi={"s": ["-s", "--set"], "q": ["-q", "--query"], "rolename_m": ["--rolenames"]}, cmd="kcadm.sh")
    kc = _kc(sess)
    cfgp = _kc_cfg_path(sess)
    if cmd == "config":
        if not pos or pos[0] != "credentials":
            raise Fail("Usage: kcadm.sh config credentials --server SERVER_URL --realm REALM --user USER [--password PASSWORD]")
        server = (o["server"] or "").rstrip("/")
        if not server:
            raise Fail("Required option not specified: --server")
        if server not in KC_SERVERS:
            host = re.sub(r"^\w+://", "", server)
            raise Fail(f"Logging into {server} as user {o['user']} of realm {o['realm'] or 'master'}\nFailed to send request - Connect to {host} failed: Name or service not known\n"
                       "(Keycloak del laboratorio: http://keycloak:8080)")
        pw = o["password"]
        if pw is None:
            pw = sess.read_secret(f"Logging into {server} as user {o['user']} of realm {o['realm'] or 'master'}\nEnter password: ")
        out = f"Logging into {server} as user {o['user']} of realm {o['realm'] or 'master'}"
        if (o["user"], pw) != KC_ADMIN or (o["realm"] or "master") != "master":
            raise Fail(out + "\nInvalid user credentials [invalid_grant]")
        sess.vfs.write(cfgp, json.dumps({"serverUrl": server, "realm": "master", "user": o["user"], "expiresAt": now_iso()}, indent=2) + "\n",
                       owner=sess.file_owner(), mode="600", make_parents=True)
        return out
    if not sess.vfs.isfile(cfgp):
        raise Fail("No server specified. Use --server, or 'kcadm.sh config credentials'.")
    server = json.loads(sess.vfs.read(cfgp))["serverUrl"]
    realms = kc["realms"]

    def need_realm():
        r = o["r"] or "master"
        if r not in realms:
            raise Fail(f"Resource not found for url: {server}/admin/realms/{r}")
        return realms[r]

    def find(coll, key, val):
        return next((x for x in coll if x.get(key) == val), None)

    def query(items):
        for q in o["q"]:
            k_, _, v = q.partition("=")
            items = [x for x in items if str(x.get(k_, "")).lower().find(v.lower()) >= 0] if k_ != "exact" else items
        return items
    target = pos[0] if pos else ""
    parts = target.split("/")
    sets = _kc_set(o["s"])
    if o["f"]:
        raw = stdin if o["f"] == "-" else _vfs_read(sess, o["f"], "kcadm.sh")
        try:
            sets.update(json.loads(raw))
        except json.JSONDecodeError as e:
            raise Fail(f"Failed to parse JSON: {e.msg}")
    if cmd == "get":
        if parts[0] == "serverinfo":
            return json.dumps({"systemInfo": {"version": "25.0.6", "serverTime": now().strftime("%a %b %d %H:%M:%S UTC %Y"), "javaVersion": "21.0.4"}}, indent=2)
        if parts[0] == "realms":
            if len(parts) == 1:
                return _kc_render([_kc_public(r, "realm") for r in realms.values()], o)
            if parts[1] not in realms:
                raise Fail(f"Resource not found for url: {server}/admin/realms/{parts[1]}")
            return _kc_render(_kc_public(realms[parts[1]], "realm"), o)
        realm = need_realm()
        coll = {"clients": "clients", "users": "users", "groups": "groups"}.get(parts[0])
        if parts[0] == "roles":
            return _kc_render([{"id": _hexid(8) + "-role", "name": r, "composite": r == "admin", "clientRole": False, "containerId": realm["id"]} for r in realm["roles"]], o)
        if not coll:
            raise Fail(f"Resource not found for url: {server}/admin/realms/{o['r'] or 'master'}/{target}")
        items = realm[coll]
        if len(parts) == 1:
            return _kc_render(query([_kc_public(x, coll) for x in items]), o)
        x = find(items, "id", parts[1])
        if not x:
            raise Fail(f"Resource not found for url: {server}/admin/realms/{o['r'] or 'master'}/{target}")
        if len(parts) > 2 and parts[2] == "client-secret":
            if x.get("publicClient"):
                raise Fail("Public client doesn't have a secret")
            return json.dumps({"type": "secret", "value": x["secret"]}, indent=2)
        if len(parts) > 2 and parts[2] == "role-mappings":
            return json.dumps({"realmMappings": [{"name": r} for r in x.get("roles", [])]}, indent=2)
        return _kc_render(_kc_public(x, coll), o)
    if cmd == "create":
        if parts[0] == "realms":
            name = sets.get("realm")
            if not name:
                raise Fail("[realm] is required")
            if name in realms:
                raise Fail(f"Conflict detected. See logs for details")
            realms[name] = {"id": sets.get("id", _uid()), "realm": name, "enabled": bool(sets.get("enabled", False)), "sslRequired": "external", "accessTokenLifespan": 300,
                            "clients": [], "users": [], "roles": ["offline_access", "uma_authorization", f"default-roles-{name}"], "groups": [],
                            **{k_: v for k_, v in sets.items() if k_ not in ("realm", "id", "enabled")}}
            sess.save()
            return realms[name]["id"] if o["i"] else Result("", f"Created new realm with id '{name}'", 0)
        realm = need_realm()
        if parts[0] == "clients":
            cid = sets.get("clientId")
            if not cid:
                raise Fail("[clientId] is required")
            if find(realm["clients"], "clientId", cid):
                raise Fail(f"Client {cid} already exists")
            c_ = {"id": _uid(), "clientId": cid, "enabled": bool(sets.get("enabled", True)), "publicClient": bool(sets.get("publicClient", False)),
                  "protocol": sets.get("protocol", "openid-connect"), "redirectUris": sets.get("redirectUris", []), "serviceAccountsEnabled": bool(sets.get("serviceAccountsEnabled", False))}
            c_.update({k_: v for k_, v in sets.items() if k_ not in c_})
            c_["secret"] = None if c_["publicClient"] else _hexid(32)
            realm["clients"].append(c_)
            sess.save()
            return c_["id"] if o["i"] else Result("", f"Created new client with id '{c_['id']}'", 0)
        if parts[0] == "users":
            un = sets.get("username")
            if not un:
                raise Fail("[username] is required")
            if find(realm["users"], "username", un.lower()):
                raise Fail("User exists with same username")
            u = {"id": _uid(), "username": un.lower(), "email": sets.get("email"), "enabled": bool(sets.get("enabled", False)), "emailVerified": bool(sets.get("emailVerified", False)),
                 "createdTimestamp": int(now().timestamp() * 1000), "password": None, "temporary": False, "roles": [f"default-roles-{o['r'] or 'master'}"]}
            u.update({k_: v for k_, v in sets.items() if k_ not in u})
            realm["users"].append(u)
            sess.save()
            return u["id"] if o["i"] else Result("", f"Created new user with id '{u['id']}'", 0)
        if parts[0] == "roles":
            n = sets.get("name")
            if not n:
                raise Fail("[name] is required")
            if n in realm["roles"]:
                raise Fail(f"Role with name {n} already exists")
            realm["roles"].append(n)
            sess.save()
            return Result("", f"Created new role with id '{n}'", 0)
        if parts[0] == "groups":
            n = sets.get("name")
            if find(realm["groups"], "name", n):
                raise Fail(f"Top level group named '{n}' already exists.")
            g = {"id": _uid(), "name": n}
            realm["groups"].append(g)
            sess.save()
            return Result("", f"Created new group with id '{g['id']}'", 0)
        raise Fail(f"Resource not found for url: {server}/admin/realms/{o['r'] or 'master'}/{target}")
    if cmd in ("update", "delete"):
        if parts[0] == "realms":
            name = parts[1] if len(parts) > 1 else ""
            if name not in realms:
                raise Fail(f"Resource not found for url: {server}/admin/realms/{name}")
            if cmd == "delete":
                if name == "master":
                    raise Fail("[master realm can't be removed]")
                del realms[name]
            else:
                realms[name].update({k_: v for k_, v in sets.items() if k_ not in ("clients", "users")})
            sess.save()
            return ""
        realm = need_realm()
        coll = {"clients": "clients", "users": "users", "groups": "groups"}.get(parts[0])
        if parts[0] == "roles" and cmd == "delete":
            if len(parts) < 2 or parts[1] not in realm["roles"]:
                raise Fail(f"Could not find role")
            realm["roles"].remove(parts[1])
            sess.save()
            return ""
        if not coll or len(parts) < 2:
            raise Fail(f"Resource not found for url: {server}/admin/realms/{o['r'] or 'master'}/{target}")
        x = find(realm[coll], "id", parts[1])
        if not x:
            raise Fail(f"Resource not found for url: {server}/admin/realms/{o['r'] or 'master'}/{target}")
        if cmd == "delete":
            realm[coll].remove(x)
        else:
            x.update(sets)
        sess.save()
        return ""
    if cmd == "set-password":
        realm = need_realm()
        un = o["username"] or ""
        u = find(realm["users"], "username", un.lower()) or (find(realm["users"], "id", o["uid"]) if o["uid"] else None)
        if not u:
            raise Fail(f"User not found for username: {un}")
        pw = o["new-password"] or sess.read_secret("Enter password: ")
        if len(pw or "") < 8:
            raise Fail("invalidPasswordMinLengthMessage (la política del realm exige al menos 8 caracteres)")
        u["password"], u["temporary"] = pw, bool(o["temporary"])
        sess.save()
        return ""
    if cmd in ("add-roles", "remove-roles", "get-roles"):
        realm = need_realm()
        un = o["uusername"] or ""
        u = find(realm["users"], "username", un.lower()) or (find(realm["users"], "id", o["uid"]) if o["uid"] else None)
        if not u:
            raise Fail(f"User not found for username: {un}")
        if cmd == "get-roles":
            return json.dumps([{"name": r, "composite": False, "clientRole": False} for r in u.get("roles", [])], indent=2)
        names = ([o["rolename"]] if o["rolename"] else []) + [r for rs in o["rolename_m"] for r in rs.split(",")]
        for r in names:
            if r not in realm["roles"]:
                raise Fail(f"Role not found for name: {r}")
            if cmd == "add-roles" and r not in u["roles"]:
                u["roles"].append(r)
            if cmd == "remove-roles" and r in u["roles"]:
                u["roles"].remove(r)
        sess.save()
        return ""
    raise Fail(f"Unknown command: {cmd}")
