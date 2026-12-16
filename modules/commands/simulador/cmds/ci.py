"""CI/CD: ejecuta los workflows .github/workflows/*.yml del commit empujado, con los comandos reales del simulador.
Comandos: act, make, jenkins-cli. (gh run/workflow están en gitcmd.py)."""
import posixpath
import re

import yaml

from . import command
from .. import gitsim
from ..util import Fail, Result, parse_flags, now_iso, age, c, table
from .linux import join

A = "CI/CD"
JENKINS_JOBS = {"php-api": "php-backend", "webapp": "webapp", "go-orders": "go-orders", "go-payments": "go-payments"}


def load_workflows(tree):
    out = []
    for path, content in sorted(tree.items()):
        if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
            try:
                wf = yaml.safe_load(content) or {}
            except yaml.YAMLError as e:
                out.append((path, None, f"Invalid workflow file: {path}: {str(e).splitlines()[0]}"))
                continue
            if not isinstance(wf, dict) or "jobs" not in wf:
                out.append((path, None, f"Invalid workflow file: {path}: 'jobs' is required"))
                continue
            out.append((path, wf, None))
    return out


def _on(wf):
    # PyYAML interpreta la clave 'on' como True
    return wf.get("on", wf.get(True, {})) or {}


def wants(wf, event, branch):
    on = _on(wf)
    if isinstance(on, str):
        on = {on: {}}
    if isinstance(on, list):
        on = {k: {} for k in on}
    if event == "jenkins" or event == "workflow_dispatch":
        return True
    if event not in on:
        return False
    spec = on.get(event) or {}
    branches = spec.get("branches") if isinstance(spec, dict) else None
    return not branches or branch in branches


def _run_step(sess, sh, script, workdir):
    """Ejecuta un bloque 'run' línea a línea con semántica bash -e. Devuelve (rc, log)."""
    sess.cwd = workdir
    log = []
    lines, buf = [], ""
    for raw in script.splitlines():
        if raw.rstrip().endswith("\\"):
            buf += raw.rstrip()[:-1] + " "
            continue
        lines.append(buf + raw)
        buf = ""
    if buf:
        lines.append(buf)
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        log.append(c(f"$ {s}", "cyan"))
        r = sh.capture(s)
        if r.out:
            log += r.out.rstrip("\n").splitlines()
        if r.err:
            log += r.err.rstrip("\n").splitlines()
        if r.rc != 0:
            log.append(c(f"Error: Process completed with exit code {r.rc}.", "red"))
            return r.rc, log
    return 0, log


