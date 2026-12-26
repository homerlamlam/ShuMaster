"""Shared paper allowlist, titles, estimates, and dependency contracts for CLI and offline reports."""
import json
if __package__:
    from . import domain_bridge
    from .public_forms import PUBLIC_DOMAINS
else:
    import domain_bridge
    from public_forms import PUBLIC_DOMAINS
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
STANDARD = {"screen": 3, "quick": 23, "pro": 30}
STANDARD_TITLES = {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}
VIDEO = {"video-screen": 3, "video-quick": 10, "video-pro": 20, "video-all": 35}
TOPICS = ("video-all", "sheets", "office", "code", "finance", "science", "design", "energy", "operations")
FIELD_TASKS = json.loads((BASE / "method/field_tasks.json").read_bytes())
TRIALS = {"trial7": 7, "trial18": 18}
LOCAL = {"trial36": 36, "office8": 8, "dev8": 8, "media8": 8}
DOMAINS = domain_bridge.FORMS
PROFILES = (*STANDARD, *PUBLIC_DOMAINS, "domains-all", *DOMAINS, *LOCAL, *TRIALS, *VIDEO, *TOPICS[1:], "all")
EXPERIMENTAL = (*DOMAINS, *LOCAL, *TRIALS)
CORE_PROFILES = tuple(k for k in PROFILES if k not in EXPERIMENTAL)
ESTIMATES = {
    "screen": dict(
        minutes=9,
        tokens_median=1_060_000,
        source="四轮 Astra 历史串行记录（含缓存，不含安装、探针与判分）",
    ),
    "quick": dict(
        minutes=68,
        tokens_median=8_220_000,
        source="四轮 Astra 历史串行记录（含缓存，不含安装、探针与判分）",
    ),
    "pro": dict(
        minutes=100,
        tokens_median=11_720_000,
        source="四轮 Astra 历史串行记录（含缓存，不含安装、探针与判分）",
    ),
}


def path(key):
    if key not in PROFILES:
        raise ValueError("Unknown form")
    return BASE / ("frozen.json" if key == "pro" else f"forms/{key}.json")


def read(key):
    return json.loads(path(key).read_bytes())


SPECIAL = {k: read(k) for k in PROFILES if k not in STANDARD}
COUNTS = {**STANDARD, **{k: len(v["chosen"]) for k, v in SPECIAL.items()}}


def title(profile, default=""):
    """Return the localized display title for any known benchmark profile."""
    if profile in STANDARD_TITLES:
        return STANDARD_TITLES[profile]
    if profile in SPECIAL:
        return SPECIAL[profile].get("title", profile)
    return default if default != "" else (profile or "")


def estimate(profile):
    """Return empirical estimate when available, otherwise a transparent scaled reference."""
    if profile in ESTIMATES:
        return {**ESTIMATES[profile], "estimated": False}
    n = COUNTS[profile]
    return {
        "minutes": max(5, round(n * 3.1)),
        "tokens_median": round(n * 360_000 / 10_000) * 10_000,
        "source": "按历史单题中位数等比推算（含缓存，串行参考；实际随模型、并发与题型波动，不含安装、探针与判分）",
        "estimated": True,
    }


def needs_media(profile):
    """Return True only when the selected form requires ffmpeg/ffprobe."""
    if profile not in PROFILES:
        raise ValueError("Unknown form")
    chosen = read(profile)["chosen"]
    if any(t.startswith("video-") or t in FIELD_TASKS for t in chosen):
        return True
    try:
        if __package__:
            from . import local_trials
        else:
            import local_trials
    except (OSError, ValueError):
        return False
    return any(
        t in local_trials.TASKS and local_trials.TASKS[t].get("group") == "media"
        for t in chosen
    )


NETWORK_TASKS = frozenset(("shock-analysis-demand", "shock-analysis-supply"))


