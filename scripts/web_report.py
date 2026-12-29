"""Local report data for agent replies. No HTTP endpoints or process launcher."""
import subprocess
from collections import Counter

import papers
import platform_utils
import run_history

AGENTS = tuple(sorted(platform_utils.BENCHMARK_CLIENTS))

AUDIT_MENU = r"""### 接下来，你想做什么？

**① 优化整理**\
检查重复安装、冗余简介和可能闲置的 Skill。

**② 效果跑分**\
通过开启和关闭 Skill 的对照实验，看看它们是否真的提高了交付质量。

**③ 暂时结束**

回复编号，或者直接告诉我你的需求就行。"""


def detect(agents=AGENTS):
    return [name for name in agents if platform_utils.client_path(name)]


def environment(base):
    import platform
    import shutil
    import sys
    from pathlib import Path

    import rollout_io
    import rollout_runtime

    root = Path(base)
    clients = {}
    for name in AGENTS:
        p = platform_utils.client_path(name)
        clients[name] = dict(installed=bool(p), path=p)
    tools = {t: bool(shutil.which(t)) for t in ("uv", "git", "ffmpeg", "ffprobe")}
    repo_mode = "full" if (root / "source").is_dir() else "sparse"
    installed = {name for name, client in clients.items() if client["installed"]}
    missing_text = [] if tools["uv"] else ["uv"]
    # Readiness means at least one installed runner can start the paper.
    if installed == {"codex"} and not tools["git"]:
        missing_text.append("git")
    missing_media = list(missing_text) + [
        t for t in ("ffmpeg", "ffprobe") if not tools[t]
    ]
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
        detected_skill_agents=platform_utils.detect_ecosystem(installed=installed),
        environment_traces=platform_utils.environment_traces(),
        tools=tools,
        readiness=dict(
            static_scan=True,
            text_benchmarks=(
                repo_mode == "full" and bool(installed) and not missing_text
            ),
            media_benchmarks=(
                repo_mode == "full" and bool(installed) and not missing_media
            ),
            missing_for_text=missing_text,
            missing_for_media=missing_media,
        ),
    )


