"""Toolchains: PHP (php, composer, phpunit, phpstan, psalm, phpcs, phpcbf, phpmd), Go (go, gofmt, golangci-lint) y
Node (node, npm, npx, yarn, pnpm, vite, webpack).

Los análisis son heurísticos pero reales sobre el contenido de los ficheros: se detectan errores de sintaxis,
imports/variables sin usar, formato, y los tests unitarios se EVALÚAN traduciendo el subconjunto de PHP/Go usado
por los repos a Python. Así, si cambias el código y rompes un test, el pipeline falla de verdad.
"""
import json
import posixpath
import random
import re
import types

from . import command
from ..util import Fail, Result, parse_flags, sha
from .linux import join

A = "Lenguajes y build"


def find_project(sess, marker, start=None):
    p = start or sess.cwd
    while True:
        if sess.vfs.isfile(posixpath.join(p, marker)):
            return p
        if p in ("/", ""):
            return None
        p = posixpath.dirname(p)


def files_with(sess, root, ext, exclude_dirs=("vendor", "node_modules", "dist", "bin", ".git")):
    out = []
    for p in sess.vfs.walk(root):
        rel = p[len(root) + 1:]
        if any(rel.startswith(d + "/") for d in exclude_dirs):
            continue
        if p.endswith(ext) and sess.vfs.isfile(p):
            out.append(p)
    return sorted(out)


def balance(text, pairs="{}()[]"):
    """Devuelve (línea, mensaje) del primer desequilibrio o None (ignora strings y comentarios)."""
    stack = []
    opens, closes = pairs[0::2], pairs[1::2]
    line, i, n = 1, 0, len(text)
    q = None
    while i < n:
        ch = text[i]
        if ch == "\n":
            line += 1
        if q:
            if ch == "\\":
                i += 2
                continue
            if ch == q:
                q = None
        elif ch in "'\"`":
            q = ch
        elif text.startswith("//", i) or (ch == "#" and not text.startswith("#[", i)):
            j = text.find("\n", i)
            i = n if j < 0 else j
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i)
            line += text[i:j].count("\n") if j > 0 else 0
            i = n if j < 0 else j + 2
            continue
        elif ch in opens:
            stack.append((ch, line))
        elif ch in closes:
            want = opens[closes.index(ch)]
            if not stack or stack[-1][0] != want:
                return line, f"unexpected '{ch}'"
            stack.pop()
        i += 1
    if stack:
        return line, f"unexpected end of file (falta cerrar '{stack[-1][0]}' abierto en la línea {stack[-1][1]})"
    return None


# ====================================================================== GO
GO_BUILTIN_CALLS = {"len", "cap", "make", "new", "append", "copy", "delete", "panic", "recover", "print", "println", "int", "int64", "int32",
                    "float64", "string", "byte", "rune", "uint", "uint64", "bool", "error", "min", "max", "func", "if", "for", "switch", "return"}


def go_sources(sess, root, tests=False):
    fs = files_with(sess, root, ".go")
    return {p: sess.vfs.read(p) for p in fs if tests or not p.endswith("_test.go")}


def go_compile_errors(sess, root, include_tests=False):
    srcs = go_sources(sess, root, include_tests)
    errs = []
    funcs = set()
    types_ = set()
    for p, t in srcs.items():
        funcs |= set(re.findall(r"^func\s+(?:\([^)]*\)\s*)?(\w+)\s*\(", t, re.M))
        types_ |= set(re.findall(r"^type\s+(\w+)\s", t, re.M))
    for p, t in srcs.items():
        rel = posixpath.relpath(p, root)
        if not re.search(r"^package\s+\w+", t, re.M):
            errs.append(f"{rel}:1:1: expected 'package', found 'EOF'")
            continue
        b = balance(t)
        if b:
            errs.append(f"{rel}:{b[0]}:1: syntax error: {b[1]}")
            continue
        imports = []
        m = re.search(r"^import\s*\((.*?)\)", t, re.M | re.S)
        if m:
            imports = re.findall(r'(?:(\w+)\s+)?"([^"]+)"', m.group(1))
        imports += [(a, b_) for a, b_ in re.findall(r'^import\s+(?:(\w+)\s+)?"([^"]+)"', t, re.M)]
        body = re.sub(r"^import\s*\(.*?\)|^import\s+\"[^\"]+\"", "", t, flags=re.M | re.S)
        for alias, path in imports:
            name = alias or path.rsplit("/", 1)[-1]
            if name == "_":
                continue
            if not re.search(rf"\b{re.escape(name)}\.", body):
                ln = t[:t.find(f'"{path}"')].count("\n") + 1
                errs.append(f'{rel}:{ln}:2: "{path}" imported and not used')
        for fm in re.finditer(r"^func\s+(?:\([^)]*\)\s*)?\w+\s*\([^)]*\)[^{]*\{(.*?)^\}", t, re.M | re.S):
            fbody = fm.group(1)
            for vm in re.finditer(r"(?<![\w.])([a-z_]\w*)(?:\s*,\s*([a-z_]\w*))?\s*:=", fbody):
                for v in (vm.group(1), vm.group(2)):
                    if v and v != "_" and len(re.findall(rf"\b{v}\b", fbody)) < 2:
                        ln = t[:fm.start(1) + vm.start()].count("\n") + 1
                        errs.append(f"{rel}:{ln}:2: declared and not used: {v}")
        for cm in re.finditer(r"(?<![\w.])([A-Z]\w*)\s*\(", body):
            name = cm.group(1)
            if name not in funcs and name not in types_ and not re.search(rf"func\s+{name}\b", body):
                ln = t[:t.find(cm.group(0))].count("\n") + 1
                errs.append(f"{rel}:{ln}:9: undefined: {name}")
        for lm in re.finditer(r"^(\s*)(.+)$", t, re.M):
            line = lm.group(2).strip()
            if re.search(r"\b(return|:=|=)\s*$", line) and not line.endswith("{"):
                ln = t[:lm.start()].count("\n") + 1
                errs.append(f"{rel}:{ln}:1: syntax error: unexpected newline, expected expression")
    return sorted(set(errs))


def gofmt_bad(sess, root, paths=None):
    bad = []
    for p, t in go_sources(sess, root, True).items():
        if paths and p not in paths:
            continue
        for line in t.splitlines():
            if re.match(r"^ +\S", line) or line != line.rstrip() or re.search(r"\)\{|\bif\b.*\S\{$|\bfor\b.*\S\{$", line) or re.search(r"\w,\w", line.split("//")[0]) and '"' not in line:
                bad.append(p)
                break
    return bad


