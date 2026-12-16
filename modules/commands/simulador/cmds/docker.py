"""Contenedores: docker / docker compose / podman / buildah / nerdctl en la estación; crictl / ctr en nodos."""
import json
import posixpath
import random
import re

import yaml

from . import command
from .. import k8s
from ..util import Fail, Result, parse_flags, table, age, now_iso, sha, ago_iso
from .linux import join

A = "Contenedores"


def _need_workstation(sess, name):
    if sess.host["type"] != "workstation":
        raise Fail(f"{name}: command not found (en nodos de Kubernetes se usa crictl)", 127)


def _image_ref(ref):
    repo, tag = k8s.split_image(ref)
    return repo, tag


def _local_images(sess):
    return sess.store.list("docker.image")


def _find_image(sess, ref):
    repo, tag = _image_ref(ref)
    img = sess.store.get("docker.image", f"{repo}:{tag}")
    if img:
        return f"{repo}:{tag}", img
    for i in _local_images(sess):
        if i["id"].startswith(ref) or i["id"][7:].startswith(ref):
            return i["_name"], i
    return None, None


def docker_build(sess, ctx_dir, tag, dockerfile=None, build_args=None, quiet=False, prog="docker"):
    vfs = sess.vfs
    ctx = sess.path(ctx_dir)
    if not vfs.isdir(ctx):
        raise Fail(f'ERROR: unable to prepare context: path "{ctx_dir}" not found')
    df_path = sess.path(dockerfile) if dockerfile else posixpath.join(ctx, "Dockerfile")
    if not vfs.isfile(df_path):
        raise Fail(f"ERROR: failed to solve: failed to read dockerfile: open Dockerfile: no such file or directory")
    if tag and not re.fullmatch(r"[a-z0-9]+(?:[._\-/][a-z0-9]+)*(?::\d+)?(?:/[a-z0-9._\-]+)*(?::[\w][\w.\-]{0,127})?", tag):
        raise Fail(f'ERROR: invalid tag "{tag}": repository name must be lowercase')
    lines = [l.strip() for l in vfs.read(df_path).splitlines() if l.strip() and not l.strip().startswith("#")]
    steps, stages, out = [], set(), []
    out.append(f"[+] Building {random.uniform(5, 40):.1f}s (12/12) FINISHED")
    out.append(" => [internal] load build definition from Dockerfile")
    n = 0
    for l in lines:
        instr, _, rest = l.partition(" ")
        instr = instr.upper()
        if instr not in ("FROM", "RUN", "COPY", "ADD", "WORKDIR", "ENV", "ARG", "EXPOSE", "CMD", "ENTRYPOINT", "USER", "LABEL", "HEALTHCHECK", "VOLUME", "SHELL"):
            raise Fail(f"ERROR: failed to solve: dockerfile parse error on line {lines.index(l) + 1}: unknown instruction: {instr}")
        if instr == "FROM":
            m = re.match(r"(\S+)(?:\s+AS\s+(\S+))?", rest, re.I)
            base = m.group(1)
            if base not in stages and base != "scratch" and not k8s.image_exists(sess.store, base):
                raise Fail(f"ERROR: failed to solve: {base}: failed to resolve source metadata for docker.io/library/{base}: not found")
            if m.group(2):
                stages.add(m.group(2))
            out.append(f" => [stage-{len(stages)} 1/x] FROM {base}")
        elif instr in ("COPY", "ADD"):
            parts = rest.split()
            if parts and parts[0].startswith("--from="):
                src_stage = parts[0].split("=", 1)[1]
                if src_stage not in stages and not k8s.image_exists(sess.store, src_stage) and not src_stage.startswith("composer"):
                    raise Fail(f"ERROR: failed to solve: failed to compute cache key: \"{src_stage}\": not found")
                continue
            parts = [p for p in parts if not p.startswith("--")]
            for src in parts[:-1]:
                if src == ".":
                    continue
                if not vfs.exists(posixpath.normpath(posixpath.join(ctx, src))):
                    raise Fail(f'ERROR: failed to solve: failed to compute cache key: failed to calculate checksum of ref: "/{src}": not found')
            n += 1
            out.append(f" => [{n}] {instr} {rest}")
        elif instr == "RUN":
            n += 1
            from .lang import build_step_check
            err = build_step_check(sess, ctx, rest)
            if err:
                out.append(f" => ERROR [{n}] RUN {rest}")
                raise Fail(f"ERROR: failed to solve: process \"/bin/sh -c {rest}\" did not complete successfully: exit code: 1\n{err}", 1, out=join(out))
            out.append(f" => [{n}] RUN {rest[:70]}")
    out += [" => exporting to image", f" => => writing image sha256:{sha(tag or ctx + now_iso(), 64)}", f" => => naming to docker.io/{tag}" if tag else ""]
    img_id = "sha256:" + sha((tag or "") + now_iso() + ctx, 64)
    if tag:
        repo, t = _image_ref(tag)
        sess.store.put("docker.image", f"{repo}:{t}", {"id": img_id, "created": now_iso(), "size_mb": random.randint(40, 220),
                                                      "source": ctx, "dockerfile": df_path})
    return "\n".join(l for l in out if l) if not quiet else img_id


