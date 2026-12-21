"""Inventory the exact read-only sources, transient guest overlays and offline inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import build
import adapter as a

LOCK = a.HERE / "environment.json"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def inventory():
    base, data, local = a.vm.BASE, a.DATA, a.vm.SCRATCH
    paths = {base / f for f in ("core.gz","vmlinuz-virt","qemu/qemu-system-x86_64.exe",
                              "qemu/share/bios-256k.bin","qemu/share/linuxboot_dma.bin",
                              "qemu/share/kvmvapic.bin","APKINDEX.tar.gz","community.tar.gz")}
    paths.update([data/"rows.json",data/"extras.json",data/"mirror.txt"])
    paths.update((data.parent/"专项题库初版/分领域/软件工程").glob("DEV-*.csv"))
    mirror = (data/"mirror.txt").read_text().strip()
    paths.add(data/"raw"/(hashlib.sha256(mirror.encode()).hexdigest()[:24]+".bin"))
    paths.update((base/"sw").glob("*.whl"))
    paths.update([local/"frontend/package-lock.json",local/"frontend/custom.woff2"])
    paths.update(p for p in (local/"deps").iterdir() if p.name.startswith("pmars_") or
                 p.name in ("test.jsonl","d3.min.js") or p.suffix in (".whl",".apk"))
    names = """py3-pytest py3-numpy-tests py3-markupsafe py3-soupsieve py3-yaml yaml py3-pip
        py3-setuptools py3-click py3-packaging gcc binutils musl-dev gmp isl26 mpc1 mpfr4 jansson
        libgcc libstdc++ zstd-libs libatomic libgomp libxml2 libffi xz-libs make libncursesw
        libcurl libpsl libidn2 libunistring brotli-libs c-ares nghttp2-libs py3-httpx py3-httpcore
        py3-h11 py3-anyio py3-sniffio py3-certifi py3-idna py3-requests py3-charset-normalizer py3-urllib3"""
    for name in set(names.split()+a.NUM):
        paths.update(base.glob(name+"-[0-9]*.apk"))
    for name in json.loads((a.HERE/"browser.json").read_bytes()):
        if (base/name).exists():
            paths.add(base/name)
    for task in build.rows():
        key = task["source_id"]
        if key.startswith("SK:"):
            paths.add(data/"project6"/(task["base_commit"]+".tar.gz"))
            urls = [a.catalog()[key]["判分入口"]]
        elif key.startswith("SW:"):
            paths.add(base/"sw"/(key[3:]+".tar.gz"))
            urls = []
        elif key.startswith(("TB:","SB:")):
            urls = json.loads((data/"extras.json").read_bytes())[key]
        else:
            urls = []
        paths.update(data/"raw"/(hashlib.sha256(url.encode()).hexdigest()[:24]+".bin") for url in urls)
    return {p.relative_to(a.vm.ROOT).as_posix():digest(p) for p in sorted(paths)}


def fetch():
    from fetch import download, MAIN
    directory = a.vm.SCRATCH / "deps"
    directory.mkdir(parents=True,exist_ok=True)
    download(MAIN+"curl-8.14.1-r4.apk")
    download("https://huggingface.co/datasets/xlangai/DS-1000/resolve/5971d92ccc491efd513c72e5f80e1e97a07a269b/test.jsonl")
    for script in ("fetch.py","browser_deps.py","frontend.py"):
        subprocess.run([sys.executable,"-B","-X","utf8",str(a.HERE/script)],check=True)
    subprocess.run([sys.executable,"-B","-m","pip","download","--no-cache-dir","--disable-pip-version-check",
                    "--no-deps","--only-binary=:all:","docutils==0.20.1","jinja2==3.1.6","setuptools==80.9.0",
                    "wheel==0.45.1","pytest-asyncio==0.24.0","pytest-playwright==0.6.2",
                    "pytest-base-url==2.1.0","python-slugify==8.0.4","text-unidecode==1.3"],cwd=directory,check=True)


def verify():
    expected = json.loads(LOCK.read_bytes())
    for name,checksum in expected.items():
        if digest(a.vm.ROOT/name) != checksum:
            raise RuntimeError("Changed file: "+name)
    front = a.frontend()
    for key in (front.REACT,front.VISUAL):
        for _,_,p,path in front.sources(key):
            front.check(p,path.read_bytes())
    print("OK",len(expected),"pinned inputs plus both npm package trees")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        fetch()
    if args.record:
        LOCK.write_text(json.dumps(inventory(),ensure_ascii=False,indent=2)+"\n", encoding="utf8", newline="\n")
    verify()
