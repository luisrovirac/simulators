"""git, gh, glab."""
import difflib
import posixpath

from . import command
from .. import gitsim
from ..util import Fail, Result, parse_flags, table, age, now_iso, c
from .linux import join

A = "Git"


def noop():
    return None


def _repo(sess):
    root = gitsim.find_root(sess)
    if not root:
        raise Fail("fatal: not a git repository (or any of the parent directories): .git", 128)
    return root, gitsim.load(sess, root)


def _status(sess, root, repo):
    head = gitsim.commit_tree(repo, gitsim.head_commit(repo))
    idx = gitsim.index_tree(repo)
    wt = gitsim.work_tree(sess.vfs, root)
    staged, unstaged, untracked = [], [], []
    for f in sorted(set(head) | set(idx)):
        if f not in head:
            staged.append(("new file", f))
        elif f not in idx:
            staged.append(("deleted", f))
        elif head[f] != idx[f]:
            staged.append(("modified", f))
    for f in sorted(set(idx) | set(wt)):
        if f in idx and f not in wt:
            unstaged.append(("deleted", f))
        elif f in idx and idx[f] != wt[f]:
            unstaged.append(("modified", f))
        elif f not in idx:
            untracked.append(f)
    return staged, unstaged, untracked, wt


def _author(sess):
    cfg = sess.state.get("gitconfig", {})
    name = cfg.get("user.name", sess.username)
    email = cfg.get("user.email", f"{sess.username}@tienda.example.com")
    return f"{name} <{email}>"


def _udiff(a, b, path):
    return list(difflib.unified_diff((a or "").splitlines(), (b or "").splitlines(), f"a/{path}", f"b/{path}", lineterm=""))


def _colorize(lines):
    out = []
    for l in lines:
        if l.startswith("+") and not l.startswith("+++"):
            out.append(c(l, "green"))
        elif l.startswith("-") and not l.startswith("---"):
            out.append(c(l, "red"))
        elif l.startswith("@@"):
            out.append(c(l, "cyan"))
        else:
            out.append(l)
    return out


@command("git", help="Control de versiones (status, add, commit, log, diff, branch, switch, push, revert, tag...)",
         usage="git status | git add . | git commit -m 'msg' | git push origin main", area=A)
