"""Locally authored acceptance fixtures for third-party tasks without gold patches."""


def python():
    code = r'''
import re

class StringCalculator:
    def add(self, numbers: str) -> int:
        separators = [",", "\n"]
        if numbers.startswith("//"):
            head, numbers = numbers[2:].split("\n", 1)
            separators = re.findall(r"\[([^\]]+)\]", head) or [head]
        pattern = "|".join(map(re.escape, sorted(separators, key=len, reverse=True)))
        values = [int(x) for x in re.split(pattern, numbers) if x.strip()]
        negatives = [str(x) for x in values if x < 0]
        if negatives:
            raise ValueError("negatives not allowed: " + ", ".join(negatives))
        return sum(x for x in values if x <= 1000)
'''
    checks = "from src.string_calculator import StringCalculator\nimport pytest\nadd = StringCalculator().add\n"
    for i, (text, value) in enumerate([("", 0), ("1", 1), ("2,3", 5), ("1,2,3", 6), ("1\n2,3", 6),
                                       ("//;\n2;4", 6), ("1000,1001", 1000), ("//[***]\n2***1", 3),
                                       ("//[*][%]\n2%3*4", 9), (" 1,, 2", 3)]):
        checks += f"def test_case_{i}():\n    assert add({text!r}) == {value}\n"
    checks += 'def test_negative():\n    with pytest.raises(ValueError, match="-2, -4"): add("1,-2,-4")\n'
    return [code, checks], "<= 1000", "<= 10000"


def BeautifulSoup4():
    code = r'''
from bs4 import BeautifulSoup
import re

def headings(html):
    doc = BeautifulSoup(html, "html.parser")
    return [dict(level=int(tag.name[1]), text=" ".join(tag.get_text(" ").split()), id=tag.get("id"))
            for tag in doc.find_all(re.compile("^h[1-6]$"))]

def slugify_anchor(text):
    return re.sub(r"[\W_]+", "-", text.lower()).strip("-")

def table_of_contents(html):
    return [dict(level=h["level"], text=h["text"], anchor=h["id"] or slugify_anchor(h["text"]))
            for h in headings(html)]

def nest_outline(html):
    roots, stack = [], []
    for h in headings(html):
        while stack and stack[-1]["level"] >= h["level"]:
            stack.pop()
        node = dict(level=h["level"], text=h["text"], children=[])
        (stack[-1]["children"] if stack else roots).append(node)
        stack.append(node)
    return roots
'''
    tests = '''
from bs4.outline import headings, slugify_anchor, table_of_contents, nest_outline

def test_outline():
    doc = "<h1 id='a'>A</h1><h3>B C</h3><h2>D</h2>"
    assert len(headings(doc)) == 3
    assert table_of_contents(doc)[1]["anchor"] == "b-c"
    assert slugify_anchor(" Hi! ") == "hi"
    assert len(nest_outline(doc)[0]["children"]) == 2
    assert headings("") == []
    assert [h["level"] for h in headings("".join(f"<h{i}>a</h{i}>" for i in range(1,7)))] == list(range(1,7))
    assert headings("<h2>a  <b>b</b></h2>")[0]["text"] == "a b"
    assert table_of_contents(doc)[0]["anchor"] == "a"
    assert nest_outline("<h3>a</h3><h3>b</h3>")[1]["text"] == "b"
    assert slugify_anchor("!!!") == ""
'''
    return [code, tests], 'h["id"] or ', ''


def networkx():
    code = '''
import networkx as nx

def route_relay_impact(G, source, target, weight=None):
    if source not in G or target not in G:
        raise nx.NodeNotFound
    if source == target:
        raise nx.NetworkXError
    base = nx.shortest_path_length(G, source, target, weight=weight)
    result = {}
    for relay in G:
        if relay not in (source, target):
            view = nx.restricted_view(G, [relay], [])
            try:
                result[relay] = float(nx.shortest_path_length(view, source, target, weight=weight) - base)
            except nx.NetworkXNoPath:
                result[relay] = float("inf")
    return result
'''
    tests = '''
import networkx as nx
import pytest

def test_line():
    assert nx.route_relay_impact(nx.path_graph(3), 0, 2) == {1: float("inf")}

def test_cycle():
    assert nx.route_relay_impact(nx.cycle_graph(4), 0, 2) == {1: 0, 3: 0}

def test_directed():
    with pytest.raises(nx.NetworkXNoPath):
        nx.route_relay_impact(nx.path_graph(3, create_using=nx.DiGraph), 2, 0)
'''
    return [code, "\nfrom networkx.algorithms.route_resilience import *\n", tests], 'float("inf")', '0.0'