def docker_push(sess, ref):
    repo, tag = _image_ref(ref)
    name, img = _find_image(sess, ref)
    if not img:
        raise Fail(f"An image does not exist locally with the tag: {repo}")
    host = repo.split("/")[0] if "." in repo.split("/")[0] else "docker.io"
    if host == "registry.tienda.io":
        if host not in sess.state.get("docker_logins", []) and not sess.ci:
            raise Fail(f"unauthorized: authentication required (ejecuta 'az acr login -n tiendaregistry' o 'docker login {host}')")
        reg = sess.store.get("registry.repo", repo) or {"tags": {}}
        if tag in reg["tags"] and tag not in ("latest", "dev"):
            pass  # sobreescribir tags inmutables es mala práctica; se permite pero se avisa
        reg["tags"][tag] = {"digest": "sha256:" + sha(img["id"], 64), "pushed": now_iso(), "size_mb": img["size_mb"]}
        sess.store.put("registry.repo", repo, reg)
    else:
        raise Fail(f"denied: requested access to the resource is denied (sólo puedes publicar en registry.tienda.io)")
    d = sha(img["id"], 64)
    return join([f"The push refers to repository [{repo}]", f"{d[:12]}: Pushed", f"{tag}: digest: sha256:{d} size: 1786"])


@command("docker", "podman", "nerdctl", help="Contenedores en tu estación (build, push, run, ps, logs, compose...)",
         usage="docker build -t repo:tag . | docker push repo:tag | docker run -d -p 8080:80 nginx | docker ps -a", area=A)
