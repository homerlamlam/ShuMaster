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
    return dict(summary=audit["summary"], scan_errors=audit["history"]["errors"],
                installed_clients=detect(), report=str(folder / "index.html"),
                benchmark_started=False)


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


def papers_info():
    standard = {"screen": "极速体检", "quick": "快速跑分", "pro": "专业测评"}
    return {key: dict(title=standard.get(key) or papers.read(key).get("title", key),
                      questions=n, answers=2*n, probes=2)
            for key, n in papers.COUNTS.items()}


def progress(root):
    done = sum(1 for arm in ("on", "off") for f in (root / "runs" / arm).glob("*.json")
               if f.is_file())
    item, _ = run_history.entry(root, None, run_history.FILES, {})
    return dict(id=root.name, completed_answers=done, expected_answers=2*item["count"] or None,
                complete=item["status"] in ("已完成", "复判"),
                stop_requested=(root.parent / (".stop-" + root.name)).is_file(),
                on=item["on"], off=item["off"], tokens=item["tokens"])
