"""Shared allowlist for the CLI, web controller, reports and archive comparison."""
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STANDARD = {"screen": 3, "quick": 23, "pro": 30}
TOPICS = ("video", "sheets", "office", "code", "finance", "science", "design", "energy", "operations")
PROFILES = (*STANDARD, *TOPICS, "all")


def path(key):
    if key not in PROFILES:
        raise ValueError("Unknown form")
    return BASE / ("frozen.json" if key == "pro" else f"forms/{key}.json")


def read(key):
    return json.loads(path(key).read_bytes())


SPECIAL = {k: read(k) for k in (*TOPICS, "all")}
COUNTS = {**STANDARD, **{k: len(v["chosen"]) for k, v in SPECIAL.items()}}


def validate():
    bank = read("pro")["chosen"]
    full = SPECIAL["all"]["chosen"]
    if full != bank + ["video-sequence", "video-reframe"] or len(set(full)) != len(full):
        raise ValueError("Invalid full bank")
    for key in PROFILES:
        spec = read(key)
        tasks = spec["chosen"]
        if (spec.get("profile", "pro") != key or not tasks
                or len(tasks) != COUNTS[key]
                or tasks != [t for t in (bank if key in STANDARD else full) if t in tasks]):
            raise ValueError(f"Invalid form {key}")
        if key in TOPICS and len(spec["labels"]) != len(tasks):
            raise ValueError(f"Invalid task labels {key}")
    if sorted(t for k in TOPICS for t in SPECIAL[k]["chosen"]) != sorted(full):
        raise ValueError("Topics must partition the full bank")
