"""Comandos de ficheros y procesamiento de texto sobre el sistema de ficheros virtual."""
import base64 as _b64
import difflib
import fnmatch
import hashlib
import json
import posixpath
import re

from . import command
from ..util import Fail, Result, parse_flags, parse_ts, human_bytes, now


def read_inputs(sess, files, stdin, prog):
    if not files or files == ["-"]:
        return [("-", stdin or "")]
    out = []
    for f in files:
        if f == "-":
            out.append(("-", stdin or ""))
        else:
            out.append((f, sess.vfs.read(sess.path(f), prog)))
    return out


def lines_of(text):
    return text.splitlines()


def join(lines):
    return "\n".join(lines) + ("\n" if lines else "")


# ------------------------------------------------------------------ navegación
@command("pwd", help="Muestra el directorio actual")
def pwd(sess, args, stdin):
    return sess.cwd


@command("cd", help="Cambia de directorio", usage="cd [dir]")
def cd(sess, args, stdin):
    target = args[0] if args else (sess.home if sess.host["type"] == "workstation" else "/root")
    if target == "-":
        target = sess.env.get("OLDPWD", sess.cwd)
    p = sess.path(target)
    if not sess.vfs.exists(p):
        raise Fail(f"bash: cd: {target}: No such file or directory")
    if not sess.vfs.isdir(p):
        raise Fail(f"bash: cd: {target}: Not a directory")
    sess.env["OLDPWD"] = sess.cwd
    sess.cwd = p


def _perm(mode, is_dir):
    m = mode[-3:]
    s = "d" if is_dir else "-"
    for ch in m:
        v = int(ch)
        s += ("r" if v & 4 else "-") + ("w" if v & 2 else "-") + ("x" if v & 1 else "-")
    if len(mode) == 4 and mode[0] == "1":
        s = s[:-1] + "t"
    return s


@command("ls", help="Lista ficheros", usage="ls [-la] [-h] [-R] [ruta...]")
def ls(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"l": ["-l"], "a": ["-a", "--all"], "h": ["-h"], "R": ["-R"], "t": ["-t"],
                                         "r": ["-r"], "one": ["-1"], "A": ["-A"], "d": ["-d"], "S": ["-S"]}, cmd="ls")
    targets = pos or ["."]
    out = []
    vfs = sess.vfs
    for t in targets:
        p = sess.path(t)
        if not vfs.exists(p):
            raise Fail(f"ls: cannot access '{t}': No such file or directory", 2)
        if vfs.isdir(p) and not o["d"]:
            names = vfs.listdir(p)
            if not (o["a"] or o["A"]):
                names = [n for n in names if not n.startswith(".")]
            elif o["a"]:
                names = [".", ".."] + names
            entries = []
            for n in names:
                full = p if n == "." else posixpath.dirname(p) if n == ".." else posixpath.join(p, n)
                entries.append((n, vfs.stat(full) or {"is_dir": True, "size": 4096, "mode": "755", "owner": "root", "grp": "root", "mtime": ""}))
            if o["t"]:
                entries.sort(key=lambda e: e[1]["mtime"], reverse=True)
            if o["S"]:
                entries.sort(key=lambda e: e[1]["size"], reverse=True)
            if o["r"]:
                entries.reverse()
            if len(targets) > 1:
                out.append(f"{t}:")
            if o["l"]:
                out.append(f"total {sum(e[1]['size'] for e in entries) // 1024}")
                for n, st in entries:
                    out.append(_long(n, st, o["h"]))
            else:
                out.append(("\n" if o["one"] else "  ").join(n + ("/" if st["is_dir"] and False else "") for n, st in entries))
            if o["R"]:
                for n, st in entries:
                    if st["is_dir"] and n not in (".", ".."):
                        out.append("")
                        out.append(ls(sess, ["-R"] + (["-l"] if o["l"] else []) + [posixpath.join(t, n)], stdin).rstrip("\n"))
        else:
            st = vfs.stat(p)
            out.append(_long(t, st, o["h"]) if o["l"] else t)
    return "\n".join(x for x in out if x is not None)


def _long(name, st, human):
    ts = parse_ts(st["mtime"]).strftime("%b %d %H:%M") if st.get("mtime") else "Jan 01 00:00"
    size = human_bytes(st["size"]) if human else str(st["size"])
    return f"{_perm(st['mode'], st['is_dir'])} 1 {st['owner']:<8} {st['grp']:<8} {size:>6} {ts} {name}"


@command("cat", help="Muestra contenido de ficheros", usage="cat [-n] fichero...")
def cat(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"n": ["-n"], "A": ["-A"]}, cmd="cat")
    text = "".join(t for _, t in read_inputs(sess, pos, stdin, "cat"))
    if o["n"]:
        return join(f"{i:6}\t{l}" for i, l in enumerate(text.splitlines(), 1))
    return Result(text, "", 0)


@command("less", "more", "view", help="Paginador (en el simulador muestra el contenido completo)")
def less(sess, args, stdin):
    pos = [a for a in args if not a.startswith("-") and not a.startswith("+")]
    return Result("".join(t for _, t in read_inputs(sess, pos, stdin, "less")), "", 0)


@command("head", help="Primeras líneas", usage="head [-n N] [fichero]")
def head(sess, args, stdin):
    args = [f"-n{a[1:]}" if re.fullmatch(r"-\d+", a) else a for a in args]
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--lines"], "c": ["-c"]}, cmd="head")
    n = int(o["n"] or 10)
    res = []
    for name, text in read_inputs(sess, pos, stdin, "head"):
        if len(pos) > 1:
            res.append(f"==> {name} <==")
        ls_ = text.splitlines()
        res.extend(ls_[:n] if n >= 0 else ls_[:n])
    return join(res)


@command("tail", help="Últimas líneas", usage="tail [-n N] [-f] [fichero]")
def tail(sess, args, stdin):
    args = [f"-n{a[1:]}" if re.fullmatch(r"-\d+", a) else a for a in args]
    pos, o, _ = parse_flags(args, values={"n": ["-n", "--lines"]}, bools={"f": ["-f", "-F", "--follow"]}, cmd="tail")
    n = o["n"] or "10"
    res = []
    for name, text in read_inputs(sess, pos, stdin, "tail"):
        ls_ = text.splitlines()
        if n.startswith("+"):
            res.extend(ls_[int(n[1:]) - 1:])
        else:
            res.extend(ls_[-int(n):] if int(n) else [])
    if o["f"]:
        res.append("(simulador: -f no se queda escuchando; se muestran las últimas líneas)")
    return join(res)


@command("tee", help="Copia stdin a fichero(s) y stdout", usage="tee [-a] fichero")
def tee(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"a": ["-a", "--append"]}, cmd="tee")
    for f in pos:
        sess.vfs.write(sess.path(f), stdin, append=o["a"], owner=sess.file_owner(), prog="tee")
    return Result(stdin, "", 0)


