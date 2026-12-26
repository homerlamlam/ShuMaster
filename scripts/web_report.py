"""Local report data for agent replies. No HTTP endpoints or process launcher."""
import subprocess

from doctor import AGENTS
import run_history


def detect():
    from platform_utils import client_path

    return [name for name in AGENTS if client_path(name)]


def environment(base):
    import platform
    import shutil
    import sys
    from pathlib import Path
    import platform_utils
    import rollout_io
    import rollout_runtime

    root = Path(base)
    clients = {}
    for name in AGENTS:
        p = platform_utils.client_path(name)
        clients[name] = dict(installed=bool(p), path=p)
    tools = {t: bool(shutil.which(t)) for t in ("uv", "git", "ffmpeg", "ffprobe")}
    repo_mode = "full" if (root / "source").is_dir() else "sparse"
    missing_text = [t for t in ("uv",) if not tools[t]]
    if clients["codex"]["installed"] and not tools["git"]:
        missing_text.append("git")
    missing_media = list(missing_text) + [t for t in ("ffmpeg", "ffprobe") if not tools[t]]
    codec = dict(mode="current", python=platform.python_version())
    if rollout_io.zstd is None:
        helper = rollout_runtime.find_python()
        codec = (dict(mode="helper", python=helper[1]) if helper
                 else dict(mode="unavailable", python=None))
    return dict(
        os=f"{platform.system()} {platform.release()}",
        python=platform.python_version(),
        python_executable=sys.executable,
        codex_compression=codec,
        repo_mode=repo_mode,
        benchmark_clients=clients,
        detected_skill_agents=platform_utils.detect_ecosystem(),
        environment_traces=platform_utils.environment_traces(),
        tools=tools,
        readiness=dict(
            static_scan=True,
            text_benchmarks=(repo_mode == "full" and any(v["installed"] for v in clients.values()) and not missing_text),
            media_benchmarks=(repo_mode == "full" and any(v["installed"] for v in clients.values()) and not missing_media),
            missing_for_text=missing_text,
            missing_for_media=missing_media,
        ),
    )


def explain(line):
    text = line.lower()
    for term, msg in [
        ("skill inventory mismatch", "Codex 技能清单与预检不一致。已保留记录，请检查插件同步后重新测评。"),
        ("codex plugin inventory changed", "Codex 两组插件清单不一致，请等待插件同步后重新测评。"),
        ("codex skill inventory did not stabilize", "Codex 技能清单仍在变化，请等待插件同步后重新测评。"),
        ("selected skill unavailable", "指定的 Skill 在当前客户端不可用或重名，请更换或切回自主选择。"),
        ("quota", "请检查客户端登录、额度和模型可用性。"),
        ("missing executable", "本机缺少运行依赖，请让 Agent 查看检查结果。"),
        ("permission", "客户端拒绝了工具权限。该轮未计分，请保留日志。"),
        ("timeouterror", "作答超时。已保留日志，未自动重试。"),
        ("timeout", "作答超时。已保留日志，未自动重试。"),
        ("probe", "探针没有通过，请检查登录、模型和 Skill 开关。"),
        ("agy failed", "Antigravity 中断，请检查该题的超时、权限和账号额度。"),
        ("changed file", "运行包校验未通过，请重新获取完整项目。"),
        ("model", "客户端未确认指定模型，请检查模型 ID。"),
        ("uv", "依赖准备失败，请检查 uv、网络和磁盘空间。"),
    ]:
        if term in text:
            return msg
    return "运行中断，请让 Agent 核对本机日志。"


