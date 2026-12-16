"""mongosh/mongo, mongodump, mongorestore, mongoexport, mongoimport."""
import json
import random
import re
import urllib.parse

from . import command
from ._ds import locate, repl
from ..util import Fail, Result, parse_flags, now_iso, sha
from .linux import join

A = "Bases de datos"


def _srv(sess, cluster):
    m = sess.store.get("mongodb.server", "mongodb", "data", cluster)
    if not m:
        raise Fail("MongoServerSelectionError: connect ECONNREFUSED")
    return m


def js_to_json(s):
    """Convierte un literal JS sencillo ({a: 1, 'b': "x", $gt: 5}) a JSON."""
    s = s.strip()
    if not s:
        return None
    out, i, n = [], 0, len(s)
    while i < n:
        ch = s[i]
        if ch in "'\"":
            j = i + 1
            buf = []
            while j < n and s[j] != ch:
                if s[j] == "\\" and j + 1 < n:
                    buf.append(s[j:j + 2])
                    j += 2
                    continue
                buf.append(s[j])
                j += 1
            out.append(json.dumps("".join(buf)))
            i = j + 1
            continue
        m = re.match(r"([A-Za-z_$][\w$.]*)\s*:", s[i:])
        if m and (not out or out[-1].rstrip()[-1:] in "{,"):
            out.append(json.dumps(m.group(1)) + ":")
            i += m.end()
            continue
        m = re.match(r"ObjectId\(\s*['\"](\w+)['\"]\s*\)", s[i:])
        if m:
            out.append(json.dumps(m.group(1)))
            i += m.end()
            continue
        m = re.match(r"new Date\(\s*\)|ISODate\(\s*['\"]?([^'\")]*)['\"]?\s*\)|new Date\(\s*['\"]([^'\"]*)['\"]\s*\)", s[i:])
        if m:
            out.append(json.dumps(m.group(1) or m.group(2) or now_iso()))
            i += m.end()
            continue
        out.append(ch)
        i += 1
    txt = "".join(out)
    txt = re.sub(r",\s*([}\]])", r"\1", txt)
    try:
        return json.loads(txt)
    except ValueError as e:
        raise Fail(f"SyntaxError: Unexpected token ({s[:40]}) [{e}]")


def matches(doc, q):
    for k, cond in (q or {}).items():
        if k == "$or":
            if not any(matches(doc, x) for x in cond):
                return False
            continue
        if k == "$and":
            if not all(matches(doc, x) for x in cond):
                return False
            continue
        v = doc
        for part in k.split("."):
            if isinstance(v, list):
                v = [x.get(part) for x in v if isinstance(x, dict)]
                v = v[0] if v else None
            else:
                v = v.get(part) if isinstance(v, dict) else None
        if isinstance(cond, dict) and any(c_.startswith("$") for c_ in cond):
            for op, arg in cond.items():
                ok = {"$gt": lambda: v is not None and v > arg, "$gte": lambda: v is not None and v >= arg, "$lt": lambda: v is not None and v < arg,
                      "$lte": lambda: v is not None and v <= arg, "$ne": lambda: v != arg, "$in": lambda: v in arg, "$nin": lambda: v not in arg,
                      "$exists": lambda: (v is not None) == bool(arg), "$regex": lambda: v is not None and re.search(arg, str(v)) is not None,
                      "$eq": lambda: v == arg}.get(op)
                if ok is None:
                    raise Fail(f"MongoServerError: unknown operator: {op}")
                if not ok():
                    return False
        elif v != cond and not (isinstance(v, list) and cond in v):
            return False
    return True


def fmt_doc(d, indent=2):
    txt = json.dumps(d, indent=indent, ensure_ascii=False)
    txt = re.sub(r'"_id": "([0-9a-f]{24})"', r"_id: ObjectId('\1')", txt)
    txt = re.sub(r'^(\s*)"([A-Za-z_]\w*)":', r"\1\2:", txt, flags=re.M)
    return txt.replace('"', "'")