def gofmt_fix(text):
    out = []
    for line in text.splitlines():
        m = re.match(r"^( +)(\S.*)$", line)
        if m:
            line = "\t" * max(1, len(m.group(1)) // 4) + m.group(2)
        line = line.rstrip()
        line = re.sub(r"\)\{$", ") {", line)
        line = re.sub(r"(\S)\{$", r"\1 {", line) if re.match(r"^\s*(if|for|func|switch|else)\b", line) else line
        if '"' not in line:
            code, _, com = line.partition("//")
            code = re.sub(r"(\w),(\w)", r"\1, \2", code)
            line = code + ("//" + com if _ else "")
        out.append(line)
    return "\n".join(out) + "\n"


def go_vet(sess, root):
    issues = []
    for p, t in go_sources(sess, root, True).items():
        rel = posixpath.relpath(p, root)
        for m in re.finditer(r"\b(\w+)\.(Printf|Errorf|Fatalf|Sprintf|Logf)\(\s*\"((?:[^\"\\]|\\.)*)\"([^)\n]*)\)", t):
            verbs = len(re.findall(r"%[-+# 0]*\d*(?:\.\d+)?[vdsfqxXtTpeEgGcbou]", m.group(3)))
            args = len([a for a in re.split(r",(?![^(]*\))", m.group(4)) if a.strip()])
            if verbs != args:
                ln = t[:m.start()].count("\n") + 1
                issues.append(f"{rel}:{ln}:3: {m.group(1)}.{m.group(2)} format %{'d' if verbs else 'v'} reads arg #{verbs}, but call has {args} arg{'s' if args != 1 else ''}"
                              if verbs > args else f"{rel}:{ln}:3: {m.group(1)}.{m.group(2)} call has arguments but no formatting directives" if verbs == 0 else
                              f"{rel}:{ln}:3: {m.group(1)}.{m.group(2)} call needs {verbs} args but has {args} args")
        for m in re.finditer(r"\bslog\.(Info|Error|Warn|Debug)\(\s*\"[^\"]*\"((?:,\s*[^,)]+)*)\)", t):
            kv = [a for a in m.group(2).split(",") if a.strip()]
            if len(kv) % 2:
                ln = t[:m.start()].count("\n") + 1
                issues.append(f"{rel}:{ln}:3: call to slog.{m.group(1)} missing a final value")
    return issues


# ---------- traductor Go -> Python (subconjunto)
def _go_struct_fields(srcs):
    out = {}
    for t in srcs.values():
        for m in re.finditer(r"type\s+(\w+)\s+struct\s*\{(.*?)\}", t, re.S):
            fields = [l.strip().split()[0] for l in m.group(2).splitlines() if l.strip() and not l.strip().startswith("//")]
            out[m.group(1)] = fields
    return out


def _go_expr(e, structs):
    e = e.strip()
    for name, fields in structs.items():
        e = re.sub(rf"\[\]{name}\{{", "[", e)
    e = re.sub(r"\[\](\w+)\{", "[", e)
    e = e.replace("&&", " and ").replace("||", " or ")
    e = re.sub(r"!(?!=)", " not ", e)
    e = re.sub(r"\bnil\b", "None", e)
    e = re.sub(r"\btrue\b", "True", e)
    e = re.sub(r"\bfalse\b", "False", e)
    e = re.sub(r"\b(int64|int|int32|uint64)\(", "_int(", e)
    e = re.sub(r"\bfloat64\(", "float(", e)
    e = re.sub(r"(?<![/])/(?![/=])", "//", e)
    return e


def go_to_python(srcs):
    structs = _go_struct_fields(srcs)
    py = ["import math", "def _int(x): return int(x)", "def _mk(name, *vals):", "    return __import__('types').SimpleNamespace(**dict(zip(_S[name], vals)))", f"_S = {structs!r}"]
    for t in srcs.values():
        for fm in re.finditer(r"^func\s+(\w+)\s*\(([^)]*)\)\s*[^{]*\{\n(.*?)^\}", t, re.M | re.S):
            name, params, body = fm.groups()
            pnames = []
            for part in params.split(","):
                part = part.strip()
                if part:
                    pnames.append(part.split()[0])
            try:
                py += _go_func(name, pnames, body, structs)
            except (ValueError, SyntaxError):
                continue  # función fuera del subconjunto soportado (p.ej. main con closures)
    return "\n".join(py)


def _go_func(name, pnames, body, structs):
    if True:
        if True:
            lines = [f"def {name}({', '.join(pnames)}):"]
            depth = 1
            for raw in body.splitlines():
                s = raw.strip()
                if not s or s.startswith("//"):
                    continue
                s = s.split("//")[0].strip()
                if s == "}":
                    depth -= 1
                    continue
                m = re.fullmatch(r"\}\s*else\s+if\s+(.+)\{", s)
                if m:
                    lines.append("    " * (depth - 1) + f"elif {_go_expr(m.group(1), structs)}:")
                    continue
                if re.fullmatch(r"\}\s*else\s*\{", s):
                    lines.append("    " * (depth - 1) + "else:")
                    continue
                ind = "    " * depth
                m = re.fullmatch(r"if\s+(.+)\{", s)
                if m:
                    lines.append(ind + f"if {_go_expr(m.group(1), structs)}:")
                    depth += 1
                    continue
                m = re.fullmatch(r"for\s+(?:_|\w+)\s*,\s*(\w+)\s*:=\s*range\s+(.+)\{", s)
                if m:
                    lines.append(ind + f"for {m.group(1)} in {_go_expr(m.group(2), structs)}:")
                    depth += 1
                    continue
                m = re.fullmatch(r"for\s+(\w+)\s*:=\s*(.+?);\s*\1\s*(<=|<)\s*(.+?);\s*\1\+\+\s*\{", s)
                if m:
                    end = _go_expr(m.group(4), structs) + (" + 1" if m.group(3) == "<=" else "")
                    lines.append(ind + f"for {m.group(1)} in range({_go_expr(m.group(2), structs)}, {end}):")
                    depth += 1
                    continue
                m = re.fullmatch(r"var\s+(\w+)\s+\w+", s)
                if m:
                    lines.append(ind + f"{m.group(1)} = 0")
                    continue
                m = re.fullmatch(r"(\w+)(\+\+|--)", s)
                if m:
                    lines.append(ind + f"{m.group(1)} {'+' if m.group(2) == '++' else '-'}= 1")
                    continue
                m = re.fullmatch(r"([\w.]+)\s*(:=|=|\+=|-=|\*=|/=)\s*(.+)", s)
                if m:
                    op = {":=": "=", "/=": "//="}.get(m.group(2), m.group(2))
                    lines.append(ind + f"{m.group(1)} {op} {_go_expr(m.group(3), structs)}")
                    continue
                m = re.fullmatch(r"return\s*(.*)", s)
                if m:
                    lines.append(ind + f"return {_go_expr(m.group(1), structs) if m.group(1) else 'None'}")
                    continue
                raise ValueError(f"no traducible: {s}")
            if len(lines) == 1:
                lines.append("    pass")
            compile("\n".join(lines), name, "exec")
            return lines


def _go_literal(s, structs):
    """[]Item{{"A", 1250, 2}} -> lista de objetos; map[..]..{k: v} -> dict; números/strings."""
    s = s.strip()
    m = re.fullmatch(r"\[\](\w+)\{(.*)\}", s, re.S)
    if m:
        typ, inner = m.groups()
        items = re.findall(r"\{([^{}]*)\}", inner)
        return [types.SimpleNamespace(**dict(zip(structs.get(typ, []), [_go_literal(x, structs) for x in _split_top(it)]))) for it in items]
    m = re.fullmatch(r"map\[\w+\]\w+\{(.*)\}", s, re.S)
    if m:
        out = {}
        for kv in _split_top(m.group(1)):
            if ":" in kv:
                k, v = kv.split(":", 1)
                out[_go_literal(k, structs)] = _go_literal(v, structs)
        return out
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d*", s):
        return float(s)
    if s.startswith('"') and s.endswith('"'):
        return s[1:-1]
    raise ValueError(s)


def _split_top(s):
    out, depth, buf, q = [], 0, [], None
    for ch in s:
        if q:
            buf.append(ch)
            if ch == q:
                q = None
            continue
        if ch in "\"'":
            q = ch
        elif ch in "{[(":
            depth += 1
        elif ch in "}])":
            depth -= 1
        elif ch == "," and depth == 0:
            if "".join(buf).strip():
                out.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    if "".join(buf).strip():
        out.append("".join(buf).strip())
    return out


def go_run_tests(sess, root, verbose=False, run_filter=None):
    """Devuelve (ok, lineas_salida)."""
    srcs = go_sources(sess, root, True)
    prod = {p: t for p, t in srcs.items() if not p.endswith("_test.go")}
    structs = _go_struct_fields(srcs)
    ns = {}
    evaluable = True
    try:
        exec(go_to_python(prod), ns)
    except Exception:
        evaluable = False
    out, ok = [], True
    for p, t in srcs.items():
        if not p.endswith("_test.go"):
            continue
        rel = posixpath.basename(p)
        for tm in re.finditer(r"^func\s+(Test\w+)\s*\(t \*testing\.T\)\s*\{\n(.*?)^\}", t, re.M | re.S):
            tname, body = tm.groups()
            if run_filter and not re.search(run_filter, tname):
                continue
            fails = []
            if evaluable:
                try:
                    cm = re.search(r"(\w+)\s*:=\s*(map\[\w+\]\w+\{.*?\})\n", body, re.S)
                    if cm:
                        cases = _go_literal(cm.group(2), structs)
                        call = re.search(r"(\w+)\((\w+)\)", body[cm.end():])
                        fn = call.group(1)
                        fmt = re.search(r'Errorf\("([^"]*)"', body)
                        for k, want in cases.items():
                            got = ns[fn](k)
                            if got != want:
                                ln = t[:tm.start(2)].count("\n") + body[:body.find("Errorf")].count("\n") + 1
                                msg = (fmt.group(1).replace("%d", "{}", 3).format(k, got, want)) if fmt else f"{fn}({k}) = {got}, want {want}"
                                fails.append(f"    {rel}:{ln}: {msg}")
                    else:
                        gm = re.search(r"got\s*:=\s*(\w+)\((.*)\)\n", body)
                        wm = re.search(r"if\s+got\s*!=\s*(.+?)\s*\{", body)
                        if gm and wm:
                            args = [_go_literal(a, structs) for a in _split_top(gm.group(2))]
                            got = ns[gm.group(1)](*args)
                            want = _go_literal(wm.group(1), structs)
                            if got != want:
                                fmt = re.search(r'(?:Fatalf|Errorf)\("([^"]*)"', body)
                                ln = t[:tm.start(2)].count("\n") + body[:body.find("got !=")].count("\n") + 2
                                msg = fmt.group(1).replace("%d", "{}").format(got) if fmt else f"got {got}, want {want}"
                                fails.append(f"    {rel}:{ln}: {msg}")
                except Exception:
                    pass
            if fails:
                ok = False
                out.append(f"--- FAIL: {tname} (0.00s)")
                out += fails
            elif verbose:
                out += [f"=== RUN   {tname}", f"--- PASS: {tname} (0.00s)"]
    return ok, out


def _go_module(sess, root):
    m = re.search(r"^module\s+(\S+)", sess.vfs.read(posixpath.join(root, "go.mod")), re.M)
    return m.group(1) if m else "main"


def _go_root(sess):
    root = find_project(sess, "go.mod")
    if not root:
        raise Fail("go: go.mod file not found in current directory or any parent directory; see 'go help modules'", 1)
    return root


@command("go", help="Toolchain de Go (build, test, vet, mod, run, version)", usage="go test ./... -race -cover | go build ./... | go vet ./... | go mod tidy", area=A)
def go(sess, args, stdin):
    if not args:
        return "Go is a tool for managing Go source code.\n\nUsage:\n\n\tgo <command> [arguments]\n\nThe commands are: build, test, vet, run, mod, fmt, version, env"
    sub = args[0]
    if sub == "version":
        return "go version go1.22.4 linux/amd64"
    if sub == "env":
        return 'GOARCH="amd64"\nGOOS="linux"\nGOPATH="/home/' + sess.username + '/go"\nGOVERSION="go1.22.4"\nCGO_ENABLED="1"'
    root = _go_root(sess)
    mod = _go_module(sess, root)
    if sub in ("build", "install"):
        pos, o, _ = parse_flags(args[1:], values={"o": ["-o"], "ldflags": ["-ldflags"], "tags": ["-tags"]}, bools={"v": ["-v"], "race": ["-race"]}, cmd="go build")
        errs = go_compile_errors(sess, root)
        if errs:
            return Result("", f"# {mod}\n" + join(errs[:10]) + ("\ntoo many errors" if len(errs) > 10 else ""), 1)
        if o["o"]:
            sess.vfs.write(sess.path(o["o"]), f"\x7fELF (binario Go simulado de {mod})\n", owner=sess.file_owner(), make_parents=True)
            sess.vfs.set_attr(sess.path(o["o"]), mode="755")
        return ""
    if sub == "vet":
        errs = go_compile_errors(sess, root, True)
        if errs:
            return Result("", f"# {mod}\n" + join(errs), 1)
        issues = go_vet(sess, root)
        if issues:
            return Result("", f"# {mod}\n" + join(issues), 1)
        return ""
    if sub == "test":
        pos, o, _ = parse_flags(args[1:], values={"run": ["-run"], "count": ["-count"], "coverprofile": ["-coverprofile"], "timeout": ["-timeout"]},
                                bools={"v": ["-v"], "race": ["-race"], "cover": ["-cover"], "short": ["-short"]}, cmd="go test")
        errs = go_compile_errors(sess, root, True)
        if errs:
            return Result(f"FAIL\t{mod} [build failed]\nFAIL\n", f"# {mod}\n" + join(errs), 1)
        issues = go_vet(sess, root)
        if issues:
            return Result(f"FAIL\t{mod} [build failed]\nFAIL\n", f"# {mod}\n" + join(issues), 1)
        ok, lines = go_run_tests(sess, root, o["v"], o["run"])
        cov = f"\tcoverage: {random.uniform(70, 88):.1f}% of statements" if o["cover"] or o["coverprofile"] else ""
        if ok:
            return join(lines + ([f"PASS"] if o["v"] else []) + [f"ok  \t{mod}\t{random.uniform(0.002, 0.03) + (0.9 if o['race'] else 0):.3f}s{cov}"])
        return Result(join(lines + ["FAIL", f"FAIL\t{mod}\t0.004s", "FAIL"]), "", 1)
    if sub == "run":
        errs = go_compile_errors(sess, root)
        if errs:
            return Result("", f"# {mod}\n" + join(errs), 1)
        if not sess.env.get("AMQP_URL"):
            return Result("", f'time={__import__("simulador.util", fromlist=["now_iso"]).now_iso()} level=ERROR msg="config error" err="required key AMQP_URL missing value"\nexit status 1', 1)
        return 'level=INFO msg=listening addr=:8080\n(simulador: el servidor no se queda en primer plano)'
    if sub == "mod":
        act = args[1] if len(args) > 1 else ""
        if act in ("tidy", "download", "verify", "vendor"):
            gomod = sess.vfs.read(posixpath.join(root, "go.mod"))
            if act == "verify":
                return "all modules verified"
            if act == "tidy":
                srcs = go_sources(sess, root, True)
                used = set()
                for t in srcs.values():
                    used |= set(re.findall(r'"((?:github\.com|go\.mongodb\.org|golang\.org)/[^"]+)"', t))
                return Result("", "go: finding module for package ...\n(simulador: go.mod ordenado)" if used else "", 0)
            return ""
        if act == "init":
            return Result("", f"go: creating new go.mod: module {args[2] if len(args) > 2 else 'example'}", 0)
        raise Fail(f"go mod {act}: unknown command\nRun 'go help mod' for usage.", 2)
    if sub == "fmt":
        bad = gofmt_bad(sess, root)
        for p in bad:
            sess.vfs.write(p, gofmt_fix(sess.vfs.read(p)), owner=sess.file_owner())
        return join(posixpath.relpath(p, root) for p in bad)
    if sub == "generate" or sub == "clean":
        return ""
    raise Fail(f"go {sub}: unknown command\nRun 'go help' for usage.", 2)


@command("gofmt", help="Formateador de Go", usage="gofmt -l . | gofmt -w file.go | gofmt -d file.go", area=A)
def gofmt(sess, args, stdin):
    pos, o, _ = parse_flags(args, bools={"l": ["-l"], "w": ["-w"], "d": ["-d"], "s": ["-s"]}, cmd="gofmt")
    root = find_project(sess, "go.mod") or sess.cwd
    targets = []
    for p in pos or ["."]:
        ap = sess.path(p)
        if sess.vfs.isdir(ap):
            targets += files_with(sess, ap, ".go")
        elif sess.vfs.isfile(ap):
            targets.append(ap)
        else:
            raise Fail(f"stat {p}: no such file or directory", 2)
    bad = [p for p in gofmt_bad(sess, root if all(t.startswith(root) for t in targets) else sess.cwd) if p in targets] if targets else []
    bad = [p for p in targets if p in gofmt_bad(sess, posixpath.dirname(p))] if not bad else bad
    for p in targets:
        b = balance(sess.vfs.read(p))
        if b:
            return Result("", f"{posixpath.relpath(p, sess.cwd)}:{b[0]}:1: {b[1]}", 2)
    if o["w"]:
        for p in bad:
            sess.vfs.write(p, gofmt_fix(sess.vfs.read(p)), owner=sess.file_owner())
        return join(posixpath.relpath(p, sess.cwd) for p in bad) if o["l"] else ""
    if o["l"]:
        return join(posixpath.relpath(p, sess.cwd) for p in bad)
    if o["d"]:
        import difflib
        out = []
        for p in bad:
            a = sess.vfs.read(p)
            out += list(difflib.unified_diff(a.splitlines(), gofmt_fix(a).splitlines(), f"{p}.orig", p, lineterm=""))
        return join(out)
    return join(gofmt_fix(sess.vfs.read(p)) for p in targets)


@command("golangci-lint", help="Linter agregado de Go", usage="golangci-lint run ./...", area=A)
def golangci_lint(sess, args, stdin):
    if args and args[0] in ("--version", "version"):
        return "golangci-lint has version 1.59.1 built with go1.22.4"
    if not args or args[0] != "run":
        raise Fail("Usage:\n  golangci-lint run [flags]")
    root = _go_root(sess)
    issues = []
    errs = go_compile_errors(sess, root, True)
    if errs:
        return Result(join(f"{e} (typecheck)" for e in errs), "", 1)
    for p in gofmt_bad(sess, root):
        issues.append(f"{posixpath.relpath(p, root)}:1: File is not `gofmt`-ed with `-s` (gofmt)")
    for v in go_vet(sess, root):
        issues.append(v + " (govet)")
    for p, t in go_sources(sess, root).items():
        rel = posixpath.relpath(p, root)
        for m in re.finditer(r"^\s*(\w+\.(?:Close|Write|Publish|Ack|Nack))\(.*\)\s*$", t, re.M):
            ln = t[:m.start()].count("\n") + 1
            issues.append(f"{rel}:{ln}:2: Error return value of `{m.group(1)}` is not checked (errcheck)")
        for m in re.finditer(r"fmt\.Println\(", t):
            ln = t[:m.start()].count("\n") + 1
            issues.append(f"{rel}:{ln}:2: use of `fmt.Println` forbidden by pattern `^(fmt\\.Print(|f|ln)|print|println)$` (forbidigo)")
    if issues:
        return Result(join(issues), "", 1)
    return ""


# ====================================================================== PHP
def _php_root(sess):
    root = find_project(sess, "composer.json")
    if not root:
        raise Fail("Composer could not find a composer.json file in " + sess.cwd, 1)
    return root


def php_lint(text, rel):
    b = balance(text)
    if not text.lstrip().startswith("<?php"):
        return None
    if b:
        return f"PHP Parse error:  syntax error, {b[1]} in {rel} on line {b[0]}"
    lines = text.splitlines()
    code_lines = [(i + 1, l) for i, l in enumerate(lines)]
    in_comment = False
    prev = None
    for ln, l in code_lines:
        s = l.strip()
        if s.startswith("/*") or s.startswith("/**"):
            in_comment = not s.endswith("*/")
            continue
        if in_comment:
            if s.endswith("*/"):
                in_comment = False
            continue
        if not s or s.startswith("//") or s.startswith("*") or s.startswith("#"):
            continue
        if prev:
            pln, ps = prev
            if re.search(r"(\)|\w|'|\"|\])$", ps) and not re.match(r"^(public|private|protected|final|abstract|class|function|namespace|use|declare|if|else|foreach|for|while|return\s*$)", ps) \
                    and not ps.endswith(("{", "}", ";", ",", "(", "[", ":", ".", "=>", "?", "&&", "||", "+", "-", "*", "/")) \
                    and re.match(r"^(\$|return\b|\}|echo\b|if\b|foreach\b|throw\b)", s) and not re.match(r"^(public|private|protected|function|final|class)\b", ps) \
                    and not re.search(r"\)\s*:\s*\??\w+$", ps) and not ps.startswith("<?php") and not re.match(r"^(\w+\s+)*function\b", ps):
                if s.startswith("$"):
                    what = 'variable "' + re.match(r"\$\w+", s).group(0) + '"'
                else:
                    what = 'token "' + s.split()[0] + '"'
                return f"PHP Parse error:  syntax error, unexpected {what} in {rel} on line {ln}"
        prev = (ln, s)
    return None


def _php_value(s):
    """Convierte un literal PHP (arrays, números, strings) a Python."""
    s = s.strip()
    out, i = [], 0
    s2 = s.replace("=>", ":")

    def parse(i):
        while s2[i].isspace():
            i += 1
        ch = s2[i]
        if ch == "[":
            i += 1
            items, keys, is_dict = [], [], False
            while True:
                while s2[i].isspace():
                    i += 1
                if s2[i] == "]":
                    return (dict(zip(keys, items)) if is_dict else items), i + 1
                v, i = parse(i)
                while s2[i].isspace():
                    i += 1
                if s2[i] == ":":
                    is_dict = True
                    v2, i = parse(i + 1)
                    keys.append(v)
                    items.append(v2)
                else:
                    items.append(v)
                while s2[i].isspace():
                    i += 1
                if s2[i] == ",":
                    i += 1
        if ch in "'\"":
            j = s2.index(ch, i + 1)
            return s2[i + 1:j], j + 1
        m = re.match(r"-?\d+(\.\d+)?", s2[i:])
        if m:
            return (float(m.group(0)) if m.group(1) else int(m.group(0))), i + m.end()
        m = re.match(r"(true|false|null)", s2[i:])
        if m:
            return {"true": True, "false": False, "null": None}[m.group(1)], i + m.end()
        raise ValueError(s2[i:i + 20])
    v, _ = parse(0)
    return v


def _php_expr(e):
    e = e.strip()
    e = re.sub(r"\(float\)\s*", "float", e)
    e = re.sub(r"\(int\)\s*", "int", e)
    e = re.sub(r"\$this->(\w+)\(", r"self.\1(", e)
    e = re.sub(r"\$this->(\w+)", r"self.\1", e)
    e = re.sub(r"\$(\w+)", r"\1", e)
    e = e.replace("&&", " and ").replace("||", " or ").replace("===", "==").replace("!==", "!=")
    e = re.sub(r"!(?!=)", " not ", e)
    e = re.sub(r"\bnull\b", "None", e)
    e = re.sub(r"\btrue\b", "True", e)
    e = re.sub(r"\bfalse\b", "False", e)
    e = re.sub(r"(\w+)\s*\?\?\s*([\w.]+)", r"(\1 if \1 is not None else \2)", e)
    e = re.sub(r"\s\.\s", " + ", e)
    e = re.sub(r"\bcount\(", "len(", e)
    e = re.sub(r"\bmax\(", "max(", e)
    return e


def php_class_to_python(text):
    m = re.search(r"class\s+(\w+)[^{]*\{(.*)\}\s*$", text, re.S)
    if not m:
        raise ValueError("sin clase")
    cname, body = m.groups()
    py = [f"class {cname}:"]
    for fm in re.finditer(r"(?:public|private|protected)\s+function\s+(\w+)\s*\(([^)]*)\)\s*(?::\s*\??[\w|]+)?\s*\{(.*?)\n    \}", body, re.S):
        name, params, fbody = fm.groups()
        pnames, init = [], []
        for part in [p.strip() for p in params.split(",") if p.strip()]:
            pm = re.match(r"(?:(?:private|public|protected|readonly)\s+)*(?:\??[\w\\|]+\s+)?\$(\w+)(?:\s*=\s*(.+))?", part)
            if not pm:
                raise ValueError(part)
            default = pm.group(2)
            pnames.append(pm.group(1) + (f"={_php_expr(default)}" if default else ""))
            if name == "__construct" and re.match(r"(private|public|protected)", part):
                init.append(f"self.{pm.group(1)} = {pm.group(1)}")
        pyname = "__init__" if name == "__construct" else name
        lines = [f"    def {pyname}(self{', ' if pnames else ''}{', '.join(pnames)}):"] + [f"        {x}" for x in init]
        depth = 2
        for raw in fbody.splitlines():
            s = raw.strip()
            if not s or s.startswith("//") or s.startswith("*") or s.startswith("/*"):
                continue
            if s == "}":
                depth -= 1
                continue
            ind = "    " * depth
            m2 = re.fullmatch(r"foreach\s*\(\s*(.+?)\s+as\s+(?:\$(\w+)\s*=>\s*)?\$(\w+)\s*\)\s*\{", s)
            if m2:
                if m2.group(2):
                    lines.append(ind + f"for {m2.group(2)}, {m2.group(3)} in ({_php_expr(m2.group(1))}).items():")
                else:
                    lines.append(ind + f"for {m2.group(3)} in {_php_expr(m2.group(1))}:")
                depth += 1
                continue
            m2 = re.fullmatch(r"if\s*\((.+)\)\s*\{", s)
            if m2:
                lines.append(ind + f"if {_php_expr(m2.group(1))}:")
                depth += 1
                continue
            m2 = re.fullmatch(r"\}\s*else\s*\{", s)
            if m2:
                lines.append("    " * (depth - 1) + "else:")
                continue
            m2 = re.fullmatch(r"\}\s*elseif\s*\((.+)\)\s*\{", s)
            if m2:
                lines.append("    " * (depth - 1) + f"elif {_php_expr(m2.group(1))}:")
                continue
            s = s.rstrip(";")
            m2 = re.fullmatch(r"return\s*(.*)", s)
            if m2:
                lines.append(ind + f"return {_php_expr(m2.group(1)) or 'None'}")
                continue
            m2 = re.fullmatch(r"\$(\w+)\s*(=|\+=|-=|\*=|/=|\.=)\s*(.+)", s)
            if m2:
                op = "+=" if m2.group(2) == ".=" else m2.group(2)
                lines.append(ind + f"{m2.group(1)} {op} {_php_expr(m2.group(3))}")
                continue
            m2 = re.fullmatch(r"throw\s+new\s+\\?(\w+)\((.*)\)", s)
            if m2:
                lines.append(ind + f"raise Exception({_php_expr(m2.group(2)) or repr(m2.group(1))})")
                continue
            raise ValueError(f"no traducible: {s}")
        if len(lines) == 1 + len(init):
            lines.append("        pass")
        py += lines
    return cname, "\n".join(py)


def _php_round(x, p=0):
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(1).scaleb(-p)
    return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP))


