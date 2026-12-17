"""Almacenamiento Linux: discos, LVM (pv*/vg*/lv*), sistemas de ficheros (mkfs, xfs_growfs, resize2fs), montajes,
multipath (DM-Multipath) e iSCSI. El modelo vive en hs(sess)["sto"] por host y alimenta lsblk/df/mount/blkid
(se envuelven los comandos originales de system.py: en la estación se añaden los dispositivos extra, p.ej. /dev/sdc).

Coherencia: lvextend sin -r amplía el LV pero NO el sistema de ficheros (df no cambia) hasta xfs_growfs/resize2fs;
los montajes manuales se pierden al reiniciar si no están en /etc/fstab; un logout iSCSI hace desaparecer los discos.
"""
import posixpath
import random
import re

from . import COMMANDS
from . import rhel as R
from . import system as _sys
from ..util import Fail, Result, parse_flags, table, sha
from .linux import join

A_STO = "Almacenamiento"
soft_command = R.soft_command
ISCSI_IQN = "iqn.1992-08.com.netapp:sn.4b1f2c3d:vs.7"
ISCSI_PORTALS = {"10.20.1.50": ("1030", "netapp-svm01-iscsi-a"), "10.20.1.51": ("1031", "netapp-svm01-iscsi-b")}


# ====================================================================== modelo por defecto
def _disk(size, tran="sas", vendor="VMware", model="Virtual disk", hctl="0:0:0:0", extra=False):
    return {"size": size, "type": "disk", "parent": None, "tran": tran, "vendor": vendor, "model": model, "hctl": hctl, "extra": extra}


def _part(parent, size):
    return {"size": size, "type": "part", "parent": parent}


def _fs(typ, size, used, seed):
    return {"type": typ, "size": size, "used": used, "uuid": R._uuid(seed)}


def default_storage(name):
    s = {"devs": {}, "pvs": {}, "vgs": {}, "lvs": {}, "fs": {}, "mounts": {}, "mp": {}, "iscsi": {"discovered": [], "sessions": []},
         "swap": [], "fc_down": [], "overlay": name == "workstation"}
    d, pv, vg, lv, fs, mnt = s["devs"], s["pvs"], s["vgs"], s["lvs"], s["fs"], s["mounts"]
    if name == "workstation":
        d["sdc"] = _disk(50, hctl="0:0:2:0", extra=True)
        return s
    if name not in R.LAB:
        return s

    def rhel_root(vgname, root, swap, home, used_root, used_home):
        d["sda"] = _disk(100, hctl="0:0:0:0")
        d["sda1"] = _part("sda", 1)
        d["sda2"] = _part("sda", 99)
        pv["sda2"] = vgname
        vg[vgname] = {"uuid": R._uuid(name + vgname)}
        lv[f"{vgname}/root"] = {"size": root}
        lv[f"{vgname}/swap"] = {"size": swap}
        lv[f"{vgname}/home"] = {"size": home}
        fs["/dev/sda1"] = _fs("xfs", 1, 0.31, name + "boot")
        fs[f"/dev/mapper/{vgname}-root"] = _fs("xfs", root, used_root, name + "root")
        fs[f"/dev/mapper/{vgname}-swap"] = _fs("swap", swap, 0, name + "swap")
        fs[f"/dev/mapper/{vgname}-home"] = _fs("xfs", home, used_home, name + "home")
        mnt["/"] = f"/dev/mapper/{vgname}-root"
        mnt["/boot"] = "/dev/sda1"
        mnt["/home"] = f"/dev/mapper/{vgname}-home"
        s["swap"].append(f"/dev/mapper/{vgname}-swap")

    if name == "rhel9-app01":
        rhel_root("rhel", 50, 8, 20, 45.6, 3.1)
        d["sdb"] = _disk(50, hctl="0:0:1:0")
        d["sdc"] = _disk(20, hctl="0:0:2:0")
    elif name == "rhel8-db01":
        rhel_root("rhel", 50, 16, 10, 21.4, 1.2)
        d["sdb"] = _disk(200, tran="fc", vendor="NETAPP", model="LUN C-Mode", hctl="1:0:0:0")
        d["sdc"] = _disk(200, tran="fc", vendor="NETAPP", model="LUN C-Mode", hctl="2:0:0:0")
        d["mpatha"] = {"size": 200, "type": "mpath", "parent": None}
        s["mp"]["mpatha"] = {"wwid": "3600a098038303634722b4d59614e4a46", "paths": ["sdb", "sdc"]}
        s["fc_down"] = ["sdc"]
        pv["mpatha"] = "vg_pgdata"
        vg["vg_pgdata"] = {"uuid": R._uuid(name + "vg_pgdata")}
        lv["vg_pgdata/pgdata"] = {"size": 150}
        fs["/dev/mapper/vg_pgdata-pgdata"] = _fs("xfs", 150, 118.3, name + "pgdata")
        mnt["/var/lib/pgsql"] = "/dev/mapper/vg_pgdata-pgdata"
    elif name == "ol8-ora01":
        rhel_root("ol", 40, 16, 10, 14.2, 0.8)
        d["sdb"] = _disk(300, hctl="0:0:1:0")
        pv["sdb"] = "vg_oradata"
        vg["vg_oradata"] = {"uuid": R._uuid(name + "vg_oradata")}
        lv["vg_oradata/u01"] = {"size": 80}
        lv["vg_oradata/oradata"] = {"size": 200}
        fs["/dev/mapper/vg_oradata-u01"] = _fs("xfs", 80, 22.4, name + "u01")
        fs["/dev/mapper/vg_oradata-oradata"] = _fs("xfs", 200, 170.2, name + "u02")
        mnt["/u01"] = "/dev/mapper/vg_oradata-u01"
        mnt["/u02"] = "/dev/mapper/vg_oradata-oradata"
    elif name == "sles15-sap01":
        d["sda"] = _disk(80)
        d["sda1"] = _part("sda", 0.5)
        d["sda2"] = _part("sda", 64)
        d["sda3"] = _part("sda", 15.5)
        fs["/dev/sda1"] = _fs("vfat", 0.5, 0.01, name + "efi")
        fs["/dev/sda2"] = _fs("btrfs", 64, 18.7, name + "root")
        fs["/dev/sda3"] = _fs("swap", 15.5, 0, name + "swap")
        mnt["/"] = "/dev/sda2"
        mnt["/boot/efi"] = "/dev/sda1"
        s["swap"].append("/dev/sda3")
        d["sdb"] = _disk(200, hctl="0:0:1:0")
        d["sdc"] = _disk(100, hctl="0:0:2:0")
        pv["sdb"] = "vg_sap"
        vg["vg_sap"] = {"uuid": R._uuid(name + "vg_sap")}
        lv["vg_sap/usrsap"] = {"size": 50}
        fs["/dev/mapper/vg_sap-usrsap"] = _fs("xfs", 50, 12.0, name + "usrsap")
        mnt["/usr/sap"] = "/dev/mapper/vg_sap-usrsap"
    elif name == "deb12-web01":
        d["sda"] = _disk(40)
        d["sda1"] = _part("sda", 38)
        d["sda5"] = _part("sda", 2)
        fs["/dev/sda1"] = _fs("ext4", 38, 14.1, name + "root")
        fs["/dev/sda5"] = _fs("swap", 2, 0, name + "swap")
        mnt["/"] = "/dev/sda1"
        s["swap"].append("/dev/sda5")
        d["sdb"] = _disk(20, hctl="0:0:1:0")
        pv["sdb"] = "vg_www"
        vg["vg_www"] = {"uuid": R._uuid(name + "vg_www")}
        lv["vg_www/www"] = {"size": 10}
        fs["/dev/mapper/vg_www-www"] = _fs("ext4", 10, 9.1, name + "www")
        mnt["/var/www"] = "/dev/mapper/vg_www-www"
    return s


def render_fstab(st):
    s = st["sto"]
    lines = ["#", "# /etc/fstab", f"# Created by anaconda on {('Mon Jun  2 09:14:11 2026')}", "#",
             "# Accessible filesystems, by reference, are maintained under '/dev/disk/'.", "# See man pages fstab(5), findfs(8), mount(8) and/or blkid(8) for more info.", "#"]
    deb = st["name"] == "deb12-web01"
    for mp, dev in s["mounts"].items():
        f = s["fs"].get(dev, {})
        src = f"UUID={f['uuid']}" if dev.startswith("/dev/sd") else dev
        opts = "errors=remount-ro" if deb and mp == "/" else "defaults"
        lines.append(f"{src:<44} {mp:<16} {f.get('type', 'xfs'):<7} {opts:<10} 0 {1 if mp == '/' else 2 if deb else 0}")
    for dev in s["swap"]:
        f = s["fs"].get(dev, {})
        src = f"UUID={f['uuid']}" if dev.startswith("/dev/sd") else dev
        lines.append(f"{src:<44} {'none':<16} {'swap':<7} {'defaults' if not deb else 'sw':<10} 0 0")
    return join(lines)


# ====================================================================== utilidades del modelo
def sto(sess):
    return R.hs(sess)["sto"]


def _lv_dm(key):
    vg, lv = key.split("/")
    return f"{vg.replace('-', '--')}-{lv.replace('-', '--')}"


def resolve(s, path):
    """('dev', nombre) | ('lv', 'vg/lv') | None."""
    if not path:
        return None
    if path.startswith("UUID="):
        u = path[5:].strip('"')
        for dp, f in s["fs"].items():
            if f.get("uuid") == u:
                return resolve(s, dp)
        return None
    p = path
    if p.startswith("/dev/mapper/"):
        n = p[len("/dev/mapper/"):]
        if n in s["devs"]:
            return ("dev", n)
        for k in s["lvs"]:
            if _lv_dm(k) == n:
                return ("lv", k)
        return None
    if p.startswith("/dev/"):
        rest = p[5:]
        if rest in s["devs"]:
            return ("dev", rest)
        if "/" in rest and rest in s["lvs"]:
            return ("lv", rest)
        if rest.startswith("disk/by-uuid/"):
            return resolve(s, "UUID=" + rest.split("/")[-1])
        return None
    if "/" in p and p in s["lvs"]:
        return ("lv", p)
    return None


def canon(s, path):
    r = resolve(s, path)
    if not r:
        return None
    if r[0] == "lv":
        return "/dev/mapper/" + _lv_dm(r[1])
    n = r[1]
    return f"/dev/mapper/{n}" if s["devs"][n]["type"] == "mpath" else f"/dev/{n}"


def dev_size(s, cpath):
    r = resolve(s, cpath)
    if not r:
        return 0
    return s["lvs"][r[1]]["size"] if r[0] == "lv" else s["devs"][r[1]]["size"]


def vg_pvs(s, vg):
    return [d for d, v in s["pvs"].items() if v == vg]


def vg_size(s, vg):
    return round(sum(s["devs"][d]["size"] for d in vg_pvs(s, vg)), 2)


def vg_used(s, vg):
    return round(sum(v["size"] for k, v in s["lvs"].items() if k.split("/")[0] == vg), 2)


def vg_free(s, vg):
    return round(vg_size(s, vg) - vg_used(s, vg), 2)


def mounted_at(s, cpath):
    return next((mp for mp, d in s["mounts"].items() if d == cpath), None)


def children(s, n):
    return [k for k, v in s["devs"].items() if v.get("parent") == n]


def mp_of(s, n):
    return next((m for m, v in s["mp"].items() if n in v["paths"]), None)


def mp_has_failed(st):
    s = st["sto"]
    return any(p in s["fc_down"] for m in s["mp"].values() for p in m["paths"])


def in_use(s, n):
    """Motivo por el que un dispositivo no puede usarse para pvcreate/mkfs, o None."""
    if children(s, n):
        return f"/dev/{n} contains partitions"
    if mp_of(s, n):
        return f"/dev/{n} is a path of multipath map {mp_of(s, n)} (usa /dev/mapper/{mp_of(s, n)})"
    cp = canon(s, f"/dev/{n}") if n in s["devs"] else None
    if cp and mounted_at(s, cp):
        return f"{cp} is mounted on {mounted_at(s, cp)}"
    if cp and cp in s["swap"]:
        return f"{cp} is an active swap device"
    return None


def _didx(name):
    """Índice de disco por letra (sda=0, sdb=1...) para MAJ:MIN 8:N*16."""
    m = re.match(r"sd([a-z])", name)
    return ord(m.group(1)) - 97 if m else 0


def gib(v):
    return f"{v:.2f} GiB"