def split_args(s):
    """Separa argumentos de nivel superior por comas."""
    out, depth, buf, q = [], 0, [], None
    for ch in s:
        if q:
            buf.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    if "".join(buf).strip():
        out.append("".join(buf))
    return out


class Shell:
    def __init__(self, sess, cluster, user, db):
        self.sess, self.cluster, self.user, self.db = sess, cluster, user, db or "test"

    def srv(self):
        return _srv(self.sess, self.cluster)

    def save(self, m):
        self.sess.store.put("mongodb.server", "mongodb", m, "data", self.cluster)

    def ev(self, code):
        out = []
        for stmt in [s for s in re.split(r";\s*(?=(?:[^'\"]*['\"][^'\"]*['\"])*[^'\"]*$)|\n", code) if s.strip()]:
            r = self.one(stmt.strip())
            if r is not None:
                out.append(r)
        return join(out)

    def one(self, s):
        sib = re.match(r"""db\.getSiblingDB\(\s*['"]([\w-]+)['"]\s*\)\.(.*)$""", s, re.S)
        if sib:
            prev = self.db
            self.db = sib.group(1)
            try:
                return self.one("db." + sib.group(2))
            finally:
                self.db = prev
        m = self.srv()
        if s in ("show dbs", "show databases"):
            sizes = {d: sum(len(json.dumps(c_)) for c_ in colls.values()) for d, colls in m["dbs"].items()}
            return join([f"admin    {40:>6.2f} KiB", f"config   {108:>6.2f} KiB", f"local    {420:>6.2f} KiB"] + [f"{d:<8} {sz / 1024:>6.2f} KiB" for d, sz in sorted(sizes.items())])
        if s in ("show collections", "show tables", "db.getCollectionNames()"):
            return join(sorted(m["dbs"].get(self.db, {}))) if s.startswith("show") else json.dumps(sorted(m["dbs"].get(self.db, {})))
        mm = re.fullmatch(r"use\s+(\w+)", s)
        if mm:
            self.db = mm.group(1)
            return f"switched to db {self.db}"
        if s in ("db", "db.getName()"):
            return self.db
        if s in ("show users", "db.getUsers()"):
            return fmt_doc({"users": [{"_id": f"{u['db']}.{n}", "user": n, "db": u["db"], "roles": [{"role": r, "db": "admin"} for r in u["roles"]]}
                                      for n, u in m["users"].items() if u["db"] == self.db]})
        if s in ("rs.status()",):
            return fmt_doc({"set": m["rs"]["set"], "myState": 1, "members": m["rs"]["members"], "ok": 1})
        if s in ("rs.conf()",):
            return fmt_doc({"_id": m["rs"]["set"], "members": [{"_id": x["_id"], "host": x["name"]} for x in m["rs"]["members"]]})
        if s in ("db.version()",):
            return m["version"]
        if s in ("db.stats()",):
            colls = m["dbs"].get(self.db, {})
            return fmt_doc({"db": self.db, "collections": len(colls), "objects": sum(len(c_) for c_ in colls.values()),
                            "dataSize": sum(len(json.dumps(c_)) for c_ in colls.values()), "indexes": sum(len(m["indexes"].get(f"{self.db}.{c_}", [])) for c_ in colls), "ok": 1})
        if s.startswith("db.serverStatus()"):
            ss = {"host": "mongodb-0", "version": m["version"], "uptime": random.randint(80000, 900000),
                  "connections": {"current": random.randint(10, 40), "available": 838820, "totalCreated": 5321},
                  "opcounters": {"insert": 120331, "query": 993112, "update": 22113, "delete": 1203}, "mem": {"resident": 612, "virtual": 2310}}
            mm = re.fullmatch(r"db\.serverStatus\(\)\.(\w+)", s)
            return fmt_doc(ss[mm.group(1)]) if mm and mm.group(1) in ss else fmt_doc(ss)
        if s.startswith("db.currentOp("):
            return fmt_doc({"inprog": [{"opid": 4411, "op": "query", "ns": "orders.orders", "secs_running": 0, "command": {"find": "orders"}}], "ok": 1})
        if s.startswith("db.adminCommand(") or s.startswith("db.runCommand("):
            arg = js_to_json(s[s.index("(") + 1:s.rindex(")")]) or {}
            if "ping" in arg:
                return "{ ok: 1 }"
            if "listDatabases" in arg:
                return fmt_doc({"databases": [{"name": d} for d in m["dbs"]], "ok": 1})
            if "serverStatus" in arg:
                return self.one("db.serverStatus()")
            return "{ ok: 1 }"
        if s.startswith("db.createUser("):
            self.need_root()
            arg = js_to_json(s[s.index("(") + 1:s.rindex(")")])
            if not arg or "user" not in arg or "pwd" not in arg:
                raise Fail("MongoServerError: BSON field 'createUser.pwd' is missing but a required field")
            if arg["user"] in m["users"]:
                raise Fail(f"MongoServerError: User \"{arg['user']}@{self.db}\" already exists")
            m["users"][arg["user"]] = {"password": arg["pwd"], "db": self.db, "roles": [r if isinstance(r, str) else r.get("role") for r in arg.get("roles", [])]}
            self.save(m)
            return "{ ok: 1 }"
        if s.startswith("db.dropDatabase("):
            self.need_root()
            if self.db in m["dbs"]:
                del m["dbs"][self.db]
                self.save(m)
                self.sess.store.audit(self.cluster, "mongo.dropDatabase", self.db)
            return f"{{ ok: 1, dropped: '{self.db}' }}"
        mm = re.fullmatch(r"db\.(?:getCollection\(['\"]([\w.]+)['\"]\)|(\w+))\.(\w+)\((.*?)\)((?:\.\w+\(.*?\))*)", s, re.S)
        if not mm:
            if s in ("help", "help()"):
                return "show dbs | use <db> | show collections | db.<coll>.find({...}).limit(n) | db.<coll>.countDocuments({}) | insertOne | updateOne | deleteOne | createIndex | getIndexes | db.stats() | rs.status() | exit"
            raise Fail(f"ReferenceError: {s.split('(')[0].split('.')[0]} is not defined" if not s.startswith("db.") else f"TypeError: {s} is not a function")
        coll_name = mm.group(1) or mm.group(2)
        op, argstr, chain = mm.group(3), mm.group(4), mm.group(5)
        args = [js_to_json(a) for a in split_args(argstr)]
        db = m["dbs"].setdefault(self.db, {})
        coll = db.get(coll_name)
        write_ops = ("insertOne", "insertMany", "updateOne", "updateMany", "deleteOne", "deleteMany", "drop", "createIndex", "dropIndex", "replaceOne")
        if op in write_ops and self.user != "root":
            raise Fail(f"MongoServerError: not authorized on {self.db} to execute command {{ {op.lower()}: \"{coll_name}\" }}")
        if op in ("find", "findOne", "countDocuments", "count", "aggregate", "getIndexes", "distinct", "estimatedDocumentCount", "stats") and coll is None:
            if op in ("countDocuments", "count", "estimatedDocumentCount"):
                return "0"
            if op == "find":
                return ""
            if op == "findOne":
                return "null"
            return "[]"
        if op in ("find", "findOne"):
            docs = [d for d in coll if matches(d, args[0] if args else {})]
            proj = args[1] if len(args) > 1 else None
            for c_ in re.findall(r"\.(\w+)\((.*?)\)", chain or ""):
                if c_[0] == "sort":
                    spec = js_to_json(c_[1]) or {}
                    for k, d_ in reversed(list(spec.items())):
                        docs.sort(key=lambda x: (x.get(k) is None, x.get(k)), reverse=d_ < 0)
                elif c_[0] == "limit":
                    docs = docs[:int(c_[1])]
                elif c_[0] == "skip":
                    docs = docs[int(c_[1]):]
                elif c_[0] == "count":
                    return str(len(docs))
                elif c_[0] == "explain":
                    idx = [i["name"] for i in m["indexes"].get(f"{self.db}.{coll_name}", []) if args and args[0] and list(i["key"])[0] in args[0]]
                    return fmt_doc({"queryPlanner": {"winningPlan": {"stage": "FETCH", "inputStage": {"stage": "IXSCAN", "indexName": idx[0]}} if idx else {"stage": "COLLSCAN"}},
                                    "executionStats": {"nReturned": len(docs), "totalDocsExamined": len(coll) if not idx else len(docs)}})
            if proj:
                keep = {k for k, v in proj.items() if v}
                docs = [{k: v for k, v in d.items() if (k in keep or (k == "_id" and proj.get("_id", 1)))} for d in docs]
            if op == "findOne":
                return fmt_doc(docs[0]) if docs else "null"
            if not chain or "limit" not in chain:
                more = len(docs) > 20
                docs = docs[:20]
            else:
                more = False
            return fmt_doc(docs) + ("\nType \"it\" for more" if more else "")
        if op in ("countDocuments", "count"):
            return str(sum(1 for d in coll if matches(d, args[0] if args else {})))
        if op == "estimatedDocumentCount":
            return str(len(coll))
        if op == "distinct":
            return fmt_doc(sorted({str(d.get(args[0])) for d in coll if args and args[0] in d}))
        if op == "aggregate":
            pipe = args[0] if args else []
            docs = list(coll)
            for stage in pipe:
                (st, spec), = stage.items()
                if st == "$match":
                    docs = [d for d in docs if matches(d, spec)]
                elif st == "$group":
                    key = spec["_id"]
                    groups = {}
                    for d in docs:
                        k = d.get(key[1:]) if isinstance(key, str) and key.startswith("$") else key
                        g = groups.setdefault(json.dumps(k), {"_id": k})
                        for f, acc in spec.items():
                            if f == "_id":
                                continue
                            (aop, aval), = acc.items()
                            val = d.get(aval[1:], 0) if isinstance(aval, str) and aval.startswith("$") else aval
                            if aop == "$sum":
                                g[f] = round(g.get(f, 0) + (val or 0), 2)
                            elif aop == "$avg":
                                g.setdefault("_n_" + f, 0)
                                g["_n_" + f] += 1
                                g["_s_" + f] = g.get("_s_" + f, 0) + (val or 0)
                                g[f] = round(g["_s_" + f] / g["_n_" + f], 2)
                            elif aop == "$max":
                                g[f] = max(g.get(f, val), val)
                            elif aop == "$min":
                                g[f] = min(g.get(f, val), val)
                    docs = [{k: v for k, v in g.items() if not k.startswith("_n_") and not k.startswith("_s_")} for g in groups.values()]
                elif st == "$sort":
                    for k, d_ in reversed(list(spec.items())):
                        docs.sort(key=lambda x: (x.get(k) is None, x.get(k)), reverse=d_ < 0)
                elif st == "$limit":
                    docs = docs[:spec]
                elif st == "$count":
                    docs = [{spec: len(docs)}]
                elif st == "$project":
                    docs = [{k: v for k, v in d.items() if spec.get(k) or (k == "_id" and spec.get("_id", 1))} for d in docs]
                else:
                    raise Fail(f"MongoServerError: Unrecognized pipeline stage name: '{st}'")
            return fmt_doc(docs)
        if op == "getIndexes":
            return fmt_doc(m["indexes"].get(f"{self.db}.{coll_name}", []))
        if op == "stats":
            return fmt_doc({"ns": f"{self.db}.{coll_name}", "count": len(coll), "size": len(json.dumps(coll)), "nindexes": len(m["indexes"].get(f"{self.db}.{coll_name}", []))})
        if coll is None:
            coll = db.setdefault(coll_name, [])
        if op in ("insertOne", "insertMany"):
            docs = args[0] if op == "insertMany" else [args[0]]
            if not isinstance(docs, list) or not all(isinstance(d, dict) for d in docs):
                raise Fail("MongoInvalidArgumentError: Document must be a valid JavaScript object")
            ids = []
            for d in docs:
                d.setdefault("_id", sha(json.dumps(d) + now_iso() + str(random.random()), 24))
                for ix in m["indexes"].get(f"{self.db}.{coll_name}", []):
                    if ix.get("unique"):
                        k = list(ix["key"])[0]
                        if any(x.get(k) == d.get(k) for x in coll):
                            raise Fail(f"MongoServerError: E11000 duplicate key error collection: {self.db}.{coll_name} index: {ix['name']} dup key: {{ {k}: {json.dumps(d.get(k))} }}")
                coll.append(d)
                ids.append(d["_id"])
            m["indexes"].setdefault(f"{self.db}.{coll_name}", [{"v": 2, "key": {"_id": 1}, "name": "_id_"}])
            self.save(m)
            return f"{{\n  acknowledged: true,\n  insertedId{'s' if op == 'insertMany' else ''}: " + (f"ObjectId('{ids[0]}')" if op == "insertOne" else str([f"ObjectId('{i}')" for i in ids])) + "\n}"
        if op in ("updateOne", "updateMany", "replaceOne"):
            if len(args) < 2:
                raise Fail("MongoshInvalidInputError: [COMMON-10001] Missing required argument at position 1 (update)")
            q, upd = args[0], args[1]
            if op != "replaceOne" and not any(k.startswith("$") for k in upd):
                raise Fail("MongoInvalidArgumentError: Update document requires atomic operators")
            n = 0
            for d in coll:
                if matches(d, q):
                    if op == "replaceOne":
                        _id = d["_id"]
                        d.clear()
                        d.update(upd)
                        d["_id"] = _id
                    else:
                        for k, v in upd.get("$set", {}).items():
                            d[k] = v
                        for k in upd.get("$unset", {}):
                            d.pop(k, None)
                        for k, v in upd.get("$inc", {}).items():
                            d[k] = d.get(k, 0) + v
                    n += 1
                    if op != "updateMany":
                        break
            self.save(m)
            return f"{{\n  acknowledged: true,\n  insertedId: null,\n  matchedCount: {n},\n  modifiedCount: {n},\n  upsertedCount: 0\n}}"
        if op in ("deleteOne", "deleteMany"):
            q = args[0] if args else None
            if q is None:
                raise Fail("MongoshInvalidInputError: [COMMON-10001] Missing required argument at position 0 (filter)")
            if q == {} and op == "deleteMany" and self.sess.interactive:
                if self.sess.readline(f"⚠ deleteMany({{}}) borra TODA la colección {coll_name}. ¿Seguro? [y/N] ").strip().lower() != "y":
                    raise Fail("(cancelado)")
            keep, n = [], 0
            for d in coll:
                if matches(d, q) and (op == "deleteMany" or n == 0):
                    n += 1
                else:
                    keep.append(d)
            db[coll_name] = keep
            self.save(m)
            return f"{{ acknowledged: true, deletedCount: {n} }}"
        if op == "createIndex":
            spec = args[0]
            opts = args[1] if len(args) > 1 else {}
            name = opts.get("name") or "_".join(f"{k}_{v}" for k, v in spec.items())
            ixs = m["indexes"].setdefault(f"{self.db}.{coll_name}", [{"v": 2, "key": {"_id": 1}, "name": "_id_"}])
            if any(i["name"] == name for i in ixs):
                return f"'{name}'"
            if opts.get("unique"):
                k = list(spec)[0]
                vals = [d.get(k) for d in coll]
                if len(vals) != len(set(map(json.dumps, vals))):
                    raise Fail(f"MongoServerError: Index build failed: E11000 duplicate key error collection: {self.db}.{coll_name}")
            ixs.append({"v": 2, "key": spec, "name": name, **({"unique": True} if opts.get("unique") else {})})
            self.save(m)
            return f"'{name}'"
        if op == "dropIndex":
            ixs = m["indexes"].get(f"{self.db}.{coll_name}", [])
            name = args[0] if isinstance(args[0], str) else "_".join(f"{k}_{v}" for k, v in args[0].items())
            if name == "_id_":
                raise Fail("MongoServerError: cannot drop _id index")
            if not any(i["name"] == name for i in ixs):
                raise Fail(f"MongoServerError: index not found with name [{name}]")
            m["indexes"][f"{self.db}.{coll_name}"] = [i for i in ixs if i["name"] != name]
            self.save(m)
            return "{ nIndexesWas: %d, ok: 1 }" % len(ixs)
        if op == "drop":
            db.pop(coll_name, None)
            m["indexes"].pop(f"{self.db}.{coll_name}", None)
            self.save(m)
            return "true"
        raise Fail(f"TypeError: db.{coll_name}.{op} is not a function")

    def need_root(self):
        if self.user != "root":
            raise Fail("MongoServerError: not authorized on admin to execute command")


