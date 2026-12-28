"""Check the JSON and the data actually embedded in the offline sharing page."""

import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from scripts import health


class SafeExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "home_stub"
        project = self.root / "private-customer" / "project-023"
        project.mkdir(parents=True)
        (project / ".git").mkdir()
        for base in (self.home, project):
            doc = base / ".codex/skills/demo/SKILL.md"
            doc.parent.mkdir(parents=True)
            doc.write_text(
                "---\nname: demo\ndescription: Work on private-memo\n---\n"
                "Open scripts/private-invoice.py\n",
                "utf8",
            )
        self.audit = health.Audit(self.home, workspace=project).run()

    def export(self):
        raw = self.root / "audit.json"
        original = json.dumps(self.audit, ensure_ascii=False)
        raw.write_text(original, "utf8")
        paths = health.export_sanitized(self.root, home=self.home)
        self.assertEqual(raw.read_text("utf8"), original)
        html = paths["report"].read_text("utf8")
        payload = html.partition('id="audit-data">')[2].partition("</script>")[0]
        return json.loads(paths["audit"].read_text("utf8")), json.loads(payload)

    def test_project_and_same_name_peer_paths_do_not_survive_either_export(self):
        for data in self.export():
            text = json.dumps(data, ensure_ascii=False)
            for secret in ("private-customer", "project-023", "home_stub"):
                with self.subTest(secret=secret, html="forms" in data):
                    self.assertFalse(secret in text, msg=secret)
            self.assertEqual(data["summary"], self.audit["summary"])
            self.assertEqual(data["agent_metrics"], self.audit["agent_metrics"])
            self.assertEqual({r["group"] for r in data["rows"]}, {"个人", "项目"})
            a, b = data["rows"]
            self.assertNotEqual(a["path"], b["path"])
            self.assertEqual(a["shadow_peers"][0]["path"], b["path"])
            self.assertEqual(b["shadow_peers"][0]["path"], a["path"])

    def test_alternate_roots_and_unc_are_hidden_without_path_guessing(self):
        for path in (
            r"D:\clients\private-dir\.codex\skills\demo\SKILL.md",
            r"\\private-dir\share\demo\SKILL.md",
            "\\\\?\\C:\\" + "资料\\" * 120 + r"private-dir\SKILL.md",
            r"\\?\UNC\private-dir\shared\SKILL.md",
            "/mnt/private-dir/skills/demo/SKILL.md",
            "file:///Volumes/private-dir/demo/SKILL.md",
        ):
            with self.subTest(path=path):
                self.audit["rows"][0]["path"] = path
                safe = health.sanitize_audit(self.audit, self.home)
                self.assertFalse("private-dir" in json.dumps(safe))

    def test_unrecorded_paths_do_not_merge_distinct_rows_or_link_unknown_peers(self):
        for path in ("", None):
            with self.subTest(path=path):
                for row in self.audit["rows"]:
                    row.update(path=path, shadow_peers=[dict(path=path)])
                for data in self.export():
                    first, second = data["rows"]
                    self.assertEqual(first["path"], "条目 1")
                    self.assertEqual(second["path"], "条目 2")
                    for row in (first, second):
                        (peer,) = row["shadow_peers"]
                        self.assertEqual(peer["path"], "路径已隐藏")

    def test_free_text_raw_warnings_and_local_actions_are_private(self):
        row = self.audit["rows"][0]
        row.update(
            intro="private-brief",
            disable_guide={"disable_path": "private-move"},
            future_annotation="private-future",
            quality_tips=["private-advice"],
        )
        self.audit["visibility"]["codex"].update(
            cwd="private-cwd", warning="private-warning"
        )
        self.audit["budget"]["overflow_confirmed"] = True
        self.audit["cleanup_plan"]["personal_moves"] = [{"source": "private-source"}]
        self.audit["optimization"]["actions"] = [dict(ai_prompt="private-prompt")]
        self.audit["overlap_groups"] = [dict(members=[], shared_terms=["private-term"])]
        self.audit["future_field"] = {"private-key": "private-value"}
        for data in self.export():
            text = json.dumps(data)
            self.assertFalse("private-" in text, msg="free text in share")
            self.assertFalse(row["hash"] in text)
            self.assertTrue(data["budget"]["overflow_confirmed"])
            self.assertEqual(data["rows"][0]["name"], "demo")
            self.assertIn("broken_reference", data["rows"][0]["issue_codes"])
            self.assertTrue(data["rows"][0]["issues"])

    def test_sanitizing_an_export_again_is_stable_and_does_not_mutate_source(self):
        before = deepcopy(self.audit)
        safe = health.sanitize_audit(self.audit, self.home)
        self.assertEqual(self.audit, before)
        self.assertEqual(health.sanitize_audit(safe, self.home), safe)
        self.assertFalse(any("description" in r for r in safe["rows"]))

    def test_nested_metrics_and_plugin_names_exclude_local_paths(self):
        plugin = "D:/private-market/invoice"
        self.audit["plugins"] = {plugin: dict(count=1)}
        self.audit["rows"][0].update(plugin=plugin, declared_name="private-declared")
        self.audit["budget"]["top_plugins"] = [dict(plugin=plugin, count=1)]
        self.audit["history"]["message"] = "private-message"
        self.audit["agent_metrics"]["Codex"]["source_file"] = "private-file"
        self.audit["clients"]["Codex"]["metadata"] = {"/mnt/private-meta": 1}
        for data in self.export():
            self.assertFalse("private-" in json.dumps(data))
            (key,) = data["plugins"]
            self.assertEqual(data["rows"][0]["plugin"], key)
            self.assertEqual(data["budget"]["top_plugins"][0]["plugin"], key)

    def test_plugin_sources_are_numbered_consistently_without_market_or_version(self):
        rows = self.audit["rows"]
        for row, market in zip(rows, ("private-company", "public"), strict=True):
            row.update(
                plugin="tool",
                clients=["Codex"],
                group="插件",
                path=f"/plugins/cache/{market}/tool/1.0.0/skills/demo/SKILL.md",
            )
        health.label_plugins(rows)
        refs = [dict(plugin=r["plugin"], name="demo") for r in rows]
        self.audit["plugins"] = {r["plugin"]: dict(count=1) for r in rows}
        self.audit["budget"].update(top_plugins=refs, top_skills=refs)
        self.audit["overlap_groups"] = [dict(members=refs)]
        self.audit["cleanup_plan"]["unused_plugins"] = refs
        for data in self.export():
            text = json.dumps(data)
            self.assertNotIn("private-company", text)
            self.assertNotIn("1.0.0", text)
            names = [r["plugin"] for r in data["rows"]]
            self.assertEqual(len(set(names)), 2)
            self.assertTrue(all(name.startswith("tool") for name in names))
            self.assertEqual(set(data["plugins"]), set(names))
            for group in (
                data["budget"]["top_plugins"],
                data["budget"]["top_skills"],
                data["overlap_groups"][0]["members"],
                data.get("cleanup_plan", data)["unused_plugins"],
            ):
                self.assertEqual([r["plugin"] for r in group], names)

    def test_legacy_reports_keep_diagnostics_but_omit_free_text(self):
        self.audit.pop("schema")
        row = self.audit["rows"][0]
        row.pop("issue_codes", None)
        row["issues"] = ["简介偏长（private-desc）", "引用文件不存在：private-missing"]
        for data in self.export():
            self.assertFalse("private-" in json.dumps(data))
            self.assertEqual(len(data["rows"][0]["issues"]), 2)

    def test_no_private_strings_inside_legacy_structured_fields(self):
        row = self.audit["rows"][0]
        row.update(
            sessions=[{"cwd": r"D:\private-dir", "id": "private-session"}],
            configuration_source="/mnt/private-config",
            evidence={"Codex · 读取成功": 2, "D:/private-proof": 3},
            suggestion="检查 D:/private-dir",
        )
        for data in self.export():
            self.assertFalse("private-" in json.dumps(data))
            item = data["rows"][0]
            self.assertEqual(item["evidence"], {"Codex · 读取成功": 2})

    def test_legacy_text_in_status_or_date_fields_is_not_a_public_label(self):
        row = self.audit["rows"][0]
        row.update(
            suggestion="private-note",
            last="private-client",
            configuration_source="private-file",
            visibility_by_client={"Codex": "private-warning"},
            visibility="private-warning",
        )
        for data in self.export():
            self.assertFalse("private-" in json.dumps(data))
            self.assertEqual(data["rows"][0]["group"], row["group"])