def gfmt(v):
    return f"{v:.2f}g"


def parse_size(txt):
    """'10G' '+5G' '500M' '1T' -> (signo, GB)."""
    m = re.fullmatch(r"([+-]?)(\d+(?:\.\d+)?)([kKmMgGtT]?)(?:i?[bB])?", txt or "")
    if not m:
        raise Fail(f"  Invalid argument for --size: {txt}\n  Error during parsing of command line.", 3)
    sign, v, u = m.group(1), float(m.group(2)), (m.group(3) or "m").lower()
    gb = {"k": v / 1024 / 1024, "m": v / 1024, "g": v, "t": v * 1024}[u]
    return sign, round(gb, 3)


def _need_root(sess):
    _sys.need_root(sess, "  WARNING: Running as a non-root user. Functionality may be unavailable.\n  /run/lock/lvm/P_global:aux: open failed: Permission denied")


def _blk_ok(sess, cmd):
    if sess.host["type"] in ("pod", "node"):
        raise Fail(f"{cmd}: (simulador) el almacenamiento de los nodos lo gestiona el proveedor cloud; practica en la estación (sudo, /dev/sdc) "
                   f"o en el laboratorio (lab list)")


# ====================================================================== LVM: informes
def _lv_attr(s, k):
    cp = "/dev/mapper/" + _lv_dm(k)
    opened = bool(mounted_at(s, cp)) or cp in s["swap"]
    lvd = s["lvs"][k]
    if lvd.get("origin"):
        return "swi-a-s---"
    return f"-wi-a{'o' if opened else '-'}----"


@soft_command("pvs", help="Lista los volúmenes físicos LVM", area=A_STO, usage="pvs [-o +pv_used]")
def pvs(sess, args, stdin):
    _blk_ok(sess, "pvs")
    _need_root(sess)
    s = sto(sess)
    rows = []
    for d, vg in s["pvs"].items():
        size = s["devs"][d]["size"]
        free = vg_free(s, vg) * size / max(vg_size(s, vg), 0.001) if vg else size
        path = f"/dev/mapper/{d}" if s["devs"][d]["type"] == "mpath" else f"/dev/{d}"
        rows.append([path, vg, "lvm2", "a--" if vg else "---", gfmt(size), gfmt(free)])
    if not rows:
        return ""
    return table(["  PV", "VG", "Fmt", "Attr", "PSize", "PFree"], [["  " + r[0]] + r[1:] for r in rows], " ")


@soft_command("vgs", help="Lista los grupos de volúmenes LVM", area=A_STO, usage="vgs")
def vgs(sess, args, stdin):
    _blk_ok(sess, "vgs")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    rows = [["  " + v, len(vg_pvs(s, v)), sum(1 for k in s["lvs"] if k.split("/")[0] == v), sum(1 for k, x in s["lvs"].items() if k.split("/")[0] == v and x.get("origin")),
             "wz--n-", gfmt(vg_size(s, v)), gfmt(vg_free(s, v))] for v in s["vgs"] if not pos or v in pos]
    if pos and not rows:
        raise Fail(f"  Volume group \"{pos[0]}\" not found\n  Cannot process volume group {pos[0]}", 5)
    if not rows:
        return ""
    return table(["  VG", "#PV", "#LV", "#SN", "Attr", "VSize", "VFree"], rows, " ")


@soft_command("lvs", help="Lista los volúmenes lógicos LVM", area=A_STO, usage="lvs [vg] | lvs -a -o +devices")
def lvs(sess, args, stdin):
    _blk_ok(sess, "lvs")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-") and a not in ("+devices", "+seg_pe_ranges")]
    devices = "+devices" in args or any("devices" in a for a in args)
    rows = []
    for k, v in s["lvs"].items():
        vg, lv = k.split("/")
        if pos and vg not in pos and k not in pos:
            continue
        row = ["  " + lv, vg, _lv_attr(s, k), gfmt(v["size"]), "", v.get("origin", "").split("/")[-1] if v.get("origin") else "",
               f"{v.get('data', 0.01):.2f}" if v.get("origin") else ""]
        if devices:
            row.append(",".join(f"/dev/{d}(0)" if s["devs"][d]["type"] != "mpath" else f"/dev/mapper/{d}(0)" for d in vg_pvs(s, vg)))
        rows.append(row)
    if not rows:
        return ""
    hdr = ["  LV", "VG", "Attr", "LSize", "Pool", "Origin", "Data%"] + (["Devices"] if devices else [])
    return table(hdr, rows, " ")


@soft_command("pvdisplay", help="Detalle de volúmenes físicos", area=A_STO)
def pvdisplay(sess, args, stdin):
    _blk_ok(sess, "pvdisplay")
    _need_root(sess)
    s = sto(sess)
    out = []
    for d, vg in s["pvs"].items():
        size = s["devs"][d]["size"]
        path = f"/dev/mapper/{d}" if s["devs"][d]["type"] == "mpath" else f"/dev/{d}"
        if args and not any(a in (path, d) for a in args if not a.startswith("-")):
            continue
        free = vg_free(s, vg) if vg and len(vg_pvs(s, vg)) == 1 else (0 if vg else size)
        out += ["  --- Physical volume ---" if vg else f"  \"{path}\" is a new physical volume of \"{gib(size)}\"", "  --- NEW Physical volume ---" if not vg else "",
                f"  PV Name               {path}", f"  VG Name               {vg}", f"  PV Size               {gib(size)} / not usable 3.00 MiB",
                f"  Allocatable           {'yes' if vg else 'NO'}", "  PE Size               4.00 MiB", f"  Total PE              {int(size * 256) - 1}",
                f"  Free PE               {int(free * 256)}", f"  Allocated PE          {int((size - free) * 256)}", f"  PV UUID               {R._uuid(d + 'pv')[:38]}", ""]
    return join(out)


@soft_command("vgdisplay", help="Detalle de grupos de volúmenes", area=A_STO, usage="vgdisplay [vg]")
def vgdisplay(sess, args, stdin):
    _blk_ok(sess, "vgdisplay")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    out = []
    for v in s["vgs"]:
        if pos and v not in pos:
            continue
        size, used, free = vg_size(s, v), vg_used(s, v), vg_free(s, v)
        nlv = sum(1 for k in s["lvs"] if k.split("/")[0] == v)
        out += ["  --- Volume group ---", f"  VG Name               {v}", "  System ID             ", "  Format                lvm2", "  Metadata Areas        1",
                "  VG Access             read/write", "  VG Status             resizable", f"  Cur LV                {nlv}", f"  Open LV               {nlv}",
                f"  Cur PV                {len(vg_pvs(s, v))}", f"  Act PV                {len(vg_pvs(s, v))}", f"  VG Size               {gib(size)}",
                "  PE Size               4.00 MiB", f"  Total PE              {int(size * 256)}", f"  Alloc PE / Size       {int(used * 256)} / {gib(used)}",
                f"  Free  PE / Size       {int(free * 256)} / {gib(free)}", f"  VG UUID               {s['vgs'][v]['uuid']}", ""]
    if pos and not out:
        raise Fail(f"  Volume group \"{pos[0]}\" not found", 5)
    return join(out)


@soft_command("lvdisplay", help="Detalle de volúmenes lógicos", area=A_STO, usage="lvdisplay [/dev/vg/lv]")
def lvdisplay(sess, args, stdin):
    _blk_ok(sess, "lvdisplay")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    out = []
    dm = _dm_minors(s)
    for k, v in s["lvs"].items():
        vg, lv = k.split("/")
        if pos and not any(p in (k, vg, f"/dev/{k}", "/dev/mapper/" + _lv_dm(k)) for p in pos):
            continue
        cp = "/dev/mapper/" + _lv_dm(k)
        out += ["  --- Logical volume ---", f"  LV Path                /dev/{k}", f"  LV Name                {lv}", f"  VG Name                {vg}",
                f"  LV UUID                {R._uuid(k + 'lv')[:38]}", "  LV Write Access        read/write", f"  LV Creation host, time {R.hostname(sess)}, 2026-06-02 09:14:11 +0000",
                "  LV Status              available", f"  # open                 {1 if mounted_at(s, cp) or cp in s['swap'] else 0}", f"  LV Size                {gib(v['size'])}",
                f"  Current LE             {int(v['size'] * 256)}", "  Segments               1", "  Allocation             inherit", "  Read ahead sectors     auto",
                "  - currently set to     8192", f"  Block device           253:{dm.get(cp, 0)}", ""]
    return join(out)


@soft_command("pvscan", "vgscan", "lvscan", help="Escanea dispositivos LVM", area=A_STO)
def lvmscan(sess, args, stdin):
    _blk_ok(sess, "lvscan")
    _need_root(sess)
    s = sto(sess)
    out = []
    for k, v in s["lvs"].items():
        out.append(f"  ACTIVE            '/dev/{k}' [{gib(v['size'])}] inherit")
    return join(out) if out else "  No volume groups found."


# ====================================================================== LVM: cambios
def _pv_dev(s, path):
    r = resolve(s, path)
    if not r or r[0] != "dev":
        raise Fail(f"  No device found for {path}.", 5)
    return r[1]


def _make_pv(s, path, force, out):
    n = _pv_dev(s, path)
    if n in s["pvs"]:
        return n
    why = in_use(s, n)
    if why:
        raise Fail(f"  Cannot use {path}: {why}", 5)
    cp = canon(s, path)
    if cp in s["fs"]:
        if not force:
            raise Fail(f"WARNING: {s['fs'][cp]['type']} signature detected on {path} at offset 0. Wipe it? [y/n]: n\n  Aborted wiping of {s['fs'][cp]['type']}.\n  1 existing signature left on the device.\n"
                       f"(simulador: usa -y / -ff o wipefs -a {path})", 5)
        out.append(f"  Wiping {s['fs'][cp]['type']} signature on {path}.")
        del s["fs"][cp]
    s["pvs"][n] = ""
    out.append(f"  Physical volume \"{path}\" successfully created.")
    return n


@soft_command("pvcreate", help="Inicializa un disco/partición como volumen físico LVM", area=A_STO, usage="pvcreate /dev/sdb")
def pvcreate(sess, args, stdin):
    _blk_ok(sess, "pvcreate")
    _need_root(sess)
    s = sto(sess)
    force = any(a in ("-y", "-f", "-ff", "--yes") for a in args)
    devs = [a for a in args if not a.startswith("-")]
    if not devs:
        raise Fail("  Please enter a physical volume path.\n  Run `pvcreate --help' for more information.", 3)
    out = []
    for d in devs:
        n = _pv_dev(s, d)
        if n in s["pvs"]:
            raise Fail(f"  Can't initialize physical volume \"{d}\" of volume group \"{s['pvs'][n]}\" without -ff\n  {d}: physical volume not initialized." if s["pvs"][n]
                       else f"  Physical volume \"{d}\" already exists", 5)
        _make_pv(s, d, force, out)
    return join(out)


@soft_command("pvremove", help="Elimina la etiqueta LVM de un volumen físico", area=A_STO, usage="pvremove /dev/sdb")
def pvremove(sess, args, stdin):
    _blk_ok(sess, "pvremove")
    _need_root(sess)
    s = sto(sess)
    out = []
    for d in [a for a in args if not a.startswith("-")]:
        n = _pv_dev(s, d)
        if n not in s["pvs"]:
            raise Fail(f"  No PV found on device {d}.", 5)
        if s["pvs"][n]:
            raise Fail(f"  PV {d} is used by VG {s['pvs'][n]} so please use vgreduce first.\n  (If you are certain you need pvremove, then confirm by using --force twice.)", 5)
        del s["pvs"][n]
        out.append(f"  Labels on physical volume \"{d}\" successfully wiped.")
    return join(out)


@soft_command("vgcreate", help="Crea un grupo de volúmenes", area=A_STO, usage="vgcreate vg_data /dev/sdb [/dev/sdc]")
def vgcreate(sess, args, stdin):
    _blk_ok(sess, "vgcreate")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    force = any(a in ("-y", "-f", "--yes") for a in args)
    if len(pos) < 2:
        raise Fail("  Please provide volume group name and physical volumes\n  Run `vgcreate --help' for more information.", 3)
    vg, devs = pos[0], pos[1:]
    if vg in s["vgs"]:
        raise Fail(f"  A volume group called {vg} already exists.", 5)
    if not re.fullmatch(r"[A-Za-z0-9_+.][A-Za-z0-9_+.-]*", vg):
        raise Fail(f"  New volume group name \"{vg}\" is invalid.", 3)
    out = []
    ns = []
    for d in devs:
        n = _pv_dev(s, d)
        if s["pvs"].get(n):
            raise Fail(f"  Physical volume '{d}' is already in volume group '{s['pvs'][n]}'\n  Unable to add physical volume '{d}' to volume group '{s['pvs'][n]}'", 5)
        ns.append(_make_pv(s, d, force, out))
    for n in ns:
        s["pvs"][n] = vg
    s["vgs"][vg] = {"uuid": R._uuid(R.hostname(sess) + vg)}
    out.append(f"  Volume group \"{vg}\" successfully created")
    return join(out)