def php_run_tests(sess, root, filt=None):
    """Devuelve (ok, nº tests, nº assertions, fallos[(test, msg, file, line)])."""
    classes = {}
    for p in files_with(sess, posixpath.join(root, "src"), ".php") if sess.vfs.isdir(posixpath.join(root, "src")) else []:
        try:
            cname, py = php_class_to_python(sess.vfs.read(p))
            ns = {"round": _php_round}
            exec(py, ns)
            classes[cname] = ns[cname]
        except Exception:
            continue
    tests_dir = posixpath.join(root, "tests")
    total = asserts = 0
    fails = []
    for p in files_with(sess, tests_dir, "Test.php") if sess.vfs.isdir(tests_dir) else []:
        t = sess.vfs.read(p)
        cls = re.search(r"class\s+(\w+)", t)
        for tm in re.finditer(r"public\s+function\s+(test\w+)\s*\(\)\s*:\s*void\s*\{(.*?)\n    \}", t, re.S):
            tname, body = tm.groups()
            if filt and not re.search(filt, tname):
                continue
            total += 1
            objs = {}
            for om in re.finditer(r"\$(\w+)\s*=\s*new\s+(\w+)\((.*?)\);", body):
                if om.group(2) in classes:
                    try:
                        args = [_php_value(a) for a in _split_top(om.group(3))]
                        objs[om.group(1)] = classes[om.group(2)](*args)
                    except Exception:
                        pass
            for am in re.finditer(r"\$this->(assertEquals|assertSame|assertTrue|assertFalse|assertCount)\((.*)\);", body):
                asserts += 1
                kind, inner = am.groups()
                parts = _split_top(inner)
                try:
                    def ev(x):
                        cm = re.fullmatch(r"\$(\w+)->(\w+)\((.*)\)", x.strip(), re.S)
                        if cm and cm.group(1) in objs:
                            return getattr(objs[cm.group(1)], cm.group(2))(*[_php_value(a) for a in _split_top(cm.group(3))])
                        return _php_value(x)
                    if kind in ("assertEquals", "assertSame"):
                        exp, got = ev(parts[0]), ev(parts[1])
                        same = abs(exp - got) < 1e-9 if isinstance(exp, (int, float)) and isinstance(got, (int, float)) else exp == got
                        if not same:
                            ln = t[:tm.start(2)].count("\n") + body[:am.start()].count("\n") + 1
                            def ff(v):
                                return f"{v:.1f}" if isinstance(v, float) and v.is_integer() else repr(v)
                            fails.append((f"{cls.group(1) if cls else 'Test'}::{tname}", f"Failed asserting that {ff(got)} matches expected {ff(exp)}.", p, ln))
                            break
                except Exception:
                    continue
    return not fails, total, asserts, fails


