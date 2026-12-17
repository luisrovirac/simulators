"""Parser y evaluador de un subconjunto razonable de HCL2 (Terraform).

Soporta: bloques con etiquetas, atributos, comentarios (#, //, /* */), cadenas con interpolación ${...},
heredocs (<<EOF / <<-EOF), números, bool, null, listas, objetos, referencias (var.x, local.x, module.m.o,
tipo.nombre.attr, data.tipo.nombre.attr, count.index, each.key/value, path.module, terraform.workspace),
índices y splat [*], llamadas a funciones, operadores aritméticos/lógicos/comparación, condicional ?: y
expresiones for ([for x in l : f(x) if c] / {for k, v in m : k => v}).
"""
import base64
import hashlib
import ipaddress
import json
import re

from ..util import Fail


class HclError(Fail):
    pass


class Unknown:
    """Valor «(known after apply)»."""
    _inst = None

    def __new__(cls):
        if cls._inst is None:
            cls._inst = super().__new__(cls)
        return cls._inst

    def __repr__(self):
        return "(known after apply)"


UNKNOWN = Unknown()


def is_unknown(v):
    if v is UNKNOWN:
        return True
    if isinstance(v, list):
        return any(is_unknown(x) for x in v)
    if isinstance(v, dict):
        return any(is_unknown(x) for x in v.values())
    return False


# ---------------------------------------------------------------------------------------------- lexer
PUNCT = ["=>", "==", "!=", "<=", ">=", "&&", "||", "...", "{", "}", "[", "]", "(", ")", "=", ",", ".", ":", "?", "+", "-", "*", "/", "%",
         "<", ">", "!"]


class Tok:
    __slots__ = ("t", "v", "line")

    def __init__(self, t, v, line):
        self.t, self.v, self.line = t, v, line

    def __repr__(self):
        return f"{self.t}:{self.v!r}@{self.line}"


def lex(src, fname="main.tf"):
    toks, i, n, line = [], 0, len(src), 1
    depth = []  # pila de ( [ { para decidir si los saltos de línea son significativos
    while i < n:
        c = src[i]
        if c == "\n":
            if not depth or depth[-1] == "{":
                toks.append(Tok("NL", None, line))
            line += 1
            i += 1
            continue
        if c in " \t\r":
            i += 1
            continue
        if c == "#" or src.startswith("//", i):
            while i < n and src[i] != "\n":
                i += 1
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            if j < 0:
                raise HclError(f"Error: Unterminated comment\n\n  on {fname} line {line}")
            line += src.count("\n", i, j)
            i = j + 2
            continue
        if src.startswith("<<", i) and re.match(r"<<-?[A-Za-z_]+\n", src[i:i + 40] + "\n"):
            m = re.match(r"<<(-?)([A-Za-z_]+)\n", src[i:])
            if m:
                strip, tag = m.group(1) == "-", m.group(2)
                j = i + m.end()
                lines = []
                start_line = line
                line += 1
                while True:
                    e = src.find("\n", j)
                    if e < 0:
                        raise HclError(f"Error: Unterminated template string\n\n  on {fname} line {start_line}: heredoc sin cierre {tag}")
                    ln = src[j:e]
                    if ln.strip() == tag:
                        j = e
                        break
                    lines.append(ln)
                    j = e + 1
                    line += 1
                if strip:
                    ind = min((len(l_) - len(l_.lstrip()) for l_ in lines if l_.strip()), default=0)
                    lines = [l_[ind:] for l_ in lines]
                toks.append(Tok("STR", "\n".join(lines) + "\n", start_line))
                i = j
                continue
        if c == '"':
            j, buf = i + 1, []
            while True:
                if j >= n or src[j] == "\n":
                    raise HclError(f"Error: Unterminated template string\n\n  on {fname} line {line}:\n  falta la comilla de cierre")
                ch = src[j]
                if ch == "\\" and j + 1 < n:
                    nx = src[j + 1]
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "r": "\r"}.get(nx, "\\" + nx))
                    j += 2
                    continue
                if ch == "$" and src.startswith("${", j):
                    k, d = j + 2, 1
                    while k < n and d:
                        if src[k] == "{":
                            d += 1
                        elif src[k] == "}":
                            d -= 1
                        elif src[k] == '"':
                            k2 = k + 1
                            while k2 < n and src[k2] != '"':
                                k2 += 2 if src[k2] == "\\" else 1
                            k = k2
                        k += 1
                    buf.append(src[j:k])
                    j = k
                    continue
                if ch == '"':
                    break
                buf.append(ch)
                j += 1
            toks.append(Tok("STR", "".join(buf), line))
            i = j + 1
            continue
        if c.isdigit():
            m = re.match(r"\d+(\.\d+)?([eE][+-]?\d+)?", src[i:])
            s = m.group(0)
            toks.append(Tok("NUM", float(s) if ("." in s or "e" in s.lower()) else int(s), line))
            i += len(s)
            continue
        if c.isalpha() or c == "_":
            m = re.match(r"[A-Za-z_][A-Za-z0-9_\-]*", src[i:])
            toks.append(Tok("ID", m.group(0), line))
            i += len(m.group(0))
            continue
        for p in PUNCT:
            if src.startswith(p, i):
                if p in "([{":
                    depth.append(p)
                elif p in ")]}":
                    if depth:
                        depth.pop()
                toks.append(Tok("P", p, line))
                i += len(p)
                break
        else:
            raise HclError(f"Error: Invalid character\n\n  on {fname} line {line}:\n  This character is not used within the language: {c!r}")
    toks.append(Tok("NL", None, line))
    toks.append(Tok("EOF", None, line))
    return toks