def explain(line):
    text = line.lower()
    for term, msg in [
        (
            "skill inventory mismatch",
            "Codex 技能清单与预检不一致。已保留记录，请检查插件同步后重新测评。",
        ),
        (
            "codex plugin inventory changed",
            "Codex 两组插件清单不一致，请等待插件同步后重新测评。",
        ),
        (
            "codex skill inventory did not stabilize",
            "Codex 技能清单仍在变化，请等待插件同步后重新测评。",
        ),
        (
            "selected skill unavailable",
            "指定的 Skill 在当前客户端不可用或重名，请更换或切回自主选择。",
        ),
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
    current = audit.get("schema") == 2
    cp = (audit.get("cleanup_plan") or {}) if current else {}
    opt = audit.get("optimization") or {}
    if not current:
        from optimize import build_optimization_plan

        opt = build_optimization_plan(audit)
    opt_actions = [
        {
            k: a[k]
            for k in ("priority", "kind", "title", "impact", "count", "savable_tokens")
            if k in a
        }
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
        overlap_groups=audit["summary"].get(
            "overlap_groups", len(audit.get("overlap_groups", []))
        ),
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
        question_bank=str(folder / "questions.html"),
        public_questions=len(papers.question_bank.ITEMS),
        next_steps=[
            "仅要求体检时，先解读结果并给出报告链接，末尾原样展示 closing_menu，"
            "到此停下。收到编号或需求后按 AGENTS.md 第 1.5 节继续。",
        ],
        closing_menu=AUDIT_MENU,
    )


def paper_review(chosen, *, groups=None, profile=None):
    """Number the actual paper. Keep question coverage independent of Skill scope."""
    bank = papers.question_bank
    totals = Counter(q["domain"] for q in bank.ITEMS.values())
    rows = []
    counts = {}
    for n, key in enumerate(chosen, 1):
        row = bank.question(key)
        domain = row["domain"]
        row.update(number=n, domain_title=papers.title(domain))
        rows.append(row)
        counts[domain] = totals[domain]
    result = dict(questions=rows, domain_counts=counts)
    if profile:
        saved = profile.startswith("saved-")
        result.update(saved=saved, path=str(bank.path(profile)))
        result["next_steps"] = [
            (
                "已收藏。只要求保存时，给出标题、编号和路径后结束。"
                if saved
                else "一次性卷未收藏。暂不运行时给出编号和路径，未开跑不能用 resume。"
            ),
            "复用时在原目录用 saved --id 核对。每次开跑须另行确认配置、用量与风险。",
        ]
        return result

    if groups:
        numbers = {row["id"]: row["number"] for row in rows}
        options = {}
        for tier, keys in groups.items():
            options.setdefault(tuple(keys), []).append(tier)
        result["tier_choices"] = [
            dict(tiers=tiers, numbers=[numbers[key] for key in keys])
            for keys, tiers in options.items()
        ]
    result["next_steps"] = [
        "领域总数与本次匹配题数分开说。完全版只覆盖本次匹配题。相同题单合并展示。",
        "开启组未定时让用户选推荐、自己勾选或全部可用 Skill。选卷不改变开启组。",
        "在对话正文逐题列出编号、题名、领域、专项、标签、摘要、入选理由、原题卡和来源链接。"
        "允许增删换题，确认题单后再问是否保存。选题和保存均不授权开跑。",
    ]
    return result


def diff(health_dir=None, old_id=None, new_id=None):
    import health
    return health.compare_scans(health_dir=health_dir, old_id=old_id, new_id=new_id)


def models(agent):
    import model_catalog

    if agent not in AGENTS or agent not in detect((agent,)):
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


def _paper_description(key, count):
    if key == "screen":
        return "综合卷", f"选自 30 题专业卷（且为快速卷有序子集），{count} 题"
    if key == "quick":
        return "综合卷", f"选自 30 题专业卷（非 64 题全题库），{count} 题"
    if key == "pro":
        return "综合卷", f"完整 {count} 题专业卷（原始参照）"
    if key == "all":
        video = count - papers.STANDARD["pro"]
        return "全题库", f"30 题专业卷 + {video} 道自制视频题，共 {count} 题"
    if key == "domains-all":
        return "全题库", f"公开八领域全量合集（共 {count} 题，素材随仓自带，开箱可跑）"
    if key in papers.PUBLIC_DOMAINS:
        return "八领域卷", f"公开八领域专项卷（{count} 题，素材随仓自带，开箱可跑）"
    if key in papers.VIDEO:
        return "视频剪辑", "视频剪辑四档之一（逐级包含前一档）"
    if key in papers.TOPICS:
        return "专项卷", "按交付物划分的专项卷（选自 64 题全题库）"
    if key in papers.EXTERNAL_FORMS:
        return "实验卷", (
            "实验性卷型（需仓库外私有题库素材，公开仓库仅支持核心卷；"
            "尚未验证真实模型区分度）"
        )
    return "实验卷", "实验性卷型（尚未验证真实模型区分度）"


def papers_info(include_experimental=False):
    keys = papers.PROFILES if include_experimental else papers.CORE_PROFILES
    result = {}
    for key in keys:
        info = papers.details(key)
        n = info["count"]
        category, scope = _paper_description(key, n)
        est = info["estimate"]
        network = info["network_count"]
        if network and "联网" not in scope:
            scope += f"（含 {network} 道联网供需题，报告另附纯离线对照分）"
        result[key] = dict(
            title=info["title"],
            category=category,
            experimental=key in papers.EXPERIMENTAL,
            requires_external_assets=key in papers.EXTERNAL_FORMS,
            needs_media=info["needs_media"],
            needs_network=bool(network),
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
    # Read the summary and check evidence from the same report revision.
    result = run_history.data(root / "report/results.json")
    cfg = run_history.data(root / "config.json")
    paper = run_history.selection(root, result)
    item, _ = run_history.entry(
        root, None, run_history.FILES, {}, result=result, cfg=cfg, paper=paper,
    )
    expected = 2 * item["count"] or None
    complete = item["status"] in ("已完成", "复判")
    res = dict(
        id=root.name,
        expected_answers=expected,
        complete=complete,
        stop_requested=(root.parent / (".stop-" + root.name)).is_file(),
        on=item["on"],
        off=item["off"],
        tokens=item["tokens"],
    )
    if not complete:
        res.update(run_history.answer_progress(root, cfg, paper, expected))
        return res

    from check_details import check_changes

    res.update(run_history.finished_progress(result, expected, item["tokens"]))
    res["check_changes"] = check_changes(result)
    report_html = root / "report/index.html"
    share_card = root / "report/share.png"
    if run_history.safe(report_html):
        res["report"] = str(report_html)
    if run_history.safe(share_card):
        res["share_card"] = str(share_card)
        res["required_outputs"] = ["share_card"]
    return res
