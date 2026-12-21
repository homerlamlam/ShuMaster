"""Read-only Alpine base plus a disposable newc archive."""
import gzip
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("SHU_DEV_ROOT", HERE.parents[3]))
DATA = ROOT / "题库说明/逐题验收"
BASE = DATA / "linux5"
SCRATCH = ROOT / "领域开发/DEV"


def packages(names):
    for name in names:
        paths = list(BASE.glob(name + "-[0-9]*.apk")) or list((SCRATCH / "deps").glob(name + "-[0-9]*.apk"))
        path, = paths
        with tarfile.open(path, ignore_zeros=True) as arc:
            for e in arc:
                if not e.name.startswith(("usr/lib/", "usr/bin/", "lib/", "usr/include/", "usr/libexec/")) or "/tests/" in e.name:
                    continue
                if e.name.endswith(("/lto1", "/lto-dump")):
                    continue
                if e.isfile():
                    yield e.name, (arc.extractfile(e).read(), 0o100000 | (e.mode & 0o777))
                elif e.issym():
                    yield e.name, (e.linkname.encode(), 0o120777)
                elif e.islnk():
                    yield e.name, (("/" + e.linkname).encode(), 0o120777)


def write_layer(files, stream):
    entries = {}
    for name, value in files.items():
        parts = name.strip("/").split("/")
        if set(parts) & {"", ".", ".."} or "\0" in name:
            raise ValueError(name)
        for i in range(1, len(parts)):
            entries.setdefault("/".join(parts[:i]), (b"", 0o40755))
        entries["/".join(parts)] = value if isinstance(value, tuple) else (value, 0o100644)
    entries["TRAILER!!!"] = b"", 0
    for i, (name, (content, mode)) in enumerate(entries.items(), 1):
        key = name.encode() + b"\0"
        fields = (i, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(key), 0)
        stream.write(b"070701" + b"".join(b"%08x" % n for n in fields) + key)
        stream.write(b"\0" * (-(110 + len(key)) % 4))
        stream.write(content)
        stream.write(b"\0" * (-len(content) % 4))


