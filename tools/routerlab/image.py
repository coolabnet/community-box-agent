"""Pinned OpenWrt x86-64 image for the virtual router fixture (plan item C3).

The fixture boots the same squashfs + overlay layout a real router uses, so
`uci` apply/rollback, rpcd and the overlay behave like they do on hardware.
Bump VERSION and SHA256 together, from the release's sha256sums file.
"""

import gzip
import hashlib
import os
import shutil
import sys
import urllib.request

VERSION = "25.12.6"
FILE = f"openwrt-{VERSION}-x86-64-generic-squashfs-combined.img.gz"
URL = f"https://downloads.openwrt.org/releases/{VERSION}/targets/x86/64/{FILE}"
SHA256 = "56cf27d6f76aa582eea4c5ea18bc5f76065df48e87bf3d84e1dec82ab7f7ead4"


def parse_sha256sums(text):
    """Parse an OpenWrt sha256sums file into {file name: sha256}."""
    sums = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and len(parts[0]) == 64:
            sums[parts[1].lstrip("*")] = parts[0].lower()
    return sums


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch(cache_dir):
    """Return the path of the unpacked raw image, downloading it if needed.

    The download is checked against the pinned SHA256 before it is used."""
    os.makedirs(cache_dir, exist_ok=True)
    packed = os.path.join(cache_dir, FILE)
    raw = os.path.join(cache_dir, FILE[:-len(".gz")])
    if not os.path.exists(packed) or sha256_of(packed) != SHA256:
        tmp = packed + ".part"
        print(f"downloading {URL}", flush=True)
        with urllib.request.urlopen(URL, timeout=120) as resp, open(tmp, "wb") as out:
            shutil.copyfileobj(resp, out)
        got = sha256_of(tmp)
        if got != SHA256:
            os.unlink(tmp)
            sys.exit(f"{FILE}: sha256 {got} does not match the pinned {SHA256}")
        os.replace(tmp, packed)
        if os.path.exists(raw):
            os.unlink(raw)
    if not os.path.exists(raw):
        tmp = raw + ".part"
        with gzip.open(packed) as src, open(tmp, "wb") as out:
            shutil.copyfileobj(src, out)
        os.replace(tmp, raw)
    return raw
