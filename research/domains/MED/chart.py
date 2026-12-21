"""Offline ChartMimic guest. No host execution of submissions."""

import gzip
import json
import subprocess
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[4]
vm = root / "题库说明/逐题验收/linux5"
cache = root / "领域开发/MED"
guest = b"""
import os, json, resource
os.environ.update(MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MPLCONFIGDIR='/tmp/mpl')
import numpy as np, matplotlib.pyplot as plt
from PIL import Image
resource.setrlimit(resource.RLIMIT_AS,(850000000,850000000))
print('START',flush=True)
try:
 exec(compile(open('answer.py','rb').read(),'answer.py','exec'),{'__name__':'__main__'})
 assert plt.get_fignums()
 f=plt.gcf()
 f.canvas.draw()
 img=Image.fromarray(np.asarray(f.canvas.buffer_rgba())).convert('RGB').resize((64,64))
 data=[]; shape=[]
 for a in f.axes:
  shape.append([a.get_title(),a.get_xlabel(),a.get_ylabel(),len(a.patches),len(a.collections),len(a.lines)])
  for p in a.patches:
   if hasattr(p,'theta1'):data.append(p.theta2-p.theta1)
   elif hasattr(p,'get_width'):data.extend([p.get_width(),p.get_height()])
  for c in a.collections:
   data.extend(c.get_offsets().flatten().tolist())
   if c.get_array() is not None:data.extend(c.get_array().flatten().tolist())
 import base64,zlib,time
 payload=base64.b64encode(zlib.compress(json.dumps([shape,np.array(data,dtype=float).tolist(),img.tobytes().hex()],allow_nan=False).encode())).decode()
 for repeat in range(3):
  for i in range(0,len(payload),120):
   chunk=payload[i:i+120]
   print('PART %d %d %s'%(i,zlib.crc32(chunk.encode()),chunk),flush=True)
   time.sleep(.008)
 print('FINISHED',flush=True)
except BaseException:print('INVALID',flush=True)
"""


def record(name, data):
    name = name.encode() + b"\0"
    h = (
        b"070701"
        + b"".join(
            (f"{i:08x}").encode()
            for i in [
                1,
                0o100644,
                1000,
                1000,
                1,
                0,
                len(data),
                0,
                0,
                0,
                0,
                len(name),
                0,
            ]
        )
        + name
    )
    return h + b"\0" * (-len(h) % 4) + data + b"\0" * (-len(data) % 4)


def render(code):
    base = cache / "plot-base.img"
    if not base.exists():
        # Remove the entire shared reference workspace before boot.
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            out = Path(tmp) / "base"
            core = (vm / "core.gz").read_bytes()
            out.write_bytes(core + b"\0" * (-len(core) % 4))
            with (
                gzip.open(vm / "chart6.gz") as src,
                out.open("ab") as raw,
                gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=1) as dst,
            ):
                while True:
                    h = src.read(110)
                    if h[:6] != b"070701":
                        raise ValueError("cpio")
                    n = int(h[94:102], 16)
                    name = src.read(n + (-(110 + n) % 4))
                    size = int(h[54:62], 16)
                    data = src.read(size + (-size % 4))
                    if not name.startswith(b"work/"):
                        dst.write(h + name + data)
                    if name.startswith(b"TRAILER!!!"):
                        break
            out.replace(base)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        import shutil

        img = Path(tmp) / "test.img"
        shutil.copyfile(base, img)
        with img.open("ab") as f:
            f.write(
                b"\0" * (-f.tell() % 4)
                + record("work/start.py", guest)
                + record("work/answer.py", code)
                + record("TRAILER!!!", b"")
            )
        cmd = [
            vm / "qemu/qemu-system-x86_64.exe",
            "-L",
            ".",
            "-machine",
            "pc,accel=tcg",
            "-cpu",
            "max",
            "-m",
            "1152",
            "-nodefaults",
            "-no-user-config",
            "-no-reboot",
            "-display",
            "none",
            "-monitor",
            "none",
            "-serial",
            "file:" + str(img.relative_to(cache).with_suffix(".out")),
            "-nic",
            "none",
            "-kernel",
            "vmlinuz-virt",
            "-initrd",
            img.relative_to(cache),
            "-append",
            "console=ttyS0 panic=-1 quiet loglevel=3 random.trust_cpu=on",
        ]
        with (Path(tmp) / "serial").open("w+b") as log:
            for name in [
                "vmlinuz-virt",
                "qemu/share/bios-256k.bin",
                "qemu/share/linuxboot_dma.bin",
                "qemu/share/kvmvapic.bin",
            ]:
                if not (cache / Path(name).name).exists():
                    shutil.copyfile(vm / name, cache / Path(name).name)
            p = subprocess.Popen(
                cmd,
                cwd=cache,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            import time

            end = time.monotonic() + 150
            while p.poll() is None:
                if time.monotonic() > end or (
                    img.with_suffix(".out").exists()
                    and img.with_suffix(".out").stat().st_size > 1000000
                ):
                    p.kill()
                    p.wait()
                    break
                time.sleep(0.25)
            log.seek(0)
            b = (
                img.with_suffix(".out").read_bytes()[:1000000]
                if img.with_suffix(".out").exists()
                else log.read(500000)
            )
            if b"START" not in b:
                raise RuntimeError(b[-350:])
            import base64
            import zlib

            if b"INVALID" in b:
                return None
            if b"FINISHED" not in b:
                raise RuntimeError("guest timeout or interrupted")
            chunks = {}
            for line in b.splitlines():
                if not line.startswith(b"PART "):
                    continue
                try:
                    _, pos, crc, chunk = line.split()
                    if zlib.crc32(chunk) == int(crc):
                        chunks[int(pos)] = chunk
                except ValueError:
                    continue
            payload = b"".join(chunks[i] for i in sorted(chunks))
            dec = zlib.decompressobj()
            data = dec.decompress(base64.b64decode(payload, validate=True), 2000000)
            if not dec.eof:
                raise RuntimeError("incomplete chart transport")
            return json.loads(data)


if __name__ == "__main__":
    for key in sys.argv[1:]:
        code = (vm.parent / "project6/cm/customized_1800" / (key + ".py")).read_bytes()
        a = render(code)
        if not a:
            raise RuntimeError(key)
        print(key, a[0], len(a[1]), flush=True)
        (cache / (key + ".ref")).write_text(json.dumps(a))