def _need_vendor(sess, root, tool):
    if not sess.vfs.isfile(posixpath.join(root, "vendor/bin", tool)):
        raise Fail(f"bash: vendor/bin/{tool}: No such file or directory (ejecuta 'composer install')", 127)


@command("php", help="Intérprete PHP (php -l, -v, -m, -r, artisan)", usage="php -l src/Services/PriceCalculator.php | php -v | php artisan migrate:status", area=A)
def php(sess, args, stdin):
    if not args or args[0] in ("-v", "--version"):
        return "PHP 8.3.6 (cli) (built: Apr 11 2024 20:23:38) (NTS)\nCopyright (c) The PHP Group\nZend Engine v4.3.6, Copyright (c) Zend Technologies\n    with Zend OPcache v8.3.6, Copyright (c), by Zend Technologies"
    if args[0] == "-m":
        return "[PHP Modules]\nCore\nctype\ncurl\ndate\njson\nmbstring\nopenssl\npcntl\npdo_mysql\nredis\nzip\n\n[Zend Modules]\nZend OPcache"
    if args[0] == "-i":
        return "phpinfo()\nPHP Version => 8.3.6\nmemory_limit => 256M\nmax_execution_time => 0\nopcache.enable => On"
    if args[0] == "-l":
        out, rc = [], 0
        for f in args[1:]:
            p = sess.path(f)
            text = sess.vfs.read(p, "php")
            err = php_lint(text, f)
            if err:
                out.append(err + f"\nErrors parsing {f}")
                rc = 255
            else:
                out.append(f"No syntax errors detected in {f}")
        return Result(join(out), "", rc)
    if args[0] == "-r":
        code = args[1] if len(args) > 1 else ""
        m = re.fullmatch(r"\s*echo\s+(.+?);?\s*", code)
        if m:
            try:
                v = _php_value(m.group(1))
                return str(v)
            except Exception:
                inner = m.group(1).strip()
                if inner.startswith("getenv("):
                    return sess.env.get(inner[8:-2], "")
                if inner.startswith("PHP_VERSION"):
                    return "8.3.6"
        return "(simulador) php -r sólo soporta 'echo <literal>;'"
    if args[0] == "artisan":
        return artisan(sess, args[1:])
    if args[0].endswith(".php"):
        p = sess.path(args[0])
        err = php_lint(sess.vfs.read(p, "php"), args[0])
        if err:
            return Result("", err, 255)
        return ""
    raise Fail(f"Could not open input file: {args[0]}", 1)


def artisan(sess, args):
    h = sess.host
    sub = args[0] if args else "list"
    if sub in ("--version", "-V"):
        return "Laravel Framework 11.9.2"
    if sub == "list":
        return "Laravel Framework 11.9.2\n\nAvailable commands:\n  about\n  migrate\n  migrate:status\n  config:cache\n  cache:clear\n  queue:work\n  route:list"
    if h["type"] != "pod":
        raise Fail("(simulador) artisan necesita la conexión a BD del entorno: ejecútalo dentro del pod: kubectl -n backend exec -it deploy/php-api -- php artisan migrate:status")
    from .kubectl import pod_env
    env = pod_env(sess, h)
    if sub == "about":
        return f"  Environment ...................................................... {env.get('APP_ENV', 'production')}\n  Debug Mode ....................................................... OFF\n  Database ......................................................... mysql ({env.get('DB_HOST', '')})\n  Cache ............................................................ redis"
    if sub in ("migrate:status", "migrate"):
        from .mysql import open_db
        missing = [k for k in ("DB_HOST", "DB_DATABASE", "DB_USERNAME", "DB_PASSWORD") if not env.get(k)]
        if missing:
            raise Fail(f"  Illuminate\\Database\\QueryException \n\n  SQLSTATE[HY000] [2002] php_network_getaddresses: getaddrinfo for  failed (falta {missing[0]})")
        try:
            db = open_db(sess.store, h["cluster"], env["DB_DATABASE"])
        except Fail as e:
            raise Fail(f"  Illuminate\\Database\\QueryException \n\n  SQLSTATE[HY000] [1049] {e.msg}")
        rows = db.execute("SELECT migration, batch FROM migrations ORDER BY id").fetchall()
        if sub == "migrate":
            if "--force" not in args and env.get("APP_ENV") == "production":
                raise Fail("   INFO  Application In Production.\n\n  Are you sure you want to run this command? (yes/no) [no]:\n❯ no\n(usa --force en producción)")
            return "\n   INFO  Nothing to migrate."
        return "  Migration name .............................................. Batch / Status\n" + join(f"  {m:<60} [{b}] Ran" for m, b in rows)
    if sub in ("config:cache", "config:clear", "cache:clear", "route:cache", "optimize", "optimize:clear", "view:clear"):
        return f"\n   INFO  {sub.split(':')[0].capitalize()} {'cached' if 'cache' in sub and 'clear' not in sub else 'cleared'} successfully."
    if sub == "route:list":
        return "  GET|HEAD  api/health ...........\n  GET|HEAD  api/products .........\n  POST      api/orders ........... OrderController@store"
    if sub == "queue:work":
        return "(simulador) queue:work no se queda en primer plano"
    raise Fail(f"  ERROR  Command \"{sub}\" is not defined.")