# ------------------------------------------------------------------ grep
@command("grep", "egrep", "fgrep", help="Busca patrones", usage="grep [-ivnclrEwoqA B C] patrón [fichero...]")
def grep(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"A": ["-A"], "B": ["-B"], "C": ["-C"], "e": ["-e"], "color": ["--color"],
                                          "include": ["--include"]},
                            bools={"i": ["-i", "--ignore-case"], "v": ["-v", "--invert-match"], "n": ["-n"], "c": ["-c"],
                                   "l": ["-l"], "r": ["-r", "-R"], "E": ["-E"], "w": ["-w"], "o": ["-o"], "q": ["-q"],
                                   "h": ["-h"], "H": ["-H"], "F": ["-F"], "s": ["-s"], "P": ["-P"]}, cmd="grep")
    if o["e"]:
        pattern = o["e"]
    else:
        if not pos:
            raise Fail("Usage: grep [OPTION]... PATTERNS [FILE]...\nTry 'grep --help' for more information.", 2)
        pattern = pos.pop(0)
    if o["F"]:
        rx = re.escape(pattern)
    else:
        rx = pattern if (o["E"] or o["P"]) else _bre_to_ere(pattern)
    if o["w"]:
        rx = rf"\b(?:{rx})\b"
    try:
        creg = re.compile(rx, re.I if o["i"] else 0)
    except re.error as e:
        raise Fail(f"grep: Invalid regular expression: {e}", 2)
    files = pos
    if o["r"]:
        files = []
        for f in pos or ["."]:
            base = sess.path(f)
            if sess.vfs.isdir(base):
                for p in sess.vfs.walk(base):
                    if sess.vfs.isfile(p) and (not o["include"] or fnmatch.fnmatch(posixpath.basename(p), o["include"])):
                        files.append(posixpath.join(f, posixpath.relpath(p, base)) if f != "." else posixpath.relpath(p, base))
            else:
                files.append(f)
    show_name = (len(files) > 1 or o["r"] or o["H"]) and not o["h"]
    out, found = [], False
    after = int(o["A"] or o["C"] or 0)
    before = int(o["B"] or o["C"] or 0)
    for name, text in read_inputs(sess, files, stdin, "grep"):
        lines = text.splitlines()
        hits = [i for i, l in enumerate(lines) if bool(creg.search(l)) != o["v"]]
        if hits:
            found = True
        if o["q"]:
            continue
        if o["l"]:
            if hits:
                out.append(name)
            continue
        if o["c"]:
            out.append(f"{name}:{len(hits)}" if show_name else str(len(hits)))
            continue
        shown = set()
        for i in hits:
            rng = range(max(0, i - before), min(len(lines), i + after + 1))
            if (before or after) and shown and min(rng) > max(shown) + 1:
                out.append("--")
            for j in rng:
                if j in shown:
                    continue
                shown.add(j)
                if o["o"] and j == i:
                    for m in creg.finditer(lines[j]):
                        out.append((f"{name}:" if show_name else "") + m.group(0))
                    continue
                sep = ":" if j == i else "-"
                prefix = (f"{name}{sep}" if show_name else "") + (f"{j + 1}{sep}" if o["n"] else "")
                out.append(prefix + lines[j])
    if o["q"]:
        return Result("", "", 0 if found else 1)
    return Result(join(out), "", 0 if found else 1)


def _bre_to_ere(p):
    # en BRE, \| \( \) \+ \? son operadores; sin barra son literales
    out, i = [], 0
    while i < len(p):
        ch = p[i]
        if ch == "\\" and i + 1 < len(p) and p[i + 1] in "|()+?{}":
            out.append(p[i + 1])
            i += 2
            continue
        if ch in "|()+?{}":
            out.append("\\" + ch)
        else:
            out.append(ch)
        i += 1
    return "".join(out)


# ------------------------------------------------------------------ sed
def _sed_parse(script):
    cmds = []
    for part in re.split(r";\s*(?![^/]*/[^/]*/)", script) if not script.startswith("s") else [script]:
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d+|\$|/(?:[^/\\]|\\.)*/)?(?:,(\d+|\$|/(?:[^/\\]|\\.)*/))?\s*(.*)$", part, re.S)
        a1, a2, rest = m.group(1), m.group(2), m.group(3)
        if not rest:
            raise Fail(f"sed: -e expression #1, char {len(part)}: missing command")
        op = rest[0]
        if op == "s":
            delim = rest[1]
            parts, cur, i, esc = [], [], 2, False
            while i < len(rest):
                ch = rest[i]
                if esc:
                    cur.append("\\" + ch if ch != delim else ch)
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == delim:
                    parts.append("".join(cur))
                    cur = []
                else:
                    cur.append(ch)
                i += 1
            if len(parts) < 2:
                raise Fail(f"sed: -e expression #1, char {len(part)}: unterminated `s' command")
            flags = "".join(cur)
            cmds.append(("s", a1, a2, parts[0], parts[1], flags))
        elif op in "dpq":
            cmds.append((op, a1, a2))
        elif op in "aic":
            cmds.append((op, a1, a2, rest[1:].lstrip("\\").strip()))
        else:
            raise Fail(f"sed: -e expression #1, char 1: unknown command: `{op}'")
    return cmds


def _sed_addr_match(addr, i, line, total):
    if addr is None:
        return True
    if addr == "$":
        return i == total
    if addr.startswith("/"):
        return re.search(_bre_to_ere(addr[1:-1]), line) is not None
    return i == int(addr)


def sed_apply(script_list, text, quiet=False):
    cmds = []
    for s in script_list:
        cmds.extend(_sed_parse(s))
    lines = text.splitlines()
    out = []
    total = len(lines)
    ranges = {}
    for i, line in enumerate(lines, 1):
        deleted, extra_before, extra_after, quit_ = False, [], [], False
        for ci, cmd in enumerate(cmds):
            op, a1, a2 = cmd[0], cmd[1], cmd[2]
            if a2 is not None:
                active = ranges.get(ci, False)
                if not active and _sed_addr_match(a1, i, line, total):
                    ranges[ci] = True
                    hit = True
                elif active:
                    hit = True
                    if _sed_addr_match(a2, i, line, total) or (a2.isdigit() and i >= int(a2)):
                        ranges[ci] = False
                else:
                    hit = False
            else:
                hit = _sed_addr_match(a1, i, line, total)
            if not hit:
                continue
            if op == "s":
                pat, rep, flags = cmd[3], cmd[4], cmd[5]
                rep_py = re.sub(r"\\(\d)", r"\\\1", rep).replace("&", r"\g<0>")
                try:
                    new = re.sub(_bre_to_ere(pat), rep_py, line, count=0 if "g" in flags else 1, flags=re.I if "i" in flags or "I" in flags else 0)
                except re.error as e:
                    raise Fail(f"sed: -e expression #1: {e}")
                if new != line and "p" in flags:
                    extra_after.append(new)
                line = new
            elif op == "d":
                deleted = True
                break
            elif op == "p":
                extra_before.append(line)
            elif op == "q":
                quit_ = True
            elif op == "a":
                extra_after.append(cmd[3])
            elif op == "i":
                extra_before.append(cmd[3])
            elif op == "c":
                line = cmd[3]
        out.extend(extra_before)
        if not deleted and not quiet:
            out.append(line)
        out.extend(extra_after)
        if quit_:
            break
    return join(out)


@command("sed", help="Editor de flujo", usage="sed [-n] [-i] [-e script] 's/a/b/g' [fichero]")
def sed(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"n": ["-n", "--quiet"], "i": ["-i", "--in-place"], "E": ["-E", "-r"]},
                            multi={"e": ["-e"]}, cmd="sed")
    scripts = o["e"] or ([pos.pop(0)] if pos else [])
    if not scripts:
        raise Fail("Usage: sed [OPTION]... {script-only-if-no-other-script} [input-file]...")
    if o["i"]:
        if not pos:
            raise Fail("sed: no input files")
        for f in pos:
            p = sess.path(f)
            sess.vfs.write(p, sed_apply(scripts, sess.vfs.read(p, "sed"), o["n"]), owner=sess.file_owner())
        return ""
    return Result("".join(sed_apply(scripts, t, o["n"]) for _, t in read_inputs(sess, pos, stdin, "sed")), "", 0)


