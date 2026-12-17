"""Administración avanzada Linux: laboratorio de servidores RHEL / Oracle Linux / SLES / Debian.

Desde tu estación: `lab list` y `ssh root@rhel9-app01` (necesitas clave: ssh-keygen). Cada servidor tiene su
/etc/os-release, kernel, paquetes, repos, servicios, SELinux/AppArmor, NetworkManager, sysctl, tuned, chrony,
auditd, rsyslog/logrotate y un modelo de almacenamiento (discos, LVM, sistemas de ficheros, multipath, iSCSI;
ver rhel_storage.py). Todo se persiste por host en sess.state["rhel"][host_key] y en el VFS del host.

Escenarios sembrados (para practicar):
  - rhel9-app01: '/' al 91 % (ampliar con lvextend -r); httpd escucha en 8081 y SELinux lo bloquea
    (semanage port / restorecon / setsebool); /srv/web con contexto var_t.
  - rhel8-db01: sistema SIN registrar (subscription-manager), multipath con un camino caído, LUN iSCSI pendiente
    de login (10.20.1.50), módulo postgresql:13 habilitado.
  - ol8-ora01: chronyd parado (deriva de reloj), /u02 al 85 %, kernel UEK.
  - sles15-sap01: zypper/SUSEConnect, AppArmor, disco sdc libre.
  - deb12-web01: apt, /var/www al 91 %.
"""
import posixpath
import random
import re

from . import COMMANDS, command
from . import system as _sys
from ..util import Fail, Result, parse_flags, table, now, sha
from .linux import join

A_ADV = "Linux avanzado (RHEL/SUSE)"
A_PERF = "Procesos y recursos"
A_SEC = "Seguridad Linux (SELinux/auditoría/AD)"
A_WIN = "Windows / PowerShell"


def soft_command(*names, **kw):
    """Como @command pero sin pisar nombres ya registrados por otros módulos."""
    free = [n for n in names if n not in COMMANDS]
    return command(*free, **kw) if free else (lambda fn: fn)


# ====================================================================== sistemas operativos y laboratorio
OS = {
    "ubuntu": {"family": "debian", "id": "ubuntu", "name": "Ubuntu", "version": "22.04.4 LTS (Jammy Jellyfish)", "version_id": "22.04",
               "pretty": "Ubuntu 22.04.4 LTS", "kernel": None, "id_like": "debian", "mac": "apparmor"},
    "rhel9": {"family": "rhel", "id": "rhel", "name": "Red Hat Enterprise Linux", "version": "9.4 (Plow)", "version_id": "9.4",
              "pretty": "Red Hat Enterprise Linux 9.4 (Plow)", "kernel": "5.14.0-427.13.1.el9_4.x86_64", "id_like": "fedora",
              "mac": "selinux", "major": 9, "release_file": ("/etc/redhat-release", "Red Hat Enterprise Linux release 9.4 (Plow)"),
              "cpe": "cpe:/o:redhat:enterprise_linux:9::baseos", "dist": "el9"},
    "rhel8": {"family": "rhel", "id": "rhel", "name": "Red Hat Enterprise Linux", "version": "8.10 (Ootpa)", "version_id": "8.10",
              "pretty": "Red Hat Enterprise Linux 8.10 (Ootpa)", "kernel": "4.18.0-553.5.1.el8_10.x86_64", "id_like": "fedora",
              "mac": "selinux", "major": 8, "release_file": ("/etc/redhat-release", "Red Hat Enterprise Linux release 8.10 (Ootpa)"),
              "cpe": "cpe:/o:redhat:enterprise_linux:8::baseos", "dist": "el8"},
    "ol8": {"family": "rhel", "id": "ol", "name": "Oracle Linux Server", "version": "8.9", "version_id": "8.9",
            "pretty": "Oracle Linux Server 8.9", "kernel": "5.15.0-200.131.27.el8uek.x86_64", "id_like": "fedora", "mac": "selinux",
            "major": 8, "release_file": ("/etc/oracle-release", "Oracle Linux Server release 8.9"), "cpe": "cpe:/o:oracle:linux:8:9:server",
            "dist": "el8", "oracle": True},
    "sles15": {"family": "suse", "id": "sles", "name": "SLES", "version": "15-SP5", "version_id": "15.5",
               "pretty": "SUSE Linux Enterprise Server 15 SP5", "kernel": "5.14.21-150500.55.39-default", "id_like": "suse",
               "mac": "apparmor", "cpe": "cpe:/o:suse:sles:15:sp5"},
    "deb12": {"family": "debian", "id": "debian", "name": "Debian GNU/Linux", "version": "12 (bookworm)", "version_id": "12",
              "pretty": "Debian GNU/Linux 12 (bookworm)", "kernel": "6.1.0-21-amd64", "id_like": "", "mac": "apparmor",
              "release_file": ("/etc/debian_version", "12.5")},
}

LAB = {
    "rhel9-app01": {"ip": "10.20.0.11", "os": "rhel9", "role": "Servidor de aplicaciones (httpd + JBoss EAP)",
                    "focus": "LVM (/ al 91%), SELinux (httpd:8081), tuned, sysctl, nmcli (bond/VLAN)"},
    "rhel8-db01": {"ip": "10.20.0.12", "os": "rhel8", "role": "PostgreSQL sobre SAN (multipath FC + iSCSI)",
                   "focus": "subscription-manager, dnf module, multipath, iscsiadm, LVM sobre mpath"},
    "ol8-ora01": {"ip": "10.20.0.13", "os": "ol8", "role": "Oracle Database 19c (UEK)",
                  "focus": "chrony, /u02 al 85%, limits/sysctl de Oracle, numastat, sosreport"},
    "sles15-sap01": {"ip": "10.20.0.14", "os": "sles15", "role": "SAP / SUSE Linux Enterprise",
                     "focus": "zypper, SUSEConnect, supportconfig, LVM en disco libre"},
    "deb12-web01": {"ip": "10.20.0.15", "os": "deb12", "role": "Frontal web nginx (Debian)",
                    "focus": "apt, /var/www al 91%, logrotate, AppArmor"},
}
WIN = {
    "win2022-app01": {"ip": "10.20.0.21", "role": "Windows Server 2022 (IIS + SQL Server)"},
    "win2022-dc01": {"ip": "10.20.0.22", "role": "Controlador de dominio AD (corp.example.com)"},
}
DOMAIN = "corp.example.com"
AD_ADMIN_PASS = "Adm1n-Lab!"
LDAP_BIND = ("CN=svc_ldap,OU=Service Accounts,DC=corp,DC=example,DC=com", "svc_ldap@corp.example.com", "LdapR3ad!")


def lab_lookup(target):
    t = target.lower()
    for n, h in LAB.items():
        if t in (n, h["ip"], f"{n}.lab.local", f"{n}.{DOMAIN}"):
            return n
    return None


def os_of(sess):
    h = sess.host
    if h["type"] == "server":
        return OS[LAB[h["name"]]["os"]]
    return OS["ubuntu"]


def family(sess):
    return os_of(sess)["family"]


def hostname(sess):
    return _sys._hostname(sess)


def not_found(sess, cmd, hint=""):
    o = os_of(sess)
    raise Fail(f"bash: {cmd}: command not found" + (f"\n(simulador: este host es {o['pretty']}{'; ' + hint if hint else ''}; "
                                                    f"ver 'lab list')" if True else ""), 127)


def need_family(sess, cmd, fams, hint=""):
    if family(sess) not in fams:
        not_found(sess, cmd, hint)


def need_root(sess, msg):
    _sys.need_root(sess, msg)


def no_pod(sess, cmd):
    if sess.host["type"] == "pod":
        raise Fail(f"{cmd}: (simulador) no disponible dentro de un contenedor", 1)


# ====================================================================== estado por host
def hs(sess):
    """Estado del host actual (se crea y siembra perezosamente)."""
    root = sess.state.setdefault("rhel", {})
    key = sess.host_key()
    st = root.get(key)
    if st is None:
        st = root[key] = _default_state(sess)
        if sess.host["type"] == "server":
            _seed_server_files(sess, st)
    return st


def _uuid(seed):
    h = sha(seed, 32)
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def _default_state(sess):
    h = sess.host
    name = h.get("name") if h["type"] == "server" else h["type"]
    o = os_of(sess)
    st = {"name": name, "sysctl": {}, "ulimit": {}, "kernel_pending": None, "audit_rules": [], "audit_events": [],
          "tuned": "virtual-guest" if o["family"] == "rhel" else None, "crypto": "DEFAULT", "fips": False,
          "selinux": None, "realm": None, "krb": None, "history": [], "modules": {}, "boot_log": []}
    from . import rhel_storage
    st["sto"] = rhel_storage.default_storage(name)
    if o["family"] == "rhel":
        st["selinux"] = {"mode": "enforcing", "ports": {}, "fcontext": [], "labels": {}, "booleans": {}}
        st["sub"] = {"registered": name != "rhel8-db01", "org": "lab-org-7319", "sca": True} if not o.get("oracle") else None
        st["repos"] = _default_repos(o, st)
        st["modules"] = {"postgresql": "13", "nodejs": None, "php": None, "nginx": None, "container-tools": None,
                         "ruby": None, "redis": None, "mariadb": None} if o["major"] == 8 else \
            {"postgresql": None, "nodejs": None, "php": None, "nginx": None, "redis": None, "mariadb": None, "ruby": None}
        st["history"] = [
            {"id": 1, "cmd": "install -y @core", "date": "2026-06-02 09:14", "action": "Install", "altered": 412, "pkgs": []},
            {"id": 2, "cmd": "update -y", "date": "2026-09-15 22:03", "action": "Upgrade", "altered": 87, "pkgs": []},
        ]
        if name == "rhel9-app01":
            st["history"].append({"id": 3, "cmd": "install -y httpd mod_ssl", "date": "2026-10-01 10:22", "action": "Install",
                                  "altered": 9, "pkgs": ["httpd", "mod_ssl"]})
    elif o["family"] == "suse":
        st["suse"] = {"registered": True, "modules": ["sle-module-basesystem", "sle-module-server-applications", "sle-module-sap-applications"]}
        st["repos"] = {r: True for r in ("SLE-Module-Basesystem15-SP5-Pool", "SLE-Module-Basesystem15-SP5-Updates",
                                          "SLE-Module-Server-Applications15-SP5-Pool", "SLE-Module-Server-Applications15-SP5-Updates",
                                          "SLE-Product-SLES_SAP15-SP5-Pool", "SLE-Product-SLES_SAP15-SP5-Updates")}
    st["net"] = _default_net(name, o)
    st["chrony"] = {"synced": name != "ol8-ora01", "offset": 0.000021 if name != "ol8-ora01" else 37.412}
    return st


def _default_repos(o, st):
    if o.get("oracle"):
        return {"ol8_baseos_latest": True, "ol8_appstream": True, "ol8_UEKR7": True, "ol8_codeready_builder": False,
                "ol8_developer_EPEL": False}
    m = o["major"]
    base = {f"rhel-{m}-for-x86_64-baseos-rpms": True, f"rhel-{m}-for-x86_64-appstream-rpms": True,
            f"codeready-builder-for-rhel-{m}-x86_64-rpms": False, f"rhel-{m}-for-x86_64-supplementary-rpms": False,
            f"ansible-automation-platform-2.4-for-rhel-{m}-x86_64-rpms": False}
    return base


def _default_net(name, o):
    ip = LAB.get(name, {}).get("ip", "10.10.0.20")
    devs = {"ens192": {"type": "ethernet", "mac": "00:50:56:a1:" + sha(name, 4)[:2] + ":11"},
            "ens224": {"type": "ethernet", "mac": "00:50:56:a1:" + sha(name, 4)[:2] + ":12"},
            "ens256": {"type": "ethernet", "mac": "00:50:56:a1:" + sha(name, 4)[:2] + ":13"},
            "lo": {"type": "loopback", "mac": "00:00:00:00:00:00"}}
    cons = {"ens192": {"type": "802-3-ethernet", "ifname": "ens192", "uuid": _uuid(name + "ens192"), "autoconnect": "yes",
                       "ipv4.method": "manual", "ipv4.addresses": f"{ip}/24", "ipv4.gateway": "10.20.0.1",
                       "ipv4.dns": "10.20.0.22", "ipv6.method": "disabled", "active": True},
            "lo": {"type": "loopback", "ifname": "lo", "uuid": _uuid(name + "lo"), "autoconnect": "yes", "ipv4.method": "manual",
                   "ipv4.addresses": "127.0.0.1/8", "ipv4.gateway": "", "ipv4.dns": "", "ipv6.method": "ignore", "active": True}}
    return {"devs": devs, "cons": cons, "nm": o["family"] == "rhel"}


# ----------------------------------------------------------------------- semilla de ficheros
def _w(vfs, path, content, mode="644"):
    vfs.write(path, content, make_parents=True, mode=mode)


def _seed_server_files(sess, st):
    vfs = sess.vfs
    name = st["name"]
    lab = LAB[name]
    o = OS[lab["os"]]
    for d in ["/root", "/etc", "/tmp", "/var/tmp", "/var/log", "/home", "/srv", "/opt", "/etc/sysctl.d", "/etc/security/limits.d",
              "/etc/logrotate.d", "/usr/sap", "/var/lib"]:
        vfs.mkdir(d, parents=True)
    rel = [f'NAME="{o["name"]}"', f'VERSION="{o["version"]}"', f'ID="{o["id"]}"']
    if o["id_like"]:
        rel.append(f'ID_LIKE="{o["id_like"]}"')
    rel += [f'VERSION_ID="{o["version_id"]}"', f'PRETTY_NAME="{o["pretty"]}"', 'ANSI_COLOR="0;31"']
    if o.get("cpe"):
        rel.append(f'CPE_NAME="{o["cpe"]}"')
    rel.append('HOME_URL="' + {"rhel": "https://www.redhat.com/", "ol": "https://linux.oracle.com/", "sles": "https://www.suse.com/",
                               "debian": "https://www.debian.org/"}[o["id"]] + '"')
    _w(vfs, "/etc/os-release", join(rel))
    if o.get("release_file"):
        _w(vfs, o["release_file"][0], o["release_file"][1] + "\n")
        if o.get("oracle"):
            _w(vfs, "/etc/redhat-release", "Red Hat Enterprise Linux release 8.9 (Ootpa)\n")
    if o["family"] == "suse":
        _w(vfs, "/etc/SUSE-brand", "SLE\nVERSION = 15\n")
    _w(vfs, "/etc/hostname", name + "\n")
    _w(vfs, "/etc/hosts", "127.0.0.1   localhost localhost.localdomain\n::1         localhost localhost.localdomain\n" +
       "".join(f"{h['ip']}  {n}.lab.local {n}\n" for n, h in LAB.items()) +
       "".join(f"{h['ip']}  {n}.{DOMAIN} {n}\n" for n, h in WIN.items()) + "10.20.1.50  netapp-svm01-iscsi-a\n10.20.1.51  netapp-svm01-iscsi-b\n")
    from . import rhel_storage
    _w(vfs, "/etc/fstab", rhel_storage.render_fstab(st))
    for mp in st["sto"]["mounts"]:
        if mp != "/":
            vfs.mkdir(mp, parents=True)
    _w(vfs, "/etc/sysctl.conf", "# sysctl settings are defined through files in\n# /usr/lib/sysctl.d/, /run/sysctl.d/, and /etc/sysctl.d/.\n")
    _w(vfs, "/etc/security/limits.conf", "# /etc/security/limits.conf\n#<domain>      <type>  <item>         <value>\n*               soft    core            0\n")
    msgs = [f"{now().strftime('%b %d %H:%M:%S')} {name} systemd[1]: Started Session 12 of User root.",
            f"{now().strftime('%b %d %H:%M:%S')} {name} sshd[2211]: Accepted publickey for root from 10.10.0.20 port 51022 ssh2"]
    if o["family"] == "rhel":
        _w(vfs, "/etc/selinux/config", "# This file controls the state of SELinux on the system.\n# SELINUX= can take one of these three values:\n"
           "#     enforcing - SELinux security policy is enforced.\n#     permissive - SELinux prints warnings instead of enforcing.\n"
           "#     disabled - No SELinux policy is loaded.\nSELINUX=enforcing\n# SELINUXTYPE= can take one of these three values:\n"
           "#     targeted - Targeted processes are protected,\n#     mls - Multi Level Security protection.\nSELINUXTYPE=targeted\n")
        _w(vfs, "/etc/chrony.conf", "# Use public servers from the pool.ntp.org project.\nserver ntp1.lab.local iburst\nserver ntp2.lab.local iburst\n"
           "driftfile /var/lib/chrony/drift\nmakestep 1.0 3\nrtcsync\nkeyfile /etc/chrony.keys\nleapsectz right/UTC\nlogdir /var/log/chrony\n")
        _w(vfs, "/etc/rsyslog.conf", "#### MODULES ####\nmodule(load=\"imuxsock\" SysSock.Use=\"off\")\nmodule(load=\"imjournal\" StateFile=\"imjournal.state\")\n"
           "#### GLOBAL DIRECTIVES ####\nglobal(workDirectory=\"/var/lib/rsyslog\")\n#### RULES ####\n*.info;mail.none;authpriv.none;cron.none                /var/log/messages\n"
           "authpriv.*                                              /var/log/secure\ncron.*                                                  /var/log/cron\n"
           "# Reenvío centralizado (descomenta para enviar a la plataforma de logs):\n#*.* @@logs.lab.local:514\n")
        _w(vfs, "/etc/logrotate.conf", "# see \"man logrotate\" for details\nweekly\nrotate 4\ncreate\ndateext\n#compress\ninclude /etc/logrotate.d\n")
        _w(vfs, "/etc/logrotate.d/rsyslog", "/var/log/cron\n/var/log/maillog\n/var/log/messages\n/var/log/secure\n/var/log/spooler\n{\n    missingok\n    sharedscripts\n"
           "    postrotate\n        /usr/bin/systemctl -s HUP kill rsyslog.service >/dev/null 2>&1 || true\n    endscript\n}\n")
        _w(vfs, "/var/log/messages", join(msgs * 40))
        _w(vfs, "/var/log/secure", join([msgs[1]] * 25))
        _w(vfs, "/var/log/cron", f"{now().strftime('%b %d %H:%M:%S')} {name} CROND[3011]: (root) CMD (run-parts /etc/cron.hourly)\n")
        _w(vfs, "/etc/audit/rules.d/audit.rules", "## First rule - delete all\n-D\n## Increase the buffers to survive stress events.\n-b 8192\n"
           "## Set failure mode to syslog\n-f 1\n-w /etc/passwd -p wa -k identity\n-w /etc/sudoers -p wa -k actions\n")
        st["audit_rules"] = ["-w /etc/passwd -p wa -k identity", "-w /etc/sudoers -p wa -k actions"]
        _w(vfs, "/var/log/audit/audit.log", "type=DAEMON_START msg=audit(1765900000.123:9001): op=start ver=3.1.2 format=enriched kernel=" + o["kernel"] + " auid=4294967295 pid=812 uid=0 res=success\n")
        _w(vfs, "/etc/iscsi/initiatorname.iscsi", f"InitiatorName=iqn.1994-05.com.redhat:{sha(name, 12)}\n")
        _w(vfs, "/etc/crypto-policies/config", "DEFAULT\n")
        _w(vfs, "/etc/tuned/active_profile", "virtual-guest\n")
        if not o.get("oracle"):
            _w(vfs, "/etc/yum.repos.d/redhat.repo", "#\n# Certificate-Based Repositories\n# Managed by (rhsm) subscription-manager\n#\n")
        else:
            _w(vfs, "/etc/yum.repos.d/oracle-linux-ol8.repo", "[ol8_baseos_latest]\nname=Oracle Linux 8 BaseOS Latest ($basearch)\n"
               "baseurl=https://yum$ociregion.$ocidomain/repo/OracleLinux/OL8/baseos/latest/$basearch/\ngpgkey=file:///etc/pki/rpm-gpg/RPM-GPG-KEY-oracle\ngpgcheck=1\nenabled=1\n")
        _w(vfs, "/etc/sssd/sssd.conf", f"[sssd]\ndomains = {DOMAIN}\nconfig_file_version = 2\nservices = nss, pam\n\n"
           f"[domain/{DOMAIN}]\n# Cuenta de servicio para búsquedas LDAP (ldapsearch -D ... -w ...)\nldap_default_bind_dn = {LDAP_BIND[0]}\n"
           f"ldap_default_authtok = {LDAP_BIND[2]}\nid_provider = ad\naccess_provider = ad\n", mode="600")
    elif o["family"] == "suse":
        _w(vfs, "/etc/chrony.conf", "pool ntp1.lab.local iburst\ndriftfile /var/lib/chrony/drift\nmakestep 1.0 3\n")
        _w(vfs, "/etc/logrotate.conf", "weekly\nrotate 4\ncreate\ndateext\ncompress\ninclude /etc/logrotate.d\n")
        _w(vfs, "/var/log/messages", join(msgs * 30))
        _w(vfs, "/etc/zypp/zypp.conf", "[main]\n## solver.onlyRequires = false\n")
    else:
        _w(vfs, "/etc/chrony/chrony.conf", "pool 2.debian.pool.ntp.org iburst\nmakestep 1 3\n")
        _w(vfs, "/etc/logrotate.conf", "weekly\nrotate 4\ncreate\n#dateext\n#compress\ninclude /etc/logrotate.d\n")
        _w(vfs, "/etc/logrotate.d/nginx", "/var/log/nginx/*.log {\n\tdaily\n\tmissingok\n\trotate 14\n\tcompress\n\tdelaycompress\n\tnotifempty\n"
           "\tcreate 0640 www-data adm\n\tsharedscripts\n\tpostrotate\n\t\tinvoke-rc.d nginx rotate >/dev/null 2>&1\n\tendscript\n}\n")
        _w(vfs, "/var/log/nginx/access.log", join([f'10.20.0.{random.randint(2, 250)} - - [{now().strftime("%d/%b/%Y:%H:%M:%S")} +0000] "GET / HTTP/1.1" 200 612' for _ in range(60)]))
        _w(vfs, "/var/log/nginx/error.log", "")
        _w(vfs, "/var/log/syslog", join(msgs * 30))
        _w(vfs, "/var/www/html/index.nginx-debian.html", "<h1>Welcome to nginx!</h1>\n")
    if name == "rhel9-app01":
        _w(vfs, "/etc/httpd/conf/httpd.conf", "ServerRoot \"/etc/httpd\"\n# Puerto no estándar: SELinux sólo permite http_port_t (80,443,488,8008,8009,8443,9000)\n"
           "Listen 8081\nUser apache\nGroup apache\nServerAdmin root@localhost\nDocumentRoot \"/srv/web\"\n<Directory \"/srv/web\">\n    Require all granted\n</Directory>\n"
           "ErrorLog \"logs/error_log\"\nIncludeOptional conf.d/*.conf\n")
        _w(vfs, "/srv/web/index.html", "<h1>tienda - app01</h1>\n")
        _w(vfs, "/var/log/httpd/error_log", "[core:notice] [pid 2401] SELinux policy enabled; httpd running as context system_u:system_r:httpd_t:s0\n"
           "(13)Permission denied: AH00072: make_sock: could not bind to address [::]:8081\n(13)Permission denied: AH00072: make_sock: could not bind to address 0.0.0.0:8081\n"
           "no listening sockets available, shutting down\nAH00015: Unable to open logs\n")
        _w(vfs, "/etc/logrotate.d/httpd", "/var/log/httpd/*log {\n    missingok\n    notifempty\n    sharedscripts\n    delaycompress\n    postrotate\n"
           "        /bin/systemctl reload httpd.service > /dev/null 2>/dev/null || true\n    endscript\n}\n")
        st["selinux"]["labels"]["/srv/web"] = "var_t"
        st["selinux"]["labels"]["/srv/web/index.html"] = "var_t"
        st["audit_events"].append({"type": "AVC", "comm": "httpd", "perm": "name_bind", "src": "8081", "tcontext": "unreserved_port_t", "tclass": "tcp_socket"})
    if name == "rhel8-db01":
        _w(vfs, "/etc/multipath.conf", "defaults {\n    user_friendly_names yes\n    find_multipaths yes\n}\n\nblacklist {\n}\n\ndevices {\n"
           "    device {\n        vendor \"NETAPP\"\n        product \"LUN.*\"\n        path_grouping_policy group_by_prio\n        prio \"alua\"\n"
           "        failback immediate\n        no_path_retry queue\n    }\n}\n")
        _w(vfs, "/var/lib/pgsql/13/data/postgresql.conf", "listen_addresses = '*'\nmax_connections = 300\nshared_buffers = 8GB\n")
        for hba in ("host1", "host2"):
            vfs.mkdir(f"/sys/class/fc_host/{hba}", parents=True)
            _w(vfs, f"/sys/class/fc_host/{hba}/port_state", "Online\n" if hba == "host1" else "Linkdown\n")
            _w(vfs, f"/sys/class/fc_host/{hba}/port_name", f"0x10000090fa{sha(hba, 6)}\n")
    if name == "ol8-ora01":
        _w(vfs, "/etc/security/limits.d/oracle-database-preinstall-19c.conf",
           "oracle   soft   nofile    1024\noracle   hard   nofile    65536\noracle   soft   nproc    16384\noracle   hard   nproc    16384\n"
           "oracle   soft   stack    10240\noracle   hard   stack    32768\noracle   hard   memlock    134217728\noracle   soft   memlock    134217728\n")
        _w(vfs, "/etc/sysctl.d/99-oracle-database-preinstall-19c-sysctl.conf",
           "fs.file-max = 6815744\nkernel.sem = 250 32000 100 128\nkernel.shmmni = 4096\nkernel.shmall = 1073741824\nkernel.shmmax = 4398046511104\n"
           "kernel.panic_on_oops = 1\nnet.core.rmem_default = 262144\nnet.core.rmem_max = 4194304\nnet.core.wmem_default = 262144\n"
           "net.core.wmem_max = 1048576\nnet.ipv4.conf.all.rp_filter = 2\nfs.aio-max-nr = 1048576\nnet.ipv4.ip_local_port_range = 9000 65500\n")
        _w(vfs, "/u01/app/oracle/product/19.0.0/dbhome_1/network/admin/tnsnames.ora",
           "ORCLPDB1 =\n  (DESCRIPTION =\n    (ADDRESS = (PROTOCOL = TCP)(HOST = ol8-ora01)(PORT = 1521))\n    (CONNECT_DATA = (SERVICE_NAME = orclpdb1))\n  )\n")
    if name == "deb12-web01":
        _w(vfs, "/etc/apparmor.d/usr.sbin.nginx", "#include <tunables/global>\n/usr/sbin/nginx flags=(complain) {\n  #include <abstractions/base>\n}\n")
    _w(vfs, "/root/README-lab.txt", join([
        f"Servidor de laboratorio {name} ({o['pretty']}) - {lab['role']}",
        f"Para practicar: {lab['focus']}",
        "",
        "Pistas generales:",
        "  cat /etc/os-release ; uname -r ; hostnamectl",
        "  lsblk ; pvs ; vgs ; lvs ; df -hT ; cat /etc/fstab",
        "  systemctl --failed ; journalctl -u <unidad>",
        "  sestatus ; ausearch -m AVC -ts recent ; semanage port -l | grep http" if o["family"] == "rhel" else "  aa-status",
        "  sysctl -a | grep swappiness ; tuned-adm active ; chronyc tracking",
        f"  Dominio AD: {DOMAIN}  (realm join -U Administrator {DOMAIN}; la contraseña del laboratorio es {AD_ADMIN_PASS})",
        "  Cuenta de servicio LDAP: ver /etc/sssd/sssd.conf" if o["family"] == "rhel" else "",
        "  'exit' para volver a tu estación; 'lab reset " + name + "' (desde la estación) restaura este servidor.",
    ]))


SERVER_SERVICES = {
    "rhel": {"sshd": "active", "chronyd": "active", "rsyslog": "active", "auditd": "active", "tuned": "active", "NetworkManager": "active",
             "firewalld": "active", "crond": "active", "sssd": "inactive", "kdump": "active", "multipathd": "inactive", "iscsid": "inactive"},
    "suse": {"sshd": "active", "chronyd": "active", "rsyslog": "inactive", "wicked": "active", "firewalld": "active", "cron": "active",
             "apparmor": "active", "auditd": "active", "saptune": "active", "multipathd": "inactive", "iscsid": "inactive"},
    "debian": {"ssh": "active", "chrony": "active", "rsyslog": "active", "cron": "active", "nginx": "active", "apparmor": "active",
               "networking": "active", "unattended-upgrades": "active"},
}
SERVER_EXTRA_SERVICES = {
    "rhel9-app01": {"httpd": "failed", "jboss-eap": "active"},
    "rhel8-db01": {"postgresql-13": "active", "multipathd": "active", "iscsid": "active"},
    "ol8-ora01": {"chronyd": "inactive", "oracle-ohasd": "active", "dbora": "active"},
    "sles15-sap01": {"sapinit": "active"},
    "deb12-web01": {},
}
RPM_BASE = ["bash", "kernel", "openssh-server", "openssh-clients", "chrony", "rsyslog", "audit", "tuned", "NetworkManager", "firewalld",
            "policycoreutils", "policycoreutils-python-utils", "lvm2", "xfsprogs", "sos", "sudo", "vim-minimal", "curl", "openssl",
            "python3", "dnf", "cronie", "logrotate", "kexec-tools", "numactl", "sysstat", "bind-utils", "iproute", "tar", "rsync"]