# ---------------------------------------------------------------------------------------------- parser
class Block:
    def __init__(self, type_, labels, body, line, fname):
        self.type, self.labels, self.body, self.line, self.fname = type_, labels, body, line, fname

    def __repr__(self):
        return f"Block({self.type} {self.labels})"


class Body:
    def __init__(self):
        self.attrs = {}      # name -> (expr, line)
        self.blocks = []

    def blocks_of(self, t):
        return [b for b in self.blocks if b.type == t]


class Parser:
    def __init__(self, src, fname):
        self.toks = lex(src, fname)
        self.i = 0
        self.fname = fname

    def peek(self, k=0):
        return self.toks[self.i + k]

    def next(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def err(self, msg, tok=None):
        tok = tok or self.peek()
        raise HclError(f"Error: {msg}\n\n  on {self.fname} line {tok.line}")

    def expect(self, t, v=None):
        tok = self.next()
        if tok.t != t or (v is not None and tok.v != v):
            self.i -= 1
            want = v or t
            got = tok.v if tok.v is not None else ("newline" if tok.t == "NL" else tok.t)
            self.err(f"Invalid expression / Argument or block definition required\n  (se esperaba {want!r} y hay {got!r})", tok)
        return tok

    def skip_nl(self):
        while self.peek().t == "NL":
            self.i += 1

    def parse_body(self, end=None):
        body = Body()
        while True:
            self.skip_nl()
            tok = self.peek()
            if tok.t == "EOF":
                if end:
                    self.err("Unclosed configuration block: falta '}'", tok)
                return body
            if end and tok.t == "P" and tok.v == "}":
                self.i += 1
                return body
            if tok.t != "ID":
                self.err(f"Argument or block definition required\n  (encontrado {tok.v!r})", tok)
            name = self.next().v
            nxt = self.peek()
            if nxt.t == "P" and nxt.v == "=":
                self.i += 1
                expr = self.parse_expr()
                if name in body.attrs:
                    self.err(f'Attribute redefined\n\n  The argument "{name}" was already set at {self.fname}:{body.attrs[name][1]}', tok)
                body.attrs[name] = (expr, tok.line)
                t2 = self.peek()
                if t2.t not in ("NL", "EOF") and not (t2.t == "P" and t2.v == "}"):
                    self.err("Missing newline after argument\n  An argument definition must end with a newline.", t2)
                continue
            labels = []
            while self.peek().t in ("STR", "ID"):
                labels.append(self.next().v)
            if not (self.peek().t == "P" and self.peek().v == "{"):
                self.err(f'Invalid block definition / Unsupported argument "{name}"\n  (¿falta "=" o "{{"?)', self.peek())
            self.i += 1
            inner = self.parse_body(end="}")
            body.blocks.append(Block(name, labels, inner, tok.line, self.fname))

    # ------------------------------------------------------------ expresiones (precedencia)
    def parse_expr(self):
        cond = self.parse_or()
        if self.peek().t == "P" and self.peek().v == "?":
            self.i += 1
            a = self.parse_expr()
            self.skip_nl()
            self.expect("P", ":")
            b = self.parse_expr()
            return ("cond", cond, a, b)
        return cond

    def _bin(self, sub, ops):
        left = sub()
        while self.peek().t == "P" and self.peek().v in ops:
            op = self.next().v
            right = sub()
            left = ("bin", op, left, right)
        return left

    def parse_or(self):
        return self._bin(self.parse_and, ("||",))

    def parse_and(self):
        return self._bin(self.parse_eq, ("&&",))

    def parse_eq(self):
        return self._bin(self.parse_cmp, ("==", "!="))

    def parse_cmp(self):
        return self._bin(self.parse_add, ("<", ">", "<=", ">="))

    def parse_add(self):
        return self._bin(self.parse_mul, ("+", "-"))

    def parse_mul(self):
        return self._bin(self.parse_unary, ("*", "/", "%"))

    def parse_unary(self):
        t = self.peek()
        if t.t == "P" and t.v == "!":
            self.i += 1
            return ("not", self.parse_unary())
        if t.t == "P" and t.v == "-":
            self.i += 1
            return ("neg", self.parse_unary())
        return self.parse_postfix()

    def parse_postfix(self):
        e = self.parse_primary()
        while True:
            t = self.peek()
            if t.t == "P" and t.v == "." and self.peek(1).t in ("ID", "NUM"):
                self.i += 1
                k = self.next().v
                if e[0] in ("splat", "smap") and not isinstance(k, int):
                    e = ("smap", e, str(k))
                    continue
                e = ("get", e, str(k)) if not isinstance(k, int) else ("idx", e, ("lit", k))
            elif t.t == "P" and t.v == "." and self.peek(1).t == "P" and self.peek(1).v == "*":
                self.i += 2
                e = ("splat", e)
            elif t.t == "P" and t.v == "[":
                self.i += 1
                if self.peek().t == "P" and self.peek().v == "*":
                    self.i += 1
                    self.expect("P", "]")
                    e = ("splat", e)
                else:
                    k = self.parse_expr()
                    self.expect("P", "]")
                    e = ("idx", e, k)
            else:
                return e

    def parse_primary(self):
        t = self.next()
        if t.t == "NUM":
            return ("lit", t.v)
        if t.t == "STR":
            return parse_template(t.v, self.fname, t.line)
        if t.t == "ID":
            if t.v in ("true", "false"):
                return ("lit", t.v == "true")
            if t.v == "null":
                return ("lit", None)
            if self.peek().t == "P" and self.peek().v == "(":
                self.i += 1
                args = []
                self.skip_nl()
                expand = False
                while not (self.peek().t == "P" and self.peek().v == ")"):
                    args.append(self.parse_expr())
                    self.skip_nl()
                    if self.peek().t == "P" and self.peek().v == "...":
                        self.i += 1
                        expand = True
                    if self.peek().t == "P" and self.peek().v == ",":
                        self.i += 1
                    self.skip_nl()
                self.expect("P", ")")
                return ("call", t.v, args, expand, t.line)
            return ("ref", t.v, t.line)
        if t.t == "P" and t.v == "(":
            e = self.parse_expr()
            self.expect("P", ")")
            return e
        if t.t == "P" and t.v == "[":
            self.skip_nl()
            if self.peek().t == "ID" and self.peek().v == "for":
                return self.parse_for("]")
            items = []
            while not (self.peek().t == "P" and self.peek().v == "]"):
                items.append(self.parse_expr())
                self.skip_nl()
                if self.peek().t == "P" and self.peek().v == ",":
                    self.i += 1
                self.skip_nl()
            self.i += 1
            return ("list", items)
        if t.t == "P" and t.v == "{":
            self.skip_nl()
            if self.peek().t == "ID" and self.peek().v == "for":
                return self.parse_for("}")
            items = []
            while not (self.peek().t == "P" and self.peek().v == "}"):
                kt = self.peek()
                if kt.t == "ID" and self.peek(1).t == "P" and self.peek(1).v in ("=", ":"):
                    self.i += 1
                    key = ("lit", kt.v)
                elif kt.t == "P" and kt.v == "(":
                    key = self.parse_primary()
                else:
                    key = self.parse_primary()
                nt = self.next()
                if not (nt.t == "P" and nt.v in ("=", ":")):
                    self.err("Missing key/value separator: se esperaba '=' o ':'", nt)
                val = self.parse_expr()
                items.append((key, val))
                if self.peek().t == "P" and self.peek().v == ",":
                    self.i += 1
                self.skip_nl()
            self.i += 1
            return ("obj", items)
        self.i -= 1
        self.err(f"Invalid expression\n  Expected the start of an expression, but found {t.v if t.v is not None else 'end of line'!r}.", t)

    def parse_for(self, close):
        self.expect("ID", "for")
        v1 = self.expect("ID").v
        v2 = None
        if self.peek().t == "P" and self.peek().v == ",":
            self.i += 1
            v2 = self.expect("ID").v
        self.expect("ID", "in")
        coll = self.parse_expr()
        self.expect("P", ":")
        e1 = self.parse_expr()
        e2 = None
        if close == "}":
            self.expect("P", "=>")
            e2 = self.parse_expr()
        cond = None
        self.skip_nl()
        if self.peek().t == "ID" and self.peek().v == "if":
            self.i += 1
            cond = self.parse_expr()
        self.skip_nl()
        self.expect("P", close)
        return ("for", close, v1, v2, coll, e1, e2, cond)


def parse_template(s, fname, line):
    if "${" not in s:
        return ("lit", s)
    parts, i = [], 0
    while i < len(s):
        j = s.find("${", i)
        if j < 0:
            parts.append(("lit", s[i:]))
            break
        if j > i:
            parts.append(("lit", s[i:j]))
        k, d = j + 2, 1
        while k < len(s) and d:
            if s[k] == "{":
                d += 1
            elif s[k] == "}":
                d -= 1
            k += 1
        inner = s[j + 2:k - 1]
        p = Parser(inner, fname)
        for t_ in p.toks:
            t_.line = line
        p.toks = [t_ for t_ in p.toks if t_.t != "NL"] if len(p.toks) > 2 else p.toks
        p.toks.append(Tok("EOF", None, line))
        e = p.parse_expr()
        parts.append(e)
        i = k
    if len(parts) == 1 and parts[0][0] != "lit":
        return parts[0]
    return ("tmpl", parts)


def parse(src, fname="main.tf"):
    return Parser(src, fname).parse_body()


# ---------------------------------------------------------------------------------------------- referencias
def refs_of(e, out=None):
    """Lista de rutas referenciadas (p. ej. ['var','x'], ['aws_vpc','this','id'], ['module','vpc','x'])."""
    if out is None:
        out = []
    if not isinstance(e, tuple):
        return out
    k = e[0]
    if k in ("ref", "get", "idx", "splat", "smap"):
        path = _path(e)
        if path:
            out.append(path)
        if k == "idx":
            refs_of(e[2], out)
            refs_of(e[1], out) if not path else None
        return out
    for x in e[1:]:
        if isinstance(x, tuple):
            refs_of(x, out)
        elif isinstance(x, list):
            for y in x:
                if isinstance(y, tuple) and len(y) == 2 and isinstance(y[0], tuple) and isinstance(y[1], tuple) and k == "obj":
                    refs_of(y[0], out)
                    refs_of(y[1], out)
                else:
                    refs_of(y, out)
    return out


def _path(e):
    if e[0] == "ref":
        return [e[1]]
    if e[0] == "get":
        p = _path(e[1])
        return p + [e[2]] if p is not None else None
    if e[0] in ("idx", "splat"):
        return _path(e[1])
    if e[0] == "smap":
        p = _path(e[1])
        return p + [e[2]] if p is not None else None
    return None


# ---------------------------------------------------------------------------------------------- evaluación
def _cidrsubnet(prefix, newbits, netnum):
    net = ipaddress.ip_network(prefix, strict=False)
    return str(list(net.subnets(prefixlen_diff=int(newbits)))[int(netnum)])


def _tostr(v):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, (list, dict)):
        raise HclError("Error: Invalid template interpolation value\n\n  Cannot include the given value in a string template: string required (es una lista u objeto).")
    return str(v)