def connect_mongo(sess, uri=None, host=None, port=None, user=None, pw=None, authdb=None, db=None):
    if uri:
        u = urllib.parse.urlparse(uri)
        if u.scheme not in ("mongodb", "mongodb+srv"):
            raise Fail(f"MongoParseError: Invalid scheme, expected connection string to start with \"mongodb://\" or \"mongodb+srv://\"")
        host, port = u.hostname, u.port or 27017
        user = user or (urllib.parse.unquote(u.username) if u.username else None)
        pw = pw or (urllib.parse.unquote(u.password) if u.password else None)
        db = db or (u.path.lstrip("/") or None)
        qs = urllib.parse.parse_qs(u.query)
        authdb = authdb or (qs.get("authSource", [None])[0])
    port = int(port or 27017)
    cluster, via = locate(sess, host, port, "mongodb", f"MongoNetworkError: connect ECONNREFUSED {host or '127.0.0.1'}:{port}")
    m = _srv(sess, cluster)
    if user:
        u = m["users"].get(user)
        adb = authdb or db or "admin"
        if not u or u["password"] != pw or u["db"] != adb:
            raise Fail(f"MongoServerError: Authentication failed." + (" (pista: --authenticationDatabase admin)" if u and u["db"] != adb else ""))
    elif via != "local":
        user = None
    else:
        user = None
    return Shell(sess, cluster, user or "anonymous", db)


