"""Optional one-time download of pinned compilers and Debian source, never during grading."""
import base64
import hashlib
import re
import tarfile
import zlib
import vm

CACHE = vm.SCRATCH / "deps"
DEBIAN = "https://deb.debian.org/debian/pool/main/p/pmars/"
MAIN = "https://dl-cdn.alpinelinux.org/alpine/v3.22/main/x86_64/"


def download(url):
    import requests
    path = CACHE / url.split("/")[-1]
    if not path.exists():
        response = requests.get(url, timeout=90)
        response.raise_for_status()
        path.write_bytes(response.content)
    return path


def packages():
    with tarfile.open(vm.BASE / "APKINDEX.tar.gz", ignore_zeros=True) as archive:
        data = archive.extractfile("APKINDEX").read().decode()
    for block in data.split("\n\n"):
        x = dict(row.split(":", 1) for row in block.splitlines() if ":" in row)
        if x.get("P") in ("g++", "libstdc++-dev", "rust", "llvm20-libs", "scudo-malloc", "ncurses-dev") or "so:libscudo.so=" in x.get("p", "") or "so:libLLVM.so.20.1=" in x.get("p", ""):
            yield x


def check(path, x):
    data = path.read_bytes()
    a = zlib.decompressobj(31)
    a.decompress(data)
    ctrl = a.unused_data
    b = zlib.decompressobj(31)
    info = b.decompress(ctrl)
    payload = b.unused_data
    if (base64.b64encode(hashlib.sha1(ctrl[:-len(payload)]).digest()).decode() != x["C"][2:]
            or hashlib.sha256(payload).hexdigest().encode() not in info):
        raise RuntimeError(path)


if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    dsc = download(DEBIAN + "pmars_0.9.5-1.dsc")
    for digest, name in re.findall(r"^ ([a-f0-9]{64}) \d+ (pmars_[\w.-]+)$", dsc.read_text(), re.M):
        path = download(DEBIAN + name)
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise RuntimeError(path)
        print(name, digest, flush=True)
    for x in packages():
        name = x["P"] + "-" + x["V"] + ".apk"
        print(name, flush=True)
        try:
            check(download(MAIN + name), x)
        except Exception as exc:
            print(exc, flush=True)