# ------------------------------------------------------------------ awk
class _Awk:
    def __init__(self, prog, fs):
        self.fs = fs
        self.rules = self._parse(prog)
        self.vars = {}

    def _parse(self, prog):
        rules, i, n = [], 0, len(prog)
        while i < n:
            while i < n and prog[i] in " \n\t;":
                i += 1
            if i >= n:
                break
            j = prog.find("{", i)
            pattern = prog[i:j].strip() if j >= 0 else prog[i:].strip()
            if j < 0:
                rules.append((pattern, "print"))
                break
            depth, k = 0, j
            while k < n:
                if prog[k] == "{":
                    depth += 1
                elif prog[k] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            rules.append((pattern, prog[j + 1:k].strip()))
            i = k + 1
        return rules

    def _expr(self, e, fields, nr):
        e = e.strip()
        py = e
        py = re.sub(r"\$NF", "F[len(F)-1]", py)
        py = re.sub(r"\$(\d+)", lambda m: f"F[{m.group(1)}]", py)
        py = re.sub(r"\$\(([^)]*)\)", r"F[int(\1)]", py)
        py = re.sub(r"(\S+)\s*!~\s*/((?:[^/\\]|\\.)*)/", r'(not __re(r"\2", \1))', py)
        py = re.sub(r"(\S+)\s*~\s*/((?:[^/\\]|\\.)*)/", r'__re(r"\2", \1)', py)
        py = re.sub(r"^/((?:[^/\\]|\\.)*)/$", r'__re(r"\1", F[0])', py)
        py = py.replace("&&", " and ").replace("||", " or ")
        py = re.sub(r"(?<![=!<>])!(?!=)", " not ", py)
        py = re.sub(r"\blength\(\s*\)", "len(F[0])", py)
        py = re.sub(r"\blength\b(?!\()", "len(F[0])", py)
        py = re.sub(r"\btoupper\(", "__up(", py)
        py = re.sub(r"\btolower\(", "__low(", py)
        env = dict(self.vars)
        env.update(F=_Fields(fields), NR=nr, NF=len(fields) - 1, __re=lambda p, s: re.search(p, str(s)) is not None,
                   __up=lambda s: str(s).upper(), __low=lambda s: str(s).lower(), len=len, int=int, str=str)
        try:
            return eval(py, {"__builtins__": {}}, env)  # noqa: S307 (expresión acotada del simulador)
        except Exception:
            raise Fail(f"awk: error de sintaxis en la expresión: {e}")

    def run(self, text):
        out = []
        recs = text.splitlines()
        for pat, act in self.rules:
            if pat == "BEGIN":
                self._action(act, [""], 0, out)
        for nr, line in enumerate(recs, 1):
            parts = line.split(self.fs) if self.fs not in (None, " ") else line.split()
            fields = [line] + parts
            for pat, act in self.rules:
                if pat in ("BEGIN", "END"):
                    continue
                if not pat or self._truthy(self._expr(pat, fields, nr)):
                    self._action(act or "print", fields, nr, out)
        for pat, act in self.rules:
            if pat == "END":
                self._action(act, [""], len(recs), out)
        return join(out)

    @staticmethod
    def _truthy(v):
        return bool(v) and v != "0"

    def _action(self, act, fields, nr, out):
        for stmt in [s.strip() for s in re.split(r";(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)", act) if s.strip()]:
            m = re.match(r"^print\s*(.*)$", stmt)
            if m:
                arg = m.group(1).strip()
                if not arg:
                    out.append(fields[0])
                else:
                    parts = _split_args(arg)
                    vals = [self._fmt(self._expr(p, fields, nr)) for p in parts]
                    out.append(" ".join(vals) if "," in arg else "".join(vals))
                continue
            m = re.match(r"^printf\s*\(?\s*(\"(?:[^\"\\]|\\.)*\")\s*,?\s*(.*?)\)?$", stmt)
            if m:
                fmt = m.group(1)[1:-1].encode().decode("unicode_escape")
                vals = [self._expr(p, fields, nr) for p in _split_args(m.group(2))] if m.group(2).strip() else []
                try:
                    text = fmt % tuple(vals)
                except (TypeError, ValueError):
                    text = fmt
                if out and not out[-1].endswith("\n") and out[-1].startswith("\0"):
                    out[-1] += text
                else:
                    out.append(text.rstrip("\n"))
                continue
            m = re.match(r"^(\w+)\s*(\+\+|--)$", stmt)
            if m:
                self.vars[m.group(1)] = _num(self.vars.get(m.group(1), 0)) + (1 if m.group(2) == "++" else -1)
                continue
            m = re.match(r"^(\w+)\[(.+)\]\s*(\+=|=)\s*(.+)$", stmt)
            if m:
                arr = self.vars.setdefault(m.group(1), {})
                key = str(self._expr(m.group(2), fields, nr))
                val = self._expr(m.group(4), fields, nr)
                arr[key] = _num(arr.get(key, 0)) + _num(val) if m.group(3) == "+=" else val
                continue
            m = re.match(r"^(\w+)\[(.+)\]\s*\+\+$", stmt)
            if m:
                arr = self.vars.setdefault(m.group(1), {})
                key = str(self._expr(m.group(2), fields, nr))
                arr[key] = _num(arr.get(key, 0)) + 1
                continue
            m = re.match(r"^for\s*\(\s*(\w+)\s+in\s+(\w+)\s*\)\s*(.+)$", stmt)
            if m:
                for k in list(self.vars.get(m.group(2), {})):
                    self.vars[m.group(1)] = k
                    self._action(m.group(3), fields, nr, out)
                continue
            m = re.match(r"^(\w+)\s*(\+=|-=|=)\s*(.+)$", stmt)
            if m:
                val = self._expr(m.group(3), fields, nr)
                cur = self.vars.get(m.group(1), 0)
                self.vars[m.group(1)] = (_num(cur) + _num(val)) if m.group(2) == "+=" else (_num(cur) - _num(val)) if m.group(2) == "-=" else val
                continue
            raise Fail(f"awk: sentencia no soportada por el simulador: {stmt}")

    @staticmethod
    def _fmt(v):
        if isinstance(v, float):
            return str(int(v)) if v.is_integer() else f"{v:.6g}"
        return str(v)


class _Fields(list):
    def __getitem__(self, i):
        try:
            v = list.__getitem__(self, int(i))
        except IndexError:
            return ""
        return _auto(v)


def _auto(v):
    if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
        return float(v) if "." in v else int(v)
    return v


def _num(v):
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v) if "." in str(v) else int(v)
    except (TypeError, ValueError):
        return 0


def _split_args(s):
    parts, cur, q, depth = [], [], False, 0
    for ch in s:
        if ch == '"':
            q = not q
        if ch in "([" and not q:
            depth += 1
        if ch in ")]" and not q:
            depth -= 1
        if ch == "," and not q and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if "".join(cur).strip():
        parts.append("".join(cur).strip())
    # concatenación implícita: "a" $1 -> lista de piezas
    out = []
    for p in parts:
        pieces = re.findall(r'"(?:[^"\\]|\\.)*"|\S+', p) if not re.search(r"[+\-*/<>=()]", p) else [p]
        out.extend(pieces)
    return out


@command("awk", "gawk", help="Procesa columnas", usage="awk [-F sep] '{print $1}' [fichero]")
def awk(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"F": ["-F"]}, multi={"v": ["-v"]}, cmd="awk")
    if not pos:
        raise Fail("usage: awk [-F fs][-v var=value][prog | -f progfile][file ...]", 2)
    prog = pos.pop(0)
    fs = o["F"]
    if fs == "\\t":
        fs = "\t"
    a = _Awk(prog, fs)
    for v in o["v"]:
        k, _, val = v.partition("=")
        a.vars[k] = _auto(val)
    return Result("".join(a.run(t) for _, t in read_inputs(sess, pos, stdin, "awk")), "", 0)


