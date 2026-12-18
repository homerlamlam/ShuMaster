"""Read only the public task cards. Never run upstream code in the user's workspace."""

import concurrent.futures
import hashlib
import json
import re
import time
import urllib.request
from pathlib import Path

TAG = "b63b7b2850226b6aa4fb5929a8c1ac7bc4d9a6af"
REPO = "https://raw.githubusercontent.com/benchflow-ai/skillsbench/"


def fetch(url, dest):
    if not dest.exists():
        for i in range(4):
            try:
                with urllib.request.urlopen(url, timeout=25) as res:
                    raw = res.read(2000000)
                if not raw or len(raw) >= 2000000:
                    raise ValueError("invalid card")
                dest.with_suffix(".part").write_bytes(raw)
                dest.with_suffix(".part").replace(dest)
                break
            except OSError:
                if i == 3:
                    raise
                time.sleep(2**i)
    return dest.read_text("utf-8-sig")


def bank(root):
    root.mkdir(parents=True, exist_ok=True)
    registry = json.loads(fetch(REPO + TAG + "/registry.json", root / "registry.json"))
    tasks = next(v for v in registry if v["version"] == "1.1")["tasks"]

    def card(t):
        name, rev = t["name"], t["git_commit_id"]
        if not re.fullmatch("[a-z0-9-]+", name) or not re.fullmatch(
            "[0-9a-f]{40}", rev
        ):
            raise ValueError(name)
        url = f"{REPO}{rev}/tasks/{name}/task.md"
        s = fetch(url, root / (name + ".md"))
        parts = s.split("---", 2)
        if len(parts) < 3:
            raise ValueError(name)
        return dict(
            id=name,
            revision=rev,
            url=url,
            sha256=hashlib.sha256(s.encode()).hexdigest(),
            tags=re.findall(r"^  - ([^\n]+)", parts[1].split("verifier:")[0], re.M),
            brief=parts[2].strip()[:1200],
        )

    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        cards = list(pool.map(card, tasks))
    if len({c["id"] for c in cards}) != len(tasks):
        raise ValueError("Duplicate IDs")
    return cards


if __name__ == "__main__":
    import sys

    root = Path(sys.argv[1])
    cards = bank(root)
    (root / "cards.json").write_text(
        json.dumps(cards, ensure_ascii=False), encoding="utf8"
    )
    print(len(cards))