def _flatten(x):
    out = []
    for i in x:
        out += _flatten(i) if isinstance(i, list) else [i]
    return out


FUNCS = {
    "lower": lambda s: s.lower(), "upper": lambda s: s.upper(), "title": lambda s: s.title(), "trimspace": lambda s: s.strip(),
    "format": lambda f, *a: re.sub(r"%[sdv]", "{}", f).format(*[_tostr(x) for x in a]),
    "join": lambda sep, l: sep.join(_tostr(x) for x in l), "split": lambda sep, s: s.split(sep),
    "length": lambda x: len(x), "merge": lambda *ms: {k: v for m in ms for k, v in (m or {}).items()},
    "concat": lambda *ls: [x for l in ls for x in l], "lookup": lambda m, k, *d: m[k] if k in m else (d[0] if d else (_ for _ in ()).throw(HclError(f'Error: Invalid function argument\n\n  the given object has no attribute "{k}"'))),
    "element": lambda l, i: l[int(i) % len(l)], "cidrsubnet": _cidrsubnet, "toset": lambda l: sorted(set(l), key=str), "tolist": lambda l: list(l),
    "tomap": lambda m: dict(m), "keys": lambda m: sorted(m.keys()), "values": lambda m: [m[k] for k in sorted(m)], "replace": lambda s, a, b: s.replace(a, b),
    "substr": lambda s, o, l: s[int(o):int(o) + int(l)] if int(l) >= 0 else s[int(o):], "coalesce": lambda *a: next((x for x in a if x not in (None, "")), None),
    "min": lambda *a: min(a), "max": lambda *a: max(a), "abs": abs, "contains": lambda l, x: x in l, "flatten": lambda l: _flatten(l),
    "range": lambda *a: list(range(*[int(x) for x in a])), "jsonencode": lambda v: json.dumps(v, separators=(",", ":")),
    "jsondecode": lambda s: json.loads(s), "base64encode": lambda s: base64.b64encode(s.encode()).decode(), "base64decode": lambda s: base64.b64decode(s).decode(),
    "md5": lambda s: hashlib.md5(s.encode()).hexdigest(), "sha256": lambda s: hashlib.sha256(s.encode()).hexdigest(),
    "startswith": lambda s, p: s.startswith(p), "endswith": lambda s, p: s.endswith(p), "distinct": lambda l: list(dict.fromkeys(l)),
    "zipmap": lambda ks, vs: dict(zip(ks, vs)), "tostring": lambda v: _tostr(v), "tonumber": lambda v: float(v) if "." in str(v) else int(v),
    "can": None, "try": None, "file": None, "templatefile": None, "one": lambda l: l[0] if l else None, "sort": lambda l: sorted(l),
    "regex": lambda p, s: re.search(p, s).group(0), "trim": lambda s, c: s.strip(c), "chomp": lambda s: s.rstrip("\n"), "reverse": lambda l: list(reversed(l)),
    "timestamp": None, "uuid": None, "sum": lambda l: sum(l), "alltrue": lambda l: all(l), "anytrue": lambda l: any(l),
    "nonsensitive": lambda v: v, "sensitive": lambda v: v, "formatlist": lambda f, l: [re.sub(r"%[sdv]", "{}", f).format(_tostr(x)) for x in l],
}