# ------------------------------------------------------------------ cut / sort / uniq / wc / tr
def _ranges(spec, n):
    idx = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            a = int(a) if a else 1
            b = int(b) if b else n
            idx.extend(range(a, b + 1))
        else:
            idx.append(int(part))
    return idx


@command("cut", help="Extrae columnas", usage="cut -d: -f1,3 [fichero]")
def cut(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"d": ["-d", "--delimiter"], "f": ["-f", "--fields"], "c": ["-c"]}, cmd="cut")
    if not o["f"] and not o["c"]:
        raise Fail("cut: you must specify a list of bytes, characters, or fields")
    out = []
    for _, text in read_inputs(sess, pos, stdin, "cut"):
        for line in text.splitlines():
            if o["c"]:
                out.append("".join(line[i - 1] for i in _ranges(o["c"], len(line)) if i <= len(line)))
            else:
                d = o["d"] or "\t"
                parts = line.split(d)
                if len(parts) == 1:
                    out.append(line)
                    continue
                out.append(d.join(parts[i - 1] for i in _ranges(o["f"], len(parts)) if i <= len(parts)))
    return join(out)


def _human_key(s):
    m = re.match(r"\s*([\d.]+)\s*([KMGTP]?)", s)
    if not m:
        return 0
    return float(m.group(1)) * {"": 1, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15}[m.group(2)]


@command("sort", help="Ordena líneas", usage="sort [-nrhu] [-k N] [-t sep] [fichero]")
def sort(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"k": ["-k", "--key"], "t": ["-t"]},
                            bools={"n": ["-n"], "r": ["-r"], "u": ["-u"], "h": ["-h"], "f": ["-f"]}, cmd="sort")
    lines = []
    for _, t in read_inputs(sess, pos, stdin, "sort"):
        lines.extend(t.splitlines())

    def key(line):
        s = line
        if o["k"]:
            k = int(re.match(r"\d+", o["k"]).group(0))
            parts = line.split(o["t"]) if o["t"] else line.split()
            s = parts[k - 1] if k - 1 < len(parts) else ""
        if o["n"]:
            m = re.match(r"\s*-?[\d.]+", s)
            return float(m.group(0)) if m else 0
        if o["h"]:
            return _human_key(s)
        return s.lower() if o["f"] else s
    lines.sort(key=key, reverse=o["r"])
    if o["u"]:
        seen, uniq_ = set(), []
        for l in lines:
            if l not in seen:
                seen.add(l)
                uniq_.append(l)
        lines = uniq_
    return join(lines)


@command("uniq", help="Elimina duplicados consecutivos", usage="uniq [-c] [-d] [-u]")
def uniq(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"c": ["-c"], "d": ["-d"], "u": ["-u"], "i": ["-i"]}, cmd="uniq")
    lines = []
    for _, t in read_inputs(sess, pos, stdin, "uniq"):
        lines.extend(t.splitlines())
    groups = []
    for l in lines:
        if groups and (groups[-1][0] == l or (o["i"] and groups[-1][0].lower() == l.lower())):
            groups[-1][1] += 1
        else:
            groups.append([l, 1])
    out = []
    for l, n in groups:
        if o["d"] and n < 2:
            continue
        if o["u"] and n > 1:
            continue
        out.append(f"{n:7} {l}" if o["c"] else l)
    return join(out)


@command("wc", help="Cuenta líneas/palabras/bytes", usage="wc [-l|-w|-c] [fichero]")
def wc(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"l": ["-l"], "w": ["-w"], "c": ["-c", "-m"]}, cmd="wc")
    out = []
    for name, t in read_inputs(sess, pos, stdin, "wc"):
        counts = []
        if o["l"] or not (o["w"] or o["c"]):
            counts.append(t.count("\n"))
        if o["w"] or not (o["l"] or o["c"]):
            counts.append(len(t.split()))
        if o["c"] or not (o["l"] or o["w"]):
            counts.append(len(t.encode()))
        txt = " ".join(f"{c_:>7}" if len(counts) > 1 else str(c_) for c_ in counts)
        out.append(f"{txt} {name}" if name != "-" else txt)
    return join(out)


def _tr_set(s):
    classes = {"[:upper:]": "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "[:lower:]": "abcdefghijklmnopqrstuvwxyz",
               "[:digit:]": "0123456789", "[:space:]": " \t\n\r", "[:alpha:]": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"}
    for k, v in classes.items():
        s = s.replace(k, v)
    s = s.replace("\\n", "\n").replace("\\t", "\t")
    out, i = [], 0
    while i < len(s):
        if i + 2 < len(s) and s[i + 1] == "-":
            out.extend(chr(x) for x in range(ord(s[i]), ord(s[i + 2]) + 1))
            i += 3
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


@command("tr", help="Traduce/borra caracteres", usage="tr [-d] [-s] SET1 [SET2]")
def tr(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"d": ["-d"], "s": ["-s"]}, cmd="tr")
    if not pos:
        raise Fail("tr: missing operand")
    s1 = _tr_set(pos[0])
    text = stdin or ""
    if o["d"]:
        return Result("".join(ch for ch in text if ch not in s1), "", 0)
    if len(pos) > 1:
        s2 = _tr_set(pos[1])
        s2 = s2 + s2[-1:] * (len(s1) - len(s2))
        text = text.translate(str.maketrans(s1, s2[:len(s1)]))
        if o["s"]:
            for ch in set(s2):
                text = re.sub(re.escape(ch) + "+", ch, text)
    elif o["s"]:
        for ch in set(s1):
            text = re.sub(re.escape(ch) + "+", ch, text)
    return Result(text, "", 0)


@command("xargs", help="Construye comandos desde stdin", usage="xargs [-n N] [-I {}] comando")
def xargs(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"n": ["-n"], "I": ["-I"], "d": ["-d"]}, bools={"r": ["-r"], "t": ["-t"]},
                            cmd="xargs", allow_unknown=False)
    from ..shell import Shell
    import shlex
    items = stdin.split(o["d"]) if o["d"] else stdin.split()
    items = [i for i in items if i]
    cmd = pos or ["echo"]
    if not items and o["r"]:
        return ""
    sh = Shell(sess)
    outs, rc = [], 0
    if o["I"]:
        batches = [[it] for it in items]
    else:
        n = int(o["n"] or 0) or max(1, len(items))
        batches = [items[i:i + n] for i in range(0, len(items), n)] or [[]]
    for b in batches:
        if o["I"]:
            line = " ".join(shlex.quote(a.replace(o["I"], b[0])) for a in cmd)
        else:
            line = " ".join(shlex.quote(a) for a in cmd + b)
        r = sh.capture(line)
        outs.append(r.out)
        if r.err:
            outs.append(r.err + "\n")
        rc = rc or r.rc
    return Result("".join(outs), "", 123 if rc else 0)