@command("mongosh", "mongo", help="Shell de MongoDB", usage='mongosh "mongodb://root:PASS@127.0.0.1:27017/admin" [--eval "db.stats()"]', area=A)
def mongosh(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"host": ["--host"], "port": ["--port"], "u": ["-u", "--username"], "p": ["-p", "--password"], "eval": ["--eval"],
                                          "authenticationDatabase": ["--authenticationDatabase"], "f": ["-f", "--file"]},
                            bools={"quiet": ["--quiet"], "version": ["--version"], "nodb": ["--nodb"], "json": ["--json"]}, cmd="mongosh")
    if o["version"]:
        return "2.2.5"
    uri = next((p for p in pos if p.startswith("mongodb")), None)
    db = next((p for p in pos if not p.startswith("mongodb")), None)
    if o["u"] and o["p"] is None:
        o["p"] = sess.read_secret("Enter password: ")
    sh = connect_mongo(sess, uri, o["host"], o["port"], o["u"], o["p"], o["authenticationDatabase"], db)
    if sh.user == "anonymous":
        protected_hint = True
    else:
        protected_hint = False

    def run(code):
        if protected_hint and not re.fullmatch(r"\s*(db\.adminCommand\(\{\s*ping:\s*1\s*\}\)|db\.version\(\)|show dbs|help)\s*;?\s*", code):
            raise Fail("MongoServerError: Command requires authentication (usa -u root -p ... --authenticationDatabase admin)")
        return sh.ev(code)
    if o["eval"]:
        return run(o["eval"])
    if o["f"]:
        return run(sess.vfs.read(sess.path(o["f"]), "mongosh"))
    if stdin:
        return run(stdin)
    if not sess.interactive:
        return ""
    if not o["quiet"]:
        print(f"Current Mongosh Log ID: {sha(now_iso(), 24)}\nConnecting to: mongodb://{o['host'] or '127.0.0.1'}:{o['port'] or 27017}/\nUsing MongoDB: {sh.srv()['version']}\nUsing Mongosh: 2.2.5\n")
    return repl(sess, lambda: f"rs0 [direct: primary] {sh.db}> ", run)


