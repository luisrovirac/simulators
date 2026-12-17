"""Intérprete tipo bash: tokenizado, expansión, tuberías, redirecciones, listas &&/||/;."""
import re

from .cmds import COMMANDS
from .util import Fail, Result, c, close_matches, now_iso

OPS = ["2>&1", "&>", "2>>", "2>", ">>", "||", "&&", ">", "<", "|", ";", "&"]


class Word:
    __slots__ = ("text", "quoted", "glob")

    def __init__(self, text, quoted=False, glob=False):
        self.text, self.quoted, self.glob = text, quoted, glob

    def __repr__(self):
        return f"W({self.text!r})"


class Op:
    __slots__ = ("op",)

    def __init__(self, op):
        self.op = op

    def __repr__(self):
        return f"Op({self.op})"


def _find_close_paren(s, i):
    """s[i] es '(' tras '$'; devuelve índice del ')' que cierra."""
    depth, q = 0, None
    j = i
    while j < len(s):
        ch = s[j]
        if q:
            if ch == q:
                q = None
            elif ch == "\\" and q == '"':
                j += 1
        elif ch in "'\"":
            q = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise Fail("bash: syntax error: unexpected end of file (falta ')')")


def expand_var(sess, expr):
    env = {**sess.env, **(sess.ci or {})}
    if expr == "?":
        return str(sess.state.get("last_rc", 0))
    if expr in ("HOME",):
        return sess.home if sess.host["type"] == "workstation" else "/root"
    if expr == "USER":
        return sess.username if sess.host["type"] == "workstation" else "root"
    if expr == "PWD":
        return sess.cwd
    if expr == "KUBECONFIG":
        return env.get("KUBECONFIG", "")
    m = re.fullmatch(r"(\w+):-(.*)", expr)
    if m:
        return env.get(m.group(1)) or m.group(2)
    m = re.fullmatch(r"(\w+):(\d*)(?::(\d+))?", expr)
    if m:
        val = env.get(m.group(1), "")
        off = int(m.group(2) or 0)
        return val[off:off + int(m.group(3))] if m.group(3) else val[off:]
    m = re.fullmatch(r"#(\w+)", expr)
    if m:
        return str(len(env.get(m.group(1), "")))
    return env.get(expr, "")