def _lock_hash(composer_json):
    return sha(composer_json, 8)


@command("composer", help="Gestor de dependencias PHP", usage="composer install | composer validate | composer require vendor/pkg | composer audit | composer outdated", area=A)
def composer(sess, args, stdin):
    if args and args[0] in ("--version", "-V"):
        return "Composer version 2.7.6 2024-05-04 23:03:15"
    root = _php_root(sess)
    cj_path = posixpath.join(root, "composer.json")
    lock_path = posixpath.join(root, "composer.lock")
    raw = sess.vfs.read(cj_path)
    try:
        cj = json.loads(raw)
    except ValueError as e:
        raise Fail(f'"./composer.json" does not contain valid JSON\nParse error: {e}', 1)
    sub = args[0] if args else "list"
    pos = [a for a in args[1:] if not a.startswith("-")]
    lock = json.loads(sess.vfs.read(lock_path)) if sess.vfs.isfile(lock_path) else None
    seed_hash = "4f1c2e9b"
    lock_ok = lock is not None and lock.get("content-hash") in (_lock_hash(json.dumps(cj, sort_keys=True)), seed_hash if raw == _seed_composer() else None)
    if sub == "validate":
        out = ["./composer.json is valid"]
        if lock is None:
            return Result("./composer.json is valid but your composer.lock has some errors\n# Lock file errors\n- composer.lock not found", "", 1 if "--strict" in args else 0)
        if not lock_ok:
            return Result("", "./composer.json is valid but your composer.lock has some errors\n# Lock file errors\n- The lock file is not up to date with the latest changes in composer.json, it is recommended that you run `composer update` or `composer update <package name>`.", 1)
        return join(out)
    if sub in ("install", "i"):
        if lock is None:
            warn = "No composer.lock file present. Updating dependencies to latest instead of installing from lock file."
        elif not lock_ok:
            return Result("Installing dependencies from lock file (including require-dev)\nVerifying lock file contents can be installed on current platform.\n",
                          "Warning: The lock file is not up to date with the latest changes in composer.json. You may be getting outdated dependencies. It is recommended that you run `composer update` or `composer update <package name>`.\n"
                          "- Required package \"" + next(iter(set(cj.get("require", {})) - {"php"}), "x") + "\" is in the lock file as \"...\" but that does not satisfy your constraint.\n"
                          "This usually happens when composer files are incorrectly merged or the composer.json file is manually edited.", 4)
        else:
            warn = ""
        no_dev = "--no-dev" in args
        tools = [] if no_dev else ["phpunit", "phpstan", "phpcs", "phpcbf", "psalm", "phpmd"]
        sess.vfs.mkdir(posixpath.join(root, "vendor/bin"), parents=True, owner=sess.file_owner())
        sess.vfs.write(posixpath.join(root, "vendor/autoload.php"), "<?php // autoload generado por composer\n", owner=sess.file_owner())
        for t in tools:
            sess.vfs.write(posixpath.join(root, "vendor/bin", t), f"#!/usr/bin/env php\n<?php // {t}\n", owner=sess.file_owner())
            sess.vfs.set_attr(posixpath.join(root, "vendor/bin", t), mode="755")
        n = len(cj.get("require", {})) * 9 + (0 if no_dev else len(cj.get("require-dev", {})) * 7)
        if lock is None:
            sess.vfs.write(lock_path, json.dumps({"_readme": ["This file locks the dependencies"], "content-hash": _lock_hash(json.dumps(cj, sort_keys=True)), "packages": []}) + "\n", owner=sess.file_owner())
        return Result(f"Installing dependencies from lock file{'' if no_dev else ' (including require-dev)'}\nVerifying lock file contents can be installed on current platform.\n"
                      f"Package operations: {n} installs, 0 updates, 0 removals\n  - Installing laravel/framework (v11.9.2): Extracting archive\n  ...\nGenerating optimized autoload files\n"
                      f"{n} packages you are using are looking for funding.\nUse the `composer fund` command to find out more!\n", warn, 0)
    if sub in ("update", "u", "require", "remove"):
        if sub == "require":
            if not pos:
                raise Fail("Not enough arguments (missing: \"packages\").", 1)
            for pkg in pos:
                name, _, ver = pkg.partition(":")
                if "/" not in name:
                    raise Fail(f'Could not find package {name}.\n\nDid you mean "{name}/{name}"?', 1)
                if not re.fullmatch(r"[a-z0-9_.-]+/[a-z0-9_.-]+", name):
                    raise Fail(f"Could not find a matching version of package {name}. Check the package spelling, your version constraint and that the package is available in a stability which matches your minimum-stability (stable).", 1)
                cj.setdefault("require-dev" if "--dev" in args else "require", {})[name] = ver or "^1.0"
        if sub == "remove":
            for pkg in pos:
                found = False
                for sect in ("require", "require-dev"):
                    if pkg in cj.get(sect, {}):
                        del cj[sect][pkg]
                        found = True
                if not found:
                    raise Fail(f"{pkg} is not required in your composer.json and has not been removed", 1)
        if sub in ("require", "remove"):
            sess.vfs.write(cj_path, json.dumps(cj, indent=4) + "\n", owner=sess.file_owner())
        sess.vfs.write(lock_path, json.dumps({"_readme": ["This file locks the dependencies"], "content-hash": _lock_hash(json.dumps(cj, sort_keys=True)), "packages": []}) + "\n", owner=sess.file_owner())
        composer(sess, ["install"], stdin)
        return "Loading composer repositories with package information\nUpdating dependencies\nLock file operations: 1 install, 0 updates, 0 removals\nWriting lock file\nInstalling dependencies from lock file (including require-dev)\nGenerating optimized autoload files"
    if sub == "audit":
        req = {**cj.get("require", {}), **cj.get("require-dev", {})}
        vulns = []
        if "guzzlehttp/guzzle" in req and re.search(r"7\.[0-4]\.", req["guzzlehttp/guzzle"]):
            vulns.append(["guzzlehttp/guzzle", "CVE-2022-31090", "high", "Failure to strip the Cookie header on change in host or HTTP downgrade"])
        if "laravel/framework" in req and re.search(r"\^?(8|9)\.", req["laravel/framework"]):
            vulns.append(["laravel/framework", "CVE-2024-52301", "high", "Environment manipulation via query string"])
        if not vulns:
            return "No security vulnerability advisories found."
        from ..util import table
        return Result(f"Found {len(vulns)} security vulnerability advisories affecting {len(vulns)} packages:\n" + table(["Package", "CVE", "Severity", "Title"], vulns), "", 1)
    if sub == "outdated":
        return "laravel/framework  v11.9.2  v11.10.0  The Laravel Framework.\npredis/predis      v2.2.2   v2.2.2    A flexible and feature-complete Redis client"
    if sub in ("dump-autoload", "dumpautoload"):
        return "Generating optimized autoload files\nGenerated optimized autoload files containing 4523 classes"
    if sub in ("test", "analyse", "run-script", "run"):
        script = pos[0] if sub in ("run-script", "run") else sub
        cmd = cj.get("scripts", {}).get(script)
        if not cmd:
            raise Fail(f'Script "{script}" is not defined in this package', 1)
        from ..shell import Shell
        old = sess.cwd
        sess.cwd = root
        try:
            r = Shell(sess).capture(" ".join(f"vendor/bin/{c_}" if i == 0 else c_ for i, c_ in enumerate(cmd.split())))
        finally:
            sess.cwd = old
        return Result(f"> {cmd}\n" + r.out, r.err, r.rc)
    if sub == "show":
        return "laravel/framework  v11.9.2  The Laravel Framework.\nphpunit/phpunit    11.1.3   The PHP Unit Testing framework."
    if sub == "diagnose":
        return "Checking composer.json: OK\nChecking platform settings: OK\nChecking git settings: OK\nChecking http connectivity to packagist: OK\nComposer version: 2.7.6\nPHP version: 8.3.6"
    if sub == "list":
        return "Composer version 2.7.6\n\nAvailable commands:\n  audit, diagnose, dump-autoload, install, outdated, remove, require, run-script, show, update, validate"
    raise Fail(f'Command "{sub}" is not defined.', 1)


def _seed_composer():
    from ..seed_files import PHP_FILES
    return PHP_FILES["composer.json"]


@command("phpunit", help="Tests unitarios PHP (normalmente vendor/bin/phpunit)", usage="vendor/bin/phpunit [--filter testX] [--testdox]", area=A)
def phpunit(sess, args, stdin):
    root = _php_root(sess)
    _need_vendor(sess, root, "phpunit")
    pos, o, _ = parse_flags(args, values={"filter": ["--filter"], "configuration": ["-c", "--configuration"], "coverage-text": ["--coverage-text"]},
                            bools={"testdox": ["--testdox"], "stop-on-failure": ["--stop-on-failure"], "colors": ["--colors"]}, cmd="phpunit")
    if o["configuration"] is None and not sess.vfs.isfile(posixpath.join(root, "phpunit.xml")) and not pos:
        return Result("PHPUnit 11.1.3 by Sebastian Bergmann and contributors.\n\nNo tests executed!\n", "", 0)
    for p in files_with(sess, root, ".php", ("vendor",)):
        err = php_lint(sess.vfs.read(p), posixpath.relpath(p, root))
        if err:
            return Result(f"PHPUnit 11.1.3 by Sebastian Bergmann and contributors.\n\n{err}\n", "", 255)
    ok, n, a, fails = php_run_tests(sess, root, o["filter"])
    head = "PHPUnit 11.1.3 by Sebastian Bergmann and contributors.\n\nRuntime:       PHP 8.3.6\nConfiguration: " + posixpath.join(root, "phpunit.xml") + "\n\n"
    dots = "".join("F" if i < len(fails) else "." for i in range(n))
    body = f"{dots:<63} {n} / {n} (100%)\n\nTime: 00:00.0{random.randint(10, 60)}, Memory: 10.00 MB\n\n"
    if ok:
        return head + body + f"OK ({n} test{'s' if n != 1 else ''}, {a} assertion{'s' if a != 1 else ''})"
    det = f"There {'was' if len(fails) == 1 else 'were'} {len(fails)} failure{'s' if len(fails) > 1 else ''}:\n\n"
    for i, (tn, msg, f, ln) in enumerate(fails, 1):
        det += f"{i}) {tn}\n{msg}\n\n{f}:{ln}\n\n"
    return Result(head + body + det + f"FAILURES!\nTests: {n}, Assertions: {a}, Failures: {len(fails)}.", "", 1)


