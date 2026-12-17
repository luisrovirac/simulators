"""Ejecución aislada de código Python de los usuarios (python -c, scripts, pytest, carga de apps FastAPI/Flask).

El código vive en el VFS (SQLite) y lo escribe el usuario, así que NUNCA se ejecuta en el proceso del simulador:
se lanza un subproceso `python -I` con límite de tiempo, el AST se valida (sin atributos/nombres dunder ni
privados, sin imports fuera de una lista blanca) y los builtins están recortados. Los módulos de terceros
(fastapi, pydantic, flask, pytest, numpy...) son *shims* mínimos implementados aquí, y sólo se pueden importar
si el paquete correspondiente está instalado (pip) en el entorno activo.
"""
import json
import subprocess
import sys

TIMEOUT = 8

RUNNER = r'''
import ast, io, json, math as _math, posixpath, re as _re, sys, time, types, traceback
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (768 * 1024 * 1024, 768 * 1024 * 1024))
except Exception:
    pass

REQ = json.loads(sys.stdin.read())
FILES = REQ.get("files", {})
INSTALLED = set(p.lower() for p in REQ.get("installed", []))
PATHS = REQ.get("paths", [])
CWD = REQ.get("cwd", "/")
OUT = io.StringIO()
WRITES = {}
STEPS = [0]
STEP_LIMIT = 4000000
COV = {}
COV_PREFIX = REQ.get("cov_prefix")


class SandboxError(Exception):
    def __init__(self, msg, lineno=0, filename=""):
        super().__init__(msg)
        self.msg, self.lineno, self.filename = msg, lineno, filename


PKG_FOR = {"fastapi": "fastapi", "pydantic": "pydantic", "flask": "flask", "pytest": "pytest", "numpy": "numpy",
           "pandas": "pandas", "requests": "requests", "httpx": "httpx", "starlette": "starlette", "django": "django",
           "mlflow": "mlflow", "sklearn": "scikit-learn", "sqlalchemy": "sqlalchemy", "anthropic": "anthropic"}
STDLIB_SHIMS = {"math", "decimal", "dataclasses", "typing", "datetime", "json", "re", "enum", "functools", "collections",
                "statistics", "random", "string", "itertools", "os", "sys", "uuid", "time", "logging", "abc", "__future__"}
BANNED_ATTRS = {"format", "format_map", "mro", "gi_frame", "gi_code", "f_globals", "f_locals", "f_back", "f_builtins",
                "cr_frame", "cr_code", "tb_frame", "tb_next", "ag_frame", "co_code", "func_globals"}


def check(tree, filename):
    for node in ast.walk(tree):
        ln = getattr(node, "lineno", 0)
        if isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in BANNED_ATTRS):
            raise SandboxError(f"(simulador) acceso al atributo '{node.attr}' no permitido en el sandbox", ln, filename)
        if isinstance(node, ast.Name) and node.id.startswith("__") and node.id not in ("__name__", "__file__"):
            raise SandboxError(f"(simulador) el nombre '{node.id}' no está permitido en el sandbox", ln, filename)
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            for n in node.names:
                if n.startswith("__"):
                    raise SandboxError("(simulador) nombre no permitido", ln, filename)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Pow, ast.LShift)):
            if isinstance(node.right, ast.Constant) and isinstance(node.right.value, (int, float)) and node.right.value > 4096:
                raise SandboxError("(simulador) exponente demasiado grande para el sandbox", ln, filename)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
            for side in (node.left, node.right):
                if isinstance(side, ast.Constant) and isinstance(side.value, int) and side.value > 5_000_000:
                    raise SandboxError("(simulador) multiplicación demasiado grande para el sandbox", ln, filename)


class AssertRewriter(ast.NodeTransformer):
    def visit_Assert(self, node):
        t = node.test
        src = ast.unparse(t)
        if isinstance(t, ast.Compare) and len(t.ops) == 1:
            op = type(t.ops[0]).__name__
            call = ast.Call(func=ast.Name("_sim_cmp", ast.Load()),
                            args=[t.left, ast.Constant(op), t.comparators[0], ast.Constant(ast.unparse(t.left)),
                                  node.msg or ast.Constant(None)], keywords=[])
        else:
            call = ast.Call(func=ast.Name("_sim_true", ast.Load()), args=[t, ast.Constant(src), node.msg or ast.Constant(None)], keywords=[])
        new = ast.Expr(call)
        return ast.copy_location(new, node)


def _sim_cmp(left, op, right, left_src, msg):
    ok = {"Eq": lambda a, b: a == b, "NotEq": lambda a, b: a != b, "Lt": lambda a, b: a < b, "LtE": lambda a, b: a <= b,
          "Gt": lambda a, b: a > b, "GtE": lambda a, b: a >= b, "In": lambda a, b: a in b, "NotIn": lambda a, b: a not in b,
          "Is": lambda a, b: a is b, "IsNot": lambda a, b: a is not b}[op](left, right)
    if not ok:
        sym = {"Eq": "==", "NotEq": "!=", "Lt": "<", "LtE": "<=", "Gt": ">", "GtE": ">=", "In": "in", "NotIn": "not in", "Is": "is", "IsNot": "is not"}[op]
        text = (f"{msg}\nassert " if msg else "assert ") + f"{left!r} {sym} {right!r}"
        if "(" in left_src:
            text += f"\n +  where {left!r} = {left_src}"
        raise AssertionError(text)


def _sim_true(value, src, msg):
    if not value:
        raise AssertionError((f"{msg}\n" if msg else "") + f"assert {src}")


# ------------------------------------------------------------------ shims de módulos
def ns(name, **kw):
    m = types.ModuleType(name)
    for k, v in kw.items():
        setattr(m, k, v)
    return m


def _print(*a, sep=" ", end="\n", file=None, flush=False):
    OUT.write(sep.join(str(x) for x in a) + end)


class VFile:
    def __init__(self, path, mode):
        self.path, self.mode = path, mode
        if "r" in mode:
            if path in WRITES:
                self.buf = io.StringIO(WRITES[path])
            elif path in FILES:
                self.buf = io.StringIO(FILES[path])
            else:
                raise FileNotFoundError(2, "No such file or directory", path)
        else:
            self.buf = io.StringIO(WRITES.get(path, FILES.get(path, "")) if "a" in mode else "")
            if "a" in mode:
                self.buf.seek(0, 2)

    def read(self, *a):
        return self.buf.read(*a)

    def readline(self):
        return self.buf.readline()

    def readlines(self):
        return self.buf.readlines()

    def write(self, s):
        return self.buf.write(s)

    def writelines(self, ls):
        for l in ls:
            self.buf.write(l)

    def __iter__(self):
        return iter(self.buf.getvalue().splitlines(True))

    def close(self):
        if "r" not in self.mode:
            WRITES[self.path] = self.buf.getvalue()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def _open(path, mode="r", encoding=None, newline=None):
    if "b" in mode:
        raise OSError("(simulador) modo binario no soportado en el sandbox")
    return VFile(posixpath.normpath(posixpath.join(CWD, str(path))), mode)


class _Decimal(float):
    def __new__(cls, v="0"):
        return float.__new__(cls, str(v))

    def quantize(self, q, rounding=None):
        digits = len(str(q).split(".")[1]) if "." in str(q) else 0
        f = 10 ** digits
        return _Decimal(_math.floor(float(self) * f + 0.5) / f)


def _dataclass(cls=None, **kw):
    def wrap(c):
        fields = list(getattr(c, "__annotations__", {}).keys())
        defaults = {f: c.__dict__[f] for f in fields if f in c.__dict__}

        def __init__(self, *args, **kwargs):
            for i, f in enumerate(fields):
                if i < len(args):
                    v = args[i]
                elif f in kwargs:
                    v = kwargs[f]
                elif f in defaults:
                    v = defaults[f]
                    if isinstance(v, _Field):
                        v = v.factory() if v.factory else v.default
                else:
                    raise TypeError(f"{c.__name__}.__init__() missing 1 required positional argument: '{f}'")
                setattr(self, f, v)
            if hasattr(self, "__post_init__"):
                self.__post_init__()

        def __repr__(self):
            return f"{c.__name__}(" + ", ".join(f"{f}={getattr(self, f)!r}" for f in fields) + ")"

        def __eq__(self, other):
            return type(self) is type(other) and all(getattr(self, f) == getattr(other, f) for f in fields)
        c.__init__, c.__repr__, c.__eq__ = __init__, __repr__, __eq__
        return c
    return wrap(cls) if cls else wrap


class _Field:
    def __init__(self, default=None, default_factory=None):
        self.default, self.factory = default, default_factory


class _Any:
    def __getitem__(self, k):
        return self

    def __call__(self, *a, **k):
        return a[0] if a else None


_ANY = _Any()


class _Enum:
    pass


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs)


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


class _Arr:
    def __init__(self, data):
        self.data = [float(x) if isinstance(x, (int, float)) else x for x in data]

    def _op(self, o, f):
        if isinstance(o, _Arr):
            return _Arr([f(a, b) for a, b in zip(self.data, o.data)])
        return _Arr([f(a, o) for a in self.data])

    def __add__(self, o): return self._op(o, lambda a, b: a + b)
    def __sub__(self, o): return self._op(o, lambda a, b: a - b)
    def __mul__(self, o): return self._op(o, lambda a, b: a * b)
    def __truediv__(self, o): return self._op(o, lambda a, b: a / b)
    __radd__, __rmul__ = __add__, __mul__
    def __gt__(self, o): return self._op(o, lambda a, b: a > b)
    def __lt__(self, o): return self._op(o, lambda a, b: a < b)
    def __len__(self): return len(self.data)
    def __iter__(self): return iter(self.data)
    def __getitem__(self, i):
        if isinstance(i, _Arr):
            return _Arr([a for a, keep in zip(self.data, i.data) if keep])
        return self.data[i]
    def sum(self): return sum(self.data)
    def mean(self): return _mean(self.data)
    def max(self): return max(self.data)
    def min(self): return min(self.data)
    def std(self):
        m = self.mean()
        return _math.sqrt(sum((x - m) ** 2 for x in self.data) / len(self.data))
    def tolist(self): return list(self.data)
    @property
    def shape(self): return (len(self.data),)
    def __repr__(self):
        return "array([" + ", ".join(f"{x:g}." if isinstance(x, float) and x == int(x) else repr(x) for x in self.data) + "])"


def _np_module():
    return ns("numpy", array=lambda d: _Arr(d), mean=lambda a: _mean(list(a)), sum=lambda a: sum(list(a)),
              sqrt=lambda x: _Arr([_math.sqrt(v) for v in x]) if isinstance(x, _Arr) else _math.sqrt(x),
              arange=lambda *a: _Arr(range(*a)), zeros=lambda n: _Arr([0.0] * int(n)), ones=lambda n: _Arr([1.0] * int(n)),
              median=lambda a: _median(list(a)), std=lambda a: _Arr(list(a)).std(), pi=_math.pi, __version__="2.2.0")


# ------------------------------------------------------------------ pydantic
class ValidationError(ValueError):
    pass


class _FieldInfo:
    def __init__(self, default=..., **kw):
        self.default, self.kw = default, kw


def Field(default=..., **kw):
    return _FieldInfo(default, **kw)


def _ann(cls):
    out = {}
    for k in reversed(cls.__mro__):
        out.update(getattr(k, "__annotations__", {}) or {})
    return out


def _coerce(name, typ, v):
    if typ in (int, float, str, bool) and v is not None:
        if typ is int and isinstance(v, str) and v.lstrip("-").isdigit():
            return int(v)
        if typ is float and isinstance(v, (int, str)):
            try:
                return float(v)
            except ValueError:
                pass
        if typ is bool and isinstance(v, bool) or typ is not bool and isinstance(v, typ) and not isinstance(v, bool):
            return v
        if typ is float and isinstance(v, float):
            return v
        kind = {int: "int_parsing", float: "float_parsing", str: "string_type", bool: "bool_parsing"}[typ]
        raise ValidationError(f"1 validation error\n{name}\n  Input should be a valid {typ.__name__} [type={kind}, input_value={v!r}]")
    if isinstance(typ, type) and issubclass(typ, BaseModel) and isinstance(v, dict):
        return typ(**v)
    return v


class BaseModel:
    def __init__(self, **data):
        cls = type(self)
        for name, typ in _ann(cls).items():
            default = getattr(cls, name, ...)
            info = default if isinstance(default, _FieldInfo) else None
            if info:
                default = info.default
            if name in data:
                v = _coerce(name, typ, data[name])
            elif default is not ...:
                v = default
            else:
                raise ValidationError(f"1 validation error for {cls.__name__}\n{name}\n  Field required [type=missing, input_value={data!r}]")
            if info:
                for k, lim in info.kw.items():
                    bad = (k == "gt" and not v > lim) or (k == "ge" and not v >= lim) or (k == "lt" and not v < lim) or \
                          (k == "le" and not v <= lim) or (k == "min_length" and len(v) < lim) or (k == "max_length" and len(v) > lim)
                    if bad:
                        raise ValidationError(f"1 validation error for {cls.__name__}\n{name}\n  Input should satisfy {k}={lim} [input_value={v!r}]")
            object.__setattr__(self, name, v)

    def model_dump(self):
        out = {}
        for k in _ann(type(self)):
            v = getattr(self, k)
            out[k] = v.model_dump() if isinstance(v, BaseModel) else v
        return out
    dict = model_dump

    def model_dump_json(self):
        return json.dumps(self.model_dump())

    def __eq__(self, o):
        return type(self) is type(o) and self.model_dump() == o.model_dump()

    def __repr__(self):
        return f"{type(self).__name__}(" + ", ".join(f"{k}={v!r}" for k, v in self.model_dump().items()) + ")"


# ------------------------------------------------------------------ fastapi / flask
class HTTPException(Exception):
    def __init__(self, status_code, detail=None, headers=None):
        super().__init__(detail)
        self.status_code, self.detail = status_code, detail


class Route:
    def __init__(self, method, path, fn, status_code=200):
        self.method, self.path, self.fn, self.status_code = method, path, fn, status_code
        self.regex = _re.compile("^" + _re.sub(r"\{(\w+)(?::\w+)?\}|<(?:\w+:)?(\w+)>", lambda m: f"(?P<{m.group(1) or m.group(2)}>[^/]+)", path) + "$")


class _Router:
    def __init__(self, prefix="", tags=None, **kw):
        self.prefix, self.routes = prefix, []

    def _add(self, method, path, kw):
        def deco(fn):
            self.routes.append(Route(method, self.prefix + path, fn, kw.get("status_code", 201 if False else 200)))
            return fn
        return deco

    def get(self, path, **kw): return self._add("GET", path, kw)
    def post(self, path, **kw): return self._add("POST", path, kw)
    def put(self, path, **kw): return self._add("PUT", path, kw)
    def delete(self, path, **kw): return self._add("DELETE", path, kw)
    def patch(self, path, **kw): return self._add("PATCH", path, kw)

    def include_router(self, router, prefix="", **kw):
        for r in router.routes:
            self.routes.append(Route(r.method, prefix + r.path, r.fn, r.status_code))


class FastAPI(_Router):
    def __init__(self, title="FastAPI", version="0.1.0", **kw):
        super().__init__()
        self.title, self.version = title, version
        self.kind = "fastapi"


class APIRouter(_Router):
    pass


def Depends(dep=None):
    return dep


def Query(default=None, **kw):
    return default


class Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)
        self.data = self.text.encode()

    def json(self):
        return self._payload

    def get_json(self):
        return self._payload


def _call_route(app, method, url, body=None, params=None):
    path, _, qs = url.partition("?")
    params = dict(params or {})
    for part in filter(None, qs.split("&")):
        k, _, v = part.partition("=")
        params[k] = v
    allowed = False
    for r in app.routes:
        m = r.regex.match(path)
        if not m:
            continue
        if r.method != method:
            allowed = True
            continue
        fn = r.fn
        code = fn.__code__
        names = code.co_varnames[:code.co_argcount]
        ann = getattr(fn, "__annotations__", {})
        defaults = fn.__defaults__ or ()
        dmap = dict(zip(names[len(names) - len(defaults):], defaults))
        kwargs, errors = {}, []
        for n in names:
            typ = ann.get(n)
            if n in m.groupdict():
                raw = m.group(n)
                try:
                    kwargs[n] = int(raw) if typ is int else float(raw) if typ is float else raw
                except ValueError:
                    errors.append({"type": "int_parsing", "loc": ["path", n], "msg": "Input should be a valid integer, unable to parse string as an integer", "input": raw})
            elif isinstance(typ, type) and issubclass(typ, BaseModel):
                try:
                    kwargs[n] = typ(**(body or {}))
                except ValidationError as e:
                    errors.append({"type": "validation", "loc": ["body", n], "msg": str(e).splitlines()[-1].strip()})
            elif n in params:
                raw = params[n]
                kwargs[n] = int(raw) if typ is int and str(raw).lstrip("-").isdigit() else float(raw) if typ is float else raw
            elif n in dmap:
                kwargs[n] = dmap[n]
            elif getattr(app, "kind", "") == "fastapi":
                errors.append({"type": "missing", "loc": ["query", n], "msg": "Field required"})
        if errors:
            return Response(422, {"detail": errors})
        try:
            res = fn(**kwargs)
        except HTTPException as e:
            return Response(e.status_code, {"detail": e.detail})
        status = r.status_code
        if isinstance(res, tuple) and len(res) == 2 and isinstance(res[1], int):
            res, status = res
        if isinstance(res, BaseModel):
            res = res.model_dump()
        if isinstance(res, list):
            res = [x.model_dump() if isinstance(x, BaseModel) else x for x in res]
        return Response(status, res)
    if allowed:
        return Response(405, {"detail": "Method Not Allowed"})
    return Response(404, {"detail": "Not Found"})


class TestClient:
    __test__ = False

    def __init__(self, app, **kw):
        if "httpx" not in INSTALLED:
            raise RuntimeError("The starlette.testclient module requires the httpx package to be installed.\nYou can install this with:\n    $ pip install httpx\n")
        self.app = app

    def get(self, url, params=None, **kw): return _call_route(self.app, "GET", url, None, params)
    def post(self, url, json=None, **kw): return _call_route(self.app, "POST", url, json)
    def put(self, url, json=None, **kw): return _call_route(self.app, "PUT", url, json)
    def patch(self, url, json=None, **kw): return _call_route(self.app, "PATCH", url, json)
    def delete(self, url, **kw): return _call_route(self.app, "DELETE", url)


class Flask(_Router):
    def __init__(self, name="app", **kw):
        super().__init__()
        self.kind, self.name, self.config = "flask", name, {}

    def route(self, path, methods=None, **kw):
        def deco(fn):
            for m in methods or ["GET"]:
                self.routes.append(Route(m.upper(), path, fn))
            return fn
        return deco

    def test_client(self):
        app = self

        class C:
            def get(self, url, **kw): return _call_route(app, "GET", url)
            def post(self, url, json=None, **kw): return _call_route(app, "POST", url, json)
        return C()

    def run(self, *a, **k):
        OUT.write(f" * Serving Flask app '{self.name}'\n * Debug mode: off\n * Running on http://127.0.0.1:5000\n")


def jsonify(*a, **k):
    return a[0] if a else k


# ------------------------------------------------------------------ pytest
class _Raises:
    def __init__(self, exc, match=None):
        self.exc, self.match, self.value = exc, match, None

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if et is None:
            raise AssertionError(f"DID NOT RAISE <class '{self.exc.__name__}'>")
        if not issubclass(et, self.exc):
            return False
        if self.match and not _re.search(self.match, str(ev)):
            raise AssertionError(f"Regex pattern did not match.\n Regex: {self.match!r}\n Input: {str(ev)!r}")
        self.value = ev
        return True


class _Approx:
    def __init__(self, v, rel=1e-6, abs=1e-12):
        self.v, self.rel, self.abs = v, rel, abs

    def __eq__(self, o):
        return _math.isclose(o, self.v, rel_tol=self.rel, abs_tol=self.abs)

    def __repr__(self):
        return f"{self.v} ± {max(self.abs, abs(self.v) * self.rel):.1e}"


FIXTURES = {}


class _Skip(Exception):
    pass


class _Mark:
    def parametrize(self, names, values, ids=None):
        def deco(fn):
            fn.sim_params = ([n.strip() for n in names.split(",")] if isinstance(names, str) else list(names), list(values))
            return fn
        return deco

    def skip(self, reason=""):
        def deco(fn):
            fn.sim_skip = reason or "unconditional skip"
            return fn
        return deco

    def skipif(self, cond, reason=""):
        def deco(fn):
            if cond:
                fn.sim_skip = reason
            return fn
        return deco

    def xfail(self, reason=""):
        def deco(fn):
            fn.sim_xfail = reason
            return fn
        return deco

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *a, **k: (a[0] if a and callable(a[0]) and not k else (lambda fn: fn))


def _fixture(fn=None, **kw):
    def reg(f):
        FIXTURES[f.__name__] = f
        return f
    return reg(fn) if callable(fn) else reg


def _pt_skip(reason=""):
    raise _Skip(reason)


def _pt_fail(msg=""):
    raise AssertionError(msg)


def shim(name):
    if name == "math":
        return _math
    if name == "decimal":
        return ns("decimal", Decimal=_Decimal, ROUND_HALF_UP="ROUND_HALF_UP")
    if name == "dataclasses":
        return ns("dataclasses", dataclass=_dataclass, field=lambda default=None, default_factory=None, **k: _Field(default, default_factory))
    if name == "typing":
        return ns("typing", **{k: _ANY for k in ("List", "Dict", "Optional", "Union", "Any", "Tuple", "Iterable", "Callable", "Set", "Literal", "Annotated")})
    if name == "__future__":
        return ns("__future__", annotations=None)
    if name == "datetime":
        import datetime as d
        return ns("datetime", date=d.date, datetime=d.datetime, timedelta=d.timedelta, timezone=d.timezone)
    if name == "json":
        return ns("json", dumps=lambda o, indent=None, sort_keys=False, ensure_ascii=True, default=None: json.dumps(o, indent=indent, sort_keys=sort_keys, ensure_ascii=ensure_ascii),
                  loads=json.loads, load=lambda f: json.loads(f.read()), dump=lambda o, f, indent=None: f.write(json.dumps(o, indent=indent)))
    if name == "re":
        return ns("re", compile=_re.compile, match=_re.match, search=_re.search, findall=_re.findall, sub=_re.sub,
                  fullmatch=_re.fullmatch, split=_re.split, IGNORECASE=_re.IGNORECASE, I=_re.I, M=_re.M)
    if name == "enum":
        import enum
        return ns("enum", Enum=enum.Enum, IntEnum=enum.IntEnum, auto=enum.auto)
    if name == "functools":
        import functools
        return ns("functools", reduce=functools.reduce, partial=functools.partial, lru_cache=functools.lru_cache, wraps=functools.wraps)
    if name == "collections":
        import collections
        return ns("collections", Counter=collections.Counter, defaultdict=collections.defaultdict, OrderedDict=collections.OrderedDict,
                  namedtuple=collections.namedtuple, deque=collections.deque)
    if name == "itertools":
        import itertools
        return ns("itertools", chain=itertools.chain, product=itertools.product, groupby=itertools.groupby, islice=itertools.islice,
                  count=itertools.count, combinations=itertools.combinations, permutations=itertools.permutations)
    if name == "statistics":
        return ns("statistics", mean=_mean, median=_median)
    if name == "random":
        import random
        r = random.Random(42)
        return ns("random", randint=r.randint, choice=r.choice, random=r.random, shuffle=r.shuffle, seed=lambda *a: None, uniform=r.uniform)
    if name == "string":
        import string
        return ns("string", ascii_letters=string.ascii_letters, digits=string.digits, ascii_lowercase=string.ascii_lowercase, ascii_uppercase=string.ascii_uppercase)
    if name == "uuid":
        import uuid
        return ns("uuid", uuid4=uuid.uuid4)
    if name == "time":
        return ns("time", time=time.time, sleep=lambda s: None, perf_counter=time.perf_counter)
    if name == "logging":
        class _L:
            def __getattr__(self, n):
                if n.startswith("_"):
                    raise AttributeError(n)
                return lambda *a, **k: OUT.write(f"{n.upper()}:root:{a[0] % a[1:] if len(a) > 1 else (a[0] if a else '')}\n") if n in ("info", "warning", "error", "debug", "critical") else None
        lg = _L()
        return ns("logging", getLogger=lambda *a: lg, basicConfig=lambda **k: None, INFO=20, DEBUG=10, WARNING=30, ERROR=40,
                  info=lg.info, warning=lg.warning, error=lg.error)
    if name == "abc":
        return ns("abc", ABC=object, abstractmethod=lambda f: f)
    if name == "os":
        envs = REQ.get("env", {})
        return ns("os", getenv=lambda k, d=None: envs.get(k, d), environ=dict(envs), path=ns("os.path", join=posixpath.join, basename=posixpath.basename,
                  dirname=posixpath.dirname, exists=lambda p: posixpath.normpath(posixpath.join(CWD, p)) in FILES), getcwd=lambda: CWD, sep="/")
    if name == "sys":
        return ns("sys", argv=REQ.get("argv", []), version=REQ.get("pyver", "3.10.12"), platform="linux", exit=_exit, stdout=ns("stdout", write=OUT.write))
    if name == "fastapi":
        m = ns("fastapi", FastAPI=FastAPI, APIRouter=APIRouter, HTTPException=HTTPException, Depends=Depends, Query=Query, Path=Query, Body=Query,
               status=ns("fastapi.status", HTTP_200_OK=200, HTTP_201_CREATED=201, HTTP_204_NO_CONTENT=204, HTTP_400_BAD_REQUEST=400,
                         HTTP_404_NOT_FOUND=404, HTTP_409_CONFLICT=409, HTTP_422_UNPROCESSABLE_ENTITY=422))
        m.testclient = ns("fastapi.testclient", TestClient=TestClient)
        return m
    if name == "starlette":
        return ns("starlette", testclient=ns("starlette.testclient", TestClient=TestClient))
    if name == "pydantic":
        return ns("pydantic", BaseModel=BaseModel, Field=Field, ValidationError=ValidationError)
    if name == "flask":
        return ns("flask", Flask=Flask, jsonify=jsonify, request=ns("request", args={}, json=None))
    if name == "pytest":
        return ns("pytest", raises=_Raises, approx=_Approx, mark=_Mark(), fixture=_fixture, skip=_pt_skip, fail=_pt_fail)
    if name == "numpy":
        return _np_module()
    raise ImportError(f"(simulador) el módulo '{name}' está instalado pero no está disponible en el sandbox del simulador")


class _Exit(Exception):
    def __init__(self, code):
        self.code = code


def _exit(code=0):
    raise _Exit(code)


MODS = {}


def find_local(dotted):
    rel = dotted.replace(".", "/")
    for base in PATHS:
        for cand in (posixpath.join(base, rel + ".py"), posixpath.join(base, rel, "__init__.py")):
            if cand in FILES:
                return cand, cand.endswith("__init__.py")
        d = posixpath.join(base, rel) + "/"
        if any(k.startswith(d) for k in FILES):
            return d, True
    return None, False


def load_local(dotted, rewrite=False):
    if dotted in MODS:
        return MODS[dotted]
    path, is_pkg = find_local(dotted)
    if path is None:
        return None
    m = types.ModuleType(dotted)
    MODS[dotted] = m
    if path.endswith("/"):
        return m
    exec_file(path, m, dotted if is_pkg else dotted.rpartition(".")[0], rewrite=rewrite)
    return m


def compile_src(src, path, rewrite=False):
    try:
        tree = ast.parse(src, path)
    except SyntaxError as e:
        raise
    check(tree, path)
    if rewrite:
        tree = ast.fix_missing_locations(AssertRewriter().visit(tree))
    return compile(tree, path, "exec")


def exec_file(path, module, package, rewrite=False, src=None):
    g = module.__dict__
    g["__builtins__"] = SAFE_BUILTINS
    g["__name__"] = module.__name__
    g["__file__"] = path
    g["__package__"] = package
    g["_sim_cmp"], g["_sim_true"] = _sim_cmp, _sim_true
    code = compile_src(src if src is not None else FILES[path], path, rewrite)
    exec(code, g)


def _import(name, globals=None, locals=None, fromlist=(), level=0):
    if level:
        pkg = (globals or {}).get("__package__") or ""
        parts = pkg.split(".") if pkg else []
        if level > 1:
            parts = parts[:len(parts) - (level - 1)]
        name = ".".join(parts + ([name] if name else []))
    top = name.split(".")[0]
    if top in PKG_FOR or top in STDLIB_SHIMS:
        if top in PKG_FOR and PKG_FOR[top] not in INSTALLED:
            raise ModuleNotFoundError(f"No module named '{top}'")
        if top not in MODS:
            MODS[top] = shim(top)
        mod = MODS[top]
        leaf = mod
        for p in name.split(".")[1:]:
            leaf = getattr(leaf, p, None)
            if leaf is None:
                raise ModuleNotFoundError(f"No module named '{name}'")
        return leaf if fromlist else mod
    parts = name.split(".")
    mod = None
    for i in range(1, len(parts) + 1):
        dotted = ".".join(parts[:i])
        m = load_local(dotted)
        if m is None:
            raise ModuleNotFoundError(f"No module named '{dotted}'")
        if i > 1:
            setattr(MODS[".".join(parts[:i - 1])], parts[i - 1], m)
        mod = mod or m
    leaf = MODS[name]
    for f in fromlist or ():
        if f != "*" and not hasattr(leaf, f):
            sub = load_local(name + "." + f)
            if sub is not None:
                setattr(leaf, f, sub)
    return leaf if fromlist else mod


import builtins as _b
SAFE_BUILTINS = {k: getattr(_b, k) for k in (
    "abs", "all", "any", "bool", "chr", "dict", "divmod", "enumerate", "filter", "float", "frozenset", "hash", "int", "isinstance",
    "issubclass", "iter", "len", "list", "map", "max", "min", "next", "ord", "pow", "range", "repr", "reversed", "round", "set",
    "slice", "sorted", "str", "sum", "tuple", "zip", "object", "super", "property", "staticmethod", "classmethod", "callable",
    "hasattr", "id", "bin", "hex", "oct", "type", "NotImplemented", "Ellipsis",
    "Exception", "BaseException", "ValueError", "TypeError", "KeyError", "IndexError", "ZeroDivisionError", "AssertionError",
    "RuntimeError", "ArithmeticError", "AttributeError", "NotImplementedError", "StopIteration", "LookupError", "NameError",
    "ImportError", "ModuleNotFoundError", "FileNotFoundError", "OSError", "PermissionError", "OverflowError", "UnicodeError")}
SAFE_BUILTINS.update({"print": _print, "open": _open, "__import__": _import, "__build_class__": _b.__build_class__,
                      "__name__": "builtins", "exit": _exit, "quit": _exit})


def tracer(frame, event, arg):
    if frame.f_code.co_filename not in FILES:
        return None
    frame.f_trace_opcodes = True
    def local(frame, event, arg):
        STEPS[0] += 1
        if STEPS[0] > STEP_LIMIT:
            raise TimeoutError("(simulador) el código superó el límite de ejecución (¿bucle infinito?)")
        if event == "line" and COV_PREFIX and frame.f_code.co_filename.startswith(COV_PREFIX):
            COV.setdefault(frame.f_code.co_filename, set()).add(frame.f_lineno)
        return local
    return local


def fmt_tb(exc, skip_runner=True):
    frames = []
    for f in traceback.extract_tb(exc.__traceback__):
        if f.filename in FILES and not (frames and (frames[-1].filename, frames[-1].lineno, frames[-1].name) == (f.filename, f.lineno, f.name)):
            frames.append(f)
    lines = ["Traceback (most recent call last):"]
    for f in frames:
        lines.append(f'  File "{f.filename}", line {f.lineno}, in {f.name}')
        src = FILES[f.filename].splitlines()
        if 0 < f.lineno <= len(src):
            lines.append("    " + src[f.lineno - 1].strip())
    lines.append(exc_line(exc))
    return "\n".join(lines)


def exc_line(exc):
    name = type(exc).__name__
    if isinstance(exc, SyntaxError):
        return f'  File "{exc.filename}", line {exc.lineno}\n    {(exc.text or "").strip()}\n{name}: {exc.msg}'
    if isinstance(exc, SandboxError):
        return f"SandboxError: {exc.msg}"
    msg = str(exc)
    if isinstance(exc, KeyError):
        msg = repr(exc.args[0]) if exc.args else ""
    return f"{name}: {msg}" if msg else name


def stmt_lines(path):
    try:
        tree = ast.parse(FILES[path])
    except SyntaxError:
        return set()
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt):
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                continue
            out.add(node.lineno)
    return out


def run_script():
    path = REQ["entry"]
    m = types.ModuleType("__main__")
    rc = 0
    err = ""
    sys.settrace(tracer)
    try:
        exec_file(path, m, "", src=FILES[path])
        if REQ.get("echo_expr"):
            pass
    except _Exit as e:
        rc = e.code if isinstance(e.code, int) else 1
        if not isinstance(e.code, int) and e.code is not None:
            err = str(e.code)
    except SyntaxError as e:
        err, rc = f'  File "{e.filename}", line {e.lineno}\n    {(e.text or "").strip()}\n    ^\nSyntaxError: {e.msg}', 1
    except BaseException as e:
        err, rc = fmt_tb(e), 1
    finally:
        sys.settrace(None)
    return {"out": OUT.getvalue(), "err": err, "rc": rc, "writes": WRITES}


def collect_tests(mod):
    items = []
    for name, obj in list(vars(mod).items()):
        if name.startswith("test") and callable(obj) and isinstance(obj, types.FunctionType):
            items.append((name, obj, None))
        elif name.startswith("Test") and isinstance(obj, type) and getattr(obj, "__test__", True):
            for mn, mobj in vars(obj).items():
                if mn.startswith("test") and isinstance(mobj, types.FunctionType):
                    items.append((f"{name}::{mn}", mobj, obj))
    return items


def call_with_fixtures(fn, inst, extra):
    code = fn.__code__
    names = list(code.co_varnames[:code.co_argcount])
    args = []
    teardown = []
    if inst is not None:
        args.append(inst)
        names = names[1:]
    for n in names:
        if n in extra:
            args.append(extra[n])
        elif n in FIXTURES:
            v = FIXTURES[n]()
            if isinstance(v, types.GeneratorType):
                teardown.append(v)
                v = next(v)
            args.append(v)
        elif n in ("tmp_path", "capsys", "monkeypatch"):
            args.append(None)
        else:
            raise LookupError(f"fixture '{n}' not found")
    try:
        fn(*args)
    finally:
        for g in teardown:
            try:
                next(g)
            except StopIteration:
                pass


def run_pytest():
    results = []
    root = REQ["root"]
    kexpr = REQ.get("k")
    sys.settrace(tracer)
    for conf in REQ.get("conftests", []):
        try:
            exec_file(conf, types.ModuleType("conftest"), "")
        except BaseException as e:
            results.append({"file": conf, "nodeid": posixpath.relpath(conf, root), "outcome": "error", "repr": fmt_tb(e), "collect": True})
    for path in REQ["tests"]:
        rel = posixpath.relpath(path, root)
        modname = rel[:-3].replace("/", ".")
        m = types.ModuleType(modname)
        MODS[modname] = m
        try:
            exec_file(path, m, modname.rpartition(".")[0], rewrite=True)
        except BaseException as e:
            results.append({"file": rel, "nodeid": rel, "outcome": "error", "repr": fmt_tb(e) if not isinstance(e, SyntaxError) else exc_line(e), "collect": True})
            continue
        for name, fn, cls in collect_tests(m):
            params = getattr(fn, "sim_params", None)
            cases = [({}, "")]
            if params:
                names, values = params
                cases = []
                for v in values:
                    vv = v if isinstance(v, (tuple, list)) and len(names) > 1 else (v,)
                    cases.append((dict(zip(names, vv)), "[" + "-".join(str(x) for x in vv) + "]"))
            for extra, suffix in cases:
                nodeid = f"{rel}::{name}{suffix}"
                if kexpr and not k_match(kexpr, nodeid):
                    continue
                if REQ.get("select") and not any(nodeid == s or nodeid.startswith(s + "::") or nodeid.startswith(s + "[") or rel == s for s in REQ["select"]):
                    continue
                t0 = time.perf_counter()
                if getattr(fn, "sim_skip", None) is not None:
                    results.append({"file": rel, "nodeid": nodeid, "outcome": "skipped", "repr": fn.sim_skip, "dur": 0})
                    continue
                try:
                    call_with_fixtures(fn, cls() if cls else None, extra)
                    out = "xpassed" if getattr(fn, "sim_xfail", None) is not None else "passed"
                    results.append({"file": rel, "nodeid": nodeid, "outcome": out, "dur": time.perf_counter() - t0})
                except _Skip as e:
                    results.append({"file": rel, "nodeid": nodeid, "outcome": "skipped", "repr": str(e), "dur": 0})
                except BaseException as e:
                    if getattr(fn, "sim_xfail", None) is not None:
                        results.append({"file": rel, "nodeid": nodeid, "outcome": "xfailed", "dur": 0})
                        continue
                    frames = [(f.filename, f.lineno, f.name) for f in traceback.extract_tb(e.__traceback__) if f.filename in FILES]
                    results.append({"file": rel, "nodeid": nodeid, "outcome": "failed", "frames": frames, "exc": type(e).__name__,
                                    "msg": exc_line(e) if not isinstance(e, AssertionError) else str(e), "dur": time.perf_counter() - t0,
                                    "is_assert": isinstance(e, AssertionError), "func": name.split("::")[-1]})
                if REQ.get("x") and results[-1]["outcome"] == "failed":
                    break
    sys.settrace(None)
    cov = None
    if COV_PREFIX:
        cov = {}
        for p in FILES:
            if p.startswith(COV_PREFIX) and p.endswith(".py"):
                st = stmt_lines(p)
                hit = COV.get(p, set())
                cov[posixpath.relpath(p, root)] = [len(st), len(st - hit), sorted(st - hit)]
    return {"results": results, "out": OUT.getvalue(), "cov": cov}


def k_match(expr, nodeid):
    words = _re.split(r"\s+(and|or)\s+", expr.strip())
    py = []
    for w in words:
        if w in ("and", "or"):
            py.append(w)
            continue
        neg = w.startswith("not ")
        term = w[4:].strip() if neg else w.strip()
        hit = term.lower() in nodeid.lower()
        py.append(str(not hit if neg else hit))
    try:
        return eval(" ".join(py), {"__builtins__": {}})
    except Exception:
        return expr.lower() in nodeid.lower()


def run_app():
    target = REQ["target"]
    modname, _, attr = target.partition(":")
    sys.settrace(tracer)
    try:
        m = _import(modname, {}, None, ("x",))
        app = getattr(m, attr or "app", None)
        if app is None:
            return {"err": f'Error loading ASGI app. Attribute "{attr or "app"}" not found in module "{modname}".', "rc": 1}
        routes = [[r.method, r.path, r.fn.__name__] for r in app.routes]
        smoke = []
        for r in app.routes:
            if r.method == "GET" and "{" not in r.path and "<" not in r.path:
                try:
                    resp = _call_route(app, "GET", r.path)
                    smoke.append([r.path, resp.status_code, resp.text[:200]])
                except BaseException as e:
                    smoke.append([r.path, 500, exc_line(e)])
        return {"routes": routes, "smoke": smoke, "title": getattr(app, "title", ""), "kind": getattr(app, "kind", ""), "out": OUT.getvalue(), "rc": 0}
    except BaseException as e:
        return {"err": fmt_tb(e), "rc": 1, "out": OUT.getvalue()}
    finally:
        sys.settrace(None)


mode = REQ["mode"]
try:
    res = {"script": run_script, "pytest": run_pytest, "app": run_app}[mode]()
except BaseException as e:
    res = {"fatal": exc_line(e)}
sys.stdout.write(json.dumps(res))
'''