def summary(folder, audit=None):
    if audit is None:
        from local_io import read_json

        audit = read_json(folder / "audit.json")
    import platform_utils
    current = audit.get("schema") == 2
    cp = (audit.get("cleanup_plan") or {}) if current else {}
    opt = audit.get("optimization") or {}
    if not current:
        from optimize import build_optimization_plan

        opt = build_optimization_plan(audit)
    opt_actions = [
        {k: a[k] for k in ("priority", "kind", "title", "impact", "count", "savable_tokens") if k in a}
        for a in (opt.get("actions") or [])[:3]
    ]
    headlines = audit.get("headline", [])
    if not current:
        headlines = [h for h in headlines if h.get("kind") == "recent"]
    return dict(
        schema=audit.get("schema", 1),
        history=audit["history"],
        summary=audit["summary"],
        headline=headlines,
        visibility=audit.get("visibility", {}),
        budget=audit.get("budget", {}) if current else {},
        overlap_groups=audit["summary"].get("overlap_groups", len(audit.get("overlap_groups", []))),
        issues=audit.get("summary", {}).get("issues", 0),
        cleanup_plan_counts=dict(
            personal_moves=len(cp.get("personal_moves") or []),
            unused_plugins=len(cp.get("unused_plugins") or []),
        ),
        optimization_summary=dict(
            value_summary=opt.get("value_summary", ""),
            token_savings=opt.get("token_savings", {}),
            top_actions=opt_actions,
        ),
        scan_errors=audit["history"]["errors"],
        installed_clients=detect(),
        detected_skill_agents=platform_utils.detect_ecosystem(),
        environment_traces=platform_utils.environment_traces(),
        agent_metrics=audit.get("agent_metrics", {}),
        report=str(folder / "index.html"),
        benchmark_started=False,
        next_steps=[
            "【回复末尾必带】说明已核实的问题和估算局限（optimization_summary.value_summary），并告知用户可先用 doctor.py optimize 查看方案，确认后可用 doctor.py disable --apply 可逆停用重复/闲置个人 Skill（随时可 restore 还原）",
            "【回复末尾必带】自然告知用户：如需验证实际干活效果，可继续进行开关 Skill 的详细配对跑分（开跑前会先说明卷型、题数与预计用量并确认）",
            "【回复末尾必带】自然告知用户：也可以针对某一个具体 Skill 进行针对性跑分（使用 --skill <名称> 指定，先核对 bench_match 适配度避免白花额度）",
            "如需外发体检报告，可运行 doctor.py export-safe 导出脱敏版 index-safe.html；调整 Skill 后可用 doctor.py diff 对比变化",
        ],
    )


def diff(health_dir=None, old_id=None, new_id=None):
    import health
    return health.compare_scans(health_dir=health_dir, old_id=old_id, new_id=new_id)


def models(agent):
    import model_catalog

    if agent not in AGENTS or agent not in detect():
        raise ValueError("Selected native client is unavailable")
    if agent == "claude":
        catalog = model_catalog.claude_models()
        source = "client settings or presets"
    elif agent in model_catalog.COMMANDS:
        try:
            catalog = model_catalog.discover(agent)
            source = "client list"
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError,
                KeyError, TypeError, AttributeError):
            source = "discovery failed, unverified presets"
            catalog = model_catalog.presets()[agent]
    else:
        source = "unverified presets"
        catalog = model_catalog.presets()[agent]
    return dict(agent=agent, source=source, catalog={
        key: value for key, value in catalog.items() if key != "default"
    })


def papers_info(include_experimental=False):
    import papers

    keys = papers.PROFILES if include_experimental else papers.CORE_PROFILES
    result = {}
    for key in keys:
        n = papers.COUNTS[key]
        if key in papers.STANDARD:
            category = "综合卷"
        elif key in ("all", "domains-all"):
            category = "全题库"
        elif key in papers.PUBLIC_DOMAINS:
            category = "八领域卷"
        elif key in papers.VIDEO:
            category = "视频剪辑"
        elif key in papers.TOPICS[1:]:
            category = "专项卷"
        else:
            category = "实验卷"
        if key == "screen":
            scope = "选自 30 题专业卷（且为快速卷有序子集），3 题"
        elif key == "quick":
            scope = "选自 30 题专业卷（非 64 题全题库），23 题"
        elif key == "pro":
            scope = "完整 30 题专业卷（原始参照）"
        elif key == "all":
            scope = "30 题专业卷 + 34 道自制视频题，共 64 题"
        elif key == "domains-all":
            scope = f"公开八领域全量合集（共 {n} 题，素材随仓自带，开箱可跑）"
        elif key in papers.PUBLIC_DOMAINS:
            scope = f"公开八领域专项卷（{n} 题，素材随仓自带，开箱可跑）"
        elif key in papers.VIDEO:
            scope = "视频剪辑四档之一（逐级包含前一档）"
        elif key in papers.TOPICS[1:]:
            scope = "按交付物划分的专项卷（选自 64 题全题库）"
        elif key in papers.DOMAINS or key in papers.LOCAL:
            scope = "实验性卷型（需仓库外私有题库素材，公开仓库仅支持核心卷；尚未验证真实模型区分度）"
        else:
            scope = "实验性卷型（尚未验证真实模型区分度）"
        est = papers.estimate(key)
        has_net = papers.needs_network(key)
        if has_net and "联网" not in scope:
            scope += "（含 2 道联网供需题，报告另附纯离线对照分）"
        result[key] = dict(
            title=papers.title(key),
            category=category,
            experimental=key in papers.EXPERIMENTAL,
            requires_external_assets=key in papers.DOMAINS or key in papers.LOCAL,
            needs_media=papers.needs_media(key),
            needs_network=has_net,
            questions=n,
            answers=2 * n,
            probes=2,
            scope=scope,
            scoring="仅按本卷逐题等权计分（连续分 0–100），不跨卷混排",
            est_minutes=est["minutes"],
            est_tokens_median=est["tokens_median"],
            est_source=est["source"],
            est_is_scaled=est["estimated"],
        )
    return result