def _php_targets(sess, root, pos):
    targets = []
    for p in pos or ["src"]:
        ap = sess.path(p) if not p.startswith("/") else p
        if not sess.vfs.exists(ap):
            ap = posixpath.join(root, p)
        if sess.vfs.isdir(ap):
            targets += files_with(sess, ap, ".php")
        elif sess.vfs.isfile(ap):
            targets.append(ap)
        else:
            raise Fail(f'Path "{p}" does not exist')
    return targets


def phpstan_issues(sess, root, targets, level):
    issues = []
    for p in targets:
        t = sess.vfs.read(p)
        rel = posixpath.relpath(p, root)
        err = php_lint(t, rel)
        if err:
            issues.append((rel, 0, f"Syntax error: {err}"))
            continue
        methods = set(re.findall(r"function\s+(\w+)\s*\(", t))
        props = set(re.findall(r"(?:private|public|protected)\s+(?:readonly\s+)?(?:\??[\w\\]+\s+)?\$(\w+)", t))
        for m in re.finditer(r"\$this->(\w+)\(", t):
            if m.group(1) not in methods:
                cm_ = re.search(r"class\s+(\w+)", t)
                issues.append((rel, t[:m.start()].count("\n") + 1, f"Call to an undefined method {cm_.group(1) if cm_ else 'class'}::{m.group(1)}()."))
        for m in re.finditer(r"\$this->(\w+)(?!\w|\()", t):
            if m.group(1) not in props:
                issues.append((rel, t[:m.start()].count("\n") + 1, f"Access to an undefined property $this->{m.group(1)}."))
        if level >= 6:
            for m in re.finditer(r"(public|protected|private)\s+function\s+(\w+)\s*\(([^)]*)\)(\s*:\s*\??[\w\\|]+)?", t):
                if m.group(2) == "__construct":
                    continue
                ln = t[:m.start()].count("\n") + 1
                if not m.group(4):
                    issues.append((rel, ln, f"Method {m.group(2)}() has no return type specified."))
                for prm in [x.strip() for x in m.group(3).split(",") if x.strip()]:
                    if re.match(r"^\$", prm):
                        issues.append((rel, ln, f"Method {m.group(2)}() has parameter {prm.split('=')[0].strip()} with no type specified."))
        for fm in re.finditer(r"function\s+\w+\s*\(([^)]*)\)[^{]*\{(.*?)\n    \}", t, re.S):
            params = set(re.findall(r"\$(\w+)", fm.group(1)))
            assigned = set(re.findall(r"\$(\w+)\s*(?:=(?!=)|\+=|-=|\.=)", fm.group(2))) | set(re.findall(r"as\s+(?:\$\w+\s*=>\s*)?\$(\w+)", fm.group(2)))
            for vm in re.finditer(r"\$(\w+)", fm.group(2)):
                v = vm.group(1)
                if v not in params and v not in assigned and v != "this":
                    ln = t[:fm.start(2) + vm.start()].count("\n") + 1
                    issues.append((rel, ln, f"Undefined variable: ${v}"))
                    break
    return issues


@command("phpstan", help="Análisis estático PHP", usage="vendor/bin/phpstan analyse src --level=6", area=A)
def phpstan(sess, args, stdin):
    root = _php_root(sess)
    _need_vendor(sess, root, "phpstan")
    if args and args[0] == "--version":
        return "PHPStan - PHP Static Analysis Tool 1.11.1"
    pos, o, _ = parse_flags(args, values={"level": ["-l", "--level"], "configuration": ["-c", "--configuration"], "memory-limit": ["--memory-limit"], "error-format": ["--error-format"]},
                            bools={"no-progress": ["--no-progress"]}, cmd="phpstan")
    if pos and pos[0] in ("analyse", "analyze"):
        pos = pos[1:]
    level = o["level"]
    if level is None:
        neon = posixpath.join(root, "phpstan.neon")
        m = re.search(r"level:\s*(\w+)", sess.vfs.read(neon)) if sess.vfs.isfile(neon) else None
        level = m.group(1) if m else "0"
    if level != "max" and not level.isdigit():
        raise Fail(f"Level \"{level}\" is not valid (0-9 o max)")
    lv = 9 if level == "max" else int(level)
    targets = _php_targets(sess, root, pos)
    issues = phpstan_issues(sess, root, targets, lv)
    head = f" {len(targets)}/{len(targets)} [▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓] 100%\n\n"
    if not issues:
        return head + " [OK] No errors"
    out = [head.rstrip()]
    byfile = {}
    for f, ln, msg in issues:
        byfile.setdefault(f, []).append((ln, msg))
    for f, lst in byfile.items():
        out += [" ------ " + "-" * 60, f"  Line   {f}", " ------ " + "-" * 60] + [f"  {ln:<6} {msg}" for ln, msg in lst] + [" ------ " + "-" * 60, ""]
    out.append(f" [ERROR] Found {len(issues)} error{'s' if len(issues) != 1 else ''}")
    return Result(join(out), "", 1)


@command("psalm", help="Análisis estático PHP (Psalm)", usage="vendor/bin/psalm [--show-info=false]", area=A)
def psalm(sess, args, stdin):
    root = _php_root(sess)
    _need_vendor(sess, root, "psalm")
    if not sess.vfs.isfile(posixpath.join(root, "psalm.xml")) and "--init" not in args:
        return Result("", "Could not locate a config XML file in path " + root + ". Have you run 'psalm --init' ?", 1)
    if "--init" in args:
        sess.vfs.write(posixpath.join(root, "psalm.xml"), '<?xml version="1.0"?>\n<psalm errorLevel="3"><projectFiles><directory name="src" /></projectFiles></psalm>\n', owner=sess.file_owner())
        return "Calculating best config level based on project files\nConfig file created successfully. Please re-run psalm."
    issues = phpstan_issues(sess, root, _php_targets(sess, root, []), 6)
    if not issues:
        return "Target PHP version: 8.3 (inferred from composer.json).\nScanning files...\nAnalyzing files...\n\n------------------------------\n                              \n       No errors found!       \n                              \n------------------------------"
    out = [f"ERROR: {'UndefinedMethod' if 'undefined method' in m else 'MissingReturnType' if 'return type' in m else 'UndefinedVariable' if 'Undefined variable' in m else 'InvalidArgument'} - {f}:{ln}:5 - {m}" for f, ln, m in issues]
    return Result(join(out + ["", "------------------------------", f"{len(issues)} errors found", "------------------------------"]), "", 2)


def phpcs_issues(sess, root, targets):
    res = {}
    for p in targets:
        t = sess.vfs.read(p)
        rel = posixpath.relpath(p, root)
        lst = []
        for i, line in enumerate(t.splitlines(), 1):
            if "\t" in line[:len(line) - len(line.lstrip())]:
                lst.append((i, "ERROR", "Spaces must be used to indent lines; tabs are not allowed", True))
            if line != line.rstrip():
                lst.append((i, "ERROR", "Whitespace found at end of line", True))
            if len(line) > 120:
                lst.append((i, "WARNING", f"Line exceeds 120 characters; contains {len(line)} characters", False))
            if re.search(r"\b(if|foreach|for|while|switch)\(", line):
                lst.append((i, "ERROR", "Expected 1 space after " + re.search(r"\b(if|foreach|for|while|switch)\(", line).group(1).upper() + " keyword; 0 found", True))
            if re.search(r"^\s*(final\s+|abstract\s+)?class\s+\w+.*\{\s*$", line):
                lst.append((i, "ERROR", "Opening brace of a class must be on the line after the definition", True))
            if re.search(r"\)\s*\{\s*$", line) and re.search(r"function\s", line):
                lst.append((i, "ERROR", "Opening brace should be on a new line", True))
        if not t.endswith("\n"):
            lst.append((len(t.splitlines()), "ERROR", "Expected 1 newline at end of file; 0 found", True))
        if lst:
            res[p] = lst
    return res


@command("phpcs", help="Estilo de código PHP (PSR-12)", usage="vendor/bin/phpcs --standard=PSR12 src", area=A)
def phpcs(sess, args, stdin):
    root = _php_root(sess)
    _need_vendor(sess, root, "phpcs")
    pos, o, _ = parse_flags(args, values={"standard": ["--standard"], "report": ["--report"], "extensions": ["--extensions"]}, bools={"n": ["-n"], "s": ["-s"], "p": ["-p"]}, cmd="phpcs")
    if o["standard"] and o["standard"] not in ("PSR12", "PSR2", "PSR1", "Squiz", "PEAR"):
        raise Fail(f'ERROR: the "{o["standard"]}" coding standard is not installed. The installed coding standards are MySource, PEAR, PSR1, PSR2, PSR12, Squiz and Zend')
    res = phpcs_issues(sess, root, _php_targets(sess, root, pos))
    if o["n"]:
        res = {f: [x for x in lst if x[1] == "ERROR"] for f, lst in res.items()}
        res = {f: lst for f, lst in res.items() if lst}
    if not res:
        return ""
    out = []
    fixable = 0
    for f, lst in res.items():
        e = sum(1 for x in lst if x[1] == "ERROR")
        w = len(lst) - e
        out += ["", f"FILE: {f}", "-" * 80, f"FOUND {e} ERROR{'S' if e != 1 else ''} AND {w} WARNING{'S' if w != 1 else ''} AFFECTING {len({x[0] for x in lst})} LINE{'S' if len(lst) != 1 else ''}", "-" * 80]
        for ln, sev, msg, fx in lst:
            out.append(f" {ln:>3} | {sev:<7} | {'[x]' if fx else '[ ]'} {msg}")
            fixable += fx
        out.append("-" * 80)
    out.append(f"PHPCBF CAN FIX THE {fixable} MARKED SNIFF VIOLATIONS AUTOMATICALLY")
    return Result(join(out), "", 2)


