"""Fetch only the isolated Linux D3 verifier's runtime. No host installs."""
import json
import tarfile
from fetch import CACHE, download, check
import vm


def resolve():
    pkgs, providers = {}, {}
    for file, channel in [("APKINDEX.tar.gz", "main"), ("community.tar.gz", "community")]:
        with tarfile.open(vm.BASE / file, ignore_zeros=True) as arc:
            data = arc.extractfile("APKINDEX").read().decode()
        for block in data.split("\n\n"):
            x = dict(s.split(":", 1) for s in block.splitlines() if ":" in s)
            if not x.get("P"):
                continue
            x["channel"] = channel
            pkgs[x["P"]] = x
            for item in x.get("p", "").split():
                providers[item.split("=")[0]] = x["P"]
    todo = "chromium nodejs py3-greenlet py3-pyee py3-typing-extensions font-opensans fontconfig icu-data-full".split()
    seen = set()
    while todo:
        name = todo.pop()
        if name in seen or name in {"musl", "python3", "busybox", "musl-utils"}:
            continue
        seen.add(name)
        x = pkgs[name]
        for dep in x.get("D","").split():
            if dep.startswith("so:"):
                todo.append(providers[dep.split("=")[0]])
        yield x


def location(x):
    name = x["P"] + "-" + x["V"] + ".apk"
    for directory in [vm.BASE, CACHE]:
        if (directory / name).exists():
            return directory / name
    return download("https://dl-cdn.alpinelinux.org/alpine/v3.22/" + x["channel"] + "/x86_64/" + name)


if __name__ == "__main__":
    entries = list(resolve())
    print(len(entries), sum(int(x["S"]) for x in entries), flush=True)
    for x in entries:
        try:
            path = location(x)
            check(path, x)
        except Exception as exc:
            print(x["P"], exc, flush=True)
    download("https://cdn.jsdelivr.net/npm/d3@6.7.0/dist/d3.min.js")
    data = json.loads(download("https://pypi.org/pypi/playwright/1.56.0/json").read_bytes())
    wheel = next(item for item in data["urls"] if "manylinux1_x86_64" in item["filename"])
    import hashlib
    if hashlib.sha256(download(wheel["url"]).read_bytes()).hexdigest() != wheel["digests"]["sha256"]:
        raise RuntimeError("Playwright hash mismatch")