def progress(root):
    import time
    completed_files = set()
    spent_tokens = 0
    durations = []
    earliest_start = None
    for arm in ("on", "off"):
        runs_dir = root / "runs" / arm
        if runs_dir.is_dir():
            for f in runs_dir.glob("*.json"):
                if not f.is_file():
                    continue
                rec = run_history.data(f)
                if not rec or rec.get("exit_code", 0) != 0:
                    continue
                completed_files.add((arm, f.stem))
                if type(rec.get("total")) is int and rec["total"] >= 0:
                    spent_tokens += rec["total"]
                seconds, start = rec.get("seconds"), rec.get("start")
                if type(seconds) in (int, float) and 0 <= seconds < 2**63:
                    durations.append(float(seconds))
                if type(start) in (int, float) and 0 <= start < 2**63:
                    earliest_start = start if earliest_start is None else min(earliest_start, start)
    in_progress = []
    for arm in ("on", "off"):
        trace_dir = root / "trace" / arm
        if trace_dir.is_dir():
            for f in sorted(trace_dir.glob("*.jsonl")):
                if f.is_file() and (arm, f.stem) not in completed_files:
                    in_progress.append(f"{arm}/{f.stem}")
    done = len(completed_files)
    # Read the summary and check evidence from the same report revision.
    result = run_history.data(root / "report/results.json")
    item, _ = run_history.entry(root, None, run_history.FILES, {}, result=result)
    expected = 2 * item["count"] or None
    complete = item["status"] in ("已完成", "复判")
    cfg = run_history.data(root / "config.json")
    workers = cfg.get("workers") if type(cfg.get("workers")) is int and cfg["workers"] > 0 else 5
    if earliest_start is None and (root / "config.json").is_file():
        try:
            earliest_start = (root / "config.json").stat().st_mtime
        except OSError:
            earliest_start = None
    elapsed_seconds = (
        round(max(0.0, time.time() - earliest_start), 1)
        if earliest_start is not None and not complete
        else (round(sum(durations), 1) if complete and durations else None)
    )
    est_remaining = None
    if not complete and expected and durations and done < expected:
        avg_sec = sum(durations) / len(durations)
        est_remaining = round(avg_sec * (expected - done) / workers, 1)
    share_card = root / "report" / "share.png"
    report_html = root / "report" / "index.html"
    res = dict(
        id=root.name,
        completed_answers=done,
        expected_answers=expected,
        complete=complete,
        stop_requested=(root.parent / (".stop-" + root.name)).is_file(),
        on=item["on"],
        off=item["off"],
        tokens=item["tokens"],
        spent_tokens=spent_tokens,
        in_progress=in_progress,
        elapsed_seconds=elapsed_seconds,
        estimated_remaining_seconds=est_remaining,
    )
    if complete:
        from check_details import check_changes
        res["check_changes"] = check_changes(result)
        if report_html.is_file():
            res["report"] = str(report_html)
        if share_card.is_file():
            res["share_card"] = str(share_card)
            res["required_outputs"] = ["share_card"]
    return res