@soft_command("vgextend", help="Añade volúmenes físicos a un VG", area=A_STO, usage="vgextend rhel /dev/sdb")
def vgextend(sess, args, stdin):
    _blk_ok(sess, "vgextend")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    force = any(a in ("-y", "-f", "--yes") for a in args)
    if len(pos) < 2:
        raise Fail("  Please enter volume group name and physical volume(s)", 3)
    vg = pos[0]
    if vg not in s["vgs"]:
        raise Fail(f"  Volume group \"{vg}\" not found\n  Cannot process volume group {vg}", 5)
    out = []
    for d in pos[1:]:
        n = _pv_dev(s, d)
        if s["pvs"].get(n):
            raise Fail(f"  Physical volume '{d}' is already in volume group '{s['pvs'][n]}'", 5)
        _make_pv(s, d, force, out)
        s["pvs"][n] = vg
    out.append(f"  Volume group \"{vg}\" successfully extended")
    return join(out)


@soft_command("vgreduce", help="Quita un volumen físico (libre) de un VG", area=A_STO, usage="vgreduce vg_data /dev/sdc")
def vgreduce(sess, args, stdin):
    _blk_ok(sess, "vgreduce")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    if len(pos) < 2:
        raise Fail("  Please enter physical volume paths or option -a", 3)
    vg = pos[0]
    out = []
    for d in pos[1:]:
        n = _pv_dev(s, d)
        if s["pvs"].get(n) != vg:
            raise Fail(f"  Physical Volume \"{d}\" not found in Volume Group \"{vg}\".", 5)
        if vg_free(s, vg) < s["devs"][n]["size"] - 0.01:
            raise Fail(f"  Physical volume \"{d}\" still in use\n(simulador: mueve los extents antes con pvmove {d} o reduce los LVs)", 5)
        if len(vg_pvs(s, vg)) == 1:
            raise Fail(f"  Can't remove final physical volume \"{d}\" from volume group \"{vg}\"", 5)
        s["pvs"][n] = ""
        out.append(f"  Removed \"{d}\" from volume group \"{vg}\"")
    return join(out)


@soft_command("pvmove", help="Mueve extents de un PV a otros del mismo VG", area=A_STO, usage="pvmove /dev/sdb [/dev/sdc]")
def pvmove(sess, args, stdin):
    _blk_ok(sess, "pvmove")
    _need_root(sess)
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        raise Fail("  No extent ranges / physical volume to move specified", 3)
    n = _pv_dev(s, pos[0])
    vg = s["pvs"].get(n)
    if not vg:
        raise Fail(f"  Physical volume {pos[0]} not in a volume group.", 5)
    others = sum(s["devs"][d]["size"] for d in vg_pvs(s, vg) if d != n)
    if vg_used(s, vg) > others + 0.01:
        raise Fail(f"  Insufficient free space: {int(vg_used(s, vg) * 256)} extents needed, but only {int(others * 256)} available\n  Unable to allocate mirror extents for {vg}/pvmove0.", 5)
    return join([f"  {pos[0]}: Moved: {p:.2f}%" for p in (12.5, 47.0, 81.3, 100.0)])


def _lv_key(s, target):
    r = resolve(s, target) if target.startswith("/") or target.startswith("UUID=") else (("lv", target) if target in s["lvs"] else None)
    if not r or r[0] != "lv":
        raise Fail(f"  Failed to find logical volume \"{target.replace('/dev/', '')}\"", 5)
    return r[1]


def _new_size(s, k, o, extend=True):
    vg = k.split("/")[0]
    cur = s["lvs"][k]["size"]
    if o["L"]:
        sign, gb = parse_size(o["L"])
        if sign == "+":
            return round(cur + gb, 2)
        if sign == "-":
            return round(cur - gb, 2)
        return round(gb, 2)
    if o["l"]:
        m = re.fullmatch(r"([+-]?)(\d+)(%(FREE|VG|PVS|ORIGIN))?", o["l"])
        if not m:
            raise Fail(f"  Invalid argument for --extents: {o['l']}", 3)
        sign, n, pct = m.group(1), int(m.group(2)), m.group(4)
        if pct == "FREE":
            delta = vg_free(s, vg) * n / 100
        elif pct in ("VG", "PVS"):
            delta = vg_size(s, vg) * n / 100
        elif pct == "ORIGIN":
            delta = cur * n / 100
        else:
            delta = n / 256
        if sign == "+" or (pct == "FREE" and not sign):
            return round(cur + delta, 2) if sign == "+" or pct == "FREE" else round(delta, 2)
        if sign == "-":
            return round(cur - delta, 2)
        return round(delta, 2)
    if o.get("size_pos"):
        return _new_size(s, k, {"L": o["size_pos"], "l": None})
    raise Fail("  Please specify either size or extents", 3)


def _grow_fs(sess, s, cp, out, via="lvextend"):
    f = s["fs"].get(cp)
    if not f or f["type"] in ("swap",):
        return
    new = dev_size(s, cp)
    old = f["size"]
    mp = mounted_at(s, cp)
    if f["type"] == "xfs":
        if new < old:
            raise Fail("fsadm: Xfs filesystem shrinking is unsupported.\n  /usr/libexec/lvresize_fs_helper: Xfs filesystem shrinking is unsupported.", 1)
        out += [f"  Extending file system {f['type']} to {gib(new)} ({int(new * 1024 ** 3)} bytes) on {_lv_name(s, cp)}...",
                f"xfs_growfs {cp}"] + _xfs_meta(cp, old) + [f"data blocks changed from {int(old * 262144)} to {int(new * 262144)}",
                                                           f"xfs_growfs done", f"  Extended file system xfs on {_lv_name(s, cp)}."]
    elif f["type"] in ("ext4", "ext3"):
        if new < old and mp:
            raise Fail(f"  File system ext4 found on {_lv_name(s, cp)} mounted at {mp}.\n  File system reduce is required and not supported while the file system is mounted. "
                       "(umount primero)", 5)
        if new < f["used"]:
            raise Fail(f"resize2fs: New size smaller than minimum ({int(f['used'] * 262144)})", 1)
        out += [f"resize2fs 1.46.5 (30-Dec-2021)"] + ([f"Filesystem at {cp} is mounted on {mp}; on-line resizing required"] if mp else []) + \
               [f"The filesystem on {cp} is now {int(new * 262144)} (4k) blocks long.", ""]
    elif f["type"] == "btrfs":
        out.append(f"Resize device id 1 ({cp}) from {gib(old)} to {gib(new)}")
    f["size"] = new


def _lv_name(s, cp):
    r = resolve(s, cp)
    return r[1] if r else cp


def _xfs_meta(dev, gb):
    blocks = int(gb * 262144)
    return [f"meta-data={dev:<22} isize=512    agcount=4, agsize={blocks // 4} blks", "         =                       sectsz=512   attr=2, projid32bit=1",
            "         =                       crc=1        finobt=1, sparse=1, rmapbt=0", "         =                       reflink=1    bigtime=1 inobtcount=1 nrext64=0",
            f"data     =                       bsize=4096   blocks={blocks}, imaxpct=25", "         =                       sunit=0      swidth=0 blks",
            "naming   =version 2              bsize=4096   ascii-ci=0, ftype=1", f"log      =internal log           bsize=4096   blocks={max(2560, blocks // 640)}, version=2",
            "         =                       sectsz=512   sunit=0 blks, lazy-count=1", "realtime =none                   extsz=4096   blocks=0, rtextents=0"]


LV_VALUES = {"L": ["-L", "--size"], "l": ["-l", "--extents"], "n": ["-n", "--name"], "type": ["--type"], "s_dummy": []}
LV_BOOLS = {"r": ["-r", "--resizefs"], "y": ["-y", "--yes"], "f": ["-f", "--force"], "s": ["-s", "--snapshot"], "nofsck": ["-n", "--nofsck"], "A": ["-A"]}


@soft_command("lvcreate", help="Crea un volumen lógico (o snapshot con -s)", area=A_STO,
              usage="lvcreate -L 10G -n data vg_data | lvcreate -l 100%FREE -n data vg_data | lvcreate -s -L 2G -n root_snap rhel/root")
def lvcreate(sess, args, stdin):
    _blk_ok(sess, "lvcreate")
    _need_root(sess)
    s = sto(sess)
    pos, o, _ = parse_flags(args, values={"L": ["-L", "--size"], "l": ["-l", "--extents"], "n": ["-n", "--name"], "type": ["--type"]},
                            bools={"y": ["-y", "--yes"], "s": ["-s", "--snapshot"], "W": ["-Wy", "-Zy"]}, allow_unknown=True, cmd="lvcreate")
    pos = [p for p in pos if not p.startswith("-")]
    if not pos:
        raise Fail("  Please specify a volume group or origin LV.", 3)
    if o["s"]:
        origin = _lv_key(s, pos[0] if pos[0].startswith("/") else pos[0])
        vg = origin.split("/")[0]
        name = o["n"] or f"lvol{len(s['lvs'])}"
        size = parse_size(o["L"])[1] if o["L"] else s["lvs"][origin]["size"] * 0.1
        if size > vg_free(s, vg):
            raise Fail(f"  Volume group \"{vg}\" has insufficient free space ({int(vg_free(s, vg) * 256)} extents): {int(size * 256)} required.", 5)
        s["lvs"][f"{vg}/{name}"] = {"size": round(size, 2), "origin": origin, "data": 0.01}
        return f"  Logical volume \"{name}\" created."
    vg = pos[0].replace("/dev/", "").split("/")[0]
    if vg not in s["vgs"]:
        raise Fail(f"  Volume group \"{vg}\" not found\n  Cannot process volume group {vg}", 5)
    name = o["n"] or f"lvol{sum(1 for k in s['lvs'] if k.startswith(vg + '/'))}"
    key = f"{vg}/{name}"
    if key in s["lvs"]:
        raise Fail(f"  Logical Volume \"{name}\" already exists in volume group \"{vg}\"", 5)
    if o["l"]:
        m = re.fullmatch(r"(\d+)(%(FREE|VG|PVS))?", o["l"])
        if not m:
            raise Fail(f"  Invalid argument for --extents: {o['l']}", 3)
        n, pct = int(m.group(1)), m.group(3)
        size = vg_free(s, vg) * n / 100 if pct == "FREE" else vg_size(s, vg) * n / 100 if pct else n / 256
    elif o["L"]:
        size = parse_size(o["L"])[1]
    else:
        raise Fail("  Please specify either size or extents", 3)
    size = round(size, 2)
    if size <= 0:
        raise Fail(f"  Volume group \"{vg}\" has insufficient free space (0 extents): {int(size * 256)} required.", 5)
    if size > vg_free(s, vg) + 0.001:
        raise Fail(f"  Volume group \"{vg}\" has insufficient free space ({int(vg_free(s, vg) * 256)} extents): {int(size * 256)} required.", 5)
    s["lvs"][key] = {"size": size}
    return f"  Logical volume \"{name}\" created."


