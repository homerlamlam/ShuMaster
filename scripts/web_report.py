"""Local report data for agent replies. No HTTP endpoints or process launcher."""
import json
import subprocess

from doctor import AGENTS
import model_catalog
import native
import papers
import run_history


def detect():
    found = []
    for a in AGENTS:
        try:
            native.which(a)
        except RuntimeError:
            continue
        found.append(a)
    return found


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


def summary(folder):
    audit = json.loads((folder / "audit.json").read_bytes())
    return dict(
        summary=audit["summary"],
        headline=audit.get("headline", []),
        visibility=audit.get("visibility", {}),
        budget=audit.get("budget", {}),
        overlap_groups=len(audit.get("overlap_groups", [])),
        issues=audit.get("summary", {}).get("issues", 0),
        scan_errors=audit["history"]["errors"],
        installed_clients=detect(),
        report=str(folder / "index.html"),
        benchmark_started=False,
    )


def diff(health_dir=None, old_id=None, new_id=None):
    import health
    return health.compare_scans(health_dir=health_dir, old_id=old_id, new_id=new_id)


def models(agent):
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
    standard = {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}
    keys = papers.PROFILES if include_experimental else papers.CORE_PROFILES
    result = {}
    for key in keys:
        n = papers.COUNTS[key]
        if key in papers.STANDARD:
            category = "综合卷"
        elif key == "all":
            category = "全题库"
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
        elif key in papers.VIDEO:
            scope = "视频剪辑四档之一（逐级包含前一档）"
        elif key in papers.TOPICS[1:]:
            scope = "按交付物划分的专项卷（选自 64 题全题库）"
        else:
            scope = "实验性卷型（尚未验证真实模型区分度）"
        est = papers.ESTIMATES.get(key)
        result[key] = dict(
            title=standard.get(key) or papers.read(key).get("title", key),
            category=category,
            experimental=key in papers.EXPERIMENTAL,
            questions=n,
            answers=2 * n,
            probes=2,
            scope=scope,
            scoring="仅按本卷逐题等权计分（连续分 0–100），不跨卷混排",
            est_minutes=est["minutes"] if est else None,
            est_tokens_median=est["tokens_median"] if est else None,
            est_source=est["source"] if est else None,
        )
    return result


def progress(root):
    done = sum(1 for arm in ("on", "off") for f in (root / "runs" / arm).glob("*.json")
               if f.is_file())
    item, _ = run_history.entry(root, None, run_history.FILES, {})
    return dict(id=root.name, completed_answers=done, expected_answers=2*item["count"] or None,
                complete=item["status"] in ("已完成", "复判"),
                stop_requested=(root.parent / (".stop-" + root.name)).is_file(),
                on=item["on"], off=item["off"], tokens=item["tokens"])
