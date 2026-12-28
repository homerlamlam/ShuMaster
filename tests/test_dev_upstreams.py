"""Check the source chain and offline staging without calling any model."""

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run30 import BASE, a, papers, pilot30, stage_task
import dev_checks


SOURCES = json.loads((BASE / "method/dev_upstreams.json").read_bytes())
LEGACY = [
    "llm-prefix-cache-replay", "parallel-tfidf-search",
    "pub-dev-ev-humaneval-146", "pub-dev-ev-humaneval-149",
    "pub-dev-ev-humaneval-154", "pub-dev-ev-humaneval-95",
    "pub-dev-tb-regex-log",
]


class PublicDevelopmentTests(unittest.TestCase):
    def test_dev_keeps_existing_questions_and_requires_sources(self):
        dev = papers.read("dev")
        self.assertEqual(dev["chosen"], LEGACY + list(SOURCES))
        self.assertEqual(dev["labels"][len(LEGACY):], [r["label"] for r in SOURCES.values()])
        self.assertEqual(papers.read("code")["chosen"], LEGACY[:2])
        self.assertEqual(len({r["instance"] for r in SOURCES.values()}), len(SOURCES))
        union = papers.read("domains-all")
        for field in ("chosen", "labels"):
            merged = [val for name in papers.PUBLIC_DOMAINS for val in papers.read(name)[field]]
            self.assertEqual(union[field], merged)

    def test_pinned_upstream_statement_and_license(self):
        for task, item in SOURCES.items():
            with self.subTest(task=task):
                card = (BASE / "cards" / (task + ".md")).read_text("utf8")
                _, header, prompt = card.split("---", 2)
                for name in ("instance", "source_url", "license"):
                    self.assertIn(item[name], header)
                self.assertRegex(item["dataset_revision"], r"^[0-9a-f]{40}$")
                self.assertIn(item["dataset_revision"], item["source_url"])
                statement = prompt.split("<!-- ShuMaster local port -->")[0].strip()
                statement = statement.removeprefix("<issue>\n").removesuffix("\n</issue>")
                self.assertEqual(
                    hashlib.sha256((statement + "\n").encode()).hexdigest(),
                    item["statement_sha256"],
                )
                folder = BASE / "source" / task
                self.assertTrue((folder / "LICENSE").read_text("utf8").strip())
                if "source_sha256" in item:
                    path = folder / "environment" / item["source_file"]
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), item["source_sha256"])

    def test_both_clients_get_equal_project_inputs_and_no_oracles(self):
        with tempfile.TemporaryDirectory() as temp:
            for client in (False, "agy"):
                root = Path(temp).resolve() / (client or "codex")
                for arm in ("on", "off"):
                    (root / arm).mkdir(parents=True)
                    a.save(root / "evidence" / f"probe{arm}.json", {"count": int(arm == "on")})
                for key in SOURCES:
                    stage_task(root, key)
                pilot30.setup(root, keys=list(SOURCES), native=client, skill="karpathy-guidelines")
                for key in SOURCES:
                    with self.subTest(task=key, client=client):
                        on, off = [a.read(root / "preflight" / arm / (key + ".json"))
                                   for arm in ("on", "off")]
                        self.assertEqual(on["inputs"], off["inputs"])
                        self.assertTrue(on["inputs"])
                        self.assertEqual(on["prompt"], off["prompt"])
                        self.assertNotIn("test_outputs.py", on["prompt"])
                        self.assertNotIn("test_patch", on["prompt"])
                        for name in on["inputs"]:
                            self.assertNotIn(Path(name).name, {
                                "upstream.py", "test_outputs.py", "before.py", "after.py",
                                "test_regression.py", "dev_checks.py",
                            })
                        if key.startswith("pub-dev-swt-"):
                            self.assertIn("Do not access hidden tests", on["prompt"])
                            self.assertIn("test_regression.py", on["prompt"])

    def test_swt_requires_same_cases_and_a_genuine_transition(self):
        # Exercise the grading contract with synthetic outcomes only.
        cases = [
            ({"a": False}, {"a": True}, True),
            ({"a": True}, {"a": True}, False),
            ({"a": False}, {"a": False}, False),
            ({"a": False}, {"b": True}, False),
            ({"a": False, "b": True}, {"a": True, "b": False}, False),
        ]
        for old, new, valid in cases:
            with self.subTest(old=old, new=new), \
                    patch.object(dev_checks, "_fixture", return_value="sample"), \
                    patch.object(Path, "read_text", return_value="sample"), \
                    patch.object(Path, "read_bytes", return_value=b""), \
                    patch.object(dev_checks, "_outcomes", side_effect=[old, new]):
                if valid:
                    dev_checks.check_swt("sample.py", "", "")
                else:
                    with self.assertRaises(AssertionError):
                        dev_checks.check_swt("sample.py", "", "")