def git(sess, args, stdin):
    if sess.host["type"] != "workstation":
        raise Fail("git: command not found", 127)
    if not args or args[0] in ("--help", "-h", "help"):
        return "usage: git <command> [<args>]\n\n  status, add, restore, reset, commit, log, show, diff, branch, switch, checkout, merge, revert, tag, push, pull, fetch, remote, stash, rev-parse, config, clone, init"
    while args and args[0] in ("-C", "--no-pager", "-c"):
        if args[0] == "-C":
            old = sess.cwd
            sess.cwd = sess.path(args[1])
            try:
                return git(sess, args[2:], stdin)
            finally:
                sess.cwd = old
        args = args[2:] if args[0] == "-c" else args[1:]
    sub, rest = args[0], args[1:]
    if sub == "--version" or sub == "version":
        return "git version 2.43.0"
    if sub == "config":
        pos, o, _ = parse_flags(rest, bools={"global": ["--global"], "list": ["-l", "--list"], "local": ["--local"], "unset": ["--unset"]}, cmd="git config")
        cfg = sess.state.setdefault("gitconfig", {"user.name": sess.username, "user.email": f"{sess.username}@tienda.example.com"})
        if o["list"]:
            return join(f"{k}={v}" for k, v in cfg.items())
        if not pos:
            raise Fail("usage: git config [<options>]")
        if o["unset"]:
            cfg.pop(pos[0], None)
        elif len(pos) == 1:
            if pos[0] not in cfg:
                return Result("", "", 1)
            return cfg[pos[0]]
        else:
            cfg[pos[0]] = " ".join(pos[1:])
        sess.save()
        return ""
    if sub == "init":
        d = sess.path(rest[0]) if rest else sess.cwd
        if not sess.vfs.isdir(d):
            sess.vfs.mkdir(d, parents=True, owner=sess.username)
        if sess.store.get("git.repo", d):
            return f"Reinitialized existing Git repository in {d}/.git/"
        sess.store.put("git.repo", d, {"head": "main", "branches": {}, "commits": {}, "trees": {}, "remote": None, "remote_refs": {}, "tags": {},
                                       "stash": [], "prs": [], "index": None})
        return f"Initialized empty Git repository in {d}/.git/"
    if sub == "clone":
        pos = [a for a in rest if not a.startswith("-")]
        if not pos:
            raise Fail("fatal: You must specify a repository to clone.", 129)
        url = pos[0]
        src = next((r for r in sess.store.list("git.repo") if r.get("remote") == url), None)
        if not src:
            raise Fail(f"Cloning into '{url.rsplit('/', 1)[-1].replace('.git', '')}'...\nERROR: Repository not found.\nfatal: Could not read from remote repository.", 128)
        name = pos[1] if len(pos) > 1 else url.rsplit("/", 1)[-1].replace(".git", "").split(":")[-1]
        dest = sess.path(name)
        if sess.vfs.exists(dest):
            raise Fail(f"fatal: destination path '{name}' already exists and is not an empty directory.", 128)
        new = {k: v for k, v in src.items() if not k.startswith("_")}
        cid = src["remote_refs"].get("main")
        new["branches"] = {"main": cid}
        new["head"] = "main"
        new["stash"] = []
        tree = gitsim.commit_tree(new, cid)
        gitsim.set_index(new, tree)
        sess.vfs.mkdir(dest, parents=True, owner=sess.username)
        gitsim.checkout_tree(sess, dest, {}, tree)
        sess.store.put("git.repo", dest, new)
        return Result("", f"Cloning into '{name}'...\nremote: Enumerating objects: {len(tree) * 7}, done.\nReceiving objects: 100% done.", 0)

    root, repo = _repo(sess)
    vfs = sess.vfs
    if sub == "status":
        staged, unstaged, untracked, _ = _status(sess, root, repo)
        if "-s" in rest or "--short" in rest or "--porcelain" in rest:
            out = [f"{'M' if k == 'modified' else 'A' if k == 'new file' else 'D'}  {f}" for k, f in staged]
            out += [f" {'M' if k == 'modified' else 'D'} {f}" for k, f in unstaged]
            out += [f"?? {f}" for f in untracked]
            return join(out)
        br = repo["head"]
        out = [f"On branch {br}" if not br.startswith("detached:") else f"HEAD detached at {br[9:16]}"]
        if not br.startswith("detached:") and repo.get("remote"):
            local, remote = repo["branches"].get(br), repo["remote_refs"].get(br)
            if remote is None:
                pass
            elif local == remote:
                out.append(f"Your branch is up to date with 'origin/{br}'.")
            else:
                n = _ahead(repo, local, remote)
                out.append(f"Your branch is ahead of 'origin/{br}' by {n} commit{'s' if n != 1 else ''}.\n  (use \"git push\" to publish your local commits)")
        if staged:
            out += ["", "Changes to be committed:", '  (use "git restore --staged <file>..." to unstage)'] + [c(f"\t{k}:   {f}", "green") for k, f in staged]
        if unstaged:
            out += ["", "Changes not staged for commit:", '  (use "git add <file>..." to update what will be committed)'] + [c(f"\t{k}:   {f}", "red") for k, f in unstaged]
        if untracked:
            out += ["", "Untracked files:", '  (use "git add <file>..." to include in what will be committed)'] + [c(f"\t{f}", "red") for f in untracked]
        if not (staged or unstaged or untracked):
            out.append("\nnothing to commit, working tree clean")
        elif not staged:
            out.append('\nno changes added to commit (use "git add" and/or "git commit -a")')
        return join(out)
    if sub == "add":
        pos, o, _ = parse_flags(rest, bools={"A": ["-A", "--all"], "u": ["-u", "--update"], "p": ["-p"], "v": ["-v"], "f": ["-f", "--force"]}, cmd="git add")
        if not pos and not o["A"] and not o["u"]:
            return Result("Nothing specified, nothing added.\nhint: Maybe you wanted to say 'git add .'?\n", "", 0)
        idx = dict(gitsim.index_tree(repo))
        wt = gitsim.work_tree(vfs, root)
        targets = []
        if o["A"] or "." in pos and sess.cwd == root:
            targets = sorted(set(idx) | set(wt))
        else:
            for p in pos:
                ap = sess.path(p)
                rel = posixpath.relpath(ap, root)
                hits = [f for f in set(idx) | set(wt) if f == rel or rel == "." or f.startswith(rel.rstrip("/") + "/")]
                if not hits:
                    raise Fail(f"fatal: pathspec '{p}' did not match any files", 128)
                targets += hits
        for f in targets:
            if o["u"] and f not in idx:
                continue
            if f in wt:
                idx[f] = wt[f]
            else:
                idx.pop(f, None)
        gitsim.set_index(repo, idx)
        gitsim.save(sess, root, repo)
        return ""
    if sub in ("restore", "rm"):
        pos, o, _ = parse_flags(rest, bools={"staged": ["--staged", "-S"], "cached": ["--cached"], "r": ["-r"], "f": ["-f"]}, values={"source": ["--source", "-s"]}, cmd="git")
        idx = dict(gitsim.index_tree(repo))
        head = gitsim.commit_tree(repo, gitsim.head_commit(repo))
        for p in pos:
            rel = posixpath.relpath(sess.path(p), root)
            if sub == "rm":
                if rel not in idx:
                    raise Fail(f"fatal: pathspec '{p}' did not match any files", 128)
                idx.pop(rel)
                if not o["cached"] and vfs.exists(f"{root}/{rel}"):
                    vfs.remove(f"{root}/{rel}")
            elif o["staged"]:
                if rel in head:
                    idx[rel] = head[rel]
                else:
                    idx.pop(rel, None)
            else:
                for r_ in _match_paths(idx, rel, p):
                    vfs.write(f"{root}/{r_}", idx[r_], owner=sess.username, make_parents=True)
        gitsim.set_index(repo, idx)
        gitsim.save(sess, root, repo)
        return join(f"rm '{p}'" for p in pos) if sub == "rm" else ""
    if sub == "commit":
        pos, o, _ = parse_flags(rest, values={"m": ["-m", "--message"]}, bools={"a": ["-a", "--all"], "amend": ["--amend"], "no-edit": ["--no-edit"],
                                                                                 "allow-empty": ["--allow-empty"], "am": ["-am"], "no-verify": ["--no-verify"], "q": ["-q"]}, cmd="git commit")
        if o["am"]:
            o["a"] = True
            o["m"] = pos.pop(0) if pos else None
        if not o["m"] and not (o["amend"] and o["no-edit"]):
            if sess.interactive:
                o["m"] = sess.readline("Mensaje del commit (editor simulado): ").strip()
            if not o["m"]:
                raise Fail("Aborting commit due to empty commit message.", 1)
        if o["a"]:
            idx = dict(gitsim.index_tree(repo))
            wt = gitsim.work_tree(vfs, root)
            for f in list(idx):
                if f in wt:
                    idx[f] = wt[f]
                else:
                    idx.pop(f)
            gitsim.set_index(repo, idx)
        idx = gitsim.index_tree(repo)
        parent = gitsim.head_commit(repo)
        if o["amend"]:
            if not parent:
                raise Fail("fatal: You have nothing to amend.", 128)
            prev = repo["commits"][parent]
            msg = o["m"] or prev["msg"]
            parent_for_new = prev["parent"]
            if repo["remote_refs"].get(repo["head"]) == parent:
                warn = "(aviso: estás reescribiendo un commit ya publicado; necesitarás push --force)"
            else:
                warn = ""
        else:
            if gitsim.tree_hash(idx) == (repo["commits"][parent]["tree"] if parent else gitsim.tree_hash({})) and not o["allow-empty"]:
                staged, unstaged, untracked, _ = _status(sess, root, repo)
                raise Fail(f"On branch {repo['head']}\n" + ("Changes not staged for commit:\n" + "\n".join(f"\tmodified:   {f}" for _, f in unstaged) + "\n\n" if unstaged else "")
                           + ("no changes added to commit (use \"git add\" and/or \"git commit -a\")" if unstaged or untracked else "nothing to commit, working tree clean"), 1)
            msg, parent_for_new, warn = o["m"], parent, ""
        cid = gitsim.make_commit(repo, dict(idx), msg, _author(sess), parent_for_new)
        if repo["head"].startswith("detached:"):
            repo["head"] = f"detached:{cid}"
        else:
            repo["branches"][repo["head"]] = cid
        gitsim.gc(repo)
        gitsim.save(sess, root, repo)
        changed = len(set(gitsim.commit_tree(repo, parent_for_new).items()) ^ set(idx.items())) if parent_for_new else len(idx)
        return Result(f"[{repo['head'] if not repo['head'].startswith('detached') else 'detached HEAD'} {cid[:7]}] {msg}\n {max(1, changed // 2)} file(s) changed\n", warn, 0)
    if sub == "log":
        pos, o, _ = parse_flags(rest, values={"n": ["-n", "--max-count"], "format": ["--format", "--pretty"], "author": ["--author"]},
                                bools={"oneline": ["--oneline"], "graph": ["--graph"], "stat": ["--stat"], "all": ["--all"], "decorate": ["--decorate"], "p": ["-p"]}, cmd="git log")
        nums = [a for a in pos if a.startswith("-") and a[1:].isdigit()]
        n = int(o["n"] or (nums[0][1:] if nums else 50))
        cid = gitsim.resolve_ref(repo, pos[0]) if pos and not pos[0].startswith("-") else gitsim.head_commit(repo)
        if not cid:
            raise Fail(f"fatal: your current branch '{repo['head']}' does not have any commits yet", 128)
        out = []
        refs = {}
        for b, h in repo["branches"].items():
            refs.setdefault(h, []).append(b)
        for b, h in repo["remote_refs"].items():
            refs.setdefault(h, []).append(f"origin/{b}")
        for t, h in repo["tags"].items():
            refs.setdefault(h, []).append(f"tag: {t}")
        while cid and n > 0:
            cm = repo["commits"][cid]
            if o["author"] and o["author"] not in cm["author"]:
                cid = cm["parent"]
                continue
            deco = ""
            if cid in refs:
                names = refs[cid]
                if cid == gitsim.head_commit(repo) and not repo["head"].startswith("detached"):
                    names = [f"HEAD -> {repo['head']}" if x == repo["head"] else x for x in names]
                deco = " (" + ", ".join(names) + ")"
            if o["oneline"] or (o["format"] and "oneline" in o["format"]):
                out.append(("* " if o["graph"] else "") + c(cid[:7], "yellow") + c(deco, "cyan") + " " + cm["msg"])
            elif o["format"]:
                f = o["format"].replace("format:", "").replace("%h", cid[:7]).replace("%H", cid).replace("%s", cm["msg"]).replace("%an", cm["author"].split(" <")[0]) \
                    .replace("%ar", age(cm["ts"]) + " ago").replace("%ad", cm["ts"])
                out.append(f)
            else:
                out += [c(f"commit {cid}", "yellow") + c(deco, "cyan"), f"Author: {cm['author']}", f"Date:   {cm['ts']}", "", f"    {cm['msg']}", ""]
                if o["stat"] and cm["parent"]:
                    a, b = gitsim.commit_tree(repo, cm["parent"]), gitsim.commit_tree(repo, cid)
                    out += [f" {f} | changed" for f in sorted(set(a) | set(b)) if a.get(f) != b.get(f)] + [""]
            cid = cm["parent"]
            n -= 1
        return join(out)
    if sub == "show":
        pos = [a for a in rest if not a.startswith("-")]
        ref = pos[0] if pos else "HEAD"
        if ":" in ref:
            r, _, path = ref.partition(":")
            tree = gitsim.commit_tree(repo, gitsim.resolve_ref(repo, r or "HEAD"))
            if path not in tree:
                raise Fail(f"fatal: path '{path}' does not exist in '{r}'", 128)
            return tree[path]
        cid = gitsim.resolve_ref(repo, ref)
        cm = repo["commits"][cid]
        out = [c(f"commit {cid}", "yellow"), f"Author: {cm['author']}", f"Date:   {cm['ts']}", "", f"    {cm['msg']}", ""]
        a, b = gitsim.commit_tree(repo, cm["parent"]), gitsim.commit_tree(repo, cid)
        for f in sorted(set(a) | set(b)):
            if a.get(f) != b.get(f):
                if "--stat" in rest:
                    out.append(f" {f} | changed")
                else:
                    out += [f"diff --git a/{f} b/{f}"] + _colorize(_udiff(a.get(f), b.get(f), f))
        return join(out)
    if sub == "diff":
        pos, o, _ = parse_flags(rest, bools={"staged": ["--staged", "--cached"], "stat": ["--stat"], "name-only": ["--name-only"]}, cmd="git diff")
        paths = [posixpath.relpath(sess.path(p), root) for p in pos if not gitsim_is_ref(repo, p)]
        refs = [p for p in pos if gitsim_is_ref(repo, p)]
        if refs:
            a = gitsim.commit_tree(repo, gitsim.resolve_ref(repo, refs[0]))
            b = gitsim.commit_tree(repo, gitsim.resolve_ref(repo, refs[1])) if len(refs) > 1 else gitsim.work_tree(vfs, root)
        elif o["staged"]:
            a, b = gitsim.commit_tree(repo, gitsim.head_commit(repo)), gitsim.index_tree(repo)
        else:
            a, b = gitsim.index_tree(repo), gitsim.work_tree(vfs, root)
            b = {k: v for k, v in b.items() if k in a}
        out = []
        for f in sorted(set(a) | set(b)):
            if paths and not any(f == p or f.startswith(p.rstrip("/") + "/") for p in paths):
                continue
            if a.get(f) != b.get(f):
                if o["name-only"]:
                    out.append(f)
                elif o["stat"]:
                    d = _udiff(a.get(f), b.get(f), f)
                    plus = sum(1 for l in d if l.startswith("+") and not l.startswith("+++"))
                    minus = sum(1 for l in d if l.startswith("-") and not l.startswith("---"))
                    out.append(f" {f} | {plus + minus} {'+' * plus}{'-' * minus}")
                else:
                    out += [c(f"diff --git a/{f} b/{f}", "bold")] + _colorize(_udiff(a.get(f), b.get(f), f))
        return join(out)
    if sub == "branch":
        pos, o, _ = parse_flags(rest, bools={"a": ["-a", "--all"], "d": ["-d", "--delete"], "D": ["-D"], "r": ["-r"], "v": ["-v", "-vv"],
                                             "show-current": ["--show-current"], "M": ["-M", "-m"]}, cmd="git branch")
        if o["show-current"]:
            return repo["head"] if not repo["head"].startswith("detached") else ""
        if o["d"] or o["D"]:
            for b in pos:
                if b not in repo["branches"]:
                    raise Fail(f"error: branch '{b}' not found.", 1)
                if b == repo["head"]:
                    raise Fail(f"error: Cannot delete branch '{b}' checked out at '{root}'", 1)
                if o["d"] and not _is_ancestor(repo, repo["branches"][b], repo["branches"].get("main")):
                    raise Fail(f"error: The branch '{b}' is not fully merged.\nIf you are sure you want to delete it, run 'git branch -D {b}'.", 1)
                del repo["branches"][b]
            gitsim.save(sess, root, repo)
            return join(f"Deleted branch {b}." for b in pos)
        if o["M"] and pos:
            new = pos[-1]
            old = pos[0] if len(pos) > 1 else repo["head"]
            repo["branches"][new] = repo["branches"].pop(old)
            if repo["head"] == old:
                repo["head"] = new
            gitsim.save(sess, root, repo)
            return ""
        if pos:
            name = pos[0]
            if name in repo["branches"]:
                raise Fail(f"fatal: a branch named '{name}' already exists", 128)
            repo["branches"][name] = gitsim.resolve_ref(repo, pos[1]) if len(pos) > 1 else gitsim.head_commit(repo)
            gitsim.save(sess, root, repo)
            return ""
        out = [("* " + c(b, "green")) if b == repo["head"] else "  " + b for b in sorted(repo["branches"])]
        if o["a"] or o["r"]:
            out = ([] if o["r"] else out) + [c(f"  remotes/origin/{b}", "red") for b in sorted(repo["remote_refs"])]
        return join(out)
    if sub in ("checkout", "switch"):
        pos, o, rest2 = parse_flags(rest, values={"b": ["-b"], "c": ["-c", "--create"], "B": ["-B"]}, bools={"f": ["-f", "--force"], "detach": ["--detach"], "-": ["-"]}, cmd=f"git {sub}")
        if rest2 is not None:
            idx = gitsim.index_tree(repo)
            n = 0
            for p in rest2:
                for rel in _match_paths(idx, posixpath.relpath(sess.path(p), root), p):
                    cur = vfs.read(f"{root}/{rel}") if vfs.isfile(f"{root}/{rel}") else None
                    n += cur != idx[rel]
                    vfs.write(f"{root}/{rel}", idx[rel], owner=sess.username, make_parents=True)
            return Result("", f"Updated {n} path{'s' if n != 1 else ''} from the index", 0)
        new_branch = o["b"] or o["c"] or o["B"]
        target = new_branch or (pos[0] if pos else None)
        if not target:
            raise Fail(f"fatal: missing branch or commit argument", 128)
        staged, unstaged, _, wt = _status(sess, root, repo)
        old_tree = gitsim.commit_tree(repo, gitsim.head_commit(repo))
        if new_branch:
            if new_branch in repo["branches"] and not o["B"]:
                raise Fail(f"fatal: a branch named '{new_branch}' already exists", 128)
            repo["branches"][new_branch] = gitsim.resolve_ref(repo, pos[0]) if pos else gitsim.head_commit(repo)
            repo["head"] = new_branch
            gitsim.save(sess, root, repo)
            return Result("", f"Switched to a new branch '{new_branch}'", 0)
        if target in repo["branches"]:
            cid = repo["branches"][target]
            new_head = target
        elif target in repo["remote_refs"]:
            repo["branches"][target] = repo["remote_refs"][target]
            cid, new_head = repo["remote_refs"][target], target
        else:
            if sub == "switch" and not o["detach"]:
                raise Fail(f"fatal: invalid reference: {target}", 128)
            cid = gitsim.resolve_ref(repo, target)
            new_head = f"detached:{cid}"
        new_tree = gitsim.commit_tree(repo, cid)
        if (staged or unstaged) and not o["f"]:
            conflicts = [f for _, f in unstaged + staged if old_tree.get(f) != new_tree.get(f)]
            if conflicts:
                raise Fail("error: Your local changes to the following files would be overwritten by checkout:\n\t" + "\n\t".join(conflicts) +
                           "\nPlease commit your changes or stash them before you switch branches.\nAborting", 1)
        keep = {f: wt[f] for _, f in unstaged if f in wt}
        gitsim.checkout_tree(sess, root, old_tree, {**new_tree, **keep})
        repo["head"] = new_head
        gitsim.set_index(repo, new_tree)
        gitsim.save(sess, root, repo)
        return Result("", f"Switched to branch '{target}'" if not new_head.startswith("detached") else f"HEAD is now at {cid[:7]} {repo['commits'][cid]['msg']}", 0)
    if sub == "reset":
        pos, o, _ = parse_flags(rest, bools={"hard": ["--hard"], "soft": ["--soft"], "mixed": ["--mixed"]}, cmd="git reset")
        refs = [p for p in pos if gitsim_is_ref(repo, p)]
        paths = [p for p in pos if p not in refs]
        if paths and not refs:
            return git(sess, ["restore", "--staged"] + paths, stdin)
        cid = gitsim.resolve_ref(repo, refs[0] if refs else "HEAD")
        old_tree = gitsim.work_tree(vfs, root)
        tree = gitsim.commit_tree(repo, cid)
        if repo["head"].startswith("detached"):
            repo["head"] = f"detached:{cid}"
        else:
            repo["branches"][repo["head"]] = cid
        if not o["soft"]:
            gitsim.set_index(repo, tree)
        if o["hard"]:
            gitsim.checkout_tree(sess, root, old_tree, tree)
        gitsim.save(sess, root, repo)
        return f"HEAD is now at {cid[:7]} {repo['commits'][cid]['msg']}" if o["hard"] else ""
    if sub == "revert":
        pos = [a for a in rest if not a.startswith("-")]
        if not pos:
            raise Fail("usage: git revert [<options>] <commit-ish>...", 129)
        staged, unstaged, _, _ = _status(sess, root, repo)
        if staged or unstaged:
            raise Fail("error: your local changes would be overwritten by revert.\nhint: commit your changes or stash them to proceed.\nfatal: revert failed", 128)
        cid = gitsim.resolve_ref(repo, pos[0])
        cm = repo["commits"][cid]
        if not cm["parent"]:
            raise Fail("error: cannot revert the root commit", 1)
        before, after = gitsim.commit_tree(repo, cm["parent"]), gitsim.commit_tree(repo, cid)
        head = dict(gitsim.commit_tree(repo, gitsim.head_commit(repo)))
        for f in set(before) | set(after):
            if before.get(f) != after.get(f):
                if head.get(f) != after.get(f):
                    raise Fail(f"error: could not revert {cid[:7]}... {cm['msg']}\nCONFLICT (content): Merge conflict in {f}", 1)
                if f in before:
                    head[f] = before[f]
                else:
                    head.pop(f, None)
        old = gitsim.work_tree(vfs, root)
        new = gitsim.make_commit(repo, head, f'Revert "{cm["msg"]}"\n\nThis reverts commit {cid}.', _author(sess), gitsim.head_commit(repo))
        repo["branches"][repo["head"]] = new
        gitsim.set_index(repo, head)
        gitsim.checkout_tree(sess, root, old, head)
        gitsim.save(sess, root, repo)
        return f"[{repo['head']} {new[:7]}] Revert \"{cm['msg']}\""
    if sub == "merge":
        pos = [a for a in rest if not a.startswith("-")]
        if not pos:
            raise Fail("fatal: No remote for the current branch.", 128)
        theirs = gitsim.resolve_ref(repo, pos[0])
        ours = gitsim.head_commit(repo)
        if _is_ancestor(repo, theirs, ours):
            return "Already up to date."
        old = gitsim.work_tree(vfs, root)
        if _is_ancestor(repo, ours, theirs) and "--no-ff" not in rest:
            repo["branches"][repo["head"]] = theirs
            tree = gitsim.commit_tree(repo, theirs)
            msg = f"Updating {ours[:7]}..{theirs[:7]}\nFast-forward"
        else:
            base = _merge_base(repo, ours, theirs)
            bt, ot, tt = gitsim.commit_tree(repo, base), gitsim.commit_tree(repo, ours), gitsim.commit_tree(repo, theirs)
            tree = dict(ot)
            for f in set(bt) | set(ot) | set(tt):
                if tt.get(f) != bt.get(f):
                    if ot.get(f) != bt.get(f) and ot.get(f) != tt.get(f):
                        raise Fail(f"Auto-merging {f}\nCONFLICT (content): Merge conflict in {f}\nAutomatic merge failed; fix conflicts and then commit the result.\n"
                                   f"(simulador: aborta el merge con 'git merge --abort' -- no se modificó nada)", 1)
                    if f in tt:
                        tree[f] = tt[f]
                    else:
                        tree.pop(f, None)
            new = gitsim.make_commit(repo, tree, f"Merge branch '{pos[0]}' into {repo['head']}", _author(sess), ours, parent2=theirs)
            repo["branches"][repo["head"]] = new
            msg = f"Merge made by the 'ort' strategy."
        gitsim.set_index(repo, tree)
        gitsim.checkout_tree(sess, root, old, tree)
        gitsim.save(sess, root, repo)
        return msg
    if sub == "tag":
        pos, o, _ = parse_flags(rest, values={"m": ["-m"]}, bools={"a": ["-a"], "d": ["-d"], "l": ["-l", "--list"]}, cmd="git tag")
        if o["d"]:
            for t in pos:
                if t not in repo["tags"]:
                    raise Fail(f"error: tag '{t}' not found.", 1)
                del repo["tags"][t]
            gitsim.save(sess, root, repo)
            return join(f"Deleted tag '{t}'" for t in pos)
        if not pos or o["l"]:
            return join(sorted(repo["tags"]))
        if pos[0] in repo["tags"]:
            raise Fail(f"fatal: tag '{pos[0]}' already exists", 128)
        if o["a"] and not o["m"]:
            raise Fail("fatal: (simulador) usa -m 'mensaje' con -a", 128)
        repo["tags"][pos[0]] = gitsim.resolve_ref(repo, pos[1]) if len(pos) > 1 else gitsim.head_commit(repo)
        gitsim.save(sess, root, repo)
        return ""
    if sub == "stash":
        act = rest[0] if rest else "push"
        if act in ("push", "save") or act.startswith("-"):
            staged, unstaged, _, wt = _status(sess, root, repo)
            if not staged and not unstaged:
                return "No local changes to save"
            idx = gitsim.index_tree(repo)
            snap = {f: wt.get(f) for _, f in unstaged + staged}
            th = gitsim.tree_hash(snap)
            repo["trees"][th] = {k: v for k, v in snap.items() if v is not None}
            repo["stash"].insert(0, {"tree": th, "msg": f"WIP on {repo['head']}: {gitsim.head_commit(repo)[:7]}", "deleted": [k for k, v in snap.items() if v is None]})
            head = gitsim.commit_tree(repo, gitsim.head_commit(repo))
            gitsim.checkout_tree(sess, root, gitsim.work_tree(vfs, root), {**gitsim.work_tree(vfs, root), **{f: head[f] for f in snap if f in head}})
            gitsim.set_index(repo, head)
            gitsim.save(sess, root, repo)
            return f"Saved working directory and index state {repo['stash'][0]['msg']}"
        if act == "list":
            return join(f"stash@{{{i}}}: {s['msg']}" for i, s in enumerate(repo["stash"]))
        if act in ("pop", "apply"):
            if not repo["stash"]:
                raise Fail("error: No stash entries found.", 1)
            s = repo["stash"][0]
            for f, content in repo["trees"][s["tree"]].items():
                vfs.write(f"{root}/{f}", content, owner=sess.username, make_parents=True)
            if act == "pop":
                repo["stash"].pop(0)
            gitsim.save(sess, root, repo)
            return "Dropped refs/stash@{0}" if act == "pop" else "Applied stash@{0}"
        if act == "drop":
            if repo["stash"]:
                repo["stash"].pop(0)
            gitsim.save(sess, root, repo)
            return "Dropped refs/stash@{0}"
        raise Fail(f"error: unknown subcommand: {act}", 129)
    if sub == "rev-parse":
        if "--show-toplevel" in rest:
            return root
        if "--abbrev-ref" in rest:
            return repo["head"] if not repo["head"].startswith("detached") else "HEAD"
        ref = next((a for a in rest if not a.startswith("-")), "HEAD")
        cid = gitsim.resolve_ref(repo, ref)
        return cid[:7] if "--short" in rest else cid
    if sub == "remote":
        if not repo.get("remote"):
            return ""
        if "-v" in rest:
            return f"origin\t{repo['remote']} (fetch)\norigin\t{repo['remote']} (push)"
        return "origin"
    if sub in ("fetch",):
        return ""
    if sub == "pull":
        br = repo["head"]
        if repo["remote_refs"].get(br) and repo["branches"].get(br) != repo["remote_refs"][br] and _is_ancestor(repo, repo["branches"][br], repo["remote_refs"][br]):
            return git(sess, ["merge", f"origin/{br}"], stdin)
        return "Already up to date."
    if sub == "push":
        return push(sess, root, repo, rest)
    if sub in ("rebase", "cherry-pick", "bisect", "blame", "reflog", "worktree", "submodule"):
        if sub == "blame" and rest:
            rel = posixpath.relpath(sess.path(rest[-1]), root)
            cid = gitsim.head_commit(repo)
            tree = gitsim.commit_tree(repo, cid)
            if rel not in tree:
                raise Fail(f"fatal: no such path '{rel}' in HEAD", 128)
            a = repo["commits"][cid]["author"].split(" <")[0]
            return join(f"{cid[:8]} ({a:<12} {repo['commits'][cid]['ts'][:10]} {i:>3}) {l}" for i, l in enumerate(tree[rel].splitlines(), 1))
        if sub == "reflog":
            return join(f"{cid[:7]} HEAD@{{{i}}}: commit: {cm['msg']}" for i, (cid, cm) in enumerate(sorted(repo["commits"].items(), key=lambda kv: kv[1]["ts"], reverse=True)[:15]))
        raise Fail(f"(simulador) 'git {sub}' no está soportado; usa merge/revert/reset", 1)
    raise Fail(f"git: '{sub}' is not a git command. See 'git --help'.", 1)