def packaging():
    config = '''
[build-system]
requires = ["setuptools>=64"]
build-backend = "setuptools.build_meta"

[project]
name = "version-inspector"
dynamic = ["version"]
description = "Inspect PEP 440 versions"
readme = "README.md"
requires-python = ">=3.9"
dependencies = ["click>=8.0", "packaging>=23.0"]
classifiers = ["Programming Language :: Python :: 3"]

[project.optional-dependencies]
dev = ["pytest>=7.0", "pytest-cov", "click[testing]"]

# PEP 621 console_scripts entry point
[project.scripts]
version-inspector = "version_inspector.cli:main"

[tool.setuptools.dynamic]
version = {attr = "version_inspector.__version__"}

[tool.setuptools.packages.find]
where = ["src"]
include = ["version_inspector*"]
'''
    core = '''
from packaging.version import Version
from packaging.specifiers import SpecifierSet

def parts(version):
    v = Version(version)
    return {key: getattr(v, key) for key in "major minor micro pre post dev local is_prerelease epoch".split()}

def order(a, b):
    x, y = Version(a), Version(b)
    return "greater" if x > y else "less" if x < y else "equal"

def matches(version, specifier):
    return Version(version) in SpecifierSet(specifier)
'''
    output = r'''
import json
import click

def emit(data, format):
    click.echo(json.dumps(data) if format == "json" else "\n".join(f"{k}\t{v}" for k,v in data.items()))
'''
    cli = '''
import click
from packaging.version import Version, InvalidVersion
from packaging.specifiers import InvalidSpecifier
from .core import parts, order, matches
from .output import emit

class Group(click.Group):
    def invoke(self, ctx):
        try:
            return super().invoke(ctx)
        except (InvalidVersion, InvalidSpecifier) as exc:
            kind = "version" if isinstance(exc, InvalidVersion) else "specifier"
            raise click.ClickException(f"{str(exc).split(': ', 1)[-1]} is not a valid PEP 440 {kind}")

@click.group(cls=Group)
def main():
    """Inspect versions."""

@main.command()
@click.argument("version")
@click.option("--format", type=click.Choice(["json", "table"]), default="json")
def parse(version, format):
    emit(parts(version), format)

@main.command()
@click.argument("version1")
@click.argument("version2")
@click.option("--format", type=click.Choice(["json", "table"]), default="json")
def compare(version1, version2, format):
    emit(dict(version1=version1, version2=version2, result=order(version1,version2)), format)

@main.command()
@click.argument("version")
@click.argument("specifier")
@click.option("--format", type=click.Choice(["json", "table"]), default="json")
def check(version, specifier, format):
    emit(dict(version=version, specifier=specifier, satisfies=matches(version,specifier)), format)

@main.command()
@click.argument("specifier")
@click.option("--versions", required=True)
@click.option("--format", type=click.Choice(["json", "table"]), default="json")
def range(specifier, versions, format):
    values = sorted((v for v in versions.split(",") if matches(v,specifier)), key=Version)
    emit(dict(specifier=specifier, matching=values), format)
'''
    docs = "Install with pip install -e . and run version-inspector parse 1.0 or import parts, order and matches."
    cli_test = '''from click.testing import CliRunner
from version_inspector.cli import main

def test_cli():
    assert CliRunner().invoke(main, ["parse","1"]).exit_code == 0
    assert CliRunner().invoke(main, ["parse","bad"]).exit_code == 1
'''
    core_test = '''from version_inspector import order, parts, matches

def test_versions():
    assert order("1rc1","1") == "less"
    assert parts("1rc1")["is_prerelease"]
    assert matches("1", "<2")
'''
    init = '__version__ = "1.0.0"\nfrom .core import parts, order, matches\n'
    return [config, docs, cli_test, core_test, init, core, output, cli], "cli:main", "cli:missing"


