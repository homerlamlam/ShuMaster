"""Shared allowlist for the CLI, web controller, reports and archive comparison."""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STANDARD = {"screen": 3, "quick": 23, "pro": 30}
VIDEO = {"video-screen": 3, "video-quick": 10, "video-pro": 20, "video-all": 35}
TOPICS = ("video-all", "sheets", "office", "code", "finance", "science", "design", "energy", "operations")
FIELD_TASKS = json.loads((BASE / "method/field_tasks.json").read_bytes())
PROFILES = (*STANDARD, *VIDEO, *TOPICS[1:], "all")


def path(key):
    if key not in PROFILES:
        raise ValueError("Unknown form")
    return BASE / ("frozen.json" if key == "pro" else f"forms/{key}.json")


def read(key):
    return json.loads(path(key).read_bytes())


SPECIAL = {k: read(k) for k in PROFILES if k not in STANDARD}
COUNTS = {**STANDARD, **{k: len(v["chosen"]) for k, v in SPECIAL.items()}}


def validate():
    # Verify all cross-paper relationships against the same fresh selections.
    forms = {key: read(key) for key in PROFILES}
    bank = forms["pro"]["chosen"]
    full = forms["all"]["chosen"]
    video = forms["video-all"]
    screen = forms["screen"]["chosen"]
    if screen != [t for t in forms["quick"]["chosen"] if t in screen]:
        raise ValueError("Screen must be an ordered subset of quick")
    if (len(full) != 64 or full[:30] != bank or len(set(full)) != len(full)
            or video["chosen"] != [t for t in full if t.startswith("video-") or t in FIELD_TASKS]):
        raise ValueError("Invalid video bank")
    labels = dict(zip(video["chosen"], video["labels"], strict=True))
    if (len(FIELD_TASKS) != 5 or not FIELD_TASKS.items() <= labels.items()
            or not FIELD_TASKS.keys() <= set(forms["video-quick"]["chosen"])):
        raise ValueError("Incomplete field tasks")
    previous = set()
    for key, count in VIDEO.items():
        spec = forms[key]
        tasks = spec["chosen"]
        if (len(tasks) != count or not previous < set(tasks)
                or not set(tasks) <= labels.keys()
                or spec["labels"] != [labels[t] for t in tasks]):
            raise ValueError("Invalid video tier " + key)
        previous = set(tasks)
    if full != bank + video["chosen"][1:]:
        raise ValueError("Invalid full bank")
    for key, spec in forms.items():
        tasks = spec["chosen"]
        if (spec.get("profile", "pro") != key or not tasks
                or len(tasks) != COUNTS[key]
                or tasks != [t for t in (bank if key in STANDARD else full) if t in tasks]):
            raise ValueError(f"Invalid form {key}")
        if key in TOPICS and len(spec["labels"]) != len(tasks):
            raise ValueError(f"Invalid task labels {key}")
    if sorted(t for k in TOPICS for t in forms[k]["chosen"]) != sorted(full):
        raise ValueError("Topics must partition the full bank")