def gitsim_is_ref(repo, p):
    try:
        gitsim.resolve_ref(repo, p)
        return True
    except Fail:
        return False


def _ancestors(repo, cid):
    seen, stack = set(), [cid]
    while stack:
        x = stack.pop()
        if not x or x in seen:
            continue
        seen.add(x)
        cm = repo["commits"].get(x, {})
        stack += [cm.get("parent"), cm.get("parent2")]
    return seen


def _is_ancestor(repo, a, b):
    return a is None or (b is not None and a in _ancestors(repo, b))


def _merge_base(repo, a, b):
    anc = _ancestors(repo, b)
    x = a
    while x and x not in anc:
        x = repo["commits"][x]["parent"]
    return x


def _ahead(repo, local, remote):
    n, x = 0, local
    while x and x != remote and n < 100:
        x = repo["commits"][x]["parent"]
        n += 1
    return n


def push(sess, root, repo, rest):
    pos, o, _ = parse_flags(rest, bools={"u": ["-u", "--set-upstream"], "f": ["-f", "--force"], "force-with-lease": ["--force-with-lease"],
                                         "tags": ["--tags"], "no-verify": ["--no-verify"]}, cmd="git push")
    if not repo.get("remote"):
        raise Fail("fatal: No configured push destination.", 128)
    if pos and pos[0] != "origin":
        raise Fail(f"fatal: '{pos[0]}' does not appear to be a git repository\nfatal: Could not read from remote repository.", 128)
    br = pos[1] if len(pos) > 1 else repo["head"]
    if br.startswith("detached"):
        raise Fail("fatal: You are not currently on a branch.", 128)
    if br not in repo["branches"]:
        raise Fail(f"error: src refspec {br} does not match any\nerror: failed to push some refs to '{repo['remote']}'", 1)
    local, remote = repo["branches"][br], repo["remote_refs"].get(br)
    if o["tags"]:
        return f"To {repo['remote']}\n" + join(f" * [new tag]         {t} -> {t}" for t in repo["tags"])
    if local == remote:
        return Result("", "Everything up-to-date", 0)
    if remote and not _is_ancestor(repo, remote, local) and not (o["f"] or o["force-with-lease"]):
        raise Fail(f"To {repo['remote']}\n ! [rejected]        {br} -> {br} (non-fast-forward)\nerror: failed to push some refs to '{repo['remote']}'\n"
                   "hint: Updates were rejected because the tip of your current branch is behind its remote counterpart.", 1)
    if br == "main" and (o["f"] or o["force-with-lease"]):
        raise Fail(f"remote: error: GH006: Protected branch update failed for refs/heads/main.\nremote: error: Cannot force-push to this branch\n"
                   f"To {repo['remote']}\n ! [remote rejected] main -> main (protected branch hook declined)", 1)
    repo["remote_refs"][br] = local
    gitsim.save(sess, root, repo)
    out = [f"Enumerating objects: 9, done.", f"Writing objects: 100% (5/5), done.", f"To {repo['remote']}",
           f"   {(remote or '0000000')[:7]}..{local[:7]}  {br} -> {br}" if remote else f" * [new branch]      {br} -> {br}"]
    if o["u"]:
        out.append(f"branch '{br}' set up to track 'origin/{br}'.")
    if br != "main":
        out.append(f"remote:\nremote: Create a pull request for '{br}' on GitHub by visiting:\nremote:      https://github.com/tienda/{posixpath.basename(root)}/pull/new/{br}\n"
                   f"remote: (o con: gh pr create --base main --head {br} --title '...')")
        return join(out)
    from .ci import trigger
    summary = trigger(sess, root, local, br, "push")
    return join(out) + (summary or "")