def _mongo_tool_args(args, extra_values=None, extra_bools=None):
    vals = {"uri": ["--uri"], "host": ["-h", "--host"], "port": ["--port"], "u": ["-u", "--username"], "p": ["-p", "--password"], "db": ["-d", "--db"],
            "c": ["-c", "--collection"], "authenticationDatabase": ["--authenticationDatabase"], "out": ["-o", "--out"], "archive": ["--archive"],
            "query": ["-q", "--query"], "file": ["--file"], "type": ["--type"], "fields": ["-f", "--fields"], "nsInclude": ["--nsInclude"]}
    vals.update(extra_values or {})
    bools = {"gzip": ["--gzip"], "drop": ["--drop"], "jsonArray": ["--jsonArray"], "headerline": ["--headerline"], "dryRun": ["--dryRun"], "quiet": ["--quiet"]}
    bools.update(extra_bools or {})
    pos, o, _ = parse_flags(args, values=vals, bools=bools, cmd="mongo-tools")
    sh = connect_mongo(sess_holder[0], o["uri"], o["host"], o["port"], o["u"], o["p"], o["authenticationDatabase"], o["db"])
    if sh.user == "anonymous":
        raise Fail("error connecting to host: could not connect to server: connection() error: (Unauthorized) command requires authentication")
    return pos, o, sh


