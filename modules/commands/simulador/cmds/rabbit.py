"""RabbitMQ: rabbitmqctl, rabbitmq-diagnostics, rabbitmq-plugins, rabbitmq-queues (dentro del pod) y rabbitmqadmin (HTTP API)."""
import json
import random

from . import command
from ._ds import locate
from ..util import Fail, parse_flags, table
from .linux import join

A = "Mensajería"


def _in_pod(sess, prog):
    h = sess.host
    if h["type"] != "pod" or not h["pod"].startswith("rabbitmq"):
        raise Fail(f"{prog}: (simulador) se ejecuta dentro del pod: kubectl --context gke-<env> -n data exec -it rabbitmq-0 -- {prog} ...", 127)
    return h["cluster"]


def _srv(sess, cluster):
    rq = sess.store.get("rabbitmq.server", "rabbitmq", "data", cluster)
    if not rq:
        raise Fail("Error: unable to perform an operation on node 'rabbit@rabbitmq-0'. Please see diagnostics information.")
    return rq


def _save(sess, cluster, rq):
    sess.store.put("rabbitmq.server", "rabbitmq", rq, "data", cluster)
    sess.touch(cluster)


def _vhost(rq, o):
    vh = o.get("p") or "/"
    if vh not in rq["vhosts"]:
        raise Fail(f"Error:\nVirtual host '{vh}' does not exist")
    return vh, rq["vhosts"][vh]


def _tsv(headers, rows, quiet=False):
    out = [] if quiet else ["Timeout: 60.0 seconds ...", "Listing ..."]
    out.append("\t".join(headers))
    out += ["\t".join(str(x) for x in r) for r in rows]
    return join(out)