# ------------------------------------------------------------------ gh / glab
@command("gh", "glab", help="CLI de GitHub/GitLab (pipelines y PRs)", usage="gh run list | gh run view ID --log-failed | gh workflow run ci.yml | gh pr create/list/merge", area=A)
def gh(sess, args, stdin):
    from .ci import runs_for, print_run, trigger, rerun
    if not args:
        return "Work seamlessly with GitHub from the command line.\n\nCORE COMMANDS: pr, run, workflow, repo, auth"
    root = gitsim.find_root(sess)
    sub = args[0]
    if sub == "ci":  # glab ci ...
        args = ["run"] + args[1:]
        sub = "run"
    if sub == "auth":
        return f"github.com\n  ✓ Logged in to github.com account {sess.username} (keyring)\n  - Token scopes: 'repo', 'workflow', 'read:org'"
    if not root:
        raise Fail("failed to run git: fatal: not a git repository (or any of the parent directories): .git")
    repo = gitsim.load(sess, root)
    if sub == "repo" and len(args) > 1 and args[1] == "view":
        return f"tienda/{posixpath.basename(root)}\n{repo['remote']}\nDefault branch: main"
    if sub == "run":
        act = args[1] if len(args) > 1 else "list"
        if act in ("list", "ls"):
            runs = runs_for(sess, root)
            rows = [["✓" if r["conclusion"] == "success" else "X" if r["conclusion"] == "failure" else "*", r["title"][:40], r["workflow"], r["branch"], r["event"], r["id"],
                     f"{r['duration']}s", age(r["started"]) + " ago"] for r in runs[:20]]
            return table(["STATUS", "TITLE", "WORKFLOW", "BRANCH", "EVENT", "ID", "ELAPSED", "AGE"], rows, "  ")
        if act == "view":
            pos = [a for a in args[2:] if not a.startswith("-")]
            runs = runs_for(sess, root)
            if not runs:
                raise Fail("no runs found")
            r = next((x for x in runs if str(x["id"]) == pos[0]), None) if pos else runs[0]
            if not r:
                raise Fail(f"could not find any workflow run with ID {pos[0]}")
            return print_run(r, log="--log" in args, failed_only="--log-failed" in args)
        if act == "rerun":
            pos = [a for a in args[2:] if not a.startswith("-")]
            return rerun(sess, root, pos[0] if pos else None)
        if act == "watch":
            runs = runs_for(sess, root)
            return print_run(runs[0]) if runs else "no runs"
        raise Fail(f"unknown command \"{act}\" for \"gh run\"")
    if sub == "workflow":
        act = args[1] if len(args) > 1 else "list"
        wf = [f for f in (sess.vfs.listdir(f"{root}/.github/workflows") if sess.vfs.isdir(f"{root}/.github/workflows") else [])]
        if act in ("list", "ls"):
            return table(["NAME", "STATE", "ID"], [[w.rsplit(".", 1)[0], "active", 1000 + i] for i, w in enumerate(wf)], "  ")
        if act == "run":
            if len(args) < 3 or args[2] not in wf:
                raise Fail(f"could not find any workflows named {args[2] if len(args) > 2 else ''}")
            ref = next((args[i + 1] for i, a in enumerate(args) if a in ("--ref", "-r") and i + 1 < len(args)), "main")
            cid = repo["remote_refs"].get(ref)
            if not cid:
                raise Fail(f"could not create workflow dispatch event: HTTP 422: No ref found for: {ref}")
            return "✓ Created workflow_dispatch event for ci.yml at " + ref + "\n" + (trigger(sess, root, cid, ref, "workflow_dispatch") or "")
        raise Fail(f"unknown command \"{act}\" for \"gh workflow\"")
    if sub in ("pr", "mr"):
        act = args[1] if len(args) > 1 else "list"
        pos, o, _ = parse_flags(args[2:], values={"base": ["-B", "--base"], "head": ["-H", "--head"], "title": ["-t", "--title"], "body": ["-b", "--body"]},
                                bools={"squash": ["-s", "--squash"], "merge": ["-m", "--merge"], "fill": ["--fill"], "delete-branch": ["-d", "--delete-branch"]}, cmd="gh pr")
        prs = repo.setdefault("prs", [])
        if act in ("list", "ls"):
            return table(["ID", "TITLE", "BRANCH", "STATE"], [[f"#{p['id']}", p["title"], p["head"], p["state"]] for p in prs if p["state"] == "OPEN"] or [], "  ") \
                if any(p["state"] == "OPEN" for p in prs) else "no open pull requests in tienda/" + posixpath.basename(root)
        if act == "create":
            head = o["head"] or repo["head"]
            if head == "main":
                raise Fail("must be on a branch named differently than \"main\"")
            if head not in repo["remote_refs"]:
                raise Fail(f"aborted: you must first push the current branch to a remote, or use the --head flag (git push -u origin {head})")
            title = o["title"] or (repo["commits"][repo["remote_refs"][head]]["msg"] if o["fill"] else None)
            if not title:
                raise Fail("must provide `--title` and `--body` (or `--fill`) when not running interactively")
            pid = len(prs) + 1
            prs.append({"id": pid, "title": title, "head": head, "base": o["base"] or "main", "state": "OPEN"})
            gitsim.save(sess, root, repo)
            from .ci import trigger as trg
            summary = trg(sess, root, repo["remote_refs"][head], head, "pull_request", deploy=False)
            return f"https://github.com/tienda/{posixpath.basename(root)}/pull/{pid}\n" + (summary or "")
        if act == "merge":
            pid = int(pos[0].lstrip("#")) if pos else None
            pr = next((p for p in prs if p["id"] == pid and p["state"] == "OPEN"), None) if pid else next((p for p in prs if p["state"] == "OPEN"), None)
            if not pr:
                raise Fail("no open pull request found")
            runs = [r for r in runs_for(sess, root) if r["branch"] == pr["head"]]
            if runs and runs[0]["conclusion"] != "success":
                raise Fail(f"X Pull request #{pr['id']} is not mergeable: the base branch policy prohibits the merge (checks failing: gh run view {runs[0]['id']})")
            head_c = repo["remote_refs"][pr["head"]]
            base_c = repo["remote_refs"].get("main")
            tree = gitsim.commit_tree(repo, head_c)
            new = gitsim.make_commit(repo, tree, f"{pr['title']} (#{pr['id']})", _author(sess), base_c)
            repo["remote_refs"]["main"] = new
            pr["state"] = "MERGED"
            if o["delete-branch"]:
                repo["remote_refs"].pop(pr["head"], None)
            gitsim.save(sess, root, repo)
            summary = trigger(sess, root, new, "main", "push")
            return f"✓ Squashed and merged pull request #{pr['id']} ({pr['title']})\n(usa 'git switch main && git pull' para traer el cambio)\n" + (summary or "")
        if act == "view":
            pr = next((p for p in prs if pos and p["id"] == int(pos[0].lstrip("#"))), prs[-1] if prs else None)
            if not pr:
                raise Fail("no pull requests found")
            return f"{pr['title']} #{pr['id']}\n{pr['state']} • {pr['head']} -> {pr['base']}"
        raise Fail(f"unknown command \"{act}\" for \"gh pr\"")
    raise Fail(f"unknown command \"{sub}\" for \"gh\"")


def _match_paths(idx, rel, spec):
    """Expande un pathspec ('.', directorio o fichero) a las rutas del índice."""
    if rel in idx:
        return [rel]
    pref = "" if rel in (".", "") else rel.rstrip("/") + "/"
    found = [k for k in idx if k.startswith(pref)]
    if not found:
        raise Fail(f"error: pathspec '{spec}' did not match any file(s) known to git", 1)
    return found