def run_workflow(sess, repo_root, repo_name, tree, wf_path, wf, commit, branch, event, title, deploy=True, local=False, only_job=None):
    from ..shell import Shell
    st = sess.state
    rid = st.get("next_run_id", 8123456700) + 1
    st["next_run_id"] = rid
    ws = f"/tmp/ci/{repo_name}-{rid}"
    vfs = sess.wvfs()
    if not local:
        vfs.mkdir(ws, parents=True, owner=sess.username)
        for rel, content in tree.items():
            vfs.write(f"{ws}/{rel}", content, owner=sess.username, make_parents=True)
            if rel.endswith(".sh"):
                vfs.set_attr(f"{ws}/{rel}", mode="755")
    else:
        ws = repo_root
    saved = (dict(sess.env), sess.ci, sess.interactive, sess.override_context, sess.state.get("cwd"), list(sess.state.get("host_stack") or []))
    env = {"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_SHA": commit, "GITHUB_REF_NAME": branch, "GITHUB_REF": f"refs/heads/{branch}",
           "GITHUB_EVENT_NAME": event, "GITHUB_WORKSPACE": ws, "GITHUB_RUN_ID": str(rid), "GITHUB_REPOSITORY": f"tienda/{repo_name}"}
    for k, v in (wf.get("env") or {}).items():
        env[k] = str(v)
    sess.state["host_stack"] = []
    sess.env.update(env)
    sess.ci = env
    sess.interactive = False
    sh = Shell(sess)
    jobs_out = []
    results = {}
    try:
        for jname, job in (wf.get("jobs") or {}).items():
            needs = job.get("needs") or []
            needs = [needs] if isinstance(needs, str) else needs
            jr = {"name": jname, "steps": [], "conclusion": "success"}
            if only_job and jname != only_job:
                continue
            if any(results.get(n) != "success" for n in needs if not only_job):
                jr["conclusion"] = "skipped"
                results[jname] = "skipped"
                jobs_out.append(jr)
                continue
            if not deploy and "deploy" in jname:
                jr["conclusion"] = "skipped"
                jr["note"] = "los despliegues sólo se ejecutan en push a main" if not local else "act: despliegues omitidos en local"
                results[jname] = "skipped"
                jobs_out.append(jr)
                continue
            for k, v in (job.get("env") or {}).items():
                sess.env[k] = str(v)
            for i, step in enumerate(job.get("steps") or [], 1):
                sname = step.get("name") or (step.get("run", "").splitlines()[0][:50] if step.get("run") else step.get("uses", f"step {i}"))
                if "uses" in step:
                    jr["steps"].append({"name": sname, "rc": 0, "log": [f"(simulador) acción {step['uses']} ejecutada"]})
                    continue
                if "run" not in step:
                    jr["steps"].append({"name": sname, "rc": 1, "log": ["Error: step sin 'run' ni 'uses'"]})
                    jr["conclusion"] = "failure"
                    break
                if local and re.search(r"docker push|kubectl .*apply|kustomize edit", step["run"]):
                    jr["steps"].append({"name": sname, "rc": 0, "log": ["(act) paso con efectos remotos omitido en ejecución local"]})
                    continue
                rc, log = _run_step(sess, sh, str(step["run"]), ws)
                jr["steps"].append({"name": sname, "rc": rc, "log": log})
                if rc != 0:
                    jr["conclusion"] = "failure"
                    break
            results[jname] = jr["conclusion"]
            jobs_out.append(jr)
    finally:
        env_saved, sess.ci, sess.interactive, sess.override_context, cwd, hs = saved
        sess.state["env"] = env_saved
        sess.state["cwd"] = cwd
        sess.state["host_stack"] = hs
        sess.save()
        if not local and vfs.exists(ws):
            vfs.remove(ws, recursive=True)
    concl = "failure" if any(j["conclusion"] == "failure" for j in jobs_out) else "success"
    run = {"id": rid, "repo": repo_name, "root": repo_root, "workflow": wf.get("name") or posixpath.basename(wf_path), "branch": branch, "event": event,
           "commit": commit, "title": title, "conclusion": concl, "started": now_iso(), "duration": 20 + 17 * len(jobs_out), "jobs": jobs_out}
    if not local:
        sess.store.put("ci.run", f"{rid}", run)
        if concl == "success" and deploy:
            _commit_platform_changes(sess, run)
    sess.store.audit("_", "ci.run", repo_name, f"{run['workflow']} {concl}")
    return run


def _commit_platform_changes(sess, run):
    """El job de deploy edita overlays (kustomize edit): el bot de CI lo commitea en platform-k8s (GitOps)."""
    root = f"{sess.home}/repos/platform-k8s"
    repo = gitsim.load(sess, root)
    if not repo or repo["head"] != "main":
        return
    head = gitsim.commit_tree(repo, gitsim.head_commit(repo))
    wt = gitsim.work_tree(sess.wvfs(), root)
    changed = {f: v for f, v in wt.items() if f.startswith("overlays/") and f.endswith("kustomization.yaml") and head.get(f) != v}
    if not changed:
        return
    tree = dict(head)
    tree.update(changed)
    cid = gitsim.make_commit(repo, tree, f"ci: deploy {run['repo']} {run['commit'][:7]} [skip ci]", "ci-bot <ci-bot@tienda.example.com>", gitsim.head_commit(repo))
    repo["branches"]["main"] = cid
    repo["remote_refs"]["main"] = cid
    idx = dict(gitsim.index_tree(repo))
    idx.update(changed)
    gitsim.set_index(repo, idx)
    gitsim.save(sess, root, repo)


def summary(run):
    sym = {"success": c("✓", "green"), "failure": c("X", "red"), "skipped": c("-", "gray")}
    out = [f"remote: ⧗ GitHub Actions: '{run['workflow']}' #{run['id']} ({run['event']} en {run['branch']}, {run['commit'][:7]})"]
    for j in run["jobs"]:
        out.append(f"remote:   {sym[j['conclusion']]} {j['name']}" + (f"  ({j['note']})" if j.get("note") else ""))
    out.append(f"remote: {'✓ Pipeline OK' if run['conclusion'] == 'success' else c('✗ Pipeline FALLIDO', 'red')} -> gh run view {run['id']}" +
               (" --log-failed" if run["conclusion"] != "success" else ""))
    return "\n" + join(out)