@command("rabbitmqctl", help="Administración de RabbitMQ (dentro del pod)", usage="rabbitmqctl list_queues name messages consumers | status | list_users | add_user ...", area=A)
def rabbitmqctl(sess, args, stdin):
    cluster = _in_pod(sess, "rabbitmqctl")
    pos, o, _ = parse_flags(args, values={"p": ["-p", "--vhost"], "n": ["-n", "--node"], "formatter": ["--formatter"], "apply-to": ["--apply-to"],
                                          "priority": ["--priority"], "t": ["-t", "--timeout"]},
                            bools={"q": ["-q", "--quiet"], "s": ["-s", "--silent"], "no-table-headers": ["--no-table-headers"]}, cmd="rabbitmqctl")
    if not pos:
        return "Usage:\nrabbitmqctl [--node <node>] <command> [<command options>]\n\nCommands: status, cluster_status, list_queues, list_exchanges, list_bindings, list_consumers, list_connections, list_users, list_vhosts, list_permissions, list_policies, add_user, delete_user, change_password, set_user_tags, set_permissions, add_vhost, purge_queue, delete_queue, set_policy, clear_policy, await_startup"
    rq = _srv(sess, cluster)
    sub, a = pos[0], pos[1:]
    quiet = o["q"] or o["s"]
    if sub == "status":
        return join([f"Status of node {rq['node']} ...", "Runtime", "", f"OS PID: 312", "OS: Linux", f"Uptime (seconds): {random.randint(80000, 900000)}",
                     f"RabbitMQ version: {rq['version']}", f"Erlang configuration: Erlang/OTP {rq['erlang']}", "", "Alarms", "",
                     ("\n".join(rq["alarms"]) if rq["alarms"] else "(none)"), "", "Memory", "", f"Total memory used: {rq['mem_used_mb'] / 1024:.4f} gb",
                     f"Calculation strategy: rss", f"Memory high watermark setting: 0.4 of available memory, computed to: {rq['mem_limit_mb'] / 1024:.4f} gb", "",
                     "Free Disk Space", "", f"Low free disk space watermark: {rq['disk_limit_gb']} gb", f"Free disk space: {rq['disk_free_gb']} gb", "",
                     "Listeners", "", "Interface: [::], port: 5672, protocol: amqp", "Interface: [::], port: 15672, protocol: http, purpose: HTTP API",
                     "Interface: [::], port: 15692, protocol: http/prometheus"])
    if sub == "cluster_status":
        return join([f"Cluster status of node {rq['node']} ...", "Basics", "", "Cluster name: rabbit@rabbitmq", "", "Disk Nodes", "", rq["node"], "", "Running Nodes", "", rq["node"],
                     "", "Network Partitions", "", "(none)", "", "Alarms", "", "(none)" if not rq["alarms"] else "\n".join(rq["alarms"])])
    if sub == "await_startup":
        return ""
    if sub == "list_queues":
        vh, v = _vhost(rq, o)
        cols = a or ["name", "messages"]
        valid = {"name", "messages", "consumers", "messages_ready", "messages_unacknowledged", "durable", "type", "state", "memory", "policy"}
        bad = [c_ for c_ in cols if c_ not in valid]
        if bad:
            raise Fail(f"Error:\nInvalid info key {bad[0]}. Valid keys: {', '.join(sorted(valid))}")
        rows = []
        for name, q in v["queues"].items():
            d = {"name": name, "messages": q["messages"], "consumers": q["consumers"], "messages_ready": q["messages"] - q.get("unacked", 0),
                 "messages_unacknowledged": q.get("unacked", 0), "durable": str(q["durable"]).lower(), "type": q["type"], "state": "running",
                 "memory": 55000 + q["messages"] * 900, "policy": "dlx" if name.startswith("orders.") and name != "orders.dlq" else ""}
            rows.append([d[c_] for c_ in cols])
        return _tsv(cols, rows, quiet)
    if sub == "list_exchanges":
        vh, v = _vhost(rq, o)
        rows = [["", "direct"], ["amq.direct", "direct"], ["amq.fanout", "fanout"], ["amq.topic", "topic"]] + [[n, e["type"]] for n, e in v["exchanges"].items()]
        return _tsv(["name", "type"], rows, quiet)
    if sub == "list_bindings":
        vh, v = _vhost(rq, o)
        return _tsv(["source_name", "source_kind", "destination_name", "destination_kind", "routing_key", "arguments"],
                    [[b["source"], "exchange", b["destination"], "queue", b["routing_key"], "[]"] for b in v["bindings"]], quiet)
    if sub == "list_consumers":
        vh, v = _vhost(rq, o)
        rows = []
        for name, q in v["queues"].items():
            for i in range(q["consumers"]):
                rows.append([name, f"<rabbit@rabbitmq-0.{i}.{random.randint(100, 999)}.0>", f"amq.ctag-{random.randint(10 ** 5, 10 ** 6)}", "true", 10, "[]"])
        return _tsv(["queue_name", "channel_pid", "consumer_tag", "ack_required", "prefetch_count", "arguments"], rows, quiet)
    if sub == "list_connections":
        vh, v = _vhost(rq, o)
        rows = []
        for name, q in v["queues"].items():
            if q.get("consumer_app") and q["consumers"]:
                for i in range(q["consumers"] // 2):
                    rows.append([("orders-svc" if "orders" in q["consumer_app"] else "payments-svc"), f"10.52.{i + 1}.{30 + i}:{50000 + i}", "running", 2])
        return _tsv(["user", "peer_host", "state", "channels"], rows, quiet)
    if sub == "list_users":
        return _tsv(["user", "tags"], [[u, "[" + ", ".join(d["tags"]) + "]"] for u, d in rq["users"].items()], quiet)
    if sub == "list_vhosts":
        return _tsv(["name"], [[v] for v in rq["vhosts"]], quiet)
    if sub in ("list_permissions", "list_user_permissions"):
        if sub == "list_user_permissions":
            if not a:
                raise Fail("Error: missing username")
            return _tsv(["vhost", "configure", "write", "read"], [[vh, *p[a[0]]] for vh, perms in rq["permissions"].items() if a[0] in perms for p in [perms]], quiet)
        vh, _ = _vhost(rq, o)
        return _tsv(["user", "configure", "write", "read"], [[u, *p] for u, p in rq["permissions"].get(vh, {}).items()], quiet)
    if sub == "list_policies":
        return _tsv(["vhost", "name", "pattern", "apply-to", "definition", "priority"],
                    [[p["vhost"], p["name"], p["pattern"], p["apply-to"], json.dumps(p["definition"]), p["priority"]] for p in rq["policies"]], quiet)
    if sub == "add_user":
        if len(a) < 2:
            raise Fail("Error: (usage) add_user <username> <password>")
        if a[0] in rq["users"]:
            raise Fail(f"Error:\nuser_already_exists: {a[0]}")
        rq["users"][a[0]] = {"password": a[1], "tags": []}
        _save(sess, cluster, rq)
        return f'Adding user "{a[0]}" ...\nDone. Don\'t forget to grant the user permissions to some virtual hosts! See \'rabbitmqctl help set_permissions\' to learn more.'
    if sub == "delete_user":
        if not a or a[0] not in rq["users"]:
            raise Fail(f"Error:\nno_such_user: {a[0] if a else ''}")
        if a[0] in ("orders-svc", "payments-svc"):
            warn = f"\n(aviso: {a[0]} lo usan los microservicios: dejarán de conectar)"
        else:
            warn = ""
        del rq["users"][a[0]]
        for perms in rq["permissions"].values():
            perms.pop(a[0], None)
        _save(sess, cluster, rq)
        return f'Deleting user "{a[0]}" ...' + warn
    if sub == "change_password":
        if len(a) < 2 or a[0] not in rq["users"]:
            raise Fail(f"Error:\nno_such_user: {a[0] if a else ''}")
        rq["users"][a[0]]["password"] = a[1]
        _save(sess, cluster, rq)
        return f'Changing password for user "{a[0]}" ...'
    if sub == "authenticate_user":
        if len(a) < 2 or a[0] not in rq["users"] or rq["users"][a[0]]["password"] != a[1]:
            raise Fail(f"Error: failed to authenticate user \"{a[0] if a else ''}\"\nuser '{a[0] if a else ''}' - invalid credentials")
        return f'Authenticating user "{a[0]}" ...\nSuccess'
    if sub == "set_user_tags":
        if not a or a[0] not in rq["users"]:
            raise Fail(f"Error:\nno_such_user: {a[0] if a else ''}")
        rq["users"][a[0]]["tags"] = a[1:]
        _save(sess, cluster, rq)
        return f'Setting tags for user "{a[0]}" to [{", ".join(a[1:])}] ...'
    if sub == "set_permissions":
        vh, _ = _vhost(rq, o)
        if len(a) != 4:
            raise Fail("Error: (usage) set_permissions [-p <vhost>] <username> <conf> <write> <read>")
        if a[0] not in rq["users"]:
            raise Fail(f"Error:\nno_such_user: {a[0]}")
        rq["permissions"].setdefault(vh, {})[a[0]] = a[1:]
        _save(sess, cluster, rq)
        return f'Setting permissions for user "{a[0]}" in vhost "{vh}" ...'
    if sub == "add_vhost":
        if not a:
            raise Fail("Error: missing vhost name")
        rq["vhosts"].setdefault(a[0], {"queues": {}, "exchanges": {}, "bindings": []})
        _save(sess, cluster, rq)
        return f'Adding vhost "{a[0]}" ...'
    if sub in ("purge_queue", "delete_queue"):
        vh, v = _vhost(rq, o)
        if not a or a[0] not in v["queues"]:
            raise Fail(f"Error:\n{{:not_found, {{:resource, \"{vh}\", :queue, \"{a[0] if a else ''}\"}}}}")
        q = v["queues"][a[0]]
        n = q["messages"]
        if sess.interactive and n > 0 and a[0] != "orders.dlq":
            if sess.readline(f"⚠ La cola {a[0]} tiene {n} mensajes de negocio que se perderán. ¿Seguro? [y/N] ").strip().lower() != "y":
                raise Fail("(cancelado)")
        if sub == "purge_queue":
            q["messages"], q["unacked"] = 0, 0
            msg = f'Purging queue \'{a[0]}\' in vhost \'{vh}\' ...'
        else:
            del v["queues"][a[0]]
            v["bindings"] = [b for b in v["bindings"] if b["destination"] != a[0]]
            msg = f"Deleting queue '{a[0]}' on vhost '{vh}' ...\nQueue was successfully deleted with {n} ready messages"
        _save(sess, cluster, rq)
        sess.store.audit(cluster, "rabbitmq." + sub, a[0], f"{n} messages")
        return msg
    if sub == "set_policy":
        vh, _ = _vhost(rq, o)
        if len(a) < 3:
            raise Fail("Error: (usage) set_policy [-p <vhost>] [--priority <priority>] [--apply-to <apply-to>] <name> <pattern> <definition>")
        try:
            definition = json.loads(a[2])
        except ValueError:
            raise Fail(f"Error:\nCould not parse JSON document: {a[2]}")
        rq["policies"] = [p for p in rq["policies"] if not (p["name"] == a[0] and p["vhost"] == vh)]
        rq["policies"].append({"vhost": vh, "name": a[0], "pattern": a[1], "apply-to": o["apply-to"] or "all", "definition": definition, "priority": int(o["priority"] or 0)})
        _save(sess, cluster, rq)
        return f'Setting policy "{a[0]}" for pattern "{a[1]}" to "{a[2]}" with priority "{o["priority"] or 0}" for vhost "{vh}" ...'
    if sub == "clear_policy":
        vh, _ = _vhost(rq, o)
        before = len(rq["policies"])
        rq["policies"] = [p for p in rq["policies"] if not (p["name"] == (a[0] if a else "") and p["vhost"] == vh)]
        if len(rq["policies"]) == before:
            raise Fail(f"Error:\nParameter does not exist")
        _save(sess, cluster, rq)
        return f'Clearing policy "{a[0]}" on vhost "{vh}" ...'
    if sub in ("stop_app", "start_app", "reset", "stop", "shutdown"):
        raise Fail(f"(simulador) '{sub}' deshabilitado: tiraría el broker. Reinicia el pod con kubectl si realmente lo necesitas.")
    raise Fail(f"Error: Unknown command \"{sub}\"")


@command("rabbitmq-diagnostics", help="Diagnóstico de RabbitMQ (dentro del pod)", usage="rabbitmq-diagnostics ping|status|alarms|check_running|check_local_alarms|memory_breakdown|listeners", area=A)
def rabbitmq_diagnostics(sess, args, stdin):
    cluster = _in_pod(sess, "rabbitmq-diagnostics")
    pos = [a for a in args if not a.startswith("-")]
    rq = _srv(sess, cluster)
    sub = pos[0] if pos else ""
    if sub == "ping":
        return f"Will ping {rq['node']}. This only checks if the OS process is running and registered with epmd. Timeout: 60000 ms.\nPing succeeded"
    if sub == "status":
        return rabbitmqctl(sess, ["status"], stdin)
    if sub in ("check_running", "check_port_connectivity", "check_virtual_hosts"):
        return f"Checking if RabbitMQ is running on node {rq['node']} ...\nRabbitMQ on node {rq['node']} is fully booted and running"
    if sub in ("alarms", "check_alarms", "check_local_alarms"):
        if rq["alarms"]:
            raise Fail(f"Node {rq['node']} reported alarms:\n" + "\n".join(rq["alarms"]))
        return f"Asking node {rq['node']} to report any local resource alarms ...\nNode {rq['node']} reported no local alarms"
    if sub == "memory_breakdown":
        q = sum(x["messages"] for v in rq["vhosts"].values() for x in v["queues"].values())
        return join([f"Reporting memory breakdown on node {rq['node']}...", f"quorum_queue_procs: {0.02 + q / 50000:.4f} gb ({min(70, 5 + q // 300)}%)",
                     "binary: 0.0410 gb (13%)", "code: 0.0370 gb (12%)", "other_proc: 0.0280 gb (9%)", "connection_other: 0.0120 gb (4%)"])
    if sub == "listeners":
        return "Interface: [::], port: 25672, protocol: clustering\nInterface: [::], port: 5672, protocol: amqp\nInterface: [::], port: 15672, protocol: http\nInterface: [::], port: 15692, protocol: http/prometheus"
    if sub == "environment":
        return "[{rabbit,[{vm_memory_high_watermark,0.4},{disk_free_limit,50000000},{default_vhost,<<\"/\">>}]}]"
    if sub in ("check_if_node_is_quorum_critical", "check_if_node_is_mirror_sync_critical"):
        return "Checking if node is quorum critical ...\n(ok) no quorum queues would lose quorum"
    raise Fail(f"Error: Unknown command \"{sub}\". Ejemplos: ping, status, alarms, check_running, memory_breakdown, listeners")


@command("rabbitmq-plugins", help="Plugins de RabbitMQ (dentro del pod)", usage="rabbitmq-plugins list | enable NAME | disable NAME", area=A)
def rabbitmq_plugins(sess, args, stdin):
    cluster = _in_pod(sess, "rabbitmq-plugins")
    rq = _srv(sess, cluster)
    pos = [a for a in args if not a.startswith("-")]
    if not pos or pos[0] == "list":
        return join([" Configured: E = explicitly enabled; e = implicitly enabled", " | Status: * = running on " + rq["node"], " |/"] +
                    [f"[{'E*' if on else '  '}] {name:<35} {rq['version']}" for name, on in sorted(rq["plugins"].items())])
    if pos[0] in ("enable", "disable"):
        if len(pos) < 2:
            raise Fail(f"Error: (usage) rabbitmq-plugins {pos[0]} <plugin>")
        for name in pos[1:]:
            if name not in rq["plugins"]:
                raise Fail(f"Error:\n{{:plugins_not_found, [:{name}]}}")
            if name == "rabbitmq_management" and pos[0] == "disable":
                warn = "\n(aviso: sin management no funcionarán rabbitmqadmin ni el dashboard)"
            rq["plugins"][name] = pos[0] == "enable"
        _save(sess, cluster, rq)
        return f"{'Enabling' if pos[0] == 'enable' else 'Disabling'} plugins on node {rq['node']}:\n" + "\n".join(pos[1:]) + "\nThe following plugins have been configured.\nApplying plugin configuration to " + rq["node"] + "...\nStarted 1 plugins."
    raise Fail(f"Error: Unknown command \"{pos[0]}\"")


@command("rabbitmq-queues", help="Operaciones sobre colas quorum (dentro del pod)", usage="rabbitmq-queues quorum_status NAME | check_if_node_is_quorum_critical", area=A)
def rabbitmq_queues(sess, args, stdin):
    cluster = _in_pod(sess, "rabbitmq-queues")
    rq = _srv(sess, cluster)
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        raise Fail("Usage: rabbitmq-queues <command>  (quorum_status, check_if_node_is_quorum_critical, rebalance)")
    if pos[0] == "quorum_status":
        q = rq["vhosts"]["/"]["queues"].get(pos[1] if len(pos) > 1 else "")
        if not q or q["type"] != "quorum":
            raise Fail("Error:\n{:error, :quorum_queue_not_supported}")
        return _tsv(["Node Name", "Raft State", "Membership", "Last Log Index", "Commit Index"], [[rq["node"], "leader", "voter", 81234, 81234]])
    if pos[0] == "check_if_node_is_quorum_critical":
        return rabbitmq_diagnostics(sess, ["check_if_node_is_quorum_critical"], stdin)
    if pos[0] == "rebalance":
        return "Re-balancing leaders of quorum queues...\n(ok)"
    raise Fail(f"Error: Unknown command \"{pos[0]}\"")


@command("rabbitmqadmin", help="Cliente de la HTTP API de RabbitMQ", usage="rabbitmqadmin -H 127.0.0.1 -P 15672 -u admin -p PASS list queues | get queue=Q count=5 | purge queue name=Q", area=A)
def rabbitmqadmin(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"H": ["-H", "--host"], "P": ["-P", "--port"], "u": ["-u", "--username"], "p": ["-p", "--password"], "V": ["-V", "--vhost"],
                                          "f": ["-f", "--format"]}, cmd="rabbitmqadmin")
    port = int(o["P"] or 15672)
    cluster, via = locate(sess, o["H"], port, "rabbitmq", f"*** Could not connect: [Errno 111] Connection refused ({o['H'] or 'localhost'}:{port})")
    rq = _srv(sess, cluster)
    if not rq["plugins"].get("rabbitmq_management"):
        raise Fail("*** Could not connect: [Errno 111] Connection refused (plugin rabbitmq_management deshabilitado)")
    user, pw = o["u"] or "guest", o["p"] or "guest"
    if user not in rq["users"] or rq["users"][user]["password"] != pw:
        raise Fail("*** Access refused: /api/whoami" + (f"\n(pista: estás conectado al RabbitMQ de {cluster} vía port-forward; cada clúster tiene su propio secret)" if via != "local" and sess.host["type"] == "workstation" else ""))
    if not pos:
        raise Fail("Usage: rabbitmqadmin [options] subcommand\n  list queues|exchanges|users|connections|bindings, show overview, get queue=Q count=N, publish routing_key=K payload=P, purge queue name=Q, declare queue name=Q durable=true, declare exchange name=X type=topic, declare binding source=X destination=Q routing_key=K")
    kv = dict(p.split("=", 1) for p in pos[1:] if "=" in p)
    vh = o["V"] or "/"
    v = rq["vhosts"].get(vh)
    is_admin = "administrator" in rq["users"][user]["tags"]
    if pos[0] == "list":
        what = pos[1] if len(pos) > 1 else ""
        if what == "queues":
            rows = [[vh, n, q["messages"], q["consumers"]] for n, q in v["queues"].items()]
            return table(["vhost", "name", "messages", "consumers"], rows) if o["f"] != "tsv" else join("\t".join(map(str, r)) for r in rows)
        if what == "exchanges":
            return table(["vhost", "name", "type"], [[vh, n, e["type"]] for n, e in v["exchanges"].items()])
        if what == "bindings":
            return table(["source", "destination", "routing_key"], [[b["source"], b["destination"], b["routing_key"]] for b in v["bindings"]])
        if what == "users":
            if not is_admin:
                raise Fail("*** Access refused: /api/users")
            return table(["name", "tags"], [[u, ",".join(d["tags"])] for u, d in rq["users"].items()])
        if what == "connections":
            rows = [[("orders-svc" if "orders" in q["consumer_app"] else "payments-svc"), f"10.52.{i + 1}.{30 + i}:{50000 + i}", "running"]
                    for q in v["queues"].values() if q.get("consumer_app") for i in range(q["consumers"] // 2)]
            return table(["user", "peer_host", "state"], rows)
        raise Fail(f"*** Unknown object type: {what}")
    if pos[0] == "show" and len(pos) > 1 and pos[1] == "overview":
        tot = sum(q["messages"] for q in v["queues"].values())
        return table(["rabbitmq_version", "cluster_name", "queue_totals.messages", "object_totals.queues"], [[rq["version"], "rabbit@rabbitmq", tot, len(v["queues"])]])
    if pos[0] == "get":
        q = v["queues"].get(kv.get("queue", ""))
        if not q:
            raise Fail(f"*** Not found: /api/queues/%2F/{kv.get('queue', '')}/get")
        n = min(int(kv.get("count", 1)), q["messages"])
        rows = [["order.created" if "orders" in kv["queue"] else "payment.requested", "orders" if "orders" in kv["queue"] else "payments", q["messages"] - i - 1,
                 json.dumps({"orderId": 4000 + i, "total": round(random.uniform(10, 200), 2)}) if kv["queue"] != "orders.dlq" else
                 json.dumps({"orderId": 3900 + i, "error": "payment provider timeout", "x-death-count": 3})] for i in range(n)]
        if kv.get("ackmode", "ack_requeue_true").startswith("ack_requeue_false"):
            q["messages"] -= n
            _save(sess, cluster, rq)
        return table(["routing_key", "exchange", "message_count", "payload"], rows) if rows else "No items"
    if pos[0] == "purge" and len(pos) > 1 and pos[1] == "queue":
        q = v["queues"].get(kv.get("name", ""))
        if not q:
            raise Fail(f"*** Not found: /api/queues/%2F/{kv.get('name', '')}/contents")
        q["messages"] = 0
        _save(sess, cluster, rq)
        return "queue purged"
    if pos[0] == "publish":
        ex, rk = kv.get("exchange", ""), kv.get("routing_key", "")
        dest = [b["destination"] for b in v["bindings"] if b["source"] == ex and b["routing_key"] == rk] if ex else ([rk] if rk in v["queues"] else [])
        for d in dest:
            v["queues"][d]["messages"] += 1
        _save(sess, cluster, rq)
        return "Message published" if dest else "Message published but NOT routed"
    if pos[0] == "declare" and len(pos) > 1 and pos[1] == "queue":
        name = kv.get("name")
        if not name:
            raise Fail("*** Mandatory argument 'name' missing")
        if user not in rq["permissions"].get(vh, {}):
            raise Fail("*** Access refused")
        v["queues"].setdefault(name, {"messages": 0, "consumers": 0, "durable": kv.get("durable", "true") == "true", "type": kv.get("queue_type", "classic"), "unacked": 0})
        _save(sess, cluster, rq)
        return "queue declared"
    if pos[0] == "declare" and len(pos) > 1 and pos[1] in ("exchange", "binding"):
        if user not in rq["permissions"].get(vh, {}):
            raise Fail("*** Access refused")
        if pos[1] == "exchange":
            name, typ = kv.get("name"), kv.get("type")
            if not name or not typ:
                raise Fail("*** Mandatory arguments 'name' and 'type' missing (type=direct|topic|fanout|headers)")
            if typ not in ("direct", "topic", "fanout", "headers"):
                raise Fail(f"*** invalid exchange type '{typ}'")
            v["exchanges"].setdefault(name, {"type": typ, "durable": kv.get("durable", "true") == "true"})
            _save(sess, cluster, rq)
            return "exchange declared"
        src, dst = kv.get("source"), kv.get("destination")
        if not src or not dst:
            raise Fail("*** Mandatory arguments 'source' and 'destination' missing")
        if src not in v["exchanges"]:
            raise Fail(f"*** Not found: /api/exchanges/{vh.replace('/', '%2F')}/{src}")
        if dst not in v["queues"]:
            raise Fail(f"*** Not found: /api/queues/{vh.replace('/', '%2F')}/{dst}")
        b = {"source": src, "destination": dst, "routing_key": kv.get("routing_key", "")}
        if b not in v["bindings"]:
            v["bindings"].append(b)
        _save(sess, cluster, rq)
        return "binding declared"
    if pos[0] == "delete" and len(pos) > 1 and pos[1] == "queue":
        if kv.get("name") not in v["queues"]:
            raise Fail("*** Not found")
        del v["queues"][kv["name"]]
        _save(sess, cluster, rq)
        return "queue deleted"
    raise Fail(f"*** Unknown subcommand: {' '.join(pos[:2])}")