def tokenize(sess, line, run_subst):
    tokens = []
    buf, quoted, glob, has_word = [], False, False, False
    i, n = 0, len(line)

    def flush():
        nonlocal buf, quoted, glob, has_word
        if has_word:
            tokens.append(Word("".join(buf), quoted, glob))
        buf, quoted, glob, has_word = [], False, False, False

    def dollar(j, in_dq):
        """Expande $... empezando en line[j]=='$'. Devuelve (texto, nuevo_j, es_subst)."""
        if j + 1 < n and line[j + 1] == "(":
            end = _find_close_paren(line, j + 1)
            inner = line[j + 2:end]
            return run_subst(inner), end + 1, True
        if j + 1 < n and line[j + 1] == "{":
            end = line.find("}", j)
            if end < 0:
                raise Fail("bash: bad substitution")
            return expand_var(sess, line[j + 2:end]), end + 1, False
        m = re.match(r"\$(\w+|\?)", line[j:])
        if m:
            return expand_var(sess, m.group(1)), j + len(m.group(0)), False
        return "$", j + 1, False

    while i < n:
        ch = line[i]
        if ch == "#" and not has_word:
            break
        if ch in " \t":
            flush()
            i += 1
            continue
        op = next((o for o in OPS if line.startswith(o, i)), None)
        if op:
            # "2>" sólo es operador si va al inicio de palabra
            if op.startswith("2") and has_word:
                buf.append(ch)
                i += 1
                continue
            flush()
            tokens.append(Op(op))
            i += len(op)
            continue
        has_word = True
        if ch == "\\" and i + 1 < n:
            buf.append(line[i + 1])
            i += 2
        elif ch == "'":
            end = line.find("'", i + 1)
            if end < 0:
                raise Fail("bash: unexpected EOF while looking for matching `''")
            buf.append(line[i + 1:end])
            quoted = True
            i = end + 1
        elif ch == '"':
            quoted = True
            j = i + 1
            while j < n and line[j] != '"':
                if line[j] == "\\" and j + 1 < n and line[j + 1] in '"\\$`':
                    buf.append(line[j + 1])
                    j += 2
                elif line[j] == "$":
                    txt, j, _ = dollar(j, True)
                    buf.append(txt)
                elif line[j] == "`":
                    end = line.find("`", j + 1)
                    buf.append(run_subst(line[j + 1:end]))
                    j = end + 1
                else:
                    buf.append(line[j])
                    j += 1
            if j >= n:
                raise Fail('bash: unexpected EOF while looking for matching `"\'')
            i = j + 1
        elif ch == "$":
            txt, i, _ = dollar(i, False)
            parts = txt.split()
            if not parts:
                has_word = bool(buf) or quoted
            else:
                buf.append(parts[0])
                for p in parts[1:]:
                    flush()
                    has_word = True
                    buf.append(p)
        elif ch == "`":
            end = line.find("`", i + 1)
            if end < 0:
                raise Fail("bash: unexpected EOF while looking for matching ``'")
            buf.append(run_subst(line[i + 1:end]).strip())
            i = end + 1
        elif ch == "~" and not buf and (i + 1 == n or line[i + 1] in "/ \t"):
            buf.append(sess.home if sess.host["type"] == "workstation" else "/root")
            i += 1
        else:
            if ch in "*?":
                glob = True
            buf.append(ch)
            i += 1
    flush()
    return tokens


def split_lists(tokens):
    """[(conector_previo, pipeline_tokens, background)]"""
    out, cur, conn = [], [], None
    for t in tokens:
        if isinstance(t, Op) and t.op in ("&&", "||", ";", "&"):
            if not cur and t.op != ";":
                raise Fail(f"bash: syntax error near unexpected token `{t.op}'")
            if cur:
                out.append((conn, cur, t.op == "&"))
            cur = []
            conn = t.op if t.op != "&" else ";"
        else:
            cur.append(t)
    if cur:
        out.append((conn, cur, False))
    return out


def split_pipeline(tokens):
    cmds, cur = [], []
    for t in tokens:
        if isinstance(t, Op) and t.op == "|":
            if not cur:
                raise Fail("bash: syntax error near unexpected token `|'")
            cmds.append(cur)
            cur = []
        else:
            cur.append(t)
    if not cur:
        raise Fail("bash: syntax error: unexpected end of file")
    cmds.append(cur)
    return cmds


