"""Shared paper allowlist, titles, estimates, and dependency contracts for CLI and
offline reports."""

import json
from pathlib import Path

if __package__:
    from . import domain_bridge, question_bank
else:
    import domain_bridge
    import question_bank

PUBLIC_DOMAINS = ("sci", "med", "sec", "ind", "fin", "off", "dev", "mat")
BASE = Path(__file__).resolve().parents[1]
STANDARD = {"screen": 3, "quick": 23, "pro": 30}
STANDARD_TITLES = {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}
VIDEO = {"video-screen": 3, "video-quick": 10, "video-pro": 20, "video-all": 35}
TOPICS = (
    "video-all",
    "sheets",
    "office",
    "code",
    "finance",
    "science",
    "design",
    "energy",
    "operations",
)
FIELD_TASKS = json.loads((BASE / "method/field_tasks.json").read_bytes())
TRIALS = {"trial7": 7, "trial18": 18}
LOCAL = {"trial36": 36, "office8": 8, "dev8": 8, "media8": 8}
DOMAINS = domain_bridge.FORMS
PUBLIC_FORMS = (*PUBLIC_DOMAINS, "domains-all")
EXTERNAL_FORMS = (*DOMAINS, *LOCAL)
EXPERIMENTAL = (*EXTERNAL_FORMS, *TRIALS)
PROFILES = (*STANDARD, *PUBLIC_FORMS, *EXPERIMENTAL, *VIDEO, *TOPICS[1:], "all")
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
    if question_bank.is_local(key):
        return question_bank.path(key)
    if key not in PROFILES:
        raise ValueError("Unknown form")
    return BASE / ("frozen.json" if key == "pro" else f"forms/{key}.json")


def read(key):
    if question_bank.is_local(key):
        return question_bank.load(key)
    return json.loads(path(key).read_bytes())


SPECIAL = {k: read(k) for k in PROFILES if k not in STANDARD}
COUNTS = {**STANDARD, **{k: len(v["chosen"]) for k, v in SPECIAL.items()}}


def title(profile, default=""):
    """Return the localized display title for any known benchmark profile."""
    if question_bank.is_local(profile):
        return read(profile)["title"]
    if profile in STANDARD_TITLES:
        return STANDARD_TITLES[profile]
    if profile in SPECIAL:
        return SPECIAL[profile].get("title", profile)
    return default if default != "" else (profile or "")


def estimate(profile, *, count=None):
    """Return empirical estimate when available, otherwise a transparent scaled
    reference."""
    if profile in ESTIMATES and (count is None or count == STANDARD[profile]):
        return {**ESTIMATES[profile], "estimated": False}
    if count is None and question_bank.is_local(profile):
        count = len(read(profile)["chosen"])
    n = COUNTS[profile] if count is None else count
    return {
        "minutes": max(5, round(n * 3.1)),
        "tokens_median": round(n * 360_000 / 10_000) * 10_000,
        "source": "按历史单题中位数等比推算（含缓存，串行参考；"
        "实际随模型、并发与题型波动，"
        "不含安装、探针与判分）",
        "estimated": True,
    }


def needs_media(profile):
    """Return True only when the selected form requires ffmpeg/ffprobe."""
    return tasks_need_media(read(profile)["chosen"])


def _local_tasks():
    if __package__:
        from . import local_trials
    else:
        import local_trials
    return local_trials.TASKS


def _video_task(task):
    return task.startswith("video-") or task in FIELD_TASKS


def tasks_need_media(chosen):
    if any(map(_video_task, chosen)):
        return True
    try:
        local = _local_tasks()
    except (OSError, ValueError):
        return False
    return any(local.get(t, {}).get("group") == "media" for t in chosen)


NETWORK_TASKS = frozenset(("shock-analysis-demand", "shock-analysis-supply"))


def needs_network(profile):
    """Return True when the selected form contains tasks that fetch live external
    data."""
    return bool(NETWORK_TASKS.intersection(read(profile)["chosen"]))


def details(profile):
    """Compute all presentation data from one selection, without caching validation."""
    form = read(profile)
    chosen = form["chosen"]
    return dict(
        title=STANDARD_TITLES.get(profile, form.get("title", profile)),
        count=len(chosen),
        estimate=estimate(profile, count=len(chosen)),
        needs_media=tasks_need_media(chosen),
        network_count=len(NETWORK_TASKS.intersection(chosen)),
    )


def preview(chosen):
    question_bank.checked(chosen)
    return dict(
        chosen=chosen, count=len(chosen), answers=2 * len(chosen), probes=2,
        estimate=estimate("custom", count=len(chosen)),
        needs_media=tasks_need_media(chosen),
        network_tasks=sorted(NETWORK_TASKS.intersection(chosen)),
    )


def _text_list(value):
    return isinstance(value, list) and all(
        isinstance(item, str) and item.strip() for item in value
    )


def task_list(value):
    """A paper and its report must agree on a nonempty, unique list of task IDs."""
    return _text_list(value) and bool(value) and len(set(value)) == len(value)


def _columns(key, spec, *fields):
    for field in fields:
        values = spec.get(field)
        if not _text_list(values) or len(values) != len(spec["chosen"]):
            raise ValueError(f"Invalid {field} for {key}")


def _ordered_subset(tasks, source):
    selected = set(tasks)
    return tasks == [task for task in source if task in selected]