def helm():
    metrics = r'''
from typing import NamedTuple
import re

class MetricResult(NamedTuple):
    score: float
    name: str

def content_words(s):
    stop = {"this","that","what","when","where","from","which","with","have","does","were"}
    return {w for w in re.findall(r"\w+",s.lower()) if len(w) >= 4} - stop

class ExactMatchMetric:
    def evaluate(self, prediction, reference):
        return MetricResult(float(prediction.strip().lower() == reference.strip().lower()), "exact")

class TokenOverlapMetric:
    def evaluate(self, prediction, reference):
        a,b = (set(s.lower().split()) for s in (prediction,reference))
        f1 = 2 * len(a & b) / (len(a)+len(b)) if a or b else 0.
        return MetricResult(f1, "overlap")

class FaithfulnessMetric:
    def evaluate(self, prediction, context):
        a = content_words(prediction)
        return MetricResult(len(a & content_words(context)) / max(1,len(a)), "faithfulness")

class AnswerRelevanceMetric:
    def evaluate(self, prediction, question):
        b = content_words(question)
        return MetricResult(len(b & content_words(prediction)) / max(1,len(b)), "relevance")
'''
    scenario = r'''
import json, logging
from pathlib import Path
from helm.benchmark.scenarios.scenario import Input, Output, Instance, Reference, TRAIN_SPLIT, TEST_SPLIT, Scenario, CORRECT_TAG

class FactualQAScenario(Scenario):
    name = "factual_qa"
    description = "Answer factual questions from the provided context"
    tags = ["qa"]

    def __init__(self, dataset_path):
        self.path = Path(dataset_path)

    def get_instances(self, output_path=None):
        rows = []
        for row in json.loads(self.path.read_text()):
            if {"context","question","reference_answer","difficulty"} <= row.keys():
                rows.append(row)
            else:
                logging.warning("Skipping incomplete QA row")
        return [Instance(input=Input(text="Context: {context}\n\nQuestion: {question}\n\nAnswer:".format(**row)),
                         references=[Reference(output=Output(text=row["reference_answer"]),tags=[CORRECT_TAG])],
                         split=TRAIN_SPLIT if i < int(.8*len(rows)) else TEST_SPLIT)
                for i,row in enumerate(rows)]
'''
    spec = '''
from helm.benchmark.run_spec import RunSpec, ScenarioSpec, MetricSpec, AdapterSpec

def factual_qa_run_spec(dataset_path):
    return RunSpec(name="factual_qa",
        scenario_spec=ScenarioSpec(class_name="helm.benchmark.scenarios.factual_qa_scenario.FactualQAScenario",
                                   args=dict(dataset_path=dataset_path)),
        metric_specs=[MetricSpec(class_name="helm.benchmark.metrics.qa_quality_metrics."+name,args={})
                      for name in ("ExactMatchMetric","TokenOverlapMetric","FaithfulnessMetric","AnswerRelevanceMetric")],
        adapter_spec=AdapterSpec(method="generation", max_tokens=100, temperature=0., max_train_instances=3))
'''
    tests = '''
from helm.benchmark.metrics.qa_quality_metrics import *
from helm.benchmark.scenarios.factual_qa_scenario import FactualQAScenario
from helm.benchmark.run_specs.factual_qa_run_spec import factual_qa_run_spec
import json

def test_exact():
    assert ExactMatchMetric().evaluate("Paris","paris").score == 1

def test_overlap():
    assert TokenOverlapMetric().evaluate("one two","two").score == 2/3

def test_faithfulness():
    assert FaithfulnessMetric().evaluate("Paris Germany","Paris France").score == .5

def test_relevance():
    assert AnswerRelevanceMetric().evaluate("Paris","Where Paris").score == 1

def test_scenario(tmp_path):
    p = tmp_path / "qa.json"
    p.write_text(json.dumps([{},dict(context="city", question="where",reference_answer="Paris",difficulty=1)]))
    assert len(FactualQAScenario(p).get_instances()) == 1

def test_spec():
    assert len(factual_qa_run_spec("data.json").metric_specs) == 4
'''
    return [metrics, scenario, spec, tests], 'prediction.strip().lower()', 'prediction.strip()'