def docker(sess, args, stdin):
    _need_workstation(sess, "docker")
    if not args or args[0] in ("--help", "-h"):
        return "Usage:  docker [OPTIONS] COMMAND\n\nCommands: build, push, pull, images, tag, rmi, run, ps, logs, exec, stop, start, rm, inspect, login, logout, system, compose, version, info, stats"
    sub, rest = args[0], args[1:]
    if sub == "image" and rest:
        sub, rest = {"ls": "images", "build": "build", "push": "push", "pull": "pull", "rm": "rmi", "prune": "image-prune", "inspect": "inspect", "tag": "tag", "history": "history"}.get(rest[0], rest[0]), rest[1:]
    if sub == "container" and rest:
        sub, rest = {"ls": "ps"}.get(rest[0], rest[0]), rest[1:]
    if sub == "buildx" and rest and rest[0] == "build":
        sub, rest = "build", rest[1:]
    if sub == "version":
        return "Client: Docker Engine - Community\n Version:           26.1.3\n API version:       1.45\n\nServer: Docker Engine - Community\n Engine:\n  Version:          26.1.3"
    if sub == "info":
        return f"Client:\n Context:    default\nServer:\n Containers: {len(sess.store.list('docker.container'))}\n Images: {len(_local_images(sess))}\n Storage Driver: overlay2\n Cgroup Driver: systemd\n Kernel Version: 6.5.0-41-generic"
    if sub == "build":
        pos, o, _ = parse_flags(rest, values={"t": ["-t", "--tag"], "f": ["-f", "--file"], "platform": ["--platform"], "target": ["--target"],
                                              "progress": ["--progress"]}, multi={"build-arg": ["--build-arg"]},
                                bools={"no-cache": ["--no-cache"], "q": ["-q", "--quiet"], "pull": ["--pull"], "push": ["--push"], "load": ["--load"]}, cmd="docker")
        if not pos:
            raise Fail('ERROR: "docker buildx build" requires exactly 1 argument.\nUsage:  docker buildx build [OPTIONS] PATH | URL | -')
        out = docker_build(sess, pos[0], o["t"], o["f"], o["build-arg"], o["q"])
        if o["push"] and o["t"]:
            out += "\n" + docker_push(sess, o["t"])
        return out
    if sub == "push":
        if not rest:
            raise Fail('"docker push" requires exactly 1 argument.')
        return docker_push(sess, rest[-1])
    if sub == "pull":
        if not rest:
            raise Fail('"docker pull" requires exactly 1 argument.')
        ref = rest[-1]
        if not k8s.image_exists(sess.store, ref):
            repo, tag = _image_ref(ref)
            raise Fail(f"Error response from daemon: manifest for {repo}:{tag} not found: manifest unknown: manifest unknown")
        repo, tag = _image_ref(ref)
        if repo.startswith("registry.tienda.io") and "registry.tienda.io" not in sess.state.get("docker_logins", []):
            raise Fail("Error response from daemon: Head \"https://registry.tienda.io/v2/...\": unauthorized: authentication required")
        sess.store.put("docker.image", f"{repo}:{tag}", {"id": "sha256:" + sha(ref, 64), "created": ago_iso(86400 * 7), "size_mb": random.randint(20, 200)})
        return join([f"{tag}: Pulling from {repo}", f"{sha(ref, 12)}: Pull complete", f"Digest: sha256:{sha(ref, 64)}", f"Status: Downloaded newer image for {repo}:{tag}", f"{repo}:{tag}"])
    if sub == "images":
        imgs = _local_images(sess)
        if "-q" in rest:
            return join(i["id"][7:19] for i in imgs)
        rows = [[i["_name"].rsplit(":", 1)[0], i["_name"].rsplit(":", 1)[1], i["id"][7:19], age(i["created"]) + " ago", f"{i['size_mb']}MB"] for i in imgs]
        return table(["REPOSITORY", "TAG", "IMAGE ID", "CREATED", "SIZE"], rows)
    if sub == "tag":
        if len(rest) != 2:
            raise Fail('"docker tag" requires exactly 2 arguments.')
        name, img = _find_image(sess, rest[0])
        if not img:
            raise Fail(f"Error response from daemon: No such image: {rest[0]}")
        repo, tag = _image_ref(rest[1])
        sess.store.put("docker.image", f"{repo}:{tag}", dict(img))
        return ""
    if sub == "rmi":
        out = []
        for ref in [r for r in rest if not r.startswith("-")]:
            name, img = _find_image(sess, ref)
            if not img:
                raise Fail(f"Error response from daemon: No such image: {ref}")
            using = [c_ for c_ in sess.store.list("docker.container") if c_["image"] == name]
            if using and "-f" not in rest:
                raise Fail(f"Error response from daemon: conflict: unable to remove repository reference \"{name}\" (must force) - container {using[0]['id'][:12]} is using its referenced image")
            sess.store.delete("docker.image", name)
            out += [f"Untagged: {name}", f"Deleted: {img['id']}"]
        return join(out)
    if sub == "run":
        pos, o, _ = parse_flags(rest, values={"name": ["--name"], "network": ["--network"], "entrypoint": ["--entrypoint"], "w": ["-w", "--workdir"],
                                              "memory": ["-m", "--memory"], "cpus": ["--cpus"], "restart": ["--restart"], "u": ["-u", "--user"]},
                                multi={"p": ["-p", "--publish"], "e": ["-e", "--env"], "v": ["-v", "--volume"], "env-file": ["--env-file"]},
                                bools={"d": ["-d", "--detach"], "rm": ["--rm"], "i": ["-i"], "t": ["-t"], "privileged": ["--privileged"]}, cmd="docker")
        if not pos:
            raise Fail('"docker run" requires at least 1 argument.')
        image = pos[0]
        name_, img = _find_image(sess, image)
        if not img:
            if not k8s.image_exists(sess.store, image):
                raise Fail(f"Unable to find image '{image}' locally\ndocker: Error response from daemon: manifest for {image} not found: manifest unknown.", 125)
            docker(sess, ["pull", image], "")
            name_, img = _find_image(sess, image)
        ports = {}
        for p in o["p"]:
            hp, _, cp = p.rpartition(":")
            if not hp or not cp.split("/")[0].isdigit():
                raise Fail(f"docker: Invalid containerPort: {p}.", 125)
            if any(str(hp) in c_.get("ports", {}) for c_ in sess.store.list("docker.container") if c_["state"] == "running"):
                raise Fail(f"docker: Error response from daemon: driver failed programming external connectivity: Bind for 0.0.0.0:{hp} failed: port is already allocated.", 125)
            ports[hp] = cp
        cname = o["name"] or random.choice(["eager", "quirky", "brave", "sleepy"]) + "_" + random.choice(["turing", "hopper", "lovelace", "knuth"])
        if sess.store.get("docker.container", cname):
            raise Fail(f'docker: Error response from daemon: Conflict. The container name "/{cname}" is already in use.', 125)
        cid = sha(cname + now_iso(), 64)
        cmd = pos[1:]
        one_shot = bool(cmd) and cmd[0] in ("echo", "env", "printenv", "cat", "ls", "date", "uname", "true", "go", "php", "node", "npm", "composer")
        ctr = {"id": cid, "image": name_, "state": "exited" if one_shot else "running", "ports": ports, "pid": random.randint(5000, 9000),
               "created": now_iso(), "cmd": " ".join(cmd) or "default", "env": o["e"], "exit_code": 0,
               "logs": [f"{now_iso()} container {cname} started from {name_}"] + ([" ".join(cmd[1:])] if cmd and cmd[0] == "echo" else [])}
        if not (o["rm"] and one_shot):
            sess.store.put("docker.container", cname, ctr)
        if one_shot:
            if cmd[0] == "echo":
                return " ".join(cmd[1:])
            if cmd[0] in ("env", "printenv"):
                return join(["PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", f"HOSTNAME={cid[:12]}"] + o["e"])
            return f"(simulador) comando '{' '.join(cmd)}' ejecutado en el contenedor"
        return cid if o["d"] else f"(simulador) contenedor {cname} arrancado en primer plano; se deja corriendo en segundo plano. 'docker logs {cname}'"
    if sub == "ps":
        ctrs = sess.store.list("docker.container")
        if "-a" not in rest and "--all" not in rest:
            ctrs = [c_ for c_ in ctrs if c_["state"] == "running"]
        if "-q" in rest:
            return join(c_["id"][:12] for c_ in ctrs)
        rows = [[c_["id"][:12], c_["image"], f'"{c_["cmd"][:20]}"', age(c_["created"]) + " ago",
                 "Up " + age(c_["created"]) if c_["state"] == "running" else f"Exited ({c_['exit_code']}) {age(c_['created'])} ago",
                 ", ".join(f"0.0.0.0:{h}->{p}/tcp" for h, p in c_.get("ports", {}).items()), c_["_name"]] for c_ in ctrs]
        return table(["CONTAINER ID", "IMAGE", "COMMAND", "CREATED", "STATUS", "PORTS", "NAMES"], rows)

    def find_ctr(ref):
        for c_ in sess.store.list("docker.container"):
            if c_["_name"] == ref or c_["id"].startswith(ref):
                return c_
        raise Fail(f"Error response from daemon: No such container: {ref}")
    if sub == "logs":
        pos = [r for r in rest if not r.startswith("-")]
        if not pos:
            raise Fail('"docker logs" requires exactly 1 argument.')
        c_ = find_ctr(pos[-1])
        return join(c_.get("logs", []))
    if sub in ("stop", "start", "restart", "kill", "pause", "unpause"):
        out = []
        for ref in [r for r in rest if not r.startswith("-")]:
            c_ = find_ctr(ref)
            c_["state"] = "exited" if sub in ("stop", "kill") else "running"
            c_["exit_code"] = 137 if sub == "kill" else 0 if sub != "stop" else 143
            sess.store.put("docker.container", c_["_name"], c_)
            out.append(ref)
        return join(out)
    if sub == "rm":
        out = []
        for ref in [r for r in rest if not r.startswith("-")]:
            c_ = find_ctr(ref)
            if c_["state"] == "running" and "-f" not in rest and "--force" not in rest:
                raise Fail(f"Error response from daemon: You cannot remove a running container {c_['id']}. Stop the container before attempting removal or force remove")
            sess.store.delete("docker.container", c_["_name"])
            out.append(ref)
        return join(out)
    if sub == "exec":
        pos, o, _ = parse_flags(rest, bools={"i": ["-i"], "t": ["-t"], "d": ["-d"]}, multi={"e": ["-e"]}, values={"u": ["-u"], "w": ["-w"]}, cmd="docker")
        if len(pos) < 2:
            raise Fail('"docker exec" requires at least 2 arguments.')
        c_ = find_ctr(pos[0])
        if c_["state"] != "running":
            raise Fail(f"Error response from daemon: Container {c_['id'][:12]} is not running")
        return f"(simulador) '{' '.join(pos[1:])}' ejecutado dentro de {c_['_name']}"
    if sub == "inspect":
        pos = [r for r in rest if not r.startswith("-")]
        out = []
        for ref in pos:
            try:
                c_ = find_ctr(ref)
                out.append({"Id": c_["id"], "Name": "/" + c_["_name"], "Image": c_["image"], "State": {"Status": c_["state"], "ExitCode": c_["exit_code"]},
                            "Config": {"Env": c_.get("env", [])}, "NetworkSettings": {"IPAddress": "172.17.0.2", "Ports": {f"{p}/tcp": [{"HostPort": h}] for h, p in c_.get("ports", {}).items()}}})
            except Fail:
                name, img = _find_image(sess, ref)
                if not img:
                    raise Fail(f"Error: No such object: {ref}")
                out.append({"Id": img["id"], "RepoTags": [name], "Created": img["created"], "Size": img["size_mb"] * 1024 * 1024})
        fmt = next((r.split("=", 1)[1] for r in rest if r.startswith("--format=")), None)
        if fmt:
            from .kubectl import JP
            return join(JP.render_template(o_, fmt.replace("{{", "{").replace("}}", "}").replace("{.", "{.")) for o_ in out)
        return json.dumps(out, indent=4)
    if sub == "history":
        name, img = _find_image(sess, rest[-1] if rest else "")
        if not img:
            raise Fail(f"Error response from daemon: No such image: {rest[-1] if rest else ''}")
        return table(["IMAGE", "CREATED", "CREATED BY", "SIZE"], [[img["id"][7:19], age(img["created"]) + " ago", "CMD [\"/app\"]", "0B"],
                                                                  ["<missing>", age(img["created"]) + " ago", "COPY /out/app /app # buildkit", f"{img['size_mb'] - 8}MB"]])
    if sub in ("login",):
        pos, o, _ = parse_flags(rest, values={"u": ["-u", "--username"], "p": ["-p", "--password"]}, bools={"password-stdin": ["--password-stdin"]}, cmd="docker")
        host = pos[0] if pos else "docker.io"
        if not o["u"]:
            o["u"] = sess.readline("Username: ")
        pw = o["p"] or (stdin.strip() if o["password-stdin"] else sess.read_secret("Password: "))
        if not pw:
            raise Fail("Error: Cannot perform an interactive login from a non TTY device")
        if host == "registry.tienda.io" and o["u"] != "00000000-0000-0000-0000-000000000000" and len(pw) < 8:
            raise Fail("Error response from daemon: Get \"https://registry.tienda.io/v2/\": unauthorized: authentication required")
        if o["p"]:
            warn = "WARNING! Using --password via the CLI is insecure. Use --password-stdin."
        else:
            warn = ""
        logins = sess.state.setdefault("docker_logins", [])
        if host not in logins:
            logins.append(host)
        sess.save()
        return Result("Login Succeeded\n", warn, 0)
    if sub == "logout":
        logins = sess.state.setdefault("docker_logins", [])
        host = rest[0] if rest else "docker.io"
        if host in logins:
            logins.remove(host)
        sess.save()
        return f"Removing login credentials for {host}"
    if sub == "system":
        if rest and rest[0] == "df":
            imgs = _local_images(sess)
            return table(["TYPE", "TOTAL", "ACTIVE", "SIZE", "RECLAIMABLE"], [["Images", len(imgs), 0, f"{sum(i['size_mb'] for i in imgs)}MB", f"{sum(i['size_mb'] for i in imgs)}MB (100%)"],
                                                                         ["Containers", len(sess.store.list('docker.container')), 0, "0B", "0B"], ["Local Volumes", 0, 0, "0B", "0B"], ["Build Cache", 12, 0, "1.2GB", "1.2GB"]])
        if rest and rest[0] == "prune":
            if "-f" not in rest and "--force" not in rest and sess.interactive:
                if sess.readline("WARNING! This will remove all stopped containers... Are you sure you want to continue? [y/N] ").strip().lower() != "y":
                    return ""
            n = 0
            for c_ in sess.store.list("docker.container"):
                if c_["state"] != "running":
                    sess.store.delete("docker.container", c_["_name"])
                    n += 1
            if "-a" in rest or "--all" in rest:
                used = {c_["image"] for c_ in sess.store.list("docker.container")}
                for i in _local_images(sess):
                    if i["_name"] not in used:
                        sess.store.delete("docker.image", i["_name"])
            return f"Deleted Containers: {n}\nTotal reclaimed space: {random.randint(100, 2000)}MB"
        raise Fail("Usage:  docker system COMMAND (df | prune | info)")
    if sub == "image-prune":
        return "Total reclaimed space: 0B"
    if sub == "stats":
        rows = [[c_["id"][:12], c_["_name"], f"{random.uniform(0, 5):.2f}%", f"{random.randint(10, 200)}MiB / 31.3GiB"] for c_ in sess.store.list("docker.container") if c_["state"] == "running"]
        return table(["CONTAINER ID", "NAME", "CPU %", "MEM USAGE / LIMIT"], rows)
    if sub in ("network", "volume"):
        if sub == "network":
            return table(["NETWORK ID", "NAME", "DRIVER", "SCOPE"], [["a1b2c3d4e5f6", "bridge", "bridge", "local"], ["b2c3d4e5f6a1", "host", "host", "local"], ["c3d4e5f6a1b2", "none", "null", "local"]])
        return "DRIVER    VOLUME NAME"
    if sub == "compose":
        return compose(sess, rest, stdin)
    raise Fail(f"docker: '{sub}' is not a docker command.\nSee 'docker --help'")