def trigger(sess, root, commit, branch, event, deploy=None):
    repo = gitsim.load(sess, root)
    tree = gitsim.commit_tree(repo, commit)
    msg = repo["commits"][commit]["msg"]
    if "[skip ci]" in msg:
        return ""
    wfs = load_workflows(tree)
    if not wfs:
        return ""
    out = []
    for path, wf, err in wfs:
        if err:
            out.append(f"\nremote: X {err}")
            continue
        if not wants(wf, event, branch):
            continue
        dep = (event in ("push", "jenkins", "workflow_dispatch") and branch == "main") if deploy is None else deploy
        run = run_workflow(sess, root, posixpath.basename(root), tree, path, wf, commit, branch, event, msg.splitlines()[0], deploy=dep)
        out.append(summary(run))
    return "".join(out)


def runs_for(sess, root):
    name = posixpath.basename(root)
    runs = [r for r in sess.store.list("ci.run") if r["repo"] == name]
    return sorted(runs, key=lambda r: r["id"], reverse=True)


def print_run(r, log=False, failed_only=False):
    sym = {"success": c("✓", "green"), "failure": c("X", "red"), "skipped": c("-", "gray")}
    if log or failed_only:
        out = []
        for j in r["jobs"]:
            if failed_only and j["conclusion"] != "failure":
                continue
            for s in j["steps"]:
                if failed_only and s["rc"] == 0:
                    continue
                out += [f"{j['name']}\t{s['name']}\t{l}" for l in s["log"]]
        return join(out) if out else "(sin pasos fallidos)"
    out = [f"{sym[r['conclusion']]} {r['branch']} {r['workflow']} · {r['id']}", f"Triggered via {r['event']} {age(r['started'])} ago", "", "JOBS"]
    for j in r["jobs"]:
        if j["conclusion"] == "skipped":
            out.append(f"{sym['skipped']} {j['name']} (skipped)" + (f" — {j['note']}" if j.get("note") else ""))
            continue
        out.append(f"{sym[j['conclusion']]} {j['name']} in {10 + 7 * len(j['steps'])}s")
        if j["conclusion"] == "failure":
            for s in j["steps"]:
                out.append(f"  {sym['success'] if s['rc'] == 0 else sym['failure']} {s['name']}")
    if r["conclusion"] == "failure":
        out += ["", "ANNOTATIONS", c("X Process completed with exit code 1.", "red"), "", f"To see what failed, try: gh run view {r['id']} --log-failed"]
    out.append(f"View this run on GitHub: https://github.com/tienda/{r['repo']}/actions/runs/{r['id']}")
    return join(out)


def rerun(sess, root, rid=None):
    runs = runs_for(sess, root)
    r = next((x for x in runs if str(x["id"]) == str(rid)), None) if rid else (runs[0] if runs else None)
    if not r:
        raise Fail(f"could not find any workflow run with ID {rid}")
    return f"✓ Requested rerun of run {r['id']}" + trigger(sess, root, r["commit"], r["branch"], r["event"] if r["event"] != "pull_request" else "pull_request",
                                                          deploy=(r["event"] == "push" and r["branch"] == "main"))