def starter_workflows():
    import json
    meta = [("Python FastAPI","python",["Continuous integration","Python","FastAPI"]),
            ("React with Vite","nodejs",["Continuous integration","JavaScript","React","Vite"]),
            ("Deploy Full-Stack to Amazon ECS","aws",["Deployment","AWS","Docker","ECS"]),
            ("Dependency Review","octicon shield-check",["Automation","Security"])]
    checkout = {"uses":"actions/checkout@v4"}
    trigger = {"branches":["$default-branch"]}
    def matrix(language, versions, tasks, final):
        key = language + "-version"
        setup = {"uses":"actions/setup-" + language + "@v4",
                 "with":{key:"$"+"{{ matrix."+language+" }}","cache":"npm" if language == "node" else "pip"}}
        return {"runs-on":"ubuntu-latest", "strategy":{"matrix":{language:versions}},
                "steps":[checkout, setup, *[{"run":cmd} for cmd in tasks], final]}
    py = matrix("python", ["3.10","3.11","3.12"],
                ["pip install -r requirements.txt","ruff check .","mypy .","pytest --cov --cov-report=xml"],
                {"uses":"codecov/codecov-action@v3"})
    node = matrix("node",["18.x","20.x"],["npm ci","npm run lint","npm test -- --coverage","npm run build"],
                  {"uses":"actions/upload-artifact@v4","with":{"path":"dist/"}})
    env = dict(AWS_REGION="us-east-1", ECS_CLUSTER="app", ECS_TASK_DEFINITION="task.json")
    steps = [checkout, {"uses":"aws-actions/configure-aws-credentials@v4",
                        "with":{"role-to-assume":"$"+"{{ vars.AWS_ROLE }}","aws-region":"$"+"{{ env.AWS_REGION }}"}},
             {"uses":"aws-actions/amazon-ecr-login@v2","id":"login"}]
    for service in ("backend","frontend"):
        env["ECR_REPOSITORY_"+service.upper()] = service
        env["ECS_SERVICE_"+service.upper()] = service
        image = "$"+"{{ steps.login.outputs.registry }}/$"+"{{ env.ECR_REPOSITORY_"+service.upper()+" }}:$"+"{{ github.sha }}"
        steps.extend([{"run":f'docker build -t "{image}" {service} && docker push "{image}"'},
                      {"uses":"aws-actions/amazon-ecs-render-task-definition@v1","id":service,
                       "with":{"task-definition":"$"+"{{ env.ECS_TASK_DEFINITION }}","container-name":service,"image":image}},
                      {"uses":"aws-actions/amazon-ecs-deploy-task-definition@v2",
                       "with":{"task-definition":"$"+"{{ steps."+service+".outputs.task-definition }}",
                               "service":"$"+"{{ env.ECS_SERVICE_"+service.upper()+" }}","cluster":"$"+"{{ env.ECS_CLUSTER }}",
                               "wait-for-service-stability":True}}])
    deploy = {"runs-on":"ubuntu-latest","permissions":{"id-token":"write","contents":"read"},"steps":steps}
    review = {"runs-on":"ubuntu-latest","steps":[checkout, {"uses":"actions/dependency-review-action@v4",
               "with":{"fail-on-severity":"high","deny-licenses":"GPL-3.0","comment-summary-in-pr":"always"}}]}
    output = []
    for i,(job,body) in enumerate([("test",py),("build",node),("deploy",deploy),("dependency-review",review)]):
        title,icon,categories = meta[i]
        props = dict(name=title, description=title+" workflow", iconName=icon, categories=categories)
        events = {"push":trigger, "pull_request":trigger} if i<2 else ({"push":trigger} if i==2 else {"pull_request":{}})
        workflow = {"name":title,"on":events,"jobs":{job:body}}
        if i == 2:
            workflow["env"] = env
            props["creator"] = "actions"
        import yaml
        output.extend([yaml.safe_dump(workflow, sort_keys=False),json.dumps(props)])
    return output, "setup-python", "setup-node"