class Scope:
    """Contexto de evaluación: resolve(path_root, rest_expr) lo implementa el motor."""

    def __init__(self, resolver, fname="", locals_=None, read_file=None):
        self.resolver = resolver
        self.fname = fname
        self.local = locals_ or {}
        self.read_file = read_file


def evaluate(e, sc):
    k = e[0]
    if k == "lit":
        return e[1]
    if k == "tmpl":
        vals = [evaluate(p, sc) for p in e[1]]
        if any(v is UNKNOWN for v in vals):
            return UNKNOWN
        return "".join(_tostr(v) for v in vals)
    if k == "list":
        return [evaluate(x, sc) for x in e[1]]
    if k == "obj":
        out = {}
        for ke, ve in e[1]:
            key = evaluate(ke, sc) if ke[0] != "ref" else ke[1]
            out[_tostr(key)] = evaluate(ve, sc)
        return out
    if k == "ref":
        if e[1] in sc.local:
            return sc.local[e[1]]
        return sc.resolver([e[1]], e[2] if len(e) > 2 else 0)
    if k in ("get", "idx", "splat"):
        # rutas que el motor debe resolver de golpe (recurso.nombre[...] etc.) se piden con resolver()
        if k == "get":
            base = evaluate(e[1], sc)
            if base is UNKNOWN:
                return UNKNOWN
            if isinstance(base, dict):
                if e[2] not in base:
                    raise HclError(f'Error: Unsupported attribute\n\n  on {sc.fname}: This object does not have an attribute named "{e[2]}".')
                return base[e[2]]
            if isinstance(base, list):
                raise HclError(f'Error: Unsupported attribute\n\n  on {sc.fname}: Can\'t access attributes on a list of objects. Did you mean to access attribute "{e[2]}" for a specific element of the list, or across all elements of the list (usa [*].{e[2]} o [count.index])?')
            raise HclError(f'Error: Unsupported attribute\n\n  on {sc.fname}: Can\'t access attribute "{e[2]}" on a primitive value.')
        if k == "idx":
            base = evaluate(e[1], sc)
            key = evaluate(e[2], sc)
            if base is UNKNOWN or key is UNKNOWN:
                return UNKNOWN
            try:
                if isinstance(base, list):
                    return base[int(key)]
                return base[_tostr(key)]
            except (IndexError, KeyError, ValueError, TypeError):
                raise HclError(f"Error: Invalid index\n\n  on {sc.fname}: The given key does not identify an element in this collection value ({_tostr(key) if not isinstance(key, (list, dict)) else key}).")
        if k == "splat":
            base = evaluate(e[1], sc)
            if isinstance(base, dict) and not isinstance(base, list):
                base = [base] if not all(isinstance(v, dict) for v in base.values()) or "id" in base else list(base.values())
            return base if isinstance(base, list) else ([] if base is None else [base])
    if k == "smap":
        base = evaluate(e[1], sc)
        if base is UNKNOWN:
            return UNKNOWN
        out = []
        for x in base:
            if x is UNKNOWN:
                out.append(UNKNOWN)
            elif not isinstance(x, dict) or e[2] not in x:
                raise HclError(f'Error: Unsupported attribute\n\n  on {sc.fname}: This object does not have an attribute named "{e[2]}".')
            else:
                out.append(x[e[2]])
        return out
    if k == "call":
        name, args, expand = e[1], e[2], e[3]
        if name not in FUNCS:
            raise HclError(f'Error: Call to unknown function\n\n  on {sc.fname} line {e[4]}:\n  There is no function named "{name}".')
        if name in ("try", "can"):
            for a in args:
                try:
                    v = evaluate(a, sc)
                    return True if name == "can" else v
                except Fail:
                    continue
            if name == "can":
                return False
            raise HclError("Error: Invalid function argument\n\n  no expression succeeded (try)")
        vals = [evaluate(a, sc) for a in args]
        if expand and vals:
            vals = vals[:-1] + list(vals[-1])
        if name == "file":
            return sc.read_file(vals[0]) if sc.read_file else ""
        if name == "templatefile":
            txt = sc.read_file(vals[0]) if sc.read_file else ""
            return re.sub(r"\$\{\s*(\w+)\s*\}", lambda m: _tostr(vals[1].get(m.group(1), "")), txt)
        if name == "timestamp":
            from ..util import now_iso
            return now_iso()
        if name == "uuid":
            import uuid
            return str(uuid.uuid4())
        if any(is_unknown(v) for v in vals) and name not in ("length", "concat", "merge", "jsonencode"):
            return UNKNOWN
        if name in ("length",) and is_unknown(vals[0]) and not isinstance(vals[0], (list, dict)):
            return UNKNOWN
        if name == "jsonencode" and is_unknown(vals[0]):
            return UNKNOWN
        try:
            return FUNCS[name](*vals)
        except HclError:
            raise
        except Exception as ex:  # noqa: BLE001
            raise HclError(f'Error: Invalid function argument\n\n  on {sc.fname} line {e[4]}, in call to {name}():\n  {type(ex).__name__}: {ex}')
    if k == "not":
        v = evaluate(e[1], sc)
        return UNKNOWN if v is UNKNOWN else (not v)
    if k == "neg":
        v = evaluate(e[1], sc)
        return UNKNOWN if v is UNKNOWN else -v
    if k == "cond":
        c = evaluate(e[1], sc)
        if c is UNKNOWN:
            return UNKNOWN
        return evaluate(e[2] if c else e[3], sc)
    if k == "bin":
        op = e[1]
        a = evaluate(e[2], sc)
        if op == "&&" and a is False:
            return False
        if op == "||" and a is True:
            return True
        b = evaluate(e[3], sc)
        if a is UNKNOWN or b is UNKNOWN:
            return UNKNOWN
        try:
            if op in ("+", "-", "*", "/", "%"):
                a, b = _num(a), _num(b)
            return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b, "==": lambda: a == b,
                    "!=": lambda: a != b, "<": lambda: a < b, ">": lambda: a > b, "<=": lambda: a <= b, ">=": lambda: a >= b,
                    "&&": lambda: bool(a and b), "||": lambda: bool(a or b)}[op]()
        except (TypeError, ValueError):
            raise HclError(f"Error: Invalid operand\n\n  on {sc.fname}: Unsuitable value for operator {op!r}: a number is required.")
    if k == "for":
        _, close, v1, v2, coll, e1, e2, cond = e
        c = evaluate(coll, sc)
        if c is UNKNOWN:
            return UNKNOWN
        items = list(c.items()) if isinstance(c, dict) else list(enumerate(c))
        res = [] if close == "]" else {}
        for key, val in items:
            loc = dict(sc.local)
            if v2:
                loc[v1], loc[v2] = key, val
            else:
                loc[v1] = val
            sub = Scope(sc.resolver, sc.fname, loc, sc.read_file)
            if cond is not None and not evaluate(cond, sub):
                continue
            if close == "]":
                res.append(evaluate(e1, sub))
            else:
                res[_tostr(evaluate(e1, sub))] = evaluate(e2, sub)
        return res
    raise HclError(f"Error: expresión no soportada por el simulador ({k})")