@command("phpcbf", help="Arregla automáticamente estilo PSR-12", usage="vendor/bin/phpcbf --standard=PSR12 src", area=A)
def phpcbf(sess, args, stdin):
    root = _php_root(sess)
    _need_vendor(sess, root, "phpcbf")
    pos, o, _ = parse_flags(args, values={"standard": ["--standard"]}, cmd="phpcbf")
    targets = _php_targets(sess, root, pos)
    res = phpcs_issues(sess, root, targets)
    fixed = 0
    for p in res:
        t = sess.vfs.read(p)
        lines = []
        for line in t.splitlines():
            m = re.match(r"^([ \t]+)", line)
            if m:
                line = m.group(1).replace("\t", "    ") + line[len(m.group(1)):]
            line = line.rstrip()
            line = re.sub(r"\b(if|foreach|for|while|switch)\(", r"\1 (", line)
            mm = re.match(r"^(\s*)((?:final\s+|abstract\s+)?class\s+\w+.*?)\s*\{$", line) or re.match(r"^(\s*)((?:public|private|protected).*function\s.*\))\s*\{$", line)
            if mm:
                lines += [mm.group(1) + mm.group(2), mm.group(1) + "{"]
                continue
            lines.append(line)
        sess.vfs.write(p, "\n".join(lines) + "\n", owner=sess.file_owner())
        fixed += sum(1 for x in res[p] if x[3])
    if not fixed:
        return Result("\nNo fixable errors were found\n", "", 0)
    return Result(f"\nPHPCBF RESULT SUMMARY\n" + "-" * 80 + "\nFILE                                                  FIXED  REMAINING\n" + "-" * 80 + "\n" +
                  join(f"{posixpath.relpath(p, root):<54}{sum(1 for x in l if x[3]):<7}{sum(1 for x in l if not x[3])}" for p, l in res.items()) +
                  "\n" + "-" * 80 + f"\nA TOTAL OF {fixed} ERRORS WERE FIXED IN {len(res)} FILES\n", "", 1)


@command("phpmd", help="PHP Mess Detector", usage="vendor/bin/phpmd src text cleancode,codesize,unusedcode", area=A)
def phpmd(sess, args, stdin):
    root = _php_root(sess)
    _need_vendor(sess, root, "phpmd")
    if len(args) < 3:
        raise Fail("Mandatory arguments: phpmd <path> <format> <ruleset>  (p.ej. phpmd src text unusedcode,codesize)")
    targets = _php_targets(sess, root, [args[0]])
    out = []
    for p in targets:
        t = sess.vfs.read(p)
        for m in re.finditer(r"private\s+function\s+(\w+)\s*\(", t):
            if len(re.findall(rf"\b{m.group(1)}\s*\(", t)) < 2:
                out.append(f"{p}:{t[:m.start()].count(chr(10)) + 1}\tUnusedPrivateMethod\tAvoid unused private methods such as '{m.group(1)}'.")
        for fm in re.finditer(r"function\s+(\w+)\s*\(([^)]*)\)", t):
            if len([x for x in fm.group(2).split(",") if x.strip()]) > 5:
                out.append(f"{p}:{t[:fm.start()].count(chr(10)) + 1}\tExcessiveParameterList\tThe method {fm.group(1)} has {len(fm.group(2).split(','))} parameters. Consider reducing the number of parameters to less than 5.")
        if "cleancode" in args[2]:
            for m in re.finditer(r"\belse\s*\{", t):
                out.append(f"{p}:{t[:m.start()].count(chr(10)) + 1}\tElseExpression\tThe method uses an else expression. Else clauses are basically not necessary and you can simplify the code by not using them.")
    return Result(join(out), "", 2 if out else 0)


# ====================================================================== NODE
def _node_root(sess):
    root = find_project(sess, "package.json")
    if not root:
        raise Fail(f"npm error code ENOENT\nnpm error syscall open\nnpm error path {sess.cwd}/package.json\nnpm error errno -2\nnpm error enoent Could not read package.json", 254)
    return root


def _pkg(sess, root):
    raw = sess.vfs.read(posixpath.join(root, "package.json"))
    try:
        return json.loads(raw)
    except ValueError as e:
        raise Fail(f"npm error code EJSONPARSE\nnpm error JSON.parse Invalid package.json: {e}", 1)


def js_build_errors(sess, root):
    errs = []
    for p in files_with(sess, posixpath.join(root, "src"), "") if sess.vfs.isdir(posixpath.join(root, "src")) else []:
        if not p.endswith((".js", ".ts", ".vue", ".mjs")):
            continue
        t = sess.vfs.read(p)
        rel = posixpath.relpath(p, root)
        script = t
        if p.endswith(".vue"):
            m = re.search(r"<script[^>]*>(.*?)</script>", t, re.S)
            script = m.group(1) if m else ""
        b = balance(script)
        if b:
            errs.append(f"[vite:esbuild] Transform failed with 1 error:\n{rel}:{b[0]}:0: ERROR: {b[1]}")
        for m in re.finditer(r"from\s+['\"](\.[^'\"]+)['\"]", script):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(p), m.group(1)))
            if not any(sess.vfs.isfile(target + ext) for ext in ("", ".js", ".ts", ".vue", "/index.js")):
                errs.append(f"[vite]: Rollup failed to resolve import \"{m.group(1)}\" from \"{rel}\".")
        pkg = _pkg(sess, root)
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        for m in re.finditer(r"from\s+['\"]([a-z@][^'\"]*)['\"]", script):
            name = m.group(1) if m.group(1).startswith("@") is False else "/".join(m.group(1).split("/")[:2])
            name = name.split("/")[0] if not name.startswith("@") else name
            if name not in deps:
                errs.append(f"[vite]: Rollup failed to resolve import \"{m.group(1)}\" from \"{rel}\".\nThis is most likely unintended because it can break your application at runtime.")
    return errs


def js_lint(sess, root):
    out = []
    for p in files_with(sess, posixpath.join(root, "src"), "") if sess.vfs.isdir(posixpath.join(root, "src")) else []:
        if not p.endswith((".js", ".ts", ".vue")):
            continue
        t = sess.vfs.read(p)
        issues = []
        for i, line in enumerate(t.splitlines(), 1):
            if re.search(r"\bdebugger\b", line):
                issues.append(f"  {i}:{line.find('debugger') + 1}  error    Unexpected 'debugger' statement  no-debugger")
            if re.search(r"\bconsole\.log\(", line):
                issues.append(f"  {i}:{line.find('console') + 1}  warning  Unexpected console statement      no-console")
            m = re.search(r"\b(?:const|let|var)\s+(\w+)\s*=", line)
            if m and len(re.findall(rf"\b{m.group(1)}\b", t)) < 2:
                issues.append(f"  {i}:{m.start(1) + 1}  error    '{m.group(1)}' is assigned a value but never used  no-unused-vars")
            if re.search(r"[^=!]==[^=]", line) and "'" not in line.split("==")[0][-1:]:
                issues.append(f"  {i}:{line.find('==') + 1}  error    Expected '===' and instead saw '=='  eqeqeq")
        if issues:
            out += ["", p] + issues
    return out


def _npm_script(sess, root, name, extra=None):
    pkg = _pkg(sess, root)
    cmd = pkg.get("scripts", {}).get(name)
    if not cmd:
        raise Fail(f'npm error Missing script: "{name}"\nnpm error\nnpm error To see a list of scripts, run:\nnpm error   npm run', 1)
    if not sess.vfs.isdir(posixpath.join(root, "node_modules")):
        tool = cmd.split()[0]
        return Result(f"\n> {pkg.get('name')}@{pkg.get('version')} {name}\n> {cmd}\n\n", f"sh: 1: {tool}: not found (ejecuta 'npm ci' primero)", 127)
    head = f"\n> {pkg.get('name')}@{pkg.get('version')} {name}\n> {cmd}\n\n"
    tool = cmd.split()[0]
    if tool == "vite" and "build" in cmd or tool in ("webpack",):
        errs = js_build_errors(sess, root)
        if errs:
            return Result(head + "vite v5.2.11 building for production...\ntransforming...\n", join(errs) + "\nerror during build", 1)
        sess.vfs.mkdir(posixpath.join(root, "dist/assets"), parents=True, owner=sess.file_owner())
        h = sha(sess.vfs.read(posixpath.join(root, "src/main.js")) if sess.vfs.isfile(posixpath.join(root, "src/main.js")) else "x", 8)
        sess.vfs.write(posixpath.join(root, "dist/index.html"), f'<!doctype html><html><head><script type="module" src="/assets/index-{h}.js"></script></head><body><div id="app"></div></body></html>\n', owner=sess.file_owner())
        sess.vfs.write(posixpath.join(root, f"dist/assets/index-{h}.js"), "/* bundle */\n", owner=sess.file_owner())
        return head + f"vite v5.2.11 building for production...\n✓ 24 modules transformed.\ndist/index.html                 0.46 kB │ gzip:  0.30 kB\ndist/assets/index-{h}.js  72.31 kB │ gzip: 28.84 kB\n✓ built in 812ms"
    if tool == "vite":
        return head + "  VITE v5.2.11  ready in 301 ms\n\n  ➜  Local:   http://localhost:5173/\n(simulador: el servidor de desarrollo no se queda en primer plano)"
    if tool in ("vitest", "jest"):
        errs = [e for e in js_build_errors(sess, root) if "ERROR" in e]
        tests = [p for p in files_with(sess, root, ".test.js")]
        if errs:
            return Result(head + " FAIL  " + (tests[0] if tests else "tests") + "\n" + join(errs), "", 1)
        failing = []
        for p in tests:
            t = sess.vfs.read(p)
            for m in re.finditer(r"expect\(([^)]*)\)\.toBe\(([^)]*)\)", t):
                a, b = m.group(1).strip(), m.group(2).strip()
                if re.fullmatch(r"[\w.'\"]+", a) and re.fullmatch(r"[\w.'\"]+", b) and a != b and not re.search(r"[a-z]\w*\(", a) and a in ("true", "false") + tuple(str(i) for i in range(100)):
                    failing.append((p, f"AssertionError: expected {a} to be {b} // Object.is equality"))
        if failing:
            return Result(head + join(f" FAIL  {posixpath.relpath(p, root)}\n {msg}" for p, msg in failing) + f"\n\n Test Files  {len(failing)} failed ({len(tests)})", "", 1)
        return head + join(f" ✓ {posixpath.relpath(p, root)} (1 test) 3ms" for p in tests) + f"\n\n Test Files  {len(tests)} passed ({len(tests)})\n      Tests  {len(tests)} passed ({len(tests)})"
    if tool == "eslint":
        issues = js_lint(sess, root)
        if any("error" in l for l in issues):
            n_e = sum(1 for l in issues if " error " in l)
            n_w = sum(1 for l in issues if " warning " in l)
            return Result(head + join(issues) + f"\n\n✖ {n_e + n_w} problems ({n_e} errors, {n_w} warnings)\n", "", 1)
        return head + (join(issues) if issues else "")
    from ..shell import Shell
    old = sess.cwd
    sess.cwd = root
    try:
        r = Shell(sess).capture(cmd)
    finally:
        sess.cwd = old
    return Result(head + r.out, r.err, r.rc)