SERVER_EXTRA_PKGS = {
    "rhel9-app01": ["httpd", "mod_ssl", "java-17-openjdk", "jboss-eap7"],
    "rhel8-db01": ["postgresql-server", "postgresql", "device-mapper-multipath", "iscsi-initiator-utils"],
    "ol8-ora01": ["oracle-database-preinstall-19c", "kernel-uek", "ksh", "libaio"],
    "sles15-sap01": ["saptune", "sapconf", "multipath-tools", "open-iscsi"],
    "deb12-web01": ["nginx", "apparmor", "certbot", "unattended-upgrades"],
}


def enter_server(sess, name, user):
    sess.state.setdefault("host_stack", []).append({"type": "server", "name": name, "cwd": "/root", "user": user or "root"})
    sess.save()
    st = hs(sess)
    o = OS[LAB[name]["os"]]
    key = sess.host_key()
    svcs = sess.state.setdefault("services", {})
    if key not in svcs:
        svcs[key] = {**SERVER_SERVICES[o["family"]], **SERVER_EXTRA_SERVICES.get(name, {})}
    pk = sess.state.setdefault("packages", {})
    if key not in pk:
        if o["family"] == "debian":
            pk[key] = ["bash", "openssh-server", "chrony", "rsyslog", "lvm2", "curl", "openssl", "python3", "logrotate", "sudo", "iproute2",
                       "sysstat"] + SERVER_EXTRA_PKGS[name]
        else:
            pk[key] = list(RPM_BASE) + SERVER_EXTRA_PKGS.get(name, [])
            if o["family"] == "suse":
                pk[key] = [p for p in pk[key] if p not in ("dnf", "policycoreutils", "policycoreutils-python-utils", "tuned")] + ["zypper", "apparmor-parser", "supportutils", "wicked"]
    return st


def lab_ssh(sess, user, target, cmdargs):
    """Hook llamado por system.ssh cuando el destino no es un nodo de Kubernetes."""
    w = next((n for n, h in WIN.items() if target.lower() in (n, h["ip"], f"{n}.{DOMAIN}")), None)
    if w:
        raise Fail(f"ssh: connect to host {target} port 22: Connection refused\n(simulador: {w} es Windows Server; usa "
                   f"pwsh -c \"Invoke-Command -ComputerName {w} -ScriptBlock {{ Get-Service }}\")", 255)
    name = lab_lookup(target)
    if not name:
        return None
    if user and user not in ("root", "cloud-user", "ec2-user", "admin", "oracle", "postgres", sess.username):
        raise Fail(f"{user}@{target}: Permission denied (publickey,gssapi-keyex,gssapi-with-mic).", 255)
    if not sess.wvfs().exists(f"{sess.home}/.ssh/id_ed25519") and not sess.wvfs().exists(f"{sess.home}/.ssh/id_rsa"):
        raise Fail(f"{user or sess.username}@{target}: Permission denied (publickey,gssapi-keyex,gssapi-with-mic).\n"
                   f"(pista: genera tu clave con ssh-keygen -t ed25519; el laboratorio ya confía en ella)", 255)
    enter_server(sess, name, user)
    if cmdargs:
        from ..shell import Shell
        r = Shell(sess).capture(" ".join(cmdargs))
        sess.state["host_stack"].pop()
        sess.save()
        return Result(r.out, r.err, r.rc)
    o = OS[LAB[name]["os"]]
    banner = {"rhel": ["Register this system with Red Hat Insights: insights-client --register",
                       "Create an account or view all your systems at https://red.ht/insights-dashboard"] if not o.get("oracle") else [],
              "suse": ["SUSE Linux Enterprise Server 15 SP5 x86_64 (64-bit)", "", "As \"root\" use the:", "- zypper command for package management",
                       "- yast command for configuration management", "", "Have a lot of fun..."],
              "debian": ["Linux " + name + " " + o["kernel"] + " #1 SMP PREEMPT_DYNAMIC Debian 6.1.90-1 x86_64", "",
                         "The programs included with the Debian GNU/Linux system are free software;",
                         "Debian GNU/Linux comes with ABSOLUTELY NO WARRANTY, to the extent permitted by applicable law."]}[o["family"]]
    st = hs(sess)
    if st["sto"].get("root_pct_warn"):
        pass
    svcs = sess.state["services"][sess.host_key()]
    failed = [n for n, s in svcs.items() if s == "failed"]
    if o["family"] == "rhel" and o["major"] == 9:
        banner = ["Activate the web console with: systemctl enable --now cockpit.socket", ""] + banner
    lines = banner + [f"Last login: {now().strftime('%a %b %d %H:%M:%S %Y')} from 10.10.0.20"]
    if failed:
        lines.append(f"[systemd]\nFailed Units: {len(failed)}\n  " + "\n  ".join(f"{u}.service" for u in failed))
    lines.append(f"(simulador: estás en {name} - {o['pretty']} como root; 'cat README-lab.txt' para ideas; 'exit' para volver)")
    return join(lines)


def uname_server(sess, args):
    o = os_of(sess)
    k = hs(sess).get("kernel_running") or o["kernel"]
    n = hostname(sess)
    if "-a" in args:
        build = {"rhel": "#1 SMP PREEMPT_DYNAMIC Fri Apr 26 09:57:16 EDT 2024", "suse": "#1 SMP PREEMPT_DYNAMIC Tue Mar 5 2024 (a4a2a5d)",
                 "debian": "#1 SMP PREEMPT_DYNAMIC Debian 6.1.90-1 (2024-05-03)"}[o["family"]]
        return f"Linux {n} {k} {build} x86_64 x86_64 x86_64 GNU/Linux"
    if "-r" in args:
        return k
    if "-m" in args or "-p" in args or "-i" in args:
        return "x86_64"
    if "-n" in args:
        return n
    if "-o" in args:
        return "GNU/Linux"
    return "Linux"


def hostnamectl_server(sess):
    o = os_of(sess)
    lines = [f" Static hostname: {hostname(sess)}", "       Icon name: computer-vm", "         Chassis: vm",
             f"      Machine ID: {sha(hostname(sess), 32)}", f"         Boot ID: {sha(hostname(sess) + str(hs(sess).get('boots', 0)), 32)}",
             "  Virtualization: vmware", f"Operating System: {o['pretty']}"]
    if o.get("cpe"):
        lines.append(f"     CPE OS Name: {o['cpe']}")
    lines += [f"          Kernel: Linux {uname_server(sess, ['-r'])}", "    Architecture: x86-64", " Hardware Vendor: VMware, Inc.",
              " Hardware Model: VMware Virtual Platform", "Firmware Version: 6.00"]
    return join(lines)


def server_procs(sess):
    """Procesos extra para ps/top en servidores del laboratorio."""
    name = sess.host["name"]
    svcs = sess.state.get("services", {}).get(sess.host_key(), {})
    out = [(612, "root", 0.0, 0.1, "/usr/lib/systemd/systemd-journald"), (700, "root", 0.0, 0.2, "/usr/sbin/sshd -D")]
    cmds = {"chronyd": (721, "chrony", 0.0, 0.0, "/usr/sbin/chronyd -F 2"), "chrony": (721, "_chrony", 0.0, 0.0, "/usr/sbin/chronyd -F 1"),
            "rsyslog": (733, "root", 0.0, 0.1, "/usr/sbin/rsyslogd -n"), "auditd": (690, "root", 0.0, 0.0, "/sbin/auditd"),
            "tuned": (741, "root", 0.0, 0.3, "/usr/bin/python3 -Es /usr/sbin/tuned -l -P"),
            "NetworkManager": (744, "root", 0.0, 0.2, "/usr/sbin/NetworkManager --no-daemon"),
            "firewalld": (745, "root", 0.0, 0.3, "/usr/bin/python3 -s /usr/sbin/firewalld --nofork --nopid"),
            "multipathd": (650, "root", 0.0, 0.1, "/sbin/multipathd -d -s"), "iscsid": (655, "root", 0.0, 0.0, "/usr/sbin/iscsid -f"),
            "sssd": (760, "root", 0.0, 0.2, "/usr/sbin/sssd -i --logger=files"),
            "httpd": (2401, "apache", 0.2, 0.4, "/usr/sbin/httpd -DFOREGROUND"),
            "jboss-eap": (3101, "jboss", 6.1, 18.4, "java -D[Standalone] -server -Xms2g -Xmx4g -jar /opt/rh/eap7/jboss-modules.jar"),
            "postgresql-13": (4100, "postgres", 9.8, 22.0, "/usr/pgsql-13/bin/postmaster -D /var/lib/pgsql/13/data/"),
            "oracle-ohasd": (5100, "oracle", 18.5, 41.0, "ora_pmon_ORCLCDB"), "nginx": (900, "www-data", 0.4, 0.3, "nginx: worker process"),
            "saptune": (780, "root", 0.0, 0.1, "/usr/sbin/saptune service takeover"), "sapinit": (6100, "hdbadm", 12.0, 45.0, "hdbindexserver -port 30003")}
    for svc, st in svcs.items():
        if st == "active" and svc in cmds:
            out.append(cmds[svc])
    if name == "rhel8-db01" and svcs.get("postgresql-13") == "active":
        out += [(4101 + i, "postgres", round(random.uniform(0.5, 4), 1), 2.1, f"postgres: app tienda 10.20.0.11(5{i}312) idle") for i in range(4)]
        out.append((4130, "postgres", 3.2, 1.0, "postgres: walwriter"))
    return out


# ====================================================================== comando lab
@soft_command("lab", help="Laboratorio de servidores Linux (RHEL, Oracle Linux, SLES, Debian) y Windows", area=A_ADV,
              usage="lab list | lab info rhel9-app01 | lab reset rhel9-app01 | ssh root@rhel9-app01")
def lab_cmd(sess, args, stdin):
    if not args or args[0] in ("list", "ls"):
        rows = [[n, h["ip"], OS[h["os"]]["pretty"], h["role"]] for n, h in LAB.items()]
        rows += [[n, h["ip"], "Windows Server 2022", h["role"] + " (pwsh / Invoke-Command)"] for n, h in WIN.items()]
        return table(["HOST", "IP", "SISTEMA", "ROL"], rows) + "\n\nEntra con: ssh root@<host> (requiere ~/.ssh/id_ed25519: ssh-keygen -t ed25519)"
    if args[0] == "info" and len(args) > 1:
        n = lab_lookup(args[1])
        if not n:
            raise Fail(f"lab: host desconocido '{args[1]}'")
        h = LAB[n]
        return join([f"{n} ({h['ip']}) - {OS[h['os']]['pretty']}", f"Rol: {h['role']}", f"Para practicar: {h['focus']}"])
    if args[0] == "reset" and len(args) > 1:
        n = lab_lookup(args[1])
        if not n:
            raise Fail(f"lab: host desconocido '{args[1]}'")
        if sess.host["type"] == "server" and sess.host["name"] == n:
            raise Fail("lab: sal del servidor (exit) antes de restaurarlo")
        key = f"server:{n}"
        for k in ("rhel", "services", "packages"):
            sess.state.get(k, {}).pop(key, None)
        sess.conn.execute("DELETE FROM cmd_files WHERE user_id=? AND host=?", (sess.uid, key))
        sess.save()
        return f"Servidor {n} restaurado a su estado inicial."
    raise Fail("uso: lab list | lab info <host> | lab reset <host>")


# ====================================================================== envoltorios de comandos existentes
_ORIG = {}


def _wrap(name):
    def deco(fn):
        orig = COMMANDS.get(name)
        if orig is None:
            return fn
        _ORIG[name] = orig

        def wrapper(sess, args, stdin, _fn=fn, _orig=orig):
            return _fn(sess, args, stdin, _orig)
        wrapper._names = getattr(orig, "_names", (name,))
        COMMANDS[name] = wrapper
        return fn
    return deco


def _is_server(sess):
    return sess.host["type"] == "server"


# ---------------------------------------------------------------- systemctl / journalctl (httpd + SELinux, chronyd...)
def _httpd_port_ok(sess):
    st = hs(sess)
    se = st.get("selinux")
    if not se or se["mode"] != "enforcing":
        return True
    conf = sess.vfs.read("/etc/httpd/conf/httpd.conf") if sess.vfs.exists("/etc/httpd/conf/httpd.conf") else ""
    ports = [int(p) for p in re.findall(r"^\s*Listen\s+(?:[\d.]+:)?(\d+)", conf, re.M)] or [80]
    allowed = set(SE_PORTS["http_port_t"][1]) | {p for p, t in se["ports"].items() if t == "http_port_t" for p in [int(p)]}
    return all(p in allowed for p in ports)


for _n in ("systemctl",):
    @_wrap(_n)
    def _systemctl(sess, args, stdin, orig):
        if _is_server(sess):
            pos = [a for a in args if not a.startswith("-")]
            if len(pos) >= 2 and pos[0] in ("start", "restart", "enable", "reload-or-restart", "try-restart") and \
                    (pos[0] != "enable" or "--now" in args):
                unit = pos[1].replace(".service", "")
                if unit == "httpd" and not _httpd_port_ok(sess):
                    sess.state["services"][sess.host_key()]["httpd"] = "failed"
                    hs(sess)["audit_events"].append({"type": "AVC", "comm": "httpd", "perm": "name_bind", "src": "8081",
                                                     "tcontext": "unreserved_port_t", "tclass": "tcp_socket"})
                    raise Fail("Job for httpd.service failed because the control process exited with error code.\n"
                               "See \"systemctl status httpd.service\" and \"journalctl -xeu httpd.service\" for details.")
                if unit == "httpd" and hs(sess).get("selinux") and hs(sess)["selinux"]["mode"] == "enforcing":
                    se = hs(sess)["selinux"]
                    if sess.vfs.exists("/srv/web/index.html") and _label(se, "/srv/web/index.html") != "httpd_sys_content_t":
                        evs = hs(sess)["audit_events"]
                        if not any(e.get("perm") == "read" for e in evs):
                            evs.append({"type": "AVC", "comm": "httpd", "perm": "read", "name": "index.html",
                                        "tcontext": _label(se, "/srv/web/index.html"), "tclass": "file"})
                if unit in ("chronyd", "chrony"):
                    hs(sess)["chrony"]["synced"] = True
                    hs(sess)["chrony"]["offset"] = 0.000042
                if unit in ("multipathd",):
                    hs(sess)["sto"].setdefault("mp_active", True)
            if pos and pos[0] in ("status",) and len(pos) > 1 and pos[1].replace(".service", "") == "httpd":
                r = orig(sess, args, stdin)
                if sess.state["services"][sess.host_key()].get("httpd") == "failed":
                    extra = _journal_server(sess, "httpd")
                    out = r.out if isinstance(r, Result) else r
                    return Result(out.split("\n\n")[0] + "\n\n" + join(extra), "", 3)
                return r
        return orig(sess, args, stdin)

    @_wrap("journalctl")
    def _journalctl(sess, args, stdin, orig):
        if _is_server(sess):
            unit = None
            for i, a in enumerate(args):
                if a in ("-u", "--unit") and i + 1 < len(args):
                    unit = args[i + 1]
                elif a.startswith("--unit="):
                    unit = a.split("=", 1)[1]
                elif a.startswith("-") and a.endswith("u") and not a.startswith("--") and i + 1 < len(args):
                    unit = args[i + 1]
            if unit:
                lines = _journal_server(sess, unit.replace(".service", ""))
                if lines:
                    return join(lines)
        return orig(sess, args, stdin)


def _journal_server(sess, unit):
    ts = now().strftime("%b %d %H:%M:%S")
    h = hostname(sess)
    svcs = sess.state.get("services", {}).get(sess.host_key(), {})
    if unit == "httpd":
        if svcs.get("httpd") == "failed":
            return [f"{ts} {h} systemd[1]: Starting The Apache HTTP Server...",
                    f"{ts} {h} httpd[2412]: (13)Permission denied: AH00072: make_sock: could not bind to address [::]:8081",
                    f"{ts} {h} httpd[2412]: (13)Permission denied: AH00072: make_sock: could not bind to address 0.0.0.0:8081",
                    f"{ts} {h} httpd[2412]: no listening sockets available, shutting down",
                    f"{ts} {h} httpd[2412]: AH00015: Unable to open logs",
                    f"{ts} {h} systemd[1]: httpd.service: Main process exited, code=exited, status=1/FAILURE",
                    f"{ts} {h} systemd[1]: httpd.service: Failed with result 'exit-code'.",
                    f"{ts} {h} systemd[1]: Failed to start The Apache HTTP Server.",
                    f"{ts} {h} setroubleshoot[2420]: SELinux is preventing /usr/sbin/httpd from name_bind access on the tcp_socket port 8081. "
                    f"For complete SELinux messages run: sealert -l {_uuid('httpd8081')}"]
        if svcs.get("httpd") == "active":
            return [f"{ts} {h} systemd[1]: Starting The Apache HTTP Server...", f"{ts} {h} httpd[2501]: Server configured, listening on: port 8081",
                    f"{ts} {h} systemd[1]: Started The Apache HTTP Server."]
    if unit in ("chronyd", "chrony"):
        c = hs(sess)["chrony"]
        if svcs.get(unit) != "active":
            return [f"{ts} {h} systemd[1]: Stopped NTP client/server.", f"{ts} {h} systemd[1]: chronyd.service: Deactivated successfully."]
        return [f"{ts} {h} chronyd[721]: chronyd version 4.5 starting (+CMDMON +NTP +REFCLOCK +RTC +PRIVDROP +SCFILTER +SIGND +ASYNCDNS +NTS +SECHASH +IPV6 +DEBUG)",
                f"{ts} {h} chronyd[721]: Selected source 10.20.0.2 (ntp1.lab.local)",
                f"{ts} {h} chronyd[721]: System clock wrong by {37.412 if not c['synced'] else 0.000021:.6f} seconds",
                f"{ts} {h} chronyd[721]: System clock was stepped by 37.412 seconds" if c["synced"] else f"{ts} {h} chronyd[721]: Can't synchronise: no selectable sources"]
    if unit == "multipathd":
        return [f"{ts} {h} multipathd[650]: mpatha: sdc - tur checker reports path is down",
                f"{ts} {h} multipathd[650]: checker failed path 8:32 in map mpatha",
                f"{ts} {h} multipathd[650]: mpatha: remaining active paths: 1"] if _mp_failed(sess) else \
            [f"{ts} {h} multipathd[650]: mpatha: load table [0 419430400 multipath 1 queue_if_no_path 1 alua 2 1 service-time 0 1 1 8:16 1 service-time 0 1 1 8:32 1]"]
    if unit == "sssd":
        r = hs(sess).get("realm")
        return [f"{ts} {h} sssd[760]: Starting up", f"{ts} {h} sssd_be[761]: Backend is online"] if r else \
            [f"{ts} {h} sssd[760]: SSSD couldn't load the configuration database [2]: No such file or directory."]
    return None


def _mp_failed(sess):
    from . import rhel_storage
    return rhel_storage.mp_has_failed(hs(sess))


# ---------------------------------------------------------------- uname -r / reboot
@soft_command("reboot", "shutdown", "poweroff", help="Reinicia/apaga el servidor (aplica kernel nuevo; pierde cambios no persistentes)",
              area=A_ADV, usage="reboot | shutdown -r now")
def reboot(sess, args, stdin):
    h = sess.host
    if h["type"] != "server":
        raise Fail("(simulador) sólo puedes reiniciar servidores del laboratorio (ssh root@rhel9-app01); tu estación y los nodos no.")
    if "-c" in args:
        return "Shutdown cancelled."
    st = hs(sess)
    o = os_of(sess)
    key = sess.host_key()
    log = []
    # kernel
    if st.get("kernel_pending"):
        st["kernel_running"] = st.pop("kernel_pending")
    # SELinux: modo del fichero de config
    if st.get("selinux"):
        cfg = sess.vfs.read("/etc/selinux/config") if sess.vfs.exists("/etc/selinux/config") else ""
        m = re.search(r"^SELINUX=(\w+)", cfg, re.M)
        st["selinux"]["mode"] = (m.group(1) if m else "enforcing").lower()
    # sysctl: sólo lo persistido en ficheros
    st["sysctl"] = {}
    for f in _sysctl_files(sess):
        for k, v in _parse_sysctl_file(sess.vfs.read(f)):
            st["sysctl"][k] = v
    # ulimit de sesión
    st["ulimit"] = {}
    # montajes: los del fstab
    from . import rhel_storage
    log += rhel_storage.remount_from_fstab(sess, st)
    # servicios: enabled -> active (simplificado: los que estaban activos o fallidos se arrancan)
    svcs = sess.state["services"][key]
    for u, s in svcs.items():
        if u in st.get("disabled_units", []):
            svcs[u] = "inactive"
        elif s in ("active", "failed"):
            svcs[u] = "active"
    if "httpd" in svcs and svcs["httpd"] == "active" and not _httpd_port_ok(sess):
        svcs["httpd"] = "failed"
        log.append("[FAILED] Failed to start The Apache HTTP Server.")
    if o["family"] == "rhel" and svcs.get("chronyd") == "active":
        st["chrony"]["synced"] = True
    # iSCSI: si hay nodos con login automático, se reconectan (startup=automatic)
    st["boots"] = st.get("boots", 0) + 1
    st["boot_log"] = log
    sess.state["host_stack"].pop()
    sess.save()
    out = [f"Connection to {h['name']} closed by remote host.", f"Connection to {h['name']} closed."]
    out.append(f"(simulador: {h['name']} reinició en 40s; kernel {st.get('kernel_running') or o['kernel']}"
               + (f"; durante el arranque: {'; '.join(log)}" if log else "") + ". Vuelve a entrar con ssh.)")
    return join(out)


# ====================================================================== paquetes (dnf/yum, rpm, zypper, apt en servidores)
RPM_CATALOG = {
    # nombre: (versión, repo-tipo, resumen, binarios)
    "httpd": ("2.4.57-11", "appstream", "Apache HTTP Server", ["/usr/sbin/httpd"]),
    "mod_ssl": ("2.4.57-11", "appstream", "SSL/TLS module for the Apache HTTP Server", []),
    "nginx": ("1.20.1-14", "appstream", "A high performance web server and reverse proxy server", ["/usr/sbin/nginx"]),
    "postgresql-server": (None, "appstream", "The programs needed to create and run a PostgreSQL server", ["/usr/bin/postgresql-setup"]),
    "postgresql": (None, "appstream", "PostgreSQL client programs", ["/usr/bin/psql"]),
    "mariadb-server": ("10.5.22-1", "appstream", "The MariaDB server and related files", ["/usr/libexec/mariadbd"]),
    "java-17-openjdk": ("17.0.11.0.9-2", "appstream", "OpenJDK 17 Runtime Environment", ["/usr/bin/java"]),
    "java-21-openjdk": ("21.0.3.0.9-1", "appstream", "OpenJDK 21 Runtime Environment", ["/usr/bin/java"]),
    "tomcat": ("9.0.87-1", "appstream", "Apache Servlet/JSP Engine", []),
    "git": ("2.43.0-1", "appstream", "Fast Version Control System", ["/usr/bin/git"]),
    "vim-enhanced": ("8.2.2637-20", "appstream", "A version of the VIM editor which includes recent enhancements", ["/usr/bin/vim"]),
    "tmux": ("3.2a-5", "baseos", "A terminal multiplexer", ["/usr/bin/tmux"]),
    "sysstat": ("12.5.4-7", "appstream", "Collection of performance monitoring tools for Linux", ["/usr/bin/sar", "/usr/bin/iostat", "/usr/bin/pidstat"]),
    "iotop": ("0.6-30", "baseos", "Top like utility for I/O", ["/usr/sbin/iotop"]),
    "perf": ("5.14.0-427.13.1", "appstream", "Performance monitoring for the Linux kernel", ["/usr/bin/perf"]),
    "tcpdump": ("4.99.0-9", "appstream", "A network traffic monitoring tool", ["/usr/sbin/tcpdump"]),
    "nfs-utils": ("2.5.4-25", "baseos", "NFS utilities and supporting clients and daemons for the kernel NFS server", ["/usr/sbin/showmount"]),
    "cifs-utils": ("7.0-1", "baseos", "Utilities for mounting and managing CIFS mounts", ["/usr/sbin/mount.cifs"]),
    "sssd": ("2.9.4-6", "baseos", "System Security Services Daemon", ["/usr/sbin/sssd"]),
    "realmd": ("0.17.1-2", "baseos", "Kerberos realm enrollment service", ["/usr/sbin/realm"]),
    "adcli": ("0.9.2-1", "baseos", "Active Directory enrollment", ["/usr/sbin/adcli"]),
    "oddjob-mkhomedir": ("0.34.7-7", "appstream", "An oddjob helper which creates and populates home directories", []),
    "krb5-workstation": ("1.21.1-1", "baseos", "Kerberos 5 programs for use on workstations", ["/usr/bin/kinit", "/usr/bin/klist"]),
    "openldap-clients": ("2.6.6-3", "baseos", "LDAP client utilities", ["/usr/bin/ldapsearch"]),
    "python3.11": ("3.11.7-1", "appstream", "Version 3.11 of the Python interpreter", ["/usr/bin/python3.11"]),
    "python3-pip": ("21.2.3-8", "appstream", "A tool for installing and managing Python3 packages", ["/usr/bin/pip3"]),
    "podman": ("4.9.4-1", "appstream", "Manage Pods, Containers and Container Images", ["/usr/bin/podman"]),
    "skopeo": ("1.14.3-0", "appstream", "Inspect container images and repositories on registries", ["/usr/bin/skopeo"]),
    "buildah": ("1.33.7-1", "appstream", "A command line tool used for creating OCI Images", ["/usr/bin/buildah"]),
    "ansible-core": ("2.14.14-1", "appstream", "SSH-based configuration management, deployment, and task execution system", ["/usr/bin/ansible"]),
    "nodejs": (None, "appstream", "JavaScript runtime", ["/usr/bin/node"]),
    "php": (None, "appstream", "PHP scripting language for creating dynamic web sites", ["/usr/bin/php"]),
    "redis": ("6.2.7-1", "appstream", "A persistent key-value database", ["/usr/bin/redis-server"]),
    "lsof": ("4.94.0-3", "baseos", "A utility which lists open files on a Linux/UNIX system", ["/usr/bin/lsof"]),
    "strace": ("6.7-2", "baseos", "Tracks and displays system calls associated with a running process", ["/usr/bin/strace"]),
    "net-tools": ("2.0-0.64", "baseos", "Basic networking tools", ["/usr/bin/netstat", "/usr/sbin/ifconfig"]),
    "insights-client": ("3.2.2-1", "baseos", "Uploads Insights information to Red Hat on a periodic basis", ["/usr/bin/insights-client"]),
    "setroubleshoot-server": ("3.3.32-1", "appstream", "SELinux troubleshoot server", ["/usr/sbin/sealert"]),
    "setools-console": ("4.4.4-1", "baseos", "Policy analysis command-line tools for SELinux", ["/usr/bin/seinfo", "/usr/bin/sesearch"]),
    "targetcli": ("2.1.57-2", "baseos", "An administration shell for storage targets", ["/usr/bin/targetcli"]),
    "iscsi-initiator-utils": ("6.2.1.9-1", "baseos", "iSCSI daemon and utility programs", ["/usr/sbin/iscsiadm"]),
    "device-mapper-multipath": ("0.8.7-27", "baseos", "Tools to manage multipath devices using device-mapper", ["/usr/sbin/multipath", "/usr/sbin/mpathconf"]),
    "lvm2": ("2.03.23-2", "baseos", "Userland logical volume management tools", ["/usr/sbin/lvm"]),
    "stratis-cli": ("3.6.0-1", "appstream", "Command-line tool for interacting with the Stratis daemon", ["/usr/bin/stratis"]),
    "numactl": ("2.0.16-3", "baseos", "Library for tuning for Non Uniform Memory Access machines", ["/usr/bin/numactl", "/usr/bin/numastat"]),
    "cockpit": ("311.1-1", "baseos", "Web Console for Linux servers", []),
    "bash-completion": ("2.11-5", "baseos", "Programmable completion for Bash", []),
    "wget": ("1.21.1-7", "appstream", "A utility for retrieving files using the HTTP or FTP protocols", ["/usr/bin/wget"]),
    "kernel": ("5.14.0-503.15.1", "baseos", "The Linux kernel", []),
    "openssl": ("3.0.7-27", "baseos", "Utilities from the general purpose cryptography library with TLS implementation", ["/usr/bin/openssl"]),
    "sos": ("4.7.1-3", "baseos", "A set of tools to gather troubleshooting information from a system", ["/usr/sbin/sos"]),
    "oracle-database-preinstall-19c": ("1.0-2", "appstream", "Sets Oracle Database 19c prerequisites", []),
    "pwsh": ("7.4.2-1", "packages-microsoft-com-prod", "PowerShell is an automation and configuration management platform", ["/usr/bin/pwsh"]),
}
SUSE_NAMES = {"httpd": "apache2", "postgresql-server": "postgresql16-server", "postgresql": "postgresql16", "vim-enhanced": "vim",
              "iscsi-initiator-utils": "open-iscsi", "device-mapper-multipath": "multipath-tools", "openldap-clients": "openldap2-client"}