sess_holder = [None]


@command("mongodump", help="Backup lógico de MongoDB", usage='mongodump --uri "mongodb://root:PASS@127.0.0.1:27017/?authSource=admin" --db orders --gzip --archive=orders.gz', area=A)
def mongodump(sess, args, stdin):
    sess_holder[0] = sess
    pos, o, sh = _mongo_tool_args(args)
    m = sh.srv()
    dbs = [o["db"]] if o["db"] else list(m["dbs"])
    dump = {}
    log = []
    for d in dbs:
        if d not in m["dbs"]:
            raise Fail(f"Failed: database {d} does not exist")
        for c_, docs in m["dbs"][d].items():
            if o["c"] and c_ != o["c"]:
                continue
            dump[f"{d}.{c_}"] = docs
            log.append(f"{now_iso()}\tdone dumping {d}.{c_} ({len(docs)} documents)")
    data = json.dumps({"SIMMONGO": 1, "collections": dump})
    if o["archive"]:
        sess.vfs.write(sess.path(o["archive"]), data, owner=sess.file_owner())
    else:
        out = o["out"] or "dump"
        for ns, docs in dump.items():
            d, c_ = ns.split(".", 1)
            sess.vfs.write(sess.path(f"{out}/{d}/{c_}.bson{'.gz' if o['gzip'] else ''}"), json.dumps({"SIMMONGO": 1, "collections": {ns: docs}}), owner=sess.file_owner(), make_parents=True)
    return Result("", join(log), 0)