# ------------------------------------------------------------------ find / locate / which
@command("find", help="Busca ficheros", usage="find [ruta] [-name patrón] [-type f|d] [-maxdepth N] [-delete] [-exec cmd {} \\;]")
def find(sess, args, stdin):
    paths = []
    while args and not args[0].startswith("-"):
        paths.append(args.pop(0))
    paths = paths or ["."]
    name = iname = typ = None
    maxdepth = None
    delete = False
    exec_cmd = None
    size = None
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-name", "-iname", "-type", "-maxdepth", "-size", "-mtime", "-newer", "-user", "-path"):
            if i + 1 >= len(args):
                raise Fail(f"find: missing argument to `{a}'")
            v = args[i + 1]
            if a == "-name":
                name = v
            elif a == "-iname":
                iname = v
            elif a == "-type":
                if v not in ("f", "d", "l"):
                    raise Fail(f"find: Unknown argument to -type: {v}")
                typ = v
            elif a == "-maxdepth":
                maxdepth = int(v)
            elif a == "-size":
                size = v
            i += 2
        elif a == "-delete":
            delete = True
            i += 1
        elif a == "-print":
            i += 1
        elif a == "-exec":
            j = i + 1
            while j < len(args) and args[j] not in (";", "\\;", "+"):
                j += 1
            if j >= len(args):
                raise Fail("find: missing argument to `-exec'")
            exec_cmd = args[i + 1:j]
            i = j + 1
        else:
            raise Fail(f"find: unknown predicate `{a}'")
    out = []
    for p0 in paths:
        base = sess.path(p0)
        if not sess.vfs.exists(base):
            raise Fail(f"find: '{p0}': No such file or directory")
        for p in sess.vfs.walk(base) or [base]:
            rel = p0 + p[len(base):] if p0 != "/" else p
            depth = 0 if p == base else p[len(base):].strip("/").count("/") + 1
            if maxdepth is not None and depth > maxdepth:
                continue
            st = sess.vfs.stat(p)
            if typ == "f" and st["is_dir"] or typ == "d" and not st["is_dir"]:
                continue
            bn = posixpath.basename(p)
            if name and not fnmatch.fnmatchcase(bn, name):
                continue
            if iname and not fnmatch.fnmatch(bn.lower(), iname.lower()):
                continue
            if size:
                m = re.fullmatch(r"([+-]?)(\d+)([kMG]?)", size)
                if m:
                    lim = int(m.group(2)) * {"": 512, "k": 1024, "M": 1024 ** 2, "G": 1024 ** 3}[m.group(3)]
                    if m.group(1) == "+" and st["size"] <= lim or m.group(1) == "-" and st["size"] >= lim:
                        continue
            out.append(rel)
    if delete:
        for p in sorted(out, key=len, reverse=True):
            if sess.vfs.exists(sess.path(p)):
                sess.vfs.remove(sess.path(p), recursive=True)
        return ""
    if exec_cmd:
        from ..shell import Shell
        import shlex
        sh = Shell(sess)
        res = []
        for p in out:
            r = sh.capture(" ".join(shlex.quote(a.replace("{}", p)) for a in exec_cmd))
            res.append(r.out + (r.err + "\n" if r.err else ""))
        return Result("".join(res), "", 0)
    return join(out)


@command("locate", help="Busca rutas por nombre en la base de datos")
def locate(sess, args, stdin):
    if not args:
        raise Fail("locate: no pattern to search for specified")
    pat = args[-1]
    hits = [p for p in sess.vfs.walk("/") if pat in p]
    return Result(join(hits), "", 0 if hits else 1)


@command("which", help="Ruta de un comando")
def which(sess, args, stdin):
    from . import COMMANDS
    out, rc = [], 0
    for a in args:
        if a in COMMANDS:
            out.append(f"/usr/local/bin/{a}" if a in ("kubectl", "kustomize", "helm", "k9s", "stern", "kubectx", "kubens", "promtool", "logcli", "amtool", "golangci-lint")
                       else f"/usr/bin/{a}")
        else:
            rc = 1
    return Result(join(out), "", rc)


@command("whereis", help="Localiza binario/man de un comando")
def whereis(sess, args, stdin):
    from . import COMMANDS
    return join(f"{a}: /usr/bin/{a} /usr/share/man/man1/{a}.1.gz" if a in COMMANDS else f"{a}:" for a in args)


@command("type", help="Indica cómo se interpretaría un comando")
def type_(sess, args, stdin):
    from . import COMMANDS
    al = sess.state.get("aliases", {})
    out = []
    for a in args:
        if a in al:
            out.append(f"{a} is aliased to `{al[a]}'")
        elif a in COMMANDS:
            out.append(f"{a} is /usr/bin/{a}")
        else:
            raise Fail(f"bash: type: {a}: not found")
    return join(out)


@command("file", help="Tipo de fichero")
def file_(sess, args, stdin):
    out = []
    for a in args:
        p = sess.path(a)
        st = sess.vfs.stat(p)
        if not st:
            out.append(f"{a}: cannot open `{a}' (No such file or directory)")
            continue
        if st["is_dir"]:
            out.append(f"{a}: directory")
            continue
        content = sess.vfs.read(p)
        if content.startswith("#!"):
            kind = f"{content.splitlines()[0][2:].strip()} script, ASCII text executable"
        elif content.startswith("\x1f\x8bSIM"):
            kind = "gzip compressed data"
        elif content.startswith("SIMTAR"):
            kind = "POSIX tar archive"
        elif a.endswith((".yaml", ".yml")):
            kind = "ASCII text (YAML)"
        elif a.endswith(".json"):
            kind = "JSON data"
        elif not content:
            kind = "empty"
        else:
            kind = "UTF-8 Unicode text" if any(ord(ch) > 127 for ch in content) else "ASCII text"
        out.append(f"{a}: {kind}")
    return join(out)


@command("stat", help="Metadatos de un fichero")
def stat(sess, args, stdin):
    out = []
    for a in args:
        p = sess.path(a)
        st = sess.vfs.stat(p)
        if not st:
            raise Fail(f"stat: cannot statx '{a}': No such file or directory")
        out += [f"  File: {a}", f"  Size: {st['size']}\tBlocks: {max(8, st['size'] // 512)}\tIO Block: 4096   {'directory' if st['is_dir'] else 'regular file'}",
                f"Access: (0{st['mode'][-3:]}/{_perm(st['mode'], st['is_dir'])})  Uid: ( 1000/{st['owner']})   Gid: ( 1000/{st['grp']})",
                f"Modify: {st['mtime']}"]
    return join(out)


# ------------------------------------------------------------------ manipulación
@command("mkdir", help="Crea directorios", usage="mkdir [-p] dir...")
def mkdir(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"p": ["-p", "--parents"], "v": ["-v"]}, cmd="mkdir")
    if not pos:
        raise Fail("mkdir: missing operand")
    for d in pos:
        sess.vfs.mkdir(sess.path(d), parents=o["p"], owner=sess.file_owner())


@command("rmdir", help="Borra directorios vacíos")
def rmdir(sess, args, stdin):
    for d in args:
        p = sess.path(d)
        if not sess.vfs.isdir(p):
            raise Fail(f"rmdir: failed to remove '{d}': No such file or directory")
        if sess.vfs.listdir(p):
            raise Fail(f"rmdir: failed to remove '{d}': Directory not empty")
        sess.vfs.remove(p, recursive=True, prog="rmdir")


@command("touch", help="Crea/actualiza ficheros")
def touch(sess, args, stdin):
    if not args:
        raise Fail("touch: missing file operand")
    for f in args:
        if f.startswith("-"):
            continue
        p = sess.path(f)
        if not sess.vfs.isdir(posixpath.dirname(p)):
            raise Fail(f"touch: cannot touch '{f}': No such file or directory")
        sess.vfs.touch(p, sess.file_owner())


