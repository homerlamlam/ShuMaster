"""Public task cards and local paper snapshots. No client or model calls."""

import hashlib
import json
import math
import re
from pathlib import Path

if __package__:
    from .local_io import exclusive, write_json
else:
    from local_io import exclusive, write_json

BASE = Path(__file__).resolve().parents[1]
STORE = BASE / "runs" / ".papers"
ITEMS = json.loads((BASE / "method/questions.json").read_bytes())


def question(key, *, detail=False):
    if key not in ITEMS:
        raise ValueError("Unknown public task: " + str(key))
    row = dict(id=key, card=f"cards/{key}.md", **ITEMS[key])
    if detail:
        text = (BASE / row["card"]).read_text("utf8").split("---", 2)[2]
        row["prompt"] = re.sub(r"<!-- Upstream: [^\n]*-->\s*$", "", text).strip()
    return row


def search(domain, query):
    """Candidate retrieval only. The user's Agent decides actual relevance."""
    words = set(re.split(r"[\s,，、]+", query.casefold())) - {""}
    matches = []
    for key, item in ITEMS.items():
        if domain and domain != item["domain"]:
            continue
        tokens = [key, item["title"], item["topic"], *item["tags"], item["summary"]]
        tokens.extend((item["source"]["name"], item["source"]["ref"]))
        text = " ".join(tokens).casefold()
        score = sum(word in text for word in words)
        if not words or score:
            matches.append((score, key))
    return [question(key) for _, key in sorted(matches, key=lambda x: -x[0])]


def checked(keys):
    if (
        not isinstance(keys, list)
        or not keys
        or len(keys) > len(ITEMS)
        or not all(isinstance(k, str) and k in ITEMS for k in keys)
        or len(set(keys)) != len(keys)
    ):
        raise ValueError("Choose distinct public task IDs from doctor.py questions")
    return keys


def tiers(keys):
    """Keep the Agent's relevance order. One representative per specialty."""
    representatives = {}
    for key in checked(keys):
        representatives.setdefault(ITEMS[key]["topic"], key)
    core = list(representatives.values())
    light = core[: min(5, math.ceil(math.sqrt(len(core))))]
    medium = core if len(core) > 1 else keys[: math.ceil(math.sqrt(len(keys)))]
    return dict(light=light, medium=medium, full=keys)


def is_local(profile):
    return isinstance(profile, str) and bool(
        re.fullmatch(r"(saved|draft)-[a-f0-9]{24}", profile)
    )


def path(profile):
    if not is_local(profile):
        raise ValueError("Invalid paper identifier")
    target = STORE / (profile + ".json")
    if target.resolve() != target.absolute():
        raise ValueError("Invalid local paper path")
    return target


def _digest(data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()


def _snapshot(keys, title, saved):
    checked(keys)
    if (
        not isinstance(title, str)
        or not title.strip()
        or len(title) > 48
        or not title.isprintable()
        or any(c in title for c in "<>")
    ):
        raise ValueError("Use a plain paper title of 1 to 48 characters")
    # Works in sparse checkouts too. Bind the exact cards, inputs and verifiers.
    manifest = json.loads((BASE / "manifest.json").read_bytes())
    selected = set(keys)
    assets = {
        k: v
        for k, v in manifest.items()
        if (k.startswith("source/") and k.split("/")[1] in selected)
        or (k.startswith("cards/") and k[6:-3] in selected)
    }
    data = dict(
        schema=1,
        title=title.strip(),
        chosen=keys,
        labels=[ITEMS[t]["title"] for t in keys],
        origins=[ITEMS[t]["source"] for t in keys],
        revision=_digest(assets),
    )
    prefix = "saved-" if saved else "draft-"
    return dict(profile=prefix + _digest(data)[:24], **data)


def load(profile):
    target = path(profile)
    if not target.is_file() or target.stat().st_size > 512 * 1024:
        raise ValueError("Missing or invalid local paper: " + profile)
    spec = json.loads(target.read_bytes())
    if not isinstance(spec, dict):
        raise ValueError("Invalid local paper")
    expected = _snapshot(
        spec.get("chosen"), spec.get("title"), profile.startswith("saved-")
    )
    if expected["profile"] != profile or expected != spec:
        raise ValueError(
            "Paper or task revision changed. Review before creating a new paper."
        )
    return expected


def store(keys, title, *, saved):
    spec = _snapshot(keys, title, saved)
    target = path(spec["profile"])
    with exclusive(target.with_suffix(".lock")):
        if not target.exists():
            write_json(target, spec)
        return load(spec["profile"])


def saved():
    if STORE.resolve() != STORE.absolute():
        raise ValueError("Invalid local paper directory")
    for target in sorted(STORE.glob("saved-*.json")):
        if not is_local(target.stem):
            continue
        try:
            spec = load(target.stem)
        except (ValueError, OSError) as e:
            yield dict(profile=target.stem, error=str(e))
        else:
            yield dict(
                profile=target.stem, title=spec["title"], count=len(spec["chosen"])
            )