@command("mongorestore", help="Restaura un backup de mongodump", usage='mongorestore --uri "..." --gzip --archive=orders.gz [--drop] [--nsInclude orders.*]', area=A)
def mongorestore(sess, args, stdin):
    sess_holder[0] = sess
    pos, o, sh = _mongo_tool_args(args)
    if sh.user != "root":
        raise Fail("Failed: not authorized")
    files = []
    if o["archive"]:
        files.append(sess.path(o["archive"]))
    else:
        base = sess.path(pos[0] if pos else "dump")
        if not sess.vfs.isdir(base):
            raise Fail(f"Failed: mongorestore target '{base}' does not exist")
        files = [p for p in sess.vfs.walk(base) if sess.vfs.isfile(p)]
    m = sh.srv()
    log, n_total = [], 0
    for f in files:
        try:
            doc = json.loads(sess.vfs.read(f))
            assert doc.get("SIMMONGO")
        except Exception:
            raise Fail(f"Failed: {f}: archive format error / no es un volcado de mongodump")
        for ns, docs in doc["collections"].items():
            if o["nsInclude"] and not re.fullmatch(o["nsInclude"].replace(".", r"\.").replace("*", ".*"), ns):
                continue
            d, c_ = ns.split(".", 1)
            coll = m["dbs"].setdefault(d, {}).setdefault(c_, [])
            if o["drop"]:
                coll.clear()
            ids = {x["_id"] for x in coll}
            dups = sum(1 for x in docs if x["_id"] in ids)
            coll.extend(x for x in docs if x["_id"] not in ids)
            n_total += len(docs) - dups
            log.append(f"{now_iso()}\trestoring {ns} from archive")
            if dups:
                log.append(f"{now_iso()}\tcontinuing through error: E11000 duplicate key error collection: {ns} index: _id_ ({dups} documents; usa --drop)")
    sh.save(m)
    log.append(f"{now_iso()}\t{n_total} document(s) restored successfully. 0 document(s) failed to restore.")
    return Result("", join(log), 0)