def _resize(sess, args, mode):
    _blk_ok(sess, "lv" + mode)
    _need_root(sess)
    s = sto(sess)
    pos, o, _ = parse_flags(args, values={"L": ["-L", "--size"], "l": ["-l", "--extents"]},
                            bools={"r": ["-r", "--resizefs"], "y": ["-y", "--yes"], "f": ["-f", "--force"], "n": ["-n", "--nofsck"]},
                            allow_unknown=True, cmd="lv" + mode)
    pos = [p for p in pos if not p.startswith("-")]
    if not pos:
        raise Fail("  Please provide the logical volume name\n  Run `lv" + mode + " --help' for more information.", 3)
    k = _lv_key(s, pos[0])
    vg, lv = k.split("/")
    cur = s["lvs"][k]["size"]
    new = _new_size(s, k, o)
    cp = "/dev/mapper/" + _lv_dm(k)
    out = []
    if mode == "extend" and new <= cur:
        raise Fail(f"  New size given ({int(new * 256)} extents) not larger than existing size ({int(cur * 256)} extents)", 5)
    if mode == "reduce" and new >= cur:
        raise Fail(f"  New size given ({int(new * 256)} extents) not less than existing size ({int(cur * 256)} extents)", 5)
    if new > cur and new - cur > vg_free(s, vg) + 0.001:
        raise Fail(f"  Insufficient free space: {int((new - cur) * 256)} extents needed, but only {int(vg_free(s, vg) * 256)} available", 5)
    f = s["fs"].get(cp)
    if new < cur:
        if o["r"] and f:
            if f["type"] == "xfs":
                raise Fail("  File system xfs found on " + k + ".\n  File system reduce is required (see resize2fs or --resizefs.)\n"
                           "  fsadm: Xfs filesystem shrinking is unsupported.", 5)
            _grow_fs_size_check(s, cp, new)
            f["size"] = new
            out.append(f"  Reducing file system ext4 to {gib(new)} ({int(new * 1024 ** 3)} bytes) on {k}...")
        elif f and f["type"] not in ("swap",):
            if not o["y"] and not o["f"]:
                raise Fail(f"  WARNING: Reducing active and open logical volume to {gib(new)}.\n  THIS MAY DESTROY YOUR DATA (filesystem etc.)\n"
                           f"Do you really want to reduce {k}? [y/n]: n\n  Logical volume {lv} NOT reduced.", 5)
            out.append(f"  WARNING: Reducing active and open logical volume to {gib(new)}.\n  THIS MAY DESTROY YOUR DATA (filesystem etc.)")
            if new < f["size"]:
                f["corrupt"] = True
    s["lvs"][k]["size"] = new
    out += [f"  Size of logical volume {k} changed from {gib(cur)} ({int(cur * 256)} extents) to {gib(new)} ({int(new * 256)} extents).",
            f"  Logical volume {k} successfully resized."]
    if o["r"] and f and new > cur:
        _grow_fs(sess, s, cp, out)
    elif new > cur and f and f["type"] not in ("swap",) and mounted_at(s, cp):
        out.append(f"(simulador: el sistema de ficheros sigue midiendo {gib(f['size'])}: amplíalo con "
                   f"{'xfs_growfs ' + mounted_at(s, cp) if f['type'] == 'xfs' else 'resize2fs ' + cp} o usa lvextend -r)")
    return join(out)


def _grow_fs_size_check(s, cp, new):
    f = s["fs"][cp]
    if new < f["used"]:
        raise Fail(f"resize2fs: New size smaller than minimum ({int(f['used'] * 262144)})\n  fsadm: Resize ext4 failed", 1)
    if mounted_at(s, cp):
        raise Fail(f"  File system ext4 found on {_lv_name(s, cp)} mounted at {mounted_at(s, cp)}.\n  File system reduce is required and not supported while the file system is mounted.", 5)


@soft_command("lvextend", help="Amplía un volumen lógico (-r amplía también el sistema de ficheros)", area=A_STO,
              usage="lvextend -r -L +10G /dev/rhel/root | lvextend -l +100%FREE vg_data/data")
def lvextend(sess, args, stdin):
    return _resize(sess, args, "extend")


@soft_command("lvreduce", help="Reduce un volumen lógico (¡cuidado con el sistema de ficheros!)", area=A_STO, usage="lvreduce -r -L 5G vg/lv")
def lvreduce(sess, args, stdin):
    return _resize(sess, args, "reduce")


@soft_command("lvresize", help="Cambia el tamaño de un volumen lógico", area=A_STO, usage="lvresize -r -L 60G rhel/root")
def lvresize(sess, args, stdin):
    return _resize(sess, args, "resize")


@soft_command("lvremove", help="Elimina un volumen lógico", area=A_STO, usage="lvremove -y vg_data/data")
def lvremove(sess, args, stdin):
    _blk_ok(sess, "lvremove")
    _need_root(sess)
    s = sto(sess)
    yes = any(a in ("-y", "-f", "--yes", "--force") for a in args)
    out = []
    for t in [a for a in args if not a.startswith("-")]:
        k = _lv_key(s, t)
        cp = "/dev/mapper/" + _lv_dm(k)
        if mounted_at(s, cp) or cp in s["swap"]:
            raise Fail(f"  Logical volume {k} contains a filesystem in use.", 5)
        if not yes:
            raise Fail(f"Do you really want to remove active logical volume {k}? [y/n]: n\n  Logical volume {k.split('/')[1]} not removed.", 5)
        del s["lvs"][k]
        s["fs"].pop(cp, None)
        out.append(f"  Logical volume \"{k.split('/')[1]}\" successfully removed.")
    return join(out)


@soft_command("vgremove", help="Elimina un grupo de volúmenes", area=A_STO, usage="vgremove -y vg_data")
def vgremove(sess, args, stdin):
    _blk_ok(sess, "vgremove")
    _need_root(sess)
    s = sto(sess)
    yes = any(a in ("-y", "-f", "--yes", "--force") for a in args)
    out = []
    for vg in [a for a in args if not a.startswith("-")]:
        if vg not in s["vgs"]:
            raise Fail(f"  Volume group \"{vg}\" not found", 5)
        lvs_ = [k for k in s["lvs"] if k.split("/")[0] == vg]
        for k in lvs_:
            cp = "/dev/mapper/" + _lv_dm(k)
            if mounted_at(s, cp):
                raise Fail(f"  Logical volume {k} contains a filesystem in use.", 5)
        if lvs_ and not yes:
            raise Fail(f"Do you really want to remove volume group \"{vg}\" containing {len(lvs_)} logical volumes? [y/n]: n\n  Volume group \"{vg}\" not removed", 5)
        for k in lvs_:
            del s["lvs"][k]
            s["fs"].pop("/dev/mapper/" + _lv_dm(k), None)
            out.append(f"  Logical volume \"{k.split('/')[1]}\" successfully removed.")
        for d in vg_pvs(s, vg):
            s["pvs"][d] = ""
        del s["vgs"][vg]
        out.append(f"  Volume group \"{vg}\" successfully removed")
    return join(out)


# ====================================================================== sistemas de ficheros
def _mkfs(sess, typ, args):
    _blk_ok(sess, "mkfs")
    _sys.need_root(sess, f"mkfs.{typ}: cannot open device: Permission denied")
    s = sto(sess)
    force = any(a in ("-f", "-F", "-FF") for a in args)
    label = None
    if "-L" in args:
        label = args[args.index("-L") + 1]
    devs = [a for a in args if not a.startswith("-") and a != label]
    if not devs:
        raise Fail(f"mkfs.{typ}: no device specified" if typ != "xfs" else "Error: no device specified\nUsage: mkfs.xfs [-f] [-L label] device", 1)
    path = devs[0]
    cp = canon(s, path)
    if not cp:
        raise Fail(f"mkfs.{typ}: cannot open {path}: No such file or directory" if typ != "xfs" else f"error: cannot open {path}: No such file or directory", 1)
    r = resolve(s, path)
    if r[0] == "dev":
        n = r[1]
        if n in s["pvs"]:
            raise Fail(f"mkfs.{typ}: {path} is apparently in use by the system; will not make a filesystem here!\n(es un PV de LVM: crea un LV y formatea el LV)", 1)
        why = in_use(s, n)
        if why:
            raise Fail(f"mkfs.{typ}: {path} contains a mounted filesystem / is in use: {why}", 1)
    if mounted_at(s, cp):
        raise Fail(f"mkfs.{typ}: {path} contains a mounted filesystem" if typ != "xfs" else f"mkfs.xfs: {path} contains a mounted filesystem\nUsage: mkfs.xfs ...", 1)
    old = s["fs"].get(cp)
    if old and old["type"] != "swap" and not force:
        if typ == "xfs":
            raise Fail(f"mkfs.xfs: {path} appears to contain an existing filesystem ({old['type']}).\nmkfs.xfs: Use the -f option to force overwrite.", 1)
        if not sess.interactive:
            raise Fail(f"mke2fs 1.46.5 (30-Dec-2021)\n{path} contains a {old['type']} file system\nProceed anyway? (y,N) n", 1)
    size = dev_size(s, cp)
    s["fs"][cp] = {"type": typ, "size": size, "used": round(size * 0.006 + 0.03, 2), "uuid": R._uuid(cp + str(random.random())), "label": label or ""}
    if typ == "xfs":
        return join(_xfs_meta(path, size) + ["Discarding blocks...Done."])
    blocks = int(size * 262144)
    uuid = s["fs"][cp]["uuid"]
    return join(["mke2fs 1.46.5 (30-Dec-2021)", "Discarding device blocks: done", f"Creating filesystem with {blocks} 4k blocks and {blocks // 4} inodes",
                 f"Filesystem UUID: {uuid}", "Superblock backups stored on blocks: ", "\t32768, 98304, 163840, 229376, 294912, 819200, 884736, 1605632", "",
                 "Allocating group tables: done", "Writing inode tables: done", "Creating journal (16384 blocks): done",
                 "Writing superblocks and filesystem accounting information: done", ""])


@soft_command("mkfs.xfs", help="Crea un sistema de ficheros XFS", area=A_STO, usage="mkfs.xfs [-f] [-L etiqueta] /dev/vg_data/data")
def mkfs_xfs(sess, args, stdin):
    return _mkfs(sess, "xfs", args)


@soft_command("mkfs.ext4", help="Crea un sistema de ficheros ext4", area=A_STO, usage="mkfs.ext4 [-F] [-L etiqueta] /dev/vg_www/www")
def mkfs_ext4(sess, args, stdin):
    return _mkfs(sess, "ext4", args)


@soft_command("mkfs", help="Crea un sistema de ficheros (mkfs -t xfs|ext4 DISPOSITIVO)", area=A_STO, usage="mkfs -t xfs /dev/sdb1")
def mkfs(sess, args, stdin):
    typ = "ext2"
    rest = list(args)
    if "-t" in rest:
        i = rest.index("-t")
        typ = rest[i + 1] if i + 1 < len(rest) else typ
        del rest[i:i + 2]
    if typ not in ("xfs", "ext4", "ext3", "ext2"):
        raise Fail(f"mkfs: failed to execute mkfs.{typ}: No such file or directory", 1)
    return _mkfs(sess, typ, rest)


@soft_command("mkswap", help="Prepara un dispositivo como swap", area=A_STO, usage="mkswap /dev/vg/swap2")
def mkswap(sess, args, stdin):
    _blk_ok(sess, "mkswap")
    _sys.need_root(sess, "mkswap: cannot open: Permission denied")
    s = sto(sess)
    dev = next((a for a in args if not a.startswith("-")), None)
    cp = canon(s, dev) if dev else None
    if not cp:
        return _sys_fallback("mkswap", sess, args, stdin)
    size = dev_size(s, cp)
    s["fs"][cp] = {"type": "swap", "size": size, "used": 0, "uuid": R._uuid(cp + "swap")}
    return f"Setting up swapspace version 1, size = {size:.1f} GiB ({int(size * 1024 ** 3)} bytes)\nno label, UUID={s['fs'][cp]['uuid']}"


def _sys_fallback(name, sess, args, stdin):
    fn = R._ORIG.get(name)
    if fn:
        return fn(sess, args, stdin)
    raise Fail(f"{name}: no such device", 1)


@soft_command("wipefs", help="Lista/borra firmas de sistemas de ficheros, LVM o RAID", area=A_STO, usage="wipefs /dev/sdc | wipefs -a /dev/sdc")
def wipefs(sess, args, stdin):
    _blk_ok(sess, "wipefs")
    _sys.need_root(sess, "wipefs: error: /dev/sdc: probing initialization failed: Permission denied")
    s = sto(sess)
    dev = next((a for a in args if not a.startswith("-")), None)
    cp = canon(s, dev) if dev else None
    if not cp:
        raise Fail(f"wipefs: error: {dev}: probing initialization failed: No such file or directory", 1)
    r = resolve(s, dev)
    sigs = []
    if cp in s["fs"]:
        sigs.append((s["fs"][cp]["type"], "0x0"))
    if r[0] == "dev" and r[1] in s["pvs"]:
        sigs.append(("LVM2_member", "0x218"))
    if not any(a in ("-a", "--all") for a in args):
        if not sigs:
            return ""
        return table(["DEVICE", "OFFSET", "TYPE", "UUID", "LABEL"], [[dev.split("/")[-1], off, t, R._uuid(cp + t), ""] for t, off in sigs])
    if mounted_at(s, cp):
        raise Fail(f"wipefs: error: {dev}: probing initialization failed: Device or resource busy", 1)
    if r[0] == "dev" and s["pvs"].get(r[1]):
        raise Fail(f"wipefs: error: {dev}: probing initialization failed: Device or resource busy (PV del VG {s['pvs'][r[1]]})", 1)
    s["fs"].pop(cp, None)
    if r[0] == "dev":
        s["pvs"].pop(r[1], None)
    return join(f"{dev}: {2 if t != 'LVM2_member' else 8} bytes were erased at offset {off} ({t}): " + ("58 46 53 42" if t == "xfs" else "53 ef" if t.startswith("ext") else "4c 56 4d 32 20 30 30 31")
                for t, off in sigs)


