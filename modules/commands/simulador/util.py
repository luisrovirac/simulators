"""Utilidades comunes: errores, flags, tablas, tiempos, cantidades."""
import base64
import datetime as _dt
import hashlib
import json
import os
import random
import re
import string

os.system("")  # habilita ANSI en consolas Windows


class Fail(Exception):
    """Error de validación/ejecución de un comando (va a stderr)."""

    def __init__(self, msg, rc=1, out=""):
        super().__init__(msg)
        self.msg = msg
        self.rc = rc
        self.out = out


class Result:
    def __init__(self, out="", err="", rc=0):
        self.out, self.err, self.rc = out, err, rc


NO_COLOR = bool(os.environ.get("NO_COLOR"))


def c(text, color):
    if NO_COLOR:
        return text
    codes = {"red": "31", "green": "32", "yellow": "33", "blue": "34", "magenta": "35",
             "cyan": "36", "gray": "90", "bold": "1"}
    return f"\033[{codes[color]}m{text}\033[0m"


# ---------------------------------------------------------------- tiempo
def now():
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)


def now_iso():
    return now().isoformat().replace("+00:00", "Z")


def parse_ts(ts):
    if not ts:
        return now()
    return _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def ago_iso(seconds):
    return (now() - _dt.timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def seconds_since(ts):
    return max(0, int((now() - parse_ts(ts)).total_seconds()))


def age(ts):
    s = seconds_since(ts)
    if s < 120:
        return f"{s}s"
    m = s // 60
    if m < 60:
        return f"{m}m"
    h = m // 60
    if h < 24:
        return f"{h}h{m % 60}m" if h < 10 else f"{h}h"
    d = h // 24
    return f"{d}d{h % 24}h" if d < 10 else f"{d}d"


# ---------------------------------------------------------------- texto
def table(headers, rows, sep="   "):
    rows = [[str(x) for x in r] for r in rows]
    widths = [len(h) for h in headers]
    for r in rows:
        for i, v in enumerate(r):
            if i < len(widths):
                widths[i] = max(widths[i], len(v))
    lines = [sep.join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip()]
    for r in rows:
        lines.append(sep.join(v.ljust(widths[i]) for i, v in enumerate(r)).rstrip())
    return "\n".join(lines)


def ascii_table(headers, rows):
    """Tabla estilo cliente mysql."""
    rows = [["NULL" if v is None else str(v) for v in r] for r in rows]
    widths = [len(h) for h in headers]
    for r in rows:
        for i, v in enumerate(r):
            widths[i] = max(widths[i], len(v))
    line = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    out = [line, "| " + " | ".join(h.ljust(widths[i]) for i, h in enumerate(headers)) + " |", line]
    for r in rows:
        out.append("| " + " | ".join(v.ljust(widths[i]) for i, v in enumerate(r)) + " |")
    out.append(line)
    return "\n".join(out)


def rand_suffix(n=5, alphabet="bcdfghjklmnpqrstvwxz2456789"):
    return "".join(random.choice(alphabet) for _ in range(n))


def short_hash(obj, n=10):
    raw = json.dumps(obj, sort_keys=True).encode()
    h = hashlib.sha512(raw).hexdigest()
    alphabet = "bcdfghjklmnpqrstvwxz2456789"
    if n == 32 or n > 60:
        return h[:n]
    return "".join(alphabet[int(h[i:i + 2], 16) % len(alphabet)] for i in range(0, n * 2, 2))


def sha(text, n=40):
    return hashlib.sha1(text.encode()).hexdigest()[:n]


def b64e(s):
    return base64.b64encode(s.encode()).decode()


def b64d(s):
    return base64.b64decode(s.encode()).decode(errors="replace")


# ---------------------------------------------------------------- cantidades
def mem_to_mi(q):
    if q is None or q == "":
        return None
    q = str(q).strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(Ki|Mi|Gi|Ti|K|M|G|k)?", q)
    if not m:
        raise Fail(f'error: quantities must match the regular expression \'^([+-]?[0-9.]+)([eEinumkKMGTP]*[-+]?[0-9]*)$\' (valor "{q}")')
    v = float(m.group(1))
    unit = m.group(2) or ""
    factor = {"": 1 / (1024 * 1024), "Ki": 1 / 1024, "K": 1 / 1024 * 1000 / 1024, "k": 1000 / 1024 / 1024,
              "Mi": 1, "M": 1000 * 1000 / 1024 / 1024, "Gi": 1024, "G": 1000 ** 3 / 1024 ** 2, "Ti": 1024 * 1024}[unit]
    return v * factor


def cpu_to_m(q):
    if q is None or q == "":
        return None
    q = str(q).strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(m)?", q)
    if not m:
        raise Fail(f'error: quantities must match the regular expression (valor de CPU "{q}" inválido; usa p.ej. 250m o 1)')
    v = float(m.group(1))
    return v if m.group(2) else v * 1000


def human_bytes(n):
    n = float(n)
    for unit in ["B", "K", "M", "G", "T"]:
        if abs(n) < 1024:
            return f"{n:.1f}{unit}" if unit != "B" else f"{int(n)}B"
        n /= 1024
    return f"{n:.1f}P"


# ---------------------------------------------------------------- flags
def parse_flags(args, values=None, bools=None, multi=None, allow_unknown=False, stop_at_dashdash=True,
                cmd=""):
    """Parsea flags estilo GNU/kubectl.

    values/bools/multi: dict  clave -> lista de nombres de flag.
    Devuelve (posicionales, opciones, resto_tras_--).
    """
    values, bools, multi = values or {}, bools or {}, multi or {}
    lookup = {}
    for key, names in values.items():
        for n in names:
            lookup[n] = ("v", key)
    for key, names in bools.items():
        for n in names:
            lookup[n] = ("b", key)
    for key, names in multi.items():
        for n in names:
            lookup[n] = ("m", key)
    opts = {k: None for k in values}
    opts.update({k: False for k in bools})
    opts.update({k: [] for k in multi})
    pos, rest = [], None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--" and stop_at_dashdash:
            rest = args[i + 1:]
            break
        if a.startswith("-") and len(a) > 1 and not re.fullmatch(r"-\d+(\.\d+)?", a):
            name, eq, val = a.partition("=")
            if name in lookup:
                typ, key = lookup[name]
                if typ == "b":
                    opts[key] = True if not eq else val.lower() not in ("false", "0", "no")
                else:
                    if not eq:
                        i += 1
                        if i >= len(args):
                            raise Fail(f"error: flag needs an argument: {name}")
                        val = args[i]
                    if typ == "v":
                        opts[key] = val
                    else:
                        opts[key].append(val)
            elif not a.startswith("--") and len(a) > 2 and not eq:
                # flags cortos combinados (-la) o con valor pegado (-n5, -pSecreto)
                handled = False
                if all(("-" + ch) in lookup and lookup["-" + ch][0] == "b" for ch in a[1:]):
                    for ch in a[1:]:
                        opts[lookup["-" + ch][1]] = True
                    handled = True
                elif a[:2] in lookup and lookup[a[:2]][0] in ("v", "m"):
                    typ, key = lookup[a[:2]]
                    if typ == "v":
                        opts[key] = a[2:]
                    else:
                        opts[key].append(a[2:])
                    handled = True
                if not handled:
                    if allow_unknown:
                        pos.append(a)
                    else:
                        raise Fail(f"{cmd + ': ' if cmd else ''}error: unknown shorthand flag: '{a[1]}' in {a}")
            else:
                if allow_unknown:
                    pos.append(a)
                else:
                    raise Fail(f"{cmd + ': ' if cmd else ''}error: unknown flag: {name}")
        else:
            pos.append(a)
        i += 1
    return pos, opts, rest


def deep_merge(base, patch):
    """Merge estratégico simplificado (listas de dicts con 'name' se fusionan por nombre)."""
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return patch
    out = dict(base)
    for k, v in patch.items():
        if v is None:
            out.pop(k, None)
        elif k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = deep_merge(out[k], v)
        elif k in out and isinstance(out[k], list) and isinstance(v, list) and v and all(
                isinstance(x, dict) and "name" in x for x in v) and all(isinstance(x, dict) for x in out[k]):
            merged = [dict(x) for x in out[k]]
            for item in v:
                for idx, ex in enumerate(merged):
                    if ex.get("name") == item["name"]:
                        merged[idx] = deep_merge(ex, item)
                        break
                else:
                    merged.append(item)
            out[k] = merged
        else:
            out[k] = v
    return out


def close_matches(word, options, n=3):
    import difflib
    return difflib.get_close_matches(word, list(options), n=n, cutoff=0.6)