# ------------------------------------------------------------------ act
@command("act", help="Ejecuta workflows de GitHub Actions en local", usage="act -l | act push | act -j test", area=A)
def act(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"j": ["-j", "--job"], "W": ["-W", "--workflows"], "P": ["-P", "--platform"]}, bools={"l": ["-l", "--list"], "n": ["-n", "--dryrun"]}, cmd="act")
    root = gitsim.find_root(sess) or sess.cwd
    tree = gitsim.work_tree(sess.vfs, root)
    wfs = load_workflows(tree)
    if not wfs:
        raise Fail("Error: workflows path .github/workflows not found / sin workflows")
    event = pos[0] if pos else "push"
    if o["l"]:
        rows = []
        for path, wf, err in wfs:
            if wf:
                for i, (jn, j) in enumerate((wf.get("jobs") or {}).items()):
                    rows.append([i, jn, jn, wf.get("name", ""), posixpath.basename(path), ",".join(k if isinstance(k, str) else "on" for k in _on(wf))])
        return table(["Stage", "Job ID", "Job name", "Workflow name", "Workflow file", "Events"], rows)
    out = []
    for path, wf, err in wfs:
        if err:
            raise Fail(err)
        if not wants(wf, event, "main") and not o["j"]:
            continue
        if o["n"]:
            out.append(f"*DRYRUN* [{wf.get('name')}] jobs: {', '.join(wf['jobs'])}")
            continue
        run = run_workflow(sess, root, posixpath.basename(root), tree, path, wf, "0000000local", "main", event, "act", deploy=False, local=True, only_job=o["j"])
        for j in run["jobs"]:
            for s in j["steps"]:
                out.append(f"[{run['workflow']}/{j['name']}] ⭐ Run {s['name']}")
                out += [f"[{run['workflow']}/{j['name']}]   | {l}" for l in s["log"]]
                out.append(f"[{run['workflow']}/{j['name']}]   {'✅  Success' if s['rc'] == 0 else '❌  Failure'} - {s['name']}")
            if j["conclusion"] == "skipped":
                out.append(f"[{run['workflow']}/{j['name']}] (omitido: {j.get('note', 'dependencias fallidas')})")
        if run["conclusion"] != "success":
            return Result(join(out), "Error: Job 'test' failed", 1)
    return join(out)


# ------------------------------------------------------------------ make
def parse_makefile(text):
    targets, order, cur, vars_ = {}, [], None, {}
    for raw in text.splitlines():
        if raw.startswith("\t"):
            if cur is None:
                raise Fail("Makefile:1: *** recipe commences before first target.  Stop.", 2)
            targets[cur]["recipe"].append(raw[1:])
            continue
        line = raw.split("#")[0].rstrip()
        if not line.strip():
            continue
        if raw.startswith("    ") and cur:
            raise Fail(f"Makefile:{text.splitlines().index(raw) + 1}: *** missing separator (did you mean TAB instead of 8 spaces?).  Stop.", 2)
        m = re.match(r"^([\w.\-]+)\s*[:?]?=\s*(.*)$", line)
        if m and ":" not in line.split("=")[0]:
            vars_[m.group(1)] = m.group(2)
            continue
        m = re.match(r"^([\w.\-/ ]+):(?!=)\s*(.*)$", line)
        if m:
            for t in m.group(1).split():
                if t == ".PHONY":
                    continue
                targets[t] = {"deps": m.group(2).split(), "recipe": []}
                order.append(t)
                cur = t
            continue
        raise Fail(f"Makefile:{text.splitlines().index(raw) + 1}: *** missing separator.  Stop.", 2)
    return targets, order, vars_


@command("make", help="Ejecuta objetivos de un Makefile", usage="make [target] (p.ej. make test, make lint)", area=A)
def make(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"C": ["-C"], "f": ["-f"]}, bools={"n": ["-n", "--dry-run"], "s": ["-s"], "k": ["-k"]}, cmd="make")
    d = sess.path(o["C"]) if o["C"] else sess.cwd
    mf = posixpath.join(d, o["f"] or "Makefile")
    if not sess.vfs.isfile(mf):
        raise Fail("make: *** No targets specified and no makefile found.  Stop." if not pos else f"make: *** No rule to make target '{pos[0]}'.  Stop.", 2)
    targets, order, vars_ = parse_makefile(sess.vfs.read(mf))
    goals = [p for p in pos if "=" not in p] or order[:1]
    for p in pos:
        if "=" in p:
            k, v = p.split("=", 1)
            vars_[k] = v
    from ..shell import Shell
    sh = Shell(sess)
    out, done = [], set()
    old = sess.cwd

    def build(t, stack=()):
        if t in done:
            return
        if t not in targets:
            if sess.vfs.exists(posixpath.join(d, t)):
                return
            raise Fail(join(out + [f"make: *** No rule to make target '{t}'.  Stop."]), 2)
        if t in stack:
            raise Fail(f"make: Circular {t} <- {stack[-1]} dependency dropped.", 2)
        for dep in targets[t]["deps"]:
            build(dep, stack + (t,))
        for line in targets[t]["recipe"]:
            cmd = re.sub(r"\$\((\w+)\)", lambda m: vars_.get(m.group(1), sess.env.get(m.group(1), "")), line).replace("$$", "$")
            silent = cmd.startswith("@")
            cmd = cmd.lstrip("@-")
            if not silent and not o["s"]:
                out.append(cmd)
            if o["n"]:
                continue
            sess.cwd = d
            r = sh.capture(cmd)
            if r.out:
                out.append(r.out.rstrip("\n"))
            if r.err:
                out.append(r.err.rstrip("\n"))
            if r.rc != 0 and not line.lstrip("@").startswith("-"):
                ln = sess.vfs.read(mf).splitlines().index(line if line.startswith("\t") else "\t" + line) + 1 if ("\t" + line) in sess.vfs.read(mf).splitlines() else 0
                raise Fail(join(out + [f"make: *** [Makefile:{ln}: {t}] Error {r.rc}"]), 2)
        done.add(t)
    try:
        for g in goals:
            if g in done:
                out.append(f"make: '{g}' is up to date.")
            build(g)
    finally:
        sess.cwd = old
    return join(out) if out else f"make: Nothing to be done for '{goals[0]}'."