def _fs_by_target(s, target):
    if target in s["mounts"]:
        return s["mounts"][target]
    cp = canon(s, target)
    return cp


@soft_command("xfs_growfs", help="Amplía un XFS montado hasta el tamaño del dispositivo", area=A_STO, usage="xfs_growfs / | xfs_growfs /var/lib/pgsql")
def xfs_growfs(sess, args, stdin):
    _blk_ok(sess, "xfs_growfs")
    _sys.need_root(sess, "xfs_growfs: cannot open: Permission denied")
    s = sto(sess)
    t = next((a for a in args if not a.startswith("-")), None)
    if not t:
        raise Fail("Usage: xfs_growfs [options] mountpoint", 1)
    cp = _fs_by_target(s, sess.path(t) if not t.startswith("/dev/") else t)
    f = s["fs"].get(cp or "")
    if not cp or not f or f["type"] != "xfs" or not mounted_at(s, cp):
        raise Fail(f"xfs_growfs: {t} is not a mounted XFS filesystem", 1)
    old = f["size"]
    new = dev_size(s, cp)
    out = _xfs_meta(cp, old)
    if new > old + 0.001:
        out.append(f"data blocks changed from {int(old * 262144)} to {int(new * 262144)}")
        f["size"] = new
    return join(out)


@soft_command("resize2fs", help="Redimensiona ext2/3/4 (online al crecer)", area=A_STO, usage="resize2fs /dev/mapper/vg_www-www")
def resize2fs(sess, args, stdin):
    _blk_ok(sess, "resize2fs")
    _sys.need_root(sess, "resize2fs: Permission denied to resize filesystem")
    s = sto(sess)
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        raise Fail("Usage: resize2fs [-d debug_flags] [-f] [-F] [-M] [-P] [-p] device [-b|-s|new_size] [-S RAID-stride] [-z undo_file]", 1)
    cp = canon(s, pos[0])
    f = s["fs"].get(cp or "")
    head = "resize2fs 1.46.5 (30-Dec-2021)"
    if not cp:
        raise Fail(f"{head}\nresize2fs: No such file or directory while trying to open {pos[0]}\nCouldn't find valid filesystem superblock.", 1)
    if not f or not f["type"].startswith("ext"):
        raise Fail(f"{head}\nresize2fs: Bad magic number in super-block while trying to open {pos[0]}\nCouldn't find valid filesystem superblock."
                   + ("\n(es XFS: usa xfs_growfs)" if f and f["type"] == "xfs" else ""), 1)
    new = parse_size(pos[1])[1] if len(pos) > 1 else dev_size(s, cp)
    if new > dev_size(s, cp):
        raise Fail(f"{head}\nThe containing partition (or device) is only {int(dev_size(s, cp) * 262144)} (4k) blocks.\nYou requested a new size of {int(new * 262144)} blocks.", 1)
    if abs(new - f["size"]) < 0.001:
        return f"{head}\nThe filesystem is already {int(new * 262144)} (4k) blocks long.  Nothing to do!\n"
    mp = mounted_at(s, cp)
    if new < f["size"]:
        if mp:
            raise Fail(f"{head}\nFilesystem at {cp} is mounted on {mp}; on-line resizing required\nresize2fs: On-line shrinking not supported", 1)
        if new < f["used"]:
            raise Fail(f"{head}\nresize2fs: New size smaller than minimum ({int(f['used'] * 262144)})", 1)
    out = [head] + ([f"Filesystem at {cp} is mounted on {mp}; on-line resizing required", f"old_desc_blocks = {int(f['size']) // 8 + 1}, new_desc_blocks = {int(new) // 8 + 1}"] if mp else
                    [f"Resizing the filesystem on {cp} to {int(new * 262144)} (4k) blocks."])
    f["size"] = new
    f.pop("corrupt", None)
    out.append(f"The filesystem on {cp} is now {int(new * 262144)} (4k) blocks long.\n")
    return join(out)


@soft_command("xfs_info", help="Geometría de un sistema de ficheros XFS", area=A_STO, usage="xfs_info /")
def xfs_info(sess, args, stdin):
    _blk_ok(sess, "xfs_info")
    s = sto(sess)
    t = next((a for a in args if not a.startswith("-")), "/")
    cp = _fs_by_target(s, sess.path(t) if not t.startswith("/dev/") else t)
    f = s["fs"].get(cp or "")
    if not f or f["type"] != "xfs":
        raise Fail(f"xfs_info: {t} is not a mounted XFS filesystem" if not t.startswith("/dev/") else f"{t}: is not a valid XFS filesystem (unexpected SB magic number 0x00000000)", 1)
    return join(_xfs_meta(cp, f["size"]))


@soft_command("xfs_repair", "fsck", "e2fsck", "fsck.xfs", help="Comprueba/repara sistemas de ficheros (desmontados)", area=A_STO, usage="xfs_repair -n /dev/vg/lv | e2fsck -f /dev/vg/lv")
def fsck(sess, args, stdin):
    _blk_ok(sess, "fsck")
    _sys.need_root(sess, "fsck: Permission denied")
    s = sto(sess)
    t = next((a for a in args if not a.startswith("-")), None)
    cp = canon(s, t) if t else None
    f = s["fs"].get(cp or "")
    if not f:
        raise Fail(f"fsck: cannot check {t}: no filesystem found", 8)
    if mounted_at(s, cp):
        raise Fail(f"{t} is mounted.\nxfs_repair: {t} contains a mounted and writable filesystem\n\nfatal error -- couldn't initialize XFS library" if f["type"] == "xfs"
                   else f"e2fsck 1.46.5 (30-Dec-2021)\n{t} is mounted.\ne2fsck: Cannot continue, aborting.", 8)
    if f.get("corrupt"):
        if f["type"] == "xfs":
            return Result(f"Phase 1 - find and verify superblock...\nbad primary superblock - filesystem size larger than device (LV reducido por debajo del FS)\n"
                          "Sorry, could not find valid secondary superblock\nExiting now.\n(simulador: vuelve a ampliar el LV a su tamaño original con lvextend -L)", "", 1)
        return Result(f"e2fsck 1.46.5 (30-Dec-2021)\nThe filesystem size (according to the superblock) is {int(f['size'] * 262144)} blocks\n"
                      f"The physical size of the device is {int(dev_size(s, cp) * 262144)} blocks\nEither the superblock or the partition table is likely to be corrupt!", "", 8)
    if f["type"] == "xfs":
        return join(["Phase 1 - find and verify superblock...", "Phase 2 - using internal log", "        - zero log...", "        - scan filesystem freespace and inode maps...",
                     "Phase 3 - for each AG...", "Phase 4 - check for duplicate blocks...", "Phase 5 - rebuild AG headers and trees..." if "-n" not in args else "No modify flag set, skipping phase 5",
                     "Phase 6 - check inode connectivity...", "Phase 7 - verify and correct link counts...", "done"])
    return f"e2fsck 1.46.5 (30-Dec-2021)\nPass 1: Checking inodes, blocks, and sizes\nPass 2: Checking directory structure\nPass 3: Checking directory connectivity\nPass 4: Checking reference counts\nPass 5: Checking group summary information\n{t}: 11/{int(f['size'] * 65536)} files (0.0% non-contiguous), {int(f['used'] * 262144)}/{int(f['size'] * 262144)} blocks"


# ====================================================================== montajes y vistas (df, lsblk, mount, blkid, findmnt)
def _hsize(gb):
    if gb <= 0:
        return "0"
    if gb >= 10:
        return f"{gb:.0f}G"
    if gb >= 1:
        return f"{gb:.1f}G"
    return f"{gb * 1024:.0f}M"


def _model_df_rows(sess, s, hfmt, with_type):
    rows = []
    for mp, dev in s["mounts"].items():
        f = s["fs"].get(dev, {"size": dev_size(s, dev), "used": 0, "type": "?"})
        size, used = f["size"], min(f["used"], f["size"])
        fmt = _hsize if hfmt else (lambda g: str(int(g * 1024 * 1024)))
        row = [dev, fmt(size), fmt(used), fmt(max(0, size - used)), f"{int(round(used / size * 100)) if size else 0}%", mp]
        if with_type:
            row.insert(1, f["type"])
        rows.append(row)
    return rows


def _df_filter(sess, s, rows, paths, mp_col):
    if not paths:
        return rows
    out = []
    for p in paths:
        ap = sess.path(p)
        best = max((r for r in rows if ap == r[mp_col] or ap.startswith(r[mp_col].rstrip("/") + "/") or r[mp_col] == "/"), key=lambda r: len(r[mp_col]), default=None)
        if best and best not in out:
            out.append(best)
    return out


@R._wrap("df")
def _df(sess, args, stdin, orig):
    h = sess.host
    if h["type"] in ("node", "pod"):
        return orig(sess, args, stdin)
    s = sto(sess)
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    hfmt = "h" in flags or "H" in flags or "--human-readable" in args
    with_t = "T" in flags or "--print-type" in args
    paths = [a for a in args if not a.startswith("-")]
    if h["type"] == "workstation":
        base = orig(sess, [a for a in args if a in ("-h", "-H")], stdin)
        base = base.out if isinstance(base, Result) else base
        rows = []
        for line in base.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 6:
                r = parts[:5] + [" ".join(parts[5:])]
                if with_t:
                    r.insert(1, "tmpfs" if r[0] == "tmpfs" else "ext4")
                rows.append(r)
        rows += _model_df_rows(sess, s, hfmt, with_t)
    else:
        fmt = _hsize if hfmt else (lambda g: str(int(g * 1024 * 1024)))
        rows = [["devtmpfs", fmt(0.004), fmt(0), fmt(0.004), "0%", "/dev"], ["tmpfs", fmt(15.6), fmt(0), fmt(15.6), "0%", "/dev/shm"],
                ["tmpfs", fmt(6.2), fmt(0.02), fmt(6.2), "1%", "/run"]]
        if with_t:
            for r in rows:
                r.insert(1, r[0])
        rows += _model_df_rows(sess, s, hfmt, with_t)
        rows.append(["tmpfs"] + (["tmpfs"] if with_t else []) + [fmt(3.1), fmt(0), fmt(3.1), "0%", "/run/user/0"])
    mp_col = 6 if with_t else 5
    rows = _df_filter(sess, s, rows, paths, mp_col)
    hdr = ["Filesystem"] + (["Type"] if with_t else []) + ["Size" if hfmt else "1K-blocks", "Used", "Avail", "Use%", "Mounted on"]
    return table(hdr, rows, "  ")


def _dm_minors(s):
    out = {}
    i = 0
    for m in s["mp"]:
        if m in s["devs"]:
            out[f"/dev/mapper/{m}"] = i
            i += 1
    for k in s["lvs"]:
        out["/dev/mapper/" + _lv_dm(k)] = i
        i += 1
    return out


