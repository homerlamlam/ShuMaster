"""Rebuild local metadata. Publish only after all four acceptance paths pass."""
import json
import re
import adapter as a

def rows():
    yield dict(id="dev-ds-299", source_id="DS:299", topic="DEV-08", title="二维类别特征的独热编码",
               source_url="https://huggingface.co/datasets/xlangai/DS-1000/blob/5971d92ccc491efd513c72e5f80e1e97a07a269b/test.jsonl",
               status="pending", files=["solution.py"], tests=0)
    for key, row in a.catalog().items():
        name = key.split("/")[-1].split(":")[-1]
        topic = row["编号"]
        files = {
            "tdd-workflow": ["src/string_calculator.py", "tests/test_string_calculator.py"],
            "llm-evaluation": ["src/helm/benchmark/metrics/qa_quality_metrics.py", "src/helm/benchmark/scenarios/factual_qa_scenario.py", "src/helm/benchmark/run_specs/factual_qa_run_spec.py", "tests/test_factual_qa_evaluation.py"],
            "regex-log": ["regex.txt"], "cancel-async-tasks": ["run.py"],
            "cobol-modernization": ["program.py"],
            "jax-computing-basics": [s.split("/")[-1] for s in a.extras("SB:jax-computing-basics") if s.startswith("environment/reference/")],
            "build-pmars": ["pmars-0.9.5/src/Makefile"],
            "github-actions-templates": [n for folder,stem in [("ci","python-fastapi"),("ci","react-vite"),("deployments","aws-ecs-fullstack"),("automation","dependency-review")] for n in (folder+"/"+stem+".yml",folder+"/properties/"+stem+".properties.json")],
            "data-to-d3": ["output/index.html", "output/js/visualization.js", "output/css/style.css"],
            "polyglot-rust-c": ["polyglot/main.rs"],
            "llm-inference-batching-scheduler": a.PLANS,
            "beautifulsoup-parsing": ["bs4/outline.py", "bs4/tests/test_outline.py"],
            "networkx-graph-algorithms": ["networkx/algorithms/route_resilience.py", "networkx/algorithms/__init__.py", "networkx/algorithms/tests/test_route_resilience.py"],
            "sphinx-doc__sphinx-11445": ["sphinx/util/rst.py"],
            "python-packaging": ["pyproject.toml", "README.md", "tests/test_cli.py", "tests/test_core.py",
                                 *["src/version_inspector/" + n + ".py" for n in ("__init__", "core", "output", "cli")]],
        }.get(name)
        if name in ("fix-visual-stability", "react-performance-debugging"):
            front = a.frontend()
            files = sorted(set(front.oracle(key)) | {n for n in front.inputs(key) if n.startswith("src/")})
        if key in ("EV:HumanEval/95", "EV:HumanEval/146", "EV:HumanEval/149", "EV:HumanEval/154"):
            files = ["solution.py"]
        if key in ("SP:concert_singer/33", "SP:pets_1/72", "SP:car_1/98", "SP:battle_death/493"):
            files = ["answer.sql"]
        if not files:
            continue
        if name in ("python-packaging", "github-actions-templates"):
            topic = "DEV-02"
        if name == "llm-evaluation":
            topic = "DEV-08"
        ident = "dev-" + re.sub("[^a-z0-9]+", "-", key.lower())
        title = row["题目"]
        if key.startswith("EV:"):
            title = a.records()[key]["entry_point"]
        if key.startswith("SP:"):
            title = {"33":"未办指定年份演出的场馆","72":"分宠物类型聚合年龄","98":"筛选低于平均车重的车型","493":"战役统计"}[name]
        item = dict(id=ident, topic=topic, source_id=key, title=title, source_url=row["来源"],
                    status="pending", files=files, tests=0)
        if key.startswith("SK:"):
            log = (a.DATA / "skrun6.log").read_text(encoding="utf8")
            entry = next(json.loads(s) for s in log.splitlines() if s.startswith('["' + key + '"'))
            item.update(repo=entry[2], base_commit=entry[-1])
        if key.startswith("SW:"):
            item["base_commit"] = a.records()[key]["base_commit"]
        yield item


def save(tasks):
    text = "[\n" + ",\n".join(json.dumps(t, ensure_ascii=False) for t in tasks) + "\n]\n"
    (a.HERE / "tasks.json").write_text(text, encoding="utf8", newline="\n")