def run(files, settings):
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if settings.get("browser"):
        browser_layer(files)
    if settings.get("nextjs"):
        files["work/next_check.py"] = (HERE / "next_check.py").read_bytes()
        if settings["nextjs"].endswith("stability"):
            files.update(packages("curl libcurl libpsl libidn2 libunistring brotli-libs c-ares nghttp2-libs zstd-libs".split()))
        else:
            files.update(packages("py3-httpx py3-httpcore py3-h11 py3-anyio py3-sniffio py3-certifi py3-idna py3-requests py3-charset-normalizer py3-urllib3".split()))
            for glob in ("pytest_*.whl","python_slugify*.whl","text_unidecode*.whl"):
                for path in (SCRATCH/"deps").glob(glob):
                    with zipfile.ZipFile(path) as wheel:
                        for n in wheel.namelist():
                            if not n.endswith("/"):
                                files["usr/lib/python3.12/site-packages/" + n] = wheel.read(n)
    if settings.get("compiler"):
        libs = "gcc binutils musl-dev gmp isl26 mpc1 mpfr4 jansson libgcc libstdc++ zstd-libs libatomic libgomp"
        if settings["compiler"] == "rust":
            libs += " rust g++ libstdc++-dev llvm20-libs scudo-malloc libxml2 libffi xz-libs"
        else:
            libs += " make ncurses-dev libncursesw"
            files["usr/bin/ldd"] = (b"/lib/ld-musl-x86_64.so.1", 0o120777)
            files["usr/local/bin/pmars"] = (b"/app/pmars-0.9.5/src/pmars", 0o120777)
        files.update(packages(libs.split()))
    files.update({"work/start.py": (HERE / "guest.py").read_bytes(),
                  "work/config": json.dumps(settings).encode(),
                  "app": (b"/work/app", 0o120777),
                  "workspace": (b"/work/workspace", 0o120777),
                  "usr/bin/python": (b"python3", 0o120777)})
    with tempfile.TemporaryDirectory(dir=SCRATCH) as tmp:
        disk = Path(tmp) / "job.img"
        with disk.open("wb") as output:
            output.write((BASE / "core.gz").read_bytes())
            output.write(b"\0" * (-output.tell() % 4))
            with gzip.GzipFile(fileobj=output, mode="wb", compresslevel=1) as stream:
                write_layer(files, stream)
        files.clear()
        for name in ("bios-256k.bin", "linuxboot_dma.bin", "linuxboot.bin", "kvmvapic.bin"):
            source = BASE / "qemu/share" / name
            if source.exists():
                (Path(tmp) / name).write_bytes(source.read_bytes())
        (Path(tmp) / "kernel").write_bytes((BASE / "vmlinuz-virt").read_bytes())
        args = [BASE / "qemu/qemu-system-x86_64.exe", "-L", ".",
                "-machine", "pc,accel=tcg", "-icount", "shift=1,sleep=off",
                "-cpu", "max", "-smp", "1", "-m", "2048" if settings.get("compiler") == "rust" or settings.get("browser") else "1024",
                "-nodefaults", "-no-user-config", "-no-reboot", "-display", "none",
                "-monitor", "none", "-serial", "stdio", "-nic", "none",
                "-kernel", "kernel", "-initrd", "job.img",
                "-append", "console=ttyS0 panic=-1 quiet loglevel=3 random.trust_cpu=on"]
        if not settings.get("clock"):
            del args[5:7]
        elif not settings.get("browser"):
            args[6] = "shift=0,sleep=off"
        if settings.get("nextjs"):
            args[args.index("-m")+1] = "3072"
        proc = subprocess.run(args, cwd=tmp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=3600 if settings.get("browser") else 900,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        out = proc.stdout.decode(errors="replace").replace("\r", "")
        results = [line[9:] for line in out.splitlines() if line.startswith("DEV_DONE ")]
        if proc.returncode or "DONE-0" not in out or len(results) != 1:
            raise RuntimeError(out[-1400:])
        return json.loads(results[0])


def browser_layer(files):
    """Offline Playwright driver with the Alpine build of Chromium."""
    deps = SCRATCH / "deps"
    inventory = json.loads((HERE / "browser.json").read_bytes())
    for name, checksum in inventory.items():
        path = BASE / name if (BASE / name).exists() else deps / name
        import hashlib
        if hashlib.sha256(path.read_bytes()).hexdigest() != checksum:
            raise ValueError(name)
        if name.endswith(".apk"):
            with tarfile.open(path, ignore_zeros=True) as arc:
                for item in arc:
                    n = item.name
                    if not n.startswith(("usr/bin/node", "usr/lib/", "lib/", "etc/fonts/", "usr/share/fonts/", "usr/share/icu/")):
                        continue
                    if item.isfile():
                        files[n] = (arc.extractfile(item).read(), 0o100000 | (item.mode & 0o777))
                    elif item.issym():
                        files[n] = (item.linkname.encode(), 0o120777)
                    elif item.islnk():
                        files[n] = (("/"+item.linkname).encode(), 0o120777)
        if name.endswith(".whl"):
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    if n.startswith("playwright/") and not n.endswith(("/", "driver/node")):
                        files["usr/lib/python3.12/site-packages/" + n] = z.read(n)
    files["etc/hosts"] = b"127.0.0.1 localhost\n"
    files["work/logs/verifier"] = (b"", 0o40755)
    files["init"] = (b"""#!/bin/busybox.static sh
export PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME=/work PYTHONDONTWRITEBYTECODE=1 PYTHONUTF8=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
export PLAYWRIGHT_NODEJS_PATH=/usr/bin/node
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
mkdir /dev/shm
mount -t tmpfs tmpfs /dev/shm
/bin/busybox.static ifconfig lo up
chown -R 1000:1000 /work
cd /work
/bin/busybox.static su guest -s /bin/sh -c 'python3 -B /work/start.py'
echo DONE-$?
/bin/busybox.static poweroff -f
""", 0o100755)
