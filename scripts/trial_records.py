"""Validation shared by probes, saved trials, answer workers and reporting. No I/O."""

if __package__:
    from . import skill_choice
else:
    import skill_choice


EVIDENCE_METHODS = {
    "claude": "init.skills",
    "gemini": "skills list --all before and after",
    "codex": "session paths + SHA256",
    "agy": "agy probe self-report + workspace masks + tool audit (no init.skills)",
}
_VERIFICATION = {
    "claude": ("native_inventory_verified",),
    "gemini": ("native_inventory_verified",),
    "codex": ("path_hashes_verified",),
    "agy": ("agy_mask_checked", "agy_permissions_checked"),
}
_VERIFICATION_FLAGS = frozenset(
    flag for group in _VERIFICATION.values() for flag in group
)


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def _strings(values):
    return isinstance(values, list) and all(
        isinstance(v, str) and v.strip() for v in values
    )


def valid_inventory(names, count):
    return _strings(names) and type(count) is int and len(names) == count


def inventory_matches(run, ev, names, count):
    """Compare a recorded answer with the ordered inventory used at setup."""
    return (
        valid_inventory(ev.get("names"), ev.get("count"))
        and type(count) is int
        and type(run.get("skill_count")) is int
        and ev["count"] == run["skill_count"] == count
        and sorted(ev["names"]) == names
    )


def inventory_verified(record, provider):
    flags = _VERIFICATION.get(provider)
    return bool(flags) and all(record.get(key) is True for key in flags)


def successful_answer(run, *, allow_missing_exit=False):
    """Legacy progress files may omit the exit code. Zero usage is incomplete."""
    if not isinstance(run, dict):
        return False
    code = run.get("exit_code", 0 if allow_missing_exit else None)
    return (
        type(code) is int
        and code == 0
        and type(run.get("total")) is int
        and run["total"] > 0
    )


def valid_access(record, arm):
    # Missing fields occur in older probes. An explicit failure is never a pass.
    for key in _VERIFICATION_FLAGS:
        if key in record and record[key] is not True:
            return False
    for key in ("confirmed", "injected", "read_paths"):
        values = record.get(key, [])
        if not _strings(values) or (arm == "off" and values):
            return False
    return True


def current_evidence(ev, provider, method):
    """Current agents must preserve enough evidence to build their final report."""
    if provider not in EVIDENCE_METHODS or method != EVIDENCE_METHODS[provider]:
        return False
    # Codex learns its method from the rollout, after loading a saved answer.
    recorded = ev.get("method", method if provider == "codex" else None)
    return (
        recorded == method
        and "injected" in ev
        and "read_paths" in ev
        and inventory_verified(ev, provider)
    )


def check_skill_arm(cfg, arm, names, count, evidence=None):
    """Enforce the same scope for probes, saved configurations and answers."""
    require(
        valid_inventory(names, count),
        "Invalid Skill inventory " + arm,
    )
    if evidence is not None:
        require(valid_access(evidence, arm), "Invalid Skill access in " + arm)
    if arm == "off":
        require(not names, "Control not empty")
        return
    require(
        names,
        "No enabled skills detected. "
        "Check the selected CLI profile before spending quota.",
    )
    if not cfg.get("skill"):
        return
    selected = skill_choice.group(cfg["skill"])
    require(count == len(selected), "Could not isolate the selected Skill set")
    targets = skill_choice.group(skill_choice.resolve_group(cfg["skill"], names))
    require(sorted(targets) == sorted(names), "Unexpected Skill inventory")
    # Codex verifies exact file paths and injection aliases against catalog.json.
    if evidence and cfg["provider"] != "codex":
        for key in ("injected", "confirmed"):
            allowed = set(targets)
            if key == "confirmed":
                allowed.update(n.split(":", 1)[-1] for n in targets)
            require(
                all(name in allowed for name in evidence.get(key, [])),
                "Unexpected Skill access outside --skill",
            )


def check_trial_config(run, ev, cfg, arm, task, *, before_probes=False):
    """Use the same configuration checks for saved and newly completed work."""
    require(
        run.get("k") == task and run.get("arm") == arm,
        f"Wrong trial record: {arm} {task}",
    )
    # Codex stores the model in the rollout. trial() still validates that
    # session after the probes, including when reusing an existing answer.
    pending = before_probes and cfg["provider"] == "codex" and "model" not in ev
    require(
        run.get("model") == cfg["model"]
        and run.get("effort") == cfg["effort"]
        and (pending or ev.get("model") == cfg["model"]),
        "Model changed or fallback detected " + task,
    )
    require(
        inventory_matches(run, ev, cfg["inventory"][arm], cfg["counts"][arm]),
        "Skill inventory drift " + arm + " " + task,
    )
    check_skill_arm(cfg, arm, ev["names"], ev["count"], ev)
    if "evidence" in cfg:
        require(
            current_evidence(ev, cfg["provider"], cfg["evidence"]),
            f"Incomplete client evidence: {arm} {task}",
        )


def token_metrics(run, agy, *, gemini=False):
    if not isinstance(run.get("usage"), list) or not all(
        isinstance(u, dict) for u in run["usage"]
    ):
        raise ValueError("Invalid token usage")
    data = {}
    totals = []
    for u in run["usage"]:
        parts = (
            u.get("input_tokens"),
            u.get("output_tokens"),
            u.get("unclassified_tokens", 0),
        )
        cache = u.get("cached_input_tokens")
        if any(type(v) is not int or v < 0 for v in parts) or (
            cache is not None
            and (type(cache) is not int or cache < 0 or (not agy and cache > parts[0]))
        ):
            raise ValueError("Invalid token usage")
        if "total_tokens" in u and (
            type(u["total_tokens"]) is not int or u["total_tokens"] != sum(parts)
        ):
            raise ValueError("Inconsistent turn token total")
        totals.append(sum(parts))
    if not totals or type(run.get("total")) is not int or run["total"] != sum(totals):
        raise ValueError("Inconsistent trial token total")
    for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
        values = [u.get(key) for u in run["usage"]]
        data[key] = None if None in values else sum(values)
    # Old Gemini records merged the unclassified remainder into output.
    legacy = gemini and any("unclassified_tokens" not in u for u in run["usage"])
    if legacy:
        data["output_tokens"] = None
    data["unclassified_tokens"] = (
        None if legacy else sum(u.get("unclassified_tokens", 0) for u in run["usage"])
    )
    cache, inp, out = (
        data[k] for k in ("cached_input_tokens", "input_tokens", "output_tokens")
    )
    data["uncached_plus_output"] = (
        None if agy or None in (cache, inp, out) else inp - cache + out
    )
    return data


def checked_session(run, ev, cfg, arm, task, prompt_hash, *, before_probes=False):
    """Return the unique session key only for a complete, consistent answer."""
    label = f"{arm} {task}"
    require(
        isinstance(ev, dict) and successful_answer(run),
        "Incomplete trial: " + label,
    )
    require(run.get("prompt_hash") == prompt_hash, "Prompt changed: " + label)
    try:
        check_trial_config(run, ev, cfg, arm, task, before_probes=before_probes)
        token_metrics(run, cfg["provider"] == "agy", gemini=cfg["provider"] == "gemini")
    except (RuntimeError, ValueError) as exc:
        raise RuntimeError(f"{label}: {exc}") from exc
    thread = ev.get("thread")
    require(isinstance(thread, str) and thread.strip(), "Missing session: " + label)
    return thread