def compose(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"f": ["-f", "--file"], "p": ["-p", "--project-name"]}, bools={"d": ["-d", "--detach"], "build": ["--build"],
                                                                                                        "v": ["-v", "--volumes"]}, cmd="docker compose")
    f = None
    for cand in ([o["f"]] if o["f"] else ["compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"]):
        p = sess.path(cand)
        if sess.vfs.isfile(p):
            f = p
            break
    if not f:
        raise Fail("no configuration file provided: not found")
    try:
        doc = yaml.safe_load(sess.vfs.read(f)) or {}
    except yaml.YAMLError as e:
        raise Fail(f"yaml: {e}")
    svcs = doc.get("services")
    if not isinstance(svcs, dict) or not svcs:
        raise Fail(f"validating {posixpath.basename(f)}: services must be a mapping")
    proj = o["p"] or posixpath.basename(posixpath.dirname(f))
    if not pos:
        raise Fail("Usage:  docker compose [OPTIONS] COMMAND (up | down | ps | logs | config | build)")
    sub = pos[0]
    if sub == "config":
        return yaml.safe_dump(doc, sort_keys=False)
    if sub in ("up", "start"):
        out = []
        for name, s in svcs.items():
            if "image" not in s and "build" not in s:
                raise Fail(f"service \"{name}\" has neither an image nor a build context specified: invalid compose project")
            img = s.get("image") or f"{proj}-{name}:latest"
            if "build" in s:
                ctx = s["build"] if isinstance(s["build"], str) else s["build"].get("context", ".")
                docker_build(sess, posixpath.join(posixpath.dirname(f), ctx), img, quiet=True)
            args_ = ["run", "-d", "--name", f"{proj}-{name}-1"] + sum([["-p", str(p)] for p in s.get("ports", [])], []) + [img]
            ex = sess.store.get("docker.container", f"{proj}-{name}-1")
            if ex:
                ex["state"] = "running"
                sess.store.put("docker.container", f"{proj}-{name}-1", ex)
            else:
                docker(sess, args_, "")
            out.append(f" ✔ Container {proj}-{name}-1  Started")
        return join(out)
    if sub in ("down", "stop"):
        out = []
        for name in svcs:
            if sess.store.delete("docker.container", f"{proj}-{name}-1") if sub == "down" else True:
                out.append(f" ✔ Container {proj}-{name}-1  {'Removed' if sub == 'down' else 'Stopped'}")
        return join(out)
    if sub == "ps":
        rows = [[c_["_name"], c_["image"], c_["_name"].split("-")[-2] if "-" in c_["_name"] else "", "Up" if c_["state"] == "running" else "Exited"]
                for c_ in sess.store.list("docker.container") if c_["_name"].startswith(proj + "-")]
        return table(["NAME", "IMAGE", "SERVICE", "STATUS"], rows)
    if sub == "logs":
        return join(l for c_ in sess.store.list("docker.container") if c_["_name"].startswith(proj + "-") for l in c_.get("logs", []))
    if sub == "build":
        for name, s in svcs.items():
            if "build" in s:
                ctx = s["build"] if isinstance(s["build"], str) else s["build"].get("context", ".")
                docker_build(sess, posixpath.join(posixpath.dirname(f), ctx), s.get("image") or f"{proj}-{name}:latest", quiet=True)
        return " ✔ Build complete"
    raise Fail(f"docker: 'compose {sub}' is not a docker command.")


