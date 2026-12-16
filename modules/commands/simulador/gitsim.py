"""Modelo git simplificado persistido como recurso 'git.repo' (árboles = instantáneas)."""
import fnmatch
import posixpath

from .util import Fail, now_iso, ago_iso, sha


def tree_hash(tree):
    import json
    return sha(json.dumps(tree, sort_keys=True), 40)


def ignored(rel, patterns):
    parts = rel.split("/")
    for pat in patterns:
        pat = pat.strip()
        if not pat or pat.startswith("#"):
            continue
        if pat.endswith("/"):
            if pat[:-1] in parts[:-1] or any(fnmatch.fnmatch(p, pat[:-1]) for p in parts[:-1]):
                return True
        elif fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(parts[-1], pat):
            return True
    return False


def work_tree(vfs, root):
    pats = []
    gi = posixpath.join(root, ".gitignore")
    if vfs.isfile(gi):
        pats = vfs.read(gi).splitlines()
    out = {}
    for p in vfs.walk(root):
        if p == root or not vfs.isfile(p):
            continue
        rel = p[len(root) + 1:]
        if rel.startswith(".git/") or ignored(rel, pats):
            continue
        out[rel] = vfs.read(p)
    return out


def find_root(sess, start=None):
    p = start or sess.cwd
    while True:
        if sess.store.get("git.repo", p):
            return p
        if p == "/":
            return None
        p = posixpath.dirname(p)


def load(sess, root):
    return sess.store.get("git.repo", root)


def save(sess, root, repo):
    sess.store.put("git.repo", root, repo)


def head_commit(repo):
    ref = repo["head"]
    if ref.startswith("detached:"):
        return ref.split(":", 1)[1]
    return repo["branches"].get(ref)


def commit_tree(repo, cid):
    if not cid:
        return {}
    return repo["trees"][repo["commits"][cid]["tree"]]


def make_commit(repo, tree, msg, author, parent, ts=None, parent2=None):
    th = tree_hash(tree)
    repo["trees"][th] = tree
    ts = ts or now_iso()
    cid = sha(f"{th}{parent}{msg}{ts}{author}", 40)
    repo["commits"][cid] = {"tree": th, "msg": msg, "author": author, "ts": ts, "parent": parent, "parent2": parent2}
    return cid


def init_seed_repo(store, vfs, path, msgs, author, remote):
    tree = work_tree(vfs, path)
    repo = {"head": "main", "branches": {}, "commits": {}, "trees": {}, "remote": remote, "remote_refs": {}, "tags": {}, "stash": [],
            "prs": [], "index": None}
    parent = None
    n = len(msgs)
    for i, m in enumerate(msgs):
        parent = make_commit(repo, tree, m, f"{author} <{author}@tienda.example.com>" if i == n - 1 else "Equipo Plataforma <plataforma@tienda.example.com>",
                             parent, ago_iso((n - i) * 86400 * 3))
    repo["branches"]["main"] = parent
    repo["remote_refs"]["main"] = parent
    repo["index"] = tree_hash(tree)
    store.put("git.repo", path, repo)


def index_tree(repo):
    return repo["trees"].get(repo["index"]) if repo.get("index") else commit_tree(repo, head_commit(repo))


def set_index(repo, tree):
    th = tree_hash(tree)
    repo["trees"][th] = tree
    repo["index"] = th


def gc(repo):
    used = {c["tree"] for c in repo["commits"].values()} | {repo.get("index")} | {s["tree"] for s in repo.get("stash", [])}
    repo["trees"] = {k: v for k, v in repo["trees"].items() if k in used}


def resolve_ref(repo, ref):
    if ref in (None, "HEAD"):
        return head_commit(repo)
    base, tilde = ref, 0
    if "~" in ref:
        base, _, n = ref.partition("~")
        tilde = int(n or 1)
    elif ref.endswith("^"):
        base, tilde = ref[:-1], 1
    if base == "HEAD":
        cid = head_commit(repo)
    elif base in repo["branches"]:
        cid = repo["branches"][base]
    elif base in repo["tags"]:
        cid = repo["tags"][base]
    elif base.startswith("origin/") and base[7:] in repo["remote_refs"]:
        cid = repo["remote_refs"][base[7:]]
    else:
        matches = [c for c in repo["commits"] if c.startswith(base)] if len(base) >= 4 else []
        if len(matches) != 1:
            raise Fail(f"fatal: ambiguous argument '{ref}': unknown revision or path not in the working tree.\nUse '--' to separate paths from revisions", 128)
        cid = matches[0]
    for _ in range(tilde):
        cid = repo["commits"][cid]["parent"]
        if cid is None:
            raise Fail(f"fatal: ambiguous argument '{ref}': unknown revision or path not in the working tree.", 128)
    return cid


def checkout_tree(sess, root, old_tree, new_tree):
    vfs = sess.vfs
    for rel in old_tree:
        if rel not in new_tree and vfs.exists(f"{root}/{rel}"):
            vfs.remove(f"{root}/{rel}")
    for rel, content in new_tree.items():
        vfs.write(f"{root}/{rel}", content, owner=sess.file_owner(), make_parents=True)