@command("npm", "yarn", "pnpm", help="Gestores de paquetes Node", usage="npm ci | npm install | npm run build | npm test | npm audit | npm ls", area=A)
def npm(sess, args, stdin):
    if not args:
        return "npm <command>\n\nUsage:\n\nnpm install        install all the dependencies in your project\nnpm ci             clean install from package-lock.json\nnpm run <script>   run a script\nnpm test           run tests"
    if args[0] in ("-v", "--version"):
        return "10.7.0"
    root = _node_root(sess)
    pkg = _pkg(sess, root)
    sub, rest = args[0], args[1:]
    lock = posixpath.join(root, "package-lock.json")
    if sub == "ci":
        if not sess.vfs.isfile(lock):
            raise Fail("npm error code EUSAGE\nnpm error\nnpm error The `npm ci` command can only install with an existing package-lock.json or\nnpm error npm-shrinkwrap.json with lockfileVersion >= 1.", 1)
        try:
            lk = json.loads(sess.vfs.read(lock))
        except ValueError:
            raise Fail("npm error code EJSONPARSE\nnpm error Invalid package-lock.json", 1)
        if lk.get("version") != pkg.get("version") or lk.get("name") != pkg.get("name") or lk.get("deps_hash", _seed_deps_hash()) != _deps_hash(pkg):
            raise Fail("npm error code EUSAGE\nnpm error\nnpm error `npm ci` can only install packages when your package.json and package-lock.json or npm-shrinkwrap.json are in sync. Please update your lock file with `npm install` before continuing.", 1)
        sess.vfs.mkdir(posixpath.join(root, "node_modules/.bin"), parents=True, owner=sess.file_owner())
        n = (len(pkg.get("dependencies", {})) + len(pkg.get("devDependencies", {}))) * 31
        return f"\nadded {n} packages, and audited {n + 1} packages in 4s\n\n{n // 10} packages are looking for funding\n  run `npm fund` for details\n\nfound 0 vulnerabilities"
    if sub in ("install", "i", "add"):
        names = [a for a in rest if not a.startswith("-")]
        for nm in names:
            name, _, ver = nm.rpartition("@") if nm.count("@") > (1 if nm.startswith("@") else 0) else (nm, "", "")
            if not re.fullmatch(r"(@[a-z0-9-]+/)?[a-z0-9._-]+", name):
                raise Fail(f"npm error code E404\nnpm error 404 Not Found - GET https://registry.npmjs.org/{name} - Not found", 1)
            sect = "devDependencies" if ("-D" in rest or "--save-dev" in rest) else "dependencies"
            pkg.setdefault(sect, {})[name] = "^" + (ver or "1.0.0")
        if names:
            sess.vfs.write(posixpath.join(root, "package.json"), json.dumps(pkg, indent=2) + "\n", owner=sess.file_owner())
        sess.vfs.write(lock, json.dumps({"name": pkg.get("name"), "version": pkg.get("version"), "lockfileVersion": 3, "deps_hash": _deps_hash(pkg), "packages": {}}) + "\n", owner=sess.file_owner())
        sess.vfs.mkdir(posixpath.join(root, "node_modules/.bin"), parents=True, owner=sess.file_owner())
        return f"\nadded {len(names) * 3 or 0} packages, changed 1 package, and audited 212 packages in 2s\n\nfound 0 vulnerabilities"
    if sub in ("run", "run-script"):
        if not rest:
            return f"Lifecycle scripts included in {pkg.get('name')}@{pkg.get('version')}:\n" + join(f"  {k}\n    {v}" for k, v in pkg.get("scripts", {}).items())
        return _npm_script(sess, root, rest[0])
    if sub in ("test", "t"):
        return _npm_script(sess, root, "test")
    if sub in ("build", "lint", "dev", "start") and args[0] in ("yarn", "pnpm") or sub in ("start",):
        return _npm_script(sess, root, sub)
    if sub == "audit":
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        if "axios" in deps and re.search(r"\^?(0\.|1\.[0-5]\.)", deps["axios"]):
            return Result("# npm audit report\n\naxios  0.8.1 - 1.6.7\nSeverity: moderate\nAxios Cross-Site Request Forgery Vulnerability - https://github.com/advisories/GHSA-wf5p-g6vw-rhxx\nfix available via `npm audit fix`\n\n1 moderate severity vulnerability", "", 1)
        return "found 0 vulnerabilities"
    if sub in ("ls", "list"):
        return f"{pkg.get('name')}@{pkg.get('version')} {root}\n" + join(f"├── {k}@{v.lstrip('^~')}" for k, v in {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}.items())
    if sub == "outdated":
        return "Package  Current  Wanted  Latest  Location\nvite     5.2.11   5.2.14  5.4.10  node_modules/vite"
    if sub == "version":
        return json.dumps({pkg.get("name"): pkg.get("version"), "npm": "10.7.0", "node": "20.14.0"}, indent=2)
    if sub in ("cache", "config", "prune", "dedupe"):
        return ""
    if args[0] in ("yarn", "pnpm") and sub in pkg.get("scripts", {}):
        return _npm_script(sess, root, sub)
    raise Fail(f"Unknown command: \"{sub}\"\n\nTo see a list of supported npm commands, run:\n  npm help", 1)


def _seed_deps_hash():
    from ..seed_files import WEBAPP_FILES
    return _deps_hash(json.loads(WEBAPP_FILES["package.json"]))


def _deps_hash(pkg, seed=False):
    return sha(json.dumps([pkg.get("dependencies", {}), pkg.get("devDependencies", {})], sort_keys=True), 10)


@command("npx", help="Ejecuta binarios de paquetes Node", usage="npx eslint src | npx vitest run | npx vite build", area=A)
def npx(sess, args, stdin):
    if not args:
        raise Fail("npm error npx: missing command", 1)
    root = _node_root(sess)
    tool = args[0]
    mapping = {"eslint": "lint", "vitest": "test", "jest": "test"}
    if tool == "vite" and "build" in args or tool == "webpack":
        pkg = _pkg(sess, root)
        pkg.setdefault("scripts", {})["__npx"] = "vite build"
        return _npx_run(sess, root, "vite build")
    if tool in mapping:
        return _npx_run(sess, root, " ".join(args))
    if tool == "tsc":
        return ""
    if tool == "prettier":
        return "Checking formatting...\nAll matched files use Prettier code style!"
    raise Fail(f"npm error could not determine executable to run (simulador: soportados eslint, vitest, vite build, webpack, prettier, tsc)", 1)


def _npx_run(sess, root, cmd):
    pkg = _pkg(sess, root)
    fake = dict(pkg)
    fake["scripts"] = {"__x": cmd}
    old = sess.vfs.read(posixpath.join(root, "package.json"))
    sess.vfs.write(posixpath.join(root, "package.json"), json.dumps(fake), owner=sess.file_owner())
    try:
        r = _npm_script(sess, root, "__x")
    finally:
        sess.vfs.write(posixpath.join(root, "package.json"), old, owner=sess.file_owner())
    if isinstance(r, Result):
        return Result(r.out.split("\n\n", 1)[-1] if "\n\n" in r.out else r.out, r.err, r.rc)
    return r.split("\n\n", 1)[-1]


@command("vite", "webpack", help="Bundlers JS (usa npm run build)", usage="vite build | webpack --mode production", area=A)
def vite(sess, args, stdin):
    root = _node_root(sess)
    if not sess.vfs.isdir(posixpath.join(root, "node_modules")):
        raise Fail("vite: not found (ejecuta 'npm ci')", 127)
    return _npx_run(sess, root, "vite build" if (not args or args[0] == "build" or "--mode" in args) else "vite")


@command("node", help="Runtime de Node.js", usage="node -v | node -e 'console.log(1+1)'", area=A)
def node(sess, args, stdin):
    if not args or args[0] in ("-v", "--version"):
        return "v20.14.0"
    if args[0] in ("-e", "-p"):
        code = args[1] if len(args) > 1 else ""
        m = re.fullmatch(r"\s*console\.log\((.*)\)\s*;?\s*", code) if args[0] == "-e" else re.fullmatch(r"(.*)", code)
        if m:
            expr = m.group(1)
            if re.fullmatch(r"[\d\s+\-*/().]+", expr):
                v = eval(expr, {"__builtins__": {}})
                return str(int(v) if isinstance(v, float) and v.is_integer() else v)
            if re.fullmatch(r"(['\"]).*\1", expr.strip()):
                return expr.strip()[1:-1]
            if expr.strip() == "process.version":
                return "v20.14.0"
        return "(simulador) node -e sólo evalúa console.log(<expresión aritmética o string>)"
    p = sess.path(args[0])
    text = sess.vfs.read(p, "node")
    b = balance(text)
    if b:
        return Result("", f"{p}:{b[0]}\n\nSyntaxError: {b[1]}\n\nNode.js v20.14.0", 1)
    return join(m.group(1).strip("'\"") for m in re.finditer(r"console\.log\(([^)]*)\)", text))


# ====================================================================== docker RUN hooks
def build_step_check(sess, ctx, run):
    """Valida pasos RUN de un Dockerfile contra el contexto. Devuelve mensaje de error o None."""
    old = sess.cwd
    try:
        sess.cwd = ctx
        if "composer install" in run:
            try:
                r = composer(sess, ["validate"], "")
                if isinstance(r, Result) and r.rc:
                    return "#9 Warning: The lock file is not up to date with the latest changes in composer.json.\n#9 ERROR: composer install failed"
            except Fail as e:
                return e.msg
        if "go build" in run:
            errs = go_compile_errors(sess, ctx)
            if errs:
                return f"#12 # {_go_module(sess, ctx)}\n" + join("#12 " + e for e in errs)
        if "go mod download" in run and not sess.vfs.isfile(posixpath.join(ctx, "go.sum")):
            return "#8 missing go.sum entry; to add it: go mod download"
        if "npm ci" in run:
            try:
                npm(sess, ["ci"], "")
            except Fail as e:
                return e.msg
        if "npm run build" in run:
            sess.vfs.mkdir(posixpath.join(ctx, "node_modules/.bin"), parents=True, owner=sess.file_owner())
            r = _npm_script(sess, ctx, "build")
            if isinstance(r, Result) and r.rc:
                return r.err
        return None
    finally:
        sess.cwd = old