@command("rm", help="Borra ficheros", usage="rm [-rf] ruta...")
def rm(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"r": ["-r", "-R", "--recursive"], "f": ["-f", "--force"], "v": ["-v"], "i": ["-i"]}, cmd="rm")
    if not pos:
        raise Fail("rm: missing operand")
    out = []
    for f in pos:
        p = sess.path(f)
        if p in ("/", "/home", sess.home, "/etc", "/usr", "/var") and o["r"]:
            raise Fail(f"rm: refusing to remove '{f}' (protección del simulador: ruta crítica)")
        if not sess.vfs.exists(p):
            if o["f"]:
                continue
            raise Fail(f"rm: cannot remove '{f}': No such file or directory")
        sess.vfs.remove(p, recursive=o["r"])
        if o["v"]:
            out.append(f"removed '{f}'")
        from .system import node_disk_after_rm
        node_disk_after_rm(sess, p)
    return join(out)


@command("cp", help="Copia ficheros", usage="cp [-r] origen destino")
def cp(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"r": ["-r", "-R", "-a", "--recursive"], "v": ["-v"], "f": ["-f"], "p": ["-p"]}, cmd="cp")
    if len(pos) < 2:
        raise Fail(f"cp: missing destination file operand after '{pos[0] if pos else ''}'")
    dst = sess.path(pos[-1])
    if len(pos) > 2 and not sess.vfs.isdir(dst):
        raise Fail(f"cp: target '{pos[-1]}' is not a directory")
    for s in pos[:-1]:
        sess.vfs.copy(sess.path(s), dst, recursive=o["r"])


@command("mv", help="Mueve/renombra ficheros")
def mv(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"v": ["-v"], "f": ["-f"], "n": ["-n"]}, cmd="mv")
    if len(pos) < 2:
        raise Fail("mv: missing destination file operand")
    dst = sess.path(pos[-1])
    for s in pos[:-1]:
        sess.vfs.move(sess.path(s), dst)


@command("ln", help="Crea enlaces (simulado como copia para -s)")
def ln(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"s": ["-s"], "f": ["-f"]}, cmd="ln")
    if len(pos) != 2:
        raise Fail("ln: missing file operand")
    src, dst = sess.path(pos[0]), sess.path(pos[1])
    if not sess.vfs.exists(src):
        raise Fail(f"ln: failed to access '{pos[0]}': No such file or directory")
    if sess.vfs.exists(dst) and not o["f"]:
        raise Fail(f"ln: failed to create symbolic link '{pos[1]}': File exists")
    sess.vfs.copy(src, dst, recursive=True, prog="ln")


def _parse_mode(spec, current):
    if re.fullmatch(r"[0-7]{3,4}", spec):
        return spec
    cur = [int(ch) for ch in current[-3:]]
    for clause in spec.split(","):
        m = re.fullmatch(r"([ugoa]*)([+\-=])([rwx]*)", clause)
        if not m:
            raise Fail(f"chmod: invalid mode: '{spec}'")
        who = m.group(1) or "a"
        bits = sum({"r": 4, "w": 2, "x": 1}[ch] for ch in m.group(3))
        targets = [0, 1, 2] if "a" in who else [i for i, ch in enumerate("ugo") if ch in who]
        for t in targets:
            if m.group(2) == "+":
                cur[t] |= bits
            elif m.group(2) == "-":
                cur[t] &= ~bits
            else:
                cur[t] = bits
    return "".join(str(x) for x in cur)


@command("chmod", help="Cambia permisos", usage="chmod 755 fichero | chmod +x fichero")
def chmod(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"R": ["-R"], "v": ["-v"]}, cmd="chmod")
    if len(pos) < 2:
        raise Fail("chmod: missing operand")
    for f in pos[1:]:
        p = sess.path(f)
        st = sess.vfs.stat(p)
        if not st:
            raise Fail(f"chmod: cannot access '{f}': No such file or directory")
        targets = sess.vfs.walk(p) if o["R"] else [p]
        for t in targets:
            sess.vfs.set_attr(t, mode=_parse_mode(pos[0], sess.vfs.stat(t)["mode"]))


@command("chown", "chgrp", help="Cambia propietario/grupo", usage="chown usuario[:grupo] fichero")
def chown(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"R": ["-R"]}, cmd="chown")
    if len(pos) < 2:
        raise Fail("chown: missing operand")
    spec = pos[0]
    known = {sess.username, "root", "www-data", "nobody", "docker", "sudo"} | set(sess.state.get("extra_users", []))
    owner, _, grp = spec.partition(":")
    for name in (owner, grp):
        if name and name not in known:
            raise Fail(f"chown: invalid user: '{spec}'")
    if sess.host["type"] == "workstation" and sess.env.get("__SUDO") != "1" and owner and owner != sess.username:
        raise Fail(f"chown: changing ownership of '{pos[1]}': Operation not permitted (prueba con sudo)")
    for f in pos[1:]:
        p = sess.path(f)
        for t in (sess.vfs.walk(p) if o["R"] else [p]):
            sess.vfs.set_attr(t, owner=owner or None, grp=grp or None)


# ------------------------------------------------------------------ echo / printf / env
@command("echo", help="Imprime texto", usage="echo [-n] [-e] texto")
def echo(sess, args, stdin):
    nl, esc = True, False
    while args and args[0] in ("-n", "-e", "-ne", "-en"):
        if "n" in args[0]:
            nl = False
        if "e" in args[0]:
            esc = True
        args = args[1:]
    text = " ".join(args)
    if esc:
        text = text.encode().decode("unicode_escape")
    return Result(text + ("\n" if nl else ""), "", 0)


@command("printf", help="Imprime con formato")
def printf(sess, args, stdin):
    if not args:
        raise Fail("printf: usage: printf [-v var] format [arguments]")
    fmt = args[0].encode().decode("unicode_escape")
    vals = args[1:]
    conv = []
    for v in vals:
        conv.append(_auto(v))
    try:
        n = len(re.findall(r"%[-0-9.]*[sdfx]", fmt))
        if n and len(conv) > n:
            return Result("".join(fmt % tuple(conv[i:i + n]) for i in range(0, len(conv), n)), "", 0)
        return Result(fmt % tuple(conv) if n else fmt, "", 0)
    except (TypeError, ValueError):
        raise Fail(f"printf: invalid format or arguments: {args[0]}")


@command("env", "printenv", help="Variables de entorno")
def env(sess, args, stdin):
    if sess.host["type"] == "pod":
        from .kubectl import pod_env
        e = pod_env(sess, sess.host)
    else:
        e = {"HOME": sess.home, "USER": sess.username, "SHELL": "/bin/bash", "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
             "LANG": "es_ES.UTF-8", "KUBE_EDITOR": "vi", **sess.env}
        e.pop("OLDPWD", None)
        e = {k: v for k, v in e.items() if not k.startswith("__")}
    if args and not args[0].startswith("-"):
        if args[0] in e:
            return e[args[0]]
        return Result("", "", 1)
    return join(f"{k}={v}" for k, v in sorted(e.items()))


@command("export", help="Exporta variables", usage="export VAR=valor")
def export(sess, args, stdin):
    if not args or args == ["-p"]:
        return join(f'declare -x {k}="{v}"' for k, v in sorted(sess.env.items()) if not k.startswith("__"))
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            if not re.fullmatch(r"[A-Za-z_]\w*", k):
                raise Fail(f"bash: export: `{a}': not a valid identifier")
            sess.env[k] = v
    sess.save()


@command("unset", help="Elimina variables")
def unset(sess, args, stdin):
    for a in args:
        sess.env.pop(a, None)
    sess.save()


@command("alias", help="Define alias", usage="alias k=kubectl")
def alias(sess, args, stdin):
    al = sess.state.setdefault("aliases", {})
    if not args:
        return join(f"alias {k}='{v}'" for k, v in sorted(al.items()))
    out = []
    for a in args:
        if "=" in a:
            k, v = a.split("=", 1)
            al[k] = v
        elif a in al:
            out.append(f"alias {a}='{al[a]}'")
        else:
            raise Fail(f"bash: alias: {a}: not found")
    sess.save()
    return join(out)


