#!/usr/bin/env python3
"""Build the power-cut guest's initramfs from the host (Ubuntu) system.

Contents: busybox (static), the host's Python with its stdlib and the
shared libraries it needs, the f2fs module and its dependencies for the
given kernel (decompressed), and this repo's core/ plus guest.py.

    python3 tools/powercut/build_initramfs.py --kernel-version 6.8.0-155-generic \\
        --python /usr/bin/python3.12 --out /tmp/powercut-initrd.cpio

Needs: busybox-static, zstd, and linux-modules-extra-<kernel> for f2fs.
"""

import argparse
import glob
import os
import re
import shutil
import stat
import subprocess
import sys
import sysconfig
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SKIP_STDLIB = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3",
               "pydoc_data", "site-packages", "dist-packages", "config-3"}

INIT = """#!/bin/busybox sh
/bin/busybox --install -s /bin
mkdir -p /proc /sys /dev /tmp /mnt
mount -t proc proc /proc
mount -t sysfs sys /sys
mount -t devtmpfs dev /dev
for m in $(cat /modules.order); do insmod "/lib/modules/$m" || echo "PCWARN insmod $m failed"; done
export PYTHONHOME=/usr PYTHONDONTWRITEBYTECODE=1 PATH=/bin:/usr/bin
/usr/bin/python3 /work/guest.py
sync
poweroff -f
"""


def ldd(path):
    out = subprocess.run(["ldd", path], capture_output=True, text=True).stdout
    libs = []
    for line in out.splitlines():
        match = re.search(r"(/\S+)\s+\(0x", line)
        if match:
            libs.append(match.group(1))
    return libs


def copy(src, root, dest=None):
    dest = os.path.join(root, (dest or src).lstrip("/"))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copy2(src, dest, follow_symlinks=True)
    return dest


def module_index(moddir):
    index = {}
    for path in glob.glob(os.path.join(moddir, "kernel", "**", "*.ko*"), recursive=True):
        name = os.path.basename(path).split(".ko")[0].replace("-", "_")
        index[name] = path
    return index


def module_deps(path):
    out = subprocess.run(["modinfo", "-F", "depends", path], capture_output=True, text=True)
    return [d.replace("-", "_") for d in out.stdout.strip().split(",") if d]


def add_modules(root, kver, names):
    moddir = f"/lib/modules/{kver}"
    index = module_index(moddir)
    order, seen = [], set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        path = index.get(name)
        if path is None:
            return  # built in
        for dep in module_deps(path):
            visit(dep)
        dest = os.path.join(root, "lib", "modules", name + ".ko")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if path.endswith(".zst"):
            subprocess.run(["zstd", "-q", "-d", "-f", path, "-o", dest], check=True)
        elif path.endswith(".xz"):
            subprocess.run(["sh", "-c", f"xz -dc '{path}' > '{dest}'"], check=True)
        else:
            shutil.copy2(path, dest)
        order.append(name + ".ko")

    builtin = set()
    try:
        with open(os.path.join(moddir, "modules.builtin")) as fh:
            builtin = {os.path.basename(l.strip()).split(".ko")[0].replace("-", "_")
                       for l in fh if l.strip()}
    except OSError:
        pass
    for name in names:
        if name not in index:
            if name in builtin:
                continue
            sys.exit(f"module {name} not found for {kver}: install linux-modules-extra-{kver}")
        visit(name)
    with open(os.path.join(root, "modules.order"), "w") as fh:
        fh.write("\n".join(order) + "\n")
    return order


def add_python(root, python):
    real = os.path.realpath(python)
    copy(real, root, "/usr/bin/python3")
    for lib in ldd(real):
        copy(lib, root)
    out = subprocess.run([python, "-c", "import sysconfig,json;print(json.dumps("
                          "[sysconfig.get_path('stdlib'), sysconfig.get_path('platstdlib')]))"],
                         capture_output=True, text=True, check=True).stdout
    import json
    stdlib, platstdlib = json.loads(out)
    for base in {stdlib, platstdlib}:
        for dirpath, dirnames, filenames in os.walk(base):
            rel = os.path.relpath(dirpath, base)
            top = rel.split(os.sep)[0]
            if top in SKIP_STDLIB or top.startswith("config-") or "__pycache__" in rel:
                dirnames[:] = []
                continue
            for name in filenames:
                src = os.path.join(dirpath, name)
                if name.endswith((".py", ".so")):
                    dest = copy(src, root, os.path.join(stdlib, rel, name))
                    if name.endswith(".so"):
                        for lib in ldd(src):
                            copy(lib, root)


def write_cpio(root, out):
    """newc cpio of ``root``, no external cpio needed."""
    ino = [1]

    def header(name, mode, size, nlink=1, devmajor=0, devminor=0):
        fields = [ino[0], mode, 0, 0, nlink, 0, size, 0, 0, devmajor, devminor,
                  len(name) + 1, 0]
        ino[0] += 1
        return b"070701" + b"".join(b"%08X" % f for f in fields) + name.encode() + b"\0"

    def pad(fh):
        fh.write(b"\0" * ((4 - fh.tell() % 4) % 4))

    with open(out, "wb") as fh:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort()
            rel_dir = os.path.relpath(dirpath, root)
            entries = [] if rel_dir == "." else [rel_dir]
            entries += [os.path.normpath(os.path.join(rel_dir, f)) for f in sorted(filenames)]
            for rel in entries:
                full = os.path.join(root, rel)
                st = os.lstat(full)
                if stat.S_ISLNK(st.st_mode):
                    data = os.readlink(full).encode()
                elif stat.S_ISREG(st.st_mode):
                    with open(full, "rb") as src:
                        data = src.read()
                else:
                    data = b""
                fh.write(header(rel, st.st_mode, len(data)))
                pad(fh)
                fh.write(data)
                pad(fh)
        fh.write(header("TRAILER!!!", 0, 0))
        pad(fh)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--kernel-version", required=True)
    parser.add_argument("--python", default="/usr/bin/python3")
    # f2fs asks the crypto API for "crc32" at mount time, so crc32_generic is
    # needed though modinfo does not list it.
    parser.add_argument("--modules", default="crc32_generic,f2fs")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    root = tempfile.mkdtemp(prefix="powercut-initrd-")
    try:
        copy(shutil.which("busybox") or "/bin/busybox", root, "/bin/busybox")
        init = os.path.join(root, "init")
        with open(init, "w") as fh:
            fh.write(INIT)
        os.chmod(init, 0o755)
        add_modules(root, args.kernel_version, args.modules.split(","))
        add_python(root, args.python)
        shutil.copytree(os.path.join(ROOT, "core"), os.path.join(root, "work", "core"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        copy(os.path.join(HERE, "guest.py"), root, "/work/guest.py")
        for d in ("proc", "sys", "dev", "tmp", "mnt"):
            os.makedirs(os.path.join(root, d), exist_ok=True)
        write_cpio(root, args.out)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{args.out}: {os.path.getsize(args.out) // (1024 * 1024)} MiB")


if __name__ == "__main__":
    main()