@command("mongoexport", help="Exporta una colección a JSON/CSV", usage='mongoexport --uri "..." -d orders -c orders [--type=csv -f a,b] -o orders.json', area=A)
def mongoexport(sess, args, stdin):
    sess_holder[0] = sess
    pos, o, sh = _mongo_tool_args(args)
    if not o["c"]:
        raise Fail("error validating settings: must specify a collection")
    m = sh.srv()
    docs = m["dbs"].get(sh.db, {}).get(o["c"], [])
    if o["query"]:
        q = js_to_json(o["query"])
        docs = [d for d in docs if matches(d, q)]
    if o["type"] == "csv":
        if not o["fields"]:
            raise Fail("Failed: CSV mode requires a field list")
        fields = o["fields"].split(",")
        text = join([",".join(fields)] + [",".join(str(d.get(f, "")) for f in fields) for d in docs])
    else:
        text = json.dumps(docs, ensure_ascii=False) if o["jsonArray"] else join(json.dumps(d, ensure_ascii=False) for d in docs)
    if o["out"]:
        sess.vfs.write(sess.path(o["out"]), text, owner=sess.file_owner())
        return Result("", f"{now_iso()}\tconnected to: mongodb://[**REDACTED**]@...\n{now_iso()}\texported {len(docs)} records", 0)
    return text


@command("mongoimport", help="Importa JSON/CSV a una colección", usage='mongoimport --uri "..." -d catalog -c products --file products.json [--jsonArray] [--drop]', area=A)
def mongoimport(sess, args, stdin):
    sess_holder[0] = sess
    pos, o, sh = _mongo_tool_args(args)
    if sh.user != "root":
        raise Fail("Failed: not authorized")
    if not o["c"]:
        raise Fail("error validating settings: must specify a collection")
    text = sess.vfs.read(sess.path(o["file"] or (pos[0] if pos else "")), "mongoimport") if (o["file"] or pos) else stdin
    try:
        if o["type"] == "csv":
            lines = [l for l in text.splitlines() if l.strip()]
            hdr = lines[0].split(",") if o["headerline"] else (o["fields"] or "").split(",")
            docs = [dict(zip(hdr, l.split(","))) for l in (lines[1:] if o["headerline"] else lines)]
        elif o["jsonArray"]:
            docs = json.loads(text)
        else:
            docs = [json.loads(l) for l in text.splitlines() if l.strip()]
    except ValueError as e:
        raise Fail(f"Failed: error processing document #1: invalid JSON ({e})" + ("" if o["jsonArray"] else " (si es un array JSON usa --jsonArray)"))
    m = sh.srv()
    coll = m["dbs"].setdefault(sh.db, {}).setdefault(o["c"], [])
    if o["drop"]:
        coll.clear()
    for d in docs:
        d.setdefault("_id", sha(json.dumps(d) + str(random.random()), 24))
    coll.extend(docs)
    sh.save(m)
    return Result("", f"{now_iso()}\tconnected to: mongodb://[**REDACTED**]@...\n{now_iso()}\t{len(docs)} document(s) imported successfully. 0 document(s) failed to import.", 0)