def _lsblk_rows(sess, s, only_extra=False, fsmode=False, disks_only=False):
    dm = _dm_minors(s)
    disks = sorted(n for n, v in s["devs"].items() if v["type"] == "disk" and (not only_extra or v.get("extra")))
    rows = []

    def mountpoint(cp):
        if cp in s["swap"]:
            return "[SWAP]"
        return mounted_at(s, cp) or ""

    def node_children(kind, ident):
        out = []
        if kind == "dev":
            for c in sorted(children(s, ident)):
                out.append(("dev", c))
            m = mp_of(s, ident)
            if m:
                out.append(("dev", m))
            if ident in s["pvs"] and s["pvs"][ident]:
                vg = s["pvs"][ident]
                out += [("lv", k) for k in s["lvs"] if k.split("/")[0] == vg]
        return out

    def emit(kind, ident, prefix, last, depth):
        if kind == "dev":
            v = s["devs"][ident]
            cp = f"/dev/mapper/{ident}" if v["type"] == "mpath" else f"/dev/{ident}"
            name = ident
            idx = _didx(ident) if v["type"] == "disk" else 0
            if v["type"] == "disk":
                majmin = f"8:{idx * 16}"
            elif v["type"] == "part":
                pidx = _didx(v["parent"])
                pnum = int(re.sub(r"\D", "", ident[-2:]) or 1)
                majmin = f"8:{pidx * 16 + pnum}"
            else:
                majmin = f"253:{dm.get(cp, 0)}"
            typ = v["type"]
            size = v["size"]
        else:
            cp = "/dev/mapper/" + _lv_dm(ident)
            name = _lv_dm(ident)
            majmin = f"253:{dm.get(cp, 0)}"
            typ = "lvm"
            size = s["lvs"][ident]["size"]
        branch = "" if depth == 0 else (prefix + ("└─" if last else "├─"))
        f = s["fs"].get(cp, {})
        if fsmode:
            fstype = f.get("type", "") if f else ("LVM2_member" if kind == "dev" and ident in s["pvs"] else "mpath_member" if kind == "dev" and mp_of(s, ident) else "")
            used = f.get("used", 0)
            avail = _hsize(max(0, f.get("size", 0) - used)) if mountpoint(cp) and f.get("type") not in ("swap",) else ""
            pct = f"{int(round(used / f['size'] * 100))}%" if avail else ""
            rows.append([branch + name, fstype, "1" if fstype == "xfs" else "1.0" if fstype.startswith("ext") else "LVM2 001" if fstype == "LVM2_member" else "",
                         f.get("label", ""), f.get("uuid", R._uuid(ident + "pv") if fstype == "LVM2_member" else ""), avail, pct, mountpoint(cp)])
        else:
            rows.append([branch + name, majmin, "0", f"{size:g}G" if size >= 1 else f"{int(size * 1024)}M", "0", typ, mountpoint(cp)])
        if disks_only:
            return
        kids = node_children(kind, ident)
        for i, (k2, i2) in enumerate(kids):
            emit(k2, i2, ("" if depth == 0 else prefix + ("  " if last else "│ ")), i == len(kids) - 1, depth + 1)

    for d in disks:
        emit("dev", d, "", True, 0)
    return rows


@R._wrap("lsblk")
def _lsblk(sess, args, stdin, orig):
    h = sess.host
    if h["type"] in ("node", "pod"):
        return orig(sess, args, stdin)
    s = sto(sess)
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    fsmode = "f" in flags or "--fs" in args
    disks_only = "d" in flags
    if "S" in flags:
        rows = [[n, v.get("hctl", "0:0:0:0"), "disk", v.get("vendor", "VMware"), v.get("model", "Virtual disk"), "1.0", sha(n, 12), v.get("tran", "sas")]
                for n, v in sorted(s["devs"].items()) if v["type"] == "disk"]
        if h["type"] == "workstation":
            rows = [["sda", "0:0:0:0", "disk", "Msft", "Virtual Disk", "1.0", "", ""], ["sdb", "0:0:1:0", "disk", "Msft", "Virtual Disk", "1.0", "", ""]] + rows
        return table(["NAME", "HCTL", "TYPE", "VENDOR", "MODEL", "REV", "SERIAL", "TRAN"], rows, " ")
    hdr = ["NAME", "FSTYPE", "FSVER", "LABEL", "UUID", "FSAVAIL", "FSUSE%", "MOUNTPOINTS"] if fsmode else ["NAME", "MAJ:MIN", "RM", "SIZE", "RO", "TYPE", "MOUNTPOINTS"]
    if h["type"] == "workstation":
        base = orig(sess, [], stdin)
        base = base.out if isinstance(base, Result) else base
        extra = _lsblk_rows(sess, s, only_extra=True, fsmode=fsmode, disks_only=disks_only)
        if fsmode:
            base_rows = [["sda", "", "", "", "", "", "", ""], ["├─sda1", "ext4", "1.0", "cloudimg-rootfs", "5f2c1d2a-8a1e-4a4b-9c0b-1f3d2b6a7e11", "153G", "39%", "/"],
                         ["└─sda15", "vfat", "FAT32", "UEFI", "B1C2-0D3E", "99.6M", "6%", "/boot/efi"], ["sdb", "", "", "", "", "", "", ""],
                         ["└─sdb1", "ext4", "1.0", "", "9e1b7c55-1f0a-4e57-9d55-2f1c3a8b9e10", "290G", "42%", "/home"]]
            return table(hdr, base_rows + extra, " ")
        if not extra:
            return base
        rows = [l.split(None, 6) for l in base.splitlines()[1:]]
        rows = [r + [""] * (7 - len(r)) for r in rows]
        if disks_only:
            rows = [r for r in rows if not r[0].startswith(("├", "└"))]
        return table(hdr, rows + extra, " ")
    return table(hdr, _lsblk_rows(sess, s, fsmode=fsmode, disks_only=disks_only), " ")


def _mount_lines(sess, s):
    out = []
    for mp, dev in s["mounts"].items():
        f = s["fs"].get(dev, {})
        opts = "rw,relatime,seclabel,attr2,inode64,logbufs=8,logbsize=32k,noquota" if f.get("type") == "xfs" else "rw,relatime,seclabel" if f.get("type") == "ext4" else "rw,relatime"
        out.append(f"{dev} on {mp} type {f.get('type', 'auto')} ({opts})")
    return out


def _do_mount(sess, s, dev, mp, typ=None, opts=""):
    cp = canon(s, dev)
    if not cp:
        raise Fail(f"mount: {mp}: special device {dev} does not exist.", 32)
    f = s["fs"].get(cp)
    if not sess.vfs.isdir(mp):
        raise Fail(f"mount: {mp}: mount point does not exist.", 32)
    if mounted_at(s, cp) == mp:
        raise Fail(f"mount: {mp}: {cp} already mounted on {mp}.", 32)
    if mp in s["mounts"]:
        raise Fail(f"mount: {mp}: {s['mounts'][mp]} already mounted on {mp}.", 32)
    if not f or f["type"] == "swap" or (typ and typ not in ("auto", f["type"])) or f.get("corrupt"):
        raise Fail(f"mount: {mp}: wrong fs type, bad option, bad superblock on {cp}, missing codepage or helper program, or other error.\n"
                   f"       dmesg(1) may have more information after failed mount system call." + ("\n(simulador: el dispositivo no tiene sistema de ficheros: mkfs.xfs/mkfs.ext4)" if not f else ""), 32)
    r = resolve(s, cp)
    if r[0] == "dev" and (r[1] in s["pvs"] or mp_of(s, r[1])):
        raise Fail(f"mount: {mp}: unknown filesystem type 'LVM2_member'." if r[1] in s["pvs"] else f"mount: {mp}: {cp} already in use (mpath_member).", 32)
    s["mounts"][mp] = cp


def _fstab_entries(sess):
    if not sess.vfs.isfile("/etc/fstab"):
        return []
    out = []
    for line in sess.vfs.read("/etc/fstab").splitlines():
        t = line.split()
        if not t or t[0].startswith("#") or len(t) < 3:
            continue
        out.append((t[0], t[1], t[2], t[3] if len(t) > 3 else "defaults"))
    return out


@R._wrap("mount")
def _mount(sess, args, stdin, orig):
    h = sess.host
    if h["type"] in ("node", "pod"):
        return orig(sess, args, stdin)
    s = sto(sess)
    pos, o, _ = parse_flags(args, values={"t": ["-t", "--types"], "o": ["-o", "--options"]},
                            bools={"a": ["-a", "--all"], "v": ["-v"], "l": ["-l"], "f": ["-f", "--fake"]}, allow_unknown=True, cmd="mount")
    if not pos and not o["a"]:
        base = []
        if h["type"] == "workstation":
            r = orig(sess, [], stdin)
            base = (r.out if isinstance(r, Result) else r).splitlines()
        else:
            base = ["proc on /proc type proc (rw,nosuid,nodev,noexec,relatime)", "sysfs on /sys type sysfs (rw,nosuid,nodev,noexec,relatime,seclabel)",
                    "devtmpfs on /dev type devtmpfs (rw,nosuid,seclabel,size=4096k,mode=755)", "tmpfs on /dev/shm type tmpfs (rw,nosuid,nodev,seclabel)"]
        lines = base + _mount_lines(sess, s)
        if o["t"]:
            lines = [l for l in lines if f" type {o['t']} " in l]
        return join(lines)
    _sys.need_root(sess, "mount: only root can do that")
    if o["a"]:
        out = []
        for dev, mp, typ, opts in _fstab_entries(sess):
            if typ in ("swap",) or mp in ("none", "swap") or "noauto" in opts:
                continue
            if mp in s["mounts"] or (h["type"] == "workstation" and mp in ("/", "/home", "/boot/efi", "/mnt")):
                continue
            cp = canon(s, dev)
            if cp is None and h["type"] == "workstation" and (dev.startswith("LABEL=") or dev.startswith("/dev/sd") and dev[5:8] in ("sda", "sdb")):
                continue
            try:
                _do_mount(sess, s, dev, mp, typ)
                if o["v"]:
                    out.append(f"{mp:<24}: successfully mounted")
            except Fail as e:
                if "nofail" in opts:
                    continue
                raise Fail(e.msg.replace(f"mount: {mp}:", f"mount: {mp}:"), e.rc)
        return join(out)
    if len(pos) == 1:
        target = pos[0]
        ent = next((e for e in _fstab_entries(sess) if e[1] == sess.path(target) or e[0] == target), None)
        if not ent:
            if h["type"] == "workstation":
                return orig(sess, args, stdin)
            raise Fail(f"mount: {target}: can't find in /etc/fstab.", 1)
        _do_mount(sess, s, ent[0], ent[1], ent[2])
        return ""
    dev, mp = pos[0], sess.path(pos[1])
    if not canon(s, dev) and h["type"] == "workstation":
        return orig(sess, args, stdin)
    _do_mount(sess, s, dev, mp, o["t"])
    return ""


@R._wrap("umount")
def _umount(sess, args, stdin, orig):
    h = sess.host
    if h["type"] in ("node", "pod"):
        return orig(sess, args, stdin)
    s = sto(sess)
    targets = [a for a in args if not a.startswith("-")]
    if not targets:
        raise Fail("Usage:\n umount [-hV]\n umount -a [options]\n umount [options] <source> | <directory>", 1)
    _sys.need_root(sess, "umount: only root can unmount")
    lazy = any("l" in a for a in args if a.startswith("-"))
    for t in targets:
        mp = sess.path(t) if not t.startswith("/dev/") else mounted_at(s, canon(s, t) or "")
        if not mp or mp not in s["mounts"]:
            if h["type"] == "workstation":
                return orig(sess, args, stdin)
            raise Fail(f"umount: {t}: not mounted.", 32)
        if mp == "/":
            raise Fail("umount: /: target is busy.", 32)
        if (sess.cwd == mp or sess.cwd.startswith(mp.rstrip("/") + "/")) and not lazy:
            raise Fail(f"umount: {mp}: target is busy.\n(simulador: tu shell está dentro de {mp}; haz cd / primero o mira 'lsof +D {mp}' / 'fuser -vm {mp}')", 32)
        if mp in ("/var/lib/pgsql",) and sess.state.get("services", {}).get(sess.host_key(), {}).get("postgresql-13") == "active" and not lazy:
            raise Fail(f"umount: {mp}: target is busy.\n(simulador: postgresql-13 tiene ficheros abiertos: systemctl stop postgresql-13)", 32)
        del s["mounts"][mp]
    return ""


@R._wrap("blkid")
def _blkid(sess, args, stdin, orig):
    h = sess.host
    if h["type"] in ("node", "pod"):
        return orig(sess, args, stdin)
    s = sto(sess)
    lines = []
    if h["type"] == "workstation":
        r = orig(sess, args, stdin)
        lines = (r.out if isinstance(r, Result) else r).splitlines()
    for cp, f in s["fs"].items():
        lines.append(f'{cp}: {("LABEL=" + chr(34) + f["label"] + chr(34) + " ") if f.get("label") else ""}UUID="{f["uuid"]}" '
                     f'{"BLOCK_SIZE=" + chr(34) + "512" + chr(34) + " " if f["type"] == "xfs" else ""}TYPE="{f["type"]}"')
    for d, vg in s["pvs"].items():
        path = f"/dev/mapper/{d}" if s["devs"][d]["type"] == "mpath" else f"/dev/{d}"
        lines.append(f'{path}: UUID="{R._uuid(d + "pv")}" TYPE="LVM2_member"')
    for m, v in s["mp"].items():
        for p in v["paths"]:
            lines.append(f'/dev/{p}: TYPE="mpath_member"')
    pos = [a for a in args if not a.startswith("-")]
    if pos:
        lines = [l for l in lines if any(l.startswith(p + ":") or l.startswith(canon(s, p) or "\0") for p in pos)]
        if not lines:
            return Result("", "", 2)
    return join(lines)


