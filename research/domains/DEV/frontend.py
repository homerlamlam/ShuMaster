"""Resolve Linux packages from the original lockfiles into private offline cache."""
import base64
import hashlib
import io
import json
import re
import subprocess
import tarfile

if "a" not in globals():
    import adapter as a

CACHE = a.vm.SCRATCH / "frontend"
VISUAL = "SB:fix-visual-stability"
REACT = "SB:react-performance-debugging"
FONT = "https://fonts.gstatic.com/s/inter/v13/UcCO3FwrK3iLTeHuS_fvQtMwCp50KnMw2boKoduKmMEVuLyfAZ9hjp-Ek-_EeA.woff2"


def locks(key):
    for name, data in a.extras(key).items():
        if name.endswith("package-lock.json"):
            yield "app" if "/api-" not in name else "api", json.loads(data)
    if key == VISUAL:
        yield "api", json.loads((CACHE / "package-lock.json").read_bytes())


def sources(key):
    for root, lock in locks(key):
        for name, p in lock["packages"].items():
            if not name or "linux" not in p.get("os", ["linux"]) or "x64" not in p.get("cpu", ["x64"]):
                continue
            if p.get("libc") == ["glibc"] or name.endswith("x64-gnu"):
                continue
            url = p["resolved"]
            if not url.startswith("https://registry.npmjs.org/") or ".." in name or not name.startswith("node_modules/"):
                raise ValueError(url)
            yield root, name, p, CACHE / (hashlib.sha256(url.encode()).hexdigest() + ".tgz")


def check(p, blob):
    algo, digest = p["integrity"].split("-", 1)
    if base64.b64encode(hashlib.new(algo,blob).digest()).decode() != digest:
        raise ValueError(p["resolved"])


def inputs(key):
    prefix = "environment/app/" if key == VISUAL else "environment/website/"
    return {name[len(prefix):]: data for name,data in a.extras(key).items() if name.startswith(prefix)}


def oracle(key):
    data = a.extras(key)["oracle/solve.sh"].decode()
    return {n: code.encode() for n,code in re.findall(r"^cat > (?:/app/)?(\S+) << 'EOF'\n(.*?)^EOF$",data,re.M|re.S)}


def layer(key):
    files = {}
    for root, name, p, path in sources(key):
        data = path.read_bytes()
        check(p, data)
        with tarfile.open(fileobj=io.BytesIO(data)) as arc:
            for member in arc:
                if member.isfile():
                    tail = member.name.partition("/")[2]
                    dest = f"work/{root}/{name}/{tail}"
                    files[dest] = (arc.extractfile(member).read(), 0o100000 | (member.mode & 0o755))
    for n,b in a.extras(key).items():
        if n.startswith("environment/api-") and not n.endswith("Dockerfile"):
            files["work/api/"+n.split("/",2)[2]] = b
    if key == VISUAL:
        files["work/app/public/fonts/custom.woff2"] = (CACHE/"custom.woff2").read_bytes()
    return files


if __name__ == "__main__":
    import requests
    CACHE.mkdir(exist_ok=True,parents=True)
    (CACHE/"package.json").write_bytes(a.extras(VISUAL)["environment/api-server/package.json"])
    if not (CACHE/"package-lock.json").exists():
        subprocess.run(["npm.cmd","install","--package-lock-only","--ignore-scripts","--no-fund","--no-audit",
                        "--registry=https://registry.npmjs.org","--cache",str(CACHE/"npm")],cwd=CACHE,check=True)
    session = requests.Session()
    for key in [VISUAL, REACT]:
        print(key, len(inputs(key)), len(oracle(key)), flush=True)
        for _,_,p,path in sources(key):
            if not path.exists():
                response = session.get(p["resolved"],timeout=50)
                response.raise_for_status()
                check(p,response.content)
                path.write_bytes(response.content)
            check(p,path.read_bytes())
        print("verified",key,flush=True)
    response = session.get("https://cdn.jsdelivr.net/npm/@fontsource/inter@5.0.16/files/inter-latin-400-normal.woff2",timeout=30)
    response.raise_for_status()
    if hashlib.sha256(response.content).hexdigest() != "2301bb030a2bcaa9c763cc4771bd717aac16709c29eaba00673fcbe7cdf99a59":
        raise ValueError("font changed")
    (CACHE/"custom.woff2").write_bytes(response.content)
