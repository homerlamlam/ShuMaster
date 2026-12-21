"""Local, offline contract tests. No models, browsers or npm scripts on the host."""
import csv
import importlib.util
import json
from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("standalone", HERE/"adapter.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
TASKS = json.loads((HERE/"tasks.json").read_bytes())


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a.vm.SCRATCH.mkdir(exist_ok=True,parents=True)

    def test_registry(self):
        seen = set()
        sources = set()
        for row in TASKS:
            key = row["source_id"]
            self.assertNotIn(row["id"],seen)
            self.assertNotIn(key,sources)
            seen.add(row["id"])
            sources.add(key)
            self.assertRegex(row["id"],r"^dev-[a-z0-9]+(-[a-z0-9]+)*$")
            self.assertRegex(row["topic"],r"^DEV-(0[1-9]|10)$")
            self.assertIn(row["status"], ("pending","review","ready"))
            self.assertTrue(row["source_url"].startswith("https://"))
            self.assertRegex(row["source_version"], r"^[0-9a-f]{40}$")
            self.assertIn(row["source_version"], row["source_url"])
            self.assertTrue(row["files"])
            if key in a.catalog():
                self.assertFalse(a.catalog()[key]["运行编号"])
            if row["status"] == "ready":
                self.assertGreater(row["tests"],0)
                self.assertEqual(row["tests"], row["passed"]["reference"])
                for label in ("wrong","empty","base"):
                    self.assertLess(row["passed"][label],row["tests"])

    def test_coverage(self):
        with (HERE/"coverage.csv").open(encoding="utf8",newline="") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows),10)
        self.assertEqual(sum(int(r["existing"]) for r in rows),8)
        for row in rows:
            count = sum(t["topic"]==row["topic"] and t["status"]=="ready" for t in TASKS)
            self.assertEqual(int(row["ready"]),count)
            self.assertEqual(int(row["total"]),count+int(row["existing"]))
            for target in (3,5):
                self.assertEqual(int(row[f"gap_to_{target}"]), max(0,target-int(row["total"])))

    def test_single_line_records(self):
        lines = (HERE/"tasks.json").read_text(encoding="utf8").splitlines()
        self.assertEqual([json.loads(line.rstrip(",")) for line in lines[1:-1]], TASKS)

    def test_inputs(self):
        for row in TASKS:
            with self.subTest(task=row["id"]), tempfile.TemporaryDirectory(dir=a.vm.SCRATCH) as tmp:
                root = Path(tmp)
                prompt = a.prepare(row["id"],root)
                self.assertGreater(len(prompt),40)
                self.assertTrue(all(n in prompt for n in row["files"]))
                self.assertFalse((root/"reference").exists())
                self.assertFalse((root/"test.patch").exists())
                self.assertFalse((root/"oracle").exists())
                if row["source_id"].startswith("SP:"):
                    self.assertFalse((root/"answer.sql").exists())
                    self.assertNotIn(a.records()[row["source_id"]]["query"],prompt)
                if row["source_id"].startswith("EV:"):
                    self.assertEqual((root/"solution.py").read_bytes(),a.records()[row["source_id"]]["prompt"].encode())
                if row["source_id"].startswith(("SB:","TB:")):
                    self.assertFalse((root/"tests/test_outputs.py").exists())
                if row["source_id"] != "TB:llm-inference-batching-scheduler":
                    good, bad = a.samples(row)
                    self.assertNotEqual(good,bad)
                    self.assertTrue(set(good) <= set(row["files"]))
                    self.assertTrue(any(not (root/n).exists() or (root/n).read_bytes()!=b for n,b in good.items()))

    def test_sql_fresh_originals(self):
        for row in TASKS:
            if not row["source_id"].startswith("SP:"):
                continue
            with tempfile.TemporaryDirectory(dir=a.vm.SCRATCH) as tmp:
                root = Path(tmp)
                a.prepare(row["id"],root)
                (root/"database.sqlite").write_bytes(b"corrupt")
                a.put(root,a.samples(row)[0])
                with patch.object(a.vm, "run", return_value=dict(ok=True,passed=1,total=1)) as runner:
                    a.grade(row["id"],root)
                    files, config = runner.call_args.args
                    self.assertTrue(config["sql"])
                    self.assertEqual(files["work/app/database.sqlite"],a.database(row["source_id"]))
                    self.assertNotIn("work/app/gold.sql",files)
                if not os.environ.get("DEV_VM_TESTS"):
                    continue
                self.assertEqual(a.selftest(row["id"])["reference"]["score"],100)
                self.assertEqual(a.grade(row["id"],root)["score"],100)
                for stmt in ("DROP TABLE ship","ATTACH DATABASE 'x' AS x","PRAGMA database_list",
                             "SELECT 1; SELECT 2","SELECT 0 UNION ALL SELECT 0"):
                    (root/"answer.sql").write_text(stmt)
                    self.assertEqual(a.grade(row["id"],root)["score"],0)

    def test_abort_when_runner_missing_or_inconsistent(self):
        key = "dev-tb-regex-log"
        with tempfile.TemporaryDirectory(dir=a.vm.SCRATCH) as tmp:
            for result in (dict(total=0,passed=0,ok=True),dict(total=1,passed=0,ok=True)):
                with patch.object(a.vm,"run",return_value=result),self.assertRaises(RuntimeError):
                    a.grade(key,Path(tmp))
            with patch.object(a.vm,"run",side_effect=FileNotFoundError),self.assertRaises(FileNotFoundError):
                a.grade(key,Path(tmp))


if __name__ == "__main__":
    unittest.main()