@command("unalias", help="Elimina alias")
def unalias(sess, args, stdin):
    al = sess.state.setdefault("aliases", {})
    for a in args:
        if a == "-a":
            al.clear()
        elif a in al:
            del al[a]
        else:
            raise Fail(f"bash: unalias: {a}: not found")
    sess.save()


@command("source", ".", help="Ejecuta un fichero en la shell actual")
def source(sess, args, stdin):
    if not args:
        raise Fail("bash: source: filename argument required")
    from .system import run_script
    return run_script(sess, [sess.path(args[0])] + args[1:], stdin, source=True)


@command("basename", help="Nombre de fichero sin ruta")
def basename(sess, args, stdin):
    if not args:
        raise Fail("basename: missing operand")
    b = posixpath.basename(args[0].rstrip("/"))
    if len(args) > 1 and b.endswith(args[1]):
        b = b[:-len(args[1])]
    return b


@command("dirname", help="Directorio de una ruta")
def dirname(sess, args, stdin):
    if not args:
        raise Fail("dirname: missing operand")
    return posixpath.dirname(args[0].rstrip("/")) or "."


@command("diff", help="Diferencias entre ficheros", usage="diff [-u] a b")
def diff(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"u": ["-u"], "q": ["-q"], "r": ["-r"]}, cmd="diff")
    if len(pos) != 2:
        raise Fail("diff: missing operand")
    a = sess.vfs.read(sess.path(pos[0]), "diff").splitlines()
    b = sess.vfs.read(sess.path(pos[1]), "diff").splitlines()
    if a == b:
        return ""
    if o["q"]:
        return Result(f"Files {pos[0]} and {pos[1]} differ\n", "", 1)
    lines = list(difflib.unified_diff(a, b, pos[0], pos[1], lineterm=""))
    return Result(join(lines), "", 1)


@command("true", help="Devuelve 0")
def true_(sess, args, stdin):
    return ""


@command("false", help="Devuelve 1")
def false_(sess, args, stdin):
    return Result("", "", 1)


@command("test", "[", help="Evalúa condiciones", usage="test -f fichero | [ -z \"$X\" ]")
def test(sess, args, stdin):
    if args and args[-1] == "]":
        args = args[:-1]
    neg = False
    if args and args[0] == "!":
        neg, args = True, args[1:]
    r = False
    if len(args) == 0:
        r = False
    elif len(args) == 1:
        r = bool(args[0])
    elif len(args) == 2:
        op, v = args
        p = sess.path(v) if op in ("-f", "-d", "-e", "-s", "-x", "-r") else None
        r = {"-z": lambda: v == "", "-n": lambda: v != "", "-f": lambda: sess.vfs.isfile(p), "-d": lambda: sess.vfs.isdir(p),
             "-e": lambda: sess.vfs.exists(p), "-s": lambda: sess.vfs.isfile(p) and bool(sess.vfs.read(p)),
             "-x": lambda: sess.vfs.exists(p), "-r": lambda: sess.vfs.exists(p)}.get(op, lambda: False)()
    elif len(args) == 3:
        a, op, b = args
        try:
            r = {"=": a == b, "==": a == b, "!=": a != b}.get(op)
            if r is None:
                ai, bi = int(a), int(b)
                r = {"-eq": ai == bi, "-ne": ai != bi, "-gt": ai > bi, "-ge": ai >= bi, "-lt": ai < bi, "-le": ai <= bi}[op]
        except (ValueError, KeyError):
            raise Fail(f"bash: test: {op}: binary operator expected", 2)
    return Result("", "", 0 if r != neg else 1)


@command("seq", help="Secuencia numérica")
def seq(sess, args, stdin):
    nums = [int(a) for a in args if re.fullmatch(r"-?\d+", a)]
    if len(nums) == 1:
        rng = range(1, nums[0] + 1)
    elif len(nums) == 2:
        rng = range(nums[0], nums[1] + 1)
    elif len(nums) == 3:
        rng = range(nums[0], nums[2] + 1, nums[1])
    else:
        raise Fail("seq: missing operand")
    return join(str(i) for i in rng)


@command("sleep", help="Espera N segundos (simulado: instantáneo)")
def sleep(sess, args, stdin):
    if not args or not re.fullmatch(r"\d+(\.\d+)?[smh]?", args[0]):
        raise Fail("sleep: missing operand")
    return ""


@command("clear", help="Limpia la pantalla")
def clear(sess, args, stdin):
    return Result("\033[2J\033[H", "", 0)


# ------------------------------------------------------------------ hashes / base64
@command("base64", help="Codifica/decodifica base64", usage="base64 [-d] [fichero]")
def base64(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"d": ["-d", "--decode", "-D"], "w0": ["-w0"]}, values={"w": ["-w"]}, cmd="base64")
    data = "".join(t for _, t in read_inputs(sess, pos, stdin, "base64"))
    if o["d"]:
        try:
            return Result(_b64.b64decode(data.strip().encode(), validate=False).decode(errors="replace"), "", 0)
        except Exception:
            raise Fail("base64: invalid input")
    enc = _b64.b64encode(data.encode()).decode()
    if o["w"] == "0" or o["w0"]:
        return enc
    return join(enc[i:i + 76] for i in range(0, len(enc), 76))


def _hashcmd(alg):
    def fn(sess, args, stdin):
        pos = [a for a in args if not a.startswith("-")]
        if "-c" in args:
            out = []
            for _, t in read_inputs(sess, pos, stdin, alg):
                for line in t.splitlines():
                    h, _, f = line.partition("  ")
                    ok = hashlib.new(alg, sess.vfs.read(sess.path(f.strip())).encode()).hexdigest() == h
                    out.append(f"{f.strip()}: {'OK' if ok else 'FAILED'}")
            return join(out)
        return join(f"{hashlib.new(alg, t.encode()).hexdigest()}  {n}" for n, t in read_inputs(sess, pos, stdin, alg + "sum"))
    return fn


command("sha256sum", help="Hash SHA-256", area="Seguridad y utilidades")(_hashcmd("sha256"))
command("md5sum", help="Hash MD5", area="Seguridad y utilidades")(_hashcmd("md5"))
command("sha1sum", help="Hash SHA-1", area="Seguridad y utilidades")(_hashcmd("sha1"))