@soft_command("findmnt", help="Árbol de sistemas de ficheros montados", area=A_STO, usage="findmnt | findmnt /var/lib/pgsql | findmnt --verify")
def findmnt(sess, args, stdin):
    _blk_ok(sess, "findmnt")
    s = sto(sess)
    if "--verify" in args:
        out, errs = [], 0
        for dev, mp, typ, opts in _fstab_entries(sess):
            if typ == "swap":
                continue
            if sess.host["type"] == "workstation" and mp in ("/", "/home", "/boot/efi", "/mnt"):
                continue
            cp = canon(s, dev)
            if not cp:
                out += [mp, f"   [E] unreachable source: {dev}: No such file or directory"]
                errs += 1
            elif not sess.vfs.isdir(mp):
                out += [mp, f"   [W] target specified more than once" if False else f"   [W] non-existing target"]
            elif s["fs"].get(cp, {}).get("type") not in (typ, None) and typ != "auto":
                out += [mp, f"   [E] {typ} does not match with on-disk {s['fs'].get(cp, {}).get('type', 'none')}"]
                errs += 1
        out.append(f"\n{errs} parse errors, {errs} errors, 0 warnings")
        return Result(join(out), "", 1 if errs else 0)
    pos = [a for a in args if not a.startswith("-")]
    rows = [["/", s["mounts"].get("/", "/dev/sda1"), s["fs"].get(s["mounts"].get("/", ""), {}).get("type", "ext4"), "rw,relatime"]]
    for mp, dev in s["mounts"].items():
        if mp == "/":
            continue
        rows.append([("├─" if True else "") + mp, dev, s["fs"].get(dev, {}).get("type", ""), "rw,relatime"])
    if pos:
        ap = sess.path(pos[0])
        rows = [r for r in rows if r[0].lstrip("├─") == ap or r[1] == pos[0]]
        if not rows:
            return Result("", "", 1)
    return table(["TARGET", "SOURCE", "FSTYPE", "OPTIONS"], rows, " ")


def remount_from_fstab(sess, st):
    """Al reiniciar: sólo quedan montados los del /etc/fstab (y '/' siempre)."""
    s = st["sto"]
    root = s["mounts"].get("/")
    s["mounts"] = {"/": root} if root else {}
    log = []
    for dev, mp, typ, opts in _fstab_entries(sess):
        if typ == "swap" or mp in ("none", "swap", "/"):
            continue
        cp = canon(s, dev)
        f = s["fs"].get(cp or "")
        if not cp or not f or (typ not in ("auto", f["type"])) or f.get("corrupt"):
            if "nofail" in opts:
                continue
            log.append(f"[FAILED] Failed to mount {mp} ({dev}); el arranque entró en modo emergencia y el laboratorio lo recuperó sin ese montaje: revisa /etc/fstab (findmnt --verify)")
            continue
        if not sess.vfs.isdir(mp):
            sess.vfs.mkdir(mp, parents=True)
        s["mounts"][mp] = cp
    for mp in list(s["mounts"]):
        pass
    return log


# ====================================================================== multipath
def _mp_ok(sess):
    _blk_ok(sess, "multipath")
    o = R.os_of(sess)
    inst = R._installed(sess)
    if R._is_server(sess) and not ("device-mapper-multipath" in inst or "multipath-tools" in inst):
        R.not_found(sess, "multipath", "dnf install -y device-mapper-multipath && mpathconf --enable --with_multipathd y")
    if not R._is_server(sess):
        raise Fail("multipath: (simulador) tu estación no tiene SAN; practica en rhel8-db01 (ssh root@rhel8-db01)", 1)
    return o


def _fc_rescue(sess, s):
    for host in ("host1", "host2"):
        p = f"/sys/class/fc_host/{host}/issue_lip"
        if sess.vfs.exists(p):
            s["fc_down"] = []
            sess.vfs.remove(p)
            if sess.vfs.exists(f"/sys/class/fc_host/{host}/port_state"):
                sess.vfs.write(f"/sys/class/fc_host/{host}/port_state", "Online\n")


def _path_state(s, p):
    return ("failed", "faulty", "running") if p in s["fc_down"] else ("active", "ready", "running")


def _mp_ll(sess, s, maps=None):
    out = []
    for m, v in s["mp"].items():
        if maps and m not in maps:
            continue
        dev = s["devs"].get(m, {"size": 0})
        dm = _dm_minors(s).get(f"/dev/mapper/{m}", 0)
        vendor = s["devs"][v["paths"][0]].get("vendor", "NETAPP") + "," + s["devs"][v["paths"][0]].get("model", "LUN C-Mode")
        out += [f"{m} ({v['wwid']}) dm-{dm} {vendor}", f"size={dev['size']:g}G features='3 queue_if_no_path pg_init_retries 50' hwhandler='1 alua' wp=rw"]
        for i, p in enumerate(v["paths"]):
            st = _path_state(s, p)
            last = i == len(v["paths"]) - 1
            prio = 50 if i == 0 else 10
            gstat = "active" if i == 0 and st[0] == "active" else ("enabled" if st[0] == "active" else "enabled")
            if i == 0 and st[0] != "active":
                gstat = "enabled"
            out.append(f"{'`' if last else '|'}-+- policy='service-time 0' prio={prio if st[0] == 'active' else 0} status={gstat}")
            hctl = s["devs"][p].get("hctl", "1:0:0:0")
            idx = _didx(p)
            out.append(f"{' ' if last else '|'} `- {hctl} {p} 8:{idx * 16} {st[0]} {st[1]} {st[2]}")
    return out


@soft_command("multipath", help="DM-Multipath: mapas y caminos SAN", area=A_STO, usage="multipath -ll | multipath -r | multipath -v2 | multipath -F")
def multipath(sess, args, stdin):
    _mp_ok(sess)
    s = sto(sess)
    _fc_rescue(sess, s)
    svc = sess.state.get("services", {}).get(sess.host_key(), {}).get("multipathd")
    flags = "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))
    if "ll" in flags or "l" in flags or not args:
        if not args and svc == "active":
            return ""
        return join(_mp_ll(sess, s, [a for a in args if not a.startswith("-")] or None))
    _sys.need_root(sess, "multipath: must be root")
    if "r" in flags:
        return join([f"reload: {m} ({v['wwid']}) undef NETAPP,LUN C-Mode" for m, v in s["mp"].items()])
    if "F" in flags:
        busy = [m for m in s["mp"] if m in s["pvs"] or mounted_at(s, f"/dev/mapper/{m}")]
        if busy:
            return Result("", f"{busy[0]}: map in use", 1)
        return ""
    if "v" in flags or "a" in flags:
        return ""
    if "t" in flags or "T" in flags:
        return sess.vfs.read("/etc/multipath.conf") if sess.vfs.exists("/etc/multipath.conf") else "defaults {\n\tuser_friendly_names yes\n}"
    raise Fail("multipath: (simulador) opciones: -ll, -r, -F, -v2, -t", 1)


@soft_command("multipathd", help="Demonio de multipath (show paths/maps, reinstate/fail path, reconfigure)", area=A_STO,
              usage="multipathd show paths | multipathd show maps topology | multipathd reinstate path sdc | multipathd -k'show paths'")
def multipathd(sess, args, stdin):
    _mp_ok(sess)
    s = sto(sess)
    _fc_rescue(sess, s)
    if args and args[0].startswith("-k"):
        args = (args[0][2:] or " ".join(args[1:])).strip("'\"").split() if args[0] != "-k" else " ".join(args[1:]).strip("'\"").split()
    if sess.state.get("services", {}).get(sess.host_key(), {}).get("multipathd") != "active":
        raise Fail("ux_socket_connect: Connection refused\n(multipathd no está corriendo: systemctl start multipathd)", 1)
    cmd = " ".join(args)
    if cmd in ("show paths", "list paths", "show path"):
        rows = []
        for m, v in s["mp"].items():
            for p in v["paths"]:
                st = _path_state(s, p)
                idx = _didx(p)
                rows.append([s["devs"][p].get("hctl"), p, f"8:{idx * 16}", 50 if st[0] == "active" else 0, st[0], st[1], st[2], "XXXXXXXXXX" if st[0] == "active" else "..........", "unknown"])
        return table(["hcil", "dev", "dev_t", "pri", "dm_st", "chk_st", "dev_st", "next_check", "checker"], rows, " ")
    if cmd in ("show maps", "list maps"):
        rows = [[m, f"dm-{_dm_minors(s).get(f'/dev/mapper/{m}', 0)}", v["wwid"]] for m, v in s["mp"].items()]
        return table(["name", "sysfs", "uuid"], rows, " ")
    if cmd in ("show maps topology", "show topology", "show maps topo"):
        return join(_mp_ll(sess, s))
    m = re.fullmatch(r"(reinstate|fail) path (\w+)", cmd)
    if m:
        p = m.group(2)
        if not any(p in v["paths"] for v in s["mp"].values()):
            return "fail"
        if m.group(1) == "reinstate":
            if p in s["fc_down"]:
                return "fail\n(simulador: el puerto FC sigue caído: el checker no ve el camino. Fuerza un LIP con 'echo 1 > /sys/class/fc_host/host2/issue_lip' o rescan-scsi-bus.sh)"
            return "ok"
        _sys.need_root(sess, "permission denied")
        if p not in s["fc_down"]:
            s["fc_down"].append(p)
        return "ok"
    if cmd in ("reconfigure", "reconfig"):
        return "ok"
    if cmd.startswith("resize map"):
        return "ok"
    if cmd in ("show config", "show conf"):
        return sess.vfs.read("/etc/multipath.conf") if sess.vfs.exists("/etc/multipath.conf") else ""
    raise Fail(f"multipathd: unknown command '{cmd}'", 1)


@soft_command("mpathconf", help="Configura DM-Multipath (RHEL)", area=A_STO, usage="mpathconf --enable --with_multipathd y")
def mpathconf(sess, args, stdin):
    _mp_ok(sess)
    s = sto(sess)
    if "--enable" in args:
        _sys.need_root(sess, "mpathconf: must be root")
        if not sess.vfs.exists("/etc/multipath.conf"):
            sess.vfs.write("/etc/multipath.conf", "defaults {\n\tuser_friendly_names yes\n\tfind_multipaths yes\n}\n", make_parents=True)
        if "--with_multipathd" in args and args[args.index("--with_multipathd") + 1:args.index("--with_multipathd") + 2] == ["y"]:
            sess.state["services"][sess.host_key()]["multipathd"] = "active"
        return ""
    return join(["multipath is enabled" if sess.vfs.exists("/etc/multipath.conf") else "multipath is disabled", "find_multipaths is yes", "user_friendly_names is enabled",
                 f"dm_multipath module is loaded", f"multipathd is {'running' if sess.state['services'][sess.host_key()].get('multipathd') == 'active' else 'not running'}"])


@soft_command("rescan-scsi-bus.sh", help="Reescanea el bus SCSI/FC (sg3_utils)", area=A_STO, usage="rescan-scsi-bus.sh [-a] [-i]")
def rescan_scsi(sess, args, stdin):
    _mp_ok(sess)
    _sys.need_root(sess, "rescan-scsi-bus.sh: must be root")
    s = sto(sess)
    fixed = list(s["fc_down"])
    s["fc_down"] = []
    hosts = sorted({v.get("hctl", "0:0:0:0").split(":")[0] for v in s["devs"].values() if v["type"] == "disk"})
    out = [f"Scanning SCSI subsystem for new devices"] + [f"Scanning host {h} for  all SCSI target IDs, all LUNs" for h in hosts]
    if "-i" in args:
        out.insert(1, "Issuing LIP on host1 host2")
    out += [f" Scanning for device {s['devs'][p]['hctl']} ... \nOLD: Host: scsi{s['devs'][p]['hctl'].split(':')[0]} Channel: 00 Id: 00 Lun: 00\n      Vendor: NETAPP   Model: LUN C-Mode       Rev: 9800" for p in fixed]
    out += ["0 new or changed device(s) found.", "0 remapped or resized device(s) found.", "0 device(s) removed."]
    return join(out)