def _runner_path():
    import hashlib
    import os
    import tempfile
    path = os.path.join(tempfile.gettempdir(), f"simpods_pyrunner_{hashlib.sha1(RUNNER.encode()).hexdigest()[:12]}.py")
    try:
        with open(path, encoding="utf-8") as f:
            ok = f.read() == RUNNER  # en un /tmp compartido, no fiarse de un fichero ajeno
    except OSError:
        ok = False
    if not ok:
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(RUNNER)
        os.replace(tmp, path)
    return path


def run(req, timeout=TIMEOUT):
    """Ejecuta el runner en un subproceso aislado; devuelve el dict de resultado."""
    try:
        p = subprocess.run([sys.executable, "-I", "-S", _runner_path()], input=json.dumps(req), capture_output=True,
                           text=True, timeout=timeout, encoding="utf-8")
    except subprocess.TimeoutExpired:
        return {"fatal": f"TimeoutError: (simulador) ejecución cancelada tras {timeout}s (¿bucle infinito?)", "timeout": True}
    try:
        return json.loads(p.stdout)
    except ValueError:
        tail = (p.stderr or "").strip().splitlines()[-1:] or ["sin salida"]
        return {"fatal": f"(simulador) el sandbox de Python terminó de forma anómala: {tail[0]}"}