MODULE_STREAMS = {
    8: {"postgresql": ["10", "12", "13", "15", "16"], "nodejs": ["18", "20", "22"], "php": ["7.4", "8.0", "8.2"],
        "nginx": ["1.20", "1.22", "1.24"], "container-tools": ["rhel8", "4.0"], "ruby": ["3.1", "3.3"], "redis": ["6"], "mariadb": ["10.5", "10.11"]},
    9: {"postgresql": ["15", "16"], "nodejs": ["18", "20", "22"], "php": ["8.1", "8.2"], "nginx": ["1.22", "1.24"],
        "redis": ["7"], "mariadb": ["10.11"], "ruby": ["3.1", "3.3"]},
}
MODULE_DEFAULT = {8: {"postgresql": "10", "nodejs": "10", "php": "7.2", "nginx": "1.14", "ruby": "2.5", "redis": "5",
                      "mariadb": "10.3", "container-tools": "rhel8"},
                  9: {"postgresql": "13", "nodejs": "16", "php": "8.0", "nginx": "1.20", "redis": "6.2", "mariadb": "10.5", "ruby": "3.0"}}
PROVIDES = {}
for _p, _v in RPM_CATALOG.items():
    for _b in _v[3]:
        PROVIDES[_b] = _p
PROVIDES.update({"/usr/sbin/semanage": "policycoreutils-python-utils", "/usr/sbin/sestatus": "policycoreutils",
                 "/usr/bin/chronyc": "chrony", "/usr/sbin/tuned-adm": "tuned", "/usr/sbin/auditctl": "audit",
                 "/usr/sbin/xfs_growfs": "xfsprogs", "/usr/sbin/mkfs.xfs": "xfsprogs", "/usr/bin/nmcli": "NetworkManager",
                 "/usr/sbin/sosreport": "sos", "/usr/bin/iotop": "iotop"})


def _installed(sess):
    return _sys._installed(sess)


def _pkg_version(sess, name, o=None):
    o = o or os_of(sess)
    st = hs(sess)
    if name in ("postgresql-server", "postgresql"):
        s = st["modules"].get("postgresql") or MODULE_DEFAULT.get(o.get("major", 9), {}).get("postgresql", "13")
        return f"{s}.{14 if s == '13' else 3}-1"
    if name == "nodejs":
        s = st["modules"].get("nodejs") or MODULE_DEFAULT.get(o.get("major", 9), {}).get("nodejs", "16")
        return f"{s}.12.2-1"
    if name == "php":
        s = st["modules"].get("php") or MODULE_DEFAULT.get(o.get("major", 9), {}).get("php", "8.0")
        return f"{s}.30-1"
    if name == "kernel":
        return (st.get("kernel_pending") or st.get("kernel_running") or o.get("kernel") or "5.14.0").rsplit(".", 2)[0]
    v = RPM_CATALOG.get(name, ("1.0-1",))[0]
    return v or "1.0-1"


def _nevra(sess, name):
    o = os_of(sess)
    dist = o.get("dist", "el9")
    if o["family"] == "suse":
        return f"{SUSE_NAMES.get(name, name)}-{_pkg_version(sess, name)}.150500.3.1.x86_64"
    v = _pkg_version(sess, name)
    if "el" in v:
        return f"{name}-{v}.x86_64"
    return f"{name}-{v}.{dist}.x86_64" if name not in ("bash-completion",) else f"{name}-{v}.{dist}.noarch"


def _repos_ok(sess):
    st = hs(sess)
    o = os_of(sess)
    if o["family"] == "rhel" and not o.get("oracle") and not st["sub"]["registered"]:
        return False
    return any(st.get("repos", {}).values())


def _repo_for(sess, name):
    o = os_of(sess)
    if o.get("oracle"):
        return "ol8_appstream" if RPM_CATALOG.get(name, ("", "appstream"))[1] == "appstream" else "ol8_baseos_latest"
    kind = RPM_CATALOG.get(name, ("", "appstream"))[1]
    if kind == "packages-microsoft-com-prod":
        return kind
    return f"rhel-{o['major']}-for-x86_64-{kind}-rpms"


def _not_registered_msg(sess):
    return ("Updating Subscription Management repositories.\nUnable to read consumer identity\n\n"
            "This system is not registered with an entitlement server. You can use \"rhc\" or \"subscription-manager\" to register.\n\n"
            "Error: There are no enabled repositories in \"/etc/yum.repos.d\", \"/etc/yum/repos.d\", \"/etc/distro.repos.d\".")


@_wrap("dnf")
def _dnf_wrap(sess, args, stdin, orig):
    if not _is_server(sess):
        return orig(sess, args, stdin)
    return dnf(sess, args, stdin, "dnf")


@_wrap("yum")
def _yum_wrap(sess, args, stdin, orig):
    if not _is_server(sess):
        return orig(sess, args, stdin)
    return dnf(sess, args, stdin, "yum")


def dnf(sess, args, stdin, prog="dnf"):
    need_family(sess, prog, ("rhel",), "usa zypper" if family(sess) == "suse" else "usa apt")
    pos, o, _ = parse_flags(args, bools={"y": ["-y", "--assumeyes"], "q": ["-q", "--quiet"], "security": ["--security"],
                                         "installed": ["--installed"], "all": ["--all"], "enabled": ["--enabled"], "disabled": ["--disabled"],
                                         "available": ["--available"], "v": ["-v"], "C": ["-C", "--cacheonly"], "nogpg": ["--nogpgcheck"],
                                         "reboothint": ["--reboothint", "-r"]},
                            values={"enablerepo": ["--enablerepo"], "disablerepo": ["--disablerepo"], "setopt": ["--setopt"],
                                    "set-enabled": ["--set-enabled"], "set-disabled": ["--set-disabled"], "add-repo": ["--add-repo"],
                                    "releasever": ["--releasever"]},
                            allow_unknown=True, cmd=prog)
    st = hs(sess)
    osd = os_of(sess)
    inst = _installed(sess)
    if not pos:
        raise Fail(f"usage: {prog} [options] COMMAND\n\nList of Main Commands:\n\nalias  autoremove  check  check-update  clean  deplist  distro-sync  downgrade  group  help\n"
                   "history  info  install  list  makecache  mark  module  provides  reinstall  remove  repoinfo  repolist  repoquery  search  updateinfo  upgrade")
    verb, rest = pos[0], pos[1:]
    sub_line = "Updating Subscription Management repositories.\n" if not osd.get("oracle") else ""
    write = verb in ("install", "in", "remove", "rm", "erase", "update", "upgrade", "up", "distro-sync", "reinstall", "downgrade", "autoremove")
    if write or (verb in ("module", "history", "group", "config-manager") and rest and rest[0] in ("enable", "disable", "reset", "install", "undo", "rollback", "remove")):
        need_root(sess, "Error: This command has to be run with superuser privileges (under the root user on most systems).")
    if verb == "repolist":
        repos = st.get("repos", {})
        if not _repos_ok(sess) and not osd.get("oracle"):
            return sub_line + "Unable to read consumer identity\n\nThis system is not registered with an entitlement server. You can use \"rhc\" or \"subscription-manager\" to register.\n"
        mode = "all" if ("all" in rest or o["all"]) else "disabled" if ("disabled" in rest or o["disabled"]) else "enabled"
        rows = [[r, _repo_name(r), "enabled" if en else "disabled"] for r, en in repos.items()
                if mode == "all" or (mode == "enabled" and en) or (mode == "disabled" and not en)]
        if mode == "all":
            return sub_line + table(["repo id", "repo name", "status"], rows, "  ")
        return sub_line + table(["repo id", "repo name"], [r[:2] for r in rows], "  ")
    if verb == "config-manager":
        tgt = o["set-enabled"] or o["set-disabled"] or (rest[1] if len(rest) > 1 else None)
        if o["add-repo"]:
            name = "packages-microsoft-com-prod" if "microsoft" in o["add-repo"] else \
                re.sub(r"\W+", "_", o["add-repo"].split("//")[-1]).strip("_")[:40]
            st["repos"][name] = True
            return f"Adding repo from: {o['add-repo']}"
        if not tgt:
            raise Fail("Error: No matching repo to modify.")
        want = bool(o["set-enabled"]) or "--enable" in args
        if tgt not in st["repos"]:
            raise Fail(f"Error: No matching repo to modify: {tgt}.")
        if not osd.get("oracle") and tgt.startswith(("rhel-", "codeready", "ansible")):
            raise Fail(f"Error: repository '{tgt}' is managed by subscription-manager: use 'subscription-manager repos --enable={tgt}'")
        st["repos"][tgt] = want
        return ""
    if verb in ("clean",):
        return f"{sub_line}{random.randint(12, 60)} files removed"
    if verb in ("makecache", "check-update", "updateinfo", "upgrade", "update", "up", "install", "in", "search", "info", "provides", "whatprovides",
                "module", "group", "list", "repoquery", "distro-sync") and not _repos_ok(sess) and not (verb == "list" and (o["installed"] or "installed" in rest)) \
            and not (verb == "info" and rest and rest[0] in inst):
        raise Fail(_not_registered_msg(sess) if not osd.get("oracle") else "Error: There are no enabled repositories.")
    if verb == "makecache":
        return sub_line + join([f"{_repo_name(r):<70} {random.randint(10, 60)} MB/s | {random.randint(2, 70)} MB     00:0{random.randint(1, 9)}"
                                for r, en in st["repos"].items() if en] + ["Metadata cache created."])
    updates = _pending_updates(sess)
    if verb in ("check-update", "list") and (verb == "check-update" or "updates" in rest or "--upgrades" in args):
        if not updates:
            return sub_line + "Last metadata expiration check: 0:12:44 ago."
        return Result(sub_line + "Last metadata expiration check: 0:12:44 ago.\n\n" +
                      join(f"{p + '.x86_64':<40} {v:<30} {_repo_for(sess, p)}" for p, v in updates), "", 100)
    if verb == "updateinfo":
        sec = [(p, v) for p, v in updates if p in ("kernel", "openssl", "sudo", "httpd", "openssh-server")]
        if rest and rest[0] in ("list",):
            return sub_line + join(f"RHSA-2026:{1000 + i}  {'Important' if p in ('kernel', 'openssl') else 'Moderate'}/Sec.  {p}-{v}.x86_64" for i, (p, v) in enumerate(sec))
        return sub_line + f"Updates Information Summary: available\n    {len(sec)} Security notice(s)\n        {sum(1 for p, _ in sec if p in ('kernel', 'openssl'))} Important Security notice(s)\n" \
            f"        {sum(1 for p, _ in sec if p not in ('kernel', 'openssl'))} Moderate Security notice(s)\n    {max(0, len(updates) - len(sec))} Bugfix notice(s)"
    if verb == "list":
        if o["installed"] or (rest and rest[0] == "installed"):
            flt = rest[1] if rest and rest[0] == "installed" and len(rest) > 1 else (rest[0] if rest and rest[0] != "installed" else None)
            rows = [(f"{p}.x86_64", _pkg_version(sess, p) + "." + osd.get("dist", "el9"), "@" + _repo_for(sess, p)) for p in sorted(inst)
                    if not flt or re.fullmatch(flt.replace("*", ".*"), p)]
            if not rows:
                raise Fail("Error: No matching Packages to list")
            return "Installed Packages\n" + join(f"{a:<40} {b:<32} {c}" for a, b, c in rows)
        flt = rest[0] if rest and rest[0] not in ("available", "all") else (rest[1] if len(rest) > 1 else None)
        rows = [(f"{p}.x86_64", _pkg_version(sess, p) + "." + osd.get("dist", "el9"), _repo_for(sess, p)) for p in sorted(RPM_CATALOG)
                if p not in inst and (not flt or re.fullmatch(flt.replace("*", ".*"), p))]
        return "Available Packages\n" + join(f"{a:<40} {b:<32} {c}" for a, b, c in rows)
    if verb == "search":
        if not rest:
            raise Fail("Error: Need an argument")
        term = rest[0].lower()
        hits = [(p, v[2]) for p, v in sorted(RPM_CATALOG.items()) if term in p or term in v[2].lower()]
        if not hits:
            return f"{sub_line}No matches found."
        return sub_line + f"======================== Name & Summary Matched: {term} ========================\n" + \
            join(f"{p}.x86_64 : {s}" for p, s in hits)
    if verb == "info":
        if not rest:
            raise Fail("Error: Need an argument")
        p = rest[0]
        if p not in RPM_CATALOG and p not in inst:
            raise Fail("Error: No matching Packages to list")
        v = _pkg_version(sess, p)
        ver, rel = v.split("-", 1) if "-" in v else (v, "1")
        return join([sub_line.rstrip() if sub_line else "Last metadata expiration check: 0:12:44 ago.",
                     "Installed Packages" if p in inst else "Available Packages", f"Name         : {p}", f"Version      : {ver}",
                     f"Release      : {rel}.{osd.get('dist', 'el9')}", "Architecture : x86_64", f"Size         : {random.randint(1, 30)}.{random.randint(0, 9)} M",
                     f"Source       : {p}-{v}.{osd.get('dist', 'el9')}.src.rpm", f"Repository   : {'@System' if p in inst else _repo_for(sess, p)}",
                     f"Summary      : {RPM_CATALOG.get(p, ('', '', p))[2]}", "License      : GPLv2+", f"Description  : {RPM_CATALOG.get(p, ('', '', p))[2]}."])
    if verb in ("provides", "whatprovides"):
        if not rest:
            raise Fail("Error: Need an argument")
        q = rest[0]
        hits = [(f, p) for f, p in PROVIDES.items() if f == q or (q.startswith("*") and f.endswith(q.lstrip("*"))) or posixpath.basename(f) == q]
        if not hits:
            raise Fail(f"{sub_line}Error: No matches found. If searching for a file, try specifying the full path or using a wildcard prefix (\"*/\") at the beginning.")
        return sub_line + join(f"{_nevra(sess, p)} : {RPM_CATALOG.get(p, ('', '', p))[2]}\nRepo        : {_repo_for(sess, p)}\nMatched from:\nFilename    : {f}\n"
                               for f, p in hits)
    if verb in ("install", "in", "reinstall"):
        if not rest:
            raise Fail("Error: Need to pass a list of pkgs to install")
        pkgs = []
        for p in rest:
            if p.startswith("@"):
                p = p[1:]
                if p.split(":")[0] in st["modules"]:
                    return dnf(sess, ["module", "install", p] + (["-y"] if o["y"] else []), stdin, prog)
            if p.endswith(".rpm") or p.startswith("http"):
                p = posixpath.basename(p).split("-")[0]
                RPM_CATALOG.setdefault(p, ("1.0-1", "appstream", p, []))
            if p == "epel-release":
                if osd.get("oracle"):
                    p = "oracle-epel-release-el8"
                    RPM_CATALOG.setdefault(p, ("1.0-5", "baseos", "Oracle Linux EPEL repository configuration", []))
                else:
                    raise Fail(f"{sub_line}No match for argument: epel-release\nError: Unable to find a match: epel-release\n"
                               f"(pista: en RHEL se instala con dnf install https://dl.fedoraproject.org/pub/epel/epel-release-latest-{osd['major']}.noarch.rpm)")
            if p not in RPM_CATALOG:
                raise Fail(f"{sub_line}Last metadata expiration check: 0:12:44 ago.\nNo match for argument: {p}\nError: Unable to find a match: {p}")
            if p == "pwsh" and "packages-microsoft-com-prod" not in st["repos"]:
                raise Fail(f"{sub_line}No match for argument: pwsh\nError: Unable to find a match: pwsh\n(pista: añade el repo de Microsoft: "
                           "dnf config-manager --add-repo https://packages.microsoft.com/config/rhel/9/prod.repo y renómbralo; en el simulador: "
                           "dnf config-manager --add-repo packages-microsoft-com-prod)")
            pkgs.append(p)
        new = [p for p in pkgs if p not in inst or verb == "reinstall"]
        if not new:
            return sub_line + "Last metadata expiration check: 0:12:44 ago.\n" + join(f"Package {_nevra(sess, p)} is already installed." for p in pkgs) + \
                "Dependencies resolved.\nNothing to do.\nComplete!"
        lines = [sub_line + "Last metadata expiration check: 0:12:44 ago.", "Dependencies resolved.", "=" * 96,
                 f" {'Package':<34}{'Architecture':<14}{'Version':<26}{'Repository':<34}Size", "=" * 96, "Installing:"]
        for p in new:
            lines.append(f" {p:<34}{'x86_64':<14}{_pkg_version(sess, p) + '.' + osd.get('dist', 'el9'):<26}{_repo_for(sess, p):<34}{random.randint(100, 9000)} k")
        lines += ["", "Transaction Summary", "=" * 96, f"Install  {len(new)} Package{'s' if len(new) > 1 else ''}", ""]
        if not o["y"] and sess.interactive:
            ans = sess.readline("Is this ok [y/N]: ")
            if ans.strip().lower() not in ("y", "yes", "s", "si"):
                return join(lines + ["Operation aborted."])
        elif not o["y"]:
            return Result(join(lines + ["Is this ok [y/N]: Operation aborted."]), "", 1)
        lines += ["Downloading Packages:", "Running transaction check", "Transaction check succeeded.", "Running transaction test",
                  "Transaction test succeeded.", "Running transaction"]
        for i, p in enumerate(new, 1):
            lines.append(f"  Installing       : {_nevra(sess, p):<60} {i}/{len(new)}")
            if p not in inst:
                inst.append(p)
        lines += ["", "Installed:"] + [f"  {_nevra(sess, p)}" for p in new] + ["", "Complete!"]
        _hist(st, f"install {' '.join(rest)}", "Install", new)
        for p in new:
            if p in ("httpd", "nginx", "postgresql-server", "mariadb-server", "sssd", "cockpit", "redis", "tomcat"):
                svc = {"postgresql-server": "postgresql", "mariadb-server": "mariadb"}.get(p, p)
                sess.state["services"][sess.host_key()].setdefault(svc, "inactive")
        return join(lines)
    if verb in ("remove", "rm", "erase", "autoremove"):
        if verb == "autoremove" and not rest:
            return "Dependencies resolved.\nNothing to do.\nComplete!"
        missing = [p for p in rest if p not in inst]
        if missing and len(missing) == len(rest):
            raise Fail(f"No match for argument: {missing[0]}\nNo packages marked for removal.\nDependencies resolved.\nNothing to do.\nComplete!", 0)
        rem = [p for p in rest if p in inst]
        prot = [x for x in rem if x in ("dnf", "rpm", "systemd", "glibc", "bash", "kernel", "sudo")]
        if prot:
            raise Fail("Error: \nProblem: The operation would result in removing the following protected packages: " + ", ".join(prot))
        if not o["y"] and not sess.interactive:
            return Result(f"Removing:\n" + join(f" {p}" for p in rem) + "\nIs this ok [y/N]: Operation aborted.", "", 1)
        for p in rem:
            inst.remove(p)
        _hist(st, f"remove {' '.join(rest)}", "Removed", rem)
        return join(["Dependencies resolved.", "Removing:"] + [f"  {_nevra(sess, p)}" for p in rem] + ["", "Removed:"] +
                    [f"  {_nevra(sess, p)}" for p in rem] + ["", "Complete!"])
    if verb in ("update", "upgrade", "up", "distro-sync"):
        ups = [(p, v) for p, v in updates if (not rest or p in rest) and (not o["security"] or p in ("kernel", "openssl", "sudo", "httpd", "openssh-server"))]
        if not ups:
            return sub_line + "Last metadata expiration check: 0:12:44 ago.\nDependencies resolved.\nNothing to do.\nComplete!"
        if not o["y"] and not sess.interactive:
            return Result(sub_line + join(f" {p:<34} x86_64 {v}" for p, v in ups) + "\nIs this ok [y/N]: Operation aborted.", "", 1)
        lines = [sub_line + "Dependencies resolved.", "Upgrading:"] + [f" {p:<34}{'x86_64':<14}{v:<30}{_repo_for(sess, p)}" for p, v in ups if p != "kernel"]
        if any(p == "kernel" for p, _ in ups):
            lines += ["Installing:", f" {'kernel':<34}{'x86_64':<14}{'5.14.0-503.15.1.el9_5' if osd.get('major') == 9 else '4.18.0-553.30.1.el8_10':<30}{_repo_for(sess, 'kernel')}"]
            st["kernel_pending"] = "5.14.0-503.15.1.el9_5.x86_64" if osd.get("major") == 9 else \
                ("5.15.0-301.163.5.2.el8uek.x86_64" if osd.get("oracle") else "4.18.0-553.30.1.el8_10.x86_64")
        st["upgraded"] = True
        _hist(st, "upgrade" + (" --security" if o["security"] else "") + (" " + " ".join(rest) if rest else ""), "Upgrade", [p for p, _ in ups])
        return join(lines + ["", "Transaction Summary", f"Upgrade  {len(ups)} Packages", "", "Running transaction", "Complete!"] +
                    (["(simulador: kernel nuevo instalado; 'needs-restarting -r' y reboot para usarlo)"] if st.get("kernel_pending") else []))
    if verb == "history":
        h = st["history"]
        if not rest or rest[0] == "list":
            rows = [[x["id"], ("dnf " + x["cmd"])[:38], x["date"], x["action"], x["altered"]] for x in reversed(h)]
            return table(["ID", "| Command line", "| Date and time", "| Action(s)", "| Altered"], rows, " ")
        if rest[0] == "info":
            tid = int(rest[1]) if len(rest) > 1 and rest[1].isdigit() else h[-1]["id"]
            x = next((x for x in h if x["id"] == tid), None)
            if not x:
                raise Fail(f"Error: Transaction ID \"{tid}\" not found.")
            return join([f"Transaction ID : {x['id']}", f"Begin time     : {x['date']}", "User           : root <root>", "Return-Code    : Success",
                         f"Command Line   : {x['cmd']}", "Packages Altered:"] + [f"    {x['action']:<10} {_nevra(sess, p)}" for p in x["pkgs"]])
        if rest[0] in ("undo", "rollback"):
            tid = int(rest[1]) if len(rest) > 1 and rest[1].lstrip("-").isdigit() else h[-1]["id"]
            x = next((x for x in h if x["id"] == tid), None)
            if not x:
                raise Fail(f"Error: Transaction ID \"{tid}\" not found.")
            if x["action"] == "Install":
                for p in x["pkgs"]:
                    if p in inst:
                        inst.remove(p)
                act = "Removed"
            elif x["action"] == "Removed":
                for p in x["pkgs"]:
                    if p not in inst:
                        inst.append(p)
                act = "Install"
            else:
                raise Fail(f"Error: An operation cannot be undone (transaction {tid}: {x['action']}; los paquetes antiguos ya no están en los repos)")
            _hist(st, f"history undo {tid}", act, x["pkgs"])
            return join(["Undoing transaction " + str(tid) + ", from " + x["date"]] + [f"    {x['action']} {_nevra(sess, p)}" for p in x["pkgs"]] + ["Complete!"])
        raise Fail(f"Error: Invalid history sub-command, use: list, info, undo, rollback, redo")
    if verb == "module":
        return _dnf_module(sess, rest, o, sub_line)
    if verb == "group":
        if not rest or rest[0] in ("list", "ls"):
            return join(["Available Environment Groups:", "   Server with GUI", "   Server", "   Minimal Install", "   Workstation", "   Custom Operating System",
                         "Installed Environment Groups:", "   Server", "Available Groups:", "   Container Management", "   Development Tools",
                         "   Headless Management", "   Network Servers", "   RPM Development Tools", "   Security Tools", "   System Tools"])
        if rest[0] == "install":
            return f"{sub_line}Dependencies resolved.\nInstalling Groups:\n {' '.join(rest[1:])}\nComplete!"
    if verb in ("needs-restarting",):
        return needs_restarting(sess, rest, stdin)
    raise Fail(f"No such command: {verb}. Please use /usr/bin/{prog} --help\nIt could be a {prog} plugin command, try: \"{prog} install 'dnf-command({verb})'\"")


def _repo_name(r):
    nice = {"baseos": "BaseOS", "appstream": "AppStream", "codeready": "CodeReady Linux Builder", "supplementary": "Supplementary",
            "ansible": "Ansible Automation Platform 2.4"}
    m = re.match(r"rhel-(\d+)-for-x86_64-(\w+)-rpms", r)
    if m:
        return f"Red Hat Enterprise Linux {m.group(1)} for x86_64 - {nice.get(m.group(2), m.group(2))} (RPMs)"
    if r.startswith("codeready"):
        return "Red Hat CodeReady Linux Builder for RHEL x86_64 (RPMs)"
    if r.startswith("ansible"):
        return "Red Hat Ansible Automation Platform 2.4 for RHEL x86_64 (RPMs)"
    if r.startswith("ol8_"):
        return "Oracle Linux 8 " + r[4:].replace("_", " ") + " (x86_64)"
    return r


def _hist(st, cmd, action, pkgs):
    nid = (st["history"][-1]["id"] + 1) if st["history"] else 1
    st["history"].append({"id": nid, "cmd": cmd, "date": now().strftime("%Y-%m-%d %H:%M"), "action": action, "altered": len(pkgs), "pkgs": list(pkgs)})


def _pending_updates(sess):
    st = hs(sess)
    if st.get("upgraded"):
        return []
    o = os_of(sess)
    inst = _installed(sess)
    cands = [("kernel", "5.14.0-503.15.1.el9_5" if o.get("major") == 9 else "4.18.0-553.30.1.el8_10"),
             ("openssl", "1:3.0.7-28.el9_5" if o.get("major") == 9 else "1:1.1.1k-14.el8_10"),
             ("sudo", "1.9.5p2-10.el9_5" if o.get("major") == 9 else "1.9.5p2-1.el8_9"),
             ("tzdata", "2026a-1.el9"), ("openssh-server", "8.7p1-43.el9" if o.get("major") == 9 else "8.0p1-25.el8_10"),
             ("httpd", "2.4.62-1.el9_5"), ("python3", "3.9.21-1.el9_5")]
    return [(p, v) for p, v in cands if p in inst or p == "tzdata"]