@command("docker-compose", help="Compose v1 (usa 'docker compose')", area=A)
def docker_compose(sess, args, stdin):
    _need_workstation(sess, "docker-compose")
    return compose(sess, args, stdin)


@command("buildah", help="Construye imágenes OCI", usage="buildah bud -t repo:tag .", area=A)
def buildah(sess, args, stdin):
    _need_workstation(sess, "buildah")
    if args and args[0] in ("bud", "build", "build-using-dockerfile"):
        return docker(sess, ["build"] + args[1:], stdin)
    if args and args[0] in ("push", "images", "tag", "rmi", "login"):
        return docker(sess, args, stdin)
    raise Fail("buildah: (simulador) subcomandos soportados: bud/build, push, images, tag, rmi, login")


# ------------------------------------------------------------------ crictl / ctr (nodos)
def _need_node(sess, name):
    if sess.host["type"] != "node":
        raise Fail(f"{name}: (simulador) crictl/ctr se usan dentro de un nodo: 'ssh azureuser@<nodo>' o 'kubectl debug node/<nodo> -it --image=busybox:1.36'", 127)


@command("crictl", help="CLI del runtime CRI en el nodo", usage="crictl ps | crictl pods | crictl images | crictl logs ID | crictl rmi --prune", area=A)
def crictl(sess, args, stdin):
    _need_node(sess, "crictl")
    h = sess.host
    cluster, node_name = h["cluster"], h["node"]
    node = sess.store.get("Node", node_name, "", cluster)
    pods = [p for p in sess.store.list("Pod", None, cluster) if p["spec"].get("nodeName") == node_name]
    if not args:
        raise Fail("NAME:\n   crictl - client for CRI\n\nCOMMANDS: ps, pods, images, logs, inspect, inspectp, rmi, stats, info, version")
    sub = args[0]
    if sub == "version":
        return "Version:  0.1.0\nRuntimeName:  containerd\nRuntimeVersion:  1.7.15\nRuntimeApiVersion:  v1"
    if sub == "info":
        return json.dumps({"status": {"conditions": [{"type": "RuntimeReady", "status": True}, {"type": "NetworkReady", "status": True}]}}, indent=2)
    if sub == "pods":
        rows = [[k8s.short_hash(p["_name"], 13), age(p["metadata"]["creationTimestamp"]) + " ago", "Ready" if p["status"].get("phase") == "Running" else "NotReady",
                 p["_name"], p["_ns"], 0, "(default)"] for p in pods]
        return table(["POD ID", "CREATED", "STATE", "NAME", "NAMESPACE", "ATTEMPT", "RUNTIME"], rows)
    if sub == "ps":
        show_all = "-a" in args
        rows = []
        for p in pods:
            d = p["x-sim"].get("diag") or {}
            st = "Running" if d.get("state") == "running" else "Exited" if d.get("state") == "crash" else None
            if st is None or (st == "Exited" and not show_all):
                continue
            rows.append([k8s.short_hash(p["_name"] + "c", 13), p["spec"]["containers"][0]["image"].split("/")[-1], age(p["metadata"]["creationTimestamp"]) + " ago",
                         st, p["spec"]["containers"][0]["name"], k8s.pod_restarts(p), k8s.short_hash(p["_name"], 13), p["_name"]])
        return table(["CONTAINER", "IMAGE", "CREATED", "STATE", "NAME", "ATTEMPT", "POD ID", "POD"], rows)
    if sub == "images":
        imgs = sorted({p["spec"]["containers"][0]["image"] for p in pods} | {"registry.tienda.io/php-api:1.7.9", "registry.tienda.io/go-orders:2.2.0", "mcr.microsoft.com/oss/kubernetes/pause:3.6"})
        if "--prune" in args:
            return crictl(sess, ["rmi", "--prune"], stdin)
        return table(["IMAGE", "TAG", "IMAGE ID", "SIZE"], [[i.rsplit(":", 1)[0], i.rsplit(":", 1)[1], k8s.short_hash(i, 13), f"{random.randint(20, 300)}MB"] for i in imgs])
    if sub == "rmi":
        if "--prune" in args or "-q" in args:
            disk = node["x-sim"]["disk"]
            freed = disk.get("images_unused_gb", 0)
            disk["images_gb"] = round(disk["images_gb"] - freed, 1)
            disk["images_unused_gb"] = 0
            sess.store.put("Node", node_name, node, "", cluster)
            from .system import node_disk_changed
            node_disk_changed(sess, cluster, node_name)
            return join([f"Deleted: registry.tienda.io/php-api:1.7.9", "Deleted: registry.tienda.io/go-orders:2.2.0"] if freed else []) + \
                f"(liberados {freed:.1f} GB de imágenes no usadas)"
        return "Deleted: " + " ".join(args[1:])
    if sub in ("logs",):
        pos = [a for a in args[1:] if not a.startswith("-")]
        if not pos:
            raise Fail("crictl logs: ID is required")
        for p in pods:
            if k8s.short_hash(p["_name"] + "c", 13).startswith(pos[0]) or p["_name"] == pos[0]:
                from .kubectl import pod_logs
                return join(pod_logs(sess, cluster, p, p["spec"]["containers"][0]["name"], "-p" in args or "--previous" in args))
        raise Fail(f"rpc error: code = NotFound desc = an error occurred when try to find container \"{pos[0]}\": not found")
    if sub in ("inspect", "inspectp"):
        pos = [a for a in args[1:] if not a.startswith("-")]
        for p in pods:
            if pos and (k8s.short_hash(p["_name"] + "c", 13).startswith(pos[0]) or k8s.short_hash(p["_name"], 13).startswith(pos[0])):
                d = p["x-sim"].get("diag") or {}
                return json.dumps({"status": {"id": k8s.short_hash(p["_name"] + "c", 64), "state": "CONTAINER_RUNNING" if d.get("state") == "running" else "CONTAINER_EXITED",
                                              "exitCode": d.get("exit_code") or 0, "reason": d.get("last") or "", "image": {"image": p["spec"]["containers"][0]["image"]},
                                              "labels": {"io.kubernetes.pod.name": p["_name"], "io.kubernetes.pod.namespace": p["_ns"]}}}, indent=2)
        raise Fail("crictl inspect: no such container")
    if sub == "stats":
        rows = [[k8s.short_hash(p["_name"] + "c", 13), f"{k8s.pod_usage(sess.store, cluster, p)[0] / 10:.2f}", f"{k8s.pod_usage(sess.store, cluster, p)[1]}MB", "4.1kB"] for p in pods if p["status"].get("phase") == "Running"]
        return table(["CONTAINER", "CPU %", "MEM", "DISK"], rows)
    raise Fail(f"crictl: '{sub}' is not a valid command")


@command("ctr", help="Cliente de containerd (bajo nivel)", usage="ctr -n k8s.io images ls | ctr -n k8s.io containers ls", area=A)
def ctr(sess, args, stdin):
    _need_node(sess, "ctr")
    rest = [a for a in args if a not in ("-n", "k8s.io", "--namespace")]
    if rest[:2] in (["images", "ls"], ["image", "ls"], ["i", "ls"]):
        if "k8s.io" not in args:
            return "REF TYPE DIGEST SIZE PLATFORMS LABELS\n(namespace 'default' vacío: las imágenes de Kubernetes están en -n k8s.io)"
        return crictl(sess, ["images"], stdin)
    if rest[:2] in (["containers", "ls"], ["c", "ls"]):
        return crictl(sess, ["ps"], stdin)
    raise Fail("ctr: (simulador) soportado: ctr -n k8s.io images ls | containers ls")