def _num(v):
    if isinstance(v, bool):
        raise TypeError
    if isinstance(v, (int, float)):
        return v
    s = str(v)
    return float(s) if "." in s else int(s)


# ---------------------------------------------------------------------------------------------- render
def render_value(v, indent=0):
    """Formato «terraform show/plan» para un valor."""
    pad = " " * indent
    if v is UNKNOWN:
        return "(known after apply)"
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return _tostr(v)
    if isinstance(v, str):
        if "\n" in v:
            return "<<-EOT\n" + "\n".join(pad + "    " + l_ for l_ in v.rstrip("\n").split("\n")) + "\n" + pad + "  EOT"
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        if not v:
            return "[]"
        return "[\n" + "".join(f"{pad}    {render_value(x, indent + 4)},\n" for x in v) + pad + "  ]"
    if isinstance(v, dict):
        if not v:
            return "{}"
        w = max(len(_key(k)) for k in v)
        return "{\n" + "".join(f"{pad}    {_key(k).ljust(w)} = {render_value(x, indent + 4)}\n" for k, x in v.items()) + pad + "  }"
    return str(v)


def _key(k):
    return k if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_\-]*", k) else json.dumps(k)


# ---------------------------------------------------------------------------------------------- fmt
def fmt(src):
    """Formateo canónico aproximado: sangría de 2 por nivel de anidamiento por línea y '=' alineados en atributos consecutivos."""
    out_lines = []
    frames = []
    lines = src.replace("\t", "  ").split("\n")
    in_heredoc = None
    group = []

    def flush_group():
        if not group:
            return
        w = max(len(k) for _, k, _ in group)
        for ind, k, v in group:
            out_lines.append(f"{ind}{k.ljust(w)} = {v}")
        group.clear()
    for raw in lines:
        if in_heredoc:
            out_lines.append(raw)
            if raw.strip() == in_heredoc:
                in_heredoc = None
            continue
        s = raw.strip()
        if not s:
            flush_group()
            out_lines.append("")
            continue
        strless = re.sub(r'"(?:[^"\\]|\\.)*"', '""', s)
        if strless.startswith("#") or strless.startswith("//"):
            strless = ""
        lead = re.match(r"^[\}\]\)]*", strless).group(0)
        sim = list(frames)
        closed = 0
        for _ in lead:
            if sim:
                sim[-1] -= 1
                if sim[-1] == 0:
                    sim.pop()
                    closed += 1
        ind = "  " * (len(frames) - closed)
        pending = 0
        for ch in strless:
            if ch in "{[(":
                pending += 1
            elif ch in "}])":
                if pending:
                    pending -= 1
                elif frames:
                    frames[-1] -= 1
                    if frames[-1] == 0:
                        frames.pop()
        m = re.match(r'^([A-Za-z_][\w\-]*|"[^"]+")\s*=\s*(.*)$', s)
        if m and not s.startswith("#") and not pending and not m.group(2).startswith("="):
            group.append((ind, m.group(1), m.group(2)))
        else:
            flush_group()
            if m and not s.startswith("#") and not m.group(2).startswith("="):
                out_lines.append(f"{ind}{m.group(1)} = {m.group(2)}")
            else:
                out_lines.append(ind + s)
        if pending:
            frames.append(pending)
        hd = re.search(r"<<-?([A-Za-z_]+)\s*$", s)
        if hd:
            flush_group()
            in_heredoc = hd.group(1)
    flush_group()
    text = "\n".join(out_lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip("\n") + "\n"
    return text