def _dnf_module(sess, rest, o, sub_line):
    st = hs(sess)
    osd = os_of(sess)
    streams = MODULE_STREAMS[osd["major"]]
    inst = _installed(sess)
    if not rest or rest[0] == "list":
        flt = rest[1] if len(rest) > 1 else None
        lines = [sub_line + "Last metadata expiration check: 0:12:44 ago.",
                 f"Red Hat Enterprise Linux {osd['major']} for x86_64 - AppStream (RPMs)" if not osd.get("oracle") else "Oracle Linux 8 Application Stream (x86_64)",
                 f"{'Name':<20}{'Stream':<16}{'Profiles':<36}Summary"]
        for m, ss in streams.items():
            if flt and flt != m:
                continue
            for s in ss:
                tags = []
                if MODULE_DEFAULT[osd["major"]].get(m) == s:
                    tags.append("d")
                if st["modules"].get(m) == s:
                    tags.append("e")
                    if m == "postgresql" and "postgresql-server" in inst:
                        tags.append("i")
                tag = f" [{','.join(tags)}]" if tags else ""
                prof = {"postgresql": "client, server [d]", "nodejs": "common [d], development, minimal, s2i", "php": "common [d], devel, minimal",
                        "nginx": "common [d]", "container-tools": "common [d]", "ruby": "common [d]", "redis": "common [d]", "mariadb": "client, galera, server [d]"}[m]
                lines.append(f"{m:<20}{s + tag:<16}{prof:<36}{m.capitalize()} module")
        lines.append("\nHint: [d]efault, [e]nabled, [x]disabled, [i]nstalled")
        return join(lines)
    act = rest[0]
    spec = rest[1] if len(rest) > 1 else ""
    m, _, s = spec.partition(":")
    s = s.split("/")[0]
    if m and m not in streams:
        raise Fail(f"Unable to resolve argument {spec}\nError: Problems in request:\nmissing groups or modules: {spec}")
    if act == "enable":
        if not s:
            s = MODULE_DEFAULT[osd["major"]].get(m)
        if s not in streams[m] and s != MODULE_DEFAULT[osd["major"]].get(m):
            raise Fail(f"Error: Problems in request:\nmissing groups or modules: {spec}")
        cur = st["modules"].get(m)
        if cur and cur != s:
            raise Fail("Dependencies resolved.\nThe operation would result in switching of module '" + m + f"' stream '{cur}' to stream '{s}'\n"
                       "Error: It is not possible to switch enabled streams of a module unless explicitly enabled via configuration option module_stream_switch.\n"
                       f"It is recommended to rather remove all installed content from the module, and reset the module using 'dnf module reset {m}' command. "
                       "After you reset the module, you can install the other stream.")
        st["modules"][m] = s
        return join([sub_line + "Dependencies resolved.", "=" * 80, f" {'Package':<20}{'Architecture':<14}{'Version':<20}Repository", "=" * 80,
                     "Enabling module streams:", f" {m:<34}{s}", "", "Transaction Summary", "=" * 80, "", "Complete!"])
    if act == "reset":
        st["modules"][m] = None
        return join([sub_line + "Dependencies resolved.", "Resetting modules:", f" {m}", "", "Complete!"])
    if act == "disable":
        st["modules"][m] = None
        return join([sub_line + "Dependencies resolved.", "Disabling modules:", f" {m}", "", "Complete!"])
    if act == "install":
        if not s:
            s = st["modules"].get(m) or MODULE_DEFAULT[osd["major"]].get(m)
        cur = st["modules"].get(m)
        if cur and cur != s:
            return _dnf_module(sess, ["enable", f"{m}:{s}"], o, sub_line)
        st["modules"][m] = s
        pkgs = {"postgresql": ["postgresql-server", "postgresql"], "nodejs": ["nodejs"], "php": ["php"], "nginx": ["nginx"],
                "redis": ["redis"], "mariadb": ["mariadb-server"], "ruby": [], "container-tools": ["podman", "buildah", "skopeo"]}[m]
        for p in pkgs:
            if p not in inst:
                inst.append(p)
        _hist(st, f"module install {spec}", "Install", pkgs)
        return join([sub_line + "Dependencies resolved.", "Installing group/module packages:"] +
                     [f" {p:<34}x86_64  {_pkg_version(sess, p)}.module+{osd.get('dist', 'el9')}" for p in pkgs] +
                     ["Installing module profiles:", f" {m}/{'server' if m in ('postgresql', 'mariadb') else 'common'}", "Enabling module streams:",
                      f" {m:<34}{s}", "", "Complete!"])
    if act == "info":
        s = s or st["modules"].get(m) or MODULE_DEFAULT[osd["major"]].get(m)
        return join([f"Name             : {m}", f"Stream           : {s}{' [e]' if st['modules'].get(m) == s else ''}", f"Version          : {osd['major']}0{random.randint(10, 99)}0020240101",
                     "Context          : 9b9ad42b", "Architecture     : x86_64", f"Profiles         : server [d], client", f"Repo             : {_repo_for(sess, 'nodejs')}",
                     f"Summary          : {m} module"])
    raise Fail(f"Error: unknown module subcommand '{act}'")


@soft_command("needs-restarting", help="Indica si hace falta reiniciar tras actualizar (RHEL)", area=A_ADV, usage="needs-restarting -r | needs-restarting -s")
def needs_restarting(sess, args, stdin):
    need_family(sess, "needs-restarting", ("rhel",))
    st = hs(sess)
    if "-r" in args or "--reboothint" in args:
        if st.get("kernel_pending"):
            return Result("Core libraries or services have been updated since boot-up:\n  * kernel\n\nReboot is required to fully utilize these updates.\n"
                          "More information: https://access.redhat.com/solutions/27943", "", 1)
        return "No core libraries or services have been updated since boot-up.\nReboot should not be necessary."
    if "-s" in args or "--services" in args:
        return "sshd.service\nchronyd.service" if st.get("upgraded") else ""
    return ""


@soft_command("grubby", help="Kernels de arranque (GRUB2/BLS)", area=A_ADV, usage="grubby --default-kernel | grubby --info=ALL | grubby --set-default /boot/vmlinuz-X")
def grubby(sess, args, stdin):
    need_family(sess, "grubby", ("rhel",))
    st = hs(sess)
    o = os_of(sess)
    kerns = [st.get("kernel_pending")] if st.get("kernel_pending") else []
    kerns += [st.get("kernel_running") or o["kernel"]]
    if "--default-kernel" in args:
        return f"/boot/vmlinuz-{kerns[0]}"
    if "--default-index" in args:
        return "0"
    if any(a.startswith("--info") for a in args):
        out = []
        for i, k in enumerate(kerns):
            out += [f"index={i}", f"kernel=\"/boot/vmlinuz-{k}\"", f"args=\"ro crashkernel=1G-4G:192M,4G-64G:256M,64G-:512M resume=/dev/mapper/{_root_vg(st)}-swap rd.lvm.lv={_root_vg(st)}/root rd.lvm.lv={_root_vg(st)}/swap\"",
                    f"root=\"/dev/mapper/{_root_vg(st)}-root\"", f"initrd=\"/boot/initramfs-{k}.img\"", f"title=\"{o['pretty']} ({k})\"", f"id=\"{sha(k, 32)}-{k}\""]
        return join(out)
    if any(a.startswith("--set-default") for a in args) or "--update-kernel" in " ".join(args):
        need_root(sess, "grubby: permission denied")
        return f"The default is /boot/loader/entries/{sha(kerns[-1], 32)}-{kerns[-1]}.conf with index 0 and kernel /boot/vmlinuz-{kerns[-1]}"
    raise Fail("usage: grubby [--default-kernel|--info=ALL|--set-default=KERNEL|--update-kernel=ALL --args=ARGS]")


def _root_vg(st):
    for k in st["sto"]["lvs"]:
        if k.endswith("/root"):
            return k.split("/")[0]
    return "rhel"


@_wrap("rpm")
def _rpm_wrap(sess, args, stdin, orig):
    if not _is_server(sess) or family(sess) == "debian":
        if _is_server(sess):
            not_found(sess, "rpm", "usa dpkg -l / apt")
        return orig(sess, args, stdin)
    inst = _installed(sess)
    if not args:
        raise Fail("rpm: no operation specified")
    a0 = args[0]
    if a0 in ("-qa", "-aq") or (a0 == "-q" and "-a" in args):
        flt = next((x for x in args[1:] if not x.startswith("-")), None)
        return join(_nevra(sess, p) for p in sorted(inst) if not flt or re.search(flt.replace("*", ".*"), p))
    if a0 in ("-q", "-qi", "-ql", "-qc", "-qd", "-qR", "--query"):
        pkgs = [x for x in args[1:] if not x.startswith("-")]
        out, rc = [], 0
        for p in pkgs:
            if p not in inst:
                out.append(f"package {p} is not installed")
                rc = 1
            elif a0 == "-qi" or "-i" in args:
                v = _pkg_version(sess, p)
                out += [f"Name        : {p}", f"Version     : {v.split('-')[0]}", f"Release     : {v.split('-')[-1]}.{os_of(sess).get('dist', '')}",
                        "Architecture: x86_64", f"Install Date: {now().strftime('%a %d %b %Y %I:%M:%S %p')} UTC", "Group       : Unspecified",
                        f"Summary     : {RPM_CATALOG.get(p, ('', '', p))[2]}"]
            elif a0 in ("-ql", "-qc"):
                files = RPM_CATALOG.get(p, ("", "", "", []))[3] or [f"/usr/share/doc/{p}/README"]
                if a0 == "-qc":
                    files = [f"/etc/{p}/{p}.conf"]
                out += files
            else:
                out.append(_nevra(sess, p))
        return Result(join(out), "", rc)
    if a0 == "-qf":
        f = args[1] if len(args) > 1 else ""
        p = PROVIDES.get(f) or ("bash" if f in ("/bin/bash", "/usr/bin/bash") else "setup" if f.startswith("/etc/") and f in ("/etc/passwd", "/etc/hosts") else None)
        if not p:
            raise Fail(f"file {f} is not owned by any package")
        return _nevra(sess, p)
    if a0 in ("-V", "-Va"):
        return "S.5....T.  c /etc/ssh/sshd_config" if a0 == "-Va" else ""
    if a0 in ("--import",):
        need_root(sess, "error: --import requires root")
        return ""
    if a0 in ("-ivh", "-Uvh", "-i", "-U", "-e"):
        need_root(sess, "error: can't create transaction lock on /var/lib/rpm/.rpm.lock (Permission denied)")
        return "Verifying...                          ################################# [100%]\nPreparing...                          ################################# [100%]"
    raise Fail(f"rpm: unknown option {a0}")


@_wrap("dpkg")
def _dpkg_wrap(sess, args, stdin, orig):
    if _is_server(sess) and family(sess) != "debian":
        not_found(sess, "dpkg", "usa rpm -qa")
    return orig(sess, args, stdin)


for _an in ("apt", "apt-get"):
    @_wrap(_an)
    def _apt_wrap(sess, args, stdin, orig, _an=_an):
        if _is_server(sess):
            if family(sess) != "debian":
                not_found(sess, "apt", "usa dnf (RHEL/OL) o zypper (SUSE)")
            r = orig(sess, args, stdin)
            if isinstance(r, str):
                return r.replace("http://azure.archive.ubuntu.com/ubuntu jammy", "http://deb.debian.org/debian bookworm").replace("/jammy", "/bookworm")
            return r
        return orig(sess, args, stdin)


# ---------------------------------------------------------------- zypper / SUSEConnect
ZYPPER_EXTRA = ["apache2", "postgresql16-server", "saptune", "sapconf", "open-iscsi", "multipath-tools", "yast2", "supportutils", "nfs-client"]


@soft_command("zypper", help="Gestor de paquetes de SUSE (SLES/openSUSE)", area=A_ADV,
              usage="zypper ref | zypper lr | zypper se apache2 | zypper in -y apache2 | zypper lp | zypper patch | zypper up")
def zypper(sess, args, stdin):
    need_family(sess, "zypper", ("suse",), "usa dnf (RHEL/OL) o apt (Debian)")
    flags = {a for a in args if a.startswith("-")}
    pos = [a for a in args if not a.startswith("-")]
    st = hs(sess)
    inst = _installed(sess)
    if not pos:
        raise Fail("  Usage:\n\tzypper [--global-options] <command> [--command-options] [arguments]\n\n  Repository Management: repos, lr, addrepo, ar, refresh, ref\n"
                   "  Software Management: install, in, remove, rm, update, up, patch, dist-upgrade, dup\n  Querying: search, se, info, list-updates, lu, list-patches, lp")
    verb, rest = pos[0], pos[1:]
    if verb in ("in", "install", "rm", "remove", "up", "update", "patch", "dup", "dist-upgrade", "ref", "refresh", "ar", "addrepo"):
        need_root(sess, "Root privileges are required to run this command.")
    if not st["suse"]["registered"] and verb not in ("lr", "repos", "se", "search", "info"):
        raise Fail("Warning: No repositories defined. Operating only with the installed resolvables. Nothing can be installed.\n(regístralo con SUSEConnect -r <código>)")
    if verb in ("lr", "repos"):
        rows = [[i, r, r.replace("-", " "), "Yes" if en else "No", "(r ) Yes", "Yes"] for i, (r, en) in enumerate(st["repos"].items(), 1)]
        return table(["#", "| Alias", "| Name", "| Enabled", "| GPG Check", "| Refresh"], rows, " ")
    if verb in ("ref", "refresh"):
        return join([f"Retrieving repository '{r}' metadata ...[done]\nBuilding repository '{r}' cache ....[done]" for r, en in st["repos"].items() if en] +
                    ["All repositories have been refreshed."])
    names = sorted(set(SUSE_NAMES.get(p, p) for p in RPM_CATALOG if p not in ("dnf", "httpd")) | set(ZYPPER_EXTRA))
    if verb in ("se", "search"):
        term = rest[0] if rest else ""
        hits = [n for n in names if term in n]
        if "-i" in flags or "--installed-only" in flags:
            hits = [n for n in hits if n in inst]
        if not hits:
            return Result("Loading repository data...\nReading installed packages...\nNo matching items found.", "", 104)
        return "Loading repository data...\nReading installed packages...\n\n" + table(["S", "| Name", "| Summary", "| Type"],
                                                                                    [["i" if n in inst else "", "| " + n, "| " + n.replace("-", " "), "| package"] for n in hits], " ")
    if verb == "info":
        p = rest[0] if rest else ""
        if p not in names and p not in inst:
            return f"package '{p}' not found."
        return join(["Information for package " + p + ":", "-" * 30, "Repository     : SLE-Module-Server-Applications15-SP5-Updates",
                     f"Name           : {p}", f"Version        : {_pkg_version(sess, p)}.150500.3.1", "Arch           : x86_64",
                     f"Installed      : {'Yes' if p in inst else 'No'}", "Status         : up-to-date", f"Summary        : {p}"])
    if verb in ("in", "install"):
        new = []
        for p in rest:
            if p not in names:
                raise Fail(f"Loading repository data...\nReading installed packages...\n'{p}' not found in package names. Trying capabilities.\n"
                           f"No provider of '{p}' found.", 104)
            if p not in inst:
                new.append(p)
        if not new:
            return "Loading repository data...\nReading installed packages...\n" + join(f"'{p}' is already installed." for p in rest) + "Nothing to do."
        if "-y" not in flags and "--non-interactive" not in flags and "-n" not in flags and not sess.interactive:
            return Result(f"The following {len(new)} NEW packages are going to be installed:\n  {' '.join(new)}\nContinue? [y/n/v/...? shows all options] (y): n", "", 1)
        inst.extend(new)
        return join(["Loading repository data...", "Reading installed packages...", "Resolving package dependencies...", "",
                     f"The following {len(new)} NEW package{'s are' if len(new) > 1 else ' is'} going to be installed:", "  " + " ".join(new), "",
                     f"{len(new)} new package{'s' if len(new) > 1 else ''} to install."] +
                    [f"({i}/{len(new)}) Installing: {p}-{_pkg_version(sess, p)}.150500.3.1.x86_64 ....................[done]" for i, p in enumerate(new, 1)])
    if verb in ("rm", "remove"):
        rem = [p for p in rest if p in inst]
        for p in rem:
            inst.remove(p)
        if not rem:
            return "Loading repository data...\nReading installed packages...\n'" + (rest[0] if rest else "") + "' not found in package names.\nNothing to do."
        return join(["Reading installed packages...", "Resolving package dependencies...", "",
                     f"The following {len(rem)} package{'s are' if len(rem) > 1 else ' is'} going to be REMOVED:", "  " + " ".join(rem)] +
                    [f"({i}/{len(rem)}) Removing {p} ...[done]" for i, p in enumerate(rem, 1)])
    patches = [] if st.get("upgraded") else [("SUSE-SLE-Module-Basesystem-15-SP5-2026-4123", "security", "important", "Security update for the Linux Kernel"),
                                             ("SUSE-SLE-Module-Basesystem-15-SP5-2026-4011", "security", "moderate", "Security update for openssl-3"),
                                             ("SUSE-SLE-Module-Basesystem-15-SP5-2026-3990", "recommended", "low", "Recommended update for systemd")]
    if verb in ("lp", "list-patches"):
        if not patches:
            return "Loading repository data...\nReading installed packages...\nNo updates found."
        return "Loading repository data...\nReading installed packages...\n" + table(
            ["Repository", "| Name", "| Category", "| Severity", "| Interactive", "| Status", "| Summary"],
            [["SLE-Module-Basesystem15-SP5-Updates", "| " + n, "| " + c, "| " + s, "| reboot" if "Kernel" in d else "| ---", "| needed", "| " + d] for n, c, s, d in patches], " ") + \
            f"\nFound {len(patches)} applicable patches:\n{len(patches)} patches needed ({sum(1 for p in patches if p[1] == 'security')} security patches)"
    if verb in ("lu", "list-updates"):
        if not patches:
            return "Loading repository data...\nReading installed packages...\nNo updates found."
        return "Loading repository data...\nReading installed packages...\n" + table(["S", "| Repository", "| Name", "| Current Version", "| Available Version", "| Arch"],
                                                                                    [["v", "| SLE-Module-Basesystem15-SP5-Updates", "| kernel-default", "| 5.14.21-150500.55.39.1", "| 5.14.21-150500.55.94.1", "| x86_64"],
                                                                                     ["v", "| SLE-Module-Basesystem15-SP5-Updates", "| libopenssl3", "| 3.0.8-150500.5.20.1", "| 3.0.8-150500.5.45.1", "| x86_64"]], " ")
    if verb in ("patch", "up", "update", "dup", "dist-upgrade"):
        if not patches:
            return "Loading repository data...\nReading installed packages...\nNothing to do."
        if "-y" not in flags and "--non-interactive" not in flags and "-n" not in flags and not sess.interactive:
            return Result("Continue? [y/n/v/...? shows all options] (y): n", "", 1)
        st["upgraded"] = True
        st["kernel_pending"] = "5.14.21-150500.55.94-default"
        return join(["Loading repository data...", "Reading installed packages...", "Resolving package dependencies...", "",
                     f"The following {len(patches)} NEW patches are going to be installed:", "  " + " ".join(p[0] for p in patches), "",
                     "The following 2 packages are going to be upgraded:", "  kernel-default libopenssl3", "",
                     "Warning: One of the installed patches requires a reboot of your machine. Reboot as soon as possible.",
                     "There are running programs which still use files and libraries deleted or updated by recent upgrades. "
                     "They should be restarted to benefit from the latest updates. Run 'zypper ps -s' to list these programs."])
    if verb == "ps":
        return "The following running processes use deleted files:\n\nPID | PPID | UID | User | Command | Service\n----+------+-----+------+---------+--------\n812 | 1    | 0   | root | sshd    | sshd" if st.get("upgraded") else "No processes using deleted files found."
    if verb in ("ar", "addrepo"):
        alias = rest[-1] if rest else "repo"
        st["repos"][alias] = True
        return f"Adding repository '{alias}' ...[done]\nRepository '{alias}' successfully added"
    raise Fail(f"Unknown command '{verb}'", 1)


@soft_command("SUSEConnect", help="Registro de SLES en SUSE Customer Center (SCC)", area=A_ADV,
              usage="SUSEConnect -s | SUSEConnect --list-extensions | SUSEConnect -p sle-module-web-scripting/15.5/x86_64 | SUSEConnect -r CODE")
def suseconnect(sess, args, stdin):
    need_family(sess, "SUSEConnect", ("suse",))
    st = hs(sess)
    s = st["suse"]
    if "-s" in args or "--status" in args:
        return ('[{"identifier":"SLES","version":"15.5","arch":"x86_64","status":"' + ("Registered" if s["registered"] else "Not Registered") +
                '","regcode":"****","starts_at":"2026-01-01 00:00:00 UTC","expires_at":"2027-12-31 00:00:00 UTC","subscription_status":"ACTIVE","type":"full"}]')
    if "--status-text" in args:
        return join(["Installed Products:", "------------------------------------------", "", "  SUSE Linux Enterprise Server for SAP Applications 15 SP5",
                     "  (SLES_SAP/15.5/x86_64)", "", f"  {'Registered' if s['registered'] else 'Not Registered'}", ""] +
                    [f"  {m} 15 SP5\n  ({m}/15.5/x86_64)\n\n  Registered\n" for m in s["modules"]])
    if "--list-extensions" in args or "-l" in args:
        avail = ["sle-module-basesystem", "sle-module-server-applications", "sle-module-sap-applications", "sle-module-web-scripting",
                 "sle-module-containers", "sle-module-public-cloud", "sle-module-python3", "PackageHub"]
        lines = ["AVAILABLE EXTENSIONS AND MODULES", ""]
        for m in avail:
            act = m in s["modules"]
            lines += [f"    {m.replace('-', ' ').title()} 15 SP5 x86_64{' (Activated)' if act else ''}",
                      f"    {'Deactivate' if act else 'Activate'} with: SUSEConnect {'-d ' if act else ''}-p {m}/15.5/x86_64", ""]
        return join(lines)
    if "-p" in args or "--product" in args:
        need_root(sess, "Root privileges are required to register products.")
        i = args.index("-p") if "-p" in args else args.index("--product")
        prod = args[i + 1].split("/")[0] if i + 1 < len(args) else ""
        if "-d" in args or "--de-register" in args:
            if prod in s["modules"]:
                s["modules"].remove(prod)
            return f"Deregistering system from registration proxy https://scc.suse.com\n\nDeactivating {prod} 15.5 x86_64 ...\n-> Removing service from system ...\n-> Removing release package ..."
        if prod not in s["modules"]:
            s["modules"].append(prod)
            key = prod.replace("sle-module-", "").replace("-", " ").title().replace(" ", "-")
            st["repos"][f"SLE-Module-{key}15-SP5-Pool"] = True
            st["repos"][f"SLE-Module-{key}15-SP5-Updates"] = True
        return f"Registering system to SUSE Customer Center\n\nUpdating system details on https://scc.suse.com ...\n\nActivating {prod} 15.5 x86_64 ...\n-> Adding service to system ...\n-> Installing release package ...\n\nSuccessfully registered system"
    if "-r" in args or "--regcode" in args:
        need_root(sess, "Root privileges are required to register products.")
        s["registered"] = True
        return "Registering system to SUSE Customer Center\n\nAnnouncing system to https://scc.suse.com ...\n\nActivating SLES_SAP 15.5 x86_64 ...\n-> Adding service to system ...\n\nSuccessfully registered system"
    if "-d" in args or "--de-register" in args:
        need_root(sess, "Root privileges are required.")
        s["registered"] = False
        return "Deregistering system from SUSE Customer Center\n\nSuccessfully deregistered system"
    raise Fail("Usage: SUSEConnect [options]\n  -p, --product, -r, --regcode, -d, --de-register, -s, --status, --status-text, -l, --list-extensions")


# ---------------------------------------------------------------- subscription-manager
@soft_command("subscription-manager", help="Registro y repositorios de Red Hat (RHSM)", area=A_ADV,
              usage="subscription-manager status | register --org ORG --activationkey KEY | repos --list-enabled | repos --enable=REPO | identity")
def subscription_manager(sess, args, stdin):
    need_family(sess, "subscription-manager", ("rhel",))
    if os_of(sess).get("oracle"):
        not_found(sess, "subscription-manager", "Oracle Linux usa ULN/yum.oracle.com (dnf repolist)")
    st = hs(sess)
    sub = st["sub"]
    o = os_of(sess)
    if not args:
        raise Fail("Usage: subscription-manager MODULE-NAME [MODULE-OPTIONS] [--help]\n\nPrimary Modules:\n\n  attach  list  refresh  register  release  remove  repos  status  unregister  identity  syspurpose")
    verb = args[0]
    pos, opt, _ = parse_flags(args[1:], values={"org": ["--org"], "key": ["--activationkey"], "user": ["--username"], "pw": ["--password"],
                                                "enable": ["--enable"], "disable": ["--disable"], "set": ["--set"]},
                              bools={"list": ["--list"], "enabled": ["--list-enabled"], "disabled": ["--list-disabled"], "auto": ["--auto"],
                                     "available": ["--available"], "consumed": ["--consumed"], "installed": ["--installed"], "force": ["--force"],
                                     "show": ["--show"], "unset": ["--unset"]},
                              multi={"enable_m": []}, allow_unknown=True, cmd="subscription-manager")
    if verb in ("register", "unregister", "attach", "repos", "refresh", "release", "remove") and (opt["enable"] or opt["disable"] or verb not in ("repos", "release") or opt["set"]):
        need_root(sess, "Error: this command requires root access to execute")
    if verb == "status":
        if not sub["registered"]:
            return Result("+-------------------------------------------+\n   System Status Details\n+-------------------------------------------+\n"
                          "Overall Status: Unknown\n\nSystem Purpose Status: Unknown\n", "", 1)
        return ("+-------------------------------------------+\n   System Status Details\n+-------------------------------------------+\n"
                "Overall Status: Disabled\nContent Access Mode is set to Simple Content Access. This host has access to content, regardless of subscription status.\n\n"
                "System Purpose Status: Disabled")
    if verb == "identity":
        if not sub["registered"]:
            raise Fail("This system is not yet registered. Try 'subscription-manager register --help' for more information.", 1)
        return f"system identity: {_uuid(st['name'] + 'rhsm')}\nname: {st['name']}\norg name: {sub['org']}\norg ID: {sub['org']}"
    if verb == "register":
        if sub["registered"] and not opt["force"]:
            raise Fail("This system is already registered. Use --force to override", 64)
        if opt["key"] and not opt["org"]:
            raise Fail("Error: Must provide --org with activation keys.", 64)
        if not opt["key"] and not opt["user"]:
            raise Fail("Error: (simulador) usa --org lab-org-7319 --activationkey rhel-lab  o  --username USUARIO --password CLAVE", 64)
        if opt["key"] and opt["key"] != "rhel-lab":
            raise Fail(f"None of the activation keys specified exist for this org.", 70)
        sub["registered"] = True
        sub["org"] = opt["org"] or sub["org"]
        for r in list(st["repos"]):
            if "baseos" in r or "appstream" in r:
                st["repos"][r] = True
        return (f"Registering to: subscription.rhsm.redhat.com:443/subscription\nThe system has been registered with ID: {_uuid(st['name'] + 'rhsm')}\n"
                f"The registered system name is: {st['name']}")
    if verb == "unregister":
        if not sub["registered"]:
            raise Fail("This system is currently not registered.", 1)
        sub["registered"] = False
        return "Unregistering from: subscription.rhsm.redhat.com:443/subscription\nSystem has been unregistered."
    if not sub["registered"] and verb in ("repos", "attach", "list", "refresh", "release"):
        raise Fail("This system has no repositories available through subscriptions." if verb == "repos" else
                   "This system is not yet registered. Try 'subscription-manager register --help' for more information.", 1)
    if verb == "repos":
        changes = []
        for flag, val in (("--enable", True), ("--disable", False)):
            for i, a in enumerate(args):
                tgt = None
                if a == flag and i + 1 < len(args):
                    tgt = args[i + 1]
                elif a.startswith(flag + "="):
                    tgt = a.split("=", 1)[1]
                if tgt:
                    m = [r for r in st["repos"] if re.fullmatch(tgt.replace("*", ".*"), r)]
                    if not m:
                        raise Fail(f"Error: '{tgt}' does not match a valid repository ID. Use \"subscription-manager repos --list\" to see valid repositories.", 1)
                    for r in m:
                        st["repos"][r] = val
                        changes.append(f"Repository '{r}' is {'enabled' if val else 'disabled'} for this system.")
        if changes:
            return join(changes)
        mode = "enabled" if opt["enabled"] else "disabled" if opt["disabled"] else "all"
        out = ["+----------------------------------------------------------+", f"    {'Available Repositories in /etc/yum.repos.d/redhat.repo'}",
               "+----------------------------------------------------------+"]
        for r, en in st["repos"].items():
            if mode == "all" or (mode == "enabled") == en:
                out += [f"Repo ID:   {r}", f"Repo Name: {_repo_name(r)}", f"Repo URL:  https://cdn.redhat.com/content/dist/rhel{o['major']}/$releasever/x86_64/{r}/os",
                        f"Enabled:   {1 if en else 0}", ""]
        return join(out)
    if verb == "list":
        if opt["installed"] or not (opt["available"] or opt["consumed"]):
            return join(["+-------------------------------------------+", "    Installed Product Status", "+-------------------------------------------+",
                         f"Product Name:   Red Hat Enterprise Linux for x86_64", f"Product ID:     479", f"Version:        {o['version_id']}", "Arch:           x86_64",
                         "Status:         Subscribed" if sub["sca"] else "Status:         Not Subscribed"])
        return "No consumed subscription pools were found. (Simple Content Access: no hace falta 'attach')" if opt["consumed"] else \
            "Simple Content Access mode is enabled: subscriptions are not required to access content."
    if verb == "attach":
        return "Ignoring the request to auto-attach. Attaching subscriptions is disabled for organization \"" + sub["org"] + "\" because Simple Content Access (SCA) is enabled."
    if verb == "refresh":
        return "All local data refreshed"
    if verb == "release":
        if opt["show"] or len(args) == 1:
            return f"Release: {st.get('release') or 'not set'}"
        if opt["set"]:
            st["release"] = opt["set"]
            return f"Release set to: {opt['set']}"
        if opt["unset"]:
            st["release"] = None
            return "Release preference has been unset"
    if verb == "syspurpose":
        return "{\n  \"role\": \"Red Hat Enterprise Linux Server\",\n  \"service_level_agreement\": \"Premium\",\n  \"usage\": \"Production\"\n}"
    raise Fail(f"Error: no such command: {verb}")