@soft_command("lsscsi", help="Lista dispositivos SCSI (H:C:T:L)", area=A_STO, usage="lsscsi [-t]")
def lsscsi(sess, args, stdin):
    _blk_ok(sess, "lsscsi")
    s = sto(sess)
    rows = []
    if sess.host["type"] == "workstation":
        rows += [("0:0:0:0", "Msft", "Virtual Disk", "1.0", "/dev/sda", ""), ("0:0:1:0", "Msft", "Virtual Disk", "1.0", "/dev/sdb", "")]
    for n, v in sorted(s["devs"].items()):
        if v["type"] == "disk":
            tr = {"iscsi": f"iqn...,t,0x{ISCSI_PORTALS.get('10.20.1.50')[0]}", "fc": "fc:0x500a0981891b8dc5,0x" + sha(n, 6), "sas": "sas:0x5000c500" + sha(n, 8)}[v.get("tran", "sas")]
            rows.append((v.get("hctl", "0:0:0:0"), v.get("vendor", "VMware"), v.get("model", "Virtual disk"), "9800" if v.get("vendor") == "NETAPP" else "2.0", f"/dev/{n}", tr))
    if "-t" in args:
        return join(f"[{h}]    disk    {t:<40} {d}" for h, _, _, _, d, t in rows)
    return join(f"[{h}]    disk    {ve:<8} {mo:<16} {rv:<5} {d}" for h, ve, mo, rv, d, _ in rows)


# ====================================================================== iSCSI
def _iscsi_ok(sess):
    _blk_ok(sess, "iscsiadm")
    inst = R._installed(sess)
    if R._is_server(sess) and R.family(sess) == "rhel" and "iscsi-initiator-utils" not in inst:
        R.not_found(sess, "iscsiadm", "dnf install -y iscsi-initiator-utils")
    if R._is_server(sess) and R.family(sess) == "debian":
        R.not_found(sess, "iscsiadm", "apt install open-iscsi")


def _next_sd(s):
    used = {n for n in s["devs"] if re.fullmatch(r"sd[a-z]+", n)}
    for ch in "bcdefghijklmnop":
        if f"sd{ch}" not in used:
            return f"sd{ch}"
    return "sdz"


@soft_command("iscsiadm", help="Iniciador iSCSI: discovery, login/logout, sesiones", area=A_STO,
              usage="iscsiadm -m discovery -t st -p 10.20.1.50 | iscsiadm -m node -l | iscsiadm -m session -P 3 | iscsiadm -m node -u")
def iscsiadm(sess, args, stdin):
    _iscsi_ok(sess)
    s = sto(sess)
    isc = s["iscsi"]
    pos, o, _ = parse_flags(args, values={"m": ["-m", "--mode"], "t": ["-t", "--type"], "p": ["-p", "--portal"], "T": ["-T", "--targetname"],
                                          "P": ["-P", "--print"], "o": ["-o", "--op"], "n": ["-n", "--name"], "v": ["-v", "--value"], "r": ["-r", "--sid"]},
                            bools={"l": ["-l", "--login"], "u": ["-u", "--logout"], "R": ["-R", "--rescan"], "L": ["-L", "--loginall"], "U": ["-U", "--logoutall"]},
                            allow_unknown=True, cmd="iscsiadm")
    mode = o["m"]
    if not mode:
        raise Fail("iscsiadm: no mode specified (use -m discovery | node | session | iface)", 7)
    if mode in ("discovery", "discoverydb"):
        _sys.need_root(sess, "iscsiadm: Could not open /etc/iscsi/nodes: Permission denied")
        portal = (o["p"] or "").split(":")[0]
        if portal in ("netapp-svm01-iscsi-a",):
            portal = "10.20.1.50"
        if portal in ("netapp-svm01-iscsi-b",):
            portal = "10.20.1.51"
        if portal not in ISCSI_PORTALS or not R._is_server(sess):
            raise Fail(f"iscsiadm: cannot make connection to {portal or '?'}: No route to host\niscsiadm: cannot make connection to {portal or '?'}: No route to host\n"
                       "iscsiadm: connection login retries (reopen_max) 5 exceeded\niscsiadm: Could not perform SendTargets discovery: encountered connection failure", 4)
        isc["discovered"] = sorted(ISCSI_PORTALS)
        sess.state["services"][sess.host_key()]["iscsid"] = "active"
        return join(f"{p}:3260,{ISCSI_PORTALS[p][0]} {ISCSI_IQN}" for p in sorted(ISCSI_PORTALS))
    if mode == "node":
        if not isc["discovered"]:
            raise Fail("iscsiadm: No records found", 21)
        if o["o"] == "update":
            _sys.need_root(sess, "iscsiadm: permission denied")
            isc["startup"] = o["v"]
            return ""
        if o["o"] == "delete":
            if isc["sessions"]:
                raise Fail("iscsiadm: This command will remove the record [...] but a session is using it. Logout session then rerun command to remove record.", 1)
            isc["discovered"] = []
            return ""
        portals = [o["p"].split(":")[0]] if o["p"] else isc["discovered"]
        if o["T"] and o["T"] != ISCSI_IQN:
            raise Fail("iscsiadm: No records found", 21)
        if o["l"] or o["L"]:
            _sys.need_root(sess, "iscsiadm: Could not login: Permission denied")
            authorized = R._is_server(sess) and sess.host["name"] == "rhel8-db01"
            out = []
            for p in portals:
                tgt = f"[iface: default, target: {ISCSI_IQN}, portal: {p},3260]"
                if p in [x["portal"] for x in isc["sessions"]]:
                    out.append(f"iscsiadm: default: 1 session requested, but 1 already present.")
                    continue
                out.append(f"Logging in to {tgt}")
                if not authorized:
                    raise Fail(join(out) + f"iscsiadm: Could not login to {tgt}.\niscsiadm: initiator reported error (24 - iSCSI login failed due to authorization failure)\n"
                               "iscsiadm: Could not log into all portals\n(simulador: el igroup de la cabina sólo autoriza el IQN de rhel8-db01; mira /etc/iscsi/initiatorname.iscsi)", 24)
                dev = _next_sd(s)
                sid = max([x["sid"] for x in isc["sessions"]] + [0]) + 1
                host_no = 3 + sid
                s["devs"][dev] = _disk(100, tran="iscsi", vendor="NETAPP", model="LUN C-Mode", hctl=f"{host_no}:0:0:0")
                isc["sessions"].append({"portal": p, "sid": sid, "dev": dev})
                out.append(f"Login to {tgt} successful.")
            paths = [x["dev"] for x in isc["sessions"]]
            if paths and sess.state["services"][sess.host_key()].get("multipathd") == "active":
                mname = next((m for m, v in s["mp"].items() if v["wwid"].endswith("4c")), None) or ("mpathb" if "mpathb" not in s["mp"] else "mpathc")
                s["mp"][mname] = {"wwid": "3600a098038303634722b4d596157504c", "paths": paths}
                s["devs"][mname] = {"size": 100, "type": "mpath", "parent": None}
            sess.state["services"][sess.host_key()]["iscsid"] = "active"
            return join(out)
        if o["u"] or o["U"]:
            _sys.need_root(sess, "iscsiadm: Could not logout: Permission denied")
            if not isc["sessions"]:
                raise Fail("iscsiadm: No matching sessions found", 21)
            devs = [x["dev"] for x in isc["sessions"] if x["portal"] in portals]
            mnames = [m for m, v in s["mp"].items() if set(v["paths"]) & set(devs)]
            for m in mnames + devs:
                if m in s["pvs"] and s["pvs"][m]:
                    raise Fail(f"(simulador) /dev/{'mapper/' if m in s['mp'] else ''}{m} es un PV del VG {s['pvs'][m]}: desmonta, desactiva (vgchange -an) y "
                               f"vgreduce/vgremove antes del logout o perderás E/S", 1)
                if mounted_at(s, canon(s, f"/dev/mapper/{m}" if m in s['mp'] else f"/dev/{m}") or ""):
                    raise Fail(f"(simulador) {m} está montado: desmóntalo antes del logout", 1)
            out = []
            for x in [x for x in isc["sessions"] if x["portal"] in portals]:
                tgt = f"[sid: {x['sid']}, target: {ISCSI_IQN}, portal: {x['portal']},3260]"
                out += [f"Logging out of session {tgt}", f"Logout of {tgt} successful."]
                s["devs"].pop(x["dev"], None)
                s["fs"].pop(f"/dev/{x['dev']}", None)
                isc["sessions"].remove(x)
            for m in mnames:
                v = s["mp"][m]
                v["paths"] = [p for p in v["paths"] if p not in devs]
                if not v["paths"]:
                    del s["mp"][m]
                    s["devs"].pop(m, None)
                    s["fs"].pop(f"/dev/mapper/{m}", None)
            return join(out)
        return join(f"{p}:3260,{ISCSI_PORTALS[p][0]} {ISCSI_IQN}" for p in isc["discovered"])
    if mode == "session":
        if not isc["sessions"]:
            raise Fail("iscsiadm: No active sessions.", 21)
        if o["R"]:
            return join(f"Rescanning session [sid: {x['sid']}, target: {ISCSI_IQN}, portal: {x['portal']},3260]" for x in isc["sessions"])
        if o["P"]:
            out = ["iSCSI Transport Class version 2.0-870", "version 6.2.1.9", f"Target: {ISCSI_IQN} (non-flash)"]
            for x in isc["sessions"]:
                out += [f"\tCurrent Portal: {x['portal']}:3260,{ISCSI_PORTALS[x['portal']][0]}", f"\tPersistent Portal: {x['portal']}:3260,{ISCSI_PORTALS[x['portal']][0]}",
                        "\t\t**********", "\t\tInterface:", "\t\t**********", "\t\tIface Name: default", "\t\tIface Transport: tcp",
                        f"\t\tIface Initiatorname: iqn.1994-05.com.redhat:{sha(sess.host.get('name', ''), 12)}", f"\t\tSID: {x['sid']}",
                        "\t\tiSCSI Connection State: LOGGED IN", "\t\tiSCSI Session State: LOGGED_IN", "\t\tInternal iscsid Session State: NO CHANGE"]
                if str(o["P"]) == "3":
                    out += ["\t\t************************", "\t\tAttached SCSI devices:", "\t\t************************",
                            f"\t\tHost Number: {s['devs'].get(x['dev'], {}).get('hctl', '3:0:0:0').split(':')[0]}\tState: running",
                            f"\t\tscsi{s['devs'].get(x['dev'], {}).get('hctl', '3:0:0:0').split(':')[0]} Channel 00 Id 0 Lun: 0",
                            f"\t\t\tAttached scsi disk {x['dev']}\t\tState: running"]
            return join(out)
        return join(f"tcp: [{x['sid']}] {x['portal']}:3260,{ISCSI_PORTALS[x['portal']][0]} {ISCSI_IQN} (non-flash)" for x in isc["sessions"])
    if mode == "iface":
        return "default tcp,<empty>,<empty>,<empty>,<empty>\niser iser,<empty>,<empty>,<empty>,<empty>"
    raise Fail(f"iscsiadm: Invalid mode '{mode}'", 7)


@soft_command("vgchange", help="Activa/desactiva grupos de volúmenes", area=A_STO, usage="vgchange -ay vg | vgchange -an vg")
def vgchange(sess, args, stdin):
    _blk_ok(sess, "vgchange")
    _need_root(sess)
    s = sto(sess)
    vgsel = [a for a in args if not a.startswith("-") and a not in ("y", "n")] or list(s["vgs"])
    act = "y" if any(a in ("-ay", "-a") or a.endswith("ay") for a in args) else "n"
    out = []
    for vg in vgsel:
        if vg not in s["vgs"]:
            raise Fail(f"  Volume group \"{vg}\" not found", 5)
        n = sum(1 for k in s["lvs"] if k.split("/")[0] == vg)
        if act == "n":
            for k in s["lvs"]:
                if k.split("/")[0] == vg and (mounted_at(s, "/dev/mapper/" + _lv_dm(k)) or "/dev/mapper/" + _lv_dm(k) in s["swap"]):
                    raise Fail(f"  Logical volume {k} contains a filesystem in use.\n  Can't deactivate volume group \"{vg}\" with {n} open logical volume(s)", 5)
        out.append(f"  {n if act == 'y' else 0} logical volume(s) in volume group \"{vg}\" now active")
    return join(out)