# ------------------------------------------------------------------ jenkins-cli
@command("jenkins-cli", help="CLI de Jenkins (jobs que replican los pipelines)", usage="jenkins-cli list-jobs | jenkins-cli build php-api -s -v | jenkins-cli console php-api", area=A)
def jenkins_cli(sess, args, stdin):
    rest = []
    i = 0
    while i < len(args):
        if args[i] in ("-s", "-auth", "-http", "-webSocket") and args[i] in ("-auth",) or args[i] == "-auth":
            i += 2
            continue
        rest.append(args[i])
        i += 1
    if rest and rest[0] == "-s" and len(rest) > 1 and rest[1].startswith("http"):
        rest = rest[2:]
    if not rest or rest[0] == "help":
        return "  build\n    Builds a job, and optionally waits until its completion.\n  console\n    Retrieves console output of a build.\n  list-jobs\n    Lists all jobs.\n  who-am-i\n    Reports your credential and permissions."
    sub = rest[0]
    if sub == "who-am-i":
        return f"Authenticated as: {sess.username}\nAuthorities:\n  authenticated"
    if sub == "version":
        return "2.452.2"
    if sub == "list-jobs":
        return join(JENKINS_JOBS)
    job = next((a for a in rest[1:] if not a.startswith("-")), None)
    if sub in ("build", "console", "get-job"):
        if job not in JENKINS_JOBS:
            raise Fail(f"ERROR: No such job '{job}'" + (f"\nDid you mean {list(JENKINS_JOBS)}?" if job else ""), 3)
        root = f"{sess.home}/repos/{JENKINS_JOBS[job]}"
        repo = gitsim.load(sess, root)
        if sub == "get-job":
            return f"<?xml version='1.1' encoding='UTF-8'?>\n<flow-definition plugin=\"workflow-job\">\n  <description>Pipeline de {job}</description>\n  <definition class=\"org.jenkinsci.plugins.workflow.cps.CpsScmFlowDefinition\">\n    <scm><userRemoteConfigs><url>{repo['remote']}</url></userRemoteConfigs><branches><name>*/main</name></branches></scm>\n    <scriptPath>.github/workflows/ci.yml</scriptPath>\n  </definition>\n</flow-definition>"
        if sub == "build":
            cid = repo["remote_refs"].get("main")
            res = trigger(sess, root, cid, "main", "jenkins")
            runs = runs_for(sess, root)
            r = runs[0] if runs else None
            if "-s" in rest or "-f" in rest:
                if r and r["conclusion"] != "success":
                    return Result(f"Started {job} #{r['id'] % 1000}\nCompleted {job} #{r['id'] % 1000} : FAILURE" + (("\n" + print_run(r, log=True)) if "-v" in rest else ""), "", 1)
                return f"Started {job} #{r['id'] % 1000 if r else 1}\n" + (print_run(r, log=True) + "\n" if "-v" in rest and r else "") + f"Completed {job} #{r['id'] % 1000 if r else 1} : SUCCESS"
            return ""
        runs = runs_for(sess, root)
        if not runs:
            raise Fail(f"ERROR: Build {job} #lastBuild does not exist", 3)
        return print_run(runs[0], log=True) + f"\nFinished: {'SUCCESS' if runs[0]['conclusion'] == 'success' else 'FAILURE'}"
    raise Fail(f"ERROR: No such command {sub}", 255)