# ====================================================================== SELinux
SE_PORTS = {
    "http_port_t": ("tcp", [80, 81, 443, 488, 8008, 8009, 8443, 9000]),
    "http_cache_port_t": ("tcp", [8080, 8118, 8123, 10001, 10002, 10003, 10004, 10005, 10006, 10007, 10008, 10009, 10010]),
    "ssh_port_t": ("tcp", [22]),
    "postgresql_port_t": ("tcp", [5432, 9898]),
    "mysqld_port_t": ("tcp", [1186, 3306, 63132, 63133, 63134, 63135, 63136, 63137, 63138, 63139, 63140, 63141, 63142, 63143, 63144, 63145, 63146, 63147, 63148, 63149, 63150, 63151, 63152, 63153, 63154, 63155, 63156, 63157, 63158, 63159, 63160, 63161, 63162, 63163, 63164]),
    "jboss_management_port_t": ("tcp", [4447, 4712, 7600, 9123, 9990, 9999, 18001]),
    "oracle_port_t": ("tcp", [1521, 2483, 2484]),
    "syslogd_port_t": ("udp", [514, 601, 20514]),
}
SE_BOOLS = {"httpd_can_network_connect": False, "httpd_can_network_connect_db": False, "httpd_enable_homedirs": False,
            "httpd_use_nfs": False, "httpd_read_user_content": False, "samba_export_all_rw": False, "nis_enabled": False,
            "ssh_sysadm_login": False, "use_nfs_home_dirs": False, "virt_use_nfs": False, "container_manage_cgroup": False,
            "selinuxuser_execmod": True, "domain_can_mmap_files": False, "daemons_enable_cluster_mode": False}
SE_DEFAULT_FC = [("/var/www(/.*)?", "httpd_sys_content_t"), ("/srv/([^/]*/)?www(/.*)?", "httpd_sys_content_t"),
                 ("/var/lib/pgsql(/.*)?", "postgresql_db_t"), ("/var/log(/.*)?", "var_log_t"), ("/etc(/.*)?", "etc_t"),
                 ("/home/[^/]+(/.*)?", "user_home_t"), ("/root(/.*)?", "admin_home_t"), ("/tmp(/.*)?", "tmp_t"),
                 ("/srv(/.*)?", "var_t"), ("/u0[0-9](/.*)?", "default_t"), ("/opt(/.*)?", "usr_t"), ("/var/lib(/.*)?", "var_lib_t")]


def _se(sess, cmd):
    need_family(sess, cmd, ("rhel",), "este sistema usa AppArmor: aa-status; SELinux está en rhel9-app01, rhel8-db01 y ol8-ora01")
    st = hs(sess)
    return st["selinux"]


def _fc_type(se, path):
    for pat, t in list(reversed(se["fcontext"])) + SE_DEFAULT_FC:
        try:
            if re.fullmatch(pat, path):
                return t
        except re.error:
            continue
    return "default_t"


def _label(se, path):
    return se["labels"].get(path) or _fc_type(se, path)


@soft_command("sestatus", help="Estado de SELinux", area=A_SEC, usage="sestatus [-b]")
def sestatus(sess, args, stdin):
    se = _se(sess, "sestatus")
    cfg = sess.vfs.read("/etc/selinux/config") if sess.vfs.exists("/etc/selinux/config") else ""
    m = re.search(r"^SELINUX=(\w+)", cfg, re.M)
    lines = ["SELinux status:                 enabled", "SELinuxfs mount:                /sys/fs/selinux", "SELinux root directory:         /etc/selinux",
             "Loaded policy name:             targeted", f"Current mode:                   {se['mode']}",
             f"Mode from config file:          {m.group(1) if m else 'enforcing'}", "Policy MLS status:              enabled",
             "Policy deny_unknown status:     allowed", "Memory protection checking:     actual (secure)", "Max kernel policy version:      33"]
    if "-b" in args:
        lines += ["", "Policy booleans:"] + [f"{k:<40}{'on' if v else 'off'}" for k, v in sorted({**SE_BOOLS, **se["booleans"]}.items())]
    return join(lines)


@soft_command("getenforce", help="Modo actual de SELinux", area=A_SEC)
def getenforce(sess, args, stdin):
    return _se(sess, "getenforce")["mode"].capitalize()


@soft_command("setenforce", help="Cambia el modo de SELinux en caliente (no persiste)", area=A_SEC, usage="setenforce 0|1|Permissive|Enforcing")
def setenforce(sess, args, stdin):
    se = _se(sess, "setenforce")
    if not args:
        raise Fail("usage:  setenforce [ Enforcing | Permissive | 1 | 0 ]")
    need_root(sess, "setenforce: setenforce() failed")
    v = args[0].lower()
    se["mode"] = "enforcing" if v in ("1", "enforcing") else "permissive" if v in ("0", "permissive") else None
    if not se["mode"]:
        se["mode"] = "enforcing"
        raise Fail("usage:  setenforce [ Enforcing | Permissive | 1 | 0 ]")
    return ""


@soft_command("semanage", help="Política SELinux: puertos, contextos de ficheros, booleanos", area=A_SEC,
              usage="semanage port -l | semanage port -a -t http_port_t -p tcp 8081 | semanage fcontext -a -t httpd_sys_content_t '/srv/web(/.*)?' | semanage boolean -l")
def semanage(sess, args, stdin):
    se = _se(sess, "semanage")
    if not args:
        raise Fail("usage: semanage [-h] {import,export,login,user,port,ibpkey,ibendport,interface,module,node,fcontext,boolean,permissive,dontaudit} ...")
    obj = args[0]
    pos, o, _ = parse_flags(args[1:], values={"t": ["-t", "--type"], "p": ["-p", "--proto"], "f": ["-f", "--ftype"]},
                            bools={"l": ["-l", "--list"], "a": ["-a", "--add"], "d": ["-d", "--delete"], "m": ["-m", "--modify"],
                                   "C": ["-C", "--locallist"], "n": ["-n", "--noheading"], "on": ["--on", "-1"], "off": ["--off", "-0"]},
                            cmd="semanage")
    if (o["a"] or o["d"] or o["m"]) and not _sys.is_root(sess):
        raise Fail("ValueError: SELinux policy is not managed or store cannot be accessed.")
    if obj == "port":
        if o["l"]:
            rows = {}
            for t, (proto, ports) in SE_PORTS.items():
                rows.setdefault((t, proto), list(ports))
            for p, t in se["ports"].items():
                rows.setdefault((t, "tcp"), [])
                rows[(t, "tcp")].insert(0, int(p))
            if o["C"]:
                rows = {(t, "tcp"): [int(p)] for p, t in se["ports"].items()}
            hdr = [] if o["n"] else [f"{'SELinux Port Type':<30}{'Proto':<8}Port Number", ""]
            return join(hdr + [f"{t:<30}{proto:<8}{', '.join(str(x) for x in ports)}" for (t, proto), ports in sorted(rows.items())])
        if not pos:
            raise Fail("ValueError: Port is required")
        port = pos[0]
        if o["a"] or o["m"]:
            if not o["t"] or not o["p"]:
                raise Fail("ValueError: SELinux Type is required" if not o["t"] else "ValueError: Protocol udp or tcp is required")
            if o["t"] not in SE_PORTS and not o["t"].endswith("_port_t"):
                raise Fail(f"ValueError: Type {o['t']} is invalid, must be a port type")
            for t, (_, ports) in SE_PORTS.items():
                if int(port) in ports and o["a"] and t != o["t"]:
                    raise Fail(f"ValueError: Port tcp/{port} already defined (usa -m para modificarlo)")
            if o["a"] and port in se["ports"]:
                raise Fail(f"ValueError: Port {o['p']}/{port} already defined")
            se["ports"][port] = o["t"]
            return ""
        if o["d"]:
            if port not in se["ports"]:
                raise Fail(f"ValueError: Port {o['p'] or 'tcp'}/{port} is not defined" if not any(int(port) in v[1] for v in SE_PORTS.values()) else
                           f"ValueError: Port {o['p'] or 'tcp'}/{port} is defined in policy, cannot be deleted")
            del se["ports"][port]
            return ""
    if obj == "fcontext":
        if o["l"]:
            rows = [(p, t) for p, t in se["fcontext"]] if o["C"] else SE_DEFAULT_FC + se["fcontext"]
            hdr = [] if o["n"] else [f"{'SELinux fcontext':<50}{'type':<20}Context", ""]
            if o["C"] and rows:
                hdr = ["SELinux fcontext                                   type               Context", ""]
            return join(hdr + [f"{p:<50}{'all files':<20}system_u:object_r:{t}:s0" for p, t in rows])
        if not pos:
            raise Fail("ValueError: File specification is required")
        spec = pos[0]
        if o["a"] or o["m"]:
            if not o["t"]:
                raise Fail("ValueError: SELinux Type is required")
            if o["a"] and any(p == spec for p, _ in se["fcontext"]):
                raise Fail(f"ValueError: File context for {spec} already defined")
            se["fcontext"] = [(p, t) for p, t in se["fcontext"] if p != spec] + [(spec, o["t"])]
            return ""
        if o["d"]:
            if not any(p == spec for p, _ in se["fcontext"]):
                raise Fail(f"ValueError: File context for {spec} is not defined")
            se["fcontext"] = [(p, t) for p, t in se["fcontext"] if p != spec]
            return ""
    if obj == "boolean":
        if o["l"]:
            b = {**SE_BOOLS, **se["booleans"]}
            return join([f"{'SELinux boolean':<36}{'State':<8}{'Default':<8}Description", ""] +
                        [f"{k:<36}{'(on   ,':<8}{'  on)' if SE_BOOLS.get(k) else ' off)':<8}{k.replace('_', ' ').capitalize()}" if v else
                         f"{k:<36}{'(off  ,':<8}{'  on)' if SE_BOOLS.get(k) else ' off)':<8}{k.replace('_', ' ').capitalize()}" for k, v in sorted(b.items())])
        if pos and (o["m"]):
            se["booleans"][pos[0]] = bool(o["on"])
            return ""
    if obj == "login" and o["l"]:
        return join(["Login Name           SELinux User         MLS/MCS Range        Service", "", "__default__          unconfined_u         s0-s0:c0.c1023       *",
                     "root                 unconfined_u         s0-s0:c0.c1023       *"])
    if obj == "permissive" and o["l"]:
        return ""
    raise Fail(f"semanage {obj}: (simulador) opción no soportada; prueba -l / -a / -d / -m")


@soft_command("getsebool", help="Consulta booleanos de SELinux", area=A_SEC, usage="getsebool -a | getsebool httpd_can_network_connect")
def getsebool(sess, args, stdin):
    se = _se(sess, "getsebool")
    b = {**SE_BOOLS, **se["booleans"]}
    if not args or args[0] == "-a":
        return join(f"{k} --> {'on' if v else 'off'}" for k, v in sorted(b.items()))
    out = []
    for k in args:
        if k not in b:
            raise Fail(f"Error getting active value for {k}")
        out.append(f"{k} --> {'on' if b[k] else 'off'}")
    return join(out)


@soft_command("setsebool", help="Cambia booleanos de SELinux (-P persistente)", area=A_SEC, usage="setsebool -P httpd_can_network_connect on")
def setsebool(sess, args, stdin):
    se = _se(sess, "setsebool")
    need_root(sess, "Could not change active booleans. Please try as root: Permission denied")
    pos = [a for a in args if a != "-P"]
    pairs = []
    for i, a in enumerate(pos):
        if "=" in a:
            k, v = a.split("=", 1)
            pairs.append((k, v))
    if not pairs and len(pos) >= 2:
        pairs = [(pos[0], pos[1])]
    if not pairs:
        raise Fail("usage:  setsebool [ -NPV ] boolean value | bool1=val1 bool2=val2...")
    for k, v in pairs:
        if k not in SE_BOOLS and k not in se["booleans"]:
            raise Fail(f"Boolean {k} is not defined")
        se["booleans"][k] = v.lower() in ("1", "on", "true")
    return ""


@soft_command("restorecon", help="Restaura contextos SELinux según la política (fcontext)", area=A_SEC, usage="restorecon -Rv /srv/web")
def restorecon(sess, args, stdin):
    se = _se(sess, "restorecon")
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    paths = [a for a in args if not a.startswith("-")]
    if not paths:
        raise Fail("usage:  restorecon [-iIDFmnprRv0x] [-e excludedir] pathname...")
    out = []
    for p in paths:
        ap = sess.path(p)
        if not sess.vfs.exists(ap):
            raise Fail(f"restorecon: lstat({ap}) failed: No such file or directory")
        targets = sess.vfs.walk(ap) if "R" in flags else [ap]
        for t in targets:
            cur = _label(se, t)
            want = _fc_type(se, t)
            if cur != want:
                se["labels"].pop(t, None)
                if "v" in flags:
                    out.append(f"Relabeled {t} from unconfined_u:object_r:{cur}:s0 to unconfined_u:object_r:{want}:s0")
    return join(out)


@soft_command("chcon", help="Cambia el contexto SELinux de un fichero (temporal: restorecon lo revierte)", area=A_SEC, usage="chcon -R -t httpd_sys_content_t /srv/web")
def chcon(sess, args, stdin):
    se = _se(sess, "chcon")
    pos, o, _ = parse_flags(args, values={"t": ["-t", "--type"]}, bools={"R": ["-R"], "v": ["-v"]}, cmd="chcon")
    if not o["t"] or not pos:
        raise Fail("chcon: (simulador) usa chcon [-R] -t TIPO ruta")
    for p in pos:
        ap = sess.path(p)
        if not sess.vfs.exists(ap):
            raise Fail(f"chcon: cannot access '{p}': No such file or directory")
        for t in (sess.vfs.walk(ap) if o["R"] else [ap]):
            se["labels"][t] = o["t"]
    return ""


@soft_command("matchpathcon", help="Contexto SELinux esperado para una ruta", area=A_SEC, usage="matchpathcon /srv/web/index.html")
def matchpathcon(sess, args, stdin):
    se = _se(sess, "matchpathcon")
    return join(f"{p}\tsystem_u:object_r:{_fc_type(se, sess.path(p))}:s0" for p in args if not p.startswith("-"))


@_wrap("ls")
def _ls_wrap(sess, args, stdin, orig):
    zflag = any(a.startswith("-") and not a.startswith("--") and "Z" in a for a in args) or "--context" in args
    if not zflag:
        return orig(sess, args, stdin)
    if not _is_server(sess) or family(sess) != "rhel":
        return orig(sess, [a.replace("Z", "") if a.startswith("-") and not a.startswith("--") else a for a in args if a not in ("-Z", "--context")], stdin)
    se = hs(sess)["selinux"]
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    paths = [a for a in args if not a.startswith("-")] or ["."]
    out = []
    for p in paths:
        ap = sess.path(p)
        if not sess.vfs.exists(ap):
            raise Fail(f"ls: cannot access '{p}': No such file or directory", 2)
        items = [(posixpath.join(ap, n), n) for n in sess.vfs.listdir(ap)] if sess.vfs.isdir(ap) and "d" not in flags else [(ap, p)]
        for full, nm in items:
            ctx = f"{'system_u' if not full.startswith(('/root', '/home', '/srv', '/tmp')) else 'unconfined_u'}:object_r:{_label(se, full)}:s0"
            if "l" in flags:
                stt = sess.vfs.stat(full)
                kind = "d" if stt["is_dir"] else "-"
                mode = "".join(("r" if int(c) & 4 else "-") + ("w" if int(c) & 2 else "-") + ("x" if int(c) & 1 else "-") for c in stt["mode"][-3:])
                out.append(f"{kind}{mode}. 1 {stt['owner'] or 'root'} {stt['grp'] or 'root'} {ctx} {stt['size']:>6} {now().strftime('%b %d %H:%M')} {nm}")
            else:
                out.append(f"{ctx} {nm}")
    return join(out)


def _avc_lines(st, t0=1765900100):
    out = []
    for i, e in enumerate(st["audit_events"]):
        if e.get("type") != "AVC":
            continue
        ts = f"{t0 + i * 37}.{412 + i}:{1201 + i}"
        if e["tclass"] == "tcp_socket":
            out.append(f"type=AVC msg=audit({ts}): avc:  denied  {{ {e['perm']} }} for  pid={2412 + i} comm=\"{e['comm']}\" src={e['src']} "
                       f"scontext=system_u:system_r:httpd_t:s0 tcontext=system_u:object_r:{e['tcontext']}:s0 tclass={e['tclass']} permissive=0")
        else:
            out.append(f"type=AVC msg=audit({ts}): avc:  denied  {{ {e['perm']} }} for  pid={2412 + i} comm=\"{e['comm']}\" name=\"{e['name']}\" "
                       f"dev=\"dm-0\" ino={3301 + i} scontext=system_u:system_r:httpd_t:s0 tcontext=unconfined_u:object_r:{e['tcontext']}:s0 tclass={e['tclass']} permissive=0")
    return out


@soft_command("sealert", help="Analiza denegaciones SELinux y propone soluciones (setroubleshoot)", area=A_SEC, usage="sealert -a /var/log/audit/audit.log | sealert -l ID")
def sealert(sess, args, stdin):
    _se(sess, "sealert")
    st = hs(sess)
    if "setroubleshoot-server" not in _installed(sess):
        not_found(sess, "sealert", "instálalo: dnf install -y setroubleshoot-server")
    avcs, seen = [], set()
    for e in st["audit_events"]:
        k = (e.get("perm"), e.get("tclass"), e.get("src"), e.get("name"))
        if e.get("type") == "AVC" and k not in seen:
            seen.add(k)
            avcs.append(e)
    if not avcs:
        return "100% done\nfound 0 alerts in /var/log/audit/audit.log"
    out = ["100% done", f"found {len(avcs)} alerts in /var/log/audit/audit.log", "-" * 80]
    for e in avcs:
        if e["tclass"] == "tcp_socket":
            out += [f"SELinux is preventing /usr/sbin/httpd from name_bind access on the tcp_socket port {e['src']}.", "",
                    "*****  Plugin bind_ports (92.2 confidence) suggests   ************************", "",
                    f"If you want to allow /usr/sbin/httpd to bind to network port {e['src']}", "Then you need to modify the port type.", "Do",
                    f"# semanage port -a -t PORT_TYPE -p tcp {e['src']}", "    where PORT_TYPE is one of the following: http_cache_port_t, http_port_t, jboss_management_port_t, ...", ""]
        else:
            out += [f"SELinux is preventing /usr/sbin/httpd from read access on the file {e['name']}.", "",
                    "*****  Plugin restorecon (99.5 confidence) suggests   ************************", "",
                    f"If you want to fix the label.\n/srv/web/{e['name']} default label should be httpd_sys_content_t.", "Then you can run restorecon.",
                    "Do", "# /sbin/restorecon -v /srv/web/" + e["name"], ""]
    return join(out)


# ====================================================================== AppArmor (SUSE / Debian / Ubuntu)
@soft_command("aa-status", "apparmor_status", help="Estado de AppArmor (SUSE/Debian/Ubuntu)", area=A_SEC, usage="aa-status")
def aa_status(sess, args, stdin):
    if family(sess) == "rhel":
        not_found(sess, "aa-status", "RHEL/OL usan SELinux: sestatus")
    need_root(sess, "apparmor not present.\nYou do not have enough privilege to read the profile set.")
    prof = ["/usr/sbin/chronyd", "/usr/sbin/nginx (complain)" if _is_server(sess) and sess.host["name"] == "deb12-web01" else "/usr/sbin/cupsd",
            "/usr/bin/man", "lsb_release", "nvidia_modprobe"]
    enf = [p for p in prof if "complain" not in p]
    comp = [p.replace(" (complain)", "") for p in prof if "complain" in p]
    return join(["apparmor module is loaded.", f"{len(prof)} profiles are loaded.", f"{len(enf)} profiles are in enforce mode."] + [f"   {p}" for p in enf] +
                [f"{len(comp)} profiles are in complain mode."] + [f"   {p}" for p in comp] + ["0 processes are unconfined but have a profile defined."])


# ====================================================================== tuned, sysctl, ulimit
TUNED = {
    "balanced": "General non-specialized tuned profile", "desktop": "Optimize for the desktop use-case",
    "hpc-compute": "Optimize for HPC compute workloads", "latency-performance": "Optimize for deterministic performance at the cost of increased power consumption",
    "network-latency": "Optimize for deterministic performance at the cost of increased power consumption, focused on low latency network performance",
    "network-throughput": "Optimize for streaming network throughput, generally only necessary on older CPUs or 40G+ networks",
    "powersave": "Optimize for low power consumption", "throughput-performance": "Broadly applicable tuning that provides excellent performance across a variety of common server workloads",
    "virtual-guest": "Optimize for running inside a virtual guest", "virtual-host": "Optimize for running KVM guests",
    "oracle": "Optimize for Oracle RDBMS", "postgresql": "Optimize for PostgreSQL server (custom)",
}
TUNED_SYSCTL = {
    "virtual-guest": {"vm.swappiness": "30", "vm.dirty_ratio": "30", "vm.dirty_background_ratio": "10"},
    "throughput-performance": {"vm.swappiness": "10", "vm.dirty_ratio": "40", "vm.dirty_background_ratio": "10"},
    "latency-performance": {"vm.swappiness": "10", "vm.dirty_ratio": "10", "vm.dirty_background_ratio": "3"},
    "oracle": {"vm.swappiness": "10", "vm.dirty_ratio": "40", "vm.dirty_background_ratio": "3", "kernel.sched_min_granularity_ns": "10000000"},
    "postgresql": {"vm.swappiness": "1", "vm.dirty_ratio": "40", "vm.dirty_background_ratio": "5"},
    "balanced": {"vm.swappiness": "60", "vm.dirty_ratio": "20", "vm.dirty_background_ratio": "10"},
    "powersave": {"vm.swappiness": "60", "vm.dirty_ratio": "20", "vm.dirty_background_ratio": "10"},
}


@soft_command("tuned-adm", help="Perfiles de rendimiento de tuned (RHEL/OL)", area=A_PERF,
              usage="tuned-adm active | tuned-adm list | tuned-adm recommend | tuned-adm profile throughput-performance | tuned-adm verify | tuned-adm off")
def tuned_adm(sess, args, stdin):
    need_family(sess, "tuned-adm", ("rhel",), "en SLES para SAP usa saptune")
    st = hs(sess)
    svc = sess.state.get("services", {}).get(sess.host_key(), {}).get("tuned", "active")
    if not args:
        raise Fail("usage: tuned-adm [-h] [--version] [--debug] [--async] [--timeout TIMEOUT] [--loglevel LOGLEVEL]\n                 {list,active,off,profile,profile_info,recommend,verify,auto_profile,profile_mode} ...")
    v = args[0]
    if svc != "active" and v in ("active", "profile", "verify", "off"):
        raise Fail("Cannot talk to TuneD daemon via DBus. Is TuneD daemon running?", 1)
    if v == "list":
        return join(["Available profiles:"] + [f"- {k:<28}- {d}" for k, d in sorted(TUNED.items())] + [f"Current active profile: {st['tuned'] or 'none'}"])
    if v == "active":
        return f"Current active profile: {st['tuned']}" if st["tuned"] else "No current active profile."
    if v == "recommend":
        return "virtual-guest"
    if v == "profile":
        if len(args) < 2:
            return tuned_adm(sess, ["list"], stdin)
        need_root(sess, "Cannot talk to TuneD daemon via DBus. Is TuneD daemon running?")
        if args[1] not in TUNED:
            raise Fail(f"Requested profile '{args[1]}' doesn't exist.")
        st["tuned"] = args[1]
        sess.vfs.write("/etc/tuned/active_profile", args[1] + "\n", make_parents=True)
        return ""
    if v == "off":
        need_root(sess, "Cannot talk to TuneD daemon via DBus.")
        st["tuned"] = None
        return ""
    if v == "verify":
        return "Verification succeeded, current system settings match the preset profile.\nSee TuneD log file ('/var/log/tuned/tuned.log') for details."
    if v == "profile_info":
        p = args[1] if len(args) > 1 else st["tuned"]
        return join([f"Profile name:\n{p}", "", f"Profile summary:\n{TUNED.get(p, '')}"])
    raise Fail(f"tuned-adm: error: argument action: invalid choice: '{v}'")


SYSCTL_BASE = {
    "kernel.hostname": None, "kernel.osrelease": None, "kernel.pid_max": "4194304", "kernel.panic": "0", "kernel.panic_on_oops": "1",
    "kernel.sysrq": "16", "kernel.shmmax": "18446744073692774399", "kernel.shmall": "18446744073692774399", "kernel.shmmni": "4096",
    "kernel.sem": "32000\t1024000000\t500\t32000", "kernel.randomize_va_space": "2", "kernel.sched_min_granularity_ns": "3000000",
    "fs.file-max": "9223372036854775807", "fs.file-nr": "2112\t0\t9223372036854775807", "fs.aio-max-nr": "65536", "fs.inotify.max_user_watches": "8192",
    "vm.swappiness": "60", "vm.dirty_ratio": "20", "vm.dirty_background_ratio": "10", "vm.overcommit_memory": "0", "vm.max_map_count": "65530",
    "vm.min_free_kbytes": "67584", "vm.nr_hugepages": "0", "vm.vfs_cache_pressure": "100",
    "net.core.somaxconn": "4096", "net.core.rmem_max": "212992", "net.core.wmem_max": "212992", "net.core.rmem_default": "212992",
    "net.core.wmem_default": "212992", "net.core.netdev_max_backlog": "1000", "net.ipv4.ip_forward": "0", "net.ipv4.tcp_keepalive_time": "7200",
    "net.ipv4.tcp_fin_timeout": "60", "net.ipv4.tcp_tw_reuse": "2", "net.ipv4.tcp_max_syn_backlog": "1024", "net.ipv4.tcp_syncookies": "1",
    "net.ipv4.ip_local_port_range": "32768\t60999", "net.ipv4.conf.all.rp_filter": "1", "net.ipv4.conf.all.accept_redirects": "0",
    "net.ipv6.conf.all.disable_ipv6": "0", "net.bridge.bridge-nf-call-iptables": None, "net.netfilter.nf_conntrack_max": "262144",
}


def _sysctl_files(sess):
    out = []
    vfs = sess.vfs
    if vfs.isdir("/etc/sysctl.d"):
        out += [posixpath.join("/etc/sysctl.d", n) for n in vfs.listdir("/etc/sysctl.d") if n.endswith(".conf")]
    if vfs.isfile("/etc/sysctl.conf"):
        out.append("/etc/sysctl.conf")
    return out


def _parse_sysctl_file(text):
    out = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("#", ";")) or "=" not in s:
            continue
        k, v = s.split("=", 1)
        out.append((k.strip().replace("/", "."), " ".join(v.split()).replace(" ", "\t") if k.strip() in ("kernel.sem", "net.ipv4.ip_local_port_range") else v.strip()))
    return out


def sysctl_values(sess):
    st = hs(sess)
    vals = dict(SYSCTL_BASE)
    vals["kernel.hostname"] = hostname(sess)
    vals["kernel.osrelease"] = (_sys.uname(sess, ["-r"], "") or "").strip()
    if st.get("tuned"):
        vals.update(TUNED_SYSCTL.get(st["tuned"], {}))
    if sess.host["type"] == "node":
        vals["net.ipv4.ip_forward"] = "1"
        vals["net.bridge.bridge-nf-call-iptables"] = "1"
    vals.update(st["sysctl"])
    return {k: v for k, v in vals.items() if v is not None}


@soft_command("sysctl", help="Parámetros del kernel en tiempo de ejecución", area=A_PERF,
              usage="sysctl vm.swappiness | sysctl -a | sysctl -w vm.swappiness=10 | sysctl -p [/etc/sysctl.d/99-x.conf] | sysctl --system")
def sysctl(sess, args, stdin):
    no_pod(sess, "sysctl")
    st = hs(sess)
    vals = sysctl_values(sess)
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    pos = [a for a in args if not a.startswith("-")]
    nflag = "n" in flags
    quiet = "q" in flags

    def show(k):
        return vals[k] if nflag else f"{k} = {vals[k]}"
    if "--system" in args:
        need_root(sess, "sysctl: permission denied on key")
        out = []
        files = ["/usr/lib/sysctl.d/10-default-yama-scope.conf", "/usr/lib/sysctl.d/50-default.conf"] + _sysctl_files(sess)
        for f in files:
            out.append(f"* Applying {f} ...")
            if sess.vfs.isfile(f):
                for k, v in _parse_sysctl_file(sess.vfs.read(f)):
                    if k not in SYSCTL_BASE and not k.startswith(("net.", "vm.", "kernel.", "fs.")):
                        out.append(f"sysctl: cannot stat /proc/sys/{k.replace('.', '/')}: No such file or directory")
                        continue
                    st["sysctl"][k] = v
                    out.append(f"{k} = {v}")
        return join(out)
    if "p" in flags or "--load" in args:
        need_root(sess, "sysctl: permission denied on key")
        f = pos[0] if pos else "/etc/sysctl.conf"
        p = sess.path(f)
        if not sess.vfs.isfile(p):
            raise Fail(f"sysctl: cannot open \"{f}\": No such file or directory", 255)
        out = []
        for k, v in _parse_sysctl_file(sess.vfs.read(p)):
            if k not in SYSCTL_BASE and not k.startswith(("net.", "vm.", "kernel.", "fs.")):
                out.append(f"sysctl: cannot stat /proc/sys/{k.replace('.', '/')}: No such file or directory")
                continue
            st["sysctl"][k] = v
            if not quiet:
                out.append(f"{k} = {v}")
        return join(out)
    if "a" in flags or "A" in flags or "X" in flags:
        return join(show(k) for k in sorted(vals))
    if not pos:
        raise Fail("\nUsage:\n sysctl [options] [variable[=value] ...]\n\nOptions:\n  -a, --all            display all variables\n  -n, --values         print only values of the given variable(s)\n"
                   "  -p, --load[=<file>]  read values from file\n  -w, --write          enable writing a value to variable\n      --system         read values from all system directories")
    out, rc = [], 0
    for a in pos:
        if "=" in a:
            if sess.host["type"] == "workstation" and not _sys.is_root(sess):
                raise Fail(f"sysctl: permission denied on key \"{a.split('=')[0]}\"")
            k, v = a.split("=", 1)
            k = k.replace("/", ".")
            if k not in vals and not k.startswith(("net.", "vm.", "kernel.", "fs.")):
                out.append(f"sysctl: cannot stat /proc/sys/{k.replace('.', '/')}: No such file or directory")
                rc = 255
                continue
            if k in ("kernel.osrelease", "fs.file-nr"):
                raise Fail(f"sysctl: setting key \"{k}\": Operation not permitted")
            st["sysctl"][k] = v
            vals[k] = v
            if not quiet:
                out.append(show(k))
        else:
            k = a.replace("/", ".")
            if k not in vals:
                out.append(f"sysctl: cannot stat /proc/sys/{k.replace('.', '/')}: No such file or directory")
                rc = 255
            else:
                out.append(show(k))
    return Result(join(out), "", rc) if rc else join(out)