def needs_network(profile):
    """Return True when the selected form contains tasks that fetch live external data."""
    if profile not in PROFILES:
        raise ValueError("Unknown form")
    return bool(NETWORK_TASKS.intersection(read(profile)["chosen"]))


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
    for key, count in TRIALS.items():
        spec = forms[key]
        tasks = spec["chosen"]
        if (len(tasks) != count or not previous < set(tasks)
                or tasks != [t for t in bank if t in tasks]
                or "financial-modeling-qa" in tasks
                or any(len(spec[field]) != count or not all(spec[field])
                       for field in ("labels", "reasons", "abilities"))):
            raise ValueError("Invalid third-party trial " + key)
        previous = set(tasks)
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
    import local_trials
    extended = set(forms["trial36"]["chosen"])
    if forms["trial36"]["chosen"][:18] != forms["trial18"]["chosen"]:
        raise ValueError("Professional trial must start with the standard paper")
    if extended - set(forms["trial18"]["chosen"]) != set(local_trials.TASKS) - {"exp-declip-task01"}:
        raise ValueError("Invalid professional task set")
    for key, spec in forms.items():
        if key in PUBLIC_DOMAINS or key == "domains-all":
            tasks = spec["chosen"]
            if (spec.get("profile") != key or not tasks or len(set(tasks)) != len(tasks)
                    or len(spec.get("labels", [])) != len(tasks)):
                raise ValueError("Invalid public domain form " + key)
            for task in tasks:
                if (not (BASE / "source" / task / "verifier/test_outputs.py").is_file()
                        or not (BASE / "cards" / f"{task}.md").is_file()):
                    raise ValueError("Incomplete public domain task " + task)
            continue
        if key in DOMAINS:
            tasks = spec["chosen"]
            if (spec["profile"] != key or not tasks or len(set(tasks)) != len(tasks)
                    or tasks != DOMAINS[key]
                    or not set(tasks) <= set(domain_bridge.TASKS) | set(full) | set(local_trials.TASKS)
                    or any(len(spec[f]) != len(tasks) or not all(spec[f])
                           for f in ("labels", "reasons", "abilities", "origins", "topics"))):
                raise ValueError("Invalid domain paper " + key)
            for task, topic, source in zip(tasks, spec["topics"], spec["origins"], strict=True):
                row = domain_bridge.TASKS.get(task) or domain_bridge.REGISTRY["legacy"][task]
                if row["topic"] != topic or row["source_id"] != source or key.split("-")[1] != topic[:3].lower():
                    raise ValueError("Wrong domain task metadata: " + task)
            continue
        if key in LOCAL:
            tasks = spec["chosen"]
            if (spec["profile"] != key or len(set(tasks)) != len(tasks) or len(tasks) != LOCAL[key]
                    or not set(tasks) <= extended | {"exp-declip-task01"}
                    or any(len(spec[f]) != len(tasks) or not all(spec[f])
                           for f in ("labels", "reasons", "abilities", "origins"))
                    or spec["origins"] != [local_trials.TASKS[t]["origin"] if t in local_trials.TASKS
                                          else "SB:" + t for t in tasks]):
                raise ValueError("Invalid local trial " + key)
            continue
        tasks = spec["chosen"]
        if (spec.get("profile", "pro") != key or not tasks
                or len(tasks) != COUNTS[key]
                or tasks != [t for t in (bank if key in STANDARD else full) if t in tasks]):
            raise ValueError(f"Invalid form {key}")
        if key in TOPICS and len(spec["labels"]) != len(tasks):
            raise ValueError(f"Invalid task labels {key}")
    if sorted(t for k in TOPICS for t in forms[k]["chosen"]) != sorted(full):
        raise ValueError("Topics must partition the full bank")
    pub_union = [t for k in PUBLIC_DOMAINS for t in forms[k]["chosen"]]
    if len(set(pub_union)) != len(pub_union) or forms["domains-all"]["chosen"] != pub_union:
        raise ValueError("Public domains-all must equal ordered union of PUBLIC_DOMAINS")
