"""Additional assertions from the upstream acceptance criteria. Guest only."""
import json
from pathlib import Path
import pytest
import yaml


@pytest.mark.parametrize("folder,stem,job", [
    ("ci", "python-fastapi", "test"),
    ("ci", "react-vite", "build"),
    ("deployments", "aws-ecs-fullstack", "deploy"),
    ("automation", "dependency-review", "dependency-review")])
def test_template(folder, stem, job):
    props = json.loads(Path(folder, "properties", stem+".properties.json").read_bytes())
    assert all(props.get(k) for k in ("name", "description", "iconName", "categories"))
    text = Path(folder, stem+".yml").read_text()
    workflow = yaml.load(text, Loader=yaml.BaseLoader)
    events = workflow["on"]
    spec = workflow["jobs"][job]
    steps = spec["steps"]
    actions = [x.get("uses", "").split("@")[0] for x in steps]
    commands = "\n".join(x.get("run", "") for x in steps)
    assert "actions/checkout" in actions
    if folder == "ci":
        assert "push" in events and "pull_request" in events and "$default-branch" in text
        versions = list(spec["strategy"]["matrix"].values())
        if job == "test":
            assert ["3.10","3.11","3.12"] in versions and "actions/setup-python" in actions
            assert all(s in commands for s in ("pip install","ruff check","mypy","pytest","--cov"))
            assert "codecov/codecov-action" in actions
        else:
            assert ["18.x","20.x"] in versions and "actions/setup-node" in actions
            assert all(s in commands for s in ("npm ci","npm run lint","npm test","npm run build"))
            assert "actions/upload-artifact" in actions
    elif job == "deploy":
        assert list(events) == ["push"] and "$default-branch" in text
        assert spec["permissions"]["id-token"] == "write" and "role-to-assume" in text
        assert actions.count("aws-actions/amazon-ecs-deploy-task-definition") == 2
        assert "docker build" in commands and "docker push" in commands
    else:
        assert list(events) == ["pull_request"]
        options = steps[actions.index("actions/dependency-review-action")]["with"]
        assert options["fail-on-severity"] == "high" and options["deny-licenses"] == "GPL-3.0"