ULIMIT = [("c", "core file size", "(blocks, -c)", "0"), ("d", "data seg size", "(kbytes, -d)", "unlimited"), ("e", "scheduling priority", "(-e)", "0"),
          ("f", "file size", "(blocks, -f)", "unlimited"), ("i", "pending signals", "(-i)", "127573"), ("l", "max locked memory", "(kbytes, -l)", "8192"),
          ("m", "max memory size", "(kbytes, -m)", "unlimited"), ("n", "open files", "(-n)", "1024"), ("p", "pipe size", "(512 bytes, -p)", "8"),
          ("q", "POSIX message queues", "(bytes, -q)", "819200"), ("r", "real-time priority", "(-r)", "0"), ("s", "stack size", "(kbytes, -s)", "8192"),
          ("t", "cpu time", "(seconds, -t)", "unlimited"), ("u", "max user processes", "(-u)", "127573"), ("v", "virtual memory", "(kbytes, -v)", "unlimited"),
          ("x", "file locks", "(-x)", "unlimited")]


@soft_command("ulimit", help="Límites de recursos de la shell (ver /etc/security/limits.conf para persistirlos)", area=A_PERF,
              usage="ulimit -a | ulimit -n | ulimit -n 65536 | ulimit -Hn")
def ulimit(sess, args, stdin):
    st = hs(sess)
    cur = st["ulimit"]
    hard = any(a.startswith("-") and "H" in a for a in args)
    letters = "".join(a[1:].replace("H", "").replace("S", "") for a in args if a.startswith("-"))
    val = next((a for a in args if not a.startswith("-")), None)
    defaults = {k: v for k, _, _, v in ULIMIT}
    hard_def = {**defaults, "n": "524288" if _is_server(sess) else "1048576", "c": "unlimited", "s": "unlimited", "l": "8192"}
    if "a" in letters:
        return join(f"{d:<26}{u:<18}{cur.get(k, hard_def[k] if hard else defaults[k])}" for k, d, u, _ in ULIMIT)
    k = (letters or "f")[0]
    if k not in defaults:
        raise Fail(f"bash: ulimit: -{k}: invalid option\nulimit: usage: ulimit [-SHabcdefiklmnpqrstuvxPT] [limit]")
    if val is None:
        return cur.get(k, hard_def[k] if hard else defaults[k])
    hmax = hard_def[k]
    if val != "unlimited" and not val.isdigit():
        raise Fail(f"bash: ulimit: {val}: invalid number")
    if hmax != "unlimited" and (val == "unlimited" or int(val) > int(hmax)) and not _sys.is_root(sess):
        raise Fail(f"bash: ulimit: {'open files' if k == 'n' else k}: cannot modify limit: Operation not permitted")
    cur[k] = val
    return ""


# ====================================================================== rendimiento: pidstat, iotop, numastat, numactl, lscpu
def _procs(sess):
    return _sys._proc_table(sess)


@soft_command("pidstat", help="Estadísticas por proceso (CPU, memoria, E/S)", area=A_PERF, usage="pidstat [-u|-r|-d] [-p PID] [intervalo [n]]")
def pidstat(sess, args, stdin):
    no_pod(sess, "pidstat")
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    pid = None
    if "-p" in args:
        i = args.index("-p")
        pid = args[i + 1] if i + 1 < len(args) else None
    procs = [p for p in _procs(sess) if not pid or str(p[0]) == pid or pid == "ALL"]
    if pid and pid != "ALL" and not procs:
        raise Fail(f"(simulador) no existe el proceso {pid}", 1)
    t = now().strftime("%I:%M:%S %p")
    head = f"Linux {(_sys.uname(sess, ['-r'], '') or '').strip()} ({hostname(sess)}) \t{now().strftime('%m/%d/%Y')} \t_x86_64_\t({_sys._host_load(sess)[3]} CPU)\n"
    rows = []
    if "r" in flags:
        hdr = [t, "UID", "PID", "minflt/s", "majflt/s", "VSZ", "RSS", "%MEM", "Command"]
        for p in procs:
            if p[3] > 0.05 or pid:
                rss = int(p[3] / 100 * _sys._host_load(sess)[2] * 1024)
                rows.append([t, 0 if p[1] == "root" else 1000, p[0], f"{random.uniform(0, 30):.2f}", "0.00", rss * 3, rss, f"{p[3]:.2f}", p[4].split()[0].split("/")[-1].rstrip(":")])
    elif "d" in flags:
        hdr = [t, "UID", "PID", "kB_rd/s", "kB_wr/s", "kB_ccwr/s", "iodelay", "Command"]
        for p in procs:
            heavy = any(x in p[4] for x in ("postgres", "ora_", "hdb", "mysqld", "java", "journald"))
            if heavy or pid:
                rows.append([t, 0 if p[1] == "root" else 1000, p[0], f"{random.uniform(50, 900) if heavy else 0:.2f}", f"{random.uniform(100, 4000) if heavy else 0:.2f}", "0.00",
                             random.randint(0, 40) if heavy else 0, p[4].split()[0].split("/")[-1].rstrip(":")])
    else:
        hdr = [t, "UID", "PID", "%usr", "%system", "%guest", "%wait", "%CPU", "CPU", "Command"]
        for p in procs:
            if p[2] > 0 or pid:
                rows.append([t, 0 if p[1] == "root" else 1000, p[0], f"{p[2] * 0.85:.2f}", f"{p[2] * 0.15:.2f}", "0.00", f"{random.uniform(0, 0.5):.2f}",
                             f"{p[2]:.2f}", random.randint(0, 3), p[4].split()[0].split("/")[-1].rstrip(":")])
    return head + "\n" + table(hdr, rows, "  ")


@soft_command("iotop", help="Procesos con más E/S de disco", area=A_PERF, usage="iotop -o -b -n 1 | iotop -oPa")
def iotop(sess, args, stdin):
    no_pod(sess, "iotop")
    if _is_server(sess) and family(sess) == "rhel" and "iotop" not in _installed(sess):
        not_found(sess, "iotop", "dnf install -y iotop")
    if not _sys.is_root(sess):
        raise Fail("Netlink error: Operation not permitted (1)\n\nThe Linux kernel interfaces that iotop relies on now require root privileges\nor the NET_ADMIN capability.")
    if "-b" not in args and "--batch" not in args and sess.interactive:
        pass
    procs = _procs(sess)
    rows = []
    tot_r = tot_w = 0
    for p in procs:
        heavy = any(x in p[4] for x in ("postgres", "ora_", "hdb", "mysqld", "java", "journald", "containerd", "rsyslog"))
        if not heavy and any(a.startswith("-") and "o" in a for a in args):
            continue
        r = random.uniform(10, 2500) if heavy else 0.0
        w = random.uniform(100, 9000) if heavy else 0.0
        tot_r += r
        tot_w += w
        rows.append([p[0], "be/4", p[1][:8], f"{r:8.2f} K/s", f"{w:8.2f} K/s", f"{random.uniform(0, 3) if heavy else 0:5.2f} %", f"{random.uniform(0, 25) if heavy else 0:5.2f} %", p[4][:60]])
    rows.sort(key=lambda r: -float(r[4].split()[0]))
    return f"Total DISK READ:       {tot_r:8.2f} K/s | Total DISK WRITE:      {tot_w:8.2f} K/s\nActual DISK READ:      {tot_r * 0.9:8.2f} K/s | Actual DISK WRITE:     {tot_w * 0.8:8.2f} K/s\n" + \
        table(["TID", "PRIO", "USER", "DISK READ", "DISK WRITE", "SWAPIN", "IO>", "COMMAND"], rows, "  ")


def _numa_nodes(sess):
    return 2 if _is_server(sess) and sess.host["name"] in ("ol8-ora01", "rhel8-db01", "sles15-sap01") else 1


