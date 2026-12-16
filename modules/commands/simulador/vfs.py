"""Sistema de ficheros virtual persistido en SQLite (por usuario y por host)."""
import fnmatch
import posixpath

from .util import Fail, now_iso


class VFS:
    def __init__(self, conn, uid, host="workstation"):
        self.conn, self.uid, self.host = conn, uid, host

    # ------------------------------------------------------------ rutas
    @staticmethod
    def norm(path, cwd="/", home="/root"):
        if path is None or path == "":
            return cwd
        if path == "~" or path.startswith("~/"):
            path = home + path[1:]
        if not path.startswith("/"):
            path = posixpath.join(cwd, path)
        p = posixpath.normpath(path)
        return "/" if p in (".", "//") else p.replace("//", "/")

    def _row(self, path):
        return self.conn.execute("SELECT is_dir,content,mode,owner,grp,updated_at FROM cmd_files WHERE user_id=? AND host=? AND path=?",
                                 (self.uid, self.host, path)).fetchone()

    def exists(self, path):
        return path == "/" or self._row(path) is not None

    def isdir(self, path):
        if path == "/":
            return True
        r = self._row(path)
        return bool(r and r[0])

    def isfile(self, path):
        r = self._row(path)
        return bool(r and not r[0])

    def stat(self, path):
        r = self._row(path)
        if path == "/":
            return {"is_dir": True, "size": 4096, "mode": "755", "owner": "root", "grp": "root", "mtime": now_iso()}
        if not r:
            return None
        return {"is_dir": bool(r[0]), "size": 4096 if r[0] else len(r[1].encode()), "mode": r[2], "owner": r[3],
                "grp": r[4], "mtime": r[5]}

    # ------------------------------------------------------------ lectura
    def read(self, path, prog="cat"):
        r = self._row(path)
        if r is None:
            raise Fail(f"{prog}: {path}: No such file or directory")
        if r[0]:
            raise Fail(f"{prog}: {path}: Is a directory")
        return r[1]

    def listdir(self, path):
        if not self.isdir(path):
            raise Fail(f"ls: cannot access '{path}': No such file or directory")
        prefix = path.rstrip("/") + "/"
        rows = self.conn.execute("SELECT path FROM cmd_files WHERE user_id=? AND host=? AND path LIKE ? ESCAPE '\\'",
                                 (self.uid, self.host, prefix.replace("_", "\\_").replace("%", "\\%") + "%")).fetchall()
        names = set()
        for (p,) in rows:
            rest = p[len(prefix):]
            if rest and "/" not in rest:
                names.add(rest)
        return sorted(names)

    def walk(self, path):
        """Todas las rutas bajo path (incluido)."""
        prefix = path.rstrip("/") + "/"
        rows = self.conn.execute("SELECT path FROM cmd_files WHERE user_id=? AND host=? AND (path=? OR path LIKE ? ESCAPE '\\') ORDER BY path",
                                 (self.uid, self.host, path, prefix.replace("_", "\\_").replace("%", "\\%") + "%")).fetchall()
        return [p for (p,) in rows]

    def glob(self, pattern, cwd):
        """Expansión de comodines relativa al cwd (un nivel por segmento)."""
        absolute = pattern.startswith("/")
        base = "/" if absolute else cwd
        parts = [p for p in pattern.split("/") if p]
        candidates = [base]
        for part in parts:
            nxt = []
            for cand in candidates:
                if any(ch in part for ch in "*?["):
                    if self.isdir(cand):
                        for name in self.listdir(cand):
                            if fnmatch.fnmatch(name, part) and (part.startswith(".") or not name.startswith(".")):
                                nxt.append(posixpath.join(cand, name))
                else:
                    nxt.append(posixpath.join(cand, part) if part not in ("..", ".") else posixpath.normpath(posixpath.join(cand, part)))
            candidates = [c for c in nxt if self.exists(c)]
        if absolute:
            return sorted(candidates)
        return sorted(posixpath.relpath(c, cwd) for c in candidates)

    # ------------------------------------------------------------ escritura
    def mkdir(self, path, parents=False, owner="root", mode="755"):
        if self.exists(path):
            if parents and self.isdir(path):
                return
            raise Fail(f"mkdir: cannot create directory '{path}': File exists")
        parent = posixpath.dirname(path)
        if not self.exists(parent):
            if parents:
                self.mkdir(parent, True, owner, mode)
            else:
                raise Fail(f"mkdir: cannot create directory '{path}': No such file or directory")
        self.conn.execute("INSERT INTO cmd_files(user_id,host,path,is_dir,content,mode,owner,grp,updated_at) VALUES(?,?,?,1,'',?,?,?,?)",
                          (self.uid, self.host, path, mode, owner, owner, now_iso()))

    def write(self, path, content, append=False, owner="root", mode="644", make_parents=False, prog="bash"):
        parent = posixpath.dirname(path)
        if not self.isdir(parent):
            if make_parents:
                self.mkdir(parent, True, owner)
            else:
                raise Fail(f"{prog}: {path}: No such file or directory")
        r = self._row(path)
        if r and r[0]:
            raise Fail(f"{prog}: {path}: Is a directory")
        if r:
            new = (r[1] + content) if append else content
            self.conn.execute("UPDATE cmd_files SET content=?, updated_at=? WHERE user_id=? AND host=? AND path=?",
                              (new, now_iso(), self.uid, self.host, path))
        else:
            self.conn.execute("INSERT INTO cmd_files(user_id,host,path,is_dir,content,mode,owner,grp,updated_at) VALUES(?,?,?,0,?,?,?,?,?)",
                              (self.uid, self.host, path, content, mode, owner, owner, now_iso()))

    def touch(self, path, owner="root"):
        if self.exists(path):
            self.conn.execute("UPDATE cmd_files SET updated_at=? WHERE user_id=? AND host=? AND path=?",
                              (now_iso(), self.uid, self.host, path))
        else:
            self.write(path, "", owner=owner, prog="touch")

    def remove(self, path, recursive=False, prog="rm"):
        if not self.exists(path):
            raise Fail(f"{prog}: cannot remove '{path}': No such file or directory")
        if self.isdir(path):
            if not recursive:
                raise Fail(f"{prog}: cannot remove '{path}': Is a directory")
            for p in self.walk(path):
                self.conn.execute("DELETE FROM cmd_files WHERE user_id=? AND host=? AND path=?", (self.uid, self.host, p))
        else:
            self.conn.execute("DELETE FROM cmd_files WHERE user_id=? AND host=? AND path=?", (self.uid, self.host, path))

    def set_attr(self, path, mode=None, owner=None, grp=None):
        if not self.exists(path):
            raise Fail(f"cannot access '{path}': No such file or directory")
        if mode:
            self.conn.execute("UPDATE cmd_files SET mode=? WHERE user_id=? AND host=? AND path=?", (mode, self.uid, self.host, path))
        if owner:
            self.conn.execute("UPDATE cmd_files SET owner=? WHERE user_id=? AND host=? AND path=?", (owner, self.uid, self.host, path))
        if grp:
            self.conn.execute("UPDATE cmd_files SET grp=? WHERE user_id=? AND host=? AND path=?", (grp, self.uid, self.host, path))

    def copy(self, src, dst, recursive=False, prog="cp"):
        if not self.exists(src):
            raise Fail(f"{prog}: cannot stat '{src}': No such file or directory")
        if self.isdir(dst):
            dst = posixpath.join(dst, posixpath.basename(src))
        if self.isdir(src):
            if not recursive:
                raise Fail(f"{prog}: -r not specified; omitting directory '{src}'")
            for p in self.walk(src):
                target = dst + p[len(src):]
                st = self.stat(p)
                if st["is_dir"]:
                    self.mkdir(target, parents=True, owner=st["owner"])
                else:
                    self.write(target, self.read(p), owner=st["owner"], mode=st["mode"], make_parents=True)
        else:
            st = self.stat(src)
            self.write(dst, self.read(src), owner=st["owner"], mode=st["mode"], prog=prog)
        return dst

    def move(self, src, dst):
        if not self.exists(src):
            raise Fail(f"mv: cannot stat '{src}': No such file or directory")
        self.copy(src, dst, recursive=True, prog="mv")
        self.remove(src, recursive=True, prog="mv")

    def total_size(self, path):
        size = 0
        for p in self.walk(path):
            st = self.stat(p)
            size += st["size"]
        return size
