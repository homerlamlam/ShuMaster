"""Reproduce Civ6 upstream assertions on private copies only."""

from pathlib import Path
import json
import subprocess
import sys

root = Path(__file__).resolve().parents[4]
raw = root / "题库说明/逐题验收/raw"
base = root / "领域开发/MAT/civ"


def copy(prefix, name):
    p = base / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(next(raw.glob(prefix + "*.bin")).read_bytes())
    return p


if __name__ == "__main__":
    for key, name in [
        ("3efcf3", "data/maps/e2e_test_case_0.Civ6Map"),
        ("be5d79", "data/scenario_3/scenario.json"),
        ("bff160", "verifier/src/evaluate.py"),
        ("5bc31d", "verifier/src/hex_utils.py"),
        ("19e358", "verifier/src/adjacency_rules.py"),
        ("192de0", "verifier/src/placement_rules.py"),
        ("ea8996", "verifier/src/tools/civ6map_to_scenario.py"),
        ("666ff9", "verifier/ground_truths/scenario_3/ground_truth.json"),
    ]:
        copy(key, name)
    t = copy("e69940", "test_outputs.py")
    t.write_text(t.read_text(encoding="utf8").replace('"/', '"./'), encoding="utf8")
    oracle = copy("460779", "oracle.json")
    ref = json.loads(oracle.read_bytes())
    out = base / "output/scenario_3.json"
    out.parent.mkdir(exist_ok=True)
    a = ref["reference_solution"]
    a.pop("notes")
    a["total_adjacency"] = ref["optimal_adjacency"]
    for answer in [a, dict(a, placements={"CAMPUS": [999, 999]})]:
        out.write_text(json.dumps(answer))
        subprocess.run(
            [sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", t.name], cwd=base
        )