@soft_command("numastat", help="Estadísticas NUMA por nodo/proceso", area=A_PERF, usage="numastat | numastat -m | numastat -p PID|nombre")
def numastat(sess, args, stdin):
    no_pod(sess, "numastat")
    n = _numa_nodes(sess)
    cols = [f"node{i}" for i in range(n)]
    if "-m" in args:
        total = _sys._host_load(sess)[2]
        rows = [["MemTotal"] + [f"{total / n:.2f}" for _ in cols] + [f"{total:.2f}"], ["MemFree"] + [f"{total / n * 0.3:.2f}" for _ in cols] + [f"{total * 0.3:.2f}"],
                ["MemUsed"] + [f"{total / n * 0.7:.2f}" for _ in cols] + [f"{total * 0.7:.2f}"], ["HugePages_Total"] + ["0.00" for _ in cols] + ["0.00"]]
        return "\nPer-node system memory usage (in MBs):\n" + table([""] + [c.capitalize() for c in cols] + ["Total"], rows, "  ")
    if "-p" in args:
        i = args.index("-p")
        q = args[i + 1] if i + 1 < len(args) else ""
        ps = [p for p in _procs(sess) if str(p[0]) == q or q in p[4]]
        if not ps:
            raise Fail(f"Can't read /proc/{q}/numa_maps: No such process")
        p = ps[0]
        mb = p[3] / 100 * _sys._host_load(sess)[2]
        split = [mb * (0.82 if i == 0 else 0.18 / max(1, n - 1)) for i in range(n)]
        return f"\nPer-node process memory usage (in MBs) for PID {p[0]} ({p[4].split()[0].split('/')[-1]})\n" + \
            table([""] + [c.capitalize() for c in cols] + ["Total"], [["Private"] + [f"{x:.2f}" for x in split] + [f"{mb:.2f}"]], "  ") + \
            ("\n(simulador: memoria muy desequilibrada entre nodos → valora numactl --interleave=all o afinidad por nodo)" if n > 1 else "")
    base = random.randint(10 ** 7, 10 ** 8)
    rows = [["numa_hit"] + [base // (i + 1) for i in range(n)], ["numa_miss"] + [0 if n == 1 else random.randint(10 ** 4, 10 ** 6) for _ in cols],
            ["numa_foreign"] + [0 if n == 1 else random.randint(10 ** 4, 10 ** 6) for _ in cols], ["interleave_hit"] + [random.randint(1000, 9000) for _ in cols],
            ["local_node"] + [base // (i + 1) - 100 for i in range(n)], ["other_node"] + [0 if n == 1 else random.randint(10 ** 4, 10 ** 6) for _ in cols]]
    return table([""] + cols, rows, "  ")


@soft_command("numactl", help="Topología y política NUMA", area=A_PERF, usage="numactl --hardware | numactl --show")
def numactl(sess, args, stdin):
    no_pod(sess, "numactl")
    n = _numa_nodes(sess)
    cores = _sys._host_load(sess)[3]
    total = _sys._host_load(sess)[2]
    if "--hardware" in args or "-H" in args:
        per = cores // n
        out = [f"available: {n} nodes (0-{n - 1})"]
        for i in range(n):
            out += [f"node {i} cpus: {' '.join(str(c) for c in range(i * per, (i + 1) * per))}", f"node {i} size: {total // n} MB",
                    f"node {i} free: {int(total / n * 0.3)} MB"]
        out += ["node distances:", "node   " + "   ".join(str(i) for i in range(n))]
        for i in range(n):
            out.append(f"  {i}:  " + "  ".join("10" if i == j else "21" for j in range(n)))
        return join(out)
    if "--show" in args or "-s" in args:
        return join(["policy: default", "preferred node: current", f"physcpubind: {' '.join(str(c) for c in range(cores))}",
                     f"cpubind: {' '.join(str(i) for i in range(n))}", f"nodebind: {' '.join(str(i) for i in range(n))}", f"membind: {' '.join(str(i) for i in range(n))}"])
    raise Fail("usage: numactl [--all | -a] [--interleave= | -i <nodes>] [--preferred= | -p <node>] [--physcpubind= | -C <cpus>] [--cpunodebind= | -N <nodes>]\n"
               "               [--membind= | -m <nodes>] [--localalloc | -l] command args ...\n       numactl [--show | -s]\n       numactl [--hardware | -H]")


@soft_command("lscpu", help="Arquitectura de la CPU", area=A_PERF, usage="lscpu")
def lscpu(sess, args, stdin):
    n = _numa_nodes(sess)
    cores = _sys._host_load(sess)[3]
    per = cores // n
    return join(["Architecture:            x86_64", "  CPU op-mode(s):        32-bit, 64-bit", "  Address sizes:         45 bits physical, 48 bits virtual",
                 "  Byte Order:            Little Endian", f"CPU(s):                  {cores}", f"  On-line CPU(s) list:   0-{cores - 1}", "Vendor ID:               GenuineIntel",
                 "  Model name:            Intel(R) Xeon(R) Gold 6338 CPU @ 2.00GHz", "    Thread(s) per core:  1", f"    Core(s) per socket:  {per}",
                 f"    Socket(s):           {n}", "Virtualization features:", "  Hypervisor vendor:     VMware", "  Virtualization type:   full",
                 "Caches (sum of all):", f"  L1d:                   {48 * cores} KiB ({cores} instances)", f"  L2:                    {1.25 * cores:g} MiB ({cores} instances)",
                 f"  L3:                    {48 * n} MiB ({n} instances)", "NUMA:", f"  NUMA node(s):          {n}"] +
                [f"  NUMA node{i} CPU(s):     {i * per}-{(i + 1) * per - 1}" for i in range(n)])


# ====================================================================== chrony
@soft_command("chronyc", help="Cliente de chronyd (sincronización NTP)", area=A_ADV,
              usage="chronyc tracking | chronyc sources -v | chronyc sourcestats | chronyc makestep")
def chronyc(sess, args, stdin):
    no_pod(sess, "chronyc")
    st = hs(sess)
    c = st["chrony"]
    svcs = sess.state.get("services", {}).get(sess.host_key(), {}) if sess.host["type"] != "pod" else {}
    unit = "chronyd" if "chronyd" in svcs else "chrony"
    if _is_server(sess) and svcs.get(unit) != "active":
        raise Fail("506 Cannot talk to daemon", 1)
    v = args[0] if args else "tracking"
    if v == "tracking":
        if not c["synced"]:
            return join(["Reference ID    : 00000000 ()", "Stratum         : 0", "Ref time (UTC)  : Thu Jan 01 00:00:00 1970", f"System time     : {c['offset']:.9f} seconds slow of NTP time",
                         "Last offset     : +0.000000000 seconds", "RMS offset      : 0.000000000 seconds", "Frequency       : 0.000 ppm slow",
                         "Leap status     : Not synchronised"])
        return join(["Reference ID    : 0A140002 (ntp1.lab.local)", "Stratum         : 3", f"Ref time (UTC)  : {now().strftime('%a %b %d %H:%M:%S %Y')}",
                     f"System time     : {c['offset']:.9f} seconds fast of NTP time", "Last offset     : +0.000012311 seconds", "RMS offset      : 0.000034110 seconds",
                     "Frequency       : 11.204 ppm slow", "Residual freq   : +0.001 ppm", "Skew            : 0.032 ppm", "Root delay      : 0.001245102 seconds",
                     "Root dispersion : 0.000611322 seconds", "Update interval : 64.3 seconds", "Leap status     : Normal"])
    if v == "sources":
        hdr = []
        if "-v" in args:
            hdr = ["  .-- Source mode  '^' = server, '=' = peer, '#' = local clock.", " / .- Source state '*' = current best, '+' = combined, '-' = not combined,",
                   "| /             'x' = may be in error, '~' = too variable, '?' = unusable.", "||                                                 .- xxxx [ yyyy ] +/- zzzz",
                   "||      Reachability register (octal) -.           |  xxxx = adjusted offset,", "||      Log2(Polling interval) --.      |          |  yyyy = measured offset,",
                   "||                                \\     |          |  zzzz = estimated error.", "||                                 |    |           \\"]
        hdr += ["MS Name/IP address         Stratum Poll Reach LastRx Last sample", "==============================================================================="]
        if c["synced"]:
            rows = ["^* ntp1.lab.local                2   6   377    31    +12us[  +15us] +/-  612us", "^+ ntp2.lab.local                2   6   377    30    -41us[  -38us] +/-  790us"]
        else:
            rows = ["^? ntp1.lab.local                0   6     0     -     +0ns[   +0ns] +/-    0ns", "^? ntp2.lab.local                0   6     0     -     +0ns[   +0ns] +/-    0ns"]
        return join(hdr + rows)
    if v == "sourcestats":
        return join(["Name/IP Address            NP  NR  Span  Frequency  Freq Skew  Offset  Std Dev", "==============================================================================",
                     "ntp1.lab.local             12   7   12m     -0.002      0.031    +12us    21us", "ntp2.lab.local             12   6   12m     +0.010      0.044    -41us    30us"])
    if v == "makestep":
        need_root(sess, "501 Not authorised")
        c["synced"] = True
        c["offset"] = 0.000011
        return "200 OK"
    if v == "activity":
        return "200 OK\n2 sources online\n0 sources offline\n0 sources doing burst (return to online)\n0 sources doing burst (return to offline)\n0 sources with unknown address"
    if v in ("ntpdata", "clients", "serverstats"):
        return "200 OK"
    raise Fail(f"Unrecognized command")


# ====================================================================== logs: logger, rsyslogd, logrotate, sos, supportconfig
def _syslog_file(sess):
    return "/var/log/messages" if family(sess) in ("rhel", "suse") and _is_server(sess) else "/var/log/syslog"


@soft_command("logger", help="Escribe un mensaje en syslog", area=A_ADV, usage="logger -t miapp -p local0.err 'mensaje'")
def logger(sess, args, stdin):
    pos, o, _ = parse_flags(args, values={"t": ["-t", "--tag"], "p": ["-p", "--priority"]}, bools={"s": ["-s"], "i": ["-i"]}, cmd="logger")
    msg = " ".join(pos) or stdin.strip()
    tag = o["t"] or (sess.username if sess.host["type"] == "workstation" else "root")
    line = f"{now().strftime('%b %d %H:%M:%S')} {hostname(sess)} {tag}[{random.randint(3000, 9000)}]: {msg}\n"
    f = _syslog_file(sess)
    if sess.vfs.exists(posixpath.dirname(f)):
        sess.vfs.write(f, line, append=True)
    return line.strip() if o["s"] else ""


@soft_command("rsyslogd", help="Demonio rsyslog (validar configuración con -N1)", area=A_ADV, usage="rsyslogd -N1")
def rsyslogd(sess, args, stdin):
    if "-N1" not in args and "-N" not in args:
        raise Fail("rsyslogd: (simulador) el demonio lo gestiona systemd; valida la config con: rsyslogd -N1")
    conf = sess.vfs.read("/etc/rsyslog.conf") if sess.vfs.exists("/etc/rsyslog.conf") else ""
    errs = []
    for i, line in enumerate(conf.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.count("(") != s.count(")") or s.count('"') % 2:
            errs.append(f"rsyslogd: error during parsing file /etc/rsyslog.conf, on or before line {i}: syntax error [v8.2310.0 try https://www.rsyslog.com/e/2207 ]")
        m = re.match(r"\S+\s+@@?([\w.-]+):?(\d*)", s)
        if m and m.group(1) not in ("logs.lab.local",) and "." not in m.group(1):
            errs.append(f"rsyslogd: could not resolve hostname '{m.group(1)}' [v8.2310.0]")
    ver = "8.2310.0-4.el9" if family(sess) == "rhel" else "8.2302.0"
    out = [f"rsyslogd: version {ver}, config validation run (level 1), master config /etc/rsyslog.conf"] + errs
    if errs:
        return Result(join(out), "", 1)
    return join(out + ["rsyslogd: End of config validation run. Bye."])


def _logrotate_blocks(sess, path, seen=None):
    seen = seen or set()
    if path in seen or not sess.vfs.isfile(path):
        return [], {}
    seen.add(path)
    text = sess.vfs.read(path)
    blocks, glob_opts = [], {}
    pats, opts, inside, skip = [], {}, False, False
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if skip:
            if s == "endscript":
                skip = False
            continue
        if s.startswith("include ") and not inside:
            inc = s.split(None, 1)[1]
            if sess.vfs.isdir(inc):
                for n in sess.vfs.listdir(inc):
                    b, _ = _logrotate_blocks(sess, posixpath.join(inc, n), seen)
                    blocks += b
            continue
        if s.endswith("{"):
            pats += s[:-1].split()
            inside = True
            opts = dict(glob_opts)
            continue
        if s == "}":
            blocks.append((pats, opts))
            pats, inside = [], False
            continue
        if s in ("postrotate", "prerotate", "firstaction", "lastaction"):
            skip = True
            continue
        if not inside and s.startswith("/"):
            pats.append(s)
            continue
        k, _, v = s.partition(" ")
        (opts if inside else glob_opts)[k] = v.strip() or True
    return blocks, glob_opts


@soft_command("logrotate", help="Rota logs según /etc/logrotate.conf y /etc/logrotate.d", area=A_ADV,
              usage="logrotate -d /etc/logrotate.conf | logrotate -f /etc/logrotate.d/httpd | logrotate -v CONF")
def logrotate(sess, args, stdin):
    no_pod(sess, "logrotate")
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    confs = [a for a in args if not a.startswith("-")]
    if not confs:
        raise Fail("logrotate 3.18.0 - Copyright (C) 1995-2001 Red Hat, Inc.\nUsage: logrotate [-dfv?] [-d|--debug] [-f|--force] [-v|--verbose] <configfile>")
    debug = "d" in flags or "--debug" in args
    force = "f" in flags or "--force" in args
    if not debug:
        need_root(sess, "error: error setting owner of /var/lib/logrotate/logrotate.status: Operation not permitted")
    out = ["WARNING: logrotate in debug mode does nothing except printing debug messages!  Consider using verbose mode (-v) instead if this is not what you want.", ""] if debug else []
    stamp = now().strftime("%Y%m%d")
    for conf in confs:
        p = sess.path(conf)
        if not sess.vfs.exists(p):
            raise Fail(f"error: cannot stat {conf}: No such file or directory")
        out.append(f"reading config file {conf}")
        blocks, _ = _logrotate_blocks(sess, p)
        if not blocks and not sess.vfs.isdir(p):
            # fichero de logrotate.d con opciones globales heredadas
            blocks, _ = _logrotate_blocks(sess, p)
        out.append(f"Handling {len(blocks)} logs")
        for pats, opts in blocks:
            files = []
            for pat in pats:
                files += [m if m.startswith("/") else "/" + m for m in sess.vfs.glob(pat, "/")]
            out.append(f"\nrotating pattern: {' '.join(pats)}  {'forced from command line' if force else 'weekly (' + str(opts.get('rotate', 4)) + ' rotations)'}")
            out.append(f"empty log files are {'not ' if opts.get('notifempty') else ''}rotated, old logs are removed")
            if not files:
                out.append("  log " + pats[0] + (" does not exist -- skipping" if opts.get("missingok") else " error: No such file or directory"))
                continue
            for f in files:
                out.append(f"considering log {f}")
                content = sess.vfs.read(f)
                if not content and opts.get("notifempty"):
                    out.append("  log does not need rotating (log is empty)")
                    continue
                if not force:
                    out.append("  log does not need rotating (log has been rotated at " + now().strftime("%Y-%m-%d") + " 03:41, which is less than a week ago)")
                    continue
                suffix = f"-{stamp}" if opts.get("dateext") else ".1"
                target = f + suffix + (".gz" if opts.get("compress") and not opts.get("delaycompress") else "")
                out.append(f"  rotating log {f}, log->rotateCount is {opts.get('rotate', 4)}")
                out.append(f"renaming {f} to {target}")
                if not debug:
                    sess.vfs.write(target, content if not target.endswith(".gz") else "[gzip]\n")
                    if opts.get("copytruncate") or True:
                        sess.vfs.write(f, "")
                    if any("httpd" in x or "nginx" in x for x in pats):
                        out.append("running postrotate script")
    return join(out)


@soft_command("sosreport", "sos", help="Genera un informe sos para soporte de Red Hat/Oracle/Debian", area=A_ADV,
              usage="sos report --batch [--case-id 01234567] [-o plugins] | sosreport --batch")
def sosreport(sess, args, stdin):
    need_family(sess, "sos", ("rhel", "debian"), "en SUSE usa supportconfig")
    if args and args[0] in ("report", "rep"):
        args = args[1:]
    elif args and args[0] in ("clean", "collect"):
        raise Fail(f"sos {args[0]}: (simulador) sólo 'sos report'")
    need_root(sess, "You must run sos report as root")
    case = None
    if "--case-id" in args:
        i = args.index("--case-id")
        case = args[i + 1] if i + 1 < len(args) else None
    for a in args:
        if a.startswith("--case-id="):
            case = a.split("=", 1)[1]
    batch = "--batch" in args or not sess.interactive
    out = ["", "sos report (version 4.7.1)", "", "This command will collect diagnostic and configuration information from", "this Red Hat Enterprise Linux system and installed applications.", "",
           "An archive containing the collected information will be generated in", "/var/tmp/ and may be provided to a Red Hat support", "representative.", ""]
    if not batch:
        try:
            sess.readline("Press ENTER to continue, or CTRL-C to quit.\n")
        except EOFError:
            pass
    plugins = ["block", "boot", "cgroups", "chrony", "date", "devicemapper", "dnf", "filesys", "firewalld", "hardware", "host", "kernel", "logs",
               "lvm2", "memory", "multipath", "networking", "networkmanager", "process", "rpm", "selinux", "services", "ssh", "sssd", "systemd", "tuned", "xfs"]
    if "-o" in args:
        plugins = args[args.index("-o") + 1].split(",")
    stamp = now().strftime("%Y-%m-%d")
    name = f"sosreport-{hostname(sess)}-{case + '-' if case else ''}{stamp}-{sha(stamp + hostname(sess), 6)}"
    out += [" Setting up archive ...", " Setting up plugins ...", f" Running plugins. Please wait ...", "", "  Starting 1/1   " + plugins[0], ""]
    out += [f"  Finishing plugins              [Running: {plugins[-1]}]", "", "  Finished running plugins", "Creating compressed archive...", "",
            f"Your sos report has been generated and saved in:\n\t/var/tmp/{name}.tar.xz", "", f" Size\t{random.randint(9, 40)}.{random.randint(10, 99)}MiB",
            " Owner\troot", f" sha256\t{sha(name, 40)}{sha(name[::-1], 24)}", "", "Please send this file to your support representative."]
    sess.vfs.write(f"/var/tmp/{name}.tar.xz", f"[sos report de {hostname(sess)}: {', '.join(plugins)}]\n", make_parents=True)
    sess.vfs.write(f"/var/tmp/{name}.tar.xz.sha256", f"{sha(name, 40)}{sha(name[::-1], 24)}\n", make_parents=True)
    return join(out)


@soft_command("supportconfig", help="Recoge información de soporte (SUSE)", area=A_ADV, usage="supportconfig [-R /var/log]")
def supportconfig(sess, args, stdin):
    need_family(sess, "supportconfig", ("suse",), "en RHEL usa sos report")
    need_root(sess, "supportconfig: must be root")
    name = f"scc_{hostname(sess)}_{now().strftime('%y%m%d_%H%M')}"
    sess.vfs.write(f"/var/log/{name}.txz", "[supportconfig]\n", make_parents=True)
    return join(["=" * 77, "          Support Utilities - Supportconfig", "              Script Version: 3.2.7-150500", "=" * 77, "",
                 "Gathering system information", "  Basic Server Health Check...                      Done", "  RPM Database...                                    Done",
                 "  Basic Environment...                               Done", "  System Modules...                                  Done", "  Memory Details...                                  Done",
                 "  Disk I/O...                                        Done", "  LVM...                                             Done", "  SAP...                                             Done",
                 "", "Creating Tar Ball", "", f"==[ DONE ]===================================================================", f"  Log file tar ball: /var/log/{name}.txz",
                 f"  Log file size:     {random.randint(4, 20)}M", f"  Log file md5sum:   {sha(name, 32)}", "=" * 77])


# ====================================================================== auditd
@soft_command("auditctl", help="Reglas del sistema de auditoría (auditd)", area=A_SEC,
              usage="auditctl -l | auditctl -s | auditctl -w /etc/ssh/sshd_config -p wa -k sshd_config | auditctl -D")
def auditctl(sess, args, stdin):
    need_family(sess, "auditctl", ("rhel", "suse"))
    st = hs(sess)
    need_root(sess, "You must be root to run this program.")
    if not args or args[0] == "-l":
        return join(st["audit_rules"]) if st["audit_rules"] else "No rules"
    if args[0] == "-s":
        return f"enabled 1\nfailure 1\npid 690\nrate_limit 0\nbacklog_limit 8192\nlost 0\nbacklog 0\nbacklog_wait_time 60000\nbacklog_wait_time_actual 0\nloginuid_immutable 0 unlocked"
    if args[0] == "-D":
        st["audit_rules"] = []
        return "No rules"
    if args[0] in ("-w", "-W"):
        path = args[1] if len(args) > 1 else None
        if not path:
            raise Fail("option requires an argument -- 'w'")
        perm = args[args.index("-p") + 1] if "-p" in args else "rwxa"
        key = args[args.index("-k") + 1] if "-k" in args else None
        rule = f"-w {path} -p {perm}" + (f" -k {key}" if key else "")
        if args[0] == "-w":
            if rule in st["audit_rules"]:
                raise Fail("Error sending add rule data request (Rule exists)")
            st["audit_rules"].append(rule)
            st["audit_events"].append({"type": "SYSCALL", "key": key or "(null)", "path": path})
        else:
            st["audit_rules"] = [r for r in st["audit_rules"] if not r.startswith(f"-w {path} ")]
        return ""
    if args[0] == "-a":
        rule = " ".join(args)
        st["audit_rules"].append(rule)
        return ""
    if args[0] == "-e":
        return f"enabled {args[1] if len(args) > 1 else 1}\nfailure 1\npid 690"
    raise Fail(f"auditctl: (simulador) opción no soportada {args[0]}")


@soft_command("ausearch", help="Busca eventos en el log de auditoría", area=A_SEC, usage="ausearch -m AVC -ts recent | ausearch -k identity -i")
def ausearch(sess, args, stdin):
    need_family(sess, "ausearch", ("rhel", "suse"))
    need_root(sess, "Error opening /var/log/audit/audit.log (Permission denied)")
    st = hs(sess)
    m = args[args.index("-m") + 1].upper() if "-m" in args else None
    k = args[args.index("-k") + 1] if "-k" in args else None
    out = []
    if m in (None, "AVC", "USER_AVC") and not k and st.get("selinux"):
        for line in _avc_lines(st):
            out += ["----", f"time->{now().strftime('%a %b %d %H:%M:%S %Y')}", line]
    for i, e in enumerate(st["audit_events"]):
        if e.get("type") == "SYSCALL" and (k is None and m in (None, "SYSCALL") or e["key"] == k):
            out += ["----", f"time->{now().strftime('%a %b %d %H:%M:%S %Y')}",
                    f"type=PATH msg=audit({1765900500 + i}.100:{3300 + i}): item=0 name=\"{e['path']}\" inode={40000 + i} dev=fd:00 mode=0100644 ouid=0 ogid=0 rdev=00:00 nametype=NORMAL",
                    f"type=SYSCALL msg=audit({1765900500 + i}.100:{3300 + i}): arch=c000003e syscall=257 success=yes exit=3 a0=ffffff9c items=1 ppid=2001 pid={5000 + i} "
                    f"auid=1000 uid=0 gid=0 euid=0 comm=\"vi\" exe=\"/usr/bin/vi\" subj=unconfined_u:unconfined_r:unconfined_t:s0-s0:c0.c1023 key=\"{e['key']}\""]
    if not out:
        return Result("", "<no matches>", 1)
    return join(out)


@soft_command("aureport", help="Informes resumen de auditd", area=A_SEC, usage="aureport --summary | aureport -au | aureport --avc")
def aureport(sess, args, stdin):
    need_family(sess, "aureport", ("rhel", "suse"))
    need_root(sess, "Error opening /var/log/audit/audit.log (Permission denied)")
    st = hs(sess)
    avcs = sum(1 for e in st["audit_events"] if e.get("type") == "AVC")
    if "--avc" in args:
        return join(["", "AVC Report", "===============================================================", "# date time comm subj syscall class permission obj result event",
                     "==============================================================="] +
                    [f"{i + 1}. {now().strftime('%m/%d/%Y %H:%M:%S')} httpd system_u:system_r:httpd_t:s0 49 {e['tclass']} {e['perm']} {e['tcontext']} denied {1201 + i}"
                     for i, e in enumerate(e for e in st["audit_events"] if e.get("type") == "AVC")])
    if "-au" in args:
        return join(["", "Authentication Report", "============================================", "# date time acct host term exe success event",
                     "============================================", f"1. {now().strftime('%m/%d/%Y %H:%M:%S')} root 10.10.0.20 ssh /usr/sbin/sshd yes 1180"])
    return join(["", "Summary Report", "======================", f"Range of time in logs: {now().strftime('%m/%d/%Y')} 00:00:01.000 - {now().strftime('%m/%d/%Y %H:%M:%S')}.000",
                 f"Number of changes in configuration: {len(st['audit_rules']) + 3}", "Number of changes to accounts, groups, or roles: 2", "Number of logins: 14",
                 "Number of failed logins: 3", "Number of authentications: 22", "Number of failed authentications: 1", "Number of users: 3", "Number of terminals: 6",
                 "Number of host names: 2", "Number of executables: 18", f"Number of AVC's: {avcs}", "Number of anomaly events: 0",
                 f"Number of keys: {len({e.get('key') for e in st['audit_events'] if e.get('key')})}", f"Number of events: {412 + len(st['audit_events'])}"])


# ====================================================================== crypto-policies / FIPS
@soft_command("update-crypto-policies", help="Política criptográfica del sistema (RHEL 8+/OL8+)", area=A_SEC,
              usage="update-crypto-policies --show | update-crypto-policies --set FUTURE | --set DEFAULT:SHA1")
def update_crypto_policies(sess, args, stdin):
    need_family(sess, "update-crypto-policies", ("rhel",))
    st = hs(sess)
    if "--show" in args or not args:
        return st["crypto"]
    if "--set" in args:
        need_root(sess, "Could not write /etc/crypto-policies/config: Permission denied")
        i = args.index("--set")
        pol = args[i + 1] if i + 1 < len(args) else ""
        base = pol.split(":")[0]
        if base not in ("DEFAULT", "LEGACY", "FUTURE", "FIPS", "EMPTY"):
            raise Fail(f"Unknown policy `{base}`")
        subs = pol.split(":")[1:]
        for s in subs:
            if s not in ("SHA1", "AD-SUPPORT", "NO-SHA1", "NO-CAMELLIA", "OSPP", "ECDHE-ONLY", "NO-ENFORCE-EMS"):
                raise Fail(f"Unknown policy `{s}`")
        st["crypto"] = pol
        sess.vfs.write("/etc/crypto-policies/config", pol + "\n", make_parents=True)
        return "Setting system policy to " + pol + "\nNote: System-wide crypto policies are applied on application start-up.\nIt is recommended to restart the system for the change of policies\nto fully take place."
    if "--check" in args or "--is-applied" in args:
        return "The configured policy is applied"
    raise Fail("usage: update-crypto-policies [--set POLICY | --show | --is-applied | --check]")


@soft_command("fips-mode-setup", help="Activa/consulta el modo FIPS 140 (RHEL 8/9)", area=A_SEC, usage="fips-mode-setup --check | fips-mode-setup --enable")
def fips_mode_setup(sess, args, stdin):
    need_family(sess, "fips-mode-setup", ("rhel",))
    st = hs(sess)
    if "--check" in args:
        return "FIPS mode is enabled." if st["fips"] and st.get("boots", 0) > st.get("fips_boot", 0) else \
            ("FIPS mode is enabled.\nInitramfs fips module is enabled.\nThe current crypto policy (FIPS) is based on the FIPS policy.\n(pendiente de reinicio)" if st["fips"] else "FIPS mode is disabled.")
    if "--enable" in args:
        need_root(sess, "fips-mode-setup: must be root")
        st["fips"] = True
        st["fips_boot"] = st.get("boots", 0)
        st["crypto"] = "FIPS"
        return "Kernel initramdisks are being regenerated. This might take some time.\nSetting system policy to FIPS\nFIPS mode will be enabled.\nPlease reboot the system for the setting to take effect."
    if "--disable" in args:
        need_root(sess, "fips-mode-setup: must be root")
        st["fips"] = False
        st["crypto"] = "DEFAULT"
        return "Setting system policy to DEFAULT\nFIPS mode will be disabled.\nPlease reboot the system for the setting to take effect."
    raise Fail("Usage: fips-mode-setup [--enable|--disable|--check|--is-enabled]")


# ====================================================================== Active Directory: realm, ldapsearch, kinit, getent
AD_USERS = {
    "jdoe": {"cn": "John Doe", "title": "SRE", "mail": "jdoe@corp.example.com", "groups": ["linux-admins", "Domain Users"], "uid": 1840001104},
    "asmith": {"cn": "Ana Smith", "title": "DBA", "mail": "asmith@corp.example.com", "groups": ["dba", "Domain Users"], "uid": 1840001105},
    "lrovira": {"cn": "Luis Rovira", "title": "Platform Engineer", "mail": "lrovira@corp.example.com", "groups": ["linux-admins", "devops", "Domain Users"], "uid": 1840001106},
    "svc_backup": {"cn": "svc_backup", "title": "Service account", "mail": "", "groups": ["Backup Operators"], "uid": 1840001201},
    "svc_ldap": {"cn": "svc_ldap", "title": "Service account", "mail": "", "groups": ["Domain Users"], "uid": 1840001202},
    "Administrator": {"cn": "Administrator", "title": "", "mail": "", "groups": ["Domain Admins", "Enterprise Admins"], "uid": 1840000500},
}
AD_GROUPS = {"linux-admins": 1840001001, "dba": 1840001002, "devops": 1840001003, "Domain Users": 1840000513, "Domain Admins": 1840000512,
             "Backup Operators": 1840000551, "Enterprise Admins": 1840000519}


@soft_command("realm", help="Une el servidor a Active Directory (realmd/sssd)", area=A_SEC,
              usage=f"realm discover {DOMAIN} | echo 'PASS' | realm join -U Administrator {DOMAIN} | realm list | realm permit -g linux-admins | realm leave")
def realm(sess, args, stdin):
    need_family(sess, "realm", ("rhel", "debian", "suse"))
    if _is_server(sess) and family(sess) == "rhel" and "realmd" not in _installed(sess):
        not_found(sess, "realm", "dnf install -y realmd sssd adcli oddjob-mkhomedir krb5-workstation")
    st = hs(sess)
    if not args:
        raise Fail("Usage: realm [discover|join|leave|list|permit|deny] ...")
    verb = args[0]
    rest = [a for a in args[1:] if not a.startswith("-")]
    if verb == "discover":
        d = (rest[0] if rest else DOMAIN).lower()
        if d != DOMAIN:
            raise Fail(f"realm: No such realm found: {d}", 1)
        return join([DOMAIN, "  type: kerberos", f"  realm-name: {DOMAIN.upper()}", f"  domain-name: {DOMAIN}",
                     f"  configured: {'kerberos-member' if st['realm'] else 'no'}", "  server-software: active-directory", "  client-software: sssd",
                     "  required-package: oddjob", "  required-package: oddjob-mkhomedir", "  required-package: sssd", "  required-package: adcli",
                     "  required-package: samba-common-tools"])
    if verb == "list":
        if not st["realm"]:
            return ""
        r = st["realm"]
        return join([DOMAIN, "  type: kerberos", f"  realm-name: {DOMAIN.upper()}", f"  domain-name: {DOMAIN}", "  configured: kerberos-member",
                     "  server-software: active-directory", "  client-software: sssd", "  required-package: oddjob", "  required-package: sssd",
                     "  login-formats: %U@" + DOMAIN, f"  login-policy: {'allow-permitted-logins' if r['permit'] else 'allow-realm-logins'}"] +
                    [f"  permitted-groups: {', '.join(r['permit'])}"] * bool(r["permit"]))
    need_root(sess, "realm: Couldn't connect to realm service: Not authorized")
    if verb == "join":
        if st["realm"]:
            raise Fail("realm: Already joined to this domain", 1)
        user = args[args.index("-U") + 1] if "-U" in args else "Administrator"
        pw = stdin.strip() if stdin else sess.read_secret(f"Password for {user}: ")
        if user != "Administrator" or pw != AD_ADMIN_PASS:
            raise Fail("realm: Couldn't join realm: Insufficient permissions to join the domain", 1)
        st["realm"] = {"permit": []}
        svcs = sess.state["services"][sess.host_key()]
        svcs["sssd"] = "active"
        return ""
    if verb == "leave":
        if not st["realm"]:
            raise Fail("realm: Couldn't find a configured realm", 1)
        st["realm"] = None
        sess.state["services"][sess.host_key()]["sssd"] = "inactive"
        return ""
    if verb in ("permit", "deny"):
        if not st["realm"]:
            raise Fail("realm: Couldn't find a configured realm", 1)
        if verb == "permit" and "-g" in args:
            st["realm"]["permit"] = sorted(set(st["realm"]["permit"]) | set(rest))
        elif verb == "deny" and "--all" in args:
            st["realm"]["permit"] = []
        return ""
    raise Fail(f"realm: Invalid command: {verb}")


def _ldap_filter(flt):
    """Devuelve predicado(entry) para filtros LDAP sencillos."""
    flt = flt.strip()
    if not flt:
        return lambda e: True
    if flt.startswith("(") and flt.endswith(")"):
        inner = flt[1:-1]
        if inner[:1] in "&|!":
            op, body = inner[0], inner[1:]
            parts, depth, cur = [], 0, ""
            for ch in body:
                cur += ch
                if ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        parts.append(cur)
                        cur = ""
            preds = [_ldap_filter(p) for p in parts]
            if op == "&":
                return lambda e: all(p(e) for p in preds)
            if op == "|":
                return lambda e: any(p(e) for p in preds)
            return lambda e: not preds[0](e)
        flt = inner
    k, _, v = flt.partition("=")
    k = k.lower()
    rx = re.compile("^" + re.escape(v).replace("\\*", ".*") + "$", re.I)
    return lambda e: any(rx.match(str(x)) for kk, vals in e.items() if kk.lower() == k for x in (vals if isinstance(vals, list) else [vals]))


def _ldap_entries():
    out = []
    for u, d in AD_USERS.items():
        ou = "OU=Service Accounts" if u.startswith("svc_") else "CN=Users" if u == "Administrator" else "OU=Staff"
        out.append({"dn": f"CN={d['cn']},{ou},DC=corp,DC=example,DC=com", "objectClass": ["top", "person", "organizationalPerson", "user"],
                    "cn": d["cn"], "sAMAccountName": u, "userPrincipalName": f"{u}@{DOMAIN}", "title": d["title"], "mail": d["mail"],
                    "memberOf": [f"CN={g},OU=Groups,DC=corp,DC=example,DC=com" for g in d["groups"]], "uidNumber": d["uid"],
                    "userAccountControl": "66048" if u.startswith("svc_") else "512"})
    for g, gid in AD_GROUPS.items():
        out.append({"dn": f"CN={g},OU=Groups,DC=corp,DC=example,DC=com", "objectClass": ["top", "group"], "cn": g, "sAMAccountName": g,
                    "member": [f"CN={d['cn']},OU=Staff,DC=corp,DC=example,DC=com" for u, d in AD_USERS.items() if g in d["groups"]], "gidNumber": gid})
    return out


@soft_command("ldapsearch", help="Consultas LDAP (Active Directory / OpenLDAP)", area=A_SEC,
              usage="ldapsearch -x -H ldap://win2022-dc01.corp.example.com -D svc_ldap@corp.example.com -w PASS -b 'DC=corp,DC=example,DC=com' '(sAMAccountName=jdoe)' cn mail memberOf")
def ldapsearch(sess, args, stdin):
    if _is_server(sess) and family(sess) == "rhel" and "openldap-clients" not in _installed(sess):
        not_found(sess, "ldapsearch", "dnf provides '*/ldapsearch'")
    pos, o, _ = parse_flags(args, values={"H": ["-H"], "h": ["-h"], "D": ["-D"], "w": ["-w"], "b": ["-b"], "s": ["-s"], "Y": ["-Y"], "z": ["-z"], "y": ["-y"]},
                            bools={"x": ["-x"], "LLL": ["-LLL"], "LL": ["-LL"], "W": ["-W"], "Z": ["-Z", "-ZZ"], "v": ["-v"], "N": ["-N"]}, cmd="ldapsearch")
    uri = o["H"] or (f"ldap://{o['h']}" if o["h"] else None)
    if not uri:
        raise Fail("ldap_sasl_bind(SIMPLE): Can't contact LDAP server (-1)", 255)
    host = re.sub(r"^ldaps?://", "", uri).split(":")[0].split("/")[0]
    if host not in ("win2022-dc01", f"win2022-dc01.{DOMAIN}", WIN["win2022-dc01"]["ip"], DOMAIN):
        raise Fail("ldap_sasl_bind(SIMPLE): Can't contact LDAP server (-1)", 255)
    if sess.host["type"] == "workstation":
        raise Fail("ldap_sasl_bind(SIMPLE): Can't contact LDAP server (-1)\n(simulador: el DC sólo es alcanzable desde la red del laboratorio: ssh root@rhel9-app01)", 255)
    pw = o["w"]
    if o["W"]:
        pw = stdin.strip() if stdin else sess.read_secret("Enter LDAP Password: ")
    if o["y"]:
        pw = sess.vfs.read(sess.path(o["y"])).strip()
    authed = False
    if o["Y"] == "GSSAPI":
        if not hs(sess).get("krb"):
            raise Fail("SASL/GSSAPI authentication started\nldap_sasl_interactive_bind: Local error (-2)\n\tadditional info: SASL(-1): generic failure: GSSAPI Error: "
                       "Unspecified GSS failure.  Minor code may provide more information (No Kerberos credentials available (default cache: KCM:))", 254)
        authed = True
    elif o["D"]:
        if o["D"] not in (LDAP_BIND[0], LDAP_BIND[1], "svc_ldap", f"Administrator@{DOMAIN}") or pw not in (LDAP_BIND[2], AD_ADMIN_PASS):
            raise Fail("ldap_bind: Invalid credentials (49)\n\tadditional info: 80090308: LdapErr: DSID-0C090447, comment: AcceptSecurityContext error, data 52e, v4563", 49)
        authed = True
    base = (o["b"] or "").lower()
    if not authed:
        if o["s"] == "base" and not base:
            return join(["dn:", "domainFunctionality: 7", "forestFunctionality: 7", f"defaultNamingContext: DC=corp,DC=example,DC=com",
                         f"dnsHostName: win2022-dc01.{DOMAIN}", "supportedLDAPVersion: 3", "supportedSASLMechanisms: GSSAPI", "supportedSASLMechanisms: GSS-SPNEGO"])
        raise Fail("ldap_search_ext: Operations error (1)\n\tadditional info: 000004DC: LdapErr: DSID-0C090A5C, comment: In order to perform this operation "
                   "a successful bind must be completed on the connection., data 0, v4563", 1)
    flt = next((p for p in pos if p.startswith("(") or "=" in p), "(objectClass=*)")
    attrs = [p for p in pos if p != flt]
    pred = _ldap_filter(flt)
    res = [e for e in _ldap_entries() if e["dn"].lower().endswith(base) and pred(e)]
    if o["z"]:
        res = res[:int(o["z"])]
    out = []
    if not o["LLL"]:
        out += ["# extended LDIF", "#", "# LDAPv3", f"# base <{o['b']}> with scope subtree", f"# filter: {flt}", f"# requesting: {' '.join(attrs) or 'ALL'}", "#", ""]
    for e in res:
        if not o["LLL"]:
            out.append(f"# {e['cn']}, {e['dn'].split(',', 1)[1].split(',DC=')[0].split('=')[-1]}, corp.example.com")
        out.append(f"dn: {e['dn']}")
        for k, v in e.items():
            if k == "dn" or (attrs and k.lower() not in [a.lower() for a in attrs] and "*" not in attrs):
                continue
            for x in (v if isinstance(v, list) else [v]):
                if x != "":
                    out.append(f"{k}: {x}")
        out.append("")
    if not o["LLL"]:
        out += ["# search result", "search: 2", "result: 0 Success", "", f"# numResponses: {len(res) + 1}", f"# numEntries: {len(res)}"]
    return join(out)


@soft_command("kinit", help="Obtiene un ticket Kerberos", area=A_SEC, usage=f"kinit Administrator@{DOMAIN.upper()}")
def kinit(sess, args, stdin):
    st = hs(sess)
    princ = next((a for a in args if not a.startswith("-")), None) or "Administrator"
    if "@" not in princ:
        princ += "@" + DOMAIN.upper()
    user = princ.split("@")[0]
    if princ.split("@")[1] != DOMAIN.upper():
        raise Fail(f"kinit: Cannot find KDC for realm \"{princ.split('@')[1]}\" while getting initial credentials")
    if not _is_server(sess):
        raise Fail(f"kinit: Cannot contact any KDC for realm '{DOMAIN.upper()}' while getting initial credentials\n(simulador: hazlo desde un servidor del laboratorio)")
    pw = stdin.strip() if stdin else sess.read_secret(f"Password for {princ}: ")
    ok = (user == "Administrator" and pw == AD_ADMIN_PASS) or (user == "svc_ldap" and pw == LDAP_BIND[2])
    if not ok:
        raise Fail(f"kinit: Password incorrect while getting initial credentials")
    st["krb"] = princ
    return ""


@soft_command("klist", help="Muestra los tickets Kerberos", area=A_SEC, usage="klist")
def klist(sess, args, stdin):
    st = hs(sess)
    if not st.get("krb"):
        raise Fail("klist: Credentials cache 'KCM:0' not found", 1)
    n = now()
    return join(["Ticket cache: KCM:0", f"Default principal: {st['krb']}", "", "Valid starting       Expires              Service principal",
                 f"{n.strftime('%m/%d/%y %H:%M:%S')}  {n.strftime('%m/%d/%y')} {(n.hour + 10) % 24:02d}:{n.strftime('%M:%S')}  krbtgt/{DOMAIN.upper()}@{DOMAIN.upper()}",
                 f"\trenew until {n.strftime('%m/%d/%y %H:%M:%S')}"])


@soft_command("kdestroy", help="Borra los tickets Kerberos", area=A_SEC)
def kdestroy(sess, args, stdin):
    hs(sess)["krb"] = None
    return ""


@soft_command("getent", help="Consulta bases NSS (passwd, group, hosts)", area=A_SEC, usage="getent passwd jdoe@corp.example.com | getent hosts rhel8-db01 | getent group linux-admins@corp.example.com")
def getent(sess, args, stdin):
    if not args:
        raise Fail("Usage: getent [OPTION...] database [key ...]")
    db, keys = args[0], args[1:]
    realm_on = _is_server(sess) and hs(sess).get("realm")
    if db == "hosts" or db == "ahosts":
        out = []
        for k in keys or list(LAB) + list(WIN):
            n = lab_lookup(k)
            if n:
                out.append(f"{LAB[n]['ip']:<15} {n}.lab.local {n}")
            elif k in WIN:
                out.append(f"{WIN[k]['ip']:<15} {k}.{DOMAIN} {k}")
            elif k in ("localhost",):
                out.append("::1             localhost")
        return Result(join(out), "", 0 if out else 2)
    if db == "passwd":
        base = {"root": "root:x:0:0:root:/root:/bin/bash"}
        if sess.host["type"] == "workstation":
            base[sess.username] = f"{sess.username}:x:1000:1000::/home/{sess.username}:/bin/bash"
        out, rc = [], 0
        for k in keys or list(base):
            if k in base:
                out.append(base[k])
                continue
            u = k.split("@")[0]
            if realm_on and u in AD_USERS and (k.endswith("@" + DOMAIN) or "@" not in k):
                d = AD_USERS[u]
                out.append(f"{u}@{DOMAIN}:*:{d['uid']}:{AD_GROUPS['Domain Users']}:{d['cn']}:/home/{u}@{DOMAIN}:/bin/bash")
            else:
                rc = 2
        return Result(join(out), "", rc)
    if db == "group":
        out, rc = [], 0
        for k in keys or ["root"]:
            g = k.split("@")[0]
            if k == "root":
                out.append("root:x:0:")
            elif realm_on and g in AD_GROUPS:
                out.append(f"{g}@{DOMAIN}:*:{AD_GROUPS[g]}:" + ",".join(f"{u}@{DOMAIN}" for u, d in AD_USERS.items() if g in d["groups"]))
            else:
                rc = 2
        return Result(join(out), "", rc)
    raise Fail(f"Unknown database: {db}\nTry `getent --help' or `getent --usage' for more information.")


# ====================================================================== NetworkManager: nmcli / nmtui
def _net(sess, cmd):
    if sess.host["type"] == "pod":
        not_found(sess, cmd)
    st = hs(sess)
    if not st["net"]["nm"]:
        raise Fail("Error: NetworkManager is not running." + (" (SLES usa wicked: wicked show all)" if family(sess) == "suse" else
                                                               " (Debian usa ifupdown: /etc/network/interfaces)" if _is_server(sess) else " (Ubuntu usa netplan)"), 8)
    return st["net"]


def _dev_state(net, dev):
    con = next((n for n, c in net["cons"].items() if c.get("ifname") == dev and c.get("active")), None)
    if dev == "lo":
        return "connected (externally)", con
    return ("connected", con) if con else ("disconnected", None)


@soft_command("nmcli", help="NetworkManager: conexiones, dispositivos, VLAN, bonding (RHEL/OL)", area=A_ADV,
              usage="nmcli device status | nmcli con show | nmcli con add type bond con-name bond0 ifname bond0 bond.options mode=active-backup | "
                    "nmcli con add type vlan con-name vlan100 dev ens224 id 100 ipv4.method manual ipv4.addresses 10.30.0.11/24 | nmcli con up NAME")
def nmcli(sess, args, stdin):
    net = _net(sess, "nmcli")
    terse = False
    fields = None
    while args and args[0].startswith("-"):
        if args[0] in ("-t", "--terse"):
            terse = True
            args = args[1:]
        elif args[0] in ("-f", "--fields") and len(args) > 1:
            fields = args[1].split(",")
            args = args[2:]
        elif args[0] in ("-p", "--pretty", "-a", "--ask", "-w"):
            args = args[2:] if args[0] == "-w" else args[1:]
        else:
            break
    obj = args[0] if args else ""
    rest = args[1:]
    devs, cons = net["devs"], net["cons"]
    def tbl(h, rows):
        if terse:
            return join(":".join(str(x) for x in r) for r in rows)
        return table(h, rows, "  ")
    if not obj:
        lines = []
        for d, info in devs.items():
            stt, con = _dev_state(net, d)
            lines.append(f"{d}: {stt}{' to ' + con if con else ''}\n        \"{'VMware VMXNET3' if info['type'] == 'ethernet' else info['type']}\"\n        {info['type']}, {info['mac'].upper()}")
            if con and cons[con].get("ipv4.addresses"):
                lines.append(f"        inet4 {cons[con]['ipv4.addresses']}")
        return join(lines + ["", f"DNS configuration:\n        servers: 10.20.0.22\n        domains: {DOMAIN}"])
    if obj in ("g", "general"):
        return tbl(["STATE", "CONNECTIVITY", "WIFI-HW", "WIFI", "WWAN-HW", "WWAN"], [["connected", "full", "missing", "enabled", "missing", "enabled"]])
    if obj in ("d", "dev", "device"):
        sub = rest[0] if rest else "status"
        if sub in ("status", "s"):
            rows = [[d, i["type"], *_dev_state(net, d)] for d, i in devs.items()]
            rows = [[r[0], r[1], r[2], r[3] or "--"] for r in rows]
            return tbl(["DEVICE", "TYPE", "STATE", "CONNECTION"], rows)
        if sub in ("show", "sh"):
            out = []
            for d in ([rest[1]] if len(rest) > 1 else list(devs)):
                if d not in devs:
                    raise Fail(f"Error: Device '{d}' not found.", 10)
                stt, con = _dev_state(net, d)
                c = cons.get(con, {})
                out += [f"GENERAL.DEVICE:                         {d}", f"GENERAL.TYPE:                           {devs[d]['type']}",
                        f"GENERAL.HWADDR:                         {devs[d]['mac'].upper()}", f"GENERAL.MTU:                            {1500 if d != 'lo' else 65536}",
                        f"GENERAL.STATE:                          {100 if con else 30} ({stt})", f"GENERAL.CONNECTION:                     {con or '--'}",
                        f"IP4.ADDRESS[1]:                         {c.get('ipv4.addresses', '--') if con else '--'}",
                        f"IP4.GATEWAY:                            {c.get('ipv4.gateway') or '--'}", ""]
            return join(out)
        if sub in ("connect", "disconnect", "reapply"):
            need_root(sess, "Error: Not authorized")
            d = rest[1] if len(rest) > 1 else ""
            if d not in devs:
                raise Fail(f"Error: Device '{d}' not found.", 10)
            if sub == "disconnect":
                for c in cons.values():
                    if c.get("ifname") == d:
                        c["active"] = False
                return f"Device '{d}' successfully disconnected."
            for c in cons.values():
                if c.get("ifname") == d:
                    c["active"] = True
                    return f"Device '{d}' successfully activated with '{c['uuid']}'."
            raise Fail(f"Error: Connection activation failed: No suitable connection found.", 4)
        raise Fail(f"Error: argument '{sub}' not understood. Try passing --help instead.", 2)
    if obj in ("c", "con", "connection"):
        sub = rest[0] if rest else "show"
        rest2 = rest[1:]
        if sub in ("show", "s"):
            if rest2 and rest2[0] != "--active":
                n = rest2[0]
                if n not in cons:
                    raise Fail(f"Error: {n} - no such connection profile.", 10)
                c = cons[n]
                keys = ["connection.id", "connection.uuid", "connection.type", "connection.interface-name", "connection.autoconnect"] + \
                    sorted(k for k in c if "." in k)
                vals = {"connection.id": n, "connection.uuid": c["uuid"], "connection.type": c["type"], "connection.interface-name": c.get("ifname", "--"),
                        "connection.autoconnect": c.get("autoconnect", "yes"), **c}
                if fields:
                    keys = [k for k in keys if any(k.startswith(f) for f in fields)]
                if terse:
                    return join(f"{k}:{vals.get(k, '')}" for k in keys)
                return join(f"{k + ':':<40}{vals.get(k) or '--'}" for k in keys) + \
                    (f"GENERAL.STATE:                          activated\nIP4.ADDRESS[1]:                         {c.get('ipv4.addresses')}\n" if c.get("active") else "")
            rows = [[n, c["uuid"], {"802-3-ethernet": "ethernet"}.get(c["type"], c["type"]), c.get("ifname") if c.get("active") else "--"]
                    for n, c in cons.items() if "--active" not in rest2 or c.get("active")]
            return tbl(["NAME", "UUID", "TYPE", "DEVICE"], rows)
        need_root(sess, "Error: Failed to add/activate new connection: Not authorized to control networking.")
        if sub in ("add", "a"):
            kv = _nm_kv(rest2)
            typ = kv.pop("type", None)
            if not typ:
                raise Fail("Error: connection type is required.", 2)
            typ = {"ethernet": "802-3-ethernet", "bond-slave": "802-3-ethernet", "ethernet-slave": "802-3-ethernet"}.get(typ, typ)
            if typ not in ("802-3-ethernet", "vlan", "bond", "team", "bridge"):
                raise Fail(f"Error: invalid connection type; '{typ}' not among [ethernet, vlan, bond, team, bridge, wifi, ...].", 2)
            ifname = kv.pop("ifname", None) or kv.pop("connection.interface-name", None)
            dev = kv.pop("dev", None) or kv.pop("vlan.parent", None)
            vid = kv.pop("id", None) or kv.pop("vlan.id", None)
            if typ == "vlan":
                if not dev or not vid:
                    raise Fail("Error: 'dev' and 'id' are required for vlan connections.", 2)
                if dev not in devs:
                    raise Fail(f"Error: parent device '{dev}' not found.", 2)
                ifname = ifname or f"{dev}.{vid}"
            if not ifname:
                raise Fail("Error: 'ifname' argument is required.", 2)
            name = kv.pop("con-name", None) or kv.pop("connection.id", None) or f"{typ}-{ifname}"
            if name in cons:
                name = f"{name}-1"
            master = kv.pop("master", None) or kv.pop("controller", None)
            if kv.get("slave-type") or kv.get("port-type"):
                kv.pop("slave-type", None)
                kv.pop("port-type", None)
            mode = kv.pop("mode", None)
            c = {"type": typ, "ifname": ifname, "uuid": _uuid(name + str(len(cons))), "autoconnect": kv.pop("autoconnect", "yes"),
                 "ipv4.method": "auto" if typ != "802-3-ethernet" or not master else "disabled", "ipv4.addresses": "", "ipv4.gateway": "", "ipv4.dns": "",
                 "ipv6.method": "auto", "active": False}
            if typ == "vlan":
                c.update({"vlan.parent": dev, "vlan.id": vid})
            if typ == "bond":
                c["bond.options"] = kv.pop("bond.options", None) or f"mode={mode or 'balance-rr'}"
            if master:
                c["connection.master"] = master
                c["connection.slave-type"] = "bond"
            for k, v in kv.items():
                if k.startswith("+"):
                    c[k[1:]] = (c.get(k[1:], "") + "," + v).strip(",")
                else:
                    c[k] = v
            if c.get("ipv4.addresses") and c["ipv4.method"] == "auto":
                c["ipv4.method"] = "manual"
            cons[name] = c
            if typ in ("bond", "vlan", "bridge", "team") and ifname not in devs:
                devs[ifname] = {"type": typ, "mac": devs.get(dev or "ens224", {"mac": "00:50:56:a1:00:99"})["mac"]}
            if ifname in devs and c["autoconnect"] == "yes":
                if typ == "802-3-ethernet" and master:
                    for oc in cons.values():
                        if oc is not c and oc.get("ifname") == ifname:
                            oc["active"] = False
                    c["active"] = True
                elif typ != "802-3-ethernet" or not any(oc.get("active") for oc in cons.values() if oc.get("ifname") == ifname):
                    c["active"] = typ != "bond" or any(x.get("connection.master") in (ifname, name) for x in cons.values())
            return f"Connection '{name}' ({c['uuid']}) successfully added."
        n = rest2[0] if rest2 else ""
        if n in ("id", "uuid") and len(rest2) > 1:
            n = rest2[1]
            rest2 = rest2[1:]
        if sub not in ("reload", "load") and n not in cons:
            raise Fail(f"Error: unknown connection '{n}'.", 10)
        if sub in ("modify", "mod", "m"):
            for k, v in _nm_kv(rest2[1:]).items():
                if k.startswith("+"):
                    cons[n][k[1:]] = (cons[n].get(k[1:], "") + "," + v).strip(",")
                elif k.startswith("-"):
                    cons[n][k[1:]] = ",".join(x for x in cons[n].get(k[1:], "").split(",") if x != v)
                else:
                    cons[n][{"ipv4.address": "ipv4.addresses"}.get(k, k)] = v
            if cons[n].get("ipv4.addresses") and cons[n].get("ipv4.method") == "auto":
                pass
            cons[n]["pending"] = True
            return ""
        if sub == "up":
            c = cons[n]
            if c["ifname"] not in devs:
                raise Fail(f"Error: Connection activation failed: No suitable device found for this connection (device {c['ifname']} not available).", 4)
            if c.get("ipv4.method") == "manual" and not c.get("ipv4.addresses"):
                raise Fail("Error: Connection activation failed: ipv4.addresses: this property cannot be empty for 'method=manual'", 4)
            for oc in cons.values():
                if oc is not c and oc.get("ifname") == c["ifname"]:
                    oc["active"] = False
            c["active"] = True
            c.pop("pending", None)
            if c["type"] == "bond":
                for oc in cons.values():
                    if oc.get("connection.master") in (n, c["ifname"]):
                        oc["active"] = True
            return f"Connection successfully activated (D-Bus active path: /org/freedesktop/NetworkManager/ActiveConnection/{random.randint(5, 30)})"
        if sub == "down":
            if not cons[n].get("active"):
                raise Fail(f"Error: '{n}' is not an active connection.\nError: no active connection provided.", 10)
            if n == "ens192" and _is_server(sess):
                raise Fail("(simulador) bajar ens192 te dejaría sin acceso SSH al servidor: ¡en producción, ojo con esto! Operación cancelada.", 1)
            cons[n]["active"] = False
            return f"Connection '{n}' successfully deactivated (D-Bus active path: /org/freedesktop/NetworkManager/ActiveConnection/{random.randint(5, 30)})"
        if sub in ("delete", "del"):
            if n == "ens192" and _is_server(sess):
                raise Fail("(simulador) borrar ens192 te dejaría sin acceso SSH al servidor. Operación cancelada.", 1)
            c = cons.pop(n)
            if c["type"] in ("bond", "vlan", "bridge", "team") and not any(x.get("ifname") == c["ifname"] for x in cons.values()):
                devs.pop(c["ifname"], None)
            return f"Connection '{n}' ({c['uuid']}) successfully deleted."
        if sub in ("reload", "load"):
            return ""
        raise Fail(f"Error: argument '{sub}' not understood. Try passing --help instead.", 2)
    if obj in ("n", "networking"):
        return "enabled"
    if obj in ("r", "radio"):
        return "WIFI-HW  WIFI     WWAN-HW  WWAN\nmissing  enabled  missing  enabled"
    raise Fail(f"Error: argument '{obj}' not understood. Try passing --help instead.", 2)


def _nm_kv(toks):
    out = {}
    i = 0
    while i < len(toks):
        k = toks[i]
        v = toks[i + 1] if i + 1 < len(toks) else ""
        if k in ("bond.options",) or "." in k or k.lstrip("+-") in ("type", "con-name", "ifname", "dev", "id", "master", "controller", "slave-type", "port-type",
                                                                   "mode", "autoconnect", "ip4", "gw4", "ipv4.addresses", "ipv4.method"):
            if k == "ip4":
                k = "ipv4.addresses"
            elif k == "gw4":
                k = "ipv4.gateway"
            out[k] = v
            i += 2
        else:
            i += 1
    return out


@soft_command("nmtui", help="Interfaz de texto de NetworkManager", area=A_ADV)
def nmtui(sess, args, stdin):
    _net(sess, "nmtui")
    raise Fail("nmtui: (simulador) interfaz de pantalla completa no disponible; usa nmcli (p.ej. nmcli con show, nmcli con mod ...)", 1)


# ====================================================================== PowerShell (pwsh)
WIN_SERVICES = {
    "win2022-app01": {"W3SVC": ("Running", "World Wide Web Publishing Service"), "MSSQLSERVER": ("Running", "SQL Server (MSSQLSERVER)"),
                      "SQLSERVERAGENT": ("Stopped", "SQL Server Agent (MSSQLSERVER)"), "WinRM": ("Running", "Windows Remote Management (WS-Management)"),
                      "W32Time": ("Running", "Windows Time"), "Spooler": ("Stopped", "Print Spooler"), "wuauserv": ("Running", "Windows Update"),
                      "EventLog": ("Running", "Windows Event Log"), "WAS": ("Running", "Windows Process Activation Service")},
    "win2022-dc01": {"NTDS": ("Running", "Active Directory Domain Services"), "DNS": ("Running", "DNS Server"), "Kdc": ("Running", "Kerberos Key Distribution Center"),
                     "Netlogon": ("Running", "Netlogon"), "W32Time": ("Running", "Windows Time"), "WinRM": ("Running", "Windows Remote Management (WS-Management)"),
                     "DFSR": ("Running", "DFS Replication"), "Spooler": ("Stopped", "Print Spooler")},
}


def _win_state(sess, host):
    w = sess.state.setdefault("rhel", {}).setdefault("_windows", {})
    if host not in w:
        w[host] = {"services": {k: v[0] for k, v in WIN_SERVICES[host].items()}}
    return w[host]


def _ps_table(headers, rows):
    if not rows:
        return ""
    widths = [max(len(h), *(len(str(r[i])) for r in rows)) for i, h in enumerate(headers)]
    out = ["", " ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip(), " ".join("-" * len(h) + " " * (widths[i] - len(h)) for i, h in enumerate(headers)).rstrip()]
    out += [" ".join(str(v).ljust(widths[i]) for i, v in enumerate(r)).rstrip() for r in rows]
    return join(out + [""])


def _ps_exec(sess, script, remote=None):
    """Mini-intérprete de PowerShell: cmdlets frecuentes con tuberías simples."""
    script = script.strip().strip(";")
    m = re.match(r"(?i)invoke-command\s+(?:-computername|-cn)\s+([\w.-]+)\s+(?:-scriptblock\s+)?\{(.*)\}\s*(?:-credential\s+\S+)?$", script)
    if m:
        host = m.group(1).split(".")[0].lower()
        if host not in WIN:
            raise Fail(f"[{m.group(1)}] Connecting to remote server {m.group(1)} failed with the following error message : WinRM cannot complete the operation. "
                       "Verify that the specified computer name is valid, that the computer is accessible over the network...")
        if sess.host["type"] == "workstation":
            raise Fail(f"[{m.group(1)}] Connecting to remote server {m.group(1)} failed: The WinRM client cannot process the request (simulador: la red de laboratorio "
                       f"sólo es accesible desde un servidor Linux del lab: ssh root@rhel9-app01 y allí pwsh)")
        return _ps_exec(sess, m.group(2), remote=host)
    stmts, depth, cur = [], 0, ""
    for ch in script:  # separa sentencias por ';' fuera de llaves
        depth += (ch == "{") - (ch == "}")
        if ch == ";" and depth == 0:
            stmts.append(cur)
            cur = ""
        else:
            cur += ch
    stmts = [x.strip() for x in stmts + [cur] if x.strip()]
    if len(stmts) > 1:
        return join([o.rstrip("\n") for o in (_ps_exec(sess, x, remote) for x in stmts) if o and str(o).strip()])
    stages = [s.strip() for s in re.split(r"\|(?![^{]*\})", script) if s.strip()]
    objs, headers, kind = None, None, None
    for st in stages:
        low = st.lower()
        name = low.split()[0]
        argv = st.split()[1:]
        if name in ("get-service", "gsv"):
            if not remote:
                raise Fail("Get-Service: The term 'Get-Service' is not recognized as a name of a cmdlet, function, script file, or executable program.\n"
                           "(simulador: Get-Service sólo existe en Windows; prueba Invoke-Command -ComputerName win2022-app01 -ScriptBlock { Get-Service })")
            ws = _win_state(sess, remote)
            flt = [f.strip("'\" ") for a in argv if not a.startswith("-") for f in a.split(",") if f.strip("'\" ")]
            headers = ["Status", "Name", "DisplayName"]
            objs = [{"Status": ws["services"][n], "Name": n, "DisplayName": WIN_SERVICES[remote][n][1]} for n in sorted(ws["services"])
                    if not flt or any(re.fullmatch(f.replace("*", ".*"), n, re.I) for f in flt)]
            if flt and not objs:
                raise Fail(f"Get-Service: Cannot find any service with service name '{flt[0]}'.")
            kind = "svc"
        elif name in ("start-service", "stop-service", "restart-service", "sasv", "spsv"):
            if not remote:
                raise Fail(f"{st.split()[0]}: The term '{st.split()[0]}' is not recognized as a name of a cmdlet (sólo en Windows)")
            ws = _win_state(sess, remote)
            n = next((a.strip("'\"") for a in argv if not a.startswith("-")), None)
            match = next((k for k in ws["services"] if n and k.lower() == n.lower()), None)
            if not match:
                raise Fail(f"{st.split()[0]}: Cannot find any service with service name '{n}'.")
            ws["services"][match] = "Stopped" if name in ("stop-service", "spsv") else "Running"
            objs, headers = [], None
            if "-passthru" in low:
                headers = ["Status", "Name", "DisplayName"]
                objs = [{"Status": ws["services"][match], "Name": match, "DisplayName": WIN_SERVICES[remote][match][1]}]
        elif name in ("get-process", "ps", "gps"):
            headers = ["NPM(K)", "PM(M)", "WS(M)", "CPU(s)", "Id", "SI", "ProcessName"]
            if remote:
                plist = [("w3wp", 412.3, 2204), ("sqlservr", 3810.1, 1788), ("lsass", 61.2, 708), ("svchost", 28.4, 1012), ("System", 0.1, 4)] if remote == "win2022-app01" \
                    else [("lsass", 220.1, 708), ("dns", 95.6, 2112), ("dfsrs", 30.2, 2340), ("svchost", 28.4, 1012), ("System", 0.1, 4)]
                objs = [{"NPM(K)": 40, "PM(M)": round(ws_ / 2, 2), "WS(M)": ws_, "CPU(s)": round(ws_ / 3, 2), "Id": pid, "SI": 0, "ProcessName": n_} for n_, ws_, pid in plist]
            else:
                objs = [{"NPM(K)": 0, "PM(M)": round(p[3] * 40, 2), "WS(M)": round(p[3] * 60, 2), "CPU(s)": round(p[2] * 10, 2), "Id": p[0], "SI": 0,
                         "ProcessName": posixpath.basename(p[4].split()[0]).strip(":")} for p in _procs(sess)]
            flt = [a for a in argv if not a.startswith("-")]
            if flt:
                objs = [o_ for o_ in objs if any(re.fullmatch(f.replace("*", ".*"), o_["ProcessName"], re.I) for f in flt)]
            kind = "proc"
        elif name in ("sort-object", "sort"):
            key = next((a for a in argv if not a.startswith("-")), headers[0] if headers else None)
            k2 = next((h for h in (headers or []) if h.lower().startswith(key.lower().replace("cpu", "cpu(s)")[:3])), key)
            objs = sorted(objs or [], key=lambda o_: (o_.get(k2) if not isinstance(o_.get(k2), str) else o_.get(k2).lower()), reverse="-descending" in low or "-desc" in low)
        elif name in ("select-object", "select"):
            mm = re.search(r"-first\s+(\d+)", low)
            if mm:
                objs = (objs or [])[:int(mm.group(1))]
            props = [p for p in ",".join(a for a in argv if not a.startswith("-") and not a.isdigit()).split(",") if p]
            if props and headers:
                headers = [next((h for h in headers if h.lower() == p.lower()), p) for p in props]
        elif name in ("where-object", "where", "?"):
            mm = re.search(r"\$_\.(\w+)\s+-(eq|ne|like|gt|lt)\s+['\"]?([^'\"}]+)['\"]?", st, re.I)
            if mm:
                f, op, v = mm.group(1), mm.group(2).lower(), mm.group(3).strip()
                def ok(o_):
                    x = next((val for k, val in o_.items() if k.lower() == f.lower()), None)
                    if op == "eq":
                        return str(x).lower() == v.lower()
                    if op == "ne":
                        return str(x).lower() != v.lower()
                    if op == "like":
                        return re.fullmatch(v.replace("*", ".*"), str(x), re.I) is not None
                    try:
                        return float(x) > float(v) if op == "gt" else float(x) < float(v)
                    except (TypeError, ValueError):
                        return False
                objs = [o_ for o_ in objs or [] if ok(o_)]
        elif name in ("format-table", "ft", "out-string", "format-list", "fl"):
            if name in ("format-list", "fl") and objs:
                return join([join(f"{k:<12}: {v}" for k, v in o_.items() if not headers or k in headers) for o_ in objs])
        elif name in ("measure-object", "measure"):
            return join(["", "Count             : " + str(len(objs or [])), "Average           :", "Sum               :", "Maximum           :", "Minimum           :", "Property          :", ""])
        elif low.startswith("$psversiontable"):
            return join(["", "Name                           Value", "----                           -----", "PSVersion                      7.4.2",
                         "PSEdition                      Core", "GitCommitId                    7.4.2", f"OS                             {os_of(sess)['pretty'] if not remote else 'Microsoft Windows 10.0.20348'}",
                         f"Platform                       {'Unix' if not remote else 'Win32NT'}", "PSCompatibleVersions           {1.0, 2.0, 3.0, 4.0…}", "PSRemotingProtocolVersion      2.3",
                         "SerializationVersion           1.1.0.1", "WSManStackVersion              3.0", ""])
        elif name == "get-date":
            return now().strftime("%A, %B %d, %Y %I:%M:%S %p")
        elif name in ("get-computerinfo",):
            if remote:
                return join(["", f"WindowsProductName      : Windows Server 2022 Datacenter", "WindowsVersion          : 2009", "OsBuildNumber           : 20348",
                             f"CsName                  : {remote.upper()}", f"CsDomain                : {DOMAIN}", "OsTotalVisibleMemorySize: 33554432", ""])
            return join(["", f"OsName       : {os_of(sess)['pretty']}", f"OsVersion    : {(_sys.uname(sess, ['-r'], '') or '').strip()}", f"CsName       : {hostname(sess)}", ""])
        elif name in ("get-hotfix",):
            if not remote:
                raise Fail("Get-HotFix: The term 'Get-HotFix' is not recognized (sólo en Windows)")
            return _ps_table(["Source", "Description", "HotFixID", "InstalledBy", "InstalledOn"],
                             [[remote.upper(), "Security Update", "KB5044281", "NT AUTHORITY\\SYSTEM", "10/9/2026"], [remote.upper(), "Update", "KB5041948", "NT AUTHORITY\\SYSTEM", "9/11/2026"]])
        elif name in ("get-windowsfeature",):
            if not remote:
                raise Fail("Get-WindowsFeature: The term 'Get-WindowsFeature' is not recognized (sólo en Windows Server)")
            feats = [("Web-Server", "Web Server (IIS)", remote == "win2022-app01"), ("AD-Domain-Services", "Active Directory Domain Services", remote == "win2022-dc01"),
                     ("DNS", "DNS Server", remote == "win2022-dc01"), ("Failover-Clustering", "Failover Clustering", False), ("RSAT-AD-PowerShell", "Active Directory module for Windows PowerShell", True)]
            return _ps_table(["Display Name", "Name", "Install State"], [[("[X] " if i else "[ ] ") + d, n_, "Installed" if i else "Available"] for n_, d, i in feats])
        elif name in ("get-volume",):
            if not remote:
                raise Fail("Get-Volume: The term 'Get-Volume' is not recognized (sólo en Windows)")
            return _ps_table(["DriveLetter", "FriendlyName", "FileSystemType", "DriveType", "HealthStatus", "SizeRemaining", "Size"],
                             [["C", "", "NTFS", "Fixed", "Healthy", "41.2 GB", "126.45 GB"], ["D", "SQLData", "NTFS", "Fixed", "Healthy", "12.8 GB", "200 GB"]])
        elif name in ("get-aduser",):
            if remote != "win2022-dc01" and remote is not None:
                pass
            ident = next((a.strip("'\"") for a in argv if not a.startswith("-")), None)
            if not ident or ident not in AD_USERS:
                raise Fail(f"Get-ADUser: Cannot find an object with identity: '{ident}' under: 'DC=corp,DC=example,DC=com'.")
            d = AD_USERS[ident]
            return join(["", f"DistinguishedName : CN={d['cn']},OU=Staff,DC=corp,DC=example,DC=com", "Enabled           : True", f"GivenName         : {d['cn'].split()[0]}",
                         f"Name              : {d['cn']}", "ObjectClass       : user", f"SamAccountName    : {ident}", f"UserPrincipalName : {ident}@{DOMAIN}", ""])
        elif name in ("test-netconnection", "tnc", "test-connection"):
            tgt = next((a for a in argv if not a.startswith("-") and not a.isdigit()), "")
            port = re.search(r"-port\s+(\d+)", low)
            known = lab_lookup(tgt) or tgt.split(".")[0].lower() in WIN
            ip = LAB[lab_lookup(tgt)]["ip"] if lab_lookup(tgt) else WIN.get(tgt.split(".")[0].lower(), {}).get("ip", "0.0.0.0")
            if name == "test-connection":
                if not known:
                    raise Fail(f"Test-Connection: Testing connection to computer '{tgt}' failed: No such host is known.")
                return _ps_table(["Ping", "Source", "Address", "Latency(ms)", "Status"], [[i, hostname(sess), ip, random.randint(0, 2), "Success"] for i in range(1, 5)])
            ok = bool(known) and (not port or int(port.group(1)) in (22, 80, 443, 3389, 5985, 5986, 389, 636, 88, 1433, 1521, 5432, 8081))
            return join(["", f"ComputerName     : {tgt}", f"RemoteAddress    : {ip}", f"RemotePort       : {port.group(1) if port else ''}", f"InterfaceAlias   : ens192",
                         f"SourceAddress    : {LAB.get(sess.host.get('name', ''), {}).get('ip', '10.10.0.20')}", f"TcpTestSucceeded : {str(ok)}" if port else f"PingSucceeded    : {str(bool(known))}", ""])
        elif name in ("get-childitem", "gci", "dir", "ls"):
            p = sess.path(next((a for a in argv if not a.startswith("-")), "."))
            if not sess.vfs.exists(p):
                raise Fail(f"Get-ChildItem: Cannot find path '{p}' because it does not exist.")
            rows = []
            for n_ in sess.vfs.listdir(p) if sess.vfs.isdir(p) else [posixpath.basename(p)]:
                stt = sess.vfs.stat(posixpath.join(p, n_) if sess.vfs.isdir(p) else p)
                rows.append(["d----" if stt["is_dir"] else "-----", now().strftime("%m/%d/%Y %H:%M"), "" if stt["is_dir"] else stt["size"], n_])
            return f"\n    Directory: {p}\n" + _ps_table(["UnixMode", "LastWriteTime", "Length", "Name"], rows)
        elif name in ("get-content", "gc", "cat", "type"):
            p = sess.path(next((a for a in argv if not a.startswith("-")), ""))
            return sess.vfs.read(p, "Get-Content")
        elif name in ("write-output", "echo", "write-host"):
            return " ".join(a.strip("'\"") for a in argv)
        elif name in ("get-command", "gcm"):
            cmds = ["Get-Process", "Get-ChildItem", "Get-Content", "Get-Date", "Invoke-Command", "Test-Connection", "Test-NetConnection", "Sort-Object",
                    "Select-Object", "Where-Object", "Measure-Object", "Get-ComputerInfo", "Write-Output", "Format-List", "Format-Table"]
            return _ps_table(["CommandType", "Name", "Version", "Source"], [["Cmdlet", c, "7.0.0.0", "Microsoft.PowerShell.Management"] for c in cmds])
        elif name in ("enter-pssession", "etsn"):
            raise Fail("(simulador) sesión remota interactiva no disponible; usa Invoke-Command -ComputerName HOST -ScriptBlock { ... }")
        else:
            raise Fail(f"{st.split()[0]}: The term '{st.split()[0]}' is not recognized as a name of a cmdlet, function, script file, or executable program.\n"
                       "Check the spelling of the name, or if a path was included, verify that the path is correct and try again.")
    if objs is None:
        return ""
    if remote and headers:
        headers = headers + ["PSComputerName"]
        for o_ in objs:
            o_["PSComputerName"] = remote
    return _ps_table(headers, [[o_.get(h, "") for h in headers] for o_ in objs])


@soft_command("pwsh", "powershell", help="PowerShell 7 (cmdlets básicos y remoting a Windows Server con Invoke-Command)", area=A_WIN,
              usage="pwsh -c 'Get-Process | Sort-Object CPU -Descending | Select-Object -First 5' | "
                    "pwsh -c 'Invoke-Command -ComputerName win2022-app01 -ScriptBlock { Get-Service W3SVC }'")
def pwsh(sess, args, stdin):
    if _is_server(sess) and "pwsh" not in _installed(sess) and family(sess) == "rhel":
        not_found(sess, "pwsh", "añade el repo de Microsoft e instala: dnf config-manager --add-repo packages-microsoft-com-prod && dnf install -y pwsh")
    if args and args[0] in ("-v", "-Version", "--version"):
        return "PowerShell 7.4.2"
    if args and args[0].lower() in ("-c", "-command", "/c"):
        return _ps_exec(sess, " ".join(args[1:]))
    if args and args[0].lower() == "-file":
        text = sess.vfs.read(sess.path(args[1]), "pwsh")
        return join([_ps_exec(sess, l).rstrip("\n") for l in text.splitlines() if l.strip() and not l.strip().startswith("#")])
    if stdin.strip():
        return join([_ps_exec(sess, l).rstrip("\n") for l in stdin.splitlines() if l.strip()])
    from ._ds import repl
    print("PowerShell 7.4.2\n")

    def handler(stmt):
        return _ps_exec(sess, stmt)
    repl(sess, lambda: f"PS {sess.cwd}> ", handler)
    return ""


# ====================================================================== almacenamiento (LVM, fs, multipath, iSCSI)
from . import rhel_storage  # noqa: E402,F401  (registra pvs/vgs/lvs/lvextend/mkfs/multipath/iscsiadm... y envuelve df/lsblk/mount)