class Shell:
    def __init__(self, sess, printer=None, eprinter=None):
        self.sess = sess
        self.print = printer or (lambda s: print(s))
        self.eprint = eprinter or (lambda s: print(c(s, "red")))
        self.depth = 0

    # -------------------------------------------------------------- API
    def run_line(self, line, heredoc=None, record=True):
        """Ejecuta una línea; imprime salida. Devuelve rc."""
        sess = self.sess
        line = line.strip()
        if not line:
            return 0
        rc = 0
        try:
            res = self.execute(line, heredoc=heredoc, capture=False)
            rc = res.rc
        except Fail as e:
            if e.out:
                self.print(e.out.rstrip("\n"))
            self.eprint(e.msg)
            rc = e.rc
        except KeyboardInterrupt:
            self.eprint("^C")
            rc = 130
        except EOFError:
            rc = 1
        except Exception as e:  # error interno del simulador: no tumbar la sesión
            import os
            import traceback
            if os.environ.get("SIMPODS_DEBUG"):
                traceback.print_exc()
            self.eprint(f"(simulador) error interno ejecutando '{line.split()[0]}': {type(e).__name__}: {e}")
            rc = 70
        finally:
            try:
                sess.flush()
            except Fail as e:
                self.eprint(e.msg)
        sess.state["last_rc"] = rc
        sess.save()
        if record:
            sess.conn.execute("INSERT INTO cmd_history(user_id,ts,context,namespace,host,command,rc) VALUES(?,?,?,?,?,?,?)",
                              (sess.uid, now_iso(), sess.context, sess.namespace(), sess.host_key(), line, rc))
        return rc

    def capture(self, line, stdin=""):
        """Ejecuta y devuelve Result (para $(...), CI, watch...)."""
        try:
            return self.execute(line, capture=True, stdin=stdin)
        except Fail as e:
            return Result(e.out, e.msg, e.rc)

    def execute(self, line, heredoc=None, capture=False, stdin=""):
        self.depth += 1
        if self.depth > 20:
            self.depth -= 1
            raise Fail("bash: maximum recursion depth exceeded")
        try:
            def run_subst(inner):
                r = self.capture(inner)
                if r.err and not capture:
                    self.eprint(r.err)
                return r.out.rstrip("\n")
            tokens = tokenize(self.sess, line, run_subst)
            lists = split_lists(tokens)
            last = Result()
            outs, errs = [], []
            for conn, toks, bg in lists:
                if conn == "&&" and last.rc != 0:
                    continue
                if conn == "||" and last.rc == 0:
                    continue
                last = self.run_pipeline(toks, heredoc, capture, stdin, bg)
                heredoc = None
                if capture:
                    outs.append(last.out)
                    if last.err:
                        errs.append(last.err)
            if capture:
                return Result("".join(outs), "\n".join(errs), last.rc)
            return last
        finally:
            self.depth -= 1

    # -------------------------------------------------------------- pipeline
    def run_pipeline(self, toks, heredoc, capture, stdin, background):
        segments = split_pipeline(toks)
        data = stdin
        res = Result()
        all_err = []
        for idx, seg in enumerate(segments):
            words, redirs = self._redirections(seg)
            first = idx == 0
            if first and heredoc is not None:
                data = heredoc
            for kind, target in redirs:
                if kind == "<":
                    data = self.sess.vfs.read(self.sess.path(target), "bash")
            res = self.run_command(words, data, background)
            stdout, stderr = res.out, res.err
            merge = any(k in ("2>&1", "&>") for k, _ in redirs)
            if merge and stderr:
                stdout = stdout + (stderr if stderr.endswith("\n") else stderr + "\n")
                stderr = ""
            for kind, target in redirs:
                if kind in (">", ">>", "&>"):
                    if target == "/dev/null":
                        stdout = ""
                        continue
                    p = self.sess.path(target)
                    self.sess.vfs.write(p, stdout, append=(kind == ">>"), owner=self.sess.file_owner())
                    stdout = ""
                elif kind in ("2>", "2>>"):
                    if target != "/dev/null":
                        p = self.sess.path(target)
                        self.sess.vfs.write(p, stderr + ("\n" if stderr and not stderr.endswith("\n") else ""),
                                            append=(kind == "2>>"), owner=self.sess.file_owner())
                    stderr = ""
            if stderr:
                if capture:
                    all_err.append(stderr.rstrip("\n"))
                else:
                    self.eprint(stderr.rstrip("\n"))
            data = stdout
            res = Result(stdout, "", res.rc)
        if capture:
            return Result(data, "\n".join(all_err), res.rc)
        if data:
            self.print(data.rstrip("\n"))
        return Result("", "", res.rc)

    def _redirections(self, seg):
        words, redirs = [], []
        i = 0
        while i < len(seg):
            t = seg[i]
            if isinstance(t, Op):
                if t.op == "2>&1":
                    redirs.append(("2>&1", None))
                elif t.op in (">", ">>", "<", "2>", "2>>", "&>"):
                    if i + 1 >= len(seg) or not isinstance(seg[i + 1], Word):
                        raise Fail("bash: syntax error near unexpected token `newline'")
                    redirs.append((t.op, seg[i + 1].text))
                    i += 1
                else:
                    raise Fail(f"bash: syntax error near unexpected token `{t.op}'")
            else:
                words.append(t)
            i += 1
        return words, redirs

    # -------------------------------------------------------------- comando simple
    def expand_words(self, words):
        out = []
        for w in words:
            if w.glob and not w.quoted:
                matches = self.sess.vfs.glob(w.text, self.sess.cwd)
                if matches:
                    out.extend(matches)
                    continue
            out.append(w.text)
        return out

    def run_command(self, words, stdin, background=False):
        sess = self.sess
        args = self.expand_words(words)
        if not args:
            return Result()
        # asignaciones VAR=valor
        temp_env = {}
        while args and re.fullmatch(r"[A-Za-z_]\w*=.*", args[0]):
            k, v = args[0].split("=", 1)
            temp_env[k] = v
            args = args[1:]
        if not args:
            sess.env.update(temp_env)
            sess.save()
            return Result()
        # alias
        aliases = sess.state.get("aliases", {})
        seen = set()
        while args[0] in aliases and args[0] not in seen:
            seen.add(args[0])
            exp = self.expand_words(tokenize(sess, aliases[args[0]], lambda s: ""))
            args = exp + args[1:]
        name = args[0]
        if name == "sudo":
            from .cmds.system import sudo_strip
            args = sudo_strip(sess, args)
            if not args:
                return Result()
            name = args[0]
            temp_env["__SUDO"] = "1"
        if name == "docker" and len(args) > 1 and args[1] == "compose":
            pass
        saved_env = {}
        for k, v in temp_env.items():
            saved_env[k] = sess.env.get(k)
            sess.env[k] = v
        try:
            fn = self.resolve(name, args)
            out = fn(sess, args[1:], stdin) if not isinstance(fn, tuple) else fn[0](sess, fn[1], stdin)
            if out is None:
                return Result()
            if isinstance(out, Result):
                return out
            if isinstance(out, tuple):
                return Result(out[0], "", out[1])
            return Result(out if out.endswith("\n") or not out else out + "\n", "", 0)
        except Fail as e:
            return Result(e.out, e.msg, e.rc)
        finally:
            for k, v in saved_env.items():
                if v is None:
                    sess.env.pop(k, None)
                else:
                    sess.env[k] = v

    def resolve(self, name, args):
        sess = self.sess
        from .cmds import system
        host = sess.host
        if "/" in name:
            p = sess.path(name)
            vfs = sess.vfs
            if not vfs.exists(p):
                raise Fail(f"bash: {name}: No such file or directory", 127)
            if vfs.isdir(p):
                raise Fail(f"bash: {name}: Is a directory", 126)
            base = p.rsplit("/", 1)[-1]
            if base in COMMANDS and ("/vendor/bin/" in p or "/node_modules/.bin/" in p):
                return COMMANDS[base]
            st = vfs.stat(p)
            if not int(st["mode"][-3]) & 1:
                raise Fail(f"bash: {name}: Permission denied", 126)
            return (system.run_script, [p] + args[1:])
        if host["type"] == "pod":
            from .cmds.kubectl import pod_allows
            if not pod_allows(sess, host, name):
                raise Fail(f"sh: {name}: not found", 127)
        if host["type"] in ("node", "server") and name in ("kubectl", "helm", "az", "gcloud", "git", "docker", "kustomize"):
            raise Fail(f"bash: {name}: command not found (estás dentro del nodo; usa 'exit' para volver a tu estación)", 127)
        if name in COMMANDS:
            return COMMANDS[name]
        sugg = close_matches(name, COMMANDS.keys())
        extra = f"\nQuizá quisiste decir: {', '.join(sugg)}" if sugg else ""
        raise Fail(f"{name}: command not found{extra}", 127)