# ------------------------------------------------------------------ compresión
@command("tar", help="Empaqueta ficheros", usage="tar -czf a.tar.gz dir | tar -xzf a.tar.gz [-C dir] | tar -tzf a.tar.gz")
def tar(sess, args, stdin):
    if args and not args[0].startswith("-") and re.fullmatch(r"[cxtzvfjJ]+", args[0]):
        args = ["-" + args[0]] + args[1:]
    pos, o, _ = parse_flags(args, values={"f": ["-f", "--file"], "C": ["-C"]},
                            bools={"c": ["-c", "--create"], "x": ["-x", "--extract"], "t": ["-t", "--list"], "z": ["-z", "--gzip"],
                                   "v": ["-v"], "j": ["-j"], "J": ["-J"]}, cmd="tar")
    if sum([o["c"], o["x"], o["t"]]) != 1:
        raise Fail("tar: You must specify one of the '-Acdtrux', '--delete' or '--test-label' options")
    if not o["f"]:
        raise Fail("tar: Refusing to read archive contents from terminal (missing -f option?)")
    arch = sess.path(o["f"])
    if o["c"]:
        if not pos:
            raise Fail("tar: Cowardly refusing to create an empty archive")
        entries = {}
        for src in pos:
            base = sess.path(src)
            if not sess.vfs.exists(base):
                raise Fail(f"tar: {src}: Cannot stat: No such file or directory")
            for p in sess.vfs.walk(base) or [base]:
                rel = posixpath.join(src.rstrip("/"), posixpath.relpath(p, base)) if p != base else src
                rel = posixpath.normpath(rel).lstrip("/")
                entries[rel] = None if sess.vfs.isdir(p) else sess.vfs.read(p)
        sess.vfs.write(arch, "SIMTAR" + json.dumps(entries), owner=sess.file_owner())
        return join(entries) if o["v"] else ""
    content = sess.vfs.read(arch, "tar")
    if not content.startswith("SIMTAR"):
        raise Fail("tar: This does not look like a tar archive\ntar: Exiting with failure status due to previous errors", 2)
    entries = json.loads(content[6:])
    if o["t"]:
        return join(entries)
    dest = sess.path(o["C"]) if o["C"] else sess.cwd
    for rel, data in entries.items():
        target = posixpath.join(dest, rel)
        if data is None:
            sess.vfs.mkdir(target, parents=True, owner=sess.file_owner())
        else:
            sess.vfs.write(target, data, owner=sess.file_owner(), make_parents=True)
    return join(entries) if o["v"] else ""


def _compressor(name, ext, decompress=False):
    def fn(sess, args, stdin):
        pos, o, _ = parse_flags(args, bools={"d": ["-d", "--decompress"], "k": ["-k", "--keep"], "c": ["-c", "--stdout"],
                                             "v": ["-v"], "f": ["-f"], "l": ["-l"]}, cmd=name)
        dec = decompress or o["d"]
        if not pos:
            if dec:
                return Result(stdin.replace(f"\x1f\x8bSIM{ext}:", "", 1), "", 0)
            return Result(f"\x1f\x8bSIM{ext}:" + (stdin or ""), "", 0)
        for f in pos:
            p = sess.path(f)
            data = sess.vfs.read(p, name)
            if dec:
                if not f.endswith(ext):
                    raise Fail(f"{name}: {f}: unknown suffix -- ignored")
                sess.vfs.write(p[:-len(ext)], data.replace(f"\x1f\x8bSIM{ext}:", "", 1), owner=sess.file_owner())
            else:
                if o["c"]:
                    return Result(f"\x1f\x8bSIM{ext}:" + data, "", 0)
                sess.vfs.write(p + ext, f"\x1f\x8bSIM{ext}:" + data, owner=sess.file_owner())
            if not o["k"]:
                sess.vfs.remove(p)
        return ""
    return fn


command("gzip", help="Comprime (.gz)")(_compressor("gzip", ".gz"))
command("gunzip", help="Descomprime .gz")(_compressor("gunzip", ".gz", True))
command("bzip2", help="Comprime (.bz2)")(_compressor("bzip2", ".bz2"))
command("xz", help="Comprime (.xz)")(_compressor("xz", ".xz"))


@command("zcat", help="Muestra un .gz sin descomprimir")
def zcat(sess, args, stdin):
    return Result("".join(sess.vfs.read(sess.path(f)).split(":", 1)[-1] for f in args) if args else stdin, "", 0)


@command("zip", help="Crea un .zip", usage="zip -r a.zip dir")
def zip_(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"r": ["-r"], "q": ["-q"]}, cmd="zip")
    if len(pos) < 2:
        raise Fail("zip error: Nothing to do!")
    return tar(sess, ["-czf", pos[0]] + pos[1:], stdin) or f"  adding: {' '.join(pos[1:])} (deflated 61%)"


@command("unzip", help="Extrae un .zip", usage="unzip a.zip [-d dir]")
def unzip(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"d": ["-d"]}, bools={"l": ["-l"], "o": ["-o"], "q": ["-q"]}, cmd="unzip")
    if not pos:
        raise Fail("UnZip 6.00. Usage: unzip [-Z] [-opts[modifiers]] file[.zip] [list] [-x xlist] [-d exdir]")
    a = ["-tzf" if o["l"] else "-xzf", pos[0]] + (["-C", o["d"]] if o["d"] else [])
    return tar(sess, a, stdin)


# ------------------------------------------------------------------ editor
@command("vi", "vim", "nano", "edit", help="Editor de líneas del simulador", usage="vi fichero")
def vi(sess, args, stdin):
    if not args:
        raise Fail("vi: indica un fichero: vi <fichero>")
    p = sess.path(args[-1])
    content = sess.vfs.read(p) if sess.vfs.exists(p) else ""
    new = line_editor(sess, args[-1], content)
    if new is not None:
        sess.vfs.write(p, new, owner=sess.file_owner(), prog="vi")
        return f'"{args[-1]}" {new.count(chr(10))}L, {len(new)}B written'
    return "(sin cambios)"


EDITOR_HELP = """Editor de líneas del simulador (no es vim real):
  p | :p            muestra el fichero numerado
  :N texto          reemplaza la línea N
  :i N texto        inserta antes de la línea N
  :a texto          añade una línea al final
  :d N[-M]          borra la línea N (o rango)
  :s/viejo/nuevo/   sustituye en todo el fichero (regex, global)
  :w  guardar | :wq guardar y salir | :q! salir sin guardar | :h ayuda"""


def line_editor(sess, name, content):
    lines = content.splitlines()
    out = sess.out if hasattr(sess, "out") else print
    print(f'"{name}" {len(lines)}L  — editor de líneas (":h" ayuda, ":wq" guardar y salir)')

    def show():
        for i, l in enumerate(lines, 1):
            print(f"{i:4}  {l}")
    show()
    saved = None
    while True:
        try:
            cmd = sess.readline(":> ")
        except EOFError:
            return saved
        cmd = cmd.rstrip("\n")
        if cmd in (":q!", ":q"):
            if cmd == ":q" and saved is None and "\n".join(lines) + "\n" != content and lines:
                print("E37: No write since last change (añade ! para salir sin guardar)")
                continue
            return saved
        if cmd in (":w", ":wq", ":x", "ZZ"):
            saved = "\n".join(lines) + ("\n" if lines else "")
            if cmd != ":w":
                return saved
            print("guardado")
            continue
        if cmd in ("p", ":p"):
            show()
            continue
        if cmd in (":h", ":help"):
            print(EDITOR_HELP)
            continue
        m = re.match(r"^:(\d+)\s(.*)$", cmd)
        if m:
            n = int(m.group(1))
            if 1 <= n <= len(lines):
                lines[n - 1] = m.group(2)
            else:
                print(f"E16: línea {n} fuera de rango (1-{len(lines)})")
            continue
        m = re.match(r"^:i\s+(\d+)\s(.*)$", cmd)
        if m:
            lines.insert(max(0, int(m.group(1)) - 1), m.group(2))
            continue
        m = re.match(r"^:a\s?(.*)$", cmd)
        if m:
            lines.append(m.group(1))
            continue
        m = re.match(r"^:d\s*(\d+)(?:-(\d+))?$", cmd)
        if m:
            a = int(m.group(1))
            b = int(m.group(2) or a)
            del lines[a - 1:b]
            continue
        m = re.match(r"^:(?:%)?s/((?:[^/\\]|\\.)*)/((?:[^/\\]|\\.)*)/?g?$", cmd)
        if m:
            try:
                lines = [re.sub(m.group(1), m.group(2), l) for l in lines]
            except re.error as e:
                print(f"E486: patrón inválido: {e}")
            continue
        print('comando no reconocido (":h" para ayuda)')