def _validate_form(key, spec):
    if (
        not isinstance(spec, dict)
        or spec.get("profile", "pro") != key
        or not task_list(spec.get("chosen"))
    ):
        raise ValueError(f"Invalid form {key}")
    if key in EXTERNAL_FORMS or key in TRIALS:
        _columns(key, spec, "labels", "reasons", "abilities")
    if key in EXTERNAL_FORMS:
        _columns(key, spec, "origins")
    if key in DOMAINS:
        _columns(key, spec, "topics")
    if key in PUBLIC_FORMS or key in VIDEO or key in TOPICS:
        _columns(key, spec, "labels")


def _validate_bank(forms):
    bank = forms["pro"]["chosen"]
    full = forms["all"]["chosen"]
    video = forms["video-all"]["chosen"]
    if not _ordered_subset(forms["screen"]["chosen"], forms["quick"]["chosen"]):
        raise ValueError("Screen must be an ordered subset of quick")
    if len(full) != 64 or video != [t for t in full if _video_task(t)]:
        raise ValueError("Invalid video bank")
    # The first video task already belongs to the professional paper.
    if full != bank + video[1:]:
        raise ValueError("Invalid full bank")
    for key, spec in forms.items():
        if key in PUBLIC_FORMS or key in EXTERNAL_FORMS:
            continue
        tasks = spec["chosen"]
        source = bank if key in STANDARD else full
        if len(tasks) != COUNTS[key] or not _ordered_subset(tasks, source):
            raise ValueError(f"Invalid form {key}")
    topics = [t for key in TOPICS for t in forms[key]["chosen"]]
    if sorted(topics) != sorted(full):
        raise ValueError("Topics must partition the full bank")


def _validate_tiers(forms, tiers):
    previous = set()
    for key, count in tiers.items():
        tasks = set(forms[key]["chosen"])
        if len(tasks) != count or not previous < tasks:
            raise ValueError("Invalid tier " + key)
        previous = tasks


def _validate_video(forms):
    _validate_tiers(forms, VIDEO)
    video = forms["video-all"]
    labels = dict(zip(video["chosen"], video["labels"], strict=True))
    if (
        len(FIELD_TASKS) != 5
        or not FIELD_TASKS.items() <= labels.items()
        or not FIELD_TASKS.keys() <= set(forms["video-quick"]["chosen"])
    ):
        raise ValueError("Incomplete field tasks")
    for key in VIDEO:
        spec = forms[key]
        if spec["labels"] != [labels.get(t) for t in spec["chosen"]]:
            raise ValueError("Invalid video tier " + key)


def _validate_trials(forms, local):
    _validate_tiers(forms, TRIALS)
    for key in TRIALS:
        chosen = forms[key]["chosen"]
        if "financial-modeling-qa" in chosen or not _ordered_subset(
            chosen, forms["pro"]["chosen"]
        ):
            raise ValueError("Invalid third-party trial " + key)
    standard = forms["trial18"]["chosen"]
    extended = forms["trial36"]["chosen"]
    if extended[: len(standard)] != standard:
        raise ValueError("Professional trial must start with the standard paper")
    excluded = {"exp-declip-task01"}
    if set(extended) - set(standard) != set(local) - excluded:
        raise ValueError("Invalid professional task set")
    allowed = set(extended) | excluded
    for key, count in LOCAL.items():
        tasks = forms[key]["chosen"]
        if len(tasks) != count or not set(tasks) <= allowed:
            raise ValueError("Invalid local trial " + key)
        origins = [local[t]["origin"] if t in local else "SB:" + t for t in tasks]
        if forms[key]["origins"] != origins:
            raise ValueError("Invalid local trial " + key)


def _validate_public_domains(forms):
    combined = forms["domains-all"]
    for field in ("chosen", "labels"):
        expected = [v for key in PUBLIC_DOMAINS for v in forms[key][field]]
        if combined[field] != expected:
            raise ValueError(f"Public domains-all must match ordered {field}")
    # The combined list is unique and identical to its parts. Check files once.
    for task in combined["chosen"]:
        verifier = BASE / "source" / task / "verifier/test_outputs.py"
        card = BASE / "cards" / f"{task}.md"
        if not verifier.is_file() or not card.is_file():
            raise ValueError("Incomplete public domain task " + task)


def _validate_domain_papers(forms, local):
    allowed = set(domain_bridge.TASKS) | set(forms["all"]["chosen"]) | set(local)
    legacy = domain_bridge.REGISTRY.get("legacy", {})
    for key, expected in DOMAINS.items():
        spec = forms[key]
        tasks = spec["chosen"]
        if tasks != expected or not set(tasks) <= allowed:
            raise ValueError("Invalid domain paper " + key)
        domain = key.split("-")[1]
        for task, topic, source in zip(
            tasks, spec["topics"], spec["origins"], strict=True
        ):
            row = domain_bridge.TASKS.get(task) or legacy.get(task)
            if (
                not row
                or row["topic"] != topic
                or row["source_id"] != source
                or domain != topic[:3].lower()
            ):
                raise ValueError("Wrong domain task metadata: " + task)


def validate():
    """Verify all relationships against the same fresh set of selections."""
    forms = {key: read(key) for key in PROFILES}
    for key, spec in forms.items():
        _validate_form(key, spec)
    _validate_bank(forms)
    public = {t for k in CORE_PROFILES for t in forms[k]["chosen"]}
    if set(question_bank.ITEMS) != public:
        raise ValueError("Public question index differs from core papers")
    _validate_video(forms)
    local = _local_tasks()
    _validate_trials(forms, local)
    _validate_public_domains(forms)
    _validate_domain_papers(forms, local)
    return forms
